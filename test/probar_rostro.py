"""MILLER · Prueba del rostro: expresiones, transición de color, parpadeo, boca al hablar y, si hay pantalla, la ventana."""
import os
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
TEMPORAL = Path(tempfile.mkdtemp(prefix="miller_rostro_"))
os.environ["MILLER_DIR_SEGURIDAD"] = str(TEMPORAL / "seguridad")
from cerebro.emociones import Emociones  # noqa: E402
from interfaz import esencia, tema  # noqa: E402
from interfaz.esencia import EXPRESIONES, NEUTRA, Rostro, expresion  # noqa: E402

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


class Lienzo:
    """Un Canvas falso: cuenta elementos y no dibuja."""
    n = 0

    def __getattr__(self, nombre):
        def crear(*a, **k):
            Lienzo.n += 1
            return Lienzo.n
        return crear


def sentir(emocion, intensidad=0.9):
    return {"emocion": emocion, "intensidad": intensidad, "activacion": 0.4, "emociones": {emocion: intensidad}}


print("1. Cada emoción de MILLER tiene cara y color")
comprobar(set(Emociones.EMOCIONES) | {"calma", "inactivo", "durmiendo"} == set(EXPRESIONES) == set(tema.ANIMOS), "ninguna emoción ni estado de reposo se queda sin cara")
comprobar(all(set(c) <= set(NEUTRA) for c in EXPRESIONES.values()), "no hay rasgos desconocidos en la tabla")
feliz, enojado, miedo = (expresion(sentir(e)) for e in ("alegria", "frustracion", "miedo"))
comprobar(feliz["curva"] > 0.5 > 0 > enojado["curva"], "feliz sonríe y enojado no")
comprobar(enojado["ceja_incl"] > 0.5 and miedo["ceja_incl"] < 0, "enojado baja las cejas y asustado las levanta")
comprobar(miedo["pupila"] < 0.6 < 1.0 < expresion(sentir("curiosidad"))["pupila"], "miedo: pupila mínima; curiosidad: grande")
comprobar(expresion({"emocion": "inventada"})["curva"] == NEUTRA["curva"], "una emoción desconocida no rompe la cara")

print("2. La cara y el color cambian poco a poco")
r = Rostro(Lienzo(), 720, 520)
r.avanzar(0.05, sentir("calma"))
antes, colores = r.actual["curva"], [r.colores[0]]
for _ in range(80):
    r.avanzar(0.05, sentir("frustracion"))
    r.dibujar()
    colores.append(r.colores[0])
salto = max(max(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) for i in (1, 3, 5)) for a, b in zip(colores, colores[1:]))
comprobar(salto <= 8, f"el fondo se funde sin saltos (mayor paso: {salto} de 255)")
comprobar(colores[-1] == tema.ANIMOS["frustracion"][0], "y termina en el color del enojo")
comprobar(r.actual["curva"] < 0 < antes, "la boca pasó de sonrisa a enfado")

print("3. Vida propia: parpadea y habla")
cerrado = False
for _ in range(400):
    r.avanzar(0.04, sentir("calma"))
    cerrado = cerrado or r._cerrado > 0.8
comprobar(cerrado, "parpadea solo")
voz = []
for _ in range(60):
    r.avanzar(0.04, sentir("calma"), "hablando")
    voz.append(r._voz)
comprobar(max(voz) - min(voz[10:]) > 0.3, "la boca se abre y se cierra al hablar")
for _ in range(40):
    r.avanzar(0.04, sentir("calma"))
comprobar(r._voz < 0.02, "y se queda quieta al callar")

print("4. La ventana de verdad")
try:
    import tkinter
    tkinter.Tk().destroy()
    pantalla = True
except Exception:
    pantalla = False
    print("  (sin pantalla: se omite)")
if pantalla:
    v = esencia.crear(None, 720, False, ruta_movimiento=TEMPORAL / "movimiento.json", alto_panel=520)
    comprobar(v is not None and v.panel is not None, "la ventana se abre con su barra de páginas")
    comprobar(v.panel._explorador is not None, "ENTORNO queda montado")
    v.panel.cola.put(("mostrar", None))
    time.sleep(0.6)
    comprobar(not v._pagina_abierta(), "sin página abierta se ve la esencia")
    dibujos, original = [], v.rostro.dibujar
    v.rostro.dibujar = lambda: (dibujos.append(1), original())
    time.sleep(1.0)
    comprobar(len(dibujos) >= 5, f"con la esencia a la vista, la cara se mueve ({len(dibujos)} por segundo)")
    for pagina in ("perfil", "entorno"):
        v.panel.cola.put(("mostrar", pagina))
        time.sleep(0.6)
        dibujos.clear()
        time.sleep(0.6)
        comprobar(v._pagina_abierta() and not dibujos, f"con {pagina.upper()} abierto, la cara no gasta nada")
    v.panel._inactividad_s, v.panel._ultima_actividad = 1.0, time.monotonic() - 5
    time.sleep(1.8)
    comprobar(not v._pagina_abierta(), "sin actividad, la página se cierra sola y vuelve la esencia")
    v.cerrar()
    time.sleep(0.4)
    comprobar(not v.activa, "se cierra limpia")

print("\nRESULTADO:", "TODO CORRECTO" if not fallos else f"{len(fallos)} FALLO(S)")
raise SystemExit(1 if fallos else 0)
