#!/usr/bin/env bash
# MILLER · Instalación en Linux (Ubuntu, Debian, Mint, Pop!_OS…) en un solo paso.
#   1. Paquetes del sistema: ventana (Tk), micrófono (PortAudio), ffmpeg y portapapeles (xclip).
#   2. Un entorno de Python propio en .venv (no toca el Python del sistema).
#   3. Las librerías de requirements.txt.
#   4. Los modelos de voz y de comprensión (python principal.py --instalar), solo desde URLs fijas.
# Uso:   chmod +x instalar_linux.sh && ./instalar_linux.sh
# Luego: ./iniciar_linux.sh
set -euo pipefail
cd "$(dirname "$0")"

# Python: el que diga MILLER_PYTHON; si no, el 3.13 si está; si no, el python3 del sistema (3.10 o más nuevo).
#   Ejemplo:  MILLER_PYTHON=python3.12 ./instalar_linux.sh
PY="$(command -v "${MILLER_PYTHON:-}" 2>/dev/null || command -v python3.13 || command -v python3 || true)"
if [ -z "$PY" ]; then
    echo "No encuentro Python 3. Instálelo con: sudo apt install python3 python3-venv"; exit 1
fi
VERSION="$("$PY" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
    || { echo "MILLER necesita Python 3.10 o más nuevo (tiene $VERSION)."; exit 1; }
echo "== Python $VERSION ($PY)"

# 1. Paquetes del sistema
if command -v apt-get >/dev/null 2>&1; then
    SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"
    TK="python3-tk"
    if apt-cache show "python$VERSION-tk" >/dev/null 2>&1; then
        TK="python$VERSION-tk"                       # el Tk de esa versión exacta (p. ej. 3.13 de deadsnakes)
    fi
    echo "== Paquetes del sistema (pedirá su contraseña)"
    $SUDO apt-get update -q
    $SUDO apt-get install -y -q "$TK" "python$VERSION-venv" portaudio19-dev ffmpeg xclip \
        || $SUDO apt-get install -y -q "$TK" python3-venv portaudio19-dev ffmpeg xclip
    $SUDO apt-get install -y -q espeak-ng libespeak1 >/dev/null 2>&1 \
        || echo "   (opcional) La voz de respaldo espeak no se instaló; MILLER usa su voz neural."
else
    echo "== No es un sistema con apt: instale a mano Tk para Python, PortAudio (dev), ffmpeg y xclip."
fi
"$PY" -c 'import tkinter' 2>/dev/null || { echo "Falta Tk para Python $VERSION (python$VERSION-tk)."; exit 1; }

# 2. Entorno propio
if [ ! -x .venv/bin/python ]; then
    echo "== Creando el entorno .venv"
    "$PY" -m venv .venv
fi
.venv/bin/python -m pip install -q --upgrade pip

# 3. Librerías
echo "== Instalando librerías (requirements.txt)"
.venv/bin/python -m pip install -r requirements.txt

# 4. Modelos (voz, voces, comprensión). Si falla la red, se puede repetir luego desde PERFIL › INSTALACIÓN.
echo "== Descargando modelos (puede tardar)"
.venv/bin/python principal.py --instalar || echo "Algún modelo no se pudo bajar: repítalo con ./instalar_linux.sh o desde PERFIL."

chmod +x iniciar_linux.sh 2>/dev/null || true
echo
echo "Listo. Para abrir MILLER:   ./iniciar_linux.sh"
