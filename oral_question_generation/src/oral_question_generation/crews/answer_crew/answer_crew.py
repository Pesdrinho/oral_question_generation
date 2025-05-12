from crewai import Agent, Crew, Process, Task
from crewai.project import CrewBase, agent, crew, task
import os
from crewai_tools import SerperDevTool
from ...llms import deepseek_chat, gemini_pro, gemini_flash, gpt4o_mini
from ...models import PadraoRespostaGerada

@CrewBase
class AnswerCrew:
    """
    Crew responsável pela geração do padrão de resposta para a questão jurídica.
    
    Este crew utiliza três agentes especializados:
    1. Pesquisador: Pesquisa informações jurídicas atualizadas na web
    2. Especialista: Analisa informações e elabora fundamentação técnica
    3. Professor: Elabora o padrão de resposta final e didático
    """
    
    # Configurações dos agentes e tarefas via YAML
    agents_config = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/agents.yaml')
    tasks_config = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/tasks.yaml')
    
    # Ferramenta de pesquisa web
    search_tool = SerperDevTool()
    
    # ===================================================================================================== #
    #                                         DEFINIÇÃO DOS AGENTES                                        #
    # ===================================================================================================== #
    
    @agent
    def pesquisador(self) -> Agent:
        """
        Agente responsável por pesquisar informações jurídicas relevantes.
        Atua como um Pesquisador Jurídico experiente.
        """
        return Agent(
            config=self.agents_config['pesquisador'],
            llm=gpt4o_mini,
            tools=[self.search_tool],
            verbose=True,
            allow_delegation=False,
        )
    
    @agent
    def especialista(self) -> Agent:
        """
        Agente responsável por analisar e elaborar fundamentação técnica.
        Atua como um Especialista em Doutrina e Jurisprudência.
        """
        return Agent(
            config=self.agents_config['especialista'],
            llm=deepseek_chat,
            verbose=True,
            allow_delegation=False,
        )
    
    @agent
    def professor(self) -> Agent:
        """
        Agente responsável por elaborar o padrão de resposta final.
        Atua como um Professor de Direito com experiência em concursos.
        """
        return Agent(
            config=self.agents_config['professor'],
            llm=gpt4o_mini,
            verbose=True,
            allow_delegation=False,
        )
    
    # ===================================================================================================== #
    #                                         DEFINIÇÃO DAS TAREFAS                                        #
    # ===================================================================================================== #
    
    @task
    def pesquisar_informacoes(self) -> Task:
        """
        Tarefa de pesquisa de informações jurídicas atualizadas.
        """
        return Task(
            config=self.tasks_config['pesquisar_informacoes'],
            agent=self.pesquisador()
        )
    
    @task
    def analisar_fundamentacao(self) -> Task:
        """
        Tarefa de análise e elaboração de fundamentação técnica.
        """
        return Task(
            config=self.tasks_config['analisar_fundamentacao'],
            agent=self.especialista(),
            context=[self.pesquisar_informacoes()]
        )
    
    @task
    def elaborar_padrao_resposta(self) -> Task:
        """
        Tarefa de elaboração do padrão de resposta completo e didático.
        """
        return Task(
            config=self.tasks_config['elaborar_padrao_resposta'],
            agent=self.professor(),
            context=[self.analisar_fundamentacao()],
            output_pydantic=PadraoRespostaGerada
        )
    
    # ===================================================================================================== #
    #                                       CONFIGURAÇÃO DO CREW                                           #
    # ===================================================================================================== #
    
    @crew
    def crew(self) -> Crew:
        """
        Cria e retorna a crew para geração do padrão de resposta.
        """
        return Crew(
            agents=self.agents,  # Criados automaticamente pelo decorador @agent
            tasks=self.tasks,    # Criados automaticamente pelo decorador @task
            verbose=True,        # Corrigido para booleano
            process=Process.sequential,
        ) 