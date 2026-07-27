"""
Sistema centralizado de tratamento de erros para o sistema de geração de questões jurídicas.

Este módulo fornece classes e utilitários para tratamento consistente de erros,
logging estruturado e recuperação graceful de falhas.
"""

# Imports padrão
import json
import logging
import traceback
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Union, Callable
from functools import wraps

# Imports de terceiros
from pydantic import BaseModel, Field

# Imports locais
from ..log_utils.flow_logger import FlowLogger

class HandlerSeverity(Enum):
    """
    Níveis de severidade do `ErrorHandler`.

    Escala própria (LOW..CRITICAL), distinta de
    `models.error_flags.ErrorSeverity` (WARNING/ERROR/CRITICAL), que classifica
    falhas de ferramenta no pipeline. Os nomes eram idênticos e colidiam em
    imports; são conceitos diferentes e permanecem separados de propósito.
    """
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

class ErrorCategory(Enum):
    """Categorias de erro para classificação."""
    VALIDATION = "validation"
    LLM_API = "llm_api"
    DATA_PROCESSING = "data_processing"
    NETWORK = "network"
    FILE_SYSTEM = "file_system"
    CONFIGURATION = "configuration"
    BUSINESS_LOGIC = "business_logic"
    UNKNOWN = "unknown"

class ErrorContext(BaseModel):
    """Contexto detalhado de um erro para debugging e análise."""
    
    timestamp: datetime = Field(default_factory=datetime.now)
    function_name: Optional[str] = Field(default=None)
    module_name: Optional[str] = Field(default=None)
    input_data: Optional[Dict[str, Any]] = Field(default=None)
    system_state: Optional[Dict[str, Any]] = Field(default=None)
    user_context: Optional[Dict[str, Any]] = Field(default=None)
    correlation_id: Optional[str] = Field(default=None)

class CustomError(Exception):
    """
    Exceção base customizada com contexto enriquecido.
    
    Fornece informações estruturadas sobre erros para melhor
    debugging e análise de problemas.
    """
    
    def __init__(
        self,
        message: str,
        category: ErrorCategory = ErrorCategory.UNKNOWN,
        severity: HandlerSeverity = HandlerSeverity.MEDIUM,
        context: Optional[ErrorContext] = None,
        original_error: Optional[Exception] = None,
        suggestions: Optional[List[str]] = None,
        error_code: Optional[str] = None
    ):
        super().__init__(message)
        self.message = message
        self.category = category
        self.severity = severity
        self.context = context or ErrorContext()
        self.original_error = original_error
        self.suggestions = suggestions or []
        self.error_code = error_code
        self.timestamp = datetime.now()
    
    def to_dict(self) -> Dict[str, Any]:
        """Converte o erro para dicionário para logging estruturado."""
        return {
            "message": self.message,
            "category": self.category.value,
            "severity": self.severity.value,
            "error_code": self.error_code,
            "timestamp": self.timestamp.isoformat(),
            "original_error": str(self.original_error) if self.original_error else None,
            "suggestions": self.suggestions,
            "context": self.context.model_dump() if self.context else None,
            "traceback": traceback.format_exc() if self.original_error else None
        }
    
    def __str__(self) -> str:
        """Representação string amigável do erro."""
        base = f"[{self.category.value.upper()}] {self.message}"
        if self.error_code:
            base = f"{base} (Code: {self.error_code})"
        if self.suggestions:
            base = f"{base}\nSuggestions: {', '.join(self.suggestions)}"
        return base

class ValidationError(CustomError):
    """Erro específico para problemas de validação de dados."""
    
    def __init__(self, message: str, field_name: Optional[str] = None, **kwargs):
        kwargs.setdefault('category', ErrorCategory.VALIDATION)
        kwargs.setdefault('severity', HandlerSeverity.MEDIUM)
        super().__init__(message, **kwargs)
        self.field_name = field_name

class LLMAPIError(CustomError):
    """Erro específico para problemas com APIs de LLM."""
    
    def __init__(self, message: str, api_provider: Optional[str] = None, **kwargs):
        kwargs.setdefault('category', ErrorCategory.LLM_API)
        kwargs.setdefault('severity', HandlerSeverity.HIGH)
        super().__init__(message, **kwargs)
        self.api_provider = api_provider

class DataProcessingError(CustomError):
    """Erro específico para problemas de processamento de dados."""
    
    def __init__(self, message: str, data_type: Optional[str] = None, **kwargs):
        kwargs.setdefault('category', ErrorCategory.DATA_PROCESSING)
        kwargs.setdefault('severity', HandlerSeverity.MEDIUM)
        super().__init__(message, **kwargs)
        self.data_type = data_type

class ConfigurationError(CustomError):
    """Erro específico para problemas de configuração."""
    
    def __init__(self, message: str, config_key: Optional[str] = None, **kwargs):
        kwargs.setdefault('category', ErrorCategory.CONFIGURATION)
        kwargs.setdefault('severity', HandlerSeverity.HIGH)
        super().__init__(message, **kwargs)
        self.config_key = config_key

