from src.oral_question_generation.models.rag_references import ReferenciasRAGCollection
from src.oral_question_generation.tools.supabase_vector_tool import (
    _resultado_compativel_com_ancora,
)
from src.oral_question_generation.utils.document_classifier import identificador_ancora


def test_anchor_filter_bloqueia_jurisprudencia_complementar():
    metadata = {
        "titulo_caso": "ADI 999",
        "document_name": "ADI 999",
        "tipo": "jurisprudencia",
        "source": "adi_999.md",
    }

    assert (
        _resultado_compativel_com_ancora(
            metadata=metadata,
            content="ADI 999 julgada pelo STF.",
            anchor_target="ADPF 123",
            documento_ancora_titulo="ADPF 123",
            permitir_complemento_nao_jurisprudencial=True,
        )
        is False
    )


def test_anchor_filter_permite_lei_complementar():
    metadata = {
        "titulo_caso": "Lei 9.394/1996",
        "document_name": "LDB",
        "tipo": "lei",
        "source": "ldb.md",
    }

    assert (
        _resultado_compativel_com_ancora(
            metadata=metadata,
            content="Lei 9.394/1996.",
            anchor_target="ADPF 123",
            documento_ancora_titulo="ADPF 123",
            permitir_complemento_nao_jurisprudencial=True,
        )
        is True
    )


def test_anchor_filter_sem_complemento_permite_apenas_ancora():
    metadata = {
        "titulo_caso": "Lei 9.394/1996",
        "document_name": "LDB",
        "tipo": "lei",
        "source": "ldb.md",
    }

    assert (
        _resultado_compativel_com_ancora(
            metadata=metadata,
            content="Lei 9.394/1996.",
            anchor_target="ADPF 123",
            documento_ancora_titulo="ADPF 123",
            permitir_complemento_nao_jurisprudencial=False,
        )
        is False
    )


def test_anchor_filter_sempre_permite_propria_ancora():
    metadata = {
        "titulo_caso": "ADPF 123",
        "document_name": "ADPF 123",
        "tipo": "jurisprudencia",
        "source": "adpf_123.md",
    }

    assert (
        _resultado_compativel_com_ancora(
            metadata=metadata,
            content="ADPF 123 julgada pelo STF.",
            anchor_target="ADPF 123",
            documento_ancora_titulo="ADPF 123",
            permitir_complemento_nao_jurisprudencial=False,
        )
        is True
    )


def test_identificador_ancora_prefere_document_name_ao_caminho():
    """`source` é o caminho absoluto do arquivo e vinha antes de `document_name`.

    Como todo chunk do mesmo `.md` compartilha o caminho, a âncora acabava
    sendo o relatório de extração inteiro — dezenas de julgados sem relação.
    """
    metadata = {
        "document_name": "Relatorio_A.md",
        "source": "/docs/Relatorio_A.md",
    }

    assert identificador_ancora(metadata) == "Relatorio_A.md"


def test_identificador_ancora_prefere_referencia_a_tudo():
    """`referencia` identifica o julgado ou a norma: é a granularidade correta."""
    metadata = {
        "referencia": "REsp 1.071.741",
        "document_name": "Relatorio_A.md",
        "source": "/docs/Relatorio_A.md",
    }

    assert identificador_ancora(metadata) == "REsp 1.071.741"


def test_anchor_filter_nao_permite_jurisprudencia_com_id_desconhecido_generico():
    metadata = {
        "tipo": "jurisprudencia",
        "content": "ADI 999 julgada pelo STF.",
    }

    assert (
        _resultado_compativel_com_ancora(
            metadata=metadata,
            content="ADI 999 julgada pelo STF.",
            anchor_target="documento_desconhecido",
            permitir_complemento_nao_jurisprudencial=True,
        )
        is False
    )


def test_anchor_filter_bloqueia_jurisprudencia_com_source_diferente():
    metadata = {
        "document_name": "Relatorio_B.md",
        "source": "/docs/Relatorio_B.md",
        "tipo": "jurisprudencia",
    }

    assert (
        _resultado_compativel_com_ancora(
            metadata=metadata,
            content="ADI 999 julgada pelo STF.",
            anchor_target="/docs/Relatorio_A.md",
            documento_ancora_titulo="Relatorio_A.md",
            documento_ancora_fonte="/docs/Relatorio_A.md",
            permitir_complemento_nao_jurisprudencial=True,
        )
        is False
    )


def test_anchor_filter_bloqueia_relatorio_stf_mesmo_com_trecho_doutrinario():
    metadata = {
        "document_name": "Relatrio_de_Extrao_Direito_Financeiro_(Info_1117_STF).md",
        "source": "/docs/Relatrio_de_Extrao_Direito_Financeiro_(Info_1117_STF).md",
        "tipo": "doutrina",
    }

    assert (
        _resultado_compativel_com_ancora(
            metadata=metadata,
            content="## Elementos da Doutrina Citados\nConceitos teóricos.",
            anchor_target="/docs/Relatorio_A.md",
            documento_ancora_titulo="Relatorio_A.md",
            documento_ancora_fonte="/docs/Relatorio_A.md",
            permitir_complemento_nao_jurisprudencial=True,
        )
        is False
    )


def test_referencias_rag_prefere_o_tipo_do_banco():
    """Na trilha de auditoria vale o rótulo por chunk atribuído na ingestão.

    Um trecho doutrinário dentro de um relatório de jurisprudência é doutrina.
    O gate anti-mistura usa outro classificador, mais conservador — ver
    `test_gate_trata_relatorio_stf_como_jurisprudencia`.
    """
    refs = ReferenciasRAGCollection()

    refs.adicionar_resultados(
        "consulta",
        [
            {
                "content": "## Elementos da Doutrina Citados\nConceitos teóricos.",
                "similarity": 0.9,
                "metadata": {
                    "document_name": "Relatrio_Direito_Financeiro_(Infos_1099-1112_STF).md",
                    "source": "/docs/Relatrio_Direito_Financeiro_(Infos_1099-1112_STF).md",
                    "tipo": "doutrina",
                },
            }
        ],
    )

    assert refs.referencias[0].tipo_documento == "doutrina"


def test_referencias_rag_usa_heuristica_quando_banco_nao_traz_tipo():
    refs = ReferenciasRAGCollection()

    refs.adicionar_resultados(
        "consulta",
        [
            {
                "content": "Trecho qualquer.",
                "similarity": 0.9,
                "metadata": {
                    "document_name": "Relatrio_Direito_Financeiro_(Infos_1099-1112_STF).md",
                },
            }
        ],
    )

    assert refs.referencias[0].tipo_documento == "jurisprudencia"


def test_gate_trata_relatorio_stf_como_jurisprudencia():
    """O gate anti-mistura não pode ser afrouxado pelo rótulo do chunk.

    Se um trecho vindo de relatório de jurisprudência passasse como doutrina,
    entraria como complemento admissível e a regra de fonte única cairia.
    """
    from src.oral_question_generation.tools.supabase_vector_tool import (
        _tipo_documento_resultado,
    )

    metadata = {
        "document_name": "Relatrio_Direito_Financeiro_(Infos_1099-1112_STF).md",
        "tipo": "doutrina",
    }

    assert _tipo_documento_resultado(metadata, "Conceitos teóricos.") == "jurisprudencia"
