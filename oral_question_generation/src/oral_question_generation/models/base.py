from datetime import datetime
from typing import Dict, List, Optional, Union
import re

# Imports de terceiros
from pydantic import BaseModel, Field, field_validator, model_validator

class QuesitoCriterio(BaseModel):
    """
    Representa os critérios de avaliação para um quesito específico.
    
    Cada quesito possui três conceitos de avaliação ordenados por qualidade:
    - conceito_0: Inadequado/Insuficiente
    - conceito_1: Parcialmente adequado
    - conceito_2: Plenamente adequado
    """
    conceito_0: str = Field(
        description="Conceito para desempenho inadequado/insuficiente",
        min_length=10,
        max_length=200
    )
    conceito_1: str = Field(
        description="Conceito para desempenho parcialmente adequado",
        min_length=10,
        max_length=200
    )
    conceito_2: str = Field(
        description="Conceito para desempenho plenamente adequado",
        min_length=10,
        max_length=200
    )
    
    @field_validator('conceito_0', 'conceito_1', 'conceito_2')
    @classmethod
    def validar_conceitos(cls, v: str) -> str:
        """Valida e normaliza os conceitos dos quesitos."""
        if not v or not v.strip():
            raise ValueError("Conceito não pode estar vazio")
        
        # Normalizar texto
        v = v.strip()
        
        # Validar que não contém apenas caracteres especiais
        if not re.search(r'[a-zA-ZÀ-ÿ]', v):
            raise ValueError("Conceito deve conter texto válido")
        
        # Validar que não é muito repetitivo
        words = v.lower().split()
        if len(words) > 2 and len(set(words)) / len(words) < 0.5:
            raise ValueError("Conceito muito repetitivo")
        
        return v
    
    @model_validator(mode='after')
    def validar_progressao_conceitos(self):
        """Valida que os conceitos seguem uma progressão lógica."""
        # Verificar que conceitos são diferentes
        if (self.conceito_0 == self.conceito_1 or 
            self.conceito_1 == self.conceito_2 or 
            self.conceito_0 == self.conceito_2):
            raise ValueError("Conceitos devem ser únicos e diferentes entre si")
        
        # Verificar palavras-chave de progressão
        conceito_0_lower = self.conceito_0.lower()
        conceito_2_lower = self.conceito_2.lower()
        
        # Conceito 0 deve indicar inadequação
        palavras_inadequacao = ['inadequad', 'insuficient', 'precári', 'ausência', 'erro']
        if not any(palavra in conceito_0_lower for palavra in palavras_inadequacao):
            # Aviso mas não erro crítico
            pass
        
        # Conceito 2 deve indicar adequação
        palavras_adequacao = ['adequad', 'satisfatóri', 'bom', 'preci', 'correto']
        if not any(palavra in conceito_2_lower for palavra in palavras_adequacao):
            # Aviso mas não erro crítico
            pass
        
        return self

class QuesitosFixos(BaseModel):
    """
    Conjunto de quesitos fixos para avaliação oral.
    
    Representa os 5 quesitos fundamentais aplicados em todas as questões:
    1. Argumentação jurídica
    2. Raciocínio lógico
    3. Comunicação oral
    4. Domínio do vernáculo
    5. Linguagem jurídica técnica
    """
    argumentacao: QuesitoCriterio = Field(
        description="Critérios para avaliação da argumentação jurídica"
    )
    raciocinio: QuesitoCriterio = Field(
        description="Critérios para avaliação do raciocínio lógico"
    )
    comunicacao: QuesitoCriterio = Field(
        description="Critérios para avaliação da comunicação oral"
    )
    vernaculo: QuesitoCriterio = Field(
        description="Critérios para avaliação do domínio do vernáculo"
    )
    linguagem_juridica: QuesitoCriterio = Field(
        description="Critérios para avaliação da linguagem jurídica técnica"
    )
    
    @model_validator(mode='after')
    def validar_integridade_quesitos(self):
        """Valida a integridade e consistência dos quesitos fixos."""
        quesitos_dict = {
            'argumentacao': self.argumentacao,
            'raciocinio': self.raciocinio,
            'comunicacao': self.comunicacao,
            'vernaculo': self.vernaculo,
            'linguagem_juridica': self.linguagem_juridica
        }
        
        # Verificar que todos os quesitos estão presentes
        for nome, quesito in quesitos_dict.items():
            if not quesito:
                raise ValueError(f"Quesito '{nome}' é obrigatório")
        
        # Verificar consistência temática (opcional, para qualidade)
        # Aqui poderia adicionar verificações específicas para cada quesito
        
        return self

