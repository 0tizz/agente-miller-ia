"""MILLER · Prueba de comprensión: frases naturales que deben entenderse, y parecidas que no deben activar la orden."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os, tempfile
os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_comp_"))
import types
try:
    import pygame  # noqa: F401
except ImportError:
    class _M:
        def __getattr__(self, n):
            return lambda *a, **k: None
    pygame = types.ModuleType("pygame"); pygame.mixer = _M(); pygame.mixer.music = _M(); pygame.init = lambda *a, **k: None
    _sys.modules["pygame"] = pygame
from cerebro.entendimiento import Comprension

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


def intencion(texto):
    c = Comprension()
    i = c.detectar_intencion(texto)
    if i == "DESCONOCIDA":
        r = c.interpretar(texto)
        i = (r or {}).get("intencion", "DESCONOCIDA") if isinstance(r, dict) else (r or "DESCONOCIDA")
    return i


CASOS = {
    "REPRODUCIR_MUSICA": ["ponme algo", "pon algo de musica", "pon una cancion", "reproduce una cancion"],
    "ESTABLECER_VOLUMEN": ["pon el volumen", "cambia el volumen", "ajusta el volumen", "pon el volumen al 40"],
    "REPRODUCIR_CANCION": ["pon la cancion amorfoda", "reproduce believer"],
    "SUBIR_VOLUMEN": ["sube la musica", "ponlo mas alto", "que se oiga mas", "que suene mas fuerte", "que suene mas duro",
                      "aumenta un poco el sonido", "ponle mas fuerza al sonido", "subele un poco"],
    "BAJAR_VOLUMEN": ["baja la musica", "ponlo mas bajo", "que se oiga menos", "que suene mas bajito", "que suene mas suave",
                      "reduce el sonido", "disminuye el sonido", "bajale un poquito"],
    "PAUSAR_MUSICA": ["pausa", "pausa la cancion"],
    "REANUDAR_MUSICA": ["vuelve a sonar", "sigue la cancion", "sigue sonando"],
    "SIGUIENTE_CANCION": ["la proxima cancion", "salta esta cancion", "pasa a la siguiente"],
    "HORA": ["que horas son", "que horas tienes", "me dices la hora"],
}
NO_DEBEN = [  # frases parecidas que no son esas órdenes
    ("dime algo", "REPRODUCIR_MUSICA"),
    ("cuentame algo", "REPRODUCIR_MUSICA"),
    ("que suene bien la guitarra", "SUBIR_VOLUMEN"),
    ("que suene mas bajito", "SUBIR_VOLUMEN"),
    ("que se oiga menos", "SUBIR_VOLUMEN"),
    ("que horas tiene el avion de madrid", "HORA"),
]

print("1. Órdenes con frases naturales")
for esperada, frases in CASOS.items():
    for f in frases:
        obtenida = intencion(f)
        comprobar(obtenida == esperada, f"«{f}» -> {esperada} (dio {obtenida})")

print("2. Frases parecidas que no activan la orden")
for f, prohibida in NO_DEBEN:
    obtenida = intencion(f)
    comprobar(obtenida != prohibida, f"«{f}» no es {prohibida} (dio {obtenida})")

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
