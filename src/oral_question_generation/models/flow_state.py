# Imports padrão
import uuid
from datetime import datetime
from typing import Any

# Imports de terceiros
from pydantic import BaseModel, Field

# Imports locais
from .crew_outputs import AnswerCrewOutput, QuestionCrewOutput
from .evidence import EvidenceBundle
from .generation_context import GenerationContext
from .quality_score import QuestionQualityReport
from .rag_references import ReferenciasRAGCollection


class ContextoExtraidoModel(BaseModel):
    """
    Modelo Pydantic para contexto extraído do texto de apoio.

    Substitui o dataclass ContextoExtraido para garantir
    serialização consistente com model_dump().
    """

    temas_principais: list[str] = Field(default_factory=list)
    palavras_chave: list[str] = Field(default_factory=list)
    institutos_juridicos: list[str] = Field(default_factory=list)
    entidades_mencionadas: list[str] = Field(default_factory=list)
    query_sugerida_rag: str = ""
    query_sugerida_web: str = ""
    disciplina_atual: str = ""

    def para_interpolacao(self) -> dict[str, str]:
        """
        Retorna dict com valores formatados para interpolação em prompts.
        Garante que todos os campos sejam strings não-vazias.
        """
        return {
            "temas_principais": ", ".join(self.temas_principais) or "Nenhum tema identificado",
            "palavras_chave": ", ".join(self.palavras_chave)
            or "Nenhuma palavra-chave identificada",
            "institutos_juridicos": ", ".join(self.institutos_juridicos)
            or "Nenhum instituto identificado",
            "query_sugerida_rag": self.query_sugerida_rag or "Sem sugestão",
            "query_sugerida_web": self.query_sugerida_web or "Sem sugestão",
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
        description="ID único do estado (gerado automaticamente)",
    )

    # Inputs iniciais
    disciplina: str = Field(default="", description="Disciplina jurídica para a questão")
    id_materia: str = Field(default="", description="ID único da matéria")
    tema: str = Field(default="", description="Tema jurídico opcional e reproduzível")
    context_id: str = Field(default="", description="Contexto previamente preparado pela API")

    # Outputs das etapas (tipados)
    question_output: QuestionCrewOutput | None = Field(
        default=None, description="Output estruturado da Question Crew"
    )
    contexto_extraido: ContextoExtraidoModel | None = Field(
        default=None, description="Contexto extraído do texto de apoio"
    )
    answer_output: AnswerCrewOutput | None = Field(
        default=None, description="Output estruturado da Answer Crew"
    )
    # Anotado como list[str] por engano: o campo sempre carregou objetos
    # `QuesitoPergunta`. Tipado como Any para não induzir a erro quem lê —
    # o tipo concreto vem de `models.base.QuesitoPergunta`.
    quesitos_especificos: list[Any] = Field(
        default_factory=list,
        description="Quesitos específicos (QuesitoPergunta) gerados via LLM",
    )

    # Output final (Any para evitar import circular)
    formatter_output: Any | None = Field(
        default=None, description="Questão jurídica formatada (QuestaoJuridica)"
    )

    # Flags de execução para debug
    execution_flags: dict[str, Any] = Field(
        default_factory=dict, description="Flags de erro e warnings da execução"
    )

    # Referências RAG para observabilidade/auditoria
    referencias_rag: ReferenciasRAGCollection | None = Field(
        default=None, description="Referências RAG capturadas durante a execução para auditoria"
    )

    # ============================================================
    # EVIDÊNCIA E QUALIDADE
    # ============================================================
    # O bundle é congelado antes da geração: a Question Crew passa a derivar
    # dele em vez de fazer busca livre. O relatório de qualidade é produzido
    # depois dos quesitos e alimenta o publication gate.
    evidence_bundle: EvidenceBundle | None = Field(
        default=None,
        description="Pacote probatório congelado antes da geração",
    )
    generation_context: GenerationContext | None = Field(
        default=None,
        description="Contexto auditável preparado antes de iniciar qualquer crew",
    )
    quality_report: QuestionQualityReport | None = Field(
        default=None,
        description="Relatório de qualidade produzido após a geração dos quesitos",
    )

    # Metadados
    started_at: datetime | None = Field(default=None, description="Timestamp de início da execução")

    # ============================================================
    # DOCUMENTO-ÂNCORA (estratégia da fonte única)
    # ============================================================
    documento_ancora_titulo: str | None = Field(
        default=None,
        description=(
            "titulo_caso do documento escolhido como âncora após primeira busca RAG. "
            "Toda a questão (texto de apoio, perguntas, resposta) deve derivar dele."
        ),
    )
    documento_ancora_id: str | None = Field(
        default=None,
        description=(
            "Identificador canônico do documento-âncora, derivado dos metadados "
            "do RAG. Preferência: titulo_caso > secao_documento > source_file."
        ),
    )
    documento_ancora_secao: str | None = Field(
        default=None,
        description="secao_documento do documento-âncora (hierarquia canônica)",
    )
    documento_ancora_fonte: str | None = Field(
        default=None,
        description="Arquivo ou URL de origem do documento-âncora.",
    )
    documento_ancora_referencia: str | None = Field(
        default=None,
        description="Referência oficial do documento-âncora, quando disponível.",
    )
    tipo_documento_alvo: str | None = Field(
        default=None,
        description="Tipo derivado do documento-âncora: jurisprudencia | lei | doutrina",
    )

    # ============================================================
    # JURISPRUDÊNCIA E LEGISLAÇÃO RECUPERADAS
    # ============================================================
    # A jurisprudência é buscada no início do fluxo, com query formulada pelo
    # agente, e permanece aqui até o fim: o texto de apoio, as perguntas e o
    # padrão de resposta derivam do mesmo julgado. Guardá-la só no bundle não
    # bastaria — o bundle mistura julgados com normas e trechos de corpus, e
    # cada etapa precisa da fatia certa.
    consulta_jurisprudencia: str = Field(
        default="",
        description="Query de jurisprudência formulada pelo agente no início do fluxo",
    )
    jurisprudencias_ai_consultada: bool = Field(
        default=False,
        description="Se o jurisprudencias.ai foi efetivamente chamado na pesquisa (token configurado e fonte não pulada)",
    )
    jurisprudencias_ai_debug: dict[str, Any] = Field(
        default_factory=dict,
        description="Debug: query enviada, itens retornados e erro (se houver) do jurisprudencias.ai",
    )
    jurisprudencia_recuperada: list[Any] = Field(
        default_factory=list,
        description="EvidenceItem dos julgados recuperados, mantidos em contexto até o fim",
    )
    legislacao_consultada: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Consultas de legislação feitas na geração, com vigência e texto apurados",
    )

    @property
    def dispositivos_revogados(self) -> list[str]:
        """
        Dispositivos citados que o Senado aponta como revogados.

        É o dado que faltava a `gate_revoked_law_use`, que até agora aprovava
        tudo por não ter como saber.
        """
        return [
            f"{d.get('norma')} art. {d.get('artigo')}"
            for d in self.legislacao_consultada
            if d.get("revogado")
        ]

    def get_jurisprudencia_para_prompt(self, limite: int = 1, max_chars: int = 12_000) -> str:
        """
        Renderiza a jurisprudência para interpolação em prompt.

        O fluxo seleciona um único documento. O teto amplo evita despejar
        decisões excepcionalmente longas no prompt sem reduzir a íntegra ao
        mesmo volume de uma ementa.
        """
        if not self.jurisprudencia_recuperada:
            return "Nenhuma jurisprudência recuperada para esta geração."

        partes = []
        for i, item in enumerate(self.jurisprudencia_recuperada[:limite], 1):
            identificacao = " | ".join(
                p
                for p in (
                    getattr(item, "title", ""),
                    getattr(item, "tribunal", "") or "",
                    getattr(item, "judging_body", "") or "",
                    str(getattr(item, "decision_date", "") or ""),
                )
                if p
            )
            texto = (getattr(item, "full_text", "") or "")[:max_chars]
            partes.append(f"[{i}] {identificacao}\n{texto}")
        return "\n\n".join(partes)

    def get_question_output_dict(self) -> dict[str, Any]:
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
                "tipo_texto_apoio": "situação hipotética",
            }

        output_dict = self.question_output.model_dump()

        # Adicionar perguntas formatadas para interpolação
        perguntas = output_dict.get("perguntas", [])
        formatadas = [f"{i + 1}. {p}" for i, p in enumerate(perguntas)]
        output_dict["perguntas_formatadas"] = "\n".join(formatadas) or "1. Pergunta não disponível"

        return output_dict

    def get_contexto_dict(self) -> dict[str, str]:
        """
        Retorna contexto extraído formatado para interpolação em prompts.
        """
        if not self.contexto_extraido:
            return ContextoExtraidoModel().para_interpolacao()
        return self.contexto_extraido.para_interpolacao()

    class Config:
        """Configuração do modelo Pydantic."""

        arbitrary_types_allowed = True
