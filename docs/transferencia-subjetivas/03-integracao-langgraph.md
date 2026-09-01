# 03 — Integração no `subjective_question_generation` (LangGraph)

Plano de implementação concreto. Assume o estado atual do repo:
`StateGraph` linear de 8 nós sobre `FlowState` (Pydantic v2), prompts em
`question_config/{padrao,parecer,peca}/prompts.py`, LLM via
`ChatOpenAI` apontando para OpenRouter, RAG no Supabase.

---

## 1. A diferença estrutural que simplifica tudo

O fluxo do oral é **agêntico**: agentes CrewAI decidem chamar `BuscarJurisprudenciaTool`
e `BuscarLegislacaoTool` no meio da execução. Isso trouxe dois problemas que
custaram caro:

1. **O agente não chama de forma confiável.** Numa geração ele chamou a
   ferramenta de legislação; na seguinte, não. Daí ter sido necessário criar
   `verificar_citacoes_do_texto()` — uma varredura determinística *pós-geração*
   que faz o mesmo trabalho independentemente da disposição do modelo.
2. **Tools do CrewAI são síncronas** e escrevem em *stores* de módulo
   (`_JURISPRUDENCIA_STORE`, `_LEGISLACAO_STORE`), que o flow recolhe depois.
   É estado global disfarçado.

**O fluxo do subjetivo não é agêntico** — é encadeamento de prompts. Isso não é
uma limitação: é uma vantagem. Tudo vira **nó determinístico do grafo**, o
estado é explícito no `FlowState`, e o problema (1) simplesmente não existe.

**Não porte `tools/legal_sources_tools.py`.** Porte o *conteúdo* das funções
`_consultar_jurisprudencia` e `_consultar_legislacao`, e as funções de
formatação (`formatar_julgados`, `formatar_norma`, `_aviso_fonte`), como
utilitários chamados por nós do grafo.

---

## 2. Estrutura de arquivos proposta

```
src/subjective_question_generation/
├── research/                       # NOVO — copiado do oral, sem alterações de lógica
│   ├── __init__.py
│   ├── orchestrator.py
│   ├── evidence_builder.py
│   ├── source_verifier.py
│   ├── formatters.py               # formatar_julgados, formatar_norma, _aviso_fonte
│   └── sources/
│       ├── base.py
│       ├── jurisprudencias_ai.py
│       ├── senado_legis.py
│       ├── planalto.py
│       └── stj_open_data.py        # opcional na 1ª fase
├── models/
│   ├── evidence.py                 # NOVO — copiado literal
│   └── schemas.py                  # ALTERADO — novos campos no FlowState
├── flow/
│   ├── questao_flow.py             # ALTERADO — 2 nós novos
│   └── etapas/
│       ├── pesquisar_fontes.py     # NOVO
│       └── verificar_legislacao.py # NOVO
├── validation/                     # NOVO — fase 2
│   └── gates.py
├── utils/
│   ├── constants.py                # ALTERADO — TERMOS_POR_MATERIA
│   └── citation_validator.py       # NOVO — copiado do oral
└── flow_logging/
    └── research_logger.py          # NOVO — copiado, trocando logging por loguru
```

### Dependência nova

`requirements.txt` hoje tem `requests`, não `httpx`. Acrescentar:

```
httpx>=0.27,<1.0
```

Os clientes são todos `httpx.AsyncClient`. Reescrevê-los em `requests` seria
jogar fora o paralelismo e o `follow_redirects` (que o Planalto exige).

---

## 3. Novos campos no `FlowState`

`models/schemas.py`, classe `FlowState`:

```python
from .evidence import EvidenceBundle, EvidenceItem

class FlowState(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    # ... campos existentes ...

    # ---------------------------------------------------------- fontes oficiais
    consulta_jurisprudencia: Optional[str] = None
    evidence_bundle: Optional[EvidenceBundle] = None
    jurisprudencia_recuperada: List[EvidenceItem] = Field(default_factory=list)
    legislacao_consultada: List[Dict[str, Any]] = Field(default_factory=list)

    # O documento-âncora já renderizado. Guardado no estado (e não recalculado
    # a cada etapa) porque texto de apoio, perguntas e padrão de resposta
    # precisam ver EXATAMENTE o mesmo material — é o que evita que a pergunta
    # seja sobre um acórdão e a resposta sobre outro.
    #
    # É a variável mais importante desta migração: guardar a âncora no estado
    # sem injetá-la no prompt foi o defeito que anulou o valor da pesquisa
    # oficial no serviço oral por semanas. Ver §4.1.
    material_ancora: str = ""
    contexto_legislacao: str = ""

    # Snapshot auditável criado antes da geração. Todos os nós gerativos
    # recebem o mesmo context_id/hash; nenhum deles volta à rede.
    generation_context_id: Optional[str] = None
    generation_context_hash: Optional[str] = None
    context_ready: bool = False
    tool_results: List[Dict[str, Any]] = Field(default_factory=list)

    # Degradação: fonte → motivo. Vai para o JSON final.
    fontes_com_falha: Dict[str, str] = Field(default_factory=dict)

    @property
    def dispositivos_revogados(self) -> List[str]:
        return [
            f"{d.get('norma')} art. {d.get('artigo')}"
            for d in self.legislacao_consultada
            if d.get("revogado")
        ]
```

> **Atenção ao `create_state_update`.** O helper em `utils/state_helpers.py`
> monta o dict de retorno de cada nó a partir de uma lista explícita de chaves.
> Todo campo novo precisa entrar no `updates` do nó que o modifica, senão o
> LangGraph descarta a alteração silenciosamente. É a fonte de bug mais provável
> desta migração.

---

## 4. O grafo novo

```
carregar_inputs
      ↓
selecionar_prompts
      ↓
realizar_pesquisa            (RAG Supabase + web — já existe)
      ↓
preparar_contexto_geracao     ← NOVO (async; pesquisa + filtro + bundle + readiness)
      ↓
gerar_texto_apoio            (constrói o caso sobre material_ancora)
      ↓
gerar_perguntas              (cobra o que material_ancora sustenta)
      ↓
gerar_resposta               (recebe material_ancora + contexto_legislacao)
      ↓
verificar_legislacao_citada  ← NOVO (async)
      ↓
gerar_quesitos
      ↓
formatar_questao             (grava a auditoria no JSON final)
```

O `realizar_pesquisa` atual (RAG + web) fica —
os chunks do corpus entram no bundle como `corpus_chunk`/`secondary`, junto com
o resto.

O nó `preparar_contexto_geracao` deve terminar **toda I/O antes da geração** e
persistir um snapshot com `context_id` e `context_hash`. Os nós seguintes só
consomem esse snapshot. Isso torna explícito o contrato:

```text
prepare → inspect/approve readiness → freeze → generate → validate
```

Readiness mínimo:

```python
checks = {
    "rag_filtered_by_discipline": True,
    "evidence_bundle_created": bundle is not None,
    "anchor_has_content": bool(bundle and bundle.anchor.full_text.strip()),
    "anchor_is_relevant": anchor_relevance_ok,
    "judgments_coherent_or_absent": all_judgments_coherent,
    "sufficient_evidence": sufficient_evidence,
}
state.context_ready = all(checks.values())
```

Se `context_ready` for falso, a geração não começa. Exponha dois endpoints ou
serviços equivalentes: preparar/consultar contexto e gerar com `context_id`.

### 4.0 Resiliência dos nós — use o `RetryPolicy` nativo

No serviço oral foi preciso escrever um módulo de retry à mão. **Aqui não**: o
LangGraph aceita política de repetição por nó, com classificação customizável
de erro.

```python
from langgraph.types import RetryPolicy, default_retry_on


def erro_transitorio(exc: BaseException) -> bool:
    """
    Uma nova tentativa tem chance de mudar o desfecho?

    Repetir não fabrica conteúdo: a evidência já está congelada no bundle antes
    da geração, e a segunda tentativa deriva do mesmo material.
    """
    mensagem = str(exc).lower()

    # HTTP 400 é incompatibilidade de contrato: volta idêntico na segunda vez.
    # Foi assim que a troca de modelo falhou no serviço oral.
    if any(m in mensagem for m in ("400", "bad request", "invalid_request_error")):
        return False

    # 200 com conteúdo vazio é a falha mais comum dos modelos com raciocínio
    # interno. Não é erro de rede, e por isso `default_retry_on` não a pega.
    if any(m in mensagem for m in ("none or empty", "invalid response from llm")):
        return True

    return default_retry_on(exc)


workflow.add_node(
    "gerar_resposta",
    run_gerar_resposta,
    retry_policy=RetryPolicy(max_attempts=3, initial_interval=2.0, retry_on=erro_transitorio),
)
```

