# Imports padrão
import os
from typing import Dict, Any

# Imports de terceiros
import yaml


def load_yaml(file_path: str) -> Dict[str, Any]:
    """
    Carrega um arquivo YAML e retorna seu conteúdo como um dicionário.
    
    Args:
        file_path: Caminho para o arquivo YAML
        
    Returns:
        Dicionário com o conteúdo do arquivo YAML
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")
    
    with open(file_path, 'r', encoding='utf-8') as file:
        try:
            return yaml.safe_load(file)
        except yaml.YAMLError as e:
            raise ValueError(f"Erro ao carregar arquivo YAML: {e}")


def get_crew_config_path(crew_name: str, config_type: str) -> str:
    """
    Retorna o caminho para um arquivo de configuração de uma crew.
    
    Args:
        crew_name: Nome da crew (diretório)
        config_type: Tipo de configuração ('agents' ou 'tasks')
        
    Returns:
        Caminho para o arquivo de configuração
    """
    base_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    config_path = os.path.join(
        base_path, 
        "crews", 
        crew_name,
        "config",
        f"{config_type}.yaml"
    )
    return config_path


def load_crew_config(crew_name: str, config_type: str) -> Dict[str, Any]:
    """
    Carrega a configuração de uma crew.
    
    Args:
        crew_name: Nome da crew (diretório)
        config_type: Tipo de configuração ('agents' ou 'tasks')
        
    Returns:
        Dicionário com a configuração da crew
    """
    config_path = get_crew_config_path(crew_name, config_type)
    return load_yaml(config_path) 