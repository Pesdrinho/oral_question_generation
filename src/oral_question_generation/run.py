#!/usr/bin/env python3
"""
Script simplificado para execução direta do gerador de questões orais.
Sempre gera questões com exatamente 2 perguntas.
"""

from datetime import datetime

from .main import executar_fluxo_principal
from .models.flow_models import FlowInput


def exibir_resultado(resultado):
    """Exibe o resultado da execução do fluxo."""
    print(f"\n📋 RESULTADO: {resultado.status.upper()}")
    print("=" * 50)
    print(f"💬 {resultado.mensagem}")

    if resultado.questao:
        questao = resultado.questao

        # Verificar se quesitos_fixos tem dados
        try:
            quesitos_fixos_count = (
                len(questao.quesitos_fixos) if hasattr(questao.quesitos_fixos, "__len__") else 5
            )
        except (TypeError, AttributeError):
            quesitos_fixos_count = 5  # Valor padrão

        try:
            quesitos_especificos_count = (
                len(questao.quesitos_especificos) if questao.quesitos_especificos else 0
            )
        except (TypeError, AttributeError):
            quesitos_especificos_count = 0

        print(f"\n🎯 Questão: {questao.id_questao}")
        print(f"📝 Perguntas: {len(questao.perguntas)}")
        print(f"🔢 Quesitos Fixos: {quesitos_fixos_count}")
        print(f"⚙️  Quesitos Específicos: {quesitos_especificos_count}")

        # Informações de arquivo
        arquivo_salvo = resultado.execution_info.get("arquivo_salvo")
        if arquivo_salvo:
            print(f"💾 Arquivo: {arquivo_salvo}")

        # Tempo de execução
        tempo = resultado.flow_metadata.execution_time_seconds
        print(f"⏱️  Tempo: {tempo:.2f}s")


def main(flow_input):
    """Executa geração de questão com FlowInput fornecido."""
    print("🎯 GERAÇÃO DE QUESTÃO ORAL JURÍDICA")
    print("=" * 50)
    print(f"📚 Disciplina: {flow_input.disciplina}")
    print("🔢 Perguntas: 2 (fixo)")
    print(f"🕐 Início: {datetime.now().strftime('%H:%M:%S')}")
    print("=" * 50)

    try:
        resultado = executar_fluxo_principal(flow_input)
        exibir_resultado(resultado)
        return 0 if resultado.success else 1
    except Exception as e:
        print(f"\n❌ ERRO: {str(e)}")
        return 1


if __name__ == "__main__":
    disciplina = "Direito Constitucional"

    flow_input = FlowInput(disciplina=disciplina, environment="prod")

    exit(main(flow_input))
