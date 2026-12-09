import json
from unittest.mock import Mock, patch

from src.oral_question_generation.gerador_quesitos_llm import GeradorQuesitosLLM
from src.oral_question_generation.models.base import QuesitoCriterio, QuesitoPergunta


def test_sanitiza_quesito_com_citacao_sem_lastro():
    llm = Mock()
    llm.api_key = "test-key"
    llm.model = "test-model"
    llm.base_url = "https://example.test"
    with patch("src.oral_question_generation.gerador_quesitos_llm.get_llm", return_value=llm):
        gerador = GeradorQuesitosLLM(logger=Mock())

    quesito = QuesitoPergunta(
        quesito_variavel="Avalie a liberdade de imprensa.",
        criterios=QuesitoCriterio(
            conceito_0="Não responde ao caso.",
            conceito_1="Responde de forma superficial.",
            conceito_2="Explica liberdade com responsabilidade.",
            conceito_3="Cita ADPF 130 e RE 1.017.513 como precedentes centrais.",
            conceito_4="Aplica a teoria da ponderação com precedentes do STF.",
        ),
    )

    sanitizado = gerador._sanitizar_quesito_por_lastro(
        quesito=quesito,
        pergunta="Analise a liberdade de imprensa no caso.",
        numero=1,
        disciplina="Direito Constitucional",
        material_pesquisado=(
            "A plena proteção constitucional à liberdade de imprensa é "
            "consagrada pelo binômio liberdade com responsabilidade."
        ),
    )

    dump = json.dumps(sanitizado.model_dump(), ensure_ascii=False)
    assert "ADPF 130" not in dump
    assert "RE 1.017.513" not in dump
    assert "material pesquisado" in dump
