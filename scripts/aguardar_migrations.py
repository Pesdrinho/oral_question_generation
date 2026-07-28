#!/usr/bin/env python
"""
Aguarda a RPC `exec_sql` ficar disponível e aplica as migrations pendentes.

Existe porque criar a função no console do Supabase não a torna imediatamente
visível: o PostgREST mantém um cache de schema próprio e responde `PGRST202`
até recarregá-lo. O sintoma engana — parece permissão, é cache.

Uso:
    python scripts/aguardar_migrations.py --intervalo 60 --limite 60
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).parent.parent
sys.path.insert(0, str(RAIZ))


def _cliente():
    import os

    from dotenv import load_dotenv
    from supabase import create_client

    load_dotenv(RAIZ / ".env")
    return create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])


def diagnosticar(client) -> tuple[bool, str]:
    """
    Testa a RPC e traduz o erro em causa provável.

    Distinguir as causas importa: cada uma tem uma correção diferente, e o
    `PGRST202` é ambíguo o bastante para mandar alguém depurar permissão
    quando o problema é cache.
    """
    try:
        client.rpc("exec_sql", {"query": "SELECT 1"}).execute()
        return True, "disponível"
    except Exception as e:
        msg = str(e)
        if "PGRST202" in msg or "schema cache" in msg:
            return False, (
                "PGRST202 — o PostgREST não enxerga a função. Ou ela não foi criada, "
                "ou o cache de schema está velho. Rode no SQL Editor: "
                "NOTIFY pgrst, 'reload schema';"
            )
        if "permission denied" in msg.lower() or "not authorized" in msg.lower():
            return False, "permissão negada — a service key não pode executar a função"
        if "PGRST203" in msg:
            return False, (
                "PGRST203 — assinatura ambígua. A função precisa ter exatamente um "
                "parâmetro chamado `query` do tipo text"
            )
        return False, msg[:160]


def aplicar_migrations() -> int:
    """Roda `db/migrate.py up`, repassando a saída."""
    print("\n" + "=" * 64)
    print("RPC disponível — aplicando migrations")
    print("=" * 64)
    r = subprocess.run(
        [sys.executable, str(RAIZ / "db" / "migrate.py"), "up"],
        cwd=RAIZ,
        capture_output=True,
        text=True,
    )
    print(r.stdout)
    if r.stderr.strip():
        print("stderr:", r.stderr[:2000])
    return r.returncode


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--intervalo", type=int, default=60, help="segundos entre tentativas")
    p.add_argument("--limite", type=int, default=60, help="número máximo de tentativas")
    args = p.parse_args()

    client = _cliente()
    ultima_causa = ""

    for tentativa in range(1, args.limite + 1):
        disponivel, causa = diagnosticar(client)
        marca = time.strftime("%H:%M:%S")

        if disponivel:
            print(f"[{marca}] tentativa {tentativa}: RPC disponível")
            codigo = aplicar_migrations()
            if codigo == 0:
                print(f"\n[{marca}] migrations aplicadas com sucesso")
            return codigo

        # Só repete a causa quando ela muda, para o log não virar ruído.
        if causa != ultima_causa:
            print(f"[{marca}] tentativa {tentativa}: {causa}", flush=True)
            ultima_causa = causa
        elif tentativa % 10 == 0:
            print(f"[{marca}] tentativa {tentativa}: sem mudança", flush=True)

        time.sleep(args.intervalo)

    print(f"\nlimite de {args.limite} tentativas atingido — RPC nunca ficou disponível")
    return 1


if __name__ == "__main__":
    sys.exit(main())
