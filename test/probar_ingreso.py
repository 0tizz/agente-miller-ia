"""MILLER · test.probar_ingreso: el agente que revisa la música antes de entrar en la biblioteca (audio/ingreso.py).
Comprueba: audio real que entra tal cual, .m4a que pasa a mp3 con nombre estándar, lo que no es audio se rechaza,
un mp3 que no lo es se rechaza, sin FFmpeg el .m4a se rechaza avisando, y una canción que ya está no entra otra vez (sin «copia»).
Trabaja en una carpeta temporal; no toca audios ni datos reales. Sin FFmpeg, las partes de conversión se omiten."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from audio import ingreso  # noqa: E402
from utilidades.formatos import CANCIONES, buscar_ffmpeg  # noqa: E402

FFMPEG = buscar_ffmpeg(None, None)
BASE = Path(tempfile.mkdtemp(prefix="miller_ingreso_")).resolve()
fallos = 0


def comprobar(nombre, condicion, detalle=""):
    global fallos
    fallos += not condicion
    print(f"  {'OK   ' if condicion else 'FALLO'} {nombre} {'' if condicion else detalle}")


def generar(ruta, codec_args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=330:duration=2", *codec_args,
                    str(ruta)], check=True)


origen, destino = BASE / "origen", BASE / "biblioteca"
origen.mkdir()
if FFMPEG:
    generar(origen / "Queen - Bohemian Rhapsody (Official Video).mp3", ["-c:a", "libmp3lame", "-q:a", "4"])
    generar(origen / "tema raro [HD] en vivo.m4a", ["-c:a", "aac", "-b:a", "128k"])
    generar(origen / "onda.wav", [])
(origen / "falso.mp3").write_text("esto no es audio, es texto")
(origen / "notas.txt").write_text("hola")
(origen / "vacio.flac").write_bytes(b"")

print("1. Lista de formatos")
comprobar("el .m4a se acepta al subir", ".m4a" in CANCIONES)
comprobar("el .mp3 y el .wav también", ".mp3" in CANCIONES and ".wav" in CANCIONES)
comprobar("el .txt no es música", ".txt" not in CANCIONES)

print("2. Sin FFmpeg: lo que no es audio se rechaza; el .m4a no entra y avisa")
sin = ingreso.ingresar([origen / "falso.mp3", origen / "notas.txt", origen / "vacio.flac"], destino / "sin", None)
comprobar("el texto disfrazado de mp3 se rechaza", any(n == "falso.mp3" for n, _ in sin.rechazadas), str(sin.rechazadas))
comprobar("el .txt se rechaza por extensión", any(n == "notas.txt" for n, _ in sin.rechazadas))
comprobar("el archivo vacío se rechaza", any(n == "vacio.flac" for n, _ in sin.rechazadas))
comprobar("no entra nada", sin.entraron == [], str(sin.entraron))
if FFMPEG:
    m4a = ingreso.ingresar([origen / "tema raro [HD] en vivo.m4a"], destino / "sin", None)
    comprobar("sin FFmpeg el .m4a no entra y lo dice", m4a.sin_ffmpeg and not m4a.entraron, str(m4a))
    comprobar("el aviso pide instalar FFmpeg", "FFmpeg" in ingreso.resumen(m4a) and "INSTALACIÓN" in ingreso.resumen(m4a))
else:
    print("  OMITIDO: sin FFmpeg no se puede probar el .m4a real")

print("3. Con FFmpeg: el .m4a pasa a mp3, el wav entra y los nombres quedan estándar")
if FFMPEG:
    con = ingreso.ingresar([origen / "Queen - Bohemian Rhapsody (Official Video).mp3", origen / "tema raro [HD] en vivo.m4a",
                            origen / "onda.wav", origen / "falso.mp3"], destino, FFMPEG)
    nombres = sorted(p.name for p in destino.iterdir())
    comprobar("el .m4a queda como mp3", "Tema raro - En vivo.mp3" in nombres, str(nombres))
    comprobar("no queda ningún .m4a", not any(n.endswith(".m4a") for n in nombres), str(nombres))
    comprobar("el nombre estándar quita el vídeo oficial", "Queen - Bohemian Rhapsody.mp3" in nombres, str(nombres))
    comprobar("el wav entra con nombre estándar", "Onda.wav" in nombres, str(nombres))
    comprobar("el falso mp3 no entra", not any("falso" in n for n in nombres))
    comprobar("el informe marca la conversión", con.convertidas == ["tema raro [HD] en vivo.m4a"], str(con.convertidas))
    comprobar("el mp3 convertido se puede leer como audio",
              subprocess.run([FFMPEG, "-v", "error", "-i", str(destino / "Tema raro - En vivo.mp3"), "-f", "null", "-"],
                             capture_output=True).returncode == 0)
    print("4. Una canción que ya está no entra otra vez ni se guarda como «copia»")
    antes = (destino / "Onda.wav").read_bytes()
    again = ingreso.ingresar([origen / "onda.wav"], destino, FFMPEG)
    comprobar("la repetida no entra", again.entraron == [] and again.repetidas == [("onda.wav", "Onda.wav")],
              f"{again.entraron} {again.repetidas}")
    comprobar("no aparece ninguna «copia»", not any("copia" in p.name for p in destino.iterdir()))
    comprobar("el existente no cambia", (destino / "Onda.wav").read_bytes() == antes)
    print("5. El resumen de MILLER")
    texto = ingreso.resumen(con)
    comprobar("dice afirmativo y cuántas entraron", texto.startswith("Afirmativo, señor.") and "Entraron 3" in texto, texto)
    comprobar("dice cuántas se pasaron a mp3", "1 pasada a mp3" in texto, texto)
    comprobar("dice qué no entró", "falso.mp3" in texto, texto)
else:
    print("  OMITIDO: sin FFmpeg no se puede probar la conversión")

print("6. Lo que no entra no deja restos en la biblioteca")
comprobar("la biblioteca sin el falso mp3", not (destino / "falso.mp3").exists())
comprobar("los originales siguen en el origen", (origen / "falso.mp3").is_file() and (origen / "notas.txt").is_file())

shutil.rmtree(BASE, ignore_errors=True)
print("RESULTADO:", "OK" if fallos == 0 else f"{fallos} FALLO(S)")
sys.exit(1 if fallos else 0)
