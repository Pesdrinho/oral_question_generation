# Imports padrão
from datetime import datetime
from typing import Dict, List, Optional

# Imports de terceiros
from pydantic import BaseModel, Field, field_validator

# Imports locais
from .base import TopicoAvaliacao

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
        description="Texto de apoio contextualizado com 200-400 palavras. DEVE ser uma situação hipotética, caso concreto ou evento contextualizador completo e detalhado.",
        min_length=500,
    )
    tipo_texto_apoio: str = Field(
        description="Tipo do texto de apoio (situação hipotética, texto doutrinário ou evento contextualizador)"
    )
    perguntas: List[str] = Field(
        description="Lista com EXATAMENTE 2 perguntas que compõem o núcleo da questão. OBRIGATÓRIO: sempre 2 perguntas, nem mais nem menos.",
        min_length=2,
        max_length=2
    )

    @field_validator("texto_apoio")
    @classmethod
    def validate_texto_apoio_word_count(cls, v: str) -> str:
        """Enforce minimum word count and reject meta-descriptions of RAG results."""
        word_count = len(v.split())
        if word_count < 150:
            raise ValueError(
                f"texto_apoio tem apenas {word_count} palavras. "
                f"O MÍNIMO são 200 palavras (150 como tolerância). "
                f"Reescreva o texto de apoio com uma situação hipotética "
                f"detalhada de 200-400 palavras."
            )
        # Reject meta-descriptions of search results
        texto_lower = v.lower()
        for marker in _META_DESCRIPTION_MARKERS:
            if marker in texto_lower:
                raise ValueError(
                    f"texto_apoio contém meta-descrição de resultados de busca "
                    f"('{marker}'). O texto de apoio deve ser uma situação "
                    f"hipotética, caso concreto ou evento contextualizador "
                    f"ORIGINAL, NÃO um resumo dos resultados RAG."
                )
        return v

class AnswerCrewOutput(BaseModel):
    """
    Output da Answer Crew - responsável pela geração de respostas.

    Esta crew recebe o output da Question Crew e produz os padrões
    de resposta para cada pergunta formulada.
    """
    # Conteúdo principal
    padrao_resposta: str = Field(
        description="Padrão de resposta completo com RESPOSTA À PERGUNTA 1, RESPOSTA À PERGUNTA 2 e seções REFERÊNCIAS. Mínimo 1500 palavras total.",
        min_length=500,
    )

    @field_validator("padrao_resposta")
    @classmethod
    def validate_padrao_resposta_content(cls, v: str) -> str:
        """Enforce minimum word count and reject validation-checklist responses."""
        # Reject checklist responses (LLM answered its own validation questions)
        v_lower = v.lower().strip()
        for marker in _CHECKLIST_RESPONSE_MARKERS:
            if v_lower.startswith(marker) or v_lower == marker:
                raise ValueError(
                    f"padrao_resposta parece ser uma resposta ao checklist de validação "
                    f"('{marker}'). O output DEVE ser o padrão de resposta COMPLETO "
                    f"contendo RESPOSTA À PERGUNTA 1 e RESPOSTA À PERGUNTA 2, "
                    f"cada uma com 600-800 palavras e seção REFERÊNCIAS."
                )
        word_count = len(v.split())
        if word_count < 200:
            raise ValueError(
                f"padrao_resposta tem apenas {word_count} palavras. "
                f"O MÍNIMO são 750 palavras por resposta (total ~1500). "
                f"Reescreva o padrão de resposta COMPLETO com RESPOSTA À "
                f"PERGUNTA 1 e RESPOSTA À PERGUNTA 2, cada uma com 600-800 "
                f"palavras, em texto corrido, didático e com seção REFERÊNCIAS."
            )
        return v

 