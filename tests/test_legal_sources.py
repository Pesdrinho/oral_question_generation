"""
Testes das fontes jurídicas novas: Senado, Planalto e jurisprudencias.ai.

Todos offline, contra respostas gravadas das APIs reais. O que se testa aqui é
o que já quebrou de verdade durante a implementação — cada caso abaixo é um bug
que existiu, não uma hipótese:

- o art. 121 do CP casando com "art. 121-B" (feminicídio) e com a referência
  cruzada "art. 121 deste Código";
- o art. 5º da Constituição resolvendo para o artigo homônimo do ADCT;
- o art. 37 da Lei 8.112 devolvendo a redação original em vez da vigente;
- o art. 8º da Lei 8.112 saindo como REVOGADO quando só dois incisos foram.
"""

from __future__ import annotations

import pytest

from src.oral_question_generation.log_utils.research_logger import ResearchLog
from src.oral_question_generation.models.rag_references import ReferenciasRAGCollection
from src.oral_question_generation.research.source_verifier import verificar
from src.oral_question_generation.research.sources.jurisprudencias_ai import (
    decisao_para_evidencia,
)
from src.oral_question_generation.research.sources.planalto import (
    TextoNorma,
    urls_candidatas,
)
from src.oral_question_generation.research.sources.senado_legis import (
    extrair_citacoes,
    montar_norma,
    resolver_citacao,
)
from src.oral_question_generation.research.sources.stj_open_data import (
    localizar_metadado_integra,
)
from src.oral_question_generation.tools.legal_sources_tools import resolver_tribunal_da_busca
from src.oral_question_generation.utils.citation_validator import verificar_citacoes
from src.oral_question_generation.validation.base import ContextoAvaliacao
from src.oral_question_generation.validation.publication_gate import (
    gate_revoked_law_use,
    gate_unsupported_legal_citation,
)

# --------------------------------------------------------------------- fixtures


def norma_payload(disps: list[dict], *, nome: str = "Lei nº 8.112 de 11/12/1990") -> dict:
    """Molda a resposta do Senado no formato real (XML convertido em JSON)."""
    return {
        "DetalheDocumento": {
            "documentos": {
                "documento": [
                    {
                        "id": "549988",
                        "identificacao": {
                            "tipo": "LEI-n",
                            "numero": "8112",
                            "normaNome": nome,
                            "dataassinatura": "11/12/1990",
                            "apelido": "Estatuto do Servidor Público Federal (1990) , RJU",
                            "urlDocumento": (
                                "https://normas.leg.br/?urn=urn:lex:br:federal:lei:1990-12-11;8112"
                            ),
                        },
                        "ementa": "Dispõe sobre o Regime Jurídico dos Servidores Públicos Civis",
                        "indexacao": {"frase": [" NORMAS ,  REGIME JURIDICO UNICO ."]},
                        "classes": {"classe": "Administração Pública / Agentes Públicos"},
                        "disps": {"disp": disps},
                    }
                ]
            }
        }
    }


def disp(nome: str, efeito: str, norma: str) -> dict:
    return {
        "nomeDispositivo": nome,
        "refs": {"ref": [{"comentario": efeito, "dispositivo": norma}]},
    }


# ---------------------------------------------------------------- parser Senado


