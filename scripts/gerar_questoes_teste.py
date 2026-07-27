#!/usr/bin/env python3
"""
Script de geração de questões de teste pós-implementação Sprint 2.

Gera N questões de disciplinas distintas e salva em outputs/, com
nome `questao_teste_<disciplina>_<timestamp>.json`. Também imprime o
get_summary() de cada uma para conferência rápida.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

# Carregar .env (se python-dotenv estiver disponível)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Garantir que src/ esteja no PYTHONPATH
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from oral_question_generation.flow.flow_manager import FlowManager  # noqa: E402


DISCIPLINAS_ALVO = ["Direito Agrário", "Direito Constitucional"]


def main() -> int:
    out_dir = ROOT / "outputs"
    out_dir.mkdir(exist_ok=True)

    fm = FlowManager()

    resultados = []
    for disciplina in DISCIPLINAS_ALVO:
        print(f"\n{'═' * 70}")
        print(f"🎯 Gerando questão para: {disciplina}")
        print("═" * 70)
        flow_output = fm.executar_fluxo_completo(disciplina=disciplina)

        if not flow_output.success or not flow_output.questao:
            print(f"❌ Falha na geração para {disciplina}: {flow_output.error_message}")
            resultados.append((disciplina, None))
            continue

        questao = flow_output.questao
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = disciplina.replace(" ", "_")
        filename = f"questao_teste_{slug}_{timestamp}.json"
        filepath = out_dir / filename

        with filepath.open("w", encoding="utf-8") as fp:
            json.dump(
                questao.model_dump(mode="json"),
                fp,
                ensure_ascii=False,
                indent=2,
                default=str,
            )

        print(f"\n✅ Questão salva: {filepath}")
        print(f"\n--- get_summary() ---\n{questao.get_summary()}\n")
        resultados.append((disciplina, filepath))

    print("\n" + "═" * 70)
    print("📊 RESUMO DA RODADA")
    print("═" * 70)
    for disciplina, filepath in resultados:
        status = f"✓ {filepath.name}" if filepath else "✗ falhou"
        print(f"  - {disciplina}: {status}")

    return 0 if all(r[1] for r in resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
