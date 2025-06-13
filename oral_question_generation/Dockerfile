# 1. Imagem base
FROM python:3.11-slim

# 2. Define o diretório de trabalho PRINCIPAL
WORKDIR /app

# 3. Copia e instala as dependências
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4. Copia TODO o resto do seu projeto para /app
COPY . .

# 5. *** A CORREÇÃO DEFINITIVA: Adiciona a pasta 'src' ao caminho do Python ***
ENV PYTHONPATH "${PYTHONPATH}:/app/src"

# 6. Expõe a porta e executa o comando da aplicação
EXPOSE 8000
CMD ["uvicorn", "oral_question_generation.api:app", "--host", "0.0.0.0", "--port", "8000"]