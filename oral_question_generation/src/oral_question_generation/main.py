"""
Ponto de entrada principal do sistema de geração de questões jurídicas.

Este módulo fornece a interface principal para executar o sistema
refatorado com todas as melhorias implementadas.
"""

import logging
from typing import Optional
from datetime import datetime
import asyncio

from .models import FlowInput, FlowOutput
from .flow import FlowManager
from .constants import MATERIAS_OPCOES

# Configurar logging para debug
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

async def executar_sistema_otimizado(flow_input: FlowInput) -> FlowOutput:
    """
    Executa o sistema de geração de questões jurídicas de forma otimizada.
    
    Args:
        flow_input: Dados de entrada com disciplina e configurações fixas
        
    Returns:
        Resultado da execução com questão gerada
    """
    logger.info(f"🚀 INICIANDO GERAÇÃO DE QUESTÃO")
    logger.info(f"📚 Disciplina: {flow_input.disciplina}")
    logger.info(f"🔢 Número de perguntas: {flow_input.numero_perguntas}")
    logger.info(f"📊 Nível de complexidade: {flow_input.nivel_complexidade}")
    logger.info(f"🏭 Ambiente: {flow_input.environment}")
    
    start_time = datetime.now()
    
    try:
        # Validar disciplina
        if flow_input.disciplina not in MATERIAS_OPCOES:
            logger.error(f"❌ Disciplina inválida: {flow_input.disciplina}")
            raise ValueError(f"Disciplina '{flow_input.disciplina}' não encontrada nas opções disponíveis")
        
        logger.info(f"✅ Disciplina validada com sucesso")
        
        # Criar FlowManager
        logger.info(f"🔧 Inicializando FlowManager...")
        flow_manager = FlowManager()
        
        # Executar fluxo
        logger.info(f"⚡ Executando fluxo de geração...")
        resultado = flow_manager.executar_fluxo(flow_input)
        
        # Log do resultado
        execution_time = (datetime.now() - start_time).total_seconds()
        logger.info(f"⏱️  Tempo de execução: {execution_time:.2f}s")
        logger.info(f"📊 Status final: {resultado.status}")
        
        if resultado.status == "success":
            logger.info(f"✅ QUESTÃO GERADA COM SUCESSO!")
            if hasattr(resultado, 'arquivo_salvo') and resultado.arquivo_salvo:
                logger.info(f"💾 Arquivo salvo em: {resultado.arquivo_salvo}")
        else:
            logger.warning(f"⚠️  Execução finalizada com status: {resultado.status}")
            if resultado.mensagem:
                logger.warning(f"📝 Mensagem: {resultado.mensagem}")
        
        return resultado
        
    except Exception as e:
        execution_time = (datetime.now() - start_time).total_seconds()
        logger.error(f"❌ ERRO DURANTE EXECUÇÃO (após {execution_time:.2f}s): {str(e)}")
        raise

async def executar_sistema(disciplina: str = None, 
                    nivel_complexidade: str = "intermediário",
                    numero_perguntas: int = 2,
                    ambiente: str = "prod") -> FlowOutput:
    """
    Versão legacy da função executar_sistema para compatibilidade.
    Converte parâmetros individuais para FlowInput e chama a versão otimizada.
    
    Args:
        disciplina: Disciplina jurídica (se None, será solicitada interativamente)
        nivel_complexidade: Nível de complexidade da questão
        numero_perguntas: Número de perguntas a gerar
        ambiente: Ambiente de execução (dev, test, prod)
        
    Returns:
        Resultado da execução com questão gerada
    """
    logger.info(f"🔄 Convertendo chamada legacy para formato otimizado...")
    
    # Configurar disciplina se não fornecida
    if not disciplina:
        disciplina = solicitar_disciplina()
    
    # Criar FlowInput otimizado
    flow_input = FlowInput(
        disciplina=disciplina,
        numero_perguntas=numero_perguntas,
        nivel_complexidade=nivel_complexidade,
        environment=ambiente
    )
    
    # Chamar versão otimizada
    return await executar_sistema_otimizado(flow_input)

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
            numero_perguntas = int(perguntas_input) if perguntas_input else 3
        except ValueError:
            numero_perguntas = 3
        
        print(f"\n🚀 Iniciando geração de questão...")
        print(f"   Disciplina: {disciplina}")
        print(f"   Complexidade: {nivel_complexidade}")
        print(f"   Perguntas: {numero_perguntas}")
        
        # Executar sistema
        resultado = await executar_sistema(
            disciplina=disciplina,
            nivel_complexidade=nivel_complexidade,
            numero_perguntas=numero_perguntas
        )
        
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
            resultado = await flow_manager.executar_fluxo_simplificado(disciplina)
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
            resultado = await executar_sistema("Direito Constitucional")
            exibir_resultado(resultado)
        else:
            # Tentar usar como disciplina
            disciplina = " ".join(sys.argv[1:])
            resultado = await executar_sistema(disciplina)
            exibir_resultado(resultado)
    else:
        # Modo interativo
        await executar_modo_interativo()

if __name__ == "__main__":
    asyncio.run(main()) 