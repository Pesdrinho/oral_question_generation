"""
Módulo de modelos organizados para o sistema de geração de questões jurídicas.

Este módulo contém todos os modelos Pydantic organizados por responsabilidade:
- base: Modelos fundamentais e quesitos
- crew_outputs: Outputs específicos de cada crew
- flow_models: Modelos para controle de fluxo e estado
- final_output: Modelo de saída final do sistema
- error_flags: Modelos para rastreamento de erros e flags de execução
"""

from .base import QuesitoCriterio, QuesitoFixo, QuesitoPergunta, QuesitosFixos, TopicoAvaliacao
from .crew_outputs import AnswerCrewOutput, QuestionCrewOutput
from .error_flags import ErrorSeverity, ErrorSource, ExecutionFlags, FlowExecutionContext, ToolError
from .evidence import EvidenceBundle, EvidenceItem
from .final_output import QuestaoJuridica
from .flow_models import ExecutionStep, FlowInput, FlowMetadata, FlowOutput
from .flow_state import ContextoExtraidoModel, QuestaoFlowState
from .inaceitabilidade import (
    InaceitabilidadeCodigo,
    InaceitabilidadeColecao,
    InaceitabilidadeFlag,
    Severidade,
)
from .quality_score import DimensionScore, GateResult, QuestionQualityReport
from .rag_references import ReferenciaRAG, ReferenciasRAGCollection
from .reference_question import ReferenceQuestion

__all__ = [
    # Base models
    "QuesitoCriterio",
    "QuesitoFixo",
    "QuesitosFixos",
    "QuesitoPergunta",
    "TopicoAvaliacao",
    # Crew outputs
    "QuestionCrewOutput",
    "AnswerCrewOutput",
    # Flow models
    "FlowInput",
    "FlowOutput",
    "EvidenceItem",
    "EvidenceBundle",
    "GateResult",
    "DimensionScore",
    "QuestionQualityReport",
    "ReferenceQuestion",
    "FlowMetadata",
    "ExecutionStep",
    "QuestaoFlowState",
    "ContextoExtraidoModel",
    # Final output
    "QuestaoJuridica",
    # RAG references
    "ReferenciaRAG",
    "ReferenciasRAGCollection",
    # Error flags
    "ErrorSeverity",
    "ErrorSource",
    "ToolError",
    "ExecutionFlags",
    "FlowExecutionContext",
    # Inaceitabilidade (qualidade jurídica)
    "InaceitabilidadeCodigo",
    "Severidade",
    "InaceitabilidadeFlag",
    "InaceitabilidadeColecao",
]
