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
        
    @start()
    def inicializar_fluxo(self):
        """
        Inicializa o fluxo e identifica a matéria.
        
        Ponto de entrada do flow que configura o estado inicial
        e identifica a disciplina jurídica a ser trabalhada.
        """
        # Acessar dados do state usando getattr() para compatibilidade
        # O state pode ser StateWithId (objeto) ou dict dependendo da versão do CrewAI
        if hasattr(self.state, 'get'):
            # Estado como dicionário
            disciplina = self.state.get("disciplina", "Direito Civil")
            id_materia = self.state.get("id_materia", "")
        else:
            # Estado como objeto (StateWithId)
            disciplina = getattr(self.state, "disciplina", "Direito Civil")
            id_materia = getattr(self.state, "id_materia", "")
        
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
            error_msg = f"Erro na inicialização: {str(e)}"
            self.logger.error(error_msg)
            raise
    
    @listen(inicializar_fluxo)
    def gerar_questao_base(self, disciplina):
        """
        Executa a Question Crew para gerar a base da questão.
        
        Produz texto de apoio, perguntas e contexto inicial
        necessário para as próximas etapas.
        """
        # Obter valores do estado
        disciplina_state = self._get_state_value("disciplina", disciplina)
        id_materia_state = self._get_state_value("id_materia", "")
        
        try:
            # Instanciar e executar Question Crew
            question_crew = QuestionCrew()
            
            crew_inputs = {
                "disciplina": disciplina_state,
                "id_materia": id_materia_state
            }
            
            self.logger.info(f"Executando Question Crew com inputs: {crew_inputs}")
            result = question_crew.crew().kickoff(inputs=crew_inputs)
            
            # Processar resultado
            question_output = self._processar_resultado_question_crew(result)
            
            # Salvar no estado
            self._set_state_value("question_output", question_output)
            
            self.logger.info("Question Crew executada com sucesso")
            
            return question_output
            
        except Exception as e:
            error_msg = f"Erro na Question Crew: {str(e)}"
            self.logger.error(error_msg)
            raise
    
    @listen(gerar_questao_base)
    def gerar_respostas(self, question_output):
        """
        Executa a Answer Crew para gerar padrões de resposta.
        
        Recebe o output da Question Crew e produz respostas
        detalhadas para cada pergunta formulada.
        """
        if not question_output:
            raise ValueError("Output da Question Crew não encontrado")
        
        # Obter valores do estado
        disciplina_state = self._get_state_value("disciplina", "Direito Civil")
        id_materia_state = self._get_state_value("id_materia", "")
        
        try:
            # Instanciar e executar Answer Crew
            answer_crew = AnswerCrew()
            
            # Preparar dados para a Answer Crew
            if question_output and hasattr(question_output, 'model_dump'):
                # Usar model_dump com serialização para lidar com datetime
                question_data = question_output.model_dump(mode='json')
            else:
                # Fallback para dados básicos
                question_data = {
                    "disciplina": "Direito Civil",
                    "texto_apoio": "Texto de apoio não disponível",
                    "perguntas": ["Pergunta não disponível"]
                }
            
            crew_inputs = {
                "question_data": question_data,
                "disciplina": self._get_state_value("disciplina", "Direito Civil"),
                "id_materia": self._get_state_value("id_materia", "")
            }
            
            self.logger.info("Executando Answer Crew")
            result = answer_crew.crew().kickoff(inputs=crew_inputs)
            
            # Processar resultado
            answer_output = self._processar_resultado_answer_crew(result)
            
            # Salvar no estado
            self._set_state_value("answer_output", answer_output)
            
            self.logger.info("Answer Crew executada com sucesso")
            
            return answer_output
            
        except Exception as e:
            error_msg = f"Erro na Answer Crew: {str(e)}"
            self.logger.error(error_msg)
            raise
    
    @listen(gerar_respostas)
    def gerar_quesitos_especificos(self, answer_output):
        """
        Executa geração de quesitos específicos via LLM.
        
        Analisa as perguntas geradas e cria quesitos de avaliação
        específicos e contextualizados usando LLM.
        """
        try:
            # Obter dados necessários do estado
            question_output = self._get_state_value("question_output", None)
            disciplina = self._get_state_value("disciplina", "Direito Civil")
            
            # Verificar se temos dados necessários
            if not question_output:
                self.logger.warning("Question output não encontrado, usando dados dummy")
                perguntas = ["Pergunta genérica sobre a matéria"]
                texto_apoio = None
            else:
                # Extrair perguntas do question_output
                if hasattr(question_output, 'perguntas') and question_output.perguntas:
                    perguntas = question_output.perguntas
                else:
                    perguntas = ["Pergunta genérica sobre a matéria"]
                
                # Extrair texto de apoio se disponível
                if hasattr(question_output, 'texto_apoio'):
                    texto_apoio = question_output.texto_apoio
                else:
                    texto_apoio = None
            
            self.logger.info(f"Gerando quesitos específicos para {len(perguntas)} perguntas")
            
            # Gerar quesitos via LLM
            quesitos_especificos = gerar_quesitos_via_llm(
                perguntas=perguntas,
                disciplina=disciplina,
                texto_apoio=texto_apoio,
                logger=self.logger
            )
            
            # Salvar no estado
            self._set_state_value("quesitos_especificos", quesitos_especificos)
            
            self.logger.info(f"Gerados {len(quesitos_especificos)} quesitos específicos via LLM")
            
            return quesitos_especificos
            
        except Exception as e:
            error_msg = f"Erro na geração de quesitos específicos: {str(e)}"
            self.logger.error(error_msg)
            # Em caso de erro, continuar com lista vazia (só quesitos fixos)
            quesitos_especificos = []
            self._set_state_value("quesitos_especificos", quesitos_especificos)
            return quesitos_especificos
    
    @listen(gerar_quesitos_especificos)
    def formatar_questao_final(self, quesitos_especificos):
        """
        Executa formatação determinística final.
        
        Combina todos os outputs anteriores usando formatação 100% determinística
        sem LLM adicional, garantindo consistência.
        """
        try:
            # Obter dados necessários do estado
            question_output = self._get_state_value("question_output", None)
            answer_output = self._get_state_value("answer_output", None)
            disciplina = self._get_state_value("disciplina", "Direito Civil")
            id_materia = self._get_state_value("id_materia", "")
            
            # Verificar se temos os outputs necessários
            if not question_output:
                self.logger.warning("Question output não encontrado no estado")
                # Criar um output dummy para continuar
                question_output = self._create_dummy_question_output()
            
            if not answer_output:
                self.logger.warning("Answer output não fornecido")
                # Criar um output dummy para continuar
                answer_output = self._create_dummy_answer_output()
            
            # Executar formatação determinística (substitui FormatterCrew)
            self.logger.info("Executando formatação determinística")
            
            formatter_output = formatar_questao_juridica_deterministicamente(
                question_output=question_output,
                answer_output=answer_output,
                quesitos_especificos=quesitos_especificos,
                disciplina=disciplina,
                id_materia=id_materia
            )
            
            # Salvar no estado
            self._set_state_value("formatter_output", formatter_output)
            
            self.logger.info("Formatação determinística executada com sucesso")
            
            return formatter_output
            
        except Exception as e:
            error_msg = f"Erro na formatação final: {str(e)}"
            self.logger.error(error_msg)
            # Criar uma questão de fallback mínima
            fallback_questao = self._create_questao_juridica_fallback()
            self._set_state_value("formatter_output", fallback_questao)
            return fallback_questao
    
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
                    "question_crew_id": "quest_" + str(hash(str(json_data)) % 10000),
                    "padrao_resposta_geral": json_data.get("padrao_resposta_geral", "Padrão de resposta geral")
                }
                
                return AnswerCrewOutput.model_validate(default_data)
            else:
                self.logger.warning("Não foi possível extrair JSON válido da Answer Crew")
                # Retornar instância padrão
                return AnswerCrewOutput(
                    question_crew_id="quest_default",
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
                self.question_crew_id = "dummy_question"
                self.padrao_resposta_geral = "Padrão de resposta não disponível"
                
            def model_dump(self):
                return {
                    "question_crew_id": self.question_crew_id,
                    "padrao_resposta_geral": self.padrao_resposta_geral
                }
        
        return DummyAnswerOutput() 