"""
Motor de qualidade — um scorer determinístico por dimensão.

Cada módulo responde a uma pergunta e devolve um `DimensionScore` com nota,
confiança, achados e recomendações. O `score_aggregator` combina tudo segundo
os pesos de `policies/score_vN.json`.

    fundamentacao_fidelidade    25%   evidence_scorer
    coerencia_respondibilidade  20%   coherence_scorer
    qualidade_perguntas         20%   question_design_scorer
    qualidade_enunciado         15%   structural_scorer
    padrao_resposta_quesitos    10%   answer_scorer
    comparacao_historica        10%   historical_comparator

Dois princípios atravessam o pacote:

- **score mede qualidade relativa, gate protege contra falha absoluta.** Os
  scorers nunca decidem publicação; produzem nota e evidência. O veredicto sai
  de `decidir_veredicto`, onde gate bloqueante reprovado vence qualquer nota.
- **resultado de busca web não é lastro.** Snippet não verifica citação
  jurídica, e nenhuma nota de fundamentação melhora por causa dele.
"""

from .answer_scorer import pontuar_resposta
from .base import (
    DIM_COERENCIA,
    DIM_ENUNCIADO,
    DIM_EVIDENCIA,
    DIM_HISTORICO,
    DIM_PERGUNTAS,
    DIM_RESPOSTA,
    ContextoAvaliacao,
)
from .coherence_scorer import pontuar_coerencia
from .evidence_scorer import pontuar_evidencia
from .historical_comparator import (
    ResultadoComparacao,
    carregar_corpus,
    comparar_com_corpus,
    pontuar_historico,
)
from .llm_judge import (
    JudgeUnavailableError,
    ResultadoJudge,
    avaliar_com_adjudicacao,
    judge_configurado,
    precisa_adjudicar,
)
from .publication_gate import avaliar_gates, resumo_gates
from .question_design_scorer import pontuar_perguntas
from .score_aggregator import (
    PoliticaDeScoreError,
    agregar,
    avaliar_questao,
    carregar_politica,
)
from .structural_scorer import pontuar_enunciado

__all__ = [
    "ContextoAvaliacao",
    "DIM_EVIDENCIA",
    "DIM_COERENCIA",
    "DIM_PERGUNTAS",
    "DIM_ENUNCIADO",
    "DIM_RESPOSTA",
    "DIM_HISTORICO",
    "avaliar_gates",
    "resumo_gates",
    "avaliar_com_adjudicacao",
    "precisa_adjudicar",
    "judge_configurado",
    "ResultadoJudge",
    "JudgeUnavailableError",
    "pontuar_evidencia",
    "pontuar_coerencia",
    "pontuar_perguntas",
    "pontuar_enunciado",
    "pontuar_resposta",
    "pontuar_historico",
    "comparar_com_corpus",
    "carregar_corpus",
    "ResultadoComparacao",
    "agregar",
    "avaliar_questao",
    "carregar_politica",
    "PoliticaDeScoreError",
]
