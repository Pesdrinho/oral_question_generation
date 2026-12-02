# Plano de implementação — pesquisa jurídica, geração e validação de questões

**Projeto:** `oral_question_generation`  
**Versão do plano:** 1.0  
**Data de início considerada:** 26 de julho de 2026  
**Prazo final:** 26 de agosto de 2026  
**Status:** pronto para execução por agente de código

---

## 1. Objetivo

Implementar um pipeline capaz de:

1. pesquisar julgados reais e fontes jurídicas confiáveis;
2. verificar e congelar as evidências antes da geração;
3. gerar questões, padrões de resposta e quesitos com base nessas evidências;
4. comparar a questão gerada com um corpus de questões preexistentes;
5. atribuir um score de qualidade entre 0 e 100;
6. atribuir uma confiança à avaliação;
7. bloquear questões com falhas jurídicas críticas, independentemente do score;
8. permitir regeneração controlada e revisão humana;
9. registrar toda a proveniência necessária para auditoria e reprodução.

O score histórico não deverá premiar simples semelhança. As questões preexistentes
servirão para calibrar estilo, dificuldade e estrutura, além de detectar duplicação.
A qualidade jurídica continuará sendo determinada principalmente por fundamentação,
coerência, respondibilidade e ausência de alucinações.

---

## 2. Resultado esperado

O fluxo final deverá ser:

```mermaid
flowchart LR
    A["Disciplina e parâmetros"] --> B["OpenClaw Research Agent"]
    B --> C["Descoberta de fontes"]
    C --> D["Recuperação e verificação oficial"]
    D --> E["EvidenceBundle imutável"]
    E --> F["Question Crew"]
    F --> G["Answer Crew"]
    G --> H["Geração de quesitos"]
    H --> I["Quality Scoring"]
    J["Corpus histórico versionado"] --> I
    I --> K{"Publication Gate"}
    K -->|Apta| L["Questão publicável"]
    K -->|Revisar| M["Regeneração ou revisão humana"]
    K -->|Inaceitável| N["Rejeição"]
```

Responsabilidades:

- **OpenClaw:** pesquisa, browser, MCPs, APIs e agendamento.
- **OpenRouter:** gateway principal dos modelos de pesquisa, geração e avaliação.
- **CrewAI:** geração da questão, padrão de resposta e quesitos.
- **Supabase/Qdrant:** documentos jurídicos, evidências, embeddings e corpus histórico.
- **Código determinístico:** normalização, regras estruturais, gates e auditoria.
- **LLM-as-judge:** avaliação semântica estruturada, sem poder para desativar gates.

---

## 3. Restrições e princípios obrigatórios

### 3.1. Regras técnicas do repositório

- Seguir `AGENTS.md`.
- Python 3.12+ com type hints.
- Pydantic V2 para contratos e modelos.
- Funções pequenas e focadas.
- Preferir `async/await` para I/O.
- Executar Ruff e testes antes de concluir cada fase.
- Preservar alterações preexistentes não relacionadas.
- Não apagar ou sobrescrever outputs do usuário.
- Usar branch Gitflow, preferencialmente `feature/legal-quality-scoring`.

### 3.2. Regras de segurança jurídica

- Nenhum snippet de busca poderá receber status de fonte verificada.
- Nenhum conteúdo simulado poderá alcançar o gerador.
- A seleção do documento-âncora deverá acontecer antes da geração.
- Toda afirmação material deverá apontar para evidência recuperada.
- O LLM não poderá transformar uma fonte secundária em fonte oficial.
- Resultados agregados de APIs comerciais deverão ser confirmados em fonte oficial
  sempre que forem usados como fundamento jurídico.
- Casos reais usados como inspiração deverão ser anonimizados no enunciado.
- Falha em um gate bloqueante não poderá ser compensada por um score alto.
- O modelo avaliador não poderá alterar diretamente a questão nem o EvidenceBundle.

### 3.3. Regra de reprodutibilidade

Cada execução deverá registrar:

- versão do pipeline;
- versão da política de score;
- versão do benchmark;
- modelos usados;
- parâmetros dos modelos;
- queries de pesquisa;
- URLs consultadas;
- timestamps de recuperação;
- hashes dos documentos;
- IDs das evidências;
- IDs das questões históricas usadas na comparação;
- resultados de cada validador;
- custo, tokens e duração quando disponíveis.

---

## 4. Arquitetura-alvo

### 4.1. Etapas do novo fluxo

O `QuestaoFlow` deverá evoluir para:

```text
1. inicializar_fluxo
2. pesquisar_e_verificar_fontes
3. construir_evidence_bundle
4. selecionar_documento_ancora
5. gerar_questao_base
6. gerar_respostas_avaliacao
7. gerar_quesitos_especificos
8. executar_quality_scoring
9. aplicar_publication_gate
10. persistir_resultado
```

