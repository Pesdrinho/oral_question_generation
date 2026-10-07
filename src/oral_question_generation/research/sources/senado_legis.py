"""
Cliente dos Dados Abertos Legislativos do Senado Federal.

Estado verificado em 05/08/2026, contra a spec OpenAPI 3.1 publicada em
`/dadosabertos/v3/api-docs` (157 endpoints) e por chamadas reais.

**O que esta API entrega — e o que ela não entrega.** Ela não serve o texto das
normas. `GET /legislacao/LEI/8112/1990` devolve 738 KB sem um caractere de texto
normativo: dos 157 endpoints, os únicos `texto-integral` são de discursos
parlamentares. Também não há busca por texto livre — `/legislacao/lista` aceita
apenas `tipo/numero/ano/data`, é lookup estruturado.

O que ela entrega é melhor do que texto para o problema que temos:

- `vides`  — o grafo de normas que alteraram ou revogaram esta;
- `disps`  — o status **por dispositivo** (394 entradas para a Lei 8.112);
- `ementa`, `apelido`, `indexacao`, `classes` e a URN canônica.

Isso é o `status_vigencia` que `gate_revoked_law_use` declarou faltar. O texto
consolidado vem do `PlanaltoClient`; os dois se compõem em `legal_sources_tools`.

Da resposta gigante guarda-se apenas o recorte útil: manter 738 KB por norma em
memória e no cache seria desperdício, e nada além do recorte é consumido.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from ...models.evidence import EvidenceItem
from ...tools.exceptions import SourceEmptyError, SourceUnavailableError
from .base import FonteOficial

BASE = "https://legis.senado.leg.br/dadosabertos/legislacao"

# Siglas do catálogo do Senado (`/legislacao/tiposNorma`, 152 tipos) para as
# formas como um enunciado jurídico brasileiro cita a norma. Restrito ao que
# aparece em prova de concurso — o catálogo inteiro traria Carta Régia e Alvará.
SIGLAS_POR_APELIDO: dict[str, str] = {
    "lei": "LEI",
    "lei ordinaria": "LEI",
    "lei federal": "LEI",
    "l": "LEI",
    "lei complementar": "LCP",
    "lc": "LCP",
    "lcp": "LCP",
    "decreto lei": "DEL",
    "decreto-lei": "DEL",
    "dl": "DEL",
    "del": "DEL",
    "decreto": "DEC",
    "dec": "DEC",
    "emenda constitucional": "EMC",
    "ec": "EMC",
    "emc": "EMC",
    "medida provisoria": "MPV",
    "mp": "MPV",
    "mpv": "MPV",
}

# Códigos cujo número/ano não identificam a norma: resolvem-se por URN fixa.
URN_CONSTITUICAO = "urn:lex:br:federal:constituicao:1988-10-05;1988"

APELIDOS_CONSTITUICAO = {
    "cf",
    "cf/88",
    "cf 88",
    "crfb",
    "crfb/88",
    "constituicao",
    "constituicao federal",
    "constituicao da republica",
    "carta magna",
}

# Como o Senado nomeia o efeito de uma norma posterior sobre um dispositivo.
# A classificação importa: "Revogação" invalida o dispositivo como fundamento,
# "Alteração" apenas muda a redação — e citar redação antiga também é erro.
EFEITOS_REVOGACAO = ("revogac", "revogad", "encerramento de vigencia")
EFEITOS_ALTERACAO = ("alterac", "nova redac", "acrescim", "renumerac")


def _normalizar(texto: str) -> str:
    """Minúscula sem acento — as chaves de apelido são comparadas assim."""
    semacento = unicodedata.normalize("NFKD", texto)
    semacento = "".join(c for c in semacento if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", semacento).strip().lower()


def _lista(no: Any, chave: str) -> list[dict[str, Any]]:
    """
    Normaliza os nós do XML-convertido-em-JSON do Senado.

    O conversor colapsa lista de um elemento em objeto: `disps.disp` é lista
    com 394 itens na Lei 8.112 e dict simples numa norma nunca alterada. Sem
    isto, a norma mais limpa é justamente a que quebra o parser.
    """
    if not isinstance(no, dict):
        return []
    valor = no.get(chave)
    if valor is None:
        return []
    if isinstance(valor, list):
        return [v for v in valor if isinstance(v, dict)]
    return [valor] if isinstance(valor, dict) else []


# --------------------------------------------------------------------- citação


@dataclass(frozen=True)
class CitacaoNorma:
    """Uma norma citada num texto, já resolvida para o vocabulário do Senado."""

    sigla: str
    numero: int | None
    ano: int | None
    artigo: str | None = None
    urn: str | None = None
    rotulo: str = ""

    @property
    def identificavel(self) -> bool:
        """Dá para consultar? Ou tem URN, ou tem número e ano."""
        return bool(self.urn) or (self.numero is not None and self.ano is not None)

    def __str__(self) -> str:
        if self.rotulo:
            return self.rotulo
        base = f"{self.sigla} {self.numero}/{self.ano}"
        return f"{base}, art. {self.artigo}" if self.artigo else base


# "art. 37", "arts. 5º e 6º", "artigo 155"
_RE_ARTIGO = re.compile(r"\barts?\.?\s*(\d+)|\bartigos?\s+(\d+)", re.I)

# "Lei nº 8.112/1990", "Lei 8112 de 1990", "LC 95/98", "Decreto-Lei 2.848/1940"
_RE_NORMA = re.compile(
    r"\b(lei\s+complementar|decreto[-\s]lei|medida\s+provis[óo]ria|emenda\s+constitucional"
    r"|lei|decreto|lc|dl|mp|ec)\b"
    r"[\s.]*(?:n?[ºo°.]?\s*)?"
    r"(\d{1,3}(?:\.\d{3})*|\d+)"
    r"(?:\s*(?:/|,?\s*de\s+(?:\d{1,2}\s+de\s+\w+\s+de\s+)?)\s*)"
    r"(\d{2,4})",
    re.I,
)

_RE_CONSTITUICAO = re.compile(
    r"\b(?:cf|crfb)\s*/?\s*(?:88|1988)?\b|\bconstitui[çc][ãa]o\s+(?:federal|da\s+rep[úu]blica)\b",
    re.I,
)


def _ano_completo(bruto: str) -> int:
    """'90' → 1990, '21' → 2021. O corte em 40 separa século XX de XXI."""
    ano = int(bruto)
    if ano >= 100:
        return ano
    return 2000 + ano if ano < 40 else 1900 + ano


def _artigo_associado(texto: str, inicio: int, fim: int) -> str | None:
    """
    Acha o artigo que acompanha a norma citada, nas duas ordens usuais.

    O português jurídico escreve das duas formas, e uma execução real mostrou
    que ignorar a segunda deixa dispositivo sem conferir:

        "art. 37 da Lei 8.112/1990"        → artigo antes
        "Constituição Federal, Art. 65"    → artigo depois

    Na ordem posterior o artigo só conta se estiver **grudado** na norma —
    entre os dois pode haver vírgula, parêntese ou espaço, nada mais. Sem essa
    exigência, "A Lei 14.133/2021 mudou tudo. Já o art. 5º trata..." colaria o
    art. 5º na Lei 14.133, e o texto atravessado seria conferido contra a norma
    errada.
    """
    anterior = texto[max(0, inicio - 60) : inicio]
    achados = _RE_ARTIGO.findall(anterior)
    artigo = next((a or b for a, b in reversed(achados) if (a or b)), None)
    if artigo:
        return artigo

    posterior = texto[fim : fim + 35]
    achado = _RE_ARTIGO.search(posterior)
    if achado is None or not re.fullmatch(r"[\s,;:(\[\-–—]*", posterior[: achado.start()]):
        return None
    return next((g for g in achado.groups() if g), None)


def _preferir_com_artigo(achadas: list[CitacaoNorma]) -> list[CitacaoNorma]:
    """
    Descarta a menção sem artigo quando a mesma norma aparece com um.

    Um texto jurídico cita a norma de passagem antes de invocar o dispositivo
    ("...em especial a Constituição Federal... O artigo 5º, VI, da Constituição
    Federal..."). Sem esta poda, a ficha sem artigo entra junto e a apuração de
    vigência roda sem alvo — devolvendo `situacao: null` e deixando passar
    dispositivo revogado, que é justamente o que a verificação existe para
    impedir.
    """
    com_artigo = {(c.sigla, c.numero, c.ano) for c in achadas if c.artigo}
    return [c for c in achadas if c.artigo or (c.sigla, c.numero, c.ano) not in com_artigo]


def extrair_citacoes(texto: str, *, limite: int = 12) -> list[CitacaoNorma]:
    """
    Extrai as normas citadas num texto, na ordem em que aparecem.

    É o gatilho da regra "sempre que uma lei for citada, buscar o texto": quem
    decide o que consultar é o texto gerado, não o agente.
    """
    achadas: list[CitacaoNorma] = []
    vistas: set[tuple] = set()

    for m in _RE_NORMA.finditer(texto):
        sigla = SIGLAS_POR_APELIDO.get(_normalizar(m.group(1)))
        if not sigla:
            continue
        numero = int(m.group(2).replace(".", ""))
        ano = _ano_completo(m.group(3))

        artigo = _artigo_associado(texto, m.start(), m.end())

        chave = (sigla, numero, ano, artigo)
        if chave in vistas:
            continue
        vistas.add(chave)
        achadas.append(
            CitacaoNorma(
                sigla=sigla,
                numero=numero,
                ano=ano,
                artigo=artigo,
                rotulo=m.group(0).strip(),
            )
        )

    # `finditer`, não `search`: a Constituição é quase sempre mencionada mais de
    # uma vez, e ficar só com a primeira ocorrência perdia o artigo quando a
    # menção de abertura era genérica. As leis já varriam todas as ocorrências;
    # este ramo era a exceção, e por isso só a CF chegava sem dispositivo.
    for m in _RE_CONSTITUICAO.finditer(texto):
        artigo = _artigo_associado(texto, m.start(), m.end())
        chave = ("CON", None, 1988, artigo)
        if chave not in vistas:
            vistas.add(chave)
            achadas.append(
                CitacaoNorma(
                    sigla="CON",
                    numero=None,
                    ano=1988,
                    artigo=artigo,
                    urn=URN_CONSTITUICAO,
                    rotulo="Constituição Federal de 1988",
                )
            )

    return _preferir_com_artigo(achadas)[:limite]


def resolver_citacao(referencia: str) -> CitacaoNorma | None:
    """Resolve uma referência solta ('Lei 8.112/1990', 'CF/88') numa citação."""
    if _normalizar(referencia) in APELIDOS_CONSTITUICAO:
        return CitacaoNorma(
            sigla="CON", numero=None, ano=1988, urn=URN_CONSTITUICAO, rotulo=referencia
        )
    citacoes = extrair_citacoes(referencia, limite=1)
    return citacoes[0] if citacoes else None


# ----------------------------------------------------------------------- norma


@dataclass
class AlteracaoDispositivo:
    """Efeito de uma norma posterior sobre um dispositivo desta norma."""

    dispositivo: str
    artigo: str | None
    efeito: str
    norma_posterior: str
    escopo: str = "artigo"  # "artigo" (o caput inteiro) ou "parte" (inciso, §, alínea)

    @property
    def revoga(self) -> bool:
        efeito = _normalizar(self.efeito)
        return any(marca in efeito for marca in EFEITOS_REVOGACAO)

    @property
    def altera(self) -> bool:
        efeito = _normalizar(self.efeito)
        return any(marca in efeito for marca in EFEITOS_ALTERACAO)

    @property
    def rotulo_parte(self) -> str:
        """'Art. 8, caput, Inciso 3 [Lei ...]' → 'caput, Inciso 3'."""
        sem_norma = self.dispositivo.split("[", 1)[0].strip()
        partes = sem_norma.split(",", 1)
        return partes[1].strip() if len(partes) > 1 else "caput"


@dataclass
class StatusArtigo:
    """
    Resposta a 'este artigo ainda vale?' — com o rastro que a sustenta.

    A distinção entre `revogado` e `revogado_parcialmente` não é preciosismo.
    O art. 8 da Lei 8.112/1990 tem o inciso III revogado e o caput em pleno
    vigor; tratar os dois casos como um só faria o gate de norma revogada
    reprovar toda questão que cite o artigo — e a reprovação errada é pior que
    a ausência do gate, porque ensina a ignorá-lo.
    """

    artigo: str
    revogado: bool = False
    revogado_parcialmente: bool = False
    alterado: bool = False
    alteracoes: list[AlteracaoDispositivo] = field(default_factory=list)

    @property
    def partes_revogadas(self) -> list[str]:
        return sorted({a.rotulo_parte for a in self.alteracoes if a.revoga})

    @property
    def situacao(self) -> str:
        if self.revogado:
            return "REVOGADO"
        if self.revogado_parcialmente:
            return f"VIGENTE (partes revogadas: {', '.join(self.partes_revogadas)})"
        if self.alterado:
            return "VIGENTE (com alterações de redação)"
        return "VIGENTE (sem alteração registrada)"

    def resumo(self) -> str:
        if not self.alteracoes:
            return f"art. {self.artigo}: {self.situacao}"
        normas = sorted({a.norma_posterior for a in self.alteracoes})[:3]
        return f"art. {self.artigo}: {self.situacao} — por {'; '.join(normas)}"


@dataclass
class NormaSenado:
    """
    O recorte útil de uma norma. Não guarda a resposta bruta.

    `alteracoes` já vem filtrado por dispositivo relevante quando a consulta
    pediu um artigo: a Lei 8.112 tem 394 dispositivos e carregar todos para
    responder sobre um só não ajuda ninguém.
    """

    sigla: str
    nome: str
    numero: str = ""
    data_assinatura: str = ""
    ementa: str = ""
    urn: str = ""
    url_oficial: str = ""
    apelidos: list[str] = field(default_factory=list)
    indexacao: str = ""
    classificacao: str = ""
    codigo: str = ""
    alteracoes: list[AlteracaoDispositivo] = field(default_factory=list)
    total_dispositivos_alterados: int = 0

    def status_do_artigo(self, artigo: str) -> StatusArtigo:
        """Cruza o artigo com o grafo de alterações registrado no Senado."""
        alvo = str(artigo).strip().lstrip("0") or str(artigo)
        relevantes = [a for a in self.alteracoes if a.artigo == alvo]
        revogacoes = [a for a in relevantes if a.revoga]
        return StatusArtigo(
            artigo=alvo,
            revogado=any(a.escopo == "artigo" for a in revogacoes),
            revogado_parcialmente=bool(revogacoes) and all(a.escopo == "parte" for a in revogacoes),
            alterado=any(a.altera for a in relevantes),
            alteracoes=relevantes,
        )

    def para_evidencia(self, discipline: str | None = None) -> EvidenceItem:
        """
        Vira `EvidenceItem` como **metadado oficial**, nunca fonte primária.

        `official_metadata` + `identity_verified` é a leitura correta do que
        temos: a identidade da norma foi confirmada na fonte oficial, mas o
        texto normativo não veio junto — e o contrato de evidência proíbe
        promover a fundamento o que não tem texto conferido.
        """
        partes = [f"{self.nome}", f"EMENTA: {self.ementa}" if self.ementa else ""]
        if self.indexacao:
            partes.append(f"INDEXAÇÃO: {self.indexacao}")
        if self.classificacao:
            partes.append(f"CLASSIFICAÇÃO: {self.classificacao}")

        return EvidenceItem(
            evidence_id=f"SENADO:{self.urn or self.codigo or self.nome}",
            source_type="statute",
            authority_level="official_metadata",
            verification_status="identity_verified",
            title=self.nome,
            full_text="\n".join(p for p in partes if p),
            official_url=self.url_oficial or "https://legis.senado.leg.br/",
            discipline=discipline,
            metadata={
                "urn": self.urn,
                "sigla": self.sigla,
                "data_assinatura": self.data_assinatura,
                "apelidos": self.apelidos,
                "dispositivos_alterados": self.total_dispositivos_alterados,
                "fonte": "senado_dados_abertos",
            },
        )


def _artigo_do_dispositivo(nome: str) -> str | None:
    """'Art. 8, caput, Inciso 3 [Lei nº 8.112...]' → '8'."""
    m = re.match(r"\s*art\.?\s*(\d+)", nome or "", re.I)
    return m.group(1) if m else None


def _escopo_dispositivo(nome: str) -> str:
    """
    O efeito atinge o artigo inteiro ou só uma parte dele?

    'Art. 2 [Lei ...]'                 → artigo
    'Art. 5, § 3 [Lei ...]'            → parte
    'Art. 8, caput, Inciso 3 [Lei ...]' → parte
    """
    sem_norma = (nome or "").split("[", 1)[0].strip().rstrip(",")
    return "artigo" if re.fullmatch(r"\s*art\.?\s*\d+\s*", sem_norma, re.I) else "parte"


def montar_norma(payload: dict[str, Any]) -> NormaSenado:
    """
    Reduz a resposta do Senado ao recorte útil.

    O grafo de alterações é materializado **inteiro**, mesmo quando a consulta
    veio por um artigo só. Filtrá-lo na construção economizaria pouco (são
    alguns milhares de dataclasses pequenas) e criaria uma armadilha: um
    `NormaSenado` filtrado responderia `status_do_artigo` de outro artigo com
    "sem alteração registrada" — uma resposta errada indistinguível da certa.
    """
    documentos = _lista((payload.get("DetalheDocumento") or {}).get("documentos"), "documento")
    if not documentos:
        raise SourceEmptyError("Senado Legis", "detalhe de norma")

    doc = documentos[0]
    ident = doc.get("identificacao") or {}

    todas: list[AlteracaoDispositivo] = []
    for disp in _lista(doc.get("disps"), "disp"):
        nome_disp = disp.get("nomeDispositivo") or ""
        art = _artigo_do_dispositivo(nome_disp)
        escopo = _escopo_dispositivo(nome_disp)
        for ref in _lista(disp.get("refs"), "ref"):
            todas.append(
                AlteracaoDispositivo(
                    dispositivo=nome_disp,
                    artigo=art,
                    efeito=ref.get("comentario") or "",
                    norma_posterior=ref.get("dispositivo") or "",
                    escopo=escopo,
                )
            )

    url_doc = ident.get("urlDocumento") or ""
    urn = ""
    if "urn=" in url_doc:
        urn = url_doc.split("urn=", 1)[1]

    apelido_bruto = ident.get("apelido") or ""
    indexacao = doc.get("indexacao") or {}
    frases = indexacao.get("frase") if isinstance(indexacao, dict) else None
    if isinstance(frases, list):
        indexacao_texto = " ".join(str(f) for f in frases)
    else:
        indexacao_texto = str(frases or "")

    classes = doc.get("classes") or {}
    classificacao = classes.get("classe") if isinstance(classes, dict) else ""
    if isinstance(classificacao, list):
        classificacao = "; ".join(str(c) for c in classificacao)

    return NormaSenado(
        sigla=str(ident.get("tipo") or ""),
        nome=str(ident.get("normaNome") or ident.get("descricao") or "norma"),
        numero=str(ident.get("numero") or ""),
        data_assinatura=str(ident.get("dataassinatura") or ""),
        ementa=str(doc.get("ementa") or "").strip(),
        urn=urn,
        url_oficial=url_doc,
        apelidos=[a.strip() for a in apelido_bruto.split(",") if a.strip()],
        indexacao=re.sub(r"\s+", " ", indexacao_texto).strip(" ,."),
        classificacao=str(classificacao or ""),
        codigo=str(doc.get("id") or ""),
        alteracoes=todas,
        total_dispositivos_alterados=len({a.dispositivo for a in todas}),
    )


class SenadoLegisClient(FonteOficial):
    """Consulta a legislação federal nos Dados Abertos do Senado. Sem autenticação."""

    nome = "Senado Legis"

    async def detalhar(self, citacao: CitacaoNorma) -> NormaSenado:
        """
        Busca os detalhes de uma norma citada.

        Raises:
            SourceUnavailableError: norma não encontrada ou fonte fora do ar.
            SourceEmptyError: a resposta não trouxe documento.
        """
        if not citacao.identificavel:
            raise SourceUnavailableError(
                self.nome, str(citacao), "citação sem número/ano nem URN — não é consultável"
            )

        if citacao.urn:
            url = f"{BASE}/urn"
            params = {"urn": citacao.urn, "v": "3"}
            chave = f"urn:{citacao.urn}"
        else:
            url = f"{BASE}/{citacao.sigla}/{citacao.numero}/{citacao.ano}"
            params = {"v": "3"}
            chave = f"norma:{citacao.sigla}:{citacao.numero}:{citacao.ano}"

        if (cache := self.ler_cache(chave)) is not None:
            return montar_norma(cache)

        payload = await self.obter_json(
            url,
            descricao=str(citacao),
            params=params,
            headers={"Accept": "application/json"},
        )
        self.gravar_cache(chave, payload)
        return montar_norma(payload)

    async def verificar_vigencia(self, referencia: str) -> tuple[NormaSenado, StatusArtigo | None]:
        """
        Verifica a vigência de uma referência solta.

        Retorna a norma e, quando a referência trouxe artigo, o status dele.
        É a chamada que alimenta `gate_revoked_law_use`.
        """
        citacao = resolver_citacao(referencia)
        if citacao is None:
            raise SourceUnavailableError(
                self.nome, referencia, "não reconheci uma norma federal nesta referência"
            )
        norma = await self.detalhar(citacao)
        status = norma.status_do_artigo(citacao.artigo) if citacao.artigo else None
        return norma, status

    async def buscar_normas(
        self,
        termos: str,
        *,
        limite: int = 3,
        discipline: str | None = None,
    ) -> list[EvidenceItem]:
        """
        Resolve as normas citadas em `termos` e devolve-as como evidência.

        Substitui `LexMLClient.buscar_normas`, que estava permanentemente fora
        (desafio anti-bot). A diferença de contrato é honesta e vale registrar:
        o Senado **não** faz busca por assunto, então `termos` sem citação
        explícita de norma não produz resultado — e isso é `SourceEmptyError`,
        não falha.
        """
        citacoes = [c for c in extrair_citacoes(termos, limite=limite) if c.identificavel]
        if not citacoes:
            raise SourceEmptyError(self.nome, termos)

        itens: list[EvidenceItem] = []
        for citacao in citacoes:
            try:
                norma = await self.detalhar(citacao)
            except (SourceUnavailableError, SourceEmptyError):
                # Uma norma inexistente não invalida as demais da mesma consulta.
                continue
            itens.append(norma.para_evidencia(discipline))

        return self.exigir_resultados(itens, fonte=self.nome, consulta=termos)
