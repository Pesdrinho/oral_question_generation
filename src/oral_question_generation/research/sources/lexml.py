"""
Cliente LexML (SRU).

Estado verificado: o endpoint `https://www.lexml.gov.br/busca/SRU` está atrás
de uma verificação anti-bot do Senado Federal. Uma requisição HTTP comum recebe
HTTP 200 com uma página HTML de desafio, não o XML SRU — o que é pior do que um
erro, porque um parser ingênuo trataria o HTML como resposta válida.

O cliente abaixo implementa o protocolo corretamente e **detecta o desafio**,
levantando `SourceUnavailableError` em vez de devolver lixo. Enquanto o acesso
programático não estiver liberado, a legislação continua vindo do corpus
próprio; superar o desafio exigiria navegador com sessão, o que pertence à
extensão de escopo e não à v1.0.
"""

from __future__ import annotations

import re
from typing import Any
from xml.etree import ElementTree

from ...models.evidence import EvidenceItem
from ...tools.exceptions import SourceUnavailableError
from .base import FonteOficial

BASE = "https://www.lexml.gov.br/busca/SRU"

NS = {
    "srw": "http://www.loc.gov/zing/srw/",
    "dc": "http://purl.org/dc/elements/1.1/",
    "srw_dc": "info:srw/schema/1/dc-v1.1",
}

# Marcas da página de desafio devolvida no lugar do XML.
MARCAS_DESAFIO = ("Verificação de segurança", "<!DOCTYPE html", "<html")


def _texto(elemento: Any, caminho: str) -> str:
    achado = elemento.find(caminho, NS)
    return (achado.text or "").strip() if achado is not None and achado.text else ""


def registro_para_evidencia(registro: Any, discipline: str | None = None) -> EvidenceItem:
    """
    Converte um registro SRU em `EvidenceItem`.

    O SRU devolve metadados Dublin Core, não o texto da norma. Por isso o item
    nasce como `discovered`: sabemos que a norma existe e onde encontrá-la, mas
    não temos o conteúdo — e descoberta não pode ser promovida a verificação.
    """
    titulo = _texto(registro, ".//dc:title")
    urn = _texto(registro, ".//dc:identifier")
    descricao = _texto(registro, ".//dc:description")
    data = _texto(registro, ".//dc:date")

    return EvidenceItem(
        evidence_id=f"LEXML:{urn or titulo[:60]}",
        source_type="statute",
        authority_level="official_metadata",
        verification_status="discovered",
        title=titulo or urn,
        full_text=descricao,
        official_url=f"https://www.lexml.gov.br/urn/{urn}" if urn else "https://www.lexml.gov.br/",
        discipline=discipline,
        metadata={"urn": urn, "data": data, "fonte": "lexml"},
    )


class LexMLClient(FonteOficial):
    """Consulta o catálogo LexML pelo protocolo SRU."""

    nome = "LexML"

    async def buscar_normas(
        self,
        termos: str,
        *,
        limite: int = 5,
        discipline: str | None = None,
    ) -> list[EvidenceItem]:
        """
        Busca normas por termo livre.

        Raises:
            SourceUnavailableError: desafio anti-bot, XML inválido ou fonte fora.
            SourceEmptyError: a consulta não retornou registros.
        """
        params = {
            "operation": "searchRetrieve",
            "version": "1.1",
            "query": termos,
            "maximumRecords": str(limite),
        }
        chave = f"sru:{termos}:{limite}"

        if (cache := self.ler_cache(chave)) is not None:
            corpo = cache
        else:
            resposta = await self.requisitar("GET", BASE, descricao=termos, params=params)
            corpo = resposta.text
            if not self._e_desafio(corpo):
                self.gravar_cache(chave, corpo)

        if self._e_desafio(corpo):
            raise SourceUnavailableError(
                self.nome,
                termos,
                "endpoint respondeu com página de verificação anti-bot em vez de XML SRU",
            )

        try:
            raiz = ElementTree.fromstring(corpo)
        except ElementTree.ParseError as e:
            raise SourceUnavailableError(self.nome, termos, f"XML inválido: {e}") from e

        registros = raiz.findall(".//srw:record", NS)
        self.exigir_resultados(registros, fonte=self.nome, consulta=termos)

        return [registro_para_evidencia(r, discipline) for r in registros[:limite]]

    @staticmethod
    def _e_desafio(corpo: str) -> bool:
        """Detecta a página de desafio; sem isto, o HTML viraria 'resultado'."""
        amostra = corpo[:2000]
        return any(marca in amostra for marca in MARCAS_DESAFIO) and not re.search(
            r"<\s*(srw:)?searchRetrieveResponse", amostra
        )
