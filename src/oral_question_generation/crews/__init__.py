"""
Módulo de crews para o sistema de geração de questões jurídicas.

Este módulo contém todas as crews especializadas:
- QuestionCrew: Geração da questão base
- AnswerCrew: Geração de padrões de resposta
"""

from .answer_crew.answer_crew import AnswerCrew
from .question_crew.question_crew import QuestionCrew

__all__ = [
    "QuestionCrew",
    "AnswerCrew"
] 