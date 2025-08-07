# Imports padrão
import json
import os
from datetime import datetime
from typing import List, Dict, Any, Optional

# Imports de terceiros
import litellm
from pydantic import ValidationError

# Imports locais
from .llms import gemini_flash
from .log_utils import FlowLogger
from .models.base import QuesitoPergunta, QuesitoCriterio

# Configurar LiteLLM
litellm.set_verbose = False
os.environ["LITELLM_LOG"] = "ERROR"

# Configurações padrão para geração de quesitos
DEFAULT_LLM_CONFIG = {
    "temperature": 0.3,  # Baixa temperatura para consistência
    "max_tokens": 2000,
    "timeout": 30
}

class GeradorQuesitosLLM:
    """
    Gerador de quesitos específicos usando LLM.
    
    Analisa as perguntas geradas pelas crews anteriores e cria
    quesitos de avaliação contextualizados e relevantes.
    """
    
    def __init__(self, logger: Optional[FlowLogger] = None):
        """
        Inicializa o gerador.
        
        Args:
            logger: Logger para rastreamento (criado automaticamente se não fornecido)
        """
        self.logger = logger or FlowLogger()
        
        # Usar configuração centralizada do llms.py
        self.llm_config = gemini_flash
        self.model = self.llm_config.model
        self.api_base = self.llm_config.base_url
        self.api_key = self.llm_config.api_key
        
        if not self.api_key:
            raise ValueError("OPENROUTER_API_KEY não encontrada nas variáveis de ambiente")
    
    def gerar_quesitos_via_llm(
        self, 
        perguntas: List[str], 
        disciplina: str,
        texto_apoio: Optional[str] = None
    ) -> List[QuesitoPergunta]:
        """
        Gera quesitos específicos para cada pergunta usando LLM.
        
        Args:
            perguntas: Lista de perguntas da questão
            disciplina: Disciplina jurídica
            texto_apoio: Texto de apoio da questão (opcional)
            
        Returns:
            Lista com exatamente 2 quesitos específicos (fixo)
        """
        try:
            self.logger.info(f"Gerando quesitos via LLM para {len(perguntas)} perguntas")
            
            # Construir prompt
            prompt = self._construir_prompt(perguntas, disciplina, texto_apoio)
            
            # Chamar LLM
            response = litellm.completion(
                model=self.model,
                api_base=self.api_base,
                api_key=self.api_key,
                messages=[
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                **DEFAULT_LLM_CONFIG
            )
            
            # Extrair resposta
            content = response.choices[0].message.content
            self.logger.debug(f"Resposta do LLM: {content}")
            
            # Processar resposta
            quesitos = self._processar_resposta_llm(content, perguntas)
            
            self.logger.info(f"Gerados {len(quesitos)} quesitos via LLM")
            return quesitos
            
        except Exception as e:
            self.logger.error(f"Erro na geração de quesitos via LLM: {str(e)}")
            # Fallback para quesitos genéricos
            return self._gerar_quesitos_fallback(perguntas, disciplina)
    
    def _construir_prompt(
        self, 
        perguntas: List[str], 
        disciplina: str,
        texto_apoio: Optional[str] = None
    ) -> str:
        """
        Constrói o prompt para o LLM.
        
        Args:
            perguntas: Lista de perguntas
            disciplina: Disciplina jurídica
            texto_apoio: Texto de apoio (opcional)
            
        Returns:
            Prompt estruturado para o LLM
        """
        contexto = f"Disciplina: {disciplina}\n"
        if texto_apoio:
            contexto += f"Contexto: {texto_apoio[:300]}...\n"
        
        perguntas_texto = ""
        for i, pergunta in enumerate(perguntas, 1):
            perguntas_texto += f"Pergunta {i}: {pergunta}\n"
        
        prompt = f"""Você é um especialista em avaliação jurídica para concursos orais.

Baseado nas perguntas abaixo sobre {disciplina}, gere quesitos específicos de avaliação.

PERGUNTAS:
{perguntas_texto}

{contexto}

FORMATO DE RESPOSTA OBRIGATÓRIO:
{{
  "quesitos": [
    {{
      "pergunta_relacionada": "Cópia da pergunta",
      "quesitos_avaliacao": [
        {{
          "conceito_0": "Nível mais baixo do quesito, apresentando falhas grotescas ou ausência total",
          "conceito_1": "Nível intermediário, com falhas de estrutura ou lógica",
          "conceito_2": "Nível médio, com falhas de estrutura ou lógica"
        }}
      ]
    }},
    {{
      "pergunta_relacionada": "Cópia da pergunta",
      "quesitos_avaliacao": [
        {{
          "conceito_0": "Nível mais baixo do quesito, apresentando falhas grotescas ou ausência total",
          "conceito_1": "Nível intermediário, com falhas de estrutura ou lógica",
          "conceito_2": "Nível médio, com falhas de estrutura ou lógica"
        }}
      ]
    }}
  ]
}}

Retorne APENAS o JSON, sem explicações adicionais."""

        return prompt
    
    def _processar_resposta_llm(
        self, 
        content: str, 
        perguntas: List[str]
    ) -> List[QuesitoPergunta]:
        """
        Processa a resposta do LLM e converte para modelos Pydantic.
        
        Args:
            content: Resposta do LLM
            perguntas: Lista de perguntas originais
            
        Returns:
            Lista de QuesitoPergunta validados
        """
        try:
            # Extrair JSON da resposta
            json_data = self._extrair_json_de_texto(content)
            
            if not json_data or "quesitos" not in json_data:
                raise ValueError("Formato de resposta inválido")
            
            quesitos_data = json_data["quesitos"]
            
            # Garantir que temos exatamente 2 quesitos (fixo)
            if len(quesitos_data) != 2:
                self.logger.warning(f"Número de quesitos ({len(quesitos_data)}) diferente de 2 (fixo)")
                # Ajustar para exatamente 2
                if len(quesitos_data) < 2:
                    quesitos_data.extend(self._gerar_quesitos_extras(2 - len(quesitos_data)))
                else:
                    quesitos_data = quesitos_data[:2]
            
            # Converter para modelos Pydantic
            quesitos = []
            for quesito_data in quesitos_data:
                try:
                    quesito = QuesitoPergunta.model_validate(quesito_data)
                    quesitos.append(quesito)
                except ValidationError as e:
                    self.logger.warning(f"Erro de validação em quesito: {e}")
                    # Criar quesito genérico
                    quesito_generico = self._criar_quesito_generico(len(quesitos) + 1)
                    quesitos.append(quesito_generico)
            
            return quesitos
            
        except Exception as e:
            self.logger.error(f"Erro ao processar resposta do LLM: {str(e)}")
            raise
    
    def _extrair_json_de_texto(self, texto: str) -> Optional[Dict[str, Any]]:
        """
        Extrai JSON de um texto que pode conter outros elementos.
        
        Args:
            texto: Texto contendo JSON
            
        Returns:
            Dicionário extraído ou None se não encontrar
        """
        try:
            # Tentar parse direto
            return json.loads(texto.strip())
        except json.JSONDecodeError:
            try:
                # Procurar por JSON entre chaves
                start = texto.find('{')
                end = texto.rfind('}') + 1
                if start != -1 and end > start:
                    json_str = texto[start:end]
                    return json.loads(json_str)
            except json.JSONDecodeError:
                pass
        
        return None
    
    def _gerar_quesitos_fallback(
        self, 
        perguntas: List[str], 
        disciplina: str
    ) -> List[QuesitoPergunta]:
        """
        Gera exatamente 2 quesitos genéricos em caso de falha do LLM.
        
        Args:
            perguntas: Lista de perguntas (ignorada, sempre gera 2)
            disciplina: Disciplina jurídica
            
        Returns:
            Lista com exatamente 2 quesitos genéricos
        """
        self.logger.warning("Usando quesitos genéricos de fallback (fixo: 2 quesitos)")
        
        quesitos = []
        for i in range(2):  # Sempre exatamente 2 quesitos
            quesito = QuesitoPergunta(
                pergunta_relacionada=f"Analise a capacidade de responder à questão {i+1} sobre {disciplina}",
                quesitos_avaliacao=[
                    QuesitoCriterio(
                        conceito_0="Nível mais baixo do quesito, apresentando falhas grotescas ou ausência total",
                        conceito_1="Nível intermediário, com falhas de estrutura ou lógica",
                        conceito_2="Nível médio, com falhas de estrutura ou lógica",
                        conceito_3="Nível alto, demonstrando excelente conhecimento e domínio técnico"
                    )
                ]
            )
            quesitos.append(quesito)
        
        return quesitos
    
    def _gerar_quesitos_extras(self, quantidade: int) -> List[Dict[str, Any]]:
        """
        Gera quesitos extras quando o LLM retorna menos quesitos que o necessário.
        
        Args:
            quantidade: Número de quesitos extras a gerar
            
        Returns:
            Lista de dicionários com quesitos
        """
        quesitos_extras = []
        for i in range(quantidade):
            quesito = {
                "pergunta_relacionada": f"Analise conhecimento complementar {i+1}",
                "quesitos_avaliacao": [
                    {
                        "conceito_0": "Conhecimento insuficiente ou inadequado",
                        "conceito_1": "Conhecimento básico com análise superficial",
                        "conceito_2": "Conhecimento satisfatório com análise adequada"
                    }
                ]
            }
            quesitos_extras.append(quesito)
        
        return quesitos_extras
    
    def _criar_quesito_generico(self, numero: int) -> QuesitoPergunta:
        """
        Cria um quesito genérico para casos de erro.
        
        Args:
            numero: Número do quesito
            
        Returns:
            QuesitoPergunta genérico
        """
        return QuesitoPergunta(
            pergunta_relacionada=f"Analise a avaliação geral da pergunta {numero}",
            quesitos_avaliacao=[
                QuesitoCriterio(
                    conceito_0="Resposta inadequada ou incorreta com conhecimento insuficiente",
                    conceito_1="Resposta parcialmente correta com conhecimento básico",
                    conceito_2="Resposta correta e adequada com conhecimento completo"
                )
            ]
        )


# Função auxiliar para uso direto
def gerar_quesitos_via_llm(
    perguntas: List[str], 
    disciplina: str,
    texto_apoio: Optional[str] = None,
    logger: Optional[FlowLogger] = None
) -> List[QuesitoPergunta]:
    """
    Função auxiliar para gerar quesitos via LLM.
    
    Args:
        perguntas: Lista de perguntas
        disciplina: Disciplina jurídica
        texto_apoio: Texto de apoio (opcional)
        logger: Logger (opcional)
        
    Returns:
        Lista de quesitos gerados
    """
    gerador = GeradorQuesitosLLM(logger)
    return gerador.gerar_quesitos_via_llm(perguntas, disciplina, texto_apoio) 