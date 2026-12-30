"""MILLER · Prueba de la seguridad en Linux y macOS (en Windows estas comprobaciones no aplican y se saltan).

  1. La clave de firmas y la carpeta de seguridad: solo su usuario (600 / 700); una clave vieja abierta se cierra.
  2. Los datos (memoria, gastos…) se escriben solo para su usuario, y un enlace simbólico puesto en su lugar no se sigue.
  3. Una clave dañada no se sobrescribe en silencio: se aparta y se avisa.
  4. proteger_datos() cierra lo que se creó antes con permisos abiertos.
  5. No se abren scripts, lanzadores, instaladores ni programas (aunque no tengan extensión); una canción con permiso
     de ejecución (memorias FAT/NTFS) sí se puede abrir.
Todo en carpetas temporales."""
import os
import stat
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))
base = Path(tempfile.mkdtemp(prefix="miller_seg_"))
os.environ["MILLER_DIR_SEGURIDAD"] = str(base / "seguridad")
from utilidades import plataforma, seguridad  # noqa: E402

fallos = []


def comprobar(nombre, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + nombre + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(nombre)


def modo(ruta):
    return stat.S_IMODE(os.stat(ruta).st_mode)


if plataforma.ES_WINDOWS:
    print("Windows: estas comprobaciones son de Linux y macOS.")
    sys.exit(0)

os.umask(0o022)                                     # lo normal: sin esto todo saldría legible por los demás
print("1. La clave de firmas")
seguridad._clave = None
seguridad.firmar(b"hola")
clave = seguridad.DIR_SEGURIDAD / "clave.bin"
comprobar("clave.bin solo para su usuario (600)", modo(clave) == 0o600, oct(modo(clave)))
comprobar("carpeta de seguridad solo para su usuario (700)", modo(seguridad.DIR_SEGURIDAD) == 0o700,
          oct(modo(seguridad.DIR_SEGURIDAD)))
os.chmod(clave, 0o644)
seguridad._clave = None
seguridad.firmar(b"hola")
comprobar("una clave de antes, legible por todos, se cierra al leerla", modo(clave) == 0o600, oct(modo(clave)))

print("2. Los datos")
datos = base / "datos"
datos.mkdir()
ruta = datos / "gastos.json"
seguridad.escribir_json(ruta, {"registros": [1, 2, 3]})
comprobar("los datos se escriben solo para su usuario", modo(ruta) == 0o600, oct(modo(ruta)))
comprobar("y su firma también", modo(ruta.with_name("gastos.json.firma")) == 0o600)
comprobar("y se leen bien", seguridad.leer_json(ruta) == {"registros": [1, 2, 3]})
victima = base / "fuera.txt"
victima.write_text("no tocar", encoding="utf-8")
os.symlink(victima, datos / "listas.json.tmp")
seguridad.escribir_json(datos / "listas.json", {"ok": True})
comprobar("un enlace simbólico en el temporal NO se sigue (el archivo de fuera queda igual)",
          victima.read_text(encoding="utf-8") == "no tocar")
comprobar("y lo de MILLER se guarda igual", seguridad.leer_json(datos / "listas.json") == {"ok": True})

print("3. Una clave dañada")
seguridad._clave = None
clave.write_bytes(b"corta")
seguridad.firmar(b"x")
apartadas = list(seguridad.DIR_SEGURIDAD.glob("clave.danada-*.bin"))
comprobar("se aparta (no se pierde) y hay una nueva de 32 bytes", apartadas and len(clave.read_bytes()) == 32,
          str(apartadas))

print("4. Cerrar lo que estaba abierto")
viejo = datos / "memoria.json"
viejo.write_text("{}", encoding="utf-8")
os.chmod(viejo, 0o644)
os.chmod(datos, 0o755)
cerrados = seguridad.proteger_datos(datos)
comprobar("proteger_datos cierra la carpeta y el archivo", modo(viejo) == 0o600 and modo(datos) == 0o700 and cerrados >= 2,
          f"{oct(modo(viejo))} {oct(modo(datos))} {cerrados}")
comprobar("y una segunda vez no hay nada que cerrar", seguridad.proteger_datos(datos) == 0)

print("5. Archivos que no se abren")
zona = base / "archivos"
zona.mkdir()
for nombre in ("instalar.sh", "juego.AppImage", "acceso.desktop", "paquete.deb"):
    comprobar(f"«{nombre}» es peligroso", seguridad.archivo_peligroso(zona / nombre))
codigo = zona / "modulo.py"
codigo.write_text("print('hola')\n", encoding="utf-8")
comprobar("un .py normal se abre en el editor (en Linux no se ejecuta con doble clic)", not seguridad.archivo_peligroso(codigo))
os.chmod(codigo, 0o755)
comprobar("pero un .py con permiso de ejecución no se abre", seguridad.archivo_peligroso(codigo))
programa = zona / "programa"
programa.write_bytes(b"\x7fELF" + b"\x00" * 20)
comprobar("un programa de Linux sin extensión es peligroso", seguridad.archivo_peligroso(programa))
guion = zona / "hazlo"
guion.write_text("#!/bin/sh\necho hola\n", encoding="utf-8")
comprobar("un script con «#!» sin extensión es peligroso", seguridad.archivo_peligroso(guion))
ejecutable = zona / "datos_raros.xyz"
ejecutable.write_bytes(b"cualquier cosa")
os.chmod(ejecutable, 0o755)
comprobar("un archivo desconocido con permiso de ejecución es peligroso", seguridad.archivo_peligroso(ejecutable))
cancion = zona / "Tema - Uno.mp3"
cancion.write_bytes(b"ID3" + b"\x00" * 20)
os.chmod(cancion, 0o755)
comprobar("una canción con permiso de ejecución (memoria FAT) sí se abre", not seguridad.archivo_peligroso(cancion))
nota = zona / "nota.txt"
nota.write_text("hola", encoding="utf-8")
comprobar("una nota normal se abre", not seguridad.archivo_peligroso(nota))
from utilidades.sistema import abrir_con_su_programa  # noqa: E402
try:
    abrir_con_su_programa(guion)
    comprobar("abrir_con_su_programa también lo frena (segunda barrera)", False)
except PermissionError:
    comprobar("abrir_con_su_programa también lo frena (segunda barrera)", True)

print()
print("RESULTADO: " + ("OK" if not fallos else f"FALLO ({len(fallos)}): {fallos}"))
sys.exit(1 if fallos else 0)
