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
#                        VOCABULÁRIO POR MATÉRIA — FILTRO DE JURISPRUDÊNCIA                             #
# ===================================================================================================== #
#
# Termos que caracterizam cada matéria no texto de um acórdão.
#
# A API do jurisprudencias.ai não tem filtro de assunto — aceita apenas `q`,
# `page` e faixas de data. Sem uma trava nossa, uma busca de Direito
# Constitucional pode devolver acórdão penal, e a questão nasce ancorada na
# matéria errada.
#
# Comparação sem acento e em minúsculas, por substring: `constitucional` casa
# "CONSTITUCIONAL" e "inconstitucionalidade". A sobreposição entre matérias é
# tolerada de propósito — o filtro existe para barrar o acórdão claramente de
# outra matéria, não para classificar com precisão o que está na fronteira.
#
# Ao acrescentar uma matéria em MATERIAS, acrescente os termos aqui: sem
# entrada, o filtro deixa passar tudo (ver `termos_da_materia`).
TERMOS_POR_MATERIA: dict[str, tuple[str, ...]] = {
    "Direito Constitucional": (
        "constitucional",
        "constituicao",
        "direitos fundamentais",
        "adi",
        "adpf",
        "adc",
        "repercussao geral",
        "clausula petrea",
        "controle de constitucionalidade",
        "federativ",
        "mandado de injuncao",
    ),
    "Direito Administrativo": (
        "administrativ",
        "servidor publico",
        "licitac",
        "improbidade",
        "concurso publico",
        "poder de policia",
        "concessao",
        "desapropriac",
        "agente publico",
        "erario",
    ),
    "Direito Processual Civil": (
        "processual civil",
        "codigo de processo civil",
        "cpc",
        "coisa julgada",
        "litisconsorcio",
        "tutela provisoria",
        "cumprimento de sentenca",
        "agravo de instrumento",
        "competencia",
        "peticao inicial",
    ),
    "Direito Tributário": (
        "tributar",
        "imposto",
        "icms",
        "iss",
        "ipi",
        "iptu",
        "contribuicao social",
        "credito tributario",
        "lancamento",
        "isencao",
        "fisco",
    ),
    "Direito Penal": (
        "penal",
        "crime",
        "dosimetria",
        "pena",
        "tipicidade",
        "dolo",
        "homicidio",
        "furto",
        "roubo",
        "delito",
        "reu",
    ),
    "Direito Financeiro": (
        "financeir",
        "orcament",
        "responsabilidade fiscal",
        "precatorio",
        "despesa publica",
        "receita publica",
        "credito adicional",
    ),
    "Direito Ambiental": (
        "ambiental",
        "meio ambiente",
        "licenciamento ambiental",
        "dano ambiental",
        "area de preservacao",
        "poluic",
        "reserva legal",
        "unidade de conservacao",
    ),
    "Direito Civil": (
        "civil",
        "contrato",
        "responsabilidade civil",
        "posse",
        "propriedade",
        "usucapiao",
        "sucessao",
        "familia",
        "dano moral",
        "obrigac",
    ),
    "Direito do Trabalho": (
        "trabalh",
        "clt",
        "empregado",
        "empregador",
        "vinculo empregaticio",
        "salario",
        "jornada",
        "rescisao",
        "verbas rescisorias",
    ),
    "Direito Processual do Trabalho": (
        "processual do trabalho",
        "reclamacao trabalhista",
        "justica do trabalho",
        "execucao trabalhista",
        "recurso ordinario",
        "tst",
    ),
    "Direito Previdenciário": (
        "previdenciar",
        "inss",
        "aposentadoria",
        "beneficio previdenciario",
        "auxilio-doenca",
        "pensao por morte",
        "salario de contribuicao",
        "rgps",
    ),
    "Direito Urbanístico": (
        "urbanistic",
        "plano diretor",
        "parcelamento do solo",
        "zoneamento",
        "estatuto da cidade",
        "uso do solo",
        "area urbana",
    ),
    "Direito Empresarial": (
        "empresarial",
        "falencia",
        "recuperacao judicial",
        "sociedade anonima",
        "titulo de credito",
        "propriedade industrial",
        "marca",
        "socio",
    ),
    "Direitos Difusos e Coletivos": (
        "difuso",
        "coletiv",
        "acao civil publica",
        "consumidor",
        "codigo de defesa do consumidor",
        "termo de ajustamento",
        "interesse coletivo",
    ),
    "Direito Econômico": (
        "economic",
        "cade",
        "concorrencia",
        "ordem economica",
        "cartel",
        "regulac",
        "agencia reguladora",
        "abuso do poder economico",
    ),
    "Direito Agrário": (
        "agrari",
        "reforma agraria",
        "imovel rural",
        "incra",
        "posse agraria",
        "funcao social da propriedade rural",
        "terra devoluta",
    ),
}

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
TERMOS_POR_MATERIA: dict[str, tuple[str, ...]] = {
    "Direito Constitucional": (
        "constitucional",
        "constituicao",
        "direitos fundamentais",
        "adi",
        "adpf",
        "adc",
        "repercussao geral",
        "clausula petrea",
        "controle de constitucionalidade",
        "federativ",
        "mandado de injuncao",
    ),
    "Direito Administrativo": (
        "administrativ",
        "servidor publico",
        "licitac",
        "improbidade",
        "concurso publico",
        "poder de policia",
        "concessao",
        "desapropriac",
        "agente publico",
        "erario",
    ),
    "Direito Processual Civil": (
        "processual civil",
        "codigo de processo civil",
        "cpc",
        "coisa julgada",
        "litisconsorcio",
        "tutela provisoria",
        "cumprimento de sentenca",
        "agravo de instrumento",
        "competencia",
        "peticao inicial",
    ),
    "Direito Tributário": (
        "tributar",
        "imposto",
        "icms",
        "iss",
        "ipi",
        "iptu",
        "contribuicao social",
        "credito tributario",
        "lancamento",
        "isencao",
        "fisco",
    ),
    "Direito Penal": (
        "penal",
        "crime",
        "dosimetria",
        "pena",
        "tipicidade",
        "dolo",
        "homicidio",
        "furto",
        "roubo",
        "delito",
        "reu",
    ),
    "Direito Financeiro": (
        "financeir",
        "orcament",
        "responsabilidade fiscal",
        "precatorio",
        "despesa publica",
        "receita publica",
        "credito adicional",
    ),
    "Direito Ambiental": (
        "ambiental",
        "meio ambiente",
        "licenciamento ambiental",
        "dano ambiental",
        "area de preservacao",
        "poluic",
        "reserva legal",
        "unidade de conservacao",
    ),
    "Direito Civil": (
        "civil",
        "contrato",
        "responsabilidade civil",
        "posse",
        "propriedade",
        "usucapiao",
        "sucessao",
        "familia",
        "dano moral",
        "obrigac",
    ),
    "Direito do Trabalho": (
        "trabalh",
        "clt",
        "empregado",
        "empregador",
        "vinculo empregaticio",
        "salario",
        "jornada",
        "rescisao",
        "verbas rescisorias",
    ),
    "Direito Processual do Trabalho": (
        "processual do trabalho",
        "reclamacao trabalhista",
        "justica do trabalho",
        "execucao trabalhista",
        "recurso ordinario",
        "tst",
    ),
    "Direito Previdenciário": (
        "previdenciar",
        "inss",
        "aposentadoria",
        "beneficio previdenciario",
        "auxilio-doenca",
        "pensao por morte",
        "salario de contribuicao",
        "rgps",
    ),
    "Direito Urbanístico": (
        "urbanistic",
        "plano diretor",
        "parcelamento do solo",
        "zoneamento",
        "estatuto da cidade",
        "uso do solo",
        "area urbana",
    ),
    "Direito Empresarial": (
        "empresarial",
        "falencia",
        "recuperacao judicial",
        "sociedade anonima",
        "titulo de credito",
        "propriedade industrial",
        "marca",
        "socio",
    ),
    "Direitos Difusos e Coletivos": (
        "difuso",
        "coletiv",
        "acao civil publica",
        "consumidor",
        "codigo de defesa do consumidor",
        "termo de ajustamento",
        "interesse coletivo",
    ),
    "Direito Econômico": (
        "economic",
        "cade",
        "concorrencia",
        "ordem economica",
        "cartel",
        "regulac",
        "agencia reguladora",
        "abuso do poder economico",
    ),
    "Direito Agrário": (
        "agrari",
        "reforma agraria",
        "imovel rural",
        "incra",
        "posse agraria",
        "funcao social da propriedade rural",
        "terra devoluta",
    ),
}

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
