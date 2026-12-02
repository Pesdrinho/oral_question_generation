"""Preparação determinística do contexto, executada antes de qualquer crew."""

from __future__ import annotations

import math
import re
import time
import unicodedata
import uuid
from typing import Any

from .config import MATERIAS
from .context_store import ContextStore, context_store
from .log_utils.research_logger import ResearchLog
from .models.evidence import EvidenceItem
from .models.generation_context import (
    ContextReadiness,
    GenerationContext,
    RejectedToolItem,
    ToolResult,
)
from .research import ResearchOrchestrator
from .research.evidence_builder import (
    EvidenceBuilderError,
    bundle_tem_lastro_suficiente,
    construir_bundle,
)
from .research.judgment_coherence import assess_judgment_coherence
from .research.sources.senado_legis import extrair_citacoes
from .tools.legal_sources_tools import consultar_legislacao, executar_async
from .tools.supabase_vector_tool import SupabaseVectorTool

_STOP_WORDS = {
    "direito",
    "brasileiro",
    "brasileira",
    "sobre",
    "para",
    "entre",
    "como",
    "uma",
    "das",
    "dos",
    "civil",
    "penal",
    "constitucional",
    "administrativo",
    "processual",
}

# Checagens que ficam registradas para auditoria mas não bloqueiam a geração.
#
# `rag_filtered_by_discipline` saiu do bloqueio quando a jurisprudência e a
# consulta a normas passaram a sustentar a questão sozinhas. O corpus vetorial
# cobre poucas matérias — Direito Agrário não tem um único documento indexado —,
# e exigir lastro dele reprovava, antes de qualquer crew rodar, disciplinas em
# que o acórdão e o texto oficial da norma já estavam recuperados. O que ele
# ainda faz, quando existe, é complementar: sugerir citações a verificar no
# Senado e enriquecer o bundle.
CHECAGENS_INFORMATIVAS = frozenset({"rag_filtered_by_discipline"})


class ContextNotReadyError(RuntimeError):
    """A pesquisa terminou, mas não há contexto seguro para gerar."""

    def __init__(self, context: GenerationContext):
        self.context = context
        super().__init__(self._mensagem(context))

    @staticmethod
    def _mensagem(context: GenerationContext) -> str:
        reasons = "; ".join(context.readiness.reasons) or "contexto sem lastro suficiente"
        return f"contexto '{context.context_id}' bloqueado: {reasons}"


class JurisprudenciaNaoEncontradaError(ContextNotReadyError):
    """
    Nenhum julgado utilizável para a matéria e o tema pesquisados.

    Erro próprio porque é a única ausência que realmente impede gerar: a
    questão nasce do acórdão, e as normas citadas nele são buscadas em fonte
    oficial. Sem julgado não há do que partir — enquanto a ausência de
    lastro no corpus vetorial apenas retira um complemento.
    """

    @staticmethod
    def _mensagem(context: GenerationContext) -> str:
        detalhe = "; ".join(context.readiness.reasons)
        return (
            "Jurisprudência não encontrada para "
            f"'{context.research_query}' (matéria: {context.discipline})"
            f"{f': {detalhe}' if detalhe else ''}"
        )


