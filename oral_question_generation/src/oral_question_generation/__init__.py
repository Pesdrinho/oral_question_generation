"""
Módulo principal do sistema de geração de questões jurídicas.

Este pacote contém toda a lógica para a geração, gerenciamento
e execução do fluxo de criação de questões.
"""

__version__ = "2.1.0"

# Importar as funções principais para facilitar o acesso
from .main import (
    executar_fluxo_principal
)

# Importar os modelos principais
from .models.flow_models import FlowInput, FlowOutput
from .models.final_output import QuestaoJuridica

# Importar a aplicação FastAPI
from .api import app as api_app

__all__ = [
    # Funções principais
    "executar_fluxo_principal",
    
    # Modelos
    "FlowInput",
    "FlowOutput",
    "QuestaoJuridica",
    
    # API
    "api_app"
]



