"""Carátulas de las canciones para las tarjetas de la biblioteca.

De dónde sale cada carátula, por orden:
  1. La que trae el propio archivo (ID3 en MP3, la portada de un M4A…), sacada con FFmpeg.
  2. Si no trae y configuracion.TARJETA_CARATULA_INTERNET lo permite: el catálogo público de iTunes, buscando solo
     «artista título». Se acepta únicamente si el artista coincide, para no poner la portada de otro disco.
     Como mucho una consulta cada pocos segundos (el catálogo limita las consultas por minuto).
Se guardan como PNG cuadrado en datos/cache/caratulas (Tk muestra PNG sin librerías extra). Una canción sin carátula
se recuerda 30 días para no volver a buscarla. El archivo de audio no se modifica nunca.

pedir(ruta, listo) responde al momento si ya se conoce (bytes PNG, o b"" si no tiene). Si no, la busca un hilo aparte
y luego llama listo(ruta, png o None) DESDE ESE HILO: quien la pinte debe pasarla a su hilo de ventana.
"""
import hashlib
import json
import re
import subprocess
import threading
import time
from collections import deque
from difflib import SequenceMatcher
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from utilidades import texto as texto_comun
from utilidades.formatos import opciones_proceso

try:
    from utilidades.seguridad import url_segura
except Exception:                                       # pruebas sueltas
    def url_segura(url, dominios=None):
        return str(url).startswith("https://")

DIAS_SIN = 30                                           # una canción sin carátula no se vuelve a buscar en tantos días
ESPERA_INTERNET = 4.0                                   # s entre consultas al catálogo
PAUSA_SIN_RED = 600                                     # s sin intentarlo tras un fallo de conexión
PAUSA_LIMITE = 90                                       # s si el catálogo pide calma (responde 403 o 429)
BUSQUEDA = "https://itunes.apple.com/search?"
DOMINIOS_IMAGEN = ("mzstatic.com", "apple.com")
MAX_IMAGEN = 1_500_000
_RE_INVITADOS = re.compile(r"\s+(ft|feat|featuring|con)\.?\s.*$", re.I)


def clave(ruta):
    """La misma canción da la misma clave aunque cambie de carpeta: nombre y tamaño."""
    p = Path(ruta)
    try:
        tam = p.stat().st_size
    except OSError:
        tam = 0
    return hashlib.sha1(f"{p.stem.casefold()}|{tam}".encode("utf-8")).hexdigest()[:24]


def artista_y_titulo(ruta):
    """(«artista», «título») de un nombre estándar «Artista - Título»; sin guion, (None, nombre)."""
    stem = Path(ruta).stem
    if " - " in stem:
        artista, titulo = stem.split(" - ", 1)
        return artista.strip(), _RE_INVITADOS.sub("", titulo).strip()
    return None, _RE_INVITADOS.sub("", stem).strip()


def coincide(artista, titulo, resultado):
    """¿Es este resultado del catálogo la canción buscada? Con artista conocido, el artista debe coincidir."""
    suyo = texto_comun.busqueda(resultado.get("artistName", ""))
    if artista:
        nuestro = texto_comun.busqueda(artista)
        palabras = [p for p in nuestro.replace("&", " ").split() if len(p) > 2]
        return bool(nuestro) and (nuestro in suyo or suyo in nuestro or any(p in suyo.split() for p in palabras)
                                  or SequenceMatcher(None, nuestro, suyo).ratio() >= .75)
    pista = texto_comun.busqueda(resultado.get("trackName", ""))
    return SequenceMatcher(None, texto_comun.busqueda(titulo), pista).ratio() >= .7


