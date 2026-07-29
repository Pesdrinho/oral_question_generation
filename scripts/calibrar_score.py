#!/usr/bin/env python
"""
Mede se o score separa prova real de saída reprovada.

É a calibração primária do ADR-4: com pouco tempo de jurista, comparar corpus A
(prova real) contra corpus C (saída que a revisão reprovou) custa zero anotação.

Uso:
    python scripts/calibrar_score.py
    python scripts/calibrar_score.py --holdout --out data/corpus/calibracao.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).parent.parent
sys.path.insert(0, str(RAIZ))

from src.oral_question_generation.benchmarks import (  # noqa: E402
    carregar_corpus_a,
    carregar_corpus_c,
    dividir_por_fonte,
    executar,
)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--jsonl", type=Path, default=RAIZ / "data/corpus/intermediario/questoes.jsonl")
    p.add_argument("--outputs", type=Path, default=RAIZ / "outputs")
    p.add_argument("--holdout", action="store_true", help="separa um holdout por fonte")
    p.add_argument("--out", type=Path, help="grava o resultado em JSON")
    p.add_argument(
        "--modo",
        choices=["comparacao", "producao"],
        default="comparacao",
        help="comparacao descarta gates de contrato; producao mantém todos",
    )
    args = p.parse_args()

    if not args.jsonl.exists():
        print(f"corpus A não encontrado em {args.jsonl}")
        print("Rode antes: python scripts/import_reference_questions.py --file <pdf>")
        return 1

    corpus_a = carregar_corpus_a(args.jsonl)
    corpus_c = carregar_corpus_c(args.outputs)
    print(f"corpus A (prova real): {len(corpus_a)}  |  corpus C (reprovadas): {len(corpus_c)}\n")

    if not corpus_a or not corpus_c:
        print("é preciso ter os dois corpora para medir separação")
        return 1

    resultados = []

    if args.holdout:
        cal_a, hold_a = dividir_por_fonte(corpus_a)
        cal_c, hold_c = dividir_por_fonte(corpus_c)
        resultados.append(executar(cal_a, cal_c, conjunto="calibracao", modo=args.modo))
        if hold_a and hold_c:
            resultados.append(executar(hold_a, hold_c, conjunto="holdout", modo=args.modo))
        else:
            print("aviso: holdout ficou sem um dos níveis; medindo só a calibração\n")
    else:
        resultados.append(executar(corpus_a, corpus_c, conjunto="corpus completo", modo=args.modo))

    for r in resultados:
        print(r.relatorio())
        print()

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps([r.para_dict() for r in resultados], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"gravado em {args.out}")

    return 0 if all(r.discriminacao.aprovado for r in resultados) else 2


if __name__ == "__main__":
    sys.exit(main())
