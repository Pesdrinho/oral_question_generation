# Guia de Melhorias — Fluxo de Geração de Questões Orais

**Data:** 2026-05-19
**Origem:** Reunião Pedro × João (advogado responsável)
**Objetivo:** Eliminar mistura de fontes, alucinação de dispositivos e uso descontrolado de norma revogada, **sem precisar melhorar a base de dados**.

---

## 1. Diagnóstico — Por que o sistema produz questões inaceitáveis hoje

### 1.1 Mapeamento Problema ↔ Causa-Raiz no Código

| Problema reportado pelo João | Causa-raiz observada no código | Arquivo:Linha |
|---|---|---|
| Mistura fontes/contextos diferentes na mesma questão | RAG retorna **2 docs por chamada**, Question Crew faz **2 chamadas** (→ até 4 docs), Answer Crew faz **3 chamadas** (→ até 6 docs). Tudo é despejado num mesmo blob de contexto sem âncora. | `supabase_vector_tool.py:110, 124`; `question_crew.py:57`; `answer_crew.py` (max_calls=3) |
| `contexto_rag_anterior` empurra TODOS os docs anteriores para a Answer Crew | Função `_formatar_contexto_rag_anterior` concatena tudo sem privilegiar uma fonte | `flow/questao_flow.py:536-578` |
| Uso "burro" do dado recuperado | Não há filtro de **tipo** (lei/jurisprudência/doutrina) — o agente escolhe livre. A regra de "uma fonte só" existe na reunião mas **NÃO existe no prompt**. | `supabase_vector_tool.py:37-40` (tipo opcional, nunca usado pelos crews) |
| Inventar lei/informativo/tese | Nenhum validador **pós-geração** confere se cada `art./Súmula/Tema/Informativo` citado na resposta apareceu de fato nos resultados RAG. | `utils/enunciado_validator.py` (só checa spoiler, e **nem é chamado pelo flow**!) |
| Lei revogada / mistura revogada+revogadora | Metadado `status_vigencia` **não existe**. Nem regex, nem flag, nem verificação posterior. | `models/rag_references.py` (sem campo de vigência) |
| O que invalida uma questão não está explícito | `ErrorFlags` rastreia falhas técnicas mas **não rastreia falhas de qualidade jurídica** (mistura, alucinação, revogada). | `models/error_flags.py:16-151` |
| Trechos de múltiplos documentos sem delimitação | Não existe conceito de **"documento âncora"** — todos os docs entram com peso igual. | `flow/questao_flow.py` (state) |
| `EnunciadoValidator` existe mas nunca roda | É código órfão — útil mas desligado do pipeline. | `utils/enunciado_validator.py:36` (zero callsites no flow) |

### 1.2 Insight central
O sistema hoje **otimiza para amplitude de fontes** (mais docs = mais segurança), mas o João identificou que isso é exatamente o **vetor da contaminação**. Precisamos inverter a lógica: **menos é mais**.

> "A IA pode estar buscando conteúdo demais ao mesmo tempo e escolhendo trechos semanticamente parecidos, porém contraditórios." — reunião, item 3

---

## 2. Princípios Norteadores das Soluções

1. **Princípio da Fonte Única (Single-Source Anchor):** cada questão tem **um documento-âncora** escolhido logo após a primeira busca. Todo o restante (texto de apoio, perguntas, padrão de resposta, citações) tem que descender desse documento.
2. **Princípio do Tipo Coerente:** uma questão é sobre **uma lei** OU **um julgado/informativo** OU **uma doutrina**. Nunca uma colcha de retalhos.
3. **Princípio da Citação Verificada:** nenhum dispositivo (`art.`, `Súmula`, `Tema`, `Informativo`) pode aparecer no padrão de resposta se não tiver aparecido no material recuperado. Verificação **regex pós-geração**.
4. **Princípio da Inaceitabilidade Explícita:** o sistema precisa de uma **lista enumerada de falhas jurídicas** (não só técnicas), comunicada ao LLM e aferida no output.
5. **Princípio do Volume Reduzido:** menos questões por rodada → ciclo de feedback mais rápido com o João.

---

## 3. Soluções Determinantes — Baixa Complexidade

### 🥇 Solução 1 — Documento-Âncora (CORE FIX)
**Complexidade:** Baixa-Média | **Impacto:** Altíssimo