Aplique nos três nós de geração (`gerar_texto_apoio`, `gerar_perguntas`,
`gerar_resposta`) e em `gerar_quesitos`. Os nós determinísticos —
`formatar_questao`, `carregar_inputs` — não precisam.

**Por que isso importa mais do que parece.** Três de seis execuções do serviço
oral em 10/08/2026 morreram por erro transitório de provedor, cada uma perdendo
uma geração inteira já paga — pesquisa em fonte oficial inclusive. E é o que
torna a troca de modelo sobrevivível: as falhas vieram justamente dos modelos
mais novos, que respondem vazio de vez em quando.

**Registre cada repetição.** Retry silencioso esconde provedor degradando, que é
o dado de que se precisa para decidir se um modelo serve.

### 4.1 Nó `pesquisar_fontes_oficiais`

```python
# flow/etapas/pesquisar_fontes.py
"""
Pesquisa fontes oficiais e congela o EvidenceBundle antes da geração.

Roda ANTES de gerar_texto_apoio porque a questão deve derivar do material
recuperado. Se rodasse depois, o material serviria no máximo para conferir o
que o modelo já tinha inventado.
"""
from loguru import logger

from ...models.schemas import FlowState
from ...research import ResearchOrchestrator
from ...research.formatters import formatar_julgados


async def pesquisar_fontes_oficiais(state: FlowState) -> None:
    if os.getenv("USE_EVIDENCE_PIPELINE", "true").lower() == "false":
        logger.info("⏭️  Pesquisa em fontes oficiais desligada")
        return

    try:
        state.consulta_jurisprudencia = await _formular_consulta(state)

        async with ResearchOrchestrator() as orq:
            bundle, relatorio = await orq.montar_bundle(
                _montar_consulta_de_pesquisa(state),
                discipline=state.disciplina,
                chunks_corpus=state.referencias_rag or [],
                consulta_jurisprudencia=state.consulta_jurisprudencia,
                research_model="senado+jurisprudencias.ai",
            )

        state.evidence_bundle = bundle
        state.jurisprudencia_recuperada = relatorio.jurisprudencia
        state.fontes_com_falha.update(relatorio.fontes_com_falha)
        state.material_ancora = _renderizar_ancora(bundle)
        logger.info(bundle.resumo_auditoria())

    except Exception as e:
        # Falha de pesquisa NÃO interrompe: a geração segue pelo caminho atual,
        # com a busca vetorial. O que não pode acontecer é a falha virar
        # silêncio — por isso ela fica registrada no estado.
        logger.warning(f"Pesquisa de fontes oficiais falhou: {e}")
        state.fontes_com_falha["pesquisa"] = str(e)
        state.material_ancora = SEM_ANCORA_OFICIAL
```

#### ⚠️ O erro que custou o valor inteiro da integração

No serviço oral, tudo acima já existia — e **a pesquisa não chegava à questão**.
A âncora era escolhida antes da geração e guardada no estado, mas o agente
recebia apenas a disciplina e escolhia o tema por conta própria, na base
vetorial. São duas escolhas de assunto independentes.

Medido em duas execuções reais: a consulta buscou "coisa julgada e
inconstitucionalidade superveniente" e a questão saiu sobre proteção animal;
`fontes_jurisprudenciais_usadas` voltou **vazio nas duas**. A fonte oficial era
paga, recuperada, auditada — e ignorada.

**Guardar a âncora no estado não é integrá-la.** Ela precisa entrar no prompt
como *o tema*, não como contexto adicional. Depois da correção, em cinco
execuções de validação a jurisprudência foi usada em quatro.