class ErrorHandler:
    """
    Manipulador centralizado de erros com logging estruturado.
    
    Fornece métodos consistentes para tratamento, logging e
    recuperação de diferentes tipos de erros.
    """
    
    def __init__(self, logger: Optional[FlowLogger] = None):
        self.logger = logger or FlowLogger()
        self.error_count = 0
        self.error_history: List[Dict[str, Any]] = []
        self.max_history = 100
    
    def handle_error(
        self,
        error: Union[Exception, CustomError],
        context: Optional[ErrorContext] = None,
        suppress: bool = False
    ) -> Optional[CustomError]:
        """
        Trata um erro de forma centralizada.
        
        Args:
            error: Erro a ser tratado
            context: Contexto adicional do erro
            suppress: Se True, não re-lança o erro
            
        Returns:
            CustomError tratado ou None se suprimido
        """
        self.error_count += 1
        
        # Converter para CustomError se necessário
        if not isinstance(error, CustomError):
            custom_error = self._convert_to_custom_error(error, context)
        else:
            custom_error = error
            if context and not custom_error.context:
                custom_error.context = context
        
        # Logging estruturado
        self._log_error(custom_error)
        
        # Adicionar ao histórico
        self._add_to_history(custom_error)
        
        # Notificar sistemas de monitoramento (se configurado)
        self._notify_monitoring_systems(custom_error)
        
        if not suppress:
            raise custom_error
        
        return custom_error
    
    def _convert_to_custom_error(
        self, 
        error: Exception, 
        context: Optional[ErrorContext] = None
    ) -> CustomError:
        """Converte exceção padrão para CustomError."""
        
        # Mapear tipos de erro para categorias
        category_mapping = {
            ValueError: ErrorCategory.VALIDATION,
            TypeError: ErrorCategory.VALIDATION,
            KeyError: ErrorCategory.DATA_PROCESSING,
            FileNotFoundError: ErrorCategory.FILE_SYSTEM,
            PermissionError: ErrorCategory.FILE_SYSTEM,
            ConnectionError: ErrorCategory.NETWORK,
            TimeoutError: ErrorCategory.NETWORK,
            ImportError: ErrorCategory.CONFIGURATION,
            ModuleNotFoundError: ErrorCategory.CONFIGURATION,
        }
        
        category = category_mapping.get(type(error), ErrorCategory.UNKNOWN)
        
        # Determinar severidade baseada no tipo
        severity = HandlerSeverity.MEDIUM
        if isinstance(error, (ConnectionError, TimeoutError)):
            severity = HandlerSeverity.HIGH
        elif isinstance(error, (ImportError, ModuleNotFoundError)):
            severity = HandlerSeverity.CRITICAL
        
        # Gerar sugestões baseadas no tipo de erro
        suggestions = self._generate_suggestions(error, category)
        
        return CustomError(
            message=str(error),
            category=category,
            severity=severity,
            context=context,
            original_error=error,
            suggestions=suggestions,
            error_code=f"ERR_{category.value.upper()}_{self.error_count:04d}"
        )
    
    def _generate_suggestions(
        self, 
        error: Exception, 
        category: ErrorCategory
    ) -> List[str]:
        """Gera sugestões baseadas no tipo de erro."""
        
        suggestions_map = {
            ErrorCategory.VALIDATION: [
                "Verifique se os dados de entrada estão no formato correto",
                "Confirme se todos os campos obrigatórios estão presentes"
            ],
            ErrorCategory.LLM_API: [
                "Verifique sua conexão com a internet",
                "Confirme se a chave de API está configurada corretamente",
                "Tente novamente após alguns segundos"
            ],
            ErrorCategory.NETWORK: [
                "Verifique sua conexão com a internet",
                "Confirme se o serviço externo está disponível",
                "Considere implementar retry com backoff"
            ],
            ErrorCategory.FILE_SYSTEM: [
                "Verifique se o arquivo/diretório existe",
                "Confirme as permissões de acesso",
                "Verifique o espaço disponível em disco"
            ],
            ErrorCategory.CONFIGURATION: [
                "Verifique se todas as dependências estão instaladas",
                "Confirme as configurações do ambiente",
                "Verifique se as variáveis de ambiente estão definidas"
            ]
        }
        
        base_suggestions = suggestions_map.get(category, [
            "Verifique os logs para mais detalhes",
            "Tente novamente ou contate o suporte"
        ])
        
        # Sugestões específicas baseadas na mensagem de erro
        error_msg = str(error).lower()
        if "api key" in error_msg or "authentication" in error_msg:
            base_suggestions.append("Verifique se a chave de API está correta e ativa")
        elif "timeout" in error_msg:
            base_suggestions.append("Aumente o timeout ou verifique a conectividade")
        elif "not found" in error_msg:
            base_suggestions.append("Verifique se o recurso solicitado existe")
        
        return base_suggestions
    
    def _log_error(self, error: CustomError) -> None:
        """Log estruturado do erro."""
        
        error_dict = error.to_dict()
        
        # Log básico sempre
        self.logger.error(f"Error handled: {error.message}")
        
        # Log detalhado para debugging
        self.logger.debug(f"Error details: {json.dumps(error_dict, indent=2, default=str)}")
        
        # Log específico por severidade
        if error.severity == HandlerSeverity.CRITICAL:
            self.logger.critical(f"CRITICAL ERROR: {error.message}")
        elif error.severity == HandlerSeverity.HIGH:
            self.logger.warning(f"HIGH SEVERITY: {error.message}")
    
    def _add_to_history(self, error: CustomError) -> None:
        """Adiciona erro ao histórico para análise."""
        
        self.error_history.append(error.to_dict())
        
        # Limitar tamanho do histórico
        if len(self.error_history) > self.max_history:
            self.error_history = self.error_history[-self.max_history:]
    
    def _notify_monitoring_systems(self, error: CustomError) -> None:
        """Notifica sistemas de monitoramento externos (placeholder)."""
        
        # Placeholder para integração com sistemas como Sentry, DataDog, etc.
        if error.severity in [HandlerSeverity.CRITICAL, HandlerSeverity.HIGH]:
            # Aqui poderia enviar para sistema de monitoramento
            self.logger.info(f"Would notify monitoring system: {error.error_code}")
    
    def get_error_summary(self) -> Dict[str, Any]:
        """Retorna resumo dos erros para análise."""
        
        if not self.error_history:
            return {"total_errors": 0, "categories": {}, "severities": {}}
        
        categories = {}
        severities = {}
        
        for error_data in self.error_history:
            category = error_data.get("category", "unknown")
            severity = error_data.get("severity", "medium")
            
            categories[category] = categories.get(category, 0) + 1
            severities[severity] = severities.get(severity, 0) + 1
        
        return {
            "total_errors": len(self.error_history),
            "categories": categories,
            "severities": severities,
            "most_recent": self.error_history[-5:] if self.error_history else []
        }