**O que é:** Após a **primeira** chamada RAG da Question Crew, escolher o documento de **maior similaridade** e fixá-lo no estado. Todo o conteúdo subsequente (texto de apoio, perguntas, resposta) deve usar **APENAS** esse documento como base factual. A segunda chamada RAG (se houver) busca **complementos do mesmo documento** (ex: outras seções do mesmo julgado), não documentos novos.

**Como implementar:**
- Adicionar campo `documento_ancora: Optional[ReferenciaRAG]` em `QuestaoFlowState` (`models/flow_state.py`).
- Após primeira busca, salvar o doc top-1 em `self.state.documento_ancora`.
- Modificar `_formatar_contexto_rag_anterior` (`flow/questao_flow.py:536`) para **passar apenas o documento-âncora** para a Answer Crew, em destaque, com seu conteúdo verbatim.
- Adicionar bloco no prompt da Answer Crew (`crews/answer_crew/config/tasks.yaml`): "VOCÊ DEVE ANCORAR TODA SUA RESPOSTA NO DOCUMENTO ABAIXO. Qualquer dispositivo, tese ou informativo citado deve estar presente neste documento. Se algo não estiver nele, **não cite**."
- Modificar `ContextAwareSupabaseVectorTool._run` para, quando `documento_ancora` estiver setado, **filtrar resultados** ao mesmo `titulo_caso`/`referencia_caso`/`tema` do âncora (já temos esses metadados em `supabase_vector_tool.py:425-461`).

**Arquivos:**
- `src/oral_question_generation/models/flow_state.py` (novo campo)
- `src/oral_question_generation/flow/questao_flow.py:99-156` (lógica de seleção)
- `src/oral_question_generation/flow/questao_flow.py:536-578` (formatação do contexto)
- `src/oral_question_generation/tools/resilient_tools.py:193-286` (filtro por âncora)
- `src/oral_question_generation/crews/answer_crew/config/tasks.yaml` (novo bloco no prompt)

---

### 🥈 Solução 2 — Reduzir `max_results` para 1 + Forçar `tipo` único
**Complexidade:** Trivial | **Impacto:** Alto

**O que é:** Mudar o padrão do RAG para retornar **1 documento por chamada** (não 2). Antes da primeira chamada do fluxo, **sortear ou rotacionar** o `tipo` (jurisprudencia | lei | doutrina) e fixá-lo na disciplina. Assim, o RAG não pode misturar tipos.

**Como implementar:**
- `supabase_vector_tool.py:110, 124`: `max_results: int = 1`.
- `flow/questao_flow.py:inicializar_fluxo` (linha 68): adicionar `self.state.tipo_documento_alvo = ...` (rotação simples).
- `tools/resilient_tools.py:236-244`: injetar `kwargs["tipo"] = tipo_alvo` automaticamente.
- O prompt da Question Crew deve ser informado: "Esta questão será sobre **{tipo_documento_alvo}**. Não cite outros tipos."

**Por quê funciona:** elimina pela arquitetura o "colcha de retalhos lei + súmula + doutrina" sem precisar confiar no LLM.

---

### 🥉 Solução 3 — Validador de Citação (Anti-Alucinação Determinístico)
**Complexidade:** Baixa | **Impacto:** Altíssimo (resolve "inventar informação")

**O que é:** Um validador pós-geração que **extrai todas as citações** do `padrao_resposta` via regex e confere, uma a uma, contra os textos recuperados no RAG. Se um `art. 927 do CC` aparece na resposta mas **não** aparece em nenhum doc recuperado → flag `CITACAO_NAO_VERIFICADA`.

**Como implementar:**
- Criar `src/oral_question_generation/utils/citation_validator.py`.
- Regex para capturar: `art\.?\s*\d+`, `Súmula\s+(?:Vinculante\s+)?\d+`, `Tema\s+\d+`, `Informativo\s+\d+`, `RE\s+\d+`, `REsp\s+\d+`, `ADI\s+\d+`.
- Para cada match: verificar se a string aparece (substring case-insensitive) em algum `content` de `state.referencias_rag.consultas_realizadas[*].results[*].content`.
- Não encontrou → adicionar flag `CITACAO_NAO_VERIFICADA` em `ErrorFlags` com o trecho exato.
- Chamar no passo `formatar_questao_final` (`flow/questao_flow.py:387`) **antes** de finalizar.

