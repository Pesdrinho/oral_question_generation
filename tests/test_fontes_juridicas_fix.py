"""
Testes da extração de citações normativas.

A apuração de vigência não rodava porque a citação da Constituição chegava sem
artigo quando o texto a mencionava genericamente antes de invocar o
dispositivo.

A varredura STF→STJ e o filtro de matéria que este arquivo também cobria
foram substituídos pelo roteamento por competência e pelo ranking em
`research/jurisprudence_ranking.py`, testados em `test_research_pipeline.py`.
"""

from __future__ import annotations

from src.oral_question_generation.research.sources.senado_legis import extrair_citacoes


class TestArtigoDaCitacao:
    """
    O texto gerado menciona a norma de passagem e só depois invoca o
    dispositivo. Sem o artigo, `_consultar_legislacao` devolve `situacao: null`
    e a checagem de revogação — a razão de a tool existir — não acontece.
    """

    def test_constituicao_generica_antes_nao_apaga_o_artigo(self):
        texto = (
            "o ordenamento, em especial a Constituição Federal, orienta. "
            "O artigo 5º, inciso VI, da Constituição Federal de 1988 estabelece que"
        )
        citacoes = extrair_citacoes(texto)
        assert [c.artigo for c in citacoes] == ["5"]

    def test_lei_generica_antes_nao_apaga_o_artigo(self):
        texto = "A Lei 8.112/1990 é relevante. Já o art. 37 da Lei 8.112/1990 dispõe."
        citacoes = extrair_citacoes(texto)
        assert [c.artigo for c in citacoes] == ["37"]

    def test_norma_sem_artigo_continua_valendo(self):
        """Sem dispositivo citado não há o que apurar, mas a norma é registrada."""
        citacoes = extrair_citacoes("Conforme a Constituição Federal, o Estado deve agir.")
        assert len(citacoes) == 1
        assert citacoes[0].artigo is None

    def test_artigos_distintos_da_mesma_norma_sao_preservados(self):
        texto = "O art. 5º da Constituição Federal e o artigo 37 da Constituição Federal de 1988."
        assert {c.artigo for c in extrair_citacoes(texto)} == {"5", "37"}

    def test_a_constituicao_e_varrida_por_inteiro(self):
        """Era `search` (só a 1ª ocorrência) enquanto as leis usavam `finditer`."""
        texto = "A Constituição Federal. " * 3 + "O art. 12 da Constituição Federal de 1988."
        assert any(c.artigo == "12" for c in extrair_citacoes(texto))
