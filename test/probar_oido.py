"""MILLER · test.probar_oido: el filtro de ruido actúa solo cuando hace falta y una voz real no se descarta.
Todo con sonido fabricado; no usa el micrófono. Necesita numpy (si falta, avisa y sale bien)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from voz import oido  # noqa: E402

if not oido.disponible():
    print("  AVISO numpy no está instalado: esta prueba no se puede hacer.")
    sys.exit(0)
import numpy as np  # noqa: E402

R, azar, fallos = 16000, np.random.default_rng(3), 0
t = np.arange(R * 3) / R


def comprobar(nombre, condicion, detalle=""):
    global fallos
    fallos += not condicion
    print(f"  {'OK   ' if condicion else 'FALLO'} {nombre} {'' if condicion else detalle}")


print("1. Filtro de ruido")


def filtrado(fuerza):
    """Cuánto queda del ruido tras el filtro (1 = igual)."""
    f, ruido = oido.FiltroRuido(), azar.normal(0, fuerza, len(t))
    trozos = (f.procesar(ruido[i:i + 1600].astype(np.int16)) for i in range(0, len(ruido) - 1600, 1600))
    salida = np.concatenate([np.frombuffer(x, np.int16) if isinstance(x, bytes) else np.asarray(x) for x in trozos])
    return salida[-R:].std() / ruido[-R:].std()


comprobar("con ruido fuerte lo baja a la mitad o menos", filtrado(500) < 0.55, f"{filtrado(500):.2f}")
comprobar("en una habitación callada no toca nada", filtrado(20) > 0.95, f"{filtrado(20):.2f}")

print("2. Una voz real no se descarta")
try:
    from voz.escuchador import Escuchador
except Exception as error:
    print(f"  AVISO falta {error}: esta parte no se puede hacer.")
else:
    e = Escuchador.__new__(Escuchador)
    palabra = lambda *c: {"result": [{"word": "x", "conf": x} for x in c]}
    comprobar("una palabra dudosa no tira la frase", e._analizar_confianza(palabra(0.9, 0.8, 0.1)))
    comprobar("un balbuceo sí", not e._analizar_confianza(palabra(0.1, 0.15)))
print("Todas las comprobaciones del oído pasaron." if not fallos else f"{fallos} FALLO(S)")
sys.exit(1 if fallos else 0)
