"""MILLER · test.probar_caratulas: CARÁTULAS Y NUEVOS ICONOS DE LA TARJETA

Trabaja en una carpeta TEMPORAL; no toca audios/ ni datos/ reales. El catálogo de internet se SIMULA (no sale a la red).
  1. Nombre → artista y título (sin los invitados «ft.»); clave estable de la canción.
  2. Solo se acepta un resultado del catálogo si el artista coincide.
  3. La carátula que trae el archivo sale en PNG del tamaño pedido; sin carátula, None.
  4. pedir(): la busca en otro hilo, la guarda en la caché y la segunda vez responde al momento; una canción sin
     carátula se recuerda («.sin») y no se vuelve a buscar.
  5. Internet simulado: trae la portada si el artista coincide, no si es de otro; si el catálogo pide calma (429) no se
     marca como «sin carátula» y se reintenta.
  6. Tarjeta (necesita pantalla: xvfb-run): + y papelera junto al corazón; − al entrar en la cola; los iconos llaman a
     sus acciones; la carátula se pinta a la izquierda."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import io
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError

from audio import caratula as c

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


FFMPEG = shutil.which("ffmpeg")
base = Path(tempfile.mkdtemp(prefix="miller_caratulas_"))
try:
    print("1. Nombres")
    comprobar("artista y título", c.artista_y_titulo("Adele - Skyfall.mp3") == ("Adele", "Skyfall"))
    comprobar("sin invitados", c.artista_y_titulo("Aventura - Ella y Yo ft. Don Omar.mp3") == ("Aventura", "Ella y Yo"))
    comprobar("sin guion: solo título", c.artista_y_titulo("Cali Pachanguero.mp3") == (None, "Cali Pachanguero"))
    comprobar("clave estable", c.clave(base / "a" / "X - Y.mp3") == c.clave(base / "b" / "X - Y.mp3"))

    print("2. Coincidencia con el catálogo")
    comprobar("mismo artista", c.coincide("AC-DC", "Back In Black", {"artistName": "AC/DC"}))
    comprobar("artista con varios nombres", c.coincide("Bob Marley & The Wailers", "Could You Be Loved",
                                                       {"artistName": "Bob Marley & The Wailers"}))
    comprobar("otro artista: no", not c.coincide("Adele", "Skyfall", {"artistName": "Glee Cast"}))
    comprobar("sin artista: por el título", c.coincide(None, "Cali Pachanguero", {"trackName": "Cali Pachanguero"}))

    if not FFMPEG:
        print("  (sin ffmpeg: se saltan las partes 3 a 5)")
    else:
        print("3. Carátula del archivo")
        subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=300x200", "-frames:v", "1",
                        str(base / "portada.jpg")], check=True)
        subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine=d=3", "-f", "mp3", str(base / "Sin - Portada.mp3")], check=True)
        subprocess.run([FFMPEG, "-v", "error", "-i", str(base / "Sin - Portada.mp3"), "-i", str(base / "portada.jpg"),
                        "-map", "0:a", "-map", "1:v", "-c", "copy", "-id3v2_version", "3",
                        str(base / "Con - Portada.mp3")], check=True)
        car = c.Caratulas(base / "cache", FFMPEG, internet=False, tam=40)
        png = car.de_archivo(base / "Con - Portada.mp3")
        comprobar("sale un PNG", bool(png) and png.startswith(b"\x89PNG"))
        ancho = int.from_bytes(png[16:20], "big") if png else 0
        alto = int.from_bytes(png[20:24], "big") if png else 0
        comprobar("cuadrado del tamaño pedido", (ancho, alto) == (40, 40), f"{ancho}x{alto}")
        comprobar("sin carátula: None", car.de_archivo(base / "Sin - Portada.mp3") is None)

        print("4. Pedir, caché y «sin carátula»")
        llegadas = []
        r1 = car.pedir(base / "Con - Portada.mp3", lambda r, p: llegadas.append((r.name, p)))
        r2 = car.pedir(base / "Sin - Portada.mp3", lambda r, p: llegadas.append((r.name, p)))
        limite = time.time() + 15
        while len(llegadas) < 2 and time.time() < limite:
            time.sleep(.1)
        comprobar("la primera vez no se sabe aún", r1 is None and r2 is None)
        comprobar("llegan las dos desde el hilo", sorted(n for n, _ in llegadas) == ["Con - Portada.mp3", "Sin - Portada.mp3"])
        comprobar("la que tiene trae su PNG", dict(llegadas).get("Con - Portada.mp3", b"").startswith(b"\x89PNG"))
        comprobar("la segunda vez responde al momento", (car.pedir(base / "Con - Portada.mp3", None) or b"").startswith(b"\x89PNG"))
        comprobar("sin carátula: se recuerda", car.pedir(base / "Sin - Portada.mp3", None) == b"")

        print("5. Internet simulado")
        foto = (base / "portada.jpg").read_bytes()
        respuestas = []

        class _Respuesta(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def urlopen_falso(peticion, timeout=None):
            url = peticion.full_url
            if "itunes.apple.com/search" in url:
                respuesta = respuestas.pop(0)
                if isinstance(respuesta, Exception):
                    raise respuesta
                return _Respuesta(json.dumps(respuesta).encode())
            assert "mzstatic.com" in url, url
            return _Respuesta(foto)
        c.urlopen, c.ESPERA_INTERNET = urlopen_falso, 0
        red = c.Caratulas(base / "cache_red", FFMPEG, internet=True, tam=40)
        imagen = "https://is1-ssl.mzstatic.com/image/thumb/x/100x100bb.jpg"
        respuestas.append({"results": [{"artistName": "Otro", "artworkUrl100": imagen},
                                       {"artistName": "Adele", "artworkUrl100": imagen}]})
        comprobar("trae la del artista correcto", (red.de_internet(base / "Adele - Skyfall.mp3") or b"").startswith(b"\x89PNG"))
        respuestas.append({"results": [{"artistName": "Glee Cast", "artworkUrl100": imagen}]})
        comprobar("de otro artista: ninguna", red.de_internet(base / "Adele - Skyfall.mp3") is None)
        respuestas.append({"results": [{"artistName": "Adele", "artworkUrl100": "https://malo.example.com/x.jpg"}]})
        comprobar("imagen fuera del catálogo: se rechaza", red.de_internet(base / "Adele - Skyfall.mp3") is None)
        respuestas.append(HTTPError("https://itunes.apple.com/search", 429, "calma", {}, None))
        png, sin_red = red._obtener(base / "Sin - Portada.mp3")
        comprobar("429: se reintenta más tarde, sin marcarla", png is None and sin_red and red.conocida(base / "Sin - Portada.mp3") is None)

    print("6. La tarjeta")
    try:
        import tkinter as tk
        raiz = tk.Tk()
    except Exception as error:
        raiz = None
        print(f"  (sin pantalla: se salta la tarjeta: {error})")
    if raiz is not None:
        from interfaz import entorno as t
        from interfaz.tema import TEMA
        hechas = []
        acc = {k: (lambda *a, k=k: hechas.append(k)) for k in ("reproducir", "cola", "papelera", "abrir", "doble",
                                                               "seleccionar", "menu", "me_gusta")}
        e = {"nombre": "Adele - Skyfall.mp3", "ruta": base / "Adele - Skyfall.mp3", "carpeta": False}
        marco = t.crear_tarjeta(tk, raiz, e, {}, TEMA, ("DejaVu Sans", 10), acc)
        marco.pack(fill="x")
        raiz.geometry("520x120")
        raiz.update()
        cola = marco.partes.get("cola")
        comprobar("icono + junto al corazón", cola is not None and cola.cget("text") == "+")
        hermanos = cola.master.pack_slaves()
        papelera = next((w for w in hermanos if isinstance(w, tk.Canvas)), None)
        comprobar("papelera dibujada como icono", papelera is not None and len(papelera.find_all()) >= 4)
        corazon = marco.partes.get("me_gusta")
        comprobar("orden: corazón, papelera y + a su izquierda",
                  corazon.winfo_x() > papelera.winfo_x() > cola.winfo_x(), f"{cola.winfo_x()} {papelera.winfo_x()} {corazon.winfo_x()}")
        t.actualizar_tarjeta(marco, {"en_cola": 3})
        comprobar("en la cola pasa a −, en ámbar", cola.cget("text") == "−" and cola.cget("fg") == TEMA["AMBAR"])
        t.actualizar_tarjeta(marco, {"en_cola": None})
        comprobar("y vuelve a +", cola.cget("text") == "+")
        cola.event_generate("<Button-1>", x=3, y=3)
        papelera.event_generate("<Button-1>", x=5, y=5)
        raiz.update()
        comprobar("los iconos llaman a cola y papelera", hechas[:2] == ["cola", "papelera"], str(hechas))
        botones = [w.cget("text") for w in marco.interior.winfo_children()[-1].winfo_children()[-1].winfo_children()]
        comprobar("abajo queda Reproducir", botones == ["Reproducir"], str(botones))
        if FFMPEG:
            png = c.Caratulas(base / "c2", FFMPEG, tam=56).de_archivo(base / "Con - Portada.mp3")
            comprobar("la carátula se pinta", marco.poner_caratula(png) is True)
        comprobar("sin carátula se queda la nota", marco.poner_caratula(None) is False)
        carpeta = t.crear_tarjeta(tk, raiz, {"nombre": "Discos", "ruta": base, "carpeta": True}, {}, TEMA, ("DejaVu Sans", 10), acc)
        comprobar("una carpeta no lleva iconos ni carátula", "cola" not in carpeta.partes and carpeta.poner_caratula(b"x") is False)
        raiz.destroy()
finally:
    shutil.rmtree(base, ignore_errors=True)

print("\nTODO OK" if not fallos else f"\n{len(fallos)} FALLOS: {fallos}")
_sys.exit(1 if fallos else 0)
