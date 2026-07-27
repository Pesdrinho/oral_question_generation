import pytest

from src.oral_question_generation.tools.resilient_tools import (
    clear_tool_context,
    get_tool_context,
    set_tool_context,
)


def test_tool_context_preserva_documento_ancora():
    clear_tool_context()

    set_tool_context(
        {
            "disciplina_atual": "Direito Constitucional",
            "query_sugerida_rag": "linguagem neutra ADPF",
            "documento_ancora_id": "ADPF 123",
            "documento_ancora_titulo": "ADPF 123 - Linguagem neutra",
            "documento_ancora_secao": "Direito Constitucional > STF",
            "documento_ancora_fonte": "constitucional/adpf_123.md",
            "documento_ancora_referencia": "ADPF 123/DF",
            "permitir_complemento_nao_jurisprudencial": True,
        }
    )

    ctx = get_tool_context()

    assert ctx["disciplina_atual"] == "Direito Constitucional"
    assert ctx["documento_ancora_id"] == "ADPF 123"
    assert ctx["documento_ancora_titulo"] == "ADPF 123 - Linguagem neutra"
    assert ctx["documento_ancora_secao"] == "Direito Constitucional > STF"
    assert ctx["documento_ancora_fonte"] == "constitucional/adpf_123.md"
    assert ctx["documento_ancora_referencia"] == "ADPF 123/DF"
    assert ctx["permitir_complemento_nao_jurisprudencial"] is True


def test_context_aware_rag_injeta_documento_ancora_no_inner_tool(monkeypatch):
    pytest.importorskip("crewai")

    from src.oral_question_generation.tools.resilient_tools import (
        ContextAwareSupabaseVectorTool,
    )

    class FakeInnerTool:
        def __init__(self):
            self.kwargs = None
            self._last_results = []
            self._last_query = ""

        def _run(self, query: str = "", **kwargs):
            self._last_query = query
            self.kwargs = kwargs
            return "DOCUMENTOS ENCONTRADOS"

    clear_tool_context()
    set_tool_context(
        {
            "disciplina_atual": "Direito Constitucional",
            "documento_ancora_id": "ADPF 123",
            "documento_ancora_titulo": "ADPF 123 - Linguagem neutra",
            "documento_ancora_secao": "Direito Constitucional > STF",
            "documento_ancora_fonte": "constitucional/adpf_123.md",
            "permitir_complemento_nao_jurisprudencial": True,
        }
    )

    fake_inner = FakeInnerTool()
    tool = ContextAwareSupabaseVectorTool(max_calls=1)
    monkeypatch.setattr(tool, "_initialization_error", None)
    monkeypatch.setattr(tool, "_inner_tool", fake_inner)

    tool._run(query="fundamento da decisão")

    assert fake_inner.kwargs["area"] == "Direito Constitucional"
    assert fake_inner.kwargs["disciplina"] == "Direito Constitucional"
    assert fake_inner.kwargs["documento_ancora_id"] == "ADPF 123"
    assert fake_inner.kwargs["documento_ancora_titulo"] == "ADPF 123 - Linguagem neutra"
    assert fake_inner.kwargs["documento_ancora_secao"] == "Direito Constitucional > STF"
    assert fake_inner.kwargs["documento_ancora_fonte"] == "constitucional/adpf_123.md"
    assert fake_inner.kwargs["permitir_complemento_nao_jurisprudencial"] is True
