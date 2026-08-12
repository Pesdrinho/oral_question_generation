"""
Testes dos scorers determinísticos e do agregador.

Enquanto `test_mutations_juridicas.py` verifica que defeitos jurídicos reais são
detectados, aqui o alvo são as bordas de cada scorer isoladamente: entrada
vazia, contrato violado, ausência de sinal e as regras de agregação que
sustentam a leitura do score.

Três invariantes atravessam o arquivo e valem mais que qualquer nota específica:

- gate bloqueante reprovado vence qualquer score;
- resultado de busca web nunca conta como lastro;
- dimensão sem sinal tem o peso redistribuído, não a nota zerada.
"""

from __future__ import annotations

import pytest

from src.oral_question_generation.config.constants import (
    PADRAO_RESPOSTA_MAX_PALAVRAS,
    PADRAO_RESPOSTA_MIN_PALAVRAS,
    PADRAO_RESPOSTA_POR_PERGUNTA_MAX_PALAVRAS,
    PADRAO_RESPOSTA_POR_PERGUNTA_MIN_PALAVRAS,
)
from src.oral_question_generation.models.quality_score import DimensionScore, GateResult
from src.oral_question_generation.models.rag_references import ReferenciasRAGCollection
from src.oral_question_generation.models.reference_question import ReferenceQuestion
from src.oral_question_generation.validation import (
    DIM_COERENCIA,
    DIM_ENUNCIADO,
    DIM_EVIDENCIA,
    DIM_HISTORICO,
    DIM_PERGUNTAS,
    DIM_RESPOSTA,
    ContextoAvaliacao,
    PoliticaDeScoreError,
    agregar,
    avaliar_questao,
    carregar_politica,
    comparar_com_corpus,
    pontuar_coerencia,
    pontuar_enunciado,
    pontuar_evidencia,
    pontuar_historico,
    pontuar_perguntas,
    pontuar_resposta,
)
from src.oral_question_generation.validation.base import (
    contar_palavras,
    dimensao_sem_sinal,
    jaccard_lexical,
    pontuar_faixa,
    sobreposicao_lexical,
)
from src.oral_question_generation.validation.constraints import (
    encontrar_termos_proibidos,
    tem_comando,
)
from src.oral_question_generation.validation.historical_comparator import (
    LIMIAR_DERIVACAO,
    LIMIAR_ORIGINAL,
    LIMIAR_REVISAR,
    ResultadoComparacao,
    Vizinho,
)

from .conftest import (
    PERGUNTAS_VALIDAS,
    contexto_gold,
    make_answer_output,
    make_question_output,
    padrao_resposta_gold,
    quesito_pergunta_valido,
    texto_apoio_valido,
)


def texto(*trechos: str) -> str:
    return " ".join(trechos)


def achados(dimensao) -> str:
    return " | ".join(dimensao.findings).lower()


# ---------------------------------------------------------------------------
# Utilitários compartilhados
# ---------------------------------------------------------------------------


class TestUtilitariosBase:
    def test_faixa_premia_valor_dentro_do_intervalo(self):
        assert pontuar_faixa(300, 200, 400) == 100.0

    def test_faixa_decai_proporcionalmente_fora_do_intervalo(self):
        """Quase certo e muito errado não podem receber a mesma nota."""
        quase = pontuar_faixa(190, 200, 400)
        longe = pontuar_faixa(150, 200, 400)
        assert 0 < longe < quase < 100

    def test_faixa_zera_apenas_alem_da_tolerancia(self):
        assert pontuar_faixa(0, 200, 400) == 0.0

    def test_sobreposicao_e_assimetrica(self):
        """A pergunta pergunta à resposta se foi coberta, não o contrário."""
        curto = "diligência documento habilitação"
        longo = texto(curto, "prazo recurso homologação contrato pagamento fiscalização")
        assert sobreposicao_lexical(curto, longo) == 1.0
        assert sobreposicao_lexical(longo, curto) < 1.0

    def test_sobreposicao_com_texto_vazio_e_zero(self):
        assert sobreposicao_lexical("", "qualquer coisa") == 0.0

    def test_jaccard_e_simetrico(self):
        a, b = "licitação diligência", "diligência recurso"
        assert jaccard_lexical(a, b) == jaccard_lexical(b, a)

    def test_dimensao_sem_sinal_nao_afirma_qualidade_ruim(self):
        """Ausência de evidência não é evidência de má qualidade."""
        dimensao = dimensao_sem_sinal(DIM_HISTORICO, "corpus vazio")
        assert dimensao.confidence == 0.0
        assert dimensao.score == 50.0

    def test_contexto_de_crew_outputs(self):
        contexto = ContextoAvaliacao.de_crew_outputs(
            make_question_output(),
            make_answer_output(),
            quesitos_especificos=[quesito_pergunta_valido(p) for p in PERGUNTAS_VALIDAS],
        )
        assert contexto.disciplina == "Direito Administrativo"
        assert len(contexto.perguntas) == 2
        assert contexto.consultas_rag == 0

    def test_consultas_rag_explicito_prevalece(self):
        """
        Consulta feita e vazia difere de consulta não feita.

        Só a segunda caracteriza RAG_NOT_USED, e a coleção de referências
        sozinha não distingue as duas.
        """
        contexto = contexto_gold(referencias_rag=ReferenciasRAGCollection(), total_consultas_rag=3)
        assert contexto.consultas_rag == 3


