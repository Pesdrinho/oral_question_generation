# 06 — Projeção de custo de tokens para os 60 dias

Só créditos de LLM (OpenRouter). Não inclui embeddings, banco de dados, VPS,
busca web nem a assinatura do acervo de jurisprudência.

**Preços conferidos na API do OpenRouter em 10/08/2026** (`GET /api/v1/models`).
Preços de tabela por milhão de tokens, em dólares.

Volumes conforme a premissa registrada no
[cronograma](../CRONOGRAMA_AGOSTO.md): **50 gerações orais, 100 subjetivas e
150 correções**, distribuídas nas três fases.

---

## 1. Premissa de consumo por execução

Não há medição real: o campo `tokens_utilizados` do resultado final está `None`
em todas as saídas do repo, e a tabela de custo de `observability.py` está
desatualizada (lista o flash a $0,30 e nem separa entrada de saída).
**Instrumentar o consumo é o item zero** — o OpenRouter devolve `usage` em toda
resposta, é uma linha por chamada.

Até lá, a estimativa vem da estrutura do pipeline:

| Execução | Entrada | Saída | Composição |
|---|---:|---:|---|
| Geração oral | 55.000 | 6.500 | Mais cara das três: o laço do agente reenvia o contexto a cada turno |
| Geração subjetiva | 38.000 | 5.500 | 4 chamadas encadeadas, sem laço agêntico, cada uma carregando o julgado (~1.300 tok, já truncado) e os dispositivos consolidados (~2.000 tok) |
| Correção de uma resposta | 42.000 | 3.000 | ~9 chamadas (uma por critério) repetindo padrão de resposta e resposta do aluno, mais o feedback |

> **Trunque o julgado antes de injetá-lo.** Um acórdão do STJ com 2.102 palavras
> levou uma geração de 48 s para 291 s no serviço oral, porque o laço do agente
> reenvia o prompt a cada volta. Cortar em 1.000 palavras devolveu o tempo para
> ~60 s sem perder a controvérsia. Aqui o laço agêntico não existe, mas o mesmo
> bloco viaja em quatro prompts encadeados — o efeito é menor e continua real,
> tanto em tempo quanto em token de entrada.

---

## 2. Volume por fase

| Fase | Execuções | Tokens | Sugestão de repartição |
|---|---:|---:|---|
| **1 · Fontes reais nas orais** | 50 gerações orais | 3,1 M | Ponto de partida (8) · comparação entre modelos (12) · iteração (18) · validação com revisor (12) |
| **2 · Replicação nas subjetivas** | 100 gerações subjetivas | 4,4 M | Ponto de partida (12) · iteração (40) · comparação com/sem fonte (18) · cobertura das 3 modalidades (18) · homologação (12) |
| **3 · Correção e ciclo de feedback** | 150 correções | 6,8 M | Iteração (60) · comparação com o fluxo atual (30) · calibração com corretor humano (40) · homologação (20) |

**Total: 14,2 milhões de tokens** — 12,9 M de entrada, 1,3 M de saída.

---

## 3. Custo unitário por modelo

| Modelo | $/M entrada | $/M saída | Geração oral | Geração subjetiva | Correção |
|---|---:|---:|---:|---:|---:|
| `gemini-3-flash-preview` *(atual)* | 0,50 | 3,00 | $0,0470 | $0,0355 | $0,0300 |
| `gemini-3.6-flash` | 1,50 | 7,50 | $0,1313 | $0,0983 | $0,0855 |
| `gpt-5.1` | 1,25 | 10,00 | $0,1338 | $0,1025 | $0,0825 |
| `claude-sonnet-5` | 2,00 | 10,00 | $0,1750 | $0,1310 | $0,1140 |
| `gemini-3.1-pro-preview` | 2,00 | 12,00 | $0,1880 | $0,1420 | $0,1200 |
| `claude-opus-5` | 5,00 | 25,00 | $0,4375 | $0,3275 | $0,2850 |

