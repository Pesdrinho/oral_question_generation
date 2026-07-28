# Imports padrão
import json
import logging
import os
from datetime import datetime

from .exceptions import SourceEmptyError, SourceTimeoutError, SourceUnavailableError

# Configurar logger específico para websearch
websearch_logger = logging.getLogger("websearch_tool")
websearch_logger.setLevel(logging.INFO)

# Handler para arquivo de log
log_dir = os.path.join(os.path.dirname(__file__), "..", "..", "..", "logs")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "websearch_tool.log")

file_handler = logging.FileHandler(log_file, encoding="utf-8")
file_handler.setLevel(logging.INFO)

# Handler para console
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)

# Formato do log
formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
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
        args_schema: type[BaseModel] = WebSearchInput

        # Captura do último resultado, no mesmo contrato do SupabaseVectorTool.
        # É o que permite ao wrapper resiliente saber se houve resultado real,
        # sem inspecionar o texto devolvido ao agente.
        _last_results: list[dict] = []
        _last_query: str = ""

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
                        for key in ["query", "q", "search", "text", "description", "input"]:
                            if (
                                key in arg
                                and isinstance(arg[key], str)
                                and len(arg[key].strip()) > 2
                            ):
                                search_query = arg[key].strip()
                                extraction_method = f"positional_dict_arg_{i}_{key}"
                                break
                        if search_query:
                            break

            # ESTRATÉGIA 2: Verificar kwargs se não encontrou em args
            if not search_query and kwargs:
                # Primeiro tentar chaves diretas comuns
                for key in ["query", "q", "search", "text", "description", "input", "question"]:
                    if key in kwargs:
                        value = kwargs[key]
                        if isinstance(value, str) and len(value.strip()) > 2:
                            search_query = value.strip()
                            extraction_method = f"kwargs_direct_{key}"
                            break
                        elif isinstance(value, dict) and "query" in value:
                            query_val = value["query"]
                            if isinstance(query_val, str) and len(query_val.strip()) > 2:
                                search_query = query_val.strip()
                                extraction_method = f"kwargs_nested_{key}_query"
                                break

                # Se ainda não encontrou, varrer todos os valores string
                if not search_query:
                    for key, value in kwargs.items():
                        # Filtrar valores que claramente não são queries
                        if (
                            isinstance(value, str)
                            and len(value.strip()) > 2
                            and key.lower()
                            not in ["name", "description", "tool_name", "class", "type"]
                        ):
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
                string_values = [
                    v for v in kwargs.values() if isinstance(v, str) and len(v.strip()) > 2
                ]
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
                websearch_logger.info(
                    f"[{execution_id}] === WEBSEARCH TOOL FINALIZADA COM ERRO ==="
                )
                return error_msg

            if len(search_query) < 3:
                error_msg = f"ERRO: Consulta muito curta: '{search_query}'. Forneça pelo menos 3 caracteres."
                websearch_logger.warning(f"[{execution_id}] ERRO: Query muito curta")
                websearch_logger.info(
                    f"[{execution_id}] === WEBSEARCH TOOL FINALIZADA COM ERRO ==="
                )
                return error_msg

            # Cada execução começa sem resultado: nunca reaproveitar o anterior.
            self._last_query = search_query
            self._last_results = []

            api_key = os.getenv("SERPER_API_KEY")

            websearch_logger.info(f"[{execution_id}] API KEY DISPONÍVEL: {bool(api_key)}")
            websearch_logger.info(f"[{execution_id}] QUERY FINAL PROCESSADA: '{search_query}'")

            try:
                if not api_key:
                    raise SourceUnavailableError(
                        "Serper", search_query, "SERPER_API_KEY não configurada"
                    )

                websearch_logger.info(f"[{execution_id}] EXECUTANDO BUSCA REAL")
                results = self._search_with_serper(search_query, api_key)
                websearch_logger.info(f"[{execution_id}] RESULTADOS OBTIDOS: {len(results)} itens")

                self._last_results = self._normalizar_resultados(results, search_query)
                result = self._format_simple_results(results, search_query)

                websearch_logger.info(
                    f"[{execution_id}] === WEBSEARCH TOOL FINALIZADA COM SUCESSO "
                    f"({len(result)} chars) ==="
                )
                return result

            except SourceEmptyError as e:
                websearch_logger.info(f"[{execution_id}] SEM RESULTADOS: {e}")
                websearch_logger.info(
                    f"[{execution_id}] === WEBSEARCH TOOL FINALIZADA SEM DADOS ==="
                )
                return self._bloco_sem_resultados(search_query)

            except SourceUnavailableError as e:
                websearch_logger.warning(f"[{execution_id}] FONTE INDISPONÍVEL: {e}")
                websearch_logger.info(
                    f"[{execution_id}] === WEBSEARCH TOOL FINALIZADA INDISPONÍVEL ==="
                )
                return self._bloco_indisponivel(search_query, e.detail or str(e))

            except Exception as e:
                websearch_logger.error(f"[{execution_id}] ERRO INESPERADO: {e}")
                websearch_logger.info(
                    f"[{execution_id}] === WEBSEARCH TOOL FINALIZADA COM ERRO ==="
                )
                return self._bloco_indisponivel(search_query, str(e))

        def _search_with_serper(self, query: str, api_key: str) -> list[dict]:
            """
            Consulta a API Serper.

            Distingue indisponibilidade de resultado vazio, em vez de devolver
            lista vazia para os dois casos.

            Raises:
                SourceTimeoutError: a API não respondeu no prazo.
                SourceUnavailableError: erro de rede ou resposta HTTP de erro.
                SourceEmptyError: a API respondeu sem resultados orgânicos.
            """
            import requests

            url = "https://google.serper.dev/search"

            # Query otimizada para conteúdo jurídico
            enhanced_query = (
                f"{query} site:stf.jus.br OR site:stj.jus.br "
                "OR site:planalto.gov.br OR site:tst.jus.br"
            )

            websearch_logger.info(f"QUERY ENVIADA PARA API: {enhanced_query}")

            payload = {"q": enhanced_query, "num": 2, "hl": "pt-br", "gl": "br"}
            headers = {"X-API-KEY": api_key, "Content-Type": "application/json"}

            try:
                response = requests.post(url, headers=headers, data=json.dumps(payload), timeout=10)
                response.raise_for_status()
                data = response.json()
            except requests.Timeout as e:
                websearch_logger.error(f"TIMEOUT NA API SERPER: {e}")
                raise SourceTimeoutError("Serper", query, "tempo limite de 10s excedido") from e
            except requests.RequestException as e:
                websearch_logger.error(f"ERRO NA API SERPER: {e}")
                raise SourceUnavailableError("Serper", query, str(e)) from e
            except ValueError as e:  # JSON inválido
                websearch_logger.error(f"RESPOSTA NÃO-JSON DA API SERPER: {e}")
                raise SourceUnavailableError("Serper", query, f"resposta ilegível: {e}") from e

            organic_results = data.get("organic", [])
            websearch_logger.info(f"API RESPONDEU COM {len(organic_results)} resultados")

            if not organic_results:
                raise SourceEmptyError("Serper", query)

            return organic_results

        def _normalizar_resultados(self, results: list[dict], query: str) -> list[dict]:
            """
            Converte resultados da Serper no mesmo formato dos resultados do RAG.

            Permite que o conteúdo web seja registrado na trilha de auditoria.
            O `similarity` é 0.0 de propósito: busca web não produz score
            semântico, e forjar um faria o resultado parecer comparável a um
            documento recuperado da base vetorial.
            """
            normalizados = []
            for r in results[:2]:
                link = r.get("link", "")
                normalizados.append(
                    {
                        "content": r.get("snippet", ""),
                        "similarity": 0.0,
                        "metadata": {
                            "tipo": "web",
                            "origem": "web_search",
                            "titulo_caso": r.get("title", ""),
                            "source": link,
                            "source_file": link,
                            "link_caso": link,
                            "query": query,
                        },
                    }
                )
            return normalizados

        def _format_simple_results(self, results: list[dict], query: str) -> str:
            """Formata resultados de forma simples - apenas conteúdo e fonte."""
            output = f"BUSCA: {query}\n\n"
            results_processed = 0

            for i, result in enumerate(results[:2], 1):
                try:
                    fonte = result.get("link", "Fonte não disponível")
                    titulo = result.get("title", "Sem título")
                    conteudo = result.get("snippet", "Conteúdo não disponível")

                    output += f"[Página Web {i}]\n"
                    output += f"Site: {fonte}\n"
                    output += f"Artigo: {titulo}\n"
                    output += f"Texto: {conteudo}\n"
                    output += "-" * 50 + "\n"

                    results_processed += 1

                except Exception as e:
                    websearch_logger.warning(f"ERRO AO PROCESSAR PÁGINA {i}: {str(e)}")
                    # Ignorar resultados com erro e continuar
                    continue

            websearch_logger.info(f"RESULTADOS PROCESSADOS COM SUCESSO: {results_processed}")
            return output

        def _bloco_sem_resultados(self, query: str) -> str:
            """
            Informa que a busca ocorreu e nada foi encontrado.

            Ausência de resultado é informação real e deve ser reportada como
            tal — nunca preenchida com conteúdo inventado.
            """
            return f"""BUSCA WEB SEM RESULTADOS

Consulta: "{query}"

A busca foi executada e não retornou nenhuma página.

INSTRUÇÕES:
1. NÃO invente páginas, notícias ou fontes para esta consulta
2. NÃO cite legislação, súmulas ou precedentes com base nesta busca
3. Prossiga apenas com o material já recuperado da base de conhecimento
"""

        def _bloco_indisponivel(self, query: str, motivo: str) -> str:
            """Informa que a fonte não pôde ser consultada, sem afirmar nada sobre o tema."""
            return f"""BUSCA WEB INDISPONÍVEL

Consulta: "{query}"
Motivo: {motivo}

A fonte não pôde ser consultada. Nada se sabe sobre o resultado desta busca.

INSTRUÇÕES:
1. NÃO invente páginas, notícias ou fontes para esta consulta
2. NÃO cite legislação, súmulas ou precedentes com base nesta busca
3. Prossiga apenas com o material já recuperado da base de conhecimento
"""

else:
    # Classe dummy se CrewAI não estiver disponível
    class WebSearchTool:
        """Versão dummy quando CrewAI não está disponível."""

        def __init__(self, *args, **kwargs):
            pass

        def _run(self, **kwargs) -> str:
            return "ERRO: CrewAI não está instalado. Instale com: pip install crewai"
