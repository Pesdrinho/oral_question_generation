"""
Qual base de jurisprudência consultar, com reserva e orçamento por geração.

Configuração (lida a cada execução):

- `JURISPRUDENCIA_FONTE_PRINCIPAL` — `exordial` ou `jurisprudencias_ai`.
  Padrão `jurisprudencias_ai` até a homologação da Exordial.
- `JURISPRUDENCIA_FONTE_RESERVA` — `jurisprudencias_ai`, `exordial` ou `nenhuma`.
  Padrão `nenhuma`. A reserva só é consultada quando a principal fica
  **indisponível** (rede, chave, saldo, limite de taxa). Resultado vazio não
  aciona a reserva: vazio é informação, e repetir a pergunta em outra base
  mascara o vazio e dobra o custo.
- `EXORDIAL_MAX_CHAMADAS_POR_GERACAO` — teto de chamadas faturáveis da Exordial
  numa geração (busca + detalhe). Padrão 3.

Este módulo não importa CrewAI: é copiado para o serviço subjetivo.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..models.evidence import EvidenceItem
from ..tools.exceptions import SourceUnavailableError
from .sources.exordial import (
    MOTIVOS_QUE_ACIONAM_RESERVA,
    TRIBUNAL_FORA_DO_CATALOGO,
    ExordialClient,
    ExordialError,
)
from .sources.jurisprudencias_ai import JurisprudenciasAIClient

EXORDIAL = "exordial"
JURISPRUDENCIAS_AI = "jurisprudencias_ai"
NENHUMA = "nenhuma"
FONTES = (EXORDIAL, JURISPRUDENCIAS_AI)

ENV_PRINCIPAL = "JURISPRUDENCIA_FONTE_PRINCIPAL"
ENV_RESERVA = "JURISPRUDENCIA_FONTE_RESERVA"
ENV_MAX_EXORDIAL = "EXORDIAL_MAX_CHAMADAS_POR_GERACAO"

PADRAO_PRINCIPAL = JURISPRUDENCIAS_AI
PADRAO_MAX_EXORDIAL = 3

NOME_EXIBICAO = {EXORDIAL: "Exordial", JURISPRUDENCIAS_AI: "jurisprudencias.ai"}


class ClienteJurisprudencia(Protocol):
    configurado: bool
    chamadas_rede: int

    async def buscar_decisoes(self, consulta: str, **kwargs: Any) -> list[EvidenceItem]: ...

    async def consultar_decisao(self, identificador: Any, **kwargs: Any) -> EvidenceItem: ...

    async def fechar(self) -> None: ...


class OrcamentoEsgotadoError(SourceUnavailableError):
    """O teto de chamadas faturáveis da geração foi atingido."""

    def __init__(self, query: str, teto: int) -> None:
        self.teto = teto
        super().__init__("Exordial", query, f"orçamento de {teto} chamada(s) por geração esgotado")


def _normalizar(valor: str | None, padrao: str) -> str:
    texto = (valor or "").strip().lower().replace(".", "_").replace("-", "_")
    return texto or padrao


def fonte_principal() -> str:
    """Fonte principal configurada. Valor desconhecido cai no padrão, sem bloquear."""
    valor = _normalizar(os.getenv(ENV_PRINCIPAL), PADRAO_PRINCIPAL)
    return valor if valor in FONTES else PADRAO_PRINCIPAL


def fonte_reserva() -> str:
    valor = _normalizar(os.getenv(ENV_RESERVA), NENHUMA)
    if valor not in FONTES or valor == fonte_principal():
        return NENHUMA
    return valor


def teto_exordial() -> int:
    try:
        return max(0, int(os.getenv(ENV_MAX_EXORDIAL, str(PADRAO_MAX_EXORDIAL))))
    except ValueError:
        return PADRAO_MAX_EXORDIAL


def criar_cliente(nome: str, **kwargs: Any) -> ClienteJurisprudencia:
    if nome == EXORDIAL:
        return ExordialClient(**kwargs)
    return JurisprudenciasAIClient(**kwargs)


def aciona_reserva(erro: Exception) -> bool:
    """A falha é do tipo em que outra base pode responder a mesma pergunta?"""
    if isinstance(erro, OrcamentoEsgotadoError):
        return False
    if isinstance(erro, ExordialError):
        return erro.motivo in MOTIVOS_QUE_ACIONAM_RESERVA
    return isinstance(erro, SourceUnavailableError)


@dataclass
class OrcamentoExordial:
    """Conta as chamadas faturáveis da Exordial numa geração."""

    teto: int = field(default_factory=teto_exordial)
    usadas: int = 0

    @property
    def restantes(self) -> int:
        return max(0, self.teto - self.usadas)

    def reservar(self, consulta: str) -> None:
        if self.usadas >= self.teto:
            raise OrcamentoEsgotadoError(consulta, self.teto)
        self.usadas += 1

    def devolver(self) -> None:
        """Chamada que não foi cobrada (cache, recusa local, erro) não conta."""
        self.usadas = max(0, self.usadas - 1)


class FonteJurisprudencia:
    """
    Fachada que o orquestrador e a ferramenta usam no lugar de um cliente fixo.

    Mantém a interface dos clientes (`buscar_decisoes`, `consultar_decisao`,
    `configurado`, `chamadas_rede`, `fechar`) para a troca de base ser de
    adaptador, não de fluxo. Registra qual fonte respondeu cada chamada e o
    motivo de toda ida à reserva.
    """

    def __init__(
        self,
        principal: ClienteJurisprudencia | None = None,
        reserva: ClienteJurisprudencia | None = None,
        *,
        nome_principal: str | None = None,
        nome_reserva: str | None = None,
        orcamento: OrcamentoExordial | None = None,
        usar_cache: bool = True,
    ) -> None:
        self.nome_principal = nome_principal or fonte_principal()
        if reserva is None and nome_reserva is None:
            nome_reserva = fonte_reserva()
        self.nome_reserva = nome_reserva or NENHUMA
        self.principal = principal or criar_cliente(self.nome_principal, usar_cache=usar_cache)
        self.reserva = reserva
        if self.reserva is None and self.nome_reserva != NENHUMA:
            self.reserva = criar_cliente(self.nome_reserva, usar_cache=usar_cache)
        self.orcamento = orcamento or OrcamentoExordial()
        self.eventos: list[dict[str, Any]] = []
        self.ultima_fonte: str | None = None

    # ------------------------------------------------------------ interface

    @property
    def configurado(self) -> bool:
        return bool(
            getattr(self.principal, "configurado", False)
            or (self.reserva is not None and getattr(self.reserva, "configurado", False))
        )

    @property
    def chamadas_rede(self) -> int:
        total = getattr(self.principal, "chamadas_rede", 0)
        if self.reserva is not None:
            total += getattr(self.reserva, "chamadas_rede", 0)
        return total

    @property
    def cota(self) -> Any:
        """Compatível com o orquestrador, que lê a cota da jurisprudencias.ai."""
        return getattr(self.principal, "cota", None)

    @property
    def nome_exibicao(self) -> str:
        return NOME_EXIBICAO.get(self.ultima_fonte or self.nome_principal, self.nome_principal)

    async def fechar(self) -> None:
        await self.principal.fechar()
        if self.reserva is not None:
            await self.reserva.fechar()

    async def buscar_decisoes(self, consulta: str, **kwargs: Any) -> list[EvidenceItem]:
        return await self._executar("busca", consulta, "buscar_decisoes", consulta, **kwargs)

    async def consultar_decisao(self, identificador: Any, **kwargs: Any) -> EvidenceItem:
        # O detalhe vai à base que respondeu a busca: o identificador é dela.
        # Se a busca caiu na reserva, consultar a principal com esse ID erraria.
        if self.ultima_fonte == self.nome_reserva and self.reserva is not None:
            try:
                resultado = await self._chamar(
                    self.nome_reserva, self.reserva, "consultar_decisao", identificador, **kwargs
                )
            except Exception as erro:
                self._registrar(
                    "detalhe",
                    str(identificador),
                    self.nome_reserva,
                    "falha",
                    tribunal=kwargs.get("tribunal"),
                    detalhe=getattr(erro, "detail", None) or str(erro)[:160],
                )
                raise
            self._registrar(
                "detalhe",
                str(identificador),
                self.nome_reserva,
                "ok_reserva",
                tribunal=kwargs.get("tribunal"),
            )
            return resultado
        return await self._executar(
            "detalhe", str(identificador), "consultar_decisao", identificador, **kwargs
        )

    # -------------------------------------------------------------- interno

    async def _chamar(self, nome: str, cliente: Any, metodo: str, *args: Any, **kwargs: Any):
        if not getattr(cliente, "configurado", False):
            raise SourceUnavailableError(NOME_EXIBICAO.get(nome, nome), str(args[0]), "sem chave")
        if nome != EXORDIAL:
            return await getattr(cliente, metodo)(*args, **kwargs)

        await self._exigir_tribunal_no_catalogo(cliente, str(kwargs.get("tribunal") or ""), args)

        self.orcamento.reservar(str(args[0]))
        antes = getattr(cliente, "chamadas_faturaveis", 0)
        try:
            return await getattr(cliente, metodo)(*args, **kwargs)
        finally:
            # Só conta o que de fato foi cobrado (200 vindo da rede).
            if getattr(cliente, "chamadas_faturaveis", 0) == antes:
                self.orcamento.devolver()

    async def _exigir_tribunal_no_catalogo(self, cliente: Any, tribunal: str, args: tuple) -> None:
        """
        Tribunal fora do catálogo da Exordial vira erro conhecido, sem custo.

        O catálogo é grátis e tem cache de 24 h. Se ele próprio não puder ser
        lido, a busca segue: melhor tentar e receber o erro da API do que
        bloquear por causa do catálogo.
        """
        if not tribunal or not hasattr(cliente, "codigos_habilitados"):
            return
        try:
            codigos = await cliente.codigos_habilitados()
        except Exception:  # noqa: BLE001 - catálogo é otimização, não pré-requisito
            return
        if codigos and tribunal.lower() not in codigos:
            raise ExordialError(
                str(args[0]),
                f"tribunal '{tribunal}' não está no catálogo da Exordial",
                motivo=TRIBUNAL_FORA_DO_CATALOGO,
            )

    def _registrar(self, operacao: str, consulta: str, fonte: str, status: str, **extra: Any):
        evento = {"operacao": operacao, "fonte": fonte, "status": status, "consulta": consulta}
        evento.update({k: v for k, v in extra.items() if v is not None})
        self.eventos.append(evento)

    async def _executar(self, operacao: str, consulta: str, metodo: str, *args: Any, **kwargs):
        tribunal = kwargs.get("tribunal")
        try:
            resultado = await self._chamar(
                self.nome_principal, self.principal, metodo, *args, **kwargs
            )
        except Exception as erro:
            self._registrar(
                operacao,
                consulta,
                self.nome_principal,
                "vazio" if type(erro).__name__ == "SourceEmptyError" else "falha",
                tribunal=tribunal,
                motivo=getattr(erro, "motivo", None),
                detalhe=getattr(erro, "detail", None) or str(erro)[:160],
            )
            if self.reserva is None or not aciona_reserva(erro):
                raise
            return await self._chamar_reserva(operacao, consulta, metodo, erro, *args, **kwargs)

        self.ultima_fonte = self.nome_principal
        self._registrar(
            operacao,
            consulta,
            self.nome_principal,
            "ok",
            tribunal=tribunal,
            creditos=self._creditos(self.principal),
        )
        return resultado

    async def _chamar_reserva(
        self, operacao: str, consulta: str, metodo: str, erro: Exception, *args: Any, **kwargs: Any
    ):
        # O ID de um julgado da principal não existe na reserva: só a busca vai.
        if operacao != "busca":
            raise erro
        try:
            resultado = await self._chamar(self.nome_reserva, self.reserva, metodo, *args, **kwargs)
        except Exception as erro_reserva:
            self._registrar(
                operacao,
                consulta,
                self.nome_reserva,
                "falha",
                tribunal=kwargs.get("tribunal"),
                detalhe=getattr(erro_reserva, "detail", None) or str(erro_reserva)[:160],
            )
            raise
        self.ultima_fonte = self.nome_reserva
        self._registrar(
            operacao,
            consulta,
            self.nome_reserva,
            "ok_reserva",
            tribunal=kwargs.get("tribunal"),
            motivo_reserva=getattr(erro, "motivo", None) or type(erro).__name__,
        )
        return resultado

    @staticmethod
    def _creditos(cliente: Any) -> float | None:
        consumo = getattr(cliente, "consumo", None)
        return getattr(consumo, "creditos_cobrados", None) if consumo is not None else None

    def auditoria(self) -> dict[str, Any]:
        """Resumo para o relatório de pesquisa. Nunca inclui a chave."""
        if self.nome_principal == EXORDIAL:
            exordial = self.principal
        elif self.nome_reserva == EXORDIAL:
            exordial = self.reserva
        else:
            exordial = None
        return {
            "fonte_principal": self.nome_principal,
            "fonte_reserva": self.nome_reserva,
            "fonte_que_respondeu": self.ultima_fonte,
            "reserva_acionada": any(e["status"] == "ok_reserva" for e in self.eventos),
            "exordial_chamadas_faturaveis": getattr(exordial, "chamadas_faturaveis", None),
            "exordial_creditos_cobrados": getattr(exordial, "creditos_cobrados", None),
            "exordial_orcamento": {"teto": self.orcamento.teto, "usadas": self.orcamento.usadas},
            "eventos": list(self.eventos),
        }
