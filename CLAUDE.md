# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Sistema de geração automatizada de questões jurídicas orais para concursos públicos brasileiros. Uses CrewAI multi-agent orchestration with RAG (Supabase vectors) to generate legally-grounded exam questions across 16 legal disciplines.

## Diagramas de referência

`docs/diagramas/` é o mapa vigente do sistema (abrir `docs/diagramas/index.html` no navegador):

| Arquivo | Cobre |
|---|---|
| `macro-geracao.html` | os 8 passos do `QuestaoFlow`, o que cada um grava no estado, o que aborta e o que vira flag |
| `micro-agentes-ia.html` | as 4 chamadas de LLM: entradas, ferramentas, limites de chamada, saídas |
| `sistema-completo.html` | API, container, serviços externos, onde o estado fica, deploy |

A seção **Architecture** abaixo é um resumo antigo. Quando ela e os diagramas divergirem, valem os diagramas.

Regras para agentes de codificação:

1. **Consultar antes de mexer.** Antes de qualquer tarefa que toque `flow/`, `crews/`, `tools/`, `research/`, `validation/`, `context_preparer.py`, `gerador_quesitos_llm.py`, `formatador_deterministico.py`, `api.py`, `config/llm_config.py`, `Dockerfile`, `docker-compose.yml`, `scripts/entrypoint.sh`, `db/` ou `.github/`, ler o diagrama correspondente.
2. **Não alterar, sem pedido explícito, o que os diagramas mostram:** ordem e número de passos do flow; o que aborta e o que vira flag; agentes, prompts (`agents.yaml`, `tasks.yaml`), modelos, ferramentas e limites de chamada; fontes jurídicas; rotas da API; infraestrutura e deploy. Os próprios arquivos de `docs/diagramas/` também só mudam com pedido.
3. **Se a tarefa tornar uma dessas mudanças necessária, parar e pedir aprovação antes.** Explicar em linguagem simples, em 2 a 4 linhas: o que muda, por que a tarefa exige isso e qual diagrama será afetado. Implementar só depois do “sim”.
4. **Depois de uma mudança aprovada, atualizar o diagrama afetado no mesmo commit**, incluindo a linha “Retrato de `main @ <commit>`”.
5. **Se diagrama e código divergirem, o código vale.** Avisar o usuário e perguntar se o diagrama deve ser atualizado; nunca mudar o código para bater com o desenho.
6. Tarefas pedidas que não alteram nada do que os diagramas mostram (refatoração sem efeito no fluxo, testes, logs, correção que preserva o comportamento desenhado) seguem o fluxo normal, sem aprovação extra.

## Commands

```bash
# Install (editable mode)
pip install -e .

# Run question generation (CLI)
kickoff                    # or: run_crew
python -m oral_question_generation.run

# Run API server
uvicorn oral_question_generation.api:app --host 0.0.0.0 --port 8000

# Tests
pytest                                    # all tests (verbose by default via pytest.ini)
pytest -m unit                            # unit tests only
pytest -m "not integration"               # skip integration tests
pytest tests/test_api.py                  # single test file
pytest tests/test_api.py::test_name -v    # single test

# Docker
docker-compose up
```

## Architecture

**Execution pipeline** (3 stages, orchestrated by `QuestaoFlow` via CrewAI Flow):

1. **QuestionCrew** (`crews/question_crew/`) — AI agent generates 2 questions + support text (200-400 words) for a given legal discipline. Uses RAG (mandatory) and web search tools.
2. **AnswerCrew** (`crews/answer_crew/`) — AI agent produces answer patterns (600-800 words per question) grounded in the generated question. Same tool setup.
3. **Deterministic Formatting** — `formatador_deterministico.py` assembles the final `QuestaoJuridica` JSON with quesitos (evaluation criteria), metadata, validation flags, and RAG references.

**Key flow:** `FlowManager.executar_fluxo_completo()` → `QuestaoFlow` (structured state via Pydantic `QuestaoFlowState`) → crews → formatting → `FlowOutput`

**Entry points:** `main.py` (interactive CLI), `api.py` (FastAPI REST), `run.py` (direct execution)

## Source Layout

```
src/oral_question_generation/
├── config/          # MATERIAS dict, LLM model definitions (OpenRouter)
├── crews/           # CrewAI agents + YAML configs (agents.yaml, tasks.yaml)
├── flow/            # QuestaoFlow (CrewAI Flow + structured state), FlowManager
├── models/          # Pydantic V2 models (flow state, crew outputs, final output, error flags)
├── tools/           # Resilient tool wrappers (Supabase vector RAG, web search)
├── utils/           # Validators, context extraction, crew helpers, caching
└── log_utils/       # FlowLogger (structured logging)
```

## Key Conventions

- **LLMs via OpenRouter** — all models configured in `config/llm_config.py`, default is `gemini_flash`. LLM instances are CrewAI `LLM` objects with OpenRouter base URL.
- **Crew config in YAML** — agent roles/goals and task descriptions live in `crews/*/config/{agents,tasks}.yaml`, not in Python code.
- **Resilient tools** — `tools/resilient_tools.py` wraps RAG and web search with graceful degradation. The flow continues even when tools fail; errors are tracked in `ExecutionFlags`.
- **Structured state** — `QuestaoFlowState` (Pydantic) is the single source of truth during flow execution. Access via `self.state.field`, serialize via `model_dump()`.
- **Error tracking** — `ExecutionFlags` + `ErrorSource` + `ErrorSeverity` track all failures. These are embedded in the final JSON output for observability.

## Environment Setup

Requires `.env` file (see `.env-example`):
- `OPENROUTER_API_KEY` — **required** (LLM access)
- `SUPABASE_URL` + `SUPABASE_SERVICE_KEY` — for RAG vector search
- `SERPER_API_KEY` — optional (web search)
- `OPENAI_API_KEY` — optional

## Test Markers

Defined in `pytest.ini`: `unit`, `integration`, `slow`, `crew`, `flow`, `api`, `validation`, `performance`

## Git Workflow

Gitflow: `main` ← `develop` ← `feature/*`, `release/*`, `hotfix/*`
