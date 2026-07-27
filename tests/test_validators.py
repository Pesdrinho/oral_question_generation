"""
Testes dos contratos Pydantic de `models/base.py`.

Estes modelos usam apenas constraints de `Field` (min_length, max_length,
pattern, ge/le) — não há validadores customizados. Os testes abaixo cobrem
exatamente o que os modelos garantem hoje.

Histórico: a versão anterior deste arquivo testava um conjunto de validadores
customizados (normalização de espaços, remoção de duplicatas, rejeição de
conceitos repetitivos) e um modelo `PerguntaComResposta`, ambos removidos do
código. As asserções semânticas mais ricas que aquele arquivo pretendia cobrir
passam a ser responsabilidade dos scorers em `validation/`.
"""

import os
import sys

import pytest
from pydantic import ValidationError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from src.oral_question_generation.models.base import (  # noqa: E402
    QuesitoCriterio,
    QuesitoPergunta,
    QuesitosFixos,
    ReferenciaLegal,
    TopicoAvaliacao,
)

CONCEITO_VALIDO_0 = "Ausência total de argumentação jurídica adequada"
CONCEITO_VALIDO_1 = "Argumentação jurídica precária com falhas significativas"
CONCEITO_VALIDO_2 = "Argumentação jurídica satisfatória e bem fundamentada"


@pytest.fixture
def criterio_valido() -> QuesitoCriterio:
    return QuesitoCriterio(
        conceito_0=CONCEITO_VALIDO_0,
        conceito_1=CONCEITO_VALIDO_1,
        conceito_2=CONCEITO_VALIDO_2,
    )


@pytest.mark.unit
class TestQuesitoCriterio:
    def test_tres_conceitos_obrigatorios_bastam(self, criterio_valido):
        assert criterio_valido.conceito_0 == CONCEITO_VALIDO_0
        assert criterio_valido.conceito_3 is None
        assert criterio_valido.conceito_4 is None

    def test_conceitos_opcionais_sao_aceitos(self):
        criterio = QuesitoCriterio(
            conceito_0=CONCEITO_VALIDO_0,
            conceito_1=CONCEITO_VALIDO_1,
            conceito_2=CONCEITO_VALIDO_2,
            conceito_3="Argumentação jurídica excelente e original",
            conceito_4="Argumentação jurídica excepcional e inovadora",
        )
        assert criterio.conceito_3 is not None
        assert criterio.conceito_4 is not None

    @pytest.mark.parametrize("campo", ["conceito_0", "conceito_1", "conceito_2"])
    def test_conceito_obrigatorio_ausente_deve_falhar(self, campo):
        dados = {
            "conceito_0": CONCEITO_VALIDO_0,
            "conceito_1": CONCEITO_VALIDO_1,
            "conceito_2": CONCEITO_VALIDO_2,
        }
        del dados[campo]
        with pytest.raises(ValidationError):
            QuesitoCriterio(**dados)

    def test_conceito_abaixo_de_10_caracteres_deve_falhar(self):
        with pytest.raises(ValidationError):
            QuesitoCriterio(
                conceito_0="curto",
                conceito_1=CONCEITO_VALIDO_1,
                conceito_2=CONCEITO_VALIDO_2,
            )


@pytest.mark.unit
class TestQuesitosFixos:
    def test_cinco_quesitos_completos_devem_passar(self, criterio_valido):
        quesitos = QuesitosFixos(
            argumentacao=criterio_valido,
            raciocinio=criterio_valido,
            comunicacao=criterio_valido,
            vernaculo=criterio_valido,
            linguagem_juridica=criterio_valido,
        )
        assert quesitos.argumentacao.conceito_2 == CONCEITO_VALIDO_2
        assert quesitos.linguagem_juridica.conceito_0 == CONCEITO_VALIDO_0

    def test_quesito_faltante_deve_falhar(self, criterio_valido):
        with pytest.raises(ValidationError):
            QuesitosFixos(
                argumentacao=criterio_valido,
                raciocinio=criterio_valido,
                comunicacao=criterio_valido,
                vernaculo=criterio_valido,
                # linguagem_juridica ausente
            )


