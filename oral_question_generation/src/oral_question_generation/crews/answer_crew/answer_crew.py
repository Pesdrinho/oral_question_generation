# Imports padrão
import os
from typing import Dict, Any, List, Optional

# Imports de terceiros
import yaml
from crewai import Agent, Crew, Process, Task

# Imports locais
from ...config import gemini_flash
from ...tools import WebSearchTool
from ...models.crew_outputs import AnswerCrewOutput


class AnswerCrew:
    """
    Crew responsável pela geração de padrões de resposta para questões jurídicas.
    
    - Simplificada para 1 agente e 1 task (ao invés de 3)
    - Usa output_pydantic para garantir JSON estruturado
    - Configuração mais limpa e focada
    """
    
    def __init__(self):
        config_dir = os.path.join(os.path.dirname(__file__), 'config')
        
        with open(f"{config_dir}/agents.yaml", 'r', encoding='utf-8') as f:
            self.agents_config = yaml.safe_load(f)
        with open(f"{config_dir}/tasks.yaml", 'r', encoding='utf-8') as f:
            self.tasks_config = yaml.safe_load(f)
            
        self.web_search_tool = WebSearchTool()

    def redator_juridico(self) -> Agent:
        """
        Agente único responsável por elaborar o padrão de resposta completo.
        Unifica pesquisa, análise e redação em um só agente especializado.
        """
        config = self.agents_config['redator_juridico']
        return Agent(
            role=config['role'],
            goal=config['goal'],
            backstory=config['backstory'],
            llm=gemini_flash,
            tools=[self.web_search_tool],
            verbose=False,
            allow_delegation=False
        )

    def elaborar_padrao_resposta_task(self) -> Task:
        """
        Task única que gera o padrão de resposta estruturado.
        
        IMPORTANTE: Usa output_pydantic=AnswerCrewOutput para garantir
        que o LLM retorne JSON estruturado conforme o modelo.
        """
        config = self.tasks_config['elaborar_padrao_resposta']
        return Task(
            description=config['description'],
            expected_output=config['expected_output'],
            agent=self.redator_juridico(),
            output_pydantic=AnswerCrewOutput  # CHAVE: Força output estruturado
        )

    def crew(self) -> Crew:
        """
        Cria a crew simplificada com 1 agente e 1 task.
        
        Returns:
            Crew configurada para geração de padrões de resposta
        """
        elaborar_task = self.elaborar_padrao_resposta_task()
        
        return Crew(
            agents=[self.redator_juridico()],
            tasks=[elaborar_task],
            verbose=True,
            process=Process.sequential
        ) 