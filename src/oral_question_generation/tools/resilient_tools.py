"""
Wrappers Resilientes e Contextualizados para Ferramentas.

Este módulo fornece wrappers que:
1. Tornam as ferramentas resilientes a falhas
2. Validam se as queries estão contextualizadas com o tema da questão
3. Registram erros para debug
"""

import traceback
from typing import Any, List, Optional, Type

from pydantic import BaseModel, Field, PrivateAttr

try:
    from crewai.tools import BaseTool
    CREWAI_AVAILABLE = True
except ImportError:
    CREWAI_AVAILABLE = False

from ..models.error_flags import (
    ErrorSeverity,
    ErrorSource,
    FlowExecutionContext
)


class ResilientToolInput(BaseModel):
    """Input schema genérico para ferramentas resilientes."""
    query: str = Field(description="Consulta de busca")
    
    class Config:
        extra = "allow"


# Armazenamento global de contexto para as ferramentas
_CONTEXT_STORE: dict = {
    "temas_principais": [],
    "palavras_chave": [],
    "query_sugerida_rag": "",
    "query_sugerida_web": ""
}


def set_tool_context(contexto: dict):
    """
    Define o contexto para validação das ferramentas.
    
    Deve ser chamado antes de iniciar a Answer Crew.
    """
    global _CONTEXT_STORE
    _CONTEXT_STORE = {
        "temas_principais": contexto.get("temas_principais", []),
        "palavras_chave": contexto.get("palavras_chave", []),
        "query_sugerida_rag": contexto.get("query_sugerida_rag", ""),
        "query_sugerida_web": contexto.get("query_sugerida_web", "")
    }


def get_tool_context() -> dict:
    """Retorna o contexto atual das ferramentas."""
    return _CONTEXT_STORE.copy()


def clear_tool_context():
    """Limpa o contexto das ferramentas."""
    global _CONTEXT_STORE
    _CONTEXT_STORE = {
        "temas_principais": [],
        "palavras_chave": [],
        "query_sugerida_rag": "",
        "query_sugerida_web": ""
    }


# Armazenamento global dos resultados RAG para observabilidade
_RAG_RESULTS_STORE: list = []


def get_rag_results() -> list:
    """Retorna todos os resultados RAG capturados durante a execução."""
    return _RAG_RESULTS_STORE.copy()


def clear_rag_results():
    """Limpa os resultados RAG capturados."""
    global _RAG_RESULTS_STORE
    _RAG_RESULTS_STORE = []


def get_fallback_response(tool_name: str, query: str, error: str) -> str:
    """
    Gera uma resposta de fallback quando a ferramenta falha.
    
    A resposta indica claramente que a ferramenta falhou e orienta
    o agente a não usar informações que deveriam vir dessa fonte.
    """
    return f"""
═══════════════════════════════════════════════════════════════════════════════════
⚠️  AVISO: FERRAMENTA "{tool_name}" INDISPONÍVEL
═══════════════════════════════════════════════════════════════════════════════════

A busca por "{query}" não pôde ser realizada devido a um erro técnico.

ERRO: {error}

INSTRUÇÕES IMPORTANTES:
1. NÃO cite legislação, súmulas ou precedentes específicos sobre este tema
2. Limite-se a princípios gerais e conceitos doutrinários amplos
3. Indique que "a fundamentação específica requer pesquisa adicional"
4. NÃO invente dispositivos ou decisões judiciais

═══════════════════════════════════════════════════════════════════════════════════
"""


def get_context_warning(query: str, sugestao: str) -> str:
    """
    Gera um aviso quando a query não está contextualizada.
    """
    contexto = get_tool_context()
    return f"""
═══════════════════════════════════════════════════════════════════════════════════
⚠️  AVISO: QUERY NÃO CONTEXTUALIZADA
═══════════════════════════════════════════════════════════════════════════════════

Sua busca "{query}" parece não estar relacionada ao texto de apoio.

TEMAS DO TEXTO DE APOIO: {', '.join(contexto.get('temas_principais', []))}
PALAVRAS-CHAVE: {', '.join(contexto.get('palavras_chave', []))}

QUERY SUGERIDA: {sugestao}

Por favor, reformule sua busca usando termos relacionados ao caso específico.
Sua busca DEVE mencionar os temas do texto de apoio!

EXEMPLO:
- ❌ ERRADO: "{query}"
- ✅ CORRETO: "{sugestao}"

═══════════════════════════════════════════════════════════════════════════════════
"""


