"""MILLER · Sus documentos: busca y resume sus textos sin internet ni modelo de lenguaje.

  indexar   recorre las carpetas de configuracion.CARPETAS_DOCUMENTOS (solo textos: .txt .md .rst .csv .log) y guarda,
            por archivo, cuántas veces aparece cada palabra. Es un índice TF-IDF: las palabras raras pesan más.
  buscar    puntúa cada documento con las palabras pedidas y devuelve los mejores, con una frase que las contiene.
  resumir   escoge las frases de palabras más repetidas en el texto y las deja en su orden original.

El índice vive en datos/documentos.json, firmado como el resto de datos. Indexar tiene un presupuesto de tiempo para
no dejar callada la voz: lo que no alcance queda para la próxima vez.
"""
import math
import os
import re
import time
from pathlib import Path

from utilidades import seguridad
from utilidades.texto import sin_tildes

EXTENSIONES = {".txt", ".md", ".rst", ".csv", ".log"}
MAX_BYTES = 300_000
MAX_ARCHIVOS = 800
PRESUPUESTO_S = 8.0
OMITIR_CARPETAS = {"node_modules", "__pycache__", "venv", ".venv", "appdata", "$recycle.bin", "system volume information"}
VERSION = 1
PALABRAS_VACIAS = set("""
al algo como con cual cuando de del desde donde el ella ellas ellos en era eran es esa esas ese eso esos esta
estan estar este esto estos fue ha han hay la las le les lo los mas me mi mis muy no nos o para pero por porque
que se ser si sin sobre son su sus tambien te tu tus un una unas unos y ya
""".split())


def palabras(texto):
    """Palabras con sentido: sin tildes, en minúsculas, de tres letras o más, sin las palabras vacías."""
    return [p for p in re.findall(r"[a-z0-9]+", sin_tildes(texto)) if len(p) > 2 and p not in PALABRAS_VACIAS]


def _frases(texto):
    return [" ".join(f.split()) for f in re.split(r"(?<=[.!?])\s+|\n+", texto)]


class Documentos:
    def __init__(self, carpetas=None, ruta=None):
        import configuracion
        origen = configuracion.CARPETAS_DOCUMENTOS if carpetas is None else carpetas
        self.carpetas = [Path(c) for c in origen if Path(c).is_dir()]
        self.ruta = Path(ruta) if ruta else configuracion.RUTA_DATOS / "documentos.json"
        self.indice = self._cargar()

    # ------------------------------------------------------------ índice
    def _cargar(self):
        datos = seguridad.leer_json(self.ruta, None)
        if isinstance(datos, dict) and datos.get("version") == VERSION and isinstance(datos.get("archivos"), dict):
            return datos["archivos"]
        return {}

    def _guardar(self):
        seguridad.escribir_json(self.ruta, {"version": VERSION, "archivos": self.indice})

    def _archivos(self):
        for raiz in self.carpetas:
            for dirpath, dirnames, filenames in os.walk(raiz):
                dirnames[:] = [d for d in dirnames if not d.startswith((".", "$")) and d.lower() not in OMITIR_CARPETAS]
                for nombre in filenames:
                    if Path(nombre).suffix.lower() in EXTENSIONES:
                        yield Path(dirpath) / nombre

    @staticmethod
    def _conteo(ruta):
        try:
            texto = Path(ruta).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return None
        conteo = {}
        for p in palabras(texto):
            conteo[p] = conteo.get(p, 0) + 1
        return conteo

    def indexar(self, presupuesto=PRESUPUESTO_S):
        """Añade lo nuevo o cambiado y quita lo que ya no existe. Devuelve las cifras para decirlas."""
        inicio = time.monotonic()
        nuevos = actualizados = quedan = 0
        vistos, completo = set(), True
        for ruta in self._archivos():
            if len(vistos) >= MAX_ARCHIVOS:
                completo = False
                break
            clave = str(ruta)
            vistos.add(clave)
            try:
                info = ruta.stat()
            except OSError:
                continue
            if info.st_size == 0 or info.st_size > MAX_BYTES:
                continue
            previo = self.indice.get(clave)
            if previo and previo.get("mtime") == info.st_mtime and previo.get("tamano") == info.st_size:
                continue
            if time.monotonic() - inicio > presupuesto:
                quedan += 1
                continue
            conteo = self._conteo(ruta)
            if conteo is None:
                continue
            self.indice[clave] = {"mtime": info.st_mtime, "tamano": info.st_size, "terminos": conteo,
                                  "largo": max(1, sum(conteo.values()))}
            if previo:
                actualizados += 1
            else:
                nuevos += 1
        quitados = 0
        if completo:
            raices = tuple(str(c) for c in self.carpetas)
            for clave in [k for k in self.indice if k not in vistos and k.startswith(raices)]:
                del self.indice[clave]
                quitados += 1
        self._guardar()
        return {"nuevos": nuevos, "actualizados": actualizados, "total": len(self.indice),
                "pendientes": quedan, "quitados": quitados}

    # ------------------------------------------------------------ buscar
    def buscar(self, consulta, n=3):
        """[(nombre, ruta, frase)] de los documentos más cercanos a la consulta."""
        terminos = list(dict.fromkeys(palabras(consulta)))
        if not terminos or not self.indice:
            return []
        total = len(self.indice)
        df = {t: sum(1 for d in self.indice.values() if t in d["terminos"]) for t in terminos}
        puntuados = []
        for ruta, datos in self.indice.items():
            puntaje = 0.0
            for t in terminos:
                frecuencia = datos["terminos"].get(t)
                if frecuencia and df[t]:
                    puntaje += (frecuencia / datos.get("largo", 1)) * math.log(1 + total / df[t])
            if puntaje > 0:
                puntuados.append((-puntaje, ruta))
        puntuados.sort()
        return [(Path(r).stem, r, self._frase_con(r, terminos)) for _, r in puntuados[:n]]

    @staticmethod
    def _frase_con(ruta, terminos):
        """La frase del documento que contiene más de las palabras buscadas (o «» si no hay ninguna)."""
        try:
            texto = Path(ruta).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return ""
        mejor, mejor_n = "", 0
        for frase in _frases(texto):
            n = len(set(terminos) & set(palabras(frase)))
            if n > mejor_n:
                mejor, mejor_n = frase, n
        if not mejor_n:
            return ""
        return mejor if len(mejor) <= 160 else mejor[:157] + "..."

    def encontrar(self, nombre):
        """La ruta del documento indexado cuyo nombre contiene todas las palabras pedidas (o None)."""
        pedidas = palabras(nombre)
        if not pedidas:
            return None
        candidatos = []
        for ruta in self.indice:
            tallo = set(palabras(Path(ruta).stem))
            if all(p in tallo for p in pedidas):
                candidatos.append((len(tallo), ruta))
        return min(candidatos)[1] if candidatos else None

    # ------------------------------------------------------------ resumir
    def resumir(self, ruta, frases=3):
        """Las frases más representativas del documento, en el orden en que aparecen."""
        try:
            texto = Path(ruta).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return []
        oraciones = [f for f in _frases(texto) if 25 <= len(f) <= 300]
        if not oraciones:
            return []
        conteo = {}
        for p in palabras(texto):
            conteo[p] = conteo.get(p, 0) + 1
        puntajes = []
        for i, frase in enumerate(oraciones):
            distintas = set(palabras(frase))
            if distintas:
                puntajes.append((sum(conteo[p] for p in distintas) / len(distintas), i))
        elegidas = sorted(sorted(puntajes, reverse=True)[:frases], key=lambda x: x[1])
        return [oraciones[i] for _, i in elegidas]
