from src.oral_question_generation.utils.enunciado_validator import EnunciadoValidator


def test_conectivos_narrativos_nao_sao_spoiler_isoladamente():
    resultado = EnunciadoValidator(strict_mode=True).validate(
        (
            "A equipe seguiu os protocolos médicos. O hospital buscou agir conforme "
            "suas garantias institucionais. O caso, portanto, gerou debate entre os familiares."
        ),
        ["Examine os direitos envolvidos."],
    )

    assert resultado.is_valid


def test_conclusao_juridica_explicita_continua_sendo_spoiler():
    resultado = EnunciadoValidator(strict_mode=True).validate(
        "Portanto, resta configurada a nulidade e aplica-se o entendimento do STJ.",
        ["A medida é válida?"],
    )

    assert not resultado.is_valid
    assert any("resta configurada" in term for term, _ in resultado.problematic_terms)
