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
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from ...config.constants import TERMOS_POR_MATERIA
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

# Tribunais varridos pela pesquisa, em ordem de autoridade. A varredura para no
# primeiro que devolver resultado: a questão é construída sobre **uma** decisão,
# e cada tribunal a mais custa uma requisição de uma cota diária de cinco.
#
# O STF vem primeiro porque a fonte anterior da cadeia (STJ Dados Abertos) já
# cobre o STJ; consultar o STF é o que esta fonte acrescenta de fato.
TRIBUNAIS_PADRAO = ("stf", "stj")

# Quantos termos de conteúdo sobrevivem à normalização da consulta.
#
# A API trata termos justapostos como **conjunção**, e o agente formula em
# linguagem natural. Medido contra a API real:
#
#     'liberdade de expressão discurso de ódio limites' → 0 resultados
#     'liberdade de expressão'                          → 3 resultados
#
# Três termos é o ponto em que a busca ainda discrimina o tema sem exigir que
# todos apareçam no mesmo acórdão.
MAX_TERMOS_CONSULTA = 3

# Palavras que não discriminam acórdão nenhum e só apertam a conjunção.
_TERMOS_VAZIOS = frozenset(
    {
        "a",
        "ao",
        "aos",
        "as",
        "à",
        "às",
        "com",
        "como",
        "da",
        "das",
        "de",
        "do",
        "dos",
        "e",
        "em",
        "entre",
        "na",
        "nas",
        "no",
        "nos",
        "o",
        "os",
        "ou",
        "para",
        "pela",
        "pelo",
        "por",
        "que",
        "se",
        "sob",
        "sobre",
        "um",
        "uma",
        "acerca",
        "análise",
        "analise",
        "aspectos",
        "caso",
        "conceito",
        "limites",
        "natureza",
        "questão",
        "questao",
        "regime",
        "sentido",
        "tema",
        "teoria",
    }
)


def _tribunais_configurados() -> tuple[str, ...]:
    """
    Tribunais a varrer, de `JURISPRUDENCIA_AI_TRIBUNAIS` ('stf,stj,tst').

    Configurável porque a ordem útil depende da disciplina: constitucional
    pende para o STF, infraconstitucional para o STJ.
    """
    bruto = (os.getenv("JURISPRUDENCIA_AI_TRIBUNAIS") or "").strip()
    if not bruto:
        return TRIBUNAIS_PADRAO
    escolhidos = tuple(t.strip().lower() for t in bruto.split(",") if t.strip())
    return escolhidos or TRIBUNAIS_PADRAO


def normalizar_consulta(consulta: str, *, max_termos: int = MAX_TERMOS_CONSULTA) -> str:
    """
    Encurta a consulta para o que a busca conjuntiva desta API consegue casar.

    Preserva a ordem original: o agente escreve o tema primeiro e as
    qualificações depois, então os termos iniciais são os que importam.

    Devolve a consulta original quando não sobra nada — é melhor mandar algo
    que talvez não case do que uma string vazia, que a API rejeita.
    """
    termos = [t for t in re.split(r"\s+", (consulta or "").strip()) if t]
    conteudo = [t for t in termos if len(t) > 2 and t.lower() not in _TERMOS_VAZIOS]
    escolhidos = (conteudo or termos)[:max_termos]
    return " ".join(escolhidos) or (consulta or "").strip()


def termos_da_materia(disciplina: str | None) -> tuple[str, ...]:
    """
    Vocabulário da matéria, ou vazio quando não há entrada.

    Vazio significa "não filtrar": uma matéria nova sem vocabulário cadastrado
    deve continuar recebendo acórdãos, ainda que sem a trava. Barrar tudo
    silenciosamente seria pior — a fonte pareceria fora do ar.
    """
    if not disciplina:
        return ()
    return TERMOS_POR_MATERIA.get(disciplina.strip(), ())


def _sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in decomposto if not unicodedata.combining(c)).lower()


def decisao_e_da_materia(decisao: dict[str, Any], termos: tuple[str, ...]) -> bool:
    """
    A decisão trata da matéria da questão?

    Confere sobre tudo o que a busca devolve — ementa, trecho, classe processual
    e órgão julgador —, porque o `excerpt` sozinho é curto e recortado em volta
    do termo buscado, e barrar por causa disso descartaria acórdão pertinente.
    """
    if not termos:
        return True

    campos = ("summary", "excerpt", "process_type", "adjudicating_body", "process_number")
    texto = _sem_acento(" ".join(str(decisao.get(c) or "") for c in campos))
    return any(termo in texto for termo in termos)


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

    def __init__(
        self,
        *args: Any,
        token: str | None = None,
        tribunais: tuple[str, ...] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.token = token if token is not None else _token()
        self.tribunais = tribunais or _tribunais_configurados()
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
        limite: int = 5,
        pub_desde: str | None = None,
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

        # Encurtar antes de montar a chave do cache: consultas longas que
        # colapsam nos mesmos termos passam a compartilhar entrada, o que
        # estica a cota diária de cinco buscas.
        consulta = normalizar_consulta(consulta)

        params: dict[str, Any] = {"q": consulta}
        if pub_desde:
            params["pub_from"] = pub_desde

        chave = f"busca:{tribunal}:{consulta}:{pub_desde or ''}"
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

        # Filtrar a página inteira **antes** de cortar em `limite`: a API não
        # tem filtro de assunto, e cortar primeiro descartaria o acórdão da
        # matéria certa que veio em terceiro lugar. Como a página já foi paga
        # nesta requisição, filtrar aqui não custa nada da cota.
        termos = termos_da_materia(discipline)
        pertinentes = [d for d in decisoes if decisao_e_da_materia(d, termos)]

        if not pertinentes:
            # Nenhum resultado da matéria é ausência de material, não falha.
            # Devolver o acórdão de outra matéria ancoraria a questão em
            # fundamento alheio — pior do que não ter jurisprudência alguma.
            raise SourceEmptyError(
                self.nome,
                consulta,
                f"{len(decisoes)} decisão(ões) encontrada(s), nenhuma de {discipline}",
            )

        return [
            decisao_para_evidencia(d, tribunal=tribunal, discipline=discipline)
            for d in pertinentes[:limite]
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
