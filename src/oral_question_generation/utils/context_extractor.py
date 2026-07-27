"""
Extrator de Contexto Jurídico.

Este módulo extrai temas, palavras-chave e institutos jurídicos
do texto de apoio para contextualizar as buscas da Answer Crew.

O objetivo é garantir que as buscas sejam feitas com termos
relacionados ao caso específico, não buscas genéricas.
"""

import re
from dataclasses import dataclass, field


@dataclass
class ContextoExtraido:
    """Contexto extraído do texto de apoio."""

    temas_principais: list[str] = field(default_factory=list)
    palavras_chave: list[str] = field(default_factory=list)
    institutos_juridicos: list[str] = field(default_factory=list)
    entidades_mencionadas: list[str] = field(default_factory=list)
    query_sugerida_rag: str = ""
    query_sugerida_web: str = ""

    def to_dict(self) -> dict:
        return {
            "temas_principais": self.temas_principais,
            "palavras_chave": self.palavras_chave,
            "institutos_juridicos": self.institutos_juridicos,
            "entidades_mencionadas": self.entidades_mencionadas,
            "query_sugerida_rag": self.query_sugerida_rag,
            "query_sugerida_web": self.query_sugerida_web,
        }


# Dicionário de institutos jurídicos por área
INSTITUTOS_POR_AREA = {
    "Direito Constitucional": [
        "intervenção federal",
        "intervenção estadual",
        "autonomia municipal",
        "federalismo",
        "competência legislativa",
        "direitos fundamentais",
        "controle de constitucionalidade",
        "ação direta",
        "mandado de segurança",
        "habeas corpus",
        "habeas data",
        "ação popular",
        "princípio da legalidade",
        "princípio da proporcionalidade",
        "princípio da razoabilidade",
        "separação de poderes",
        "cláusulas pétreas",
        "emenda constitucional",
        "poder constituinte",
        "direito adquirido",
        "ato jurídico perfeito",
        "coisa julgada",
        "devido processo legal",
        "contraditório",
        "ampla defesa",
    ],
    "Direito Administrativo": [
        "ato administrativo",
        "poder de polícia",
        "serviço público",
        "licitação",
        "contrato administrativo",
        "responsabilidade civil do estado",
        "desapropriação",
        "servidor público",
        "concurso público",
        "improbidade administrativa",
        "processo administrativo disciplinar",
        "princípio da legalidade",
        "princípio da impessoalidade",
        "princípio da moralidade",
        "princípio da publicidade",
        "princípio da eficiência",
        "autarquia",
        "fundação pública",
        "empresa pública",
        "sociedade de economia mista",
        "agência reguladora",
    ],
    "Direito Civil": [
        "responsabilidade civil",
        "dano moral",
        "dano material",
        "obrigação",
        "contrato",
        "propriedade",
        "posse",
        "usucapião",
        "prescrição",
        "decadência",
        "personalidade",
        "capacidade",
        "pessoa jurídica",
        "domicílio",
        "bens",
        "fato jurídico",
        "negócio jurídico",
        "ato ilícito",
        "abuso de direito",
    ],
    "Direito Penal": [
        "crime",
        "delito",
        "contravenção",
        "tipicidade",
        "antijuridicidade",
        "culpabilidade",
        "dolo",
        "culpa",
        "tentativa",
        "consumação",
        "autoria",
        "participação",
        "concurso de crimes",
        "prescrição penal",
        "excludente de ilicitude",
        "legítima defesa",
        "estado de necessidade",
        "erro de tipo",
        "erro de proibição",
        "inimputabilidade",
    ],
    "Direito Processual Civil": [
        "jurisdição",
        "competência",
        "ação",
        "processo",
        "procedimento",
        "petição inicial",
        "contestação",
        "réplica",
        "sentença",
        "recurso",
        "apelação",
        "agravo",
        "embargos",
        "tutela provisória",
        "tutela de urgência",
        "tutela de evidência",
        "coisa julgada",
        "execução",
        "cumprimento de sentença",
    ],
    "Direito do Trabalho": [
        "contrato de trabalho",
        "relação de emprego",
        "empregador",
        "empregado",
        "jornada de trabalho",
        "férias",
        "décimo terceiro",
        "FGTS",
        "rescisão contratual",
        "aviso prévio",
        "estabilidade",
        "acidente de trabalho",
        "insalubridade",
        "periculosidade",
        "assédio moral",
        "dano existencial",
    ],
    "Direito Tributário": [
        "tributo",
        "imposto",
        "taxa",
        "contribuição",
        "competência tributária",
        "imunidade",
        "isenção",
        "obrigação tributária",
        "crédito tributário",
        "lançamento",
        "decadência tributária",
        "prescrição tributária",
        "responsabilidade tributária",
        "substituição tributária",
    ],
}

