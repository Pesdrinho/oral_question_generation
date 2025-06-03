"""
Exemplo de ferramenta customizada para demonstração.

Esta é uma ferramenta de exemplo que mostra como criar
ferramentas personalizadas para o sistema CrewAI.
"""

from typing import Type

try:
    from crewai.tools import BaseTool
    CREWAI_AVAILABLE = True
except ImportError:
    CREWAI_AVAILABLE = False

from pydantic import BaseModel, Field


class CustomToolInput(BaseModel):
    """Input schema para a ferramenta customizada."""
    argument: str = Field(..., description="Argumento de entrada para processamento.")


if CREWAI_AVAILABLE:
    class CustomTool(BaseTool):
        """
        Ferramenta customizada de exemplo.
        
        Esta é uma implementação de exemplo que demonstra como criar
        ferramentas personalizadas para agentes CrewAI.
        """
        
        name: str = "Custom Example Tool"
        description: str = (
            "Ferramenta de exemplo para demonstrar como criar ferramentas personalizadas. "
            "Processa texto de entrada e retorna uma resposta formatada."
        )
        args_schema: Type[BaseModel] = CustomToolInput

        def _run(self, argument: str = None, **kwargs) -> str:
            """
            Executa a ferramenta com o argumento fornecido.
            
            Args:
                argument: Texto de entrada para processamento
                **kwargs: Argumentos adicionais (para compatibilidade)
                
            Returns:
                Resposta processada
            """
            # Tratamento robusto do input
            if not argument:
                # Tentar extrair argument de kwargs se não foi fornecido diretamente
                if 'argument' in kwargs:
                    argument = kwargs['argument']
                elif len(kwargs) == 1:
                    # Se há apenas um argumento, assumir que é o argument
                    argument = list(kwargs.values())[0]
                else:
                    return "Erro: Argumento não fornecido ou inválido."
            
            # Validar e limpar o argument
            if not isinstance(argument, str):
                # Se o argument não é string, tentar convertê-lo
                if hasattr(argument, 'get') and 'description' in argument:
                    # Se é um dict com description, usar essa
                    argument = str(argument.get('description', ''))
                else:
                    argument = str(argument)
            
            # Verificar se o argument não está vazio após limpeza
            argument = argument.strip()
            if not argument:
                return "Erro: Argumento vazio após processamento."
            
            # Implementação de exemplo
            processed_text = f"Processado: {argument.upper()}"
            return f"✅ Ferramenta customizada executada com sucesso!\nResultado: {processed_text}"

else:
    # Classe dummy se CrewAI não estiver disponível
    class CustomTool:
        def __init__(self, *args, **kwargs):
            raise ImportError("CrewAI não está disponível. Instale com: pip install crewai")