# ---------------------------------------------------------------------------
# Dimensão 1 — fundamentação
# ---------------------------------------------------------------------------


class TestEvidenceScorer:
    def test_todas_as_citacoes_lastreadas_pontuam_cheio(self):
        assert pontuar_evidencia(contexto_gold()).score == 100.0

    def test_lei_oficial_preparada_lastreia_variacoes_da_citacao(self):
        dimensao = pontuar_evidencia(
            contexto_gold(
                padrao_resposta=(
                    "O art. 27 da Lei nº 9.868/1999 autoriza restringir os efeitos. " * 30
                ),
                legislacao_consultada=[
                    {
                        "norma": "Lei nº 9.868 de 10/11/1999",
                        "numero": 9868,
                        "ano": 1999,
                        "artigo": "27",
                        "texto": "Art. 27. Ao declarar a inconstitucionalidade...",
                    }
                ],
            )
        )

        assert dimensao.score == 100.0
        assert "sem lastro" not in achados(dimensao)

    def test_sem_consulta_rag_desaba(self):
        dimensao = pontuar_evidencia(
            contexto_gold(referencias_rag=None, evidence_bundle=None, documento_ancora_titulo=None)
        )
        assert dimensao.score < 30
        assert "nenhuma consulta à base vetorial" in achados(dimensao)
        assert dimensao.confidence <= 0.25

    def test_resultado_web_nunca_vira_lastro(self):
        """
        Snippet não verifica citação jurídica.

        Duas execuções sem RAG, uma com dez resultados web e outra sem nenhum:
        a que teve web não pode pontuar melhor. Ela pontua pior, porque produz
        aparência de pesquisa sem lastro auditável.
        """
        sem_nada = pontuar_evidencia(
            contexto_gold(referencias_rag=None, evidence_bundle=None, documento_ancora_titulo=None)
        )
        so_web = pontuar_evidencia(
            contexto_gold(
                referencias_rag=None,
                evidence_bundle=None,
                documento_ancora_titulo=None,
                resultados_web=[{"titulo": f"resultado {i}"} for i in range(10)],
            )
        )
        assert so_web.score <= sem_nada.score

    def test_resposta_sem_citacao_nao_recebe_nota_maxima(self):
        """Não citar não é alucinar, mas também não é fundamentar."""
        dimensao = pontuar_evidencia(
            contexto_gold(padrao_resposta="O candidato deve analisar o caso com cuidado. " * 60)
        )
        assert 40 < dimensao.score < 100
        assert "sem citação jurídica" in achados(dimensao)

    def test_ancora_ignorada_penaliza(self):
        dimensao = pontuar_evidencia(contexto_gold(documento_ancora_titulo="REsp 111.111/SP"))
        assert "não sustenta nenhuma citação verificada" in achados(dimensao)
        assert dimensao.score < 100

    def test_confianca_cresce_com_o_numero_de_citacoes(self):
        poucas = pontuar_evidencia(
            contexto_gold(
                padrao_resposta="Conforme o art. 64, a diligência é admitida. " * 40,
            )
        )
        assert poucas.confidence < pontuar_evidencia(contexto_gold()).confidence

    def test_bundle_ausente_e_registrado(self):
        dimensao = pontuar_evidencia(contexto_gold(evidence_bundle=None))
        assert "sem evidencebundle" in achados(dimensao)


