#!/usr/bin/env python
"""
API otimizada para o gerador de questões jurídicas.

Este módulo fornece uma API simplificada e otimizada para produção,
com logging detalhado e payload mínimo.
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
import asyncio
import time
import logging
from datetime import datetime

from .models import FlowInput, FlowOutput
from .main import executar_sistema_otimizado
from .constants import MATERIAS, MATERIAS_OPCOES

# Configurar logging específico para API
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
api_logger = logging.getLogger("api")

app = FastAPI(
    title="API de Geração de Questões Jurídicas",
    description="API otimizada para geração de questões jurídicas para concursos públicos",
    version="2.0.0"
)

# Armazenamento de tarefas em background
tarefas_em_andamento = {}


class PayloadSimplificado(BaseModel):
    """Modelo simplificado de entrada para a API - apenas disciplina necessária."""
    disciplina: str = Field(
        description="Disciplina jurídica para geração da questão",
        example="Direito Constitucional"
    )


class APIResponse(BaseModel):
    """Modelo de resposta da API."""
    status: str
    mensagem: str
    dados: Optional[Dict[str, Any]] = None
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())


class StatusTarefa(BaseModel):
    """Modelo para o status de uma tarefa em andamento."""
    id_tarefa: str
    status: str
    progresso: int = 0
    resultado: Optional[Dict[str, Any]] = None
    logs: Optional[list] = []


@app.get("/")
async def root():
    """Rota raiz da API."""
    api_logger.info("Acessando rota raiz da API")
    return {
        "mensagem": "API de Geração de Questões Jurídicas v2.0",
        "status": "online",
        "timestamp": datetime.now().isoformat()
    }


@app.get("/materias", response_model=APIResponse)
async def listar_materias():
    """Lista todas as matérias disponíveis para geração de questões."""
    api_logger.info("Listando matérias disponíveis")
    return APIResponse(
        status="success",
        mensagem="Matérias disponíveis",
        dados={"materias": MATERIAS_OPCOES, "total": len(MATERIAS_OPCOES)}
    )


async def gerar_questao_background_otimizada(tarefa_id: str, payload: PayloadSimplificado):
    """Executa a geração de questão em background com logs detalhados."""
    task_logger = logging.getLogger(f"task-{tarefa_id[:8]}")
    
    try:
        task_logger.info(f"🚀 INICIANDO TAREFA: {tarefa_id}")
        task_logger.info(f"📚 Disciplina solicitada: {payload.disciplina}")
        
        # Atualizar status inicial
        tarefas_em_andamento[tarefa_id].update({
            "status": "iniciando",
            "progresso": 5,
            "logs": [f"{datetime.now().isoformat()}: Tarefa iniciada"]
        })
        
        # Converter payload para FlowInput
        task_logger.info("🔄 Convertendo payload para FlowInput...")
        flow_input = FlowInput(disciplina=payload.disciplina)
        
        tarefas_em_andamento[tarefa_id].update({
            "status": "processando",
            "progresso": 10,
            "logs": tarefas_em_andamento[tarefa_id]["logs"] + [
                f"{datetime.now().isoformat()}: FlowInput criado com sucesso"
            ]
        })
        
        # Executar o fluxo de geração
        task_logger.info("⚡ Executando fluxo de geração...")
        start_time = datetime.now()
        
        tarefas_em_andamento[tarefa_id].update({
            "progresso": 30,
            "logs": tarefas_em_andamento[tarefa_id]["logs"] + [
                f"{datetime.now().isoformat()}: Iniciando execução do fluxo"
            ]
        })
        
        resultado = executar_sistema_otimizado(flow_input)
        
        execution_time = (datetime.now() - start_time).total_seconds()
        
        task_logger.info(f"✅ FLUXO CONCLUÍDO em {execution_time:.2f}s")
        task_logger.info(f"📊 Status do resultado: {resultado.status}")

        # Atualizar status com o resultado
        if resultado.status == "success":
            task_logger.info("🎉 QUESTÃO GERADA COM SUCESSO!")
            
            tarefas_em_andamento[tarefa_id].update({
                "status": "concluido",
                "progresso": 100,
                "resultado": {
                    "questao": resultado.questao.model_dump() if resultado.questao else None,
                    "arquivo_salvo": resultado.arquivo_salvo,
                    "status": resultado.status,
                    "mensagem": resultado.mensagem,
                    "tempo_execucao": execution_time,
                    "metadata": {
                        "flow_id": resultado.flow_metadata.flow_id if resultado.flow_metadata else None,
                        "tokens_utilizados": resultado.flow_metadata.total_tokens_used if resultado.flow_metadata else 0,
                        "ambiente": flow_input.environment
                    }
                },
                "logs": tarefas_em_andamento[tarefa_id]["logs"] + [
                    f"{datetime.now().isoformat()}: Questão gerada com sucesso!",
                    f"{datetime.now().isoformat()}: Tempo total: {execution_time:.2f}s"
                ]
            })
        else:
            task_logger.warning(f"⚠️ Execução finalizada com status: {resultado.status}")
            tarefas_em_andamento[tarefa_id].update({
                "status": "erro",
                "progresso": 100,
                "mensagem": resultado.mensagem,
                "logs": tarefas_em_andamento[tarefa_id]["logs"] + [
                    f"{datetime.now().isoformat()}: Erro - {resultado.mensagem}"
                ]
            })
    
    except Exception as e:
        error_msg = f"Erro interno: {str(e)}"
        task_logger.error(f"❌ {error_msg}")
        
        # Em caso de erro, atualizar o status
        tarefas_em_andamento[tarefa_id].update({
            "status": "erro",
            "progresso": 100,
            "mensagem": error_msg,
            "logs": tarefas_em_andamento[tarefa_id]["logs"] + [
                f"{datetime.now().isoformat()}: ERRO - {error_msg}"
            ]
        })


@app.post("/gerar-questao", response_model=APIResponse)
async def iniciar_geracao_questao_otimizada(background_tasks: BackgroundTasks, payload: PayloadSimplificado):
    """Inicia o processo otimizado de geração de uma questão jurídica."""
    api_logger.info(f"📥 NOVA REQUISIÇÃO: {payload.disciplina}")
    
    try:
        # Validar se a disciplina existe
        if payload.disciplina not in MATERIAS_OPCOES:
            api_logger.warning(f"❌ Disciplina inválida: {payload.disciplina}")
            raise HTTPException(
                status_code=400,
                detail=f"Disciplina '{payload.disciplina}' não encontrada. Opções: {', '.join(MATERIAS_OPCOES)}"
            )
        
        # Gerar ID único para a tarefa
        from uuid import uuid4
        tarefa_id = str(uuid4())
        
        api_logger.info(f"🆔 ID da tarefa gerado: {tarefa_id}")
        
        # Inicializar entrada na lista de tarefas
        tarefas_em_andamento[tarefa_id] = {
            "status": "criado",
            "progresso": 0,
            "disciplina": payload.disciplina,
            "timestamp_inicio": datetime.now().isoformat(),
            "logs": [f"{datetime.now().isoformat()}: Tarefa criada"]
        }
        
        # Iniciar a tarefa em background
        background_tasks.add_task(gerar_questao_background_otimizada, tarefa_id, payload)
        
        api_logger.info(f"🚀 Tarefa {tarefa_id[:8]}... iniciada em background")
        
        # Retornar o ID da tarefa para acompanhamento
        return APIResponse(
            status="iniciado",
            mensagem=f"Geração de questão iniciada para '{payload.disciplina}'",
            dados={
                "id_tarefa": tarefa_id,
                "disciplina": payload.disciplina,
                "configuracao": {
                    "numero_perguntas": 2,
                    "nivel_complexidade": "intermediário",
                    "ambiente": "prod"
                }
            }
        )
    
    except HTTPException:
        raise
    except Exception as e:
        api_logger.error(f"❌ Erro inesperado: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"Erro interno: {str(e)}"
        )


@app.get("/status-tarefa/{tarefa_id}", response_model=APIResponse)
async def verificar_status_tarefa_detalhado(tarefa_id: str):
    """Verifica o status detalhado de uma tarefa de geração de questão."""
    if tarefa_id not in tarefas_em_andamento:
        api_logger.warning(f"🔍 Tarefa não encontrada: {tarefa_id}")
        raise HTTPException(
            status_code=404,
            detail=f"Tarefa {tarefa_id} não encontrada"
        )
    
    tarefa = tarefas_em_andamento[tarefa_id]
    api_logger.info(f"📊 Consultando status da tarefa {tarefa_id[:8]}... Status: {tarefa['status']}")
    
    return APIResponse(
        status="success",
        mensagem=f"Status da tarefa {tarefa_id[:8]}...",
        dados={
            "id_tarefa": tarefa_id,
            "status": tarefa["status"],
            "progresso": tarefa["progresso"],
            "disciplina": tarefa["disciplina"],
            "timestamp_inicio": tarefa["timestamp_inicio"],
            "resultado": tarefa.get("resultado"),
            "mensagem_erro": tarefa.get("mensagem"),
            "logs_recentes": tarefa.get("logs", [])[-5:]  # Últimos 5 logs
        }
    )


def iniciar_api():
    """Função para iniciar a API usando uvicorn."""
    import uvicorn
    api_logger.info("🌐 Iniciando servidor da API...")
    uvicorn.run("src.oral_question_generation.api:app", host="0.0.0.0", port=8000, reload=True)


if __name__ == "__main__":
    # Exemplo de como usar a API programaticamente
    import asyncio
    from pprint import pprint
    
    print("Exemplo de uso da função executar_sistema diretamente:")
    
    # Criar o payload simplificado
    payload_exemplo = PayloadSimplificado(disciplina="Direito Constitucional")
    
    # Converter para FlowInput
    flow_input = FlowInput(disciplina=payload_exemplo.disciplina)
    
    # Executar o fluxo
    print(f"Gerando questão para {payload_exemplo.disciplina}...")
    resultado = executar_sistema_otimizado(flow_input)
    
    # Mostrar o resultado
    print(f"Status: {resultado.status}")
    print(f"Mensagem: {resultado.mensagem}")
    if hasattr(resultado, 'arquivo_salvo'):
        print(f"Arquivo salvo: {resultado.arquivo_salvo}")
    
    # Iniciar a API após o exemplo
    print("\nIniciando a API...")
    iniciar_api() 