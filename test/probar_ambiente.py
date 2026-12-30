"""MILLER · Prueba del oído con música alta: la música de un altavoz lejano NO se toma por voz y usted sí se oye.

Con sonido fabricado (sin micrófono): música seguida con acordes y bombo, voz con sílabas y pausas, y los casos difíciles
(estribillo más fuerte, música de MILLER, habitación callada). También el umbral de «orden conocida» con música y que el
nivel rápido (numpy) da lo mismo que el cálculo de antes."""
import sys
from pathlib import Path as _P
RAIZ = _P(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))
fallos = []


def comprobar(nombre, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + nombre + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(nombre)


try:
    import numpy  # noqa: F401
except ImportError:
    print("AVISO: sin numpy no se puede probar el ambiente."); sys.exit(0)
import math
import numpy as np
from voz import ambiente as amb
F = 16000; rng = np.random.default_rng(7)
class Reloj:
    t = 0.0
    def __call__(self): return self.t
def musica(seg, nivel, golpes=True):
    t = np.arange(int(seg * F)) / F
    s = sum(np.sin(2 * np.pi * f * t) for f in (110, 220, 277, 330, 440, 660))
    if golpes:
        s = s * (1 + 0.8 * (np.mod(t, 0.5) < 0.08))          # bombo cada medio segundo
    s += 0.3 * rng.standard_normal(len(t))
    return s / np.sqrt(np.mean(s ** 2)) * nivel
def voz(seg, nivel):
    t = np.arange(int(seg * F)) / F
    portadora = sum(np.sin(2 * np.pi * f * t) for f in (180, 360, 720, 1100)) + 0.5 * rng.standard_normal(len(t))
    silabas = np.clip(np.sin(2 * np.pi * 4.5 * t), 0, None) ** 1.5    # golpes de sílaba con huecos
    pausas = (np.mod(t, 1.1) < 0.85)                                 # pausa entre palabras
    s = portadora * silabas * pausas
    return s / np.sqrt(np.mean(s ** 2) + 1e-9) * nivel
def correr(senal, a, r, inicio_frase=None):
    b = int(0.1 * F)
    for i in range(0, len(senal) - b + 1, b):
        bloque = np.clip(senal[i:i + b], -32768, 32767).astype(np.int16).tobytes()
        r.t += 0.1
        if inicio_frase is not None and abs(r.t - inicio_frase) < 0.05:
            a.empieza_frase()
        a.alimentar(amb.nivel_rms(bloque), amb.niveles_de_tramos(bloque, F))
def caso(nombre, fondo_seg, fondo, frase, propia=False):
    r = Reloj(); a = amb.Ambiente(reloj=r, musica_propia=lambda: propia)
    correr(fondo, a, r)
    a.empieza_frase(); correr(frase, a, r)
    vale, motivo = a.terminar_frase()
    print(f"{nombre:52} música={a.hay_musica()!s:5} huecos={a.huecos():.2f} vale={vale!s:5} {motivo}")
    return vale, a.hay_musica()

print("1. Música de un altavoz lejano frente a su voz")
casos = [
    ("solo música (con bombo) desde el altavoz", musica(6, 2500), musica(2, 2500), False, False),
    ("música muy alta sin bombo", musica(6, 6000, False), musica(2, 6000, False), False, False),
    ("subidón del estribillo (+40 %)", musica(6, 2500), musica(2, 3500), False, False),
    ("estrofa suave → estribillo 2,4 veces más fuerte", musica(6, 1500), musica(2, 3600), False, False),
    ("música de MILLER sonando", musica(6, 1500), musica(2, 1500), True, False),
    ("usted habla cerca, sobre la música", musica(6, 2500), musica(1.6, 2500) + voz(1.6, 7000), False, True),
    ("usted habla flojo, sobre música baja", musica(6, 900), musica(1.6, 900) + voz(1.6, 2200), False, True),
    ("habitación callada, usted habla", 30 * rng.standard_normal(6 * F), voz(1.6, 3000), False, True),
    ("usted habla un buen rato (sin música)", voz(6, 3000), voz(2, 3000), False, True),
]
for nombre, fondo, frase, propia, esperado in casos:
    r = Reloj(); a = amb.Ambiente(reloj=r, musica_propia=lambda p=propia: p)
    correr(fondo, a, r); a.empieza_frase(); correr(frase, a, r)
    vale, motivo = a.terminar_frase()
    comprobar(f"{nombre}: {'se oye' if esperado else 'se descarta'}", vale == esperado, motivo)
r = Reloj(); a = amb.Ambiente(reloj=r)
correr(voz(6, 3000), a, r)
comprobar("hablar mucho rato no se toma por música", not a.hay_musica(), f"huecos {a.huecos():.2f}")
r = Reloj(); a = amb.Ambiente(reloj=r)
correr(musica(6, 2500), a, r)
comprobar("la música alta se detecta", a.hay_musica())
correr(30 * rng.standard_normal(6 * F), a, r)
comprobar("y al apagarla, se deja de considerar", not a.hay_musica())

print("2. El oído se vuelve exigente con música")
import types  # noqa: E402
for nombre in ("pyaudio", "vosk"):
    if nombre not in sys.modules:
        try:
            __import__(nombre)
        except Exception:
            falso = types.ModuleType(nombre)
            falso.Model = falso.KaldiRecognizer = object
            falso.SetLogLevel = lambda *a, **k: None
            falso.PyAudio = object; falso.paInt16 = 8
            sys.modules[nombre] = falso
from voz.escuchador import Escuchador  # noqa: E402
e = Escuchador.__new__(Escuchador)
e.es_orden = lambda texto: texto == "pon musica"
e.ambiente = amb.Ambiente(reloj=Reloj())
e.ultima_confianza = 0.3
comprobar("sin música, una orden conocida mal oída se rescata", e._es_orden_clara("pon musica"))
e.ambiente._musica_hasta = 1e9
comprobar("con música, la misma ya no (puede ser la letra de la canción)", not e._es_orden_clara("pon musica"))
e.ultima_confianza = 0.7
comprobar("con música y bien oída, sí", e._es_orden_clara("pon musica"))
comprobar("hay_musica lo dice", e.hay_musica())

print("3. El nivel rápido da lo mismo que el de siempre")
import math as _m  # noqa: E402
from array import array  # noqa: E402
bloque = musica(0.1, 3000).clip(-32768, 32767).astype("int16").tobytes()
m = array("h"); m.frombytes(bloque)
antes = int(_m.sqrt(sum(x * x for x in m) / len(m)))
comprobar("igual (±1)", abs(amb.nivel_rms(bloque) - antes) <= 1, f"{amb.nivel_rms(bloque)} vs {antes}")

print()
print("RESULTADO: " + ("OK" if not fallos else f"FALLO ({len(fallos)}): {fallos}"))
sys.exit(1 if fallos else 0)