Subir do flash atual para um modelo de fronteira multiplica o custo por 3 a 4;
ir até o topo, por 9.

---

## 4. Custo por fase

O cenário **misto** usa o modelo forte só nas etapas de juízo — padrão de
resposta, critérios de avaliação e correção por critério, ~65% dos tokens — e
mantém o modelo rápido nas etapas mecânicas (formular a consulta de busca,
redigir o texto de apoio, formatar). É onde a qualidade jurídica é decidida;
gastar modelo de fronteira para escrever uma consulta de cinco palavras não
compra nada.

| Cenário | Fase 1 | Fase 2 | Fase 3 | Total | **+40% margem** |
|---|---:|---:|---:|---:|---:|
| **A** · Só o modelo atual *(base)* | $2,35 | $3,55 | $4,50 | $10,40 | **$15** |
| **D** · Misto + `gpt-5.1` | $5,17 | $7,90 | $9,62 | $22,69 | **$32** |
| **B** · Misto + `claude-sonnet-5` *(referência)* | $6,51 | $9,76 | $12,69 | $28,96 | **$41** |
| **B′** · **Configuração aplicada** ← ver §4.1 | $8,72 | $13,04 | $17,10 | $38,86 | **$55** |
| **C** · Misto + `gemini-3.1-pro-preview` | $6,93 | $10,47 | $13,27 | $30,68 | **$43** |
| **F** · Misto + `claude-opus-5` *(teto)* | $15,04 | $22,53 | $29,36 | $66,93 | **$94** |

### 4.1 A troca está bloqueada no serviço oral — e isso muda o plano

A configuração foi aplicada e **revertida** em 10/08/2026, depois de cinco
execuções reais. Não por custo nem por qualidade: o laço ReAct do CrewAI não
sobrevive aos modelos mais novos.

| Modelo | Sucesso | Falha |
|---|---|---|
| `claude-sonnet-5` | 0/1 | A Anthropic recusa o resultado da ferramenta devolvido como mensagem `assistant` — que é como o CrewAI o envia |
| `gemini-3.1-pro-preview` | 1/3 | Resposta vazia intermitente no meio do laço |
| `gemini-2.5-flash` | ok | é o que segue em produção |

Registro completo em [`docs/DECISAO_MODELO_GERACAO.md`](../DECISAO_MODELO_GERACAO.md).

**A consequência para este documento é boa.** O serviço de subjetivas roda em
LangGraph, que monta a própria lista de mensagens: nenhuma das duas falhas se
aplica lá. A medição comparativa entre modelos, que eu havia previsto para a
fase 1, sai mais barata e mais conclusiva na **fase 2** — e é lá que a escolha
de modelo pode de fato ser exercida.

Enquanto isso, a fase 1 roda no modelo atual, o que reduz o custo dela de US$ 9
para cerca de US$ 2.

### Número para provisionar

> **US$ 60 para os 60 dias**, arredondado para cima com margem de 40%. O número
> cobre tanto o cenário em que a fase 2 adota o modelo forte quanto aquele em
> que tudo segue no modelo atual (US$ 15) — a diferença é pequena demais para
> justificar dois orçamentos.

Em reais, a ~R$ 5,50/US$: **≈ R$ 330**.

### A conclusão que este volume impõe

Com 300 execuções ao todo, **o custo de token não é uma variável de decisão**.
A diferença entre rodar tudo no modelo atual e a configuração aplicada é de
**US$ 40 em dois meses** — menos que uma hora de trabalho.

Isso inverte a pergunta certa: não é "podemos pagar o modelo melhor?", é "o
modelo melhor entrega questão melhor?". Provisione o cenário mais caro que faça
sentido técnico e decida por qualidade.

**O orçamento que aperta é o de execuções, não o de dólares.** Ver §7.

---

## 5. O que a margem de 40% cobre

