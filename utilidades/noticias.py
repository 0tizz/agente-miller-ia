"""MILLER · Módulo de noticias.

"Miller, dime las noticias" da DOS noticias DEL DÍA y cada vez otras: recuerda las que ya contó hoy y no las repite.
Las saca de Google Noticias (portada de Colombia y búsqueda de lo publicado en las últimas 24 h), descarta las de otros
días y las repetidas (la misma noticia en dos periódicos). Sin internet usa las últimas guardadas y lo dice.
"""
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from utilidades.texto import limpio

try:
    from configuracion import RUTA_DATOS as _RUTA_DATOS
except Exception:
    _RUTA_DATOS = None
try:
    from utilidades import seguridad as _seguridad
except Exception:
    _seguridad = None

_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre")
_VACIAS = set("el la los las un una unos unas de del al a en y o que por para con sin se su sus es son lo le les "
              "tras ante sobre entre como mas más este esta estos estas ese esa".split())


_plano = limpio            # minúsculas, sin tildes ni signos (utilidades/texto.py)


def _palabras(titulo):
    return {p for p in _plano(titulo).split() if len(p) > 2 and p not in _VACIAS}


def _misma_noticia(a, b):
    """Dos titulares de la misma noticia (de dos periódicos) comparten la mayoría de sus palabras con sentido."""
    pa, pb = _palabras(a), _palabras(b)
    if not pa or not pb:
        return False
    return len(pa & pb) / min(len(pa), len(pb)) >= 0.6


def clave(titulo):
    return _plano(titulo)[:90]