# ---------------------------------------------------------------------------
# Dimensão 2 — coerência
# ---------------------------------------------------------------------------


class TestCoherenceScorer:
    def test_questao_coerente_pontua_alto(self):
        assert pontuar_coerencia(contexto_gold()).score > 85

    def test_sem_perguntas_nao_ha_sinal(self):
        dimensao = pontuar_coerencia(contexto_gold(perguntas=[]))
        assert dimensao.confidence == 0.0

    def test_sem_resposta_avalia_so_a_ancoragem(self):
        dimensao = pontuar_coerencia(contexto_gold(padrao_resposta=""))
        assert dimensao.confidence < pontuar_coerencia(contexto_gold()).confidence
        assert "sem padrão de resposta" in achados(dimensao)

    def test_pior_pergunta_pesa_mais_que_a_media(self):
        """
        Uma pergunta ótima não compensa outra alheia ao caso.

        Se a agregação fosse a média simples, a nota ficaria em torno de 60 e a
        questão passaria — que é exatamente o defeito que se quer barrar.
        """
        fora = (
            "Disserte sobre a tentativa branca no crime de homicídio doloso, "
            "diferenciando desistência voluntária de arrependimento eficaz e explicando "
            "os reflexos de cada instituto na dosimetria da pena aplicada ao agente."
        )
        dimensao = pontuar_coerencia(contexto_gold(perguntas=[PERGUNTAS_VALIDAS[0], fora]))
        assert dimensao.score < 70
        assert "pergunta 2" in achados(dimensao)

    def test_coerencia_lexical_nao_decide_sozinha(self):
        """
        `validar_coerencia` entra com o menor peso.

        É sobreposição lexical sobre um dicionário fixo de temas; sustentar a
        dimensão nela devolveria o módulo morto ao caminho crítico.
        """
        from src.oral_question_generation.validation import coherence_scorer

        assert coherence_scorer.PESO_COERENCIA_GLOBAL < coherence_scorer.PESO_COBERTURA
        assert coherence_scorer.PESO_COERENCIA_GLOBAL < coherence_scorer.PESO_ANCORAGEM


# ---------------------------------------------------------------------------
# Dimensão 3 — perguntas
# ---------------------------------------------------------------------------


class TestQuestionDesignScorer:
    def test_perguntas_conformes_pontuam_cheio(self):
        assert pontuar_perguntas(contexto_gold()).score == 100.0

    def test_quantidade_diferente_de_dois_e_reprovada(self):
        dimensao = pontuar_perguntas(contexto_gold(perguntas=[PERGUNTAS_VALIDAS[0]]))
        assert "exatamente 2" in achados(dimensao)
        assert dimensao.score < 100

    def test_pergunta_curta_demais(self):
        dimensao = pontuar_perguntas(
            contexto_gold(perguntas=["Analise o caso.", PERGUNTAS_VALIDAS[1]])
        )
        assert "fora da faixa" in achados(dimensao)

    @pytest.mark.parametrize(
        ("termo", "categoria"),
        [
            ("configura", "c1"),
            ("Portanto", "c2"),
            ("nos termos", "c3"),
            ("a medida cabível", "c4"),
        ],
    )
    def test_termos_proibidos_por_categoria(self, termo, categoria):
        """As categorias C1-C4 são as do prompt, não invenção do scorer."""
        pergunta = (
            f"{termo} a hipótese narrada, "
            + "e considerando o cenário exposto pela banca examinadora, "
            "discorra sobre as providências que competem à autoridade administrativa "
            "diante da manifestação do órgão de controle interno e da execução já "
            "realizada pelo particular contratado no período fiscalizado agora."
        )
        dimensao = pontuar_perguntas(contexto_gold(perguntas=[pergunta, PERGUNTAS_VALIDAS[1]]))
        assert categoria in achados(dimensao)
        assert dimensao.score < 100

    def test_pergunta_sem_comando(self):
        sem_comando = (
            "A situação narrada no enunciado a respeito da diligência realizada pela "
            "comissão de licitação durante a sessão pública, bem como os efeitos "
            "patrimoniais decorrentes da execução contratual já verificada no período "
            "posterior à homologação pela autoridade superior competente naquele caso."
        )
        dimensao = pontuar_perguntas(contexto_gold(perguntas=[sem_comando, PERGUNTAS_VALIDAS[1]]))
        assert "verbo de comando" in achados(dimensao)

    def test_perguntas_redundantes(self):
        dimensao = pontuar_perguntas(
            contexto_gold(perguntas=[PERGUNTAS_VALIDAS[0], PERGUNTAS_VALIDAS[0]])
        )
        assert "se sobrepõem" in achados(dimensao)

    def test_sem_perguntas_nao_ha_sinal(self):
        assert pontuar_perguntas(contexto_gold(perguntas=[])).confidence == 0.0

    def test_constraints_reconhecem_comando_e_interrogacao(self):
        assert tem_comando("Discorra sobre o tema.")
        assert tem_comando("Qual a consequência disso?")
        assert not tem_comando("O caso narrado envolve licitação municipal.")

    def test_constraints_nao_acusam_prosa_neutra(self):
        """Falso positivo aqui puniria questão correta: 'arte' não é 'art.'."""
        assert encontrar_termos_proibidos("A comissão avaliou a arte do edital.") == []


