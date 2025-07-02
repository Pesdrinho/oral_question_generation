#!/usr/bin/env python3
"""
Script principal para execução do sistema de geração de questões jurídicas.

Este script fornece uma interface simples para executar o fluxo completo
de geração de questões, com logging automático e salvamento de resultados.
"""

# Imports padrão
import os
import sys
import traceback
from datetime import datetime

# Adicionar o diretório raiz ao path se necessário
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Imports locais
from .constants import MATERIAS_OPCOES
from .flow.flow_manager import FlowManager
from .logging import FlowLogger

def executar_questao_juridica(
    disciplina: str = "Direito Constitucional",
    salvar_arquivo: bool = True
):
    """
    Executa a geração de uma questão jurídica completa.
    
    Args:
        disciplina: Disciplina jurídica para a questão
        salvar_arquivo: Se deve salvar o resultado em arquivo
        
    Returns:
        Dicionário com o resultado da execução
    """
    logger = FlowLogger()
    
    try:
        print("=" * 80)
        print("🏛️  SISTEMA DE GERAÇÃO DE QUESTÕES JURÍDICAS ORAIS")
        print("=" * 80)
        print(f"📚 Disciplina: {disciplina}")
        print(f"⏰ Início: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("-" * 80)
        
        # Instanciar o gerenciador de fluxo
        flow_manager = FlowManager(logger=logger)
        
        print("🚀 Iniciando execução do fluxo...")
        
        # Executar fluxo completo
        resultado = flow_manager.executar_fluxo_completo(
            disciplina=disciplina,
            request_id=f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        
        # Exibir resultados
        print("\n" + "=" * 80)
        print("📊 RESULTADOS DA EXECUÇÃO")
        print("=" * 80)
        
        if resultado.success and resultado.questao:
            questao = resultado.questao
            
            print(f"✅ Status: Sucesso")
            print(f"🆔 ID da Questão: {questao.id_questao}")
            print(f"📚 Disciplina: {questao.disciplina}")
            print(f"📝 Total de Perguntas: {len(questao.perguntas)}")
            print(f"🎯 Quesitos Fixos: 5")
            print(f"🔧 Quesitos Específicos: {len(questao.quesitos_especificos)}")
            print(f"⏱️  Tempo de Execução: {resultado.flow_metadata.execution_time_seconds:.2f}s")
            
            # Informações do arquivo salvo
            arquivo_salvo = resultado.execution_info.get("arquivo_salvo")
            if arquivo_salvo:
                print(f"💾 Arquivo Salvo: {arquivo_salvo}")
            
            # Exibir preview do conteúdo
            print("\n" + "-" * 50)
            print("📄 PREVIEW DO CONTEÚDO")
            print("-" * 50)
            
            # Texto de apoio
            texto_apoio = questao.texto_apoio
            if len(texto_apoio) > 200:
                texto_apoio = texto_apoio[:200] + "..."
            print(f"📖 Texto de Apoio: {texto_apoio}")
            
            # Perguntas
            print(f"\n🤔 Perguntas:")
            for i, pergunta in enumerate(questao.perguntas, 1):
                pergunta_preview = pergunta[:150] + "..." if len(pergunta) > 150 else pergunta
                print(f"   {i}. {pergunta_preview}")
            
            # Quesitos específicos
            if questao.quesitos_especificos:
                print(f"\n🎯 Quesitos Específicos:")
                for i, quesito in enumerate(questao.quesitos_especificos, 1):
                    print(f"   {i}. {quesito.quesito_variavel}")
            
        else:
            print(f"❌ Status: Falha")
            print(f"💥 Erro: {resultado.error_message}")
            if resultado.flow_metadata.execution_time_seconds:
                print(f"⏱️  Tempo até Erro: {resultado.flow_metadata.execution_time_seconds:.2f}s")
        
        print("\n" + "=" * 80)
        print("🏁 EXECUÇÃO FINALIZADA")
        print("=" * 80)
        
        # Retornar dados estruturados
        return {
            "sucesso": resultado.success,
            "questao": resultado.questao,
            "erro": resultado.error_message,
            "tempo_execucao": resultado.flow_metadata.execution_time_seconds,
            "arquivo_salvo": resultado.execution_info.get("arquivo_salvo"),
            "disciplina": disciplina
        }
        
    except Exception as e:
        error_msg = f"Erro crítico na execução: {str(e)}"
        print(f"\n💥 {error_msg}")
        print(f"🔍 Detalhes técnicos:\n{traceback.format_exc()}")
        
        return {
            "sucesso": False,
            "questao": None,
            "erro": error_msg,
            "tempo_execucao": None,
            "arquivo_salvo": None,
            "disciplina": disciplina
        }

def executar_interativo():
    """
    Executa o sistema em modo interativo, solicitando inputs do usuário.
    """
    print("🏛️  GERADOR DE QUESTÕES JURÍDICAS ORAIS - MODO INTERATIVO")
    print("=" * 60)
    
    # Exibir opções de disciplinas
    print("\n📚 DISCIPLINAS DISPONÍVEIS:")
    for i, disciplina in enumerate(MATERIAS_OPCOES, 1):
        print(f"  {i:2d}. {disciplina}")
    
    # Selecionar disciplina
    while True:
        try:
            opcao = input(f"\n👉 Selecione a disciplina (1-{len(MATERIAS_OPCOES)}): ").strip()
            if not opcao:
                disciplina = MATERIAS_OPCOES[0]  # Primeira opção como padrão
                break
            
            opcao_num = int(opcao)
            if 1 <= opcao_num <= len(MATERIAS_OPCOES):
                disciplina = MATERIAS_OPCOES[opcao_num - 1]
                break
            else:
                print(f"❌ Opção inválida. Digite um número entre 1 e {len(MATERIAS_OPCOES)}")
        except ValueError:
            print("❌ Digite apenas números")
    
    # Confirmar execução
    print(f"\n🎯 CONFIGURAÇÃO FINAL:")
    print(f"   📚 Disciplina: {disciplina}")
    print(f"   💾 Arquivo será salvo automaticamente")
    
    confirm = input(f"\n✅ Prosseguir com a geração? (s/N): ").strip().lower()
    if confirm not in ['s', 'sim', 'y', 'yes']:
        print("❌ Execução cancelada pelo usuário")
        return
    
    # Executar geração
    return executar_questao_juridica(
        disciplina=disciplina
    )

def main():
    """
    Função principal - determina modo de execução baseado em argumentos.
    """
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Sistema de Geração de Questões Jurídicas Orais",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemplos de uso:
  python -m src.oral_question_generation.run                                    # Modo interativo
  python -m src.oral_question_generation.run --disciplina "Direito Civil"      # Execução direta
        """
    )
    
    parser.add_argument(
        "--disciplina",
        type=str,
        choices=MATERIAS_OPCOES,
        help="Disciplina jurídica para a questão"
    )
    

    
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Não salvar arquivo de saída"
    )
    
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Modo silencioso (apenas resultado final)"
    )
    
    args = parser.parse_args()
    
    # Modo silencioso
    if args.quiet:
        import logging
        logging.basicConfig(level=logging.ERROR)
    
    # Determinar modo de execução
    if args.disciplina:
        # Execução direta com argumentos
        resultado = executar_questao_juridica(
            disciplina=args.disciplina,
            salvar_arquivo=not args.no_save
        )
        
        # Output estruturado para integração
        if args.quiet:
            if resultado["sucesso"]:
                print(f"SUCCESS: {resultado['arquivo_salvo']}")
            else:
                print(f"ERROR: {resultado['erro']}")
                sys.exit(1)
        
    else:
        # Modo interativo
        resultado = executar_interativo()
        
        if resultado and not resultado["sucesso"]:
            sys.exit(1)

if __name__ == "__main__":

    payload = {"disciplina": "Direito Constitucional"}
    response = executar_questao_juridica(**payload)
    print(response)