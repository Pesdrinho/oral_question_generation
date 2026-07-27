"""
Módulo de modelos organizados para o sistema de geração de questões jurídicas.

Este módulo contém todos os modelos Pydantic organizados por responsabilidade:
- base: Modelos fundamentais e quesitos
- crew_outputs: Outputs específicos de cada crew
- flow_models: Modelos para controle de fluxo e estado
- final_output: Modelo de saída final do sistema
- error_flags: Modelos para rastreamento de erros e flags de execução
"""

from .base import (
    QuesitoCriterio,
    QuesitosFixos,
    QuesitoPergunta,
    TopicoAvaliacao
)

from .crew_outputs import (
    QuestionCrewOutput,
    AnswerCrewOutput
)

from .flow_models import (
    FlowState,
    FlowInput,
    FlowOutput,
    FlowMetadata,
    ExecutionStep
)

from .flow_state import (
    QuestaoFlowState,
    ContextoExtraidoModel
)

from .final_output import (
    QuestaoJuridica
)

from .rag_references import (
    ReferenciaRAG,
    ReferenciasRAGCollection
)

from .error_flags import (
    ErrorSeverity,
    ErrorSource,
    ToolError,
    ExecutionFlags,
    FlowExecutionContext
)

from .inaceitabilidade import (
    InaceitabilidadeCodigo,
    Severidade,
    InaceitabilidadeFlag,
    InaceitabilidadeColecao,
)

__all__ = [
    # Base models
    "QuesitoCriterio",
    "QuesitosFixos", 
    "QuesitoPergunta",
    "TopicoAvaliacao",
    
    # Crew outputs
    "QuestionCrewOutput",
    "AnswerCrewOutput",
    
    # Flow models
    "FlowState",
    "FlowInput",
    "FlowOutput",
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
