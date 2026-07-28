import os
import unicodedata
from typing import Any

# Imports de terceiros
from pydantic import BaseModel, Field

try:
    from crewai.tools import BaseTool

    CREWAI_AVAILABLE = True
except ImportError as e:
    print(f"⚠️ [RAG Tool] Falha ao importar CrewAI: {e}")
    CREWAI_AVAILABLE = False

try:
    from openai import OpenAI
    from supabase import Client, create_client

    SUPABASE_AVAILABLE = True
except ImportError as e:
    print(f"⚠️ [RAG Tool] Falha ao importar Supabase/OpenAI: {e}")
    SUPABASE_AVAILABLE = False

# Import local logger
try:
    from ..log_utils.flow_logger import global_logger

    LOGGER_AVAILABLE = True
except ImportError as e:
    print(f"⚠️ [RAG Tool] Falha ao importar Logger: {e}")
    LOGGER_AVAILABLE = False


class SupabaseSearchInput(BaseModel):
    """Input schema para busca vetorial no Supabase."""

    query: str = Field(description="Consulta de busca jurídica em linguagem natural")
    tipo: str | None = Field(
        default=None, description="Tipo de documento: 'lei', 'jurisprudencia', 'doutrina'"
    )
    area: str | None = Field(
        default=None, description="Área jurídica: 'Direito Civil', 'Direito Penal', etc."
    )
    disciplina: str | None = Field(
        default=None,
        description="Disciplina jurídica para filtrar busca (ex: 'Direito_Constitucional'). Se não fornecido, será obtido do contexto.",
    )
    documento_ancora_id: str | None = Field(
        default=None,
        description="Identificador canônico do documento-âncora que deve restringir a busca.",
    )
    documento_ancora_titulo: str | None = Field(
        default=None, description="Título do documento-âncora que deve restringir a busca."
    )
    documento_ancora_secao: str | None = Field(
        default=None, description="Seção do documento-âncora que deve restringir a busca."
    )
    documento_ancora_fonte: str | None = Field(
        default=None,
        description="Fonte ou arquivo do documento-âncora que deve restringir a busca.",
    )
    permitir_complemento_nao_jurisprudencial: bool = Field(
        default=False,
        description=(
            "Quando há documento-âncora, permite complementos normativos/"
            "doutrinários e bloqueia outras jurisprudências."
        ),
    )


def _normalizar_tipo_documento(tipo: str | None) -> str:
    """Normaliza classificações de documento vindas dos metadados ou heurística."""
    if not tipo:
        return "desconhecido"

    tipo_norm = unicodedata.normalize("NFKD", tipo.lower())
    tipo_norm = "".join(ch for ch in tipo_norm if not unicodedata.combining(ch))
    tipo_norm = tipo_norm.strip()

    if tipo_norm in {"lei", "legislacao", "legislativo", "norma", "normativo"}:
        return "lei"
    if tipo_norm in {"jurisprudencia", "julgado", "decisao", "precedente"}:
        return "jurisprudencia"
    if tipo_norm in {"doutrina", "doutrinario"}:
        return "doutrina"
    return tipo_norm


def _tipo_documento_resultado(metadata: dict[str, Any], content: str = "") -> str:
    """Classifica um resultado RAG como lei, jurisprudência, doutrina ou desconhecido."""
    try:
        from ..utils.document_classifier import detectar_tipo_documento

        tipo_por_identidade = detectar_tipo_documento(
            titulo_caso=(
                metadata.get("titulo_caso")
                or metadata.get("document_name")
                or metadata.get("source_file")
                or metadata.get("source")
            ),
            secao_documento=metadata.get("secao_documento"),
            content=content,
        )
        if tipo_por_identidade == "jurisprudencia":
            return tipo_por_identidade
    except ImportError:
        tipo_por_identidade = "desconhecido"

    tipo_meta = _normalizar_tipo_documento(metadata.get("tipo") or metadata.get("tipo_documento"))
    if tipo_meta != "desconhecido":
        return tipo_meta

    return tipo_por_identidade


