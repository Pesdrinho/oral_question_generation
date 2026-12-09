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


def test_julgado_e_lei_do_material_nao_geram_flag():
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
    aplicar_flags_inaceitabilidade(resultado, colecao)

    assert resultado.verificadas == 2
    assert resultado.fontes_jurisprudenciais_usadas == {"ADPF 123 - Linguagem neutra"}
    assert colecao.total == 0


def test_combinar_dois_julgados_do_material_nao_gera_flag():
    """Todas as fontes têm o mesmo peso: citar mais de um julgado não é defeito."""
    refs = ReferenciasRAGCollection()
    for titulo in ("ADPF 123 - Linguagem neutra", "ADI 5537 - Escola sem partido"):
        refs.adicionar_resultados(
            titulo,
            [
                {
                    "content": f"No julgamento da {titulo.split(' - ')[0]}, o STF decidiu.",
                    "similarity": 0.9,
                    "metadata": {"titulo_caso": titulo, "tipo": "jurisprudencia"},
                }
            ],
        )

    resultado = verificar_citacoes("A ADPF 123 e a ADI 5537 sustentam a resposta.", refs)
    colecao = InaceitabilidadeColecao()
    aplicar_flags_inaceitabilidade(resultado, colecao)

    assert len(resultado.fontes_jurisprudenciais_usadas) == 2
    assert colecao.total == 0


def test_julgado_de_classe_incomum_e_reconhecido_como_jurisprudencia():
    """
    Regressão (prod, 27/11/2026): a "CARTA ROGATÓRIA 22380" era classificada
    como "documento" (sigla desconhecida pela heurística).
    """
    refs = ReferenciasRAGCollection()
    refs.adicionar_resultados(
        "carta rogatória citação de magistrado",
        [
            {
                # Como no inteiro teor real: o início é ementa narrativa, sem
                # sigla que a heurística reconheça nos primeiros 500 caracteres.
                "content": (
                    "Cooperação jurídica internacional. Pedido de citação de "
                    "magistrado brasileiro em ação pessoal no exterior. "
                    * 8
                    + "Art. 17 da LINDB. Tema 940 do STF. Código de Processo Civil."
                ),
                "similarity": 0.0,
                "metadata": {
                    "document_name": "CARTA ROGATÓRIA 22380",
                    "source": "https://scon.stj.jus.br/SCON/pesquisar.jsp?livre=22380",
                    "source_type": "judgment",
                },
            },
            {
                "content": "AgInt no RE nos EDcl no AREsp 714922. Desprovido, nos termos do CPC.",
                "similarity": 0.0,
                "metadata": {
                    "document_name": (
                        "AGRAVO INTERNO NO RECURSO EXTRAORDINÁRIO NOS EMBARGOS DE "
                        "DIVERGÊNCIA EM AGRAVO EM RECURSO ESPECIAL 714922"
                    ),
                    "source_type": "judgment",
                },
            },
        ],
    )

    resultado = verificar_citacoes(
        "Conforme a Carta Rogatória 22380, o Art. 17 e o Tema 940 afastam o "
        "exequatur; o Código de Processo Civil e o CPC regulam a cooperação.",
        refs,
    )
    colecao = InaceitabilidadeColecao()
    aplicar_flags_inaceitabilidade(resultado, colecao)

    assert resultado.tipos_fontes_usadas["CARTA ROGATÓRIA 22380"] == "jurisprudencia"
    assert "CARTA ROGATÓRIA 22380" in resultado.fontes_jurisprudenciais_usadas
    assert not colecao.tem_bloqueantes
