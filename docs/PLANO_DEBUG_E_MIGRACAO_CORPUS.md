# Plano de debug e de migração do corpus histórico para o Supabase de produção

Data: 02/12/2026. Base: `develop @ e279255`.

O arquivo tem duas partes, que rodam nesta ordem:

1. **Debug** do Supabase de produção e do pipeline. A migração depende de um
   banco saudável, e a busca vetorial está quebrada hoje.
2. **Migração** do corpus histórico (`questoes_homolog`), do Postgres local para
   o Supabase de produção.

Convenções:

- Bloco marcado **[VPS]** roda via SSH na VPS. **[local]** roda na sua máquina,
  na raiz do repositório, com o `.venv` ativo. **[SQL]** é para colar no SQL
  Editor do Supabase Studio, ou rodar com `psql`.
- `<STACK>` é o nome da stack do Supabase no Swarm (a doc da stack usa
  `supabase`, o que dá serviços `supabase_db`, `supabase_kong`, `supabase_rest`…).
  Confirme com `docker stack ls`.
- Nenhum comando aqui imprime segredo. Não cole senha, chave ou DSN em chat,
  issue ou log.

---

# Parte 1 — Plano de debug

## 1.0 O que já foi medido (02/12/2026, de fora, só leitura)

| Sonda | Resultado | O que significa |
|---|---|---|
| `GET /auth/v1/health` | 200 | GoTrue vivo |
| `GET /auth/v1/admin/users` | 200 | **o Postgres responde** (GoTrue consulta o banco) |
| `GET /pg/` (pg-meta) | 200 | Postgres acessível pelo pg-meta |
| `GET /rest/v1/` | **503 `name resolution failed`** | o Kong não resolve o nome do serviço PostgREST |
| `GET /storage/v1/status` | **503 `name resolution failed`** | idem para o Storage |

Conclusão: **o banco está de pé**. O defeito está entre o Kong e os serviços
`rest` e `storage`: ou eles não estão rodando, ou o Kong aponta para um nome que
não existe na rede. É diferente do incidente de 07/08 (`docs/DIAGNOSTICO_SUPABASE_VPS.md`),
em que o próprio `db` estava fora.

Efeito no oral: `supabase_rag` falha em toda geração (`name resolution failed`).
A geração segue, mas sem a base vetorial `documents`. Com o PostgREST fora, o
`ReferenceQuestionRepository` e o runner de migrations pela RPC `exec_sql` também
não funcionam. O runner por `DATABASE_URL` funciona.

## 1.1 Estado dos serviços [VPS]

```bash
docker stack ls
docker service ls --format 'table {{.Name}}\t{{.Replicas}}\t{{.Image}}' | grep -i -E 'supabase|kong|rest|storage|db'
```

Para cada serviço que não estiver `1/1`:

```bash
docker service ps <STACK>_rest --no-trunc | head -8
docker service logs <STACK>_rest --tail 80
docker service ps <STACK>_storage --no-trunc | head -8
docker service logs <STACK>_storage --tail 80
```

| O que aparecer | Causa provável | Vá para |
|---|---|---|
| `rest` em `0/1` ou reiniciando | PostgREST não sobe | 1.2 |
| `rest` em `1/1`, mas o Kong dá `name resolution failed` | nome ou rede errados no Kong | 1.3 |
| `storage` em `0/1` | Storage depende do `rest` ou do `db` | 1.2, depois 1.3 |

## 1.2 PostgREST não sobe [VPS]

```bash
docker service logs <STACK>_rest --tail 120 2>&1 | grep -i -E 'error|fatal|connection|schema|jwt|role' | tail -20
```

| Mensagem | Correção |
|---|---|
| `password authentication failed for user "authenticator"` | a senha do papel `authenticator` não bate com `POSTGRES_PASSWORD` da stack. Redefina no banco (bloco abaixo) e faça redeploy do serviço |
| `could not translate host name "db"` | o PostgREST está numa rede sem o `db`. Conferir `networks:` do serviço na stack |
| `PGRST002` / `Could not query the database for the schema cache` | o PostgREST conecta, mas não lê o catálogo. Conferir `PGRST_DB_SCHEMAS` e o papel `authenticator` |
| imagem nova depois de redeploy (`postgrest/postgrest:latest`) | fixe a tag que funcionava (achado do diagnóstico de 07/08, item 4) |

