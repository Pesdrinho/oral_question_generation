#!/bin/bash

# Script para construir e testar o container Docker
echo "🚀 Iniciando build e teste do container Docker..."

# 1. Construir a imagem
echo "🔨 Construindo a imagem Docker..."
docker build -t gerador-questoes-oral .

if [ $? -ne 0 ]; then
    echo "❌ Erro ao construir a imagem Docker"
    exit 1
fi

echo "✅ Imagem construída com sucesso!"

# 2. Testar as importações no container
echo "🔍 Testando importações no container..."
docker run --rm gerador-questoes-oral python test_docker_import.py

if [ $? -ne 0 ]; then
    echo "❌ Erro nos testes de importação"
    exit 1
fi

echo "✅ Testes de importação passaram!"

# 3. Testar se a API inicia corretamente (em background por alguns segundos)
echo "🌐 Testando se a API inicia corretamente..."
docker run --rm -d --name test-api -p 8001:8000 gerador-questoes-oral &
CONTAINER_ID=$!

# Aguardar alguns segundos para a API iniciar
sleep 10

# Testar se a API responde
echo "📡 Testando endpoint da API..."
response=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8001/ || echo "000")

# Parar o container de teste
docker stop test-api 2>/dev/null || true

if [ "$response" = "200" ]; then
    echo "✅ API respondeu corretamente!"
    echo "🎉 TODOS OS TESTES PASSARAM! Container está pronto para produção."
else
    echo "❌ API não respondeu corretamente (HTTP $response)"
    echo "📋 Para debug, execute: docker run --rm -p 8000:8000 gerador-questoes-oral"
    exit 1
fi

echo ""
echo "🐳 Para executar o container:"
echo "   docker run -p 8000:8000 gerador-questoes-oral"
echo ""
echo "🐙 Para executar com docker-compose:"
echo "   docker-compose up" 