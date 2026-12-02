"""
Ferramentas de fonte jurídica para os agentes.

Duas ferramentas, com papéis deliberadamente diferentes:

- `BuscarJurisprudenciaTool` — o agente formula a **query**, não decide se
  busca. Roda no início do fluxo e o que ela traz fica no estado até o fim da
  geração, disponível para o texto de apoio, para as perguntas e para o padrão
  de resposta.
- `BuscarLegislacaoTool` — usada sempre que uma lei for citada, para trazer o
  texto vigente do dispositivo e o seu status de vigência. Compõe duas fontes:
  o Senado responde "este artigo ainda vale?" e o Planalto entrega o texto
  consolidado.

**O que o agente controla e o que ele não controla.** Ele controla a consulta,
porque conhece o recorte temático pedido e produz query melhor que o nome cru
da disciplina. Ele não controla a origem do material, o formato do retorno nem
a possibilidade de seguir sem fonte: falha de fonte vira aviso explícito, nunca
espaço em branco que o modelo preencha de memória.

Os resultados vão para stores de módulo, no mesmo padrão de `resilient_tools`,
para que o flow os recolha e congele no estado depois da crew.
"""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from pydantic import BaseModel, Field

try:
    from crewai.tools import BaseTool

    CREWAI_AVAILABLE = True
except ImportError:  # pragma: no cover - ambiente sem crewai
    CREWAI_AVAILABLE = False
    BaseTool = object  # type: ignore[assignment,misc]

from ..log_utils.research_logger import ResearchLog
from ..models.evidence import EvidenceItem
from ..research.fonte_jurisprudencia import FonteJurisprudencia
from ..research.jurisprudence_ranking import rotear_tribunais
from ..research.sources.planalto import PlanaltoClient
from ..research.sources.senado_legis import (
    SenadoLegisClient,
    extrair_citacoes,
    resolver_citacao,
)
from .exceptions import SourceEmptyError, SourceError
from .resilient_tools import get_tool_context

logger = logging.getLogger("oral_question_generation.research")

# Log compartilhado pelas ferramentas. O flow injeta o seu no início da
# execução para que as chamadas do agente caiam no mesmo `request_id` da
# pesquisa determinística.
_LOG: ResearchLog = ResearchLog()

_JURISPRUDENCIA_STORE: list[EvidenceItem] = []
_LEGISLACAO_STORE: list[dict[str, Any]] = []


def definir_log_de_pesquisa(log: ResearchLog) -> None:
    """Liga as ferramentas ao log da execução em curso."""
    global _LOG
    _LOG = log


def get_jurisprudencia_capturada() -> list[EvidenceItem]:
    """Julgados trazidos pelas ferramentas nesta execução."""
    return list(_JURISPRUDENCIA_STORE)


def get_legislacao_capturada() -> list[dict[str, Any]]:
    """Consultas de legislação feitas nesta execução, com vigência apurada."""
    return list(_LEGISLACAO_STORE)


def clear_fontes_juridicas() -> None:
    """Zera os stores. Chamado no início de cada geração."""
    _JURISPRUDENCIA_STORE.clear()
    _LEGISLACAO_STORE.clear()


