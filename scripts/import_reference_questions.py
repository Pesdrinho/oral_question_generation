#!/usr/bin/env python
"""
Importa provas orais compiladas para o corpus de referência (nível A).

Em duas etapas, de propósito. A extração de um compilado de centenas de páginas
que reúne editais diferentes erra em alguns recortes, e corrigir antes de
gravar é mais barato do que depois:

    1. PDF  -> .jsonl   (não toca o banco; cada questão vem com `confiavel` e `avisos`)
    2. .jsonl -> banco  (idempotente por fingerprint)

Uso:
    # etapa 1 — extrair e inspecionar
    python scripts/import_reference_questions.py \\
        --file data/corpus/bruto/Compilado.pdf \\
        --out  data/corpus/intermediario/questoes.jsonl

    # etapa 2 — gravar (só o que estiver confiável, salvo --incluir-duvidosas)
    python scripts/import_reference_questions.py \\
        --from-jsonl data/corpus/intermediario/questoes.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).parent.parent
sys.path.insert(0, str(RAIZ))

from src.oral_question_generation.corpus import extrair_questoes, ler_pdf  # noqa: E402
from src.oral_question_generation.models.reference_question import (  # noqa: E402
    ReferenceQuestion,
)
from src.oral_question_generation.repositories import (  # noqa: E402
    ReferenceQuestionRepository,
)


def extrair_para_jsonl(pdf: Path, saida: Path) -> list[dict]:
    """Etapa 1: PDF → `.jsonl` revisável."""
    print(f"lendo {pdf.name} ...")
    paginas = ler_pdf(str(pdf))
    print(f"  {len(paginas)} páginas")

    questoes = extrair_questoes(paginas)
    registros = [q.para_dict() for q in questoes]

    saida.parent.mkdir(parents=True, exist_ok=True)
    with saida.open("w", encoding="utf-8") as f:
        for r in registros:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    _relatorio(registros)
    print(f"\ngravado em {saida}")
    print("Revise as questões com `confiavel: false` antes da etapa 2.")
    return registros


def _relatorio(registros: list[dict]) -> None:
    confiaveis = [r for r in registros if r["confiavel"]]
    print(f"\n  extraídas: {len(registros)}")
    print(f"  confiáveis: {len(confiaveis)}")
    print(f"  para revisar: {len(registros) - len(confiaveis)}")

    print("\n  por disciplina (confiáveis):")
    for d, n in collections.Counter(r["disciplina"] for r in confiaveis).most_common():
        print(f"    {n:4d}  {d}")

    avisos = collections.Counter(a.split("(")[0].strip() for r in registros for a in r["avisos"])
    if avisos:
        print("\n  avisos:")
        for a, n in avisos.most_common(8):
            print(f"    {n:4d}  {a}")


def _para_reference_question(registro: dict, indice: int) -> ReferenceQuestion:
    """Converte um registro do `.jsonl` no contrato do corpus."""
    criterios = [{"numero": q["numero"], **q["conceitos"]} for q in registro.get("quesitos", [])]
    concurso = registro.get("concurso") or "desconhecido"
    ano = registro.get("ano")

    return ReferenceQuestion(
        reference_id=f"{concurso}-{ano}-{registro.get('pagina_inicial')}-{indice}",
        discipline=registro["disciplina"] or "Não classificada",
        support_text=registro.get("enunciado", ""),
        questions=registro.get("perguntas", []),
        expected_answer=registro.get("padrao_resposta") or None,
        criteria=criterios,
        # Prova real aplicada: é o exemplar positivo que define o alvo.
        human_quality_level="A",
        origin="prova_real",
        source=f"{concurso} {ano}".strip(),
        year=ano,
        tags=[t for t in [registro.get("disciplina_bruta", "").strip()] if t],
        metadata={
            "pagina_inicial": registro.get("pagina_inicial"),
            "topicos": registro.get("topicos", "")[:2000],
            "avisos_extracao": registro.get("avisos", []),
            "numero_no_edital": registro.get("numero"),
        },
    )


async def gravar_do_jsonl(caminho: Path, incluir_duvidosas: bool, dry_run: bool) -> int:
    """Etapa 2: `.jsonl` → banco."""
    registros = [
        json.loads(linha)
        for linha in caminho.read_text(encoding="utf-8").splitlines()
        if linha.strip()
    ]
    print(f"lidos {len(registros)} registros de {caminho.name}")

    selecionados = [
        r for r in registros if (r["confiavel"] or incluir_duvidosas) and r.get("disciplina")
    ]
    print(f"selecionados para importar: {len(selecionados)}")

    if len(selecionados) < len(registros):
        print(
            f"  ignorados {len(registros) - len(selecionados)} "
            "(marcados para revisão ou sem disciplina). Use --incluir-duvidosas para forçar."
        )

    questoes: list[ReferenceQuestion] = []
    erros = 0
    for i, r in enumerate(selecionados):
        try:
            questoes.append(_para_reference_question(r, i))
        except Exception as e:
            erros += 1
            print(f"  [erro] registro {i} (pág. {r.get('pagina_inicial')}): {str(e)[:120]}")

    # Fingerprints iguais indicam questão repetida no compilado.
    por_fp = collections.Counter(q.fingerprint for q in questoes)
    duplicadas = sum(1 for n in por_fp.values() if n > 1)
    if duplicadas:
        print(f"  {duplicadas} fingerprint(s) repetido(s) — o upsert consolida em uma linha")

    print(f"\n  válidas: {len(questoes)}  |  com erro: {erros}  |  únicas: {len(por_fp)}")

    if dry_run:
        print("\n--dry-run: nada foi gravado")
        return 0

    resultado = await ReferenceQuestionRepository().importar(questoes)
    print(f"\ngravadas: {resultado}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--file", type=Path, help="PDF de entrada (etapa 1)")
    p.add_argument("--out", type=Path, help="destino do .jsonl (etapa 1)")
    p.add_argument("--from-jsonl", type=Path, help="carrega o .jsonl no banco (etapa 2)")
    p.add_argument(
        "--incluir-duvidosas", action="store_true", help="importa também as marcadas para revisão"
    )
    p.add_argument("--dry-run", action="store_true", help="na etapa 2, valida sem gravar")
    args = p.parse_args()

    if args.file:
        saida = args.out or RAIZ / "data/corpus/intermediario/questoes.jsonl"
        extrair_para_jsonl(args.file, saida)
        return 0

    if args.from_jsonl:
        return asyncio.run(gravar_do_jsonl(args.from_jsonl, args.incluir_duvidosas, args.dry_run))

    p.error("informe --file (etapa 1) ou --from-jsonl (etapa 2)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
