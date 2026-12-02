"""
Configurações de LLMs para o sistema de geração de questões jurídicas.

Este módulo centraliza todas as configurações de modelos de linguagem,
facilitando a troca de modelos e ajuste de parâmetros.

Os objetos `LLM` são construídos **sob demanda** (PEP 562 `__getattr__`) e
memoizados. Importar este módulo não exige `OPENROUTER_API_KEY`; a chave só é
cobrada quando um modelo é efetivamente acessado. Antes, a ausência da chave
levantava `ValueError` no import e tornava o pacote inteiro não-importável —
inclusive para testes que não usam LLM algum.

Os nomes continuam acessíveis da forma habitual::

    from ..config import gemini_flash          # continua funcionando
    from .llm_config import gemini_flash       # idem
"""

import os

from crewai import LLM
from dotenv import load_dotenv

from .secrets import carregar_secrets

# Carregar variáveis de ambiente. O `.env` vem primeiro porque é o mecanismo de
# desenvolvimento local; os secrets montados em disco preenchem o que faltar,
# que é o caminho de produção (Swarm/Portainer). Nenhum dos dois sobrescreve
# uma variável já definida no ambiente.
load_dotenv()
carregar_secrets()

# ===================================================================================================== #
#                                    CONFIGURAÇÃO DE LLMs                                               #
# ===================================================================================================== #

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# ===================================================================================================== #
#                                    MODELOS DISPONÍVEIS                                                #
# ===================================================================================================== #

# nome exportado -> (identificador do modelo no OpenRouter, kwargs extras)
_MODEL_SPECS: dict[str, tuple[str, dict]] = {
    "deepseek_chat": ("openrouter/deepseek/deepseek-chat-v3-0324:free", {}),
    "gemini_pro": ("openrouter/google/gemini-2.5-pro-exp-03-25:free", {}),
    # Retirado do OpenRouter em nov/2026 ("no provider serves this model
    # anymore"). Fica registrado só para leitura de traces antigos.
    "gemini_flash": ("openrouter/google/gemini-2.5-flash", {"temperature": 0.5}),
    "gemini_flash_thinking": ("openrouter/google/gemini-2.5-flash:thinking", {}),
    "gpt4_1_nano": ("openrouter/openai/gpt-4.1-nano", {}),
    "gpt4o_mini": ("openrouter/openai/gpt-4o-mini", {}),
    # Os dois abaixo ficam registrados para a medição comparativa de qualidade,
    # mas **não devem servir de agente CrewAI** enquanto o laço ReAct for o de
    # hoje. O porquê está no bloco de aliases logo abaixo.
    "gemini_3_pro": ("openrouter/google/gemini-3.1-pro-preview", {"temperature": 0.5}),
    "claude_sonnet": ("openrouter/anthropic/claude-sonnet-5", {"temperature": 0.5}),
    # Geração atual (01/12/2026). Ver aliases abaixo.
    "gemini_3_8_flash": ("openrouter/google/gemini-3.8-flash", {"temperature": 0.5}),
    "claude_haiku": ("openrouter/anthropic/claude-haiku-5.5", {}),
    "gpt6_luna": ("openrouter/openai/gpt-6-luna", {}),
    "gpt5_4_mini": ("openrouter/openai/gpt-5.4-mini", {}),
    "deepseek_v4_flash": ("openrouter/deepseek/deepseek-v4.1-flash", {}),
}

# Aliases resolvidos para o mesmo objeto do modelo subjacente.
#
# A repartição pretendida é a do §7 da projeção de custos: modelo forte onde há
# raciocínio jurídico encadeado — elaborar a questão a partir da evidência,
# redigir o padrão de resposta, escrever os critérios de avaliação — e modelo
# rápido no que é mecânico.
#
# **A troca está bloqueada.** Não pelo custo (seriam ~US$ 30 no volume de testes
# planejado) e não pela qualidade: o laço ReAct do CrewAI não sobrevive aos
# modelos mais novos. Medido em execução real, com a pesquisa em fonte oficial
# ligada e as ferramentas em uso:
#
#   claude-sonnet-5           0/1  400 na 2ª volta do laço — a Anthropic recusa
#                                  o resultado da ferramenta devolvido como
#                                  mensagem `assistant` ("assistant message
#                                  prefill"), que é como o CrewAI o envia.
#   gemini-3.1-pro-preview    1/3  respostas vazias intermitentes (200 OK com
#                                  conteúdo em branco) no meio do laço.
#   gemini-2.5-flash          ok   produção até nov/2026, quando saiu do
#                                  OpenRouter.
#
# Como a Question Crew é etapa essencial e não admite fallback, uma resposta
# vazia derruba a geração inteira. 33% de aproveitamento não vai para produção.
#
# O caminho para destravar não é trocar de modelo de novo: é sair do laço ReAct
# do CrewAI, que monta a lista de mensagens de um jeito que os modelos mais
# novos recusam. O registro completo da medição está em
# `docs/DECISAO_MODELO_GERACAO.md`.
#
# Repartição em vigor desde 01/12/2026, forçada pela retirada do 2.5-flash e
# pela saída do laço ReAct do CrewAI (B e C agora usam tool calling nativo, em
# `crews/agente_tool_calling.py`, que aceita qualquer família):
#
#   B e C (elaboração e padrão de resposta)  gpt-5.4-mini — US$ 0,75 / 4,50,
#       entre o gpt-6-luna e o gpt-6.1-terra.
#   D (quesitos, litellm direto)             claude-haiku-5.5 — outra família
#       que a do gerador, para não premiar o próprio estilo.
#   A (consulta, ~20 tokens)                 gpt-6-luna.
#
# A tabela de bloqueio acima registra o laço ReAct; ela não vale mais para B e
# C desde que eles saíram do CrewAI.
#
# O juiz semântico não entra nesta tabela de propósito. `llm_judge` exige
# família diferente da do gerador — um modelo tende a premiar o próprio estilo,
# e usar a mesma família mediria fluência, não qualidade.
_ALIASES: dict[str, str] = {
    "DEFAULT_QUESTION_CREW_LLM": "gpt5_4_mini",
    "DEFAULT_ANSWER_CREW_LLM": "gpt5_4_mini",
    "DEFAULT_QUESITOS_LLM": "claude_haiku",
    # Mecânico: formulação da consulta de jurisprudência (saída de ~20 tokens).
    "DEFAULT_CONSULTA_LLM": "gpt6_luna",
}

