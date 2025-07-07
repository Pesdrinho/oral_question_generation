"""
Ponto de entrada principal modernizado do sistema de geração de questões jurídicas orais.

Este módulo fornece a interface principal para executar o sistema
usando FlowManager unificado.
"""

import logging
from typing import Optional, Dict, Any
from datetime import datetime

from .models.flow_models import FlowInput, FlowOutput, FlowMetadata
from .flow.flow_manager import FlowManager
from .constants import MATERIAS

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ===================================================================================================== #
#                                    INTERFACE UNIFICADA                                               #
# ===================================================================================================== #

def executar_fluxo_principal(flow_input: FlowInput) -> FlowOutput:
    """
    Executa o fluxo principal de geração de questões jurídicas orais.
    
    Args:
        flow_input: Dados de entrada com disciplina e configurações
        
    Returns:
        Resultado da execução com questão gerada
    """
    logger.info(f"🚀 INICIANDO GERAÇÃO DE QUESTÃO ORAL")
    logger.info(f"📚 Disciplina: {flow_input.disciplina}")
    logger.info(f"🔢 Número de perguntas: {flow_input.numero_perguntas}")
    logger.info(f"🏭 Ambiente: {flow_input.environment}")
    
    start_time = datetime.now()
    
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
        error_msg = f"Erro na execução: {str(e)}"
        logger.error(error_msg)
        
        # Criar output de erro
        execution_time = (datetime.now() - start_time).total_seconds()
        metadata = FlowMetadata(
            start_time=start_time,
            end_time=datetime.now(),
            execution_time_seconds=execution_time
        )
        
        return FlowOutput(
            questao=None,
            status="error",
            mensagem=f"Falha na execução: {str(e)}",
            success=False,
            error_message=error_msg,
            execution_info={
                "erro_ocorrido": True,
                "disciplina": flow_input.disciplina,
                "tempo_execucao": execution_time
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

# ===================================================================================================== #
#                                    FUNÇÕES AUXILIARES                                                #
# ===================================================================================================== #

def _payload_para_flow_input(payload: Dict[str, Any]) -> FlowInput:
    """
    Converte payload genérico para FlowInput estruturado.
    
    Args:
        payload: Dicionário com parâmetros variáveis
        
    Returns:
        FlowInput: Objeto estruturado para o fluxo
    """
    # Extrair disciplina (obrigatório)
    disciplina = payload.get("disciplina")
    if not disciplina:
        raise ValueError("Campo 'disciplina' é obrigatório")
    
    # Extrair outros parâmetros
    numero_perguntas = payload.get("numero_perguntas", 3)
    environment = payload.get("environment", "prod")
    id_materia = payload.get("id_materia", MATERIAS.get(disciplina, ""))
    
    return FlowInput(
        disciplina=disciplina,
        numero_perguntas=numero_perguntas,
        environment=environment,
        id_materia=id_materia
    )

def solicitar_disciplina() -> str:
    """
    Solicita a disciplina ao usuário interativamente.
    
    Returns:
        Disciplina escolhida
    """
    print("\n=== GERADOR DE QUESTÕES JURÍDICAS ===")
    print("\nEscolha a disciplina da questão:")
    
    for i, materia in enumerate(MATERIAS_OPCOES, 1):
        print(f"{i}. {materia}")
    
    while True:
        try:
            escolha = input("\nDigite o número da disciplina escolhida: ").strip()
            index = int(escolha) - 1
            
            if 0 <= index < len(MATERIAS_OPCOES):
                disciplina = MATERIAS_OPCOES[index]
                print(f"\nDisciplina escolhida: {disciplina}")
                return disciplina
            else:
                print("Número inválido. Tente novamente.")
                
        except ValueError:
            # Tentar correspondência por nome
            for materia in MATERIAS_OPCOES:
                if escolha.lower() in materia.lower():
                    print(f"\nDisciplina escolhida: {materia}")
                    return materia
            
            print("Entrada inválida. Digite um número ou parte do nome da disciplina.")

def exibir_resultado(resultado: FlowOutput):
    """
    Exibe o resultado da execução de forma formatada.
    
    Args:
        resultado: Resultado da execução
    """
    print(f"\n{'='*60}")
    print(f"STATUS: {resultado.status.upper()}")
    print(f"{'='*60}")
    
    # Mostrar mensagem se houver
    if resultado.mensagem:
        print(f"Mensagem: {resultado.mensagem}")
    
    # Mostrar questão se gerada com sucesso
    if resultado.questao:
        print(f"\n{resultado.questao.get_summary()}")
    
    # Mostrar arquivo salvo
    if hasattr(resultado, 'arquivo_salvo') and resultado.arquivo_salvo:
        print(f"\nArquivo salvo em: {resultado.arquivo_salvo}")
    
    # Mostrar metadados se disponíveis
    if resultado.flow_metadata:
        metadata = resultado.flow_metadata
        print(f"\nEstatísticas da Execução:")
        
        if hasattr(metadata, 'total_tokens_used') and metadata.total_tokens_used is not None:
            print(f"- Tokens utilizados: {metadata.total_tokens_used}")
        if hasattr(metadata, 'success_rate') and metadata.success_rate is not None:
            print(f"- Taxa de sucesso: {metadata.success_rate:.1%}")
    
    # Mostrar estado final se disponível
    if resultado.estado_final:
        estado = resultado.estado_final
        if hasattr(estado, 'execution_steps'):
            print(f"\nEtapas executadas: {len(estado.execution_steps)}")
    
    return resultado

async def executar_modo_interativo():
    """
    Executa o sistema em modo interativo completo.
    """
    try:
        # Configurações interativas
        disciplina = solicitar_disciplina()
        
        print("\nConfiguração adicional (pressione Enter para usar padrão):")
        
        # Nível de complexidade
        complexidade_input = input("Nível de complexidade [intermediário]: ").strip()
        nivel_complexidade = complexidade_input if complexidade_input else "intermediário"
        
        # Número de perguntas
        perguntas_input = input("Número de perguntas [2]: ").strip()
        try:
            numero_perguntas = int(perguntas_input) if perguntas_input else 2
        except ValueError:
            numero_perguntas = 2
        
        print(f"\n🚀 Iniciando geração de questão...")
        print(f"   Disciplina: {disciplina}")
        print(f"   Complexidade: {nivel_complexidade}")
        print(f"   Perguntas: {numero_perguntas}")
        
        # Criar FlowInput
        flow_input = FlowInput(
            disciplina=disciplina,
            nivel_complexidade=nivel_complexidade,
            numero_perguntas=numero_perguntas
        )

        # Executar sistema
        resultado = executar_fluxo_principal(flow_input)
        
        # Exibir resultado
        exibir_resultado(resultado)
        
    except KeyboardInterrupt:
        print("\n\nExecução interrompida pelo usuário.")
    except Exception as e:
        print(f"\n❌ Erro durante a execução: {str(e)}")

async def executar_modo_batch(disciplinas: list, 
                       output_dir: str = "outputs_batch"):
    """
    Executa o sistema em modo batch para múltiplas disciplinas.
    
    Args:
        disciplinas: Lista de disciplinas para processar
        output_dir: Diretório para salvar resultados
    """
    print(f"\n🔄 Executando modo batch para {len(disciplinas)} disciplinas...")
    
    flow_manager = FlowManager(output_dir=output_dir)
    resultados = []
    
    for i, disciplina in enumerate(disciplinas, 1):
        print(f"\n[{i}/{len(disciplinas)}] Processando: {disciplina}")
        
        try:
            # Criar FlowInput para cada disciplina
            flow_input = FlowInput(disciplina=disciplina)
            resultado = executar_fluxo_principal(flow_input)
            resultados.append(resultado)
            
            status_icon = "✅" if resultado.status == "success" else "❌"
            print(f"   {status_icon} {resultado.status}")
            
        except Exception as e:
            print(f"   ❌ Erro: {str(e)}")
            continue
    
    # Exibir estatísticas finais
    print(f"\n{'='*50}")
    print("RESUMO DO BATCH")
    print(f"{'='*50}")
    
    stats = flow_manager.obter_estatisticas()
    print(f"Total processado: {stats['total_executions']}")
    print(f"Sucessos: {stats['successful_executions']}")
    print(f"Falhas: {stats['failed_executions']}")
    print(f"Taxa de sucesso: {stats['success_rate']:.1%}")
    print(f"Tempo médio: {stats['average_duration']:.2f}s")

# Ponto de entrada principal
async def main():
    """Ponto de entrada principal da aplicação."""
    import sys
    
    if len(sys.argv) > 1:
        comando = sys.argv[1].lower()
        
        if comando == "batch":
            # Modo batch com todas as disciplinas
            await executar_modo_batch(MATERIAS_OPCOES)
        elif comando == "test":
            # Modo de teste rápido
            flow_input = FlowInput(disciplina="Direito Constitucional")
            resultado = executar_fluxo_principal(flow_input)
            exibir_resultado(resultado)
        else:
            # Tentar usar como disciplina
            disciplina = " ".join(sys.argv[1:])
            flow_input = FlowInput(disciplina=disciplina)
            resultado = executar_fluxo_principal(flow_input)
            exibir_resultado(resultado)
    else:
        # Modo interativo
        await executar_modo_interativo()

if __name__ == "__main__":
    asyncio.run(main()) 