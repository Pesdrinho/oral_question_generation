#!/usr/bin/env python
"""
Runner de migrations SQL versionadas.

O schema do Supabase era gerenciado à mão pelo console: não havia registro do
que fora aplicado, nem como reverter. Este runner é o mínimo que resolve isso
sem dependência nova — os arquivos `.sql` são a fonte da verdade e a tabela
`oqg_schema_migrations` registra o que já rodou.

Convenção de nomes em `db/migrations/`:

    0001_nome_da_migration.sql        # aplicação
    0001_nome_da_migration.down.sql   # reversão (opcional, mas recomendada)

Uso:

    python db/migrate.py status          # o que está aplicado e o que falta
    python db/migrate.py up --dry-run    # mostra o SQL sem executar
    python db/migrate.py up              # aplica as pendentes, em ordem
    python db/migrate.py up --aguardar 120   # espera o banco subir antes
    python db/migrate.py down 1          # reverte as N últimas aplicadas

Há dois caminhos de execução, nesta ordem de preferência:

1. `DATABASE_URL` — conexão direta ao Postgres. Não depende do PostgREST nem da
   RPC `exec_sql`, e por isso funciona num schema virgem. É o caminho usado no
   arranque do container.
2. `SUPABASE_URL` + `SUPABASE_SERVICE_KEY` — via RPC `exec_sql`. Fallback para
   quando não há acesso direto ao Postgres; exige que a RPC já exista.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
PADRAO_NOME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")

# Prefixo próprio: `public.schema_migrations` já é usado pelo Supabase Realtime
# (colunas `version` bigint e `inserted_at`). Criar a nossa com o mesmo nome vira
# no-op silencioso, e o INSERT seguinte falha por coluna inexistente — abortando
# a transação inteira do SQL Editor sem criar tabela alguma.
TABELA_CONTROLE = "oqg_schema_migrations"

SQL_TABELA_CONTROLE = f"""
CREATE TABLE IF NOT EXISTS {TABELA_CONTROLE} (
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


class BancoIndisponivel(RuntimeError):
    """O banco não respondeu. Distinto de 'schema vazio' — ver `Backend.aplicadas`."""


def _carregar_env() -> None:
    """
    Carrega `.env` e, em seguida, os secrets montados em disco.

    O módulo de secrets é carregado pelo caminho, e não por `import
    oral_question_generation.config.secrets`: o `__init__` do pacote arrasta
    CrewAI junto, e este runner roda no arranque do container, antes do
    uvicorn. Pagar segundos de import de LLM para ler um arquivo de segredo
    seria desproporcional — e acrescentaria um modo de falha a um passo que
    precisa ser o mais simples possível.
    """
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).parent.parent / ".env")

    caminho = (
        Path(__file__).parent.parent / "src" / "oral_question_generation" / "config" / "secrets.py"
    )
    if not caminho.is_file():
        return

    import importlib.util

    spec = importlib.util.spec_from_file_location("_oqg_secrets", caminho)
    if spec is None or spec.loader is None:
        return
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    modulo.carregar_secrets()


class BackendPostgres:
    """
    Aplica migrations por conexão direta ao Postgres (`DATABASE_URL`).

    É o caminho preferido porque não depende do PostgREST: DDL não passa por
    cache de schema, não exige a RPC `exec_sql` e não sofre com o bootstrap
    circular de precisar de uma função no banco para poder criar coisas no
    banco. Cada migration roda numa transação — falhou no meio, não deixa
    schema pela metade.
    """

    nome = "conexão direta (DATABASE_URL)"

    def __init__(self, dsn: str) -> None:
        import psycopg  # import tardio: só é dependência de quem usa este backend

        self._psycopg = psycopg
        self._dsn = dsn

    def verificar(self) -> None:
        try:
            with self._psycopg.connect(self._dsn, connect_timeout=10) as con:
                con.execute("SELECT 1")
        except Exception as e:
            raise BancoIndisponivel(str(e)[:200]) from e

    def executar(self, sql: str) -> None:
        with self._psycopg.connect(self._dsn, connect_timeout=10) as con:
            con.execute(sql)

    def aplicadas(self) -> dict[str, dict]:
        sql = f"SELECT version, name, checksum FROM {TABELA_CONTROLE}"
        try:
            with self._psycopg.connect(self._dsn, connect_timeout=10) as con:
                linhas = con.execute(sql).fetchall()
        except self._psycopg.errors.UndefinedTable:
            # Tabela de controle ainda não existe: schema virgem, nada aplicado.
            return {}
        except Exception as e:
            raise BancoIndisponivel(str(e)[:200]) from e
        return {v: {"version": v, "name": n, "checksum": c} for v, n, c in linhas}

    def registrar(self, versao: str, nome: str, checksum: str) -> None:
        self.executar(
            f"INSERT INTO {TABELA_CONTROLE} (version, name, checksum) "
            f"VALUES ('{versao}', '{nome}', '{checksum}') ON CONFLICT (version) DO NOTHING"
        )

    def desregistrar(self, versao: str) -> None:
        self.executar(f"DELETE FROM {TABELA_CONTROLE} WHERE version = '{versao}'")


