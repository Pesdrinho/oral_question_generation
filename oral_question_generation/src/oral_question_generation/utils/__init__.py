"""
Módulo de utilitários do sistema de geração de questões jurídicas.

Este módulo consolida funções auxiliares e utilitárias.
"""

from .crew_utils import (
    extrair_resultado_crew,
    validar_output_crew,
    criar_fallback_output
)

from .error_handler import ErrorHandler

__all__ = [
    # Crew utilities
    'extrair_resultado_crew',
    'validar_output_crew',
    'criar_fallback_output',
    
    # Error handling
    'ErrorHandler'
]
