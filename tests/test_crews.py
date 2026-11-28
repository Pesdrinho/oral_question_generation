# Imports padrão
import json
import os
import sys

# Imports de terceiros
import pytest

# Configurar path para imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

# Imports locais
from src.oral_question_generation.crews.answer_crew.answer_crew import AnswerCrew
from src.oral_question_generation.crews.question_crew.question_crew import QuestionCrew
from src.oral_question_generation.models import AnswerCrewOutput, QuestionCrewOutput


def _texto_apoio_valido() -> str:
    return (
        "Maria, servidora municipal responsável pela análise de pedidos de licença, "
        "recebeu requerimento de uma associação local para uso de um espaço público "
        "durante um evento comunitário. O processo administrativo continha pareceres "
        "técnicos divergentes, manifestações de moradores do entorno e documentos que "
        "indicavam risco de impacto na circulação de pessoas. Antes da decisão final, "
        "um superior hierárquico solicitou prioridade ao pedido, alegando interesse "
        "público na realização do evento. Maria registrou as informações no processo, "
        "notificou a associação para complementar documentos e encaminhou o caso para "
        "decisão fundamentada da autoridade competente. A situação gerou debate sobre "
        "os limites da atuação administrativa, a necessidade de motivação dos atos e a "
        "forma adequada de ponderar interesses coletivos em procedimentos internos. "
        "Nos dias seguintes, a imprensa local questionou a demora na tramitação, "
        "enquanto moradores pediram transparência sobre os critérios usados. A chefia "
        "do setor informou que a decisão deveria observar os elementos técnicos e que "
        "eventual autorização dependeria de condicionantes capazes de reduzir riscos. "
        "A associação, por sua vez, sustentou que já havia realizado eventos semelhantes "
        "sem incidentes e que a negativa poderia comprometer atividades culturais "
        "previamente anunciadas à comunidade."
    )


def _padrao_resposta_valido() -> str:
    return (
        "RESPOSTA À PERGUNTA 1: O candidato deve demonstrar compreensão do caso "
        "apresentado, identificando os elementos jurídicos relevantes sem se afastar "
        "dos fatos descritos. A análise deve explicar que a atuação administrativa "
        "exige motivação, coerência procedimental, respeito aos documentos constantes "
        "dos autos e consideração das manifestações técnicas disponíveis. Também deve "
        "relacionar a resposta ao papel da autoridade competente, distinguindo a mera "
        "organização interna do processo de uma imposição indevida de resultado. A "
        "fundamentação deve ser clara, proporcional ao problema e conectada à situação "
        "concreta. REFERÊNCIAS: Fonte principal de fundamentação: material jurídico "
        "indicado no caso. RESPOSTA À PERGUNTA 2: O candidato deve abordar a posição "
        "institucional do órgão público, indicando que a defesa do ato depende da "
        "demonstração de procedimento regular, registro das razões consideradas e "
        "compatibilidade entre a decisão final e os elementos técnicos disponíveis. A "
        "resposta deve evitar conclusões automáticas e mostrar capacidade de articular "
        "os fatos do enunciado com os critérios de controle da atuação administrativa. "
        "Também deve explicar que uma resposta juridicamente adequada não depende de "
        "ampliar artificialmente a controvérsia, mas de demonstrar por que os elementos "
        "registrados no procedimento bastam ou não bastam para sustentar a providência "
        "adotada. REFERÊNCIAS: Fonte principal de fundamentação: material jurídico "
        "indicado no caso; Legislação: apenas dispositivos efetivamente citados; "
        "Jurisprudência: apenas precedentes efetivamente citados; Doutrina: apenas "
        "obras efetivamente citadas."
    )


