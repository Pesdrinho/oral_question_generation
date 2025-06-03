"""
Flow principal para geração de questões jurídicas.

Este módulo contém o fluxo de trabalho principal, limpo e modular,
responsável por coordenar as crews e gerenciar o estado.
"""

import json
from typing import Optional
from datetime import datetime

from crewai.flow import Flow, listen, start

from ..logging import FlowLogger
from ..constants import MATERIAS, MATERIAS_OPCOES
from ..crews.question_crew.question_crew import QuestionCrew
from ..crews.answer_crew.answer_crew import AnswerCrew
from ..crews.formatter_crew.formatter_crew import FormatterCrew

class QuestaoFlow(Flow):
    """
    Flow principal para geração de questões jurídicas.
    
    Coordena a execução sequencial das crews e mantém o estado
    consistente durante todo o processo.
    """
    
    def __init__(self, logger: Optional[FlowLogger] = None):
        """
        Inicializa o flow.
        
        Args:
            logger: Logger para rastreamento (criado automaticamente se não fornecido)
        """
        super().__init__()
        self.logger = logger or FlowLogger()
        
    @start()
    def inicializar_fluxo(self):
        """
        Inicializa o fluxo e identifica a matéria.
        
        Ponto de entrada do flow que configura o estado inicial
        e identifica a disciplina jurídica a ser trabalhada.
        """
        # Acessar dados do state usando getattr() para compatibilidade
        # O state pode ser StateWithId (objeto) ou dict dependendo da versão do CrewAI
        if hasattr(self.state, 'get'):
            # Estado como dicionário
            disciplina = self.state.get("disciplina", "Direito Civil")
            id_materia = self.state.get("id_materia", "")
        else:
            # Estado como objeto (StateWithId)
            disciplina = getattr(self.state, "disciplina", "Direito Civil")
            id_materia = getattr(self.state, "id_materia", "")
        
        try:
            # Validar e configurar disciplina
            disciplina_validada = self._validar_disciplina(disciplina)
            id_materia_validado = MATERIAS.get(disciplina_validada, id_materia)
            
            # Atualizar estado de forma compatível
            if hasattr(self.state, 'get'):
                # Estado como dicionário
                self.state["disciplina"] = disciplina_validada
                self.state["id_materia"] = id_materia_validado
                self.state["question_output"] = None
                self.state["answer_output"] = None
                self.state["formatter_output"] = None
            else:
                # Estado como objeto
                setattr(self.state, "disciplina", disciplina_validada)
                setattr(self.state, "id_materia", id_materia_validado)
                setattr(self.state, "question_output", None)
                setattr(self.state, "answer_output", None)
                setattr(self.state, "formatter_output", None)
            
            self.logger.info(f"Fluxo inicializado para disciplina: {disciplina_validada}")
            
            return disciplina_validada
            
        except Exception as e:
            error_msg = f"Erro na inicialização: {str(e)}"
            self.logger.error(error_msg)
            raise
    
    @listen(inicializar_fluxo)
    def gerar_questao_base(self, disciplina):
        """
        Executa a Question Crew para gerar a base da questão.
        
        Produz texto de apoio, perguntas e contexto inicial
        necessário para as próximas etapas.
        """
        # Obter valores do estado
        disciplina_state = self._get_state_value("disciplina", disciplina)
        id_materia_state = self._get_state_value("id_materia", "")
        
        try:
            # Instanciar e executar Question Crew
            question_crew = QuestionCrew()
            
            crew_inputs = {
                "disciplina": disciplina_state,
                "id_materia": id_materia_state
            }
            
            self.logger.info(f"Executando Question Crew com inputs: {crew_inputs}")
            result = question_crew.crew().kickoff(inputs=crew_inputs)
            
            # Processar resultado
            question_output = self._processar_resultado_question_crew(result)
            
            # Salvar no estado
            self._set_state_value("question_output", question_output)
            
            self.logger.info("Question Crew executada com sucesso")
            
            return question_output
            
        except Exception as e:
            error_msg = f"Erro na Question Crew: {str(e)}"
            self.logger.error(error_msg)
            raise
    
    @listen(gerar_questao_base)
    def gerar_respostas(self, question_output):
        """
        Executa a Answer Crew para gerar padrões de resposta.
        
        Recebe o output da Question Crew e produz respostas
        detalhadas para cada pergunta formulada.
        """
        if not question_output:
            raise ValueError("Output da Question Crew não encontrado")
        
        # Obter valores do estado
        disciplina_state = self._get_state_value("disciplina", "Direito Civil")
        id_materia_state = self._get_state_value("id_materia", "")
        
        try:
            # Instanciar e executar Answer Crew
            answer_crew = AnswerCrew()
            
            # Preparar dados para a Answer Crew
            if question_output and hasattr(question_output, 'model_dump'):
                # Usar model_dump com serialização para lidar com datetime
                question_data = question_output.model_dump(mode='json')
            else:
                # Fallback para dados básicos
                question_data = {
                    "disciplina": "Direito Civil",
                    "texto_apoio": "Texto de apoio não disponível",
                    "perguntas": ["Pergunta não disponível"]
                }
            
            crew_inputs = {
                "question_data": question_data,
                "disciplina": self._get_state_value("disciplina", "Direito Civil"),
                "id_materia": self._get_state_value("id_materia", "")
            }
            
            self.logger.info("Executando Answer Crew")
            result = answer_crew.crew().kickoff(inputs=crew_inputs)
            
            # Processar resultado
            answer_output = self._processar_resultado_answer_crew(result)
            
            # Salvar no estado
            self._set_state_value("answer_output", answer_output)
            
            self.logger.info("Answer Crew executada com sucesso")
            
            return answer_output
            
        except Exception as e:
            error_msg = f"Erro na Answer Crew: {str(e)}"
            self.logger.error(error_msg)
            raise
    
    @listen(gerar_respostas)
    def formatar_questao_final(self, answer_output):
        """
        Executa a Formatter Crew para formatação final.
        
        Combina todos os outputs anteriores e produz a questão
        jurídica completa e estruturada.
        """
        try:
            # No Flow do CrewAI, precisamos obter o question_output do estado
            # pois só recebemos o answer_output como parâmetro
            question_output = self._get_state_value("question_output", None)
            
            # Verificar se ambos os outputs estão disponíveis
            if not question_output:
                self.logger.warning("Question output não encontrado no estado")
                # Criar um output dummy para continuar
                question_output = self._create_dummy_question_output()
            
            if not answer_output:
                self.logger.warning("Answer output não fornecido")
                # Criar um output dummy para continuar
                answer_output = self._create_dummy_answer_output()
            
            # Preparar dados para a Formatter Crew usando model_dump com serialização
            formatter_crew = FormatterCrew()
            
            # Serializar os dados adequadamente
            question_data = question_output.model_dump(mode='json') if hasattr(question_output, 'model_dump') else {}
            answer_data = answer_output.model_dump(mode='json') if hasattr(answer_output, 'model_dump') else {}
            
            crew_inputs = {
                "question_data": question_data,
                "answer_data": answer_data,
                "disciplina": self._get_state_value("disciplina", "Direito Civil"),
                "id_materia": self._get_state_value("id_materia", "")
            }
            
            self.logger.info("Executando Formatter Crew")
            result = formatter_crew.crew().kickoff(inputs=crew_inputs)
            
            # Processar resultado
            formatter_output = self._processar_resultado_formatter_crew(result)
            
            # Salvar no estado
            self._set_state_value("formatter_output", formatter_output)
            self._set_state_value("is_completed", True)
            
            self.logger.info("Formatter Crew executada com sucesso - Fluxo completo")
            
            return formatter_output
            
        except Exception as e:
            error_msg = f"Erro na Formatter Crew: {str(e)}"
            self.logger.error(error_msg)
            # Não fazer raise para não quebrar o flow, apenas logar
            self.logger.warning("Continuando com output dummy para Formatter Crew")
            return self._create_dummy_formatter_output()
    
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
    
    def _validar_disciplina(self, disciplina: str) -> str:
        """
        Valida e normaliza a disciplina fornecida.
        
        Args:
            disciplina: Nome da disciplina
            
        Returns:
            Nome normalizado da disciplina
        """
        if not disciplina:
            return "Direito Constitucional"  # Padrão
        
        # Verificar se é uma disciplina válida
        if disciplina in MATERIAS_OPCOES:
            return disciplina
        
        # Tentar encontrar correspondência parcial
        disciplina_lower = disciplina.lower()
        for opcao in MATERIAS_OPCOES:
            if disciplina_lower in opcao.lower() or opcao.lower() in disciplina_lower:
                return opcao
        
        # Se não encontrou, usar padrão
        self.logger.warning(f"Disciplina '{disciplina}' não reconhecida, usando Direito Constitucional")
        return "Direito Constitucional"
    
    def _processar_resultado_question_crew(self, result):
        """
        Processa o resultado bruto da Question Crew.
        
        Args:
            result: Resultado bruto da crew
            
        Returns:
            QuestionCrewOutput estruturado ou None em caso de erro
        """
        try:
            # Importar o modelo correto
            from ..models.crew_outputs import QuestionCrewOutput
            
            # Extrair JSON do resultado
            if hasattr(result, 'raw'):
                raw_text = result.raw
            else:
                raw_text = str(result)
            
            # Tentar extrair JSON válido
            json_data = self._extrair_json_de_texto(raw_text)
            
            # Criar instância real do modelo Pydantic
            if json_data:
                # Garantir campos obrigatórios
                default_data = {
                    "id_materia": json_data.get("id_materia", "GERAL"),
                    "disciplina": json_data.get("disciplina", "Direito Civil"),
                    "texto_apoio": json_data.get("texto_apoio", "Texto de apoio gerado"),
                    "tipo_texto_apoio": json_data.get("tipo_texto_apoio", "situação hipotética"),
                    "perguntas": json_data.get("perguntas", ["Pergunta exemplo"]),
                    "topicos_avaliacao": json_data.get("topicos_avaliacao", [])
                }
                
                return QuestionCrewOutput.model_validate(default_data)
            else:
                self.logger.warning("Não foi possível extrair JSON válido da Question Crew")
                # Retornar instância padrão
                return QuestionCrewOutput(
                    id_materia="GERAL",
                    disciplina="Direito Civil",
                    texto_apoio="Texto de apoio não disponível",
                    tipo_texto_apoio="situação hipotética",
                    perguntas=["Pergunta não disponível"]
                )
                
        except Exception as e:
            self.logger.error(f"Erro ao processar resultado da Question Crew: {str(e)}")
            # Retornar instância padrão em caso de erro
            return QuestionCrewOutput(
                id_materia="GERAL",
                disciplina="Direito Civil",
                texto_apoio="Erro na geração do texto de apoio",
                tipo_texto_apoio="situação hipotética",
                perguntas=["Erro na geração da pergunta"]
            )
    
    def _processar_resultado_answer_crew(self, result):
        """
        Processa o resultado bruto da Answer Crew.
        
        Args:
            result: Resultado bruto da crew
            
        Returns:
            AnswerCrewOutput estruturado ou None em caso de erro
        """
        try:
            # Importar o modelo correto
            from ..models.crew_outputs import AnswerCrewOutput
            
            # Similar à Question Crew
            if hasattr(result, 'raw'):
                raw_text = result.raw
            else:
                raw_text = str(result)
            
            json_data = self._extrair_json_de_texto(raw_text)
            
            if json_data:
                # Garantir campos obrigatórios
                default_data = {
                    "question_crew_id": "quest_" + str(hash(str(json_data)) % 10000),
                    "perguntas_com_respostas": json_data.get("perguntas_com_respostas", [
                        {"pergunta": "Pergunta exemplo", "padrao_resposta": "Resposta exemplo"}
                    ]),
                    "padrao_resposta_geral": json_data.get("padrao_resposta_geral", "Padrão de resposta geral"),
                    "referencias_legais": json_data.get("referencias_legais", []),
                    "fontes_consultadas": json_data.get("fontes_consultadas", [])
                }
                
                return AnswerCrewOutput.model_validate(default_data)
            else:
                self.logger.warning("Não foi possível extrair JSON válido da Answer Crew")
                # Retornar instância padrão
                return AnswerCrewOutput(
                    question_crew_id="quest_default",
                    perguntas_com_respostas=[{
                        "pergunta": "Pergunta não disponível", 
                        "padrao_resposta": "Resposta não disponível"
                    }],
                    padrao_resposta_geral="Padrão de resposta não disponível"
                )
                
        except Exception as e:
            self.logger.error(f"Erro ao processar resultado da Answer Crew: {str(e)}")
            # Retornar instância padrão em caso de erro
            return AnswerCrewOutput(
                question_crew_id="quest_error",
                perguntas_com_respostas=[{
                    "pergunta": "Erro na geração da pergunta", 
                    "padrao_resposta": "Erro na geração da resposta"
                }],
                padrao_resposta_geral="Erro na geração do padrão de resposta"
            )
    
    def _processar_resultado_formatter_crew(self, result):
        """
        Processa o resultado bruto da Formatter Crew.
        
        Args:
            result: Resultado bruto da crew
            
        Returns:
            QuestaoJuridica estruturado ou None em caso de erro
        """
        try:
            # Importar o modelo correto - FormatterCrew deve retornar QuestaoJuridica
            from ..models.final_output import QuestaoJuridica
            from ..models.base import QuesitosFixos, QuesitoPergunta, ReferenciaLegal, TopicoAvaliacao
            
            # A FormatterCrew está configurada com output_pydantic=QuestaoJuridica
            # então deve retornar diretamente uma instância do modelo
            if hasattr(result, 'model_dump') and hasattr(result, 'id_questao'):
                # Resultado já é uma instância de QuestaoJuridica
                return result
            
            # Se result ainda é texto/string, tentar extrair JSON
            if hasattr(result, 'raw'):
                raw_text = result.raw
            else:
                raw_text = str(result)
            
            json_data = self._extrair_json_de_texto(raw_text)
            
            if json_data:
                # Garantir todos os campos obrigatórios para QuestaoJuridica
                
                # Obter dados das crews anteriores do estado
                question_output = self._get_state_value("question_output", None)
                answer_output = self._get_state_value("answer_output", None)
                
                # Dados básicos obrigatórios
                default_data = {
                    "id_questao": json_data.get("id_questao", f"quest_{hash(str(json_data)) % 10000}"),
                    "id_materia": json_data.get("id_materia", self._get_state_value("id_materia", "GERAL")),
                    "disciplina": json_data.get("disciplina", self._get_state_value("disciplina", "Direito Civil")),
                    
                    # Conteúdo principal - usar dados das crews anteriores se disponível
                    "texto_apoio": json_data.get("texto_apoio", 
                        question_output.texto_apoio if question_output and hasattr(question_output, 'texto_apoio') 
                        else "Texto de apoio não disponível"),
                    
                    "tipo_texto_apoio": json_data.get("tipo_texto_apoio",
                        question_output.tipo_texto_apoio if question_output and hasattr(question_output, 'tipo_texto_apoio')
                        else "situação hipotética"),
                    
                    "perguntas": json_data.get("perguntas",
                        question_output.perguntas if question_output and hasattr(question_output, 'perguntas')
                        else ["Pergunta não disponível"]),
                    
                    "perguntas_com_respostas": json_data.get("perguntas_com_respostas",
                        answer_output.perguntas_com_respostas if answer_output and hasattr(answer_output, 'perguntas_com_respostas')
                        else [{"pergunta": "Pergunta não disponível", "padrao_resposta": "Resposta não disponível"}]),
                    
                    "padrao_resposta_geral": json_data.get("padrao_resposta_geral",
                        answer_output.padrao_resposta_geral if answer_output and hasattr(answer_output, 'padrao_resposta_geral')
                        else "Padrão de resposta não disponível"),
                    
                    # Avaliação e tópicos
                    "topicos_avaliacao": json_data.get("topicos_avaliacao", []),
                    "referencias_legais": json_data.get("referencias_legais", []),
                    "fontes_consultadas": json_data.get("fontes_consultadas", []),
                    
                    # Quesitos obrigatórios
                    "quesitos_fixos": json_data.get("quesitos_fixos", {
                        "argumentacao": {"conceito_0": "Ausência total de argumentação", "conceito_1": "Argumentação precária", "conceito_2": "Argumentação satisfatória", "conceito_3": "Argumentação excelente"},
                        "raciocinio": {"conceito_0": "Ausência de articulação lógica", "conceito_1": "Articulação precária", "conceito_2": "Articulação satisfatória", "conceito_3": "Articulação excelente"},
                        "comunicacao": {"conceito_0": "Comunicação inadequada", "conceito_1": "Comunicação precária", "conceito_2": "Comunicação satisfatória", "conceito_3": "Comunicação excelente"},
                        "vernaculo": {"conceito_0": "Erros grosseiros", "conceito_1": "Deslizes esporádicos", "conceito_2": "Bom domínio"},
                        "linguagem_juridica": {"conceito_0": "Terminologia inadequada", "conceito_1": "Terminologia imprecisa", "conceito_2": "Terminologia precisa"}
                    }),
                    
                    "quesitos_especificos": json_data.get("quesitos_especificos", []),
                    
                    # Metadados de qualidade
                    "nivel_complexidade": json_data.get("nivel_complexidade", "intermediário"),
                    "score_qualidade": json_data.get("score_qualidade", 0.8),
                    "cobertura_topicos": json_data.get("cobertura_topicos", 0.8),
                    "validacao_estrutural": json_data.get("validacao_estrutural", True),
                    "pontos_melhoria": json_data.get("pontos_melhoria", []),
                    
                    # Metadados de geração
                    "data_geracao": json_data.get("data_geracao", "2025-06-03T00:00:00"),
                    "versao_sistema": json_data.get("versao_sistema", "1.0.0"),
                    "tempo_geracao": json_data.get("tempo_geracao", None),
                    "tokens_utilizados": json_data.get("tokens_utilizados", None)
                }
                
                return QuestaoJuridica.model_validate(default_data)
            else:
                self.logger.warning("Não foi possível extrair JSON válido da Formatter Crew")
                # Retornar instância padrão usando dados das crews anteriores
                return self._create_questao_juridica_fallback()
                
        except Exception as e:
            self.logger.error(f"Erro ao processar resultado da Formatter Crew: {str(e)}")
            # Retornar instância padrão em caso de erro
            return self._create_questao_juridica_fallback()
    
    def _create_questao_juridica_fallback(self):
        """Cria uma instância fallback de QuestaoJuridica usando dados disponíveis."""
        from ..models.final_output import QuestaoJuridica
        
        # Obter dados das crews anteriores
        question_output = self._get_state_value("question_output", None)
        answer_output = self._get_state_value("answer_output", None)
        
        return QuestaoJuridica(
            id_questao="quest_fallback",
            id_materia=self._get_state_value("id_materia", "GERAL"),
            disciplina=self._get_state_value("disciplina", "Direito Civil"),
            
            texto_apoio=question_output.texto_apoio if question_output and hasattr(question_output, 'texto_apoio') else "Texto de apoio não disponível",
            tipo_texto_apoio=question_output.tipo_texto_apoio if question_output and hasattr(question_output, 'tipo_texto_apoio') else "situação hipotética",
            perguntas=question_output.perguntas if question_output and hasattr(question_output, 'perguntas') else ["Pergunta não disponível"],
            
            perguntas_com_respostas=answer_output.perguntas_com_respostas if answer_output and hasattr(answer_output, 'perguntas_com_respostas') else [{"pergunta": "Pergunta fallback", "padrao_resposta": "Resposta fallback"}],
            padrao_resposta_geral=answer_output.padrao_resposta_geral if answer_output and hasattr(answer_output, 'padrao_resposta_geral') else "Padrão de resposta fallback",
            
            topicos_avaliacao=[],
            referencias_legais=[],
            fontes_consultadas=[],
            
            quesitos_fixos={
                "argumentacao": {"conceito_0": "Ausência total de argumentação", "conceito_1": "Argumentação precária", "conceito_2": "Argumentação satisfatória", "conceito_3": "Argumentação excelente"},
                "raciocinio": {"conceito_0": "Ausência de articulação lógica", "conceito_1": "Articulação precária", "conceito_2": "Articulação satisfatória", "conceito_3": "Articulação excelente"},
                "comunicacao": {"conceito_0": "Comunicação inadequada", "conceito_1": "Comunicação precária", "conceito_2": "Comunicação satisfatória", "conceito_3": "Comunicação excelente"},
                "vernaculo": {"conceito_0": "Erros grosseiros", "conceito_1": "Deslizes esporádicos", "conceito_2": "Bom domínio"},
                "linguagem_juridica": {"conceito_0": "Terminologia inadequada", "conceito_1": "Terminologia imprecisa", "conceito_2": "Terminologia precisa"}
            },
            quesitos_especificos=[],
            
            nivel_complexidade="intermediário",
            score_qualidade=0.5,
            cobertura_topicos=0.5,
            validacao_estrutural=False,
            pontos_melhoria=["Questão gerada em modo fallback"]
        )
    
    def _extrair_json_de_texto(self, texto: str):
        """
        Extrai JSON válido de um texto que pode conter outros conteúdos.
        
        Args:
            texto: Texto bruto que pode conter JSON
            
        Returns:
            Dicionário JSON extraído ou None
        """
        import re
        
        try:
            # Tentar carregar como JSON direto
            return json.loads(texto)
        except:
            pass
        
        # Procurar padrão JSON no texto
        json_pattern = r'```(?:json)?\s*(\{[\s\S]*?\})\s*```'
        matches = re.findall(json_pattern, texto)
        
        for match in matches:
            try:
                return json.loads(match)
            except:
                continue
        
        # Procurar JSON sem delimitadores
        json_pattern = r'(\{[\s\S]*\})'
        matches = re.findall(json_pattern, texto)
        
        for match in matches:
            try:
                return json.loads(match)
            except:
                continue
        
        return None
    
    def _create_dummy_question_output(self):
        """Cria um output dummy para Question Crew quando não disponível."""
        class DummyQuestionOutput:
            def __init__(self):
                self.disciplina = "Direito Civil"
                self.texto_apoio = "Texto de apoio não disponível"
                self.perguntas = ["Pergunta exemplo não disponível"]
                self.topicos_avaliacao = ["Tópico exemplo"]
                
            def model_dump(self):
                return {
                    "disciplina": self.disciplina,
                    "texto_apoio": self.texto_apoio,
                    "perguntas": self.perguntas,
                    "topicos_avaliacao": self.topicos_avaliacao
                }
        
        return DummyQuestionOutput()
    
    def _create_dummy_answer_output(self):
        """Cria um output dummy para Answer Crew quando não disponível."""
        class DummyAnswerOutput:
            def __init__(self):
                self.perguntas_com_respostas = [{"pergunta": "Exemplo", "padrao_resposta": "Resposta exemplo"}]
                self.padrao_resposta_geral = "Padrão de resposta não disponível"
                self.referencias_legais = ["Referência exemplo"]
                
            def model_dump(self):
                return {
                    "perguntas_com_respostas": self.perguntas_com_respostas,
                    "padrao_resposta_geral": self.padrao_resposta_geral,
                    "referencias_legais": self.referencias_legais
                }
        
        return DummyAnswerOutput()
    
    def _create_dummy_formatter_output(self):
        """Cria um output dummy para Formatter Crew quando há erro."""
        return self._create_questao_juridica_fallback() 