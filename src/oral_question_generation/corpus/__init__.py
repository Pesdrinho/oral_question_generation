"""Importação do corpus histórico de questões."""

from .pdf_parser import (
    QuestaoExtraida,
    extrair_questoes,
    ler_pdf,
    normalizar_disciplina,
)

__all__ = ["QuestaoExtraida", "extrair_questoes", "ler_pdf", "normalizar_disciplina"]
