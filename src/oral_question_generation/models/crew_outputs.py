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
        description="Lista com EXATAMENTE 2 perguntas que compõem o núcleo da questão. OBRIGATÓRIO: sempre 2 perguntas, nem mais nem menos.",
        min_length=2,
        max_length=2
    )

class AnswerCrewOutput(BaseModel):
    """
    Output da Answer Crew - responsável pela geração de respostas.
    
    Esta crew recebe o output da Question Crew e produz os padrões
    de resposta para cada pergunta formulada.
    """
    # Conteúdo principal
    padrao_resposta: str = Field(
        description="Padrão de resposta geral que integra todas as perguntas"
    )

 