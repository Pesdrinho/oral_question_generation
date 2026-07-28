"""
Base comum dos repositórios.

O cliente do Supabase é síncrono. Os métodos públicos são `async` porque quem
os consome (flow e API) é async, e envolver a chamada bloqueante num executor
evita travar o event loop — que é o problema que a API tem hoje ao empurrar
trabalho síncrono para um ThreadPoolExecutor por fora.
"""

from __future__ import annotations

import asyncio
import os
from functools import partial
from typing import Any, TypeVar

T = TypeVar("T")


class RepositoryError(RuntimeError):
    """Falha de persistência, com a operação que a originou."""

    def __init__(self, operacao: str, detalhe: str) -> None:
        self.operacao = operacao
        self.detalhe = detalhe
        super().__init__(f"falha em {operacao}: {detalhe}")


class SupabaseRepository:
    """Acesso ao Supabase com o cliente criado sob demanda."""

    def __init__(self, client: Any | None = None) -> None:
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = self._criar_client()
        return self._client

    @staticmethod
    def _criar_client() -> Any:
        try:
            from supabase import create_client
        except ImportError as e:  # pragma: no cover - dependência declarada
            raise RepositoryError("import", "biblioteca supabase não instalada") from e

        url = os.getenv("SUPABASE_URL")
        key = os.getenv("SUPABASE_SERVICE_KEY")
        if not url or not key:
            raise RepositoryError(
                "configuração", "SUPABASE_URL e SUPABASE_SERVICE_KEY são obrigatórias"
            )
        return create_client(url, key)

    async def _executar(self, operacao: str, fn, *args, **kwargs):
        """Roda a chamada bloqueante do Supabase fora do event loop."""
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(None, partial(fn, *args, **kwargs))
        except RepositoryError:
            raise
        except Exception as e:
            raise RepositoryError(operacao, str(e)) from e

    def _upsert(self, tabela: str, linhas: list[dict], on_conflict: str | None = None):
        """Upsert síncrono; use sempre através de `_executar`."""
        if not linhas:
            return []
        query = self.client.table(tabela)
        if on_conflict:
            return query.upsert(linhas, on_conflict=on_conflict).execute().data
        return query.upsert(linhas).execute().data
