"""
Cliente Exordial, seleção de fonte de jurisprudência e integração no orquestrador.

Nenhum teste toca a rede: as respostas são interceptadas com `respx`, no formato
do OpenAPI `Exordial Public Jurisprudence API 0.1.0` verificado em 02/12/2026.
"""

from __future__ import annotations

import logging
import os
from unittest.mock import patch

import httpx
import pytest
import respx

from src.oral_question_generation.research.fonte_jurisprudencia import (
    EXORDIAL,
    JURISPRUDENCIAS_AI,
    NENHUMA,
    FonteJurisprudencia,
    OrcamentoEsgotadoError,
    OrcamentoExordial,
    aciona_reserva,
    fonte_principal,
    fonte_reserva,
)
from src.oral_question_generation.research.orchestrator import ResearchOrchestrator
from src.oral_question_generation.research.sources.exordial import (
    BASE,
    CONSULTA_INVALIDA,
    CREDENCIAL,
    INDISPONIVEL,
    LIMITE_TAXA,
    SEM_SALDO,
    ExordialClient,
    ExordialError,
    jurisprudencia_para_evidencia,
    palavras_de_conteudo,
)
from src.oral_question_generation.tools.exceptions import (
    SourceEmptyError,
    SourceUnavailableError,
)

pytestmark = pytest.mark.unit

CHAVE = "chave-de-teste-nao-real"
EMENTA = (
    "ADMINISTRATIVO. CONTRATAÇÃO DIRETA EMERGENCIAL. PRORROGAÇÃO DO CONTRATO. "
    "A contratação emergencial é limitada ao tempo necessário para superar a situação "
    "e não admite prorrogação sucessiva; a irregularidade não afasta o dever de pagar "
    "pelos serviços efetivamente prestados, sob pena de enriquecimento sem causa."
)


def _item(i: int = 1, ementa: str = EMENTA, numero: str | None = None, tribunal: str = "stj"):
    return {
        "id": 1000 + i,
        "tribunal_code": tribunal,
        "collection_key": "jurisprudencias",
        "tribunal": tribunal.upper(),
        "instancia": "Tribunal",
        "numero_numero": numero if numero is not None else f"REsp 1.234.{i:03d}/DF",
        "departamento_do_tribunal": "Primeira Turma",
        "nome_do_julgador": "Ministro Relator de Teste",
        "ementa": ementa,
        "data_publicacao": "2026-03-31T00:00:00",
        "first_seen_at": "2026-04-01T02:14:11+00:00",
        "last_seen_at": "2026-04-01T02:14:11+00:00",
        "additional_fields": [
            {
                "name": "classe",
                "display_name": "Classe",
                "value_type": "string",
                "value": "REsp",
                "description": None,
            }
        ],
    }


def _lista(*itens):
    return {
        "tribunal": {
            "code": "stj",
            "display_name": "STJ",
            "description": "STJ",
            "kind": "superior_court",
        },
        "items": list(itens),
        "page": 1,
        "page_size": 20,
        "has_more": False,
        "total_returned": len(itens),
        "more_results_available": False,
    }


def _cabecalhos_cobranca(creditos="0.15"):
    return {
        "X-Credits-Charged": creditos,
        "X-Credit-Cost-Per-Unit": "0.15",
        "X-Billable-Units": "1",
        "X-RateLimit-Limit": "60",
        "X-RateLimit-Remaining": "59",
        "X-RateLimit-Reset": "1796240000",
    }


def _cliente(tmp_path, **kw) -> ExordialClient:
    cliente = ExordialClient(
        token=CHAVE, cache_dir=tmp_path, usar_cache=kw.pop("cache", False), **kw
    )
    cliente._esperar = _sem_espera  # type: ignore[method-assign]
    return cliente


async def _sem_espera(_segundos: float) -> None:
    return None


