"""
Testes unitários para o formatador determinístico.

Este módulo testa as funcionalidades de formatação determinística
das questões jurídicas, incluindo extração de dados e construção
de objetos QuestaoJuridica.

As entradas válidas vêm dos helpers de `tests/conftest.py`, que constroem
`QuestionCrewOutput` / `AnswerCrewOutput` respeitando os contratos de tamanho
vigentes. Os testes das funções `_extrair_*` usam `Mock`, porque exercitam
apenas leitura de atributo e não devem depender dos contratos das crews.
"""

import time
from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from src.oral_question_generation.formatador_deterministico import (
    _extrair_padrao_resposta,
    _extrair_perguntas,
    _extrair_texto_apoio,
    _extrair_tipo_texto_apoio,
    formatar_questao_juridica_deterministicamente,
    obter_estatisticas_questao,
)
from src.oral_question_generation.models.base import QuesitosFixos, TopicoAvaliacao
from src.oral_question_generation.models.final_output import QuestaoJuridica
from src.oral_question_generation.quesitos_constantes import obter_quesitos_fixos

from .conftest import (
    PERGUNTAS_VALIDAS,
    make_answer_output,
    make_question_output,
    padrao_resposta_valido,
    quesito_pergunta_valido,
    texto_apoio_valido,
)


class TestFormatadorDeterministico:
    """Testes para a função principal de formatação determinística."""

    def test_formatar_questao_completa_sucesso(self):
        question_output = make_question_output(
            id_materia="CONST001", disciplina="Direito Constitucional"
        )
        answer_output = make_answer_output()
        quesitos_especificos = [quesito_pergunta_valido(PERGUNTAS_VALIDAS[0])]
        timestamp = datetime(2025, 1, 18, 10, 30, 0)

        resultado = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=quesitos_especificos,
            disciplina="Direito Constitucional",
            id_materia="CONST001",
            timestamp=timestamp,
        )

        assert isinstance(resultado, QuestaoJuridica)
        assert resultado.disciplina == "Direito Constitucional"
        assert resultado.id_materia == "CONST001"
        assert resultado.texto_apoio == texto_apoio_valido()
        assert resultado.tipo_texto_apoio == "situação hipotética"
        assert len(resultado.perguntas) == 2
        assert resultado.padrao_resposta == padrao_resposta_valido()
        assert len(resultado.quesitos_especificos) == 1
        assert resultado.data_geracao == timestamp
        assert resultado.versao_sistema == "1.0.0"
        assert resultado.validacao_estrutural is True

    def test_formatar_questao_com_dados_minimos(self):
        question_output = make_question_output(id_materia="MIN001", disciplina="Direito Civil")
        answer_output = make_answer_output()

        resultado = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=[],
            disciplina="Direito Civil",
            id_materia="MIN001",
        )

        assert isinstance(resultado, QuestaoJuridica)
        assert resultado.disciplina == "Direito Civil"
        assert resultado.texto_apoio == texto_apoio_valido()
        assert resultado.perguntas == PERGUNTAS_VALIDAS
        assert len(resultado.quesitos_especificos) == 0
        assert len(resultado.topicos_avaliacao) == 0

    def test_formatar_questao_timestamp_automatico(self):
        question_output = make_question_output(id_materia="AUTO001", disciplina="Direito Penal")
        answer_output = make_answer_output()

        with patch(
            "src.oral_question_generation.formatador_deterministico.datetime"
        ) as mock_datetime:
            mock_now = datetime(2025, 1, 18, 15, 45, 30)
            mock_datetime.now.return_value = mock_now

            resultado = formatar_questao_juridica_deterministicamente(
                question_output=question_output,
                answer_output=answer_output,
                quesitos_especificos=[],
                disciplina="Direito Penal",
                id_materia="AUTO001",
            )

        assert resultado.data_geracao == mock_now

    def test_formatar_questao_gera_id_deterministico(self):
        question_output = make_question_output(
            id_materia="ID001", disciplina="Direito Administrativo"
        )
        answer_output = make_answer_output()
        timestamp = datetime(2025, 1, 18, 12, 0, 0)

        with patch(
            "src.oral_question_generation.formatador_deterministico.gerar_id_deterministico"
        ) as mock_id:
            mock_id.return_value = "Q-ADM-ORAL-2025-001"

            resultado = formatar_questao_juridica_deterministicamente(
                question_output=question_output,
                answer_output=answer_output,
                quesitos_especificos=[],
                disciplina="Direito Administrativo",
                id_materia="ID001",
                timestamp=timestamp,
            )

        mock_id.assert_called_once_with("Direito Administrativo", timestamp)
        assert resultado.id_questao == "Q-ADM-ORAL-2025-001"

    def test_quesitos_especificos_sao_repassados_sem_alteracao(self):
        """O formatador não gera quesitos: apenas repassa os que recebe."""
        question_output = make_question_output(id_materia="TOP001", disciplina="Direito Tributário")
        answer_output = make_answer_output()
        quesitos = [quesito_pergunta_valido(p) for p in PERGUNTAS_VALIDAS]

        resultado = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=quesitos,
            disciplina="Direito Tributário",
            id_materia="TOP001",
        )

        assert resultado.quesitos_especificos == quesitos
        assert resultado.quesitos_especificos[0].quesito_variavel == PERGUNTAS_VALIDAS[0]

    def test_quesitos_fixos_sempre_presentes(self):
        question_output = make_question_output()
        answer_output = make_answer_output()

        resultado = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=[],
            disciplina="Direito Administrativo",
            id_materia="ADM001",
        )

        quesitos = resultado.quesitos_fixos
        assert quesitos.argumentacao is not None
        assert quesitos.raciocinio is not None
        assert quesitos.comunicacao is not None
        assert quesitos.vernaculo is not None
        assert quesitos.linguagem_juridica is not None

    def test_quesitos_fixos_tem_nome_acentuado_no_json(self):
        """A chave segue em snake_case; o rótulo exibido vem acentuado em `nome`."""
        resultado = formatar_questao_juridica_deterministicamente(
            question_output=make_question_output(),
            answer_output=make_answer_output(),
            quesitos_especificos=[],
            disciplina="Direito Administrativo",
            id_materia="ADM001",
        )

        nomes = {
            chave: valor["nome"]
            for chave, valor in resultado.model_dump(mode="json")["quesitos_fixos"].items()
        }
        assert nomes == {
            "argumentacao": "Argumentação",
            "raciocinio": "Raciocínio",
            "comunicacao": "Comunicação",
            "vernaculo": "Vernáculo",
            "linguagem_juridica": "Linguagem Jurídica",
        }

    def test_quesitos_fixos_sem_nome_continuam_validos(self):
        """Questões salvas antes do campo `nome` ainda carregam."""
        antigo = obter_quesitos_fixos().model_dump(exclude={"argumentacao": {"nome"}})
        assert QuesitosFixos.model_validate(antigo).argumentacao.nome is None