Redefinir a senha do `authenticator` [SQL, como `postgres`]:

```sql
ALTER ROLE authenticator WITH PASSWORD '<mesma senha de POSTGRES_PASSWORD da stack>';
```

Depois:

```bash
docker service update --force <STACK>_rest
```

## 1.3 Kong não resolve o nome [VPS]

O Kong roteia `/rest/v1/` para um host definido no `kong.yml` (no compose oficial,
`http://rest:3000/`). No Swarm, o nome curto `rest` só resolve se o Kong e o
PostgREST estiverem **na mesma rede overlay** e o serviço se chamar `rest` nela.

```bash
KONG=$(docker ps -q -f name=<STACK>_kong | head -1)

# para onde o Kong manda /rest/v1/ e /storage/v1/
docker exec $KONG sh -c 'grep -n -A3 "rest-v1\|storage-v1" /home/kong/kong.yml /var/lib/kong/kong.yml 2>/dev/null | grep -i url'

# o nome resolve de dentro do Kong?
docker exec $KONG sh -c 'getent hosts rest; getent hosts storage; getent hosts <STACK>_rest; getent hosts <STACK>_storage'

# redes de cada serviço
for s in kong rest storage db; do
  echo "== $s"; docker service inspect <STACK>_$s --format '{{range .Spec.TaskTemplate.Networks}}{{.Target}} {{end}}'
done
```

| Resultado | Correção |
|---|---|
| `getent hosts rest` vazio, `<STACK>_rest` resolve | o `kong.yml` usa o nome curto, mas o serviço só é visível pelo nome completo. Ajuste a URL para `http://<STACK>_rest:3000/` (e o Storage para `http://<STACK>_storage:5000/`) ou ponha os dois na mesma rede com alias `rest` |
| nenhum resolve | o `rest` não está rodando (1.2) ou está em outra rede: adicione a rede do Kong ao serviço `rest` |
| resolve, mas continua 503 | Kong com cache de DNS antigo: `docker service update --force <STACK>_kong` |

## 1.4 Critério de "Supabase saudável" [local]

```bash
python scripts/diagnosticar_supabase.py
```

E, sem expor chave:

```bash
python - <<'EOF'
import os, httpx
from dotenv import load_dotenv; load_dotenv(".env")
url, k = os.environ["SUPABASE_URL"].rstrip("/"), os.environ["SUPABASE_SERVICE_KEY"]
h = {"apikey": k, "Authorization": f"Bearer {k}"}
for c in ("/auth/v1/health", "/rest/v1/", "/storage/v1/status"):
    print(c, httpx.get(url + c, headers=h, timeout=15).status_code)
EOF
```

Esperado: `200`, `200` (ou `404` com corpo JSON do PostgREST, que também prova
que ele responde), `200`.

## 1.5 Debug do pipeline do oral [local]

Rode depois que o 1.4 passar.

### a) Testes e configuração

```bash
git checkout develop && git pull
pytest -q                                  # esperado: 839 passed
ruff check src tests
curl -s https://oral-question-generation.joaomarcelooliveira.com.br/config | python -m json.tool | head -60
```

No `/config`, confira `EXORDIAL_API_KEY.configurada`,
`JURISPRUDENCIA_FONTE_PRINCIPAL` e `SUPABASE_SERVICE_KEY.configurada`.

> O `/config` da produção reflete `main`. Até o PR #6 (`develop` → `main`) ser
> mesclado, as variáveis da Exordial não aparecem lá.

### b) Busca vetorial isolada (RAG `documents`)

```bash
python scripts/test_rag.py
```

Se ainda falhar com `name resolution failed`, o defeito continua no Kong (1.3).
Se falhar com `PGRST202` (função não encontrada), falta a RPC `match_legal_documents`.

### c) Passo 2 isolado, com relatório por fonte

