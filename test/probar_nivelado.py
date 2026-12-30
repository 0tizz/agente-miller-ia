"""MILLER · test.probar_nivelado: VOLUMEN PAREJO, SILENCIOS Y MEZCLA ENTRE CANCIONES

Con pygame simulado y archivos creados con ffmpeg en una carpeta TEMPORAL; no toca audios/ ni datos/ reales.
  1. Lectura de ffmpeg: silencio del principio y del final; uno en medio no cuenta; casi todo silencio no se toca;
     sin ebur128 vale volumedetect.
  2. Medición real de un archivo con 2 s de silencio delante y 4 s detrás.
  3. Ganancia: la canción fuerte baja, la suave sube, con límites.
  4. Reproductor: la referencia es la mediana de la biblioteca; el volumen que usted elige se multiplica por la ganancia
     (sin pasar de 1) y se lee de vuelta igual; el salto se juzga sin los silencios; qué falta analizar.
  5. La mezcla decodifica el tramo final en el formato del mezclador.
La mezcla con sonido real se probó aparte con pygame real y la salida de audio a un archivo (ver CONTEXTO.txt)."""
import sys as _sys
import types
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


class _Musica:
    def __init__(self):
        self.volumen, self.sonando = 0.0, False
    def play(self, *a, **k): self.sonando = True
    def stop(self): self.sonando = False
    def set_volume(self, v): self.volumen = v
    def get_volume(self): return self.volumen
    def get_busy(self): return self.sonando
    def get_pos(self): return 0
    def __getattr__(self, n): return lambda *a, **k: None


class _Mixer:
    def __init__(self): self.music = _Musica()
    def get_init(self): return (44100, -16, 2)
    def __getattr__(self, n): return lambda *a, **k: None


pygame = types.ModuleType("pygame")
pygame.mixer = _Mixer()
pygame.init = lambda *a, **k: None
pygame.error = Exception
_sys.modules["pygame"] = pygame

from audio import sonido  # noqa: E402
from audio.reproductor import Reproductor  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


print("1. Lectura de lo que escribe ffmpeg")
cabecera = "  Duration: 00:03:30.00, start: 0.0, bitrate: 192 kb/s\n"
salida = (cabecera + "[silencedetect] silence_start: 0\n[silencedetect] silence_end: 3.2 | silence_duration: 3.2\n"
          "[silencedetect] silence_start: 100\n[silencedetect] silence_end: 101 | silence_duration: 1\n"
          "[silencedetect] silence_start: 204.5\n    I:         -9.4 LUFS\n")
b = sonido.leer_bordes(salida)
comprobar("silencio del principio: empieza en 3,2 s", b and b["inicio"] == 3.2, b)
comprobar("silencio del final (hasta el fin del archivo): acaba en 204,5 s", b and b["fin"] == 204.5, b)
comprobar("el silencio de en medio no cuenta", b and b["inicio"] == 3.2 and b["fin"] == 204.5)
comprobar("sonoridad integrada leída", b and b["lufs"] == -9.4 and b["medida"] == "lufs", b)
largo = cabecera + "[silencedetect] silence_start: 0\n[silencedetect] silence_end: 45 | silence_duration: 45\n    I: -12 LUFS\n"
comprobar("una intro silenciosa de 45 s se respeta (puede ser intencional)", sonido.leer_bordes(largo)["inicio"] == 0.0)
casi = cabecera + "[silencedetect] silence_start: 0\n[silencedetect] silence_end: 208 | silence_duration: 208\n"
comprobar("si casi todo es silencio no se toca nada", sonido.leer_bordes(casi)["inicio"] == 0.0)
viejo = cabecera + "[Parsed_volumedetect] mean_volume: -17.5 dB\n"
comprobar("sin ebur128 vale volumedetect", sonido.leer_bordes(viejo)["medida"] == "media")
comprobar("sin duración no hay bordes", sonido.leer_bordes("nada") is None)