@pytest.mark.unit
class TestExtracaoDeCitacoes:
    @pytest.mark.parametrize(
        ("texto", "sigla", "numero", "ano", "artigo"),
        [
            ("nos termos do art. 37 da Lei nº 8.112/1990", "LEI", 8112, 1990, "37"),
            ("conforme a LC 95/98", "LCP", 95, 1998, None),
            ("o art. 121 do Decreto-Lei 2.848/1940", "DEL", 2848, 1940, "121"),
            ("a Lei 14.133/2021 revogou", "LEI", 14133, 2021, None),
            ("prevê a Lei 8112 de 1990", "LEI", 8112, 1990, None),
        ],
    )
    def test_reconhece_as_formas_usuais_de_citacao(self, texto, sigla, numero, ano, artigo):
        (citacao,) = extrair_citacoes(texto)
        assert (citacao.sigla, citacao.numero, citacao.ano, citacao.artigo) == (
            sigla,
            numero,
            ano,
            artigo,
        )

    def test_ano_de_dois_digitos_resolve_para_o_seculo_certo(self):
        (antiga,) = extrair_citacoes("Lei 8.078/90")
        (recente,) = extrair_citacoes("Lei 14.133/21")
        assert antiga.ano == 1990
        assert recente.ano == 2021

    def test_constituicao_resolve_por_urn(self):
        citacao = resolver_citacao("Constituição Federal")
        assert citacao is not None
        assert citacao.sigla == "CON"
        assert citacao.urn.endswith("constituicao:1988-10-05;1988")

    def test_artigo_da_constituicao_e_capturado(self):
        citacoes = extrair_citacoes("Aplica-se o art. 5º da Constituição Federal")
        assert citacoes[-1].artigo == "5"

    @pytest.mark.parametrize(
        "texto",
        [
            "nos termos do art. 65 da Constituição Federal",
            "Conforme a Constituição Federal, Art. 65, Parágrafo Único",
            "a Constituição Federal (art. 65) determina",
        ],
    )
    def test_artigo_e_capturado_nas_duas_ordens(self, texto):
        """
        O português jurídico escreve o artigo antes e depois da norma. Ignorar
        a segunda ordem deixou o art. 65 da CF sem conferir numa execução real,
        e o gate de lastro reprovou a citação por consequência.
        """
        assert extrair_citacoes(texto)[-1].artigo == "65"

    def test_janela_posterior_nao_rouba_artigo_de_outra_frase(self):
        """Janela curta: o art. 5º pertence à CF, não à Lei 14.133."""
        (lei,) = [
            c
            for c in extrair_citacoes("A Lei 14.133/2021 mudou tudo. Já o art. 5º trata")
            if c.sigla == "LEI"
        ]
        assert lei.artigo is None

    def test_texto_sem_norma_nao_inventa_citacao(self):
        assert extrair_citacoes("Discussão doutrinária sobre boa-fé objetiva.") == []

    def test_citacao_repetida_nao_duplica(self):
        texto = "a Lei 8.112/1990 e, mais adiante, novamente a Lei 8.112/1990"
        assert len(extrair_citacoes(texto)) == 1


@pytest.mark.unit
class TestVigenciaDeDispositivo:
    def test_revogacao_de_inciso_nao_revoga_o_artigo(self):
        """
        O art. 8º da Lei 8.112/1990 tem os incisos III e IV revogados e o caput
        em pleno vigor. Marcá-lo como revogado reprovaria toda questão sobre
        formas de provimento — uma reprovação errada ensina a ignorar o gate.
        """
        norma = montar_norma(
            norma_payload(
                [
                    disp("Art. 8, caput, Inciso 3 [Lei nº 8.112]", "Revogação", "Lei 9.527/1997"),
                    disp("Art. 8, caput, Inciso 4 [Lei nº 8.112]", "Revogação", "Lei 9.527/1997"),
                ]
            )
        )
        status = norma.status_do_artigo("8")

        assert status.revogado is False
        assert status.revogado_parcialmente is True
        assert "partes revogadas" in status.situacao

    def test_revogacao_do_artigo_inteiro_reprova(self):
        norma = montar_norma(
            norma_payload([disp("Art. 230 [Lei nº 8.112]", "Revogação", "Lei 9.783/1999")])
        )
        status = norma.status_do_artigo("230")

        assert status.revogado is True
        assert status.situacao == "REVOGADO"

    def test_alteracao_de_redacao_mantem_vigencia(self):
        norma = montar_norma(
            norma_payload([disp("Art. 37 [Lei nº 8.112]", "Alteração", "Lei 9.527/1997")])
        )
        status = norma.status_do_artigo("37")

        assert (status.revogado, status.alterado) == (False, True)
        assert "com alterações" in status.situacao

    def test_artigo_sem_registro_e_vigente(self):
        norma = montar_norma(norma_payload([disp("Art. 1 [Lei]", "Alteração", "Lei X")]))
        assert norma.status_do_artigo("99").situacao.startswith("VIGENTE")

    def test_disp_unico_nao_quebra_o_parser(self):
        """
        O conversor XML→JSON do Senado colapsa lista de um elemento em objeto.
        Sem normalizar, a norma nunca alterada é a que quebra o parser.
        """
        payload = norma_payload([])
        payload["DetalheDocumento"]["documentos"]["documento"][0]["disps"] = {
            "disp": disp("Art. 2 [Lei]", "Alteração", "Lei Y")
        }
        norma = montar_norma(payload)
        assert norma.total_dispositivos_alterados == 1

    def test_vira_evidencia_como_metadado_nunca_fundamento(self):
        """Sem texto normativo, a norma não pode ser promovida a fonte primária."""
        item = montar_norma(norma_payload([])).para_evidencia("Direito Administrativo")
        assert item.authority_level == "official_metadata"
        assert item.source_type == "statute"


