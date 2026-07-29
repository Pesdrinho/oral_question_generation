"""
Calibração do score.

Mede se o score separa prova real (nível A) de saída reprovada (nível C) — a
métrica primária do ADR-4, escolhida por não consumir tempo de jurista.
"""

from .metrics import (
    ResultadoDiscriminacao,
    acerto_pareado,
    auc,
    erro_absoluto_medio,
    medir_discriminacao,
    spearman,
)
from .runner import (
    QuestaoPontuada,
    ResultadoCalibracao,
    carregar_corpus_a,
    carregar_corpus_c,
    dividir_por_fonte,
    executar,
    pontuar,
)

__all__ = [
    "auc",
    "spearman",
    "acerto_pareado",
    "erro_absoluto_medio",
    "medir_discriminacao",
    "ResultadoDiscriminacao",
    "executar",
    "pontuar",
    "carregar_corpus_a",
    "carregar_corpus_c",
    "dividir_por_fonte",
    "QuestaoPontuada",
    "ResultadoCalibracao",
]
