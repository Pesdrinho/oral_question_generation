"""
Dimensão 1 — Fundamentação e fidelidade factual (peso 25%).

Pergunta a que responde: *o que a questão afirma está lastreado no material que
foi efetivamente recuperado?*

Reaproveita `utils/citation_validator.validar_citacoes`, que já extrai as
citações jurídicas e as confere contra o conteúdo do RAG. O scorer acrescenta a
leitura em nota e três regras que o validador não expressa:

1. **Resultado web não é lastro.** Snippet de busca não verifica citação
   jurídica, então `resultados_web` nunca entra na conta de verificação — e uma
   execução que só teve web é tratada como execução sem fundamento.
2. **Ausência de citação não é sinônimo de fidelidade.** Um padrão de resposta
   sem nenhuma citação não alucina, mas também não fundamenta; recebe nota
   intermediária, nunca 100.
3. **Confiança acompanha o volume de sinal.** Duas citações verificadas dizem
   muito menos que quinze, e reportar isso separado da nota é o que impede uma
   aprovação apoiada em amostra minúscula.
"""

from __future__ import annotations

from ..models.quality_score import DimensionScore
from ..utils.citation_validator import ResultadoVerificacao, validar_citacoes
from .base import DIM_EVIDENCIA, ContextoAvaliacao, limitar

# Nota atribuída quando o padrão de resposta não traz citação alguma. Fica
# abaixo do limiar de "apta" para que ausência de fundamentação apareça, mas bem
# acima de zero: não citar é diferente de citar errado.
NOTA_SEM_CITACOES = 55.0

# Citações a partir das quais a taxa de verificação é considerada estável.
CITACOES_PARA_CONFIANCA_PLENA = 8

PENALIDADE_SEM_RAG = 65.0
PENALIDADE_ANCORA_IGNORADA = 30.0
PENALIDADE_MISTURA_FONTES = 18.0
PENALIDADE_SO_WEB = 15.0
PENALIDADE_SEM_BUNDLE = 8.0


def _penalizar_uso_do_rag(
    contexto: ContextoAvaliacao,
    achados: list[str],
    recomendacoes: list[str],
) -> float:
    """Penalidades ligadas à origem do material, não ao texto gerado."""
    penalidade = 0.0

    if contexto.consultas_rag == 0:
        penalidade += PENALIDADE_SEM_RAG
        achados.append(
            "nenhuma consulta à base vetorial foi feita: a questão veio do "
            "conhecimento pré-treinado do modelo"
        )
        recomendacoes.append("Regerar com consulta obrigatória à base vetorial antes de escrever.")

        # Ter ido à web e não à base é pior que não ter buscado nada: dá a
        # aparência de pesquisa sem produzir lastro auditável.
        if contexto.resultados_web:
            penalidade += PENALIDADE_SO_WEB
            achados.append(
                f"{len(contexto.resultados_web)} resultado(s) web alimentaram a geração sem "
                "nenhuma consulta à base: snippet não verifica citação jurídica"
            )

    elif not contexto.referencias.referencias:
        achados.append(
            f"{contexto.consultas_rag} consulta(s) à base não retornaram documento algum"
        )
        recomendacoes.append("Reformular as queries: as consultas atuais não recuperam material.")

    return penalidade


def _penalizar_bundle(
    contexto: ContextoAvaliacao,
    achados: list[str],
    recomendacoes: list[str],
) -> float:
    """
    Avalia a qualidade da evidência congelada.

    Sob a política `corpus_anchored` (ADR-1), âncora não-oficial é o esperado e
    só rende observação. A penalidade existe para diferenciar quem construiu o
    bundle de quem não construiu nenhum.
    """
    bundle = contexto.evidence_bundle
    if bundle is None:
        achados.append("sem EvidenceBundle: a proveniência do material não foi congelada")
        return PENALIDADE_SEM_BUNDLE

    if not bundle.tem_fonte_primaria_oficial:
        achados.append(
            f"bundle sem fonte primária oficial (âncora: {bundle.anchor.authority_level}, "
            f"{bundle.anchor.verification_status})"
        )
        recomendacoes.append(
            "Buscar inteiro teor em fonte oficial para elevar a âncora a official_primary."
        )
        return 0.0 if bundle.policy == "corpus_anchored" else PENALIDADE_SEM_BUNDLE

    return 0.0


