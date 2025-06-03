"""
Ferramenta de busca web para pesquisa de informações jurídicas.

Integra com APIs de busca para fornecer informações atualizadas
sobre legislação, jurisprudência e doutrina jurídica.
"""

import os
import json
from typing import Dict, List, Optional, Any, Type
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
    """Input para a ferramenta de busca web."""
    query: str = Field(description="Consulta de busca jurídica")
    
    @classmethod
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
    
    @classmethod 
    def validate_input(cls, v):
        """Validação customizada que aceita diferentes formatos."""
        if isinstance(v, str):
            return cls(query=v)
        elif isinstance(v, dict):
            if 'query' in v:
                return cls(query=str(v['query']))
            elif 'description' in v:
                return cls(query=str(v['description']))
            else:
                # Usar primeiro valor string encontrado
                for value in v.values():
                    if isinstance(value, str) and value.strip():
                        return cls(query=value.strip())
                raise ValueError(f"Não foi possível extrair query do dict: {v}")
        else:
            # Tentar converter para string
            return cls(query=str(v))
    
    class Config:
        # Permitir campos extras para compatibilidade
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
        
        def _run(self, query: str = None, **kwargs) -> str:
            """
            Executa a busca web.
            
            Args:
                query: Consulta de busca
                **kwargs: Argumentos adicionais (para compatibilidade)
                
            Returns:
                Resultados formatados da busca
            """
            # Tratamento robusto do input - múltiplos formatos possíveis
            search_query = None
            
            # 1. Verificar se query foi fornecida diretamente
            if query and isinstance(query, str) and query.strip():
                search_query = query.strip()
            
            # 2. Se não, tentar extrair de kwargs
            if not search_query:
                if 'query' in kwargs:
                    potential_query = kwargs['query']
                    if isinstance(potential_query, str):
                        search_query = potential_query.strip()
                    elif isinstance(potential_query, dict):
                        # Se query é um dict, tentar extrair description
                        search_query = potential_query.get('description', '').strip()
                        if not search_query:
                            search_query = str(potential_query).strip()
                
                # 3. Verificar outros campos comuns
                elif 'description' in kwargs:
                    search_query = str(kwargs['description']).strip()
                
                # 4. Se há apenas um argumento e é string, usar como query
                elif len(kwargs) == 1:
                    single_value = list(kwargs.values())[0]
                    if isinstance(single_value, str):
                        search_query = single_value.strip()
                    elif isinstance(single_value, dict) and 'description' in single_value:
                        search_query = str(single_value['description']).strip()
                    else:
                        search_query = str(single_value).strip()
            
            # 5. Fallback: tentar converter qualquer input para string
            if not search_query and kwargs:
                # Juntar todos os valores string dos kwargs
                string_values = []
                for key, value in kwargs.items():
                    if isinstance(value, str) and value.strip():
                        string_values.append(value.strip())
                    elif isinstance(value, dict) and 'description' in value:
                        desc = str(value['description']).strip()
                        if desc:
                            string_values.append(desc)
                
                if string_values:
                    search_query = ' '.join(string_values)
            
            # Validação final
            if not search_query:
                error_details = f"Dados recebidos: query='{query}', kwargs={kwargs}"
                return f"Erro: Não foi possível extrair uma consulta de busca válida.\n{error_details}\n\nFormato esperado: query como string ou dict com campo 'description'."
            
            # Limpar e validar a query final
            search_query = search_query.strip()
            if len(search_query) < 3:
                return f"Erro: Consulta muito curta: '{search_query}'. Mínimo 3 caracteres."
            
            # Configurações básicas
            api_key = os.getenv("SERPER_API_KEY")
            
            if not api_key:
                return f"""Busca web não disponível - API key não configurada. 

Para usar esta ferramenta:
1. Configure SERPER_API_KEY no arquivo .env
2. Obtenha uma chave em: https://serper.dev

Simulando resultado para: '{search_query}'
=== RESULTADO SIMULADO ===

**Pesquisa:** {search_query}

**Fonte:** Simulação (API não configurada)
**Resultado:** Informações jurídicas relacionadas ao tema pesquisado seriam exibidas aqui.

Para obter resultados reais, configure a API key do Serper.
"""
            
            try:
                # Executar busca real
                results = self._search_with_serper(search_query, api_key)
                return self._format_results(results, search_query)
                
            except Exception as e:
                return f"Erro na busca web: {str(e)}\n\nSimulando resultado para: {search_query}"
        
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