# ---------------------------------------------------------------------------
# Dimensão 4 — enunciado
# ---------------------------------------------------------------------------


class TestStructuralScorer:
    def test_enunciado_conforme_pontua_alto(self):
        assert pontuar_enunciado(contexto_gold()).score > 90

    def test_texto_de_apoio_curto(self):
        dimensao = pontuar_enunciado(contexto_gold(texto_apoio="Um caso breve de licitação."))
        assert "fora da faixa" in achados(dimensao)
        assert dimensao.score < 90

    def test_sem_texto_de_apoio_nao_ha_sinal(self):
        assert pontuar_enunciado(contexto_gold(texto_apoio="")).confidence == 0.0

    @pytest.mark.parametrize(
        "identificador",
        ["CPF 123.456.789-00", "CNPJ 12.345.678/0001-99", "contato@exemplo.com.br"],
    )
    def test_dado_pessoal_no_enunciado(self, identificador):
        dimensao = pontuar_enunciado(
            contexto_gold(texto_apoio=texto(texto_apoio_valido(), identificador))
        )
        assert "dado pessoal não anonimizado" in achados(dimensao)

    def test_meta_descricao_zera_a_narratividade(self):
        """Resumir a busca não é narrar um caso."""
        dimensao = pontuar_enunciado(
            contexto_gold(
                texto_apoio=texto(
                    "Conforme os documentos recuperados, discute-se a validade do certame.",
                    texto_apoio_valido(),
                )
            )
        )
        assert "descreve os resultados da busca" in achados(dimensao)

    def test_escopo_e_avaliado_apenas_quando_ha_material(self):
        """Sem RAG não há contra o que medir extrapolação."""
        sem_rag = pontuar_enunciado(contexto_gold(referencias_rag=None))
        assert all("extrapola" not in f for f in sem_rag.findings)


# ---------------------------------------------------------------------------
# Dimensão 5 — padrão de resposta e quesitos
# ---------------------------------------------------------------------------


