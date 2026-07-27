"""
Testes unitários para o gerador de quesitos via LLM.

O gerador faz **uma chamada de LLM por pergunta** (`_gerar_quesito_individual`),
e não uma chamada em lote. A saída é sempre uma lista de exatamente 2
`QuesitoPergunta`, cada um com `quesito_variavel` e `criterios`.

Histórico: a versão anterior deste arquivo testava um desenho em lote
(`_construir_prompt`, `_processar_resposta_llm`) e os campos
`pergunta_relacionada` / `criterio_especifico` / `conceitos_avaliacao`, todos
removidos. A sanitização por lastro é coberta em `test_gerador_quesitos_scope.py`.
"""

import json
from unittest.mock import Mock, patch

import pytest

from src.oral_question_generation.gerador_quesitos_llm import (
    DEFAULT_LLM_CONFIG,
    GeradorQuesitosLLM,
    gerar_quesitos_via_llm,
)
from src.oral_question_generation.log_utils import FlowLogger
from src.oral_question_generation.models.base import QuesitoPergunta

QUESITO_JSON = {
    "quesito_variavel": "Avalie a distinção entre diligência e juntada de documento novo",
    "criterios": {
        "conceito_0": "Não identifica a distinção nem fundamenta a resposta",
        "conceito_1": "Identifica parcialmente a distinção, sem fundamentação suficiente",
        "conceito_2": "Identifica a distinção e a fundamenta adequadamente",
    },
}


def _llm_falso(api_key: str | None = "test-key") -> Mock:
    """Objeto no formato do `LLM` do CrewAI, como `get_llm` o devolveria."""
    llm = Mock()
    llm.api_key = api_key
    llm.model = "test-model"
    llm.base_url = "https://example.test"
    return llm


def _resposta_llm(payload: dict) -> Mock:
    """Monta o objeto de resposta que `litellm.completion` devolve."""
    resposta = Mock()
    resposta.choices = [Mock()]
    resposta.choices[0].message.content = json.dumps(payload, ensure_ascii=False)
    return resposta


@pytest.fixture
def mock_logger() -> Mock:
    return Mock(spec=FlowLogger)


@pytest.fixture
def gerador(mock_logger) -> GeradorQuesitosLLM:
    with patch(
        "src.oral_question_generation.gerador_quesitos_llm.get_llm",
        return_value=_llm_falso(),
    ):
        return GeradorQuesitosLLM(logger=mock_logger)


@pytest.mark.unit
class TestInicializacao:
    def test_inicializacao_sucesso(self, mock_logger):
        with patch(
            "src.oral_question_generation.gerador_quesitos_llm.get_llm",
            return_value=_llm_falso(),
        ):
            gerador = GeradorQuesitosLLM(logger=mock_logger)

        assert gerador.logger is mock_logger
        assert gerador.api_key == "test-key"
        assert gerador.model == "test-model"
        assert gerador.api_base == "https://example.test"

    def test_inicializacao_sem_api_key_deve_falhar(self, mock_logger):
        with (
            patch(
                "src.oral_question_generation.gerador_quesitos_llm.get_llm",
                return_value=_llm_falso(api_key=None),
            ),
            pytest.raises(ValueError, match="OPENROUTER_API_KEY não encontrada"),
        ):
            GeradorQuesitosLLM(logger=mock_logger)

    def test_logger_criado_automaticamente(self):
        with patch(
            "src.oral_question_generation.gerador_quesitos_llm.get_llm",
            return_value=_llm_falso(),
        ):
            gerador = GeradorQuesitosLLM()

        assert isinstance(gerador.logger, FlowLogger)


@pytest.mark.unit
class TestGeracaoDeQuesitos:
    @patch("src.oral_question_generation.gerador_quesitos_llm.litellm.completion")
    def test_gera_um_quesito_por_pergunta(self, mock_completion, gerador):
        mock_completion.return_value = _resposta_llm(QUESITO_JSON)

        resultado = gerador.gerar_quesitos_via_llm(
            perguntas=["Analise a situação jurídica", "Explique os conceitos aplicáveis"],
            disciplina="Direito Administrativo",
        )

        assert len(resultado) == 2
        assert all(isinstance(q, QuesitoPergunta) for q in resultado)
        assert mock_completion.call_count == 2, "uma chamada de LLM por pergunta"

    @patch("src.oral_question_generation.gerador_quesitos_llm.litellm.completion")
    def test_usa_configuracao_padrao_do_llm(self, mock_completion, gerador):
        mock_completion.return_value = _resposta_llm(QUESITO_JSON)

        gerador.gerar_quesitos_via_llm(perguntas=["Analise o caso"], disciplina="Direito Civil")

        _, kwargs = mock_completion.call_args
        assert kwargs["model"] == "test-model"
        assert kwargs["api_base"] == "https://example.test"
        for chave, valor in DEFAULT_LLM_CONFIG.items():
            assert kwargs[chave] == valor

    @patch("src.oral_question_generation.gerador_quesitos_llm.litellm.completion")
    def test_texto_apoio_entra_no_prompt(self, mock_completion, gerador):
        mock_completion.return_value = _resposta_llm(QUESITO_JSON)
        texto_apoio = "O município publicou edital de concorrência para serviços contínuos."

        gerador.gerar_quesitos_via_llm(
            perguntas=["Analise a regularidade do certame"],
            disciplina="Direito Administrativo",
            texto_apoio=texto_apoio,
        )

        _, kwargs = mock_completion.call_args
        prompt = kwargs["messages"][0]["content"]
        assert "edital de concorrência" in prompt

    @patch("src.oral_question_generation.gerador_quesitos_llm.litellm.completion")
    def test_sempre_retorna_exatamente_dois_quesitos(self, mock_completion, gerador):
        mock_completion.return_value = _resposta_llm(QUESITO_JSON)

        uma = gerador.gerar_quesitos_via_llm(perguntas=["Só uma"], disciplina="Direito Civil")
        muitas = gerador.gerar_quesitos_via_llm(
            perguntas=["Uma", "Duas", "Três", "Quatro"], disciplina="Direito Civil"
        )

        assert len(uma) == 2
        assert len(muitas) == 2

    @patch("src.oral_question_generation.gerador_quesitos_llm.litellm.completion")
    def test_erro_no_llm_cai_para_quesito_generico(self, mock_completion, gerador):
        mock_completion.side_effect = Exception("API indisponível")

        resultado = gerador.gerar_quesitos_via_llm(
            perguntas=["Analise a situação", "Explique os conceitos"],
            disciplina="Direito Penal",
        )

        assert len(resultado) == 2
        assert all("Direito Penal" in q.quesito_variavel for q in resultado)
        assert gerador.logger.error.call_count == 2


