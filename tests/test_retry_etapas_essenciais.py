"""
Repetição das etapas essenciais quando o erro é de transporte.

Contexto: em 10/08/2026, três de seis execuções reais morreram na Question Crew
por erro transitório do provedor, cada uma perdendo uma geração já paga.
"""

import pytest

from src.oral_question_generation.flow.exceptions import (
    EssentialStepFailedError,
    FormattingFailedError,
)
from src.oral_question_generation.flow.retry import (
    e_transitorio,
    executar_com_retry,
)


class TestClassificacaoDeErro:
    @pytest.mark.parametrize(
        "mensagem",
        [
            "Invalid response from LLM call - None or empty.",
            "litellm.Timeout: request timed out",
            "OpenrouterException - 429 rate limit exceeded",
            "Provider returned error 503 service unavailable",
            "output não estruturado ou campos obrigatórios ausentes",
        ],
    )
    def test_transitorios(self, mensagem):
        assert e_transitorio(RuntimeError(mensagem)) is True

    @pytest.mark.parametrize(
        "mensagem",
        [
            # Incompatibilidade de contrato: a segunda tentativa devolve o
            # mesmo 400. Medido com os modelos Anthropic via OpenRouter.
            'OpenrouterException - {"code":400,"type":"invalid_request_error"}',
            "AuthenticationError: no api key provided",
            "erro completamente desconhecido",
        ],
    )
    def test_permanentes(self, mensagem):
        assert e_transitorio(RuntimeError(mensagem)) is False

    def test_erro_de_regra_de_negocio_nunca_repete(self):
        """
        Repetir uma decisão do fluxo não muda a decisão, só a encarece.
        A mensagem contém "não admite fallback", que também é marca permanente.
        """
        erro = EssentialStepFailedError("Answer Crew", "padrão de resposta com 12 palavras")
        assert e_transitorio(erro) is False
        assert e_transitorio(FormattingFailedError("sem questão")) is False


class TestExecucaoComRetry:
    def test_devolve_na_primeira_tentativa_sem_esperar(self):
        chamadas = []

        def _ok():
            chamadas.append(1)
            return "resultado"

        assert executar_com_retry("etapa", _ok) == "resultado"
        assert len(chamadas) == 1

    def test_repete_ate_ter_sucesso(self):
        chamadas = []

        def _falha_uma_vez():
            chamadas.append(1)
            if len(chamadas) < 2:
                raise RuntimeError("Invalid response from LLM call - None or empty.")
            return "resultado"

        resultado = executar_com_retry("etapa", _falha_uma_vez, espera_inicial=0)

        assert resultado == "resultado"
        assert len(chamadas) == 2

    def test_relanca_o_ultimo_erro_ao_esgotar(self):
        chamadas = []

        def _sempre_falha():
            chamadas.append(1)
            raise RuntimeError("Invalid response from LLM call - None or empty.")

        with pytest.raises(RuntimeError, match="None or empty"):
            executar_com_retry("etapa", _sempre_falha, tentativas=3, espera_inicial=0)

        assert len(chamadas) == 3

    def test_erro_permanente_falha_na_primeira(self):
        chamadas = []

        def _erro_de_contrato():
            chamadas.append(1)
            raise RuntimeError("400 bad request")

        with pytest.raises(RuntimeError):
            executar_com_retry("etapa", _erro_de_contrato, espera_inicial=0)

        assert len(chamadas) == 1, "erro permanente não pode consumir tentativas"

    def test_registra_cada_repeticao(self):
        """Retry silencioso esconde provedor degradando."""
        anotadas = []
        chamadas = []

        def _falha_duas_vezes():
            chamadas.append(1)
            if len(chamadas) < 3:
                raise RuntimeError("timeout")
            return "ok"

        executar_com_retry(
            "Question Crew",
            _falha_duas_vezes,
            espera_inicial=0,
            ao_repetir=lambda tentativa, erro: anotadas.append(tentativa),
        )

        assert anotadas == [2, 3]