# Palavras-chave comuns em textos jurídicos que indicam temas
PALAVRAS_CHAVE_JURIDICAS = [
    # Entidades
    "município",
    "estado",
    "união",
    "prefeitura",
    "governo",
    "tribunal",
    "juiz",
    "promotor",
    "advogado",
    "defensor",
    "servidor",
    "funcionário",
    "empresa",
    "sociedade",
    # Ações/Situações
    "decisão judicial",
    "sentença",
    "acórdão",
    "liminar",
    "recurso",
    "ação",
    "processo",
    "procedimento",
    "fiscalização",
    "auditoria",
    "investigação",
    "contrato",
    "licitação",
    "concurso",
    # Áreas específicas
    "saúde",
    "educação",
    "segurança",
    "transporte",
    "meio ambiente",
    "consumidor",
    "trabalho",
    "previdência",
    "tributário",
    "eleitoral",
    "administrativo",
    # Situações problemáticas
    "descumprimento",
    "inadimplência",
    "omissão",
    "ilegalidade",
    "inconstitucionalidade",
    "abuso",
    "fraude",
    "corrupção",
    "crise",
    "emergência",
    "calamidade",
    "colapso",
]


def extrair_contexto_juridico(
    texto_apoio: str, perguntas: list[str], disciplina: str = ""
) -> ContextoExtraido:
    """
    Extrai contexto jurídico do texto de apoio e perguntas.

    Args:
        texto_apoio: Texto de apoio da questão
        perguntas: Lista de perguntas da questão
        disciplina: Disciplina jurídica (opcional, para priorizar institutos)

    Returns:
        ContextoExtraido com temas, palavras-chave e queries sugeridas
    """
    contexto = ContextoExtraido()

    # Combinar texto de apoio e perguntas para análise
    texto_completo = texto_apoio + " " + " ".join(perguntas)
    texto_lower = texto_completo.lower()

    # Extrair institutos jurídicos mencionados
    contexto.institutos_juridicos = _extrair_institutos(texto_lower, disciplina)

    # Extrair palavras-chave
    contexto.palavras_chave = _extrair_palavras_chave(texto_lower)

    # Extrair entidades (nomes próprios, órgãos)
    contexto.entidades_mencionadas = _extrair_entidades(texto_completo)

    # Identificar temas principais
    contexto.temas_principais = _identificar_temas(
        texto_lower, contexto.institutos_juridicos, contexto.palavras_chave, disciplina
    )

    # Gerar queries sugeridas
    contexto.query_sugerida_rag = _gerar_query_rag(contexto, disciplina)
    contexto.query_sugerida_web = _gerar_query_web(contexto, disciplina)

    return contexto


def _extrair_institutos(texto: str, disciplina: str) -> list[str]:
    """Extrai institutos jurídicos mencionados no texto."""
    institutos_encontrados = []

    # Priorizar institutos da disciplina específica
    areas_busca = [disciplina] if disciplina in INSTITUTOS_POR_AREA else []
    areas_busca.extend([a for a in INSTITUTOS_POR_AREA if a != disciplina])

    for area in areas_busca:
        for instituto in INSTITUTOS_POR_AREA.get(area, []):
            if instituto.lower() in texto:
                institutos_encontrados.append(instituto)

    # Limitar a 5 institutos mais relevantes
    return institutos_encontrados[:5]


def _extrair_palavras_chave(texto: str) -> list[str]:
    """Extrai palavras-chave relevantes do texto."""
    palavras_encontradas = []

    for palavra in PALAVRAS_CHAVE_JURIDICAS:
        if palavra.lower() in texto:
            palavras_encontradas.append(palavra)

    # Limitar a 8 palavras-chave
    return palavras_encontradas[:8]


