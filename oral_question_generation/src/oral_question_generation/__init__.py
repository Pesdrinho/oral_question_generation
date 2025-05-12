"""
Sistema de Geração de Questões Jurídicas para Concursos Públicos.

Este pacote fornece um sistema completo para geração, formatação e 
armazenamento de questões jurídicas para provas orais de concursos públicos.
"""

# Exportar classes e funções principais
from .models import FlowInput, FlowOutput, QuestaoJuridica
from .main import run_flow, kickoff, plot
from .api import app, iniciar_api

# Versão do pacote
__version__ = '1.0.0'



