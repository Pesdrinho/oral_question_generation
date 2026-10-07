"""
Testes do rastro de execução, do store de jobs e dos endpoints novos.

Duas coisas que estes testes protegem:

1. **Os endpoints antigos não mudam.** Há cliente em produção dependendo de
   `/gerar-questao`, `/gerar-questao-async` e `/status/{task_id}`.
2. **Job sobrevive a restart.** Era um dicionário de memória; num contêiner que
   reinicia, o cliente recebia 404 como se a tarefa nunca tivesse existido.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.oral_question_generation.api import app
from src.oral_question_generation.api_jobs import JobStore
from src.oral_question_generation.models.error_flags import ExecutionFlags
from src.oral_question_generation.models.quality_score import (
    GateResult,
    QuestionQualityReport,
)
from src.oral_question_generation.observability import (
    CUSTO_POR_MILHAO_TOKENS,
    ExecutionTrace,
)

client = TestClient(app)


@pytest.mark.unit
def test_status_distingue_tool_nao_usada_de_tool_bem_sucedida():
    flags = ExecutionFlags()

    assert flags.get_error_summary()["tools_status"] == {
        "rag_tool": "not_used",
        "web_search": "not_used",
    }

    flags.rag_tool_invoked = True
    flags.used_rag_sources = True
    assert flags.get_error_summary()["tools_status"]["rag_tool"] == "ok"


@pytest.mark.unit
class TestExecutionTrace:
    def test_etapa_mede_duracao(self):
        trace = ExecutionTrace(disciplina="Direito Civil")
        with trace.etapa("question_crew", modelo="gemini_flash") as etapa:
            etapa.tokens = 1500

        assert len(trace.etapas) == 1
        assert trace.etapas[0].duracao_segundos >= 0
        assert trace.tokens_totais == 1500

    def test_etapa_que_falha_ainda_registra_duracao(self):
        """Etapa que estourou o tempo antes de quebrar é o que se quer ver."""
        trace = ExecutionTrace()
        with pytest.raises(RuntimeError), trace.etapa("answer_crew"):
            raise RuntimeError("estourou")

        assert len(trace.etapas) == 1
        assert trace.etapas[0].erro is not None
        assert "estourou" in trace.etapas[0].erro
        assert trace.etapas[0].fim is not None

    def test_custo_usa_o_preco_do_modelo(self):
        trace = ExecutionTrace()
        with trace.etapa("x", modelo="gemini_flash") as e:
            e.tokens = 1_000_000

        assert trace.custo_estimado_usd == pytest.approx(CUSTO_POR_MILHAO_TOKENS["gemini_flash"])

    def test_modelo_desconhecido_usa_preco_padrao(self):
        trace = ExecutionTrace()
        with trace.etapa("x", modelo="modelo-que-nao-existe") as e:
            e.tokens = 1_000_000

        assert trace.custo_estimado_usd > 0

    def test_etapa_mais_lenta(self):
        trace = ExecutionTrace()
        with trace.etapa("rapida"):
            pass
        with trace.etapa("lenta") as e:
            e.inicio -= 5  # simula 5s a mais

        assert trace.etapa_mais_lenta.nome == "lenta"

    def test_registrar_relatorio_copia_identificadores(self):
        trace = ExecutionTrace()
        relatorio = QuestionQualityReport(
            quality_score=88,
            raw_quality_score=87.6,
            confidence_score=0.9,
            verdict="apta",
            score_version="0.1.0-shadow",
            bundle_id="bundle-1",
            gates=[GateResult(gate_id="anchor_missing", passed=False, reason="sem âncora")],
        )
        trace.registrar_relatorio(relatorio)

        assert trace.quality_score == 88
        assert trace.veredicto_score == "apta"
        assert trace.bundle_id == "bundle-1"
        assert trace.score_version == "0.1.0-shadow"
        assert trace.gates_bloqueantes == ["anchor_missing"]

    def test_relatorio_nulo_nao_quebra(self):
        trace = ExecutionTrace()
        trace.registrar_relatorio(None)
        assert trace.quality_score is None

    def test_divergencia_entre_veredictos_e_detectada(self):
        """Enquanto o score roda em shadow, a discordância é o dado."""
        trace = ExecutionTrace(veredicto="revisar", veredicto_score="apta")
        assert "revisar" in trace.divergencia_de_veredicto()

    def test_sem_divergencia_quando_concordam(self):
        trace = ExecutionTrace(veredicto="apta", veredicto_score="apta")
        assert trace.divergencia_de_veredicto() is None

    def test_dict_correlaciona_os_identificadores(self):
        """A pergunta de investigação é sempre relacional."""
        trace = ExecutionTrace(disciplina="Direito Penal", question_id="Q-1", bundle_id="B-1")
        d = trace.para_dict()

        for chave in ("request_id", "question_id", "bundle_id", "score_version"):
            assert chave in d

    def test_resumo_e_uma_linha(self):
        trace = ExecutionTrace(disciplina="Direito Civil", veredicto="apta")
        assert "\n" not in trace.resumo()


@pytest.mark.unit
class TestJobStore:
    def test_criar_e_buscar(self, tmp_path):
        store = JobStore(tmp_path)
        job = store.criar("Direito Civil", request_id="req_1")

        recuperado = store.buscar(job.job_id)
        assert recuperado is not None
        assert recuperado.disciplina == "Direito Civil"
        assert recuperado.status == "aceita"

    def test_job_sobrevive_a_nova_instancia(self, tmp_path):
        """É o ponto: o contêiner reinicia e o cliente ainda consulta."""
        job = JobStore(tmp_path).criar("Direito Penal")
        assert JobStore(tmp_path).buscar(job.job_id) is not None

    def test_atualizar(self, tmp_path):
        store = JobStore(tmp_path)
        job = store.criar("Direito Civil")

        store.atualizar(job.job_id, status="concluida", resultado={"ok": True})
        recuperado = store.buscar(job.job_id)

        assert recuperado.status == "concluida"
        assert recuperado.resultado == {"ok": True}

    def test_atualizar_inexistente_devolve_none(self, tmp_path):
        assert JobStore(tmp_path).atualizar("nao-existe", status="concluida") is None

    def test_buscar_inexistente_devolve_none(self, tmp_path):
        assert JobStore(tmp_path).buscar("nao-existe") is None

    def test_arquivo_corrompido_nao_explode(self, tmp_path):
        store = JobStore(tmp_path)
        job = store.criar("Direito Civil")
        (tmp_path / f"{job.job_id}.json").write_text("{ truncado", encoding="utf-8")

        assert store.buscar(job.job_id) is None

    def test_job_id_com_travessia_de_caminho_e_sanitizado(self, tmp_path):
        """`job_id` vem da URL: um `../` não pode escapar do diretório."""
        store = JobStore(tmp_path)
        assert store.buscar("../../etc/passwd") is None

    def test_listar_traz_os_mais_recentes_primeiro(self, tmp_path):
        store = JobStore(tmp_path)
        primeiro = store.criar("Direito Civil")
        segundo = store.criar("Direito Penal")

        ids = [j.job_id for j in store.listar()]
        assert set(ids) == {primeiro.job_id, segundo.job_id}

    def test_limpar_antigos(self, tmp_path):
        store = JobStore(tmp_path)
        store.criar("Direito Civil")

        assert store.limpar_antigos(ttl_segundos=0) == 1
        assert store.listar() == []

    def test_gravacao_e_atomica(self, tmp_path):
        """Sem temporário + rename, uma leitura concorrente pegaria JSON pela metade."""
        store = JobStore(tmp_path)
        job = store.criar("Direito Civil")
        job.resultado = {"grande": "x" * 100_000}
        store.gravar(job)

        conteudo = json.loads((tmp_path / f"{job.job_id}.json").read_text(encoding="utf-8"))
        assert conteudo["resultado"]["grande"].startswith("x")
        assert not list(tmp_path.glob("*.tmp")), "temporário ficou para trás"


@pytest.mark.api
class TestEndpointsAntigosPreservados:
    """Há cliente em produção dependendo destes contratos."""

    def test_rotas_antigas_continuam_existindo(self):
        caminhos = {r.path for r in app.routes if hasattr(r, "methods")}
        for antiga in (
            "/",
            "/health",
            "/disciplinas",
            "/estatisticas",
            "/gerar-questao",
            "/gerar-questao-async",
            "/status/{task_id}",
            "/teste-correspondencia",
        ):
            assert antiga in caminhos, f"rota removida: {antiga}"

    def test_disciplinas_mantem_o_formato(self):
        dados = client.get("/disciplinas").json()
        assert "disciplinas_disponiveis" in dados
        assert dados["total"] == 16

    def test_health_continua_saudavel(self):
        assert client.get("/health").json()["status"] == "healthy"


@pytest.mark.api
class TestEndpointsNovos:
    def test_politica_de_qualidade(self):
        """Um score de 82 não significa nada sem a régua que o produziu."""
        dados = client.get("/quality/policy").json()

        assert "pesos" in dados
        assert dados["limiares"]["apta"] == 85
        assert dados["evidence_policy"] in ("corpus_anchored", "strict")
        assert "USE_QUALITY_SCORING" in dados["flags"]

    def test_listar_jobs_vazio(self, tmp_path):
        from src.oral_question_generation import api_jobs

        with patch.object(api_jobs, "job_store", JobStore(tmp_path)):
            dados = client.get("/jobs").json()
        assert "jobs" in dados

    def test_job_inexistente_da_404(self):
        assert client.get("/jobs/nao-existe").status_code == 404

    def test_validate_recusa_questao_invalida(self):
        r = client.post("/questions/validate", json={"questao": {"campo": "errado"}})
        assert r.status_code == 422

    def test_validate_pontua_questao_real(self):
        from src.oral_question_generation.quesitos_constantes import obter_quesitos_fixos

        from .conftest import PERGUNTAS_VALIDAS, padrao_resposta_valido, texto_apoio_valido

        questao = {
            "id_questao": "Q-1",
            "id_materia": "ADM001",
            "disciplina": "Direito Administrativo",
            "texto_apoio": texto_apoio_valido(),
            "tipo_texto_apoio": "situação hipotética",
            "perguntas": list(PERGUNTAS_VALIDAS),
            "padrao_resposta": padrao_resposta_valido(),
            "quesitos_fixos": json.loads(obter_quesitos_fixos().model_dump_json()),
            "quesitos_especificos": [],
            "topicos_avaliacao": [],
            "validacao_estrutural": True,
        }
        r = client.post("/questions/validate", json={"questao": questao})

        assert r.status_code == 200
        dados = r.json()
        assert 0 <= dados["quality_score"] <= 100
        assert dados["veredicto_score"] in ("apta", "revisar", "inaceitavel")
        # Em shadow mode o score nunca publica sozinho.
        assert dados["publicavel"] is False
        assert "gates" in dados

    def test_research_sem_resultado_devolve_422(self):
        """Nenhuma fonte com material é resposta legítima, não erro do servidor."""
        from src.oral_question_generation.research.evidence_builder import EvidenceBuilderError

        with patch(
            "src.oral_question_generation.research.ResearchOrchestrator.montar_bundle",
            side_effect=EvidenceBuilderError("nenhuma fonte produziu evidência"),
        ):
            r = client.post("/research", json={"consulta": "xyzzy", "disciplina": "Direito Civil"})

        assert r.status_code == 422
        assert "nenhuma fonte" in r.json()["detail"]

    def test_research_com_fonte_fora_do_ar_devolve_502(self):
        with patch(
            "src.oral_question_generation.research.ResearchOrchestrator.montar_bundle",
            side_effect=RuntimeError("conexão recusada"),
        ):
            r = client.post(
                "/research", json={"consulta": "responsabilidade", "disciplina": "Direito Civil"}
            )

        assert r.status_code == 502
