"""
Utilitários para processamento de outputs das crews.

Este módulo fornece funções auxiliares para extrair e validar
outputs das crews de forma robusta.
"""

import json
import re
from typing import Dict, Any, Optional, Type, TypeVar
from pydantic import BaseModel, ValidationError

T = TypeVar('T', bound=BaseModel)


def extrair_resultado_crew(
    crew_result,
    model_class: Type[T],
    logger=None
) -> Optional[T]:
    """
    Extrai e valida resultado de uma crew usando Pydantic model.
    
    Args:
        crew_result: Resultado bruto da crew
        model_class: Classe Pydantic para validação
        logger: Logger opcional para debug
        
    Returns:
        Instância validada do modelo ou None se falhar
    """
    if logger:
        logger.info(f"Processando resultado da crew para {model_class.__name__}")
    
    # Se já é uma instância do modelo, retornar diretamente
    if isinstance(crew_result, model_class):
        if logger:
            logger.info("Resultado já é uma instância validada")
        return crew_result
    
    # Tentar extrair de pydantic_output (novo CrewAI)
    if hasattr(crew_result, 'pydantic'):
        try:
            if isinstance(crew_result.pydantic, model_class):
                if logger:
                    logger.info("Extraído de crew_result.pydantic")
                return crew_result.pydantic
        except Exception as e:
            if logger:
                logger.warning(f"Erro ao acessar pydantic: {e}")
    
    # Tentar extrair texto bruto
    raw_text = _extrair_texto_bruto(crew_result)
    if not raw_text:
        if logger:
            logger.error("Não foi possível extrair texto do resultado")
        return None
    
    # Tentar parsear como JSON e validar
    json_data = _extrair_json_de_texto(raw_text)
    if json_data:
        try:
            validated = model_class.model_validate(json_data)
            if logger:
                logger.info("Resultado validado com sucesso")
            return validated
        except ValidationError as e:
            if logger:
                logger.error(f"Erro de validação: {e}")
            return None
    
    if logger:
        logger.error("Não foi possível extrair JSON válido do resultado")
    return None


def _extrair_texto_bruto(result) -> Optional[str]:
    """
    Extrai texto bruto de diferentes formatos de resultado.
    
    Args:
        result: Resultado da crew
        
    Returns:
        Texto extraído ou None
    """
    # Tentar diferentes atributos comuns
    for attr in ['raw', 'output', 'content', 'text', 'result']:
        if hasattr(result, attr):
            value = getattr(result, attr)
            if value:
                return str(value)
    
    # Se for string diretamente
    if isinstance(result, str):
        return result
    
    # Se for dict, tentar serializar
    if isinstance(result, dict):
        try:
            return json.dumps(result)
        except:
            pass
    
    return None


def _extrair_json_de_texto(texto: str) -> Optional[Dict[str, Any]]:
    """
    Extrai JSON de um texto que pode conter outros elementos.
    
    Args:
        texto: Texto contendo JSON
        
    Returns:
        Dicionário extraído ou None
    """
    if not texto:
        return None
    
    # Tentar parse direto
    try:
        return json.loads(texto.strip())
    except json.JSONDecodeError:
        pass
    
    # Procurar por JSON entre chaves
    try:
        # Remover blocos de código markdown
        texto_limpo = re.sub(r'```json\s*|\s*```', '', texto)
        
        # Encontrar primeiro { e último }
        start = texto_limpo.find('{')
        end = texto_limpo.rfind('}') + 1
        
        if start != -1 and end > start:
            json_str = texto_limpo[start:end]
            return json.loads(json_str)
    except (json.JSONDecodeError, ValueError):
        pass
    
    return None


def validar_output_crew(
    output: BaseModel,
    campos_obrigatorios: list,
    logger=None
) -> bool:
    """
    Valida se um output da crew contém todos os campos obrigatórios.
    
    Args:
        output: Output da crew (Pydantic model)
        campos_obrigatorios: Lista de nomes de campos obrigatórios
        logger: Logger opcional
        
    Returns:
        True se válido, False caso contrário
    """
    if not output:
        if logger:
            logger.error("Output é None")
        return False
    
    for campo in campos_obrigatorios:
        if not hasattr(output, campo):
            if logger:
                logger.error(f"Campo obrigatório ausente: {campo}")
            return False
        
        valor = getattr(output, campo)
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            if logger:
                logger.error(f"Campo obrigatório vazio: {campo}")
            return False
    
    if logger:
        logger.info("Output validado com sucesso")
    return True


def criar_fallback_output(
    model_class: Type[T],
    dados_fallback: Dict[str, Any]
) -> T:
    """
    Cria um output de fallback quando a crew falha.
    
    Args:
        model_class: Classe do modelo Pydantic
        dados_fallback: Dados para preencher o fallback
        
    Returns:
        Instância do modelo com dados de fallback
    """
    return model_class.model_validate(dados_fallback)

