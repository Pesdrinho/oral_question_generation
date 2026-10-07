"""
Document Classifier — identificação e classificação de documentos do RAG.

A tabela viva do banco vetorial (`documents`, lida pela RPC `match_legal_documents`)
expõe: `area`, `disciplina`, `tipo`, `document_name`, `source`, `referencia`,
`chunk_id`, `chunk_index`. Os campos `titulo_caso`, `secao_documento`,
`source_file` e `referencia_caso` pertencem à tabela `legal_documents`, que a
busca não consulta — continuam aceitos aqui só por compatibilidade.

Três correções sustentam este módulo:

- `tipo` existe e vem preenchido (jurisprudencia/lei/doutrina), mas não é
  tratado como prova: uma identidade normativa explícita prevalece sobre uma
  tag divergente.
- `referencia` identifica o julgado ou a norma ('REsp 1.071.741',
  'Lei nº 11.340/2006') e tem granularidade quase por item. `document_name` é
  um relatório de extração que reúne dezenas de julgados — ancorar por ele
  deixava passar precedentes sem relação entre si.

Funções são puras (sem side-effects).
"""

from __future__ import annotations

import re
from typing import Any, Literal

TipoDocumento = Literal["jurisprudencia", "lei", "doutrina", "desconhecido"]

_TIPOS_VALIDOS: frozenset[str] = frozenset({"jurisprudencia", "lei", "doutrina"})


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
    r"Constitui[çc][ãa]o\s+(?:Federal|da\s+República\s+Federativa\s+do\s+Brasil)|CF/?\d*|"
    r"C[óo]digo\s+(Civil|Penal|de\s+Processo|Tributário|Comercial|do\s+Consumidor|de\s+Defesa)|"
    r"CC/?\d*|CPC/?\d*|CP/?\d*|CTN|CDC|CLT|ECA|"
    r"Medida\s+Provis[óo]ria|MP\s+n?[ºo]?\.?\s*\d+)\b",
    re.IGNORECASE,
)

_PADROES_CONTAINER_JURISPRUDENCIAL = re.compile(
    r"relat[oó]?rio|infos?[_\s-]*\d+",
    re.IGNORECASE,
)


def normalizar_tipo(valor: Any) -> TipoDocumento | None:
    """Devolve o `tipo` do metadado quando reconhecível, senão None."""
    if not isinstance(valor, str):
        return None
    normalizado = valor.strip().lower()
    return normalizado if normalizado in _TIPOS_VALIDOS else None  # type: ignore[return-value]


def detectar_tipo_documento(
    titulo_caso: str | None = None,
    secao_documento: str | None = None,
    content: str | None = None,
    tipo_metadata: str | None = None,
) -> TipoDocumento:
    """
    Classifica um documento como jurisprudência, lei ou doutrina.

    Ordem de prioridade:
    1. identidade explícita em `titulo_caso` ou `secao_documento`;
    2. `tipo_metadata`, quando não contradiz identidade reconhecível;
    3. match nas primeiras 500 chars do `content`.

    A heurística por regex não distingue doutrina: ela só reconhece marcas de
    jurisprudência e de lei. O campo do banco continua sendo o único que
    identifica doutrina de forma confiável, mas não pode transformar uma
    Constituição ou lei nominalmente identificada em jurisprudência.

    Retorna 'desconhecido' se nada bater.
    """
    do_banco = normalizar_tipo(tipo_metadata)
    identity_candidates = [
        (titulo_caso or "").strip(),
        (secao_documento or "").strip(),
    ]
    for texto in identity_candidates:
        if not texto:
            continue
        law_match = _PADROES_LEI.search(texto)
        judgment_match = _PADROES_JURISPRUDENCIA.search(texto)
        if law_match and (not judgment_match or law_match.start() <= judgment_match.start()):
            return "lei"
        if judgment_match:
            # Extraction reports mix judgments, doctrine, and statutes. Their
            # container name does not prove that every chunk is a judgment.
            if do_banco == "doutrina" and _PADROES_CONTAINER_JURISPRUDENCIAL.search(texto):
                continue
            return "jurisprudencia"

    if do_banco:
        return do_banco

    content_excerpt = (content or "")[:500]
    if _PADROES_JURISPRUDENCIA.search(content_excerpt):
        return "jurisprudencia"
    if _PADROES_LEI.search(content_excerpt):
        return "lei"

    return "desconhecido"


_PADRAO_ANO = re.compile(r"\b(19|20)\d{2}\b")


def extrair_ano_de_secao(secao_documento: str | None) -> int | None:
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


def identificador_ancora(metadata: dict[str, Any]) -> str:
    """
    Retorna a chave canônica que identifica a fonte de um chunk.

    Usada para agrupar chunks da mesma fonte e para filtrar buscas
    subsequentes pelo documento-âncora — é ela que dá sentido à regra de
    fonte única.

    Ordem de fallback, da granularidade mais fina para a mais grossa:

    1. `referencia` — o julgado ou a norma ('REsp 1.071.741',
       'Lei nº 11.340/2006'). Presente em ~88% dos chunks.
    2. `titulo_caso` — equivalente na tabela legada.
    3. `secao_documento` — hierarquia dentro do documento.
    4. `document_name` — o arquivo de origem.
    5. `source_file` / `source` — o caminho completo do arquivo.

    `source` vinha antes de `document_name` e, como é o caminho absoluto do
    `.md`, vencia sempre: a âncora acabava sendo um relatório de extração
    inteiro, com dezenas de julgados sem relação passando pelo mesmo filtro.
    """
    for campo in (
        "referencia",
        "titulo_caso",
        "secao_documento",
        "document_name",
        "source_file",
        "source",
    ):
        valor = (metadata.get(campo) or "").strip()
        if valor:
            return valor

    return "documento_desconhecido"


def mesma_ancora(metadata_a: dict[str, Any], metadata_b: dict[str, Any]) -> bool:
    """Verifica se dois chunks pertencem ao mesmo documento-âncora."""
    return identificador_ancora(metadata_a) == identificador_ancora(metadata_b)
