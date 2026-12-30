"""Cómo suena una canción y en qué momento se escucha: lo que la red del sonido del reproductor necesita.

analizar() decodifica con ffmpeg unos 45 s del centro del tema (mono, 11 025 Hz) y mide cuatro rasgos:
  - energia:  lo fuerte que suena en promedio (0 suave, 1 muy fuerte)
  - tempo:    pulsos por minuto estimados por autocorrelación de los golpes (60-180)
  - brillo:   cuántos agudos tiene (cruces por cero de la onda)
  - dinamica: cuánto cambia su volumen de un momento a otro (0 plana, 1 muy cambiante)
Todo en Python puro (sin numpy). Una canción tarda en analizarse menos de un segundo.

caracteristicas() los deja entre 0 y 1 para la red; contexto() describe la hora y el día de la escucha.

bordes() recorre el tema entero una vez y mide lo que el reproductor necesita para sonar parejo y sin huecos:
  - lufs:   sonoridad integrada (EBU R128, como la que usan las plataformas). Sirve para nivelar el volumen.
  - inicio: segundos de silencio al principio (se saltan al empezar).
  - fin:    dónde acaba el sonido de verdad (el silencio del final no se espera).
  - dur:    duración total.
cola_de_salida() decodifica un trozo del tema en PCM para mezclarlo con el siguiente (crossfade).
"""
import array
import math
import re
import subprocess
import time

from utilidades.formatos import opciones_proceso

VERSION = 1
FRECUENCIA = 11025
SEGUNDOS = 45
_PASO = 128                       # muestras por golpe: ~86 golpes por segundo
_TEMPO_MIN, _TEMPO_MAX = 60, 180


