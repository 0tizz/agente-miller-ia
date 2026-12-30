"""Duración y onda de una pista, medidas con ffmpeg y guardadas en caché.

La primera vez que se pide un archivo, la medición se hace en un hilo aparte: duracion_de devuelve None
hasta que está lista. Un archivo que ffmpeg no puede leer se marca una sola vez y no se vuelve a medir.
"""
import array
import re
import subprocess
import threading

from utilidades.formatos import opciones_proceso

_RE_DURACION = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_cache = {}                 # ruta -> segundos (None si no se pudo leer)
_midiendo = set()
_candado = threading.Lock()


def analizar_salida(texto):
    """Saca los segundos de la línea 'Duration: HH:MM:SS.cc' que escribe ffmpeg. None si no aparece."""
    m = _RE_DURACION.search(texto or "")
    if not m:
        return None
    horas, minutos, segundos = m.groups()
    total = int(horas) * 3600 + int(minutos) * 60 + float(segundos)
    return total if total > 0 else None


def formatear(segundos):
    """0:05, 3:07, 1:02:05. Sin dato, --:--."""
    if segundos is None:
        return "--:--"
    s = max(0, int(segundos))
    horas, resto = divmod(s, 3600)
    minutos, s = divmod(resto, 60)
    return f"{horas}:{minutos:02d}:{s:02d}" if horas else f"{minutos}:{s:02d}"


def fraccion(posicion, duracion):
    """Parte recorrida de la pista, entre 0 y 1. Sin duración conocida, 0."""
    if posicion is None or not duracion or duracion <= 0:
        return 0.0
    return min(1.0, max(0.0, float(posicion) / float(duracion)))


def medir(ruta, ffmpeg):
    """Duración en segundos de un archivo, leída con ffmpeg (síncrono). None si no se puede leer."""
    extra = opciones_proceso()
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(ruta)], capture_output=True, text=True,
                           errors="replace", stdin=subprocess.DEVNULL, timeout=60, **extra)
        return analizar_salida(r.stderr)
    except Exception:
        return None


def duracion_de(ruta, ffmpeg):
    """Segundos de la pista si ya se conocen. La primera vez lanza la medición en segundo plano y devuelve None."""
    clave = str(ruta)
    with _candado:
        if clave in _cache:
            return _cache[clave]
        if not ffmpeg or clave in _midiendo:
            return None
        _midiendo.add(clave)

    def trabajar():
        total = medir(clave, ffmpeg)
        with _candado:
            _cache[clave] = total
            _midiendo.discard(clave)

    threading.Thread(target=trabajar, daemon=True).start()
    return None


# ------------------------------------------------------------ onda: cuánto suena en cada momento
ONDA_POR_SEGUNDO = 20
_FRECUENCIA = 4000                               # de sobra para saber cuánto golpea la música
_ondas = {}                                      # ruta -> bytes (0-255 cada 1/20 s) o None si no se pudo. Solo las últimas


def _medir_onda(ruta, ffmpeg):
    extra = opciones_proceso()
    try:
        r = subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-t", "1200", "-i", str(ruta), "-vn", "-ac", "1", "-ar", str(_FRECUENCIA), "-f", "s16le", "-"],
                           capture_output=True, stdin=subprocess.DEVNULL, timeout=90, **extra)
        muestras = array.array("h")
        muestras.frombytes(r.stdout[:len(r.stdout) // 2 * 2])
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    paso = _FRECUENCIA // ONDA_POR_SEGUNDO
    picos = [max(max(t), -min(t)) for t in (muestras[i:i + paso] for i in range(0, len(muestras) - paso, paso))]
    if not picos:
        return None
    orden = sorted(picos)
    bajo, alto = orden[len(orden) // 10], max(1, orden[len(orden) * 97 // 100])      # se mide respecto a la propia canción
    return bytes(max(0, min(255, round(255 * (v - bajo * 0.6) / max(1, alto - bajo * 0.6)))) for v in picos)


def onda_de(ruta, ffmpeg):
    """La onda si ya está lista. La primera vez se mide en segundo plano y devuelve None."""
    clave = str(ruta)
    with _candado:
        if clave in _ondas:
            return _ondas[clave]
        if not ffmpeg or ("onda", clave) in _midiendo:
            return None
        _midiendo.add(("onda", clave))

    def trabajar():
        onda = _medir_onda(clave, ffmpeg)
        with _candado:
            _ondas[clave] = onda
            while len(_ondas) > 4:
                _ondas.pop(next(iter(_ondas)))
            _midiendo.discard(("onda", clave))

    threading.Thread(target=trabajar, daemon=True, name="MILLER-Onda").start()
    return None


def golpe(onda, posicion):
    """0-1: cuánto suena en ese segundo."""
    i = int(max(0.0, posicion or 0.0) * ONDA_POR_SEGUNDO)
    return onda[i] / 255 if onda and i < len(onda) else 0.0
