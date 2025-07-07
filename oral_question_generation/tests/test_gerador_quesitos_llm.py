"""
Testes unitários para o gerador de quesitos via LLM.

Este módulo testa as funcionalidades de geração de quesitos específicos
usando LLM, incluindo processamento de respostas e fallbacks.
"""

import pytest
from unittest.mock import Mock, patch, MagicMock
import json

from src.oral_question_generation.gerador_quesitos_llm import (
    GeradorQuesitosLLM,
    gerar_quesitos_via_llm,
    DEFAULT_LLM_CONFIG
)
from src.oral_question_generation.models.base import QuesitoPergunta, QuesitoCriterio
from src.oral_question_generation.logging import FlowLogger


class TestGeradorQuesitosLLM:
    """Testes para a classe GeradorQuesitosLLM."""
    
    @pytest.fixture
    def mock_logger(self):
        """Fixture para logger mock."""
        return Mock(spec=FlowLogger)
    
    @pytest.fixture
    def gerador(self, mock_logger):
        """Fixture para instância do gerador."""
        with patch.dict('os.environ', {'OPENROUTER_API_KEY': 'test_key'}):
            return GeradorQuesitosLLM(logger=mock_logger)
    
    def test_inicializacao_sucesso(self, mock_logger):
        """Testa inicialização bem-sucedida do gerador."""
        # Arrange & Act
        with patch('src.oral_question_generation.gerador_quesitos_llm.gemini_flash') as mock_llm:
            mock_llm.api_key = 'test_key'
            gerador = GeradorQuesitosLLM(logger=mock_logger)
        
        # Assert
        assert gerador.logger == mock_logger
        assert gerador.api_key == 'test_key'
        assert gerador.model is not None
    
    def test_inicializacao_sem_api_key(self, mock_logger):
        """Testa que ValueError é levantado quando API key não está disponível."""
        # Arrange & Act & Assert
        with patch('src.oral_question_generation.gerador_quesitos_llm.gemini_flash') as mock_llm:
            mock_llm.api_key = None
            with pytest.raises(ValueError, match="OPENROUTER_API_KEY não encontrada"):
                GeradorQuesitosLLM(logger=mock_logger)
    
    def test_inicializacao_logger_automatico(self):
        """Testa criação automática de logger quando não fornecido."""
        # Arrange & Act
        with patch.dict('os.environ', {'OPENROUTER_API_KEY': 'test_key'}):
            gerador = GeradorQuesitosLLM()
        
        # Assert
        assert gerador.logger is not None
        assert isinstance(gerador.logger, FlowLogger)
    
    @patch('src.oral_question_generation.gerador_quesitos_llm.litellm.completion')
    def test_gerar_quesitos_via_llm_sucesso(self, mock_completion, gerador):
        """Testa geração bem-sucedida de quesitos via LLM."""
        # Arrange
        perguntas = ["Analise o caso", "Explique os conceitos"]
        disciplina = "Direito Civil"
        
        mock_response = Mock()
        mock_response.choices = [Mock()]
        mock_response.choices[0].message.content = json.dumps({
            "quesitos": [
                {
                    "pergunta_relacionada": "Analise a situação jurídica",
                    "criterio_especifico": "Deve demonstrar conhecimento de análise jurídica",
                    "conceitos_avaliacao": [
                        "Análise jurídica insuficiente ou inadequada",
                        "Análise jurídica básica com conhecimento superficial",
                        "Análise jurídica adequada com conhecimento completo"
                    ]
                },
                {
                    "pergunta_relacionada": "Explique os conceitos jurídicos",
                    "criterio_especifico": "Deve demonstrar conhecimento conceitual adequado",
                    "conceitos_avaliacao": [
                        "Conhecimento conceitual insuficiente ou inadequado",
                        "Conhecimento conceitual básico com explicação superficial",
                        "Conhecimento conceitual adequado com explicação completa"
                    ]
                }
            ]
        })
        mock_completion.return_value = mock_response
        
        # Act
        resultado = gerador.gerar_quesitos_via_llm(perguntas, disciplina)
        
        # Assert
        assert len(resultado) == 2
        assert all(isinstance(q, QuesitoPergunta) for q in resultado)
        assert resultado[0].pergunta_relacionada == "Analise a situação jurídica"
        assert resultado[0].criterio_especifico == "Deve demonstrar conhecimento de análise jurídica"
        
        # Verificar chamada para LLM
        mock_completion.assert_called_once()
        call_args = mock_completion.call_args
        assert 'model' in call_args[1]
        assert 'messages' in call_args[1]
        assert call_args[1]['temperature'] == DEFAULT_LLM_CONFIG['temperature']
    
    @patch('src.oral_question_generation.gerador_quesitos_llm.litellm.completion')
    def test_gerar_quesitos_com_texto_apoio(self, mock_completion, gerador):
        """Testa geração incluindo texto de apoio no prompt."""
        # Arrange
        perguntas = ["Analise o caso"]
        disciplina = "Direito Civil"
        texto_apoio = "Situação hipotética específica para análise"
        
        mock_response = Mock()
        mock_response.choices = [Mock()]
        mock_response.choices[0].message.content = json.dumps({
            "quesitos": [
                {
                    "quesito_variavel": "Análise situacional",
                    "criterios": {
                        "conceito_0": "Análise insuficiente",
                        "conceito_1": "Análise básica",
                        "conceito_2": "Análise adequada",
                        "conceito_3": "Análise excelente"
                    }
                }
            ]
        })
        mock_completion.return_value = mock_response
        
        # Act
        resultado = gerador.gerar_quesitos_via_llm(perguntas, disciplina, texto_apoio)
        
        # Assert
        assert len(resultado) == 1
        
        # Verificar que texto de apoio foi incluído no prompt
        call_args = mock_completion.call_args
        prompt = call_args[1]['messages'][0]['content']
        assert "Contexto:" in prompt
        assert texto_apoio[:300] in prompt
    
    @patch('src.oral_question_generation.gerador_quesitos_llm.litellm.completion')
    def test_gerar_quesitos_erro_llm_fallback(self, mock_completion, gerador):
        """Testa fallback quando LLM retorna erro."""
        # Arrange
        perguntas = ["Analise o caso", "Explique os conceitos"]
        disciplina = "Direito Civil"
        
        mock_completion.side_effect = Exception("Erro de API")
        
        # Act
        resultado = gerador.gerar_quesitos_via_llm(perguntas, disciplina)
        
        # Assert
        assert len(resultado) == 2  # Fallback deve gerar quesitos para todas as perguntas
        assert all(isinstance(q, QuesitoPergunta) for q in resultado)
        
        # Verificar que logger registrou o erro
        gerador.logger.error.assert_called_once()
    
    def test_construir_prompt_basico(self, gerador):
        """Testa construção de prompt básico."""
        # Arrange
        perguntas = ["Pergunta 1", "Pergunta 2"]
        disciplina = "Direito Civil"
        
        # Act
        prompt = gerador._construir_prompt(perguntas, disciplina)
        
        # Assert
        assert "Disciplina: Direito Civil" in prompt
        assert "Pergunta 1: Pergunta 1" in prompt
        assert "Pergunta 2: Pergunta 2" in prompt
        assert "pergunta_relacionada" in prompt
        assert "FORMATO DE RESPOSTA OBRIGATÓRIO:" in prompt
    
    def test_construir_prompt_com_texto_apoio(self, gerador):
        """Testa construção de prompt incluindo texto de apoio."""
        # Arrange
        perguntas = ["Pergunta 1"]
        disciplina = "Direito Civil"
        texto_apoio = "A" * 500  # Texto longo para testar truncagem
        
        # Act
        prompt = gerador._construir_prompt(perguntas, disciplina, texto_apoio)
        
        # Assert
        assert "Disciplina: Direito Civil" in prompt
        assert "Contexto:" in prompt
        # Verificar truncagem (300 caracteres + "...")
        assert len([line for line in prompt.split('\n') if line.startswith('Contexto:')][0]) <= 315
    
    def test_processar_resposta_llm_sucesso(self, gerador):
        """Testa processamento bem-sucedido da resposta do LLM."""
        # Arrange
        content = json.dumps({
            "quesitos": [
                {
                    "pergunta_relacionada": "Analise o teste jurídico",
                    "criterio_especifico": "Deve demonstrar conhecimento específico para teste",
                    "conceitos_avaliacao": [
                        "Conhecimento inadequado para situação de teste",
                        "Conhecimento parcial com análise superficial de teste", 
                        "Conhecimento adequado com análise completa de teste"
                    ]
                }
            ]
        })
        perguntas = ["Pergunta teste"]
        
        # Act
        resultado = gerador._processar_resposta_llm(content, perguntas)
        
        # Assert
        assert len(resultado) == 1
        assert isinstance(resultado[0], QuesitoPergunta)
        assert resultado[0].pergunta_relacionada == "Analise o teste jurídico"
        assert resultado[0].criterio_especifico == "Deve demonstrar conhecimento específico para teste"
    
    def test_processar_resposta_llm_json_invalido(self, gerador):
        """Testa tratamento de JSON inválido na resposta."""
        # Arrange
        content = "Resposta inválida sem JSON"
        perguntas = ["Pergunta teste"]

        # Act & Assert
        with pytest.raises(ValueError, match="Formato de resposta inválido"):
            gerador._processar_resposta_llm(content, perguntas)
    
    def test_extrair_json_de_texto_sucesso(self, gerador):
        """Testa extração bem-sucedida de JSON do texto."""
        # Arrange
        texto = """
        Aqui está o resultado:
        {"quesitos": [{"quesito": "teste"}]}
        Fim da resposta.
        """
        
        # Act
        resultado = gerador._extrair_json_de_texto(texto)
        
        # Assert
        assert resultado is not None
        assert "quesitos" in resultado
        assert resultado["quesitos"][0]["quesito"] == "teste"
    
    def test_extrair_json_de_texto_sem_json(self, gerador):
        """Testa quando não há JSON válido no texto."""
        # Arrange
        texto = "Texto sem JSON válido"
        
        # Act
        resultado = gerador._extrair_json_de_texto(texto)
        
        # Assert
        assert resultado is None
    
    def test_gerar_quesitos_fallback(self, gerador):
        """Testa geração de quesitos fallback."""
        # Arrange
        perguntas = ["Pergunta 1", "Pergunta 2"]
        disciplina = "Direito Civil"
        
        # Act
        resultado = gerador._gerar_quesitos_fallback(perguntas, disciplina)
        
        # Assert
        assert len(resultado) == 2
        assert all(isinstance(q, QuesitoPergunta) for q in resultado)
        assert "Direito Civil" in resultado[0].pergunta_relacionada
        assert "Direito Civil" in resultado[0].criterio_especifico
        assert "Direito Civil" in resultado[1].pergunta_relacionada


