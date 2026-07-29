"""
Testes das métricas de calibração.

As fórmulas foram escritas à mão para não trazer scipy; por isso precisam de
teste contra casos cujo resultado é conhecido de antemão.
"""

from __future__ import annotations

import math

import pytest

from src.oral_question_generation.benchmarks.metrics import (
    acerto_pareado,
    auc,
    erro_absoluto_medio,
    medir_discriminacao,
    spearman,
)


@pytest.mark.unit
class TestAUC:
    def test_separacao_perfeita(self):
        assert auc([90, 95, 100], [10, 20, 30]) == 1.0

    def test_separacao_invertida(self):
        assert auc([10, 20, 30], [90, 95, 100]) == 0.0

    def test_distribuicoes_identicas_dao_acaso(self):
        assert auc([50, 60, 70], [50, 60, 70]) == pytest.approx(0.5)

    def test_score_constante_nao_discrimina(self):
        """Com postos ingênuos isto daria 1,0; a média em empate dá 0,5."""
        assert auc([50] * 5, [50] * 5) == pytest.approx(0.5)

    def test_amostra_vazia(self):
        assert math.isnan(auc([], [1, 2]))


@pytest.mark.unit
class TestOutrasMetricas:
    def test_spearman_monotonico(self):
        assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)

    def test_spearman_inverso(self):
        assert spearman([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)

    def test_spearman_captura_relacao_nao_linear(self):
        """Mede ordem, não linearidade."""
        assert spearman([1, 2, 3, 4], [1, 4, 9, 16]) == pytest.approx(1.0)

    def test_spearman_sem_variancia(self):
        assert math.isnan(spearman([1, 1, 1], [1, 2, 3]))

    def test_acerto_pareado_nao_credita_empate(self):
        """Difere da AUC de propósito: corresponde à pergunta feita ao jurista."""
        assert acerto_pareado([50], [50]) == 0.0
        assert auc([50], [50]) == pytest.approx(0.5)

    def test_erro_absoluto_medio(self):
        assert erro_absoluto_medio([10, 20], [12, 18]) == pytest.approx(2.0)


@pytest.mark.unit
class TestDiscriminacao:
    def test_separacao_boa_aprova(self):
        r = medir_discriminacao([90, 92, 95], [40, 45, 50])
        assert r.aprovado is True
        assert r.gap_medio > 20

    def test_separacao_invertida_reprova(self):
        """O caso real medido: corpus C pontuando acima do A."""
        r = medir_discriminacao([46], [55])
        assert r.aprovado is False
        assert r.gap_medio < 0
        assert "não distingue" in r.diagnostico

    def test_ordena_mas_sem_margem(self):
        r = medir_discriminacao([60, 61, 62], [55, 56, 57])
        assert r.aprovado is False
        assert "próximas demais" in r.diagnostico or "margem" in r.diagnostico

    def test_relatorio_e_legivel(self):
        r = medir_discriminacao([90], [40])
        assert "AUC" in r.relatorio()
        assert "veredicto" in r.relatorio()