# -------------------------------------------------------------------- Planalto


@pytest.mark.unit
class TestUrlsDoPlanalto:
    @pytest.mark.parametrize(
        ("referencia", "trecho"),
        [
            ("Lei 8.112/1990", "/leis/L8112cons.htm"),
            ("Lei 14.133/2021", "/_ato2019-2022/2021/lei/L14133.htm"),
            ("Decreto-Lei 2.848/1940", "/decreto-lei/Del2848cons.htm"),
            ("LC 95/1998", "/leis/lcp/Lcp95cons.htm"),
            ("Constituição Federal", "/constituicao/constituicao.htm"),
        ],
    )
    def test_gera_a_url_da_convencao_vigente_a_epoca(self, referencia, trecho):
        candidatas = urls_candidatas(resolver_citacao(referencia))
        assert any(trecho in u for u in candidatas), candidatas


@pytest.mark.unit
class TestExtracaoDeArtigo:
    def test_ignora_referencia_cruzada_em_minuscula(self):
        """'art. 121 deste Código' aparece dentro de outro artigo do CP."""
        texto = (
            "Art. 120. Perdão judicial.\n"
            "Parágrafo único. Aplica-se o art. 121 deste Código quando couber.\n"
            "Art. 121. Matar alguem:\n"
            "Pena - reclusão, de seis a vinte anos.\n"
            "Art. 122. Induzimento a suicídio.\n"
        )
        assert "Matar alguem" in TextoNorma("CP", texto, "u").artigo("121")

    def test_nao_confunde_artigo_com_sufixo(self):
        """'Art. 121-B' (feminicídio) é dispositivo autônomo, não o art. 121."""
        texto = "Art. 121. Matar alguem:\nArt. 121-B. Matar descendente:\nArt. 122. Outro.\n"
        recorte = TextoNorma("CP", texto, "u").artigo("121")
        assert "Matar alguem" in recorte
        assert "121-B" not in recorte

    def test_nao_confunde_artigo_com_prefixo(self):
        texto = "Art. 5º Todos são iguais.\nArt. 55. Perde o mandato.\n"
        assert "Todos são iguais" in TextoNorma("CF", texto, "u").artigo("5")

    def test_prefere_a_redacao_vigente_a_original(self):
        """No consolidado, a redação alterada vem logo depois da original."""
        texto = (
            "Art. 37. Redistribuição é o deslocamento do servidor.\n"
            "Art. 37. Redistribuição é o deslocamento de cargo de provimento efetivo.\n"
            "(Redação dada pela Lei nº 9.527, de 10.12.97)\n"
            "Art. 38. Substituição.\n"
        )
        recorte = TextoNorma("Lei 8.112", texto, "u").artigo("37")
        assert "cargo de provimento efetivo" in recorte

    def test_artigo_homonimo_distante_nao_sequestra_o_recorte(self):
        """O ADCT traz seu próprio 'Art. 5º' no fim da página da Constituição."""
        texto = (
            "Art. 5º Todos são iguais perante a lei.\n"
            "Art. 6º São direitos sociais.\n"
            + ("preenchimento. " * 3000)
            + "\nATO DAS DISPOSIÇÕES CONSTITUCIONAIS TRANSITÓRIAS\n"
            "Art. 5º Não se aplicam às eleições de 1988.\n"
        )
        recorte = TextoNorma("CF", texto, "u").artigo("5")
        assert "Todos são iguais" in recorte
        assert "eleições de 1988" not in recorte

    def test_artigo_ausente_devolve_none(self):
        assert TextoNorma("Lei", "Art. 1. Texto.\n", "u").artigo("42") is None


