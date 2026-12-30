"""
cerebro/conexion.py — La conexión entre los mensajes de una conversación.

Una frase suelta muchas veces solo se entiende por lo que se dijo antes. Esto la completa con la ventana de contexto
(cerebro/ventana_contexto.py) ANTES de entenderla, como hace una persona:

  - Preguntas de seguimiento sobre lo mismo:   «quién es Shakira» → «¿cuántos años tiene?»  = «cuántos años tiene shakira»
                                               «¿y dónde nació ella?» / «¿cuál es su canción más famosa?»
  - «¿Y …?» cambiando solo una cosa:           «qué tal el clima en Bogotá» → «¿y en Medellín?» = «… en medellin»
                                               «quién es Shakira» → «¿y Karol G?» = «quién es karol g»
  - «¿Y tú?» / «¿y a ti?»:                     «me gusta esta canción» → «¿y a ti?» = «te gusta esta canción»
  - «Guárdalo», «recuerda eso», «apúntalo»:    guarda en la memoria lo último que dijo MILLER.

Además dice de qué cosa se está hablando (el «foco»): así la frase completada queda anotada con su tema, y la
siguiente pregunta de seguimiento sigue apuntando a lo mismo.

Solo completa frases que solas no se entienden (o preguntas sin de quién o de qué). Si no está seguro, no toca nada.
"""

import re
from datetime import datetime

VIGENCIA_S = 15 * 60           # un foco de hace más de un cuarto de hora ya no es «eso» ni «él»
MIRAR_TURNOS = 8               # cuántos mensajes atrás se busca de qué se hablaba

# Intenciones que dejan un foco (algo o alguien de quien se puede seguir preguntando).
CON_FOCO = {"PREGUNTA_INTERNET", "AMPLIAR_CONSULTA", "BUSCAR_MEMORIA", "CONSULTAR_MEMORIA", "REPRODUCIR_CANCION",
            "AGREGAR_COLA_AUDIO", "BUSCAR_NAVEGADOR", "DESCARGAR_MUSICA", "GUARDAR_MEMORIA", "CLIMA", "NOTICIAS"}
# Las que dejan un tema de conversación (alguien o algo de quien se habló), no una orden de música.
DE_CONOCIMIENTO = {"PREGUNTA_INTERNET", "AMPLIAR_CONSULTA", "BUSCAR_MEMORIA", "CONSULTAR_MEMORIA", "GUARDAR_MEMORIA",
                   "CLIMA", "NOTICIAS"}
# Lo que se puede volver a preguntar cambiando una sola cosa («¿y en Medellín?», «¿y Karol G?»).
REPETIBLES = CON_FOCO | {"ABRIR_APLICACION", "ABRIR_SITIO_WEB", "BUSCAR_ARCHIVO"}

_INTERROGATIVA = re.compile(
    r"^(?:y )?(?:cuantos?|cuantas?|donde|de donde|cuando|desde cuando|como|quien(?:es)?|con quien|que|cual(?:es)?|"
    r"en que|a que|por que|para que|es|era|fue|tiene|sigue|esta)\b")
