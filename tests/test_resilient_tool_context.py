import pytest

from src.oral_question_generation.tools.resilient_tools import (
    clear_tool_context,
    get_tool_context,
    set_tool_context,
)


def test_tool_context_guarda_disciplina_e_ignora_campos_de_ancora():
    clear_tool_context()

    set_tool_context(
        {
            "disciplina_atual": "Direito Constitucional",
            "query_sugerida_rag": "linguagem neutra ADPF",
            # Campo legado: não há mais documento-âncora restringindo a busca.
            "documento_ancora_id": "ADPF 123",
        }
    )

    ctx = get_tool_context()

    assert ctx["disciplina_atual"] == "Direito Constitucional"
    assert ctx["query_sugerida_rag"] == "linguagem neutra ADPF"
    assert not any(chave.startswith("documento_ancora") for chave in ctx)


def test_context_aware_rag_filtra_so_pela_disciplina(monkeypatch):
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
    set_tool_context({"disciplina_atual": "Direito Constitucional"})

    fake_inner = FakeInnerTool()
    tool = ContextAwareSupabaseVectorTool(max_calls=1)
    monkeypatch.setattr(tool, "_initialization_error", None)
    monkeypatch.setattr(tool, "_inner_tool", fake_inner)

    tool._run(query="fundamento da decisão")

    assert fake_inner.kwargs["area"] == "Direito Constitucional"
    assert fake_inner.kwargs["disciplina"] == "Direito Constitucional"
    assert not any(chave.startswith("documento_ancora") for chave in fake_inner.kwargs)
