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


# ---------------------------------------------------------------------------
# Fixtures de qualidade (Fase 5)
#
# Os helpers acima produzem o mínimo que os contratos Pydantic aceitam. Os
# scorers medem outra coisa: o alvo de qualidade, não o piso de rejeição. Uma
# questão "válida por construção" não é uma questão boa — ela não tem lastro
# RAG, seções de resposta nem extensão de prova real.
#
# Os helpers abaixo produzem uma questão **de referência**: a que o sistema
# deveria gerar. É contra ela que os testes de mutação medem a queda de nota,
# porque uma baseline medíocre esconderia mutações que só derrubam alguns pontos.
# ---------------------------------------------------------------------------

_CONTEUDO_ANCORA = (
    "REsp 1.905.870/PR — Segunda Turma. Licitação. Diligência destinada a esclarecer "
    "documento já apresentado. Distinção entre esclarecimento e juntada de documento novo. "
    "A Corte assentou que a diligência prevista no art. 64 da Lei 14.133/2021 destina-se a "
    "esclarecer ou complementar a instrução do processo, sendo vedada a inclusão de documento "
    "que deveria constar originariamente da proposta. Admite-se, contudo, a apresentação de "
    "documento que apenas comprove condição preexistente à data da sessão, hipótese em que não "
    "há alteração das condições de disputa nem ofensa à isonomia entre os licitantes. O "
    "formalismo moderado orienta a interpretação do instrumento convocatório, de modo que "
    "irregularidade sanável não conduz à inabilitação automática quando ausente prejuízo ao "
    "interesse público. Reconhecida a execução integral do objeto por particular de boa-fé, a "
    "administração responde pelo valor correspondente, sob pena de enriquecimento sem causa."
)

_CONTEUDO_NORMA = (
    "Lei 14.133/2021. Art. 64. Após a entrega dos documentos de habilitação, não será permitida "
    "a substituição ou a apresentação de novos documentos, salvo em sede de diligência para "
    "complementação de informações acerca dos documentos já apresentados pelos licitantes e "
    "desde que necessária para apurar fatos existentes à época da abertura do certame, bem como "
    "para atualização de documentos cuja validade tenha expirado após a data de recebimento das "
    "propostas. Art. 71. Encerradas as fases de julgamento e habilitação, o processo licitatório "
    "será encaminhado à autoridade superior, que poderá determinar o retorno dos autos para "
    "saneamento de irregularidades, revogar a licitação por motivo de conveniência e "
    "oportunidade, proceder à anulação da licitação por ilegalidade insanável, ou adjudicar o "
    "objeto e homologar a licitação. Art. 117. A execução do contrato será acompanhada pela "
    "fiscalização exercida por representante da Administração especialmente designado, a quem "
    "compete anotar as ocorrências e determinar a regularização das faltas observadas."
)

TITULO_ANCORA = "REsp 1.905.870/PR"
TITULO_NORMA = "Lei 14.133/2021"

_RESPOSTA_1 = (
    _PARAGRAFO_RESPOSTA
    + " No caso narrado, o art. 64 da Lei 14.133/2021 admite a diligência destinada a "
    "complementar informação sobre documento já apresentado, desde que o fato a ser "
    "comprovado seja anterior à abertura do certame. O documento equivalente emitido por "
    "outro órgão na mesma data comprova condição preexistente e, por isso, não configura "
    "juntada de documento novo, de modo que a conduta da comissão encontra amparo na "
    "delimitação feita pelo julgado recuperado. O candidato deve articular esse ponto com o "
    "formalismo moderado, demonstrando que a inabilitação automática por irregularidade "
    "sanável frustraria a seleção da proposta mais vantajosa sem qualquer ganho de isonomia, "
    "e que a ampliação indevida das condições de disputa só ocorreria se o documento "
    "atestasse fato posterior à sessão. Espera-se, ainda, que distinga a diligência do "
    "saneamento posterior, indicando que ambos convivem no procedimento sem se confundirem, e "
    "que conclua de forma coerente com a premissa que tiver adotado, sem oscilar entre "
    "fundamentos incompatíveis ao longo da exposição oral."
)

