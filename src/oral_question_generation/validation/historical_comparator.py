"""
Dimensão 6 — Comparação histórica e originalidade (peso 10%).

Pergunta a que responde: *esta questão já existe no corpus?*

Construído contra os contratos da Fase 4 (`ReferenceQuestion`,
`ReferenceQuestionRepository`), que ainda estão sendo populados. Enquanto o
corpus não existir, a dimensão **degrada graciosamente**: devolve `confidence=0`
e o agregador redistribui os 10% entre as demais. Emitir nota baixa por corpus
vazio seria punir a questão pela ausência de dados sobre ela; emitir nota alta
seria declarar originalidade sem ter olhado nada.

Três níveis de sinal, do mais forte ao mais fraco:

1. **fingerprint idêntico** — é a mesma questão, byte a byte após normalização.
   Similaridade 1.0, sem discussão.
2. **embedding** — `utils/embeddings` (text-embedding-3-small, 1536 dims, ADR-5).
   Mesmo espaço vetorial do corpus indexado; usar outro modelo produziria
   números sem significado.
3. **léxico** — Jaccard sobre `texto_comparavel()`. Fallback quando não há
   embedding disponível, com confiança menor.

Os limiares são os de §6.7 do plano e estão marcados como **provisórios até a
calibração** (ADR-4): foram escolhidos no papel, não medidos.

Exemplar negativo (classe C) nunca premia por similaridade — parecer com uma
saída reprovada não é atenuante, é o mesmo defeito repetido.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..models.quality_score import DimensionScore
from ..models.reference_question import ReferenceQuestion, calcular_fingerprint
from ..utils.embeddings import (
    EmbeddingIndisponivelError,
    gerar_embedding,
    similaridade_cosseno,
)
from .base import DIM_HISTORICO, ContextoAvaliacao, dimensao_sem_sinal, jaccard_lexical, limitar

# §6.7 — provisórios até a calibração A-vs-C.
LIMIAR_ORIGINAL = 0.80
LIMIAR_REVISAR = 0.88
LIMIAR_DERIVACAO = 0.93

VIZINHOS_REPORTADOS = 5

# A confiança acompanha a força do método, não a magnitude da similaridade.
CONFIANCA_POR_METODO = {"fingerprint": 0.95, "embedding": 0.85, "lexico": 0.45}


@dataclass
class Vizinho:
    """Uma questão do corpus próxima da questão avaliada."""

    reference_id: str
    similaridade: float
    metodo: str
    human_quality_level: str | None = None
    discipline: str | None = None

    def como_dict(self) -> dict[str, Any]:
        return {
            "reference_id": self.reference_id,
            "similaridade": round(self.similaridade, 4),
            "metodo": self.metodo,
            "human_quality_level": self.human_quality_level,
            "discipline": self.discipline,
        }


@dataclass
class ResultadoComparacao:
    """O que a comparação com o corpus encontrou."""

    vizinhos: list[Vizinho] = field(default_factory=list)
    corpus_consultado: int = 0
    metodo: str = "indisponivel"

    @property
    def similaridade_maxima(self) -> float:
        return max((v.similaridade for v in self.vizinhos), default=0.0)

    @property
    def classificacao(self) -> str:
        """Faixa de §6.7 em que a questão caiu."""
        s = self.similaridade_maxima
        if s > LIMIAR_DERIVACAO:
            return "duplicata"
        if s >= LIMIAR_REVISAR:
            return "derivacao"
        if s >= LIMIAR_ORIGINAL:
            return "revisar"
        return "original"


async def carregar_corpus(
    repositorio: Any,
    disciplina: str | None = None,
    limite: int = 500,
) -> list[ReferenceQuestion]:
    """
    Busca o corpus comparável, tolerando ausência total.

    Falha de repositório vira lista vazia de propósito: corpus indisponível é
    exatamente o caso de degradação graciosa, e não um erro que deva derrubar a
    avaliação inteira da questão.
    """
    try:
        return await repositorio.listar(discipline=disciplina, limite=limite)
    except Exception:
        return []


def _similaridade(
    contexto: ContextoAvaliacao,
    referencia: ReferenceQuestion,
    embedding_questao: list[float] | None,
    fingerprint_questao: str,
) -> tuple[float, str]:
    if referencia.fingerprint and referencia.fingerprint == fingerprint_questao:
        return 1.0, "fingerprint"

    if embedding_questao and referencia.embedding:
        try:
            return similaridade_cosseno(embedding_questao, referencia.embedding), "embedding"
        except EmbeddingIndisponivelError:
            pass  # dimensões incompatíveis: cai para o léxico

    texto = contexto.texto_apoio + " " + " ".join(contexto.perguntas)
    return jaccard_lexical(texto, referencia.texto_comparavel()), "lexico"


def comparar_com_corpus(
    contexto: ContextoAvaliacao,
    corpus: list[ReferenceQuestion],
    *,
    usar_embedding: bool = True,
) -> ResultadoComparacao:
    """Compara a questão com o corpus e devolve os vizinhos mais próximos."""
    if not corpus:
        return ResultadoComparacao()

    # Comparar entre disciplinas produziria similaridade baixa por vocabulário,
    # não por originalidade. Sem correspondência de disciplina, compara-se tudo.
    comparaveis = [r for r in corpus if r.discipline == contexto.disciplina] or corpus

    embedding_questao: list[float] | None = None
    if usar_embedding and any(r.embedding for r in comparaveis):
        try:
            embedding_questao = gerar_embedding(
                contexto.texto_apoio + "\n" + "\n".join(contexto.perguntas)
            )
        except EmbeddingIndisponivelError:
            embedding_questao = None

    fingerprint_questao = calcular_fingerprint(contexto.texto_apoio, contexto.perguntas)

    vizinhos: list[Vizinho] = []
    for referencia in comparaveis:
        similaridade, metodo = _similaridade(
            contexto, referencia, embedding_questao, fingerprint_questao
        )
        vizinhos.append(
            Vizinho(
                reference_id=referencia.reference_id,
                similaridade=similaridade,
                metodo=metodo,
                human_quality_level=referencia.human_quality_level,
                discipline=referencia.discipline,
            )
        )

    vizinhos.sort(key=lambda v: v.similaridade, reverse=True)
    melhores = vizinhos[:VIZINHOS_REPORTADOS]

    return ResultadoComparacao(
        vizinhos=melhores,
        corpus_consultado=len(comparaveis),
        metodo=(
            "embedding"
            if embedding_questao
            else ("fingerprint" if any(v.metodo == "fingerprint" for v in melhores) else "lexico")
        ),
    )


def _nota_de_similaridade(similaridade: float) -> float:
    """
    Traduz a similaridade máxima nas faixas de §6.7.

    Interpolação linear dentro de cada faixa, para que o número reflita a
    distância ao limiar em vez de saltar em degraus — o que importaria se um
    threshold provisório for movido na calibração.
    """
    if similaridade < LIMIAR_ORIGINAL:
        return 100.0
    if similaridade < LIMIAR_REVISAR:
        fracao = (similaridade - LIMIAR_ORIGINAL) / (LIMIAR_REVISAR - LIMIAR_ORIGINAL)
        return 100.0 - 25.0 * fracao
    if similaridade < LIMIAR_DERIVACAO:
        fracao = (similaridade - LIMIAR_REVISAR) / (LIMIAR_DERIVACAO - LIMIAR_REVISAR)
        return 75.0 - 35.0 * fracao
    fracao = min(1.0, (similaridade - LIMIAR_DERIVACAO) / (1.0 - LIMIAR_DERIVACAO))
    return 40.0 - 40.0 * fracao


def pontuar_historico(
    contexto: ContextoAvaliacao,
    corpus: list[ReferenceQuestion] | None = None,
    *,
    usar_embedding: bool = True,
    resultado: ResultadoComparacao | None = None,
) -> DimensionScore:
    """
    Nota de originalidade frente ao corpus histórico.

    Sem corpus, devolve dimensão sem sinal (`confidence=0`) para que o agregador
    redistribua o peso. `resultado` permite reaproveitar uma comparação já feita
    — gerar o embedding da questão duas vezes seria uma chamada de rede à toa.
    """
    if not corpus and resultado is None:
        return dimensao_sem_sinal(
            DIM_HISTORICO,
            "corpus histórico indisponível: dimensão não avaliada e peso redistribuído",
            evaluator="semantic",
        )

    if resultado is None:
        resultado = comparar_com_corpus(contexto, corpus or [], usar_embedding=usar_embedding)
    if not resultado.vizinhos:
        return dimensao_sem_sinal(
            DIM_HISTORICO,
            "nenhuma questão comparável no corpus",
            evaluator="semantic",
        )

    achados: list[str] = []
    recomendacoes: list[str] = []
    mais_proximo = resultado.vizinhos[0]
    classificacao = resultado.classificacao

    if classificacao != "original":
        rotulo = {
            "revisar": "próxima de questão existente",
            "derivacao": "derivação de questão existente",
            "duplicata": "duplicata de questão existente",
        }[classificacao]
        achados.append(
            f"{rotulo}: {mais_proximo.similaridade:.0%} de similaridade com "
            f"'{mais_proximo.reference_id}' (método {mais_proximo.metodo}, limiares provisórios)"
        )
        recomendacoes.append(
            "Reformular o caso a partir de outra controvérsia do material pesquisado."
        )

    # Semelhança com exemplar negativo (classe C) é agravante, nunca atenuante:
    # repetir uma saída reprovada é repetir o defeito que a reprovou.
    negativos = [
        v
        for v in resultado.vizinhos
        if v.human_quality_level == "C" and v.similaridade >= LIMIAR_ORIGINAL
    ]
    if negativos:
        achados.append(
            f"semelhante a {len(negativos)} saída(s) já reprovada(s): "
            f"{', '.join(v.reference_id for v in negativos[:3])}"
        )

    nota = _nota_de_similaridade(resultado.similaridade_maxima)
    if negativos:
        nota = limitar(nota - 20.0)

    # Léxico é o sinal mais fraco da escada; reportar isso na confiança evita
    # que uma originalidade medida por Jaccard pese como se fosse semântica.
    confianca = CONFIANCA_POR_METODO.get(resultado.metodo, CONFIANCA_POR_METODO["lexico"])

    return DimensionScore(
        dimension=DIM_HISTORICO,
        score=limitar(nota),
        confidence=confianca,
        evaluator="semantic",
        findings=achados,
        recommendations=recomendacoes,
    )
