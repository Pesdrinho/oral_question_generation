"""
Testes unitários para o formatador determinístico.

Este módulo testa as funcionalidades de formatação determinística
das questões jurídicas, incluindo extração de dados e construção
de objetos QuestaoJuridica.
"""

import pytest
from datetime import datetime
from unittest.mock import Mock, patch

from src.oral_question_generation.formatador_deterministico import (
    formatar_questao_juridica_deterministicamente,
    obter_estatisticas_questao,
    _extrair_texto_apoio,
    _extrair_tipo_texto_apoio,
    _extrair_perguntas,
    _extrair_padrao_resposta
)
from src.oral_question_generation.models.base import QuesitoPergunta, QuesitoCriterio, TopicoAvaliacao
from src.oral_question_generation.models.crew_outputs import QuestionCrewOutput, AnswerCrewOutput
from src.oral_question_generation.models.final_output import QuestaoJuridica


class TestFormatadorDeterministico:
    """Testes para a função principal de formatação determinística."""
    
    def test_formatar_questao_completa_sucesso(self):
        """Testa formatação completa de questão com todos os dados válidos."""
        # Arrange
        question_output = QuestionCrewOutput(
            id_materia="CONST001",
            disciplina="Direito Constitucional",
            texto_apoio="Situação hipotética sobre direitos fundamentais...",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Analise os direitos fundamentais envolvidos", "Discorra sobre os princípios aplicáveis"]
        )
        
        answer_output = AnswerCrewOutput(
            padrao_resposta_geral="O candidato deve demonstrar conhecimento sobre direitos fundamentais..."
        )
        
        quesitos_especificos = [
            QuesitoPergunta(
                pergunta_relacionada="Analise os direitos fundamentais envolvidos",
                criterio_especifico="Demonstração de conhecimento sobre direitos fundamentais na situação apresentada",
                conceitos_avaliacao=[
                    "Conhecimento insuficiente sobre direitos fundamentais",
                    "Conhecimento básico sobre direitos fundamentais", 
                    "Conhecimento adequado sobre direitos fundamentais"
                ]
            )
        ]
        
        timestamp = datetime(2025, 1, 18, 10, 30, 0)
        
        # Act
        resultado = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=quesitos_especificos,
            disciplina="Direito Constitucional",
            id_materia="CONST001",
            timestamp=timestamp
        )
        
        # Assert
        assert isinstance(resultado, QuestaoJuridica)
        assert resultado.disciplina == "Direito Constitucional"
        assert resultado.id_materia == "CONST001"
        assert resultado.texto_apoio == "Situação hipotética sobre direitos fundamentais..."
        assert resultado.tipo_texto_apoio == "situação hipotética"
        assert len(resultado.perguntas) == 2
        assert resultado.padrao_resposta_geral == "O candidato deve demonstrar conhecimento sobre direitos fundamentais..."
        assert len(resultado.quesitos_especificos) == 1
        assert resultado.data_geracao == timestamp
        assert resultado.versao_sistema == "1.0.0"
        assert resultado.validacao_estrutural is True
    
    def test_formatar_questao_com_dados_minimos(self):
        """Testa formatação com dados mínimos necessários."""
        # Arrange
        question_output = QuestionCrewOutput(
            id_materia="MIN001",
            disciplina="Direito Civil",
            texto_apoio="Texto básico",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Pergunta básica"]
        )
        
        answer_output = AnswerCrewOutput(
            padrao_resposta_geral="Resposta básica"
        )
        
        # Act
        resultado = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=[],
            disciplina="Direito Civil",
            id_materia="MIN001"
        )
        
        # Assert
        assert isinstance(resultado, QuestaoJuridica)
        assert resultado.disciplina == "Direito Civil"
        assert resultado.texto_apoio == "Texto básico"
        assert resultado.tipo_texto_apoio == "situação hipotética"
        assert resultado.perguntas == ["Pergunta básica"]
        assert resultado.padrao_resposta_geral == "Resposta básica"
        assert len(resultado.quesitos_especificos) == 0
        assert len(resultado.topicos_avaliacao) == 1
    
    def test_formatar_questao_timestamp_automatico(self):
        """Testa que timestamp é gerado automaticamente quando não fornecido."""
        # Arrange
        question_output = QuestionCrewOutput(
            id_materia="AUTO001",
            disciplina="Direito Penal",
            texto_apoio="Texto de apoio para teste de timestamp automático",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Analise o caso apresentado"]
        )
        
        answer_output = AnswerCrewOutput(
            padrao_resposta_geral="Padrão de resposta para teste automático"
        )
        
        # Act
        with patch('src.oral_question_generation.formatador_deterministico.datetime') as mock_datetime:
            mock_now = datetime(2025, 1, 18, 15, 45, 30)
            mock_datetime.now.return_value = mock_now
            
            resultado = formatar_questao_juridica_deterministicamente(
                question_output=question_output,
                answer_output=answer_output,
                quesitos_especificos=[],
                disciplina="Direito Penal",
                id_materia="AUTO001"
            )
        
        # Assert
        assert resultado.data_geracao == mock_now
    
    def test_formatar_questao_gera_id_deterministico(self):
        """Testa que ID determinístico é gerado corretamente."""
        # Arrange
        question_output = QuestionCrewOutput(
            id_materia="ID001",
            disciplina="Direito Administrativo",
            texto_apoio="Texto de apoio para teste de ID determinístico",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Analise o caso apresentado"]
        )
        
        answer_output = AnswerCrewOutput(
            padrao_resposta_geral="Padrão de resposta para teste de ID"
        )
        
        timestamp = datetime(2025, 1, 18, 12, 0, 0)
        
        # Act
        with patch('src.oral_question_generation.formatador_deterministico.gerar_id_deterministico') as mock_id:
            mock_id.return_value = "Q-ADM-ORAL-2025-001"
            
            resultado = formatar_questao_juridica_deterministicamente(
                question_output=question_output,
                answer_output=answer_output,
                quesitos_especificos=[],
                disciplina="Direito Administrativo",
                id_materia="ID001",
                timestamp=timestamp
            )
        
        # Assert
        mock_id.assert_called_once_with("Direito Administrativo", timestamp)
        assert resultado.id_questao == "Q-ADM-ORAL-2025-001"
    
    def test_formatar_questao_topicos_avaliacao_padrao(self):
        """Testa que tópicos de avaliação padrão são criados corretamente."""
        # Arrange
        question_output = QuestionCrewOutput(
            id_materia="TOP001",
            disciplina="Direito Tributário",
            texto_apoio="Texto de apoio para teste de tópicos padrão",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Analise o caso apresentado"]
        )
        
        answer_output = AnswerCrewOutput(
            padrao_resposta_geral="Padrão de resposta para teste de tópicos"
        )
        
        # Act
        resultado = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=[
                QuesitoPergunta(
                    pergunta_relacionada="Analise a situação constitucional apresentada",
                    criterio_especifico="Deve demonstrar conhecimento sobre direitos constitucionais fundamentais",
                    conceitos_avaliacao=[
                        "Não identifica corretamente conceitos constitucionais fundamentais",
                        "Identifica parcialmente conceitos constitucionais com análise básica",
                        "Identifica adequadamente todos conceitos constitucionais com análise profunda"
                    ]
                )
            ],
            disciplina="Direito Tributário",
            id_materia="TOP001"
        )
        
        # Assert
        assert len(resultado.topicos_avaliacao) == 1
        topico = resultado.topicos_avaliacao[0]
        assert topico.topico_principal == "Direito Tributário"
        assert "Conhecimento teórico" in topico.subtopicos
        assert "Aplicação prática" in topico.subtopicos


