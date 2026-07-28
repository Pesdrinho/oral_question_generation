# Imports padrão
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import MATERIAS
from ..log_utils import FlowLogger
from ..models.final_output import QuestaoJuridica
from ..models.flow_models import FlowInput, FlowMetadata, FlowOutput

# Imports locais
from .exceptions import FormattingFailedError
from .questao_flow import QuestaoFlow

# Configuração de output
OUTPUT_CONFIG = {"salvar_arquivo": True, "diretorio_output": "outputs"}


class FlowManager:
    """Gerenciador simplificado do fluxo de geração de questões."""

    def __init__(self, logger: FlowLogger | None = None):
        self.logger = logger or FlowLogger()
        self.logger.info("FlowManager inicializado")

    def executar_fluxo_completo(self, disciplina: str, request_id: str | None = None) -> FlowOutput:
        """Executa o fluxo completo de geração de questões."""

        # Inicializar metadados
        metadata = FlowMetadata(start_time=datetime.now())

        self.logger.info(f"Iniciando execução para disciplina: {disciplina}")

        try:
            disciplina = self._validar_disciplina(disciplina)

            # Criar input estruturado
            flow_input = FlowInput(disciplina=disciplina, id_materia=MATERIAS.get(disciplina, ""))

            # Executar o fluxo principal
            questao = self._executar_questao_flow(flow_input, metadata)

            # Finalizar metadados
            metadata.end_time = datetime.now()
            if metadata.start_time:
                delta = metadata.end_time - metadata.start_time
                metadata.execution_time_seconds = delta.total_seconds()

            self.logger.info(f"Execução concluída em {metadata.execution_time_seconds:.2f}s")

            return FlowOutput(
                questao=questao,
                success=True,
                execution_info={
                    "disciplina": disciplina,
                    "questao_gerada": questao is not None,
                    "tempo_execucao": metadata.execution_time_seconds,
                },
                flow_metadata=metadata,
            )

        except Exception as e:
            # Finalizar metadados com erro
            metadata.end_time = datetime.now()
            if metadata.start_time:
                delta = metadata.end_time - metadata.start_time
                metadata.execution_time_seconds = delta.total_seconds()

            self.logger.error(f"Erro na execução: {str(e)}")

            return FlowOutput(
                questao=None,
                success=False,
                error_message=str(e),
                execution_info={
                    "erro_ocorrido": True,
                    "disciplina": disciplina,
                    "erro_detalhes": str(e),
                },
                flow_metadata=metadata,
            )

    def _validar_disciplina(self, disciplina: str) -> str:
        """
        Valida a disciplina solicitada.

        Uma disciplina desconhecida é rejeitada em vez de substituída
        silenciosamente: gerar uma questão de matéria diferente da pedida é
        pior do que falhar de forma explícita.

        Raises:
            ValueError: se a disciplina for vazia ou não estiver em MATERIAS.
        """
        if not disciplina or not disciplina.strip():
            raise ValueError("Disciplina não pode estar vazia")

        if disciplina not in MATERIAS:
            raise ValueError(
                f"Disciplina '{disciplina}' não é suportada. "
                f"Disciplinas disponíveis: {', '.join(MATERIAS)}"
            )

        return disciplina

    def _executar_questao_flow(
        self, flow_input: FlowInput, metadata: FlowMetadata
    ) -> QuestaoJuridica | None:
        """Executa o QuestaoFlow principal."""

        # Instanciar o flow
        flow = QuestaoFlow(logger=self.logger)

        # Preparar estado inicial
        initial_state = {"disciplina": flow_input.disciplina, "id_materia": flow_input.id_materia}

        self.logger.info("Executando QuestaoFlow...")

        # Executar o flow
        result = flow.kickoff(inputs=initial_state)

        # Extrair resultado final.
        # `QuestaoFlow` é um `Flow[QuestaoFlowState]`: o passo final grava a
        # questão em `state.formatter_output` e também a retorna do kickoff.
        formatter_output = getattr(flow.state, "formatter_output", None)

        if not formatter_output:
            formatter_output = getattr(result, "formatter_output", None)

        if formatter_output:
            self.logger.info("Formatter output encontrado")
            return formatter_output

        self.logger.error("Formatter output não encontrado — abortando execução")
        # Sem `formatter_output` não há questão. O par
        # `_construir_questao_simples`/`_criar_questao_fallback` que existia aqui
        # devolvia uma questão placeholder — enunciado genérico, duas perguntas
        # fixas e um padrão de resposta inventado — que subia pelo pipeline como
        # se fosse conteúdo gerado. Falhar é a resposta correta.
        raise FormattingFailedError(
            "O flow terminou sem produzir a questão formatada (state.formatter_output vazio)."
        )

    def _salvar_questao_arquivo(self, questao: QuestaoJuridica, disciplina: str) -> str | None:
        """Salva a questão em arquivo JSON."""

        try:
            # Criar diretório de outputs
            output_dir = Path(OUTPUT_CONFIG["diretorio_output"])
            output_dir.mkdir(exist_ok=True)

            # Gerar nome do arquivo
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            disciplina_clean = disciplina.replace(" ", "_").replace("/", "_")
            filename = f"questao_{disciplina_clean}_{timestamp}.json"
            filepath = output_dir / filename

            # Salvar questão
            questao_dict = questao.model_dump(mode="json")

            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(questao_dict, f, ensure_ascii=False, indent=2)

            self.logger.info(f"Questão salva em: {filepath}")
            return str(filepath)

        except Exception as e:
            self.logger.error(f"Erro ao salvar arquivo: {str(e)}")
            return None

    def executar_lote(
        self,
        disciplinas: list[str],
        max_por_rodada: int | None = None,
    ) -> list[FlowOutput]:
        """
        Executa o fluxo para várias disciplinas, respeitando o limite por rodada.

        Acelera o ciclo de feedback com o revisor humano (João): em vez de gerar
        questões para todas as disciplinas de uma vez, gera só `max_por_rodada`
        e retorna para revisão.

        Args:
            disciplinas: lista de disciplinas a processar (em ordem).
            max_por_rodada: limite de questões nesta rodada. Se None, usa
                `MAX_QUESTOES_POR_RODADA` do ambiente (default 3).

        Returns:
            Lista de FlowOutput, na ordem das disciplinas processadas.
        """
        if max_por_rodada is None:
            try:
                max_por_rodada = int(os.getenv("MAX_QUESTOES_POR_RODADA", "3"))
            except ValueError:
                max_por_rodada = 3

        max_por_rodada = max(1, max_por_rodada)
        alvos = disciplinas[:max_por_rodada]
        ignoradas = disciplinas[max_por_rodada:]

        self.logger.info(
            f"Lote: {len(alvos)} questão(ões) nesta rodada "
            f"(limite={max_por_rodada}; {len(ignoradas)} adiada(s))"
        )

        resultados: list[FlowOutput] = []
        for disciplina in alvos:
            resultados.append(self.executar_fluxo_completo(disciplina))
        return resultados

    def obter_estatisticas_execucao(self, flow_output: FlowOutput) -> dict[str, Any]:
        """Extrai estatísticas da execução do fluxo."""

        stats = {
            "sucesso": flow_output.success,
            "tempo_execucao_segundos": flow_output.flow_metadata.execution_time_seconds,
        }

        if flow_output.questao:
            questao = flow_output.questao
            stats.update(
                {
                    "id_questao": questao.id_questao,
                    "disciplina": questao.disciplina,
                    "total_perguntas": len(questao.perguntas),
                    "total_quesitos_fixos": 5,
                    "total_quesitos_especificos": len(questao.quesitos_especificos),
                    "validacao_estrutural": questao.validacao_estrutural,
                }
            )

        return stats
