# Imports padrão
import os
import sys
import traceback
from datetime import datetime
from typing import Optional, Dict, Any

# Imports de terceiros
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# Configurar path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Imports locais
from .constants import MATERIAS_OPCOES, MATERIAS
from .flow.flow_manager import FlowManager
from .logging import FlowLogger

# ==========================================
# CONFIGURAÇÃO DA API
# ==========================================

app = FastAPI(
    title="API de Geração de Questões Jurídicas Orais",
    description="API RESTful para geração de questões jurídicas orais equivalente ao run.py",
    version="2.2"
)

# ==========================================
# MODELOS DA API
# ==========================================

class QuestaoRequest(BaseModel):
    """
    Modelo de requisição para geração de questão.
    
    Equivalente aos parâmetros do run.py para garantir consistência.
    """
    disciplina: str = Field(
        description="Disciplina jurídica para a questão",
        example="Direito Constitucional"
    )
    request_id: Optional[str] = Field(
        default=None,
        description="ID da requisição para rastreamento"
    )

class QuestaoResponse(BaseModel):
    """
    Modelo de resposta da geração de questão.
    
    Estrutura equivalente ao retorno do run.py.
    """
    sucesso: bool = Field(description="Indica se a geração foi bem-sucedida")
    questao: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Questão jurídica gerada (se sucesso=True)"
    )
    erro: Optional[str] = Field(
        default=None,
        description="Mensagem de erro (se sucesso=False)"
    )
    tempo_execucao: Optional[float] = Field(
        default=None,
        description="Tempo de execução em segundos"
    )
    arquivo_salvo: Optional[str] = Field(
        default=None,
        description="Caminho do arquivo salvo"
    )
    disciplina: str = Field(description="Disciplina processada")
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Metadados adicionais da execução"
    )

class StatusResponse(BaseModel):
    """Resposta de status da API."""
    status: str
    timestamp: str
    version: str
    disciplinas_disponiveis: int

# ==========================================
# ENDPOINTS
# ==========================================

@app.get("/", response_model=StatusResponse)
async def root():
    """
    Endpoint raiz - retorna status da API.
    """
    return StatusResponse(
        status="online",
        timestamp=datetime.now().isoformat(),
        version="2.2",
        disciplinas_disponiveis=len(MATERIAS_OPCOES)
    )

@app.get("/health")
async def health_check():
    """
    Endpoint de health check.
    """
    return JSONResponse(
        status_code=200,
        content={
            "status": "healthy",
            "timestamp": datetime.now().isoformat(),
            "service": "oral_question_generation"
        }
    )

@app.get("/disciplinas")
async def listar_disciplinas():
    """
    Lista todas as disciplinas jurídicas disponíveis.
    """
    return {
        "disciplinas": MATERIAS_OPCOES,
        "total": len(MATERIAS_OPCOES),
        "mapeamento_ids": MATERIAS
    }