def _confianca(resultado: ResultadoVerificacao, contexto: ContextoAvaliacao) -> float:
    """
    Quanto se pode confiar nesta nota.

    Sem RAG não há como verificar coisa alguma, então a confiança desaba mesmo
    que a nota tenha sido calculada. Com RAG, cresce com o número de citações
    conferidas até saturar.
    """
    if contexto.consultas_rag == 0 or not contexto.referencias.referencias:
        return 0.25

    if resultado.total_citacoes == 0:
        # Sabemos que há material recuperado, mas não há o que conferir.
        return 0.55

    cobertura = min(1.0, resultado.total_citacoes / CITACOES_PARA_CONFIANCA_PLENA)
    return round(0.55 + 0.45 * cobertura, 3)


def pontuar_evidencia(contexto: ContextoAvaliacao) -> DimensionScore:
    """Nota de fundamentação e fidelidade factual."""
    achados: list[str] = []
    recomendacoes: list[str] = []

    # O texto auditado é o padrão de resposta: é onde a fundamentação vive. O
    # enunciado é auditado pelo structural_scorer, com regra oposta (lá, citar é
    # que é defeito).
    resultado, _ = validar_citacoes(
        padrao_resposta=contexto.padrao_resposta,
        referencias_rag=contexto.referencias,
        documento_ancora_titulo=contexto.documento_ancora_titulo,
        legislacao_verificada=contexto.legislacao_consultada,
        jurisprudencia_verificada=contexto.jurisprudencia_recuperada,
        documento_ancora_e_jurisprudencia=bool(
            contexto.evidence_bundle is None or contexto.evidence_bundle.anchor.e_julgado
        ),
    )

    if resultado.total_citacoes == 0:
        nota = NOTA_SEM_CITACOES
        achados.append("padrão de resposta sem citação jurídica identificável")
        recomendacoes.append(
            "Fundamentar cada afirmação com dispositivo ou precedente presente no material recuperado."
        )
    else:
        nota = 100.0 * resultado.taxa_verificacao
        if resultado.citacoes_nao_verificadas:
            exemplos = ", ".join(c.texto_original for c in resultado.citacoes_nao_verificadas[:5])
            achados.append(
                f"{resultado.nao_verificadas} de {resultado.total_citacoes} citações sem lastro "
                f"no material recuperado: {exemplos}"
            )
            recomendacoes.append(
                "Remover ou substituir as citações não encontradas no material recuperado."
            )

    if resultado.mistura_fontes:
        nota -= PENALIDADE_MISTURA_FONTES
        fontes = sorted(resultado.fontes_jurisprudenciais_usadas)
        achados.append(f"citações de {len(fontes)} julgados distintos: {', '.join(fontes[:4])}")
        recomendacoes.append("Manter a fundamentação em um único julgado-âncora.")

    # Só faz sentido cobrar a âncora quando houve citação jurisprudencial
    # verificada: sem isso, a flag repetiria o que já foi dito acima.
    ancora = contexto.documento_ancora_titulo
    if (
        ancora
        and (contexto.evidence_bundle is None or contexto.evidence_bundle.anchor.e_julgado)
        and resultado.verificadas > 0
        and resultado.fontes_jurisprudenciais_usadas
        and ancora not in resultado.fontes_jurisprudenciais_usadas
    ):
        nota -= PENALIDADE_ANCORA_IGNORADA
        achados.append(f"documento-âncora '{ancora}' não sustenta nenhuma citação verificada")
        recomendacoes.append("Reescrever a fundamentação a partir do documento-âncora.")

    nota -= _penalizar_uso_do_rag(contexto, achados, recomendacoes)
    nota -= _penalizar_bundle(contexto, achados, recomendacoes)

    return DimensionScore(
        dimension=DIM_EVIDENCIA,
        score=limitar(nota),
        confidence=_confianca(resultado, contexto),
        evaluator="deterministic",
        findings=achados,
        recommendations=recomendacoes,
    )
