#!/usr/bin/env python3
"""
Script de diagnóstico completo para identificar problemas de importação.

Este script faz uma verificação abrangente de todas as dependências
e possíveis pontos de falha no sistema.
"""

import sys
import os
from pathlib import Path

# Adicionar src ao path
current_dir = Path(__file__).parent
src_dir = current_dir / "src"
sys.path.insert(0, str(src_dir))

def check_python_version():
    """Verifica a versão do Python."""
    print("🐍 Verificando versão do Python...")
    version = sys.version_info
    print(f"   Versão: {version.major}.{version.minor}.{version.micro}")
    
    if version.major < 3 or (version.major == 3 and version.minor < 8):
        print("   ⚠️ Python 3.8+ recomendado")
        return False
    else:
        print("   ✅ Versão compatível")
        return True

def check_dependencies():
    """Verifica dependências principais."""
    print("\n📦 Verificando dependências principais...")
    
    deps = {
        "crewai": "CrewAI framework",
        "pydantic": "Data validation",
        "dotenv": "Environment variables (python-dotenv)",
        "yaml": "YAML support"
    }
    
    missing = []
    
    for package, description in deps.items():
        try:
            if package == "yaml":
                import yaml
            elif package == "dotenv":
                import dotenv
            else:
                __import__(package)
            print(f"   ✅ {package}: {description}")
        except ImportError:
            print(f"   ❌ {package}: {description} - FALTANDO")
            missing.append(package)
    
    return len(missing) == 0

def check_optional_dependencies():
    """Verifica dependências opcionais."""
    print("\n🔧 Verificando dependências opcionais...")
    
    optional_deps = {
        "qdrant_client": "Busca vetorial",
        "sentence_transformers": "Embeddings",
        "requests": "HTTP requests"
    }
    
    available_count = 0
    
    for package, description in optional_deps.items():
        try:
            __import__(package)
            print(f"   ✅ {package}: {description}")
            available_count += 1
        except ImportError:
            print(f"   ⚠️ {package}: {description} - Opcional, mas recomendado")
    
    # Retorna True se pelo menos uma dependência opcional estiver disponível
    return available_count > 0

def check_environment_variables():
    """Verifica variáveis de ambiente."""
    print("\n🌍 Verificando variáveis de ambiente...")
    
    env_vars = {
        "OPENROUTER_API_KEY": ("Chave para modelos LLM", True),  # (descrição, obrigatória)
        "SERPER_API_KEY": ("Chave para busca web", True),
        "QDRANT_URL": ("URL do Qdrant", True),
        "QDRANT_API_KEY": ("Chave do Qdrant", True)
    }
    
    missing_required = []
    
    for var, (description, required) in env_vars.items():
        value = os.getenv(var)
        if value:
            masked_value = value[:8] + "..." if len(value) > 8 else "***"
            print(f"   ✅ {var}: {description} - {masked_value}")
        else:
            if required:
                print(f"   ❌ {var}: {description} - NECESSÁRIA")
                missing_required.append(var)
            else:
                print(f"   ⚠️ {var}: {description} - Opcional")
    
    return len(missing_required) == 0

def check_file_structure():
    """Verifica estrutura de arquivos."""
    print("\n📁 Verificando estrutura de arquivos...")
    
    important_files = [
        "src/oral_question_generation/__init__.py",
        "src/oral_question_generation/models/__init__.py",
        "src/oral_question_generation/tools/__init__.py",
        "src/oral_question_generation/crews/__init__.py",
        "src/oral_question_generation/flow/__init__.py",
        "src/oral_question_generation/logging/__init__.py",
        "src/oral_question_generation/llms.py",
        "src/oral_question_generation/constants.py",
        "requirements.txt"
    ]
    
    missing_files = []
    
    for file_path in important_files:
        full_path = current_dir / file_path
        if full_path.exists():
            print(f"   ✅ {file_path}")
        else:
            print(f"   ❌ {file_path} - FALTANDO")
            missing_files.append(file_path)
    
    return len(missing_files) == 0

