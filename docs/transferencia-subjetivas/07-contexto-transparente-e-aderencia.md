# 07 — Contexto transparente e aderência material

Delta final para portar ao `subjective_question_generation`, validado em
14/08/2026 com uma geração oral real. Este documento prevalece quando houver
divergência com exemplos mais antigos desta pasta.

## 1. Resultado que a implementação precisa reproduzir

Antes de qualquer prompt gerativo, o serviço deve produzir um contexto
inspecionável contendo:

- matéria e tema solicitados;
- consulta realmente enviada a cada fonte;
- filtros aplicados;
- itens brutos, aceitos e rejeitados;
- IDs aceitos e razão de cada rejeição;
- âncora, autoridade, nível de verificação e URL;
- aderência de cada julgado baseada no conteúdo;
- readiness e hash imutável do contexto.

A geração recebe apenas `context_id`. Os nós de texto, perguntas, resposta e
quesitos não podem chamar ferramentas nem alterar o bundle congelado.

## 2. Ordem recomendada no LangGraph

```text
load_inputs
  → retrieve_rag
  → retrieve_legal_sources
  → verify_source_identity_and_scope
  → assess_judgment_subject_coherence
  → filter_context_relevance
  → build_and_freeze_generation_context
  → generate_statement
  → generate_questions
  → generate_answer
  → generate_rubric
  → validate_citations_scope_and_quality
  → format_output
```

Os sete primeiros passos são determinísticos e assíncronos. Só depois de
`context_ready=True` começa o uso de LLM para gerar conteúdo.

## 3. Código de referência a portar

| Peça oral | Portabilidade | Ação no subjetivo |
|---|---|---|
| `models/evidence.py` | direta | Copiar contratos e invariantes |
| `models/generation_context.py` | direta | Copiar `ToolResult`, readiness e snapshot |
| `research/judgment_coherence.py` | direta | Copiar vocabulário/avaliação e calibrar por matérias do subjetivo |
| `research/source_verifier.py` | direta | Copiar regra de `content_scope` |
| `research/sources/jurisprudencias_ai.py` | direta | Copiar metadados e ressalva de paradigma |
| `utils/document_classifier.py` | direta | Copiar precedência de identidade sobre tag |
| `utils/citation_validator.py` | quase direta | Adaptar o modelo de referências do subjetivo |
| `utils/document_scope_validator.py` | quase direta | Adaptar seções de parecer/peça |
| `context_preparer.py` | reescrever | Virar nós async do `StateGraph` |
| `flow/questao_flow.py` | não copiar | Projetar dados no `FlowState` e no JSON final |

Não copie stores globais nem wrappers CrewAI. O LangGraph deve carregar tudo no
estado tipado e usar `ainvoke`.

## 4. Regra de confiança das classificações

Use esta precedência:

1. identidade explícita e granular (`referencia`, `titulo_caso`);
2. identidade normativa inequívoca no título (`Constituição`, `Lei`, `Código`);
3. classificação específica do chunk na ingestão;
4. heurística sobre o conteúdo;
5. `desconhecido`.

Um nome amplo de relatório (`Infos 1150-1154 STF`) é contêiner, não identidade
do chunk. Ele pode conter doutrina, norma e jurisprudência. Já
“Constituição Federal — art. 5º, VI” é identidade inequívoca e deve prevalecer
mesmo que `tipo=jurisprudencia`.

## 5. Aderência sem confiar nas tags

Para cada `EvidenceItem(source_type="judgment")`:

1. normalize `title + full_text` sem acentos;
2. conte sinais materiais da disciplina;
3. extraia termos temáticos úteis da consulta;
4. calcule cobertura temática;
5. identifique a disciplina concorrente mais forte;
6. aceite ou rejeite com razões reproduzíveis.

Não use `item.discipline`, `metadata.area`, `metadata.tipo` ou tags equivalentes
como sinal de aprovação. Elas podem ser registradas para diagnóstico, nunca
para atestar coerência.

Casos de teste mínimos:

