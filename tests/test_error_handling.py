"""
Testes específicos para o sistema de tratamento de erros.

Este módulo testa todos os componentes do sistema de tratamento de erros,
incluindo ErrorHandler, decorators, integração com FlowLogger e recovery.
"""

# Imports padrão
import pytest
import time
from datetime import datetime
from unittest.mock import Mock, patch, MagicMock
from typing import Optional

# Imports locais
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))

from src.oral_question_generation.utils.error_handler import (
    ErrorHandler, CustomError, ErrorContext, ErrorCategory, HandlerSeverity,
    ValidationError, LLMAPIError, DataProcessingError, ConfigurationError,
    error_handler_decorator, create_recovery_function,
    global_error_handler, handle_error, log_and_suppress, get_error_summary
)
from src.oral_question_generation.log_utils import FlowLogger

class TestErrorHandler:
    """Testes para a classe ErrorHandler."""
    
    @pytest.fixture
    def mock_logger(self):
        """Mock do FlowLogger para testes."""
        return Mock(spec=FlowLogger)
    
    @pytest.fixture
    def error_handler(self, mock_logger):
        """ErrorHandler para testes."""
        return ErrorHandler(logger=mock_logger)
    
    def test_error_handler_initialization(self, error_handler, mock_logger):
        """Testa inicialização do ErrorHandler."""
        assert error_handler.logger == mock_logger
        assert error_handler.error_count == 0
        assert error_handler.error_history == []
        assert error_handler.max_history == 100
    
    def test_handle_custom_error(self, error_handler):
        """Testa tratamento de CustomError existente."""
        custom_error = CustomError(
            "Teste de erro",
            category=ErrorCategory.VALIDATION,
            severity=HandlerSeverity.HIGH
        )
        
        with pytest.raises(CustomError):
            error_handler.handle_error(custom_error)
        
        assert error_handler.error_count == 1
        assert len(error_handler.error_history) == 1
    
    def test_handle_standard_exception(self, error_handler):
        """Testa conversão de exceção padrão para CustomError."""
        standard_error = ValueError("Erro de valor")
        
        with pytest.raises(CustomError) as exc_info:
            error_handler.handle_error(standard_error)
        
        custom_error = exc_info.value
        assert custom_error.category == ErrorCategory.VALIDATION
        assert custom_error.original_error == standard_error
        assert "Erro de valor" in custom_error.message
    
    def test_suppress_error(self, error_handler):
        """Testa supressão de erro."""
        standard_error = ValueError("Erro suprimido")
        
        result = error_handler.handle_error(standard_error, suppress=True)
        
        assert isinstance(result, CustomError)
        assert result.original_error == standard_error
        assert error_handler.error_count == 1
    
    def test_error_categorization(self, error_handler):
        """Testa categorização automática de erros."""
        test_cases = [
            (ValueError("erro de valor"), ErrorCategory.VALIDATION),
            (ConnectionError("erro de conexão"), ErrorCategory.NETWORK),
            (FileNotFoundError("arquivo não encontrado"), ErrorCategory.FILE_SYSTEM),
            (KeyError("chave não encontrada"), ErrorCategory.DATA_PROCESSING),
        ]
        
        for error, expected_category in test_cases:
            with pytest.raises(CustomError) as exc_info:
                error_handler.handle_error(error)
            
            assert exc_info.value.category == expected_category
    
    def test_error_context_handling(self, error_handler):
        """Testa tratamento de contexto de erro."""
        context = ErrorContext(
            function_name="test_function",
            module_name="test_module",
            input_data={"param": "value"}
        )
        
        error = ValueError("Erro com contexto")
        
        with pytest.raises(CustomError) as exc_info:
            error_handler.handle_error(error, context=context)
        
        custom_error = exc_info.value
        assert custom_error.context.function_name == "test_function"
        assert custom_error.context.module_name == "test_module"
    
    def test_get_error_summary(self, error_handler):
        """Testa resumo de erros."""
        # Adicionar alguns erros
        errors = [
            ValueError("Erro 1"),
            ConnectionError("Erro 2"),
            ValueError("Erro 3")
        ]
        
        for error in errors:
            error_handler.handle_error(error, suppress=True)
        
        summary = error_handler.get_error_summary()
        
        assert summary["total_errors"] == 3
        assert summary["categories"]["validation"] == 2
        assert summary["categories"]["network"] == 1
    
    def test_error_history_limit(self, error_handler):
        """Testa limite do histórico de erros."""
        error_handler.max_history = 5
        
        # Adicionar mais erros que o limite
        for i in range(10):
            error_handler.handle_error(ValueError(f"Erro {i}"), suppress=True)
        
        assert len(error_handler.error_history) == 5
        # Deve manter os 5 mais recentes
        assert "Erro 9" in error_handler.error_history[-1]["message"]

