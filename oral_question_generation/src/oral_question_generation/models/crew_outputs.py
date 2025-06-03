"""
Modelos de output específicos para cada crew do sistema.

Este módulo define os outputs padronizados que cada crew deve produzir,
facilitando a transmissão de dados entre as etapas do fluxo.
"""

from typing import Dict, List, Optional
from pydantic import BaseModel, Field
from datetime import datetime

from .base import PerguntaComResposta, ReferenciaLegal, TopicoAvaliacao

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
    perguntas_com_respostas: List[PerguntaComResposta] = Field(
        description="Lista de perguntas com seus respectivos padrões de resposta"
    )
    padrao_resposta_geral: str = Field(
        description="Padrão de resposta geral que integra todas as perguntas"
    )
    
    # Referências e fontes
    referencias_legais: List[ReferenciaLegal] = Field(
        description="Referências a dispositivos legais citados nos padrões de resposta",
        default_factory=list
    )
    fontes_consultadas: List[str] = Field(
        description="Lista de fontes consultadas durante a geração das respostas",
        default_factory=list
    )
    
    # Metadados de qualidade
    nivel_complexidade: str = Field(
        description="Nível de complexidade das respostas (básico, intermediário, avançado)",
        default="intermediário"
    )
    cobertura_topicos: float = Field(
        description="Percentual de cobertura dos tópicos de avaliação (0.0 a 1.0)",
        default=0.0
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

class FormatterCrewOutput(BaseModel):
    """
    Output da Formatter Crew - responsável pela formatação final.
    
    Esta crew recebe os outputs das crews anteriores e produz
    a questão jurídica completa e formatada.
    """
    # Referências aos inputs
    question_crew_id: str = Field(
        description="ID único do output da Question Crew"
    )
    answer_crew_id: str = Field(
        description="ID único do output da Answer Crew"
    )
    
    # Status da formatação
    formatacao_concluida: bool = Field(
        description="Indica se a formatação foi concluída com sucesso"
    )
    quesitos_gerados: bool = Field(
        description="Indica se os quesitos foram gerados corretamente"
    )
    validacao_estrutural: bool = Field(
        description="Indica se a validação estrutural passou"
    )
    
    # Métricas de qualidade
    score_qualidade: float = Field(
        description="Score de qualidade da questão final (0.0 a 1.0)",
        default=0.0
    )
    pontos_melhoria: List[str] = Field(
        description="Lista de pontos que podem ser melhorados",
        default_factory=list
    )
    
    # Metadados de execução
    timestamp: datetime = Field(
        description="Timestamp de quando o output foi gerado",
        default_factory=datetime.now
    )
    tempo_processamento: Optional[float] = Field(
        description="Tempo total de processamento em segundos",
        default=None
    )
    tokens_utilizados: Optional[int] = Field(
        description="Número de tokens utilizados na formatação",
        default=None
    ) 