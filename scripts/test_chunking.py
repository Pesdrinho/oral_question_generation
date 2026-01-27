#!/usr/bin/env python3
"""
Script de Teste para Chunking Baseado em Markdown.

Permite testar e visualizar como o chunking baseado em Markdown está dividindo documentos.

Estratégia: Divide documentos Markdown por títulos de nível 3 (###).

Uso:
    # Testar com um arquivo Markdown
    python scripts/test_chunking.py --file caminho/para/documento.md
    
    # Testar com texto direto
    python scripts/test_chunking.py --text "### Título 1\nConteúdo...\n### Título 2\nConteúdo..."
    
    # Com extração de metadados
    python scripts/test_chunking.py --file doc.md --extract-metadata
"""

import os
import sys
import argparse
import re
from pathlib import Path
from typing import Optional

# Adicionar diretório src ao path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

try:
    from oral_question_generation.utils.chunking_utils import MarkdownChunker, MetadataExtractor
    from dotenv import load_dotenv
    UTILS_AVAILABLE = True
except ImportError as e:
    print(f"ERRO: Não foi possível importar utilitários: {e}")
    UTILS_AVAILABLE = False
    sys.exit(1)

# Carregar variáveis de ambiente
load_dotenv()

# Imports para extração de texto
try:
    from pypdf import PdfReader
    PDF_AVAILABLE = True
except ImportError:
    PDF_AVAILABLE = False

try:
    from docx import Document
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False


def extrair_texto_arquivo(file_path: str) -> Optional[str]:
    """
    Extrai texto de um arquivo.
    
    Suporta:
    - .txt: Texto simples
    - .md: Markdown (extraído como texto simples)
    - .pdf: PDF com extração de texto
    - .doc/.docx: Documentos Word
    """
    file_path = Path(file_path)
    
    if not file_path.exists():
        print(f"ERRO: Arquivo não encontrado: {file_path}")
        return None
    
    ext = file_path.suffix.lower()
    
    try:
        if ext in ['.txt', '.md']:
            # Texto simples e Markdown (extraído como texto)
            with open(file_path, 'r', encoding='utf-8') as f:
                return f.read()
        
        elif ext == '.pdf':
            if not PDF_AVAILABLE:
                print("ERRO: pypdf não está instalado. Execute: pip install pypdf")
                return None
            
            reader = PdfReader(file_path)
            text = ""
            for page in reader.pages:
                text += page.extract_text() + "\n"
            return text
        
        elif ext in ['.doc', '.docx']:
            if not DOCX_AVAILABLE:
                print("ERRO: python-docx não está instalado. Execute: pip install python-docx")
                return None
            
            doc = Document(file_path)
            text = "\n".join([para.text for para in doc.paragraphs])
            return text
        
        else:
            print(f"ERRO: Formato não suportado: {ext}")
            return None
    
    except Exception as e:
        print(f"ERRO ao extrair texto: {e}")
        return None


def imprimir_separador(char="=", length=80):
    """Imprime uma linha separadora."""
    print(char * length)


def imprimir_chunk(numero: int, chunk_text: str, referencia: Optional[str], token_count: int):
    """Imprime um chunk formatado."""
    imprimir_separador("=")
    print(f"CHUNK {numero}")
    print(f"Referência: {referencia or 'N/A'}")
    print(f"Tokens: {token_count}")
    imprimir_separador("-")
    # Limitar preview a 500 caracteres
    preview = chunk_text[:500] + "..." if len(chunk_text) > 500 else chunk_text
    print(preview)
    imprimir_separador("=")
    print()


