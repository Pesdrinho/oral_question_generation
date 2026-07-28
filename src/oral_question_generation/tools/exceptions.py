"""
Erros tipados das fontes de pesquisa.

Motivação: antes, `_search_with_serper` engolia toda exceção e devolvia lista
vazia, tornando três situações indistinguíveis — chave ausente, falha de rede e
busca legítima sem resultados. O flow tratava as três da mesma forma e, pior,
preenchia o vazio com conteúdo simulado.

A distinção importa porque as consequências são diferentes:

- `SourceUnavailableError`  → a fonte não pôde ser consultada. Não sabemos nada.
- `SourceTimeoutError`      → idem, mas potencialmente transitório (vale retry).
- `SourceEmptyError`        → a fonte respondeu e não há nada. É informação real.

Nenhuma delas autoriza inventar conteúdo.
"""


class SourceError(Exception):
    """Base de todas as falhas de fonte de pesquisa."""

    def __init__(self, source: str, query: str, detail: str = "") -> None:
        self.source = source
        self.query = query
        self.detail = detail
        super().__init__(self._mensagem())

    def _mensagem(self) -> str:
        base = f"[{self.source}] falha ao consultar {self.query!r}"
        return f"{base}: {self.detail}" if self.detail else base


class SourceUnavailableError(SourceError):
    """
    A fonte não pôde ser consultada.

    Cobre credencial ausente, erro de rede e resposta HTTP de erro. O resultado
    é desconhecido — o que é diferente de saber que não há resultado.
    """


class SourceTimeoutError(SourceUnavailableError):
    """A fonte não respondeu no tempo limite. Subtipo de indisponibilidade."""


class SourceEmptyError(SourceError):
    """
    A fonte respondeu com sucesso e não retornou resultados.

    É um fato apurado, não uma falha: a ausência de resultado é ela própria
    informação e deve ser reportada como tal ao agente.
    """

    def _mensagem(self) -> str:
        return f"[{self.source}] nenhum resultado para {self.query!r}"