```bash
JURISPRUDENCIA_FONTE_PRINCIPAL=exordial JURISPRUDENCIA_FONTE_RESERVA=jurisprudencias_ai \
python - <<'EOF'
from dotenv import load_dotenv; load_dotenv(".env")
from src.oral_question_generation.context_preparer import GenerationContextPreparer
ctx = GenerationContextPreparer().prepare(
    "Direito Administrativo",
    research_query="improbidade administrativa dolo específico Lei 14.230",
)
print("ready:", ctx.readiness.ready, ctx.readiness.reasons)
for t in ctx.tool_results:
    jf = t.filters.get("jurisprudencia_fonte") or {}
    print(f"{t.tool:46s} {t.status:7s} aceitos={t.accepted_count}",
          jf.get("fonte_que_respondeu", ""), jf.get("exordial_orcamento", ""), t.error or "")
print("âncora:", ctx.bundle.anchor.evidence_id if ctx.bundle else None)
EOF
```

Custa até 3 créditos da Exordial. O que olhar, em ordem:

| Linha | Esperado | Se não |
|---|---|---|
| `supabase_rag` | `ok` ou `empty` | `failed` → volte ao 1.3 |
| `Exordial` | `ok`, orçamento `usadas ≤ 3` | `failed` com `credencial` → chave; `sem_saldo` → recarregar; `limite_taxa` → aguardar |
| `jurisprudence_subject_coherence` | `ok` | `empty` → julgado fora do tema; trocar a consulta |
| `senado_planalto_legislation_from_judgments` | `ok` quando a ementa cita norma | `failed` → Senado/Planalto fora ou artigo não localizado (motivo em `rejected_items`) |
| `ready` | `True` | ler `readiness.reasons` |

### d) Geração ponta a ponta pela API, reaproveitando o contexto

```bash
BASE=https://oral-question-generation.joaomarcelooliveira.com.br
CID=$(curl -s -X POST $BASE/contexts -H 'Content-Type: application/json' \
  -d '{"disciplina":"Direito Constitucional","tema":"\"controle de constitucionalidade\" omissão legislativa mandado de injunção"}' \
  | python -c 'import json,sys; print(json.load(sys.stdin)["context_id"])')
curl -s -X POST $BASE/gerar-questao -H 'Content-Type: application/json' \
  -d "{\"disciplina\":\"Direito Constitucional\",\"context_id\":\"$CID\"}" \
  | python -c 'import json,sys; d=json.load(sys.stdin); a=d["questao"]["auditoria_qualidade"]; print(d["status"], a.get("veredicto"), a.get("motivos_veredicto"), (a.get("citacoes") or {}).get("verificadas"))'
```

> Na stack de produção `.contexts` não tem volume (achado do diagrama de
> sistema): o `context_id` vale até o próximo redeploy.

Referência local de 02/12/2026: veredicto `apta`, score 98, 4/4 citações
verificadas, 0 extrapolações.

### e) Sintomas e onde olhar

| Sintoma | Onde | Causa usual |
|---|---|---|
| `veredicto: inaceitavel` com "zero consultas RAG" | `execution_flags` | RAG fora (1.3) e contexto sem âncora |
| muitas "extrapolações de escopo" | `auditoria_qualidade.escopo_documental.issues` | âncora curta; verificar se os complementares entraram no bundle |
| âncora virou lei, não julgado | `generation_context.anchor.source_type` | norma vinda do RAG ainda pode ancorar (regra antiga); as citadas pelo julgado não |
| `Exordial` sempre `skipped` | `tool_results` | `EXORDIAL_API_KEY` ausente no container (`/config`) |
| jurisprudencias.ai `HTTP 429` | log da pesquisa | cota diária de 5 buscas; use a Exordial como principal |

---

# Parte 2 — Migração do corpus histórico para o Supabase de produção

## 2.0 O que será migrado

Base local (container `oqg-homolog-pg`, Postgres 16.16, pgvector 0.8.7, banco
`homolog`), schema `questoes_homolog`:

| Item | Valor em 02/12/2026 |
|---|---|
| Questões | 92 (todas elegíveis) |
| Vetores | 173 (`text-embedding-3-small`, 1536 dimensões), em 2 versões |
| Versões | `hv-20261202-1` (aposentada, 87 itens) e `hv-20261202-2` (**ativa**, 86 itens) |
| Espelho | em `reference_answer_keys`, nunca exposto pelo contrato de leitura |

