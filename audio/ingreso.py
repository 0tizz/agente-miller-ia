"""MILLER · Ingreso de música: lo que se sube pasa primero por el agente asistente.

Por cada archivo elegido, el agente:
  1. mira su contenido real (la firma del archivo), no solo la extensión, y rechaza lo que no es audio o está dañado;
  2. si MILLER no lo reproduce tal cual (.m4a, .aac, .wma… o un .mp3 que en realidad es otra cosa), lo pasa a mp3 con
     FFmpeg y comprueba que la duración no se haya recortado;
  3. le pone el nombre estándar «Artista - Canción» (audio/nombres.py), con los artistas que ya hay en la biblioteca;
  4. lo copia a la biblioteca. Si la canción ya está (mismo nombre estándar o el mismo contenido), no entra otra vez:
     la biblioteca no guarda copias.

Un archivo que falla alguna comprobación no entra. Las listas de formatos y la orden de FFmpeg están en utilidades/formatos.py.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from audio.nombres import artistas_de, estandar
from utilidades import duracion
from utilidades.formatos import (CANCIONES, REPRODUCIBLES, TIPOS_COMPATIBLES, comando_mp3, identificar_contenido,
                                 opciones_proceso, validar_estructura)

TIEMPO_CONVERSION_S = 300          # una canción larga se convierte en menos de esto
TAMANO_MINIMO_MP3 = 1024           # bytes: menos que esto no puede ser una canción


@dataclass
class Informe:
    entraron: list = field(default_factory=list)       # nombres con los que quedó cada canción en la biblioteca
    convertidas: list = field(default_factory=list)    # las que se pasaron a mp3
    rechazadas: list = field(default_factory=list)     # (nombre, motivo)
    repetidas: list = field(default_factory=list)      # (nombre subido, el que ya estaba en la biblioteca)
    sin_ffmpeg: bool = False                           # hizo falta convertir y no hay FFmpeg


class _Repetida(Exception):
    def __init__(self, existente):
        super().__init__(existente)
        self.existente = existente


class _Biblioteca:
    """Lo que ya hay en la biblioteca, para no meter la misma canción dos veces: por nombre estándar y por contenido."""
    def __init__(self, destino: Path):
        self.por_nombre, self.por_tamano = {}, {}
        for ruta in destino.rglob("*"):
            relativa = ruta.relative_to(destino).parts
            if "cuarentena" in relativa[:-1] or not ruta.is_file() or ruta.suffix.lower() not in CANCIONES:
                continue
            self.anotar(ruta)

    def anotar(self, ruta: Path):
        self.por_nombre.setdefault(ruta.stem.casefold(), ruta)
        try:
            self.por_tamano.setdefault(ruta.stat().st_size, []).append(ruta)
        except OSError:
            pass

    def con_nombre(self, stem: str):
        return self.por_nombre.get(stem.casefold())

    def igual_a(self, origen: Path):
        """El archivo de la biblioteca con exactamente el mismo contenido, o None. Solo se leen los del mismo tamaño."""
        try:
            candidatos = self.por_tamano.get(origen.stat().st_size, [])
        except OSError:
            return None
        if not candidatos:
            return None
        huella = _huella(origen)
        return next((c for c in candidatos if c.resolve() != origen.resolve() and _huella(c) == huella), None)


def _huella(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for trozo in iter(lambda: f.read(1 << 20), b""):
            h.update(trozo)
    return h.hexdigest()


class _Rechazo(Exception):
    def __init__(self, motivo, falta_ffmpeg=False):
        super().__init__(motivo)
        self.motivo, self.falta_ffmpeg = motivo, falta_ffmpeg


def ingresar(rutas, destino, ffmpeg: Optional[str] = None,
             al_avanzar: Optional[Callable[[str], None]] = None) -> Informe:
    """Pasa cada archivo de rutas por el agente y lo deja en destino (la biblioteca). Devuelve el informe."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    origenes = [Path(r) for r in rutas]
    existentes = {p.stem for p in destino.iterdir() if p.is_file()}
    artistas = artistas_de(sorted(existentes | {p.stem for p in origenes}))
    biblioteca = _Biblioteca(destino)
    informe = Informe()
    for origen in origenes:
        if al_avanzar is not None:
            al_avanzar(origen.name)
        try:
            nombre, convertida = _tratar(origen, destino, ffmpeg, artistas, biblioteca)
        except _Repetida as repetida:
            informe.repetidas.append((origen.name, repetida.existente))
        except _Rechazo as rechazo:
            informe.rechazadas.append((origen.name, rechazo.motivo))
            informe.sin_ffmpeg = informe.sin_ffmpeg or rechazo.falta_ffmpeg
        except OSError as error:
            informe.rechazadas.append((origen.name, f"no se pudo leer o copiar ({error.strerror or error})"))
        else:
            informe.entraron.append(nombre)
            if convertida:
                informe.convertidas.append(origen.name)
    return informe


