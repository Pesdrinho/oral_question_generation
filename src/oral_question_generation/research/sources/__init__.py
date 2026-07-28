"""Clientes das fontes jurídicas oficiais."""

from .base import CircuitBreaker, FonteOficial
from .datajud import DataJudClient
from .lexml import LexMLClient
from .stj_open_data import STJOpenDataClient

__all__ = [
    "FonteOficial",
    "CircuitBreaker",
    "STJOpenDataClient",
    "DataJudClient",
    "LexMLClient",
]
