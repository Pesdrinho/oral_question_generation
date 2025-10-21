"""
Ferramentas modulares para o sistema de geração de questões jurídicas.

Este módulo centraliza todas as ferramentas customizadas,
com tratamento robusto de dependências opcionais.
"""

# Importações com tratamento de erro para máxima compatibilidade
try:
    from tools.web_search_tool import WebSearchTool
    WEB_SEARCH_AVAILABLE = True
except ImportError as e:
    print(f"⚠️ WebSearchTool não disponível: {e}")
    WebSearchTool = None
    WEB_SEARCH_AVAILABLE = False

try:
    from tools.qdrant_vector_tool import QdrantVectorTool
    QDRANT_AVAILABLE = True
except ImportError as e:
    print(f"⚠️ QdrantVectorTool não disponível: {e}")
    QdrantVectorTool = None
    QDRANT_AVAILABLE = False

try:
    from tools.custom_tool import CustomTool
    CUSTOM_TOOL_AVAILABLE = True
except ImportError as e:
    print(f"⚠️ CustomTool não disponível: {e}")
    CustomTool = None
    CUSTOM_TOOL_AVAILABLE = False

# Exportar apenas ferramentas disponíveis
__all__ = []

if WEB_SEARCH_AVAILABLE:
    __all__.append("WebSearchTool")
    
if QDRANT_AVAILABLE:
    __all__.append("QdrantVectorTool")
    
if CUSTOM_TOOL_AVAILABLE:
    __all__.append("CustomTool")

# Status das ferramentas
TOOLS_STATUS = {
    "WebSearchTool": WEB_SEARCH_AVAILABLE,
    "QdrantVectorTool": QDRANT_AVAILABLE,
    "CustomTool": CUSTOM_TOOL_AVAILABLE
}

def get_available_tools():
    """
    Retorna lista de ferramentas disponíveis.
    
    Returns:
        Lista de classes de ferramentas disponíveis
    """
    available = []
    
    if WebSearchTool:
        available.append(WebSearchTool)
    if QdrantVectorTool:
        available.append(QdrantVectorTool)
    if CustomTool:
        available.append(CustomTool)
    
    return available

def get_tools_status():
    """
    Retorna status de disponibilidade das ferramentas.
    
    Returns:
        Dicionário com status de cada ferramenta
    """
    return TOOLS_STATUS.copy()

def print_tools_status():
    """Imprime status de disponibilidade das ferramentas."""
    print("\n📋 STATUS DAS FERRAMENTAS:")
    for tool, available in TOOLS_STATUS.items():
        status = "✅ Disponível" if available else "❌ Não disponível"
        print(f"  {tool}: {status}")
    print(f"\n📊 Total disponível: {sum(TOOLS_STATUS.values())}/{len(TOOLS_STATUS)}")
