"""Persistência dos resultados de avaliação de qualidade."""

from __future__ import annotations

import uuid
from typing import Any

from ..models.quality_score import QuestionQualityReport
from .base import SupabaseRepository

TABELA_RUNS = "quality_evaluation_runs"
TABELA_DIMENSOES = "quality_dimension_scores"
TABELA_GATES = "quality_gate_results"


class QualityRepository(SupabaseRepository):
    """Grava e lê `QuestionQualityReport`."""

    async def salvar(
        self,
        report: QuestionQualityReport,
        question_id: str,
        request_id: str | None = None,
        regeneration_count: int = 0,
        tokens_used: int | None = None,
        estimated_cost_usd: float | None = None,
        duration_seconds: float | None = None,
    ) -> str:
        """
        Persiste o relatório e devolve o `run_id`.

        As dimensões e os gates vão para tabelas filhas: consultá-los é o que
        se faz ao investigar um bloqueio, e mantê-los em JSON dentro da run
        tornaria isso caro.
        """
        run_id = str(uuid.uuid4())

        linha_run = {
            "run_id": run_id,
            "question_id": question_id,
            "bundle_id": report.bundle_id,
            "request_id": request_id,
            "score_version": report.score_version,
            "benchmark_version": report.benchmark_version or None,
            "score_mode": report.score_mode,
            "quality_score": report.quality_score,
            "raw_quality_score": round(report.raw_quality_score, 2),
            "confidence_score": round(report.confidence_score, 3),
            "verdict": report.verdict,
            "evaluator_models": report.evaluator_models,
            "recommendations": report.recommendations,
            "unsupported_claims": report.unsupported_claims,
            "nearest_references": report.nearest_reference_questions,
            "regeneration_count": regeneration_count,
            "tokens_used": tokens_used,
            "estimated_cost_usd": estimated_cost_usd,
            "duration_seconds": duration_seconds,
            "created_at": report.created_at.isoformat(),
        }

        linhas_dim = [
            {
                "run_id": run_id,
                "dimension": d.dimension,
                "score": round(d.score, 2),
                "weight": round(d.weight, 3),
                "confidence": round(d.confidence, 3),
                "evaluator": d.evaluator,
                "findings": d.findings,
                "recommendations": d.recommendations,
            }
            for d in report.dimensions
        ]

        linhas_gates = [
            {
                "run_id": run_id,
                "gate_id": g.gate_id,
                "passed": g.passed,
                "blocking": g.blocking,
                "reason": g.reason,
                "evidence": g.evidence,
            }
            for g in report.gates
        ]

        await self._executar("salvar run", self._upsert, TABELA_RUNS, [linha_run], "run_id")
        await self._executar(
            "salvar dimensões", self._upsert, TABELA_DIMENSOES, linhas_dim, "run_id,dimension"
        )
        await self._executar(
            "salvar gates", self._upsert, TABELA_GATES, linhas_gates, "run_id,gate_id"
        )
        return run_id

    async def buscar_por_questao(self, question_id: str) -> list[dict[str, Any]]:
        """Runs de uma questão, da mais recente para a mais antiga."""

        def _ler():
            return (
                self.client.table(TABELA_RUNS)
                .select("*")
                .eq("question_id", question_id)
                .order("created_at", desc=True)
                .execute()
                .data
            )

        return await self._executar("buscar runs", _ler)

    async def taxa_de_bloqueio_por_gate(self, score_version: str | None = None) -> dict[str, int]:
        """
        Quantas vezes cada gate reprovou.

        É a métrica que mostra onde o pipeline mais falha — e, quando um gate
        nunca dispara, se ele está de fato implementado.
        """

        def _ler():
            q = self.client.table(TABELA_GATES).select("gate_id,run_id").eq("passed", False)
            return q.limit(5000).execute().data

        linhas = await self._executar("contar gates", _ler)
        contagem: dict[str, int] = {}
        for linha in linhas:
            contagem[linha["gate_id"]] = contagem.get(linha["gate_id"], 0) + 1
        return dict(sorted(contagem.items(), key=lambda x: -x[1]))
