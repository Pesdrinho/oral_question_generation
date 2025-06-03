#!/usr/bin/env python3
"""
Teste do módulo principal.
"""

import sys
from pathlib import Path

# Adicionar src ao path
current_dir = Path(__file__).parent
src_dir = current_dir / "src"
sys.path.insert(0, str(src_dir))

def test_main_module():
    try:
        # Testar importação do módulo principal
        print("🔍 Testando importação do módulo principal...")
        from oral_question_generation import sistema_principal
        print("✅ Módulo principal importado com sucesso!")
        
        # Testar importação do __init__
        from oral_question_generation import __version__
        print(f"✅ Versão: {__version__}")
        
        return True
        
    except Exception as e:
        print(f"❌ Erro na importação do módulo principal: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = test_main_module()
    sys.exit(0 if success else 1) 