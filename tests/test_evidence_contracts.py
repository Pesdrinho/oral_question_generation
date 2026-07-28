"""
Testes dos contratos de evidência, corpus e qualidade.

O ponto destes testes é que **um bundle inválido seja irrepresentável**: quem
consome não deveria precisar checar se a âncora existe ou se a política foi
respeitada. Se o objeto existe, os invariantes valem.
"""

from datetime import datetime

import pytest
from pydantic import ValidationError

from src.oral_question_generation.models.evidence import (
    EvidenceBundle,
    EvidenceItem,
    politica_vigente,
    sha256_de,
)
from src.oral_question_generation.models.quality_score import (
    CONFIANCA_MINIMA,
    DimensionScore,
    GateResult,
    QuestionQualityReport,
    decidir_veredicto,
)
from src.oral_question_generation.models.reference_question import (
    ReferenceQuestion,
    calcular_fingerprint,
    normalizar_texto,
)

TEXTO = "A responsabilidade civil do Estado por omissão exige demonstração do nexo causal."


def item_corpus(evidence_id: str = "REsp 1.071.741", **over) -> EvidenceItem:
    dados = {
        "evidence_id": evidence_id,
        "source_type": "corpus_chunk",
        "authority_level": "secondary",
        "verification_status": "retrieved",
        "full_text": TEXTO,
        "title": evidence_id,
    }
    dados.update(over)
    return EvidenceItem(**dados)


def item_oficial(evidence_id: str = "REsp 9.999.999", **over) -> EvidenceItem:
    dados = {
        "evidence_id": evidence_id,
        "source_type": "judgment",
        "authority_level": "official_primary",
        "verification_status": "content_verified",
        "official_url": "https://www.stj.jus.br/acordao/123",
        "full_text": TEXTO,
        "title": evidence_id,
    }
    dados.update(over)
    return EvidenceItem(**dados)


def bundle(items=None, anchor=None, **over) -> EvidenceBundle:
    items = items or [item_corpus()]
    dados = {
        "bundle_id": "bundle-1",
        "discipline": "Direito Administrativo",
        "anchor_evidence_id": anchor or items[0].evidence_id,
        "items": items,
    }
    dados.update(over)
    return EvidenceBundle(**dados)


@pytest.mark.unit
class TestEvidenceItem:
    def test_sha256_e_calculado_a_partir_do_texto(self):
        item = item_corpus()
        assert item.sha256 == sha256_de(TEXTO)

    def test_sha256_fornecido_e_preservado(self):
        item = item_corpus(sha256="abc123")
        assert item.sha256 == "abc123"

    def test_metadado_processual_nao_pode_ser_fonte_primaria(self):
        """Resultado agregado de API não vira fundamento jurídico."""
        with pytest.raises(ValidationError, match="não é fundamento jurídico"):
            EvidenceItem(
                evidence_id="proc-1",
                source_type="process_metadata",
                authority_level="official_primary",
                verification_status="retrieved",
                official_url="https://exemplo.jus.br/proc",
                full_text=TEXTO,
            )

    @pytest.mark.parametrize("status", ["identity_verified", "content_verified"])
    def test_verificacao_exige_texto(self, status):
        """Snippet de busca não pode ser promovido a fonte verificada."""
        with pytest.raises(ValidationError, match="exige full_text"):
            EvidenceItem(
                evidence_id="x",
                source_type="judgment",
                authority_level="official_primary",
                verification_status=status,
                official_url="https://www.stj.jus.br/a",
                full_text="",
            )

    def test_fonte_primaria_exige_url_oficial(self):
        with pytest.raises(ValidationError, match="exige official_url"):
            EvidenceItem(
                evidence_id="x",
                source_type="judgment",
                authority_level="official_primary",
                verification_status="retrieved",
                full_text=TEXTO,
            )

    def test_descoberta_sem_texto_e_valida(self):
        """Descoberta é um estado legítimo: sabemos que existe, não temos o texto."""
        item = EvidenceItem(
            evidence_id="x",
            source_type="secondary",
            authority_level="secondary",
            verification_status="discovered",
        )
        assert item.full_text == ""
        assert item.sha256 == ""

    def test_apenas_primaria_verificada_serve_de_ancora_estrita(self):
        assert item_oficial().e_fonte_primaria_verificada is True
        assert item_corpus().e_fonte_primaria_verificada is False


