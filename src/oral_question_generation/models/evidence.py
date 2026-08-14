"""
Contratos de evidência: `EvidenceItem` e `EvidenceBundle`.

O bundle é o pacote de material probatório congelado **antes** da geração. A
Question Crew passa a receber o bundle, não uma busca livre — é o que garante
que a questão derive de material recuperado, e não do conhecimento pré-treinado
do modelo.

A regra central é a distinção entre três coisas que hoje se confundem:

- **descoberta**: sabemos que um documento existe (um snippet, um título).
- **recuperação**: temos o texto e o seu hash.
- **verificação**: conferimos que o texto é mesmo daquele processo/norma.

Snippet de busca nunca vira fonte verificada, e metadado processual nunca vira
fundamento jurídico. Um `EvidenceBundle` inválido é irrepresentável: os
invariantes são checados na construção, não em quem consome.
"""

from __future__ import annotations

import hashlib
import os
import re
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

SourceType = Literal[
    "judgment",  # inteiro teor de decisão
    "statute",  # norma
    "process_metadata",  # andamento/metadado processual — nunca é fundamento
    "official_news",  # notícia de portal oficial
    "corpus_chunk",  # trecho da base vetorial própria
    "secondary",  # qualquer fonte não oficial
]

AuthorityLevel = Literal[
    "official_primary",  # inteiro teor obtido de fonte oficial
    "official_metadata",  # dado oficial, mas não é fundamento jurídico
    "secondary",  # material derivado
]

VerificationStatus = Literal[
    "discovered",  # só sabemos que existe
    "retrieved",  # temos o texto e o hash
    "identity_verified",  # processo/tribunal/data conferem
    "content_verified",  # inteiro teor presente e conferido
    "rejected",  # descartado
]

# ADR-1 — política de evidência em dois níveis.
#
# `strict` exige que a âncora seja inteiro teor oficial verificado. É o destino.
# `corpus_anchored` aceita um chunk da base vetorial como âncora, porque é o que
# existe hoje: os chunks não têm URL oficial nem hash de origem. Aplicar `strict`
# antes dos clientes oficiais (Fase 3) faria o pipeline não produzir nada.
EvidencePolicy = Literal["corpus_anchored", "strict"]

POLITICA_PADRAO: EvidencePolicy = "corpus_anchored"

_JUDGMENT_TITLE = re.compile(
    r"^\s*(?:REsp|RE|AREsp|ADI|ADC|ADPF|ADO|HC|MS|AgInt|Rcl)\b",
    re.IGNORECASE,
)


def politica_vigente() -> EvidencePolicy:
    """Lê `EVIDENCE_POLICY` do ambiente, caindo para o padrão quando ausente."""
    valor = os.getenv("EVIDENCE_POLICY", POLITICA_PADRAO).strip().lower()
    return valor if valor in ("corpus_anchored", "strict") else POLITICA_PADRAO  # type: ignore[return-value]


def sha256_de(texto: str) -> str:
    """Hash canônico do conteúdo, usado para deduplicar e detectar alteração."""
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


