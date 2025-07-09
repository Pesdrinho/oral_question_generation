# Imports padrão
import os
from typing import Dict, Any, List, Optional

# Imports de terceiros
import yaml
from crewai import Agent, Crew, Process, Task

# Imports locais
from ...llms import gpt4_1_nano, gemini_flash
from ...tools import WebSearchTool

class AnswerCrew:
    """
    Crew responsável pela geração de padrões de resposta para questões jurídicas.
    
    Utiliza ferramentas de pesquisa web e vetorial para produzir respostas
    fundamentadas e atualizadas, seguindo os novos modelos estruturados.
    """
    
    def __init__(self):
        config_dir = os.path.join(os.path.dirname(__file__), 'config')
        
        with open(f"{config_dir}/agents.yaml", 'r', encoding='utf-8') as f:
            self.agents_config = yaml.safe_load(f)
        with open(f"{config_dir}/tasks.yaml", 'r', encoding='utf-8') as f:
            self.tasks_config = yaml.safe_load(f)
            
        self.web_search_tool = WebSearchTool()

    def pesquisador_juridico(self):
        config = self.agents_config['pesquisador_juridico']
        return Agent(
            role=config['role'],
            goal=config['goal'],
            backstory=config['backstory'],
            llm=gpt4_1_nano,
            tools=[self.web_search_tool],
            verbose=False
        )

    def analista_doutrina(self):
        config = self.agents_config['analista_doutrina']
        return Agent(
            role=config['role'],
            goal=config['goal'],
            backstory=config['backstory'],
            llm=gemini_flash,
            tools=[self.web_search_tool],
            verbose=False
        )

    def redator_respostas(self):
        config = self.agents_config['redator_respostas']
        return Agent(
            role=config['role'],
            goal=config['goal'],
            backstory=config['backstory'],
            llm=gemini_flash,
            verbose=False
        )

    def pesquisar_fundamentos_task(self):
        config = self.tasks_config['pesquisar_fundamentos']
        return Task(
            description=config['description'],
            expected_output=config['expected_output'],
            agent=self.pesquisador_juridico()
        )

    def analisar_jurisprudencia_task(self, context_task):
        config = self.tasks_config['analisar_jurisprudencia']
        return Task(
            description=config['description'],
            expected_output=config['expected_output'],
            agent=self.analista_doutrina(),
            context=[context_task]
        )

    def elaborar_respostas_task(self, context_tasks):
        config = self.tasks_config['elaborar_respostas_estruturadas']
        return Task(
            description=config['description'],
            expected_output=config['expected_output'],
            agent=self.redator_respostas(),
            context=context_tasks
            # Removido output_pydantic temporariamente para evitar problemas
        )

    def crew(self):
        pesquisar_task = self.pesquisar_fundamentos_task()
        analisar_task = self.analisar_jurisprudencia_task(pesquisar_task)
        elaborar_task = self.elaborar_respostas_task([pesquisar_task, analisar_task])
        
        return Crew(
            agents=[self.pesquisador_juridico(), self.analista_doutrina(), self.redator_respostas()],
            tasks=[pesquisar_task, analisar_task, elaborar_task],
            verbose=True,
            process=Process.sequential
        ) 