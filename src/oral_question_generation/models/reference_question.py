"""
Contrato do corpus histórico de questões.

Duas origens, com papéis opostos:

- **A** — questões reais de prova, com padrão de resposta e quesitos. Exemplar
  positivo: define o alvo de estilo, dificuldade e estrutura.
- **C** — saídas do próprio sistema que a revisão humana reprovou. Exemplar
  negativo, usado para detecção de duplicação e, sobretudo, para calibração
  discriminativa: o score precisa separar A de C (ADR-4). Nunca é premiado por
  similaridade.
- **B** — útil para comparação, mas não é padrão ideal.

`fingerprint` é o hash do texto normalizado e sustenta a importação idempotente:
reimportar o mesmo material não duplica linhas.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

QualityLevel = Literal["A", "B", "C"]

# Origem do registro, para não confundir prova real com saída do sistema.
CorpusOrigin = Literal["prova_real", "output_gerado", "outro"]


def normalizar_texto(texto: str) -> str:
    """
    Normaliza para fingerprint e deduplicação.

    Remove acentos, colapsa espaços e baixa a caixa — de modo que diferenças de
    formatação não produzam registros distintos para a mesma questão.
    """
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def calcular_fingerprint(support_text: str, questions: list[str]) -> str:
    """Fingerprint estável a partir do enunciado e das perguntas."""
    base = normalizar_texto(support_text) + "||" + "|".join(normalizar_texto(q) for q in questions)
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


class ReferenceQuestion(BaseModel):
    """Uma questão do corpus histórico."""

    reference_id: str = Field(min_length=1)
    discipline: str = Field(min_length=1)
    support_text: str = Field(default="")
    questions: list[str] = Field(default_factory=list)

    expected_answer: str | None = None
    criteria: list[dict[str, Any]] = Field(default_factory=list)

    human_quality_level: QualityLevel | None = None
    origin: CorpusOrigin = "outro"
    difficulty: str | None = None
    source: str | None = None
    year: int | None = Field(default=None, ge=1900, le=2100)
    tags: list[str] = Field(default_factory=list)

    fingerprint: str = Field(default="")
    embedding_model: str | None = None
    embedding: list[float] | None = None

    is_holdout: bool = Field(
        default=False,
        description="Reservado para teste. Nunca pode ser usado na calibração.",
    )
    imported_at: datetime = Field(default_factory=datetime.now)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _preencher_e_validar(self) -> ReferenceQuestion:
        if not self.fingerprint:
            self.fingerprint = calcular_fingerprint(self.support_text, self.questions)

        # Saída reprovada do próprio sistema não pode ser exemplar positivo:
        # o corpus C existe justamente por não atender aos critérios.
        if self.origin == "output_gerado" and self.human_quality_level == "A":
            raise ValueError(
                "output gerado pelo sistema não pode receber human_quality_level='A'; "
                "exemplar positivo deve vir de prova real"
            )

        return self

    @property
    def e_exemplar_positivo(self) -> bool:
        return self.human_quality_level == "A"

    @property
    def e_exemplar_negativo(self) -> bool:
        return self.human_quality_level == "C"

    @property
    def utilizavel_na_calibracao(self) -> bool:
        """Holdout fica de fora da calibração, por construção."""
        return not self.is_holdout and self.human_quality_level is not None

    @property
    def tem_gabarito(self) -> bool:
        return bool(self.expected_answer and self.expected_answer.strip())

    def texto_comparavel(self) -> str:
        """Texto usado para similaridade e detecção de duplicação."""
        return normalizar_texto(self.support_text + " " + " ".join(self.questions))
