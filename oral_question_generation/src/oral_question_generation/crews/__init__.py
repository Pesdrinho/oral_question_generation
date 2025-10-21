"""
Módulo de crews para o sistema de geração de questões jurídicas.

Este módulo contém todas as crews especializadas:
- QuestionCrew: Geração da questão base
- AnswerCrew: Geração de padrões de resposta
"""

from crews.question_crew.question_crew import QuestionCrew
from crews.answer_crew.answer_crew import AnswerCrew

__all__ = [
    "QuestionCrew",
    "AnswerCrew"
] 