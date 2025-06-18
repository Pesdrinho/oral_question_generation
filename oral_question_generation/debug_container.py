#!/usr/bin/env python3
"""
Script de diagnóstico detalhado para debug do container Docker.
"""

import sys
import os
import importlib.util

def print_separator(title):
    print(f"\n{'='*60}")
    print(f" {title}")
    print(f"{'='*60}")

def debug_environment():
    print_separator("AMBIENTE")
    print(f"Python version: {sys.version}")
    print(f"Working directory: {os.getcwd()}")
    print(f"PYTHONPATH: {os.environ.get('PYTHONPATH', 'NOT SET')}")
    
def debug_sys_path():
    print_separator("SYS.PATH")
    for i, path in enumerate(sys.path):
        exists = "✅" if os.path.exists(path) else "❌"
        print(f"{i:2d}. {exists} {path}")

def debug_directory_structure():
    print_separator("ESTRUTURA DE DIRETÓRIOS")
    
    # Verificar estrutura atual
    print(f"Conteúdo de {os.getcwd()}:")
    try:
        for item in sorted(os.listdir(".")):
            path = os.path.join(".", item)
            if os.path.isdir(path):
                print(f"  📁 {item}/")
            else:
                print(f"  📄 {item}")
    except Exception as e:
        print(f"❌ Erro: {e}")
    
    # Verificar src/
    print(f"\nConteúdo de ./src/:")
    try:
        for item in sorted(os.listdir("./src/")):
            path = os.path.join("./src/", item)
            if os.path.isdir(path):
                print(f"  📁 {item}/")
            else:
                print(f"  📄 {item}")
    except Exception as e:
        print(f"❌ Erro: {e}")
    
    # Verificar src/oral_question_generation/
    print(f"\nConteúdo de ./src/oral_question_generation/:")
    try:
        for item in sorted(os.listdir("./src/oral_question_generation/")):
            path = os.path.join("./src/oral_question_generation/", item)
            if os.path.isdir(path):
                print(f"  📁 {item}/")
            else:
                print(f"  📄 {item}")
    except Exception as e:
        print(f"❌ Erro: {e}")

def test_manual_import():
    print_separator("TESTE DE IMPORTAÇÃO MANUAL")
    
    # Testar diferentes formas de importação
    import_tests = [
        ("import oral_question_generation", lambda: __import__('oral_question_generation')),
        ("from oral_question_generation.api import app", lambda: __import__('oral_question_generation.api', fromlist=['app'])),
        ("import sys; sys.path.append('/app/src'); import oral_question_generation", 
         lambda: (sys.path.append('/app/src'), __import__('oral_question_generation'))[1]),
    ]
    
    for desc, test_func in import_tests:
        try:
            print(f"\n🧪 Testando: {desc}")
            result = test_func()
            print(f"✅ Sucesso! Resultado: {type(result)}")
            if hasattr(result, '__file__'):
                print(f"   Arquivo: {result.__file__}")
        except Exception as e:
            print(f"❌ Falhou: {e}")

def test_direct_file_import():
    print_separator("TESTE DE IMPORTAÇÃO DIRETA")
    
    # Tentar importar diretamente o arquivo
    api_paths = [
        "/app/src/oral_question_generation/api.py",
        "/app/oral_question_generation/api.py",
        "./src/oral_question_generation/api.py",
        "./oral_question_generation/api.py"
    ]
    
    for api_path in api_paths:
        print(f"\n🔍 Verificando: {api_path}")
        if os.path.exists(api_path):
            print(f"✅ Arquivo existe!")
            try:
                spec = importlib.util.spec_from_file_location("api", api_path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                print(f"✅ Importação direta bem-sucedida!")
                if hasattr(module, 'app'):
                    print(f"   App encontrado: {type(module.app)}")
                else:
                    print(f"   ❌ Atributo 'app' não encontrado no módulo")
            except Exception as e:
                print(f"❌ Erro na importação direta: {e}")
        else:
            print(f"❌ Arquivo não existe")

def test_uvicorn_command():
    print_separator("TESTE DO COMANDO UVICORN")
    
    commands = [
        "uvicorn oral_question_generation.api:app --help",
        "python -m uvicorn oral_question_generation.api:app --help",
        "python -c 'from oral_question_generation.api import app; print(type(app))'",
        "python -c 'import sys; sys.path.append(\"/app/src\"); from oral_question_generation.api import app; print(type(app))'"
    ]
    
    for cmd in commands:
        print(f"\n🔧 Testando comando: {cmd}")
        try:
            import subprocess
            result = subprocess.run(cmd.split(), capture_output=True, text=True, timeout=10)
            if result.returncode == 0:
                print(f"✅ Sucesso!")
                if result.stdout:
                    print(f"   Saída: {result.stdout.strip()}")
            else:
                print(f"❌ Falhou (código {result.returncode})")
                if result.stderr:
                    print(f"   Erro: {result.stderr.strip()}")
        except Exception as e:
            print(f"❌ Erro ao executar: {e}")

def main():
    print("🔍 DIAGNÓSTICO COMPLETO DO CONTAINER")
    
    debug_environment()
    debug_sys_path()
    debug_directory_structure()
    test_manual_import()
    test_direct_file_import()
    test_uvicorn_command()
    
    print_separator("CONCLUSÃO")
    print("📋 Diagnóstico concluído!")
    print("💡 Analise os resultados acima para identificar o problema.")

if __name__ == "__main__":
    main() 