import os
import traceback
from datetime import datetime
from typing import Any

# Imports de terceiros
from crewai.flow.flow import Flow, listen, start

# Imports locais
from ..config import MATERIAS, MATERIAS_OPCOES
from ..context_preparer import GenerationContextPreparer
from ..context_store import context_store
from ..crews.answer_crew.answer_crew import AnswerCrew
from ..crews.question_crew.question_crew import QuestionCrew
from ..formatador_deterministico import formatar_questao_juridica_deterministicamente
from ..gerador_quesitos_llm import gerar_quesitos_via_llm
from ..log_utils.flow_logger import FlowLogger, global_logger
from ..log_utils.research_logger import ResearchLog
from ..models.crew_outputs import (
    EXPECTED_QUESTION_COUNT,
    AnswerCrewOutput,
    QuestionCrewOutput,
    answer_pattern_issues,
    support_text_issues,
)
from ..models.error_flags import ErrorSeverity, ErrorSource, FlowExecutionContext
from ..models.flow_state import ContextoExtraidoModel, QuestaoFlowState
from ..models.inaceitabilidade import (
    InaceitabilidadeCodigo,
    InaceitabilidadeColecao,
    Severidade,
)
from ..models.rag_references import ReferenciasRAGCollection
from ..observability import ExecutionTrace
from ..tools import (
    clear_rag_results,
    clear_tool_context,
    get_rag_results,
    get_web_results,
    set_tool_context,
)
from ..tools.legal_sources_tools import (
    clear_fontes_juridicas,
    definir_log_de_pesquisa,
    formatar_julgados,
    get_jurisprudencia_capturada,
    get_legislacao_capturada,
    verificar_citacoes_do_texto,
)
from ..utils.citation_validator import validar_citacoes
from ..utils.context_extractor import (
    extrair_contexto_juridico,
)
from ..utils.crew_utils import validar_output_crew
from ..utils.document_classifier import (
    detectar_tipo_documento,
    identificador_ancora,
)
from ..utils.document_scope_validator import validar_escopo_documental
from ..utils.enunciado_validator import EnunciadoValidator
from ..utils.step_debugger import StepDebugger
from ..validation import avaliar_gates, avaliar_questao, resumo_gates
from ..validation.base import ContextoAvaliacao
from .exceptions import EssentialStepFailedError
from .retry import executar_com_retry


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

    def __init__(self, logger: FlowLogger | None = None):
        super().__init__()
        self.logger = logger or global_logger

        # Resetar contexto de execução para nova execução
        FlowExecutionContext.reset()
        self.execution_context = FlowExecutionContext.get_instance()

        # Debugger para salvar inputs/outputs
        self.step_debugger = StepDebugger()

        # Rastro correlacionado da execução: liga request, questão, bundle e
        # versão do score num registro só.
        self.trace = ExecutionTrace()

        # Log da pesquisa, correlacionado ao trace pelo mesmo request_id: a
        # pré-busca determinística e as tools chamadas pelo agente caem na
        # mesma trilha, que é o que permite auditar uma execução inteira.
        self.research_log = ResearchLog(request_id=self.trace.request_id)
        definir_log_de_pesquisa(self.research_log)

        # Limpar contexto das ferramentas e resultados RAG anteriores
        clear_tool_context()
        clear_rag_results()
        clear_fontes_juridicas()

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

    # Minimum word count for texto_apoio: below it, the Question Crew runs once
    # more. The result never blocks generation.
    _MIN_TEXTO_APOIO_WORDS = 150

    @listen(inicializar_fluxo)
    def pesquisar_e_verificar_fontes(self, disciplina: str) -> str:
        """
        Pesquisa fontes oficiais e congela o `EvidenceBundle` antes da geração.

        Ligado por padrão; `USE_EVIDENCE_PIPELINE=false` desliga para rollback.

        Passou a ser o default quando as fontes ficaram utilizáveis: o Senado
        entrega vigência de norma e a jurisprudencias.ai indexa 16 tribunais
        por texto livre. As ferramentas do agente dependem deste passo para ter
        âncora, e mantê-lo desligado era o motivo de as buscas em fonte oficial
        não aparecerem em log nenhum — elas simplesmente não ocorriam.

        A query de jurisprudência é formulada pelo agente (ele conhece o
        recorte pedido); a decisão de buscar é do fluxo. O que volta fica no
        estado até o fim da geração.

        Falha de pesquisa **não** interrompe: sem bundle, a geração segue pelo
        caminho atual, com a busca vetorial. O que não pode acontecer é a falha
        virar silêncio, então ela fica registrada nas flags.
        """
        if not self._evidence_pipeline_habilitado():
            self.logger.info("⏭️  Pesquisa em fontes oficiais desligada (USE_EVIDENCE_PIPELINE)")
            return disciplina

        flags = self.execution_context.get_flags()
        try:
            with self.trace.etapa("preparacao_contexto"):
                generation_context = self._obter_contexto_de_geracao(disciplina, flags)
        except Exception as e:  # noqa: BLE001 - pesquisa sem contexto não impede a geração
            self.logger.warning(f"⚠️ Preparação de contexto falhou; geração segue sem ela: {e}")
            flags.add_error(
                source=ErrorSource.CONTEXT_PREPARATION,
                message="Preparação de contexto falhou; geração seguiu sem material preparado",
                severity=ErrorSeverity.ERROR,
                details=f"{type(e).__name__}: {e}",
            )
            return disciplina

        self.state.generation_context = generation_context
        self.state.context_id = generation_context.context_id
        self.state.consulta_jurisprudencia = generation_context.research_query
        self.logger.info("\n" + generation_context.manifest)

        # Contexto sem lastro suficiente não bloqueia mais a geração. Com o
        # contexto destravado, as crews recebem as ferramentas de pesquisa e o
        # material que houver (bundle parcial ou nenhum); a falta de lastro fica
        # registrada e pesa no veredicto da questão, em vez de impedir que ela
        # exista.
        if not generation_context.readiness.ready or generation_context.bundle is None:
            motivos = "; ".join(generation_context.readiness.reasons) or "sem motivo registrado"
            self.logger.warning(f"⚠️ Contexto sem lastro suficiente; geração segue: {motivos}")
            flags.add_error(
                source=ErrorSource.CONTEXT_PREPARATION,
                message="Contexto sem lastro suficiente; geração seguiu sem bloqueio",
                severity=ErrorSeverity.ERROR,
                details=motivos,
            )

        if any(
            result.tool == "supabase_rag" and result.accepted_count > 0
            for result in generation_context.tool_results
        ):
            flags.used_rag_sources = True
        rag_preparation = next(
            (result for result in generation_context.tool_results if result.tool == "supabase_rag"),
            None,
        )
        if rag_preparation is not None:
            flags.rag_tool_invoked = True
            if rag_preparation.status == "failed":
                flags.rag_tool_success = False

        for result in generation_context.tool_results:
            if result.error:
                self.trace.fontes_com_falha[result.tool] = result.error
                flags.add_warning(f"Fonte '{result.tool}' indisponível: {result.error}")

        bundle = generation_context.bundle
        if bundle is None:
            return disciplina

        self.state.evidence_bundle = bundle
        self.trace.bundle_id = bundle.bundle_id
        self.state.jurisprudencia_recuperada = [
            item for item in bundle.items if item.source_type == "judgment"
        ]

        self.logger.info(bundle.resumo_auditoria())
        anchor = bundle.anchor
        self.state.documento_ancora_titulo = anchor.title or anchor.evidence_id
        self.state.documento_ancora_id = anchor.evidence_id
        self.state.documento_ancora_fonte = anchor.official_url
        self.state.documento_ancora_referencia = anchor.process_number
        self.state.tipo_documento_alvo = (
            "jurisprudencia" if anchor.source_type == "judgment" else anchor.source_type
        )

        return disciplina

    def _obter_contexto_de_geracao(self, disciplina: str, flags):
        """
        Reusa o contexto informado pelo chamador ou prepara um novo.

        Contexto informado que não existe mais, ou que é de outra disciplina, não
        aborta a geração: vira aviso, e um contexto novo é preparado para a
        disciplina pedida.
        """
        existing_context_id = (
            self.state.context_id if isinstance(self.state.context_id, str) else ""
        )
        if existing_context_id:
            generation_context = context_store.get(existing_context_id)
            if generation_context is None:
                flags.add_warning(
                    f"context_id '{existing_context_id}' não encontrado; preparando contexto novo"
                )
            elif generation_context.discipline != disciplina:
                flags.add_warning(
                    f"context_id '{existing_context_id}' é de '{generation_context.discipline}', "
                    f"não de '{disciplina}'; preparando contexto novo"
                )
            else:
                return generation_context

        query = self.state.tema.strip() or self._formular_consulta_jurisprudencia(disciplina)
        self.state.consulta_jurisprudencia = query
        return GenerationContextPreparer().prepare(
            disciplina,
            theme=self.state.tema,
            research_query=query,
            request_id=self.trace.request_id,
            research_log=self.research_log,
        )

    @listen(pesquisar_e_verificar_fontes)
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

        self._normalizar_question_output(question_output, flags)

        # Salvar no state tipado
        self.state.question_output = question_output
        self.logger.info("Question Crew concluída")

        # Validar se RAG foi usado na Question Crew
        rag_results_after_question = get_rag_results()
        if not rag_results_after_question:
            if self.state.generation_context and self.state.generation_context.readiness.ready:
                self.logger.info(
                    "Question Crew usou o GenerationContext preparado; nova busca RAG dispensada"
                )
            else:
                self.logger.warning(
                    "⚠️ Question Crew NÃO usou busca RAG! Isto será registrado nas flags."
                )
                flags.add_warning(
                    "Question Crew não realizou busca RAG - texto de apoio sem base vetorial"
                )
        else:
            total_docs = sum(len(r.get("results", [])) for r in rag_results_after_question)
            self.logger.info(
                f"✅ Question Crew usou RAG: {len(rag_results_after_question)} consulta(s), {total_docs} documento(s)"
            )

        # Seleção do documento-âncora (estratégia da fonte única).
        # Ativada por padrão. Setar USE_DOCUMENT_ANCHOR=false para desligar
        # em testes A/B ou em rollback de emergência.
        if self.state.evidence_bundle is None and os.getenv(
            "USE_DOCUMENT_ANCHOR", "true"
        ).lower() in ("true", "1", "yes"):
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
            metadata={"flags": flags.get_error_summary()},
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
                    texto_apoio=texto_apoio, perguntas=perguntas, disciplina=self.state.disciplina
                )

                # Converter dataclass para Pydantic model
                contexto_model = ContextoExtraidoModel(
                    temas_principais=contexto_dataclass.temas_principais,
                    palavras_chave=contexto_dataclass.palavras_chave,
                    institutos_juridicos=contexto_dataclass.institutos_juridicos,
                    entidades_mencionadas=contexto_dataclass.entidades_mencionadas,
                    query_sugerida_rag=contexto_dataclass.query_sugerida_rag,
                    query_sugerida_web=contexto_dataclass.query_sugerida_web,
                    disciplina_atual=self.state.disciplina,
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
            inputs={
                "texto_apoio": self.state.question_output.texto_apoio
                if self.state.question_output
                else None
            },
            outputs=contexto_model,
            metadata={"flags": flags.get_error_summary()},
        )

        return contexto_model

    @listen(extrair_contexto_para_busca)
    def gerar_respostas_avaliacao(self, contexto: ContextoExtraidoModel):
        """Executa a Answer Crew para gerar padrões de resposta."""
        flags = self.execution_context.get_flags()
        rag_before_answer = len(get_rag_results())

        try:
            # Executar Answer Crew
            context_locked = bool(
                self.state.generation_context and self.state.generation_context.readiness.ready
            )
            answer_crew = AnswerCrew(enable_tools=not context_locked)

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
                "contexto_rag_anterior": self._formatar_contexto_rag_anterior(),
                "research_policy": self._research_policy(context_locked),
                # O mesmo julgado que ancorou a questão, para que pergunta e
                # resposta citem a mesma decisão.
                "material_ancora": self._material_ancora(),
                # Os prompts da develop leem o mesmo material por este nome.
                "jurisprudencia_recuperada": self._material_ancora(),
            }

            # DEBUG: Log dos dados passados
            self.logger.info("=== DADOS PASSADOS PARA ANSWER CREW ===")
            self.logger.info(f"Disciplina: {self.state.disciplina}")
            self.logger.info(
                f"Texto de apoio: {question_output_dict.get('texto_apoio', 'N/A')[:100]}..."
            )
            self.logger.info(
                f"Perguntas formatadas: {question_output_dict.get('perguntas_formatadas', 'N/A')[:100]}..."
            )
            self.logger.info(f"Temas: {contexto_dict.get('temas_principais', 'N/A')}")
            self.logger.info(f"Palavras-chave: {contexto_dict.get('palavras_chave', 'N/A')}")
            self.logger.info(
                f"Contexto RAG anterior: {'SIM' if crew_inputs['contexto_rag_anterior'] else 'NÃO disponível'}"
            )
            self.logger.info("========================================")

            # Registrar quantidade de RAG results antes da Answer Crew
            rag_before_answer = len(get_rag_results())

            # Output fora do formato é repetível: variação de amostragem do
            # modelo, não erro de contrato. Vira erro de etapa essencial só
            # depois de esgotadas as tentativas.
            def _tentativa_answer() -> AnswerCrewOutput:
                saida = answer_crew.executar(crew_inputs)
                if not saida or not validar_output_crew(saida, ["padrao_resposta"], self.logger):
                    raise RuntimeError("output não estruturado ou padrão de resposta ausente")
                return saida

            answer_output = executar_com_retry(
                "Answer Crew",
                _tentativa_answer,
                ao_repetir=self._registrar_repeticao("Answer Crew", flags),
            )

            # Padrão de resposta curto ou fora do formato não aborta mais: fica
            # registrado e a questão sai marcada para revisão.
            for issue in answer_pattern_issues(answer_output.padrao_resposta):
                self.logger.warning(f"⚠️ Answer Crew: {issue}")
                flags.add_warning(f"Answer Crew: {issue}")

            # Garantia determinística: o padrão de resposta deve trazer a
            # referência escrita do material usado como documento-âncora.
            answer_output = self._garantir_referencia_ancora_no_padrao(answer_output)

        except EssentialStepFailedError:
            raise

        except Exception as e:
            error_msg = str(e)
            error_details = traceback.format_exc()

            self.logger.error(f"Erro na Answer Crew: {error_msg}")
            flags.add_error(
                source=ErrorSource.ANSWER_CREW,
                message=f"Erro ao executar Answer Crew: {error_msg}",
                severity=ErrorSeverity.CRITICAL,
                details=error_details,
            )

            raise EssentialStepFailedError("Answer Crew", error_msg) from e

        # Salvar no state tipado
        self.state.answer_output = answer_output
        self.logger.info("Answer Crew concluída")

        # Validar se RAG foi usado na Answer Crew
        rag_after_answer = get_rag_results()
        answer_rag_count = len(rag_after_answer) - rag_before_answer
        if answer_rag_count <= 0:
            if self.state.generation_context and self.state.generation_context.readiness.ready:
                self.logger.info(
                    "Answer Crew usou o GenerationContext preparado; nova busca RAG dispensada"
                )
            elif self._obter_referencias_documento_ancora():
                self.logger.info(
                    "Answer Crew recebeu o documento-âncora da etapa anterior; "
                    "nova busca RAG dispensada"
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
            metadata={"flags": flags.get_error_summary()},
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

        # Com uma pergunta só, o gerador de quesitos completa o par; as perguntas
        # padrão entram apenas quando não há pergunta nenhuma.
        if not perguntas:
            perguntas = [
                "Discorra sobre os principais aspectos da matéria.",
                "Analise a aplicação prática dos institutos jurídicos.",
            ]
            flags.add_warning("Perguntas padrão utilizadas - perguntas originais inválidas")

        try:
            self.logger.info("Gerando quesitos específicos...")
            referencias_ancora = self._obter_referencias_documento_ancora()
            conteudo_ancora = "\n\n".join(ref.get("content", "") for ref in referencias_ancora)
            documento_ancora = (
                self.state.documento_ancora_referencia
                or self.state.documento_ancora_titulo
                or self.state.documento_ancora_id
                or None
            )
            quesitos_especificos = executar_com_retry(
                "Quesitos",
                lambda: gerar_quesitos_via_llm(
                    perguntas=perguntas,
                    disciplina=self.state.disciplina,
                    texto_apoio=texto_apoio,
                    padrao_resposta=(answer_output.padrao_resposta if answer_output else None),
                    documento_ancora=documento_ancora,
                    conteudo_ancora=conteudo_ancora or None,
                    logger=self.logger,
                ),
                ao_repetir=self._registrar_repeticao("Quesitos", flags),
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
            metadata={"flags": flags.get_error_summary()},
        )

        return quesitos_especificos

    @listen(gerar_quesitos_especificos)
    def executar_quality_scoring(self, quesitos_especificos: list):
        """
        Pontua a questão e roda os gates de publicação.

        Roda antes da formatação porque tudo de que precisa já está no state, e
        porque o relatório precisa existir para ser projetado em
        `auditoria_qualidade`.

        Em `shadow` (padrão), o resultado é **registrado e não decide nada**: o
        veredicto que vale continua sendo o das inaceitabilidades. É o que
        permite comparar o score novo com o julgamento atual antes de confiar
        nele. Ver ADR-4.

        Falha de scoring não derruba a geração: sem relatório, a questão segue
        com o veredicto de sempre.
        """
        flags = self.execution_context.get_flags()

        # Antes do interruptor do scoring, e não depois: conferir a vigência da
        # lei citada e registrar as fontes usadas é obrigação da geração, não
        # do score. Desligar o scoring não pode desligar a verificação — o
        # `formatar_questao_final` conta com ela para validar as citações.
        try:
            self._recolher_fontes_juridicas()
        except Exception as e:  # noqa: BLE001 - verificação não derruba a geração
            self.logger.warning(f"Recolha de fontes jurídicas falhou: {e}")
            flags.add_warning(f"Recolha de fontes jurídicas falhou: {e}")

        if not self._scoring_habilitado():
            return quesitos_especificos

        try:
            referencias_rag = self._coletar_referencias_rag()
            contexto = ContextoAvaliacao.de_crew_outputs(
                self.state.question_output,
                self.state.answer_output,
                quesitos_especificos=self.state.quesitos_especificos,
                referencias_rag=referencias_rag,
                evidence_bundle=self.state.evidence_bundle,
                documento_ancora_titulo=self.state.documento_ancora_titulo,
                resultados_web=[
                    resultado
                    for entrada in get_web_results()
                    for resultado in entrada.get("results", [])
                ],
                legislacao_consultada=self.state.legislacao_consultada,
                jurisprudencia_recuperada=self.state.jurisprudencia_recuperada,
            )

            gates = avaliar_gates(contexto)
            relatorio = avaliar_questao(contexto, gates=gates, usar_embedding=False)
            self.state.quality_report = relatorio

            resumo = resumo_gates(gates)
            self.trace.registrar_relatorio(relatorio)
            self.trace.consultas_rag = referencias_rag.total_consultas_realizadas
            self.trace.documentos_rag = referencias_rag.total_documentos_recuperados
            self.trace.consultas_web = len(get_web_results())

            self.logger.info(
                f"📊 Score {relatorio.quality_score}/100 ({relatorio.verdict}) | "
                f"confiança {relatorio.confidence_score:.0%} | "
                f"gates {resumo['aprovados']}/{resumo['total']}"
            )
            if resumo["ids_bloqueantes"]:
                self.logger.warning(
                    f"🚫 Gates bloqueantes reprovados: {', '.join(resumo['ids_bloqueantes'])}"
                )

        except Exception as e:
            self.logger.warning(f"Quality scoring falhou: {e}")
            flags.add_warning(f"Quality scoring falhou: {str(e)}")

        self.step_debugger.log_step(
            "5_quality_scoring",
            inputs={"disciplina": self.state.disciplina},
            outputs=(
                self.state.quality_report.model_dump(mode="json")
                if self.state.quality_report
                else None
            ),
            metadata={"flags": flags.get_error_summary()},
        )

        return quesitos_especificos

    @listen(executar_quality_scoring)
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
                details=error_details,
            )
            questao_final = None

        # Salvar no state tipado
        self.state.formatter_output = questao_final
        self.state.execution_flags = flags.get_error_summary()

        # Limpar contexto das ferramentas e resultados RAG ao final
        clear_tool_context()
        clear_rag_results()

        # Fechar o rastro: o veredicto vigente só existe depois da auditoria.
        if questao_final is not None:
            self.trace.question_id = questao_final.id_questao
            self.trace.disciplina = questao_final.disciplina
            self.trace.veredicto = questao_final.veredicto
            if self.state.evidence_bundle is not None:
                self.trace.bundle_id = self.state.evidence_bundle.bundle_id

        # A trilha da pesquisa entra no trace: no console ela saiu em árvore,
        # aqui fica em JSON, para auditar depois qual fonte respondeu o quê.
        self.trace.pesquisa = self.research_log.para_dict()

        self.logger.info(self.trace.resumo())
        if divergencia := self.trace.divergencia_de_veredicto():
            # Enquanto o score roda em shadow, a discordância é o dado que a
            # calibração precisa — não um erro a corrigir.
            self.logger.info(f"⚖️ Divergência para calibração: {divergencia}")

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
            metadata={
                "flags": flags.get_error_summary(),
                "tempo_geracao": questao_final.tempo_geracao if questao_final else None,
            },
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
        referencia = top_meta.get("referencia") or top_meta.get("referencia_caso")

        tipo = detectar_tipo_documento(
            titulo_caso=titulo,
            secao_documento=secao,
            content=top_result.get("content", ""),
            tipo_metadata=top_meta.get("tipo"),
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
        flags.add_warning(f"Documento-âncora ativo: '{ancora_id[:80]}' (tipo={tipo})")

    def _montar_contexto_ferramentas(
        self,
        contexto: ContextoExtraidoModel | None = None,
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
        total_consultas = referencias_rag.total_consultas_realizadas if referencias_rag else 0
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
                legislacao_verificada=self.state.legislacao_consultada,
                jurisprudencia_verificada=self.state.jurisprudencia_recuperada,
                documento_ancora_e_jurisprudencia=bool(
                    self.state.evidence_bundle is None
                    or self.state.evidence_bundle.anchor.e_julgado
                ),
            )
            self.logger.info(
                f"📋 Citation Validator: {resultado_citacoes.verificadas}/{resultado_citacoes.total_citacoes} "
                f"citações verificadas; fontes distintas: {len(resultado_citacoes.fontes_distintas_usadas)}"
            )
            if resultado_citacoes.citacoes_nao_verificadas:
                nao_verificadas = ", ".join(
                    c.texto_original for c in resultado_citacoes.citacoes_nao_verificadas[:5]
                )
                self.logger.warning(
                    f"📋 Citation Validator: citações não verificadas no RAG: {nao_verificadas}"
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
                quesitos_especificos=(questao_final.quesitos_especificos if questao_final else []),
                referencias_rag=referencias_rag,
                jurisprudencia=self.state.jurisprudencia_recuperada,
                legislacao=self.state.legislacao_consultada,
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
            "escopo_documental": (resultado_escopo.as_dict() if resultado_escopo else None),
            "inaceitabilidades_resumo": colecao.resumo(),
            "total_referencias_rag": (
                referencias_rag.total_documentos_recuperados if referencias_rag else 0
            ),
            "total_consultas_rag": (
                referencias_rag.total_consultas_realizadas if referencias_rag else 0
            ),
            "documento_ancora": getattr(self.state, "documento_ancora_titulo", None),
            "documento_ancora_id": getattr(self.state, "documento_ancora_id", None),
            "documento_ancora_referencia": getattr(self.state, "documento_ancora_referencia", None),
            "documento_ancora_fonte": getattr(self.state, "documento_ancora_fonte", None),
            "tipo_documento_alvo": getattr(self.state, "tipo_documento_alvo", None),
            "fontes_web": self._resumir_fontes_web(),
            "fontes_juridicas": self._resumir_fontes_juridicas(),
            "generation_context": (
                self.state.generation_context.summary()
                if self.state.generation_context is not None
                else None
            ),
            "quality_report": self._projetar_quality_report(),
        }

        # Computar veredicto agora que tudo está preenchido
        try:
            questao_final.auditoria_qualidade["veredicto"] = questao_final.veredicto
            questao_final.auditoria_qualidade["motivos_veredicto"] = questao_final.motivos_veredicto
            if questao_final.execution_flags is not None:
                questao_final.execution_flags["quality_audit"] = {
                    "veredicto": questao_final.veredicto,
                    "total_findings": colecao.total,
                    "blocking_findings": colecao.resumo().get("bloqueantes", 0),
                    "warnings": colecao.resumo().get("warnings", 0),
                    "scope_issues": (
                        resultado_escopo.total_issues if resultado_escopo is not None else 0
                    ),
                    "unverified_citations": (
                        resultado_citacoes.nao_verificadas if resultado_citacoes is not None else 0
                    ),
                }
        except Exception:
            pass

    @staticmethod
    def _evidence_pipeline_habilitado() -> bool:
        """Pesquisa em fontes oficiais antes da geração. Ligada por padrão."""
        return os.getenv("USE_EVIDENCE_PIPELINE", "true").lower() in ("true", "1", "yes")

    def _texto_gerado(self) -> str:
        """
        Tudo o que a geração produziu e que um leitor veria.

        É a superfície onde uma citação legal pode aparecer — e, portanto, a
        superfície que precisa ser varrida atrás de norma a conferir.
        """
        partes: list[str] = []
        if self.state.question_output is not None:
            partes.append(getattr(self.state.question_output, "texto_apoio", "") or "")
            partes.extend(getattr(self.state.question_output, "perguntas", []) or [])
        if self.state.answer_output is not None:
            partes.append(getattr(self.state.answer_output, "padrao_resposta", "") or "")
        for quesito in self.state.quesitos_especificos or []:
            partes.append(str(getattr(quesito, "pergunta", "") or ""))
        return "\n".join(p for p in partes if p)

    def _resumir_fontes_juridicas(self) -> dict:
        """
        Projeta jurisprudência e legislação no JSON de auditoria.

        Guarda a identificação verificável de cada julgado — processo, órgão,
        relator, URL — e não o texto: o inteiro teor já está no bundle, e
        duplicá-lo aqui inflaria o output sem acrescentar rastreabilidade.
        """
        return {
            "consulta_jurisprudencia": self.state.consulta_jurisprudencia,
            "jurisprudencia": [
                {
                    "id": getattr(item, "evidence_id", None),
                    "titulo": getattr(item, "title", None),
                    "tribunal": getattr(item, "tribunal", None),
                    "orgao": getattr(item, "judging_body", None),
                    "relator": getattr(item, "rapporteur", None),
                    "processo": getattr(item, "process_number", None),
                    "url": getattr(item, "official_url", None),
                    "palavras": getattr(item, "palavras", 0),
                    "aderencia_materia_tema": dict(
                        (getattr(item, "metadata", {}) or {}).get("subject_coherence") or {}
                    ),
                }
                for item in self.state.jurisprudencia_recuperada
            ],
            "legislacao": [
                {
                    "norma": d.get("norma"),
                    "artigo": d.get("artigo"),
                    "situacao": d.get("situacao"),
                    "revogado": bool(d.get("revogado")),
                    "urn": d.get("urn"),
                    "url_texto": d.get("url_texto"),
                    "texto_obtido": bool(d.get("texto")),
                }
                for d in self.state.legislacao_consultada
            ],
            "dispositivos_revogados": self.state.dispositivos_revogados,
        }

    # Aviso entregue às crews quando a pesquisa em fonte oficial não produziu
    # âncora. Precisa ser instrução, não string vazia: vazio é lido pelo modelo
    # como licença para completar de memória.
    _SEM_ANCORA_OFICIAL = (
        "⚠️ NENHUM MATERIAL OFICIAL FOI RECUPERADO NESTA EXECUÇÃO.\n"
        "Use a base vetorial para escolher o tema e ancorar a questão, como de praxe.\n"
        "NÃO cite acórdão, súmula ou informativo que não apareça no material recuperado — "
        "não invente número de processo."
    )

    # Teto de palavras do inteiro teor da âncora dentro do prompt.
    #
    # O texto completo continua no bundle, que é o que os validadores conferem;
    # aqui o que importa é o recorte que o agente precisa ler para identificar a
    # controvérsia. O acórdão do STJ que ancorou a validação tem 2.102 palavras,
    # e o laço do agente reenvia o prompt inteiro a cada volta: a geração passou
    # de 48 s para 291 s. Mil palavras cobrem ementa e fundamentação sem pagar
    # o inteiro teor cinco vezes.
    _MAX_PALAVRAS_ANCORA = 1000

    def _material_ancora(self) -> str:
        """
        O documento-âncora, renderizado para entrar no prompt das crews.

        Esta é a peça que liga a pesquisa à questão. A âncora já era escolhida
        antes da geração — `pesquisar_e_verificar_fontes` congela o bundle e
        preenche `documento_ancora_*` —, mas o material nunca chegava ao agente:
        a crew recebia só a disciplina e escolhia o tema por conta própria, na
        base vetorial.

        O efeito, medido em duas execuções reais de 10/08/2026, era a pesquisa
        oficial trazer acórdão sobre um assunto e a questão sair sobre outro.
        Numa delas a consulta foi sobre coisa julgada e a questão versou sobre
        proteção animal; `fontes_jurisprudenciais_usadas` voltou vazio nas duas.

        Reusa `formatar_julgados`, a mesma renderização que as ferramentas
        entregam ao agente — identificação verificável em primeiro plano e
        instrução de escopo explícita.
        """
        generation_context = getattr(self.state, "generation_context", None)
        if generation_context and generation_context.readiness.ready:
            return generation_context.prompt_context

        bundle = self.state.evidence_bundle
        if bundle is None:
            return self._SEM_ANCORA_OFICIAL

        try:
            ancora = bundle.anchor
        except (StopIteration, AttributeError):
            return self._SEM_ANCORA_OFICIAL

        if not (ancora.full_text or "").strip():
            return self._SEM_ANCORA_OFICIAL

        palavras = ancora.full_text.split()
        if len(palavras) > self._MAX_PALAVRAS_ANCORA:
            recorte = " ".join(palavras[: self._MAX_PALAVRAS_ANCORA])
            # Cópia efêmera, só para renderizar: o `sha256` dela não corresponde
            # mais ao texto e por isso ela não pode voltar ao bundle. O item
            # íntegro segue lá, e é ele que os validadores conferem.
            ancora = ancora.model_copy(
                update={
                    "full_text": f"{recorte}\n[...] (texto truncado; "
                    f"{len(palavras)} palavras no total)"
                }
            )

        return formatar_julgados([ancora], bundle.research_query or self.state.disciplina)

    def _recolher_fontes_juridicas(self) -> None:
        """
        Move para o estado o que as ferramentas jurídicas trouxeram.

        As tools rodam dentro das crews e escrevem em stores de módulo — é o
        padrão que o RAG já usa. Aqui esse material vira estado, para entrar no
        JSON final e alimentar `gate_revoked_law_use`.

        Os julgados são somados aos da pré-busca sem duplicar: o agente pode
        muito bem aprofundar um acórdão que já estava no bundle.
        """
        contexto_travado = bool(
            self.state.generation_context and self.state.generation_context.readiness.ready
        )
        legislacao_preparada = self._legislacao_preparada_no_bundle()

        # Com contexto travado, toda I/O jurídica deve ter terminado antes das
        # crews. Citações externas ao bundle serão rejeitadas pelos validadores,
        # sem disparar uma pesquisa tardia que alteraria o contexto auditado.
        if not contexto_travado:
            try:
                verificar_citacoes_do_texto(self._texto_gerado())
            except Exception as e:  # noqa: BLE001 - verificação não derruba a geração
                self.logger.warning(f"Verificação de legislação citada falhou: {e}")

        capturada = get_legislacao_capturada()
        por_chave = {
            (item.get("numero"), item.get("ano"), item.get("artigo")): item
            for item in [*legislacao_preparada, *capturada]
        }
        self.state.legislacao_consultada = list(por_chave.values())

        conhecidos = {getattr(i, "evidence_id", None) for i in self.state.jurisprudencia_recuperada}
        for item in get_jurisprudencia_capturada():
            if getattr(item, "evidence_id", None) not in conhecidos:
                self.state.jurisprudencia_recuperada.append(item)
                conhecidos.add(getattr(item, "evidence_id", None))

        revogados = self.state.dispositivos_revogados
        if revogados:
            self.logger.warning(f"🚫 Dispositivo revogado citado: {', '.join(revogados)}")

        if self.state.legislacao_consultada or self.state.jurisprudencia_recuperada:
            self.logger.info(
                f"📚 Fontes jurídicas na geração: "
                f"{len(self.state.jurisprudencia_recuperada)} julgado(s), "
                f"{len(self.state.legislacao_consultada)} consulta(s) de legislação"
            )

    def _legislacao_preparada_no_bundle(self) -> list[dict[str, Any]]:
        """Project verified statute evidence into the legacy audit schema."""
        bundle = self.state.evidence_bundle
        if not bundle:
            return []

        prepared: list[dict[str, Any]] = []
        for item in bundle.items:
            if item.source_type != "statute" or item.verification_status != "content_verified":
                continue
            metadata = dict(item.metadata)
            prepared.append(
                {
                    "norma": metadata.get("norma") or item.title.split(" — ", 1)[0],
                    "sigla": metadata.get("sigla"),
                    "numero": metadata.get("numero"),
                    "ano": metadata.get("ano"),
                    "artigo": metadata.get("artigo"),
                    "texto": metadata.get("texto") or item.full_text,
                    "url_texto": metadata.get("url_texto") or item.official_url,
                    "situacao": metadata.get("situacao"),
                    "revogado": metadata.get("revogado", False),
                    "fonte": metadata.get("fonte") or "generation_context",
                }
            )
        return prepared

    def _formular_consulta_jurisprudencia(self, disciplina: str) -> str:
        """
        Pede ao modelo a query de busca de jurisprudência.

        A divisão de responsabilidade é deliberada: o agente formula a
        **consulta**, porque conhece o recorte temático e produz termos mais
        variados e adaptáveis que o nome cru da disciplina; o fluxo decide
        **se e quando** buscar, porque deixar isso ao agente foi justamente o
        que produziu execuções sem nenhuma consulta a fonte oficial.

        Falha aqui não interrompe: cai para a disciplina, que é a consulta que
        o pipeline já usava.
        """
        from ..config import get_llm

        instrucao = (
            "Você prepara a busca de jurisprudência para uma questão de prova oral de "
            f"concurso público na disciplina: {disciplina}.\n\n"
            "Escreva UMA consulta de busca para um acervo de acórdãos brasileiros.\n"
            "Regras:\n"
            "- use uma expressão técnica central de 2 a 4 palavras entre aspas;\n"
            "- acrescente 1 ou 2 termos que identifiquem o ponto controvertido;\n"
            "- prefira 3 a 6 palavras de conteúdo, na linguagem do acórdão;\n"
            "- escolha um ponto controvertido concreto e atual da disciplina;\n"
            "- sem nomes de tribunal, datas, explicações ou operadores OR/NOT;\n"
            '- exemplo de formato: "poder constituinte derivado" previdência;\n'
            "- responda APENAS com a consulta, sem explicação.\n\n"
            "Consulta:"
        )

        try:
            resposta = get_llm("DEFAULT_CONSULTA_LLM").call(
                [{"role": "user", "content": instrucao}]
            )
            consulta = " ".join(str(resposta).strip().splitlines()[0].split())
            consulta = consulta.strip().strip(".")
            # Um modelo que devolve um parágrafo não formulou uma consulta.
            if 3 <= len(consulta.split()) <= 14:
                from ..research.jurisprudence_ranking import planejar_consultas

                consultas_planejadas = planejar_consultas(consulta)
                if len(consultas_planejadas) > 1:
                    original = consulta
                    consulta = consultas_planejadas[-1]
                    self.logger.info(
                        "🧹 Consulta de jurisprudência normalizada antes da busca: "
                        f"'{original}' → '{consulta}'"
                    )
                self.logger.info(f"🧠 Consulta de jurisprudência formulada: '{consulta}'")
                return consulta
            self.logger.warning(
                f"⚠️ Consulta de jurisprudência descartada (fora do formato): '{consulta[:80]}'"
            )
        except Exception as e:
            self.logger.warning(f"⚠️ Não foi possível formular consulta de jurisprudência: {e}")

        return disciplina

    def _pesquisar_fontes_oficiais(self, disciplina: str, consulta_jurisprudencia: str = ""):
        """
        Roda o orquestrador assíncrono a partir de um passo síncrono do flow.

        `asyncio.run` falha se já houver loop rodando — o que acontece quando a
        API chama a geração de dentro de um endpoint async. Nesse caso a corrotina
        vai para uma thread com loop próprio.
        """
        from ..research import ResearchOrchestrator
        from ..tools.legal_sources_tools import executar_async

        consulta = self._montar_consulta_de_pesquisa(disciplina)

        async def _executar():
            async with ResearchOrchestrator(log=self.research_log) as orq:
                return await orq.montar_bundle(
                    consulta,
                    discipline=disciplina,
                    consulta_jurisprudencia=consulta_jurisprudencia,
                    research_model="senado+jurisprudencias.ai+stj",
                )

        return executar_async(_executar())

    def _montar_consulta_de_pesquisa(self, disciplina: str) -> str:
        """
        Monta a consulta às fontes oficiais.

        O contexto extraído só existe depois da Question Crew, mas a consulta
        formulada pelo modelo já está disponível aqui — e combiná-la com a
        disciplina dá ao STJ termos muito melhores que o nome da matéria
        sozinho, que casa com quase todo acórdão do acervo.
        """
        consulta = self.state.consulta_jurisprudencia.strip()
        if consulta and consulta.lower() != disciplina.lower():
            return f"{disciplina} {consulta}"
        return disciplina

    @staticmethod
    def _scoring_habilitado() -> bool:
        """
        O scoring roda por padrão: é observação, não altera a questão gerada.

        `USE_QUALITY_SCORING=false` desliga em rollback ou teste A/B.
        """
        return os.getenv("USE_QUALITY_SCORING", "true").lower() in ("true", "1", "yes")

    def _projetar_quality_report(self) -> dict | None:
        """
        Projeta o relatório de qualidade dentro de `auditoria_qualidade`.

        ADR-2: o relatório é a fonte da verdade do score, mas o contrato JSON de
        saída não pode ganhar campo de topo. `auditoria_qualidade` é dict livre
        cujas chaves já variam entre versões, então é onde o novo bloco cabe sem
        quebrar consumidor nenhum.

        Em `shadow`, `veredicto_score` fica ao lado do `veredicto` de sempre em
        vez de substituí-lo: é o que permite comparar os dois antes de trocar.
        """
        relatorio = self.state.quality_report
        if relatorio is None:
            return None

        return {
            "score_version": relatorio.score_version,
            "score_mode": relatorio.score_mode,
            "quality_score": relatorio.quality_score,
            "confidence_score": round(relatorio.confidence_score, 3),
            # Deliberadamente NÃO chamado de "veredicto": em shadow mode ele não
            # decide, e usar o mesmo nome faria um consumidor distraído tratá-lo
            # como se decidisse.
            "veredicto_score": relatorio.verdict,
            "publicavel": relatorio.publicavel,
            "dimensoes": [
                {
                    "dimensao": d.dimension,
                    "score": round(d.score, 1),
                    "peso": round(d.weight, 3),
                    "confianca": round(d.confidence, 2),
                    "achados": d.findings[:5],
                }
                for d in relatorio.dimensions
            ],
            "gates": {
                "bloqueantes_reprovados": [
                    g.gate_id for g in relatorio.gates_bloqueantes_reprovados
                ],
                "avisos": [g.gate_id for g in relatorio.gates if not g.passed and not g.blocking],
                "motivos": [
                    f"{g.gate_id}: {g.reason}" for g in relatorio.gates if not g.passed and g.reason
                ][:10],
            },
            "recomendacoes": relatorio.recommendations[:10],
        }

    def _resumir_fontes_web(self) -> dict:
        """
        Resume o conteúdo web que chegou ao LLM, para auditoria.

        Fica fora de `total_consultas_rag` e de `referencias_rag` de propósito:
        busca web não é fonte verificada e não pode validar citação jurídica
        nem satisfazer o gate RAG_NOT_USED. Serve para responder, ao revisar
        uma citação suspeita, se ela tem origem plausível em algum snippet.
        """
        entradas = get_web_results()
        paginas: list[dict] = []

        for entrada in entradas:
            query = entrada.get("query", "")
            for resultado in entrada.get("results", []):
                metadata = resultado.get("metadata", {}) or {}
                paginas.append(
                    {
                        "query": query,
                        "titulo": metadata.get("titulo_caso", ""),
                        "url": metadata.get("link_caso") or metadata.get("source", ""),
                        "trecho": (resultado.get("content", "") or "")[:300],
                    }
                )

        return {
            "total_consultas_web": len(entradas),
            "total_paginas_web": len(paginas),
            "paginas": paginas,
        }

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

    def _registrar_repeticao(self, etapa: str, flags):
        """
        Devolve o callback que anota uma nova tentativa de etapa essencial.

        Retry silencioso esconde provedor degradando. A repetição precisa
        aparecer no log, nas flags e no rastro — é o dado que diz se um modelo
        serve para uma etapa que não admite substituto.
        """

        def anotar(tentativa: int, erro: BaseException) -> None:
            motivo = f"{type(erro).__name__}: {str(erro)[:160]}"
            self.logger.warning(
                f"🔁 {etapa}: tentativa {tentativa} após falha transitória — {motivo}"
            )
            flags.add_warning(f"{etapa} repetida (tentativa {tentativa}): {motivo}")
            self.trace.repeticoes[etapa] = self.trace.repeticoes.get(etapa, 0) + 1

        return anotar

    @staticmethod
    def _research_policy(context_locked: bool) -> str:
        """Describe whether crews may perform additional research."""
        if context_locked:
            return (
                "CONTEXTO TRAVADO. O pipeline já executou e auditou todas as pesquisas. "
                "Não chame tools, não simule buscas e não invente resultados. Use somente "
                "o material-âncora e o contexto fornecidos."
            )
        return (
            "FERRAMENTAS HABILITADAS. Faça as buscas exigidas pela task e use somente "
            "resultados efetivamente retornados pelas tools."
        )

    def _normalizar_question_output(
        self, question_output: QuestionCrewOutput | None, flags
    ) -> None:
        """
        Completa metadados e registra problemas de qualidade, sem bloquear.

        Os pisos de tamanho e as marcas de meta-descrição saíram do contrato
        Pydantic para cá: lá eles reprovavam o output e derrubavam a geração;
        aqui viram avisos nas flags e a questão segue para revisão.
        """
        if question_output is None:
            return

        # Metadados que o fluxo já conhece: não dependem do modelo.
        question_output.disciplina = question_output.disciplina or self.state.disciplina
        question_output.id_materia = question_output.id_materia or self.state.id_materia
        question_output.tipo_texto_apoio = question_output.tipo_texto_apoio or "situação hipotética"

        for issue in support_text_issues(question_output.texto_apoio or ""):
            self.logger.warning(f"⚠️ Question Crew: {issue}")
            flags.add_warning(f"Question Crew: {issue}")

        total = len(question_output.perguntas or [])
        if total != EXPECTED_QUESTION_COUNT:
            self.logger.warning(
                f"⚠️ Question Crew gerou {total} pergunta(s) (esperado {EXPECTED_QUESTION_COUNT})"
            )
            flags.add_warning(
                f"Question Crew gerou {total} pergunta(s) (esperado {EXPECTED_QUESTION_COUNT})"
            )
            if total > EXPECTED_QUESTION_COUNT:
                question_output.perguntas = question_output.perguntas[:EXPECTED_QUESTION_COUNT]

    def _executar_question_crew(self, flags) -> QuestionCrewOutput | None:
        """
        Executa a Question Crew e retorna o output validado.

        Repete quando o erro é transitório (ver `flow/retry.py`). O output
        inválido levanta `RuntimeError` em vez de `EssentialStepFailedError`
        justamente para ser repetível: resposta fora do formato é variação de
        amostragem do modelo, e a segunda tentativa costuma acertar. A conversão
        para erro de etapa essencial acontece só depois de esgotadas.

        Returns:
            QuestionCrewOutput validado.

        Raises:
            EssentialStepFailedError: todas as tentativas falharam.
        """

        def _tentativa() -> QuestionCrewOutput:
            context_locked = bool(
                self.state.generation_context and self.state.generation_context.readiness.ready
            )
            question_crew = QuestionCrew(enable_tools=not context_locked)
            crew_inputs = {
                "disciplina": self.state.disciplina,
                "id_materia": self.state.id_materia,
                "material_ancora": self._material_ancora(),
                "research_policy": self._research_policy(context_locked),
                # Os prompts da develop leem o mesmo material por este nome.
                "jurisprudencia_recuperada": self._material_ancora(),
            }

            self.logger.info("Executando Question Crew...")
            question_output = question_crew.executar(crew_inputs)

            # `disciplina` não é exigida: o fluxo a completa em
            # `_normalizar_question_output`.
            if not question_output or not validar_output_crew(
                question_output, ["texto_apoio", "perguntas"], self.logger
            ):
                raise RuntimeError("output não estruturado ou campos obrigatórios ausentes")

            return question_output

        try:
            return executar_com_retry(
                "Question Crew",
                _tentativa,
                ao_repetir=self._registrar_repeticao("Question Crew", flags),
            )

        except EssentialStepFailedError:
            raise

        except Exception as e:
            error_msg = str(e)
            error_details = traceback.format_exc()

            self.logger.error(f"Erro na Question Crew: {error_msg}")
            flags.add_error(
                source=ErrorSource.QUESTION_CREW,
                message=f"Erro ao executar Question Crew: {error_msg}",
                severity=ErrorSeverity.CRITICAL,
                details=error_details,
            )

            raise EssentialStepFailedError("Question Crew", error_msg) from e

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

        bundle = self.state.evidence_bundle
        if bundle and bundle.items:
            collection.adicionar_resultados(
                bundle.research_query,
                [
                    {
                        "content": item.full_text,
                        "similarity": item.metadata.get("similarity", 0.0),
                        "metadata": {
                            **item.metadata,
                            "ano": (
                                str(item.metadata["ano"])
                                if item.metadata.get("ano") is not None
                                else None
                            ),
                            "artigo": (
                                str(item.metadata["artigo"])
                                if item.metadata.get("artigo") is not None
                                else None
                            ),
                            "disciplina": item.discipline or bundle.discipline,
                            "document_name": item.title or item.evidence_id,
                            "source": item.official_url or item.title or item.evidence_id,
                            "tribunal": item.tribunal,
                            "process_number": item.process_number,
                            "source_type": item.source_type,
                            "verification_status": item.verification_status,
                        },
                    }
                    for item in bundle.items
                ],
            )

        if not rag_data:
            if not collection.referencias:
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
            linhas.append(
                "(Nenhum trecho do documento-âncora foi recuperado nas consultas registradas.)"
            )

        return "\n".join(linhas)

    def _obter_referencias_documento_ancora(self) -> list[dict]:
        """Retorna chunks RAG capturados que pertencem ao documento-âncora."""
        ancora_id = self.state.documento_ancora_id
        ancora_titulo = self.state.documento_ancora_titulo
        if not (ancora_id or ancora_titulo):
            return []

        bundle = self.state.evidence_bundle
        if bundle and bundle.anchor:
            anchor = bundle.anchor
            aliases = [anchor.title or ""]
            sigla = anchor.metadata.get("sigla")
            numero = anchor.metadata.get("numero")
            ano = anchor.metadata.get("ano")
            if sigla and numero and ano:
                aliases.append(f"{sigla} {numero}/{ano}")
            aliases.append(anchor.full_text)
            return [
                {
                    "query": bundle.research_query,
                    "content": "\n".join(alias for alias in aliases if alias),
                    "metadata": {
                        **anchor.metadata,
                        "document_name": anchor.title or anchor.evidence_id,
                        "source": anchor.official_url or anchor.evidence_id,
                    },
                }
            ]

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
        answer_output: AnswerCrewOutput | None,
    ) -> AnswerCrewOutput | None:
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
            ref and ref.strip().lower() in padrao.lower() for ref in referencias_candidatas
        )
        if ja_citado:
            return answer_output

        answer_output.padrao_resposta = f"{padrao.rstrip()}\n\n{bloco}"
        return answer_output

    # Os antigos `_create_fallback_question_output`, `_create_fallback_answer_output`,
    # `_gerar_padrao_personalizado` e `_gerar_padrao_disciplina` foram removidos.
    # Fabricavam enunciado, perguntas e padrão de resposta a partir do nome da
    # disciplina — conteúdo jurídico sem lastro, que entrava no output final como
    # se fosse gerado normalmente. Ver `flow/exceptions.py`.
