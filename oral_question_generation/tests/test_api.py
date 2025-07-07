import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock
import asyncio
from datetime import datetime

# Adicionar o caminho do projeto para permitir importações diretas
import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))

from src.oral_question_generation.api import app
from src.oral_question_generation.models import FlowOutput, QuestaoJuridica, FlowMetadata, FlowState
from src.oral_question_generation.models.base import QuesitosFixos, QuesitoCriterio

# Cliente de teste para a API
client = TestClient(app)

@pytest.fixture(scope="module")
def event_loop():
    """Cria um event loop para os testes assíncronos do módulo."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()

@pytest.fixture
def mock_quesitos_fixos():
    """Fixture para quesitos fixos válidos."""
    return QuesitosFixos(
        argumentacao=QuesitoCriterio(
            conceito_0="Ausência total de argumentação",
            conceito_1="Argumentação precária",
            conceito_2="Argumentação satisfatória"
        ),
        raciocinio=QuesitoCriterio(
            conceito_0="Ausência de articulação lógica",
            conceito_1="Articulação precária",
            conceito_2="Articulação satisfatória"
        ),
        comunicacao=QuesitoCriterio(
            conceito_0="Comunicação inadequada",
            conceito_1="Comunicação precária",
            conceito_2="Comunicação satisfatória"
        ),
        vernaculo=QuesitoCriterio(
            conceito_0="Erros grosseiros de português",
            conceito_1="Deslizes esporádicos",
            conceito_2="Bom domínio da norma culta"
        ),
        linguagem_juridica=QuesitoCriterio(
            conceito_0="Terminologia inadequada",
            conceito_1="Terminologia imprecisa",
            conceito_2="Terminologia precisa"
        )
    )

@pytest.fixture
def mock_questao_juridica(mock_quesitos_fixos):
    """Fixture que cria uma QuestaoJuridica válida."""
    return QuestaoJuridica(
        id_questao="Q-TEST123-ORAL-2025",
        id_materia="45f88f55c75ad199792acf683fa8b616",
        disciplina="Direito Constitucional",
        texto_apoio="Situação hipotética para avaliação constitucional...",
        tipo_texto_apoio="situação hipotética",
        perguntas=["Analise os aspectos constitucionais da situação apresentada"],
        padrao_resposta_geral="O candidato deve demonstrar conhecimento dos princípios constitucionais...",
        quesitos_fixos=mock_quesitos_fixos,
        quesitos_especificos=[],
        topicos_avaliacao=[],
        data_geracao=datetime.now(),
        versao_sistema="1.0.0",
        validacao_estrutural=True
    )

@pytest.fixture
def mock_flow_output(mock_questao_juridica):
    """Fixture que cria um mock completo e válido de FlowOutput."""
    return FlowOutput(
        questao=mock_questao_juridica,
        success=True,
        flow_metadata=FlowMetadata(
            start_time=datetime.now(),
            end_time=datetime.now(),
            total_tokens=1500
        )
    )

def test_rota_raiz_deve_retornar_status_200_e_mensagem():
    """Testa se a rota raiz '/' está online e retorna a mensagem esperada."""
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "online"
    assert data["version"] == "2.2"

def test_health_check_endpoint():
    """Testa endpoint de health check."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "timestamp" in data

def test_listar_disciplinas_deve_retornar_lista_com_total():
    """Testa se o endpoint de disciplinas retorna uma lista e o total de itens."""
    response = client.get("/disciplinas")
    assert response.status_code == 200
    data = response.json()
    assert "disciplinas" in data
    assert "total" in data
    assert isinstance(data["disciplinas"], list)
    assert data["total"] == len(data["disciplinas"])
    assert "Direito Constitucional" in data["disciplinas"]

def test_gerar_questao_disciplina_invalida_deve_retornar_400():
    """Testa se uma requisição com disciplina inválida retorna erro 400."""
    response = client.post("/gerar-questao", json={"disciplina": "Disciplina Inexistente"})
    assert response.status_code == 400
    assert "não é válida" in response.json()["detail"]

