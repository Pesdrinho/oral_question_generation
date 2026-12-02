# Transferência para questões subjetivas — visão geral

Relatório do que foi construído no `oral_question_generation` entre julho e
agosto de 2026, escrito para ser usado como contexto de implementação no
`subjective_question_generation`.

Os dois serviços resolvem o mesmo problema — gerar questão jurídica com padrão
de resposta e quesitos de avaliação — mas com stacks diferentes: **CrewAI Flow**
no oral, **LangGraph StateGraph** no subjetivo. Este relatório separa o que é
*decisão de arquitetura* (transferível na íntegra) do que é *acoplamento ao
CrewAI* (precisa ser reescrito).

## Índice

| Documento | Conteúdo |
|---|---|
| [01-fontes-juridicas.md](01-fontes-juridicas.md) | Contratos reais das APIs: jurisprudencias.ai, Senado Dados Abertos, Planalto, STJ. Armadilhas medidas em produção. |
| [02-contrato-de-evidencia.md](02-contrato-de-evidencia.md) | `EvidenceItem` / `EvidenceBundle`, política de âncora, orquestrador de pesquisa. |
| [03-integracao-langgraph.md](03-integracao-langgraph.md) | Plano de implementação concreto no repo subjetivo: novos nós, campos de estado, prompts, async. |
| [04-validacao-e-auditoria.md](04-validacao-e-auditoria.md) | Verificação determinística de citações, gate de norma revogada, log de pesquisa, JSON auditável. |
| [05-agente-avaliador.md](05-agente-avaliador.md) | O corretor da resposta do aluno (o que hoje está em n8n), desenhado como serviço. |
| [06-projecao-de-custos.md](06-projecao-de-custos.md) | Créditos de token para os 60 dias, com margem de segurança e modelos melhores que os atuais. |
| [07-contexto-transparente-e-aderencia.md](07-contexto-transparente-e-aderencia.md) | Delta final validado em produção/local: contexto pré-geração, tags não confiáveis, aderência material de julgados e critérios de aceite. |

---

## O problema que motivou tudo

O sistema oral gerava questões que *pareciam* corretas e citavam acórdãos,
súmulas e artigos que **não existiam**. A base vetorial própria (chunks de
relatórios de extração, mediana de ~85 palavras por chunk) não sustentava um
padrão de resposta de 600–800 palavras, então o modelo completava a lacuna com
conhecimento pré-treinado — e conhecimento pré-treinado sobre número de
processo é, invariavelmente, invenção.

O mesmo problema existe hoje no serviço subjetivo, e de forma mais aguda: em
`flow/etapas/gerar_resposta.py` há um guardrail que, ao detectar resposta
evasiva, **reinjeta o prompt pedindo explicitamente que o modelo ignore a base
e use o próprio conhecimento**:

```python
# gerar_resposta.py, linha ~154
"NÃO se limite à base de conhecimento - utilize seu conhecimento jurídico para:
 1. Citar os artigos relevantes do Código Civil, Constituição ou legislação..."
```

Isso resolve o sintoma (resposta curta e evasiva) criando a doença (citação sem
lastro). A resposta certa não é pedir ao modelo que invente melhor: é **dar a
ele material real para citar**. É o que as três integrações abaixo fazem.

---

## O que foi construído, em quatro camadas

### 1. Fontes jurídicas oficiais (o que enriquece o contexto)

Cinco clientes HTTP assíncronos, cada um com retry, circuit breaker e cache em
disco, herdando de uma base comum (`research/sources/base.py`):

| Fonte | O que entrega | Autoridade | Autenticação |
|---|---|---|---|
| **jurisprudencias.ai** | Busca de acórdãos por **texto livre** em 16 tribunais (STF, STJ, TST, TRFs, TJs) | `secondary` | Bearer token, cota diária apertada |
| **Senado Dados Abertos** | Identidade da norma + **status de vigência por dispositivo** (grafo de alterações e revogações) | `official_metadata` | Nenhuma |
| **Planalto** | **Texto consolidado** do artigo (redação vigente) | fonte do texto | Nenhuma (exige User-Agent de navegador) |
| **STJ Dados Abertos** | Espelhos de acórdão (ementa + decisão), dumps mensais CKAN | `official_primary` | Nenhuma |
| **DataJud (CNJ)** | Só metadado processual — nunca fundamento | `official_metadata` | API key |

As duas que o cliente pediu para replicar são as **duas primeiras**, e elas se
compõem: o Senado responde *"este artigo ainda vale?"* e o Planalto responde
*"qual é o texto dele hoje?"*. Nenhuma das duas sozinha basta — o Senado **não
serve texto normativo** (738 KB de resposta para a Lei 8.112 sem um caractere
de texto de lei) e o Planalto **não diz o que foi revogado**.

### 2. Contrato de evidência (o que impede a promoção indevida)

