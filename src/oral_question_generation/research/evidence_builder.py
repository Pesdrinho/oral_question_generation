"""
Montagem do `EvidenceBundle`.

Substitui `_selecionar_documento_ancora`, que rodava **depois** da Question Crew
e escolhia a âncora pelo top-1 de similaridade do que o agente tivesse buscado.
Aqui a âncora é decidida antes da geração, sobre material já verificado, e o
bundle é congelado — a crew passa a derivar dele em vez de buscar livremente.

A escolha da âncora segue a política vigente (ADR-1):

- `strict`: só fonte oficial primária com inteiro teor verificado.
- `corpus_anchored`: aceita o melhor material disponível, preferindo sempre o
  mais forte — oficial verificado, depois oficial, depois corpus próprio.
"""

from __future__ import annotations

import uuid
from typing import Any

from ..models.evidence import (
    EvidenceBundle,
    EvidenceItem,
    EvidencePolicy,
    politica_vigente,
)
from ..utils.document_classifier import identificador_ancora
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
    identificador = identificador_ancora(metadata)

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


def _forca_da_ancora(item: EvidenceItem) -> tuple[int, float, int]:
    """
    Ordena candidatos por autoridade, aderência da recuperação e volume.

    Entre itens do mesmo nível, a similaridade RAG precisa vir antes do volume:
    escolher o maior chunk pode trocar o tema da questão. O volume só desempata
    quando a origem não oferece score ou quando os scores são iguais.
    """
    if item.e_fonte_primaria_verificada:
        nivel = 3
    elif item.authority_level == "official_primary":
        nivel = 2
    elif item.authority_level == "official_metadata":
        nivel = 0  # metadado nunca é bom âncora: não é fundamento
    else:
        nivel = 1
    similarity = item.metadata.get("similarity")
    similarity_score = float(similarity) if isinstance(similarity, (int, float)) else 0.0
    return (nivel, similarity_score, item.palavras)


# Itens marcados com estes papéis entram no bundle, mas não disputam a âncora.
PAPEIS_DE_APOIO = frozenset({"complementar", "apoio_normativo"})


def escolher_ancora(
    itens: list[EvidenceItem],
    politica: EvidencePolicy,
) -> EvidenceItem:
    """
    Escolhe o item-âncora.

    Raises:
        EvidenceBuilderError: nenhum candidato satisfaz a política.
    """
    candidatos = [i for i in itens if i.full_text.strip()]
    if not candidatos:
        raise EvidenceBuilderError("nenhum item com texto para servir de âncora")

    if politica == "strict":
        oficiais = [i for i in candidatos if i.e_fonte_primaria_verificada]
        if not oficiais:
            raise EvidenceBuilderError(
                "política 'strict' exige fonte oficial primária com conteúdo verificado, "
                "e nenhum item recuperado satisfaz esse critério"
            )
        candidatos = oficiais

    # Metadado processual não ancora: descreve o processo, não o julgado.
    sem_metadado = [i for i in candidatos if i.source_type != "process_metadata"]
    if sem_metadado:
        candidatos = sem_metadado

    # Material de apoio nunca é âncora: ementa complementar (o desempate por
    # volume trocaria o vencedor do ranking por outro caso) e norma citada pelo
    # julgado (a questão nasce do acórdão; a norma que ele cita o fundamenta).
    principais = [i for i in candidatos if i.metadata.get("papel_no_bundle") not in PAPEIS_DE_APOIO]
    if principais:
        candidatos = principais

    return max(candidatos, key=_forca_da_ancora)


def construir_bundle(
    itens: list[EvidenceItem],
    *,
    discipline: str,
    research_query: str = "",
    research_model: str = "",
    politica: EvidencePolicy | None = None,
    bundle_id: str | None = None,
    verificar: bool = True,
) -> EvidenceBundle:
    """
    Monta e congela o bundle a partir dos itens recuperados.

    Raises:
        EvidenceBuilderError: sem itens utilizáveis ou sem âncora válida.
    """
    if not itens:
        raise EvidenceBuilderError("nenhuma evidência recuperada para montar o bundle")

    politica = politica or politica_vigente()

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
    unicos = list(por_id.values())

    ancora = escolher_ancora(unicos, politica)

    return EvidenceBundle(
        bundle_id=bundle_id or f"bundle-{uuid.uuid4().hex[:12]}",
        discipline=discipline,
        research_query=research_query,
        anchor_evidence_id=ancora.evidence_id,
        items=unicos,
        rejected_items=rejeitados,
        research_model=research_model,
        policy=politica,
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
