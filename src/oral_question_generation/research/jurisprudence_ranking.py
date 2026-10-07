"""Ranking local de candidatos retornados pelo Jurisprudências.ai.

A API ordena a página por data, não por aderência jurídica. Este módulo usa
somente os dez registros já pagos na busca e escolhe o documento com melhor
combinação de tema, controvérsia, utilidade pedagógica, qualidade do
pronunciamento e atualidade.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from ..models.evidence import EvidenceItem

_STOPWORDS = frozenset(
    {
        "a",
        "ao",
        "aos",
        "as",
        "da",
        "das",
        "de",
        "do",
        "dos",
        "e",
        "em",
        "na",
        "nas",
        "no",
        "nos",
        "o",
        "os",
        "para",
        "por",
        "um",
        "uma",
    }
)

_SINAIS_PEDAGOGICOS = (
    "caso concreto",
    "controversia",
    "fundamento",
    "hipotese",
    "limite",
    "requisito",
    "situacao",
    "tese",
)

_SINAIS_MERITO = (
    "analise do merito",
    "constitucionalidade",
    "julgado o merito",
    "merito",
    "procedente",
    "provido",
    "tese",
)

_SINAIS_PROCESSUAIS = (
    "ausencia de impugnacao",
    "intempestividade",
    "nao conhecido",
    "obice processual",
    "sumula 7",
)

_DISCIPLINAS_TRABALHISTAS = frozenset({"direito do trabalho", "direito processual do trabalho"})

_SINAIS_CONSTITUCIONAIS = (
    "controle de constitucionalidade",
    "constitucionalidade",
    "inconstitucionalidade",
    "omissao legislativa",
    "poder constituinte",
    "clausula petrea",
    "separacao de poderes",
    "direito fundamental",
    "direitos fundamentais",
    "competencia federativa",
    "federalismo",
    "imunidade tributaria",
    "teto remuneratorio",
    "nepotismo",
)

_SINAIS_LEI_FEDERAL = (
    "codigo civil",
    "codigo de processo civil",
    "codigo penal",
    "codigo de processo penal",
    "codigo tributario nacional",
    "cpc",
    "cpp",
    "ctn",
    "lei federal",
    "lei de improbidade",
    "lei de licitacoes",
)

_SINAIS_INFRACONSTITUCIONAIS_MISTOS = (
    "icms",
    "iss",
    "ipi",
    "iptu",
    "prescricao",
    "decadencia",
    "responsabilidade tributaria",
)

_SINAIS_TRABALHISTAS = (
    "vinculo empregaticio",
    "subordinacao",
    "jornada",
    "salario",
    "verbas rescisorias",
    "reclamacao trabalhista",
    "recurso de revista",
    "execucao trabalhista",
)


def _normalizar(texto: str) -> str:
    sem_acentos = "".join(
        caractere
        for caractere in unicodedata.normalize("NFKD", texto or "")
        if not unicodedata.combining(caractere)
    )
    return re.sub(r"\s+", " ", sem_acentos.lower()).strip()


def _tokens(texto: str) -> list[str]:
    return [
        token
        for token in re.findall(r"[a-z0-9]+", _normalizar(texto))
        if len(token) > 2 and token not in _STOPWORDS
    ]


def _frases_exatas(consulta: str) -> list[str]:
    return [_normalizar(frase) for frase in re.findall(r'"([^"]+)"', consulta)]


def planejar_consultas(consulta: str) -> list[str]:
    """Monta no máximo uma alternativa específica para uma query excessiva.

    Termos justapostos no Jurisprudências.ai são conjuntivos. Quando o modelo
    devolve mais de dois qualificadores além da expressão entre aspas, a busca
    pode exigir que todos apareçam no mesmo documento e retornar zero. O plano
    preserva a expressão técnica literal e os dois primeiros discriminadores;
    consultas já enxutas ou sem expressão central não são alargadas.
    """
    original = " ".join((consulta or "").split()).strip()
    if not original:
        return []

    correspondencia = re.search(r'"[^"]+"', original)
    if correspondencia is None:
        return [original]

    expressao = correspondencia.group(0)
    restante = original[: correspondencia.start()] + " " + original[correspondencia.end() :]
    qualificadores = re.findall(r"[\wÀ-ÖØ-öø-ÿ-]+", restante, flags=re.UNICODE)
    if len(qualificadores) <= 2:
        return [original]

    relaxada = " ".join((expressao, *qualificadores[:2]))
    return [original, relaxada] if relaxada != original else [original]


@dataclass(frozen=True)
class RoteamentoTribunal:
    """Decisão explicável sobre a corte adequada para a controvérsia."""

    primario: str
    fallback: str | None
    scores: dict[str, int]
    confianca: str
    criterios: tuple[str, ...]

    def para_debug(self) -> dict[str, object]:
        return {
            "tribunal_primario": self.primario.upper(),
            "tribunal_fallback": self.fallback.upper() if self.fallback else None,
            "scores": self.scores,
            "confianca": self.confianca,
            "criterios": list(self.criterios),
        }


def _tem_classe(texto: str, classes: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{classe}\b", texto) for classe in classes)


def _contem(texto: str, sinais: tuple[str, ...]) -> bool:
    return any(sinal in texto for sinal in sinais)


def rotear_tribunais(discipline: str, consulta: str) -> RoteamentoTribunal:
    """Pontua competência constitucional, federal e trabalhista.

    Classes processuais e o parâmetro normativo pesam mais que a disciplina.
    Uma segunda corte só é indicada quando os dois eixos têm pontuação positiva
    e a diferença entre eles é menor que três pontos.
    """
    materia = _normalizar(discipline)
    texto = _normalizar(consulta)
    frases_centrais = _frases_exatas(consulta)
    scores = {"STF": 0, "STJ": 0, "TST": 0}
    criterios: list[str] = []

    if _tem_classe(texto, ("adi", "adc", "adpf", "ado")) or re.search(
        r"\b(?:re|are|mi)\s+(?:n\.?\s*)?\d", texto
    ):
        scores["STF"] += 6
        criterios.append("classe processual do STF")
    if _tem_classe(texto, ("resp", "aresp", "eresp")):
        scores["STJ"] += 6
        criterios.append("classe processual do STJ")
    if _tem_classe(texto, ("rr", "airr", "ag-rr")):
        scores["TST"] += 6
        criterios.append("classe processual do TST")

    if any(_contem(frase, _SINAIS_CONSTITUCIONAIS) for frase in frases_centrais):
        scores["STF"] += 7
        criterios.append("expressão central constitucional")
    elif _contem(texto, _SINAIS_CONSTITUCIONAIS):
        scores["STF"] += 4
        criterios.append("parâmetro constitucional direto")

    if "repercussao geral" in texto:
        scores["STF"] += 3
        criterios.append("precedente de repercussão geral")
    if _contem(texto, _SINAIS_LEI_FEDERAL):
        scores["STJ"] += 4
        criterios.append("interpretação de lei federal")
    if _contem(texto, ("recurso repetitivo", "tema repetitivo", "iac", "divergencia")):
        scores["STJ"] += 3
        criterios.append("precedente qualificado do STJ")
    if _contem(texto, _SINAIS_INFRACONSTITUCIONAIS_MISTOS):
        scores["STJ"] += 3
        criterios.append("eixo infraconstitucional da controvérsia")
    if _contem(texto, _SINAIS_TRABALHISTAS):
        scores["TST"] += 4
        criterios.append("matéria trabalhista especializada")

    if materia == "direito constitucional":
        scores["STF"] += 2
        criterios.append("prior da disciplina constitucional")
    elif materia in _DISCIPLINAS_TRABALHISTAS:
        scores["TST"] += 2
        criterios.append("prior da disciplina trabalhista")
    else:
        scores["STJ"] += 2
        criterios.append("prior infraconstitucional da disciplina")

    desempate = (
        "TST"
        if materia in _DISCIPLINAS_TRABALHISTAS
        else "STF"
        if materia == "direito constitucional"
        else "STJ"
    )
    ordem = sorted(
        scores,
        key=lambda corte: (scores[corte], corte == desempate),
        reverse=True,
    )
    primario, secundario = ordem[:2]
    diferenca = scores[primario] - scores[secundario]
    fallback = secundario.lower() if scores[secundario] > 0 and diferenca < 3 else None
    confianca = (
        "alta"
        if scores[primario] >= 5 and diferenca >= 3
        else "baixa"
        if diferenca == 0
        else "média"
    )
    return RoteamentoTribunal(
        primario=primario.lower(),
        fallback=fallback,
        scores=scores,
        confianca=confianca,
        criterios=tuple(criterios),
    )


def selecionar_tribunal(discipline: str, consulta: str = "") -> str:
    """Compatibilidade: devolve apenas a corte primária da rota calculada."""
    return rotear_tribunais(discipline, consulta).primario


def planejar_tentativas(
    consultas: list[str],
    rota: RoteamentoTribunal,
    *,
    limite: int = 2,
) -> list[tuple[str, str]]:
    """Combina fallback de query e corte sem exceder a cota configurada."""
    if not consultas or limite <= 0:
        return []
    tentativas = [(rota.primario, consultas[0])]
    if len(consultas) > 1:
        tentativas.append((rota.primario, consultas[1]))
    elif rota.fallback:
        tentativas.append((rota.fallback, consultas[0]))
    return tentativas[:limite]


@dataclass(frozen=True)
class CandidatoRanqueado:
    """Resultado auditável da pontuação de um candidato."""

    item: EvidenceItem
    score: float
    criterios: dict[str, float] = field(default_factory=dict)
    penalidades: tuple[str, ...] = ()


def _pontuar_atualidade(item: EvidenceItem) -> float:
    data_referencia = item.publication_date or item.decision_date
    if data_referencia is None:
        return 0.0
    anos = max(0.0, (date.today() - data_referencia).days / 365.25)
    if anos <= 3:
        return 10.0
    if anos <= 8:
        return 7.0
    if anos <= 15:
        return 4.0
    return 2.0


def _pontuar_qualidade(item: EvidenceItem, texto: str) -> float:
    identificacao = _normalizar(
        " ".join((item.title, item.judging_body or "", str(item.metadata.get("process_type", ""))))
    )
    colegiado = any(sinal in identificacao for sinal in ("turma", "secao", "plenario", "corte"))
    qualificado = any(
        sinal in identificacao or sinal in texto
        for sinal in ("repetitivo", "repercussao geral", "iac", "irdr", "divergencia")
    )
    merito = any(sinal in texto for sinal in _SINAIS_MERITO)
    return min(
        10.0, (4.0 if colegiado else 0.0) + (4.0 if qualificado else 0.0) + (2.0 if merito else 0.0)
    )


def ranquear_candidatos(
    candidatos: list[EvidenceItem],
    consulta: str,
) -> list[CandidatoRanqueado]:
    """Filtra candidatos sem lastro e ordena os demais por utilidade jurídica."""
    termos = list(dict.fromkeys(_tokens(consulta)))
    frases = _frases_exatas(consulta)
    termos_controversia = termos[max(1, len(termos) // 2) :] if termos else []
    documentos = [_normalizar(item.full_text) for item in candidatos]

    frequencia = {
        termo: sum(1 for documento in documentos if termo in documento) for termo in termos
    }
    pesos = {
        termo: 1.0 + math.log((len(documentos) + 1) / (frequencia[termo] + 1)) for termo in termos
    }

    resultados: list[CandidatoRanqueado] = []
    for item, texto in zip(candidatos, documentos, strict=True):
        if not texto or not (item.process_number or item.official_url):
            continue

        peso_total = sum(pesos.values()) or 1.0
        peso_presente = sum(peso for termo, peso in pesos.items() if termo in texto)
        if termos and peso_presente == 0:
            continue
        bonus_frase = 8.0 if frases and any(frase in texto for frase in frases) else 0.0
        aderencia = min(35.0, 27.0 * peso_presente / peso_total + bonus_frase)

        if termos_controversia:
            cobertura_controversia = sum(
                1 for termo in termos_controversia if termo in texto
            ) / len(termos_controversia)
        else:
            cobertura_controversia = 0.0
        controversia = 25.0 * cobertura_controversia

        palavras = len(texto.split())
        sinais_pedagogicos = sum(sinal in texto for sinal in _SINAIS_PEDAGOGICOS)
        pedagogico = min(20.0, min(10.0, palavras / 20.0) + 2.0 * sinais_pedagogicos)
        qualidade = _pontuar_qualidade(item, texto)
        atualidade = _pontuar_atualidade(item)

        penalidades: list[str] = []
        desconto = 0.0
        if any(sinal in texto for sinal in _SINAIS_PROCESSUAIS):
            desconto += 20.0
            penalidades.append("pronunciamento predominantemente processual")
        if palavras < 20:
            desconto += 10.0
            penalidades.append("trecho sem contexto suficiente")

        criterios = {
            "aderencia_tematica": round(aderencia, 2),
            "ponto_controvertido": round(controversia, 2),
            "potencial_pedagogico": round(pedagogico, 2),
            "qualidade_pronunciamento": round(qualidade, 2),
            "atualidade": round(atualidade, 2),
        }
        score = max(0.0, sum(criterios.values()) - desconto)
        resultados.append(
            CandidatoRanqueado(
                item=item,
                score=round(score, 2),
                criterios=criterios,
                penalidades=tuple(penalidades),
            )
        )

    return sorted(
        resultados,
        key=lambda candidato: (
            candidato.score,
            candidato.item.publication_date or candidato.item.decision_date or date.min,
            candidato.item.palavras,
        ),
        reverse=True,
    )