O estágio de pesquisa deve ser concluído antes que a Question Crew receba permissão
para gerar conteúdo.

### 4.2. Componentes sugeridos

```text
src/oral_question_generation/
├── benchmarks/
│   ├── __init__.py
│   ├── metrics.py
│   └── runner.py
├── models/
│   ├── evidence.py
│   ├── quality_score.py
│   └── reference_question.py
├── repositories/
│   ├── evidence_repository.py
│   └── reference_question_repository.py
├── research/
│   ├── __init__.py
│   ├── evidence_builder.py
│   ├── orchestrator.py
│   ├── source_verifier.py
│   └── sources/
│       ├── datajud.py
│       ├── lexml.py
│       └── stj_open_data.py
├── validation/
│   ├── __init__.py
│   ├── coherence_scorer.py
│   ├── evidence_scorer.py
│   ├── historical_comparator.py
│   ├── llm_judge.py
│   ├── publication_gate.py
│   ├── question_design_scorer.py
│   ├── score_aggregator.py
│   └── structural_scorer.py
└── flow/
    └── questao_flow.py
```

Essa estrutura é uma orientação. O agente pode ajustá-la se encontrar uma divisão
mais coerente com os módulos existentes, desde que preserve separação entre
pesquisa, geração, scoring e gate.

---

## 5. Contratos de dados

### 5.1. Evidência individual

Implementar modelo equivalente a:

```python
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


class EvidenceItem(BaseModel):
    evidence_id: str
    source_type: Literal[
        "judgment",
        "statute",
        "process_metadata",
        "official_news",
        "secondary",
    ]
    authority_level: Literal[
        "official_primary",
        "official_metadata",
        "secondary",
    ]
    tribunal: str | None = None
    process_number: str | None = None
    decision_date: date | None = None
    publication_date: date | None = None
    judging_body: str | None = None
    rapporteur: str | None = None
    official_url: HttpUrl
    title: str
    full_text: str
    sha256: str
    retrieved_at: datetime
    verification_status: Literal[
        "discovered",
        "retrieved",
        "identity_verified",
        "content_verified",
        "rejected",
    ]
    supported_claims: list[str] = Field(default_factory=list)
    metadata: dict[str, object] = Field(default_factory=dict)
```

### 5.2. Pacote de evidências

```python
class EvidenceBundle(BaseModel):
    bundle_id: str
    discipline: str
    research_query: str
    anchor_evidence_id: str
    items: list[EvidenceItem]
    rejected_items: list[EvidenceItem] = Field(default_factory=list)
    generated_at: datetime
    research_model: str
    policy_version: str
```

Invariantes:

- `anchor_evidence_id` deve apontar para um item existente.
- O item-âncora deve possuir `authority_level="official_primary"`.
- O item-âncora deve possuir `verification_status="content_verified"`.
- O bundle deve possuir ao menos uma fonte oficial primária.
- Bundle inválido não pode ser passado à Question Crew.

### 5.3. Questão histórica

```python
class ReferenceQuestion(BaseModel):
    reference_id: str
    discipline: str
    support_text: str
    questions: list[str]
    expected_answer: str | None = None
    criteria: list[dict[str, object]] = Field(default_factory=list)
    difficulty: str | None = None
    source: str | None = None
    year: int | None = None
    human_quality_level: Literal["A", "B", "C"] | None = None
    tags: list[str] = Field(default_factory=list)
    fingerprint: str
    embedding_model: str | None = None
    embedding: list[float] | None = None
```

Classificação:

- **A:** exemplar positivo validado.
- **B:** útil para comparação, mas não como padrão ideal.
- **C:** somente para detecção de duplicação ou casos negativos.

### 5.4. Relatório de qualidade

```python
class GateResult(BaseModel):
    gate_id: str
    passed: bool
    blocking: bool
    reason: str | None = None
    evidence: list[str] = Field(default_factory=list)


class DimensionScore(BaseModel):
    dimension: str
    score: float = Field(ge=0, le=100)
    confidence: float = Field(ge=0, le=1)
    findings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


class QuestionQualityReport(BaseModel):
    score_version: str
    benchmark_version: str
    quality_score: int = Field(ge=0, le=100)
    raw_quality_score: float = Field(ge=0, le=100)
    confidence_score: float = Field(ge=0, le=1)
    verdict: Literal["apta", "revisar", "inaceitavel"]
    dimensions: list[DimensionScore]
    gates: list[GateResult]
    nearest_reference_questions: list[dict[str, object]]
    unsupported_claims: list[dict[str, object]]
    recommendations: list[str]
    evaluator_models: list[str]
    created_at: datetime
```

---

## 6. Sistema de score

### 6.1. Fórmula inicial

