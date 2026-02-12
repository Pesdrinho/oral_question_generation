# Imports padrão
import json
from datetime import datetime
from typing import Dict, List, Optional, Any

# Imports locais
from .config import MATERIAS
from .models.base import TopicoAvaliacao, QuesitoPergunta
from .models.crew_outputs import QuestionCrewOutput, AnswerCrewOutput
from .models.final_output import QuestaoJuridica
from .models.rag_references import ReferenciasRAGCollection
from .quesitos_constantes import (
    gerar_id_deterministico,
    obter_quesitos_fixos
)

def formatar_questao_juridica_deterministicamente(
    question_output: QuestionCrewOutput,
    answer_output: AnswerCrewOutput,
    quesitos_especificos: List[QuesitoPergunta],
    disciplina: str,
    id_materia: str,
    timestamp: Optional[datetime] = None,
    referencias_rag: Optional[ReferenciasRAGCollection] = None
) -> QuestaoJuridica:
    """
    Formata uma questão jurídica completa de forma 100% determinística.
    
    Esta função substitui a FormatterCrew, extraindo e organizando dados
    das crews anteriores sem uso de LLM, garantindo consistência total.
    
    Args:
        question_output: Output da Question Crew
        answer_output: Output da Answer Crew
        quesitos_especificos: Quesitos específicos gerados via LLM
        disciplina: Nome da disciplina jurídica
        id_materia: ID da matéria
        timestamp: Timestamp para geração de ID (usa atual se não fornecido)
        
    Returns:
        QuestaoJuridica completa e estruturada
    """
    if timestamp is None:
        timestamp = datetime.now()
    
    # ==========================================
    # 1. EXTRAÇÃO DETERMINÍSTICA DOS DADOS
    # ==========================================
    
    # Extrair dados básicos do question_output
    texto_apoio = _extrair_texto_apoio(question_output)
    tipo_texto_apoio = _extrair_tipo_texto_apoio(question_output)
    perguntas = _extrair_perguntas(question_output)
    
    # Extrair dados do answer_output
    padrao_resposta = _extrair_padrao_resposta(answer_output)
    
    # ==========================================
    # 2. GERAÇÃO DETERMINÍSTICA DE METADADOS
    # ==========================================
    
    # ID determinístico da questão
    id_questao = gerar_id_deterministico(disciplina, timestamp)
    
    # Quesitos fixos (sempre os mesmos 5)
    quesitos_fixos = obter_quesitos_fixos()
    
    # Tópicos de avaliação simplificados (lista vazia - não mais usado)
    topicos_avaliacao = []
    
    # ==========================================
    # 3. CONSTRUÇÃO DA QUESTÃO FINAL
    # ==========================================
    
    questao_final = QuestaoJuridica(
        # Identificação
        id_questao=id_questao,
        disciplina=disciplina,
        id_materia=id_materia,
        
        # Conteúdo principal
        texto_apoio=texto_apoio,
        tipo_texto_apoio=tipo_texto_apoio,
        perguntas=perguntas,
        padrao_resposta=padrao_resposta,
        
        # Quesitos de avaliação
        quesitos_fixos=quesitos_fixos,
        quesitos_especificos=quesitos_especificos,  # Recebidos como parâmetro
        
        # Metadados de estruturação
        topicos_avaliacao=topicos_avaliacao,
        
        # Metadados de geração
        data_geracao=timestamp,
        versao_sistema="1.0.0",
        validacao_estrutural=True,
        
        # Informações técnicas (opcionais)
        tempo_geracao=None,
        tokens_utilizados=None,
        
        # Referências RAG para auditoria
        referencias_rag=referencias_rag,
    )
    
    return questao_final

# ==========================================
# FUNÇÕES AUXILIARES DE EXTRAÇÃO
# ==========================================

def _extrair_texto_apoio(question_output: QuestionCrewOutput) -> str:
    """Extrai texto de apoio do output da Question Crew."""
    if hasattr(question_output, 'texto_apoio') and question_output.texto_apoio:
        return question_output.texto_apoio
    return "Texto de apoio não disponível"

def _extrair_tipo_texto_apoio(question_output: QuestionCrewOutput) -> str:
    """Extrai tipo do texto de apoio do output da Question Crew."""
    if hasattr(question_output, 'tipo_texto_apoio') and question_output.tipo_texto_apoio:
        return question_output.tipo_texto_apoio
    return "situação hipotética"

def _extrair_perguntas(question_output: QuestionCrewOutput) -> List[str]:
    """Extrai lista de perguntas do output da Question Crew."""
    if hasattr(question_output, 'perguntas') and question_output.perguntas:
        return question_output.perguntas
    return ["Pergunta não disponível"]

def _extrair_padrao_resposta(answer_output: AnswerCrewOutput) -> str:
    """Extrai padrão de resposta do output da Answer Crew."""
    if hasattr(answer_output, 'padrao_resposta') and answer_output.padrao_resposta:
        return answer_output.padrao_resposta
    return "Padrão de resposta não disponível"

def obter_estatisticas_questao(questao: QuestaoJuridica) -> Dict[str, Any]:
    """
    Calcula estatísticas básicas da questão gerada.
    
    Args:
        questao: Questão a ser analisada
        
    Returns:
        Dicionário com estatísticas
    """
    return {
        "total_perguntas": len(questao.perguntas),
        "total_quesitos_fixos": 5,  # Sempre 5 para questões orais
        "total_quesitos_variaveis": len(questao.quesitos_especificos),
        "total_topicos": len(questao.topicos_avaliacao),
        "tamanho_texto_apoio": len(questao.texto_apoio),
        "tamanho_padrao_resposta": len(questao.padrao_resposta),
        "id_gerado": questao.id_questao,
        "timestamp_geracao": questao.data_geracao.isoformat(),
        "validacao_passou": questao.validacao_estrutural
    } 