# Imports padrão
import json
import os
import re
from typing import List, Dict, Any, Optional

# Imports de terceiros
import litellm

# Imports locais
from .config import DEFAULT_LLM_TEMPERATURE, DEFAULT_MAX_TOKENS, get_llm
from .log_utils.flow_logger import FlowLogger
from .models.base import QuesitoPergunta, QuesitoCriterio
from .utils.citation_validator import extrair_citacoes

# Configurar LiteLLM
litellm.set_verbose = False
os.environ["LITELLM_LOG"] = "ERROR"

# Configurações padrão para geração de quesitos
DEFAULT_LLM_CONFIG = {
    "temperature": DEFAULT_LLM_TEMPERATURE,
    "max_tokens": DEFAULT_MAX_TOKENS,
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
        self.llm_config = get_llm("gemini_flash")
        self.model = self.llm_config.model
        self.api_base = self.llm_config.base_url
        self.api_key = self.llm_config.api_key
        
        if not self.api_key:
            raise ValueError("OPENROUTER_API_KEY não encontrada nas variáveis de ambiente")
    
    def gerar_quesitos_via_llm(
        self, 
        perguntas: List[str], 
        disciplina: str,
        texto_apoio: Optional[str] = None,
        padrao_resposta: Optional[str] = None,
        documento_ancora: Optional[str] = None,
        conteudo_ancora: Optional[str] = None,
    ) -> List[QuesitoPergunta]:
        """
        Gera quesitos específicos para cada pergunta usando LLM.
        
        Faz uma chamada separada para cada pergunta garantindo exatamente 
        1 quesito por pergunta (total: 2 quesitos para 2 perguntas).
        
        Args:
            perguntas: Lista de perguntas da questão (sempre 2)
            disciplina: Disciplina jurídica
            texto_apoio: Texto de apoio da questão (opcional)
            padrao_resposta: Espelho produzido pela Answer Crew (opcional)
            documento_ancora: Identificação do documento-base (opcional)
            conteudo_ancora: Trecho recuperado do documento-base (opcional)
            
        Returns:
            Lista com exatamente 2 quesitos específicos (1 por pergunta)
        """
        quesitos_gerados = []
        
        # Garantir que sempre temos exatamente 2 perguntas
        perguntas_processadas = perguntas[:2] if len(perguntas) >= 2 else perguntas + [""] * (2 - len(perguntas))
        
        self.logger.info(f"Gerando quesitos para {len(perguntas_processadas)} perguntas")
        
        # Gerar um quesito para cada pergunta separadamente
        for i, pergunta in enumerate(perguntas_processadas, 1):
            try:
                if pergunta.strip():  # Se a pergunta não está vazia
                    quesito = self._gerar_quesito_individual(
                        pergunta=pergunta,
                        disciplina=disciplina,
                        numero=i,
                        texto_apoio=texto_apoio,
                        padrao_resposta=padrao_resposta,
                        documento_ancora=documento_ancora,
                        conteudo_ancora=conteudo_ancora,
                    )
                else:
                    # Pergunta vazia - gerar quesito genérico
                    quesito = self._criar_quesito_generico(i, disciplina)
                
                quesitos_gerados.append(quesito)
                self.logger.info(f"Quesito {i} gerado com sucesso")
                
            except Exception as e:
                self.logger.error(f"Erro ao gerar quesito {i}: {str(e)}")
                # Fallback para quesito genérico
                quesito_fallback = self._criar_quesito_generico(i, disciplina)
                quesitos_gerados.append(quesito_fallback)
        
        # Garantir que sempre retornamos exatamente 2 quesitos
        while len(quesitos_gerados) < 2:
            quesito_extra = self._criar_quesito_generico(len(quesitos_gerados) + 1, disciplina)
            quesitos_gerados.append(quesito_extra)
        
        return quesitos_gerados[:2]  # Garantir máximo de 2
    
    def _gerar_quesito_individual(
        self, 
        pergunta: str, 
        disciplina: str, 
        numero: int,
        texto_apoio: Optional[str] = None,
        padrao_resposta: Optional[str] = None,
        documento_ancora: Optional[str] = None,
        conteudo_ancora: Optional[str] = None,
    ) -> QuesitoPergunta:
        """
        Gera um quesito individual para uma pergunta específica.
        
        Args:
            pergunta: Pergunta específica
            disciplina: Disciplina jurídica
            numero: Número da pergunta
            texto_apoio: Texto de apoio (opcional)
            padrao_resposta: Espelho produzido pela Answer Crew (opcional)
            documento_ancora: Identificação do documento-base (opcional)
            conteudo_ancora: Trecho recuperado do documento-base (opcional)
            
        Returns:
            QuesitoPergunta individual
        """
        # Construir prompt simplificado para pergunta individual
        prompt = self._construir_prompt_individual(
            pergunta=pergunta,
            disciplina=disciplina,
            numero=numero,
            texto_apoio=texto_apoio,
            padrao_resposta=padrao_resposta,
            documento_ancora=documento_ancora,
            conteudo_ancora=conteudo_ancora,
        )
        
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
        
        # Processar resposta individual
        quesito = self._processar_resposta_individual(content, pergunta, numero, disciplina)

        quesito = self._sanitizar_quesito_por_lastro(
            quesito=quesito,
            pergunta=pergunta,
            numero=numero,
            disciplina=disciplina,
            texto_apoio=texto_apoio,
            padrao_resposta=padrao_resposta,
            documento_ancora=documento_ancora,
            conteudo_ancora=conteudo_ancora,
        )
        
        return quesito
    
    def _construir_prompt_individual(
        self, 
        pergunta: str, 
        disciplina: str, 
        numero: int,
        texto_apoio: Optional[str] = None,
        padrao_resposta: Optional[str] = None,
        documento_ancora: Optional[str] = None,
        conteudo_ancora: Optional[str] = None,
    ) -> str:
        """
        Constrói prompt simplificado para uma pergunta individual.
        
        Args:
            pergunta: Pergunta específica
            disciplina: Disciplina jurídica
            numero: Número da pergunta
            texto_apoio: Texto de apoio (opcional)
            padrao_resposta: Espelho produzido pela Answer Crew (opcional)
            documento_ancora: Identificação do documento-base (opcional)
            conteudo_ancora: Trecho recuperado do documento-base (opcional)
            
        Returns:
            Prompt estruturado para o LLM
        """
        contexto = f"Disciplina: {disciplina}\n"
        if texto_apoio:
            contexto += f"Texto de apoio: {texto_apoio[:800]}...\n"
        if documento_ancora:
            contexto += f"Documento-base obrigatório: {documento_ancora[:500]}\n"
        if conteudo_ancora:
            contexto += f"Trecho recuperado do documento-base: {conteudo_ancora[:2200]}...\n"
        if padrao_resposta:
            contexto += f"Padrão de resposta gerado: {padrao_resposta[:2200]}...\n"
        
        prompt = f"""Você é um especialista em avaliação jurídica para concursos orais.

Crie UM quesito específico de avaliação para a pergunta abaixo sobre {disciplina}:

PERGUNTA {numero}: {pergunta}

{contexto}

REGRA CRÍTICA DE CONTENÇÃO DOCUMENTAL:
- O quesito deve avaliar SOMENTE o que pode ser sustentado pelo documento-base,
  pelo trecho recuperado e pelo padrão de resposta acima.
- NÃO exija artigos, emendas constitucionais, ADIs, ADPFs, REs, REsps, súmulas,
  temas, precedentes, doutrina, teorias ou regimes jurídicos que não apareçam
  expressamente no material fornecido.
- Conceito 3 e conceito 4 devem indicar maior precisão, organização, fidelidade
  ao documento-base e aplicação ao caso. Eles NÃO podem acrescentar novas fontes
  ou fundamentos externos.
- Se a pergunta for ampla, o critério deve restringir a avaliação aos limites
  do documento-base e do padrão de resposta.

FORMATO DE RESPOSTA OBRIGATÓRIO (apenas JSON):
{{
  "quesito_variavel": "Descrição clara do que será avaliado nesta pergunta específica",
  "criterios": {{
    "conceito_0": "Nível mais baixo - ausência total ou falhas grotescas",
    "conceito_1": "Nível baixo - conhecimento superficial com falhas",
    "conceito_2": "Nível médio - conhecimento adequado com algumas imprecisões",
    "conceito_3": "Nível alto - excelente conhecimento e domínio técnico",
    "conceito_4": "Nível excelente - conhecimento avançado e análise exemplar"
  }}
}}

Retorne APENAS o JSON, sem explicações."""
        
        return prompt

    def _normalizar_lastro(self, texto: str) -> str:
        """Normaliza texto para comparação simples de citações."""
        return re.sub(r"[\s\.\-/º°]+", "", (texto or "").lower())

    def _sanitizar_quesito_por_lastro(
        self,
        quesito: QuesitoPergunta,
        pergunta: str,
        numero: int,
        disciplina: str,
        texto_apoio: Optional[str] = None,
        padrao_resposta: Optional[str] = None,
        documento_ancora: Optional[str] = None,
        conteudo_ancora: Optional[str] = None,
    ) -> QuesitoPergunta:
        """
        Evita que o quesito exija citações ausentes no material fornecido.

        A geração continua LLM-based, mas uma checagem determinística simples
        troca o quesito por uma versão conservadora quando aparecem referências
        jurídicas não lastreadas.
        """
        dados = quesito.model_dump()
        texto_quesito = json.dumps(dados, ensure_ascii=False)
        citacoes = extrair_citacoes(texto_quesito)
        if not citacoes:
            return quesito

        lastro = "\n".join(
            parte or ""
            for parte in (
                pergunta,
                texto_apoio,
                padrao_resposta,
                documento_ancora,
                conteudo_ancora,
            )
        )
        lastro_normalizado = self._normalizar_lastro(lastro)
        citacoes_sem_lastro = [
            citacao.texto_original
            for citacao in citacoes
            if citacao.texto_normalizado not in lastro_normalizado
        ]

        if not citacoes_sem_lastro:
            return quesito

        self.logger.warning(
            f"Quesito {numero} continha citações sem lastro "
            f"({', '.join(citacoes_sem_lastro[:5])}). "
            "Substituindo por quesito conservador."
        )
        return self._criar_quesito_conservador(pergunta, numero, disciplina)

    def _criar_quesito_conservador(
        self,
        pergunta: str,
        numero: int,
        disciplina: str,
    ) -> QuesitoPergunta:
        """Cria quesito específico sem exigir fontes externas."""
        pergunta_resumida = " ".join((pergunta or "").split())[:220]
        return QuesitoPergunta(
            quesito_variavel=(
                f"Avalie a resposta à pergunta {numero} em {disciplina}, "
                f"nos limites do documento-base e do caso apresentado: {pergunta_resumida}"
            ),
            criterios=QuesitoCriterio(
                conceito_0=(
                    "Resposta ausente, desconectada do caso ou baseada em fundamentos "
                    "externos incompatíveis com o documento-base."
                ),
                conceito_1=(
                    "Resposta superficial, com baixa aderência ao documento-base ou "
                    "com extrapolações relevantes de escopo."
                ),
                conceito_2=(
                    "Resposta adequada, fiel ao documento-base e ao caso, ainda que "
                    "com organização ou profundidade limitadas."
                ),
                conceito_3=(
                    "Resposta precisa e bem estruturada, aplicando corretamente o "
                    "conteúdo documentado ao caso sem exigir fontes externas."
                ),
                conceito_4=(
                    "Resposta exemplar, completa nos limites do documento-base, com "
                    "raciocínio claro, fiel ao recorte documental e sem extrapolações."
                ),
            ),
        )
    
    def _processar_resposta_individual(
        self, 
        content: str, 
        pergunta: str, 
        numero: int, 
        disciplina: str
    ) -> QuesitoPergunta:
        """
        Processa resposta do LLM para uma pergunta individual.
        
        Args:
            content: Resposta do LLM
            pergunta: Pergunta original
            numero: Número da pergunta
            disciplina: Disciplina
            
        Returns:
            QuesitoPergunta validado
        """
        try:
            # Extrair JSON da resposta
            json_data = self._extrair_json_de_texto(content)
            
            if not json_data:
                raise ValueError("JSON não encontrado na resposta")
            
            # Validar campos obrigatórios
            if "quesito_variavel" not in json_data or "criterios" not in json_data:
                raise ValueError("Campos obrigatórios ausentes")
            
            # Converter para modelo Pydantic
            quesito = QuesitoPergunta.model_validate(json_data)
            return quesito
            
        except Exception as e:
            self.logger.warning(f"Erro ao processar resposta LLM para pergunta {numero}: {str(e)}")
            # Retornar quesito genérico em caso de erro
            return self._criar_quesito_generico(numero, disciplina)
    
    def _criar_quesito_generico(self, numero: int, disciplina: str) -> QuesitoPergunta:
        """
        Cria um quesito genérico para casos de erro ou pergunta vazia.
        
        Args:
            numero: Número do quesito
            disciplina: Disciplina jurídica
            
        Returns:
            QuesitoPergunta genérico
        """
        return QuesitoPergunta(
            quesito_variavel=f"Avalie a capacidade de responder à questão {numero} sobre {disciplina}",
            criterios=QuesitoCriterio(
                conceito_0="Ausência total ou resposta completamente inadequada",
                conceito_1="Conhecimento superficial com falhas significativas",
                conceito_2="Conhecimento adequado com algumas imprecisões",
                conceito_3="Excelente conhecimento e domínio técnico completo",
                conceito_4="Conhecimento excepcional com análise exemplar"
            )
        )
    
    def _gerar_quesitos_fallback(
        self, 
        perguntas: List[str], 
        disciplina: str
    ) -> List[QuesitoPergunta]:
        """
        Gera exatamente 2 quesitos genéricos em caso de falha do LLM.
        
        Args:
            perguntas: Lista de perguntas (sempre gera 2)
            disciplina: Disciplina jurídica
            
        Returns:
            Lista com exatamente 2 quesitos genéricos
        """
        quesitos = []
        for i in range(2):  # Sempre exatamente 2 quesitos
            quesito = self._criar_quesito_generico(i + 1, disciplina)
            quesitos.append(quesito)
        
        return quesitos
    
    # Manter método _extrair_json_de_texto inalterado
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
    



# Função auxiliar para uso direto
def gerar_quesitos_via_llm(
    perguntas: List[str], 
    disciplina: str,
    texto_apoio: Optional[str] = None,
    padrao_resposta: Optional[str] = None,
    documento_ancora: Optional[str] = None,
    conteudo_ancora: Optional[str] = None,
    logger: Optional[FlowLogger] = None
) -> List[QuesitoPergunta]:
    """
    Função auxiliar para gerar quesitos via LLM.
    
    Args:
        perguntas: Lista de perguntas
        disciplina: Disciplina jurídica
        texto_apoio: Texto de apoio (opcional)
        padrao_resposta: Espelho produzido pela Answer Crew (opcional)
        documento_ancora: Identificação do documento-base (opcional)
        conteudo_ancora: Trecho recuperado do documento-base (opcional)
        logger: Logger (opcional)
        
    Returns:
        Lista de quesitos gerados
    """
    gerador = GeradorQuesitosLLM(logger)
    return gerador.gerar_quesitos_via_llm(
        perguntas=perguntas,
        disciplina=disciplina,
        texto_apoio=texto_apoio,
        padrao_resposta=padrao_resposta,
        documento_ancora=documento_ancora,
        conteudo_ancora=conteudo_ancora,
    )
