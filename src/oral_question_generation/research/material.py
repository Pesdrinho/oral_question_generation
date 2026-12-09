"""
Material pesquisado: todas as fontes do bundle, renderizadas para o prompt.

Não há item principal nem ordem de autoridade. Cada fonte confiável recuperada
entra com o mesmo peso, na ordem em que foi recuperada, e o modelo pode usar e
combinar qualquer uma delas.

Tamanho: ementas, normas e trechos do corpus cabem inteiros. Só quando o
conjunto passa do teto (`MAX_PALAVRAS_MATERIAL`) os textos mais longos são
reduzidos — e por partes do acórdão, nunca pela posição. Ementa, tese e
dispositivo ficam sempre inteiros; o relatório é a primeira parte a sair, porque
narra fatos e argumentos das partes, não o entendimento do tribunal. Sem seções
reconhecíveis, o texto mantém começo e fim (onde costumam estar ementa e
resultado) e o corte cai entre frases.

Módulo sem dependência de CrewAI: é copiado igual para o serviço de subjetivas.
"""

from __future__ import annotations

import os
import re

from ..models.evidence import EvidenceBundle, EvidenceItem

MAX_PALAVRAS_MATERIAL_PADRAO = 4000

SEM_MATERIAL = (
    "⚠️ MATERIAL PESQUISADO: nenhuma fonte confiável foi recuperada nesta execução.\n"
    "Use a base vetorial para escolher o tema, como de praxe.\n"
    "NÃO cite acórdão, súmula, tema repetitivo ou informativo fora do material recuperado.\n"
    "NÃO invente número de processo, de artigo ou de lei."
)

