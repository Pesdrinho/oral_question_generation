"""
Testes de comportamento *fail-closed*.

Regra que estes testes protegem: **nenhum caminho de falha pode produzir
conteúdo que pareça uma fonte jurídica**. Quando uma fonte não responde, o
sistema diz que não sabe; quando uma etapa essencial falha, a execução é
interrompida. O que não pode acontecer é a falha virar texto plausível.

Contexto: `web_search_tool` tinha um `_generate_simulated_response` que emitia
"julgados" do STF e do STJ com URLs reais e o rótulo "resultado simulado",
acionado quando faltava a chave da API, quando a chamada estourava e quando a
busca não retornava nada. Esse texto chegava ao LLM e podia virar citação.
"""

import os
from unittest.mock import Mock, patch

import pytest
import requests

from src.oral_question_generation.flow.exceptions import (
    EssentialStepFailedError,
    FormattingFailedError,
)
from src.oral_question_generation.tools.exceptions import (
    SourceEmptyError,
    SourceTimeoutError,
    SourceUnavailableError,
)
from src.oral_question_generation.tools.web_search_tool import WebSearchTool

QUERY = "responsabilidade civil do Estado por omissão"

# Marcas que só apareceriam se a ferramenta estivesse inventando uma fonte.
MARCAS_DE_FONTE_FABRICADA = (
    "stf.jus.br",
    "stj.jus.br",
    "planalto.gov.br",
    "Jurisprudência STF",
    "Superior Tribunal de Justiça",
    "[Página Web",
    "Site:",
)


@pytest.fixture
def tool() -> WebSearchTool:
    return WebSearchTool()


@pytest.fixture
def sem_api_key():
    """Remove a chave da Serper mesmo que o .env já a tenha carregado."""
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("SERPER_API_KEY", None)
        yield


@pytest.fixture
def com_api_key():
    with patch.dict(os.environ, {"SERPER_API_KEY": "chave-de-teste"}, clear=False):
        yield


def _resposta(payload: dict) -> Mock:
    r = Mock()
    r.raise_for_status = Mock()
    r.json = Mock(return_value=payload)
    return r


def assert_sem_fonte_fabricada(saida: str) -> None:
    encontradas = [m for m in MARCAS_DE_FONTE_FABRICADA if m in saida]
    assert not encontradas, f"saída contém marcas de fonte fabricada: {encontradas}\n{saida[:400]}"


@pytest.mark.unit
class TestBuscaWebNuncaFabrica:
    def test_sem_api_key(self, tool, sem_api_key):
        saida = tool._run(query=QUERY)

        assert "BUSCA WEB INDISPONÍVEL" in saida
        assert_sem_fonte_fabricada(saida)
        assert tool._last_results == []

    def test_timeout_da_api(self, tool, com_api_key):
        with patch.object(requests, "post", side_effect=requests.Timeout("timeout")):
            saida = tool._run(query=QUERY)

        assert "BUSCA WEB INDISPONÍVEL" in saida
        assert_sem_fonte_fabricada(saida)
        assert tool._last_results == []

    def test_erro_de_rede(self, tool, com_api_key):
        with patch.object(requests, "post", side_effect=requests.ConnectionError("sem rede")):
            saida = tool._run(query=QUERY)

        assert "BUSCA WEB INDISPONÍVEL" in saida
        assert_sem_fonte_fabricada(saida)

    def test_resposta_http_de_erro(self, tool, com_api_key):
        resposta = Mock()
        resposta.raise_for_status = Mock(side_effect=requests.HTTPError("500"))
        with patch.object(requests, "post", return_value=resposta):
            saida = tool._run(query=QUERY)

        assert "BUSCA WEB INDISPONÍVEL" in saida
        assert_sem_fonte_fabricada(saida)

    def test_resposta_ilegivel(self, tool, com_api_key):
        resposta = Mock()
        resposta.raise_for_status = Mock()
        resposta.json = Mock(side_effect=ValueError("não é json"))
        with patch.object(requests, "post", return_value=resposta):
            saida = tool._run(query=QUERY)

        assert "BUSCA WEB INDISPONÍVEL" in saida
        assert_sem_fonte_fabricada(saida)

    def test_zero_resultados(self, tool, com_api_key):
        """Busca sem resultado é informação real, não convite para inventar."""
        with patch.object(requests, "post", return_value=_resposta({"organic": []})):
            saida = tool._run(query=QUERY)

        assert "BUSCA WEB SEM RESULTADOS" in saida
        assert_sem_fonte_fabricada(saida)
        assert tool._last_results == []

    @pytest.mark.parametrize(
        "saida_metodo",
        ["_bloco_indisponivel", "_bloco_sem_resultados"],
    )
    def test_blocos_orientam_a_nao_inventar(self, tool, saida_metodo):
        metodo = getattr(tool, saida_metodo)
        saida = metodo(QUERY, "motivo") if saida_metodo == "_bloco_indisponivel" else metodo(QUERY)

        assert "NÃO invente" in saida
        assert "NÃO cite legislação" in saida

    def test_metodo_de_simulacao_nao_existe_mais(self, tool):
        assert not hasattr(tool, "_generate_simulated_response")


