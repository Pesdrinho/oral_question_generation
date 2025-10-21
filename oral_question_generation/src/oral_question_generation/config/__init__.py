"""
Módulo de configurações centralizadas para o sistema de geração de questões jurídicas.

Este módulo consolida todas as configurações do sistema em um único local,
facilitando manutenção e garantindo consistência.
"""

from .llm_config import (
    deepseek_chat,
    gemini_pro,
    gemini_flash,
    gemini_flash_thinking,
    gpt4_1_nano,
    gpt4o_mini
)

from .constants import (
    MATERIAS,
    MATERIAS_OPCOES,
    DEFAULT_LLM_TEMPERATURE,
    DEFAULT_MAX_TOKENS
)

__all__ = [
    # LLMs
    'deepseek_chat',
    'gemini_pro',
    'gemini_flash',
    'gemini_flash_thinking',
    'gpt4_1_nano',
    'gpt4o_mini',
    
    # Constantes
    'MATERIAS',
    'MATERIAS_OPCOES',
    'DEFAULT_LLM_TEMPERATURE',
    'DEFAULT_MAX_TOKENS'
]

