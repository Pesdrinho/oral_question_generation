"""
Log da pesquisa em fontes oficiais.

O problema que este módulo resolve: as fontes oficiais eram consultadas sem
deixar rastro legível. O `ResearchOrchestrator` acumulava tudo num
`RelatorioPesquisa` e o flow imprimia um resumo agregado — que não distingue
"a fonte respondeu 4 normas em 400ms" de "a fonte nem foi chamada".

Aqui cada consulta vira um registro com **status, contagem, latência e origem**
(rede ou cache), e o conjunto é renderizado como uma árvore de uma linha por
fonte. A mesma estrutura serializa para dict, que é o que entra no
`ExecutionTrace` e vira JSON auditável.

Duas superfícies, um só registro:

- `bloco()`   — a pré-busca determinística, várias fontes de uma vez.
- `chamada()` — uma tool invocada pelo agente no meio da geração.

O que **não** se faz aqui: logar corpo de resposta ou URL com token. O log
prova o uso da fonte; o conteúdo já está no `EvidenceBundle`.
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

logger = logging.getLogger("oral_question_generation.research")

StatusFonte = Literal["ok", "vazio", "falha", "pulado"]
OrigemDado = Literal["rede", "cache", "—"]

# Um símbolo por status. Alinhados em largura 1 para a árvore não entortar.
SIMBOLO: dict[str, str] = {
    "ok": "✓",
    "vazio": "∅",
    "falha": "✗",
    "pulado": "⊘",
}


def _ms(segundos: float) -> str:
    """Latência legível: ms abaixo de 1s, segundos acima."""
    if segundos < 1:
        return f"{segundos * 1000:.0f}ms"
    return f"{segundos:.1f}s"


@dataclass
class RegistroFonte:
    """Uma consulta a uma fonte. Preenchido pelo próprio cliente, via `bloco()`."""

    fonte: str
    status: StatusFonte = "ok"
    itens: int = 0
    unidade: str = "itens"
    origem: OrigemDado = "rede"
    detalhe: str = ""
    consulta: str = ""
    inicio: float = field(default_factory=time.monotonic)
    fim: float | None = None

    @property
    def duracao(self) -> float:
        return (self.fim or time.monotonic()) - self.inicio

    def concluir(self, itens: int, *, unidade: str = "", origem: OrigemDado = "rede") -> None:
        """Sucesso com resultado. Zero itens é `vazio`, não `ok`."""
        self.itens = itens
        self.origem = origem
        if unidade:
            self.unidade = unidade
        self.status = "ok" if itens else "vazio"

    def falhar(self, motivo: str) -> None:
        self.status = "falha"
        self.detalhe = motivo

    def pular(self, motivo: str) -> None:
        """A fonte não foi consultada e isso é esperado (ex.: sem credencial)."""
        self.status = "pulado"
        self.detalhe = motivo

    def vazio(self, motivo: str = "") -> None:
        self.status = "vazio"
        self.detalhe = motivo

    # ---------------------------------------------------------------- saída

    def linha(self, largura_nome: int) -> str:
        """Uma linha da árvore, com as colunas alinhadas."""
        simbolo = SIMBOLO.get(self.status, "?")
        nome = self.fonte.ljust(largura_nome)

        if self.status == "pulado":
            return f"{nome} {simbolo}  {self.detalhe}"

        if self.status == "falha":
            return f"{nome} {simbolo}  {self.detalhe}  [{_ms(self.duracao)}]"

        contagem = f"{self.itens} {self.unidade}".ljust(14)
        origem = "" if self.origem == "—" else f"({self.origem})"
        sufixo = f"  {self.detalhe}" if self.detalhe else ""
        return f"{nome} {simbolo}  {contagem} {_ms(self.duracao):>7}  {origem}{sufixo}"

    def para_dict(self) -> dict[str, Any]:
        registro: dict[str, Any] = {
            "fonte": self.fonte,
            "status": self.status,
            "itens": self.itens,
            "duracao_ms": round(self.duracao * 1000, 1),
            "origem": self.origem,
        }
        if self.consulta:
            registro["consulta"] = self.consulta
        if self.detalhe:
            registro["detalhe"] = self.detalhe
        return registro


@dataclass
class BlocoPesquisa:
    """
    Um conjunto de consultas relacionadas, renderizado como árvore.

    O rodapé (`resumo`) é preenchido por quem consome — normalmente com a
    identificação do bundle produzido.
    """

    titulo: str
    contexto: str = ""
    request_id: str = ""
    registros: list[RegistroFonte] = field(default_factory=list)
    resumo: str = ""

    @property
    def total_itens(self) -> int:
        return sum(r.itens for r in self.registros)

    @property
    def duracao(self) -> float:
        return sum(r.duracao for r in self.registros)

    @property
    def fontes_com_falha(self) -> dict[str, str]:
        return {r.fonte: r.detalhe for r in self.registros if r.status == "falha"}

    def render(self) -> str:
        cabecalho = f"🔎 {self.titulo}"
        if self.contexto:
            cabecalho += f" · {self.contexto}"
        if self.request_id:
            cabecalho += f"  [{self.request_id}]"

        if not self.registros:
            return f"{cabecalho}\n └─ (nenhuma fonte consultada)"

        largura = max(len(r.fonte) for r in self.registros)
        linhas = [cabecalho]
        for i, registro in enumerate(self.registros):
            galho = "└─" if i == len(self.registros) - 1 else "├─"
            linhas.append(f" {galho} {registro.linha(largura)}")
        if self.resumo:
            linhas.append(f"    {self.resumo}")
        return "\n".join(linhas)

    def para_dict(self) -> dict[str, Any]:
        return {
            "bloco": self.titulo,
            "contexto": self.contexto,
            "duracao_ms": round(self.duracao * 1000, 1),
            "total_itens": self.total_itens,
            "resumo": self.resumo,
            "fontes": [r.para_dict() for r in self.registros],
        }


class ResearchLog:
    """
    Acumulador de blocos de pesquisa de uma execução.

    Vive junto do `ExecutionTrace` (mesmo `request_id`) e é consultado no fim
    para compor o JSON de auditoria.
    """

    def __init__(self, request_id: str = "") -> None:
        self.request_id = request_id
        self.blocos: list[BlocoPesquisa] = []

    @contextmanager
    def bloco(self, titulo: str, contexto: str = ""):
        """
        Abre um bloco e o imprime inteiro ao fechar.

        Imprimir só no fim é deliberado: a árvore só faz sentido completa, e
        emiti-la linha a linha a intercalaria com o log das crews.
        """
        atual = BlocoPesquisa(titulo=titulo, contexto=contexto, request_id=self.request_id)
        self.blocos.append(atual)
        try:
            yield atual
        finally:
            logger.info("\n" + atual.render())

    @staticmethod
    @contextmanager
    def fonte(bloco: BlocoPesquisa, nome: str, consulta: str = ""):
        """
        Mede uma consulta dentro de um bloco.

        A exceção é registrada e **repropagada**: quem decide se uma fonte que
        falhou derruba a pesquisa é o orquestrador, não o log.
        """
        registro = RegistroFonte(fonte=nome, consulta=consulta)
        bloco.registros.append(registro)
        try:
            yield registro
        except Exception as e:
            if registro.status == "ok" and not registro.itens:
                registro.falhar(f"{type(e).__name__}: {e}")
            raise
        finally:
            registro.fim = time.monotonic()

    @contextmanager
    def chamada(self, ferramenta: str, consulta: str):
        """
        Uma tool invocada pelo agente. Log de uma linha, não árvore.

        É o que prova que o agente de fato chamou a ferramenta e com que query
        — a pergunta que ficou sem resposta na investigação original.
        """
        registro = RegistroFonte(fonte=ferramenta, consulta=consulta)
        avulso = BlocoPesquisa(titulo=ferramenta, contexto=consulta, request_id=self.request_id)
        avulso.registros.append(registro)
        self.blocos.append(avulso)
        try:
            yield registro
        except Exception as e:
            if registro.status == "ok" and not registro.itens:
                registro.falhar(f"{type(e).__name__}: {e}")
            raise
        finally:
            registro.fim = time.monotonic()
            simbolo = SIMBOLO.get(registro.status, "?")
            detalhe = registro.detalhe or f"{registro.itens} {registro.unidade}"
            logger.info(
                f"🛠️  {ferramenta} {simbolo} '{consulta[:70]}' → {detalhe} [{_ms(registro.duracao)}]"
            )

    # ---------------------------------------------------------------- saída

    def para_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "blocos": [b.para_dict() for b in self.blocos],
            "fontes_com_falha": self.fontes_com_falha(),
        }

    def fontes_com_falha(self) -> dict[str, str]:
        falhas: dict[str, str] = {}
        for bloco in self.blocos:
            falhas.update(bloco.fontes_com_falha)
        return falhas
