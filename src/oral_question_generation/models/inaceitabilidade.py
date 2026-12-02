"""
Modelo de Inaceitabilidade — falhas de qualidade jurídica.

Diferente de `ErrorFlags` (falhas técnicas: timeout, parsing, etc.),
este módulo rastreia falhas que tornam a questão **juridicamente
inaceitável**, conforme rubrica acordada com o advogado responsável.

Cada flag carrega:
- código padronizado (enum)
- descrição legível
- evidência concreta (trecho ou citação que disparou a flag)
- severidade (informativo, bloqueante)
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class InaceitabilidadeCodigo(str, Enum):
    """Códigos padronizados de falha jurídica."""

    MULTI_SOURCE_MIX = "multi_source_mix"
    """A questão cita mais de um julgado/lei/doutrina como base, sem
    delimitação clara. Viola o princípio da fonte única."""

    UNVERIFIED_CITATION = "unverified_citation"
    """Citação (art./Súmula/Tema/Informativo) aparece no padrão de
    resposta mas não consta em nenhum documento recuperado pelo RAG.
    Forte indício de alucinação."""

    REVOKED_LAW_USE = "revoked_law_use"
    """Dispositivo revogado citado sem sinalizar a sucessão, ou
    citado em conjunto com a norma revogadora como se ambas vigentes."""

    OFF_TOPIC_DISCIPLINE = "off_topic_discipline"
    """Conteúdo aborda disciplina diferente da declarada."""

    SPOILER_IN_ENUNCIADO = "spoiler_in_enunciado"
    """Texto de apoio ou perguntas contém termos que revelam a resposta
    (detectado pelo EnunciadoValidator)."""

    META_DESCRIPTION = "meta_description"
    """Resposta contém metalinguagem ('este padrão visa…', 'a resposta
    aborda…') em vez do conteúdo direto."""

    RAG_BURRO = "rag_burro"
    """Trecho do RAG colado sem elaboração/contextualização — uso
    'burro' do conteúdo recuperado."""

    NO_ANCHOR_RESPECTED = "no_anchor_respected"
    """A resposta não está ancorada no documento principal selecionado,
    contradizendo a estratégia de fonte única."""

    RAG_NOT_USED = "rag_not_used"
    """A geração foi concluída sem nenhuma chamada RAG. A questão foi
    construída integralmente do conhecimento pré-treinado do LLM —
    altíssimo risco de alucinação. Inaceitável por definição."""

    DOCUMENT_SCOPE_EXTRAPOLATION = "document_scope_extrapolation"
    """Pergunta, resposta ou quesito exige tema, regime, precedente ou
    fundamento que não aparece no documento-âncora recuperado."""


class Severidade(str, Enum):
    """Severidade de uma inaceitabilidade."""

    INFO = "info"  # observação — não invalida
    WARNING = "warning"  # provável problema — revisar antes de aprovar
    BLOQUEANTE = "bloqueante"  # inaceitável — reprovar e regerar


class InaceitabilidadeFlag(BaseModel):
    """Uma única ocorrência de falha jurídica."""

    codigo: InaceitabilidadeCodigo = Field(description="Código padronizado")
    descricao: str = Field(description="Descrição legível para o revisor")
    evidencia: str | None = Field(
        default=None, description="Trecho concreto que disparou a flag (citação, frase, etc.)"
    )
    severidade: Severidade = Field(default=Severidade.WARNING)
    timestamp: datetime = Field(default_factory=datetime.now)

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


class InaceitabilidadeColecao(BaseModel):
    """Agregação das flags de inaceitabilidade de uma questão."""

    flags: list[InaceitabilidadeFlag] = Field(default_factory=list)

    def adicionar(
        self,
        codigo: InaceitabilidadeCodigo,
        descricao: str,
        evidencia: str | None = None,
        severidade: Severidade = Severidade.WARNING,
    ) -> None:
        self.flags.append(
            InaceitabilidadeFlag(
                codigo=codigo,
                descricao=descricao,
                evidencia=evidencia,
                severidade=severidade,
            )
        )

    @property
    def tem_bloqueantes(self) -> bool:
        return any(f.severidade == Severidade.BLOQUEANTE for f in self.flags)

    @property
    def tem_avisos(self) -> bool:
        """
        Há flag que exige olho humano antes de aprovar?

        Separado de `total` porque nem toda flag pede revisão: as INFO existem
        para deixar registrado o que aconteceu na geração (RAG não consultado
        quando o bundle já dava lastro, por exemplo), e tratá-las como aviso
        mandaria à revisão manual questões sem defeito nenhum.
        """
        return any(f.severidade == Severidade.WARNING for f in self.flags)

    @property
    def total(self) -> int:
        return len(self.flags)

    def por_codigo(self, codigo: InaceitabilidadeCodigo) -> list[InaceitabilidadeFlag]:
        return [f for f in self.flags if f.codigo == codigo]

    def resumo(self) -> dict:
        """Resumo para exibição no bloco de auditoria."""
        return {
            "total": self.total,
            "bloqueantes": sum(1 for f in self.flags if f.severidade == Severidade.BLOQUEANTE),
            "warnings": sum(1 for f in self.flags if f.severidade == Severidade.WARNING),
            "infos": sum(1 for f in self.flags if f.severidade == Severidade.INFO),
            "por_codigo": {
                c.value: len(self.por_codigo(c))
                for c in InaceitabilidadeCodigo
                if self.por_codigo(c)
            },
        }
