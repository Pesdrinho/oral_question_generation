"""
Ferramentas modulares para o sistema de geração de questões jurídicas.

Este módulo centraliza todas as ferramentas customizadas,
com tratamento robusto de dependências opcionais.

IMPORTANTE: Para uso em produção, prefira as ferramentas RESILIENTES
que capturam erros e permitem que o fluxo continue.
"""

# Importações com tratamento de erro para máxima compatibilidade
try:
    from .web_search_tool import WebSearchTool

    WEB_SEARCH_AVAILABLE = True
except ImportError as e:
    print(f"WebSearchTool não disponível: {e}")
    WebSearchTool = None
    WEB_SEARCH_AVAILABLE = False

try:
    from .qdrant_vector_tool import QdrantVectorTool

    QDRANT_AVAILABLE = True
except ImportError as e:
    print(f"QdrantVectorTool não disponível: {e}")
    QdrantVectorTool = None
    QDRANT_AVAILABLE = False

try:
    from .supabase_vector_tool import SupabaseVectorTool

    SUPABASE_AVAILABLE = True
except ImportError as e:
    print(f"SupabaseVectorTool não disponível: {e}")
    SupabaseVectorTool = None
    SUPABASE_AVAILABLE = False

try:
    from .custom_tool import CustomTool

    CUSTOM_TOOL_AVAILABLE = True
except ImportError as e:
    print(f"CustomTool não disponível: {e}")
    CustomTool = None
    CUSTOM_TOOL_AVAILABLE = False

# Ferramentas resilientes e contextualizadas (recomendadas para produção)
try:
    from .resilient_tools import (
        # Classes de ferramentas contextualizadas
        ContextAwareSupabaseVectorTool,
        ContextAwareWebSearchTool,
        # Aliases para retrocompatibilidade
        ResilientSupabaseVectorTool,
        ResilientWebSearchTool,
        clear_rag_results,
        clear_tool_context,
        clear_web_results,
        # Factory function
        create_resilient_tools,
        # Funções de captura RAG/Web para observabilidade
        get_rag_results,
        get_tool_context,
        get_web_results,
        # Funções de gerenciamento de contexto
        set_tool_context,
    )

    RESILIENT_TOOLS_AVAILABLE = True
except ImportError as e:
    print(f"Resilient tools não disponíveis: {e}")
    ContextAwareSupabaseVectorTool = None
    ContextAwareWebSearchTool = None
    ResilientSupabaseVectorTool = None
    ResilientWebSearchTool = None
    create_resilient_tools = None
    set_tool_context = None
    get_tool_context = None
    clear_tool_context = None
    get_rag_results = None
    clear_rag_results = None
    get_web_results = None
    clear_web_results = None
    RESILIENT_TOOLS_AVAILABLE = False

# Exportar apenas ferramentas disponíveis
__all__ = []

if WEB_SEARCH_AVAILABLE:
    __all__.append("WebSearchTool")

if QDRANT_AVAILABLE:
    __all__.append("QdrantVectorTool")

if SUPABASE_AVAILABLE:
    __all__.append("SupabaseVectorTool")

if CUSTOM_TOOL_AVAILABLE:
    __all__.append("CustomTool")

if RESILIENT_TOOLS_AVAILABLE:
    __all__.extend(
        [
            "ContextAwareSupabaseVectorTool",
            "ContextAwareWebSearchTool",
            "ResilientSupabaseVectorTool",
            "ResilientWebSearchTool",
            "create_resilient_tools",
            "set_tool_context",
            "get_tool_context",
            "clear_tool_context",
            "get_rag_results",
            "clear_rag_results",
            "get_web_results",
            "clear_web_results",
        ]
    )

# Status das ferramentas
TOOLS_STATUS = {
    "WebSearchTool": WEB_SEARCH_AVAILABLE,
    "QdrantVectorTool": QDRANT_AVAILABLE,
    "SupabaseVectorTool": SUPABASE_AVAILABLE,
    "CustomTool": CUSTOM_TOOL_AVAILABLE,
    "ResilientTools": RESILIENT_TOOLS_AVAILABLE,
}


def get_available_tools():
    """
    Retorna lista de ferramentas disponíveis (não resilientes).

    Returns:
        Lista de classes de ferramentas disponíveis
    """
    available = []

    if WebSearchTool:
        available.append(WebSearchTool)
    if QdrantVectorTool:
        available.append(QdrantVectorTool)
    if SupabaseVectorTool:
        available.append(SupabaseVectorTool)
    if CustomTool:
        available.append(CustomTool)

    return available


def get_resilient_tools(max_rag_calls: int = 3, max_web_calls: int = 3):
    """
    Retorna lista de ferramentas resilientes e contextualizadas para uso em produção.

    As ferramentas resilientes:
    - Capturam erros e permitem que o fluxo continue
    - Validam se as queries estão contextualizadas
    - Registram problemas nas flags de execução
    - Limitam número de chamadas para otimização

    Args:
        max_rag_calls: Limite máximo de chamadas RAG
        max_web_calls: Limite máximo de chamadas Web

    Returns:
        Lista de instâncias de ferramentas resilientes
    """
    if create_resilient_tools:
        return create_resilient_tools(max_rag_calls=max_rag_calls, max_web_calls=max_web_calls)
    return []


def get_tools_status():
    """
    Retorna status de disponibilidade das ferramentas.

    Returns:
        Dicionário com status de cada ferramenta
    """
    return TOOLS_STATUS.copy()


def print_tools_status():
    """Imprime status de disponibilidade das ferramentas."""
    print("\nSTATUS DAS FERRAMENTAS:")
    for tool, available in TOOLS_STATUS.items():
        status = "Disponível" if available else "Não disponível"
        print(f"  {tool}: {status}")
    print(f"\nTotal disponível: {sum(TOOLS_STATUS.values())}/{len(TOOLS_STATUS)}")
