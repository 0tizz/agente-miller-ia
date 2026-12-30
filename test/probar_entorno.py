"""MILLER · test.probar_entorno: ENTORNO con una biblioteca grande. Una sola ventana, el buscador no relee el disco ni
congela, las tarjetas entran poco a poco y en orden, una canción nueva aparece sola, y las preguntas van dentro.
Trabaja en una carpeta temporal; no toca audios ni datos reales. Necesita pantalla (en Linux, xvfb-run)."""
import os
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
BASE = Path(tempfile.mkdtemp(prefix="miller_entorno_")).resolve()
os.environ["MILLER_DIR_SEGURIDAD"] = str(BASE / "seg")
import tkinter as tk  # noqa: E402

from interfaz import tema  # noqa: E402
from interfaz.musica import AccionesAudio  # noqa: E402
from interfaz.entorno import ExploradorArchivos, ex  # noqa: E402
from utilidades.gestor_descargas import GestorDescargas  # noqa: E402

fallos = 0
N = 150


def comprobar(nombre, condicion, detalle=""):
    global fallos
    fallos += not condicion
    print(f"  {'OK   ' if condicion else 'FALLO'} {nombre} {'' if condicion else detalle}")


class Reproductor:
    cola, cancion_actual, reproduciendo, pausado = [], None, False, False


class Comandos:
    reproductor = Reproductor()


try:
    raiz = tk.Tk()
except tk.TclError as error:
    print(f"(omitido: no hay pantalla: {error})")
    raise SystemExit(0)
(BASE / "audios").mkdir()
(BASE / "datos").mkdir()
for i in range(N):
    (BASE / "audios" / f"Tema {i:03d}.mp3").write_bytes(b"x")
raiz.geometry("720x520")
pagina = tk.Frame(raiz)
pagina.pack(fill="both", expand=True)
paradas = []


def girar(segundos, hasta=lambda: False):
    """Deja correr la ventana y apunta cuánto tarda cada vuelta (una vuelta larga es una congelación)."""
    fin = time.monotonic() + segundos
    while time.monotonic() < fin and not hasta():
        antes = time.perf_counter()
        raiz.update()
        paradas.append(time.perf_counter() - antes)
        time.sleep(0.002)


def visibles():
    return [w for w in e.interior_tarjetas.pack_slaves()]


def ventanas():
    return [w for w in todos(raiz) if isinstance(w, tk.Toplevel)]


def todos(w):
    for hijo in w.winfo_children():
        yield hijo
        yield from todos(hijo)


def pulsar(texto):
    next(w for w in todos(e.dialogo.marco) if isinstance(w, tk.Button) and w.cget("text") == texto).invoke()


avisos = []
e = ExploradorArchivos(pagina, BASE, tema.TEMA, ("TkFixedFont", 9), audio=AccionesAudio(Comandos()),
                       informar=avisos.append, gestor_descargas=GestorDescargas())
print("1. Las tarjetas entran sin congelar")
comprobar("al abrir solo se crean las primeras", len(e._marcos) < N, str(len(e._marcos)))
girar(20, lambda: len(e._marcos) == N)
comprobar("al final están todas", len(e._marcos) == N == len(visibles()), f"{len(e._marcos)} {len(visibles())}")
comprobar("y en orden", visibles() == [m for _r, m in e._marcos]
          and [r for r, _m in e._marcos] == [str(x["ruta"]) for x in e._entradas])

print("2. Buscar no lee el disco ni crea tarjetas")
lecturas, listar = [], ex.listar
ex.listar = lambda *a: lecturas.append(1) or listar(*a)
antes = dict(e._tarjetas_cache)
for texto in ("t", "te", "tema 01", "tema 014"):
    e.buscar_var.set(texto)
girar(0.4)
comprobar("queda la que coincide", [x["nombre"] for x in e._entradas] == ["Tema 014.mp3"] and len(visibles()) == 1)
e.buscar_var.set("")
girar(0.4)
comprobar("al borrar vuelven todas, en orden", visibles() == [antes[str(x["ruta"])] for x in e._entradas] and len(visibles()) == N)
comprobar("ni una lectura del disco", not lecturas, str(len(lecturas)))
comprobar("ni una tarjeta rehecha", e._tarjetas_cache == antes)
ex.listar = listar

