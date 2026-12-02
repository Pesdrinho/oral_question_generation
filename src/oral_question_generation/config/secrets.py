"""
Hidratação de segredos entregues como arquivo para dentro do ambiente.

Secrets do Docker Swarm (a aba *Secrets* do Portainer) não chegam como variável
de ambiente: o Swarm os monta como arquivo em `/run/secrets/<nome>`. A
aplicação inteira lê configuração por `os.getenv`, em cerca de trinta pontos —
converter todos seria invasivo e deixaria um ponto esquecido em silêncio.

Em vez disso, este módulo faz a ponte no arranque: lê o que existe em disco e
injeta em `os.environ`. Todos os `os.getenv` existentes passam a enxergar o
segredo sem nenhuma alteração.

Adotar secrets resolve, de raiz, o problema de as variáveis sumirem a cada
deploy. Uma variável editada na tela do serviço não está no compose e é
descartada quando a stack é reconciliada; um secret é referenciado
declarativamente pela stack e sobrevive.

Ordem de precedência, da maior para a menor:

1. variável de ambiente já definida e não-vazia;
2. `<NOME>_FILE` apontando para um arquivo;
3. `/run/secrets/<NOME>`;
4. `/run/secrets/<nome minúsculo>`.

"Definida e não-vazia" importa: quando o compose referencia `${VAR}` e a stack
não define `VAR`, o Docker injeta string vazia em vez de omitir a variável. Se
vazio contasse como definido, o valor em branco venceria o secret e a falha
apareceria só lá na frente, como se a chave não existisse.
"""

from __future__ import annotations

import os
from pathlib import Path

# Sobrescrevível para teste; em produção é o ponto de montagem do Swarm.
DIRETORIO_SECRETS = Path(os.getenv("SECRETS_DIR", "/run/secrets"))

SUFIXO_ARQUIVO = "_FILE"

# Origem real de cada variável que este módulo injetou.
#
# Sem este registro, `resolver` reportaria "ambiente" para tudo o que foi
# hidratado, já que a hidratação acontece antes da consulta. E "ambiente" é
# exatamente o que não se quer confundir: uma variável de serviço é descartada
# no próximo redeploy da stack, um secret não. Distinguir as duas é o ponto do
# diagnóstico.
_ORIGENS: dict[str, str] = {}

# Nomes alternativos aceitos para cada variável canônica, em ordem de
# preferência. O canônico vem primeiro.
#
# `OPENROUTER_API_KEY_ORAIS` existe porque as chaves de LLM são separadas por
# serviço no Portainer, e este é o serviço de questões orais. A chave de
# subjetivas é deliberadamente ignorada: se as duas estiverem montadas, pegar a
# errada geraria com o orçamento do outro serviço, em silêncio.
#
# As quatro grafias de jurisprudencias.ai espelham `JurisprudenciasAIClient`.
ALIASES: dict[str, tuple[str, ...]] = {
    "OPENROUTER_API_KEY": (
        "OPENROUTER_API_KEY",
        "OPENROUTER_API_KEY_ORAIS",
    ),
    "JURISPRUDENCIA_AI_API_KEY": (
        "JURISPRUDENCIA_AI_API_KEY",
        "JURISPRUDENCIAS_AI_API_KEY",
        "JURISPRUDENCIAS_AI_TOKEN",
        "JURISPRUDENCIA_AI_TOKEN",
    ),
}


def _definida(nome: str) -> bool:
    """Uma variável em branco conta como ausente — ver docstring do módulo."""
    return bool((os.environ.get(nome) or "").strip())


def _ler(caminho: Path) -> str | None:
    """
    Lê o conteúdo de um arquivo de segredo.

    O `strip()` é deliberado: quase toda forma de criar um secret acrescenta
    quebra de linha ao final — a caixa de texto do Portainer, `echo`, um
    editor. Um token com `\\n` no fim falha na autenticação de um jeito que não
    se parece nada com a causa.
    """
    try:
        return caminho.read_text(encoding="utf-8").strip() or None
    except (OSError, UnicodeDecodeError):
        return None


def _candidatos(nome: str) -> list[Path]:
    return [DIRETORIO_SECRETS / nome, DIRETORIO_SECRETS / nome.lower()]


def resolver(nome: str) -> tuple[str | None, str]:
    """
    Resolve um nome de variável e informa de onde o valor veio.

    Returns:
        (valor, origem), com origem em: 'ambiente', 'arquivo', 'secret',
        'ausente'.
    """
    if _definida(nome):
        return os.environ[nome].strip(), _ORIGENS.get(nome, "ambiente")

    caminho = (os.environ.get(f"{nome}{SUFIXO_ARQUIVO}") or "").strip()
    if caminho and (valor := _ler(Path(caminho))) is not None:
        return valor, "arquivo"

    for candidato in _candidatos(nome):
        if (valor := _ler(candidato)) is not None:
            return valor, "secret"

    return None, "ausente"