**Ponto de decisão antes de começar:** o plano original pedia homologação num
Supabase separado, ou na mesma instância com isolamento de schema e papéis. Este
plano faz a segunda opção: schema privado `questoes_homolog` dentro do Supabase
de produção, sem expor no Data API, com papéis próprios. A produção do oral
**não lê** esse schema enquanto `REFERENCIA_HISTORICA_HABILITADA=false` (o padrão).

## 2.1 Pré-requisitos

1. Parte 1 concluída: `db` respondendo (pode ser com o PostgREST ainda fora; a
   migração usa conexão direta).
2. **Código do corpus em `develop`.** A branch
   `feature/referencias-historicas-homolog` (commits `ce5ea76`, `3c80169`,
   `899c8d3` e `ddb7dd8`, a correção do pgvector em `extensions`) ainda está só
   local e **conflita em 4 arquivos de documentação**
   com o `develop` atual (`docs/PLANO_TRANSICAO_QUESTOES_HISTORICAS.md` e os
   três diagramas). O código não conflita. Rebase e PR antes de migrar:

   ```bash
   git checkout feature/referencias-historicas-homolog
   git rebase develop          # resolver os 4 conflitos de docs
   pytest -q
   git push -u origin feature/referencias-historicas-homolog
   gh pr create --base develop --title "Add historical question corpus ingestion and opt-in reference selection"
   ```

3. **Checksum da migration divergente.** A migration aplicada no banco local tem
   checksum `39749e18a3fdf98d`; a do commit tem `022edd751ae33f64` (o arquivo
   mudou depois de aplicado, na revisão de segurança). Em produção a aplicação
   será nova, então não há conflito. Só não use o banco local como fonte do
   DDL: o DDL vem sempre do arquivo do repositório.

4. **pgvector no schema `extensions`.** No Supabase a extensão fica em
   `extensions`, não em `public`. Testado em 02/12/2026 num Postgres que
   simula isso:
   - **Migration:** a coluna da tabela de vetores usa o tipo `vector` sem
     schema, então o runner precisa de `extensions` no `search_path`. Sem ele, a
     migration falha com `type "vector" does not exist`. O 2.4 exporta
     `PGOPTIONS`.
   - **Leitura e escrita:** o commit `ddb7dd8` faz o repositório do corpus
     conectar já com `search_path=public,extensions` (sobrescrevível por
     `HISTORICAL_CORPUS_SEARCH_PATH`). Antes dele, a busca vetorial falhava com
     o mesmo erro mesmo com `options=` na URL, porque o código substituía o
     `options` da URL.

## 2.2 Conexão com o Postgres de produção [VPS → local]

A porta 5432 do Supabase normalmente não fica exposta à internet. A forma mais
segura é um túnel SSH, que não abre porta nenhuma:

[VPS] descobrir o IP do container do banco na rede do Swarm:

```bash
DB_IP=$(docker inspect $(docker ps -q -f name=<STACK>_db | head -1) \
  --format '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' | awk '{print $1}')
echo $DB_IP
```

[local] Num terminal separado, deixe o túnel aberto:

```bash
ssh -N -L 55440:<DB_IP>:5432 <usuario>@<ip-da-vps>
```

A partir daqui, o banco de produção está em `127.0.0.1:55440`.

## 2.3 Credencial de migração

No seu terminal, **sem gravar em arquivo versionado**:

```bash
# superusuário do Supabase (o mesmo do secret DATABASE_URL da stack)
export PROD_ADMIN_URL='postgresql://postgres:<SENHA>@127.0.0.1:55440/postgres'
```

Os usuários de ingestão e de leitura são criados no 2.5.

## 2.4 Aplicar o schema no Supabase de produção [local]

```bash
git checkout develop && git pull         # com o PR do corpus já mesclado
export PGOPTIONS='-c search_path=public,extensions'

# 1) dry-run: mostra o SQL sem executar
HOMOLOG_DATABASE_URL="$PROD_ADMIN_URL" python db/homolog/migrate_homolog.py up --dry-run | head -40

# 2) aplicar
HOMOLOG_DATABASE_URL="$PROD_ADMIN_URL" python db/homolog/migrate_homolog.py up
HOMOLOG_DATABASE_URL="$PROD_ADMIN_URL" python db/homolog/migrate_homolog.py status
```