```text
score_bruto =
    0,25 × fundamentacao
  + 0,20 × coerencia
  + 0,20 × perguntas
  + 0,15 × enunciado
  + 0,10 × resposta_quesitos
  + 0,10 × comparacao_historica
```

Os pesos são provisórios até a calibração humana.

| Dimensão | Peso |
|---|---:|
| Fundamentação e fidelidade factual | 25% |
| Coerência e respondibilidade | 20% |
| Qualidade das perguntas | 20% |
| Qualidade do enunciado | 15% |
| Padrão de resposta e quesitos | 10% |
| Comparação histórica e originalidade | 10% |

### 6.2. Fundamentação e fidelidade factual

Avaliar:

- presença e validade do EvidenceBundle;
- fonte primária oficial;
- identidade do julgado;
- fidelidade ao documento-âncora;
- cobertura das afirmações materiais;
- citações verificadas;
- mistura de fontes;
- contradições com a evidência;
- atualidade e datas;
- distinção entre metadado processual e fundamento jurídico.

Reaproveitar e ampliar:

- `utils/citation_validator.py`;
- `utils/document_scope_validator.py`;
- `models/rag_references.py`;
- `models/inaceitabilidade.py`.

### 6.3. Coerência e respondibilidade

Avaliar:

- relação enunciado–pergunta;
- relação pergunta–evidência;
- relação pergunta–resposta;
- relação pergunta–quesito;
- cobertura dos fatos relevantes;
- ausência de contradições;
- ausência de extrapolação;
- respondibilidade integral das duas perguntas.

O overlap lexical do `coherence_validator` deverá ser mantido apenas como feature
auxiliar.

### 6.4. Qualidade das perguntas

Avaliar critérios derivados dos prompts:

- exatamente duas perguntas;
- 30–100 palavras por pergunta;
- perguntas abertas;
- clareza e precisão;
- relação direta com o cenário;
- ausência de artigos, temas, súmulas e respostas embutidas;
- progressão de dificuldade;
- diversidade sem troca de regime jurídico;
- pertinência à disciplina;
- perspectiva institucional somente quando sustentada;
- potencial de resposta oral argumentativa.

### 6.5. Qualidade do enunciado

Avaliar:

- 200–400 palavras;
- cenário autossuficiente;
- realismo;
- cronologia compreensível;
- fatos juridicamente úteis;
- neutralidade;
- ausência de spoilers;
- ausência de termos internos;
- ausência de conclusões jurídicas;
- anonimização;
- adaptação suficiente de casos reais.

### 6.6. Padrão de resposta e quesitos

Avaliar:

- cobertura das duas perguntas;
- aderência às evidências;
- referências verificadas;
- estrutura didática;
- ausência de conteúdo externo;
- quesitos observáveis e graduáveis;
- correspondência pergunta–resposta–quesito;
- qualidade dos conceitos 0/1/2.

### 6.7. Comparação histórica e originalidade

Divisão:

- 6 pontos: aderência ao perfil das melhores questões históricas;
- 4 pontos: originalidade.

Usar:

- embeddings;
- comparação lexical;
- MinHash ou n-grams;
- features estruturais;
- comparação pareada por LLM;
- vizinhos da mesma disciplina e faixa de dificuldade.

Thresholds iniciais:

```text
similaridade semântica < 0,80  → original
0,80–0,88                      → revisar
0,88–0,93                      → provável derivação
> 0,93                         → possível duplicação, bloquear
```

Esses thresholds devem ser calibrados com o corpus real.

---

## 7. Gates de publicação

Implementar gates independentes do score.

### 7.1. Gates bloqueantes

- `evidence_bundle_missing`
- `official_primary_source_missing`
- `anchor_missing`
- `anchor_not_verified`
- `unsupported_legal_citation`
- `unsupported_material_claim`
- `evidence_contradiction`
- `mixed_judgments`
- `question_out_of_scope`
- `second_question_scope_drift`
- `simulated_web_result`
- `spoiler_in_statement`
- `personal_data_not_anonymized`
- `probable_duplicate`
- `invalid_question_count`
- `invalid_structured_output`
- `essential_fallback_used`

### 7.2. Veredictos

```text
qualquer gate bloqueante        → inaceitavel
score < 70                      → inaceitavel
70 <= score < 85                → revisar
score >= 85 e sem gates         → apta
confidence_score < 0,70         → revisão humana obrigatória
```

Enquanto a calibração não estiver concluída, `apta` não deve significar publicação
automática.

---

## 8. Avaliação híbrida

### 8.1. Validação determinística

Responsável por:

- formato;
- contagens;
- termos proibidos;
- citações;
- hashes;
- IDs;
- presença de evidências;
- duplicação lexical;
- gates objetivos.

### 8.2. Avaliação semântica

