"""
Constantes do sistema de geração de questões jurídicas.

Este módulo centraliza todas as constantes utilizadas no sistema.
"""

# ===================================================================================================== #
#                                    MATÉRIAS JURÍDICAS                                                 #
# ===================================================================================================== #

MATERIAS = {
    "Direito Constitucional": "45f88f55c75ad199792acf683fa8b616",
    "Direito Administrativo": "7ec8a50a26280d8eca9b69bd4b961c88",
    "Direito Processual Civil": "c8e9d1f80e384587bc4a2597f1d11c79",
    "Direito Tributário": "9b02a36d166453f20a5804420ca7e712",
    "Direito Penal": "ay73908596t35739ec3aee3i2d3fca6e",
    "Direito Financeiro": "bb0c37d2d5f172b98be3018d5871fde8",
    "Direito Ambiental": "0adc4eda0d9674f99b32a0b5a4fb9721",
    "Direito Civil": "0b27066cdb963e07f3138b9f88ae2a22",
    "Direito do Trabalho": "766390859617d739ec3aee652d3fca6e",
    "Direito Processual do Trabalho": "3e620ee8155b7b7c5068bafba7130402",
    "Direito Previdenciário": "6512873f8b40d256b4c83c50af7c8312",
    "Direito Urbanístico": "7f7a1c84fa9b7d04726db446fd2be55f",
    "Direito Empresarial": "b7d8e53d8bd542f7bf46f629eaa48b37",
    "Direitos Difusos e Coletivos": "2d6078c007db2f3fef1905d73a1073c8",
    "Direito Econômico": "b35cc2bf1f076a64cdf993b1ea44fa26",
    "Direito Agrário": "9012873f8b40d256b4c83c50af7c8312",
}

MATERIAS_OPCOES = list(MATERIAS.keys())

# ===================================================================================================== #
#                                    CONFIGURAÇÕES DE GERAÇÃO                                           #
# ===================================================================================================== #

# Temperatura padrão para LLMs
DEFAULT_LLM_TEMPERATURE = 0.3

# Máximo de tokens
DEFAULT_MAX_TOKENS = 10000

# ===================================================================================================== #
#                        CONTRATO DE EXTENSÃO — FONTE ÚNICA DA VERDADE                                  #
# ===================================================================================================== #
#
# Este bloco é a **única** definição das faixas de extensão do sistema. Antes da
# Fase 5 havia quatro números diferentes para a mesma coisa: `agents.yaml` da
# Answer Crew pedia 600-800 palavras por resposta, `tasks.yaml` pedia 350-600,
# estas constantes diziam 1500-2500 e o validador Pydantic de `crew_outputs`
# rejeitava abaixo de 200. Um scorer que lesse qualquer um desses números
# puniria o gerador por uma regra que ninguém lhe deu.
#
# A faixa adotada é a do `tasks.yaml`, porque é a instrução operativa que o
# agente efetivamente recebe na descrição da tarefa. Os prompts foram alinhados
# a ela. O piso do Pydantic continua mais baixo de propósito: é um limite de
# rejeição absoluta (abaixo disso o output não é sequer um padrão de resposta),
# não o alvo de qualidade que o scorer mede.

# Extensão de texto de apoio (palavras)
TEXTO_APOIO_MIN_PALAVRAS = 200
TEXTO_APOIO_MAX_PALAVRAS = 400

# Número de perguntas por questão
NUMERO_PERGUNTAS = 2

# Extensão de cada pergunta (palavras) — question_crew/config/tasks.yaml:178
PERGUNTA_MIN_PALAVRAS = 30
PERGUNTA_MAX_PALAVRAS = 100

# Extensão do padrão de resposta de UMA pergunta (palavras)
PADRAO_RESPOSTA_POR_PERGUNTA_MIN_PALAVRAS = 350
PADRAO_RESPOSTA_POR_PERGUNTA_MAX_PALAVRAS = 600

# Extensão do padrão de resposta COMPLETO (as duas respostas somadas)
PADRAO_RESPOSTA_MIN_PALAVRAS = PADRAO_RESPOSTA_POR_PERGUNTA_MIN_PALAVRAS * NUMERO_PERGUNTAS
PADRAO_RESPOSTA_MAX_PALAVRAS = PADRAO_RESPOSTA_POR_PERGUNTA_MAX_PALAVRAS * NUMERO_PERGUNTAS

# Piso de rejeição absoluta do validador Pydantic (`models/crew_outputs.py`).
# Abaixo disso não há padrão de resposta nenhum; entre este piso e
# PADRAO_RESPOSTA_MIN_PALAVRAS há um padrão curto, que o scorer penaliza
# proporcionalmente em vez de reprovar.
PADRAO_RESPOSTA_PISO_ABSOLUTO_PALAVRAS = 200

# ===================================================================================================== #
#                                    TIPOS DE TEXTO DE APOIO                                            #
# ===================================================================================================== #

TIPOS_TEXTO_APOIO = ["situação hipotética", "caso concreto", "evento contextualizador"]

# ===================================================================================================== #
#                                    QUESITOS DE AVALIAÇÃO                                              #
# ===================================================================================================== #

# Número de quesitos fixos (sempre 5 para questões orais)
NUMERO_QUESITOS_FIXOS = 5

# Número de quesitos variáveis (1 por pergunta)
NUMERO_QUESITOS_VARIAVEIS = 2

# Níveis de relevância para tópicos
NIVEIS_RELEVANCIA = ["alta", "média", "baixa"]
