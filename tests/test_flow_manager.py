"""
Testes unitários do FlowManager.

O FlowManager não possui mais um `ErrorHandler` injetado: os erros são
capturados em `executar_fluxo_completo` e devolvidos dentro do `FlowOutput`
(`success=False` + `error_message`). Os testes abaixo refletem essa API.

Nota: `_construir_questao_simples` e `_criar_questao_fallback` estão marcados
para remoção (fail-closed) — a formatação que falha deve produzir um
`FlowOutput` de erro em vez de uma questão placeholder. Por isso não são
cobertos aqui.
"""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from src.oral_question_generation.config import MATERIAS
from src.oral_question_generation.flow.flow_manager import FlowManager
from src.oral_question_generation.log_utils import FlowLogger
from src.oral_question_generation.models.final_output import QuestaoJuridica
from src.oral_question_generation.models.flow_models import (
    FlowInput,
    FlowMetadata,
    FlowOutput,
)
from src.oral_question_generation.quesitos_constantes import obter_quesitos_fixos

from .conftest import PERGUNTAS_VALIDAS, padrao_resposta_valido, texto_apoio_valido

DISCIPLINA_VALIDA = "Direito Constitucional"


def questao_valida(disciplina: str = "Direito Civil") -> QuestaoJuridica:
    return QuestaoJuridica(
        id_questao="Q-TEST-ORAL-2025",
        id_materia=MATERIAS.get(disciplina, "TEST"),
        disciplina=disciplina,
        texto_apoio=texto_apoio_valido(),
        tipo_texto_apoio="situação hipotética",
        perguntas=list(PERGUNTAS_VALIDAS),
        padrao_resposta=padrao_resposta_valido(),
        topicos_avaliacao=[],
        quesitos_fixos=obter_quesitos_fixos(),
        quesitos_especificos=[],
        validacao_estrutural=True,
    )


@pytest.fixture
def flow_manager() -> FlowManager:
    return FlowManager(logger=Mock(spec=FlowLogger))


@pytest.mark.unit
class TestInicializacao:
    def test_logger_injetado_e_usado(self):
        logger = Mock(spec=FlowLogger)
        manager = FlowManager(logger=logger)

        assert manager.logger is logger
        logger.info.assert_called_once_with("FlowManager inicializado")

    def test_logger_criado_automaticamente(self):
        manager = FlowManager()
        assert isinstance(manager.logger, FlowLogger)


@pytest.mark.unit
class TestValidacaoDeDisciplina:
    def test_disciplina_valida_passa_inalterada(self, flow_manager):
        assert flow_manager._validar_disciplina(DISCIPLINA_VALIDA) == DISCIPLINA_VALIDA

    @pytest.mark.parametrize("valor", ["", "   ", None])
    def test_disciplina_vazia_deve_falhar(self, flow_manager, valor):
        with pytest.raises(ValueError, match="não pode estar vazia"):
            flow_manager._validar_disciplina(valor)

    def test_disciplina_desconhecida_deve_falhar(self, flow_manager):
        with pytest.raises(ValueError, match="não é suportada"):
            flow_manager._validar_disciplina("Direito Espacial")

    def test_disciplina_desconhecida_nao_e_substituida_silenciosamente(self, flow_manager):
        """Regressão: antes, disciplina inválida virava a primeira de MATERIAS."""
        with pytest.raises(ValueError):
            flow_manager._validar_disciplina("Direito Espacial")

    @pytest.mark.parametrize("disciplina", list(MATERIAS))
    def test_todas_as_materias_configuradas_sao_aceitas(self, flow_manager, disciplina):
        assert flow_manager._validar_disciplina(disciplina) == disciplina


