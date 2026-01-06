#!/usr/bin/env python3
"""
Script de Teste para Validar o RAG (Retrieval-Augmented Generation).

Este script testa se a busca vetorial no Supabase está retornando
resultados relevantes para responder às perguntas das questões jurídicas.

Uso:
    python scripts/test_rag.py --json outputs/questao_*.json
    python scripts/test_rag.py --texto "texto de apoio" --perguntas "pergunta 1" "pergunta 2"
"""

import os
import sys
import json
import argparse
from pathlib import Path
from typing import List, Dict, Any, Optional

# Adicionar diretório raiz ao path para permitir importações
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "src"))

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    print("AVISO: python-dotenv não instalado")

try:
    from src.oral_question_generation.utils.context_extractor import extrair_contexto_juridico
    from src.oral_question_generation.tools.supabase_vector_tool import SupabaseVectorTool
    UTILS_AVAILABLE = True
except ImportError as e:
    # Tentar importação alternativa
    try:
        from oral_question_generation.utils.context_extractor import extrair_contexto_juridico
        from oral_question_generation.tools.supabase_vector_tool import SupabaseVectorTool
        UTILS_AVAILABLE = True
    except ImportError:
        print(f"ERRO: Não foi possível importar utilitários: {e}")
        UTILS_AVAILABLE = False
        sys.exit(1)


def imprimir_separador(char="=", length=100):
    """Imprime uma linha separadora."""
    print(char * length)


def imprimir_secao(titulo: str):
    """Imprime um título de seção."""
    imprimir_separador("=")
    print(f" {titulo}")
    imprimir_separador("=")
    print()


def validar_relevancia(texto_apoio: str, perguntas: List[str], resultado_busca: str) -> Dict[str, Any]:
    """
    Valida a relevância dos resultados da busca em relação ao texto de apoio e perguntas.
    
    Args:
        texto_apoio: Texto de apoio da questão
        perguntas: Lista de perguntas
        resultado_busca: Resultado da busca RAG
        
    Returns:
        Dict com métricas de relevância
    """
    # Extrair temas principais do texto de apoio
    texto_lower = texto_apoio.lower()
    resultado_lower = resultado_busca.lower()
    
    # Temas esperados baseados no texto de apoio
    temas_esperados = []
    
    # Análise de palavras-chave importantes
    keywords_importantes = [
        "intervenção", "federal", "município", "saúde", "decisões judiciais",
        "autonomia", "municipal", "serviços essenciais", "ordenamento jurídico",
        "direitos fundamentais", "competência", "constituição", "administração pública"
    ]
    
    temas_encontrados_apoio = []
    temas_encontrados_busca = []
    
    for keyword in keywords_importantes:
        if keyword in texto_lower:
            temas_encontrados_apoio.append(keyword)
        if keyword in resultado_lower:
            temas_encontrados_busca.append(keyword)
    
    # Calcular overlap
    overlap = set(temas_encontrados_apoio) & set(temas_encontrados_busca)
    taxa_overlap = len(overlap) / len(temas_encontrados_apoio) if temas_encontrados_apoio else 0
    
    # Verificar se há temas completamente desconexos
    temas_desconexos = [
        "telecomunicações", "antenas", "telefonia", "celular", "anatel",
        "radiação", "eletromagnética", "paisagem urbana"
    ]
    
    temas_problematicos = [tema for tema in temas_desconexos if tema in resultado_lower]
    
    return {
        "temas_apoio": temas_encontrados_apoio,
        "temas_busca": temas_encontrados_busca,
        "temas_comuns": list(overlap),
        "taxa_overlap": taxa_overlap * 100,
        "temas_problematicos": temas_problematicos,
        "tem_problema": len(temas_problematicos) > 0,
        "relevante": taxa_overlap >= 0.3 and len(temas_problematicos) == 0
    }


