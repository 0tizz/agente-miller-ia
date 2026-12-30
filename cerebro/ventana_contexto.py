"""
cerebro/ventana_contexto.py — La conversación que MILLER tiene presente, con capacidad limitada y guardada en disco.

Funciona como la ventana de contexto de Claude:

  - Cada frase (suya o de MILLER) ocupa FICHAS, unas 4 letras por ficha, como los tokens. La ventana tiene una capacidad
    (CONTEXTO_CAPACIDAD en configuracion.py) y el Chat la muestra en una barrita con su porcentaje.
  - Al llegar al AVISO (80 %), MILLER pide permiso para hablar y avisa de que se está llenando.
  - Al llenarse (100 %), el Chat pide confirmación para limpiarse. Mientras usted no lo limpia, la ventana NO se
    desborda: lo más antiguo se resume solo (se «compacta») y la barra se queda en «lleno».
  - Limpiar el chat COMPACTA: lo anterior se convierte en un resumen (de qué se habló, QUÉ SE CONTESTÓ de cada cosa, qué
    se nombró, qué pidió usted y lo último que dijo) y se conservan los últimos mensajes tal cual. La conversación sigue
    con continuidad.
  - Lo compactado no se tira: va a un ARCHIVO de la conversación (pregunta y respuesta, con su fecha y su tema), donde
    MILLER puede buscar: «¿qué me dijiste de Shakira?», «¿hablamos de la liga?».
  - LA CONVERSACIÓN SOBREVIVE AL CIERRE: todo (mensajes, resumen y archivo) se guarda firmado en datos/contexto.json y
    vuelve al abrir MILLER; el Chat la enseña otra vez, como al reabrir una conversación en Claude.
  - «Olvida la conversación» / «empecemos de cero» la borra entera (también del disco). PURGAR también.
"""

import re
import threading
from datetime import datetime, timedelta
from utilidades.texto import limpio

CAPACIDAD = 6000          # fichas
AVISO = 0.80              # fracción a la que pide permiso para avisar
CONSERVAR = 6             # mensajes que se quedan tal cual al compactar (tres intercambios)
MAX_TURNO = 0.20          # un solo mensaje ocupa como mucho esta parte de la capacidad (la ayuda, las noticias…)
MAX_CONSERVADO = 0.30     # lo que queda tras compactar (resumen aparte) no pasa de esta parte de la capacidad
LETRAS_POR_FICHA = 4
MAX_RESUMEN = 900         # letras del texto del resumen
MAX_ARCHIVO = 400         # intercambios antiguos que se guardan para buscar en ellos
MAX_HECHOS = 8            # lo contestado que recuerda el resumen
GUARDAR_TRAS_S = 1.5      # se guarda en disco poco después del último cambio (y siempre al cerrar)
VERSION = 2

_SIN_SENTIDO = re.compile(r"^(?:si|no|vale|ok|okay|gracias|bien|perfecto|claro|listo|de acuerdo|hola|adios|"
                          r"miller|nada|ya|eso|aja)$")
# Lo que deja algo que recordar: preguntas cuya respuesta es un dato.
CON_HECHO = {"PREGUNTA_INTERNET", "AMPLIAR_CONSULTA", "BUSCAR_MEMORIA", "CONSULTAR_MEMORIA", "CALCULAR", "CLIMA",
             "NOTICIAS", "GUSTO_MUSICAL", "DISGUSTO_MUSICAL", "FAVORITA_DE_MILLER", "POR_QUE_CANCION", "RUTINAS",
             "PREVISION", "ESPACIO_DISCO"}
# Una respuesta que no dice nada (un fallo, «no sé») no es un hecho.
_SIN_DATO = re.compile(r"^(?:negativo|fallo|sin conexi|sin coincidencias|no (?:encontr|pude|tengo|hay|s[eé])|wikipedia me ha|"
                       r"lo siento|ahora no|a[uú]n no|error|disculpe)", re.I)
