# Imports padrão
from datetime import datetime
from typing import Dict, List, Optional

# Imports de terceiros
from pydantic import BaseModel, Field

# Imports locais
from .base import (
    QuesitosFixos, 
    QuesitoPergunta, 
    TopicoAvaliacao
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

    
    # Padrão de resposta integrado
    padrao_resposta_geral: str = Field(
        description="Texto explicativo com o padrão de resposta esperado que integra todas as perguntas"
    )
    
    # Avaliação e tópicos
    topicos_avaliacao: List[TopicoAvaliacao] = Field(
        description="Tópicos e subtópicos abordados na questão de forma estruturada",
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
                "data_geracao": self.data_geracao.isoformat()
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
            "validacao": {
                "validacao_estrutural": self.validacao_estrutural
            }
        }
    
    def get_summary(self) -> str:
        """
        Retorna um resumo textual da questão.
        """
        return f"""
Questão {self.id_questao} - {self.disciplina}
Perguntas: {len(self.perguntas)}
Quesitos Fixos: 5 (padrão oral)
Quesitos Variáveis: {len(self.quesitos_especificos)}
Validação: {'✓' if self.validacao_estrutural else '✗'}
        """.strip() 