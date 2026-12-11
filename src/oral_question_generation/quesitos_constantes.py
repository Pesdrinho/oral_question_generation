# Imports padrão
import hashlib
from datetime import datetime

# Imports locais
from .models.base import QuesitoFixo, QuesitosFixos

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
        argumentacao=QuesitoFixo(
            nome="Argumentação",
            conceito_0="Ausência total de argumentação ou argumentação incoerente",
            conceito_1="Argumentação precária com inconsistências lógicas",
            conceito_2="Argumentação satisfatória com estrutura adequada",
            conceito_3="Argumentação excelente com articulação lógica superior",
        ),
        raciocinio=QuesitoFixo(
            nome="Raciocínio",
            conceito_0="Ausência de articulação lógica ou raciocínio incoerente",
            conceito_1="Articulação precária com falhas na sequência lógica",
            conceito_2="Articulação satisfatória com raciocínio estruturado",
            conceito_3="Articulação excelente com raciocínio complexo e bem fundamentado",
        ),
        comunicacao=QuesitoFixo(
            nome="Comunicação",
            conceito_0="Comunicação inadequada com dificuldades de expressão",
            conceito_1="Comunicação precária com limitações expressivas",
            conceito_2="Comunicação satisfatória com clareza e objetividade",
            conceito_3="Comunicação excelente com eloquência e precisão",
        ),
        vernaculo=QuesitoFixo(
            nome="Vernáculo",
            conceito_0="Erros grosseiros de português que comprometem a comunicação",
            conceito_1="Deslizes esporádicos na norma culta",
            conceito_2="Bom domínio da norma culta com uso correto do português",
        ),
        linguagem_juridica=QuesitoFixo(
            nome="Linguagem Jurídica",
            conceito_0="Terminologia inadequada ou incorreta",
            conceito_1="Terminologia imprecisa com alguns equívocos",
            conceito_2="Terminologia precisa e adequada ao contexto jurídico",
        ),
    )