def _extrair_entidades(texto: str) -> list[str]:
    """Extrai entidades (nomes próprios, órgãos) do texto."""
    entidades = []

    # Buscar padrões de nomes próprios
    padroes = [
        r"(?:Município|Estado|Cidade|Vila|União)\s+(?:de\s+)?([A-Z][a-záàâãéèêíìîóòôõúùû]+(?:\s+[A-Z][a-záàâãéèêíìîóòôõúùû]+)*)",
        r"(?:Prefeito|Governador|Secretário|Ministro)\s+([A-Z][a-záàâãéèêíìîóòôõúùû]+(?:\s+[A-Z][a-záàâãéèêíìîóòôõúùû]+)*)",
        r"(?:Hospital|Escola|Universidade|Instituto)\s+([A-Z][a-záàâãéèêíìîóòôõúùû]+(?:\s+[A-Z][a-záàâãéèêíìîóòôõúùû]+)*)",
    ]

    for padrao in padroes:
        matches = re.findall(padrao, texto)
        entidades.extend(matches)

    # Remover duplicatas e limitar
    return list(set(entidades))[:5]


def _identificar_temas(
    texto: str, institutos: list[str], palavras_chave: list[str], disciplina: str
) -> list[str]:
    """Identifica temas principais com base nas análises."""
    temas = []

    # Adicionar disciplina como tema principal
    if disciplina:
        temas.append(disciplina)

    # Analisar combinações de palavras-chave para identificar temas
    combinacoes_temas = {
        ("saúde", "município"): "saúde pública municipal",
        ("saúde", "estado"): "saúde pública estadual",
        ("intervenção", "município"): "intervenção em município",
        ("intervenção", "estado"): "intervenção federal",
        ("decisão judicial", "descumprimento"): "descumprimento de decisão judicial",
        ("serviço público", "saúde"): "serviço público de saúde",
        ("responsabilidade", "estado"): "responsabilidade civil do estado",
        ("competência", "legislativa"): "competência legislativa",
        ("autonomia", "municipal"): "autonomia municipal",
    }

    for (termo1, termo2), tema in combinacoes_temas.items():
        if termo1 in texto and termo2 in texto:
            temas.append(tema)

    # Adicionar institutos como temas
    temas.extend(institutos[:3])

    # Remover duplicatas e limitar
    temas_unicos = list(dict.fromkeys(temas))
    return temas_unicos[:5]


def _gerar_query_rag(contexto: ContextoExtraido, disciplina: str) -> str:
    """Gera query otimizada para busca RAG."""
    partes = []

    # Adicionar disciplina
    if disciplina:
        partes.append(disciplina)

    # Adicionar temas principais
    if contexto.temas_principais:
        partes.extend(contexto.temas_principais[:2])

    # Adicionar institutos
    if contexto.institutos_juridicos:
        partes.append(contexto.institutos_juridicos[0])

    return " ".join(partes[:4])


def _gerar_query_web(contexto: ContextoExtraido, disciplina: str) -> str:
    """Gera query otimizada para busca web."""
    partes = []

    # Adicionar temas principais
    if contexto.temas_principais:
        partes.extend(contexto.temas_principais[:2])

    # Adicionar palavras-chave mais relevantes
    if contexto.palavras_chave:
        partes.extend(contexto.palavras_chave[:2])

    # Web é apenas contexto fático; não deve direcionar para jurisprudência.
    partes.append("notícias contexto fático")

    return " ".join(partes[:5])


def formatar_contexto_para_prompt(contexto: ContextoExtraido) -> str:
    """
    Formata o contexto extraído para inclusão no prompt.

    Returns:
        String formatada para inserção no prompt da Answer Crew
    """
    linhas = []

    if contexto.temas_principais:
        linhas.append(f"TEMAS PRINCIPAIS: {', '.join(contexto.temas_principais)}")

    if contexto.institutos_juridicos:
        linhas.append(f"INSTITUTOS JURÍDICOS: {', '.join(contexto.institutos_juridicos)}")

    if contexto.palavras_chave:
        linhas.append(f"PALAVRAS-CHAVE: {', '.join(contexto.palavras_chave)}")

    linhas.append(f"QUERY SUGERIDA RAG: {contexto.query_sugerida_rag}")
    linhas.append(f"QUERY SUGERIDA WEB: {contexto.query_sugerida_web}")

    return "\n".join(linhas)
