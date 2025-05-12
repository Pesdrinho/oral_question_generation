from crewai import Agent, Crew, Process, Task
from crewai.project import CrewBase, agent, crew, task
import os
from crewai_tools import PDFSearchTool, SerperDevTool
from ...llms import deepseek_chat, gemini_pro, gemini_flash, gpt4o_mini
from ...models import PerguntasGeradas, QuestaoParcialGerada, PerguntasGeradas

# Ferramentas (instanciadas uma vez para reutilização)
serper_tool = SerperDevTool()

# TODO: Definir os caminhos corretos para os PDFs ou tornar configurável
# pdf_search_jurisprudencias_tool = PDFSearchTool(pdf='src/oral_question_generation/utils/sources/jurisprudencia_selecionada.pdf')
# pdf_search_questoes_tool = PDFSearchTool(pdf='src/oral_question_generation/utils/sources/questoes_cespe.pdf')

@CrewBase
class QuestionCrew:
    """
    Crew responsável pela geração dos elementos iniciais de uma questão jurídica (perguntas, texto de apoio, tipo de texto e tópicos de avaliação),
    de forma estruturada utilizando modelos Pydantic.
    
    Este crew utiliza três agentes especializados:
    1. Professor: Elabora uma questão jurídica de alta qualidade
    2. Especialista: Aprimora a questão para torná-la mais desafiadora e relevante
    3. Revisor: Revisa tecnicamente a questão garantindo precisão e clareza
    """
    
    # Configurações dos agentes e tarefas via YAML
    agents_config = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/agents.yaml')
    tasks_config = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config/tasks.yaml')
    
    # ===================================================================================================== #
    #                                         DEFINIÇÃO DOS AGENTES                                        #
    # ===================================================================================================== #
    
    @agent
    def professor(self) -> Agent:
        """
        Agente responsável por elaborar uma questão jurídica de alta qualidade.
        Atua como um Professor de Direito com vasta experiência.
        """
        return Agent(
            config=self.agents_config['professor'],
            llm=gpt4o_mini,
            verbose=True,
            allow_delegation=False,
        )
    
    @agent
    def especialista(self) -> Agent:
        """
        Agente responsável por aprimorar a questão elaborada.
        Atua como um Especialista em Concursos Jurídicos.
        """
        return Agent(
            config=self.agents_config['especialista'],
            llm=deepseek_chat,
            verbose=True,
            allow_delegation=False,
        )
    
    @agent
    def revisor(self) -> Agent:
        """
        Agente responsável por revisar a questão aprimorada.
        Atua como um Revisor Técnico-Jurídico.
        """
        return Agent(
            config=self.agents_config['revisor'],
            llm=gpt4o_mini,
            verbose=True,
            allow_delegation=False,
        )
    
    # ===================================================================================================== #
    #                                         DEFINIÇÃO DAS TAREFAS                                        #
    # ===================================================================================================== #
    
    @task
    def elaborar_questao(self) -> Task:
        """
        Tarefa de elaboração da questão jurídica para prova oral.
        """
        return Task(
            config=self.tasks_config['elaborar_questao'],
            agent=self.professor(),
            output_pydantic=QuestaoParcialGerada
        )
    
    @task
    def revisar_questao(self) -> Task:
        """
        Tarefa de revisão técnica da questão para garantir precisão e clareza.
        """
        return Task(
            config=self.tasks_config['revisar_questao'],
            agent=self.revisor(),
            context=[self.elaborar_questao()]
        )
    
    @task
    def aprimorar_questao(self) -> Task:
        """
        Tarefa de aprimoramento da questão para torná-la mais desafiadora e relevante.
        """
        return Task(
            config=self.tasks_config['aprimorar_questao'],
            agent=self.especialista(),
            context=[self.elaborar_questao()],
            output_pydantic=QuestaoParcialGerada
        )
    
    # ===================================================================================================== #
    #                                       CONFIGURAÇÃO DO CREW                                           #
    # ===================================================================================================== #
    
    @crew
    def crew(self) -> Crew:
        """
        Cria e retorna a crew para geração da questão jurídica.
        """
        return Crew(
            agents=self.agents,  # Criados automaticamente pelo decorador @agent
            tasks=self.tasks,    # Criados automaticamente pelo decorador @task
            verbose=True,        # Corrigido para booleano
            process=Process.sequential,
        ) 