from __future__ import annotations

from unittest.mock import Mock, patch

import pytest

from src.oral_question_generation.context_preparer import (
    GenerationContextPreparer,
    _is_relevant,
    _legislation_evidence,
)
from src.oral_question_generation.context_store import ContextStore
from src.oral_question_generation.log_utils.research_logger import (
    BlocoPesquisa,
    RegistroFonte,
)
from src.oral_question_generation.models.evidence import EvidenceItem
from src.oral_question_generation.research.evidence_builder import chunk_para_evidencia
from src.oral_question_generation.research.orchestrator import RelatorioPesquisa


def _rag_result(discipline: str = "Direito Civil") -> dict:
    return {
        "content": " ".join(
            ["A cláusula de não concorrência precisa ter limitação temporal e espacial."] * 20
        ),
        "similarity": 0.91,
        "metadata": {
            "chunk_id": "civil-1",
            "document_name": "Cláusula de não concorrência",
            "referencia": "REsp 2.185.015-SC",
            "disciplina": discipline,
            "area": discipline,
            "tipo": "jurisprudencia",
        },
    }


def _judgment(discipline: str = "Direito Civil") -> EvidenceItem:
    """Acórdão aderente à matéria e ao tema — o insumo sem o qual não se gera."""
    return EvidenceItem(
        evidence_id="JURISAI:STJ:REsp 2.185.015",
        source_type="judgment",
        authority_level="secondary",
        verification_status="content_verified",
        title="Cláusula de não concorrência em contrato empresarial",
        full_text=" ".join(
            [
                "A cláusula de não concorrência inserida no contrato exige limitação "
                "temporal e espacial para ser válida."
            ]
            * 20
        ),
        discipline=discipline,
        metadata={"fonte": "jurisprudencias_ai"},
    )


def _report(result: dict, discipline: str = "Direito Civil") -> RelatorioPesquisa:
    block = BlocoPesquisa(
        titulo="PESQUISA",
        registros=[
            RegistroFonte(
                fonte="corpus vetorial",
                status="ok",
                itens=1,
                consulta="cláusula não concorrência limitação temporal",
            )
        ],
    )
    return RelatorioPesquisa(
        consulta="cláusula não concorrência limitação temporal",
        discipline=discipline,
        itens=[chunk_para_evidencia(result, discipline), _judgment(discipline)],
        fontes_consultadas=["corpus vetorial"],
        bloco=block,
    )


@pytest.mark.unit
def test_preparacao_persiste_manifesto_pronto(tmp_path):
    result = _rag_result()
    rag_tool = Mock()
    rag_tool._last_results = [result]
    rag_tool._run.return_value = "DOCUMENTOS ENCONTRADOS"
    report = _report(result)

    def finish_coroutine(coroutine):
        coroutine.close()
        return report

    store = ContextStore(tmp_path)
    with (
        patch(
            "src.oral_question_generation.context_preparer.SupabaseVectorTool",
            return_value=rag_tool,
        ),
        patch(
            "src.oral_question_generation.context_preparer.executar_async",
            side_effect=finish_coroutine,
        ),
    ):
        context = GenerationContextPreparer(store).prepare(
            "Direito Civil",
            theme="cláusula não concorrência limitação temporal",
            research_query="cláusula não concorrência limitação temporal",
        )

    assert context.readiness.ready is True
    assert context.bundle is not None
    assert context.bundle.discipline == "Direito Civil"
    assert "Readiness: READY" in context.manifest
    assert "CONTEXTO JURÍDICO VALIDADO" in context.prompt_context
    persisted = store.get(context.context_id)
    assert persisted is not None
    assert persisted.context_hash == context.context_hash


