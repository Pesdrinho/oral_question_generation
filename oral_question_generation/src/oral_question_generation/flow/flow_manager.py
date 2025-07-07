# Imports padrão
import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional

# Imports locais
from .questao_flow import QuestaoFlow
from ..constants import MATERIAS, OUTPUT_CONFIG
from ..logging import FlowLogger
from ..models.final_output import QuestaoJuridica
from ..models.flow_models import FlowInput, FlowOutput, FlowMetadata
from ..utils.error_handler import (
    ErrorHandler, ErrorContext, ErrorCategory, ErrorSeverity,
    error_handler_decorator, create_recovery_function,
    LLMAPIError, DataProcessingError, ConfigurationError
)

class FlowManager:
    """
    Gerenciador principal do fluxo de geração de questões.
    
    Coordena a execução completa do flow, gerencia estado
    e fornece interface simplificada para clientes.
    """
    
    def __init__(self, logger: Optional[FlowLogger] = None):
        """
        Inicializa o gerenciador de fluxo.
        
        Args:
            logger: Logger para rastreamento (criado automaticamente se não fornecido)
        """
        self.logger = logger or FlowLogger()
        self.error_handler = ErrorHandler(self.logger)
        
        # Configurar contexto do logger
        self.logger.set_context(
            component="FlowManager",
            operation="initialization"
        )
        
        self.logger.info("FlowManager inicializado com sistema de tratamento de erros")
        
    @error_handler_decorator(
        category=ErrorCategory.BUSINESS_LOGIC,
        severity=ErrorSeverity.HIGH,
        suppress=False
    )
    def executar_fluxo_completo(
        self,
        disciplina: str,
        request_id: Optional[str] = None
    ) -> FlowOutput:
        """
        Executa o fluxo completo de geração de questões.
        
        Args:
            disciplina: Disciplina jurídica para gerar a questão
            request_id: ID da requisição para rastreamento (opcional)
            
        Returns:
            FlowOutput: Resultado da execução com questão ou erro
        """
        # Configurar contexto para toda a execução
        self.logger.set_context(
            operation="fluxo_completo",
            disciplina=disciplina,
            request_id=request_id or f"flow_{int(time.time())}"
        )
        
        # Inicializar metadados
        metadata = FlowMetadata(start_time=datetime.now())
        
        self.logger.log_step_start("executar_fluxo_completo", disciplina=disciplina)
        
        try:
            # Validar disciplina
            self._validar_disciplina(disciplina)
            
            # Criar input estruturado
            flow_input = FlowInput(
                disciplina=disciplina,
                id_materia=MATERIAS.get(disciplina, "")
            )
            
            self.logger.info(f"Iniciando execução para disciplina: {disciplina}")
            
            # Executar o fluxo principal com recovery
            questao = self._executar_questao_flow_with_recovery(flow_input, metadata)
            
            # Finalizar metadados com sucesso
            metadata.end_time = datetime.now()
            if metadata.start_time:
                delta = metadata.end_time - metadata.start_time
                metadata.execution_time_seconds = delta.total_seconds()
            
            self.logger.log_step_end(
                "executar_fluxo_completo", 
                duration=metadata.execution_time_seconds
            )
            
            return FlowOutput(
                questao=questao,
                success=True,
                execution_info={
                    "disciplina": disciplina,
                    "questao_gerada": questao is not None,
                    "tempo_execucao": metadata.execution_time_seconds
                },
                flow_metadata=metadata
            )
            
        except Exception as e:
            # Criar contexto de erro detalhado
            error_context = ErrorContext(
                function_name="executar_fluxo_completo",
                module_name=self.__class__.__module__,
                input_data={"disciplina": disciplina, "request_id": request_id},
                system_state={"flow_step": "main_execution"}
            )
            
            # Tratar erro através do sistema centralizado
            custom_error = self.error_handler.handle_error(e, error_context, suppress=True)
            
            # Finalizar metadados com erro
            metadata.end_time = datetime.now()
            if metadata.start_time:
                delta = metadata.end_time - metadata.start_time
                metadata.execution_time_seconds = delta.total_seconds()
            
            self.logger.log_step_error("executar_fluxo_completo", e)
            
            return FlowOutput(
                questao=None,
                success=False,
                error_message=custom_error.message,
                execution_info={
                    "erro_ocorrido": True,
                    "disciplina": disciplina,
                    "categoria_erro": custom_error.category.value,
                    "severidade": custom_error.severity.value,
                    "sugestoes": custom_error.suggestions
                },
                flow_metadata=metadata
            )

    @create_recovery_function(
        fallback_value=None,
        max_retries=2,
        retry_delay=1.0
    )
    def _executar_questao_flow_with_recovery(
        self, 
        flow_input: FlowInput, 
        metadata: FlowMetadata
    ) -> Optional[QuestaoJuridica]:
        """
        Executa QuestaoFlow com mecanismo de recovery automático.
        
        Args:
            flow_input: Input para o fluxo
            metadata: Metadados para rastreamento
            
        Returns:
            QuestaoJuridica gerada ou None em caso de falha total
        """
        return self._executar_questao_flow(flow_input, metadata)
    
    def _executar_questao_flow(
        self, 
        flow_input: FlowInput, 
        metadata: FlowMetadata
    ) -> Optional[QuestaoJuridica]:
        """
        Executa o QuestaoFlow principal.
        
        Args:
            flow_input: Input para o fluxo
            metadata: Metadados para rastreamento
            
        Returns:
            QuestaoJuridica gerada ou None em caso de erro
        """
        try:
            # Instanciar o flow com error handler
            flow = QuestaoFlow(logger=self.logger)
            
            # Preparar estado inicial
            initial_state = {
                "disciplina": flow_input.disciplina,
                "id_materia": flow_input.id_materia
            }
            
            self.logger.log_step_start("questao_flow_execution")
            
            # Executar o flow
            result = flow.kickoff(inputs=initial_state)
            
            # Extrair resultado final - usar métodos do flow para acessar o estado
            formatter_output = None
            
            # Tentar acessar através dos métodos do flow
            if hasattr(flow, '_get_state_value'):
                formatter_output = flow._get_state_value('formatter_output')
            
            # Tentar acessar através do resultado direto
            if not formatter_output and hasattr(result, 'formatter_output'):
                formatter_output = result.formatter_output
            
            # Tentar acessar através do state do flow
            if not formatter_output and hasattr(flow, 'state'):
                if hasattr(flow.state, 'get'):
                    formatter_output = flow.state.get('formatter_output')
                else:
                    formatter_output = getattr(flow.state, 'formatter_output', None)
            
            # Tentar acessar através do __dict__ do resultado
            if not formatter_output and hasattr(result, '__dict__'):
                state_dict = result.__dict__
                formatter_output = state_dict.get('formatter_output')
            
            # Se encontrou o formatter_output, usar ele
            if formatter_output:
                self.logger.log_step_end("questao_flow_execution")
                self.logger.info("Formatter output encontrado com sucesso")
                return formatter_output
            
            # Se não encontrou, tentar construir questão final a partir dos dados disponíveis
            self.logger.warning("Output do formatter não encontrado, tentando construir questão final")
            return self._construir_questao_final(flow, flow_input.disciplina, flow_input.id_materia)
            
        except Exception as e:
            # Categorizar erro específico
            if "api" in str(e).lower() or "token" in str(e).lower():
                raise LLMAPIError(f"Erro na API: {str(e)}", api_provider="openai")
            elif "data" in str(e).lower() or "format" in str(e).lower():
                raise DataProcessingError(f"Erro no processamento: {str(e)}", data_type="questao_flow")
            else:
                raise  # Re-lança erro original para tratamento upstream
    
    @error_handler_decorator(
        category=ErrorCategory.VALIDATION,
        severity=ErrorSeverity.MEDIUM,
        suppress=False
    )
    def _validar_disciplina(self, disciplina: str) -> str:
        """
        Valida se a disciplina é suportada pelo sistema.
        
        Args:
            disciplina: Nome da disciplina a validar
            
        Returns:
            Disciplina validada
            
        Raises:
            ConfigurationError: Se disciplina não é suportada
        """
        if not disciplina or not disciplina.strip():
            raise ConfigurationError("Disciplina não pode estar vazia", config_key="disciplina")
        
        disciplina_normalizada = disciplina.strip()
        
        if disciplina_normalizada not in MATERIAS:
            disciplinas_disponiveis = list(MATERIAS.keys())
            raise ConfigurationError(
                f"Disciplina '{disciplina_normalizada}' não é suportada. "
                f"Disciplinas disponíveis: {disciplinas_disponiveis}",
                config_key="disciplinas_suportadas"
            )
        
        return disciplina_normalizada
    
    def _construir_questao_final(
        self, 
        flow: QuestaoFlow, 
        disciplina: str, 
        id_materia: str
    ) -> Optional[QuestaoJuridica]:
        """
        Constrói questão final a partir dos resultados disponíveis do flow.
        
        Args:
            flow: Flow de geração de questão
            disciplina: Disciplina jurídica
            id_materia: ID da matéria
            
        Returns:
            QuestaoJuridica construída ou None
        """
        try:
            from ..formatador_deterministico import formatar_questao_juridica_deterministicamente
            from ..gerador_quesitos_llm import gerar_quesitos_via_llm
            
            # Extrair dados do resultado do flow
            question_output = None
            answer_output = None
            quesitos_especificos = []
            
            # Tentar extrair dados através de diferentes métodos
            # Método 1: Se flow_result é o próprio flow com métodos de estado
            if hasattr(flow, '_get_state_value'):
                question_output = flow._get_state_value('question_output')
                answer_output = flow._get_state_value('answer_output')
                quesitos_especificos = flow._get_state_value('quesitos_especificos', [])
                self.logger.info("Dados extraídos através dos métodos do flow")
            
            # Método 2: Se flow_result tem estado acessível
            elif hasattr(flow, 'state'):
                if hasattr(flow.state, 'get'):
                    question_output = flow.state.get('question_output')
                    answer_output = flow.state.get('answer_output')  
                    quesitos_especificos = flow.state.get('quesitos_especificos', [])
                else:
                    question_output = getattr(flow.state, 'question_output', None)
                    answer_output = getattr(flow.state, 'answer_output', None)
                    quesitos_especificos = getattr(flow.state, 'quesitos_especificos', [])
                self.logger.info("Dados extraídos através do estado do flow")
            
            # Método 3: Acessar através do __dict__
            elif hasattr(flow, '__dict__'):
                state_dict = flow.__dict__
                question_output = state_dict.get('question_output')
                answer_output = state_dict.get('answer_output')
                quesitos_especificos = state_dict.get('quesitos_especificos', [])
                self.logger.info("Dados extraídos através do __dict__")
                
            self.logger.info(f"Question output encontrado: {question_output is not None}")
            self.logger.info(f"Answer output encontrado: {answer_output is not None}")
            self.logger.info(f"Quesitos específicos encontrados: {len(quesitos_especificos) if quesitos_especificos else 0}")
            
            # Se não temos quesitos específicos, tentar gerar
            if not quesitos_especificos and question_output:
                try:
                    if hasattr(question_output, 'perguntas') and question_output.perguntas:
                        perguntas = question_output.perguntas
                        texto_apoio = getattr(question_output, 'texto_apoio', None)
                        
                        quesitos_especificos = gerar_quesitos_via_llm(
                            perguntas=perguntas,
                            disciplina=disciplina,
                            texto_apoio=texto_apoio,
                            logger=self.logger
                        )
                        self.logger.info(f"Quesitos específicos gerados via LLM: {len(quesitos_especificos)}")
                except Exception as e:
                    self.logger.warning(f"Erro ao gerar quesitos específicos: {str(e)}")
                    quesitos_especificos = []
            
            # Se temos os dados básicos, tentar formatação determinística
            if question_output and answer_output:
                self.logger.info("Tentando formatação determinística com dados completos")
                questao_final = formatar_questao_juridica_deterministicamente(
                    question_output=question_output,
                    answer_output=answer_output,
                    quesitos_especificos=quesitos_especificos,
                    disciplina=disciplina,
                    id_materia=id_materia
                )
                self.logger.info("Formatação determinística concluída com sucesso")
                return questao_final
            else:
                self.logger.warning("Dados insuficientes para formatação determinística")
            
            # Fallback para dados incompletos
            self.logger.warning("Usando fallback absoluto devido a dados incompletos")
            return self._criar_questao_fallback_absoluto(disciplina, id_materia)
            
        except Exception as e:
            self.logger.error(f"Erro ao construir questão final: {str(e)}")
            return self._criar_questao_fallback_absoluto(disciplina, id_materia)
    
    def _criar_questao_fallback_absoluto(self, disciplina: str, id_materia: str) -> QuestaoJuridica:
        """
        Cria questão de fallback absoluto quando tudo falha.
        
        Args:
            disciplina: Disciplina jurídica
            id_materia: ID da matéria
            
        Returns:
            QuestaoJuridica básica mas funcional
        """
        try:
            from ..quesitos_constantes import gerar_id_deterministico, obter_quesitos_fixos
            from ..models.base import TopicoAvaliacao
            
            timestamp = datetime.now()
            
            return QuestaoJuridica(
                id_questao=gerar_id_deterministico(disciplina, timestamp),
                disciplina=disciplina,
                id_materia=id_materia,
                texto_apoio="Situação hipotética para avaliação oral na disciplina especificada.",
                tipo_texto_apoio="situação hipotética",
                perguntas=["Discorra sobre os principais aspectos da matéria, demonstrando conhecimento teórico e aplicação prática."],
                padrao_resposta_geral="O candidato deve demonstrar conhecimento dos conceitos fundamentais da disciplina, capacidade de articulação lógica e aplicação prática dos institutos jurídicos.",
                quesitos_fixos=obter_quesitos_fixos(),
                quesitos_especificos=[],
                topicos_avaliacao=[],
                data_geracao=timestamp,
                versao_sistema="1.0.0",
                validacao_estrutural=True,
                tempo_geracao=None,
                tokens_utilizados=None
            )
            
        except Exception as e:
            self.logger.error(f"Erro crítico ao criar fallback absoluto: {str(e)}")
            raise Exception(f"Falha crítica na geração de questão: {str(e)}")
    
    def _salvar_questao_arquivo(self, questao: QuestaoJuridica, disciplina: str) -> Optional[str]:
        """
        Salva a questão em arquivo JSON.
        
        Args:
            questao: Questão a ser salva
            disciplina: Disciplina para nome do arquivo
            
        Returns:
            Caminho do arquivo salvo ou None em caso de erro
        """
        try:
            # Criar diretório de outputs se não existir
            output_dir = Path(OUTPUT_CONFIG.get("diretorio_outputs", "outputs"))
            output_dir.mkdir(exist_ok=True)
            
            # Gerar nome do arquivo
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            disciplina_clean = disciplina.replace(" ", "_").replace("/", "_")
            filename = f"questao_{disciplina_clean}_{timestamp}.json"
            filepath = output_dir / filename
            
            # Converter questão para dict e salvar
            questao_dict = questao.model_dump(mode='json')
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(questao_dict, f, ensure_ascii=False, indent=2)
            
            self.logger.info(f"Questão salva em: {filepath}")
            return str(filepath)
            
        except Exception as e:
            self.logger.error(f"Erro ao salvar arquivo: {str(e)}")
            return None
    
    def obter_estatisticas_execucao(self, flow_output: FlowOutput) -> Dict[str, Any]:
        """
        Extrai estatísticas da execução do fluxo.
        
        Args:
            flow_output: Output do fluxo
            
        Returns:
            Dicionário com estatísticas
        """
        stats = {
            "sucesso": flow_output.success,
            "tempo_execucao_segundos": flow_output.flow_metadata.execution_time_seconds,
        }
        
        if flow_output.questao:
            questao = flow_output.questao
            stats.update({
                "id_questao": questao.id_questao,
                "disciplina": questao.disciplina,
                "total_perguntas": len(questao.perguntas),
                "total_quesitos_fixos": 5,  # Sempre 5
                "total_quesitos_especificos": len(questao.quesitos_especificos),
                "validacao_estrutural": questao.validacao_estrutural
            })
        
        return stats 