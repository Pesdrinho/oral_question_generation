#!/usr/bin/env python
"""
API modernizada para o gerador de questões jurídicas orais.

Este módulo fornece uma API unificada que usa EXATAMENTE o mesmo
processo que run.py para garantir correspondência total.

VERSÃO MODERNIZADA: Interface unificada com run.py para questões orais
"""

import asyncio
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel, Field

from .config import MATERIAS, MATERIAS_OPCOES
from .main import executar_fluxo_por_payload

# Configurar logging específico para API
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
api_logger = logging.getLogger("api_oral_questions")

app = FastAPI(
    title="API de Geração de Questões Jurídicas Orais",
    description="API RESTful para geração de questões jurídicas orais",
    version="2.3",
)

# Armazenamento de tarefas em background
tarefas_em_andamento = {}

# As ferramentas legadas ainda mantêm stores em memória. Uma única execução por
# processo impede contaminação enquanto a migração para contexto por instância
# não termina. Amplie somente depois que esses stores forem removidos.
executor = ThreadPoolExecutor(max_workers=int(os.getenv("GENERATION_MAX_WORKERS", "1")))

# ===================================================================================================== #
#                                       MODELOS DE ENTRADA                                             #
# ===================================================================================================== #


class PayloadEntrada(BaseModel):
    """Modelo de entrada unificado para a API."""

    disciplina: str = Field(
        description="Disciplina jurídica para geração da questão oral",
        example="Direito Constitucional",
    )

    environment: str = Field(description="Ambiente de execução", default="prod", example="prod")
    tema: str = Field(default="", description="Tema jurídico opcional e reproduzível")
    context_id: str = Field(default="", description="Contexto preparado por POST /contexts")


class PayloadContexto(BaseModel):
    """Entrada da etapa transparente de preparação, sem gerar conteúdo."""

    disciplina: str
    tema: str = ""


class RespostaAPI(BaseModel):
    """Modelo de resposta unificado da API."""

    status: str = Field(description="Status da execução")
    mensagem: str = Field(description="Mensagem descritiva")
    questao: dict[str, Any] | None = Field(description="Questão oral gerada (se sucesso)")
    tempo_execucao: float = Field(description="Tempo de execução em segundos")
    arquivo_salvo: str | None = Field(description="Caminho do arquivo salvo")
    task_id: str | None = Field(description="ID da tarefa (para execução async)")
    metadata: dict[str, Any] = Field(description="Metadados da execução")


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
    api_logger.info("📡 RECEBIDA REQUISIÇÃO VIA API")
    api_logger.info(f"📚 Disciplina: {payload.disciplina}")

    try:
        # Validação da disciplina
        if payload.disciplina not in MATERIAS_OPCOES:
            raise HTTPException(
                status_code=400,
                detail=f"Disciplina '{payload.disciplina}' não é válida. "
                f"Opções disponíveis: {MATERIAS_OPCOES}",
            )

        # Converter payload para dict (mesmo formato do run.py)
        payload_dict = {"disciplina": payload.disciplina, "environment": payload.environment}
        if payload.tema:
            payload_dict["tema"] = payload.tema
        if payload.context_id:
            payload_dict["context_id"] = payload.context_id

        # Executar usando EXATAMENTE a mesma função que run.py em thread separada
        api_logger.info("🔗 Executando via interface unificada (mesmo que run.py)...")
        start_time = time.time()

        # Executar função síncrona em thread separada para evitar conflito de event loop
        loop = asyncio.get_event_loop()
        resultado = await loop.run_in_executor(executor, executar_fluxo_por_payload, payload_dict)

        execution_time = time.time() - start_time

        # Converter FlowOutput para RespostaAPI (mesmo formato)
        resposta = RespostaAPI(
            status=resultado.status,
            mensagem=resultado.mensagem,
            questao=resultado.questao.model_dump(mode="json") if resultado.questao else None,
            tempo_execucao=execution_time,
            arquivo_salvo=getattr(resultado, "arquivo_salvo", None),
            task_id=None,
            metadata={
                "total_duration": execution_time,
                "timestamp": datetime.now().isoformat(),
                "source": "api.py",
                "payload_original": payload_dict,
                "flow_metadata": resultado.flow_metadata.model_dump()
                if resultado.flow_metadata
                else {},
                "context": {
                    key: resultado.execution_info.get(key)
                    for key in ("context_id", "context_hash", "context_ready")
                },
            },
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
            tempo_execucao=time.time() - start_time if "start_time" in locals() else 0,
            arquivo_salvo=None,
            task_id=None,
            metadata={"timestamp": datetime.now().isoformat(), "source": "api.py", "error": str(e)},
        )


