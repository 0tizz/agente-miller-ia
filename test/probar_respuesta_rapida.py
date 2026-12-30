"""MILLER · Prueba de rapidez de la respuesta: que MILLER no haga esperar.

- Las órdenes de música responden sin esperar el fundido de entrada (va en segundo plano).
- Al hablar, la música baja MIENTRAS se sintetiza la voz y vuelve a subir en segundo plano: MILLER vuelve a escuchar
  en cuanto termina de hablar (así una respuesta rápida suya, «sí», no se pierde).
"""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import time
import types

try:
    import pygame  # noqa: F401
except ImportError:
    class _M:
        def __getattr__(self, n):
            return lambda *a, **k: None
    pygame = types.ModuleType("pygame"); pygame.mixer = _M(); pygame.mixer.music = _M(); pygame.init = lambda *a, **k: None
    _sys.modules["pygame"] = pygame

from audio.atenuador import AtenuadorVoz
from audio.fade_controller import FadeController
from audio.reproductor import Reproductor
from voz.hablador import Hablador

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


SINTESIS, HABLA = 0.4, 0.6


class Musica:
    """Un reproductor sonando, con el controlador de fundidos real."""
    def __init__(self):
        self.volumen_real = 0.8
        self.volumen, self.reproduciendo, self.pausado, self.cerrado, self.inicializado = 0.8, True, False, False, True
        self.fade_controller = FadeController(lambda: self.volumen_real, self._poner)

    def _poner(self, v):
        self.volumen_real = v


class VozFalsa:
    def sintetizar(self, texto):
        time.sleep(SINTESIS)
        return b"voz"

    def reproducir(self, datos, volumen=1.0):
        time.sleep(HABLA)
        return True


print("1. Hablar con música sonando")
musica = Musica()
h = Hablador.__new__(Hablador)
h.neural, h.disponible, h.atenuador = VozFalsa(), True, AtenuadorVoz(musica)
h.volumen_actual = lambda: 1.0
t = time.perf_counter()
h.hablar("Suena una canción, señor.")
dura = time.perf_counter() - t
comprobar(dura < SINTESIS + HABLA + 0.2,
          f"responde y vuelve a escuchar en {dura:.2f} s (síntesis {SINTESIS} + habla {HABLA}; antes +0,3 bajada +1 s subida)")
comprobar(musica.volumen_real < 0.8, f"al acabar de hablar la música aún está subiendo ({musica.volumen_real:.2f})")
time.sleep(1.3)
comprobar(abs(musica.volumen_real - 0.8) < 0.01, f"y vuelve a su volumen sola ({musica.volumen_real:.2f})")

print("2. La música baja mientras se sintetiza la voz")
musica = Musica()
h.atenuador = AtenuadorVoz(musica)
visto = {}
original = VozFalsa.sintetizar


def sintetizar_y_mirar(self, texto):
    r = original(self, texto)
    visto["al_terminar_sintesis"] = musica.volumen_real
    return r


VozFalsa.sintetizar = sintetizar_y_mirar
h.hablar("Hola.")
VozFalsa.sintetizar = original
comprobar(visto.get("al_terminar_sintesis", 1) < 0.4, f"ya estaba baja al terminar de sintetizar ({visto.get('al_terminar_sintesis'):.2f})")

print("3. Órdenes de música sin esperar el fundido de entrada")
comprobar(Reproductor.DURACION_FADE_OUT_ORDEN <= 0.5, "el fundido de salida de una orden es corto (≤ 0,5 s)")
r = Reproductor.__new__(Reproductor)
r.fade_controller = FadeController(lambda: 0.0, lambda v: None)
t = time.perf_counter()
r._fundido_volumen(0.8, 2.0)
comprobar(time.perf_counter() - t < 0.1, "el fundido de entrada de 2 s no hace esperar")
fuente = (RAIZ / "audio" / "reproductor.py").read_text(encoding="utf-8")
comprobar("fade_controller.fade_in(" not in fuente, "ningún fundido de entrada bloquea al reproductor")

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
