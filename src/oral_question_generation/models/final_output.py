# Imports padrão
from datetime import datetime
from typing import Any

# Imports de terceiros
from pydantic import BaseModel, Field

# Imports locais
from .base import QuesitoPergunta, QuesitosFixos, TopicoAvaliacao
from .error_flags import ExecutionFlags
from .inaceitabilidade import InaceitabilidadeColecao
from .rag_references import ReferenciasRAGCollection


class QuestaoJuridica(BaseModel):
    """
    Modelo completo para representar uma questão jurídica de concurso.

    Este é o produto final do sistema, contendo todos os elementos
    necessários para uma questão de prova oral de concurso jurídico.

    Inclui campo de flags para rastreamento de erros e debug.
    """

    # Identificação e contexto
    id_questao: str = Field(description="ID único da questão gerada")
    id_materia: str = Field(description="ID da matéria jurídica abordada na questão")
    disciplina: str = Field(description="A disciplina jurídica abordada na questão")

    # Conteúdo principal
    texto_apoio: str = Field(description="Texto de apoio para contextualizar a questão")
    tipo_texto_apoio: str = Field(
        description="Tipo do texto de apoio (situação hipotética, texto doutrinário ou evento contextualizador)"
    )
    perguntas: list[str] = Field(description="Lista de perguntas que compõem o núcleo da questão")

    # Padrão de resposta integrado
    padrao_resposta: str = Field(
        description="Texto explicativo com o padrão de resposta esperado que integra todas as perguntas"
    )

    # Avaliação e tópicos
    topicos_avaliacao: list[TopicoAvaliacao] = Field(
        description="Tópicos e subtópicos abordados na questão de forma estruturada",
        default_factory=list,
    )

    # Quesitos de avaliação
    quesitos_fixos: QuesitosFixos = Field(
        description="Quesitos fixos de avaliação aplicados a todas as questões"
    )
    quesitos_especificos: list[QuesitoPergunta] = Field(
        description="Quesitos específicos para cada pergunta da questão", default_factory=list
    )

    # Metadados de geração
    data_geracao: datetime = Field(
        description="Data e hora de geração da questão", default_factory=datetime.now
    )
    versao_sistema: str = Field(
        description="Versão do sistema que gerou a questão", default="1.0.0"
    )
    tempo_geracao: float | None = Field(
        description="Tempo total de geração em segundos", default=None
    )
    tokens_utilizados: int | None = Field(
        description="Total de tokens utilizados na geração", default=None
    )

    # Validação e conformidade
    validacao_estrutural: bool = Field(
        description="Indica se a questão passou na validação estrutural", default=False
    )

    # FLAGS DE EXECUÇÃO - NOVO!
    execution_flags: dict[str, Any] | None = Field(
        description="Flags de execução com status das ferramentas e erros ocorridos", default=None
    )

    # REFERÊNCIAS RAG - OBSERVABILIDADE
    referencias_rag: ReferenciasRAGCollection | None = Field(
        description="Referências RAG usadas na geração — para auditoria", default=None
    )

    # INACEITABILIDADES — falhas de qualidade jurídica detectadas
    inaceitabilidades: InaceitabilidadeColecao | None = Field(
        description="Flags de qualidade jurídica (anti-alucinação, anti-mistura, etc.)",
        default=None,
    )

    # AUDITORIA DE QUALIDADE — bloco resumido para revisão humana rápida
    auditoria_qualidade: dict[str, Any] | None = Field(
        description="Bloco de auditoria estruturado: documento-âncora, citações verificadas, flags",
        default=None,
    )

    class Config:
        """Configuração do modelo Pydantic."""

        json_encoders = {datetime: lambda v: v.isoformat()}

    def set_execution_flags(self, flags: ExecutionFlags):
        """
        Define as flags de execução a partir do objeto ExecutionFlags.

        Args:
            flags: Objeto ExecutionFlags com status da execução
        """
        self.execution_flags = flags.get_error_summary()

    def has_tool_errors(self) -> bool:
        """Verifica se houve erros nas ferramentas durante a geração."""
        if not self.execution_flags:
            return False
        return self.execution_flags.get("total_errors", 0) > 0

    @property
    def veredicto(self) -> str:
        """
        Classifica a questão em uma de três categorias para revisão rápida:

        - 'inaceitavel': há flag BLOQUEANTE (âncora ignorada, sem lastro, etc.)
        - 'revisar': há ao menos um WARNING ou citação não verificada
        - 'apta': sem avisos, com lastro documental e citações verificadas

        Flags INFO não rebaixam o veredicto: registram o que ocorreu na
        geração sem apontar defeito.

        Returns:
            'inaceitavel' | 'revisar' | 'apta'
        """
        if self.inaceitabilidades and self.inaceitabilidades.tem_bloqueantes:
            return "inaceitavel"

        if self.inaceitabilidades and self.inaceitabilidades.tem_avisos:
            return "revisar"

        # Garantia adicional via auditoria: o que torna a questão inaceitável é
        # a ausência de qualquer lastro documental, não a de consulta ao corpus
        # vetorial. Com documento-âncora recuperado, zero chamadas RAG apenas
        # significa que a matéria não tem corpus indexado.
        aq = self.auditoria_qualidade or {}
        if aq.get("total_consultas_rag", 0) == 0 and not aq.get("documento_ancora"):
            return "inaceitavel"

        citacoes = aq.get("citacoes") or {}
        if citacoes.get("nao_verificadas", 0) > 0:
            return "revisar"

        return "apta"

    @property
    def motivos_veredicto(self) -> list[str]:
        """Retorna até 3 motivos principais que justificam o veredito."""
        motivos: list[str] = []

        aq = self.auditoria_qualidade or {}
        if aq.get("total_consultas_rag", 0) == 0 and not aq.get("documento_ancora"):
            motivos.append("Sem lastro documental: nem RAG nem documento-âncora recuperado")

        citacoes = aq.get("citacoes") or {}
        nao_verif = citacoes.get("nao_verificadas", 0)
        if nao_verif:
            motivos.append(f"{nao_verif} citação(ões) não encontrada(s) no RAG")

        if citacoes.get("mistura_fontes"):
            motivos.append("Resposta mistura conteúdo de múltiplos documentos")

        escopo = aq.get("escopo_documental") or {}
        total_escopo = escopo.get("total_issues", 0)
        if total_escopo:
            motivos.append(f"{total_escopo} extrapolação(ões) de escopo documental detectada(s)")

        if self.inaceitabilidades:
            for flag in self.inaceitabilidades.flags:
                if flag.codigo.value == "no_anchor_respected":
                    motivos.append("Documento-âncora foi ignorado pela resposta")
                    break

        if not aq.get("enunciado_limpo", True):
            motivos.append("Enunciado contém termos que revelam a resposta")

        return motivos[:3]

    def get_tool_status(self) -> dict[str, str]:
        """Retorna status das ferramentas."""
        if not self.execution_flags:
            return {"rag_tool": "unknown", "web_search": "unknown"}
        return self.execution_flags.get("tools_status", {})

    def to_dict_for_export(self) -> dict:
        """
        Converte a questão para um dicionário otimizado para exportação.

        Remove metadados internos e organiza os dados para apresentação.
        Inclui flags de execução para debug.
        """
        export_dict = {
            "identificacao": {
                "id_questao": self.id_questao,
                "disciplina": self.disciplina,
                "id_materia": self.id_materia,
                "data_geracao": self.data_geracao.isoformat(),
            },
            "conteudo": {
                "texto_apoio": self.texto_apoio,
                "tipo_texto_apoio": self.tipo_texto_apoio,
                "perguntas": self.perguntas,
                "padrao_resposta": self.padrao_resposta,
            },
            "avaliacao": {
                "topicos_avaliacao": [t.model_dump() for t in self.topicos_avaliacao],
                "quesitos_fixos": self.quesitos_fixos.model_dump(),
                "quesitos_especificos": [q.model_dump() for q in self.quesitos_especificos],
            },
            "validacao": {"validacao_estrutural": self.validacao_estrutural},
        }

        # Adicionar flags se existirem
        if self.execution_flags:
            export_dict["debug"] = {"execution_flags": self.execution_flags}

        # Adicionar referências RAG se existirem
        if self.referencias_rag and self.referencias_rag.referencias:
            export_dict["referencias_rag"] = self.referencias_rag.model_dump()

        # Adicionar inaceitabilidades e auditoria de qualidade
        if self.inaceitabilidades and self.inaceitabilidades.flags:
            export_dict["inaceitabilidades"] = self.inaceitabilidades.model_dump()
        if self.auditoria_qualidade:
            export_dict["auditoria_qualidade"] = self.auditoria_qualidade

        return export_dict

    def get_summary(self) -> str:
        """
        Retorna um resumo textual da questão, incluindo bloco de auditoria
        de qualidade jurídica (para revisão humana rápida).
        """
        # Status das ferramentas
        tool_status = ""
        if self.execution_flags:
            tools = self.execution_flags.get("tools_status", {})
            rag = "✓" if tools.get("rag_tool") == "ok" else "✗"
            web = "✓" if tools.get("web_search") == "ok" else "✗"
            tool_status = f"\nFerramentas: RAG {rag} | Web {web}"

            if self.execution_flags.get("total_errors", 0) > 0:
                tool_status += f"\nErros: {self.execution_flags['total_errors']}"

        # Bloco de auditoria de qualidade jurídica
        auditoria = ""
        if self.auditoria_qualidade:
            aq = self.auditoria_qualidade
            ancora = aq.get("documento_ancora") or "(não usado)"
            tipo_alvo = aq.get("tipo_documento_alvo") or "n/d"
            citacoes = aq.get("citacoes") or {}
            total_cit = citacoes.get("total_citacoes", 0)
            verif = citacoes.get("verificadas", 0)
            mistura = citacoes.get("mistura_fontes", False)
            escopo = aq.get("escopo_documental") or {}
            total_escopo = escopo.get("total_issues", 0)
            enunciado_ok = aq.get("enunciado_limpo", True)

            inacc = aq.get("inaceitabilidades_resumo", {})
            total_flags = inacc.get("total", 0)

            veredicto_emoji = {
                "apta": "✅ APTA",
                "revisar": "⚠️ REVISAR",
                "inaceitavel": "🛑 INACEITÁVEL",
            }.get(self.veredicto, "?")

            auditoria = (
                f"\n\n— AUDITORIA DE QUALIDADE —"
                f"\nVeredicto: {veredicto_emoji}"
                f"\nDocumento-âncora: {ancora}"
                f"\nTipo alvo: {tipo_alvo}"
                f"\nEnunciado limpo: {'✓' if enunciado_ok else '✗'}"
                f"\nCitações verificadas: {verif}/{total_cit}"
                f"\nMistura de fontes: {'⚠️ SIM' if mistura else '✓ NÃO'}"
                f"\nExtrapolações documentais: {total_escopo}"
                f"\nInaceitabilidades: {total_flags}"
            )

            motivos = self.motivos_veredicto
            if motivos:
                auditoria += "\nMotivos: " + " | ".join(motivos)

        return f"""
Questão {self.id_questao} - {self.disciplina}
Perguntas: {len(self.perguntas)}
Quesitos Fixos: 5 (padrão oral)
Quesitos Variáveis: {len(self.quesitos_especificos)}
Validação: {"✓" if self.validacao_estrutural else "✗"}{tool_status}{auditoria}
        """.strip()