```python
# Teto de palavras da âncora dentro do prompt. O texto íntegro continua no
# bundle, que é o que os validadores conferem; aqui vale o recorte que o modelo
# precisa ler para identificar a controvérsia.
#
# Um acórdão do STJ com 2.102 palavras levou a geração de 48 s para 291 s no
# serviço oral. Aqui o laço agêntico não existe, mas o mesmo bloco viaja em
# quatro prompts encadeados — o custo é menor e continua real.
MAX_PALAVRAS_ANCORA = 1000

# Instrução, nunca string vazia: vazio é lido pelo modelo como licença para
# completar de memória.
SEM_ANCORA_OFICIAL = (
    "⚠️ NENHUM MATERIAL OFICIAL FOI RECUPERADO NESTA EXECUÇÃO.\n"
    "Use a base vetorial para escolher o tema, como de praxe.\n"
    "NÃO cite acórdão, súmula ou informativo fora do material recuperado."
)


def _renderizar_ancora(bundle) -> str:
    """O documento-âncora, pronto para entrar no prompt."""
    if bundle is None:
        return SEM_ANCORA_OFICIAL

    ancora = bundle.anchor
    if not (ancora.full_text or "").strip():
        return SEM_ANCORA_OFICIAL

    palavras = ancora.full_text.split()
    if len(palavras) > MAX_PALAVRAS_ANCORA:
        recorte = " ".join(palavras[:MAX_PALAVRAS_ANCORA])
        # Cópia efêmera: o sha256 dela não corresponde mais ao texto, então ela
        # não pode voltar ao bundle. O item íntegro segue lá.
        ancora = ancora.model_copy(
            update={"full_text": f"{recorte}\n[...] ({len(palavras)} palavras no total)"}
        )

    return formatar_julgados([ancora], bundle.research_query)
```

E o wrapper no `questao_flow.py`, seguindo o padrão dos nós existentes:

```python
async def run_pesquisar_fontes_oficiais(state: FlowState):
    step_name = "pesquisar_fontes_oficiais"
    if isinstance(state, dict):
        state = FlowState(**state)

    await pesquisar_fontes_oficiais(state)

    updates = {
        "consulta_jurisprudencia": state.consulta_jurisprudencia,
        "evidence_bundle": state.evidence_bundle,
        "jurisprudencia_recuperada": state.jurisprudencia_recuperada,
        "material_ancora": state.material_ancora,
        "fontes_com_falha": state.fontes_com_falha,
    }
    track_state(step_name, state, "Pesquisa em fontes jurídicas oficiais")
    return create_state_update(state, updates, step_name)
```

**Nó async num grafo hoje síncrono.** O LangGraph aceita mistura de nós `sync` e
`async`, mas o grafo inteiro passa a exigir `await app.ainvoke(...)`. Duas
opções:

- **Recomendada** — tornar `run_flow` uma corrotina (`async def run_flow`) e
  chamá-la com `await` no endpoint FastAPI (que já é `async def`). Em `run.py` e
  `main.py`, envolver em `asyncio.run(...)`. É a mudança certa: elimina o
  `ThreadPoolExecutor` que o oral precisou criar.
- **Mínima** — manter o nó síncrono e envolver a corrotina com o mesmo truque do
  oral (`executar_async`, em `tools/legal_sources_tools.py:86`), que detecta loop
  em execução e despacha para uma thread. Funciona, mas carrega dívida.

### 4.2 Nó `verificar_legislacao_citada`

Roda **depois** de `gerar_resposta` e **antes** de `gerar_quesitos`. O gatilho é
o texto produzido, não a decisão de um agente.

```python
# flow/etapas/verificar_legislacao.py
async def verificar_legislacao_citada(state: FlowState) -> None:
    """
    Varre o texto gerado e apura a vigência de cada norma citada.

    Complementa a pesquisa sem duplicá-la: a norma já verificada nesta
    execução é pulada.
    """
    texto = "\n".join(filter(None, [
        state.texto_apoio,
        *(state.perguntas or []),
        state.padrao_resposta,
    ]))

    citacoes = [c for c in extrair_citacoes(texto, limite=8) if c.identificavel]
    if not citacoes:
        return

    ja_vistas = {(d.get("norma"), d.get("artigo")) for d in state.legislacao_consultada}
    async with SenadoLegisClient() as senado, PlanaltoClient() as planalto:
        for citacao in citacoes:
            dados = await consultar_legislacao(senado, planalto, str(citacao), citacao.artigo or "")
            if (dados.get("norma"), dados.get("artigo")) in ja_vistas:
                continue
            state.legislacao_consultada.append(dados)

    state.contexto_legislacao = "\n\n".join(
        formatar_norma(d) for d in state.legislacao_consultada
    )

    if state.dispositivos_revogados:
        logger.warning(f"🚫 Dispositivo revogado citado: {', '.join(state.dispositivos_revogados)}")
```

