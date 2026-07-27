"""
Ponto de entrada principal modernizado do sistema de geração de questões jurídicas orais.

Este módulo fornece a interface principal para executar o sistema
usando FlowManager unificado.
"""

# Imports padrão
import logging
import time
from datetime import datetime
from typing import Dict, Any

# Imports locais  
from .flow.flow_manager import FlowManager
from .log_utils.flow_logger import FlowLogger
from .models.flow_models import FlowInput, FlowOutput, FlowMetadata
from .config import MATERIAS_OPCOES

# Configurar logging básico
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = FlowLogger()

def executar_fluxo_principal(flow_input: FlowInput) -> FlowOutput:
    """
    Executa o fluxo principal de geração de questões orais.
    
    Args:
        flow_input: Dados de entrada com disciplina e configurações
        
    Returns:
        FlowOutput: Resultado da execução com questão ou erro
    """
    start_time = datetime.now()
    
    logger.info("🚀 INICIANDO GERAÇÃO DE QUESTÃO ORAL")
    logger.info(f"📚 Disciplina: {flow_input.disciplina}")
    logger.info(f"🏭 Ambiente: {flow_input.environment}")
    
    try:
        # Inicializar FlowManager
        flow_manager = FlowManager()
        
        # Executar fluxo (interface síncrona)
        logger.info("🔗 Executando via FlowManager...")
        
        # Executar usando método existente do FlowManager
        resultado = flow_manager.executar_fluxo_completo(
            disciplina=flow_input.disciplina,
            request_id=f"{flow_input.environment}_{start_time.strftime('%Y%m%d_%H%M%S')}"
        )
        
        # Calcular tempo de execução
        execution_time = (datetime.now() - start_time).total_seconds()
        
        # Atualizar metadados
        if resultado.flow_metadata:
            resultado.flow_metadata.execution_time_seconds = execution_time
        
        # Adicionar informações de status e mensagem
        if resultado.success:
            resultado.status = "success"
            resultado.mensagem = f"Questão oral gerada com sucesso em {execution_time:.2f}s"
            
            # Tentar salvar arquivo se questão foi gerada
            if resultado.questao:
                arquivo_salvo = flow_manager._salvar_questao_arquivo(
                    resultado.questao, 
                    flow_input.disciplina
                )
                resultado.arquivo_salvo = arquivo_salvo
                resultado.execution_info["arquivo_salvo"] = arquivo_salvo
        else:
            resultado.status = "error"
            resultado.mensagem = f"Erro na geração: {resultado.error_message}"
        
        # Log final
        logger.info(f"✅ EXECUÇÃO COMPLETA EM {execution_time:.2f}s")
        logger.info(f"📋 Status: {resultado.status}")
        logger.info(f"💬 Mensagem: {resultado.mensagem}")
        
        return resultado
        
    except Exception as e:
        error_msg = f"Erro na execução principal: {str(e)}"
        logger.error(error_msg)
        
        # Criar metadata de erro
        metadata = FlowMetadata(
            start_time=start_time,
            end_time=datetime.now(),
            execution_time_seconds=(datetime.now() - start_time).total_seconds()
        )
        
        # Criar output de erro
        return FlowOutput(
            questao=None,
            status="error",
            mensagem=f"Erro na execução: {str(e)}",
            success=False,
            error_message=error_msg,
            execution_info={
                "erro_ocorrido": True,
                "disciplina": flow_input.disciplina
            },
            flow_metadata=metadata
        )

# ===================================================================================================== #
#                              INTERFACE SIMPLIFICADA PARA PAYLOADS                                    #
# ===================================================================================================== #

def executar_fluxo_por_payload(payload: Dict[str, Any]) -> FlowOutput:
    """
    Executa o fluxo usando payload genérico (ideal para API).
    
    Args:
        payload: Payload com parâmetros variáveis
        
    Returns:
        FlowOutput: Resultado padronizado da execução
    """
    logger.info("🔗 EXECUTANDO FLUXO POR PAYLOAD")
    
    try:
        # Converter payload para FlowInput
        flow_input = _payload_para_flow_input(payload)
        
        # Executar fluxo principal
        return executar_fluxo_principal(flow_input)
        
    except Exception as e:
        error_msg = f"Erro na execução por payload: {str(e)}"
        logger.error(error_msg)
        
        # Criar output de erro
        metadata = FlowMetadata(
            start_time=datetime.now(),
            end_time=datetime.now(),
            execution_time_seconds=0.0
        )
        
        return FlowOutput(
            questao=None,
            status="error",
            mensagem=f"Erro no processamento do payload: {str(e)}",
            success=False,
            error_message=error_msg,
            execution_info={
                "erro_ocorrido": True,
                "payload_original": payload
            },
            flow_metadata=metadata
        )

