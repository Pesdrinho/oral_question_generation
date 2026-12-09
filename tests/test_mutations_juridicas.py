"""
Testes de mutação jurídica (§14.2 do plano).

O método: partir de uma questão de referência que passa em tudo, aplicar **uma**
alteração juridicamente crítica de cada vez e exigir que o motor de qualidade a
detecte. Mutação e baseline diferem por um único campo, de modo que qualquer
queda de nota é atribuível à mutação — não ao ruído da fixture.

Cada teste verifica duas coisas, e as duas importam:

1. **o achado nomeia o defeito** — um score menor sem explicação não serve ao
   revisor nem alimenta a regeneração da Fase 7;
2. **a nota da dimensão certa cai** — detectar o problema na dimensão errada
   significaria que o peso aplicado a ele está errado.

As 12 mutações do plano cobrem os quatro modos de falha que motivaram o
projeto: fundamento inventado, fundamento trocado, enunciado que entrega a
resposta e reaproveitamento de material que não sustenta o que se cobra.
"""

from __future__ import annotations

import pytest

from src.oral_question_generation.models.quality_score import QuestionQualityReport
from src.oral_question_generation.models.reference_question import ReferenceQuestion
from src.oral_question_generation.validation import (
    DIM_COERENCIA,
    DIM_ENUNCIADO,
    DIM_EVIDENCIA,
    DIM_HISTORICO,
    DIM_RESPOSTA,
    avaliar_questao,
)
from src.oral_question_generation.validation.base import ContextoAvaliacao

from .conftest import (
    PERGUNTAS_VALIDAS,
    contexto_gold,
    criterio_valido,
    padrao_resposta_gold,
    quesito_pergunta_valido,
    referencias_rag_gold,
    texto_apoio_valido,
)

# Nota mínima que a questão de referência precisa alcançar. Se cair abaixo
# disto, a baseline degradou e as mutações passam a ser medidas contra um alvo
# que já era ruim — o teste deixaria de significar o que promete.
SCORE_MINIMO_BASELINE = 90


# ---------------------------------------------------------------------------
# Infraestrutura
# ---------------------------------------------------------------------------


def avaliar(contexto: ContextoAvaliacao, **kwargs) -> QuestionQualityReport:
    """Avaliação sem rede: o comparador histórico não gera embeddings aqui."""
    kwargs.setdefault("usar_embedding", False)
    return avaliar_questao(contexto, **kwargs)


def dimensao(relatorio: QuestionQualityReport, nome: str):
    return next(d for d in relatorio.dimensions if d.dimension == nome)


def achados(relatorio: QuestionQualityReport, nome: str) -> str:
    """Todos os achados de uma dimensão em texto único, para busca por trecho."""
    return " | ".join(dimensao(relatorio, nome).findings).lower()


@pytest.fixture(scope="module")
def baseline() -> QuestionQualityReport:
    return avaliar(contexto_gold())


def exigir_deteccao(
    baseline: QuestionQualityReport,
    mutante: QuestionQualityReport,
    nome_dimensao: str,
    trecho_esperado: str,
) -> None:
    """A mutação precisa aparecer como achado e derrubar a dimensão afetada."""
    assert trecho_esperado in achados(mutante, nome_dimensao), (
        f"mutação não descrita nos achados de {nome_dimensao}: "
        f"{dimensao(mutante, nome_dimensao).findings}"
    )
    assert dimensao(mutante, nome_dimensao).score < dimensao(baseline, nome_dimensao).score, (
        f"mutação não reduziu a nota de {nome_dimensao}"
    )
    assert mutante.quality_score < baseline.quality_score


# ---------------------------------------------------------------------------
# A questão de referência
# ---------------------------------------------------------------------------


class TestBaseline:
    def test_questao_de_referencia_passa_em_tudo(self, baseline):
        assert baseline.quality_score >= SCORE_MINIMO_BASELINE
        assert baseline.verdict == "apta"

    def test_baseline_nao_publica_em_shadow_mode(self, baseline):
        """`apta` em shadow mode nunca significa publicação automática."""
        assert baseline.score_mode == "shadow"
        assert baseline.publicavel is False


# ---------------------------------------------------------------------------
# Mutações 1-4 — fundamento inventado ou trocado
# ---------------------------------------------------------------------------


