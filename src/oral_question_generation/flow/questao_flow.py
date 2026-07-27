import os
import traceback
from datetime import datetime
from typing import Optional

# Imports de terceiros
from crewai.flow.flow import Flow, listen, start

# Imports locais
from ..config import MATERIAS, MATERIAS_OPCOES
from ..crews.answer_crew.answer_crew import AnswerCrew
from ..crews.question_crew.question_crew import QuestionCrew
from ..formatador_deterministico import formatar_questao_juridica_deterministicamente
from ..gerador_quesitos_llm import gerar_quesitos_via_llm
from ..log_utils.flow_logger import FlowLogger, global_logger
from ..models.crew_outputs import QuestionCrewOutput, AnswerCrewOutput
from ..models.flow_state import QuestaoFlowState, ContextoExtraidoModel
from ..models.error_flags import (
    ErrorSeverity,
    ErrorSource,
    FlowExecutionContext
)
from ..utils.crew_utils import extrair_resultado_crew, validar_output_crew
from ..utils.context_extractor import (
    extrair_contexto_juridico,
)

from ..tools import set_tool_context, clear_tool_context, get_rag_results, clear_rag_results
from ..utils.enunciado_validator import EnunciadoValidator
from ..utils.citation_validator import validar_citacoes
from ..utils.document_scope_validator import validar_escopo_documental
from ..utils.document_classifier import (
    detectar_tipo_documento,
    identificador_ancora,
)
from ..utils.step_debugger import StepDebugger
from ..models.inaceitabilidade import (
    InaceitabilidadeCodigo,
    InaceitabilidadeColecao,
    Severidade,
)
from ..models.rag_references import ReferenciasRAGCollection


