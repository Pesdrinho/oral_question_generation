#!/usr/bin/env python3
"""
Pipeline de Chunking Baseado em Markdown para Documentos Jurídicos.

Este script processa documentos jurídicos locais e os indexa no Supabase:
1. Lê documentos de uma pasta local
2. Extrai texto (PDF, DOC, TXT, MD)
3. Chunking baseado em estrutura Markdown (divisão por ###)
4. Extrai metadados automaticamente com LLM por chunk (tipo, área, tribunal, tema, data)
5. Gera embeddings OpenAI
6. Insere no Supabase com idempotência (hash de conteúdo)

Formatos suportados:
- .txt: Texto simples
- .md: Markdown (chunking por títulos ###)
- .pdf: Documentos PDF
- .doc/.docx: Documentos Word

Estratégia de Chunking:
- Documentos Markdown são divididos por títulos de nível 3 (###)
- Cada seção iniciada com ### se torna um chunk separado
- O título ### é usado como referência do chunk

Uso:
    # Com extração automática de metadados (recomendado)
    python scripts/chunking_pipeline.py --local ./docs
    
    # Com metadados fornecidos manualmente
    python scripts/chunking_pipeline.py --local ./docs --tipo lei --area "Direito Civil" --no-extract-metadata
"""

import os
import sys
import argparse
import hashlib
from pathlib import Path
from typing import Dict, Any, List, Optional

# Adicionar diretório src ao path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

# Imports de terceiros
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    print("AVISO: python-dotenv não instalado")

try:
    from supabase import create_client, Client
    SUPABASE_AVAILABLE = True
except ImportError:
    SUPABASE_AVAILABLE = False

try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False

try:
    import tiktoken
    TIKTOKEN_AVAILABLE = True
except ImportError:
    TIKTOKEN_AVAILABLE = False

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

# Imports locais
try:
    from oral_question_generation.utils.chunking_utils import MarkdownChunker, MetadataExtractor
    CHUNKING_UTILS_AVAILABLE = True
except ImportError as e:
    print(f"AVISO: Não foi possível importar chunking_utils: {e}")
    CHUNKING_UTILS_AVAILABLE = False


class TextExtractor:
    """Extrai texto de diferentes formatos de arquivo."""
    
    @staticmethod
    def extract(file_path: Path) -> Optional[str]:
        """
        Extrai texto de um arquivo.
        
        Suporta:
        - .txt: Texto simples
        - .md: Markdown (extraído como texto simples)
        - .pdf: PDF com extração de texto
        - .doc/.docx: Documentos Word
        
        Args:
            file_path: Caminho para o arquivo
            
        Returns:
            Texto extraído ou None se falhar
        """
        ext = file_path.suffix.lower()
        
        try:
            if ext in ['.txt', '.md']:
                # Texto simples e Markdown (extraído como texto)
                with open(file_path, 'r', encoding='utf-8') as f:
                    return f.read()
            
            elif ext == '.pdf':
                if not PDF_AVAILABLE:
                    print(f"  [ERRO] pypdf não disponível para {file_path.name}")
                    return None
                
                reader = PdfReader(file_path)
                text = ""
                for page in reader.pages:
                    text += page.extract_text() + "\n"
                return text
            
            elif ext in ['.doc', '.docx']:
                if not DOCX_AVAILABLE:
                    print(f"  [ERRO] python-docx não disponível para {file_path.name}")
                    return None
                
                doc = Document(file_path)
                text = "\n".join([para.text for para in doc.paragraphs])
                return text
            
            else:
                print(f"  [AVISO] Formato não suportado: {ext}")
                return None
        
        except Exception as e:
            print(f"  [ERRO] Falha ao extrair texto de {file_path.name}: {e}")
            return None


class EmbeddingGenerator:
    """Gera embeddings usando OpenAI."""
    
    def __init__(self):
        if not OPENAI_AVAILABLE:
            raise ImportError("openai não está instalado")
        
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY não configurada")
        
        self.client = OpenAI(api_key=api_key)
        self.model = "text-embedding-3-small"
    
    def generate(self, text: str) -> List[float]:
        """
        Gera embedding para um texto.
        
        Args:
            text: Texto para gerar embedding
            
        Returns:
            Lista de floats representando o embedding
        """
        response = self.client.embeddings.create(
            input=text,
            model=self.model
        )
        return response.data[0].embedding


