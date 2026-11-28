# Imports padrão

# Imports de terceiros
from pydantic import BaseModel, Field

# Imports locais

# Phrases that indicate the LLM summarized RAG/web results instead of creating a scenario
_META_DESCRIPTION_MARKERS = [
    "o conteúdo dos resultados",
    "os resultados de pesquisa",
    "a busca retornou",
    "o resultado da busca",
    "conforme os documentos recuperados",
    "os documentos encontrados",
]

# Patterns indicating the LLM responded to a validation checklist instead of producing content
_CHECKLIST_RESPONSE_MARKERS = [
    "❌ não",
    "❌ sim",
    "✅ não",
    "✅ sim",
    "❌ nao",
]

# Pisos de qualidade do conteúdo gerado.
#
# Eram validadores Pydantic destes modelos e, por isso, bloqueavam a geração:
# a reprovação virava erro de conversão do CrewAI, a crew era repetida três
# vezes e o fluxo abortava sem questão alguma. Agora são avisos — o fluxo os
# registra nas flags e a questão sai marcada para revisão. Os modelos exigem só
# o que, ausente, significa que o modelo não produziu nada.
MIN_SUPPORT_TEXT_WORDS = 150
MIN_ANSWER_PATTERN_WORDS = 200
EXPECTED_QUESTION_COUNT = 2


def support_text_issues(texto_apoio: str) -> list[str]:
    """Problemas de qualidade do texto de apoio, sem bloquear a geração."""
    issues: list[str] = []
    word_count = len(texto_apoio.split())
    if word_count < MIN_SUPPORT_TEXT_WORDS:
        issues.append(f"texto_apoio com {word_count} palavras (mínimo {MIN_SUPPORT_TEXT_WORDS})")
    texto_lower = texto_apoio.lower()
    markers = [m for m in _META_DESCRIPTION_MARKERS if m in texto_lower]
    if markers:
        issues.append(
            f"texto_apoio descreve resultados de busca em vez de narrar um caso ('{markers[0]}')"
        )
    return issues


def answer_pattern_issues(padrao_resposta: str) -> list[str]:
    """Problemas de qualidade do padrão de resposta, sem bloquear a geração."""
    issues: list[str] = []
    texto_lower = padrao_resposta.lower().strip()
    for marker in _CHECKLIST_RESPONSE_MARKERS:
        if texto_lower.startswith(marker):
            issues.append(
                f"padrao_resposta parece responder ao checklist de validação ('{marker}')"
            )
            break
    word_count = len(padrao_resposta.split())
    if word_count < MIN_ANSWER_PATTERN_WORDS:
        issues.append(
            f"padrao_resposta com {word_count} palavras (mínimo {MIN_ANSWER_PATTERN_WORDS})"
        )
    return issues


class QuestionCrewOutput(BaseModel):
    """
    Output da Question Crew - responsável pela geração inicial da questão.

    Esta crew produz o texto de apoio, perguntas iniciais e contexto
    necessário para as próximas etapas do fluxo.

    `disciplina`, `id_materia` e `tipo_texto_apoio` têm default porque o fluxo
    já os conhece: o modelo omitir um metadado não pode custar a questão.
    """

    # Identificação e contexto
    id_materia: str = Field(default="", description="ID da matéria jurídica abordada na questão")
    disciplina: str = Field(default="", description="A disciplina jurídica abordada na questão")

    # Conteúdo principal
    texto_apoio: str = Field(
        description="Texto de apoio contextualizado com 200-400 palavras. DEVE ser uma situação hipotética, caso concreto ou evento contextualizador completo e detalhado.",
    )
    tipo_texto_apoio: str = Field(
        default="",
        description="Tipo do texto de apoio (situação hipotética, texto doutrinário ou evento contextualizador)",
    )
    perguntas: list[str] = Field(
        description="Lista com EXATAMENTE 2 perguntas que compõem o núcleo da questão. OBRIGATÓRIO: sempre 2 perguntas, nem mais nem menos.",
        min_length=1,
    )


class AnswerCrewOutput(BaseModel):
    """
    Output da Answer Crew - responsável pela geração de respostas.

    Esta crew recebe o output da Question Crew e produz os padrões
    de resposta para cada pergunta formulada.
    """

    # Conteúdo principal
    padrao_resposta: str = Field(
        description="Padrão de resposta completo com RESPOSTA À PERGUNTA 1, RESPOSTA À PERGUNTA 2 e seções REFERÊNCIAS. Mínimo 1500 palavras total.",
    )
