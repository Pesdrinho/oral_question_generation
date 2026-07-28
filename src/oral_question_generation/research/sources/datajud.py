"""
Cliente da API Pública do DataJud (CNJ).

Ponto que define o papel desta fonte: o DataJud publica **metadados
processuais** — classe, assuntos, órgão julgador, movimentos —, não o inteiro
teor das decisões. Por isso todo item nasce como
`source_type="process_metadata"` e `authority_level="official_metadata"`, e o
contrato de `EvidenceItem` proíbe promovê-lo a `official_primary`.

Serve para confirmar a existência e a identidade de um processo. Não serve como
fundamento jurídico: é a diferença entre saber que um recurso existe e saber o
que ele decidiu.

A API expõe uma interface Elasticsearch por tribunal
(`/api_publica_{tribunal}/_search`) e exige `Authorization: APIKey <chave>`.
A chave pública é divulgada pelo CNJ e rotacionada periodicamente; configure-a
em `DATAJUD_API_KEY`.
"""

from __future__ import annotations

import os
from datetime import date, datetime
from typing import Any

from ...models.evidence import EvidenceItem
from ...tools.exceptions import SourceUnavailableError
from .base import FonteOficial

BASE = "https://api-publica.datajud.cnj.jus.br"

# Aliases dos índices por tribunal.
TRIBUNAIS = {
    "STJ": "api_publica_stj",
    "TST": "api_publica_tst",
    "TSE": "api_publica_tse",
    "STM": "api_publica_stm",
    "TRF1": "api_publica_trf1",
    "TRF2": "api_publica_trf2",
    "TRF3": "api_publica_trf3",
    "TRF4": "api_publica_trf4",
    "TRF5": "api_publica_trf5",
    "TRF6": "api_publica_trf6",
}


def _para_data(valor: Any) -> date | None:
    texto = str(valor or "").strip()
    if not texto:
        return None
    for formato in (
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(texto[:26] if "." in texto else texto, formato).date()
        except ValueError:
            continue
    return None


def processo_para_evidencia(fonte: dict[str, Any], tribunal: str) -> EvidenceItem:
    """
    Converte um processo do DataJud em `EvidenceItem`.

    `verification_status="identity_verified"` é o teto possível aqui: a
    identidade do processo é confirmável, o mérito não — não há inteiro teor.
    """
    numero = str(fonte.get("numeroProcesso") or "").strip()
    classe = (fonte.get("classe") or {}).get("nome", "")
    orgao = (fonte.get("orgaoJulgador") or {}).get("nome", "")
    assuntos = [a.get("nome", "") for a in (fonte.get("assuntos") or []) if a.get("nome")]

    # O "texto" aqui é descritivo e serve para auditoria, nunca para citação.
    descricao = "\n".join(
        parte
        for parte in [
            f"Processo: {numero}" if numero else "",
            f"Classe: {classe}" if classe else "",
            f"Órgão julgador: {orgao}" if orgao else "",
            f"Assuntos: {', '.join(assuntos)}" if assuntos else "",
            f"Movimentos registrados: {len(fonte.get('movimentos') or [])}",
        ]
        if parte
    )

    return EvidenceItem(
        evidence_id=f"DATAJUD:{tribunal}:{numero or fonte.get('id', '')}",
        source_type="process_metadata",
        authority_level="official_metadata",
        verification_status="identity_verified" if numero else "discovered",
        title=f"{classe} {numero}".strip() or numero,
        full_text=descricao,
        official_url=f"{BASE}/{TRIBUNAIS.get(tribunal, '')}/_search",
        tribunal=tribunal,
        process_number=numero or None,
        decision_date=_para_data(fonte.get("dataAjuizamento")),
        judging_body=orgao or None,
        metadata={
            "assuntos": assuntos,
            "grau": fonte.get("grau"),
            "nivel_sigilo": fonte.get("nivelSigilo"),
            "total_movimentos": len(fonte.get("movimentos") or []),
            "fonte": "datajud",
            # Registro explícito para quem for consumir o item mais adiante.
            "aviso": "metadado processual — não é fundamento jurídico",
        },
    )


class DataJudClient(FonteOficial):
    """Consulta metadados processuais na API Pública do CNJ."""

    nome = "DataJud"

    def __init__(self, api_key: str | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.api_key = api_key or os.getenv("DATAJUD_API_KEY", "")

    @property
    def configurado(self) -> bool:
        return bool(self.api_key)

    async def buscar_processos(
        self,
        *,
        tribunal: str = "STJ",
        numero_processo: str | None = None,
        classe: str | None = None,
        limite: int = 5,
    ) -> list[EvidenceItem]:
        """
        Busca processos por número ou classe.

        Raises:
            SourceUnavailableError: sem chave configurada ou fonte fora do ar.
            SourceEmptyError: a consulta não retornou processos.
        """
        indice = TRIBUNAIS.get(tribunal.upper())
        if indice is None:
            raise ValueError(
                f"tribunal não coberto: {tribunal!r}. Disponíveis: {', '.join(sorted(TRIBUNAIS))}"
            )

        consulta = numero_processo or classe or "*"
        if not self.configurado:
            raise SourceUnavailableError(
                self.nome,
                consulta,
                "DATAJUD_API_KEY não configurada — a chave pública do CNJ é rotacionada "
                "periodicamente e precisa ser obtida na documentação vigente",
            )

        if numero_processo:
            query: dict[str, Any] = {"match": {"numeroProcesso": numero_processo}}
        elif classe:
            query = {"match": {"classe.nome": classe}}
        else:
            query = {"match_all": {}}

        payload = {"size": limite, "query": query}
        chave_cache = f"{indice}:{consulta}:{limite}"

        if (cache := self.ler_cache(chave_cache)) is not None:
            dados = cache
        else:
            resposta = await self.requisitar(
                "POST",
                f"{BASE}/{indice}/_search",
                descricao=consulta,
                json=payload,
                headers={
                    "Authorization": f"APIKey {self.api_key}",
                    "Content-Type": "application/json",
                },
            )
            try:
                dados = resposta.json()
            except ValueError as e:
                raise SourceUnavailableError(self.nome, consulta, "resposta ilegível") from e
            self.gravar_cache(chave_cache, dados)

        hits = ((dados.get("hits") or {}).get("hits")) or []
        self.exigir_resultados(hits, fonte=self.nome, consulta=consulta)

        return [
            processo_para_evidencia(h.get("_source") or {}, tribunal.upper()) for h in hits[:limite]
        ]