Responsável por:

- similaridade histórica;
- redundância entre perguntas;
- mudança de assunto;
- cobertura semântica;
- respondibilidade;
- similaridade pergunta–evidência;
- alinhamento resposta–pergunta.

### 8.3. LLM-as-judge

Requisitos:

- usar OpenRouter;
- temperatura zero;
- modelo e versão fixados;
- modelo de família diferente do gerador;
- output Pydantic estruturado;
- não permitir ferramentas de escrita;
- não permitir alteração do EvidenceBundle;
- registrar prompt versionado;
- armazenar justificativas curtas e evidências.

Usar segundo avaliador somente quando:

- confiança baixa;
- score próximo de 70 ou 85;
- divergência relevante entre sinais;
- possível falha factual;
- possível duplicação ambígua.

O segundo avaliador atua como adjudicador, não como média automática.

---

## 9. Fontes e OpenClaw

### 9.1. Escopo obrigatório até 26 de agosto

- OpenClaw configurado com OpenRouter.
- OpenRouter web search/fetch para descoberta.
- Dados Abertos do STJ.
- API Pública DataJud.
- LexML.
- MCP jurídico próprio, somente leitura.
- Browser isolado para páginas oficiais não cobertas por API.

### 9.2. MCP jurídico

Ferramentas mínimas:

```text
search_stj_acordaos
search_datajud_processes
search_lexml
fetch_official_document
extract_official_pdf
verify_case_identity
verify_norm_status
build_evidence_bundle
get_evidence_bundle
```

Requisitos:

- allowlist de domínios;
- chaves mantidas no host;
- sem ferramentas destrutivas;
- schemas estruturados;
- timeouts e retries limitados;
- cache;
- auditoria;
- hash dos documentos;
- distinção entre descoberta, recuperação e verificação.

### 9.3. Fontes secundárias

TJDFT, Escavador, Judit, Digesto, Exa, Tavily e Firecrawl são extensões. Podem
ser adicionados se o escopo obrigatório estiver estável antes de 21 de agosto.

---

## 10. Corpus histórico e benchmark

### 10.1. Importação

Criar importador idempotente com:

- validação Pydantic;
- normalização de texto;
- deduplicação;
- fingerprint;
- identificação de disciplina;
- tags;
- embeddings;
- relatório de erros;
- modo dry-run.

### 10.2. Divisão do benchmark

Para 16 disciplinas:

- 4 questões por disciplina para calibração: 64;
- 2 questões por disciplina para holdout: 32;
- total: 96 questões.

Cada questão deverá receber duas avaliações jurídicas independentes. Diferença
superior a 15 pontos exige adjudicação.

O split deve ser feito por tema e documento de origem. Não dividir aleatoriamente
questões quase idênticas entre calibração e teste.

### 10.3. Critérios de calibração

- Correlação de Spearman score automático × humano ≥ 0,70.
- Erro absoluto médio ≤ 10 pontos.
- Acerto em comparações pareadas ≥ 75%.
- Zero aprovação de mutação factual crítica.
- Concordância humana preferencialmente κ ≥ 0,60.

Se a correlação ficar abaixo de 0,65, entregar em `shadow mode`.

---

## 11. Persistência

Tabelas sugeridas:

```text
evidence_items
evidence_bundles
reference_questions
reference_question_embeddings
human_quality_annotations
quality_evaluation_runs
quality_dimension_scores
quality_gate_results
benchmark_versions
```

Requisitos:

- migrations versionadas;
- índices por disciplina, fonte, processo e fingerprint;
- unicidade por hash quando aplicável;
- isolamento de benchmark holdout;
- política clara de retenção;
- nenhuma chave de API persistida nas tabelas.

---

## 12. API

Endpoints sugeridos:

```text
POST /research
POST /questions/generate
POST /questions/{id}/validate
POST /questions/{id}/regenerate
GET  /questions/{id}/quality-report
POST /benchmarks/run
GET  /benchmarks/{run_id}
```

### 12.1. Regras

- Operações externas e LLM devem ser assíncronas.
- Jobs longos devem retornar `job_id`.
- Erros de pesquisa não podem virar sucesso com fallback fictício.
- `validate` deve ser idempotente para a mesma versão de inputs.
- `regenerate` deve aceitar feedback estruturado do QualityReport.
- Limite de duas regenerações automáticas.

---

## 13. Observabilidade

Registrar por execução:

- `request_id`;
- `question_id`;
- `bundle_id`;
- queries;
- fontes;
- número de documentos;
- documento-âncora;
- score por dimensão;
- gates;
- vizinhos históricos;
- modelos;
- tokens;
- custo estimado;
- latência por estágio;
- quantidade de regenerações;
- veredicto final.

Métricas recomendadas:

