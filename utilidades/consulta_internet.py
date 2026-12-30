"""MILLER · Consultas rápidas a internet (solo biblioteca estándar)."""
import html
import json
import re
import socket
import threading
import time
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlparse, parse_qs, unquote
from urllib.request import Request, urlopen
from utilidades import seguridad
from utilidades.texto import sin_tildes as _plano
AGENTE = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
# Wikimedia pide un agente descriptivo con contacto (política de bots). Un navegador falso se marca como robot y responde 429.
AGENTE_WIKIMEDIA = "MILLER/1.0 (asistente personal de voz; https://github.com/0tizz/agente-miller-ia) Python-urllib/3"
_RE_DEFINICION = re.compile(r"^(quien es|quien fue|quienes son|que es|que son|que fue|que significa|significado de|definicion de)\b")
_RELLENO = re.compile(
    r"^(?:miller[\s,]*)?(?:(?:por favor|oye|dime|me puedes decir|puedes decirme|sabes|quiero saber|"
    r"busca(?:me)?|buscar|investiga(?:r)?|averigua(?:r)?|consulta(?:r)?|pregunta(?:le)?)\s+)*"
    r"(?:(?:en|a)\s+(?:internet|la web|google|linea)\s+)?(?:(?:sobre|acerca de|de)\s+)?", re.I)


class _Limitado(Exception):
    """El servicio ha respondido 429: hay que esperar antes de volver a preguntarle."""
    def __init__(self, espera):
        super().__init__(f"límite de consultas: espera {espera} s")
        self.espera = espera


class _Bloqueado(Exception):
    """El buscador ha devuelto una verificación antirrobots en vez de resultados."""


def _segundos(valor, defecto):
    try:
        return max(30, min(900, int(str(valor).strip())))
    except (TypeError, ValueError):
        return defecto


