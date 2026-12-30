"""MILLER · Prueba de las descargas cuando se corta internet y al cancelar.

· Cancelar deja el espacio LIBRE y limpio al momento (también mientras espera a internet).
· Un corte de internet no es un fallo: el espacio espera «sin conexión» y sigue solo al volver la red.
· Si internet no vuelve en el tiempo máximo, entonces sí queda fallida (con REINTENTAR).
· Un corte de red se reconoce por el texto del error de yt-dlp.
Sin internet de verdad: el descargador y la red son de mentira."""
import sys
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from utilidades import cuota  # noqa: E402
from utilidades import gestor_descargas as gd  # noqa: E402
from utilidades.descargar_musica import DescargadorMusica as Real  # noqa: E402

fallos = []


def comprobar(nombre, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + nombre + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(nombre)


def esperar(condicion, segundos=4.0):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if condicion():
            return True
        time.sleep(0.02)
    return condicion()


SIN_RED = {"exito": False, "mensaje": "Falló la conexión con la fuente.", "titulo": "", "codigo_error": "SIN_RED"}
OK = {"exito": True, "mensaje": "Lista.", "titulo": "Canción", "codigo_error": None}


class Guion:
    """Descargador de mentira: devuelve los resultados de su guion, uno por llamada; el último se repite.
    «esperar» hace que una descarga se quede bajando hasta que la liberen o la cancelen."""

    def __init__(self):
        self._cancelacion = threading.Event()
        self._descarga_activa = False
        self.guion = [OK]
        self.llamadas = 0
        self.esperar = False
        self.liberar = threading.Event()

    def descargar(self, consulta, progreso):
        self._cancelacion.clear()
        self._descarga_activa = True
        try:
            self.llamadas += 1
            progreso({"porcentaje": 30 * self.llamadas, "mensaje": "Bajando…", "titulo": consulta})
            if self.esperar:
                while not self.liberar.wait(0.01):
                    if self._cancelacion.is_set():
                        return {"exito": False, "mensaje": "Descarga cancelada.", "titulo": "", "codigo_error": "CANCELADA"}
            return dict(self.guion[min(self.llamadas - 1, len(self.guion) - 1)])
        finally:
            self._descarga_activa = False

    def cancelar(self):
        self._cancelacion.set()
        return "Cancelación solicitada."


gd.DescargadorMusica = Guion
cuota.puede_crecer = lambda seccion, bytes_nuevos: (True, "")
red = {"hay": False}
avisos, eventos, terminadas = [], [], []


def nuevo_gestor(espera_red_s=3.0):
    g = gd.GestorDescargas(informar=avisos.append, evento=lambda t, d="": eventos.append((t, d)),
                           hay_red=lambda: red["hay"], espera_red_s=espera_red_s, sondeo_s=0.05)
    g.suscribir(lambda consulta, resultado: terminadas.append((consulta, resultado.get("exito"))))
    return g


def espacio(g, n):
    return g.estado()["espacios"][n - 1]


print("1. Se corta internet: espera y sigue sola al volver")
g = nuevo_gestor()
g.espacios[0].descargador.guion = [SIN_RED, OK]
red["hay"] = False
g.enviar("alfa")
comprobar("el espacio pasa a «sin conexión · esperando», no a fallida",
          esperar(lambda: espacio(g, 1)["estado"] == "esperando_red"), str(espacio(g, 1)))
comprobar("avisa que se cortó internet y que seguirá (no dice que falló)",
          any("Se cortó internet" in a for a in avisos) and not any("No pude descargar" in a for a in avisos), str(avisos))
comprobar("mientras espera, no avisa a las emociones de un fallo ni a la iniciativa", not eventos and not terminadas,
          f"{eventos} {terminadas}")
comprobar("en_marcha sigue siendo verdad (MILLER no la da por acabada)", g.en_marcha())
red["hay"] = True
comprobar("vuelve internet → sigue y termina bien", esperar(lambda: espacio(g, 1)["estado"] == "terminada"), str(espacio(g, 1)))
comprobar("avisa que volvió internet", any("Volvió internet" in a for a in avisos), str(avisos))
comprobar("se descargó en el mismo espacio (dos intentos del descargador)", g.espacios[0].descargador.llamadas == 2)
comprobar("solo cuenta como descarga buena", eventos == [("descarga_ok", "alfa")], str(eventos))

print("2. Internet no vuelve: tras el tiempo máximo, sí falla (con REINTENTAR)")
avisos.clear(); eventos.clear(); terminadas.clear()
g = nuevo_gestor(espera_red_s=0.4)
g.espacios[0].descargador.guion = [SIN_RED]
red["hay"] = False
g.enviar("beta")
comprobar("queda fallida al agotar la espera", esperar(lambda: espacio(g, 1)["estado"] == "fallida"), str(espacio(g, 1)))
comprobar("el motivo dice que no volvió internet", "No volvió internet" in espacio(g, 1)["mensaje"], espacio(g, 1)["mensaje"])
comprobar("puede reintentarse", espacio(g, 1)["puede_reintentar"])

print("3. CANCELAR deja el espacio libre al momento")
avisos.clear(); eventos.clear(); terminadas.clear()
g = nuevo_gestor()
g.espacios[0].descargador.esperar = True
red["hay"] = True
g.enviar("gamma")
comprobar("descargando", esperar(lambda: espacio(g, 1)["estado"] == "descargando"))
r = g.cancelar(1)
comprobar("CANCELAR responde «cancelada»", "cancelada" in r, r)
foto = espacio(g, 1)
comprobar("el espacio queda LIBRE, sin título ni mensaje de cancelada",
          foto["estado"] == "libre" and foto["consulta"] == "" and foto["titulo"] == "" and foto["mensaje"] == "Libre", str(foto))
time.sleep(0.2)
comprobar("y sigue libre cuando el hilo termina de cerrarse", espacio(g, 1)["estado"] == "libre", str(espacio(g, 1)))
comprobar("cancelar no cuenta como fallo", ("descarga_fallo", "gamma") not in eventos and not terminadas, f"{eventos} {terminadas}")
ok, mensaje = g.enviar("delta")
comprobar("el espacio libre recibe otra canción enseguida", ok and espacio(g, 1)["consulta"] == "delta", mensaje)
g.espacios[0].descargador.liberar.set()
comprobar("y esa termina bien", esperar(lambda: espacio(g, 1)["estado"] == "terminada"), str(espacio(g, 1)))

print("4. CANCELAR mientras espera a internet")
avisos.clear()
g = nuevo_gestor(espera_red_s=30)
g.espacios[0].descargador.guion = [SIN_RED, OK]
red["hay"] = False
g.enviar("epsilon")
comprobar("esperando internet", esperar(lambda: espacio(g, 1)["estado"] == "esperando_red"))
comprobar("se puede cancelar", "cancelada" in g.cancelar(1))
comprobar("el espacio queda libre", espacio(g, 1)["estado"] == "libre")
red["hay"] = True
time.sleep(0.3)
comprobar("al volver internet NO se reanuda una descarga cancelada",
          espacio(g, 1)["estado"] == "libre" and g.espacios[0].descargador.llamadas == 1, str(espacio(g, 1)))

print("5. Cancelar con canciones en cola: la siguiente ocupa el espacio")
g = nuevo_gestor()
for e in g.espacios:
    e.descargador.esperar = True
for nombre in ("uno", "dos", "tres", "cuatro"):
    g.enviar(nombre)
comprobar("«cuatro» espera en cola", g.estado()["espera"] == ["cuatro"])
g.cancelar(2)
comprobar("al cancelar, «cuatro» pasa al espacio 2", esperar(lambda: espacio(g, 2)["consulta"] == "cuatro"), str(espacio(g, 2)))
for e in g.espacios:
    e.descargador.liberar.set()

print("6. Reconocer un corte de internet en el error de yt-dlp")
for texto in ("ERROR: Unable to download webpage: <urlopen error [Errno -3] Temporary failure in name resolution>",
              "ERROR: [download] Got error: Read timed out.", "Connection reset by peer",
              "HTTPSConnectionPool(host='rr3.googlevideo.com'): Max retries exceeded",
              "[WinError 10054] Se ha forzado la interrupción de una conexión existente", "getaddrinfo failed"):
    comprobar(f"red: «{texto[:50]}…»", Real.es_error_de_red(Exception(texto)))
for texto in ("ERROR: Video unavailable", "No space left on device", "HTTP Error 404: Not Found", "Descarga cancelada."):
    comprobar(f"no es red: «{texto}»", not Real.es_error_de_red(Exception(texto)))

print()
print("RESULTADO: " + ("OK" if not fallos else f"FALLO ({len(fallos)}): {fallos}"))
sys.exit(1 if fallos else 0)
