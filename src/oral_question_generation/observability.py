"""
Rastro de execução.

O que uma execução precisa deixar registrado para ser auditável e comparável
(§13 do plano): quem pediu, sobre que material, com qual régua, quanto custou e
quanto demorou em cada etapa.

O ponto é a **correlação**. Hoje os identificadores existem espalhados —
`request_id` na API, `id_questao` no output, `bundle_id` no bundle,
`score_version` no relatório — e ninguém os liga. Investigar uma questão ruim
exige cruzar arquivos à mão. `ExecutionTrace` amarra os quatro num registro só.

Não substitui o `FlowLogger`: alimenta-o. O logger transporta o contexto por
linha de log; o trace acumula os números da execução inteira.
"""

from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

# Custo por milhão de tokens, em dólares. Aproximado e só para ordem de
# grandeza: serve para comparar execuções entre si e detectar disparada, não
# para faturamento.
#
# `EtapaTrace` conta um total de tokens, sem separar entrada de saída, então
# cada valor aqui é o preço **misturado** na proporção medida do pipeline —
# ~90% de entrada, ~10% de saída. A tabela anterior usava só o preço de entrada
# e subestimava toda etapa em cerca de metade.
#
# Preços de tabela do OpenRouter conferidos em 10/08/2026 (modelos novos em
# 01/12/2026).
CUSTO_POR_MILHAO_TOKENS = {
    "gemini_3_8_flash": 1.15,  # $0,825 / $4,125
    "claude_haiku": 0.14,  # $0,10 / $0,50
    "gpt6_luna": 0.14,  # $0,10 / $0,50
    "gpt5_4_mini": 1.13,  # $0,75 / $4,50
    "deepseek_v4_flash": 0.10,  # $0,05 / $0,57
    "claude_sonnet": 2.80,  # $2,00 entrada / $10,00 saída
    "gemini_flash": 0.52,  # $0,30 / $2,50
    "gemini_flash_thinking": 0.52,
    "gemini_pro": 2.13,  # $1,25 / $10,00
    "gpt4o_mini": 0.20,  # $0,15 / $0,60
    "gpt4_1_nano": 0.13,  # $0,10 / $0,40
    "deepseek_chat": 0.36,  # $0,27 / $1,12
}
CUSTO_PADRAO_POR_MILHAO = 0.50


@dataclass
class EtapaTrace:
    """Uma etapa medida do fluxo."""

    nome: str
    inicio: float
    fim: float | None = None
    tokens: int = 0
    modelo: str = ""
    erro: str | None = None
    metadados: dict[str, Any] = field(default_factory=dict)

    @property
    def duracao_segundos(self) -> float:
        return (self.fim or time.monotonic()) - self.inicio

    @property
    def custo_estimado_usd(self) -> float:
        if not self.tokens:
            return 0.0
        preco = CUSTO_POR_MILHAO_TOKENS.get(self.modelo, CUSTO_PADRAO_POR_MILHAO)
        return self.tokens / 1_000_000 * preco

    def para_dict(self) -> dict[str, Any]:
        return {
            "etapa": self.nome,
            "duracao_segundos": round(self.duracao_segundos, 3),
            "tokens": self.tokens,
            "modelo": self.modelo or None,
            "custo_estimado_usd": round(self.custo_estimado_usd, 6),
            "erro": self.erro,
            **({"metadados": self.metadados} if self.metadados else {}),
        }


