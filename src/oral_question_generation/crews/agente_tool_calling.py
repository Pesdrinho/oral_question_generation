"""
Executor de agente com tool calling nativo, no lugar do laço ReAct do CrewAI.

O CrewAI devolvia o resultado de cada ferramenta como mensagem `assistant` e
pedia ao modelo que continuasse a própria fala ("assistant prefill"). Anthropic
e toda a linha Gemini 3.x recusam esse formato com 400, o que prendia o fluxo a
um modelo que saiu do ar. Aqui a conversa usa o protocolo de funções da API:
`assistant` com `tool_calls`, depois uma mensagem `tool` por chamada, e o modelo
é sempre chamado com a conversa terminando em `tool` ou `user`.

O laço é curto de propósito: o modelo pesquisa (dentro dos limites que cada
ferramenta já impõe) e, quando para de pedir ferramentas, devolve o JSON final.
Sem memória, sem delegação, sem parser de "Thought/Action".
"""

from __future__ import annotations

import json
import re
from typing import Any, TypeVar

import litellm
from pydantic import BaseModel

from ..config import get_llm
from ..utils.crew_utils import extrair_resultado_crew

T = TypeVar("T", bound=BaseModel)

# Teto de voltas do laço. As ferramentas somam no máximo ~13 chamadas por
# agente (RAG 3, web 3, legislação 6, jurisprudência 2) e o modelo costuma
# agrupar várias numa volta; 12 voltas cobrem isso com folga e cortam um modelo
# que entre em repetição.
MAX_VOLTAS = 12
MAX_TOKENS_SAIDA = 10_000
TIMEOUT_SEGUNDOS = 180


def interpolar(texto: str, variaveis: dict[str, Any]) -> str:
    """
    Troca `{nome}` pelo valor, só para nomes conhecidos.

    É o que o CrewAI fazia com os YAML. `str.format` não serve: os prompts têm
    exemplos de JSON com chaves literais.
    """
    return re.sub(
        r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}",
        lambda m: str(variaveis[m.group(1)]) if m.group(1) in variaveis else m.group(0),
        texto,
    )


def montar_instrucao_sistema(config_agente: dict[str, str], variaveis: dict[str, Any]) -> str:
    """Papel, objetivo e histórico do agente do YAML, no formato que o CrewAI usava."""
    return interpolar(
        f"You are {config_agente['role']}. {config_agente['backstory']}\n"
        f"Your personal goal is: {config_agente['goal']}",
        variaveis,
    )


def montar_tarefa(config_tarefa: dict[str, str], variaveis: dict[str, Any]) -> str:
    """Descrição e saída esperada da task do YAML, já interpoladas."""
    return interpolar(
        f"{config_tarefa['description']}\n\nSaída esperada:\n{config_tarefa['expected_output']}",
        variaveis,
    )


def _nome_funcao(tool: Any) -> str:
    """Nome aceito pela API de funções: só [a-zA-Z0-9_-]."""
    return "".join(c if c.isalnum() or c in "_-" else "_" for c in tool.name)


def _schema_funcao(tool: Any) -> dict[str, Any]:
    """Converte uma `BaseTool` (nome, descrição, args_schema) em função da API."""
    parametros: dict[str, Any] = {"type": "object", "properties": {}}
    schema = getattr(tool, "args_schema", None)
    if schema is not None:
        bruto = schema.model_json_schema()
        parametros = {
            "type": "object",
            "properties": bruto.get("properties", {}),
            "required": bruto.get("required", []),
        }
    return {
        "type": "function",
        "function": {
            "name": _nome_funcao(tool),
            "description": (getattr(tool, "description", "") or tool.name)[:1024],
            "parameters": parametros,
        },
    }


def _executar_ferramenta(tool: Any, argumentos_json: str) -> str:
    """Roda a ferramenta; erro vira texto para o modelo, não exceção do fluxo."""
    try:
        argumentos = json.loads(argumentos_json or "{}")
        if not isinstance(argumentos, dict):
            argumentos = {}
    except json.JSONDecodeError:
        return "Erro: argumentos da ferramenta não são JSON válido. Corrija e tente de novo."
    try:
        return str(tool.run(**argumentos))
    except Exception as e:  # noqa: BLE001 - a ferramenta não pode derrubar o agente
        return f"Erro ao executar a ferramenta {tool.name}: {e}"


