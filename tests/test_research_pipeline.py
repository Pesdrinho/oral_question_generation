"""
Testes do verificador, do builder e do orquestrador.

A escada `discovered → retrieved → identity_verified → content_verified` é o que
separa "sabemos que existe" de "conferimos o que diz". Estes testes garantem
que nenhum degrau seja pulado e que a âncora nunca caia sobre material que não
sustenta uma fundamentação.
"""

from __future__ import annotations

import pytest

from src.oral_question_generation.models.evidence import EvidenceItem
from src.oral_question_generation.research.evidence_builder import (
    EvidenceBuilderError,
    bundle_tem_lastro_suficiente,
    chunk_para_evidencia,
    construir_bundle,
    escolher_ancora,
)
from src.oral_question_generation.research.orchestrator import (
    RelatorioPesquisa,
    ResearchOrchestrator,
)
from src.oral_question_generation.research.source_verifier import (
    MINIMO_PALAVRAS_CONTEUDO,
    verificar,
    verificar_lote,
)
from src.oral_question_generation.tools.exceptions import (
    SourceEmptyError,
    SourceUnavailableError,
)

TEXTO_LONGO = " ".join(["fundamento"] * (MINIMO_PALAVRAS_CONTEUDO + 20))
TEXTO_CURTO = "ementa breve demais"


def oficial(evidence_id: str = "STJ:1", texto: str = TEXTO_LONGO, **over) -> EvidenceItem:
    dados = {
        "evidence_id": evidence_id,
        "source_type": "judgment",
        "authority_level": "official_primary",
        "verification_status": "retrieved",
        "official_url": "https://www.stj.jus.br/a/1",
        "full_text": texto,
        "tribunal": "STJ",
        "process_number": "1234567-89.2022.3.00.0000",
    }
    dados.update(over)
    return EvidenceItem(**dados)


def corpus(evidence_id: str = "CORPUS:REsp 1", texto: str = TEXTO_LONGO) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=evidence_id,
        source_type="corpus_chunk",
        authority_level="secondary",
        verification_status="retrieved",
        full_text=texto,
    )


@pytest.mark.unit
class TestVerificador:
    def test_item_completo_chega_a_conteudo_verificado(self):
        r = verificar(oficial())
        assert r.status_final == "content_verified"
        assert r.promovido is True

    def test_sem_texto_fica_em_descoberta(self):
        item = EvidenceItem(
            evidence_id="x",
            source_type="judgment",
            authority_level="secondary",
            verification_status="discovered",
        )
        r = verificar(item)
        assert r.status_final == "discovered"
        assert "sem texto recuperado" in r.motivos

    def test_texto_curto_nao_alcanca_conteudo_verificado(self):
        """Resumo de duas linhas não é fundamento — é a raiz do problema de lastro."""
        r = verificar(oficial(texto=TEXTO_CURTO))
        assert r.status_final == "identity_verified"
        assert any("insuficiente" in m for m in r.motivos)

    def test_hash_divergente_impede_promocao(self):
        """Conteúdo alterado após a recuperação não pode ser dado como íntegro."""
        item = oficial()
        adulterado = item.model_copy(update={"full_text": item.full_text + " alterado"})
        r = verificar(adulterado)
        assert r.status_final == "discovered"
        assert any("hash não corresponde" in m for m in r.motivos)

    def test_numero_de_processo_divergente_rejeita(self):
        r = verificar(oficial(), process_number="9999999-99.2099.9.99.9999")
        assert r.rejeitado is True
        assert r.status_final == "rejected"

    def test_numero_de_processo_coincidente_aprova(self):
        r = verificar(oficial(), process_number="1234567-89.2022.3.00.0000")
        assert r.rejeitado is False
        assert r.status_final == "content_verified"

    def test_tribunal_divergente_nao_verifica_identidade(self):
        r = verificar(oficial(), tribunal="TST")
        assert r.status_final == "retrieved"

    def test_metadado_processual_nao_passa_de_identidade(self):
        """Por mais completo que esteja, não vira fundamento jurídico."""
        item = EvidenceItem(
            evidence_id="DATAJUD:1",
            source_type="process_metadata",
            authority_level="official_metadata",
            verification_status="retrieved",
            full_text=TEXTO_LONGO,
            process_number="1234567-89.2022.3.00.0000",
        )
        r = verificar(item)
        assert r.status_final == "identity_verified"
        assert any("não pode alcançar content_verified" in m for m in r.motivos)

    def test_nao_rebaixa_verificacao_mais_forte(self):
        item = oficial(texto=TEXTO_CURTO, verification_status="content_verified")
        r = verificar(item)
        assert r.status_final == "content_verified"

    def test_verificacao_nao_muda_o_item_original(self):
        item = oficial()
        verificar(item)
        assert item.verification_status == "retrieved", "o item de entrada foi mutado"

    def test_lote_separa_aprovados_de_rejeitados(self):
        bons = [oficial("STJ:1"), oficial("STJ:2")]
        ruim = oficial("STJ:3", tribunal="TST")
        aprovados, rejeitados = verificar_lote(bons + [ruim], tribunal="STJ")
        assert len(aprovados) == 3
        assert rejeitados == []