class QuesitoPergunta(BaseModel):
    """
    Quesito específico gerado para uma pergunta individual.
    
    Complementa os quesitos fixos com critérios específicos
    para o conteúdo da pergunta.
    """
    pergunta_relacionada: str = Field(
        description="Pergunta à qual este quesito se refere",
        min_length=10,
        max_length=1000
    )
    criterio_especifico: str = Field(
        description="Critério específico de avaliação para esta pergunta",
        min_length=20,
        max_length=500
    )
    conceitos_avaliacao: List[str] = Field(
        description="Lista de conceitos ordenados para avaliação (0 a 2)",
        min_length=3,
        max_length=3
    )
    
    @field_validator('pergunta_relacionada')
    @classmethod
    def validar_pergunta(cls, v: str) -> str:
        """Valida formato e conteúdo da pergunta."""
        v = v.strip()
        
        if not v:
            raise ValueError("Pergunta relacionada não pode estar vazia")
        
        # Verificar que parece ser uma pergunta válida
        if not any(palavra in v.lower() for palavra in [
            'analise', 'explique', 'discorra', 'comente', 'avalie', 
            'determine', 'identifique', 'compare', '?'
        ]):
            raise ValueError("Texto deve ser uma pergunta ou comando de análise válido")
        
        return v
    
    @field_validator('criterio_especifico')
    @classmethod
    def validar_criterio(cls, v: str) -> str:
        """Valida o critério específico."""
        v = v.strip()
        
        if not v:
            raise ValueError("Critério específico não pode estar vazio")
        
        # Verificar que contém vocabulário jurídico/avaliativo
        palavras_esperadas = [
            'deve', 'demonstrar', 'conhecimento', 'análise', 'aplicação',
            'interpretação', 'fundamentação', 'articulação', 'legislação',
            'jurisprudência', 'doutrina', 'princípio', 'instituto'
        ]
        
        if not any(palavra in v.lower() for palavra in palavras_esperadas):
            # Aviso suave - pode ser critério válido mesmo sem essas palavras
            pass
        
        return v
    
    @field_validator('conceitos_avaliacao')
    @classmethod
    def validar_conceitos_avaliacao(cls, v: List[str]) -> List[str]:
        """Valida a lista de conceitos de avaliação."""
        if len(v) != 3:
            raise ValueError("Deve conter exatamente 3 conceitos de avaliação")
        
        # Normalizar e validar cada conceito
        conceitos_validados = []
        for i, conceito in enumerate(v):
            conceito = conceito.strip()
            if not conceito:
                raise ValueError(f"Conceito {i} não pode estar vazio")
            
            if len(conceito) < 10:
                raise ValueError(f"Conceito {i} muito curto (mínimo 10 caracteres)")
            
            if len(conceito) > 200:
                raise ValueError(f"Conceito {i} muito longo (máximo 200 caracteres)")
            
            conceitos_validados.append(conceito)
        
        # Verificar que são únicos
        if len(set(conceitos_validados)) != 3:
            raise ValueError("Conceitos de avaliação devem ser únicos")
        
        return conceitos_validados

class ReferenciaLegal(BaseModel):
    """
    Representa uma referência legal específica.
    
    Utilizada para documentar fontes jurídicas consultadas
    durante a geração da questão.
    """
    tipo: str = Field(
        description="Tipo de referência legal",
        pattern=r'^(constituição|lei|decreto|código|súmula|jurisprudência|doutrina|portaria|resolução)$'
    )
    numero: Optional[str] = Field(
        default=None,
        description="Número da norma ou identificação",
        max_length=50
    )
    artigo: Optional[str] = Field(
        default=None,
        description="Artigo específico referenciado",
        max_length=20
    )
    descricao: str = Field(
        description="Descrição do conteúdo da referência",
        min_length=10,
        max_length=200
    )
    
    @field_validator('numero')
    @classmethod
    def validar_numero(cls, v: Optional[str]) -> Optional[str]:
        """Valida formato do número da norma."""
        if v is None:
            return v
        
        v = v.strip()
        if not v:
            return None
        
        # Validar formato básico (números, pontos, barras, hífen)
        if not re.match(r'^[\d\.\-/]+$', v):
            raise ValueError("Número deve conter apenas dígitos, pontos, hífen e barras")
        
        return v
    
    @field_validator('artigo')
    @classmethod
    def validar_artigo(cls, v: Optional[str]) -> Optional[str]:
        """Valida formato do artigo."""
        if v is None:
            return v
        
        v = v.strip()
        if not v:
            return None
        
        # Validar formato típico de artigos
        if not re.match(r'^[\d\.\-,º°\s]*$', v):
            raise ValueError("Formato de artigo inválido")
        
        return v

