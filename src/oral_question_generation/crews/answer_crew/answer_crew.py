# Imports padrão
import os
from typing import Any

# Imports de terceiros
import yaml
from crewai import Agent, Crew, Process, Task

# Imports locais
from ...config import get_llm, usa_system_prompt
from ...models.crew_outputs import AnswerCrewOutput
from ...tools import RESILIENT_TOOLS_AVAILABLE, get_resilient_tools
from ...tools.legal_sources_tools import criar_ferramentas_juridicas


class AnswerCrew:
    """
    Crew responsável pela geração de padrões de resposta para questões jurídicas.

    - Simplificada para 1 agente e 1 task
    - Usa output_pydantic para garantir JSON estruturado
    - Integra ferramentas RESILIENTES de RAG (Supabase) e Web Search
    - Usa memória compartilhada para manter contexto entre execuções

    IMPORTANTE: As ferramentas resilientes permitem que o fluxo continue
    mesmo quando há erros, registrando os problemas nas flags de execução.
    """

    def __init__(self, *, enable_tools: bool = True):
        config_dir = os.path.join(os.path.dirname(__file__), "config")

        # Garante que a chave CHROMA_OPENAI_API_KEY esteja configurada para a memória
        if not os.environ.get("CHROMA_OPENAI_API_KEY") and os.environ.get("OPENROUTER_API_KEY"):
            os.environ["CHROMA_OPENAI_API_KEY"] = os.environ.get("OPENROUTER_API_KEY")

        with open(f"{config_dir}/agents.yaml", encoding="utf-8") as f:
            self.agents_config = yaml.safe_load(f)
        with open(f"{config_dir}/tasks.yaml", encoding="utf-8") as f:
            self.tasks_config = yaml.safe_load(f)

        # Inicializar ferramentas resilientes com limites
        self.memory_enabled = enable_tools
        self.tools = self._initialize_tools() if enable_tools else []

    def _initialize_tools(self) -> list[Any]:
        """
        Inicializa as ferramentas resilientes disponíveis para o agente.

        As ferramentas resilientes capturam erros e permitem que o fluxo
        continue, registrando problemas nas flags de execução.

        LIMITE de chamadas para otimização:
        - Máximo 3 chamadas RAG
        - Máximo 3 chamadas Web

        O padrão de resposta é onde a citação legal se concentra, então é aqui
        que `BuscarLegislacao` mais importa: cada dispositivo invocado como
        fundamento pode ter a redação conferida e a vigência checada antes de
        entrar no texto.
        """
        if RESILIENT_TOOLS_AVAILABLE:
            # Configurar limites de chamadas para otimização
            tools = get_resilient_tools(max_rag_calls=3, max_web_calls=3)
            try:
                tools = list(tools) + criar_ferramentas_juridicas()
            except Exception as e:
                print(f"Aviso: ferramentas jurídicas não disponíveis: {e}")
            if tools:
                return tools

        # Fallback: tentar ferramentas não-resilientes
        print("AVISO: Ferramentas resilientes não disponíveis, usando fallback")
        from ...tools import SUPABASE_AVAILABLE, SupabaseVectorTool, WebSearchTool

        tools = []

        if SUPABASE_AVAILABLE:
            try:
                tools.append(SupabaseVectorTool())
            except Exception as e:
                print(f"Aviso: SupabaseVectorTool não disponível: {e}")

        try:
            tools.append(WebSearchTool())
        except Exception as e:
            print(f"Aviso: WebSearchTool não disponível: {e}")

        if not tools:
            print("AVISO: Nenhuma ferramenta de busca disponível para AnswerCrew")

        return tools

    def redator_juridico(self) -> Agent:
        """
        Agente único responsável por elaborar o padrão de resposta completo.

        Este agente DEVE usar as ferramentas de busca antes de citar
        qualquer dispositivo legal, súmula ou jurisprudência.

        IMPORTANTE: As queries de busca devem estar contextualizadas
        com o tema do texto de apoio!
        """
        config = self.agents_config["redator_juridico"]
        llm = get_llm("DEFAULT_ANSWER_CREW_LLM")
        return Agent(
            role=config["role"],
            goal=config["goal"],
            backstory=config["backstory"],
            llm=llm,
            tools=self.tools,
            verbose=False,
            allow_delegation=False,
            # Memória individual do agente
            memory=self.memory_enabled,
            # Ver `config.usa_system_prompt`.
            use_system_prompt=usa_system_prompt(llm),
        )

    def elaborar_padrao_resposta_task(self) -> Task:
        """
        Task única que gera o padrão de resposta estruturado.

        IMPORTANTE: Usa output_pydantic=AnswerCrewOutput para garantir
        que o LLM retorne JSON estruturado conforme o modelo.
        """
        config = self.tasks_config["elaborar_padrao_resposta"]
        return Task(
            description=config["description"],
            expected_output=config["expected_output"],
            agent=self.redator_juridico(),
            output_pydantic=AnswerCrewOutput,
        )

    def crew(self) -> Crew:
        """
        Cria a crew com memória compartilhada habilitada.

        MEMÓRIA COMPARTILHADA:
        - Mantém contexto entre execuções
        - Usa embeddings para busca semântica na memória
        - Ajuda a manter coerência entre texto de apoio e resposta

        Returns:
            Crew configurada para geração de padrões de resposta
        """
        elaborar_task = self.elaborar_padrao_resposta_task()

        crew_options: dict[str, Any] = {
            "agents": [self.redator_juridico()],
            "tasks": [elaborar_task],
            "verbose": True,
            "process": Process.sequential,
            "memory": self.memory_enabled,
        }
        if self.memory_enabled:
            crew_options["embedder"] = {
                "provider": "openai",
                "config": {
                    "model": "text-embedding-3-small",
                    "api_key": os.environ.get("OPENROUTER_API_KEY"),
                    "api_base": "https://openrouter.ai/api/v1",
                },
            }
        return Crew(
            **crew_options,
        )
