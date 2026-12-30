"""
cerebro/temas.py — El hilo de la conversación.

No cuenta cuántas frases se dijeron en el día: sabe DE QUÉ se está hablando. Cada turno que trata de algo (una canción,
una pregunta a internet, un recuerdo, los chistes…) deja aquí su tema. Así MILLER puede:

  - entender «háblame más de eso», «qué más», «y de eso qué recuerdas», «otro» (tras un chiste);
  - decir de qué estaban hablando («¿de qué hablábamos?»);
  - notar que un tema vuelve una y otra vez y guardarlo entre sus propios recuerdos.

Solo vive en memoria (corto plazo): al cerrar MILLER se olvida, como una conversación.
"""

import re
import time
from utilidades.texto import limpio

VIGENCIA_S = 15 * 60          # un tema de hace más de un cuarto de hora ya no es «eso»
MAX_TEMAS = 8
REPETIDO = 3                  # a la tercera vez que sale un tema, MILLER lo guarda como recuerdo propio

# Intenciones que dan un tema fijo (sin mirar la frase).
TEMA_DE = {
    "CHISTE": "los chistes", "RISA": "los chistes", "RECHAZO_BROMA": "los chistes",
    "NOTICIAS": "las noticias", "CLIMA": "el clima", "ALARMA": "las alarmas", "ALARMAS": "las alarmas",
    "EMOCION": "cómo me siento", "PERSONALIDAD": "mi forma de ser", "QUIEN_SOY": "quién soy",
    "MIS_RECUERDOS": "nuestros recuerdos", "GUSTO_MUSICAL": "la música", "DISGUSTO_MUSICAL": "la música", "CANCION_FAVORITA": "la música",
    "REPRODUCIR_MUSICA": "la música", "ME_GUSTA_CANCION": "la música", "NO_ME_GUSTA_CANCION": "la música",
}
# Intenciones de las que se saca el tema de la propia frase o de lo que nombró.
CON_TEMA_PROPIO = {"PREGUNTA_INTERNET", "BUSCAR_MEMORIA", "GUARDAR_MEMORIA", "REPRODUCIR_CANCION", "AGREGAR_COLA_AUDIO",
                   "DESCARGAR_MUSICA", "BUSCAR_NAVEGADOR", "AMPLIAR_CONSULTA"}
# Lo que no cambia de tema (preguntar la hora no rompe el hilo).
SIN_TEMA = {"HORA", "FECHA", "SALUDO", "AYUDA", "SUBIR_VOLUMEN", "BAJAR_VOLUMEN", "ESTABLECER_VOLUMEN", "SILENCIAR",
            "PAUSAR_MUSICA", "REANUDAR_MUSICA", "SIGUIENTE_CANCION", "ANTERIOR_CANCION", "TEMA_CONVERSACION", "SALIR",
            "CONVERSACION_SOBRE", "CONVERSACION_USUARIO", "CONVERSACION_MILLER", "ESTADO_CONTEXTO", "RESUMEN_CONVERSACION", "LIMPIAR_CHAT", "OLVIDAR_CONVERSACION",
            "NOVEDADES", "BATERIA", "ESPACIO_DISCO"}

_VACIAS = set("""a al algo alguien algun alguna algunas alguno algunos ante antes asi aun cada como con contra cual cuales
cuando de del desde donde dos el ella ellas ellos en entre era eres es esa esas ese eso esos esta estas este esto estos
fue fueron ha hay la las le les lo los mas me mi mis mucho muy nada ni no nos nuestra nuestro o otra otro para pero poco
por porque que quien se sea ser si sin sobre su sus tal tambien tan te ti tiene tu tus un una uno unos unas y ya yo
dime sabes cuentame hablame dame busca buscame quiero saber puedes decirme oye miller senor favor por favor
significa queda hace hacen""".split())
_PREGUNTA = re.compile(
    r"^(?:miller )?(?:oye |dime |sabes |me puedes decir |puedes decirme |quiero saber |busca(?:me)? |investiga |"
    r"cuentame (?:de |sobre |acerca de )?|hablame (?:de |sobre |acerca de )?|que sabes (?:de |sobre )?|"
    r"que recuerdas (?:de |sobre )?|te acuerdas (?:de |que )?|recuerdas (?:que |de )?|recuerda (?:que )?)?"
    r"(?:que (?:es|son|significa|era|fue)|quien (?:es|era|fue|son)|quienes son|donde (?:esta|queda|estan)|"
    r"cuando (?:es|fue|nacio|murio)|como (?:funciona|se hace|es)|por que|cual es|cuales son|cuanto (?:mide|pesa|cuesta))?\s*")
_ARTICULO = re.compile(r"^(?:el|la|los|las|un|una|unos|unas|mi|mis|su|sus|del|de|al)\s+")

# «háblame más de eso», «qué más», «cuéntame más», «sigue»…
_MAS = re.compile(r"(?:y )?(?:que mas|cuentame mas|hablame mas|dime mas|algo mas|y luego que|y despues que|"
                  r"(?:cuentame|hablame|dime) (?:algo )?mas (?:de|sobre|acerca de) (?:eso|esto|ello|el tema|lo mismo)|"
                  r"que mas (?:sabes|me puedes decir|hay) (?:de|sobre) (?:eso|esto|ello)|amplia(?:lo)?|explica(?:me)? mas)"
                  r"(?: por favor)?")
_RECUERDO_ESO = re.compile(r"(?:y )?(?:de eso|sobre eso|de esto) que (?:recuerdas|sabes|tienes)|que recuerdas (?:de|sobre) (?:eso|esto|ello)|"
                           r"te acuerdas de (?:eso|esto)|recuerdas (?:eso|esto)|que sabes (?:de|sobre) (?:eso|esto)")