class TestCustomErrors:
    """Testes para classes de erro customizadas."""
    
    def test_custom_error_creation(self):
        """Testa criação de CustomError."""
        error = CustomError(
            "Mensagem de teste",
            category=ErrorCategory.VALIDATION,
            severity=HandlerSeverity.HIGH,
            suggestions=["Sugestão 1", "Sugestão 2"]
        )
        
        assert error.message == "Mensagem de teste"
        assert error.category == ErrorCategory.VALIDATION
        assert error.severity == HandlerSeverity.HIGH
        assert len(error.suggestions) == 2
    
    def test_validation_error(self):
        """Testa ValidationError específico."""
        error = ValidationError("Campo inválido", field_name="email")
        
        assert error.category == ErrorCategory.VALIDATION
        assert error.field_name == "email"
        assert error.severity == HandlerSeverity.MEDIUM
    
    def test_llm_api_error(self):
        """Testa LLMAPIError específico."""
        error = LLMAPIError("Erro na API", api_provider="openai")
        
        assert error.category == ErrorCategory.LLM_API
        assert error.api_provider == "openai"
        assert error.severity == HandlerSeverity.HIGH
    
    def test_data_processing_error(self):
        """Testa DataProcessingError específico."""
        error = DataProcessingError("Erro nos dados", data_type="json")
        
        assert error.category == ErrorCategory.DATA_PROCESSING
        assert error.data_type == "json"
    
    def test_configuration_error(self):
        """Testa ConfigurationError específico."""
        error = ConfigurationError("Config inválida", config_key="api_key")
        
        assert error.category == ErrorCategory.CONFIGURATION
        assert error.config_key == "api_key"
        assert error.severity == HandlerSeverity.HIGH
    
    def test_error_to_dict(self):
        """Testa conversão de erro para dicionário."""
        error = CustomError(
            "Teste",
            category=ErrorCategory.VALIDATION,
            severity=HandlerSeverity.MEDIUM
        )
        
        error_dict = error.to_dict()
        
        assert error_dict["message"] == "Teste"
        assert error_dict["category"] == "validation"
        assert error_dict["severity"] == "medium"
        assert "timestamp" in error_dict

class TestErrorDecorators:
    """Testes para decorators de tratamento de erro."""
    
    def test_error_handler_decorator_success(self):
        """Testa decorator quando função executa com sucesso."""
        
        @error_handler_decorator(category=ErrorCategory.VALIDATION)
        def success_function(x, y):
            return x + y
        
        result = success_function(2, 3)
        assert result == 5
    
    def test_error_handler_decorator_error(self):
        """Testa decorator quando função gera erro."""
        
        @error_handler_decorator(category=ErrorCategory.VALIDATION, suppress=False)
        def error_function():
            raise ValueError("Erro de teste")
        
        with pytest.raises(CustomError) as exc_info:
            error_function()
        
        assert exc_info.value.category == ErrorCategory.VALIDATION
        assert exc_info.value.context.function_name == "error_function"
    
    def test_error_handler_decorator_suppress(self):
        """Testa decorator com supressão de erro."""
        
        @error_handler_decorator(category=ErrorCategory.VALIDATION, suppress=True)
        def error_function():
            raise ValueError("Erro suprimido")
        
        result = error_function()
        assert isinstance(result, CustomError)
    
    def test_recovery_decorator_success(self):
        """Testa decorator de recovery quando função executa com sucesso."""
        
        @create_recovery_function(fallback_value="fallback", max_retries=2)
        def success_function():
            return "sucesso"
        
        result = success_function()
        assert result == "sucesso"
    
    def test_recovery_decorator_with_retry(self):
        """Testa decorator de recovery com retry."""
        call_count = 0
        
        @create_recovery_function(fallback_value="fallback", max_retries=2, retry_delay=0.1)
        def retry_function():
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ValueError("Erro temporário")
            return "sucesso após retry"
        
        result = retry_function()
        assert result == "sucesso após retry"
        assert call_count == 3
    
    def test_recovery_decorator_fallback(self):
        """Testa decorator de recovery usando fallback."""
        
        @create_recovery_function(fallback_value="fallback", max_retries=1, retry_delay=0.01)
        def always_fail_function():
            raise ValueError("Sempre falha")
        
        result = always_fail_function()
        assert result == "fallback"