base = Path(tempfile.mkdtemp(prefix="miller_nivel_"))
try:
    ffmpeg = shutil.which("ffmpeg")
    print("2. Medición de un archivo real")
    tema = base / "audios" / "Prueba - Silencios.mp3"
    tema.parent.mkdir(parents=True)
    if ffmpeg:
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-t", "2", "-i", "anullsrc=r=44100:cl=stereo", "-f", "lavfi",
                        "-t", "12", "-i", "sine=f=440:r=44100", "-f", "lavfi", "-t", "4", "-i", "anullsrc=r=44100:cl=stereo",
                        "-filter_complex", "[1]aformat=channel_layouts=stereo[s];[0][s][2]concat=n=3:v=0:a=1",
                        "-c:a", "libmp3lame", "-y", str(tema)], check=True)
        medido = sonido.bordes(tema, ffmpeg)
        comprobar("empieza tras los 2 s de silencio", medido and abs(medido["inicio"] - 2.0) < 0.15, medido)
        comprobar("acaba donde acaba el tono (14 s), no a los 18", medido and abs(medido["fin"] - 14.0) < 0.15, medido)
        comprobar("mide la sonoridad", medido and medido["lufs"] is not None, medido)
        pcm = sonido.cola_de_salida(tema, ffmpeg, 10, 2, 44100, 2)
        comprobar("5. el tramo de mezcla sale en s16 estéreo (2 s)", abs(len(pcm) / (44100 * 4) - 2.0) < 0.01, len(pcm))
        flot = sonido.cola_de_salida(tema, ffmpeg, 10, 1, 48000, 2, flotante=True)
        comprobar("   y en flotante si el mezclador lo usa", abs(len(flot) / (48000 * 8) - 1.0) < 0.01, len(flot))
    else:
        print("  (sin ffmpeg en este equipo: se salta la medición real)")

    print("3. Ganancia")
    comprobar("una canción 4 dB más fuerte baja", sonido.ganancia(-7, -11) < 0.65)
    comprobar("una 4 dB más suave sube", sonido.ganancia(-15, -11) > 1.5)
    comprobar("nunca baja de la mitad ni sube más de 1,8", sonido.ganancia(0, -11) == 0.5 and sonido.ganancia(-40, -11) == 1.8)
    comprobar("sin medida, tal cual", sonido.ganancia(None, -11) == 1.0)

    print("4. Reproductor")
    r = Reproductor.__new__(Reproductor)
    r.memoria_musical, r._ganancia, r.cancion_actual = {"sonido": {}}, 1.0, None
    claves = []
    for i, lufs in enumerate((-8, -9, -10, -11, -12, -14, -20)):
        claves.append(f"tema{i}")
        r.memoria_musical["sonido"][f"tema{i}"] = {"bordes": {"vb": sonido.VERSION_BORDES, "lufs": lufs, "medida": "lufs",
                                                              "inicio": 1.0, "fin": 181.0, "dur": 185.0}}
    comprobar("la referencia es la mediana de la biblioteca (-11)", r._referencia_sonoridad("lufs") == -11)
    r._clave_archivo = lambda p: str(p)
    comprobar("la canción típica no cambia de volumen", r._ganancia_de("tema3") == 1.0)
    comprobar("la más fuerte baja y la más suave sube", r._ganancia_de("tema0") < 1 < r._ganancia_de("tema6"))
    pygame.mixer.music.volumen = 0
    r._ganancia = 0.6
    r._poner_volumen(0.8)
    comprobar("al mezclador llega volumen × ganancia", abs(pygame.mixer.music.volumen - 0.48) < 1e-9, pygame.mixer.music.volumen)
    comprobar("y se lee de vuelta el volumen que usted eligió", abs(r._leer_volumen() - 0.8) < 1e-9)
    r._ganancia = 1.8
    r._poner_volumen(0.9)
    comprobar("nunca pasa de 1", pygame.mixer.music.volumen == 1.0)
    r._ganancia = 1.0
    r.cancion_actual = "tema3"
    comprobar("empieza tras el silencio (1 s)", r._inicio_de("tema3") == 1.0)
    comprobar("acaba donde acaba el sonido (181 s, no 185)", r._fin_efectivo() == 181.0)
    comprobar("oír hasta el silencio final cuenta como terminada", r._clase_de_salto(170) == "terminada")
    comprobar("saltar a los 10 s del sonido es salto temprano", r._clase_de_salto(11) == "salto_temprano")
    ahora = time.time()
    completa = {"v": sonido.VERSION, "energia": .5, "bordes": {"vb": sonido.VERSION_BORDES, "dur": 1}}
    comprobar("una canción ya medida no se vuelve a analizar", Reproductor._falta_analizar(completa, ahora) == (False, False))
    comprobar("a una con rasgos pero sin bordes solo le faltan los bordes",
              Reproductor._falta_analizar({"v": sonido.VERSION}, ahora) == (False, True))
    comprobar("una que ffmpeg no pudo leer hace poco se deja",
              Reproductor._falta_analizar({"fallo": True, "t": ahora}, ahora) == (False, False))
finally:
    shutil.rmtree(base, ignore_errors=True)

print("\nTODO OK" if not fallos else f"\n{len(fallos)} FALLOS: {fallos}")
_sys.exit(1 if fallos else 0)