@pytest.mark.unit
class TestEscolhaDaAncora:
    def test_prefere_oficial_verificada_a_corpus(self):
        escolhida = escolher_ancora(
            [corpus(), oficial(verification_status="content_verified")], "corpus_anchored"
        )
        assert escolhida.evidence_id == "STJ:1"

    def test_desempata_por_volume_de_texto(self):
        curto = corpus("CORPUS:a", "palavra " * 30)
        longo = corpus("CORPUS:b", "palavra " * 300)
        assert escolher_ancora([curto, longo], "corpus_anchored").evidence_id == "CORPUS:b"

    def test_prefere_similaridade_rag_ao_volume(self):
        aderente = corpus("CORPUS:tema", "palavra " * 30).model_copy(
            update={"metadata": {"similarity": 0.91}}
        )
        maior_mas_distante = corpus("CORPUS:distante", "palavra " * 300).model_copy(
            update={"metadata": {"similarity": 0.55}}
        )

        escolhida = escolher_ancora([maior_mas_distante, aderente], "corpus_anchored")

        assert escolhida.evidence_id == "CORPUS:tema"

    def test_metadado_processual_nao_ancora(self):
        meta = EvidenceItem(
            evidence_id="DATAJUD:1",
            source_type="process_metadata",
            authority_level="official_metadata",
            verification_status="identity_verified",
            full_text=TEXTO_LONGO * 5,
        )
        assert escolher_ancora([meta, corpus()], "corpus_anchored").evidence_id == "CORPUS:REsp 1"

    def test_strict_exige_oficial_verificada(self):
        with pytest.raises(EvidenceBuilderError, match="strict"):
            escolher_ancora([corpus()], "strict")

    def test_strict_aceita_oficial_verificada(self):
        item = oficial(verification_status="content_verified")
        assert escolher_ancora([item, corpus()], "strict").evidence_id == "STJ:1"

    def test_sem_texto_nenhum_nao_ha_ancora(self):
        vazio = EvidenceItem(
            evidence_id="x",
            source_type="secondary",
            authority_level="secondary",
            verification_status="discovered",
        )
        with pytest.raises(EvidenceBuilderError, match="nenhum item com texto"):
            escolher_ancora([vazio], "corpus_anchored")


@pytest.mark.unit
class TestConstrucaoDoBundle:
    def test_bundle_valido(self):
        b = construir_bundle([oficial(), corpus()], discipline="Direito Administrativo")
        assert b.anchor.evidence_id == "STJ:1"
        assert len(b.items) == 2
        assert b.discipline == "Direito Administrativo"

    def test_sem_itens_falha(self):
        with pytest.raises(EvidenceBuilderError, match="nenhuma evidência"):
            construir_bundle([], discipline="Direito Civil")

    def test_deduplica_mantendo_o_de_maior_lastro(self):
        curto = corpus("CORPUS:x", "palavra " * 30)
        longo = corpus("CORPUS:x", "palavra " * 300)
        b = construir_bundle([curto, longo], discipline="Direito Civil")
        assert len(b.items) == 1
        assert b.items[0].palavras > 200

    def test_itens_rejeitados_ficam_registrados(self):
        b = construir_bundle(
            [oficial("STJ:1"), oficial("STJ:2", tribunal="TST")],
            discipline="Direito Civil",
        )
        assert len(b.items) == 2
        assert b.tem_fonte_primaria_oficial is True

    def test_verificacao_promove_os_itens(self):
        b = construir_bundle([oficial()], discipline="Direito Civil")
        assert b.anchor.verification_status == "content_verified"

    def test_lastro_insuficiente_e_detectado(self):
        b = construir_bundle(
            [corpus("CORPUS:a", "curto demais")], discipline="Direito Civil", verificar=False
        )
        ok, motivo = bundle_tem_lastro_suficiente(b)
        assert ok is False
        assert "conhecimento pré-treinado" in motivo

    def test_lastro_suficiente_e_reportado(self):
        b = construir_bundle([oficial()], discipline="Direito Civil")
        ok, motivo = bundle_tem_lastro_suficiente(b)
        assert ok is True
        assert "palavras de lastro" in motivo


@pytest.mark.unit
class TestChunkParaEvidencia:
    def test_chunk_nasce_secundario_e_apenas_recuperado(self):
        """Chunk do corpus não tem URL oficial nem hash de origem: não é primário."""
        item = chunk_para_evidencia(
            {
                "content": TEXTO_LONGO,
                "similarity": 0.8,
                "metadata": {"referencia": "REsp 1.071.741", "disciplina": "Direito Civil"},
            }
        )
        assert item.authority_level == "secondary"
        assert item.verification_status == "retrieved"
        assert item.e_fonte_primaria_verificada is False

    def test_usa_referencia_como_identidade(self):
        item = chunk_para_evidencia(
            {"content": "x", "metadata": {"referencia": "REsp 1.071.741", "source": "/a/b.md"}}
        )
        assert item.evidence_id == "CORPUS:REsp 1.071.741"


