#!/usr/bin/env python
"""
Importa saídas do próprio sistema como corpus negativo (nível C).

Estas questões foram geradas pelo pipeline e reprovadas na revisão — nenhuma
atendia aos critérios dos prompts. É exatamente por isso que valem: a
calibração primária do score mede se ele separa o corpus A (prova real) do
corpus C (saída reprovada), e isso não consome tempo de jurista.

O contrato impede o engano óbvio: `ReferenceQuestion` recusa
`human_quality_level="A"` quando `origin="output_gerado"`.

Uso:
    python scripts/import_rejected_outputs.py --dir outputs/ --dry-run
    python scripts/import_rejected_outputs.py --dir outputs/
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

from src.oral_question_generation.models.reference_question import (  # noqa: E402
    ReferenceQuestion,
)
from src.oral_question_generation.repositories import (  # noqa: E402
    ReferenceQuestionRepository,
)


def _para_reference_question(dados: dict, arquivo: Path) -> ReferenceQuestion:
    """Converte um `QuestaoJuridica` serializado em exemplar negativo."""
    criterios = [
        {"quesito": q.get("quesito_variavel", ""), **(q.get("criterios") or {})}
        for q in dados.get("quesitos_especificos", [])
    ]

    auditoria = dados.get("auditoria_qualidade") or {}

    return ReferenceQuestion(
        reference_id=f"gerada-{dados.get('id_questao') or arquivo.stem}",
        discipline=dados.get("disciplina") or "Não classificada",
        support_text=dados.get("texto_apoio", ""),
        questions=dados.get("perguntas", []),
        expected_answer=dados.get("padrao_resposta") or None,
        criteria=criterios,
        human_quality_level="C",
        origin="output_gerado",
        source=f"pipeline {dados.get('versao_sistema', '?')}",
        year=int(str(dados.get("data_geracao", ""))[:4] or 0) or None,
        metadata={
            "arquivo": arquivo.name,
            "id_questao": dados.get("id_questao"),
            # O veredicto de então é o rótulo humano implícito deste corpus.
            "veredicto_original": auditoria.get("veredicto"),
            "motivos_originais": auditoria.get("motivos_veredicto", []),
            "total_consultas_rag": auditoria.get("total_consultas_rag"),
        },
    )


async def importar(diretorio: Path, dry_run: bool) -> int:
    arquivos = sorted(diretorio.glob("questao_*.json"))
    print(f"encontrados {len(arquivos)} arquivos em {diretorio}")

    questoes: list[ReferenceQuestion] = []
    erros = 0
    for arquivo in arquivos:
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
            questoes.append(_para_reference_question(dados, arquivo))
        except Exception as e:
            erros += 1
            print(f"  [erro] {arquivo.name}: {str(e)[:120]}")

    print(f"\n  convertidas: {len(questoes)}  |  com erro: {erros}")

    por_disciplina = collections.Counter(q.discipline for q in questoes)
    print("\n  por disciplina:")
    for d, n in por_disciplina.most_common():
        print(f"    {n:4d}  {d}")

    veredictos = collections.Counter(
        q.metadata.get("veredicto_original") or "sem auditoria" for q in questoes
    )
    print("\n  veredicto na geração:")
    for v, n in veredictos.most_common():
        print(f"    {n:4d}  {v}")

    unicas = len({q.fingerprint for q in questoes})
    print(f"\n  fingerprints únicos: {unicas} de {len(questoes)}")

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
    p.add_argument(
        "--dir", type=Path, default=RAIZ / "outputs", help="diretório com os JSONs gerados"
    )
    p.add_argument("--dry-run", action="store_true", help="valida sem gravar")
    args = p.parse_args()
    return asyncio.run(importar(args.dir, args.dry_run))


if __name__ == "__main__":
    sys.exit(main())
