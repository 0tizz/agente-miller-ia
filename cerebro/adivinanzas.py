"""MILLER · Juego de adivinanzas: pregunta, ESPERA la respuesta y la juzga.

- Acierta: le felicita (y explica por qué, si hace falta).
- Falla: le dice que no; a los tres fallos le pregunta si se rinde o quiere otra oportunidad.
- Las oportunidades NO son infinitas: como mucho 2 más, de 2 intentos cada una (7 intentos en total). Al acabarse,
  dice la respuesta UNA sola vez y la partida termina.
- Calla: pasado el tiempo de contestar, MILLER pregunta «¿Se rinde o quiere otra oportunidad?»; si vuelve a callar,
  le dice la respuesta.
- «Me rindo», «dímela»: le da la respuesta, una sola vez (si lo repite, no la vuelve a decir). «Una pista»: le da una.
- Si en vez de contestar da una orden («pon música»), el juego se deja y la orden se cumple.

No sabe nada del cerebro: recibe frases ya normalizadas (sin tildes, en minúsculas) y devuelve frases para decir.
"""
import random
import re
import time
from collections import namedtuple
from difflib import SequenceMatcher

from utilidades.texto import limpio

Adivinanza = namedtuple("Adivinanza", "pregunta respuestas pista explicacion")

ADIVINANZAS = (
    Adivinanza("¿Qué tiene dientes y no muerde?", ("peine", "peinilla"), "Lo usa cada mañana frente al espejo.", ""),
    Adivinanza("¿Qué tiene agujas y no pincha?", ("reloj",), "Le dice algo que usted me pregunta a menudo.",
               "Sus agujas son las manecillas."),
    Adivinanza("¿Qué sube y baja sin moverse?", ("escalera", "escaleras", "escalon"), "Está en casi todos los edificios.", ""),
    Adivinanza("Cuanto más le quitas, más grande se hace. ¿Qué es?", ("hoyo", "agujero", "hueco", "pozo"),
               "Se hace con una pala.", ""),
    Adivinanza("¿Qué se moja mientras seca?", ("toalla",), "La usa al salir de la ducha.", ""),
    Adivinanza("¿Qué tiene ciudades sin casas y ríos sin agua?", ("mapa", "atlas"), "Sirve para no perderse.", ""),
    Adivinanza("¿Qué tiene ojos y no ve?", ("aguja", "papa", "patata", "huracan"), "Algunas sirven para coser.",
               "También valen la papa y el huracán: tienen ojo y no ven."),
    Adivinanza("¿Qué tiene cuello y no tiene cabeza?", ("botella", "camisa"), "Puede estar en la nevera.", ""),
    Adivinanza("¿Qué tiene un ojo y no ve, y lleva hilo para coser?", ("aguja",), "Es muy fina y pincha.", ""),
    Adivinanza("Blanco por dentro, verde por fuera; si quiere que se lo diga, espere. ¿Qué es?", ("pera",),
               "La respuesta está escondida en la misma adivinanza.", "Estaba escondida al final de la adivinanza."),
    Adivinanza("Oro parece, plata no es. ¿Qué es?", ("platano", "banano", "banana"), "Es una fruta amarilla.",
               "Juega con las mismas palabras de la adivinanza."),
    Adivinanza("Vuela sin alas, silba sin boca. ¿Qué es?", ("viento", "aire"), "Mueve las hojas de los árboles.", ""),
    Adivinanza("¿Qué se rompe al nombrarlo?", ("silencio",), "Yo lo rompo cada vez que hablo.", ""),
    Adivinanza("Tengo teclas pero no abro puertas. ¿Qué soy?", ("piano", "teclado", "computador", "ordenador"),
               "Puede sonar o escribir.", ""),
    Adivinanza("¿Qué es lo que cuanto más grande es, menos se ve?", ("oscuridad", "noche", "tiniebla"),
               "Llega cuando se apaga la luz.", ""),
    Adivinanza("Tiene hojas y no es árbol, tiene lomo y no es caballo. ¿Qué es?", ("libro", "cuaderno"),
               "Se lee.", ""),
    Adivinanza("Siempre llega, pero nunca está aquí. ¿Qué es?", ("mañana",), "Pasa después de hoy.",
               "Cuando llega, ya es hoy."),
    Adivinanza("¿Qué pesa más, un kilo de hierro o un kilo de plumas?", ("lo mismo", "igual", "ninguno", "ambos",
                                                                        "los dos", "pesan lo mismo"),
               "Fíjese en la palabra kilo.", "Los dos pesan un kilo."),
)

