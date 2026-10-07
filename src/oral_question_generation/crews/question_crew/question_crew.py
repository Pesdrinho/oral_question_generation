# Imports padrão
import os
from typing import Any

# Imports de terceiros
import yaml
from crewai import Agent, Crew, Process, Task

# Imports locais
from ...config import get_llm, usa_system_prompt
from ...models.crew_outputs import QuestionCrewOutput
from ...tools import (
    RESILIENT_TOOLS_AVAILABLE,
    ContextAwareSupabaseVectorTool,
    ContextAwareWebSearchTool,
)
from ...tools.legal_sources_tools import criar_ferramentas_juridicas


class QuestionCrew:
    """
    Crew responsável pela geração dos elementos iniciais de uma questão jurídica.

    REFATORAÇÃO:
    - Simplificada para 1 agente e 1 task (ao invés de 2)
    - Usa output_pydantic para garantir JSON estruturado
    - Configuração mais limpa e focada
    - Usa ferramentas RESILIENTES para tolerância a falhas
    - Memória compartilhada habilitada para manter contexto
    """

    def __init__(self, *, enable_tools: bool = True):
        """Inicializa a QuestionCrew com ferramentas configuradas."""
        config_dir = os.path.join(os.path.dirname(__file__), "config")

        # Garante que a chave CHROMA_OPENAI_API_KEY esteja configurada para a memória
        if not os.environ.get("CHROMA_OPENAI_API_KEY") and os.environ.get("OPENROUTER_API_KEY"):
            os.environ["CHROMA_OPENAI_API_KEY"] = os.environ.get("OPENROUTER_API_KEY")

        with open(f"{config_dir}/agents.yaml", encoding="utf-8") as f:
            self.agents_config = yaml.safe_load(f)
        with open(f"{config_dir}/tasks.yaml", encoding="utf-8") as f:
            self.tasks_config = yaml.safe_load(f)

        self.memory_enabled = enable_tools
        self.tools = self._initialize_tools() if enable_tools else []

    def _initialize_tools(self) -> list[Any]:
        """
        Inicializa ferramentas resilientes para o agente.

        A Question Crew usa:
        - SupabaseVectorTool (RAG) para buscar conteúdo jurídico relevante na base vetorial
        - WebSearchTool para buscar notícias e casos reais para contextualização
        - BuscarLegislacao para o texto vigente de todo dispositivo citado
        - BuscarJurisprudencia para aprofundar um ponto do julgado-âncora

        LIMITE: Máximo 2 chamadas RAG e 2 chamadas WebSearch.
        """
        tools = []

        if RESILIENT_TOOLS_AVAILABLE:
            try:
                # RAG: busca na base vetorial de conteúdo jurídico (OBRIGATÓRIO)
                tools.append(ContextAwareSupabaseVectorTool(max_calls=2))
            except Exception as e:
                print(f"Aviso: ContextAwareSupabaseVectorTool não disponível: {e}")

            try:
                # Web: busca de notícias e casos reais
                tools.append(ContextAwareWebSearchTool(max_calls=2))
            except Exception as e:
                print(f"Aviso: ContextAwareWebSearchTool não disponível: {e}")

            # Fontes jurídicas oficiais. A jurisprudência-âncora já vem do
            # pipeline de evidência; estas ficam disponíveis para o agente
            # aprofundar um ponto específico e, sobretudo, para conferir o
            # texto vigente de qualquer lei que ele resolva citar.
            try:
                tools.extend(criar_ferramentas_juridicas())
            except Exception as e:
                print(f"Aviso: ferramentas jurídicas não disponíveis: {e}")

            if tools:
                return tools

        # Fallback: ferramentas não-resilientes
        from ...tools import SUPABASE_AVAILABLE, SupabaseVectorTool, WebSearchTool

        if SUPABASE_AVAILABLE:
            try:
                tools.append(SupabaseVectorTool())
            except Exception as e:
                print(f"Aviso: SupabaseVectorTool não disponível: {e}")

        try:
            tools.append(WebSearchTool())
        except Exception as e:
            print(f"Aviso: WebSearchTool não disponível: {e}")

        return tools

    def elaborador_questoes(self) -> Agent:
        """
        Agente único responsável por elaborar a questão completa.
        Unifica criação de texto de apoio e perguntas em um só agente especializado.

        REGRA CRÍTICA: O texto de apoio NÃO deve conter informações
        sugestivas da resposta.
        """
        config = self.agents_config["elaborador_questoes"]
        llm = get_llm("DEFAULT_QUESTION_CREW_LLM")
        return Agent(
            role=config["role"],
            goal=config["goal"],
            backstory=config["backstory"],
            llm=llm,
            tools=self.tools,
            verbose=False,
            allow_delegation=False,
            # Habilitar memória do agente
            memory=self.memory_enabled,
            # Ver `config.usa_system_prompt`: a rota Anthropic do OpenRouter
            # recusa a lista de mensagens que o CrewAI monta quando há prompt
            # de sistema.
            use_system_prompt=usa_system_prompt(llm),
        )

    def elaborar_questao_completa_task(self) -> Task:
        """
        Task única que gera a questão completa estruturada.

        IMPORTANTE: Usa output_pydantic=QuestionCrewOutput para garantir
        que o LLM retorne JSON estruturado conforme o modelo.
        """
        config = self.tasks_config["elaborar_questao_completa"]
        return Task(
            description=config["description"],
            expected_output=config["expected_output"],
            agent=self.elaborador_questoes(),
            output_pydantic=QuestionCrewOutput,  # CHAVE: Força output estruturado
        )

    def crew(self) -> Crew:
        """
        Cria a crew com memória compartilhada habilitada.

        MEMÓRIA COMPARTILHADA:
        - Mantém contexto entre execuções
        - Usa embeddings para busca semântica na memória

        Returns:
            Crew configurada para geração de questões jurídicas
        """
        elaborar_task = self.elaborar_questao_completa_task()

        crew_options: dict[str, Any] = {
            "agents": [self.elaborador_questoes()],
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
