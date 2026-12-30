# MILLER

Asistente de voz en español que funciona **en su propio equipo**: escucha, responde, pone y organiza su música, y trae
capacidades que no necesitan internet (listas, gastos, documentos, problemas de matemáticas, adivinanzas…).

La guía completa de órdenes y comportamiento está en [LEEME.txt](LEEME.txt).

## Requisitos

- Python **3.10 a 3.13** (recomendado 3.13), de 64 bits.
- Windows 10/11 o Linux (Ubuntu, Debian, Mint…). Un micrófono y altavoces para hablarle.
- Unos 400 MB para los modelos de voz y comprensión, que se descargan aparte (no están en el repositorio).

## Instalar en Linux

```bash
git clone https://github.com/0tizz/agente-miller-ia.git
cd agente-miller-ia
./instalar_linux.sh        # paquetes del sistema, entorno .venv, librerías y modelos (pide su contraseña)
./iniciar_linux.sh         # abre MILLER
```

El script instala con `apt` lo que no viene con pip: `python3-tk` (la ventana), `portaudio19-dev` (el micrófono),
`ffmpeg`, `xclip` (portapapeles) y, opcional, `espeak-ng` (voz de respaldo). En otras distribuciones instale esos equivalentes y siga los pasos de Windows.

## Instalar en Windows

1. Instale Python 3.13 de 64 bits desde python.org (marque «Add python.exe to PATH»).
2. En la carpeta del proyecto:

```bat
python -m pip install -r requirements.txt
python principal.py --instalar
python principal.py
```

`--instalar` descarga el reconocimiento de voz, la voz de MILLER, FFmpeg y el modelo de comprensión, solo desde URLs
fijas (ver `utilidades/instalador.py`). También se puede hacer desde la ventana: **PERFIL › INSTALACIÓN**.
Para crear un `.exe`, doble clic en `compilar_exe.bat`.

## Primer arranque

- Póngale nombre una sola vez en **PERFIL › INSTALACIÓN** (si lo deja vacío, se queda como «Miller»).
- Ponga sus canciones en la carpeta `audios/` (no se incluyen: tienen derechos de autor).
- Hable diciendo su nombre: «Miller, pon música», «Miller, qué hora es», «Miller, cuéntame una adivinanza».
- Si falta algo, MILLER lo dice al arrancar con el comando exacto para instalarlo, y sigue con lo que tiene.

## Privacidad

Todo lo que aprende (memoria, gastos, listas, conversación) se queda en `datos/`, firmado y, en Linux, legible solo por
su usuario. Esa carpeta, sus canciones y los modelos nunca se suben al repositorio.

## Pruebas

```bash
python test/probar_cerebro.py          # cada test/probar_*.py prueba una parte
```

Las pruebas trabajan con copias temporales; algunas necesitan micrófono, Vosk o las voces instaladas.
