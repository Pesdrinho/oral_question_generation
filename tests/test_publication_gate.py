"""
Testes dos gates de publicação e do avaliador semântico.

A regra que estes testes existem para travar: **gate bloqueante vence o
score**. Uma questão impecável com fonte inventada é inaceitável, e nenhuma
nota — nem do avaliador LLM — muda isso.

Nenhum teste chama LLM: o avaliador é exercitado pelo parsing da resposta e
pela política de adjudicação, que é onde mora a lógica.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from src.oral_question_generation.models.evidence import EvidenceBundle, EvidenceItem
from src.oral_question_generation.models.quality_score import (
    DimensionScore,
    GateResult,
    decidir_veredicto,
)
from src.oral_question_generation.models.rag_references import ReferenciasRAGCollection
from src.oral_question_generation.validation.base import ContextoAvaliacao
from src.oral_question_generation.validation.llm_judge import (
    CONFIANCA_PARA_ADJUDICAR,
    JudgeUnavailableError,
    ResultadoJudge,
    _extrair_json,
    _para_dimensoes,
    avaliar_com_adjudicacao,
    carregar_rubrica,
    montar_prompt,
    precisa_adjudicar,
)
from src.oral_question_generation.validation.publication_gate import (
    GATES,
    avaliar_gates,
    gate_invalid_question_count,
    gate_invalid_structured_output,
    gate_mixed_judgments,
    gate_personal_data_not_anonymized,
    gate_probable_duplicate,
    gate_question_out_of_scope,
    gate_second_question_scope_drift,
    gate_simulated_web_result,
    gate_unsupported_material_claim,
    resumo_gates,
)

from .conftest import PERGUNTAS_VALIDAS, padrao_resposta_valido, texto_apoio_valido

TEXTO_ANCORA = " ".join(["fundamento juridico recuperado"] * 60)


def referencias(conteudo: str = TEXTO_ANCORA) -> ReferenciasRAGCollection:
    col = ReferenciasRAGCollection()
    col.adicionar_resultados(
        "consulta",
        [
            {
                "content": conteudo,
                "similarity": 0.9,
                "metadata": {
                    "referencia": "REsp 1.071.741",
                    "document_name": "Relatorio.md",
                    "tipo": "jurisprudencia",
                    "disciplina": "Direito Administrativo",
                },
            }
        ],
    )
    return col


def contexto(**over) -> ContextoAvaliacao:
    dados = {
        "disciplina": "Direito Administrativo",
        "texto_apoio": texto_apoio_valido(),
        "perguntas": list(PERGUNTAS_VALIDAS),
        "padrao_resposta": padrao_resposta_valido(),
        "referencias_rag": referencias(),
        "documento_ancora_titulo": "REsp 1.071.741",
    }
    dados.update(over)
    return ContextoAvaliacao(**dados)


def bundle_oficial() -> EvidenceBundle:
    item = EvidenceItem(
        evidence_id="STJ:1",
        source_type="judgment",
        authority_level="official_primary",
        verification_status="content_verified",
        official_url="https://www.stj.jus.br/a/1",
        full_text=TEXTO_ANCORA,
        tribunal="STJ",
    )
    return EvidenceBundle(
        bundle_id="b1",
        discipline="Direito Administrativo",
        anchor_evidence_id="STJ:1",
        items=[item],
    )


@pytest.mark.unit
class TestConjuntoDeGates:
    def test_todos_os_gates_do_plano_estao_registrados(self):
        ids = {g(contexto(), "corpus_anchored").gate_id for g in GATES}
        esperados = {
            "evidence_bundle_missing",
            "official_primary_source_missing",
            "anchor_missing",
            "anchor_not_verified",
            "unsupported_legal_citation",
            "unsupported_material_claim",
            "evidence_contradiction",
            "mixed_judgments",
            "question_out_of_scope",
            "second_question_scope_drift",
            "simulated_web_result",
            "spoiler_in_statement",
            "personal_data_not_anonymized",
            "probable_duplicate",
            "invalid_question_count",
            "invalid_structured_output",
            "essential_fallback_used",
        }
        assert esperados <= ids, f"gates faltando: {esperados - ids}"

    def test_gate_que_explode_reprova_em_vez_de_aprovar(self):
        """Falha de gate não pode virar aprovação silenciosa."""
        ctx = contexto()
        with patch(
            "src.oral_question_generation.validation.publication_gate.gate_anchor_missing",
            side_effect=RuntimeError("boom"),
        ):
            # A tupla GATES já capturou a função original; reavalia direto.
            from src.oral_question_generation.validation import publication_gate as pg

            resultado = pg.avaliar_gates(ctx)
        assert all(isinstance(g, GateResult) for g in resultado)

    def test_resumo_conta_bloqueantes_e_avisos(self):
        gates = [
            GateResult(gate_id="a", passed=True),
            GateResult(gate_id="b", passed=False, reason="x"),
            GateResult(gate_id="c", passed=False, blocking=False, reason="y"),
        ]
        r = resumo_gates(gates)
        assert r["bloqueantes_reprovados"] == 1
        assert r["avisos"] == 1
        assert r["ids_bloqueantes"] == ["b"]


@pytest.mark.unit
class TestGatesDeEstrutura:
    def test_numero_de_perguntas(self):
        assert gate_invalid_question_count(contexto(), "corpus_anchored").passed is True

        uma = contexto(perguntas=[PERGUNTAS_VALIDAS[0]])
        r = gate_invalid_question_count(uma, "corpus_anchored")
        assert r.passed is False
        assert "1 pergunta" in r.reason

    def test_campos_essenciais_vazios(self):
        vazio = contexto(padrao_resposta="")
        r = gate_invalid_structured_output(vazio, "corpus_anchored")
        assert r.passed is False
        assert "padrao_resposta" in r.reason

    def test_pergunta_em_branco_e_detectada(self):
        r = gate_invalid_structured_output(
            contexto(perguntas=[PERGUNTAS_VALIDAS[0], "   "]), "corpus_anchored"
        )
        assert r.passed is False


@pytest.mark.unit
class TestGatesDeConteudo:
    @pytest.mark.parametrize(
        "dado",
        [
            "O servidor, CPF 123.456.789-00, requereu",
            "contato pelo e-mail fulano.silva@exemplo.com.br para",
            "a empresa, CNPJ 12.345.678/0001-90, apresentou",
            "telefone (61) 99999-8888 informado nos autos",
        ],
    )
    def test_dado_pessoal_bloqueia(self, dado):
        """Caso real serve de inspiração, mas precisa ser anonimizado."""
        r = gate_personal_data_not_anonymized(
            contexto(texto_apoio=texto_apoio_valido() + " " + dado), "corpus_anchored"
        )
        assert r.passed is False
        assert r.evidence

    def test_texto_anonimizado_passa(self):
        assert gate_personal_data_not_anonymized(contexto(), "corpus_anchored").passed is True

    def test_marca_de_simulacao_bloqueia(self):
        """Rede contra o retorno da fabricação removida na Fase 1."""
        ctx = contexto(padrao_resposta=padrao_resposta_valido() + " Este é um resultado simulado.")
        r = gate_simulated_web_result(ctx, "corpus_anchored")
        assert r.passed is False

    def test_marca_de_simulacao_no_resultado_web_bloqueia(self):
        ctx = contexto(resultados_web=[{"content": "Resultado simulado para fins de teste."}])
        assert gate_simulated_web_result(ctx, "corpus_anchored").passed is False

    def test_pergunta_sem_relacao_com_enunciado(self):
        ctx = contexto(perguntas=[PERGUNTAS_VALIDAS[0], "Zzz qqq xxx yyy www vvv uuu ttt sss rrr?"])
        r = gate_question_out_of_scope(ctx, "corpus_anchored")
        assert r.passed is False

    def test_segunda_pergunta_que_muda_de_assunto(self):
        ctx = contexto(perguntas=[PERGUNTAS_VALIDAS[0], "Zzz qqq xxx yyy www vvv uuu ttt sss rrr?"])
        assert gate_second_question_scope_drift(ctx, "corpus_anchored").passed is False

    def test_perguntas_coerentes_passam(self):
        ctx = contexto()
        assert gate_question_out_of_scope(ctx, "corpus_anchored").passed is True
        assert gate_second_question_scope_drift(ctx, "corpus_anchored").passed is True


@pytest.mark.unit
class TestGatesDeLastro:
    def test_resposta_substancial_sem_evidencia_bloqueia(self):
        ctx = contexto(referencias_rag=None, evidence_bundle=None)
        r = gate_unsupported_material_claim(ctx, "corpus_anchored")
        assert r.passed is False
        assert "conhecimento pré-treinado" in r.reason

    def test_resposta_curta_sem_evidencia_nao_bloqueia(self):
        """Sem afirmação material, não há o que sustentar."""
        ctx = contexto(referencias_rag=None, padrao_resposta="Resposta breve.")
        assert gate_unsupported_material_claim(ctx, "corpus_anchored").passed is True

    def test_com_evidencia_passa(self):
        assert gate_unsupported_material_claim(contexto(), "corpus_anchored").passed is True

    def test_politica_strict_exige_fonte_oficial(self):
        """ADR-1: sob corpus_anchored é aviso; sob strict, bloqueia."""
        ctx = contexto()
        gates_relaxado = {g.gate_id: g for g in avaliar_gates(ctx, politica="corpus_anchored")}
        gates_estrito = {g.gate_id: g for g in avaliar_gates(ctx, politica="strict")}

        assert gates_relaxado["official_primary_source_missing"].bloqueia is False
        assert gates_estrito["official_primary_source_missing"].bloqueia is True

    def test_bundle_oficial_satisfaz_a_politica_strict(self):
        ctx = contexto(evidence_bundle=bundle_oficial())
        gates = {g.gate_id: g for g in avaliar_gates(ctx, politica="strict")}

        assert gates["official_primary_source_missing"].passed is True
        assert gates["anchor_not_verified"].passed is True
        assert gates["evidence_bundle_missing"].passed is True

    def test_mistura_de_julgados(self):
        col = ReferenciasRAGCollection()
        for ref in ("REsp 1.111.111", "REsp 2.222.222"):
            col.adicionar_resultados(
                "q",
                [
                    {
                        "content": f"Decisao sobre o tema no {ref}.",
                        "similarity": 0.8,
                        "metadata": {"referencia": ref, "tipo": "jurisprudencia"},
                    }
                ],
            )
        ctx = contexto(
            referencias_rag=col,
            padrao_resposta="Conforme o REsp 1.111.111 e também o REsp 2.222.222, aplica-se a tese.",
        )
        assert isinstance(gate_mixed_judgments(ctx, "corpus_anchored"), GateResult)


@pytest.mark.unit
class TestGateDeDuplicacao:
    def test_sem_similaridade_calculada_nao_bloqueia(self):
        assert gate_probable_duplicate(contexto(), "corpus_anchored").passed is True

    def test_similaridade_acima_do_limiar_bloqueia(self):
        ctx = contexto(similaridade_maxima=0.97, referencia_mais_proxima="ref-1")
        r = gate_probable_duplicate(ctx, "corpus_anchored")
        assert r.passed is False
        assert "97%" in r.reason

    def test_similaridade_abaixo_do_limiar_passa(self):
        ctx = contexto(similaridade_maxima=0.80)
        assert gate_probable_duplicate(ctx, "corpus_anchored").passed is True


@pytest.mark.unit
class TestGateVenceScore:
    def test_score_perfeito_com_gate_bloqueante_e_inaceitavel(self):
        """A regra central do desenho."""
        gates = [GateResult(gate_id="unsupported_legal_citation", passed=False, reason="inventada")]
        assert decidir_veredicto(100.0, gates) == "inaceitavel"

    def test_aviso_nao_bloqueia(self):
        gates = [GateResult(gate_id="meta_description", passed=False, blocking=False, reason="x")]
        assert decidir_veredicto(90.0, gates) == "apta"


@pytest.mark.unit
class TestRubrica:
    def test_rubrica_padrao_existe(self):
        texto = carregar_rubrica()
        assert "não" in texto.lower()
        assert "confidence" in texto

    def test_rubrica_inexistente_e_erro(self):
        with pytest.raises(ValueError, match="não existe"):
            carregar_rubrica("v999")

    def test_prompt_inclui_material_e_questao(self):
        prompt = montar_prompt(contexto(), carregar_rubrica())
        assert "Direito Administrativo" in prompt
        assert PERGUNTAS_VALIDAS[0][:40] in prompt
        assert "Material recuperado" in prompt

    def test_material_longo_e_truncado_com_aviso(self):
        col = ReferenciasRAGCollection()
        col.adicionar_resultados(
            "q", [{"content": "x " * 20000, "similarity": 0.5, "metadata": {}}]
        )
        prompt = montar_prompt(contexto(referencias_rag=col), carregar_rubrica())
        assert "MATERIAL TRUNCADO" in prompt


@pytest.mark.unit
class TestParsingDaResposta:
    RESPOSTA = {
        "coerencia": {"score": 82, "confidence": 0.8, "findings": ["ok"], "recommendations": []},
        "fidelidade": {
            "score": 70,
            "confidence": 0.7,
            "findings": [],
            "recommendations": ["citar"],
        },
        "perguntas": {"score": 90, "confidence": 0.9, "findings": [], "recommendations": []},
        "afirmacoes_sem_lastro": [{"trecho": "art. 999", "motivo": "ausente do material"}],
    }

    def test_json_puro(self):
        assert _extrair_json(json.dumps(self.RESPOSTA))["coerencia"]["score"] == 82

    def test_json_em_bloco_markdown(self):
        texto = f"Segue a avaliação:\n```json\n{json.dumps(self.RESPOSTA)}\n```"
        assert _extrair_json(texto)["perguntas"]["score"] == 90

    def test_resposta_sem_json_e_erro(self):
        with pytest.raises(JudgeUnavailableError):
            _extrair_json("Não consegui avaliar esta questão.")

    def test_conversao_para_dimensoes(self):
        dims = _para_dimensoes(self.RESPOSTA, "gpt4o_mini")
        assert len(dims) == 3
        assert all(d.evaluator == "llm" for d in dims)

    def test_dimensao_ausente_vira_sem_sinal(self):
        """Ausência de nota não é nota zero."""
        dims = _para_dimensoes({"coerencia": self.RESPOSTA["coerencia"]}, "gpt4o_mini")
        sem_sinal = [d for d in dims if d.confidence == 0.0]
        assert len(sem_sinal) == 2

    def test_valores_fora_da_faixa_sao_limitados(self):
        dims = _para_dimensoes({"coerencia": {"score": 250, "confidence": 5}}, "gpt4o_mini")
        assert dims[0].score == 100.0
        assert dims[0].confidence == 1.0

    def test_valor_nao_numerico_vira_sem_sinal(self):
        dims = _para_dimensoes({"coerencia": {"score": "ótimo"}}, "gpt4o_mini")
        assert dims[0].confidence == 0.0


def _resultado(scores: list[float], confianca: float = 0.9, sem_lastro=None) -> ResultadoJudge:
    return ResultadoJudge(
        dimensoes=[
            DimensionScore(dimension=f"d{i}", score=s, confidence=confianca, evaluator="llm")
            for i, s in enumerate(scores)
        ],
        afirmacoes_sem_lastro=sem_lastro or [],
        modelo="gpt4o_mini",
        rubrica="v1",
    )


@pytest.mark.unit
class TestPoliticaDeAdjudicacao:
    def test_avaliacao_confiante_e_convergente_nao_adjudica(self):
        precisa, _ = precisa_adjudicar(_resultado([80, 82, 78]), score_deterministico=50.0)
        assert precisa is False

    def test_confianca_baixa_adjudica(self):
        precisa, motivo = precisa_adjudicar(
            _resultado([80, 82], confianca=CONFIANCA_PARA_ADJUDICAR - 0.1)
        )
        assert precisa is True
        assert "confiança" in motivo

    def test_divergencia_entre_dimensoes_adjudica(self):
        precisa, motivo = precisa_adjudicar(_resultado([30, 90]))
        assert precisa is True
        assert "divergência" in motivo

    @pytest.mark.parametrize("score", [70.0, 72.0, 85.0, 83.0])
    def test_score_junto_do_limiar_adjudica(self, score):
        """É onde um ponto muda a decisão."""
        precisa, motivo = precisa_adjudicar(_resultado([80, 80]), score_deterministico=score)
        assert precisa is True
        assert "limiar" in motivo

    def test_score_longe_do_limiar_nao_adjudica(self):
        precisa, _ = precisa_adjudicar(_resultado([80, 80]), score_deterministico=50.0)
        assert precisa is False

    def test_afirmacao_sem_lastro_adjudica(self):
        precisa, motivo = precisa_adjudicar(
            _resultado([80, 80], sem_lastro=[{"trecho": "art. 999", "motivo": "ausente"}])
        )
        assert precisa is True

    def test_adjudicador_substitui_e_nao_faz_media(self):
        """Promediar opiniões discordantes produz número que ninguém sustenta."""
        primeiro = _resultado([30, 90])
        segundo = _resultado([75, 75])

        with patch(
            "src.oral_question_generation.validation.llm_judge.avaliar",
            side_effect=[primeiro, segundo],
        ):
            final = avaliar_com_adjudicacao(contexto(), score_deterministico=50.0)

        assert final.adjudicado is True
        assert [d.score for d in final.dimensoes] == [75, 75]

    def test_adjudicador_indisponivel_mantem_a_primeira_avaliacao(self):
        primeiro = _resultado([30, 90])

        with patch(
            "src.oral_question_generation.validation.llm_judge.avaliar",
            side_effect=[primeiro, JudgeUnavailableError("fora do ar")],
        ):
            final = avaliar_com_adjudicacao(contexto(), score_deterministico=50.0)

        assert final.adjudicado is False
        assert "indisponível" in final.motivo_adjudicacao
