"""MILLER · Formatos de audio en un solo sitio.

Todo el programa usa estas listas y estas funciones: el reproductor, el supervisor de biblioteca, la subida de música,
el explorador y el instalador. Así un formato nuevo se añade aquí y no en cinco sitios.

  - Listas: qué suena tal cual (REPRODUCIBLES), qué se pasa a mp3 con FFmpeg (CONVERTIBLES), qué se acepta al subir.
  - Identificación: identificar_contenido mira la firma real del archivo, sin fiarse de la extensión.
  - FFmpeg: buscar_ffmpeg encuentra el programa y comando_mp3 construye la orden de conversión.
"""
from __future__ import annotations

import shutil
import struct
import subprocess
import time
import threading
from pathlib import Path
from typing import Optional
from utilidades import plataforma

# Lo que pygame reproduce tal cual.
REPRODUCIBLES = frozenset({".mp3", ".wav", ".ogg", ".flac"})

# Audio que MILLER no reproduce y que FFmpeg convierte a mp3. Los .m4a (AAC de YouTube, iTunes…) están aquí.
CONVERTIBLES = frozenset({
    ".m4a", ".aac", ".wma", ".opus", ".aiff", ".aif", ".ape", ".wv", ".amr",
    ".ac3", ".dts", ".mka", ".mp2", ".ra", ".au", ".caf",
})

# Todo lo que no se reproduce tal cual: lo convertible y las partituras MIDI (que no son canciones grabadas).
NO_COMPATIBLES = CONVERTIBLES | {".mid", ".midi"}

# Lo que se acepta al subir música a la biblioteca.
CANCIONES = REPRODUCIBLES | CONVERTIBLES

# Lo que nunca es una canción, aunque se parezca por dentro: ni se abre.
AJENAS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf", ".txt", ".doc", ".docx", ".zip", ".rar", ".7z", ".json",
          ".ini", ".db", ".nfo", ".lrc", ".srt", ".m3u", ".m3u8", ".exe", ".py", ".html", ".csv", ".xls", ".xlsx"}

# Descargas a medias: no se tocan hasta que terminan.
TEMPORALES = {".part", ".crdownload", ".tmp", ".download", ".partial", ".!ut"}


# ------------------------------------------------------------ validación e identificación
# Validación estructural (sin dependencias; solo lee cabeceras)
_BR_V1 = {1: [0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448],
          2: [0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384],
          3: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]}
_BR_V2 = {1: [0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256],
          2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
          3: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}
_SR = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}