def _normalize(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value or "")
    without_accents = "".join(char for char in normalized if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", without_accents.lower()).strip()


def _query_terms(query: str) -> set[str]:
    return {
        token for token in _normalize(query).split() if len(token) >= 4 and token not in _STOP_WORDS
    }


def _has_query_coverage(text: str, query: str) -> bool:
    terms = _query_terms(query)
    if not terms:
        return True
    searchable = _normalize(text)
    matched_terms = {term for term in terms if term in searchable}
    minimum_matches = max(2, math.ceil(len(terms) * 0.6)) if len(terms) >= 3 else 1
    return len(matched_terms) >= minimum_matches


def _is_relevant(item: EvidenceItem, query: str) -> bool:
    """Impede que termos dispersos em um documento longo criem falsa aderência."""
    # Norma citada por material já aceito (chunk RAG ou julgado coerente) é
    # relevante pela citação, não por repetir as palavras da consulta.
    if item.source_type == "statute" and item.metadata.get("relevance_basis") in (
        "citation_from_accepted_rag",
        "citation_from_accepted_judgment",
    ):
        return True
    content = item.full_text
    if item.source_type != "corpus_chunk":
        content = content[:2500]
    return _has_query_coverage(f"{item.title} {content}", query)


def _metadata_discipline(metadata: dict[str, Any]) -> str:
    return str(
        metadata.get("disciplina") or metadata.get("area") or metadata.get("area_direito") or ""
    ).strip()


def _filter_rag_results(
    results: list[dict[str, Any]], discipline: str, query: str
) -> tuple[list[dict[str, Any]], list[RejectedToolItem]]:
    accepted: list[dict[str, Any]] = []
    rejected: list[RejectedToolItem] = []
    expected = _normalize(discipline)
    for result in results:
        metadata = result.get("metadata") or {}
        actual = _metadata_discipline(metadata)
        item_id = str(metadata.get("chunk_id") or metadata.get("document_name") or "")
        title = str(metadata.get("referencia") or metadata.get("document_name") or "")
        if not actual:
            rejected.append(
                RejectedToolItem(
                    item_id=item_id,
                    title=title,
                    reason="resultado sem metadado de disciplina",
                )
            )
            continue
        if _normalize(actual) != expected:
            rejected.append(
                RejectedToolItem(
                    item_id=item_id,
                    title=title,
                    reason=f"disciplina divergente: esperado '{discipline}', recebido '{actual}'",
                )
            )
            continue
        if not _has_query_coverage(f"{title} {result.get('content') or ''}", query):
            rejected.append(
                RejectedToolItem(
                    item_id=item_id,
                    title=title,
                    reason="conteúdo sem cobertura temática suficiente",
                )
            )
            continue
        accepted.append(result)
    return accepted, rejected


def _citations_from_rag(results: list[dict[str, Any]]) -> list[Any]:
    text = "\n".join(
        f"{(result.get('metadata') or {}).get('referencia') or ''}\n{result.get('content') or ''}"
        for result in results
    )
    citations = [
        citation for citation in extrair_citacoes(text, limite=4) if citation.identificavel
    ]
    unique: dict[tuple[str, str, str, str], Any] = {}
    for citation in citations:
        key = (citation.sigla, citation.numero, citation.ano, citation.artigo or "")
        unique.setdefault(key, citation)
    return list(unique.values())


def _rotulo_fonte_juris(report: Any) -> str:
    """Base de jurisprudência que efetivamente respondeu, para o rótulo do bundle."""
    fonte = (getattr(report, "jurisprudencia_fonte", None) or {}).get("fonte_que_respondeu")
    return {"exordial": "exordial", "jurisprudencias_ai": "jurisprudencias.ai"}.get(
        fonte or "", "jurisprudencias.ai"
    )


# Quantas normas citadas pelos julgados conferir por contexto. Cada uma custa
# duas chamadas (Senado e Planalto), gratuitas mas lentas.
MAX_NORMAS_DOS_JULGADOS = 3


def _citations_from_judgments(judgments: list[EvidenceItem]) -> list[Any]:
    """Citações identificáveis na âncora primeiro, depois nos complementares."""
    ordenados = sorted(judgments, key=lambda i: i.metadata.get("papel_no_bundle") == "complementar")
    unique: dict[tuple[str, str, str, str], Any] = {}
    for item in ordenados:
        for citation in extrair_citacoes(item.full_text, limite=MAX_NORMAS_DOS_JULGADOS):
            if not citation.identificavel:
                continue
            key = (citation.sigla, citation.numero, citation.ano, citation.artigo or "")
            unique.setdefault(key, citation)
            if len(unique) >= MAX_NORMAS_DOS_JULGADOS:
                return list(unique.values())
    return list(unique.values())


def _conferir_legislacao(
    citations: list[Any],
    *,
    discipline: str,
    query: str,
    tool: str,
    relevance_basis: str,
) -> tuple[list[EvidenceItem], ToolResult | None]:
    """
    Confere vigência (Senado) e texto (Planalto) das citações.

    Norma revogada ou sem texto consolidado é rejeitada com motivo; nada é
    inventado. Sem citações, não consulta nada e não registra resultado.
    """
    if not citations:
        return [], None
    started = time.monotonic()
    accepted: list[EvidenceItem] = []
    rejected: list[RejectedToolItem] = []
    for citation in citations:
        reference = str(citation)
        try:
            data = executar_async(consultar_legislacao(reference, citation.artigo or ""))
            evidence = _legislation_evidence(data, discipline, relevance_basis=relevance_basis)
        except Exception as error:  # noqa: BLE001 - rejection remains auditable
            rejected.append(
                RejectedToolItem(
                    item_id=reference, title=reference, reason=f"{type(error).__name__}: {error}"
                )
            )
            continue
        if evidence is None:
            reason = str(
                data.get("erro_texto")
                or data.get("erro_vigencia")
                or "texto consolidado não recuperado"
            )
            rejected.append(RejectedToolItem(item_id=reference, title=reference, reason=reason))
            continue
        if data.get("revogado"):
            rejected.append(
                RejectedToolItem(
                    item_id=evidence.evidence_id,
                    title=evidence.title,
                    reason="dispositivo revogado",
                )
            )
            continue
        accepted.append(evidence)

    return accepted, ToolResult(
        tool=tool,
        query=query,
        filters={"citations": [str(citation) for citation in citations]},
        status="ok" if accepted else "failed",
        raw_count=len(citations),
        accepted_count=len(accepted),
        accepted_ids=[item.evidence_id for item in accepted],
        rejected_items=rejected,
        duration_ms=round((time.monotonic() - started) * 1000, 1),
    )


def _source_evidence_ids(source_name: str, items: list[EvidenceItem]) -> list[str]:
    """Relate source-level logs to the evidence IDs that source produced."""
    normalized = _normalize(source_name)
    source_markers: tuple[str, ...]
    if normalized.startswith("jurisprudencias ai"):
        source_markers = ("jurisprudencias_ai",)
    elif normalized.startswith("exordial"):
        source_markers = ("exordial",)
    elif normalized.startswith("stj dados abertos"):
        source_markers = ("stj_dados_abertos",)
    elif normalized.startswith("senado legis"):
        source_markers = ("senado_dados_abertos",)
    elif normalized.startswith("datajud"):
        source_markers = ("datajud",)
    elif normalized.startswith("corpus vetorial"):
        source_markers = ("corpus_vetorial",)
    else:
        source_markers = ()

    tribunal_match = re.search(r"\[([^]]+)]", source_name)
    tribunal = tribunal_match.group(1).upper() if tribunal_match else ""
    return [
        item.evidence_id
        for item in items
        if str(item.metadata.get("fonte") or "") in source_markers
        and (not tribunal or (item.tribunal or "").upper() == tribunal)
    ]


def _legislation_evidence(
    data: dict[str, Any],
    discipline: str,
    *,
    relevance_basis: str = "citation_from_accepted_rag",
) -> EvidenceItem | None:
    text = str(data.get("texto") or "").strip()
    official_url = str(data.get("url_texto") or "").strip()
    if not text or not official_url:
        return None
    article = str(data.get("artigo") or "").strip()
    title = str(data.get("norma") or data.get("referencia") or "Norma federal")
    if article:
        title = f"{title} — art. {article}"
    identity = ":".join(
        part
        for part in (
            str(data.get("sigla") or "NORMA"),
            str(data.get("numero") or ""),
            str(data.get("ano") or ""),
            f"art-{article}" if article else "texto",
        )
        if part
    )
    return EvidenceItem(
        evidence_id=f"PLANALTO:{identity}",
        source_type="statute",
        authority_level="official_primary",
        verification_status="content_verified",
        title=title,
        full_text=text,
        official_url=official_url,
        discipline=discipline,
        metadata={
            "urn": data.get("urn"),
            "norma": data.get("norma"),
            "sigla": data.get("sigla"),
            "numero": data.get("numero"),
            "ano": data.get("ano"),
            "artigo": data.get("artigo"),
            "texto": text,
            "url_texto": official_url,
            "situacao": data.get("situacao"),
            "revogado": data.get("revogado", False),
            "fonte": "senado+planalto",
            "relevance_basis": relevance_basis,
            # Norma citada pelo julgado fundamenta a questão; não a ancora.
            **(
                {"papel_no_bundle": "apoio_normativo"}
                if relevance_basis == "citation_from_accepted_judgment"
                else {}
            ),
        },
    )


class GenerationContextPreparer:
    """Executa RAG e fontes oficiais e entrega um contexto pronto ou bloqueado."""

    def __init__(self, store: ContextStore | None = None) -> None:
        self.store = store or context_store

    def prepare(
        self,
        discipline: str,
        *,
        theme: str = "",
        research_query: str = "",
        request_id: str = "",
        context_id: str | None = None,
        research_log: ResearchLog | None = None,
    ) -> GenerationContext:
        request_id = request_id or f"req_{uuid.uuid4().hex[:12]}"
        query = (research_query or theme or discipline).strip()
        log = research_log or ResearchLog(request_id=request_id)
        tool_results: list[ToolResult] = []

        rag_started = time.monotonic()
        rag_raw: list[dict[str, Any]] = []
        rag_error: str | None = None
        try:
            rag_tool = SupabaseVectorTool(max_results=3, min_similarity=0.5)
            rag_response = rag_tool._run(query=query, area=discipline, disciplina=discipline)
            rag_raw = list(getattr(rag_tool, "_last_results", []) or [])
            if not rag_raw and str(rag_response).startswith("ERRO"):
                rag_error = str(rag_response)
        except Exception as error:  # noqa: BLE001 - diagnostic result, not hidden fallback
            rag_error = f"{type(error).__name__}: {error}"

        rag_accepted, rag_rejected = _filter_rag_results(rag_raw, discipline, query)
        rag_status = "failed" if rag_error else ("ok" if rag_accepted else "empty")
        tool_results.append(
            ToolResult(
                tool="supabase_rag",
                query=query,
                filters={"area": discipline, "disciplina": discipline},
                status=rag_status,
                raw_count=len(rag_raw),
                accepted_count=len(rag_accepted),
                accepted_ids=[
                    str((item.get("metadata") or {}).get("chunk_id") or "") for item in rag_accepted
                ],
                rejected_items=rag_rejected,
                duration_ms=round((time.monotonic() - rag_started) * 1000, 1),
                error=rag_error,
            )
        )

        legislation_items, legislation_result = _conferir_legislacao(
            _citations_from_rag(rag_accepted),
            discipline=discipline,
            query=query,
            tool="senado_planalto_legislation",
            relevance_basis="citation_from_accepted_rag",
        )
        if legislation_result is not None:
            tool_results.append(legislation_result)

        official_error: str | None = None
        report = None
        official_started = time.monotonic()

        async def _research():
            async with ResearchOrchestrator(log=log) as orchestrator:
                return await orchestrator.pesquisar(
                    query,
                    discipline=discipline,
                    chunks_corpus=rag_accepted,
                    consulta_jurisprudencia=query,
                )

        try:
            report = executar_async(_research())
        except Exception as error:  # noqa: BLE001 - context becomes blocked with explicit reason
            official_error = f"{type(error).__name__}: {error}"

        if report and report.bloco:
            fonte_juris = getattr(report, "jurisprudencia_fonte", None) or {}
            for source in report.bloco.registros:
                status_map = {"ok": "ok", "vazio": "empty", "falha": "failed", "pulado": "skipped"}
                accepted_ids = _source_evidence_ids(source.fonte, report.itens)
                filtros: dict[str, Any] = {"discipline": discipline}
                if fonte_juris and _normalize(source.fonte).startswith(
                    ("exordial", "jurisprudencias ai")
                ):
                    # Qual base respondeu, se houve reserva, e o consumo — sem chave.
                    filtros["jurisprudencia_fonte"] = {
                        chave: valor for chave, valor in fonte_juris.items() if chave != "eventos"
                    }
                tool_results.append(
                    ToolResult(
                        tool=source.fonte,
                        query=source.consulta or query,
                        filters=filtros,
                        status=status_map[source.status],
                        raw_count=source.itens,
                        accepted_count=source.itens if source.status == "ok" else 0,
                        accepted_ids=accepted_ids,
                        duration_ms=round(source.duracao * 1000, 1),
                        source=source.origem,
                        error=source.detalhe if source.status == "falha" else None,
                    )
                )
        elif official_error:
            tool_results.append(
                ToolResult(
                    tool="official_research",
                    query=query,
                    filters={"discipline": discipline},
                    status="failed",
                    duration_ms=round((time.monotonic() - official_started) * 1000, 1),
                    error=official_error,
                )
            )

        bundle = None
        rejected_evidence: list[RejectedToolItem] = []
        if report:
            subject_validated_items: list[EvidenceItem] = []
            subject_rejected: list[RejectedToolItem] = []
            judgment_count = 0
            for item in report.itens:
                if item.source_type != "judgment":
                    subject_validated_items.append(item)
                    continue

                judgment_count += 1
                assessment = assess_judgment_coherence(
                    item,
                    discipline=discipline,
                    query=query,
                )
                if assessment.coherent:
                    subject_validated_items.append(
                        item.model_copy(
                            update={
                                "metadata": {
                                    **item.metadata,
                                    "subject_coherence": assessment.as_dict(),
                                }
                            }
                        )
                    )
                else:
                    subject_rejected.append(
                        RejectedToolItem(
                            item_id=item.evidence_id,
                            title=item.title,
                            reason="; ".join(assessment.reasons),
                        )
                    )

            coherent_judgments = [
                item for item in subject_validated_items if item.source_type == "judgment"
            ]
            tool_results.append(
                ToolResult(
                    tool="jurisprudence_subject_coherence",
                    query=query,
                    filters={
                        "discipline": discipline,
                        "basis": "retrieved_title_and_full_text",
                        "metadata_tags_used_as_proof": False,
                    },
                    status=(
                        "ok" if coherent_judgments else "empty" if judgment_count else "skipped"
                    ),
                    raw_count=judgment_count,
                    accepted_count=len(coherent_judgments),
                    accepted_ids=[item.evidence_id for item in coherent_judgments],
                    rejected_items=subject_rejected,
                    source="local",
                )
            )

            # Normas citadas pelos julgados aceitos (âncora e complementares):
            # conferidas no Senado/Planalto antes das crews, para que a
            # fundamentação legal venha do texto vigente e não da memória do
            # modelo. Sem isso, com o RAG fora, nenhuma norma era conferida.
            ja_conferidas = {
                (
                    i.metadata.get("sigla"),
                    i.metadata.get("numero"),
                    i.metadata.get("ano"),
                    str(i.metadata.get("artigo") or ""),
                )
                for i in legislation_items
            }
            citacoes_julgados = [
                c
                for c in _citations_from_judgments(coherent_judgments)
                if (c.sigla, c.numero, c.ano, c.artigo or "") not in ja_conferidas
            ]
            normas_julgados, resultado_normas = _conferir_legislacao(
                citacoes_julgados,
                discipline=discipline,
                query=query,
                tool="senado_planalto_legislation_from_judgments",
                relevance_basis="citation_from_accepted_judgment",
            )
            legislation_items.extend(normas_julgados)
            if resultado_normas is not None:
                tool_results.append(resultado_normas)

            relevant_items: list[EvidenceItem] = []
            legislation_ids = {item.evidence_id for item in legislation_items}
            relevance_candidates = [*subject_validated_items, *legislation_items]
            for item in relevance_candidates:
                # These statutes were discovered from citations in an already
                # accepted RAG chunk. Requiring the whole user query to appear
                # verbatim in one article discards the official source that
                # proves the citation (for example CF art. 5º on transfusion).
                linked_official_statute = item.evidence_id in legislation_ids
                if linked_official_statute or _is_relevant(item, query):
                    relevant_items.append(item)
                else:
                    rejected_evidence.append(
                        RejectedToolItem(
                            item_id=item.evidence_id,
                            title=item.title,
                            reason="conteúdo sem correspondência lexical com o tema pesquisado",
                        )
                    )
            tool_results.append(
                ToolResult(
                    tool="context_relevance_filter",
                    query=query,
                    filters={
                        "discipline": discipline,
                        "official_statutes_linked_from_accepted_rag": True,
                    },
                    status="ok" if relevant_items else "empty",
                    raw_count=len(relevance_candidates),
                    accepted_count=len(relevant_items),
                    accepted_ids=[item.evidence_id for item in relevant_items],
                    rejected_items=rejected_evidence,
                    source="local",
                )
            )
            try:
                bundle = construir_bundle(
                    relevant_items,
                    discipline=discipline,
                    research_query=query,
                    research_model=f"corpus+senado+{_rotulo_fonte_juris(report)}+stj",
                )
            except EvidenceBuilderError as error:
                official_error = str(error)

        judgments_in_bundle = (
            [item for item in bundle.items if item.source_type == "judgment"] if bundle else []
        )
        checks = {
            "rag_filtered_by_discipline": bool(rag_accepted),
            "jurisprudence_found": bool(judgments_in_bundle),
            "evidence_bundle_created": bundle is not None,
            "anchor_has_content": bool(bundle and bundle.anchor.full_text.strip()),
            "anchor_is_relevant": bool(bundle and _is_relevant(bundle.anchor, query)),
            "judgments_coherent_or_absent": bool(
                bundle
                and all(
                    item.source_type != "judgment"
                    or bool((item.metadata.get("subject_coherence") or {}).get("coherent"))
                    for item in bundle.items
                )
            ),
        }
        reasons: list[str] = []
        if not checks["jurisprudence_found"]:
            reasons.append("nenhum julgado utilizável foi recuperado das fontes oficiais")
        if not checks["evidence_bundle_created"]:
            reasons.append(official_error or "nenhum EvidenceBundle pôde ser construído")
        if bundle:
            sufficient, reason = bundle_tem_lastro_suficiente(bundle)
            checks["sufficient_evidence"] = sufficient
            if not sufficient:
                reasons.append(reason)
        else:
            checks["sufficient_evidence"] = False

        readiness = ContextReadiness(
            ready=all(
                aprovado for nome, aprovado in checks.items() if nome not in CHECAGENS_INFORMATIVAS
            ),
            checks=checks,
            reasons=reasons,
        )
        prompt_context = self._render_prompt_context(discipline, theme or query, bundle)
        manifest = self._render_manifest(
            discipline=discipline,
            theme=theme or query,
            query=query,
            bundle=bundle,
            tool_results=tool_results,
            readiness=readiness,
        )
        context = GenerationContext(
            context_id=context_id or f"ctx_{uuid.uuid4().hex[:12]}",
            request_id=request_id,
            discipline=discipline,
            subject_id=MATERIAS.get(discipline, ""),
            theme=theme or query,
            research_query=query,
            bundle=bundle,
            tool_results=tool_results,
            readiness=readiness,
            prompt_context=prompt_context,
            manifest=manifest,
        )
        self.store.save(context)
        return context

    # Teto de palavras do material complementar no prompt. A âncora tem o seu
    # próprio limite (1.000); o apoio não pode crescer a ponto de diluí-la.
    MAX_PALAVRAS_APOIO = 900
    MAX_PALAVRAS_POR_APOIO = 350

    @staticmethod
    def _render_support(bundle, anchor) -> str:
        """
        Material de apoio, em ordem de utilidade e com orçamento de palavras.

        1. Normas conferidas no Senado/Planalto (texto vigente): sustentam a
           fundamentação legal sem depender de memória do modelo.
        2. Ementas complementares do mesmo ranking: contraponto ou confirmação
           da tese, rotuladas para não serem tratadas como a âncora.
        3. O que mais houver (chunks do corpus etc.).
        """
        outros = [item for item in bundle.items if item.evidence_id != anchor.evidence_id]

        def ordem(item) -> int:
            if item.source_type == "statute":
                return 0
            if item.metadata.get("papel_no_bundle") == "complementar":
                return 1
            return 2

        blocos: list[str] = []
        restante = GenerationContextPreparer.MAX_PALAVRAS_APOIO
        for item in sorted(outros, key=ordem):
            if restante <= 0:
                break
            limite = min(GenerationContextPreparer.MAX_PALAVRAS_POR_APOIO, restante)
            palavras = item.full_text.split()
            trecho = " ".join(palavras[:limite])
            if len(palavras) > limite:
                trecho += " [...]"
            if item.source_type == "statute":
                rotulo = "NORMA CONFERIDA (texto vigente, fonte oficial)"
            elif item.metadata.get("papel_no_bundle") == "complementar":
                rotulo = (
                    "EMENTA COMPLEMENTAR (outro julgado; use só para confirmar ou "
                    "contrapor a tese, nunca misture os fatos com os da âncora)"
                )
            else:
                rotulo = "MATERIAL DA MESMA PESQUISA"
            blocos.append(f"[{item.evidence_id}] {rotulo}\n{item.title}\n{trecho}")
            restante -= min(len(palavras), limite)
        return "\n\n".join(blocos)

    @staticmethod
    def _render_prompt_context(discipline: str, theme: str, bundle) -> str:
        if bundle is None:
            return (
                f"CONTEXTO BLOQUEADO\nDISCIPLINA: {discipline}\nTEMA: {theme}\n"
                "Nenhum material juridicamente suficiente foi recuperado."
            )
        anchor = bundle.anchor
        words = anchor.full_text.split()
        anchor_text = " ".join(words[:1000])
        if len(words) > 1000:
            anchor_text += f"\n[...] ({len(words)} palavras no documento completo)"
        support_text = GenerationContextPreparer._render_support(bundle, anchor)
        judgments = [item for item in bundle.items if item.source_type == "judgment"]
        coherence_lines: list[str] = []
        for item in judgments:
            assessment = item.metadata.get("subject_coherence") or {}
            discipline_terms = ", ".join(assessment.get("discipline_terms_matched") or [])
            theme_terms = ", ".join(assessment.get("query_terms_matched") or [])
            caveat = str(item.metadata.get("citation_caveat") or "").strip()
            coherence_lines.append(
                f"- {item.evidence_id}: "
                f"{'CONFIRMADA' if assessment.get('coherent') else 'NÃO CONFIRMADA'}; "
                f"base=texto recuperado; matéria=[{discipline_terms or 'sem sinais'}]; "
                f"tema=[{theme_terms or 'sem sinais'}]; "
                f"cobertura={float(assessment.get('query_coverage') or 0.0):.1%}"
                f"{f'; ressalva={caveat}' if caveat else ''}"
            )
        coherence_text = "\n".join(coherence_lines) or "- nenhum acórdão incluído no bundle"
        return (
            "CONTEXTO JURÍDICO VALIDADO — USE SOMENTE ESTE MATERIAL\n"
            f"DISCIPLINA: {discipline}\n"
            f"TEMA: {theme}\n"
            f"ÂNCORA: {anchor.title or anchor.evidence_id}\n"
            f"EVIDENCE_ID: {anchor.evidence_id}\n"
            f"TRIBUNAL/PROCESSO: {anchor.tribunal or 'n/d'} / {anchor.process_number or 'n/d'}\n"
            f"FONTE OFICIAL: {anchor.official_url or 'não disponível'}\n\n"
            "ATESTADO DE ADERÊNCIA DOS ACÓRDÃOS À MATÉRIA E AO TEMA "
            "(metadados/tags não usados como prova):\n"
            f"{coherence_text}\n\n"
            f"CONTEÚDO DA ÂNCORA:\n{anchor_text}\n\n"
            f"MATERIAL COMPLEMENTAR DA MESMA PESQUISA:\n{support_text or 'nenhum'}"
        )

    @staticmethod
    def _render_manifest(
        *, discipline: str, theme: str, query: str, bundle, tool_results, readiness
    ) -> str:
        anchor = bundle.anchor if bundle else None
        lines = [
            "CONTEXTO PREPARADO",
            f"Matéria: {discipline}",
            f"Tema: {theme}",
            f"Consulta: {query}",
            (
                f"Âncora: {anchor.title or anchor.evidence_id} | "
                f"{anchor.authority_level}/{anchor.verification_status} | "
                f"{anchor.palavras} palavras"
                if anchor
                else "Âncora: não disponível"
            ),
        ]
        for result in tool_results:
            lines.append(
                f"Tool {result.tool}: {result.status} | brutos={result.raw_count} | "
                f"aceitos={result.accepted_count} | rejeitados={result.rejected_count} | "
                f"{result.duration_ms:.1f}ms"
            )
            if result.accepted_ids:
                lines.append(f"  IDs aceitos: {', '.join(result.accepted_ids[:5])}")
            for rejected in result.rejected_items[:5]:
                lines.append(f"  Rejeitado {rejected.item_id or rejected.title}: {rejected.reason}")
        lines.append(f"Readiness: {'READY' if readiness.ready else 'BLOCKED'}")
        lines.extend(f"Motivo: {reason}" for reason in readiness.reasons)
        return "\n".join(lines)
