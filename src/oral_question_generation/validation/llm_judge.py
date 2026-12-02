"""
Avaliação semântica por LLM.

Mede o que a análise determinística não alcança: se a pergunta é respondível,
se a resposta contradiz o material, se a segunda pergunta migrou de assunto.

Restrições que o desenho impõe, todas do §8.3 do plano:

- **temperatura zero** e modelo fixado por versão, para que a mesma entrada
  produza a mesma saída dentro da tolerância;
- **família diferente da do gerador** — o gerador usa OpenAI (`gpt5_4_mini`), o juiz
  usa Gemini e, para adjudicar, DeepSeek. Um modelo tende a premiar o próprio estilo, e usar a
  mesma família mediria fluência, não qualidade;
- **sem ferramentas de escrita**: o juiz não altera a questão nem o bundle;
- **não produz gate**. Ele devolve `DimensionScore`; os gates rodam por fora,
  sobre sinais determinísticos, e nenhuma nota os desativa.

O segundo avaliador é acionado só quando a decisão está em cima do muro —
confiança baixa, score junto de um limiar, ou divergência entre os sinais. Ele
adjudica, não entra na média: promediar duas opiniões discordantes produz um
número que nenhuma delas sustenta.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..models.quality_score import (
    SCORE_MINIMO_APTA,
    SCORE_MINIMO_REVISAR,
    DimensionScore,
)
from .base import (
    DIM_COERENCIA,
    DIM_EVIDENCIA,
    DIM_PERGUNTAS,
    ContextoAvaliacao,
    dimensao_sem_sinal,
)

RUBRICAS = Path(__file__).parent / "rubrics"
RUBRICA_PADRAO = "v1"

# Famílias aceitáveis para o juiz. OpenAI fica de fora de propósito: é a
# família do gerador (B e C) desde 01/12/2026. Anthropic também, porque gera
# os quesitos.
MODELO_PRIMARIO = "gemini_3_8_flash"
MODELO_ADJUDICADOR = "deepseek_v4_flash"

# Margem em torno dos limiares de veredicto dentro da qual vale pagar por um
# segundo avaliador: é onde um ponto muda a decisão.
MARGEM_LIMIAR = 5.0
CONFIANCA_PARA_ADJUDICAR = 0.60
DIVERGENCIA_PARA_ADJUDICAR = 25.0

_MAPA_DIMENSOES = {
    "coerencia": DIM_COERENCIA,
    "fidelidade": DIM_EVIDENCIA,
    "perguntas": DIM_PERGUNTAS,
}


class JudgeUnavailableError(RuntimeError):
    """O avaliador não pôde ser consultado. Ausência de nota, não nota zero."""


@dataclass
class ResultadoJudge:
    """O que o avaliador produziu, com o rastro para auditoria."""

    dimensoes: list[DimensionScore]
    afirmacoes_sem_lastro: list[dict[str, str]]
    modelo: str
    rubrica: str
    adjudicado: bool = False
    motivo_adjudicacao: str = ""

    @property
    def confianca_media(self) -> float:
        if not self.dimensoes:
            return 0.0
        return sum(d.confidence for d in self.dimensoes) / len(self.dimensoes)


def carregar_rubrica(versao: str = RUBRICA_PADRAO) -> str:
    """Lê a rubrica versionada. Versão inexistente é erro, não silêncio."""
    caminho = RUBRICAS / f"{versao}.md"
    if not caminho.exists():
        disponiveis = ", ".join(sorted(p.stem for p in RUBRICAS.glob("*.md"))) or "nenhuma"
        raise ValueError(f"rubrica '{versao}' não existe. Disponíveis: {disponiveis}")
    return caminho.read_text(encoding="utf-8")


def montar_prompt(contexto: ContextoAvaliacao, rubrica: str, limite_material: int = 6000) -> str:
    """
    Monta o prompt de avaliação.

    O material recuperado é truncado porque um bundle grande estoura a janela
    e, pior, dilui o que importa. O corte é explícito no texto para que o
    avaliador saiba que está vendo parte, e reduza a confiança se precisar.
    """
    material = contexto.texto_recuperado
    truncado = len(material) > limite_material
    if truncado:
        material = material[:limite_material]

    perguntas = "\n".join(f"{i}. {p}" for i, p in enumerate(contexto.perguntas, 1))

    # Fora da f-string: barra invertida em expressão de f-string só é aceita a
    # partir do Python 3.12 (PEP 701), e o contêiner roda 3.11.
    aviso_truncagem = (
        "\n[MATERIAL TRUNCADO — avalie apenas o trecho acima e reduza a confiança]"
        if truncado
        else ""
    )

    return f"""{rubrica}

