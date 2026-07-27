"""
Módulo principal do sistema de geração de questões jurídicas.

Este pacote contém toda a lógica para a geração, gerenciamento
e execução do fluxo de criação de questões.
"""

__version__ = "2.1.0"

# Importar as funções principais para facilitar o acesso
try:
    from .main import (
        executar_fluxo_principal
    )
except ImportError as exc:
    def executar_fluxo_principal(*args, _exc=exc, **kwargs):
        raise ImportError(
            "Dependências opcionais do fluxo não estão disponíveis. "
            "Instale as dependências do projeto para executar a geração."
        ) from _exc

# Importar os modelos principais
from .models.flow_models import FlowInput, FlowOutput
from .models.final_output import QuestaoJuridica

# Importar a aplicação FastAPI
try:
    from .api import app as api_app
except ImportError:
    api_app = None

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

