"""
Métricas de calibração.

Implementadas à mão porque a única dependência que as traria pronta é o
`scikit-learn`, e ele entra puxando `scipy` — 200 MB para calcular uma
estatística de ordenação. As fórmulas abaixo são exatas, não aproximações.

A métrica primária é a **AUC**, e a razão está no ADR-4: com pouco tempo de
jurista, medir se o score separa prova real (nível A) de saída reprovada
(nível C) custa zero anotação. Correlação com nota humana absoluta é melhor,
mas exige o que não se tem.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


def _postos(valores: list[float]) -> list[float]:
    """
    Postos com média em caso de empate.

    O tratamento de empate importa: um score que dá a mesma nota para tudo
    produziria AUC 1,0 com postos ingênuos, e 0,5 com postos médios — que é a
    resposta certa, porque não discrimina nada.
    """
    indexados = sorted(range(len(valores)), key=lambda i: valores[i])
    postos = [0.0] * len(valores)

    i = 0
    while i < len(indexados):
        j = i
        while j + 1 < len(indexados) and valores[indexados[j + 1]] == valores[indexados[i]]:
            j += 1
        posto_medio = (i + j) / 2 + 1
        for k in range(i, j + 1):
            postos[indexados[k]] = posto_medio
        i = j + 1

    return postos


def auc(positivos: list[float], negativos: list[float]) -> float:
    """
    Área sob a curva ROC, via estatística de Mann-Whitney U.

    Interpretação direta: é a probabilidade de um exemplar A escolhido ao acaso
    receber nota maior que um exemplar C escolhido ao acaso. 0,5 é o acaso.
    """
    if not positivos or not negativos:
        return float("nan")

    todos = positivos + negativos
    postos = _postos(todos)
    soma_positivos = sum(postos[: len(positivos)])

    n_pos, n_neg = len(positivos), len(negativos)
    u = soma_positivos - n_pos * (n_pos + 1) / 2
    return u / (n_pos * n_neg)


def spearman(x: list[float], y: list[float]) -> float:
    """Correlação de postos. Mede monotonicidade, não linearidade."""
    if len(x) != len(y) or len(x) < 2:
        return float("nan")

    px, py = _postos(x), _postos(y)
    n = len(px)
    media_x, media_y = sum(px) / n, sum(py) / n

    cov = sum((a - media_x) * (b - media_y) for a, b in zip(px, py, strict=True))
    var_x = sum((a - media_x) ** 2 for a in px)
    var_y = sum((b - media_y) ** 2 for b in py)

    if var_x == 0 or var_y == 0:
        return float("nan")
    return cov / math.sqrt(var_x * var_y)


def erro_absoluto_medio(previsto: list[float], observado: list[float]) -> float:
    if not previsto or len(previsto) != len(observado):
        return float("nan")
    return sum(abs(p - o) for p, o in zip(previsto, observado, strict=True)) / len(previsto)


def acerto_pareado(positivos: list[float], negativos: list[float]) -> float:
    """
    Fração de pares (A, C) em que A recebe nota estritamente maior.

    Difere da AUC por não creditar meio ponto ao empate. É a métrica que
    corresponde à pergunta feita ao jurista: "qual das duas é melhor?".
    """
    if not positivos or not negativos:
        return float("nan")
    acertos = sum(1 for p in positivos for n in negativos if p > n)
    return acertos / (len(positivos) * len(negativos))


@dataclass
class ResultadoDiscriminacao:
    """O quanto o score separa exemplar positivo de negativo."""

    auc: float
    gap_medio: float
    acerto_pareado: float
    media_positivos: float
    media_negativos: float
    n_positivos: int
    n_negativos: int

    # Critérios de ADR-4. Provisórios até a primeira calibração fechar.
    AUC_MINIMA = 0.90
    GAP_MINIMO = 20.0
    ACERTO_MINIMO = 0.75

    @property
    def aprovado(self) -> bool:
        return (
            not math.isnan(self.auc)
            and self.auc >= self.AUC_MINIMA
            and self.gap_medio >= self.GAP_MINIMO
        )

    @property
    def diagnostico(self) -> str:
        if math.isnan(self.auc):
            return "amostra insuficiente para medir discriminação"
        if self.auc < 0.6:
            return "o score praticamente não distingue prova real de saída reprovada"
        if self.auc < self.AUC_MINIMA:
            return "separação parcial: o score ordena, mas não com a margem exigida"
        if self.gap_medio < self.GAP_MINIMO:
            return "ordena bem, mas as notas ficam próximas demais para decidir por limiar"
        return "separação adequada"

    def relatorio(self) -> str:
        linhas = [
            f"  AUC ................. {self.auc:.3f}  (mínimo {self.AUC_MINIMA})",
            f"  gap médio ........... {self.gap_medio:+.1f} pontos  (mínimo {self.GAP_MINIMO})",
            f"  acerto pareado ...... {self.acerto_pareado:.1%}  (mínimo {self.ACERTO_MINIMO:.0%})",
            f"  média nível A ....... {self.media_positivos:.1f}  (n={self.n_positivos})",
            f"  média nível C ....... {self.media_negativos:.1f}  (n={self.n_negativos})",
            f"  veredicto ........... {'APROVADO' if self.aprovado else 'REPROVADO'}",
            f"  diagnóstico ......... {self.diagnostico}",
        ]
        return "\n".join(linhas)


def medir_discriminacao(
    scores_positivos: list[float],
    scores_negativos: list[float],
) -> ResultadoDiscriminacao:
    """Compara as duas distribuições de score."""
    media_pos = sum(scores_positivos) / len(scores_positivos) if scores_positivos else float("nan")
    media_neg = sum(scores_negativos) / len(scores_negativos) if scores_negativos else float("nan")

    return ResultadoDiscriminacao(
        auc=auc(scores_positivos, scores_negativos),
        gap_medio=media_pos - media_neg,
        acerto_pareado=acerto_pareado(scores_positivos, scores_negativos),
        media_positivos=media_pos,
        media_negativos=media_neg,
        n_positivos=len(scores_positivos),
        n_negativos=len(scores_negativos),
    )