@app.post("/gerar-questao-async", response_model=dict[str, str])
async def gerar_questao_async(payload: PayloadEntrada, background_tasks: BackgroundTasks):
    """
    Gera questão oral de forma assíncrona usando interface unificada.

    Args:
        payload: Dados de entrada padronizados
        background_tasks: Gerenciador de tarefas em background

    Returns:
        Dict com task_id para acompanhamento
    """
    api_logger.info("📡 RECEBIDA REQUISIÇÃO ASYNC VIA API")

    # Validação da disciplina
    if payload.disciplina not in MATERIAS_OPCOES:
        raise HTTPException(
            status_code=400,
            detail=f"Disciplina '{payload.disciplina}' não é válida. "
            f"Opções disponíveis: {MATERIAS_OPCOES}",
        )

    # Gerar ID único para a tarefa
    task_id = f"task_{int(time.time() * 1000)}"

    # Inicializar status da tarefa
    tarefas_em_andamento[task_id] = {
        "status": "iniciando",
        "timestamp_inicio": datetime.now().isoformat(),
        "payload": payload.model_dump(),
    }

    # Adicionar tarefa ao background
    background_tasks.add_task(executar_tarefa_background, task_id, payload)

    api_logger.info(f"📋 Tarefa {task_id} adicionada ao background")

    return {
        "task_id": task_id,
        "mensagem": "Tarefa iniciada. Use /status/{task_id} para acompanhar o progresso.",
        "status": "aceita",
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
        payload_dict = {"disciplina": payload.disciplina, "environment": payload.environment}
        if payload.tema:
            payload_dict["tema"] = payload.tema
        if payload.context_id:
            payload_dict["context_id"] = payload.context_id

        # Executar usando interface unificada em thread separada
        loop = asyncio.get_event_loop()
        resultado = await loop.run_in_executor(executor, executar_fluxo_por_payload, payload_dict)

        # Atualizar com resultado
        tarefas_em_andamento[task_id].update(
            {
                "status": "concluida",
                "timestamp_conclusao": datetime.now().isoformat(),
                "resultado": {
                    "status": resultado.status,
                    "mensagem": resultado.mensagem,
                    "questao": resultado.questao.model_dump(mode="json")
                    if resultado.questao
                    else None,
                    "arquivo_salvo": getattr(resultado, "arquivo_salvo", None),
                    "context": {
                        key: resultado.execution_info.get(key)
                        for key in ("context_id", "context_hash", "context_ready")
                    },
                },
            }
        )

        api_logger.info(f"✅ Tarefa {task_id} concluída com sucesso")

    except Exception as e:
        # Atualizar com erro
        tarefas_em_andamento[task_id].update(
            {"status": "erro", "timestamp_erro": datetime.now().isoformat(), "erro": str(e)}
        )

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
            "preparar_contexto": "/contexts",
            "consultar_contexto": "/contexts/{context_id}",
            "gerar_questao": "/gerar-questao",
            "gerar_questao_async": "/gerar-questao-async",
            "verificar_status": "/status/{task_id}",
            "disciplinas": "/disciplinas",
            "health": "/health",
        },
        "documentacao": "/docs",
    }


@app.get("/health")
async def health_check():
    """Verifica saúde da API."""
    try:
        # Não executar geração completa, apenas verificar que o pipeline importa.
        from .main import executar_fluxo_por_payload  # noqa: F401

        return {
            "status": "healthy",
            "timestamp": datetime.now().isoformat(),
            "correspondencia_run_api": "OK",
            "interface": "funcional",
            "tipo_questao": "ORAL",
        }

    except Exception as e:
        return {"status": "unhealthy", "timestamp": datetime.now().isoformat(), "erro": str(e)}


