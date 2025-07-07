# Imports padrão
import json
from datetime import datetime
from typing import Optional

# Imports de terceiros
from crewai.flow import Flow, listen, start

# Imports locais
from ..constants import MATERIAS, MATERIAS_OPCOES
from ..crews.answer_crew.answer_crew import AnswerCrew
from ..crews.question_crew.question_crew import QuestionCrew
from ..formatador_deterministico import formatar_questao_juridica_deterministicamente
from ..gerador_quesitos_llm import gerar_quesitos_via_llm
from ..logging import FlowLogger
from ..utils.error_handler import (
    ErrorHandler, ErrorContext, ErrorCategory, ErrorSeverity,
    error_handler_decorator, LLMAPIError, DataProcessingError
)

class QuestaoFlow(Flow):
    """
    Flow principal para geração de questões jurídicas.
    
    Coordena a execução sequencial das crews e mantém o estado
    consistente durante todo o processo.
    """
    
    def __init__(self, logger: Optional[FlowLogger] = None):
        """
        Inicializa o flow.
        
        Args:
            logger: Logger para rastreamento (criado automaticamente se não fornecido)
        """
        super().__init__()
        self.logger = logger or FlowLogger()
        self.error_handler = ErrorHandler(self.logger)
        
        # Configurar contexto específico do flow
        self.logger.set_context(
            component="QuestaoFlow",
            operation="initialization"
        )
        
        self.logger.info("QuestaoFlow inicializado com sistema de tratamento de erros")
        
    @start()
    @error_handler_decorator(
        category=ErrorCategory.BUSINESS_LOGIC,
        severity=ErrorSeverity.HIGH,
        suppress=False
    )
    def inicializar_fluxo(self):
        """
        Inicializa o fluxo extraindo disciplina e id_materia do estado.
        
        Configura o estado inicial e valida os parâmetros de entrada
        necessários para a execução das crews.
        """
        # Extrair dados do estado de forma compatível
        disciplina = self._get_state_value("disciplina", "")
        id_materia = self._get_state_value("id_materia", "")
        
        self.logger.set_context(
            operation="inicializar_fluxo",
            disciplina=disciplina
        )
        
        try:
            # Validar e configurar disciplina
            disciplina_validada = self._validar_disciplina(disciplina)
            id_materia_validado = MATERIAS.get(disciplina_validada, id_materia)
            
            # Atualizar estado de forma compatível
            if hasattr(self.state, 'get'):
                # Estado como dicionário
                self.state["disciplina"] = disciplina_validada
                self.state["id_materia"] = id_materia_validado
                self.state["question_output"] = None
                self.state["answer_output"] = None
                self.state["quesitos_especificos"] = None
                self.state["formatter_output"] = None
            else:
                # Estado como objeto
                setattr(self.state, "disciplina", disciplina_validada)
                setattr(self.state, "id_materia", id_materia_validado)
                setattr(self.state, "question_output", None)
                setattr(self.state, "answer_output", None)
                setattr(self.state, "quesitos_especificos", None)
                setattr(self.state, "formatter_output", None)
            
            self.logger.info(f"Fluxo inicializado para disciplina: {disciplina_validada}")
            
            return disciplina_validada
            
        except Exception as e:
            error_context = ErrorContext(
                function_name="inicializar_fluxo",
                input_data={"disciplina": disciplina, "id_materia": id_materia},
                system_state={"flow_step": "initialization"}
            )
            
            self.error_handler.handle_error(e, error_context, suppress=False)
            raise
    
    @listen(inicializar_fluxo)
    @error_handler_decorator(
        category=ErrorCategory.LLM_API,
        severity=ErrorSeverity.HIGH,
        suppress=False
    )
    def gerar_questao_base(self, disciplina):
        """
        Executa a Question Crew para gerar a base da questão.
        
        Produz texto de apoio, perguntas e contexto inicial
        necessário para as próximas etapas.
        """
        # Obter valores do estado
        disciplina_state = self._get_state_value("disciplina", disciplina)
        id_materia_state = self._get_state_value("id_materia", "")
        
        self.logger.set_context(
            operation="gerar_questao_base",
            disciplina=disciplina_state
        )
        
        try:
            # Instanciar e executar Question Crew
            question_crew = QuestionCrew()
            
            crew_inputs = {
                "disciplina": disciplina_state,
                "id_materia": id_materia_state
            }
            
            self.logger.log_step_start("question_crew", disciplina=disciplina_state)
            self.logger.info(f"Executando Question Crew com inputs: {crew_inputs}")
            
            result = question_crew.crew().kickoff(inputs=crew_inputs)
            
            # Processar resultado
            question_output = self._processar_resultado_question_crew(result)
            
            # Salvar no estado
            self._set_state_value("question_output", question_output)
            
            self.logger.log_step_end("question_crew")
            self.logger.info("Question Crew executada com sucesso")
            
            return question_output
            
        except Exception as e:
            error_context = ErrorContext(
                function_name="gerar_questao_base",
                input_data={"disciplina": disciplina_state, "id_materia": id_materia_state},
                system_state={"flow_step": "question_crew", "crew_type": "question"}
            )
            
            # Categorizar erro específico da crew
            if "api" in str(e).lower() or "openai" in str(e).lower():
                raise LLMAPIError(f"Erro na Question Crew API: {str(e)}", api_provider="openai")
            elif "crew" in str(e).lower() or "agent" in str(e).lower():
                raise DataProcessingError(f"Erro na execução da Question Crew: {str(e)}", data_type="crew_execution")
            
            self.error_handler.handle_error(e, error_context, suppress=False)
            raise
    
    @listen(gerar_questao_base)
    @error_handler_decorator(
        category=ErrorCategory.LLM_API,
        severity=ErrorSeverity.HIGH,
        suppress=False
    )
    def gerar_respostas_avaliacao(self, question_output):
        """
        Executa a Answer Crew para gerar respostas padrão e critérios de avaliação.
        
        Recebe o output da Question Crew e produz o padrão de resposta
        e os critérios de avaliação para a questão.
        """
        self.logger.set_context(
            operation="gerar_respostas_avaliacao"
        )
        
        try:
        # Obter valores do estado
            disciplina = self._get_state_value("disciplina", "")
            id_materia = self._get_state_value("id_materia", "")
        
            # Instanciar e executar Answer Crew
            answer_crew = AnswerCrew()
            
            # Converter question_output para dict para compatibilidade com CrewAI
            question_output_dict = {}
            if question_output and hasattr(question_output, 'model_dump'):
                # Usar mode='json' para serializar datetime automaticamente
                question_output_dict = question_output.model_dump(mode='json')
            elif question_output and hasattr(question_output, '__dict__'):
                question_output_dict = question_output.__dict__
                # Converter datetime manualmente se necessário
                for key, value in question_output_dict.items():
                    if hasattr(value, 'isoformat'):  # É datetime
                        question_output_dict[key] = value.isoformat()
            elif isinstance(question_output, dict):
                question_output_dict = question_output
            
            crew_inputs = {
                "disciplina": disciplina,
                "id_materia": id_materia,
                "question_crew_output": question_output_dict
            }
            
            self.logger.log_step_start("answer_crew", disciplina=disciplina)
            self.logger.info(f"Executando Answer Crew com inputs preparados")
            
            result = answer_crew.crew().kickoff(inputs=crew_inputs)
            
            # Processar resultado
            answer_output = self._processar_resultado_answer_crew(result)
            
            # Salvar no estado
            self._set_state_value("answer_output", answer_output)
            
            self.logger.log_step_end("answer_crew")
            self.logger.info("Answer Crew executada com sucesso")
            
            return answer_output
            
        except Exception as e:
            error_context = ErrorContext(
                function_name="gerar_respostas_avaliacao",
                input_data={"question_output_present": question_output is not None},
                system_state={"flow_step": "answer_crew", "crew_type": "answer"}
            )
            
            # Categorizar erro específico da crew
            if "api" in str(e).lower() or "openai" in str(e).lower():
                raise LLMAPIError(f"Erro na Answer Crew API: {str(e)}", api_provider="openai")
            elif "crew" in str(e).lower() or "agent" in str(e).lower():
                raise DataProcessingError(f"Erro na execução da Answer Crew: {str(e)}", data_type="crew_execution")
            
            self.error_handler.handle_error(e, error_context, suppress=False)
            raise
    
    @listen(gerar_respostas_avaliacao)
    @error_handler_decorator(
        category=ErrorCategory.LLM_API,
        severity=ErrorSeverity.MEDIUM,
        suppress=False
    )
    def gerar_quesitos_especificos(self, answer_output):
        """
        Gera quesitos específicos da disciplina via LLM.
        
        Utiliza o contexto das crews anteriores para gerar quesitos
        customizados para a disciplina específica.
        """
        self.logger.set_context(
            operation="gerar_quesitos_especificos"
        )
        
        try:
            # Obter contexto do estado
            disciplina = self._get_state_value("disciplina", "")
            question_output = self._get_state_value("question_output", None)
            
            self.logger.log_step_start("quesitos_especificos", disciplina=disciplina)
            self.logger.info("Gerando quesitos específicos via LLM")
            
            # Extrair dados do question_output para o LLM
            perguntas = []
            texto_apoio = None
            
            if question_output:
                if hasattr(question_output, 'perguntas'):
                    perguntas = question_output.perguntas
                elif isinstance(question_output, dict):
                    perguntas = question_output.get('perguntas', [])
                
                if hasattr(question_output, 'texto_apoio'):
                    texto_apoio = question_output.texto_apoio
                elif isinstance(question_output, dict):
                    texto_apoio = question_output.get('texto_apoio')
            
            # Garantir que temos pelo menos uma pergunta
            if not perguntas:
                perguntas = ["Discorra sobre os principais aspectos da matéria, demonstrando conhecimento teórico e aplicação prática."]
            
            # Gerar quesitos via LLM
            quesitos_especificos = gerar_quesitos_via_llm(
                perguntas=perguntas,
                disciplina=disciplina,
                texto_apoio=texto_apoio,
                logger=self.logger
            )
            
            # Salvar no estado
            self._set_state_value("quesitos_especificos", quesitos_especificos)
            
            self.logger.log_step_end("quesitos_especificos")
            self.logger.info(f"Gerados {len(quesitos_especificos) if quesitos_especificos else 0} quesitos específicos")
            
            return quesitos_especificos
            
        except Exception as e:
            error_context = ErrorContext(
                function_name="gerar_quesitos_especificos",
                input_data={"disciplina": disciplina, "answer_output_present": answer_output is not None},
                system_state={"flow_step": "quesitos_llm"}
            )
            
            # Categorizar erro específico
            if "api" in str(e).lower() or "openai" in str(e).lower():
                raise LLMAPIError(f"Erro na geração de quesitos via LLM: {str(e)}", api_provider="openai")
            
            self.error_handler.handle_error(e, error_context, suppress=False)
            raise

    @listen(gerar_quesitos_especificos)
    @error_handler_decorator(
        category=ErrorCategory.DATA_PROCESSING,
        severity=ErrorSeverity.HIGH,
        suppress=False
    )
    def formatar_questao_final(self, quesitos_especificos):
        """
        Formata a questão final usando formatação determinística.
        
        Combina todos os outputs das etapas anteriores em uma QuestaoJuridica
        estruturada e validada.
        """
        self.logger.set_context(
            operation="formatar_questao_final"
        )
        
        try:
            # Obter todos os dados do estado
            disciplina = self._get_state_value("disciplina", "")
            id_materia = self._get_state_value("id_materia", "")
            question_output = self._get_state_value("question_output", None)
            answer_output = self._get_state_value("answer_output", None)
            
            self.logger.log_step_start("formatacao_final", disciplina=disciplina)
            self.logger.info("Formatando questão final determinística")
            
            # Formatação determinística
            questao_final = formatar_questao_juridica_deterministicamente(
                question_output=question_output,
                answer_output=answer_output,
                quesitos_especificos=quesitos_especificos,
                disciplina=disciplina,
                id_materia=id_materia
            )
            
            # Salvar no estado
            self._set_state_value("formatter_output", questao_final)
            
            self.logger.log_step_end("formatacao_final")
            self.logger.info("Questão final formatada com sucesso")
            
            return questao_final
            
        except Exception as e:
            error_context = ErrorContext(
                function_name="formatar_questao_final",
                input_data={
                    "disciplina": disciplina,
                    "quesitos_count": len(quesitos_especificos) if quesitos_especificos else 0
                },
                system_state={"flow_step": "formatacao_final"}
            )
            
            self.logger.log_step_error("formatacao_final", e)
            
            # Tentar criar uma questão de fallback
            try:
                fallback_questao = self._create_questao_juridica_fallback()
                self._set_state_value("formatter_output", fallback_questao)
                
                self.logger.warning("Usando questão de fallback devido a erro na formatação")
                return fallback_questao
                
            except Exception as fallback_error:
                # Se até o fallback falhar, propagar erro original
                error_context.system_state["fallback_failed"] = True
                self.error_handler.handle_error(e, error_context, suppress=False)
                raise

    # ===================================================================================================== #
    #                                         MÉTODOS AUXILIARES                                            #
    # ===================================================================================================== #
    
    def _get_state_value(self, key: str, default=None):
        """Obtém valor do estado de forma compatível."""
        if hasattr(self.state, 'get'):
            return self.state.get(key, default)
        else:
            return getattr(self.state, key, default)
    
    def _set_state_value(self, key: str, value):
        """Define valor no estado de forma compatível."""
        if hasattr(self.state, 'get'):
            self.state[key] = value
        else:
            setattr(self.state, key, value)
    
    def _validar_disciplina(self, disciplina: str) -> str:
        """
        Valida e normaliza o nome da disciplina.
        
        Args:
            disciplina: Nome da disciplina a validar
            
        Returns:
            Nome da disciplina validado
            
        Raises:
            ValueError: Se a disciplina não for válida
        """
        if not disciplina or not isinstance(disciplina, str):
            raise ValueError("Disciplina deve ser uma string não vazia")
        
        disciplina = disciplina.strip()
        
        # Verificar se a disciplina está na lista de opções válidas
        if disciplina in MATERIAS_OPCOES:
            return disciplina
        
        # Tentar encontrar correspondência parcial
        disciplina_lower = disciplina.lower()
        for opcao in MATERIAS_OPCOES:
            if disciplina_lower in opcao.lower() or opcao.lower() in disciplina_lower:
                self.logger.info(f"Disciplina '{disciplina}' mapeada para '{opcao}'")
                return opcao
        
        # Se não encontrar, usar a primeira opção como fallback
        fallback = MATERIAS_OPCOES[0]
        self.logger.warning(f"Disciplina '{disciplina}' não reconhecida. Usando '{fallback}' como fallback")
        return fallback
    
    def _processar_resultado_question_crew(self, result):
        """
        Processa o resultado da Question Crew para extrair dados estruturados.
        
        Args:
            result: Resultado bruto da execução da crew
            
        Returns:
            QuestionCrewOutput processado
        """
        try:
            # Importar o modelo correto
            from ..models.crew_outputs import QuestionCrewOutput
            
            # Verificar se o resultado já é um modelo Pydantic
            if isinstance(result, QuestionCrewOutput):
                return result
            
            # Tentar extrair dados do resultado bruto
            if hasattr(result, 'raw'):
                raw_text = result.raw
            else:
                raw_text = str(result)
            
            # Tentar extrair JSON do texto
            json_data = self._extrair_json_de_texto(raw_text)
            
            if json_data:
                # Garantir campos obrigatórios
                default_data = {
                    "id_materia": json_data.get("id_materia", ""),
                    "disciplina": json_data.get("disciplina", "Direito Civil"),
                    "texto_apoio": json_data.get("texto_apoio", "Texto de apoio não disponível"),
                    "tipo_texto_apoio": json_data.get("tipo_texto_apoio", "situação hipotética"),
                    "perguntas": json_data.get("perguntas", ["Pergunta não disponível"]),
                    "topicos_avaliacao": json_data.get("topicos_avaliacao", [])
                }
                
                return QuestionCrewOutput.model_validate(default_data)
            else:
                self.logger.warning("Não foi possível extrair JSON válido da Question Crew")
                # Retornar instância padrão
                return QuestionCrewOutput(
                    id_materia="",
                    disciplina="Direito Civil",
                    texto_apoio="Texto de apoio gerado automaticamente",
                    tipo_texto_apoio="situação hipotética",
                    perguntas=["Discorra sobre os principais aspectos da matéria"]
                )
                
        except Exception as e:
            self.logger.error(f"Erro ao processar resultado da Question Crew: {str(e)}")
            raise
    
    def _processar_resultado_answer_crew(self, result):
        """
        Processa o resultado da Answer Crew para extrair dados estruturados.
        
        Args:
            result: Resultado bruto da execução da crew
            
        Returns:
            AnswerCrewOutput processado
        """
        try:
            # Importar o modelo correto
            from ..models.crew_outputs import AnswerCrewOutput
            
            # Similar à Question Crew
            if hasattr(result, 'raw'):
                raw_text = result.raw
            else:
                raw_text = str(result)
            
            json_data = self._extrair_json_de_texto(raw_text)
            
            if json_data:
                # Garantir campos obrigatórios
                default_data = {
                    "padrao_resposta_geral": json_data.get("padrao_resposta_geral", "Padrão de resposta geral")
                }
                
                return AnswerCrewOutput.model_validate(default_data)
            else:
                self.logger.warning("Não foi possível extrair JSON válido da Answer Crew")
                # Retornar instância padrão
                return AnswerCrewOutput(
                    padrao_resposta_geral="Padrão de resposta não disponível"
                )
                
        except Exception as e:
            self.logger.error(f"Erro ao processar resultado da Answer Crew: {str(e)}")
            raise

    def _create_questao_juridica_fallback(self):
        """
        Cria uma questão jurídica de fallback em caso de erro completo.
            
        Returns:
            QuestaoJuridica básica e funcional
        """
        from ..models.final_output import QuestaoJuridica
        from ..quesitos_constantes import obter_quesitos_fixos, gerar_id_deterministico
        from ..models.base import TopicoAvaliacao
        from datetime import datetime
        
        disciplina = self._get_state_value("disciplina", "Direito Civil")
        timestamp = datetime.now()
        
        return QuestaoJuridica(
            id_questao=gerar_id_deterministico(disciplina, timestamp),
            disciplina=disciplina,
            id_materia=self._get_state_value("id_materia", ""),
            texto_apoio="Situação hipotética para avaliação oral da disciplina.",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Discorra sobre os principais aspectos da matéria."],
            padrao_resposta_geral="Resposta deve abordar os conceitos fundamentais da disciplina.",
            quesitos_fixos=obter_quesitos_fixos(),
            quesitos_especificos=[],
            topicos_avaliacao=[],
            data_geracao=timestamp,
            versao_sistema="1.0.0",
            validacao_estrutural=True
        )
    
    def _extrair_json_de_texto(self, texto: str):
        """
        Extrai dados JSON de um texto que pode conter outros elementos.
        
        Args:
            texto: Texto contendo JSON
            
        Returns:
            Dicionário extraído ou None
        """
        if not texto:
            return None
        
        try:
            # Tentar parse direto primeiro
            return json.loads(texto.strip())
        except json.JSONDecodeError:
            # Procurar por JSON entre chaves
            import re
            
            # Padrão para encontrar JSON entre chaves
            json_pattern = r'\{.*?\}'
            matches = re.findall(json_pattern, texto, re.DOTALL)
        
        for match in matches:
            try:
                return json.loads(match)
            except json.JSONDecodeError:
                continue
        
            # Se não encontrar JSON válido, tentar extrair campos específicos
            data = {}
            
            # Extrair disciplina
            disciplina_match = re.search(r'"disciplina":\s*"([^"]*)"', texto)
            if disciplina_match:
                data["disciplina"] = disciplina_match.group(1)
            
            # Extrair texto de apoio
            texto_apoio_match = re.search(r'"texto_apoio":\s*"([^"]*)"', texto)
            if texto_apoio_match:
                data["texto_apoio"] = texto_apoio_match.group(1)
            
            # Se encontrou pelo menos alguns campos, retornar
            return data if data else None
    
    def _create_dummy_question_output(self):
        """Cria um output dummy da Question Crew."""
        class DummyQuestionOutput:
            def __init__(self):
                self.disciplina = "Direito Civil"
                self.texto_apoio = "Texto de apoio não disponível"
                self.tipo_texto_apoio = "situação hipotética"
                self.perguntas = ["Pergunta não disponível"]
                self.topicos_avaliacao = []
                
            def model_dump(self):
                return {
                    "disciplina": self.disciplina,
                    "texto_apoio": self.texto_apoio,
                    "tipo_texto_apoio": self.tipo_texto_apoio,
                    "perguntas": self.perguntas,
                    "topicos_avaliacao": self.topicos_avaliacao
                }
        
        return DummyQuestionOutput()
    
    def _create_dummy_answer_output(self):
        """Cria um output dummy da Answer Crew."""
        class DummyAnswerOutput:
            def __init__(self):
                self.padrao_resposta_geral = "Padrão de resposta não disponível"
                
            def model_dump(self):
                return {

                    "padrao_resposta_geral": self.padrao_resposta_geral
                }
        
        return DummyAnswerOutput()