class SupabaseIndexer:
    """Indexa documentos no Supabase."""
    
    def __init__(self, skip_duplicate_check: bool = False):
        if not SUPABASE_AVAILABLE:
            raise ImportError("supabase não está instalado")
        
        url = os.getenv("SUPABASE_URL")
        key = os.getenv("SUPABASE_SERVICE_KEY")
        
        if not url or not key:
            raise ValueError("SUPABASE_URL e SUPABASE_SERVICE_KEY devem estar configuradas")
        
        self.client: Client = create_client(url, key)
        self.table = "documents"
        self.skip_duplicate_check = skip_duplicate_check
    
    def check_exists(self, content_hash: str) -> bool:
        """
        Verifica se um documento já existe no banco pelo hash.
        
        Args:
            content_hash: Hash do conteúdo
            
        Returns:
            True se existe, False caso contrário
        """
        try:
            # Buscar por content_hash na tabela
            result = self.client.table(self.table).select("id").eq("content_hash", content_hash).execute()
            return len(result.data) > 0
        except Exception as e:
            # Se a coluna content_hash não existir, retornar False para permitir inserção
            print(f"  [AVISO] Erro ao verificar duplicata: {e}")
            return False
    
    def insert(self, content: str, metadata: Dict[str, Any], embedding: List[float]) -> bool:
        """
        Insere um documento no banco.
        
        Args:
            content: Conteúdo do chunk
            metadata: Metadados do documento
            embedding: Vetor de embedding
            
        Returns:
            True se inserido com sucesso, False caso contrário
        """
        # Se skip_duplicate_check estiver ativado, pular verificação
        if not self.skip_duplicate_check:
            # Calcular hash do conteúdo (usando conteúdo + metadados importantes para garantir unicidade)
            # Incluir disciplina e chunk_id nos metadados para garantir que chunks diferentes sejam únicos
            hash_input = content
            if metadata.get("disciplina"):
                hash_input += metadata.get("disciplina", "")
            if metadata.get("chunk_id"):
                hash_input += metadata.get("chunk_id", "")
            
            content_hash = hashlib.sha256(hash_input.encode()).hexdigest()
            
            # Verificar se já existe
            if self.check_exists(content_hash):
                return False  # Já existe (idempotência)
        else:
            # Gerar hash apenas para armazenar, sem verificar duplicatas
            hash_input = content
            if metadata.get("disciplina"):
                hash_input += metadata.get("disciplina", "")
            if metadata.get("chunk_id"):
                hash_input += metadata.get("chunk_id", "")
            content_hash = hashlib.sha256(hash_input.encode()).hexdigest()
        
        # Inserir
        try:
            insert_data = {
                "content": content,
                "metadata": metadata,
                "embedding": embedding
            }
            
            # Tentar adicionar content_hash (pode não existir na tabela)
            try:
                insert_data["content_hash"] = content_hash
            except:
                pass
            
            self.client.table(self.table).insert(insert_data).execute()
            return True
        except Exception as e:
            # Se erro for relacionado a content_hash, tentar sem ele
            error_str = str(e).lower()
            if "content_hash" in error_str or "column" in error_str or "does not exist" in error_str:
                try:
                    print(f"  [AVISO] Tentando inserir sem content_hash (coluna pode não existir)...")
                    self.client.table(self.table).insert({
                        "content": content,
                        "metadata": metadata,
                        "embedding": embedding
                    }).execute()
                    return True
                except Exception as e2:
                    print(f"  [ERRO] Falha ao inserir no Supabase: {e2}")
                    return False
            else:
                print(f"  [ERRO] Falha ao inserir no Supabase: {e}")
                return False


def normalize_discipline_name(folder_name: str) -> str:
    """
    Normaliza o nome da pasta para o formato padrão de disciplina.
    
    Converte: "Direito_Constitucional" -> "Direito Constitucional"
    
    Args:
        folder_name: Nome da pasta (ex: "Direito_Constitucional")
        
    Returns:
        Nome normalizado (ex: "Direito Constitucional")
    """
    # Substituir underscores por espaços
    normalized = folder_name.replace('_', ' ')
    
    # Capitalizar corretamente (primeira letra de cada palavra)
    words = normalized.split()
    normalized = ' '.join(word.capitalize() for word in words)
    
    return normalized


def extract_discipline_from_path(file_path: Path, base_dir: Path) -> Optional[str]:
    """
    Extrai a disciplina do caminho do arquivo baseado na estrutura de pastas.
    
    IMPORTANTE: A disciplina é extraída da pasta para garantir precisão
    e permitir filtragem correta no RAG.
    
    Args:
        file_path: Caminho completo do arquivo
        base_dir: Diretório base (ex: src/docs)
        
    Returns:
        Nome da disciplina normalizado (ex: "Direito Constitucional") ou None
    """
    try:
        # Obter caminho relativo ao base_dir
        relative_path = file_path.relative_to(base_dir)
        # Primeiro componente do caminho é a pasta da disciplina
        parts = relative_path.parts
        if len(parts) > 0:
            disciplina_folder = parts[0]
            # Normalizar nome (remover underscores, capitalizar)
            disciplina_normalizada = normalize_discipline_name(disciplina_folder)
            return disciplina_normalizada
    except (ValueError, IndexError):
        pass
    return None


