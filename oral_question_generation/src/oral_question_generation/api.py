#!/usr/bin/env python
"""
Exemplo de API para o gerador de questões jurídicas.

Este módulo demonstra como a aplicação pode ser usada como uma API
ou ser consumida por outros serviços/aplicações.
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, Dict, Any
import asyncio
import time

from .models import FlowInput, FlowOutput
from .main import executar_sistema
from .constants import MATERIAS, MATERIAS_OPCOES


app = FastAPI(
    title="API de Geração de Questões Jurídicas",
    description="API para geração de questões jurídicas para concursos públicos",
    version="1.0.0"
)

# Armazenamento de tarefas em background
tarefas_em_andamento = {}


class APIResponse(BaseModel):
    """Modelo de resposta da API."""
    status: str
    mensagem: str
    dados: Optional[Dict[str, Any]] = None


class StatusTarefa(BaseModel):
    """Modelo para o status de uma tarefa em andamento."""
    id_tarefa: str
    status: str
    progresso: int = 0
    resultado: Optional[Dict[str, Any]] = None


@app.get("/")
async def root():
    """Rota raiz da API."""
    return {"mensagem": "API de Geração de Questões Jurídicas"}


@app.get("/materias", response_model=APIResponse)
async def listar_materias():
    """Lista todas as matérias disponíveis para geração de questões."""
    return APIResponse(
        status="success",
        mensagem="Matérias disponíveis",
        dados={"materias": MATERIAS_OPCOES}
    )


async def gerar_questao_background(tarefa_id: str, input_data: FlowInput):
    """Executa a geração de questão em background."""
    try:
        print(f"--- INICIANDO FLUXO PARA TAREFA {tarefa_id} ---")
        # Atualizar status para "em processamento"
        tarefas_em_andamento[tarefa_id]["status"] = "processando"
        tarefas_em_andamento[tarefa_id]["progresso"] = 10
        
        # Executar o fluxo de geração (que pode demorar alguns minutos)
        resultado = executar_sistema(input_data)
        
        # ADICIONE ESTAS DUAS LINHAS PARA VER O RESULTADO
        print(f"--- FLUXO CONCLUÍDO PARA TAREFA {tarefa_id} ---")
        print(f"RESULTADO RECEBIDO DO CREWAI: {resultado}")

        # Atualizar status com o resultado
        if resultado.status == "success":
            tarefas_em_andamento[tarefa_id]["status"] = "concluido"
            tarefas_em_andamento[tarefa_id]["progresso"] = 100
            tarefas_em_andamento[tarefa_id]["resultado"] = {
                "questao": resultado.questao.model_dump(),
                "arquivo_salvo": resultado.arquivo_salvo,
                "status": resultado.status,
                "mensagem": resultado.mensagem
            }
        else:
            tarefas_em_andamento[tarefa_id]["status"] = "erro"
            tarefas_em_andamento[tarefa_id]["mensagem"] = resultado.mensagem
            tarefas_em_andamento[tarefa_id]["progresso"] = 100
    
    except Exception as e:
        # Em caso de erro, atualizar o status
        tarefas_em_andamento[tarefa_id]["status"] = "erro"
        tarefas_em_andamento[tarefa_id]["mensagem"] = f"Erro interno: {str(e)}"
        tarefas_em_andamento[tarefa_id]["progresso"] = 100


@app.post("/gerar-questao", response_model=APIResponse)
async def iniciar_geracao_questao(background_tasks: BackgroundTasks, input_data: FlowInput):
    """Inicia o processo de geração de uma questão jurídica em background."""
    try:
        # Validar se a disciplina existe
        if input_data.disciplina not in MATERIAS_OPCOES:
            raise HTTPException(
                status_code=400,
                detail=f"Disciplina '{input_data.disciplina}' não encontrada. Opções disponíveis: {', '.join(MATERIAS_OPCOES)}"
            )
        
        # Gerar ID único para a tarefa
        from uuid import uuid4
        tarefa_id = str(uuid4())
        
        # Inicializar entrada na lista de tarefas
        tarefas_em_andamento[tarefa_id] = {
            "status": "iniciando",
            "progresso": 0,
            "disciplina": input_data.disciplina,
            "timestamp_inicio": time.time()
        }
        
        # Iniciar a tarefa em background
        background_tasks.add_task(gerar_questao_background, tarefa_id, input_data)
        
        # Retornar o ID da tarefa para acompanhamento
        return APIResponse(
            status="iniciado",
            mensagem="Geração de questão iniciada com sucesso",
            dados={"id_tarefa": tarefa_id}
        )
    
    except Exception as e:
        # Tratar erros inesperados
        raise HTTPException(
            status_code=500,
            detail=f"Erro interno: {str(e)}"
        )


@app.get("/status-tarefa/{tarefa_id}", response_model=APIResponse)
async def verificar_status_tarefa(tarefa_id: str):
    """Verifica o status de uma tarefa de geração de questão."""
    if tarefa_id not in tarefas_em_andamento:
        raise HTTPException(
            status_code=404,
            detail=f"Tarefa {tarefa_id} não encontrada"
        )
    
    tarefa = tarefas_em_andamento[tarefa_id]
    
    return APIResponse(
        status="success",
        mensagem=f"Status da tarefa {tarefa_id}",
        dados={
            "id_tarefa": tarefa_id,
            "status": tarefa["status"],
            "progresso": tarefa["progresso"],
            "resultado": tarefa.get("resultado"),
            "mensagem_erro": tarefa.get("mensagem")
        }
    )


def iniciar_api():
    """Função para iniciar a API usando uvicorn."""
    import uvicorn
    uvicorn.run("oral_question_generation.api:app", host="0.0.0.0", port=8000, reload=True)


if __name__ == "__main__":
    # Exemplo de como usar a API programaticamente (sem o servidor HTTP)
    import asyncio
    from pprint import pprint
    
    print("Exemplo de uso da função executar_sistema diretamente:")
    
    # Criar o input
    exemplo = FlowInput(disciplina="Direito Constitucional")
    
    # Executar o fluxo
    print(f"Gerando questão para {exemplo.disciplina}...")
    resultado = executar_sistema(exemplo)
    
    # Mostrar o resultado
    print(f"Status: {resultado.status}")
    print(f"Mensagem: {resultado.mensagem}")
    print(f"Arquivo salvo: {resultado.arquivo_salvo}")
    
    # Iniciar a API após o exemplo
    print("\nIniciando a API...")
    iniciar_api() 