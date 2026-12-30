"""MILLER · test.probar_lenguaje: LENGUAJE NATURAL (frases informales, variación de respuestas)

No crea nada en disco: solo detecta intenciones con Cerebro.__new__ (sin módulos ni datos reales).
  1. Frases informales que antes no entendía ahora llegan a su intención («ponme algo de música», «dale play»…).
  2. Las frases que ya entendía siguen igual (no se toca la detección normal).
  3. Las muletillas se quitan solo cuando hace falta; una frase sin sentido sigue sin entender.
  4. Las respuestas no repiten la misma dos veces seguidas y varían en una tanda."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import random

from cerebro import variantes
from cerebro.cerebro import Cerebro
from cerebro.lenguaje import Respuestas

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK  " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


def intencion_natural(c, frase):
    """La intención como la resuelve procesar: directa, o por una de sus reescrituras."""
    intencion = c.detectar_intencion(frase)
    if intencion != "DESCONOCIDA":
        return intencion
    for variante in variantes.candidatos(frase):
        intencion = c.detectar_intencion(variante)
        if intencion != "DESCONOCIDA":
            return intencion
    return "DESCONOCIDA"


c = Cerebro.__new__(Cerebro)

print("1. Frases informales")
informales = {
    "ponme algo de musica": "REPRODUCIR_MUSICA",
    "dale play": "REPRODUCIR_MUSICA",
    "quiero escuchar algo": "REPRODUCIR_MUSICA",
    "pon la siguiente por favor": "SIGUIENTE_CANCION",
    "ya no quiero esta": "SIGUIENTE_CANCION",
    "cambia la cancion porfa": "SIGUIENTE_CANCION",
    "regresa la cancion": "ANTERIOR_CANCION",
    "repite esta cancion": "REPETIR_AUDIO",
    "sube un poco el volumen": "SUBIR_VOLUMEN",
    "bajale un poquito": "BAJAR_VOLUMEN",
    "quita el sonido": "SILENCIAR",
    "dime la hora por favor": "HORA",
    "lista mis canciones": "LISTAR_AUDIOS",
}
for frase, esperada in informales.items():
    comprobar(intencion_natural(c, frase) == esperada, f"«{frase}» -> {esperada}")

print("2. Las frases que ya entendía siguen igual")
for frase, esperada in {"siguiente cancion": "SIGUIENTE_CANCION", "que hora es": "HORA",
                        "para la musica": "DETENER_MUSICA", "silencio por favor": "SILENCIAR"}.items():
    comprobar(c.detectar_intencion(frase) == esperada, f"«{frase}» directa -> {esperada}")

print("3. Lo que no tiene sentido sigue sin entender")
for frase in ("xyz blah", "las nubes de ayer"):
    comprobar(intencion_natural(c, frase) == "DESCONOCIDA", f"«{frase}» sigue DESCONOCIDA")

print("4. Variación de respuestas")
r = Respuestas()
r.nombre = "MILLER"
r.ultima_respuesta = None
r.azar = random.Random(7)
tanda = [r.respuesta_saludo() for _ in range(24)]
comprobar(all(a != b for a, b in zip(tanda, tanda[1:])), "ninguna respuesta se repite dos veces seguidas")
comprobar(len(set(tanda)) >= 5, f"en 24 saludos salen {len(set(tanda))} formas distintas")

print("\nTODO OK" if not fallos else f"\n{len(fallos)} FALLOS: {fallos}")
_sys.exit(1 if fallos else 0)
