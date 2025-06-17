#!/usr/bin/env python
"""
Script para testar se as importações funcionam corretamente no container Docker.
Execute este script para verificar se a API pode ser importada sem problemas.
"""

import sys
import os


def test_imports():
    """Testa todas as importações necessárias."""
    print("🔍 Testando importações...")
    print(f"Python path: {sys.path}")
    print(f"PYTHONPATH: {os.environ.get('PYTHONPATH', 'Not set')}")
    print(f"Working directory: {os.getcwd()}")
    
    try:
        print("\n1. Testando importação do módulo principal...")
        import src.oral_question_generation
        print("✅ oral_question_generation importado com sucesso")
        
        print("\n2. Testando importação da API...")
        from src.oral_question_generation.api import app
        print("✅ API importada com sucesso")
        print(f"   Aplicação FastAPI: {type(app)}")
        
        print("\n3. Testando importação das funções principais...")
        from src.oral_question_generation import executar_fluxo_principal
        print("✅ Função principal importada com sucesso")
        
        print("\n4. Testando importação dos modelos...")
        from src.oral_question_generation.models import FlowInput, FlowOutput
        print("✅ Modelos importados com sucesso")
        
        print("\n🎉 TODOS OS TESTES DE IMPORTAÇÃO PASSARAM!")
        return True
        
    except ImportError as e:
        print(f"\n❌ ERRO DE IMPORTAÇÃO: {e}")
        print("\nInformações de debug:")
        print(f"sys.path: {sys.path}")
        
        # Verificar se os diretórios existem
        print("\nVerificando estrutura de diretórios:")
        for path in sys.path:
            if os.path.exists(path):
                print(f"✅ {path} existe")
                if 'oral_question_generation' in os.listdir(path):
                    print(f"   📁 oral_question_generation encontrado em {path}")
            else:
                print(f"❌ {path} não existe")
        
        return False
    
    except Exception as e:
        print(f"\n❌ ERRO INESPERADO: {e}")
        return False

if __name__ == "__main__":
    success = test_imports()
    sys.exit(0 if success else 1) 