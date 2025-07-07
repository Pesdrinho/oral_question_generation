#!/usr/bin/env python3
import logging
from datetime import datetime

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

from .models.flow_models import FlowInput
from .main import executar_fluxo_principal

def run_flow(flow_input: FlowInput):
    """
    Executa o fluxo de geração de questão oral.
    
    Args:
        flow_input: Dados de entrada com disciplina e configurações
        
    Returns:
        Resultado da execução
    """
    print(f"🚀 Iniciando geração de questão oral...")
    print(f"📚 Disciplina: {flow_input.disciplina}")
    print(f"🔢 Perguntas: {flow_input.numero_perguntas}")
    print(f"🏭 Ambiente: {flow_input.environment}")
    
    start_time = datetime.now()
    
    try:
        # Executar fluxo
        resultado = executar_fluxo_principal(flow_input)
        
        # Calcular tempo
        execution_time = (datetime.now() - start_time).total_seconds()
        
        # Exibir resultado
        print("\n" + "="*70)
        print("📋 RESULTADO DA EXECUÇÃO")
        print("="*70)
        print(f"Status: {resultado.status}")
        print(f"Mensagem: {resultado.mensagem}")
        
        if resultado.questao:
            print(f"\n🎯 Questão oral gerada com sucesso!")
            print(f"   ID: {resultado.questao.id_questao}")
            print(f"   Disciplina: {resultado.questao.disciplina}")
            print(f"   Total de Perguntas: {len(resultado.questao.perguntas)}")
            
            # Verificar se quesitos_fixos tem dados
            try:
                quesitos_fixos_count = len(resultado.questao.quesitos_fixos) if hasattr(resultado.questao.quesitos_fixos, '__len__') else 5
            except:
                quesitos_fixos_count = 5  # Valor padrão
                
            try:
                quesitos_especificos_count = len(resultado.questao.quesitos_especificos) if resultado.questao.quesitos_especificos else 0
            except:
                quesitos_especificos_count = 0
                
            print(f"   Quesitos Fixos: {quesitos_fixos_count}")
            print(f"   Quesitos Específicos: {quesitos_especificos_count}")
            
            if resultado.arquivo_salvo:
                print(f"   📁 Arquivo: {resultado.arquivo_salvo}")
                
            # Preview do conteúdo
            print(f"\n📄 PREVIEW DO CONTEÚDO")
            print("-" * 50)
            
            # Texto de apoio
            texto_apoio = resultado.questao.texto_apoio
            if len(texto_apoio) > 200:
                texto_apoio = texto_apoio[:200] + "..."
            print(f"📖 Texto de Apoio: {texto_apoio}")
            
            # Perguntas
            print(f"\n🤔 Perguntas:")
            for i, pergunta in enumerate(resultado.questao.perguntas, 1):
                pergunta_preview = pergunta[:150] + "..." if len(pergunta) > 150 else pergunta
                print(f"   {i}. {pergunta_preview}")
        
        print(f"\n⏱️  Tempo de execução: {execution_time:.2f}s")
        print("="*70)
        
        return resultado
        
    except Exception as e:
        print(f"\n❌ Erro durante a execução: {str(e)}")
        raise

if __name__ == "__main__":
    
    payload = FlowInput(
        disciplina="Direito Constitucional",
        numero_perguntas=2,
        environment="prod"
    )
    
    resultado = run_flow(payload)
    print("\n✅ Execução finalizada!")