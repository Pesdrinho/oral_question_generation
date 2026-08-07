#!/usr/bin/env bash
#
# Arranque do container: converge o schema antes de servir tráfego.
#
# O deploy trocava a imagem mas nunca tocava o banco, então uma release que
# adicionasse tabelas subia com o schema velho e só quebrava em runtime, na
# primeira geração de questão. Aplicar as migrations aqui fecha essa lacuna
# sem exigir acesso manual ao console do Supabase.
#
# A política de falha é deliberada:
#   - migration quebrada (exit 1) aborta o arranque. Schema inconsistente é
#     pior do que indisponibilidade: gera questão com dado corrompido.
#   - banco fora do ar (exit 2) deixa a API subir mesmo assim, degradada. Os
#     endpoints que não dependem do banco continuam servindo, e o próximo
#     restart tenta de novo.
set -uo pipefail

MIGRATIONS_AGUARDAR="${MIGRATIONS_AGUARDAR:-120}"
ESTADO=/tmp/migrations_estado

if [ "${MIGRATIONS_AUTO:-true}" != "true" ]; then
    echo "[entrypoint] MIGRATIONS_AUTO=false — pulando migrations"
    echo "puladas" > "$ESTADO"
else
    echo "[entrypoint] aplicando migrations (aguardando o banco por até ${MIGRATIONS_AGUARDAR}s)"
    python /app/db/migrate.py up --aguardar "$MIGRATIONS_AGUARDAR"
    codigo=$?

    case "$codigo" in
        0)
            echo "[entrypoint] schema em dia"
            echo "ok" > "$ESTADO"
            ;;
        2)
            echo "[entrypoint] AVISO: banco indisponível. Subindo a API degradada —" \
                 "geração de questões vai falhar até o banco voltar." >&2
            echo "banco_indisponivel" > "$ESTADO"
            ;;
        *)
            echo "[entrypoint] ERRO: migration falhou (exit $codigo). Abortando:" \
                 "servir com schema inconsistente corromperia questões." >&2
            exit "$codigo"
            ;;
    esac
fi

echo "[entrypoint] iniciando uvicorn"
exec python -m uvicorn oral_question_generation.api:app --host 0.0.0.0 --port 8000