@app.get("/disciplinas")
async def listar_disciplinas():
    """Lista disciplinas disponíveis."""
    return {
        "disciplinas_disponiveis": MATERIAS_OPCOES,
        "total": len(MATERIAS_OPCOES),
        "mapeamento_ids": MATERIAS,
        "tipo_questao": "ORAL (exclusivo)",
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
        }

        # Executar via interface unificada em thread separada
        start_time = time.time()
        loop = asyncio.get_event_loop()
        resultado = await loop.run_in_executor(executor, executar_fluxo_por_payload, payload_teste)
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
                "tipo_questao": "ORAL",
            },
            "timestamp": datetime.now().isoformat(),
        }

    except Exception as e:
        api_logger.error(f"❌ Erro no teste de correspondência: {e}")
        return {"correspondencia": "ERRO", "erro": str(e), "timestamp": datetime.now().isoformat()}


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
            "correspondencia_total": True,
        },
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

    api_logger.info("🚀 INICIANDO API DE QUESTÕES ORAIS")
    api_logger.info("🔗 Correspondência: run.py ↔️ api.py")
    api_logger.info("📚 Tipo: ORAL (exclusivo)")
    api_logger.info(f"🌐 Endereço: http://{host}:{port}")
    api_logger.info(f"📚 Docs: http://{host}:{port}/docs")

    uvicorn.run(app, host=host, port=port)


# ===================================================================================================== #
#                                    EXEMPLO DE USO                                                    #
# ===================================================================================================== #

if __name__ == "__main__":
    #     # Exemplo de uso unificado
    #     from pprint import pprint

    #     print("🔗 EXEMPLO DE USO DA INTERFACE ORAL")
    #     print("="*50)

    #     # Criar payload exemplo (mesmo usado em run.py)
    #     payload_exemplo = {
    #         "disciplina": "Direito Constitucional",
    #     }

    #     def exemplo_unificado():
    #         print(f"📋 Testando interface...")
    #         print(f"   Disciplina: {payload_exemplo['disciplina']}")
    #         print(f"   Tipo: ORAL (exclusivo)")

    #         try:
    #             # Usar EXATAMENTE a mesma função que run.py
    #             resultado = executar_fluxo_por_payload(payload_exemplo)

    #             print(f"\n✅ RESULTADO:")
    #             print(f"   Status: {resultado.status}")
    #             print(f"   Mensagem: {resultado.mensagem}")

    #             if resultado.questao:
    #                 print(f"   Questão ID: {resultado.questao.id_questao}")

    #             print(f"\n🎯 CORRESPONDÊNCIA GARANTIDA: run.py ↔️ api")

    #         except Exception as e:
    #             print(f"❌ Erro: {e}")

    #     # Executar exemplo
    #     exemplo_unificado()

    print("\n🚀 Iniciando API...")
    iniciar_api()


# ===================================================================================================== #
#                          ENDPOINTS DE PESQUISA, QUALIDADE E JOBS (Fase 8)                             #
# ===================================================================================================== #
#
# Aditivos. Os endpoints antigos (`/gerar-questao`, `/gerar-questao-async`,
# `/status/{task_id}`) seguem com o mesmo contrato, porque há cliente em
# produção dependendo deles.


class PayloadPesquisa(BaseModel):
    """Entrada da pesquisa em fontes oficiais."""

    consulta: str = Field(description="Termos de busca")
    disciplina: str = Field(description="Disciplina jurídica")
    orgao_stj: str = Field(default="CORTE ESPECIAL", description="Órgão julgador do STJ")