def carregar_secrets(*, diretorio: Path | None = None) -> dict[str, str]:
    """
    Injeta em `os.environ` todo segredo disponível como arquivo.

    Varre o diretório inteiro em vez de consultar uma lista fixa de nomes: cada
    secret que o operador criar passa a valer sozinho, sem exigir mudança de
    código. Nomes em minúsculas são promovidos para maiúsculas, que é a
    convenção dos secrets do Swarm e a forma como o código lê.

    Também resolve o par `<NOME>_FILE`, usado por quem prefere apontar um
    caminho explícito.

    Idempotente: chamar de novo não sobrescreve o que já está definido.

    Returns:
        Mapa de nome -> origem, apenas das variáveis efetivamente injetadas.
    """
    raiz = diretorio if diretorio is not None else DIRETORIO_SECRETS
    injetadas: dict[str, str] = {}

    if raiz.is_dir():
        try:
            arquivos = sorted(raiz.iterdir())
        except OSError:
            arquivos = []

        for arquivo in arquivos:
            if not arquivo.is_file():
                continue
            nome = arquivo.name.upper()
            if _definida(nome):
                continue
            if (valor := _ler(arquivo)) is not None:
                os.environ[nome] = valor
                _ORIGENS[nome] = "secret"
                injetadas[nome] = "secret"

    # `<NOME>_FILE` é resolvido depois, para que um caminho explícito possa
    # apontar para fora do diretório de secrets.
    for chave in list(os.environ):
        if not chave.endswith(SUFIXO_ARQUIVO):
            continue
        nome = chave[: -len(SUFIXO_ARQUIVO)]
        if not nome or _definida(nome):
            continue
        caminho = (os.environ.get(chave) or "").strip()
        if caminho and (valor := _ler(Path(caminho))) is not None:
            os.environ[nome] = valor
            _ORIGENS[nome] = "arquivo"
            injetadas[nome] = "arquivo"

    # Por último, promover aliases ao nome canônico. Roda depois da hidratação
    # para que um secret chamado `openrouter_api_key_orais` — já injetado como
    # OPENROUTER_API_KEY_ORAIS — também satisfaça quem lê OPENROUTER_API_KEY.
    # Assim funciona tanto com `target:` no compose quanto sem ele.
    for canonico, nomes in ALIASES.items():
        if _definida(canonico):
            continue
        for alias in nomes:
            if alias != canonico and _definida(alias):
                os.environ[canonico] = os.environ[alias].strip()
                origem = _ORIGENS.get(alias, "ambiente")
                _ORIGENS[canonico] = origem
                injetadas[canonico] = origem
                break

    return injetadas


# --------------------------------------------------------------- inventário

# Segredos: só se reporta se estão presentes e de onde vieram. Nunca o valor —
# um endpoint de diagnóstico que vaza credencial é pior que a falta dele.
VARIAVEIS_SECRETAS: tuple[str, ...] = (
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "SUPABASE_SERVICE_KEY",
    "DATABASE_URL",  # traz a senha do Postgres embutida
    "SERPER_API_KEY",
    "JURISPRUDENCIA_AI_API_KEY",
    "EXORDIAL_API_KEY",
    "DATAJUD_API_KEY",
    "QDRANT_API_KEY",
    "CHROMA_OPENAI_API_KEY",
)

# Configuração não sensível: o valor efetivo pode e deve ser exposto, porque é
# ele que explica o comportamento observado.
VARIAVEIS_DE_CONFIG: dict[str, str] = {
    "SUPABASE_URL": "",
    "SUPABASE_STORAGE_BUCKET": "documents",
    "MIGRATIONS_AUTO": "true",
    "MIGRATIONS_AGUARDAR": "120",
    "USE_EVIDENCE_PIPELINE": "true",
    "USE_QUALITY_SCORING": "true",
    "USE_REGENERATION": "false",
    "USE_DOCUMENT_ANCHOR": "true",
    "ANCHOR_SCOPE": "documento",
    "EVIDENCE_POLICY": "corpus_anchored",
    "ALLOW_NON_JURISPRUDENTIAL_COMPLEMENT": "false",
    "RAG_MAX_RESULTS": "1",
    "MAX_QUESTOES_POR_RODADA": "3",
    "API_JOBS_DIR": ".jobs",
    "API_CONTEXTS_DIR": ".contexts",
    "RESEARCH_CACHE_DIR": ".cache/research",
    "GENERATION_MAX_WORKERS": "1",
    "JURISPRUDENCIA_FONTE_PRINCIPAL": "jurisprudencias_ai",
    "JURISPRUDENCIA_FONTE_RESERVA": "nenhuma",
    "EXORDIAL_MAX_CHAMADAS_POR_GERACAO": "3",
}


def estado_da_configuracao() -> dict[str, object]:
    """
    Fotografia do que está configurado e de onde veio, sem expor valor secreto.

    Existe para responder em um `curl` a pergunta que sobra depois de todo
    deploy: "as variáveis sobreviveram?". Até aqui só dava para inferir isso
    pelos quatro campos de `/quality/policy`, o que deixava justamente as
    chaves de API — as que somem — invisíveis.
    """
    segredos: dict[str, dict[str, object]] = {}
    for nome in VARIAVEIS_SECRETAS:
        origem = "ausente"
        via = None
        for alias in ALIASES.get(nome, (nome,)):
            valor, origem_alias = resolver(alias)
            if valor is not None:
                origem = origem_alias
                via = alias if alias != nome else None
                break
        registro: dict[str, object] = {"configurada": origem != "ausente", "origem": origem}
        if via:
            registro["via_alias"] = via
        segredos[nome] = registro

    config: dict[str, dict[str, object]] = {}
    for nome, padrao in VARIAVEIS_DE_CONFIG.items():
        valor, origem = resolver(nome)
        config[nome] = {
            "valor": valor if valor is not None else padrao,
            "origem": origem if origem != "ausente" else "default",
        }

    ausentes = [n for n, r in segredos.items() if not r["configurada"]]
    return {
        "secrets_dir": str(DIRETORIO_SECRETS),
        "secrets_dir_montado": DIRETORIO_SECRETS.is_dir(),
        "segredos": segredos,
        "configuracao": config,
        "segredos_ausentes": ausentes,
    }