Esperado: `0001 aplicada sim corpus_historico_homolog`.

Conferir [SQL]:

```sql
SELECT n.nspname AS schema_da_extensao, e.extversion
FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace
WHERE e.extname = 'vector';                       -- esperado: extensions

SELECT p.proname, pg_get_function_identity_arguments(p.oid)
FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname = 'questoes_homolog' ORDER BY 1;   -- 5 funções

-- nada exposto a anon/authenticated
SELECT grantee, privilege_type FROM information_schema.role_table_grants
WHERE table_schema = 'questoes_homolog' AND grantee IN ('anon','authenticated','PUBLIC');
-- esperado: 0 linhas
```

**Não** adicione `questoes_homolog` a "Exposed schemas" no Studio (Settings → API).

Reverter, se precisar:

```bash
HOMOLOG_DATABASE_URL="$PROD_ADMIN_URL" python db/homolog/migrate_homolog.py down 1
```

## 2.5 Usuários de ingestão e de leitura [SQL, como `postgres`]

Gere duas senhas fortes e guarde no seu gerenciador de senhas.

```sql
CREATE ROLE oqg_corpus_ingestao LOGIN PASSWORD '<senha-ingestao>';
GRANT questoes_homolog_ingestao TO oqg_corpus_ingestao;

CREATE ROLE oqg_corpus_leitura LOGIN PASSWORD '<senha-leitura>';
GRANT questoes_homolog_leitura TO oqg_corpus_leitura;

-- a função vetorial e a coluna usam o tipo do pgvector
GRANT USAGE ON SCHEMA extensions TO questoes_homolog_leitura, questoes_homolog_ingestao;
```

```bash
export PROD_INGEST_URL='postgresql://oqg_corpus_ingestao:<senha-ingestao>@127.0.0.1:55440/postgres'
export PROD_READ_URL='postgresql://oqg_corpus_leitura:<senha-leitura>@127.0.0.1:55440/postgres'
```

## 2.6 Carregar o corpus: duas opções

### Opção A — recarregar a partir do manifesto aprovado (recomendada)

Usa o mesmo caminho validado localmente: idempotente, guarda proveniência e
reaproveita a lógica de versão. Os embeddings são recalculados no OpenRouter
(86 chamadas de `text-embedding-3-small`, custo irrisório, cerca de 1 minuto).
Os arquivos ficam em `data/corpus/intermediario/lote-compilado/`, fora do git.

```bash
HOMOLOG_INGEST_DATABASE_URL="$PROD_INGEST_URL" python scripts/import_reference_questions.py --apply \
  --manifest data/corpus/intermediario/lote-compilado/manifesto.json \
  --corpus-version hv-20261202-2 --embeddings
```

Esperado: `recebidas: 86, inseridas: 86, embeddings_calculados: 86, sem_embedding: 0`
e a versão **inativa**. Se cair no meio, rode o mesmo comando de novo: ele
retoma sem duplicar.

### Opção B — copiar do Postgres local, sem recalcular embeddings

Copia exatamente o que foi verificado localmente, inclusive a versão aposentada
`hv-20261202-1` (para manter o rollback). Não chama o OpenRouter.

```bash
# 1) dump só dos dados do schema (o DDL já veio da migration)
docker exec oqg-homolog-pg pg_dump -U postgres -d homolog \
  --data-only --schema=questoes_homolog --no-owner --no-privileges \
  > /tmp/corpus_dados.sql
grep -c '^COPY' /tmp/corpus_dados.sql

# 2) restaurar em produção, numa transação, com o pgvector em extensions
PGOPTIONS='-c search_path=public,extensions' \
  psql "$PROD_ADMIN_URL" -v ON_ERROR_STOP=1 --single-transaction -f /tmp/corpus_dados.sql

# 3) apagar o dump local: ele contém o espelho das provas
rm -f /tmp/corpus_dados.sql
```

> O `pg_dump` roda dentro do container local, então você não precisa de
> `pg_dump` 16 instalado. Para o passo 2 é preciso `psql` na máquina:
> `brew install libpq` e use `$(brew --prefix libpq)/bin/psql`.

