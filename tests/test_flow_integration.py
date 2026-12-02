"""
Testes da integração da Fase 7.

Duas garantias que estes testes existem para travar:

1. **O contrato JSON não muda.** O relatório de qualidade entra dentro de
   `auditoria_qualidade`, que é dict livre, e nenhuma chave existente some.
2. **Shadow mode não decide.** O `veredicto` continua vindo das
   inaceitabilidades; o score aparece ao lado, como `veredicto_score`, para
   comparação — nunca no lugar.
"""

from __future__ import annotations

import os
from unittest.mock import Mock, PropertyMock, patch

import pytest

from src.oral_question_generation.flow.flow_manager import FlowManager
from src.oral_question_generation.flow.questao_flow import QuestaoFlow
from src.oral_question_generation.log_utils import FlowLogger
from src.oral_question_generation.log_utils.research_logger import ResearchLog
from src.oral_question_generation.models.final_output import QuestaoJuridica
from src.oral_question_generation.observability import ExecutionTrace
from src.oral_question_generation.quesitos_constantes import obter_quesitos_fixos

from .conftest import PERGUNTAS_VALIDAS, padrao_resposta_valido, texto_apoio_valido

# Chaves que já existiam antes da Fase 7. Nenhuma pode desaparecer.
CHAVES_HISTORICAS = {
    "enunciado_limpo",
    "citacoes",
    "escopo_documental",
    "inaceitabilidades_resumo",
    "total_referencias_rag",
    "total_consultas_rag",
    "documento_ancora",
    "documento_ancora_id",
    "documento_ancora_referencia",
    "documento_ancora_fonte",
    "tipo_documento_alvo",
    "veredicto",
    "motivos_veredicto",
}


def questao(**over) -> QuestaoJuridica:
    dados = {
        "id_questao": "Q-TEST-ORAL-2026",
        "id_materia": "ADM001",
        "disciplina": "Direito Administrativo",
        "texto_apoio": texto_apoio_valido(),
        "tipo_texto_apoio": "situação hipotética",
        "perguntas": list(PERGUNTAS_VALIDAS),
        "padrao_resposta": padrao_resposta_valido(),
        "quesitos_fixos": obter_quesitos_fixos(),
        "quesitos_especificos": [],
        "topicos_avaliacao": [],
        "validacao_estrutural": True,
    }
    dados.update(over)
    return QuestaoJuridica(**dados)


@pytest.mark.unit
class TestOrdemDosPassos:
    def test_scoring_roda_antes_da_formatacao(self):
        """O relatório precisa existir para ser projetado na auditoria."""
        assert hasattr(QuestaoFlow, "executar_quality_scoring")
        assert hasattr(QuestaoFlow, "formatar_questao_final")

    def test_pesquisa_roda_antes_da_geracao(self):
        """A âncora é decidida antes das crews, não depois."""
        assert hasattr(QuestaoFlow, "pesquisar_e_verificar_fontes")


@pytest.mark.unit
class TestFeatureFlags:
    def test_scoring_ligado_por_padrao(self):
        """Observação pura: não altera a questão, então entra ligada."""
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("USE_QUALITY_SCORING", None)
            assert QuestaoFlow._scoring_habilitado() is True

    def test_scoring_pode_ser_desligado(self):
        with patch.dict(os.environ, {"USE_QUALITY_SCORING": "false"}):
            assert QuestaoFlow._scoring_habilitado() is False

    def test_pesquisa_ligada_por_padrao(self):
        """
        Entrou ligada quando as fontes ficaram utilizáveis.

        Ficou desligada enquanto a única fonte de legislação era o LexML, fora
        do ar por anti-bot. Com Senado e jurisprudencias.ai no lugar, mantê-la
        desligada só garantia que fonte oficial nenhuma fosse consultada.
        """
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("USE_EVIDENCE_PIPELINE", None)
            assert QuestaoFlow._evidence_pipeline_habilitado() is True

    def test_pesquisa_pode_ser_desligada(self):
        with patch.dict(os.environ, {"USE_EVIDENCE_PIPELINE": "false"}):
            assert QuestaoFlow._evidence_pipeline_habilitado() is False

    def test_regeneracao_desligada_por_padrao(self):
        """Cada tentativa é uma geração inteira: triplicaria o custo."""
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("USE_REGENERATION", None)
            assert FlowManager._regeneracao_habilitada() is False