def executar_async(coroutine):
    """
    Roda uma corrotina a partir de um contexto síncrono.

    `asyncio.run` estoura se já houver loop rodando — o que acontece quando a
    API chama a geração de dentro de um endpoint async. Nesse caso a corrotina
    vai para uma thread com loop próprio.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coroutine)

    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coroutine).result()


# ------------------------------------------------------------------ formatação


def _aviso_fonte(ferramenta: str, alvo: str, motivo: str) -> str:
    """
    Falha de fonte precisa chegar ao agente como instrução, não como vazio.

    Sem isto, o modelo trata a ausência de resposta como licença para
    completar de memória — que é a origem da citação inventada.
    """
    return (
        f"⚠️ {ferramenta} não retornou material para '{alvo}'.\n"
        f"MOTIVO: {motivo}\n\n"
        "INSTRUÇÕES:\n"
        "1. NÃO cite julgados, súmulas ou dispositivos específicos sobre este ponto.\n"
        "2. Use apenas o material já disponível no contexto desta geração.\n"
        "3. NÃO invente número de processo, de artigo ou de lei."
    )


def formatar_julgados(itens: list[EvidenceItem], consulta: str) -> str:
    """Renderiza os julgados para o agente, com identificação verificável."""
    linhas = [
        f"JURISPRUDÊNCIA RECUPERADA — consulta: '{consulta}'",
        f"{len(itens)} julgado(s). Cite apenas o que está abaixo.",
        "",
    ]
    for i, item in enumerate(itens, 1):
        linhas.append(f"[{i}] {item.title}")
        identificacao = [
            f"tribunal: {item.tribunal}" if item.tribunal else "",
            f"órgão: {item.judging_body}" if item.judging_body else "",
            f"relator: {item.rapporteur}" if item.rapporteur else "",
            f"julgamento: {item.decision_date}" if item.decision_date else "",
            f"publicação: {item.publication_date}" if item.publication_date else "",
        ]
        linhas.append("    " + " | ".join(p for p in identificacao if p))
        if item.official_url:
            linhas.append(f"    fonte: {item.official_url}")
        linhas.append(f"    {item.full_text.strip()}")
        linhas.append("")
    return "\n".join(linhas)


def formatar_norma(dados: dict[str, Any]) -> str:
    """Renderiza vigência e texto do dispositivo numa resposta só."""
    linhas = [
        f"LEGISLAÇÃO — {dados['norma']}",
        f"ementa: {dados.get('ementa') or '(não informada)'}",
        f"URN oficial: {dados.get('urn') or '(não informada)'}",
        "",
    ]

    situacao = dados.get("situacao")
    if situacao:
        marca = (
            "🚫" if dados.get("revogado") else ("⚠️" if dados.get("alterado_ou_parcial") else "✅")
        )
        linhas.append(f"VIGÊNCIA (Senado Federal) {marca} art. {dados['artigo']}: {situacao}")
        for nota in dados.get("alteracoes", [])[:6]:
            linhas.append(f"    · {nota}")
        linhas.append("")

    texto = dados.get("texto")
    if texto:
        rotulo = f"TEXTO CONSOLIDADO (Planalto) — art. {dados['artigo']}"
        linhas += [rotulo, texto, "", f"fonte do texto: {dados.get('url_texto')}"]
    elif dados.get("erro_texto"):
        linhas.append(f"TEXTO CONSOLIDADO: indisponível — {dados['erro_texto']}")
        linhas.append("Não reproduza o dispositivo de memória; cite-o apenas pela identificação.")

    if dados.get("revogado"):
        linhas += [
            "",
            "ATENÇÃO: dispositivo REVOGADO. Não pode servir de fundamento. "
            "Use a norma que o sucedeu ou escolha outro dispositivo.",
        ]
    return "\n".join(linhas)


# ------------------------------------------------------------------ consultas


def resolver_tribunal_da_busca(consulta: str, tribunal: str, disciplina: str) -> str:
    """Resolve `auto` pelo roteador comum e preserva override explícito."""
    solicitado = (tribunal or "auto").strip().lower()
    if solicitado != "auto":
        return solicitado
    return rotear_tribunais(disciplina, consulta).primario


async def _consultar_jurisprudencia(
    consulta: str, tribunal: str, limite: int, disciplina: str
) -> list[EvidenceItem]:
    # Mesma seleção de fonte do passo 2 (principal, reserva e orçamento).
    # O orçamento é por chamada da ferramenta, que já tem o seu próprio limite
    # de usos por agente.
    cliente = FonteJurisprudencia(usar_cache=False)
    try:
        return await cliente.buscar_decisoes(
            consulta, tribunal=tribunal, limite=limite, discipline=disciplina or None
        )
    finally:
        await cliente.fechar()


async def consultar_legislacao(referencia: str, artigo: str) -> dict[str, Any]:
    """
    Compõe Senado (vigência) e Planalto (texto) numa resposta única.

    A falha de uma não anula a outra: saber que o artigo está revogado já é
    resposta útil mesmo sem o texto, e o texto sem a vigência também.
    """
    citacao = resolver_citacao(referencia)
    if citacao is None:
        achadas = extrair_citacoes(referencia, limite=1)
        citacao = achadas[0] if achadas else None
    if citacao is None:
        raise SourceEmptyError("legislação", referencia)

    alvo = (artigo or citacao.artigo or "").strip().lstrip("aArRtT. ") or None

    senado, planalto = SenadoLegisClient(usar_cache=False), PlanaltoClient(usar_cache=False)
    dados: dict[str, Any] = {
        "norma": str(citacao),
        "artigo": alvo,
        "referencia": referencia,
        # A identificação estrutural fica na ficha porque o validador de
        # citações precisa casar "Lei nº 9.868/1999" com esta norma sem
        # depender do nome por extenso, que o Senado escreve à sua maneira
        # ("Lei nº 9.868 de 10/11/1999").
        "sigla": citacao.sigla,
        "numero": citacao.numero,
        "ano": citacao.ano,
    }
    try:
        try:
            norma = await senado.detalhar(citacao)
            dados["norma"] = norma.nome
            dados["ementa"] = norma.ementa
            dados["urn"] = norma.urn
            dados["url_oficial"] = norma.url_oficial
            if alvo:
                status = norma.status_do_artigo(alvo)
                dados["situacao"] = status.situacao
                dados["revogado"] = status.revogado
                dados["alterado_ou_parcial"] = status.revogado_parcialmente or status.alterado
                # A mesma norma alteradora aparece uma vez por dispositivo
                # atingido; sem deduplicar, o art. 37 da CF lista a EC 19
                # quatro vezes e a lista deixa de informar.
                dados["alteracoes"] = sorted(
                    {f"{a.efeito} — {a.norma_posterior}" for a in status.alteracoes}
                )
        except SourceError as e:
            dados["erro_vigencia"] = e.detail or str(e)

        try:
            texto = await planalto.obter_texto(citacao)
            dados["url_texto"] = texto.url
            dados["texto"] = texto.artigo(alvo) if alvo else texto.texto[:4000]
            if alvo and not dados["texto"]:
                dados["erro_texto"] = f"art. {alvo} não localizado no texto consolidado"
        except SourceError as e:
            dados["erro_texto"] = e.detail or str(e)
    finally:
        await senado.fechar()
        await planalto.fechar()

    return dados


# ----------------------------------------------------------------- ferramentas


class BuscaJurisprudenciaInput(BaseModel):
    consulta: str = Field(
        description=(
            "Termos de busca da jurisprudência. Use a linguagem do acórdão, não a da "
            "pergunta: substantivos do instituto jurídico e do ponto controvertido. "
            'Operadores aceitos: "frase exata", termo1 OR termo2, -excluir. '
            'Exemplo: improbidade administrativa dolo "Lei 14.230"'
        )
    )
    tribunal: str = Field(
        default="auto",
        description=(
            "Use 'auto' para escolher por competência jurídica ou informe uma sigla "
            "minúscula: stj, stf, tst, trf1, trf4, tjmg, tjpr, tjrj, tjce, "
            "tjgo, tjma. Tribunal explícito prevalece sobre o roteamento."
        ),
    )


class BuscaLegislacaoInput(BaseModel):
    referencia: str = Field(
        description=(
            "A norma como ela é citada. Exemplos: 'Lei 8.112/1990', 'LC 95/1998', "
            "'Decreto-Lei 2.848/1940', 'Constituição Federal'."
        )
    )
    artigo: str = Field(
        default="",
        description="Número do artigo, só os dígitos. Ex.: '37'. Vazio traz a norma inteira.",
    )


if CREWAI_AVAILABLE:

    class BuscarJurisprudenciaTool(BaseTool):
        """Busca jurisprudência real por texto livre (Exordial ou jurisprudencias.ai)."""

        name: str = "Buscar Jurisprudencia"
        description: str = (
            "Busca acórdãos REAIS e atualizados em tribunais brasileiros (STJ, STF, TST, "
            "TRFs e TJs) por termos livres. Use no INÍCIO, para ancorar a questão em um "
            "julgado concreto. Retorna número do processo, órgão, relator, data e ementa "
            "(ementa de agregador, não inteiro teor). Use de 3 a 6 palavras combinando "
            "tema e fato. Só é permitido citar julgado que apareça no retorno desta "
            "ferramenta — nunca cite acórdão de memória."
        )
        args_schema: type[BaseModel] = BuscaJurisprudenciaInput
        max_calls: int = 2
        _chamadas: int = 0

        def _run(self, consulta: str, tribunal: str = "auto") -> str:
            if self._chamadas >= self.max_calls:
                return (
                    f"Limite de {self.max_calls} buscas de jurisprudência atingido. "
                    "Use o material já recuperado."
                )
            self._chamadas += 1

            disciplina = str(get_tool_context().get("disciplina_atual") or "")
            tribunal = resolver_tribunal_da_busca(consulta, tribunal, disciplina)
            with _LOG.chamada("jurisprudencia", f"{tribunal}: {consulta}") as registro:
                try:
                    itens = executar_async(
                        _consultar_jurisprudencia(consulta, tribunal, 5, disciplina)
                    )
                except SourceError as e:
                    registro.falhar(e.detail or str(e))
                    return _aviso_fonte("A busca de jurisprudência", consulta, e.detail or str(e))
                except Exception as e:  # noqa: BLE001 - tool não pode derrubar a crew
                    registro.falhar(f"{type(e).__name__}: {e}")
                    return _aviso_fonte("A busca de jurisprudência", consulta, str(e))

                registro.concluir(len(itens), unidade="acórdãos")
                _JURISPRUDENCIA_STORE.extend(itens)
                return formatar_julgados(itens, consulta)

    class BuscarLegislacaoTool(BaseTool):
        """Texto consolidado e status de vigência de norma federal."""

        name: str = "Buscar Legislacao"
        description: str = (
            "Retorna o TEXTO ATUALIZADO de um artigo de lei federal e o seu STATUS DE "
            "VIGÊNCIA (vigente, alterado ou revogado), a partir dos Dados Abertos do "
            "Senado Federal e do texto consolidado do Planalto. USE OBRIGATORIAMENTE "
            "sempre que for citar um dispositivo legal, ANTES de citá-lo. Nunca reproduza "
            "texto de lei de memória: a redação pode ter mudado e o dispositivo pode "
            "estar revogado."
        )
        args_schema: type[BaseModel] = BuscaLegislacaoInput
        max_calls: int = 6
        _chamadas: int = 0

        def _run(self, referencia: str, artigo: str = "") -> str:
            if self._chamadas >= self.max_calls:
                return (
                    f"Limite de {self.max_calls} consultas de legislação atingido. "
                    "Use o material já recuperado."
                )
            self._chamadas += 1

            alvo = f"{referencia} art. {artigo}" if artigo else referencia
            with _LOG.chamada("legislacao", alvo) as registro:
                try:
                    dados = executar_async(consultar_legislacao(referencia, artigo))
                except SourceError as e:
                    registro.falhar(e.detail or str(e))
                    return _aviso_fonte("A consulta de legislação", alvo, e.detail or str(e))
                except Exception as e:  # noqa: BLE001 - tool não pode derrubar a crew
                    registro.falhar(f"{type(e).__name__}: {e}")
                    return _aviso_fonte("A consulta de legislação", alvo, str(e))

                # Nenhuma das duas fontes reconheceu a norma. Devolver a ficha
                # vazia com "✓" convidaria o agente a citar uma lei que não
                # existe — exatamente o erro que a ferramenta deveria impedir.
                if dados.get("erro_vigencia") and not dados.get("texto"):
                    motivo = f"{dados['erro_vigencia']}; {dados.get('erro_texto', '')}".strip("; ")
                    registro.falhar("norma não localizada em nenhuma fonte")
                    return _aviso_fonte("A consulta de legislação", alvo, motivo)

                _LEGISLACAO_STORE.append(dados)
                registro.concluir(1, unidade="norma")
                registro.detalhe = dados.get("situacao") or "norma localizada"
                return formatar_norma(dados)

else:  # pragma: no cover - ambiente sem crewai

    class BuscarJurisprudenciaTool:  # type: ignore[no-redef]
        ...

    class BuscarLegislacaoTool:  # type: ignore[no-redef]
        ...


def verificar_citacoes_do_texto(texto: str, *, limite: int = 6) -> list[dict[str, Any]]:
    """
    Varre o texto gerado e apura a vigência de cada norma citada.

    Existe porque "usar a ferramenta sempre que uma lei for citada" não pode
    depender de o agente lembrar de chamá-la. Em execução real ele chamou numa
    geração e não chamou na seguinte; o requisito, porém, é sobre o texto
    produzido, não sobre a disposição do modelo. Aqui o gatilho é o próprio
    texto: se a citação está lá, a verificação acontece.

    Complementa as tools sem duplicá-las — o que o agente já consultou é
    pulado.

    Returns:
        Uma ficha por norma citada ainda não verificada nesta execução.
    """
    citacoes = [c for c in extrair_citacoes(texto, limite=limite) if c.identificavel]
    if not citacoes:
        return []

    ja_vistas = {(d.get("norma"), d.get("artigo")) for d in _LEGISLACAO_STORE}
    novas: list[dict[str, Any]] = []

    with _LOG.bloco("VERIFICAÇÃO DE LEGISLAÇÃO CITADA", f"{len(citacoes)} citação(ões)") as bloco:
        for citacao in citacoes:
            rotulo = str(citacao)
            with ResearchLog.fonte(bloco, rotulo[:34], rotulo) as registro:
                try:
                    dados = executar_async(consultar_legislacao(rotulo, citacao.artigo or ""))
                except Exception as e:  # noqa: BLE001 - verificação não derruba a geração
                    registro.falhar(f"{type(e).__name__}: {e}")
                    continue

                # `origem` fica em branco: cada ficha compõe Senado e Planalto,
                # que podem vir um da rede e outro do disco. Declarar uma das
                # duas seria inventar precisão que o registro não tem.
                registro.concluir(1, unidade="norma", origem="—")

                if (dados.get("norma"), dados.get("artigo")) in ja_vistas:
                    registro.detalhe = "já verificada pelo agente"
                    continue

                registro.detalhe = dados.get("situacao") or "sem artigo para apurar"
                _LEGISLACAO_STORE.append(dados)
                novas.append(dados)

        revogados = [d for d in novas if d.get("revogado")]
        bloco.resumo = f"{len(novas)} verificada(s)" + (
            f" · 🚫 {len(revogados)} revogada(s)" if revogados else " · todas vigentes"
        )

    return novas


def criar_ferramentas_juridicas() -> list[Any]:
    """As duas ferramentas, ou lista vazia quando o CrewAI não está disponível."""
    if not CREWAI_AVAILABLE:
        return []
    return [BuscarJurisprudenciaTool(), BuscarLegislacaoTool()]