class BackendPostgREST:
    """
    Aplica migrations pela RPC `exec_sql` do Supabase.

    Fallback para quando não há `DATABASE_URL`. Depende da RPC existir e do
    cache de schema do PostgREST estar quente — por isso os erros de
    indisponibilidade são traduzidos, e não engolidos.
    """

    nome = "RPC exec_sql (PostgREST)"

    # PGRST002/PGRST001: o PostgREST não conseguiu falar com o Postgres.
    # PGRST205/42P01: falou, e a tabela não existe. Só o segundo caso é "vazio".
    _CODIGOS_INDISPONIVEL = ("PGRST002", "PGRST001", "PGRST000")
    _CODIGOS_TABELA_AUSENTE = ("PGRST205", "42P01")

    # Quando o upstream `rest` da stack do Supabase não está de pé, quem responde
    # é o Kong — 502/503/504 com corpo `{"message": ...}` fora do formato do
    # PostgREST. Sem esta classificação a queda virava traceback com exit 1, e o
    # entrypoint abortava o container como se fosse migration quebrada —
    # derrubando a API inteira em vez de subi-la degradada.
    #
    # O status HTTP NÃO é sinal confiável: depende da versão do postgrest-py.
    # Até a 2.27 o corpo do Kong falha na validação e vira APIError com
    # `code=503`; da 2.28 em diante a validação passa (campos opcionais) e o
    # APIError chega com `code=None` e só a mensagem. Por isso a classificação
    # olha também as mensagens que o Kong emite quando não há upstream — e
    # nenhuma delas pode vir de um erro de SQL, que o PostgREST sempre devolve
    # com um código próprio.
    _GATEWAY_STATUSES = frozenset({"502", "503", "504"})
    _MENSAGENS_GATEWAY = (
        "name resolution failed",  # serviço ausente no DNS do Swarm
        "failure to get a peer from the ring-balancer",
        "an invalid response was received from the upstream server",
        "the upstream server is timing out",
        "upstream connect error",
        "no healthy upstream",
    )

    def __init__(self, client) -> None:
        self._client = client

    @classmethod
    def _unavailable_reason(cls, exc: Exception) -> str | None:
        """Descreve a indisponibilidade, ou `None` se o erro for de outra natureza."""
        msg = str(exc)
        if any(c in msg for c in cls._CODIGOS_INDISPONIVEL):
            return msg[:200]

        status = str(getattr(exc, "code", None) or "")
        texto = " ".join(
            str(getattr(exc, campo, None) or "") for campo in ("message", "details")
        ).lower()
        assinatura = next((m for m in cls._MENSAGENS_GATEWAY if m in texto), None)
        if status in cls._GATEWAY_STATUSES or assinatura:
            sinal = f"HTTP {status}" if status in cls._GATEWAY_STATUSES else assinatura
            return (
                f"gateway do Supabase sem upstream ({sinal}) — o serviço PostgREST "
                "(`rest`) da stack do Supabase não está acessível. "
                "DATABASE_URL dispensa esse caminho"
            )

        try:
            import httpx
        except ImportError:  # pragma: no cover - httpx vem com o supabase
            return None
        if isinstance(exc, httpx.TransportError):
            # DNS, conexão recusada, timeout: nem chegou ao gateway.
            return f"falha de rede até o Supabase: {type(exc).__name__}: {msg[:150]}"
        return None

    def verificar(self) -> None:
        try:
            self._client.rpc("exec_sql", {"query": "SELECT 1"}).execute()
        except Exception as e:
            reason = self._unavailable_reason(e)
            if reason:
                raise BancoIndisponivel(reason) from e
            msg = str(e)
            if "PGRST202" in msg or "schema cache" in msg:
                raise SystemExit(AJUDA_EXEC_SQL) from e
            raise

    def executar(self, sql: str) -> None:
        try:
            self._client.rpc("exec_sql", {"query": sql}).execute()
        except Exception as e:
            reason = self._unavailable_reason(e)
            if reason:
                raise BancoIndisponivel(reason) from e
            msg = str(e)
            if "exec_sql" in msg and ("not find" in msg or "does not exist" in msg):
                raise SystemExit(AJUDA_EXEC_SQL) from e
            raise

    def aplicadas(self) -> dict[str, dict]:
        try:
            r = self._client.table(TABELA_CONTROLE).select("*").execute()
        except Exception as e:
            msg = str(e)
            if any(c in msg for c in self._CODIGOS_TABELA_AUSENTE) or "does not exist" in msg:
                # Schema virgem: nada aplicado.
                return {}
            # Qualquer outra falha é indisponibilidade. Tratá-la como "vazio"
            # faria o runner anunciar que tudo está pendente durante uma queda
            # do banco — leitura falsa que convida a reaplicar o schema inteiro.
            raise BancoIndisponivel(msg[:200]) from e
        return {linha["version"]: linha for linha in r.data}

    def registrar(self, versao: str, nome: str, checksum: str) -> None:
        try:
            self._client.table(TABELA_CONTROLE).insert(
                {"version": versao, "name": nome, "checksum": checksum}
            ).execute()
        except Exception as e:
            # Gateway caiu entre aplicar e registrar: as migrations usam IF NOT
            # EXISTS, então o próximo arranque reaplica sem dano.
            reason = self._unavailable_reason(e)
            if reason:
                raise BancoIndisponivel(reason) from e
            raise

    def desregistrar(self, versao: str) -> None:
        try:
            self._client.table(TABELA_CONTROLE).delete().eq("version", versao).execute()
        except Exception as e:
            reason = self._unavailable_reason(e)
            if reason:
                raise BancoIndisponivel(reason) from e
            raise


