"""
Sistema de Flow modular para geração de questões jurídicas.

Este módulo organiza todo o sistema de fluxo de trabalho,
incluindo o flow principal, gerenciamento de estado e coordenação.
"""

from .flow_manager import FlowManager
from .questao_flow import QuestaoFlow

__all__ = ["QuestaoFlow", "FlowManager"] 