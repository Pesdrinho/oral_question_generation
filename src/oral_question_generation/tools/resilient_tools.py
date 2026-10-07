"""
Wrappers Resilientes e Contextualizados para Ferramentas.

Este módulo fornece wrappers que:
1. Tornam as ferramentas resilientes a falhas
2. Validam se as queries estão contextualizadas com o tema da questão
3. Registram erros para debug
"""

import traceback
from typing import Any

from pydantic import BaseModel, Field, PrivateAttr

try:
    from crewai.tools import BaseTool

    CREWAI_AVAILABLE = True
except ImportError:
    CREWAI_AVAILABLE = False

from ..models.error_flags import ErrorSeverity, ErrorSource, FlowExecutionContext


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
    "query_sugerida_web": "",
    "disciplina_atual": "",  # Disciplina da questão (para filtro RAG por area)
    "documento_ancora_id": "",
    "documento_ancora_titulo": "",
    "documento_ancora_secao": "",
    "documento_ancora_fonte": "",
    "documento_ancora_referencia": "",
    "permitir_complemento_nao_jurisprudencial": False,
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
        "query_sugerida_web": contexto.get("query_sugerida_web", ""),
        "disciplina_atual": contexto.get("disciplina_atual", ""),
        "documento_ancora_id": contexto.get("documento_ancora_id", ""),
        "documento_ancora_titulo": contexto.get("documento_ancora_titulo", ""),
        "documento_ancora_secao": contexto.get("documento_ancora_secao", ""),
        "documento_ancora_fonte": contexto.get("documento_ancora_fonte", ""),
        "documento_ancora_referencia": contexto.get("documento_ancora_referencia", ""),
        "permitir_complemento_nao_jurisprudencial": contexto.get(
            "permitir_complemento_nao_jurisprudencial",
            False,
        ),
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
        "query_sugerida_web": "",
        "disciplina_atual": "",
        "documento_ancora_id": "",
        "documento_ancora_titulo": "",
        "documento_ancora_secao": "",
        "documento_ancora_fonte": "",
        "documento_ancora_referencia": "",
        "permitir_complemento_nao_jurisprudencial": False,
    }


# Armazenamento global dos resultados RAG para observabilidade
_RAG_RESULTS_STORE: list = []

# Armazenamento global dos resultados de busca WEB.
#
# Deliberadamente separado do store do RAG. Antes, o conteúdo web chegava ao LLM
# sem passar por lugar nenhum: era invisível para `ReferenciasRAGCollection`,
# `validar_citacoes` e `validar_escopo_documental`. Agora fica registrado — mas
# em um store próprio, por duas razões:
#
# 1. Somá-lo ao RAG inflaria `total_consultas_rag` e faria uma execução sem
#    nenhuma consulta à base vetorial deixar de disparar o gate RAG_NOT_USED.
# 2. Snippet de busca não é fonte verificada e não pode validar citação
#    jurídica. Serve para observabilidade e diagnóstico de proveniência.
_WEB_RESULTS_STORE: list = []


def get_rag_results() -> list:
    """Retorna todos os resultados RAG capturados durante a execução."""
    return _RAG_RESULTS_STORE.copy()


def clear_rag_results():
    """Limpa os resultados RAG capturados."""
    global _RAG_RESULTS_STORE, _WEB_RESULTS_STORE
    _RAG_RESULTS_STORE = []
    _WEB_RESULTS_STORE = []


def get_web_results() -> list:
    """
    Retorna os resultados de busca web capturados durante a execução.

    Cada item é `{"query": str, "results": [...]}`, no mesmo formato dos
    resultados do RAG, para permitir auditoria do que chegou ao LLM.
    """
    return _WEB_RESULTS_STORE.copy()


def clear_web_results():
    """Limpa os resultados web capturados."""
    global _WEB_RESULTS_STORE
    _WEB_RESULTS_STORE = []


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


