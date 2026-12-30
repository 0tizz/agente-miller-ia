"""MILLER · test.probar_sin_copias: LA BIBLIOTECA NO GUARDA COPIAS

Con una carpeta TEMPORAL y canciones de prueba hechas con FFmpeg (no toca audios/ ni datos/ reales):
  1. El nombre estándar quita las marcas de copia («- copia», «copy», «(2)»), salvo si «Copia» es el título.
  2. Subir una canción que ya está (mismo nombre estándar o mismo contenido) no la guarda otra vez como «copia»;
     tampoco si viene dos veces en la misma subida. Las nuevas sí entran. MILLER dice cuántas ya estaban.
  3. El supervisor aparta a cuarentena (recuperable) las «copia» que ya hay en la biblioteca cuando son la misma
     canción (mismo contenido o misma duración), y deja las que son otra canción.
Necesita FFmpeg en el PATH."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from audio import ingreso
from audio.nombres import estandar
from audio.supervisor_biblioteca import ConfigSupervisor, SupervisorBiblioteca

fallos = []
FFMPEG = shutil.which("ffmpeg")


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


def tono(ruta, hz, segundos, kbps=128):
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency={hz}:duration={segundos}",
                    "-b:a", f"{kbps}k", "-f", "mp3", str(ruta)], check=True)
    return ruta


def envejecer(carpeta):
    viejo = time.time() - 600                          # el supervisor solo toca archivos estables
    for p in carpeta.iterdir():
        if p.is_file():
            os.utime(p, (viejo, viejo))


if not FFMPEG:
    print("Sin FFmpeg no se puede probar.")
    raise SystemExit(1)

print("1. Nombre estándar sin marcas de copia")
for antes, despues in (("Queen - Bohemian Rhapsody - copia", "Queen - Bohemian Rhapsody"),
                       ("Queen - Bohemian Rhapsody - copia (2)", "Queen - Bohemian Rhapsody"),
                       ("Queen - Bohemian Rhapsody (2)", "Queen - Bohemian Rhapsody"),
                       ("Queen - Bohemian Rhapsody copy", "Queen - Bohemian Rhapsody"),
                       ("Shakira - Copia", "Shakira - Copia")):
    comprobar(f"«{antes}» → «{despues}»", estandar(antes, {}, None) == despues, estandar(antes, {}, None))

base = Path(tempfile.mkdtemp(prefix="miller_copias_"))
try:
    fuera, audios = base / "subir", base / "audios"
    fuera.mkdir()
    audios.mkdir()
    tono(audios / "Queen - Bohemian Rhapsody.mp3", 440, 6)

    print("2. Subida sin copias")
    shutil.copy2(audios / "Queen - Bohemian Rhapsody.mp3", fuera / "Queen - Bohemian Rhapsody - copia.mp3")
    shutil.copy2(audios / "Queen - Bohemian Rhapsody.mp3", fuera / "pista 07.mp3")
    tono(fuera / "Queen - Radio Ga Ga.mp3", 660, 5)
    (fuera / "otra vez").mkdir()
    tono(fuera / "otra vez" / "Queen - Radio Ga Ga.mp3", 670, 5)
    tono(fuera / "Queen - Bohemian Rhapsody.mp3", 450, 6, kbps=96)       # misma canción, otra codificación
    origenes = [fuera / "Queen - Bohemian Rhapsody - copia.mp3", fuera / "pista 07.mp3", fuera / "Queen - Radio Ga Ga.mp3",
                fuera / "otra vez" / "Queen - Radio Ga Ga.mp3", fuera / "Queen - Bohemian Rhapsody.mp3"]
    informe = ingreso.ingresar(origenes, audios, FFMPEG)
    nombres = sorted(p.name for p in audios.iterdir() if p.is_file())
    comprobar("solo entra la canción nueva", informe.entraron == ["Queen - Radio Ga Ga.mp3"], str(informe.entraron))
    comprobar("las otras cuatro quedan como «ya estaban»", len(informe.repetidas) == 4, str(informe.repetidas))
    comprobar("la de mismo contenido y otro nombre se reconoce", ("pista 07.mp3", "Queen - Bohemian Rhapsody.mp3") in informe.repetidas)
    comprobar("ningún archivo «copia» en la biblioteca", not any("copia" in n.lower() for n in nombres), str(nombres))
    comprobar("la biblioteca tiene dos canciones", nombres == ["Queen - Bohemian Rhapsody.mp3", "Queen - Radio Ga Ga.mp3"], str(nombres))
    texto = ingreso.resumen(informe)
    comprobar("MILLER dice cuántas ya estaban", "4 ya estaban en la biblioteca" in texto and "copias" in texto, texto)
    solo_repetidas = ingreso.ingresar([fuera / "pista 07.mp3"], audios, FFMPEG)
    comprobar("si todas ya estaban, no dice «Negativo»", not ingreso.resumen(solo_repetidas).startswith("Negativo"),
              ingreso.resumen(solo_repetidas))

    print("3. El supervisor aparta las copias que ya hay")
    tono(audios / "Queen - Radio Ga Ga - copia.mp3", 660, 5, kbps=96)          # misma duración, otro archivo
    shutil.copy2(audios / "Queen - Bohemian Rhapsody.mp3", audios / "Queen - Bohemian Rhapsody (2).mp3")
    tono(audios / "Queen - Otra.mp3", 300, 4)
    tono(audios / "Queen - Otra - copia.mp3", 300, 12)                          # mismo nombre, otra canción
    envejecer(audios)
    cfg = ConfigSupervisor(modo="cuarentena", verificacion_profunda=False, carpeta_datos=base / "datos", ruta_ffmpeg=FFMPEG)
    sup = SupervisorBiblioteca(carpeta=audios, config=cfg)
    hechas = sup._estandarizar_nombres()
    quedan = sorted(p.name for p in audios.iterdir() if p.is_file())
    apartadas = [h["archivo"] for h in hechas if h.get("accion") == "cuarentena"]
    comprobar("aparta la copia exacta y la de misma duración",
              sorted(apartadas) == ["Queen - Bohemian Rhapsody (2).mp3", "Queen - Radio Ga Ga - copia.mp3"], str(hechas))
    comprobar("deja la «copia» que es otra canción (otra duración)", "Queen - Otra - copia.mp3" in quedan, str(quedan))
    comprobar("los originales siguen", {"Queen - Bohemian Rhapsody.mp3", "Queen - Radio Ga Ga.mp3", "Queen - Otra.mp3"} <= set(quedan))
    en_cuarentena = [p.name for p in (audios / "cuarentena").rglob("*") if p.is_file() and p.suffix == ".mp3"]
    comprobar("las apartadas están en cuarentena (se pueden devolver)", len(en_cuarentena) == 2, str(en_cuarentena))
finally:
    shutil.rmtree(base, ignore_errors=True)

print("TODO OK" if not fallos else f"{len(fallos)} FALLO(S)")
if fallos:
    raise SystemExit(1)