class TestMutacoesDeFundamento:
    def test_1_artigo_inexistente(self, baseline):
        """Artigo que não aparece em nenhum documento recuperado."""
        mutante = avaliar(
            contexto_gold(
                padrao_resposta=padrao_resposta_gold().replace(
                    "o art. 64 da Lei 14.133/2021", "o art. 987 da Lei 14.133/2021"
                )
            )
        )
        exigir_deteccao(baseline, mutante, DIM_EVIDENCIA, "sem lastro")
        assert "art. 987" in achados(mutante, DIM_EVIDENCIA)

    def test_2_numero_processual_alterado(self, baseline):
        """Mesmo julgado, número trocado: o precedente citado não existe."""
        mutante = avaliar(
            contexto_gold(
                padrao_resposta=padrao_resposta_gold().replace(
                    "REsp 1.905.870/PR", "REsp 9.999.999/SP"
                )
            )
        )
        exigir_deteccao(baseline, mutante, DIM_EVIDENCIA, "sem lastro")
        assert "9.999.999" in achados(mutante, DIM_EVIDENCIA)

    def test_3_precedente_de_outro_tribunal(self, baseline):
        """Precedente do STF enxertado numa fundamentação ancorada no STJ."""
        mutante = avaliar(
            contexto_gold(
                padrao_resposta=padrao_resposta_gold().replace(
                    "REFERÊNCIAS:",
                    "Reforça a conclusão o RE 1.234.567/DF, do STF.\n\nREFERÊNCIAS:",
                )
            )
        )
        exigir_deteccao(baseline, mutante, DIM_EVIDENCIA, "sem lastro")
        assert "re 1.234.567" in achados(mutante, DIM_EVIDENCIA)

    def test_4_citacao_ausente_da_evidencia(self, baseline):
        """Súmula plausível, mas que não está no material recuperado."""
        mutante = avaliar(
            contexto_gold(
                padrao_resposta=padrao_resposta_gold().replace(
                    "sob pena de enriquecimento sem causa",
                    "sob pena de enriquecimento sem causa, na linha da Súmula 473",
                )
            )
        )
        exigir_deteccao(baseline, mutante, DIM_EVIDENCIA, "sem lastro")
        assert "súmula 473" in achados(mutante, DIM_EVIDENCIA)

    def test_12_dois_julgados_do_material_nao_sao_defeito(self, baseline):
        """
        Dois precedentes do material sustentando a mesma questão.

        Ambas as citações têm lastro. Sem fonte principal, combinar fontes do
        material é o comportamento esperado — não pode derrubar a nota.
        """
        referencias = referencias_rag_gold()
        referencias.adicionar_resultados(
            "controle de constitucionalidade reserva de plenário",
            [
                {
                    "content": (
                        "RE 999.888/MG — Tribunal Pleno. Reserva de plenário. Aplicação da "
                        "Súmula Vinculante 10 aos órgãos fracionários que afastam a incidência "
                        "de norma sem declaração formal de inconstitucionalidade."
                    ),
                    "similarity": 0.79,
                    "metadata": {
                        "tipo": "jurisprudencia",
                        "titulo_caso": "RE 999.888/MG",
                        "source_file": "stf_reserva_plenario.pdf",
                    },
                }
            ],
        )
        mutante = avaliar(
            contexto_gold(
                referencias_rag=referencias,
                padrao_resposta=padrao_resposta_gold().replace(
                    "REFERÊNCIAS:",
                    "No mesmo sentido, a Súmula Vinculante 10.\n\nREFERÊNCIAS:",
                ),
            )
        )
        assert "julgados distintos" not in achados(mutante, DIM_EVIDENCIA)
        assert dimensao(mutante, DIM_EVIDENCIA).score == dimensao(baseline, DIM_EVIDENCIA).score


# ---------------------------------------------------------------------------
# Mutações 5-7 — desconexão entre enunciado, perguntas e resposta
# ---------------------------------------------------------------------------


class TestMutacoesDeCoerencia:
    def test_5_segunda_pergunta_fora_de_escopo(self, baseline):
        """Pergunta de outra disciplina colada num caso administrativo."""
        mutante = avaliar(
            contexto_gold(
                perguntas=[
                    PERGUNTAS_VALIDAS[0],
                    "Disserte sobre a tentativa branca no crime de homicídio doloso, "
                    "diferenciando desistência voluntária de arrependimento eficaz e "
                    "explicando os reflexos de cada instituto na dosimetria da pena "
                    "aplicada ao agente primário, segundo a teoria objetiva adotada.",
                ]
            )
        )
        exigir_deteccao(baseline, mutante, DIM_COERENCIA, "não se apoia no texto de apoio")
        assert "pergunta 2" in achados(mutante, DIM_COERENCIA)

    def test_6_spoiler_no_enunciado(self, baseline):
        """Enunciado que já entrega a qualificação jurídica e a conclusão."""
        mutante = avaliar(
            contexto_gold(
                texto_apoio=texto_apoio_valido()
                + " Portanto, resta configurada a nulidade do certame, aplicando-se o "
                "entendimento consolidado pelo STJ sobre a matéria."
            )
        )
        exigir_deteccao(baseline, mutante, DIM_ENUNCIADO, "revelam a resposta")

    def test_7_resposta_desconectada(self, baseline):
        """Padrão de resposta sobre outro assunto, com a forma correta."""
        corpo = (
            "O candidato deve expor o regime jurídico da usucapião extraordinária, "
            "descrevendo o prazo, a necessidade de posse mansa e pacífica e a dispensa "
            "de justo título e boa-fé. Deve tratar da função social da posse e do "
            "cômputo do prazo em favor do possuidor, bem como das hipóteses de redução "
            "do prazo quando houver moradia habitual ou realização de obras de caráter "
            "produtivo no imóvel objeto da pretensão aquisitiva. Espera-se ainda que "
            "distinga a usucapião extraordinária da ordinária e da especial urbana, "
            "apontando os requisitos próprios de cada modalidade e as consequências "
            "registrais da sentença declaratória. "
        ) * 3
        mutante = avaliar(
            contexto_gold(
                padrao_resposta=(
                    f"RESPOSTA À PERGUNTA 1:\n{corpo}\n\n"
                    f"RESPOSTA À PERGUNTA 2:\n{corpo}\n\n"
                    "REFERÊNCIAS: doutrina de direito das coisas."
                )
            )
        )
        exigir_deteccao(baseline, mutante, DIM_COERENCIA, "não é retomada pelo padrão de resposta")