def _extrair_saida(conteudo: str, saida: type[T]) -> T:
    """Valida o JSON final; vazio ou fora do formato é erro repetível."""
    if not conteudo:
        # Mesmo texto que `flow.retry` reconhece como transitório.
        raise RuntimeError("Invalid response from LLM call - None or empty.")
    resultado = extrair_resultado_crew(conteudo, saida)
    if resultado is None:
        raise RuntimeError(f"output não estruturado para {saida.__name__}")
    return resultado


def executar_agente(
    *,
    llm_alias: str,
    instrucao_sistema: str,
    tarefa: str,
    saida: type[T],
    ferramentas: list[Any] | None = None,
) -> T:
    """
    Conduz um agente até ele devolver um JSON válido para `saida`.

    Args:
        llm_alias: alias de `config.llm_config` (ex.: DEFAULT_QUESTION_CREW_LLM).
        instrucao_sistema: papel, objetivo e regras do agente.
        tarefa: descrição da tarefa, já com as variáveis interpoladas.
        saida: modelo Pydantic esperado no final.
        ferramentas: `BaseTool`s disponíveis; vazio desliga o tool calling.

    Raises:
        RuntimeError: resposta vazia, fora do formato ou laço sem fim. São
            tratadas como repetíveis por `flow.retry.executar_com_retry`.
    """
    llm = get_llm(llm_alias)
    ferramentas = ferramentas or []
    por_nome = {_nome_funcao(t): t for t in ferramentas}
    funcoes = [_schema_funcao(t) for t in ferramentas]

    instrucao_saida = (
        "\n\nQuando terminar, responda APENAS com um objeto JSON válido que siga "
        "este schema, sem texto antes ou depois:\n"
        f"{json.dumps(saida.model_json_schema(), ensure_ascii=False)}"
    )
    mensagens: list[dict[str, Any]] = [
        {"role": "system", "content": instrucao_sistema},
        {"role": "user", "content": tarefa + instrucao_saida},
    ]

    parametros: dict[str, Any] = {
        "model": llm.model,
        "api_base": llm.base_url,
        "api_key": llm.api_key,
        "max_tokens": MAX_TOKENS_SAIDA,
        "timeout": TIMEOUT_SEGUNDOS,
    }
    if getattr(llm, "temperature", None) is not None:
        parametros["temperature"] = llm.temperature

    for _ in range(MAX_VOLTAS):
        extra = {"tools": funcoes} if funcoes else {}
        resposta = litellm.completion(messages=mensagens, **parametros, **extra)
        mensagem = resposta.choices[0].message
        chamadas = getattr(mensagem, "tool_calls", None) or []

        if not chamadas:
            return _extrair_saida((mensagem.content or "").strip(), saida)

        mensagens.append(
            {
                "role": "assistant",
                "content": mensagem.content or "",
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": c.function.name, "arguments": c.function.arguments},
                    }
                    for c in chamadas
                ],
            }
        )
        for chamada in chamadas:
            tool = por_nome.get(chamada.function.name)
            retorno = (
                _executar_ferramenta(tool, chamada.function.arguments)
                if tool
                else f"Ferramenta desconhecida: {chamada.function.name}"
            )
            mensagens.append({"role": "tool", "tool_call_id": chamada.id, "content": retorno})

    # Teto de voltas: pede a resposta final sem oferecer ferramentas. As
    # definições continuam no request porque o histórico tem `tool_calls`.
    mensagens.append(
        {
            "role": "user",
            "content": "Limite de pesquisas atingido. Responda agora com o JSON final.",
        }
    )
    extra = {"tools": funcoes, "tool_choice": "none"} if funcoes else {}
    resposta = litellm.completion(messages=mensagens, **parametros, **extra)
    return _extrair_saida((resposta.choices[0].message.content or "").strip(), saida)
