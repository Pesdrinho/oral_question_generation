# Decisão: qual modelo gera a questão

Registro da tentativa de trocar o modelo de geração por um mais capaz, do que a
medição mostrou e do que ficou decidido.

**Data:** 10/08/2026 · **Status:** troca bloqueada, modelo mantido em
`google/gemini-2.5-flash`

---

## O que se queria

Usar um modelo mais forte nas etapas de raciocínio jurídico — elaborar a questão
a partir da evidência recuperada, redigir o padrão de resposta e escrever os
critérios de avaliação — mantendo o modelo rápido no que é mecânico.

O custo não era obstáculo: sobre o volume de testes planejado para os 60 dias
(50 gerações orais, 100 subjetivas, 150 correções), a troca custaria cerca de
US$ 30 a mais no total.

## O que a medição mostrou

Cinco execuções reais do fluxo completo, com pesquisa em fonte oficial ligada e
as ferramentas em uso:

| Modelo | Sucesso | Falha observada |
|---|---|---|
| `anthropic/claude-sonnet-5` | **0/1** | HTTP 400 na segunda volta do laço do agente |
| `google/gemini-3.1-pro-preview` | **1/3** | Resposta vazia intermitente (200 OK, conteúdo em branco) |
| `google/gemini-2.5-flash` *(atual)* | ok | — |

Nenhuma das duas falhas é de qualidade do modelo. As duas são de **integração
com o laço de agente do CrewAI**.

### Falha 1 — Anthropic, determinística

```
messages.1: role 'system' must precede an 'assistant' message or end the array
```

O CrewAI detecta modelo Anthropic pelo identificador e insere um
`{"role": "user", "content": "."}` no início da lista de mensagens, porque a API
nativa da Anthropic exige que a conversa comece em `user`. Só que a rota do
OpenRouter expõe a Anthropic por uma interface compatível com a da OpenAI, que
aceita `system` na primeira posição e converte sozinha. O conserto do CrewAI
produz `[user, system, ...]` — e aí a Anthropic recusa.

Isso foi contornado (`config.usa_system_prompt` desliga o prompt de sistema para
modelos Anthropic). O contorno funcionou, e revelou a falha seguinte:

```
This model does not support assistant message prefill.
The conversation must end with a user message.
```

Quando o agente usa uma ferramenta, o CrewAI devolve o resultado como mensagem
`assistant` e chama o modelo de novo, pedindo que ele continue a própria fala.
Os modelos Anthropic atuais recusam esse formato. Como as ferramentas de
pesquisa são obrigatórias neste fluxo, **toda geração passa por esse ponto**.

Não há contorno razoável: seria preciso reescrever o laço de execução do agente,
que é código de terceiro.

### Falha 2 — Gemini 3.1 Pro, intermitente

Duas de três execuções morreram com:

```
Invalid response from LLM call - None or empty.
```

A chamada volta 200, sem conteúdo. Isolado, o modelo responde normalmente — foi
testado em três configurações, inclusive com as palavras de parada que o CrewAI
usa e com a conversa terminando em mensagem `assistant`. A falha só aparece
dentro do laço completo, com o contexto grande (bundle de ~4.000 palavras) e o
histórico de ferramentas acumulado.

**Por que isso é fatal:** a elaboração da questão é etapa essencial e não admite
substituto — deliberadamente, para não produzir conteúdo sem lastro. Uma
resposta vazia derruba a geração inteira. Um terço de aproveitamento não vai
para produção.

## Decisão

**Manter `google/gemini-2.5-flash` na geração.** A troca de modelo fica suspensa
até que o fluxo saia do laço ReAct do CrewAI.

O que **fica** desta investigação, porque tem valor próprio:

1. Os apelidos `DEFAULT_*_LLM` passaram a ser efetivamente lidos. Antes, as
   crews e o gerador de critérios fixavam o modelo direto no código e a
   configuração central não tinha efeito nenhum — trocar de modelo exigia editar
   quatro arquivos, e foi por isso que a troca nunca havia sido testada.
2. `config.usa_system_prompt` documenta e resolve a incompatibilidade Anthropic,
   caso ela volte a importar.
3. A tabela de custo por token do `observability.py` foi corrigida: usava apenas
   o preço de entrada e subestimava toda etapa em cerca de metade.

## Consequência para as questões subjetivas

O serviço de discursivas roda em LangGraph, que **monta a própria lista de
mensagens** — não há laço ReAct de terceiro no caminho. Nenhuma das duas falhas
acima se aplica lá.

Isso muda a ordem recomendada: a medição de qualidade entre modelos, prevista
para a fase 1, é mais barata e mais conclusiva de se fazer **no serviço de
subjetivas**, onde a troca de modelo é uma linha de configuração e não esbarra
no agente. E reforça que sair do CrewAI, no serviço oral, deixou de ser questão
de gosto arquitetural: é o que destrava a escolha de modelo.

---

## Anexo — o que as execuções bem-sucedidas revelaram

Duas gerações completas, mesma disciplina (Direito Constitucional):