@pytest.mark.unit
def test_materia_sem_corpus_indexado_gera_com_jurisprudencia(tmp_path):
    """
    Direito Agrário não tem um documento sequer no corpus vetorial.

    Enquanto o RAG bloqueava, nenhuma questão dessas matérias nascia — mesmo
    com acórdão recuperado das fontes oficiais, que é o insumo do qual a
    questão de fato deriva.
    """
    rag_tool = Mock()
    rag_tool._last_results = []
    rag_tool._run.return_value = "ERRO: nenhum documento encontrado"
    query = "funcao social da propriedade rural desapropriacao reforma agraria"
    report = RelatorioPesquisa(
        consulta=query,
        discipline="Direito Agrário",
        itens=[
            EvidenceItem(
                evidence_id="JURISAI:STJ:REsp 111111",
                source_type="judgment",
                authority_level="secondary",
                verification_status="content_verified",
                title="Desapropriação de imóvel rural para reforma agrária",
                full_text=" ".join(
                    [
                        "O INCRA promoveu a desapropriação do imóvel rural que "
                        "descumpria a função social da propriedade rural, no âmbito "
                        "da reforma agrária."
                    ]
                    * 20
                ),
                discipline="Direito Agrário",
                metadata={"fonte": "jurisprudencias_ai"},
            )
        ],
        bloco=BlocoPesquisa(titulo="PESQUISA"),
    )

    def finish_coroutine(coroutine):
        coroutine.close()
        return report

    with (
        patch(
            "src.oral_question_generation.context_preparer.SupabaseVectorTool",
            return_value=rag_tool,
        ),
        patch(
            "src.oral_question_generation.context_preparer.executar_async",
            side_effect=finish_coroutine,
        ),
    ):
        context = GenerationContextPreparer(ContextStore(tmp_path)).prepare(
            "Direito Agrário", research_query=query
        )

    assert context.readiness.checks["rag_filtered_by_discipline"] is False
    assert context.readiness.ready is True
    assert any(fonte["source_type"] == "judgment" for fonte in context.sources)


@pytest.mark.unit
def test_rag_fora_do_ar_nao_bloqueia_quando_ha_jurisprudencia(tmp_path):
    """
    Regressão (prod, 27/11/2026): o PostgREST do Supabase caiu, a busca vetorial
    passou a falhar com "name resolution failed" e toda geração foi bloqueada
    antes de qualquer crew — embora o acórdão já estivesse recuperado.

    A falha continua registrada no tool result, para auditoria; só deixa de
    barrar a geração.
    """
    from postgrest.exceptions import APIError

    rag_tool = Mock()
    rag_tool._last_results = []
    rag_tool._run.side_effect = APIError(
        {"message": "name resolution failed", "code": None, "hint": None, "details": None}
    )
    query = "cláusula não concorrência limitação temporal"
    report = RelatorioPesquisa(
        consulta=query,
        discipline="Direito Civil",
        itens=[_judgment("Direito Civil")],
        bloco=BlocoPesquisa(titulo="PESQUISA"),
    )

    def finish_coroutine(coroutine):
        coroutine.close()
        return report

    with (
        patch(
            "src.oral_question_generation.context_preparer.SupabaseVectorTool",
            return_value=rag_tool,
        ),
        patch(
            "src.oral_question_generation.context_preparer.executar_async",
            side_effect=finish_coroutine,
        ),
    ):
        context = GenerationContextPreparer(ContextStore(tmp_path)).prepare(
            "Direito Civil", research_query=query
        )

    assert context.readiness.ready is True
    rag = next(r for r in context.tool_results if r.tool == "supabase_rag")
    assert rag.status == "failed"
    assert "name resolution failed" in (rag.error or "")


@pytest.mark.unit
def test_sem_julgado_o_contexto_segue_com_as_demais_fontes(tmp_path):
    """Não há prioridade entre fontes: sem acórdão, corpus e normas sustentam a questão."""
    result = _rag_result()
    rag_tool = Mock()
    rag_tool._last_results = [result]
    rag_tool._run.return_value = "DOCUMENTOS ENCONTRADOS"
    report = RelatorioPesquisa(
        consulta="cláusula não concorrência limitação temporal",
        discipline="Direito Civil",
        itens=[chunk_para_evidencia(result, "Direito Civil")],
        bloco=BlocoPesquisa(titulo="PESQUISA"),
    )

    def finish_coroutine(coroutine):
        coroutine.close()
        return report

    with (
        patch(
            "src.oral_question_generation.context_preparer.SupabaseVectorTool",
            return_value=rag_tool,
        ),
        patch(
            "src.oral_question_generation.context_preparer.executar_async",
            side_effect=finish_coroutine,
        ),
    ):
        context = GenerationContextPreparer(ContextStore(tmp_path)).prepare(
            "Direito Civil",
            research_query="cláusula não concorrência limitação temporal",
        )

    assert context.readiness.checks["jurisprudence_found"] is False
    assert context.readiness.ready is True
    assert not any("julgado" in reason for reason in context.readiness.reasons)