# ------------------------------------------------------------- jurisprudencias


@pytest.mark.unit
class TestJurisprudenciasAI:
    DECISAO = {
        "process_number": "AgInt no REsp 2240213 / SP",
        "process_type": "AgInt no REsp",
        "rapporteur": "Ministra REGINA HELENA COSTA",
        "adjudicating_body": "T1 - PRIMEIRA TURMA",
        "publication_date": "2026-06-29",
        "trial_date": "2026-06-24",
        "excerpt": "PROCESSUAL CIVIL. IMPROBIDADE ADMINISTRATIVA. DOLO CARACTERIZADO.",
        "url": "https://processo.stj.jus.br/processo/pesquisa/?num_registro=202503902031",
    }

    def test_agregador_nasce_secundario_nunca_primario(self):
        """
        O material vem de agregador comercial, não do portal do tribunal: não há
        como conferir que corresponde ao inteiro teor. Promovê-lo a
        `official_primary` faria o STJ Dados Abertos perder a disputa por âncora
        para uma fonte de autoridade menor.
        """
        item = decisao_para_evidencia(self.DECISAO, tribunal="stj")
        assert item.authority_level == "secondary"
        assert item.verification_status == "retrieved"
        assert item.source_type == "judgment"
        assert item.metadata["content_scope"] == "summary_or_excerpt"

    def test_resumo_do_agregador_nao_vira_inteiro_teor_por_tamanho(self):
        item = decisao_para_evidencia({**self.DECISAO, "summary": "EMENTA " * 150}, tribunal="stj")

        resultado = verificar(item)

        assert resultado.status_final == "identity_verified"
        assert any("resumo/trecho" in motivo for motivo in resultado.motivos)

    def test_decisao_que_apenas_cita_tema_recebe_ressalva(self):
        item = decisao_para_evidencia(
            {
                **self.DECISAO,
                "process_type": "RECLAMAÇÃO",
                "process_number": "Rcl 81227",
                "summary": ("Nesta decisão, aplica-se o Tema 1.069 de repercussão geral. " * 10),
            },
            tribunal="stf",
        )

        assert "não está atestado" in item.metadata["citation_caveat"]

    def test_preserva_a_identificacao_verificavel(self):
        item = decisao_para_evidencia(self.DECISAO, tribunal="stj")
        assert item.tribunal == "STJ"
        assert item.process_number == "AgInt no REsp 2240213 / SP"
        assert item.rapporteur == "Ministra REGINA HELENA COSTA"
        assert str(item.decision_date) == "2026-06-24"
        assert item.official_url.startswith("https://processo.stj.jus.br/")

    def test_marcacao_de_busca_nao_entra_no_texto(self):
        """A API destaca o termo buscado; a marcação não é do julgado."""
        item = decisao_para_evidencia(
            {**self.DECISAO, "excerpt": "houve <em>dolo</em> do agente"}, tribunal="stj"
        )
        assert "<em>" not in item.full_text
        assert "dolo" in item.full_text

    def test_ementa_prevalece_sobre_trecho_de_busca(self):
        item = decisao_para_evidencia(
            {**self.DECISAO, "summary": "EMENTA COMPLETA " * 20}, tribunal="stj"
        )
        assert item.full_text.startswith("EMENTA COMPLETA")

    def test_decisao_sem_texto_nasce_apenas_descoberta(self):
        item = decisao_para_evidencia(
            {**self.DECISAO, "excerpt": "", "summary": ""}, tribunal="stj"
        )
        assert item.verification_status == "discovered"


