# Imports de terceiros
from pydantic import BaseModel, ConfigDict, Field


class QuesitoCriterio(BaseModel):
    """
    Representa os critérios de avaliação para um quesito específico.

    Cada quesito possui três conceitos de avaliação ordenados por qualidade:
    - conceito_0: Inadequado/Insuficiente
    - conceito_1: Parcialmente adequado
    - conceito_2: Plenamente adequado
    """

    conceito_0: str = Field(
        description="Conceito para desempenho inadequado/insuficiente", min_length=10
    )
    conceito_1: str = Field(
        description="Conceito para desempenho parcialmente adequado", min_length=10
    )
    conceito_2: str = Field(
        description="Conceito para desempenho plenamente adequado", min_length=10
    )
    conceito_3: str | None = Field(
        default=None, description="Conceito para desempenho excelente", min_length=10
    )
    conceito_4: str | None = Field(
        default=None, description="Conceito para desempenho excepcional", min_length=10
    )


class QuesitoFixo(QuesitoCriterio):
    """
    Quesito fixo com nome de exibição.

    A chave no JSON (`argumentacao`, `linguagem_juridica`...) é identificador e
    segue em snake_case; o texto que vai para a tela é `nome`, com acentuação.
    Opcional para continuar lendo questões salvas antes do campo existir.
    """

    # Aceita um QuesitoCriterio já construído (lê os atributos) em vez de rejeitá-lo
    model_config = ConfigDict(from_attributes=True)

    nome: str | None = Field(default=None, description="Nome de exibição do quesito fixo")


class QuesitosFixos(BaseModel):
    """
    Conjunto de quesitos fixos para avaliação oral.

    Representa os 5 quesitos fundamentais aplicados em todas as questões:
    1. Argumentação jurídica
    2. Raciocínio lógico
    3. Comunicação oral
    4. Domínio do vernáculo
    5. Linguagem jurídica técnica
    """

    argumentacao: QuesitoFixo = Field(
        description="Critérios para avaliação da argumentação jurídica"
    )
    raciocinio: QuesitoFixo = Field(description="Critérios para avaliação do raciocínio lógico")
    comunicacao: QuesitoFixo = Field(description="Critérios para avaliação da comunicação oral")
    vernaculo: QuesitoFixo = Field(description="Critérios para avaliação do domínio do vernáculo")
    linguagem_juridica: QuesitoFixo = Field(
        description="Critérios para avaliação da linguagem jurídica técnica"
    )


class QuesitoPergunta(BaseModel):
    """
    Quesito específico gerado para uma pergunta individual.

    Complementa os quesitos fixos com critérios específicos
    para o conteúdo da pergunta.
    """

    quesito_variavel: str = Field(
        description="Pergunta à qual este quesito se refere", min_length=10, max_length=5000
    )
    criterios: QuesitoCriterio = Field(description="Critérios de avaliação do quesito")


class ReferenciaLegal(BaseModel):
    """
    Representa uma referência legal específica.

    Utilizada para documentar fontes jurídicas consultadas
    durante a geração da questão.
    """

    tipo: str = Field(
        description="Tipo de referência legal",
        pattern=r"^(constituição|lei|decreto|código|súmula|jurisprudência|doutrina|portaria|resolução)$",
    )
    numero: str | None = Field(
        default=None, description="Número da norma ou identificação", max_length=50
    )
    artigo: str | None = Field(
        default=None, description="Artigo específico referenciado", max_length=20
    )
    descricao: str = Field(
        description="Descrição do conteúdo da referência", min_length=10, max_length=200
    )


class TopicoAvaliacao(BaseModel):
    """
    Representa um tópico de avaliação com seus subtópicos relacionados.

    Usado para estruturar os principais temas que devem ser
    abordados na resposta à questão.
    """

    topico_principal: str = Field(
        description="Tópico principal de avaliação", min_length=5, max_length=100
    )
    subtopicos: list[str] = Field(
        default_factory=list, description="Lista de subtópicos relacionados", max_length=20
    )
    peso_avaliativo: float | None = Field(
        default=None, description="Peso deste tópico na avaliação (0.0 a 1.0)", ge=0.0, le=1.0
    )
