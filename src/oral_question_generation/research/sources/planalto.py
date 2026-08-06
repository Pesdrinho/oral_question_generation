"""
Cliente do Planalto — texto consolidado das normas federais.

Existe porque o Senado não serve texto normativo (ver `senado_legis`). O
Planalto publica a versão **consolidada** (`cons`/`compilado`), já com as
alterações incorporadas, que é exatamente o "texto integral e atualizado".

Duas particularidades verificadas em 05/08/2026:

1. **User-Agent obrigatório.** Sem cabeçalho de navegador a conexão fica
   pendurada até estourar o timeout. A classe base já envia um UA próprio, e
   com ele o servidor não responde; aqui ele é substituído por um de navegador.

2. **A URL não é derivável de forma única.** A convenção mudou várias vezes
   (`/leis/L8112cons.htm`, `/leis/lcp/Lcp95.htm`,
   `/_ato2019-2022/2021/lei/L14133.htm`). Em vez de fingir uma regra única, o
   cliente gera candidatas na ordem da convenção vigente à época da norma e
   fica com a primeira que responder — e registra qual funcionou.

O texto consolidado repete dispositivos alterados: primeiro a redação original,
depois a vigente. Na extração por artigo vale a **última** ocorrência, que é a
redação em vigor.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from ...tools.exceptions import SourceEmptyError, SourceUnavailableError
from .base import FonteOficial
from .senado_legis import CitacaoNorma

BASE = "https://www.planalto.gov.br/ccivil_03"

NAVEGADOR = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# Faixas dos diretórios `_ato*` do Planalto, usados a partir de 2003.
FAIXAS_ATO = [
    (2003, 2006),
    (2007, 2010),
    (2011, 2014),
    (2015, 2018),
    (2019, 2022),
    (2023, 2026),
]

# Subdiretório e prefixo de arquivo por tipo de norma.
LAYOUT_POR_SIGLA = {
    "LEI": ("leis", "L", "lei"),
    "LCP": ("leis/lcp", "Lcp", "lcp"),
    "DEL": ("decreto-lei", "Del", "decreto-lei"),
    "DEC": ("decreto", "D", "decreto"),
    "MPV": ("_ato", "Mpv", "mpv"),
}


def _faixa_ato(ano: int) -> str | None:
    for inicio, fim in FAIXAS_ATO:
        if inicio <= ano <= fim:
            return f"_ato{inicio}-{fim}"
    return None


def urls_candidatas(citacao: CitacaoNorma) -> list[str]:
    """
    URLs plausíveis para a norma, da convenção mais provável à menos.

    A ordem importa: a versão consolidada vem antes da original, porque é ela
    que responde "texto atualizado".
    """
    if citacao.sigla == "CON":
        return [f"{BASE}/constituicao/constituicao.htm"]

    layout = LAYOUT_POR_SIGLA.get(citacao.sigla)
    if layout is None or citacao.numero is None or citacao.ano is None:
        return []

    pasta, prefixo, pasta_ato = layout
    numero, ano = citacao.numero, citacao.ano
    candidatas: list[str] = []

    if ano >= 2003:
        faixa = _faixa_ato(ano)
        if faixa:
            candidatas += [
                f"{BASE}/{faixa}/{ano}/{pasta_ato}/{prefixo}{numero}.htm",
                f"{BASE}/{faixa}/{ano}/{pasta_ato}/{prefixo}{numero}compilado.htm",
            ]
    elif ano >= 1999:
        candidatas += [
            f"{BASE}/{pasta}/{ano}/{prefixo}{numero}.htm",
            f"{BASE}/{pasta}/{ano}/{prefixo}{numero}cons.htm",
        ]

    # Convenção histórica (e ainda usada para os grandes códigos).
    candidatas += [
        f"{BASE}/{pasta}/{prefixo}{numero}cons.htm",
        f"{BASE}/{pasta}/{prefixo}{numero}compilado.htm",
        f"{BASE}/{pasta}/{prefixo}{numero}.htm",
    ]
    return candidatas


def limpar_html(bruto: bytes) -> str:
    """
    Extrai texto legível do HTML do Planalto.

    As páginas são HTML antigo em latin-1, com `<script>`, `<style>` e tabelas
    de layout. Sem remover script/style o conteúdo do JS entraria no texto e
    poluiria a busca por artigo.
    """
    texto = bruto.decode("latin-1", errors="replace")
    texto = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", texto, flags=re.S | re.I)
    texto = re.sub(r"<br\s*/?>|</p>|</tr>|</div>", "\n", texto, flags=re.I)
    texto = re.sub(r"<[^>]+>", " ", texto)
    texto = html.unescape(texto)
    texto = texto.replace("\xa0", " ")
    texto = re.sub(r"[ \t]+", " ", texto)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", texto).strip()


@dataclass
class TextoNorma:
    """Texto consolidado de uma norma, com a URL que o produziu."""

    titulo: str
    texto: str
    url: str

    @property
    def palavras(self) -> int:
        return len(self.texto.split())

    def artigo(self, numero: str) -> str | None:
        """
        Recorta um artigo do texto consolidado.

        Três armadilhas verificadas no acervo real:

        - **referência cruzada**: o Código Penal cita "art. 121 deste Código"
          dentro de outro artigo. Exigir `Art` capitalizado descarta a citação
          no meio da frase, que a legislação escreve em minúscula.
        - **ADCT**: a página da Constituição traz o ADCT no fim, com seu
          próprio "Art. 5º". Pegar a última ocorrência devolvia o artigo do
          ADCT no lugar do corpo permanente.
        - **redação alterada**: no consolidado, um artigo alterado aparece duas
          vezes seguidas — primeiro a redação original, depois a vigente com a
          nota "(Redação dada pela Lei ...)". Pegar a primeira devolvia texto
          revogado, que é justamente o erro que este pipeline existe para não
          cometer.

        A regra que satisfaz as três: agrupar as ocorrências vizinhas e ficar
        com a **última do primeiro grupo**. Vizinhas são a mesma redação em
        versões sucessivas; um grupo distante é outro artigo homônimo (ADCT).
        """
        alvo = str(numero).strip().lstrip("0") or str(numero)
        # O lookahead delimita o número do artigo. Precisa recusar três coisas:
        # outro dígito ('Art. 5' vs 'Art. 55'), letra, e sobretudo o hífen —
        # 'Art. 121-B' (feminicídio) é dispositivo autônomo, não o art. 121.
        # 'º', 'o' e '°' entram porque o Planalto usa as três formas de ordinal.
        cabecalho = re.compile(rf"^\s*Art\.?\s*0*{re.escape(alvo)}(?=[\s.,:;ºo°]|$)", re.M)

        ocorrencias = [m for m in cabecalho.finditer(self.texto)]
        if not ocorrencias:
            return None

        # Fecha o grupo no primeiro salto grande: redações sucessivas do mesmo
        # artigo ficam a centenas de caracteres, nunca a milhares.
        DISTANCIA_MESMO_ARTIGO = 8000
        achado = ocorrencias[0]
        for anterior, seguinte_oc in zip(ocorrencias, ocorrencias[1:], strict=False):
            if seguinte_oc.start() - anterior.start() > DISTANCIA_MESMO_ARTIGO:
                break
            achado = seguinte_oc

        inicio = achado.start()
        proximo = re.compile(r"^\s*Art\.?\s*\d+\s*[\.\-ºo°]", re.M)
        seguinte = proximo.search(self.texto, achado.end() + 1)
        fim = seguinte.start() if seguinte else min(len(self.texto), inicio + 6000)

        trecho = self.texto[inicio:fim]
        # O HTML do Planalto quebra linha no meio das frases; sem normalizar, o
        # dispositivo chega ao agente picotado por \r\n a cada 60 caracteres.
        trecho = re.sub(r"\s*\n\s*", "\n", trecho)
        trecho = re.sub(r"(?<![.;:\n])\n(?![\nIVX\d§])", " ", trecho)
        trecho = re.sub(r"\n{2,}", "\n", trecho)
        return re.sub(r"[ \t]{2,}", " ", trecho).strip() or None


class PlanaltoClient(FonteOficial):
    """Baixa o texto consolidado de normas federais no portal do Planalto."""

    nome = "Planalto"
    timeout = 45.0

    @property
    def client(self):  # type: ignore[override]
        cliente = super().client
        cliente.headers["User-Agent"] = NAVEGADOR
        return cliente

    async def obter_texto(self, citacao: CitacaoNorma) -> TextoNorma:
        """
        Baixa o texto consolidado da norma.

        Raises:
            SourceUnavailableError: nenhuma URL candidata respondeu.
            SourceEmptyError: a página respondeu, mas sem texto aproveitável.
        """
        candidatas = urls_candidatas(citacao)
        if not candidatas:
            raise SourceUnavailableError(
                self.nome, str(citacao), f"sem convenção de URL para o tipo {citacao.sigla!r}"
            )

        chave = f"texto:{citacao.sigla}:{citacao.numero}:{citacao.ano}"
        if (cache := self.ler_cache(chave)) is not None:
            return TextoNorma(**cache)

        erros: list[str] = []
        for url in candidatas:
            try:
                resposta = await self.requisitar("GET", url, descricao=str(citacao))
            except SourceUnavailableError as e:
                erros.append(f"{url.rsplit('/', 1)[-1]}: {e.detail}")
                # Um 404 numa candidata é esperado — não pode abrir o circuito
                # e impedir que a próxima seja tentada.
                self.breaker.reset()
                continue

            texto = limpar_html(resposta.content)
            if len(texto.split()) < 200:
                erros.append(f"{url.rsplit('/', 1)[-1]}: página com texto insuficiente")
                continue

            resultado = TextoNorma(titulo=str(citacao), texto=texto, url=url)
            self.gravar_cache(chave, resultado.__dict__)
            return resultado

        raise SourceEmptyError(self.nome, f"{citacao} — tentadas: {'; '.join(erros[:4])}")
