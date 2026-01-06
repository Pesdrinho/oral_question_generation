# Plano de Commits - Sistema RAG Segmentado por Disciplina

Este documento descreve a sequência de commits organizados para a branch `develop`.

## Estrutura dos Commits

### Commit 1: Reorganização da estrutura do projeto
**Tipo:** `refactor`

**Arquivos:**
- `.gitignore` (atualizado)
- `README.md` (atualizado)
- `requirements.txt` (atualizado)
- `pyproject.toml` (novo)
- `pytest.ini` (novo)
- `Dockerfile` (novo)
- `docker-compose.yml` (novo)
- `.env-example` (novo)
- `diagnostic.py` (novo)
- `debug_container.py` (novo)
- Remoção de `oral_question_generation/` (estrutura antiga)
- Adição de `src/` e `tests/` (nova estrutura)
- Remoção de arquivos de documentação obsoletos

**Descrição:**
Reorganização completa da estrutura do projeto, movendo código da pasta `oral_question_generation/` para a nova estrutura `src/` e atualizando todas as configurações relacionadas.

---

### Commit 2: Sistema RAG segmentado por disciplina
**Tipo:** `feat`

**Arquivos:**
- `scripts/setup_docs_structure.py` (novo)
- `scripts/chunking_pipeline.py` (novo/atualizado)
- `scripts/clear_vector_store.py` (novo)
- `scripts/test_chunking.py` (novo)
- `scripts/test_rag.py` (novo)
- `src/docs/` (nova estrutura de pastas)

**Descrição:**
Implementação do sistema RAG segmentado por disciplina, incluindo:
- Script para criar estrutura de pastas por disciplina
- Pipeline de chunking com suporte a múltiplas disciplinas
- Script de limpeza do vector store
- Estrutura de pastas organizadas por disciplina
- Metadados de disciplina nos chunks

---

### Commit 3: Melhorias na busca vetorial com filtro por disciplina
**Tipo:** `feat`

**Arquivos:**
- `src/oral_question_generation/tools/supabase_vector_tool.py` (atualizado)
- `src/oral_question_generation/flow/questao_flow.py` (atualizado)

**Descrição:**
Adição de filtro automático por disciplina na busca vetorial:
- Campo `disciplina` no input da busca
- Filtro automático nas queries RPC
- Obtenção automática da disciplina do contexto
- Integração com o flow para passar disciplina às tools

---

### Commit 4: Atualização de configurações dos agents
**Tipo:** `feat`

**Arquivos:**
- `src/oral_question_generation/crews/answer_crew/config/agents.yaml` (atualizado)
- `src/oral_question_generation/crews/question_crew/config/agents.yaml` (atualizado)

**Descrição:**
Reforço das instruções sobre uso obrigatório da busca RAG:
- Seção sobre obrigatoriedade da busca RAG no Answer Crew
- Instruções sobre filtro automático por disciplina
- Uso opcional de RAG no Question Crew para inspiração
- Ênfase em respostas fidedignas baseadas na base de conhecimento

---

### Commit 5: Correções no chunking pipeline
**Tipo:** `fix`

**Arquivos:**
- `scripts/chunking_pipeline.py` (correções)

**Descrição:**
Correções na verificação de duplicatas e melhorias no tratamento de erros:
- Correção do método `check_exists()` para verificar hash específico
- Opção `--skip-duplicate-check` para testes
- Melhor tratamento de erros na inserção
- Fallback quando coluna `content_hash` não existe

---

## Arquivos Não Commitados (intencionalmente)

Os seguintes arquivos/diretórios **NÃO** devem ser commitados (já estão no `.gitignore`):
- `debug_logs/` - Logs de debug temporários
- `outputs/` - Outputs de execução (exceto exemplos)
- `logs/` - Logs do sistema

---

## Execução

Para executar a organização automática dos commits:

```bash
./scripts/organize_commits.sh
```

Ou execute os commits manualmente seguindo a ordem acima.

---

## Verificação

Após executar os commits, verifique:

```bash
# Ver histórico dos últimos commits
git log --oneline -6

# Ver diferenças antes do push
git diff origin/develop

# Ver status
git status
```

---

## Push

Quando estiver satisfeito com os commits:

```bash
git push origin develop
```