@dataclass
class ExecutionTrace:
    """
    Rastro completo de uma geração.

    Os identificadores ficam num objeto só porque a pergunta que se faz ao
    investigar é sempre relacional: *esta* questão veio de *qual* material, sob
    *qual* versão de score, a partir de *qual* requisição.
    """

    request_id: str = field(default_factory=lambda: f"req_{uuid.uuid4().hex[:12]}")
    disciplina: str = ""
    question_id: str | None = None
    bundle_id: str | None = None
    score_version: str | None = None
    benchmark_version: str | None = None

    iniciado_em: datetime = field(default_factory=datetime.now)
    etapas: list[EtapaTrace] = field(default_factory=list)

    quality_score: int | None = None
    confidence_score: float | None = None
    veredicto: str | None = None
    veredicto_score: str | None = None
    gates_bloqueantes: list[str] = field(default_factory=list)
    regeneracoes: int = 0

    # Quantas vezes cada etapa essencial precisou ser repetida por falha
    # transitória do provedor. Vazio é o normal; entrada aqui é sintoma de
    # modelo ou rota instável, e é o dado que decide se um modelo serve para
    # etapa que não admite substituto.
    repeticoes: dict[str, int] = field(default_factory=dict)

    consultas_rag: int = 0
    documentos_rag: int = 0
    consultas_web: int = 0
    fontes_com_falha: dict[str, str] = field(default_factory=dict)

    # Trilha da pesquisa em fontes oficiais: uma entrada por fonte consultada,
    # com status, contagem, latência e origem (rede ou cache). Alimentado pelo
    # `ResearchLog`, que renderiza a mesma informação em árvore no console.
    pesquisa: dict[str, Any] = field(default_factory=dict)

    @contextmanager
    def etapa(self, nome: str, modelo: str = ""):
        """
        Mede uma etapa.

        Registra a duração mesmo quando a etapa falha — uma etapa que estourou
        o tempo antes de quebrar é exatamente o que se quer ver depois.
        """
        registro = EtapaTrace(nome=nome, inicio=time.monotonic(), modelo=modelo)
        self.etapas.append(registro)
        try:
            yield registro
        except Exception as e:
            registro.erro = f"{type(e).__name__}: {e}"
            raise
        finally:
            registro.fim = time.monotonic()

    @property
    def duracao_total_segundos(self) -> float:
        return sum(e.duracao_segundos for e in self.etapas)

    @property
    def tokens_totais(self) -> int:
        return sum(e.tokens for e in self.etapas)

    @property
    def custo_estimado_usd(self) -> float:
        return sum(e.custo_estimado_usd for e in self.etapas)

    @property
    def etapa_mais_lenta(self) -> EtapaTrace | None:
        return max(self.etapas, key=lambda e: e.duracao_segundos, default=None)

    def registrar_relatorio(self, relatorio: Any) -> None:
        """Copia do `QuestionQualityReport` o que interessa ao rastro."""
        if relatorio is None:
            return
        self.quality_score = relatorio.quality_score
        self.confidence_score = round(relatorio.confidence_score, 3)
        self.veredicto_score = relatorio.verdict
        self.score_version = relatorio.score_version
        self.benchmark_version = relatorio.benchmark_version or None
        self.bundle_id = relatorio.bundle_id or self.bundle_id
        self.gates_bloqueantes = [g.gate_id for g in relatorio.gates_bloqueantes_reprovados]

    def para_dict(self) -> dict[str, Any]:
        """Registro plano, pronto para log estruturado ou persistência."""
        lenta = self.etapa_mais_lenta
        return {
            "request_id": self.request_id,
            "question_id": self.question_id,
            "bundle_id": self.bundle_id,
            "disciplina": self.disciplina,
            "score_version": self.score_version,
            "benchmark_version": self.benchmark_version,
            "iniciado_em": self.iniciado_em.isoformat(),
            "duracao_total_segundos": round(self.duracao_total_segundos, 3),
            "tokens_totais": self.tokens_totais,
            "custo_estimado_usd": round(self.custo_estimado_usd, 6),
            "etapa_mais_lenta": lenta.nome if lenta else None,
            "quality_score": self.quality_score,
            "confidence_score": self.confidence_score,
            "veredicto": self.veredicto,
            "veredicto_score": self.veredicto_score,
            "gates_bloqueantes": self.gates_bloqueantes,
            "regeneracoes": self.regeneracoes,
            "repeticoes": self.repeticoes,
            "consultas_rag": self.consultas_rag,
            "documentos_rag": self.documentos_rag,
            "consultas_web": self.consultas_web,
            "fontes_com_falha": self.fontes_com_falha,
            "pesquisa": self.pesquisa,
            "etapas": [e.para_dict() for e in self.etapas],
        }

    def resumo(self) -> str:
        """Uma linha para o log — o que se lê ao acompanhar em produção."""
        partes = [
            f"⏱️ {self.request_id}",
            f"{self.disciplina}",
            f"{self.duracao_total_segundos:.1f}s",
        ]
        if self.tokens_totais:
            partes.append(f"{self.tokens_totais} tok (~${self.custo_estimado_usd:.4f})")
        if self.quality_score is not None:
            partes.append(f"score {self.quality_score} ({self.veredicto_score})")
        if self.veredicto:
            partes.append(f"veredicto {self.veredicto}")
        if self.gates_bloqueantes:
            partes.append(f"🚫 {', '.join(self.gates_bloqueantes)}")
        if self.regeneracoes:
            partes.append(f"{self.regeneracoes} regeneração(ões)")
        return " | ".join(partes)

    def divergencia_de_veredicto(self) -> str | None:
        """
        O score discorda do veredicto vigente?

        É o sinal que a calibração precisa: enquanto o score roda em shadow, a
        discordância entre os dois é o dado, não o problema.
        """
        if not self.veredicto or not self.veredicto_score:
            return None
        if self.veredicto == self.veredicto_score:
            return None
        return f"veredicto={self.veredicto} mas score={self.veredicto_score}"