class TestFuncoesExtracao:
    """Testes para as funções auxiliares de extração."""

    def test_extrair_texto_apoio_sucesso(self):
        question_output = Mock()
        question_output.texto_apoio = "Texto de apoio específico"

        assert _extrair_texto_apoio(question_output) == "Texto de apoio específico"

    def test_extrair_texto_apoio_default(self):
        question_output = Mock()
        question_output.texto_apoio = None

        assert _extrair_texto_apoio(question_output) == "Texto de apoio não disponível"

    def test_extrair_tipo_texto_apoio_sucesso(self):
        question_output = Mock()
        question_output.tipo_texto_apoio = "caso prático"

        assert _extrair_tipo_texto_apoio(question_output) == "caso prático"

    def test_extrair_tipo_texto_apoio_default(self):
        question_output = Mock()
        question_output.tipo_texto_apoio = None

        assert _extrair_tipo_texto_apoio(question_output) == "situação hipotética"

    def test_extrair_perguntas_sucesso(self):
        question_output = Mock()
        question_output.perguntas = ["Pergunta 1", "Pergunta 2", "Pergunta 3"]

        resultado = _extrair_perguntas(question_output)

        assert resultado == ["Pergunta 1", "Pergunta 2", "Pergunta 3"]

    def test_extrair_perguntas_default(self):
        question_output = Mock()
        question_output.perguntas = None

        assert _extrair_perguntas(question_output) == ["Pergunta não disponível"]

    def test_extrair_padrao_resposta_sucesso(self):
        answer_output = Mock()
        answer_output.padrao_resposta = "Padrão de resposta específico"

        assert _extrair_padrao_resposta(answer_output) == "Padrão de resposta específico"

    def test_extrair_padrao_resposta_default(self):
        answer_output = Mock()
        answer_output.padrao_resposta = None

        assert _extrair_padrao_resposta(answer_output) == "Padrão de resposta não disponível"

    def test_extracao_a_partir_de_output_real(self):
        """Sanidade: os extratores funcionam sobre os modelos reais das crews."""
        question_output = make_question_output()
        answer_output = make_answer_output()

        assert _extrair_texto_apoio(question_output) == texto_apoio_valido()
        assert _extrair_tipo_texto_apoio(question_output) == "situação hipotética"
        assert _extrair_perguntas(question_output) == PERGUNTAS_VALIDAS
        assert _extrair_padrao_resposta(answer_output) == padrao_resposta_valido()


