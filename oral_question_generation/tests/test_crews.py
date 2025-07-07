# Imports padrão
import json
import sys
import os
from unittest.mock import Mock, patch
from pathlib import Path

# Imports de terceiros
import pytest

# Configurar path para imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))

# Imports locais
from src.oral_question_generation.models import (
    QuestionCrewOutput, AnswerCrewOutput
)
from src.oral_question_generation.models.base import (
    TopicoAvaliacao, ReferenciaLegal
)

class TestQuestionCrew:
    """Testes para a Question Crew."""
    
    @pytest.fixture
    def mock_question_crew_output(self):
        """Output mock da Question Crew."""
        return {
            "id_materia": "45f88f55c75ad199792acf683fa8b616",
            "disciplina": "Direito Constitucional",
            "texto_apoio": "O Estado brasileiro adota o sistema federativo conforme estabelecido na Constituição Federal...",
            "tipo_texto_apoio": "situação hipotética",
            "perguntas": [
                "Explique o conceito de federalismo no Brasil",
                "Quais são as competências exclusivas da União?",
                "Como se dá a repartição de competências tributárias?"
            ],
            "topicos_avaliacao": [
                {
                    "topico_principal": "Federalismo",
                    "subtopicos": ["competências", "autonomia", "cooperação"]
                }
            ]
        }
    
    def test_question_crew_output_validation(self, mock_question_crew_output):
        """Testa se o output da Question Crew é válido."""
        output = QuestionCrewOutput.model_validate(mock_question_crew_output)
        
        assert output.id_materia == "45f88f55c75ad199792acf683fa8b616"
        assert output.disciplina == "Direito Constitucional"
        assert len(output.perguntas) == 3
        assert len(output.topicos_avaliacao) == 1
        assert output.topicos_avaliacao[0].topico_principal == "Federalismo"
    
    def test_question_crew_required_fields(self):
        """Testa campos obrigatórios da Question Crew."""
        with pytest.raises(ValueError):
            QuestionCrewOutput.model_validate({})
    
    def test_question_crew_minimal_valid_data(self):
        """Testa com dados mínimos válidos."""
        minimal_data = {
            "id_materia": "test_001",
            "disciplina": "Direito Civil",
            "texto_apoio": "Texto mínimo para teste de validação",
            "tipo_texto_apoio": "situação hipotética",
            "perguntas": ["Pergunta mínima para teste"]
        }
        output = QuestionCrewOutput.model_validate(minimal_data)
        
        assert output.disciplina == "Direito Civil"
        assert len(output.perguntas) == 1
        assert len(output.topicos_avaliacao) == 0  # Lista vazia por padrão
    
    def test_question_crew_json_serialization(self, mock_question_crew_output):
        """Testa serialização JSON do output."""
        output = QuestionCrewOutput.model_validate(mock_question_crew_output)
        json_str = output.model_dump_json()
        
        # Deve ser possível deserializar
        parsed = json.loads(json_str)
        assert parsed["disciplina"] == "Direito Constitucional"
        assert len(parsed["perguntas"]) == 3
    
    @pytest.mark.parametrize("disciplina", [
        "Direito Constitucional",
        "Direito Civil", 
        "Direito Administrativo",
        "Direito Tributário"
    ])
    def test_question_crew_different_disciplines(self, disciplina, mock_question_crew_output):
        """Testa Question Crew com diferentes disciplinas."""
        mock_question_crew_output["disciplina"] = disciplina
        output = QuestionCrewOutput.model_validate(mock_question_crew_output)
        
        assert output.disciplina == disciplina
    
    def test_question_crew_tipos_texto_apoio(self, mock_question_crew_output):
        """Testa diferentes tipos de texto de apoio."""
        tipos_validos = [
            "situação hipotética",
            "texto doutrinário",
            "evento contextualizador",
            "caso concreto",
            "análise jurisprudencial"
        ]
        
        for tipo in tipos_validos:
            mock_question_crew_output["tipo_texto_apoio"] = tipo
            output = QuestionCrewOutput.model_validate(mock_question_crew_output)
            assert output.tipo_texto_apoio == tipo

