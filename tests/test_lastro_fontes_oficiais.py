"""
Lastro vindo das fontes oficiais, e não só do corpus vetorial.

Os dois defeitos cobertos aqui foram medidos em execuções reais de 10/08/2026:

- `Informativo nº 1155` foi reprovado como invenção porque o documento que o
  sustenta escreve `Info 1155`;
- a palavra "procuradoria", personagem de um caso hipotético, gerou duas
  reprovações **bloqueantes** de extrapolação documental.

Falso positivo é o que ensina a equipe a ignorar o gate.
"""

from src.oral_question_generation.models.evidence import EvidenceItem
from src.oral_question_generation.models.rag_references import ReferenciasRAGCollection
from src.oral_question_generation.utils.citation_validator import (
    _normalizar_citacao,
    validar_citacoes,
    verificar_citacoes,
)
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
                    "tipo": "doutrina",
                    "area": "Direito Constitucional",
                },
            }
        ],
    )
    return refs


def _julgado(**kwargs) -> EvidenceItem:
    dados = {
        "evidence_id": "JURISAI:STF:4959",
        "source_type": "judgment",
        "authority_level": "secondary",
        "verification_status": "retrieved",
        "title": "ADI 4959",
        "full_text": "É constitucional lei estadual, de iniciativa parlamentar, "
        "que dispõe sobre a proteção e a defesa de animais.",
        "process_number": "4959",
        "tribunal": "STF",
    }
    dados.update(kwargs)
    return EvidenceItem(**dados)


class TestNormalizacaoDeCitacao:
    def test_info_e_informativo_convergem(self):
        assert _normalizar_citacao("Informativo nº 1155") == _normalizar_citacao("Info 1155")

    def test_marcador_de_numero_nao_conta(self):
        assert _normalizar_citacao("Súmula nº 473") == _normalizar_citacao("Sumula 473")

    def test_pontuacao_do_numero_nao_conta(self):
        assert _normalizar_citacao("REsp 1.234.567") == _normalizar_citacao("REsp 1234567")

    def test_acento_nao_conta(self):
        assert _normalizar_citacao("Súmula Vinculante 13") == _normalizar_citacao(
            "Sumula Vinculante 13"
        )

    def test_normas_distintas_nao_colidem(self):
        assert _normalizar_citacao("Súmula 473") != _normalizar_citacao("Súmula 474")

    def test_tema_com_separador_decimal_nao_e_truncado(self):
        refs = _refs("Tema 1.069 sobre liberdade religiosa.")
        resultado = verificar_citacoes("Aplica-se o Tema 1.069.", refs)
        (tema,) = [citation for citation in resultado.citacoes if citation.tipo == "tema"]
        assert tema.texto_original == "Tema 1.069"
        assert tema.verificada is True


class TestCitacaoLastreadaPorFonteOficial:
    def test_artigo_identificado_no_titulo_da_referencia_lastreia(self):
        refs = _refs("É inviolável a liberdade de consciência e de crença.")
        refs.referencias[0].documento_nome = "Constituição Federal — Art. 5º, VI"

        resultado = verificar_citacoes("Nos termos do art. 5º, VI.", refs)

        assert resultado.nao_verificadas == 0

    def test_ancora_normativa_pode_ser_complementada_por_um_julgado(self):
        refs = _refs("RE 1212272. Tema 1.069. Liberdade religiosa.")

        _, flags = validar_citacoes(
            "Segundo o RE 1212272 e o Tema 1.069.",
            refs,
            documento_ancora_titulo="Constituição Federal — art. 5º, VI",
            documento_ancora_e_jurisprudencia=False,
        )

        assert not any(flag.codigo.value == "no_anchor_respected" for flag in flags.flags)

    def test_informativo_abreviado_no_corpus_lastreia(self):
        """O caso exato que reprovou questão boa em produção."""
        refs = _refs("Reserva de Iniciativa e Proteção Animal (Info 1155). ADI 4.959.")

        resultado = verificar_citacoes(
            "Conforme decidido na ADI 4.959, noticiada no Informativo nº 1155 do STF...",
            refs,
        )

        assert resultado.nao_verificadas == 0
        assert resultado.verificadas == resultado.total_citacoes

    def test_julgado_recuperado_lastreia_por_numero_de_processo(self):
        """
        Sem isto, a citação do acórdão que ORIGINOU a questão seria marcada
        como invenção — ele não está no corpus vetorial.
        """
        refs = _refs("Texto doutrinário sem relação com o número do processo.")

        resultado = verificar_citacoes(
            "O STF firmou o entendimento na ADI 4.959.",
            refs,
            jurisprudencia_verificada=[_julgado()],
        )

        assert resultado.nao_verificadas == 0
        assert "ADI 4959" in resultado.fontes_jurisprudenciais_usadas

    def test_julgado_nao_recuperado_segue_sem_lastro(self):
        """A via nova não pode virar carimbo: outro processo não lastreia."""
        refs = _refs("Texto doutrinário qualquer.")

        resultado = verificar_citacoes(
            "Conforme a ADI 7.777 do STF.",
            refs,
            jurisprudencia_verificada=[_julgado()],
        )

        assert resultado.nao_verificadas == 1

    def test_artigo_nao_casa_com_numero_de_processo(self):
        """
        'art. 5' tem um dígito, que aparece em quase todo número de autuação.
        Sem a trava por tipo de citação, o julgado lastrearia qualquer artigo.
        """
        refs = _refs("Doutrina genérica.")
        julgado = _julgado(process_number="202502444356", title="REsp 2226681")

        resultado = verificar_citacoes(
            "Aplica-se o art. 5 do diploma.",
            refs,
            jurisprudencia_verificada=[julgado],
        )

        assert resultado.nao_verificadas == 1

    def test_numero_curto_so_casa_por_igualdade(self):
        """ADI 1 não pode ser lastreada por conter '1' num processo longo."""
        refs = _refs("Doutrina genérica.")
        julgado = _julgado(process_number="202502444356", title="REsp 2226681")

        resultado = verificar_citacoes(
            "Conforme a ADI 1.",
            refs,
            jurisprudencia_verificada=[julgado],
        )

        assert resultado.nao_verificadas == 1