def error_handler_decorator(
    category: ErrorCategory = ErrorCategory.UNKNOWN,
    severity: HandlerSeverity = HandlerSeverity.MEDIUM,
    suppress: bool = False,
    logger: Optional[FlowLogger] = None
):
    """
    Decorator para tratamento automático de erros em funções.
    
    Args:
        category: Categoria do erro
        severity: Severidade padrão
        suppress: Se deve suprimir erros
        logger: Logger a usar
    """
    
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            handler = ErrorHandler(logger)
            
            try:
                return func(*args, **kwargs)
            except Exception as e:
                context = ErrorContext(
                    function_name=func.__name__,
                    module_name=func.__module__,
                    input_data={
                        "args_count": len(args),
                        "kwargs_keys": list(kwargs.keys())
                    }
                )
                
                return handler.handle_error(e, context, suppress)
        
        return wrapper
    return decorator

def create_recovery_function(
    fallback_value: Any = None,
    max_retries: int = 3,
    retry_delay: float = 1.0,
    logger: Optional[FlowLogger] = None
):
    """
    Cria função de recuperação com retry automático.
    
    Args:
        fallback_value: Valor de fallback em caso de falha
        max_retries: Número máximo de tentativas
        retry_delay: Delay entre tentativas
        logger: Logger a usar
    """
    
    def recovery_decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            handler = ErrorHandler(logger)
            last_error = None
            
            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_error = e
                    
                    if attempt < max_retries:
                        context = ErrorContext(
                            function_name=func.__name__,
                            system_state={"retry_attempt": attempt + 1, "max_retries": max_retries}
                        )
                        
                        handler.handle_error(e, context, suppress=True)
                        
                        if retry_delay > 0:
                            import time
                            time.sleep(retry_delay)
                    else:
                        # Última tentativa falhou
                        context = ErrorContext(
                            function_name=func.__name__,
                            system_state={"final_attempt": True, "all_retries_exhausted": True}
                        )
                        
                        if fallback_value is not None:
                            handler.handle_error(last_error, context, suppress=True)
                            return fallback_value
                        else:
                            handler.handle_error(last_error, context, suppress=False)
            
            return fallback_value
        
        return wrapper
    return recovery_decorator

# Instância global para uso conveniente
global_error_handler = ErrorHandler()

# Funções de conveniência
def handle_error(error: Exception, **kwargs) -> None:
    """Função de conveniência para tratamento de erro."""
    global_error_handler.handle_error(error, **kwargs)

def log_and_suppress(error: Exception, **kwargs) -> CustomError:
    """Função de conveniência para log e supressão de erro."""
    return global_error_handler.handle_error(error, suppress=True, **kwargs)

def get_error_summary() -> Dict[str, Any]:
    """Função de conveniência para obter resumo de erros."""
    return global_error_handler.get_error_summary() 