"""
Testes da camada de persistência e do runner de migrations.

Nenhum destes testes toca o Supabase: o cliente é injetado como fake. O que se
verifica é o contrato — quais tabelas, quais chaves de conflito e qual formato
de linha — porque é isso que quebra silenciosamente quando o schema muda.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest

from src.oral_question_generation.models.evidence import EvidenceBundle, EvidenceItem
from src.oral_question_generation.models.quality_score import (
    DimensionScore,
    GateResult,
    QuestionQualityReport,
)
from src.oral_question_generation.models.reference_question import ReferenceQuestion
from src.oral_question_generation.repositories import (
    EvidenceRepository,
    QualityRepository,
    ReferenceQuestionRepository,
    RepositoryError,
)

TEXTO = "A responsabilidade civil do Estado por omissão exige nexo causal demonstrado."


class TabelaFake:
    """Registra as chamadas feitas contra uma tabela do Supabase."""

    def __init__(self, nome: str, registro: list, dados: list | None = None):
        self.nome = nome
        self._registro = registro
        self._dados = dados if dados is not None else []
        self._filtros: list[tuple] = []

    def upsert(self, linhas, on_conflict=None):
        self._registro.append(
            {"tabela": self.nome, "op": "upsert", "linhas": linhas, "on_conflict": on_conflict}
        )
        return self

    def select(self, *_a, **_k):
        return self

    def eq(self, campo, valor):
        self._filtros.append((campo, valor))
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, *_a, **_k):
        return self

    def execute(self):
        return Mock(data=self._dados)


class ClientFake:
    def __init__(self, dados_por_tabela: dict[str, list] | None = None):
        self.chamadas: list[dict] = []
        self._dados = dados_por_tabela or {}

    def table(self, nome: str):
        return TabelaFake(nome, self.chamadas, self._dados.get(nome, []))


def item(evidence_id: str = "REsp 1.071.741") -> EvidenceItem:
    return EvidenceItem(
        evidence_id=evidence_id,
        source_type="corpus_chunk",
        authority_level="secondary",
        verification_status="retrieved",
        full_text=TEXTO,
        title=evidence_id,
        discipline="Direito Administrativo",
    )


def bundle() -> EvidenceBundle:
    itens = [item(), item("Lei nº 8.429/1992")]
    return EvidenceBundle(
        bundle_id="bundle-1",
        discipline="Direito Administrativo",
        anchor_evidence_id="REsp 1.071.741",
        items=itens,
    )


@pytest.mark.unit
class TestEvidenceRepository:
    async def test_salvar_grava_bundle_e_itens(self):
        client = ClientFake()
        await EvidenceRepository(client=client).salvar(bundle(), question_id="Q-1")

        tabelas = [c["tabela"] for c in client.chamadas]
        assert tabelas == ["evidence_bundles", "evidence_items"]

    async def test_upsert_usa_chave_composta_nos_itens(self):
        """Regravar o mesmo bundle deve atualizar, não duplicar."""
        client = ClientFake()
        await EvidenceRepository(client=client).salvar(bundle())

        chamada_itens = next(c for c in client.chamadas if c["tabela"] == "evidence_items")
        assert chamada_itens["on_conflict"] == "bundle_id,evidence_id"

    async def test_itens_rejeitados_sao_marcados(self):
        b = bundle()
        b.rejected_items = [item("descartado")]
        client = ClientFake()
        await EvidenceRepository(client=client).salvar(b)

        linhas = next(c for c in client.chamadas if c["tabela"] == "evidence_items")["linhas"]
        rejeitados = [linha for linha in linhas if linha["rejected"]]
        assert len(rejeitados) == 1
        assert rejeitados[0]["evidence_id"] == "descartado"

    async def test_buscar_inexistente_devolve_none(self):
        repo = EvidenceRepository(client=ClientFake({"evidence_bundles": []}))
        assert await repo.buscar("nao-existe") is None

    async def test_erro_do_supabase_vira_repository_error(self):
        client = Mock()
        client.table.side_effect = RuntimeError("conexão caiu")

        with pytest.raises(RepositoryError, match="salvar bundle"):
            await EvidenceRepository(client=client).salvar(bundle())


@pytest.mark.unit
class TestReferenceQuestionRepository:
    def _q(self, **over) -> ReferenceQuestion:
        dados = {
            "reference_id": "ref-1",
            "discipline": "Direito Civil",
            "support_text": "Enunciado.",
            "questions": ["P1?", "P2?"],
        }
        dados.update(over)
        return ReferenceQuestion(**dados)

    async def test_importacao_e_idempotente_por_fingerprint(self):
        client = ClientFake()
        await ReferenceQuestionRepository(client=client).importar([self._q()])

        chamada = client.chamadas[0]
        assert chamada["tabela"] == "reference_questions"
        assert chamada["on_conflict"] == "fingerprint"

    async def test_importar_lista_vazia_nao_chama_o_banco(self):
        client = ClientFake()
        r = await ReferenceQuestionRepository(client=client).importar([])
        assert r == {"recebidas": 0, "gravadas": 0}
        assert client.chamadas == []

    async def test_listar_exclui_holdout_por_padrao(self):
        """Default seguro: holdout não deve vazar para a calibração."""
        client = ClientFake({"reference_questions": []})
        repo = ReferenceQuestionRepository(client=client)

        tabela = TabelaFake("reference_questions", client.chamadas, [])
        client.table = lambda _n: tabela

        await repo.listar()
        assert ("is_holdout", False) in tabela._filtros

    async def test_listar_pode_incluir_holdout_explicitamente(self):
        client = ClientFake({"reference_questions": []})
        tabela = TabelaFake("reference_questions", client.chamadas, [])
        client.table = lambda _n: tabela

        await ReferenceQuestionRepository(client=client).listar(incluir_holdout=True)
        assert ("is_holdout", False) not in tabela._filtros

    async def test_embedding_tem_uma_linha_por_modelo(self):
        client = ClientFake()
        await ReferenceQuestionRepository(client=client).salvar_embedding(
            "ref-1", "text-embedding-3-small", [0.1] * 1536
        )

        chamada = client.chamadas[0]
        assert chamada["on_conflict"] == "reference_id,embedding_model"
        assert chamada["linhas"][0]["dimensions"] == 1536


@pytest.mark.unit
class TestQualityRepository:
    def _report(self) -> QuestionQualityReport:
        return QuestionQualityReport(
            quality_score=72,
            raw_quality_score=71.55,
            confidence_score=0.812,
            verdict="revisar",
            bundle_id="bundle-1",
            dimensions=[
                DimensionScore(dimension="fundamentacao", score=60.0, weight=0.25),
                DimensionScore(dimension="coerencia", score=80.0, weight=0.20),
            ],
            gates=[
                GateResult(gate_id="anchor_missing", passed=True),
                GateResult(gate_id="unsupported_legal_citation", passed=False, reason="sem lastro"),
            ],
        )

    async def test_grava_run_dimensoes_e_gates(self):
        client = ClientFake()
        run_id = await QualityRepository(client=client).salvar(self._report(), question_id="Q-1")

        tabelas = [c["tabela"] for c in client.chamadas]
        assert tabelas == [
            "quality_evaluation_runs",
            "quality_dimension_scores",
            "quality_gate_results",
        ]
        assert run_id

    async def test_numeros_sao_arredondados_para_a_precisao_da_coluna(self):
        client = ClientFake()
        await QualityRepository(client=client).salvar(self._report(), question_id="Q-1")

        linha = client.chamadas[0]["linhas"][0]
        assert linha["raw_quality_score"] == 71.55
        assert linha["confidence_score"] == 0.812

    async def test_todas_as_dimensoes_e_gates_sao_gravados(self):
        client = ClientFake()
        await QualityRepository(client=client).salvar(self._report(), question_id="Q-1")

        assert len(client.chamadas[1]["linhas"]) == 2
        assert len(client.chamadas[2]["linhas"]) == 2

    async def test_contagem_de_regeneracao_e_registrada(self):
        client = ClientFake()
        await QualityRepository(client=client).salvar(
            self._report(), question_id="Q-1", regeneration_count=2
        )
        assert client.chamadas[0]["linhas"][0]["regeneration_count"] == 2


@pytest.mark.unit
class TestMigrationRunner:
    """O runner é validado sobre os arquivos reais, sem tocar o banco."""

    def _migrations(self):
        import db.migrate as migrate

        return migrate.carregar_migrations()

    def test_migrations_carregam_e_ficam_ordenadas(self):
        migs = self._migrations()
        assert [m.version for m in migs] == sorted(m.version for m in migs)
        assert len(migs) >= 3

    def test_toda_migration_tem_reversao(self):
        """Sem .down.sql, reverter apagaria dados de forma imprevisível."""
        sem_reversao = [f"{m.version}_{m.name}" for m in self._migrations() if not m.tem_reversao]
        assert sem_reversao == []

    def test_checksum_muda_com_o_conteudo(self):
        migs = self._migrations()
        assert len({m.checksum for m in migs}) == len(migs)

    def test_as_nove_tabelas_do_plano_sao_criadas(self):
        sql = " ".join(m.sql for m in self._migrations()).lower()
        esperadas = [
            "evidence_items",
            "evidence_bundles",
            "reference_questions",
            "reference_question_embeddings",
            "human_quality_annotations",
            "quality_evaluation_runs",
            "quality_dimension_scores",
            "quality_gate_results",
            "benchmark_versions",
        ]
        faltando = [t for t in esperadas if f"create table if not exists {t}" not in sql]
        assert faltando == []

    def test_reversao_derruba_o_que_foi_criado(self):
        for mig in self._migrations():
            criadas = {
                linha.split("create table if not exists")[1].split("(")[0].strip()
                for linha in mig.sql.lower().splitlines()
                if "create table if not exists" in linha
            }
            down = mig.down_path.read_text(encoding="utf-8").lower()
            faltando = [t for t in criadas if f"drop table if exists {t}" not in down]
            assert faltando == [], f"{mig.version}_{mig.name} não reverte: {faltando}"

    def test_banco_fora_do_ar_nao_e_lido_como_schema_vazio(self):
        """
        Regressão: o runner engolia qualquer exceção ao ler a tabela de controle
        e devolvia {}, anunciando todas as migrations como PENDENTE durante uma
        queda do banco. A leitura falsa convida a reaplicar o schema inteiro.
        """
        import db.migrate as migrate

        client = Mock()
        client.table.return_value.select.return_value.execute.side_effect = Exception(
            "{'message': 'Could not query the database for the schema cache.', 'code': 'PGRST002'}"
        )

        with pytest.raises(migrate.BancoIndisponivel):
            migrate.BackendPostgREST(client).aplicadas()

    # As duas formas que o mesmo 503 do Kong assume, conforme a versão do
    # postgrest-py. Ambas foram observadas em 27/11/2026: a primeira no .venv
    # local (2.27), a segunda na imagem de produção (2.34.1).
    ERROS_DO_KONG = {
        # <= 2.27: o corpo falha na validação; vira mensagem genérica + status.
        "postgrest_antigo": {
            "message": "JSON could not be generated",
            "code": 503,
            "hint": "Refer to full message for details",
            "details": 'b\'{"message":"name resolution failed"}\'',
        },
        # >= 2.28: o corpo valida (campos opcionais) e o status se perde.
        "postgrest_recente": {
            "message": "name resolution failed",
            "code": None,
            "hint": None,
            "details": None,
        },
    }

    @classmethod
    def _kong_error(cls, forma: str = "postgrest_recente"):
        from postgrest.exceptions import APIError

        return APIError(dict(cls.ERROS_DO_KONG[forma]))

    @pytest.mark.parametrize("forma", ["postgrest_antigo", "postgrest_recente"])
    def test_gateway_without_upstream_is_db_unavailable(self, forma):
        """
        Regressão (prod, 27/11/2026): com o serviço `rest` do Supabase fora do ar,
        o Kong responde 503 "name resolution failed". O runner deixava o
        APIError escapar, saía com 1 e o entrypoint abortava o container.

        A primeira correção só olhava o status HTTP e passou nos testes locais,
        mas na imagem (postgrest-py mais novo) o erro chega sem status — por isso
        as duas formas são cobertas aqui.
        """
        import db.migrate as migrate

        client = Mock()
        client.rpc.return_value.execute.side_effect = self._kong_error(forma)
        client.table.return_value.insert.return_value.execute.side_effect = self._kong_error(forma)

        backend = migrate.BackendPostgREST(client)
        with pytest.raises(migrate.BancoIndisponivel, match="gateway do Supabase"):
            backend.verificar()
        with pytest.raises(migrate.BancoIndisponivel):
            backend.executar("SELECT 1")
        with pytest.raises(migrate.BancoIndisponivel):
            backend.registrar("0001", "x", "abc")

    def test_kong_error_from_installed_postgrest_is_db_unavailable(self):
        """
        Monta o erro pelo caminho real da biblioteca instalada (validação do corpo
        do Kong), e não por dict escrito à mão — pega a próxima mudança de formato.
        """
        import httpx
        from postgrest import exceptions as pe
        from pydantic import ValidationError

        import db.migrate as migrate

        corpo = b'{"message":"name resolution failed"}'
        try:
            erro = pe.APIError(dict(pe.APIErrorFromJSON.model_validate_json(corpo)))
        except ValidationError:
            erro = pe.APIError(
                pe.generate_default_error_message(httpx.Response(503, content=corpo))
            )

        client = Mock()
        client.rpc.return_value.execute.side_effect = erro

        with pytest.raises(migrate.BancoIndisponivel):
            migrate.BackendPostgREST(client).verificar()

    def test_network_failure_is_db_unavailable(self):
        import httpx

        import db.migrate as migrate

        client = Mock()
        client.rpc.return_value.execute.side_effect = httpx.ConnectError("dns")

        with pytest.raises(migrate.BancoIndisponivel, match="ConnectError"):
            migrate.BackendPostgREST(client).verificar()

    def test_sql_error_stays_a_migration_failure(self):
        """Não pode virar 'banco fora': migration quebrada tem de abortar o arranque."""
        from postgrest.exceptions import APIError

        import db.migrate as migrate

        client = Mock()
        client.rpc.return_value.execute.side_effect = APIError(
            {"message": 'syntax error at or near "CRATE"', "code": "42601"}
        )

        with pytest.raises(APIError):
            migrate.BackendPostgREST(client).executar("CRATE TABLE x ()")

    def test_main_exits_2_when_gateway_has_no_upstream(self, monkeypatch):
        """O código de saída é o contrato com o entrypoint: 2 sobe a API degradada."""
        import db.migrate as migrate

        client = Mock()
        client.rpc.return_value.execute.side_effect = self._kong_error()
        monkeypatch.setattr(migrate, "criar_backend", lambda: migrate.BackendPostgREST(client))

        assert migrate.main(["up"]) == 2

    def test_tabela_de_controle_ausente_e_schema_virgem(self):
        """O caso legítimo de {}: o banco respondeu, a tabela é que não existe."""
        import db.migrate as migrate

        client = Mock()
        client.table.return_value.select.return_value.execute.side_effect = Exception(
            "{'message': 'Could not find the table oqg_schema_migrations', 'code': 'PGRST205'}"
        )

        assert migrate.BackendPostgREST(client).aplicadas() == {}

    def test_nome_fora_do_padrao_e_rejeitado(self, tmp_path, monkeypatch):
        import db.migrate as migrate

        (tmp_path / "sem_numero.sql").write_text("SELECT 1;")
        monkeypatch.setattr(migrate, "MIGRATIONS_DIR", Path(tmp_path))

        with pytest.raises(ValueError, match="fora do padrão"):
            migrate.carregar_migrations()

    def test_versao_duplicada_e_rejeitada(self, tmp_path, monkeypatch):
        import db.migrate as migrate

        (tmp_path / "0001_um.sql").write_text("SELECT 1;")
        (tmp_path / "0001_dois.sql").write_text("SELECT 2;")
        monkeypatch.setattr(migrate, "MIGRATIONS_DIR", Path(tmp_path))

        with pytest.raises(ValueError, match="duplicada"):
            migrate.carregar_migrations()

    def test_invariantes_do_pydantic_tambem_valem_no_banco(self):
        """As regras que tornam um bundle inválido irrepresentável precisam
        existir como CHECK: outra via de escrita não pode contorná-las."""
        sql = " ".join(m.sql for m in self._migrations()).lower()
        assert "evidence_metadata_nao_e_primaria" in sql
        assert "evidence_verificacao_exige_texto" in sql
        assert "refq_output_gerado_nao_e_gold" in sql
        assert "qgr_reprovacao_exige_motivo" in sql
