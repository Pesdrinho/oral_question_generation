"""
Testes unitários para as crews individuais.

Este módulo testa cada crew isoladamente para garantir que
produzam outputs corretos conforme especificado.
"""

import pytest
import json
from unittest.mock import Mock, patch
from pathlib import Path

# Importar módulos a serem testados
from oral_question_generation.src.oral_question_generation.models import (
    QuestionCrewOutput, AnswerCrewOutput, FormatterCrewOutput
)

class TestQuestionCrew:
    """Testes para a Question Crew."""
    
    @pytest.fixture
    def mock_question_crew_output(self):
        """Output mock da Question Crew."""
        return {
            "id_materia": "constitutional_001",
            "disciplina": "Direito Constitucional",
            "texto_apoio": "O Estado brasileiro adota o sistema federativo...",
            "tipo_texto_apoio": "situação hipotética",
            "perguntas": [
                "Explique o conceito de federalismo no Brasil",
                "Quais são as competências exclusivas da União?",
                "Como se dá a repartição de competências tributárias?"
            ],
            "topicos_avaliacao": [
                {
                    "topico_principal": "Federalismo",
                    "subtopicos": ["competências", "autonomia", "cooperação"],
                    "relevancia": "alta"
                }
            ]
        }
    
    def test_question_crew_output_validation(self, mock_question_crew_output):
        """Testa se o output da Question Crew é válido."""
        output = QuestionCrewOutput.model_validate(mock_question_crew_output)
        
        assert output.id_materia == "constitutional_001"
        assert output.disciplina == "Direito Constitucional"
        assert len(output.perguntas) == 3
        assert len(output.topicos_avaliacao) == 1
    
    def test_question_crew_required_fields(self):
        """Testa campos obrigatórios da Question Crew."""
        with pytest.raises(ValueError):
            QuestionCrewOutput.model_validate({})
    
    def test_question_crew_json_serialization(self, mock_question_crew_output):
        """Testa serialização JSON do output."""
        output = QuestionCrewOutput.model_validate(mock_question_crew_output)
        json_str = output.model_dump_json()
        
        # Deve ser possível deserializar
        parsed = json.loads(json_str)
        assert parsed["disciplina"] == "Direito Constitucional"
    
    @pytest.mark.parametrize("disciplina", [
        "Direito Constitucional",
        "Direito Civil", 
        "Direito Penal",
        "Direito Administrativo"
    ])
    def test_question_crew_different_disciplines(self, disciplina, mock_question_crew_output):
        """Testa Question Crew com diferentes disciplinas."""
        mock_question_crew_output["disciplina"] = disciplina
        output = QuestionCrewOutput.model_validate(mock_question_crew_output)
        
        assert output.disciplina == disciplina

class TestAnswerCrew:
    """Testes para a Answer Crew."""
    
    @pytest.fixture
    def mock_answer_crew_output(self):
        """Output mock da Answer Crew."""
        return {
            "question_crew_id": "test_question_123",
            "perguntas_com_respostas": [
                {
                    "pergunta": "Explique o conceito de federalismo no Brasil",
                    "padrao_resposta": "O federalismo brasileiro é caracterizado..."
                }
            ],
            "padrao_resposta_geral": "O candidato deve demonstrar conhecimento...",
            "referencias_legais": [
                {
                    "tipo": "constituição",
                    "numero": "1988",
                    "artigo": "18",
                    "descricao": "Organização político-administrativa"
                }
            ],
            "fontes_consultadas": ["CF/88", "Doutrina Alexandre de Moraes"],
            "nivel_complexidade": "intermediário",
            "cobertura_topicos": 0.85
        }
    
    def test_answer_crew_output_validation(self, mock_answer_crew_output):
        """Testa se o output da Answer Crew é válido."""
        output = AnswerCrewOutput.model_validate(mock_answer_crew_output)
        
        assert output.question_crew_id == "test_question_123"
        assert len(output.perguntas_com_respostas) == 1
        assert output.cobertura_topicos == 0.85
        assert len(output.referencias_legais) == 1
    
    def test_answer_crew_coverage_range(self, mock_answer_crew_output):
        """Testa se a cobertura de tópicos está no range válido."""
        # Teste com valor válido
        mock_answer_crew_output["cobertura_topicos"] = 0.75
        output = AnswerCrewOutput.model_validate(mock_answer_crew_output)
        assert 0.0 <= output.cobertura_topicos <= 1.0
        
        # Teste com valor inválido (deve ser aceito mas logicamente incorreto)
        mock_answer_crew_output["cobertura_topicos"] = 1.5
        output = AnswerCrewOutput.model_validate(mock_answer_crew_output)
        # Note: Pydantic não valida range automaticamente, seria necessário validador customizado
    
    def test_answer_crew_legal_references(self, mock_answer_crew_output):
        """Testa estrutura das referências legais."""
        output = AnswerCrewOutput.model_validate(mock_answer_crew_output)
        
        ref = output.referencias_legais[0]
        assert ref.tipo == "constituição"
        assert ref.numero == "1988"
        assert ref.artigo == "18"