A tabela de controle `questoes_homolog_schema_migrations` fica em `public`, fora
do schema copiado: o controle de migrations de produção é o que o 2.4 gravou.

## 2.7 Verificação antes de ativar

Contagem [SQL]:

```sql
SELECT corpus_version, status, item_count FROM questoes_homolog.corpus_versions ORDER BY 1;
SELECT count(*), count(*) FILTER (WHERE eligible) FROM questoes_homolog.reference_questions;
SELECT corpus_version, count(*), min(dimensions), max(dimensions)
FROM questoes_homolog.reference_question_vectors GROUP BY 1;
```

Esperado na opção A: `hv-20261202-2 | loading | 86`, `86 | 86`, 86 vetores de 1536.
Na opção B: as duas versões (`retired` 87 e `active` 86), `92 | 92`, 173 vetores.

Autobusca e permissões pelo papel de **leitura** [local]:

```bash
PROD_READ_URL="$PROD_READ_URL" python - <<'EOF'
import os
from dotenv import load_dotenv; load_dotenv(".env")
from src.oral_question_generation.models.historical_reference import ReferenceSearchRequest
from src.oral_question_generation.repositories.historical_corpus_repository import HistoricalCorpusReader
from src.oral_question_generation.utils.embeddings import MODELO_EMBEDDING, gerar_embedding

dsn = os.environ["PROD_READ_URL"]
versao = "hv-20261202-2"
lex = HistoricalCorpusReader(dsn, corpus_version=versao)
vet = HistoricalCorpusReader(dsn, embedder=gerar_embedding, embedding_model=MODELO_EMBEDDING, corpus_version=versao)
for tema, disc in [("contratação direta emergencial prorrogação", "Direito Administrativo"),
                   ("COAF compartilhamento de dados", "Direito Financeiro"),
                   ("medida provisória art. 62", "Direito Constitucional")]:
    for nome, l, m in (("lexical", lex, "lexical"), ("vetorial", vet, "vector")):
        r = l.buscar(ReferenceSearchRequest(discipline=disc, modality="oral", theme=tema, method=m))
        print(f"{nome:8s} {tema[:34]:34s} {r.status:12s} {r.candidate_ids[:3]} {r.unavailable_reason or ''}")
print("lookup:", lex.obter("hq_f97315703c02e194c06d", discipline="Direito Administrativo").status)
EOF
```

Esperado: `ok` nas duas buscas para os três temas e `lookup: ok`.

| Saída | Causa |
|---|---|
| `permission_denied` | falta o `GRANT USAGE ON SCHEMA extensions` do 2.5 |
| `empty` com versão em `loading` | as funções só servem versões verificadas; ative (2.8) ou marque como `verified` antes |
| `not_provisioned` | a migration do 2.4 não foi aplicada nesse banco |

Isolamento [SQL, conectado como `oqg_corpus_leitura`]:

```sql
SELECT * FROM questoes_homolog.reference_answer_keys LIMIT 1;  -- esperado: permission denied
```

## 2.8 Ativar a versão [local]

Opção A (a versão está em `loading`):

```bash
HOMOLOG_INGEST_DATABASE_URL="$PROD_INGEST_URL" python scripts/import_reference_questions.py --apply \
  --manifest data/corpus/intermediario/lote-compilado/manifesto.json \
  --corpus-version hv-20261202-2 --embeddings --ativar
```

O comando é idempotente: não recalcula embeddings (`reaproveitados: 86`) e só
marca a versão como verificada e ativa. Rode a autobusca do 2.7 de novo.

Opção B: a versão `hv-20261202-2` já vem `active` do dump. Confirme com a
primeira consulta do 2.7.

## 2.9 Ligar o oral à base (configuração do container, sem mudar código)

O container da API está na mesma rede do Supabase, então usa o nome do serviço,
não o túnel.

1. No Portainer, crie o secret `HISTORICAL_CORPUS_READ_DATABASE_URL`:

   ```
   postgresql://oqg_corpus_leitura:<senha-leitura>@<STACK>_db:5432/postgres
   ```

   O `search_path` com `extensions` vem do código (`ddb7dd8`); não precisa ir
   na URL.

