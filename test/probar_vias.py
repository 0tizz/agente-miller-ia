"""MILLER · test.probar_vias: las vías del supervisor. Convierte cualquier formato a MP3 real, corrige extensiones, salva lo que
suena de una canción dañada, ordena los nombres («Artista - Canción») y nunca borra nada sin confirmación. Usa ffmpeg y una carpeta temporal."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
BASE = Path(tempfile.mkdtemp(prefix="miller_supervisor_"))
os.environ["MILLER_DIR_SEGURIDAD"] = str(BASE / "seg")
FFMPEG = shutil.which("ffmpeg")
if not FFMPEG:
    print("(omitido: no hay ffmpeg)")
    raise SystemExit(0)
from audio.supervisor_biblioteca import ConfigSupervisor, SupervisorBiblioteca, identificar_contenido  # noqa: E402
from audio.reproductor import Reproductor as ReproductorReal  # noqa: E402

AUDIOS = BASE / "audios"
AUDIOS.mkdir()
fallos = 0


def comprobar(nombre, condicion, detalle=""):
    global fallos
    fallos += not condicion
    print(f"  {'OK   ' if condicion else 'FALLO'} {nombre} {'' if condicion else detalle}")


def crear(nombre, formato, *opciones, video=False, tono=440):
    entrada = ["-f", "lavfi", "-i", f"sine=frequency={tono}:duration=3"]
    if video:
        entrada = ["-f", "lavfi", "-i", "testsrc=size=64x64:rate=5:duration=3"] + entrada
    destino = AUDIOS / nombre
    subprocess.run([FFMPEG, "-v", "error", "-y", *entrada, *opciones, "-f", formato, str(destino)], check=True)
    viejo = time.time() - 300
    os.utime(destino, (viejo, viejo))
    return destino


def real(nombre):
    ruta = AUDIOS / nombre
    with ruta.open("rb") as f:
        return identificar_contenido(f, ruta.stat().st_size)["real"]


crear("disfrazada.mp3", "mp4", "-c:a", "aac", tono=300)                 # el caso del usuario: .mp3 que es m4a
crear("apple.m4a", "mp4", "-c:a", "aac", tono=310)
crear("opus.opus", "opus", "-c:a", "libopus", tono=320)
crear("windows.wma", "asf", "-c:a", "wmav2", tono=330)
crear("red.webm", "webm", "-c:a", "libopus", tono=340)
crear("solo audio.mp4", "mp4", "-c:a", "aac", tono=350)
crear("crudo.aac", "adts", "-c:a", "aac", tono=360)
crear("flac con otro nombre.mp3", "flac", tono=370)
crear("sin extension", "mp3", tono=380)
crear("buena.mp3", "mp3", tono=390)
crear("pelicula.mp4", "mp4", "-c:v", "mpeg4", "-c:a", "aac", video=True, tono=400)
(AUDIOS / "nota.txt").write_text("hola" * 50)
(AUDIOS / "rota.aac").write_bytes(b"\xff\xf1" + b"\x00" * 4000)
os.utime(AUDIOS / "rota.aac", (time.time() - 300,) * 2)


def supervisor(**extra):
    return SupervisorBiblioteca(carpeta=AUDIOS, config=ConfigSupervisor(
        verificacion_profunda=False, estabilidad_segundos=0, eliminacion_automatica=True, carpeta_datos=BASE / "sup",
        plan_eliminacion={"adulterados_reparados": 7, "adulterados": None, "papelera": 30, "danados": 15}, **extra))


print("1. Todo lo que es una canción acaba en un formato que suena")
s = supervisor()
for _ in range(6):                                   # tres conversiones por vuelta
    s.escanear_una_vez()
for nombre in ("disfrazada", "apple", "opus", "windows", "red", "solo audio", "crudo", "buena"):
    comprobar(f"{nombre}.mp3 es un MP3 de verdad", (AUDIOS / f"{nombre}.mp3").is_file() and real(f"{nombre}.mp3") == "mp3",
              str(sorted(p.name for p in AUDIOS.iterdir())))
comprobar("un FLAC llamado .mp3 solo cambia de nombre (no pierde calidad)", (AUDIOS / "flac con otro nombre.flac").is_file())
comprobar("un archivo sin extensión recibe la suya", (AUDIOS / "sin extension.mp3").is_file())
comprobar("un vídeo se queda como vídeo", (AUDIOS / "pelicula.mp4").is_file())
comprobar("un texto no se toca", (AUDIOS / "nota.txt").is_file())
comprobar("lo que no se puede convertir se queda en su sitio", (AUDIOS / "rota.aac").is_file())
comprobar("y no se reintenta en cada vuelta", s.escanear_una_vez()["sin_convertir"] == ["rota.aac"])

print("2. Los originales están a salvo")
originales = {e["nombre"]: e for e in s.listar_cuarentena()}
comprobar("cada original está en la cuarentena", {"disfrazada.mp3", "apple.m4a", "opus.opus"} <= set(originales), str(list(originales)))
comprobar("un original sano (.m4a) no tiene fecha de borrado",
          next(p for p in s.plan_eliminacion() if p["nombre"] == "apple.m4a")["dias_restantes"] is None)
comprobar("uno disfrazado, sí: su MP3 ya está en la biblioteca",
          next(p for p in s.plan_eliminacion() if p["nombre"] == "disfrazada.mp3")["dias_restantes"] is not None)

print("3. Nunca se borra la única copia")
(AUDIOS / "disfrazada.mp3").unlink()                  # como al mudar la carpeta: el MP3 ya no está
entrada = next(e for e in s._manifiesto if e["nombre"] == "disfrazada.mp3")
entrada["ts"] = time.time() - 60 * 86400              # el plazo venció hace mucho
s._ejecutar_plan_eliminacion()
comprobar("el plan automático no la borra", s._vigente(entrada) and s._ruta_en_cuarentena(entrada).is_file())
s.eliminar_de_cuarentena()
comprobar("vaciar la cuarentena tampoco", s._vigente(entrada) and s.unicas_copias() == ["disfrazada.mp3"], str(s.unicas_copias()))
comprobar("rescatar la devuelve", s.rescatar_unicas() == 1)
s.escanear_una_vez()
comprobar("vuelve a la biblioteca en MP3", (AUDIOS / "disfrazada.mp3").is_file() and real("disfrazada.mp3") == "mp3")
comprobar("y ya no queda ninguna única", s.unicas_copias() == [] and s.rescatar_unicas() == 0)

print("4. Sin FFmpeg no se esconde ninguna canción")
crear("otra.m4a", "mp4", "-c:a", "aac", tono=500)
crear("otra disfrazada.mp3", "mp4", "-c:a", "aac", tono=510)
s2 = supervisor()
s2._ffmpeg_buscado = True
s2.escanear_una_vez()
comprobar("se quedan donde estaban", (AUDIOS / "otra.m4a").is_file() and (AUDIOS / "otra disfrazada.mp3").is_file())
print("5. Dañada: salva lo que aún suena y guarda el original")
BASE2 = BASE / "dos"
AUDIOS = BASE2 / "audios"
AUDIOS.mkdir(parents=True)


def larga(nombre, segundos=60, tono=440):
    destino = AUDIOS / nombre
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency={tono}:duration={segundos}", "-b:a", "64k", "-f", "mp3",
                    str(destino)], check=True)
    return destino


def envejecer():
    for p in AUDIOS.iterdir():
        if p.is_file():
            os.utime(p, (time.time() - 300,) * 2)


class Reproductor(ReproductorReal):
    """Lo mínimo del reproductor real, sin sonido: el cambio de nombre es el suyo."""

    def __init__(self):
        import threading
        self._lock, self.carpeta, self.ruta_memoria = threading.RLock(), AUDIOS, BASE2 / "memoriamusical.json"
        self.cancion_actual, self.cola, self.historial, self.cerrado = None, [], [], False
        self.memoria_musical = {"canciones": {}, "recientes": [], "diario": {}}

    def guardar_memoria_musical(self):
        pass


rota = larga("Rota por la mitad.mp3", 120, 450)
datos = bytearray(rota.read_bytes())
datos[:len(datos) // 2] = bytes(len(datos) // 2)               # la primera mitad se perdió: no hay reproductor que la abra
rota.write_bytes(datos)
(AUDIOS / "Perdida.mp3").write_bytes(b"ID3\x03" + bytes(90000))
for n, t in (("Metallica_ One (Official Music Video) [HD].mp3", 460), ("Bad Bunny - Amorfoda (Video Oficial).mp3", 470),
             ("Bad Bunny - Soy Peor _ Letra.mp3", 480), ("Flaca.mp3", 490)):
    larga(n, 5, t)
envejecer()
rep = Reproductor()
actual, en_cola = AUDIOS / "Bad Bunny - Amorfoda (Video Oficial).mp3", AUDIOS / "Bad Bunny - Soy Peor _ Letra.mp3"
rep.cancion_actual, rep.cola = actual, [en_cola]
clave = rep._clave_archivo(en_cola)
rep.memoria_musical["canciones"][clave] = {"nombre": en_cola.name, "artista_estimado": "bad", "veces": 7}
s = SupervisorBiblioteca(rep, config=ConfigSupervisor(verificacion_profunda=True, estabilidad_segundos=0, eliminacion_automatica=False,
                                                      carpeta_datos=BASE2 / "sup", estandarizar_nombres=True))
avisos = []
s.al_renombrar = lambda a, b: avisos.append((a, b))
informe = s.escanear_una_vez()
hechas = {a["accion"]: a for a in informe["acciones"]}
apartados = {e["nombre"]: e for e in s.apartados()}
comprobar("la canción medio perdida sigue en la biblioteca y suena", (AUDIOS / "Rota por la mitad.mp3").is_file()
          and "recuperada" in hechas and s._duracion(AUDIOS / "Rota por la mitad.mp3") > 20, str(informe["acciones"]))
comprobar("su original está guardado", "Rota por la mitad.mp3" in apartados and not apartados["Rota por la mitad.mp3"]["unica"], str(list(apartados)))
comprobar("la que no tiene arreglo se aparta y se avisa", "Perdida.mp3" in apartados and informe["sin_arreglo"] == ["Perdida.mp3"], str(informe["sin_arreglo"]))

print("6. Nombres: Artista - Canción")
hay = {p.name for p in AUDIOS.iterdir() if p.is_file()}
comprobar("quita (Official Music Video) y [HD]", "Metallica - One.mp3" in hay, str(hay))
comprobar("la que está en la cola también, y la cola la sigue", "Bad Bunny - Soy Peor.mp3" in hay and rep.cola == [AUDIOS / "Bad Bunny - Soy Peor.mp3"])
nueva = rep._clave_archivo(AUDIOS / "Bad Bunny - Soy Peor.mp3")
comprobar("lo aprendido pasa al nombre nuevo", rep.memoria_musical["canciones"].get(nueva, {}).get("veces") == 7 and clave not in rep.memoria_musical["canciones"])
comprobar("y el artista queda bien", rep.memoria_musical["canciones"].get(nueva, {}).get("artista_estimado") == "bad bunny")
comprobar("la que suena no se toca", actual.is_file())
comprobar("sin artista conocido no se inventa nada", "Flaca.mp3" in hay)
comprobar("se avisa de cada cambio", (en_cola.name, "Bad Bunny - Soy Peor.mp3") in avisos)
rep.cancion_actual = None
s.escanear_una_vez()
comprobar("al dejar de sonar, le llega el turno", (AUDIOS / "Bad Bunny - Amorfoda.mp3").is_file())
comprobar("otra vuelta no cambia nada", s.escanear_una_vez()["renombradas"] == [])
s.respetar_nombre("Mi mezcla (video oficial).mp3")
larga("Mi mezcla (video oficial).mp3", 5, 500)
envejecer()
s.escanear_una_vez()
comprobar("un nombre que eligió el usuario se respeta", (AUDIOS / "Mi mezcla (video oficial).mp3").is_file())
comprobar("deshacer devuelve los tres", s.deshacer_nombres() == 3 and (AUDIOS / "Metallica_ One (Official Music Video) [HD].mp3").is_file())
s.escanear_una_vez()
comprobar("y ya no los vuelve a cambiar", (AUDIOS / "Metallica_ One (Official Music Video) [HD].mp3").is_file())

comprobar("cuenta lo hecho una sola vez", len(s.recoger_acciones()) >= 5 and s.recoger_acciones() == [])

print("7. Nada se borra sin confirmación, y se sabe si está trabajando")
for e in s._manifiesto:
    e["ts"] = time.time() - 90 * 86400
comprobar("con el plazo cumplido no se borra solo", not any(a["accion"] == "eliminado" for a in s.escanear_una_vez()["acciones"])
          and len(s.apartados()) == len(apartados))
comprobar("queda a la espera de que lo confirme", {"Perdida.mp3", "Rota por la mitad.mp3"} <= {e["nombre"] for e in s.vencidos()}, str(s.vencidos()))
comprobar("en reposo no está ocupado", s.ocupado() == "")
ids = [e["id"] for e in s.vencidos()]
comprobar("al confirmar sí se borran", s.eliminar_de_cuarentena(ids=set(ids)) == len(ids) and s.vencidos() == [])
shutil.rmtree(BASE, ignore_errors=True)
print("Todas las comprobaciones del supervisor pasaron." if not fallos else f"{fallos} FALLO(S)")
raise SystemExit(1 if fallos else 0)
