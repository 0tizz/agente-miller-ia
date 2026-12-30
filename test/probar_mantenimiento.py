"""MILLER · Prueba del mantenimiento diario (utilidades/mantenimiento.py): olvido, papelera y cachés."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
import threading
import time
import types
from datetime import datetime, timedelta

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_mant_"))
from audio.supervisor_biblioteca import SupervisorBiblioteca
from cerebro.memoria import Memoria
from utilidades import mantenimiento

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


def archivo(ruta, dias, contenido=b"x" * 1024):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(contenido)
    t = time.time() - dias * 86400
    os.utime(ruta, (t, t))
    return ruta


base = _Path(tempfile.mkdtemp(prefix="mant_"))
cache = base / "datos" / "cache"
vieja = archivo(cache / "ecualizador" / "vieja.ogg", 50)
reciente = archivo(cache / "ecualizador" / "reciente.ogg", 3)
a_medias = archivo(cache / "ecualizador" / "a.tmp.ogg", 2)
sin_vieja = archivo(cache / "caratulas" / "x.sin", 20)
sin_nueva = archivo(cache / "caratulas" / "y.sin", 2)
png_viejo = archivo(cache / "caratulas" / "z.png", 90)

print("1. Cachés")
n, megas, caratulas = mantenimiento.limpiar_caches(base)
comprobar(not vieja.exists() and reciente.exists(), "la copia ecualizada sin sonar en 50 días se borra; la reciente no")
comprobar(not a_medias.exists(), "el temporal a medias se borra")
comprobar(n == 2 and caratulas == 1, f"cuenta lo que quitó ({n} copias, {caratulas} carátula)")
comprobar(not sin_vieja.exists() and sin_nueva.exists() and png_viejo.exists(),
          "«sin carátula» viejo se borra (lo reintenta); las carátulas encontradas se quedan")

print("2. Memoria: respuestas de internet viejas")
m = Memoria(str(base / "datos" / "memoria.json"))
a = m._aprendizaje()
hoy = datetime.now()
a["internet"] = [{"pregunta": "precio del dolar", "respuesta": "4000", "fecha": (hoy - timedelta(days=45)).isoformat()},
                 {"pregunta": "capital de francia", "respuesta": "Paris", "fecha": (hoy - timedelta(days=2)).isoformat()},
                 {"pregunta": "sin fecha", "respuesta": "x"}]
comprobar(m.olvidar_internet_viejo(30) == 1, "olvida la respuesta de hace 45 días")
comprobar([x["pregunta"] for x in m._aprendizaje()["internet"]] == ["capital de francia", "sin fecha"],
          "y conserva la reciente (y la que no tiene fecha)")

print("3. Cuarentena: el historial deja de crecer, lo apartado no se toca")


def entrada(i, estado=None, dias=0):
    e = {"id": str(i), "nombre": f"c{i}.mp3", "categoria": "adulterados", "ts": time.time() - dias * 86400}
    if estado:
        e[estado] = (datetime.now().astimezone() - timedelta(days=dias)).isoformat(timespec="seconds")
    return e


guardados = []
sup = types.SimpleNamespace(_mutex=threading.RLock(), _log=types.SimpleNamespace(info=lambda *_: None),
                            _guardar_manifiesto=lambda: guardados.append(1))
sup._vigente = lambda e: SupervisorBiblioteca._vigente(sup, e)
sup._manifiesto = ([entrada(i) for i in range(3)]                                  # en cuarentena: se quedan
                   + [entrada(100 + i, "eliminado", 90) for i in range(140)]        # historia vieja
                   + [entrada(300 + i, "restaurado", 5) for i in range(8)])         # historia reciente
quitadas = SupervisorBiblioteca.podar_historial(sup, 60, 100)
comprobar(quitadas == 140 and len(sup._manifiesto) == 11 and guardados, f"quita la historia vieja ({quitadas})")
comprobar(sum(1 for e in sup._manifiesto if sup._vigente(e)) == 3, "lo que sigue en cuarentena no se toca")
sup._manifiesto = [entrada(500 + i, "eliminado", 1) for i in range(130)]
SupervisorBiblioteca.podar_historial(sup, 60, 100)
comprobar(len(sup._manifiesto) == 100, "y como mucho 100 entradas de historia")

print("4. Una vez al día")
memoria_falsa = types.SimpleNamespace(_plan_diario=lambda: {"recuerdos": 2}, olvidar_internet_viejo=lambda d, a: 1)
cerebro_falso = types.SimpleNamespace(memoria=memoria_falsa, comandos=None)
r = mantenimiento.ejecutar(cerebro_falso, base)
comprobar(r is not None and r["olvido"] == 2 and r["internet"] == 1, f"hace el olvido y lo demás ({r and r.get('olvido')})")
comprobar(mantenimiento.ejecutar(cerebro_falso, base) is None and not mantenimiento.toca(base), "el mismo día no se repite")
comprobar(mantenimiento.toca(base, datetime.now() + timedelta(days=1)), "al día siguiente vuelve a tocar")
roto = types.SimpleNamespace(memoria=types.SimpleNamespace(_plan_diario=lambda: 1 / 0), comandos=None)
r = mantenimiento.ejecutar(roto, base, forzar=True)
comprobar(r is not None and str(r["olvido"]).startswith("error") and r["caches"] is not None,
          "si un paso falla, los demás se hacen igual")

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