def check_specific_imports():
    """Verifica importações específicas que podem causar problemas."""
    print("\n🔍 Verificando importações específicas...")
    
    specific_tests = [
        ("crewai.tools.BaseTool", "from crewai.tools import BaseTool"),
        ("crewai.flow", "from crewai.flow import Flow, listen, start"),
        ("QdrantVectorTool", "from oral_question_generation.tools.qdrant_vector_tool import QdrantVectorTool"),
        ("WebSearchTool", "from oral_question_generation.tools.web_search_tool import WebSearchTool"),
        ("FlowLogger", "from oral_question_generation.logging import FlowLogger"),
        ("QuestionCrew", "from oral_question_generation.crews.question_crew.question_crew import QuestionCrew")
    ]
    
    failed_imports = []
    
    for name, import_statement in specific_tests:
        try:
            exec(import_statement)
            print(f"   ✅ {name}")
        except Exception as e:
            print(f"   ❌ {name}: {str(e)}")
            failed_imports.append((name, str(e)))
    
    return len(failed_imports) == 0, failed_imports

def check_yaml_configs():
    """Verifica se os arquivos YAML das crews estão corretos."""
    print("\n📄 Verificando arquivos YAML das crews...")
    
    yaml_files = [
        "src/oral_question_generation/crews/question_crew/config/agents.yaml",
        "src/oral_question_generation/crews/question_crew/config/tasks.yaml",
        "src/oral_question_generation/crews/answer_crew/config/agents.yaml",
        "src/oral_question_generation/crews/answer_crew/config/tasks.yaml",
        "src/oral_question_generation/crews/formatter_crew/config/agents.yaml",
        "src/oral_question_generation/crews/formatter_crew/config/tasks.yaml"
    ]
    
    yaml_issues = []
    
    for yaml_file in yaml_files:
        full_path = current_dir / yaml_file
        if full_path.exists():
            try:
                import yaml
                with open(full_path, 'r', encoding='utf-8') as f:
                    yaml.safe_load(f)
                print(f"   ✅ {yaml_file}")
            except Exception as e:
                print(f"   ❌ {yaml_file}: {str(e)}")
                yaml_issues.append((yaml_file, str(e)))
        else:
            print(f"   ❌ {yaml_file}: Arquivo não encontrado")
            yaml_issues.append((yaml_file, "Arquivo não encontrado"))
    
    return len(yaml_issues) == 0, yaml_issues

def main():
    """Executa diagnóstico completo."""
    print("=" * 70)
    print("🔧 DIAGNÓSTICO COMPLETO - Sistema de Questões Jurídicas")
    print("=" * 70)
    
    checks = [
        ("Versão do Python", check_python_version),
        ("Dependências principais", check_dependencies),
        ("Dependências opcionais", check_optional_dependencies),
        ("Variáveis de ambiente", check_environment_variables),
        ("Estrutura de arquivos", check_file_structure),
    ]
    
    results = {}
    
    for check_name, check_func in checks:
        try:
            result = check_func()
            results[check_name] = result
        except Exception as e:
            print(f"   💥 Erro inesperado em {check_name}: {e}")
            results[check_name] = False
    
    # Verificações especiais que retornam mais informações
    import_success, failed_imports = check_specific_imports()
    results["Importações específicas"] = import_success
    
    yaml_success, yaml_issues = check_yaml_configs()
    results["Arquivos YAML"] = yaml_success
    
    # Resumo final
    print("\n" + "=" * 70)
    print("📋 RESUMO DO DIAGNÓSTICO:")
    print("=" * 70)
    
    passed = 0
    failed = 0
    
    for check_name, result in results.items():
        if result:
            print(f"✅ {check_name}")
            passed += 1
        else:
            print(f"❌ {check_name}")
            failed += 1
    
    print(f"\n📊 Resultado: {passed} OK / {failed} Problemas")
    
    # Detalhes de falhas
    if failed_imports:
        print("\n🚨 FALHAS DE IMPORTAÇÃO DETALHADAS:")
        for name, error in failed_imports:
            print(f"   • {name}: {error}")
    
    if yaml_issues:
        print("\n🚨 PROBLEMAS COM YAML:")
        for file, error in yaml_issues:
            print(f"   • {file}: {error}")
    
    # Recomendações
    if failed > 0:
        print("\n💡 RECOMENDAÇÕES:")
        if not results.get("Dependências principais", True):
            print("   • Execute: pip install -r requirements.txt")
        if "OPENROUTER_API_KEY" not in os.environ:
            print("   • Configure OPENROUTER_API_KEY no arquivo .env")
        if failed_imports:
            print("   • Verifique se todas as dependências estão instaladas")
        if yaml_issues:
            print("   • Verifique a sintaxe dos arquivos YAML")
    else:
        print("\n🎉 Sistema pronto para uso!")
    
    return failed == 0

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1) 