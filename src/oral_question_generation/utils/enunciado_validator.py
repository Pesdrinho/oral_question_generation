"""
Validador de Enunciado para Questões Jurídicas Orais.

Este módulo verifica se o enunciado (texto de apoio + perguntas) contém
termos proibidos que "respondem" a questão ou dão pistas de solução.

Uso:
    from oral_question_generation.utils.enunciado_validator import EnunciadoValidator
    
    validator = EnunciadoValidator()
    result = validator.validate(texto_apoio, perguntas)
    
    if not result.is_valid:
        print(f"Enunciado inválido: {result.reasons}")
"""

import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class ValidationResult:
    """Resultado da validação do enunciado."""
    is_valid: bool
    reasons: List[str] = field(default_factory=list)
    problematic_terms: List[Tuple[str, str]] = field(default_factory=list)
    
    def add_violation(self, term: str, context: str, reason: str):
        """Adiciona uma violação encontrada."""
        self.is_valid = False
        self.reasons.append(reason)
        self.problematic_terms.append((term, context))


class EnunciadoValidator:
    """
    Validador de enunciados para questões jurídicas orais.
    
    Verifica se o enunciado contém termos que:
    - Revelam a resposta
    - Citam dispositivos legais específicos
    - Mencionam jurisprudência específica
    - Dão pistas de solução
    """
    
    # Termos conectivos que indicam conclusão/resposta
    TERMOS_CONCLUSIVOS = [
        "portanto",
        "logo",
        "assim sendo",
        "desse modo",
        "dessa forma",
        "consequentemente",
        "por conseguinte",
        "destarte",
        "sendo assim",
    ]
    
    # Termos que indicam aplicação/configuração (dão resposta)
    TERMOS_APLICACAO = [
        "configura",
        "aplica-se",
        "incide",
        "caracteriza",
        "evidencia-se",
        "verifica-se",
        "resta configurado",
        "resta caracterizado",
        "deve-se aplicar",
        "cabe aplicar",
    ]
    
    # Expressões de referência normativa
    TERMOS_REFERENCIA = [
        "nos termos",
        "conforme",
        "segundo",
        "de acordo com",
        "à luz",
        "com base",
        "na forma",
        "consoante",
        "em conformidade",
    ]
    
    # Tribunais e órgãos
    TRIBUNAIS = [
        r"\bSTF\b",
        r"\bSTJ\b",
        r"\bTST\b",
        r"\bTSE\b",
        r"\bTRF\b",
        r"\bTJ[A-Z]{2}\b",
        r"\bTRT\b",
        r"\bTRE\b",
        "Supremo Tribunal",
        "Superior Tribunal",
        "Tribunal Superior",
        "Tribunal Regional",
    ]
    
    # Referências a dispositivos legais
    DISPOSITIVOS_LEGAIS = [
        r"\bart\.\s*\d+",
        r"\bartigo\s*\d+",
        r"§\s*\d+",
        r"\binciso\s+[IVXLCDM]+",
        r"\balínea\s+[a-z]",
        r"\bparágrafo\s+(único|\d+)",
    ]
    
    # Referências a jurisprudência
    JURISPRUDENCIA = [
        r"\bTema\s*\d+",
        r"\bsúmula\s*\d+",
        r"\bSúmula\s+(Vinculante\s+)?\d+",
        r"\bRE\s*\d+",
        r"\bREsp\s*\d+",
        r"\bADI\s*\d+",
        r"\bADC\s*\d+",
        r"\bADPF\s*\d+",
        r"\bHC\s*\d+",
        r"\bMS\s*\d+",
        r"\brecurso\s+extraordinário",
        r"\brecurso\s+especial",
        r"\brepercussão\s+geral",
        r"\brecursos?\s+repetitivos?",
    ]
    
    # Termos que indicam solução
    TERMOS_SOLUCAO = [
        "deve-se alegar",
        "o correto seria",
        "a solução é",
        "o candidato deve",
        "espera-se que",
        "a resposta correta",
        "mencione os",
        "indique os",
        "cite os",
        "aponte os",
    ]
    
    def __init__(self, strict_mode: bool = True):
        """
        Inicializa o validador.
        
        Args:
            strict_mode: Se True, aplica todas as regras. Se False, apenas as críticas.
        """
        self.strict_mode = strict_mode
        self._compile_patterns()
    
    def _compile_patterns(self):
        """Compila padrões regex para performance."""
        flags = re.IGNORECASE
        
        self.pattern_conclusivos = re.compile(
            r"\b(" + "|".join(self.TERMOS_CONCLUSIVOS) + r")\b", flags
        )
        
        self.pattern_aplicacao = re.compile(
            r"\b(" + "|".join(self.TERMOS_APLICACAO) + r")\b", flags
        )
        
        self.pattern_referencia = re.compile(
            r"\b(" + "|".join(self.TERMOS_REFERENCIA) + r")\b", flags
        )
        
        self.pattern_tribunais = re.compile(
            "(" + "|".join(self.TRIBUNAIS) + ")", flags
        )
        
        self.pattern_dispositivos = re.compile(
            "(" + "|".join(self.DISPOSITIVOS_LEGAIS) + ")", flags
        )
        
        self.pattern_jurisprudencia = re.compile(
            "(" + "|".join(self.JURISPRUDENCIA) + ")", flags
        )
        
        self.pattern_solucao = re.compile(
            r"\b(" + "|".join(self.TERMOS_SOLUCAO) + r")\b", flags
        )
    
    def validate(
        self, 
        texto_apoio: str, 
        perguntas: Optional[List[str]] = None
    ) -> ValidationResult:
        """
        Valida o enunciado completo (texto de apoio + perguntas).
        
        Args:
            texto_apoio: Texto de apoio da questão
            perguntas: Lista de perguntas (opcional)
            
        Returns:
            ValidationResult com status e motivos de rejeição
        """
        result = ValidationResult(is_valid=True)
        
        # Combinar texto para análise
        full_text = texto_apoio
        if perguntas:
            full_text += " " + " ".join(perguntas)
        
        # Validar cada categoria
        self._check_pattern(
            full_text, 
            self.pattern_dispositivos, 
            "dispositivo legal",
            "Enunciado não deve citar artigos de lei específicos",
            result
        )
        
        self._check_pattern(
            full_text, 
            self.pattern_tribunais, 
            "tribunal",
            "Enunciado não deve mencionar tribunais específicos",
            result
        )
        
        self._check_pattern(
            full_text, 
            self.pattern_jurisprudencia, 
            "jurisprudência",
            "Enunciado não deve citar súmulas, temas ou precedentes",
            result
        )
        
        self._check_pattern(
            full_text, 
            self.pattern_aplicacao, 
            "termo de aplicação",
            "Enunciado não deve usar termos que indicam a resposta",
            result
        )
        
        self._check_pattern(
            full_text, 
            self.pattern_solucao, 
            "indicação de solução",
            "Enunciado não deve indicar a solução esperada",
            result
        )
        
        if self.strict_mode:
            self._check_pattern(
                full_text, 
                self.pattern_conclusivos, 
                "termo conclusivo",
                "Evite termos conclusivos que sugerem resposta",
                result
            )
            
            # Verificar referências normativas no texto de apoio (não nas perguntas)
            self._check_pattern(
                texto_apoio, 
                self.pattern_referencia, 
                "referência normativa",
                "Evite expressões de referência a normas no texto de apoio",
                result
            )
        
        return result
    
    def _check_pattern(
        self, 
        text: str, 
        pattern: re.Pattern, 
        category: str,
        reason: str,
        result: ValidationResult
    ):
        """Verifica um padrão no texto e registra violações."""
        matches = pattern.finditer(text)
        for match in matches:
            # Extrair contexto (50 chars antes e depois)
            start = max(0, match.start() - 50)
            end = min(len(text), match.end() + 50)
            context = text[start:end]
            
            result.add_violation(
                term=match.group(),
                context=f"...{context}...",
                reason=f"{reason}: '{match.group()}'"
            )
    
    def validate_and_suggest(
        self, 
        texto_apoio: str, 
        perguntas: Optional[List[str]] = None
    ) -> Tuple[ValidationResult, List[str]]:
        """
        Valida e sugere correções para o enunciado.
        
        Args:
            texto_apoio: Texto de apoio da questão
            perguntas: Lista de perguntas (opcional)
            
        Returns:
            Tupla com (ValidationResult, lista de sugestões)
        """
        result = self.validate(texto_apoio, perguntas)
        suggestions = []
        
        if not result.is_valid:
            for term, context in result.problematic_terms:
                suggestion = self._get_suggestion(term)
                if suggestion:
                    suggestions.append(f"'{term}' → {suggestion}")
        
        return result, suggestions
    
    def _get_suggestion(self, term: str) -> Optional[str]:
        """Retorna sugestão de substituição para termo problemático."""
        term_lower = term.lower()
        
        # Sugestões para termos conclusivos
        if term_lower in ["portanto", "logo", "assim"]:
            return "Remova ou use: 'Diante disso, pergunta-se:'"
        
        # Sugestões para termos de aplicação
        if "configura" in term_lower:
            return "Descreva apenas os fatos, sem qualificar juridicamente"
        if "aplica-se" in term_lower:
            return "Remova - deixe para o candidato identificar a norma aplicável"
        
        # Sugestões para referências
        if term_lower.startswith("art"):
            return "Não cite artigos específicos no enunciado"
        if "súmula" in term_lower or "tema" in term_lower:
            return "Não cite jurisprudência específica no enunciado"
        if any(t in term_lower for t in ["stf", "stj", "tst"]):
            return "Não mencione tribunais específicos no enunciado"
        
        return "Considere remover este termo do enunciado"


def validate_enunciado(
    texto_apoio: str,
    perguntas: Optional[List[str]] = None,
    strict: bool = True
) -> ValidationResult:
    """
    Função de conveniência para validar enunciado.
    
    Args:
        texto_apoio: Texto de apoio da questão
        perguntas: Lista de perguntas
        strict: Usar modo estrito
        
    Returns:
        ValidationResult
    """
    validator = EnunciadoValidator(strict_mode=strict)
    return validator.validate(texto_apoio, perguntas)