def testar_busca_rag(
    texto_apoio: str,
    perguntas: List[str],
    disciplina: str = "Direito Constitucional",
    verbose: bool = True
):
    """
    Testa a busca RAG e valida a relevância dos resultados.
    
    Args:
        texto_apoio: Texto de apoio da questão
        perguntas: Lista de perguntas
        disciplina: Disciplina jurídica
        verbose: Se deve imprimir detalhes
    """
    if verbose:
        imprimir_secao("TESTE DE BUSCA VETORIAL (RAG)")
        print(f"📚 Disciplina: {disciplina}")
        print(f"📝 Perguntas: {len(perguntas)}")
        print()
    
    # 1. Extrair contexto do texto de apoio
    if verbose:
        imprimir_separador("-")
        print("1️⃣  EXTRAÇÃO DE CONTEXTO")
        imprimir_separador("-")
        print()
        print("Texto de Apoio (preview):")
        print(f"  {texto_apoio[:300]}...")
        print()
        print("Perguntas:")
        for i, p in enumerate(perguntas, 1):
            print(f"  {i}. {p[:150]}{'...' if len(p) > 150 else ''}")
        print()
    
    print("🔍 Extraindo contexto com LLM...")
    contexto = extrair_contexto_juridico(texto_apoio, perguntas, disciplina)
    
    if verbose:
        print(f"✅ Contexto extraído:")
        print(f"  📌 Temas principais: {', '.join(contexto.temas_principais)}")
        print(f"  🔑 Palavras-chave: {', '.join(contexto.palavras_chave)}")
        print(f"  ⚖️  Institutos jurídicos: {', '.join(contexto.institutos_juridicos)}")
        print()
    
    # 2. Testar busca RAG
    if verbose:
        imprimir_separador("-")
        print("2️⃣  BUSCA VETORIAL NO SUPABASE")
        imprimir_separador("-")
        print()
    
    try:
        rag_tool = SupabaseVectorTool()
        
        # Usar a query sugerida pelo extrator de contexto
        query_rag = contexto.query_sugerida_rag
        
        if verbose:
            print(f"🔎 Query de busca: \"{query_rag}\"")
            print()
            print("⏳ Executando busca no Supabase...")
            print()
        
        resultado = rag_tool._run(query=query_rag, k=5, filters={"area": disciplina})
        
        if verbose:
            print("✅ Busca concluída!")
            print()
            print("📊 RESULTADOS DA BUSCA:")
            imprimir_separador("-")
            print(resultado[:1000] + "..." if len(resultado) > 1000 else resultado)
            print()
        
        # 3. Validar relevância
        if verbose:
            imprimir_separador("-")
            print("3️⃣  VALIDAÇÃO DE RELEVÂNCIA")
            imprimir_separador("-")
            print()
        
        validacao = validar_relevancia(texto_apoio, perguntas, resultado)
        
        if verbose:
            print("📈 ANÁLISE DE RELEVÂNCIA:")
            print()
            print(f"  Temas no texto de apoio: {len(validacao['temas_apoio'])}")
            print(f"    {', '.join(validacao['temas_apoio'])}")
            print()
            print(f"  Temas encontrados na busca: {len(validacao['temas_busca'])}")
            print(f"    {', '.join(validacao['temas_busca'])}")
            print()
            print(f"  Temas em comum: {len(validacao['temas_comuns'])}")
            print(f"    {', '.join(validacao['temas_comuns'])}")
            print()
            print(f"  Taxa de overlap: {validacao['taxa_overlap']:.1f}%")
            print()
            
            if validacao['temas_problematicos']:
                print(f"  ⚠️  TEMAS PROBLEMÁTICOS (desconexos): {len(validacao['temas_problematicos'])}")
                print(f"    {', '.join(validacao['temas_problematicos'])}")
                print()
        
        # 4. Resultado final
        if verbose:
            imprimir_separador("-")
            print("4️⃣  RESULTADO FINAL")
            imprimir_separador("-")
            print()
        
        if validacao['relevante']:
            print("✅ BUSCA RAG APROVADA")
            print("   Os resultados são relevantes para o texto de apoio e perguntas.")
        elif validacao['tem_problema']:
            print("❌ BUSCA RAG REPROVADA")
            print("   Os resultados contêm temas desconexos do texto de apoio!")
            print(f"   Temas problemáticos: {', '.join(validacao['temas_problematicos'])}")
        else:
            print("⚠️  BUSCA RAG COM BAIXA RELEVÂNCIA")
            print(f"   Taxa de overlap: {validacao['taxa_overlap']:.1f}% (esperado >= 30%)")
        
        print()
        
        return {
            "contexto": contexto,
            "query": query_rag,
            "resultado": resultado,
            "validacao": validacao,
            "aprovado": validacao['relevante']
        }
        
    except Exception as e:
        print(f"❌ ERRO na busca RAG: {e}")
        import traceback
        traceback.print_exc()
        return None


