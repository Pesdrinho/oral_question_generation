#!/usr/bin/env python
import re
import json
import os
from typing import Dict, List, Optional
from pydantic import BaseModel

from crewai.flow import Flow, listen, start
from dotenv import load_dotenv

# Carregar variáveis de ambiente
load_dotenv()

from .constants import MATERIAS, MATERIAS_OPCOES
from .models import QuestionState, QuestaoJuridica, FlowInput, FlowOutput
from .crews.question_crew.question_crew import QuestionCrew
from .crews.answer_crew.answer_crew import AnswerCrew
from .crews.formatter_crew.formatter_crew import FormatterCrew


class QuestaoFlow(Flow[QuestionState]):
    """Fluxo de geração de questões jurídicas para concursos."""

    @start()
    def identificar_materia(self):
        """Identifica a matéria escolhida e seu ID correspondente."""
        print("Iniciando processo de geração de questão")
        
        # Verificar se já recebemos uma disciplina pelo FlowInput
        if hasattr(self, 'flow_input') and self.flow_input.disciplina:
            disciplina = self.flow_input.disciplina
            print(f"Matéria recebida via input: {disciplina}")
            
            # Verificar se a disciplina é válida
            if disciplina in MATERIAS_OPCOES:
                id_materia = MATERIAS[disciplina]
                print(f"ID da matéria: {id_materia}")
                self.state.disciplina = disciplina
                self.state.id_materia = id_materia
            else:
                print(f"Matéria '{disciplina}' não encontrada. Utilizando Direito Constitucional como padrão.")
                self.state.disciplina = "Direito Constitucional"
                self.state.id_materia = MATERIAS["Direito Constitucional"]
                
            return
        
        # Se não recebemos via FlowInput, solicitamos ao usuário
        print("Escolha a matéria da questão:")
        for i, materia in enumerate(MATERIAS_OPCOES):
            print(f"{i+1}. {materia}")
        
        choice = input("Digite o número da matéria escolhida: ")
        try:
            index = int(choice) - 1
            if 0 <= index < len(MATERIAS_OPCOES):
                disciplina = MATERIAS_OPCOES[index]
                id_materia = MATERIAS[disciplina]
                
                print(f"Matéria escolhida: {disciplina}")
                print(f"ID da matéria: {id_materia}")
                
                self.state.disciplina = disciplina
                self.state.id_materia = id_materia
            else:
                print("Escolha inválida. Utilizando Direito Constitucional como padrão.")
                self.state.disciplina = "Direito Constitucional"
                self.state.id_materia = MATERIAS["Direito Constitucional"]
        except ValueError:
            # Verificar se a entrada corresponde exatamente a uma das matérias na lista
            materia_match = None
            for materia in MATERIAS_OPCOES:
                if re.search(rf"^{re.escape(choice)}$", materia, re.IGNORECASE):
                    materia_match = materia
                    break
            
            if materia_match:
                self.state.disciplina = materia_match
                self.state.id_materia = MATERIAS[materia_match]
                print(f"Matéria escolhida: {materia_match}")
                print(f"ID da matéria: {self.state.id_materia}")
            else:
                print("Entrada inválida. Utilizando Direito Constitucional como padrão.")
                self.state.disciplina = "Direito Constitucional"
                self.state.id_materia = MATERIAS["Direito Constitucional"]

    @listen(identificar_materia)
    def gerar_questao(self):
        """Gera a questão jurídica sem o padrão de resposta."""
        print(f"Gerando questão de {self.state.disciplina}...")
        
        # Criar instância do QuestionCrew
        question_crew = QuestionCrew()
        
        # Configurar uma tarefa inicial para adicionar o contexto da disciplina
        disciplina_context = f"Disciplina da questão: {self.state.disciplina}"
        
        # Executar o crew com os inputs corretos
        result = question_crew.crew().kickoff(inputs={
            "disciplina": self.state.disciplina,
            "contexto_inicial": disciplina_context
        })
        
        print("Questão gerada com sucesso!")
        self.state.questao_parcial = result.raw

    @listen(gerar_questao)
    def gerar_padrao_resposta(self):
        """Gera o padrão de resposta para a questão."""
        print("Gerando padrão de resposta...")
        
        # Passar a questão como input para AnswerCrew
        result = AnswerCrew().crew().kickoff(inputs={"questao": self.state.questao_parcial})
        
        print("Padrão de resposta gerado com sucesso!")
        self.state.padrao_resposta = result.raw

    @listen(gerar_padrao_resposta)
    def formatar_questao_completa(self):
        """Formata a questão completa no padrão JSON."""
        print("Formatando questão completa...")
        
        # Passar todos os parâmetros necessários como inputs para FormatterCrew
        result = FormatterCrew().crew().kickoff(inputs={
            "questao_parcial": self.state.questao_parcial,
            "padrao_resposta": self.state.padrao_resposta,
            "id_materia": self.state.id_materia,
            "disciplina": self.state.disciplina
        })
        
        print("Questão formatada com sucesso!")
        # Transformar de string JSON para objeto Python 
        try:
            questao_json = json.loads(result.raw)
            self.state.questao_completa = QuestaoJuridica(**questao_json)
        except Exception as e:
            print(f"Erro ao processar JSON: {e}")
            self.state.questao_completa = None

    @listen(formatar_questao_completa)
    def salvar_questao(self):
        """Salva a questão completa em um arquivo JSON."""
        if self.state.questao_completa:
            print("Salvando questão...")
            
            # Criar diretório de saída se não existir
            os.makedirs("outputs", exist_ok=True)
            
            # Gerar nome de arquivo com base na disciplina e timestamp
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"outputs/questao_{self.state.disciplina.lower().replace(' ', '_')}_{timestamp}.json"
            
            # Salvar o arquivo
            with open(filename, "w", encoding="utf-8") as f:
                f.write(self.state.questao_completa.model_dump_json(indent=2))
            
            print(f"Questão salva com sucesso no arquivo: {filename}")
            
            # Adicionar o caminho ao resultado final para o FlowOutput
            self.arquivo_salvo = filename
            self.status = "success"
            self.mensagem = "Questão gerada e salva com sucesso."
        else:
            print("Não foi possível salvar a questão devido a erros na formatação.")
            self.arquivo_salvo = ""
            self.status = "error"
            self.mensagem = "Erro na formatação da questão."