@app.post("/contexts")
async def preparar_contexto(payload: PayloadContexto):
    """Executa as tools e persiste o manifesto antes de qualquer geração."""
    if payload.disciplina not in MATERIAS_OPCOES:
        raise HTTPException(
            status_code=400, detail=f"Disciplina '{payload.disciplina}' não é válida"
        )

    from .context_preparer import GenerationContextPreparer

    loop = asyncio.get_event_loop()
    context = await loop.run_in_executor(
        executor,
        lambda: GenerationContextPreparer().prepare(
            payload.disciplina,
            theme=payload.tema,
            research_query=payload.tema,
        ),
    )
    if not context.readiness.ready:
        raise HTTPException(status_code=422, detail=context.summary())
    return context.summary()


@app.get("/contexts/{context_id}")
async def consultar_contexto(context_id: str):
    """Retorna o contexto completo efetivamente entregue aos agentes."""
    from .context_store import context_store

    context = context_store.get(context_id)
    if context is None:
        raise HTTPException(status_code=404, detail=f"contexto '{context_id}' não encontrado")
    return context.model_dump(mode="json")


class PayloadValidacao(BaseModel):
    """Entrada da validação de uma questão já gerada."""

    questao: dict[str, Any] = Field(description="QuestaoJuridica serializada")


@app.post("/research")
async def pesquisar_fontes(payload: PayloadPesquisa):
    """
    Pesquisa fontes oficiais e devolve o bundle de evidências.

    Útil para inspecionar o material antes de gerar: mostra o que cada fonte
    respondeu, e o que falhou, sem gastar uma geração.
    """
    from .research import ResearchOrchestrator
    from .research.evidence_builder import EvidenceBuilderError

    try:
        async with ResearchOrchestrator() as orq:
            bundle, relatorio = await orq.montar_bundle(
                payload.consulta,
                discipline=payload.disciplina,
                orgao_stj=payload.orgao_stj,
            )
    except EvidenceBuilderError as e:
        # Nenhuma fonte produziu material: é resposta legítima, não erro do
        # servidor. 422 diz "o pedido é válido, mas não deu para atendê-lo".
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:
        api_logger.error(f"Erro na pesquisa: {e}")
        raise HTTPException(status_code=502, detail=f"falha ao consultar as fontes: {e}") from e

    return {
        "bundle_id": bundle.bundle_id,
        "disciplina": bundle.discipline,
        "politica": bundle.policy,
        "ancora": {
            "evidence_id": bundle.anchor.evidence_id,
            "titulo": bundle.anchor.title,
            "tribunal": bundle.anchor.tribunal,
            "processo": bundle.anchor.process_number,
            "relator": bundle.anchor.rapporteur,
            "data_decisao": (
                bundle.anchor.decision_date.isoformat() if bundle.anchor.decision_date else None
            ),
            "autoridade": bundle.anchor.authority_level,
            "verificacao": bundle.anchor.verification_status,
            "palavras": bundle.anchor.palavras,
            "url_oficial": bundle.anchor.official_url,
        },
        "total_itens": len(bundle.items),
        "palavras_totais": bundle.palavras_totais,
        "tem_fonte_primaria": bundle.tem_fonte_primaria_oficial,
        "fontes_consultadas": relatorio.fontes_consultadas,
        "fontes_vazias": relatorio.fontes_vazias,
        "fontes_com_falha": relatorio.fontes_com_falha,
    }


@app.post("/questions/validate")
async def validar_questao(payload: PayloadValidacao):
    """
    Pontua e roda os gates sobre uma questão já gerada.

    Idempotente para a mesma entrada e a mesma versão de score: não gera nada,
    apenas avalia. É como se compara o score com o julgamento humano sem pagar
    por uma nova geração.
    """
    from .models.final_output import QuestaoJuridica
    from .validation import avaliar_gates, avaliar_questao, resumo_gates
    from .validation.base import ContextoAvaliacao

    try:
        questao = QuestaoJuridica.model_validate(payload.questao)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"questão inválida: {e}") from e

    contexto = ContextoAvaliacao(
        disciplina=questao.disciplina,
        texto_apoio=questao.texto_apoio,
        perguntas=list(questao.perguntas or []),
        padrao_resposta=questao.padrao_resposta or "",
        quesitos_especificos=list(questao.quesitos_especificos or []),
        referencias_rag=questao.referencias_rag,
        documento_ancora_titulo=(questao.auditoria_qualidade or {}).get("documento_ancora"),
    )

    gates = avaliar_gates(contexto)
    relatorio = avaliar_questao(contexto, gates=gates, usar_embedding=False)

    return {
        "id_questao": questao.id_questao,
        "score_version": relatorio.score_version,
        "score_mode": relatorio.score_mode,
        "quality_score": relatorio.quality_score,
        "confidence_score": round(relatorio.confidence_score, 3),
        "veredicto_score": relatorio.verdict,
        "veredicto_vigente": questao.veredicto,
        "publicavel": relatorio.publicavel,
        "dimensoes": [
            {
                "dimensao": d.dimension,
                "score": round(d.score, 1),
                "peso": round(d.weight, 3),
                "confianca": round(d.confidence, 2),
                "achados": d.findings[:5],
                "recomendacoes": d.recommendations[:5],
            }
            for d in relatorio.dimensions
        ],
        "gates": resumo_gates(gates),
        "motivos": relatorio.motivos(),
    }


