"""
Testes da API FastAPI.

Contrato real de `/gerar-questao` (`RespostaAPI`): `status` ("success"/"error"),
`mensagem`, `questao`, `tempo_execucao`, `arquivo_salvo`, `task_id`, `metadata`.
A versão anterior deste arquivo esperava `sucesso`/`erro`/`disciplina`, que nunca
existiram no modelo de resposta atual.

Os testes fazem patch de `api.executar_fluxo_por_payload` — o ponto exato que o
endpoint chama — em vez de alcançar `FlowManager` por dentro.
"""

import os
import sys
from datetime import datetime
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from src.oral_question_generation.api import app  # noqa: E402
from src.oral_question_generation.config import MATERIAS_OPCOES  # noqa: E402
from src.oral_question_generation.models.final_output import QuestaoJuridica  # noqa: E402
from src.oral_question_generation.models.flow_models import (  # noqa: E402
    FlowMetadata,
    FlowOutput,
)
from src.oral_question_generation.models.generation_context import (  # noqa: E402
    ContextReadiness,
    GenerationContext,
)
from src.oral_question_generation.quesitos_constantes import (  # noqa: E402
    obter_quesitos_fixos,
)

from .conftest import (  # noqa: E402
    PERGUNTAS_VALIDAS,
    padrao_resposta_valido,
    texto_apoio_valido,
)

client = TestClient(app)


@pytest.fixture
def questao_juridica() -> QuestaoJuridica:
    return QuestaoJuridica(
        id_questao="Q-TEST123-ORAL-2025",
        id_materia="45f88f55c75ad199792acf683fa8b616",
        disciplina="Direito Constitucional",
        texto_apoio=texto_apoio_valido(),
        tipo_texto_apoio="situação hipotética",
        perguntas=list(PERGUNTAS_VALIDAS),
        padrao_resposta=padrao_resposta_valido(),
        quesitos_fixos=obter_quesitos_fixos(),
        quesitos_especificos=[],
        topicos_avaliacao=[],
        data_geracao=datetime.now(),
        versao_sistema="1.0.0",
        validacao_estrutural=True,
    )


@pytest.fixture
def flow_output_sucesso(questao_juridica) -> FlowOutput:
    return FlowOutput(
        questao=questao_juridica,
        status="success",
        mensagem="Questão oral gerada com sucesso em 2.50s",
        success=True,
        flow_metadata=FlowMetadata(
            start_time=datetime.now(),
            end_time=datetime.now(),
            execution_time_seconds=2.5,
            total_tokens=1500,
        ),
    )


@pytest.fixture
def flow_output_erro() -> FlowOutput:
    return FlowOutput(
        questao=None,
        status="error",
        mensagem="Erro na geração: Erro simulado no fluxo",
        success=False,
        error_message="Erro simulado no fluxo",
        flow_metadata=FlowMetadata(start_time=datetime.now(), end_time=datetime.now()),
    )


@pytest.mark.api
class TestEndpointsInformativos:
    def test_rota_raiz(self):
        response = client.get("/")

        assert response.status_code == 200
        data = response.json()
        assert data["nome"] == "API de Geração de Questões Jurídicas Orais"
        assert "endpoints" in data
        assert data["endpoints"]["disciplinas"] == "/disciplinas"

    def test_health_check(self):
        """Regressão: `/health` importava `main` de forma absoluta e sempre falhava."""
        response = client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy", data.get("erro")
        assert "timestamp" in data

    def test_listar_disciplinas(self):
        response = client.get("/disciplinas")

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == len(MATERIAS_OPCOES)
        assert data["disciplinas_disponiveis"] == MATERIAS_OPCOES
        assert "Direito Constitucional" in data["disciplinas_disponiveis"]
        assert len(data["disciplinas_disponiveis"]) == 16

    def test_preparar_contexto_sem_gerar_questao(self):
        context = GenerationContext(
            context_id="ctx-api",
            discipline="Direito Civil",
            theme="contratos",
            research_query="contratos",
            readiness=ContextReadiness(
                ready=True,
                checks={"evidence_bundle_created": True},
            ),
            manifest="Readiness: READY",
        )
        with patch(
            "src.oral_question_generation.context_preparer.GenerationContextPreparer.prepare",
            return_value=context,
        ):
            response = client.post(
                "/contexts",
                json={"disciplina": "Direito Civil", "tema": "contratos"},
            )

        assert response.status_code == 200
        assert response.json()["context_id"] == "ctx-api"
        assert response.json()["ready"] is True