class TestCliente:
    @respx.mock
    async def test_catalogo_e_publico_e_vai_para_o_cache(self, tmp_path):
        rota = respx.get(f"{BASE}/tribunals").mock(
            return_value=httpx.Response(200, json={"items": [{"code": "stj"}, {"code": "STF"}]})
        )
        cliente = _cliente(tmp_path, cache=True)

        assert await cliente.codigos_habilitados() == {"stj", "stf"}
        assert await cliente.codigos_habilitados() == {"stj", "stf"}
        assert rota.call_count == 1
        assert "authorization" not in {k.lower() for k in rota.calls[0].request.headers}
        assert cliente.chamadas_faturaveis == 0
        await cliente.fechar()

    @respx.mock
    async def test_busca_autentica_e_converte_itens(self, tmp_path):
        rota = respx.get(f"{BASE}/tribunals/stj/jurisprudencias").mock(
            return_value=httpx.Response(
                200, json=_lista(*[_item(i) for i in range(20)]), headers=_cabecalhos_cobranca()
            )
        )
        cliente = _cliente(tmp_path)

        itens = await cliente.buscar_decisoes(
            "contratação emergencial prorrogação contrato",
            tribunal="STJ",
            limite=10,
            discipline="Direito Administrativo",
        )

        requisicao = rota.calls[0].request
        assert requisicao.headers["authorization"] == f"Bearer {CHAVE}"
        assert requisicao.url.params["q"] == "contratação emergencial prorrogação contrato"
        assert "page" not in requisicao.url.params
        assert len(itens) == 10
        item = itens[0]
        assert item.source_type == "judgment" and item.authority_level == "secondary"
        assert item.verification_status == "retrieved" and item.official_url is None
        assert item.evidence_id == "EXORDIAL:STJ:REsp 1.234.000/DF"
        assert item.metadata["exordial_id"] == 1000
        assert item.metadata["content_scope"] == "ementa_listagem"
        assert "não é inteiro teor" in item.metadata["rotulo"]
        assert item.metadata["additional_fields"] == {"classe": "REsp"}
        assert cliente.chamadas_faturaveis == 1
        assert cliente.consumo.creditos_cobrados == 0.15
        await cliente.fechar()

    @respx.mock
    async def test_busca_vazia_e_fato_nao_falha(self, tmp_path):
        respx.get(f"{BASE}/tribunals/stj/jurisprudencias").mock(
            return_value=httpx.Response(200, json=_lista())
        )
        cliente = _cliente(tmp_path)
        with pytest.raises(SourceEmptyError):
            await cliente.buscar_decisoes("tema sem nenhum resultado conhecido", tribunal="stj")
        await cliente.fechar()

    @respx.mock
    async def test_detalhe_pelo_id_traz_ementa_integral(self, tmp_path):
        integral = {**_item(1), "dedupe_key": "stj:tribunal:x:2026-03-31"}
        rota = respx.get(f"{BASE}/tribunals/stj/jurisprudencias/1001").mock(
            return_value=httpx.Response(200, json=integral)
        )
        cliente = _cliente(tmp_path)

        item = await cliente.consultar_decisao(1001, tribunal="stj")

        assert rota.call_count == 1
        assert item.metadata["content_scope"] == "ementa_integral"
        assert item.metadata["dedupe_key"] == "stj:tribunal:x:2026-03-31"
        await cliente.fechar()

    @respx.mock
    async def test_detalhe_por_numero_de_processo_usa_a_busca(self, tmp_path):
        rota = respx.get(f"{BASE}/tribunals/stj/jurisprudencias").mock(
            return_value=httpx.Response(200, json=_lista(_item(1)))
        )
        cliente = _cliente(tmp_path)

        item = await cliente.consultar_decisao("REsp 1.234.001/DF", tribunal="stj")

        assert rota.calls[0].request.url.params["process_number"] == "REsp 1.234.001/DF"
        assert item.process_number == "REsp 1.234.001/DF"
        await cliente.fechar()

    @pytest.mark.parametrize(
        ("status", "motivo"),
        [(401, CREDENCIAL), (402, SEM_SALDO), (422, CONSULTA_INVALIDA), (429, LIMITE_TAXA)],
    )
    @respx.mock
    async def test_erros_classificados_sem_retry(self, tmp_path, status, motivo):
        rota = respx.get(f"{BASE}/tribunals/stj/jurisprudencias").mock(
            return_value=httpx.Response(status, json={"detail": "mensagem da API"})
        )
        cliente = _cliente(tmp_path)

        with pytest.raises(ExordialError) as erro:
            await cliente.buscar_decisoes("consulta com tres palavras", tribunal="stj")

        assert erro.value.motivo == motivo and erro.value.status == status
        assert rota.call_count == 1  # 4xx não é repetido
        assert cliente.chamadas_faturaveis == 0
        await cliente.fechar()

    @respx.mock
    async def test_429_informa_quando_o_limite_reinicia(self, tmp_path):
        respx.get(f"{BASE}/tribunals/stj/jurisprudencias").mock(
            return_value=httpx.Response(
                429, json={"detail": "x"}, headers={"X-RateLimit-Reset": "1796240000"}
            )
        )
        cliente = _cliente(tmp_path)
        with pytest.raises(ExordialError, match="reinicia em 1796240000"):
            await cliente.buscar_decisoes("consulta com tres palavras", tribunal="stj")
        await cliente.fechar()

    @respx.mock
    async def test_503_e_timeout_repetem_uma_vez_e_ficam_indisponiveis(self, tmp_path):
        rota = respx.get(f"{BASE}/tribunals/stj/jurisprudencias").mock(
            side_effect=[httpx.Response(503, json={"detail": "fora"}), httpx.ReadTimeout("t")]
        )
        cliente = _cliente(tmp_path)

        with pytest.raises(ExordialError) as erro:
            await cliente.buscar_decisoes("consulta com tres palavras", tribunal="stj")

        assert erro.value.motivo == INDISPONIVEL
        assert rota.call_count == 2
        await cliente.fechar()

    async def test_consulta_curta_e_recusada_sem_ir_a_rede(self, tmp_path):
        cliente = _cliente(tmp_path)
        with respx.mock(assert_all_called=False) as mock:
            rota = mock.get(f"{BASE}/tribunals/stj/jurisprudencias")
            with pytest.raises(ExordialError) as erro:
                await cliente.buscar_decisoes('"improbidade" dolo', tribunal="stj")
        assert erro.value.motivo == CONSULTA_INVALIDA
        assert not rota.called
        await cliente.fechar()

    async def test_sem_chave_e_credencial(self, tmp_path):
        cliente = ExordialClient(token="", cache_dir=tmp_path)
        assert cliente.configurado is False
        with pytest.raises(ExordialError) as erro:
            await cliente.buscar_decisoes("consulta com tres palavras", tribunal="stj")
        assert erro.value.motivo == CREDENCIAL and "EXORDIAL_API_KEY" in erro.value.detail
        await cliente.fechar()

    @respx.mock
    async def test_cache_evita_segunda_cobranca(self, tmp_path):
        rota = respx.get(f"{BASE}/tribunals/stj/jurisprudencias").mock(
            return_value=httpx.Response(200, json=_lista(_item(1)))
        )
        cliente = _cliente(tmp_path, cache=True)
        await cliente.buscar_decisoes("contratação emergencial prorrogação", tribunal="stj")
        await cliente.buscar_decisoes("Contratação  emergencial prorrogação", tribunal="stj")

        assert rota.call_count == 1 and cliente.chamadas_faturaveis == 1
        await cliente.fechar()

    @respx.mock
    async def test_chave_nunca_aparece_em_log_nem_em_erro(self, tmp_path, caplog):
        respx.get(f"{BASE}/tribunals/stj/jurisprudencias").mock(
            return_value=httpx.Response(401, json={"detail": "Missing or invalid API key."})
        )
        cliente = _cliente(tmp_path)
        with caplog.at_level(logging.DEBUG), pytest.raises(ExordialError) as erro:
            await cliente.buscar_decisoes("consulta com tres palavras", tribunal="stj")
        assert CHAVE not in str(erro.value) and CHAVE not in caplog.text
        await cliente.fechar()

    def test_item_sem_numero_nem_ementa(self):
        item = jurisprudencia_para_evidencia(
            {**_item(1, ementa="", numero=""), "id": 77}, tribunal="stf"
        )
        assert item.verification_status == "discovered"
        assert item.evidence_id == "EXORDIAL:STJ:77"
        assert item.process_number is None

    def test_contagem_de_palavras_ignora_operadores(self):
        assert palavras_de_conteudo('"dano moral" OR atraso') == 3
        assert palavras_de_conteudo("dolo OR culpa") == 2


