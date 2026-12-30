"""MILLER · test.probar_subir_musica: el botón SUBIR MÚSICA de la biblioteca. Se marcan uno o varios archivos dentro de la
ventana (no carpetas enteras), se confirma y pasan por el agente asistente (audio/ingreso.py): comprueba, convierte los .m4a
y pone el nombre. Un nombre repetido no pisa al existente. Trabaja en una carpeta temporal: no toca audios ni datos reales.
Necesita pantalla (en Linux, xvfb-run). Las comprobaciones de conversión necesitan FFmpeg; sin él se omiten y se avisa."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
BASE = Path(tempfile.mkdtemp(prefix="miller_subir_")).resolve()
os.environ["MILLER_DIR_SEGURIDAD"] = str(BASE / "seg")
import tkinter as tk  # noqa: E402

from interfaz import tema  # noqa: E402
from interfaz.entorno import ExploradorArchivos  # noqa: E402
from utilidades.formatos import CANCIONES  # noqa: E402

FFMPEG = shutil.which("ffmpeg")
fallos = 0


def comprobar(nombre, condicion, detalle=""):
    global fallos
    fallos += not condicion
    print(f"  {'OK   ' if condicion else 'FALLO'} {nombre} {'' if condicion else detalle}")


def todos(w):
    for hijo in w.winfo_children():
        yield hijo
        yield from todos(hijo)


def esperar(root, e, segundos=60):
    fin = time.time() + segundos
    while time.time() < fin:
        root.update()
        e._tick_tareas()
        if e._tarea is None:
            return True
        time.sleep(0.02)
    return False


def generar(ruta, codec_args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", *codec_args,
                    str(ruta)], check=True)


(BASE / "audios").mkdir()                     # la biblioteca es esta carpeta (la sección «Biblioteca musical» es una vista)
root = tk.Tk()
pagina = tk.Frame(root)
pagina.pack(fill="both", expand=True)
avisos = []
e = ExploradorArchivos(pagina, BASE, tema.TEMA, ("TkFixedFont", 9), informar=avisos.append)
root.update()

biblioteca = BASE / "audios"
origen = BASE / "mi_musica"
origen.mkdir()
(origen / "album").mkdir()
if FFMPEG:
    generar(origen / "Queen - Bohemian Rhapsody (Official Video).mp3", ["-c:a", "libmp3lame", "-q:a", "4"])
    generar(origen / "tema raro [HD] en vivo.m4a", ["-c:a", "aac", "-b:a", "128k"])
    generar(origen / "Onda.wav", [])
else:
    for nombre in ("Queen - Bohemian Rhapsody (Official Video).mp3", "tema raro [HD] en vivo.m4a", "Onda.wav"):
        (origen / nombre).write_bytes(b"x" * 64)
(origen / "notas.txt").write_text("no es música")

print("1. La biblioteca existe y el botón está creado")
comprobar("la carpeta audios existe", biblioteca.is_dir(), str(biblioteca))
comprobar("el botón SUBIR MÚSICA está creado", hasattr(e, "boton_subir"))

print("2. El selector de archivos muestra carpetas y solo canciones")
e.dialogo.elegir_archivos("Subir", lambda rutas: None, extensiones=CANCIONES, inicio=origen)
lista = next(w for w in todos(e.dialogo.marco) if isinstance(w, tk.Listbox))
filas = list(lista.get(0, "end"))
comprobar("muestra la subcarpeta", "album/" in filas, str(filas))
comprobar("no muestra el .txt", "notas.txt" not in filas, str(filas))
comprobar("muestra las canciones", "Onda.wav" in filas and "Queen - Bohemian Rhapsody (Official Video).mp3" in filas, str(filas))
e.dialogo.cerrar()

print("3. Se marcan varios archivos y SUBIR MARCADOS los entrega todos")
recibidos = []
e.dialogo.elegir_archivos("Subir", lambda rutas: recibidos.extend(rutas) or None, extensiones=CANCIONES, inicio=origen)
lista = next(w for w in todos(e.dialogo.marco) if isinstance(w, tk.Listbox))
filas = list(lista.get(0, "end"))
for i, nombre in enumerate(filas):
    if nombre in ("Onda.wav", "tema raro [HD] en vivo.m4a"):
        lista.selection_set(i)
lista.event_generate("<<ListboxSelect>>")
root.update()
marcar = next(w for w in todos(e.dialogo.marco) if isinstance(w, tk.Button) and w.cget("text") == "SUBIR MARCADOS")
marcar.invoke()
comprobar("entrega exactamente los dos marcados", sorted(Path(r).name for r in recibidos) ==
          ["Onda.wav", "tema raro [HD] en vivo.m4a"], str(recibidos))

print("4. Sin marcas no se puede subir")
e.dialogo.elegir_archivos("Subir", lambda rutas: recibidos.append("x") or None, extensiones=CANCIONES, inicio=origen)
vacio = next(w for w in todos(e.dialogo.marco) if isinstance(w, tk.Button) and w.cget("text") == "SUBIR MARCADOS")
vacio.invoke()
comprobar("avisa de que falta marcar", any("Marque al menos" in t for t in [w.cget("text") for w in todos(e.dialogo.marco)
                                                                             if isinstance(w, tk.Label)]))
e.dialogo.cerrar()

print("5. Confirmar: el agente trabaja y la biblioteca recibe lo que corresponde")
antes = len(list(biblioteca.iterdir()))
e._archivos_para_subir([str(origen / "Onda.wav")] + ([str(origen / "tema raro [HD] en vivo.m4a")]))
comprobar("abre la confirmación con el número", e.dialogo.abierto() and any(
    "2 archivos" in w.cget("text") for w in todos(e.dialogo.marco) if isinstance(w, tk.Label)))
subir = next(w for w in todos(e.dialogo.marco) if isinstance(w, tk.Button) and w.cget("text") == "SUBIR")
subir.invoke()
comprobar("el agente termina", esperar(root, e))
nombres = sorted(p.name for p in biblioteca.iterdir())
comprobar("entra la onda como Onda.wav", "Onda.wav" in nombres, str(nombres))
if FFMPEG:
    comprobar(".m4a convertido a mp3 con nombre estándar", "Tema raro - En vivo.mp3" in nombres, str(nombres))
    comprobar("no queda ningún .m4a en la biblioteca", not any(n.endswith(".m4a") for n in nombres), str(nombres))
else:
    print("  OMITIDO conversión del .m4a: no hay FFmpeg en esta máquina")
comprobar("el original no se toca en el origen", (origen / "Onda.wav").is_file())
comprobar("la biblioteca crece", len(nombres) > antes, str(nombres))
comprobar("MILLER informa del resultado", any("Afirmativo" in a or "Negativo" in a for a in avisos[-2:]), str(avisos[-2:]))
comprobar("cierra la confirmación al terminar", not e.dialogo.abierto())

print("6. Una canción que ya está no pisa la existente ni se guarda como copia")
(biblioteca / "Onda.wav").write_bytes(b"z")
e._archivos_para_subir([str(origen / "Onda.wav")])
next(w for w in todos(e.dialogo.marco) if isinstance(w, tk.Button) and w.cget("text") == "SUBIR").invoke()
esperar(root, e)
comprobar("el existente sigue igual", (biblioteca / "Onda.wav").read_bytes() == b"z")
comprobar("no se guarda ninguna «copia»", not any("copia" in p.name for p in biblioteca.iterdir()),
          str(sorted(p.name for p in biblioteca.iterdir())))

print("7. Cancelar no copia nada")
e._archivos_para_subir([str(origen / "Onda.wav")])
antes_n = len(list(biblioteca.iterdir()))
next(w for w in todos(e.dialogo.marco) if isinstance(w, tk.Button) and w.cget("text") == "CANCELAR").invoke()
comprobar("cancelar no añade nada", len(list(biblioteca.iterdir())) == antes_n)

root.destroy()
print("RESULTADO:", "OK" if fallos == 0 else f"{fallos} FALLO(S)")
sys.exit(1 if fallos else 0)
