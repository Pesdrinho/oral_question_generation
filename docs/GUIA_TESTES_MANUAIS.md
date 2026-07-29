# Guia de testes manuais do pipeline

Roteiro para você validar o sistema à mão. Cada teste diz **o que rodar**, **o
que esperar** e **o que fazer se der errado**.

Não precisa saber o código. Precisa de um terminal aberto na pasta do projeto.

---

## Antes de começar

```bash
cd ~/Documents/GitHub/oral_question_generation
```

Todos os comandos abaixo partem daí. Onde aparecer `python`, use `.venv/bin/python`
se o ambiente virtual não estiver ativado.

### Teste 0 — o ambiente está de pé?

```bash
.venv/bin/python -m pytest -q
```

**Esperado:** `600 passed` e nenhuma falha.

**Se falhar:** anote quais testes quebraram e pare por aqui. Nada abaixo é
confiável com a suíte vermelha.

---

## Parte 1 — Geração básica

### Teste 1.1 — Gerar uma questão

```bash
.venv/bin/python -m oral_question_generation.run
```

Demora entre 40 e 90 segundos. É normal ver muito log.

**Esperado:**
- termina sem traceback;
- aparece uma linha `📊 Score NN/100 (apta|revisar|inaceitavel)`;
- um arquivo novo aparece em `outputs/`.

**Confira o arquivo gerado:**

```bash
ls -t outputs/*.json | head -1
```

### Teste 1.2 — Ler a questão em formato humano

```bash
.venv/bin/python scripts/questao_to_md.py $(ls -t outputs/*.json | head -1)
```

Ele **grava um arquivo `.md`** ao lado do JSON e imprime o caminho. Abra esse
arquivo para ler:

```bash
open $(ls -t outputs/*.md | head -1)     # macOS
```

**Esperado:** um texto legível com enunciado, duas perguntas, padrão de
resposta e quesitos.

**O que avaliar como jurista** — é aqui que sua leitura vale mais que qualquer
teste automático:

| Pergunte-se | Se a resposta for "não" |
|---|---|
| O enunciado se sustenta sozinho, sem revelar a resposta? | Anote como *spoiler* |
| As perguntas são respondíveis com o que está no enunciado? | Anote como *escopo* |
| A segunda pergunta trata do mesmo assunto que a primeira? | Anote como *desvio* |
| As citações (artigos, súmulas, REsp) existem de verdade? | **Anote como alucinação — é o mais grave** |
| Os quesitos correspondem ao que foi perguntado? | Anote como *quesito solto* |

Guarde essas anotações. Elas são o insumo da calibração (Parte 5).

---

## Parte 2 — O sistema mente quando não sabe?

Esta é a parte mais importante. O sistema **nunca** pode inventar uma fonte.

### Teste 2.1 — Busca web sem chave de API

```bash
env -u SERPER_API_KEY .venv/bin/python -c "
import sys; sys.path.insert(0,'.')
import os; os.environ.pop('SERPER_API_KEY', None)
from src.oral_question_generation.tools.web_search_tool import WebSearchTool
print(WebSearchTool()._run(query='responsabilidade civil do Estado'))
" 2>/dev/null | tail -12
```

**Esperado:** um bloco começando com `BUSCA WEB INDISPONÍVEL`, dizendo para não
inventar nada.

**Errado seria:** qualquer texto que pareça um resultado de busca — nomes de
tribunais, URLs, ementas.

### Teste 2.2 — A função que fabricava conteúdo não existe mais

```bash
grep -rn "_generate_simulated_response" src/
```

**Esperado:** nenhuma linha. A função que inventava "julgados" do STF e do STJ
foi removida.

> As palavras "simulado" e "simulação" ainda aparecem no código, mas apenas em
> dois lugares legítimos: comentários explicando a remoção, e a lista de termos
> que o *detector* procura para bloquear conteúdo fabricado. Encontrar essas
> ocorrências é esperado.

### Teste 2.3 — Falha de etapa essencial não vira questão

```bash
.venv/bin/python -m pytest tests/test_fail_closed.py -q
```

**Esperado:** `23 passed`.

Estes testes verificam que, quando a busca falha ou uma crew quebra, o sistema
**para** em vez de completar com texto inventado.

---

## Parte 3 — A API

### Teste 3.1 — Subir a API

Em um terminal separado:

```bash
PYTHONPATH=src .venv/bin/python -m uvicorn oral_question_generation.api:app --port 8000
```

Deixe rodando. Os testes abaixo usam outro terminal.

### Teste 3.2 — Saúde e disciplinas

```bash
curl -s localhost:8000/health | python -m json.tool
curl -s localhost:8000/disciplinas | python -m json.tool | head -8
```

**Esperado:** `"status": "healthy"` e 16 disciplinas.

### Teste 3.3 — A régua vigente

```bash
curl -s localhost:8000/quality/policy | python -m json.tool
```

**Esperado:** os pesos de cada dimensão, os limiares e as flags. Confira:

- `"calibrado": false` — correto por ora (ver Parte 5);
- `"USE_QUALITY_SCORING": "true"` — o score está sendo calculado;
- `"USE_EVIDENCE_PIPELINE": "false"` — pesquisa oficial desligada;
- `"USE_REGENERATION": "false"` — regeneração desligada.

### Teste 3.4 — Disciplina inválida é recusada

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST localhost:8000/gerar-questao \
  -H 'Content-Type: application/json' -d '{"disciplina":"Direito Espacial"}'
```

**Esperado:** `400`.

**Errado seria:** `200` com uma questão de outra matéria.

### Teste 3.5 — Avaliar uma questão já gerada, sem gerar outra

```bash
ARQ=$(ls -t outputs/*.json | head -1)
.venv/bin/python -c "
import json, sys
print(json.dumps({'questao': json.load(open('$ARQ'))}))
" > /tmp/payload.json

curl -s -X POST localhost:8000/questions/validate \
  -H 'Content-Type: application/json' -d @/tmp/payload.json | python -m json.tool | head -25
```

**Esperado:** `quality_score`, `veredicto_score`, `veredicto_vigente` e a lista
de dimensões.

**Repare:** `veredicto_score` e `veredicto_vigente` podem **discordar**. Isso é
esperado e é justamente o dado que a calibração precisa.

---

## Parte 4 — Pesquisa em fontes oficiais

### Teste 4.1 — Buscar um acórdão real no STJ

```bash
curl -s -X POST localhost:8000/research \
  -H 'Content-Type: application/json' \
  -d '{"consulta":"suspensão de segurança liminar interesse público","disciplina":"Direito Administrativo"}' \
  | python -m json.tool
```

Demora uns 20 segundos na primeira vez (baixa um arquivo do STJ; depois fica em
cache).

**Esperado:** um bundle com âncora real — número de processo, relator, órgão
julgador, data e URL oficial. Confira que `"autoridade": "official_primary"` e
`"verificacao": "content_verified"`.

**Confira também `fontes_com_falha`:** o LexML deve aparecer com uma mensagem
sobre verificação anti-bot. Isso é o comportamento correto — a fonte está
bloqueada e o sistema **diz que não sabe** em vez de inventar.

### Teste 4.2 — Consulta sem resultado

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST localhost:8000/research \
  -H 'Content-Type: application/json' \
  -d '{"consulta":"xyzzy qwerty asdfgh","disciplina":"Direito Civil"}'
```

**Esperado:** `422`. Quer dizer "o pedido é válido, mas não achei nada" — não é
erro do servidor, e não deve virar conteúdo inventado.

---

## Parte 5 — Calibração do score

### Teste 5.1 — Medir a separação

```bash
.venv/bin/python scripts/calibrar_score.py
```

**Esperado hoje:** `REPROVADO`, com AUC em torno de 0,28.

**Isso é um resultado conhecido, não uma falha do teste.** O score, do jeito
que está, mede o quanto a questão se parece com o que nós mesmos geramos — e
não a qualidade jurídica dela. As questões de prova real perdem porque:

- 65% delas fazem **uma** pergunta, e nosso contrato exige duas;
- elas são mais concisas que o tamanho que nossos prompts pedem;
- elas perguntam de forma oblíqua, enquanto as nossas ecoam o vocabulário do
  enunciado.

Enquanto isso não for corrigido, o score fica em **shadow mode**: é calculado e
registrado, mas **não decide** se uma questão pode ser usada. Quem decide são os
gates (fonte inventada, dado pessoal, duplicação) e você.

### Teste 5.2 — Comparar o score com o seu julgamento

Este é o teste mais valioso, e só você pode fazer.

1. Gere 5 questões (`Teste 1.1`, cinco vezes).
2. Leia cada uma pelo `questao_to_md.py` e dê a **sua** nota de 0 a 100.
3. Compare com o `quality_score` que aparece no JSON:

```bash
for f in $(ls -t outputs/*.json | head -5); do
  .venv/bin/python -c "
import json,sys
d=json.load(open('$f'))
aq=d.get('auditoria_qualidade') or {}
qr=aq.get('quality_report') or {}
print(f\"{d['disciplina'][:28]:30s} score={qr.get('quality_score')} veredicto={aq.get('veredicto')}\")
"
done
```

Anote onde o sistema e você discordam **muito** (mais de 25 pontos). Esses casos
são o material que resolve a calibração.

---

## Parte 6 — Deploy

### Teste 6.1 — Build da imagem

```bash
docker build -t oral-qg:teste .
```

**Esperado:** termina sem erro, em torno de 2 minutos.

### Teste 6.2 — Container sobe e fica saudável

```bash
docker run -d --name oral-qg-teste --env-file .env -p 8001:8000 oral-qg:teste
sleep 20
docker inspect --format '{{.State.Health.Status}}' oral-qg-teste
```

**Esperado:** `healthy`.

**Se aparecer `unhealthy`:** veja o log com `docker logs oral-qg-teste`.

### Teste 6.3 — Limpar

```bash
docker rm -f oral-qg-teste && docker rmi oral-qg:teste
```

---

## Parte 7 — Ligando o que está desligado

Três funcionalidades vêm desligadas de propósito. Ligue **uma de cada vez** e
compare — ligar duas juntas impede saber qual causou o quê.

### 7.1 — Pesquisa em fontes oficiais

```bash
USE_EVIDENCE_PIPELINE=true .venv/bin/python -m oral_question_generation.run
```

Passa a buscar acórdãos reais do STJ antes de gerar. Fica mais lento (uns 20s a
mais) e a âncora passa a ser um julgado de verdade, com URL oficial.

**O que observar:** as citações no padrão de resposta passam a corresponder ao
acórdão recuperado?

### 7.2 — Política de evidência estrita

```bash
USE_EVIDENCE_PIPELINE=true EVIDENCE_POLICY=strict .venv/bin/python -m oral_question_generation.run
```

Exige que a âncora seja fonte oficial verificada. Se nenhuma fonte oficial
responder, a geração falha — de propósito.

### 7.3 — Regeneração automática

```bash
USE_REGENERATION=true .venv/bin/python -m oral_question_generation.run
```

Refaz a questão até duas vezes se ela sair bloqueada. **Triplica o custo.**

---

## Ficha de anotação

Para cada questão que você revisar, registre:

```
Disciplina:
Data/hora:
Score do sistema:        ____ / 100
Veredicto do sistema:    apta | revisar | inaceitavel
Sua nota:                ____ / 100
Você usaria em prova?    sim | não | com ajustes

Problemas encontrados:
[ ] enunciado revela a resposta
[ ] pergunta não é respondível pelo enunciado
[ ] segunda pergunta muda de assunto
[ ] citação que não existe          <- mais grave
[ ] citação existe mas não vem da fonte usada
[ ] mistura julgados diferentes
[ ] quesito cobra o que não foi perguntado
[ ] dado pessoal não anonimizado
[ ] outro: ______________________

Observações:
```

Vinte fichas dessas resolvem a calibração da Parte 5.

---

## O que fazer quando algo falha

| Sintoma | Provável causa | O que fazer |
|---|---|---|
| `OPENROUTER_API_KEY não encontrada` | `.env` sem a chave | Confira o `.env` |
| Geração trava mais de 3 min | Modelo lento ou rede | Cancele e repita |
| `PGRST205` em algum comando | Tabela invisível ao papel da chave | `python scripts/diagnosticar_supabase.py` |
| Score sempre `inaceitavel` | Nenhuma consulta ao RAG | Veja `total_consultas_rag` no JSON |
| `/health` retorna `unhealthy` | Falha de import | `docker logs` ou rode a API local |
| Build Docker falha | Dependência nova | Confira se `requirements.txt` mudou |

Guarde sempre o arquivo em `outputs/` e o `debug_logs/run_*/` da execução que
deu problema — juntos, eles têm o passo a passo completo.