def _payload_para_flow_input(payload: Dict[str, Any]) -> FlowInput:
    """
    Converte payload genérico para FlowInput estruturado.
    
    Args:
        payload: Dicionário com dados de entrada
        
    Returns:
        FlowInput validado

    Raises:
        ValueError: se a disciplina informada não for suportada. Substituí-la
            silenciosamente produziria uma questão de matéria diferente da
            solicitada, sem que o chamador percebesse.
    """
    # Extrair disciplina
    disciplina = payload.get("disciplina", "Direito Civil")

    # Validar disciplina
    if disciplina not in MATERIAS_OPCOES:
        raise ValueError(
            f"Disciplina '{disciplina}' não é suportada. "
            f"Disciplinas disponíveis: {', '.join(MATERIAS_OPCOES)}"
        )

    # Extrair environment
    environment = payload.get("environment", "prod")
    
    # Criar FlowInput (numero_perguntas sempre fixo em 2)
    return FlowInput(
        disciplina=disciplina,
        environment=environment
    )

# ===================================================================================================== #
#                                        INTERFACE INTERATIVA                                           #
# ===================================================================================================== #

def executar_fluxo_interativo():
    """
    Executa o fluxo de forma interativa para desenvolvimento e testes.
    """
    print("=" * 70)
    print("🎯 GERADOR DE QUESTÕES ORAIS JURÍDICAS")
    print("=" * 70)
    
    # Solicitar disciplina
    print("\n📚 Disciplinas disponíveis:")
    for i, disciplina in enumerate(MATERIAS_OPCOES, 1):
        print(f"   {i}. {disciplina}")
    
    while True:
        try:
            escolha = input(f"\nEscolha uma disciplina (1-{len(MATERIAS_OPCOES)}): ").strip()
            if escolha.isdigit():
                idx = int(escolha) - 1
                if 0 <= idx < len(MATERIAS_OPCOES):
                    disciplina = MATERIAS_OPCOES[idx]
                    break
            print("❌ Escolha inválida. Tente novamente.")
        except KeyboardInterrupt:
            print("\n\n👋 Execução cancelada pelo usuário.")
            return
    
    # Número de perguntas sempre fixo em 2
    print(f"\n🔢 Número de perguntas: 2 (fixo)")
    
    # Environment
    environment = input("\n🏭 Ambiente [prod]: ").strip() or "prod"
    
    # Resumo das escolhas
    print(f"\n📋 RESUMO DA EXECUÇÃO")
    print(f"   Disciplina: {disciplina}")
    print(f"   Perguntas: 2 (fixo)")
    print(f"   Ambiente: {environment}")
    
    confirmar = input("\n▶️  Confirmar execução? (s/N): ").strip().lower()
    if confirmar not in ['s', 'sim', 'y', 'yes']:
        print("❌ Execução cancelada.")
        return
    
    # Executar
    flow_input = FlowInput(
        disciplina=disciplina,
        environment=environment
    )
    
    try:
        resultado = executar_fluxo_principal(flow_input)
        
        # Exibir resultado simplificado
        print(f"\n{'='*70}")
        print(f"📋 RESULTADO: {resultado.status.upper()}")
        print(f"{'='*70}")
        print(f"💬 {resultado.mensagem}")
        
        if resultado.questao:
            print(f"\n🎯 Questão gerada: {resultado.questao.id_questao}")
            print(f"📁 Arquivo: {resultado.execution_info.get('arquivo_salvo', 'Não salvo')}")
        
    except Exception as e:
        print(f"\n❌ Erro na execução: {str(e)}")

if __name__ == "__main__":
    # Executar de forma interativa quando chamado diretamente
    try:
        executar_fluxo_interativo()
    except KeyboardInterrupt:
        print("\n\n👋 Programa encerrado pelo usuário.")
    except Exception as e:
        print(f"\n❌ Erro não tratado: {str(e)}")
        raise 