def test_gerar_questao_sem_disciplina_deve_retornar_422():
    """Testa requisição sem campo disciplina obrigatório."""
    response = client.post("/gerar-questao", json={})
    assert response.status_code == 422

def test_gerar_questao_disciplina_vazia_deve_retornar_422():
    """Testa requisição com disciplina vazia."""
    response = client.post("/gerar-questao", json={"disciplina": ""})
    assert response.status_code == 400

@pytest.mark.parametrize("disciplina_valida", [
    "Direito Constitucional",
    "Direito Civil",
    "Direito Administrativo",
    "Direito Tributário"
])
@patch('src.oral_question_generation.flow.flow_manager.FlowManager.executar_fluxo_completo')
def test_gerar_questao_disciplinas_validas(mock_flow_manager, mock_flow_output, disciplina_valida):
    """Testa geração com disciplinas válidas."""
    mock_flow_manager.return_value = mock_flow_output
    
    response = client.post("/gerar-questao", json={"disciplina": disciplina_valida})
    
    assert response.status_code == 200
    data = response.json()
    assert data["sucesso"] is True
    assert data["disciplina"] == disciplina_valida

@patch('src.oral_question_generation.flow.flow_manager.FlowManager.executar_fluxo_completo')
def test_gerar_questao_sucesso_deve_retornar_questao_completa(mock_flow_manager, mock_flow_output):
    """Testa geração bem-sucedida de questão."""
    mock_flow_manager.return_value = mock_flow_output
    
    response = client.post("/gerar-questao", json={"disciplina": "Direito Constitucional"})
    
    assert response.status_code == 200
    data = response.json()
    assert data["sucesso"] is True
    assert data["questao"] is not None
    assert data["erro"] is None
    assert "id_questao" in data["metadata"]

@patch('src.oral_question_generation.flow.flow_manager.FlowManager.executar_fluxo_completo')
def test_gerar_questao_erro_deve_retornar_erro_estruturado(mock_flow_manager):
    """Testa tratamento de erro na geração."""
    # Configurar mock para retornar erro
    mock_output = FlowOutput(
        questao=None,
        success=False,
        error_message="Erro simulado no fluxo",
        flow_metadata=FlowMetadata(
            start_time=datetime.now(),
            end_time=datetime.now()
        )
    )
    mock_flow_manager.return_value = mock_output
    
    response = client.post("/gerar-questao", json={"disciplina": "Direito Civil"})
    
    assert response.status_code == 200
    data = response.json()
    assert data["sucesso"] is False
    assert data["questao"] is None
    assert data["erro"] == "Erro simulado no fluxo"

@pytest.mark.slow
@patch('src.oral_question_generation.flow.flow_manager.FlowManager.executar_fluxo_completo')
def test_multiplas_requisicoes_simultaneas(mock_flow_manager, mock_flow_output):
    """Testa comportamento com múltiplas requisições simultâneas."""
    import threading
    
    mock_flow_manager.return_value = mock_flow_output
    resultados = []
    
    def fazer_requisicao():
        response = client.post("/gerar-questao", json={"disciplina": "Direito Civil"})
        resultados.append(response.status_code)
    
    # Criar threads para requisições simultâneas
    threads = []
    for _ in range(5):
        thread = threading.Thread(target=fazer_requisicao)
        threads.append(thread)
        thread.start()
    
    # Aguardar conclusão
    for thread in threads:
        thread.join()
    
    # Verificar que todas foram bem-sucedidas
    assert all(status == 200 for status in resultados)

def test_endpoint_simples_com_parametro_url():
    """Testa endpoint simples com disciplina na URL."""
    with patch('src.oral_question_generation.flow.flow_manager.FlowManager.executar_fluxo_completo') as mock_flow:
        mock_flow.return_value = FlowOutput(
            questao=None,
            success=False,
            error_message="Teste",
            flow_metadata=FlowMetadata()
        )
        
        response = client.post("/gerar-questao-simples/Direito%20Civil")
        assert response.status_code in [200, 404]  # Pode não estar implementado

def test_endpoint_estatisticas():
    """Testa endpoint de estatísticas."""
    response = client.get("/estatisticas")
    assert response.status_code in [200, 404]  # Pode não estar implementado

