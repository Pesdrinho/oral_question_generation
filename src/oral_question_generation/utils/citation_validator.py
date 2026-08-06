"""
Citation Validator — verificação determinística de citações jurídicas.

Resolve dois problemas críticos identificados na revisão com o advogado:

1. **Anti-alucinação**: confere se cada citação que aparece no
   `padrao_resposta` (art. X, Súmula N, Tema Y, Informativo Z, RE, REsp,
   ADI, ADPF, HC, MS, Lei N/AAAA) tem **substring correspondente** em
   ao menos um dos `content` retornados pelo RAG. Citação sem lastro =
   provável invenção.

2. **Anti-mistura**: detecta se a resposta cita conteúdo de mais de
   um documento-âncora distinto (compara `titulo_caso` das referências
   efetivamente usadas).

Importante: este validador **não bloqueia** o fluxo. Apenas registra
flags de inaceitabilidade para o revisor humano avaliar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..models.inaceitabilidade import (
    InaceitabilidadeCodigo,
    InaceitabilidadeColecao,
    Severidade,
)
from ..models.rag_references import ReferenciasRAGCollection
from .document_classifier import detectar_tipo_documento

# Padrões de citação jurídica.
# Cada padrão captura o "núcleo" da citação (ex.: 'art. 927', 'Súmula 473').
# A verificação é case-insensitive e tolerante a espaços/pontuação.
_PADROES_CITACAO: list[tuple[str, re.Pattern]] = [
    (
        "artigo",
        re.compile(
            r"\bart\.?\s*\d+[\-\w]*(?:\s*,?\s*(?:e\s+)?\d+[\-\w]*)*",
            re.IGNORECASE,
        ),
    ),
    (
        "sumula",
        re.compile(r"\bs[úu]mula(?:\s+vinculante)?\s+n?[ºo]?\.?\s*\d+", re.IGNORECASE),
    ),
    (
        "tema",
        re.compile(r"\btema\s+n?[ºo]?\.?\s*\d+", re.IGNORECASE),
    ),
    (
        "informativo",
        re.compile(r"\binformativo\s+n?[ºo]?\.?\s*\d+", re.IGNORECASE),
    ),
    (
        "recurso_extraordinario",
        re.compile(r"\bRE\s+n?[ºo]?\.?\s*[\d\.\-/]+", re.IGNORECASE),
    ),
    (
        "recurso_especial",
        re.compile(r"\bREsp\s+n?[ºo]?\.?\s*[\d\.\-/]+", re.IGNORECASE),
    ),
    (
        "agravo_recurso_especial",
        re.compile(r"\bAREsp\s+n?[ºo]?\.?\s*[\d\.\-/]+", re.IGNORECASE),
    ),
    (
        "adi_adc_adpf",
        re.compile(
            r"\b(?:ADI|ADIs|ADC|ADCs|ADPF|ADPFs|ADO|ADOs)\s+n?[ºo]?\.?\s*"
            r"[\d\.\-/]+(?:\s*,\s*[\d\.\-/]+)*",
            re.IGNORECASE,
        ),
    ),
    (
        "emenda_constitucional",
        re.compile(
            r"\b(?:EC|ECs|Emenda\s+Constitucional|Emendas\s+Constitucionais)\s+"
            r"n?[ºo]?\.?\s*\d+(?:\s*/\s*\d{2,4})?"
            r"(?:\s*,\s*\d+(?:\s*/\s*\d{2,4})?)*",
            re.IGNORECASE,
        ),
    ),
    (
        "adct",
        re.compile(r"\bADCT\b", re.IGNORECASE),
    ),
    (
        "resolucao",
        re.compile(
            r"\bResolu(?:ç|c)(?:ão|ao|ões|oes)(?:\s+do\s+CNJ)?"
            r"(?:\s+n?[ºo]?\.?\s*\d+(?:\s*/\s*\d{2,4})?)?",
            re.IGNORECASE,
        ),
    ),
    (
        "codigo",
        re.compile(
            r"\b(?:Código\s+Civil|Codigo\s+Civil|Código\s+de\s+Processo\s+Civil|"
            r"Codigo\s+de\s+Processo\s+Civil|Código\s+Penal|Codigo\s+Penal|"
            r"Código\s+Tributário\s+Nacional|Codigo\s+Tributario\s+Nacional|"
            r"CDC|CPC|CTN|CLT|CC)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "habeas_corpus",
        re.compile(r"\bHC\s+n?[ºo]?\.?\s*[\d\.\-/]+", re.IGNORECASE),
    ),
    (
        "mandado_seguranca",
        re.compile(r"\bMS\s+n?[ºo]?\.?\s*[\d\.\-/]+", re.IGNORECASE),
    ),
    (
        "lei_numerada",
        re.compile(
            r"\bLei\s+(?:Complementar\s+)?n?[ºo]?\.?\s*\d+(?:\.\d+)*(?:\s*/\s*\d{2,4})?",
            re.IGNORECASE,
        ),
    ),
    (
        "decreto_numerado",
        re.compile(
            r"\bDecreto(?:-Lei)?\s+n?[ºo]?\.?\s*\d+(?:\.\d+)*(?:\s*/\s*\d{2,4})?",
            re.IGNORECASE,
        ),
    ),
]


@dataclass
class CitacaoEncontrada:
    """Uma citação extraída do padrão de resposta."""

    tipo: str
    texto_original: str
    texto_normalizado: str  # versão sem espaços extras / pontuação para matching
    verificada: bool = False
    fonte_verificadora: str | None = None  # titulo_caso onde foi encontrada

    def como_dict(self) -> dict:
        return {
            "tipo": self.tipo,
            "texto": self.texto_original,
            "verificada": self.verificada,
            "fonte": self.fonte_verificadora,
        }


@dataclass
class ResultadoVerificacao:
    """Resultado completo da verificação de citações."""

    total_citacoes: int = 0
    verificadas: int = 0
    nao_verificadas: int = 0
    citacoes: list[CitacaoEncontrada] = field(default_factory=list)
    fontes_distintas_usadas: set[str] = field(default_factory=set)
    tipos_fontes_usadas: dict[str, str] = field(default_factory=dict)
    fontes_jurisprudenciais_usadas: set[str] = field(default_factory=set)

    @property
    def taxa_verificacao(self) -> float:
        if self.total_citacoes == 0:
            return 1.0
        return self.verificadas / self.total_citacoes

    @property
    def citacoes_nao_verificadas(self) -> list[CitacaoEncontrada]:
        return [c for c in self.citacoes if not c.verificada]

    @property
    def mistura_fontes(self) -> bool:
        return len(self.fontes_jurisprudenciais_usadas) > 1

    def como_dict(self) -> dict:
        return {
            "total_citacoes": self.total_citacoes,
            "verificadas": self.verificadas,
            "nao_verificadas": self.nao_verificadas,
            "taxa_verificacao": round(self.taxa_verificacao, 3),
            "fontes_distintas_usadas": sorted(self.fontes_distintas_usadas),
            "fontes_jurisprudenciais_usadas": sorted(self.fontes_jurisprudenciais_usadas),
            "tipos_fontes_usadas": self.tipos_fontes_usadas,
            "mistura_fontes": self.mistura_fontes,
            "citacoes": [c.como_dict() for c in self.citacoes],
        }


def _normalizar_citacao(texto: str) -> str:
    """Reduz a citação a uma forma comparável: lowercase, sem ponto/espaço extra."""
    return re.sub(r"[\s\.\-/º°]+", "", texto.lower())


def _normalizar_tipo_documento(tipo: str | None) -> str:
    """Normaliza o tipo de documento para a auditoria de mistura de fontes."""
    tipo_norm = (tipo or "desconhecido").lower()
    if "juris" in tipo_norm or "julg" in tipo_norm or "decis" in tipo_norm:
        return "jurisprudencia"
    if "lei" in tipo_norm or "norm" in tipo_norm or "legis" in tipo_norm:
        return "lei"
    if "doutrin" in tipo_norm:
        return "doutrina"
    return tipo_norm


def extrair_citacoes(texto: str) -> list[CitacaoEncontrada]:
    """Extrai todas as citações jurídicas reconhecíveis de um texto."""
    if not texto:
        return []

    encontradas: list[CitacaoEncontrada] = []
    vistos: set[str] = set()  # dedupe por forma normalizada

    for tipo, padrao in _PADROES_CITACAO:
        for match in padrao.finditer(texto):
            original = match.group().strip()
            normalizado = _normalizar_citacao(original)
            chave = f"{tipo}:{normalizado}"
            if chave in vistos:
                continue
            vistos.add(chave)
            encontradas.append(
                CitacaoEncontrada(
                    tipo=tipo,
                    texto_original=original,
                    texto_normalizado=normalizado,
                )
            )

    return encontradas


# Tipos de citação que uma consulta à legislação oficial pode lastrear. Os
# demais (súmula, REsp, tema repetitivo) são jurisprudência ou instrumentos que
# nem o Senado nem o Planalto indexam — para eles, só o RAG lastreia.
_TIPOS_LASTREAVEIS_POR_LEI = {
    "artigo",
    "lei_numerada",
    "decreto_numerado",
    "emenda_constitucional",
    "codigo",
}

# "Lei nº 9.868/1999" → (9868, 1999). Aceita as formas que `_PADROES_CITACAO`
# captura, inclusive sem o ano.
_RE_NUM_ANO = re.compile(r"(\d+(?:\.\d+)*)(?:\s*/\s*(\d{2,4}))?")

_RE_NUM_ARTIGO = re.compile(r"\bart\.?\s*0*(\d+)", re.IGNORECASE)


def _ano_completo(bruto: str) -> int:
    ano = int(bruto)
    if ano >= 100:
        return ano
    return 2000 + ano if ano < 40 else 1900 + ano


def _lastreada_por_lei_oficial(
    citacao: CitacaoEncontrada,
    legislacao: list[dict],
) -> str | None:
    """
    A citação corresponde a uma norma conferida em fonte oficial?

    Casamento **estrutural**, não por substring: o texto consolidado do art. 27
    da Lei 9.868/1999 começa em "Ao declarar a inconstitucionalidade" e nunca
    conteria a string "art. 27 da Lei 9.868/1999". Procurar a citação dentro do
    texto da própria norma jamais casaria.

    Limite conhecido: uma citação de artigo solta ("art. 27") é casada pelo
    número com qualquer norma verificada que tenha esse artigo. Se a resposta
    citar o art. 27 de duas leis e só uma tiver sido conferida, ambas passam.
    O erro é benigno para o que este gate mede — o artigo existe e foi lido de
    fonte oficial —, e a fonte que lastreou fica registrada na auditoria.

    Returns:
        O nome da norma que lastreia, ou None.
    """
    if citacao.tipo not in _TIPOS_LASTREAVEIS_POR_LEI:
        return None

    if citacao.tipo == "artigo":
        achado = _RE_NUM_ARTIGO.search(citacao.texto_original)
        if achado is None:
            return None
        numero_artigo = achado.group(1)
        for norma in legislacao:
            # Exigir `texto`: sem o dispositivo em mãos, sabemos que a norma
            # existe, mas não que o artigo citado existe dentro dela.
            if not norma.get("texto"):
                continue
            if str(norma.get("artigo") or "").lstrip("0") == numero_artigo:
                return str(norma.get("norma") or "")
        return None

    achado = _RE_NUM_ANO.search(citacao.texto_original)
    if achado is None:
        return None

    numero = int(achado.group(1).replace(".", ""))
    ano = _ano_completo(achado.group(2)) if achado.group(2) else None

    for norma in legislacao:
        if norma.get("numero") != numero:
            continue
        if ano is not None and norma.get("ano") != ano:
            continue
        return str(norma.get("norma") or "")
    return None


def verificar_citacoes(
    padrao_resposta: str,
    referencias_rag: ReferenciasRAGCollection,
    legislacao_verificada: list[dict] | None = None,
) -> ResultadoVerificacao:
    """
    Para cada citação no padrão de resposta, verifica se aparece em
    algum `conteudo_recuperado` das referências RAG. Marca a fonte
    (titulo_caso) onde foi encontrada.

    `legislacao_verificada` é a segunda via de lastro: normas conferidas nos
    Dados Abertos do Senado e no texto consolidado do Planalto. Uma lei lida na
    fonte oficial está tão lastreada quanto uma que apareceu num chunk do
    corpus — mais, na verdade —, e antes disso o pipeline buscava o texto da
    norma e depois reprovava a citação por "falta de lastro".

    O RAG é consultado primeiro: quando os dois lastreiam, o registro aponta o
    documento do corpus, que é o material de onde a questão de fato derivou.
    """
    resultado = ResultadoVerificacao()
    citacoes = extrair_citacoes(padrao_resposta or "")
    resultado.citacoes = citacoes
    resultado.total_citacoes = len(citacoes)

    if not citacoes:
        return resultado

    # Pré-normaliza os conteúdos do RAG por referência para matching rápido
    conteudos_normalizados: list[tuple[str, str, str]] = []  # (titulo, tipo, norm)
    for ref in referencias_rag.referencias:
        titulo = (ref.titulo_caso or ref.documento_nome or "documento_sem_titulo").strip()
        tipo_doc = _normalizar_tipo_documento(
            ref.tipo_documento
            or detectar_tipo_documento(
                titulo_caso=ref.titulo_caso or ref.documento_nome,
                secao_documento=ref.secao_documento,
                content=ref.conteudo_recuperado,
            )
        )
        normalizado = _normalizar_citacao(ref.conteudo_recuperado or "")
        conteudos_normalizados.append((titulo, tipo_doc, normalizado))

    for citacao in citacoes:
        for titulo, tipo_doc, conteudo_norm in conteudos_normalizados:
            if citacao.texto_normalizado and citacao.texto_normalizado in conteudo_norm:
                citacao.verificada = True
                citacao.fonte_verificadora = titulo
                resultado.fontes_distintas_usadas.add(titulo)
                resultado.tipos_fontes_usadas[titulo] = tipo_doc
                if tipo_doc == "jurisprudencia":
                    resultado.fontes_jurisprudenciais_usadas.add(titulo)
                break

        if not citacao.verificada and legislacao_verificada:
            norma = _lastreada_por_lei_oficial(citacao, legislacao_verificada)
            if norma:
                citacao.verificada = True
                citacao.fonte_verificadora = norma
                resultado.fontes_distintas_usadas.add(norma)
                # Registrada como "lei", nunca como jurisprudência: contá-la
                # entre as fontes jurisprudenciais faria `mixed_judgments`
                # acusar mistura de julgados por causa de uma lei.
                resultado.tipos_fontes_usadas[norma] = "lei"

        if citacao.verificada:
            resultado.verificadas += 1
        else:
            resultado.nao_verificadas += 1

    return resultado


def aplicar_flags_inaceitabilidade(
    resultado: ResultadoVerificacao,
    colecao: InaceitabilidadeColecao,
    documento_ancora_titulo: str | None = None,
) -> None:
    """
    Traduz o resultado da verificação em flags de inaceitabilidade.
    Adiciona à coleção passada (mutação intencional).

    Args:
        resultado: resultado da verificação de citações.
        colecao: coleção de flags (mutada).
        documento_ancora_titulo: se a estratégia da fonte única estiver ativa,
            passar aqui o titulo_caso do documento-âncora para checar se a
            resposta efetivamente o respeitou.
    """
    # Citações não verificadas → potencial alucinação
    for citacao in resultado.citacoes_nao_verificadas:
        colecao.adicionar(
            codigo=InaceitabilidadeCodigo.UNVERIFIED_CITATION,
            descricao=(
                f"Citação '{citacao.texto_original}' não foi encontrada em nenhum "
                f"documento recuperado pelo RAG. Verifique se é alucinação."
            ),
            evidencia=citacao.texto_original,
            severidade=Severidade.WARNING,
        )

    # Mistura de jurisprudências → viola fonte única. Leis/doutrina podem
    # complementar o documento-âncora sem contar como troca de julgado.
    if resultado.mistura_fontes:
        fontes_lista = sorted(resultado.fontes_jurisprudenciais_usadas)
        colecao.adicionar(
            codigo=InaceitabilidadeCodigo.MULTI_SOURCE_MIX,
            descricao=(
                f"A resposta cita conteúdo de {len(fontes_lista)} documentos "
                f"jurisprudenciais distintos. Princípio da fonte única violado."
            ),
            evidencia="; ".join(fontes_lista[:5]),
            severidade=Severidade.WARNING,
        )

    # Verifica se o documento-âncora foi respeitado (S1).
    # Só aplica a checagem se: (a) há âncora definido, (b) houve citações,
    # (c) ao menos uma foi verificada (caso contrário a flag não diz nada
    # além do que já foi sinalizado por UNVERIFIED_CITATION).
    if (
        documento_ancora_titulo
        and resultado.fontes_jurisprudenciais_usadas
        and resultado.verificadas > 0
    ):
        ancora_respeitada = documento_ancora_titulo in resultado.fontes_jurisprudenciais_usadas
        if not ancora_respeitada:
            fontes_efetivas = sorted(resultado.fontes_jurisprudenciais_usadas)
            colecao.adicionar(
                codigo=InaceitabilidadeCodigo.NO_ANCHOR_RESPECTED,
                descricao=(
                    f"O documento-âncora era '{documento_ancora_titulo}', mas as "
                    f"citações verificadas vieram de outras fontes: "
                    f"{', '.join(fontes_efetivas)}."
                ),
                evidencia=f"âncora='{documento_ancora_titulo}' | usado={fontes_efetivas}",
                severidade=Severidade.BLOQUEANTE,
            )


def validar_citacoes(
    padrao_resposta: str,
    referencias_rag: ReferenciasRAGCollection,
    colecao_inaceitabilidade: InaceitabilidadeColecao | None = None,
    documento_ancora_titulo: str | None = None,
    legislacao_verificada: list[dict] | None = None,
) -> tuple[ResultadoVerificacao, InaceitabilidadeColecao]:
    """
    Função de conveniência: roda verificação e já popula flags.

    Args:
        padrao_resposta: texto do padrão de resposta a verificar.
        referencias_rag: coleção de referências RAG capturadas.
        colecao_inaceitabilidade: coleção a popular (nova se None).
        documento_ancora_titulo: titulo_caso do documento-âncora (S1).
        legislacao_verificada: normas conferidas no Senado e no Planalto,
            usadas como segunda via de lastro para citação de lei.

    Returns:
        (resultado, coleção_de_flags). A coleção é a passada ou uma nova.
    """
    resultado = verificar_citacoes(padrao_resposta, referencias_rag, legislacao_verificada)
    if colecao_inaceitabilidade is None:
        colecao_inaceitabilidade = InaceitabilidadeColecao()
    aplicar_flags_inaceitabilidade(
        resultado,
        colecao_inaceitabilidade,
        documento_ancora_titulo=documento_ancora_titulo,
    )
    return resultado, colecao_inaceitabilidade