Três estados que antes se confundiam viraram tipos distintos:

- **descoberta** — sabemos que o documento existe (um snippet, um título);
- **recuperação** — temos o texto e o seu hash;
- **verificação** — conferimos que o texto corresponde àquele processo/norma.

Um `EvidenceBundle` inválido é irrepresentável: os invariantes rodam no
`model_validator` do Pydantic, não em quem consome. Snippet de busca nunca vira
fonte verificada; metadado processual nunca vira fundamento jurídico.

O bundle é **congelado antes da geração**, e a questão deriva dele. Antes, a
âncora era escolhida *depois*, pelo top-1 de similaridade do que o agente por
acaso tivesse buscado.

> "A questão deriva do bundle" é a promessa da arquitetura. Ela só passou a ser
> verdade em 10/08/2026, quando a âncora começou a ser **injetada no prompt**
> como o tema da questão. Congelar não basta; ver a lição 0 no fim deste
> documento.

### 3. Verificação determinística (o que não depende do modelo lembrar)

A regra é *"sempre que uma lei for citada, conferir a vigência"*. Em execução
real, o agente chamou a ferramenta numa geração e não chamou na seguinte. O
requisito, porém, é sobre **o texto produzido**, não sobre a disposição do
modelo. Então o gatilho passou a ser o próprio texto:

```python
verificar_citacoes_do_texto(self._texto_gerado())
```

Uma varredura por regex extrai toda norma citada no texto de apoio, nas
perguntas, no padrão de resposta e nos quesitos, e consulta Senado + Planalto
para cada uma. O resultado alimenta o gate de norma revogada e entra no JSON
final.

**Esta é a peça mais importante para o repo subjetivo**, porque o fluxo LangGraph
de lá não tem loop agêntico nenhum — é encadeamento de prompts. Não existe
"agente que decide chamar a ferramenta". Tudo tem que ser determinístico, o que
na prática é mais simples e mais confiável.

### 4. Auditoria (o que prova que a fonte foi usada)

Um log em árvore, uma linha por fonte, com status, contagem, latência e origem
(rede ou cache):

```
🔎 PESQUISA · Direito Administrativo · 'improbidade administrativa dolo'
   ✓ corpus vetorial ........ 3 trechos    12ms   cache
   ✓ STJ Dados Abertos ...... 2 acórdãos   1.8s   rede
   ✓ jurisprudencias.ai[stf]  1 acórdão    940ms  rede   cota 3/5
   ∅ Senado Legis ........... sem citação de norma na consulta
   ⊘ DataJud ................ sem chave, pulado
   └─ bundle-a3f9c1e20b44 · 6 itens · 1.412 palavras · lastro ok
```

Antes disso, o flow imprimia um resumo agregado que não distinguia *"a fonte
respondeu 4 normas em 400 ms"* de *"a fonte nem foi chamada"* — e o segundo
caso era o que estava acontecendo.

---

## Mapa de migração CrewAI → LangGraph

| Peça no oral | Acoplamento | O que fazer no subjetivo |
|---|---|---|
| `research/sources/*.py` | **Nenhum** — httpx puro | Copiar quase literal |
| `models/evidence.py` | **Nenhum** — Pydantic v2 | Copiar literal |
| `research/orchestrator.py` | **Nenhum** — asyncio puro | Copiar literal |
| `research/evidence_builder.py` | **Nenhum** | Copiar literal |
| `log_utils/research_logger.py` | **Nenhum** — stdlib | Copiar; trocar `logging` por `loguru` |
| `tools/legal_sources_tools.py` | **Alto** — `crewai.tools.BaseTool` | Reescrever: virar nós do grafo, não tools |
| `flow/questao_flow.py` (etapas de pesquisa) | **Alto** — `@start`/`@listen` | Reescrever como nós do `StateGraph` |
| `validation/publication_gate.py` | Médio — depende do `ContextoAvaliacao` | Portar só os gates de fonte/vigência |
| `utils/citation_validator.py` | **Nenhum** — regex + Pydantic | Copiar, adaptando ao `referencias_rag` de lá |

**A simplificação que a stack do subjetivo permite:** o oral precisa de um
`ThreadPoolExecutor` para rodar corrotina de dentro de um passo síncrono do
CrewAI Flow (`executar_async`). O LangGraph aceita nó `async` nativamente e o
grafo tem `ainvoke`. Todo esse hack desaparece — os clientes HTTP são `async`
e podem ser aguardados direto.

**A complicação que a stack do subjetivo acrescenta:** três tipos de questão
(`padrao`, `parecer`, `peca`, este último com 6 subtipos), cada um com prompts
próprios em `question_config/`. A consulta às fontes e a renderização do
material no prompt precisam variar por tipo — ver
[03-integracao-langgraph.md](03-integracao-langgraph.md).