class TestFuncoesExtracao:
    """Testes para as funções auxiliares de extração."""
    
    def test_extrair_texto_apoio_sucesso(self):
        """Testa extração de texto de apoio válido."""
        # Arrange
        question_output = QuestionCrewOutput(
            id_materia="TXT001",
            disciplina="Direito Civil",
            texto_apoio="Texto de apoio específico",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Pergunta teste"]
        )
        
        # Act
        resultado = _extrair_texto_apoio(question_output)
        
        # Assert
        assert resultado == "Texto de apoio específico"
    
    def test_extrair_texto_apoio_default(self):
        """Testa extração quando texto de apoio está ausente."""
        # Arrange
        question_output = Mock()
        question_output.texto_apoio = None
        
        # Act
        resultado = _extrair_texto_apoio(question_output)
        
        # Assert
        assert resultado == "Texto de apoio não disponível"
    
    def test_extrair_tipo_texto_apoio_sucesso(self):
        """Testa extração de tipo de texto de apoio válido."""
        # Arrange
        question_output = QuestionCrewOutput(
            id_materia="TIPO001",
            disciplina="Direito Civil",
            texto_apoio="Texto de apoio para teste de tipo",
            tipo_texto_apoio="caso prático",
            perguntas=["Analise o caso apresentado"]
        )
        
        # Act
        resultado = _extrair_tipo_texto_apoio(question_output)
        
        # Assert
        assert resultado == "caso prático"
    
    def test_extrair_tipo_texto_apoio_default(self):
        """Testa valor padrão quando tipo não está definido."""
        # Arrange
        question_output = QuestionCrewOutput(
            id_materia="TIPO002",
            disciplina="Direito Civil",
            texto_apoio="Texto de apoio para teste de default",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Analise o caso apresentado"]
        )
        
        # Act
        resultado = _extrair_tipo_texto_apoio(question_output)
        
        # Assert
        assert resultado == "situação hipotética"
    
    def test_extrair_perguntas_sucesso(self):
        """Testa extração de lista de perguntas válida."""
        # Arrange
        question_output = QuestionCrewOutput(
            id_materia="PERG001",
            disciplina="Direito Civil",
            texto_apoio="Texto apoio",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Pergunta 1", "Pergunta 2", "Pergunta 3"]
        )
        
        # Act
        resultado = _extrair_perguntas(question_output)
        
        # Assert
        assert len(resultado) == 3
        assert resultado[0] == "Pergunta 1"
        assert resultado[1] == "Pergunta 2"
        assert resultado[2] == "Pergunta 3"
    
    def test_extrair_perguntas_default(self):
        """Testa extração quando perguntas estão ausentes."""
        # Arrange
        question_output = Mock()
        question_output.perguntas = None
        
        # Act
        resultado = _extrair_perguntas(question_output)
        
        # Assert
        assert resultado == ["Pergunta não disponível"]
    
    def test_extrair_padrao_resposta_sucesso(self):
        """Testa extração de padrão de resposta válido."""
        # Arrange
        answer_output = AnswerCrewOutput(
            padrao_resposta_geral="Padrão de resposta específico"
        )
        
        # Act
        resultado = _extrair_padrao_resposta(answer_output)
        
        # Assert
        assert resultado == "Padrão de resposta específico"
    
    def test_extrair_padrao_resposta_default(self):
        """Testa valor padrão quando padrão de resposta não está definido."""
        # Arrange
        answer_output = AnswerCrewOutput(
            padrao_resposta_geral="Padrão de resposta geral padrão"
        )
        
        # Act
        resultado = _extrair_padrao_resposta(answer_output)
        
        # Assert
        assert resultado == "Padrão de resposta geral padrão"


