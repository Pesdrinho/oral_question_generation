"""
Aproveitamento do material recuperado no passo 2.

Duas otimizações aprovadas em 02/12/2026:

1. Ementas complementares: até duas do mesmo ranking (já pagas na busca)
   seguem para o bundle como apoio. Nunca disputam a âncora.
2. Normas citadas pelos julgados aceitos são conferidas no Senado/Planalto antes
   das crews, mesmo com o RAG fora do ar.

E a renderização do material de apoio respeita prioridade e orçamento de
palavras, para não diluir a âncora.
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import pytest

from src.oral_question_generation.context_preparer import (
    MAX_NORMAS_DOS_JULGADOS,
    GenerationContextPreparer,
    _citations_from_judgments,
)
from src.oral_question_generation.context_store import ContextStore
from src.oral_question_generation.log_utils.research_logger import BlocoPesquisa
from src.oral_question_generation.models.evidence import EvidenceItem
from src.oral_question_generation.research.evidence_builder import (
    construir_bundle,
    escolher_ancora,
)
from src.oral_question_generation.research.jurisprudence_ranking import CandidatoRanqueado
from src.oral_question_generation.research.orchestrator import (
    RelatorioPesquisa,
    ResearchOrchestrator,
)

pytestmark = pytest.mark.unit

TEMA = "contratação emergencial prorrogação contrato administrativo"
PATCH_RAG = "src.oral_question_generation.context_preparer.SupabaseVectorTool"
PATCH_ASYNC = "src.oral_question_generation.context_preparer.executar_async"


def _julgado(n: int, texto: str | None = None, palavras: int = 40, complementar=False):
    corpo = texto or (
        "A contratação emergencial e a prorrogação do contrato administrativo exigem "
        "motivação e limite temporal. "
    ) * max(1, palavras // 14)
    meta = {"fonte": "exordial"}
    if complementar:
        meta["papel_no_bundle"] = "complementar"
    return EvidenceItem(
        evidence_id=f"EXORDIAL:STJ:REsp {n}",
        source_type="judgment",
        authority_level="secondary",
        verification_status="content_verified",
        title=f"STJ REsp {n}",
        full_text=corpo,
        tribunal="STJ",
        process_number=f"REsp {n}",
        discipline="Direito Administrativo",
        metadata=meta,
    )


def _rag_fora():
    rag = Mock()
    rag._last_results = []
    rag._run.return_value = "ERRO NA BUSCA: name resolution failed"
    return rag


def _preparar(tmp_path, relatorio, norma=None, chamadas=None):
    def executar(coroutine):
        nome = coroutine.cr_code.co_name
        coroutine.close()
        if chamadas is not None:
            chamadas.append(nome)
        return norma if nome == "consultar_legislacao" else relatorio

    with (
        patch(PATCH_RAG, return_value=_rag_fora()),
        patch(PATCH_ASYNC, side_effect=executar),
    ):
        return GenerationContextPreparer(ContextStore(tmp_path)).prepare(
            "Direito Administrativo", research_query=TEMA
        )


class TestComplementares:
    def test_ate_dois_complementares_sem_repetir_o_vencedor(self):
        vencedor = _julgado(1)
        ranking = [CandidatoRanqueado(item=_julgado(i), score=50.0 - i) for i in range(1, 6)]

        extras = ResearchOrchestrator._complementares(ranking, vencedor)

        assert [e.process_number for e in extras] == ["REsp 2", "REsp 3"]
        assert all(e.metadata["papel_no_bundle"] == "complementar" for e in extras)
        assert "ranking_score" in extras[0].metadata

    def test_complementar_sem_texto_fica_de_fora(self):
        vencedor = _julgado(1)
        vazio = _julgado(2).model_copy(update={"full_text": "   "})
        ranking = [CandidatoRanqueado(item=vazio, score=40.0)]
        assert ResearchOrchestrator._complementares(ranking, vencedor) == []

    def test_complementar_nunca_vira_ancora_mesmo_sendo_maior(self):
        principal = _julgado(1, palavras=40)
        complementar_longo = _julgado(2, palavras=900, complementar=True)

        assert escolher_ancora([principal, complementar_longo], "corpus_anchored") is principal
        bundle = construir_bundle(
            [complementar_longo, principal], discipline="Direito Administrativo"
        )
        assert bundle.anchor.evidence_id == principal.evidence_id
        assert len(bundle.items) == 2

    def test_fonte_oficial_continua_vencendo_o_complementar(self):
        oficial = EvidenceItem(
            evidence_id="STJ:REsp 9",
            source_type="judgment",
            authority_level="official_primary",
            verification_status="content_verified",
            title="REsp 9 (inteiro teor)",
            full_text="Inteiro teor oficial sobre contratação emergencial. " * 30,
            official_url="https://processo.stj.jus.br/REsp9",
            tribunal="STJ",
            process_number="REsp 9",
            metadata={"fonte": "stj_dados_abertos"},
        )
        complementar = _julgado(2, palavras=900, complementar=True)
        assert escolher_ancora([complementar, oficial], "corpus_anchored") is oficial


class TestRenderizacaoDoApoio:
    def _bundle(self, *extras):
        principal = _julgado(1, palavras=60)
        return construir_bundle([principal, *extras], discipline="Direito Administrativo")

    def test_norma_vem_antes_da_ementa_complementar(self):
        norma = EvidenceItem(
            evidence_id="PLANALTO:LEI:14133:2021:art-75",
            source_type="statute",
            authority_level="official_primary",
            verification_status="content_verified",
            title="Lei nº 14.133/2021 — art. 75",
            full_text="É dispensável a licitação nos casos de emergência. " * 20,
            official_url="https://www.planalto.gov.br/l14133.htm",
            metadata={"fonte": "senado+planalto", "papel_no_bundle": "apoio_normativo"},
        )
        bundle = self._bundle(_julgado(2, complementar=True), norma)
        assert bundle.anchor.source_type == "judgment"

        texto = GenerationContextPreparer._render_support(bundle, bundle.anchor)

        assert texto.index("NORMA CONFERIDA") < texto.index("EMENTA COMPLEMENTAR")
        assert "nunca misture os fatos" in texto

    def test_orcamento_de_palavras_do_apoio(self):
        extras = [_julgado(i, palavras=2000, complementar=True) for i in range(2, 6)]
        bundle = self._bundle(*extras)

        texto = GenerationContextPreparer._render_support(bundle, bundle.anchor)

        assert len(texto.split()) <= GenerationContextPreparer.MAX_PALAVRAS_APOIO + 120
        assert texto.count("[...]") >= 1

    def test_prompt_traz_apoio_rotulado_e_ancora_intacta(self):
        bundle = self._bundle(_julgado(2, complementar=True))
        prompt = GenerationContextPreparer._render_prompt_context(
            "Direito Administrativo", TEMA, bundle
        )
        assert f"EVIDENCE_ID: {bundle.anchor.evidence_id}" in prompt
        assert "MATERIAL COMPLEMENTAR DA MESMA PESQUISA:" in prompt
        assert "EXORDIAL:STJ:REsp 2" in prompt


class TestNormasDosJulgados:
    NORMA_VIGENTE = {
        "norma": "Lei nº 14.133 de 01/04/2021",
        "referencia": "Lei nº 14.133/2021",
        "sigla": "LEI",
        "numero": "14133",
        "ano": "2021",
        "artigo": "75",
        "situacao": "VIGENTE",
        "revogado": False,
        "url_texto": "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2021/lei/l14133.htm",
        "texto": "Art. 75. É dispensável a licitação nos casos de emergência. " * 12,
    }

    def test_citacoes_da_ancora_vem_antes_das_complementares(self):
        ancora = _julgado(
            1, texto="Aplica-se o art. 75 da Lei nº 14.133/2021 à contratação emergencial. " * 5
        )
        complementar = _julgado(
            2,
            texto="Viola o art. 37 da Constituição Federal a prorrogação sem licitação. " * 5,
            complementar=True,
        )
        citacoes = _citations_from_judgments([complementar, ancora])

        assert str(citacoes[0]).startswith("Lei")
        assert len(citacoes) <= MAX_NORMAS_DOS_JULGADOS

    def test_rag_fora_e_norma_da_ancora_e_conferida_antes_das_crews(self, tmp_path):
        ancora = _julgado(
            1,
            texto=(
                "A contratação emergencial e a prorrogação do contrato administrativo "
                "observam o art. 75, VIII, da Lei nº 14.133/2021, vedada a prorrogação. "
            )
            * 8,
        )
        relatorio = RelatorioPesquisa(
            consulta=TEMA,
            discipline="Direito Administrativo",
            itens=[ancora],
            bloco=BlocoPesquisa(titulo="PESQUISA"),
        )
        chamadas: list[str] = []

        contexto = _preparar(tmp_path, relatorio, self.NORMA_VIGENTE, chamadas)

        assert "consultar_legislacao" in chamadas
        resultado = next(
            r
            for r in contexto.tool_results
            if r.tool == "senado_planalto_legislation_from_judgments"
        )
        assert resultado.status == "ok" and resultado.accepted_count == 1
        normas = [i for i in contexto.bundle.items if i.source_type == "statute"]
        assert normas
        assert normas[0].metadata["relevance_basis"] == "citation_from_accepted_judgment"
        # A norma citada pelo julgado é apoio: o acórdão continua sendo a âncora.
        assert contexto.bundle.anchor.evidence_id == ancora.evidence_id
        assert normas[0].metadata["papel_no_bundle"] == "apoio_normativo"
        assert "NORMA CONFERIDA" in contexto.prompt_context

    def test_norma_revogada_citada_pela_ancora_e_rejeitada_com_motivo(self, tmp_path):
        ancora = _julgado(
            1,
            texto=(
                "A contratação emergencial e a prorrogação do contrato administrativo "
                "observavam o art. 24 da Lei nº 8.666/1993. "
            )
            * 8,
        )
        relatorio = RelatorioPesquisa(
            consulta=TEMA,
            discipline="Direito Administrativo",
            itens=[ancora],
            bloco=BlocoPesquisa(titulo="PESQUISA"),
        )
        revogada = {
            **self.NORMA_VIGENTE,
            "norma": "Lei nº 8.666 de 21/06/1993",
            "numero": "8666",
            "ano": "1993",
            "artigo": "24",
            "revogado": True,
        }

        contexto = _preparar(tmp_path, relatorio, revogada)

        resultado = next(
            r
            for r in contexto.tool_results
            if r.tool == "senado_planalto_legislation_from_judgments"
        )
        assert resultado.status == "failed"
        assert resultado.rejected_items[0].reason == "dispositivo revogado"
        assert not [i for i in contexto.bundle.items if i.source_type == "statute"]

    def test_sem_citacao_nos_julgados_nao_consulta_legislacao(self, tmp_path):
        relatorio = RelatorioPesquisa(
            consulta=TEMA,
            discipline="Direito Administrativo",
            itens=[_julgado(1)],
            bloco=BlocoPesquisa(titulo="PESQUISA"),
        )
        chamadas: list[str] = []

        contexto = _preparar(tmp_path, relatorio, chamadas=chamadas)

        assert "consultar_legislacao" not in chamadas
        assert not any(
            r.tool == "senado_planalto_legislation_from_judgments" for r in contexto.tool_results
        )
