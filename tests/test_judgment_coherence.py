from __future__ import annotations

import pytest

from src.oral_question_generation.models.evidence import EvidenceItem
from src.oral_question_generation.research.judgment_coherence import (
    assess_judgment_coherence,
)


def _judgment(text: str, *, discipline_tag: str = "Direito Constitucional") -> EvidenceItem:
    return EvidenceItem(
        evidence_id="JURISAI:STF:RE 1212272 ED",
        source_type="judgment",
        authority_level="secondary",
        verification_status="retrieved",
        title="RE 1212272 ED",
        full_text=text,
        discipline=discipline_tag,
        tribunal="STF",
        process_number="RE 1212272 ED",
    )


@pytest.mark.unit
def test_confirma_materia_e_tema_pelo_texto_recuperado():
    item = _judgment(
        "Direito constitucional. Repercussão geral. Liberdade religiosa e autodeterminação. "
        "Pessoa adulta e capaz pode recusar transfusão de sangue por ser testemunha de Jeová."
    )

    result = assess_judgment_coherence(
        item,
        discipline="Direito Constitucional",
        query="liberdade religiosa transfusão de sangue testemunhas de jeová",
    )

    assert result.coherent is True
    assert "constitucional" in result.discipline_terms_matched
    assert result.query_coverage >= 0.8
    assert result.basis == "retrieved_title_and_full_text"


@pytest.mark.unit
def test_tag_da_materia_nao_salva_acordao_penal_incoerente():
    item = _judgment(
        "Direito penal. Dosimetria da pena pelo crime de roubo e reincidência do réu.",
        discipline_tag="Direito Constitucional",
    )

    result = assess_judgment_coherence(
        item,
        discipline="Direito Constitucional",
        query="liberdade religiosa transfusão de sangue",
    )

    assert result.coherent is False
    assert result.discipline_terms_matched == []
    assert any("não contém sinal material" in reason for reason in result.reasons)


@pytest.mark.unit
def test_mesma_materia_mas_tema_divergente_e_rejeitado():
    item = _judgment(
        "Direito constitucional. Controle de constitucionalidade e ação direta sobre concurso público."
    )

    result = assess_judgment_coherence(
        item,
        discipline="Direito Constitucional",
        query="liberdade religiosa transfusão de sangue testemunhas de jeová",
    )

    assert result.coherent is False
    assert result.discipline_terms_matched
    assert result.query_terms_matched == []
    assert any("termos materiais da consulta" in reason for reason in result.reasons)
