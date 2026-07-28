"""
Orquestração da pesquisa jurídica.

Encadeia descoberta → recuperação → verificação → bundle, consultando as fontes
em ordem de autoridade e parando quando já há lastro suficiente.

Degradação é explícita: quando uma fonte oficial falha, o fato é registrado em
`fontes_com_falha` e a pesquisa segue com as demais. O que **não** acontece é a
falha virar silêncio — se ao final não houver material utilizável, o
orquestrador levanta erro em vez de devolver um bundle vazio.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..models.evidence import EvidenceBundle, EvidenceItem, EvidencePolicy, politica_vigente
from ..tools.exceptions import SourceEmptyError, SourceError
from .evidence_builder import (
    EvidenceBuilderError,
    bundle_tem_lastro_suficiente,
    chunk_para_evidencia,
    construir_bundle,
)
from .sources.datajud import DataJudClient
from .sources.lexml import LexMLClient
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

    @property
    def tem_material(self) -> bool:
        return bool(self.itens)

    @property
    def palavras(self) -> int:
        return sum(i.palavras for i in self.itens)

    def resumo(self) -> str:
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
        lexml: LexMLClient | None = None,
        politica: EvidencePolicy | None = None,
    ) -> None:
        self.stj = stj or STJOpenDataClient()
        self.datajud = datajud or DataJudClient()
        self.lexml = lexml or LexMLClient()
        self.politica = politica or politica_vigente()

    async def fechar(self) -> None:
        for cliente in (self.stj, self.datajud, self.lexml):
            await cliente.fechar()

    async def __aenter__(self) -> ResearchOrchestrator:
        return self

    async def __aexit__(self, *_exc) -> None:
        await self.fechar()

    async def pesquisar(
        self,
        consulta: str,
        *,
        discipline: str,
        chunks_corpus: list[dict[str, Any]] | None = None,
        orgao_stj: str = "CORTE ESPECIAL",
        limite_por_fonte: int = 3,
    ) -> RelatorioPesquisa:
        """
        Consulta as fontes disponíveis e reúne o material.

        O corpus próprio entra primeiro quando fornecido, porque já foi
        recuperado e não custa rede; as fontes oficiais complementam com
        material de autoridade superior.
        """
        relatorio = RelatorioPesquisa(consulta=consulta, discipline=discipline)

        for chunk in chunks_corpus or []:
            relatorio.itens.append(chunk_para_evidencia(chunk, discipline))
        if chunks_corpus:
            relatorio.fontes_consultadas.append("corpus vetorial")

        await self._consultar(
            relatorio,
            "STJ Dados Abertos",
            self.stj.buscar_acordaos(
                consulta, orgao=orgao_stj, limite=limite_por_fonte, discipline=discipline
            ),
        )

        # DataJud só agrega identidade processual; sem chave, é pulado sem ruído.
        if self.datajud.configurado:
            await self._consultar(
                relatorio,
                "DataJud",
                self.datajud.buscar_processos(limite=limite_por_fonte),
            )

        await self._consultar(
            relatorio,
            "LexML",
            self.lexml.buscar_normas(consulta, limite=limite_por_fonte, discipline=discipline),
        )

        return relatorio

    @staticmethod
    async def _consultar(relatorio: RelatorioPesquisa, nome: str, coroutine) -> None:
        """Executa uma fonte, registrando vazio e falha de formas distintas."""
        relatorio.fontes_consultadas.append(nome)
        try:
            relatorio.itens.extend(await coroutine)
        except SourceEmptyError:
            relatorio.fontes_vazias.append(nome)
        except SourceError as e:
            relatorio.fontes_com_falha[nome] = e.detail or str(e)
        except Exception as e:  # noqa: BLE001 - fonte não pode derrubar a pesquisa
            relatorio.fontes_com_falha[nome] = f"{type(e).__name__}: {e}"

    async def montar_bundle(
        self,
        consulta: str,
        *,
        discipline: str,
        chunks_corpus: list[dict[str, Any]] | None = None,
        orgao_stj: str = "CORTE ESPECIAL",
        research_model: str = "",
    ) -> tuple[EvidenceBundle, RelatorioPesquisa]:
        """
        Pesquisa e monta o bundle congelado.

        Raises:
            EvidenceBuilderError: nenhuma fonte produziu material utilizável.
        """
        relatorio = await self.pesquisar(
            consulta,
            discipline=discipline,
            chunks_corpus=chunks_corpus,
            orgao_stj=orgao_stj,
        )

        if not relatorio.tem_material:
            detalhes = "; ".join(f"{k}: {v}" for k, v in relatorio.fontes_com_falha.items())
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

        return bundle, relatorio