class TestErrorIntegration:
    """Testes de integração do sistema de erros."""
    
    def test_global_error_handler(self):
        """Testa error handler global."""
        error = ValueError("Teste global")
        
        with pytest.raises(CustomError):
            handle_error(error)
        
        # Verificar se foi adicionado ao histórico global
        summary = get_error_summary()
        assert summary["total_errors"] > 0
    
    def test_log_and_suppress_function(self):
        """Testa função de log e supressão."""
        error = ValueError("Erro para supressão")
        
        result = log_and_suppress(error)
        
        assert isinstance(result, CustomError)
        assert result.original_error == error
    
    def test_flow_manager_error_integration(self):
        """Testa integração de erros com FlowManager."""
        from src.oral_question_generation.flow.flow_manager import FlowManager
        
        # Usar FlowManager real para testar tratamento de erro
        flow_manager = FlowManager()
        
        # Deve retornar FlowOutput com erro tratado para disciplina inválida
        result = flow_manager.executar_fluxo_completo("Disciplina Inexistente")
        
        assert not result.success
        assert result.error_message is not None
        assert "não é suportada" in result.error_message

class TestErrorSuggestions:
    """Testes para sistema de sugestões de erro."""
    
    @pytest.fixture
    def error_handler(self):
        return ErrorHandler()
    
    def test_validation_error_suggestions(self, error_handler):
        """Testa sugestões para erros de validação."""
        error = ValueError("Campo obrigatório")
        
        custom_error = error_handler._convert_to_custom_error(error)
        
        assert len(custom_error.suggestions) > 0
        assert any("formato correto" in suggestion for suggestion in custom_error.suggestions)
    
    def test_network_error_suggestions(self, error_handler):
        """Testa sugestões para erros de rede."""
        error = ConnectionError("Falha na conexão")
        
        custom_error = error_handler._convert_to_custom_error(error)
        
        assert len(custom_error.suggestions) > 0
        assert any("internet" in suggestion for suggestion in custom_error.suggestions)
    
    def test_api_key_specific_suggestions(self, error_handler):
        """Testa sugestões específicas para erros de API key."""
        error = ValueError("Invalid API key provided")
        
        custom_error = error_handler._convert_to_custom_error(error)
        
        suggestions_text = " ".join(custom_error.suggestions)
        assert "API" in suggestions_text

class TestErrorPerformance:
    """Testes de performance do sistema de erros."""
    
    def test_error_handling_performance(self):
        """Testa performance do tratamento de erros."""
        error_handler = ErrorHandler()
        
        start_time = time.time()
        
        # Processar muitos erros
        for i in range(1000):
            error_handler.handle_error(ValueError(f"Erro {i}"), suppress=True)
        
        end_time = time.time()
        
        # Deve processar 1000 erros em menos de 1 segundo
        assert end_time - start_time < 1.0
        assert error_handler.error_count == 1000
    
    def test_error_history_performance(self):
        """Testa performance do histórico de erros."""
        error_handler = ErrorHandler()
        error_handler.max_history = 100
        
        start_time = time.time()
        
        # Adicionar muitos erros (mais que o limite)
        for i in range(500):
            error_handler.handle_error(ValueError(f"Erro {i}"), suppress=True)
        
        end_time = time.time()
        
        # Histórico deve estar limitado
        assert len(error_handler.error_history) == 100
        # Deve ser rápido mesmo com muitos erros
        assert end_time - start_time < 0.5

@pytest.mark.integration
class TestErrorHandlingEndToEnd:
    """Testes end-to-end do sistema de tratamento de erros."""
    
    def test_complete_error_flow(self):
        """Testa fluxo completo de tratamento de erro."""
        logger = FlowLogger()
        error_handler = ErrorHandler(logger)
        
        # Usar um erro customizado que já tem contexto
        error = LLMAPIError("API rate limit exceeded", api_provider="openai")
        
        # Tratar erro (context será criado automaticamente)
        result = error_handler.handle_error(error, suppress=True)
        
        # Verificar resultado
        assert isinstance(result, LLMAPIError)
        assert result.context is not None  # Context foi criado
        assert result.category == ErrorCategory.LLM_API
        assert result.severity == HandlerSeverity.HIGH
        
        # Verificar logging
        assert error_handler.error_count == 1
        
        # Verificar sugestões (podem estar presentes ou não)
        assert isinstance(result.suggestions, list)  # Lista válida, pode estar vazia
        
        # Verificar resumo
        summary = error_handler.get_error_summary()
        assert summary["total_errors"] == 1
        assert summary["categories"]["llm_api"] == 1
        assert summary["severities"]["high"] == 1

@pytest.mark.integration
class TestErrorHandlingIntegration:
    """Testes de integração do sistema de tratamento de erros."""
    
    def test_global_error_handler(self):
        """Testa error handler global."""
        # Limpar histórico antes do teste
        global_error_handler.error_history.clear()
        global_error_handler.error_count = 0
        
        error = ValueError("Teste global")
        
        result = log_and_suppress(error)
        
        assert isinstance(result, CustomError)
        assert result.original_error == error
        
        # Verificar se foi adicionado ao histórico global
        summary = get_error_summary()
        assert summary["total_errors"] >= 1 