class TopicoAvaliacao(BaseModel):
    """
    Representa um tópico de avaliação com seus subtópicos relacionados.
    
    Usado para estruturar os principais temas que devem ser
    abordados na resposta à questão.
    """
    topico_principal: str = Field(
        description="Tópico principal de avaliação",
        min_length=5,
        max_length=100
    )
    subtopicos: List[str] = Field(
        default_factory=list,
        description="Lista de subtópicos relacionados",
        max_length=20
    )
    peso_avaliativo: Optional[float] = Field(
        default=None,
        description="Peso deste tópico na avaliação (0.0 a 1.0)",
        ge=0.0,
        le=1.0
    )
    
    @field_validator('topico_principal')
    @classmethod
    def validar_topico_principal(cls, v: str) -> str:
        """Valida e normaliza o tópico principal."""
        v = v.strip()
        
        if not v:
            raise ValueError("Tópico principal não pode estar vazio")
        
        # Verificar formato adequado
        if not re.search(r'[a-zA-ZÀ-ÿ]', v):
            raise ValueError("Tópico deve conter texto válido")
        
        # Capitalizar primeira letra se necessário
        if v and v[0].islower():
            v = v[0].upper() + v[1:]
        
        return v
    
    @field_validator('subtopicos')
    @classmethod
    def validar_subtopicos(cls, v: List[str]) -> List[str]:
        """Valida e normaliza os subtópicos."""
        if not v:
            return []
        
        subtopicos_validados = []
        for subtopico in v:
            subtopico = subtopico.strip()
            
            if not subtopico:
                continue  # Pular vazios
            
            if len(subtopico) < 2:
                continue  # Pular muito curtos
            
            if len(subtopico) > 50:
                raise ValueError(f"Subtópico muito longo: {subtopico}")
            
            # Normalizar capitalização
            if subtopico[0].islower():
                subtopico = subtopico[0].upper() + subtopico[1:]
            
            subtopicos_validados.append(subtopico)
        
        # Remover duplicatas preservando ordem
        subtopicos_unicos = []
        for subtopico in subtopicos_validados:
            if subtopico.lower() not in [s.lower() for s in subtopicos_unicos]:
                subtopicos_unicos.append(subtopico)
        
        return subtopicos_unicos
    
    @model_validator(mode='after')
    def validar_consistencia_topico(self):
        """Valida consistência entre tópico principal e subtópicos."""
        if self.subtopicos:
            # Verificar que subtópicos são relacionados ao tópico principal
            topico_lower = self.topico_principal.lower()
            
            # Lista de palavras conectoras que devem aparecer
            palavras_topico = set(topico_lower.split())
            
            # Pelo menos um subtópico deve compartilhar contexto
            contexto_compartilhado = False
            for subtopico in self.subtopicos:
                palavras_subtopico = set(subtopico.lower().split())
                if palavras_topico.intersection(palavras_subtopico):
                    contexto_compartilhado = True
                    break
            
            # Aviso suave se não há contexto compartilhado
            if not contexto_compartilhado:
                # Poderia logar um warning aqui
                pass
        
        return self

class PerguntaComResposta(BaseModel):
    """
    Representa uma pergunta com seu padrão de resposta correspondente.
    
    Usado para estruturar pares pergunta-resposta no sistema.
    """
    pergunta: str = Field(
        description="Texto da pergunta",
        min_length=10,
        max_length=1000
    )
    padrao_resposta: str = Field(
        description="Padrão de resposta esperado",
        min_length=50,
        max_length=5000
    )
    pontos_chave: List[str] = Field(
        default_factory=list,
        description="Pontos-chave que devem ser abordados na resposta",
        max_length=15
    )
    
    @field_validator('pergunta')
    @classmethod
    def validar_pergunta(cls, v: str) -> str:
        """Valida formato e conteúdo da pergunta."""
        v = v.strip()
        
        if not v:
            raise ValueError("Pergunta não pode estar vazia")
        
        # Verificar que parece ser uma pergunta ou instrução
        indicadores_pergunta = [
            '?', 'analise', 'explique', 'discorra', 'comente', 'avalie',
            'determine', 'identifique', 'compare', 'defina', 'caracterize'
        ]
        
        if not any(ind in v.lower() for ind in indicadores_pergunta):
            raise ValueError("Texto deve ser uma pergunta ou instrução válida")
        
        return v
    
    @field_validator('padrao_resposta')
    @classmethod
    def validar_padrao_resposta(cls, v: str) -> str:
        """Valida o padrão de resposta."""
        v = v.strip()
        
        if not v:
            raise ValueError("Padrão de resposta não pode estar vazio")
        
        # Verificar densidade de conteúdo
        palavras = v.split()
        if len(palavras) < 30:
            raise ValueError("Padrão de resposta muito curto (mínimo ~30 palavras)")
        
        # Verificar que contém vocabulário jurídico/educativo
        palavras_esperadas = [
            'deve', 'candidato', 'resposta', 'análise', 'conhecimento',
            'demonstrar', 'abordar', 'considerar', 'fundamentar'
        ]
        
        if not any(palavra in v.lower() for palavra in palavras_esperadas):
            # Aviso suave - pode ser válido sem essas palavras
            pass
        
        return v
    
    @field_validator('pontos_chave')
    @classmethod
    def validar_pontos_chave(cls, v: List[str]) -> List[str]:
        """Valida os pontos-chave da resposta."""
        if not v:
            return []
        
        pontos_validados = []
        for ponto in v:
            ponto = ponto.strip()
            
            if not ponto:
                continue
            
            if len(ponto) < 5:
                continue  # Muito curto
            
            if len(ponto) > 100:
                raise ValueError(f"Ponto-chave muito longo: {ponto}")
            
            pontos_validados.append(ponto)
        
        # Remover duplicatas
        pontos_unicos = []
        for ponto in pontos_validados:
            if ponto.lower() not in [p.lower() for p in pontos_unicos]:
                pontos_unicos.append(ponto)
        
        return pontos_unicos 