# Seções do inteiro teor. Ordem de descarte: o relatório sai primeiro; o voto
# depois, e só se ainda faltar espaço. Ementa, tese, acórdão e dispositivo nunca.
_SECOES = re.compile(
    r"^\s*(EMENTA|TESE JUR[ÍI]DICA|RELAT[ÓO]RIO|VOTO(?:-VISTA| VENCIDO)?|AC[ÓO]RD[ÃA]O|"
    r"DECIS[ÃA]O|DISPOSITIVO|CERTID[ÃA]O DE JULGAMENTO)\s*:?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_DESCARTAVEIS = ("RELAT", "VOTO", "CERTID")
_MARCA_CORTE = "[...]"


def teto_material() -> int:
    """Teto de palavras do material inteiro, configurável por ambiente."""
    try:
        valor = int(os.getenv("MAX_PALAVRAS_MATERIAL", MAX_PALAVRAS_MATERIAL_PADRAO))
    except ValueError:
        return MAX_PALAVRAS_MATERIAL_PADRAO
    return max(valor, 500)


def _palavras(texto: str) -> int:
    return len(texto.split())


def _secoes(texto: str) -> list[tuple[str, str]]:
    """Divide o texto em (rótulo, conteúdo). Texto antes do 1º título fica sem rótulo."""
    marcas = list(_SECOES.finditer(texto))
    if not marcas:
        return [("", texto)]
    partes: list[tuple[str, str]] = []
    if texto[: marcas[0].start()].strip():
        partes.append(("", texto[: marcas[0].start()]))
    for atual, seguinte in zip(marcas, [*marcas[1:], None], strict=False):
        fim = seguinte.start() if seguinte else len(texto)
        partes.append((atual.group(1).upper(), texto[atual.start() : fim]))
    return partes


def _cortar_meio(texto: str, limite: int) -> str:
    """Mantém começo e fim, cortando entre frases no meio."""
    if _palavras(texto) <= limite:
        return texto
    frases = re.split(r"(?<=[.;:])\s+", texto.strip())
    inicio: list[str] = []
    fim: list[str] = []
    usado = 0
    esquerda, direita = 0, len(frases) - 1
    # Alterna começo e fim: ementa costuma estar no início, resultado no final.
    while esquerda <= direita:
        frase = frases[esquerda]
        if usado + _palavras(frase) > limite:
            break
        inicio.append(frase)
        usado += _palavras(frase)
        esquerda += 1
        if esquerda > direita:
            break
        frase = frases[direita]
        if usado + _palavras(frase) > limite:
            break
        fim.insert(0, frase)
        usado += _palavras(frase)
        direita -= 1
    if not inicio and not fim:
        return " ".join(texto.split()[:limite]) + f" {_MARCA_CORTE}"
    return " ".join(inicio) + f"\n{_MARCA_CORTE}\n" + " ".join(fim)


def reduzir_por_partes(texto: str, limite: int) -> str:
    """
    Reduz o texto a ~`limite` palavras sem perder ementa, tese ou dispositivo.

    Descarta o relatório e, se ainda faltar espaço, o voto (com marcação). Se
    as partes protegidas sozinhas passam do limite, o teto cede até o dobro
    da cota; além disso, cada parte longa mantém começo e fim (onde ficam a
    ementa e o resultado), cortando entre frases. Sem isso, um acórdão do STJ
    que só traz ementa e decisão entrava inteiro e o teto não valia.
    """
    if _palavras(texto) <= limite:
        return texto
    partes = _secoes(texto)
    if len(partes) == 1:
        return _cortar_meio(texto, limite)

    total = sum(_palavras(c) for _r, c in partes)
    resultado = list(partes)
    for prefixo in _DESCARTAVEIS:
        for indice, (rotulo, conteudo) in enumerate(resultado):
            if total <= limite:
                break
            if rotulo.startswith(prefixo):
                total -= _palavras(conteudo)
                resultado[indice] = (rotulo, f"{rotulo}\n{_MARCA_CORTE} (omitido por tamanho)")

    if total > 2 * limite:
        cotas = distribuir_orcamento([_palavras(c) for _r, c in resultado], 2 * limite)
        resultado = [
            (rotulo, _cortar_meio(conteudo, cota) if _palavras(conteudo) > cota else conteudo)
            for (rotulo, conteudo), cota in zip(resultado, cotas, strict=True)
        ]
    return "\n\n".join(c.strip() for _r, c in resultado)


def distribuir_orcamento(tamanhos: list[int], teto: int) -> list[int]:
    """
    Quanto cada texto pode ocupar. Textos curtos cabem inteiros; o que sobra é
    dividido igualmente entre os longos (sem ordem de importância entre eles).
    """
    if sum(tamanhos) <= teto:
        return list(tamanhos)
    cotas = [0] * len(tamanhos)
    pendentes = set(range(len(tamanhos)))
    restante = teto
    while pendentes:
        fatia = restante // len(pendentes)
        cabem = {i for i in pendentes if tamanhos[i] <= fatia}
        if not cabem:
            for i in pendentes:
                cotas[i] = fatia
            break
        for i in cabem:
            cotas[i] = tamanhos[i]
            restante -= tamanhos[i]
        pendentes -= cabem
    return cotas


def _tipo(item: EvidenceItem) -> str:
    if item.e_julgado:
        return "JULGADO"
    return {
        "statute": "NORMA (texto vigente)",
        "corpus_chunk": "CORPUS DE REFERÊNCIA",
        "official_news": "NOTÍCIA OFICIAL",
    }.get(item.source_type, "FONTE")


def _identificacao(item: EvidenceItem) -> str:
    partes = [item.title or item.evidence_id]
    if item.tribunal or item.process_number:
        partes.append(" / ".join(p for p in (item.tribunal, item.process_number) if p))
    if item.decision_date:
        partes.append(f"julgado em {item.decision_date.isoformat()}")
    if item.official_url:
        partes.append(item.official_url)
    return " | ".join(partes)


def renderizar_material(bundle: EvidenceBundle | None, *, teto: int | None = None) -> str:
    """Todas as fontes com texto do bundle, no mesmo nível, prontas para o prompt."""
    if bundle is None:
        return SEM_MATERIAL
    itens = bundle.itens_com_texto
    if not itens:
        return SEM_MATERIAL

    cotas = distribuir_orcamento([i.palavras for i in itens], teto or teto_material())
    blocos: list[str] = []
    for numero, (item, cota) in enumerate(zip(itens, cotas, strict=True), start=1):
        texto = item.full_text.strip()
        if item.palavras > cota:
            texto = reduzir_por_partes(texto, cota)
        aviso = str(item.metadata.get("citation_caveat") or "").strip()
        blocos.append(
            f"[FONTE {numero}] {_tipo(item)} · id {item.evidence_id}\n"
            f"{_identificacao(item)}\n" + (f"Ressalva: {aviso}\n" if aviso else "") + texto
        )

    return (
        f"MATERIAL PESQUISADO — {len(itens)} fonte(s) confiável(is), todas no mesmo nível.\n"
        "Use e combine livremente qualquer uma delas para construir a questão. "
        "Cite somente acórdãos, súmulas, temas e normas que aparecem abaixo.\n\n"
        + "\n\n".join(blocos)
    )
