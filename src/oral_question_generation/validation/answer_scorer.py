"""
Dimensão 5 — Padrão de resposta e quesitos (peso 10%).

Pergunta a que responde: *o padrão de resposta tem a forma que o corretor
espera, e os quesitos cobram só o que o material sustenta?*

As faixas de extensão vêm de `config/constants.py`, a fonte única fixada na
Fase 5. Antes dela havia quatro números conflitantes para a mesma coisa; pontuar
por qualquer um deles seria punir o gerador por regra que ele não recebeu.

A checagem de lastro dos quesitos repete a lógica de
`gerador_quesitos_llm._sanitizar_quesito_por_lastro`, mas com papel diferente:
lá ela **substitui** o quesito por uma versão conservadora, aqui ela **registra**
que a substituição foi necessária. Um quesito que exige artigo ausente do
material cobra do candidato algo que a própria banca não tem como corrigir.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ..config.constants import (
    NUMERO_QUESITOS_VARIAVEIS,
    PADRAO_RESPOSTA_MAX_PALAVRAS,
    PADRAO_RESPOSTA_MIN_PALAVRAS,
    PADRAO_RESPOSTA_POR_PERGUNTA_MAX_PALAVRAS,
    PADRAO_RESPOSTA_POR_PERGUNTA_MIN_PALAVRAS,
)
from ..models.crew_outputs import _CHECKLIST_RESPONSE_MARKERS, _META_DESCRIPTION_MARKERS
from ..models.quality_score import DimensionScore
from ..utils.citation_validator import extrair_citacoes
from .base import (
    DIM_RESPOSTA,
    ContextoAvaliacao,
    contar_palavras,
    dimensao_sem_sinal,
    limitar,
    media_ponderada,
    normalizar_para_lastro,
    pontuar_faixa,
)

PESO_EXTENSAO = 0.25
PESO_ESTRUTURA = 0.20
PESO_QUESITOS_FORMA = 0.25
PESO_QUESITOS_LASTRO = 0.30

CUSTO_POR_QUESITO_SEM_LASTRO = 60.0

_MARCADOR_RESPOSTA = re.compile(r"RESPOSTA\s+[ÀA]\s+PERGUNTA\s+(\d+)", re.IGNORECASE | re.UNICODE)
_MARCADOR_REFERENCIAS = re.compile(r"REFER[ÊE]NCIAS", re.IGNORECASE | re.UNICODE)


def _segmentar_respostas(padrao_resposta: str) -> list[str]:
    """
    Separa o padrão em uma seção por pergunta.

    Sem marcador, devolve o texto inteiro como bloco único — o que faz a
    checagem de equilíbrio entre respostas ser pulada em vez de acusar
    desequilíbrio inexistente.
    """
    marcadores = list(_MARCADOR_RESPOSTA.finditer(padrao_resposta or ""))
    if not marcadores:
        return [padrao_resposta or ""]

    secoes: list[str] = []
    for indice, match in enumerate(marcadores):
        inicio = match.end()
        fim = (
            marcadores[indice + 1].start()
            if indice + 1 < len(marcadores)
            else _fim_antes_das_referencias(padrao_resposta, inicio)
        )
        secoes.append(padrao_resposta[inicio:fim])
    return secoes


def _fim_antes_das_referencias(texto: str, inicio: int) -> int:
    """A lista de referências não conta como corpo da resposta."""
    match = _MARCADOR_REFERENCIAS.search(texto, inicio)
    return match.start() if match else len(texto)


def _pontuar_extensao(
    contexto: ContextoAvaliacao, achados: list[str], recomendacoes: list[str]
) -> float:
    total = contar_palavras(contexto.padrao_resposta)
    nota_total = pontuar_faixa(total, PADRAO_RESPOSTA_MIN_PALAVRAS, PADRAO_RESPOSTA_MAX_PALAVRAS)
    if nota_total < 100:
        achados.append(
            f"padrão de resposta com {total} palavras, fora da faixa "
            f"{PADRAO_RESPOSTA_MIN_PALAVRAS}-{PADRAO_RESPOSTA_MAX_PALAVRAS}"
        )
        recomendacoes.append(
            f"Ajustar o padrão de resposta para {PADRAO_RESPOSTA_MIN_PALAVRAS}-"
            f"{PADRAO_RESPOSTA_MAX_PALAVRAS} palavras no total."
        )

    secoes = _segmentar_respostas(contexto.padrao_resposta)
    if len(secoes) < 2:
        return nota_total

    notas_secoes = []
    for indice, secao in enumerate(secoes, 1):
        palavras = contar_palavras(secao)
        nota = pontuar_faixa(
            palavras,
            PADRAO_RESPOSTA_POR_PERGUNTA_MIN_PALAVRAS,
            PADRAO_RESPOSTA_POR_PERGUNTA_MAX_PALAVRAS,
        )
        notas_secoes.append(nota)
        if nota < 100:
            achados.append(
                f"resposta à pergunta {indice} com {palavras} palavras, fora da faixa "
                f"{PADRAO_RESPOSTA_POR_PERGUNTA_MIN_PALAVRAS}-"
                f"{PADRAO_RESPOSTA_POR_PERGUNTA_MAX_PALAVRAS}"
            )

    return (nota_total + sum(notas_secoes) / len(notas_secoes)) / 2


def _pontuar_estrutura(
    contexto: ContextoAvaliacao, achados: list[str], recomendacoes: list[str]
) -> float:
    texto = contexto.padrao_resposta
    nota = 100.0

    numeros = {int(m.group(1)) for m in _MARCADOR_RESPOSTA.finditer(texto)}
    esperados = set(range(1, len(contexto.perguntas) + 1)) or {1, 2}
    faltantes = sorted(esperados - numeros)
    if faltantes:
        nota -= 30.0 * len(faltantes)
        achados.append(
            "padrão de resposta sem seção 'RESPOSTA À PERGUNTA "
            f"{', '.join(str(n) for n in faltantes)}'"
        )
        recomendacoes.append("Separar explicitamente a resposta de cada pergunta.")

    if not _MARCADOR_REFERENCIAS.search(texto):
        nota -= 20.0
        achados.append("padrão de resposta sem seção REFERÊNCIAS")
        recomendacoes.append("Listar em REFERÊNCIAS as fontes efetivamente recuperadas.")

    texto_lower = texto.lower()
    metadescricoes = [m for m in _META_DESCRIPTION_MARKERS if m in texto_lower]
    if metadescricoes:
        nota -= 25.0
        achados.append(
            f"padrão de resposta comenta a busca em vez de responder: '{metadescricoes[0]}'"
        )

    inicio = texto_lower.strip()
    if any(inicio.startswith(m) for m in _CHECKLIST_RESPONSE_MARKERS):
        nota -= 50.0
        achados.append("padrão de resposta é a resposta ao checklist de validação, não o conteúdo")

    return limitar(nota)


def _dados_do_quesito(quesito: Any) -> dict[str, Any]:
    if hasattr(quesito, "model_dump"):
        return quesito.model_dump()
    if isinstance(quesito, dict):
        return quesito
    return {}


def _pontuar_forma_dos_quesitos(
    contexto: ContextoAvaliacao, achados: list[str], recomendacoes: list[str]
) -> float:
    quesitos = contexto.quesitos_especificos
    if len(quesitos) != NUMERO_QUESITOS_VARIAVEIS:
        achados.append(
            f"{len(quesitos)} quesito(s) específico(s) onde o contrato exige "
            f"{NUMERO_QUESITOS_VARIAVEIS}"
        )
        recomendacoes.append("Gerar exatamente um quesito específico por pergunta.")
        if not quesitos:
            return 0.0

    nota = 100.0
    for indice, quesito in enumerate(quesitos, 1):
        dados = _dados_do_quesito(quesito)
        if not (dados.get("quesito_variavel") or "").strip():
            nota -= 40.0
            achados.append(f"quesito {indice} sem descrição do que avalia")
            continue

        criterios = dados.get("criterios") or {}
        if hasattr(criterios, "model_dump"):
            criterios = criterios.model_dump()
        preenchidos = sum(1 for v in (criterios or {}).values() if (v or "").strip())
        if preenchidos < 3:
            nota -= 25.0
            achados.append(f"quesito {indice} com apenas {preenchidos} conceito(s) preenchido(s)")

    if len(quesitos) != NUMERO_QUESITOS_VARIAVEIS:
        nota -= 30.0

    return limitar(nota)


def _pontuar_lastro_dos_quesitos(
    contexto: ContextoAvaliacao, achados: list[str], recomendacoes: list[str]
) -> float:
    """
    Um quesito só pode cobrar o que o material fornecido sustenta.

    O lastro reúne tudo que existia no momento da geração: perguntas, enunciado,
    padrão de resposta e o conteúdo recuperado. Citação fora disso é exigência
    inventada pelo gerador de quesitos.
    """
    quesitos = contexto.quesitos_especificos
    if not quesitos:
        return 100.0

    lastro = normalizar_para_lastro(
        "\n".join(
            [
                contexto.texto_apoio,
                "\n".join(contexto.perguntas),
                contexto.padrao_resposta,
                contexto.documento_ancora_titulo or "",
                contexto.texto_recuperado,
            ]
        )
    )

    nota = 100.0
    for indice, quesito in enumerate(quesitos, 1):
        serializado = json.dumps(_dados_do_quesito(quesito), ensure_ascii=False, default=str)
        sem_lastro = [
            c.texto_original
            for c in extrair_citacoes(serializado)
            if c.texto_normalizado not in lastro
        ]
        if sem_lastro:
            nota -= CUSTO_POR_QUESITO_SEM_LASTRO
            achados.append(
                f"quesito {indice} exige fonte ausente do material: {', '.join(sem_lastro[:4])}"
            )
            recomendacoes.append(
                f"Reescrever o quesito {indice} limitando-o ao documento-base e ao padrão de resposta."
            )

    return limitar(nota)


def pontuar_resposta(contexto: ContextoAvaliacao) -> DimensionScore:
    """Nota do padrão de resposta e dos quesitos."""
    if not contexto.padrao_resposta.strip() and not contexto.quesitos_especificos:
        return dimensao_sem_sinal(DIM_RESPOSTA, "sem padrão de resposta e sem quesitos")

    achados: list[str] = []
    recomendacoes: list[str] = []

    componentes = [
        (_pontuar_extensao(contexto, achados, recomendacoes), PESO_EXTENSAO),
        (_pontuar_estrutura(contexto, achados, recomendacoes), PESO_ESTRUTURA),
        (_pontuar_forma_dos_quesitos(contexto, achados, recomendacoes), PESO_QUESITOS_FORMA),
        (_pontuar_lastro_dos_quesitos(contexto, achados, recomendacoes), PESO_QUESITOS_LASTRO),
    ]

    return DimensionScore(
        dimension=DIM_RESPOSTA,
        score=limitar(media_ponderada(componentes)),
        # Forma e contagem são objetivas; o que não se mede aqui é se a resposta
        # está juridicamente correta — isso fica com o juiz LLM na Fase 6.
        confidence=0.85,
        evaluator="deterministic",
        findings=achados,
        recommendations=recomendacoes,
    )
