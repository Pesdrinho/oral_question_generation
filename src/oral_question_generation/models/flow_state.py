# Imports padrão
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

# Imports de terceiros
from pydantic import BaseModel, Field

# Imports locais
from .crew_outputs import AnswerCrewOutput, QuestionCrewOutput
from .rag_references import ReferenciasRAGCollection


class ContextoExtraidoModel(BaseModel):
    """
    Modelo Pydantic para contexto extraído do texto de apoio.

    Substitui o dataclass ContextoExtraido para garantir
    serialização consistente com model_dump().
    """
    temas_principais: List[str] = Field(default_factory=list)
    palavras_chave: List[str] = Field(default_factory=list)
    institutos_juridicos: List[str] = Field(default_factory=list)
    entidades_mencionadas: List[str] = Field(default_factory=list)
    query_sugerida_rag: str = ""
    query_sugerida_web: str = ""
    disciplina_atual: str = ""

    def para_interpolacao(self) -> Dict[str, str]:
        """
        Retorna dict com valores formatados para interpolação em prompts.
        Garante que todos os campos sejam strings não-vazias.
        """
        return {
            "temas_principais": ", ".join(self.temas_principais) or "Nenhum tema identificado",
            "palavras_chave": ", ".join(self.palavras_chave) or "Nenhuma palavra-chave identificada",
            "institutos_juridicos": ", ".join(self.institutos_juridicos) or "Nenhum instituto identificado",
            "query_sugerida_rag": self.query_sugerida_rag or "Sem sugestão",
            "query_sugerida_web": self.query_sugerida_web or "Sem sugestão"
        }


class QuestaoFlowState(BaseModel):
    """
    Estado estruturado para o QuestaoFlow.

    Este modelo é usado com Flow[QuestaoFlowState] do CrewAI
    para garantir type-safety e serialização consistente.

    IMPORTANTE: Todos os campos são Optional ou têm default
    para permitir inicialização gradual durante o fluxo.
    """
    # ID automático (padrão CrewAI)
    id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="ID único do estado (gerado automaticamente)"
    )

    # Inputs iniciais
    disciplina: str = Field(
        default="",
        description="Disciplina jurídica para a questão"
    )
    id_materia: str = Field(
        default="",
        description="ID único da matéria"
    )

    # Outputs das etapas (tipados)
    question_output: Optional[QuestionCrewOutput] = Field(
        default=None,
        description="Output estruturado da Question Crew"
    )
    contexto_extraido: Optional[ContextoExtraidoModel] = Field(
        default=None,
        description="Contexto extraído do texto de apoio"
    )
    answer_output: Optional[AnswerCrewOutput] = Field(
        default=None,
        description="Output estruturado da Answer Crew"
    )
    quesitos_especificos: List[str] = Field(
        default_factory=list,
        description="Quesitos específicos gerados via LLM"
    )

    # Output final (Any para evitar import circular)
    formatter_output: Optional[Any] = Field(
        default=None,
        description="Questão jurídica formatada (QuestaoJuridica)"
    )

    # Flags de execução para debug
    execution_flags: Dict[str, Any] = Field(
        default_factory=dict,
        description="Flags de erro e warnings da execução"
    )

    # Referências RAG para observabilidade/auditoria
    referencias_rag: Optional[ReferenciasRAGCollection] = Field(
        default=None,
        description="Referências RAG capturadas durante a execução para auditoria"
    )

    # Metadados
    started_at: Optional[datetime] = Field(
        default=None,
        description="Timestamp de início da execução"
    )

    # ============================================================
    # DOCUMENTO-ÂNCORA (estratégia da fonte única)
    # ============================================================
    documento_ancora_titulo: Optional[str] = Field(
        default=None,
        description=(
            "titulo_caso do documento escolhido como âncora após primeira busca RAG. "
            "Toda a questão (texto de apoio, perguntas, resposta) deve derivar dele."
        ),
    )
    documento_ancora_id: Optional[str] = Field(
        default=None,
        description=(
            "Identificador canônico do documento-âncora, derivado dos metadados "
            "do RAG. Preferência: titulo_caso > secao_documento > source_file."
        ),
    )
    documento_ancora_secao: Optional[str] = Field(
        default=None,
        description="secao_documento do documento-âncora (hierarquia canônica)",
    )
    documento_ancora_fonte: Optional[str] = Field(
        default=None,
        description="Arquivo ou URL de origem do documento-âncora.",
    )
    documento_ancora_referencia: Optional[str] = Field(
        default=None,
        description="Referência oficial do documento-âncora, quando disponível.",
    )
    tipo_documento_alvo: Optional[str] = Field(
        default=None,
        description="Tipo derivado do documento-âncora: jurisprudencia | lei | doutrina",
    )

    def get_question_output_dict(self) -> Dict[str, Any]:
        """
        Retorna question_output como dict para interpolação em prompts.

        Adiciona campo 'perguntas_formatadas' automaticamente.
        """
        if not self.question_output:
            return {
                "texto_apoio": "Texto de apoio não disponível",
                "perguntas": [],
                "perguntas_formatadas": "1. Pergunta não disponível",
                "disciplina": self.disciplina,
                "id_materia": self.id_materia,
                "tipo_texto_apoio": "situação hipotética"
            }

        output_dict = self.question_output.model_dump()

        # Adicionar perguntas formatadas para interpolação
        perguntas = output_dict.get("perguntas", [])
        formatadas = [f"{i+1}. {p}" for i, p in enumerate(perguntas)]
        output_dict["perguntas_formatadas"] = "\n".join(formatadas) or "1. Pergunta não disponível"

        return output_dict

    def get_contexto_dict(self) -> Dict[str, str]:
        """
        Retorna contexto extraído formatado para interpolação em prompts.
        """
        if not self.contexto_extraido:
            return ContextoExtraidoModel().para_interpolacao()
        return self.contexto_extraido.para_interpolacao()

    class Config:
        """Configuração do modelo Pydantic."""
        arbitrary_types_allowed = True
