#!/usr/bin/env python
"""
Runner de migrations SQL versionadas.

O schema do Supabase era gerenciado à mão pelo console: não havia registro do
que fora aplicado, nem como reverter. Este runner é o mínimo que resolve isso
sem dependência nova — os arquivos `.sql` são a fonte da verdade e a tabela
`schema_migrations` registra o que já rodou.

Convenção de nomes em `db/migrations/`:

    0001_nome_da_migration.sql        # aplicação
    0001_nome_da_migration.down.sql   # reversão (opcional, mas recomendada)

Uso:

    python db/migrate.py status          # o que está aplicado e o que falta
    python db/migrate.py up --dry-run    # mostra o SQL sem executar
    python db/migrate.py up              # aplica as pendentes, em ordem
    python db/migrate.py down 1          # reverte as N últimas aplicadas

A execução usa a RPC `exec_sql` do Supabase. Se ela não existir no projeto, o
runner explica como criá-la em vez de falhar de forma obscura.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
PADRAO_NOME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")

SQL_TABELA_CONTROLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     text PRIMARY KEY,
    name        text NOT NULL,
    checksum    text NOT NULL,
    applied_at  timestamptz NOT NULL DEFAULT now()
);
"""

AJUDA_EXEC_SQL = """
A RPC `exec_sql` não existe neste projeto Supabase. Crie-a uma única vez,
pelo SQL Editor do console:

    create or replace function exec_sql(query text)
    returns void
    language plpgsql
    security definer
    as $$
    begin
      execute query;
    end;
    $$;

    revoke all on function exec_sql(text) from public, anon, authenticated;

A revogação importa: sem ela, qualquer chave anônima poderia executar SQL
arbitrário.
"""


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    path: Path

    @property
    def sql(self) -> str:
        return self.path.read_text(encoding="utf-8")

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()[:16]

    @property
    def down_path(self) -> Path:
        return self.path.with_suffix(".down.sql")

    @property
    def tem_reversao(self) -> bool:
        return self.down_path.exists()


def carregar_migrations() -> list[Migration]:
    """Lê e ordena as migrations do diretório, validando os nomes."""
    if not MIGRATIONS_DIR.exists():
        return []

    encontradas: list[Migration] = []
    for arquivo in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if arquivo.name.endswith(".down.sql"):
            continue
        m = PADRAO_NOME.match(arquivo.name)
        if not m:
            raise ValueError(
                f"nome fora do padrão: {arquivo.name} (esperado: NNNN_nome_em_snake_case.sql)"
            )
        encontradas.append(Migration(version=m.group(1), name=m.group(2), path=arquivo))

    versoes = [mig.version for mig in encontradas]
    duplicadas = {v for v in versoes if versoes.count(v) > 1}
    if duplicadas:
        raise ValueError(f"versões duplicadas: {sorted(duplicadas)}")

    return encontradas


def _cliente():
    from dotenv import load_dotenv
    from supabase import create_client

    load_dotenv(Path(__file__).parent.parent / ".env")
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise SystemExit("SUPABASE_URL e SUPABASE_SERVICE_KEY são obrigatórias no .env")
    return create_client(url, key)


def executar_sql(client, sql: str) -> None:
    """Executa SQL via RPC, traduzindo a ausência da RPC em instrução acionável."""
    try:
        client.rpc("exec_sql", {"query": sql}).execute()
    except Exception as e:
        if "exec_sql" in str(e) and ("not find" in str(e) or "does not exist" in str(e)):
            raise SystemExit(AJUDA_EXEC_SQL) from e
        raise


def aplicadas(client) -> dict[str, dict]:
    """Migrations já registradas, por versão."""
    try:
        r = client.table("schema_migrations").select("*").execute()
        return {linha["version"]: linha for linha in r.data}
    except Exception:
        # A tabela ainda não existe: nada foi aplicado.
        return {}