@pytest.mark.unit
class TestBuscaWebComResultadoReal:
    """O caminho feliz precisa continuar funcionando e ficar auditável."""

    def _payload(self) -> dict:
        return {
            "organic": [
                {
                    "title": "Notícia sobre serviços públicos",
                    "link": "https://exemplo.gov.br/noticia",
                    "snippet": "Trecho real retornado pela busca.",
                }
            ]
        }

    def test_resultado_real_e_formatado(self, tool, com_api_key):
        with patch.object(requests, "post", return_value=_resposta(self._payload())):
            saida = tool._run(query=QUERY)

        assert "Trecho real retornado pela busca." in saida
        assert "exemplo.gov.br" in saida

    def test_resultado_real_e_capturado_para_auditoria(self, tool, com_api_key):
        with patch.object(requests, "post", return_value=_resposta(self._payload())):
            tool._run(query=QUERY)

        assert len(tool._last_results) == 1
        capturado = tool._last_results[0]
        assert capturado["content"] == "Trecho real retornado pela busca."
        assert capturado["metadata"]["origem"] == "web_search"
        assert capturado["metadata"]["link_caso"] == "https://exemplo.gov.br/noticia"

    def test_similaridade_de_resultado_web_e_zero(self, tool, com_api_key):
        """Busca web não produz score semântico; forjar um faria o snippet
        parecer comparável a um documento da base vetorial."""
        with patch.object(requests, "post", return_value=_resposta(self._payload())):
            tool._run(query=QUERY)

        assert tool._last_results[0]["similarity"] == 0.0

    def test_captura_e_reiniciada_a_cada_execucao(self, tool, com_api_key):
        with patch.object(requests, "post", return_value=_resposta(self._payload())):
            tool._run(query=QUERY)
        assert len(tool._last_results) == 1

        with patch.object(requests, "post", side_effect=requests.ConnectionError("x")):
            tool._run(query=QUERY)
        assert tool._last_results == [], "resultado anterior vazou para a execução seguinte"


@pytest.mark.unit
class TestSeparacaoEntreWebERag:
    """
    Resultado web não pode contar como consulta ao RAG.

    Se contasse, uma execução sem nenhuma busca na base vetorial deixaria de
    disparar o gate RAG_NOT_USED — um gate bloqueante seria silenciado por
    conteúdo que sequer é fonte verificada.
    """

    def test_store_web_e_separado_do_store_rag(self, com_api_key):
        from src.oral_question_generation.tools import resilient_tools as rt

        rt.clear_rag_results()

        payload = {
            "organic": [{"title": "t", "link": "https://exemplo.gov.br/a", "snippet": "conteúdo"}]
        }
        wrapper = rt.ContextAwareWebSearchTool(max_calls=3)
        with patch.object(requests, "post", return_value=_resposta(payload)):
            wrapper._run(query=QUERY)

        assert len(rt.get_web_results()) == 1, "resultado web deveria estar no store web"
        assert rt.get_rag_results() == [], "resultado web não pode entrar no store do RAG"

        rt.clear_rag_results()

    def test_clear_rag_results_limpa_os_dois_stores(self, com_api_key):
        from src.oral_question_generation.tools import resilient_tools as rt

        payload = {
            "organic": [{"title": "t", "link": "https://exemplo.gov.br/a", "snippet": "conteúdo"}]
        }
        wrapper = rt.ContextAwareWebSearchTool(max_calls=3)
        with patch.object(requests, "post", return_value=_resposta(payload)):
            wrapper._run(query=QUERY)
        assert rt.get_web_results()

        rt.clear_rag_results()
        assert rt.get_web_results() == [], "store web deve ser limpo junto com o do RAG"


