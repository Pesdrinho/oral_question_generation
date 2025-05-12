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

gpt4o_mini = LLM(
    model="openai/gpt-4o-mini", # call model by provider/model_name
    temperature=0.4,
    max_tokens=150,
    top_p=0.9,
    frequency_penalty=0.1,
    presence_penalty=0.1,
    stop=["END"],
    seed=42
)