class Caratulas:
    def __init__(self, carpeta, ffmpeg, internet=True, tam=56):
        self.carpeta, self.ffmpeg, self.internet, self.tam = Path(carpeta), ffmpeg, bool(internet), int(tam)
        self._cola, self._esperan = deque(), {}         # clave -> [(ruta, listo), ...]
        self._candado = threading.Lock()
        self._hilo = None
        self._ultima_consulta = 0.0
        self._sin_red_hasta = 0.0
        self._reintentar = deque()
        self.cerrado = False

    # ------------------------------------------------------------ caché en disco
    def _png(self, k):
        return self.carpeta / f"{k}.png"

    def _marca_sin(self, k):
        return self.carpeta / f"{k}.sin"

    def conocida(self, ruta):
        """bytes PNG si ya está, b"" si se sabe que no tiene, None si aún no se sabe."""
        k = clave(ruta)
        try:
            png = self._png(k)
            if png.is_file():
                return png.read_bytes()
            sin = self._marca_sin(k)
            if sin.is_file() and time.time() - sin.stat().st_mtime < DIAS_SIN * 86400:
                return b""
        except OSError:
            pass
        return None

    def _guardar(self, k, png):
        try:
            self.carpeta.mkdir(parents=True, exist_ok=True)
            if png:
                temporal = self._png(k).with_suffix(".tmp")
                temporal.write_bytes(png)
                temporal.replace(self._png(k))
            else:
                self._marca_sin(k).write_text(time.strftime("%Y-%m-%d"), encoding="utf-8")
        except OSError:
            pass

    # ------------------------------------------------------------ pedir
    def pedir(self, ruta, listo):
        ya = self.conocida(ruta)
        if ya is not None:
            return ya
        if not self.ffmpeg:
            return None
        k = clave(ruta)
        with self._candado:
            esperan = self._esperan.setdefault(k, [])
            esperan.append((Path(ruta), listo))
            if len(esperan) == 1:
                self._cola.append((k, Path(ruta)))
            if self._hilo is None or not self._hilo.is_alive():
                self._hilo = threading.Thread(target=self._trabajar, daemon=True, name="MILLER-Caratulas")
                self._hilo.start()
        return None

    def cerrar(self):
        self.cerrado = True

    # ------------------------------------------------------------ trabajo
    def _siguiente(self):
        with self._candado:
            if not self._cola and self._reintentar and time.time() >= self._sin_red_hasta:
                self._cola.extend(self._reintentar)
                self._reintentar.clear()
            return self._cola.popleft() if self._cola else None

    def _trabajar(self):
        while not self.cerrado:
            siguiente = self._siguiente()
            if siguiente is None:
                with self._candado:
                    if not self._reintentar:
                        self._hilo = None
                        return
                time.sleep(5)
                continue
            k, ruta = siguiente
            png, sin_red = self._obtener(ruta)
            if sin_red:                                # sin conexión: se reintenta más tarde, no se marca «sin»
                with self._candado:
                    self._reintentar.append((k, ruta))
                continue
            self._guardar(k, png)
            with self._candado:
                esperan = self._esperan.pop(k, [])
            for r, listo in esperan:
                try:
                    listo(r, png)
                except Exception:
                    pass

    def _obtener(self, ruta):
        """(png o None, se cortó la red)."""
        png = self.de_archivo(ruta)
        if png or not self.internet:
            return png, False
        if time.time() < self._sin_red_hasta:
            return None, True
        try:
            return self.de_internet(ruta), False
        except HTTPError as error:
            if error.code in (403, 429, 503):           # demasiadas consultas seguidas: se espera y se reintenta
                self._sin_red_hasta = time.time() + PAUSA_LIMITE
                return None, True
            return None, False                          # otro error del catálogo: esta canción queda sin carátula
        except OSError:
            self._sin_red_hasta = time.time() + PAUSA_SIN_RED
            return None, True

    def _a_png(self, entrada, datos=None):
        lado = self.tam
        orden = [self.ffmpeg, "-v", "error", "-nostdin", "-i", entrada, "-an", "-map", "0:v:0", "-frames:v", "1",
                 "-vf", f"scale={lado}:{lado}:force_original_aspect_ratio=increase,crop={lado}:{lado}",
                 "-f", "image2pipe", "-vcodec", "png", "-"]
        if datos is not None:
            orden[orden.index("-nostdin")] = "-y"
        try:
            r = subprocess.run(orden, input=datos, capture_output=True, timeout=30,
                               **({} if datos is not None else {"stdin": subprocess.DEVNULL}), **opciones_proceso())
        except (OSError, subprocess.SubprocessError):
            return None
        return r.stdout if r.returncode == 0 and r.stdout.startswith(b"\x89PNG") else None

    def de_archivo(self, ruta):
        """La carátula que trae el archivo, en PNG, o None."""
        return self._a_png(str(ruta))

    def de_internet(self, ruta):
        """La carátula del catálogo de iTunes, en PNG, o None. Lanza OSError si no hay conexión."""
        artista, titulo = artista_y_titulo(ruta)
        if not titulo:
            return None
        espera = self._ultima_consulta + ESPERA_INTERNET - time.time()
        if espera > 0:
            time.sleep(espera)
        self._ultima_consulta = time.time()
        termino = f"{artista} {titulo}" if artista else titulo
        url = BUSQUEDA + urlencode({"term": termino, "media": "music", "entity": "song", "limit": 8})
        with urlopen(Request(url, headers={"User-Agent": "MILLER"}), timeout=12) as r:
            datos = json.loads(r.read(400_000).decode("utf-8", "replace"))
        for resultado in datos.get("results") or []:
            imagen = str(resultado.get("artworkUrl100") or "")
            if imagen and coincide(artista, titulo, resultado):
                imagen = imagen.replace("100x100bb", "200x200bb")
                if not url_segura(imagen, DOMINIOS_IMAGEN):
                    return None
                with urlopen(Request(imagen, headers={"User-Agent": "MILLER"}), timeout=12) as r:
                    foto = r.read(MAX_IMAGEN + 1)
                return self._a_png("pipe:0", foto) if len(foto) <= MAX_IMAGEN else None
        return None
