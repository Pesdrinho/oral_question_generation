# Imports padrão
import json
import logging
import os
import sys
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

# Imports de terceiros
from pydantic import BaseModel, Field


class LogLevel(Enum):
    """Níveis de log customizados."""
    TRACE = 5
    DEBUG = 10
    INFO = 20
    WARNING = 30
    ERROR = 40
    CRITICAL = 50

class LogContext(BaseModel):
    """Contexto estruturado para logging."""
    
    correlation_id: Optional[str] = Field(default=None, description="ID de correlação para rastreamento")
    user_id: Optional[str] = Field(default=None, description="ID do usuário")
    session_id: Optional[str] = Field(default=None, description="ID da sessão")
    request_id: Optional[str] = Field(default=None, description="ID da requisição")
    component: Optional[str] = Field(default=None, description="Componente que gerou o log")
    operation: Optional[str] = Field(default=None, description="Operação sendo executada")
    disciplina: Optional[str] = Field(default=None, description="Disciplina jurídica em processamento")
    step: Optional[str] = Field(default=None, description="Etapa do fluxo")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Metadados adicionais")

class StructuredLogRecord(BaseModel):
    """Registro de log estruturado."""
    
    timestamp: datetime = Field(default_factory=datetime.now)
    level: str = Field(description="Nível do log")
    message: str = Field(description="Mensagem do log")
    logger_name: str = Field(description="Nome do logger")
    module: Optional[str] = Field(default=None, description="Módulo de origem")
    function: Optional[str] = Field(default=None, description="Função de origem")
    line_number: Optional[int] = Field(default=None, description="Número da linha")
    context: Optional[LogContext] = Field(default=None, description="Contexto do log")
    extra_data: Dict[str, Any] = Field(default_factory=dict, description="Dados extras")
    exception_info: Optional[str] = Field(default=None, description="Informações de exceção")

