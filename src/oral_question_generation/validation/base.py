"""
Contexto e utilitários comuns dos scorers.

Todos os scorers recebem o mesmo `ContextoAvaliacao` e devolvem `DimensionScore`.
A uniformidade não é estética: é o que permite ao agregador aplicar pesos de
política sem conhecer nenhum scorer em particular, e ao teste de mutação trocar
um campo do contexto e observar apenas a dimensão que deveria reagir.

Convenção que atravessa o pacote: **`confidence == 0.0` significa "sem sinal"**,
não "nota zero". O agregador redistribui o peso de uma dimensão sem sinal em vez
de arrastar a média para baixo — é como o comparador histórico degrada quando o
corpus ainda não foi importado.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from typing import Any

from ..models.evidence import EvidenceBundle
from ..models.quality_score import DimensionScore
from ..models.rag_references import ReferenciasRAGCollection
from ..utils.coherence_validator import extrair_substantivos_relevantes

# Nomes canônicos das dimensões. São a chave do arquivo de política e o valor de
# `DimensionScore.dimension`; qualquer divergência entre os dois faria o peso ser
# silenciosamente ignorado, então ficam num só lugar.
DIM_EVIDENCIA = "fundamentacao_fidelidade"
DIM_COERENCIA = "coerencia_respondibilidade"
DIM_PERGUNTAS = "qualidade_perguntas"
DIM_ENUNCIADO = "qualidade_enunciado"
DIM_RESPOSTA = "padrao_resposta_quesitos"
DIM_HISTORICO = "comparacao_historica"


@dataclass
class ContextoAvaliacao:
    """
    Tudo o que os scorers precisam ver de uma questão gerada.

    Deliberadamente separado de `QuestaoJuridica`: o contrato JSON de saída é
    garantido byte-idêntico e não pode ganhar campos por causa do scoring. O
    contexto é montado a partir dos outputs das crews, sem tocá-los.
    """

    disciplina: str
    texto_apoio: str
    perguntas: list[str]
    padrao_resposta: str = ""
    quesitos_especificos: list[Any] = field(default_factory=list)

    referencias_rag: ReferenciasRAGCollection | None = None
    evidence_bundle: EvidenceBundle | None = None
    documento_ancora_titulo: str | None = None

    # Contado à parte das referências porque uma consulta pode voltar vazia e
    # ainda assim ter acontecido — é a diferença entre "não buscamos" e "não
    # achamos", e só a primeira caracteriza RAG_NOT_USED.
    total_consultas_rag: int | None = None

    # Resultados de busca web. Registrados para auditoria e **nunca** contados
    # como lastro: snippet não verifica citação jurídica.
    resultados_web: list[dict[str, Any]] = field(default_factory=list)

    # Sinais produzidos por outras etapas e consumidos pelos gates. Ficam aqui
    # como campos, e não como atributos avulsos, para que um gate não dependa
    # de `getattr` sobre algo que talvez nunca tenha sido preenchido.
    similaridade_maxima: float | None = None
    referencia_mais_proxima: str | None = None
    fallback_utilizado: bool = False

    # Vigência apurada nos Dados Abertos do Senado para cada dispositivo que a
    # geração consultou. É o dado que `gate_revoked_law_use` declarava faltar:
    # a base vetorial não expõe `status_vigencia`, e sem ele o gate aprovava
    # tudo. Cada item traz `norma`, `artigo`, `situacao` e `revogado`.
    legislacao_consultada: list[dict[str, Any]] = field(default_factory=list)

    # Acórdãos recuperados das fontes oficiais nesta execução. Desde que a
    # questão passa a nascer do julgado, o gate de citação sem lastro precisa
    # enxergá-los: sem isso ele reprova a citação do próprio acórdão que
    # ancorou a questão, porque ele não está no corpus vetorial.
    jurisprudencia_recuperada: list[Any] = field(default_factory=list)

    @classmethod
    def de_crew_outputs(
        cls,
        question_output: Any,
        answer_output: Any = None,
        *,
        quesitos_especificos: list[Any] | None = None,
        referencias_rag: ReferenciasRAGCollection | None = None,
        evidence_bundle: EvidenceBundle | None = None,
        documento_ancora_titulo: str | None = None,
        resultados_web: list[dict[str, Any]] | None = None,
        legislacao_consultada: list[dict[str, Any]] | None = None,
        jurisprudencia_recuperada: list[Any] | None = None,
    ) -> ContextoAvaliacao:
        """Monta o contexto a partir dos objetos que o flow já produz."""
        return cls(
            disciplina=getattr(question_output, "disciplina", ""),
            texto_apoio=getattr(question_output, "texto_apoio", ""),
            perguntas=list(getattr(question_output, "perguntas", []) or []),
            padrao_resposta=getattr(answer_output, "padrao_resposta", "") or "",
            quesitos_especificos=list(quesitos_especificos or []),
            referencias_rag=referencias_rag,
            evidence_bundle=evidence_bundle,
            documento_ancora_titulo=documento_ancora_titulo,
            resultados_web=list(resultados_web or []),
            legislacao_consultada=list(legislacao_consultada or []),
            jurisprudencia_recuperada=list(jurisprudencia_recuperada or []),
        )

    @property
    def consultas_rag(self) -> int:
        """Consultas efetivamente feitas à base vetorial."""
        if self.total_consultas_rag is not None:
            return self.total_consultas_rag
        if self.referencias_rag is not None:
            return self.referencias_rag.total_consultas_realizadas
        return 0

    @property
    def referencias(self) -> ReferenciasRAGCollection:
        """Coleção sempre presente, para os validadores que a exigem."""
        return self.referencias_rag or ReferenciasRAGCollection()

    @property
    def texto_recuperado(self) -> str:
        """Todo o conteúdo RAG concatenado — o lastro disponível."""
        return "\n".join(ref.conteudo_recuperado or "" for ref in self.referencias.referencias)

    @property
    def enunciado(self) -> str:
        """Texto de apoio somado às perguntas, que é o que o candidato lê."""
        return self.texto_apoio + "\n" + "\n".join(self.perguntas)

    def texto_auditavel(self) -> str:
        """
        Tudo o que pode impor cobrança ao candidato.

        A auditoria de citações precisa olhar perguntas e quesitos, não só o
        padrão de resposta: a citação inventada costuma aparecer nos critérios
        de conceito 3 e 4, onde ninguém olha.
        """
        partes = [self.texto_apoio, "\n".join(self.perguntas), self.padrao_resposta]

        for quesito in self.quesitos_especificos:
            partes.append(str(getattr(quesito, "quesito_variavel", "") or ""))
            criterios = getattr(quesito, "criterios", None)
            if criterios is not None:
                partes += [str(getattr(criterios, f"conceito_{n}", "") or "") for n in range(5)]

        return "\n".join(p for p in partes if p)


def contar_palavras(texto: str) -> int:
    return len((texto or "").split())


def limitar(valor: float, minimo: float = 0.0, maximo: float = 100.0) -> float:
    """Mantém a nota dentro da faixa aceita por `DimensionScore`."""
    return max(minimo, min(maximo, valor))


def pontuar_faixa(valor: float, minimo: float, maximo: float, tolerancia: float = 0.5) -> float:
    """
    Nota 0-100 de um valor que deveria cair numa faixa.

    Fora da faixa a queda é proporcional à distância relativa, e não abrupta:
    um texto com 195 palavras onde se pediam 200 é quase conforme, e tratá-lo
    como reprovado esconderia a diferença entre quase-certo e muito errado.
    `tolerancia` é a fração da faixa em que a nota chega a zero.
    """
    if minimo <= valor <= maximo:
        return 100.0

    largura = max(maximo - minimo, 1.0)
    distancia = (minimo - valor) if valor < minimo else (valor - maximo)
    return limitar(100.0 * (1.0 - distancia / (largura * tolerancia)))


def sobreposicao_lexical(texto_a: str, texto_b: str) -> float:
    """
    Fração dos termos relevantes de `texto_a` que reaparecem em `texto_b`.

    Assimétrica de propósito: a pergunta pergunta ao resultado se ela foi
    coberta, e não o contrário — uma resposta longa que trata de tudo cobre a
    pergunta, ainda que a pergunta cubra pouco da resposta.
    """
    termos_a = extrair_substantivos_relevantes(texto_a)
    if not termos_a:
        return 0.0
    termos_b = extrair_substantivos_relevantes(texto_b)
    return len(termos_a & termos_b) / len(termos_a)


def jaccard_lexical(texto_a: str, texto_b: str) -> float:
    """Similaridade simétrica, usada para duplicação e near-duplicate."""
    termos_a = extrair_substantivos_relevantes(texto_a)
    termos_b = extrair_substantivos_relevantes(texto_b)
    if not termos_a or not termos_b:
        return 0.0
    return len(termos_a & termos_b) / len(termos_a | termos_b)


def normalizar_para_lastro(texto: str) -> str:
    """
    Forma comparável de uma citação: sem espaço, ponto, hífen ou ordinal.

    Mesma normalização de `citation_validator` e de
    `gerador_quesitos_llm._normalizar_lastro`, para que "art. 37" e "Art.37"
    contem como a mesma citação nos três lugares.
    """
    return re.sub(r"[\s\.\-/º°]+", "", (texto or "").lower())


def media_ponderada(pares: list[tuple[float, float]]) -> float:
    """Média de (nota, peso), ignorando componentes de peso zero."""
    total_peso = sum(peso for _, peso in pares if peso > 0)
    if total_peso <= 0:
        return 0.0
    return sum(nota * peso for nota, peso in pares if peso > 0) / total_peso


def dispersao(valores: list[float]) -> float:
    """Desvio-padrão populacional; 0 quando há menos de dois valores."""
    if len(valores) < 2:
        return 0.0
    return statistics.pstdev(valores)


def dimensao_sem_sinal(dimensao: str, motivo: str, evaluator: str = "deterministic"):
    """
    `DimensionScore` neutro para quando falta insumo.

    A nota vai a 50 (neutra) e a confiança a zero, o que faz o agregador
    redistribuir o peso. Emitir 0 aqui seria afirmar má qualidade a partir de
    ausência de evidência — exatamente o erro que o corpus vazio provocaria.
    """
    return DimensionScore(
        dimension=dimensao,
        score=50.0,
        confidence=0.0,
        evaluator=evaluator,
        findings=[motivo],
        recommendations=[],
    )
