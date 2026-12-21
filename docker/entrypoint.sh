#!/bin/sh
# Entrada da imagem oficial.
#   docker run ... IMAGEM run --profile x ...   -> tfz run --profile x ...
#   docker run ... IMAGEM aws sso login ...     -> aws sso login ...   (qualquer comando da imagem)
set -e

if [ "$#" -eq 0 ]; then
  exec tfz --help
fi

case "$1" in
  -*) exec tfz "$@" ;;
esac

# Subcomandos do tfz não são executáveis; qualquer outro nome que exista no PATH é executado.
if command -v "$1" >/dev/null 2>&1; then
  exec "$@"
fi
exec tfz "$@"
