"""
Ferramenta de busca vetorial com Qdrant para documentos jurídicos.

Permite busca semântica em bases de conhecimento jurídico,
incluindo legislação, jurisprudência e doutrina indexada.
"""

import os
import json
from typing import Dict, List, Optional, Any, Union
from pydantic import BaseModel, Field

try:
    from crewai.tools import BaseTool
    CREWAI_AVAILABLE = True
except ImportError:
    CREWAI_AVAILABLE = False

try:
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue
    from qdrant_client.http.exceptions import UnexpectedResponse
    QDRANT_AVAILABLE = True
except ImportError:
    QDRANT_AVAILABLE = False

class VectorSearchResult(BaseModel):
    """Modelo para resultado de busca vetorial."""
    document_id: str = Field(description="ID único do documento")
    title: str = Field(description="Título do documento")
    content: str = Field(description="Conteúdo relevante do documento")
    source: str = Field(description="Fonte do documento")
    document_type: str = Field(description="Tipo do documento (lei, jurisprudência, doutrina)")
    similarity_score: float = Field(description="Score de similaridade")
    metadata: Dict[str, Any] = Field(description="Metadados adicionais", default_factory=dict)

if CREWAI_AVAILABLE:
    class QdrantVectorTool(BaseTool):
        """
        Ferramenta de busca vetorial para documentos jurídicos usando Qdrant.
        
        Permite busca semântica em bases de conhecimento jurídico previamente
        indexadas, fornecendo resultados baseados em similaridade semântica.
        """
        
        name: str = "Qdrant Vector Search Tool"
        description: str = """
        Ferramenta de busca vetorial semântica em documentos jurídicos.
        Utilize para encontrar:
        - Documentos similares semanticamente ao tema consultado
        - Precedentes jurisprudenciais relacionados
        - Legislação correlata
        - Doutrina especializada sobre o tema
        
        Formato da consulta: Descreva o conceito ou situação jurídica
        Exemplo: "responsabilidade civil por danos morais em relações de consumo"
        """
        
        def __init__(self,
                     qdrant_url: Optional[str] = None,
                     qdrant_api_key: Optional[str] = None,
                     collection_name: str = "juridical_documents",
                     embedding_model: str = "text-embedding-small",
                     max_results: int = 10,
                     min_similarity: float = 0.7):
            """
            Inicializa a ferramenta de busca vetorial.
            
            Args:
                qdrant_url: URL do servidor Qdrant
                qdrant_api_key: Chave de API do Qdrant
                collection_name: Nome da coleção no Qdrant
                embedding_model: Modelo para gerar embeddings
                max_results: Número máximo de resultados
                min_similarity: Similaridade mínima para incluir resultado
            """
            super().__init__()
            
            if not QDRANT_AVAILABLE:
                raise ImportError(
                    "Qdrant client não está instalado. "
                    "Execute: pip install qdrant-client"
                )
            
            self.qdrant_url = qdrant_url or os.getenv("QDRANT_URL", "http://localhost:6333")
            self.qdrant_api_key = qdrant_api_key or os.getenv("QDRANT_API_KEY")
            self.collection_name = collection_name
            self.embedding_model = embedding_model
            self.max_results = max_results
            self.min_similarity = min_similarity
            
            # Inicializar cliente Qdrant
            try:
                self.client = QdrantClient(
                    url=self.qdrant_url,
                    api_key=self.qdrant_api_key
                )
                self._verify_connection()
            except Exception as e:
                raise ConnectionError(f"Erro ao conectar com Qdrant: {str(e)}")
            
            # Inicializar modelo de embeddings
            self.embedding_function = self._init_embedding_model()
        
        def _verify_connection(self):
            """Verifica se a conexão com Qdrant está funcionando."""
            try:
                collections = self.client.get_collections()
                
                # Verificar se a coleção existe
                collection_exists = any(
                    col.name == self.collection_name 
                    for col in collections.collections
                )
                
                if not collection_exists:
                    # Criar coleção se não existir
                    self._create_collection()
                    
            except Exception as e:
                raise ConnectionError(f"Erro ao verificar conexão com Qdrant: {str(e)}")
        
        def _create_collection(self):
            """Cria a coleção no Qdrant se não existir."""
            try:
                self.client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(
                        size=1536,  # Tamanho do vetor para text-embedding-small
                        distance=Distance.COSINE
                    )
                )
            except Exception as e:
                raise RuntimeError(f"Erro ao criar coleção: {str(e)}")
        
        def _init_embedding_model(self):
            """Inicializa o modelo de embeddings."""
            try:
                from sentence_transformers import SentenceTransformer
                model = SentenceTransformer(self.embedding_model)
                return model
            except ImportError:
                raise ImportError(
                    "sentence-transformers não está instalado. "
                    "Execute: pip install sentence-transformers"
                )
            except Exception as e:
                raise RuntimeError(f"Erro ao carregar modelo de embeddings: {str(e)}")
        
        def _run(self, query: str = None, **kwargs) -> str:
            """
            Executa busca vetorial.
            
            Args:
                query: Consulta em linguagem natural
                **kwargs: Argumentos adicionais (para compatibilidade)
                
            Returns:
                Resultados formatados da busca vetorial
            """
            # Tratamento robusto do input
            if not query:
                # Tentar extrair query de kwargs se não foi fornecida diretamente
                if 'query' in kwargs:
                    query = kwargs['query']
                elif len(kwargs) == 1:
                    # Se há apenas um argumento, assumir que é a query
                    query = list(kwargs.values())[0]
                else:
                    return "Erro: Query de busca não fornecida ou inválida."
            
            # Validar e limpar a query
            if not isinstance(query, str):
                # Se a query não é string, tentar convertê-la
                if hasattr(query, 'get') and 'description' in query:
                    # Se é um dict com description, usar essa
                    query = str(query.get('description', ''))
                else:
                    query = str(query)
            
            # Verificar se a query não está vazia após limpeza
            query = query.strip()
            if not query:
                return "Erro: Query de busca vazia após processamento."
                
            try:
                # Gerar embedding da query
                query_vector = self._generate_embedding(query)
                
                # Executar busca vetorial
                search_results = self._search_vectors(query_vector, query)
                
                # Processar resultados
                processed_results = self._process_search_results(search_results)
                
                # Filtrar por similaridade mínima
                filtered_results = [
                    result for result in processed_results 
                    if result.similarity_score >= self.min_similarity
                ]
                
                # Formatar para retorno
                return self._format_results(filtered_results, query)
                
            except Exception as e:
                return f"Erro na busca vetorial: {str(e)}"
        
        def _generate_embedding(self, text: str) -> List[float]:
            """
            Gera embedding para o texto.
            
            Args:
                text: Texto para gerar embedding
                
            Returns:
                Vetor de embedding
            """
            try:
                embedding = self.embedding_function.encode(text)
                return embedding.tolist()
            except Exception as e:
                raise RuntimeError(f"Erro ao gerar embedding: {str(e)}")
        
        def _search_vectors(self, query_vector: List[float], original_query: str) -> List[Any]:
            """
            Executa busca vetorial no Qdrant.
            
            Args:
                query_vector: Vetor de busca
                original_query: Query original para contexto
                
            Returns:
                Resultados da busca vetorial
            """
            try:
                # Busca básica por similaridade
                search_result = self.client.search(
                    collection_name=self.collection_name,
                    query_vector=query_vector,
                    limit=self.max_results,
                    with_payload=True,
                    with_vectors=False
                )
                
                return search_result
                
            except Exception as e:
                raise RuntimeError(f"Erro na busca vetorial: {str(e)}")
        
        def _process_search_results(self, search_results: List[Any]) -> List[VectorSearchResult]:
            """
            Processa resultados da busca vetorial.
            
            Args:
                search_results: Resultados brutos do Qdrant
                
            Returns:
                Lista de resultados processados
            """
            processed = []
            
            for result in search_results:
                try:
                    payload = result.payload or {}
                    
                    vector_result = VectorSearchResult(
                        document_id=str(result.id),
                        title=payload.get("title", "Documento sem título"),
                        content=payload.get("content", ""),
                        source=payload.get("source", "Fonte não identificada"),
                        document_type=payload.get("document_type", "documento"),
                        similarity_score=result.score,
                        metadata=payload.get("metadata", {})
                    )
                    
                    processed.append(vector_result)
                    
                except Exception as e:
                    # Ignorar resultados problemáticos
                    continue
            
            return processed
        
        def _format_results(self, results: List[VectorSearchResult], query: str) -> str:
            """
            Formata resultados para retorno.
            
            Args:
                results: Lista de resultados processados
                query: Query original
                
            Returns:
                Resultados formatados
            """
            if not results:
                return f"Nenhum documento similar encontrado para: '{query}'"
            
            formatted = f"=== BUSCA VETORIAL: '{query}' ===\n\n"
            
            for i, result in enumerate(results, 1):
                formatted += f"{i}. **{result.title}**\n"
                formatted += f"   Tipo: {result.document_type.title()}\n"
                formatted += f"   Fonte: {result.source}\n"
                formatted += f"   Similaridade: {result.similarity_score:.3f}\n"
                
                # Mostrar trecho relevante do conteúdo
                content_preview = result.content[:300] + "..." if len(result.content) > 300 else result.content
                formatted += f"   Conteúdo: {content_preview}\n"
                
                # Metadados importantes
                if result.metadata:
                    important_metadata = {k: v for k, v in result.metadata.items() 
                                        if k in ["ano", "tribunal", "numero", "relator"]}
                    if important_metadata:
                        formatted += f"   Metadados: {important_metadata}\n"
                
                formatted += "\n"
            
            formatted += f"--- {len(results)} documentos similares encontrados ---"
            
            return formatted
        
        def add_document(self, 
                        document_id: str,
                        title: str,
                        content: str,
                        source: str,
                        document_type: str,
                        metadata: Dict[str, Any] = None) -> bool:
            """
            Adiciona um documento à base vetorial.
            
            Args:
                document_id: ID único do documento
                title: Título do documento
                content: Conteúdo completo
                source: Fonte do documento
                document_type: Tipo (lei, jurisprudencia, doutrina)
                metadata: Metadados adicionais
                
            Returns:
                True se adicionado com sucesso
            """
            try:
                # Gerar embedding do conteúdo
                content_vector = self._generate_embedding(f"{title} {content}")
                
                # Preparar payload
                payload = {
                    "title": title,
                    "content": content,
                    "source": source,
                    "document_type": document_type,
                    "metadata": metadata or {}
                }
                
                # Adicionar ao Qdrant
                self.client.upsert(
                    collection_name=self.collection_name,
                    points=[
                        PointStruct(
                            id=document_id,
                            vector=content_vector,
                            payload=payload
                        )
                    ]
                )
                
                return True
                
            except Exception as e:
                print(f"Erro ao adicionar documento: {str(e)}")
                return False
        
        def get_collection_info(self) -> Dict[str, Any]:
            """
            Retorna informações sobre a coleção.
            
            Returns:
                Informações da coleção
            """
            try:
                info = self.client.get_collection(self.collection_name)
                return {
                    "name": info.config.name,
                    "vectors_count": info.vectors_count,
                    "indexed_vectors_count": info.indexed_vectors_count,
                    "points_count": info.points_count,
                    "status": info.status
                }
            except Exception as e:
                return {"error": str(e)}

else:
    # Classe dummy se CrewAI não estiver disponível
    class QdrantVectorTool:
        def __init__(self, *args, **kwargs):
            raise ImportError("CrewAI não está disponível. Instale com: pip install crewai") 