"""MILLER · test.probar_descargas: la descarga de música (tres espacios, cola, cancelar, fallos que se quedan con OK o
REINTENTAR una sola vez) y la vista que vive en ENTORNO. Sin red: la descarga es falsa.
Trabaja en una carpeta temporal; nunca descarga ni escribe en audios reales."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))
TEMPORAL = Path(tempfile.mkdtemp(prefix="miller_descargas_"))
os.environ["MILLER_DIR_SEGURIDAD"] = str(TEMPORAL / "seguridad")
from utilidades import cuota  # noqa: E402
from utilidades import gestor_descargas as gd  # noqa: E402

fallos = 0


def comprobar(nombre, condicion, detalle=""):
    global fallos
    if condicion:
        print(f"  OK    {nombre}")
    else:
        fallos += 1
        print(f"  FALLO {nombre} {detalle}")


class Falsa:
    """Una descarga de mentira: espera a que la liberen o la cancelen. Cada espacio tiene la suya."""

    def __init__(self):
        self._cancelacion = threading.Event()
        self.liberar = threading.Event()
        self.resultado = {"exito": True, "mensaje": "Lista.", "titulo": "Canción", "codigo_error": None}

    def descargar(self, consulta, progreso):
        self._cancelacion.clear()               # como el descargador real: cada descarga nueva empieza sin cancelar
        self.liberar.clear()                    # cada descarga nueva espera su propia orden de terminar
        progreso({"porcentaje": 40, "mensaje": "Bajando…", "titulo": consulta})
        while not self.liberar.wait(0.01):
            if self._cancelacion.is_set():
                return {"exito": False, "mensaje": "Descarga cancelada.", "titulo": "", "codigo_error": "CANCELADA"}
        return dict(self.resultado)

    def cancelar(self):
        self._cancelacion.set()
        return "Cancelando la descarga, señor."


FALLO_DE_PRUEBA = {"exito": False, "mensaje": "Sin conexión con el servidor.", "titulo": "", "codigo_error": "ERROR_DESCARGA"}
OK_DE_PRUEBA = {"exito": True, "mensaje": "Lista.", "titulo": "Canción", "codigo_error": None}

gd.DescargadorMusica = Falsa
puede_crecer_real = cuota.puede_crecer
cuota.puede_crecer = lambda seccion, bytes_nuevos: (True, "")


def cuota_llena():
    cuota.puede_crecer = lambda seccion, bytes_nuevos: (False, "Negativo, señor. La cuota archivos está llena.")


def cuota_libre():
    cuota.puede_crecer = lambda seccion, bytes_nuevos: (True, "")


def esperar(condicion, segundos=5.0):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if condicion():
            return True
        time.sleep(0.01)
    return condicion()


eventos = []
gestor = gd.GestorDescargas(informar=None, evento=lambda tipo, detalle="": eventos.append((tipo, detalle)))


def falsa(numero):
    return gestor.espacios[numero - 1].descargador


def espacio(numero):
    return gestor.estado()["espacios"][numero - 1]


print("1. Tres espacios a la vez; el cuarto espera en cola")
for numero, consulta in enumerate(["alfa", "beta", "gamma"], 1):
    ok, mensaje = gestor.enviar(consulta)
    comprobar(f"«{consulta}» se acepta en el espacio {numero}", ok and f"espacio {numero}" in mensaje, mensaje)
comprobar("los tres espacios descargan", all(e["estado"] == "descargando" for e in gestor.estado()["espacios"]))
ok, mensaje = gestor.enviar("delta")
comprobar("el cuarto se acepta y queda en cola", ok and "cola" in mensaje and gestor.estado()["espera"] == ["delta"], mensaje)

print("2. Al terminar un espacio, la cola pasa a él")
falsa(1).liberar.set()
comprobar("«delta» pasa al espacio 1", esperar(lambda: espacio(1)["consulta"] == "delta"))
comprobar("la cola queda vacía", gestor.estado()["espera"] == [])
comprobar("la descarga de «alfa» avisa a las emociones", ("descarga_ok", "alfa") in eventos, str(eventos))

print("3. Cancelar un espacio que descarga")
comprobar("cancelar responde al momento", "cancelada" in gestor.cancelar(2))
comprobar("el espacio 2 queda LIBRE y limpio al instante (sin el aviso de cancelada)",
          espacio(2)["estado"] == "libre" and espacio(2)["consulta"] == "" and espacio(2)["mensaje"] == "Libre", str(espacio(2)))
time.sleep(0.2)
comprobar("cancelar no es fallar: las emociones no reciben un fallo", ("descarga_fallo", "beta") not in eventos, str(eventos))
comprobar("cancelar un espacio libre no hace nada", "no está descargando" in gestor.cancelar(2))
ok, mensaje = gestor.enviar("epsilon")
comprobar("el espacio cancelado vuelve a aceptar canciones y la descarga sigue (no se cancela sola)",
          ok and espacio(2)["consulta"] == "epsilon" and esperar(lambda: espacio(2)["mensaje"] == "Bajando…"), mensaje)

print("4. Un fallo se queda en su espacio: OK o REINTENTAR (solo una vez)")
falsa(3).resultado = FALLO_DE_PRUEBA
falsa(3).liberar.set()
comprobar("«gamma» queda fallida con su motivo",
          esperar(lambda: espacio(3)["estado"] == "fallida" and "Sin conexión" in espacio(3)["mensaje"]))
comprobar("el fallo puede reintentarse una vez", espacio(3)["puede_reintentar"] and espacio(3)["reintentos"] == 0,
          str(espacio(3)))
ok, mensaje = gestor.enviar("theta")
comprobar("con un fallo sin limpiar, la canción nueva espera en cola y no pisa el fallo",
          ok and gestor.estado()["espera"] == ["theta"] and espacio(3)["estado"] == "fallida"
          and "Sin conexión" in espacio(3)["mensaje"], mensaje)
cuota_llena()
ok, mensaje = gestor.reintentar(3)
comprobar("con la cuota llena el reintento se rechaza y el fallo sigue", not ok and "llena" in mensaje
          and espacio(3)["estado"] == "fallida" and espacio(3)["reintentos"] == 0, mensaje)
cuota_libre()
ok, mensaje = gestor.reintentar(3)
comprobar("REINTENTAR vuelve a bajar «gamma» y cuenta el reintento",
          ok and espacio(3)["estado"] == "descargando" and espacio(3)["consulta"] == "gamma" and espacio(3)["reintentos"] == 1,
          mensaje)
comprobar("el reintento empieza de verdad", esperar(lambda: espacio(3)["mensaje"] == "Bajando…"))
falsa(3).liberar.set()
comprobar("el segundo fallo queda fallida y ya no admite reintento",
          esperar(lambda: espacio(3)["estado"] == "fallida") and not espacio(3)["puede_reintentar"])
ok, mensaje = gestor.reintentar(3)
comprobar("un segundo REINTENTAR se rechaza", not ok and "Ya se reintentó" in mensaje, mensaje)
comprobar("cada fallo avisa a las emociones", eventos.count(("descarga_fallo", "gamma")) == 2, str(eventos))
ok, mensaje = gestor.limpiar(2)
comprobar("OK no limpia un espacio que no tiene fallo", not ok)
falsa(3).resultado = OK_DE_PRUEBA
ok, mensaje = gestor.limpiar(3)
comprobar("OK deja el espacio limpio y «theta» de la cola pasa a él",
          ok and gestor.estado()["espera"] == [] and espacio(3)["consulta"] == "theta" and espacio(3)["reintentos"] == 0,
          mensaje)

print("5. Lo vacío y la cuota llena")
ok, _ = gestor.enviar("   ")
comprobar("una petición vacía no se acepta", not ok)
cuota_llena()
ok, mensaje = gestor.enviar("zeta")
comprobar("con la cuota llena se rechaza y lo dice", not ok and "llena" in mensaje, mensaje)
comprobar("la cuota llena avisa a las emociones", ("cuota_llena", "") in eventos, str(eventos))
cuota_libre()

print("6. Vista en ENTORNO: el campo, los fallos con OK y REINTENTAR")
try:
    import tkinter as tk
    raiz = tk.Tk()
    raiz.withdraw()
except Exception as error:                                   # sin pantalla no se puede probar la vista
    print(f"  (omitido: no hay pantalla para Tk: {error})")
    raiz = None
if raiz is not None:
    from interfaz.musica import VistaDescarga  # noqa: E402
    from interfaz import tema  # noqa: E402
    zona = tk.Frame(raiz)
    vista = VistaDescarga(zona, gestor, tema.TEMA, ("TkDefaultFont", 10))
    vista.entrada.insert(0, "eta")
    cuota_llena()
    vista._enviar()
    comprobar("rechazada: el campo conserva lo escrito", vista.entrada.get() == "eta")
    cuota_libre()
    vista._enviar()
    comprobar("aceptada: el campo se vacía", vista.entrada.get() == "")
    comprobar("con los tres espacios ocupados, «eta» queda en cola", gestor.estado()["espera"] == ["eta"])

    falsa(1).resultado = FALLO_DE_PRUEBA
    falsa(1).liberar.set()
    comprobar("un fallo en el espacio 1 queda a la vista", esperar(lambda: espacio(1)["estado"] == "fallida"))
    comprobar("la cola no pisa ese fallo", gestor.estado()["espera"] == ["eta"] and espacio(1)["consulta"] == "delta")
    vista._repintar(gestor.estado())
    ranura = vista.espacios[0]
    comprobar("el fallo muestra OK y REINTENTAR", ranura["acciones_visible"] and ranura["reintentar_visible"])
    comprobar("un espacio sin fallo no muestra botones de fallo", not vista.espacios[1]["acciones_visible"])
    vista._reintentar(1)
    comprobar("REINTENTAR de la vista vuelve a descargar", espacio(1)["estado"] == "descargando")
    esperar(lambda: espacio(1)["mensaje"] == "Bajando…")
    falsa(1).liberar.set()
    esperar(lambda: espacio(1)["estado"] == "fallida")
    vista._repintar(gestor.estado())
    comprobar("tras el segundo fallo solo queda OK", ranura["acciones_visible"] and not ranura["reintentar_visible"])
    vista._limpiar(1)
    comprobar("OK limpia el espacio y «eta» pasa a él", espacio(1)["consulta"] == "eta" and gestor.estado()["espera"] == [])
    esperar(lambda: espacio(1)["mensaje"] == "Bajando…")
    vista._repintar(gestor.estado())
    comprobar("el espacio limpio ya no muestra botones de fallo", not ranura["acciones_visible"])
    vista._ajustar_ancho(480)    # cambiar el ancho de la zona no debe fallar
    zona.destroy()
    raiz.destroy()

print("7. Limpieza: se sueltan todas las descargas de prueba")
for numero in (1, 2, 3):
    falsa(numero).liberar.set()
comprobar("no queda nada en marcha", esperar(lambda: not gestor.en_marcha()))
cuota.puede_crecer = puede_crecer_real

print()
print("Todas las comprobaciones de las descargas pasaron." if not fallos else f"{fallos} comprobación(es) fallaron.")
raise SystemExit(1 if fallos else 0)
