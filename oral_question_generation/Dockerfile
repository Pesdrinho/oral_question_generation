# 1. Imagem base
FROM python:3.11-slim

# 2. Define o diretório de trabalho PRINCIPAL
WORKDIR /app

# 3. Copia e instala as dependências
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4. Copia todo o projeto mantendo a estrutura
COPY . .

# 5. Instala o pacote em modo desenvolvimento (usando path absoluto)
RUN pip install -e ./src

# 6. Define o PYTHONPATH para apontar para src
ENV PYTHONPATH=/app/src

# 7. Expõe a porta e executa o comando da aplicação
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "oral_question_generation.api:app", "--host", "0.0.0.0", "--port", "8000"]