# Por que as variáveis de ambiente somem a cada deploy

## Diagnóstico

Não é bug do Portainer nem do workflow. É o modelo declarativo do Swarm
funcionando como projetado.

Uma stack do Docker Swarm é uma **especificação declarativa**. Quando
`docker stack deploy` roda, ele reconcilia cada serviço para ficar exatamente
igual ao que o compose diz — nem mais, nem menos. Toda alteração feita fora do
compose (pela tela do serviço no Portainer, ou por `docker service update
--env-add`) não está na especificação, então a reconciliação **remove**.

O webhook do CI/CD é justamente o gatilho dessa reconciliação. O segredo no
workflow chama-se `PORTAINER_STACK_WEBHOOK_URL` — é o webhook de **stack**, que
redeploya a stack inteira a partir do compose que o Portainer tem guardado.

A distinção importa, porque os dois webhooks do Portainer têm efeitos opostos:

| Webhook | O que faz | Variáveis de ambiente |
|---|---|---|
| **de serviço** | `docker service update --image ...` | preservadas |
| **de stack** | redeploy a partir do compose guardado | **descartadas se não estiverem no compose** |

Por isso o problema acontece nas duas stacks e em todo deploy. As variáveis não
são "reiniciadas" — elas nunca fizeram parte da definição da stack. Cada deploy
apenas devolve o serviço ao que está escrito.

**Evidência:** o `/quality/policy` de produção responde agora com as quatro
flags exatamente nos defaults do código (`USE_QUALITY_SCORING=true`,
`USE_EVIDENCE_PIPELINE=false`, `USE_REGENERATION=false`,
`ANCHOR_SCOPE=documento`) — compatível com nenhuma variável opcional
configurada no serviço, que é o estado esperado depois de um redeploy.

---

## A regra que resolve

**O compose da stack no Portainer é o único lugar onde variável de ambiente
pode morar.** Nunca editar ambiente na tela do serviço depois — o que se ganha
ali dura até o próximo deploy.

Três níveis, por tipo de valor:

### 1. Configuração não sensível → direto no compose

Flags e ajustes vão literais em `environment:`. Ficam versionados junto da
stack e sobrevivem a tudo.

### 2. Segredos → variáveis de ambiente **da stack** no Portainer

No Portainer: Stacks → sua stack → campo *Environment variables*. Referencie no
compose com `${NOME}`. O Portainer guarda o valor junto da stack e faz a
substituição em todo redeploy, inclusive nos disparados por webhook. É a
correção pragmática e resolve o caso do jurisprudencias.ai.

### 3. Segredos, forma robusta → Portainer Secrets (Swarm secrets) ✅

**É o caminho recomendado, e a aplicação já o suporta.**

Secrets do Swarm chegam como **arquivo** em `/run/secrets/<nome>`, não como
variável de ambiente — e a aplicação lê configuração por `os.getenv` em cerca
de trinta pontos. A ponte é feita no arranque por
`config/secrets.py`: ele varre `/run/secrets`, injeta cada segredo em
`os.environ` e todos os `os.getenv` existentes passam a enxergá-lo. Nada mais
precisa mudar no código.

Detalhes que importam na prática:

- **Nome do secret** — pode ser `JURISPRUDENCIA_AI_API_KEY` ou
  `jurisprudencia_ai_api_key`. Minúsculas são promovidas automaticamente.
- **Quebra de linha** — a caixa de texto do Portainer costuma acrescentar `\n`
  ao final. O valor é `strip`ado na leitura, então um token com newline não
  falha mais na autenticação.
- **Precedência** — variável de ambiente **não-vazia** vence o secret. Vazio
  não vence: quando o compose referencia `${VAR}` e a stack não define `VAR`, o
  Docker injeta string vazia, e se isso contasse como definido o branco
  venceria o secret.
- **É preciso declarar o secret no serviço.** Criar na aba Secrets não basta —
  ele só aparece em `/run/secrets` se a stack o referenciar.

Fluxo completo:

1. Portainer → **Secrets** → *Add secret*, um por credencial.
2. Referenciar no compose, no serviço e no bloco `secrets:` de topo (ver a
   stack de exemplo adiante).
3. Conferir com `curl .../config` — cada chave reporta a origem, e
   `origem: "secret"` é a que sobrevive a redeploy.

---

## Inventário completo das variáveis

