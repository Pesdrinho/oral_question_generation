"""
Base dos clientes de fontes oficiais.

Três garantias que todo cliente herda:

- **erros tipados**: indisponibilidade, timeout e vazio legítimo são coisas
  diferentes e nunca viram conteúdo inventado (ver `tools/exceptions.py`).
- **circuit breaker**: depois de N falhas seguidas, a fonte é considerada fora
  do ar por um intervalo. Sem isso, uma API instável multiplica o tempo de cada
  geração por timeouts sucessivos.
- **cache em disco**: chaveado pelo sha256 da requisição. Os dumps do STJ são
  arquivos mensais imutáveis — rebaixá-los a cada execução seria desperdício.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from ...tools.exceptions import (
    SourceEmptyError,
    SourceTimeoutError,
    SourceUnavailableError,
)

CACHE_DIR = Path(os.getenv("RESEARCH_CACHE_DIR", ".cache/research"))


@dataclass
class CircuitBreaker:
    """
    Interrompe chamadas a uma fonte que vem falhando.

    `falhas_para_abrir` erros seguidos abrem o circuito por `janela_segundos`.
    Um sucesso zera a contagem.
    """

    falhas_para_abrir: int = 3
    janela_segundos: float = 60.0
    _falhas: int = field(default=0, init=False)
    _aberto_ate: float = field(default=0.0, init=False)

    @property
    def aberto(self) -> bool:
        return time.monotonic() < self._aberto_ate

    @property
    def segundos_restantes(self) -> float:
        return max(0.0, self._aberto_ate - time.monotonic())

    def registrar_sucesso(self) -> None:
        self._falhas = 0
        self._aberto_ate = 0.0

    def registrar_falha(self) -> None:
        self._falhas += 1
        if self._falhas >= self.falhas_para_abrir:
            self._aberto_ate = time.monotonic() + self.janela_segundos

    def reset(self) -> None:
        self._falhas = 0
        self._aberto_ate = 0.0


class FonteOficial:
    """Cliente HTTP assíncrono com retry, circuit breaker e cache."""

    nome: str = "fonte"
    timeout: float = 30.0
    tentativas: int = 3

    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        cache_dir: Path | None = None,
        usar_cache: bool = True,
    ) -> None:
        self._client = client
        self._proprio = client is None
        self.cache_dir = cache_dir or CACHE_DIR
        self.usar_cache = usar_cache
        self.breaker = CircuitBreaker()

        # Quantas vezes esta instância realmente foi à rede. Quem loga compara
        # o contador antes e depois de uma operação para dizer se o resultado
        # veio da rede ou do disco — sem isso o log chama de "rede" um acerto
        # de cache de 0,5 ms, e um log que mente sobre a origem é pior que
        # nenhum log.
        self.chamadas_rede = 0

    async def __aenter__(self) -> FonteOficial:
        return self

    async def __aexit__(self, *_exc) -> None:
        await self.fechar()

    async def fechar(self) -> None:
        if self._proprio and self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                follow_redirects=True,
                headers={"User-Agent": "oral-question-generation/1.0 (pesquisa juridica)"},
            )
        return self._client

    # ------------------------------------------------------------------ cache

    def _caminho_cache(self, chave: str) -> Path:
        digest = hashlib.sha256(chave.encode("utf-8")).hexdigest()[:32]
        return self.cache_dir / self.nome / f"{digest}.json"

    def ler_cache(self, chave: str) -> Any | None:
        if not self.usar_cache:
            return None
        caminho = self._caminho_cache(chave)
        if not caminho.exists():
            return None
        try:
            return json.loads(caminho.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None

    def gravar_cache(self, chave: str, valor: Any) -> None:
        if not self.usar_cache:
            return
        caminho = self._caminho_cache(chave)
        try:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_text(json.dumps(valor, ensure_ascii=False), encoding="utf-8")
        except OSError:
            # Cache é otimização: falhar aqui não pode derrubar a pesquisa.
            pass

    # ------------------------------------------------------------------- http

    async def requisitar(
        self,
        metodo: str,
        url: str,
        *,
        descricao: str,
        **kwargs: Any,
    ) -> httpx.Response:
        """
        Executa a requisição com retry e circuit breaker.

        Raises:
            SourceUnavailableError: circuito aberto, erro de rede ou HTTP de erro.
            SourceTimeoutError: a fonte não respondeu no prazo.
        """
        if self.breaker.aberto:
            raise SourceUnavailableError(
                self.nome,
                descricao,
                f"circuito aberto por mais {self.breaker.segundos_restantes:.0f}s "
                "após falhas consecutivas",
            )

        ultimo: Exception | None = None
        for tentativa in range(self.tentativas):
            try:
                self.chamadas_rede += 1
                resposta = await self.client.request(metodo, url, **kwargs)
                resposta.raise_for_status()
                self.breaker.registrar_sucesso()
                return resposta

            except httpx.TimeoutException:
                ultimo = SourceTimeoutError(
                    self.nome, descricao, f"sem resposta em {self.timeout:.0f}s"
                )
            except httpx.HTTPStatusError as e:
                status = e.response.status_code
                # 4xx (exceto 429) não melhora com retry.
                if 400 <= status < 500 and status != 429:
                    self.breaker.registrar_falha()
                    raise SourceUnavailableError(self.nome, descricao, f"HTTP {status}") from e
                ultimo = SourceUnavailableError(self.nome, descricao, f"HTTP {status}")
            except httpx.HTTPError as e:
                ultimo = SourceUnavailableError(self.nome, descricao, str(e))

            if tentativa < self.tentativas - 1:
                await self._esperar(0.5 * (2**tentativa))

        self.breaker.registrar_falha()
        raise ultimo or SourceUnavailableError(self.nome, descricao, "falha desconhecida")

    @staticmethod
    async def _esperar(segundos: float) -> None:
        import asyncio

        await asyncio.sleep(segundos)

    async def obter_json(self, url: str, *, descricao: str, **kwargs: Any) -> Any:
        """GET que devolve JSON, traduzindo corpo ilegível em indisponibilidade."""
        resposta = await self.requisitar("GET", url, descricao=descricao, **kwargs)
        try:
            return resposta.json()
        except ValueError as e:
            raise SourceUnavailableError(
                self.nome, descricao, f"resposta não é JSON: {str(e)[:80]}"
            ) from e

    @staticmethod
    def exigir_resultados(itens: list, *, fonte: str, consulta: str) -> list:
        """Ausência de resultado é fato apurado, não falha silenciosa."""
        if not itens:
            raise SourceEmptyError(fonte, consulta)
        return itens