@pytest.mark.unit
class TestErrosTipadosDeFonte:
    def test_hierarquia_permite_tratar_indisponibilidade_em_conjunto(self):
        assert issubclass(SourceTimeoutError, SourceUnavailableError)

    def test_vazio_nao_e_indisponibilidade(self):
        """São situações diferentes: uma é 'não há', a outra é 'não sabemos'."""
        assert not issubclass(SourceEmptyError, SourceUnavailableError)

    def test_mensagens_carregam_fonte_e_query(self):
        erro = SourceUnavailableError("Serper", QUERY, "sem chave")
        assert "Serper" in str(erro)
        assert QUERY in str(erro)
        assert "sem chave" in str(erro)


@pytest.mark.unit
class TestFlowNaoFabricaQuestao:
    def test_metodos_de_fallback_fabricado_nao_existem_mais(self):
        from src.oral_question_generation.flow.questao_flow import QuestaoFlow

        for metodo in (
            "_create_fallback_question_output",
            "_create_fallback_answer_output",
            "_gerar_padrao_disciplina",
            "_gerar_padrao_personalizado",
        ):
            assert not hasattr(QuestaoFlow, metodo), f"{metodo} deveria ter sido removido"

    def test_flow_manager_nao_tem_mais_questao_placeholder(self):
        from src.oral_question_generation.flow.flow_manager import FlowManager

        for metodo in ("_construir_questao_simples", "_criar_questao_fallback"):
            assert not hasattr(FlowManager, metodo), f"{metodo} deveria ter sido removido"

    def test_formatacao_sem_resultado_vira_flow_output_de_erro(self):
        """Falha de formatação não pode virar questão publicável."""
        from src.oral_question_generation.flow.flow_manager import FlowManager
        from src.oral_question_generation.log_utils import FlowLogger

        manager = FlowManager(logger=Mock(spec=FlowLogger))

        with patch("src.oral_question_generation.flow.flow_manager.QuestaoFlow") as mock_flow_class:
            mock_flow = Mock()
            mock_flow.state.formatter_output = None
            mock_flow.kickoff.return_value = Mock(formatter_output=None)
            mock_flow_class.return_value = mock_flow

            resultado = manager.executar_fluxo_completo("Direito Civil")

        assert resultado.success is False
        assert resultado.questao is None
        assert "formatada" in resultado.error_message

    def test_falha_de_etapa_essencial_vira_flow_output_de_erro(self):
        from src.oral_question_generation.flow.flow_manager import FlowManager
        from src.oral_question_generation.log_utils import FlowLogger

        manager = FlowManager(logger=Mock(spec=FlowLogger))

        with patch("src.oral_question_generation.flow.flow_manager.QuestaoFlow") as mock_flow_class:
            mock_flow = Mock()
            mock_flow.kickoff.side_effect = EssentialStepFailedError(
                "Question Crew", "output não estruturado"
            )
            mock_flow_class.return_value = mock_flow

            resultado = manager.executar_fluxo_completo("Direito Civil")

        assert resultado.success is False
        assert resultado.questao is None
        assert "Question Crew" in resultado.error_message
        assert resultado.execution_info["erro_ocorrido"] is True

    def test_erros_de_aborto_compartilham_a_mesma_base(self):
        from src.oral_question_generation.flow.exceptions import FlowAbortedError

        assert issubclass(EssentialStepFailedError, FlowAbortedError)
        assert issubclass(FormattingFailedError, FlowAbortedError)