| | Gemini 3.1 Pro | Gemini 2.5 Flash |
|---|---|---|
| Tempo | 134 s | 48 s |
| Padrão de resposta | 933 palavras | 1.048 palavras |
| Score de qualidade *(modo observação)* | 75 | 68 |
| Citações sem lastro | 1 de 4 | 0 de 1 |
| Gates bloqueantes reprovados | `unsupported_legal_citation` | nenhum |

O modelo mais forte escreveu uma questão visivelmente mais rica — caso concreto
melhor construído, resposta com estrutura argumentativa mais densa, quatro
citações contra uma. E foi justamente por citar mais que reprovou um gate. Não
há amostra suficiente aqui para concluir nada sobre qualidade; serve para
mostrar que a medição vale a pena quando for possível fazê-la.

### O achado que importa mais que o modelo

Nas duas execuções, o campo `fontes_jurisprudenciais_usadas` voltou **vazio**.

A pesquisa em fonte oficial funcionou: trouxe 4 e 3 acórdãos respectivamente,
com número de processo, órgão, relator e URL. A conferência de legislação também
funcionou de ponta a ponta — os arts. 23, 61 e 18 da Constituição foram
verificados sozinhos, com situação de vigência apurada e texto consolidado
obtido.

Mas **nenhum dos acórdãos recuperados entrou na questão**. O motivo está no
desenho: a consulta de jurisprudência é formulada antes de a questão existir, e
a Question Crew escolhe o tema depois, a partir do que a base vetorial devolve.
São duas escolhas de assunto independentes. Numa das execuções a consulta foi
sobre coisa julgada e inconstitucionalidade superveniente, e a questão saiu
sobre iniciativa parlamentar em proteção animal.

O resultado é que o investimento em fonte oficial está sendo pago e não está
chegando ao texto gerado. **Corrigir isso vale mais do que qualquer troca de
modelo**, e o conserto é de ordem, não de tecnologia: a consulta precisa ser
formulada depois de o tema estar decidido, ou o tema precisa ser derivado do
material recuperado.

> **Corrigido em 10/08/2026.** O documento-âncora passou a ser entregue à
> Question Crew, que constrói a questão sobre ele em vez de escolher o tema na
> base vetorial. Em cinco execuções de validação, a jurisprudência recuperada
> foi usada em quatro — contra zero antes.

### Um falso positivo a corrigir

A única citação reprovada como "sem lastro" foi `Informativo nº 1155`. O
documento recuperado que a sustenta registra a mesma referência como
`Info 1155`. O validador compara por texto e não reconhece a variante — reprova
citação legítima. Vale normalizar as formas antes de o gate deixar o modo de
observação.

> **Corrigido em 10/08/2026.** A normalização passou a expandir abreviações e a
> ignorar acento e marcador de número, e a jurisprudência recuperada passou a
> contar como lastro. Nas cinco execuções de validação, uma única citação ficou
> sem lastro — e é caso legítimo: um artigo de código citado pelo nome, que o
> cliente do Senado não resolve.

---

## Atualização de 01/12/2026: troca destravada

**Status:** troca feita. B e C em `openai/gpt-5.4-mini`, D em
`anthropic/claude-haiku-5.5`, A em `openai/gpt-6-luna`.

**O gatilho.** O `google/gemini-2.5-flash` saiu do OpenRouter ("no provider
serves this model anymore"), então toda geração passou a falhar. A tentativa de
ir para o `gemini-3.8-flash` mantendo o CrewAI quebrou na primeira volta:

```
This Gemini model does not support assistant prefill: the last message must be
a user or tool message, not an assistant message.
```

É a mesma falha que a Anthropic dava em agosto, agora em toda a linha Gemini
3.x (3.5-flash-lite, 3.6, 3.7 e 3.8 testados, todos com 400). Ficar no CrewAI
significava ficar só com os modelos que ainda aceitam esse formato.

**O que mudou.** Como esta decisão já previa, o fluxo saiu do laço ReAct. As
etapas B e C agora rodam em `crews/agente_tool_calling.py`: tool calling nativo
da API (`assistant` com `tool_calls`, depois mensagens `tool`), com as mesmas
quatro ferramentas, os mesmos limites de chamada e os mesmos prompts YAML. A
memória do CrewAI saiu junto, porque o material-âncora já entra inteiro no
prompt.

**O juiz** foi de OpenAI/DeepSeek para Gemini (`gemini-3.8-flash`) com DeepSeek
(`deepseek-v4.1-flash`) de adjudicador, porque o gerador agora é OpenAI.

**Validação.** Duas gerações completas, Direito Constitucional (59 s) e Direito
Civil (40 s), terminaram com sucesso: ferramentas chamadas pelo laço nativo
(RAG, legislação e jurisprudência), 2 perguntas, padrão de resposta de
~1.200 palavras e 2 quesitos específicos. O Supabase estava fora do ar nesse dia
(503 "name resolution failed", inclusive em `select` direto), então o RAG
voltou vazio e as duas questões saíram com veredicto "inaceitável" por falta de
âncora. É falha do serviço, não da troca, e fica pendente uma nova rodada com o
Supabase de volta para avaliar a qualidade.
