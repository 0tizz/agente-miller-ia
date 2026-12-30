"""MILLER · Prueba del permiso para hablar: si nadie contesta, no se queda pidiendo permiso sin fin."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
import time
import types

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_perm_"))
from cerebro.iniciativa import ALTA, MEDIA, Iniciativa  # noqa: E402

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


def nueva():
    cerebro = types.SimpleNamespace(descanso=None, comandos=None, emociones=None, necesidades=None)
    i = Iniciativa(cerebro, ruta_estado=_Path(tempfile.mkdtemp()) / "iniciativa.json", intervalo_minimo=900,
                   intervalo_urgente=60, silencio_previo=0, espera_autorizacion=0.2, max_peticiones_hora=4)
    i._ultima_actividad -= 100
    return i


def adelantar(i, segundos):
    """Como si hubiera pasado ese tiempo (sin esperar de verdad)."""
    i._ultima_peticion -= segundos
    i._pausa_hasta -= segundos
    i._peticiones = [t - segundos for t in i._peticiones]


print("1. Lo normal: si nadie contesta, no insiste sin fin, y nunca se salta el permiso")
i = nueva()
i.agregar("conexiones", "encontré 3 conexiones nuevas entre sus recuerdos.", MEDIA, False)
i._ultima_peticion -= 2000
comprobar(i.debe_pedir_permiso(), "pide la palabra")
i.pedir_permiso()
time.sleep(0.3)
comprobar(i.tomar_caducada() is True, "sin respuesta, la petición caduca (la cara deja de pedir permiso)")
comprobar(i.tomar_caducada() is False, "y lo avisa una sola vez")
adelantar(i, 120)
comprobar(not i.debe_pedir_permiso(), "no vuelve a pedirla enseguida")
adelantar(i, 900)
comprobar(i.debe_pedir_permiso(), "pasados 15 minutos la vuelve a pedir")
for vuelta in range(4):
    i.pedir_permiso()
    time.sleep(0.3)
    i.tomar_caducada()
    adelantar(i, 3601)
comprobar(i.pendientes() and i.debe_pedir_permiso(), "aunque nadie conteste varias veces, el asunto sigue guardado y la pide como mucho cada hora")
i.pedir_permiso()
comprobar("conexiones" in i.entregar(), "solo lo dice cuando usted da permiso")

print("2. Lo urgente insiste (siempre con permiso)")
i = nueva()
i.agregar("descarga", "descarga lista: Bohemian Rhapsody.", ALTA, False)
i._ultima_peticion -= 2000
for vuelta in range(5):
    comprobar(i.debe_pedir_permiso(), f"vuelta {vuelta + 1}: pide la palabra")
    i.pedir_permiso()
    time.sleep(0.25)
    i.tomar_caducada()
    adelantar(i, 30)
    comprobar(not i.debe_pedir_permiso(), "  espera un poco antes de insistir")
    adelantar(i, 31)
comprobar(i.debe_pedir_permiso() and i.pendientes(), "un reporte urgente sigue pidiendo la palabra cada minuto hasta que usted conteste")
i.pedir_permiso()
i.posponer()
adelantar(i, 120)
comprobar(not i.debe_pedir_permiso(), "tras «ahora no», lo urgente espera 5 minutos")
adelantar(i, 200)
comprobar(i.debe_pedir_permiso(), "y luego vuelve a insistir")
i.pedir_permiso()
comprobar("Bohemian Rhapsody" in i.entregar(), "con permiso, lo dice")

print("3. «Ahora no» y otras órdenes")
i = nueva()
i.agregar("disco", "queda poco espacio en el disco.", MEDIA, False)
i._ultima_peticion -= 2000
i.pedir_permiso()
comprobar(i.interpretar("ahora no") == "deniega", "«ahora no» deniega")
i.posponer()
adelantar(i, 300)
comprobar(not i.debe_pedir_permiso(), "tras «ahora no», lo normal espera media hora")
adelantar(i, 1600)
comprobar(i.debe_pedir_permiso(), "pasada la media hora, lo vuelve a intentar")
i.pedir_permiso()
i.retirar_peticion()
comprobar(i._sin_respuesta == 0 and i.pendientes(), "si usted da otra orden, no cuenta como ignorado y el asunto sigue")
i.pedir_permiso()
comprobar("disco" in i.entregar(), "con permiso, lo dice")

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