class TestFuncaoGeradorQuesitos:
    """Testes para a função standalone gerar_quesitos_via_llm."""
    
    @patch('src.oral_question_generation.gerador_quesitos_llm.GeradorQuesitosLLM')
    def test_funcao_gerar_quesitos_via_llm(self, mock_gerador_class):
        """Testa função standalone que usa a classe GeradorQuesitosLLM."""
        # Arrange
        mock_gerador = Mock()
        mock_quesitos = [
            QuesitoPergunta(
                pergunta_relacionada="Analise o caso jurídico apresentado",
                criterio_especifico="Deve demonstrar conhecimento específico para teste",
                conceitos_avaliacao=[
                    "Conhecimento inadequado para situação de teste",
                    "Conhecimento parcial com análise superficial de teste",
                    "Conhecimento adequado e análise profunda de teste"
                ]
            )
        ]
        mock_gerador.gerar_quesitos_via_llm.return_value = mock_quesitos
        mock_gerador_class.return_value = mock_gerador
        
        perguntas = ["Analise o caso jurídico apresentado"]
        disciplina = "Direito Civil"
        mock_logger = Mock()
        
        # Act
        resultado = gerar_quesitos_via_llm(perguntas, disciplina, logger=mock_logger)
        
        # Assert
        assert resultado == mock_quesitos
        mock_gerador_class.assert_called_once_with(mock_logger)
        mock_gerador.gerar_quesitos_via_llm.assert_called_once_with(perguntas, disciplina, None)