@pytest.mark.unit
class TestExecutarQuestaoFlow:
    @patch("src.oral_question_generation.flow.flow_manager.QuestaoFlow")
    def test_retorna_formatter_output_do_flow(self, mock_flow_class, flow_manager):
        questao = questao_valida()
        mock_flow = Mock()
        # O passo final do flow grava a questão no estado tipado.
        mock_flow.state.formatter_output = questao
        mock_flow.kickoff.return_value = Mock(formatter_output=questao)
        mock_flow_class.return_value = mock_flow

        flow_input = FlowInput(disciplina="Direito Civil", id_materia="CIV001")
        resultado = flow_manager._executar_questao_flow(flow_input, FlowMetadata())

        assert resultado is questao
        mock_flow_class.assert_called_once_with(logger=flow_manager.logger)
        mock_flow.kickoff.assert_called_once()

    @patch("src.oral_question_generation.flow.flow_manager.QuestaoFlow")
    def test_excecao_do_flow_propaga(self, mock_flow_class, flow_manager):
        mock_flow = Mock()
        mock_flow.kickoff.side_effect = RuntimeError("Erro de execução")
        mock_flow_class.return_value = mock_flow

        flow_input = FlowInput(disciplina="Direito Civil", id_materia="CIV001")

        with pytest.raises(RuntimeError, match="Erro de execução"):
            flow_manager._executar_questao_flow(flow_input, FlowMetadata())


@pytest.mark.unit
class TestExecutarFluxoCompleto:
    @patch("src.oral_question_generation.flow.flow_manager.QuestaoFlow")
    def test_sucesso_produz_flow_output_valido(self, mock_flow_class, flow_manager):
        questao = questao_valida(DISCIPLINA_VALIDA)
        mock_flow = Mock()
        mock_flow.state.formatter_output = questao
        mock_flow.kickoff.return_value = Mock(formatter_output=questao)
        mock_flow_class.return_value = mock_flow

        resultado = flow_manager.executar_fluxo_completo(DISCIPLINA_VALIDA)

        assert isinstance(resultado, FlowOutput)
        assert resultado.success is True
        assert resultado.questao is questao
        assert resultado.error_message is None
        assert resultado.execution_info["disciplina"] == DISCIPLINA_VALIDA
        assert resultado.flow_metadata.execution_time_seconds is not None

    def test_disciplina_invalida_retorna_erro(self, flow_manager):
        resultado = flow_manager.executar_fluxo_completo("Disciplina Inexistente")

        assert isinstance(resultado, FlowOutput)
        assert resultado.success is False
        assert resultado.questao is None
        assert "não é suportada" in resultado.error_message
        assert resultado.execution_info["erro_ocorrido"] is True

    @patch("src.oral_question_generation.flow.flow_manager.QuestaoFlow")
    def test_falha_do_flow_vira_flow_output_de_erro(self, mock_flow_class, flow_manager):
        mock_flow = Mock()
        mock_flow.kickoff.side_effect = RuntimeError("Erro no flow")
        mock_flow_class.return_value = mock_flow

        resultado = flow_manager.executar_fluxo_completo("Direito Civil")

        assert resultado.success is False
        assert resultado.questao is None
        assert "Erro no flow" in resultado.error_message
        assert resultado.execution_info["erro_ocorrido"] is True


@pytest.mark.unit
class TestEstatisticasExecucao:
    def test_estatisticas_de_execucao_bem_sucedida(self, flow_manager):
        metadata = FlowMetadata(
            start_time=datetime(2025, 1, 18, 10, 0, 0),
            end_time=datetime(2025, 1, 18, 10, 0, 2, 500000),
            execution_time_seconds=2.5,
        )
        flow_output = FlowOutput(
            questao=questao_valida(),
            success=True,
            execution_info={"disciplina": "Direito Civil"},
            flow_metadata=metadata,
        )

        stats = flow_manager.obter_estatisticas_execucao(flow_output)

        assert isinstance(stats, dict)
        assert stats["sucesso"] is True
        assert stats["tempo_execucao_segundos"] == 2.5
        assert stats["disciplina"] == "Direito Civil"


@pytest.mark.performance
class TestFlowManagerPerformance:
    def test_validacao_disciplina_e_barata(self, flow_manager):
        import time

        start = time.time()
        for _ in range(1000):
            flow_manager._validar_disciplina(DISCIPLINA_VALIDA)
        assert (time.time() - start) < 1.0