class TestEscopoDocumental:
    def test_ponderacao_em_linguagem_comum_nao_abre_teoria_externa(self):
        refs = _refs("Liberdade religiosa e autonomia da pessoa adulta e capaz.")

        resultado = validar_escopo_documental(
            texto_apoio="A paciente recusou o tratamento.",
            perguntas=["Como os direitos devem ser ponderados no caso?"],
            padrao_resposta="A ponderação deve respeitar a autonomia da paciente.",
            quesitos_especificos=[],
            referencias_rag=refs,
        )

        assert not any(issue.label == "teoria da ponderação" for issue in resultado.issues)

    def test_procuradoria_no_caso_hipotetico_nao_sinaliza(self):
        refs = _refs("É constitucional lei estadual de iniciativa parlamentar sobre fauna.")

        resultado = validar_escopo_documental(
            texto_apoio=(
                "A Procuradoria-Geral do Estado Alfa emitiu parecer sobre o projeto de lei."
            ),
            perguntas=["Analise a validade do projeto de lei de iniciativa parlamentar."],
            padrao_resposta="A iniciativa parlamentar é válida.",
            quesitos_especificos=[],
            referencias_rag=refs,
        )

        assert resultado.total_issues == 0

    def test_texto_apoio_extrapolando_vira_aviso_nao_bloqueio(self):
        """Inventar o caso concreto é a tarefa; a cobrança é que precisa lastro."""
        refs = _refs("É constitucional lei estadual de iniciativa parlamentar sobre fauna.")

        resultado = validar_escopo_documental(
            texto_apoio="O município firmou contrato de terceirização de mão de obra.",
            perguntas=["Analise a validade da lei estadual."],
            padrao_resposta="A iniciativa parlamentar é válida.",
            quesitos_especificos=[],
            referencias_rag=refs,
        )

        assert resultado.total_issues >= 1
        assert resultado.has_blocking_issues is False

    def test_pergunta_extrapolando_segue_bloqueante(self):
        """Cobrança ampla com fonte estreita é o defeito que o gate existe para pegar."""
        refs = _refs("É constitucional lei estadual de iniciativa parlamentar sobre fauna.")

        resultado = validar_escopo_documental(
            texto_apoio="A Assembleia aprovou projeto de lei sobre proteção animal.",
            perguntas=["Disserte sobre a responsabilidade civil do Estado no caso."],
            padrao_resposta="A iniciativa parlamentar é válida.",
            quesitos_especificos=[],
            referencias_rag=refs,
        )

        assert resultado.has_blocking_issues is True

    def test_julgado_recuperado_conta_como_lastro(self):
        """
        Desde que a questão nasce do julgado, o material que a fundamenta não
        pode ser contado como extrapolação.
        """
        refs = _refs("Doutrina genérica sobre processo legislativo.")
        julgado = _julgado(
            full_text=(
                "A responsabilidade civil do Estado por omissão legislativa não se "
                "configura na hipótese dos autos."
            )
        )

        resultado = validar_escopo_documental(
            texto_apoio="Caso hipotético narrado.",
            perguntas=["Analise a responsabilidade civil do Estado no caso."],
            padrao_resposta="Não há responsabilidade.",
            quesitos_especificos=[],
            referencias_rag=refs,
            jurisprudencia=[julgado],
        )

        assert resultado.has_blocking_issues is False
