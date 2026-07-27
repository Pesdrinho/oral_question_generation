"""
Módulo de utilitários do sistema de geração de questões jurídicas.

Este módulo consolida funções auxiliares e utilitárias.
"""

from .chunking_utils import MarkdownChunker, MetadataExtractor
from .coherence_validator import (
    CoherenceValidationResult,
    extrair_temas,
    gerar_alerta_desconexao,
    validar_coerencia,
)
from .context_extractor import (
    ContextoExtraido,
    extrair_contexto_juridico,
    formatar_contexto_para_prompt,
)
from .crew_utils import criar_fallback_output, extrair_resultado_crew, validar_output_crew
from .enunciado_validator import EnunciadoValidator, ValidationResult, validate_enunciado
from .error_handler import ErrorHandler
from .search_cache import SearchCache, cached_search, clear_cache, get_cache_stats

__all__ = [
    # Crew utilities
    'extrair_resultado_crew',
    'validar_output_crew',
    'criar_fallback_output',
    
    # Error handling
    'ErrorHandler',
    
    # Enunciado validation
    'EnunciadoValidator',
    'ValidationResult',
    'validate_enunciado',
    
    # Context extraction
    'ContextoExtraido',
    'extrair_contexto_juridico',
    'formatar_contexto_para_prompt',
    
    # Search cache
    'SearchCache',
    'cached_search',
    'get_cache_stats',
    'clear_cache',
    
    # Coherence validation
    'CoherenceValidationResult',
    'validar_coerencia',
    'gerar_alerta_desconexao',
    'extrair_temas',

    # Chunking utilities
    'MarkdownChunker',
    'MetadataExtractor'
]
