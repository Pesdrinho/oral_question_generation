#!/usr/bin/env python
"""
Exemplo de como usar o gerador de questões jurídicas como API.

Este exemplo mostra como utilizar a API para gerar questões
e verificar o status da geração.

Primeiro, execute no terminal:
python -m oral_question_generation.run api

Em seguida, execute este script em outro terminal.
"""

import requests
import time
import json
import sys

# URL base da API (ajuste conforme necessário)
BASE_URL = "http://localhost:8000"


def obter_materias():
    """Obtém a lista de matérias disponíveis."""
    response = requests.get(f"{BASE_URL}/materias")
    if response.status_code == 200:
        return response.json()["dados"]["materias"]
    else:
        print(f"Erro ao obter matérias: {response.status_code}")
        return []


def iniciar_geracao_questao(disciplina):
    """Inicia o processo de geração de uma questão."""
    data = {"disciplina": disciplina}
    response = requests.post(f"{BASE_URL}/gerar-questao", json=data)
    
    if response.status_code == 200:
        return response.json()
    else:
        print(f"Erro ao iniciar geração: {response.status_code}")
        print(response.text)
        return None


def verificar_status(tarefa_id):
    """Verifica o status de uma tarefa de geração."""
    response = requests.get(f"{BASE_URL}/status-tarefa/{tarefa_id}")
    
    if response.status_code == 200:
        return response.json()
    else:
        print(f"Erro ao verificar status: {response.status_code}")
        print(response.text)
        return None


def esperar_conclusao(tarefa_id, intervalo=5, timeout=300):
    """Espera a conclusão de uma tarefa com polling periódico."""
    print("\nAguardando conclusão da geração...")
    print(f"ID da tarefa: {tarefa_id}")
    print("Progresso: ", end="")
    
    start_time = time.time()
    ultimo_progresso = 0
    
    while True:
        # Verificar timeout
        if time.time() - start_time > timeout:
            print("\nTimeout - a operação demorou muito tempo.")
            return None
        
        # Verificar status
        status_info = verificar_status(tarefa_id)
        
        if not status_info:
            print("\nErro ao verificar status da tarefa.")
            return None
        
        # Atualizar progresso
        progresso = status_info["dados"]["progresso"]
        if progresso > ultimo_progresso:
            print(f"{progresso}%... ", end="", flush=True)
            ultimo_progresso = progresso
        
        # Verificar conclusão
        if status_info["dados"]["status"] in ["concluido", "erro"]:
            print("\nTarefa finalizada!")
            return status_info
        
        # Aguardar próxima verificação
        time.sleep(intervalo)


def main():
    """Função principal do exemplo."""
    print("=========================================================")
    print(" Exemplo de uso da API do Gerador de Questões Jurídicas")
    print("=========================================================")
    
    # Verificar se a API está disponível
    try:
        requests.get(f"{BASE_URL}")
    except requests.exceptions.ConnectionError:
        print(f"Erro: Não foi possível conectar à API em {BASE_URL}")
        print("Certifique-se de que a API está em execução com:")
        print("python -m oral_question_generation.run api")
        sys.exit(1)
    
    # Obter matérias disponíveis
    print("\nObtendo matérias disponíveis...")
    materias = obter_materias()
    
    if not materias:
        print("Não foi possível obter a lista de matérias.")
        sys.exit(1)
    
    print("\nDisciplinas disponíveis:")
    for i, materia in enumerate(materias):
        print(f"{i+1}. {materia}")
    
    # Solicitar escolha ao usuário
    choice = input("\nDigite o número da disciplina (ou Enter para usar Direito Constitucional): ")
    
    # Determinar disciplina escolhida
    disciplina = "Direito Constitucional"  # Valor padrão
    
    if choice.strip():
        try:
            index = int(choice) - 1
            if 0 <= index < len(materias):
                disciplina = materias[index]
        except ValueError:
            # Tentar match com nome da disciplina
            for materia in materias:
                if choice.lower() in materia.lower():
                    disciplina = materia
                    break
    
    print(f"\nUtilizando disciplina: {disciplina}")
    
    # Confirmação
    confirmacao = input("\nDeseja prosseguir com a geração? (s/n): ")
    if confirmacao.lower() not in ['s', 'sim', 'y', 'yes']:
        print("Operação cancelada pelo usuário.")
        return
    
    # Iniciar a geração
    print("\nIniciando geração da questão...")
    resultado_inicio = iniciar_geracao_questao(disciplina)
    
    if not resultado_inicio:
        print("Não foi possível iniciar a geração.")
        return
    
    tarefa_id = resultado_inicio["dados"]["id_tarefa"]
    
    # Aguardar a conclusão
    resultado_final = esperar_conclusao(tarefa_id)
    
    if not resultado_final:
        print("Não foi possível obter o resultado final.")
        return
    
    # Exibir o resultado
    dados = resultado_final["dados"]
    
    print("\n=========================================================")
    print(" Resultado da Geração")
    print("=========================================================")
    
    if dados["status"] == "concluido" and dados.get("resultado"):
        print("Status: success")
        print(f"Mensagem: {dados['resultado']['mensagem']}")
        print(f"Arquivo salvo em: {dados['resultado']['arquivo_salvo']}")
        
        # Salvar resultado em arquivo local
        nome_arquivo = f"questao_{disciplina.lower().replace(' ', '_')}.json"
        with open(nome_arquivo, 'w', encoding='utf-8') as f:
            json.dump(dados["resultado"]["questao"], f, ensure_ascii=False, indent=2)
        
        print(f"Resultado salvo localmente em: {nome_arquivo}")
    else:
        print(f"Status: {dados['status']}")
        print(f"Não foi possível gerar a questão.")


if __name__ == "__main__":
    main() 