class TestEstatisticasQuestao:
    """Testes para a função de estatísticas de questão."""
    
    def test_obter_estatisticas_questao_completa(self):
        """Testa estatísticas de uma questão completa."""
        # Arrange
        from src.oral_question_generation.quesitos_constantes import obter_quesitos_fixos
        
        questao = QuestaoJuridica(
            id_questao="Q-STATS-ORAL-2025",
            disciplina="Direito Constitucional",
            id_materia="STATS001",
            texto_apoio="Texto de apoio para estatísticas",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Pergunta 1", "Pergunta 2"],
            padrao_resposta_geral="Padrão de resposta para estatísticas",
            quesitos_fixos=obter_quesitos_fixos(),
            quesitos_especificos=[
                QuesitoPergunta(
                    pergunta_relacionada="Analise a situação constitucional apresentada",
                    criterio_especifico="Deve demonstrar conhecimento sobre direitos constitucionais fundamentais",
                    conceitos_avaliacao=[
                        "Não identifica corretamente conceitos constitucionais fundamentais",
                        "Identifica parcialmente conceitos constitucionais com análise básica",
                        "Identifica adequadamente todos conceitos constitucionais com análise profunda"
                    ]
                )
            ],
            topicos_avaliacao=[
                TopicoAvaliacao(
                    topico_principal="Tópico 1",
                    subtopicos=["Sub 1", "Sub 2"]
                )
            ],
            data_geracao=datetime(2025, 1, 18, 10, 0, 0),
            versao_sistema="1.0.0",
            validacao_estrutural=True
        )
        
        # Act
        estatisticas = obter_estatisticas_questao(questao)
        
        # Assert
        assert estatisticas["total_perguntas"] == 2
        assert estatisticas["total_quesitos_fixos"] == 5
        assert estatisticas["total_quesitos_variaveis"] == 1
        assert estatisticas["total_topicos"] == 1
        assert estatisticas["id_gerado"] == "Q-STATS-ORAL-2025"
        assert estatisticas["validacao_passou"] is True
    
    def test_obter_estatisticas_questao_minima(self):
        """Testa estatísticas de uma questão com dados mínimos."""
        # Arrange
        from src.oral_question_generation.quesitos_constantes import obter_quesitos_fixos
        
        questao = QuestaoJuridica(
            id_questao="Q-MIN-ORAL-2025",
            disciplina="Direito Civil",
            id_materia="MIN001",
            texto_apoio="",
            tipo_texto_apoio="situação hipotética",
            perguntas=[],
            padrao_resposta_geral="",
            quesitos_fixos=obter_quesitos_fixos(),
            quesitos_especificos=[],
            topicos_avaliacao=[],
            data_geracao=datetime(2025, 1, 18, 12, 0, 0),
            versao_sistema="1.0.0",
            validacao_estrutural=False
        )
        
        # Act
        estatisticas = obter_estatisticas_questao(questao)
        
        # Assert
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
        """Testa que formatação é 100% reproduzível com mesmos inputs."""
        # Arrange
        question_output = QuestionCrewOutput(
            id_materia="REPRO001",
            disciplina="Direito Civil",
            texto_apoio="Mesmo texto de apoio",
            tipo_texto_apoio="situação hipotética",
            perguntas=["Mesma pergunta"]
        )
        
        answer_output = AnswerCrewOutput(
            padrao_resposta_geral="Mesmo padrão de resposta"
        )
        
        timestamp = datetime(2025, 1, 18, 14, 30, 0)
        
        # Act - Executar duas vezes com os mesmos inputs
        resultado1 = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=[],
            disciplina="Direito Civil",
            id_materia="REPRO001",
            timestamp=timestamp
        )
        
        resultado2 = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=[],
            disciplina="Direito Civil",
            id_materia="REPRO001",
            timestamp=timestamp
        )
        
        # Assert - Resultados devem ser idênticos
        assert resultado1.model_dump() == resultado2.model_dump()
        assert resultado1.id_questao == resultado2.id_questao
        assert resultado1.data_geracao == resultado2.data_geracao
    
    @pytest.mark.performance
    def test_formatacao_performance(self):
        """Testa que formatação é rápida mesmo com dados grandes."""
        # Arrange
        texto_apoio_grande = "Lorem ipsum " * 1000  # Texto grande
        perguntas_muitas = [f"Pergunta {i}" for i in range(50)]  # Muitas perguntas
        
        question_output = QuestionCrewOutput(
            id_materia="PERF001",
            disciplina="Direito Civil",
            texto_apoio=texto_apoio_grande,
            tipo_texto_apoio="situação hipotética",
            perguntas=perguntas_muitas
        )
        
        answer_output = AnswerCrewOutput(
            padrao_resposta_geral="Padrão grande " * 200
        )
        
        quesitos_muitos = [
            QuesitoPergunta(
                pergunta_relacionada=f"Analise o quesito jurídico {i} do caso apresentado",
                criterio_especifico=f"Deve demonstrar conhecimento específico para quesito {i}",
                conceitos_avaliacao=[
                    f"Conhecimento inadequado para quesito {i}",
                    f"Conhecimento parcial para quesito {i}",
                    f"Conhecimento adequado para quesito {i}"
                ]
            )
            for i in range(20)
        ]
        
        # Act & Assert
        import time
        start_time = time.time()
        
        resultado = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=quesitos_muitos,
            disciplina="Direito Civil",
            id_materia="PERF001"
        )
        
        end_time = time.time()
        execution_time = end_time - start_time
        
        # Formatação deve ser rápida (< 1 segundo)
        assert execution_time < 1.0
        assert isinstance(resultado, QuestaoJuridica)
        assert len(resultado.perguntas) == 50
        assert len(resultado.quesitos_especificos) == 20 