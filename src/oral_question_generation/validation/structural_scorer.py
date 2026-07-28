"""
Dimensão 4 — Qualidade do enunciado (peso 15%).

Pergunta a que responde: *o texto de apoio narra um caso sem entregar a resposta
nem vazar dados que não deveriam estar ali?*

Reaproveita `utils/enunciado_validator.EnunciadoValidator` (detecção de spoiler)
e `utils/document_scope_validator.validar_escopo_documental` (extrapolação para
regime jurídico ausente do material recuperado). Acrescenta duas checagens que
nenhum dos dois faz:

- **anonimização** — CPF, CNPJ, OAB, e-mail e telefone num enunciado de prova são
  vazamento de dado pessoal, independentemente de o caso ser real ou fictício;
- **narratividade** — o prompt exige texto narrativo e detalhado, com
  personagens, fatos e contexto. Um enunciado sem nenhum marcador concreto é
  resumo de tese, não caso.

A regra de citação aqui é oposta à do `evidence_scorer`: no padrão de resposta,
citar dispositivo é fundamentar; no enunciado, é spoiler.
"""

from __future__ import annotations

import re

from ..models.crew_outputs import _META_DESCRIPTION_MARKERS
from ..models.quality_score import DimensionScore
from ..utils.document_scope_validator import validar_escopo_documental
from ..utils.enunciado_validator import EnunciadoValidator
from .base import (
    DIM_ENUNCIADO,
    ContextoAvaliacao,
    contar_palavras,
    dimensao_sem_sinal,
    limitar,
    media_ponderada,
    pontuar_faixa,
)
from .constraints import TEXTO_APOIO_MAX_PALAVRAS, TEXTO_APOIO_MIN_PALAVRAS

PESO_EXTENSAO = 0.20
PESO_SPOILER = 0.35
PESO_ESCOPO = 0.20
PESO_ANONIMIZACAO = 0.15
PESO_NARRATIVIDADE = 0.10

CUSTO_POR_SPOILER = 20.0
CUSTO_POR_EXTRAPOLACAO_BLOQUEANTE = 40.0
CUSTO_POR_EXTRAPOLACAO_WARNING = 12.0
CUSTO_POR_DADO_PESSOAL = 50.0

