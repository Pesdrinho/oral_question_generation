"""
Logger principal para o fluxo de execução do sistema.

Gerencia logging estruturado com diferentes níveis e formatação
específica para o contexto de geração de questões jurídicas.
"""

import logging
import json
import os
from datetime import datetime
from typing import Dict, Any, Optional, Union
from pathlib import Path

from ..models.flow_models import FlowState, ExecutionStep, CrewType

class FlowLogger:
    """
    Logger principal para o fluxo de execução.
    
    Fornece logging estruturado com context específico para
    crews, steps e dados intermediários.
    """
    
    def __init__(
        self, 
        name: str = "questao_flow",
        log_level: str = "INFO",
        log_dir: str = "logs",
        save_intermediate: bool = True
    ):
        """
        Inicializa o FlowLogger.
        
        Args:
            name: Nome do logger
            log_level: Nível de logging (DEBUG, INFO, WARNING, ERROR)
            log_dir: Diretório para salvar logs
            save_intermediate: Se deve salvar dados intermediários
        """
        self.name = name
        self.log_dir = Path(log_dir)
        self.save_intermediate = save_intermediate
        
        # Criar diretório de logs se não existir
        self.log_dir.mkdir(exist_ok=True)
        
        # Configurar logger
        self.logger = self._setup_logger(log_level)
        
        # Arquivo para dados intermediários
        self.intermediate_dir = self.log_dir / "intermediate"
        if self.save_intermediate:
            self.intermediate_dir.mkdir(exist_ok=True)
    
    def _setup_logger(self, log_level: str) -> logging.Logger:
        """Configura o logger com formatação estruturada."""
        logger = logging.getLogger(self.name)
        logger.setLevel(getattr(logging, log_level.upper()))
        
        # Evitar duplicação de handlers
        if logger.handlers:
            return logger
        
        # Handler para arquivo
        log_file = self.log_dir / f"{self.name}_{datetime.now().strftime('%Y%m%d')}.log"
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(getattr(logging, log_level.upper()))
        
        # Handler para console
        console_handler = logging.StreamHandler()
        console_handler.setLevel(getattr(logging, log_level.upper()))
        
        # Formatador estruturado
        formatter = logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(name)s | %(funcName)s:%(lineno)d | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        
        file_handler.setFormatter(formatter)
        console_handler.setFormatter(formatter)
        
        logger.addHandler(file_handler)
        logger.addHandler(console_handler)
        
        return logger
    
    def flow_started(self, flow_state: FlowState):
        """Log do início do fluxo."""
        # Verificar valores antes de formatar
        state_id = getattr(flow_state, 'state_id', 'unknown')
        disciplina = getattr(flow_state, 'disciplina', 'N/A')
        id_materia = getattr(flow_state, 'id_materia', '') or 'N/A'
        
        self.logger.info(
            f"🚀 FLUXO INICIADO | "
            f"ID: {state_id} | "
            f"Disciplina: {disciplina} | "
            f"Matéria: {id_materia}"
        )
        
        if self.save_intermediate:
            self._save_state_snapshot(flow_state, "flow_start")
    
    def flow_completed(self, flow_state: FlowState):
        """Log da conclusão do fluxo."""
        # Verificar valores antes de formatar
        state_id = getattr(flow_state, 'state_id', 'unknown')
        
        duration = None
        if (hasattr(flow_state, 'metadata') and flow_state.metadata and
            hasattr(flow_state.metadata, 'execution_end') and flow_state.metadata.execution_end and
            hasattr(flow_state.metadata, 'execution_start') and flow_state.metadata.execution_start):
            duration = (flow_state.metadata.execution_end - flow_state.metadata.execution_start).total_seconds()
        
        duration_str = f"{duration:.2f}s" if duration is not None else "N/A"
        
        tokens_used = 0
        if (hasattr(flow_state, 'metadata') and flow_state.metadata and
            hasattr(flow_state.metadata, 'total_tokens_used')):
            tokens_used = flow_state.metadata.total_tokens_used or 0
        
        is_completed = getattr(flow_state, 'is_completed', False)
        has_errors = getattr(flow_state, 'has_errors', True)
        
        self.logger.info(
            f"✅ FLUXO CONCLUÍDO | "
            f"ID: {state_id} | "
            f"Duração: {duration_str} | "
            f"Tokens: {tokens_used} | "
            f"Sucesso: {is_completed and not has_errors}"
        )
        
        if self.save_intermediate:
            self._save_state_snapshot(flow_state, "flow_complete")
    
    def step_started(self, step: ExecutionStep, flow_state: FlowState):
        """Log do início de uma etapa."""
        # Verificar valores antes de formatar
        crew_type = getattr(step, 'crew_type', None)
        crew_type_str = crew_type.value if crew_type and hasattr(crew_type, 'value') else 'unknown'
        step_id = getattr(step, 'step_id', 'unknown')
        state_id = getattr(flow_state, 'state_id', 'unknown')
        
        self.logger.info(
            f"🔄 ETAPA INICIADA | "
            f"Crew: {crew_type_str} | "
            f"Step ID: {step_id} | "
            f"Flow: {state_id}"
        )
        
        # Log dos dados de entrada (sem mostrar conteúdo completo)
        if hasattr(step, 'input_data') and step.input_data:
            input_summary = self._summarize_data(step.input_data)
            self.logger.debug(f"📥 Input Data Summary: {input_summary}")
    
    def step_completed(self, step: ExecutionStep, flow_state: FlowState, output_data: Dict[str, Any]):
        """Log da conclusão de uma etapa."""
        # Verificar valores antes de formatar
        crew_type = getattr(step, 'crew_type', None)
        crew_type_str = crew_type.value if crew_type and hasattr(crew_type, 'value') else 'unknown'
        
        duration = getattr(step, 'duration_seconds', 0) or 0
        tokens_used = getattr(step, 'tokens_used', 0) or 0
        
        status = getattr(step, 'status', None)
        status_str = status.value if status and hasattr(status, 'value') else 'unknown'
        
        self.logger.info(
            f"✅ ETAPA CONCLUÍDA | "
            f"Crew: {crew_type_str} | "
            f"Duração: {duration:.2f}s | "
            f"Tokens: {tokens_used} | "
            f"Status: {status_str}"
        )
        
        # Log do resumo dos dados de saída
        output_summary = self._summarize_data(output_data)
        self.logger.debug(f"📤 Output Data Summary: {output_summary}")
        
        if self.save_intermediate:
            self._save_step_data(step, output_data, getattr(flow_state, 'state_id', 'unknown'))
    
    def step_failed(self, step: ExecutionStep, flow_state: FlowState, error: str):
        """Log de falha em uma etapa."""
        # Verificar valores antes de formatar
        crew_type = getattr(step, 'crew_type', None)
        crew_type_str = crew_type.value if crew_type and hasattr(crew_type, 'value') else 'unknown'
        step_id = getattr(step, 'step_id', 'unknown')
        retry_count = getattr(step, 'retry_count', 0) or 0
        
        self.logger.error(
            f"❌ ETAPA FALHOU | "
            f"Crew: {crew_type_str} | "
            f"Step ID: {step_id} | "
            f"Erro: {error} | "
            f"Retry: {retry_count}"
        )
        
        if self.save_intermediate:
            self._save_error_data(step, error, getattr(flow_state, 'state_id', 'unknown'))
    
    def data_transfer(self, source: str, target: str, data: Any, flow_id: str):
        """Log da transferência de dados entre componentes."""
        data_summary = self._summarize_data(data)
        
        self.logger.info(
            f"📡 TRANSFERÊNCIA DE DADOS | "
            f"{source} → {target} | "
            f"Tipo: {type(data).__name__} | "
            f"Resumo: {data_summary} | "
            f"Flow: {flow_id}"
        )
        
        if self.save_intermediate:
            self._save_transfer_data(source, target, data, flow_id)
    
    def validation_result(self, validation_type: str, success: bool, details: str, flow_id: str):
        """Log de resultados de validação."""
        status = "✅ PASSOU" if success else "❌ FALHOU"
        
        self.logger.info(
            f"🔍 VALIDAÇÃO | "
            f"Tipo: {validation_type} | "
            f"Status: {status} | "
            f"Detalhes: {details} | "
            f"Flow: {flow_id}"
        )
    
    def _summarize_data(self, data: Any) -> str:
        """Cria um resumo dos dados para logging."""
        if data is None:
            return "None"
        
        if isinstance(data, dict):
            keys = list(data.keys())[:5]  # Primeiras 5 chaves
            return f"Dict({len(data)} keys: {keys})"
        
        if isinstance(data, list):
            return f"List({len(data)} items)"
        
        if isinstance(data, str):
            return f"String({len(data)} chars)"
        
        if hasattr(data, 'model_dump'):  # Pydantic model
            return f"{type(data).__name__}(Pydantic)"
        
        return f"{type(data).__name__}"
    
    def _save_state_snapshot(self, flow_state: FlowState, suffix: str):
        """Salva snapshot do estado do fluxo."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"state_{flow_state.state_id}_{suffix}_{timestamp}.json"
        filepath = self.intermediate_dir / filename
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(flow_state.model_dump(), f, indent=2, default=str)
            
            self.logger.debug(f"💾 Estado salvo: {filename}")
        except Exception as e:
            self.logger.error(f"❌ Erro ao salvar estado: {e}")
    
    def _save_step_data(self, step: ExecutionStep, output_data: Dict[str, Any], flow_id: str):
        """Salva dados de uma etapa específica."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"step_{step.crew_type.value}_{step.step_id}_{timestamp}.json"
        filepath = self.intermediate_dir / filename
        
        step_data = {
            "step_info": step.model_dump(),
            "output_data": output_data,
            "flow_id": flow_id
        }
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(step_data, f, indent=2, default=str)
            
            self.logger.debug(f"💾 Dados da etapa salvos: {filename}")
        except Exception as e:
            self.logger.error(f"❌ Erro ao salvar dados da etapa: {e}")
    
    def _save_transfer_data(self, source: str, target: str, data: Any, flow_id: str):
        """Salva dados de transferência entre componentes."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"transfer_{source}_to_{target}_{timestamp}.json"
        filepath = self.intermediate_dir / filename
        
        transfer_data = {
            "source": source,
            "target": target,
            "timestamp": timestamp,
            "flow_id": flow_id,
            "data": data if isinstance(data, (dict, list, str, int, float, bool)) else str(data)
        }
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(transfer_data, f, indent=2, default=str)
            
            self.logger.debug(f"💾 Transferência salva: {filename}")
        except Exception as e:
            self.logger.error(f"❌ Erro ao salvar transferência: {e}")
    
    def _save_error_data(self, step: ExecutionStep, error: str, flow_id: str):
        """Salva dados de erro para debugging."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"error_{step.crew_type.value}_{step.step_id}_{timestamp}.json"
        filepath = self.intermediate_dir / filename
        
        error_data = {
            "step_info": step.model_dump(),
            "error_message": error,
            "flow_id": flow_id,
            "timestamp": timestamp
        }
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(error_data, f, indent=2, default=str)
            
            self.logger.debug(f"💾 Erro salvo: {filename}")
        except Exception as e:
            self.logger.error(f"❌ Erro ao salvar dados de erro: {e}")
    
    # Métodos de conveniência para diferentes níveis
    def debug(self, message: str):
        """Log de debug."""
        self.logger.debug(message)
    
    def info(self, message: str):
        """Log de informação."""
        self.logger.info(message)
    
    def warning(self, message: str):
        """Log de aviso."""
        self.logger.warning(message)
    
    def error(self, message: str):
        """Log de erro."""
        self.logger.error(message) 