@pytest.mark.unit
class TestEvidenceBundle:
    def test_bundle_valido(self):
        b = bundle()
        assert b.anchor.evidence_id == "REsp 1.071.741"
        assert b.palavras_totais == len(TEXTO.split())

    def test_ancora_precisa_existir_entre_os_itens(self):
        with pytest.raises(ValidationError, match="não existe entre os itens"):
            bundle(anchor="inexistente")

    def test_bundle_vazio_e_rejeitado(self):
        with pytest.raises(ValidationError):
            EvidenceBundle(
                bundle_id="b",
                discipline="Direito Civil",
                anchor_evidence_id="x",
                items=[],
            )

    def test_evidence_id_duplicado_e_rejeitado(self):
        with pytest.raises(ValidationError, match="duplicado"):
            bundle(items=[item_corpus("mesmo"), item_corpus("mesmo")])

    def test_ancora_sem_texto_e_rejeitada(self):
        vazio = EvidenceItem(
            evidence_id="vazio",
            source_type="secondary",
            authority_level="secondary",
            verification_status="discovered",
        )
        with pytest.raises(ValidationError, match="full_text vazio"):
            bundle(items=[vazio])

    def test_politica_strict_exige_ancora_oficial_verificada(self):
        with pytest.raises(ValidationError, match="política 'strict'"):
            bundle(items=[item_corpus()], policy="strict")

    def test_politica_strict_aceita_ancora_oficial(self):
        b = bundle(items=[item_oficial()], policy="strict")
        assert b.anchor.e_fonte_primaria_verificada

    def test_politica_corpus_anchored_aceita_chunk(self):
        """ADR-1: sem este nível, o pipeline não produziria nada hoje."""
        b = bundle(items=[item_corpus()], policy="corpus_anchored")
        assert b.anchor.authority_level == "secondary"

    def test_politica_padrao_vem_do_ambiente(self, monkeypatch):
        monkeypatch.setenv("EVIDENCE_POLICY", "strict")
        assert politica_vigente() == "strict"
        monkeypatch.setenv("EVIDENCE_POLICY", "valor-invalido")
        assert politica_vigente() == "corpus_anchored"

    def test_deteccao_de_fonte_primaria_no_bundle(self):
        assert bundle(items=[item_corpus()]).tem_fonte_primaria_oficial is False
        misto = bundle(items=[item_corpus(), item_oficial()])
        assert misto.tem_fonte_primaria_oficial is True
        assert len(misto.itens_por_nivel("official_primary")) == 1


@pytest.mark.unit
class TestGatesEVeredicto:
    def test_gate_reprovado_exige_motivo(self):
        with pytest.raises(ValidationError, match="sem informar reason"):
            GateResult(gate_id="anchor_missing", passed=False)

    def test_gate_nao_bloqueante_reprovado_nao_bloqueia(self):
        g = GateResult(gate_id="x", passed=False, blocking=False, reason="aviso")
        assert g.bloqueia is False

    def test_gate_bloqueante_vence_score_alto(self):
        """Questão bem escrita não compensa fonte falsa."""
        gates = [
            GateResult(
                gate_id="unsupported_legal_citation", passed=False, reason="citação sem lastro"
            )
        ]
        assert decidir_veredicto(98.0, gates) == "inaceitavel"

    @pytest.mark.parametrize(
        "score,esperado",
        [
            (69.9, "inaceitavel"),
            (70.0, "revisar"),
            (84.9, "revisar"),
            (85.0, "apta"),
            (100.0, "apta"),
        ],
    )
    def test_faixas_de_score(self, score, esperado):
        assert decidir_veredicto(score, []) == esperado


