"""MILLER · test.probar_elegir_carpeta: el selector de carpeta dentro de la ventana. Los atajos llevan a su carpeta, el
ELEGIR acepta la carpeta que se ve de un clic, una ruta escrita
se acepta si existe y, si no, avisa sin cerrar. Sin tocar ningún dato real: todo en una carpeta temporal."""
import sys
import tempfile
import tkinter as tk
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from interfaz.tema import Dialogo, TEMA  # noqa: E402

fallos = 0


def comprobar(nombre, cumple, detalle=""):
    global fallos
    fallos += not cumple
    print(f"  {'OK   ' if cumple else 'FALLO'} {nombre}" + (f"  ({detalle})" if detalle and not cumple else ""))


def botones(raiz, texto):
    """Todos los botones (o etiquetas) de la caja con ese texto."""
    encontrados, pila = [], [raiz]
    while pila:
        w = pila.pop()
        pila.extend(w.winfo_children())
        try:
            if w.cget("text") == texto:
                encontrados.append(w)
        except tk.TclError:
            pass
    return encontrados


def todos(w):
    for hijo in w.winfo_children():
        yield hijo
        yield from todos(hijo)


def textos(raiz):
    salida, pila = [], [raiz]
    while pila:
        w = pila.pop()
        pila.extend(w.winfo_children())
        try:
            salida.append(str(w.cget("text")))
        except tk.TclError:
            pass
    return salida


root = tk.Tk()
root.geometry("800x700")
pagina = tk.Frame(root)
pagina.pack(fill="both", expand=True)
dlg = Dialogo(pagina, TEMA, ("DejaVu Sans Mono", 10))

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    (base / "Música").mkdir()
    (base / "Música" / "uno.mp3").write_bytes(b"x")
    (base / "Música" / "dos.flac").write_bytes(b"x")
    (base / "Música" / "nota.txt").write_bytes(b"x")
    (base / "Música" / "Disco").mkdir()
    (base / "Otra").mkdir()
    lugares = [("Música", str(base / "Música")), ("Otra", str(base / "Otra"))]

    elegidas = []
    print("1. Abrir: muestra la carpeta inicial y sus subcarpetas")
    dlg.elegir_carpeta("Subir", lambda ruta: elegidas.append(ruta) or None, inicio=base / "Música", lugares=lugares)
    root.update()
    comprobar("la lista muestra la subcarpeta Disco", any(
        isinstance(w, tk.Listbox) and "Disco" in w.get(0, "end") for w in todos(dlg.marco)))
    comprobar("el campo muestra la ruta de la carpeta que se ve", dlg.entrada.get() == str(base / "Música"))

    print("2. Un atajo lleva a su carpeta")
    boton_otra = botones(dlg.marco, "Otra")
    comprobar("el atajo Otra existe", bool(boton_otra))
    boton_otra[0].invoke()
    root.update()
    comprobar("la ruta cambia a Otra", dlg.entrada.get() == str(base / "Otra"), dlg.entrada.get())

    print("3. ELEGIR acepta la carpeta que se ve, de un clic")
    boton_elegir = botones(dlg.marco, "ELEGIR ESTA CARPETA")[0]
    boton_elegir.invoke()
    root.update()
    comprobar("acepta Otra", elegidas == [str(base / "Otra")], str(elegidas))
    comprobar("la caja se cierra al aceptar", not dlg.abierto())

    print("4. Una ruta escrita que existe se acepta; una que no, avisa y no cierra")
    dlg.elegir_carpeta("Subir", lambda ruta: elegidas.append(ruta) or None, inicio=base, lugares=lugares,
)
    root.update()
    dlg.entrada.delete(0, "end")
    dlg.entrada.insert(0, str(base / "Música" / "Disco"))
    dlg.aceptar()
    root.update()
    comprobar("la ruta escrita se acepta", elegidas[-1] == str(base / "Música" / "Disco"), str(elegidas[-1:]))
    dlg.elegir_carpeta("Subir", lambda ruta: elegidas.append(ruta) or None, inicio=base, lugares=lugares,
)
    root.update()
    dlg.entrada.delete(0, "end")
    dlg.entrada.insert(0, str(base / "NoExiste"))
    dlg.aceptar()
    root.update()
    comprobar("una ruta que no existe avisa", any("no existe" in t for t in textos(dlg.marco)))
    comprobar("y la caja sigue abierta", dlg.abierto())
    dlg.cerrar()

print("RESULTADO:", "OK" if fallos == 0 else f"{fallos} FALLO(S)")
root.destroy()
sys.exit(1 if fallos else 0)