- taxa de questões aptas;
- taxa de bloqueio por gate;
- taxa de revisão humana;
- distribuição de score por disciplina;
- custo médio por questão;
- latência p50/p95;
- correlação automática × humana;
- taxa de duplicação;
- fontes com maior índice de falha.

---

## 14. Plano de testes

### 14.1. Unitários

Cobrir:

- modelos Pydantic;
- fórmula e pesos;
- thresholds;
- gates;
- fingerprints;
- normalização;
- anonimização;
- deduplicação;
- agregação;
- confiança;
- serialização;
- casos sem campos opcionais.

Meta: cobertura mínima de 90% nos novos módulos de validação.

### 14.2. Testes de mutação jurídica

Criar fixtures válidas e mutações:

- artigo inexistente;
- número processual alterado;
- precedente de outro tribunal;
- citação ausente da evidência;
- segunda pergunta fora do escopo;
- spoiler;
- resposta desconectada;
- quesito externo;
- resultado web simulado;
- dado pessoal não anonimizado;
- cópia histórica;
- mistura de dois julgados.

Critério: 100% das mutações críticas devem ser bloqueadas.

### 14.3. Contrato

Cobrir:

- DataJud;
- STJ;
- LexML;
- OpenRouter;
- MCP jurídico;
- OpenClaw/browser.

Usar fixtures sanitizadas. A suíte normal não deve depender da rede.

### 14.4. Integração

Cobrir:

- fonte → EvidenceItem;
- EvidenceItems → EvidenceBundle;
- bundle → Question Crew;
- questão → QualityReport;
- corpus → nearest neighbors;
- gates → veredicto;
- regeneração;
- persistência;
- endpoints.

### 14.5. End-to-end

- 3 questões por disciplina;
- 48 execuções completas;
- ao menos 1 cenário de fonte insuficiente por disciplina;
- falha de API;
- timeout;
- duas regenerações;
- comparação de custo e duração.

### 14.6. Não funcionais

- testes de concorrência;
- timeout e retry;
- circuit breaker;
- limites de custo;
- segurança de secrets;
- prompt injection em páginas web;
- SSRF;
- isolamento do browser;
- estabilidade de score;
- rollback.

---

## 15. Backlog executável

### Épico A — Contratos e fundação

- [ ] Criar branch `feature/legal-quality-scoring`.
- [ ] Confirmar baseline dos testes.
- [ ] Criar modelos `EvidenceItem` e `EvidenceBundle`.
- [ ] Criar modelos de corpus histórico.
- [ ] Criar modelos de QualityReport e gates.
- [ ] Adicionar migrations.
- [ ] Adicionar testes unitários dos contratos.
- [ ] Documentar invariantes.

**Definition of Done**

- Modelos serializam e validam corretamente.
- Migrations aplicam e revertem.
- Testes novos e existentes passam.

### Épico B — Eliminar evidência fictícia

- [ ] Remover fallback web simulado de produção.
- [ ] Criar erro tipado para fonte indisponível.
- [ ] Diferenciar vazio, falha e timeout.
- [ ] Impedir geração sem fonte oficial.
- [ ] Testar comportamento fail-closed.

**Definition of Done**

- Nenhum resultado simulado alcança o flow.
- Falha de busca gera execução bloqueada e auditável.

### Épico C — Pesquisa jurídica

- [ ] Implementar cliente STJ Dados Abertos.
- [ ] Implementar cliente DataJud.
- [ ] Implementar cliente LexML.
- [ ] Implementar verificação de identidade.
- [ ] Implementar hash e cache.
- [ ] Implementar EvidenceBuilder.
- [ ] Implementar orquestrador de pesquisa.
- [ ] Adicionar testes de contrato com fixtures.

#### Incremento autorizado — seleção e enriquecimento jurisprudencial

- [x] Preservar a consulta jurisprudencial completa, sem truncá-la às duas
  primeiras palavras.
- [x] Recuperar os dez candidatos da primeira página do Jurisprudências.ai com
  uma única busca.
- [x] Aplicar filtros eliminatórios e ranking jurídico local antes de escolher
  um único documento-âncora.
- [x] Consultar pelo `lookup` os três candidatos melhor classificados e repetir
  o ranking sobre as ementas completas.
- [x] Enriquecer decisão do STJ somente por identidade exata no dataset oficial
  de íntegras, usando número de registro/processo e conferindo os metadados.
- [x] Manter a ementa original quando a íntegra exata não for localizada; nunca
  substituí-la por outro acórdão apenas tematicamente semelhante.
- [x] Manter desativado o cache de resultados entre questões.
- [x] Disponibilizar ao prompt um recorte amplo do único documento enriquecido,
  sem voltar ao limite anterior de 1.200 caracteres.
