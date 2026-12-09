"""
Aproveitamento do material recuperado no passo 2.

Todas as fontes confiáveis entram no material com o mesmo peso: não há âncora,
item complementar nem ordem de autoridade. Normas citadas pelos julgados
aceitos são conferidas no Senado/Planalto antes das crews, mesmo com o RAG fora
do ar. Quando o material passa do teto, só os textos longos são reduzidos — por
partes do acórdão, sem perder ementa nem dispositivo.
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
from src.oral_question_generation.research.evidence_builder import construir_bundle
from src.oral_question_generation.research.material import (
    SEM_MATERIAL,
    distribuir_orcamento,
    reduzir_por_partes,
    renderizar_material,
)
from src.oral_question_generation.research.orchestrator import RelatorioPesquisa

pytestmark = pytest.mark.unit

TEMA = "contratação emergencial prorrogação contrato administrativo"
PATCH_RAG = "src.oral_question_generation.context_preparer.SupabaseVectorTool"
PATCH_ASYNC = "src.oral_question_generation.context_preparer.executar_async"


def _julgado(n: int, texto: str | None = None, palavras: int = 40):
    corpo = texto or (
        "A contratação emergencial e a prorrogação do contrato administrativo exigem "
        "motivação e limite temporal. "
    ) * max(1, palavras // 14)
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
        metadata={"fonte": "exordial"},
    )


def _norma(texto: str = "É dispensável a licitação nos casos de emergência. " * 20):
    return EvidenceItem(
        evidence_id="PLANALTO:LEI:14133:2021:art-75",
        source_type="statute",
        authority_level="official_primary",
        verification_status="content_verified",
        title="Lei nº 14.133/2021 — art. 75",
        full_text=texto,
        official_url="https://www.planalto.gov.br/l14133.htm",
        metadata={"fonte": "senado+planalto"},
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


class TestMaterialSemPesos:
    def test_todas_as_fontes_entram_no_prompt_na_ordem_de_recuperacao(self):
        norma = _norma()
        bundle = construir_bundle(
            [norma, _julgado(1), _julgado(2)], discipline="Direito Administrativo"
        )
        texto = renderizar_material(bundle)

        posicoes = [texto.index(i.evidence_id) for i in bundle.items]
        assert posicoes == sorted(posicoes)
        assert "[FONTE 1] NORMA" in texto
        assert "[FONTE 3] JULGADO" in texto
        assert "3 fonte(s) confiável(is), todas no mesmo nível" in texto

    def test_nenhum_rotulo_de_ancora_ou_prioridade(self):
        bundle = construir_bundle([_julgado(1), _norma()], discipline="Direito Administrativo")
        prompt = GenerationContextPreparer._render_prompt_context(
            "Direito Administrativo", TEMA, bundle
        ).lower()
        for proibido in ("âncora", "ancora", "complementar", "principal", "prioridade"):
            assert proibido not in prompt, proibido

    def test_textos_curtos_entram_inteiros(self):
        bundle = construir_bundle([_julgado(1), _julgado(2)], discipline="Direito Administrativo")
        texto = renderizar_material(bundle)
        for item in bundle.items:
            assert item.full_text.strip() in texto
        assert "[...]" not in texto

    def test_teto_reduz_so_os_longos_sem_ordem_entre_eles(self):
        assert distribuir_orcamento([100, 3000, 3000], 2100) == [100, 1000, 1000]
        assert distribuir_orcamento([100, 200], 2100) == [100, 200]

    def test_sem_bundle_avisa_para_nao_citar_de_memoria(self):
        assert renderizar_material(None) == SEM_MATERIAL
        assert "NÃO cite" in SEM_MATERIAL


class TestCortePorPartes:
    INTEIRO_TEOR = (
        "EMENTA\nADMINISTRATIVO. CONTRATAÇÃO EMERGENCIAL. Prorrogação vedada.\n\n"
        "RELATÓRIO\n" + "O recorrente narra os fatos e alega nulidade do contrato. " * 120 + "\n\n"
        "VOTO\n" + "A prorrogação de contrato emergencial é vedada pela lei. " * 40 + "\n\n"
        "ACÓRDÃO\nA Turma, por unanimidade, negou provimento ao recurso."
    )

    def test_relatorio_sai_primeiro_e_ementa_e_acordao_ficam(self):
        reduzido = reduzir_por_partes(self.INTEIRO_TEOR, 600)

        assert "EMENTA\nADMINISTRATIVO. CONTRATAÇÃO EMERGENCIAL" in reduzido
        assert "negou provimento ao recurso" in reduzido
        assert "RELATÓRIO\n[...] (omitido por tamanho)" in reduzido
        assert "A prorrogação de contrato emergencial é vedada" in reduzido

    def test_partes_decisorias_nunca_sao_cortadas_mesmo_acima_do_teto(self):
        reduzido = reduzir_por_partes(self.INTEIRO_TEOR, 50)
        assert "EMENTA" in reduzido and "negou provimento" in reduzido

    def test_ementa_e_decisao_enormes_respeitam_teto_maximo(self):
        """Acórdão com só ementa e decisão (STJ Dados Abertos) não pode furar o teto."""
        texto = "EMENTA:\n" + "Ementa longa. " * 1200 + "\n\nDECISÃO:\n" + "Decisão final. " * 300
        reduzido = reduzir_por_partes(texto, 300)

        assert len(reduzido.split()) <= 2 * 300 + 10
        assert reduzido.startswith("EMENTA")
        assert reduzido.rstrip().endswith("Decisão final.")

    def test_material_de_bundle_grande_fica_perto_do_teto(self):
        itens = [_julgado(n, texto="EMENTA:\n" + "Ementa do acórdão. " * 900) for n in range(1, 10)]
        bundle = construir_bundle(itens, discipline="Direito Administrativo")
        texto = renderizar_material(bundle, teto=4000)
        assert len(texto.split()) <= 2 * 4000 + 400

    def test_texto_sem_secoes_mantem_comeco_e_fim_entre_frases(self):
        texto = (
            "Ementa curta do julgado. "
            + "Fundamentação longa do voto. " * 200
            + ("Recurso não conhecido.")
        )
        reduzido = reduzir_por_partes(texto, 100)

        assert reduzido.startswith("Ementa curta do julgado.")
        assert reduzido.endswith("Recurso não conhecido.")
        assert "[...]" in reduzido

    def test_inteiro_teor_no_bundle_continua_intacto(self):
        item = _julgado(1, texto=self.INTEIRO_TEOR)
        bundle = construir_bundle([item], discipline="Direito Administrativo")
        renderizar_material(bundle, teto=500)
        assert bundle.items[0].full_text == self.INTEIRO_TEOR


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

    def test_citacoes_seguem_a_ordem_dos_julgados(self):
        primeiro = _julgado(
            1, texto="Viola o art. 37 da Constituição Federal a prorrogação sem licitação. " * 5
        )
        segundo = _julgado(
            2, texto="Aplica-se o art. 75 da Lei nº 14.133/2021 à contratação emergencial. " * 5
        )
        citacoes = _citations_from_judgments([primeiro, segundo])

        assert str(citacoes[0]).startswith("Constituição")
        assert len(citacoes) <= MAX_NORMAS_DOS_JULGADOS

    def test_rag_fora_e_norma_do_julgado_e_conferida_antes_das_crews(self, tmp_path):
        julgado = _julgado(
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
            itens=[julgado],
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
        assert "papel_no_bundle" not in normas[0].metadata
        # Julgado e norma entram juntos no material, sem hierarquia.
        assert julgado.evidence_id in contexto.prompt_context
        assert normas[0].evidence_id in contexto.prompt_context

    def test_norma_revogada_citada_pelo_julgado_e_rejeitada_com_motivo(self, tmp_path):
        julgado = _julgado(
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
            itens=[julgado],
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