INTENTOS_PRIMERA_RONDA = 3          # intentos antes de preguntar si se rinde
INTENTOS_POR_OPORTUNIDAD = 2        # intentos que da cada «otra oportunidad»
MAX_OPORTUNIDADES = 2               # cuántas veces puede pedir otra oportunidad (también tras quedarse callado)

ACIERTOS = ("¡Correcto, señor! Era {r}.", "¡Exacto! {R}. Muy bien pensado, señor.", "¡Lo tiene! Era {r}, señor.",
            "Acertó, señor: {r}. No hay quien le gane.")
ACIERTOS_RAPIDOS = ("¡A la primera, señor! Era {r}.", "¡Ni lo pensó! {R}, a la primera.")
ACIERTOS_CON_PISTA = ("¡Correcto! Era {r}. La pista ayudó, pero el mérito es suyo, señor.",)
FALLOS = ("No es eso, señor. Piense un poco más.", "Frío, frío, señor. Inténtelo otra vez.",
          "Tampoco, señor. Siga intentando.")
CASI = ("¡Muy cerca, señor! Pero no es exactamente eso.", "Caliente, caliente, señor. Afine la respuesta.")
ULTIMO_INTENTO = " Le queda un intento."
REVELAR = ("Era {r}, señor. {e}¿Quiere otra?", "La respuesta es {r}. {e}¿Le cuento otra, señor?",
           "Se la digo, señor: {r}. {e}¿Otra?")
REVELAR_SIN_OPORTUNIDADES = ("Se acabaron las oportunidades, señor. Era {r}. {e}¿Quiere otra?",
                             "No le quedan oportunidades, señor: era {r}. {e}¿Le cuento otra?")
REVELAR_POR_SILENCIO = ("Como no me contesta, se la digo: era {r}. {e}Cuando quiera otra, me avisa, señor.",)
YA_DICHA = ("Ya se la dije, señor. ¿Le cuento otra?", "Esa ya está resuelta, señor. ¿Quiere otra?")
OTRA_OPORTUNIDAD = ("Muy bien, señor. {quedan} Le repito: {p}", "Adelante, señor. {quedan} {p}")
REPETIR = ("Le repito, señor: {p}", "Claro, señor: {p}")
PREGUNTA_RENDIRSE = ("¿Se rinde, señor, o quiere otra oportunidad?",
                     "¿Qué dice, señor? ¿Se rinde o lo intenta otra vez?")
PREGUNTA_RENDIRSE_TRAS_FALLOS = ("Lleva {n} intentos, señor. ¿Se rinde o quiere otra oportunidad?",)
PISTA = ("Una pista, señor: {pista}", "Le ayudo un poco: {pista}")
SIN_MAS_PISTAS = ("Ya le di la pista, señor: {pista}",)
PRESENTAR = ("Una adivinanza, señor: {p} Le escucho.", "A ver si la adivina, señor: {p}",
             "Ahí va una, señor: {p} Tómese su tiempo.")

_ARTICULOS = {"el", "la", "los", "las", "un", "una", "unos", "unas", "es", "era", "son", "creo", "que", "pues", "seria",
              "sera", "mmm", "eh", "este", "esta", "a", "ver", "miller", "yo", "digo", "lo", "se", "ya", "se", "de"}