2. Na stack do oral, adicione o secret ao serviço e as variáveis:

   ```yaml
   environment:
     - REFERENCIA_HISTORICA_HABILITADA=true
     - REFERENCIA_HISTORICA_MODO_PADRAO=legacy     # quem não pedir, segue igual
     - HISTORICAL_CORPUS_VERSION=hv-20261202-2     # fixa a versão lida
   secrets:
     - HISTORICAL_CORPUS_READ_DATABASE_URL
   ```

   > `REFERENCIA_HISTORICA_MODO_PADRAO=legacy` mantém todas as gerações atuais
   > iguais. O modo novo só roda quando o pedido manda `modo_referencia` ou
   > `reference_id`: é a ativação controlada que o plano pede.

3. Redeploy da stack e conferência:

   ```bash
   curl -s $BASE/config | python -m json.tool | grep -A2 -E 'HISTORICAL|REFERENCIA'
   curl -s -X POST $BASE/contexts -H 'Content-Type: application/json' \
     -d '{"disciplina":"Direito Administrativo","modo_referencia":"manual","reference_id":"hq_f97315703c02e194c06d"}' \
     | python -c 'import json,sys; d=json.load(sys.stdin); print(d.get("ready"), (d.get("historical_reference") or {}).get("reference_id"))'
   ```

   Esperado: `True hq_f97315703c02e194c06d`. Um ID inexistente deve devolver `422`.

## 2.10 Rollback

| Situação | Ação |
|---|---|
| geração com referência dando problema | `REFERENCIA_HISTORICA_HABILITADA=false` e redeploy: volta ao comportamento atual sem tocar no banco |
| versão nova ruim | `HISTORICAL_CORPUS_VERSION=hv-20261202-1` (só existe na opção B) ou reative a anterior com o escritor |
| desfazer tudo no banco | `HOMOLOG_DATABASE_URL="$PROD_ADMIN_URL" python db/homolog/migrate_homolog.py down 1` (apaga o schema `questoes_homolog` e os papéis de grupo; não toca em `public`) |

Depois do `down`, remova também os usuários de login [SQL]:

```sql
DROP ROLE IF EXISTS oqg_corpus_leitura;
DROP ROLE IF EXISTS oqg_corpus_ingestao;
```

## 2.11 Limpeza local (depois de validar em produção)

```bash
docker rm -f oqg-homolog-pg oqg-test-pg     # contêm o texto das provas
```

`data/corpus/bruto/` e `data/corpus/intermediario/` continuam no `.gitignore`;
mantenha-os enquanto o manifesto puder ser reaplicado.

---

## 2.12 O que já foi ensaiado (02/12/2026)

Num Postgres 16 descartável com o pgvector em `extensions` e os papéis `anon` e
`authenticated` criados, simulando o Supabase:

| Passo | Resultado |
|---|---|
| 2.4 migration sem `PGOPTIONS` | falha: `type "vector" does not exist` |
| 2.4 migration com `PGOPTIONS` | aplicada; `down` e `up` de novo, limpos |
| 2.5 papéis e `GRANT USAGE ON SCHEMA extensions` | ok |
| 2.6 opção B (dump de 7 tabelas, restauração numa transação) | 2 versões, 173 vetores |
| 2.6 opção A com o papel de ingestão | 86 recebidas, 86 embeddings reaproveitados, versão inativa |
| 2.7 buscas pelo papel de leitura | lexical e vetorial `ok` em 3 temas (lexical vazia num deles, vetorial cobriu); lookup `ok` |
| 2.7 isolamento | leitura recebe `permission denied` no espelho |

O túnel SSH, o Kong e o Postgres 17 do Supabase real não foram testados.

## Ordem resumida

1. Parte 1, 1.1 a 1.4: Kong e PostgREST de volta (o RAG `documents` volta junto).
2. Parte 1, 1.5: pipeline validado em produção com a Exordial.
3. 2.1: PR do corpus em `develop` (rebase com 4 conflitos de docs).
4. 2.2 a 2.5: túnel, schema, usuários.
5. 2.6 (A ou B), 2.7, 2.8: carga, verificação, ativação.
6. 2.9: oral lendo o corpus, com o modo padrão ainda `legacy`.
