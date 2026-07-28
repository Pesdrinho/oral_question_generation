# 1. Imagem base
FROM python:3.11-slim

# Instalar dependências de sistema
RUN apt-get update && apt-get install -y \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# 2. Define o diretório de trabalho
WORKDIR /app

# 3. Copia e instala as dependências primeiro (otimização de cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY pyproject.toml .

# 4. Copia apenas o código fonte para o local correto
COPY src/ /app/src/

# 5. Instala o pacote em modo desenvolvimento
RUN pip install -e .

# 6. Definir variáveis de ambiente
ENV PYTHONPATH=/app/src
ENV PYTHONUNBUFFERED=1

# 7. Expor porta
EXPOSE 8000

# 8. Healthcheck
# /health responde HTTP 200 mesmo quando reporta falha, então o código de
# status sozinho não serve: é preciso inspecionar o corpo. O padrão abaixo
# exige "healthy" logo após os dois pontos, de modo que "unhealthy" não casa.
# start-period cobre a importação do CrewAI, que é lenta no primeiro boot.
HEALTHCHECK --interval=30s --timeout=10s --start-period=90s --retries=3 \
    CMD curl -fsS http://localhost:8000/health | grep -q '"status": *"healthy"' || exit 1

# 9. Comando para iniciar a aplicação
CMD ["python", "-m", "uvicorn", "oral_question_generation.api:app", "--host", "0.0.0.0", "--port", "8000"]
