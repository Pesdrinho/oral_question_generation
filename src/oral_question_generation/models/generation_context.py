"""Contratos do contexto preparado antes da geração da questão."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from .evidence import EvidenceBundle

ToolStatus = Literal["ok", "empty", "failed", "skipped"]


class RejectedToolItem(BaseModel):
    """Item descartado por uma tool, com motivo auditável."""

    item_id: str = ""
    title: str = ""
    reason: str


class ToolResult(BaseModel):
    """Resultado uniforme de uma consulta realizada antes da geração."""

    tool: str
    query: str = ""
    filters: dict[str, Any] = Field(default_factory=dict)
    status: ToolStatus
    raw_count: int = 0
    accepted_count: int = 0
    rejected_items: list[RejectedToolItem] = Field(default_factory=list)
    accepted_ids: list[str] = Field(default_factory=list)
    duration_ms: float = 0.0
    source: str = "network"
    error: str | None = None

    @property
    def rejected_count(self) -> int:
        return len(self.rejected_items)


class ContextReadiness(BaseModel):
    """Decisão determinística que autoriza ou bloqueia a geração."""

    ready: bool = False
    checks: dict[str, bool] = Field(default_factory=dict)
    reasons: list[str] = Field(default_factory=list)


class GenerationContext(BaseModel):
    """Pacote imutável de material que todas as etapas geradoras recebem."""

    context_id: str = Field(default_factory=lambda: f"ctx_{uuid.uuid4().hex[:12]}")
    request_id: str = ""
    discipline: str
    subject_id: str = ""
    theme: str = ""
    research_query: str
    created_at: datetime = Field(default_factory=datetime.now)
    bundle: EvidenceBundle | None = None
    tool_results: list[ToolResult] = Field(default_factory=list)
    readiness: ContextReadiness = Field(default_factory=ContextReadiness)
    prompt_context: str = ""
    manifest: str = ""
    context_hash: str = ""

    @model_validator(mode="after")
    def _finalize_hash(self) -> GenerationContext:
        if not self.context_hash:
            canonical = {
                "discipline": self.discipline,
                "subject_id": self.subject_id,
                "theme": self.theme,
                "research_query": self.research_query,
                "bundle": self.bundle.model_dump(mode="json") if self.bundle else None,
                "readiness": self.readiness.model_dump(mode="json"),
            }
            encoded = json.dumps(
                canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
            self.context_hash = hashlib.sha256(encoded).hexdigest()
        return self

    @property
    def anchor(self):
        return self.bundle.anchor if self.bundle else None

    def summary(self) -> dict[str, Any]:
        """Resumo seguro para API e logs, sem despejar o inteiro teor."""
        anchor = self.anchor
        return {
            "context_id": self.context_id,
            "context_hash": self.context_hash,
            "request_id": self.request_id,
            "discipline": self.discipline,
            "theme": self.theme,
            "research_query": self.research_query,
            "ready": self.readiness.ready,
            "readiness_reasons": self.readiness.reasons,
            "anchor": (
                {
                    "evidence_id": anchor.evidence_id,
                    "title": anchor.title,
                    "source_type": anchor.source_type,
                    "authority_level": anchor.authority_level,
                    "verification_status": anchor.verification_status,
                    "tribunal": anchor.tribunal,
                    "process_number": anchor.process_number,
                    "official_url": anchor.official_url,
                    "words": anchor.palavras,
                }
                if anchor
                else None
            ),
            "tool_results": [
                {
                    **result.model_dump(mode="json"),
                    "rejected_count": result.rejected_count,
                }
                for result in self.tool_results
            ],
            "manifest": self.manifest,
        }
