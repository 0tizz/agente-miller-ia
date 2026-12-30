"""MILLER · VARIANTES: cómo se dice lo mismo de otra forma.

Solo se usa cuando las reglas no reconocen la frase (Cerebro.procesar). Así nunca cambia lo que ya entiende; solo
añade lo que antes se le escapaba:
  1. Quita las muletillas («porfa», «por favor», «oye», «anda», «me puedes», «un poquito»…).
  2. Cambia las formas coloquiales por la forma que sí conoce las reglas («ponme» → «pon», «bajale» → «baja el volumen»).
  3. Reconoce frases hechas («dale play», «ya no quiero esta», «quiero escuchar algo»).

candidatos(frase) devuelve, en orden, las reescrituras posibles. Cerebro se queda con la primera que sí entiende.
EJEMPLOS_EXTRA añade frases de ejemplo al entendimiento por parecido (Entendimiento.ORDENES).
"""
import re

MULETILLAS = (
    r"por favor", r"porfa", r"porfis", r"por fa", r"anda", r"oye", r"ey", r"hey", r"dale", r"ya",
    r"me puedes", r"me podrias", r"puedes", r"podrias", r"podria", r"me haces el favor de", r"quiero que",
    r"un poquito", r"un poco", r"un momento", r"ahorita", r"ahora", r"bien", r"aca", r"ahi",
)
_RE_MULETILLAS = re.compile(r"\b(?:" + "|".join(sorted(MULETILLAS, key=len, reverse=True)) + r")\b\s*")

# (patrón, reemplazo). Se aplican en orden; todas las que casen cambian la frase.
REESCRITURAS = (
    (r"\bponme\b", "pon"), (r"\bponle\b", "pon"), (r"\bpongame\b", "pon"), (r"\bponla\b", "pon"),
    (r"\bdale play\b", "pon musica"), (r"\bpon play\b", "pon musica"), (r"\bplay\b", "pon musica"),
    (r"\bquiero escuchar (?:algo|musica|una cancion)\b", "pon musica"),
    (r"\bbajale\b", "baja el volumen"), (r"\bbajele\b", "baja el volumen"), (r"\bbaja el sonido\b", "baja el volumen"),
    (r"\bsubele\b", "sube el volumen"), (r"\bsubile\b", "sube el volumen"), (r"\bsube el sonido\b", "sube el volumen"),
    (r"\bya no quiero (?:esta|esta cancion|este tema)\b", "pasa la cancion"),
    (r"\bcambia (?:esta|este|la) (?:tema|cancion)\b", "pasa la cancion"),
    (r"\bpasa (?:a )?la siguiente\b", "siguiente cancion"), (r"\bsiguiente tema\b", "siguiente cancion"),
    (r"\bregresa la cancion\b", "vuelve a la cancion anterior"), (r"\bcancion anterior\b", "cancion anterior"),
    (r"\brepite (?:esta|este|la|el) (?:cancion|tema|audio)\b", "repetir cancion"),
    (r"\blista mis canciones\b", "que canciones tengo"), (r"\bmuestrame mis canciones\b", "que canciones tengo"),
    (r"\bpara (?:la )?musica\b", "deten la musica"), (r"\bdeten (?:la )?musica\b", "deten la musica"),
    (r"\bcalla(?:te)?\b", "silencio"), (r"\bquita el sonido\b", "silencio"),
    (r"\bque dia es hoy\b", "que dia es hoy"), (r"\bdime la hora\b", "que hora es"),
)
_REESCRITURAS = tuple((re.compile(p), r) for p, r in REESCRITURAS)


def _limpia(frase):
    return re.sub(r"\s+", " ", _RE_MULETILLAS.sub(" ", frase)).strip()


def candidatos(frase):
    """Reescrituras de la frase, sin repetir, de la más sencilla a la más cambiada. La frase original no está."""
    base = (frase or "").strip()
    if not base:
        return []
    vistos, salida = {base}, []

    def añadir(texto):
        texto = re.sub(r"\s+", " ", texto).strip()
        if texto and texto not in vistos:
            vistos.add(texto)
            salida.append(texto)

    limpia = _limpia(base)
    añadir(limpia)
    cambiada = base
    for patron, reemplazo in _REESCRITURAS:
        cambiada = patron.sub(reemplazo, cambiada)
    añadir(cambiada)
    añadir(_limpia(cambiada))
    return salida


EJEMPLOS_EXTRA = {
    "REPRODUCIR_MUSICA": ("pon musica", (
        "ponme algo de musica", "quiero escuchar algo", "dale play", "pon algo para escuchar", "ponme musica",
        "pon lo que sea", "quiero oir musica", "pon algo bonito")),
    "PAUSAR_MUSICA": ("pausa la musica", (
        "ponle pausa", "pausa un momento", "pausa porfa", "detenla un rato", "espera un momento la musica", "para un momento")),
    "REANUDAR_MUSICA": ("continua la musica", (
        "sigue la musica", "dale play otra vez", "reanuda la musica", "continua porfa", "vuelve a poner la musica")),
    "SIGUIENTE_CANCION": ("siguiente cancion", (
        "cambia la cancion", "ya no quiero esta", "pasa a la siguiente", "pon la siguiente", "otra cancion porfa",
        "cambia este tema", "siguiente tema", "saltala")),
    "ANTERIOR_CANCION": ("cancion anterior", (
        "regresa la cancion", "la de antes", "vuelve a la anterior", "pon la anterior", "la cancion de antes")),
    "SUBIR_VOLUMEN": ("sube el volumen", (
        "sube un poco el volumen", "subele", "sube el sonido", "mas fuerte", "dale mas volumen")),
    "BAJAR_VOLUMEN": ("baja el volumen", (
        "bajale un poquito", "bajele", "baja el sonido", "menos fuerte", "dale menos volumen")),
    "SILENCIAR": ("silencio", (
        "quita el sonido", "calla la musica", "callate", "que no se oiga nada", "mudo", "sin sonido")),
    "DETENER_MUSICA": ("deten la musica", (
        "para la musica", "para ya la musica", "apaga la musica", "quita la musica", "no quiero musica")),
    "HORA": ("que hora es", ("dime la hora", "que hora tenemos", "a que hora vamos", "hora exacta")),
    "FECHA": ("que dia es hoy", ("dime la fecha", "que fecha es hoy", "a que dia estamos")),
    "LISTAR_AUDIOS": ("que canciones tengo", ("lista mis canciones", "muestrame mis canciones", "que musica hay")),
    "REPETIR_AUDIO": ("repite la cancion", ("repite esta cancion", "otra vez esta", "que se repita", "repetir la cancion")),
}


def ejemplos_extra(ordenes):
    """Añade las frases de EJEMPLOS_EXTRA a las órdenes existentes (sin duplicar, sin tocar las que no conoce)."""
    for intencion, (orden, ejemplos) in EJEMPLOS_EXTRA.items():
        if intencion not in ordenes:
            continue
        base, forma, actuales = ordenes[intencion][0], ordenes[intencion][1], tuple(ordenes[intencion][2])
        nuevos = tuple(e for e in ejemplos if e not in actuales and e != base)
        ordenes[intencion] = (base, forma, actuales + nuevos)
    return ordenes