def process_document(
    file_path: Path,
    chunker,
    metadata_extractor: Optional[MetadataExtractor],
    embedding_gen: EmbeddingGenerator,
    indexer: SupabaseIndexer,
    tipo: Optional[str] = None,
    area: Optional[str] = None,
    extract_metadata: bool = False,
    disciplina: Optional[str] = None
) -> Dict[str, int]:
    """
    Processa um documento completo.
    
    Args:
        file_path: Caminho para o arquivo
        chunker: Instância do chunker (LLMChunker ou LegalChunker)
        metadata_extractor: Extrator de metadados (opcional)
        embedding_gen: Gerador de embeddings
        indexer: Indexador Supabase
        tipo: Tipo do documento (se não extrair automaticamente)
        area: Área jurídica (se não extrair automaticamente)
        extract_metadata: Se deve extrair metadados automaticamente
        
    Returns:
        Dict com estatísticas (inserted, skipped, errors)
    """
    stats = {"inserted": 0, "skipped": 0, "errors": 0}
    
    print(f"\n📄 Processando: {file_path.name}")
    
    # 1. Extrair texto
    text = TextExtractor.extract(file_path)
    if not text or len(text.strip()) < 100:
        print(f"  [ERRO] Texto muito curto ou vazio")
        stats["errors"] += 1
        return stats
    
    print(f"  ✓ Texto extraído: {len(text)} caracteres")
    
    # 1.5. Extrair disciplina da estrutura de pastas (PRIORITÁRIO)
    # IMPORTANTE: Disciplina vem da pasta, não do LLM, para garantir precisão no RAG
    if not disciplina:
        # Tentar extrair do caminho do arquivo
        # Encontrar pasta base (src/docs ou a pasta passada em --local)
        base_dir = file_path.parent
        # Se estamos em src/docs/Direito_Constitucional/arquivo.md
        # base_dir será src/docs/Direito_Constitucional
        # Precisamos subir um nível para pegar a pasta da disciplina
        if base_dir.name and base_dir.name != 'docs':
            # A pasta atual é a disciplina
            disciplina_extraida = normalize_discipline_name(base_dir.name)
            disciplina = disciplina_extraida
        else:
            # Tentar extrair de src/docs/Direito_Constitucional
            disciplina_extraida = extract_discipline_from_path(file_path, base_dir.parent if base_dir.name == 'docs' else base_dir)
            if disciplina_extraida:
                disciplina = disciplina_extraida
        
        if disciplina:
            print(f"  📁 Disciplina extraída da pasta: {disciplina}")
        else:
            print(f"  ⚠️  Não foi possível extrair disciplina da pasta")
    
    # Usar disciplina como área se não foi fornecida
    if not area and disciplina:
        area = disciplina
    
    # 2. Chunking baseado em Markdown (divisão por ###)
    print(f"  ✂️  Realizando chunking baseado em Markdown (divisão por ###)...")
    try:
        # Chunking baseado em estrutura Markdown
        chunks = chunker.chunk_document(text, tipo=None, area=None)
        print(f"  ✓ {len(chunks)} chunks gerados")
        if chunks:
            print(f"  📋 Referências encontradas: {', '.join([ref or 'Sem título' for _, ref in chunks[:5]])}{'...' if len(chunks) > 5 else ''}")
    except Exception as e:
        print(f"  [ERRO] Falha no chunking: {e}")
        stats["errors"] += 1
        return stats
    
    # 3. Processar cada chunk individualmente
    # IMPORTANTE: Cada chunk é classificado individualmente para maior assertividade
    # Calcular source relativo ao diretório de trabalho
    try:
        source = str(file_path.relative_to(Path.cwd()))
    except ValueError:
        # Se o arquivo não está no subpath do cwd, usar caminho absoluto
        source = str(file_path.absolute())
    
    if extract_metadata and metadata_extractor:
        print(f"  🔍 Classificando cada chunk individualmente com LLM...")
        print(f"  ⏳ Processando {len(chunks)} chunks (isso pode demorar)...")
        print()
    
    for i, (chunk_text, referencia) in enumerate(chunks):
        try:
            # IMPORTANTE: Área/Disciplina vem da pasta, não do LLM
            # Isso garante precisão no RAG e evita erros de classificação
            area_chunk = disciplina or area or "Direito Civil"
            
            # Extrair outros metadados específicos deste chunk se solicitado
            if extract_metadata and metadata_extractor:
                try:
                    print(f"    Chunk {i+1}/{len(chunks)}: Extraindo metadados (área: {area_chunk})...", end=" ", flush=True)
                    # Passar área/disciplina para o LLM não inferir, apenas confirmar/ajustar
                    chunk_metadata_raw = metadata_extractor.extract_chunk_metadata(
                        chunk_text=chunk_text,
                        chunk_referencia=referencia,
                        document_name=file_path.name,
                        area_fornecida=area_chunk  # Passar área conhecida
                    )
                    tipo_chunk = chunk_metadata_raw.get("tipo", tipo or "doutrina")
                    tribunal_chunk = chunk_metadata_raw.get("tribunal")
                    tema_chunk = chunk_metadata_raw.get("tema")
                    data_chunk = chunk_metadata_raw.get("data")
                    print(f"✓ ({tipo_chunk}, {area_chunk})")
                except Exception as e:
                    print(f"✗ Erro: {e}")
                    # Fallback para valores padrão ou fornecidos
                    tipo_chunk = tipo or "doutrina"
                    # area_chunk já definido acima (da pasta)
                    tribunal_chunk = None
                    tema_chunk = None
                    data_chunk = None
            else:
                # Se não extrair metadados, usar valores padrão ou fornecidos
                tipo_chunk = tipo or "doutrina"
                # area_chunk já definido acima (da pasta)
                tribunal_chunk = None
                tema_chunk = None
                data_chunk = None
            
            # Metadados do chunk (com classificação individual)
            chunk_metadata = {
                "source": source,
                "document_name": file_path.name,
                "chunk_id": f"{file_path.stem}_{i}",
                "chunk_index": i,
                "tipo": tipo_chunk,
                "area": area_chunk,
            }
            
            # Adicionar disciplina se fornecida
            if disciplina:
                chunk_metadata["disciplina"] = disciplina
            if referencia:
                chunk_metadata["referencia"] = referencia
            if tribunal_chunk:
                chunk_metadata["tribunal"] = tribunal_chunk
            if tema_chunk:
                chunk_metadata["tema"] = tema_chunk
            if data_chunk:
                chunk_metadata["data"] = data_chunk
            
            # Gerar embedding
            embedding = embedding_gen.generate(chunk_text)
            
            # Inserir no Supabase
            inserted = indexer.insert(chunk_text, chunk_metadata, embedding)
            
            if inserted:
                stats["inserted"] += 1
            else:
                stats["skipped"] += 1
        
        except Exception as e:
            print(f"  [ERRO] Falha ao processar chunk {i}: {e}")
            stats["errors"] += 1
    
    print(f"  ✅ Concluído: {stats['inserted']} inseridos, {stats['skipped']} pulados, {stats['errors']} erros")
    
    return stats


