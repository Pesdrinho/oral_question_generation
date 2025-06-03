from crewai import Agent, Crew, Process, Task
from crewai.project import CrewBase, agent, crew, task
import os
import json
import yaml
from datetime import datetime
from ...llms import deepseek_chat, gemini_pro, gemini_flash, gpt4_1_nano
from ...models.crew_outputs import AnswerCrewOutput, FormatterCrewOutput
from ...models.final_output import QuestaoJuridica
from ...models.base import QuesitosFixos, QuesitoCriterio
from typing import Dict, Any, List, Optional

@CrewBase
class FormatterCrew:
    """
    Crew responsável pela formatação final e estruturação completa da questão jurídica.
    
    Integra todos os outputs anteriores e produz a questão jurídica final
    estruturada conforme o modelo QuestaoJuridica.
    """
    
    # Configurações dos agentes e tarefas via YAML
    agents_config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/agents.yaml')
    tasks_config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/tasks.yaml')
    
    def __init__(self):
        """Inicializa a FormatterCrew."""
        super().__init__()
        
        # Carregar configurações YAML
        self.agents_config = self._load_yaml_config(self.agents_config_path)
        self.tasks_config = self._load_yaml_config(self.tasks_config_path)
    
    def _load_yaml_config(self, config_path: str) -> Dict[str, Any]:
        """
        Carrega configuração YAML de forma segura.
        
        Args:
            config_path: Caminho para o arquivo YAML
            
        Returns:
            Dicionário com a configuração ou configuração padrão
        """
        try:
            if os.path.exists(config_path):
                with open(config_path, 'r', encoding='utf-8') as file:
                    return yaml.safe_load(file)
            else:
                print(f"Aviso: Arquivo de configuração não encontrado: {config_path}")
                return {}
        except Exception as e:
            print(f"Erro ao carregar configuração YAML de {config_path}: {e}")
            return {}
    
    # ===================================================================================================== #
    #                                         DEFINIÇÃO DOS AGENTES                                        #
    # ===================================================================================================== #
    
    @agent
    def organizador_estrutural(self) -> Agent:
        """
        Agente responsável por organizar e estruturar os dados da questão.
        Especialista em organização de informações jurídicas.
        """
        # Configuração do agente
        if self.agents_config and 'organizador_estrutural' in self.agents_config:
            config_source = self.agents_config['organizador_estrutural']
        else:
            # Configuração manual de fallback
            config_source = {
                'role': 'Organizador Estrutural',
                'goal': 'Organizar e estruturar os dados da questão jurídica.',
                'backstory': 'Você é um especialista em organização de informações jurídicas.'
            }
        
        return Agent(
            config=config_source,
            llm=gpt4_1_nano,
            verbose=True,
            allow_delegation=False,
        )
    
    @agent
    def gerador_quesitos(self) -> Agent:
        """
        Agente responsável por gerar quesitos e critérios de avaliação.
        Especialista em critérios de avaliação para provas orais.
        """
        # Configuração do agente
        if self.agents_config and 'gerador_quesitos' in self.agents_config:
            config_source = self.agents_config['gerador_quesitos']
        else:
            # Configuração manual de fallback
            config_source = {
                'role': 'Gerador de Quesitos',
                'goal': 'Gerar quesitos e critérios de avaliação para provas orais.',
                'backstory': 'Você é um especialista em critérios de avaliação jurídica.'
            }
        
        return Agent(
            config=config_source,
            llm=deepseek_chat,
            verbose=True,
            allow_delegation=False,
        )
    
    @agent
    def formatador_final(self) -> Agent:
        """
        Agente responsável pela formatação final da questão completa.
        Especialista em apresentação e estruturação de questões jurídicas.
        """
        # Configuração do agente
        if self.agents_config and 'formatador_final' in self.agents_config:
            config_source = self.agents_config['formatador_final']
        else:
            # Configuração manual de fallback
            config_source = {
                'role': 'Formatador Final',
                'goal': 'Realizar a formatação final da questão jurídica completa.',
                'backstory': 'Você é um especialista em apresentação e estruturação de questões jurídicas.'
            }
        
        return Agent(
            config=config_source,
            llm=gemini_flash,
            verbose=True,
            allow_delegation=False,
        )
    
    # ===================================================================================================== #
    #                                         DEFINIÇÃO DAS TAREFAS                                        #
    # ===================================================================================================== #
    
    @task
    def organizar_dados_questao(self) -> Task:
        """
        Tarefa de organização e estruturação dos dados da questão.
        """
        # Configuração da tarefa
        if self.tasks_config and 'organizar_dados_questao' in self.tasks_config:
            config_source = self.tasks_config['organizar_dados_questao']
        else:
            # Configuração manual de fallback
            config_source = {
                'description': 'Organizar e estruturar os dados da questão jurídica.',
                'expected_output': 'Dados organizados e estruturados da questão.'
            }
        
        return Task(
            config=config_source,
            agent=self.organizador_estrutural()
        )
    
    @task
    def gerar_quesitos_avaliacao(self) -> Task:
        """
        Tarefa de geração de quesitos e critérios de avaliação.
        """
        # Configuração da tarefa
        if self.tasks_config and 'gerar_quesitos_avaliacao' in self.tasks_config:
            config_source = self.tasks_config['gerar_quesitos_avaliacao']
        else:
            # Configuração manual de fallback
            config_source = {
                'description': 'Gerar quesitos e critérios de avaliação.',
                'expected_output': 'Quesitos e critérios estruturados para avaliação.'
            }
        
        return Task(
            config=config_source,
            agent=self.gerador_quesitos(),
            context=[self.organizar_dados_questao()]
        )
    
    @task
    def finalizar_questao_estruturada(self) -> Task:
        """
        Tarefa de formatação final da questão no modelo QuestaoJuridica.
        """
        # Configuração da tarefa
        if self.tasks_config and 'finalizar_questao_estruturada' in self.tasks_config:
            config_source = self.tasks_config['finalizar_questao_estruturada']
        else:
            # Configuração manual de fallback
            config_source = {
                'description': 'Realizar a formatação final da questão no modelo QuestaoJuridica.',
                'expected_output': 'Questão jurídica completa no formato QuestaoJuridica.'
            }
        
        return Task(
            config=config_source,
            agent=self.formatador_final(),
            context=[self.organizar_dados_questao(), self.gerar_quesitos_avaliacao()],
            output_pydantic=QuestaoJuridica
        )
    
    # ===================================================================================================== #
    #                                       CONFIGURAÇÃO DO CREW                                           #
    # ===================================================================================================== #
    
    @crew
    def crew(self) -> Crew:
        """
        Cria e retorna a crew para formatação da questão jurídica.
        """
        # Obter agentes e tarefas
        agents_list = self.agents
        tasks_list = self.tasks
        
        # Verificar se os agentes foram criados corretamente
        if not agents_list or any(agent is None for agent in agents_list):
            raise ValueError("Um ou mais agentes não foram inicializados corretamente")
        
        # Verificar se as tarefas foram criadas corretamente
        if not tasks_list or any(task is None for task in tasks_list):
            raise ValueError("Uma ou mais tarefas não foram inicializadas corretamente")
        
        return Crew(
            agents=agents_list,
            tasks=tasks_list,
            verbose=True,
            process=Process.sequential,
        ) 