#!/usr/bin/env python3
"""
Script para limpar o vector store (Supabase).

ATENÇÃO: Este script remove TODOS os documentos da tabela documents_embeddings.
Use apenas para testes ou quando precisar limpar completamente o banco.
"""

import os
import sys
from pathlib import Path

# Adicionar diretório src ao path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    print("AVISO: python-dotenv não instalado")

try:
    from supabase import Client, create_client
    SUPABASE_AVAILABLE = True
except ImportError:
    SUPABASE_AVAILABLE = False
    print("ERRO: supabase não está instalado. Instale com: pip install supabase")
    sys.exit(1)


def clear_vector_store(confirm: bool = False):
    """
    Limpa todos os documentos do vector store.
    
    Args:
        confirm: Se True, executa a limpeza sem pedir confirmação
    """
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    
    if not url or not key:
        print("ERRO: SUPABASE_URL e SUPABASE_SERVICE_KEY devem estar configuradas")
        sys.exit(1)
    
    client: Client = create_client(url, key)
    table = "documents"
    
    # Contar documentos antes
    try:
        result = client.table(table).select("id", count="exact").execute()
        count = result.count if hasattr(result, 'count') else len(result.data) if result.data else 0
        print(f"📊 Documentos encontrados na tabela '{table}': {count}")
    except Exception as e:
        print(f"⚠️  Não foi possível contar documentos: {e}")
        count = 0
    
    if count == 0:
        print("✅ A tabela já está vazia.")
        return
    
    # Pedir confirmação
    if not confirm:
        resposta = input(f"\n⚠️  ATENÇÃO: Isso vai deletar TODOS os {count} documentos!\n"
                        f"Digite 'SIM' para confirmar: ")
        if resposta != "SIM":
            print("❌ Operação cancelada.")
            return
    
    # Deletar todos os documentos
    try:
        print(f"\n🗑️  Deletando {count} documentos...")
        # Supabase não tem DELETE sem WHERE, então precisamos deletar por IDs
        # Buscar todos os IDs primeiro
        all_docs = client.table(table).select("id").execute()
        
        if all_docs.data:
            # Deletar em lotes (Supabase pode ter limite)
            batch_size = 1000
            total_deleted = 0
            
            for i in range(0, len(all_docs.data), batch_size):
                batch = all_docs.data[i:i + batch_size]
                ids = [doc["id"] for doc in batch]
                
                # Deletar lote
                for doc_id in ids:
                    try:
                        client.table(table).delete().eq("id", doc_id).execute()
                        total_deleted += 1
                    except Exception as e:
                        print(f"  [ERRO] Falha ao deletar documento {doc_id}: {e}")
                
                print(f"  ✓ Deletados {total_deleted}/{len(all_docs.data)} documentos...")
            
            print(f"\n✅ {total_deleted} documentos deletados com sucesso!")
        else:
            print("✅ Nenhum documento para deletar.")
            
    except Exception as e:
        print(f"\n❌ ERRO ao deletar documentos: {e}")
        print("\nTente deletar manualmente pelo Supabase Dashboard ou use SQL:")
        print(f"  DELETE FROM {table};")
        sys.exit(1)


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Limpa todos os documentos do vector store (Supabase)"
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Executar sem pedir confirmação"
    )
    
    args = parser.parse_args()
    
    print("=" * 80)
    print("🧹 LIMPEZA DO VECTOR STORE")
    print("=" * 80)
    print("\nEste script vai remover TODOS os documentos da tabela 'documents_embeddings'.")
    print("Use apenas para testes ou quando precisar limpar completamente o banco.\n")
    
    clear_vector_store(confirm=args.yes)
    
    print("\n" + "=" * 80)
    print("✅ Operação concluída!")
    print("=" * 80)