_VACIAS = set("""a al de del el la los las lo le les un una unos unas y o en con por para que se me te mi tu su sus es
son fue era sobre acerca miller senor dime dijiste dije conte contaste hablamos hablaste pregunte pregunto respondiste
algo eso esto""".split())


def fichas(texto):
    """Lo que ocupa un texto, como los tokens: unas 4 letras por ficha (al menos 1)."""
    return max(1, round(len(str(texto or "")) / LETRAS_POR_FICHA))


def _corto(texto, letras=60):
    t = " ".join(str(texto or "").split())
    return t if len(t) <= letras else t[:letras - 1].rsplit(" ", 1)[0] + "…"


_plano = limpio            # minúsculas, sin tildes ni signos (utilidades/texto.py)


def _primera_frase(texto, letras=140):
    """Lo esencial de una respuesta: su primera frase (o las primeras, si la primera es un «Afirmativo.» o un «Hecho.»)."""
    t = re.split(r"\s+Fuente:", str(texto or ""))[0].strip()
    frases = re.findall(r".+?(?:[.!?…](?=\s|$)|$)", t)
    tomado = ""
    for f in (f.strip() for f in frases if f.strip()):
        tomado = f"{tomado} {f}".strip()
        if len(tomado) >= 25:
            break
    return _corto(tomado or t, letras)


def _sin_repetir(lista, maximo):
    vistos, salida = set(), []
    for x in lista:
        clave = str(x).strip().lower()
        if clave and clave not in vistos:
            vistos.add(clave)
            salida.append(str(x).strip())
    return salida[-maximo:]


def cuando(momento, ahora=None):
    """«hace un rato», «hoy a las 1:05 a. m.», «ayer a las…», «el 28/12 a las…»."""
    try:
        m = datetime.fromisoformat(str(momento))
    except (TypeError, ValueError):
        return "antes"
    ahora = ahora or datetime.now()
    if (ahora - m).total_seconds() < 3600:
        return "hace un rato"
    try:
        from utilidades.reloj import hora_12
        hora = hora_12(m)
    except Exception:
        hora = m.strftime("%H:%M")
    if m.date() == ahora.date():
        return f"hoy a las {hora}"
    if m.date() == (ahora - timedelta(days=1)).date():
        return f"ayer a las {hora}"
    return f"el {m:%d/%m} a las {hora}"