**Por que depois da resposta e não antes?** Porque as duas coisas são
necessárias e acontecem em momentos diferentes:

- **Antes** (dentro de `pesquisar_fontes_oficiais`): resolver as normas que a
  *consulta* menciona, para que o texto de apoio já nasça com o dispositivo
  certo em mãos.
- **Depois** (este nó): conferir o que o modelo *efetivamente citou*, que é
  sempre mais do que estava na consulta.

O ideal, quando o orçamento de latência permitir, é um **laço de correção**: se
`dispositivos_revogados` não estiver vazio, reinjetar `state.contexto_legislacao`
no prompt de resposta e regenerar uma vez. No LangGraph isso é uma aresta
condicional:

```python
workflow.add_conditional_edges(
    "verificar_legislacao_citada",
    lambda s: "regerar" if s.dispositivos_revogados and s.tentativas_resposta < 1 else "seguir",
    {"regerar": "gerar_resposta", "seguir": "gerar_quesitos"},
)
```

Isso é algo que **o CrewAI Flow do oral não consegue fazer** com a mesma
naturalidade. É a principal vantagem estrutural da stack de vocês — vale a pena
usar, mas só depois que a verificação estiver estável e medida (senão o laço
esconde o problema em vez de expor).

---

## 5. Injeção nos prompts

Este é o ponto de maior atrito, porque o repo subjetivo usa `PromptTemplate` do
LangChain com `input_variables` declaradas, e
`formatar_prompt_com_validacao()` falha quando falta variável.

### Opção A — variáveis novas (recomendada)

Em `utils/prompt_templates.py`:

```python
def criar_prompt_padrao_resposta(template_str: str) -> PromptTemplate:
    return PromptTemplate(
        input_variables=[
            "disciplina", "texto_apoio", "perguntas",
            "numero_perguntas", "numero_quesitos_variaveis",
            "contexto_pesquisa",
            "material_ancora",           # NOVO
            "contexto_legislacao",       # NOVO
        ],
        template=template_str,
    )
```

E em cada `question_config/*/prompts.py`, um bloco novo. Note o **tom**: a
âncora não é "contexto adicional", é o tema.

```
=== DOCUMENTO-ÂNCORA: O TEMA VEM DAQUI ===
{material_ancora}

O sistema já pesquisou as fontes oficiais e selecionou o documento acima.
Identifique nele a controvérsia jurídica central e construa a questão sobre
ela. A busca vetorial serve para APROFUNDAR essa controvérsia, não para
escolher outro assunto.

=== LEGISLAÇÃO VERIFICADA (vigência apurada no Senado, texto no Planalto) ===
{contexto_legislacao}

REGRAS DE CITAÇÃO — não negociáveis:
1. Só cite acórdão, súmula ou tema que apareça no material acima.
2. Só reproduza texto de lei a partir do bloco de legislação. Se o dispositivo
   não estiver lá, cite-o apenas pela identificação, sem reproduzir a redação.
3. Dispositivo marcado como REVOGADO não pode servir de fundamento.
4. Se não houver material sobre um ponto, diga o que a lei geral estabelece,
   sem inventar número de processo, de artigo ou de súmula.
```

**São 8 arquivos de prompt** (`padrao`, `parecer`, e 6 subtipos de `peca`), e o
`prompt_selector.py` precisa passar as variáveis novas em todos. Fazer de uma
vez: um template que aceita a variável e outro que não gera erro de execução em
tempo de geração, que é o pior lugar para descobrir.

### ⚠️ Dar o julgado ao modelo cria um vazamento novo

Assim que o serviço oral passou a entregar o acórdão ao gerador, o enunciado
começou a citar o tribunal, a tese e "repercussão geral" — ou seja, a **entregar
a resposta**. O gate de spoiler, que passava antes, passou a reprovar todas as
execuções. A causa é óbvia em retrospecto: o modelo tem a decisão em mãos e a
usa para escrever o caso.

