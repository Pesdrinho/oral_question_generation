"""
Módulo principal do sistema de geração de questões jurídicas.

Este pacote contém toda a lógica para a geração, gerenciamento
e execução do fluxo de criação de questões.
"""

__version__ = "2.1.0"

# Importar as funções principais para facilitar o acesso
from .main import (
    main as sistema_principal,
    executar_fluxo_principal,
    solicitar_disciplina,
    exibir_resultado
)

# Importar os modelos principais
from .models import FlowInput, FlowOutput, QuestaoJuridica

# Importar a aplicação FastAPI
from .api import app as api_app

__all__ = [
    # Funções principais
    "sistema_principal",
    "executar_fluxo_principal",
    "solicitar_disciplina",
    "exibir_resultado",
    
    # Modelos
    "FlowInput",
    "FlowOutput",
    "QuestaoJuridica",
    
    # API
    "api_app"
]