class TestQuestionCrew:
    def test_contexto_congelado_desabilita_tools_e_memoria(self):
        crew = QuestionCrew(enable_tools=False)

        assert crew.tools == []
        assert crew.memory_enabled is False

    """Testes para a Question Crew."""

    @pytest.fixture
    def mock_question_crew_output(self):
        """Output mock da Question Crew."""
        return {
            "id_materia": "45f88f55c75ad199792acf683fa8b616",
            "disciplina": "Direito Constitucional",
            "texto_apoio": _texto_apoio_valido(),
            "tipo_texto_apoio": "situação hipotética",
            "perguntas": [
                "Analise a atuação da autoridade administrativa diante dos fatos narrados.",
                "Quais argumentos poderiam sustentar a defesa institucional do órgão público?",
            ],
        }

    def test_question_crew_output_validation(self, mock_question_crew_output):
        """Testa se o output da Question Crew é válido."""
        output = QuestionCrewOutput.model_validate(mock_question_crew_output)

        assert output.id_materia == "45f88f55c75ad199792acf683fa8b616"
        assert output.disciplina == "Direito Constitucional"
        assert len(output.perguntas) == 2

    def test_question_crew_required_fields(self):
        """Testa campos obrigatórios da Question Crew."""
        with pytest.raises(ValueError):
            QuestionCrewOutput.model_validate({})

    def test_question_crew_minimal_valid_data(self):
        """Testa com dados mínimos válidos."""
        minimal_data = {
            "id_materia": "test_001",
            "disciplina": "Direito Civil",
            "texto_apoio": _texto_apoio_valido(),
            "tipo_texto_apoio": "situação hipotética",
            "perguntas": [
                "Analise a situação descrita à luz dos institutos civis pertinentes.",
                "Indique como os fatos narrados influenciam a solução jurídica.",
            ],
        }
        output = QuestionCrewOutput.model_validate(minimal_data)

        assert output.disciplina == "Direito Civil"
        assert len(output.perguntas) == 2

    def test_question_crew_json_serialization(self, mock_question_crew_output):
        """Testa serialização JSON do output."""
        output = QuestionCrewOutput.model_validate(mock_question_crew_output)
        json_str = output.model_dump_json()

        # Deve ser possível deserializar
        parsed = json.loads(json_str)
        assert parsed["disciplina"] == "Direito Constitucional"
        assert len(parsed["perguntas"]) == 2

    @pytest.mark.parametrize(
        "disciplina",
        ["Direito Constitucional", "Direito Civil", "Direito Administrativo", "Direito Tributário"],
    )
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
            "análise jurisprudencial",
        ]

        for tipo in tipos_validos:
            mock_question_crew_output["tipo_texto_apoio"] = tipo
            output = QuestionCrewOutput.model_validate(mock_question_crew_output)
            assert output.tipo_texto_apoio == tipo


class TestAnswerCrew:
    def test_contexto_congelado_desabilita_tools_e_memoria(self):
        crew = AnswerCrew(enable_tools=False)

        assert crew.tools == []
        assert crew.memory_enabled is False

    """Testes para a Answer Crew."""

    @pytest.fixture
    def mock_answer_crew_output(self):
        """Output mock da Answer Crew (estrutura simplificada)."""
        return {"padrao_resposta": _padrao_resposta_valido()}

    def test_answer_crew_output_validation(self, mock_answer_crew_output):
        """Testa se o output da Answer Crew é válido."""
        output = AnswerCrewOutput.model_validate(mock_answer_crew_output)

        assert "RESPOSTA À PERGUNTA 1" in output.padrao_resposta

    def test_answer_crew_required_fields(self):
        """Testa campos obrigatórios da Answer Crew."""
        with pytest.raises(ValueError):
            AnswerCrewOutput.model_validate({})

    def test_answer_crew_minimal_valid_data(self):
        """Testa com dados mínimos válidos."""
        minimal_data = {"padrao_resposta": _padrao_resposta_valido()}
        output = AnswerCrewOutput.model_validate(minimal_data)

        assert "RESPOSTA À PERGUNTA 1" in output.padrao_resposta

    def test_answer_crew_timestamps(self, mock_answer_crew_output):
        """Testa que campos extras antigos não são exigidos."""
        output = AnswerCrewOutput.model_validate(mock_answer_crew_output)

        assert output.padrao_resposta

    def test_answer_crew_json_serialization(self, mock_answer_crew_output):
        """Testa serialização JSON do output."""
        output = AnswerCrewOutput.model_validate(mock_answer_crew_output)
        json_str = output.model_dump_json()

        parsed = json.loads(json_str)
        assert "padrao_resposta" in parsed