def _tratar(origen: Path, destino: Path, ffmpeg: Optional[str], artistas: dict, biblioteca: _Biblioteca):
    """Una canción por el agente. Devuelve (nombre final, si se convirtió). Lanza _Rechazo si no debe entrar."""
    ext = origen.suffix.lower()
    if ext not in CANCIONES:
        raise _Rechazo(f"la extensión {ext or '(ninguna)'} no es de música")
    size = origen.stat().st_size
    if size == 0:
        raise _Rechazo("el archivo está vacío")
    with origen.open("rb") as f:
        info = identificar_contenido(f, size)
        if info is None:
            raise _Rechazo("no reconozco su contenido: no es un archivo de audio")
        if info["video"] or not info["audio"]:
            raise _Rechazo(f"es {info['descripcion']}, no una canción")
        tal_cual = info["real"] in TIPOS_COMPATIBLES and ext in REPRODUCIBLES
        if tal_cual:
            estado, detalles = validar_estructura(f, size, ext)
            if estado == "danado":
                raise _Rechazo("está dañado: " + "; ".join(detalles))
    nombre = _nombre_estandar(origen.stem, artistas)
    ya = biblioteca.con_nombre(nombre) or biblioteca.igual_a(origen)
    if ya is not None:
        raise _Repetida(ya.name)                     # la misma canción ya está: no se guarda una copia
    if tal_cual:
        destino_archivo = destino / (nombre + ext)
        shutil.copy2(origen, destino_archivo)
        biblioteca.anotar(destino_archivo)
        return destino_archivo.name, False
    if not ffmpeg:
        raise _Rechazo(f"es {info['descripcion']} y hace falta FFmpeg para pasarla a mp3: instálelo desde INSTALACIÓN",
                       falta_ffmpeg=True)
    with tempfile.TemporaryDirectory(prefix="miller_ingreso_") as carpeta:
        temporal = Path(carpeta) / "conversion.mp3"
        _convertir(ffmpeg, origen, temporal)
        _comprobar_mp3(ffmpeg, origen, temporal)
        destino_archivo = destino / (nombre + ".mp3")
        if destino_archivo.exists():
            raise _Repetida(destino_archivo.name)
        shutil.move(str(temporal), str(destino_archivo))
    biblioteca.anotar(destino_archivo)
    return destino_archivo.name, True


def _convertir(ffmpeg: str, origen: Path, destino: Path) -> None:
    try:
        r = subprocess.run(comando_mp3(ffmpeg, origen, destino), stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, errors="replace", timeout=TIEMPO_CONVERSION_S, **opciones_proceso())
    except (OSError, subprocess.SubprocessError) as error:
        raise _Rechazo(f"FFmpeg no pudo trabajar con el archivo ({error})")
    if r.returncode != 0 or not destino.is_file():
        raise _Rechazo("FFmpeg no pudo convertirla: " + (r.stderr or "").strip()[:120])


def _comprobar_mp3(ffmpeg: str, origen: Path, mp3: Path) -> None:
    """El mp3 nuevo debe leerse bien y durar casi lo mismo que el original (si no, la conversión se cortó)."""
    size = mp3.stat().st_size
    if size <= TAMANO_MINIMO_MP3:
        raise _Rechazo("la conversión salió vacía")
    with mp3.open("rb") as f:
        estado, detalles = validar_estructura(f, size, ".mp3", TAMANO_MINIMO_MP3)
    if estado == "danado":
        raise _Rechazo("la conversión salió dañada: " + "; ".join(detalles))
    antes, despues = duracion.medir(origen, ffmpeg), duracion.medir(mp3, ffmpeg)
    if antes and despues and despues < antes * 0.9:
        raise _Rechazo(f"la conversión se cortó ({despues:.0f} s de {antes:.0f} s)")


def _nombre_estandar(stem: str, artistas: dict) -> str:
    return estandar(stem, artistas, None).strip() or stem


def resumen(informe: Informe) -> str:
    """Lo que MILLER dice al terminar: en estilo militar y breve."""
    partes = []
    n = len(informe.entraron)
    if n:
        texto = f"Afirmativo, señor. Entr{'ó' if n == 1 else 'aron'} {n} {'canción' if n == 1 else 'canciones'} a la biblioteca"
        c = len(informe.convertidas)
        if c:
            texto += f", {c} pasada{'s' if c > 1 else ''} a mp3"
        partes.append(texto + ".")
    elif not informe.repetidas:
        partes.append("Negativo, señor. Ninguna canción entró en la biblioteca.")
    if informe.repetidas:
        r = len(informe.repetidas)
        partes.append(f"{'Afirmativo, señor. ' if not n else ''}{r} ya {'estaba' if r == 1 else 'estaban'} en la biblioteca: "
                      "no guardé copias.")
    if informe.rechazadas:
        muestra = "; ".join(f"{nombre} ({motivo})" for nombre, motivo in informe.rechazadas[:3])
        mas = len(informe.rechazadas) - 3
        partes.append(f"No entraron {len(informe.rechazadas)}: {muestra}" + (f" y {mas} más" if mas > 0 else "") + ".")
    if informe.sin_ffmpeg:
        partes.append("Para pasar .m4a y otros formatos a mp3 necesito FFmpeg: instálelo desde INSTALACIÓN.")
    return " ".join(partes)