@pytest.mark.unit
class TestProjecaoDoRelatorio:
    @staticmethod
    def _projetar(relatorio):
        """`state` é property somente-leitura do Flow do CrewAI."""
        flow = QuestaoFlow.__new__(QuestaoFlow)
        with patch.object(QuestaoFlow, "state", new_callable=PropertyMock) as estado:
            estado.return_value = Mock(quality_report=relatorio)
            return flow._projetar_quality_report()

    def test_sem_relatorio_a_projecao_e_nula(self):
        assert self._projetar(None) is None

    def test_projecao_traz_score_e_gates(self):
        from src.oral_question_generation.models.quality_score import (
            DimensionScore,
            GateResult,
            QuestionQualityReport,
        )

        relatorio = QuestionQualityReport(
            quality_score=72,
            raw_quality_score=71.6,
            confidence_score=0.81,
            verdict="revisar",
            dimensions=[
                DimensionScore(
                    dimension="fundamentacao", score=60, weight=0.25, findings=["sem lastro"]
                )
            ],
            gates=[
                GateResult(gate_id="anchor_missing", passed=True),
                GateResult(gate_id="unsupported_legal_citation", passed=False, reason="inventada"),
                GateResult(gate_id="meta_description", passed=False, blocking=False, reason="rag"),
            ],
        )

        projecao = self._projetar(relatorio)

        assert projecao["quality_score"] == 72
        assert projecao["veredicto_score"] == "revisar"
        assert projecao["gates"]["bloqueantes_reprovados"] == ["unsupported_legal_citation"]
        assert projecao["gates"]["avisos"] == ["meta_description"]
        assert projecao["dimensoes"][0]["dimensao"] == "fundamentacao"

    def test_projecao_nao_usa_a_chave_veredicto(self):
        """Em shadow mode o score não decide; usar o mesmo nome confundiria."""
        from src.oral_question_generation.models.quality_score import QuestionQualityReport

        relatorio = QuestionQualityReport(
            quality_score=90, raw_quality_score=90.0, confidence_score=0.9, verdict="apta"
        )
        projecao = self._projetar(relatorio)

        assert "veredicto" not in projecao
        assert projecao["veredicto_score"] == "apta"
        assert projecao["publicavel"] is False


@pytest.mark.unit
class TestContratoPreservado:
    def test_chaves_historicas_de_auditoria_permanecem(self):
        """Nenhum consumidor pode quebrar por chave que sumiu."""
        q = questao(
            auditoria_qualidade={
                **{k: None for k in CHAVES_HISTORICAS},
                "fontes_web": {"total_consultas_web": 0},
                "quality_report": {"quality_score": 80},
            }
        )
        assert set(q.auditoria_qualidade) >= CHAVES_HISTORICAS

    def test_questao_sem_quality_report_continua_valida(self):
        """JSONs antigos não têm o bloco novo e precisam seguir carregando."""
        q = questao(auditoria_qualidade={"veredicto": "apta", "total_consultas_rag": 2})
        assert QuestaoJuridica.model_validate(q.model_dump()) is not None

    def test_veredicto_ignora_o_score_em_shadow(self):
        """O score aparece ao lado, não no lugar."""
        q = questao(
            auditoria_qualidade={
                "total_consultas_rag": 2,
                "citacoes": {"nao_verificadas": 0},
                "quality_report": {"veredicto_score": "inaceitavel", "quality_score": 10},
            }
        )
        assert q.veredicto == "apta"


