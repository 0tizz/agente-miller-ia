"""MILLER · test.probar_alarma_cadencia: dos cosas que no necesitan pantalla ni altavoz.
1) Cadencia (utilidades/cadencia.py): un clic actúa y los siguientes, dentro de la espera, se ignoran; cada clave es
   independiente; pasada la espera vuelve a actuar.
2) Alarma (utilidades/alarmas.py): un compás con ritmo; dura ALARMA_DURACION_S o más, suena al menos con ALARMA_VOLUMEN_MINIMO y nunca más bajo
   que el volumen de MILLER, y es lo bastante fuerte. Se usa un pygame falso que registra el búfer y el volumen."""
import sys
import time
import types
from array import array
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import configuracion  # noqa: E402
from utilidades import alarmas  # noqa: E402
from utilidades.cadencia import Cadencia  # noqa: E402

fallos = 0


def comprobar(nombre, condicion, detalle=""):
    global fallos
    fallos += not condicion
    print(f"  {'OK   ' if condicion else 'FALLO'} {nombre} {'' if condicion else detalle}")


print("1. Cadencia: un gesto no se repite en cadena")
c = Cadencia()
comprobar("la primera vez actúa", c.permitir("tarjeta", 0.2) is True)
comprobar("un clic seguido se ignora", c.permitir("tarjeta", 0.2) is False)
comprobar("y otro más también", c.permitir("tarjeta", 0.2) is False)
comprobar("otra clave tiene su propia espera", c.permitir("pausa", 0.2) is True)
time.sleep(0.25)
comprobar("pasada la espera vuelve a actuar", c.permitir("tarjeta", 0.2) is True)
c.reiniciar("tarjeta")
comprobar("reiniciar una clave la abre", c.permitir("tarjeta", 5) is True)
c.reiniciar()
comprobar("reiniciar todas las abre", c.permitir("pausa", 5) is True)
c0 = Cadencia()
comprobar("espera 0 no bloquea", c0.permitir("x", 0) and c0.permitir("x", 0))
comprobar("la configuración trae la espera de tarjeta", configuracion.CLIC_ESPERA_TARJETA_S > 0)
comprobar("la configuración trae la espera del panel", configuracion.CLIC_ESPERA_PANEL_S > 0)


class _Canal:
    def get_busy(self):
        return False


class _Sonido:
    ultimo = None

    def __init__(self, buffer):
        self.buffer = buffer
        self.volumen = None
        _Sonido.ultimo = self

    def set_volume(self, v):
        self.volumen = v

    def play(self):
        return _Canal()


def pygame_falso():
    mod = types.ModuleType("pygame")
    mixer = types.SimpleNamespace(get_init=lambda: (44100, -16, 2), init=lambda: None, Sound=_Sonido)
    mod.mixer = mixer
    return mod


sys.modules["pygame"] = pygame_falso()
configuracion.ALARMA_DURACION_S = 8.0
configuracion.ALARMA_VOLUMEN_MINIMO = 0.7

print("2. Alarma: dura lo configurado, con volumen y fuerza suficientes")
alarmas.sonar_tono(0.2)
sonido = _Sonido.ultimo
duracion = len(sonido.buffer) / (44100 * 2 * 2)          # 16 bits, 2 canales
comprobar("dura 8 s o más", duracion >= 8.0, f"{duracion:.2f} s")
comprobar("no se pasa más de un ciclo de lo necesario", duracion < 8.0 + alarmas.PERIODO_ALARMA_S,
          f"{duracion:.2f} s")
comprobar("con volumen bajo suena al menos al mínimo", abs(sonido.volumen - 0.7) < 1e-9, str(sonido.volumen))

alarmas.sonar_tono(0.9)
comprobar("con volumen alto suena al volumen de MILLER", abs(_Sonido.ultimo.volumen - 0.9) < 1e-9,
          str(_Sonido.ultimo.volumen))
alarmas.sonar_tono(3.0)
comprobar("nunca pasa de 1", _Sonido.ultimo.volumen == 1.0, str(_Sonido.ultimo.volumen))

muestras = array("h")
muestras.frombytes(_Sonido.ultimo.buffer)
pico = max(abs(v) for v in muestras)
comprobar("el pitido es fuerte (pico >= 25000 de 32767)", pico >= 25000, str(pico))
ciclo = alarmas._ciclo_alarma(44100, 2)
comprobar("un compás dura lo que dice PERIODO_ALARMA_S", len(ciclo) == int(44100 * alarmas.PERIODO_ALARMA_S) * 2 * 2,
          str(len(ciclo)))
cola = array("h", ciclo)[-int(44100 * 0.3) * 2:]
comprobar("los últimos 0,3 s del compás son silencio (el respiro del ritmo)", all(v == 0 for v in cola))
mono = array("h", ciclo)[::2]
golpes, sonando = 0, False
for i in range(0, len(mono), 220):                       # ventanas de 5 ms: ¿cuántas notas separadas hay?
    fuerte = max(abs(v) for v in mono[i:i + 220]) > 3000
    golpes += fuerte and not sonando
    sonando = fuerte
comprobar("el compás tiene ritmo: varias notas separadas", golpes >= 5, str(golpes))

print("3. Alarma: sin audio no revienta")
sys.modules["pygame"] = types.ModuleType("pygame")          # sin mixer
try:
    alarmas.sonar_tono(0.5)
    comprobar("sin audio no lanza error", True)
except Exception as error:                                    # pragma: no cover
    comprobar("sin audio no lanza error", False, repr(error))

print("RESULTADO:", "OK" if fallos == 0 else f"{fallos} FALLO(S)")
sys.exit(1 if fallos else 0)