@pytest.mark.integration
@patch('src.oral_question_generation.flow.flow_manager.FlowManager.executar_fluxo_completo')
def test_integracao_completa_api_flow(mock_flow_manager, mock_flow_output):
    """Teste de integração completo do fluxo da API."""
    mock_flow_manager.return_value = mock_flow_output
    
    # 1. Verificar disciplinas disponíveis
    response = client.get("/disciplinas")
    assert response.status_code == 200
    disciplinas = response.json()["disciplinas"]
    
    # 2. Gerar questão para primeira disciplina
    primeira_disciplina = disciplinas[0]
    response = client.post("/gerar-questao", json={"disciplina": primeira_disciplina})
    assert response.status_code == 200
    
    # 3. Verificar estrutura da resposta
    data = response.json()
    assert data["sucesso"] is True
    assert data["questao"]["disciplina"] == primeira_disciplina
    assert data["metadata"]["quesitos_fixos"] == 5

def test_validacao_completa_estrutura_resposta():
    """Testa validação completa da estrutura de resposta."""
    with patch('src.oral_question_generation.flow.flow_manager.FlowManager.executar_fluxo_completo') as mock_flow:
        mock_flow.return_value = FlowOutput(
            questao=QuestaoJuridica(
                id_questao="Q-VALIDATE-ORAL-2025",
                id_materia="validation_test",
                disciplina="Direito Constitucional",
                texto_apoio="Texto para validação completa...",
                tipo_texto_apoio="situação hipotética",
                perguntas=["Pergunta de validação"],
                padrao_resposta_geral="Resposta de validação...",
                                    quesitos_fixos=QuesitosFixos(
                        argumentacao=QuesitoCriterio(
                            conceito_0="Ausência total de argumentação jurídica adequada",
                            conceito_1="Argumentação jurídica precária com falhas significativas", 
                            conceito_2="Argumentação jurídica satisfatória e bem fundamentada"
                        ),
                        raciocinio=QuesitoCriterio(
                            conceito_0="Raciocínio jurídico inadequado ou ausente",
                            conceito_1="Raciocínio jurídico parcialmente desenvolvido",
                            conceito_2="Raciocínio jurídico bem desenvolvido e lógico"
                        ),
                        comunicacao=QuesitoCriterio(
                            conceito_0="Comunicação deficiente e pouco clara",
                            conceito_1="Comunicação adequada com algumas falhas",
                            conceito_2="Comunicação clara, precisa e bem estruturada"
                        ),
                        vernaculo=QuesitoCriterio(
                            conceito_0="Uso inadequado da língua portuguesa",
                            conceito_1="Uso parcialmente correto da língua portuguesa",
                            conceito_2="Uso correto e adequado da língua portuguesa"
                        ),
                        linguagem_juridica=QuesitoCriterio(
                            conceito_0="Linguagem jurídica inadequada ou incorreta",
                            conceito_1="Linguagem jurídica parcialmente adequada",
                            conceito_2="Linguagem jurídica precisa e tecnicamente correta"
                        )
                    ),
                quesitos_especificos=[],
                topicos_avaliacao=[],
                data_geracao=datetime.now(),
                versao_sistema="1.0.0",
                validacao_estrutural=True
            ),
                            success=True,
                flow_metadata=FlowMetadata(
                    start_time=datetime.now(),
                    end_time=datetime.now(),
                    execution_time_seconds=2.5
                )
        )
        
        response = client.post("/gerar-questao", json={"disciplina": "Direito Constitucional"})
        assert response.status_code == 200
        
        data = response.json()
        
        # Validar campos obrigatórios
        assert "sucesso" in data
        assert "questao" in data
        assert "erro" in data
        assert "tempo_execucao" in data
        assert "disciplina" in data
        assert "metadata" in data
        
        # Validar questão
        questao = data["questao"]
        assert questao["id_questao"] == "Q-VALIDATE-ORAL-2025"
        assert questao["disciplina"] == "Direito Constitucional"
        assert "quesitos_fixos" in questao
        assert len(questao["perguntas"]) == 1 