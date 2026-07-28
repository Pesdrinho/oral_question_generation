"""
Constraints do enunciado, transcritas dos prompts.

As regras abaixo não são invenção do scorer: são as categorias C1–C4 de termos
proibidos escritas em `crews/question_crew/config/agents.yaml` (bloco "TERMOS
PROIBIDOS NO ENUNCIADO", linhas ~114-130) e os limites numéricos de
`crews/question_crew/config/tasks.yaml`.

Ficam aqui, e não espalhadas pelos scorers, por um motivo operacional: pontuar
por uma regra que o gerador nunca recebeu é injusto e produz calibração falsa.
Quem editar o prompt tem um único lugar para refletir a mudança — e os números
vêm de `config/constants.py`, que é a fonte única declarada na Fase 5.
"""

from __future__ import annotations

import re

from ..config.constants import (  # noqa: F401 — reexportados de propósito
    NUMERO_PERGUNTAS,
    PERGUNTA_MAX_PALAVRAS,
    PERGUNTA_MIN_PALAVRAS,
    TEXTO_APOIO_MAX_PALAVRAS,
    TEXTO_APOIO_MIN_PALAVRAS,
)

# CATEGORIA 1 — Consequências jurídicas.
C1_CONSEQUENCIAS = [
    "configura",
    "caracteriza",
    "tipifica",
    "incide",
    "responsabilidade objetiva",
    "responsabilidade subjetiva",
    "nulidade",
    "anulabilidade",
]

# CATEGORIA 2 — Conclusões e conectivos conclusivos.
C2_CONCLUSIVOS = [
    "portanto",
    "logo",
    "assim sendo",
    "dessa forma",
    "desse modo",
    "consequentemente",
    "aplica-se",
    "deve-se aplicar",
    "é cabível",
]

# CATEGORIA 3 — Referências legais específicas.
#
# Transcrita como regex porque a lista original mistura tokens ("art.", "§") com
# expressões ("nos termos"), e casar "art." como substring acusaria "arte" e
# "artigo" dentro de qualquer palavra.
C3_REFERENCIAS_LEGAIS = [
    r"\bart\.",
    r"\bartigos?\b",
    r"§",
    r"\bincisos?\b",
    r"\bal[íi]neas?\b",
    r"\bnos termos\b",
    r"\bconforme\b",
    r"\bsegundo o\b",
    r"\bde acordo com\b",
    r"\bprevisto em\b",
    r"\bdisposto no\b",
    r"\bs[úu]mula\b",
    r"\btema\s+\d",
    r"\btese\b",
    r"\bSTF\b",
    r"\bSTJ\b",
    r"\bTST\b",
    r"\bTSE\b",
    r"\bTRF\b",
    r"\bprecedentes?\b",
]

# CATEGORIA 4 — Indicações de solução.
C4_SOLUCAO = [
    "deve-se alegar",
    "o correto é",
    "a solução jurídica",
    "o remédio adequado",
    "a medida cabível",
    "conforme entendimento",
]

CATEGORIAS_PROIBIDAS: dict[str, list[str]] = {
    "C1 (consequência jurídica)": C1_CONSEQUENCIAS,
    "C2 (conectivo conclusivo)": C2_CONCLUSIVOS,
    "C3 (referência legal)": C3_REFERENCIAS_LEGAIS,
    "C4 (indicação de solução)": C4_SOLUCAO,
}

# Verbos de comando aceitos numa questão dissertativa oral. Uma pergunta sem
# comando e sem interrogação não é respondível em prova oral — é um enunciado
# solto que o candidato não sabe o que fazer com.
VERBOS_DE_COMANDO = [
    "analise",
    "apresente",
    "aponte",
    "avalie",
    "cite",
    "classifique",
    "compare",
    "conceitue",
    "delimite",
    "descreva",
    "diferencie",
    "discorra",
    "disserte",
    "distinga",
    "esclareça",
    "examine",
    "explique",
    "exponha",
    "fundamente",
    "identifique",
    "indique",
    "justifique",
    "responda",
]


def _compilar(termos: list[str], como_regex: bool) -> re.Pattern[str]:
    if como_regex:
        return re.compile("|".join(termos), re.IGNORECASE)
    return re.compile(r"\b(?:" + "|".join(re.escape(t) for t in termos) + r")\b", re.IGNORECASE)


_PADROES_CATEGORIA: dict[str, re.Pattern[str]] = {
    "C1 (consequência jurídica)": _compilar(C1_CONSEQUENCIAS, False),
    "C2 (conectivo conclusivo)": _compilar(C2_CONCLUSIVOS, False),
    "C3 (referência legal)": _compilar(C3_REFERENCIAS_LEGAIS, True),
    "C4 (indicação de solução)": _compilar(C4_SOLUCAO, False),
}

_PADRAO_COMANDO = _compilar(VERBOS_DE_COMANDO, False)


def encontrar_termos_proibidos(texto: str) -> list[tuple[str, str]]:
    """Devolve (categoria, termo) para cada violação de C1–C4 no texto."""
    achados: list[tuple[str, str]] = []
    vistos: set[tuple[str, str]] = set()

    for categoria, padrao in _PADROES_CATEGORIA.items():
        for match in padrao.finditer(texto or ""):
            chave = (categoria, match.group().lower())
            if chave in vistos:
                continue
            vistos.add(chave)
            achados.append((categoria, match.group()))

    return achados


def tem_comando(texto: str) -> bool:
    """A pergunta pede alguma coisa ao candidato?"""
    return bool(_PADRAO_COMANDO.search(texto or "")) or "?" in (texto or "")