def run_flow(input_data: FlowInput) -> FlowOutput:
    """Função principal para executar o fluxo de geração de questões.

    Args:
        input_data: Objeto FlowInput contendo os parâmetros para a geração da questão.

    Returns:
        FlowOutput: Resultado estruturado da geração da questão.
    """
    # Preparar os inputs e executar o fluxo
    questao_flow = QuestaoFlow()
    
    # Atribuir o input ao fluxo
    questao_flow.flow_input = input_data
    
    # Se o id_materia não foi fornecido, ele será definido no fluxo
    if input_data.id_materia:
        questao_flow.state.id_materia = input_data.id_materia
    
    # Executar o fluxo
    questao_flow.kickoff()
    
    # Criar o objeto de saída
    if questao_flow.state.questao_completa:
        return FlowOutput(
            questao=questao_flow.state.questao_completa,
            arquivo_salvo=questao_flow.arquivo_salvo,
            status=questao_flow.status,
            mensagem=questao_flow.mensagem
        )
    else:
        return FlowOutput(
            questao=QuestaoJuridica(
                id_materia="",
                disciplina=input_data.disciplina,
                texto_apoio="",
                tipo_texto_apoio="",
                perguntas=[],
                padrao_resposta=""
            ),
            arquivo_salvo="",
            status="error",
            mensagem="Erro ao gerar a questão jurídica."
        )


def kickoff():
    """Inicia o fluxo de geração de questões diretamente (para linha de comando)."""
    questao_flow = QuestaoFlow()
    questao_flow.kickoff()


def plot():
    """Gera um gráfico do fluxo de geração de questões."""
    questao_flow = QuestaoFlow()
    questao_flow.plot()


if __name__ == "__main__":
    # Quando executado diretamente, permite escolher entre usar o novo método ou método legado
    import argparse
    
    parser = argparse.ArgumentParser(description="Gerador de Questões Jurídicas")
    parser.add_argument("--disciplina", type=str, help="Disciplina jurídica para geração da questão")
    parser.add_argument("--interativo", action="store_true", help="Executa no modo interativo")
    args = parser.parse_args()
    
    if args.interativo:
        # Modo interativo
        kickoff()
    elif args.disciplina:
        # Usando o método com FlowInput
        print(f"Gerando questão para a disciplina: {args.disciplina}")
        input_data = FlowInput(disciplina=args.disciplina)
        resultado = run_flow(input_data)
        print(f"Status: {resultado.status}")
        print(f"Mensagem: {resultado.mensagem}")
        print(f"Arquivo salvo: {resultado.arquivo_salvo}")
    else:
        # Exemplo de uso com valor padrão
        print("Executando com valores de exemplo...")
        exemplo = FlowInput(disciplina="Direito Constitucional")
        resultado = run_flow(exemplo)
        print(f"Status: {resultado.status}")
        print(f"Mensagem: {resultado.mensagem}")
        print(f"Arquivo salvo: {resultado.arquivo_salvo}")
        print("\nPara mais opções, use --help")