def testar_com_json(json_path: str):
    """
    Testa o RAG usando um arquivo JSON de questão.
    
    Args:
        json_path: Caminho para o arquivo JSON
    """
    json_file = Path(json_path)
    
    if not json_file.exists():
        print(f"ERRO: Arquivo não encontrado: {json_path}")
        sys.exit(1)
    
    with open(json_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    texto_apoio = data.get("texto_apoio", "")
    perguntas = data.get("perguntas", [])
    disciplina = data.get("disciplina", "Direito Constitucional")
    padrao_resposta = data.get("padrao_resposta", "")
    
    if not texto_apoio or not perguntas:
        print("ERRO: JSON não contém texto_apoio ou perguntas")
        sys.exit(1)
    
    # Executar teste
    resultado = testar_busca_rag(texto_apoio, perguntas, disciplina)
    
    if resultado and padrao_resposta:
        # Comparar com o padrão de resposta existente
        imprimir_separador("=")
        print("5️⃣  COMPARAÇÃO COM PADRÃO DE RESPOSTA EXISTENTE")
        imprimir_separador("=")
        print()
        
        validacao_resposta = validar_relevancia(texto_apoio, perguntas, padrao_resposta)
        
        print("📝 ANÁLISE DO PADRÃO DE RESPOSTA NO JSON:")
        print()
        print(f"  Temas em comum com texto de apoio: {len(validacao_resposta['temas_comuns'])}")
        print(f"    {', '.join(validacao_resposta['temas_comuns']) if validacao_resposta['temas_comuns'] else 'Nenhum'}")
        print()
        print(f"  Taxa de overlap: {validacao_resposta['taxa_overlap']:.1f}%")
        print()
        
        if validacao_resposta['temas_problematicos']:
            print(f"  ❌ TEMAS PROBLEMÁTICOS encontrados: {len(validacao_resposta['temas_problematicos'])}")
            print(f"    {', '.join(validacao_resposta['temas_problematicos'])}")
            print()
            print("  ⚠️  O padrão de resposta atual está DESCONEXO do texto de apoio!")
        else:
            print("  ✅ Sem temas desconexos no padrão de resposta")
        
        print()
        
        if validacao_resposta['relevante']:
            print("✅ O padrão de resposta atual é COERENTE com o texto de apoio")
        else:
            print("❌ O padrão de resposta atual NÃO é coerente com o texto de apoio")
        
        print()


def main():
    parser = argparse.ArgumentParser(
        description="Teste de busca vetorial (RAG) para questões jurídicas"
    )
    
    # Fonte de dados
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument(
        "--json",
        type=str,
        help="Arquivo JSON da questão"
    )
    input_group.add_argument(
        "--texto",
        type=str,
        help="Texto de apoio direto"
    )
    
    # Outros parâmetros
    parser.add_argument(
        "--perguntas",
        type=str,
        nargs="+",
        help="Lista de perguntas (obrigatório se usar --texto)"
    )
    parser.add_argument(
        "--disciplina",
        type=str,
        default="Direito Constitucional",
        help="Disciplina jurídica (padrão: Direito Constitucional)"
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Modo silencioso (apenas resultado final)"
    )
    
    args = parser.parse_args()
    
    # Validar variáveis de ambiente
    if not os.getenv("SUPABASE_URL") or not os.getenv("SUPABASE_SERVICE_KEY"):
        print("ERRO: SUPABASE_URL e SUPABASE_SERVICE_KEY devem estar configuradas")
        sys.exit(1)
    
    if not os.getenv("OPENAI_API_KEY"):
        print("ERRO: OPENAI_API_KEY deve estar configurada")
        sys.exit(1)
    
    if not os.getenv("OPENROUTER_API_KEY"):
        print("ERRO: OPENROUTER_API_KEY deve estar configurada (para extração de contexto)")
        sys.exit(1)
    
    # Executar teste
    if args.json:
        testar_com_json(args.json)
    else:
        if not args.perguntas:
            print("ERRO: --perguntas é obrigatório quando usar --texto")
            sys.exit(1)
        
        resultado = testar_busca_rag(
            texto_apoio=args.texto,
            perguntas=args.perguntas,
            disciplina=args.disciplina,
            verbose=not args.quiet
        )
        
        if not resultado:
            sys.exit(1)


if __name__ == "__main__":
    main()

