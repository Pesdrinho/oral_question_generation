"""
Fixtures compartilhadas dos testes.

Os modelos de saída das crews impõem contratos de tamanho que mudaram ao longo
do projeto (`texto_apoio` >= 500 caracteres e >= 150 palavras, `padrao_resposta`
>= 500 caracteres e >= 200 palavras, exatamente 2 perguntas). Construir esses
objetos à mão em cada teste produziu fixtures que envelheceram mal.

Os helpers abaixo produzem objetos **válidos por construção**. Testes que
precisam de conteúdo específico passam overrides; testes que precisam de um
objeto inválido constroem o modelo diretamente.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.oral_question_generation.models.base import (  # noqa: E402
    QuesitoCriterio,
    QuesitoPergunta,
    QuesitosFixos,
)
from src.oral_question_generation.models.crew_outputs import (  # noqa: E402
    AnswerCrewOutput,
    QuestionCrewOutput,
)

_PARAGRAFO_CENARIO = (
    "O município de Vale Novo publicou edital de concorrência para a contratação de "
    "serviços contínuos de conservação de vias urbanas, com vigência inicial de doze "
    "meses e possibilidade de prorrogação. Duas empresas apresentaram propostas dentro "
    "do prazo. Durante a sessão pública, a comissão constatou que a empresa mais bem "
    "classificada havia deixado de juntar certidão exigida no instrumento convocatório, "
    "mas juntou documento equivalente emitido por outro órgão na mesma data. A comissão "
    "concedeu prazo de dois dias úteis para regularização e, ao final, manteve a "
    "classificação original. A segunda colocada apresentou recurso administrativo "
    "sustentando que o edital não previa diligência dessa natureza e que a decisão "
    "alterou as condições de disputa já encerrada. A autoridade superior negou "
    "provimento ao recurso e homologou o certame. O contrato foi assinado e a execução "
    "iniciou-se no mês seguinte. Passados quatro meses, o órgão de controle interno "
    "instaurou procedimento de fiscalização e apontou possível vício na fase de "
    "habilitação, recomendando a suspensão dos pagamentos até manifestação da "
    "assessoria jurídica. A empresa contratada, por sua vez, comprovou a execução "
    "integral dos serviços no período e requereu o pagamento das parcelas vencidas, "
    "invocando a continuidade do serviço público e os efeitos já produzidos pelo "
    "ajuste. A assessoria jurídica foi então instada a se manifestar sobre a validade "
    "do procedimento e sobre os efeitos patrimoniais decorrentes da execução."
)

_PARAGRAFO_RESPOSTA = (
    "O candidato deve iniciar delimitando a fase do procedimento em que o vício foi "
    "identificado e distinguir as consequências conforme a natureza do defeito "
    "apontado. Espera-se que reconheça a diferença entre a juntada de documento novo, "
    "vedada após o encerramento da fase competitiva, e o esclarecimento de documento já "
    "apresentado, admitido como diligência destinada a esclarecer o conteúdo dos autos "
    "sem alterar a substância da proposta. A partir dessa distinção, deve avaliar se a "
    "conduta da comissão ampliou indevidamente as condições de disputa ou se apenas "
    "conferiu efetividade ao princípio do formalismo moderado, prestigiando a seleção "
    "da proposta mais vantajosa. Em seguida, o candidato deve enfrentar a competência do "
    "órgão de controle interno e os limites da recomendação de suspensão de pagamentos, "
    "diferenciando o controle de legalidade do juízo de conveniência administrativa. "
    "Deve ainda examinar a situação da contratada que executou integralmente o objeto, "
    "considerando a vedação ao enriquecimento sem causa da administração e a necessidade "
    "de apurar eventual má-fé ou concorrência do particular para o vício. Espera-se que "
    "articule a possibilidade de convalidação do ato quando o defeito for sanável e não "
    "acarretar lesão ao interesse público nem prejuízo a terceiros, contrapondo-a à "
    "hipótese de anulação com efeitos retroativos. Por fim, deve concluir de forma "
    "fundamentada sobre o pagamento das parcelas vencidas e sobre a continuidade do "
    "contrato, indicando as providências cabíveis e demonstrando coerência entre a "
    "premissa adotada e o desfecho proposto."
)

PERGUNTAS_VALIDAS = [
    "Considerando o cenário apresentado, analise a regularidade da diligência realizada "
    "pela comissão durante a sessão pública e explique quais critérios devem orientar a "
    "distinção entre esclarecimento de documento já apresentado e juntada de documento "
    "novo após o encerramento da fase competitiva.",
    "Discorra sobre os efeitos patrimoniais da execução já realizada pela empresa "
    "contratada na hipótese de o vício apontado pelo órgão de controle ser reconhecido, "
    "abordando os limites da recomendação de suspensão dos pagamentos e as providências "
    "que competem à autoridade administrativa.",
]

CONCEITOS_VALIDOS = {
    "conceito_0": "Não identifica a distinção exigida nem apresenta fundamentação pertinente",
    "conceito_1": "Identifica parcialmente a distinção, com fundamentação incompleta",
    "conceito_2": "Identifica a distinção e a fundamenta de forma adequada e coerente",
}


def texto_apoio_valido() -> str:
    """Texto de apoio que satisfaz os contratos atuais (>=500 chars, >=150 palavras)."""
    return _PARAGRAFO_CENARIO


def padrao_resposta_valido() -> str:
    """Padrão de resposta que satisfaz os contratos atuais (>=500 chars, >=200 palavras)."""
    return _PARAGRAFO_RESPOSTA


def criterio_valido() -> QuesitoCriterio:
    return QuesitoCriterio(**CONCEITOS_VALIDOS)


def quesitos_fixos_validos() -> QuesitosFixos:
    criterio = criterio_valido()
    return QuesitosFixos(
        argumentacao=criterio,
        raciocinio=criterio,
        comunicacao=criterio,
        vernaculo=criterio,
        linguagem_juridica=criterio,
    )


def quesito_pergunta_valido(quesito_variavel: str | None = None) -> QuesitoPergunta:
    return QuesitoPergunta(
        quesito_variavel=quesito_variavel or PERGUNTAS_VALIDAS[0],
        criterios=criterio_valido(),
    )


def make_question_output(**overrides) -> QuestionCrewOutput:
    """QuestionCrewOutput válido; `overrides` substitui campos individuais."""
    dados = {
        "id_materia": "ADM001",
        "disciplina": "Direito Administrativo",
        "texto_apoio": texto_apoio_valido(),
        "tipo_texto_apoio": "situação hipotética",
        "perguntas": list(PERGUNTAS_VALIDAS),
    }
    dados.update(overrides)
    return QuestionCrewOutput(**dados)


def make_answer_output(**overrides) -> AnswerCrewOutput:
    """AnswerCrewOutput válido; `overrides` substitui campos individuais."""
    dados = {"padrao_resposta": padrao_resposta_valido()}
    dados.update(overrides)
    return AnswerCrewOutput(**dados)


@pytest.fixture
def question_output() -> QuestionCrewOutput:
    return make_question_output()


@pytest.fixture
def answer_output() -> AnswerCrewOutput:
    return make_answer_output()


@pytest.fixture
def quesitos_especificos() -> list[QuesitoPergunta]:
    return [quesito_pergunta_valido(p) for p in PERGUNTAS_VALIDAS]


@pytest.fixture
def criterio() -> QuesitoCriterio:
    return criterio_valido()