class TestEstatisticasQuestao:
    """Testes para a função de estatísticas de questão."""

    def test_obter_estatisticas_questao_completa(self):
        questao = QuestaoJuridica(
            id_questao="Q-STATS-ORAL-2025",
            disciplina="Direito Constitucional",
            id_materia="STATS001",
            texto_apoio=texto_apoio_valido(),
            tipo_texto_apoio="situação hipotética",
            perguntas=list(PERGUNTAS_VALIDAS),
            padrao_resposta=padrao_resposta_valido(),
            quesitos_fixos=obter_quesitos_fixos(),
            quesitos_especificos=[quesito_pergunta_valido(PERGUNTAS_VALIDAS[0])],
            topicos_avaliacao=[
                TopicoAvaliacao(topico_principal="Tópico principal", subtopicos=["Sub 1", "Sub 2"])
            ],
            data_geracao=datetime(2025, 1, 18, 10, 0, 0),
            versao_sistema="1.0.0",
            validacao_estrutural=True,
        )

        estatisticas = obter_estatisticas_questao(questao)

        assert estatisticas["total_perguntas"] == 2
        assert estatisticas["total_quesitos_fixos"] == 5
        assert estatisticas["total_quesitos_variaveis"] == 1
        assert estatisticas["total_topicos"] == 1
        assert estatisticas["id_gerado"] == "Q-STATS-ORAL-2025"
        assert estatisticas["validacao_passou"] is True

    def test_obter_estatisticas_questao_minima(self):
        questao = QuestaoJuridica(
            id_questao="Q-MIN-ORAL-2025",
            disciplina="Direito Civil",
            id_materia="MIN001",
            texto_apoio="",
            tipo_texto_apoio="situação hipotética",
            perguntas=[],
            padrao_resposta="",
            quesitos_fixos=obter_quesitos_fixos(),
            quesitos_especificos=[],
            topicos_avaliacao=[],
            data_geracao=datetime(2025, 1, 18, 12, 0, 0),
            versao_sistema="1.0.0",
            validacao_estrutural=False,
        )

        estatisticas = obter_estatisticas_questao(questao)

        assert estatisticas["total_perguntas"] == 0
        assert estatisticas["total_quesitos_fixos"] == 5
        assert estatisticas["total_quesitos_variaveis"] == 0
        assert estatisticas["total_topicos"] == 0
        assert estatisticas["tamanho_texto_apoio"] == 0
        assert estatisticas["tamanho_padrao_resposta"] == 0
        assert estatisticas["id_gerado"] == "Q-MIN-ORAL-2025"
        assert estatisticas["timestamp_geracao"] == "2025-01-18T12:00:00"
        assert estatisticas["validacao_passou"] is False


class TestIntegracaoFormatadorDeterministico:
    """Testes de integração do formatador determinístico."""

    def test_formatacao_deterministico_reproducivel(self):
        question_output = make_question_output(id_materia="REPRO001", disciplina="Direito Civil")
        answer_output = make_answer_output()
        timestamp = datetime(2025, 1, 18, 14, 30, 0)

        kwargs = {
            "question_output": question_output,
            "answer_output": answer_output,
            "quesitos_especificos": [],
            "disciplina": "Direito Civil",
            "id_materia": "REPRO001",
            "timestamp": timestamp,
        }

        resultado1 = formatar_questao_juridica_deterministicamente(**kwargs)
        resultado2 = formatar_questao_juridica_deterministicamente(**kwargs)

        assert resultado1.model_dump() == resultado2.model_dump()
        assert resultado1.id_questao == resultado2.id_questao
        assert resultado1.data_geracao == resultado2.data_geracao

    @pytest.mark.performance
    def test_formatacao_performance(self):
        """Formatação deve ser rápida mesmo com volume atípico de dados.

        Usa `Mock` no lugar dos modelos das crews porque o cenário (50 perguntas)
        viola de propósito o contrato de 2 perguntas — o alvo aqui é o custo da
        formatação, não a validação de entrada.
        """
        question_output = Mock()
        question_output.texto_apoio = "Lorem ipsum " * 1000
        question_output.tipo_texto_apoio = "situação hipotética"
        question_output.perguntas = [f"Pergunta {i}" for i in range(50)]

        answer_output = Mock()
        answer_output.padrao_resposta = "Padrão grande " * 200

        quesitos_muitos = [
            quesito_pergunta_valido(f"Analise o quesito jurídico {i} do caso apresentado")
            for i in range(20)
        ]

        start_time = time.time()
        resultado = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=quesitos_muitos,
            disciplina="Direito Civil",
            id_materia="PERF001",
        )
        execution_time = time.time() - start_time

        assert execution_time < 1.0
        assert isinstance(resultado, QuestaoJuridica)
        assert len(resultado.perguntas) == 50
        assert len(resultado.quesitos_especificos) == 20