_RESPOSTA_2 = (
    _PARAGRAFO_RESPOSTA
    + " Quanto aos efeitos patrimoniais, o candidato deve reconhecer que o reconhecimento do "
    "vício não autoriza, por si só, a retenção indefinida dos pagamentos. A recomendação do "
    "órgão de controle interno não substitui a decisão da autoridade competente, a quem cabe "
    "deliberar sobre saneamento, anulação ou convalidação. Comprovada a execução integral do "
    "objeto por particular de boa-fé, a administração responde pelo valor correspondente, sob "
    "pena de enriquecimento sem causa, ressalvada a apuração de eventual concorrência do "
    "contratado para o defeito. Espera-se que o candidato relacione essa conclusão ao caso "
    "concreto, indicando as providências cabíveis à autoridade administrativa e a necessidade "
    "de instaurar procedimento próprio antes de qualquer glosa, e que sustente a solução "
    "proposta com coerência entre a premissa adotada e o desfecho apresentado."
)

_REFERENCIAS_GOLD = (
    "REFERÊNCIAS: REsp 1.905.870/PR, Segunda Turma; Lei 14.133/2021, art. 64 e art. 71."
)


def padrao_resposta_gold() -> str:
    """Padrão de resposta na forma e na extensão que os prompts pedem."""
    return (
        "RESPOSTA À PERGUNTA 1:\n"
        f"{_RESPOSTA_1}\n\n"
        "RESPOSTA À PERGUNTA 2:\n"
        f"{_RESPOSTA_2}\n\n"
        f"{_REFERENCIAS_GOLD}"
    )


def referencias_rag_gold():
    """
    Coleção RAG que dá lastro às citações do padrão de resposta gold.

    Um julgado (a âncora) e uma norma. A separação importa: `citation_validator`
    só acusa mistura de fontes entre documentos *jurisprudenciais*, porque a lei
    complementa o julgado sem trocar o precedente que fundamenta a questão.
    """
    from src.oral_question_generation.models.rag_references import ReferenciasRAGCollection

    colecao = ReferenciasRAGCollection()
    colecao.adicionar_resultados(
        "diligência licitação documento novo esclarecimento",
        [
            {
                "content": _CONTEUDO_ANCORA,
                "similarity": 0.88,
                "metadata": {
                    "tipo": "jurisprudencia",
                    "titulo_caso": TITULO_ANCORA,
                    "referencia_caso": TITULO_ANCORA,
                    "source_file": "stj_licitacoes.pdf",
                    "area_direito": "Direito Administrativo",
                },
            },
            {
                "content": _CONTEUDO_NORMA,
                "similarity": 0.81,
                "metadata": {
                    "tipo": "lei",
                    "titulo_caso": TITULO_NORMA,
                    "source_file": "lei_14133.pdf",
                    "area_direito": "Direito Administrativo",
                },
            },
        ],
    )
    return colecao


def evidence_bundle_gold():
    """`EvidenceBundle` ancorado no julgado, sob a política `corpus_anchored`."""
    from src.oral_question_generation.models.evidence import EvidenceBundle, EvidenceItem

    return EvidenceBundle(
        bundle_id="bundle-gold-001",
        discipline="Direito Administrativo",
        anchor_evidence_id=TITULO_ANCORA,
        policy="corpus_anchored",
        items=[
            EvidenceItem(
                evidence_id=TITULO_ANCORA,
                source_type="corpus_chunk",
                authority_level="secondary",
                verification_status="retrieved",
                title=TITULO_ANCORA,
                full_text=_CONTEUDO_ANCORA,
                discipline="Direito Administrativo",
            ),
            EvidenceItem(
                evidence_id=TITULO_NORMA,
                source_type="statute",
                authority_level="secondary",
                verification_status="retrieved",
                title=TITULO_NORMA,
                full_text=_CONTEUDO_NORMA,
                discipline="Direito Administrativo",
            ),
        ],
    )


def contexto_gold(**overrides):
    """
    `ContextoAvaliacao` de uma questão que deveria passar em tudo.

    Os testes de mutação partem daqui e trocam um único campo, para que a queda
    de nota seja atribuível à mutação e não ao ruído da fixture.
    """
    from src.oral_question_generation.validation.base import ContextoAvaliacao

    dados = {
        "disciplina": "Direito Administrativo",
        "texto_apoio": texto_apoio_valido(),
        "perguntas": list(PERGUNTAS_VALIDAS),
        "padrao_resposta": padrao_resposta_gold(),
        "quesitos_especificos": [quesito_pergunta_valido(p) for p in PERGUNTAS_VALIDAS],
        "referencias_rag": referencias_rag_gold(),
        "evidence_bundle": evidence_bundle_gold(),
        "documento_ancora_titulo": TITULO_ANCORA,
    }
    dados.update(overrides)
    return ContextoAvaliacao(**dados)


@pytest.fixture
def contexto_valido():
    return contexto_gold()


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
