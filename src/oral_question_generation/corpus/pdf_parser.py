"""
Parser dos compilados de provas orais.

O material é de bancas que usam um layout com marcadores explícitos:

    PONTO 1 – DIREITO ADMINISTRATIVO
    QUESTÃO 1
    <situação hipotética>
    <pergunta ao candidato>
    TÓPICOS DOS OBJETOS DE AVALIAÇÃO ABORDADOS   (nem sempre presente)
    PADRÃO DE RESPOSTA
    1. Tratar de ...
    QUESITOS AVALIADOS
    Quesito 1
    Conceito 0 – ...

Por isso a extração é determinística, não assistida por LLM. Um compilado de
centenas de páginas reúne editais diferentes, e os marcadores variam entre
eles: o parser tolera a variação e **sinaliza** o que não encaixa, em vez de
adivinhar. O que não for confiável sai marcado para revisão humana no `.jsonl`
intermediário — corrigir antes de gravar é mais barato que depois.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# Cabeçalho repetido em toda página: "CEBRASPE – AGU – Edital: 2022 – 3/15".
RE_CABECALHO = re.compile(r"^[^\n]*?(?:Edital|EDITAL)\s*:?\s*\d{4}[^\n]*$", re.MULTILINE)
RE_CONCURSO = re.compile(
    r"([A-ZÇÃÕÁÉÍÓÚ][\w./ ]{1,30}?)\s*[–|-]\s*(?:Edital|EDITAL)\s*:?\s*(\d{4})"
)

RE_PONTO = re.compile(r"PONTO\s+(\d+)\s*[–-]\s*([^\n]+)")
RE_QUESTAO = re.compile(r"QUEST[ÃA]O\s+(\d+)")

# As bancas alternam entre "TÓPICOS ... ABORDADOS" e "TÓPICO(S) ... ABORDADO(S)".
RE_TOPICOS = re.compile(r"T[ÓO]PICO\(?S?\)?\s+DOS\s+OBJETOS[^\n]*")

RE_PADRAO = re.compile(r"PADR[ÃA]O\s+DE\s+RESPOSTA\s*")

# Duas nomenclaturas coexistem no material: "QUESITOS AVALIADOS" (com o
# cabeçalho de tabela "VALOR CONCEITO" em alguns editais) e, na PGDF,
# "PLANILHA DE CORREÇÃO". São a mesma seção com nomes diferentes.
RE_QUESITOS = re.compile(
    r"(?:QUESITOS?\s+AVALIADOS?(?:\s+VALOR)?(?:\s+CONCEITO)?|PLANILHA\s+DE\s+CORRE[ÇC][ÃA]O)\s*"
)

# Numeração pode ser inteira ("Quesito 3") ou decimal ("Quesito 5.1"), quando o
# quesito é desdobrado em subitens.
RE_QUESITO_N = re.compile(r"^\s*Quesito\s+(\d+(?:\.\d+)?)\s*$", re.MULTILINE)

RE_CONCEITO = re.compile(r"Conceito\s+(\d+)\s*[–-]\s*(.+?)(?=\n\s*Conceito\s+\d+\s*[–-]|\Z)", re.S)

# Fecho típico da pergunta ao candidato. Nem toda pergunta termina em "?":
# boa parte usa imperativo ("identifique, exemplifique e caracterize os atos").
# A lista veio de contagem sobre o próprio compilado, não de suposição.
_VERBOS_COMANDO = (
    "justifique|responda|discorra|fundamente|explique|esclareça|esclarega|"
    "aborde|aponte|apresente|analise|indique|identifique|exemplifique|"
    "caracterize|conceitue|diferencie|disserte|comente|descreva|avalie|teça"
)
RE_FIM_PERGUNTA = re.compile(rf"(?:\?|\b(?:{_VERBOS_COMANDO})\b)", re.IGNORECASE)

# Disciplinas do compilado → nomes canônicos de `config/constants.MATERIAS`.
# Bancas usam rótulos próprios, e alguns agregam matérias que o sistema separa.
MAPA_DISCIPLINAS = {
    "DIREITO ADMINISTRATIVO": "Direito Administrativo",
    "DIREITO CONSTITUCIONAL": "Direito Constitucional",
    "DIREITO CIVIL": "Direito Civil",
    "DIREITO PROCESSUAL CIVIL": "Direito Processual Civil",
    "DIREITO TRIBUTARIO": "Direito Tributário",
    "DIREITO FINANCEIRO": "Direito Financeiro",
    "DIREITO EMPRESARIAL": "Direito Empresarial",
    "DIREITO AMBIENTAL": "Direito Ambiental",
    "DIREITO PENAL": "Direito Penal",
    "DIREITO AGRARIO": "Direito Agrário",
    "DIREITO ECONOMICO": "Direito Econômico",
    "DIREITO URBANISTICO": "Direito Urbanístico",
    "DIREITO DO TRABALHO": "Direito do Trabalho",
    "DIREITO PROCESSUAL DO TRABALHO": "Direito Processual do Trabalho",
    "DIREITO DO TRABALHO E PROCESSO DO TRABALHO": "Direito do Trabalho",
    "DIREITO DA SEGURIDADE SOCIAL": "Direito Previdenciário",
    "DIREITO PREVIDENCIARIO": "Direito Previdenciário",
    "DIREITOS DIFUSOS E COLETIVOS": "Direitos Difusos e Coletivos",
}


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def normalizar_disciplina(rotulo: str) -> str | None:
    """Converte o rótulo da banca no nome canônico. None quando não reconhecido."""
    chave = re.sub(r"\s+", " ", _sem_acento(rotulo).upper()).strip()
    chave = re.split(r"\s*QUEST", chave)[0].strip()
    if canonico := MAPA_DISCIPLINAS.get(chave):
        return canonico
    # Prefixo mais longo que casar, para pegar rótulos com sufixo extra.
    for padrao in sorted(MAPA_DISCIPLINAS, key=len, reverse=True):
        if chave.startswith(padrao):
            return MAPA_DISCIPLINAS[padrao]
    return None


def limpar_texto(texto: str) -> str:
    """Remove cabeçalhos de página e normaliza espaçamento."""
    sem_cabecalho = RE_CABECALHO.sub("", texto)
    sem_cabecalho = re.sub(r"[ \t]+", " ", sem_cabecalho)
    sem_cabecalho = re.sub(r"\n{3,}", "\n\n", sem_cabecalho)
    return sem_cabecalho.strip()


@dataclass
class QuestaoExtraida:
    """Uma questão recortada do compilado, com o que se sabe sobre ela."""

    numero: int
    disciplina: str | None
    disciplina_bruta: str
    concurso: str | None
    ano: int | None
    enunciado: str
    perguntas: list[str] = field(default_factory=list)
    padrao_resposta: str = ""
    quesitos: list[dict] = field(default_factory=list)
    topicos: str = ""
    pagina_inicial: int | None = None
    avisos: list[str] = field(default_factory=list)

    @property
    def confiavel(self) -> bool:
        """Sem avisos e com as três partes essenciais preenchidas."""
        return (
            not self.avisos
            and bool(self.enunciado.strip())
            and bool(self.perguntas)
            and bool(self.padrao_resposta.strip())
        )

    def para_dict(self) -> dict:
        return {
            "numero": self.numero,
            "disciplina": self.disciplina,
            "disciplina_bruta": self.disciplina_bruta,
            "concurso": self.concurso,
            "ano": self.ano,
            "enunciado": self.enunciado,
            "perguntas": self.perguntas,
            "padrao_resposta": self.padrao_resposta,
            "quesitos": self.quesitos,
            "topicos": self.topicos,
            "pagina_inicial": self.pagina_inicial,
            "avisos": self.avisos,
            "confiavel": self.confiavel,
        }


def _extrair_quesitos(bloco: str) -> list[dict]:
    """Recorta `Quesito N` + seus `Conceito N – ...`."""
    quesitos: list[dict] = []
    marcas = list(RE_QUESITO_N.finditer(bloco))

    for i, marca in enumerate(marcas):
        fim = marcas[i + 1].start() if i + 1 < len(marcas) else len(bloco)
        corpo = bloco[marca.end() : fim]
        conceitos = {
            f"conceito_{n}": re.sub(r"\s+", " ", texto).strip()
            for n, texto in RE_CONCEITO.findall(corpo)
        }
        if conceitos:
            # Mantido como texto: a numeração pode ser decimal ("5.1") quando o
            # quesito se desdobra em subitens, e o valor é rótulo, não número.
            quesitos.append({"numero": marca.group(1), "conceitos": conceitos})

    return quesitos


def _separar_enunciado_e_perguntas(bloco: str) -> tuple[str, list[str]]:
    """
    Separa a narrativa da pergunta ao candidato.

    É o único recorte genuinamente ambíguo do layout: não há marcador entre a
    situação hipotética e a pergunta. A heurística usa o fecho interrogativo —
    a pergunta é o último parágrafo que termina em '?' ou em fórmula do tipo
    'Justifique sua resposta'.
    """
    paragrafos = [p.strip() for p in re.split(r"\n\s*\n", bloco) if p.strip()]
    if not paragrafos:
        return bloco.strip(), []

    corte = None
    for i in range(len(paragrafos) - 1, -1, -1):
        if RE_FIM_PERGUNTA.search(paragrafos[i]):
            corte = i
            break

    if corte is None:
        return "\n\n".join(paragrafos), []

    # Parágrafos consecutivos com fecho interrogativo são perguntas múltiplas.
    inicio = corte
    while inicio > 0 and RE_FIM_PERGUNTA.search(paragrafos[inicio - 1]):
        inicio -= 1

    enunciado = "\n\n".join(paragrafos[:inicio]).strip()
    perguntas = [re.sub(r"\s+", " ", p).strip() for p in paragrafos[inicio : corte + 1]]

    # Nem toda questão tem situação hipotética: parte é pergunta direta
    # ("Conforme o STF, é cabível ...?"). Enunciado vazio é resultado legítimo,
    # e `ReferenceQuestion.support_text` aceita string vazia.
    return enunciado, perguntas


def extrair_questoes(paginas: list[tuple[int, str]]) -> list[QuestaoExtraida]:
    """
    Recorta todas as questões do compilado.

    `paginas` é uma lista de `(numero_da_pagina, texto)`.
    """
    # Mapear página → concurso/ano, e página → ponto/disciplina vigentes.
    contexto_pagina: dict[int, tuple[str | None, int | None]] = {}
    disciplina_pagina: dict[int, str] = {}
    concurso_atual: tuple[str | None, int | None] = (None, None)
    disciplina_atual = ""

    for numero, texto in paginas:
        if m := RE_CONCURSO.search(texto):
            concurso_atual = (m.group(1).strip(), int(m.group(2)))
        if m := RE_PONTO.search(texto):
            disciplina_atual = m.group(2).strip()
        contexto_pagina[numero] = concurso_atual
        disciplina_pagina[numero] = disciplina_atual

    # Concatenar mantendo a origem de cada trecho.
    partes: list[str] = []
    offsets: list[tuple[int, int]] = []  # (offset acumulado, numero da pagina)
    acumulado = 0
    for numero, texto in paginas:
        limpo = limpar_texto(texto)
        partes.append(limpo)
        offsets.append((acumulado, numero))
        acumulado += len(limpo) + 1

    documento = "\n".join(partes)

    def pagina_de(pos: int) -> int:
        anterior = offsets[0][1]
        for off, num in offsets:
            if off > pos:
                return anterior
            anterior = num
        return anterior

    marcas = list(RE_QUESTAO.finditer(documento))
    if not marcas:
        return []

    questoes: list[QuestaoExtraida] = []
    for i, marca in enumerate(marcas):
        inicio = marca.end()
        fim = marcas[i + 1].start() if i + 1 < len(marcas) else len(documento)
        bloco = documento[inicio:fim]
        pagina = pagina_de(marca.start())

        avisos: list[str] = []

        # Recortar as seções pelos marcadores.
        m_quesitos = RE_QUESITOS.search(bloco)
        m_padrao = RE_PADRAO.search(bloco)
        m_topicos = RE_TOPICOS.search(bloco)

        fim_enunciado = (
            min(m.start() for m in (m_topicos, m_padrao, m_quesitos) if m is not None)
            if any((m_topicos, m_padrao, m_quesitos))
            else len(bloco)
        )

        cabeca = bloco[:fim_enunciado]

        if m_padrao and m_quesitos and m_padrao.start() < m_quesitos.start():
            padrao = bloco[m_padrao.end() : m_quesitos.start()]
        elif m_padrao:
            padrao = bloco[m_padrao.end() :]
        else:
            padrao = ""
            avisos.append("sem marcador 'PADRÃO DE RESPOSTA'")

        quesitos = _extrair_quesitos(bloco[m_quesitos.end() :]) if m_quesitos else []
        if not quesitos:
            avisos.append("nenhum quesito extraído")

        topicos = (
            bloco[m_topicos.end() : (m_padrao.start() if m_padrao else fim_enunciado)]
            if m_topicos
            else ""
        )

        enunciado, perguntas = _separar_enunciado_e_perguntas(cabeca)
        if not perguntas:
            avisos.append("não foi possível separar a pergunta do enunciado")
        elif enunciado and len(enunciado.split()) < 50:
            # Enunciado curto com pergunta identificada costuma indicar corte
            # no lugar errado; sem enunciado é formato de pergunta direta.
            avisos.append(f"enunciado curto ({len(enunciado.split())} palavras)")

        rotulo = disciplina_pagina.get(pagina, "")
        disciplina = normalizar_disciplina(rotulo)
        if disciplina is None and rotulo:
            avisos.append(f"disciplina não reconhecida: {rotulo[:60]!r}")

        concurso, ano = contexto_pagina.get(pagina, (None, None))

        questoes.append(
            QuestaoExtraida(
                numero=int(marca.group(1)),
                disciplina=disciplina,
                disciplina_bruta=rotulo,
                concurso=concurso,
                ano=ano,
                enunciado=enunciado.strip(),
                perguntas=perguntas,
                padrao_resposta=re.sub(r"\n{3,}", "\n\n", padrao).strip(),
                quesitos=quesitos,
                topicos=re.sub(r"\s+", " ", topicos).strip(),
                pagina_inicial=pagina,
                avisos=avisos,
            )
        )

    return questoes


def ler_pdf(caminho: str) -> list[tuple[int, str]]:
    """Extrai o texto de cada página do PDF."""
    import pypdf

    leitor = pypdf.PdfReader(caminho)
    return [(i + 1, page.extract_text() or "") for i, page in enumerate(leitor.pages)]