@pytest.mark.unit
class TestProcessamentoDeResposta:
    def test_processa_json_valido(self, gerador):
        quesito = gerador._processar_resposta_individual(
            content=json.dumps(QUESITO_JSON, ensure_ascii=False),
            pergunta="Analise a situação",
            numero=1,
            disciplina="Direito Administrativo",
        )

        assert quesito.quesito_variavel == QUESITO_JSON["quesito_variavel"]
        assert quesito.criterios.conceito_0 == QUESITO_JSON["criterios"]["conceito_0"]

    def test_json_invalido_retorna_quesito_generico(self, gerador):
        quesito = gerador._processar_resposta_individual(
            content="isto não é json",
            pergunta="Analise a situação",
            numero=1,
            disciplina="Direito Civil",
        )

        assert isinstance(quesito, QuesitoPergunta)
        assert "Direito Civil" in quesito.quesito_variavel
        gerador.logger.warning.assert_called_once()

    def test_campos_obrigatorios_ausentes_retorna_generico(self, gerador):
        quesito = gerador._processar_resposta_individual(
            content=json.dumps({"quesito_variavel": "só um campo"}),
            pergunta="Analise a situação",
            numero=2,
            disciplina="Direito Penal",
        )

        assert "Direito Penal" in quesito.quesito_variavel


@pytest.mark.unit
class TestExtracaoDeJson:
    def test_json_puro(self, gerador):
        assert gerador._extrair_json_de_texto('{"a": 1}') == {"a": 1}

    def test_json_cercado_de_texto(self, gerador):
        texto = 'Aqui está o resultado:\n{"a": 1, "b": 2}\nEspero ter ajudado.'
        assert gerador._extrair_json_de_texto(texto) == {"a": 1, "b": 2}

    def test_json_em_bloco_markdown(self, gerador):
        texto = '```json\n{"a": 1}\n```'
        assert gerador._extrair_json_de_texto(texto) == {"a": 1}

    def test_sem_json_retorna_none(self, gerador):
        assert gerador._extrair_json_de_texto("nenhum json aqui") is None


@pytest.mark.unit
class TestQuesitosGenericosEFallback:
    def test_quesito_generico_tem_cinco_conceitos(self, gerador):
        quesito = gerador._criar_quesito_generico(1, "Direito Tributário")

        assert "Direito Tributário" in quesito.quesito_variavel
        assert quesito.criterios.conceito_3 is not None
        assert quesito.criterios.conceito_4 is not None

    def test_fallback_gera_sempre_dois(self, gerador):
        resultado = gerador._gerar_quesitos_fallback(
            perguntas=["Só uma"], disciplina="Direito Civil"
        )

        assert len(resultado) == 2
        assert all("Direito Civil" in q.quesito_variavel for q in resultado)


@pytest.mark.unit
class TestFuncaoAuxiliar:
    @patch("src.oral_question_generation.gerador_quesitos_llm.GeradorQuesitosLLM")
    def test_funcao_delega_para_a_classe(self, mock_classe):
        instancia = mock_classe.return_value
        instancia.gerar_quesitos_via_llm.return_value = ["quesito-1", "quesito-2"]

        resultado = gerar_quesitos_via_llm(
            perguntas=["P1", "P2"],
            disciplina="Direito Civil",
            texto_apoio="apoio",
            documento_ancora="doc-ancora",
        )

        assert resultado == ["quesito-1", "quesito-2"]
        instancia.gerar_quesitos_via_llm.assert_called_once_with(
            perguntas=["P1", "P2"],
            disciplina="Direito Civil",
            texto_apoio="apoio",
            padrao_resposta=None,
            documento_ancora="doc-ancora",
            conteudo_ancora=None,
        )
