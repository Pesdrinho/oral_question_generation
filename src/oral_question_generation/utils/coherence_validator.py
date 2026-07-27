"""
Validador de Coerência entre Texto de Apoio e Padrão de Resposta.

Este módulo verifica se o padrão de resposta está coerente com o texto
de apoio, identificando desconexões que indicam problemas na geração.

O problema mais comum é quando a Answer Crew faz buscas genéricas
desconectadas do contexto, gerando respostas sobre temas diferentes.
"""

import re
from dataclasses import dataclass


@dataclass
class CoherenceValidationResult:
    """Resultado da validação de coerência."""

    is_coherent: bool
    overlap_score: float  # 0.0 a 1.0
    temas_apoio: list[str]
    temas_resposta: list[str]
    temas_comuns: list[str]
    temas_faltantes: list[str]
    sugestao: str = ""

    def to_dict(self) -> dict:
        return {
            "is_coherent": self.is_coherent,
            "overlap_score": round(self.overlap_score, 2),
            "temas_apoio": self.temas_apoio,
            "temas_resposta": self.temas_resposta,
            "temas_comuns": self.temas_comuns,
            "temas_faltantes": self.temas_faltantes,
            "sugestao": self.sugestao,
        }


# Termos e conceitos jurídicos para identificação de temas
TERMOS_JURIDICOS = {
    # Direito Constitucional
    "intervenção federal": ["intervenção", "interventor", "intervir"],
    "autonomia municipal": ["autonomia", "município", "municipal"],
    "competência legislativa": ["competência", "legislar", "legislativo"],
    "direitos fundamentais": ["direitos", "garantias", "fundamentais"],
    "federalismo": ["federação", "federativo", "entes federativos"],
    "controle constitucionalidade": ["constitucionalidade", "inconstitucional"],
    # Direito Administrativo
    "licitação": ["licitação", "licitar", "edital", "certame"],
    "improbidade administrativa": ["improbidade", "probidade"],
    "servidor público": ["servidor", "funcionalismo", "estatutário"],
    "ato administrativo": ["ato administrativo", "revogação", "anulação"],
    "poder de polícia": ["poder de polícia", "fiscalização"],
    # Direito Civil
    "responsabilidade civil": ["responsabilidade", "dano", "indenização"],
    "contrato": ["contrato", "contratual", "obrigação"],
    "propriedade": ["propriedade", "proprietário", "posse"],
    # Direito Penal
    "crime": ["crime", "delito", "infração penal"],
    "pena": ["pena", "sanção penal", "punição"],
    "culpabilidade": ["culpabilidade", "culpável", "dolo", "culpa"],
    # Áreas específicas
    "saúde pública": ["saúde", "sanitário", "hospital", "SUS"],
    "educação": ["educação", "ensino", "escola", "universidade"],
    "meio ambiente": ["ambiental", "ambiente", "ecológico"],
    "telecomunicações": ["telecomunicações", "antenas", "telefonia"],
    "tributário": ["tributo", "imposto", "taxa", "fiscal"],
}


def extrair_temas(texto: str) -> set[str]:
    """
    Extrai temas/conceitos jurídicos de um texto.

    Returns:
        Conjunto de temas identificados
    """
    if not texto:
        return set()

    texto_lower = texto.lower()
    temas_encontrados = set()

    for tema, variantes in TERMOS_JURIDICOS.items():
        for variante in variantes:
            if variante.lower() in texto_lower:
                temas_encontrados.add(tema)
                break

    return temas_encontrados