def _longitud_trama_mp3(c: bytes) -> int:
    if len(c) < 4 or c[0] != 0xFF or (c[1] & 0xE0) != 0xE0:
        return 0
    ver, capa_bits = (c[1] >> 3) & 3, (c[1] >> 1) & 3
    br_i, sr_i, pad = (c[2] >> 4) & 15, (c[2] >> 2) & 3, (c[2] >> 1) & 1
    if ver == 1 or capa_bits == 0 or br_i in (0, 15) or sr_i == 3:
        return 0
    capa = 4 - capa_bits
    br = (_BR_V1 if ver == 3 else _BR_V2)[capa][br_i] * 1000
    sr = _SR[ver][sr_i]
    if capa == 1:
        return (12 * br // sr + pad) * 4
    if capa == 2 or ver == 3:
        return 144 * br // sr + pad
    return 72 * br // sr + pad

def _inicio_tras_id3(f) -> int:
    f.seek(0)
    c = f.read(10)
    if len(c) == 10 and c[:3] == b"ID3" and all(b < 0x80 for b in c[6:10]):
        return 10 + ((c[6] << 21) | (c[7] << 14) | (c[8] << 7) | c[9]) + (10 if c[5] & 0x10 else 0)
    return 0

def _tipo_real(f) -> Optional[str]:
    f.seek(0)
    c = f.read(12)
    if c[:4] in (b"RIFF", b"RF64") and c[8:12] == b"WAVE":
        return "wav"
    if c[:4] == b"OggS":
        return "ogg"
    if c[:4] == b"fLaC":
        return "flac"
    ini = _inicio_tras_id3(f)
    if ini:
        f.seek(ini)
        return "flac" if f.read(4) == b"fLaC" else "mp3"
    if len(c) >= 2 and c[0] == 0xFF and (c[1] & 0xE0) == 0xE0 and (c[1] & 0x06):   # capa != 00 (00 = AAC)
        return "mp3"
    return None

def _validar_mp3(f, size):
    ini = _inicio_tras_id3(f)
    if ini >= size:
        return "danado", ["la etiqueta ID3 ocupa más que el archivo"]
    f.seek(ini)
    bloque = f.read(262144)
    pos = intentos = 0
    while intentos < 50000:
        i = bloque.find(b"\xff", pos)
        if i < 0:
            break
        intentos += 1
        pos = i + 1
        if i + 1 >= len(bloque) or (bloque[i + 1] & 0xE0) != 0xE0:
            continue
        validas, j, fin = 0, i, False
        while validas < 3:
            if j + 4 > len(bloque):
                fin = True
                break
            largo = _longitud_trama_mp3(bloque[j:j + 4])
            if not largo:
                break
            validas += 1
            j += largo
        if validas >= 3 or (fin and validas >= 1):
            return "ok", []
    return "danado", ["no se encontraron tramas MPEG válidas"]

def _validar_wav(f, size):
    f.seek(0)
    cab = f.read(12)
    if len(cab) < 12 or cab[:4] not in (b"RIFF", b"RF64") or cab[8:12] != b"WAVE":
        return "danado", ["cabecera RIFF/WAVE inválida"]
    pos, fmt, datos = 12, None, None
    while pos + 8 <= size:
        f.seek(pos)
        h = f.read(8)
        if len(h) < 8:
            break
        cid, csz = h[:4], struct.unpack("<I", h[4:])[0]
        if cid == b"fmt ":
            fmt = f.read(min(csz, 40))
        elif cid == b"data":
            datos = (pos + 8, csz)
            break
        pos += 8 + csz + (csz & 1)
    if fmt is None or len(fmt) < 16:
        return "danado", ["falta el bloque 'fmt '"]
    _tag, canales, tasa, _bps, alineacion, bits = struct.unpack("<HHIIHH", fmt[:16])
    if not (canales and tasa and alineacion and bits):
        return "danado", ["parámetros de formato inválidos"]
    if datos is None:
        return "danado", ["falta el bloque 'data'"]
    inicio, declarado = datos
    presente = size - inicio
    if presente <= 0:
        return "danado", ["no contiene muestras de audio"]
    if declarado not in (0, 0xFFFFFFFF) and presente < declarado:
        return "advertencia", [f"datos truncados (declarados {declarado} B, presentes {presente} B)"]
    return "ok", []

def _validar_ogg(f, size):
    f.seek(0)
    p = f.read(27)
    if len(p) < 27 or p[:4] != b"OggS" or p[4] != 0:
        return "danado", ["cabecera Ogg inválida"]
    tabla = f.read(p[26])
    if len(tabla) < p[26]:
        return "danado", ["primera página Ogg truncada"]
    cuerpo = f.read(sum(tabla))
    if not cuerpo.startswith((b"\x01vorbis", b"OpusHead", b"\x7fFLAC", b"Speex   ")):
        return "danado", ["cabecera de códec Ogg desconocida"]
    if f.read(4) != b"OggS":
        return "danado", ["falta la segunda página Ogg"]
    f.seek(max(0, size - 65536))
    if b"OggS" not in f.read():
        return "advertencia", ["sin página final (posible truncamiento)"]
    return "ok", []

def _validar_flac(f, size):
    ini = _inicio_tras_id3(f)
    f.seek(ini)
    if f.read(4) != b"fLaC":
        return "danado", ["marca 'fLaC' ausente"]
    pos, primero, ultimo, vueltas = ini + 4, True, False, 0
    while not ultimo and vueltas < 1000:
        vueltas += 1
        f.seek(pos)
        h = f.read(4)
        if len(h) < 4:
            return "danado", ["metadatos FLAC truncados"]
        ultimo, tipo, largo = bool(h[0] & 0x80), h[0] & 0x7F, int.from_bytes(h[1:4], "big")
        if tipo == 127:
            return "danado", ["bloque de metadatos FLAC inválido"]
        if primero:
            if tipo != 0 or largo != 34:
                return "danado", ["falta STREAMINFO"]
            si = f.read(34)
            if len(si) < 34 or ((si[10] << 12) | (si[11] << 4) | (si[12] >> 4)) == 0:
                return "danado", ["STREAMINFO inválido"]
            primero = False
        pos += 4 + largo
        if pos >= size:
            return "danado", ["los metadatos exceden el tamaño del archivo"]
    f.seek(pos)
    t = f.read(2)
    if len(t) < 2 or t[0] != 0xFF or (t[1] & 0xFC) != 0xF8:
        return "danado", ["no hay tramas de audio tras los metadatos"]
    return "ok", []
_VALIDADORES = {"mp3": _validar_mp3, "wav": _validar_wav, "ogg": _validar_ogg, "flac": _validar_flac}

def validar_estructura(f, size: int, ext: str, tamano_minimo: int = 64):
    """Valida cabeceras y estructura. Devuelve (estado, detalles)."""
    if size == 0:
        return "danado", ["archivo vacío"]
    if size < tamano_minimo:
        return "danado", [f"archivo demasiado pequeño ({size} bytes)"]
    esperado = ext.lower().lstrip(".")
    real = _tipo_real(f)
    validador = _VALIDADORES.get(real or esperado)
    if validador is None:
        return "advertencia", [f"formato {ext} no verificable estructuralmente"]
    estado, detalles = validador(f, size)
    if real and real != esperado:
        detalles = detalles + [f"la extensión {ext} no coincide con el contenido ({real})"]
        if estado == "ok":
            estado = "advertencia"
    return estado, detalles
# Identificación del contenido real (detección de archivos adulterados)
_FAMILIAS = {
    "mp3":  ({".mp3"}, ".mp3", ".mp3", "MP3"),
    "wav":  ({".wav", ".wave"}, ".wav", ".wav", "WAV"),
    "ogg":  ({".ogg", ".oga", ".opus", ".ogv"}, ".ogg", ".ogv", "OGG"),
    "flac": ({".flac"}, ".flac", ".flac", "FLAC"),
    "mp4":  ({".m4a", ".mp4", ".m4b", ".m4v", ".mov", ".3gp", ".aac"}, ".m4a", ".mp4", "MP4"),
    "webm": ({".webm", ".weba", ".mka", ".mkv"}, ".webm", ".webm", "WebM"),
    "mkv":  ({".mkv", ".mka", ".webm"}, ".mka", ".mkv", "Matroska"),
    "asf":  ({".wma", ".wmv", ".asf"}, ".wma", ".wmv", "Windows Media"),
    "aac":  ({".aac", ".adts"}, ".aac", ".aac", "AAC"),
    "amr":  ({".amr"}, ".amr", ".amr", "AMR"),
    "aiff": ({".aiff", ".aif", ".aifc"}, ".aiff", ".aiff", "AIFF"),
    "ape":  ({".ape"}, ".ape", ".ape", "Monkey's Audio"),
    "wv":   ({".wv"}, ".wv", ".wv", "WavPack"),
    "midi": ({".mid", ".midi"}, ".mid", ".mid", "MIDI"),
    "flv":  ({".flv"}, ".flv", ".flv", "FLV"),
    "avi":  ({".avi"}, ".avi", ".avi", "AVI"),
    "mpeg": ({".mpg", ".mpeg", ".vob"}, ".mpg", ".mpg", "MPEG"),
    "ts":   ({".ts", ".mts", ".m2ts"}, ".ts", ".ts", "MPEG-TS"),
}
TIPOS_COMPATIBLES = {"mp3", "wav", "ogg", "flac"}       # lo que pygame reproduce
_SOLO_VIDEO = {"flv", "avi", "mpeg", "ts"}               # contenedores de vídeo por naturaleza

def _cajas_mp4(f, inicio: int, fin: int, profundidad: int = 0):
    """Recorre cajas ISO-BMFF sin leer los datos: solo cabeceras (8-16 bytes cada una)."""
    pos, n = inicio, 0
    while pos + 8 <= fin and n < 4096:
        n += 1
        f.seek(pos)
        cab = f.read(8)
        if len(cab) < 8:
            return
        tam, tipo = struct.unpack(">I4s", cab)
        cabecera = 8
        if tam == 1:
            ext = f.read(8)
            if len(ext) < 8:
                return
            tam, cabecera = struct.unpack(">Q", ext)[0], 16
        elif tam == 0:
            tam = fin - pos
        if tam < cabecera:
            return
        yield tipo, pos + cabecera, pos + tam, profundidad
        pos += tam

def _pistas_mp4(f, size: int):
    """Devuelve (tiene_audio, tiene_video) leyendo moov/trak/mdia/hdlr."""
    audio = video = False
    for tipo, ini, fin, _ in _cajas_mp4(f, 0, size):
        if tipo != b"moov":
            continue
        for t2, i2, f2, _ in _cajas_mp4(f, ini, fin):
            if t2 != b"trak":
                continue
            for t3, i3, f3, _ in _cajas_mp4(f, i2, f2):
                if t3 != b"mdia":
                    continue
                for t4, i4, f4, _ in _cajas_mp4(f, i3, f3):
                    if t4 == b"hdlr":
                        f.seek(i4 + 8)
                        manejador = f.read(4)
                        audio |= manejador == b"soun"
                        video |= manejador == b"vide"
    return audio, video

def _pistas_matroska(f):
    f.seek(0)
    bloque = f.read(256 * 1024)
    return b"A_" in bloque and any(c in bloque for c in (b"A_OPUS", b"A_VORBIS", b"A_AAC", b"A_MPEG", b"A_FLAC", b"A_PCM", b"A_AC3")), \
        any(c in bloque for c in (b"V_VP8", b"V_VP9", b"V_AV1", b"V_MPEG4", b"V_MPEGH", b"V_MPEG2", b"V_THEORA"))

def identificar_contenido(f, size: int) -> Optional[dict]:
    """Identifica el tipo REAL por su firma, sin fiarse de la extensión."""
    f.seek(0)
    c = f.read(64)
    if len(c) < 12:
        return None
    real, audio, video = None, True, False
    if c[4:8] == b"ftyp":
        real = "mp4"
        try:
            audio, video = _pistas_mp4(f, size)
        except (OSError, struct.error):
            audio, video = True, False
    elif c[:4] == b"\x1aE\xdf\xa3":
        real = "webm" if b"webm" in c else "mkv"
        audio, video = _pistas_matroska(f)
    elif c[:16] == b"0&\xb2u\x8ef\xcf\x11\xa6\xd9\x00\xaa\x00b\xce\x6c":
        real = "asf"
        f.seek(0)
        cab = f.read(64 * 1024)
        video = b"\xc0\xef\x19\xbcM[\xcf\x11\xa8\xfd\x00\x80_\\D+" in cab   # ASF_Video_Media
    elif c[:4] in (b"RIFF", b"RF64") and c[8:12] == b"AVI ":
        real, video = "avi", True
    elif c[:4] == b"FORM" and c[8:12] in (b"AIFF", b"AIFC"):
        real = "aiff"
    elif c[:3] == b"FLV":
        real, video = "flv", True
    elif c[:4] == b"\x00\x00\x01\xba":
        real, video = "mpeg", True
    elif c[0] == 0x47 and size > 376:
        f.seek(188)
        if f.read(1) == b"\x47":
            real, video = "ts", True
    elif c[:6] == b"#!AMR\n" or c[:9] == b"#!AMR-WB\n":
        real = "amr"
    elif c[:4] == b"MAC ":
        real = "ape"
    elif c[:4] == b"wvpk":
        real = "wv"
    elif c[:4] == b"MThd":
        real = "midi"
    elif len(c) >= 2 and c[0] == 0xFF and (c[1] & 0xF6) == 0xF0:   # ADTS (capa 00)
        real = "aac"
    if real is None:
        real = _tipo_real(f)
        if real is None:
            return None
    if real == "ogg":                       # ¿la primera pista es vídeo (Theora / Daala)?
        f.seek(0)
        bloque = f.read(64 * 1024)
        video = b"\x80theora" in bloque or b"\x80daala" in bloque
        audio = any(x in bloque for x in (b"\x01vorbis", b"OpusHead", b"\x7fFLAC", b"Speex   "))
    nombre = _FAMILIAS[real][3]
    if real in _SOLO_VIDEO or video:
        descripcion = f"vídeo {nombre}" + (" con audio" if audio else " sin audio")
    else:
        descripcion = f"audio {nombre}"
    return {"real": real, "audio": bool(audio), "video": bool(video), "descripcion": descripcion}

def diagnosticar_extension(ext: str, info: Optional[dict]) -> Optional[dict]:
    """Compara la extensión con el contenido real. None si son coherentes o no se sabe. Un formato de solo audio que está
    bien nombrado pero MILLER no puede reproducir (.m4a, .opus, .wma, .webm…) vuelve con «coherente»: se convierte."""
    if not info:
        return None
    coherentes, ext_audio, ext_video, _ = _FAMILIAS[info["real"]]
    ext = ext.lower()
    if ext in coherentes:
        if (info["real"] in TIPOS_COMPATIBLES and ext in REPRODUCIBLES) or info["video"] or not info["audio"] or info["real"] == "midi":
            return None                          # se oye tal cual, o es un vídeo (los vídeos no se tocan)
        return {**info, "ext_actual": ext, "ext_correcta": ext, "compatible": False, "coherente": True}
    correcta = ext_video if info["video"] else ext_audio
    return {**info, "ext_actual": ext, "ext_correcta": correcta,
            "compatible": info["real"] in TIPOS_COMPATIBLES and not info["video"]}


# ------------------------------------------------------------ FFmpeg
def opciones_proceso() -> dict:
    """Opciones de subprocess: en Windows, sin ventana y con prioridad baja."""
    return plataforma.opciones_sin_ventana(baja_prioridad=True)


_FFMPEG_ENCONTRADO = {}          # (ruta_config, carpeta) → (ruta o None, momento): se busca una vez por sesión
_FFMPEG_CERROJO = threading.Lock()
_FFMPEG_REINTENTO_S = 60.0       # si no había, se vuelve a mirar pasado un minuto (por si lo instalan)


def buscar_ffmpeg(ruta_config=None, carpeta_modelos=None) -> Optional[str]:
    """Busca un FFmpeg que funcione: primero la ruta de la configuración, luego la copia de modelos/ y el PATH.
    Devuelve su ruta, o None si no hay ninguno. Cada candidato se prueba con «-version», UNA vez por sesión: antes el
    reproductor, el supervisor, el ecualizador y ENTORNO lanzaban cada uno su propio ffmpeg para comprobarlo."""
    clave = (str(ruta_config or ""), str(carpeta_modelos or ""))
    with _FFMPEG_CERROJO:
        guardado = _FFMPEG_ENCONTRADO.get(clave)
        if guardado is not None:
            ruta, momento = guardado
            if ruta is not None and Path(ruta).is_file():
                return ruta
            if ruta is None and time.monotonic() - momento < _FFMPEG_REINTENTO_S:
                return None
        ruta = _buscar_ffmpeg_sin_cache(ruta_config, carpeta_modelos)
        _FFMPEG_ENCONTRADO[clave] = (ruta, time.monotonic())
        return ruta


def _buscar_ffmpeg_sin_cache(ruta_config=None, carpeta_modelos=None) -> Optional[str]:
    nombres = (plataforma.ejecutable("ffmpeg"), "ffmpeg") if plataforma.ES_WINDOWS else ("ffmpeg",)
    candidatos = [Path(ruta_config)] if ruta_config else []
    for nombre in nombres:
        if carpeta_modelos:
            modelos = Path(carpeta_modelos)
            candidatos.append(modelos / "ffmpeg-master-gpl" / "bin" / nombre)
            try:
                candidatos += list(modelos.rglob(nombre))[:5] if modelos.is_dir() else []
            except OSError:
                pass
        if shutil.which(nombre):
            candidatos.append(Path(shutil.which(nombre)))
    for candidato in candidatos:
        try:
            if candidato.is_file() and subprocess.run([str(candidato), "-version"], stdin=subprocess.DEVNULL,
                                                      capture_output=True, timeout=10,
                                                      **opciones_proceso()).returncode == 0:
                return str(candidato)
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def comando_mp3(ffmpeg: str, origen: Path, destino: Path, tolerante: bool = False) -> list:
    """La orden de FFmpeg que pasa una canción a mp3. La usan el supervisor y la subida, así suenan igual.
    tolerante: intenta salvar un archivo con errores de lectura (el supervisor lo usa al recuperar dañados)."""
    aguante = ["-err_detect", "ignore_err", "-fflags", "+discardcorrupt+genpts"] if tolerante else []
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *aguante, "-i", str(origen),
            "-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-q:a", "2", "-map_metadata", "0",
            "-id3v2_version", "3", "-threads", "1", str(destino)]
