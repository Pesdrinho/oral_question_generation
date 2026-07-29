#!/usr/bin/env python
"""
Diagnostica por que a API do Supabase não enxerga uma tabela.

O PostgREST devolve o mesmo erro (PGRST205) quando a tabela não existe e quando
ela existe mas o papel da requisição não tem privilégio. Este script separa os
casos e, principalmente, mostra **qual papel** a chave configurada carrega —
que foi a causa real quando isto foi escrito.

Uso:
    python scripts/diagnosticar_supabase.py
"""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).parent.parent
sys.path.insert(0, str(RAIZ))

TABELAS_NOVAS = [
    "oqg_schema_migrations",
    "evidence_items",
    "evidence_bundles",
    "reference_questions",
    "reference_question_embeddings",
    "human_quality_annotations",
    "quality_evaluation_runs",
    "quality_dimension_scores",
    "quality_gate_results",
    "benchmark_versions",
]
TABELAS_ANTIGAS = ["documents", "legal_documents"]


def papel_da_chave(chave: str) -> dict:
    """Lê os claims do JWT sem validar assinatura — só para diagnóstico."""
    try:
        payload = chave.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        return {}


def main() -> int:
    from dotenv import load_dotenv
    from supabase import create_client

    load_dotenv(RAIZ / ".env")
    url = os.getenv("SUPABASE_URL")
    chave = os.getenv("SUPABASE_SERVICE_KEY")

    if not url or not chave:
        print("SUPABASE_URL e SUPABASE_SERVICE_KEY são obrigatórias no .env")
        return 1

    print(f"instância: {url}")

    claims = papel_da_chave(chave)
    papel = claims.get("role", "desconhecido")
    print(f"papel da chave configurada: {papel}")

    if papel == "anon":
        print(
            "\n  ATENÇÃO: a chave em SUPABASE_SERVICE_KEY é a chave pública.\n"
            "  Tabelas concedidas apenas ao service_role ficarão invisíveis, e o\n"
            "  pipeline inteiro roda com acesso público à base vetorial.\n"
            "  Ver db/conceder_acesso.sql."
        )

    client = create_client(url, chave)

    def testar(nome: str) -> str:
        try:
            client.table(nome).select("*", count="exact").limit(1).execute()
            return "visível"
        except Exception as e:
            return "PGRST205" if "PGRST205" in str(e) else str(e)[:60]

    print("\ntabelas anteriores ao projeto:")
    for t in TABELAS_ANTIGAS:
        print(f"  {t:32s} {testar(t)}")

    print("\ntabelas criadas pelas migrations:")
    invisiveis = 0
    for t in TABELAS_NOVAS:
        estado = testar(t)
        invisiveis += estado == "PGRST205"
        print(f"  {t:32s} {estado}")

    if invisiveis == len(TABELAS_NOVAS) and papel == "anon":
        print(
            f"\nconclusão: as {invisiveis} tabelas estão invisíveis para o papel "
            f"'{papel}'.\nTroque a chave pela service key ou conceda ao anon "
            "(db/conceder_acesso.sql)."
        )
        return 2
    if invisiveis:
        print(f"\nconclusão: {invisiveis} tabela(s) invisível(is). Ver db/diagnostico.sql.")
        return 2

    print("\nconclusão: todas as tabelas estão acessíveis.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
