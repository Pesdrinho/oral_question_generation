"""
Módulo de modelos organizados para o sistema de geração de questões jurídicas.

Este módulo contém todos os modelos Pydantic organizados por responsabilidade:
- base: Modelos fundamentais e quesitos
- crew_outputs: Outputs específicos de cada crew
- flow_models: Modelos para controle de fluxo e estado
- final_output: Modelo de saída final do sistema
"""

from .base import (
    QuesitoCriterio,
    QuesitosFixos,
    QuesitoPergunta,
    PerguntaComResposta,
    ReferenciaLegal,
    TopicoAvaliacao
)

from .crew_outputs import (
    QuestionCrewOutput,
    AnswerCrewOutput,
    FormatterCrewOutput
)

from .flow_models import (
    FlowState,
    FlowInput,
    FlowOutput,
    FlowMetadata,
    ExecutionStep
)

from .final_output import (
    QuestaoJuridica
)

__all__ = [
    # Base models
    "QuesitoCriterio",
    "QuesitosFixos", 
    "QuesitoPergunta",
    "PerguntaComResposta",
    "ReferenciaLegal",
    "TopicoAvaliacao",
    
    # Crew outputs
    "QuestionCrewOutput",
    "AnswerCrewOutput", 
    "FormatterCrewOutput",
    
    # Flow models
    "FlowState",
    "FlowInput",
    "FlowOutput",
    "FlowMetadata",
    "ExecutionStep",
    
    # Final output
    "QuestaoJuridica"
] 