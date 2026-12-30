"""MILLER · Escribir en español: la ñ, las tildes y ¿ ¡ en las cajas de texto (Chat, Buscar, diálogos).

En Linux, con IBus o Fcitx, Tk a veces recibe la tecla de la ñ sin la letra y no escribe nada («mañana» → «maana»).
Comprueba que interfaz/tema.py lo arregla: la ñ, las tildes con tecla muerta (´ + a = á), los signos, en Entry y en
Text, y que las demás teclas siguen igual. Necesita pantalla: correrla bajo xvfb-run."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tkinter as tk
import types

from interfaz import tema  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


print("1. Antes de abrir la ventana")
tema.preparar_teclado()
comprobar("Tk usa el método de entrada propio de X (la ñ y las tildes funcionan)",
          os.environ.get("XMODIFIERS") == "@im=none" or not _sys.platform.startswith("linux"))
TECLA_N = None
try:                                     # una tecla de verdad que escribe ñ (como en un teclado español)
    from Xlib import XK, display as _display
    _d = _display.Display()
    _d.change_keyboard_mapping(94, [(XK.string_to_keysym("ntilde"), XK.string_to_keysym("Ntilde"))])
    _d.sync()
    TECLA_N = True
except Exception:
    pass
raiz = tk.Tk()
tema.activar_teclado(raiz)
caja = tk.Entry(raiz)
texto = tk.Text(raiz, height=2)
caja.pack()
texto.pack()
caja.focus_force()
raiz.update()
comprobar("las cajas de texto llevan la etiqueta del teclado", "MillerTeclado" in caja.bindtags()
          and "MillerTeclado" in texto.bindtags())


def teclear(widget, *simbolos):
    widget.focus_force()
    for s in simbolos:
        widget.event_generate("<KeyPress>", keysym=s)
        raiz.update()


def sin_letra(widget, simbolo, letra=""):
    """La tecla tal como llega cuando el método de entrada falla: con su nombre pero sin la letra."""
    return tema.tecla_espanol(types.SimpleNamespace(widget=widget, keysym=simbolo, char=letra))


print("2. La ñ")
if TECLA_N:
    teclear(caja, "m", "a", "ntilde", "a", "n", "a")
    comprobar("con una tecla ñ de verdad, «mañana» se escribe entera", caja.get() == "mañana", repr(caja.get()))
else:
    print("  (sin python-xlib: no se puede simular una tecla ñ de verdad en esta pantalla)")
caja.delete(0, "end")
caja.insert(0, "ma")
caja.icursor("end")
comprobar("si la tecla llega sin letra, la caja escribe la ñ ella misma", sin_letra(caja, "ntilde") == "break"
          and caja.get() == "mañ", repr(caja.get()))
sin_letra(caja, "Ntilde")
comprobar("y la Ñ mayúscula", caja.get() == "mañÑ", repr(caja.get()))

print("3. Tildes y signos")
caja.delete(0, "end")
for simbolo in ("questiondown", "aacute", "eacute", "iacute", "oacute", "uacute", "udiaeresis", "exclamdown"):
    sin_letra(caja, simbolo)
comprobar("¿ á é í ó ú ü ¡", caja.get() == "¿áéíóúü¡", repr(caja.get()))
caja.delete(0, "end")
comprobar("tecla muerta ´ y luego a: á", sin_letra(caja, "dead_acute") == "break" and sin_letra(caja, "a", "a") == "break"
          and caja.get() == "á", repr(caja.get()))
sin_letra(caja, "dead_tilde")
sin_letra(caja, "n", "n")
comprobar("tecla muerta ~ y luego n: ñ", caja.get() == "áñ", repr(caja.get()))
sin_letra(caja, "dead_acute")
comprobar("una tecla muerta y luego algo que no combina: sigue escribiendo normal", sin_letra(caja, "x", "x") is None)

print("4. Lo demás no cambia")
comprobar("una letra normal la escribe Tk (la caja no se mete)", sin_letra(caja, "b", "b") is None)
caja.delete(0, "end")
caja.insert(0, "nino")
caja.selection_range(1, 2)
sin_letra(caja, "ntilde")
comprobar("con texto seleccionado, la ñ lo sustituye", caja.get() == "nñno", repr(caja.get()))

print("5. También en las cajas de varias líneas")
texto.focus_force()
sin_letra(texto, "ntilde")
sin_letra(texto, "dead_acute")
sin_letra(texto, "o", "o")
comprobar("ñ y ó en un Text", texto.get("1.0", "end-1c") == "ñó", repr(texto.get("1.0", "end-1c")))
raiz.destroy()

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
_sys.exit(1 if fallos else 0)
