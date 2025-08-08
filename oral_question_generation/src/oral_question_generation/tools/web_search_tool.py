# Imports padrão
import json
import os
import logging
from datetime import datetime
from typing import Dict, List, Optional, Any, Type

# Configurar logger específico para websearch
websearch_logger = logging.getLogger("websearch_tool")
websearch_logger.setLevel(logging.INFO)

# Handler para arquivo de log
log_dir = os.path.join(os.path.dirname(__file__), "..", "..", "..", "logs")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "websearch_tool.log")

file_handler = logging.FileHandler(log_file, encoding='utf-8')
file_handler.setLevel(logging.INFO)

# Handler para console
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)

# Formato do log
formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
file_handler.setFormatter(formatter)
console_handler.setFormatter(formatter)

# Adicionar handlers se ainda não existirem
if not websearch_logger.handlers:
    websearch_logger.addHandler(file_handler)
    websearch_logger.addHandler(console_handler)

# Importar BaseTool do CrewAI
try:
    from crewai.tools import BaseTool
    from pydantic import BaseModel, Field
    CREWAI_AVAILABLE = True
except ImportError:
    CREWAI_AVAILABLE = False

# Classe de input simples para compatibilidade com CrewAI
if CREWAI_AVAILABLE:
    class WebSearchInput(BaseModel):
        """Input schema simples para websearch tool."""
        query: str = Field(description="Consulta de busca jurídica")
        
        class Config:
            extra = "allow"  # Permitir campos extras