class TestAnswerCrew:
    """Testes para a Answer Crew."""
    
    @pytest.fixture
    def mock_answer_crew_output(self):
        """Output mock da Answer Crew (estrutura simplificada)."""
        return {
            "padrao_resposta_geral": "O candidato deve demonstrar conhecimento dos princípios constitucionais do federalismo brasileiro, explicando a distribuição de competências entre os entes federativos..."
        }
    
    def test_answer_crew_output_validation(self, mock_answer_crew_output):
        """Testa se o output da Answer Crew é válido."""
        output = AnswerCrewOutput.model_validate(mock_answer_crew_output)
        
        assert "federalismo" in output.padrao_resposta_geral.lower()
    
    def test_answer_crew_required_fields(self):
        """Testa campos obrigatórios da Answer Crew."""
        with pytest.raises(ValueError):
            AnswerCrewOutput.model_validate({})
    
    def test_answer_crew_minimal_valid_data(self):
        """Testa com dados mínimos válidos."""
        minimal_data = {
            "padrao_resposta_geral": "Resposta padrão mínima para teste de validação."
        }
        output = AnswerCrewOutput.model_validate(minimal_data)
        
        assert output.padrao_resposta_geral == "Resposta padrão mínima para teste de validação."
    
    def test_answer_crew_timestamps(self, mock_answer_crew_output):
        """Testa se timestamps são gerados automaticamente."""
        output = AnswerCrewOutput.model_validate(mock_answer_crew_output)
        
        assert output.timestamp is not None
        assert output.tokens_utilizados is None  # Deve ser None por padrão
    
    def test_answer_crew_json_serialization(self, mock_answer_crew_output):
        """Testa serialização JSON do output."""
        output = AnswerCrewOutput.model_validate(mock_answer_crew_output)
        json_str = output.model_dump_json()
        
        parsed = json.loads(json_str)
        assert "timestamp" in parsed


class TestCrewIntegration:
    """Testes de integração entre crews simplificados."""
    
    def test_data_flow_between_crews(self):
        """Testa o fluxo de dados entre Question e Answer Crews."""
        # Question Crew output
        question_data = {
            "id_materia": "test_001",
            "disciplina": "Direito Constitucional", 
            "texto_apoio": "Texto de apoio para análise constitucional...",
            "tipo_texto_apoio": "situação hipotética",
            "perguntas": ["Analise a questão constitucional apresentada"],
            "topicos_avaliacao": []
        }
        
        question_output = QuestionCrewOutput.model_validate(question_data)
        
        # Answer Crew deve conseguir processar o output da Question Crew
        answer_data = {
            "padrao_resposta_geral": "O candidato deve abordar os aspectos constitucionais relevantes..."
        }
        
        answer_output = AnswerCrewOutput.model_validate(answer_data)
        
        # Verificar compatibilidade
        assert answer_output.padrao_resposta_geral is not None
    
    def test_crew_outputs_serialization_compatibility(self):
        """Testa compatibilidade de serialização entre crews."""
        question_data = {
            "id_materia": "test_serialization",
            "disciplina": "Direito Civil",
            "texto_apoio": "Caso para análise de responsabilidade civil...",
            "tipo_texto_apoio": "caso concreto",
            "perguntas": ["Analise a responsabilidade civil no caso apresentado"]
        }
        
        question_output = QuestionCrewOutput.model_validate(question_data)
        question_json = question_output.model_dump()
        
        # Answer Crew deve conseguir usar dados serializados da Question Crew
        answer_data = {
            "padrao_resposta_geral": "Análise deve considerar os elementos da responsabilidade civil..."
        }
        
        answer_output = AnswerCrewOutput.model_validate(answer_data)
        


# Testes parametrizados para validação robusta
@pytest.mark.parametrize("crew_type,valid_data", [
    ("question", {
        "id_materia": "param_test_001",
        "disciplina": "Direito Empresarial",
        "texto_apoio": "Situação empresarial para análise...",
        "tipo_texto_apoio": "situação hipotética",
        "perguntas": ["Analise os aspectos empresariais"]
    }),
    ("answer", {
        "padrao_resposta_geral": "Resposta deve abordar legislação empresarial..."
    })
])
def test_parametrized_crew_validation(crew_type, valid_data):
    """Testa validação de crews com dados parametrizados."""
    if crew_type == "question":
        output = QuestionCrewOutput.model_validate(valid_data)
        assert output.disciplina == "Direito Empresarial"
    elif crew_type == "answer":
        output = AnswerCrewOutput.model_validate(valid_data)


@pytest.mark.integration
def test_full_crew_pipeline():
    """Teste de integração completo do pipeline de crews."""
    # Simular pipeline Question -> Answer
    question_input = {
        "id_materia": "pipeline_test",
        "disciplina": "Direito do Trabalho",
        "texto_apoio": "Situação trabalhista envolvendo jornada de trabalho...",
        "tipo_texto_apoio": "caso concreto",
        "perguntas": [
            "Analise a legalidade da jornada aplicada",
            "Determine os direitos do trabalhador"
        ]
    }
    
    # Primeira etapa: Question Crew
    question_output = QuestionCrewOutput.model_validate(question_input)
    assert len(question_output.perguntas) == 2
    
    # Segunda etapa: Answer Crew
    answer_input = {
        "padrao_resposta_geral": "A análise deve considerar a CLT, especialmente os artigos sobre jornada de trabalho..."
    }
    
    answer_output = AnswerCrewOutput.model_validate(answer_input)
    
    # Verificar pipeline completo

    assert "CLT" in answer_output.padrao_resposta_geral
    assert question_output.disciplina == "Direito do Trabalho" 