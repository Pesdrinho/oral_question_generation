"""
Módulo de crews para o sistema de geração de questões jurídicas.

Este módulo contém todas as crews especializadas:
- QuestionCrew: Geração da questão base
- AnswerCrew: Geração de padrões de resposta
- FormatterCrew: Formatação final
"""

from .question_crew.question_crew import QuestionCrew
from .answer_crew.answer_crew import AnswerCrew
from .formatter_crew.formatter_crew import FormatterCrew

__all__ = [
    "QuestionCrew",
    "AnswerCrew", 
    "FormatterCrew"
] 