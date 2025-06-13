# 1. Imagem base
FROM python:3.11-slim

# 2. Define o diretório de trabalho PRINCIPAL e copia os requisitos
WORKDIR /oral_question_generation
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 3. Copia TODO o resto do seu projeto para /app
COPY . .

# 4. *** A LINHA MÁGICA: Muda o diretório de trabalho para onde o código fonte está ***
WORKDIR /oral_question_generation/oral_question_generation/src/oral_question_generation

# 5. Expõe a porta e executa o comando a partir do novo diretório de trabalho
EXPOSE 8000
# CMD ["uvicorn", "oral_question_generation.api:app", "--host", "0.0.0.0", "--port", "8000"]

# Adicione este comando de depuração. Ele mantém o container rodando sem fazer nada.
CMD ["tail", "-f", "/dev/null"]