def validate_query_context(query: str) -> tuple[bool, float]:
    """
    Valida se a query está contextualizada com o tema da questão.
    
    Returns:
        Tuple[bool, float]: (é_contextualizada, score_de_relevância)
    """
    contexto = get_tool_context()
    query_lower = query.lower()
    
    temas = contexto.get("temas_principais", [])
    palavras_chave = contexto.get("palavras_chave", [])
    
    # Se não há contexto definido, aceitar qualquer query
    if not temas and not palavras_chave:
        return True, 1.0
    
    # Contar termos do contexto presentes na query
    termos_encontrados = 0
    total_termos = len(temas) + len(palavras_chave)
    
    for tema in temas:
        if tema.lower() in query_lower:
            termos_encontrados += 2  # Temas têm peso maior
    
    for palavra in palavras_chave:
        if palavra.lower() in query_lower:
            termos_encontrados += 1
    
    # Calcular score
    max_score = len(temas) * 2 + len(palavras_chave)
    score = termos_encontrados / max_score if max_score > 0 else 1.0
    
    # Considerar contextualizada se score >= 0.2 (pelo menos 20% dos termos)
    is_contextual = score >= 0.2
    
    return is_contextual, score


if CREWAI_AVAILABLE:
    class ContextAwareSupabaseVectorTool(BaseTool):
        """
        Wrapper resiliente e contextualizado para SupabaseVectorTool.
        
        Valida se as queries estão relacionadas ao contexto do texto de apoio
        e captura erros para permitir que o fluxo continue.
        """
        
        name: str = "Supabase Legal RAG Tool"
        description: str = """
        Ferramenta de busca vetorial semântica em documentos jurídicos.
        
        USE ESTA FERRAMENTA OBRIGATORIAMENTE para buscar:
        - Legislação (leis, artigos, incisos)
        - Jurisprudência (súmulas, teses, precedentes)
        - Doutrina especializada
        
        IMPORTANTE: Suas queries DEVEM estar relacionadas ao texto de apoio!
        Se a ferramenta falhar ou a query não estiver contextualizada, 
        você receberá instruções alternativas.
        """
        args_schema: Type[BaseModel] = ResilientToolInput
        
        _inner_tool: Optional[Any] = PrivateAttr(default=None)
        _initialization_error: Optional[str] = PrivateAttr(default=None)
        _call_count: int = PrivateAttr(default=0)
        _max_calls: int = PrivateAttr(default=3)  # Limite de chamadas
        
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._inner_tool = None
            self._initialization_error = None
            self._call_count = 0
            self._max_calls = kwargs.get('max_calls', 3)
            self._try_initialize()
        
        def _try_initialize(self):
            """Tenta inicializar a ferramenta interna."""
            try:
                from .supabase_vector_tool import SupabaseVectorTool, SUPABASE_AVAILABLE
                
                if not SUPABASE_AVAILABLE:
                    self._initialization_error = "Dependências do Supabase não instaladas"
                    return
                
                self._inner_tool = SupabaseVectorTool()
                
            except ImportError as e:
                self._initialization_error = f"Import error: {str(e)}"
            except ValueError as e:
                self._initialization_error = f"Configuração inválida: {str(e)}"
            except Exception as e:
                self._initialization_error = f"Erro de inicialização: {str(e)}"
        
        def _run(self, query: str = "", **kwargs) -> str:
            """Executa a busca com validação de contexto e tratamento de erros."""
            context = FlowExecutionContext.get_instance()
            flags = context.get_flags()
            
            # Extrair query de kwargs se necessário
            if not query and kwargs:
                query = kwargs.get('query', '') or kwargs.get('q', '')
            
            if not query:
                return "Por favor, forneça uma consulta de busca."
            
            # Verificar limite de chamadas
            self._call_count += 1
            if self._call_count > self._max_calls:
                flags.add_warning(
                    source=ErrorSource.SUPABASE_RAG,
                    message=f"Limite de {self._max_calls} chamadas RAG atingido",
                    details=f"Query ignorada: {query}"
                )
                return f"""
⚠️ LIMITE DE BUSCAS ATINGIDO

Você já fez {self._max_calls} buscas no RAG. Para otimizar o tempo:
- Use as informações já obtidas
- Foque na elaboração da resposta
"""
            
            # Validar contexto da query
            is_contextual, score = validate_query_context(query)
            if not is_contextual:
                tool_ctx = get_tool_context()
                sugestao = tool_ctx.get("query_sugerida_rag", query)
                
                flags.add_warning(
                    source=ErrorSource.SUPABASE_RAG,
                    message=f"Query não contextualizada (score: {score:.2f})",
                    details=f"Query: {query}"
                )
                
                # Ainda executa, mas avisa
                warning = get_context_warning(query, sugestao)
            else:
                warning = ""
            
            # Verificar se houve erro na inicialização
            if self._initialization_error:
                flags.add_error(
                    source=ErrorSource.SUPABASE_RAG,
                    message=f"Ferramenta RAG não inicializada: {self._initialization_error}",
                    severity=ErrorSeverity.ERROR,
                    details=self._initialization_error
                )
                return warning + get_fallback_response("Supabase RAG", query, self._initialization_error)
            
            # Tentar executar a ferramenta
            try:
                result = self._inner_tool._run(query=query, **kwargs)
                
                # Verificar se o resultado indica sucesso
                if "DOCUMENTOS ENCONTRADOS" in result or "RESULTADO" in result:
                    flags.used_rag_sources = True
                
                # Capturar resultados brutos para observabilidade
                if hasattr(self._inner_tool, '_last_results') and self._inner_tool._last_results:
                    global _RAG_RESULTS_STORE
                    _RAG_RESULTS_STORE.append({
                        "query": getattr(self._inner_tool, '_last_query', query),
                        "results": self._inner_tool._last_results
                    })
                
                return warning + result if warning else result
                
            except Exception as e:
                error_msg = str(e)
                error_details = traceback.format_exc()
                
                flags.add_error(
                    source=ErrorSource.SUPABASE_RAG,
                    message=f"Erro ao executar busca RAG: {error_msg}",
                    severity=ErrorSeverity.ERROR,
                    details=error_details
                )
                
                return warning + get_fallback_response("Supabase RAG", query, error_msg)


    class ContextAwareWebSearchTool(BaseTool):
        """
        Wrapper resiliente e contextualizado para WebSearchTool.
        
        Valida se as queries estão relacionadas ao contexto do texto de apoio
        e captura erros para permitir que o fluxo continue.
        """
        
        name: str = "Web Search Tool"
        description: str = """
        Ferramenta de busca web para conteúdo jurídico atual.
        
        Use para buscar:
        - Notícias recentes sobre temas jurídicos
        - Decisões judiciais atuais
        - Casos reais para contextualização
        
        IMPORTANTE: Suas queries DEVEM estar relacionadas ao texto de apoio!
        Se a ferramenta falhar ou a query não estiver contextualizada, 
        você receberá instruções alternativas.
        """
        args_schema: Type[BaseModel] = ResilientToolInput
        
        _inner_tool: Optional[Any] = PrivateAttr(default=None)
        _initialization_error: Optional[str] = PrivateAttr(default=None)
        _call_count: int = PrivateAttr(default=0)
        _max_calls: int = PrivateAttr(default=3)  # Limite de chamadas
        
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._inner_tool = None
            self._initialization_error = None
            self._call_count = 0
            self._max_calls = kwargs.get('max_calls', 3)
            self._try_initialize()
        
        def _try_initialize(self):
            """Tenta inicializar a ferramenta interna."""
            try:
                from .web_search_tool import WebSearchTool
                self._inner_tool = WebSearchTool()
                
            except ImportError as e:
                self._initialization_error = f"Import error: {str(e)}"
            except Exception as e:
                self._initialization_error = f"Erro de inicialização: {str(e)}"
        
        def _run(self, query: str = "", **kwargs) -> str:
            """Executa a busca com validação de contexto e tratamento de erros."""
            context = FlowExecutionContext.get_instance()
            flags = context.get_flags()
            
            # Extrair query de kwargs se necessário
            if not query and kwargs:
                query = kwargs.get('query', '') or kwargs.get('q', '')
            
            if not query:
                return "Por favor, forneça uma consulta de busca."
            
            # Verificar limite de chamadas
            self._call_count += 1
            if self._call_count > self._max_calls:
                flags.add_warning(
                    source=ErrorSource.WEB_SEARCH,
                    message=f"Limite de {self._max_calls} chamadas Web atingido",
                    details=f"Query ignorada: {query}"
                )
                return f"""
⚠️ LIMITE DE BUSCAS ATINGIDO

Você já fez {self._max_calls} buscas na Web. Para otimizar o tempo:
- Use as informações já obtidas
- Foque na elaboração da resposta
"""
            
            # Validar contexto da query
            is_contextual, score = validate_query_context(query)
            if not is_contextual:
                tool_ctx = get_tool_context()
                sugestao = tool_ctx.get("query_sugerida_web", query)
                
                flags.add_warning(
                    source=ErrorSource.WEB_SEARCH,
                    message=f"Query não contextualizada (score: {score:.2f})",
                    details=f"Query: {query}"
                )
                
                warning = get_context_warning(query, sugestao)
            else:
                warning = ""
            
            # Verificar se houve erro na inicialização
            if self._initialization_error:
                flags.add_error(
                    source=ErrorSource.WEB_SEARCH,
                    message=f"Ferramenta WebSearch não inicializada: {self._initialization_error}",
                    severity=ErrorSeverity.WARNING,
                    details=self._initialization_error
                )
                return warning + get_fallback_response("Web Search", query, self._initialization_error)
            
            # Tentar executar a ferramenta
            try:
                result = self._inner_tool._run(query=query, **kwargs)
                
                # Verificar se o resultado indica sucesso (não é simulado)
                if "RESULTADO" in result and "simulado" not in result.lower():
                    flags.used_web_sources = True
                
                return warning + result if warning else result
                
            except Exception as e:
                error_msg = str(e)
                error_details = traceback.format_exc()
                
                flags.add_error(
                    source=ErrorSource.WEB_SEARCH,
                    message=f"Erro ao executar busca web: {error_msg}",
                    severity=ErrorSeverity.WARNING,
                    details=error_details
                )
                
                return warning + get_fallback_response("Web Search", query, error_msg)


    # Manter aliases para retrocompatibilidade
    ResilientSupabaseVectorTool = ContextAwareSupabaseVectorTool
    ResilientWebSearchTool = ContextAwareWebSearchTool


def create_resilient_tools(max_rag_calls: int = 3, max_web_calls: int = 3) -> list:
    """
    Cria e retorna lista de ferramentas contextualizadas e resilientes.
    
    Args:
        max_rag_calls: Limite máximo de chamadas RAG
        max_web_calls: Limite máximo de chamadas Web
    
    Returns:
        Lista de ferramentas com tratamento de erro e validação de contexto
    """
    if not CREWAI_AVAILABLE:
        return []
    
    tools = []
    
    # Tentar criar ferramenta RAG contextualizada
    try:
        rag_tool = ContextAwareSupabaseVectorTool(max_calls=max_rag_calls)
        tools.append(rag_tool)
    except Exception as e:
        print(f"Aviso: Não foi possível criar ContextAwareSupabaseVectorTool: {e}")
    
    # Tentar criar ferramenta WebSearch contextualizada
    try:
        web_tool = ContextAwareWebSearchTool(max_calls=max_web_calls)
        tools.append(web_tool)
    except Exception as e:
        print(f"Aviso: Não foi possível criar ContextAwareWebSearchTool: {e}")
    
    return tools
