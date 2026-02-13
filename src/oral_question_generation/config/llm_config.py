"""
Configurações de LLMs para o sistema de geração de questões jurídicas.

Este módulo centraliza todas as configurações de modelos de linguagem,
facilitando a troca de modelos e ajuste de parâmetros.
"""

import os
from crewai import LLM
from dotenv import load_dotenv

# Carregar variáveis de ambiente
load_dotenv()

# ===================================================================================================== #
#                                    CONFIGURAÇÃO DE LLMs                                               #
# ===================================================================================================== #

# Chave da API OpenRouter
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

if not OPENROUTER_API_KEY:
    raise ValueError(
        "OPENROUTER_API_KEY não encontrada. "
        "Configure a variável de ambiente OPENROUTER_API_KEY no arquivo .env"
    )

# ===================================================================================================== #
#                                    MODELOS DISPONÍVEIS                                                #
# ===================================================================================================== #

deepseek_chat = LLM(
    model="openrouter/deepseek/deepseek-chat-v3-0324:free",
    base_url=OPENROUTER_BASE_URL,
    api_key=OPENROUTER_API_KEY
)

gemini_pro = LLM(
    model="openrouter/google/gemini-2.5-pro-exp-03-25:free",
    base_url=OPENROUTER_BASE_URL,
    api_key=OPENROUTER_API_KEY
)

gemini_flash = LLM(
    model="openrouter/google/gemini-2.5-flash",
    base_url=OPENROUTER_BASE_URL,
    api_key=OPENROUTER_API_KEY,
    temperature=0.5
)

gemini_flash_thinking = LLM(
    model="openrouter/google/gemini-2.5-flash:thinking",
    base_url=OPENROUTER_BASE_URL,
    api_key=OPENROUTER_API_KEY
)

gpt4_1_nano = LLM(
    model="openrouter/openai/gpt-4.1-nano",
    base_url=OPENROUTER_BASE_URL,
    api_key=OPENROUTER_API_KEY
)

gpt4o_mini = LLM(
    model="openrouter/openai/gpt-4o-mini",
    base_url=OPENROUTER_BASE_URL,
    api_key=OPENROUTER_API_KEY
)

# ===================================================================================================== #
#                                    CONFIGURAÇÕES PADRÃO                                               #
# ===================================================================================================== #

# LLM padrão para Question Crew
DEFAULT_QUESTION_CREW_LLM = gemini_flash

# LLM padrão para Answer Crew
DEFAULT_ANSWER_CREW_LLM = gemini_flash

# LLM padrão para geração de quesitos
DEFAULT_QUESITOS_LLM = gemini_flash

# Temperatura padrão para geração (0.0 - 1.0)
# Valores baixos = mais determinístico
# Valores altos = mais criativo
DEFAULT_LLM_TEMPERATURE = 0.3

# Máximo de tokens para geração
DEFAULT_MAX_TOKENS = 4000