@app.post("/gerar-questao", response_model=QuestaoResponse)
async def gerar_questao(request: QuestaoRequest):
    """
    Gera uma questão jurídica oral.
    
    Este endpoint é equivalente à função executar_questao_juridica() do run.py,
    garantindo que os resultados sejam idênticos entre API e execução local.
    """
    # Validar disciplina
    if request.disciplina not in MATERIAS_OPCOES:
        raise HTTPException(
            status_code=400,
            detail=f"Disciplina '{request.disciplina}' não é válida. "
                   f"Opções disponíveis: {MATERIAS_OPCOES}"
        )
    
    # Configurar logger
    logger = FlowLogger()
    
    try:
        # Log inicial (equivalente ao run.py)
        logger.info(f"API: Iniciando geração para disciplina: {request.disciplina}")
        
        # Instanciar flow manager (exatamente como no run.py)
        flow_manager = FlowManager(logger=logger)
        
        # Executar fluxo completo (método idêntico ao run.py)
        resultado = flow_manager.executar_fluxo_completo(
            disciplina=request.disciplina,
            request_id=request.request_id or f"api_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        
        # Processar resultado (estrutura idêntica ao run.py)
        if resultado.success and resultado.questao:
            # Converter questão para dict para serialização JSON
            questao_dict = resultado.questao.model_dump(mode='json')
            
            # Metadados equivalentes ao run.py
            metadata = {
                "id_questao": questao_dict.get("id_questao"),
                "total_perguntas": len(questao_dict.get("perguntas", [])),
                "quesitos_fixos": 5,
                "quesitos_especificos": len(questao_dict.get("quesitos_especificos", [])),
                "validacao_estrutural": questao_dict.get("validacao_estrutural"),
                "versao_sistema": questao_dict.get("versao_sistema"),
                "data_geracao": questao_dict.get("data_geracao")
            }
            
            return QuestaoResponse(
                sucesso=True,
                questao=questao_dict,
                erro=None,
                tempo_execucao=resultado.flow_metadata.execution_time_seconds,
                arquivo_salvo=resultado.execution_info.get("arquivo_salvo"),
                disciplina=request.disciplina,
                metadata=metadata
            )
        else:
            # Resposta de erro (estrutura idêntica ao run.py)
            return QuestaoResponse(
                sucesso=False,
                questao=None,
                erro=resultado.error_message,
                tempo_execucao=resultado.flow_metadata.execution_time_seconds,
                arquivo_salvo=None,
                disciplina=request.disciplina,
                metadata={
                    "erro_detalhado": resultado.error_message
                }
            )
    
    except Exception as e:
        # Tratamento de erro equivalente ao run.py
        error_msg = f"Erro crítico na execução: {str(e)}"
        logger.error(f"API: {error_msg}")
        logger.error(f"API: Traceback: {traceback.format_exc()}")
        
        return QuestaoResponse(
            sucesso=False,
            questao=None,
            erro=error_msg,
            tempo_execucao=None,
            arquivo_salvo=None,
            disciplina=request.disciplina,
            metadata={
                "erro_critico": True,
                "traceback": traceback.format_exc()
            }
        )

@app.post("/gerar-questao-simples/{disciplina}")
async def gerar_questao_simples(disciplina: str):
    """
    Endpoint simplificado para geração rápida.
    
    Equivale a executar: python -m src.oral_question_generation.run --disciplina "{disciplina}"
    """
    request = QuestaoRequest(disciplina=disciplina)
    return await gerar_questao(request)

@app.get("/estatisticas")
async def obter_estatisticas():
    """
    Retorna estatísticas do sistema.
    """
    return {
        "total_disciplinas": len(MATERIAS_OPCOES),
        "disciplinas_disponiveis": MATERIAS_OPCOES,
        "versao_api": "2.2",
        "timestamp": datetime.now().isoformat(),
        "funcionalidades": {
            "crews": ["question_crew", "answer_crew"],
            "formatacao": "deterministica",
            "quesitos_fixos": 5,
            "quesitos_especificos": "via_llm",
            "compatibilidade_run_py": True
        }
    }

# ==========================================
# FUNÇÕES AUXILIARES
# ==========================================

def executar_questao_via_api(
    disciplina: str
) -> Dict[str, Any]:
    """
    Função auxiliar que replica exatamente a lógica do run.py.
    
    Esta função pode ser usada internamente para garantir
    que a API tenha o mesmo comportamento do script run.py.
    
    Args:
        disciplina: Disciplina jurídica
        
    Returns:
        Dicionário com resultado equivalente ao run.py
    """
    logger = FlowLogger()
    
    try:
        # Lógica idêntica ao run.py
        flow_manager = FlowManager(logger=logger)
        
        resultado = flow_manager.executar_fluxo_completo(
            disciplina=disciplina,
            request_id=f"api_aux_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        
        # Retorno no formato do run.py
        return {
            "sucesso": resultado.success,
            "questao": resultado.questao,
            "erro": resultado.error_message,
            "tempo_execucao": resultado.flow_metadata.execution_time_seconds,
            "arquivo_salvo": resultado.execution_info.get("arquivo_salvo"),
            "disciplina": disciplina
        }
        
    except Exception as e:
        return {
            "sucesso": False,
            "questao": None,
            "erro": f"Erro crítico na execução: {str(e)}",
            "tempo_execucao": None,
            "arquivo_salvo": None,
            "disciplina": disciplina
        }

# ==========================================
# CONFIGURAÇÃO PARA PRODUÇÃO
# ==========================================

if __name__ == "__main__":
    import uvicorn
    
    # Configuração para desenvolvimento local
    uvicorn.run(
        "api:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    ) 