class FonteControlada:
    """Cliente dublê com a interface comum."""

    def __init__(self, nome, resultado=None, erro=None, configurado=True, cobra=False):
        self.nome = nome
        self.resultado = resultado or []
        self.erro = erro
        self.configurado = configurado
        self.cobra = cobra
        self.chamadas_rede = 0
        self.chamadas_faturaveis = 0
        self.chamadas: list[tuple[str, tuple, dict]] = []

    async def buscar_decisoes(self, consulta, **kw):
        self.chamadas.append(("busca", (consulta,), kw))
        self.chamadas_rede += 1
        if self.erro:
            raise self.erro
        if self.cobra:
            self.chamadas_faturaveis += 1
        if not self.resultado:
            raise SourceEmptyError(self.nome, consulta)
        return self.resultado

    async def consultar_decisao(self, identificador, **kw):
        self.chamadas.append(("detalhe", (identificador,), kw))
        if self.cobra:
            self.chamadas_faturaveis += 1
        return self.resultado[0]

    async def fechar(self):
        return None


def _evidencia(fonte="exordial", i=1):
    if fonte == "exordial":
        return jurisprudencia_para_evidencia(_item(i), tribunal="stj")
    from src.oral_question_generation.research.sources.jurisprudencias_ai import (
        decisao_para_evidencia,
    )

    return decisao_para_evidencia(
        {"process_number": f"REsp {i}", "summary": EMENTA, "url": "https://x"}, tribunal="stj"
    )


