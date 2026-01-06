# Imports padrão
import json
import traceback
from datetime import datetime
from typing import Optional

# Imports de terceiros
from crewai.flow import Flow, listen, start

# Imports locais
from ..config import MATERIAS, MATERIAS_OPCOES
from ..crews.answer_crew.answer_crew import AnswerCrew
from ..crews.question_crew.question_crew import QuestionCrew
from ..formatador_deterministico import formatar_questao_juridica_deterministicamente
from ..gerador_quesitos_llm import gerar_quesitos_via_llm
from ..log_utils.flow_logger import FlowLogger
from ..models.crew_outputs import QuestionCrewOutput, AnswerCrewOutput
from ..models.error_flags import (
    ErrorSeverity,
    ErrorSource,
    ExecutionFlags,
    FlowExecutionContext
)
from ..utils.crew_utils import extrair_resultado_crew, validar_output_crew
from ..utils.context_extractor import (
    extrair_contexto_juridico,
    formatar_contexto_para_prompt,
    ContextoExtraido
)
from ..utils.coherence_validator import (
    validar_coerencia,
    gerar_alerta_desconexao
)
from ..tools import set_tool_context, clear_tool_context


class QuestaoFlow(Flow):
    """
    Flow simplificado para geração de questões jurídicas.
    
    RESILIÊNCIA: Este fluxo é projetado para continuar mesmo quando
    ferramentas falham. Erros são registrados nas flags de execução
    e incluídos no JSON final para debug.
    
    CONTEXTO: O fluxo extrai automaticamente temas e palavras-chave
    do texto de apoio para garantir que as buscas sejam contextualizadas.
    """
    
    def __init__(self, logger: Optional[FlowLogger] = None):
        super().__init__()
        self.logger = logger or FlowLogger()
        
        # Resetar contexto de execução para nova execução
        FlowExecutionContext.reset()
        self.execution_context = FlowExecutionContext.get_instance()
        
        # Limpar contexto das ferramentas
        clear_tool_context()
        
        self.logger.info("QuestaoFlow inicializado com sistema de flags de erro e contexto")
        
    @start()
    def inicializar_fluxo(self):
        """Inicializa o fluxo com disciplina do estado."""
        disciplina = self._get_state_value("disciplina", "")
        id_materia = self._get_state_value("id_materia", "")
        
        # Validação simples da disciplina
        if disciplina not in MATERIAS_OPCOES:
            disciplina = MATERIAS_OPCOES[0]  # Usar primeira opção como fallback
            
        id_materia = MATERIAS.get(disciplina, id_materia)
        
        # Atualizar estado
        self._set_state_value("disciplina", disciplina)
        self._set_state_value("id_materia", id_materia)
        
        self.logger.info(f"Fluxo inicializado para: {disciplina}")
        return disciplina
    
    @listen(inicializar_fluxo)
    def gerar_questao_base(self, disciplina):
        """Executa a Question Crew para gerar elementos base da questão."""
        disciplina_state = self._get_state_value("disciplina", disciplina)
        id_materia_state = self._get_state_value("id_materia", "")
        flags = self.execution_context.get_flags()
        
        try:
            # Executar Question Crew
            question_crew = QuestionCrew()
            crew_inputs = {
                "disciplina": disciplina_state,
                "id_materia": id_materia_state
            }
            
            self.logger.info("Executando Question Crew...")
            result = question_crew.crew().kickoff(inputs=crew_inputs)
            
            # Processar resultado usando utilitário
            question_output = extrair_resultado_crew(
                result, 
                QuestionCrewOutput, 
                self.logger
            )
            
            # Fallback se extração falhar
            if not question_output or not validar_output_crew(
                question_output, 
                ['disciplina', 'texto_apoio', 'perguntas'],
                self.logger
            ):
                self.logger.warning("Usando fallback para Question Crew")
                flags.add_warning("Question Crew usou fallback - output não estruturado")
                question_output = self._create_simple_question_output()
            
        except Exception as e:
            error_msg = str(e)
            error_details = traceback.format_exc()
            
            self.logger.error(f"Erro na Question Crew: {error_msg}")
            flags.add_error(
                source=ErrorSource.QUESTION_CREW,
                message=f"Erro ao executar Question Crew: {error_msg}",
                severity=ErrorSeverity.ERROR,
                details=error_details
            )
            
            # Usar fallback
            question_output = self._create_simple_question_output()
        
        self._set_state_value("question_output", question_output)
        self.logger.info("Question Crew concluída")
        return question_output
    
    @listen(gerar_questao_base)
    def extrair_contexto_para_busca(self, question_output):
        """
        Extrai contexto jurídico do texto de apoio para contextualizar buscas.
        
        FASE CRÍTICA: Este passo garante que a Answer Crew faça buscas
        relacionadas ao tema do texto de apoio, não buscas genéricas.
        """
        disciplina = self._get_state_value("disciplina", "")
        flags = self.execution_context.get_flags()
        
        try:
            # Extrair texto de apoio e perguntas
            texto_apoio = getattr(question_output, 'texto_apoio', '') or ''
            perguntas = getattr(question_output, 'perguntas', []) or []
            
            if not texto_apoio:
                flags.add_warning("Texto de apoio vazio - contexto não extraído")
                contexto = ContextoExtraido()
            else:
                # Extrair contexto jurídico
                self.logger.info("Extraindo contexto jurídico do texto de apoio...")
                contexto = extrair_contexto_juridico(
                    texto_apoio=texto_apoio,
                    perguntas=perguntas,
                    disciplina=disciplina
                )
                
                self.logger.info(f"Temas identificados: {contexto.temas_principais}")
                self.logger.info(f"Palavras-chave: {contexto.palavras_chave}")
                self.logger.info(f"Institutos jurídicos: {contexto.institutos_juridicos}")
            
            # Configurar contexto para as ferramentas
            contexto_dict = contexto.to_dict()
            # Adicionar disciplina ao contexto para filtro automático nas tools
            contexto_dict["disciplina_atual"] = disciplina
            set_tool_context(contexto_dict)
            
            # Salvar no estado
            self._set_state_value("contexto_extraido", contexto_dict)
            
        except Exception as e:
            error_msg = str(e)
            self.logger.warning(f"Erro ao extrair contexto: {error_msg}")
            flags.add_warning(f"Contexto não extraído: {error_msg}")
            
            # Contexto vazio como fallback
            contexto = ContextoExtraido()
            contexto_dict = contexto.to_dict()
            # Adicionar disciplina ao contexto mesmo no fallback
            contexto_dict["disciplina_atual"] = disciplina
            set_tool_context(contexto_dict)
            self._set_state_value("contexto_extraido", contexto_dict)
        
        return contexto
    
    @listen(extrair_contexto_para_busca)
    def gerar_respostas_avaliacao(self, contexto):
        """Executa a Answer Crew para gerar padrões de resposta."""
        disciplina = self._get_state_value("disciplina", "")
        id_materia = self._get_state_value("id_materia", "")
        question_output = self._get_state_value("question_output", None)
        contexto_extraido = self._get_state_value("contexto_extraido", {})
        flags = self.execution_context.get_flags()
        
        try:
            # Executar Answer Crew
            answer_crew = AnswerCrew()
            question_output_dict = self._convert_to_dict(question_output)
            
            # CRÍTICO: Formatar perguntas como string para interpolação do prompt
            perguntas_formatadas = self._formatar_perguntas(question_output_dict.get('perguntas', []))
            question_output_dict['perguntas_formatadas'] = perguntas_formatadas
            
            # CRÍTICO: Formatar contexto extraído com valores padrão
            contexto_formatado = self._formatar_contexto_extraido(contexto_extraido)
            
            # Incluir contexto extraído nos inputs
            crew_inputs = {
                "disciplina": disciplina,
                "id_materia": id_materia,
                "question_crew_output": question_output_dict,
                "contexto_extraido": contexto_formatado
            }
            
            # DEBUG: Log dos dados passados
            self.logger.info("=== DADOS PASSADOS PARA ANSWER CREW ===")
            self.logger.info(f"Disciplina: {disciplina}")
            self.logger.info(f"Texto de apoio: {question_output_dict.get('texto_apoio', 'N/A')[:100]}...")
            self.logger.info(f"Perguntas: {question_output_dict.get('perguntas', [])}")
            self.logger.info(f"Temas: {contexto_formatado.get('temas_principais', [])}")
            self.logger.info(f"Palavras-chave: {contexto_formatado.get('palavras_chave', [])}")
            self.logger.info(f"Query RAG sugerida: {contexto_formatado.get('query_sugerida_rag', 'N/A')}")
            self.logger.info("========================================")
            
            result = answer_crew.crew().kickoff(inputs=crew_inputs)
            
            # Processar resultado usando utilitário
            answer_output = extrair_resultado_crew(
                result, 
                AnswerCrewOutput, 
                self.logger
            )
            
            # Fallback se extração falhar
            if not answer_output or not validar_output_crew(
                answer_output, 
                ['padrao_resposta'], 
                self.logger
            ):
                self.logger.warning("Usando fallback para Answer Crew")
                flags.add_warning("Answer Crew usou fallback - output não estruturado")
                answer_output = self._create_simple_answer_output()
            
            # VALIDAÇÃO DE COERÊNCIA: Verificar se a resposta está conectada ao texto de apoio
            if answer_output and question_output:
                texto_apoio = getattr(question_output, 'texto_apoio', '')
                padrao_resposta = getattr(answer_output, 'padrao_resposta', '')
                
                if texto_apoio and padrao_resposta:
                    resultado_coerencia = validar_coerencia(texto_apoio, padrao_resposta)
                    
                    if not resultado_coerencia.is_coherent:
                        self.logger.warning("⚠️  ALERTA: Resposta pode estar desconectada do texto de apoio!")
                        self.logger.warning(f"Score de coerência: {resultado_coerencia.overlap_score:.0%}")
                        self.logger.warning(f"Temas do apoio: {resultado_coerencia.temas_apoio[:3]}")
                        self.logger.warning(f"Temas da resposta: {resultado_coerencia.temas_resposta[:3]}")
                        self.logger.warning(f"Sugestão: {resultado_coerencia.sugestao}")
                        
                        flags.add_warning(
                            f"⚠️ COERÊNCIA BAIXA ({resultado_coerencia.overlap_score:.0%}): {resultado_coerencia.sugestao}"
                        )
                        
                        # Também adicionar como erro para rastreamento
                        flags.add_error(
                            source=ErrorSource.ANSWER_CREW,
                            message=f"Resposta desconectada do texto de apoio (score: {resultado_coerencia.overlap_score:.0%})",
                            severity=ErrorSeverity.WARNING,
                            details=str(resultado_coerencia.to_dict())
                        )
                
        except Exception as e:
            error_msg = str(e)
            error_details = traceback.format_exc()
            
            self.logger.error(f"Erro na Answer Crew: {error_msg}")
            flags.add_error(
                source=ErrorSource.ANSWER_CREW,
                message=f"Erro ao executar Answer Crew: {error_msg}",
                severity=ErrorSeverity.ERROR,
                details=error_details
            )
            
            # Usar fallback
            answer_output = self._create_simple_answer_output()
        
        self._set_state_value("answer_output", answer_output)
        self.logger.info("Answer Crew concluída")
        return answer_output
    
    @listen(gerar_respostas_avaliacao)
    def gerar_quesitos_especificos(self, answer_output):
        """Gera quesitos específicos via LLM."""
        disciplina = self._get_state_value("disciplina", "")
        question_output = self._get_state_value("question_output", None)
        flags = self.execution_context.get_flags()
        
        # Extrair perguntas para o LLM
        perguntas = []
        texto_apoio = None
        
        if question_output:
            perguntas = getattr(question_output, 'perguntas', []) or []
            texto_apoio = getattr(question_output, 'texto_apoio', None)
        
        if not perguntas or len(perguntas) != 2:
            perguntas = [
                "Discorra sobre os principais aspectos da matéria.",
                "Analise a aplicação prática dos institutos jurídicos."
            ]
            flags.add_warning("Perguntas padrão utilizadas - perguntas originais inválidas")
        
        try:
            self.logger.info("Gerando quesitos específicos...")
            quesitos_especificos = gerar_quesitos_via_llm(
                perguntas=perguntas,
                disciplina=disciplina,
                texto_apoio=texto_apoio,
                logger=self.logger
            )
        except Exception as e:
            self.logger.error(f"Erro ao gerar quesitos: {e}")
            flags.add_warning(f"Quesitos específicos não gerados: {str(e)}")
            quesitos_especificos = []
        
        self._set_state_value("quesitos_especificos", quesitos_especificos)
        return quesitos_especificos
    
    @listen(gerar_quesitos_especificos)
    def formatar_questao_final(self, quesitos_especificos):
        """Formata a questão final usando formatação determinística."""
        disciplina = self._get_state_value("disciplina", "")
        id_materia = self._get_state_value("id_materia", "")
        question_output = self._get_state_value("question_output", None)
        answer_output = self._get_state_value("answer_output", None)
        flags = self.execution_context.get_flags()
        
        try:
            self.logger.info("Formatando questão final...")
            questao_final = formatar_questao_juridica_deterministicamente(
                question_output=question_output,
                answer_output=answer_output,
                quesitos_especificos=quesitos_especificos,
                disciplina=disciplina,
                id_materia=id_materia
            )
            
            # Adicionar flags de execução ao output final
            if questao_final:
                questao_final.set_execution_flags(flags)
                questao_final.tempo_geracao = self.execution_context.get_execution_time()
                
        except Exception as e:
            error_msg = str(e)
            error_details = traceback.format_exc()
            
            self.logger.error(f"Erro na formatação: {error_msg}")
            flags.add_error(
                source=ErrorSource.FORMATTER,
                message=f"Erro ao formatar questão: {error_msg}",
                severity=ErrorSeverity.CRITICAL,
                details=error_details
            )
            questao_final = None
        
        self._set_state_value("formatter_output", questao_final)
        self._set_state_value("execution_flags", flags.get_error_summary())
        
        # Limpar contexto das ferramentas ao final
        clear_tool_context()
        
        # Log do status final
        if flags.has_errors:
            self.logger.warning(f"Questão gerada com {len(flags.errors)} erro(s)")
        else:
            self.logger.info("Questão final formatada com sucesso")
        
        return questao_final

    # ===================================================================================================== #
    #                                         MÉTODOS AUXILIARES                                            #
    # ===================================================================================================== #
    
    def get_execution_flags(self) -> dict:
        """Retorna as flags de execução atuais."""
        return self.execution_context.get_flags().get_error_summary()
    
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
    
    def _processar_question_result(self, result):
        """Processa resultado da Question Crew de forma simples."""
        if result is None:
            return self._create_simple_question_output()
        
        # Tentar extrair texto do resultado
        raw_text = self._extract_text(result)
        if not raw_text:
            return self._create_simple_question_output()
        
        # Tentar extrair JSON
        json_data = self._extract_json(raw_text)
        if json_data:
            return self._create_question_output_from_data(json_data)
        
        return self._create_simple_question_output()
    
    def _processar_answer_result(self, result):
        """Processa resultado da Answer Crew de forma simples."""
        if result is None:
            return self._create_simple_answer_output()
        
        # Tentar extrair texto do resultado
        raw_text = self._extract_text(result)
        if not raw_text:
            return self._create_simple_answer_output()
        
        # Tentar extrair JSON
        json_data = self._extract_json(raw_text)
        if json_data:
            return self._create_answer_output_from_data(json_data)
        
        return self._create_simple_answer_output()
    
    def _extract_text(self, result):
        """Extrai texto de resultado da crew."""
        if hasattr(result, 'raw'):
            return str(result.raw)
        elif hasattr(result, 'output'):
            return str(result.output)
        elif hasattr(result, 'content'):
            return str(result.content)
        else:
            return str(result)
    
    def _extract_json(self, text):
        """Extrai JSON de texto de forma simples."""
        if not text:
            return None
        
        try:
            return json.loads(text)
        except:
            # Tentar encontrar JSON no texto
            import re
            match = re.search(r'\{.*\}', text, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group())
                except:
                    pass
        return None
    
    def _create_simple_question_output(self):
        """Cria output simples da Question Crew."""
        disciplina = self._get_state_value("disciplina", "Direito Civil")
        id_materia = self._get_state_value("id_materia", "MAT001")
        
        class SimpleQuestionOutput:
            def __init__(self):
                self.id_materia = id_materia
                self.disciplina = disciplina
                self.texto_apoio = f"Situação hipotética para avaliação oral em {disciplina}."
                self.tipo_texto_apoio = "situação hipotética"
                self.perguntas = [
                    f"Discorra sobre os principais aspectos de {disciplina}.",
                    f"Analise a aplicação prática dos institutos de {disciplina}."
                ]
        
        return SimpleQuestionOutput()
    
    def _create_simple_answer_output(self):
        """Cria output mais elaborado da Answer Crew quando o processamento falha."""
        disciplina = self._get_state_value("disciplina", "Direito Civil")
        
        # Tentar obter perguntas do estado para personalizar a resposta
        question_output = self._get_state_value("question_output", None)
        perguntas = []
        if question_output and hasattr(question_output, 'perguntas'):
            perguntas = question_output.perguntas
        
        # Gerar padrão de resposta contextualizado
        if perguntas:
            padrao_contextualizado = self._gerar_padrao_personalizado(disciplina, perguntas)
        else:
            padrao_contextualizado = self._gerar_padrao_disciplina(disciplina)
        
        class SimpleAnswerOutput:
            def __init__(self, padrao):
                self.padrao_resposta = padrao
        
        return SimpleAnswerOutput(padrao_contextualizado)
    
    def _gerar_padrao_personalizado(self, disciplina: str, perguntas: list) -> str:
        """Gera padrão de resposta personalizado baseado nas perguntas."""
        elementos_esperados = []
        
        for pergunta in perguntas:
            pergunta_lower = pergunta.lower()
            
            # Identificar elementos chave baseados na pergunta
            if any(word in pergunta_lower for word in ['analise', 'analyze']):
                elementos_esperados.append("análise crítica dos institutos jurídicos")
            if any(word in pergunta_lower for word in ['princípio', 'principle']):
                elementos_esperados.append("demonstração dos princípios fundamentais")
            if any(word in pergunta_lower for word in ['aplicação', 'application', 'aplique']):
                elementos_esperados.append("aplicação prática ao caso concreto")
            if any(word in pergunta_lower for word in ['responsabilidade', 'liability']):
                elementos_esperados.append("identificação dos elementos da responsabilidade")
            if any(word in pergunta_lower for word in ['procedimento', 'process']):
                elementos_esperados.append("conhecimento dos procedimentos legais")
            if any(word in pergunta_lower for word in ['direito', 'lei', 'legal']):
                elementos_esperados.append("fundamentação legal adequada")
        
        # Se não identificou elementos específicos, usar genéricos da disciplina
        if not elementos_esperados:
            return self._gerar_padrao_disciplina(disciplina)
        
        # Construir padrão personalizado
        padrao = f"O candidato deve demonstrar: {', '.join(elementos_esperados)}. "
        padrao += f"A resposta deve evidenciar conhecimento sólido de {disciplina}, "
        padrao += "capacidade de articulação lógica dos argumentos e aplicação adequada "
        padrao += "dos institutos jurídicos ao contexto apresentado na questão."
        
        return padrao
    
    def _gerar_padrao_disciplina(self, disciplina: str) -> str:
        """Gera padrão de resposta específico por disciplina."""
        padroes = {
            "Direito Civil": "O candidato deve demonstrar conhecimento dos institutos fundamentais do direito civil, capacidade de análise de relações jurídicas entre particulares e aplicação adequada das normas às situações concretas.",
            
            "Direito Constitucional": "O candidato deve demonstrar conhecimento dos princípios constitucionais fundamentais, compreensão da estrutura do Estado e aplicação adequada dos direitos e garantias fundamentais.",
            
            "Direito Administrativo": "O candidato deve demonstrar conhecimento dos princípios da administração pública, compreensão dos atos administrativos e aplicação adequada do regime jurídico-administrativo.",
            
            "Direito Processual Civil": "O candidato deve demonstrar conhecimento dos institutos processuais, compreensão dos procedimentos judiciais e aplicação adequada das normas processuais.",
            
            "Direito Penal": "O candidato deve demonstrar conhecimento da teoria geral do crime, compreensão dos tipos penais e aplicação adequada das normas penais.",
            
            "Direito Tributário": "O candidato deve demonstrar conhecimento do sistema tributário nacional, compreensão das espécies tributárias e aplicação adequada da legislação fiscal.",
            
            "Direito do Trabalho": "O candidato deve demonstrar conhecimento das relações de trabalho, compreensão dos direitos trabalhistas e aplicação adequada da legislação laboral."
        }
        
        return padroes.get(disciplina, 
            f"O candidato deve demonstrar conhecimento dos institutos fundamentais de {disciplina}, "
            "capacidade de análise jurídica e aplicação adequada das normas às situações práticas."
        )
    
    def _create_question_output_from_data(self, data):
        """Cria output da Question Crew a partir de dados JSON."""
        class QuestionOutputFromData:
            def __init__(self, data):
                self.id_materia = data.get("id_materia", "MAT001")
                self.disciplina = data.get("disciplina", "Direito Civil")
                self.texto_apoio = data.get("texto_apoio", "Texto de apoio não disponível")
                self.tipo_texto_apoio = data.get("tipo_texto_apoio", "situação hipotética")
                self.perguntas = data.get("perguntas", [
                    "Discorra sobre os principais aspectos da matéria.",
                    "Analise a aplicação prática dos institutos jurídicos."
                ])
        
        return QuestionOutputFromData(data)
    
    def _create_answer_output_from_data(self, data):
        """Cria output da Answer Crew a partir de dados JSON."""
        class AnswerOutputFromData:
            def __init__(self, data):
                self.padrao_resposta = data.get("padrao_resposta", "Padrão de resposta não disponível")
        
        return AnswerOutputFromData(data)
    
    def _formatar_perguntas(self, perguntas: list) -> str:
        """
        Formata lista de perguntas para interpolação no prompt.
        
        Returns:
            String formatada com perguntas numeradas
        """
        if not perguntas:
            return "1. Discorra sobre os principais aspectos da matéria.\n2. Analise a aplicação prática dos institutos jurídicos."
        
        formatadas = []
        for i, pergunta in enumerate(perguntas, 1):
            formatadas.append(f"{i}. {pergunta}")
        
        return "\n".join(formatadas)
    
    def _formatar_contexto_extraido(self, contexto: dict) -> dict:
        """
        Formata o contexto extraído para garantir valores padrão.
        
        Returns:
            Dict com todos os campos necessários
        """
        return {
            "temas_principais": ", ".join(contexto.get("temas_principais", [])) or "Nenhum tema identificado",
            "palavras_chave": ", ".join(contexto.get("palavras_chave", [])) or "Nenhuma palavra-chave identificada",
            "institutos_juridicos": ", ".join(contexto.get("institutos_juridicos", [])) or "Nenhum instituto identificado",
            "query_sugerida_rag": contexto.get("query_sugerida_rag", "") or "Sem sugestão",
            "query_sugerida_web": contexto.get("query_sugerida_web", "") or "Sem sugestão"
        }
    
    def _convert_to_dict(self, obj):
        """
        Converte objeto Pydantic para dict recursivamente.
        
        Usa model_dump() se disponível (Pydantic v2) para converter
        todos os objetos aninhados para dicts primitivos.
        """
        if obj is None:
            return {}
        
        # Se é um modelo Pydantic (tem model_dump)
        if hasattr(obj, 'model_dump'):
            return obj.model_dump()
        
        # Se é um modelo Pydantic antigo (tem dict())
        elif hasattr(obj, 'dict'):
            return obj.dict()
        
        # Se já é um dict
        elif isinstance(obj, dict):
            return obj
        
        # Fallback: tentar __dict__
        elif hasattr(obj, '__dict__'):
            return obj.__dict__
        
        else:
            return {}
