# Imports padrão
import json
from datetime import datetime
from typing import Optional

# Imports de terceiros
from crewai.flow import Flow, listen, start

# Imports locais
from ..config import MATERIAS, MATERIAS_OPCOES
from ..crews.answer_crew.answer_crew import AnswerCrew
from ..crews.question_crew.question_crew import QuestionCrew
from ..formatador_deterministico import formatar_questao_juridica_deterministicamente
from ..gerador_quesitos_llm import gerar_quesitos_via_llm
from ..log_utils.flow_logger import FlowLogger
from ..models.crew_outputs import QuestionCrewOutput, AnswerCrewOutput
from ..utils.crew_utils import extrair_resultado_crew, validar_output_crew

class QuestaoFlow(Flow):
    """Flow simplificado para geração de questões jurídicas."""
    
    def __init__(self, logger: Optional[FlowLogger] = None):
        super().__init__()
        self.logger = logger or FlowLogger()
        self.logger.info("QuestaoFlow inicializado")
        
    @start()
    def inicializar_fluxo(self):
        """Inicializa o fluxo com disciplina do estado."""
        disciplina = self._get_state_value("disciplina", "")
        id_materia = self._get_state_value("id_materia", "")
        
        # Validação simples da disciplina
        if disciplina not in MATERIAS_OPCOES:
            disciplina = MATERIAS_OPCOES[0]  # Usar primeira opção como fallback
            
        id_materia = MATERIAS.get(disciplina, id_materia)
        
        # Atualizar estado
        self._set_state_value("disciplina", disciplina)
        self._set_state_value("id_materia", id_materia)
        
        self.logger.info(f"Fluxo inicializado para: {disciplina}")
        return disciplina
    
    @listen(inicializar_fluxo)
    def gerar_questao_base(self, disciplina):
        """Executa a Question Crew para gerar elementos base da questão."""
        disciplina_state = self._get_state_value("disciplina", disciplina)
        id_materia_state = self._get_state_value("id_materia", "")
        
        # Executar Question Crew
        question_crew = QuestionCrew()
        crew_inputs = {
            "disciplina": disciplina_state,
            "id_materia": id_materia_state
        }
        
        self.logger.info("Executando Question Crew...")
        result = question_crew.crew().kickoff(inputs=crew_inputs)
        
        # Processar resultado usando utilitário
        question_output = extrair_resultado_crew(
            result, 
            QuestionCrewOutput, 
            self.logger
        )
        
        # Fallback se extração falhar
        if not question_output or not validar_output_crew(
            question_output, 
            ['disciplina', 'texto_apoio', 'perguntas'],
            self.logger
        ):
            self.logger.warning("Usando fallback para Question Crew")
            question_output = self._create_simple_question_output()
        
        self._set_state_value("question_output", question_output)
        self.logger.info("Question Crew concluída")
        return question_output
    
    @listen(gerar_questao_base)
    def gerar_respostas_avaliacao(self, question_output):
        """Executa a Answer Crew para gerar padrões de resposta."""
        disciplina = self._get_state_value("disciplina", "")
        id_materia = self._get_state_value("id_materia", "")
        
        # Executar Answer Crew
        answer_crew = AnswerCrew()
        question_output_dict = self._convert_to_dict(question_output)
        
        crew_inputs = {
            "disciplina": disciplina,
            "id_materia": id_materia,
            "question_crew_output": question_output_dict
        }
        
        self.logger.info("Executando Answer Crew...")
        result = answer_crew.crew().kickoff(inputs=crew_inputs)
        
        # Processar resultado usando utilitário
        answer_output = extrair_resultado_crew(
            result, 
            AnswerCrewOutput, 
            self.logger
        )
        
        # Fallback se extração falhar
        if not answer_output or not validar_output_crew(
            answer_output, 
            ['padrao_resposta'], 
            self.logger
        ):
            self.logger.warning("Usando fallback para Answer Crew")
            answer_output = self._create_simple_answer_output()
        
        self._set_state_value("answer_output", answer_output)
        self.logger.info("Answer Crew concluída")
        return answer_output
    
    @listen(gerar_respostas_avaliacao)
    def gerar_quesitos_especificos(self, answer_output):
        """Gera quesitos específicos via LLM."""
        disciplina = self._get_state_value("disciplina", "")
        question_output = self._get_state_value("question_output", None)
        
        # Extrair perguntas para o LLM
        perguntas = []
        texto_apoio = None
        
        if question_output:
            perguntas = getattr(question_output, 'perguntas', []) or []
            texto_apoio = getattr(question_output, 'texto_apoio', None)
        
        if not perguntas or len(perguntas) != 2:
            perguntas = [
                "Discorra sobre os principais aspectos da matéria.",
                "Analise a aplicação prática dos institutos jurídicos."
            ]
        
        self.logger.info("Gerando quesitos específicos...")
        quesitos_especificos = gerar_quesitos_via_llm(
            perguntas=perguntas,
            disciplina=disciplina,
            texto_apoio=texto_apoio,
            logger=self.logger
        )
        
        self._set_state_value("quesitos_especificos", quesitos_especificos)
        return quesitos_especificos
    
    @listen(gerar_quesitos_especificos)
    def formatar_questao_final(self, quesitos_especificos):
        """Formata a questão final usando formatação determinística."""
        disciplina = self._get_state_value("disciplina", "")
        id_materia = self._get_state_value("id_materia", "")
        question_output = self._get_state_value("question_output", None)
        answer_output = self._get_state_value("answer_output", None)
        
        self.logger.info("Formatando questão final...")
        questao_final = formatar_questao_juridica_deterministicamente(
            question_output=question_output,
            answer_output=answer_output,
            quesitos_especificos=quesitos_especificos,
            disciplina=disciplina,
            id_materia=id_materia
        )
        
        self._set_state_value("formatter_output", questao_final)
        self.logger.info("Questão final formatada")
        return questao_final

    # ===================================================================================================== #
    #                                         MÉTODOS AUXILIARES                                            #
    # ===================================================================================================== #
    
    def _get_state_value(self, key: str, default=None):
        """Obtém valor do estado de forma compatível."""
        if hasattr(self.state, 'get'):
            return self.state.get(key, default)
        else:
            return getattr(self.state, key, default)
    
    def _set_state_value(self, key: str, value):
        """Define valor no estado de forma compatível."""
        if hasattr(self.state, 'get'):
            self.state[key] = value
        else:
            setattr(self.state, key, value)
    
    def _processar_question_result(self, result):
        """Processa resultado da Question Crew de forma simples."""
        if result is None:
            return self._create_simple_question_output()
        
        # Tentar extrair texto do resultado
        raw_text = self._extract_text(result)
        if not raw_text:
            return self._create_simple_question_output()
        
        # Tentar extrair JSON
        json_data = self._extract_json(raw_text)
        if json_data:
            return self._create_question_output_from_data(json_data)
        
        return self._create_simple_question_output()
    
    def _processar_answer_result(self, result):
        """Processa resultado da Answer Crew de forma simples."""
        if result is None:
            return self._create_simple_answer_output()
        
        # Tentar extrair texto do resultado
        raw_text = self._extract_text(result)
        if not raw_text:
            return self._create_simple_answer_output()
        
        # Tentar extrair JSON
        json_data = self._extract_json(raw_text)
        if json_data:
            return self._create_answer_output_from_data(json_data)
        
        return self._create_simple_answer_output()
    
    def _extract_text(self, result):
        """Extrai texto de resultado da crew."""
        if hasattr(result, 'raw'):
            return str(result.raw)
        elif hasattr(result, 'output'):
            return str(result.output)
        elif hasattr(result, 'content'):
            return str(result.content)
        else:
            return str(result)
    
    def _extract_json(self, text):
        """Extrai JSON de texto de forma simples."""
        if not text:
            return None
        
        try:
            return json.loads(text)
        except:
            # Tentar encontrar JSON no texto
            import re
            match = re.search(r'\{.*\}', text, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group())
                except:
                    pass
        return None
    
    def _create_simple_question_output(self):
        """Cria output simples da Question Crew."""
        disciplina = self._get_state_value("disciplina", "Direito Civil")
        id_materia = self._get_state_value("id_materia", "MAT001")
        
        class SimpleQuestionOutput:
            def __init__(self):
                self.id_materia = id_materia
                self.disciplina = disciplina
                self.texto_apoio = f"Situação hipotética para avaliação oral em {disciplina}."
                self.tipo_texto_apoio = "situação hipotética"
                self.perguntas = [
                    f"Discorra sobre os principais aspectos de {disciplina}.",
                    f"Analise a aplicação prática dos institutos de {disciplina}."
                ]
        
        return SimpleQuestionOutput()
    
    def _create_simple_answer_output(self):
        """Cria output mais elaborado da Answer Crew quando o processamento falha."""
        disciplina = self._get_state_value("disciplina", "Direito Civil")
        
        # Tentar obter perguntas do estado para personalizar a resposta
        question_output = self._get_state_value("question_output", None)
        perguntas = []
        if question_output and hasattr(question_output, 'perguntas'):
            perguntas = question_output.perguntas
        
        # Gerar padrão de resposta contextualizado
        if perguntas:
            padrao_contextualizado = self._gerar_padrao_personalizado(disciplina, perguntas)
        else:
            padrao_contextualizado = self._gerar_padrao_disciplina(disciplina)
        
        class SimpleAnswerOutput:
            def __init__(self, padrao):
                self.padrao_resposta = padrao
        
        return SimpleAnswerOutput(padrao_contextualizado)
    
    def _gerar_padrao_personalizado(self, disciplina: str, perguntas: list) -> str:
        """Gera padrão de resposta personalizado baseado nas perguntas."""
        elementos_esperados = []
        
        for pergunta in perguntas:
            pergunta_lower = pergunta.lower()
            
            # Identificar elementos chave baseados na pergunta
            if any(word in pergunta_lower for word in ['analise', 'analyze']):
                elementos_esperados.append("análise crítica dos institutos jurídicos")
            if any(word in pergunta_lower for word in ['princípio', 'principle']):
                elementos_esperados.append("demonstração dos princípios fundamentais")
            if any(word in pergunta_lower for word in ['aplicação', 'application', 'aplique']):
                elementos_esperados.append("aplicação prática ao caso concreto")
            if any(word in pergunta_lower for word in ['responsabilidade', 'liability']):
                elementos_esperados.append("identificação dos elementos da responsabilidade")
            if any(word in pergunta_lower for word in ['procedimento', 'process']):
                elementos_esperados.append("conhecimento dos procedimentos legais")
            if any(word in pergunta_lower for word in ['direito', 'lei', 'legal']):
                elementos_esperados.append("fundamentação legal adequada")
        
        # Se não identificou elementos específicos, usar genéricos da disciplina
        if not elementos_esperados:
            return self._gerar_padrao_disciplina(disciplina)
        
        # Construir padrão personalizado
        padrao = f"O candidato deve demonstrar: {', '.join(elementos_esperados)}. "
        padrao += f"A resposta deve evidenciar conhecimento sólido de {disciplina}, "
        padrao += "capacidade de articulação lógica dos argumentos e aplicação adequada "
        padrao += "dos institutos jurídicos ao contexto apresentado na questão."
        
        return padrao
    
    def _gerar_padrao_disciplina(self, disciplina: str) -> str:
        """Gera padrão de resposta específico por disciplina."""
        padroes = {
            "Direito Civil": "O candidato deve demonstrar conhecimento dos institutos fundamentais do direito civil, capacidade de análise de relações jurídicas entre particulares e aplicação adequada das normas às situações concretas.",
            
            "Direito Constitucional": "O candidato deve demonstrar conhecimento dos princípios constitucionais fundamentais, compreensão da estrutura do Estado e aplicação adequada dos direitos e garantias fundamentais.",
            
            "Direito Administrativo": "O candidato deve demonstrar conhecimento dos princípios da administração pública, compreensão dos atos administrativos e aplicação adequada do regime jurídico-administrativo.",
            
            "Direito Processual Civil": "O candidato deve demonstrar conhecimento dos institutos processuais, compreensão dos procedimentos judiciais e aplicação adequada das normas processuais.",
            
            "Direito Penal": "O candidato deve demonstrar conhecimento da teoria geral do crime, compreensão dos tipos penais e aplicação adequada das normas penais.",
            
            "Direito Tributário": "O candidato deve demonstrar conhecimento do sistema tributário nacional, compreensão das espécies tributárias e aplicação adequada da legislação fiscal.",
            
            "Direito do Trabalho": "O candidato deve demonstrar conhecimento das relações de trabalho, compreensão dos direitos trabalhistas e aplicação adequada da legislação laboral."
        }
        
        return padroes.get(disciplina, 
            f"O candidato deve demonstrar conhecimento dos institutos fundamentais de {disciplina}, "
            "capacidade de análise jurídica e aplicação adequada das normas às situações práticas."
        )
    
    def _create_question_output_from_data(self, data):
        """Cria output da Question Crew a partir de dados JSON."""
        class QuestionOutputFromData:
            def __init__(self, data):
                self.id_materia = data.get("id_materia", "MAT001")
                self.disciplina = data.get("disciplina", "Direito Civil")
                self.texto_apoio = data.get("texto_apoio", "Texto de apoio não disponível")
                self.tipo_texto_apoio = data.get("tipo_texto_apoio", "situação hipotética")
                self.perguntas = data.get("perguntas", [
                    "Discorra sobre os principais aspectos da matéria.",
                    "Analise a aplicação prática dos institutos jurídicos."
                ])
        
        return QuestionOutputFromData(data)
    
    def _create_answer_output_from_data(self, data):
        """Cria output da Answer Crew a partir de dados JSON."""
        class AnswerOutputFromData:
            def __init__(self, data):
                self.padrao_resposta = data.get("padrao_resposta", "Padrão de resposta não disponível")
        
        return AnswerOutputFromData(data)
    
    def _convert_to_dict(self, obj):
        """
        Converte objeto Pydantic para dict recursivamente.
        
        Usa model_dump() se disponível (Pydantic v2) para converter
        todos os objetos aninhados para dicts primitivos.
        """
        if obj is None:
            return {}
        
        # Se é um modelo Pydantic (tem model_dump)
        if hasattr(obj, 'model_dump'):
            return obj.model_dump()
        
        # Se é um modelo Pydantic antigo (tem dict())
        elif hasattr(obj, 'dict'):
            return obj.dict()
        
        # Se já é um dict
        elif isinstance(obj, dict):
            return obj
        
        # Fallback: tentar __dict__
        elif hasattr(obj, '__dict__'):
            return obj.__dict__
        
        else:
            return {}