@pytest.mark.unit
class TestQuesitoPergunta:
    def test_quesito_valido_deve_passar(self, criterio_valido):
        quesito = QuesitoPergunta(
            quesito_variavel="Analise os limites da autonomia federativa no caso apresentado",
            criterios=criterio_valido,
        )
        assert "autonomia federativa" in quesito.quesito_variavel
        assert quesito.criterios.conceito_1 == CONCEITO_VALIDO_1

    def test_quesito_variavel_abaixo_de_10_caracteres_deve_falhar(self, criterio_valido):
        with pytest.raises(ValidationError):
            QuesitoPergunta(quesito_variavel="curto", criterios=criterio_valido)

    def test_quesito_variavel_acima_de_5000_caracteres_deve_falhar(self, criterio_valido):
        with pytest.raises(ValidationError):
            QuesitoPergunta(quesito_variavel="x" * 5001, criterios=criterio_valido)

    def test_criterios_sao_obrigatorios(self):
        with pytest.raises(ValidationError):
            QuesitoPergunta(quesito_variavel="Analise os aspectos constitucionais")


@pytest.mark.unit
class TestReferenciaLegal:
    def test_referencia_valida_deve_passar(self):
        ref = ReferenciaLegal(
            tipo="lei",
            numero="8.666/1993",
            artigo="art. 37",
            descricao="Normas gerais de licitação e contratos administrativos",
        )
        assert ref.tipo == "lei"
        assert ref.numero == "8.666/1993"

    @pytest.mark.parametrize(
        "tipo",
        [
            "constituição",
            "lei",
            "decreto",
            "código",
            "súmula",
            "jurisprudência",
            "doutrina",
            "portaria",
            "resolução",
        ],
    )
    def test_todos_os_tipos_do_pattern_sao_aceitos(self, tipo):
        ref = ReferenciaLegal(tipo=tipo, descricao="Descrição suficientemente longa")
        assert ref.tipo == tipo

    def test_tipo_fora_do_pattern_deve_falhar(self):
        with pytest.raises(ValidationError):
            ReferenciaLegal(tipo="parecer", descricao="Descrição suficientemente longa")

    def test_campos_opcionais_podem_ser_nulos(self):
        ref = ReferenciaLegal(tipo="doutrina", descricao="Obra de referência sobre o tema")
        assert ref.numero is None
        assert ref.artigo is None

    def test_descricao_abaixo_de_10_caracteres_deve_falhar(self):
        with pytest.raises(ValidationError):
            ReferenciaLegal(tipo="lei", descricao="curta")

    def test_descricao_acima_de_200_caracteres_deve_falhar(self):
        with pytest.raises(ValidationError):
            ReferenciaLegal(tipo="lei", descricao="x" * 201)


@pytest.mark.unit
class TestTopicoAvaliacao:
    def test_topico_valido_deve_passar(self):
        topico = TopicoAvaliacao(
            topico_principal="Federalismo brasileiro",
            subtopicos=["Competências", "Autonomia", "Cooperação"],
            peso_avaliativo=0.8,
        )
        assert topico.topico_principal == "Federalismo brasileiro"
        assert len(topico.subtopicos) == 3

    def test_subtopicos_tem_default_vazio(self):
        topico = TopicoAvaliacao(topico_principal="Federalismo brasileiro")
        assert topico.subtopicos == []
        assert topico.peso_avaliativo is None

    def test_topico_abaixo_de_5_caracteres_deve_falhar(self):
        with pytest.raises(ValidationError):
            TopicoAvaliacao(topico_principal="abc")

    def test_topico_acima_de_100_caracteres_deve_falhar(self):
        with pytest.raises(ValidationError):
            TopicoAvaliacao(topico_principal="x" * 101)

    def test_mais_de_20_subtopicos_deve_falhar(self):
        with pytest.raises(ValidationError):
            TopicoAvaliacao(
                topico_principal="Federalismo brasileiro",
                subtopicos=[f"Subtópico {i}" for i in range(21)],
            )

    @pytest.mark.parametrize("peso", [-0.1, 1.1])
    def test_peso_fora_do_range_deve_falhar(self, peso):
        with pytest.raises(ValidationError):
            TopicoAvaliacao(topico_principal="Federalismo brasileiro", peso_avaliativo=peso)

    @pytest.mark.parametrize("peso", [0.0, 0.5, 1.0])
    def test_peso_nos_limites_deve_passar(self, peso):
        topico = TopicoAvaliacao(topico_principal="Federalismo brasileiro", peso_avaliativo=peso)
        assert topico.peso_avaliativo == peso
