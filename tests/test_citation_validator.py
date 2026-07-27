from src.oral_question_generation.models.inaceitabilidade import InaceitabilidadeColecao
from src.oral_question_generation.models.rag_references import ReferenciasRAGCollection
from src.oral_question_generation.utils.citation_validator import (
    aplicar_flags_inaceitabilidade,
    extrair_citacoes,
    verificar_citacoes,
)


def test_lei_e_decreto_preservam_ano_completo():
    texto = (
        "A Lei 14.133/2021 não se confunde com a Lei 14.133/2020. "
        "O Decreto 10.024/2019 também deve manter o ano completo."
    )

    citacoes = extrair_citacoes(texto)
    textos = {c.texto_original for c in citacoes}
    normalizadas = {c.texto_normalizado for c in citacoes}

    assert "Lei 14.133/2021" in textos
    assert "Lei 14.133/2020" in textos
    assert "Decreto 10.024/2019" in textos
    assert "lei141332021" in normalizadas
    assert "lei141332020" in normalizadas
    assert "lei1413320" not in normalizadas


def test_extrai_ec_adct_resolucao_codigo_e_adi_plural():
    texto = (
        "A defesa menciona ECs 62/2009, 94/2016 e 99/2017, "
        "art. 102 do ADCT, Resoluções do CNJ, art. 186 e 927 do CC "
        "e ADIs 5353, 5354, 5356."
    )

    citacoes = extrair_citacoes(texto)
    tipos = {c.tipo for c in citacoes}
    textos = {c.texto_original for c in citacoes}

    assert "emenda_constitucional" in tipos
    assert "adct" in tipos
    assert "resolucao" in tipos
    assert "codigo" in tipos
    assert "adi_adc_adpf" in tipos
    assert any("ADIs 5353" in t for t in textos)


def test_lei_complementar_nao_configura_mistura_de_jurisprudencia():
    refs = ReferenciasRAGCollection()
    refs.adicionar_resultados(
        "ancora linguagem neutra",
        [
            {
                "content": "Na ADPF 123, o STF analisou o fundamento principal.",
                "similarity": 0.9,
                "metadata": {
                    "titulo_caso": "ADPF 123 - Linguagem neutra",
                    "document_name": "ADPF 123",
                    "source": "adpf_123.md",
                    "tipo": "jurisprudencia",
                },
            }
        ],
    )
    refs.adicionar_resultados(
        "lei diretrizes educacionais",
        [
            {
                "content": "A Lei 9.394/1996 organiza as diretrizes e bases da educação.",
                "similarity": 0.85,
                "metadata": {
                    "titulo_caso": "Lei 9.394/1996",
                    "document_name": "LDB",
                    "source": "ldb.md",
                    "tipo": "lei",
                },
            }
        ],
    )

    resultado = verificar_citacoes(
        "A resposta se apoia na ADPF 123 e na Lei 9.394/1996.",
        refs,
    )
    colecao = InaceitabilidadeColecao()
    aplicar_flags_inaceitabilidade(
        resultado,
        colecao,
        documento_ancora_titulo="ADPF 123 - Linguagem neutra",
    )

    assert resultado.verificadas == 2
    assert resultado.mistura_fontes is False
    assert resultado.fontes_jurisprudenciais_usadas == {"ADPF 123 - Linguagem neutra"}
    assert colecao.total == 0
