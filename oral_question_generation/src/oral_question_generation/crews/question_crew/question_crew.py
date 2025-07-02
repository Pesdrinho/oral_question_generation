# Imports padrão
import os
from typing import Dict, Any

# Imports de terceiros
import yaml
from crewai import Agent, Crew, Process, Task
from crewai.project import CrewBase, agent, crew, task

# Imports locais
from ...llms import deepseek_chat, gemini_pro, gemini_flash, gpt4o_mini
from ...models.crew_outputs import QuestionCrewOutput
from ...tools import WebSearchTool

# TODO: Definir os caminhos corretos para os PDFs ou tornar configurável
# pdf_search_jurisprudencias_tool = PDFSearchTool(pdf='src/oral_question_generation/utils/sources/jurisprudencia_selecionada.pdf')
# pdf_search_questoes_tool = PDFSearchTool(pdf='src/oral_question_generation/utils/sources/questoes_cespe.pdf')

@CrewBase
class QuestionCrew:
    """
    Crew responsável pela geração dos elementos iniciais de uma questão jurídica.
    
    Produz texto de apoio, perguntas e tópicos de avaliação estruturados
    usando os novos modelos Pydantic e ferramentas modulares.
    """
    
    # Configurações dos agentes e tarefas via YAML
    agents_config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/agents.yaml')
    tasks_config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/tasks.yaml')
    
    def __init__(self):
        """Inicializa a QuestionCrew com ferramentas configuradas."""
        super().__init__()
        
        # Carregar configurações YAML
        self.agents_config = self._load_yaml_config(self.agents_config_path)
        self.tasks_config = self._load_yaml_config(self.tasks_config_path)
        
        # Inicializar ferramentas modulares
        try:
            self.web_search_tool = WebSearchTool(
                max_results=8,
                include_sources=[
                    "stf.jus.br", "stj.jus.br", "tst.jus.br",
                    "planalto.gov.br", "senado.leg.br"
                ]
            )
        except Exception as e:
            print(f"Aviso: Ferramenta de busca web não disponível: {e}")
            self.web_search_tool = None
    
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
    def professor_questoes(self) -> Agent:
        """
        Agente responsável por elaborar questões jurídicas de alta qualidade.
        Especialista em formulação de perguntas para provas orais.
        """
        tools = [self.web_search_tool] if self.web_search_tool else []
        
        # Configuração do agente
        if self.agents_config and 'professor_questoes' in self.agents_config:
            config_source = self.agents_config['professor_questoes']
        else:
            # Configuração manual de fallback
            config_source = {
                'role': 'Professor de Questões Jurídicas',
                'goal': 'Elaborar questões jurídicas de alta qualidade para provas orais.',
                'backstory': 'Você é um professor experiente especializado em formulação de questões jurídicas.'
            }
        
        return Agent(
            config=config_source,
            llm=gpt4o_mini,
            tools=tools,
            verbose=True,
            allow_delegation=False,
        )
    
    @agent
    def especialista_materia(self) -> Agent:
        """
        Agente especialista na matéria específica.
        Responsável por aprimorar e validar o conteúdo técnico.
        """
        # Configuração do agente
        if self.agents_config and 'especialista_materia' in self.agents_config:
            config_source = self.agents_config['especialista_materia']
        else:
            # Configuração manual de fallback
            config_source = {
                'role': 'Especialista em Matéria Jurídica',
                'goal': 'Aprimorar e validar o conteúdo técnico das questões jurídicas.',
                'backstory': 'Você é um especialista jurídico com profundo conhecimento técnico.'
            }
        
        return Agent(
            config=config_source,
            llm=deepseek_chat,
            verbose=True,
            allow_delegation=False,
        )
    
    # ===================================================================================================== #
    #                                         DEFINIÇÃO DAS TAREFAS                                        #
    # ===================================================================================================== #
    
    @task
    def gerar_texto_apoio(self) -> Task:
        """
        Tarefa de geração do texto de apoio contextual para a questão.
        """
        # Configuração da tarefa
        if self.tasks_config and 'gerar_texto_apoio' in self.tasks_config:
            config_source = self.tasks_config['gerar_texto_apoio']
        else:
            # Configuração manual de fallback
            config_source = {
                'description': 'Gerar texto de apoio contextual para a questão jurídica.',
                'expected_output': 'Texto de apoio estruturado e contextualizado.'
            }
        
        return Task(
            config=config_source,
            agent=self.professor_questoes()
        )
    
    @task
    def gerar_perguntas_estruturadas(self) -> Task:
        """
        Tarefa de elaboração das perguntas estruturadas com tópicos de avaliação.
        """
        # Configuração da tarefa
        if self.tasks_config and 'gerar_perguntas_estruturadas' in self.tasks_config:
            config_source = self.tasks_config['gerar_perguntas_estruturadas']
        else:
            # Configuração manual de fallback
            config_source = {
                'description': 'Elaborar perguntas estruturadas com tópicos de avaliação.',
                'expected_output': 'Perguntas estruturadas no formato QuestionCrewOutput.'
            }
        
        return Task(
            config=config_source,
            agent=self.especialista_materia(),
            context=[self.gerar_texto_apoio()],
            output_pydantic=QuestionCrewOutput
        )
    
    # ===================================================================================================== #
    #                                       CONFIGURAÇÃO DO CREW                                           #
    # ===================================================================================================== #
    
    @crew
    def crew(self) -> Crew:
        """
        Cria e retorna a crew para geração da questão jurídica.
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