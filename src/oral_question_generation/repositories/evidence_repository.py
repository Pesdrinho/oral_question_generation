"""Persistência de bundles de evidência."""

from __future__ import annotations

from typing import Any

from ..models.evidence import EvidenceBundle, EvidenceItem
from .base import RepositoryError, SupabaseRepository

TABELA_BUNDLES = "evidence_bundles"
TABELA_ITENS = "evidence_items"


def _item_para_linha(item: EvidenceItem, bundle_id: str, rejeitado: bool) -> dict[str, Any]:
    return {
        "evidence_id": item.evidence_id,
        "bundle_id": bundle_id,
        "source_type": item.source_type,
        "authority_level": item.authority_level,
        "verification_status": item.verification_status,
        "title": item.title,
        "full_text": item.full_text,
        "sha256": item.sha256,
        "official_url": item.official_url,
        "tribunal": item.tribunal,
        "process_number": item.process_number,
        "decision_date": item.decision_date.isoformat() if item.decision_date else None,
        "publication_date": item.publication_date.isoformat() if item.publication_date else None,
        "judging_body": item.judging_body,
        "rapporteur": item.rapporteur,
        "discipline": item.discipline,
        "retrieved_at": item.retrieved_at.isoformat(),
        "supported_claims": item.supported_claims,
        "metadata": item.metadata,
        "rejected": rejeitado,
    }


def _linha_para_item(linha: dict[str, Any]) -> EvidenceItem:
    dados = {k: v for k, v in linha.items() if k not in ("bundle_id", "rejected")}
    return EvidenceItem.model_validate(dados)


class EvidenceRepository(SupabaseRepository):
    """Grava e lê `EvidenceBundle`."""

    async def salvar(self, bundle: EvidenceBundle, question_id: str | None = None) -> str:
        """
        Persiste o bundle e seus itens.

        Idempotente por `(bundle_id, evidence_id)`: regravar o mesmo bundle
        atualiza as linhas em vez de duplicá-las.
        """
        linha_bundle = {
            "bundle_id": bundle.bundle_id,
            "discipline": bundle.discipline,
            "research_query": bundle.research_query,
            "anchor_evidence_id": bundle.anchor_evidence_id,
            "generated_at": bundle.generated_at.isoformat(),
            "research_model": bundle.research_model,
            "policy": bundle.policy,
            "policy_version": bundle.policy_version,
            "question_id": question_id,
        }
        linhas_itens = [_item_para_linha(i, bundle.bundle_id, False) for i in bundle.items] + [
            _item_para_linha(i, bundle.bundle_id, True) for i in bundle.rejected_items
        ]

        await self._executar(
            "salvar bundle", self._upsert, TABELA_BUNDLES, [linha_bundle], "bundle_id"
        )
        await self._executar(
            "salvar itens", self._upsert, TABELA_ITENS, linhas_itens, "bundle_id,evidence_id"
        )
        return bundle.bundle_id

    async def buscar(self, bundle_id: str) -> EvidenceBundle | None:
        """Reconstrói o bundle. Devolve None se não existir."""

        def _ler():
            b = self.client.table(TABELA_BUNDLES).select("*").eq("bundle_id", bundle_id).execute()
            if not b.data:
                return None
            itens = self.client.table(TABELA_ITENS).select("*").eq("bundle_id", bundle_id).execute()
            return b.data[0], itens.data

        resultado = await self._executar("buscar bundle", _ler)
        if resultado is None:
            return None

        linha, linhas_itens = resultado
        ativos = [_linha_para_item(x) for x in linhas_itens if not x.get("rejected")]
        rejeitados = [_linha_para_item(x) for x in linhas_itens if x.get("rejected")]

        if not ativos:
            raise RepositoryError("buscar bundle", f"bundle '{bundle_id}' sem itens ativos")

        return EvidenceBundle(
            bundle_id=linha["bundle_id"],
            discipline=linha["discipline"],
            research_query=linha.get("research_query", ""),
            anchor_evidence_id=linha["anchor_evidence_id"],
            items=ativos,
            rejected_items=rejeitados,
            generated_at=linha["generated_at"],
            research_model=linha.get("research_model", ""),
            policy=linha.get("policy", "corpus_anchored"),
            policy_version=linha.get("policy_version", "1.0"),
        )

    async def buscar_por_hash(self, sha256: str) -> list[dict[str, Any]]:
        """Itens com o mesmo conteúdo, para deduplicar entre execuções."""

        def _ler():
            return (
                self.client.table(TABELA_ITENS)
                .select("bundle_id,evidence_id,title,official_url")
                .eq("sha256", sha256)
                .execute()
                .data
            )

        return await self._executar("buscar por hash", _ler)