O conserto é uma proibição explícita, no mesmo bloco onde a âncora é
apresentada. Vale integralmente aqui — o enunciado das discursivas tem o mesmo
problema, e para peça processual é ainda mais sensível:

```
⚠️ O QUE NÃO PODE ATRAVESSAR DO DOCUMENTO-ÂNCORA PARA O ENUNCIADO ⚠️

Você conhece o julgado; o candidato NÃO. O enunciado é o caso, não a decisão.
Nunca leve para o texto de apoio nem para as perguntas:

❌ o nome do tribunal ("Superior Tribunal de Justiça", "STF", "STJ")
❌ número do processo, do informativo, do tema ou da súmula
❌ o nome do relator ou do órgão julgador
❌ a tese fixada, a conclusão ou o resultado do julgamento
❌ vocabulário processual do julgado: "repercussão geral", "leading case",
   "tese firmada", "precedente vinculante", "modulação de efeitos"
❌ expressões de referência: "conforme decidido", "segundo a jurisprudência"

Do julgado você extrai a CONTROVÉRSIA e os FATOS. Reescreva os fatos como
situação hipotética, com nomes fictícios. A tese fica guardada para o padrão
de resposta.

TESTE ANTES DE ENTREGAR: leia o seu texto de apoio imaginando que você não
conhece o julgado. Se ainda assim der para deduzir a resposta, reescreva.
```

Sem esse bloco, três execuções seguidas vazaram. Com ele, as duas seguintes
saíram limpas.

### Opção B — anexar ao `contexto_pesquisa` (atalho)

Concatenar os blocos em `state.contexto_pesquisa`, que já é uma variável de
todos os templates. Não exige tocar em nenhum prompt.

É o caminho de menor esforço para um piloto, mas tem um custo real: o modelo
passa a ver material oficial verificado e resultado de busca web genérica no
mesmo bloco, com o mesmo peso. As regras de citação acima ficam sem alvo. Use
para validar a integração em um dia; migre para a Opção A antes de produção.

### Uma regra que precisa sair do prompt

O guardrail de `gerar_resposta.py` (linha ~149) precisa ser **reescrito**:

```python
# HOJE — pede explicitamente que o modelo ignore a base:
"NÃO se limite à base de conhecimento - utilize seu conhecimento jurídico"
```

Com fontes oficiais no contexto, resposta evasiva deixa de ser problema de
prompt e passa a ser sinal de **bundle magro**. O reforço certo é:

```python
prompt_reforco = prompt_resposta + """
⚠️ A resposta anterior foi evasiva. Você TEM material suficiente no contexto:
use o julgado e os dispositivos fornecidos acima para desenvolver cada ponto.
Estruture a resposta em torno do que a fonte diz, não em torno do que falta.
NÃO invente número de processo, de artigo ou de súmula para preencher lacuna —
se um ponto não tem lastro no material, trate-o pela regra geral e siga.
"""
```

---

## 6. Vocabulário por disciplina

`utils/constants.py` do subjetivo lista as disciplinas com UUID; o filtro de RAG
usa `{"area_direito": disciplina}`. O `TERMOS_POR_MATERIA` do oral precisa ser
**chaveado pelos mesmos nomes** usados aqui, senão o filtro de pertinência da
jurisprudencias.ai não casa nada e todas as buscas voltam vazias.

Portar `config/constants.py:50` do oral e conferir as chaves uma a uma contra
`utils/constants.py` do subjetivo. Disciplina sem entrada = sem filtro (o
comportamento é intencional, ver [01](01-fontes-juridicas.md)), mas nesse caso o
acórdão pode vir de outra matéria — então a cobertura do dicionário importa.

---

## 7. Consulta por tipo de questão (nuance exclusiva do subjetivo)

O oral só tem um tipo. Aqui, o recorte de busca muda:

```python
def _montar_consulta_de_pesquisa(state: FlowState) -> str:
    base = f"{state.disciplina} {state.consulta_jurisprudencia}".strip()

    if state.tipo_questao == TipoQuestao.PECA and state.tipo_peca:
        # Para peça, o que ancora é o cabimento e o rito, não o mérito.
        return f"{base} {_PECA_TERMOS[state.tipo_peca.value]}"
    return base


_PECA_TERMOS = {
    "peticao_inicial":         "requisitos petição inicial tutela provisória",
    "contestacao":             "contestação preliminares prejudiciais",
    "apelacao":                "apelação efeito suspensivo dialeticidade",
    "agravo_instrumento":      "agravo de instrumento cabimento rol taxativo",
    "recurso_especial":        "recurso especial prequestionamento súmula 7",
    "recurso_extraordinario":  "repercussão geral recurso extraordinário",
}
```

E o prompt de formulação da consulta (`_formular_consulta`) deve receber o tipo:

```
"Você prepara a busca de jurisprudência para uma questão de {tipo_questao}
 de concurso público na disciplina: {disciplina}."
```

Para `peca`, a legislação verificada importa **mais** que a jurisprudência — o
padrão de resposta de uma peça é feito de prazo, requisito e dispositivo
processual, e é exatamente aí que o modelo erra redação revogada. Priorize o
`contexto_legislacao` nesse ramo.

---

## 8. Variáveis de ambiente novas

```bash
# jurisprudencias.ai
JURISPRUDENCIA_AI_API_KEY=
JURISPRUDENCIA_AI_TRIBUNAIS=stf,stj

# Comportamento do pipeline de evidência
USE_EVIDENCE_PIPELINE=true       # desliga tudo em rollback
EVIDENCE_POLICY=corpus_anchored  # ou strict
RESEARCH_CACHE_DIR=/data/cache/research   # PRECISA ser volume montado
```

Senado, Planalto e STJ não exigem credencial.

O `docker-compose.yml` precisa do volume — sem ele, cada redeploy zera o cache e
a cota diária de 5 buscas da jurisprudencias.ai estoura no primeiro turno.

---

## 9. Ordem de implementação sugerida

| # | Entrega | Depende de |
|---|---|---|
| 0 | Linha de base medida sobre 10 gerações do estado atual | — |
| 1 | `models/evidence.py` + `research/sources/base.py` + testes de contrato | — |
| 2 | `SenadoLegisClient` + `PlanaltoClient` + `extrair_citacoes` | 1 |
| 3 | Nó `verificar_legislacao_citada` (só observa e loga) | 2 |
| 4 | `JurisprudenciasAIClient` + `TERMOS_POR_MATERIA` | 1 |
| 5 | `ResearchOrchestrator` + `evidence_builder` + nó `pesquisar_fontes_oficiais` | 2, 4 |
| 6 | **Correções dos validadores** (normalização, jurisprudência como lastro, severidade de escopo) | 5 |
| 7 | **Injeção da âncora como tema** nos 8 prompts + bloco anti-spoiler + reescrita do guardrail | 5, 6 |
| 8 | `RetryPolicy` nos nós de geração | — |
| 9 | `research_logger` + auditoria no JSON final | 5 |
| 10 | Gates de fonte e vigência, em modo observação | 9 |

Os itens 2–3 entregam valor sozinhos e sem cota de API: **verificar a vigência
do que o sistema já cita hoje** é a medição que justifica o resto. Comece por
aí.

Três dependências que a experiência do oral impôs, e que a ordem acima já
respeita:

- **6 antes de 7.** Se a âncora virar o tema enquanto os validadores só olham
  para o corpus, toda questão bem ancorada passa a ser reprovada — o conserto
  piora a métrica e alguém desliga o gate.
- **7 é uma entrega só.** Injetar a âncora sem o bloco anti-spoiler troca um
  defeito por outro: o enunciado passa a entregar a resposta.
- **0 antes de tudo.** Sem número de partida não há como demonstrar o ganho, e
  o projeto inteiro vira questão de fé.

### Como saber se funcionou

As mesmas quatro linhas, antes e depois. Do serviço oral, para calibrar
expectativa:

| Medida | Antes | Depois |
|---|---|---|
| Execuções bem-sucedidas | 3/6 | 5/5 |
| Jurisprudência recuperada usada na questão | 0/2 | 4/5 |
| Citações sem lastro | 1 em 4 | 1 em 15 |
| Issues bloqueantes de escopo | 2 por questão | 0 |