class TestIntegracaoGeradorQuesitos:
    """Testes de integração do gerador de quesitos."""
    
    @pytest.mark.integration
    @patch('src.oral_question_generation.gerador_quesitos_llm.litellm.completion')
    def test_fluxo_completo_gerador_quesitos_mock(self, mock_completion):
        """Testa fluxo completo de geração de quesitos com mock."""
        # Arrange
        with patch.dict('os.environ', {'OPENROUTER_API_KEY': 'test_key'}):
            mock_response = Mock()
            mock_response.choices = [Mock()]
            mock_response.choices[0].message.content = json.dumps({
                "quesitos": [
                    {
                        "quesito_variavel": "Integração teste",
                        "criterios": {
                            "conceito_0": "Insuficiente",
                            "conceito_1": "Básico",
                            "conceito_2": "Adequado",
                            "conceito_3": "Excelente"
                        }
                    }
                ]
            })
            mock_completion.return_value = mock_response
            
            # Mock da função _processar_resposta_llm para retornar QuesitoPergunta válido
            with patch.object(GeradorQuesitosLLM, '_processar_resposta_llm') as mock_processar:
                mock_processar.return_value = [
                    QuesitoPergunta(
                        pergunta_relacionada="Analise o teste de integração jurídica",
                        criterio_especifico="Deve demonstrar conhecimento específico para teste de integração",
                        conceitos_avaliacao=[
                            "Conhecimento insuficiente para integração jurídica",
                            "Conhecimento básico para análise de integração",
                            "Conhecimento adequado para análise completa de integração"
                        ]
                    )
                ]
                
                # Act
                resultado = gerar_quesitos_via_llm(
                    perguntas=["Analise o teste de integração jurídica"],
                    disciplina="Direito Civil",
                    texto_apoio="Texto de apoio teste"
                )
        
        # Assert
        assert len(resultado) == 1
        assert isinstance(resultado[0], QuesitoPergunta)
        assert resultado[0].pergunta_relacionada == "Analise o teste de integração jurídica" 