class TestAnswerScorer:
    def test_resposta_conforme_pontua_cheio(self):
        assert pontuar_resposta(contexto_gold()).score == 100.0

    def test_faixas_vem_da_fonte_unica(self):
        """
        O scorer lê `config/constants.py`, não os prompts divergentes.

        Antes da Fase 5 havia quatro números para a mesma regra; punir por
        qualquer um deles seria cobrar do gerador algo que ele não recebeu.
        """
        assert PADRAO_RESPOSTA_MIN_PALAVRAS == PADRAO_RESPOSTA_POR_PERGUNTA_MIN_PALAVRAS * 2
        assert PADRAO_RESPOSTA_MAX_PALAVRAS == PADRAO_RESPOSTA_POR_PERGUNTA_MAX_PALAVRAS * 2
        assert contar_palavras(padrao_resposta_gold()) >= PADRAO_RESPOSTA_MIN_PALAVRAS

    def test_resposta_curta_demais(self):
        dimensao = pontuar_resposta(contexto_gold(padrao_resposta="Resposta breve. " * 20))
        assert "fora da faixa" in achados(dimensao)
        assert dimensao.score < 100

    def test_sem_secoes_por_pergunta(self):
        corpo = padrao_resposta_gold().replace("RESPOSTA À PERGUNTA 2:", "")
        dimensao = pontuar_resposta(contexto_gold(padrao_resposta=corpo))
        assert "sem seção 'resposta à pergunta 2'" in achados(dimensao)

    def test_sem_secao_de_referencias(self):
        corpo = padrao_resposta_gold().replace("REFERÊNCIAS:", "Comentário final:")
        dimensao = pontuar_resposta(contexto_gold(padrao_resposta=corpo))
        assert "sem seção referências" in achados(dimensao)

    def test_quantidade_errada_de_quesitos(self):
        dimensao = pontuar_resposta(
            contexto_gold(quesitos_especificos=[quesito_pergunta_valido(PERGUNTAS_VALIDAS[0])])
        )
        assert "quesito(s) específico(s)" in achados(dimensao)
        assert dimensao.score < 100

    def test_quesito_aceita_lei_verificada_no_contexto(self):
        quesitos = [
            quesito_pergunta_valido("Explique a aplicação da Lei nº 9.868/1999 ao caso."),
            quesito_pergunta_valido(PERGUNTAS_VALIDAS[1]),
        ]
        dimensao = pontuar_resposta(
            contexto_gold(
                quesitos_especificos=quesitos,
                legislacao_consultada=[
                    {
                        "norma": "Lei nº 9.868 de 10/11/1999",
                        "numero": 9868,
                        "ano": 1999,
                        "artigo": "27",
                        "texto": "Art. 27. Ao declarar a inconstitucionalidade...",
                    }
                ],
            )
        )

        assert "fonte ausente" not in achados(dimensao)

    def test_resposta_de_checklist_e_recusada(self):
        dimensao = pontuar_resposta(contexto_gold(padrao_resposta="❌ Não. " * 200))
        assert "checklist" in achados(dimensao)

    def test_sem_resposta_e_sem_quesitos_nao_ha_sinal(self):
        dimensao = pontuar_resposta(contexto_gold(padrao_resposta="", quesitos_especificos=[]))
        assert dimensao.confidence == 0.0


# ---------------------------------------------------------------------------
# Dimensão 6 — comparação histórica
# ---------------------------------------------------------------------------


def referencia(reference_id: str, support_text: str, **over) -> ReferenceQuestion:
    dados = {
        "reference_id": reference_id,
        "discipline": "Direito Administrativo",
        "support_text": support_text,
        "questions": ["Discorra sobre o tema narrado."],
        "human_quality_level": "A",
        "origin": "prova_real",
    }
    dados.update(over)
    return ReferenceQuestion(**dados)


