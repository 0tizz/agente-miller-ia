"""Prueba no interactiva: catálogo de comandos (una sola lista, sin llaves), detección de «comandos»,
adjunto de la iniciativa para la terminal e historial de la terminal.
Trabaja en una carpeta temporal; nunca toca datos ni audios reales."""
import importlib.util
import os
import sys
import tempfile
import threading
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

TEMPORAL = Path(tempfile.mkdtemp(prefix="miller_catalogo_"))
os.environ["MILLER_DIR_SEGURIDAD"] = str(TEMPORAL / "seguridad")
import configuracion  # noqa: E402
configuracion.RUTA_DATOS = TEMPORAL / "datos"
configuracion.RUTA_BASE = TEMPORAL / "miller"
from utilidades import catalogo  # noqa: E402

fallos = 0


def comprobar(nombre, condicion, detalle=""):
    global fallos
    if condicion:
        print(f"  OK    {nombre}")
    else:
        fallos += 1
        print(f"  FALLO {nombre} {detalle}")


from cerebro.cerebro import Cerebro  # noqa: E402
c = Cerebro.__new__(Cerebro)

print("1. Catálogo: cada ejemplo es un comando, sin niveles")
# La terminal atiende «limpiar terminal» antes de llegar al cerebro (probar_cola_terminal lo comprueba).
FUERA_DEL_CEREBRO = {"limpia el chat"}
for frase, _ in catalogo.COMANDOS:
    if frase in FUERA_DEL_CEREBRO:
        continue
    intencion = c.detectar_intencion(frase)
    multiple = len(c.dividir_ordenes(frase)) > 1
    comprobar(f"«{frase}»", intencion != "DESCONOCIDA" or multiple, f"-> {intencion}")

print("2. Listado: terminal completa, voz corta, sin rastro de llaves")
completo = catalogo.listado_completo()
comprobar("la terminal lista todos los comandos",
          all(f in completo for f, _ in catalogo.COMANDOS))
comprobar("en voz solo se dice que están en la terminal", completo.voz == catalogo.VOZ_COMANDOS)
comprobar("el listado no menciona llaves", "llave" not in str(completo).lower())

print("3. «comandos» se detecta como AYUDA")
for frase in ("miller comandos", "comandos", "que comandos tengo", "lista de comandos", "que comandos hay"):
    comprobar(f"'{frase}' -> AYUDA", c.detectar_intencion(frase) == "AYUDA", f"-> {c.detectar_intencion(frase)}")
comprobar("'comandos de la biblioteca' no es AYUDA", c.detectar_intencion("comandos de la biblioteca") != "AYUDA")
c2 = Cerebro.__new__(Cerebro)
c2.__dict__["_ultima_intencion_respuesta"] = None
respuesta = c2.generar_respuesta("comandos", "AYUDA")
comprobar("la respuesta de AYUDA lleva la voz corta", getattr(respuesta, "voz", None) == catalogo.VOZ_COMANDOS)

print("4. Las llaves BOY y PRO ya no existen en el código")
for modulo in ("utilidades.acceso", "utilidades.llave_boy"):
    comprobar(f"{modulo} no se puede importar", importlib.util.find_spec(modulo) is None)

print("5. Adjunto de la iniciativa: sale solo al entregar la frase, una vez")
from cerebro.iniciativa import Iniciativa  # noqa: E402
ini = Iniciativa.__new__(Iniciativa)
ini._lock = threading.RLock()
ini._pendientes = []
ini._estado = {"dichos": {}}
ini._esperando_desde = 1.0
ini.cerebro = None
marca = "ADJ-1234-PRUEBA"
ini.agregar("listado", "tengo un listado para la terminal", 3, True, adjunto=f"Listado de prueba: {marca}")
ini._guardar_estado = lambda: None
ini._sentir = lambda *a, **k: None
frase = ini.entregar()
comprobar("la frase no lleva el adjunto", marca not in frase and "listado" in frase.lower(), frase)
comprobar("el adjunto va a la terminal con la frase", ini.adjunto_terminal() == f"Listado de prueba: {marca}")
comprobar("el adjunto se entrega una sola vez", ini.adjunto_terminal() is None)

print("6. Historial de la terminal")
from interfaz import panel  # noqa: E402
panel._guardar_historial(["pon música", "qué hora es"])
comprobar("el historial se guarda y se vuelve a leer", panel._leer_historial() == ["pon música", "qué hora es"])

print()
print("Todas las comprobaciones del catálogo y el historial pasaron." if not fallos
      else f"{fallos} comprobación(es) fallaron.")
raise SystemExit(1 if fallos else 0)