class _ParserDuck(HTMLParser):
    """Extrae título, enlace y fragmento de html.duckduckgo.com."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.resultados, self._campo, self._nivel = [], None, 0
    def handle_starttag(self, tag, attrs):
        if self._campo:
            self._nivel += 1
            return
        attrs = dict(attrs)
        clases = (attrs.get("class") or "").split()
        if "result__a" in clases:
            self.resultados.append({"titulo": "", "url": attrs.get("href", ""), "fragmento": ""})
            self._campo, self._nivel = "titulo", 1
        elif "result__snippet" in clases and self.resultados:
            self._campo, self._nivel = "fragmento", 1
    def handle_endtag(self, tag):
        if self._campo:
            self._nivel -= 1
            if self._nivel <= 0:
                self._campo = None
    def handle_data(self, data):
        if self._campo and self.resultados:
            self.resultados[-1][self._campo] += data

class ConsultorInternet:
    TIEMPO_ESPERA = 5.0
    TIEMPO_CONEXION = 1.5
    MAX_CARACTERES = 240
    CACHE_SEGUNDOS = 600
    def __init__(self):
        self._cache, self._conexion = {}, (0.0, False)
        self._pausas = {}                       # fuente -> (hasta, motivo): no se le pregunta hasta entonces
        self._lock = threading.Lock()
        self._ultima = None                     # {"consulta", "fuente", "resto"}: para «cuéntame más»
    def hay_conexion(self):
        """True si hay salida a internet. Resultado válido 20 s."""
        ahora = time.monotonic()
        if ahora - self._conexion[0] < 20:
            return self._conexion[1]
        ok = False
        for destino in (("1.1.1.1", 443), ("8.8.8.8", 53), ("duckduckgo.com", 443)):
            try:
                socket.create_connection(destino, timeout=self.TIEMPO_CONEXION).close()
                ok = True
                break
            except OSError:
                continue
        self._conexion = (ahora, ok)
        return ok
    def _leer(self, url, datos=None, agente=AGENTE):
        cuerpo = urlencode(datos).encode("utf-8") if datos else None
        cabeceras = {"User-Agent": agente, "Accept-Language": "es-CO,es;q=0.9"}
        if agente == AGENTE_WIKIMEDIA:
            cabeceras["Api-User-Agent"] = agente
        try:
            with urlopen(Request(url, data=cuerpo, headers=cabeceras), timeout=self.TIEMPO_ESPERA) as r:
                return r.read(600_000).decode("utf-8", errors="replace")
        except HTTPError as error:
            if error.code == 429:
                raise _Limitado(_segundos(error.headers.get("Retry-After"), 300)) from None
            raise

    def _pausar(self, nombre, segundos, motivo):
        with self._lock:
            self._pausas[nombre] = (time.monotonic() + segundos, motivo)

    def _pausa_de(self, nombre):
        """El motivo por el que la fuente está en pausa, o "" si puede consultarse."""
        with self._lock:
            hasta, motivo = self._pausas.get(nombre, (0.0, ""))
        return motivo if time.monotonic() < hasta else ""
    @staticmethod
    def limpiar_pregunta(texto):
        texto = re.sub(r"[¿?¡!]", " ", str(texto or ""))
        texto = _RELLENO.sub("", texto.strip())
        return re.sub(r"\s+", " ", texto).strip(" .,;:")
    def _acortar(self, texto):
        return self._partir(texto)[0]
    def _partir(self, texto):
        """(lo que cabe en una respuesta corta, lo que queda para «cuéntame más»)."""
        texto = re.sub(r"\s+", " ", html.unescape(texto or "")).strip()
        texto = re.sub(r"\s*\([^)]{0,80}\)", "", texto)              # quita paréntesis largos (pronunciación...)
        frases, salida, usadas = re.split(r"(?<=[.!?])\s+", texto), "", 0
        for frase in frases:
            if salida and len(salida) + len(frase) + 1 > self.MAX_CARACTERES:
                break
            salida = f"{salida} {frase}".strip()
            usadas += 1
        resto = " ".join(frases[usadas:]).strip()
        if len(salida) > self.MAX_CARACTERES:
            salida = salida[:self.MAX_CARACTERES].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        return salida, resto
    @staticmethod
    def _dominio(url):
        if "uddg=" in url:
            url = unquote(parse_qs(urlparse(url).query).get("uddg", [url])[0])
        host = urlparse(url if "//" in url else "https:" + url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    def _duckduckgo(self, consulta):
        pagina = self._leer("https://html.duckduckgo.com/html/", {"q": consulta, "kl": "co-es"})
        parser = _ParserDuck()
        parser.feed(pagina)
        if not parser.resultados and re.search(r"anomaly|captcha|unusual traffic", pagina, re.I):
            raise _Bloqueado()
        for r in parser.resultados[:6]:
            fragmento, resto = self._partir(r["fragmento"])
            if len(fragmento) >= 40 and "duckduckgo.com/y.js" not in r["url"]:     # sin anuncios
                return fragmento, self._dominio(r["url"]), resto
        return None
    def _wikipedia(self, consulta):
        busqueda = json.loads(self._leer("https://es.wikipedia.org/w/api.php?" + urlencode(
            {"action": "query", "list": "search", "srsearch": consulta, "srlimit": 1, "format": "json"}), agente=AGENTE_WIKIMEDIA))
        aciertos = busqueda.get("query", {}).get("search", [])
        if not aciertos:
            return None
        titulo = aciertos[0]["title"]
        resumen = json.loads(self._leer("https://es.wikipedia.org/api/rest_v1/page/summary/" + quote(titulo.replace(" ", "_")),
                                        agente=AGENTE_WIKIMEDIA))
        texto, resto = self._partir(resumen.get("extract", ""))
        return (texto, "Wikipedia", resto) if texto else None
    def ampliar(self):
        """Lo siguiente de la última respuesta («cuéntame más»). Sin nada más: {"ok": False, "motivo": "sin_mas"}."""
        with self._lock:
            ultima = dict(self._ultima) if self._ultima else None
        if not ultima:
            return {"ok": False, "motivo": "sin_consulta"}
        if not ultima.get("resto"):
            return {"ok": False, "motivo": "sin_mas", "consulta": ultima["consulta"]}
        texto, resto = self._partir(ultima["resto"])
        with self._lock:
            if self._ultima and self._ultima.get("consulta") == ultima["consulta"]:
                self._ultima["resto"] = resto
        return {"ok": True, "texto": texto, "fuente": ultima["fuente"], "consulta": ultima["consulta"], "quedan": bool(resto)}
    def consultar(self, pregunta):
        """Devuelve {"ok", "texto", "fuente"} o {"ok": False, "motivo": "sin_conexion" | "sin_resultados" | ...}."""
        consulta = self.limpiar_pregunta(pregunta)
        if len(consulta) < 3:
            return {"ok": False, "motivo": "vacia"}
        clave = _plano(consulta)
        with self._lock:
            guardado = self._cache.get(clave)
        if guardado and time.monotonic() - guardado[0] < self.CACHE_SEGUNDOS:
            with self._lock:
                self._ultima = {"consulta": consulta, "fuente": guardado[1].get("fuente", ""), "resto": guardado[1].get("resto", "")}
            return guardado[1]
        if not self.hay_conexion():
            return {"ok": False, "motivo": "sin_conexion"}
        definicion = bool(_RE_DEFINICION.match(clave))
        fuentes = (("wikipedia", self._wikipedia), ("duckduckgo", self._duckduckgo)) if definicion else (
            ("duckduckgo", self._duckduckgo), ("wikipedia", self._wikipedia))
        motivos, ultimo_error = [], None
        for nombre, fuente in fuentes:
            pausa = self._pausa_de(nombre)
            if pausa:
                motivos.append(pausa)
                continue
            try:
                encontrado = fuente(_RE_DEFINICION.sub("", clave).strip() if nombre == "wikipedia" else consulta)
            except _Limitado as limite:
                self._pausar(nombre, limite.espera, "limite")
                motivos.append("limite")
                continue
            except _Bloqueado:
                self._pausar(nombre, 600, "bloqueado")
                motivos.append("bloqueado")
                continue
            except Exception as error:          # red caída a mitad, página cambiada, JSON inválido...
                ultimo_error = error
                motivos.append("error")
                continue
            if encontrado:
                texto = seguridad.sanear_conocimiento(encontrado[0], self.MAX_CARACTERES + 20)
                fuente_web = seguridad.sanear_texto(encontrado[1], 60)
                if not texto:
                    continue
                resultado = {"ok": True, "texto": texto, "fuente": fuente_web, "consulta": consulta,
                             "resto": seguridad.sanear_conocimiento(encontrado[2], 3000) if len(encontrado) > 2 else ""}
                with self._lock:
                    self._ultima = {"consulta": consulta, "fuente": fuente_web, "resto": resultado["resto"]}
                    if len(self._cache) >= 200:                       # caché acotada: no crece sin fin
                        self._cache.pop(min(self._cache, key=lambda k: self._cache[k][0]), None)
                    self._cache[clave] = (time.monotonic(), resultado)
                return resultado
            motivos.append("sin_resultados")
        if "limite" in motivos:                         # lo que más explica por qué no hay respuesta, primero
            return {"ok": False, "motivo": "limite"}
        if ultimo_error is not None:
            print(f"[INTERNET] {ultimo_error}")
            self._conexion = (0.0, False)
            return {"ok": False, "motivo": "error"}
        if "bloqueado" in motivos:
            return {"ok": False, "motivo": "bloqueado"}
        return {"ok": False, "motivo": "sin_resultados"}