print("3. Una canción nueva aparece sola")
girar(1.2)
(BASE / "audios" / "Aaa nueva.mp3").write_bytes(b"x")
girar(4, lambda: any(x["nombre"] == "Aaa nueva.mp3" for x in e._entradas))
girar(0.3)
comprobar("sale la primera, sin recargar a mano", e._marcos[0][0].endswith("Aaa nueva.mp3") and len(visibles()) == N + 1)
(BASE / "audios" / "Aaa nueva.mp3").unlink()
girar(4, lambda: len(e._entradas) == N)
girar(0.3)
comprobar("y se va al borrarla", len(visibles()) == N == len(e._tarjetas_cache))

print("4. DESCARGAR MÚSICA es un panel, como BIBLIOTECA MUSICAL")
e.botones_nav["descargar"].invoke()
girar(0.3)
comprobar("ocupa el sitio de las tarjetas", e.vista_descarga.marco.winfo_viewable() and not e.vista_tarjetas.winfo_viewable())
comprobar("está dentro de la ventana de MILLER", e.vista_descarga.marco.winfo_toplevel() is raiz)
e.recargar()
girar(0.2)
comprobar("si cambia el disco, el panel sigue abierto", e.vista_descarga.marco.winfo_viewable())
e.botones_nav["biblioteca"].invoke()
girar(0.3)
comprobar("BIBLIOTECA MUSICAL vuelve a las tarjetas", e.vista_tarjetas.winfo_viewable() and not e.vista_descarga.marco.winfo_viewable())

print("5. Rueda del ratón sobre una tarjeta")
e.lienzo_tarjetas.yview_moveto(0)
raiz.update()
hija = next(w for w in todos(e._marcos[0][1]) if isinstance(w, tk.Label))
hija.event_generate("<Button-5>" if sys.platform.startswith("linux") else "<MouseWheel>",
                    **({} if sys.platform.startswith("linux") else {"delta": -120}))
raiz.update()
comprobar("mueve la lista", e.lienzo_tarjetas.yview()[0] > 0)

print("6. Las preguntas van dentro de la ventana")
e._sel_rutas = {e._marcos[0][0]}
e._renombrar()
girar(0.1)
comprobar("cambiar nombre abre el diálogo", e.dialogo.abierto() and e.dialogo.entrada.get() == "Tema 000.mp3" and e.ocupado())
e.dialogo.entrada.delete(0, "end")
e.dialogo.entrada.insert(0, "Tema 001.mp3")
pulsar("ACEPTAR")
comprobar("un nombre repetido se dice y deja corregir", e.dialogo.abierto() and "Ya existe" in e.dialogo.aviso.cget("text"))
e.dialogo.entrada.delete(0, "end")
e.dialogo.entrada.insert(0, "Zeta.mp3")
pulsar("ACEPTAR")
comprobar("con uno válido se cambia y se cierra", not e.dialogo.abierto() and (BASE / "audios" / "Zeta.mp3").exists())
girar(0.3)
e._sel_rutas = {str(BASE / "audios" / "Zeta.mp3")}
e._eliminar()
girar(0.1)
comprobar("eliminar pregunta antes", e.dialogo.abierto())
pulsar("CANCELAR")
comprobar("cancelar no borra nada", not e.dialogo.abierto() and (BASE / "audios" / "Zeta.mp3").exists() and e._tarea is None)
e._propiedades()
girar(0.1)
comprobar("propiedades se ven dentro", e.dialogo.abierto())
pulsar("OK")
elegida = []
(BASE / "otra").mkdir()
e.dialogo.elegir_carpeta("Carpeta", elegida.append, inicio=BASE)
e.dialogo.entrada.delete(0, "end")
e.dialogo.entrada.insert(0, str(BASE / "otra"))
pulsar("ELEGIR ESTA CARPETA")
comprobar("una ruta escrita y existente se elige con un clic", elegida == [str(BASE / "otra")] and not e.dialogo.abierto(), str(elegida))
comprobar("en todo el recorrido no hay ninguna otra ventana", not ventanas(), str(ventanas()))
codigo = [p for c in ("interfaz", "cerebro", "utilidades", "audio", "voz") for p in (RAIZ / c).glob("*.py")] + [RAIZ / "principal.py"]
sueltas = [p.name for p in codigo if any(x in p.read_text(encoding="utf-8")
           for x in ("Toplevel(", "import messagebox", "import simpledialog", "import filedialog"))]
comprobar("ni el código puede abrirla", not sueltas, str(sueltas))

print(f"   vuelta más larga de la ventana: {max(paradas) * 1000:.0f} ms")
raiz.destroy()
print("Todas las comprobaciones de ENTORNO pasaron." if not fallos else f"{fallos} FALLO(S)")
raise SystemExit(1 if fallos else 0)
