"""
Dimensão 3 — Qualidade das perguntas (peso 20%).

Pergunta a que responde: *as duas perguntas cumprem o contrato que foi dado ao
gerador e funcionam como pergunta de prova oral?*

Todas as regras vêm de `validation/constraints.py`, que transcreve os prompts.
O scorer não acrescenta exigência nenhuma de própria autoria — se o gerador for
punido, é por regra que ele recebeu.

Cinco verificações: quantidade exata, extensão de cada pergunta, ausência de
termos C1–C4 (a pergunta que já entrega a tese), presença de comando e
independência entre as duas perguntas.
"""

from __future__ import annotations

from ..models.quality_score import DimensionScore
from .base import (
    DIM_PERGUNTAS,
    ContextoAvaliacao,
    contar_palavras,
    dimensao_sem_sinal,
    jaccard_lexical,
    limitar,
    media_ponderada,
    pontuar_faixa,
)
from .constraints import (
    NUMERO_PERGUNTAS,
    PERGUNTA_MAX_PALAVRAS,
    PERGUNTA_MIN_PALAVRAS,
    encontrar_termos_proibidos,
    tem_comando,
)

PESO_QUANTIDADE = 0.20
PESO_EXTENSAO = 0.20
PESO_TERMOS_PROIBIDOS = 0.35
PESO_COMANDO = 0.15
PESO_INDEPENDENCIA = 0.10

# Cada termo proibido custa isto na nota do componente. Um único termo já
# derruba bastante: basta um "configura" para o candidato saber a resposta.
CUSTO_POR_TERMO_PROIBIDO = 35.0

# Acima disto as duas perguntas são a mesma pergunta reformulada, e a questão
# avalia um só ponto em vez de dois.
LIMIAR_REDUNDANCIA = 0.60


def _pontuar_quantidade(contexto: ContextoAvaliacao, achados: list[str]) -> float:
    total = len(contexto.perguntas)
    if total == NUMERO_PERGUNTAS:
        return 100.0
    achados.append(f"{total} pergunta(s) onde o contrato exige exatamente {NUMERO_PERGUNTAS}")
    return 0.0


def _pontuar_extensao(
    contexto: ContextoAvaliacao, achados: list[str], recomendacoes: list[str]
) -> float:
    notas: list[float] = []
    for indice, pergunta in enumerate(contexto.perguntas, 1):
        palavras = contar_palavras(pergunta)
        nota = pontuar_faixa(palavras, PERGUNTA_MIN_PALAVRAS, PERGUNTA_MAX_PALAVRAS)
        notas.append(nota)
        if nota < 100:
            achados.append(
                f"pergunta {indice} com {palavras} palavras, fora da faixa "
                f"{PERGUNTA_MIN_PALAVRAS}-{PERGUNTA_MAX_PALAVRAS}"
            )
            recomendacoes.append(
                f"Ajustar a pergunta {indice} para {PERGUNTA_MIN_PALAVRAS}-"
                f"{PERGUNTA_MAX_PALAVRAS} palavras."
            )
    return sum(notas) / len(notas) if notas else 0.0


def _pontuar_termos_proibidos(
    contexto: ContextoAvaliacao, achados: list[str], recomendacoes: list[str]
) -> float:
    nota = 100.0
    for indice, pergunta in enumerate(contexto.perguntas, 1):
        violacoes = encontrar_termos_proibidos(pergunta)
        for categoria, termo in violacoes:
            nota -= CUSTO_POR_TERMO_PROIBIDO
            achados.append(f"pergunta {indice} usa termo proibido {categoria}: '{termo}'")
        if violacoes:
            recomendacoes.append(
                f"Reescrever a pergunta {indice} sem antecipar a qualificação jurídica."
            )
    return limitar(nota)


def _pontuar_comando(
    contexto: ContextoAvaliacao, achados: list[str], recomendacoes: list[str]
) -> float:
    sem_comando = [i for i, p in enumerate(contexto.perguntas, 1) if not tem_comando(p)]
    for indice in sem_comando:
        achados.append(f"pergunta {indice} não contém verbo de comando nem interrogação")
        recomendacoes.append(
            f"Iniciar a pergunta {indice} por um comando explícito (analise, discorra, explique...)."
        )
    if not contexto.perguntas:
        return 0.0
    return 100.0 * (1 - len(sem_comando) / len(contexto.perguntas))


def _pontuar_independencia(
    contexto: ContextoAvaliacao, achados: list[str], recomendacoes: list[str]
) -> float:
    if len(contexto.perguntas) < 2:
        return 100.0

    similaridade = max(
        jaccard_lexical(contexto.perguntas[i], contexto.perguntas[j])
        for i in range(len(contexto.perguntas))
        for j in range(i + 1, len(contexto.perguntas))
    )
    if similaridade < LIMIAR_REDUNDANCIA:
        return 100.0

    achados.append(f"as perguntas se sobrepõem ({similaridade:.0%}): avaliam o mesmo ponto")
    recomendacoes.append("Reformular a segunda pergunta para cobrir aspecto distinto do caso.")
    # Queda proporcional ao excesso sobre o limiar, saturando em identidade.
    excesso = (similaridade - LIMIAR_REDUNDANCIA) / (1 - LIMIAR_REDUNDANCIA)
    return limitar(100.0 * (1 - excesso))


def pontuar_perguntas(contexto: ContextoAvaliacao) -> DimensionScore:
    """Nota de qualidade das perguntas."""
    if not contexto.perguntas:
        return dimensao_sem_sinal(DIM_PERGUNTAS, "questão sem perguntas para avaliar")

    achados: list[str] = []
    recomendacoes: list[str] = []

    componentes = [
        (_pontuar_quantidade(contexto, achados), PESO_QUANTIDADE),
        (_pontuar_extensao(contexto, achados, recomendacoes), PESO_EXTENSAO),
        (_pontuar_termos_proibidos(contexto, achados, recomendacoes), PESO_TERMOS_PROIBIDOS),
        (_pontuar_comando(contexto, achados, recomendacoes), PESO_COMANDO),
        (_pontuar_independencia(contexto, achados, recomendacoes), PESO_INDEPENDENCIA),
    ]

    return DimensionScore(
        dimension=DIM_PERGUNTAS,
        score=limitar(media_ponderada(componentes)),
        # Regras textuais e contáveis: o que este scorer mede, ele mede bem.
        confidence=0.90,
        evaluator="deterministic",
        findings=achados,
        recommendations=recomendacoes,
    )