**Output:** lista de citações suspeitas no JSON final. O João vê na hora quais são as candidatas a alucinação.

**Arquivos:**
- `src/oral_question_generation/utils/citation_validator.py` (novo)
- `src/oral_question_generation/models/error_flags.py:16-151` (novo `ErrorSource.CITATION_HALLUCINATION`)
- `src/oral_question_generation/flow/questao_flow.py:387-452` (chamar antes de formatar)

---

### Solução 4 — Rubrica de Inaceitabilidade Explícita
**Complexidade:** Baixa | **Impacto:** Alto (resolve "o que invalida está implícito")

**O que é:** Criar um arquivo enumerando o que torna a questão **juridicamente inaceitável** (separado do erro técnico). É ao mesmo tempo:
1. **Comunicado ao LLM** no prompt (para auto-rejeitar antes de finalizar).
2. **Verificado por código** no final do fluxo.

**Categorias propostas:**

| Código | Falha | Como detectar |
|---|---|---|
| `MULTI_SOURCE_MIX` | Mistura mais de 1 julgado/lei/doutrina na mesma resposta | Contar `titulo_caso` distintos citados |
| `UNVERIFIED_CITATION` | Cita dispositivo não recuperado | Solução 3 |
| `REVOKED_LAW_USE` | Usa lei revogada (ver Solução 6) | Lista negra + checagem por LLM |
| `OFF_TOPIC_DISCIPLINE` | Aborda disciplina diferente | Já parcialmente coberto pelo filtro de área |
| `SPOILER_IN_ENUNCIADO` | Enunciado revela resposta | Ativar `EnunciadoValidator` (Solução 5) |
| `META_DESCRIPTION` | "Esta resposta visa…", "o padrão aborda…" | Regex |
| `RAG_BURRO` | Trecho colado sem elaboração ou contextualização | Detectar > N% de overlap literal com chunk RAG |

**Arquivos:**
- `src/oral_question_generation/models/inaceitabilidade.py` (novo) — enum + checagens.
- Incluir resumo no prompt de cada crew como "Se sua questão cair em qualquer um destes códigos, REESCREVA antes de enviar."
- Adicionar campo `inaceitabilidades: List[InaceitabilidadeFlag]` ao `QuestaoJuridica` em `models/final_output.py`.

---

### Solução 5 — Conectar o `EnunciadoValidator` que já existe
**Complexidade:** Trivial | **Impacto:** Médio

**O que é:** O arquivo `utils/enunciado_validator.py` já está completo, com 360 linhas de regras anti-spoiler. **Ninguém chama ele.** Basta plugar.

**Como implementar:**
- No `flow/questao_flow.py`, após `gerar_questao_base` (linha 156), invocar `EnunciadoValidator().validate(texto_apoio, perguntas)`.
- Se `is_valid=False`: marcar flag, registrar `result.problematic_terms` e **executar um retry** (já há infra de retry na linha 113-133).
- Atualizar `ExecutionFlags.enunciado_validation_passed` em `models/error_flags.py` (campo já existe!).

**Linhas:** `src/oral_question_generation/flow/questao_flow.py:138-156`

---

### Solução 6 — Controle de Lei Revogada (DEFERIDO)

> **Status:** desativada. O controle de vigência será resolvido posteriormente
> por **busca dinâmica em fontes oficiais** (fase 2). Mantemos o código
> `REVOKED_LAW_USE` no enum `InaceitabilidadeCodigo` para reaproveitamento
> quando a busca dinâmica entrar.


**Complexidade:** Baixa-Média | **Impacto:** Alto (resolve a preocupação explícita do Pedro)

**Preocupação literal do Pedro:**
> "o que seria esse sem critério. Porque se ele misturar uma lei revogadora com a que foi revogada, 99% de chances de dar erro"

**O que é (3 camadas):**

**Camada A — Lista negra estática.** Criar `src/oral_question_generation/config/leis_revogadas.py` com pares conhecidos:
```python
LEIS_REVOGADAS = {
    "CPC/73": {"revogada_por": "CPC/2015", "ano_revogacao": 2015},
    "Lei 8.245/91 art. 3º redação original": {...},
    # ... lista construída com o João
}
INCOMPATIVEIS = [
    ("CPC/73", "CPC/2015"),  # não citar juntos
    ("CDC redação original", "Lei 14.181/2021"),
]
```