_RE_RENDIRSE = re.compile(r"\b(me rindo|nos rendimos|me doy por vencid[oa]|me doy por rendid[oa]|no (lo |la )?se|"
                          r"ni idea|no tengo idea|no se me ocurre|dimela|dimelo|dime la respuesta|cual es la respuesta|"
                          r"cual era(?! la pregunta)|que era|dime que es|dime que era|rendido|rendida|paso|ya no se|me ganaste|"
                          r"me gano|no la adivino|no adivino)\b")
_RE_PISTA = re.compile(r"\b(una pista|dame una pista|pista|ayudame|ayuda|dame una ayuda|otra pista)\b")
_RE_OTRA_OPORTUNIDAD = re.compile(r"\b(otra oportunidad|otro intento|dejame pensar|dejame intentar|voy a intentar|"
                                  r"lo intento|intentarlo|intento otra vez|otra vez|espera|esperame|un momento|"
                                  r"dame tiempo|todavia no|aun no|ya casi)\b")
_RE_REPETIR = re.compile(r"\b(repitela|repitemela|repite|repitemela|como era|cual era la pregunta|no te escuche|"
                         r"no te oi|que dijiste)\b")
_RE_OTRA_ADIVINANZA = re.compile(r"\b(otra|otra adivinanza|cuentame otra|dime otra|una mas|otra mas)\b")


plano = limpio             # minúsculas, sin tildes ni signos (utilidades/texto.py)


def _palabras(texto):
    return [p for p in plano(texto).split() if p not in _ARTICULOS]


_ASI_SE_DICE = {"mañana": "el mañana"}


def _con_articulo(respuesta):
    """«peine» → «el peine» (para decirlo con naturalidad). Lo que ya es una frase («lo mismo») se dice tal cual."""
    if respuesta in _ASI_SE_DICE:
        return _ASI_SE_DICE[respuesta]
    if " " in respuesta:
        return respuesta
    femenino = respuesta.endswith(("a", "ion", "dad")) and respuesta not in ("mapa", "planeta", "dia", "papa")
    return ("la " if femenino else "el ") + respuesta


def parecido(dicho, respuesta):
    """0-1: cuánto se parece lo dicho a la respuesta. Tolera palabras mal oídas («peinee», «la escaleras»)."""
    palabras_dichas = _palabras(dicho)
    objetivo = _palabras(respuesta) or plano(respuesta).split()
    if not palabras_dichas or not objetivo:
        return 0.0
    if " ".join(objetivo) in " ".join(palabras_dichas):
        return 1.0
    mejor = 0.0
    for palabra in palabras_dichas:
        for meta in objetivo:
            if len(palabra) >= 4 and len(meta) >= 4 and (palabra.startswith(meta[:-1]) or meta.startswith(palabra[:-1])):
                mejor = max(mejor, 0.95)
            mejor = max(mejor, SequenceMatcher(None, palabra, meta).ratio())
    return mejor


Juicio = namedtuple("Juicio", "tipo texto")     # tipo: acierto | casi | fallo | revelar | pista | otra | ninguno