_OTRO = re.compile(r"(?:otro|otra|otro mas|otra mas|uno mas|una mas|cuentame otro|cuentame otra|dime otro|dime otra|echame otro|"
                   r"otro chiste|venga otro|y otro|y otra)(?: por favor)?")


def plano(texto):
    """Minúsculas, sin tildes ni signos y con los espacios juntos (la copia única está en utilidades/texto.py)."""
    return limpio(texto)


def tema_de_frase(frase, maximo=5):
    """«miller qué es un agujero negro» → «agujero negro». Sin palabras con significado, None."""
    t = plano(frase)
    t = re.sub(r"^miller\s+", "", t)
    t = _PREGUNTA.sub("", t, count=1)
    while _ARTICULO.match(t):
        t = _ARTICULO.sub("", t, count=1)
    palabras = [p for p in t.split() if p not in _VACIAS and len(p) > 1 and not p.isdigit()]
    if not palabras:
        return None
    return " ".join(palabras[:maximo])


class HiloConversacion:
    def __init__(self, vigencia=VIGENCIA_S):
        self.vigencia = float(vigencia)
        self.temas = []            # [{"tema", "origen", "momento", "veces"}] — el último es el actual
        self.al_repetirse = None   # callable(tema): lo llama la tercera vez que sale un tema (para recordarlo)

    # ------------------------------------------------------------ anotar
    def anotar(self, tema, origen="", ahora=None):
        tema = re.sub(r"\s+", " ", str(tema or "")).strip(" .,;:¿?¡!")[:60]
        if not tema:
            return None
        ahora = time.monotonic() if ahora is None else ahora
        self._caducar(ahora)
        clave = plano(tema)
        for t in self.temas:
            suya = plano(t["tema"])
            corto, largo = sorted((suya, clave), key=len)
            # El mismo tema dicho más largo («queen» y «banda favorita queen»). Dos temas distintos con las mismas
            # letras («shakira» y «karol g») no: antes se comparaba uno consigo mismo y se fundían.
            if suya == clave or (len(corto) >= 4 and corto != largo and re.search(rf"\b{re.escape(corto)}\b", largo)):
                self.temas.remove(t)                       # «queen» y «banda favorita queen» son el mismo tema
                if len(tema) < len(t["tema"]):
                    t["tema"] = tema
                t.update(momento=ahora, veces=t["veces"] + 1, origen=origen or t["origen"])
                self.temas.append(t)
                if t["veces"] == REPETIDO and callable(self.al_repetirse):
                    try:
                        self.al_repetirse(t["tema"])
                    except Exception as error:
                        print(f"[TEMAS] {error}")
                return t
        nuevo = {"tema": tema, "origen": origen, "momento": ahora, "veces": 1}
        self.temas = (self.temas + [nuevo])[-MAX_TEMAS:]
        return nuevo

    def anotar_turno(self, intencion, frase, entidad=None, tema_memoria=None, ahora=None):
        """El tema de un turno ya respondido. Devuelve el tema anotado o None."""
        if not intencion or intencion in SIN_TEMA:
            return None
        if intencion in TEMA_DE:
            tema = entidad if intencion in ("ME_GUSTA_CANCION", "NO_ME_GUSTA_CANCION") and entidad else TEMA_DE[intencion]
        elif intencion in CON_TEMA_PROPIO:
            tema = entidad or (tema_memoria if intencion == "BUSCAR_MEMORIA" else None)
            if not tema and intencion == "AMPLIAR_CONSULTA":
                actual = self.actual(ahora)
                tema = actual["tema"] if actual else None
            if not tema:
                tema = tema_de_frase(frase)
        else:
            tema = entidad
        r = self.anotar(tema, intencion, ahora)
        return r["tema"] if r else None

    # ------------------------------------------------------------ consultar
    def _caducar(self, ahora):
        self.temas = [t for t in self.temas if ahora - t["momento"] <= self.vigencia]

    def actual(self, ahora=None):
        ahora = time.monotonic() if ahora is None else ahora
        self._caducar(ahora)
        return self.temas[-1] if self.temas else None

    def recientes(self, cuantos=3, ahora=None):
        ahora = time.monotonic() if ahora is None else ahora
        self._caducar(ahora)
        return [t["tema"] for t in reversed(self.temas)][:cuantos]

    def describir(self, ahora=None):
        temas = self.recientes(3, ahora)
        if not temas:
            return "Aún no hemos hablado de nada en concreto, señor."
        if len(temas) == 1:
            return f"Hablábamos de {temas[0]}, señor."
        antes = " y ".join(temas[1:])
        return f"Hablábamos de {temas[0]}, señor. Antes, de {antes}."

    # ------------------------------------------------------------ seguimiento
    def resolver(self, frase, ahora=None):
        """La frase completa a la que se refiere «eso», o None si no es una frase de seguimiento."""
        t = re.sub(r"^miller\s+", "", plano(frase))
        if not t or len(t.split()) > 9:
            return None
        actual = self.actual(ahora)
        if actual is None:
            return None
        ahora = time.monotonic() if ahora is None else ahora
        tema, origen = actual["tema"], actual["origen"]
        if _OTRO.fullmatch(t) and origen in ("CHISTE", "RISA", "RECHAZO_BROMA") and ahora - actual["momento"] <= 180:
            return "cuentame otro chiste"
        if _RECUERDO_ESO.fullmatch(t):
            return f"que recuerdas de {tema}"
        if _MAS.fullmatch(t):
            if origen in ("PREGUNTA_INTERNET", "AMPLIAR_CONSULTA"):
                return "amplia la ultima consulta"
            if origen in ("CHISTE", "RISA", "RECHAZO_BROMA"):
                return "cuentame otro chiste"
            return f"que recuerdas de {tema}"
        return None
