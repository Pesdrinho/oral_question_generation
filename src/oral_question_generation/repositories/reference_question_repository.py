"""Persistência do corpus histórico de questões."""

from __future__ import annotations

from typing import Any

from ..models.reference_question import QualityLevel, ReferenceQuestion
from .base import SupabaseRepository

TABELA = "reference_questions"
TABELA_EMBEDDINGS = "reference_question_embeddings"


def _para_linha(q: ReferenceQuestion) -> dict[str, Any]:
    return {
        "reference_id": q.reference_id,
        "discipline": q.discipline,
        "support_text": q.support_text,
        "questions": q.questions,
        "expected_answer": q.expected_answer,
        "criteria": q.criteria,
        "human_quality_level": q.human_quality_level,
        "origin": q.origin,
        "difficulty": q.difficulty,
        "source": q.source,
        "year": q.year,
        "tags": q.tags,
        "fingerprint": q.fingerprint,
        "is_holdout": q.is_holdout,
        "imported_at": q.imported_at.isoformat(),
        "metadata": q.metadata,
    }


class ReferenceQuestionRepository(SupabaseRepository):
    """Importa e consulta questões de referência."""

    async def importar(self, questoes: list[ReferenceQuestion]) -> dict[str, int]:
        """
        Importa em lote, de forma idempotente.

        O conflito é resolvido por `fingerprint` (índice único), então
        reimportar o mesmo material atualiza em vez de duplicar.
        """
        if not questoes:
            return {"recebidas": 0, "gravadas": 0}

        linhas = [_para_linha(q) for q in questoes]
        gravadas = await self._executar(
            "importar corpus", self._upsert, TABELA, linhas, "fingerprint"
        )
        return {"recebidas": len(questoes), "gravadas": len(gravadas or [])}

    async def listar(
        self,
        discipline: str | None = None,
        nivel: QualityLevel | None = None,
        incluir_holdout: bool = False,
        limite: int = 500,
    ) -> list[ReferenceQuestion]:
        """
        Lista questões do corpus.

        `incluir_holdout` é False por padrão de propósito: o holdout precisa
        ficar fora da calibração, e o default seguro evita contaminá-la por
        esquecimento.
        """

        def _ler():
            q = self.client.table(TABELA).select("*")
            if discipline:
                q = q.eq("discipline", discipline)
            if nivel:
                q = q.eq("human_quality_level", nivel)
            if not incluir_holdout:
                q = q.eq("is_holdout", False)
            return q.limit(limite).execute().data

        linhas = await self._executar("listar corpus", _ler)
        return [ReferenceQuestion.model_validate(linha) for linha in linhas]

    async def existe_fingerprint(self, fingerprint: str) -> bool:
        """Checagem barata usada pelo importador em modo dry-run."""

        def _ler():
            return (
                self.client.table(TABELA)
                .select("reference_id")
                .eq("fingerprint", fingerprint)
                .limit(1)
                .execute()
                .data
            )

        return bool(await self._executar("checar fingerprint", _ler))

    async def salvar_embedding(
        self, reference_id: str, modelo: str, embedding: list[float]
    ) -> None:
        """Um embedding por questão e por modelo, para não misturar espaços vetoriais."""
        linha = {
            "reference_id": reference_id,
            "embedding_model": modelo,
            "embedding": embedding,
            "dimensions": len(embedding),
        }
        await self._executar(
            "salvar embedding",
            self._upsert,
            TABELA_EMBEDDINGS,
            [linha],
            "reference_id,embedding_model",
        )

    async def contar_por_nivel(self, discipline: str | None = None) -> dict[str, int]:
        """Distribuição A/B/C, para acompanhar a cobertura do corpus."""

        def _ler():
            q = self.client.table(TABELA).select("human_quality_level")
            if discipline:
                q = q.eq("discipline", discipline)
            return q.limit(5000).execute().data

        linhas = await self._executar("contar corpus", _ler)
        contagem: dict[str, int] = {}
        for linha in linhas:
            chave = linha.get("human_quality_level") or "sem_nivel"
            contagem[chave] = contagem.get(chave, 0) + 1
        return contagem