- [x] Cobrir consulta, ranking, lookup, vínculo exato e ausência de substituição
  temática com testes unitários offline.

#### Correção autorizada — relaxamento de consulta sem perda temática

- [x] Distinguir resposta vazia da API de descarte integral pelo ranking local.
- [x] Aplicar relaxamento progressivo somente quando a consulta original não
  produzir candidatos utilizáveis.
- [x] Normalizar antes da primeira chamada a saída do formulador que exceder a
  regra de expressão central mais dois qualificadores, evitando gastar cota
  com uma conjunção sabidamente excessiva.
- [x] Preservar a expressão técnica central e remover primeiro redundâncias e
  qualificadores excedentes, sem cair para o nome genérico da disciplina.
- [x] Direcionar Direito Constitucional ao índice do STF, em vez de manter o
  endpoint padrão do STJ para toda consulta jurisprudencial.
- [x] Limitar as tentativas e registrar cada consulta efetivamente enviada para
  auditoria e controle de cota.
- [x] Cobrir com testes offline a consulta original, o fallback bem-sucedido e
  a proibição de relaxamento tematicamente genérico.

#### Refinamento autorizado — roteamento jurisprudencial por competência

- [x] Substituir o roteamento binário por score determinístico de sinais do STF,
  STJ e cortes especializadas, usando a disciplina apenas como prior.
- [x] Dar precedência a classes processuais, parâmetro normativo e tipo de
  precedente qualificado sobre o nome da matéria.
- [x] Consultar uma segunda corte somente em controvérsia efetivamente mista e
  após ausência de candidato utilizável na corte primária.
- [x] Limitar a duas buscas totais por geração, combinando fallback de query e
  fallback de tribunal sem explosão combinatória.
- [x] Registrar scores, confiança, critérios, tribunal primário e fallback no
  JSON de auditoria.
- [x] Aplicar o mesmo roteador à ferramenta de jurisprudência usada pelas
  crews, mantendo a possibilidade de tribunal explícito como override.
- [x] Não acionar o fallback do STJ Dados Abertos quando o STJ não integrar a
  rota calculada.
- [x] Cobrir temas constitucionais, infraconstitucionais, tributários mistos e
  trabalhistas com testes unitários offline.

**Reconciliação do refinamento — 12/09/2026**

- 146 testes diretamente relacionados passaram.
- 440 dos 441 testes unitários coletáveis fora de `test_flow_integration.py`
  passaram; permanece somente a falha preexistente de coerência temática em
  `test_generation_context.py`.
- Ruff e a verificação de formatação passaram nos arquivos alterados.
- A rota real do STF foi validada com
  `"controle de constitucionalidade" omissão legislativa`: a busca respondeu
  HTTP 200 com um candidato e preservou 4/5 da cota diária.
- O lookup do candidato `AR 2106` recuperou 2.866 palavras, foi aceito pelo
  ranking com score 70/100 e confirmou aderência ao problema de omissão
  legislativa relativo ao reajuste anual de servidores públicos.

**Definition of Done do incremento**

- Uma busca produz até dez candidatos, mas somente o candidato vencedor segue
  como jurisprudência para geração.
- O vencedor é selecionado por aderência temática, enfrentamento do mérito,
  potencial pedagógico, qualidade do pronunciamento e atualidade.
- O enriquecimento oficial preserva a identidade documental e falha de forma
  segura para a ementa do Jurisprudências.ai.
- Testes relevantes e Ruff passam sem reativar cache ou ampliar o escopo para
  extratores genéricos e alterações dos níveis de evidência.

**Reconciliação de entrega — 11/09/2026**

- 135 testes diretamente relacionados passaram.
- 429 dos 430 testes unitários coletáveis fora de `test_flow_integration.py`
  passaram; a única falha restante é preexistente em coerência temática e não
  toca os arquivos deste incremento.
- A consulta problemática foi reproduzida na API real: o endpoint do STJ
  respondeu HTTP 200 com zero itens. A tentativa seguinte recebeu HTTP 429,
  confirmando que uma busca inicial excessiva também desperdiça a cota curta.
- O formulador agora reduz essa consulta antes da primeira chamada para
  `"controle de constitucionalidade" omissão legislativa`; entradas externas
  ainda contam com no máximo um fallback e cada tentativa aparece no debug.
- Direito Constitucional passou a consultar o índice do STF; a validação ao
  vivo desse endpoint ficou impedida pela cota já esgotada, e o roteamento foi
  coberto por testes offline de contrato.
- O caminho feliz foi validado contra JSON e ZIP reais do STJ: a identidade
  `numeroRegistro=202600315068` recuperou 2.983 palavras do mesmo documento.