if CREWAI_AVAILABLE:
    class WebSearchTool(BaseTool):
        """
        Ferramenta simplificada para busca web jurídica.
        
        Retorna apenas conteúdo e fonte, sem validações complexas.
        Inclui logging detalhado para monitoramento.
        """
        
        name: str = "Web Search Tool"
        description: str = """
        Ferramenta de busca web simplificada para conteúdo jurídico.
        Retorna apenas o conteúdo encontrado e suas fontes.
        
        Use com qualquer consulta jurídica em texto simples.
        Exemplo: buscar("jurisprudência direito trabalhista")
        """
        args_schema: Type[BaseModel] = WebSearchInput
        
        def _run(self, *args, **kwargs) -> str:
            """
            Executa busca web de forma simplificada e robusta.
            
            Aceita qualquer input e extrai a query de forma flexível.
            Retorna apenas conteúdo e fonte, sem validações.
            """
            execution_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            
            # LOG: Input recebido
            websearch_logger.info(f"[{execution_id}] === WEBSEARCH TOOL INICIADA ===")
            websearch_logger.info(f"[{execution_id}] ARGS RECEBIDOS: {args}")
            websearch_logger.info(f"[{execution_id}] KWARGS RECEBIDOS: {kwargs}")
            
            # Extrair query de forma flexível - múltiplas estratégias
            search_query = ""
            extraction_method = "none"
            
            # ESTRATÉGIA 1: Verificar argumentos posicionais primeiro
            if args:
                for i, arg in enumerate(args):
                    if isinstance(arg, str) and len(arg.strip()) > 2:
                        search_query = arg.strip()
                        extraction_method = f"positional_arg_{i}"
                        break
                    elif isinstance(arg, dict):
                        # Tentar extrair de dicionário em args
                        for key in ['query', 'q', 'search', 'text', 'description', 'input']:
                            if key in arg and isinstance(arg[key], str) and len(arg[key].strip()) > 2:
                                search_query = arg[key].strip()
                                extraction_method = f"positional_dict_arg_{i}_{key}"
                                break
                        if search_query:
                            break
            
            # ESTRATÉGIA 2: Verificar kwargs se não encontrou em args
            if not search_query and kwargs:
                # Primeiro tentar chaves diretas comuns
                for key in ['query', 'q', 'search', 'text', 'description', 'input', 'question']:
                    if key in kwargs:
                        value = kwargs[key]
                        if isinstance(value, str) and len(value.strip()) > 2:
                            search_query = value.strip()
                            extraction_method = f"kwargs_direct_{key}"
                            break
                        elif isinstance(value, dict) and 'query' in value:
                            query_val = value['query']
                            if isinstance(query_val, str) and len(query_val.strip()) > 2:
                                search_query = query_val.strip()
                                extraction_method = f"kwargs_nested_{key}_query"
                                break
                
                # Se ainda não encontrou, varrer todos os valores string
                if not search_query:
                    for key, value in kwargs.items():
                        if isinstance(value, str) and len(value.strip()) > 2:
                            # Filtrar valores que claramente não são queries
                            if key.lower() not in ['name', 'description', 'tool_name', 'class', 'type']:
                                search_query = value.strip()
                                extraction_method = f"kwargs_any_string_{key}"
                                break
            
            # ESTRATÉGIA 3: Tentar interpretar kwargs como string se for o único argumento
            if not search_query and len(kwargs) == 1:
                single_key, single_value = next(iter(kwargs.items()))
                if isinstance(single_value, str) and len(single_value.strip()) > 2:
                    search_query = single_value.strip()
                    extraction_method = f"single_kwargs_{single_key}"
            
            # ESTRATÉGIA 4: Se kwargs tem apenas um valor e é string, usar mesmo que seja chave estranha
            if not search_query and kwargs:
                string_values = [v for v in kwargs.values() if isinstance(v, str) and len(v.strip()) > 2]
                if len(string_values) == 1:
                    search_query = string_values[0].strip()
                    extraction_method = "fallback_single_string"
            
            # LOG: Processamento da query
            websearch_logger.info(f"[{execution_id}] QUERY EXTRAÍDA: '{search_query}'")
            websearch_logger.info(f"[{execution_id}] MÉTODO EXTRAÇÃO: {extraction_method}")
            
            # Validação da query
            if not search_query:
                error_msg = """ERRO: Nenhuma consulta válida encontrada.

Formas de uso aceitas:
- tool.run("sua consulta aqui")
- tool.run(query="sua consulta")
- tool.run({"query": "sua consulta"})

Exemplo: "jurisprudência direito trabalhista" """
                websearch_logger.warning(f"[{execution_id}] ERRO: Query vazia ou não encontrada")
                websearch_logger.info(f"[{execution_id}] === WEBSEARCH TOOL FINALIZADA COM ERRO ===")
                return error_msg
            
            if len(search_query) < 3:
                error_msg = f"ERRO: Consulta muito curta: '{search_query}'. Forneça pelo menos 3 caracteres."
                websearch_logger.warning(f"[{execution_id}] ERRO: Query muito curta")
                websearch_logger.info(f"[{execution_id}] === WEBSEARCH TOOL FINALIZADA COM ERRO ===")
                return error_msg
            
            # Tentar busca real ou simulada
            api_key = os.getenv("SERPER_API_KEY")
            has_api_key = bool(api_key)
            
            websearch_logger.info(f"[{execution_id}] API KEY DISPONÍVEL: {has_api_key}")
            websearch_logger.info(f"[{execution_id}] QUERY FINAL PROCESSADA: '{search_query}'")
            
            try:
                if not api_key:
                    websearch_logger.info(f"[{execution_id}] USANDO RESPOSTA SIMULADA")
                    result = self._generate_simulated_response(search_query)
                else:
                    websearch_logger.info(f"[{execution_id}] EXECUTANDO BUSCA REAL")
                    results = self._search_with_serper(search_query, api_key)
                    websearch_logger.info(f"[{execution_id}] RESULTADOS OBTIDOS: {len(results)} itens")
                    result = self._format_simple_results(results, search_query)
                
                # LOG: Snippet do resultado
                result_snippet = result[:200] + "..." if len(result) > 200 else result
                result_lines = result_snippet.replace('\n', ' | ')
                websearch_logger.info(f"[{execution_id}] RESULTADO (snippet): {result_lines}")
                websearch_logger.info(f"[{execution_id}] TAMANHO TOTAL DO RESULTADO: {len(result)} caracteres")
                websearch_logger.info(f"[{execution_id}] === WEBSEARCH TOOL FINALIZADA COM SUCESSO ===")
                
                return result
                
            except Exception as e:
                error_msg = str(e)
                websearch_logger.error(f"[{execution_id}] ERRO NA EXECUÇÃO: {error_msg}")
                result = self._generate_simulated_response(search_query, error=error_msg)
                
                # LOG: Snippet do resultado de erro
                result_snippet = result[:200] + "..." if len(result) > 200 else result
                result_lines = result_snippet.replace('\n', ' | ')
                websearch_logger.warning(f"[{execution_id}] RESULTADO DE ERRO (snippet): {result_lines}")
                websearch_logger.info(f"[{execution_id}] === WEBSEARCH TOOL FINALIZADA COM ERRO ===")
                
                return result
        
        def _search_with_serper(self, query: str, api_key: str) -> List[Dict]:
            """Busca usando API Serper com tratamento robusto de erros."""
            try:
                import requests
                
                url = "https://google.serper.dev/search"
                
                # Query otimizada para conteúdo jurídico
                enhanced_query = f"{query} site:stf.jus.br OR site:stj.jus.br OR site:planalto.gov.br OR site:tst.jus.br"
                
                websearch_logger.info(f"QUERY ENVIADA PARA API: {enhanced_query}")
                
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
                
                response = requests.post(url, headers=headers, data=json.dumps(payload), timeout=10)
                response.raise_for_status()
                
                data = response.json()
                organic_results = data.get("organic", [])
                
                websearch_logger.info(f"API RESPONDEU COM {len(organic_results)} resultados")
                
                return organic_results
                
            except Exception as e:
                websearch_logger.error(f"ERRO NA API SERPER: {str(e)}")
                # Retornar lista vazia em qualquer erro
                return []
        
        def _format_simple_results(self, results: List[Dict], query: str) -> str:
            """Formata resultados de forma simples - apenas conteúdo e fonte."""
            if not results:
                websearch_logger.warning("NENHUM RESULTADO ENCONTRADO - USANDO SIMULAÇÃO")
                return self._generate_simulated_response(query)
            
            output = f"BUSCA: {query}\n\n"
            results_processed = 0
            
            for i, result in enumerate(results[:3], 1):
                try:
                    fonte = result.get("link", "Fonte não disponível")
                    titulo = result.get("title", "Sem título")
                    conteudo = result.get("snippet", "Conteúdo não disponível")
                    
                    output += f"RESULTADO {i}:\n"
                    output += f"FONTE: {fonte}\n"
                    output += f"TÍTULO: {titulo}\n" 
                    output += f"CONTEÚDO: {conteudo}\n"
                    output += "-" * 50 + "\n"
                    
                    results_processed += 1
                    
                except Exception as e:
                    websearch_logger.warning(f"ERRO AO PROCESSAR RESULTADO {i}: {str(e)}")
                    # Ignorar resultados com erro e continuar
                    continue
            
            websearch_logger.info(f"RESULTADOS PROCESSADOS COM SUCESSO: {results_processed}")
            return output
        
        def _generate_simulated_response(self, query: str, error: str = None) -> str:
            """Gera resposta simulada quando API não está disponível."""
            base_content = f"""BUSCA: {query}

RESULTADO 1:
FONTE: https://www.stf.jus.br/portal/jurisprudencia/
TÍTULO: Jurisprudência STF - {query}
CONTEÚDO: Informações relevantes do Supremo Tribunal Federal sobre {query}. Este é um resultado simulado para demonstração.
--------------------------------------------------

RESULTADO 2:
FONTE: https://www.stj.jus.br/sites/portalp/Inicio
TÍTULO: Superior Tribunal de Justiça - {query}
CONTEÚDO: Decisões e orientações do STJ relacionadas a {query}. Resultado simulado para fins de teste.
--------------------------------------------------

RESULTADO 3:
FONTE: https://www.planalto.gov.br/ccivil_03/leis/
TÍTULO: Legislação - {query}
CONTEÚDO: Legislação brasileira pertinente ao tema {query}. Conteúdo simulado.
--------------------------------------------------

OBSERVAÇÃO: API de busca não configurada ou com erro."""
            
            if error:
                base_content += f"\nERRO TÉCNICO: {error}"
            
            websearch_logger.info("RESPOSTA SIMULADA GERADA")
            return base_content

else:
    # Classe dummy se CrewAI não estiver disponível
    class WebSearchTool:
        """Versão dummy quando CrewAI não está disponível."""
        
        def __init__(self, *args, **kwargs):
            pass
        
        def _run(self, **kwargs) -> str:
            return "ERRO: CrewAI não está instalado. Instale com: pip install crewai" 