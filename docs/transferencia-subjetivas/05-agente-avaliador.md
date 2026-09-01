# 05 — Agente avaliador da resposta do aluno

Hoje em n8n. Este documento desenha a mesma solução como serviço, aproveitando o
que já existe no `subjective_question_generation`.

---

## 1. O que é, em uma frase

Dada uma questão já gerada (com padrão de resposta e quesitos de avaliação) e a
resposta escrita pelo aluno na plataforma, produzir **um conceito por quesito**
e um **feedback de desempenho** justificado.

É deliberadamente mais simples que a geração: não há pesquisa em fonte, não há
âncora, não há bundle. Todo o material de referência já veio pronto na questão.

---

## 2. Contrato

### Entrada

```jsonc
{
  "id_questao": "questao_padrao_a3f9c1e20b44_1754835600",
  "disciplina": "Direito Administrativo",
  "tipo_questao": "padrao",              // ou parecer, peca
  "tipo_peca": null,

  "texto_apoio": "...",
  "perguntas": ["...", "..."],
  "padrao_resposta": "...",              // a referência da correção

  "quesitos_fixos": [                    // rubrica formal, igual para toda questão do tipo
    {"nome": "respeito_margens", "conceito_0": "...", ..., "conceito_4": "..."}
  ],
  "quesitos_especificos": [              // rubrica de conteúdo, gerada com a questão
    {"nome": "...", "nao_aplica": "...", "conceito_0": "...", ..., "conceito_4": "..."}
  ],

  "resposta_aluno": "...",
  "metadados_resposta": {                // opcional, vindo do editor da plataforma
    "linhas_utilizadas": 28,
    "limite_linhas": 30,
    "tempo_gasto_segundos": 1840
  }
}
```

### Saída

```jsonc
{
  "id_avaliacao": "aval_...",
  "id_questao": "...",
  "nota_final": 6.5,
  "nota_maxima": 10.0,
  "quesitos": [
    {
      "nome": "identificacao_do_instituto",
      "tipo": "especifico",
      "conceito": 3,
      "descritor": "Identifica o instituto e o relaciona ao caso, com imprecisão pontual",
      "justificativa": "O candidato nomeia corretamente a improbidade e situa o art. 11, mas não distingue dolo específico de dolo genérico, exigido pelo padrão.",
      "trecho_resposta": "…a conduta configura ato de improbidade por violação de princípio…",
      "trecho_padrao": "…exige-se dolo específico após a Lei 14.230/2021…"
    }
  ],
  "feedback_geral": "...",
  "pontos_fortes": ["..."],
  "pontos_a_desenvolver": ["..."],
  "sinalizacoes": [
    {"codigo": "citacao_sem_lastro", "detalhe": "REsp 9.999.999 não localizado"}
  ],
  "metadados": {
    "modelo": "google/gemini-3-flash-preview",
    "versao_rubrica": "1.0",
    "tempo_execucao_segundos": 7.3,
    "modo": "shadow"
  }
}
```

O campo `trecho_resposta` / `trecho_padrao` é o que transforma nota em
aprendizado. Sem ele, o aluno recebe um número e uma frase genérica — que é
exatamente o que ele já recebe hoje de qualquer corretor automático.

---

## 3. Desenho do fluxo (LangGraph)

Um `StateGraph` próprio, no mesmo serviço, exposto em `POST /avaliar-resposta`.
Reaproveita `models/schemas.py`, `utils/llms.py` e o formatador.

```
carregar_avaliacao          valida entrada, casa quesitos com a questão
        ↓
analisar_forma              determinístico: linhas, parágrafos, estrutura
        ↓
segmentar_resposta          associa trechos da resposta a cada pergunta
        ↓
avaliar_quesitos_fixos      rubrica formal — parte determinístico, parte LLM
        ↓
avaliar_quesitos_especificos  LLM-judge, um quesito por chamada
        ↓
verificar_citacoes_aluno    reusa citation_validator + Senado/jurisprudencias.ai
        ↓
agregar_nota                determinístico: pesos e média
        ↓
redigir_feedback            LLM, a partir dos conceitos já fixados
```

