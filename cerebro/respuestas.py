"""MILLER · Respuestas de sí o no, dichas como se hablan.

Un solo sitio para entender lo que usted contesta cuando MILLER pregunta algo («¿Quiere que ponga música?»,
«Permiso para hablar», «¿Sigue despierto?», «Irreversible. ¿Confirma?»…):

    entender("sí, pon la música")  -> Respuesta("si", fuerte=True,  resto="pon la musica")
    entender("sisas")              -> Respuesta("si", fuerte=True,  resto="")
    entender("bueno")              -> Respuesta("si", fuerte=False, resto="")   (vale para casi todo, no para borrar)
    entender("no, sube el volumen")-> Respuesta("no", fuerte=True,  resto="sube el volumen")
    entender("no sé")              -> Respuesta(None, ...)                     (no es ni sí ni no)

«fuerte» distingue un sí claro («sí», «claro», «dale», «de una») de uno flojo («bueno», «ya», «va»): lo que no se
puede deshacer (vaciar la papelera, borrar) solo se hace con un sí claro.
"""
import re
from collections import namedtuple
from functools import lru_cache

from utilidades.texto import limpio

Respuesta = namedtuple("Respuesta", "clase fuerte resto")
NADA = Respuesta(None, False, "")

# Lo que no cambia el sentido y se dice antes o después: «eh… sí, señor», «oye, no».
_RELLENO_INICIO = re.compile(r"^(?:(?:miller|senor|oye|oiga|eh+|ah+|mm+|em+|pues|a ver|este|mira|mire)\s+)+")
_RELLENO_FIN = re.compile(r"(?:\s+(?:senor|miller|gracias|muchas gracias|por favor|porfa|pues|entonces|ya))+$")

# No son respuestas aunque empiecen por «no» o «si»: «no sé», «si quieres…», «sí y no».
_NI_SI_NI_NO = re.compile(r"^(?:no se|no lo se|no estoy seguro|no tengo idea|ni idea|si no|si y no|depende|tal vez|"
                          r"quiza|quizas|a lo mejor|puede ser|no se si|si quieres|si puedes|si se puede|que si)\b")

# Sí claro. Las frases largas van primero («claro que si» antes que «claro»).
SI_FUERTE = (
    "claro que si", "pues claro", "por supuesto", "desde luego", "como no", "por que no", "no hay problema",
    "no hay lio", "con gusto", "de acuerdo", "estoy de acuerdo", "asi es", "eso es", "de una", "hagale pues",
    "hagale", "hagalo", "hazlo", "dale pues", "dale", "dele", "si si", "sisas", "sizas", "sisa", "simon", "sip",
    "si senor", "si", "sii", "siii", "claro", "obvio", "obviamente", "adelante", "afirmativo", "confirmo",
    "confirmado", "confirma", "confirmar", "procede", "proceda", "correcto", "exacto", "exactamente", "okey",
    "okay", "ok", "limpia", "borralo", "borrala", "hazle",
)
# Sí flojo: vale para poner música o hablar, no para algo que no se puede deshacer.
SI_FLOJO = (
    "me parece bien", "me parece", "esta bien", "por favor", "porfa", "perfecto", "listo", "vale", "venga", "sale",
    "bueno", "bien", "eso", "aja", "aha", "aham", "ya", "va",
)
NO = (
    "mejor luego", "mejor despues", "mejor mas tarde", "mejor en otro momento", "luego me cuentas",
    "despues me cuentas", "de ninguna manera", "para nada", "ni modo", "ni loco", "mejor no", "no gracias", "no senor", "ahora no",
    "ahorita no", "ahora mismo no", "por ahora no", "no por ahora", "todavia no", "aun no", "ya no", "no quiero",
    "no hace falta", "no es necesario", "no te preocupes", "no se preocupe", "asi esta bien", "dejalo asi",
    "dejelo asi", "deja asi", "dejalo", "dejelo", "olvidalo", "olvidelo", "olvida eso", "cancelalo", "cancela",
    "cancelar", "en otro momento", "mas tarde", "despues", "luego", "tampoco", "nunca", "jamas", "negativo",
    "nop", "nope", "nel", "nones", "nada", "detente", "espera", "espere", "no",
)


def _patron(frases):
    return "|".join(re.escape(f) for f in sorted(frases, key=len, reverse=True))


# Una sola lista, de la frase más larga a la más corta: así «no hay problema» (sí) gana a «no».
_CLASE = {**{f: ("si", False) for f in SI_FLOJO}, **{f: ("si", True) for f in SI_FUERTE}, **{f: ("no", True) for f in NO}}
_INICIO = re.compile(rf"^(?P<frase>{_patron(_CLASE)})(?=\s|$)(?P<resto>.*)$")
_UNION = re.compile(r"^(?:y|e|pero|entonces|mejor|osea|o sea|que)\s+")


@lru_cache(maxsize=512)
def _entender(t):
    t = _RELLENO_INICIO.sub("", t).strip()
    if not t or _NI_SI_NI_NO.match(t):
        return NADA
    m = _INICIO.match(t)
    if not m:
        return NADA
    resto = _RELLENO_FIN.sub("", " " + m.group("resto").strip()).strip()
    resto = _RELLENO_INICIO.sub("", resto).strip()
    resto = _UNION.sub("", resto).strip()
    resto = "" if resto in ("senor", "gracias", "por favor") else resto
    clase, fuerte = _CLASE[m.group("frase")]
    return Respuesta(clase, fuerte, resto)


def entender(texto):
    """Respuesta(clase, fuerte, resto): clase es "si", "no" o None (no contesta ni sí ni no)."""
    return _entender(limpio(str(texto or "").lower()))


def es_si(texto, fuerte=False):
    r = entender(texto)
    return r.clase == "si" and (r.fuerte or not fuerte)


def es_no(texto):
    return entender(texto).clase == "no"
