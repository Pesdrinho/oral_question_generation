# Imports padrão
import os
from typing import Any

# Imports de terceiros
import yaml

# Imports locais
from ...models.crew_outputs import AnswerCrewOutput
from ...tools import RESILIENT_TOOLS_AVAILABLE, get_resilient_tools
from ...tools.legal_sources_tools import criar_ferramentas_juridicas
from ..agente_tool_calling import executar_agente, montar_instrucao_sistema, montar_tarefa


class AnswerCrew:
    """
    Crew responsável pela geração de padrões de resposta para questões jurídicas.

    - 1 agente e 1 task, via `agente_tool_calling.executar_agente` (tool
      calling nativo, sem o laço ReAct do CrewAI)
    - Integra ferramentas RESILIENTES de RAG (Supabase) e Web Search

    IMPORTANTE: As ferramentas resilientes permitem que o fluxo continue
    mesmo quando há erros, registrando os problemas nas flags de execução.
    """

    def __init__(self, *, enable_tools: bool = True):
        config_dir = os.path.join(os.path.dirname(__file__), "config")

        with open(f"{config_dir}/agents.yaml", encoding="utf-8") as f:
            self.agents_config = yaml.safe_load(f)
        with open(f"{config_dir}/tasks.yaml", encoding="utf-8") as f:
            self.tasks_config = yaml.safe_load(f)

        # Inicializar ferramentas resilientes com limites
        # Mantido por compatibilidade: a memória do CrewAI saiu com o laço ReAct.
        self.memory_enabled = False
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

    def executar(self, inputs: dict[str, Any]) -> AnswerCrewOutput:
        """Roda o redator jurídico e devolve o output validado."""
        return executar_agente(
            llm_alias="DEFAULT_ANSWER_CREW_LLM",
            instrucao_sistema=montar_instrucao_sistema(
                self.agents_config["redator_juridico"], inputs
            ),
            tarefa=montar_tarefa(self.tasks_config["elaborar_padrao_resposta"], inputs),
            saida=AnswerCrewOutput,
            ferramentas=self.tools,
        )