_PRONOMBRE_FINAL = re.compile(r"\b(?:el|ella|ellos|ellas|eso|esto|ese|esa|aquel|aquella|lo|la)$")
_POSESIVO = re.compile(r"\b(?:su|sus)\b")
_PALABRAS_PREGUNTA = set("""y cuanto cuantos cuanta cuantas donde de cuando desde como quien quienes con que cual cuales en a
por para es era fue son eran fueron tiene tenia tienen sigue siguen esta estan estaba vive vivia nacio murio mide pesa gano
canta canto toca juega jugo escribio dirigio fundo invento descubrio sabes sabe hace hizo cumple cumplio queda quedan va
iba el la los las lo un una unos unas su sus mas muy ya ahora hoy aun todavia se le les me te nos al del hay""".split())
# Cosas que se preguntan DE algo o alguien (no son el tema por sí solas).
_ATRIBUTOS = set("""anos ano edad altura estatura peso esposa esposo novio novia pareja hijos hijo hijas hija padre madre
padres hermanos hermano hermana familia nacionalidad pais ciudad origen nombre apellido real canciones cancion disco discos
album albumes pelicula peliculas serie series libros libro premios premio goles equipo equipos carrera profesion trabajo
capital poblacion habitantes idioma moneda presidente fundador historia significado signo cumpleanos fecha nacimiento
muerte primero primera ultimo ultima lider campeon ganador puesto posicion tabla resultado marcador famosa famoso famosas
famosos mejor mejores conocida conocido conocidas conocidos exito exitos fama dinero fortuna musica genero estilo
instrumento banda grupo integrantes miembros""".split())
_NO_ES_FOCO = {"ahora", "luego", "despues", "entonces", "que mas", "eso", "esto", "bien", "mal", "que", "como", "si", "no",
               "tu", "ti", "usted", "a ti", "vos", "mas", "otra", "otro", "otra vez", "algo mas"}

_Y_ALGO = re.compile(r"^y (?:(en|de|del|con|para|sobre|a|al|por) )?(.+?)(?: que| que tal| entonces)?$")
_Y_TU = re.compile(r"^y (?:tu|a ti|usted|a usted|vos|tu que|tu que opinas|a ti que te parece|tu que tal)$")
_GUARDALO = re.compile(r"^(?:guarda(?:lo|la)?|guarda eso|recuerda(?:lo|la)?|recuerda eso|apunta(?:lo|la)?|apunta eso|"
                       r"anota(?:lo|la)?|anota eso|memoriza(?:lo|la)?|memoriza eso|no lo olvides|no olvides eso)"
                       r"(?: por favor)?$")


def _limpiar(t):
    return re.sub(r"\s+", " ", re.sub(r"^miller[\s,]+", "", str(t or "").strip())).strip(" ?¿!¡.,")