---

# Questão a avaliar

## Disciplina
{contexto.disciplina}

## Enunciado
{contexto.texto_apoio}

## Perguntas
{perguntas}

## Padrão de resposta
{contexto.padrao_resposta}

## Material recuperado (única base admissível)
{material or "(nenhum material recuperado)"}
{aviso_truncagem}

---

Responda apenas com o JSON descrito na rubrica.
"""


def _extrair_json(texto: str) -> dict[str, Any]:
    """Extrai o JSON da resposta, tolerando cerca de markdown."""
    try:
        return json.loads(texto.strip())
    except json.JSONDecodeError:
        pass

    if m := re.search(r"```(?:json)?\s*(\{.*?\})\s*```", texto, re.S):
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass

    inicio, fim = texto.find("{"), texto.rfind("}") + 1
    if inicio != -1 and fim > inicio:
        try:
            return json.loads(texto[inicio:fim])
        except json.JSONDecodeError as e:
            raise JudgeUnavailableError(f"resposta do avaliador não é JSON: {e}") from e

    raise JudgeUnavailableError("resposta do avaliador não contém JSON")


def _para_dimensoes(payload: dict[str, Any], modelo: str) -> list[DimensionScore]:
    """Converte o JSON do avaliador em `DimensionScore`."""
    dimensoes: list[DimensionScore] = []

    for chave, nome in _MAPA_DIMENSOES.items():
        bruto = payload.get(chave)
        if not isinstance(bruto, dict):
            dimensoes.append(
                dimensao_sem_sinal(nome, f"o avaliador não devolveu '{chave}'", evaluator="llm")
            )
            continue

        try:
            score = max(0.0, min(100.0, float(bruto.get("score", 0))))
            confianca = max(0.0, min(1.0, float(bruto.get("confidence", 0.5))))
        except (TypeError, ValueError):
            dimensoes.append(
                dimensao_sem_sinal(nome, f"valores inválidos em '{chave}'", evaluator="llm")
            )
            continue

        dimensoes.append(
            DimensionScore(
                dimension=nome,
                score=score,
                confidence=confianca,
                findings=[str(f)[:300] for f in (bruto.get("findings") or [])][:10],
                recommendations=[str(r)[:300] for r in (bruto.get("recommendations") or [])][:10],
                evaluator="llm",
            )
        )

    return dimensoes


def _chamar_llm(prompt: str, modelo: str, timeout: int = 90) -> str:
    """
    Chama o modelo com temperatura zero.

    Raises:
        JudgeUnavailableError: modelo indisponível ou resposta vazia.
    """
    try:
        import litellm

        from ..config import get_llm
    except ImportError as e:
        raise JudgeUnavailableError(f"dependências do avaliador ausentes: {e}") from e

    try:
        llm = get_llm(modelo)
    except (KeyError, ValueError) as e:
        raise JudgeUnavailableError(f"modelo '{modelo}' indisponível: {e}") from e

    try:
        resposta = litellm.completion(
            model=llm.model,
            api_base=llm.base_url,
            api_key=llm.api_key,
            messages=[{"role": "user", "content": prompt}],
            # Temperatura zero: a nota precisa ser reproduzível.
            temperature=0.0,
            max_tokens=2000,
            timeout=timeout,
        )
    except Exception as e:
        raise JudgeUnavailableError(f"falha ao consultar '{modelo}': {e}") from e

    conteudo = (resposta.choices[0].message.content or "").strip()
    if not conteudo:
        raise JudgeUnavailableError(f"'{modelo}' devolveu resposta vazia")
    return conteudo


def avaliar(
    contexto: ContextoAvaliacao,
    *,
    modelo: str = MODELO_PRIMARIO,
    rubrica: str = RUBRICA_PADRAO,
) -> ResultadoJudge:
    """
    Avalia a questão com um único modelo.

    Raises:
        JudgeUnavailableError: o avaliador não pôde ser consultado.
    """
    texto_rubrica = carregar_rubrica(rubrica)
    prompt = montar_prompt(contexto, texto_rubrica)
    bruto = _chamar_llm(prompt, modelo)
    payload = _extrair_json(bruto)

    return ResultadoJudge(
        dimensoes=_para_dimensoes(payload, modelo),
        afirmacoes_sem_lastro=[
            {"trecho": str(a.get("trecho", ""))[:300], "motivo": str(a.get("motivo", ""))[:300]}
            for a in (payload.get("afirmacoes_sem_lastro") or [])
            if isinstance(a, dict)
        ][:20],
        modelo=modelo,
        rubrica=rubrica,
    )


def precisa_adjudicar(
    resultado: ResultadoJudge,
    score_deterministico: float | None = None,
) -> tuple[bool, str]:
    """
    Vale pagar por um segundo avaliador?

    Só quando um ponto muda a decisão: confiança baixa, score colado num
    limiar de veredicto, ou divergência forte entre as dimensões.
    """
    if resultado.confianca_media < CONFIANCA_PARA_ADJUDICAR:
        return True, f"confiança média de {resultado.confianca_media:.0%}"

    if resultado.dimensoes:
        notas = [d.score for d in resultado.dimensoes]
        amplitude = max(notas) - min(notas)
        if amplitude >= DIVERGENCIA_PARA_ADJUDICAR:
            return True, f"divergência de {amplitude:.0f} pontos entre dimensões"

    if score_deterministico is not None:
        for limiar in (SCORE_MINIMO_REVISAR, SCORE_MINIMO_APTA):
            if abs(score_deterministico - limiar) <= MARGEM_LIMIAR:
                return (
                    True,
                    f"score {score_deterministico:.0f} a menos de {MARGEM_LIMIAR:.0f} do limiar {limiar}",
                )

    if resultado.afirmacoes_sem_lastro:
        return True, f"{len(resultado.afirmacoes_sem_lastro)} afirmação(ões) apontada(s) sem lastro"

    return False, ""


def avaliar_com_adjudicacao(
    contexto: ContextoAvaliacao,
    *,
    score_deterministico: float | None = None,
    modelo: str = MODELO_PRIMARIO,
    adjudicador: str = MODELO_ADJUDICADOR,
    rubrica: str = RUBRICA_PADRAO,
) -> ResultadoJudge:
    """
    Avalia e, se a decisão estiver em cima do muro, chama um adjudicador.

    O adjudicador **substitui** a avaliação, não entra na média: promediar duas
    opiniões discordantes produz um número que nenhuma das duas sustenta.
    """
    primeiro = avaliar(contexto, modelo=modelo, rubrica=rubrica)

    precisa, motivo = precisa_adjudicar(primeiro, score_deterministico)
    if not precisa:
        return primeiro

    try:
        segundo = avaliar(contexto, modelo=adjudicador, rubrica=rubrica)
    except JudgeUnavailableError:
        # Adjudicador fora do ar não invalida a primeira avaliação; apenas
        # deixa registrado que a dúvida não foi resolvida.
        primeiro.motivo_adjudicacao = f"{motivo} (adjudicador indisponível)"
        return primeiro

    segundo.adjudicado = True
    segundo.motivo_adjudicacao = motivo
    return segundo


def judge_configurado() -> bool:
    """O avaliador tem credencial para rodar?"""
    return bool(os.getenv("OPENROUTER_API_KEY"))