# Identificadores que não podem aparecer num enunciado de prova. Formatos
# brasileiros com pontuação canônica; a busca é conservadora de propósito para
# não confundir com valores monetários ou números de processo do próprio caso.
_PADROES_DADO_PESSOAL: list[tuple[str, re.Pattern[str]]] = [
    ("CPF", re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")),
    ("CNPJ", re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")),
    ("RG", re.compile(r"\bRG\s*n?[ºo]?\.?\s*[\d\.\-]{7,}", re.IGNORECASE)),
    ("OAB", re.compile(r"\bOAB\s*/?\s*[A-Z]{2}\s*n?[ºo]?\.?\s*\d+", re.IGNORECASE)),
    ("e-mail", re.compile(r"\b[\w\.\-]+@[\w\-]+\.[a-z]{2,}\b", re.IGNORECASE)),
    ("telefone", re.compile(r"\(\d{2}\)\s*9?\d{4}[\-\s]?\d{4}\b")),
]

# Marcadores de narrativa concreta: datas, prazos, quantias, nomes próprios.
_PADROES_NARRATIVOS: list[re.Pattern[str]] = [
    re.compile(r"\b\d{1,2}\s+de\s+\w+\s+de\s+\d{4}\b", re.IGNORECASE),
    re.compile(
        r"\b(?:janeiro|fevereiro|março|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:dias?|meses|anos|semanas)\b", re.IGNORECASE),
    re.compile(r"R\$\s*[\d\.,]+"),
    # Nome próprio composto (duas iniciais maiúsculas seguidas), fora do começo
    # de frase — é o que distingue "o município de Vale Novo" de prosa genérica.
    re.compile(r"\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+\b"),
]

NARRATIVOS_PARA_NOTA_PLENA = 3


def _pontuar_spoiler(
    contexto: ContextoAvaliacao, achados: list[str], recomendacoes: list[str]
) -> float:
    resultado = EnunciadoValidator(strict_mode=True).validate(
        contexto.texto_apoio, contexto.perguntas
    )
    if resultado.is_valid:
        return 100.0

    termos = list(dict.fromkeys(t for t, _ in resultado.problematic_terms))
    achados.append(
        f"{len(termos)} termo(s) que revelam a resposta no enunciado: {', '.join(termos[:6])}"
    )
    recomendacoes.append(
        "Reescrever o enunciado narrando apenas os fatos, sem qualificar juridicamente."
    )
    return limitar(100.0 - CUSTO_POR_SPOILER * len(termos))


def _pontuar_escopo(
    contexto: ContextoAvaliacao, achados: list[str], recomendacoes: list[str]
) -> float:
    """
    Extrapolação no enunciado e nas perguntas.

    Só o que aparece antes da resposta interessa aqui: padrão de resposta e
    quesitos são cobrados pelo `answer_scorer`, com material próprio.
    """
    if not contexto.referencias.referencias:
        return 100.0

    resultado = validar_escopo_documental(
        texto_apoio=contexto.texto_apoio,
        perguntas=contexto.perguntas,
        padrao_resposta="",
        quesitos_especificos=[],
        referencias_rag=contexto.referencias,
    )
    if resultado.is_valid:
        return 100.0

    nota = 100.0
    for issue in resultado.issues:
        custo = (
            CUSTO_POR_EXTRAPOLACAO_BLOQUEANTE
            if issue.severity == "bloqueante"
            else CUSTO_POR_EXTRAPOLACAO_WARNING
        )
        nota -= custo
        achados.append(
            f"{issue.section} extrapola o material recuperado ({issue.label}): {issue.evidence}"
        )
    recomendacoes.append(
        "Restringir o enunciado ao regime jurídico presente no documento recuperado."
    )
    return limitar(nota)


def _pontuar_anonimizacao(
    contexto: ContextoAvaliacao, achados: list[str], recomendacoes: list[str]
) -> float:
    nota = 100.0
    for rotulo, padrao in _PADROES_DADO_PESSOAL:
        for match in padrao.finditer(contexto.enunciado):
            nota -= CUSTO_POR_DADO_PESSOAL
            achados.append(f"dado pessoal não anonimizado no enunciado ({rotulo}): {match.group()}")
    if nota < 100.0:
        recomendacoes.append("Substituir identificadores reais por referências genéricas.")
    return limitar(nota)


def _pontuar_narratividade(contexto: ContextoAvaliacao, achados: list[str]) -> float:
    marcadores = sum(1 for padrao in _PADROES_NARRATIVOS if padrao.search(contexto.texto_apoio))

    texto_lower = contexto.texto_apoio.lower()
    metadescricoes = [m for m in _META_DESCRIPTION_MARKERS if m in texto_lower]
    if metadescricoes:
        achados.append(
            f"texto de apoio descreve os resultados da busca em vez de narrar um caso: "
            f"'{metadescricoes[0]}'"
        )
        return 0.0

    if marcadores < NARRATIVOS_PARA_NOTA_PLENA:
        achados.append(
            f"texto de apoio pouco concreto: {marcadores} marcador(es) narrativos "
            f"(datas, prazos, valores, nomes próprios)"
        )
    return limitar(100.0 * marcadores / NARRATIVOS_PARA_NOTA_PLENA)


def pontuar_enunciado(contexto: ContextoAvaliacao) -> DimensionScore:
    """Nota de qualidade do enunciado."""
    if not contexto.texto_apoio.strip():
        return dimensao_sem_sinal(DIM_ENUNCIADO, "questão sem texto de apoio")

    achados: list[str] = []
    recomendacoes: list[str] = []

    palavras = contar_palavras(contexto.texto_apoio)
    nota_extensao = pontuar_faixa(palavras, TEXTO_APOIO_MIN_PALAVRAS, TEXTO_APOIO_MAX_PALAVRAS)
    if nota_extensao < 100:
        achados.append(
            f"texto de apoio com {palavras} palavras, fora da faixa "
            f"{TEXTO_APOIO_MIN_PALAVRAS}-{TEXTO_APOIO_MAX_PALAVRAS}"
        )
        recomendacoes.append(
            f"Ajustar o texto de apoio para {TEXTO_APOIO_MIN_PALAVRAS}-"
            f"{TEXTO_APOIO_MAX_PALAVRAS} palavras."
        )

    componentes = [
        (nota_extensao, PESO_EXTENSAO),
        (_pontuar_spoiler(contexto, achados, recomendacoes), PESO_SPOILER),
        (_pontuar_escopo(contexto, achados, recomendacoes), PESO_ESCOPO),
        (_pontuar_anonimizacao(contexto, achados, recomendacoes), PESO_ANONIMIZACAO),
        (_pontuar_narratividade(contexto, achados), PESO_NARRATIVIDADE),
    ]

    return DimensionScore(
        dimension=DIM_ENUNCIADO,
        score=limitar(media_ponderada(componentes)),
        # Alta, mas não plena: narratividade é heurística e o detector de
        # spoiler tem falsos positivos conhecidos em prosa formal.
        confidence=0.85,
        evaluator="deterministic",
        findings=achados,
        recommendations=recomendacoes,
    )
