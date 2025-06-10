#!/usr/bin/env python3
"""
Script principal para execução do sistema de geração de questões jurídicas.

Este script serve como ponto de entrada unificado para executar o sistema
refatorado com todas as funcionalidades implementadas.
"""

import sys
import os
from pathlib import Path

# Adicionar o diretório src ao path para imports
current_dir = Path(__file__).parent
src_dir = current_dir.parent
sys.path.insert(0, str(src_dir))

def main():
    """
    Função principal que executa o sistema de geração de questões jurídicas.
    
    Este é o ponto de entrada unificado que utiliza o sistema refatorado
    com todas as melhorias implementadas.
    """
    try:
        # Importar o sistema refatorado
        from oral_question_generation.src.oral_question_generation.main import main as sistema_refatorado
        
        print("=== SISTEMA DE GERAÇÃO DE QUESTÕES JURÍDICAS ===")
        print("Versão Refatorada - Arquitetura Modular")
        print("=" * 55)
        
        # Executar o sistema refatorado
        sistema_refatorado()
        
    except ImportError as e:
        print(f"❌ Erro de importação: {e}")
        print("Verifique se todas as dependências estão instaladas.")
        print("Execute: pip install -r requirements.txt")
        sys.exit(1)
        
    except KeyboardInterrupt:
        print("\n\n🛑 Execução interrompida pelo usuário.")
        sys.exit(0)
        
    except Exception as e:
        print(f"\n❌ Erro durante a execução: {e}")
        print("\nPara mais informações, consulte os logs em 'logs/'")
        sys.exit(1)

def executar_teste_rapido():
    """
    Executa um teste rápido do sistema com configurações padrão.
    """
    try:
        from oral_question_generation.src.oral_question_generation.main import executar_sistema
        
        print("🧪 Executando teste rápido do sistema...")
        
        resultado = executar_sistema(
            disciplina="Direito Constitucional",
            nivel_complexidade="intermediário",
            numero_perguntas=2,
            ambiente="test"
        )
        
        print(f"\n✅ Teste concluído - Status: {resultado.status}")
        
        if resultado.questao:
            print(f"📝 Questão gerada com sucesso!")
            if (hasattr(resultado.questao, 'score_qualidade') and 
                resultado.questao.score_qualidade is not None):
                print(f"📊 Score de qualidade: {resultado.questao.score_qualidade:.2f}")
            else:
                print("📊 Score de qualidade: não disponível")
        
        return resultado.status == "success"
        
    except Exception as e:
        print(f"❌ Erro no teste: {e}")
        return False

def executar_batch_completo():
    """
    Executa o sistema em modo batch para todas as disciplinas.
    """
    try:
        from oral_question_generation.src.oral_question_generation.main import executar_modo_batch
        from oral_question_generation.constants import MATERIAS_OPCOES
        
        print("🔄 Executando processamento em lote...")
        
        executar_modo_batch(
            disciplinas=MATERIAS_OPCOES[:5],  # Primeiras 5 disciplinas
            output_dir="outputs/batch_completo"
        )
        
    except Exception as e:
        print(f"❌ Erro no batch: {e}")

def verificar_dependencias():
    """
    Verifica se todas as dependências necessárias estão disponíveis.
    """
    dependencias_obrigatorias = [
        "crewai",
        "pydantic", 
        "dotenv"
    ]
    
    dependencias_opcionais = [
        "qdrant_client",
        "sentence_transformers"
    ]
    
    print("🔍 Verificando dependências...")
    
    problemas = []
    
    for dep in dependencias_obrigatorias:
        try:
            __import__(dep)
            print(f"  ✅ {dep}")
        except ImportError:
            problemas.append(f"❌ {dep} (OBRIGATÓRIA)")
    
    for dep in dependencias_opcionais:
        try:
            __import__(dep)
            print(f"  ✅ {dep}")
        except ImportError:
            print(f"  ⚠️  {dep} (opcional - algumas funcionalidades podem não estar disponíveis)")
    
    if problemas:
        print("\n🚨 PROBLEMAS ENCONTRADOS:")
        for problema in problemas:
            print(f"  {problema}")
        print("\nInstale as dependências com: pip install -r requirements.txt")
        return False
    
    print("✅ Todas as dependências obrigatórias estão disponíveis!")
    return True

def exibir_ajuda():
    """
    Exibe informações de ajuda sobre como usar o script.
    """
    print("""
📖 AJUDA - Sistema de Geração de Questões Jurídicas

USO:
    python run.py [comando]

COMANDOS DISPONÍVEIS:
    
    (sem comando)   - Executa o sistema em modo interativo
    test           - Executa teste rápido do sistema  
    batch          - Executa processamento em lote (5 disciplinas)
    deps           - Verifica dependências instaladas
    help           - Exibe esta ajuda

EXEMPLOS:
    python run.py                    # Modo interativo
    python run.py test              # Teste rápido
    python run.py "Direito Civil"   # Disciplina específica
    python run.py batch             # Modo batch

ARQUIVOS DE CONFIGURAÇÃO:
    - .env                          # Chaves de API
    - constants.py                  # Configurações do sistema
    - logs/                        # Logs de execução
    - outputs/                     # Questões geradas

Para mais informações, consulte a documentação do projeto.
""")

if __name__ == "__main__":
    # Processar argumentos de linha de comando
    if len(sys.argv) > 1:
        comando = sys.argv[1].lower()
        
        if comando in ["help", "-h", "--help"]:
            exibir_ajuda()
        elif comando == "test":
            if not verificar_dependencias():
                sys.exit(1)
            sucesso = executar_teste_rapido()
            sys.exit(0 if sucesso else 1)
        elif comando == "batch":
            if not verificar_dependencias():
                sys.exit(1)
            executar_batch_completo()
        elif comando == "deps":
            verificar_dependencias()
        else:
            # Tratar como disciplina específica
            disciplina = " ".join(sys.argv[1:])
            try:
                from oral_question_generation.src.oral_question_generation.main import executar_sistema, exibir_resultado
                resultado = executar_sistema(disciplina)
                exibir_resultado(resultado)
            except Exception as e:
                print(f"❌ Erro: {e}")
                sys.exit(1)
    else:
        # Modo padrão (interativo)
        if not verificar_dependencias():
            sys.exit(1)
        main() 