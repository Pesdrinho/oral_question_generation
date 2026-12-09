# Imports padrão
import os
from typing import Any

# Imports de terceiros
import yaml

# Imports locais
from ...models.crew_outputs import QuestionCrewOutput
from ...tools import (
    RESILIENT_TOOLS_AVAILABLE,
    ContextAwareSupabaseVectorTool,
    ContextAwareWebSearchTool,
)
from ...tools.legal_sources_tools import criar_ferramentas_juridicas
from ..agente_tool_calling import executar_agente, montar_instrucao_sistema, montar_tarefa


class QuestionCrew:
    """
    Crew responsável pela geração dos elementos iniciais de uma questão jurídica.

    Um agente, uma task, conduzidos por `agente_tool_calling.executar_agente`
    (tool calling nativo, sem o laço ReAct do CrewAI). Prompts nos YAML de
    `config/`; ferramentas resilientes com limite de chamadas. Sem memória: o
    material pesquisado entra inteiro no prompt.
    """

    def __init__(self, *, enable_tools: bool = True):
        """Inicializa a QuestionCrew com ferramentas configuradas."""
        config_dir = os.path.join(os.path.dirname(__file__), "config")

        with open(f"{config_dir}/agents.yaml", encoding="utf-8") as f:
            self.agents_config = yaml.safe_load(f)
        with open(f"{config_dir}/tasks.yaml", encoding="utf-8") as f:
            self.tasks_config = yaml.safe_load(f)

        # Mantido por compatibilidade: a memória do CrewAI saiu com o laço ReAct.
        self.memory_enabled = False
        self.tools = self._initialize_tools() if enable_tools else []

    def _initialize_tools(self) -> list[Any]:
        """
        Inicializa ferramentas resilientes para o agente.

        A Question Crew usa:
        - SupabaseVectorTool (RAG) para buscar conteúdo jurídico relevante na base vetorial
        - WebSearchTool para buscar notícias e casos reais para contextualização
        - BuscarLegislacao para o texto vigente de todo dispositivo citado
        - BuscarJurisprudencia para aprofundar um ponto do material pesquisado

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

            # Fontes jurídicas oficiais. O material pesquisado já vem do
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

    def executar(self, inputs: dict[str, Any]) -> QuestionCrewOutput:
        """Roda o elaborador de questões e devolve o output validado."""
        return executar_agente(
            llm_alias="DEFAULT_QUESTION_CREW_LLM",
            instrucao_sistema=montar_instrucao_sistema(
                self.agents_config["elaborador_questoes"], inputs
            ),
            tarefa=montar_tarefa(self.tasks_config["elaborar_questao_completa"], inputs),
            saida=QuestionCrewOutput,
            ferramentas=self.tools,
        )
