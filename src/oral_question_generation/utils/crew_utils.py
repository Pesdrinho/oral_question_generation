"""
Utilitários para processamento de outputs das crews.

REFATORAÇÃO v2.0:
- Suporte a múltiplas versões do CrewAI (pydantic, output, raw)
- Extração robusta com fallbacks
- Compatibilidade com CrewAI 0.100+ e 0.118+
"""

import json
import re
from typing import Any, Dict, Optional, Type, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar('T', bound=BaseModel)


def extrair_resultado_crew(
    crew_result,
    model_class: Type[T],
    logger=None
) -> Optional[T]:
    """
    Extrai e valida resultado de uma crew usando Pydantic model.

    Suporta múltiplas versões do CrewAI:
    - crew_result.pydantic (versões mais antigas)
    - crew_result.output (versões intermediárias)
    - crew_result como TaskOutput direto (versões mais recentes)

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

    # PRIORIDADE 1: Tentar pydantic (CrewAI 0.100+)
    pydantic_output = _extrair_pydantic_output(crew_result, model_class, logger)
    if pydantic_output:
        return pydantic_output

    # PRIORIDADE 2: Tentar output direto (CrewAI 0.118+)
    output_obj = _extrair_output_object(crew_result, model_class, logger)
    if output_obj:
        return output_obj

    # PRIORIDADE 3: Extrair de texto bruto e parsear JSON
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
                logger.info("Resultado validado via JSON parsing")
            return validated
        except ValidationError as e:
            if logger:
                logger.error(f"Erro de validação JSON: {e}")

    if logger:
        logger.error("Não foi possível extrair output válido do resultado")
    return None


def _extrair_pydantic_output(
    crew_result,
    model_class: Type[T],
    logger=None
) -> Optional[T]:
    """
    Tenta extrair de crew_result.pydantic (versões mais antigas do CrewAI).
    """
    # Verificar atributo pydantic
    if hasattr(crew_result, 'pydantic') and crew_result.pydantic is not None:
        try:
            pydantic_obj = crew_result.pydantic
            if isinstance(pydantic_obj, model_class):
                if logger:
                    logger.info("Extraído de crew_result.pydantic")
                return pydantic_obj
            # Tentar converter se for dict
            if isinstance(pydantic_obj, dict):
                validated = model_class.model_validate(pydantic_obj)
                if logger:
                    logger.info("Extraído de crew_result.pydantic (dict)")
                return validated
        except Exception as e:
            if logger:
                logger.warning(f"Erro ao acessar pydantic: {e}")

    return None


def _extrair_output_object(
    crew_result,
    model_class: Type[T],
    logger=None
) -> Optional[T]:
    """
    Tenta extrair de crew_result.output ou atributos diretos (CrewAI 0.118+).

    Em versões mais recentes, o output_pydantic da Task pode resultar
    em um objeto diretamente no resultado.
    """
    # Verificar se o resultado tem tasks_output
    if hasattr(crew_result, 'tasks_output') and crew_result.tasks_output:
        for task_output in crew_result.tasks_output:
            # Verificar pydantic no task_output
            if hasattr(task_output, 'pydantic') and task_output.pydantic:
                if isinstance(task_output.pydantic, model_class):
                    if logger:
                        logger.info("Extraído de tasks_output[].pydantic")
                    return task_output.pydantic
            # Verificar output_pydantic
            if hasattr(task_output, 'output_pydantic') and task_output.output_pydantic:
                if isinstance(task_output.output_pydantic, model_class):
                    if logger:
                        logger.info("Extraído de tasks_output[].output_pydantic")
                    return task_output.output_pydantic

    # Verificar atributo output direto
    if hasattr(crew_result, 'output'):
        output = crew_result.output
        if isinstance(output, model_class):
            if logger:
                logger.info("Extraído de crew_result.output")
            return output
        # Se output for dict, tentar validar
        if isinstance(output, dict):
            try:
                validated = model_class.model_validate(output)
                if logger:
                    logger.info("Extraído de crew_result.output (dict)")
                return validated
            except ValidationError:
                pass

    return None


def _extrair_texto_bruto(result) -> Optional[str]:
    """
    Extrai texto bruto de diferentes formatos de resultado.

    Args:
        result: Resultado da crew

    Returns:
        Texto extraído ou None
    """
    # Tentar diferentes atributos comuns (ordem de prioridade)
    atributos = ['raw', 'raw_output', 'output', 'content', 'text', 'result']

    for attr in atributos:
        if hasattr(result, attr):
            value = getattr(result, attr)
            if value:
                return str(value)

    # Verificar tasks_output para raw
    if hasattr(result, 'tasks_output') and result.tasks_output:
        for task_output in result.tasks_output:
            if hasattr(task_output, 'raw') and task_output.raw:
                return str(task_output.raw)

    # Se for string diretamente
    if isinstance(result, str):
        return result

    # Se for dict, tentar serializar
    if isinstance(result, dict):
        try:
            return json.dumps(result, ensure_ascii=False)
        except Exception:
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

    # Remover blocos de código markdown
    texto_limpo = re.sub(r'```json\s*|\s*```', '', texto)
    texto_limpo = re.sub(r'```\s*|\s*```', '', texto_limpo)

    # Tentar parse direto
    try:
        return json.loads(texto_limpo.strip())
    except json.JSONDecodeError:
        pass

    # Procurar por JSON entre chaves
    try:
        # Encontrar primeiro { e último }
        start = texto_limpo.find('{')
        end = texto_limpo.rfind('}') + 1

        if start != -1 and end > start:
            json_str = texto_limpo[start:end]
            return json.loads(json_str)
    except (json.JSONDecodeError, ValueError):
        pass

    # Tentar encontrar array JSON
    try:
        start = texto_limpo.find('[')
        end = texto_limpo.rfind(']') + 1

        if start != -1 and end > start:
            json_str = texto_limpo[start:end]
            array = json.loads(json_str)
            if array and isinstance(array, list) and len(array) > 0:
                # Se é array, pegar primeiro item se for dict
                if isinstance(array[0], dict):
                    return array[0]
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
        if valor is None:
            if logger:
                logger.error(f"Campo obrigatório é None: {campo}")
            return False

        # Verificar strings vazias
        if isinstance(valor, str) and not valor.strip():
            if logger:
                logger.error(f"Campo obrigatório vazio: {campo}")
            return False

        # Verificar listas vazias (se for lista obrigatória)
        if isinstance(valor, list) and len(valor) == 0:
            if logger:
                logger.warning(f"Campo lista está vazio: {campo}")
            # Não retorna False para listas vazias, apenas warning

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
