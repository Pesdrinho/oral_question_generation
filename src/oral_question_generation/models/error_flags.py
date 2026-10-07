"""
Modelo de Flags de Erro para Rastreamento de Problemas.

Este módulo define estruturas para rastrear erros que ocorrem durante
a geração de questões, permitindo que o fluxo continue mesmo com falhas
nas ferramentas, mas registrando os problemas para debug.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class ErrorSeverity(str, Enum):
    """Severidade do erro."""

    WARNING = "warning"  # Problema menor, fluxo continua normalmente
    ERROR = "error"  # Problema significativo, resultado pode ser afetado
    CRITICAL = "critical"  # Problema grave, resultado comprometido


class ErrorSource(str, Enum):
    """Fonte/origem do erro."""

    SUPABASE_RAG = "supabase_rag"
    WEB_SEARCH = "web_search"
    QUESTION_CREW = "question_crew"
    ANSWER_CREW = "answer_crew"
    FORMATTER = "formatter"
    VALIDATOR = "validator"
    EMBEDDING = "embedding"
    DATABASE = "database"
    CONTEXT_PREPARATION = "context_preparation"
    UNKNOWN = "unknown"


class ToolError(BaseModel):
    """Representa um erro específico de uma ferramenta."""

    source: ErrorSource = Field(description="Fonte do erro")
    severity: ErrorSeverity = Field(description="Severidade do erro")
    message: str = Field(description="Mensagem de erro legível")
    details: str | None = Field(default=None, description="Detalhes técnicos")
    timestamp: datetime = Field(default_factory=datetime.now)

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


class ExecutionFlags(BaseModel):
    """
    Flags de execução que rastreiam o status de cada componente do fluxo.

    Permite identificar quais partes do sistema funcionaram corretamente
    e quais tiveram problemas durante a geração.
    """

    # Status das ferramentas
    rag_tool_success: bool = Field(
        default=True, description="Se a ferramenta RAG (Supabase) funcionou"
    )
    rag_tool_invoked: bool = Field(
        default=False, description="Se a ferramenta RAG foi efetivamente chamada"
    )
    web_search_success: bool = Field(
        default=True, description="Se a ferramenta de busca web funcionou"
    )
    web_search_invoked: bool = Field(
        default=False, description="Se a ferramenta de busca web foi efetivamente chamada"
    )

    # Status das crews
    question_crew_success: bool = Field(
        default=True, description="Se a Question Crew executou sem erros"
    )
    answer_crew_success: bool = Field(
        default=True, description="Se a Answer Crew executou sem erros"
    )

    # Status de validação
    enunciado_validation_passed: bool = Field(
        default=True, description="Se o enunciado passou na validação"
    )

    # Flags de qualidade
    used_rag_sources: bool = Field(
        default=False, description="Se fontes do RAG foram utilizadas na resposta"
    )
    used_web_sources: bool = Field(default=False, description="Se fontes da web foram utilizadas")

    # Lista de erros detalhados
    errors: list[ToolError] = Field(default_factory=list, description="Lista de erros ocorridos")
    warnings: list[str] = Field(default_factory=list, description="Lista de avisos (não críticos)")

    def add_error(
        self,
        source: ErrorSource,
        message: str,
        severity: ErrorSeverity = ErrorSeverity.ERROR,
        details: str | None = None,
    ):
        """Adiciona um erro à lista."""
        error = ToolError(source=source, severity=severity, message=message, details=details)
        self.errors.append(error)

        # Atualizar flags baseado na fonte
        self._update_flags_from_error(source)

    def add_warning(
        self, message: str = "", source: ErrorSource | None = None, details: str | None = None
    ):
        """
        Adiciona um aviso à lista.

        Args:
            message: Mensagem do aviso
            source: Fonte opcional do aviso (para tracking)
            details: Detalhes adicionais opcionais
        """
        # Formatar mensagem com detalhes se fornecidos
        if source and details:
            full_message = f"[{source.value}] {message} - {details}"
        elif source:
            full_message = f"[{source.value}] {message}"
        elif details:
            full_message = f"{message} - {details}"
        else:
            full_message = message

        self.warnings.append(full_message)

    def _update_flags_from_error(self, source: ErrorSource):
        """Atualiza flags baseado na fonte do erro."""
        if source == ErrorSource.SUPABASE_RAG:
            self.rag_tool_success = False
        elif source == ErrorSource.WEB_SEARCH:
            self.web_search_success = False
        elif source == ErrorSource.QUESTION_CREW:
            self.question_crew_success = False
        elif source == ErrorSource.ANSWER_CREW:
            self.answer_crew_success = False
        elif source == ErrorSource.VALIDATOR:
            self.enunciado_validation_passed = False

    @property
    def has_errors(self) -> bool:
        """Verifica se há erros registrados."""
        return len(self.errors) > 0

    @property
    def has_critical_errors(self) -> bool:
        """Verifica se há erros críticos."""
        return any(e.severity == ErrorSeverity.CRITICAL for e in self.errors)

    @property
    def all_tools_working(self) -> bool:
        """Verifica se todas as ferramentas funcionaram."""
        return self.rag_tool_success and self.web_search_success

    def get_error_summary(self) -> dict[str, Any]:
        """Retorna um resumo dos erros para o JSON final."""
        rag_status = (
            "not_used" if not self.rag_tool_invoked else "ok" if self.rag_tool_success else "failed"
        )
        web_status = (
            "not_used"
            if not self.web_search_invoked
            else "ok"
            if self.web_search_success
            else "failed"
        )
        return {
            "summary_scope": "operational",
            "total_errors": len(self.errors),
            "total_warnings": len(self.warnings),
            "has_critical": self.has_critical_errors,
            "tools_status": {
                "rag_tool": rag_status,
                "web_search": web_status,
            },
            "crews_status": {
                "question_crew": "ok" if self.question_crew_success else "failed",
                "answer_crew": "ok" if self.answer_crew_success else "failed",
            },
            "quality_flags": {
                "used_rag_sources": self.used_rag_sources,
                "used_web_sources": self.used_web_sources,
                "enunciado_validated": self.enunciado_validation_passed,
            },
            "errors": [
                {
                    "source": e.source.value,
                    "severity": e.severity.value,
                    "message": e.message,
                    "details": e.details,
                    "timestamp": e.timestamp.isoformat(),
                }
                for e in self.errors
            ],
            "warnings": self.warnings,
        }


class FlowExecutionContext:
    """
    Contexto de execução do fluxo que mantém estado entre etapas.

    Singleton-like para ser acessado por todas as partes do fluxo.
    """

    _instance: Optional["FlowExecutionContext"] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance.flags = ExecutionFlags()
            cls._instance.start_time = datetime.now()
        return cls._instance

    @classmethod
    def reset(cls):
        """Reseta o contexto para uma nova execução."""
        cls._instance = None

    @classmethod
    def get_instance(cls) -> "FlowExecutionContext":
        """Retorna a instância atual ou cria uma nova."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def get_flags(self) -> ExecutionFlags:
        """Retorna as flags de execução."""
        return self.flags

    def get_execution_time(self) -> float:
        """Retorna o tempo de execução em segundos."""
        return (datetime.now() - self.start_time).total_seconds()