@pytest.mark.unit
class TestIdentidadeDaIntegraSTJ:
    ITEM = decisao_para_evidencia(TestJurisprudenciasAI.DECISAO, tribunal="stj")

    def test_localiza_o_mesmo_documento_por_numero_de_registro(self):
        registros = [
            {
                "SeqDocumento": 396697371,
                "dataPublicacao": "2026-06-29",
                "tipoDocumento": "ACÓRDÃO",
                "numeroRegistro": "202503902031",
                "processo": "REsp 2240213",
                "NM_MINISTRO": "REGINA HELENA COSTA",
                "recurso": "AgInt",
            }
        ]

        encontrado = localizar_metadado_integra(registros, self.ITEM)

        assert encontrado is not None
        assert encontrado["SeqDocumento"] == 396697371

    def test_nao_substitui_por_processo_apenas_semelhante(self):
        registros = [
            {
                "SeqDocumento": 999,
                "dataPublicacao": "2026-06-29",
                "numeroRegistro": "202503902099",
                "processo": "REsp 2240299",
                "NM_MINISTRO": "REGINA HELENA COSTA",
                "recurso": "AgInt",
            }
        ]

        assert localizar_metadado_integra(registros, self.ITEM) is None

    def test_identidade_ambigua_nao_enriquece(self):
        registro = {
            "dataPublicacao": "2026-06-29",
            "numeroRegistro": "202503902031",
            "processo": "REsp 2240213",
            "NM_MINISTRO": "REGINA HELENA COSTA",
            "recurso": "AgInt",
        }
        registros = [
            {**registro, "SeqDocumento": 1},
            {**registro, "SeqDocumento": 2},
        ]

        assert localizar_metadado_integra(registros, self.ITEM) is None


# -------------------------------------------------------------------- o log


@pytest.mark.unit
class TestRoteamentoDaFerramenta:
    def test_auto_usa_mesmos_criterios_do_orquestrador(self):
        assert (
            resolver_tribunal_da_busca(
                '"controle de constitucionalidade" omissão',
                "auto",
                "Direito Constitucional",
            )
            == "stf"
        )

    def test_tribunal_explicito_prevalece_sobre_roteamento(self):
        assert (
            resolver_tribunal_da_busca(
                '"controle de constitucionalidade" omissão',
                "stj",
                "Direito Constitucional",
            )
            == "stj"
        )


@pytest.mark.unit
class TestLogDePesquisa:
    def test_arvore_mostra_uma_linha_por_fonte_com_status(self):
        log = ResearchLog(request_id="req_teste")
        with log.bloco("PESQUISA", "Direito Civil") as bloco:
            with ResearchLog.fonte(bloco, "STJ") as r:
                r.concluir(3, unidade="acórdãos")
            with ResearchLog.fonte(bloco, "Senado") as r:
                r.concluir(0, unidade="normas")
            with ResearchLog.fonte(bloco, "DataJud") as r:
                r.pular("sem chave")
            with ResearchLog.fonte(bloco, "LexML") as r:
                r.falhar("anti-bot")

        arvore = bloco.render()
        assert "req_teste" in arvore
        assert "STJ" in arvore and "3 acórdãos" in arvore
        assert "∅" in arvore  # vazio não é o mesmo que falha
        assert "⊘" in arvore  # pulado não é o mesmo que vazio
        assert "✗" in arvore and "anti-bot" in arvore
        assert arvore.count("\n") == 4  # cabeçalho + 4 fontes, sem rodapé

    def test_zero_resultado_e_vazio_nao_sucesso(self):
        log = ResearchLog()
        with log.bloco("X") as bloco, ResearchLog.fonte(bloco, "F") as r:
            r.concluir(0)
        assert bloco.registros[0].status == "vazio"

    def test_excecao_marca_falha_e_repropaga(self):
        """Quem decide se a falha derruba a pesquisa é o orquestrador."""
        log = ResearchLog()
        with (
            log.bloco("X") as bloco,
            pytest.raises(RuntimeError),
            ResearchLog.fonte(bloco, "F"),
        ):
            raise RuntimeError("caiu")
        assert bloco.registros[0].status == "falha"
        assert "caiu" in bloco.registros[0].detalhe

    def test_serializa_para_json_auditavel(self):
        log = ResearchLog(request_id="req_x")
        with log.bloco("PESQUISA", "Direito Penal") as bloco:
            with ResearchLog.fonte(bloco, "STJ", "homicídio") as r:
                r.concluir(2, unidade="acórdãos", origem="cache")
            with ResearchLog.fonte(bloco, "Senado") as r:
                r.falhar("HTTP 500")

        dados = log.para_dict()
        fontes = dados["blocos"][0]["fontes"]
        assert dados["request_id"] == "req_x"
        assert fontes[0] == {
            "fonte": "STJ",
            "status": "ok",
            "itens": 2,
            "duracao_ms": pytest.approx(fontes[0]["duracao_ms"]),
            "origem": "cache",
            "consulta": "homicídio",
        }
        assert dados["fontes_com_falha"] == {"Senado": "HTTP 500"}

    def test_bloco_sem_fonte_nenhuma_nao_quebra(self):
        log = ResearchLog()
        with log.bloco("VAZIO") as bloco:
            pass
        assert "nenhuma fonte consultada" in bloco.render()

    def test_chamada_de_tool_sai_em_uma_linha(self):
        """A chamada do agente é evento avulso, não árvore."""
        log = ResearchLog(request_id="req_y")
        with log.chamada("legislacao", "Lei 8.112/1990 art. 37") as registro:
            registro.concluir(1, unidade="norma")

        (bloco,) = log.blocos
        assert bloco.registros[0].status == "ok"
        assert bloco.contexto == "Lei 8.112/1990 art. 37"