class Conexion:
    def __init__(self, cerebro):
        self.cerebro = cerebro
        self.foco = None              # el foco con el que se completó la última frase (para anotarla con su tema)

    # ------------------------------------------------------------ lo que hay en la conversación
    def _turnos(self):
        ventana = getattr(self.cerebro, "ventana_contexto", None)
        if ventana is None:
            return []
        with ventana._lock:
            turnos = list(ventana.turnos)
        if turnos and turnos[-1]["rol"] == "usuario":
            turnos = turnos[:-1]                     # la frase que se está entendiendo ahora no cuenta
        return turnos[-MIRAR_TURNOS * 2:]

    @staticmethod
    def _vigente(turno, ahora):
        try:
            return (ahora - datetime.fromisoformat(turno["momento"])).total_seconds() <= VIGENCIA_S
        except (TypeError, ValueError, KeyError):
            return True

    def foco_actual(self, de_conocimiento=False):
        """(foco, turno) de lo último de lo que se habló (alguien o algo), o (None, None).
        de_conocimiento: para una pregunta («¿cuántos años tiene?») vale antes lo último que se PREGUNTÓ (Shakira) que
        una orden de música dicha después (pon Metallica), si es de hace poco (los últimos 4 mensajes suyos)."""
        ahora = datetime.now()
        candidatos = []
        for t in reversed(self._turnos()):
            if t["rol"] != "usuario" or not self._vigente(t, ahora):
                continue
            foco = t.get("foco") or (t.get("entidad") if t.get("intencion") in CON_FOCO else None) \
                or (t.get("tema") if t.get("intencion") in CON_FOCO else None)
            candidatos.append((str(foco).strip().lower() if foco else None, t))
        validos = [(f, t) for f, t in candidatos if f and f not in _NO_ES_FOCO]
        if de_conocimiento:
            for f, t in validos:
                if t.get("intencion") in DE_CONOCIMIENTO and candidatos.index((f, t)) < 4:
                    return f, t
        return validos[0] if validos else (None, None)

    def ultimo_usuario(self):
        ahora = datetime.now()
        for t in reversed(self._turnos()):
            if t["rol"] == "usuario" and self._vigente(t, ahora):
                return t
        return None

    def ultima_de_miller(self):
        for t in reversed(self._turnos()):
            if t["rol"] != "usuario":
                return t["contenido"]
        return None

    # ------------------------------------------------------------ completar
    def _intencion(self, frase):
        try:
            return self.cerebro.detectar_intencion(frase)
        except Exception:
            return "DESCONOCIDA"

    def _sin_tema(self, t):
        """¿La pregunta no dice de quién o de qué? («cuántos años tiene», «dónde nació», «cuál es su mejor canción»)."""
        if _POSESIVO.search(t) or _PRONOMBRE_FINAL.search(t):
            return True
        if not _INTERROGATIVA.match(t):
            return False
        propias = [p for p in t.split() if p not in _PALABRAS_PREGUNTA and p not in _ATRIBUTOS and len(p) > 2]
        return not propias and len(t.split()) <= 8

    @staticmethod
    def _con_foco(t, foco):
        t = re.sub(r"^y ", "", t)
        if _POSESIVO.search(t):                       # «cuál es su canción más famosa» → «… canción más famosa de X»
            return re.sub(r"\s+", " ", _POSESIVO.sub("", t)).strip() + f" de {foco}"
        if _PRONOMBRE_FINAL.search(t):                # «dónde nació ella» → «dónde nació X»
            return _PRONOMBRE_FINAL.sub(foco, t)
        return f"{t} {foco}"                          # «cuántos años tiene» → «cuántos años tiene X»

    def resolver(self, frase):
        """La frase completa a la que se refiere, o None si se entiende sola (o no se sabe completarla)."""
        self.foco = None
        t = _limpiar(frase)
        if not t or len(t.split()) > 10:
            return None
        # «Guárdalo» / «recuerda eso»: lo último que dijo MILLER.
        if _GUARDALO.fullmatch(t):
            dicho = self.ultima_de_miller()
            if dicho:
                dicho = re.split(r"\s+Fuente:", dicho)[0].strip()
                return f"recuerda que {dicho[:300]}"
            return None
        # «¿Y tú?» / «¿y a ti?».
        if _Y_TU.fullmatch(t):
            return self._y_tu()
        intencion = self._intencion(t)
        # «¿Y en Medellín?» / «¿y Karol G?»: lo mismo que antes, cambiando una cosa.
        m = _Y_ALGO.fullmatch(t)
        if m and intencion == "DESCONOCIDA" or (m and intencion == "PREGUNTA_INTERNET" and len(t.split()) <= 4):
            cambiada = self._cambiar(m.group(1), m.group(2))
            if cambiada:
                return cambiada
        # Una pregunta que no dice de quién o de qué: se completa con el foco.
        if intencion in ("DESCONOCIDA", "PREGUNTA_INTERNET") and self._sin_tema(t):
            foco, _turno = self.foco_actual(de_conocimiento=True)
            if foco:
                self.foco = foco
                return self._con_foco(t, foco)
        return None

    def _cambiar(self, preposicion, nuevo):
        nuevo = nuevo.strip()
        if not nuevo or nuevo in _NO_ES_FOCO or len(nuevo.split()) > 4:
            return None
        if _INTERROGATIVA.match(nuevo) or nuevo.split()[0] in _PALABRAS_PREGUNTA:
            return None                               # «¿y dónde nació?» no cambia de tema: pregunta más de lo mismo
        foco, turno = self.foco_actual()
        previo = self.ultimo_usuario()
        base = turno if turno is not None else previo
        if base is None or base.get("intencion") not in REPETIBLES:
            return None
        texto = _limpiar(base.get("resuelto") or base["contenido"]).lower()
        if preposicion and re.search(rf"\b{preposicion} \w+(?: \w+){{0,2}}$", texto):
            self.foco = nuevo                         # «el clima en bogotá» → «el clima en medellín»
            return re.sub(rf"\b{preposicion} \w+(?: \w+){{0,2}}$", f"{preposicion} {nuevo}", texto)
        if foco and foco in texto:
            self.foco = nuevo                         # «quién es shakira» → «quién es karol g»
            return texto.replace(foco, nuevo)
        return None

    def _y_tu(self):
        previo = self.ultimo_usuario()
        if previo is None:
            return None
        intencion, texto = previo.get("intencion"), _limpiar(previo["contenido"]).lower()
        if intencion in ("ME_GUSTA_CANCION", "NO_ME_GUSTA_CANCION"):
            return "te gusta esta cancion"
        if intencion in ("FAVORITA_DEL_USUARIO",):
            return "cual es tu cancion favorita"
        if re.search(r"\b(?:estoy|me siento|ando|me encuentro)\b", texto):
            return "como estas"
        if re.search(r"\bme gusta(?:n)?\b", texto) and re.search(r"\b(?:musica|cancion|canciones|artista)\b", texto):
            return "que musica te gusta"
        return None