class Noticias:
    """Administrador de noticias de MILLER."""
    CACHE_SEGUNDOS = 1200           # el lote de noticias se reutiliza 20 min; lo que cambia es cuáles se cuentan
    POR_PETICION = 2
    GUARDAR = 30                    # noticias que se guardan para usarlas sin internet
    TEMA = "Colombia"

    def __init__(self):
        self._cache = {}
        self.url_base = "https://news.google.com/rss/search"
        self.url_portada = "https://news.google.com/rss"

    @property
    def ruta_local(self):
        return (_RUTA_DATOS / "noticias.json") if _RUTA_DATOS else None

    # ------------------------------------------------------------ disco
    def _leer(self):
        if not self.ruta_local or _seguridad is None:
            return {}
        datos = _seguridad.leer_json(self.ruta_local, {}) or {}
        return datos if isinstance(datos, dict) else {}

    def _escribir(self, datos):
        if not self.ruta_local or _seguridad is None:
            return
        try:
            _seguridad.escribir_json(self.ruta_local, datos)
        except Exception as error:
            print(f"[ NOTICIAS ] No se pudieron guardar: {error}")

    def _guardar_local(self, noticias, tema):
        if not noticias or _seguridad is None:
            return
        datos = self._leer()
        datos.update(tema=tema, fecha=datetime.now().isoformat(timespec="minutes"), noticias=[
            {"titulo": _seguridad.sanear_conocimiento(n.get("titulo", ""), 200),
             "fuente": _seguridad.sanear_texto(n.get("fuente", ""), 60),
             "fecha": str(n.get("fecha") or "")[:16]} for n in noticias[:self.GUARDAR]])
        self._escribir(datos)

    def noticias_guardadas(self):
        """Últimas noticias conocidas (sin internet). Cada una lleva 'guardada' con la fecha en que se guardó."""
        datos = self._leer()
        fecha = str(datos.get("fecha", ""))
        return [dict(n, guardada=fecha) for n in datos.get("noticias", []) if isinstance(n, dict) and n.get("titulo")]

    def _contadas(self):
        """{clave: fecha} de las noticias ya contadas (las de hoy y ayer; lo demás se olvida)."""
        limite = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")
        contadas = self._leer().get("contadas", {})
        return {k: v for k, v in contadas.items() if isinstance(v, str) and v >= limite} if isinstance(contadas, dict) else {}

    def _marcar_contadas(self, noticias):
        datos = self._leer()
        contadas = self._contadas()
        hoy = datetime.now().strftime("%Y-%m-%d")
        for n in noticias:
            contadas[clave(n["titulo"])] = hoy
        datos["contadas"] = dict(list(contadas.items())[-200:])
        self._escribir(datos)

    # ------------------------------------------------------------ red
    def _obtener_noticias_red(self, cantidad=40, tema="Colombia"):
        """Lo publicado en las últimas 24 h: portada de Colombia + búsqueda del tema. Cada una con su 'fecha' local."""
        fuentes = [f"{self.url_portada}?hl=es-419&gl=CO&ceid=CO:es-419",
                   f"{self.url_base}?q={urllib.parse.quote(f'{tema} when:1d')}&hl=es-419&gl=CO&ceid=CO:es-419"]
        noticias = []
        for url in fuentes:
            try:
                solicitud = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(solicitud, timeout=10) as respuesta:
                    noticias.extend(self.leer_rss(respuesta.read().decode("utf-8")))
            except Exception as error:
                print(f"[ NOTICIAS ] Error obteniendo noticias: {error}")
        return noticias[:max(cantidad, 1) * 2]

    @staticmethod
    def leer_rss(contenido):
        """Los artículos de un RSS de Google Noticias: título sin « - Periódico», fuente, enlace y fecha local."""
        noticias = []
        for item in ET.fromstring(contenido).findall(".//item"):
            titulo = (item.findtext("title") or "").strip()
            if not titulo:
                continue
            fuente = (item.findtext("source") or "").strip()
            if fuente and titulo.endswith(f" - {fuente}"):
                titulo = titulo[: -len(fuente) - 3].strip()
            elif not fuente and " - " in titulo:
                titulo, fuente = titulo.rsplit(" - ", 1)
            fecha = ""
            try:
                fecha = parsedate_to_datetime(item.findtext("pubDate") or "").astimezone().replace(tzinfo=None)
                fecha = fecha.isoformat(timespec="minutes")
            except Exception:
                pass
            noticias.append({"titulo": titulo, "fuente": fuente or "Fuente desconocida",
                             "enlace": (item.findtext("link") or "").strip(), "fecha": fecha})
        return noticias

    def _lote(self, forzar=False):
        """Las noticias disponibles: de la red (reutilizadas 20 min) o, sin internet, las guardadas."""
        marca, valor = self._cache.get("lote", (0.0, None))
        if valor and not forzar and time.monotonic() - marca < self.CACHE_SEGUNDOS:
            return valor, False
        recientes = self._obtener_noticias_red(self.GUARDAR, self.TEMA)
        if recientes:
            recientes = self._ordenar(recientes)
            self._guardar_local(recientes, self.TEMA)
            self._cache["lote"] = (time.monotonic(), recientes)
            return recientes, False
        return self.noticias_guardadas(), True

    def preparar(self):
        """Deja las noticias descargadas antes de que las pida (MILLER lo hace unos minutos antes de la hora a la que
        suele pedirlas): así las da al instante. True si quedaron listas."""
        try:
            return bool(self._lote()[0])
        except Exception as error:
            print(f"[ NOTICIAS ] No se pudieron preparar: {error}")
            return False

    @staticmethod
    def _ordenar(noticias):
        """Las más nuevas primero, sin repetir la misma noticia contada por otro periódico."""
        unicas = []
        for n in sorted(noticias, key=lambda n: n.get("fecha") or "", reverse=True):
            if not any(_misma_noticia(n["titulo"], u["titulo"]) for u in unicas):
                unicas.append(n)
        return unicas

    # ------------------------------------------------------------ elegir
    def del_dia(self, cantidad=POR_PETICION):
        """(noticias, sin_conexion): `cantidad` noticias de HOY que aún no contó (si hoy no hay suficientes, de las
        últimas 24 h; sin internet, de las guardadas, con la misma regla). Las marca como contadas: la próxima vez
        serán otras."""
        lote, sin_conexion = self._lote()
        contadas = self._contadas()
        elegidas = self._elegir(lote, contadas, cantidad, sin_conexion)
        if len(elegidas) < cantidad and not sin_conexion:      # ya contó las que tenía: busca otras más nuevas
            lote, sin_conexion = self._lote(forzar=True)
            elegidas = self._elegir(lote, contadas, cantidad, sin_conexion)
        if elegidas:
            self._marcar_contadas(elegidas)
        return elegidas, sin_conexion

    @staticmethod
    def _elegir(lote, contadas, cantidad, sin_conexion):
        hoy = datetime.now().strftime("%Y-%m-%d")
        ayer = datetime.now() - timedelta(hours=24)
        frescas = [n for n in lote if clave(n["titulo"]) not in contadas
                   and not any(_misma_noticia(n["titulo"], c) for c in contadas)]
        de_hoy = [n for n in frescas if str(n.get("fecha", "")).startswith(hoy)]
        recientes = [n for n in frescas if n not in de_hoy and n.get("fecha")
                     and datetime.fromisoformat(n["fecha"]) >= ayer]
        return (de_hoy + recientes)[:cantidad]

    # ------------------------------------------------------------ compatibilidad
    def obtener_noticias(self, cantidad=2, tema="Colombia"):
        """Noticias recientes sin marcarlas como contadas (la rutina de la mañana)."""
        lote, _ = self._lote()
        return lote[:cantidad]

    def obtener_dos_noticias(self):
        return self.del_dia(2)[0]

    def obtener_resumen(self):
        """«Noticias de hoy, martes 29 de diciembre: 1. … (El Tiempo). 2. … (Semana).» Cada vez, otras dos."""
        noticias, sin_conexion = self.del_dia(self.POR_PETICION)
        if not noticias:
            if sin_conexion:
                return "Sin conexión, señor, y no tengo guardada ninguna noticia de hoy que no le haya contado."
            return "Ya le conté todas las noticias de hoy que encontré, señor. Pídamelas más tarde y busco otras."
        hoy = datetime.now()
        if sin_conexion:
            inicio = "Sin conexión. De las noticias de hoy que tenía guardadas:"
        else:
            inicio = f"Noticias de hoy, {_DIAS[hoy.weekday()]} {hoy.day} de {_MESES[hoy.month - 1]}:"
        partes = [inicio]
        for numero, noticia in enumerate(noticias, start=1):
            fuente = f" ({noticia['fuente']})" if noticia.get("fuente") and noticia["fuente"] != "Fuente desconocida" else ""
            partes.append(f"{numero}. {str(noticia['titulo']).rstrip('.')}{fuente}.")
        return " ".join(partes)


# PRUEBA DEL MÓDULO
if __name__ == "__main__":
    print(Noticias().obtener_resumen())
