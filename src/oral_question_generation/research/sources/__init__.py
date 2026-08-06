"""Clientes das fontes jurídicas oficiais."""

from .base import CircuitBreaker, FonteOficial
from .datajud import DataJudClient
from .jurisprudencias_ai import JurisprudenciasAIClient
from .lexml import LexMLClient
from .planalto import PlanaltoClient, TextoNorma
from .senado_legis import (
    CitacaoNorma,
    NormaSenado,
    SenadoLegisClient,
    StatusArtigo,
    extrair_citacoes,
    resolver_citacao,
)
from .stj_open_data import STJOpenDataClient

__all__ = [
    "FonteOficial",
    "CircuitBreaker",
    "STJOpenDataClient",
    "DataJudClient",
    "LexMLClient",
    "SenadoLegisClient",
    "CitacaoNorma",
    "NormaSenado",
    "StatusArtigo",
    "extrair_citacoes",
    "resolver_citacao",
    "PlanaltoClient",
    "TextoNorma",
    "JurisprudenciasAIClient",
]
