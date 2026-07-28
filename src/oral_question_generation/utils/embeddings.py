"""
Geração de embeddings — cliente único do sistema (ADR-5).

Extraído de `tools/supabase_vector_tool._generate_embedding`, que já era o
padrão da base vetorial. Concentrar aqui evita o risco real de comparar vetores
de espaços diferentes: o corpus histórico e o `HistoricalComparator` precisam
usar exatamente o mesmo modelo e a mesma dimensionalidade que os chunks já
indexados, senão a similaridade não significa nada.

Por isso **não** entra `sentence-transformers`: adicionar um segundo modelo
criaria um segundo espaço vetorial incompatível com o que está no banco.
"""

from __future__ import annotations

import math
import os
from functools import lru_cache
from typing import Any

MODELO_EMBEDDING = "text-embedding-3-small"
DIMENSOES_EMBEDDING = 1536

_BASE_URL_OPENROUTER = "https://openrouter.ai/api/v1"


class EmbeddingIndisponivelError(RuntimeError):
    """
    Falha ao obter embedding.

    Erro tipado, e não `None`, porque similaridade ausente e similaridade zero
    significam coisas opostas: a primeira é "não sabemos", a segunda é "não se
    parecem". Confundi-las faria o comparador histórico aprovar uma cópia.
    """


@lru_cache(maxsize=1)
def _cliente() -> Any:
    """Cliente OpenAI apontado ao OpenRouter, criado sob demanda."""
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise EmbeddingIndisponivelError("OPENROUTER_API_KEY não configurada")

    try:
        from openai import OpenAI
    except ImportError as e:  # pragma: no cover - dependência declarada
        raise EmbeddingIndisponivelError("biblioteca openai não instalada") from e

    return OpenAI(api_key=api_key, base_url=_BASE_URL_OPENROUTER)


def gerar_embedding(texto: str, modelo: str = MODELO_EMBEDDING) -> list[float]:
    """Vetoriza um texto com o modelo canônico do sistema."""
    if not texto or not texto.strip():
        raise EmbeddingIndisponivelError("texto vazio não pode ser vetorizado")

    try:
        resposta = _cliente().embeddings.create(model=modelo, input=texto)
    except EmbeddingIndisponivelError:
        raise
    except Exception as e:
        raise EmbeddingIndisponivelError(f"falha ao gerar embedding: {e}") from e

    return list(resposta.data[0].embedding)


def similaridade_cosseno(a: list[float], b: list[float]) -> float:
    """
    Similaridade de cosseno, limitada a [0, 1].

    O corte negativo é intencional: para detecção de duplicação, "oposto" e
    "sem relação" têm o mesmo efeito prático — ambos são originais.
    """
    if not a or not b or len(a) != len(b):
        raise EmbeddingIndisponivelError(
            f"vetores incomparáveis: dimensões {len(a) if a else 0} e {len(b) if b else 0}"
        )

    produto = sum(x * y for x, y in zip(a, b, strict=True))
    norma_a = math.sqrt(sum(x * x for x in a))
    norma_b = math.sqrt(sum(y * y for y in b))
    if norma_a == 0 or norma_b == 0:
        return 0.0

    return max(0.0, min(1.0, produto / (norma_a * norma_b)))