def _resultado_compativel_com_ancora(
    metadata: dict[str, Any],
    content: str,
    anchor_target: str | None,
    documento_ancora_titulo: str | None = None,
    documento_ancora_secao: str | None = None,
    documento_ancora_fonte: str | None = None,
    permitir_complemento_nao_jurisprudencial: bool = False,
) -> bool:
    """
    Permite o próprio documento-âncora e, quando habilitado, complementos
    legislativos/doutrinários. Bloqueia jurisprudência complementar.

    O escopo do que conta como "o próprio âncora" é definido por `ANCHOR_SCOPE`:

    - `documento` (default): aceita também os demais chunks do mesmo arquivo de
      origem. É o comportamento histórico. Os arquivos são relatórios de
      extração que reúnem dezenas de julgados, então isto admite precedentes
      sem relação entre si — mas é o que dá volume de lastro suficiente para o
      padrão de resposta.
    - `referencia`: aceita apenas chunks do mesmo julgado ou norma. É a regra
      de fonte única de verdade, e só faz sentido quando o corpus tiver inteiro
      teor. Hoje a mediana é de ~85 palavras por `referencia`, insuficiente
      para fundamentar uma resposta de 600–800 palavras.
    """
    if not anchor_target:
        return True

    try:
        from ..utils.document_classifier import identificador_ancora

        doc_id = identificador_ancora(metadata)
    except ImportError:
        doc_id = ""

    # Identidade estrita: mesmo julgado/norma.
    same_anchor = bool(doc_id) and doc_id != "documento_desconhecido" and doc_id == anchor_target
    same_anchor = same_anchor or (
        documento_ancora_secao and metadata.get("secao_documento") == documento_ancora_secao
    )

    escopo = os.getenv("ANCHOR_SCOPE", "documento").strip().lower()
    if not same_anchor and escopo != "referencia":
        # Escopo de arquivo: irmãos do mesmo documento de origem.
        same_anchor = bool(
            documento_ancora_titulo
            and (
                metadata.get("titulo_caso") == documento_ancora_titulo
                or metadata.get("document_name") == documento_ancora_titulo
            )
        ) or bool(
            documento_ancora_fonte
            and (
                metadata.get("source_file") == documento_ancora_fonte
                or metadata.get("source") == documento_ancora_fonte
                or metadata.get("document_name") == documento_ancora_fonte
            )
        )

    if same_anchor:
        return True

    if not permitir_complemento_nao_jurisprudencial:
        return False

    tipo_doc = _tipo_documento_resultado(metadata, content)
    return tipo_doc in {"lei", "doutrina"}


class VectorSearchResult(BaseModel):
    """Modelo para resultado de busca vetorial."""

    content: str = Field(description="Conteúdo do chunk")
    source: str = Field(description="Fonte do documento")
    document_name: str = Field(description="Nome do documento")
    tipo: str = Field(description="Tipo do documento")
    similarity_score: float = Field(description="Score de similaridade")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Metadados adicionais")
    # Campos do schema legal_documents
    titulo_caso: str | None = Field(default=None, description="Título do caso/documento")
    referencia_caso: str | None = Field(default=None, description="Referência oficial do caso")
    tema: str | None = Field(default=None, description="Tema jurídico principal")
    ano: str | None = Field(default=None, description="Ano do documento/decisão")
    area_direito: str | None = Field(default=None, description="Área do direito")
    secao_documento: str | None = Field(default=None, description="Seção do documento")
    resumo_query: str | None = Field(default=None, description="Resumo da query/ementa")
    link_caso: str | None = Field(default=None, description="Link para o caso/documento original")