# ---------------------------------------------------------- gate de vigência


@pytest.mark.unit
class TestGateNormaRevogada:
    """
    O gate ficou inerte enquanto não havia `status_vigencia`. Agora decide —
    e o que ele **não** pode fazer é reprovar demais.
    """

    @staticmethod
    def _ctx(legislacao):
        return ContextoAvaliacao(
            disciplina="Direito Administrativo",
            texto_apoio="t",
            perguntas=["p"],
            legislacao_consultada=legislacao,
        )

    def test_artigo_revogado_reprova(self):
        gate = gate_revoked_law_use(
            self._ctx([{"norma": "Lei 8.112/1990", "artigo": "230", "revogado": True}]),
            "corpus_anchored",
        )
        assert gate.passed is False
        assert "art. 230" in gate.reason

    def test_inciso_revogado_nao_reprova_o_artigo(self):
        """O caput do art. 8º da Lei 8.112 vige; só dois incisos caíram."""
        gate = gate_revoked_law_use(
            self._ctx(
                [
                    {
                        "norma": "Lei 8.112/1990",
                        "artigo": "8",
                        "situacao": "VIGENTE (partes revogadas: Inciso 3)",
                        "revogado": False,
                    }
                ]
            ),
            "corpus_anchored",
        )
        assert gate.passed is True

    def test_segue_nao_bloqueante_enquanto_calibra(self):
        """Como o score em shadow: observa-se a taxa real antes de barrar."""
        gate = gate_revoked_law_use(
            self._ctx([{"norma": "L", "artigo": "1", "revogado": True}]), "corpus_anchored"
        )
        assert gate.blocking is False

    def test_sem_consulta_aprova_mas_diz_por_que(self):
        """Aprovar por falta de dado não pode parecer aprovação por mérito."""
        gate = gate_revoked_law_use(self._ctx([]), "corpus_anchored")
        assert gate.passed is True
        assert "nenhuma consulta" in gate.reason


# ------------------------------------------ lei oficial como lastro de citação