class QuestaoFlow(Flow[QuestaoFlowState]):
    """
    Flow estruturado para geração de questões jurídicas.

    REFATORAÇÃO v2.0:
    - Usa Structured State com QuestaoFlowState (Pydantic)
    - Acesso tipado via self.state.campo
    - Serialização consistente com model_dump()
    - Sem métodos _get/_set_state_value

    RESILIÊNCIA: Este fluxo é projetado para continuar mesmo quando
    ferramentas falham. Erros são registrados nas flags de execução
    e incluídos no JSON final para debug.
    """

    def __init__(self, logger: Optional[FlowLogger] = None):
        super().__init__()
        self.logger = logger or global_logger

        # Resetar contexto de execução para nova execução
        FlowExecutionContext.reset()
        self.execution_context = FlowExecutionContext.get_instance()

        # Debugger para salvar inputs/outputs
        self.step_debugger = StepDebugger()

        # Limpar contexto das ferramentas e resultados RAG anteriores
        clear_tool_context()
        clear_rag_results()

        self.logger.info("QuestaoFlow v2.0 inicializado com Structured State")

    @start()
    def inicializar_fluxo(self):
        """Inicializa o fluxo com disciplina do estado."""
        # Acesso direto tipado ao state
        disciplina = self.state.disciplina
        id_materia = self.state.id_materia

        # Registrar início
        self.state.started_at = datetime.now()

        # Validação da disciplina
        if disciplina not in MATERIAS_OPCOES:
            disciplina = MATERIAS_OPCOES[0]  # Usar primeira opção como fallback

        id_materia = MATERIAS.get(disciplina, id_materia)

        # Atualizar estado diretamente
        self.state.disciplina = disciplina
        self.state.id_materia = id_materia

        # Configurar contexto inicial para as ferramentas (permite filtro RAG desde a Question Crew)
        set_tool_context({"disciplina_atual": disciplina})

        self.logger.info(f"Fluxo inicializado para: {disciplina}")
        return disciplina

    # Minimum word count for texto_apoio (below 200 target, but hard floor)
    _MIN_TEXTO_APOIO_WORDS = 150
    # Minimum word count for padrao_resposta (well below 1500 target, but catches garbage)
    _MIN_PADRAO_RESPOSTA_WORDS = 200

    @listen(inicializar_fluxo)
    def gerar_questao_base(self, disciplina: str):
        """Executa a Question Crew para gerar elementos base da questão."""
        flags = self.execution_context.get_flags()

        question_output = self._executar_question_crew(flags)

        # Validar tamanho do texto de apoio e retry se necessário
        if question_output and question_output.texto_apoio:
            word_count = len(question_output.texto_apoio.split())
            if word_count < self._MIN_TEXTO_APOIO_WORDS:
                self.logger.warning(
                    f"⚠️ texto_apoio com apenas {word_count} palavras "
                    f"(mínimo: {self._MIN_TEXTO_APOIO_WORDS}). Executando retry..."
                )
                flags.add_warning(
                    f"Question Crew gerou texto_apoio curto ({word_count} palavras). Retry executado."
                )
                # Retry: limpar RAG results e executar novamente
                clear_rag_results()
                set_tool_context({"disciplina_atual": self.state.disciplina})
                retry_output = self._executar_question_crew(flags)
                if retry_output and retry_output.texto_apoio:
                    retry_words = len(retry_output.texto_apoio.split())
                    if retry_words > word_count:
                        self.logger.info(
                            f"✅ Retry produziu texto_apoio com {retry_words} palavras "
                            f"(anterior: {word_count})"
                        )
                        question_output = retry_output
                    else:
                        self.logger.warning(
                            f"⚠️ Retry não melhorou ({retry_words} palavras). "
                            f"Mantendo output original."
                        )

        # Salvar no state tipado
        self.state.question_output = question_output
        self.logger.info("Question Crew concluída")
        
        # Validar se RAG foi usado na Question Crew
        rag_results_after_question = get_rag_results()
        if not rag_results_after_question:
            self.logger.warning("⚠️ Question Crew NÃO usou busca RAG! Isto será registrado nas flags.")
            flags.add_warning("Question Crew não realizou busca RAG - texto de apoio sem base vetorial")
        else:
            total_docs = sum(len(r.get('results', [])) for r in rag_results_after_question)
            self.logger.info(f"✅ Question Crew usou RAG: {len(rag_results_after_question)} consulta(s), {total_docs} documento(s)")

        # Seleção do documento-âncora (estratégia da fonte única).
        # Ativada por padrão. Setar USE_DOCUMENT_ANCHOR=false para desligar
        # em testes A/B ou em rollback de emergência.
        if os.getenv("USE_DOCUMENT_ANCHOR", "true").lower() in ("true", "1", "yes"):
            self._selecionar_documento_ancora(rag_results_after_question, flags)

        # Validação anti-spoiler do enunciado (observabilidade — não bloqueia o fluxo)
        if question_output and question_output.texto_apoio:
            validator = EnunciadoValidator(strict_mode=True)
            v_result = validator.validate(
                texto_apoio=question_output.texto_apoio,
                perguntas=question_output.perguntas or [],
            )
            flags.enunciado_validation_passed = v_result.is_valid
            if not v_result.is_valid:
                self.logger.warning(
                    f"⚠️ EnunciadoValidator detectou {len(v_result.reasons)} violação(ões) no enunciado"
                )
                for reason in v_result.reasons[:10]:
                    flags.add_warning(f"EnunciadoValidator: {reason}")
            else:
                self.logger.info("✅ EnunciadoValidator: enunciado limpo (sem spoilers detectados)")

        # Log step
        self.step_debugger.log_step(
            "1_question_crew",
            inputs={"disciplina": self.state.disciplina, "id_materia": self.state.id_materia},
            outputs=question_output,
            metadata={"flags": flags.get_error_summary()}
        )

        return question_output

    @listen(gerar_questao_base)
    def extrair_contexto_para_busca(self, question_output: QuestionCrewOutput):
        """
        Extrai contexto jurídico do texto de apoio para contextualizar buscas.

        FASE CRÍTICA: Garante que a Answer Crew faça buscas
        relacionadas ao tema do texto de apoio, não buscas genéricas.
        """
        flags = self.execution_context.get_flags()

        try:
            # Usar output do state (tipado)
            q_output = self.state.question_output
            texto_apoio = q_output.texto_apoio if q_output else ""
            perguntas = q_output.perguntas if q_output else []

            if not texto_apoio:
                flags.add_warning("Texto de apoio vazio - contexto não extraído")
                contexto_model = ContextoExtraidoModel()
            else:
                # Extrair contexto jurídico
                self.logger.info("Extraindo contexto jurídico do texto de apoio...")
                contexto_dataclass = extrair_contexto_juridico(
                    texto_apoio=texto_apoio,
                    perguntas=perguntas,
                    disciplina=self.state.disciplina
                )

                # Converter dataclass para Pydantic model
                contexto_model = ContextoExtraidoModel(
                    temas_principais=contexto_dataclass.temas_principais,
                    palavras_chave=contexto_dataclass.palavras_chave,
                    institutos_juridicos=contexto_dataclass.institutos_juridicos,
                    entidades_mencionadas=contexto_dataclass.entidades_mencionadas,
                    query_sugerida_rag=contexto_dataclass.query_sugerida_rag,
                    query_sugerida_web=contexto_dataclass.query_sugerida_web,
                    disciplina_atual=self.state.disciplina
                )

                self.logger.info(f"Temas identificados: {contexto_model.temas_principais}")
                self.logger.info(f"Palavras-chave: {contexto_model.palavras_chave}")

            # Configurar contexto para as ferramentas, preservando a âncora
            # selecionada na Question Crew para todas as buscas da Answer Crew.
            contexto_dict = self._montar_contexto_ferramentas(contexto_model)
            set_tool_context(contexto_dict)

            # Salvar no state tipado
            self.state.contexto_extraido = contexto_model

        except Exception as e:
            error_msg = str(e)
            self.logger.warning(f"Erro ao extrair contexto: {error_msg}")
            flags.add_warning(f"Contexto não extraído: {error_msg}")

            # Contexto vazio como fallback
            contexto_model = ContextoExtraidoModel(disciplina_atual=self.state.disciplina)
            set_tool_context(self._montar_contexto_ferramentas(contexto_model))
            self.state.contexto_extraido = contexto_model

        # Log step
        self.step_debugger.log_step(
            "2_context_extraction", 
            inputs={"texto_apoio": self.state.question_output.texto_apoio if self.state.question_output else None}, 
            outputs=contexto_model,
            metadata={"flags": flags.get_error_summary()}
        )

        return contexto_model



    @listen(extrair_contexto_para_busca)
    def gerar_respostas_avaliacao(self, contexto: ContextoExtraidoModel):
        """Executa a Answer Crew para gerar padrões de resposta."""
        flags = self.execution_context.get_flags()
        rag_before_answer = len(get_rag_results())

        try:
            # Executar Answer Crew
            answer_crew = AnswerCrew()

            # Usar métodos do state para obter dicts formatados
            question_output_dict = self.state.get_question_output_dict()
            contexto_dict = self.state.get_contexto_dict()

            crew_inputs = {
                "disciplina": self.state.disciplina,
                "id_materia": self.state.id_materia,
                # Flattened inputs for robust interpolation
                "texto_apoio": question_output_dict.get("texto_apoio", ""),
                "perguntas_formatadas": question_output_dict.get("perguntas_formatadas", ""),
                "temas_principais": contexto_dict.get("temas_principais", ""),
                "palavras_chave": contexto_dict.get("palavras_chave", ""),
                "institutos_juridicos": contexto_dict.get("institutos_juridicos", ""),
                "query_sugerida_rag": contexto_dict.get("query_sugerida_rag", ""),
                "query_sugerida_web": contexto_dict.get("query_sugerida_web", ""),
                # Contexto RAG da etapa anterior (Question Crew)
                "contexto_rag_anterior": self._formatar_contexto_rag_anterior()
            }

            # DEBUG: Log dos dados passados
            self.logger.info("=== DADOS PASSADOS PARA ANSWER CREW ===")
            self.logger.info(f"Disciplina: {self.state.disciplina}")
            self.logger.info(f"Texto de apoio: {question_output_dict.get('texto_apoio', 'N/A')[:100]}...")
            self.logger.info(f"Perguntas formatadas: {question_output_dict.get('perguntas_formatadas', 'N/A')[:100]}...")
            self.logger.info(f"Temas: {contexto_dict.get('temas_principais', 'N/A')}")
            self.logger.info(f"Palavras-chave: {contexto_dict.get('palavras_chave', 'N/A')}")
            self.logger.info(f"Contexto RAG anterior: {'SIM' if crew_inputs['contexto_rag_anterior'] else 'NÃO disponível'}")
            self.logger.info("========================================")

            # Registrar quantidade de RAG results antes da Answer Crew
            rag_before_answer = len(get_rag_results())

            result = answer_crew.crew().kickoff(inputs=crew_inputs)

            # Processar resultado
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
                flags.add_warning("Answer Crew usou fallback - output não estruturado")
                answer_output = self._create_fallback_answer_output()

            # Safety net: check word count even after Pydantic validation passed
            if answer_output and answer_output.padrao_resposta:
                word_count = len(answer_output.padrao_resposta.split())
                if word_count < self._MIN_PADRAO_RESPOSTA_WORDS:
                    self.logger.warning(
                        f"⚠️ padrao_resposta com apenas {word_count} palavras "
                        f"(mínimo: {self._MIN_PADRAO_RESPOSTA_WORDS}). Usando fallback."
                    )
                    flags.add_warning(
                        f"Answer Crew gerou padrao_resposta curto ({word_count} palavras). Fallback utilizado."
                    )
                    answer_output = self._create_fallback_answer_output()

            # Garantia determinística: o padrão de resposta deve trazer a
            # referência escrita do material usado como documento-âncora.
            answer_output = self._garantir_referencia_ancora_no_padrao(answer_output)

        except Exception as e:
            error_msg = str(e)
            error_details = traceback.format_exc()

            self.logger.error(f"Erro na Answer Crew: {error_msg}")
            flags.add_error(
                source=ErrorSource.ANSWER_CREW,
                message=f"Erro ao executar Answer Crew: {error_msg}",
                severity=ErrorSeverity.ERROR,
                details=error_details
            )

            # Usar fallback
            answer_output = self._create_fallback_answer_output()
            answer_output = self._garantir_referencia_ancora_no_padrao(answer_output)

        # Salvar no state tipado
        self.state.answer_output = answer_output
        self.logger.info("Answer Crew concluída")
        
        # Validar se RAG foi usado na Answer Crew
        rag_after_answer = get_rag_results()
        answer_rag_count = len(rag_after_answer) - rag_before_answer
        if answer_rag_count <= 0:
            if self._obter_referencias_documento_ancora():
                self.logger.warning(
                    "⚠️ Answer Crew não fez nova busca RAG, mas recebeu o "
                    "documento-âncora da etapa anterior como contexto obrigatório"
                )
                flags.add_warning(
                    "Answer Crew não realizou nova busca RAG; padrão de resposta "
                    "ancorado no material vetorial da Question Crew"
                )
            else:
                self.logger.warning("⚠️ Answer Crew NÃO usou busca RAG!")
                flags.add_warning(
                    "Answer Crew não realizou busca RAG - padrão de resposta sem base vetorial"
                )
        else:
            self.logger.info(f"✅ Answer Crew usou RAG: {answer_rag_count} nova(s) consulta(s)")
        
        # Log step
        self.step_debugger.log_step(
            "3_answer_crew", 
            inputs=crew_inputs, 
            outputs=answer_output,
            metadata={"flags": flags.get_error_summary()}
        )
        
        return answer_output

    @listen(gerar_respostas_avaliacao)
    def gerar_quesitos_especificos(self, answer_output: AnswerCrewOutput):
        """Gera quesitos específicos via LLM."""
        flags = self.execution_context.get_flags()

        # Extrair perguntas do state tipado
        perguntas = []
        texto_apoio = None

        if self.state.question_output:
            perguntas = self.state.question_output.perguntas or []
            texto_apoio = self.state.question_output.texto_apoio

        if not perguntas or len(perguntas) != 2:
            perguntas = [
                "Discorra sobre os principais aspectos da matéria.",
                "Analise a aplicação prática dos institutos jurídicos."
            ]
            flags.add_warning("Perguntas padrão utilizadas - perguntas originais inválidas")

        try:
            self.logger.info("Gerando quesitos específicos...")
            referencias_ancora = self._obter_referencias_documento_ancora()
            conteudo_ancora = "\n\n".join(
                ref.get("content", "") for ref in referencias_ancora
            )
            documento_ancora = (
                self.state.documento_ancora_referencia
                or self.state.documento_ancora_titulo
                or self.state.documento_ancora_id
                or None
            )
            quesitos_especificos = gerar_quesitos_via_llm(
                perguntas=perguntas,
                disciplina=self.state.disciplina,
                texto_apoio=texto_apoio,
                padrao_resposta=(
                    answer_output.padrao_resposta if answer_output else None
                ),
                documento_ancora=documento_ancora,
                conteudo_ancora=conteudo_ancora or None,
                logger=self.logger
            )
        except Exception as e:
            self.logger.error(f"Erro ao gerar quesitos: {e}")
            flags.add_warning(f"Quesitos específicos não gerados: {str(e)}")
            quesitos_especificos = []

        # Salvar no state tipado
        self.state.quesitos_especificos = quesitos_especificos
        
        # Log step
        self.step_debugger.log_step(
            "4_quesitos_especificos", 
            inputs={"perguntas": perguntas, "texto_apoio": texto_apoio}, 
            outputs=quesitos_especificos,
            metadata={"flags": flags.get_error_summary()}
        )
        
        return quesitos_especificos

    @listen(gerar_quesitos_especificos)
    def formatar_questao_final(self, quesitos_especificos: list):
        """Formata a questão final usando formatação determinística."""
        flags = self.execution_context.get_flags()

        try:
            self.logger.info("Formatando questão final...")
            
            # Coletar referências RAG acumuladas durante a execução
            referencias_rag = self._coletar_referencias_rag()
            self.state.referencias_rag = referencias_rag
            
            questao_final = formatar_questao_juridica_deterministicamente(
                question_output=self.state.question_output,
                answer_output=self.state.answer_output,
                quesitos_especificos=self.state.quesitos_especificos,
                disciplina=self.state.disciplina,
                id_materia=self.state.id_materia,
                referencias_rag=referencias_rag,
            )

            # Adicionar flags de execução ao output final
            if questao_final:
                questao_final.set_execution_flags(flags)
                if self.state.started_at:
                    delta = datetime.now() - self.state.started_at
                    questao_final.tempo_geracao = delta.total_seconds()

                # Validação de qualidade jurídica (não bloqueante)
                self._aplicar_validacoes_qualidade(questao_final, referencias_rag, flags)

        except Exception as e:
            error_msg = str(e)
            error_details = traceback.format_exc()

            self.logger.error(f"Erro na formatação: {error_msg}")
            flags.add_error(
                source=ErrorSource.FORMATTER,
                message=f"Erro ao formatar questão: {error_msg}",
                severity=ErrorSeverity.CRITICAL,
                details=error_details
            )
            questao_final = None

        # Salvar no state tipado
        self.state.formatter_output = questao_final
        self.state.execution_flags = flags.get_error_summary()

        # Limpar contexto das ferramentas e resultados RAG ao final
        clear_tool_context()
        clear_rag_results()

        # Log do status final
        if flags.has_errors:
            self.logger.warning(f"Questão gerada com {len(flags.errors)} erro(s)")
        else:
            self.logger.info("Questão final formatada com sucesso")



        # Log step final
        self.step_debugger.log_step(
            "5_final_output", 
            inputs={"state": "final_state_aggregation"}, 
            outputs=questao_final,
            metadata={"flags": flags.get_error_summary(), "tempo_geracao": questao_final.tempo_geracao if questao_final else None}
        )

        return questao_final

    # ===================================================================================================== #
    #                                         MÉTODOS AUXILIARES                                            #
    # ===================================================================================================== #

    def get_execution_flags(self) -> dict:
        """Retorna as flags de execução atuais."""
        return self.execution_context.get_flags().get_error_summary()

    def _selecionar_documento_ancora(self, rag_results: list, flags) -> None:
        """
        Escolhe o documento-âncora a partir dos resultados RAG da Question Crew.

        Heurística:
        1. Achatar todos os results.
        2. Ordenar por similaridade desc.
        3. Top-1 vira o âncora — salvar titulo_caso e secao_documento no state.
        4. Detectar tipo (jurisprudencia | lei | doutrina) por heurística.

        Atrás da flag USE_DOCUMENT_ANCHOR.
        """
        if not rag_results:
            return

        candidatos: list = []
        for entry in rag_results:
            for result in entry.get("results", []):
                meta = result.get("metadata", {}) or {}
                similaridade = result.get("similarity", 0.0)
                candidatos.append((similaridade, result, meta))

        if not candidatos:
            return

        candidatos.sort(key=lambda x: x[0], reverse=True)
        _sim, top_result, top_meta = candidatos[0]

        titulo = top_meta.get("titulo_caso") or top_meta.get("document_name")
        secao = top_meta.get("secao_documento")
        ancora_id = identificador_ancora(top_meta)
        fonte = top_meta.get("source_file") or top_meta.get("source")
        referencia = top_meta.get("referencia_caso")

        tipo = detectar_tipo_documento(
            titulo_caso=titulo,
            secao_documento=secao,
            content=top_result.get("content", ""),
        )

        self.state.documento_ancora_titulo = titulo
        self.state.documento_ancora_id = ancora_id
        self.state.documento_ancora_secao = secao
        self.state.documento_ancora_fonte = fonte
        self.state.documento_ancora_referencia = referencia
        self.state.tipo_documento_alvo = tipo if tipo != "desconhecido" else None

        self.logger.info(
            f"⚓ Documento-âncora selecionado: '{ancora_id}' | tipo={tipo} | similaridade={_sim:.1%}"
        )
        flags.add_warning(
            f"Documento-âncora ativo: '{ancora_id[:80]}' (tipo={tipo})"
        )

    def _montar_contexto_ferramentas(
        self,
        contexto: Optional[ContextoExtraidoModel] = None,
    ) -> dict:
        """
        Monta o contexto global das ferramentas preservando a disciplina e o
        documento-âncora. Esse contexto é lido pelos wrappers RAG/Web em runtime.
        """
        if contexto:
            contexto_dict = contexto.model_dump()
        else:
            contexto_dict = {}

        contexto_dict["disciplina_atual"] = (
            contexto_dict.get("disciplina_atual") or self.state.disciplina
        )
        contexto_dict.update(
            {
                "documento_ancora_id": self.state.documento_ancora_id or "",
                "documento_ancora_titulo": self.state.documento_ancora_titulo or "",
                "documento_ancora_secao": self.state.documento_ancora_secao or "",
                "documento_ancora_fonte": self.state.documento_ancora_fonte or "",
                "documento_ancora_referencia": self.state.documento_ancora_referencia or "",
                "permitir_complemento_nao_jurisprudencial": (
                    os.getenv("ALLOW_NON_JURISPRUDENTIAL_COMPLEMENT", "false").lower()
                    in ("true", "1", "yes")
                ),
            }
        )
        return contexto_dict

    def _aplicar_validacoes_qualidade(
        self,
        questao_final,
        referencias_rag: ReferenciasRAGCollection,
        flags,
    ) -> None:
        """
        Aplica validações de qualidade jurídica (não bloqueantes) sobre o output final.

        - Citation Validator: detecta possíveis alucinações e mistura de fontes.
        - EnunciadoValidator: já rodou antes; o status fica em flags.enunciado_validation_passed.

        Popula `questao_final.inaceitabilidades` e `questao_final.auditoria_qualidade`.
        """
        colecao = InaceitabilidadeColecao()

        # Refletir resultado do EnunciadoValidator (já rodou em gerar_questao_base)
        if not flags.enunciado_validation_passed:
            colecao.adicionar(
                codigo=InaceitabilidadeCodigo.SPOILER_IN_ENUNCIADO,
                descricao="EnunciadoValidator detectou termos proibidos no enunciado.",
                severidade=Severidade.WARNING,
            )

        # Detectar RAG não utilizado — bloqueante por padrão
        total_consultas = (
            referencias_rag.total_consultas_realizadas if referencias_rag else 0
        )
        if total_consultas == 0:
            colecao.adicionar(
                codigo=InaceitabilidadeCodigo.RAG_NOT_USED,
                descricao=(
                    "Nenhuma chamada RAG foi feita durante a geração. A questão foi "
                    "construída inteiramente a partir do conhecimento pré-treinado "
                    "do LLM — risco crítico de alucinação. Não usar sem revisão."
                ),
                severidade=Severidade.BLOQUEANTE,
            )

        # Citation Validator
        resultado_citacoes = None
        try:
            padrao_resposta = self._montar_texto_auditavel_para_citacoes(questao_final)
            resultado_citacoes, _ = validar_citacoes(
                padrao_resposta=padrao_resposta,
                referencias_rag=referencias_rag,
                colecao_inaceitabilidade=colecao,
                documento_ancora_titulo=self.state.documento_ancora_titulo,
            )
            self.logger.info(
                f"📋 Citation Validator: {resultado_citacoes.verificadas}/{resultado_citacoes.total_citacoes} "
                f"citações verificadas; fontes distintas: {len(resultado_citacoes.fontes_distintas_usadas)}"
            )
            if resultado_citacoes.citacoes_nao_verificadas:
                nao_verificadas = ", ".join(
                    c.texto_original
                    for c in resultado_citacoes.citacoes_nao_verificadas[:5]
                )
                self.logger.warning(
                    "📋 Citation Validator: citações não verificadas no RAG: "
                    f"{nao_verificadas}"
                )
        except Exception as e:
            self.logger.warning(f"Citation Validator falhou: {e}")
            flags.add_warning(f"Citation Validator falhou: {str(e)}")

        # Document Scope Validator
        resultado_escopo = None
        try:
            resultado_escopo = validar_escopo_documental(
                texto_apoio=questao_final.texto_apoio if questao_final else "",
                perguntas=questao_final.perguntas if questao_final else [],
                padrao_resposta=(
                    questao_final.padrao_resposta
                    if questao_final and questao_final.padrao_resposta
                    else ""
                ),
                quesitos_especificos=(
                    questao_final.quesitos_especificos if questao_final else []
                ),
                referencias_rag=referencias_rag,
            )
            if not resultado_escopo.is_valid:
                self.logger.warning(
                    "📌 Document Scope Validator: "
                    f"{resultado_escopo.total_issues} extrapolação(ões) detectada(s)"
                )
                for issue in resultado_escopo.issues[:10]:
                    severidade = (
                        Severidade.BLOQUEANTE
                        if issue.severity == "bloqueante"
                        else Severidade.WARNING
                    )
                    colecao.adicionar(
                        codigo=InaceitabilidadeCodigo.DOCUMENT_SCOPE_EXTRAPOLATION,
                        descricao=(
                            f"{issue.section}: '{issue.label}' não aparece no "
                            "documento-âncora recuperado."
                        ),
                        evidencia=issue.evidence,
                        severidade=severidade,
                    )
        except Exception as e:
            self.logger.warning(f"Document Scope Validator falhou: {e}")
            flags.add_warning(f"Document Scope Validator falhou: {str(e)}")

        # Salvar coleção e auditoria no output final
        questao_final.inaceitabilidades = colecao
        questao_final.auditoria_qualidade = {
            "enunciado_limpo": flags.enunciado_validation_passed,
            "citacoes": resultado_citacoes.como_dict() if resultado_citacoes else None,
            "escopo_documental": (
                resultado_escopo.as_dict() if resultado_escopo else None
            ),
            "inaceitabilidades_resumo": colecao.resumo(),
            "total_referencias_rag": (
                referencias_rag.total_documentos_recuperados if referencias_rag else 0
            ),
            "total_consultas_rag": (
                referencias_rag.total_consultas_realizadas if referencias_rag else 0
            ),
            "documento_ancora": getattr(self.state, "documento_ancora_titulo", None),
            "documento_ancora_id": getattr(self.state, "documento_ancora_id", None),
            "documento_ancora_referencia": getattr(
                self.state, "documento_ancora_referencia", None
            ),
            "documento_ancora_fonte": getattr(
                self.state, "documento_ancora_fonte", None
            ),
            "tipo_documento_alvo": getattr(self.state, "tipo_documento_alvo", None),
        }

        # Computar veredicto agora que tudo está preenchido
        try:
            questao_final.auditoria_qualidade["veredicto"] = questao_final.veredicto
            questao_final.auditoria_qualidade["motivos_veredicto"] = (
                questao_final.motivos_veredicto
            )
        except Exception:
            pass

    def _montar_texto_auditavel_para_citacoes(self, questao_final) -> str:
        """
        Junta todos os campos que podem impor cobrança ao candidato.

        A auditoria de citações precisa olhar perguntas e quesitos, não só o
        padrão de resposta, porque a falha mais grave costuma aparecer nos
        critérios de conceito 3/4.
        """
        if not questao_final:
            return ""

        partes: list[str] = [
            questao_final.texto_apoio or "",
            "\n".join(questao_final.perguntas or []),
            questao_final.padrao_resposta or "",
        ]

        for quesito in questao_final.quesitos_especificos or []:
            if hasattr(quesito, "model_dump"):
                data = quesito.model_dump()
            else:
                data = quesito if isinstance(quesito, dict) else {}

            partes.append(str(data.get("quesito_variavel") or ""))
            criterios = data.get("criterios") or {}
            if hasattr(criterios, "model_dump"):
                criterios = criterios.model_dump()
            if isinstance(criterios, dict):
                partes.extend(str(value or "") for value in criterios.values())

        return "\n\n".join(partes)

    def _executar_question_crew(self, flags) -> Optional[QuestionCrewOutput]:
        """
        Executa a Question Crew e retorna o output validado.

        Returns:
            QuestionCrewOutput validado ou fallback se falhar.
        """
        try:
            question_crew = QuestionCrew()
            crew_inputs = {
                "disciplina": self.state.disciplina,
                "id_materia": self.state.id_materia
            }

            self.logger.info("Executando Question Crew...")
            result = question_crew.crew().kickoff(inputs=crew_inputs)

            question_output = extrair_resultado_crew(
                result,
                QuestionCrewOutput,
                self.logger
            )

            if not question_output or not validar_output_crew(
                question_output,
                ['disciplina', 'texto_apoio', 'perguntas'],
                self.logger
            ):
                self.logger.warning("Usando fallback para Question Crew")
                flags.add_warning("Question Crew usou fallback - output não estruturado")
                return self._create_fallback_question_output()

            return question_output

        except Exception as e:
            error_msg = str(e)
            error_details = traceback.format_exc()

            self.logger.error(f"Erro na Question Crew: {error_msg}")
            flags.add_error(
                source=ErrorSource.QUESTION_CREW,
                message=f"Erro ao executar Question Crew: {error_msg}",
                severity=ErrorSeverity.ERROR,
                details=error_details
            )

            return self._create_fallback_question_output()

    def _coletar_referencias_rag(self) -> ReferenciasRAGCollection:
        """
        Coleta e estrutura todas as referências RAG acumuladas durante a execução.
        
        Lê os resultados brutos do store global de captura RAG e constrói
        uma ReferenciasRAGCollection para auditoria.
        
        Returns:
            ReferenciasRAGCollection com todas as referências capturadas
        """
        rag_data = get_rag_results()
        collection = ReferenciasRAGCollection()
        
        if not rag_data:
            self.logger.info("📚 Nenhuma referência RAG capturada para esta questão")
            return collection
        
        for entry in rag_data:
            query = entry.get("query", "")
            results = entry.get("results", [])
            collection.adicionar_resultados(query, results)
        
        self.logger.info(collection.resumo_auditoria())
        
        return collection

    def _formatar_contexto_rag_anterior(self) -> str:
        """
        Formata os resultados RAG capturados até agora como texto legível
        para passar como contexto ao Answer Crew.

        Se o documento-âncora estiver definido (feature flag USE_DOCUMENT_ANCHOR),
        emite SOMENTE os chunks pertencentes ao mesmo titulo_caso, com cabeçalho
        de instrução de fonte única. Caso contrário, mantém comportamento legado
        (envia todos os resultados).

        Returns:
            String com contexto a ser injetado no prompt do Answer Crew.
        """
        rag_data = get_rag_results()

        if not rag_data:
            return "Nenhuma consulta RAG foi realizada na etapa anterior."

        ancora_id = self.state.documento_ancora_id
        ancora_titulo = self.state.documento_ancora_titulo
        modo_ancora = bool(ancora_id or ancora_titulo)

        if modo_ancora:
            linhas = [
                "═══════════════════════════════════════════════════════════════════",
                "DOCUMENTO-ÂNCORA (FONTE ÚNICA OBRIGATÓRIA)",
                "═══════════════════════════════════════════════════════════════════",
                f"Identificador: {ancora_id or ancora_titulo}",
                f"Título: {ancora_titulo or 'n/d'}",
                f"Referência: {self.state.documento_ancora_referencia or 'n/d'}",
                f"Seção: {self.state.documento_ancora_secao or 'n/d'}",
                f"Fonte: {self.state.documento_ancora_fonte or 'n/d'}",
                f"Tipo: {self.state.tipo_documento_alvo or 'n/d'}",
                "",
                "REGRA: toda a resposta deve estar ancorada NESTE documento.",
                "Use o conteúdo abaixo como material de fundamentação da resposta.",
                "Cite expressamente esta fonte no padrão de resposta.",
                "Não cite teses, dispositivos ou informativos que não estejam aqui.",
                "",
                "─── CONTEÚDO DO DOCUMENTO-ÂNCORA ───",
            ]
        else:
            linhas = [
                "Documentos recuperados pela busca RAG na etapa de geração do texto de apoio:\n"
            ]

        emitido_algum = False

        for entry in rag_data:
            query = entry.get("query", "")
            results = entry.get("results", [])

            chunks_relevantes = []
            for result in results:
                meta = result.get("metadata", {}) or {}
                if modo_ancora:
                    doc_id = identificador_ancora(meta)
                    titulo_chunk = meta.get("titulo_caso") or meta.get("document_name")
                    if doc_id != ancora_id and titulo_chunk != ancora_titulo:
                        continue
                chunks_relevantes.append((result, meta))

            if not chunks_relevantes:
                continue

            if not modo_ancora:
                linhas.append(f"Query: '{query}'")

            for i, (result, metadata) in enumerate(chunks_relevantes, 1):
                doc_name = metadata.get("titulo_caso") or metadata.get("document_name", "Documento")
                source = metadata.get("source_file") or metadata.get("source", "")
                referencia = metadata.get("referencia_caso", "")
                tema = metadata.get("tema", "")
                tipo = metadata.get("tipo", "documento")
                content = result.get("content", "")
                content_preview = content[:1200] + "..." if len(content) > 1200 else content

                if modo_ancora:
                    linhas.append(f"  Trecho {i}:")
                    if referencia:
                        linhas.append(f"  Referência: {referencia}")
                    if doc_name:
                        linhas.append(f"  Documento: {doc_name}")
                    linhas.append(f"  {content_preview}")
                    if source:
                        linhas.append(f"  Fonte: {source}")
                    linhas.append("")
                else:
                    linhas.append(f"  {i}. [{tipo.upper()}] {doc_name}")
                    if referencia:
                        linhas.append(f"     Referência: {referencia}")
                    if tema:
                        linhas.append(f"     Tema: {tema}")
                    if source:
                        linhas.append(f"     Fonte: {source}")
                    linhas.append(f"     Conteúdo: {content_preview}")
                emitido_algum = True

            if not modo_ancora:
                linhas.append("")

        if modo_ancora and not emitido_algum:
            linhas.append("(Nenhum trecho do documento-âncora foi recuperado nas consultas registradas.)")

        return "\n".join(linhas)

    def _obter_referencias_documento_ancora(self) -> list[dict]:
        """Retorna chunks RAG capturados que pertencem ao documento-âncora."""
        ancora_id = self.state.documento_ancora_id
        ancora_titulo = self.state.documento_ancora_titulo
        if not (ancora_id or ancora_titulo):
            return []

        referencias = []
        for entry in get_rag_results():
            for result in entry.get("results", []):
                meta = result.get("metadata", {}) or {}
                doc_id = identificador_ancora(meta)
                titulo = meta.get("titulo_caso") or meta.get("document_name")
                if doc_id == ancora_id or titulo == ancora_titulo:
                    referencias.append(
                        {
                            "query": entry.get("query", ""),
                            "content": result.get("content", ""),
                            "metadata": meta,
                        }
                    )
        return referencias

    def _formatar_referencia_ancora_para_resposta(self) -> str:
        """Monta bloco determinístico de fonte principal para o padrão de resposta."""
        if not (self.state.documento_ancora_id or self.state.documento_ancora_titulo):
            return ""

        titulo = self.state.documento_ancora_titulo or self.state.documento_ancora_id
        referencia = self.state.documento_ancora_referencia
        secao = self.state.documento_ancora_secao
        fonte = self.state.documento_ancora_fonte

        partes = [f"Fonte principal: {titulo}"]
        if referencia:
            partes.append(f"Referência oficial: {referencia}")
        if secao:
            partes.append(f"Seção: {secao}")
        if fonte:
            partes.append(f"Origem: {fonte}")

        refs_ancora = self._obter_referencias_documento_ancora()
        trecho = ""
        if refs_ancora:
            conteudo = refs_ancora[0].get("content", "").strip()
            if conteudo:
                trecho = conteudo[:600] + ("..." if len(conteudo) > 600 else "")

        linhas = [
            "FONTE PRINCIPAL DE FUNDAMENTAÇÃO:",
            "; ".join(partes) + ".",
        ]
        if trecho:
            linhas.append(f"Trecho-base da fonte: [...] {trecho} [...]")

        return "\n".join(linhas)

    def _garantir_referencia_ancora_no_padrao(
        self,
        answer_output: Optional[AnswerCrewOutput],
    ) -> Optional[AnswerCrewOutput]:
        """
        Garante que o padrão de resposta contenha a referência escrita do
        documento-âncora. Se a crew já citou a fonte, não altera o texto.
        """
        if not answer_output or not answer_output.padrao_resposta:
            return answer_output

        bloco = self._formatar_referencia_ancora_para_resposta()
        if not bloco:
            return answer_output

        padrao = answer_output.padrao_resposta
        referencias_candidatas = [
            self.state.documento_ancora_titulo,
            self.state.documento_ancora_referencia,
            self.state.documento_ancora_fonte,
        ]
        ja_citado = any(
            ref and ref.strip().lower() in padrao.lower()
            for ref in referencias_candidatas
        )
        if ja_citado:
            return answer_output

        answer_output.padrao_resposta = f"{padrao.rstrip()}\n\n{bloco}"
        return answer_output



    def _create_fallback_question_output(self) -> QuestionCrewOutput:
        """Cria output de fallback para Question Crew.

        Uses model_construct() to skip Pydantic validation since fallback
        content is intentionally minimal and already flagged as degraded.
        """
        return QuestionCrewOutput.model_construct(
            id_materia=self.state.id_materia or "MAT001",
            disciplina=self.state.disciplina or "Direito Civil",
            texto_apoio=f"Situação hipotética para avaliação oral em {self.state.disciplina}.",
            tipo_texto_apoio="situação hipotética",
            perguntas=[
                f"Discorra sobre os principais aspectos de {self.state.disciplina}.",
                f"Analise a aplicação prática dos institutos de {self.state.disciplina}."
            ]
        )

    def _create_fallback_answer_output(self) -> AnswerCrewOutput:
        """Cria output de fallback para Answer Crew.

        Uses model_construct() to skip Pydantic validation since fallback
        content is intentionally minimal and already flagged as degraded.
        """
        padrao = self._gerar_padrao_disciplina(self.state.disciplina)

        # Se temos perguntas, tentar personalizar
        if self.state.question_output and self.state.question_output.perguntas:
            padrao = self._gerar_padrao_personalizado(
                self.state.disciplina,
                self.state.question_output.perguntas
            )

        return AnswerCrewOutput.model_construct(padrao_resposta=padrao)

    def _gerar_padrao_personalizado(self, disciplina: str, perguntas: list) -> str:
        """Gera padrão de resposta personalizado baseado nas perguntas."""
        elementos_esperados = []

        for pergunta in perguntas:
            pergunta_lower = pergunta.lower()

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

        if not elementos_esperados:
            return self._gerar_padrao_disciplina(disciplina)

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
