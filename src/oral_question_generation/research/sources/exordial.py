"""
Cliente da API pública de jurisprudência da Exordial (v2).

Contrato verificado em 02/12/2026 na documentação e no OpenAPI
(`Exordial Public Jurisprudence API 0.1.0`):

    GET /api/v2/public/tribunals                                  catálogo, grátis
    GET /api/v2/public/tribunals/{code}/jurisprudencias?q=...      busca, 1 crédito
    GET /api/v2/public/tribunals/{code}/jurisprudencias/{id}       detalhe, 1 crédito

A busca é por relevância **na ementa**, devolve até 20 itens e não pagina
(`page > 1` volta vazio). Consulta curta é recusada com 422 ("use três ou mais
palavras, combinando tema e fato"). Cobra só resposta 200 — inclusive busca que
volta sem itens.

Cobrança em **créditos**: a primeira chamada real (02/12/2026) devolveu
`X-Credits-Charged: 1` e `X-Credit-Cost-Per-Unit: 1` por busca. A documentação
fala em R$ 0,15 por chamada; o valor em reais de um crédito depende do pacote
comprado. O cliente conta créditos, não reais.

**Nível de autoridade.** A Exordial é agregador e devolve ementa, não inteiro
teor nem link oficial. Os itens nascem `secondary` + `retrieved`, como os da
jurisprudencias.ai: fonte oficial com inteiro teor verificado continua vencendo
a disputa por âncora. Os termos de uso (28/05/2026) vedam apresentar o conteúdo
como posição oficial do tribunal — daí o rótulo explícito em `metadata`.

Este módulo não importa CrewAI: é copiado para o serviço subjetivo.
"""

from __future__ import annotations

import os
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import httpx

from ...models.evidence import EvidenceItem
from ...tools.exceptions import SourceEmptyError, SourceUnavailableError
from .base import FonteOficial

BASE = "https://jurisprudencia.exordial.ai/api/v2/public"

VARIAVEL_TOKEN = "EXORDIAL_API_KEY"

# O catálogo muda pouco e é grátis; a busca e o detalhe custam e se repetem em
# variantes do mesmo recorte. Um dia de TTL nos dois.
TTL_CACHE_SEGUNDOS = 24 * 3600

# A API recusa consulta com menos de três palavras. Mandar e receber 422 não
# custa crédito, mas gasta uma tentativa do orçamento e latência.
MIN_PALAVRAS_CONSULTA = 3

# Rótulo que acompanha todo julgado vindo desta fonte (termos de uso).
ROTULO_CONTEUDO = "ementa recuperada de agregador (Exordial); não é inteiro teor nem texto oficial"

# Motivos de falha, para o orquestrador decidir se aciona a reserva.
# Vazio nunca está aqui: vazio é informação, não falha.
INDISPONIVEL = "indisponivel"
SEM_SALDO = "sem_saldo"
CREDENCIAL = "credencial"
LIMITE_TAXA = "limite_taxa"
CONSULTA_INVALIDA = "consulta_invalida"
TRIBUNAL_FORA_DO_CATALOGO = "tribunal_fora_do_catalogo"

# Falhas em que outra fonte pode responder a mesma pergunta. Consulta inválida
# fica de fora: a reserva receberia a mesma consulta ruim.
MOTIVOS_QUE_ACIONAM_RESERVA = frozenset(
    {INDISPONIVEL, SEM_SALDO, CREDENCIAL, LIMITE_TAXA, TRIBUNAL_FORA_DO_CATALOGO}
)


class ExordialError(SourceUnavailableError):
    """Falha da Exordial com o motivo classificado e o status HTTP, se houver."""

    def __init__(self, query: str, detail: str, *, motivo: str, status: int | None = None) -> None:
        self.motivo = motivo
        self.status = status
        super().__init__("Exordial", query, detail)


def _token() -> str:
    return (os.getenv(VARIAVEL_TOKEN) or "").strip()