---

## O que aprendemos e não deve ser repetido

0. **Guardar a evidência no estado não é integrá-la.** É o erro mais caro do
   projeto e o mais fácil de repetir. A âncora era escolhida antes da geração,
   congelada no bundle, auditada no JSON final — e **nunca chegava ao prompt**.
   O agente recebia só a disciplina e escolhia o tema por conta própria. Em duas
   execuções auditadas, `fontes_jurisprudenciais_usadas` voltou vazio: a
   pesquisa oficial era paga e ignorada. Corrigido em 10/08/2026; depois disso,
   quatro de cinco execuções usaram o julgado recuperado. Detalhe em
   [03 §4.1](03-integracao-langgraph.md).

1. **Fonte que falha não pode virar espaço em branco.** Quando a busca falha, o
   retorno para o modelo é uma instrução explícita ("não cite julgado sobre este
   ponto; não invente número de processo"), nunca uma string vazia. Vazio é lido
   como licença para completar de memória.

2. **Gate novo nasce em modo observação.** O gate de norma revogada calcula e
   registra, mas não bloqueia. Bloquear no primeiro dia, sem série histórica,
   arrisca reprovar em massa por erro de apuração — e ensina a equipe a ignorar
   o gate. O mesmo vale para o score de qualidade, que está em *shadow* desde
   que falhou a calibração.

3. **Cota de API é restrição de arquitetura, não detalhe operacional.** O plano
   gratuito da jurisprudencias.ai dá 5 buscas por dia, menos que um dia de
   trabalho. O cache com TTL de 12 h não é otimização: sem ele, a segunda
   geração do dia já falha.

4. **A API não faz o que a documentação sugere.** O Senado não tem busca por
   texto livre; o LexML responde com página anti-bot há meses (foi removido); a
   busca da jurisprudencias.ai é conjuntiva e devolve zero resultados para
   consulta em linguagem natural. Cada um desses fatos custou uma execução real
   para ser descoberto — todos estão documentados em
   [01-fontes-juridicas.md](01-fontes-juridicas.md) para não custar de novo.

5. **Falso positivo custa mais caro que falso negativo.** Um gate que reprova
   questão boa ensina a equipe a desligá-lo, e aí ele deixa de pegar o caso
   real. Três falsos positivos apareceram na primeira validação séria: uma
   citação rejeitada por escrever `Informativo nº 1155` onde a fonte diz `Info
   1155`; a palavra "procuradoria" tratada como regime jurídico; e o texto de
   apoio bloqueado por inventar o caso, que é a tarefa dele. Ver
   [04](04-validacao-e-auditoria.md).

6. **Toda melhoria de lastro cria um vazamento novo.** Dar o acórdão ao gerador
   fez o enunciado citar tribunal, tese e "repercussão geral" — entregando a
   resposta. O gate de spoiler, que passava, passou a reprovar tudo. Melhorar a
   fundamentação e proteger o enunciado são trabalhos distintos, e o segundo
   precisa entrar junto com o primeiro.

7. **Meça antes, meça depois, com as mesmas quatro linhas.** O valor de tudo
   isto só ficou visível porque havia número de partida. Ver
   [04 §5](04-validacao-e-auditoria.md).

8. **Tag é pista, não prova.** Um chunk cujo título era “Constituição Federal —
   art. 5º, VI” chegou com `tipo=jurisprudencia`. A identidade explícita do
   documento precisa prevalecer sobre metadados conflitantes. Para aderência à
   matéria, compare título e conteúdo recuperado; nunca aprove um julgado apenas
   porque `disciplina` ou `tipo` dizem que ele pertence ao assunto.

9. **Um trecho longo ainda é um trecho.** `summary` e `excerpt` da
   jurisprudencias.ai não viram `content_verified` por ultrapassarem um limite
   de palavras. Grave `content_scope=summary_or_excerpt` e limite a promoção a
   `identity_verified`.

10. **Decisão que cita um tema não é necessariamente o processo paradigma.**
    A Rcl 81.227 recuperada em teste reproduzia a tese do Tema 1.069, mas o
    leading case oficial é o RE 1.212.272. O contexto agora inclui essa ressalva
    antes da geração.

11. **O contexto precisa ser inspecionável antes de gastar tokens.** A API deve
    expor preparação e consulta do contexto, com IDs aceitos/rejeitados, motivos,
    latências, âncora e readiness. A geração recebe `context_id` e não pode
    pesquisar de novo ou trocar silenciosamente o material.

12. **Conectivo não é spoiler.** “Portanto” e “conforme” isoladamente são prosa,
    não resposta jurídica. O bloqueio deve exigir qualificação, dispositivo,
    precedente ou solução concreta. O mesmo cuidado vale para escopo: nomes de
    tribunal presentes nos metadados verificáveis também compõem o lastro.
