"""MILLER · Prueba de la pantalla de carga y de la de cierre (interfaz/carga.py, esencia.py y principal.py)."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
import time
import types

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_pant_"))
try:
    import pygame  # noqa: F401
except ImportError:
    class _M:
        def __getattr__(self, n):
            return lambda *a, **k: None
    pygame = types.ModuleType("pygame"); pygame.mixer = _M(); pygame.mixer.music = _M(); pygame.init = lambda *a, **k: None
    _sys.modules["pygame"] = pygame

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


def hay_pantalla():
    try:
        import tkinter
        r = tkinter.Tk()
        r.destroy()
        return True
    except Exception:
        return False


print("1. Pantalla de carga, MILLER y pantalla de cierre en la misma ventana")
if not hay_pantalla():
    print("  (sin pantalla gráfica: se omite esta parte)")
else:
    from interfaz import esencia
    cerebro_falso = types.SimpleNamespace(comandos=None, emociones=None, necesidades=None)
    t0 = t = time.monotonic()
    v = esencia.crear(None, 480, False, alto_panel=300, carga=True, inicio=t0, duracion_carga=3.0)
    comprobar(v is not None and time.monotonic() - t < 3.0, f"la ventana abre ya, con la carga ({time.monotonic() - t:.2f} s)")
    time.sleep(0.3)
    comprobar(v._pantalla is not None and v.panel is None, "se ve la pantalla de carga y MILLER aún no está construido")
    v.progreso("Afinando el oído…", 0.4)
    time.sleep(0.3)
    texto = v._pantalla.lienzo.itemcget(v._pantalla._paso, "text") if v._pantalla is not None else ""
    comprobar(texto == "Afinando el oído…", f"muestra el paso que se está haciendo («{texto}»)")
    alto_carga = v.raiz.winfo_height()
    time.sleep(max(0.0, 1.4 - (time.monotonic() - t0)))
    fraccion = v._pantalla._fraccion if v._pantalla is not None else -1
    comprobar(0.35 < fraccion < 0.75, f"la barra avanza con el reloj, no con la carga ({fraccion:.2f} a los 1,4 s)")
    comprobar(v.conectar(cerebro_falso, espera=10.0), "al conectar, MILLER aparece")
    dura = time.monotonic() - t0
    comprobar(2.9 <= dura <= 3.7, f"la pantalla de carga dura 3 s aunque el cerebro llegó antes ({dura:.2f} s)")
    comprobar(v._pantalla is None and v.panel is not None, "la pantalla de carga se fue y MILLER está construido")
    comprobar(abs(v.raiz.winfo_height() - alto_carga) <= 12, f"mismo tamaño que la carga ({alto_carga} → {v.raiz.winfo_height()} px)")
    v.mostrar_cierre(time.monotonic(), 1.2)
    time.sleep(0.3)
    comprobar(v._pantalla is not None and v._pantalla.cierre, "al cerrar en orden se pone encima la pantalla de cierre")
    v.progreso("Guardando…", 0.6)
    time.sleep(0.9)
    p = v._pantalla
    comprobar(p is not None and p._fraccion <= 0.96 and not p.lleno(), "sin terminar de guardar, la barra no llega al final")
    v.progreso("Todo guardado.", 1.0)
    time.sleep(0.15)
    comprobar(p is not None and p.lleno(), "con todo guardado y su tiempo cumplido, la barra se llena")
    v.cerrar(desvanecer=True)
    time.sleep(0.35)
    try:
        alfa = float(v.raiz.attributes("-alpha"))
    except Exception:
        alfa = None
    comprobar(alfa is None or alfa < v.ALFA, f"se va desvaneciendo (transparencia {alfa})")
    v.esperar_fin(4.0)
    comprobar(not v._hilo.is_alive(), "y la ventana termina de cerrarse")

print("2. El cierre ordenado guarda todo ANTES de desvanecer la ventana")
import principal  # noqa: E402

orden = []


class VentanaFalsa:
    FUNDIDO_CIERRE = 0.1
    reloj = None

    def mostrar_cierre(self, inicio=None, duracion=None):
        VentanaFalsa.reloj = (inicio, duracion)
        orden.append("pantalla de cierre")

    def progreso(self, texto=None, fraccion=None):
        orden.append(("progreso", fraccion))

    def cerrar(self, desvanecer=False):
        orden.append(("cerrar", desvanecer))

    def esperar_fin(self, segundos=5.0):
        orden.append("esperar fin")


cerebro_cierre = types.SimpleNamespace(cerrar=lambda: orden.append("cerebro guardado"),
                                       comandos=types.SimpleNamespace(reproductor=None))
hablador = types.SimpleNamespace(detener=lambda: orden.append("voz cerrada"))
principal.INTERFAZ = VentanaFalsa()
principal.configuracion.CIERRE_MINIMO_S = 0.5
t = time.monotonic()
principal.cerrar_miller(None, hablador, None, cerebro_cierre)
dura = time.monotonic() - t
comprobar(orden[0] == "pantalla de cierre", "lo primero, la pantalla de cierre")
comprobar(orden.index("cerebro guardado") < orden.index(("cerrar", True)), "guarda el cerebro antes de cerrar la ventana")
comprobar(orden.index("voz cerrada") < orden.index(("cerrar", True)), "cierra la voz antes de cerrar la ventana")
fracciones = [x[1] for x in orden if isinstance(x, tuple) and x[0] == "progreso"]
comprobar(fracciones == sorted(fracciones) and fracciones[-1] == 1.0, f"la barra avanza hasta el final {fracciones}")
comprobar(orden[-2:] == [("cerrar", True), "esperar fin"], "y al final se desvanece la ventana")
comprobar(0.38 <= dura <= 1.5, f"dura CIERRE_MINIMO_S menos el desvanecido ({dura:.2f} s)")
comprobar(VentanaFalsa.reloj and VentanaFalsa.reloj[1] == 0.5, f"la ventana recibe su duración {VentanaFalsa.reloj}")
principal.INTERFAZ = None
orden.clear()
principal.cerrar_miller(None, hablador, None, cerebro_cierre)
comprobar("pantalla de cierre" not in orden and "cerebro guardado" in orden, "sin ventana, cierra igual de ordenado")

print("3. Lo pesado carga detrás: la pantalla de carga no espera al modelo de voz")
fuente = (RAIZ / "principal.py").read_text(encoding="utf-8")
main = fuente[fuente.find("\ndef main():"):]
i_cerebro, i_fondo = main.find("crear_cerebro("), main.find("CargaDeFondo(")
i_conectar, i_esperar, i_nombre = main.find("conectar_interfaz(cerebro"), main.find("escuchador, hablador, activador = fondo.esperar()"), main.find("aplicar_nombre(")
comprobar(-1 < i_cerebro < i_fondo < i_conectar, "primero el cerebro; el oído y la voz se lanzan detrás antes de mostrar MILLER")
comprobar(i_conectar < main.find("iniciar_musica(cerebro)") < i_esperar < i_nombre, "la música sigue sin esperar al oído; el nombre, sí")
crear_voz, precal = principal.crear_voz, principal.precalentar
principal.crear_voz = lambda cerebro, progreso=None: (time.sleep(0.6), ("oido", "voz", "activador"))[1]
principal.precalentar = lambda *a, **k: None
t = time.monotonic()
fondo = principal.CargaDeFondo(object())
comprobar(time.monotonic() - t < 0.2 and not fondo.lista(), "CargaDeFondo no bloquea")
comprobar(fondo.esperar() == ("oido", "voz", "activador") and fondo.lista(), "y esperar() da el oído, la voz y el activador")
principal.crear_voz, principal.precalentar = crear_voz, precal

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
