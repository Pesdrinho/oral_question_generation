from scripts.questao_to_md import questao_json_para_markdown


def test_render_quesitos_especificos_usa_campos_atuais():
    data = {
        "id_questao": "Q-TEST",
        "disciplina": "Direito Administrativo",
        "id_materia": "ADM",
        "data_geracao": "2026-01-01T00:00:00",
        "texto_apoio": "Texto de apoio.",
        "tipo_texto_apoio": "situação hipotética",
        "perguntas": ["Pergunta original?"],
        "padrao_resposta": "Resposta.",
        "topicos_avaliacao": [],
        "quesitos_fixos": {},
        "quesitos_especificos": [
            {
                "quesito_variavel": "Analise a atuação administrativa descrita.",
                "criterios": {
                    "conceito_0": "Não identifica o problema jurídico central.",
                    "conceito_1": "Identifica parcialmente os elementos relevantes.",
                    "conceito_2": "Analisa corretamente o regime aplicável.",
                },
            }
        ],
    }

    md = questao_json_para_markdown(data)

    assert "### Pergunta 1: Analise a atuação administrativa descrita." in md
    assert "- Não identifica o problema jurídico central." in md
    assert "- Identifica parcialmente os elementos relevantes." in md
    assert "- Analisa corretamente o regime aplicável." in md
    assert "- conceito_0" not in md
