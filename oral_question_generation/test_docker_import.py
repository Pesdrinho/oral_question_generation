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
        # Tentar primeiro com o nome do pacote instalado
        try:
            import oral_question_generation
            print("✅ oral_question_generation importado com sucesso (pacote instalado)")
        except ImportError:
            # Fallback para src.oral_question_generation se estiver no contexto de desenvolvimento
            import src.oral_question_generation as oral_question_generation
            print("✅ oral_question_generation importado com sucesso (src)")
        
        print("\n2. Testando importação da API...")
        try:
            from oral_question_generation.api import app
            print("✅ API importada com sucesso (pacote instalado)")
        except ImportError:
            from src.oral_question_generation.api import app
            print("✅ API importada com sucesso (src)")
        
        print(f"   Aplicação FastAPI: {type(app)}")
        
        print("\n3. Testando importação das funções principais...")
        try:
            from oral_question_generation import executar_fluxo_principal
            print("✅ Função principal importada com sucesso (pacote instalado)")
        except ImportError:
            from src.oral_question_generation import executar_fluxo_principal
            print("✅ Função principal importada com sucesso (src)")
        
        print("\n4. Testando importação dos modelos...")
        try:
            from oral_question_generation.models import FlowInput, FlowOutput
            print("✅ Modelos importados com sucesso (pacote instalado)")
        except ImportError:
            from src.oral_question_generation.models import FlowInput, FlowOutput
            print("✅ Modelos importados com sucesso (src)")
        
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
                try:
                    contents = os.listdir(path)
                    if 'oral_question_generation' in contents:
                        print(f"   📁 oral_question_generation encontrado em {path}")
                    if 'src' in contents:
                        print(f"   📁 src encontrado em {path}")
                except Exception:
                    pass
            else:
                print(f"❌ {path} não existe")
        
        # Verificar estrutura específica
        print("\nVerificando estruturas específicas:")
        check_paths = [
            "/app/src/oral_question_generation",
            "/app/oral_question_generation", 
            "./src/oral_question_generation",
            "./oral_question_generation"
        ]
        
        for check_path in check_paths:
            if os.path.exists(check_path):
                print(f"✅ {check_path} encontrado")
            else:
                print(f"❌ {check_path} não encontrado")
        
        return False
    
    except Exception as e:
        print(f"\n❌ ERRO INESPERADO: {e}")
        return False

if __name__ == "__main__":
    success = test_imports()
    sys.exit(0 if success else 1) 