def testar_chunking(
    text: str,
    tipo: str = "doutrina",
    area: str = "Direito Civil",
    document_name: str = "documento.txt",
    extract_metadata: bool = False
):
    """
    Testa o chunking baseado em Markdown e exibe os resultados.
    
    Args:
        text: Texto Markdown a ser dividido
        tipo: Tipo do documento (para metadados, se não extrair automaticamente)
        area: Área jurídica (para metadados, se não extrair automaticamente)
        document_name: Nome do documento (para extração de metadados)
        extract_metadata: Se deve extrair metadados automaticamente por chunk
    """
    imprimir_separador("=")
    print("TESTE DE CHUNKING BASEADO EM MARKDOWN")
    imprimir_separador("=")
    print()
    
    # Informações do documento
    print("📄 INFORMAÇÕES DO DOCUMENTO")
    print(f"  Tamanho: {len(text)} caracteres")
    print(f"  Estratégia: Divisão por títulos ### (Markdown)")
    print()
    
    # Contar títulos ###
    titulos_count = len(re.findall(r'^###\s+', text, re.MULTILINE))
    print(f"  📋 Títulos ### encontrados: {titulos_count}")
    print()
    
    # Chunking baseado em Markdown
    print("🔄 Realizando chunking baseado em Markdown...")
    print("  ℹ️  Dividindo por títulos de nível 3 (###)")
    print()
    
    try:
        chunker = MarkdownChunker()
        
        # Chunking baseado em estrutura Markdown
        chunks = chunker.chunk_document(text, tipo=None, area=None)
        
        print(f"✅ Chunking concluído! {len(chunks)} chunks gerados.")
        print()
        
        # Exibir estatísticas
        char_counts = [len(chunk[0]) for chunk in chunks]
        print("📊 ESTATÍSTICAS DO CHUNKING")
        print(f"  Total de chunks: {len(chunks)}")
        print(f"  Caracteres por chunk:")
        print(f"    - Média: {sum(char_counts) / len(char_counts):.0f}")
        print(f"    - Mínimo: {min(char_counts)}")
        print(f"    - Máximo: {max(char_counts)}")
        print()
        
        # Extrair metadados por chunk (se solicitado)
        if extract_metadata:
            print("📊 Classificando cada chunk individualmente com LLM...")
            print(f"  ⏳ Processando {len(chunks)} chunks (isso pode demorar)...")
            print()
            try:
                extractor = MetadataExtractor()
                for i, (chunk_text, referencia) in enumerate(chunks, 1):
                    try:
                        print(f"    Chunk {i}/{len(chunks)} ({referencia or 'Sem título'}): Extraindo metadados...", end=" ", flush=True)
                        metadata = extractor.extract_chunk_metadata(
                            chunk_text=chunk_text,
                            chunk_referencia=referencia,
                            document_name=document_name
                        )
                        tipo_chunk = metadata.get("tipo", tipo)
                        area_chunk = metadata.get("area", area)
                        print(f"✓ ({tipo_chunk}, {area_chunk})")
                    except Exception as e:
                        print(f"✗ Erro: {e}")
                print()
            except Exception as e:
                print(f"  ✗ Erro ao inicializar extrator de metadados: {e}")
                print()
        
        # Exibir chunks
        print("📝 CHUNKS GERADOS")
        print(50 * "=")
        print()
        
        for i, (chunk_text, referencia) in enumerate(chunks, 1):
            token_count = chunker.count_tokens(chunk_text)
            imprimir_chunk(i, chunk_text, referencia, token_count)
        
        # Resumo final
        imprimir_separador("=")
        print("✅ TESTE CONCLUÍDO")
        print(f"Total de chunks gerados: {len(chunks)}")
        print(f"Total de caracteres: {sum(char_counts)}")
        if extract_metadata:
            print()
            print("ℹ️  NOTA: Metadados foram extraídos por chunk individualmente")
        imprimir_separador("=")
        
    except Exception as e:
        print(f"❌ ERRO ao realizar chunking: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Teste de chunking baseado em Markdown para documentos jurídicos"
    )
    
    # Fonte do texto
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument(
        "--file",
        type=str,
        help="Caminho para arquivo (PDF, DOC, TXT, MD)"
    )
    input_group.add_argument(
        "--text",
        type=str,
        help="Texto Markdown direto para testar"
    )
    
    # Metadados
    parser.add_argument(
        "--tipo",
        type=str,
        choices=["lei", "jurisprudencia", "doutrina"],
        default="doutrina",
        help="Tipo do documento (padrão: doutrina, usado apenas se --no-extract-metadata)"
    )
    parser.add_argument(
        "--area",
        type=str,
        default="Direito Civil",
        help="Área jurídica (padrão: Direito Civil, usado apenas se --no-extract-metadata)"
    )
    parser.add_argument(
        "--extract-metadata",
        action="store_true",
        help="Extrair metadados automaticamente com LLM por chunk"
    )
    
    args = parser.parse_args()
    
    # Validar variável de ambiente
    if not os.getenv("OPENROUTER_API_KEY"):
        print("ERRO: OPENROUTER_API_KEY não está configurada")
        print("Configure no arquivo .env ou como variável de ambiente")
        sys.exit(1)
    
    # Obter texto
    if args.file:
        text = extrair_texto_arquivo(args.file)
        document_name = Path(args.file).name
        if not text:
            sys.exit(1)
    else:
        text = args.text
        document_name = "texto_direto.txt"
    
    # Validar texto
    if not text or len(text.strip()) < 100:
        print("ERRO: Texto muito curto (mínimo 100 caracteres)")
        sys.exit(1)
    
    # Executar teste
    testar_chunking(
        text=text,
        tipo=args.tipo,
        area=args.area,
        document_name=document_name,
        extract_metadata=args.extract_metadata
    )


if __name__ == "__main__":
    main()

