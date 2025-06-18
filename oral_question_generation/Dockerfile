# 1. Imagem base
FROM python:3.11-slim

# 2. Define o diretório de trabalho
WORKDIR /app

# 3. Copia e instala as dependências primeiro (otimização de cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4. Copia apenas o código fonte para o local correto
COPY src/ /app/

# 5. Instala o pacote em modo desenvolvimento
RUN pip install -e .

# 6. Copia o script de debug (para troubleshooting)
COPY debug_container.py .

# 7. Definir variáveis de ambiente
ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

# 8. Expor porta
EXPOSE 8000

# 9. Comando para iniciar a aplicação
CMD ["python", "-m", "uvicorn", "oral_question_generation.api:app", "--host", "0.0.0.0", "--port", "8000"]