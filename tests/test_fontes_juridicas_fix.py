"""
Testes das correções nas fontes jurídicas.

Três falhas apareceram numa geração real e nenhuma delas quebrava nada de forma
visível — a questão saía completa, só que sem o lastro que essas fontes existem
para dar:

- o jurisprudencias.ai nunca consultava o STF, porque o orquestrador não
  passava `tribunal` e a chamada caía no padrão `stj`, duplicando a fonte
  anterior da cadeia;
- a busca não tinha trava de matéria, e a API não oferece uma: um acórdão de
  outra matéria podia virar a âncora da questão;
- a apuração de vigência nunca rodava, porque a citação da Constituição chegava
  sem artigo quando o texto a mencionava genericamente antes de invocar o
  dispositivo.

A rede não é tocada: o cliente do jurisprudencias.ai é substituído por um fake
na varredura de tribunais, e tem `_obter` interceptado no filtro de matéria.
"""

from __future__ import annotations

import pytest

from src.oral_question_generation.config.constants import MATERIAS_OPCOES
from src.oral_question_generation.research.orchestrator import (
    RelatorioPesquisa,
    ResearchOrchestrator,
)
from src.oral_question_generation.research.sources.jurisprudencias_ai import (
    TRIBUNAIS_PADRAO,
    JurisprudenciasAIClient,
    _tribunais_configurados,
    normalizar_consulta,
    termos_da_materia,
)
from src.oral_question_generation.research.sources.senado_legis import extrair_citacoes
from src.oral_question_generation.tools.exceptions import (
    SourceEmptyError,
    SourceUnavailableError,
)


class TestNormalizacaoDaConsulta:
    """
    A API trata termos justapostos como conjunção. Contra a API real:
    'liberdade de expressão discurso de ódio limites' → 0 resultados;
    'liberdade de expressão' → 3.
    """

    def test_corta_no_maximo_de_termos(self):
        consulta = "liberdade de expressão discurso de ódio limites"
        assert normalizar_consulta(consulta) == "liberdade expressão discurso"

    def test_preserva_a_ordem_original(self):
        """O agente escreve o tema primeiro e as qualificações depois."""
        assert normalizar_consulta("mandado injunção efetividade norma") == (
            "mandado injunção efetividade"
        )

    def test_descarta_palavras_que_nao_discriminam(self):
        assert normalizar_consulta("análise sobre o regime de licitação") == "licitação"

    def test_consulta_curta_passa_intacta(self):
        assert normalizar_consulta("dano moral") == "dano moral"

    def test_consulta_so_de_conectivos_nao_vira_vazio(self):
        """String vazia é rejeitada pela API; melhor mandar algo imperfeito."""
        assert normalizar_consulta("sobre o caso") == "sobre o caso"


class TestTribunaisConfigurados:
    def test_padrao_comeca_pelo_stf(self):
        """O STJ já é coberto por STJ Dados Abertos; o STF é o que esta fonte soma."""
        assert TRIBUNAIS_PADRAO[0] == "stf"
        assert "stj" in TRIBUNAIS_PADRAO

    def test_ambiente_sobrescreve(self, monkeypatch):
        monkeypatch.setenv("JURISPRUDENCIA_AI_TRIBUNAIS", "tst, trf4 ,stf")
        assert _tribunais_configurados() == ("tst", "trf4", "stf")

    def test_valor_vazio_cai_no_padrao(self, monkeypatch):
        monkeypatch.setenv("JURISPRUDENCIA_AI_TRIBUNAIS", "  ")
        assert _tribunais_configurados() == TRIBUNAIS_PADRAO


class JurisprudenciasFake:
    """Registra o que foi pedido e devolve o que o teste mandar."""

    nome = "jurisprudencias.ai"
    configurado = True
    chamadas_rede = 0

    def __init__(self, resultados: dict[str, object], tribunais=("stf", "stj")):
        self.resultados = resultados
        self.tribunais = tribunais
        self.pedidos: list[tuple[str, str, int]] = []

    async def buscar_decisoes(self, consulta, *, tribunal, limite, discipline=None):
        self.pedidos.append((tribunal, consulta, limite))
        resultado = self.resultados.get(tribunal)
        if isinstance(resultado, Exception):
            raise resultado
        if not resultado:
            raise SourceEmptyError(self.nome, consulta)
        return list(resultado)

    async def fechar(self):
        pass


