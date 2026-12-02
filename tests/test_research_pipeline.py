"""
Testes do verificador, do builder e do orquestrador.

A escada `discovered → retrieved → identity_verified → content_verified` é o que
separa "sabemos que existe" de "conferimos o que diz". Estes testes garantem
que nenhum degrau seja pulado e que a âncora nunca caia sobre material que não
sustenta uma fundamentação.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.oral_question_generation.flow.questao_flow import QuestaoFlow
from src.oral_question_generation.models.evidence import EvidenceItem
from src.oral_question_generation.models.flow_state import QuestaoFlowState
from src.oral_question_generation.research.evidence_builder import (
    EvidenceBuilderError,
    bundle_tem_lastro_suficiente,
    chunk_para_evidencia,
    construir_bundle,
    escolher_ancora,
)
from src.oral_question_generation.research.jurisprudence_ranking import (
    planejar_consultas,
    planejar_tentativas,
    ranquear_candidatos,
    rotear_tribunais,
    selecionar_tribunal,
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


@pytest.mark.unit
class TestRankingJurisprudencial:
    def test_relaxamento_preserva_expressao_central_e_limita_termos(self):
        consulta = (
            '"controle de constitucionalidade" omissão legislativa inconstitucionalidade mora'
        )

        assert planejar_consultas(consulta) == [
            consulta,
            '"controle de constitucionalidade" omissão legislativa',
        ]

    def test_consulta_ja_enxuta_nao_e_relaxada_ate_ficar_generica(self):
        consulta = '"poder constituinte derivado" previdência'

        assert planejar_consultas(consulta) == [consulta]

    def test_direito_constitucional_e_direcionado_ao_stf(self):
        assert selecionar_tribunal("Direito Constitucional") == "stf"
        assert selecionar_tribunal("Direito Civil") == "stj"

    def test_parametro_constitucional_direto_supera_prior_da_materia(self):
        rota = rotear_tribunais(
            "Direito Administrativo",
            '"controle de constitucionalidade" lei de improbidade',
        )

        assert rota.primario == "stf"
        assert rota.fallback == "stj"
        assert rota.scores["STF"] > rota.scores["STJ"]
        assert "expressão central constitucional" in rota.criterios

    def test_lei_federal_e_recurso_especial_direcionam_ao_stj(self):
        rota = rotear_tribunais(
            "Direito Constitucional",
            'REsp "código de processo civil" coisa julgada',
        )

        assert rota.primario == "stj"
        assert rota.fallback is None
        assert rota.confianca == "alta"

    def test_tema_tributario_misto_tem_fallback_controlado(self):
        rota = rotear_tribunais(
            "Direito Tributário",
            '"imunidade tributária" ICMS',
        )

        assert rota.primario == "stf"
        assert rota.fallback == "stj"
        assert rota.confianca == "média"

    def test_tema_tributario_infraconstitucional_fica_no_stj(self):
        rota = rotear_tribunais(
            "Direito Tributário",
            '"código tributário nacional" prescrição',
        )

        assert rota.primario == "stj"
        assert rota.fallback is None

    def test_materia_trabalhista_ordinaria_vai_ao_tst(self):
        rota = rotear_tribunais(
            "Direito do Trabalho",
            '"vínculo empregatício" subordinação',
        )

        assert rota.primario == "tst"
        assert rota.fallback is None

    def test_query_complexa_consome_no_maximo_duas_buscas_na_mesma_corte(self):
        consultas = planejar_consultas(
            '"controle de constitucionalidade" omissão legislativa mora prazo'
        )
        rota = rotear_tribunais(
            "Direito Administrativo",
            '"controle de constitucionalidade" omissão legislativa mora prazo',
        )

        assert planejar_tentativas(consultas, rota) == [
            ("stf", '"controle de constitucionalidade" omissão legislativa mora prazo'),
            ("stf", '"controle de constitucionalidade" omissão legislativa'),
        ]

    def test_prefere_merito_aderente_a_resultado_recente_processual(self):
        aderente = EvidenceItem(
            evidence_id="JURISAI:STJ:1",
            source_type="judgment",
            authority_level="secondary",
            verification_status="retrieved",
            title="REsp 1",
            tribunal="STJ",
            process_number="1",
            publication_date="2022-01-01",
            judging_body="PRIMEIRA TURMA",
            full_text=(
                "Poder constituinte derivado. Reforma da previdência. Direito adquirido. "
                "A controvérsia consiste nos limites materiais da emenda constitucional. "
                "O colegiado examinou o mérito e fixou a tese aplicável ao caso concreto."
            ),
        )
        recente_processual = EvidenceItem(
            evidence_id="JURISAI:STJ:2",
            source_type="judgment",
            authority_level="secondary",
            verification_status="retrieved",
            title="AgInt 2",
            tribunal="STJ",
            process_number="2",
            publication_date="2026-09-01",
            judging_body="PRIMEIRA TURMA",
            full_text=(
                "Poder constituinte. Agravo interno não conhecido por ausência de "
                "impugnação específica. Incidência de óbice processual."
            ),
        )

        ranking = ranquear_candidatos(
            [recente_processual, aderente],
            '"poder constituinte derivado" previdência',
        )

        assert ranking[0].item.evidence_id == aderente.evidence_id
        assert ranking[0].score > ranking[1].score

    def test_resultado_sem_identidade_ou_texto_e_eliminado(self):
        invalido = EvidenceItem(
            evidence_id="JURISAI:STJ:vazio",
            source_type="judgment",
            authority_level="secondary",
            verification_status="discovered",
        )

        assert ranquear_candidatos([invalido], "poder constituinte") == []

    def test_resultado_sem_aderencia_a_consulta_e_eliminado(self):
        desconexo = EvidenceItem(
            evidence_id="JURISAI:STJ:desconexo",
            source_type="judgment",
            authority_level="secondary",
            verification_status="retrieved",
            title="REsp desconexo",
            tribunal="STJ",
            process_number="3",
            full_text="Execução fiscal. Prescrição intercorrente. Recurso especial provido.",
        )

        assert ranquear_candidatos([desconexo], "poder constituinte previdência") == []


@pytest.mark.unit
def test_prompt_recebe_recorte_amplo_de_um_unico_documento():
    primeiro = oficial("STJ:principal", texto="fundamento principal " * 1000)
    segundo = oficial("STJ:descartado", texto="outro julgado " * 1000)
    estado = QuestaoFlowState(jurisprudencia_recuperada=[primeiro, segundo])

    contexto = estado.get_jurisprudencia_para_prompt()

    assert len(contexto) > 10_000
    assert "fundamento principal" in contexto
    assert "outro julgado" not in contexto


@pytest.mark.unit
def test_formulador_normaliza_query_excessiva_antes_da_primeira_busca(monkeypatch):
    llm = MagicMock()
    llm.call.return_value = (
        '"controle de constitucionalidade" omissão legislativa inconstitucionalidade mora'
    )
    monkeypatch.setattr(
        "src.oral_question_generation.config.get_llm",
        lambda _nome: llm,
    )
    fluxo = object.__new__(QuestaoFlow)
    fluxo.logger = MagicMock()

    consulta = fluxo._formular_consulta_jurisprudencia("Direito Constitucional")

    assert consulta == '"controle de constitucionalidade" omissão legislativa'


class FonteFalsa:
    """Fonte controlável para testar a degradação do orquestrador."""

    def __init__(self, resultado=None, erro=None, resultados_por_consulta=None):
        self.resultado = resultado or []
        self.erro = erro
        self.resultados_por_consulta = resultados_por_consulta or {}
        self.configurado = True
        self.consultas: list[tuple[tuple, dict]] = []

    async def buscar_acordaos(self, *_a, **_k):
        self.consultas.append((_a, _k))
        if self.erro:
            raise self.erro
        return self.resultado

    buscar_normas = buscar_acordaos

    async def buscar_decisoes(self, consulta, **kwargs):
        self.consultas.append(((consulta,), kwargs))
        if self.erro:
            raise self.erro
        if consulta in self.resultados_por_consulta:
            resultado = self.resultados_por_consulta[consulta]
            if isinstance(resultado, Exception):
                raise resultado
            return resultado
        return self.resultado

    async def consultar_decisao(self, numero, **_k):
        self.consultas.append(((numero,), _k))
        if self.erro:
            raise self.erro
        candidatos = list(self.resultado)
        for resultado in self.resultados_por_consulta.values():
            if isinstance(resultado, list):
                candidatos.extend(resultado)
        return next(i for i in candidatos if i.process_number == numero)

    async def consultar_inteiro_teor(self, item, **_k):
        self.consultas.append(((item,), _k))
        if self.erro:
            raise self.erro
        candidatos = [i for i in self.resultado if i.evidence_id.startswith("STJ:")]
        if not candidatos:
            raise SourceEmptyError("STJ Dados Abertos", item.process_number or item.title)
        return candidatos[0]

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

    async def test_preserva_consulta_completa_e_seleciona_um_de_dez(self):
        candidatos = [
            EvidenceItem(
                evidence_id=f"JURISAI:STJ:{i}",
                source_type="judgment",
                authority_level="secondary",
                verification_status="retrieved",
                title=f"REsp {i}",
                tribunal="STJ",
                process_number=str(i),
                publication_date="2026-01-01",
                judging_body="PRIMEIRA TURMA",
                full_text=(
                    "Poder constituinte derivado reforma previdência controvérsia mérito tese "
                    if i == 7
                    else f"Poder constituinte referência processual número {i}"
                ),
            )
            for i in range(10)
        ]
        jurisprudencias = FonteFalsa(resultado=candidatos)
        orq = self._orq(jurisprudencias=jurisprudencias)

        rel = await orq.pesquisar(
            "consulta geral",
            discipline="Direito Constitucional",
            consulta_jurisprudencia="Poder Constituinte Derivado Reforma Previdência",
        )

        busca_args, busca_kwargs = jurisprudencias.consultas[0]
        assert busca_args[0] == "Poder Constituinte Derivado Reforma Previdência"
        assert busca_kwargs["limite"] == 10
        assert busca_kwargs["tribunal"] == "stf"
        assert len(jurisprudencias.consultas) == 4  # uma busca + três lookups
        principais = [
            i for i in rel.jurisprudencia if i.metadata.get("papel_no_bundle") != "complementar"
        ]
        assert len(principais) == 1
        assert principais[0].process_number == "7"
        # Até duas ementas do mesmo ranking seguem como apoio, sem custo extra.
        assert len(rel.jurisprudencia_complementar) <= 2

    async def test_relaxa_consulta_vazia_e_audita_cada_tentativa(self):
        original = (
            '"controle de constitucionalidade" omissão legislativa inconstitucionalidade mora'
        )
        relaxada = '"controle de constitucionalidade" omissão legislativa'
        candidato = EvidenceItem(
            evidence_id="JURISAI:STF:1",
            source_type="judgment",
            authority_level="secondary",
            verification_status="retrieved",
            title="ADO 1",
            tribunal="STF",
            process_number="ADO 1",
            full_text=(
                "Controle de constitucionalidade por omissão legislativa. "
                "Mora do legislador e análise do mérito da controvérsia."
            ),
        )
        jurisprudencias = FonteFalsa(
            resultados_por_consulta={
                original: SourceEmptyError("jurisprudencias.ai", original),
                relaxada: [candidato],
            }
        )
        orq = self._orq(jurisprudencias=jurisprudencias)

        rel = await orq.pesquisar(
            "controle de constitucionalidade por omissão",
            discipline="Direito Constitucional",
            consulta_jurisprudencia=original,
        )

        buscas = [c for c in jurisprudencias.consultas if "limite" in c[1]]
        assert [c[0][0] for c in buscas] == [original, relaxada]
        assert all(c[1]["tribunal"] == "stf" for c in buscas)
        assert [t["status"] for t in rel.jurisprudencias_ai_tentativas] == [
            "api_vazia",
            "selecionada",
        ]
        assert rel.jurisprudencias_ai_erro == ""
        assert rel.jurisprudencia[0].process_number == "ADO 1"

    async def test_nao_relaxa_quando_primeira_consulta_tem_candidato(self):
        candidato = EvidenceItem(
            evidence_id="JURISAI:STF:2",
            source_type="judgment",
            authority_level="secondary",
            verification_status="retrieved",
            title="RE 2",
            tribunal="STF",
            process_number="RE 2",
            full_text="Poder constituinte derivado e reforma da previdência no mérito.",
        )
        jurisprudencias = FonteFalsa(resultado=[candidato])
        orq = self._orq(jurisprudencias=jurisprudencias)

        rel = await orq.pesquisar(
            "poder constituinte",
            discipline="Direito Constitucional",
            consulta_jurisprudencia='"poder constituinte derivado" previdência',
        )

        buscas = [c for c in jurisprudencias.consultas if "limite" in c[1]]
        assert len(buscas) == 1
        assert rel.jurisprudencias_ai_tentativas[0]["status"] == "selecionada"

    async def test_distingue_api_vazia_de_descarte_pelo_ranking(self):
        desconexo = EvidenceItem(
            evidence_id="JURISAI:STF:desconexo",
            source_type="judgment",
            authority_level="secondary",
            verification_status="retrieved",
            title="RE desconexo",
            tribunal="STF",
            process_number="RE 3",
            full_text="Execução fiscal e prescrição intercorrente.",
        )
        orq = self._orq(jurisprudencias=FonteFalsa(resultado=[desconexo]))

        rel = await orq.pesquisar(
            "controle de constitucionalidade",
            discipline="Direito Constitucional",
            consulta_jurisprudencia='"controle de constitucionalidade" omissão',
        )

        assert rel.jurisprudencias_ai_tentativas == [
            {
                "query": '"controle de constitucionalidade" omissão',
                "tribunal": "STF",
                "status": "ranking_descartou_todos",
                "candidatos": 1,
            }
        ]
        assert rel.jurisprudencias_ai_erro == (
            "candidatos retornados, mas descartados pelo ranking local"
        )

    async def test_cota_esgotada_impede_segunda_busca_sem_gerar_429(self):
        original = (
            '"controle de constitucionalidade" omissão legislativa inconstitucionalidade mora'
        )
        jurisprudencias = FonteFalsa(
            resultados_por_consulta={
                original: SourceEmptyError("jurisprudencias.ai", original),
            }
        )
        jurisprudencias.cota = SimpleNamespace(restante=0)
        orq = self._orq(jurisprudencias=jurisprudencias)

        rel = await orq.pesquisar(
            "controle de constitucionalidade por omissão",
            discipline="Direito Constitucional",
            consulta_jurisprudencia=original,
        )

        buscas = [c for c in jurisprudencias.consultas if "limite" in c[1]]
        assert len(buscas) == 1
        assert "cota de busca se esgotou" in rel.jurisprudencias_ai_erro

    async def test_controversia_mista_tenta_segunda_corte_so_apos_resultado_vazio(self):
        consulta = '"imunidade tributária" ICMS'
        candidato = EvidenceItem(
            evidence_id="JURISAI:STJ:tributario",
            source_type="judgment",
            authority_level="secondary",
            verification_status="retrieved",
            title="REsp tributário",
            tribunal="STJ",
            process_number="REsp 10",
            full_text="Imunidade tributária de ICMS e análise do mérito da controvérsia.",
        )
        jurisprudencias = FonteFalsa(
            resultado=[candidato],
            resultados_por_consulta={
                consulta: SourceEmptyError("jurisprudencias.ai", consulta),
            },
        )

        async def buscar_por_corte(query, **kwargs):
            jurisprudencias.consultas.append(((query,), kwargs))
            if kwargs["tribunal"] == "stf":
                raise SourceEmptyError("jurisprudencias.ai", query)
            return [candidato]

        jurisprudencias.buscar_decisoes = buscar_por_corte
        orq = self._orq(jurisprudencias=jurisprudencias)

        rel = await orq.pesquisar(
            "imunidade tributária",
            discipline="Direito Tributário",
            consulta_jurisprudencia=consulta,
        )

        buscas = [c for c in jurisprudencias.consultas if "limite" in c[1]]
        assert [c[1]["tribunal"] for c in buscas] == ["stf", "stj"]
        assert rel.jurisprudencias_ai_roteamento["tribunal_primario"] == "STF"
        assert rel.jurisprudencias_ai_roteamento["tribunal_fallback"] == "STJ"
        assert rel.jurisprudencia[0].tribunal == "STJ"

    async def test_controversia_mista_nao_consulta_fallback_se_stf_responde(self):
        consulta = '"imunidade tributária" ICMS'
        candidato = EvidenceItem(
            evidence_id="JURISAI:STF:tributario",
            source_type="judgment",
            authority_level="secondary",
            verification_status="retrieved",
            title="RE tributário",
            tribunal="STF",
            process_number="RE 20",
            full_text="Imunidade tributária de ICMS e análise do mérito da controvérsia.",
        )
        jurisprudencias = FonteFalsa(resultado=[candidato])
        orq = self._orq(jurisprudencias=jurisprudencias)

        await orq.pesquisar(
            "imunidade tributária",
            discipline="Direito Tributário",
            consulta_jurisprudencia=consulta,
        )

        buscas = [c for c in jurisprudencias.consultas if "limite" in c[1]]
        assert [c[1]["tribunal"] for c in buscas] == ["stf"]

    async def test_resultado_vazio_no_stf_nao_dispara_stj_dados_abertos(self):
        consulta = '"controle de constitucionalidade" omissão'
        jurisprudencias = FonteFalsa(
            resultados_por_consulta={
                consulta: SourceEmptyError("jurisprudencias.ai", consulta),
            }
        )
        stj = FonteFalsa(resultado=[oficial()])
        orq = self._orq(jurisprudencias=jurisprudencias, stj=stj)

        rel = await orq.pesquisar(
            "controle de constitucionalidade por omissão",
            discipline="Direito Constitucional",
            consulta_jurisprudencia=consulta,
        )

        assert stj.consultas == []
        assert "STJ Dados Abertos" not in rel.fontes_consultadas

    async def test_enriquecimento_substitui_ementa_pela_integra_do_mesmo_documento(self):
        descoberta = EvidenceItem(
            evidence_id="JURISAI:STJ:123",
            source_type="judgment",
            authority_level="secondary",
            verification_status="retrieved",
            title="REsp 123",
            tribunal="STJ",
            process_number="123",
            publication_date="2026-01-01",
            judging_body="PRIMEIRA TURMA",
            full_text="Responsabilidade civil dano moral controvérsia mérito tese.",
        )
        integra = oficial(
            evidence_id="STJ:123:456",
            process_number="123",
            texto="inteiro teor oficial " * 100,
        )
        orq = self._orq(
            jurisprudencias=FonteFalsa(resultado=[descoberta]),
            stj=FonteFalsa(resultado=[integra]),
        )

        rel = await orq.pesquisar(
            "responsabilidade civil dano moral",
            discipline="Direito Civil",
        )

        assert len(rel.jurisprudencia) == 1
        assert rel.jurisprudencia[0].evidence_id == "STJ:123:456"
        assert "inteiro teor oficial" in rel.jurisprudencia[0].full_text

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
