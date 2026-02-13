"""
Utilitários para chunking de documentos jurídicos.

Este módulo fornece classes para:
- Chunking baseado em Markdown (MarkdownChunker)
- Extração de metadados com LLM (MetadataExtractor)
"""

import os
import re
import json
from typing import List, Dict, Any, Optional, Tuple

try:
    import litellm
    from ..config.llm_config import gemini_flash
    LLM_AVAILABLE = True
    # Configurar LiteLLM
    litellm.set_verbose = False
    os.environ["LITELLM_LOG"] = "ERROR"
except ImportError as e:
    LLM_AVAILABLE = False
    gemini_flash = None
    litellm = None
    print(f"AVISO: Não foi possível importar LLMs: {e}")


class MetadataExtractor:
    """
    Extrai metadados de documentos jurídicos usando LLM via OpenRouter.
    
    Identifica dinamicamente:
    - Tipo do documento (lei, jurisprudencia, doutrina)
    - Área jurídica (Direito Civil, Direito Constitucional, etc.)
    - Tribunal (se aplicável)
    - Tema específico
    - Data (se disponível)
    """
    
    # Áreas jurídicas conhecidas
    AREAS_JURIDICAS = [
        "Direito Constitucional",
        "Direito Administrativo",
        "Direito Processual Civil",
        "Direito Tributário",
        "Direito Financeiro",
        "Direito Ambiental",
        "Direito Civil",
        "Direito do Trabalho",
        "Direito Processual do Trabalho",
        "Direito Previdenciário",
        "Direito Urbanístico",
        "Direito Empresarial",
        "Direitos Difusos e Coletivos",
        "Direito Econômico",
        "Direito Agrário",
        "Direito Penal",
        "Direito Processual Penal"
    ]
    
    # Tribunais conhecidos
    TRIBUNAIS = [
        "STF", "STJ", "TST", "TSE", "STM", "CNJ",
        "TRF1", "TRF2", "TRF3", "TRF4", "TRF5", "TRF6",
        "TJSP", "TJMG", "TJRS", "TJPR", "TJSC", "TJBA",
        "TJPE", "TJCE", "TJGO", "TJMT", "TJMS", "TJAL",
        "TJSE", "TJPB", "TJRN", "TJPI", "TJMA", "TJTO",
        "TJAC", "TJAP", "TJRO", "TJRR", "TJAM", "TJPA"
    ]
    
    def __init__(self, llm_config=None):
        if not LLM_AVAILABLE or gemini_flash is None or litellm is None:
            raise ImportError("LLM não está disponível. Verifique se OPENROUTER_API_KEY está configurada")
        
        self.llm_config = llm_config or gemini_flash
        self.model = self.llm_config.model
        self.api_base = self.llm_config.base_url
        self.api_key = self.llm_config.api_key
        
        if not self.api_key:
            raise ValueError("OPENROUTER_API_KEY não encontrada nas variáveis de ambiente")
    
    def extract_metadata(self, text: str, document_name: str) -> Dict[str, Any]:
        """
        Extrai metadados do documento usando LLM.
        
        Args:
            text: Texto completo do documento
            document_name: Nome do arquivo
            
        Returns:
            Dict com metadados extraídos
        """
        # Limitar tamanho do texto para análise (primeiros 20000 caracteres)
        text_sample = text[:20000] if len(text) > 20000 else text
        
        prompt = f"""Analise o seguinte documento jurídico e extraia as informações solicitadas.

DOCUMENTO:
{document_name}

TEXTO (amostra):
{text_sample}

INSTRUÇÕES:
1. Identifique o TIPO do documento. Opções: "lei", "jurisprudencia", "doutrina"
2. Identifique a ÁREA JURÍDICA principal. Opções: {', '.join(self.AREAS_JURIDICAS[:10])} ou outras áreas jurídicas
3. Se for jurisprudência, identifique o TRIBUNAL. Opções: {', '.join(self.TRIBUNAIS[:10])} ou outros tribunais
4. Identifique o TEMA específico tratado no documento (máximo 50 palavras)
5. Identifique a DATA do documento, se mencionada (formato: YYYY-MM-DD)

Responda APENAS em formato JSON válido:
{{
    "tipo": "lei|jurisprudencia|doutrina",
    "area": "Nome da área jurídica",
    "tribunal": "Nome do tribunal ou null",
    "tema": "Tema específico do documento",
    "data": "YYYY-MM-DD ou null"
}}"""

        try:
            # Usar litellm para chamar o LLM via OpenRouter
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
                temperature=0.1,
                max_tokens=500
            )
            
            # Extrair JSON da resposta
            response_text = response.choices[0].message.content.strip()
            
            # Tentar encontrar JSON na resposta
            json_match = re.search(r'\{[^}]+\}', response_text, re.DOTALL)
            if json_match:
                metadata = json.loads(json_match.group())
            else:
                # Fallback: tentar parse direto
                metadata = json.loads(response_text)
            
            # Validar e normalizar
            return self._normalize_metadata(metadata)
            
        except Exception as e:
            print(f"  [AVISO] Erro ao extrair metadados com LLM: {e}")
            return self._extract_metadata_fallback(text, document_name)
    
    def extract_chunk_metadata(
        self,
        chunk_text: str,
        chunk_referencia: Optional[str] = None,
        document_name: str = "documento.txt",
        area_fornecida: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Extrai metadados de um chunk individual usando LLM.
        
        IMPORTANTE: Cada chunk é classificado individualmente para maior assertividade.
        A área/disciplina é fornecida e NÃO deve ser inferida pelo LLM.
        
        Args:
            chunk_text: Texto do chunk
            chunk_referencia: Referência do chunk (ex: "Art. 5º", "Ementa")
            document_name: Nome do arquivo original
            area_fornecida: Área/disciplina já conhecida (extraída da pasta) - NÃO inferir
            
        Returns:
            Dict com metadados extraídos do chunk (área sempre será a fornecida)
        """
        # Limitar tamanho do chunk para análise (primeiros 10000 caracteres)
        chunk_sample = chunk_text[:10000] if len(chunk_text) > 10000 else chunk_text
        
        referencia_info = f"\nREFERÊNCIA DO CHUNK: {chunk_referencia}" if chunk_referencia else ""
        area_info = f"\nÁREA JURÍDICA CONHECIDA (use esta): {area_fornecida}" if area_fornecida else ""
        
        prompt = f"""Analise o seguinte CHUNK de um documento jurídico e extraia as informações solicitadas.

DOCUMENTO ORIGINAL:
{document_name}
{referencia_info}
{area_info}

CHUNK:
{chunk_sample}

INSTRUÇÕES:
1. Identifique o TIPO do conteúdo deste chunk específico. Opções: "lei", "jurisprudencia", "doutrina"
2. ÁREA JURÍDICA: Use SEMPRE "{area_fornecida}" (já conhecida da estrutura de pastas). NÃO infira outra área.
3. Se o chunk contém jurisprudência, identifique o TRIBUNAL. Opções: {', '.join(self.TRIBUNAIS[:10])} ou outros tribunais
4. Identifique o TEMA específico tratado neste chunk (máximo 30 palavras)
5. Identifique a DATA mencionada neste chunk, se houver (formato: YYYY-MM-DD)

IMPORTANTE: 
- Analise APENAS o conteúdo deste chunk específico, não o documento inteiro.
- Use SEMPRE a área jurídica fornecida acima, não infira outra.

Responda APENAS em formato JSON válido:
{{
    "tipo": "lei|jurisprudencia|doutrina",
    "area": "{area_fornecida or 'Nome da área jurídica'}",
    "tribunal": "Nome do tribunal ou null",
    "tema": "Tema específico deste chunk",
    "data": "YYYY-MM-DD ou null"
}}"""

        try:
            # Usar litellm para chamar o LLM via OpenRouter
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
                temperature=0.1,
                max_tokens=400
            )
            
            # Extrair JSON da resposta
            response_text = response.choices[0].message.content.strip()
            
            # Tentar encontrar JSON na resposta
            json_match = re.search(r'\{[^}]+\}', response_text, re.DOTALL)
            if json_match:
                metadata = json.loads(json_match.group())
            else:
                # Fallback: tentar parse direto
                metadata = json.loads(response_text)
            
            # Validar e normalizar
            return self._normalize_metadata(metadata)
            
        except Exception as e:
            print(f"  [AVISO] Erro ao extrair metadados do chunk com LLM: {e}")
            return self._extract_metadata_fallback(chunk_text, document_name)
    
    def _normalize_metadata(self, metadata: Dict[str, Any]) -> Dict[str, Any]:
        """Normaliza e valida metadados extraídos."""
        # Normalizar tipo
        tipo = metadata.get("tipo", "").lower()
        if tipo not in ["lei", "jurisprudencia", "doutrina"]:
            tipo = "doutrina"  # Fallback
        
        # Normalizar área
        area = metadata.get("area", "")
        if not area or area not in self.AREAS_JURIDICAS:
            # Tentar encontrar área similar
            area = self._find_similar_area(area) if area else "Direito Civil"
        
        # Normalizar tribunal
        tribunal = metadata.get("tribunal")
        if tribunal and tribunal not in self.TRIBUNAIS:
            tribunal = None  # Só aceitar tribunais conhecidos
        
        return {
            "tipo": tipo,
            "area": area,
            "tribunal": tribunal,
            "tema": metadata.get("tema", ""),
            "data": metadata.get("data")
        }
    
    def _find_similar_area(self, area_input: str) -> str:
        """Encontra área jurídica similar."""
        area_lower = area_input.lower()
        for area in self.AREAS_JURIDICAS:
            if area.lower() in area_lower or area_lower in area.lower():
                return area
        return "Direito Civil"  # Fallback
    
    def _extract_metadata_fallback(self, text: str, document_name: str) -> Dict[str, Any]:
        """Fallback para extração de metadados sem LLM."""
        tipo = "doutrina"
        area = "Direito Civil"
        
        # Tentar identificar tipo por palavras-chave
        text_lower = text.lower()
        if any(word in text_lower for word in ["art.", "artigo", "lei", "decreto", "portaria"]):
            tipo = "lei"
        elif any(word in text_lower for word in ["ementa", "acórdão", "sentença", "tribunal"]):
            tipo = "jurisprudencia"
        
        # Tentar identificar área por palavras-chave
        for area_conhecida in self.AREAS_JURIDICAS:
            if area_conhecida.lower() in text_lower:
                area = area_conhecida
                break
        
        return {
            "tipo": tipo,
            "area": area,
            "tribunal": None,
            "tema": "",
            "data": None
        }


class MarkdownChunker:
    """
    Chunker baseado em estrutura Markdown.
    
    Divide documentos Markdown em chunks baseados em títulos de nível 3 (###).
    Cada seção iniciada com ### se torna um chunk separado.
    """
    
    def __init__(self):
        """Inicializa o chunker Markdown."""
        pass
    
    def chunk_document(
        self,
        text: str,
        tipo: Optional[str] = None,
        area: Optional[str] = None
    ) -> List[Tuple[str, Optional[str]]]:
        """
        Divide documento Markdown em chunks baseados em títulos ###.
        
        Args:
            text: Texto completo do documento Markdown
            tipo: Tipo do documento (não usado, mantido para compatibilidade)
            area: Área jurídica (não usado, mantido para compatibilidade)
            
        Returns:
            Lista de tuplas (texto_chunk, referencia)
            onde referencia é o título ### extraído
        """
        if not text or not text.strip():
            return []
        
        chunks = []
        
        # Encontrar todas as posições dos títulos ###
        title_pattern = r'^###\s+(.+)$'
        title_matches = list(re.finditer(title_pattern, text, re.MULTILINE))
        
        if not title_matches:
            # Se não há títulos ###, retornar documento inteiro como um chunk
            return [(text.strip(), None)]
        
        # Processar conteúdo antes do primeiro título (se houver)
        first_title_start = title_matches[0].start()
        if first_title_start > 0:
            pre_content = text[:first_title_start].strip()
            if pre_content:
                chunks.append((pre_content, None))
        
        # Processar cada seção entre títulos ###
        for i, title_match in enumerate(title_matches):
            # Extrair o título (sem ###)
            title_line = title_match.group(0).strip()
            referencia = title_line.replace('###', '').strip()
            
            # Determinar onde começa o conteúdo (após o título)
            content_start = title_match.end()
            
            # Determinar onde termina o conteúdo (próximo título ou fim do documento)
            if i + 1 < len(title_matches):
                content_end = title_matches[i + 1].start()
            else:
                content_end = len(text)
            
            # Extrair conteúdo da seção
            content = text[content_start:content_end].strip()
            
            # Adicionar chunk se houver conteúdo
            if content:
                chunks.append((content, referencia))
        
        return chunks if chunks else [(text.strip(), None)]
    
    def count_tokens(self, text: str) -> int:
        """
        Conta tokens aproximados (caracteres / 4).
        
        Args:
            text: Texto para contar tokens
            
        Returns:
            Número aproximado de tokens
        """
        # Aproximação: 1 token ≈ 4 caracteres
        return len(text) // 4
