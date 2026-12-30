"""MILLER · test.probar_sellar: SELLAR se puede decir en voz alta y sella el código (sin llaves).
No toca los datos reales: el sellado va a una carpeta temporal."""
import os
import shutil
import sys as _sys
import tempfile
from pathlib import Path as _Path

RAIZ = _Path(__file__).resolve().parent.parent      # carpeta raíz de MILLER
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
TEMPORAL = _Path(tempfile.mkdtemp(prefix="miller_sellar_"))
(TEMPORAL / "seguridad").mkdir()
os.environ["MILLER_DIR_SEGURIDAD"] = str(TEMPORAL / "seguridad")
fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


from utilidades import seguridad  # noqa: E402
from cerebro.cerebro import Cerebro  # noqa: E402

c = Cerebro.__new__(Cerebro)
c.iniciativa = None
c.activador = None

SI = ["sella el codigo", "sellar el codigo", "sella tu codigo", "sellar codigo", "sella el programa",
      "sella el sistema", "sellame el codigo", "cellar el programa", "sellalo", "miller sella el codigo",
      "miller, sella este codigo", "sella mi programa", "acepta los cambios del codigo"]
NO = ["sella la carta", "sellar la ventana", "cierra el programa", "celular abre calculadora", "pon musica",
      "abre el programa de notas"]

print("1. Se reconoce SELLAR en las formas de voz")
for frase in SI:
    comprobar(c.detectar_intencion(frase) == "SELLAR_CODIGO", f"«{frase}» es SELLAR")
print("2. Lo que no es SELLAR no se confunde con él")
for frase in NO:
    comprobar(c.detectar_intencion(frase) != "SELLAR_CODIGO", f"«{frase}» no es SELLAR")

print("3. SELLAR por voz sella el código y dice cuántos archivos (sin llaves)")
sellos = []
sellar_original = seguridad.sellar_codigo
seguridad.sellar_codigo = lambda raiz=None: sellos.append(1) or 3
respuesta = c.generar_respuesta("sella el codigo", "SELLAR_CODIGO")
comprobar(sellos == [1] and "Código sellado: 3 archivos" in respuesta, "la voz sella y lo dice")
comprobar("modo" not in respuesta.lower(), "la respuesta no habla de modos ni de llaves")

seguridad.sellar_codigo = sellar_original
print("4. El sello enseña qué cambió y no mira el entorno de Python")
codigo = TEMPORAL / "codigo"
(codigo / ".venv" / "lib").mkdir(parents=True)
(codigo / "a.py").write_text("1"); (codigo / "b.py").write_text("2"); (codigo / ".venv" / "lib" / "x.py").write_text("3")
comprobar(seguridad.estado_sello(codigo)["archivos"] == 2, "cuenta solo el código de MILLER")
comprobar(seguridad.sellar_codigo(codigo) == 2, "sella esos dos")
(codigo / "a.py").write_text("otro"); (codigo / "c.py").write_text("4"); (codigo / "b.py").unlink()
e = seguridad.estado_sello(codigo)
comprobar((e["cambiados"], e["nuevos"], e["borrados"]) == (["a.py"], ["c.py"], ["b.py"]), f"dice qué cambió ({e})")

shutil.rmtree(TEMPORAL, ignore_errors=True)
print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