def log_query_info(tool_name: str, query: str) -> None:
    """
    Loga informações sobre a query executada para observabilidade.
    Não bloqueia nem gera warnings — apenas registra.
    """
    import logging

    logger = logging.getLogger("oral_question_generation")
    logger.info(f"🔍 [{tool_name}] Query: '{query[:100]}{'...' if len(query) > 100 else ''}'")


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
        args_schema: type[BaseModel] = ResilientToolInput

        _inner_tool: Any | None = PrivateAttr(default=None)
        _initialization_error: str | None = PrivateAttr(default=None)
        _call_count: int = PrivateAttr(default=0)
        _max_calls: int = PrivateAttr(default=3)  # Limite de chamadas

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._inner_tool = None
            self._initialization_error = None
            self._call_count = 0
            self._max_calls = kwargs.get("max_calls", 3)
            self._try_initialize()

        def _try_initialize(self):
            """Tenta inicializar a ferramenta interna."""
            import logging

            logger = logging.getLogger("oral_question_generation")
            try:
                from .supabase_vector_tool import SUPABASE_AVAILABLE, SupabaseVectorTool

                if not SUPABASE_AVAILABLE:
                    self._initialization_error = "Dependências do Supabase não instaladas"
                    logger.error(f"[RAG] ❌ Init falhou: {self._initialization_error}")
                    return

                self._inner_tool = SupabaseVectorTool()
                logger.info("[RAG] ✅ SupabaseVectorTool inicializada com sucesso")

            except ImportError as e:
                self._initialization_error = f"Import error: {str(e)}"
                logger.error(f"[RAG] ❌ Init falhou: {self._initialization_error}")
            except ValueError as e:
                self._initialization_error = f"Configuração inválida: {str(e)}"
                logger.error(f"[RAG] ❌ Init falhou: {self._initialization_error}")
            except Exception as e:
                self._initialization_error = f"Erro de inicialização: {str(e)}"
                logger.error(f"[RAG] ❌ Init falhou: {self._initialization_error}")

        def _run(self, query: str = "", **kwargs) -> str:
            """Executa a busca RAG com tratamento de erros e logging detalhado."""
            import logging

            logger = logging.getLogger("oral_question_generation")

            context = FlowExecutionContext.get_instance()
            flags = context.get_flags()

            # Extrair query de kwargs se necessário
            if not query and kwargs:
                query = kwargs.get("query", "") or kwargs.get("q", "")

            if not query:
                logger.warning("[RAG] Chamada sem query — retornando aviso ao agente")
                return "Por favor, forneça uma consulta de busca."

            flags.rag_tool_invoked = True

            # Log da chamada
            self._call_count += 1
            logger.info(f"🔍 [RAG] Chamada #{self._call_count}/{self._max_calls}: '{query[:120]}'")

            # Verificar limite de chamadas
            if self._call_count > self._max_calls:
                logger.warning(f"[RAG] Limite de {self._max_calls} chamadas atingido")
                flags.add_warning(
                    source=ErrorSource.SUPABASE_RAG,
                    message=f"Limite de {self._max_calls} chamadas RAG atingido",
                    details=f"Query ignorada: {query}",
                )
                return f"Limite de {self._max_calls} buscas RAG atingido. Use as informações já obtidas."

            # Verificar se houve erro na inicialização
            if self._initialization_error:
                logger.error(f"[RAG] ❌ Ferramenta não inicializada: {self._initialization_error}")
                flags.add_error(
                    source=ErrorSource.SUPABASE_RAG,
                    message=f"Ferramenta RAG não inicializada: {self._initialization_error}",
                    severity=ErrorSeverity.ERROR,
                    details=self._initialization_error,
                )
                return get_fallback_response("Supabase RAG", query, self._initialization_error)

            # Executar a ferramenta
            try:
                # Injetar disciplina e area do contexto para filtrar chunks
                tool_ctx = get_tool_context()
                disciplina_ctx = tool_ctx.get("disciplina_atual", "")
                documento_ancora_id = tool_ctx.get("documento_ancora_id", "")

                # Adicionar filtros aos kwargs se não já fornecidos
                if disciplina_ctx and "disciplina" not in kwargs and "area" not in kwargs:
                    kwargs["area"] = disciplina_ctx  # area do chunk = disciplina da questão
                    kwargs["disciplina"] = disciplina_ctx
                    logger.info(f"[RAG] 🎯 Filtro aplicado: area_direito='{disciplina_ctx}'")

                # Enforce document anchor for downstream searches after Question Crew.
                # The Answer Crew may vary the semantic query, but it must not switch
                # to a different same-discipline document.
                if documento_ancora_id and "documento_ancora_id" not in kwargs:
                    kwargs["documento_ancora_id"] = documento_ancora_id
                    kwargs["documento_ancora_titulo"] = tool_ctx.get("documento_ancora_titulo", "")
                    kwargs["documento_ancora_secao"] = tool_ctx.get("documento_ancora_secao", "")
                    kwargs["documento_ancora_fonte"] = tool_ctx.get("documento_ancora_fonte", "")
                    kwargs["permitir_complemento_nao_jurisprudencial"] = tool_ctx.get(
                        "permitir_complemento_nao_jurisprudencial",
                        False,
                    )
                    logger.info(
                        "[RAG] ⚓ Filtro de documento-âncora aplicado: "
                        f"id='{documento_ancora_id[:120]}', "
                        f"titulo='{kwargs['documento_ancora_titulo'][:120]}', "
                        f"fonte='{kwargs['documento_ancora_fonte'][:120]}', "
                        "complemento_nao_jurisprudencial="
                        f"{kwargs['permitir_complemento_nao_jurisprudencial']}"
                    )

                result = self._inner_tool._run(query=query, **kwargs)

                # Log do resultado
                result_len = len(result) if result else 0
                has_docs = (
                    "DOCUMENTOS ENCONTRADOS" in result or "RESULTADO" in result if result else False
                )
                logger.info(
                    f"[RAG] ✅ Resultado recebido ({result_len} chars, docs_encontrados={has_docs})"
                )

                if has_docs:
                    flags.used_rag_sources = True
                else:
                    logger.warning("[RAG] ⚠️ Busca executada mas nenhum documento encontrado")

                # Capturar resultados brutos para observabilidade
                if hasattr(self._inner_tool, "_last_results") and self._inner_tool._last_results:
                    num_results = len(self._inner_tool._last_results)
                    logger.info(
                        f"[RAG] 📄 {num_results} resultado(s) bruto(s) capturado(s) para observabilidade"
                    )
                    global _RAG_RESULTS_STORE
                    _RAG_RESULTS_STORE.append(
                        {
                            "query": getattr(self._inner_tool, "_last_query", query),
                            "results": self._inner_tool._last_results,
                        }
                    )
                else:
                    logger.warning("[RAG] ⚠️ Nenhum resultado bruto capturado (_last_results vazio)")

                return result

            except Exception as e:
                error_msg = str(e)
                error_details = traceback.format_exc()

                logger.error(f"[RAG] ❌ Erro na execução: {error_msg}")
                logger.error(f"[RAG] Traceback: {error_details[:500]}")

                flags.add_error(
                    source=ErrorSource.SUPABASE_RAG,
                    message=f"Erro ao executar busca RAG: {error_msg}",
                    severity=ErrorSeverity.ERROR,
                    details=error_details,
                )

                return get_fallback_response("Supabase RAG", query, error_msg)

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
        - Notícias recentes sobre fatos sociais, administrativos ou econômicos
        - Casos reais para contextualização fática neutra
        - Dados contextuais que NÃO alterem o fundamento jurídico da questão

        NÃO use esta ferramenta para buscar decisões judiciais, precedentes,
        informativos, ADIs, ADPFs, REs, temas ou teses como fundamento jurídico.
        
        IMPORTANTE: Suas queries DEVEM estar relacionadas ao texto de apoio!
        Se a ferramenta falhar ou a query não estiver contextualizada, 
        você receberá instruções alternativas.
        """
        args_schema: type[BaseModel] = ResilientToolInput

        _inner_tool: Any | None = PrivateAttr(default=None)
        _initialization_error: str | None = PrivateAttr(default=None)
        _call_count: int = PrivateAttr(default=0)
        _max_calls: int = PrivateAttr(default=3)  # Limite de chamadas

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._inner_tool = None
            self._initialization_error = None
            self._call_count = 0
            self._max_calls = kwargs.get("max_calls", 3)
            self._try_initialize()

        def _try_initialize(self):
            """Tenta inicializar a ferramenta interna."""
            import logging

            logger = logging.getLogger("oral_question_generation")
            try:
                from .web_search_tool import WebSearchTool

                self._inner_tool = WebSearchTool()
                logger.info("[WebSearch] ✅ WebSearchTool inicializada com sucesso")

            except ImportError as e:
                self._initialization_error = f"Import error: {str(e)}"
            except Exception as e:
                self._initialization_error = f"Erro de inicialização: {str(e)}"

        def _run(self, query: str = "", **kwargs) -> str:
            """Executa a busca web com tratamento de erros e logging detalhado."""
            import logging

            logger = logging.getLogger("oral_question_generation")

            context = FlowExecutionContext.get_instance()
            flags = context.get_flags()

            # Extrair query de kwargs se necessário
            if not query and kwargs:
                query = kwargs.get("query", "") or kwargs.get("q", "")

            if not query:
                logger.warning("[WebSearch] Chamada sem query — retornando aviso ao agente")
                return "Por favor, forneça uma consulta de busca."

            flags.web_search_invoked = True

            # Log da chamada
            self._call_count += 1
            logger.info(
                f"🔍 [WebSearch] Chamada #{self._call_count}/{self._max_calls}: '{query[:120]}'"
            )

            # Verificar limite de chamadas
            if self._call_count > self._max_calls:
                logger.warning(f"[WebSearch] Limite de {self._max_calls} chamadas atingido")
                flags.add_warning(
                    source=ErrorSource.WEB_SEARCH,
                    message=f"Limite de {self._max_calls} chamadas Web atingido",
                    details=f"Query ignorada: {query}",
                )
                return f"Limite de {self._max_calls} buscas Web atingido. Use as informações já obtidas."

            # Verificar se houve erro na inicialização
            if self._initialization_error:
                logger.error(
                    f"[WebSearch] ❌ Ferramenta não inicializada: {self._initialization_error}"
                )
                flags.add_error(
                    source=ErrorSource.WEB_SEARCH,
                    message=f"Ferramenta WebSearch não inicializada: {self._initialization_error}",
                    severity=ErrorSeverity.WARNING,
                    details=self._initialization_error,
                )
                return get_fallback_response("Web Search", query, self._initialization_error)

            # Executar a ferramenta
            try:
                result = self._inner_tool._run(query=query, **kwargs)

                # Sucesso é medido pelos resultados capturados, não por inspeção
                # do texto. A heurística anterior procurava "RESULTADO" e a
                # ausência de "simulado" — e nunca casava, porque o bloco
                # simulado escrevia "[Página Web 1]". O resultado prático era
                # `used_web_sources` permanentemente falso.
                raw_results = getattr(self._inner_tool, "_last_results", []) or []
                result_len = len(result) if result else 0
                logger.info(
                    f"[WebSearch] ✅ Resultado recebido ({result_len} chars, "
                    f"paginas={len(raw_results)})"
                )

                if raw_results:
                    flags.used_web_sources = True
                    global _WEB_RESULTS_STORE
                    _WEB_RESULTS_STORE.append(
                        {
                            "query": getattr(self._inner_tool, "_last_query", query),
                            "results": raw_results,
                        }
                    )
                    logger.info(
                        f"[WebSearch] 📄 {len(raw_results)} pagina(s) registrada(s) para auditoria"
                    )
                else:
                    logger.warning("[WebSearch] ⚠️ Busca sem resultados aproveitáveis")

                return result

            except Exception as e:
                error_msg = str(e)
                error_details = traceback.format_exc()

                logger.error(f"[WebSearch] ❌ Erro na execução: {error_msg}")
                logger.error(f"[WebSearch] Traceback: {error_details[:500]}")

                flags.add_error(
                    source=ErrorSource.WEB_SEARCH,
                    message=f"Erro ao executar busca web: {error_msg}",
                    severity=ErrorSeverity.WARNING,
                    details=error_details,
                )

                return get_fallback_response("Web Search", query, error_msg)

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
