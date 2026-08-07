# Checklist — Por que o `create_release.yml` não está rodando

Diagnóstico do run que falhou: [#31126464025](https://github.com/Pesdrinho/oral_question_generation/actions/runs/31126464025)
(06/08/2026, `workflow_dispatch`, falhou após 15m01s).

**Anotação do GitHub:**

> The job was not acquired by Runner of type hosted even after multiple attempts

Isso **não é erro do YAML nem do Dockerfile**. O job foi enfileirado corretamente,
mas o GitHub nunca alocou uma máquina para executá-lo. O workflow ficou 15 minutos
esperando e expirou. Nenhum step chegou a rodar (por isso `--log-failed` volta vazio).

---

## 1. Causa mais provável: cota / faturamento do Actions

O repositório é **privado**, então cada minuto de execução é debitado da cota do
GitHub Actions (2.000 min/mês no plano Free). Quando a cota acaba ou o
*spending limit* é atingido, os jobs entram na fila e morrem exatamente com essa
mensagem.

- [ ] Abrir https://github.com/settings/billing/summary → seção **Actions**.
      Os minutos do ciclo atual já foram consumidos?
- [ ] Abrir https://github.com/settings/billing/spending_limit.
      O limite está em `$0` (padrão)? Se sim, ao estourar a cota gratuita tudo para.
- [ ] Verificar se há método de pagamento válido / cobrança recusada.
- [ ] Se a cota estourou: aumentar o spending limit, esperar a renovação do ciclo,
      ou tornar o repositório público (minutos ilimitados em repos públicos).

> Reforço da hipótese: os runs anteriores consumiram muito tempo —
> 18m47s (05/03) e 14m43s (28/02) para um build Docker. Rodando a cada push em
> `main`, a cota some rápido.

## 2. Se o faturamento estiver OK

- [ ] Conferir https://www.githubstatus.com/history — havia incidente de
      *Actions / Hosted Runners* em 06/08/2026 por volta de 18:52 UTC?
- [ ] Reexecutar o run e ver se agora pega runner:
      `gh run rerun 31126464025`
- [ ] Ou disparar manualmente: `gh workflow run create_release.yml --ref main`
- [ ] Acompanhar: `gh run watch`

## 3. Depois que o runner subir — o que checar em seguida

Estes itens ainda não foram testados, porque nenhum step executou. Valem como
verificação da próxima rodada:

- [ ] **`DOCKERHUB_TOKEN`** — criado em 17/06/2025. Personal Access Tokens do
      Docker Hub expiram. Se o step *Login to Docker Hub* falhar com 401,
      gerar um novo em https://app.docker.com/settings/personal-access-tokens
      e atualizar: `gh secret set DOCKERHUB_TOKEN`
- [ ] **`DOCKERHUB_USERNAME`** — precisa bater com o namespace da imagem
      (`prfernandes/oral-question-generation`, linha 27 do workflow).
- [ ] **`PORTAINER_STACK_WEBHOOK_URL`** — o webhook do Portainer ainda existe?
      Webhooks são invalidados se a stack for recriada. O step falha o workflow
      (`exit 1`) se o retorno não for 200/202/204.
- [ ] **VPS acessível** — o `curl` para o Portainer sai do runner do GitHub;
      a URL precisa estar exposta publicamente.
- [ ] **Build da imagem** — validar localmente antes de gastar minutos:
      `docker build -t test .`

## 4. Recomendações para não repetir

- [ ] **Adicionar timeout ao job** para não queimar 15 min esperando runner:
      `timeout-minutes: 30` no nível do job.
- [ ] **Restringir os gatilhos** — hoje roda em *todo* push para `main`.
      Considerar rodar só em tags (`on: push: tags: ['v*']`) ou adicionar
      `paths-ignore` para docs, economizando cota.
- [ ] **Remover `packages: write`** — a permissão é para o GHCR, mas o push é
      para o Docker Hub. Não quebra nada, só é ruído.
- [ ] **Secrets ausentes não falham cedo** — se `DOCKERHUB_TOKEN` estiver vazio,
      o erro só aparece no step de login. Um step inicial de validação ajuda.

---

## Comandos úteis

```bash
gh run list --limit 10                 # últimos runs
gh run view <ID>                       # resumo + anotações
gh run view <ID> --log-failed          # logs dos steps que falharam
gh run rerun <ID>                      # reexecutar
gh workflow run create_release.yml --ref main   # disparo manual
gh secret list                         # secrets configurados (sem valores)
```