Levantado direto do código (`os.getenv`/`os.environ` em `src/`, `db/` e
`scripts/`), para que a correção não deixe nada de fora outra vez.

### Obrigatória

| Variável | Observação |
|---|---|
| `OPENROUTER_API_KEY` | acesso aos LLMs; sem ela nada gera |

### Banco e migrations

| Variável | Default | Observação |
|---|---|---|
| `SUPABASE_URL` | — | RAG vetorial |
| `SUPABASE_SERVICE_KEY` | — | RAG vetorial |
| `SUPABASE_STORAGE_BUCKET` | `documents` | opcional |
| `DATABASE_URL` | — | **novo** — conexão direta ao Postgres para as migrations no arranque |
| `MIGRATIONS_AUTO` | `true` | **novo** — aplica migrations ao subir |
| `MIGRATIONS_AGUARDAR` | `120` | **novo** — segundos de espera pelo banco |

### Fontes jurídicas

| Variável | Observação |
|---|---|
| `JURISPRUDENCIA_AI_API_KEY` | **a que sumiu.** Aceita também os aliases `JURISPRUDENCIAS_AI_API_KEY`, `JURISPRUDENCIAS_AI_TOKEN`, `JURISPRUDENCIA_AI_TOKEN` |
| `SERPER_API_KEY` | busca web; sem ela a fonte é pulada |
| `DATAJUD_API_KEY` | opcional; sem ela o DataJud é pulado sem ruído |

### Comportamento da geração

| Variável | Default |
|---|---|
| `USE_EVIDENCE_PIPELINE` | `true` no fluxo, `false` no relato da API (ver nota) |
| `USE_QUALITY_SCORING` | `true` |
| `USE_REGENERATION` | `false` |
| `USE_DOCUMENT_ANCHOR` | `true` |
| `ANCHOR_SCOPE` | `documento` |
| `EVIDENCE_POLICY` | `corpus_anchored` |
| `ALLOW_NON_JURISPRUDENTIAL_COMPLEMENT` | `false` |
| `RAG_MAX_RESULTS` | `1` |
| `MAX_QUESTOES_POR_RODADA` | `3` |

> Nota: `USE_EVIDENCE_PIPELINE` tem defaults divergentes — `true` em
> `questao_flow.py:958` e `false` em `api.py:652`. Enquanto não forem
> alinhados, **declare a variável explicitamente** para não depender de qual
> default vale.

### Estado em disco — exigem volume, ver abaixo

| Variável | Default | Consequência de ficar efêmero |
|---|---|---|
| `API_JOBS_DIR` | `.jobs` | histórico de jobs perdido a cada deploy |
| `RESEARCH_CACHE_DIR` | `.cache/research` | cache de pesquisa perdido a cada deploy |

---

## O problema irmão: os diretórios de estado também somem

Os dois defaults acima são **caminhos relativos dentro do container** (`/app/.jobs`
e `/app/.cache/research`). Sem volume, todo redeploy os apaga junto.

Isso tem duas consequências concretas:

1. **Os "durable jobs" não são duráveis.** O endpoint `/jobs/{id}` perde o
   histórico a cada deploy.

2. **O cache de pesquisa é destruído, e isso queima cota.** O cache do
   jurisprudencias.ai tem TTL de 12h por um motivo declarado no próprio código:
   o plano gratuito dá **5 buscas por dia**, e o comentário em
   `jurisprudencias_ai.py:54` diz que a cota diária "é menor que o número de
   gerações" de um dia de trabalho. Cada redeploy zera o cache e faz o sistema
   gastar a cota de novo do zero.

Ou seja: além da chave sumir, o mecanismo que protege a cota some junto.

---

## Stack de exemplo para a API

Ajuste nomes de stack, serviço e rede aos seus. O ponto é a estrutura: tudo
declarado, nada editado depois na tela do serviço.