# ======================================================================================================================
# HABLAR DE LA PROPIA CONVERSACIÓN
# ======================================================================================================================
def lo_que_dijo_usted(ventana, maximo=3):
    """«¿Qué te dije?» / «¿qué te pregunté antes?»: lo último que dijo usted (sin contar esta pregunta)."""
    with ventana._lock:
        turnos = list(ventana.turnos)
        resumen = (ventana.resumen or {}).get("texto")
    if turnos and turnos[-1]["rol"] == "usuario":
        turnos = turnos[:-1]
    dichos = [_limpiar(t["contenido"]) for t in reversed(turnos) if t["rol"] == "usuario"][:maximo]
    if not dichos:
        return ("En esta conversación aún no me había dicho nada, señor." if not resumen
                else "De lo de antes guardo un resumen: " + resumen)
    texto = f"Lo último que me dijo fue «{dichos[0]}»"
    if len(dichos) > 1:
        texto += "; antes, " + " y ".join(f"«{d}»" for d in dichos[1:])
    return texto + ", señor."


def lo_que_dijo_miller(ventana):
    """«¿Qué me dijiste?» / «repite lo que dijiste»: su última respuesta (sin contar esta pregunta)."""
    with ventana._lock:
        turnos = list(ventana.turnos)
    if turnos and turnos[-1]["rol"] == "usuario":
        turnos = turnos[:-1]
    for t in reversed(turnos):
        if t["rol"] != "usuario":
            return f"Le dije: {t['contenido']}"
    return "Aún no le había dicho nada en esta conversación, señor."


# «¿Qué me dijiste de Shakira?», «¿hablamos de la liga?», «¿qué te pregunté sobre el clima?»: buscar en la conversación.
RE_CONVERSACION_SOBRE = re.compile(
    r"(?:que|lo que) (?:me )?(?:dijiste|contaste|respondiste|contestaste|explicaste) (?:de|del|sobre|acerca de|de lo de) (.+)|"
    r"que (?:hablamos|habiamos hablado|hemos hablado|conversamos|dijimos) (?:de|del|sobre|acerca de) (.+)|"
    r"que te (?:pregunte|dije|conte|pedi) (?:de|del|sobre|acerca de) (.+)|"
    r"(?:cuando|alguna vez|ya) (?:te pregunte|hablamos|te hable|me hablaste) (?:de|del|sobre|por) (.+)|"
    r"(?:hablamos|hemos hablado|habiamos hablado) (?:de|del|sobre|acerca de) (.+)|"
    r"(?:recuerdas|te acuerdas de) lo que (?:me dijiste|hablamos|te pregunte) (?:de|del|sobre|acerca de) (.+)")


def asunto_de_conversacion(frase):
    """De «qué me dijiste de Shakira» → «shakira». None si no es una pregunta así."""
    m = RE_CONVERSACION_SOBRE.fullmatch(_limpiar(frase).lower())
    if not m:
        return None
    asunto = next((g for g in m.groups() if g), "").strip()
    return re.sub(r"^(?:el|la|los|las|lo) (?=\w{3,})", "", asunto).strip() or None