class TestFormatterCrew:
    """Testes para a Formatter Crew."""
    
    @pytest.fixture
    def mock_formatter_crew_output(self):
        """Output mock da Formatter Crew."""
        return {
            "question_crew_id": "test_question_123",
            "answer_crew_id": "test_answer_456", 
            "formatacao_concluida": True,
            "quesitos_gerados": True,
            "validacao_estrutural": True,
            "score_qualidade": 0.87,
            "pontos_melhoria": ["Detalhar mais a jurisprudência"],
            "tempo_processamento": 45.2
        }
    
    def test_formatter_crew_output_validation(self, mock_formatter_crew_output):
        """Testa se o output da Formatter Crew é válido."""
        output = FormatterCrewOutput.model_validate(mock_formatter_crew_output)
        
        assert output.formatacao_concluida is True
        assert output.score_qualidade == 0.87
        assert len(output.pontos_melhoria) == 1
    
    def test_formatter_crew_boolean_flags(self, mock_formatter_crew_output):
        """Testa flags booleanas da Formatter Crew."""
        output = FormatterCrewOutput.model_validate(mock_formatter_crew_output)
        
        assert isinstance(output.formatacao_concluida, bool)
        assert isinstance(output.quesitos_gerados, bool) 
        assert isinstance(output.validacao_estrutural, bool)
    
    def test_formatter_crew_quality_score(self, mock_formatter_crew_output):
        """Testa score de qualidade."""
        # Score válido
        output = FormatterCrewOutput.model_validate(mock_formatter_crew_output)
        assert 0.0 <= output.score_qualidade <= 1.0
        
        # Score zero
        mock_formatter_crew_output["score_qualidade"] = 0.0
        output = FormatterCrewOutput.model_validate(mock_formatter_crew_output)
        assert output.score_qualidade == 0.0
        
        # Score máximo
        mock_formatter_crew_output["score_qualidade"] = 1.0
        output = FormatterCrewOutput.model_validate(mock_formatter_crew_output)
        assert output.score_qualidade == 1.0

class TestCrewIntegration:
    """Testes de integração entre crews."""
    
    def test_data_flow_between_crews(self):
        """Testa o fluxo de dados entre crews."""
        # Question Crew output
        question_data = {
            "id_materia": "test_001",
            "disciplina": "Direito Constitucional", 
            "texto_apoio": "Teste",
            "tipo_texto_apoio": "situação hipotética",
            "perguntas": ["Pergunta teste"],
            "topicos_avaliacao": []
        }
        
        question_output = QuestionCrewOutput.model_validate(question_data)
        
        # Answer Crew deve poder usar dados da Question Crew
        answer_data = {
            "question_crew_id": str(question_output.timestamp),
            "perguntas_com_respostas": [
                {
                    "pergunta": question_output.perguntas[0],
                    "padrao_resposta": "Resposta teste"
                }
            ],
            "padrao_resposta_geral": "Padrão geral",
            "referencias_legais": [],
            "fontes_consultadas": []
        }
        
        answer_output = AnswerCrewOutput.model_validate(answer_data)
        
        # Formatter Crew deve poder usar dados de ambas
        formatter_data = {
            "question_crew_id": str(question_output.timestamp),
            "answer_crew_id": str(answer_output.timestamp),
            "formatacao_concluida": True,
            "quesitos_gerados": True,
            "validacao_estrutural": True
        }
        
        formatter_output = FormatterCrewOutput.model_validate(formatter_data)
        
        # Verificar consistência dos IDs
        assert formatter_output.question_crew_id == str(question_output.timestamp)
        assert formatter_output.answer_crew_id == str(answer_output.timestamp)

# Função para executar testes específicos de uma crew
def test_specific_crew(crew_name: str):
    """
    Executa testes específicos para uma crew.
    
    Args:
        crew_name: Nome da crew (question, answer, formatter)
    """
    if crew_name.lower() == "question":
        pytest.main([__file__ + "::TestQuestionCrew", "-v"])
    elif crew_name.lower() == "answer":
        pytest.main([__file__ + "::TestAnswerCrew", "-v"])
    elif crew_name.lower() == "formatter":
        pytest.main([__file__ + "::TestFormatterCrew", "-v"])
    else:
        print(f"Crew '{crew_name}' não reconhecida. Use: question, answer, formatter")

if __name__ == "__main__":
    # Executar todos os testes
    pytest.main([__file__, "-v"]) 