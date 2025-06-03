"""
Modelo de saída final do sistema - QuestaoJuridica.

Este módulo contém o modelo que representa o produto final
do sistema: uma questão jurídica completa e estruturada.
"""

from typing import Dict, List, Optional
from pydantic import BaseModel, Field
from datetime import datetime

from .base import (
    QuesitosFixos, 
    QuesitoPergunta, 
    ReferenciaLegal, 
    TopicoAvaliacao,
    PerguntaComResposta
)

class QuestaoJuridica(BaseModel):
    """
    Modelo completo para representar uma questão jurídica de concurso.
    
    Este é o produto final do sistema, contendo todos os elementos
    necessários para uma questão de prova oral de concurso jurídico.
    """
    # Identificação e contexto
    id_questao: str = Field(
        description="ID único da questão gerada"
    )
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
    perguntas_com_respostas: List[PerguntaComResposta] = Field(
        description="Lista detalhada de perguntas com seus respectivos padrões de resposta"
    )
    
    # Padrão de resposta integrado
    padrao_resposta_geral: str = Field(
        description="Texto explicativo com o padrão de resposta esperado que integra todas as perguntas"
    )
    
    # Avaliação e tópicos
    topicos_avaliacao: List[TopicoAvaliacao] = Field(
        description="Tópicos e subtópicos abordados na questão de forma estruturada",
        default_factory=list
    )
    
    # Referências e fontes
    referencias_legais: List[ReferenciaLegal] = Field(
        description="Referências a dispositivos legais citados no padrão de resposta",
        default_factory=list
    )
    fontes_consultadas: List[str] = Field(
        description="Lista de fontes consultadas durante a geração",
        default_factory=list
    )
    
    # Quesitos de avaliação
    quesitos_fixos: QuesitosFixos = Field(
        description="Quesitos fixos de avaliação aplicados a todas as questões"
    )
    quesitos_especificos: List[QuesitoPergunta] = Field(
        description="Quesitos específicos para cada pergunta da questão",
        default_factory=list
    )
    
    # Metadados de qualidade
    nivel_complexidade: str = Field(
        description="Nível de complexidade da questão (básico, intermediário, avançado)",
        default="intermediário"
    )
    score_qualidade: float = Field(
        description="Score de qualidade da questão (0.0 a 1.0)",
        default=0.0
    )
    cobertura_topicos: float = Field(
        description="Percentual de cobertura dos tópicos de avaliação (0.0 a 1.0)",
        default=0.0
    )
    
    # Metadados de geração
    data_geracao: datetime = Field(
        description="Data e hora de geração da questão",
        default_factory=datetime.now
    )
    versao_sistema: str = Field(
        description="Versão do sistema que gerou a questão",
        default="1.0.0"
    )
    tempo_geracao: Optional[float] = Field(
        description="Tempo total de geração em segundos",
        default=None
    )
    tokens_utilizados: Optional[int] = Field(
        description="Total de tokens utilizados na geração",
        default=None
    )
    
    # Validação e conformidade
    validacao_estrutural: bool = Field(
        description="Indica se a questão passou na validação estrutural",
        default=False
    )
    pontos_melhoria: List[str] = Field(
        description="Lista de pontos que podem ser melhorados na questão",
        default_factory=list
    )
    
    class Config:
        """Configuração do modelo Pydantic."""
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }
        
    def to_dict_for_export(self) -> Dict:
        """
        Converte a questão para um dicionário otimizado para exportação.
        
        Remove metadados internos e organiza os dados para apresentação.
        """
        return {
            "identificacao": {
                "id_questao": self.id_questao,
                "disciplina": self.disciplina,
                "id_materia": self.id_materia,
                "data_geracao": self.data_geracao.isoformat(),
                "nivel_complexidade": self.nivel_complexidade
            },
            "conteudo": {
                "texto_apoio": self.texto_apoio,
                "tipo_texto_apoio": self.tipo_texto_apoio,
                "perguntas": self.perguntas,
                "padrao_resposta_geral": self.padrao_resposta_geral
            },
            "avaliacao": {
                "topicos_avaliacao": [t.model_dump() for t in self.topicos_avaliacao],
                "quesitos_fixos": self.quesitos_fixos.model_dump(),
                "quesitos_especificos": [q.model_dump() for q in self.quesitos_especificos]
            },
            "referencias": {
                "referencias_legais": [r.model_dump() for r in self.referencias_legais],
                "fontes_consultadas": self.fontes_consultadas
            },
            "qualidade": {
                "score_qualidade": self.score_qualidade,
                "cobertura_topicos": self.cobertura_topicos,
                "validacao_estrutural": self.validacao_estrutural,
                "pontos_melhoria": self.pontos_melhoria
            }
        }
    
    def get_summary(self) -> str:
        """
        Retorna um resumo textual da questão.
        """
        return f"""
Questão {self.id_questao} - {self.disciplina}
Nível: {self.nivel_complexidade}
Perguntas: {len(self.perguntas)}
Score de Qualidade: {self.score_qualidade:.2f}
Validação: {'✓' if self.validacao_estrutural else '✗'}
        """.strip() 