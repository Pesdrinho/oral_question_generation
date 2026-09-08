"""Deterministic coherence checks for judgments used by question generation.

The check deliberately ignores the ``discipline`` tag stored on an evidence
item. Tags describe what an upstream system claims; they do not prove what the
judgment discusses. Attestation is based on the retrieved title and full text,
with discipline vocabulary and query coverage reported separately.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field

from ..config.constants import TERMOS_POR_MATERIA
from ..models.evidence import EvidenceItem

_QUERY_STOP_WORDS = frozenset(
    {
        "acordao",
        "analise",
        "brasileiro",
        "brasileira",
        "caso",
        "direito",
        "materia",
        "questao",
        "sobre",
        "tema",
        "para",
        "entre",
        "como",
        "uma",
        "das",
        "dos",
    }
)


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", without_marks.lower()).strip()


def _contains_term(text: str, term: str) -> bool:
    """Match complete short terms and allow intentional vocabulary stems."""
    normalized_term = _normalize(term)
    if not normalized_term:
        return False
    if len(normalized_term) <= 4 and " " not in normalized_term:
        return re.search(rf"\b{re.escape(normalized_term)}\b", text) is not None
    return normalized_term in text


def _query_terms(query: str, discipline: str) -> list[str]:
    discipline_tokens = set(_normalize(discipline).split())
    return list(
        dict.fromkeys(
            token
            for token in _normalize(query).split()
            if len(token) >= 4 and token not in _QUERY_STOP_WORDS and token not in discipline_tokens
        )
    )


def _matched_vocabulary(text: str, discipline: str) -> list[str]:
    return [term for term in TERMOS_POR_MATERIA.get(discipline, ()) if _contains_term(text, term)]


@dataclass(frozen=True)
class JudgmentCoherenceAssessment:
    """Auditable decision on whether a judgment can enter the evidence bundle."""

    evidence_id: str
    discipline: str
    query: str
    coherent: bool
    discipline_terms_matched: list[str] = field(default_factory=list)
    query_terms_matched: list[str] = field(default_factory=list)
    query_terms_expected: list[str] = field(default_factory=list)
    query_coverage: float = 0.0
    strongest_competing_discipline: str | None = None
    strongest_competing_matches: list[str] = field(default_factory=list)
    basis: str = "retrieved_title_and_full_text"
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "evidence_id": self.evidence_id,
            "discipline": self.discipline,
            "query": self.query,
            "coherent": self.coherent,
            "discipline_terms_matched": self.discipline_terms_matched,
            "query_terms_matched": self.query_terms_matched,
            "query_terms_expected": self.query_terms_expected,
            "query_coverage": self.query_coverage,
            "strongest_competing_discipline": self.strongest_competing_discipline,
            "strongest_competing_matches": self.strongest_competing_matches,
            "basis": self.basis,
            "reasons": self.reasons,
        }


def assess_judgment_coherence(
    item: EvidenceItem,
    *,
    discipline: str,
    query: str,
) -> JudgmentCoherenceAssessment:
    """Assess discipline and theme from retrieved content, never from item tags."""
    text = _normalize(f"{item.title}\n{item.full_text}")
    target_matches = _matched_vocabulary(text, discipline)

    query_terms = _query_terms(query, discipline)
    query_matches = [term for term in query_terms if _contains_term(text, term)]
    query_coverage = len(query_matches) / len(query_terms) if query_terms else 1.0
    minimum_query_matches = (
        0
        if not query_terms
        else 1
        if len(query_terms) <= 2
        else max(2, math.ceil(len(query_terms) * 0.4))
    )

    competing: list[tuple[str, list[str]]] = []
    for candidate in TERMOS_POR_MATERIA:
        if candidate == discipline:
            continue
        matches = _matched_vocabulary(text, candidate)
        if matches:
            competing.append((candidate, matches))
    competing.sort(key=lambda pair: len(pair[1]), reverse=True)
    strongest_discipline, strongest_matches = competing[0] if competing else (None, [])

    has_discipline_signal = bool(target_matches) or not TERMOS_POR_MATERIA.get(discipline)
    has_theme_signal = len(query_matches) >= minimum_query_matches
    strong_conflict = (
        bool(strongest_matches)
        and len(strongest_matches) >= max(3, len(target_matches) + 2)
        and query_coverage < 0.75
    )

    reasons: list[str] = []
    if not item.full_text.strip():
        reasons.append("acórdão sem texto recuperado")
    if not has_discipline_signal:
        reasons.append(f"texto não contém sinal material de '{discipline}'")
    if not has_theme_signal:
        reasons.append(
            f"texto cobre {len(query_matches)}/{len(query_terms)} termos materiais da consulta; "
            f"mínimo exigido={minimum_query_matches}"
        )
    if strong_conflict:
        reasons.append(
            f"texto é mais fortemente associado a '{strongest_discipline}' "
            f"({len(strongest_matches)} sinais contra {len(target_matches)} da matéria solicitada)"
        )

    coherent = (
        bool(item.full_text.strip())
        and has_discipline_signal
        and has_theme_signal
        and not strong_conflict
    )
    if coherent:
        reasons.append(
            f"aderência confirmada pelo texto: {len(target_matches)} sinal(is) da matéria e "
            f"{len(query_matches)}/{len(query_terms)} termo(s) do tema"
        )

    return JudgmentCoherenceAssessment(
        evidence_id=item.evidence_id,
        discipline=discipline,
        query=query,
        coherent=coherent,
        discipline_terms_matched=target_matches,
        query_terms_matched=query_matches,
        query_terms_expected=query_terms,
        query_coverage=round(query_coverage, 3),
        strongest_competing_discipline=strongest_discipline,
        strongest_competing_matches=strongest_matches,
        reasons=reasons,
    )
