# Diagnóstico — Supabase self-hosted fora do ar (07/08/2026)

## O que foi medido, de fora

Três serviços do Supabase foram sondados pela URL pública. Cada um conecta no
Postgres com um role diferente, o que permite separar "problema de um serviço"
de "problema do banco":

| Serviço | Role no Postgres | Resultado |
|---|---|---|
| Kong | — (não usa banco) | roteando normalmente |
| GoTrue `/auth/v1/health` | — (resposta estática) | **200** |
| GoTrue `/auth/v1/admin/users` | `supabase_auth_admin` | **500** — `Database error finding users` |
| PostgREST `/rest/v1/` | `authenticator` | **503** — `PGRST002` |
| Storage `/storage/v1/status` | `supabase_storage_admin` | **503** — `name resolution failed` |

## Conclusão

**O Postgres não está atendendo consultas.** Não é um problema do PostgREST.

O que prova isso é o par de respostas do GoTrue: o processo está vivo e responde
HTTP (o `/health` devolve versão sem tocar o banco), mas qualquer endpoint que
consulte o banco falha. Três serviços, três roles distintos, três falhas — o
denominador comum é o `db`.

Os containers *stateless* (Kong, GoTrue, PostgREST) continuam de pé e servindo
erro, e é por isso que a API principal responde `healthy`: nada no caminho
HTTP percebe que o banco sumiu.

---

## Hipóteses, em ordem de probabilidade

Rode na VPS, de cima para baixo. A primeira que confirmar encerra a busca.

### 0. Ver o estado real dos serviços

```bash
docker service ls | grep -i supabase
docker service ps supabase_db --no-trunc | head -5
docker service logs supabase_db --tail 80
```

Se `supabase_db` mostrar `0/1` réplicas ou `Rejected`/`Failed` repetidos, é
crash loop — siga para (1). Se mostrar `1/1` e estável, pule para (2).

### 1. Incompatibilidade de versão maior do Postgres

**A mais provável se o `db` estiver reiniciando.** O stack fixa
`supabase/postgres:17.6.1.066`. Se o diretório em
`/root/supabase/docker/volumes/db/data` foi inicializado por uma versão maior
anterior (15, 16), o Postgres 17 **se recusa a subir**:

```
FATAL: database files are incompatible with server
The data directory was initialized by PostgreSQL version 15, which is not
compatible with this version 17.
```

Confirmar sem subir nada:

```bash
cat /root/supabase/docker/volumes/db/data/PG_VERSION
```

Se imprimir algo diferente de `17`, é esta a causa. As saídas são: voltar a
imagem para a versão que corresponde ao `PG_VERSION` (caminho rápido, sem risco
de perda), ou fazer `pg_upgrade`/dump-restore para migrar de verdade.

> Não redeploye o stack antes de checar isso. Um `docker stack deploy` com o
> `db` em loop não conserta nada e ainda troca a versão do PostgREST — ver (4).

### 2. Postgres de pé, mas recusando conexões

Se o container está estável, o banco pode estar sem slots ou sem disco.

```bash
# disco cheio deixa o Postgres somente-leitura ou impede o arranque
df -h /root

# conexões esgotadas
docker exec $(docker ps -qf name=supabase_db) \
  psql -U postgres -c "SELECT count(*), setting AS maximo
                       FROM pg_stat_activity, pg_settings
                       WHERE name='max_connections' GROUP BY setting;"
```

Se `count` estiver colado no `max_connections`, algum cliente está vazando
conexões — o `supavisor` em crash loop (ver 3) é um suspeito, porque cada
reinício abre pool novo.

### 3. Banco `_supabase` inexistente

`analytics` e `supavisor` apontam para o banco `_supabase`:

- `analytics`: `POSTGRES_BACKEND_URL=...@db:5432/_supabase`
- `supavisor`: `DATABASE_URL=ecto://...@db:5432/_supabase`

Esse banco é criado por `_supabase.sql`, montado em
`/docker-entrypoint-initdb.d/migrations/97-_supabase.sql`. **Scripts de init só
rodam quando o diretório de dados está vazio.** Se o volume veio de uma
instalação anterior, o banco nunca foi criado e os dois serviços ficam em loop.

```bash
docker exec $(docker ps -qf name=supabase_db) psql -U postgres -lqt | cut -d'|' -f1
```

Se `_supabase` não aparecer, crie-o e aplique o script à mão.

### 4. `log_min_messages=fatal` está escondendo o diagnóstico

No `command` do `db`:

```yaml
- '-c'
- log_min_messages=fatal
```

Isso silencia tudo abaixo de FATAL — inclusive os `ERROR` e `WARNING` que
explicariam uma recusa de conexão. Enquanto estiver depurando, troque para
`warning` e redeploye só esse serviço.

---

## Problemas encontrados na config, independentes da queda

Nenhum destes derruba o banco, mas todos vão gerar sintoma mais cedo ou mais
tarde:

- **`postgrest/postgrest:latest`** — tag flutuante. Todo redeploy pode trazer
  uma versão maior nova, com mudanças incompatíveis, sem que nada no stack
  mude. O compose oficial do Supabase fixa a versão; faça o mesmo. Vale também
  para `supabase/studio:latest`.

- **`LOGFATURE_FLAG_OVERRIDE=multibackend=true`** (serviço `analytics`) — a
  variável correta é `LOGFLARE_FEATURE_FLAG_OVERRIDE`. Do jeito que está, a
  flag é ignorada silenciosamente.

- **`PGRST_DB_USE_LEGACY_GUCS="false"`** — as aspas viram parte do valor na
  sintaxe de lista do compose. O PostgREST recebe `"false"`, não `false`.
  Remova as aspas. O mesmo vale para `ENABLE_IMAGE_TRANSFORMATION="true"`,
  `IMGPROXY_USE_ETAG="true"` e `VERIFY_JWT="false"`.

- **Sem `healthcheck` no `db`** — em Swarm, os outros serviços sobem sem
  esperar o banco. Não é a causa aqui (a falha persiste por horas, não
  segundos), mas torna cada redeploy mais barulhento do que precisa.

---

## Depois que o banco voltar

1. Aplicar as migrations do projeto — a branch `feature/migrations-no-arranque`
   faz isso sozinha no arranque do container, desde que `DATABASE_URL` esteja
   definida na stack da API no Portainer.
2. Rodar o smoke test da API.

## Rotação de credenciais

As credenciais deste stack foram expostas em conversa. Vale rotacionar:
`JWT_SECRET` / `AUTH_JWT_SECRET` (invalida `SUPABASE_ANON_KEY` e
`SUPABASE_SERVICE_KEY`, que precisam ser regeradas junto), `POSTGRES_PASSWORD`,
`DASHBOARD_PASSWORD`, `SECRET_KEY_BASE`, `VAULT_ENC_KEY`, `LOGFLARE_API_KEY` e
as chaves S3 do MinIO. Ao trocar a senha do Postgres, lembre que os roles já
existem no volume: `ALTER ROLE ... WITH PASSWORD ...` para cada um
(`authenticator`, `supabase_auth_admin`, `supabase_storage_admin`,
`supabase_admin`), porque `roles.sql` não roda de novo.