**Camada B — Verificador no Citation Validator.** Quando a Solução 3 extrair as citações, conferir se há **pares incompatíveis**. Se sim → flag `REVOKED_LAW_USE`.

**Camada C — Verificador LLM leve (1 chamada).** Antes de finalizar, prompt minimalista:
```
"Dos dispositivos abaixo, algum está revogado em 2026? Algum está em conflito 
de vigência com outro da lista? Responda JSON: {revogados: [...], conflitos: [...]}"
[lista de dispositivos extraídos]
```
Esse prompt é barato (Gemini Flash, ~200 tokens). Retorna estruturado.

**Critério explícito para o João:** "sem critério" = **dois dispositivos da mesma matéria onde um foi expressamente revogado pelo outro, sem o padrão de resposta sinalizar a sucessão**. Se a resposta cita ambos **e explica a evolução**, ok. Se cita ambos **como se ambos fossem vigentes**, é falha.

**Arquivos:**
- `src/oral_question_generation/config/leis_revogadas.py` (novo)
- `src/oral_question_generation/utils/citation_validator.py` (extensão)
- `src/oral_question_generation/utils/vigencia_verifier_llm.py` (novo, opcional)

---

### Solução 7 — Reduzir Volume por Rodada (ação direta do action item)
**Complexidade:** Trivial | **Impacto:** Acelera o ciclo de feedback

**O que é:** O João pediu menos questões por rodada para revisar mais rápido durante a viagem.

**Como implementar:**
- Em `flow/flow_manager.py`, adicionar parâmetro `max_questoes_por_rodada: int = 3` (ao invés do default atual que gera por todas as disciplinas).
- Adicionar variável de ambiente `MAX_QUESTOES_RODADA=3` em `.env-example`.
- No CLI (`main.py`) e na API (`api.py`), respeitar esse limite.

---

### Solução 8 — Citação Didática Equilibrada (preocupação do Pedro)
**Complexidade:** Trivial (mudança de prompt) | **Impacto:** Médio

**Preocupação literal do Pedro:**
> "Cuidado com esse reproduzir. Se nao for no sentido de copiar e colar, se nao prejudicar a explicação didativa do julgado, lei, tema abordado, ok!"

**O que é:** Reescrever a regra no prompt da Answer Crew para deixar inequívoco:
- ❌ NÃO é "copia-cola" do julgado.
- ✅ É **fidelidade conceitual**: o que o julgado decidiu é o que a resposta deve sustentar — mas **explicado** como um professor explicaria, com fundamentos, contexto histórico, comparação com posição anterior, evolução jurisprudencial etc.

**Mudança específica em `crews/answer_crew/config/tasks.yaml` linhas 100-140:**

Substituir a regra atual de citação inline por:
```
✅ FIDELIDADE CONCEITUAL (correto):
   - Identifique a tese/regra fixada no documento-âncora
   - EXPLIQUE essa tese com palavras próprias, contexto e fundamentos
   - Conecte com o caso do texto de apoio
   - Cite o documento como FONTE da tese

❌ COPIA-COLA (errado):
   - Reproduzir o texto literal da ementa sem contextualizar
   - Listar artigos sem explicar o instituto
   
❌ INOVAR (errado):
   - Sustentar tese contrária à do documento-âncora
   - Mencionar exceções ou ressalvas que não estão no documento
```

---

### Solução 9 — "Modo Espelho" para Validação Manual
**Complexidade:** Baixa | **Impacto:** Acelera revisão João×Pedro

**O que é:** Gerar, junto com cada questão, um **bloco de auditoria** que mostra ao João:
- O documento-âncora usado (referência completa + link)
- A lista exata de citações que apareceram na resposta
- Quais foram verificadas (✅) e quais não foram (⚠️)
- Qual o `tipo` da questão (lei/jurisprudência/doutrina)
- Qualquer flag de inaceitabilidade

Esse bloco vai num arquivo separado ou no fim do JSON, para o João ler em 30 segundos antes de aprovar.

**Arquivos:**
- `src/oral_question_generation/formatador_deterministico.py` — adicionar seção `bloco_auditoria`.
- `src/oral_question_generation/models/final_output.py` — novo campo `auditoria_qualidade`.

---

