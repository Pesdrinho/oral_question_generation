# Imports padrão
import os
from typing import Dict, Any

# Imports de terceiros
import yaml
from crewai import Agent, Crew, Process, Task

# Imports locais
from ...llms import deepseek_chat, gemini_pro, gemini_flash, gpt4o_mini
from ...tools import WebSearchTool

class QuestionCrew:
    """Crew responsável pela geração dos elementos iniciais de uma questão jurídica."""
    
    def __init__(self):
        """Inicializa a QuestionCrew com ferramentas configuradas."""
        
        config_dir = os.path.join(os.path.dirname(__file__), 'config')
        
        with open(f"{config_dir}/agents.yaml", 'r', encoding='utf-8') as f:
            self.agents_config = yaml.safe_load(f)
        with open(f"{config_dir}/tasks.yaml", 'r', encoding='utf-8') as f:
            self.tasks_config = yaml.safe_load(f)
            
        self.web_search_tool = WebSearchTool()
    
    def professor_questoes(self):
        """Agente responsável por elaborar questões jurídicas de alta qualidade."""
        config = self.agents_config['professor_questoes']
        return Agent(
            role=config['role'],
            goal=config['goal'],
            backstory=config['backstory'],
            llm=gpt4o_mini,
            tools=[self.web_search_tool],
            verbose=False
        )

    def especialista_materia(self):
        """Agente especialista na matéria específica."""
        config = self.agents_config['especialista_materia']
        return Agent(
            role=config['role'],
            goal=config['goal'],
            backstory=config['backstory'],
            llm=gemini_flash,
            verbose=False
        )

    def gerar_texto_apoio_task(self):
        """Tarefa de geração do texto de apoio contextual para a questão."""
        config = self.tasks_config['gerar_texto_apoio']
        return Task(
            description=config['description'],
            expected_output=config['expected_output'],
            agent=self.professor_questoes()
        )

    def gerar_perguntas_estruturadas_task(self, context_task):
        """Tarefa de elaboração das perguntas estruturadas com tópicos de avaliação."""
        config = self.tasks_config['gerar_perguntas_estruturadas']
        return Task(
            description=config['description'],
            expected_output=config['expected_output'],
            agent=self.especialista_materia(),
            context=[context_task]
            # Removido output_pydantic temporariamente para evitar erro function_calling_llm
        )

    def crew(self):
        """Cria e retorna a crew para geração da questão jurídica."""
        texto_apoio_task = self.gerar_texto_apoio_task()
        perguntas_task = self.gerar_perguntas_estruturadas_task(texto_apoio_task)
        
        return Crew(
            agents=[self.professor_questoes(), self.especialista_materia()],
            tasks=[texto_apoio_task, perguntas_task],
            verbose=True,
            process=Process.sequential
        ) 