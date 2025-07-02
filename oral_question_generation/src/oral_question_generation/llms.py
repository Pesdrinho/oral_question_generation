# Imports padrão
import os

# Imports de terceiros
from crewai import LLM
from dotenv import load_dotenv

# Carregar variáveis de ambiente
load_dotenv()

# ===================================================================================================== #
#                                    LLMs a serem usados pelos agentes                                  #
# ===================================================================================================== #

deepseek_chat = LLM(
    model="openrouter/deepseek/deepseek-chat-v3-0324:free",
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY")
)

gemini_pro = LLM(
    model="openrouter/google/gemini-2.5-pro-exp-03-25:free",
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY")
)

gemini_flash = LLM(
    model="openrouter/google/gemini-2.5-flash-preview-05-20",
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY")
)

gemini_flash_thinking = LLM(
    model="openrouter/google/gemini-2.5-flash-preview-05-20:thinking",
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY")
)

gpt4_1_nano = LLM(
    model="openrouter/openai/gpt-4.1-nano",
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY")
)

gpt4o_mini = LLM(
    model="openrouter/openai/gpt-4o-mini",
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY")
)