class TestHistoricalComparator:
    def test_corpus_vazio_degrada_graciosamente(self):
        """
        Sem corpus, a dimensão não opina.

        Nota baixa puniria a questão pela ausência de dados sobre ela; nota alta
        declararia originalidade sem ter olhado nada.
        """
        dimensao = pontuar_historico(contexto_gold(), corpus=[])
        assert dimensao.confidence == 0.0
        assert "corpus histórico indisponível" in achados(dimensao)

    def test_questao_original_pontua_cheio(self):
        corpus = [referencia("A-1", "Caso sobre desapropriação indireta de área rural.")]
        assert pontuar_historico(contexto_gold(), corpus, usar_embedding=False).score == 100.0

    def test_fingerprint_identico_e_duplicata(self):
        contexto = contexto_gold()
        copia = referencia("A-9", contexto.texto_apoio, questions=list(contexto.perguntas))
        dimensao = pontuar_historico(contexto, [copia], usar_embedding=False)
        assert dimensao.score == 0.0
        assert dimensao.confidence == 0.95

    def test_fallback_lexical_reporta_confianca_menor(self):
        corpus = [referencia("A-1", "Caso sobre desapropriação indireta de área rural.")]
        dimensao = pontuar_historico(contexto_gold(), corpus, usar_embedding=False)
        assert dimensao.confidence == 0.45

    def test_exemplar_negativo_nunca_e_atenuante(self):
        """Parecer com uma saída reprovada é repetir o defeito, não corrigi-lo."""
        contexto = contexto_gold()
        rejeitada = referencia(
            "C-3",
            contexto.texto_apoio,
            questions=list(contexto.perguntas),
            human_quality_level="C",
            origin="output_gerado",
        )
        dimensao = pontuar_historico(contexto, [rejeitada], usar_embedding=False)
        assert "já reprovada" in achados(dimensao)
        assert dimensao.score == 0.0

    def test_comparacao_prefere_a_mesma_disciplina(self):
        contexto = contexto_gold()
        resultado = comparar_com_corpus(
            contexto,
            [
                referencia("A-1", contexto.texto_apoio, discipline="Direito Penal"),
                referencia("A-2", "Outro caso administrativo qualquer."),
            ],
            usar_embedding=False,
        )
        assert resultado.corpus_consultado == 1
        assert resultado.vizinhos[0].reference_id == "A-2"

    @pytest.mark.parametrize(
        ("similaridade", "esperado"),
        [
            (LIMIAR_ORIGINAL - 0.01, "original"),
            (LIMIAR_ORIGINAL, "revisar"),
            (LIMIAR_REVISAR, "derivacao"),
            (LIMIAR_DERIVACAO + 0.01, "duplicata"),
        ],
    )
    def test_faixas_de_similaridade(self, similaridade, esperado):
        resultado = ResultadoComparacao(
            vizinhos=[Vizinho(reference_id="A-1", similaridade=similaridade, metodo="lexico")]
        )
        assert resultado.classificacao == esperado


# ---------------------------------------------------------------------------
# Agregação
# ---------------------------------------------------------------------------


def dimensoes_perfeitas() -> list[DimensionScore]:
    return [
        DimensionScore(dimension=nome, score=100.0, confidence=0.9)
        for nome in (
            DIM_EVIDENCIA,
            DIM_COERENCIA,
            DIM_PERGUNTAS,
            DIM_ENUNCIADO,
            DIM_RESPOSTA,
            DIM_HISTORICO,
        )
    ]


