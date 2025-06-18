#!/bin/bash

set -e

echo "🚀 Testando build do Docker..."

# 1. Limpar imagem anterior
echo "🧹 Limpando imagens anteriores..."
docker rmi gerador-questoes-oral:test 2>/dev/null || true

# 2. Build da nova imagem
echo "🔨 Fazendo build da imagem..."
docker build -t gerador-questoes-oral:test .

# 3. Executar diagnóstico completo
echo "🔍 Executando diagnóstico..."
docker run --rm gerador-questoes-oral:test python debug_container.py

# 4. Testar se uvicorn consegue importar a app
echo "🧪 Testando comando uvicorn..."
docker run --rm gerador-questoes-oral:test uvicorn oral_question_generation.api:app --help

# 5. Testar inicialização da API por alguns segundos
echo "🌐 Testando inicialização da API..."
docker run -d --name test-api-temp -p 8001:8000 gerador-questoes-oral:test

# Aguardar alguns segundos
sleep 5

# Verificar se está respondendo
echo "📡 Testando endpoint..."
response=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8001/ 2>/dev/null || echo "000")

# Parar e remover container de teste
docker stop test-api-temp >/dev/null 2>&1
docker rm test-api-temp >/dev/null 2>&1

if [ "$response" = "200" ]; then
    echo "✅ SUCESSO! API respondeu corretamente (HTTP $response)"
    echo "🎉 Container está pronto para produção!"
    echo ""
    echo "Para executar em produção:"
    echo "  docker run -p 8000:8000 gerador-questoes-oral:test"
else
    echo "❌ FALHA! API não respondeu corretamente (HTTP $response)"
    echo "🔧 Execute o diagnóstico manualmente:"
    echo "  docker run --rm -it gerador-questoes-oral:test bash"
    exit 1
fi 