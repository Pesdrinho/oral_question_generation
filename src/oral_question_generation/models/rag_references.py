# Imports padrão
from typing import Any

# Imports de terceiros
from pydantic import BaseModel, Field

from ..utils.document_classifier import detectar_tipo_documento

# `source_type` do EvidenceItem (models/evidence.py) -> tipo usado na auditoria.
# Só os dois que têm equivalente: corpus_chunk e secondary não dizem a natureza
# jurídica e continuam passando pela heurística.
_SOURCE_TYPE_PARA_TIPO = {"judgment": "jurisprudencia", "statute": "lei"}


class ReferenciaRAG(BaseModel):
    """
    Referência individual recuperada pelo RAG do Supabase.

    Modelo projetado para auditoria: permite rastrear exatamente
    quais documentos foram consultados, que trecho foi retornado,
    e com qual score de relevância durante a geração da questão.

    Campos descritivos para o auditor:
    - documento_nome: identifica o material consultado
    - documento_fonte: caminho/URL para localização do arquivo original
    - tipo_documento: classifica a natureza jurídica (lei, jurisprudência, doutrina)
    - conteudo_recuperado: trecho efetivamente retornado pelo RAG
    - score_similaridade: indica a relevância do resultado
    - query_utilizada: mostra a consulta que originou o resultado
    - metadados: dados brutos adicionais do Supabase para rastreabilidade completa
    """

    documento_nome: str = Field(
        description="Nome do documento recuperado (ex: 'CF_1988_Titulo_II.pdf')"
    )
    documento_fonte: str = Field(description="Caminho ou URL do arquivo original no Supabase")
    tipo_documento: str = Field(
        description="Tipo do documento: 'lei', 'jurisprudencia', 'doutrina', etc."
    )
    conteudo_recuperado: str = Field(
        description="Trecho do conteúdo efetivamente retornado pelo RAG"
    )
    score_similaridade: float = Field(
        description="Score de similaridade vetorial (0.0 a 1.0)", ge=0.0, le=1.0
    )
    query_utilizada: str = Field(description="Query de busca que originou este resultado")
    metadados: dict[str, Any] = Field(
        default_factory=dict,
        description="Metadados brutos retornados pelo Supabase para rastreabilidade",
    )

    # Campos opcionais de metadata expandida
    artigo: str | None = Field(
        default=None, description="Artigo específico referenciado no documento (ex: 'Art. 5º')"
    )
    tribunal: str | None = Field(
        default=None, description="Tribunal de origem, se jurisprudência (ex: 'STF', 'STJ')"
    )
    area_juridica: str | None = Field(
        default=None, description="Área jurídica do documento (ex: 'Direito Civil')"
    )
    disciplina: str | None = Field(default=None, description="Disciplina associada ao documento")
    # Campos do schema legal_documents
    titulo_caso: str | None = Field(default=None, description="Título do caso/documento jurídico")
    referencia_caso: str | None = Field(
        default=None, description="Referência oficial do caso (ex: 'RE 1.234.567/SP')"
    )
    tema: str | None = Field(default=None, description="Tema jurídico principal do documento")
    ano: str | None = Field(default=None, description="Ano do documento/decisão")
    secao_documento: str | None = Field(
        default=None, description="Seção do documento de onde o chunk foi extraído"
    )
    link_caso: str | None = Field(default=None, description="Link para o caso/documento original")


class ReferenciasRAGCollection(BaseModel):
    """
    Coleção de todas as referências RAG usadas na geração de uma questão.

    Agrega informações de observabilidade sobre todas as consultas
    RAG realizadas durante o fluxo de geração, permitindo:
    - Auditoria completa dos documentos consultados
    - Verificação de quais fontes efetivamente influenciaram a resposta
    - Rastreamento de todas as queries executadas
    """

    referencias: list[ReferenciaRAG] = Field(
        default_factory=list, description="Lista de todas as referências individuais recuperadas"
    )
    total_consultas_realizadas: int = Field(
        default=0, description="Número total de consultas RAG executadas"
    )
    total_documentos_recuperados: int = Field(
        default=0, description="Número total de documentos recuperados em todas as consultas"
    )
    consultas_realizadas: list[str] = Field(
        default_factory=list, description="Lista de todas as queries RAG executadas"
    )

    def adicionar_resultados(self, query: str, resultados_brutos: list[dict[str, Any]]) -> None:
        """
        Adiciona resultados de uma consulta RAG à coleção.

        Args:
            query: Query de busca executada
            resultados_brutos: Lista de dicts com resultados brutos do Supabase
        """
        self.consultas_realizadas.append(query)
        self.total_consultas_realizadas += 1

        for resultado in resultados_brutos:
            metadata = resultado.get("metadata", {})
            tipo_documento = metadata.get("tipo", "documento")
            tipo_por_identidade = detectar_tipo_documento(
                titulo_caso=(
                    metadata.get("titulo_caso")
                    or metadata.get("document_name")
                    or metadata.get("source_file")
                    or metadata.get("source")
                ),
                secao_documento=metadata.get("secao_documento"),
                content=resultado.get("content", ""),
                tipo_metadata=metadata.get("tipo"),
            )
            if tipo_por_identidade != "desconhecido":
                tipo_documento = tipo_por_identidade
            elif metadata.get("source_type") in _SOURCE_TYPE_PARA_TIPO:
                # Itens do EvidenceBundle trazem o tipo já verificado na pesquisa.
                # A heurística por título só conhece as siglas comuns (REsp, ADI…):
                # sem isto, um acórdão de classe menos usual — Carta Rogatória,
                # Homologação de Decisão Estrangeira — virava "documento", saía
                # das fontes jurisprudenciais e o validador acusava a âncora de
                # ignorada justamente quando a resposta a seguia (prod, 27/11/2026).
                tipo_documento = _SOURCE_TYPE_PARA_TIPO[metadata["source_type"]]

            referencia = ReferenciaRAG(
                documento_nome=metadata.get("titulo_caso")
                or metadata.get("document_name", "Documento não identificado"),
                documento_fonte=metadata.get("source_file")
                or metadata.get("source", "Fonte não identificada"),
                tipo_documento=tipo_documento,
                conteudo_recuperado=resultado.get("content", ""),
                score_similaridade=resultado.get("similarity", 0.0),
                query_utilizada=query,
                metadados=metadata,
                artigo=metadata.get("artigo"),
                tribunal=metadata.get("tribunal"),
                area_juridica=metadata.get("area_direito") or metadata.get("area"),
                disciplina=metadata.get("area_direito") or metadata.get("disciplina"),
                titulo_caso=metadata.get("titulo_caso"),
                referencia_caso=metadata.get("referencia_caso"),
                tema=metadata.get("tema"),
                ano=metadata.get("ano"),
                secao_documento=metadata.get("secao_documento"),
                link_caso=metadata.get("link_caso"),
            )
            self.referencias.append(referencia)
            self.total_documentos_recuperados += 1

    def resumo_auditoria(self) -> str:
        """
        Retorna um resumo textual das referências para log/debug.
        """
        if not self.referencias:
            return "Nenhuma referência RAG capturada."

        linhas = [
            f"📚 RAG: {self.total_documentos_recuperados} documento(s) em "
            f"{self.total_consultas_realizadas} consulta(s)",
            "",
        ]
        for i, ref in enumerate(self.referencias, 1):
            linhas.append(
                f"  {i}. [{ref.tipo_documento.upper()}] {ref.documento_nome} "
                f"(score: {ref.score_similaridade:.1%}) — query: '{ref.query_utilizada[:50]}...'"
            )

        return "\n".join(linhas)