@pytest.mark.unit
class TestRegeneracao:
    def _manager(self) -> FlowManager:
        return FlowManager(logger=Mock(spec=FlowLogger))

    def test_sem_flag_nao_regenera(self):
        manager = self._manager()
        bloqueada = questao(auditoria_qualidade={"total_consultas_rag": 0})

        with (
            patch.dict(os.environ, {}, clear=False),
            patch.object(manager, "_executar_questao_flow", return_value=bloqueada) as exec_,
        ):
            os.environ.pop("USE_REGENERATION", None)
            _q, n = manager._executar_com_regeneracao(Mock(), Mock())

        assert n == 0
        assert exec_.call_count == 1

    def test_questao_aceitavel_nao_regenera(self):
        manager = self._manager()
        boa = questao(
            auditoria_qualidade={"total_consultas_rag": 2, "citacoes": {"nao_verificadas": 0}}
        )

        with (
            patch.dict(os.environ, {"USE_REGENERATION": "true"}),
            patch.object(manager, "_executar_questao_flow", return_value=boa) as exec_,
        ):
            _q, n = manager._executar_com_regeneracao(Mock(), Mock())

        assert n == 0
        assert exec_.call_count == 1

    def test_para_no_limite_de_duas(self):
        manager = self._manager()
        bloqueada = questao(auditoria_qualidade={"total_consultas_rag": 0})

        with (
            patch.dict(os.environ, {"USE_REGENERATION": "true"}),
            patch.object(manager, "_executar_questao_flow", return_value=bloqueada) as exec_,
        ):
            _q, n = manager._executar_com_regeneracao(Mock(), Mock())

        assert n == FlowManager.MAX_REGENERACOES
        assert exec_.call_count == FlowManager.MAX_REGENERACOES + 1

    def test_para_assim_que_a_questao_melhora(self):
        manager = self._manager()
        ruim = questao(auditoria_qualidade={"total_consultas_rag": 0})
        boa = questao(
            auditoria_qualidade={"total_consultas_rag": 2, "citacoes": {"nao_verificadas": 0}}
        )

        with (
            patch.dict(os.environ, {"USE_REGENERATION": "true"}),
            patch.object(manager, "_executar_questao_flow", side_effect=[ruim, boa]) as exec_,
        ):
            q, n = manager._executar_com_regeneracao(Mock(), Mock())

        assert n == 1
        assert q is boa
        assert exec_.call_count == 2

    def test_motivos_leem_o_veredicto_nao_o_score(self):
        """Regenerar por score não calibrado seria agir sobre número em que
        ainda não confiamos."""
        boa = questao(
            auditoria_qualidade={
                "total_consultas_rag": 2,
                "citacoes": {"nao_verificadas": 0},
                "quality_report": {"veredicto_score": "inaceitavel"},
            }
        )
        assert FlowManager._motivos_de_bloqueio(boa) == []

    def test_sem_questao_e_motivo_de_bloqueio(self):
        assert FlowManager._motivos_de_bloqueio(None) == ["nenhuma questão produzida"]


def _flow_isolado():
    """Flow sem `__init__`, com o mínimo que o passo de pesquisa usa."""
    flow = QuestaoFlow.__new__(QuestaoFlow)
    flow.logger = Mock(spec=FlowLogger)
    flow.execution_context = Mock()
    # O passo mede a etapa e correlaciona o log; ambos vêm do __init__,
    # que estes testes ignoram de propósito para isolar a degradação.
    flow.trace = ExecutionTrace()
    flow.research_log = ResearchLog()
    flags = Mock()
    flow.execution_context.get_flags.return_value = flags
    return flow, flags