@pytest.mark.unit
def test_resultado_rag_de_outra_materia_e_rejeitado(tmp_path):
    result = _rag_result("Direito Penal")
    rag_tool = Mock()
    rag_tool._last_results = [result]
    rag_tool._run.return_value = "DOCUMENTOS ENCONTRADOS"
    report = RelatorioPesquisa(
        consulta="contratos",
        discipline="Direito Civil",
        itens=[],
        bloco=BlocoPesquisa(titulo="PESQUISA"),
    )

    def finish_coroutine(coroutine):
        coroutine.close()
        return report

    with (
        patch(
            "src.oral_question_generation.context_preparer.SupabaseVectorTool",
            return_value=rag_tool,
        ),
        patch(
            "src.oral_question_generation.context_preparer.executar_async",
            side_effect=finish_coroutine,
        ),
    ):
        context = GenerationContextPreparer(ContextStore(tmp_path)).prepare(
            "Direito Civil", research_query="contratos"
        )

    assert context.readiness.ready is False
    rag_result = context.tool_results[0]
    assert rag_result.accepted_count == 0
    assert rag_result.rejected_count == 1
    assert "disciplina divergente" in rag_result.rejected_items[0].reason


@pytest.mark.unit
def test_resultado_rag_da_materia_mas_de_outro_tema_e_rejeitado(tmp_path):
    relevant = _rag_result()
    unrelated = _rag_result()
    unrelated["content"] = " ".join(
        ["A sucessão contratual transfere a convenção de arbitragem para a União."] * 20
    )
    unrelated["metadata"] = {
        **unrelated["metadata"],
        "chunk_id": "civil-arbitragem",
        "document_name": "Sucessão contratual e arbitragem",
        "referencia": "Lei de Arbitragem",
    }
    rag_tool = Mock()
    rag_tool._last_results = [relevant, unrelated]
    rag_tool._run.return_value = "DOCUMENTOS ENCONTRADOS"
    report = _report(relevant)

    def finish_coroutine(coroutine):
        coroutine.close()
        return report

    with (
        patch(
            "src.oral_question_generation.context_preparer.SupabaseVectorTool",
            return_value=rag_tool,
        ),
        patch(
            "src.oral_question_generation.context_preparer.executar_async",
            side_effect=finish_coroutine,
        ),
    ):
        context = GenerationContextPreparer(ContextStore(tmp_path)).prepare(
            "Direito Civil",
            research_query="cláusula não concorrência limitação temporal espacial",
        )

    rag_result = context.tool_results[0]
    assert rag_result.raw_count == 2
    assert rag_result.accepted_count == 1
    assert rag_result.rejected_items[0].item_id == "civil-arbitragem"
    assert "cobertura temática" in rag_result.rejected_items[0].reason


@pytest.mark.unit
def test_fonte_com_apenas_um_termo_do_tema_fica_fora_do_material(tmp_path):
    result = _rag_result()
    rag_tool = Mock()
    rag_tool._last_results = [result]
    rag_tool._run.return_value = "DOCUMENTOS ENCONTRADOS"
    report = _report(result)
    report.itens.append(
        EvidenceItem(
            evidence_id="JURISAI:STF:RE 000000",
            source_type="judgment",
            authority_level="secondary",
            verification_status="content_verified",
            title="Agravo em recurso extraordinário",
            full_text=(
                " ".join(
                    [
                        "Candidatos da ampla concorrência foram submetidos a uma cláusula de barreira."
                    ]
                    * 100
                )
                + " limitação temporal e espacial"
            ),
            discipline="Direito Civil",
        )
    )

    def finish_coroutine(coroutine):
        coroutine.close()
        return report

    with (
        patch(
            "src.oral_question_generation.context_preparer.SupabaseVectorTool",
            return_value=rag_tool,
        ),
        patch(
            "src.oral_question_generation.context_preparer.executar_async",
            side_effect=finish_coroutine,
        ),
    ):
        context = GenerationContextPreparer(ContextStore(tmp_path)).prepare(
            "Direito Civil",
            research_query="cláusula não concorrência limitação temporal espacial",
        )

    assert context.readiness.ready is True
    ids = [fonte["evidence_id"] for fonte in context.sources]
    assert "JURISAI:STF:RE 000000" not in ids
    assert "JURISAI:STF:RE 000000" not in context.prompt_context
    relevance_result = next(
        result
        for result in context.tool_results
        if result.tool == "jurisprudence_subject_coherence"
    )
    assert relevance_result.rejected_count == 1
    assert relevance_result.rejected_items[0].item_id == "JURISAI:STF:RE 000000"


