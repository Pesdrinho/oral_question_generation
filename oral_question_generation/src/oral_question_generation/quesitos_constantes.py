# Imports padrão
import hashlib
from datetime import datetime
from typing import Dict, List

# Imports locais
from .models.base import QuesitosFixos, QuesitoCriterio

# ==========================================
# QUESITOS FIXOS PARA QUESTÕES ORAIS
# ==========================================

# 5 quesitos fixos que se aplicam a todas as questões orais
QUESITOS_FIXOS_PADRAO = {
    "clareza_exposicao": {
        "titulo": "Clareza na exposição",
        "descricao": "Avalia a capacidade do candidato de se expressar de forma clara, objetiva e compreensível",
        "criterios": [
            "Organização das ideias",
            "Uso adequado da linguagem técnica",
            "Sequência lógica do raciocínio",
            "Capacidade de síntese"
        ]
    },
    "dominio_tecnico": {
        "titulo": "Domínio técnico",
        "descricao": "Avalia o conhecimento técnico-jurídico demonstrado pelo candidato",
        "criterios": [
            "Precisão conceitual",
            "Conhecimento da legislação aplicável",
            "Atualização jurisprudencial",
            "Fundamentação teórica"
        ]
    },
    "aplicacao_pratica": {
        "titulo": "Aplicação prática",
        "descricao": "Avalia a capacidade de aplicar o conhecimento teórico em situações práticas",
        "criterios": [
            "Resolução de casos concretos",
            "Identificação de problemas jurídicos",
            "Proposição de soluções",
            "Viabilidade das propostas"
        ]
    },
    "estrutura_argumentativa": {
        "titulo": "Estrutura argumentativa",
        "descricao": "Avalia a organização e lógica dos argumentos apresentados",
        "criterios": [
            "Sequência lógica dos argumentos",
            "Fundamentação adequada",
            "Coerência interna",
            "Conclusões consistentes"
        ]
    },
    "tempestividade": {
        "titulo": "Tempestividade",
        "descricao": "Avalia o uso adequado do tempo e a capacidade de resposta objetiva",
        "criterios": [
            "Gestão eficiente do tempo",
            "Respostas diretas e objetivas",
            "Profundidade adequada",
            "Distribuição equilibrada entre as perguntas"
        ]
    }
}

# ==========================================
# FUNÇÕES DETERMINÍSTICAS
# ==========================================

def gerar_id_deterministico(disciplina: str, timestamp: datetime) -> str:
    """
    Gera um ID determinístico para a questão.
    
    Args:
        disciplina: Nome da disciplina jurídica
        timestamp: Timestamp para geração do ID
        
    Returns:
        ID no formato Q-{hash8}-ORAL-{ano}
    """
    # Gerar hash baseado na disciplina e timestamp
    content = f"{disciplina}_{timestamp.isoformat()}"
    hash_hex = hashlib.md5(content.encode()).hexdigest()[:8].upper()
    ano = timestamp.year
    
    return f"Q-{hash_hex}-ORAL-{ano}"

def obter_quesitos_fixos() -> QuesitosFixos:
    """
    Retorna os quesitos fixos padrão formatados como modelo Pydantic.
    
    Returns:
        Instância de QuesitosFixos com os 5 quesitos padrão
    """
    return QuesitosFixos(
        argumentacao=QuesitoCriterio(
            conceito_0="Ausência total de argumentação ou argumentação incoerente",
            conceito_1="Argumentação precária com inconsistências lógicas",
            conceito_2="Argumentação satisfatória com estrutura adequada",
            conceito_3="Argumentação excelente com articulação lógica superior"
        ),
        raciocinio=QuesitoCriterio(
            conceito_0="Ausência de articulação lógica ou raciocínio incoerente",
            conceito_1="Articulação precária com falhas na sequência lógica",
            conceito_2="Articulação satisfatória com raciocínio estruturado",
            conceito_3="Articulação excelente com raciocínio complexo e bem fundamentado"
        ),
        comunicacao=QuesitoCriterio(
            conceito_0="Comunicação inadequada com dificuldades de expressão",
            conceito_1="Comunicação precária com limitações expressivas",
            conceito_2="Comunicação satisfatória com clareza e objetividade",
            conceito_3="Comunicação excelente com eloquência e precisão"
        ),
        vernaculo=QuesitoCriterio(
            conceito_0="Erros grosseiros de português que comprometem a comunicação",
            conceito_1="Deslizes esporádicos na norma culta",
            conceito_2="Bom domínio da norma culta com uso correto do português"
        ),
        linguagem_juridica=QuesitoCriterio(
            conceito_0="Terminologia inadequada ou incorreta",
            conceito_1="Terminologia imprecisa com alguns equívocos",
            conceito_2="Terminologia precisa e adequada ao contexto jurídico"
        )
    )
