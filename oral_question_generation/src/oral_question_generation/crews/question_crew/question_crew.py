# Imports padrão
import os
from typing import Dict, Any

# Imports de terceiros
import yaml
from crewai import Agent, Crew, Process, Task

# Imports locais
from ...config import gemini_flash
from ...tools import WebSearchTool
from ...models.crew_outputs import QuestionCrewOutput


class QuestionCrew:
    """
    Crew responsável pela geração dos elementos iniciais de uma questão jurídica.
    
    REFATORAÇÃO:
    - Simplificada para 1 agente e 1 task (ao invés de 2)
    - Usa output_pydantic para garantir JSON estruturado
    - Configuração mais limpa e focada
    """
    
    def __init__(self):
        """Inicializa a QuestionCrew com ferramentas configuradas."""
        config_dir = os.path.join(os.path.dirname(__file__), 'config')
        
        with open(f"{config_dir}/agents.yaml", 'r', encoding='utf-8') as f:
            self.agents_config = yaml.safe_load(f)
        with open(f"{config_dir}/tasks.yaml", 'r', encoding='utf-8') as f:
            self.tasks_config = yaml.safe_load(f)
            
        self.web_search_tool = WebSearchTool()
    
    def elaborador_questoes(self) -> Agent:
        """
        Agente único responsável por elaborar a questão completa.
        Unifica criação de texto de apoio e perguntas em um só agente especializado.
        """
        config = self.agents_config['elaborador_questoes']
        return Agent(
            role=config['role'],
            goal=config['goal'],
            backstory=config['backstory'],
            llm=gemini_flash,
            tools=[self.web_search_tool],
            verbose=False,
            allow_delegation=False
        )

    def elaborar_questao_completa_task(self) -> Task:
        """
        Task única que gera a questão completa estruturada.
        
        IMPORTANTE: Usa output_pydantic=QuestionCrewOutput para garantir
        que o LLM retorne JSON estruturado conforme o modelo.
        """
        config = self.tasks_config['elaborar_questao_completa']
        return Task(
            description=config['description'],
            expected_output=config['expected_output'],
            agent=self.elaborador_questoes(),
            output_pydantic=QuestionCrewOutput  # CHAVE: Força output estruturado
        )

    def crew(self) -> Crew:
        """
        Cria a crew simplificada com 1 agente e 1 task.
        
        Returns:
            Crew configurada para geração de questões jurídicas
        """
        elaborar_task = self.elaborar_questao_completa_task()
        
        return Crew(
            agents=[self.elaborador_questoes()],
            tasks=[elaborar_task],
            verbose=True,
            process=Process.sequential
        ) 