class VentanaContexto:
    def __init__(self, capacidad=CAPACIDAD, aviso=AVISO, conservar=CONSERVAR, describir=None, ruta=None):
        self.capacidad = max(100, int(capacidad))
        self.aviso = min(0.98, max(0.3, float(aviso)))
        self.conservar = max(2, int(conservar))
        self.describir = describir          # fn(intencion) -> «subir el volumen» (para el resumen), o None
        self.ruta = ruta                    # datos/contexto.json (None: solo en memoria, p. ej. en pruebas)
        self.turnos = []                    # {"rol", "contenido", "momento", "fichas", "intencion", "entidad", "tema", …}
        self.resumen = None                 # {"temas", "entidades", "pedidos", "dichos", "hechos", "texto", "fichas", "veces"}
        self.archivo = []                   # [{"momento", "usuario", "miller", "tema", "foco", "intencion"}]: lo compactado
        self.lleno = False                  # llegó al 100 % y aún no se limpió el chat
        self.total = 0                      # fichas que han pasado por la ventana (solo crece): para no insistir
        self.compactaciones = 0
        self.al_cambiar = None              # fn(estado): la barrita del Chat
        self._lock = threading.RLock()
        self._temporizador = None

    # ------------------------------------------------------------ medir
    def usadas(self):
        with self._lock:
            return sum(t["fichas"] for t in self.turnos) + (self.resumen["fichas"] if self.resumen else 0)

    def uso(self):
        """De 0 a 1. Lleno (sin limpiar) cuenta como 1 aunque por dentro ya se haya compactado lo más antiguo."""
        return 1.0 if self.lleno else min(1.0, self.usadas() / self.capacidad)

    def nivel(self):
        u = self.uso()
        return "lleno" if self.lleno or u >= 1.0 else "aviso" if u >= self.aviso else "normal"

    def estado(self):
        with self._lock:
            return {"uso": round(self.uso(), 4), "porcentaje": round(self.uso() * 100), "usadas": self.usadas(),
                    "capacidad": self.capacidad, "nivel": self.nivel(), "total": self.total,
                    "compactaciones": self.compactaciones, "resumen": bool(self.resumen), "turnos": len(self.turnos),
                    "archivo": len(self.archivo)}

    def _avisar(self):
        if callable(self.al_cambiar):
            try:
                self.al_cambiar(self.estado())
            except Exception as error:
                print(f"[CONTEXTO] {error}")
        self._programar_guardado()

    # ------------------------------------------------------------ guardar en disco (sobrevive al cierre)
    def _foto(self):
        with self._lock:
            return {"version": VERSION, "turnos": [dict(t) for t in self.turnos],
                    "resumen": dict(self.resumen) if self.resumen else None, "archivo": list(self.archivo),
                    "lleno": self.lleno, "total": self.total, "compactaciones": self.compactaciones}

    def guardar(self):
        """Escribe la conversación en disco (firmada). Devuelve True si se guardó."""
        if self.ruta is None:
            return False
        try:
            from utilidades import seguridad
            seguridad.escribir_json(self.ruta, self._foto(), indent=None)
            return True
        except Exception as error:
            print(f"[CONTEXTO] No se pudo guardar la conversación: {error}")
            return False

    def _programar_guardado(self):
        if self.ruta is None:
            return
        with self._lock:
            if self._temporizador is not None:
                return
            self._temporizador = threading.Timer(GUARDAR_TRAS_S, self._guardar_programado)
            self._temporizador.daemon = True
            self._temporizador.start()

    def _guardar_programado(self):
        with self._lock:
            self._temporizador = None
        self.guardar()

    def cerrar(self):
        """Al cerrar MILLER: se guarda ya, sin esperar."""
        with self._lock:
            temporizador, self._temporizador = self._temporizador, None
        if temporizador is not None:
            temporizador.cancel()
        self.guardar()

    def cargar(self):
        """La conversación de la última vez (si la hay). Devuelve cuántos mensajes recuperó."""
        if self.ruta is None:
            return 0
        try:
            from utilidades import seguridad
            datos = seguridad.leer_json(self.ruta, None)
        except Exception as error:
            print(f"[CONTEXTO] No se pudo leer la conversación guardada: {error}")
            return 0
        if not isinstance(datos, dict):
            return 0
        tope = int(self.capacidad * MAX_TURNO * LETRAS_POR_FICHA)
        with self._lock:
            turnos = []
            for t in datos.get("turnos") or []:
                if isinstance(t, dict) and str(t.get("contenido", "")).strip() and t.get("rol") in ("usuario", "miller"):
                    c = str(t["contenido"])[:tope]
                    limpio = {k: v for k, v in t.items() if isinstance(k, str) and isinstance(v, (str, int, float, type(None)))}
                    limpio.update(contenido=c, fichas=fichas(c), momento=str(t.get("momento") or datetime.now().isoformat()))
                    turnos.append(limpio)
            self.turnos = turnos
            r = datos.get("resumen")
            if isinstance(r, dict) and isinstance(r.get("texto"), str) and r["texto"]:
                for clave in ("temas", "entidades", "pedidos", "dichos", "hechos"):
                    r[clave] = [str(x) for x in (r.get(clave) or []) if isinstance(x, (str, int, float))]
                r["texto"] = r["texto"][:MAX_RESUMEN]
                r["fichas"], r["veces"] = fichas(r["texto"]), int(r.get("veces") or 1)
                self.resumen = r
            self.archivo = [a for a in (datos.get("archivo") or []) if isinstance(a, dict)][-MAX_ARCHIVO:]
            self.total = int(datos.get("total") or 0)
            self.compactaciones = int(datos.get("compactaciones") or 0)
            self.lleno = bool(datos.get("lleno")) or self.usadas() >= self.capacidad
            if self.usadas() > self.capacidad:            # p. ej. se bajó la capacidad en configuracion.py
                self._desbordar()
            n = len(self.turnos)
        if callable(self.al_cambiar):
            self.al_cambiar(self.estado())
        return n

    # ------------------------------------------------------------ escribir
    def agregar(self, rol, contenido, momento=None, intencion=None, entidad=None, tema=None, caducar_minutos=None):
        contenido = str(contenido or "").strip()
        if not contenido:
            return
        ahora = momento or datetime.now()
        tope = int(self.capacidad * MAX_TURNO * LETRAS_POR_FICHA)
        if len(contenido) > tope:                   # de un mensaje larguísimo basta con lo esencial (su principio)
            contenido = contenido[:tope - 1].rsplit(" ", 1)[0] + "…"
        with self._lock:
            n = fichas(contenido)
            self.turnos.append({"rol": rol, "contenido": contenido, "momento": ahora.isoformat(), "fichas": n,
                                "intencion": intencion, "entidad": entidad, "tema": tema})
            self.total += n
            if caducar_minutos:
                self._caducar(ahora, caducar_minutos)
            if self.usadas() >= self.capacidad:
                self.lleno = True
                self._desbordar()
        self._avisar()

    def anotar_ultimo(self, rol="usuario", **datos):
        """Lo que se supo de la frase después de entenderla (intención, lo nombrado, el tema, el foco, por dónde llegó)."""
        with self._lock:
            for t in reversed(self.turnos):
                if t["rol"] == rol:
                    t.update({k: v for k, v in datos.items() if v})
                    break
        self._programar_guardado()

    def corregir_ultimo(self, rol, contenido):
        """El último mensaje de «rol» pasa a decir «contenido» (la respuesta tal como se le dijo, ya en lenguaje natural)."""
        contenido = str(contenido or "").strip()
        if not contenido:
            return
        tope = int(self.capacidad * MAX_TURNO * LETRAS_POR_FICHA)
        contenido = contenido if len(contenido) <= tope else contenido[:tope - 1].rsplit(" ", 1)[0] + "…"
        with self._lock:
            for t in reversed(self.turnos):
                if t["rol"] == rol:
                    if t["contenido"] != contenido:
                        n = fichas(contenido)
                        self.total += max(0, n - t["fichas"])
                        t.update(contenido=contenido, fichas=n)
                    break
        self._avisar()

    def reemplazar(self, turnos):
        """Para quien asigna la lista entera (pruebas, código antiguo)."""
        with self._lock:
            self.turnos = []
            for t in list(turnos or []):
                if isinstance(t, dict) and str(t.get("contenido", "")).strip():
                    c = str(t["contenido"])
                    self.turnos.append({"rol": t.get("rol", "usuario"), "contenido": c,
                                        "momento": t.get("momento") or datetime.now().isoformat(), "fichas": fichas(c),
                                        "intencion": t.get("intencion"), "entidad": t.get("entidad"), "tema": t.get("tema")})
            if not self.turnos:
                self.resumen, self.lleno = None, False
        self._avisar()

    def _caducar(self, ahora, minutos):
        """Lo muy antiguo no se pierde: pasa al resumen y al archivo."""
        viejos = []
        for t in self.turnos[:-self.conservar]:
            try:
                if (ahora - datetime.fromisoformat(t["momento"])).total_seconds() > minutos * 60:
                    viejos.append(t)
                    continue
            except (TypeError, ValueError):
                pass
            break
        if viejos:
            self.turnos = self.turnos[len(viejos):]
            self._resumir(viejos)

    def _desbordar(self):
        """Lleno y sin limpiar: lo más antiguo se resume para que la ventana nunca pase de su capacidad."""
        objetivo = self.capacidad * 0.92
        while self.usadas() > objetivo and len(self.turnos) > 2:
            minimo = self.conservar if len(self.turnos) > self.conservar else 2
            corte = max(1, min(len(self.turnos) - minimo, len(self.turnos) // 4))
            viejos, self.turnos = self.turnos[:corte], self.turnos[corte:]
            self._resumir(viejos)

    # ------------------------------------------------------------ compactar
    def compactar(self):
        """«Limpia el chat»: todo menos los últimos mensajes pasa al resumen y al archivo. Devuelve el texto del resumen."""
        with self._lock:
            if len(self.turnos) > self.conservar:
                viejos, self.turnos = self.turnos[:-self.conservar], self.turnos[-self.conservar:]
                self._resumir(viejos)
            tope = self.capacidad * MAX_CONSERVADO          # lo conservado no puede volver a llenarla enseguida
            while len(self.turnos) > 2 and sum(t["fichas"] for t in self.turnos) > tope:
                self._resumir([self.turnos.pop(0)])
            self.lleno = False
            self.compactaciones += 1
            texto = self.resumen["texto"] if self.resumen else ""
        self._avisar()
        return texto

    def olvidar(self):
        """Empezar de cero: sin mensajes, ni resumen, ni archivo (también en el disco)."""
        with self._lock:
            self.turnos, self.resumen, self.archivo, self.lleno = [], None, [], False
        self._avisar()
        self.cerrar()                                       # borrado ya, no dentro de un momento
        if self.ruta is not None:                           # y su copia de respaldo: olvidar es olvidar
            for sufijo in (".bak", ".bak.firma"):
                try:
                    self.ruta.with_name(self.ruta.name + sufijo).unlink()
                except OSError:
                    pass

    def _archivar(self, viejos):
        """Cada pregunta con su respuesta, para buscar en ellas más tarde."""
        i = 0
        while i < len(viejos):
            t = viejos[i]
            if t["rol"] == "usuario":
                respuesta = viejos[i + 1]["contenido"] if i + 1 < len(viejos) and viejos[i + 1]["rol"] != "usuario" else ""
                self.archivo.append({"momento": t.get("momento"), "usuario": _corto(t["contenido"], 200),
                                     "miller": _corto(respuesta, 320), "tema": t.get("tema"), "foco": t.get("foco"),
                                     "intencion": t.get("intencion"), "via": t.get("via")})
                i += 2 if respuesta else 1
            else:
                i += 1
        del self.archivo[:-MAX_ARCHIVO]

    def _resumir(self, viejos):
        self._archivar(viejos)
        r = self.resumen or {"temas": [], "entidades": [], "pedidos": [], "dichos": [], "hechos": [], "veces": 0}
        r.setdefault("hechos", [])
        for i, t in enumerate(viejos):
            if t.get("tema"):
                r["temas"].append(t["tema"])
            if t.get("entidad"):
                r["entidades"].append(_corto(t["entidad"], 40))
            if t["rol"] != "usuario":
                continue
            intencion = t.get("intencion")
            if intencion and intencion not in ("DESCONOCIDA", "SALUDO"):
                descripcion = self.describir(intencion) if callable(self.describir) else None
                if descripcion:
                    r["pedidos"].append(descripcion)
            # Lo que se CONTESTÓ (no solo de qué se habló): «Shakira: es una cantante colombiana».
            respuesta = viejos[i + 1]["contenido"] if i + 1 < len(viejos) and viejos[i + 1]["rol"] != "usuario" else ""
            if intencion in CON_HECHO and respuesta and not _SIN_DATO.match(respuesta.strip()):
                asunto = t.get("foco") or t.get("tema") or _corto(t["contenido"], 40)
                r["hechos"].append(f"{asunto}: {_primera_frase(respuesta)}")
            frase = re.sub(r"^miller[\s,]+", "", t["contenido"].strip(), flags=re.I)
            if not _SIN_SENTIDO.fullmatch(re.sub(r"[^\w\s]", "", frase.lower()).strip()):
                r["dichos"].append(_corto(frase, 70))
        r["temas"] = _sin_repetir(r["temas"], 8)
        r["entidades"] = _sin_repetir(r["entidades"], 6)
        r["pedidos"] = _sin_repetir(r["pedidos"], 6)
        r["hechos"] = _sin_repetir(r["hechos"], MAX_HECHOS)
        r["dichos"] = r["dichos"][-3:]
        r["veces"] += 1
        r["texto"] = self._texto_resumen(r)
        r["fichas"] = fichas(r["texto"]) if r["texto"] else 0
        self.resumen = r if r["texto"] else self.resumen

    @staticmethod
    def _texto_resumen(r):
        partes = []
        if r["temas"]:
            partes.append("Hablamos de " + ", ".join(reversed(r["temas"])) + ".")
        if r.get("hechos"):
            partes.append("Lo que le conté: " + "; ".join(reversed(r["hechos"])) + ("" if r["hechos"][0].endswith(".") else "."))
        if r["entidades"]:
            partes.append("Se nombró: " + ", ".join(reversed(r["entidades"])) + ".")
        if r["pedidos"]:
            partes.append("Usted pidió " + ", ".join(reversed(r["pedidos"])) + ".")
        if r["dichos"]:
            partes.append("Lo último que dijo antes: " + "; ".join(f"«{d}»" for d in r["dichos"]) + ".")
        texto = " ".join(partes)
        return texto if len(texto) <= MAX_RESUMEN else texto[:MAX_RESUMEN - 1].rsplit(" ", 1)[0] + "…"

    # ------------------------------------------------------------ leer
    def como_lista(self):
        """Los turnos como siempre: [{"rol", "contenido", "momento"}, …] (sin el resumen)."""
        with self._lock:
            return [{"rol": t["rol"], "contenido": t["contenido"], "momento": t["momento"]} for t in self.turnos]

    def para_conversar(self):
        """Para la mente conversadora: primero el resumen (rol «resumen»), luego los turnos."""
        lista = self.como_lista()
        if self.resumen and self.resumen.get("texto"):
            lista.insert(0, {"rol": "resumen", "contenido": self.resumen["texto"]})
        return lista

    def para_el_chat(self, maximo=60):
        """Lo que el Chat enseña al abrir MILLER: [(quien, texto, momento)], con el resumen primero si lo hay."""
        with self._lock:
            turnos = list(self.turnos)[-maximo:]
            resumen = (self.resumen or {}).get("texto")
        lista = []
        if resumen:
            lista.append(("Contexto", f"Resumen guardado · {resumen}", None))
        for t in turnos:
            quien = "MILLER" if t["rol"] != "usuario" else ("Tú · voz" if t.get("via") == "voz" else "Tú")
            lista.append((quien, t["contenido"], t.get("momento")))
        return lista

    def temas(self):
        """Los temas de la conversación: los de los turnos presentes y los del resumen (los recientes primero)."""
        with self._lock:
            presentes = [t["tema"] for t in self.turnos if t.get("tema")]
            antes = list(self.resumen["temas"]) if self.resumen else []
        return list(reversed(_sin_repetir(antes + presentes, 8)))

    def entidades(self):
        with self._lock:
            presentes = [t["entidad"] for t in self.turnos if t.get("entidad")]
            antes = list(self.resumen["entidades"]) if self.resumen else []
        return list(reversed(_sin_repetir(antes + presentes, 8)))

    # ------------------------------------------------------------ buscar en toda la conversación
    def intercambios(self):
        """Toda la conversación como preguntas con su respuesta: el archivo y luego lo presente (en orden)."""
        with self._lock:
            pares = [dict(a) for a in self.archivo]
            turnos = list(self.turnos)
        pendientes = turnos[:-1] if turnos and turnos[-1]["rol"] == "usuario" else turnos   # sin la pregunta de ahora
        i = 0
        while i < len(pendientes):
            t = pendientes[i]
            if t["rol"] == "usuario":
                respuesta = pendientes[i + 1]["contenido"] if i + 1 < len(pendientes) and pendientes[i + 1]["rol"] != "usuario" else ""
                pares.append({"momento": t.get("momento"), "usuario": t["contenido"], "miller": respuesta,
                              "tema": t.get("tema"), "foco": t.get("foco"), "intencion": t.get("intencion")})
                i += 2 if respuesta else 1
            else:
                i += 1
        return pares

    def buscar(self, consulta, maximo=3):
        """Los intercambios que hablan de «consulta» (todas sus palabras con sentido), del más reciente al más antiguo."""
        palabras = [p for p in _plano(consulta).split() if p not in _VACIAS and len(p) > 1]
        if not palabras:
            return []
        hallados = []
        for par in reversed(self.intercambios()):
            texto = _plano(" ".join(str(par.get(k) or "") for k in ("usuario", "miller", "tema", "foco")))
            if all(re.search(rf"\b{re.escape(p)}", texto) for p in palabras):
                hallados.append(par)
                if len(hallados) >= maximo:
                    break
        if not hallados and self.resumen:              # quizá solo queda en el resumen
            for hecho in reversed(self.resumen.get("hechos") or []):
                if all(re.search(rf"\b{re.escape(p)}", _plano(hecho)) for p in palabras):
                    hallados.append({"momento": None, "usuario": "", "miller": hecho, "hecho": True})
                    break
        return hallados

    def describir_busqueda(self, consulta):
        """«¿Qué me dijiste de Shakira?» / «¿hablamos de la liga?»."""
        consulta = str(consulta or "").strip(" ?¿!¡.,")
        hallados = self.buscar(consulta)
        if not hallados:
            return f"En nuestra conversación no hemos hablado de «{consulta}», señor."
        par = hallados[0]
        if par.get("hecho"):
            return f"De lo que hablamos antes guardo esto: {par['miller']}"
        pregunta = (par.get("intencion") in CON_HECHO or "?" in str(par["usuario"])
                    or re.match(r"(?:que|quien|como|cuando|donde|cual|cuanto|por que)\b", _plano(par["usuario"])))
        texto = f"Sí, señor: {cuando(par.get('momento'))} me {'preguntó' if pregunta else 'dijo'} «{_corto(par['usuario'], 90)}»"
        respuesta = str(par.get("miller") or "")
        if respuesta and (_SIN_DATO.match(respuesta.strip()) or re.search(r"limitado las consultas", respuesta)):
            texto += ", pero entonces no pude contestarle. Si quiere, lo intento ahora."
        elif respuesta:
            texto += f" y le contesté: {_primera_frase(respuesta, 220)}"
        else:
            texto += "."
        if len(hallados) > 1:
            texto += f" Hablamos de eso {len(hallados)} veces o más."
        return texto

    def describir_estado(self):
        """«¿Cuánto contexto queda?»."""
        e = self.estado()
        texto = f"Contexto al {e['porcentaje']} %, señor: {e['usadas']} de {e['capacidad']} fichas."
        if e["nivel"] == "lleno":
            texto += " Está lleno: le recomiendo limpiar el chat. Guardaré un resumen para seguir la conversación."
        elif e["nivel"] == "aviso":
            texto += " Se está llenando; al llenarse le pediré limpiar el chat."
        if self.resumen:
            texto += " Tengo un resumen de lo anterior."
        if e["archivo"]:
            texto += f" Y {e['archivo']} intercambios antiguos archivados, donde puedo buscar."
        return texto

    def describir_resumen(self):
        """«Resume la conversación»: lo de antes (resumen) y lo de ahora (temas y lo último pedido)."""
        temas = self.temas()
        partes = []
        if self.resumen and self.resumen.get("texto"):
            partes.append(self.resumen["texto"])
        presentes = [t for t in self.turnos if t["rol"] == "usuario"][:-1]      # sin la pregunta que se está contestando
        if presentes:
            ultimo = _corto(re.sub(r"^miller[\s,]+", "", presentes[-1]["contenido"], flags=re.I), 70)
            if temas and not (self.resumen and self.resumen.get("texto")):
                partes.append("Hablamos de " + ", ".join(temas[:4]) + ".")
            partes.append(f"Lo último que me pidió: «{ultimo}».")
        if not partes:
            return "Aún no hemos hablado de nada, señor."
        return "Resumen de la conversación, señor. " + " ".join(partes)
