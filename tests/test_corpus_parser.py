"""
Testes do parser dos compilados de prova.

O parser é determinístico de propósito: o material tem marcadores explícitos, e
segmentar por LLM introduziria variação onde há estrutura. O que estes testes
protegem é a tolerância às variantes reais encontradas no compilado — bancas
diferentes escrevem os mesmos marcadores de formas diferentes — e a regra de
que o duvidoso é **sinalizado**, nunca adivinhado.
"""

from __future__ import annotations

import pytest

from src.oral_question_generation.corpus.pdf_parser import (
    QuestaoExtraida,
    _extrair_quesitos,
    _separar_enunciado_e_perguntas,
    extrair_questoes,
    limpar_texto,
    normalizar_disciplina,
)

CABECALHO = "CEBRASPE – AGU – Edital: 2022 – 1/15"

BLOCO_COMPLETO = f"""{CABECALHO}

PONTO 1 – DIREITO ADMINISTRATIVO

QUESTÃO 1

Considere a seguinte situação hipotética:

Um advogado da União aceitou convite para compor comissão de negociação para
celebração de acordo de leniência, formalmente estabelecida nos termos da Lei
n.º 12.846/2013, ante a atuação articulada da Advocacia-Geral da União e da
Controladoria-Geral da União, em resposta à manifestação de interesse de
empresa privada em cooperar para a apuração de supostos atos ilícitos na
execução de contrato administrativo celebrado com determinado Ministério.

Há sigilo no trato de documentos recebidos durante a participação da comissão
de negociação? Justifique sua resposta.

TÓPICOS DOS OBJETOS DE AVALIAÇÃO ABORDADOS
46. Controle interno e externo da Administração Pública.

PADRÃO DE RESPOSTA

1. Tratar da regra geral da publicidade na administração pública — art. 37,
caput, da Constituição Federal de 1988.

2. Tratar da Lei n.º 12.527/2011, especialmente dos artigos 21, 22 e 23.

QUESITOS AVALIADOS

Quesito 1
Conceito 0 – Não emprega a linguagem de forma adequada.
Conceito 1 – Emprega a linguagem de forma mediana.
Conceito 2 – Emprega a linguagem de forma adequada.

Quesito 2
Conceito 0 – Não aborda o tema.
Conceito 1 – Aborda parcialmente.
Conceito 2 – Aborda integralmente.
"""


@pytest.mark.unit
class TestNormalizacaoDeDisciplina:
    @pytest.mark.parametrize(
        "rotulo,esperado",
        [
            ("DIREITO ADMINISTRATIVO", "Direito Administrativo"),
            ("DIREITO CONSTITUCIONAL ", "Direito Constitucional"),
            ("DIREITO TRIBUTÁRIO", "Direito Tributário"),
            # A banca agrega o que o sistema separa.
            ("DIREITO DO TRABALHO E PROCESSO DO TRABALHO", "Direito do Trabalho"),
            # Nomenclatura da banca difere da do sistema.
            ("DIREITO DA SEGURIDADE SOCIAL", "Direito Previdenciário"),
        ],
    )
    def test_rotulos_reais_do_compilado(self, rotulo, esperado):
        assert normalizar_disciplina(rotulo) == esperado

    def test_rotulo_com_quebra_de_linha_e_questao(self):
        """A extração do PDF cola o 'QUESTÃO' seguinte no rótulo."""
        assert normalizar_disciplina("DIREITO CIVIL \n \nQUESTÃO") == "Direito Civil"

    def test_desconhecida_devolve_none(self):
        """Melhor sinalizar do que classificar errado."""
        assert normalizar_disciplina("DIREITO ESPACIAL") is None


@pytest.mark.unit
class TestLimpezaDeTexto:
    def test_remove_cabecalho_de_pagina(self):
        limpo = limpar_texto(f"{CABECALHO}\nConteúdo real da página.")
        assert "Edital" not in limpo
        assert "Conteúdo real" in limpo

    def test_colapsa_espacos_preservando_paragrafos(self):
        limpo = limpar_texto("Um    texto.\n\n\n\nOutro parágrafo.")
        assert "    " not in limpo
        assert "\n\n" in limpo


@pytest.mark.unit
class TestExtracaoDeQuesitos:
    def test_quesitos_com_conceitos(self):
        bloco = """
Quesito 1
Conceito 0 – Não emprega adequadamente.
Conceito 1 – Emprega de forma mediana.
Conceito 2 – Emprega adequadamente.

Quesito 2
Conceito 0 – Não aborda.
Conceito 1 – Aborda parcialmente.
"""
        quesitos = _extrair_quesitos(bloco)

        assert len(quesitos) == 2
        assert quesitos[0]["numero"] == "1"
        assert quesitos[0]["conceitos"]["conceito_2"] == "Emprega adequadamente."
        assert len(quesitos[1]["conceitos"]) == 2

    def test_numeracao_decimal_e_preservada(self):
        """'Quesito 5.1' é subitem: o número é rótulo, não inteiro."""
        bloco = "Quesito 5.1\nConceito 0 – Não atende.\nConceito 1 – Atende."
        quesitos = _extrair_quesitos(bloco)

        assert quesitos[0]["numero"] == "5.1"

    def test_quesito_sem_conceitos_e_descartado(self):
        assert _extrair_quesitos("Quesito 1\n\nQuesito 2\n") == []


