"""
Camada de persistência.

Mantém o SQL e o formato de linha do Supabase confinados aqui: o resto do
código conversa apenas com os modelos Pydantic. Sem isso, cada mudança de
schema se espalharia pelo flow, pelos scorers e pelos scripts.
"""

from .base import RepositoryError, SupabaseRepository
from .evidence_repository import EvidenceRepository
from .quality_repository import QualityRepository
from .reference_question_repository import ReferenceQuestionRepository

__all__ = [
    "SupabaseRepository",
    "RepositoryError",
    "EvidenceRepository",
    "ReferenceQuestionRepository",
    "QualityRepository",
]