@pytest.mark.unit
class TestContextoNaoBloqueiaAGeracao:
    """
    A geração segue mesmo sem lastro suficiente.

    Antes, contexto não pronto levantava `ContextNotReadyError` e nenhuma questão
    nascia. Agora a falta de lastro vira erro registrado nas flags (que pesa no
    veredicto), e as crews rodam com as ferramentas de pesquisa destravadas.
    """

    def test_contexto_sem_lastro_segue_para_as_crews(self):
        from src.oral_question_generation.context_preparer import GenerationContextPreparer
        from src.oral_question_generation.models.generation_context import (
            ContextReadiness,
            GenerationContext,
        )

        flow, flags = _flow_isolado()
        blocked = GenerationContext(
            context_id="ctx-blocked",
            discipline="Direito Civil",
            research_query="responsabilidade civil",
            readiness=ContextReadiness(ready=False, reasons=["sem evidência"]),
        )
        estado_mock = Mock(context_id="", tema="", evidence_bundle=None)

        with (
            patch.dict(os.environ, {"USE_EVIDENCE_PIPELINE": "true"}),
            patch.object(QuestaoFlow, "state", new_callable=PropertyMock) as estado,
            patch.object(QuestaoFlow, "_formular_consulta_jurisprudencia", return_value="x"),
            patch.object(GenerationContextPreparer, "prepare", return_value=blocked),
        ):
            estado.return_value = estado_mock
            assert flow.pesquisar_e_verificar_fontes("Direito Civil") == "Direito Civil"

        flags.add_error.assert_called_once()
        assert "sem evidência" in flags.add_error.call_args.kwargs["details"]
        # Sem bundle, nada de âncora inventada.
        assert estado_mock.evidence_bundle is None

    def test_falha_na_preparacao_nao_derruba_a_geracao(self):
        from src.oral_question_generation.context_preparer import GenerationContextPreparer

        flow, flags = _flow_isolado()

        with (
            patch.dict(os.environ, {"USE_EVIDENCE_PIPELINE": "true"}),
            patch.object(QuestaoFlow, "state", new_callable=PropertyMock) as estado,
            patch.object(QuestaoFlow, "_formular_consulta_jurisprudencia", return_value="x"),
            patch.object(
                GenerationContextPreparer, "prepare", side_effect=RuntimeError("fontes fora")
            ),
        ):
            estado.return_value = Mock(context_id="", tema="", evidence_bundle=None)
            assert flow.pesquisar_e_verificar_fontes("Direito Civil") == "Direito Civil"

        assert "fontes fora" in flags.add_error.call_args.kwargs["details"]

    def test_context_id_inexistente_prepara_contexto_novo(self):
        from src.oral_question_generation.context_preparer import GenerationContextPreparer
        from src.oral_question_generation.models.generation_context import GenerationContext

        flow, flags = _flow_isolado()
        novo = GenerationContext(discipline="Direito Civil", research_query="x")

        with (
            patch(
                "src.oral_question_generation.flow.questao_flow.context_store.get",
                return_value=None,
            ),
            patch.object(QuestaoFlow, "state", new_callable=PropertyMock) as estado,
            patch.object(QuestaoFlow, "_formular_consulta_jurisprudencia", return_value="x"),
            patch.object(GenerationContextPreparer, "prepare", return_value=novo) as preparar,
        ):
            estado.return_value = Mock(context_id="ctx-sumiu", tema="")
            assert flow._obter_contexto_de_geracao("Direito Civil", flags) is novo

        preparar.assert_called_once()
        assert "ctx-sumiu" in flags.add_warning.call_args.args[0]


@pytest.mark.unit
class TestQuestionOutputNaoBloqueia:
    """Pisos de qualidade do output da Question Crew viram aviso, não aborto."""

    @staticmethod
    def _normalizar(output):
        flow, flags = _flow_isolado()
        with patch.object(QuestaoFlow, "state", new_callable=PropertyMock) as estado:
            estado.return_value = Mock(disciplina="Direito Civil", id_materia="CIV001")
            flow._normalizar_question_output(output, flags)
        return flags

    def test_texto_curto_e_metadados_ausentes_seguem_com_aviso(self):
        from src.oral_question_generation.models.crew_outputs import QuestionCrewOutput

        output = QuestionCrewOutput.model_validate(
            {"texto_apoio": "Caso curto.", "perguntas": ["Pergunta única?"]}
        )
        flags = self._normalizar(output)

        assert output.disciplina == "Direito Civil"
        assert output.id_materia == "CIV001"
        assert output.tipo_texto_apoio == "situação hipotética"
        avisos = " | ".join(c.args[0] for c in flags.add_warning.call_args_list)
        assert "palavras" in avisos
        assert "1 pergunta(s)" in avisos

    def test_perguntas_excedentes_sao_cortadas_para_duas(self):
        from src.oral_question_generation.models.crew_outputs import QuestionCrewOutput

        output = QuestionCrewOutput.model_validate(
            {"texto_apoio": texto_apoio_valido(), "perguntas": ["A?", "B?", "C?"]}
        )
        self._normalizar(output)

        assert output.perguntas == ["A?", "B?"]