## 4. Plano de Implementação Sugerido (ordem de execução)

| # | Solução | Esforço | Quando | Depende de |
|---|---|---|---|---|
| 1 | **S5** — Plugar `EnunciadoValidator` | 15min | Imediato | — |
| 2 | **S7** — Reduzir volume por rodada | 30min | Imediato | — |
| 3 | **S2** — `max_results=1` + tipo único | 1h | Imediato | — |
| 4 | **S4** — Rubrica de inaceitabilidade (enum + modelo) | 2h | Sprint 1 | — |
| 5 | **S1** — Documento-Âncora | 4h | Sprint 1 | S2 |
| 6 | **S3** — Validador de citação | 3h | Sprint 1 | S4 |
| 7 | **S8** — Prompt didático/fidelidade conceitual | 30min | Sprint 1 | S1 |
| 8 | **S9** — Bloco de auditoria | 2h | Sprint 2 | S3, S4 |
| 9 | **S6** — Lei revogada (camadas A→B→C) | 4h | Sprint 2 | S3 |

**Sprint 1 fecha em ~1 dia de trabalho** e já entrega 80% do valor: âncora, fonte única, anti-alucinação e enunciado validado.

---

## 5. Mapa de Arquivos a Editar (consolidado)

```
src/oral_question_generation/
├── config/
│   └── leis_revogadas.py                              ← NOVO (S6)
├── flow/
│   └── questao_flow.py                                ← S1, S3, S5, S6
│       • linha 68-92  (inicializar_fluxo): setar tipo_documento_alvo
│       • linha 99-156 (gerar_questao_base): selecionar âncora + chamar EnunciadoValidator
│       • linha 387-452 (formatar_questao_final): chamar CitationValidator + VigenciaVerifier
│       • linha 536-578 (_formatar_contexto_rag_anterior): emitir SOMENTE o âncora
├── models/
│   ├── flow_state.py                                  ← S1 (campo documento_ancora, tipo_documento_alvo)
│   ├── error_flags.py                                 ← S4 (novos ErrorSources e flags)
│   ├── final_output.py                                ← S4, S9 (campos inaceitabilidades + auditoria_qualidade)
│   └── inaceitabilidade.py                            ← NOVO (S4)
├── tools/
│   ├── supabase_vector_tool.py                        ← S2
│   │   • linha 110, 124: max_results=1
│   └── resilient_tools.py                             ← S1, S2
│       • linha 193-286: filtrar por documento_ancora e tipo
├── utils/
│   ├── citation_validator.py                          ← NOVO (S3)
│   ├── vigencia_verifier_llm.py                       ← NOVO (S6)
│   └── enunciado_validator.py                         ← (já existe — apenas plugar)
├── formatador_deterministico.py                       ← S9 (bloco de auditoria)
└── crews/
    ├── question_crew/config/
    │   ├── agents.yaml                                ← S8 (clarificar fidelidade conceitual)
    │   └── tasks.yaml                                 ← S1, S2 (informar âncora e tipo)
    │       • linha 14-46: passar âncora se já houver
    └── answer_crew/config/
        ├── agents.yaml                                ← S8
        └── tasks.yaml                                 ← S1, S8
            • linha 100-140: substituir regra de citação por fidelidade conceitual
            • linha 39-40: contexto_rag_anterior → SOMENTE âncora
```

---

## 6. Como Aferir que Funcionou (métricas pós-implementação)

Para cada rodada de geração, comparar antes/depois:

| Métrica | Antes (estimado) | Meta após Sprint 1 |
|---|---|---|
| % de questões com >1 julgado citado | ~40% | < 5% |
| % de questões com citação não verificada (S3) | desconhecido (não medido) | < 10% |
| % de enunciados com termo proibido (anti-spoiler) | desconhecido (não medido) | < 2% |
| Tempo do João para revisar 1 questão | ? | -50% (bloco de auditoria, S9) |
| % de questões aprovadas pelo João | atual baseline | +30 p.p. |

**Coletar:** flags do `ExecutionFlags` e da nova `inaceitabilidade` em cada execução → agregar em planilha simples.

---

## 7. Pontos Abertos para Validar com João