def criar_backend():
    """Prefere a conexão direta; cai para a RPC quando não há `DATABASE_URL`."""
    _carregar_env()

    dsn = os.getenv("DATABASE_URL")
    if dsn:
        try:
            return BackendPostgres(dsn)
        except ImportError:
            print("AVISO: DATABASE_URL definida mas psycopg não instalado — usando a RPC")

    from supabase import create_client

    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise SystemExit(
            "Defina DATABASE_URL (preferido) ou SUPABASE_URL + SUPABASE_SERVICE_KEY no .env"
        )
    return BackendPostgREST(create_client(url, key))


def aguardar_banco(backend, limite_segundos: int) -> None:
    """
    Espera o banco responder, até `limite_segundos`.

    Existe para o arranque do container: numa recriação de stack a API sobe
    antes do Postgres estar pronto, e abortar na primeira tentativa deixaria o
    schema desatualizado até alguém perceber.
    """
    inicio = time.monotonic()
    tentativa = 0
    while True:
        tentativa += 1
        try:
            backend.verificar()
            if tentativa > 1:
                print(f"banco respondeu na tentativa {tentativa}")
            return
        except BancoIndisponivel as e:
            decorrido = time.monotonic() - inicio
            if decorrido >= limite_segundos:
                raise BancoIndisponivel(
                    f"banco indisponível após {int(decorrido)}s ({tentativa} tentativas): {e}"
                ) from e
            if tentativa == 1:
                print(f"banco indisponível ({e}) — aguardando até {limite_segundos}s", flush=True)
            time.sleep(min(5, max(1, limite_segundos // 12)))


def cmd_status(backend) -> int:
    registradas = backend.aplicadas()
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


def cmd_up(backend, dry_run: bool) -> int:
    if not dry_run:
        backend.executar(SQL_TABELA_CONTROLE)

    registradas = backend.aplicadas()
    pendentes = [m for m in carregar_migrations() if m.version not in registradas]

    if not pendentes:
        print("nada a aplicar — schema em dia")
        return 0

    for mig in pendentes:
        print(f"\n{'— DRY RUN —' if dry_run else '▶'} {mig.version}_{mig.name}")
        if dry_run:
            print(mig.sql)
            continue

        backend.executar(mig.sql)
        backend.registrar(mig.version, mig.name, mig.checksum)
        print(f"  aplicada ({len(mig.sql.splitlines())} linhas de SQL)")

    verbo = "seriam aplicadas" if dry_run else "aplicadas"
    print(f"\n{len(pendentes)} migration(s) {verbo}")
    return 0


def cmd_down(backend, quantidade: int, dry_run: bool) -> int:
    registradas = backend.aplicadas()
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

        backend.executar(sql)
        backend.desregistrar(versao)
        print("  revertida")

    verbo = "seriam revertidas" if dry_run else "revertidas"
    print(f"\n{len(alvos)} migration(s) {verbo}")
    return 0


def cmd_sql(saida: Path | None) -> int:
    """
    Emite as migrations pendentes como um único script.

    Serve para aplicar pelo SQL Editor do console, sem depender da RPC
    `exec_sql`. A RPC é conveniente para automação, mas exigi-la para o setup
    inicial cria uma dependência circular: sem ela não há tabelas, e criá-la já
    é um passo manual. O script inclui o registro de controle, de
    modo que `status` e `down` continuem funcionando depois.
    """
    migrations = carregar_migrations()
    if not migrations:
        print("nenhuma migration em db/migrations/")
        return 0

    partes = [
        "-- Migrations consolidadas — aplicar no SQL Editor do Supabase.",
        "-- Gerado por db/migrate.py sql.",
        f"-- Registra em {TABELA_CONTROLE} (não em schema_migrations, que pertence ao Supabase).",
        "",
        SQL_TABELA_CONTROLE.strip(),
        "",
    ]

    for mig in migrations:
        partes += [
            "",
            "-- " + "=" * 68,
            f"-- {mig.version}_{mig.name}",
            "-- " + "=" * 68,
            "",
            mig.sql.strip(),
            "",
            f"INSERT INTO {TABELA_CONTROLE} (version, name, checksum)",
            f"VALUES ('{mig.version}', '{mig.name}', '{mig.checksum}')",
            "ON CONFLICT (version) DO NOTHING;",
        ]

    script = "\n".join(partes) + "\n"

    if saida:
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(script, encoding="utf-8")
        print(f"gravado em {saida} ({len(script.splitlines())} linhas)")
        print("Cole o conteúdo no SQL Editor do Supabase e execute.")
    else:
        print(script)

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    sub.add_parser("status", help="mostra o que está aplicado e o que falta")

    p_sql = sub.add_parser(
        "sql", help="emite o SQL consolidado para colar no console (dispensa a RPC)"
    )
    p_sql.add_argument("--out", type=Path, help="grava em arquivo em vez de imprimir")

    p_up = sub.add_parser("up", help="aplica as migrations pendentes")
    p_up.add_argument("--dry-run", action="store_true", help="mostra o SQL sem executar")
    p_up.add_argument(
        "--aguardar",
        type=int,
        default=0,
        metavar="SEGUNDOS",
        help="espera o banco responder por até N segundos antes de desistir",
    )

    p_down = sub.add_parser("down", help="reverte as N últimas migrations")
    p_down.add_argument("quantidade", type=int, nargs="?", default=1)
    p_down.add_argument("--dry-run", action="store_true", help="mostra o SQL sem executar")

    args = parser.parse_args(argv)

    # `sql` só lê arquivos: não deve exigir credenciais.
    if args.comando == "sql":
        return cmd_sql(args.out)

    backend = criar_backend()
    print(f"backend: {backend.nome}")

    try:
        if args.comando == "up" and not args.dry_run:
            aguardar_banco(backend, getattr(args, "aguardar", 0))

        if args.comando == "status":
            return cmd_status(backend)
        if args.comando == "up":
            return cmd_up(backend, args.dry_run)
        if args.comando == "down":
            return cmd_down(backend, args.quantidade, args.dry_run)
    except BancoIndisponivel as e:
        # Código 2 distingue "banco fora do ar" de "migration quebrada" (1).
        # O entrypoint usa essa diferença para decidir se sobe a API mesmo assim.
        print(f"\nERRO: {e}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