class TestPisosDeQualidadeNaoBloqueiam:
    """
    Output curto ou fora do formato precisa ser aceito pelo contrato.

    Quando esses pisos eram validadores Pydantic, a reprovação virava erro de
    conversão do CrewAI, a crew rodava três vezes e a geração abortava. Agora o
    contrato aceita, e os mesmos critérios viram aviso no fluxo.
    """

    def test_question_output_curto_e_aceito(self):
        output = QuestionCrewOutput.model_validate(
            {"texto_apoio": "Caso curto.", "perguntas": ["Uma pergunta?"]}
        )
        assert output.perguntas == ["Uma pergunta?"]

    def test_answer_output_curto_e_aceito(self):
        output = AnswerCrewOutput.model_validate({"padrao_resposta": "Resposta breve."})
        assert output.padrao_resposta == "Resposta breve."

    def test_sem_texto_ou_sem_pergunta_ainda_e_rejeitado(self):
        """Ausência total de conteúdo não é questão ruim, é questão inexistente."""
        with pytest.raises(ValueError):
            QuestionCrewOutput.model_validate({"texto_apoio": "Caso.", "perguntas": []})
        with pytest.raises(ValueError):
            QuestionCrewOutput.model_validate({"perguntas": ["Pergunta?"]})

    def test_criterios_viram_avisos(self):
        from src.oral_question_generation.models.crew_outputs import (
            answer_pattern_issues,
            support_text_issues,
        )

        assert support_text_issues("Os resultados de pesquisa mostram algo.")
        assert answer_pattern_issues("✅ sim, tudo certo")
        assert support_text_issues(_texto_apoio_valido()) == []
        assert answer_pattern_issues(_padrao_resposta_valido()) == []


class TestCrewIntegration:
    """Testes de integração entre crews simplificados."""

    def test_data_flow_between_crews(self):
        """Testa o fluxo de dados entre Question e Answer Crews."""
        # Question Crew output
        question_data = {
            "id_materia": "test_001",
            "disciplina": "Direito Constitucional",
            "texto_apoio": _texto_apoio_valido(),
            "tipo_texto_apoio": "situação hipotética",
            "perguntas": [
                "Analise a questão constitucional apresentada no caso.",
                "Indique os argumentos institucionais cabíveis para o órgão público.",
            ],
        }

        QuestionCrewOutput.model_validate(question_data)

        # Answer Crew deve conseguir processar o output da Question Crew
        answer_data = {"padrao_resposta": _padrao_resposta_valido()}

        answer_output = AnswerCrewOutput.model_validate(answer_data)

        # Verificar compatibilidade
        assert answer_output.padrao_resposta is not None

    def test_crew_outputs_serialization_compatibility(self):
        """Testa compatibilidade de serialização entre crews."""
        question_data = {
            "id_materia": "test_serialization",
            "disciplina": "Direito Civil",
            "texto_apoio": _texto_apoio_valido(),
            "tipo_texto_apoio": "caso concreto",
            "perguntas": [
                "Analise a responsabilidade civil no caso apresentado.",
                "Indique os argumentos defensivos possíveis diante dos fatos.",
            ],
        }

        question_output = QuestionCrewOutput.model_validate(question_data)
        question_json = question_output.model_dump()
        assert question_json["disciplina"] == "Direito Civil"

        # Answer Crew deve conseguir usar dados serializados da Question Crew
        answer_data = {"padrao_resposta": _padrao_resposta_valido()}

        answer_output = AnswerCrewOutput.model_validate(answer_data)
        assert answer_output.padrao_resposta


# Testes parametrizados para validação robusta
@pytest.mark.parametrize(
    "crew_type,valid_data",
    [
        (
            "question",
            {
                "id_materia": "param_test_001",
                "disciplina": "Direito Empresarial",
                "texto_apoio": _texto_apoio_valido(),
                "tipo_texto_apoio": "situação hipotética",
                "perguntas": [
                    "Analise os aspectos empresariais relevantes no caso.",
                    "Indique a linha argumentativa adequada para defesa institucional.",
                ],
            },
        ),
        ("answer", {"padrao_resposta": _padrao_resposta_valido()}),
    ],
)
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
        "texto_apoio": _texto_apoio_valido(),
        "tipo_texto_apoio": "caso concreto",
        "perguntas": [
            "Analise a legalidade da jornada aplicada",
            "Determine os direitos do trabalhador",
        ],
    }

    # Primeira etapa: Question Crew
    question_output = QuestionCrewOutput.model_validate(question_input)
    assert len(question_output.perguntas) == 2

    # Segunda etapa: Answer Crew
    answer_input = {
        "padrao_resposta": (
            _padrao_resposta_valido()
            + " A análise deve considerar a CLT quando esse fundamento estiver "
            "expressamente sustentado no material de referência."
        )
    }

    answer_output = AnswerCrewOutput.model_validate(answer_input)

    # Verificar pipeline completo

    assert "CLT" in answer_output.padrao_resposta
    assert question_output.disciplina == "Direito do Trabalho"