def _decodificar(ruta, ffmpeg, desde):
    orden = [ffmpeg, "-v", "error", "-nostdin"]
    if desde:
        orden += ["-ss", str(desde)]
    orden += ["-t", str(SEGUNDOS), "-i", str(ruta), "-vn", "-ac", "1", "-ar", str(FRECUENCIA), "-f", "s16le", "-"]
    r = subprocess.run(orden, capture_output=True, stdin=subprocess.DEVNULL, timeout=60, **opciones_proceso())
    muestras = array.array("h")
    muestras.frombytes(r.stdout[:len(r.stdout) // 2 * 2])
    return muestras


def _tempo(envolvente):
    """Pulsos por minuto: el retardo en el que los golpes más se parecen a sí mismos."""
    golpes = [max(0.0, b - a) for a, b in zip(envolvente, envolvente[1:])]
    if len(golpes) < 200 or not any(golpes):
        return None
    media = sum(golpes) / len(golpes)
    golpes = [g - media for g in golpes]
    varianza = sum(g * g for g in golpes) / len(golpes)
    if not varianza:
        return None
    por_segundo = FRECUENCIA / _PASO

    def parecido(retardo):
        return sum(a * b for a, b in zip(golpes, golpes[retardo:])) / (len(golpes) - retardo) / varianza
    mejor, retardo_mejor = None, None
    for retardo in range(int(por_segundo * 60 / _TEMPO_MAX), int(por_segundo * 60 / _TEMPO_MIN) + 1):
        pulsos = 60 * por_segundo / retardo
        nota = parecido(retardo) * math.exp(-0.5 * math.log2(pulsos / 120) ** 2)   # el doble o la mitad de tempo se
        if mejor is None or nota > mejor:                                          # parecen: se prefiere el habitual
            mejor, retardo_mejor = nota, retardo
    if mejor is None or mejor < 0.15:                                        # sin pulso claro (un tono, un ambiente)
        return None
    pulsos = 60 * por_segundo / retardo_mejor
    if pulsos < 90:                                  # lento: si a doble velocidad también late fuerte, era el doble
        doble = max((parecido(r), r) for r in (retardo_mejor // 2, (retardo_mejor + 1) // 2))
        if doble[0] >= 0.5 * parecido(retardo_mejor) and 60 * por_segundo / doble[1] <= _TEMPO_MAX:
            pulsos = 60 * por_segundo / doble[1]
    return round(pulsos, 1)


def medir(muestras):
    """Los cuatro rasgos de unas muestras s16. None si no hay sonido suficiente."""
    if len(muestras) < FRECUENCIA * 3:
        return None
    envolvente = []
    for i in range(0, len(muestras) - _PASO, _PASO):
        trozo = muestras[i:i + _PASO]
        envolvente.append(math.sqrt(sum(v * v for v in trozo) / _PASO))
    rms = math.sqrt(sum(e * e for e in envolvente) / len(envolvente))
    if rms < 30:                                      # silencio
        return None
    db = 20 * math.log10(rms / 32768)
    cruces = sum(1 for a, b in zip(muestras, muestras[1:]) if (a < 0) != (b < 0))
    tasa_cruces = cruces / len(muestras)
    medio_segundo = max(1, int(FRECUENCIA / _PASO / 2))      # dinámica: volumen cada medio segundo
    bloques = [sum(envolvente[i:i + medio_segundo]) / medio_segundo for i in range(0, len(envolvente) - medio_segundo + 1, medio_segundo)]
    media = sum(bloques) / len(bloques)
    variacion = math.sqrt(sum((b - media) ** 2 for b in bloques) / len(bloques)) / media if media else 0
    return {"v": VERSION, "energia": round(max(0.0, min(1.0, (db + 40) / 34)), 3),
            "tempo": _tempo(envolvente), "brillo": round(min(1.0, tasa_cruces / 0.4), 3),
            "dinamica": round(min(1.0, variacion), 3)}


def analizar(ruta, ffmpeg):
    """Rasgos del sonido de un archivo, o None si ffmpeg no puede leerlo o está en silencio."""
    if not ffmpeg:
        return None
    try:
        muestras = _decodificar(ruta, ffmpeg, 30)
        if len(muestras) < FRECUENCIA * 10:              # tema corto: se analiza desde el principio
            muestras = _decodificar(ruta, ffmpeg, 0)
        return medir(muestras)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def caracteristicas(rasgos):
    """Los rasgos entre 0 y 1, en orden fijo para la red. None si no hay rasgos válidos."""
    if not isinstance(rasgos, dict) or rasgos.get("v") != VERSION:
        return None
    tempo = rasgos.get("tempo")
    tempo = (min(_TEMPO_MAX, max(_TEMPO_MIN, float(tempo))) - _TEMPO_MIN) / (_TEMPO_MAX - _TEMPO_MIN) if tempo else 0.5
    try:
        return [float(rasgos["energia"]), tempo, float(rasgos["brillo"]), float(rasgos["dinamica"])]
    except (KeyError, TypeError, ValueError):
        return None


def contexto(momento=None):
    """La hora del día como un círculo (las 23 h quedan junto a la 1 h) y si es fin de semana."""
    t = time.localtime(momento if momento is not None else time.time())
    return contexto_hora(t.tm_hour + t.tm_min / 60, t.tm_wday >= 5)


def contexto_hora(hora, fin_de_semana=False):
    angulo = 2 * math.pi * float(hora) / 24
    return [round(math.sin(angulo), 4), round(math.cos(angulo), 4), 1.0 if fin_de_semana else 0.0]


def franja(momento=None):
    """mañana, tarde, noche o madrugada."""
    h = time.localtime(momento if momento is not None else time.time()).tm_hour
    return "madrugada" if h < 6 else "mañana" if h < 12 else "tarde" if h < 19 else "noche"


# ======================================================================================================================
# BORDES Y SONORIDAD (nivelar el volumen, saltar silencios)
# ======================================================================================================================
VERSION_BORDES = 1
UMBRAL_SILENCIO_DB = -50                   # por debajo de esto se considera silencio
SILENCIO_MINIMO = 0.3                      # s: un silencio más corto es parte de la música
INICIO_MAXIMO = 20.0                       # s: una intro silenciosa más larga se respeta (puede ser intencional)
FINAL_MAXIMO = 60.0                        # s: silencio final que se puede ahorrar


def _segundos(texto):
    h, m, s = texto.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def leer_bordes(salida):
    """De lo que escribe ffmpeg (silencedetect + ebur128 o volumedetect): el diccionario de bordes, o None."""
    duracion = re.search(r"Duration:\s*(\d+:\d+:[\d.]+)", salida)
    dur = _segundos(duracion.group(1)) if duracion else None
    if not dur or dur <= 0:
        return None
    silencios, abierto = [], None
    for linea in salida.splitlines():
        m = re.search(r"silence_start:\s*(-?[\d.]+)", linea)
        if m:
            abierto = max(0.0, float(m.group(1)))
            continue
        m = re.search(r"silence_end:\s*(-?[\d.]+)", linea)
        if m and abierto is not None:
            silencios.append((abierto, float(m.group(1))))
            abierto = None
    if abierto is not None:                               # el silencio llega hasta el final
        silencios.append((abierto, dur))
    inicio, fin = 0.0, dur
    for a, b in silencios:
        if a <= 0.05 and b <= INICIO_MAXIMO and b < dur * 0.5:
            inicio = b
        if b >= dur - 0.15 and dur - a <= FINAL_MAXIMO and a > dur * 0.5:
            fin = a
    if fin - inicio < 5:                                  # casi todo es silencio: no se toca nada
        inicio, fin = 0.0, dur
    integrada = re.findall(r"I:\s*(-?[\d.]+)\s*LUFS", salida)
    media = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", salida)
    if integrada:
        nivel, medida = float(integrada[-1]), "lufs"
    elif media:
        nivel, medida = float(media.group(1)), "media"
    else:
        nivel, medida = None, None
    if nivel is not None and nivel <= -70:                # silencio total: no hay sonoridad que nivelar
        nivel, medida = None, None
    return {"vb": VERSION_BORDES, "lufs": nivel, "medida": medida, "inicio": round(inicio, 2), "fin": round(fin, 2),
            "dur": round(dur, 2)}


def bordes(ruta, ffmpeg):
    """Sonoridad y silencios del tema entero. None si ffmpeg no puede leerlo."""
    if not ffmpeg:
        return None
    silencio = f"silencedetect=n={UMBRAL_SILENCIO_DB}dB:d={SILENCIO_MINIMO}"
    for filtro in (f"{silencio},ebur128=framelog=verbose", f"{silencio},volumedetect"):   # el 2.º, si ebur128 no existe
        orden = [ffmpeg, "-hide_banner", "-nostats", "-nostdin", "-i", str(ruta), "-vn", "-af", filtro, "-f", "null", "-"]
        try:
            r = subprocess.run(orden, capture_output=True, stdin=subprocess.DEVNULL, timeout=180, **opciones_proceso())
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
        salida = (r.stderr or b"").decode("utf-8", "replace")
        if r.returncode == 0:
            return leer_bordes(salida)
    return None


def ganancia(nivel, referencia, minimo=0.5, maximo=1.8):
    """Cuánto multiplicar el volumen para que un tema de «nivel» suene como «referencia» (dB → factor)."""
    if nivel is None or referencia is None:
        return 1.0
    return round(max(minimo, min(maximo, 10 ** ((referencia - nivel) / 20))), 3)


def cola_de_salida(ruta, ffmpeg, desde, segundos, frecuencia, canales, flotante=False):
    """PCM intercalado del tramo [desde, desde+segundos] en el formato del mezclador (s16 o f32). b'' si falla."""
    if not ffmpeg or segundos <= 0:
        return b""
    orden = [ffmpeg, "-v", "error", "-nostdin", "-ss", f"{max(0.0, desde):.3f}", "-t", f"{segundos:.3f}", "-i", str(ruta),
             "-vn", "-ac", str(int(canales)), "-ar", str(int(frecuencia)), "-f", "f32le" if flotante else "s16le", "-"]
    try:
        r = subprocess.run(orden, capture_output=True, stdin=subprocess.DEVNULL, timeout=20, **opciones_proceso())
    except (OSError, ValueError, subprocess.SubprocessError):
        return b""
    cuadro = int(canales) * (4 if flotante else 2)
    datos = r.stdout or b""
    return datos[:len(datos) // cuadro * cuadro]
