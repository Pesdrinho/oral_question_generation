"""
Document Classifier — heurísticas puras para classificar documentos do RAG.

O banco vetorial real não expõe um campo `tipo` (lei/jurisprudencia/doutrina)
nem `disciplina`. Este módulo deriva essas informações a partir dos campos
que existem: `titulo_caso`, `secao_documento`, `source_file`, `area_direito`.

Funções são puras (sem side-effects). Podem ser chamadas em qualquer ponto
do flow sem risco.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Literal, Optional

TipoDocumento = Literal["jurisprudencia", "lei", "doutrina", "desconhecido"]


_PADROES_JURISPRUDENCIA = re.compile(
    r"\b(ADPF|ADI|ADC|ADO|RE|REsp|AREsp|HC|MS|MI|RHC|RMS|AgR|EDcl|"
    r"Súmula(?:\s+Vinculante)?|Tema\s+\d+|Informativo\s+\d+|"
    r"Infos?[_\s-]*\d+|"
    r"Repercuss[ãa]o\s+Geral|Recursos?\s+Repetitivos?)(?=\b|_)",
    re.IGNORECASE,
)

_PADROES_LEI = re.compile(
    r"\b(Lei\s+(Complementar\s+)?n?[ºo]?\.?\s*\d+|"
    r"Decreto(?:-Lei)?\s+n?[ºo]?\.?\s*\d+|"
    r"Constitui[çc][ãa]o\s+Federal|CF/?\d*|"
    r"C[óo]digo\s+(Civil|Penal|de\s+Processo|Tributário|Comercial|do\s+Consumidor|de\s+Defesa)|"
    r"CC/?\d*|CPC/?\d*|CP/?\d*|CTN|CDC|CLT|ECA|"
    r"Medida\s+Provis[óo]ria|MP\s+n?[ºo]?\.?\s*\d+)\b",
    re.IGNORECASE,
)


def detectar_tipo_documento(
    titulo_caso: Optional[str] = None,
    secao_documento: Optional[str] = None,
    content: Optional[str] = None,
) -> TipoDocumento:
    """
    Classifica um documento como jurisprudência, lei ou doutrina.

    Heurística por ordem de prioridade:
    1. Match em `titulo_caso` (mais confiável)
    2. Match em `secao_documento`
    3. Match nas primeiras 500 chars do `content` (fallback)

    Retorna 'desconhecido' se nada bater.
    """
    candidatos = [
        (titulo_caso or "").strip(),
        (secao_documento or "").strip(),
        (content or "")[:500],
    ]

    for texto in candidatos:
        if not texto:
            continue
        if _PADROES_JURISPRUDENCIA.search(texto):
            return "jurisprudencia"
        if _PADROES_LEI.search(texto):
            return "lei"

    return "desconhecido"


_PADRAO_ANO = re.compile(r"\b(19|20)\d{2}\b")


def extrair_ano_de_secao(secao_documento: Optional[str]) -> Optional[int]:
    """
    Extrai o primeiro ano (4 dígitos começando com 19/20) de `secao_documento`.

    Exemplo: 'DIREITO AGRÁRIO > 2023 > POLÍTICA AGRÍCOLA > ...' -> 2023.
    Retorna None se não encontrar.
    """
    if not secao_documento:
        return None
    match = _PADRAO_ANO.search(secao_documento)
    if not match:
        return None
    return int(match.group())


def identificador_ancora(metadata: Dict[str, Any]) -> str:
    """
    Retorna a chave canônica que identifica um 'documento' inteiro
    (não um chunk). Usada para agrupar chunks do mesmo documento e
    para filtrar buscas subsequentes pelo documento-âncora.

    Ordem de fallback:
    1. titulo_caso (preferido — identifica a decisão/norma)
    2. secao_documento (hierarquia completa)
    3. source_file ou source (arquivo .md inteiro)
    4. document_name (nome do arquivo, quando o caminho não veio nos metadados)
    """
    for campo in (
        "titulo_caso",
        "secao_documento",
        "source_file",
        "source",
        "document_name",
    ):
        valor = (metadata.get(campo) or "").strip()
        if valor:
            return valor

    return "documento_desconhecido"


def mesma_ancora(metadata_a: Dict[str, Any], metadata_b: Dict[str, Any]) -> bool:
    """Verifica se dois chunks pertencem ao mesmo documento-âncora."""
    return identificador_ancora(metadata_a) == identificador_ancora(metadata_b)