def cmd_status(client) -> int:
    registradas = aplicadas(client)
    migrations = carregar_migrations()

    if not migrations:
        print("nenhuma migration em db/migrations/")
        return 0

    print(f"{'ver':>5}  {'estado':<10} {'reversão':<9} nome")
    print("-" * 62)
    pendentes = 0
    for mig in migrations:
        registro = registradas.get(mig.version)
        if registro is None:
            estado, pendentes = "PENDENTE", pendentes + 1
        elif registro["checksum"] != mig.checksum:
            estado = "ALTERADA"
        else:
            estado = "aplicada"
        print(
            f"{mig.version:>5}  {estado:<10} {'sim' if mig.tem_reversao else 'não':<9} {mig.name}"
        )

    alteradas = [
        m
        for m in migrations
        if m.version in registradas and registradas[m.version]["checksum"] != m.checksum
    ]
    if alteradas:
        print(
            f"\nAVISO: {len(alteradas)} migration(s) já aplicada(s) foram editadas. "
            "Migration aplicada é imutável — crie uma nova em vez de alterar."
        )
    print(f"\n{len(migrations) - pendentes} aplicada(s), {pendentes} pendente(s)")
    return 0


def cmd_up(client, dry_run: bool) -> int:
    if not dry_run:
        executar_sql(client, SQL_TABELA_CONTROLE)

    registradas = aplicadas(client)
    pendentes = [m for m in carregar_migrations() if m.version not in registradas]

    if not pendentes:
        print("nada a aplicar — schema em dia")
        return 0

    for mig in pendentes:
        print(f"\n{'— DRY RUN —' if dry_run else '▶'} {mig.version}_{mig.name}")
        if dry_run:
            print(mig.sql)
            continue

        executar_sql(client, mig.sql)
        client.table("schema_migrations").insert(
            {
                "version": mig.version,
                "name": mig.name,
                "checksum": mig.checksum,
            }
        ).execute()
        print(f"  aplicada ({len(mig.sql.splitlines())} linhas de SQL)")

    verbo = "seriam aplicadas" if dry_run else "aplicadas"
    print(f"\n{len(pendentes)} migration(s) {verbo}")
    return 0


def cmd_down(client, quantidade: int, dry_run: bool) -> int:
    registradas = aplicadas(client)
    if not registradas:
        print("nada aplicado — nada a reverter")
        return 0

    por_versao = {m.version: m for m in carregar_migrations()}
    alvos = sorted(registradas, reverse=True)[:quantidade]

    for versao in alvos:
        mig = por_versao.get(versao)
        if mig is None:
            print(f"AVISO: {versao} está registrada mas o arquivo sumiu — pulando")
            continue
        if not mig.tem_reversao:
            raise SystemExit(
                f"{versao}_{mig.name} não tem {mig.down_path.name}. "
                "Reverter sem script de reversão apagaria dados de forma imprevisível."
            )

        sql = mig.down_path.read_text(encoding="utf-8")
        print(f"\n{'— DRY RUN —' if dry_run else '◀'} revertendo {versao}_{mig.name}")
        if dry_run:
            print(sql)
            continue

        executar_sql(client, sql)
        client.table("schema_migrations").delete().eq("version", versao).execute()
        print("  revertida")

    verbo = "seriam revertidas" if dry_run else "revertidas"
    print(f"\n{len(alvos)} migration(s) {verbo}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    sub.add_parser("status", help="mostra o que está aplicado e o que falta")

    p_up = sub.add_parser("up", help="aplica as migrations pendentes")
    p_up.add_argument("--dry-run", action="store_true", help="mostra o SQL sem executar")

    p_down = sub.add_parser("down", help="reverte as N últimas migrations")
    p_down.add_argument("quantidade", type=int, nargs="?", default=1)
    p_down.add_argument("--dry-run", action="store_true", help="mostra o SQL sem executar")

    args = parser.parse_args(argv)

    # `status` e o dry-run de `up` não precisam tocar o banco quando só se quer
    # validar os arquivos; ainda assim o cliente é barato de criar.
    client = _cliente()

    if args.comando == "status":
        return cmd_status(client)
    if args.comando == "up":
        return cmd_up(client, args.dry_run)
    if args.comando == "down":
        return cmd_down(client, args.quantidade, args.dry_run)
    return 1


if __name__ == "__main__":
    sys.exit(main())