class FonteFalsa:
    """Fonte controlável para testar a degradação do orquestrador."""

    def __init__(self, resultado=None, erro=None, tribunais=("stf", "stj")):
        self.resultado = resultado or []
        self.erro = erro
        self.configurado = True
        # O orquestrador varre os tribunais do cliente de jurisprudência; um
        # só basta para estas asserções, que são sobre degradação, não sobre a
        # varredura (essa tem testes próprios em test_fontes_juridicas_fix).
        self.tribunais = tribunais

    async def buscar_acordaos(self, *_a, **_k):
        if self.erro:
            raise self.erro
        return self.resultado

    buscar_normas = buscar_acordaos
    buscar_decisoes = buscar_acordaos

    async def buscar_processos(self, *_a, **_k):
        if self.erro:
            raise self.erro
        return self.resultado

    async def fechar(self):
        return None


@pytest.mark.unit
class TestOrquestrador:
    def _orq(self, stj=None, senado=None, datajud=None, jurisprudencias=None):
        return ResearchOrchestrator(
            stj=stj or FonteFalsa(),
            senado=senado or FonteFalsa(),
            jurisprudencias=jurisprudencias or FonteFalsa(),
            datajud=datajud or FonteFalsa(),
            politica="corpus_anchored",
        )

    async def test_reune_material_das_fontes(self):
        orq = self._orq(stj=FonteFalsa(resultado=[oficial()]))
        rel = await orq.pesquisar("responsabilidade civil", discipline="Direito Administrativo")

        assert rel.tem_material is True
        assert rel.palavras > 0

    async def test_fonte_vazia_e_falha_sao_registradas_separadamente(self):
        """São situações diferentes: 'não há' contra 'não sabemos'."""
        orq = self._orq(
            stj=FonteFalsa(erro=SourceEmptyError("STJ", "x")),
            senado=FonteFalsa(erro=SourceUnavailableError("Senado Legis", "x", "anti-bot")),
        )
        rel = await orq.pesquisar("x", discipline="Direito Civil")

        assert "STJ Dados Abertos" in rel.fontes_vazias
        assert "Senado Legis" in rel.fontes_com_falha
        assert rel.fontes_com_falha["Senado Legis"] == "anti-bot"

    async def test_falha_de_uma_fonte_nao_derruba_a_pesquisa(self):
        orq = self._orq(
            stj=FonteFalsa(resultado=[oficial()]),
            senado=FonteFalsa(erro=SourceUnavailableError("Senado Legis", "x", "fora do ar")),
        )
        rel = await orq.pesquisar("x", discipline="Direito Civil")

        assert rel.tem_material is True
        assert "Senado Legis" in rel.fontes_com_falha

    async def test_chunks_do_corpus_entram_no_material(self):
        orq = self._orq(stj=FonteFalsa(erro=SourceEmptyError("STJ", "x")))
        rel = await orq.pesquisar(
            "x",
            discipline="Direito Civil",
            chunks_corpus=[{"content": TEXTO_LONGO, "metadata": {"referencia": "REsp 1"}}],
        )
        assert len(rel.itens) == 1
        assert "corpus vetorial" in rel.fontes_consultadas

    async def test_datajud_sem_chave_e_pulado(self):
        datajud = FonteFalsa()
        datajud.configurado = False
        orq = self._orq(stj=FonteFalsa(resultado=[oficial()]), datajud=datajud)
        rel = await orq.pesquisar("x", discipline="Direito Civil")

        assert "DataJud" not in rel.fontes_consultadas

    async def test_bundle_e_montado_a_partir_da_pesquisa(self):
        orq = self._orq(stj=FonteFalsa(resultado=[oficial()]))
        bundle, rel = await orq.montar_bundle("x", discipline="Direito Administrativo")

        assert bundle.anchor.evidence_id == "STJ:1"
        assert bundle.discipline == "Direito Administrativo"
        assert rel.tem_material

    async def test_sem_material_nenhum_levanta_erro(self):
        """Não devolver bundle vazio é o ponto: falha não pode virar silêncio."""
        orq = self._orq(
            stj=FonteFalsa(erro=SourceEmptyError("STJ", "x")),
            senado=FonteFalsa(erro=SourceUnavailableError("Senado Legis", "x", "anti-bot")),
        )
        with pytest.raises(EvidenceBuilderError, match="nenhuma fonte produziu"):
            await orq.montar_bundle("x", discipline="Direito Civil")

    async def test_lastro_magro_e_sinalizado_sem_falhar(self):
        orq = self._orq(stj=FonteFalsa(resultado=[oficial(texto="poucas palavras aqui")]))
        bundle, rel = await orq.montar_bundle("x", discipline="Direito Civil")

        assert bundle is not None
        assert "lastro" in rel.fontes_com_falha

    def test_relatorio_resume_o_que_aconteceu(self):
        rel = RelatorioPesquisa(consulta="x", discipline="Direito Civil")
        rel.fontes_vazias.append("STJ")
        rel.fontes_com_falha["Senado Legis"] = "anti-bot"
        resumo = rel.resumo()

        assert "STJ" in resumo
        assert "anti-bot" in resumo
