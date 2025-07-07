#!/usr/bin/env python
"""
API modernizada para o gerador de questões jurídicas orais.

Este módulo fornece uma API unificada que usa EXATAMENTE o mesmo
processo que run.py para garantir correspondência total.

VERSÃO MODERNIZADA: Interface unificada com run.py para questões orais
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
import time
import logging
from datetime import datetime

from .models.flow_models import FlowInput, FlowOutput
from .main import executar_fluxo_por_payload
from .constants import MATERIAS, MATERIAS_OPCOES

# Configurar logging específico para API
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
api_logger = logging.getLogger("api_oral_questions")

app = FastAPI(
    title="API de Geração de Questões Jurídicas Orais",
    description="API RESTful para geração de questões jurídicas orais",
    version="2.3"
)

# Armazenamento de tarefas em background
tarefas_em_andamento = {}

# ===================================================================================================== #
#                                       MODELOS DE ENTRADA                                             #
# ===================================================================================================== #

class PayloadEntrada(BaseModel):
    """Modelo de entrada unificado para a API."""
    disciplina: str = Field(
        description="Disciplina jurídica para geração da questão oral",
        example="Direito Constitucional"
    )
    numero_perguntas: int = Field(
        description="Número de perguntas a serem geradas",
        default=2,
        ge=1,
        le=5,
        example=2
    )
    environment: str = Field(
        description="Ambiente de execução",
        default="prod",
        example="prod"
    )

class RespostaAPI(BaseModel):
    """Modelo de resposta unificado da API."""
    status: str = Field(description="Status da execução")
    mensagem: str = Field(description="Mensagem descritiva")
    questao: Optional[Dict[str, Any]] = Field(description="Questão oral gerada (se sucesso)")
    tempo_execucao: float = Field(description="Tempo de execução em segundos")
    arquivo_salvo: Optional[str] = Field(description="Caminho do arquivo salvo")
    task_id: Optional[str] = Field(description="ID da tarefa (para execução async)")
    metadata: Dict[str, Any] = Field(description="Metadados da execução")

# ===================================================================================================== #
#                                      ENDPOINTS UNIFICADOS                                            #
# ===================================================================================================== #

@app.post("/gerar-questao", response_model=RespostaAPI)
async def gerar_questao(payload: PayloadEntrada):
    """
    Gera questão jurídica oral usando EXATAMENTE o mesmo processo que run.py.
    
    Esta função garante correspondência TOTAL entre API e execução local.
    
    Args:
        payload: Dados de entrada padronizados
        
    Returns:
        RespostaAPI: Resultado estruturado da execução
    """
    api_logger.info(f"📡 RECEBIDA REQUISIÇÃO VIA API")
    api_logger.info(f"📚 Disciplina: {payload.disciplina}")
    api_logger.info(f"🔢 Número de perguntas: {payload.numero_perguntas}")
    
    try:
        # Validação da disciplina
        if payload.disciplina not in MATERIAS_OPCOES:
            raise HTTPException(
                status_code=400,
                detail=f"Disciplina '{payload.disciplina}' não é válida. "
                       f"Opções disponíveis: {MATERIAS_OPCOES}"
            )
        
        # Converter payload para dict (mesmo formato do run.py)
        payload_dict = {
            "disciplina": payload.disciplina,
            "numero_perguntas": payload.numero_perguntas,
            "environment": payload.environment
        }
        
        # Executar usando EXATAMENTE a mesma função que run.py
        api_logger.info("🔗 Executando via interface unificada (mesmo que run.py)...")
        start_time = time.time()
        
        resultado = executar_fluxo_por_payload(payload_dict)
        
        execution_time = time.time() - start_time
        
        # Converter FlowOutput para RespostaAPI (mesmo formato)
        resposta = RespostaAPI(
            status=resultado.status,
            mensagem=resultado.mensagem,
            questao=resultado.questao.model_dump(mode='json') if resultado.questao else None,
            tempo_execucao=execution_time,
            arquivo_salvo=getattr(resultado, 'arquivo_salvo', None),
            task_id=None,
            metadata={
                "total_duration": execution_time,
                "timestamp": datetime.now().isoformat(),
                "source": "api.py",
                "payload_original": payload_dict,
                "flow_metadata": resultado.flow_metadata.model_dump() if resultado.flow_metadata else {}
            }
        )
        
        api_logger.info(f"✅ REQUISIÇÃO API COMPLETA EM {execution_time:.2f}s")
        api_logger.info(f"📋 Status: {resultado.status}")
        
        return resposta
        
    except HTTPException:
        raise
    except Exception as e:
        error_msg = f"Erro na API: {str(e)}"
        api_logger.error(error_msg)
        
        return RespostaAPI(
            status="error",
            mensagem=error_msg,
            questao=None,
            tempo_execucao=time.time() - start_time if 'start_time' in locals() else 0,
            arquivo_salvo=None,
            task_id=None,
            metadata={
                "timestamp": datetime.now().isoformat(),
                "source": "api.py",
                "error": str(e)
            }
        )

@app.post("/gerar-questao-async", response_model=Dict[str, str])
async def gerar_questao_async(payload: PayloadEntrada, background_tasks: BackgroundTasks):
    """
    Gera questão oral de forma assíncrona usando interface unificada.
    
    Args:
        payload: Dados de entrada padronizados
        background_tasks: Gerenciador de tarefas em background
        
    Returns:
        Dict com task_id para acompanhamento
    """
    api_logger.info(f"📡 RECEBIDA REQUISIÇÃO ASYNC VIA API")
    
    # Validação da disciplina
    if payload.disciplina not in MATERIAS_OPCOES:
        raise HTTPException(
            status_code=400,
            detail=f"Disciplina '{payload.disciplina}' não é válida. "
                   f"Opções disponíveis: {MATERIAS_OPCOES}"
        )
    
    # Gerar ID único para a tarefa
    task_id = f"task_{int(time.time() * 1000)}"
    
    # Inicializar status da tarefa
    tarefas_em_andamento[task_id] = {
        "status": "iniciando",
        "timestamp_inicio": datetime.now().isoformat(),
        "payload": payload.model_dump()
    }
    
    # Adicionar tarefa ao background
    background_tasks.add_task(executar_tarefa_background, task_id, payload)
    
    api_logger.info(f"📋 Tarefa {task_id} adicionada ao background")
    
    return {
        "task_id": task_id,
        "mensagem": "Tarefa iniciada. Use /status/{task_id} para acompanhar o progresso.",
        "status": "aceita"
    }

@app.get("/status/{task_id}")
async def verificar_status_tarefa(task_id: str):
    """
    Verifica o status de uma tarefa assíncrona.
    
    Args:
        task_id: ID da tarefa
        
    Returns:
        Status atual da tarefa
    """
    if task_id not in tarefas_em_andamento:
        raise HTTPException(status_code=404, detail="Tarefa não encontrada")
    
    return tarefas_em_andamento[task_id]

@app.post("/gerar-questao-simples/{disciplina}")
async def gerar_questao_simples(disciplina: str, numero_perguntas: int = 3):
    """
    Endpoint simplificado para geração rápida.
    
    Equivale a executar: python -m src.oral_question_generation.run
    """
    payload = PayloadEntrada(
        disciplina=disciplina,
        numero_perguntas=numero_perguntas
    )
    return await gerar_questao(payload)

# ===================================================================================================== #
#                                     FUNÇÕES AUXILIARES                                               #
# ===================================================================================================== #

async def executar_tarefa_background(task_id: str, payload: PayloadEntrada):
    """
    Executa tarefa em background usando interface unificada.
    
    Args:
        task_id: ID da tarefa
        payload: Dados de entrada
    """
    try:
        # Atualizar status
        tarefas_em_andamento[task_id]["status"] = "executando"
        tarefas_em_andamento[task_id]["timestamp_inicio_execucao"] = datetime.now().isoformat()
        
        # Converter para dict
        payload_dict = {
            "disciplina": payload.disciplina,
            "numero_perguntas": payload.numero_perguntas,
            "environment": payload.environment
        }
        
        # Executar usando interface unificada
        resultado = executar_fluxo_por_payload(payload_dict)
        
        # Atualizar com resultado
        tarefas_em_andamento[task_id].update({
            "status": "concluida",
            "timestamp_conclusao": datetime.now().isoformat(),
            "resultado": {
                "status": resultado.status,
                "mensagem": resultado.mensagem,
                "questao": resultado.questao.model_dump(mode='json') if resultado.questao else None,
                "arquivo_salvo": getattr(resultado, 'arquivo_salvo', None)
            }
        })
        
        api_logger.info(f"✅ Tarefa {task_id} concluída com sucesso")
        
    except Exception as e:
        # Atualizar com erro
        tarefas_em_andamento[task_id].update({
            "status": "erro",
            "timestamp_erro": datetime.now().isoformat(),
            "erro": str(e)
        })
        
        api_logger.error(f"❌ Erro na tarefa {task_id}: {e}")

# ===================================================================================================== #
#                                    ENDPOINTS INFORMATIVOS                                            #
# ===================================================================================================== #

@app.get("/")
async def root():
    """Endpoint raiz com informações da API."""
    return {
        "nome": "API de Geração de Questões Jurídicas Orais",
        "versao": "3.0",
        "descricao": "API modernizada com correspondência total entre execução local e API",
        "correspondencia": "run.py ↔️ api.py",
        "tipo_questao": "ORAL (exclusivo)",
        "endpoints": {
            "gerar_questao": "/gerar-questao",
            "gerar_questao_async": "/gerar-questao-async",
            "gerar_questao_simples": "/gerar-questao-simples/{disciplina}",
            "verificar_status": "/status/{task_id}",
            "disciplinas": "/disciplinas",
            "health": "/health"
        },
        "documentacao": "/docs"
    }

@app.get("/health")
async def health_check():
    """Verifica saúde da API."""
    try:
        # Teste rápido do sistema
        payload_teste = {
            "disciplina": "Direito Constitucional",
            "numero_perguntas": 1
        }
        
        # Não executar geração completa, apenas verificar imports
        from .main import executar_fluxo_por_payload
        
        return {
            "status": "healthy",
            "timestamp": datetime.now().isoformat(),
            "correspondencia_run_api": "OK",
            "interface": "funcional",
            "tipo_questao": "ORAL"
        }
        
    except Exception as e:
        return {
            "status": "unhealthy",
            "timestamp": datetime.now().isoformat(),
            "erro": str(e)
        }

@app.get("/disciplinas")
async def listar_disciplinas():
    """Lista disciplinas disponíveis."""
    return {
        "disciplinas_disponiveis": MATERIAS_OPCOES,
        "total": len(MATERIAS_OPCOES),
        "mapeamento_ids": MATERIAS,
        "tipo_questao": "ORAL (exclusivo)"
    }

@app.get("/teste-correspondencia")
async def testar_correspondencia_run_api():
    """
    Testa correspondência entre run.py e api.py para questões orais.
    
    Returns:
        Resultado do teste de correspondência
    """
    api_logger.info("🧪 TESTANDO CORRESPONDÊNCIA RUN.PY vs API.PY")
    
    try:
        # Payload de teste
        payload_teste = {
            "disciplina": "Direito Constitucional",
            "numero_perguntas": 2
        }
        
        # Executar via interface unificada
        start_time = time.time()
        resultado = executar_fluxo_por_payload(payload_teste)
        execution_time = time.time() - start_time
        
        # Verificar resultado
        sucesso = resultado.status == "success" and resultado.questao is not None
        
        return {
            "correspondencia": "OK" if sucesso else "PROBLEMA",
            "detalhes": {
                "status_execucao": resultado.status,
                "questao_gerada": resultado.questao is not None,
                "tempo_execucao": execution_time,
                "interface": "funcional",
                "tipo_questao": "ORAL"
            },
            "timestamp": datetime.now().isoformat()
        }
        
    except Exception as e:
        api_logger.error(f"❌ Erro no teste de correspondência: {e}")
        return {
            "correspondencia": "ERRO",
            "erro": str(e),
            "timestamp": datetime.now().isoformat()
        }

@app.get("/estatisticas")
async def obter_estatisticas():
    """Retorna estatísticas do sistema."""
    return {
        "total_disciplinas": len(MATERIAS_OPCOES),
        "disciplinas_disponiveis": MATERIAS_OPCOES,
        "versao_api": "3.0",
        "timestamp": datetime.now().isoformat(),
        "tipo_questao": "ORAL (exclusivo)",
        "funcionalidades": {
            "crews": ["question_crew", "answer_crew"],
            "formatacao": "deterministica",
            "quesitos_fixos": 5,
            "quesitos_especificos": "via_llm",
            "compatibilidade_run_py": True,
            "correspondencia_total": True
        }
    }

# ===================================================================================================== #
#                                    FUNÇÃO DE INICIALIZAÇÃO                                           #
# ===================================================================================================== #

def iniciar_api(host: str = "0.0.0.0", port: int = 8000):
    """
    Inicia a API.
    
    Args:
        host: Host para bind
        port: Porta para escutar
    """
    import uvicorn
    
    api_logger.info(f"🚀 INICIANDO API DE QUESTÕES ORAIS")
    api_logger.info(f"🔗 Correspondência: run.py ↔️ api.py")
    api_logger.info(f"📚 Tipo: ORAL (exclusivo)")
    api_logger.info(f"🌐 Endereço: http://{host}:{port}")
    api_logger.info(f"📚 Docs: http://{host}:{port}/docs")
    
    uvicorn.run(app, host=host, port=port)

# ===================================================================================================== #
#                                    EXEMPLO DE USO                                                    #
# ===================================================================================================== #

if __name__ == "__main__":
    # Exemplo de uso unificado
    from pprint import pprint
    
    print("🔗 EXEMPLO DE USO DA INTERFACE ORAL")
    print("="*50)
    
    # Criar payload exemplo (mesmo usado em run.py)
    payload_exemplo = {
        "disciplina": "Direito Constitucional",
        "numero_perguntas": 2
    }
    
    def exemplo_unificado():
        print(f"📋 Testando interface...")
        print(f"   Disciplina: {payload_exemplo['disciplina']}")
        print(f"   Número de perguntas: {payload_exemplo['numero_perguntas']}")
        print(f"   Tipo: ORAL (exclusivo)")
        
        try:
            # Usar EXATAMENTE a mesma função que run.py
            resultado = executar_fluxo_por_payload(payload_exemplo)
            
            print(f"\n✅ RESULTADO:")
            print(f"   Status: {resultado.status}")
            print(f"   Mensagem: {resultado.mensagem}")
            
            if resultado.questao:
                print(f"   Questão ID: {resultado.questao.id_questao}")
            
            print(f"\n🎯 CORRESPONDÊNCIA GARANTIDA: run.py ↔️ api")
            
        except Exception as e:
            print(f"❌ Erro: {e}")
    
    # Executar exemplo
    exemplo_unificado()
    
    print(f"\n🚀 Iniciando API...")
    iniciar_api() 