- Ruff passou nos arquivos de pesquisa e testes alterados pelo incremento.
- A validação global permanece bloqueada por marcadores de conflito Git em
  `tests/test_flow_integration.py:307-359` e por três imports não usados em
  `questao_flow.py:11-13`, decorrentes da alteração local preexistente nesse
  arquivo.

**Definition of Done**

- Uma consulta produz bundle válido e rastreável.
- O bundle distingue fonte primária, metadado e fonte secundária.

### Épico D — OpenClaw e MCP

- [ ] Configurar OpenClaw com OpenRouter.
- [ ] Criar agente `legal-researcher`.
- [ ] Habilitar sandbox e browser dedicado.
- [ ] Criar MCP jurídico read-only.
- [ ] Configurar allowlist de ferramentas e domínios.
- [ ] Validar timeouts e secrets.
- [ ] Integrar saída ao EvidenceBuilder.

**Definition of Done**

- O agente consegue pesquisar sem acessar arquivos ou ferramentas fora do escopo.
- O MCP retorna somente schemas estruturados.

### Épico E — Corpus histórico

- [ ] Definir formato de entrada.
- [ ] Criar importador dry-run.
- [ ] Criar normalização e fingerprint.
- [ ] Gerar embeddings.
- [ ] Criar busca de vizinhos.
- [ ] Classificar A/B/C.
- [ ] Separar calibração e holdout.
- [ ] Testar deduplicação.

**Definition of Done**

- Importação é idempotente.
- Holdout não aparece na calibração.
- Vizinhos são filtráveis por disciplina.

### Épico F — Scorers determinísticos e semânticos

- [ ] Implementar `StructuralScorer`.
- [ ] Implementar `EvidenceScorer`.
- [ ] Implementar `CoherenceScorer`.
- [ ] Implementar `QuestionDesignScorer`.
- [ ] Implementar `HistoricalComparator`.
- [ ] Implementar detecção de duplicação.
- [ ] Implementar confiança.
- [ ] Criar testes de mutação.

**Definition of Done**

- Scores ficam entre 0 e 100.
- Toda dimensão retorna achados e recomendações.
- Mutações críticas são bloqueadas.

### Épico G — LLM judge e agregação

- [ ] Criar rubric versionada.
- [ ] Criar prompt de avaliação estruturado.
- [ ] Usar modelo diferente do gerador.
- [ ] Implementar adjudicação condicional.
- [ ] Implementar `ScoreAggregator`.
- [ ] Implementar `PublicationGate`.
- [ ] Persistir resultados.

**Definition of Done**

- Avaliador não pode desativar gate determinístico.
- Mesmos inputs versionados produzem resultado estável dentro da tolerância.

### Épico H — Integração no flow

- [ ] Mover seleção da âncora para antes da geração.
- [ ] Passar somente EvidenceBundle à Question Crew.
- [ ] Restringir ferramentas da Question/Answer Crew.
- [ ] Inserir scoring depois dos quesitos.
- [ ] Inserir publication gate.
- [ ] Implementar duas regenerações.
- [ ] Adaptar output final.
- [ ] Manter compatibilidade do `auditoria_qualidade`.

**Definition of Done**

- Pipeline end-to-end produz QualityReport.
- Questão bloqueada nunca aparece como publicável.

### Épico I — API e observabilidade

- [ ] Criar endpoints.
- [ ] Criar jobs assíncronos.
- [ ] Adicionar logs estruturados.
- [ ] Adicionar métricas de custo e latência.
- [ ] Criar endpoint de relatório.
- [ ] Documentar exemplos.

**Definition of Done**

- API documentada no OpenAPI.
- Logs ligam request, bundle, questão e score.

### Épico J — Calibração e release

- [ ] Anotar 96 questões.
- [ ] Calcular concordância humana.
- [ ] Calibrar pesos.
- [ ] Executar holdout.
- [ ] Congelar `score_version`.
- [ ] Executar 48 testes E2E.
- [ ] Executar segurança e performance.
- [ ] Preparar rollback.
- [ ] Homologar release candidate.

**Definition of Done**

- Critérios quantitativos atingidos ou shadow mode ativado.
- Documentação e handoff concluídos.

---

## 16. Cronograma

| Período | Atividades | Entregável |
|---|---|---|
| 26–28 jul | Escopo, rubric, contratos e inventário do corpus | Especificação e schemas |
| 29 jul–2 ago | EvidenceBundle, corpus, migrations, remoção de simulações e clientes oficiais | Fundação probatória |
| 3–7 ago | Scorers determinísticos, semânticos, gates e testes | Scoring engine v1 |
| 8–12 ago | LLM judge, agregador, confiança, relatório e API | Avaliador híbrido |
| 13–17 ago | OpenClaw, MCP e integração no QuestaoFlow | Pipeline end-to-end |
| 18–21 ago | Anotação humana, calibração, holdout e mutações | Score v1 congelado |
| 22–24 ago | E2E das 16 disciplinas, segurança, performance e documentação | Release candidate |
| 25 ago | Homologação, correções, rollback e ensaio | RC aprovado |
| 26 ago | Implantação, smoke test e handoff | Versão 1.0 entregue |

