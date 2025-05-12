from crewai import LLM
import os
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
    model="openrouter/google/gemini-2.0-flash-exp:free",
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY")
) 