"""
Gerenciador de fluxo para coordenação e controle de execução.

Este módulo fornece uma interface de alto nível para executar
o fluxo de geração de questões com controle de estado e logging.
"""

import os
import json
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime

from ..models.flow_models import FlowState, FlowInput, FlowOutput, FlowMetadata
from ..models.final_output import QuestaoJuridica
from ..logging import FlowLogger
from .questao_flow import QuestaoFlow

class FlowManager:
    """
    Gerenciador principal do fluxo de geração de questões.
    
    Fornece interface simplificada para executar o fluxo completo,
    com gerenciamento de estado, logging e salvamento de resultados.
    """
    
    def __init__(self, 
                 output_dir: str = "outputs",
                 log_level: str = "INFO",
                 save_intermediate: bool = True):
        """
        Inicializa o gerenciador de fluxo.
        
        Args:
            output_dir: Diretório para salvar outputs
            log_level: Nível de logging
            save_intermediate: Se deve salvar estados intermediários
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)
        
        # Configurar logger
        self.logger = FlowLogger(
            log_level=log_level,
            save_intermediate=save_intermediate
        )
        
        # Estatísticas de execução
        self.execution_stats = {
            "total_executions": 0,
            "successful_executions": 0,
            "failed_executions": 0,
            "average_duration": 0.0
        }
    
    async def executar_fluxo(self, input_data: FlowInput) -> FlowOutput:
        """
        Executa o fluxo principal de geração de questões de forma assíncrona.
        
        Args:
            input_data: Dados de entrada para o fluxo
            
        Returns:
            Resultado da execução com questão gerada e metadados
        """
        self.execution_stats["total_executions"] += 1
        
        # Inicializar estado do fluxo
        flow_state = self._criar_estado_inicial(input_data)
        
        try:
            # Criar flow (sem atribuir state diretamente)
            flow = QuestaoFlow(logger=self.logger)
            
            self.logger.info(f"Iniciando execução do fluxo: {flow_state.state_id}")
            
            # Executar o fluxo passando o estado através de inputs
            flow_inputs = {
                "id": flow_state.state_id,  # ID para identificar o estado
                "disciplina": flow_state.disciplina,
                "id_materia": flow_state.id_materia,
                "custom_instructions": flow_state.custom_instructions
            }
            
            # Usar kickoff_async para execução assíncrona
            result = await flow.kickoff_async(inputs=flow_inputs)
            
            # Obter o estado final do flow após execução
            final_state = flow.state
            
            # Configurar metadata de fim
            if hasattr(final_state, 'metadata') and final_state.metadata:
                final_state.metadata.execution_end = datetime.now()
                self._atualizar_estatisticas(getattr(final_state.metadata, 'total_duration', None))
            
            # Processar resultado final
            resultado = self._processar_resultado_final(final_state, result)
            
            # Salvar questão se gerada com sucesso
            if resultado.questao:
                arquivo_salvo = self._salvar_questao(resultado.questao)
                resultado.arquivo_salvo = arquivo_salvo
            
            # Atualizar estatísticas
            self.execution_stats["successful_executions"] += 1
            
            # Log final
            self.logger.info(f"Fluxo concluído com status: {resultado.status}")
            
            return resultado
            
        except Exception as e:
            # Tratamento de erro
            error_msg = f"Erro na execução do fluxo: {str(e)}"
            self.logger.error(error_msg)
            
            # Tentar obter o estado final, ou criar um básico se não disponível
            try:
                final_state = flow.state if 'flow' in locals() else None
            except:
                final_state = None
            
            # Se não conseguir obter o estado, criar um básico
            if not final_state:
                final_state = self._criar_estado_inicial(input_data)
                
            # Marcar como falha - verificar se final_state é válido
            if hasattr(final_state, 'has_errors'):
                final_state.has_errors = True
            if hasattr(final_state, 'metadata') and final_state.metadata:
                final_state.metadata.execution_end = datetime.now()
            
            # Atualizar estatísticas
            self.execution_stats["failed_executions"] += 1
            
            # Retornar output de erro
            return FlowOutput(
                questao=None,
                flow_metadata=getattr(final_state, 'metadata', None) or FlowMetadata(),
                estado_final=final_state,
                status="error",
                mensagem=error_msg
            )
    
    async def executar_fluxo_simplificado(self, 
                                   disciplina: str,
                                   nivel_complexidade: str = "intermediário",
                                   numero_perguntas: int = 2) -> FlowOutput:
        """
        Executa o fluxo com parâmetros simplificados de forma assíncrona.
        
        Args:
            disciplina: Disciplina jurídica
            nivel_complexidade: Nível de complexidade
            numero_perguntas: Número de perguntas
            
        Returns:
            Resultado da execução
        """
        input_data = FlowInput(
            disciplina=disciplina,
            nivel_complexidade=nivel_complexidade,
            numero_perguntas=numero_perguntas
        )
        
        return await self.executar_fluxo(input_data)
    
    def obter_estatisticas(self) -> Dict[str, Any]:
        """
        Retorna estatísticas de execução.
        
        Returns:
            Dicionário com estatísticas
        """
        success_rate = 0.0
        if self.execution_stats["total_executions"] > 0:
            success_rate = (
                self.execution_stats["successful_executions"] / 
                self.execution_stats["total_executions"]
            )
        
        return {
            **self.execution_stats,
            "success_rate": success_rate
        }
    
    def listar_questoes_geradas(self) -> list:
        """
        Lista todas as questões geradas salvas.
        
        Returns:
            Lista de arquivos de questões
        """
        questoes = []
        for arquivo in self.output_dir.glob("questao_*.json"):
            try:
                with open(arquivo, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    questoes.append({
                        "arquivo": arquivo.name,
                        "id_questao": data.get("id_questao"),
                        "disciplina": data.get("disciplina"),
                        "data_geracao": data.get("data_geracao"),
                        "score_qualidade": data.get("score_qualidade", 0)
                    })
            except Exception as e:
                self.logger.warning(f"Erro ao ler arquivo {arquivo}: {e}")
                continue
        
        # Ordenar por data de geração (mais recente primeiro)
        questoes.sort(key=lambda x: x.get("data_geracao", ""), reverse=True)
        
        return questoes
    
    def carregar_questao(self, arquivo: str) -> Optional[QuestaoJuridica]:
        """
        Carrega uma questão específica.
        
        Args:
            arquivo: Nome do arquivo
            
        Returns:
            Questão carregada ou None
        """
        arquivo_path = self.output_dir / arquivo
        
        if not arquivo_path.exists():
            self.logger.warning(f"Arquivo não encontrado: {arquivo}")
            return None
        
        try:
            with open(arquivo_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return QuestaoJuridica.model_validate(data)
        except Exception as e:
            self.logger.error(f"Erro ao carregar questão: {e}")
            return None
    
    def _criar_estado_inicial(self, input_data: FlowInput) -> FlowState:
        """
        Cria o estado inicial do fluxo.
        
        Args:
            input_data: Dados de entrada
            
        Returns:
            Estado inicial configurado
        """
        metadata = FlowMetadata(
            environment=input_data.environment
        )
        
        state = FlowState(
            metadata=metadata,
            disciplina=input_data.disciplina,
            id_materia=input_data.id_materia or "",
            custom_instructions=input_data.custom_instructions
        )
        
        return state
    
    def _processar_resultado_final(self, flow_state: FlowState, result) -> FlowOutput:
        """
        Processa o resultado final do fluxo.
        
        Args:
            flow_state: Estado final do fluxo
            result: Resultado bruto do fluxo
            
        Returns:
            Output estruturado
        """
        # Construir questão final a partir do resultado do flow
        questao_final = None
        
        # Verificar se temos result válido (que pode vir da FormatterCrew)
        if result:
            try:
                # Se o result tem model_dump, usar diretamente
                if hasattr(result, 'model_dump'):
                    questao_data = result.model_dump()
                    questao_final = QuestaoJuridica.model_validate(questao_data)
                # Se o result é um dict, tentar validar diretamente
                elif isinstance(result, dict):
                    questao_final = QuestaoJuridica.model_validate(result)
                # Se o result é uma string, tentar extrair JSON
                elif isinstance(result, str):
                    import json
                    try:
                        questao_data = json.loads(result)
                        questao_final = QuestaoJuridica.model_validate(questao_data)
                    except json.JSONDecodeError:
                        self.logger.warning("Não foi possível extrair JSON do resultado")
                        
            except Exception as e:
                self.logger.error(f"Erro ao processar resultado final: {e}")
        
        # Determinar status baseado em questao_final e flow_state
        has_errors = getattr(flow_state, 'has_errors', False)
        is_completed = getattr(flow_state, 'is_completed', True)
        
        if questao_final and is_completed and not has_errors:
            status = "success"
            mensagem = "Questão gerada com sucesso"
        elif questao_final and has_errors:
            status = "partial_success"
            mensagem = "Questão gerada com alguns avisos"
        else:
            status = "error"
            mensagem = "Falha na geração da questão"
        
        return FlowOutput(
            questao=questao_final,
            flow_metadata=getattr(flow_state, 'metadata', None) or FlowMetadata(),
            estado_final=flow_state,
            status=status,
            mensagem=mensagem
        )
    
    def _construir_questao_final(self, flow_state: FlowState) -> QuestaoJuridica:
        """
        Constrói a questão jurídica final a partir dos outputs das crews.
        
        Args:
            flow_state: Estado do fluxo com todos os outputs
            
        Returns:
            Questão jurídica completa
        """
        # Esta implementação agora é simplificada pois usamos o resultado direto da FormatterCrew
        # Este método só é chamado em casos especiais de fallback
        
        # Criar uma questão básica como fallback
        from datetime import datetime
        import uuid
        
        questao = QuestaoJuridica(
            id_questao=str(uuid.uuid4())[:8],
            id_materia=flow_state.id_materia or "GERAL",
            disciplina=flow_state.disciplina or "Direito Civil",
            texto_apoio="Texto de apoio gerado automaticamente",
            tipo_texto_apoio="Contextualização",
            perguntas=["Pergunta exemplo gerada automaticamente"],
            perguntas_com_respostas=[{
                "pergunta": "Pergunta exemplo", 
                "padrao_resposta": "Resposta exemplo"
            }],
            padrao_resposta_geral="Padrão de resposta geral exemplo",
            topicos_avaliacao=[{
                "topico_principal": "Tópico exemplo",
                "subtopicos": ["Subtópico exemplo"],
                "relevancia": "Baixa"
            }],
            referencias_legais=[{
                "tipo": "Lei",
                "numero": "10406",
                "ano": "2002",
                "artigo": "Art. 1º",
                "descricao": "Código Civil"
            }],
            fontes_consultadas=["Fontes exemplo"],
            quesitos_fixos={},
            quesitos_especificos=[],
            nivel_complexidade="Básico",
            score_qualidade=0.5,
            cobertura_topicos=0.5,
            tempo_geracao=getattr(flow_state.metadata, 'total_duration', 0),
            tokens_utilizados=getattr(flow_state.metadata, 'total_tokens_used', 0),
            validacao_estrutural=False,
            data_geracao=datetime.now().isoformat(),
            versao_sistema="1.0.0"
        )
        
        return questao
    
    def _salvar_questao(self, questao: QuestaoJuridica) -> str:
        """
        Salva a questão gerada em arquivo.
        
        Args:
            questao: Questão a ser salva
            
        Returns:
            Caminho do arquivo salvo
        """
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"questao_{questao.disciplina.replace(' ', '_')}_{timestamp}.json"
        filepath = self.output_dir / filename
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(questao.model_dump(), f, indent=2, ensure_ascii=False, default=str)
            
            self.logger.info(f"Questão salva em: {filepath}")
            return str(filepath)
            
        except Exception as e:
            self.logger.error(f"Erro ao salvar questão: {e}")
            return ""
    
    def _atualizar_estatisticas(self, duracao: Optional[float]):
        """
        Atualiza estatísticas de execução.
        
        Args:
            duracao: Duração da execução em segundos
        """
        if duracao is not None:
            total = self.execution_stats["total_executions"]
            current_avg = self.execution_stats["average_duration"]
            
            # Calcular nova média
            new_avg = ((current_avg * (total - 1)) + duracao) / total
            self.execution_stats["average_duration"] = new_avg 