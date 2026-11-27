# 1. Imagem base
#
# Espelho da imagem oficial `python:3.11-slim`, e não o Docker Hub direto. O
# Hub limita pulls por IP, e o IP dos runners do GitHub é compartilhado entre
# muitos projetos: o build falhava com `429 Too Many Requests` ao resolver a
# imagem base, sem relação com o commit.
#
# O primeiro espelho foi o ECR Public (`public.ecr.aws/docker/library/...`),
# que em 27/11/2026 passou a responder `429 Data limit exceeded` aos runners —
# a cota anônima dele também é por IP. O espelho do Google serve as mesmas
# Docker Official Images (digest idêntico ao do ECR na troca) e é o que o
# próprio GitHub Actions usa como mirror do Hub.
# Para voltar ao Hub, basta `FROM python:3.11-slim`.
FROM mirror.gcr.io/library/python:3.11-slim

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

# 4. Copia o código fonte e o que o arranque precisa.
# As migrations entram na imagem porque o container as aplica ao subir: sem
# elas aqui, o deploy troca o código e deixa o schema para trás.
COPY src/ /app/src/
COPY db/ /app/db/
COPY scripts/entrypoint.sh /app/scripts/entrypoint.sh
RUN chmod +x /app/scripts/entrypoint.sh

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

# 9. Arranque: aplica migrations pendentes e então serve a API.
ENTRYPOINT ["/app/scripts/entrypoint.sh"]