class FlowLogger:
    """
    Logger principal para o fluxo de execução.
    
    Fornece logging estruturado, contextual e configurável
    para todo o sistema de geração de questões jurídicas.
    """
    
    def __init__(
        self, 
        name: str = "oral_question_generation",
        level: Union[str, int] = logging.INFO,
        log_dir: Optional[str] = None,
        structured_logging: bool = True,
        console_output: bool = True,
        file_output: bool = True,
        max_file_size: int = 10 * 1024 * 1024,  # 10MB
        backup_count: int = 5,
        context: Optional[LogContext] = None
    ):
        self.name = name
        self.structured_logging = structured_logging
        self.context = context or LogContext()
        self.log_records: List[StructuredLogRecord] = []
        self.max_records = 1000
        
        # Configurar logger base
        self.logger = logging.getLogger(name)
        self.logger.setLevel(level)
        
        # Limpar handlers existentes para evitar duplicação
        self.logger.handlers.clear()
        
        # Configurar formatters
        self._setup_formatters()
        
        # Configurar handlers
        if console_output:
            self._setup_console_handler()
        
        if file_output:
            self._setup_file_handler(log_dir, max_file_size, backup_count)
        
        # Adicionar handler personalizado para captura estruturada
        if structured_logging:
            self._setup_structured_handler()
        
        # Log inicial
        self.info("FlowLogger initialized", extra={"config": {
            "structured_logging": structured_logging,
            "console_output": console_output,
            "file_output": file_output,
            "level": level
        }})
    
    def _setup_formatters(self):
        """Configura formatters para diferentes tipos de output."""
        
        # Formatter para console (mais limpo)
        self.console_formatter = logging.Formatter(
            fmt='%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        
        # Formatter para arquivo (mais detalhado)
        self.file_formatter = logging.Formatter(
            fmt='%(asctime)s | %(levelname)-8s | %(name)s | %(funcName)s:%(lineno)d | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        
        # Formatter para logs estruturados (JSON)
        self.json_formatter = JsonFormatter()
    
    def _setup_console_handler(self):
        """Configura handler para saída no console."""
        
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(self.console_formatter)
        
        # Filtro para cores no console (se suportado)
        if hasattr(sys.stdout, 'isatty') and sys.stdout.isatty():
            console_handler.addFilter(ColorLogFilter())
        
        self.logger.addHandler(console_handler)
    
    def _setup_file_handler(self, log_dir: Optional[str], max_file_size: int, backup_count: int):
        """Configura handler para saída em arquivo."""
        
        from logging.handlers import RotatingFileHandler
        
        # Determinar diretório de logs
        if log_dir is None:
            log_dir = os.path.join(os.getcwd(), "logs")
        
        # Criar diretório se não existir
        Path(log_dir).mkdir(parents=True, exist_ok=True)
        
        # Configurar arquivo de log principal
        log_file = os.path.join(log_dir, f"{self.name}.log")
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=max_file_size,
            backupCount=backup_count,
            encoding='utf-8'
        )
        file_handler.setFormatter(self.file_formatter)
        
        self.logger.addHandler(file_handler)
        
        # Configurar arquivo de log estruturado (JSON)
        if self.structured_logging:
            json_log_file = os.path.join(log_dir, f"{self.name}_structured.log")
            json_handler = RotatingFileHandler(
                json_log_file,
                maxBytes=max_file_size,
                backupCount=backup_count,
                encoding='utf-8'
            )
            json_handler.setFormatter(self.json_formatter)
            self.logger.addHandler(json_handler)
    
    def _setup_structured_handler(self):
        """Configura handler para captura estruturada em memória."""
        
        class StructuredMemoryHandler(logging.Handler):
            def __init__(self, flow_logger):
                super().__init__()
                self.flow_logger = flow_logger
            
            def emit(self, record):
                self.flow_logger._add_structured_record(record)
        
        structured_handler = StructuredMemoryHandler(self)
        self.logger.addHandler(structured_handler)
    
    def _add_structured_record(self, record: logging.LogRecord):
        """Adiciona registro estruturado à memória."""
        
        # Extrair informações do record
        structured_record = StructuredLogRecord(
            level=record.levelname,
            message=record.getMessage(),
            logger_name=record.name,
            module=getattr(record, 'module', None),
            function=getattr(record, 'funcName', None),
            line_number=getattr(record, 'lineno', None),
            context=self.context,
            extra_data=getattr(record, 'extra_data', {}),
            exception_info=record.exc_text if record.exc_info else None
        )
        
        self.log_records.append(structured_record)
        
        # Limitar número de registros em memória
        if len(self.log_records) > self.max_records:
            self.log_records = self.log_records[-self.max_records:]
    
    def set_context(self, **kwargs):
        """Define contexto para logs subsequentes."""
        
        for key, value in kwargs.items():
            if hasattr(self.context, key):
                setattr(self.context, key, value)
            else:
                self.context.metadata[key] = value
    
    def update_context(self, context: LogContext):
        """Atualiza contexto completo."""
        self.context = context
    
    def with_context(self, **kwargs) -> 'FlowLogger':
        """Retorna novo logger com contexto temporário."""
        
        new_context = LogContext(**self.context.model_dump())
        for key, value in kwargs.items():
            if hasattr(new_context, key):
                setattr(new_context, key, value)
            else:
                new_context.metadata[key] = value
        
        new_logger = FlowLogger(
            name=f"{self.name}.contextualized",
            level=self.logger.level,
            structured_logging=self.structured_logging,
            context=new_context
        )
        
        return new_logger
    
    def trace(self, message: str, **kwargs):
        """Log nivel TRACE (mais detalhado que DEBUG)."""
        self._log(LogLevel.TRACE.value, message, **kwargs)
    
    def debug(self, message: str, **kwargs):
        """Log nivel DEBUG."""
        self._log(logging.DEBUG, message, **kwargs)
    
    def info(self, message: str, **kwargs):
        """Log nivel INFO."""
        self._log(logging.INFO, message, **kwargs)
    
    def warning(self, message: str, **kwargs):
        """Log nivel WARNING."""
        self._log(logging.WARNING, message, **kwargs)
    
    def error(self, message: str, **kwargs):
        """Log nivel ERROR."""
        self._log(logging.ERROR, message, **kwargs)
    
    def critical(self, message: str, **kwargs):
        """Log nivel CRITICAL."""
        self._log(logging.CRITICAL, message, **kwargs)
    
    def _log(self, level: int, message: str, **kwargs):
        """Método interno para logging com contexto."""
        
        # Adicionar contexto aos kwargs
        extra_data = kwargs.pop('extra', {})
        extra_data.update(kwargs)
        
        # Incluir contexto atual
        if self.context:
            extra_data['context'] = self.context.model_dump()
        
        self.logger.log(level, message, extra={'extra_data': extra_data})
    
    def log_step_start(self, step_name: str, **kwargs):
        """Log específico para início de etapa."""
        
        self.set_context(step=step_name, operation="step_start")
        self.info(f"🚀 Iniciando etapa: {step_name}", **kwargs)
    
    def log_step_end(self, step_name: str, duration: Optional[float] = None, **kwargs):
        """Log específico para fim de etapa."""
        
        self.set_context(step=step_name, operation="step_end")
        duration_msg = f" (duração: {duration:.2f}s)" if duration else ""
        self.info(f"✅ Etapa concluída: {step_name}{duration_msg}", **kwargs)
    
    def log_step_error(self, step_name: str, error: Exception, **kwargs):
        """Log específico para erro em etapa."""
        
        self.set_context(step=step_name, operation="step_error")
        self.error(f"❌ Erro na etapa {step_name}: {str(error)}", 
                  extra={"error_type": type(error).__name__, "error_details": str(error)}, **kwargs)
    
    def log_llm_call(self, provider: str, model: str, tokens_used: Optional[int] = None, **kwargs):
        """Log específico para chamadas LLM."""
        
        self.set_context(operation="llm_call")
        tokens_msg = f" (tokens: {tokens_used})" if tokens_used else ""
        self.info(f"🤖 Chamada LLM: {provider}/{model}{tokens_msg}", 
                 extra={"llm_provider": provider, "llm_model": model, "tokens": tokens_used}, **kwargs)
    
    def log_data_validation(self, data_type: str, validation_result: bool, **kwargs):
        """Log específico para validação de dados."""
        
        self.set_context(operation="data_validation")
        status = "✅ válido" if validation_result else "❌ inválido"
        self.info(f"📋 Validação {data_type}: {status}", 
                 extra={"data_type": data_type, "valid": validation_result}, **kwargs)
    
    def log_performance_metric(self, metric_name: str, value: Union[int, float], unit: str = "", **kwargs):
        """Log específico para métricas de performance."""
        
        self.set_context(operation="performance_metric")
        self.info(f"📊 Métrica {metric_name}: {value}{unit}", 
                 extra={"metric_name": metric_name, "metric_value": value, "metric_unit": unit}, **kwargs)
    
    def get_logs_summary(self) -> Dict[str, Any]:
        """Retorna resumo dos logs capturados."""
        
        if not self.log_records:
            return {"total_logs": 0, "levels": {}, "recent_logs": []}
        
        # Contar por nível
        levels = {}
        for record in self.log_records:
            level = record.level
            levels[level] = levels.get(level, 0) + 1
        
        # Logs mais recentes
        recent_logs = [
            {
                "timestamp": record.timestamp.isoformat(),
                "level": record.level,
                "message": record.message,
                "function": record.function
            }
            for record in self.log_records[-10:]
        ]
        
        return {
            "total_logs": len(self.log_records),
            "levels": levels,
            "recent_logs": recent_logs,
            "time_span": {
                "first": self.log_records[0].timestamp.isoformat(),
                "last": self.log_records[-1].timestamp.isoformat()
            } if self.log_records else None
        }
    
    def export_logs(self, format: str = "json", file_path: Optional[str] = None) -> Optional[str]:
        """Exporta logs para arquivo."""
        
        if not self.log_records:
            self.warning("Nenhum log para exportar")
            return None
        
        if file_path is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            file_path = f"logs_export_{timestamp}.{format}"
        
        try:
            if format.lower() == "json":
                data = [record.model_dump() for record in self.log_records]
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=2, default=str)
            
            elif format.lower() == "csv":
                import csv
                with open(file_path, 'w', newline='', encoding='utf-8') as f:
                    if self.log_records:
                        writer = csv.DictWriter(f, fieldnames=self.log_records[0].model_dump().keys())
                        writer.writeheader()
                        for record in self.log_records:
                            writer.writerow(record.model_dump())
            
            else:
                raise ValueError(f"Formato não suportado: {format}")
            
            self.info(f"Logs exportados para: {file_path}")
            return file_path
            
        except Exception as e:
            self.error(f"Erro ao exportar logs: {str(e)}")
            return None
    
    def clear_logs(self):
        """Limpa logs da memória."""
        self.log_records.clear()
        self.info("Cache de logs limpo")

