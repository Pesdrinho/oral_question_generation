"""
Montagem do `EvidenceBundle`.

O bundle reúne, antes da geração, todo o material confiável recuperado: trechos
do corpus, julgados e normas oficiais. Nenhum item é eleito principal e não há
ordem de autoridade — todos entram no material da geração com o mesmo peso. O
bundle é congelado: a crew deriva dele em vez de buscar livremente.
"""

from __future__ import annotations

import uuid
from typing import Any

from ..models.evidence import EvidenceBundle, EvidenceItem
from ..utils.document_classifier import identificador_fonte
from .source_verifier import MINIMO_PALAVRAS_CONTEUDO, verificar_lote


class EvidenceBuilderError(RuntimeError):
    """Não foi possível montar um bundle utilizável."""


def chunk_para_evidencia(
    resultado: dict[str, Any],
    discipline: str | None = None,
) -> EvidenceItem:
    """
    Converte um chunk do corpus vetorial em `EvidenceItem`.

    Nasce `secondary` + `retrieved`: o chunk tem texto, mas não tem URL oficial
    nem hash de origem que permita conferir que corresponde ao documento
    original. Chamar isso de fonte primária seria exatamente a promoção que o
    plano proíbe.
    """
    metadata = resultado.get("metadata") or {}
    conteudo = resultado.get("content") or ""
    identificador = identificador_fonte(metadata)

    return EvidenceItem(
        evidence_id=f"CORPUS:{identificador}",
        source_type="corpus_chunk",
        authority_level="secondary",
        verification_status="retrieved" if conteudo.strip() else "discovered",
        title=identificador,
        full_text=conteudo,
        discipline=discipline or metadata.get("disciplina") or metadata.get("area"),
        metadata={
            **metadata,
            "similarity": resultado.get("similarity"),
            "fonte": "corpus_vetorial",
        },
    )


def construir_bundle(
    itens: list[EvidenceItem],
    *,
    discipline: str,
    research_query: str = "",
    research_model: str = "",
    bundle_id: str | None = None,
    verificar: bool = True,
) -> EvidenceBundle:
    """
    Monta e congela o bundle a partir dos itens recuperados.

    Raises:
        EvidenceBuilderError: nenhum item com texto sobreviveu à verificação.
    """
    if not itens:
        raise EvidenceBuilderError("nenhuma evidência recuperada para montar o bundle")

    if verificar:
        aprovados, rejeitados = verificar_lote(itens)
    else:
        aprovados, rejeitados = list(itens), []

    if not aprovados:
        raise EvidenceBuilderError(
            f"todos os {len(itens)} itens recuperados foram rejeitados na verificação"
        )

    # Deduplicar por evidence_id, mantendo o de maior lastro.
    por_id: dict[str, EvidenceItem] = {}
    for item in aprovados:
        atual = por_id.get(item.evidence_id)
        if atual is None or item.palavras > atual.palavras:
            por_id[item.evidence_id] = item
    # Metadado processual descreve o processo, não o julgado: não é material.
    unicos = [
        i for i in por_id.values() if i.full_text.strip() and i.source_type != "process_metadata"
    ]
    if not unicos:
        raise EvidenceBuilderError("nenhum item recuperado tem texto utilizável")

    return EvidenceBundle(
        bundle_id=bundle_id or f"bundle-{uuid.uuid4().hex[:12]}",
        discipline=discipline,
        research_query=research_query,
        items=unicos,
        rejected_items=rejeitados,
        research_model=research_model,
    )


def bundle_tem_lastro_suficiente(bundle: EvidenceBundle) -> tuple[bool, str]:
    """
    O bundle sustenta um padrão de resposta?

    Checagem separada dos invariantes porque é um juízo de suficiência, não de
    validade: um bundle pode ser perfeitamente válido e ainda assim fino demais
    para fundamentar 600–800 palavras.
    """
    palavras = bundle.palavras_totais
    if palavras < MINIMO_PALAVRAS_CONTEUDO:
        return False, (
            f"apenas {palavras} palavras de lastro no bundle "
            f"(mínimo {MINIMO_PALAVRAS_CONTEUDO}); o gerador precisaria completar "
            "a partir de conhecimento pré-treinado"
        )
    return True, f"{palavras} palavras de lastro em {len(bundle.items)} item(ns)"