@pytest.mark.unit
def test_citacao_rag_recupera_texto_oficial_antes_da_geracao(tmp_path):
    query = "modulação efeitos declaração inconstitucionalidade segurança jurídica interesse social"
    rag_result = {
        "content": " ".join(
            [
                "A Lei nº 9.868/1999, art. 27, permite modulação dos efeitos da declaração "
                "de inconstitucionalidade por segurança jurídica e interesse social."
            ]
            * 8
        ),
        "similarity": 0.92,
        "metadata": {
            "chunk_id": "constitucional-art-27",
            "document_name": "Modulação de efeitos",
            "referencia": "Lei nº 9.868/1999 - Art. 27",
            "disciplina": "Direito Constitucional",
            "area": "Direito Constitucional",
            "tipo": "lei",
        },
    }
    rag_tool = Mock()
    rag_tool._last_results = [rag_result]
    rag_tool._run.return_value = "DOCUMENTOS ENCONTRADOS"
    report = RelatorioPesquisa(
        consulta=query,
        discipline="Direito Constitucional",
        itens=[
            chunk_para_evidencia(rag_result, "Direito Constitucional"),
            EvidenceItem(
                evidence_id="JURISAI:STF:ADI 000000",
                source_type="judgment",
                authority_level="secondary",
                verification_status="content_verified",
                title="Modulação de efeitos em controle de constitucionalidade",
                full_text=" ".join(
                    [
                        "O Supremo modulou os efeitos da declaração de "
                        "inconstitucionalidade em ADI, invocando segurança jurídica "
                        "e excepcional interesse social."
                    ]
                    * 20
                ),
                discipline="Direito Constitucional",
                metadata={"fonte": "jurisprudencias_ai"},
            ),
        ],
        bloco=BlocoPesquisa(titulo="PESQUISA"),
    )
    legislation = {
        "norma": "Lei nº 9.868 de 10/11/1999",
        "referencia": "Lei nº 9.868/1999",
        "sigla": "LEI",
        "numero": "9868",
        "ano": "1999",
        "artigo": "27",
        "situacao": "VIGENTE",
        "revogado": False,
        "url_texto": "https://www.planalto.gov.br/ccivil_03/leis/l9868.htm",
        "texto": " ".join(
            [
                "A modulação dos efeitos da declaração de inconstitucionalidade protege "
                "a segurança jurídica e o excepcional interesse social."
            ]
            * 8
        ),
    }
    responses = iter([legislation, report])

    def finish_coroutine(coroutine):
        coroutine.close()
        return next(responses)

    with (
        patch(
            "src.oral_question_generation.context_preparer.SupabaseVectorTool",
            return_value=rag_tool,
        ),
        patch(
            "src.oral_question_generation.context_preparer.executar_async",
            side_effect=finish_coroutine,
        ),
    ):
        context = GenerationContextPreparer(ContextStore(tmp_path)).prepare(
            "Direito Constitucional",
            research_query=query,
        )

    assert context.readiness.ready is True
    ids = [fonte["evidence_id"] for fonte in context.sources]
    assert "PLANALTO:LEI:9868:1999:art-27" in ids
    assert "PLANALTO:LEI:9868:1999:art-27" in context.prompt_context
    legislation_result = next(
        result for result in context.tool_results if result.tool == "senado_planalto_legislation"
    )
    assert legislation_result.accepted_count == 1


@pytest.mark.unit
def test_norma_oficial_citada_pelo_rag_nao_e_descartada_por_lexico_do_tema():
    evidence = _legislation_evidence(
        {
            "norma": "Constituição da República Federativa do Brasil",
            "sigla": "CON",
            "ano": "1988",
            "artigo": "5",
            "url_texto": "https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm",
            "texto": "É inviolável a liberdade de consciência e de crença.",
        },
        "Direito Constitucional",
    )

    assert evidence is not None
    assert _is_relevant(
        evidence,
        "liberdade religiosa transfusão de sangue testemunhas de jeová",
    )