1. **Definição operacional de "sem critério" (lei revogada):** confirmar com o João se a definição proposta na Solução 6 (citar lei revogada **e** lei revogadora como se ambas vigentes) é exatamente o que ele quis dizer.
2. **Tipo único por questão:** o João aceita que **cada** questão seja sobre **um único tipo** (só lei OU só jurisprudência OU só doutrina), ou ele quer híbrido bem-amarrado em alguns casos?
3. **Documento-âncora:** ele quer poder **especificar** o documento-âncora manualmente (curadoria) ou sempre deixar o sistema escolher pelo top-1 de similaridade?
4. **Volume por rodada:** quantas questões por lote ele consegue revisar confortavelmente? (Sugestão inicial: 3.)

---

## 8. Ações Não-Recomendadas (anti-recomendações)

- ❌ **Não mexer na base de dados agora** — o próprio João sinalizou que é fase posterior.
- ❌ **Não adicionar busca dinâmica em sites oficiais agora** — também é fase 2.
- ❌ **Não tentar resolver via "melhor prompt"** sozinho — o problema é arquitetural (vários docs entrando), prompt sem âncora não corrige.
- ❌ **Não aumentar `max_results`** achando que "mais contexto = melhor" — é exatamente o oposto.
- ❌ **Não adicionar mais regras anti-spoiler no prompt** — já estão exaustivas e o validador determinístico já existe; basta ligá-lo.

---

**Próximo passo concreto:** começar pela Solução 5 (plug do EnunciadoValidator, 15min) como prova de princípio, depois Sprint 1 completo.

---

## 9. Schema Real do Banco Vetorial — Aprendizados

Inspeção direta de uma linha do Supabase confirmou e ajustou pontos do plano:

### Campos efetivamente presentes em `metadata`
- `titulo_caso` — **identificador natural do documento-âncora** (ex.: `"Covid-19: socorro financeiro... - ADPF 968 MC/DF"`)
- `area_direito` — uppercase (ex.: `"DIREITO AGRÁRIO"`)
- `secao_documento` — hierarquia rica, **fonte canônica** (ex.: `"DIREITO AGRÁRIO > 2023 > POLÍTICA AGRÍCOLA > Covid-19..."`)
- `source_file` — um arquivo `.md` por área
- `chunk_index` — um mesmo `titulo_caso` tem múltiplos chunks
- `resumo_query`, `processed_at`, `embedding_model`, `content_length`

### Campos problemáticos (ajustes obrigatórios)
| Campo | Problema observado | Ajuste |
|---|---|---|
| `area` | **Inexistente** — o código filtra por `metadata.area` mas o banco usa `metadata.area_direito` | Filtro deve checar ambos os campos como fallback |
| `referencia_caso` | **Vazia em muitos casos** | NÃO usar como chave de âncora — usar `titulo_caso` |
| `ano` | **Corrompido** (mistura tags em vez de ano) | Extrair ano via regex de `secao_documento` (padrão `> 2023 >`) |
| `link_caso` | **Vazio em muitos casos** | Bloco de auditoria não pode depender dele |
| `tipo` | **Inexistente** (lei/jurisprudência/doutrina) | Derivar por heurística do `titulo_caso`: presença de `ADPF/ADI/ADC/RE/REsp/HC/MS/Súmula/Tema` → jurisprudência; `Lei /Decreto /Constituição/CF/CC/CPC` → lei; senão → doutrina |
| `disciplina` | **Inexistente** | Usar `area_direito` como `disciplina` |
| `status_vigencia` | **Inexistente** | S6 (lei revogada) tem que ser **fora do banco**: lista negra estática + LLM verifier |

### Implicações no plano

1. **Documento-âncora = `titulo_caso`** (não `referencia_caso`). Todos os chunks com o mesmo `titulo_caso` formam o "documento completo".
2. **Filtro de área**: defesa em profundidade — checar `metadata.area` OR `metadata.area_direito` (caso-insensitive) em `supabase_vector_tool.py:332-347`.
3. **Tipo único por questão (S2)**: implementar derivação de tipo em `utils/document_classifier.py` (função pura, sem custo).
4. **Lei revogada (S6)**: como o banco não tem `status_vigencia`, a camada A (lista negra) e a camada C (LLM verifier) são **ainda mais importantes** — a camada B (filtro por metadado) cai fora.
5. **Bloco de auditoria (S9)**: usar `titulo_caso` + `secao_documento` como identificação visível para o João (link nem sempre estará disponível).

