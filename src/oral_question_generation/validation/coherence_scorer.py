"""
Dimensão 2 — Coerência e respondibilidade (peso 20%).

Pergunta a que responde: *as perguntas nascem do enunciado, e o padrão de
resposta responde a elas?*

Três sinais, nenhum deles suficiente sozinho:

- **ancoragem** — cada pergunta reaproveita o vocabulário do texto de apoio. É o
  que denuncia a segunda pergunta enxertada sobre outro caso.
- **cobertura** — cada pergunta é retomada pelo padrão de resposta. É o que
  denuncia a resposta que trata de assunto diferente do perguntado.
- **coerência global** — `utils/coherence_validator.validar_coerencia`, que
  compara temas jurídicos entre apoio e resposta.

O terceiro sinal entra com o menor peso de propósito. `validar_coerencia` estava
morto no repositório e é apenas sobreposição lexical sobre um dicionário fixo de
temas: útil como corroboração, incapaz de sustentar sozinho uma nota. Os dois
primeiros olham pergunta a pergunta, que é onde o defeito costuma se esconder —
a média entre duas perguntas mascara uma delas estar fora do caso.
"""

from __future__ import annotations

from ..models.quality_score import DimensionScore
from ..utils.coherence_validator import validar_coerencia
from .base import (
    DIM_COERENCIA,
    ContextoAvaliacao,
    dimensao_sem_sinal,
    limitar,
    media_ponderada,
    sobreposicao_lexical,
)

# Sobreposição a partir da qual o sinal é considerado pleno. Não é 1.0 porque
# uma pergunta bem formulada reformula o caso em vez de copiá-lo: exigir
# vocabulário idêntico premiaria justamente a pergunta preguiçosa.
ANCORAGEM_ALVO = 0.35
COBERTURA_ALVO = 0.40
COERENCIA_GLOBAL_ALVO = 0.30

# Abaixo disto a pergunta ou a resposta é tratada como desconectada e vira
# achado explícito, não apenas nota menor.
LIMIAR_DESCONEXAO = 0.15

PESO_ANCORAGEM = 0.35
PESO_COBERTURA = 0.40
PESO_COERENCIA_GLOBAL = 0.25

# Dentro de cada sinal, o pior caso pesa mais que a média: é o que impede duas
# perguntas — uma ótima e uma alheia ao caso — de produzirem nota mediana.
PESO_PIOR_CASO = 0.6


def _nota(valor: float, alvo: float) -> float:
    return limitar(100.0 * valor / alvo)


def _agregar_por_pergunta(valores: list[float], alvo: float) -> float:
    if not valores:
        return 0.0
    notas = [_nota(v, alvo) for v in valores]
    media = sum(notas) / len(notas)
    return PESO_PIOR_CASO * min(notas) + (1 - PESO_PIOR_CASO) * media


def pontuar_coerencia(contexto: ContextoAvaliacao) -> DimensionScore:
    """Nota de coerência interna e respondibilidade das perguntas."""
    if not contexto.perguntas or not contexto.texto_apoio.strip():
        return dimensao_sem_sinal(
            DIM_COERENCIA, "sem perguntas ou sem texto de apoio para comparar"
        )

    achados: list[str] = []
    recomendacoes: list[str] = []

    ancoragens = [sobreposicao_lexical(p, contexto.texto_apoio) for p in contexto.perguntas]
    for indice, valor in enumerate(ancoragens, 1):
        if valor < LIMIAR_DESCONEXAO:
            achados.append(
                f"pergunta {indice} não se apoia no texto de apoio "
                f"(sobreposição {valor:.0%}): parece tratar de outro caso"
            )
            recomendacoes.append(
                f"Reescrever a pergunta {indice} a partir dos fatos narrados no texto de apoio."
            )

    tem_resposta = bool(contexto.padrao_resposta.strip())
    if tem_resposta:
        coberturas = [sobreposicao_lexical(p, contexto.padrao_resposta) for p in contexto.perguntas]
        for indice, valor in enumerate(coberturas, 1):
            if valor < LIMIAR_DESCONEXAO:
                achados.append(
                    f"pergunta {indice} não é retomada pelo padrão de resposta "
                    f"(sobreposição {valor:.0%})"
                )
                recomendacoes.append(
                    f"Escrever a seção de resposta correspondente à pergunta {indice}."
                )

        global_ = validar_coerencia(contexto.texto_apoio, contexto.padrao_resposta)
        if not global_.is_coherent:
            achados.append(
                f"resposta desconectada do texto de apoio "
                f"(overlap temático {global_.overlap_score:.0%}); "
                f"temas ausentes: {', '.join(global_.temas_faltantes[:4]) or 'n/d'}"
            )
            recomendacoes.append(
                "Reancorar o padrão de resposta nos fatos do caso antes de discutir a tese."
            )
    else:
        # Sem padrão de resposta só a ancoragem é observável; a nota é calculada
        # com o sinal que existe e a confiança cai proporcionalmente.
        coberturas = []
        global_ = None
        achados.append("sem padrão de resposta: cobertura e coerência global não avaliadas")

    componentes: list[tuple[float, float]] = [
        (_agregar_por_pergunta(ancoragens, ANCORAGEM_ALVO), PESO_ANCORAGEM),
    ]
    if tem_resposta and global_ is not None:
        componentes.append((_agregar_por_pergunta(coberturas, COBERTURA_ALVO), PESO_COBERTURA))
        componentes.append(
            (_nota(global_.overlap_score, COERENCIA_GLOBAL_ALVO), PESO_COERENCIA_GLOBAL)
        )

    return DimensionScore(
        dimension=DIM_COERENCIA,
        score=limitar(media_ponderada(componentes)),
        # Sobreposição lexical é um proxy grosseiro de coerência semântica: mesmo
        # com todos os sinais disponíveis a confiança fica longe do teto,
        # sinalizando que esta dimensão é candidata natural ao juiz LLM.
        confidence=0.70 if tem_resposta else 0.40,
        evaluator="deterministic",
        findings=achados,
        recommendations=recomendacoes,
    )
