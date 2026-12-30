"""MILLER · test.probar_agente_barra: EL INDICADOR DEL AGENTE Y LA SUBIDA QUE LO PONE A TRABAJAR

Comprueba tres cosas, sin tocar audios/ ni datos/ reales:
  1. El supervisor sabe que está ocupado mientras pasan canciones subidas (trabajo_en_curso).
  2. Junto a la fecha solo está el icono del robot (sin rótulo): verde mientras trabaja, gris en reposo.
  3. Subir canciones enciende el agente, lo marca como ocupado mientras pasan y le pide una revisión al terminar.
Necesita pantalla: correrla bajo xvfb-run."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import shutil
import tempfile
import tkinter as tk
from pathlib import Path

from audio import ingreso
from audio.supervisor_biblioteca import ConfigSupervisor, SupervisorBiblioteca
from interfaz import entorno
from interfaz import panel as panel_mod

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


class Falso:
    def __init__(self, **atributos):
        self.__dict__.update(atributos)


base = Path(tempfile.mkdtemp(prefix="miller_barra_"))
try:
    # ---------------------------------------------------------------- 1. el supervisor
    print("1. Supervisor: ocupado mientras pasan canciones")
    cfg = ConfigSupervisor(modo="cuarentena", verificacion_profunda=False, carpeta_datos=base / "datos")
    sup = SupervisorBiblioteca(carpeta=base / "audios", config=cfg)
    (base / "audios").mkdir(exist_ok=True)
    comprobar("en reposo no está ocupado", sup.ocupado() == "")
    with sup.trabajo_en_curso("pasando 2 canción(es) por el agente"):
        comprobar("una tarea ajena la dice mientras dura", sup.ocupado() == "pasando 2 canción(es) por el agente")
    comprobar("al terminar la tarea deja de estar ocupado", sup.ocupado() == "")
    try:
        with sup.trabajo_en_curso("tarea que falla"):
            raise RuntimeError("fallo a propósito")
    except RuntimeError:
        pass
    comprobar("aunque falle, la tarea se quita de la lista", sup.ocupado() == "")

    # ---------------------------------------------------------------- 2. el panel y su rótulo
    print("2. Panel: solo el icono del agente")
    raiz = tk.Tk()
    raiz.withdraw()
    estado = {"vivo": False, "pausa": False, "fase": ""}
    sup_falso = Falso(
        esta_activo=lambda: estado["vivo"], esta_pausado=lambda: estado["pausa"],
        ocupado=lambda: estado["fase"], vueltas=lambda: 0, recoger_acciones=lambda: [])
    comandos_falsos = Falso(supervisor=sup_falso, resumen_supervisor=lambda acciones: "",
                            activar_supervisor=lambda: "Reviso la biblioteca, señor.")
    panel = panel_mod.PanelInteraccion(tk, raiz, 700, 400, comandos=comandos_falsos)
    comprobar("no hay rótulo de texto del agente", not hasattr(panel, "texto_agente"))
    raiz.update_idletasks()
    textos = []

    def recorrer(w):
        try:
            textos.append(str(w.cget("text")))
        except tk.TclError:
            pass
        for h in w.winfo_children():
            recorrer(h)
    recorrer(raiz)
    comprobar("ningún texto «AGENTE ·» en la ventana", not any("AGENTE ·" in t for t in textos))
    panel._vigilar_robot()
    comprobar("apagado: el robot gris", panel.robot._visto[0] == "apagado")
    estado.update(vivo=True, fase="pasando 2 canción(es) por el agente")
    panel._vigilar_robot()
    comprobar("trabajando: el robot verde", panel.robot._visto[0] == "trabaja")
    estado.update(fase="")
    panel._vigilar_robot()
    comprobar("al terminar vuelve a gris", panel.robot._visto[0] == "apagado")

    # ---------------------------------------------------------------- 3. subir canciones pone a trabajar al agente
    print("3. Subida: el agente queda ocupado mientras pasan las canciones")
    sup_real = SupervisorBiblioteca(carpeta=base / "audios", config=cfg)
    activaciones, revisiones, vistos = [], [], []

    def activar():
        activaciones.append(True)
        return "Supervisor encendido."

    comandos_subida = Falso(supervisor=sup_real, activar_supervisor=activar)
    sup_real.escanear_ahora = lambda: revisiones.append(True)

    def ingresar_falso(origenes, destino, ffmpeg=None):
        vistos.append(sup_real.ocupado())
        return Falso(entraron=len(origenes), convertidas=[], rechazadas=[], sin_ffmpeg=[])

    ingreso_original, resumen_original = ingreso.ingresar, ingreso.resumen
    ingreso.ingresar = ingresar_falso
    ingreso.resumen = lambda informe: "Listo."
    try:
        yo = Falso(audio=Falso(comandos=comandos_subida),
                   _en_hilo=lambda titulo, trabajo, despues: despues(trabajo(), None),
                   _avisar=lambda mensaje: None, recargar=lambda: None, _pintar_ya=lambda: None, _subiendo=False)
        entorno.ExploradorArchivos._ingresar_canciones(yo, [base / "uno.mp3", base / "dos.mp3"], base / "audios")
    finally:
        ingreso.ingresar, ingreso.resumen = ingreso_original, resumen_original
    comprobar("el agente se enciende al subir si estaba parado", len(activaciones) == 1)
    comprobar("mientras pasan las canciones el agente está ocupado",
              vistos == ["pasando 2 canción(es) por el agente"], str(vistos))
    comprobar("al terminar ya no está ocupado", sup_real.ocupado() == "")
    comprobar("al terminar pide una revisión de lo que entró", len(revisiones) == 1)

    raiz.destroy()
finally:
    shutil.rmtree(base, ignore_errors=True)

print("TODO OK" if not fallos else f"{len(fallos)} FALLO(S)")
if fallos:
    raise SystemExit(1)
