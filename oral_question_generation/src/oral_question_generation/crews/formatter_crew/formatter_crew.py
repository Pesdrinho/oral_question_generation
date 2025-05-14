from crewai import Agent, Crew, Process, Task
from crewai.project import CrewBase, agent, crew, task
import os
from ...llms import deepseek_chat, gemini_pro, gemini_flash
from datetime import datetime
from ...models import QuestaoJuridica

@CrewBase
class FormatterCrew:
    """
    Crew responsável pela formatação final da questão jurídica completa.
    
    Este crew utiliza um agente especializado:
    1. Formatador: Especialista em estruturação e formatação de dados
    """
    
    # Configurações dos agentes e tarefas via YAML
    agents_config = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/agents.yaml')
    tasks_config = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/tasks.yaml')
    
    # ===================================================================================================== #
    #                                         DEFINIÇÃO DOS AGENTES                                        #
    # ===================================================================================================== #
    
    @agent
    def formatador(self) -> Agent:
        """
        Agente responsável por formatar a questão jurídica no formato JSON padronizado.
        Atua como um Formatador de Questões experiente.
        """
        return Agent(
            config=self.agents_config['formatador'],
            llm=deepseek_chat,  # O deepseek é bom para formatação estruturada
            verbose=True,
            allow_delegation=False,
        )
    
    # ===================================================================================================== #
    #                                         DEFINIÇÃO DAS TAREFAS                                        #
    # ===================================================================================================== #
    
    @task
    def formatar_questao(self) -> Task:
        """
        Tarefa de formatação da questão jurídica no formato JSON padronizado.
        """
        # Criar diretório de outputs, se não existir
        os.makedirs("outputs", exist_ok=True)
        
        # Gerar nome de arquivo com timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_file = os.path.join("outputs", f"questao_oral_{timestamp}.json")
        
        return Task(
            config=self.tasks_config['formatar_questao'],
            agent=self.formatador(),
            output_pydantic=QuestaoJuridica,
            output_file=output_file
        )
    
    # ===================================================================================================== #
    #                                       CONFIGURAÇÃO DO CREW                                           #
    # ===================================================================================================== #
    
    @crew
    def crew(self) -> Crew:
        """
        Cria e retorna a crew para formatação da questão jurídica.
        """
        return Crew(
            agents=self.agents,  # Criados automaticamente pelo decorador @agent
            tasks=self.tasks,    # Criados automaticamente pelo decorador @task
            verbose=True,        # Corrigido para booleano
            process=Process.sequential,
        ) 