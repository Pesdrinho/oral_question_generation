#!/usr/bin/env python3
"""
Converte JSON de QuestaoJuridica em Markdown legível para revisão humana.

Uso:
    python scripts/questao_to_md.py outputs/questao_XYZ.json
    python scripts/questao_to_md.py outputs/*.json
    python scripts/questao_to_md.py outputs/questao_XYZ.json --out outputs/

Saída padrão: mesmo nome do JSON com extensão .md, no mesmo diretório.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _h(level: int, text: str) -> str:
    return f"{'#' * level} {text}\n"


def _kv(label: str, value: Any) -> str:
    if value in (None, "", [], {}):
        return f"- **{label}:** _(não disponível)_\n"
    return f"- **{label}:** {value}\n"


def _safe_get(d: dict[str, Any], *path: str, default: Any = None) -> Any:
    cur: Any = d
    for k in path:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(k)
        if cur is None:
            return default
    return cur


def _render_perguntas(perguntas: list[str]) -> str:
    if not perguntas:
        return "_(sem perguntas)_\n"
    out = []
    for i, p in enumerate(perguntas, 1):
        out.append(f"**Pergunta {i}.** {p}\n")
    return "\n".join(out) + "\n"


def _render_topicos(topicos: list[dict[str, Any]]) -> str:
    if not topicos:
        return "_(sem tópicos)_\n"
    linhas = []
    for t in topicos:
        nome = t.get("topico") or t.get("nome") or "tópico"
        relevancia = t.get("relevancia") or t.get("peso") or ""
        sub = t.get("subtopicos") or []
        cabec = f"- **{nome}**"
        if relevancia:
            cabec += f" _(relevância: {relevancia})_"
        linhas.append(cabec)
        for s in sub:
            if isinstance(s, dict):
                linhas.append(f"  - {s.get('nome') or s.get('topico') or s}")
            else:
                linhas.append(f"  - {s}")
    return "\n".join(linhas) + "\n"


def _render_quesitos_fixos(qf: dict[str, Any] | None) -> str:
    if not qf:
        return "_(quesitos fixos não disponíveis)_\n"
    linhas = []
    for chave, valor in qf.items():
        if isinstance(valor, dict):
            criterio = valor.get("criterio") or ""
            peso = valor.get("peso")
            conceitos = [v for k, v in valor.items() if k.startswith("conceito_") and v]
            # Nome acentuado do JSON; a chave só serve de fallback para questões antigas
            titulo = valor.get("nome") or chave.replace("_", " ").title()
            linhas.append(f"### {titulo}")
            if criterio:
                linhas.append(f"- Critério: {criterio}")
            if peso is not None:
                linhas.append(f"- Peso: {peso}")
            if conceitos:
                for i, c in enumerate(conceitos):
                    linhas.append(f"  - Conceito {i}: {c}")
            linhas.append("")
        else:
            linhas.append(f"- **{chave}:** {valor}")
    return "\n".join(linhas) + "\n"


def _render_quesitos_especificos(qe: list[Any]) -> str:
    if not qe:
        return "_(sem quesitos específicos)_\n"
    linhas = []
    for i, q in enumerate(qe, 1):
        if isinstance(q, dict):
            pergunta = q.get("quesito_variavel") or q.get("pergunta") or q.get("texto") or ""
            criterios = q.get("criterios_avaliacao") or q.get("criterios") or []
            linhas.append(f"### Pergunta {i}: {pergunta}")
            if criterios:
                if isinstance(criterios, dict):
                    criterios_iter = [
                        criterios[k]
                        for k in sorted(criterios)
                        if k.startswith("conceito_") and criterios.get(k)
                    ]
                else:
                    criterios_iter = criterios

                for c in criterios_iter:
                    if isinstance(c, dict):
                        linhas.append(f"- {c.get('criterio') or c}")
                    else:
                        linhas.append(f"- {c}")
            linhas.append("")
        else:
            linhas.append(f"- {q}")
    return "\n".join(linhas) + "\n"


def _render_referencias_rag(refs: dict[str, Any] | None) -> str:
    if not refs:
        return "_(sem referências RAG capturadas)_\n"
    linhas = [
        f"**Total de consultas:** {refs.get('total_consultas_realizadas', 0)}",
        f"**Total de documentos:** {refs.get('total_documentos_recuperados', 0)}",
        "",
    ]
    for i, r in enumerate(refs.get("referencias", []), 1):
        titulo = r.get("titulo_caso") or r.get("documento_nome") or "Documento"
        score = r.get("score_similaridade")
        score_str = f"{score:.1%}" if isinstance(score, (int, float)) else "n/d"
        secao = r.get("secao_documento") or ""
        tipo = r.get("tipo_documento") or "documento"
        query = r.get("query_utilizada") or ""
        linhas.append(f"### Documento {i}")
        linhas.append(f"- **Título:** {titulo}")
        linhas.append(f"- **Tipo:** {tipo}")
        linhas.append(f"- **Score:** {score_str}")
        if secao:
            linhas.append(f"- **Seção:** {secao}")
        if query:
            linhas.append(f"- **Query usada:** `{query}`")
        linhas.append("")
    return "\n".join(linhas) + "\n"


def _computar_veredicto(
    aq: dict[str, Any] | None,
    inacc: dict[str, Any] | None,
) -> tuple[str | None, list[str]]:
    """
    Replica em script a lógica de veredicto do QuestaoJuridica.
    Permite gerar MD a partir de JSONs antigos (pré-veredicto).
    """
    if not aq and not inacc:
        return None, []

    aq = aq or {}
    flags = (inacc or {}).get("flags", [])
    severidades = [f.get("severidade", "").lower() for f in flags]
    tem_bloqueante = "bloqueante" in severidades
    tem_aviso = "warning" in severidades

    # O que caracteriza inaceitabilidade é a falta de qualquer lastro
    # documental. Zero chamadas RAG com documento-âncora recuperado só indica
    # matéria sem corpus vetorial indexado — a questão nasceu do julgado.
    sem_lastro = aq.get("total_consultas_rag", 0) == 0 and not aq.get("documento_ancora")
    if tem_bloqueante or sem_lastro:
        veredicto = "inaceitavel"
    elif tem_aviso or (aq.get("citacoes") or {}).get("nao_verificadas", 0) > 0:
        veredicto = "revisar"
    else:
        veredicto = "apta"

    motivos: list[str] = []
    if sem_lastro:
        motivos.append("Sem lastro documental: nem RAG nem documento-âncora recuperado")
    cits = aq.get("citacoes") or {}
    nao_verif = cits.get("nao_verificadas", 0)
    if nao_verif:
        motivos.append(f"{nao_verif} citação(ões) não encontrada(s) no RAG")
    if cits.get("mistura_fontes"):
        motivos.append("Resposta mistura conteúdo de múltiplos documentos")
    for f in flags:
        if f.get("codigo") == "no_anchor_respected":
            motivos.append("Documento-âncora foi ignorado pela resposta")
            break
    if not aq.get("enunciado_limpo", True):
        motivos.append("Enunciado contém termos que revelam a resposta")

    return veredicto, motivos[:3]


def _render_auditoria(aq: dict[str, Any] | None) -> str:
    if not aq:
        return "_(bloco de auditoria não disponível — versão anterior do sistema?)_\n"

    enunciado_ok = aq.get("enunciado_limpo", True)
    citacoes = aq.get("citacoes") or {}
    inacc = aq.get("inaceitabilidades_resumo") or {}
    veredicto = aq.get("veredicto") or "n/d"

    linhas = [
        f"- **Veredicto:** `{veredicto}`",
        f"- **Documento-âncora:** `{aq.get('documento_ancora') or '(não usado)'}`",
        f"- **Tipo do documento:** {aq.get('tipo_documento_alvo') or 'n/d'}",
        f"- **Enunciado limpo (anti-spoiler):** {'✅' if enunciado_ok else '⚠️ violações detectadas'}",
        f"- **Consultas RAG:** {aq.get('total_consultas_rag', 0)}",
        f"- **Documentos recuperados:** {aq.get('total_referencias_rag', 0)}",
        "",
        "### Citações no padrão de resposta",
        f"- Total: {citacoes.get('total_citacoes', 0)}",
        f"- Verificadas no RAG: {citacoes.get('verificadas', 0)}",
        f"- Não verificadas: {citacoes.get('nao_verificadas', 0)}",
        f"- Mistura de fontes: {'⚠️ SIM' if citacoes.get('mistura_fontes') else '✅ NÃO'}",
        "",
    ]

    nao_verif = [c for c in (citacoes.get("citacoes") or []) if not c.get("verificada")]
    if nao_verif:
        linhas.append("**Citações suspeitas (não encontradas em nenhum documento RAG):**\n")
        for c in nao_verif:
            linhas.append(f"- `{c.get('texto')}` _(tipo: {c.get('tipo')})_")
        linhas.append("")

    fontes = citacoes.get("fontes_distintas_usadas") or []
    if fontes:
        linhas.append(f"**Fontes efetivamente referenciadas na resposta ({len(fontes)}):**\n")
        for f in fontes:
            linhas.append(f"- {f}")
        linhas.append("")

    if inacc and inacc.get("total", 0) > 0:
        linhas.append("### Flags de inaceitabilidade")
        linhas.append(f"- Total: **{inacc.get('total', 0)}**")
        linhas.append(f"  - Bloqueantes: {inacc.get('bloqueantes', 0)}")
        linhas.append(f"  - Warnings: {inacc.get('warnings', 0)}")
        linhas.append(f"  - Infos: {inacc.get('infos', 0)}")
        por_codigo = inacc.get("por_codigo") or {}
        if por_codigo:
            linhas.append("- Por código:")
            for cod, n in por_codigo.items():
                linhas.append(f"  - `{cod}`: {n}")
        linhas.append("")
    else:
        linhas.append("### Flags de inaceitabilidade\n\n_(nenhuma)_\n")

    return "\n".join(linhas) + "\n"


def _render_inaceitabilidades_detalhe(inacc: dict[str, Any] | None) -> str:
    if not inacc:
        return ""
    flags = inacc.get("flags") or []
    if not flags:
        return ""
    linhas = ["### Detalhe das inaceitabilidades\n"]
    for f in flags:
        sev_emoji = {"bloqueante": "🛑", "warning": "⚠️", "info": "ℹ️"}.get(
            (f.get("severidade") or "").lower(), "•"
        )
        linhas.append(f"- {sev_emoji} **`{f.get('codigo')}`** — {f.get('descricao')}")
        ev = f.get("evidencia")
        if ev:
            linhas.append(f"  - Evidência: `{ev}`")
    linhas.append("")
    return "\n".join(linhas)


def questao_json_para_markdown(data: dict[str, Any]) -> str:
    """
    Converte o dicionário (carregado de um JSON de QuestaoJuridica) em Markdown.

    Aceita tanto o formato 'raw' (model_dump direto) quanto o 'export'
    (to_dict_for_export, que aninha em 'identificacao'/'conteudo'/etc.).
    """
    # Detectar formato e normalizar
    if "identificacao" in data and "conteudo" in data:
        ident = data.get("identificacao") or {}
        cont = data.get("conteudo") or {}
        avalia = data.get("avaliacao") or {}
        ref_rag = data.get("referencias_rag")
        debug = data.get("debug") or {}
        inacc = data.get("inaceitabilidades")
        aq = data.get("auditoria_qualidade")
        flags = debug.get("execution_flags")

        id_questao = ident.get("id_questao")
        disciplina = ident.get("disciplina")
        id_materia = ident.get("id_materia")
        data_geracao = ident.get("data_geracao")

        texto_apoio = cont.get("texto_apoio")
        tipo_texto = cont.get("tipo_texto_apoio")
        perguntas = cont.get("perguntas") or []
        padrao_resposta = cont.get("padrao_resposta")

        topicos = avalia.get("topicos_avaliacao") or []
        quesitos_fixos = avalia.get("quesitos_fixos")
        quesitos_especificos = avalia.get("quesitos_especificos") or []
    else:
        id_questao = data.get("id_questao")
        disciplina = data.get("disciplina")
        id_materia = data.get("id_materia")
        data_geracao = data.get("data_geracao")

        texto_apoio = data.get("texto_apoio")
        tipo_texto = data.get("tipo_texto_apoio")
        perguntas = data.get("perguntas") or []
        padrao_resposta = data.get("padrao_resposta")

        topicos = data.get("topicos_avaliacao") or []
        quesitos_fixos = data.get("quesitos_fixos")
        quesitos_especificos = data.get("quesitos_especificos") or []

        ref_rag = data.get("referencias_rag")
        flags = data.get("execution_flags")
        inacc = data.get("inaceitabilidades")
        aq = data.get("auditoria_qualidade")

    out: list[str] = []
    out.append(_h(1, f"Questão {id_questao or ''} — {disciplina or ''}"))
    out.append("")

    # Veredicto no topo — leitura em 5 segundos para o revisor.
    # Se o JSON não trouxer veredicto pronto, computamos a partir dos dados
    # disponíveis (compatibilidade com JSONs antigos).
    veredicto = (aq or {}).get("veredicto") if aq else None
    motivos = (aq or {}).get("motivos_veredicto") if aq else None
    if not veredicto:
        veredicto, motivos = _computar_veredicto(aq, inacc)
    if veredicto:
        emoji = {
            "apta": "✅",
            "revisar": "⚠️",
            "inaceitavel": "🛑",
        }.get(veredicto, "❔")
        rotulo = {
            "apta": "APTA — pronta para revisão de conteúdo",
            "revisar": "REVISAR — há sinais a checar antes de aprovar",
            "inaceitavel": "INACEITÁVEL — não usar sem regeração",
        }.get(veredicto, veredicto.upper())
        out.append(f"> {emoji} **Veredicto:** {rotulo}\n")
        if motivos:
            out.append(">\n")
            for m in motivos:
                out.append(f"> - {m}\n")
        out.append("\n---\n\n")

    out.append(_h(2, "Identificação"))
    out.append(_kv("ID da questão", id_questao))
    out.append(_kv("Disciplina", disciplina))
    out.append(_kv("ID da matéria", id_materia))
    out.append(_kv("Data de geração", data_geracao))
    out.append(_kv("Tipo do texto de apoio", tipo_texto))
    out.append("")

    out.append(_h(2, "Texto de apoio"))
    out.append(texto_apoio or "_(não disponível)_")
    out.append("")

    out.append(_h(2, "Perguntas"))
    out.append(_render_perguntas(perguntas))

    out.append(_h(2, "Padrão de resposta"))
    out.append(padrao_resposta or "_(não disponível)_")
    out.append("")

    out.append(_h(2, "Tópicos de avaliação"))
    out.append(_render_topicos(topicos))

    out.append(_h(2, "Quesitos fixos"))
    out.append(_render_quesitos_fixos(quesitos_fixos))

    out.append(_h(2, "Quesitos específicos"))
    out.append(_render_quesitos_especificos(quesitos_especificos))

    out.append(_h(2, "Auditoria de qualidade"))
    out.append(_render_auditoria(aq))
    out.append(_render_inaceitabilidades_detalhe(inacc))

    out.append(_h(2, "Referências RAG (auditoria)"))
    out.append(_render_referencias_rag(ref_rag))

    if flags:
        out.append(_h(2, "Execução técnica"))
        total_err = flags.get("total_errors") if isinstance(flags, dict) else None
        total_warn = flags.get("total_warnings") if isinstance(flags, dict) else None
        if total_err is not None:
            out.append(_kv("Erros técnicos", total_err))
        if total_warn is not None:
            out.append(_kv("Warnings", total_warn))
        out.append("")

    return "".join(out)


def converter_arquivo(caminho_json: Path, dir_saida: Path | None = None) -> Path:
    with caminho_json.open("r", encoding="utf-8") as fp:
        data = json.load(fp)

    md = questao_json_para_markdown(data)

    destino_dir = dir_saida if dir_saida else caminho_json.parent
    destino_dir.mkdir(parents=True, exist_ok=True)
    destino = destino_dir / (caminho_json.stem + ".md")

    with destino.open("w", encoding="utf-8") as fp:
        fp.write(md)

    return destino


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arquivos", nargs="+", help="Arquivos JSON de QuestaoJuridica")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Diretório de saída (default: mesmo do JSON)",
    )
    args = parser.parse_args(argv)

    convertidos: list[Path] = []
    erros: list[str] = []
    for entrada in args.arquivos:
        p = Path(entrada)
        if not p.exists():
            erros.append(f"não encontrado: {p}")
            continue
        try:
            destino = converter_arquivo(p, args.out)
            convertidos.append(destino)
            print(f"✓ {p} → {destino}")
        except Exception as e:
            erros.append(f"{p}: {e}")

    if erros:
        for e in erros:
            print(f"✗ {e}", file=sys.stderr)
        return 1 if not convertidos else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
