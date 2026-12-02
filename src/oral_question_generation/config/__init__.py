"""
Módulo de configurações centralizadas para o sistema de geração de questões jurídicas.

Este módulo consolida todas as configurações do sistema em um único local,
facilitando manutenção e garantindo consistência.

Os LLMs são reexportados de forma preguiçosa: `from ..config import gemini_flash`
continua funcionando, mas o objeto só é construído no primeiro acesso, de modo
que importar este pacote não exige `OPENROUTER_API_KEY`.
"""

from .constants import (
    DEFAULT_LLM_TEMPERATURE,
    DEFAULT_MAX_TOKENS,
    MATERIAS,
    MATERIAS_OPCOES,
)
from .llm_config import get_llm, reset_llm_cache, usa_system_prompt

_LAZY_LLMS = frozenset(
    {
        "deepseek_chat",
        "gemini_pro",
        "gemini_flash",
        "gemini_flash_thinking",
        "gpt4_1_nano",
        "gpt4o_mini",
        "claude_sonnet",
        "gemini_3_pro",
        "gemini_3_8_flash",
        "claude_haiku",
        "gpt6_luna",
        "gpt5_4_mini",
        "deepseek_v4_flash",
        "DEFAULT_QUESTION_CREW_LLM",
        "DEFAULT_ANSWER_CREW_LLM",
        "DEFAULT_QUESITOS_LLM",
        "DEFAULT_CONSULTA_LLM",
    }
)


def __getattr__(name: str):
    """Resolve os LLMs sob demanda, delegando para `llm_config.get_llm`."""
    if name in _LAZY_LLMS:
        return get_llm(name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted([*globals(), *_LAZY_LLMS])


__all__ = [
    # LLMs (resolvidos preguiçosamente via __getattr__)
    "deepseek_chat",
    "gemini_pro",
    "gemini_flash",
    "gemini_flash_thinking",
    "gpt4_1_nano",
    "gpt4o_mini",
    "claude_sonnet",
    "gemini_3_pro",
    "gemini_3_8_flash",
    "claude_haiku",
    "gpt6_luna",
    "gpt5_4_mini",
    "deepseek_v4_flash",
    "get_llm",
    "reset_llm_cache",
    "usa_system_prompt",
    # Constantes
    "MATERIAS",
    "MATERIAS_OPCOES",
    "DEFAULT_LLM_TEMPERATURE",
    "DEFAULT_MAX_TOKENS",
]