@pytest.mark.unit
class TestLeiOficialLastreiaCitacao:
    """
    Buscar o texto da lei não servia de nada para o gate de lastro: a citação
    era conferida só contra o RAG, então o pipeline lia o art. 27 da Lei
    9.868/1999 no Planalto e em seguida reprovava a citação por "falta de
    lastro". Ocorreu em execução real.
    """

    LEI_9868 = {
        "norma": "Lei nº 9.868 de 10/11/1999",
        "sigla": "LEI",
        "numero": 9868,
        "ano": 1999,
        "artigo": "27",
        "situacao": "VIGENTE (sem alteração registrada)",
        "revogado": False,
        "texto": "Art. 27. Ao declarar a inconstitucionalidade de lei ou ato normativo...",
    }

    @staticmethod
    def _rag_vazio():
        return ReferenciasRAGCollection()

    def test_lei_conferida_lastreia_a_citacao_da_lei(self):
        resultado = verificar_citacoes(
            "Aplica-se a Lei nº 9.868/1999 ao caso.",
            self._rag_vazio(),
            [self.LEI_9868],
        )
        (citacao,) = [c for c in resultado.citacoes if c.tipo == "lei_numerada"]
        assert citacao.verificada is True
        assert citacao.fonte_verificadora == "Lei nº 9.868 de 10/11/1999"

    def test_lei_conferida_lastreia_o_artigo(self):
        resultado = verificar_citacoes(
            "Conforme o art. 27 da Lei nº 9.868/1999.", self._rag_vazio(), [self.LEI_9868]
        )
        assert resultado.nao_verificadas == 0

    def test_artigo_sem_texto_obtido_nao_lastreia(self):
        """
        Saber que a norma existe não prova que o artigo citado existe nela.
        Sem o dispositivo em mãos, a citação continua sem lastro.
        """
        sem_texto = {**self.LEI_9868, "texto": None}
        resultado = verificar_citacoes("Conforme o art. 27 da lei.", self._rag_vazio(), [sem_texto])
        (artigo,) = [c for c in resultado.citacoes if c.tipo == "artigo"]
        assert artigo.verificada is False

    def test_lei_diferente_nao_lastreia(self):
        resultado = verificar_citacoes(
            "Aplica-se a Lei nº 14.133/2021.", self._rag_vazio(), [self.LEI_9868]
        )
        (citacao,) = [c for c in resultado.citacoes if c.tipo == "lei_numerada"]
        assert citacao.verificada is False

    def test_ano_divergente_nao_lastreia(self):
        resultado = verificar_citacoes(
            "Aplica-se a Lei nº 9.868/2020.", self._rag_vazio(), [self.LEI_9868]
        )
        (citacao,) = [c for c in resultado.citacoes if c.tipo == "lei_numerada"]
        assert citacao.verificada is False

    def test_sumula_nao_e_lastreada_por_lei(self):
        """Nem o Senado nem o Planalto indexam súmula: só o RAG lastreia."""
        resultado = verificar_citacoes(
            "Nos termos da Súmula 473.", self._rag_vazio(), [self.LEI_9868]
        )
        (citacao,) = [c for c in resultado.citacoes if c.tipo == "sumula"]
        assert citacao.verificada is False

    def test_lei_nao_conta_como_fonte_jurisprudencial(self):
        """
        Se contasse, `mixed_judgments` acusaria mistura de julgados por causa
        de uma lei — reprovação inteiramente artificial.
        """
        resultado = verificar_citacoes(
            "A Lei nº 9.868/1999 dispõe.", self._rag_vazio(), [self.LEI_9868]
        )
        assert resultado.fontes_jurisprudenciais_usadas == set()
        assert resultado.mistura_fontes is False

    def test_sem_legislacao_o_comportamento_e_o_de_antes(self):
        resultado = verificar_citacoes("Aplica-se a Lei nº 9.868/1999.", self._rag_vazio())
        assert resultado.nao_verificadas == resultado.total_citacoes

    def test_gate_de_citacao_aprova_com_lei_conferida(self):
        ctx = ContextoAvaliacao(
            disciplina="Direito Constitucional",
            texto_apoio="Discute-se a modulação de efeitos.",
            perguntas=["O art. 27 da Lei nº 9.868/1999 permite modulação?"],
            referencias_rag=ReferenciasRAGCollection(),
            legislacao_consultada=[self.LEI_9868],
        )
        assert gate_unsupported_legal_citation(ctx, "corpus_anchored").passed is True