async def _rodar(fake, consulta="direito ao esquecimento"):
    """Roda só a varredura de tribunais, com o relatório que ela alimenta."""
    orq = ResearchOrchestrator(jurisprudencias=fake)
    with orq.log.bloco("TESTE", consulta) as bloco:
        rel = RelatorioPesquisa(consulta=consulta, discipline="Direito Constitucional", bloco=bloco)
        await orq._consultar_jurisprudencias(
            rel, bloco, consulta, discipline="Direito Constitucional"
        )
    return rel


class TestVarreduraDeTribunais:
    @pytest.mark.asyncio
    async def test_consulta_o_stf_antes_do_stj(self):
        """Regressão: o STF nunca era consultado, só o padrão `stj`."""
        fake = JurisprudenciasFake({"stf": ["acordao-stf"], "stj": ["acordao-stj"]})
        await _rodar(fake)
        assert [p[0] for p in fake.pedidos] == ["stf"]

    @pytest.mark.asyncio
    async def test_para_no_primeiro_que_responde(self):
        """Cada tribunal a mais custa uma requisição de uma cota diária de 5."""
        fake = JurisprudenciasFake({"stf": ["acordao-stf"], "stj": ["acordao-stj"]})
        rel = await _rodar(fake)
        assert len(fake.pedidos) == 1
        assert rel.itens == ["acordao-stf"]

    @pytest.mark.asyncio
    async def test_cai_para_o_proximo_tribunal_quando_vazio(self):
        fake = JurisprudenciasFake({"stf": [], "stj": ["acordao-stj"]})
        rel = await _rodar(fake)
        assert [p[0] for p in fake.pedidos] == ["stf", "stj"]
        assert rel.itens == ["acordao-stj"]

    @pytest.mark.asyncio
    async def test_pede_um_unico_acordao(self):
        """A questão é construída sobre uma decisão; três convidam à mistura."""
        fake = JurisprudenciasFake({"stf": ["a"]})
        await _rodar(fake)
        assert fake.pedidos[0][2] == 1

    @pytest.mark.asyncio
    async def test_falha_interrompe_a_varredura(self):
        """Com a cota estourada (429), insistir só queima o que sobrou."""
        fake = JurisprudenciasFake(
            {"stf": SourceUnavailableError("jurisprudencias.ai", "x", "HTTP 429"), "stj": ["a"]}
        )
        rel = await _rodar(fake)
        assert [p[0] for p in fake.pedidos] == ["stf"]
        assert rel.itens == []

    @pytest.mark.asyncio
    async def test_todos_vazios_nao_derruba_a_pesquisa(self):
        fake = JurisprudenciasFake({"stf": [], "stj": []})
        rel = await _rodar(fake)
        assert [p[0] for p in fake.pedidos] == ["stf", "stj"]
        assert rel.itens == []
        assert len(rel.fontes_vazias) == 2


