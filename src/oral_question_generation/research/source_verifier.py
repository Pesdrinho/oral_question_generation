"""
Verificação de fontes.

Implementa a escada que sustenta todo o resto do desenho:

    discovered → retrieved → identity_verified → content_verified

Cada degrau exige evidência concreta e **nenhum pode ser pulado**. As duas
regras que o plano trata como invioláveis são checadas aqui:

- snippet de busca nunca vira fonte verificada;
- metadado processual nunca vira fundamento jurídico.

A promoção é sempre explícita e devolve um item novo — o verificador não muda
o que recebeu, para que o estado anterior continue auditável.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..models.evidence import EvidenceItem, VerificationStatus, sha256_de

# Palavras mínimas para considerar que há inteiro teor, e não um resumo.
MINIMO_PALAVRAS_CONTEUDO = 100

ORDEM: dict[VerificationStatus, int] = {
    "rejected": -1,
    "discovered": 0,
    "retrieved": 1,
    "identity_verified": 2,
    "content_verified": 3,
}


@dataclass
class ResultadoVerificacao:
    """O que a verificação concluiu, e por quê."""

    item: EvidenceItem
    status_anterior: VerificationStatus
    status_final: VerificationStatus
    motivos: list[str] = field(default_factory=list)

    @property
    def promovido(self) -> bool:
        return ORDEM[self.status_final] > ORDEM[self.status_anterior]

    @property
    def rejeitado(self) -> bool:
        return self.status_final == "rejected"


def _normalizar(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "")).strip().lower()


def verificar_recuperacao(item: EvidenceItem) -> tuple[bool, str]:
    """Há texto e hash? É o degrau `retrieved`."""
    if not item.full_text.strip():
        return False, "sem texto recuperado"
    if not item.sha256:
        return False, "sem hash do conteúdo"
    if item.sha256 != sha256_de(item.full_text):
        return False, "hash não corresponde ao texto (conteúdo alterado após a recuperação)"
    return True, "texto recuperado e íntegro"


def verificar_identidade(
    item: EvidenceItem,
    *,
    process_number: str | None = None,
    tribunal: str | None = None,
) -> tuple[bool, str]:
    """
    Os dados de identificação conferem? É o degrau `identity_verified`.

    Quando o chamador informa número de processo ou tribunal esperados, ambos
    precisam bater — é assim que se detecta ter recuperado o julgado errado.
    """
    if not item.process_number and not item.official_url:
        return False, "sem número de processo nem URL oficial que permita identificar"

    if process_number:
        esperado = re.sub(r"\D", "", process_number)
        obtido = re.sub(r"\D", "", item.process_number or "")
        if esperado and obtido and esperado != obtido:
            return (
                False,
                f"número de processo diverge: esperado {process_number}, obtido {item.process_number}",
            )

    if tribunal and item.tribunal and tribunal.upper() != item.tribunal.upper():
        return False, f"tribunal diverge: esperado {tribunal}, obtido {item.tribunal}"

    return True, "identidade conferida"


def verificar_conteudo(item: EvidenceItem) -> tuple[bool, str]:
    """
    Há inteiro teor suficiente? É o degrau `content_verified`.

    O limite existe para impedir que um resumo de duas linhas seja tratado como
    fundamento — a raiz do problema de lastro que motivou usar fontes oficiais.
    """
    escopo = str(item.metadata.get("content_scope") or "").strip().lower()
    if escopo in {"excerpt", "summary", "summary_or_excerpt"}:
        return False, (
            "conteúdo identificado como resumo/trecho; não equivale ao inteiro teor "
            "mesmo quando supera o limite mínimo de palavras"
        )

    palavras = item.palavras
    if palavras < MINIMO_PALAVRAS_CONTEUDO:
        return False, (
            f"conteúdo insuficiente: {palavras} palavras "
            f"(mínimo {MINIMO_PALAVRAS_CONTEUDO} para valer como fundamento)"
        )
    return True, f"conteúdo suficiente ({palavras} palavras)"


def verificar(
    item: EvidenceItem,
    *,
    process_number: str | None = None,
    tribunal: str | None = None,
) -> ResultadoVerificacao:
    """
    Sobe o item o máximo que a evidência permitir.

    Nunca rebaixa um item já verificado por outro caminho, e nunca promove
    além do que o tipo da fonte autoriza.
    """
    anterior = item.verification_status
    motivos: list[str] = []
    alcancado: VerificationStatus = "discovered"

    ok, motivo = verificar_recuperacao(item)
    motivos.append(motivo)
    integridade_quebrada = not ok and "hash não corresponde" in motivo
    if ok:
        alcancado = "retrieved"

        ok, motivo = verificar_identidade(item, process_number=process_number, tribunal=tribunal)
        motivos.append(motivo)
        if not ok and process_number:
            # Divergência de identidade é rejeição: recuperamos outro documento.
            return ResultadoVerificacao(
                item=item.model_copy(update={"verification_status": "rejected"}),
                status_anterior=anterior,
                status_final="rejected",
                motivos=motivos,
            )
        if ok:
            alcancado = "identity_verified"

            ok, motivo = verificar_conteudo(item)
            motivos.append(motivo)
            if ok:
                alcancado = "content_verified"

    # Metadado processual descreve o processo, não o que foi decidido: por mais
    # completo que esteja, não sobe a fundamento.
    if item.source_type == "process_metadata" and ORDEM[alcancado] > ORDEM["identity_verified"]:
        alcancado = "identity_verified"
        motivos.append("metadado processual não pode alcançar content_verified")

    # Não rebaixar quem já chegou mais longe por outra via — salvo quando a
    # integridade do conteúdo falhou. Hash divergente significa que o texto
    # mudou depois de recuperado: preservar a verificação anterior seria
    # atestar um conteúdo que já não é o que foi conferido.
    if ORDEM[anterior] > ORDEM[alcancado]:
        if integridade_quebrada:
            motivos.append(
                f"rebaixado de '{anterior}': integridade do conteúdo falhou e "
                "a verificação anterior não vale para o texto atual"
            )
        else:
            alcancado = anterior
            motivos.append(f"mantido em '{anterior}': verificação anterior era mais forte")

    return ResultadoVerificacao(
        item=item.model_copy(update={"verification_status": alcancado}),
        status_anterior=anterior,
        status_final=alcancado,
        motivos=motivos,
    )


def verificar_lote(
    itens: list[EvidenceItem],
    *,
    tribunal: str | None = None,
) -> tuple[list[EvidenceItem], list[EvidenceItem]]:
    """Verifica vários itens, separando aprovados de rejeitados."""
    aprovados: list[EvidenceItem] = []
    rejeitados: list[EvidenceItem] = []

    for item in itens:
        resultado = verificar(item, tribunal=tribunal)
        (rejeitados if resultado.rejeitado else aprovados).append(resultado.item)

    return aprovados, rejeitados