def _para_data(valor: Any) -> date | None:
    texto = str(valor or "").strip()[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
        return None
    try:
        return datetime.strptime(texto, "%Y-%m-%d").date()
    except ValueError:
        return None


def _numero(valor: str | None, tipo: type = float) -> Any:
    if valor is None or valor == "":
        return None
    try:
        return tipo(valor)
    except ValueError:
        return None


def palavras_de_conteudo(consulta: str) -> int:
    """Palavras que contam para o mínimo da API (sem operadores nem pontuação)."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", consulta or "") if not unicodedata.combining(c)
    )
    tokens = re.findall(r"[a-z0-9]+", sem_acento.lower())
    return sum(1 for t in tokens if t not in {"or", "and", "not"})


@dataclass
class ConsumoExordial:
    """Cobrança e limite lidos dos cabeçalhos da última resposta."""

    creditos_cobrados: float | None = None
    custo_por_unidade: float | None = None
    unidades_cobradas: int | None = None
    limite: int | None = None
    restante: int | None = None
    reinicia_em: int | None = None

    def para_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None}


def jurisprudencia_para_evidencia(
    item: dict[str, Any],
    *,
    tribunal: str,
    discipline: str | None = None,
    detalhe: bool = False,
) -> EvidenceItem:
    """Converte um item da busca ou do detalhe em `EvidenceItem`."""
    numero = str(item.get("numero_numero") or "").strip()
    ementa = str(item.get("ementa") or "").strip()
    sigla = str(item.get("tribunal") or tribunal).strip().upper()
    orgao = str(item.get("departamento_do_tribunal") or "").strip()
    relator = str(item.get("nome_do_julgador") or "").strip()
    identificador = item.get("id")

    titulo = f"{sigla} {numero}".strip() if numero else f"{sigla} (Exordial #{identificador})"
    adicionais = {
        str(campo.get("name")): campo.get("value")
        for campo in item.get("additional_fields") or []
        if isinstance(campo, dict) and campo.get("name")
    }
    return EvidenceItem(
        evidence_id=f"EXORDIAL:{sigla}:{numero or identificador}",
        source_type="judgment",
        authority_level="secondary",
        verification_status="retrieved" if ementa else "discovered",
        title=titulo,
        full_text=ementa,
        official_url=None,
        tribunal=sigla,
        process_number=numero or None,
        publication_date=_para_data(item.get("data_publicacao")),
        judging_body=orgao or None,
        rapporteur=relator or None,
        discipline=discipline,
        metadata={
            "fonte": "exordial",
            "exordial_id": identificador,
            "tribunal_code": str(item.get("tribunal_code") or tribunal).lower(),
            "collection_key": item.get("collection_key"),
            "instancia": item.get("instancia"),
            "content_scope": "ementa_integral" if detalhe else "ementa_listagem",
            "rotulo": ROTULO_CONTEUDO,
            "dedupe_key": item.get("dedupe_key"),
            "additional_fields": adicionais or None,
        },
    )


class ExordialClient(FonteOficial):
    """Busca jurisprudência na API pública da Exordial."""

    nome = "Exordial"
    timeout = 20.0
    # Retry em 5xx/timeout pode virar cobrança se a resposta tiver chegado ao
    # servidor. Uma segunda tentativa, no máximo.
    tentativas = 2

    def __init__(self, *args: Any, token: str | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.token = token if token is not None else _token()
        self.consumo = ConsumoExordial()
        # Chamadas faturáveis (busca e detalhe) que receberam 200 da rede.
        self.chamadas_faturaveis = 0
        self.creditos_cobrados = 0.0

    @property
    def configurado(self) -> bool:
        return bool(self.token)

    def _cabecalhos(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}

    # ------------------------------------------------------------------ cache

    def _ler_cache_valido(self, chave: str) -> Any | None:
        registro = self.ler_cache(chave)
        if not isinstance(registro, dict) or "em" not in registro:
            return None
        if time.time() - float(registro["em"]) > TTL_CACHE_SEGUNDOS:
            return None
        return registro.get("dados")

    def _gravar_cache_com_ttl(self, chave: str, dados: Any) -> None:
        self.gravar_cache(chave, {"em": time.time(), "dados": dados})

    # ------------------------------------------------------------------- http

    def _registrar_consumo(self, resposta: httpx.Response) -> None:
        h = resposta.headers
        self.consumo = ConsumoExordial(
            creditos_cobrados=_numero(h.get("X-Credits-Charged")),
            custo_por_unidade=_numero(h.get("X-Credit-Cost-Per-Unit")),
            unidades_cobradas=_numero(h.get("X-Billable-Units"), int),
            limite=_numero(h.get("X-RateLimit-Limit"), int),
            restante=_numero(h.get("X-RateLimit-Remaining"), int),
            reinicia_em=_numero(h.get("X-RateLimit-Reset"), int),
        )
        if self.consumo.creditos_cobrados:
            self.creditos_cobrados += self.consumo.creditos_cobrados

    @staticmethod
    def _detalhe_do_corpo(resposta: httpx.Response) -> str:
        try:
            corpo = resposta.json()
        except ValueError:
            return resposta.text[:160]
        detalhe = corpo.get("detail") if isinstance(corpo, dict) else None
        if isinstance(detalhe, list):
            detalhe = "; ".join(str(d.get("msg", d)) for d in detalhe if isinstance(d, dict))
        return str(detalhe or corpo)[:200]

    async def _get(
        self,
        caminho: str,
        *,
        descricao: str,
        params: dict[str, Any] | None = None,
        autenticado: bool = True,
        faturavel: bool = False,
    ) -> Any:
        """
        GET com classificação de erro própria.

        Não usa `FonteOficial.requisitar`: 401, 402, 422 e 429 precisam chegar
        ao orquestrador com o motivo (decide se aciona a reserva), não como
        "HTTP 4xx" genérico.
        """
        if autenticado and not self.configurado:
            raise ExordialError(
                descricao, f"chave ausente — defina {VARIAVEL_TOKEN}", motivo=CREDENCIAL
            )
        if self.breaker.aberto:
            raise ExordialError(
                descricao,
                f"circuito aberto por mais {self.breaker.segundos_restantes:.0f}s",
                motivo=INDISPONIVEL,
            )

        cabecalhos = self._cabecalhos() if autenticado else {"Accept": "application/json"}
        ultimo: ExordialError | None = None
        for tentativa in range(self.tentativas):
            try:
                self.chamadas_rede += 1
                resposta = await self.client.get(
                    f"{BASE}{caminho}", params=params or {}, headers=cabecalhos
                )
            except httpx.TimeoutException:
                ultimo = ExordialError(
                    descricao, f"sem resposta em {self.timeout:.0f}s", motivo=INDISPONIVEL
                )
            except httpx.HTTPError as e:
                ultimo = ExordialError(descricao, str(e)[:160], motivo=INDISPONIVEL)
            else:
                status = resposta.status_code
                self._registrar_consumo(resposta)
                if status == 200:
                    self.breaker.registrar_sucesso()
                    if faturavel:
                        self.chamadas_faturaveis += 1
                    try:
                        return resposta.json()
                    except ValueError as e:
                        raise ExordialError(
                            descricao, f"resposta não é JSON: {e}", motivo=INDISPONIVEL
                        ) from e
                detalhe = self._detalhe_do_corpo(resposta)
                if status == 401:
                    raise ExordialError(
                        descricao, f"HTTP 401: {detalhe}", motivo=CREDENCIAL, status=401
                    )
                if status == 402:
                    raise ExordialError(
                        descricao,
                        f"HTTP 402 saldo insuficiente: {detalhe}",
                        motivo=SEM_SALDO,
                        status=402,
                    )
                if status == 422:
                    raise ExordialError(
                        descricao, f"HTTP 422: {detalhe}", motivo=CONSULTA_INVALIDA, status=422
                    )
                if status == 404:
                    raise SourceEmptyError(self.nome, descricao)
                if status == 429:
                    reinicio = self.consumo.reinicia_em
                    # Não insiste: o limite é da janela, e esperar dentro da
                    # geração só aumenta a latência.
                    raise ExordialError(
                        descricao,
                        "HTTP 429 limite de taxa excedido"
                        + (f" (reinicia em {reinicio})" if reinicio else ""),
                        motivo=LIMITE_TAXA,
                        status=429,
                    )
                ultimo = ExordialError(
                    descricao, f"HTTP {status}: {detalhe}", motivo=INDISPONIVEL, status=status
                )

            if tentativa < self.tentativas - 1:
                await self._esperar(0.5 * (2**tentativa))

        self.breaker.registrar_falha()
        assert ultimo is not None
        raise ultimo

    # ---------------------------------------------------------------- catálogo

    async def listar_tribunais(self) -> list[dict[str, Any]]:
        """Catálogo de tribunais habilitados (grátis, sem chave)."""
        chave = "tribunais"
        if (cache := self._ler_cache_valido(chave)) is not None:
            return cache
        dados = await self._get("/tribunals", descricao="tribunais", autenticado=False)
        itens = dados.get("items") if isinstance(dados, dict) else None
        itens = itens if isinstance(itens, list) else []
        self._gravar_cache_com_ttl(chave, itens)
        return itens

    async def codigos_habilitados(self) -> set[str]:
        tribunais = await self.listar_tribunais()
        return {str(t.get("code", "")).lower() for t in tribunais if t.get("code")}

    # ------------------------------------------------------------------ busca

    async def buscar_decisoes(
        self,
        consulta: str,
        *,
        tribunal: str = "stj",
        limite: int = 10,
        discipline: str | None = None,
        **_ignorados: Any,
    ) -> list[EvidenceItem]:
        """
        Busca por relevância na ementa.

        Aceita e ignora os filtros da jurisprudencias.ai (datas, ordenação,
        página): a Exordial não os tem, e a interface comum deixa o orquestrador
        trocar de fonte sem mudar a chamada.

        Raises:
            ExordialError: chave, saldo, limite de taxa, consulta curta ou fonte fora.
            SourceEmptyError: a busca respondeu sem resultados.
        """
        consulta = " ".join((consulta or "").split())
        if not consulta:
            raise ValueError("consulta vazia para a Exordial")
        if palavras_de_conteudo(consulta) < MIN_PALAVRAS_CONSULTA:
            # Recusa local: a API devolveria 422 de qualquer forma.
            raise ExordialError(
                consulta,
                f"consulta com menos de {MIN_PALAVRAS_CONSULTA} palavras de conteúdo",
                motivo=CONSULTA_INVALIDA,
            )
        tribunal = tribunal.lower()
        chave = f"busca:{tribunal}:{consulta.lower()}"
        if (cache := self._ler_cache_valido(chave)) is not None:
            itens = cache
        else:
            dados = await self._get(
                f"/tribunals/{tribunal}/jurisprudencias",
                descricao=consulta,
                params={"q": consulta},
                faturavel=True,
            )
            itens = dados.get("items") if isinstance(dados, dict) else None
            itens = itens if isinstance(itens, list) else []
            self._gravar_cache_com_ttl(chave, itens)

        if not itens:
            raise SourceEmptyError(self.nome, consulta)
        return [
            jurisprudencia_para_evidencia(i, tribunal=tribunal, discipline=discipline)
            for i in itens[:limite]
        ]

    async def consultar_decisao(
        self,
        identificador: str | int,
        *,
        tribunal: str = "stj",
        discipline: str | None = None,
    ) -> EvidenceItem:
        """
        Detalhe pelo ID da Exordial (o da listagem), com a ementa integral.

        Diferente da jurisprudencias.ai, a chave é o ID numérico da base. Recebendo
        algo que não é inteiro, procura pelo número do processo na rota de busca.
        """
        tribunal = tribunal.lower()
        texto = str(identificador).strip()
        if texto.isdigit():
            chave = f"detalhe:{tribunal}:{texto}"
            if (cache := self._ler_cache_valido(chave)) is not None:
                item = cache
            else:
                item = await self._get(
                    f"/tribunals/{tribunal}/jurisprudencias/{texto}",
                    descricao=f"{tribunal}#{texto}",
                    faturavel=True,
                )
                if not isinstance(item, dict) or not item:
                    raise SourceEmptyError(self.nome, texto)
                self._gravar_cache_com_ttl(chave, item)
            return jurisprudencia_para_evidencia(
                item, tribunal=tribunal, discipline=discipline, detalhe=True
            )

        chave = f"processo:{tribunal}:{texto}"
        if (cache := self._ler_cache_valido(chave)) is not None:
            itens = cache
        else:
            dados = await self._get(
                f"/tribunals/{tribunal}/jurisprudencias",
                descricao=texto,
                params={"process_number": texto},
                faturavel=True,
            )
            itens = dados.get("items") if isinstance(dados, dict) else None
            itens = itens if isinstance(itens, list) else []
            self._gravar_cache_com_ttl(chave, itens)
        if not itens:
            raise SourceEmptyError(self.nome, texto)
        return jurisprudencia_para_evidencia(itens[0], tribunal=tribunal, discipline=discipline)