Marcos:

- **2 de agosto:** nenhum resultado simulado alcança o gerador.
- **7 de agosto:** scoring determinístico e gates operacionais.
- **12 de agosto:** QualityReport completo.
- **17 de agosto:** fluxo end-to-end.
- **21 de agosto:** pesos e thresholds congelados.
- **25 de agosto:** release candidate aprovado.
- **26 de agosto:** entrega.

---

## 17. Critérios finais de aceite

- [ ] Toda questão possui EvidenceBundle válido ou é bloqueada.
- [ ] Nenhuma citação não verificada pode ser publicada.
- [ ] Nenhuma fonte simulada pode alcançar a geração.
- [ ] Documento-âncora é definido antes da geração.
- [ ] Score apresenta dimensões e justificativas.
- [ ] Confidence score é apresentado separadamente.
- [ ] Questões históricas próximas são registradas.
- [ ] Duplicações são bloqueadas.
- [ ] Benchmark é versionado.
- [ ] Holdout permanece isolado.
- [ ] Todas as mutações críticas são bloqueadas.
- [ ] Testes existentes continuam passando.
- [ ] Ruff passa.
- [ ] As 16 disciplinas possuem teste end-to-end.
- [ ] Custos, tokens, fontes e latência são registrados.
- [ ] Regeneração é limitada a duas tentativas.
- [ ] Existe processo de revisão humana.
- [ ] Existe rollback documentado.
- [ ] Shadow mode é ativado se a calibração mínima não for atingida.

---

## 18. Riscos e mitigação

| Risco | Impacto | Mitigação |
|---|---|---|
| Corpus histórico sem qualidade uniforme | Score enviesado | Classificação A/B/C e dupla anotação |
| Poucas questões por disciplina | Calibração fraca | Shadow mode e expansão posterior |
| APIs judiciais instáveis | Pesquisa incompleta | Cache, retries, circuit breaker e browser oficial |
| LLM judge favorecer seu próprio estilo | Score enviesado | Modelo de família diferente e holdout humano |
| Similaridade premiar cópia | Duplicação | Originalidade separada e gate de duplicação |
| Documento oficial sem inteiro teor | Fundamentação insuficiente | Não promover metadado a fonte primária |
| Prazo comprimido | Entrega incompleta | Fixar escopo obrigatório e postergar extensões |
| Falta de revisores jurídicos | Calibração inválida | Entregar em shadow mode |
| Prompt injection em páginas | Ação indevida | Browser isolado, read-only e allowlist |

---

## 19. Premissas de equipe

O cronograma pressupõe:

- 1 engenheiro backend/IA em dedicação integral;
- 1 especialista jurídico por aproximadamente 20 horas semanais;
- 1 segundo revisor para dupla anotação;
- apoio parcial de QA/DevOps.

Se o trabalho for executado por uma única pessoa sem revisão jurídica, o motor
técnico pode ser entregue, mas o score deverá permanecer em shadow mode.

---

## 20. Instrução de execução para agente de código

Usar este documento como backlog normativo. Para cada épico:

1. inspecionar os arquivos existentes antes de editar;
2. preservar alterações não relacionadas;
3. implementar primeiro os contratos e testes;
4. fazer alterações pequenas e revisáveis;
5. executar os testes relevantes;
6. executar Ruff;
7. atualizar este checklist apenas após evidência de conclusão;
8. registrar decisões arquiteturais que desviem deste plano;
9. não avançar sobre gates críticos usando mocks silenciosos ou fallbacks fictícios;
10. interromper e documentar bloqueios externos reais.

Comandos de verificação:

```bash
pytest -m unit
pytest -m "not integration"
pytest tests/test_citation_validator.py
pytest tests/test_document_scope_validator.py
ruff check .
ruff format --check .
```

Antes da entrega:

```bash
pytest
ruff check .
ruff format --check .
```

---

## 21. Decisão arquitetural final

O score mede qualidade relativa e permite comparação. Os gates protegem contra
falhas jurídicas absolutas.

Uma questão estilisticamente excelente não poderá compensar:

- fonte falsa;
- citação inventada;
- julgado não verificado;
- pergunta sem lastro;
- mistura de precedentes;
- dado pessoal indevido;
- duplicação.

A composição final recomendada é:

```text
OpenClaw
  + OpenRouter
  + MCP jurídico read-only
  + APIs oficiais
  + EvidenceBundle
  + CrewAI
  + corpus histórico versionado
  + scoring híbrido
  + publication gates determinísticos
```
