# Imports padrão
import uuid
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Any

# Imports de terceiros
from pydantic import BaseModel, Field

# Imports locais
from models.crew_outputs import QuestionCrewOutput, AnswerCrewOutput

class CrewType(str, Enum):
    """Tipos de crew disponíveis no sistema."""
    QUESTION = "question"
    ANSWER = "answer" 

class ExecutionStatus(str, Enum):
    """Status de execução das etapas."""
    PENDING = "pending"
    RUNNING = "running" 
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"

class FlowInput(BaseModel):
    """
    Modelo de input para inicialização do fluxo de questões orais.
    """
    disciplina: str = Field(description="Disciplina jurídica para a questão")
    numero_perguntas: int = Field(description="Número de perguntas a gerar", default=2)
    environment: str = Field(description="Ambiente de execução", default="prod")
    id_materia: str = Field(description="ID único da matéria", default="")

class FlowMetadata(BaseModel):
    """
    Metadados de execução do fluxo.
    """
    flow_id: str = Field(
        description="ID único do fluxo",
        default_factory=lambda: str(uuid.uuid4())
    )
    start_time: Optional[datetime] = Field(
        description="Timestamp de início da execução",
        default=None
    )
    end_time: Optional[datetime] = Field(
        description="Timestamp de fim da execução",
        default=None
    )
    total_tokens: Optional[int] = Field(
        description="Total de tokens utilizados",
        default=None
    )
    execution_time_seconds: Optional[float] = Field(
        description="Tempo total de execução em segundos",
        default=None
    )
    
class ExecutionStep(BaseModel):
    """
    Modelo para representar uma etapa de execução.
    """
    step_id: str = Field(
        description="ID único da etapa",
        default_factory=lambda: str(uuid.uuid4())
    )
    crew_type: CrewType = Field(description="Tipo de crew executada")
    status: ExecutionStatus = Field(description="Status atual da etapa")
    start_time: datetime = Field(
        description="Timestamp de início da etapa",
        default_factory=datetime.now
    )
    end_time: Optional[datetime] = Field(
        description="Timestamp de fim da etapa",
        default=None
    )
    execution_time_seconds: Optional[float] = Field(
        description="Tempo de execução em segundos",
        default=None
    )
    error_message: Optional[str] = Field(
        description="Mensagem de erro, se houver",
        default=None
    )

class FlowState(BaseModel):
    """
    Estado simplificado do fluxo de geração de questões orais.
    """
    state_id: str = Field(
        description="ID único do estado",
        default_factory=lambda: str(uuid.uuid4())
    )
    metadata: FlowMetadata = Field(
        description="Metadados da execução",
        default_factory=FlowMetadata
    )
    disciplina: str = Field(description="Disciplina jurídica", default="")
    id_materia: str = Field(description="ID da matéria", default="")
    
    # Outputs das crews
    question_output: Optional[QuestionCrewOutput] = Field(
        description="Output da Question Crew",
        default=None
    )
    answer_output: Optional[AnswerCrewOutput] = Field(
        description="Output da Answer Crew", 
        default=None
    )
    quesitos_especificos: Optional[List[Any]] = Field(
        description="Quesitos específicos gerados via LLM",
        default=None
    )
    formatter_output: Optional[Any] = Field(
        description="Output da formatação determinística",
        default=None
    )
    
    # Estado atual
    current_step: Optional[CrewType] = Field(
        description="Etapa atual em execução",
        default=None
    )
    is_completed: bool = Field(
        description="Indica se o fluxo foi completado",
        default=False
    )
    has_errors: bool = Field(
        description="Indica se houve erros durante a execução",
        default=False
    )

class FlowOutput(BaseModel):
    """
    Output final do fluxo de geração de questões orais.
    """
    questao: Optional[Any] = Field(
        description="Questão jurídica oral gerada",
        default=None
    )
    status: str = Field(description="Status da execução", default="success")
    mensagem: str = Field(description="Mensagem descritiva do resultado", default="")
    success: bool = Field(description="Indica se a execução foi bem-sucedida")
    error_message: Optional[str] = Field(
        description="Mensagem de erro, se houver",
        default=None
    )
    execution_info: Dict[str, Any] = Field(
        description="Informações de execução",
        default_factory=dict
    ) 
    flow_metadata: FlowMetadata = Field(description="Metadados da execução")
    arquivo_salvo: Optional[str] = Field(description="Caminho do arquivo salvo", default=None) 