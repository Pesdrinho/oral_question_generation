import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock
import asyncio
from datetime import datetime

# Adicionar o caminho do projeto para permitir importações diretas
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))

from src.oral_question_generation.api import app, tarefas_em_andamento
from src.oral_question_generation.models import FlowOutput, QuestaoJuridica, FlowMetadata, FlowState

# Cliente de teste para a API
client = TestClient(app)

@pytest.fixture(scope="module")
def event_loop():
    """Cria um event loop para os testes assíncronos do módulo."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()

@pytest.fixture
def mock_flow_output():
    """Fixture que cria um mock completo e válido de FlowOutput."""
    quesitos_fixos_mock = {
        "argumentacao": {"conceito_0": "a", "conceito_1": "b"},
        "raciocinio": {"conceito_0": "a", "conceito_1": "b"},
        "comunicacao": {"conceito_0": "a", "conceito_1": "b"},
        "vernaculo": {"conceito_0": "a", "conceito_1": "b"},
        "linguagem_juridica": {"conceito_0": "a", "conceito_1": "b"}
    }
    
    return FlowOutput(
        questao=QuestaoJuridica(
            id_questao="mock_id",
            id_materia="direito_constitucional",
            disciplina="Direito Constitucional",
            texto_apoio="Texto de apoio mock.",
            tipo_texto_apoio="Situação hipotética",
            perguntas=["Pergunta mock 1?"],
            perguntas_com_respostas=[{"pergunta": "P1", "resposta": "R1"}],
            padrao_resposta_geral="Padrão de resposta mock.",
            quesitos_fixos=quesitos_fixos_mock,
            data_geracao=datetime.now(),
            versao_sistema="2.1.0"
        ),
        flow_metadata=FlowMetadata(),
        estado_final=FlowState(disciplina="Direito Constitucional"),
        status="success",
        mensagem="Questão gerada com sucesso via mock."
    )

def test_rota_raiz_deve_retornar_status_200_e_mensagem():
    """Testa se a rota raiz '/' está online e retorna a mensagem esperada."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "online"
    assert "API de Geração de Questões Jurídicas" in data["mensagem"]

def test_listar_materias_deve_retornar_lista_com_total():
    """Testa se o endpoint de matérias retorna uma lista e o total de itens."""
    response = client.get("/materias")
    assert response.status_code == 200
    data = response.json()["dados"]
    assert "materias" in data
    assert "total" in data
    assert isinstance(data["materias"], list)
    assert data["total"] == len(data["materias"])
    assert "Direito Constitucional" in data["materias"]

def test_iniciar_geracao_disciplina_invalida_deve_retornar_400():
    """Testa se uma requisição com disciplina inválida retorna erro 400."""
    response = client.post("/gerar-questao", json={"disciplina": "Disciplina Inexistente"})
    assert response.status_code == 400
    assert "não encontrada" in response.json()["detail"]

@patch('src.oral_question_generation.api.gerar_questao_background', new_callable=AsyncMock)
def test_iniciar_geracao_sucesso_deve_retornar_200_e_id_tarefa(mock_background_task):
    """Testa o início bem-sucedido de uma geração, verificando o retorno 200 e o ID da tarefa."""
    disciplina = "Direito do Trabalho"
    response = client.post("/gerar-questao", json={"disciplina": disciplina})
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "iniciado"
    assert "id_tarefa" in data["dados"]
    assert data["dados"]["disciplina"] == disciplina
    
    # Verifica se a tarefa em background foi chamada
    mock_background_task.assert_called_once()
    
    # Limpa o dicionário de tarefas para não interferir em outros testes
    tarefas_em_andamento.clear()

def test_verificar_status_tarefa_inexistente_deve_retornar_404():
    """Testa se a consulta por um ID de tarefa inexistente retorna erro 404."""
    response = client.get("/status-tarefa/id_inexistente")
    assert response.status_code == 404
    assert "não encontrada" in response.json()["detail"]

def test_verificar_status_tarefa_existente_retorna_dados():
    """Testa a consulta de status de uma tarefa em andamento."""
    tarefa_id = "teste_id_123"
    tarefas_em_andamento[tarefa_id] = {
        "status": "processando",
        "progresso": 50,
        "disciplina": "Direito Penal",
        "timestamp_inicio": "2024-01-01T12:00:00",
        "logs": ["Iniciado"]
    }
    
    response = client.get(f"/status-tarefa/{tarefa_id}")
    assert response.status_code == 200
    data = response.json()["dados"]
    assert data["id_tarefa"] == tarefa_id
    assert data["status"] == "processando"
    assert data["progresso"] == 50
    
    # Limpa o dicionário de tarefas
    tarefas_em_andamento.clear()

@pytest.mark.asyncio
@patch('src.oral_question_generation.main.executar_fluxo_principal')
async def test_fluxo_background_deve_atualizar_status_sucesso(mock_executar_fluxo, mock_flow_output):
    """
    Testa o fluxo completo da tarefa em background, simulando um resultado de sucesso
    e verificando se o status da tarefa é atualizado para 'concluido'.
    """
    # Mocar a função principal para retornar um FlowOutput de sucesso
    mock_executar_fluxo.return_value = mock_flow_output
    
    from src.oral_question_generation.api import gerar_questao_background, PayloadEntrada
    
    tarefa_id = "tarefa_sucesso_id"
    payload = PayloadEntrada(disciplina="Direito Constitucional")
    
    # Inicializa a tarefa no dicionário
    tarefas_em_andamento[tarefa_id] = {}
    
    # Executa a corrotina
    await gerar_questao_background(tarefa_id, payload)
    
    # Verifica o estado final da tarefa
    tarefa_final = tarefas_em_andamento[tarefa_id]
    assert tarefa_final["status"] == "concluido"
    assert tarefa_final["progresso"] == 100
    assert tarefa_final["resultado"]["status"] == "success"
    assert "Questão gerada com sucesso" in tarefa_final["logs"][-2]
    
    # Limpa o dicionário de tarefas
    tarefas_em_andamento.clear()

@pytest.mark.asyncio
@patch('src.oral_question_generation.main.executar_fluxo_principal')
async def test_fluxo_background_deve_tratar_excecao(mock_executar_fluxo):
    """
    Testa o tratamento de exceção no fluxo em background, garantindo que
    o status da tarefa seja atualizado para 'erro' com a mensagem correta.
    """
    # Mocar a função principal para levantar uma exceção
    mensagem_erro_original = "Erro simulado na camada inferior"
    mock_executar_fluxo.side_effect = Exception(mensagem_erro_original)
    
    from src.oral_question_generation.api import gerar_questao_background, PayloadEntrada
    
    tarefa_id = "tarefa_erro_id"
    payload = PayloadEntrada(disciplina="Direito Administrativo")
    
    # Inicializa a tarefa no dicionário
    tarefas_em_andamento[tarefa_id] = {"logs": []}
    
    # Executa a corrotina
    await gerar_questao_background(tarefa_id, payload)
    
    # Verifica o estado final da tarefa
    tarefa_final = tarefas_em_andamento[tarefa_id]
    assert tarefa_final["status"] == "erro"
    assert tarefa_final["progresso"] == 100
    
    # Verifica a mensagem de erro encapsulada
    mensagem_esperada = f"Erro interno: {mensagem_erro_original}"
    assert tarefa_final["mensagem"] == mensagem_esperada
    assert f"ERRO - {mensagem_esperada}" in tarefa_final["logs"][-1]
    
    # Limpa o dicionário de tarefas
    tarefas_em_andamento.clear() 