class TestFiltroDeMateria:
    """
    A API não tem filtro de assunto — só `q`, `page` e faixas de data. Sem a
    trava, uma busca de Direito Constitucional devolve acórdão penal e a
    questão nasce ancorada na matéria errada.
    """

    @staticmethod
    def _cliente(monkeypatch, pagina):
        cliente = JurisprudenciasAIClient(token="tok")
        monkeypatch.setattr(cliente, "_ler_cache_valido", lambda _c: None)
        monkeypatch.setattr(cliente, "_gravar_cache_com_ttl", lambda _c, _d: None)

        async def _obter(*_a, **_k):
            return {"data": pagina}

        monkeypatch.setattr(cliente, "_obter", _obter)
        return cliente

    @pytest.mark.asyncio
    async def test_acordao_de_outra_materia_e_descartado(self, monkeypatch):
        pagina = [{"excerpt": "dosimetria da pena e tipicidade do delito de furto"}]
        cliente = self._cliente(monkeypatch, pagina)

        with pytest.raises(SourceEmptyError) as erro:
            await cliente.buscar_decisoes("x", tribunal="stf", discipline="Direito Constitucional")

        assert "nenhuma de Direito Constitucional" in erro.value.detail

    @pytest.mark.asyncio
    async def test_filtra_antes_de_cortar_no_limite(self, monkeypatch):
        """
        Cortar primeiro descartaria o acórdão certo que veio em terceiro. A
        página já foi paga nesta requisição — filtrá-la não custa cota.
        """
        pagina = [
            {"excerpt": "dosimetria da pena", "process_number": "1"},
            {"excerpt": "vínculo empregatício e verbas rescisórias", "process_number": "2"},
            {"excerpt": "controle de constitucionalidade da norma", "process_number": "3"},
        ]
        cliente = self._cliente(monkeypatch, pagina)

        itens = await cliente.buscar_decisoes(
            "x", tribunal="stf", limite=1, discipline="Direito Constitucional"
        )

        assert len(itens) == 1
        assert "3" in itens[0].evidence_id

    @pytest.mark.asyncio
    async def test_casa_sem_acento_e_em_maiuscula(self, monkeypatch):
        pagina = [{"excerpt": "AÇÃO DIRETA DE INCONSTITUCIONALIDADE. CONSTITUIÇÃO FEDERAL."}]
        cliente = self._cliente(monkeypatch, pagina)

        itens = await cliente.buscar_decisoes(
            "x", tribunal="stf", discipline="Direito Constitucional"
        )
        assert len(itens) == 1

    @pytest.mark.asyncio
    async def test_confere_tambem_orgao_e_classe(self, monkeypatch):
        """O `excerpt` é curto e recortado; barrar só por ele perderia acórdão bom."""
        pagina = [{"excerpt": "trecho neutro", "process_type": "RECLAMAÇÃO CONSTITUCIONAL"}]
        cliente = self._cliente(monkeypatch, pagina)

        itens = await cliente.buscar_decisoes(
            "x", tribunal="stf", discipline="Direito Constitucional"
        )
        assert len(itens) == 1

    @pytest.mark.asyncio
    async def test_sem_disciplina_nao_filtra(self, monkeypatch):
        pagina = [{"excerpt": "assunto qualquer"}]
        cliente = self._cliente(monkeypatch, pagina)

        itens = await cliente.buscar_decisoes("x", tribunal="stf")
        assert len(itens) == 1

    @pytest.mark.asyncio
    async def test_materia_sem_vocabulario_nao_filtra(self, monkeypatch):
        """Sem entrada cadastrada o filtro se abstém — barrar tudo pareceria fonte fora."""
        pagina = [{"excerpt": "assunto qualquer"}]
        cliente = self._cliente(monkeypatch, pagina)

        itens = await cliente.buscar_decisoes("x", tribunal="stf", discipline="Direito Espacial")
        assert len(itens) == 1

    def test_toda_materia_suportada_tem_vocabulario(self):
        """
        Guarda: uma matéria nova em MATERIAS sem termos aqui passa a aceitar
        acórdão de qualquer assunto, e o filtro some sem ninguém notar.
        """
        faltando = [m for m in MATERIAS_OPCOES if not termos_da_materia(m)]
        assert faltando == []


class TestArtigoDaCitacao:
    """
    O texto gerado menciona a norma de passagem e só depois invoca o
    dispositivo. Sem o artigo, `_consultar_legislacao` devolve `situacao: null`
    e a checagem de revogação — a razão de a tool existir — não acontece.
    """

    def test_constituicao_generica_antes_nao_apaga_o_artigo(self):
        texto = (
            "o ordenamento, em especial a Constituição Federal, orienta. "
            "O artigo 5º, inciso VI, da Constituição Federal de 1988 estabelece que"
        )
        citacoes = extrair_citacoes(texto)
        assert [c.artigo for c in citacoes] == ["5"]

    def test_lei_generica_antes_nao_apaga_o_artigo(self):
        texto = "A Lei 8.112/1990 é relevante. Já o art. 37 da Lei 8.112/1990 dispõe."
        citacoes = extrair_citacoes(texto)
        assert [c.artigo for c in citacoes] == ["37"]

    def test_norma_sem_artigo_continua_valendo(self):
        """Sem dispositivo citado não há o que apurar, mas a norma é registrada."""
        citacoes = extrair_citacoes("Conforme a Constituição Federal, o Estado deve agir.")
        assert len(citacoes) == 1
        assert citacoes[0].artigo is None

    def test_artigos_distintos_da_mesma_norma_sao_preservados(self):
        texto = "O art. 5º da Constituição Federal e o artigo 37 da Constituição Federal de 1988."
        assert {c.artigo for c in extrair_citacoes(texto)} == {"5", "37"}

    def test_a_constituicao_e_varrida_por_inteiro(self):
        """Era `search` (só a 1ª ocorrência) enquanto as leis usavam `finditer`."""
        texto = "A Constituição Federal. " * 3 + "O art. 12 da Constituição Federal de 1988."
        assert any(c.artigo == "12" for c in extrair_citacoes(texto))
