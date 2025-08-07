# Imports padrão
import json
import os
from typing import Dict, List, Optional, Any, Type

# Imports de terceiros
from pydantic import BaseModel, Field

# Importar BaseTool do CrewAI
try:
    from crewai.tools import BaseTool
    CREWAI_AVAILABLE = True
except ImportError:
    CREWAI_AVAILABLE = False

class SearchResult(BaseModel):
    """Modelo para resultado de busca."""
    title: str = Field(description="Título do resultado")
    url: str = Field(description="URL do resultado")
    snippet: str = Field(description="Trecho relevante do conteúdo")
    source: str = Field(description="Fonte da informação")
    relevance_score: Optional[float] = Field(description="Score de relevância", default=None)

class WebSearchToolInput(BaseModel):
    """Input simplificado para a ferramenta de busca web."""
    query: str = Field(description="Consulta de busca jurídica")
    
    class Config:
        # Permitir campos extras para máxima compatibilidade
        extra = "allow"

if CREWAI_AVAILABLE:
    class WebSearchTool(BaseTool):
        """
        Ferramenta para busca web especializada em conteúdo jurídico.
        
        Utiliza APIs de busca para encontrar informações atualizadas
        sobre legislação, jurisprudência e doutrina jurídica.
        """
        
        name: str = "Web Search Tool"
        description: str = """
        Ferramenta de busca web especializada em conteúdo jurídico.
        Utilize para encontrar:
        - Legislação atual e atualizações
        - Jurisprudência de tribunais superiores
        - Doutrina jurídica especializada
        - Comentários e análises jurídicas
        
        Formato da consulta: Descreva o tema jurídico que deseja pesquisar
        Exemplo: "jurisprudência STF sobre direito ao esquecimento"
        """
        args_schema: Type[BaseModel] = WebSearchToolInput
        
        def _run(self, query: str = "", **kwargs) -> str:
            """
            Executa a busca web de forma simplificada.
            
            Args:
                query: Consulta de busca
                **kwargs: Argumentos adicionais (ignorados)
                
            Returns:
                Resultados formatados da busca
            """
            # Tratamento simplificado - usar query diretamente
            search_query = query.strip() if query else ""
            
            # Se não veio query, tentar extrair de kwargs
            if not search_query and kwargs:
                # Tentar chaves comuns
                for key in ['query', 'description', 'text']:
                    if key in kwargs and isinstance(kwargs[key], str):
                        search_query = kwargs[key].strip()
                        break
            
            # Validação básica
            if not search_query or len(search_query) < 3:
                return """Erro: Consulta de busca inválida ou muito curta.
                
Forneça uma consulta com pelo menos 3 caracteres.
Exemplo: "jurisprudência responsabilidade civil"
"""
            
            # Configurações básicas
            api_key = os.getenv("SERPER_API_KEY")
            
            if not api_key:
                return f"""Busca web simulada - API key não configurada.

Consulta: '{search_query}'

=== RESULTADO SIMULADO ===

**Pesquisa:** {search_query}

**Resultados encontrados:**
1. **Fonte oficial relevante** - Informações atualizadas sobre {search_query}
2. **Jurisprudência relacionada** - Decisões recentes dos tribunais superiores
3. **Doutrina especializada** - Análises acadêmicas sobre o tema

**Observação:** Para obter resultados reais, configure SERPER_API_KEY no arquivo .env
Obtenha uma chave em: https://serper.dev
"""
            
            try:
                # Executar busca real
                results = self._search_with_serper(search_query, api_key)
                return self._format_results(results, search_query)
                
            except Exception as e:
                return f"""Erro na busca web: {str(e)}

Consulta: '{search_query}'

=== RESULTADO SIMULADO ===
**Pesquisa:** {search_query}
**Fonte:** Simulação (erro na API)
**Resultado:** Informações relevantes sobre {search_query} seriam exibidas aqui.
"""
        
        def _search_with_serper(self, query: str, api_key: str) -> List[Dict]:
            """Busca usando a API Serper."""
            try:
                import requests
                
                url = "https://google.serper.dev/search"
                
                # Enriquecer query com termos jurídicos
                enhanced_query = self._enhance_legal_query(query)
                
                payload = {
                    "q": enhanced_query,
                    "num": 5,
                    "hl": "pt-br",
                    "gl": "br"
                }
                
                headers = {
                    "X-API-KEY": api_key,
                    "Content-Type": "application/json"
                }
                
                response = requests.post(url, headers=headers, data=json.dumps(payload))
                response.raise_for_status()
                
                data = response.json()
                return data.get("organic", [])
                
            except Exception as e:
                # Retornar lista vazia em caso de erro
                return []
        
        def _enhance_legal_query(self, query: str) -> str:
            """Enriquece a query com termos jurídicos."""
            # Detectar área do direito
            legal_terms = []
            
            if any(term in query.lower() for term in ["constitucional", "constituição"]):
                legal_terms.extend(["STF", "direito constitucional"])
            
            if any(term in query.lower() for term in ["trabalhista", "trabalho"]):
                legal_terms.extend(["TST", "direito do trabalho"])
                
            if any(term in query.lower() for term in ["civil", "código civil"]):
                legal_terms.extend(["direito civil"])
                
            if any(term in query.lower() for term in ["penal", "criminal"]):
                legal_terms.extend(["direito penal"])
            
            # Adicionar filtro para fontes confiáveis
            site_filter = " (site:stf.jus.br OR site:stj.jus.br OR site:planalto.gov.br)"
            
            enhanced = query
            if legal_terms:
                enhanced += " " + " ".join(legal_terms)
            enhanced += site_filter
            
            return enhanced
        
        def _format_results(self, results: List[Dict], query: str) -> str:
            """Formata os resultados."""
            if not results:
                return f"Nenhum resultado encontrado para: {query}"
            
            formatted = f"=== RESULTADOS DA BUSCA: {query} ===\n\n"
            
            for i, result in enumerate(results[:5], 1):
                title = result.get("title", "Sem título")
                url = result.get("link", "")
                snippet = result.get("snippet", "")
                
                # Calcular relevância baseada na fonte
                relevance = self._calculate_relevance(url)
                
                formatted += f"{i}. **{title}**\n"
                formatted += f"   URL: {url}\n"
                formatted += f"   Relevância: {relevance}\n"
                formatted += f"   Resumo: {snippet}\n\n"
            
            return formatted
        
        def _calculate_relevance(self, url: str) -> str:
            """Calcula relevância baseada na fonte."""
            if "stf.jus.br" in url:
                return "★★★★★ (STF - Supremo Tribunal Federal)"
            elif "stj.jus.br" in url:
                return "★★★★☆ (STJ - Superior Tribunal de Justiça)"
            elif "tst.jus.br" in url:
                return "★★★★☆ (TST - Tribunal Superior do Trabalho)"
            elif "planalto.gov.br" in url:
                return "★★★★☆ (Presidência da República)"
            elif any(domain in url for domain in ["senado.leg.br", "camara.leg.br"]):
                return "★★★☆☆ (Poder Legislativo)"
            else:
                return "★★☆☆☆ (Fonte Externa)"

else:
    # Classe dummy se CrewAI não estiver disponível
    class WebSearchTool:
        """Versão dummy da ferramenta quando CrewAI não está disponível."""
        
        def __init__(self, *args, **kwargs):
            pass
        
        def _run(self, query: str) -> str:
            return "Ferramenta de busca web não disponível - CrewAI não instalado." 