1. **Retries.** O guardrail de resposta genérica regenera a resposta inteira; o
   laço de correção quando um dispositivo revogado é detectado regenera também.
   Cada retry custa uma chamada cheia.
2. **Contexto maior que o previsto.** Um artigo consolidado pode ter 6.000
   caracteres; a Constituição, mais. Se o texto de apoio de uma peça carregar
   quatro dispositivos, a entrada dobra.
3. **Reexecução de lote.** Toda mudança de instrução invalida a comparação
   anterior. É o risco real deste orçamento — não pelo dólar, mas porque cada
   reexecução consome execuções que não voltam.
4. **Erro da própria estimativa.** É a maior incerteza, justamente porque não há
   medição. Se o consumo real for 40% maior, o orçamento ainda fecha.

**A margem não cobre** troca de escopo (mais disciplinas, mais modalidades) nem
mudança de preço de tabela.

---

## 6. Alavancas — e quais deixaram de valer a pena

**Cache de fonte — a única que importa.** Não economiza token nenhum, mas
economiza a cota diária de consultas ao acervo de jurisprudência, que é o
recurso genuinamente escasso. Sem volume montado no container, cada redeploy
zera o cache. Ver [03-integracao-langgraph.md §8](03-integracao-langgraph.md).

**Cache de prompt — vale pela latência.** A correção repete o mesmo padrão de
resposta em ~9 chamadas seguidas; com cache, a parte repetida é cobrada uma vez.
Economia de até 60% no custo da correção, que aqui significa **US$ 8**.
Implemente porque correção abaixo de 30 s é critério de aceite, não pela conta.

**Execução em lote — não implemente.** Cortaria cerca de US$ 8 ao custo de um
caminho assíncrono separado. Fica registrada como opção se o volume de produção
crescer uma ordem de grandeza.

---

## 7. Recomendação

**Fase 1 (orais):** modelo atual, sem troca. Ver §4.1.

**Fase 2 (subjetivas):** rodar 4 questões nos três candidatos — o modelo rápido
atual, `gpt-5.1` e `claude-sonnet-5` — e comparar a qualidade jurídica. São 12
gerações e cerca de US$ 1,50, e ali a troca é uma linha de configuração.

Uma observação de método, que a medição de 10/08 deixou clara: **compare os dois
eixos, não só a qualidade**. O modelo mais forte escreveu uma questão
visivelmente mais rica — quatro citações contra uma, caso concreto melhor
construído — e falhou em dois terços das execuções. Uma tabela comparativa que
só registre a nota da melhor saída esconde exatamente o que decide a escolha.

Registre, por modelo: taxa de execução bem-sucedida, tempo, score, citações sem
lastro. Um modelo excelente que falha um terço das vezes não serve para uma
etapa que não admite substituto.

Modelo forte ajuda mais onde há **raciocínio jurídico encadeado** (padrão de
resposta, distinção de precedentes, rubrica de correção) e quase nada onde a
tarefa é **formatação ou reformulação**. Se a medição confirmar, o cenário misto
é o certo.

### O aperto que precisa ser dito

O orçamento de execuções é apertado o suficiente para mudar o método de teste:

| Fase | Restrição prática |
|---|---|
| 1 | 50 gerações para 16 disciplinas — cerca de 3 por disciplina, sem folga para repetir |
| 2 | 100 gerações para 3 modalidades, uma delas com 6 subtipos de peça. Uma varredura completa seria 60; cabem duas parciais |
| 3 | 150 correções, das quais 40 comprometidas com a calibração humana |

A consequência é que **a regressão passa a ser por amostragem**: três disciplinas
fixas representando famílias diferentes (constitucional, civil, processual) mais
uma sorteada por rodada. É defensável, mas é escolha — um defeito específico de
disciplina não amostrada só aparece em produção.

Se em algum momento fizer sentido ampliar a cobertura, o custo de dobrar todas
as execuções é de **US$ 29**. É a decisão mais barata do projeto.