class JsonFormatter(logging.Formatter):
    """Formatter para output JSON estruturado."""
    
    def format(self, record: logging.LogRecord) -> str:
        """Formata record como JSON."""
        
        log_data = {
            "timestamp": datetime.fromtimestamp(record.created).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module if hasattr(record, 'module') else None,
            "function": record.funcName,
            "line": record.lineno,
            "extra": getattr(record, 'extra_data', {})
        }
        
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)
        
        return json.dumps(log_data, ensure_ascii=False, default=str)

class ColorLogFilter(logging.Filter):
    """Filtro para adicionar cores aos logs no console."""
    
    COLORS = {
        'DEBUG': '\033[36m',      # Cyan
        'INFO': '\033[32m',       # Green
        'WARNING': '\033[33m',    # Yellow
        'ERROR': '\033[31m',      # Red
        'CRITICAL': '\033[41m',   # Red background
        'RESET': '\033[0m'        # Reset
    }
    
    def filter(self, record: logging.LogRecord) -> bool:
        """Adiciona cores ao record."""
        
        level_color = self.COLORS.get(record.levelname, '')
        reset_color = self.COLORS['RESET']
        
        # Colorir o nível
        record.levelname = f"{level_color}{record.levelname}{reset_color}"
        
        return True

# Instância global para uso conveniente
global_logger = FlowLogger()

# Funções de conveniência
def get_logger(name: str = None) -> FlowLogger:
    """Obtém logger com nome específico."""
    if name:
        return FlowLogger(name=f"oral_question_generation.{name}")
    return global_logger

def log_info(message: str, **kwargs):
    """Função de conveniência para log info."""
    global_logger.info(message, **kwargs)

def log_error(message: str, **kwargs):
    """Função de conveniência para log error."""
    global_logger.error(message, **kwargs)

def log_debug(message: str, **kwargs):
    """Função de conveniência para log debug."""
    global_logger.debug(message, **kwargs) 