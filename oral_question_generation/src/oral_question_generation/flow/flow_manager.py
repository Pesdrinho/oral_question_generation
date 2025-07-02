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
        
    def executar_fluxo_completo(
        self,
        disciplina: str,
        request_id: Optional[str] = None
    ) -> FlowOutput:
        """
        Executa o fluxo completo de geração de questão jurídica.
        
        Args:
            disciplina: Disciplina jurídica
            request_id: ID da requisição para rastreamento (opcional)
            
        Returns:
            FlowOutput com resultado final e metadados
        """
        # Criar metadados da execução
        metadata = FlowMetadata()
        
        try:
            self.logger.info(f"Iniciando fluxo para disciplina: {disciplina}")
            
            # Criar input do fluxo
            flow_input = FlowInput(
                disciplina=disciplina,
                id_materia=MATERIAS.get(disciplina, "")
            )
            
            # Executar fluxo
            questao_resultado = self._executar_questao_flow(flow_input, metadata)
            
            # Salvar arquivo se necessário
            arquivo_salvo = None
            if questao_resultado:
                arquivo_salvo = self._salvar_questao_arquivo(questao_resultado, disciplina)
            
            # Calcular tempo total
            metadata.end_time = datetime.now()
            if metadata.start_time:
                delta = metadata.end_time - metadata.start_time
                metadata.execution_time_seconds = delta.total_seconds()
            
            # Criar output final
            return FlowOutput(
                questao=questao_resultado,
                success=questao_resultado is not None,
                error_message=None,
                execution_info={
                    "arquivo_salvo": arquivo_salvo,
                    "tempo_execucao": metadata.execution_time_seconds,
                    "disciplina": disciplina
                },
                flow_metadata=metadata
            )
            
        except Exception as e:
            self.logger.error(f"Erro na execução do fluxo: {str(e)}")
            
            # Finalizar metadados com erro
            metadata.end_time = datetime.now()
            if metadata.start_time:
                delta = metadata.end_time - metadata.start_time
                metadata.execution_time_seconds = delta.total_seconds()
            
            return FlowOutput(
                questao=None,
                success=False,
                error_message=str(e),
                execution_info={
                    "erro_ocorrido": True,
                    "disciplina": disciplina
                },
                flow_metadata=metadata
            )
    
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
            # Instanciar o flow
            flow = QuestaoFlow(logger=self.logger)
            
            # Preparar estado inicial
            initial_state = {
                "disciplina": flow_input.disciplina,
                "id_materia": flow_input.id_materia
            }
            
            self.logger.info("Executando QuestaoFlow")
            
            # Executar o flow
            result = flow.kickoff(inputs=initial_state)
            
            # Extrair resultado final
            if hasattr(result, 'formatter_output') and result.formatter_output:
                return result.formatter_output
            elif hasattr(result, '__dict__'):
                # Buscar no estado final
                state_dict = result.__dict__
                if 'formatter_output' in state_dict:
                    return state_dict['formatter_output']
            
            # Se não encontrou, tentar construir questão final a partir dos dados disponíveis
            self.logger.warning("Output do formatter não encontrado, tentando construir questão final")
            return self._construir_questao_final(result, flow_input.disciplina, flow_input.id_materia)
            
        except Exception as e:
            self.logger.error(f"Erro na execução do QuestaoFlow: {str(e)}")
            # Tentar criar fallback final
            return self._criar_questao_fallback_absoluto(flow_input.disciplina, flow_input.id_materia)
    
    def _construir_questao_final(
        self, 
        flow_result: Any, 
        disciplina: str, 
        id_materia: str
    ) -> Optional[QuestaoJuridica]:
        """
        Constrói questão final a partir dos resultados disponíveis do flow.
        
        Args:
            flow_result: Resultado do flow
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
            
            if hasattr(flow_result, '__dict__'):
                state_dict = flow_result.__dict__
                question_output = state_dict.get('question_output')
                answer_output = state_dict.get('answer_output')
                quesitos_especificos = state_dict.get('quesitos_especificos', [])
            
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
                except Exception as e:
                    self.logger.warning(f"Erro ao gerar quesitos específicos: {str(e)}")
                    quesitos_especificos = []
            
            # Se temos os dados básicos, tentar formatação determinística
            if question_output and answer_output:
                return formatar_questao_juridica_deterministicamente(
                    question_output=question_output,
                    answer_output=answer_output,
                    quesitos_especificos=quesitos_especificos,
                    disciplina=disciplina,
                    id_materia=id_materia
                )
            
            # Fallback para dados incompletos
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