_cache: dict[str, LLM] = {}


def get_openrouter_api_key() -> str:
    """
    Retorna a chave da OpenRouter, lida do ambiente a cada chamada.

    Raises:
        ValueError: se a chave não estiver configurada.
    """
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise ValueError(
            "OPENROUTER_API_KEY não encontrada. "
            "Configure a variável de ambiente OPENROUTER_API_KEY no arquivo .env"
        )
    return api_key


def get_llm(nome: str) -> LLM:
    """
    Devolve (construindo na primeira chamada) o `LLM` registrado sob `nome`.

    Raises:
        KeyError: se o nome não corresponder a um modelo conhecido.
        ValueError: se `OPENROUTER_API_KEY` não estiver configurada.
    """
    nome = _ALIASES.get(nome, nome)

    if nome not in _MODEL_SPECS:
        raise KeyError(f"Modelo desconhecido: {nome!r}. Disponíveis: {', '.join(_MODEL_SPECS)}")

    if nome not in _cache:
        model, extras = _MODEL_SPECS[nome]
        _cache[nome] = LLM(
            model=model,
            base_url=OPENROUTER_BASE_URL,
            api_key=get_openrouter_api_key(),
            **extras,
        )

    return _cache[nome]


def reset_llm_cache() -> None:
    """Limpa os LLMs memoizados. Útil em testes que trocam a chave da API."""
    _cache.clear()


def usa_system_prompt(llm: LLM) -> bool:
    """
    O agente pode mandar a instrução numa mensagem `system` separada?

    Não, quando o modelo é da Anthropic pela rota do OpenRouter — e o motivo é
    um conserto do CrewAI que, neste caminho, vira o defeito.

    A API nativa da Anthropic recebe a instrução num parâmetro `system` próprio,
    fora da lista de mensagens, e exige que a lista comece em `user`. Para
    respeitar isso, `LLM._format_messages_for_provider` insere um `{"role":
    "user", "content": "."}` antes de tudo quando a primeira mensagem é
    `system`. Só que o OpenRouter expõe a Anthropic por uma interface compatível
    com a da OpenAI, que aceita `system` na primeira posição e faz a conversão
    sozinha. O resultado do conserto é `[user, system, ...]`, e aí a Anthropic
    devolve 400:

        messages.1: role 'system' must precede an 'assistant' message
        or end the array

    Sem a mensagem `system`, o CrewAI monta um único `user` com a instrução e o
    conserto não dispara. É o comportamento padrão de `Prompts`, então não há
    perda de recurso — só muda onde a mesma instrução viaja.

    A detecção acompanha a do CrewAI (`ANTHROPIC_PREFIXES`): qualquer modelo com
    "anthropic/", "claude-" ou "claude/" no identificador.
    """
    modelo = (getattr(llm, "model", "") or "").lower()
    return not any(marca in modelo for marca in ("anthropic/", "claude-", "claude/"))


def __getattr__(name: str) -> LLM:
    """Constrói os modelos sob demanda (PEP 562)."""
    if name in _MODEL_SPECS or name in _ALIASES:
        return get_llm(name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted([*globals(), *_MODEL_SPECS, *_ALIASES])


# ===================================================================================================== #
#                                    CONFIGURAÇÕES PADRÃO                                               #
# ===================================================================================================== #

# `DEFAULT_LLM_TEMPERATURE` e `DEFAULT_MAX_TOKENS` vivem em `config/constants.py`,
# que é a fonte reexportada por `config/__init__.py`. Este módulo mantinha cópias
# divergentes (max_tokens 4000 aqui contra 10000 lá) que nunca eram lidas.