@pytest.mark.unit
class TestSeparacaoEnunciadoPergunta:
    def test_pergunta_com_interrogacao(self):
        bloco = (
            "Considere a situação hipotética descrita a seguir com atenção.\n\n"
            "Há sigilo no trato dos documentos? Justifique sua resposta."
        )
        enunciado, perguntas = _separar_enunciado_e_perguntas(bloco)

        assert "Considere a situação" in enunciado
        assert len(perguntas) == 1
        assert perguntas[0].startswith("Há sigilo")

    def test_pergunta_com_verbo_imperativo_sem_interrogacao(self):
        """Boa parte das perguntas usa imperativo e não termina em '?'."""
        bloco = (
            "A Advocacia-Geral da União representa a União judicialmente.\n\n"
            "Considerando o texto, identifique, exemplifique e caracterize os atos "
            "da administração."
        )
        enunciado, perguntas = _separar_enunciado_e_perguntas(bloco)

        assert len(perguntas) == 1
        assert "identifique" in perguntas[0]

    def test_pergunta_direta_sem_narrativa(self):
        """Nem toda questão tem situação hipotética."""
        bloco = "Conforme o STF, é cabível o fornecimento de medicamentos sem registro?"
        enunciado, perguntas = _separar_enunciado_e_perguntas(bloco)

        assert enunciado == ""
        assert len(perguntas) == 1

    def test_sem_marca_de_pergunta_devolve_tudo_como_enunciado(self):
        bloco = "Apenas uma narrativa corrida sem qualquer comando ao candidato."
        enunciado, perguntas = _separar_enunciado_e_perguntas(bloco)

        assert perguntas == []
        assert enunciado == bloco


@pytest.mark.unit
class TestExtracaoCompleta:
    def _extrair(self) -> QuestaoExtraida:
        paginas = [(1, BLOCO_COMPLETO)]
        questoes = extrair_questoes(paginas)
        assert questoes, "nenhuma questão extraída do bloco de referência"
        return questoes[0]

    def test_bloco_de_referencia_sai_confiavel(self):
        q = self._extrair()
        assert q.confiavel is True, f"avisos inesperados: {q.avisos}"

    def test_recorta_as_quatro_secoes(self):
        q = self._extrair()

        assert "advogado da União" in q.enunciado
        assert len(q.perguntas) == 1
        assert "Tratar da regra geral" in q.padrao_resposta
        assert len(q.quesitos) == 2

    def test_padrao_nao_invade_os_quesitos(self):
        q = self._extrair()
        assert "Conceito 0" not in q.padrao_resposta

    def test_enunciado_nao_invade_os_topicos(self):
        q = self._extrair()
        assert "TÓPICOS" not in q.enunciado
        assert "Controle interno" not in q.enunciado

    def test_identifica_disciplina_concurso_e_ano(self):
        q = self._extrair()

        assert q.disciplina == "Direito Administrativo"
        assert q.concurso == "AGU"
        assert q.ano == 2022

    def test_documento_sem_questao_devolve_lista_vazia(self):
        assert extrair_questoes([(1, "Texto qualquer sem marcador algum.")]) == []


@pytest.mark.unit
class TestVariantesDeMarcador:
    def test_topicos_com_parenteses(self):
        """A mesma seção aparece como 'TÓPICO(S) ... ABORDADO(S)'."""
        texto = BLOCO_COMPLETO.replace(
            "TÓPICOS DOS OBJETOS DE AVALIAÇÃO ABORDADOS",
            "TÓPICO(S) DOS OBJETOS DE AVALIAÇÃO ABORDADO(S)",
        )
        q = extrair_questoes([(1, texto)])[0]

        assert "TÓPICO" not in q.enunciado
        assert q.confiavel is True

    def test_planilha_de_correcao_equivale_a_quesitos_avaliados(self):
        """A PGDF nomeia a mesma seção de outro jeito."""
        texto = BLOCO_COMPLETO.replace("QUESITOS AVALIADOS", "PLANILHA DE CORREÇÃO")
        q = extrair_questoes([(1, texto)])[0]

        assert len(q.quesitos) == 2

    def test_cabecalho_de_tabela_nos_quesitos(self):
        texto = BLOCO_COMPLETO.replace("QUESITOS AVALIADOS", "QUESITOS AVALIADOS VALOR CONCEITO")
        q = extrair_questoes([(1, texto)])[0]

        assert len(q.quesitos) == 2


@pytest.mark.unit
class TestSinalizacaoDeDuvida:
    def test_sem_padrao_de_resposta_e_sinalizado(self):
        texto = BLOCO_COMPLETO.replace("PADRÃO DE RESPOSTA", "OUTRA COISA")
        q = extrair_questoes([(1, texto)])[0]

        assert q.confiavel is False
        assert any("PADRÃO DE RESPOSTA" in a for a in q.avisos)

    def test_sem_quesitos_e_sinalizado(self):
        texto = BLOCO_COMPLETO.split("QUESITOS AVALIADOS")[0]
        q = extrair_questoes([(1, texto)])[0]

        assert q.confiavel is False
        assert any("quesito" in a for a in q.avisos)

    def test_disciplina_desconhecida_e_sinalizada(self):
        texto = BLOCO_COMPLETO.replace("DIREITO ADMINISTRATIVO", "DIREITO ESPACIAL")
        q = extrair_questoes([(1, texto)])[0]

        assert q.disciplina is None
        assert any("não reconhecida" in a for a in q.avisos)
