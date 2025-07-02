# Imports padrão
import json
import os
from typing import Dict, Any, List, Optional

# Imports de terceiros
import yaml
from crewai import Agent, Crew, Process, Task
from crewai.project import CrewBase, agent, crew, task

# Imports locais
from ...llms import deepseek_chat, gemini_pro, gemini_flash, gpt4_1_nano
from ...models.base import PerguntaComResposta
from ...models.crew_outputs import QuestionCrewOutput, AnswerCrewOutput
from ...tools import WebSearchTool, QdrantVectorTool

@CrewBase
class AnswerCrew:
    """
    Crew responsável pela geração de padrões de resposta para questões jurídicas.
    
    Utiliza ferramentas de pesquisa web e vetorial para produzir respostas
    fundamentadas e atualizadas, seguindo os novos modelos estruturados.
    """
    
    # Configurações dos agentes e tarefas via YAML
    agents_config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/agents.yaml')
    tasks_config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/tasks.yaml')
    
    def __init__(self):
        """Inicializa a AnswerCrew com ferramentas configuradas."""
        super().__init__()
        
        # Carregar configurações YAML
        self.agents_config = self._load_yaml_config(self.agents_config_path)
        self.tasks_config = self._load_yaml_config(self.tasks_config_path)
        
        # Inicializar ferramentas modulares
        try:
            self.web_search_tool = WebSearchTool(
                max_results=10,
                include_sources=[
                    "stf.jus.br", "stj.jus.br", "tst.jus.br",
                    "planalto.gov.br", "senado.leg.br", "conjur.com.br"
                ]
            )
        except Exception as e:
            print(f"Aviso: Ferramenta de busca web não disponível: {e}")
            self.web_search_tool = None
        
        try:
            self.vector_search_tool = QdrantVectorTool(
                collection_name="juridical_documents",
                max_results=8,
                min_similarity=0.7
            )
        except Exception as e:
            print(f"Aviso: Ferramenta de busca vetorial não disponível: {e}")
            self.vector_search_tool = None
    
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
    def pesquisador_juridico(self) -> Agent:
        """
        Agente responsável por pesquisar informações jurídicas atualizadas.
        Especialista em busca de doutrina, jurisprudência e legislação.
        """
        tools = []
        if self.web_search_tool:
            tools.append(self.web_search_tool)
        if self.vector_search_tool:
            tools.append(self.vector_search_tool)
        
        # Configuração do agente
        if self.agents_config and 'pesquisador_juridico' in self.agents_config:
            config_source = self.agents_config['pesquisador_juridico']
        else:
            # Configuração manual de fallback
            config_source = {
                'role': 'Pesquisador Jurídico Especializado',
                'goal': 'Pesquisar fundamentos jurídicos atualizados para sustentar padrões de resposta precisos e contemporâneos.',
                'backstory': 'Você é um pesquisador jurídico altamente especializado com experiência em bases de dados jurídicas.'
            }
        
        return Agent(
            config=config_source,
            llm=gpt4_1_nano,
            tools=tools,
            verbose=True,
            allow_delegation=False,
        )
    
    @agent
    def analista_doutrina(self) -> Agent:
        """
        Agente especialista em análise doutrinária e jurisprudencial.
        Responsável por analisar e sintetizar informações jurídicas.
        """
        tools = []
        if self.web_search_tool:
            tools.append(self.web_search_tool)
        
        # Configuração do agente
        if self.agents_config and 'analista_doutrina' in self.agents_config:
            config_source = self.agents_config['analista_doutrina']
        else:
            # Configuração manual de fallback
            config_source = {
                'role': 'Analista de Doutrina e Jurisprudência',
                'goal': 'Analisar e sintetizar informações jurídicas para fundamentar tecnicamente os padrões de resposta.',
                'backstory': 'Você é um analista jurídico experiente com profundo conhecimento e capacidade de síntese.'
            }
        
        return Agent(
            config=config_source,
            llm=deepseek_chat,
            tools=tools,
            verbose=True,
            allow_delegation=False,
        )
    
    @agent
    def redator_respostas(self) -> Agent:
        """
        Agente responsável por elaborar padrões de resposta estruturados.
        Especialista em redação técnica e didática jurídica.
        """
        # Configuração do agente
        if self.agents_config and 'redator_respostas' in self.agents_config:
            config_source = self.agents_config['redator_respostas']
        else:
            # Configuração manual de fallback
            config_source = {
                'role': 'Redator de Padrões de Resposta Jurídica',
                'goal': 'Elaborar padrões de resposta estruturados, didáticos e tecnicamente precisos.',
                'backstory': 'Você é um especialista em redação jurídica com vasta experiência na elaboração de padrões de resposta.'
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
    def pesquisar_fundamentos(self) -> Task:
        """
        Tarefa de pesquisa de fundamentos jurídicos atualizados.
        """
        # Configuração da tarefa
        if self.tasks_config and 'pesquisar_fundamentos' in self.tasks_config:
            config_source = self.tasks_config['pesquisar_fundamentos']
        else:
            # Configuração manual de fallback
            config_source = {
                'description': 'Pesquisar fundamentos jurídicos atualizados com base nas questões fornecidas.',
                'expected_output': 'Relatório detalhado com fundamentos jurídicos encontrados.'
            }
        
        return Task(
            config=config_source,
            agent=self.pesquisador_juridico()
        )
    
    @task
    def analisar_jurisprudencia(self) -> Task:
        """
        Tarefa de análise doutrinária e jurisprudencial.
        """
        # Configuração da tarefa
        if self.tasks_config and 'analisar_jurisprudencia' in self.tasks_config:
            config_source = self.tasks_config['analisar_jurisprudencia']
        else:
            # Configuração manual de fallback
            config_source = {
                'description': 'Analisar a jurisprudência e doutrina relacionada às questões.',
                'expected_output': 'Análise estruturada da jurisprudência pertinente.'
            }
        
        return Task(
            config=config_source,
            agent=self.analista_doutrina(),
            context=[self.pesquisar_fundamentos()]
        )
    
    @task
    def elaborar_respostas_estruturadas(self) -> Task:
        """
        Tarefa de elaboração dos padrões de resposta completos e estruturados.
        """
        # Configuração da tarefa
        if self.tasks_config and 'elaborar_respostas_estruturadas' in self.tasks_config:
            config_source = self.tasks_config['elaborar_respostas_estruturadas']
        else:
            # Configuração manual de fallback
            config_source = {
                'description': 'Elaborar padrões de resposta estruturados com base nas análises anteriores.',
                'expected_output': 'Padrões de resposta completos no formato AnswerCrewOutput.'
            }
        
        return Task(
            config=config_source,
            agent=self.redator_respostas(),
            context=[self.pesquisar_fundamentos(), self.analisar_jurisprudencia()],
            output_pydantic=AnswerCrewOutput
        )
    
    # ===================================================================================================== #
    #                                       CONFIGURAÇÃO DO CREW                                           #
    # ===================================================================================================== #
    
    @crew
    def crew(self) -> Crew:
        """
        Cria e retorna a crew para geração de padrões de resposta.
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