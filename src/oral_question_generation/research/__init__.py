"""
Pesquisa jurídica em fontes oficiais.

Estágio anterior à geração: descobre, recupera, verifica e congela o material
probatório num `EvidenceBundle`. A Question Crew passa a derivar do bundle em
vez de fazer busca livre.
"""

from .evidence_builder import (
    EvidenceBuilderError,
    bundle_tem_lastro_suficiente,
    chunk_para_evidencia,
    construir_bundle,
    escolher_ancora,
)
from .orchestrator import RelatorioPesquisa, ResearchOrchestrator
from .source_verifier import ResultadoVerificacao, verificar, verificar_lote

__all__ = [
    "ResearchOrchestrator",
    "RelatorioPesquisa",
    "construir_bundle",
    "escolher_ancora",
    "chunk_para_evidencia",
    "bundle_tem_lastro_suficiente",
    "EvidenceBuilderError",
    "verificar",
    "verificar_lote",
    "ResultadoVerificacao",
]