- tag constitucional + conteúdo penal → rejeitar;
- matéria correta + tema diferente → rejeitar;
- título/conteúdo corretos + tag errada → aceitar e corrigir classificação;
- decisão que cita exatamente o tema, mas não é leading case → aceitar com
  `citation_caveat`;
- cobertura limítrofe com disciplina concorrente forte → rejeitar.

## 6. Escada de verificação correta

```text
discovered → retrieved → identity_verified → content_verified
```

- `summary`/`excerpt`: no máximo `identity_verified`;
- inteiro teor oficial com hash e identidade: `content_verified`;
- metadado processual: no máximo `identity_verified` e nunca fundamento;
- URL oficial sozinha não transforma texto secundário em inteiro teor.

O volume de palavras só é avaliado depois do `content_scope`. Cem palavras de
um recorte continuam sendo um recorte.

## 7. Prompt pré-geração

O bloco deve aparecer antes do material:

```text
CONTEXTO JURÍDICO VALIDADO — USE SOMENTE ESTE MATERIAL
DISCIPLINA: ...
TEMA: ...
ÂNCORA: ...
EVIDENCE_ID: ...
FONTE OFICIAL: ...

ATESTADO DE ADERÊNCIA DOS JULGADOS À MATÉRIA E AO TEMA
(metadados/tags não usados como prova)
- <id>: CONFIRMADA; base=texto recuperado; matéria=[...]; tema=[...];
  cobertura=...; ressalva=...

CONTEÚDO DA ÂNCORA:
...

MATERIAL COMPLEMENTAR DA MESMA PESQUISA:
...
```

Para questões subjetivas, o mesmo bloco precisa chegar aos prompts de
enunciado, perguntas, padrão de resposta e espelho de correção. A modalidade
(`padrao`, `parecer`, `peca`) muda as instruções, não o snapshot de evidência.

## 8. Observabilidade mínima

O JSON final deve separar operação de qualidade:

```json
{
  "execution_flags": {
    "summary_scope": "operational",
    "tools_status": {"rag_tool": "ok", "web_search": "not_used"},
    "quality_audit": {
      "veredicto": "apta",
      "blocking_findings": 0,
      "warnings": 0,
      "scope_issues": 0,
      "unverified_citations": 0
    }
  }
}
```

`not_used`, `empty`, `failed` e `ok` têm significados diferentes. Não derive
sucesso apenas da ausência de erro.

## 9. Critérios de aceite no subjetivo

Antes de liberar em produção:

- suíte unitária cobre tags forjadas, tema errado e trecho que cita paradigma;
- contexto pode ser preparado e consultado sem gerar questão;
- duas gerações com o mesmo `context_id` usam o mesmo hash;
- nenhuma ferramenta é chamada depois do congelamento;
- toda citação tem fonte identificada;
- nenhuma decisão secundária é descrita como inteiro teor;
- pergunta e resposta permanecem dentro do material aceito;
- parecer e peça citam somente dispositivos verificados;
- log mostra IDs aceitos/rejeitados e motivos;
- teste humano confirma a matéria pelo conteúdo, sem olhar as tags.

## 10. Evidência do teste de referência

Teste oral final:

- disciplina: Direito Constitucional;
- tema: recusa de transfusão por paciente adulto capaz, Temas 1.069 e 952;
- jurisprudencias.ai: Rcl 81.227, 481 ms, aderência confirmada pelo trecho;
- ressalva: decisão monocrática que cita o Tema 1.069, não leading case;
- âncora oficial: Constituição Federal, art. 5º, Planalto;
- citações: 3/3 verificadas;
- escopo: 0 issues;
- qualidade: 97, veredicto `apta`;
- suíte: 761 testes aprovados e Ruff limpo.

Confirmação externa usada na revisão humana: Tema 1.069 → RE 1.212.272;
Tema 952 → RE 979.742. A geração acertou a separação entre autonomia do
paciente e dever de viabilizar alternativas disponíveis no SUS/TFD.
