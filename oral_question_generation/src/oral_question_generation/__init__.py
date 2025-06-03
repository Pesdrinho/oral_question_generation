"""
Sistema de Geração de Questões Jurídicas para Concursos Públicos.

Este pacote fornece um sistema completo para geração, formatação e 
armazenamento de questões jurídicas para provas orais de concursos públicos.
"""

# Exportar classes e funções principais do sistema refatorado
from .models.flow_models import FlowInput, FlowOutput
from .models.final_output import QuestaoJuridica
from .main_refatorado import main as sistema_principal, executar_sistema

# Versão do pacote
__version__ = '2.0.0'

# Exportações para compatibilidade
__all__ = [
    'FlowInput',
    'FlowOutput', 
    'QuestaoJuridica',
    'sistema_principal',
    'executar_sistema'
]



