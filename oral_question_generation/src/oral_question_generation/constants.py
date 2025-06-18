"""
Constantes do sistema de geração de questões jurídicas.

Este módulo centraliza todas as constantes utilizadas
no sistema para facilitar manutenção e configuração.
"""

# Mapeamento de disciplinas jurídicas
MATERIAS = {
    "Direito Constitucional": "45f88f55c75ad199792acf683fa8b616",
    "Direito Administrativo": "7ec8a50a26280d8eca9b69bd4b961c88",
    "Direito Processual Civil": "c8e9d1f80e384587bc4a2597f1d11c79", 
    "Direito Tributário": "9b02a36d166453f20a5804420ca7e712",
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
}

# Lista de opções de matérias disponíveis
MATERIAS_OPCOES = list(MATERIAS.keys())

# Configurações padrão do sistema
DEFAULT_CONFIG = {
    "nivel_complexidade": "intermediário",
    "numero_perguntas": 2,
    "incluir_jurisprudencia": True,
    "ambiente": "dev",
    "timeout_crew": 300,  # 5 minutos
    "max_tokens": 4000,
    "temperatura": 0.7
}

# Níveis de complexidade válidos
NIVEIS_COMPLEXIDADE = ["básico", "intermediário", "avançado"]

# Tipos de texto de apoio
TIPOS_TEXTO_APOIO = [
    "situação hipotética",
    "texto doutrinário", 
    "evento contextualizador",
    "caso concreto",
    "análise jurisprudencial"
]

# Status de execução
STATUS_EXECUCAO = {
    "PENDING": "pending",
    "RUNNING": "running", 
    "COMPLETED": "completed",
    "FAILED": "failed",
    "SKIPPED": "skipped"
}

# Tipos de crew
CREW_TYPES = {
    "QUESTION": "question",
    "ANSWER": "answer",
    "FORMATTER": "formatter"
}

# Configurações de logging
LOG_CONFIG = {
    "level": "INFO",
    "format": "%(asctime)s | %(levelname)-8s | %(name)s | %(funcName)s:%(lineno)d | %(message)s",
    "date_format": "%Y-%m-%d %H:%M:%S",
    "max_file_size": 10 * 1024 * 1024,  # 10MB
    "backup_count": 5
}

# Diretórios padrão
DEFAULT_DIRS = {
    "outputs": "outputs",
    "logs": "logs", 
    "intermediate": "logs/intermediate",
    "tests": "tests",
    "configs": "configs"
}

# Configurações de API
API_CONFIG = {
    "max_retries": 3,
    "retry_delay": 1.0,  # segundos
    "timeout": 30.0,     # segundos
    "rate_limit": 60     # requisições por minuto
}

# Configurações de validação
VALIDATION_CONFIG = {
    "min_perguntas": 1,
    "max_perguntas": 10,
    "min_texto_apoio_chars": 50,
    "max_texto_apoio_chars": 2000,
    "min_resposta_chars": 100,
    "max_resposta_chars": 5000,
    "min_score_qualidade": 0.0,
    "max_score_qualidade": 1.0
}

# Mapeamento de fontes jurídicas confiáveis
FONTES_JURIDICAS = {
    "tribunais_superiores": [
        "stf.jus.br",
        "stj.jus.br", 
        "tst.jus.br",
        "stm.jus.br"
    ],
    "tribunais_regionais": [
        "trf1.jus.br",
        "trf2.jus.br",
        "trf3.jus.br",
        "trf4.jus.br",
        "trf5.jus.br"
    ],
    "legislacao": [
        "planalto.gov.br",
        "senado.leg.br",
        "camara.leg.br"
    ],
    "doutrina": [
        "jus.com.br",
        "conjur.com.br",
        "migalhas.com.br"
    ]
}

# Templates de mensagens
MESSAGES = {
    "flow_started": "🚀 Fluxo iniciado para disciplina: {disciplina}",
    "flow_completed": "✅ Fluxo concluído com sucesso",
    "flow_failed": "❌ Falha na execução do fluxo: {error}",
    "crew_started": "🔄 Executando {crew_type} crew",
    "crew_completed": "✅ {crew_type} crew concluída",
    "crew_failed": "❌ Falha na {crew_type} crew: {error}",
    "validation_passed": "✅ Validação passou: {details}",
    "validation_failed": "❌ Validação falhou: {details}",
    "data_transfer": "📡 Transferindo dados: {source} → {target}",
    "file_saved": "💾 Arquivo salvo: {filepath}",
    "config_loaded": "⚙️ Configuração carregada: {config_name}"
}

# Configurações de ambiente
ENVIRONMENT_CONFIG = {
    "dev": {
        "debug": True,
        "save_intermediate": True,
        "log_level": "DEBUG",
        "mock_apis": False
    },
    "test": {
        "debug": True,
        "save_intermediate": False,
        "log_level": "INFO", 
        "mock_apis": True
    },
    "prod": {
        "debug": False,
        "save_intermediate": False,
        "log_level": "WARNING",
        "mock_apis": False
    }
}

# Scores e métricas padrão
METRICS_CONFIG = {
    "quality_thresholds": {
        "excellent": 0.9,
        "good": 0.75,
        "acceptable": 0.6,
        "poor": 0.4
    },
    "coverage_thresholds": {
        "complete": 0.95,
        "good": 0.8,
        "partial": 0.6,
        "incomplete": 0.4
    }
} 