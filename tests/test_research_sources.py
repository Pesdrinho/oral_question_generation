"""
Testes de contrato das fontes oficiais.

Nenhum toca a rede: as respostas são interceptadas com `respx`, e a fixture do
STJ é uma amostra real do portal com os textos truncados.

O que estes testes protegem, além do caminho feliz, é a mesma regra da Fase 1 —
**falha nunca vira conteúdo**. Cada cliente precisa distinguir indisponível,
timeout e vazio, e nenhum pode devolver material inventado.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import httpx
import pytest
import respx

from src.oral_question_generation.models.evidence import EvidenceItem
from src.oral_question_generation.research.sources.base import CircuitBreaker, FonteOficial
from src.oral_question_generation.research.sources.datajud import DataJudClient
from src.oral_question_generation.research.sources.jurisprudencias_ai import (
    BASE as JURIS_BASE,
)
from src.oral_question_generation.research.sources.jurisprudencias_ai import (
    JurisprudenciasAIClient,
)
from src.oral_question_generation.research.sources.lexml import LexMLClient
from src.oral_question_generation.research.sources.stj_open_data import (
    BASE_CKAN,
    STJOpenDataClient,
    espelho_para_evidencia,
)
from src.oral_question_generation.tools.exceptions import (
    SourceEmptyError,
    SourceTimeoutError,
    SourceUnavailableError,
)

FIXTURES = Path(__file__).parent / "fixtures"
ESPELHOS = json.loads((FIXTURES / "stj_espelhos_amostra.json").read_text(encoding="utf-8"))

URL_DUMP = "https://dadosabertos.web.stj.jus.br/dataset/x/resource/y/download/20220531.json"


def _pacote_stj() -> dict:
    return {
        "result": {
            "resources": [
                {"format": "JSON", "name": "20220531.json", "url": URL_DUMP},
                {"format": "CSV", "name": "dicionario.csv", "url": "https://exemplo/x.csv"},
            ]
        }
    }


@pytest.fixture
def cliente_stj(tmp_path):
    return STJOpenDataClient(cache_dir=tmp_path / "cache")


@pytest.mark.unit
class TestCircuitBreaker:
    def test_abre_apos_falhas_consecutivas(self):
        cb = CircuitBreaker(falhas_para_abrir=3, janela_segundos=60)
        for _ in range(2):
            cb.registrar_falha()
        assert cb.aberto is False

        cb.registrar_falha()
        assert cb.aberto is True
        assert cb.segundos_restantes > 0

    def test_sucesso_zera_a_contagem(self):
        cb = CircuitBreaker(falhas_para_abrir=3)
        cb.registrar_falha()
        cb.registrar_falha()
        cb.registrar_sucesso()
        cb.registrar_falha()
        assert cb.aberto is False, "sucesso deveria ter zerado as falhas anteriores"


@pytest.mark.unit
class TestFonteOficialBase:
    @respx.mock
    async def test_retry_em_erro_5xx(self, tmp_path):
        rota = respx.get("https://exemplo.test/x").mock(
            side_effect=[
                httpx.Response(503),
                httpx.Response(503),
                httpx.Response(200, json={"ok": True}),
            ]
        )
        fonte = FonteOficial(cache_dir=tmp_path)
        fonte.tentativas = 3

        resultado = await fonte.obter_json("https://exemplo.test/x", descricao="teste")

        assert resultado == {"ok": True}
        assert rota.call_count == 3
        await fonte.fechar()

    @respx.mock
    async def test_erro_4xx_nao_faz_retry(self, tmp_path):
        """404 não melhora com insistência."""
        rota = respx.get("https://exemplo.test/x").mock(return_value=httpx.Response(404))
        fonte = FonteOficial(cache_dir=tmp_path)

        with pytest.raises(SourceUnavailableError, match="HTTP 404"):
            await fonte.obter_json("https://exemplo.test/x", descricao="teste")

        assert rota.call_count == 1
        await fonte.fechar()

    @respx.mock
    async def test_timeout_vira_erro_tipado(self, tmp_path):
        respx.get("https://exemplo.test/x").mock(side_effect=httpx.ConnectTimeout("estourou"))
        fonte = FonteOficial(cache_dir=tmp_path)
        fonte.tentativas = 1

        with pytest.raises(SourceTimeoutError):
            await fonte.obter_json("https://exemplo.test/x", descricao="teste")
        await fonte.fechar()

    @respx.mock
    async def test_circuito_aberto_impede_nova_chamada(self, tmp_path):
        rota = respx.get("https://exemplo.test/x").mock(return_value=httpx.Response(404))
        fonte = FonteOficial(cache_dir=tmp_path)

        for _ in range(3):
            with pytest.raises(SourceUnavailableError):
                await fonte.obter_json("https://exemplo.test/x", descricao="teste")

        chamadas_antes = rota.call_count
        with pytest.raises(SourceUnavailableError, match="circuito aberto"):
            await fonte.obter_json("https://exemplo.test/x", descricao="teste")

        assert rota.call_count == chamadas_antes, "circuito aberto ainda chamou a rede"
        await fonte.fechar()

    @respx.mock
    async def test_resposta_nao_json_vira_indisponibilidade(self, tmp_path):
        respx.get("https://exemplo.test/x").mock(
            return_value=httpx.Response(200, text="<html>não é json</html>")
        )
        fonte = FonteOficial(cache_dir=tmp_path)

        with pytest.raises(SourceUnavailableError, match="não é JSON"):
            await fonte.obter_json("https://exemplo.test/x", descricao="teste")
        await fonte.fechar()

    def test_cache_grava_e_le(self, tmp_path):
        fonte = FonteOficial(cache_dir=tmp_path)
        assert fonte.ler_cache("chave") is None

        fonte.gravar_cache("chave", {"a": 1})
        assert fonte.ler_cache("chave") == {"a": 1}

    def test_cache_desligado_nao_persiste(self, tmp_path):
        fonte = FonteOficial(cache_dir=tmp_path, usar_cache=False)
        fonte.gravar_cache("chave", {"a": 1})
        assert fonte.ler_cache("chave") is None


@pytest.mark.unit
class TestSTJOpenData:
    @respx.mock
    async def test_busca_encontra_acordaos(self, cliente_stj):
        respx.get(f"{BASE_CKAN}/package_show").mock(
            return_value=httpx.Response(200, json=_pacote_stj())
        )
        respx.get(URL_DUMP).mock(return_value=httpx.Response(200, json=ESPELHOS))

        itens = await cliente_stj.buscar_acordaos(
            "suspensão segurança liminar", discipline="Direito Administrativo"
        )

        assert itens
        assert all(isinstance(i, EvidenceItem) for i in itens)
        await cliente_stj.fechar()

    @respx.mock
    async def test_sem_correspondencia_levanta_vazio(self, cliente_stj):
        """Vazio é fato apurado, não falha — e não vira conteúdo inventado."""
        respx.get(f"{BASE_CKAN}/package_show").mock(
            return_value=httpx.Response(200, json=_pacote_stj())
        )
        respx.get(URL_DUMP).mock(return_value=httpx.Response(200, json=ESPELHOS))

        with pytest.raises(SourceEmptyError):
            await cliente_stj.buscar_acordaos("termo absolutamente inexistente xyzzy")
        await cliente_stj.fechar()

    @respx.mock
    async def test_fonte_fora_do_ar(self, cliente_stj):
        respx.get(f"{BASE_CKAN}/package_show").mock(return_value=httpx.Response(500))
        cliente_stj.tentativas = 1

        with pytest.raises(SourceUnavailableError):
            await cliente_stj.buscar_acordaos("qualquer coisa")
        await cliente_stj.fechar()

    async def test_orgao_desconhecido_e_rejeitado(self, cliente_stj):
        with pytest.raises(ValueError, match="órgão julgador desconhecido"):
            await cliente_stj.buscar_acordaos("x", orgao="TURMA INEXISTENTE")
        await cliente_stj.fechar()

    def test_espelho_vira_fonte_primaria_verificada(self):
        """É o que torna EVIDENCE_POLICY=strict alcançável."""
        item = espelho_para_evidencia(ESPELHOS[0], "Direito Administrativo")

        assert item.authority_level == "official_primary"
        assert item.verification_status == "content_verified"
        assert item.e_fonte_primaria_verificada is True

    def test_espelho_preserva_rastreabilidade(self):
        item = espelho_para_evidencia(ESPELHOS[0])

        assert item.tribunal == "STJ"
        assert item.process_number
        assert item.rapporteur
        assert item.judging_body
        assert item.decision_date is not None
        assert item.sha256

    def test_texto_reune_ementa_tese_e_decisao(self):
        item = espelho_para_evidencia(ESPELHOS[0])
        assert "EMENTA:" in item.full_text
        assert "DECISÃO:" in item.full_text

    def test_espelho_sem_texto_fica_em_descoberta(self):
        vazio = {**ESPELHOS[0], "ementa": "", "decisao": "", "teseJuridica": ""}
        item = espelho_para_evidencia(vazio)
        assert item.verification_status == "discovered"


@pytest.mark.unit
class TestSTJIntegras:
    @staticmethod
    def _descoberta() -> EvidenceItem:
        return EvidenceItem(
            evidence_id="JURISAI:STJ:202503902031",
            source_type="judgment",
            authority_level="secondary",
            verification_status="retrieved",
            title="AgInt no REsp 2240213 / SP",
            full_text="ementa",
            official_url=(
                "https://processo.stj.jus.br/processo/pesquisa/?num_registro=202503902031"
            ),
            tribunal="STJ",
            process_number="AgInt no REsp 2240213 / SP",
            publication_date="2026-06-29",
            rapporteur="Ministra REGINA HELENA COSTA",
            metadata={"process_type": "AgInt no REsp"},
        )

    @staticmethod
    def _pacote_integras(url_meta: str, url_zip: str) -> dict:
        return {
            "result": {
                "resources": [
                    {"name": "metadados20260629", "format": "JSON", "url": url_meta},
                    {"name": "20260629.zip", "format": "ZIP", "url": url_zip},
                ]
            }
        }

    @respx.mock
    async def test_integra_e_recuperada_pela_identidade_exata(self, tmp_path):
        url_meta = "https://stj.test/metadados20260629.json"
        url_zip = "https://stj.test/textos20260629.zip"
        metadado = {
            "SeqDocumento": 396697371,
            "dataPublicacao": "2026-06-29",
            "tipoDocumento": "ACÓRDÃO",
            "numeroRegistro": "202503902031",
            "processo": "REsp 2240213",
            "NM_MINISTRO": "REGINA HELENA COSTA",
            "recurso": "AgInt",
        }
        memoria = io.BytesIO()
        with zipfile.ZipFile(memoria, "w") as arquivo:
            arquivo.writestr("396697371.txt", "INTEIRO TEOR OFICIAL DO MESMO ACÓRDÃO")

        respx.get(f"{BASE_CKAN}/package_show").mock(
            return_value=httpx.Response(200, json=self._pacote_integras(url_meta, url_zip))
        )
        respx.get(url_meta).mock(return_value=httpx.Response(200, json=[metadado]))
        respx.get(url_zip).mock(return_value=httpx.Response(200, content=memoria.getvalue()))
        cliente = STJOpenDataClient(cache_dir=tmp_path, usar_cache=False)

        item = await cliente.consultar_inteiro_teor(self._descoberta())

        assert item.full_text == "INTEIRO TEOR OFICIAL DO MESMO ACÓRDÃO"
        assert item.metadata["evidence_id_descoberta"] == "JURISAI:STJ:202503902031"
        await cliente.fechar()

    @respx.mock
    async def test_integra_sem_identidade_exata_falha_sem_baixar_zip(self, tmp_path):
        url_meta = "https://stj.test/metadados20260629.json"
        url_zip = "https://stj.test/textos20260629.zip"
        respx.get(f"{BASE_CKAN}/package_show").mock(
            return_value=httpx.Response(200, json=self._pacote_integras(url_meta, url_zip))
        )
        respx.get(url_meta).mock(
            return_value=httpx.Response(
                200,
                json=[
                    {
                        "SeqDocumento": 999,
                        "dataPublicacao": "2026-06-29",
                        "numeroRegistro": "202503902099",
                        "processo": "REsp 2240299",
                    }
                ],
            )
        )
        rota_zip = respx.get(url_zip).mock(return_value=httpx.Response(200, content=b""))
        cliente = STJOpenDataClient(cache_dir=tmp_path, usar_cache=False)

        with pytest.raises(SourceEmptyError):
            await cliente.consultar_inteiro_teor(self._descoberta())

        assert rota_zip.called is False
        await cliente.fechar()


@pytest.mark.unit
class TestJurisprudenciasAIClient:
    @respx.mock
    async def test_busca_preserva_query_e_retorna_dez_candidatos(self, tmp_path):
        decisoes = [
            {
                "process_number": str(i),
                "process_type": "REsp",
                "excerpt": f"Poder constituinte derivado previdência candidato {i}",
                "url": f"https://stj.jus.br/{i}",
            }
            for i in range(10)
        ]
        rota = respx.get(f"{JURIS_BASE}/courts/stj/decisions").mock(
            return_value=httpx.Response(200, json={"data": decisoes})
        )
        cliente = JurisprudenciasAIClient(
            token="jur_teste",
            cache_dir=tmp_path,
            usar_cache=False,
        )
        consulta = "Poder Constituinte Derivado Reforma Previdência"

        itens = await cliente.buscar_decisoes(
            consulta,
            tribunal="stj",
            limite=10,
            discipline="Direito Constitucional",
        )

        parametros = rota.calls[0].request.url.params
        assert parametros["q"] == consulta
        assert parametros["page"] == "0"
        assert parametros["sort_by"] == "publication_date"
        assert len(itens) == 10
        await cliente.fechar()


@pytest.mark.unit
class TestDataJud:
    async def test_sem_chave_e_indisponivel_e_explica(self, tmp_path):
        cliente = DataJudClient(api_key="", cache_dir=tmp_path)
        assert cliente.configurado is False

        with pytest.raises(SourceUnavailableError, match="DATAJUD_API_KEY"):
            await cliente.buscar_processos(numero_processo="123")
        await cliente.fechar()

    @respx.mock
    async def test_processo_vira_metadado_nunca_fundamento(self, tmp_path):
        """A regra central desta fonte: identidade sim, mérito não."""
        respx.post("https://api-publica.datajud.cnj.jus.br/api_publica_stj/_search").mock(
            return_value=httpx.Response(
                200,
                json={
                    "hits": {
                        "hits": [
                            {
                                "_source": {
                                    "numeroProcesso": "00008155620224019999",
                                    "classe": {"nome": "RECURSO ESPECIAL"},
                                    "orgaoJulgador": {"nome": "CORTE ESPECIAL"},
                                    "assuntos": [{"nome": "Direito Administrativo"}],
                                    "movimentos": [{"nome": "Distribuição"}],
                                }
                            }
                        ]
                    }
                },
            )
        )
        cliente = DataJudClient(api_key="chave-teste", cache_dir=tmp_path)

        itens = await cliente.buscar_processos(
            tribunal="STJ", numero_processo="00008155620224019999"
        )

        assert len(itens) == 1
        assert itens[0].source_type == "process_metadata"
        assert itens[0].authority_level == "official_metadata"
        assert itens[0].verification_status == "identity_verified"
        await cliente.fechar()

    @respx.mock
    async def test_sem_hits_levanta_vazio(self, tmp_path):
        respx.post("https://api-publica.datajud.cnj.jus.br/api_publica_stj/_search").mock(
            return_value=httpx.Response(200, json={"hits": {"hits": []}})
        )
        cliente = DataJudClient(api_key="chave-teste", cache_dir=tmp_path)

        with pytest.raises(SourceEmptyError):
            await cliente.buscar_processos(numero_processo="000")
        await cliente.fechar()

    @respx.mock
    async def test_chave_invalida_vira_indisponibilidade(self, tmp_path):
        respx.post("https://api-publica.datajud.cnj.jus.br/api_publica_stj/_search").mock(
            return_value=httpx.Response(401, json={"error": "invalid credentials"})
        )
        cliente = DataJudClient(api_key="chave-errada", cache_dir=tmp_path)

        with pytest.raises(SourceUnavailableError, match="HTTP 401"):
            await cliente.buscar_processos(numero_processo="000")
        await cliente.fechar()

    async def test_tribunal_nao_coberto(self, tmp_path):
        cliente = DataJudClient(api_key="k", cache_dir=tmp_path)
        with pytest.raises(ValueError, match="tribunal não coberto"):
            await cliente.buscar_processos(tribunal="TJXX")
        await cliente.fechar()


@pytest.mark.unit
class TestLexML:
    @respx.mock
    async def test_desafio_antibot_nao_vira_resultado(self, tmp_path):
        """O endpoint responde 200 com HTML; tratar isso como XML seria pior que falhar."""
        respx.get("https://www.lexml.gov.br/busca/SRU").mock(
            return_value=httpx.Response(
                200,
                text="<!DOCTYPE html><title>Verificação de segurança — Senado Federal</title>",
            )
        )
        cliente = LexMLClient(cache_dir=tmp_path)

        with pytest.raises(SourceUnavailableError, match="anti-bot"):
            await cliente.buscar_normas("lei 8429")
        await cliente.fechar()

    @respx.mock
    async def test_xml_valido_produz_itens_em_descoberta(self, tmp_path):
        """SRU devolve metadados, não o texto: descoberta não vira verificação."""
        xml = """<?xml version="1.0"?>
        <srw:searchRetrieveResponse xmlns:srw="http://www.loc.gov/zing/srw/">
          <srw:records>
            <srw:record>
              <srw:recordData>
                <dc:title xmlns:dc="http://purl.org/dc/elements/1.1/">Lei nº 8.429/1992</dc:title>
                <dc:identifier xmlns:dc="http://purl.org/dc/elements/1.1/">urn:lex:br:federal:lei:1992-06-02;8429</dc:identifier>
              </srw:recordData>
            </srw:record>
          </srw:records>
        </srw:searchRetrieveResponse>"""
        respx.get("https://www.lexml.gov.br/busca/SRU").mock(
            return_value=httpx.Response(200, text=xml)
        )
        cliente = LexMLClient(cache_dir=tmp_path)

        itens = await cliente.buscar_normas("improbidade")

        assert len(itens) == 1
        assert itens[0].verification_status == "discovered"
        assert itens[0].authority_level == "official_metadata"
        assert "8.429" in itens[0].title
        await cliente.fechar()

    @respx.mock
    async def test_xml_invalido_vira_indisponibilidade(self, tmp_path):
        respx.get("https://www.lexml.gov.br/busca/SRU").mock(
            return_value=httpx.Response(200, text="<srw:searchRetrieveResponse><quebrado>")
        )
        cliente = LexMLClient(cache_dir=tmp_path)

        with pytest.raises(SourceUnavailableError, match="XML inválido"):
            await cliente.buscar_normas("x")
        await cliente.fechar()
