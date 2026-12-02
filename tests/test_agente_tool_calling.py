"""Testes do executor de agente com tool calling nativo."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pydantic import BaseModel

from src.oral_question_generation.crews import agente_tool_calling as atc

pytestmark = pytest.mark.unit


class Saida(BaseModel):
    texto: str


class FerramentaFake:
    name = "Supabase Legal RAG Tool"
    description = "Busca na base."

    class args_schema(BaseModel):  # noqa: N801 - imita o atributo da BaseTool
        query: str

    def __init__(self):
        self.chamadas: list[dict] = []

    def run(self, **kwargs):
        self.chamadas.append(kwargs)
        return "acórdão X"


def _resposta(content=None, tool_calls=None):
    mensagem = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=mensagem)])


def _chamada(id_, nome, args):
    return SimpleNamespace(id=id_, function=SimpleNamespace(name=nome, arguments=args))


@pytest.fixture
def llm_fake():
    llm = SimpleNamespace(model="openrouter/x", base_url="u", api_key="k", temperature=None)
    with patch.object(atc, "get_llm", return_value=llm):
        yield llm


def test_interpolar_preserva_chaves_literais_de_json():
    texto = 'Disciplina {disciplina}. Exemplo: {"id": "{id_materia}"} e {desconhecido}'
    saida = atc.interpolar(texto, {"disciplina": "Civil", "id_materia": "abc"})
    assert saida == 'Disciplina Civil. Exemplo: {"id": "abc"} e {desconhecido}'


def test_laco_executa_ferramenta_e_termina_em_tool(llm_fake):
    ferramenta = FerramentaFake()
    respostas = [
        _resposta(tool_calls=[_chamada("c1", "Supabase_Legal_RAG_Tool", '{"query": "dano"}')]),
        _resposta(content='{"texto": "ok"}'),
    ]
    with patch.object(atc.litellm, "completion", side_effect=respostas) as completion:
        resultado = atc.executar_agente(
            llm_alias="X", instrucao_sistema="s", tarefa="t", saida=Saida, ferramentas=[ferramenta]
        )

    assert resultado == Saida(texto="ok")
    assert ferramenta.chamadas == [{"query": "dano"}]
    # Segunda chamada: a conversa termina em `tool`, nunca em `assistant`.
    segunda = completion.call_args_list[1].kwargs["messages"]
    assert segunda[-1]["role"] == "tool"
    assert segunda[-2]["role"] == "assistant" and segunda[-2]["tool_calls"]
    assert completion.call_args_list[0].kwargs["tools"][0]["function"]["name"] == (
        "Supabase_Legal_RAG_Tool"
    )


def test_sem_ferramentas_nao_envia_tools(llm_fake):
    with patch.object(
        atc.litellm, "completion", return_value=_resposta(content='```json\n{"texto": "a"}\n```')
    ) as completion:
        resultado = atc.executar_agente(
            llm_alias="X", instrucao_sistema="s", tarefa="t", saida=Saida
        )

    assert resultado.texto == "a"
    assert "tools" not in completion.call_args.kwargs


def test_resposta_vazia_e_erro_repetivel(llm_fake):
    from src.oral_question_generation.flow.retry import e_transitorio

    with (
        patch.object(atc.litellm, "completion", return_value=_resposta(content="")),
        pytest.raises(RuntimeError) as erro,
    ):
        atc.executar_agente(llm_alias="X", instrucao_sistema="s", tarefa="t", saida=Saida)
    assert e_transitorio(erro.value)


def test_erro_da_ferramenta_vira_texto_para_o_modelo():
    class Quebrada(FerramentaFake):
        def run(self, **kwargs):
            raise ValueError("fora do ar")

    retorno = atc._executar_ferramenta(Quebrada(), '{"query": "x"}')
    assert "fora do ar" in retorno