```yaml
version: "3.8"

services:
  api:
    image: prfernandes/oral-question-generation:latest

    networks:
      - JoaoMarceloNet

    volumes:
      # Estado que precisa sobreviver a deploy. Sem isto, jobs e cache
      # de pesquisa são apagados a cada release — e a cota diária do
      # jurisprudencias.ai é gasta de novo do zero.
      - oqg_jobs:/app/.jobs
      - oqg_research_cache:/app/.cache/research

    # Credenciais entram por secret, não por `environment`. A aplicação lê
    # /run/secrets no arranque e injeta cada uma no ambiente.
    secrets:
      - OPENROUTER_API_KEY
      - SUPABASE_SERVICE_KEY
      - DATABASE_URL
      - SERPER_API_KEY
      - JURISPRUDENCIA_AI_API_KEY

    environment:
      # --- configuração: literal, versionada junto da stack ---
      - SUPABASE_URL=https://supabase.joaomarcelooliveira.com.br
      - MIGRATIONS_AUTO=true
      - MIGRATIONS_AGUARDAR=120
      - USE_EVIDENCE_PIPELINE=true
      - USE_QUALITY_SCORING=true
      - USE_REGENERATION=false
      - USE_DOCUMENT_ANCHOR=true
      - ANCHOR_SCOPE=documento
      - EVIDENCE_POLICY=corpus_anchored
      - RAG_MAX_RESULTS=1
      - MAX_QUESTOES_POR_RODADA=3
      - API_JOBS_DIR=/app/.jobs
      - RESEARCH_CACHE_DIR=/app/.cache/research

    deploy:
      mode: replicated
      replicas: 1
      placement:
        constraints:
          - node.role == manager
      labels:
        - traefik.enable=true
        - traefik.http.routers.oqg.rule=Host(`oral-question-generation.joaomarcelooliveira.com.br`)
        - traefik.http.services.oqg.loadbalancer.server.port=8000
        - traefik.http.routers.oqg.service=oqg
        - traefik.http.routers.oqg.entrypoints=websecure
        - traefik.http.routers.oqg.tls.certresolver=letsencryptresolver
        - traefik.http.routers.oqg.tls=true

volumes:
  oqg_jobs:
  oqg_research_cache:

# `external: true` = já criados na aba Secrets do Portainer. O nome aqui tem de
# ser idêntico ao de lá.
secrets:
  OPENROUTER_API_KEY:
    external: true
  SUPABASE_SERVICE_KEY:
    external: true
  DATABASE_URL:
    external: true
  SERPER_API_KEY:
    external: true
  JURISPRUDENCIA_AI_API_KEY:
    external: true

networks:
  JoaoMarceloNet:
    external: true
    name: JoaoMarceloNet
```

### Conteúdo do secret `DATABASE_URL`

```
postgresql://postgres:SENHA@supabase_db:5432/postgres
```

O host é o nome **completo** do serviço no Swarm — `<stack>_<serviço>`. A API
vive numa stack diferente da do Supabase, e só o nome curto (`db`) funciona de
forma garantida entre serviços da mesma stack. Confirme o nome real com:

```bash
docker service ls --format '{{.Name}}' | grep -i db
```

### Rotação: secrets do Swarm são imutáveis

Não dá para editar um secret em uso. O padrão é versionar o nome e manter
constante o nome do **arquivo** montado, com `source`/`target`:

```yaml
    secrets:
      - source: DATABASE_URL_v2   # o secret criado no Portainer
        target: DATABASE_URL      # o nome em /run/secrets, que o código lê
```

Assim a rotação é: criar `DATABASE_URL_v2`, trocar o `source`, redeployar. O
código não muda, porque ele lê pelo nome do arquivo.

---

## Como verificar depois de cada deploy

```bash
curl -s https://oral-question-generation.joaomarcelooliveira.com.br/config \
  | python3 -m json.tool
```

O endpoint `/config` reporta, para cada variável, **se está configurada e de
onde veio** — nunca o valor de um segredo. A leitura é direta:

| `origem` | Significado |
|---|---|
| `secret` | veio de `/run/secrets`. **Sobrevive a redeploy.** |
| `ambiente` | veio de variável do serviço. **Some no próximo redeploy de stack.** |
| `arquivo` | veio de `<NOME>_FILE` |
| `default` | ninguém definiu; vale o default do código |

O campo `segredos_ausentes` lista de uma vez o que não chegou. Se algo que
deveria ser secret aparecer como `ambiente`, está no lugar errado e vai sumir.

## Aplica-se também à stack do Supabase

O mesmo raciocínio vale lá: aquele compose já declara tudo em `environment:`,
o que é o padrão correto. O risco é a tentação de ajustar algo pela tela do
serviço durante a depuração — some no próximo deploy. Enquanto estiver
depurando o `db`, faça as mudanças no compose da stack, não no serviço.
