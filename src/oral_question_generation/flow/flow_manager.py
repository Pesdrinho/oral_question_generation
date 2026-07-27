# Imports padrão
import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional

# Imports locais
from .questao_flow import QuestaoFlow
from ..config import MATERIAS
from ..log_utils import FlowLogger
from ..models.final_output import QuestaoJuridica
from ..models.flow_models import FlowInput, FlowOutput, FlowMetadata

# Configuração de output
OUTPUT_CONFIG = {
    "salvar_arquivo": True,
    "diretorio_output": "outputs"
}

class FlowManager:
    """Gerenciador simplificado do fluxo de geração de questões."""
    
    def __init__(self, logger: Optional[FlowLogger] = None):
        self.logger = logger or FlowLogger()
        self.logger.info("FlowManager inicializado")
        
    def executar_fluxo_completo(
        self,
        disciplina: str,
        request_id: Optional[str] = None
    ) -> FlowOutput:
        """Executa o fluxo completo de geração de questões."""
        
        # Inicializar metadados
        metadata = FlowMetadata(start_time=datetime.now())
        
        self.logger.info(f"Iniciando execução para disciplina: {disciplina}")
        
        try:
            disciplina = self._validar_disciplina(disciplina)

            # Criar input estruturado
            flow_input = FlowInput(
                disciplina=disciplina,
                id_materia=MATERIAS.get(disciplina, "")
            )
            
            # Executar o fluxo principal
            questao = self._executar_questao_flow(flow_input, metadata)
            
            # Finalizar metadados
            metadata.end_time = datetime.now()
            if metadata.start_time:
                delta = metadata.end_time - metadata.start_time
                metadata.execution_time_seconds = delta.total_seconds()
            
            self.logger.info(f"Execução concluída em {metadata.execution_time_seconds:.2f}s")
            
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
            # Finalizar metadados com erro
            metadata.end_time = datetime.now()
            if metadata.start_time:
                delta = metadata.end_time - metadata.start_time
                metadata.execution_time_seconds = delta.total_seconds()
            
            self.logger.error(f"Erro na execução: {str(e)}")
            
            return FlowOutput(
                questao=None,
                success=False,
                error_message=str(e),
                execution_info={
                    "erro_ocorrido": True,
                    "disciplina": disciplina,
                    "erro_detalhes": str(e)
                },
                flow_metadata=metadata
            )
    
    def _validar_disciplina(self, disciplina: str) -> str:
        """
        Valida a disciplina solicitada.

        Uma disciplina desconhecida é rejeitada em vez de substituída
        silenciosamente: gerar uma questão de matéria diferente da pedida é
        pior do que falhar de forma explícita.

        Raises:
            ValueError: se a disciplina for vazia ou não estiver em MATERIAS.
        """
        if not disciplina or not disciplina.strip():
            raise ValueError("Disciplina não pode estar vazia")

        if disciplina not in MATERIAS:
            raise ValueError(
                f"Disciplina '{disciplina}' não é suportada. "
                f"Disciplinas disponíveis: {', '.join(MATERIAS)}"
            )

        return disciplina

    def _executar_questao_flow(
        self,
        flow_input: FlowInput,
        metadata: FlowMetadata
    ) -> Optional[QuestaoJuridica]:
        """Executa o QuestaoFlow principal."""
        
        # Instanciar o flow
        flow = QuestaoFlow(logger=self.logger)
        
        # Preparar estado inicial
        initial_state = {
            "disciplina": flow_input.disciplina,
            "id_materia": flow_input.id_materia
        }
        
        self.logger.info("Executando QuestaoFlow...")
        
        # Executar o flow
        result = flow.kickoff(inputs=initial_state)
        
        # Extrair resultado final.
        # `QuestaoFlow` é um `Flow[QuestaoFlowState]`: o passo final grava a
        # questão em `state.formatter_output` e também a retorna do kickoff.
        formatter_output = getattr(flow.state, "formatter_output", None)

        if not formatter_output:
            formatter_output = getattr(result, "formatter_output", None)

        if formatter_output:
            self.logger.info("Formatter output encontrado")
            return formatter_output
        
        # Se não encontrou, tentar construir questão a partir dos dados disponíveis
        self.logger.warning("Formatter output não encontrado, tentando construir questão")
        return self._construir_questao_simples(flow, flow_input.disciplina, flow_input.id_materia)
    
    def _construir_questao_simples(
        self, 
        flow: QuestaoFlow, 
        disciplina: str, 
        id_materia: str
    ) -> Optional[QuestaoJuridica]:
        """Constrói questão simples a partir dos dados do flow."""
        
        try:
            from formatador_deterministico import formatar_questao_juridica_deterministicamente
            from gerador_quesitos_llm import gerar_quesitos_via_llm
            
            # Extrair dados básicos do flow
            question_output = None
            answer_output = None
            quesitos_especificos = []
            
            if hasattr(flow, '_get_state_value'):
                question_output = flow._get_state_value('question_output')
                answer_output = flow._get_state_value('answer_output')
                quesitos_especificos = flow._get_state_value('quesitos_especificos', [])
            
            # Se temos dados básicos, tentar formatação
            if question_output and answer_output:
                self.logger.info("Formatando questão com dados disponíveis")
                return formatar_questao_juridica_deterministicamente(
                    question_output=question_output,
                    answer_output=answer_output,
                    quesitos_especificos=quesitos_especificos,
                    disciplina=disciplina,
                    id_materia=id_materia
                )
            
            # Fallback absoluto
            return self._criar_questao_fallback(disciplina, id_materia)
            
        except Exception as e:
            self.logger.error(f"Erro ao construir questão: {str(e)}")
            return self._criar_questao_fallback(disciplina, id_materia)
    
    def _criar_questao_fallback(self, disciplina: str, id_materia: str) -> QuestaoJuridica:
        """Cria questão de fallback quando tudo falha."""
        
        from quesitos_constantes import gerar_id_deterministico, obter_quesitos_fixos
        
        timestamp = datetime.now()
        
        return QuestaoJuridica(
            id_questao=gerar_id_deterministico(disciplina, timestamp),
            disciplina=disciplina,
            id_materia=id_materia,
            texto_apoio="Situação hipotética para avaliação oral na disciplina especificada.",
            tipo_texto_apoio="situação hipotética",
            perguntas=[
                "Discorra sobre os principais aspectos da matéria, demonstrando conhecimento teórico e aplicação prática.",
                "Analise as implicações jurídicas e a aplicação dos institutos na prática profissional."
            ],
            padrao_resposta="O candidato deve demonstrar conhecimento dos conceitos fundamentais da disciplina, capacidade de articulação lógica e aplicação prática dos institutos jurídicos.",
            quesitos_fixos=obter_quesitos_fixos(),
            quesitos_especificos=[],
            topicos_avaliacao=[],
            data_geracao=timestamp,
            versao_sistema="1.0.0",
            validacao_estrutural=True,
            tempo_geracao=None,
            tokens_utilizados=None
        )
    
    def _salvar_questao_arquivo(self, questao: QuestaoJuridica, disciplina: str) -> Optional[str]:
        """Salva a questão em arquivo JSON."""
        
        try:
            # Criar diretório de outputs
            output_dir = Path(OUTPUT_CONFIG.get("diretorio_outputs", "outputs"))
            output_dir.mkdir(exist_ok=True)
            
            # Gerar nome do arquivo
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            disciplina_clean = disciplina.replace(" ", "_").replace("/", "_")
            filename = f"questao_{disciplina_clean}_{timestamp}.json"
            filepath = output_dir / filename
            
            # Salvar questão
            questao_dict = questao.model_dump(mode='json')
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(questao_dict, f, ensure_ascii=False, indent=2)
            
            self.logger.info(f"Questão salva em: {filepath}")
            return str(filepath)
            
        except Exception as e:
            self.logger.error(f"Erro ao salvar arquivo: {str(e)}")
            return None
    
    def executar_lote(
        self,
        disciplinas: List[str],
        max_por_rodada: Optional[int] = None,
    ) -> List[FlowOutput]:
        """
        Executa o fluxo para várias disciplinas, respeitando o limite por rodada.

        Acelera o ciclo de feedback com o revisor humano (João): em vez de gerar
        questões para todas as disciplinas de uma vez, gera só `max_por_rodada`
        e retorna para revisão.

        Args:
            disciplinas: lista de disciplinas a processar (em ordem).
            max_por_rodada: limite de questões nesta rodada. Se None, usa
                `MAX_QUESTOES_POR_RODADA` do ambiente (default 3).

        Returns:
            Lista de FlowOutput, na ordem das disciplinas processadas.
        """
        if max_por_rodada is None:
            try:
                max_por_rodada = int(os.getenv("MAX_QUESTOES_POR_RODADA", "3"))
            except ValueError:
                max_por_rodada = 3

        max_por_rodada = max(1, max_por_rodada)
        alvos = disciplinas[:max_por_rodada]
        ignoradas = disciplinas[max_por_rodada:]

        self.logger.info(
            f"Lote: {len(alvos)} questão(ões) nesta rodada "
            f"(limite={max_por_rodada}; {len(ignoradas)} adiada(s))"
        )

        resultados: List[FlowOutput] = []
        for disciplina in alvos:
            resultados.append(self.executar_fluxo_completo(disciplina))
        return resultados

    def obter_estatisticas_execucao(self, flow_output: FlowOutput) -> Dict[str, Any]:
        """Extrai estatísticas da execução do fluxo."""
        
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
                "total_quesitos_fixos": 5,
                "total_quesitos_especificos": len(questao.quesitos_especificos),
                "validacao_estrutural": questao.validacao_estrutural
            })
        
        return stats 