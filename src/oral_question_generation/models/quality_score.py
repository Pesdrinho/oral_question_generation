"""
Contratos do relatório de qualidade: gates, dimensões e score.

Separação que sustenta o desenho: **score mede qualidade relativa, gate protege
contra falha absoluta**. Uma questão estilisticamente excelente não compensa
citação inventada, julgado não verificado ou duplicação — por isso o veredicto
consulta os gates antes do número, e o avaliador LLM só contribui com
`DimensionScore`, nunca com `GateResult`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

Verdict = Literal["apta", "revisar", "inaceitavel"]

# Modo de operação do score (ADR-4). Em `shadow`, o score é calculado e
# registrado mas não decide publicação; os gates bloqueantes seguem valendo.
ScoreMode = Literal["shadow", "enforcing"]

# Limiares de §7.2 do plano. Provisórios até a calibração A-vs-C.
SCORE_MINIMO_APTA = 85
SCORE_MINIMO_REVISAR = 70
CONFIANCA_MINIMA = 0.70


class GateResult(BaseModel):
    """
    Resultado de um gate de publicação.

    Gates são funções puras e determinísticas. `blocking=True` significa que a
    reprovação torna a questão inaceitável seja qual for o score.
    """

    gate_id: str = Field(min_length=1)
    passed: bool
    blocking: bool = True
    reason: str | None = None
    evidence: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _exigir_motivo_na_reprovacao(self) -> GateResult:
        if not self.passed and not self.reason:
            raise ValueError(f"gate '{self.gate_id}' reprovou sem informar reason")
        return self

    @property
    def bloqueia(self) -> bool:
        return self.blocking and not self.passed


class DimensionScore(BaseModel):
    """
    Nota de uma dimensão de qualidade.

    `confidence` é reportada separadamente do `score` de propósito: uma nota
    alta com confiança baixa é um pedido de revisão humana, não uma aprovação.
    """

    dimension: str = Field(min_length=1)
    score: float = Field(ge=0, le=100)
    weight: float = Field(default=0.0, ge=0, le=1)
    confidence: float = Field(default=1.0, ge=0, le=1)
    findings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    evaluator: str = Field(default="deterministic", description="deterministic | semantic | llm")

    @property
    def contribuicao(self) -> float:
        """Quanto esta dimensão aporta ao score bruto."""
        return self.score * self.weight


class QuestionQualityReport(BaseModel):
    """Relatório completo de qualidade de uma questão."""

    score_version: str = Field(default="0.1.0-shadow")
    benchmark_version: str = Field(default="")
    score_mode: ScoreMode = "shadow"

    quality_score: int = Field(ge=0, le=100)
    raw_quality_score: float = Field(ge=0, le=100)
    confidence_score: float = Field(ge=0, le=1)
    verdict: Verdict

    dimensions: list[DimensionScore] = Field(default_factory=list)
    gates: list[GateResult] = Field(default_factory=list)

    nearest_reference_questions: list[dict[str, Any]] = Field(default_factory=list)
    unsupported_claims: list[dict[str, Any]] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)

    evaluator_models: list[str] = Field(default_factory=list)
    bundle_id: str | None = None
    created_at: datetime = Field(default_factory=datetime.now)

    @property
    def gates_bloqueantes_reprovados(self) -> list[GateResult]:
        return [g for g in self.gates if g.bloqueia]

    @property
    def exige_revisao_humana(self) -> bool:
        """Confiança baixa manda para revisão mesmo com score alto."""
        return self.confidence_score < CONFIANCA_MINIMA

    @property
    def publicavel(self) -> bool:
        """
        Só é publicável em modo `enforcing`, sem gate bloqueante reprovado,
        com score suficiente e confiança adequada.

        Em `shadow`, `apta` nunca significa publicação automática.
        """
        if self.score_mode != "enforcing":
            return False
        return (
            not self.gates_bloqueantes_reprovados
            and self.verdict == "apta"
            and not self.exige_revisao_humana
        )

    def motivos(self, limite: int = 3) -> list[str]:
        """Motivos legíveis do veredicto, gates bloqueantes primeiro."""
        motivos = [f"{g.gate_id}: {g.reason}" for g in self.gates_bloqueantes_reprovados]
        if self.exige_revisao_humana:
            motivos.append(
                f"confiança {self.confidence_score:.0%} abaixo do mínimo de {CONFIANCA_MINIMA:.0%}"
            )
        motivos.extend(
            f"{d.dimension}: {d.findings[0]}"
            for d in sorted(self.dimensions, key=lambda x: x.score)
            if d.findings
        )
        return motivos[:limite]


def decidir_veredicto(
    score: float,
    gates: list[GateResult],
) -> Verdict:
    """
    Aplica §7.2 do plano.

    Gate bloqueante reprovado vence o score: é justamente o que impede uma
    questão bem escrita de passar com fonte falsa.
    """
    if any(g.bloqueia for g in gates):
        return "inaceitavel"
    if score < SCORE_MINIMO_REVISAR:
        return "inaceitavel"
    if score < SCORE_MINIMO_APTA:
        return "revisar"
    return "apta"
