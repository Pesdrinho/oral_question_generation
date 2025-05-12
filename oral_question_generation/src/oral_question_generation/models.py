from typing import Dict, List, Optional
from pydantic import BaseModel, Field

class QuesitoCriterio(BaseModel):
    """Modelo para representar um quesito de critério de correção."""
    conceito_0: str = Field(description="Descrição do conceito 0 do quesito")
    conceito_1: str = Field(description="Descrição do conceito 1 do quesito")
    conceito_2: str = Field(description="Descrição do conceito 2 do quesito")
    conceito_3: Optional[str] = Field(description="Descrição do conceito 3 do quesito, se aplicável", default=None)
    conceito_4: Optional[str] = Field(description="Descrição do conceito 4 do quesito, se aplicável", default=None)

class QuesitosFixos(BaseModel):
    """Modelo para representar os quesitos fixos de correção."""
    argumentacao: QuesitoCriterio = Field(description="Critérios para avaliação da capacidade de argumentação")
    raciocinio: QuesitoCriterio = Field(description="Critérios para avaliação da articulação do raciocínio")
    comunicacao: QuesitoCriterio = Field(description="Critérios para avaliação da capacidade de comunicação oral")
    vernaculo: QuesitoCriterio = Field(description="Critérios para avaliação do uso correto do vernáculo")
    linguagem_juridica: QuesitoCriterio = Field(description="Critérios para avaliação da precisão da linguagem jurídica")

class QuesitoPergunta(BaseModel):
    """Modelo para representar um quesito específico de uma pergunta."""
    quesito_variavel: str = Field(description="Avaliação da coerência com a pergunta específica que gerou este quesito")
    criterios: QuesitoCriterio = Field(description="Critérios de avaliação para esta pergunta específica")

class QuestaoJuridica(BaseModel):
    """Modelo completo para representar uma questão jurídica de concurso."""
    id_materia: str = Field(description="ID da matéria jurídica abordada na questão")
    disciplina: str = Field(description="A disciplina jurídica abordada na questão")
    texto_apoio: str = Field(description="Texto de apoio para contextualizar a questão (situação hipotética, texto doutrinário ou evento contextualizador)")
    tipo_texto_apoio: str = Field(description="Tipo do texto de apoio (situação hipotética, texto doutrinário ou evento contextualizador)")
    perguntas: List[str] = Field(description="Lista de perguntas que compõem o núcleo da questão")
    topicos_avaliacao: List[Dict[str, List[str]]] = Field(
        description="Tópicos e subtópicos abordados na questão",
        default_factory=list
    )
    padrao_resposta: str = Field(description="Texto explicativo com o padrão de resposta esperado")
    referencias_legais: List[Dict[str, str]] = Field(
        description="Referências a dispositivos legais citados no padrão de resposta",
        default_factory=list
    )
    quesitos_fixos: QuesitosFixos = Field(description="Quesitos fixos de avaliação")
    quesitos_especificos: List[QuesitoPergunta] = Field(
        description="Quesitos específicos para cada pergunta da questão",
        default_factory=list
    )

class QuestionState(BaseModel):
    """Estado do fluxo de geração de questões."""
    id_materia: str = ""
    disciplina: str = ""
    questao_parcial: Dict = {}
    padrao_resposta: str = ""
    questao_completa: Optional[QuestaoJuridica] = None 

# Adicionar novos modelos para entrada e saída do fluxo
class FlowInput(BaseModel):
    """Modelo para entrada de dados no fluxo de geração de questões."""
    disciplina: str = Field(description="A disciplina jurídica para a qual gerar a questão", default="Direito Constitucional")
    id_materia: Optional[str] = Field(description="ID da matéria, será preenchido automaticamente se não fornecido", default=None)
    custom_instructions: Optional[str] = Field(description="Instruções customizadas para a geração da questão", default=None)

class FlowOutput(BaseModel):
    """Modelo para saída de dados do fluxo de geração de questões."""
    questao: QuestaoJuridica = Field(description="A questão jurídica gerada completa")
    arquivo_salvo: str = Field(description="Caminho onde o arquivo JSON foi salvo")
    status: str = Field(description="Status da operação: 'success' ou 'error'")
    mensagem: Optional[str] = Field(description="Mensagem adicional sobre o resultado", default=None)

# Modelos para Outputs Estruturados das Crews
class PerguntasGeradas(BaseModel):
    """Modelo para o output estruturado do asking_generator."""
    perguntas: List[str] = Field(description="Lista de 2-3 perguntas geradas sobre o tópico.")

class QuestaoParcialGerada(BaseModel):
    """Modelo para o output estruturado do question_generator (sem o padrão de resposta)."""
    texto_apoio: str = Field(description="Texto de apoio gerado para a questão.")
    tipo_texto_apoio: str = Field(description="Tipo do texto de apoio (situação hipotética, texto doutrinário ou evento contextualizador).")
    topicos_avaliacao: List[Dict[str, List[str]]] = Field(description="Tópicos e subtópicos abordados na questão.")

class PadraoRespostaGerada(BaseModel):
    """Modelo para o output estruturado do answer_generator."""
    padrao_resposta: str = Field(description="Padrão de resposta gerado para a questão.")
    referencias_legais: List[Dict[str, str]] = Field(description="Referências a dispositivos legais citados no padrão de resposta.")