@app.get("/jobs/{job_id}")
async def consultar_job(job_id: str):
    """
    Consulta um job assíncrono.

    Diferente de `/status/{task_id}`, sobrevive a restart do contêiner: o
    estado fica em disco, não num dicionário de memória.
    """
    from .api_jobs import job_store

    job = job_store.buscar(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"job '{job_id}' não encontrado")
    return job.para_dict()


@app.get("/jobs")
async def listar_jobs(limite: int = 20):
    """Jobs recentes, do mais novo para o mais antigo."""
    from .api_jobs import job_store

    jobs = job_store.listar(limite=min(limite, 100))
    return {
        "total": len(jobs),
        "jobs": [
            {
                "job_id": j.job_id,
                "status": j.status,
                "disciplina": j.disciplina,
                "criado_em": j.criado_em,
                "atualizado_em": j.atualizado_em,
                "erro": j.erro,
            }
            for j in jobs
        ],
    }


@app.get("/config")
async def configuracao():
    """
    O que está configurado neste container e de onde cada valor veio.

    Serve para responder, em um `curl`, a pergunta que sobra depois de todo
    deploy: as variáveis sobreviveram? Um redeploy de stack descarta qualquer
    variável editada fora do compose, e até aqui isso só era perceptível
    quando a geração já falhava.

    Nenhum valor secreto é exposto — apenas presença e origem.
    """
    from .config.secrets import estado_da_configuracao

    return estado_da_configuracao()


@app.get("/quality/policy")
async def politica_de_qualidade():
    """
    Régua vigente: pesos, limiares e modo de operação.

    Sem isto, um score de 82 não significa nada — é preciso saber com que peso
    cada dimensão entrou e se o modo é shadow.
    """
    from .models.evidence import politica_vigente
    from .models.quality_score import (
        CONFIANCA_MINIMA,
        SCORE_MINIMO_APTA,
        SCORE_MINIMO_REVISAR,
    )
    from .validation.score_aggregator import POLITICA_PADRAO, carregar_politica

    config = carregar_politica(POLITICA_PADRAO)
    return {
        "score_version": config.get("version", POLITICA_PADRAO),
        "calibrado": config.get("calibrado", False),
        "pesos": config.get("weights", {}),
        "limiares": {
            "apta": SCORE_MINIMO_APTA,
            "revisar": SCORE_MINIMO_REVISAR,
            "confianca_minima": CONFIANCA_MINIMA,
        },
        "evidence_policy": politica_vigente(),
        "flags": {
            "USE_QUALITY_SCORING": os.getenv("USE_QUALITY_SCORING", "true"),
            # O default precisa espelhar o de `questao_flow._evidencia_habilitada`.
            # Quando divergiam, este endpoint relatava a pesquisa em fontes
            # oficiais como desligada enquanto o fluxo a executava ligada.
            "USE_EVIDENCE_PIPELINE": os.getenv("USE_EVIDENCE_PIPELINE", "true"),
            "USE_REGENERATION": os.getenv("USE_REGENERATION", "false"),
            "ANCHOR_SCOPE": os.getenv("ANCHOR_SCOPE", "documento"),
        },
    }