def extrair_substantivos_relevantes(texto: str) -> set[str]:
    """
    Extrai substantivos relevantes do texto para comparação.

    Usa uma abordagem simplificada sem NLP avançado.
    """
    if not texto:
        return set()

    # Palavras a ignorar
    stopwords = {
        "o",
        "a",
        "os",
        "as",
        "um",
        "uma",
        "de",
        "da",
        "do",
        "das",
        "dos",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "por",
        "para",
        "com",
        "sem",
        "que",
        "qual",
        "quais",
        "quando",
        "como",
        "onde",
        "porque",
        "se",
        "não",
        "sim",
        "muito",
        "pouco",
        "mais",
        "menos",
        "este",
        "esta",
        "esse",
        "essa",
        "aquele",
        "aquela",
        "ser",
        "estar",
        "ter",
        "haver",
        "fazer",
        "poder",
        "dever",
        "deve",
        "pode",
        "sendo",
        "tendo",
        "sido",
        "feito",
    }

    # Extrair palavras com 4+ caracteres
    palavras = re.findall(r"\b[a-záàâãéèêíìîóòôõúùûç]{4,}\b", texto.lower())

    # Filtrar stopwords
    return {p for p in palavras if p not in stopwords}


def validar_coerencia(
    texto_apoio: str, padrao_resposta: str, threshold: float = 0.3
) -> CoherenceValidationResult:
    """
    Valida se o padrão de resposta está coerente com o texto de apoio.

    Args:
        texto_apoio: Texto de apoio da questão
        padrao_resposta: Padrão de resposta gerado
        threshold: Percentual mínimo de overlap (padrão: 30%)

    Returns:
        CoherenceValidationResult com detalhes da validação
    """
    # Extrair temas de ambos os textos
    temas_apoio = extrair_temas(texto_apoio)
    temas_resposta = extrair_temas(padrao_resposta)

    # Se não encontrou temas em um dos textos, usar substantivos
    if not temas_apoio:
        palavras_apoio = extrair_substantivos_relevantes(texto_apoio)
        # Criar "temas" a partir das 10 palavras mais longas
        temas_apoio = set(sorted(palavras_apoio, key=len, reverse=True)[:10])

    if not temas_resposta:
        palavras_resposta = extrair_substantivos_relevantes(padrao_resposta)
        temas_resposta = set(sorted(palavras_resposta, key=len, reverse=True)[:10])

    # Calcular overlap
    temas_comuns = temas_apoio & temas_resposta
    temas_faltantes = temas_apoio - temas_resposta

    # Score de overlap
    if len(temas_apoio) > 0:
        overlap_score = len(temas_comuns) / len(temas_apoio)
    else:
        overlap_score = 0.0

    # Determinar se é coerente
    is_coherent = overlap_score >= threshold

    # Gerar sugestão se não coerente
    sugestao = ""
    if not is_coherent:
        if temas_faltantes:
            sugestao = (
                f"O padrão de resposta não menciona temas do texto de apoio: "
                f"{', '.join(list(temas_faltantes)[:5])}. "
                "Verifique se as buscas foram feitas com queries contextualizadas."
            )
        else:
            sugestao = (
                "O padrão de resposta parece desconectado do texto de apoio. "
                "Revise as buscas realizadas para garantir alinhamento temático."
            )

    return CoherenceValidationResult(
        is_coherent=is_coherent,
        overlap_score=overlap_score,
        temas_apoio=list(temas_apoio),
        temas_resposta=list(temas_resposta),
        temas_comuns=list(temas_comuns),
        temas_faltantes=list(temas_faltantes),
        sugestao=sugestao,
    )


def gerar_alerta_desconexao(validation_result: CoherenceValidationResult) -> str:
    """
    Gera mensagem de alerta formatada para desconexão.
    """
    if validation_result.is_coherent:
        return ""

    return f"""
═══════════════════════════════════════════════════════════════════════════════════
⚠️  ALERTA: POSSÍVEL DESCONEXÃO ENTRE TEXTO E RESPOSTA
═══════════════════════════════════════════════════════════════════════════════════

Score de coerência: {validation_result.overlap_score:.0%} (mínimo: 30%)

TEMAS DO TEXTO DE APOIO:
{", ".join(validation_result.temas_apoio[:5])}

TEMAS DA RESPOSTA:
{", ".join(validation_result.temas_resposta[:5])}

TEMAS EM COMUM:
{", ".join(validation_result.temas_comuns) or "Nenhum"}

TEMAS FALTANTES NA RESPOSTA:
{", ".join(validation_result.temas_faltantes[:5])}

SUGESTÃO: {validation_result.sugestao}

═══════════════════════════════════════════════════════════════════════════════════
"""
