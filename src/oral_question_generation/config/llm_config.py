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
    "gemini_flash": ("openrouter/google/gemini-2.5-flash", {"temperature": 0.5}),
    "gemini_flash_thinking": ("openrouter/google/gemini-2.5-flash:thinking", {}),
    "gpt4_1_nano": ("openrouter/openai/gpt-4.1-nano", {}),
    "gpt4o_mini": ("openrouter/openai/gpt-4o-mini", {}),
}

# Aliases resolvidos para o mesmo objeto do modelo subjacente.
_ALIASES: dict[str, str] = {
    "DEFAULT_QUESTION_CREW_LLM": "gemini_flash",
    "DEFAULT_ANSWER_CREW_LLM": "gemini_flash",
    "DEFAULT_QUESITOS_LLM": "gemini_flash",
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
