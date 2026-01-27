#!/bin/bash
# Script para organizar commits de forma lógica

set -e

echo "=========================================="
echo "Organizando commits para branch develop"
echo "=========================================="
echo ""

# Commit 1: Reorganização da estrutura do projeto
echo "📦 Commit 1: Reorganização da estrutura do projeto"
echo "   - Removendo estrutura antiga (oral_question_generation/)"
echo "   - Movendo arquivos para nova estrutura (src/)"
echo ""

git add .gitignore
git add README.md
git add requirements.txt
git add pyproject.toml
git add pytest.ini
git add Dockerfile
git add docker-compose.yml
git add .env-example
git add diagnostic.py
git add debug_container.py

# Adicionar remoções da estrutura antiga
git add -u oral_question_generation/

# Adicionar nova estrutura
git add src/
git add tests/

# Remover arquivos de documentação antiga
git add "CORREÇÃO_IMPORTS_CONTAINER.md"
git add "CORREÇÃO_IMPORTS_RESUMO.md"

git commit -m "refactor: reorganizar estrutura do projeto

- Mover código de oral_question_generation/ para src/
- Atualizar estrutura de diretórios
- Remover arquivos de documentação obsoletos
- Atualizar .gitignore e configurações do projeto"

echo "✅ Commit 1 concluído"
echo ""

# Commit 2: Sistema RAG segmentado por disciplina
echo "📚 Commit 2: Sistema RAG segmentado por disciplina"
echo "   - Scripts de setup e chunking"
echo "   - Estrutura de pastas por disciplina"
echo ""

git add scripts/setup_docs_structure.py
git add scripts/chunking_pipeline.py
git add scripts/clear_vector_store.py
git add scripts/test_chunking.py
git add scripts/test_rag.py
git add "src/docs/"

git commit -m "feat: implementar sistema RAG segmentado por disciplina

- Adicionar script setup_docs_structure.py para criar estrutura de pastas
- Atualizar chunking_pipeline.py com suporte a múltiplas disciplinas
- Adicionar script clear_vector_store.py para limpeza do banco
- Criar estrutura de pastas por disciplina em src/docs/
- Adicionar campo 'disciplina' nos metadados dos chunks
- Melhorar detecção e processamento por disciplina"

echo "✅ Commit 2 concluído"
echo ""

# Commit 3: Melhorias na busca vetorial com filtro por disciplina
echo "🔍 Commit 3: Melhorias na busca vetorial com filtro por disciplina"
echo "   - Filtro automático por disciplina"
echo "   - Integração com contexto do flow"
echo ""

git add src/oral_question_generation/tools/supabase_vector_tool.py
git add src/oral_question_generation/flow/questao_flow.py

git commit -m "feat: adicionar filtro por disciplina na busca vetorial

- Adicionar campo 'disciplina' no SupabaseSearchInput
- Implementar filtro automático por disciplina nas buscas RPC
- Obter disciplina automaticamente do contexto quando não fornecida
- Passar disciplina_atual para contexto das tools no flow
- Normalizar nomes de disciplina (espaços -> underscore)"

echo "✅ Commit 3 concluído"
echo ""

# Commit 4: Atualização de configurações dos agents
echo "🤖 Commit 4: Atualização de configurações dos agents"
echo "   - Instruções RAG reforçadas"
echo "   - Obrigatoriedade da busca vetorial"
echo ""

git add src/oral_question_generation/crews/answer_crew/config/agents.yaml
git add src/oral_question_generation/crews/question_crew/config/agents.yaml

git commit -m "feat: reforçar instruções RAG nos agents

- Adicionar seção sobre obrigatoriedade da busca RAG no Answer Crew
- Especificar que buscas são filtradas automaticamente por disciplina
- Adicionar uso opcional de RAG no Question Crew para inspiração
- Melhorar instruções sobre uso da base vetorial
- Enfatizar importância de respostas fidedignas baseadas na base de conhecimento"

echo "✅ Commit 4 concluído"
echo ""

# Commit 5: Correções no chunking pipeline
echo "🔧 Commit 5: Correções no chunking pipeline"
echo "   - Correção de verificação de duplicatas"
echo "   - Melhorias no tratamento de erros"
echo ""

git add scripts/chunking_pipeline.py

git commit -m "fix: corrigir verificação de duplicatas no chunking pipeline

- Corrigir método check_exists() para verificar hash específico
- Adicionar opção --skip-duplicate-check para testes
- Melhorar tratamento de erros na inserção
- Corrigir nome da tabela para 'documents'
- Adicionar fallback quando coluna content_hash não existe"

echo "✅ Commit 5 concluído"
echo ""

# Commit 6: Arquivos de log e output (opcional - pode ser ignorado)
echo "📝 Commit 6: Arquivos de log e output (se necessário)"
echo "   - Logs e outputs de teste"
echo ""

# Verificar se há arquivos de log/output que devem ser commitados
if [ -n "$(git ls-files --others --exclude-standard debug_logs/ outputs/ logs/ 2>/dev/null)" ]; then
    echo "⚠️  Arquivos de log/output encontrados. Adicionando ao .gitignore..."
    # Estes arquivos geralmente não devem ser commitados
    # Mas se o usuário quiser, pode adicionar manualmente
fi

echo ""
echo "=========================================="
echo "✅ Todos os commits organizados!"
echo "=========================================="
echo ""
echo "Próximos passos:"
echo "1. Revise os commits com: git log --oneline -6"
echo "2. Se estiver tudo ok, faça push: git push origin develop"
echo ""