class TestScoreAggregator:
    def test_pesos_da_politica_somam_um(self):
        politica = carregar_politica()
        assert sum(politica["weights"].values()) == pytest.approx(1.0)
        assert politica["weights"][DIM_EVIDENCIA] == 0.25

    def test_politica_inexistente_falha_de_forma_tipada(self):
        with pytest.raises(PoliticaDeScoreError):
            carregar_politica("score_inexistente")

    def test_dimensao_fora_da_politica_falha(self):
        with pytest.raises(PoliticaDeScoreError):
            agregar([DimensionScore(dimension="dimensao_inventada", score=100.0)])

    def test_score_maximo_com_todas_as_dimensoes(self):
        relatorio = agregar(dimensoes_perfeitas())
        assert relatorio.quality_score == 100
        assert relatorio.verdict == "apta"

    def test_peso_de_dimensao_sem_sinal_e_redistribuido(self):
        """
        Os 10% do histórico ausente vão para as outras cinco, proporcionalmente.

        Zerar a nota puniria a questão por falta de dados; manter o peso com
        nota neutra arrastaria o score para o meio sem que nada tivesse sido
        medido.
        """
        dimensoes = dimensoes_perfeitas()
        dimensoes[-1] = dimensao_sem_sinal(DIM_HISTORICO, "corpus ausente")
        relatorio = agregar(dimensoes)

        assert relatorio.quality_score == 100
        historico = next(d for d in relatorio.dimensions if d.dimension == DIM_HISTORICO)
        assert historico.weight == 0.0
        assert sum(d.weight for d in relatorio.dimensions) == pytest.approx(1.0)
        evidencia = next(d for d in relatorio.dimensions if d.dimension == DIM_EVIDENCIA)
        assert evidencia.weight > 0.25

    def test_cobertura_incompleta_reduz_a_confianca(self):
        completo = agregar(dimensoes_perfeitas())
        dimensoes = dimensoes_perfeitas()
        dimensoes[-1] = dimensao_sem_sinal(DIM_HISTORICO, "corpus ausente")
        parcial = agregar(dimensoes)
        assert parcial.confidence_score < completo.confidence_score

    def test_dispersao_entre_sinais_reduz_a_confianca(self):
        """Dimensões que discordam descrevem mal a questão pela média."""
        concordes = agregar(
            [
                DimensionScore(dimension=d.dimension, score=70.0, confidence=0.9)
                for d in dimensoes_perfeitas()
            ]
        )
        discordes = agregar(
            [
                DimensionScore(
                    dimension=d.dimension,
                    score=100.0 if indice % 2 else 20.0,
                    confidence=0.9,
                )
                for indice, d in enumerate(dimensoes_perfeitas())
            ]
        )
        assert discordes.confidence_score < concordes.confidence_score

    def test_gate_bloqueante_vence_score_maximo(self):
        """A separação que sustenta o desenho inteiro."""
        relatorio = agregar(
            dimensoes_perfeitas(),
            [
                GateResult(
                    gate_id="unverified_citation",
                    passed=False,
                    blocking=True,
                    reason="citação sem lastro",
                )
            ],
        )
        assert relatorio.quality_score == 100
        assert relatorio.verdict == "inaceitavel"
        assert relatorio.publicavel is False

    def test_gate_nao_bloqueante_nao_reprova(self):
        relatorio = agregar(
            dimensoes_perfeitas(),
            [
                GateResult(
                    gate_id="official_primary_source_missing",
                    passed=False,
                    blocking=False,
                    reason="âncora é chunk do corpus",
                )
            ],
        )
        assert relatorio.verdict == "apta"

    def test_shadow_mode_nunca_publica(self):
        relatorio = agregar(dimensoes_perfeitas())
        assert relatorio.score_mode == "shadow"
        assert relatorio.publicavel is False

    def test_recomendacoes_priorizam_as_dimensoes_mais_fracas(self):
        dimensoes = dimensoes_perfeitas()
        dimensoes[0] = DimensionScore(
            dimension=DIM_EVIDENCIA, score=10.0, recommendations=["Corrigir o lastro."]
        )
        dimensoes[1] = DimensionScore(
            dimension=DIM_COERENCIA, score=80.0, recommendations=["Reancorar a resposta."]
        )
        relatorio = agregar(dimensoes)
        assert relatorio.recommendations[0] == "Corrigir o lastro."

    def test_versao_do_score_vem_da_politica(self):
        relatorio = agregar(dimensoes_perfeitas())
        assert relatorio.score_version == carregar_politica()["score_version"]

    def test_avaliar_questao_produz_todas_as_dimensoes(self):
        relatorio = avaliar_questao(contexto_gold(), usar_embedding=False)
        assert {d.dimension for d in relatorio.dimensions} == {
            DIM_EVIDENCIA,
            DIM_COERENCIA,
            DIM_PERGUNTAS,
            DIM_ENUNCIADO,
            DIM_RESPOSTA,
            DIM_HISTORICO,
        }
        assert relatorio.bundle_id == "bundle-gold-001"

    def test_vizinhos_historicos_entram_no_relatorio(self):
        contexto = contexto_gold()
        corpus = [referencia("A-9", contexto.texto_apoio, questions=list(contexto.perguntas))]
        relatorio = avaliar_questao(contexto, corpus=corpus, usar_embedding=False)
        assert relatorio.nearest_reference_questions[0]["reference_id"] == "A-9"
        assert relatorio.nearest_reference_questions[0]["similaridade"] == 1.0

    def test_relatorio_expoe_motivos_legiveis(self):
        """O revisor precisa saber o porquê, não só o número."""
        relatorio = avaliar_questao(
            contexto_gold(referencias_rag=None, evidence_bundle=None, documento_ancora_titulo=None),
            usar_embedding=False,
        )
        motivos = " | ".join(relatorio.motivos())
        assert DIM_EVIDENCIA in motivos
        assert "sem lastro" in motivos
        assert "confiança" in motivos
        assert any("base vetorial" in r for r in relatorio.recommendations)
