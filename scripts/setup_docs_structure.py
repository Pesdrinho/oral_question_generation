#!/usr/bin/env python3
"""
Script para criar estrutura de pastas para documentos por disciplina.

Este script cria automaticamente uma pasta para cada disciplina jurídica
definida em constants.py, facilitando a organização dos documentos
que serão vetorizados.
"""

import sys
from pathlib import Path

# Adicionar diretório src ao path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

# Importar apenas as constantes necessárias sem carregar todo o módulo
import importlib.util

constants_path = Path(__file__).parent.parent / "src" / "oral_question_generation" / "constants.py"
spec = importlib.util.spec_from_file_location("constants", constants_path)
constants = importlib.util.module_from_spec(spec)
spec.loader.exec_module(constants)
MATERIAS = constants.MATERIAS


def normalizar_nome_pasta(disciplina: str) -> str:
    """
    Normaliza o nome da disciplina para nome de pasta.
    
    Args:
        disciplina: Nome da disciplina (ex: "Direito Constitucional")
        
    Returns:
        Nome normalizado (ex: "Direito_Constitucional")
    """
    return disciplina.replace(" ", "_")


def setup_docs_structure():
    """Cria estrutura de pastas para documentos por disciplina."""
    # Caminho para pasta docs
    docs_dir = Path(__file__).parent.parent / "src" / "docs"
    docs_dir.mkdir(exist_ok=True)
    
    print(f"Criando estrutura de pastas em: {docs_dir}")
    print(f"Total de disciplinas: {len(MATERIAS)}\n")
    
    pastas_criadas = []
    pastas_existentes = []
    
    for disciplina in MATERIAS.keys():
        # Normalizar nome (remover espaços)
        nome_pasta = normalizar_nome_pasta(disciplina)
        pasta_disciplina = docs_dir / nome_pasta
        
        # Criar pasta se não existir
        if not pasta_disciplina.exists():
            pasta_disciplina.mkdir(exist_ok=True)
            pastas_criadas.append(disciplina)
        else:
            pastas_existentes.append(disciplina)
        
        # Criar README.md em cada pasta
        readme = pasta_disciplina / "README.md"
        if not readme.exists():
            readme_content = f"""# {disciplina}

Esta pasta contém documentos jurídicos de {disciplina} que serão vetorizados e indexados no vector store.

## Formatos Suportados

- PDF (`.pdf`)
- Word (`.doc`, `.docx`)
- Texto (`.txt`)
- Markdown (`.md`)

## Como Usar

1. Coloque seus documentos nesta pasta
2. Execute o script de vetorização:
   ```bash
   python scripts/chunking_pipeline.py --local src/docs --use-llm
   ```

Os documentos serão automaticamente associados à disciplina "{disciplina}" através dos metadados.
"""
            readme.write_text(readme_content, encoding="utf-8")
    
    # Relatório
    print("=" * 60)
    if pastas_criadas:
        print(f"✅ {len(pastas_criadas)} pastas criadas:")
        for disciplina in pastas_criadas:
            print(f"   - {normalizar_nome_pasta(disciplina)}")
    
    if pastas_existentes:
        print(f"\n📁 {len(pastas_existentes)} pastas já existiam:")
        for disciplina in pastas_existentes:
            print(f"   - {normalizar_nome_pasta(disciplina)}")
    
    print("\n" + "=" * 60)
    print("✅ Estrutura de pastas criada com sucesso!")
    print("\nPróximo passo: Adicione documentos nas pastas e execute:")
    print("   python scripts/chunking_pipeline.py --local src/docs --use-llm")


if __name__ == "__main__":
    setup_docs_structure()

