from src.oral_question_generation.models.base import QuesitoCriterio, QuesitoPergunta
from src.oral_question_generation.models.evidence import EvidenceItem
from src.oral_question_generation.models.rag_references import ReferenciasRAGCollection
from src.oral_question_generation.utils.document_scope_validator import (
    validar_escopo_documental,
)


def _refs(conteudo: str) -> ReferenciasRAGCollection:
    refs = ReferenciasRAGCollection()
    refs.adicionar_resultados(
        "consulta",
        [
            {
                "content": conteudo,
                "similarity": 0.9,
                "metadata": {
                    "document_name": "documento_ancora.md",
                    "source": "documento_ancora.md",
                    "tipo": "jurisprudencia",
                    "area": "Direito Civil",
                },
            }
        ],
    )
    return refs


def test_detecta_quesito_financeiro_com_adi_ec_e_adct_sem_lastro():
    refs = _refs(
        "Lei Complementar Federal autoriza o uso de percentual dos depósitos "
        "judiciais e administrativos para pagamento de precatórios, mantendo "
        "fundo de reserva para devolução ao depositante."
    )
    quesitos = [
        QuesitoPergunta(
            quesito_variavel="Defesa da constitucionalidade do uso de depósitos.",
            criterios=QuesitoCriterio(
                conceito_0="Não responde ao caso.",
                conceito_1="Responde de forma superficial.",
                conceito_2="Menciona a lei complementar e o fundo de reserva.",
                conceito_3=("Cita EC 99/2017, art. 102 do ADCT e ADIs 5353, 5354, 5356."),
                conceito_4=("Explora a evolução constitucional completa dos precatórios."),
            ),
        )
    ]

    resultado = validar_escopo_documental(
        texto_apoio="Estado usa depósitos para pagar precatórios.",
        perguntas=[
            "Explique o mecanismo de uso dos depósitos.",
            "Analise a constitucionalidade da medida.",
        ],
        padrao_resposta="A resposta trata da lei complementar e do fundo de reserva.",
        quesitos_especificos=quesitos,
        referencias_rag=refs,
    )

    assert not resultado.is_valid
    labels = {issue.label for issue in resultado.issues}
    assert "emenda constitucional/ADCT" in labels
    assert "controle concentrado/ações constitucionais" in labels


def test_detecta_texto_e_pergunta_civil_com_terceirizacao_sem_lastro():
    refs = _refs(
        "O dano moral reflexo por ricochete pode se caracterizar ainda que a "
        "vítima direta sobreviva. Familiares próximos podem sofrer dano moral "
        "autônomo diante de lesão grave do ente querido."
    )

    resultado = validar_escopo_documental(
        texto_apoio=(
            "A criança sofreu lesão grave. A prefeitura contratou empresa "
            "terceirizada e houve falha na fiscalização da instalação."
        ),
        perguntas=[
            "Analise o dano moral reflexo dos pais.",
            "Quais argumentos a Procuradoria poderia apresentar sobre a empresa terceirizada?",
        ],
        padrao_resposta="Os pais podem sofrer dano reflexo autônomo.",
        quesitos_especificos=[],
        referencias_rag=refs,
    )

    assert not resultado.is_valid
    assert resultado.has_blocking_issues
    assert any(issue.label == "terceirização/fiscalização contratual" for issue in resultado.issues)


def test_nao_sinaliza_termo_quando_presente_no_documento():
    refs = _refs(
        "A Administração Pública deve fiscalizar a empresa terceirizada e pode "
        "discutir fiscalização contratual e responsabilidade subsidiária em "
        "caso de terceirização."
    )

    resultado = validar_escopo_documental(
        texto_apoio="A prefeitura fiscalizou contrato com empresa terceirizada.",
        perguntas=["Analise a terceirização no caso."],
        padrao_resposta="A fiscalização contratual aparece no documento-base.",
        quesitos_especificos=[],
        referencias_rag=refs,
    )

    assert resultado.is_valid


def test_tribunal_do_julgado_compõe_o_lastro_de_escopo():
    refs = _refs("A liberdade religiosa protege decisões existenciais do paciente capaz.")
    julgado = EvidenceItem(
        evidence_id="JURISAI:STF:Rcl 81227",
        source_type="judgment",
        authority_level="secondary",
        verification_status="retrieved",
        title="RECLAMAÇÃO Rcl 81227",
        full_text="A decisão aplica tese de repercussão geral sobre liberdade religiosa.",
        tribunal="STF",
        process_number="Rcl 81227",
    )

    resultado = validar_escopo_documental(
        texto_apoio="Paciente capaz recusou tratamento por motivo religioso.",
        perguntas=["Examine a autonomia da paciente."],
        padrao_resposta="O STF protege a decisão livre, informada e esclarecida.",
        quesitos_especificos=[],
        referencias_rag=refs,
        jurisprudencia=[julgado],
    )

    assert resultado.is_valid
