"""
Cache de Resultados de Busca.

Este módulo implementa um cache LRU para resultados de busca,
evitando chamadas repetidas às ferramentas e otimizando o tempo de execução.
"""

import hashlib
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class CacheEntry:
    """Entrada do cache com metadados."""
    result: str
    timestamp: float = field(default_factory=time.time)
    hits: int = 0
    
    def is_expired(self, ttl_seconds: int = 3600) -> bool:
        """Verifica se a entrada expirou."""
        return (time.time() - self.timestamp) > ttl_seconds


class SearchCache:
    """
    Cache LRU para resultados de busca.
    
    Implementa um cache com:
    - Limite máximo de entradas (LRU eviction)
    - TTL (time-to-live) para expiração
    - Estatísticas de uso
    """
    
    # Singleton instance
    _instance: Optional['SearchCache'] = None
    
    def __init__(
        self,
        max_entries: int = 100,
        ttl_seconds: int = 3600  # 1 hora
    ):
        self._cache: OrderedDict[str, CacheEntry] = OrderedDict()
        self._max_entries = max_entries
        self._ttl_seconds = ttl_seconds
        
        # Estatísticas
        self._hits = 0
        self._misses = 0
    
    @classmethod
    def get_instance(cls) -> 'SearchCache':
        """Retorna instância singleton do cache."""
        if cls._instance is None:
            cls._instance = SearchCache()
        return cls._instance
    
    @classmethod
    def reset(cls):
        """Reseta o cache (útil para testes)."""
        cls._instance = None
    
    def _generate_key(self, query: str, tool_name: str = "") -> str:
        """
        Gera chave única para a entrada do cache.
        
        Usa hash MD5 para normalizar queries semelhantes.
        """
        # Normalizar query
        normalized = query.lower().strip()
        # Incluir nome da ferramenta para evitar colisões
        key_str = f"{tool_name}:{normalized}"
        return hashlib.md5(key_str.encode()).hexdigest()
    
    def get(self, query: str, tool_name: str = "") -> str | None:
        """
        Busca resultado no cache.
        
        Returns:
            Resultado cacheado ou None se não encontrado/expirado
        """
        key = self._generate_key(query, tool_name)
        
        if key in self._cache:
            entry = self._cache[key]
            
            # Verificar expiração
            if entry.is_expired(self._ttl_seconds):
                del self._cache[key]
                self._misses += 1
                return None
            
            # Atualizar estatísticas e mover para o final (LRU)
            entry.hits += 1
            self._hits += 1
            self._cache.move_to_end(key)
            
            return entry.result
        
        self._misses += 1
        return None
    
    def set(self, query: str, result: str, tool_name: str = ""):
        """
        Armazena resultado no cache.
        """
        key = self._generate_key(query, tool_name)
        
        # Se cache cheio, remover entrada mais antiga
        if len(self._cache) >= self._max_entries:
            self._cache.popitem(last=False)
        
        self._cache[key] = CacheEntry(result=result)
    
    def get_or_search(
        self,
        query: str,
        search_fn: Callable[[str], str],
        tool_name: str = ""
    ) -> str:
        """
        Busca no cache ou executa busca se não encontrado.
        
        Args:
            query: Query de busca
            search_fn: Função que executa a busca real
            tool_name: Nome da ferramenta (para namespace)
            
        Returns:
            Resultado da busca (do cache ou nova)
        """
        # Tentar cache primeiro
        cached = self.get(query, tool_name)
        if cached is not None:
            return cached
        
        # Executar busca real
        result = search_fn(query)
        
        # Armazenar no cache
        self.set(query, result, tool_name)
        
        return result
    
    def clear(self):
        """Limpa todo o cache."""
        self._cache.clear()
        self._hits = 0
        self._misses = 0
    
    def get_stats(self) -> dict:
        """Retorna estatísticas do cache."""
        total = self._hits + self._misses
        hit_rate = (self._hits / total * 100) if total > 0 else 0
        
        return {
            "entries": len(self._cache),
            "max_entries": self._max_entries,
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": f"{hit_rate:.1f}%",
            "ttl_seconds": self._ttl_seconds
        }
    
    def cleanup_expired(self):
        """Remove entradas expiradas do cache."""
        expired_keys = [
            key for key, entry in self._cache.items()
            if entry.is_expired(self._ttl_seconds)
        ]
        for key in expired_keys:
            del self._cache[key]


# Instância global para uso rápido
_global_cache = SearchCache.get_instance()


def cached_search(
    query: str,
    search_fn: Callable[[str], str],
    tool_name: str = ""
) -> str:
    """
    Função helper para busca com cache.
    
    Uso:
        result = cached_search(
            "intervenção federal",
            lambda q: rag_tool.search(q),
            tool_name="supabase_rag"
        )
    """
    return _global_cache.get_or_search(query, search_fn, tool_name)


def get_cache_stats() -> dict:
    """Retorna estatísticas do cache global."""
    return _global_cache.get_stats()


def clear_cache():
    """Limpa o cache global."""
    _global_cache.clear()


