"""MILLER · test.probar_revision_periodica: EL SUPERVISOR REVISA LOS CAMBIOS Y EL PERIODO

Con una biblioteca TEMPORAL y tiempos cortos (periodo de 20 s, estabilidad de 3 s):
  1. Al empezar hay una revisión «inicial».
  2. Al añadir una canción nueva hay una revisión «cambios en la biblioteca».
  3. Como la canción aún no es estable, el supervisor vuelve a mirar cuando lo sea («archivos recién estables»),
     sin esperar al periodo completo.
  4. Pasado eso, sin cambios, no hay más revisiones extra: solo la periódica, después de su periodo.
No toca audios/ ni datos/ reales."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import math
import os
import shutil
import struct
import tempfile
import time
import wave
from pathlib import Path

from audio.supervisor_biblioteca import ConfigSupervisor, SupervisorBiblioteca

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


def crear_wav(ruta, frecuencia=440):
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * frecuencia * i / 22050)))
                               for i in range(22050)))


base = Path(tempfile.mkdtemp(prefix="miller_periodica_"))
try:
    print("Revisión periódica y cambios")
    audios = base / "audios"
    audios.mkdir()
    vieja = audios / "Sana.wav"
    crear_wav(vieja)
    antigua = time.time() - 600
    os.utime(vieja, (antigua, antigua))
    cfg = ConfigSupervisor(modo="cuarentena", verificacion_profunda=False, estabilidad_segundos=3.0,
                           intervalo_ciclo=20.0, intervalo_vigilancia=1.0, retraso_inicial=0.0,
                           carpeta_datos=base / "datos")
    supervisor = SupervisorBiblioteca(carpeta=audios, config=cfg)
    motivos, inicio = [], time.monotonic()
    original = supervisor._ciclo

    def anotar(motivo="periodico", limpiar=None):
        motivos.append((time.monotonic() - inicio, motivo))
        return original(motivo, limpiar)
    supervisor._ciclo = anotar

    supervisor.iniciar()
    try:
        time.sleep(4)
        crear_wav(audios / "Nueva.wav", 660)
        time.sleep(11)
    finally:
        supervisor.detener(timeout=5)

    nombres = [m for _t, m in motivos]
    comprobar("al empezar hay una revisión inicial", nombres[:1] == ["inicial"], str(nombres))
    comprobar("una canción nueva dispara la revisión por cambios",
              "cambios en la biblioteca" in nombres, str(nombres))
    recien = [t for t, m in motivos if m == "archivos recién estables"]
    comprobar("la canción nueva se revisa al volverse estable, antes del periodo",
              len(recien) == 1 and recien[0] < 15.0, str([round(t, 1) for t, _m in motivos]))
    comprobar("sin más cambios no hay revisiones extra", nombres.count("archivos recién estables") == 1, str(nombres))
    comprobar("el periodo sigue vigente (no hay revisión periódica antes de su tiempo)",
              all(t < 15.0 for t, m in motivos if m == "periódico") and "periódico" not in nombres[:3], str(nombres))
    comprobar("al terminar no queda nada ocupado", supervisor.ocupado() == "")
finally:
    shutil.rmtree(base, ignore_errors=True)

print("TODO OK" if not fallos else f"{len(fallos)} FALLO(S)")
if fallos:
    raise SystemExit(1)