@pytest.mark.unit
class TestQualityReport:
    def _report(self, **over) -> QuestionQualityReport:
        dados = {
            "quality_score": 90,
            "raw_quality_score": 90.4,
            "confidence_score": 0.9,
            "verdict": "apta",
        }
        dados.update(over)
        return QuestionQualityReport(**dados)

    def test_shadow_mode_nunca_publica(self):
        """ADR-4: enquanto não calibrado, 'apta' não significa publicar."""
        assert self._report(score_mode="shadow").publicavel is False

    def test_enforcing_publica_quando_tudo_esta_ok(self):
        assert self._report(score_mode="enforcing").publicavel is True

    def test_gate_bloqueante_impede_publicacao(self):
        r = self._report(
            score_mode="enforcing",
            gates=[GateResult(gate_id="probable_duplicate", passed=False, reason="cópia")],
        )
        assert r.publicavel is False
        assert len(r.gates_bloqueantes_reprovados) == 1

    def test_confianca_baixa_exige_revisao_humana(self):
        r = self._report(score_mode="enforcing", confidence_score=CONFIANCA_MINIMA - 0.01)
        assert r.exige_revisao_humana is True
        assert r.publicavel is False

    def test_motivos_priorizam_gates(self):
        r = self._report(
            gates=[GateResult(gate_id="anchor_missing", passed=False, reason="sem âncora")],
            dimensions=[
                DimensionScore(dimension="fundamentacao", score=10, findings=["sem lastro"])
            ],
        )
        assert r.motivos()[0].startswith("anchor_missing")

    def test_contribuicao_da_dimensao(self):
        d = DimensionScore(dimension="fundamentacao", score=80, weight=0.25)
        assert d.contribuicao == pytest.approx(20.0)

    def test_score_fora_da_faixa_e_rejeitado(self):
        with pytest.raises(ValidationError):
            self._report(quality_score=101)


@pytest.mark.unit
class TestReferenceQuestion:
    def _q(self, **over) -> ReferenceQuestion:
        dados = {
            "reference_id": "ref-1",
            "discipline": "Direito Administrativo",
            "support_text": "Enunciado da questão.",
            "questions": ["Primeira pergunta?", "Segunda pergunta?"],
        }
        dados.update(over)
        return ReferenceQuestion(**dados)

    def test_fingerprint_e_calculado(self):
        q = self._q()
        assert q.fingerprint == calcular_fingerprint(q.support_text, q.questions)

    def test_fingerprint_ignora_acento_caixa_e_espaco(self):
        """Sustenta a importação idempotente."""
        a = calcular_fingerprint("Situação  JURÍDICA", ["Pergunta?"])
        b = calcular_fingerprint("situacao jurídica", ["pergunta?"])
        assert a == b

    def test_normalizacao(self):
        assert normalizar_texto("  Ação   PÚBLICA  ") == "acao publica"

    def test_output_gerado_nao_pode_ser_exemplar_positivo(self):
        """Corpus C existe por não atender aos critérios; não vira gold."""
        with pytest.raises(ValidationError, match="não pode receber human_quality_level='A'"):
            self._q(origin="output_gerado", human_quality_level="A")

    def test_output_gerado_pode_ser_exemplar_negativo(self):
        q = self._q(origin="output_gerado", human_quality_level="C")
        assert q.e_exemplar_negativo is True
        assert q.e_exemplar_positivo is False

    def test_holdout_fica_fora_da_calibracao(self):
        assert self._q(human_quality_level="A", is_holdout=True).utilizavel_na_calibracao is False
        assert self._q(human_quality_level="A", is_holdout=False).utilizavel_na_calibracao is True

    def test_sem_nivel_humano_nao_entra_na_calibracao(self):
        assert self._q(human_quality_level=None).utilizavel_na_calibracao is False

    def test_gabarito_opcional(self):
        assert self._q().tem_gabarito is False
        assert self._q(expected_answer="Resposta esperada.").tem_gabarito is True

    def test_ano_fora_da_faixa_e_rejeitado(self):
        with pytest.raises(ValidationError):
            self._q(year=1800)

    def test_serializacao_ida_e_volta(self):
        q = self._q(human_quality_level="A", origin="prova_real", year=2024)
        assert ReferenceQuestion.model_validate(q.model_dump()) == q


@pytest.mark.unit
class TestSerializacaoDosContratos:
    def test_bundle_ida_e_volta(self):
        b = bundle(items=[item_corpus(), item_oficial()])
        assert EvidenceBundle.model_validate(b.model_dump()) == b

    def test_report_ida_e_volta(self):
        r = QuestionQualityReport(
            quality_score=75,
            raw_quality_score=75.2,
            confidence_score=0.8,
            verdict="revisar",
            dimensions=[DimensionScore(dimension="coerencia", score=75, weight=0.2)],
            gates=[GateResult(gate_id="anchor_missing", passed=True)],
            created_at=datetime(2026, 1, 1),
        )
        assert QuestionQualityReport.model_validate(r.model_dump()) == r
