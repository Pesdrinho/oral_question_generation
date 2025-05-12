FROM python:3.11-slim

WORKDIR /app

# Copiar arquivos necessários
COPY pyproject.toml ./
COPY README.md ./
COPY src ./src

# Instalar dependências
RUN pip install --no-cache-dir -e .

# Variáveis de ambiente
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

# Comando para executar a aplicação
CMD ["python", "-m", "oral_question_generation.main"] 