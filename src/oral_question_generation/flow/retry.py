"""
Repetição das etapas essenciais quando o erro é de transporte.

`EssentialStepFailedError` existe para impedir **conteúdo sem lastro**: quando
uma crew falha, o flow para em vez de substituir o resultado por texto
fabricado. Repetir a chamada não viola essa regra — a evidência já está
congelada no bundle antes da geração começar, e uma segunda tentativa deriva do
mesmo material. O que a regra proíbe é inventar substituto, não tentar de novo.

Medido em 10/08/2026, três de seis execuções morreram na Question Crew por erro
transitório do provedor, cada uma perdendo uma geração de dois minutos já paga
(pesquisa em fonte oficial inclusive).

**O que não se repete.** Erro permanente repetido é só latência: um HTTP 400 é
incompatibilidade de contrato e volta idêntico na segunda tentativa. Pior, um
retry que engole erro de regra de negócio — padrão de resposta curto demais, por
exemplo — transformaria um defeito de qualidade em três chamadas caras com o
mesmo desfecho.

Este módulo não usa `utils.error_handler.create_recovery_function` de propósito:
aquele repete qualquer exceção e devolve `fallback_value` ao esgotar, que é
exatamente o comportamento que o fail-closed veio eliminar.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

from .exceptions import FlowAbortedError

T = TypeVar("T")

TENTATIVAS_PADRAO = 3
ESPERA_INICIAL_SEGUNDOS = 2.0

# Marcas de erro que uma segunda tentativa pode resolver. Comparadas contra a
# mensagem em minúsculas, porque o que chega aqui é `litellm.APIError` e
# parentes, cujo tipo não distingue causa — a informação útil está no texto.
MARCAS_TRANSITORIAS: tuple[str, ...] = (
    # O provedor respondeu 200 com conteúdo vazio. É a falha mais comum dos
    # modelos com raciocínio interno dentro do laço do agente.
    "none or empty",
    "invalid response from llm",
    # Transporte.
    "timeout",
    "timed out",
    "connection",
    "read operation",
    # Limite e indisponibilidade do provedor.
    "rate limit",
    "429",
    "500",
    "502",
    "503",
    "504",
    "overloaded",
    "service unavailable",
    "internal server error",
    # O modelo respondeu, mas fora do formato esperado. Repetir costuma
    # resolver; é variação de amostragem, não erro de contrato.
    "output não estruturado",
    "não estruturado ou campos obrigatórios",
)

# Marcas que vencem as de cima. HTTP 400 é o provedor recusando o formato da
# requisição — repetir devolve o mesmo 400, como se mediu com os modelos
# Anthropic pela rota do OpenRouter (ver `docs/DECISAO_MODELO_GERACAO.md`).
MARCAS_PERMANENTES: tuple[str, ...] = (
    "400",
    "bad request",
    "invalid_request_error",
    "authentication",
    "api key",
    "não admite fallback",
)


def e_transitorio(erro: BaseException) -> bool:
    """
    Uma nova tentativa tem chance de mudar o desfecho?

    Erros de regra de negócio (`FlowAbortedError`) nunca são transitórios: eles
    representam uma decisão do fluxo — "este padrão de resposta é curto demais"
    —, e repetir a chamada não muda a decisão, só a encarece.
    """
    if isinstance(erro, FlowAbortedError):
        return False

    mensagem = str(erro).lower()
    if any(marca in mensagem for marca in MARCAS_PERMANENTES):
        return False
    return any(marca in mensagem for marca in MARCAS_TRANSITORIAS)


def executar_com_retry(
    nome: str,
    funcao: Callable[[], T],
    *,
    tentativas: int = TENTATIVAS_PADRAO,
    espera_inicial: float = ESPERA_INICIAL_SEGUNDOS,
    ao_repetir: Callable[[int, BaseException], None] | None = None,
) -> T:
    """
    Executa `funcao`, repetindo enquanto o erro for transitório.

    O modelo **não** muda entre tentativas. Manter o mesmo mantém a saída
    auditável (a questão não sai de um modelo diferente do declarado) e mantém
    honesta a medição de instabilidade — que é o dado de que precisamos para
    decidir se um modelo serve.

    Args:
        nome: etapa, para o registro de quem chama.
        funcao: chamada sem argumentos a executar.
        tentativas: total de tentativas, incluindo a primeira.
        espera_inicial: segundos antes da segunda tentativa; triplica a cada
            repetição (2 s, 6 s), o que dá ao provedor tempo de se recuperar de
            uma janela de indisponibilidade sem estourar o tempo da geração.
        ao_repetir: chamado antes de cada nova tentativa, com o número da
            tentativa que vai começar e o erro que a motivou. É por onde o
            chamador registra a repetição — retry silencioso esconde modelo
            degradando, que é justamente o que se quer enxergar.

    Returns:
        O que `funcao` devolver.

    Raises:
        O último erro, quando as tentativas se esgotam ou o erro é permanente.
    """
    espera = espera_inicial

    for tentativa in range(1, tentativas + 1):
        try:
            return funcao()
        except BaseException as erro:
            ultima = tentativa >= tentativas
            if ultima or not e_transitorio(erro):
                raise

            if ao_repetir is not None:
                ao_repetir(tentativa + 1, erro)

            if espera > 0:
                time.sleep(espera)
            espera *= 3

    # Inalcançável: o laço ou devolve, ou relança.
    raise AssertionError(f"laço de retry de '{nome}' terminou sem resultado")