@pytest.mark.api
class TestValidacaoDeEntrada:
    def test_disciplina_invalida_retorna_400(self):
        response = client.post("/gerar-questao", json={"disciplina": "Disciplina Inexistente"})

        assert response.status_code == 400
        assert "não é válida" in response.json()["detail"]

    def test_sem_disciplina_retorna_422(self):
        response = client.post("/gerar-questao", json={})
        assert response.status_code == 422

    def test_disciplina_vazia_retorna_400(self):
        response = client.post("/gerar-questao", json={"disciplina": ""})
        assert response.status_code == 400


@pytest.mark.api
class TestGeracaoDeQuestao:
    @pytest.mark.parametrize(
        "disciplina",
        ["Direito Constitucional", "Direito Civil", "Direito Administrativo", "Direito Tributário"],
    )
    def test_disciplinas_validas(self, disciplina, flow_output_sucesso):
        with patch(
            "src.oral_question_generation.api.executar_fluxo_por_payload",
            return_value=flow_output_sucesso,
        ) as mock_exec:
            response = client.post("/gerar-questao", json={"disciplina": disciplina})

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"
        assert data["questao"] is not None
        mock_exec.assert_called_once_with({"disciplina": disciplina, "environment": "prod"})

    def test_sucesso_retorna_questao_completa(self, flow_output_sucesso):
        with patch(
            "src.oral_question_generation.api.executar_fluxo_por_payload",
            return_value=flow_output_sucesso,
        ):
            response = client.post("/gerar-questao", json={"disciplina": "Direito Constitucional"})

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"
        assert data["questao"]["id_questao"] == "Q-TEST123-ORAL-2025"
        assert data["questao"]["disciplina"] == "Direito Constitucional"
        assert len(data["questao"]["perguntas"]) == 2
        assert "quesitos_fixos" in data["questao"]
        assert data["tempo_execucao"] >= 0
        assert data["metadata"]["source"] == "api.py"

    def test_erro_no_fluxo_retorna_status_error(self, flow_output_erro):
        with patch(
            "src.oral_question_generation.api.executar_fluxo_por_payload",
            return_value=flow_output_erro,
        ):
            response = client.post("/gerar-questao", json={"disciplina": "Direito Civil"})

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "error"
        assert data["questao"] is None
        assert "Erro simulado no fluxo" in data["mensagem"]

    def test_excecao_inesperada_vira_resposta_de_erro(self):
        with patch(
            "src.oral_question_generation.api.executar_fluxo_por_payload",
            side_effect=RuntimeError("falha inesperada"),
        ):
            response = client.post("/gerar-questao", json={"disciplina": "Direito Civil"})

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "error"
        assert data["questao"] is None
        assert "falha inesperada" in data["mensagem"]

    def test_resposta_contem_todos_os_campos_do_contrato(self, flow_output_sucesso):
        with patch(
            "src.oral_question_generation.api.executar_fluxo_por_payload",
            return_value=flow_output_sucesso,
        ):
            response = client.post("/gerar-questao", json={"disciplina": "Direito Constitucional"})

        data = response.json()
        for campo in (
            "status",
            "mensagem",
            "questao",
            "tempo_execucao",
            "arquivo_salvo",
            "task_id",
            "metadata",
        ):
            assert campo in data, f"campo ausente no contrato: {campo}"


@pytest.mark.api
@pytest.mark.slow
class TestConcorrencia:
    def test_multiplas_requisicoes_simultaneas(self, flow_output_sucesso):
        import threading

        resultados = []

        def fazer_requisicao():
            response = client.post("/gerar-questao", json={"disciplina": "Direito Civil"})
            resultados.append(response.status_code)

        with patch(
            "src.oral_question_generation.api.executar_fluxo_por_payload",
            return_value=flow_output_sucesso,
        ):
            threads = [threading.Thread(target=fazer_requisicao) for _ in range(5)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

        assert len(resultados) == 5
        assert all(status == 200 for status in resultados)