class TestSelecaoDeFonte:
    def test_padrao_e_jurisprudencias_ai_sem_reserva(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JURISPRUDENCIA_FONTE_PRINCIPAL", None)
            os.environ.pop("JURISPRUDENCIA_FONTE_RESERVA", None)
            assert fonte_principal() == JURISPRUDENCIAS_AI
            assert fonte_reserva() == NENHUMA

    def test_valor_desconhecido_cai_no_padrao_e_reserva_igual_e_ignorada(self):
        with patch.dict(
            os.environ,
            {
                "JURISPRUDENCIA_FONTE_PRINCIPAL": "outra",
                "JURISPRUDENCIA_FONTE_RESERVA": "jurisprudencias-ai",
            },
        ):
            assert fonte_principal() == JURISPRUDENCIAS_AI
            assert fonte_reserva() == NENHUMA
        with patch.dict(
            os.environ,
            {
                "JURISPRUDENCIA_FONTE_PRINCIPAL": "Exordial",
                "JURISPRUDENCIA_FONTE_RESERVA": "jurisprudencias.ai",
            },
        ):
            assert fonte_principal() == EXORDIAL
            assert fonte_reserva() == JURISPRUDENCIAS_AI

    def test_quais_falhas_acionam_a_reserva(self):
        assert aciona_reserva(ExordialError("q", "x", motivo=INDISPONIVEL))
        assert aciona_reserva(ExordialError("q", "x", motivo=SEM_SALDO))
        assert aciona_reserva(ExordialError("q", "x", motivo=LIMITE_TAXA))
        assert not aciona_reserva(ExordialError("q", "x", motivo=CONSULTA_INVALIDA))
        assert not aciona_reserva(OrcamentoEsgotadoError("q", 3))
        assert not aciona_reserva(SourceEmptyError("Exordial", "q"))

    async def test_reserva_acionada_por_indisponibilidade(self):
        principal = FonteControlada("Exordial", erro=ExordialError("q", "402", motivo=SEM_SALDO))
        reserva = FonteControlada("jurisprudencias.ai", resultado=[_evidencia("jurisai")])
        fonte = FonteJurisprudencia(
            principal, reserva, nome_principal=EXORDIAL, nome_reserva=JURISPRUDENCIAS_AI
        )

        itens = await fonte.buscar_decisoes("consulta com tres palavras", tribunal="stj")

        assert itens and fonte.ultima_fonte == JURISPRUDENCIAS_AI
        auditoria = fonte.auditoria()
        assert auditoria["reserva_acionada"] is True
        assert auditoria["eventos"][-1]["motivo_reserva"] == SEM_SALDO
        assert fonte.nome_exibicao == "jurisprudencias.ai"

    async def test_vazio_nao_aciona_a_reserva(self):
        principal = FonteControlada("Exordial", resultado=[])
        reserva = FonteControlada("jurisprudencias.ai", resultado=[_evidencia("jurisai")])
        fonte = FonteJurisprudencia(
            principal, reserva, nome_principal=EXORDIAL, nome_reserva=JURISPRUDENCIAS_AI
        )

        with pytest.raises(SourceEmptyError):
            await fonte.buscar_decisoes("consulta com tres palavras", tribunal="stj")
        assert reserva.chamadas == []
        assert fonte.auditoria()["eventos"][0]["status"] == "vazio"

    async def test_consulta_invalida_nao_aciona_a_reserva(self):
        principal = FonteControlada(
            "Exordial", erro=ExordialError("q", "422", motivo=CONSULTA_INVALIDA)
        )
        reserva = FonteControlada("jurisprudencias.ai", resultado=[_evidencia("jurisai")])
        fonte = FonteJurisprudencia(
            principal, reserva, nome_principal=EXORDIAL, nome_reserva=JURISPRUDENCIAS_AI
        )
        with pytest.raises(ExordialError):
            await fonte.buscar_decisoes("dano moral", tribunal="stj")
        assert reserva.chamadas == []

    async def test_detalhe_nunca_vai_para_a_reserva(self):
        principal = FonteControlada("Exordial", erro=ExordialError("q", "x", motivo=INDISPONIVEL))
        reserva = FonteControlada("jurisprudencias.ai", resultado=[_evidencia("jurisai")])
        fonte = FonteJurisprudencia(
            principal, reserva, nome_principal=EXORDIAL, nome_reserva=JURISPRUDENCIAS_AI
        )

        async def detalhe_falha(identificador, **kw):
            raise ExordialError(str(identificador), "fora", motivo=INDISPONIVEL)

        principal.consultar_decisao = detalhe_falha  # type: ignore[method-assign]
        with pytest.raises(ExordialError):
            await fonte.consultar_decisao(1001, tribunal="stj")
        assert reserva.chamadas == []

    async def test_orcamento_conta_so_o_cobrado_e_para_no_teto(self):
        principal = FonteControlada("Exordial", resultado=[_evidencia()], cobra=True)
        fonte = FonteJurisprudencia(
            principal,
            nome_principal=EXORDIAL,
            nome_reserva=NENHUMA,
            orcamento=OrcamentoExordial(teto=2),
        )

        await fonte.buscar_decisoes("consulta com tres palavras", tribunal="stj")
        await fonte.consultar_decisao(1001, tribunal="stj")
        with pytest.raises(OrcamentoEsgotadoError):
            await fonte.buscar_decisoes("outra consulta com palavras", tribunal="stj")

        assert fonte.orcamento.usadas == 2
        assert len(principal.chamadas) == 2  # a terceira nem saiu

    async def test_chamada_nao_cobrada_devolve_o_orcamento(self):
        principal = FonteControlada("Exordial", resultado=[_evidencia()], cobra=False)
        fonte = FonteJurisprudencia(
            principal,
            nome_principal=EXORDIAL,
            nome_reserva=NENHUMA,
            orcamento=OrcamentoExordial(teto=1),
        )
        for _ in range(3):  # cache: não cobra, não consome orçamento
            await fonte.buscar_decisoes("consulta com tres palavras", tribunal="stj")
        assert fonte.orcamento.usadas == 0

    async def test_principal_sem_chave_com_reserva_configurada(self):
        principal = FonteControlada("Exordial", configurado=False)
        reserva = FonteControlada("jurisprudencias.ai", resultado=[_evidencia("jurisai")])
        fonte = FonteJurisprudencia(
            principal, reserva, nome_principal=EXORDIAL, nome_reserva=JURISPRUDENCIAS_AI
        )
        assert fonte.configurado is True
        assert await fonte.buscar_decisoes("consulta com tres palavras", tribunal="stj")
        assert fonte.ultima_fonte == JURISPRUDENCIAS_AI


class _OficialFalsa:
    """STJ Dados Abertos, Senado e DataJud dublês."""

    configurado = False
    chamadas_rede = 0

    def __init__(self):
        self.consultas = []

    async def buscar_acordaos(self, *a, **k):
        self.consultas.append(("acordaos", a, k))
        raise SourceEmptyError("STJ Dados Abertos", "x")

    async def buscar_normas(self, *a, **k):
        raise SourceEmptyError("Senado Legis", "x")

    async def consultar_inteiro_teor(self, item, **k):
        self.consultas.append(("inteiro_teor", (item.process_number,), k))
        raise SourceEmptyError("STJ Dados Abertos", item.process_number or "")

    async def fechar(self):
        return None


def _orquestrador(fonte):
    oficial = _OficialFalsa()
    return (
        ResearchOrchestrator(
            stj=oficial,
            senado=_OficialFalsa(),
            datajud=_OficialFalsa(),
            jurisprudencias=fonte,
        ),
        oficial,
    )


class TestOrquestradorComExordial:
    async def test_nao_detalha_porque_a_listagem_ja_traz_a_ementa(self):
        candidatos = [_evidencia(i=i) for i in range(1, 11)]
        principal = FonteControlada("Exordial", resultado=candidatos, cobra=True)
        fonte = FonteJurisprudencia(principal, nome_principal=EXORDIAL, nome_reserva=NENHUMA)
        orq, oficial = _orquestrador(fonte)

        rel = await orq.pesquisar(
            "contratação emergencial",
            discipline="Direito Administrativo",
            consulta_jurisprudencia="contratação direta emergencial prorrogação contrato",
        )

        detalhes = [c for c in principal.chamadas if c[0] == "detalhe"]
        assert detalhes == []  # o detalhe repetiria a ementa por mais um crédito
        exordial = [i for i in rel.jurisprudencia if i.metadata.get("fonte") == "exordial"]
        assert 1 <= len(exordial) <= ResearchOrchestrator.MAX_JULGADOS
        assert all("papel_no_bundle" not in i.metadata for i in rel.jurisprudencia)
        assert fonte.orcamento.usadas == 1  # só a busca
        assert rel.jurisprudencia_fonte["fonte_que_respondeu"] == EXORDIAL
        assert "Exordial" in rel.fontes_consultadas
        # Cada julgado do STJ: tenta o inteiro teor oficial pelo número do
        # processo; depois o dump do STJ Dados Abertos é consultado também.
        chamadas = [c[0] for c in oficial.consultas]
        assert chamadas.count("inteiro_teor") == len(exordial)
        assert chamadas[-1] == "acordaos"

    async def test_flag_no_legado_mantem_jurisprudencias_ai(self):
        principal = FonteControlada("jurisprudencias.ai", resultado=[_evidencia("jurisai")])
        fonte = FonteJurisprudencia(
            principal, nome_principal=JURISPRUDENCIAS_AI, nome_reserva=NENHUMA
        )
        orq, _ = _orquestrador(fonte)

        rel = await orq.pesquisar(
            "contratação emergencial",
            discipline="Direito Administrativo",
            consulta_jurisprudencia="contratação direta emergencial prorrogação contrato",
        )

        assert "jurisprudencias.ai" in rel.fontes_consultadas
        assert rel.jurisprudencia_fonte["fonte_principal"] == JURISPRUDENCIAS_AI
        assert fonte.orcamento.usadas == 0

    async def test_exordial_fora_nao_derruba_a_pesquisa(self):
        principal = FonteControlada("Exordial", erro=ExordialError("q", "503", motivo=INDISPONIVEL))
        fonte = FonteJurisprudencia(principal, nome_principal=EXORDIAL, nome_reserva=NENHUMA)
        orq, _ = _orquestrador(fonte)

        rel = await orq.pesquisar(
            "contratação emergencial",
            discipline="Direito Administrativo",
            consulta_jurisprudencia="contratação direta emergencial prorrogação contrato",
        )

        assert "Exordial" in rel.fontes_com_falha
        assert rel.jurisprudencias_ai_tentativas[-1]["status"] == "falha_fonte"
        assert rel.jurisprudencia == []

    async def test_reserva_entra_quando_exordial_esta_sem_saldo(self):
        principal = FonteControlada("Exordial", erro=ExordialError("q", "402", motivo=SEM_SALDO))
        reserva = FonteControlada("jurisprudencias.ai", resultado=[_evidencia("jurisai")])
        fonte = FonteJurisprudencia(
            principal, reserva, nome_principal=EXORDIAL, nome_reserva=JURISPRUDENCIAS_AI
        )
        orq, _ = _orquestrador(fonte)

        rel = await orq.pesquisar(
            "contratação emergencial",
            discipline="Direito Administrativo",
            consulta_jurisprudencia="contratação direta emergencial prorrogação contrato",
        )

        assert (
            rel.jurisprudencia and rel.jurisprudencia[0].metadata["fonte"] == "jurisprudencias_ai"
        )
        assert rel.jurisprudencia_fonte["reserva_acionada"] is True


def test_modulos_compartilhados_nao_importam_crewai():
    import importlib.util
    import sys
    import types

    raiz = "src/oral_question_generation"
    for nome in list(sys.modules):
        if nome.startswith("_copia"):
            del sys.modules[nome]
    pacote = types.ModuleType("_copia")
    pacote.__path__ = []
    sys.modules["_copia"] = pacote
    for sub in ("models", "tools", "research", "research.sources"):
        modulo = types.ModuleType(f"_copia.{sub}")
        modulo.__path__ = []
        sys.modules[f"_copia.{sub}"] = modulo

    def carregar(nome, caminho):
        spec = importlib.util.spec_from_file_location(nome, caminho)
        modulo = importlib.util.module_from_spec(spec)
        sys.modules[nome] = modulo
        spec.loader.exec_module(modulo)

    antes = {n for n in sys.modules if n.startswith("crewai")}
    carregar("_copia.models.evidence", f"{raiz}/models/evidence.py")
    carregar("_copia.tools.exceptions", f"{raiz}/tools/exceptions.py")
    carregar("_copia.research.sources.base", f"{raiz}/research/sources/base.py")
    carregar("_copia.research.sources.exordial", f"{raiz}/research/sources/exordial.py")
    carregar(
        "_copia.research.sources.jurisprudencias_ai",
        f"{raiz}/research/sources/jurisprudencias_ai.py",
    )
    carregar("_copia.research.fonte_jurisprudencia", f"{raiz}/research/fonte_jurisprudencia.py")
    depois = {n for n in sys.modules if n.startswith("crewai")}
    assert depois == antes


def test_indisponibilidade_e_subtipo_conhecido():
    assert issubclass(ExordialError, SourceUnavailableError)
    assert issubclass(OrcamentoEsgotadoError, SourceUnavailableError)


class TestCatalogo:
    async def test_tribunal_fora_do_catalogo_nao_gasta_credito(self):
        class ExordialComCatalogo(FonteControlada):
            async def codigos_habilitados(self):
                return {"stj", "stf", "tst"}

        principal = ExordialComCatalogo("Exordial", resultado=[_evidencia()], cobra=True)
        fonte = FonteJurisprudencia(principal, nome_principal=EXORDIAL, nome_reserva=NENHUMA)

        with pytest.raises(ExordialError) as erro:
            await fonte.buscar_decisoes("consulta com tres palavras", tribunal="trf3")

        assert erro.value.motivo == "tribunal_fora_do_catalogo"
        assert principal.chamadas == [] and fonte.orcamento.usadas == 0

    async def test_tribunal_fora_do_catalogo_aciona_a_reserva(self):
        class ExordialComCatalogo(FonteControlada):
            async def codigos_habilitados(self):
                return {"stj"}

        principal = ExordialComCatalogo("Exordial", resultado=[_evidencia()], cobra=True)
        reserva = FonteControlada("jurisprudencias.ai", resultado=[_evidencia("jurisai")])
        fonte = FonteJurisprudencia(
            principal, reserva, nome_principal=EXORDIAL, nome_reserva=JURISPRUDENCIAS_AI
        )

        assert await fonte.buscar_decisoes("consulta com tres palavras", tribunal="tjmt")
        assert fonte.ultima_fonte == JURISPRUDENCIAS_AI

    async def test_catalogo_ilegivel_nao_bloqueia_a_busca(self):
        class ExordialSemCatalogo(FonteControlada):
            async def codigos_habilitados(self):
                raise ExordialError("tribunais", "fora", motivo=INDISPONIVEL)

        principal = ExordialSemCatalogo("Exordial", resultado=[_evidencia()], cobra=True)
        fonte = FonteJurisprudencia(principal, nome_principal=EXORDIAL, nome_reserva=NENHUMA)

        assert await fonte.buscar_decisoes("consulta com tres palavras", tribunal="stj")


@respx.mock
async def test_preparador_com_exordial_ligada_rotula_bundle_e_relaciona_evidencias(tmp_path):
    """Passo 2 inteiro com a Exordial como principal, sem rede."""
    from src.oral_question_generation.context_preparer import (
        _rotulo_fonte_juris,
        _source_evidence_ids,
    )

    respx.get(f"{BASE}/tribunals").mock(
        return_value=httpx.Response(200, json={"items": [{"code": "stj"}, {"code": "stf"}]})
    )
    respx.get(f"{BASE}/tribunals/stj/jurisprudencias").mock(
        return_value=httpx.Response(200, json=_lista(_item(1)), headers=_cabecalhos_cobranca())
    )
    detalhe = respx.get(f"{BASE}/tribunals/stj/jurisprudencias/1001").mock(
        return_value=httpx.Response(200, json=_item(1), headers=_cabecalhos_cobranca())
    )
    cliente = ExordialClient(token=CHAVE, cache_dir=tmp_path, usar_cache=False)
    fonte = FonteJurisprudencia(cliente, nome_principal=EXORDIAL, nome_reserva=NENHUMA)
    orq, _ = _orquestrador(fonte)

    rel = await orq.pesquisar(
        "contratação emergencial",
        discipline="Direito Administrativo",
        consulta_jurisprudencia="contratação direta emergencial prorrogação contrato",
    )
    await cliente.fechar()

    assert _rotulo_fonte_juris(rel) == "exordial"
    assert _source_evidence_ids("Exordial", rel.itens) == [rel.jurisprudencia[0].evidence_id]
    assert not detalhe.called
    assert rel.jurisprudencia_fonte["exordial_chamadas_faturaveis"] == 1
    assert rel.jurisprudencia_fonte["exordial_creditos_cobrados"] == pytest.approx(0.15)
    # A listagem já traz a ementa completa — a mesma que o detalhe devolveria.
    assert rel.jurisprudencia[0].metadata["content_scope"] == "ementa_listagem"
