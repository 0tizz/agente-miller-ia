"""MILLER · «descarga …» escrito en el Chat usa los espacios de DESCARGAR MÚSICA.

  1. La URL llega con sus mayúsculas (el código del vídeo distingue mayúsculas) aunque la frase se normalice.
  2. Entra en el PRIMER espacio libre de la vista; la siguiente, en el siguiente; con los tres ocupados, a la cola.
  3. La respuesta no repite la URL: «Procediendo con la descarga de la URL, señor.»; un nombre largo se resume.
  4. «¿Cómo va la descarga?» y «cancela la descarga» miran esos mismos espacios.
Sin red: el descargador es de mentira."""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from utilidades import cuota, gestor_descargas as gd  # noqa: E402

fallos = []


def comprobar(nombre, cond, detalle=""):
    print(("  OK    " if cond else "  FALLO ") + nombre + ("" if cond else f"  [{detalle}]"))
    if not cond:
        fallos.append(nombre)


class DescargadorFalso:
    def __init__(self):
        self._cancelacion = threading.Event()

    def descargar(self, consulta, progreso):
        self._cancelacion.clear()                 # como el de verdad: cada descarga empieza sin cancelar
        progreso({"porcentaje": 30.0, "mensaje": "Descargando", "titulo": ""})
        self._cancelacion.wait(10)
        return {"exito": False, "codigo_error": "CANCELADA", "mensaje": "Cancelada", "titulo": ""}

    def cancelar(self):
        self._cancelacion.set()
        return "Cancelando."


gd.DescargadorMusica = DescargadorFalso
cuota.puede_crecer = lambda *a, **k: (True, "")
gd._compartido = None

from cerebro import comandos as mod  # noqa: E402

if mod.descargador_musica is None:
    mod.descargador_musica = object()            # sin yt-dlp en este equipo: basta con que «exista»


class ReproductorFalso:
    def actualizar_lista(self):
        pass


c = mod.Comandos.__new__(mod.Comandos)
c.internet, c.reproductor = None, ReproductorFalso()

print("1. La URL conserva sus mayúsculas")
original = "descarga https://www.youtube.com/watch?v=oC-GflRB0y4&list=RDoC-GflRB0y4&start_radio=1"
normalizado = original.lower()
recuperado = c.con_url_original(normalizado, original)
comprobar("la URL vuelve tal como se escribió", recuperado == original, recuperado)
comprobar("sin URL, la frase no cambia", c.con_url_original("descarga despacito", "Descarga Despacito") == "descarga despacito")

print("2-3. Primer espacio libre y respuesta corta")
r1 = c.descargar_cancion(recuperado)
comprobar("responde sin repetir la URL", r1 == "Procediendo con la descarga de la URL, señor.", r1)
gestor = gd.compartido()
time.sleep(0.2)
foto = gestor.estado()
comprobar("la URL entra en el espacio 1, exacta", foto["espacios"][0]["consulta"] ==
          "https://www.youtube.com/watch?v=oC-GflRB0y4&list=RDoC-GflRB0y4&start_radio=1", foto["espacios"][0])
comprobar("el espacio 1 está descargando", foto["espacios"][0]["estado"] == "descargando", foto["espacios"][0]["estado"])
r2 = c.descargar_cancion("descarga la cancion de bad bunny titi me pregunto en vivo version extendida remasterizada")
comprobar("un nombre largo se resume", r2.startswith("Procediendo con la descarga de «") and "…" in r2
          and "remasterizada" not in r2, r2)
r3 = c.descargar_cancion("descarga despacito")
comprobar("un nombre corto se dice entero", r3 == "Procediendo con la descarga de «despacito», señor.", r3)
time.sleep(0.2)
foto = gestor.estado()
comprobar("cada una en el siguiente espacio libre", [e["estado"] for e in foto["espacios"]] == ["descargando"] * 3,
          [e["estado"] for e in foto["espacios"]])
r4 = c.descargar_cancion("descarga gasolina")
comprobar("con los tres ocupados, queda en cola", "Queda en cola, posición 1." in r4, r4)
comprobar("es la misma cola que ve la vista", gestor.estado()["espera"] == ["gasolina"], gestor.estado()["espera"])

print("4. Estado y cancelar")
e = c.estado_descarga()
comprobar("«cómo va» habla de los espacios", e.startswith("Descarga en curso:") and "30 %" in e and "1 en cola" in e, e)
x = c.cancelar_descarga()
comprobar("«cancela» para las que descargan", x == "3 descargas canceladas.", x)
time.sleep(0.5)
estados = [e["estado"] for e in gestor.estado()["espacios"]]
comprobar("la cola pasa al primer espacio que se libera", "descargando" in estados, estados)
c.cancelar_descarga()
time.sleep(0.3)

print("5. Se respeta lo que tiene cada espacio")
for e in gestor.espacios:
    e.descargador.cancelar()
time.sleep(0.4)
with gestor._bloqueo:
    gestor._espera.clear()
    uno, dos, tres = gestor.espacios
    uno.estado, uno.consulta = "terminada", "ya bajada"
    dos.estado, dos.consulta = "libre", ""
    tres.estado, tres.consulta = "fallida", "con error"
c.descargar_cancion("descarga la flaca")
time.sleep(0.2)
foto = gestor.estado()["espacios"]
comprobar("va al espacio VACÍO aunque antes haya uno terminado", foto[1]["consulta"] == "flaca"
          and foto[0]["consulta"] == "ya bajada", [(e["estado"], e["consulta"]) for e in foto])
comprobar("el error espera su OK: no se pisa", foto[2]["estado"] == "fallida" and foto[2]["consulta"] == "con error")
r = c.descargar_cancion("descarga amorfoda")
time.sleep(0.2)
foto = gestor.estado()["espacios"]
comprobar("sin vacíos, usa el terminado (su canción ya está en la biblioteca)", foto[0]["consulta"] == "amorfoda", r)
r = c.descargar_cancion("descarga one love")
comprobar("descargando y con error se respetan: espera en cola", "Queda en cola" in r
          and gestor.estado()["espacios"][2]["consulta"] == "con error", r)
for e in gestor.espacios:
    e.descargador.cancelar()
time.sleep(0.3)

print()
print("RESULTADO: " + ("OK" if not fallos else f"FALLO ({len(fallos)})"))
sys.exit(1 if fallos else 0)
