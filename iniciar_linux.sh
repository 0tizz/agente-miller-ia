#!/usr/bin/env bash
# MILLER · Arrancar en Linux (después de ./instalar_linux.sh)
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    echo "Primero instale MILLER:  ./instalar_linux.sh"; exit 1
fi
exec .venv/bin/python principal.py "$@"
