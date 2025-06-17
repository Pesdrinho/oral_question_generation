#!/bin/bash

# Script simplificado para CI/CD
set -e  # Parar em caso de erro

echo "🚀 [CI/CD] Iniciando build da imagem Docker..."

# 1. Limpar possíveis containers anteriores
echo "🧹 Limpando containers anteriores..."
docker rm -f test-api 2>/dev/null || true

# 2. Build da imagem
echo "🔨 Construindo imagem..."
docker build -t gerador-questoes-oral:latest .

echo "✅ [CI/CD] Build concluído com sucesso!"

# 3. Teste básico de importação (opcional em CI/CD)
if [ "${SKIP_TESTS:-false}" != "true" ]; then
    echo "🧪 Executando teste básico..."
    docker run --rm gerador-questoes-oral:latest python test_docker_import.py
    echo "✅ Testes básicos passaram!"
fi

echo "🎉 [CI/CD] Imagem pronta para deploy!"
echo "📦 Tag da imagem: gerador-questoes-oral:latest" 