def main():
    parser = argparse.ArgumentParser(
        description="Pipeline de chunking baseado em Markdown para documentos jurídicos"
    )
    
    # Pasta local
    parser.add_argument(
        "--local",
        type=str,
        required=True,
        help="Pasta local contendo documentos"
    )
    
    # Metadados
    parser.add_argument(
        "--tipo",
        type=str,
        choices=["lei", "jurisprudencia", "doutrina"],
        help="Tipo do documento (se não usar --extract-metadata)"
    )
    parser.add_argument(
        "--area",
        type=str,
        help="Área jurídica (se não usar --extract-metadata)"
    )
    parser.add_argument(
        "--extract-metadata",
        action="store_true",
        default=True,
        help="Extrair metadados automaticamente com LLM por chunk (padrão: True)"
    )
    parser.add_argument(
        "--no-extract-metadata",
        action="store_false",
        dest="extract_metadata",
        help="Não extrair metadados automaticamente"
    )
    
    # Opção para pular verificação de duplicatas (útil para testes)
    parser.add_argument(
        "--skip-duplicate-check",
        action="store_true",
        help="Pular verificação de duplicatas (útil para testes ou quando há problemas com cache)"
    )
    
    args = parser.parse_args()
    
    # Validar dependências
    print("🔍 Verificando dependências...")
    
    if not SUPABASE_AVAILABLE:
        print("ERRO: Supabase não está instalado. Instale com:")
        print("  pip install supabase")
        sys.exit(1)
    
    if not OPENAI_AVAILABLE:
        print("ERRO: openai não está instalado. Instale com:")
        print("  pip install openai")
        sys.exit(1)
    
    if not CHUNKING_UTILS_AVAILABLE:
        print("ERRO: chunking_utils não disponível")
        sys.exit(1)
    
    # Verificar variáveis de ambiente
    if not os.getenv("SUPABASE_URL") or not os.getenv("SUPABASE_SERVICE_KEY"):
        print("ERRO: SUPABASE_URL e SUPABASE_SERVICE_KEY devem estar configuradas")
        sys.exit(1)
    
    if not os.getenv("OPENAI_API_KEY"):
        print("ERRO: OPENAI_API_KEY deve estar configurada")
        sys.exit(1)
    
    if args.extract_metadata:
        if not os.getenv("OPENROUTER_API_KEY"):
            print("ERRO: OPENROUTER_API_KEY deve estar configurada para extrair metadados")
            sys.exit(1)
    
    # Validar pasta local
    local_path = Path(args.local)
    if not local_path.exists():
        print(f"ERRO: Pasta não encontrada: {args.local}")
        sys.exit(1)
    
    if not local_path.is_dir():
        print(f"ERRO: Caminho não é uma pasta: {args.local}")
        sys.exit(1)
    
    # Validar metadados se não extrair automaticamente
    if not args.extract_metadata and (not args.tipo or not args.area):
        print("ERRO: Se --no-extract-metadata, deve fornecer --tipo e --area")
        sys.exit(1)
    
    print("✅ Dependências OK")
    print()
    
    # Inicializar componentes
    print("⚙️  Inicializando componentes...")
    
    # Chunker baseado em Markdown
    print("  Usando MarkdownChunker (divisão por títulos ###)")
    chunker = MarkdownChunker()
    
    # Extrator de metadados
    metadata_extractor = None
    if args.extract_metadata:
        print("  Inicializando MetadataExtractor (Gemini 2.5 Flash via OpenRouter)")
        try:
            metadata_extractor = MetadataExtractor()
        except Exception as e:
            print(f"  [AVISO] Não foi possível inicializar MetadataExtractor: {e}")
            print("  Continuando sem extração automática de metadados...")
            args.extract_metadata = False
    
    embedding_gen = EmbeddingGenerator()
    indexer = SupabaseIndexer(skip_duplicate_check=args.skip_duplicate_check)
    
    print("✅ Componentes inicializados")
    print()
    
    # Processar arquivos
    total_stats = {"inserted": 0, "skipped": 0, "errors": 0}
    
    # Buscar arquivos recursivamente
    files = list(local_path.rglob("*"))
    doc_files = [f for f in files if f.is_file() and f.suffix.lower() in ['.pdf', '.txt', '.md', '.doc', '.docx']]
    
    if not doc_files:
        print(f"ERRO: Nenhum documento encontrado em {args.local}")
        sys.exit(1)
    
    print(f"📚 Encontrados {len(doc_files)} documentos")
    print()
    
    # Agrupar por disciplina para melhor organização
    docs_by_discipline = {}
    for file_path in doc_files:
        disciplina = extract_discipline_from_path(file_path, local_path)
        if disciplina:
            if disciplina not in docs_by_discipline:
                docs_by_discipline[disciplina] = []
            docs_by_discipline[disciplina].append(file_path)
        else:
            # Se não encontrou disciplina, processar normalmente
            if "sem_disciplina" not in docs_by_discipline:
                docs_by_discipline["sem_disciplina"] = []
            docs_by_discipline["sem_disciplina"].append(file_path)
    
    # Processar por disciplina
    for disciplina, files_list in docs_by_discipline.items():
        if disciplina != "sem_disciplina":
            print(f"\n{'='*80}")
            print(f"📁 Processando disciplina: {disciplina}")
            print(f"   Documentos: {len(files_list)}")
            print(f"{'='*80}\n")
        
        for file_path in files_list:
            disciplina_param = disciplina if disciplina != "sem_disciplina" else None
            stats = process_document(
                file_path=file_path,
                chunker=chunker,
                metadata_extractor=metadata_extractor,
                embedding_gen=embedding_gen,
                indexer=indexer,
                tipo=args.tipo,
                area=args.area,
                extract_metadata=args.extract_metadata,
                disciplina=disciplina_param
            )
            
            # Acumular estatísticas
            for key in total_stats:
                total_stats[key] += stats[key]
    
    # Resumo final
    print()
    print("=" * 80)
    print("✅ PROCESSAMENTO CONCLUÍDO")
    print("=" * 80)
    print(f"Total de chunks inseridos: {total_stats['inserted']}")
    print(f"Total de chunks pulados (duplicados): {total_stats['skipped']}")
    print(f"Total de erros: {total_stats['errors']}")
    print("=" * 80)


if __name__ == "__main__":
    main()