### `analisar_forma` — o que não precisa de modelo

Vários quesitos fixos são formais e mensuráveis. Deixá-los com o LLM é gastar
token para obter resposta pior:

| Quesito | Como medir |
|---|---|
| `respeito_margens` | `linhas_utilizadas` vs `limite_linhas` (vem do editor) |
| `paragrafacao` | contagem e distribuição de parágrafos; desvio do tamanho médio |
| estrutura da peça | presença dos blocos obrigatórios por `tipo_peca` (endereçamento, qualificação, fatos, direito, pedidos) via regex |

O LLM entra só onde a rubrica exige juízo ("coesão", "clareza", "linguagem
técnica").

### `avaliar_quesitos_especificos` — um quesito por chamada

A tentação é pedir todos os quesitos numa chamada só. Não faça: o modelo
**nivela** — dá o mesmo conceito para tudo, porque avalia a resposta como um
todo em vez de avaliar cada critério.

Prompt por quesito, com saída estruturada:

```
Você corrige uma questão discursiva de concurso público. Sua tarefa é atribuir
UM conceito, de 0 a 4, a UM critério específico.

CRITÉRIO: {nome_quesito}
DESCRITORES:
  0 — {conceito_0}
  1 — {conceito_1}
  2 — {conceito_2}
  3 — {conceito_3}
  4 — {conceito_4}

PADRÃO DE RESPOSTA (a referência da correção):
{padrao_resposta}

RESPOSTA DO CANDIDATO:
{resposta_aluno}

REGRAS:
1. Avalie SOMENTE este critério. Ignore acertos e erros que pertençam a outro.
2. A referência é o padrão de resposta acima, não o seu conhecimento jurídico.
   Se o candidato afirma algo correto que o padrão não cobre, isso não sobe o
   conceito deste critério.
3. Escolha o descritor que MELHOR descreve a resposta, não o mais próximo do
   meio. Conceito 4 exige que o descritor 4 seja verdadeiro por inteiro.
4. Cite um trecho literal da resposta que sustente o conceito atribuído.
5. Se o critério não se aplica a esta resposta, use "nao_aplica".

Responda no formato JSON: {"conceito": int, "justificativa": str, "trecho_resposta": str}
```

Use `with_structured_output()` do LangChain com um modelo Pydantic — o repo já
tem a infraestrutura (`ChatOpenAI` via OpenRouter).

**Uma chamada por critério multiplica a exposição a erro transitório.** São ~9
chamadas por correção; com 1% de falha por chamada, quase 1 em 10 correções
morre. Aplique `RetryPolicy` no nó (ver
[03 §4.0](03-integracao-langgraph.md)) e, além disso, **não deixe um critério
derrubar a correção inteira**: um critério que falhou depois das tentativas vira
`nao_aplica` com o motivo registrado, e a nota é calculada sobre os demais. Aqui
a degradação parcial é aceitável — ao contrário da geração, onde uma etapa
faltando produziria questão sem lastro.

**A regra 3 é a que mais importa.** A tendência medida de LLM-judge é a
complacência: sem ela, a distribuição de conceitos colapsa em 3 e 4 e a nota
deixa de discriminar. O mesmo problema apareceu no score de qualidade do oral
— ver §6.

### `verificar_citacoes_aluno` — o reaproveitamento óbvio

O aluno também inventa jurisprudência. As mesmas peças de
[04-validacao-e-auditoria.md](04-validacao-e-auditoria.md) servem:

- `citation_validator` extrai as citações da resposta do aluno;
- `SenadoLegisClient` confere se o dispositivo citado existe e está vigente;
- `JurisprudenciasAIClient.consultar_decisao()` confirma o acórdão pelo número
  — a cota de `lookup` é generosa (10.000/dia contra 500 de busca), então esta
  verificação é barata.

Vira `sinalizacoes` no retorno, não desconto automático de nota. Citar súmula
inexistente é erro grave, mas quem decide o peso é a banca — e um falso positivo
de apuração que zera a nota de um candidato é um incidente, não um bug.

**Este é um diferencial real do produto**: nenhum corretor automático de
discursiva no mercado confere se o precedente citado pelo aluno existe.

### `agregar_nota` — determinístico

```python
nota = sum(conceito * peso for ...) / sum(peso * 4 for ...) * nota_maxima
```

Quesito `nao_aplica` sai do numerador **e** do denominador. Pesos configuráveis
por tipo de questão, em YAML ao lado dos `quesitos_fixos.yaml` que já existem.

Nunca peça a nota final ao modelo. A nota é aritmética sobre conceitos; pedi-la
ao LLM introduz uma segunda opinião que contradiz os conceitos que ele mesmo
acabou de dar.

### `redigir_feedback` — depois dos conceitos, nunca antes

Uma chamada, recebendo os conceitos já fixados e as justificativas. Se o feedback
for gerado antes, ele vira a fonte dos conceitos — e o resultado é um texto
bonito com notas que não o sustentam.

---

## 4. Migração a partir do n8n

O que existe hoje em n8n não deve ser jogado fora: é a **especificação de
comportamento**, e é o baseline de comparação.

| Passo | Ação |
|---|---|
| 1 | Exportar o workflow n8n e extrair os prompts exatos em uso |
| 2 | Rodar 20 respostas reais nos dois caminhos (n8n e serviço), mesma questão |
| 3 | Comparar conceito a conceito; investigar toda divergência ≥ 2 pontos |
| 4 | Manter o n8n como fallback do endpoint até a divergência estabilizar |
| 5 | Desligar o n8n |

O passo 3 é onde o valor aparece: as divergências grandes quase sempre revelam
um quesito com descritores ambíguos, não um erro do corretor.

---

## 5. Onde isso mora

Duas opções, e a escolha tem consequência de cronograma:

**A — mesmo serviço, endpoint novo** (`POST /avaliar-resposta` no
`subjective_question_generation`).
Reaproveita `llms.py`, `schemas.py`, o formatador, o deploy, o CI, os secrets.
Custo marginal quase zero. O acoplamento é natural: quem gera a rubrica é quem
sabe interpretá-la.

**B — serviço separado.**
Escala independente (correção tem pico de carga em fim de simulado, geração
não). Mas duplica deploy, observabilidade e o modelo de rubrica — que passa a
precisar de versionamento entre serviços.

**Recomendação: A.** Se o volume de correção justificar escala própria, extrair
depois é barato — o grafo é isolado e não compartilha estado com a geração.

---

## 6. O que o oral ensinou e vale aqui

1. **Nasça em modo observação.** A avaliação calcula e registra, mas a nota
   exibida ao aluno só passa a ser a automática depois de concordar com o
   corretor humano numa amostra. No oral, o score de qualidade **falhou a
   calibração** e permanece em *shadow* — descobrir isso cedo evitou publicar
   uma régua que media a coisa errada.

2. **A régua pode premiar o formato em vez do conteúdo.** O critério de coerência
   do oral recompensava a pergunta por repetir palavras do enunciado. Aqui o
   risco equivalente é o corretor premiar a resposta por repetir vocabulário do
   padrão. Teste explícito: uma resposta que parafraseia o padrão sem entendê-lo
   deve pontuar **abaixo** de uma que usa outras palavras e acerta o raciocínio.

3. **Meça discriminação, não acurácia média.** Uma régua que dá 7,0 para todo
   mundo tem erro médio baixo e é inútil. A métrica é a correlação com o corretor
   humano ao longo da faixa — em particular, se ela separa a resposta boa da
   mediana.

4. **Concordância-alvo: 75%** com o revisor humano em amostra de 20 respostas,
   admitindo divergência de 1 conceito como concordância. Abaixo disso, a nota
   automática permanece informativa e a decisão fica com o corretor.
