"""
Agregação ponderada das dimensões em `QuestionQualityReport`.

Os pesos vivem em `validation/policies/score_vN.json`, nunca no código. A
calibração da Fase 9 vai reescrever esses números várias vezes; se estivessem
hardcoded, cada ajuste seria um commit de código e a `score_version` gravada na
questão deixaria de identificar com que régua ela foi medida.

Duas decisões que o agregador materializa:

**Peso de dimensão sem sinal é redistribuído, não zerado.** Uma dimensão com
`confidence == 0` (corpus histórico ausente, por exemplo) sai da média e seu
peso é reproporcionalizado entre as demais. Somá-la como nota 0 puniria a
questão por falta de dados sobre ela; somá-la como 100 a premiaria pelo mesmo
motivo. A perda de cobertura aparece na confiança, que é onde ela pertence.

**Gate bloqueante vence o score.** `decidir_veredicto` é chamado com os gates, e
nenhuma nota alta produz veredicto `apta` se algum gate bloqueante reprovou. Os
gates em si são da Fase 6; aqui eles apenas atravessam.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..models.quality_score import (
    DimensionScore,
    GateResult,
    QuestionQualityReport,
    ScoreMode,
    decidir_veredicto,
)
from .answer_scorer import pontuar_resposta
from .base import (
    DIM_COERENCIA,
    DIM_ENUNCIADO,
    DIM_EVIDENCIA,
    DIM_HISTORICO,
    DIM_PERGUNTAS,
    DIM_RESPOSTA,
    ContextoAvaliacao,
    dispersao,
    limitar,
)
from .coherence_scorer import pontuar_coerencia
from .evidence_scorer import pontuar_evidencia
from .historical_comparator import comparar_com_corpus, pontuar_historico
from .question_design_scorer import pontuar_perguntas
from .structural_scorer import pontuar_enunciado

DIRETORIO_POLITICAS = Path(__file__).parent / "policies"
POLITICA_PADRAO = "score_v0.1"

# Recomendações repetidas por dimensões diferentes viram uma só na saída.
MAX_RECOMENDACOES = 8


class PoliticaDeScoreError(RuntimeError):
    """Política ausente ou inconsistente. Erro tipado: sem pesos não há score."""


@lru_cache(maxsize=8)
def carregar_politica(nome: str = POLITICA_PADRAO) -> dict[str, Any]:
    """Lê e valida um arquivo de política de pesos."""
    caminho = DIRETORIO_POLITICAS / f"{nome}.json"
    if not caminho.exists():
        raise PoliticaDeScoreError(f"política '{nome}' não encontrada em {DIRETORIO_POLITICAS}")

    politica = json.loads(caminho.read_text(encoding="utf-8"))
    pesos = politica.get("weights") or {}
    if not pesos:
        raise PoliticaDeScoreError(f"política '{nome}' não declara pesos")

    total = sum(pesos.values())
    if abs(total - 1.0) > 1e-6:
        raise PoliticaDeScoreError(f"pesos da política '{nome}' somam {total}, deveriam somar 1.0")

    return politica


def _redistribuir_pesos(
    dimensoes: list[DimensionScore], pesos: dict[str, float]
) -> dict[str, float]:
    """
    Pesos efetivos após remover as dimensões sem sinal.

    A redistribuição é proporcional: quem já pesava mais absorve mais do peso
    liberado, preservando a hierarquia de importância declarada na política.
    """
    com_sinal = {d.dimension for d in dimensoes if d.confidence > 0}
    aproveitavel = {nome: peso for nome, peso in pesos.items() if nome in com_sinal}

    total = sum(aproveitavel.values())
    if total <= 0:
        return dict.fromkeys(pesos, 0.0)

    return {nome: peso / total for nome, peso in aproveitavel.items()}


def _calcular_confianca(
    dimensoes: list[DimensionScore],
    cobertura: float,
    config: dict[str, Any],
) -> float:
    """
    Confiança a partir de três sinais.

    - **confiança média** das dimensões que produziram sinal, ponderada pelo
      peso efetivo de cada uma;
    - **cobertura de evidência**: quanto do peso declarado na política foi
      realmente avaliado. Corpus histórico ausente derruba isto, e é assim que
      "não olhamos originalidade" chega ao revisor;
    - **concordância entre sinais**: dimensões que discordam muito entre si
      indicam uma questão irregular, cujo score médio descreve mal o objeto.
    """
    com_sinal = [d for d in dimensoes if d.confidence > 0]
    if not com_sinal:
        return 0.0

    peso_total = sum(d.weight for d in com_sinal) or 1.0
    confianca_media = sum(d.confidence * d.weight for d in com_sinal) / peso_total

    dispersao_maxima = float(config.get("dispersao_maxima", 35.0)) or 35.0
    concordancia = 1.0 - min(1.0, dispersao([d.score for d in com_sinal]) / dispersao_maxima)

    bruta = (
        float(config.get("peso_confianca_media", 0.5)) * confianca_media
        + float(config.get("peso_cobertura", 0.3)) * cobertura
        + float(config.get("peso_concordancia", 0.2)) * concordancia
    )
    return round(max(0.0, min(1.0, bruta)), 3)


def _consolidar_recomendacoes(dimensoes: list[DimensionScore]) -> list[str]:
    """Recomendações das dimensões mais frágeis primeiro, sem repetição."""
    ordenadas = sorted(dimensoes, key=lambda d: (d.score, -d.weight))
    vistas: list[str] = []
    for dimensao in ordenadas:
        for recomendacao in dimensao.recommendations:
            if recomendacao not in vistas:
                vistas.append(recomendacao)
    return vistas[:MAX_RECOMENDACOES]


def agregar(
    dimensoes: list[DimensionScore],
    gates: list[GateResult] | None = None,
    *,
    politica: str = POLITICA_PADRAO,
    score_mode: ScoreMode | None = None,
    bundle_id: str | None = None,
    benchmark_version: str = "",
    nearest_reference_questions: list[dict[str, Any]] | None = None,
) -> QuestionQualityReport:
    """Aplica a fórmula ponderada e monta o relatório de qualidade."""
    config = carregar_politica(politica)
    pesos_declarados: dict[str, float] = config["weights"]

    desconhecidas = {d.dimension for d in dimensoes} - set(pesos_declarados)
    if desconhecidas:
        raise PoliticaDeScoreError(
            f"dimensões sem peso na política '{politica}': {sorted(desconhecidas)}"
        )

    pesos_efetivos = _redistribuir_pesos(dimensoes, pesos_declarados)

    # `weight` é gravado no próprio DimensionScore para que o relatório mostre
    # com que peso cada dimensão de fato entrou, incluindo a redistribuição.
    pontuadas = [
        d.model_copy(update={"weight": pesos_efetivos.get(d.dimension, 0.0)}) for d in dimensoes
    ]

    bruto = limitar(sum(d.contribuicao for d in pontuadas))
    cobertura = sum(pesos_declarados[d.dimension] for d in pontuadas if d.confidence > 0)
    confianca = _calcular_confianca(pontuadas, cobertura, config.get("confidence", {}))

    gates = list(gates or [])
    return QuestionQualityReport(
        score_version=config.get("score_version", politica),
        benchmark_version=benchmark_version,
        score_mode=score_mode or config.get("score_mode_padrao", "shadow"),
        quality_score=int(round(bruto)),
        raw_quality_score=bruto,
        confidence_score=confianca,
        verdict=decidir_veredicto(bruto, gates),
        dimensions=pontuadas,
        gates=gates,
        nearest_reference_questions=list(nearest_reference_questions or []),
        recommendations=_consolidar_recomendacoes(pontuadas),
        evaluator_models=sorted({d.evaluator for d in pontuadas}),
        bundle_id=bundle_id,
    )


def avaliar_questao(
    contexto: ContextoAvaliacao,
    *,
    corpus: list[Any] | None = None,
    gates: list[GateResult] | None = None,
    politica: str = POLITICA_PADRAO,
    score_mode: ScoreMode | None = None,
    usar_embedding: bool = True,
) -> QuestionQualityReport:
    """
    Roda todos os scorers determinísticos e agrega.

    Ponto de entrada único da Fase 5. A integração no `QuestaoFlow` é da Fase 7;
    aqui a função existe para testes, calibração e uso por script.
    """
    # A comparação histórica é feita uma vez só: alimenta a dimensão e a lista
    # de vizinhos do relatório, evitando gerar o embedding da questão duas vezes.
    comparacao = (
        comparar_com_corpus(contexto, corpus, usar_embedding=usar_embedding) if corpus else None
    )

    dimensoes = [
        pontuar_evidencia(contexto),
        pontuar_coerencia(contexto),
        pontuar_perguntas(contexto),
        pontuar_enunciado(contexto),
        pontuar_resposta(contexto),
        pontuar_historico(contexto, corpus, resultado=comparacao),
    ]

    return agregar(
        dimensoes,
        gates,
        politica=politica,
        score_mode=score_mode,
        bundle_id=(contexto.evidence_bundle.bundle_id if contexto.evidence_bundle else None),
        nearest_reference_questions=(
            [v.como_dict() for v in comparacao.vizinhos] if comparacao else []
        ),
    )


# Reexportados para que quem importe o agregador não precise conhecer `base`.
DIMENSOES = (
    DIM_EVIDENCIA,
    DIM_COERENCIA,
    DIM_PERGUNTAS,
    DIM_ENUNCIADO,
    DIM_RESPOSTA,
    DIM_HISTORICO,
)