class JuegoAdivinanzas:
    """Una partida a la vez. espera_s: cuánto espera una respuesta antes de preguntar si se rinde."""
    ACIERTO, CASI = 0.84, 0.70

    def __init__(self, espera_s=15.0, azar=None, reloj=time.monotonic):
        self.espera_s = float(espera_s)
        self.azar = azar or random.Random()
        self.reloj = reloj
        self.actual = None
        self.intentos = 0                # intentos fallidos en total
        self.limite = 0                  # hasta cuántos intentos llega esta ronda
        self.oportunidades = 0           # «otra oportunidad» ya dadas
        self.pista_dada = False
        self.fase = None                 # "esperando" | "rendirse" (ya preguntó si se rinde)
        self.hasta = 0.0
        self.recientes = []
        self.ultima_resuelta = None      # la última que terminó (para no repetir su respuesta)
        self.aciertos = self.fallos_totales = 0

    # ------------------------------------------------------------ estado
    def activo(self):
        return self.actual is not None

    def quedan_oportunidades(self):
        return MAX_OPORTUNIDADES - self.oportunidades

    def _reiniciar_espera(self):
        self.hasta = self.reloj() + self.espera_s

    def _terminar(self):
        self.ultima_resuelta = self.actual
        self.actual, self.fase, self.intentos, self.limite, self.oportunidades, self.pista_dada = None, None, 0, 0, 0, False

    def _decir(self, opciones, **datos):
        return self.azar.choice(opciones).format(**datos)

    def _datos_respuesta(self):
        r = _con_articulo(self.actual.respuestas[0])
        e = (self.actual.explicacion.strip() + " ") if self.actual.explicacion else ""
        return {"r": r, "R": r[:1].upper() + r[1:], "e": e}

    # ------------------------------------------------------------ empezar
    def nueva(self, indice=None):
        """Empieza una partida y devuelve la frase con la pregunta (sin la respuesta)."""
        if indice is None:
            libres = [i for i in range(len(ADIVINANZAS)) if i not in self.recientes] or list(range(len(ADIVINANZAS)))
            indice = self.azar.choice(libres)
        self.recientes = (self.recientes + [indice])[-(len(ADIVINANZAS) - 1):]
        self.actual = ADIVINANZAS[indice]
        self.intentos, self.oportunidades, self.pista_dada, self.fase = 0, 0, False, "esperando"
        self.limite = INTENTOS_PRIMERA_RONDA
        self._reiniciar_espera()
        return self._decir(PRESENTAR, p=self.actual.pregunta)

    # ------------------------------------------------------------ silencio
    def vencida(self):
        """¿Pasó el tiempo de contestar sin respuesta? (El bucle de voz lo consulta cuando hay silencio.)"""
        return self.activo() and self.reloj() > self.hasta

    def por_silencio(self):
        """Lo que MILLER dice cuando usted no contesta a tiempo, o None si aún no toca.
        La primera vez pregunta si se rinde (si le quedan oportunidades); si vuelve a callar, dice la respuesta y termina."""
        if not self.vencida():
            return None
        if self.fase == "esperando" and self.quedan_oportunidades() > 0:
            self.fase = "rendirse"
            self._reiniciar_espera()
            return self._decir(PREGUNTA_RENDIRSE)
        texto = self._decir(REVELAR_POR_SILENCIO, **self._datos_respuesta())
        self._terminar()
        return texto

    # ------------------------------------------------------------ juzgar lo que dice
    def juzgar(self, frase):
        """Juicio(tipo, texto), o None si la frase puede ser un intento (o una orden): eso lo decide quien llama."""
        if not self.activo():
            return Juicio("ninguno", "")
        t = re.sub(r"^miller\s+", "", plano(frase))
        if not t:
            return Juicio("ninguno", "")
        if max(parecido(t, r) for r in self.actual.respuestas) >= self.ACIERTO:
            return self._acierto()
        if es_rendirse(t) or (self.fase == "rendirse" and re.fullmatch(r"(si|si me rindo|bueno|vale|ok|esta bien|ya|"
                                                                          r"dale)( senor)?", t)):
            return self._revelar()
        if _RE_PISTA.search(t):
            return self._pista()
        if _RE_REPETIR.search(t):
            self._reiniciar_espera()
            return Juicio("repetir", self._decir(REPETIR, p=self.actual.pregunta))
        if _RE_OTRA_OPORTUNIDAD.search(t) or (self.fase == "rendirse" and re.fullmatch(
                r"(no|no me rindo|nunca|otra|una mas|claro que no)( senor)?", t)):
            if self.fase != "rendirse":                          # no se lo había preguntado: sigue en su turno
                self._reiniciar_espera()
                return Juicio("repetir", self._decir(REPETIR, p=self.actual.pregunta))
            return self._otra_oportunidad()
        return None

    def _otra_oportunidad(self):
        if self.quedan_oportunidades() <= 0:
            return self._revelar(sin_oportunidades=True)
        self.oportunidades += 1
        self.limite = self.intentos + INTENTOS_POR_OPORTUNIDAD
        self.fase = "esperando"
        self._reiniciar_espera()
        quedan = self.quedan_oportunidades()
        aviso = ("Es su última oportunidad." if quedan == 0 else
                 f"Tiene {INTENTOS_POR_OPORTUNIDAD} intentos más.")
        return Juicio("otra", self._decir(OTRA_OPORTUNIDAD, quedan=aviso, p=self.actual.pregunta))

    def intento(self, frase):
        """Cuenta la frase como intento fallido (o «casi»). Al agotar la ronda pregunta si se rinde; si ya no le quedan
        oportunidades, dice la respuesta y termina."""
        t = plano(frase)
        puntos = max(parecido(t, r) for r in self.actual.respuestas)
        self.intentos += 1
        self.fallos_totales += 1
        self._reiniciar_espera()
        if self.intentos >= self.limite:
            if self.quedan_oportunidades() <= 0:
                return self._revelar(sin_oportunidades=True, tipo="fallo")
            self.fase = "rendirse"
            return Juicio("fallo", self._decir(FALLOS[:1]) + " " + self._decir(PREGUNTA_RENDIRSE_TRAS_FALLOS, n=self.intentos))
        self.fase = "esperando"
        texto = self._decir(CASI if puntos >= self.CASI else FALLOS)
        if self.limite - self.intentos == 1 and self.quedan_oportunidades() <= 0:
            texto += ULTIMO_INTENTO
        return Juicio("casi" if puntos >= self.CASI else "fallo", texto)

    def _acierto(self):
        datos = self._datos_respuesta()
        opciones = ACIERTOS_CON_PISTA if self.pista_dada else ACIERTOS_RAPIDOS if self.intentos == 0 else ACIERTOS
        texto = self._decir(opciones, **datos)
        if self.actual.explicacion:
            texto += " " + self.actual.explicacion
        self.aciertos += 1
        self._terminar()
        return Juicio("acierto", texto + " ¿Otra?")

    def _revelar(self, sin_oportunidades=False, tipo="revelar"):
        texto = self._decir(REVELAR_SIN_OPORTUNIDADES if sin_oportunidades else REVELAR, **self._datos_respuesta())
        self._terminar()
        return Juicio(tipo if tipo != "fallo" else "revelar", texto)

    def _pista(self):
        self._reiniciar_espera()
        if self.pista_dada:
            return Juicio("pista", self._decir(SIN_MAS_PISTAS, pista=self.actual.pista))
        self.pista_dada = True
        return Juicio("pista", self._decir(PISTA, pista=self.actual.pista))

    def juzgar_repetido(self, frase):
        """¿Repite la respuesta de la que acaba de terminar? (Su eco o un «el peine» dicho dos veces.)"""
        anterior = self.ultima_resuelta
        return anterior is not None and max(parecido(frase, r) for r in anterior.respuestas) >= self.ACIERTO

    def ya_dicha(self):
        """Tras terminar, «me rindo» otra vez (o el eco de la voz) no repite la respuesta."""
        return self._decir(YA_DICHA)

    def abandonar(self):
        """Usted pasó a otra cosa: la partida se deja sin decir nada."""
        self._terminar()


def es_rendirse(frase):
    """«me rindo», «no sé», «dímela»…"""
    return bool(_RE_RENDIRSE.search(plano(frase)))


def pide_otra(frase):
    """«otra», «cuéntame otra»: tras terminar una adivinanza, quiere jugar otra vez."""
    return bool(_RE_OTRA_ADIVINANZA.search(plano(frase)))
