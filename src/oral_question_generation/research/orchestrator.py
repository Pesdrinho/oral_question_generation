"""
Orquestração da pesquisa jurídica.

Encadeia descoberta → recuperação → verificação → bundle, consultando as fontes
em ordem de autoridade e parando quando já há lastro suficiente.

Degradação é explícita: quando uma fonte oficial falha, o fato é registrado em
`fontes_com_falha` e a pesquisa segue com as demais. O que **não** acontece é a
falha virar silêncio — se ao final não houver material utilizável, o
orquestrador levanta erro em vez de devolver um bundle vazio.

Fontes, em ordem de autoridade decrescente:

- **corpus vetorial** — já recuperado, não custa rede;
- **STJ Dados Abertos** — inteiro teor oficial (`official_primary`);
- **jurisprudência por texto livre** — Exordial ou jurisprudencias.ai, conforme
  `JURISPRUDENCIA_FONTE_PRINCIPAL` (ver `fonte_jurisprudencia.py`). É o índice
  que falta ao STJ, que só publica dumps mensais. As duas são agregadores e
  nascem `secondary`: fonte oficial com inteiro teor ainda vence a âncora;
- **Senado Legis** — identidade e vigência das normas citadas;
- **DataJud** — só identidade processual; pulado sem chave.

O LexML saiu: seu endpoint SRU responde com página anti-bot há meses, e manter
uma fonte que falha em 100% das execuções só polui o relatório. O papel dele
— legislação federal — passou ao Senado, que é público e não tem desafio.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..log_utils.research_logger import BlocoPesquisa, ResearchLog
from ..models.evidence import EvidenceBundle, EvidenceItem, EvidencePolicy, politica_vigente
from ..tools.exceptions import SourceEmptyError, SourceError
from .evidence_builder import (
    EvidenceBuilderError,
    bundle_tem_lastro_suficiente,
    chunk_para_evidencia,
    construir_bundle,
)
from .fonte_jurisprudencia import EXORDIAL, FonteJurisprudencia
from .jurisprudence_ranking import (
    CandidatoRanqueado,
    RoteamentoTribunal,
    planejar_consultas,
    planejar_tentativas,
    ranquear_candidatos,
    rotear_tribunais,
)
from .sources.datajud import DataJudClient
from .sources.planalto import PlanaltoClient
from .sources.senado_legis import SenadoLegisClient
from .sources.stj_open_data import STJOpenDataClient


@dataclass
class RelatorioPesquisa:
    """O que cada fonte produziu — a trilha de auditoria da pesquisa."""

    consulta: str
    discipline: str
    itens: list[EvidenceItem] = field(default_factory=list)
    fontes_consultadas: list[str] = field(default_factory=list)
    fontes_com_falha: dict[str, str] = field(default_factory=dict)
    fontes_vazias: list[str] = field(default_factory=list)
    bloco: BlocoPesquisa | None = None
    # debug: dados brutos do jurisprudencias.ai para rastreabilidade
    jurisprudencias_ai_query: str = ""
    jurisprudencias_ai_roteamento: dict[str, Any] = field(default_factory=dict)
    jurisprudencias_ai_tentativas: list[dict[str, Any]] = field(default_factory=list)
    jurisprudencias_ai_itens: list[dict] = field(default_factory=list)
    jurisprudencias_ai_erro: str = ""
    # Qual base respondeu, reserva, créditos e orçamento (ver FonteJurisprudencia).
    # Os campos `jurisprudencias_ai_*` acima guardam a trilha da busca de
    # jurisprudência qualquer que seja a fonte; o nome ficou por compatibilidade.
    jurisprudencia_fonte: dict[str, Any] = field(default_factory=dict)
    # Outras ementas do mesmo ranking, já pagas na busca, que ficariam
    # descartadas. Entram no bundle como apoio; a âncora continua única.
    jurisprudencia_complementar: list[EvidenceItem] = field(default_factory=list)

    @property
    def tem_material(self) -> bool:
        return bool(self.itens)

    @property
    def palavras(self) -> int:
        return sum(i.palavras for i in self.itens)

    @property
    def jurisprudencia(self) -> list[EvidenceItem]:
        """Só os julgados — o que a geração deve manter em contexto."""
        return [i for i in self.itens if i.source_type == "judgment"]

    def resumo(self) -> str:
        """A árvore do bloco quando há log; o resumo textual como reserva."""
        if self.bloco is not None:
            return self.bloco.render()
        linhas = [
            f"🔎 '{self.consulta}' | {self.discipline}",
            f"   {len(self.itens)} item(ns), {self.palavras} palavras",
            f"   consultadas: {', '.join(self.fontes_consultadas) or 'nenhuma'}",
        ]
        if self.fontes_vazias:
            linhas.append(f"   sem resultado: {', '.join(self.fontes_vazias)}")
        for fonte, motivo in self.fontes_com_falha.items():
            linhas.append(f"   falhou: {fonte} — {motivo}")
        return "\n".join(linhas)


class ResearchOrchestrator:
    """Coordena as fontes e entrega um `EvidenceBundle` congelado."""

    def __init__(
        self,
        stj: STJOpenDataClient | None = None,
        datajud: DataJudClient | None = None,
        senado: SenadoLegisClient | None = None,
        jurisprudencias: Any | None = None,
        planalto: PlanaltoClient | None = None,
        politica: EvidencePolicy | None = None,
        log: ResearchLog | None = None,
    ) -> None:
        self.stj = stj or STJOpenDataClient(usar_cache=False)
        self.datajud = datajud or DataJudClient(usar_cache=False)
        self.senado = senado or SenadoLegisClient(usar_cache=False)
        # Fachada com fonte principal, reserva e orçamento por geração. Um
        # cliente injetado (testes) é usado como está.
        self.jurisprudencias = jurisprudencias or FonteJurisprudencia()
        self.planalto = planalto or PlanaltoClient(usar_cache=False)
        self.politica = politica or politica_vigente()
        self.log = log or ResearchLog()

    async def fechar(self) -> None:
        for cliente in (self.stj, self.datajud, self.senado, self.jurisprudencias, self.planalto):
            await cliente.fechar()

    async def __aenter__(self) -> ResearchOrchestrator:
        return self

    async def __aexit__(self, *_exc) -> None:
        await self.fechar()

    @staticmethod
    def _debug_ranking(
        ranking: list[CandidatoRanqueado],
        selecionado: EvidenceItem | None = None,
    ) -> list[dict[str, Any]]:
        return [
            {
                "id": candidato.item.evidence_id,
                "titulo": candidato.item.title,
                "tribunal": candidato.item.tribunal,
                "processo": candidato.item.process_number,
                "palavras": candidato.item.palavras,
                "score": candidato.score,
                "criterios": candidato.criterios,
                "penalidades": list(candidato.penalidades),
                "selecionado": bool(
                    selecionado
                    and candidato.item.process_number == selecionado.process_number
                    and candidato.item.tribunal == selecionado.tribunal
                ),
            }
            for candidato in ranking
        ]

    async def _selecionar_jurisprudencia(
        self,
        relatorio: RelatorioPesquisa,
        bloco: BlocoPesquisa,
        consulta: str,
        discipline: str,
        rota: RoteamentoTribunal,
    ) -> EvidenceItem | None:
        """Busca candidatos com fallback específico e devolve um vencedor."""
        nome = self._nome_fonte_juris()
        relatorio.fontes_consultadas.append(nome)
        relatorio.jurisprudencias_ai_query = consulta
        antes = getattr(self.jurisprudencias, "chamadas_rede", 0)
        consultas = planejar_consultas(consulta)
        tentativas = planejar_tentativas(consultas, rota)
        tribunal = rota.primario
        consulta_enviada = consulta

        with ResearchLog.fonte(bloco, nome, consulta) as registro:
            try:
                for indice, (tribunal, consulta_enviada) in enumerate(tentativas):
                    try:
                        candidatos = await self.jurisprudencias.buscar_decisoes(
                            consulta_enviada,
                            tribunal=tribunal,
                            limite=10,
                            discipline=discipline,
                        )
                    except SourceEmptyError:
                        relatorio.jurisprudencias_ai_tentativas.append(
                            {
                                "query": consulta_enviada,
                                "tribunal": tribunal.upper(),
                                "status": "api_vazia",
                                "candidatos": 0,
                            }
                        )
                        cota = getattr(self.jurisprudencias, "cota", None)
                        if indice < len(tentativas) - 1 and getattr(cota, "restante", None) == 0:
                            relatorio.jurisprudencias_ai_erro = (
                                "API sem resultados; fallback não executado porque "
                                "a cota de busca se esgotou"
                            )
                            break
                        continue

                    ranking_inicial = ranquear_candidatos(candidatos, consulta_enviada)
                    if not ranking_inicial:
                        relatorio.jurisprudencias_ai_tentativas.append(
                            {
                                "query": consulta_enviada,
                                "tribunal": tribunal.upper(),
                                "status": "ranking_descartou_todos",
                                "candidatos": len(candidatos),
                            }
                        )
                        continue

                    detalhados: list[EvidenceItem] = []
                    # A listagem da Exordial já traz a ementa e cada detalhe
                    # custa: detalha só o primeiro do ranking, pelo ID da base.
                    a_detalhar = (
                        ranking_inicial[:1]
                        if self._fonte_e_exordial(candidatos)
                        else ranking_inicial[:3]
                    )
                    for candidato in a_detalhar:
                        identificador = (
                            (
                                candidato.item.metadata.get("exordial_id")
                                if candidato.item.metadata.get("fonte") == "exordial"
                                else None
                            )
                            or candidato.item.process_number
                            or candidato.item.title
                        )
                        try:
                            detalhados.append(
                                await self.jurisprudencias.consultar_decisao(
                                    identificador,
                                    tribunal=tribunal,
                                    discipline=discipline,
                                )
                            )
                        except (SourceError, AttributeError):
                            detalhados.append(candidato.item)
                    detalhados.extend(c.item for c in ranking_inicial[len(a_detalhar) : 3])

                    ranking_final = ranquear_candidatos(detalhados, consulta_enviada)
                    selecionado = (
                        ranking_final[0].item if ranking_final else ranking_inicial[0].item
                    )
                    relatorio.jurisprudencia_complementar = self._complementares(
                        ranking_inicial, selecionado
                    )
                    relatorio.jurisprudencias_ai_itens = self._debug_ranking(
                        ranking_inicial,
                        selecionado,
                    )
                    relatorio.jurisprudencias_ai_tentativas.append(
                        {
                            "query": consulta_enviada,
                            "tribunal": tribunal.upper(),
                            "status": "selecionada",
                            "candidatos": len(candidatos),
                            "processo": selecionado.process_number,
                        }
                    )

                    depois = getattr(self.jurisprudencias, "chamadas_rede", 0)
                    registro.concluir(
                        1,
                        unidade=f"acórdão selecionado entre {len(candidatos)} candidatos",
                        origem="rede" if depois > antes else "cache",
                    )
                    return selecionado

                relatorio.fontes_vazias.append(nome)
                if not relatorio.jurisprudencias_ai_erro:
                    status = {
                        tentativa["status"] for tentativa in relatorio.jurisprudencias_ai_tentativas
                    }
                    relatorio.jurisprudencias_ai_erro = (
                        "API sem resultados após tentativas controladas"
                        if status == {"api_vazia"}
                        else "candidatos retornados, mas descartados pelo ranking local"
                        if status == {"ranking_descartou_todos"}
                        else "sem candidatos utilizáveis após tentativas controladas"
                    )
                registro.vazio(relatorio.jurisprudencias_ai_erro)
            except SourceError as e:
                relatorio.fontes_com_falha[nome] = e.detail or str(e)
                relatorio.jurisprudencias_ai_erro = e.detail or str(e)
                relatorio.jurisprudencias_ai_tentativas.append(
                    {
                        "query": consulta_enviada,
                        "tribunal": tribunal.upper(),
                        "status": "falha_fonte",
                        "erro": e.detail or str(e),
                    }
                )
                registro.falhar(e.detail or str(e))
            except Exception as e:  # noqa: BLE001 - fonte não derruba a pesquisa
                motivo = f"{type(e).__name__}: {e}"
                relatorio.fontes_com_falha[nome] = motivo
                relatorio.jurisprudencias_ai_erro = motivo
                registro.falhar(motivo)
        return None

    async def _adicionar_julgado_selecionado(
        self,
        relatorio: RelatorioPesquisa,
        bloco: BlocoPesquisa,
        selecionado: EvidenceItem,
        discipline: str,
    ) -> None:
        """Enriquece por identidade exata no STJ ou mantém a ementa selecionada."""
        if (selecionado.tribunal or "").upper() != "STJ" or not hasattr(
            self.stj, "consultar_inteiro_teor"
        ):
            relatorio.itens.append(selecionado)
            return

        nome = "STJ Dados Abertos (íntegra exata)"
        relatorio.fontes_consultadas.append(nome)
        antes = getattr(self.stj, "chamadas_rede", 0)
        with ResearchLog.fonte(
            bloco,
            nome,
            selecionado.process_number or selecionado.title,
        ) as registro:
            try:
                enriquecido = await self.stj.consultar_inteiro_teor(
                    selecionado,
                    discipline=discipline,
                )
                relatorio.itens.append(enriquecido)
                depois = getattr(self.stj, "chamadas_rede", 0)
                registro.concluir(
                    1,
                    unidade="íntegra do mesmo documento",
                    origem="rede" if depois > antes else "cache",
                )
            except SourceEmptyError as e:
                relatorio.itens.append(selecionado)
                relatorio.fontes_vazias.append(nome)
                registro.vazio(f"{e.detail or 'não localizada'}; ementa mantida")
            except SourceError as e:
                relatorio.itens.append(selecionado)
                relatorio.fontes_com_falha[nome] = e.detail or str(e)
                registro.falhar(f"{e.detail or str(e)}; ementa mantida")
            except Exception as e:  # noqa: BLE001 - enriquecimento é opcional
                relatorio.itens.append(selecionado)
                motivo = f"{type(e).__name__}: {e}"
                relatorio.fontes_com_falha[nome] = motivo
                registro.falhar(f"{motivo}; ementa mantida")

    async def pesquisar(
        self,
        consulta: str,
        *,
        discipline: str,
        chunks_corpus: list[dict[str, Any]] | None = None,
        consulta_jurisprudencia: str = "",
        orgao_stj: str = "CORTE ESPECIAL",
        limite_por_fonte: int = 3,
    ) -> RelatorioPesquisa:
        """
        Consulta as fontes disponíveis e reúne o material.

        `consulta_jurisprudencia` é a query formulada pelo agente; sem ela, a
        busca de jurisprudência cai para `consulta`. A distinção existe porque
        o agente sabe o recorte temático pedido e produz query melhor que o
        nome cru da disciplina.
        """
        with self.log.bloco("PESQUISA", f"{discipline} · '{consulta[:48]}'") as bloco:
            return await self._pesquisar_no_bloco(
                bloco,
                consulta,
                discipline=discipline,
                chunks_corpus=chunks_corpus,
                consulta_jurisprudencia=consulta_jurisprudencia,
                orgao_stj=orgao_stj,
                limite_por_fonte=limite_por_fonte,
            )

    async def _pesquisar_no_bloco(
        self,
        bloco: BlocoPesquisa,
        consulta: str,
        *,
        discipline: str,
        chunks_corpus: list[dict[str, Any]] | None = None,
        consulta_jurisprudencia: str = "",
        orgao_stj: str = "CORTE ESPECIAL",
        limite_por_fonte: int = 3,
    ) -> RelatorioPesquisa:
        """
        Consulta as fontes dentro de um bloco de log já aberto.

        Separado de `pesquisar` porque o bloco só é impresso ao fechar, e o
        rodapé precisa mencionar o bundle — que só existe depois. Quem chama
        `montar_bundle` mantém o bloco aberto até lá.
        """
        relatorio = RelatorioPesquisa(consulta=consulta, discipline=discipline, bloco=bloco)

        if chunks_corpus:
            with ResearchLog.fonte(bloco, "corpus vetorial", consulta) as registro:
                itens = [chunk_para_evidencia(c, discipline) for c in chunks_corpus]
                relatorio.itens.extend(itens)
                relatorio.fontes_consultadas.append("corpus vetorial")
                registro.concluir(len(itens), unidade="trechos", origem="cache")

        # Jurisprudencias.ai descobre candidatos; somente o vencedor do ranking
        # segue para o bundle. Para STJ, tenta-se recuperar a íntegra do mesmo
        # documento por identidade, nunca por outra busca temática.
        consulta_juris = consulta_jurisprudencia.strip() or consulta
        rota = rotear_tribunais(discipline, consulta_juris)
        relatorio.jurisprudencias_ai_roteamento = rota.para_debug()
        selecionado: EvidenceItem | None = None
        if self.jurisprudencias.configurado:
            selecionado = await self._selecionar_jurisprudencia(
                relatorio,
                bloco,
                consulta_juris,
                discipline,
                rota,
            )
        else:
            self._pular(relatorio, bloco, self._nome_fonte_juris(), "sem token, pulado")
            relatorio.jurisprudencias_ai_erro = "sem token"
        if hasattr(self.jurisprudencias, "auditoria"):
            relatorio.jurisprudencia_fonte = self.jurisprudencias.auditoria()

        if selecionado is not None:
            await self._adicionar_julgado_selecionado(
                relatorio,
                bloco,
                selecionado,
                discipline,
            )
            relatorio.itens.extend(relatorio.jurisprudencia_complementar)
        else:
            cortes_da_rota = {rota.primario, rota.fallback}
            if "stj" in cortes_da_rota:
                await self._consultar(
                    relatorio,
                    bloco,
                    "STJ Dados Abertos",
                    consulta,
                    self.stj.buscar_acordaos(
                        consulta, orgao=orgao_stj, limite=1, discipline=discipline
                    ),
                    cliente=self.stj,
                    unidade="acórdãos",
                )
            else:
                self._pular(
                    relatorio,
                    bloco,
                    "STJ Dados Abertos",
                    "STJ fora da rota calculada",
                )

        await self._consultar(
            relatorio,
            bloco,
            "Senado Legis",
            consulta,
            self.senado.buscar_normas(consulta, limite=limite_por_fonte, discipline=discipline),
            cliente=self.senado,
            unidade="normas",
        )

        # DataJud só agrega identidade processual; sem chave, é pulado sem ruído.
        if self.datajud.configurado:
            await self._consultar(
                relatorio,
                bloco,
                "DataJud",
                consulta,
                self.datajud.buscar_processos(limite=limite_por_fonte),
                cliente=self.datajud,
                unidade="processos",
            )
        else:
            self._pular(relatorio, bloco, "DataJud", "sem chave, pulado")

        bloco.resumo = f"{len(relatorio.itens)} item(ns) · {relatorio.palavras} palavras"

        return relatorio

    # Quantas ementas extras do ranking seguem para o bundle. Duas bastam para
    # dar contraponto sem convidar o gerador a misturar casos.
    MAX_COMPLEMENTARES = 2

    @classmethod
    def _complementares(
        cls, ranking: list[CandidatoRanqueado], selecionado: EvidenceItem
    ) -> list[EvidenceItem]:
        """
        Até `MAX_COMPLEMENTARES` candidatos que passaram no ranking, sem custo extra.

        Só itens com texto e identificação, de processo diferente do escolhido
        e marcados como complementares: nunca disputam a âncora com o vencedor.
        """
        escolhidos: list[EvidenceItem] = []
        processos = {selecionado.process_number, selecionado.evidence_id}
        for candidato in ranking:
            item = candidato.item
            if item.evidence_id in processos or item.process_number in processos:
                continue
            if not item.full_text.strip():
                continue
            escolhidos.append(
                item.model_copy(
                    update={
                        "metadata": {
                            **item.metadata,
                            "papel_no_bundle": "complementar",
                            "ranking_score": round(candidato.score, 2),
                        }
                    }
                )
            )
            processos.update({item.process_number, item.evidence_id})
            if len(escolhidos) >= cls.MAX_COMPLEMENTARES:
                break
        return escolhidos

    def _nome_fonte_juris(self) -> str:
        """Nome no log e no relatório: a fonte que respondeu, ou a principal."""
        return str(getattr(self.jurisprudencias, "nome_exibicao", None) or "jurisprudencias.ai")

    @staticmethod
    def _fonte_e_exordial(candidatos: list[EvidenceItem]) -> bool:
        return bool(candidatos) and candidatos[0].metadata.get("fonte") == EXORDIAL

    @staticmethod
    def _pular(relatorio: RelatorioPesquisa, bloco: BlocoPesquisa, nome: str, motivo: str) -> None:
        """Registra uma fonte deliberadamente não consultada."""
        with ResearchLog.fonte(bloco, nome) as registro:
            registro.pular(motivo)

    @staticmethod
    async def _consultar(
        relatorio: RelatorioPesquisa,
        bloco: BlocoPesquisa,
        nome: str,
        consulta: str,
        coroutine,
        *,
        cliente: Any = None,
        unidade: str = "itens",
    ) -> None:
        """Executa uma fonte, registrando vazio e falha de formas distintas."""
        relatorio.fontes_consultadas.append(nome)
        antes = getattr(cliente, "chamadas_rede", 0)
        with ResearchLog.fonte(bloco, nome, consulta) as registro:
            try:
                itens = await coroutine
                relatorio.itens.extend(itens)
                depois = getattr(cliente, "chamadas_rede", 0)
                registro.concluir(
                    len(itens),
                    unidade=unidade,
                    origem="rede" if depois > antes else "cache",
                )
            except SourceEmptyError as e:
                relatorio.fontes_vazias.append(nome)
                registro.vazio(e.detail or "sem resultados")
            except SourceError as e:
                relatorio.fontes_com_falha[nome] = e.detail or str(e)
                registro.falhar(e.detail or str(e))
            except Exception as e:  # noqa: BLE001 - fonte não pode derrubar a pesquisa
                motivo = f"{type(e).__name__}: {e}"
                relatorio.fontes_com_falha[nome] = motivo
                registro.falhar(motivo)

    async def montar_bundle(
        self,
        consulta: str,
        *,
        discipline: str,
        chunks_corpus: list[dict[str, Any]] | None = None,
        consulta_jurisprudencia: str = "",
        orgao_stj: str = "CORTE ESPECIAL",
        research_model: str = "",
    ) -> tuple[EvidenceBundle, RelatorioPesquisa]:
        """
        Pesquisa e monta o bundle congelado.

        Raises:
            EvidenceBuilderError: nenhuma fonte produziu material utilizável.
        """
        # O bloco engloba a montagem para que a árvore impressa já termine com
        # a linha do bundle — ler as fontes e o resultado em dois lugares
        # separados do log foi exatamente o que tornou a pesquisa invisível.
        with self.log.bloco("PESQUISA", f"{discipline} · '{consulta[:48]}'") as bloco:
            relatorio = await self._pesquisar_no_bloco(
                bloco,
                consulta,
                discipline=discipline,
                chunks_corpus=chunks_corpus,
                consulta_jurisprudencia=consulta_jurisprudencia,
                orgao_stj=orgao_stj,
            )

            if not relatorio.tem_material:
                detalhes = "; ".join(f"{k}: {v}" for k, v in relatorio.fontes_com_falha.items())
                bloco.resumo = "⛔ nenhuma evidência utilizável"
                raise EvidenceBuilderError(
                    f"nenhuma fonte produziu evidência para '{consulta}'. "
                    f"Vazias: {', '.join(relatorio.fontes_vazias) or 'nenhuma'}. "
                    f"Falhas: {detalhes or 'nenhuma'}"
                )

            bundle = construir_bundle(
                relatorio.itens,
                discipline=discipline,
                research_query=consulta,
                research_model=research_model,
                politica=self.politica,
            )

            suficiente, motivo = bundle_tem_lastro_suficiente(bundle)
            if not suficiente:
                # Não é erro: é um bundle magro, e quem consome precisa saber.
                relatorio.fontes_com_falha["lastro"] = motivo

            bloco.resumo = (
                f"bundle {bundle.bundle_id} · {len(bundle.items)} itens · "
                f"{bundle.palavras_totais} palavras · "
                f"{'lastro ok' if suficiente else '⚠️ lastro fino'} · "
                f"âncora: {bundle.anchor.title[:44]}"
            )

        return bundle, relatorio
