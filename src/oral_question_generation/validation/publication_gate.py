"""
Gates de publicação.

A separação que sustenta o desenho: **score mede qualidade relativa, gate
protege contra falha absoluta**. Uma questão estilisticamente excelente não
compensa citação inventada, julgado não verificado ou duplicação — por isso o
veredicto consulta os gates antes do número.

Três regras estruturais:

1. Gates são **funções puras e determinísticas** sobre o que já foi apurado.
   Nenhum consulta LLM, nenhum tem estado.
2. O avaliador LLM **não pode desativar gate**. Ele contribui apenas com
   `DimensionScore`; os gates rodam por fora, sobre sinais determinísticos.
3. Reprovação sempre carrega motivo. `GateResult` recusa `passed=False` sem
   `reason`, porque gate sem motivo é inauditável.

Os códigos reaproveitam `models/inaceitabilidade.InaceitabilidadeCodigo` onde
já existiam, em vez de criar um vocabulário paralelo.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from ..models.evidence import EvidencePolicy, politica_vigente
from ..models.quality_score import GateResult
from ..utils.citation_validator import validar_citacoes
from ..utils.enunciado_validator import EnunciadoValidator
from .base import ContextoAvaliacao
from .constraints import NUMERO_PERGUNTAS

# ------------------------------------------------------------------ detectores

# Dados pessoais que não podem aparecer em enunciado. Casos reais usados como
# inspiração precisam ser anonimizados (§3.2 do plano).
RE_CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
RE_CNPJ = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")
RE_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
RE_TELEFONE = re.compile(r"\(\d{2}\)\s?\d{4,5}-?\d{4}\b")
RE_RG = re.compile(r"\bRG\s*n?[ºo°]?\.?\s*[\d.\-]{7,}", re.IGNORECASE)

# Resíduo do gerador de conteúdo simulado removido na Fase 1. O gate existe
# como rede: se algum caminho voltar a fabricar fonte, isso precisa bloquear.
MARCAS_SIMULACAO = (
    "resultado simulado",
    "resultado é simulado",
    "para demonstração",
    "para fins de teste",
    "conteúdo simulado",
    "dados fictícios",
)

# Termos que denunciam vazamento do funcionamento interno para o texto final.
MARCAS_META = (
    "a busca retornou",
    "o conteúdo dos resultados",
    "base vetorial",
    "embedding",
    "rag ",
    "documento-âncora",
)


def _passou(gate_id: str, motivo: str = "", blocking: bool = True) -> GateResult:
    """
    Gate aprovado. O motivo é opcional e serve a um caso específico: distinguir
    "aprovado porque está correto" de "aprovado porque não havia o que apurar".
    """
    return GateResult(gate_id=gate_id, passed=True, blocking=blocking, reason=motivo)


def _reprovou(
    gate_id: str, motivo: str, evidencia: list[str] | None = None, blocking: bool = True
) -> GateResult:
    return GateResult(
        gate_id=gate_id,
        passed=False,
        blocking=blocking,
        reason=motivo,
        evidence=evidencia or [],
    )


# ------------------------------------------------------------- gates de lastro


def gate_evidence_bundle_missing(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """
    Há material probatório congelado?

    Bloqueante apenas sob `strict`: em `corpus_anchored` o bundle ainda não é
    produzido pelo flow (integração é da Fase 7), e bloquear agora pararia o
    pipeline inteiro por uma etapa que não existe.
    """
    gid = "evidence_bundle_missing"
    bloqueia = politica == "strict"

    if ctx.evidence_bundle is not None:
        return _passou(gid, blocking=bloqueia)

    # Sem bundle, as referências RAG são o lastro disponível.
    if ctx.referencias_rag and ctx.referencias_rag.total_documentos_recuperados > 0:
        return GateResult(
            gate_id=gid,
            passed=not bloqueia,
            blocking=bloqueia,
            reason=None if not bloqueia else "sem EvidenceBundle; há apenas referências RAG",
        )

    return _reprovou(
        gid, "nenhum material probatório: sem bundle e sem referências RAG", blocking=bloqueia
    )


def gate_official_primary_source_missing(
    ctx: ContextoAvaliacao, politica: EvidencePolicy
) -> GateResult:
    """
    Há fonte oficial primária?

    ADR-1: bloqueante sob `strict`, aviso sob `corpus_anchored` — os chunks do
    corpus não têm URL oficial nem hash de origem, e exigir fonte primária
    antes dos clientes oficiais faria o pipeline não produzir nada.
    """
    gid = "official_primary_source_missing"
    bloqueia = politica == "strict"

    if ctx.evidence_bundle and ctx.evidence_bundle.tem_fonte_primaria_oficial:
        return _passou(gid, blocking=bloqueia)

    return _reprovou(
        gid,
        "nenhuma fonte oficial primária no material recuperado",
        blocking=bloqueia,
    )


def gate_anchor_missing(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """A questão deriva de um documento identificado?"""
    gid = "anchor_missing"

    if ctx.evidence_bundle is not None:
        return _passou(gid)
    if ctx.documento_ancora_titulo:
        return _passou(gid)

    return _reprovou(gid, "nenhum documento-âncora foi definido para esta questão")


def gate_anchor_not_verified(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """
    A âncora foi verificada no nível que a política exige?

    Sob `corpus_anchored`, basta ter texto recuperado. Sob `strict`, a âncora
    precisa ser oficial primária com inteiro teor conferido.
    """
    gid = "anchor_not_verified"
    bloqueia = politica == "strict"

    if ctx.evidence_bundle is None:
        # Sem bundle não há o que verificar; `anchor_missing` já cobre o caso.
        return GateResult(
            gate_id=gid,
            passed=not bloqueia,
            blocking=bloqueia,
            reason=None if not bloqueia else "sem bundle para verificar a âncora",
        )

    ancora = ctx.evidence_bundle.anchor
    if politica == "strict" and not ancora.e_fonte_primaria_verificada:
        return _reprovou(
            gid,
            f"âncora em '{ancora.verification_status}' / '{ancora.authority_level}', "
            "abaixo do exigido por EVIDENCE_POLICY=strict",
            evidencia=[ancora.evidence_id],
        )

    if not ancora.full_text.strip():
        return _reprovou(gid, "âncora sem texto recuperado", evidencia=[ancora.evidence_id])

    return _passou(gid, blocking=bloqueia)


def gate_unsupported_legal_citation(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """
    Toda citação jurídica tem lastro no material recuperado?

    É o gate central contra alucinação: um artigo ou precedente citado que não
    aparece em nenhuma evidência foi inventado pelo modelo.
    """
    gid = "unsupported_legal_citation"

    if ctx.referencias_rag is None:
        return _passou(gid)

    resultado, _ = validar_citacoes(
        padrao_resposta=ctx.texto_auditavel(),
        referencias_rag=ctx.referencias_rag,
        documento_ancora_titulo=ctx.documento_ancora_titulo,
        legislacao_verificada=ctx.legislacao_consultada,
        jurisprudencia_verificada=ctx.jurisprudencia_recuperada,
        documento_ancora_e_jurisprudencia=bool(
            ctx.evidence_bundle is None or ctx.evidence_bundle.anchor.e_julgado
        ),
    )

    if not resultado.citacoes_nao_verificadas:
        return _passou(gid)

    nao_verificadas = [c.texto_original for c in resultado.citacoes_nao_verificadas]
    return _reprovou(
        gid,
        f"{len(nao_verificadas)} citação(ões) sem lastro no material recuperado",
        evidencia=nao_verificadas[:10],
    )


def gate_mixed_judgments(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """A fundamentação mistura julgados distintos?"""
    gid = "mixed_judgments"

    if ctx.referencias_rag is None:
        return _passou(gid)

    resultado, _ = validar_citacoes(
        padrao_resposta=ctx.texto_auditavel(),
        referencias_rag=ctx.referencias_rag,
        documento_ancora_titulo=ctx.documento_ancora_titulo,
        legislacao_verificada=ctx.legislacao_consultada,
        jurisprudencia_verificada=ctx.jurisprudencia_recuperada,
        documento_ancora_e_jurisprudencia=bool(
            ctx.evidence_bundle is None or ctx.evidence_bundle.anchor.e_julgado
        ),
    )

    if not resultado.mistura_fontes:
        return _passou(gid)

    return _reprovou(
        gid,
        "a resposta combina jurisprudência de fontes distintas",
        evidencia=list(resultado.fontes_jurisprudenciais_usadas)[:10],
    )


def gate_unsupported_material_claim(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """
    Há afirmação material sem lastro algum?

    Bloqueia o caso extremo: um padrão de resposta substancial construído sobre
    nenhuma evidência recuperada. Não substitui o scorer de fundamentação —
    mede presença de lastro, não sua qualidade.
    """
    gid = "unsupported_material_claim"

    tem_lastro = bool(
        (ctx.evidence_bundle and ctx.evidence_bundle.palavras_totais > 0)
        or (ctx.referencias_rag and ctx.referencias_rag.total_documentos_recuperados > 0)
    )
    if tem_lastro:
        return _passou(gid)

    palavras = len(ctx.padrao_resposta.split())
    if palavras < 50:
        # Praticamente não há afirmação a sustentar.
        return _passou(gid)

    return _reprovou(
        gid,
        f"padrão de resposta com {palavras} palavras sem nenhuma evidência recuperada: "
        "toda afirmação vem do conhecimento pré-treinado do modelo",
    )


def gate_evidence_contradiction(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """
    A questão contradiz a evidência?

    Contradição semântica exige avaliação de linguagem e é medida pelo
    `llm_judge`. Aqui cobre-se o caso determinístico: âncora declarada que não
    aparece em lugar nenhum do material.
    """
    gid = "evidence_contradiction"

    if not ctx.documento_ancora_titulo or ctx.referencias_rag is None:
        return _passou(gid)

    ancora = ctx.documento_ancora_titulo.strip().lower()
    presente = any(
        ancora in (ref.documento_nome or "").lower()
        or ancora in (ref.conteudo_recuperado or "").lower()
        for ref in ctx.referencias_rag.referencias
    )
    if presente or not ctx.referencias_rag.referencias:
        return _passou(gid)

    return _reprovou(
        gid,
        f"documento-âncora '{ctx.documento_ancora_titulo[:80]}' não aparece "
        "entre as referências recuperadas",
    )


# ---------------------------------------------------------- gates de conteúdo


def gate_invalid_question_count(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """Exatamente duas perguntas — é contrato, não preferência."""
    gid = "invalid_question_count"
    n = len(ctx.perguntas)

    if n == NUMERO_PERGUNTAS:
        return _passou(gid)
    return _reprovou(gid, f"{n} pergunta(s) geradas; o contrato exige {NUMERO_PERGUNTAS}")


def gate_invalid_structured_output(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """Os campos essenciais existem e não estão vazios?"""
    gid = "invalid_structured_output"
    faltando = []

    if not ctx.texto_apoio.strip():
        faltando.append("texto_apoio")
    if not ctx.perguntas:
        faltando.append("perguntas")
    if not ctx.padrao_resposta.strip():
        faltando.append("padrao_resposta")
    if any(not p.strip() for p in ctx.perguntas):
        faltando.append("pergunta vazia")

    if not faltando:
        return _passou(gid)
    return _reprovou(gid, f"campos essenciais ausentes ou vazios: {', '.join(faltando)}")


def gate_spoiler_in_statement(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """O enunciado entrega a resposta?"""
    gid = "spoiler_in_statement"

    if not ctx.texto_apoio.strip():
        return _passou(gid)

    resultado = EnunciadoValidator(strict_mode=True).validate(
        texto_apoio=ctx.texto_apoio, perguntas=ctx.perguntas
    )
    if resultado.is_valid:
        return _passou(gid)

    return _reprovou(
        gid,
        f"{len(resultado.reasons)} termo(s) que revelam a resposta no enunciado",
        evidencia=list(resultado.reasons)[:10],
    )


def gate_personal_data_not_anonymized(
    ctx: ContextoAvaliacao, politica: EvidencePolicy
) -> GateResult:
    """
    Há dado pessoal identificável no enunciado?

    Casos reais servem de inspiração, mas precisam ser anonimizados. Um CPF ou
    e-mail no texto significa que o dado veio cru da fonte.
    """
    gid = "personal_data_not_anonymized"
    achados: list[str] = []

    for rotulo, padrao in (
        ("CPF", RE_CPF),
        ("CNPJ", RE_CNPJ),
        ("e-mail", RE_EMAIL),
        ("telefone", RE_TELEFONE),
        ("RG", RE_RG),
    ):
        for encontrado in padrao.findall(ctx.texto_apoio):
            achados.append(f"{rotulo}: {encontrado}")

    if not achados:
        return _passou(gid)
    return _reprovou(
        gid, f"{len(achados)} dado(s) pessoal(is) não anonimizado(s)", evidencia=achados[:10]
    )


def gate_simulated_web_result(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """
    Conteúdo simulado alcançou o texto final?

    A fabricação foi removida na Fase 1; este gate é a rede que impede o
    problema de voltar por outro caminho sem ninguém perceber.
    """
    gid = "simulated_web_result"
    texto = ctx.texto_auditavel().lower()
    achados = [m for m in MARCAS_SIMULACAO if m in texto]

    for resultado in ctx.resultados_web:
        conteudo = str(resultado.get("content", "")).lower()
        achados += [m for m in MARCAS_SIMULACAO if m in conteudo]

    if not achados:
        return _passou(gid)
    return _reprovou(gid, "marcas de conteúdo simulado no material", evidencia=sorted(set(achados)))


def gate_meta_description(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """
    Termos internos vazaram para o texto?

    Ativa `META_DESCRIPTION`, que estava declarado em `inaceitabilidade.py` e
    nunca era emitido.
    """
    gid = "meta_description"
    texto = (ctx.texto_apoio + " " + " ".join(ctx.perguntas)).lower()
    achados = [m.strip() for m in MARCAS_META if m in texto]

    if not achados:
        return _passou(gid, blocking=False)
    return _reprovou(
        gid,
        f"termo(s) internos no texto entregue: {', '.join(achados)}",
        evidencia=achados,
        blocking=False,
    )


def gate_question_out_of_scope(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """
    Alguma pergunta é respondível a partir do enunciado?

    Cobre o caso determinístico: pergunta sem nenhuma palavra substantiva em
    comum com o cenário não pode ser respondida por quem só leu o enunciado.
    """
    gid = "question_out_of_scope"

    if not ctx.texto_apoio.strip() or not ctx.perguntas:
        return _passou(gid)

    from .base import sobreposicao_lexical

    orfas = [
        i
        for i, pergunta in enumerate(ctx.perguntas, 1)
        if sobreposicao_lexical(pergunta, ctx.texto_apoio) == 0.0
    ]
    if not orfas:
        return _passou(gid)

    return _reprovou(
        gid,
        f"pergunta(s) {orfas} sem qualquer relação lexical com o enunciado",
        evidencia=[ctx.perguntas[i - 1][:160] for i in orfas],
    )


def gate_second_question_scope_drift(
    ctx: ContextoAvaliacao, politica: EvidencePolicy
) -> GateResult:
    """
    A segunda pergunta mudou de assunto?

    Falha recorrente: a primeira pergunta trata do caso, a segunda migra para
    outro instituto. Bloqueia só o desvio grosseiro; a graduação fica com o
    scorer de coerência.
    """
    gid = "second_question_scope_drift"

    if len(ctx.perguntas) < 2 or not ctx.texto_apoio.strip():
        return _passou(gid)

    from .base import sobreposicao_lexical

    segunda = sobreposicao_lexical(ctx.perguntas[1], ctx.texto_apoio)
    if segunda >= 0.05:
        return _passou(gid)

    return _reprovou(
        gid,
        f"segunda pergunta com sobreposição de {segunda:.1%} com o enunciado",
        evidencia=[ctx.perguntas[1][:160]],
    )


def gate_probable_duplicate(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """
    A questão é cópia de uma histórica?

    A similaridade é calculada pelo `historical_comparator` e chega pronta em
    `ctx.similaridade_maxima`; o gate apenas aplica o limiar de §6.7.
    """
    gid = "probable_duplicate"
    similaridade = getattr(ctx, "similaridade_maxima", None)

    if similaridade is None:
        return _passou(gid)
    if similaridade <= LIMIAR_DUPLICACAO:
        return _passou(gid)

    return _reprovou(
        gid,
        f"similaridade de {similaridade:.0%} com questão histórica "
        f"(limiar de duplicação: {LIMIAR_DUPLICACAO:.0%})",
        evidencia=[getattr(ctx, "referencia_mais_proxima", "") or ""],
    )


def gate_essential_fallback_used(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """
    Alguma etapa essencial degradou para conteúdo substituto?

    A Fase 1 removeu os fallbacks fabricados e passou a abortar o flow, então
    em operação normal isto nunca dispara. Fica como rede.
    """
    gid = "essential_fallback_used"

    if getattr(ctx, "fallback_utilizado", False):
        return _reprovou(gid, "uma etapa essencial usou conteúdo substituto")
    return _passou(gid)


def gate_revoked_law_use(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """
    Norma revogada usada como fundamento.

    Ativo desde que os Dados Abertos do Senado passaram a fornecer a vigência
    por dispositivo — o `status_vigencia` que a base vetorial não expõe e cuja
    ausência mantinha este gate aprovando tudo.

    Segue **não bloqueante** de propósito. É a mesma disciplina do score em
    shadow: primeiro se observa a taxa real de citação de dispositivo revogado
    sobre execuções reais, depois se decide barrar. Bloquear no primeiro dia,
    sem série histórica, arrisca reprovar em massa por um erro de apuração e
    ensinar a ignorar o gate.

    Só a revogação **total** do artigo reprova. Revogação de inciso ou
    parágrafo não invalida o caput, e tratar as duas como a mesma coisa
    reprovaria, por exemplo, toda questão sobre o art. 8º da Lei 8.112/1990,
    cujo caput vige com dois incisos revogados.
    """
    gid = "revoked_law_use"

    if not ctx.legislacao_consultada:
        # Sem consulta de legislação não há o que apurar. Não é aprovação por
        # mérito, e o motivo fica registrado para não parecer que foi.
        return _passou(gid, "nenhuma consulta de vigência nesta geração", blocking=False)

    revogados = [
        f"{d.get('norma')} art. {d.get('artigo')}"
        for d in ctx.legislacao_consultada
        if d.get("revogado")
    ]
    if revogados:
        return _reprovou(
            gid,
            f"dispositivo revogado usado como fundamento: {'; '.join(revogados)}",
            blocking=False,
        )

    return _passou(gid, f"{len(ctx.legislacao_consultada)} dispositivo(s) vigentes", blocking=False)


def gate_off_topic_discipline(ctx: ContextoAvaliacao, politica: EvidencePolicy) -> GateResult:
    """A questão pertence à disciplina pedida?"""
    gid = "off_topic_discipline"

    if not ctx.disciplina or ctx.referencias_rag is None or not ctx.referencias_rag.referencias:
        return _passou(gid, blocking=False)

    alvo = ctx.disciplina.strip().lower()
    disciplinas = {
        (ref.disciplina or ref.area_juridica or "").strip().lower()
        for ref in ctx.referencias_rag.referencias
    } - {""}

    if not disciplinas or any(alvo in d or d in alvo for d in disciplinas):
        return _passou(gid, blocking=False)

    return _reprovou(
        gid,
        f"disciplina pedida '{ctx.disciplina}' não aparece nas referências: {sorted(disciplinas)}",
        blocking=False,
    )


# Limiar de duplicação de §6.7 — provisório até a calibração com o corpus real.
LIMIAR_DUPLICACAO = 0.93


# Ordem de avaliação: lastro primeiro, porque é o que mais importa e o que
# torna os demais interpretáveis.
GATES: tuple[Callable[[ContextoAvaliacao, EvidencePolicy], GateResult], ...] = (
    gate_evidence_bundle_missing,
    gate_official_primary_source_missing,
    gate_anchor_missing,
    gate_anchor_not_verified,
    gate_unsupported_legal_citation,
    gate_unsupported_material_claim,
    gate_evidence_contradiction,
    gate_mixed_judgments,
    gate_question_out_of_scope,
    gate_second_question_scope_drift,
    gate_simulated_web_result,
    gate_spoiler_in_statement,
    gate_personal_data_not_anonymized,
    gate_probable_duplicate,
    gate_invalid_question_count,
    gate_invalid_structured_output,
    gate_essential_fallback_used,
    gate_meta_description,
    gate_revoked_law_use,
    gate_off_topic_discipline,
)


def avaliar_gates(
    contexto: ContextoAvaliacao,
    *,
    politica: EvidencePolicy | None = None,
) -> list[GateResult]:
    """
    Roda todos os gates e devolve os resultados na ordem de avaliação.

    Um gate que levanta exceção é convertido em reprovação: falha de gate não
    pode virar aprovação silenciosa.
    """
    politica = politica or politica_vigente()
    resultados: list[GateResult] = []

    for gate in GATES:
        try:
            resultados.append(gate(contexto, politica))
        except Exception as e:  # noqa: BLE001 — falha de gate não aprova
            resultados.append(
                _reprovou(
                    gate.__name__.removeprefix("gate_"),
                    f"o gate falhou ao ser avaliado: {type(e).__name__}: {e}",
                )
            )

    return resultados


def resumo_gates(gates: list[GateResult]) -> dict[str, int | list[str]]:
    """Contagem legível para logs e observabilidade."""
    bloqueantes = [g.gate_id for g in gates if g.bloqueia]
    avisos = [g.gate_id for g in gates if not g.passed and not g.blocking]
    return {
        "total": len(gates),
        "aprovados": sum(1 for g in gates if g.passed),
        "bloqueantes_reprovados": len(bloqueantes),
        "avisos": len(avisos),
        "ids_bloqueantes": bloqueantes,
        "ids_avisos": avisos,
    }
