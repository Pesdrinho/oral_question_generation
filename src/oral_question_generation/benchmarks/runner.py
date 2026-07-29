"""
Execução da calibração.

Pontua o corpus inteiro e mede se o score separa prova real (nível A) de saída
reprovada (nível C).

O corpus é lido de **arquivo**, não do banco: o `.jsonl` produzido pelo parser e
os JSONs em `outputs/` já contêm tudo. Depender do Supabase aqui acoplaria a
calibração à disponibilidade de um serviço externo, quando a operação é
puramente local e reproduzível.

Divisão calibração/holdout por **fonte**, não aleatória: questões do mesmo
edital compartilham estilo e tema, e sortear às cegas colocaria quase-idênticas
dos dois lados, inflando o resultado.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..models.reference_question import ReferenceQuestion
from ..validation import avaliar_gates, avaliar_questao
from ..validation.base import ContextoAvaliacao
from .metrics import ResultadoDiscriminacao, medir_discriminacao


@dataclass
class QuestaoPontuada:
    """Uma questão do corpus com a nota que o score lhe deu."""

    reference_id: str
    nivel: str
    disciplina: str
    fonte: str
    score: int
    confianca: float
    veredicto: str
    gates_bloqueantes: list[str] = field(default_factory=list)

    def para_dict(self) -> dict[str, Any]:
        return {
            "reference_id": self.reference_id,
            "nivel": self.nivel,
            "disciplina": self.disciplina,
            "fonte": self.fonte,
            "score": self.score,
            "confianca": round(self.confianca, 3),
            "veredicto": self.veredicto,
            "gates_bloqueantes": self.gates_bloqueantes,
        }


def carregar_corpus_a(caminho: Path) -> list[ReferenceQuestion]:
    """Lê o `.jsonl` do parser. Só o que veio confiável e com disciplina."""
    questoes: list[ReferenceQuestion] = []

    for i, linha in enumerate(caminho.read_text(encoding="utf-8").splitlines()):
        if not linha.strip():
            continue
        registro = json.loads(linha)
        if not registro.get("confiavel") or not registro.get("disciplina"):
            continue

        concurso = registro.get("concurso") or "desconhecido"
        questoes.append(
            ReferenceQuestion(
                reference_id=f"{concurso}-{registro.get('ano')}-{registro.get('pagina_inicial')}-{i}",
                discipline=registro["disciplina"],
                support_text=registro.get("enunciado", ""),
                questions=registro.get("perguntas", []),
                expected_answer=registro.get("padrao_resposta") or None,
                human_quality_level="A",
                origin="prova_real",
                source=f"{concurso} {registro.get('ano')}".strip(),
                year=registro.get("ano"),
            )
        )

    return questoes


def carregar_corpus_c(diretorio: Path) -> list[ReferenceQuestion]:
    """Lê os outputs gerados pelo pipeline como exemplar negativo."""
    questoes: list[ReferenceQuestion] = []

    for arquivo in sorted(diretorio.glob("questao_*.json")):
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue

        questoes.append(
            ReferenceQuestion(
                reference_id=f"gerada-{dados.get('id_questao') or arquivo.stem}",
                discipline=dados.get("disciplina") or "Não classificada",
                support_text=dados.get("texto_apoio", ""),
                questions=dados.get("perguntas", []),
                expected_answer=dados.get("padrao_resposta") or None,
                human_quality_level="C",
                origin="output_gerado",
                source=f"pipeline {dados.get('versao_sistema', '?')}",
            )
        )

    return questoes


# Gates que verificam **contrato de produto**, não qualidade jurídica.
#
# A primeira medição A-vs-C saiu invertida (AUC 0,278) por causa deles. Prova
# oral real faz uma pergunta por questão; nosso contrato exige duas, e 65% do
# corpus A reprovava em `invalid_question_count`. Os limites de extensão têm o
# mesmo efeito: os prompts pedem enunciado e resposta mais longos do que a
# prova real costuma trazer.
#
# Medir discriminação com eles ligados não mede qualidade — mede o quanto o
# material se parece com o que nós mesmos geramos, e nosso output sempre vence.
GATES_DE_CONTRATO = frozenset(
    {
        "invalid_question_count",
        "invalid_structured_output",
        # Dependem de trilha RAG, que prova real não tem por definição.
        "anchor_missing",
        "anchor_not_verified",
        "evidence_bundle_missing",
        "official_primary_source_missing",
        "unsupported_material_claim",
        "unsupported_legal_citation",
        "mixed_judgments",
        "evidence_contradiction",
    }
)


def pontuar(questao: ReferenceQuestion, modo: str = "comparacao") -> QuestaoPontuada:
    """
    Pontua uma questão do corpus.

    Sem `referencias_rag`: uma questão de prova real não tem trilha RAG, e
    inventar uma daria vantagem artificial ao corpus A justamente na dimensão
    de fundamentação. A comparação fica sobre o que ambos os corpora têm —
    enunciado, perguntas e padrão de resposta.

    `modo="comparacao"` (padrão) descarta os gates de contrato, pelo motivo
    documentado em `GATES_DE_CONTRATO`. `modo="producao"` mantém todos, que é
    como a questão seria julgada de verdade.
    """
    contexto = ContextoAvaliacao(
        disciplina=questao.discipline,
        texto_apoio=questao.support_text,
        perguntas=list(questao.questions),
        padrao_resposta=questao.expected_answer or "",
    )

    gates = avaliar_gates(contexto)
    if modo == "comparacao":
        gates = [g for g in gates if g.gate_id not in GATES_DE_CONTRATO]

    relatorio = avaliar_questao(contexto, gates=gates, usar_embedding=False)

    return QuestaoPontuada(
        reference_id=questao.reference_id,
        nivel=questao.human_quality_level or "?",
        disciplina=questao.discipline,
        fonte=questao.source or "",
        score=relatorio.quality_score,
        confianca=relatorio.confidence_score,
        veredicto=relatorio.verdict,
        gates_bloqueantes=[g.gate_id for g in relatorio.gates_bloqueantes_reprovados],
    )


def dividir_por_fonte(
    questoes: list[ReferenceQuestion],
    fracao_holdout: float = 0.33,
) -> tuple[list[ReferenceQuestion], list[ReferenceQuestion]]:
    """
    Separa calibração e holdout **por fonte**.

    Questões do mesmo edital compartilham estilo e recorte temático. Sortear
    aleatoriamente colocaria quase-idênticas dos dois lados e o holdout mediria
    memorização, não generalização.
    """
    por_fonte: dict[str, list[ReferenceQuestion]] = {}
    for q in questoes:
        por_fonte.setdefault(q.source or "sem-fonte", []).append(q)

    # Fontes maiores primeiro, para o holdout não levar tudo de uma vez.
    fontes = sorted(por_fonte, key=lambda f: -len(por_fonte[f]))
    alvo_holdout = int(len(questoes) * fracao_holdout)

    holdout: list[ReferenceQuestion] = []
    calibracao: list[ReferenceQuestion] = []

    for fonte in reversed(fontes):  # começa pelas menores
        grupo = por_fonte[fonte]
        if len(holdout) + len(grupo) <= alvo_holdout:
            holdout.extend(grupo)
        else:
            calibracao.extend(grupo)

    return calibracao, holdout


@dataclass
class ResultadoCalibracao:
    """O que a rodada de calibração apurou."""

    pontuadas: list[QuestaoPontuada]
    discriminacao: ResultadoDiscriminacao
    conjunto: str = "calibracao"

    @property
    def por_nivel(self) -> dict[str, list[QuestaoPontuada]]:
        agrupado: dict[str, list[QuestaoPontuada]] = {}
        for p in self.pontuadas:
            agrupado.setdefault(p.nivel, []).append(p)
        return agrupado

    def relatorio(self) -> str:
        linhas = [f"=== {self.conjunto} — {len(self.pontuadas)} questões ===", ""]
        linhas.append(self.discriminacao.relatorio())

        linhas += ["", "  distribuição de veredicto:"]
        for nivel, grupo in sorted(self.por_nivel.items()):
            veredictos: dict[str, int] = {}
            for p in grupo:
                veredictos[p.veredicto] = veredictos.get(p.veredicto, 0) + 1
            resumo = ", ".join(f"{v}={n}" for v, n in sorted(veredictos.items()))
            linhas.append(f"    nível {nivel}: {resumo}")

        gates: dict[str, int] = {}
        for p in self.pontuadas:
            for g in p.gates_bloqueantes:
                gates[g] = gates.get(g, 0) + 1
        if gates:
            linhas += ["", "  gates bloqueantes mais frequentes:"]
            for g, n in sorted(gates.items(), key=lambda x: -x[1])[:5]:
                linhas.append(f"    {n:4d}  {g}")

        return "\n".join(linhas)

    def para_dict(self) -> dict[str, Any]:
        return {
            "conjunto": self.conjunto,
            "total": len(self.pontuadas),
            "auc": round(self.discriminacao.auc, 4),
            "gap_medio": round(self.discriminacao.gap_medio, 2),
            "acerto_pareado": round(self.discriminacao.acerto_pareado, 4),
            "aprovado": self.discriminacao.aprovado,
            "diagnostico": self.discriminacao.diagnostico,
            "questoes": [p.para_dict() for p in self.pontuadas],
        }


def executar(
    corpus_a: list[ReferenceQuestion],
    corpus_c: list[ReferenceQuestion],
    conjunto: str = "calibracao",
    modo: str = "comparacao",
) -> ResultadoCalibracao:
    """Pontua os dois corpora e mede a separação."""
    pontuadas = [pontuar(q, modo=modo) for q in corpus_a + corpus_c]

    scores_a = [p.score for p in pontuadas if p.nivel == "A"]
    scores_c = [p.score for p in pontuadas if p.nivel == "C"]

    return ResultadoCalibracao(
        pontuadas=pontuadas,
        discriminacao=medir_discriminacao(scores_a, scores_c),
        conjunto=conjunto,
    )
