"""
Cliente da API jurisprudencias.ai.

Agregador comercial de jurisprudência, com busca por texto livre sobre acervo
de vários tribunais — que é justamente o que falta às fontes oficiais já
integradas: o STJ Dados Abertos publica **dumps mensais** filtrados em memória,
sem índice de busca, e o Senado não indexa jurisprudência nenhuma.

Contrato verificado em https://jurisprudencias.ai/api:

    GET /api/v1/courts                          tribunais e contagens
    GET /api/v1/courts/:court/decisions?q=      busca por texto
    GET /api/v1/courts/:court/decisions/lookup  consulta por número

Autenticação Bearer. Cota diária apertada no plano gratuito (5 buscas, 10
consultas), o que torna o cache obrigatório e não uma otimização — daí o TTL
próprio abaixo.

**Nível de autoridade.** Os itens nascem `secondary` + `retrieved`, pela mesma
razão que os chunks do corpus: há texto, mas ele não veio do portal do tribunal
e não há como conferir que corresponde ao inteiro teor. É um agregador, não a
fonte. Assim o STJ Dados Abertos continua vencendo a disputa por âncora quando
os dois trazem material — o que é a ordenação correta.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from ...models.evidence import EvidenceItem
from ...tools.exceptions import (
    SourceEmptyError,
    SourceUnavailableError,
)
from .base import FonteOficial

BASE = "https://jurisprudencias.ai/api/v1"

# A primeira é a canônica (é a que está em uso no `.env`); as demais são
# aceitas porque o nome do serviço oscila entre singular e plural e não vale
# uma falha de configuração silenciosa por causa de um "s".
VARIAVEIS_TOKEN = (
    "JURISPRUDENCIA_AI_API_KEY",
    "JURISPRUDENCIAS_AI_API_KEY",
    "JURISPRUDENCIAS_AI_TOKEN",
    "JURISPRUDENCIA_AI_TOKEN",
)

# A cota diária do plano gratuito (5 buscas) é menor que o número de gerações
# de um dia de trabalho. Sem TTL longo, a segunda execução do dia já falha.
TTL_CACHE_SEGUNDOS = 12 * 3600

TRIBUNAL_PADRAO = "stj"

# Termos técnicos que realmente aparecem nos acórdãos de cada disciplina.
# Substituem o prefixo literal "Direito X" (que não aparece no corpo dos julgados)
# por expressões que o índice de busca do jurisprudencias.ai efetivamente indexa.
# Formato: cada valor é um fragmento pronto para ser inserido no `q` como filtro OR.
_FILTRO_DISCIPLINA: dict[str, str] = {
    "Direito Constitucional": (
        "constitucional"
        ' OR "controle de constitucionalidade"'
        ' OR "direitos fundamentais"'
        ' OR "repercussao geral"'
        ' OR "mandado de seguranca"'
        ' OR "habeas corpus"'
        ' OR "acao direta de inconstitucionalidade"'
        ' OR "clausula petrea"'
        ' OR "mandado de injuncao"'
        ' OR "separacao de poderes"'
    ),
    "Direito Administrativo": (
        "administrativo"
        ' OR "improbidade administrativa"'
        ' OR "servidor publico"'
        ' OR "ato administrativo"'
        ' OR "poder de policia"'
        ' OR "licitacao"'
        ' OR "concurso publico"'
        ' OR "desapropriacao"'
        ' OR "concessao de servico publico"'
        ' OR "agente publico"'
    ),
    "Direito Processual Civil": (
        '"processo civil"'
        ' OR "coisa julgada"'
        ' OR "tutela provisoria"'
        ' OR "agravo de instrumento"'
        ' OR "litisconsorcio"'
        ' OR "cumprimento de sentenca"'
        ' OR "embargos de declaracao"'
        ' OR "legitimidade ativa"'
        ' OR "prescricao intercorrente"'
        ' OR "competencia absoluta"'
    ),
    "Direito Tributário": (
        "tributario"
        ' OR "credito tributario"'
        ' OR "lancamento tributario"'
        ' OR "isenção fiscal"'
        ' OR "fato gerador"'
        ' OR "base de calculo"'
        ' OR "obrigacao tributaria"'
        ' OR "execucao fiscal"'
        ' OR "imunidade tributaria"'
        ' OR "contribuicao social"'
    ),
    "Direito Penal": (
        "penal"
        " OR tipicidade"
        ' OR "dosimetria da pena"'
        ' OR "crime doloso"'
        ' OR "concurso de crimes"'
        ' OR "extincao da punibilidade"'
        ' OR "prescricao penal"'
        ' OR "regime de cumprimento de pena"'
        ' OR "autoria e participacao"'
        ' OR "ilicitude"'
    ),
    "Direito Financeiro": (
        "financeiro"
        " OR orcamentario"
        ' OR "responsabilidade fiscal"'
        ' OR "lei de responsabilidade fiscal"'
        ' OR "despesa publica"'
        ' OR "receita publica"'
        ' OR "precatorio"'
        ' OR "credito adicional"'
        ' OR "transferencia constitucional"'
        ' OR "controle externo"'
    ),
    "Direito Ambiental": (
        "ambiental"
        ' OR "licenciamento ambiental"'
        ' OR "dano ambiental"'
        ' OR "area de preservacao permanente"'
        ' OR "reserva legal"'
        ' OR "poluicao"'
        ' OR "estudo de impacto ambiental"'
        ' OR "reparacao do dano ambiental"'
        ' OR "unidade de conservacao"'
        ' OR "responsabilidade ambiental"'
    ),
    "Direito Civil": (
        '"responsabilidade civil"'
        ' OR "dano moral"'
        " OR contratual"
        ' OR "usucapiao"'
        ' OR "posse e propriedade"'
        ' OR "obrigacao de fazer"'
        ' OR "direito de familia"'
        ' OR "sucessao hereditaria"'
        ' OR "enriquecimento sem causa"'
        ' OR "teoria do risco"'
    ),
    "Direito do Trabalho": (
        "trabalhista"
        ' OR "vinculo empregaticio"'
        " OR rescisao"
        ' OR "jornada de trabalho"'
        ' OR "salario"'
        ' OR "horas extras"'
        ' OR "aviso previo"'
        ' OR "fgts"'
        ' OR "assedio moral"'
        ' OR "equiparacao salarial"'
    ),
    "Direito Processual do Trabalho": (
        '"processo do trabalho"'
        ' OR "reclamacao trabalhista"'
        " OR TST"
        ' OR "execucao trabalhista"'
        ' OR "recurso ordinario trabalhista"'
        ' OR "dissidio coletivo"'
        ' OR "mandado de seguranca trabalhista"'
        ' OR "acao anulatoria trabalhista"'
        ' OR "competencia da justica do trabalho"'
    ),
    "Direito Previdenciário": (
        "previdenciario"
        ' OR "beneficio previdenciario"'
        " OR aposentadoria"
        ' OR "auxilio-doenca"'
        ' OR "pensao por morte"'
        ' OR "salario de contribuicao"'
        ' OR "carencia previdenciaria"'
        ' OR "segurado especial"'
        ' OR "regime geral de previdencia"'
        ' OR "inss"'
    ),
    "Direito Urbanístico": (
        "urbanistico"
        ' OR "plano diretor"'
        ' OR "estatuto da cidade"'
        ' OR "parcelamento do solo"'
        ' OR "zoneamento urbano"'
        ' OR "uso e ocupacao do solo"'
        ' OR "desapropriacao urbanistica"'
        ' OR "direito de preempcao"'
        ' OR "operacao urbana consorciada"'
    ),
    "Direito Empresarial": (
        "empresarial"
        ' OR "recuperacao judicial"'
        " OR falencia"
        ' OR "sociedade anonima"'
        ' OR "titulo de credito"'
        ' OR "desconsideracao da personalidade juridica"'
        ' OR "contrato empresarial"'
        ' OR "marca registrada"'
        ' OR "dissolucao societaria"'
        ' OR "estabelecimento comercial"'
    ),
    "Direitos Difusos e Coletivos": (
        '"acao civil publica"'
        ' OR "interesse difuso"'
        " OR coletivo"
        ' OR "direito do consumidor"'
        ' OR "codigo de defesa do consumidor"'
        ' OR "termo de ajustamento de conduta"'
        ' OR "dano coletivo"'
        ' OR "legitimidade para acao coletiva"'
        ' OR "tutela coletiva"'
    ),
    "Direito Econômico": (
        "economico"
        ' OR "livre concorrencia"'
        ' OR "agencia reguladora"'
        ' OR "antitruste"'
        ' OR "abuso do poder economico"'
        ' OR "regulacao economica"'
        ' OR "ordem economica"'
        ' OR "pratica anticoncorrencial"'
        ' OR "cade"'
        ' OR "infração à ordem economica"'
    ),
    "Direito Agrário": (
        "agrario"
        ' OR "reforma agraria"'
        ' OR "imovel rural"'
        ' OR "funcao social da propriedade rural"'
        ' OR "desapropriacao por interesse social"'
        ' OR "posse agraria"'
        ' OR "incra"'
        ' OR "assentamento rural"'
        ' OR "usucapiao rural"'
        ' OR "dominio rural"'
    ),
}


def _filtro_disciplina(discipline: str | None) -> str:
    """Retorna o fragmento OR de termos técnicos para inserir no `q`."""
    if not discipline:
        return ""
    termos = _FILTRO_DISCIPLINA.get(discipline)
    if not termos:
        # Fallback: usa o nome literal entre aspas se a disciplina não estiver mapeada.
        return f'"{discipline}"'
    return f"({termos})"


def _token() -> str:
    for nome in VARIAVEIS_TOKEN:
        valor = (os.getenv(nome) or "").strip()
        if valor:
            return valor
    return ""


def _para_data(valor: Any) -> date | None:
    texto = str(valor or "").strip()[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
        return None
    try:
        return datetime.strptime(texto, "%Y-%m-%d").date()
    except ValueError:
        return None


@dataclass
class CotaAPI:
    """Estado da cota, lido dos cabeçalhos `X-RateLimit-*`."""

    limite: int | None = None
    restante: int | None = None
    reinicia_em: int | None = None

    @property
    def conhecida(self) -> bool:
        return self.restante is not None

    def resumo(self) -> str:
        if not self.conhecida:
            return ""
        base = f"cota {self.restante}/{self.limite}" if self.limite else f"cota {self.restante}"
        return base + (" — esgotada" if self.restante == 0 else "")


def decisao_para_evidencia(
    decisao: dict[str, Any],
    *,
    tribunal: str,
    discipline: str | None = None,
) -> EvidenceItem:
    """
    Converte uma decisão da API em `EvidenceItem`.

    `summary` (da consulta por número) é a ementa e vale mais que `excerpt` (da
    busca), que é um trecho com o termo destacado. Quando os dois existem, o
    maior manda.
    """
    numero = str(decisao.get("process_number") or "").strip()
    classe = str(decisao.get("process_type") or "").strip()
    orgao = str(decisao.get("adjudicating_body") or "").strip()
    relator = str(decisao.get("rapporteur") or "").strip()

    candidatos = [str(decisao.get(c) or "").strip() for c in ("summary", "excerpt")]
    texto = max(candidatos, key=len)
    # A API marca o termo buscado no excerpt; a marcação não é do julgado.
    texto = re.sub(r"</?(em|mark|b|strong)>", "", texto).strip()

    sigla = (str(decisao.get("court") or tribunal)).upper()
    titulo = " ".join(p for p in (classe, numero) if p) or f"{sigla} {numero}".strip()
    mentions_theme = bool(re.search(r"\bTema\s+n?[ºo.]?\s*\d+", texto, re.IGNORECASE))
    is_theme_appeal = bool(
        re.search(r"\bRE(?:\s|\d)|RECURSO\s+EXTRAORDIN[ÁA]RIO", titulo, re.IGNORECASE)
    )
    citation_caveat = (
        "A decisão recuperada cita o tema; não está atestado que seja o processo paradigma."
        if mentions_theme and not is_theme_appeal
        else None
    )

    return EvidenceItem(
        evidence_id=f"JURISAI:{sigla}:{numero or decisao.get('url') or titulo}",
        source_type="judgment",
        authority_level="secondary",
        verification_status="retrieved" if texto else "discovered",
        title=titulo,
        full_text=texto,
        official_url=str(decisao.get("url") or "") or None,
        tribunal=sigla,
        process_number=numero or None,
        decision_date=_para_data(decisao.get("trial_date")),
        publication_date=_para_data(decisao.get("publication_date")),
        judging_body=orgao or None,
        rapporteur=relator or None,
        discipline=discipline,
        metadata={
            "process_type": classe,
            "fonte": "jurisprudencias_ai",
            "content_scope": "summary_or_excerpt",
            "citation_caveat": citation_caveat,
        },
    )


class JurisprudenciasAIClient(FonteOficial):
    """Busca jurisprudência por texto livre na API jurisprudencias.ai."""

    nome = "jurisprudencias.ai"
    timeout = 40.0

    def __init__(self, *args: Any, token: str | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.token = token if token is not None else _token()
        self.cota = CotaAPI()

    @property
    def configurado(self) -> bool:
        """Sem token a fonte é pulada sem ruído, como o DataJud."""
        return bool(self.token)

    def _cabecalhos(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}

    def _registrar_cota(self, resposta: Any) -> None:
        def inteiro(nome: str) -> int | None:
            valor = resposta.headers.get(nome)
            return int(valor) if valor and valor.lstrip("-").isdigit() else None

        self.cota = CotaAPI(
            limite=inteiro("X-RateLimit-Limit"),
            restante=inteiro("X-RateLimit-Remaining"),
            reinicia_em=inteiro("X-RateLimit-Reset"),
        )

    def _ler_cache_valido(self, chave: str) -> Any | None:
        """Cache com TTL — a cota diária não perdoa releitura desnecessária."""
        registro = self.ler_cache(chave)
        if not isinstance(registro, dict) or "em" not in registro:
            return None
        if time.time() - float(registro["em"]) > TTL_CACHE_SEGUNDOS:
            return None
        return registro.get("dados")

    def _gravar_cache_com_ttl(self, chave: str, dados: Any) -> None:
        self.gravar_cache(chave, {"em": time.time(), "dados": dados})

    async def _obter(self, url: str, *, descricao: str, params: dict[str, Any]) -> Any:
        """GET autenticado, traduzindo 401 e 429 em mensagens acionáveis."""
        if not self.configurado:
            raise SourceUnavailableError(
                self.nome,
                descricao,
                f"token ausente — defina {VARIAVEIS_TOKEN[0]} no .env",
            )

        resposta = await self.requisitar(
            "GET", url, descricao=descricao, params=params, headers=self._cabecalhos()
        )
        self._registrar_cota(resposta)
        try:
            return resposta.json()
        except ValueError as e:
            raise SourceUnavailableError(self.nome, descricao, f"resposta não é JSON: {e}") from e

    async def listar_tribunais(self) -> list[dict[str, Any]]:
        """Tribunais disponíveis e a contagem de decisões de cada um."""
        chave = "courts"
        if (cache := self._ler_cache_valido(chave)) is not None:
            return cache

        dados = await self._obter(f"{BASE}/courts", descricao="tribunais", params={})
        tribunais = dados.get("data") if isinstance(dados, dict) else dados
        tribunais = tribunais if isinstance(tribunais, list) else []
        self._gravar_cache_com_ttl(chave, tribunais)
        return tribunais

    async def buscar_decisoes(
        self,
        consulta: str,
        *,
        tribunal: str = TRIBUNAL_PADRAO,
        limite: int = 10,
        pagina: int = 0,
        ordenar_por: str = "publication_date",
        pub_desde: str | None = None,
        pub_ate: str | None = None,
        julgamento_desde: str | None = None,
        julgamento_ate: str | None = None,
        discipline: str | None = None,
    ) -> list[EvidenceItem]:
        """
        Busca decisões por texto livre.

        A API aceita operadores no `q`: termos justapostos são conjuntivos,
        `"frase exata"` casa literal, `OR` alterna e `-termo` exclui.

        Raises:
            SourceUnavailableError: sem token, cota esgotada ou fonte fora.
            SourceEmptyError: a busca respondeu sem resultados.
        """
        consulta = (consulta or "").strip()
        if not consulta:
            raise ValueError("consulta vazia para jurisprudencias.ai")

        # A consulta já é formulada para o ponto jurídico concreto. Acrescentar
        # um grande OR por disciplina dilui o recorte e torna a auditoria do que
        # foi efetivamente pesquisado pouco transparente.
        q = consulta
        if ordenar_por not in {"publication_date", "trial_date"}:
            raise ValueError(f"ordenação inválida para jurisprudencias.ai: {ordenar_por!r}")

        params: dict[str, Any] = {
            "q": q,
            "page": max(0, pagina),
            "sort_by": ordenar_por,
        }
        if pub_desde:
            params["pub_from"] = pub_desde
        if pub_ate:
            params["pub_to"] = pub_ate
        if julgamento_desde:
            params["trial_from"] = julgamento_desde
        if julgamento_ate:
            params["trial_to"] = julgamento_ate

        chave = (
            f"busca:{tribunal}:{q}:{pagina}:{ordenar_por}:"
            f"{pub_desde or ''}:{pub_ate or ''}:{julgamento_desde or ''}:{julgamento_ate or ''}"
        )
        if (cache := self._ler_cache_valido(chave)) is not None:
            decisoes = cache
        else:
            dados = await self._obter(
                f"{BASE}/courts/{tribunal}/decisions", descricao=consulta, params=params
            )
            decisoes = dados.get("data") if isinstance(dados, dict) else []
            decisoes = decisoes if isinstance(decisoes, list) else []
            self._gravar_cache_com_ttl(chave, decisoes)

        if not decisoes:
            raise SourceEmptyError(self.nome, consulta)

        return [
            decisao_para_evidencia(d, tribunal=tribunal, discipline=discipline)
            for d in decisoes[:limite]
        ]

    async def consultar_decisao(
        self,
        numero: str,
        *,
        tribunal: str = TRIBUNAL_PADRAO,
        discipline: str | None = None,
    ) -> EvidenceItem:
        """
        Consulta uma decisão pelo número do processo.

        A cota de consulta é bem mais generosa que a de busca (10.000 contra
        500 no plano base), então confirmar um precedente já conhecido é
        barato — e é o caminho certo para validar citação gerada.
        """
        chave = f"lookup:{tribunal}:{numero}"
        if (cache := self._ler_cache_valido(chave)) is not None:
            decisao = cache
        else:
            dados = await self._obter(
                f"{BASE}/courts/{tribunal}/decisions/lookup",
                descricao=numero,
                params={"n": numero},
            )
            decisao = dados.get("data") if isinstance(dados, dict) else None
            if not isinstance(decisao, dict) or not decisao:
                raise SourceEmptyError(self.nome, numero)
            self._gravar_cache_com_ttl(chave, decisao)

        return decisao_para_evidencia(decisao, tribunal=tribunal, discipline=discipline)
