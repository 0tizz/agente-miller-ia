"""MILLER · ¿Va a saltar esta canción? Predicción antes de que suene.

Un modelo pequeño (regresión logística que aprende en línea) estima la probabilidad de que usted salte una canción si
suena AHORA. Mira la hora y el día, si viene saltando varias seguidas, lo que dura, cómo le va a ese artista y a esa
canción (en general y en esta franja del día), si le gusta, si es nueva y si ya sonó hace poco.

Aprende de cada final de canción con lo que había CUANDO EMPEZÓ a sonar (no con lo que se supo después):
terminada = no la saltó · al principio = sí · a medias = casi sí · casi al final = casi no · cansancio = poco (de eso se
encarga el descanso). Empieza con pesos sensatos, así que acierta algo desde el primer día y mejora con su uso.

Solo calcula; el reproductor decide qué hacer con el número (elegir, armar listas, explicar).
"""
import math

VERSION = 1
ENTRADAS = ("sesgo", "hora_sen", "hora_cos", "fin_de_semana", "racha", "duracion", "artista", "cancion",
            "cancion_franja", "artista_franja", "conocida", "gusto", "reciente", "nueva")
# Lo que se sabe antes de aprender nada: la canción y el artista que más salta, se saltan; la racha empuja a saltar;
# lo que le gusta se salta menos.
PESOS_INICIALES = {"sesgo": -.45, "racha": .9, "duracion": .25, "artista": .8, "cancion": 1.5, "cancion_franja": 1.1,
                   "artista_franja": .5, "gusto": -1.3, "reciente": .5, "nueva": .2}
# Cómo acabó la canción → (probabilidad de salto que debió dar, cuánto enseña)
# (Parar la música no es saltar la canción: no enseña nada.)
OBJETIVOS = {"terminada": (0.0, 1.0), "salto_tardio": (.2, .5), "salto": (1.0, .7), "salto_temprano": (1.0, 1.0),
             "salto_cansancio": (.6, .3)}
SALTOS = {"salto", "salto_temprano", "salto_cansancio"}       # lo que cuenta como saltada en las franjas
TASA, L2, TOPE = .06, .002, 6.0
# Por qué cree que la saltará (o no): lo que más empujó en cada sentido.
RAZON_SALTO = {"racha": "viene saltando varias seguidas", "cancion": "suele saltarla",
               "cancion_franja": "a esta hora suele saltarla", "artista": "suele saltar a ese artista",
               "artista_franja": "a esta hora suele saltar a ese artista", "reciente": "sonó hace poco",
               "duracion": "es larga", "nueva": "casi no la conoce"}
RAZON_QUEDARSE = {"cancion": "suele oírla entera", "cancion_franja": "a esta hora suele oírla entera",
                  "artista": "le va bien ese artista", "artista_franja": "a esta hora le va bien ese artista",
                  "gusto": "la marcó con «me gusta»", "duracion": "es corta", "conocida": "la conoce bien"}


def nuevo():
    return {"version": VERSION, "pesos": [PESOS_INICIALES.get(n, 0.0) for n in ENTRADAS], "pasos": 0}


def valido(m):
    try:
        return (isinstance(m, dict) and len(m["pesos"]) == len(ENTRADAS)
                and all(isinstance(w, (int, float)) and math.isfinite(w) for w in m["pesos"]))
    except (KeyError, TypeError):
        return False


def _sigmoide(v):
    v = max(-30.0, min(30.0, float(v)))
    return 1.0 / (1.0 + math.exp(-v))


def tasa(saltos, enteras, previa=.4, fuerza=2.0):
    """-1 a 1: cuánto más (o menos) se salta de lo normal, sin fiarse de dos o tres escuchas (suavizado)."""
    saltos, enteras = max(0.0, float(saltos or 0)), max(0.0, float(enteras or 0))
    p = (saltos + previa * fuerza) / (saltos + enteras + fuerza)
    return max(-1.0, min(1.0, (p - previa) * 2.5))


def franja(hora):
    """madrugada, mañana, tarde o noche (para contar saltos por momento del día)."""
    hora = int(hora) % 24
    return "madrugada" if hora < 6 else "mañana" if hora < 12 else "tarde" if hora < 19 else "noche"


def anotar_franja(ficha, momento, tipo):
    """Cuenta en la ficha (de una canción o de un artista) si en esa franja la saltó o la oyó entera."""
    if tipo not in OBJETIVOS:
        return
    franjas = ficha.setdefault("franjas", {})
    cuenta = franjas.get(momento)
    cuenta = cuenta if isinstance(cuenta, list) and len(cuenta) == 2 else [0, 0]
    if tipo in SALTOS:
        cuenta[0] += 1
    elif tipo in ("terminada", "salto_tardio"):
        cuenta[1] += 1
    franjas[momento] = cuenta


def tasa_franja(ficha, momento):
    cuenta = (ficha.get("franjas") or {}).get(momento) if isinstance(ficha, dict) else None
    if not isinstance(cuenta, list) or len(cuenta) != 2:
        return 0.0
    return tasa(cuenta[0], cuenta[1])


def vector(**v):
    """El vector de entrada, en el orden de ENTRADAS (lo que falte vale 0)."""
    v["sesgo"] = 1.0
    return [max(-1.0, min(1.0, float(v.get(n, 0.0) or 0.0))) for n in ENTRADAS]


def probabilidad(m, x):
    return _sigmoide(sum(w * xi for w, xi in zip(m["pesos"], x)))


def aprender(m, x, tipo):
    """Un paso de aprendizaje con cómo acabó la canción. Devuelve False si ese final no enseña nada."""
    if tipo not in OBJETIVOS or not valido(m):
        return False
    objetivo, fuerza = OBJETIVOS[tipo]
    error = (objetivo - probabilidad(m, x)) * fuerza
    m["pesos"] = [max(-TOPE, min(TOPE, w + TASA * (error * xi - (L2 * w if i else 0))))
                  for i, (w, xi) in enumerate(zip(m["pesos"], x))]
    m["pasos"] = int(m.get("pasos", 0)) + 1
    return True


def razones(m, x, saltara):
    """Las (como mucho) dos cosas que más empujan hacia saltarla (saltara=True) o hacia oírla entera."""
    aportes = sorted(((w * xi, n) for w, xi, n in zip(m["pesos"], x, ENTRADAS) if n != "sesgo"),
                     reverse=saltara)
    tabla = RAZON_SALTO if saltara else RAZON_QUEDARSE
    elegidas = []
    for aporte, n in aportes:
        if (aporte > .15 if saltara else aporte < -.15) and n in tabla and tabla[n] not in elegidas:
            elegidas.append(tabla[n])
        if len(elegidas) == 2:
            break
    return elegidas
