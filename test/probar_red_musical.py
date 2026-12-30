"""MILLER · test.probar_red_musical: LA RED DEL REPRODUCTOR, SUS CONEXIONES Y LO QUE EL ASISTENTE HACE CON ELLA

Con un reproductor real (pygame simulado) en una carpeta TEMPORAL; no toca audios/ ni datos/ reales:
  1. Las recomendaciones nunca traen una canción marcada «no me gusta» y suben las de ♥ (antes no lo miraban).
  2. «Canción favorita» sale de lo que aprendió el reproductor: ♥ primero, luego la red y las escuchas; solo canciones
     que siguen en la biblioteca y nunca una de «no me gusta».
  3. El resumen de lo aprendido incluye la música: escuchas con que se entrenó la red, gustos y artista preferido.
  4. Cuando el agente aparta una copia, lo aprendido de ella (escuchas, ♥) pasa a la canción que se queda.
  5. Al corregirse un nombre, si ya había ficha con el nombre nuevo se suman (no se pisa) y el artista correcto se
     lleva sus escuchas.
  6. El cerebro responde «canción favorita» y el resumen con esa información."""
import sys as _sys
import types
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import shutil
import tempfile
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

from utilidades import seguridad  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


base = Path(tempfile.mkdtemp(prefix="miller_red_"))
try:
    seguridad.DIR_SEGURIDAD = base / "seguridad"
    seguridad._clave = None
    audios = base / "audios"
    audios.mkdir()
    (base / "datos").mkdir()
    nombres = ["Queen - Bohemian Rhapsody", "Queen - Radio Ga Ga", "Shakira - Ojos Asi", "Shakira - Antologia",
               "Juanes - La Camisa Negra", "Juanes - A Dios le Pido"]
    for n in nombres:
        (audios / f"{n}.mp3").write_bytes(b"ID3" + b"\0" * 2048)
    from audio.reproductor import Reproductor
    rep = Reproductor(audios, ruta_memoria=base / "datos" / "memoriamusical.json", restaurar_pista=False)
    ruta = {n: audios / f"{n}.mp3" for n in nombres}

    # Historia de escucha: Queen se termina siempre; Juanes se salta.
    for _ in range(4):
        rep._registrar_evento("reproduccion", ruta["Queen - Radio Ga Ga"], 10)
        rep._registrar_evento("terminada", ruta["Queen - Radio Ga Ga"], 200)
    for _ in range(3):
        rep._registrar_evento("reproduccion", ruta["Juanes - La Camisa Negra"], 5)
        rep._registrar_evento("salto", ruta["Juanes - La Camisa Negra"], 5)
    rep.fijar_gusto(ruta["Shakira - Ojos Asi"], 1)
    rep.fijar_gusto(ruta["Juanes - A Dios le Pido"], -1)

    print("1. Recomendaciones")
    vistas = set()
    for _ in range(30):
        vistas.update(p.stem for p in rep.recomendar_canciones(limite=6))
    comprobar("nunca recomienda una de «no me gusta»", "Juanes - A Dios le Pido" not in vistas, str(vistas))
    primeras = [rep.recomendar_canciones(limite=1)[0].stem for _ in range(20)]
    comprobar("la de ♥ sale arriba casi siempre", primeras.count("Shakira - Ojos Asi") >= 15, str(primeras))

    print("2. Canción favorita")
    fav = rep.favoritas(3)
    comprobar("la de ♥ va primera", fav[:1] == ["Shakira - Ojos Asi"], str(fav))
    comprobar("después, la que siempre termina", fav[1:2] == ["Queen - Radio Ga Ga"], str(fav))
    comprobar("la que se salta y la de «no me gusta» no son favoritas",
              "Juanes - La Camisa Negra" not in fav and "Juanes - A Dios le Pido" not in fav, str(fav))
    ruta["Queen - Radio Ga Ga"].rename(base / "fuera.mp3")
    comprobar("una canción que ya no está en la biblioteca no se nombra", "Queen - Radio Ga Ga" not in rep.favoritas(3),
              str(rep.favoritas(3)))
    (base / "fuera.mp3").rename(ruta["Queen - Radio Ga Ga"])

    print("3. Resumen de lo aprendido")
    resumen = rep.resumen_aprendizaje_musical()
    comprobar("dice con cuántas escuchas se entrenó la red", "Red musical entrenada con" in resumen, resumen)
    comprobar("dice cuántas le gustan y cuántas no", "1 canciones le gustan y 1 no" in resumen, resumen)
    comprobar("dice el artista preferido", "artista preferido: Queen" in resumen, resumen)

    print("4. Lo aprendido de una copia pasa a la que se queda")
    copia = audios / "Queen - Radio Ga Ga - copia.mp3"
    copia.write_bytes(b"ID3" + b"\0" * 2048)
    for _ in range(2):
        rep._registrar_evento("reproduccion", copia, 10)
    rep.fijar_gusto(copia, 1)
    antes = rep.registro_de(ruta["Queen - Radio Ga Ga"]).get("reproducciones")
    comprobar("fusionar devuelve True", rep.fusionar_aprendizaje(copia, ruta["Queen - Radio Ga Ga"]))
    despues = rep.registro_de(ruta["Queen - Radio Ga Ga"])
    comprobar("las escuchas se suman", despues.get("reproducciones") == antes + 2, f"{antes} -> {despues.get('reproducciones')}")
    comprobar("el ♥ pasa a la que se queda", rep.gusto_de(ruta["Queen - Radio Ga Ga"]) == 1)
    comprobar("la ficha de la copia desaparece", not rep.registro_de(copia))
    comprobar("sin ficha que pasar, no hace nada", not rep.fusionar_aprendizaje(copia, ruta["Queen - Radio Ga Ga"]))

    print("5. Corregir un nombre no pierde lo aprendido")
    mal = audios / "radio ga ga queen live.mp3"                  # sin « - »: el artista estimado sale mal («radio»)
    mal.write_bytes(b"ID3" + b"\0" * 2048)
    artistas_antes = dict(rep.memoria_musical["artistas"].get("queen", {}))
    for _ in range(3):
        rep._registrar_evento("reproduccion", mal, 10)
    comprobar("antes de corregir, las escuchas van a «radio»", rep.memoria_musical["artistas"].get("radio", {}).get("reproducciones") == 3)
    nuevo = audios / "Queen - Radio Ga Ga En Vivo.mp3"
    comprobar("renombra", rep.renombrar_cancion(mal, nuevo))
    comprobar("la ficha va con el nombre nuevo", rep.registro_de(nuevo).get("reproducciones") == 3)
    artistas = rep.memoria_musical["artistas"]
    comprobar("el artista equivocado («radio») ya no tiene esas escuchas", "radio" not in artistas,
              str(list(artistas)))
    comprobar("el artista correcto se lleva las escuchas",
              artistas.get("queen", {}).get("reproducciones", 0) >= artistas_antes.get("reproducciones", 0) + 3,
              f"{artistas_antes} -> {artistas.get('queen')}")
    otra = audios / "Queen - Radio Ga Ga En Vivo (2).mp3"
    otra.write_bytes(b"ID3" + b"\0" * 2048)
    rep._registrar_evento("reproduccion", otra, 10)
    nuevo.rename(base / "aparte.mp3")                         # deja libre el nombre para renombrar la otra encima
    rep.renombrar_cancion(otra, nuevo)
    comprobar("si ya había ficha con ese nombre, se suman", rep.registro_de(nuevo).get("reproducciones") == 4,
              str(rep.registro_de(nuevo).get("reproducciones")))

    print("6. El cerebro responde con lo aprendido")
    from cerebro.cerebro import Cerebro
    cer = Cerebro.__new__(Cerebro)
    cer.comandos = types.SimpleNamespace(reproductor=rep)
    comprobar("_aprendizaje_musical da las favoritas del reproductor",
              cer._aprendizaje_musical("favoritas", []) == rep.favoritas() and rep.favoritas(), str(rep.favoritas()))
    comprobar("y el resumen musical", cer._aprendizaje_musical("resumen_aprendizaje_musical", "").startswith("Red musical"))
    sin = Cerebro.__new__(Cerebro)
    sin.comandos = types.SimpleNamespace(reproductor=None)
    comprobar("sin reproductor, responde lo de siempre", sin._aprendizaje_musical("favoritas", []) == [])
    rep.cerrar() if hasattr(rep, "cerrar") else None
finally:
    shutil.rmtree(base, ignore_errors=True)

print("TODO OK" if not fallos else f"{len(fallos)} FALLO(S)")
if fallos:
    raise SystemExit(1)
