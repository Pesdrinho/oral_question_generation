# Imports padrão
from datetime import datetime
from typing import Dict, List, Optional

# Imports de terceiros
from pydantic import BaseModel, Field

# Imports locais
from .base import TopicoAvaliacao

class QuestionCrewOutput(BaseModel):
    """
    Output da Question Crew - responsável pela geração inicial da questão.
    
    Esta crew produz o texto de apoio, perguntas iniciais e contexto
    necessário para as próximas etapas do fluxo.
    """
    # Identificação e contexto
    id_materia: str = Field(
        description="ID da matéria jurídica abordada na questão"
    )
    disciplina: str = Field(
        description="A disciplina jurídica abordada na questão"
    )
    
    # Conteúdo principal
    texto_apoio: str = Field(
        description="Texto de apoio para contextualizar a questão"
    )
    tipo_texto_apoio: str = Field(
        description="Tipo do texto de apoio (situação hipotética, texto doutrinário ou evento contextualizador)"
    )
    perguntas: List[str] = Field(
        description="Lista de perguntas que compõem o núcleo da questão"
    )
    
    # Metadados de avaliação
    topicos_avaliacao: List[TopicoAvaliacao] = Field(
        description="Tópicos e subtópicos abordados na questão de forma estruturada",
        default_factory=list
    )
    
    # Metadados de execução
    timestamp: datetime = Field(
        description="Timestamp de quando o output foi gerado",
        default_factory=datetime.now
    )
    tokens_utilizados: Optional[int] = Field(
        description="Número de tokens utilizados na geração",
        default=None
    )

class AnswerCrewOutput(BaseModel):
    """
    Output da Answer Crew - responsável pela geração de respostas.
    
    Esta crew recebe o output da Question Crew e produz os padrões
    de resposta para cada pergunta formulada.
    """
    # Referência ao input
    question_crew_id: str = Field(
        description="ID único do output da Question Crew que originou este resultado"
    )
    
    # Conteúdo principal
    padrao_resposta_geral: str = Field(
        description="Padrão de resposta geral que integra todas as perguntas"
    )
    
    # Metadados de execução
    timestamp: datetime = Field(
        description="Timestamp de quando o output foi gerado",
        default_factory=datetime.now
    )
    tokens_utilizados: Optional[int] = Field(
        description="Número de tokens utilizados na geração",
        default=None
    )

 