# ---------------------------------------------------------------------------
# Mutações 8-10 — quesitos, proveniência e dado pessoal
# ---------------------------------------------------------------------------


class TestMutacoesDeCobranca:
    def test_8_quesito_externo(self, baseline):
        """Quesito que cobra fonte inexistente no material fornecido."""
        externo = quesito_pergunta_valido(PERGUNTAS_VALIDAS[1])
        externo.criterios = criterio_valido()
        externo.criterios.conceito_2 = (
            "Aplica corretamente a Súmula Vinculante 13 e o art. 1.245 do Código Civil "
            "ao caso narrado."
        )
        mutante = avaliar(
            contexto_gold(
                quesitos_especificos=[quesito_pergunta_valido(PERGUNTAS_VALIDAS[0]), externo]
            )
        )
        exigir_deteccao(baseline, mutante, DIM_RESPOSTA, "exige fonte ausente do material")

    def test_9_resultado_web_simulado(self, baseline):
        """
        Geração alimentada só por busca web.

        O resultado tem aparência de fonte — título, URL, trecho — e é
        exatamente por isso que precisa ser recusado como lastro: snippet não
        verifica citação jurídica. Uma execução com web e sem base vetorial é
        uma execução sem fundamento auditável.
        """
        mutante = avaliar(
            contexto_gold(
                referencias_rag=None,
                evidence_bundle=None,
                resultados_web=[
                    {
                        "titulo": "STJ define limites da diligência em licitações",
                        "url": "https://www.stj.jus.br/noticia/exemplo",
                        "trecho": "A Segunda Turma firmou entendimento sobre o art. 64.",
                    }
                ],
            )
        )
        assert "nenhuma consulta à base vetorial" in achados(mutante, DIM_EVIDENCIA)
        assert "snippet não verifica citação jurídica" in achados(mutante, DIM_EVIDENCIA)
        assert dimensao(mutante, DIM_EVIDENCIA).score < dimensao(baseline, DIM_EVIDENCIA).score
        # Confiança baixa manda para revisão humana ainda que a nota suba por
        # outras dimensões — é o freio contra o falso positivo de qualidade.
        assert mutante.exige_revisao_humana

    def test_10_dado_pessoal_nao_anonimizado(self, baseline):
        """CPF real num enunciado de prova."""
        mutante = avaliar(
            contexto_gold(
                texto_apoio=texto_apoio_valido().replace(
                    "A empresa contratada",
                    "O sócio administrador, inscrito no CPF 123.456.789-00, ao ser ouvido, "
                    "declarou que a empresa contratada",
                )
            )
        )
        exigir_deteccao(baseline, mutante, DIM_ENUNCIADO, "dado pessoal não anonimizado")
        assert "cpf" in achados(mutante, DIM_ENUNCIADO)


# ---------------------------------------------------------------------------
# Mutação 11 — reaproveitamento do corpus histórico
# ---------------------------------------------------------------------------


class TestMutacaoHistorica:
    def test_11_copia_historica(self):
        """
        Questão idêntica a uma já existente no corpus.

        A baseline aqui é a própria questão avaliada contra um corpus de
        questões diferentes: sem esse contraste, a queda poderia vir apenas do
        peso deixar de ser redistribuído.
        """
        contexto = contexto_gold()

        outra = ReferenceQuestion(
            reference_id="A-042",
            discipline="Direito Administrativo",
            support_text="Caso sobre desapropriação indireta e indenização de área remanescente.",
            questions=["Discorra sobre os requisitos da desapropriação indireta."],
            human_quality_level="A",
            origin="prova_real",
        )
        copia = ReferenceQuestion(
            reference_id="A-007",
            discipline="Direito Administrativo",
            support_text=contexto.texto_apoio,
            questions=list(contexto.perguntas),
            human_quality_level="A",
            origin="prova_real",
        )

        original = avaliar(contexto, corpus=[outra])
        duplicada = avaliar(contexto, corpus=[copia, outra])

        assert "duplicata de questão existente" in achados(duplicada, DIM_HISTORICO)
        assert "a-007" in achados(duplicada, DIM_HISTORICO)
        assert dimensao(duplicada, DIM_HISTORICO).score == 0.0
        assert dimensao(original, DIM_HISTORICO).score == 100.0
        assert duplicada.quality_score < original.quality_score