if CREWAI_AVAILABLE and SUPABASE_AVAILABLE:

    class SupabaseVectorTool(BaseTool):
        """
        Ferramenta de busca vetorial para documentos jurídicos usando Supabase.

        Conecta à tabela legal_documents e realiza buscas semânticas
        usando embeddings OpenAI (1536 dimensões) via RPC match_legal_documents.

        IMPORTANTE: Esta ferramenta DEVE ser usada antes de citar qualquer
        legislação, jurisprudência ou doutrina no padrão de resposta.
        """

        name: str = "Supabase Legal RAG Tool"
        description: str = """
        Ferramenta de busca vetorial semântica em documentos jurídicos.
        
        USE ESTA FERRAMENTA OBRIGATORIAMENTE para:
        - Buscar legislação (leis, artigos, incisos)
        - Buscar jurisprudência (súmulas, teses, precedentes)
        - Buscar doutrina especializada
        
        REGRA: Você NÃO pode citar dispositivos legais ou precedentes
        judiciais sem antes consultar esta ferramenta.
        
        Formato da consulta: Descreva o conceito ou situação jurídica
        Exemplo: "responsabilidade civil objetiva no CDC"
        
        Filtros opcionais:
        - tipo: 'lei', 'jurisprudencia', 'doutrina'
        - area: 'Direito Civil', 'Direito Penal', 'Direito do Consumidor', etc.
        - disciplina: 'Direito_Constitucional', 'Direito_Civil', etc. (normalmente obtido automaticamente do contexto)
        
        IMPORTANTE: A busca é automaticamente filtrada pela disciplina da questão atual.
        """
        args_schema: type[BaseModel] = SupabaseSearchInput

        supabase_url: str = ""
        supabase_key: str = ""
        openrouter_api_key: str = ""
        table_name: str = "documents"
        # Default 1: estratégia da fonte única (anti-mistura). Override via
        # variável de ambiente RAG_MAX_RESULTS para retomar comportamento legado.
        max_results: int = 1
        min_similarity: float = 0.7

        _client: Any | None = None
        _openai_client: Any | None = None
        _last_results: list[dict[str, Any]] = []
        _last_query: str = ""

        def __init__(
            self,
            supabase_url: str | None = None,
            supabase_key: str | None = None,
            openrouter_api_key: str | None = None,
            table_name: str = "documents",
            max_results: int | None = None,
            min_similarity: float = 0.5,
        ):
            super().__init__()

            self.supabase_url = supabase_url or os.getenv("SUPABASE_URL", "")
            self.supabase_key = supabase_key or os.getenv("SUPABASE_SERVICE_KEY", "")
            self.openrouter_api_key = openrouter_api_key or os.getenv("OPENROUTER_API_KEY", "")
            self.table_name = table_name
            # Resolução de max_results:
            # 1) argumento explícito; 2) env RAG_MAX_RESULTS; 3) default 1 (fonte única)
            if max_results is None:
                env_val = os.getenv("RAG_MAX_RESULTS")
                try:
                    max_results = int(env_val) if env_val else 1
                except ValueError:
                    max_results = 1
            self.max_results = max_results
            self.min_similarity = min_similarity

            self._client = None
            self._openai_client = None
            self._last_results = []
            self._last_query = ""

        def _get_supabase_client(self) -> Client:
            """Inicializa ou retorna cliente Supabase existente."""
            if self._client is None:
                if not self.supabase_url or not self.supabase_key:
                    raise ValueError("SUPABASE_URL e SUPABASE_SERVICE_KEY devem estar configurados")
                self._client = create_client(self.supabase_url, self.supabase_key)
            return self._client

        def _get_openai_client(self) -> OpenAI:
            """Inicializa ou retorna cliente OpenAI via OpenRouter."""
            if self._openai_client is None:
                if not self.openrouter_api_key:
                    raise ValueError("OPENROUTER_API_KEY deve estar configurado")
                self._openai_client = OpenAI(
                    api_key=self.openrouter_api_key, base_url="https://openrouter.ai/api/v1"
                )
            return self._openai_client

        def _generate_embedding(self, text: str) -> list[float]:
            """
            Gera embedding pelo cliente único do sistema (ADR-5).

            Delega a `utils/embeddings` para que a base vetorial, o corpus
            histórico e o comparador vivam no mesmo espaço vetorial — comparar
            vetores de modelos distintos produz similaridade sem significado.
            """
            from ..utils.embeddings import gerar_embedding

            return gerar_embedding(text)

        def _run(
            self,
            query: str = "",
            tipo: str | None = None,
            area: str | None = None,
            disciplina: str | None = None,
            documento_ancora_id: str | None = None,
            documento_ancora_titulo: str | None = None,
            documento_ancora_secao: str | None = None,
            documento_ancora_fonte: str | None = None,
            permitir_complemento_nao_jurisprudencial: bool = False,
            **kwargs,
        ) -> str:
            """
            Executa busca vetorial no Supabase.

            Args:
                query: Consulta em linguagem natural
                tipo: Filtro por tipo de documento
                area: Filtro por área jurídica
                disciplina: Filtro por disciplina (se não fornecido, tenta obter do contexto)

            Returns:
                Resultados formatados da busca vetorial
            """
            # Extrair query de kwargs se necessário
            if not query and kwargs:
                query = kwargs.get("query", "")
                tipo = kwargs.get("tipo", tipo)
                area = kwargs.get("area", area)
                disciplina = kwargs.get("disciplina", disciplina)
                documento_ancora_id = kwargs.get("documento_ancora_id", documento_ancora_id)
                documento_ancora_titulo = kwargs.get(
                    "documento_ancora_titulo", documento_ancora_titulo
                )
                documento_ancora_secao = kwargs.get(
                    "documento_ancora_secao", documento_ancora_secao
                )
                documento_ancora_fonte = kwargs.get(
                    "documento_ancora_fonte", documento_ancora_fonte
                )
                permitir_complemento_nao_jurisprudencial = kwargs.get(
                    "permitir_complemento_nao_jurisprudencial",
                    permitir_complemento_nao_jurisprudencial,
                )

            if not query or len(query.strip()) < 3:
                return "ERRO: Forneça uma consulta válida com pelo menos 3 caracteres."

            # Tentar obter disciplina e documento-âncora do contexto se não fornecidos
            try:
                from .resilient_tools import get_tool_context

                contexto = get_tool_context()
                if not disciplina:
                    disciplina = contexto.get("disciplina_atual")
                documento_ancora_id = documento_ancora_id or contexto.get("documento_ancora_id")
                documento_ancora_titulo = documento_ancora_titulo or contexto.get(
                    "documento_ancora_titulo"
                )
                documento_ancora_secao = documento_ancora_secao or contexto.get(
                    "documento_ancora_secao"
                )
                documento_ancora_fonte = documento_ancora_fonte or contexto.get(
                    "documento_ancora_fonte"
                )
                permitir_complemento_nao_jurisprudencial = bool(
                    permitir_complemento_nao_jurisprudencial
                    or contexto.get("permitir_complemento_nao_jurisprudencial")
                )
            except (ImportError, AttributeError):
                pass

            # Função de normalização robusta
            def normalizar_valor(val: str | None) -> str | None:
                if not val:
                    return None

                # 1. Limpeza básica: remover espaços extras
                val = " ".join(val.strip().split())

                # 2. Tentar encontrar match case-insensitive nas matérias oficiais
                try:
                    from ..config.constants import MATERIAS_OPCOES

                    for opcao in MATERIAS_OPCOES:
                        if val.lower() == opcao.lower():
                            return opcao
                except (ImportError, Exception):
                    pass

                return val

            # Aplicar normalização
            area = normalizar_valor(area)
            disciplina = normalizar_valor(disciplina)

            # Sincronizar area e disciplina se um deles estiver vazio
            if not area and disciplina:
                area = disciplina
            elif not disciplina and area:
                disciplina = area

            try:
                # Gerar embedding da query
                query_embedding = self._generate_embedding(query)

                # Buscar no Supabase usando RPC (função match_legal_documents)
                results = self._search_vectors(
                    query_embedding,
                    tipo,
                    area,
                    disciplina,
                    documento_ancora_id=documento_ancora_id,
                    documento_ancora_titulo=documento_ancora_titulo,
                    documento_ancora_secao=documento_ancora_secao,
                    documento_ancora_fonte=documento_ancora_fonte,
                    permitir_complemento_nao_jurisprudencial=(
                        permitir_complemento_nao_jurisprudencial
                    ),
                )

                # Se nenhum resultado com filtros, apenas logar (NÃO fazer fallback sem filtro de área)
                if not results and (area or disciplina) and LOGGER_AVAILABLE:
                    global_logger.warning(
                        f"⚠️ RAG: Nenhum documento encontrado com filtros (area={area}, disciplina={disciplina}). "
                        f"Não será feito fallback sem filtro de área para evitar contaminação entre matérias."
                    )

                # Armazenar resultados brutos para captura pela camada de observabilidade
                self._last_results = results or []
                self._last_query = query

                # Observabilidade: Logar documentos encontrados
                if LOGGER_AVAILABLE and results:
                    docs_found = []
                    for r in results:
                        meta = r.get("metadata", {})
                        doc_info = f"{meta.get('document_name', 'Desconhecido')}"
                        docs_found.append(doc_info)

                    # Log detalhado para auditoria visível nos logs
                    documentos_str = ", ".join(docs_found[:3])
                    if len(docs_found) > 3:
                        documentos_str += f" e mais {len(docs_found) - 3}"

                    global_logger.info(
                        f"[RAG AUDIT] {len(results)} docs p/ '{query[:50]}...': [{documentos_str}]",
                        extra={"documents_used": docs_found, "query": query},
                    )
                elif LOGGER_AVAILABLE:
                    global_logger.warning(
                        f"🔍 RAG: Nenhum documento encontrado para query: '{query[:50]}...'"
                    )

                # Formatar resultados
                return self._format_results(results, query)

            except ValueError as e:
                return f"ERRO DE CONFIGURAÇÃO: {str(e)}"
            except Exception as e:
                return f"ERRO NA BUSCA: {str(e)}"

        def _search_vectors(
            self,
            query_embedding: list[float],
            tipo: str | None = None,
            area: str | None = None,
            disciplina: str | None = None,
            documento_ancora_id: str | None = None,
            documento_ancora_titulo: str | None = None,
            documento_ancora_secao: str | None = None,
            documento_ancora_fonte: str | None = None,
            permitir_complemento_nao_jurisprudencial: bool = False,
        ) -> list[dict[str, Any]]:
            """
            Executa busca vetorial no Supabase.

            Usa a função RPC match_legal_documents para busca por similaridade.
            """
            client = self._get_supabase_client()

            # Montar filtros de metadata
            # NOTA: O banco real usa metadata.area_direito (não metadata.area).
            # O filtro RPC continua usando "area" para compatibilidade com a função
            # match_legal_documents; a checagem real é feita no pós-filtro abaixo,
            # que considera tanto area quanto area_direito.
            metadata_filter = {}
            if tipo:
                metadata_filter["tipo"] = tipo
            if area:
                metadata_filter["area"] = area
            elif disciplina:
                metadata_filter["area"] = disciplina

            anchor_filter = {}
            if documento_ancora_titulo:
                anchor_filter["titulo_caso"] = documento_ancora_titulo
            elif documento_ancora_secao:
                anchor_filter["secao_documento"] = documento_ancora_secao
            elif documento_ancora_fonte:
                anchor_filter["source_file"] = documento_ancora_fonte

            if permitir_complemento_nao_jurisprudencial:
                metadata_filter_com_ancora = metadata_filter
            else:
                metadata_filter_com_ancora = {**metadata_filter, **anchor_filter}

            # Buscar mais resultados do que o necessário para compensar filtragem pós-busca
            fetch_count = self.max_results * 3 if (area or disciplina) else self.max_results
            if documento_ancora_id or anchor_filter:
                fetch_count = max(fetch_count, 30)

            # Chamar função RPC de matching
            # A função match_legal_documents deve existir no Supabase
            try:
                response = client.rpc(
                    "match_legal_documents",
                    {
                        "query_embedding": query_embedding,
                        "match_count": fetch_count,
                        "filter": metadata_filter_com_ancora if metadata_filter_com_ancora else {},
                    },
                ).execute()

                results = response.data or []

                if not results and anchor_filter and not permitir_complemento_nao_jurisprudencial:
                    # Some RPC deployments only support a small subset of metadata
                    # filters. Retry without the anchor filter, but keep the area
                    # filter and enforce the anchor in the post-filter below.
                    response = client.rpc(
                        "match_legal_documents",
                        {
                            "query_embedding": query_embedding,
                            "match_count": fetch_count,
                            "filter": metadata_filter if metadata_filter else {},
                        },
                    ).execute()
                    results = response.data or []

            except Exception:
                # Fallback: busca direta na tabela (menos eficiente)
                results = self._search_direct(query_embedding, tipo, area, disciplina)

            # Filtro pós-busca por área: garantir que apenas documentos da área correta sejam retornados.
            # Defesa em profundidade: o banco real expõe area_direito (uppercase) e alguns docs antigos
            # podem ter area. Checamos ambos com normalização case-insensitive.
            area_filtro = area or disciplina
            if area_filtro and results:
                filtered = []
                area_filtro_norm = area_filtro.lower().strip()
                for r in results:
                    meta = r.get("metadata", {}) or {}
                    doc_area = (meta.get("area") or meta.get("area_direito") or "").lower().strip()
                    if doc_area and doc_area == area_filtro_norm:
                        filtered.append(r)

                if LOGGER_AVAILABLE:
                    removed = len(results) - len(filtered)
                    if removed > 0:
                        global_logger.info(
                            f"🔒 [RAG] Filtro pós-busca: {removed} documento(s) de outras áreas removido(s). "
                            f"Mantidos: {len(filtered)} documento(s) da área '{area_filtro}'"
                        )

                results = filtered

            # Filtro pós-busca por documento-âncora: defesa final contra troca
            # indevida de fonte. Quando habilitado, permite complemento
            # legislativo/doutrinário, mas bloqueia jurisprudência complementar.
            anchor_target = (
                documento_ancora_id
                or documento_ancora_titulo
                or documento_ancora_secao
                or documento_ancora_fonte
            )
            if anchor_target and results:
                filtered_by_anchor = []
                blocked_by_anchor = []
                for r in results:
                    meta = r.get("metadata", {}) or {}
                    content = r.get("content", "")
                    if _resultado_compativel_com_ancora(
                        metadata=meta,
                        content=content,
                        anchor_target=anchor_target,
                        documento_ancora_titulo=documento_ancora_titulo,
                        documento_ancora_secao=documento_ancora_secao,
                        documento_ancora_fonte=documento_ancora_fonte,
                        permitir_complemento_nao_jurisprudencial=(
                            permitir_complemento_nao_jurisprudencial
                        ),
                    ):
                        filtered_by_anchor.append(r)
                    else:
                        blocked_by_anchor.append(
                            {
                                "document": (
                                    meta.get("titulo_caso")
                                    or meta.get("document_name")
                                    or meta.get("source_file")
                                    or meta.get("source")
                                    or "Documento não identificado"
                                ),
                                "tipo": _tipo_documento_resultado(meta, content),
                            }
                        )

                if LOGGER_AVAILABLE:
                    removed = len(results) - len(filtered_by_anchor)
                    kept_docs = []
                    for r in filtered_by_anchor[:5]:
                        meta = r.get("metadata", {}) or {}
                        kept_docs.append(
                            str(
                                meta.get("titulo_caso")
                                or meta.get("document_name")
                                or meta.get("source_file")
                                or meta.get("source")
                                or "Documento não identificado"
                            )
                        )
                    blocked_docs = [
                        f"{item['document']} ({item['tipo']})" for item in blocked_by_anchor[:5]
                    ]
                    global_logger.info(
                        "⚓ [RAG] Auditoria de âncora: "
                        f"target='{anchor_target[:120]}', "
                        f"complemento_nao_jurisprudencial={permitir_complemento_nao_jurisprudencial}, "
                        f"entrada={len(results)}, mantidos={len(filtered_by_anchor)}, "
                        f"removidos={removed}, mantidos_docs={kept_docs}, "
                        f"removidos_docs={blocked_docs}"
                    )

                results = filtered_by_anchor

            # Limitar ao max_results após filtragem
            return results[: self.max_results]

        def _search_direct(
            self,
            query_embedding: list[float],
            tipo: str | None = None,
            area: str | None = None,
            disciplina: str | None = None,
        ) -> list[dict[str, Any]]:
            """
            Busca direta na tabela (fallback se RPC não existir).

            Nota: Esta busca é menos eficiente que a RPC.
            """
            client = self._get_supabase_client()

            # Buscar todos os documentos e calcular similaridade no cliente
            # Isso é um fallback e não deve ser usado em produção com muitos docs
            query = client.table(self.table_name).select("*")

            # Limitar resultados
            response = query.limit(100).execute()

            if not response.data:
                return []

            # Calcular similaridade (cosine) e ordenar
            results_with_score = []
            for doc in response.data:
                if doc.get("embedding"):
                    score = self._cosine_similarity(query_embedding, doc["embedding"])
                    if score >= self.min_similarity:
                        results_with_score.append({**doc, "similarity": score})

            # Ordenar por similaridade. O limite final é aplicado depois dos
            # filtros de área e documento-âncora.
            results_with_score.sort(key=lambda x: x["similarity"], reverse=True)
            return results_with_score

        def _cosine_similarity(self, vec1: list[float], vec2: list[float]) -> float:
            """Calcula similaridade de cosseno entre dois vetores."""
            import math

            dot_product = sum(a * b for a, b in zip(vec1, vec2, strict=True))
            norm1 = math.sqrt(sum(a * a for a in vec1))
            norm2 = math.sqrt(sum(b * b for b in vec2))

            if norm1 == 0 or norm2 == 0:
                return 0.0

            return dot_product / (norm1 * norm2)

        def _format_results(self, results: list[dict[str, Any]], query: str) -> str:
            """
            Formata resultados para retorno ao agente.

            Inclui fonte obrigatória em cada resultado.
            """
            if not results:
                return f"""
                            === BUSCA RAG: '{query}' ===

                            NENHUM DOCUMENTO ENCONTRADO na base de conhecimento.

                            IMPORTANTE: Como nenhum documento foi encontrado, você NÃO DEVE citar
                            legislação ou jurisprudência específica sobre este tema no padrão de resposta.
                            Limite-se a princípios gerais ou indique que requer pesquisa adicional.
                        """

            formatted = f"=== BUSCA RAG: '{query}' ===\n\n"
            formatted += f"📚 {len(results)} DOCUMENTOS ENCONTRADOS\n\n"

            for i, result in enumerate(results, 1):
                metadata = result.get("metadata", {})

                # Extrair informações (com fallbacks para schema antigo)
                content = result.get("content", "")
                titulo = metadata.get("titulo_caso") or metadata.get("document_name", "Documento")
                referencia = metadata.get("referencia_caso", "")
                tema = metadata.get("tema", "")
                ano = metadata.get("ano", "")
                area = metadata.get("area") or metadata.get("area_direito", "")
                disciplina_doc = metadata.get("disciplina", "")
                secao = metadata.get("secao_documento", "")
                fonte = metadata.get("source_file") or metadata.get(
                    "source", "Fonte não identificada"
                )
                link = metadata.get("link_caso", "")
                resumo = metadata.get("resumo_query", "")
                similarity = result.get("similarity", 0)

                formatted += f"--- RESULTADO {i} ---\n"
                formatted += f"📄 TITULO: {titulo}\n"
                if referencia:
                    formatted += f"📋 REFERENCIA: {referencia}\n"
                if tema:
                    formatted += f"🏷️ TEMA: {tema}\n"
                if ano:
                    formatted += f"📅 ANO: {ano}\n"
                if area:
                    formatted += f"⚖️ ÁREA: {area}\n"
                if disciplina_doc:
                    formatted += f"📚 DISCIPLINA DO DOC: {disciplina_doc}\n"
                if secao:
                    formatted += f"📑 SECAO: {secao}\n"
                formatted += f"🔗 FONTE: {fonte}\n"
                if link:
                    formatted += f"🌐 LINK: {link}\n"
                if resumo:
                    formatted += f"📝 RESUMO: {resumo}\n"
                formatted += f"📊 RELEVÂNCIA: {similarity:.1%}\n"
                formatted += f"\n📝 CONTEÚDO:\n{content}\n\n"

            formatted += """
=== INSTRUÇÕES DE USO (RAG) ===
✅ Você PODE citar os dispositivos e precedentes listados acima
✅ Transcreva literalmente quando necessário
❌ NÃO cite dispositivos que NÃO aparecem nesta busca
❌ REGRA CRÍTICA: Verifique a "ÁREA" ou "DISCIPLINA DO DOC" de cada resultado acima. Se PERTENCER A UMA DISCIPLINA DIFERENTE do seu contexto atual, IGNORE TOTALMENTE o documento. Ele foi retornado por engano no fallback e não deve ser usado.
"""

            return formatted


elif not CREWAI_AVAILABLE:

    class SupabaseVectorTool:
        """Versão dummy quando CrewAI não está disponível."""

        def __init__(self, *args, **kwargs):
            raise ImportError("CrewAI não está instalado. Execute: pip install crewai")

elif not SUPABASE_AVAILABLE:

    class SupabaseVectorTool:
        """Versão dummy quando Supabase não está disponível."""

        def __init__(self, *args, **kwargs):
            raise ImportError(
                "Supabase ou OpenAI não está instalado. Execute: pip install supabase openai"
            )