class EvidenceItem(BaseModel):
    """
    Uma unidade de material probatório.

    `evidence_id` identifica o item dentro do bundle. Para chunks do corpus é a
    `referencia` (o julgado ou a norma), não o arquivo de origem: os relatórios
    de extração reúnem dezenas de julgados, e ancorar pelo arquivo deixaria
    passar precedentes sem relação.
    """

    evidence_id: str = Field(min_length=1, description="Identificador do item no bundle")
    source_type: SourceType
    authority_level: AuthorityLevel
    verification_status: VerificationStatus

    title: str = Field(default="", description="Título ou identificação legível")
    full_text: str = Field(default="", description="Texto recuperado")
    sha256: str = Field(default="", description="Hash do texto recuperado")

    official_url: str | None = Field(default=None, description="URL oficial, quando houver")
    tribunal: str | None = None
    process_number: str | None = None
    decision_date: date | None = None
    publication_date: date | None = None
    judging_body: str | None = None
    rapporteur: str | None = None

    discipline: str | None = None
    retrieved_at: datetime = Field(default_factory=datetime.now)
    supported_claims: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _preencher_e_validar(self) -> EvidenceItem:
        if self.full_text and not self.sha256:
            self.sha256 = sha256_de(self.full_text)

        # Metadado processual não é fundamento jurídico. O plano é explícito:
        # resultado agregado de API não pode ser promovido a fonte primária.
        if self.source_type == "process_metadata" and self.authority_level == "official_primary":
            raise ValueError(
                "process_metadata não pode ter authority_level='official_primary': "
                "metadado processual não é fundamento jurídico"
            )

        # Sem texto não há o que verificar: um snippet não vira fonte verificada.
        if (
            self.verification_status in ("content_verified", "identity_verified")
            and not self.full_text
        ):
            raise ValueError(
                f"verification_status='{self.verification_status}' exige full_text: "
                "descoberta não pode ser promovida a verificação"
            )

        # Fonte primária oficial precisa apontar para onde foi obtida.
        if self.authority_level == "official_primary" and not self.official_url:
            raise ValueError("authority_level='official_primary' exige official_url")

        return self

    @property
    def e_fonte_primaria_verificada(self) -> bool:
        """Serve de âncora sob a política `strict`."""
        return (
            self.authority_level == "official_primary"
            and self.verification_status == "content_verified"
        )

    @property
    def e_julgado(self) -> bool:
        """Whether this evidence identifies a judgment, including legacy RAG chunks."""
        return self.source_type == "judgment" or bool(_JUDGMENT_TITLE.search(self.title or ""))

    @property
    def palavras(self) -> int:
        return len(self.full_text.split())


class EvidenceBundle(BaseModel):
    """
    Pacote de evidências congelado para uma geração.

    Invariantes garantidos na construção:

    - há pelo menos um item;
    - `evidence_id` é único dentro do bundle;
    - `anchor_evidence_id` aponta para um item existente;
    - a âncora satisfaz a política vigente.
    """

    bundle_id: str = Field(min_length=1)
    discipline: str = Field(min_length=1)
    research_query: str = ""
    anchor_evidence_id: str = Field(min_length=1)
    items: list[EvidenceItem] = Field(min_length=1)
    rejected_items: list[EvidenceItem] = Field(default_factory=list)

    generated_at: datetime = Field(default_factory=datetime.now)
    research_model: str = ""
    policy: EvidencePolicy = Field(default_factory=politica_vigente)
    policy_version: str = "1.0"

    @model_validator(mode="after")
    def _validar_invariantes(self) -> EvidenceBundle:
        ids = [item.evidence_id for item in self.items]
        duplicados = {i for i in ids if ids.count(i) > 1}
        if duplicados:
            raise ValueError(f"evidence_id duplicado no bundle: {sorted(duplicados)}")

        if self.anchor_evidence_id not in ids:
            raise ValueError(
                f"anchor_evidence_id '{self.anchor_evidence_id}' não existe entre os itens: {ids}"
            )

        ancora = self.anchor
        if self.policy == "strict" and not ancora.e_fonte_primaria_verificada:
            raise ValueError(
                "política 'strict' exige âncora com authority_level='official_primary' "
                f"e verification_status='content_verified'; recebido "
                f"authority_level={ancora.authority_level!r}, "
                f"verification_status={ancora.verification_status!r}"
            )

        if not ancora.full_text.strip():
            raise ValueError("o item-âncora não pode ter full_text vazio")

        return self

    @property
    def anchor(self) -> EvidenceItem:
        """O item-âncora. Garantido existir pelos invariantes."""
        return next(i for i in self.items if i.evidence_id == self.anchor_evidence_id)

    @property
    def tem_fonte_primaria_oficial(self) -> bool:
        return any(i.authority_level == "official_primary" for i in self.items)

    @property
    def palavras_totais(self) -> int:
        return sum(i.palavras for i in self.items)

    def itens_por_nivel(self, nivel: AuthorityLevel) -> list[EvidenceItem]:
        return [i for i in self.items if i.authority_level == nivel]

    def resumo_auditoria(self) -> str:
        linhas = [
            f"📦 Bundle {self.bundle_id} | {self.discipline} | política={self.policy}",
            f"   âncora: {self.anchor.evidence_id} ({self.anchor.authority_level}, "
            f"{self.anchor.verification_status}, {self.anchor.palavras} palavras)",
            f"   {len(self.items)} item(ns), {self.palavras_totais} palavras, "
            f"{len(self.rejected_items)} rejeitado(s)",
        ]
        return "\n".join(linhas)
