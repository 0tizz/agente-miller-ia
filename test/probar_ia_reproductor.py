"""MILLER · Prueba de la IA del reproductor: sabe CÓMO se saltó cada canción (al principio, a medias, casi al final,
completa o por cansancio), deja descansar las que le cansan, aparta las que siempre salta, cambia de estilo tras una
racha de saltos y explica por qué eligió cada canción. Reproductor real con pygame simulado, en una carpeta temporal."""
import sys as _sys
import types
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import random
import shutil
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

import configuracion  # noqa: E402
from utilidades import seguridad  # noqa: E402
from audio import sonido  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


ENERGICA = {"v": sonido.VERSION, "energia": .9, "tempo": 160, "brillo": .8, "dinamica": .5}
SUAVE = {"v": sonido.VERSION, "energia": .2, "tempo": 70, "brillo": .2, "dinamica": .2}

base = Path(tempfile.mkdtemp(prefix="miller_ia_rep_"))
rep = None
try:
    seguridad.DIR_SEGURIDAD = base / "seguridad"
    seguridad._clave = None
    configuracion.REPRODUCTOR_ANALIZAR_SONIDO = False
    audios = base / "audios"
    audios.mkdir()
    (base / "datos").mkdir()
    from audio.reproductor import Reproductor
    nombres = [f"Rock{i} - Fuerte {i}" for i in range(5)] + [f"Calma{i} - Suave {i}" for i in range(5)] + ["Querida - De siempre"]
    for n in nombres:
        (audios / f"{n}.mp3").write_bytes(b"ID3" + b"\0" * 2048)
    ruta = {n: audios / f"{n}.mp3" for n in nombres}
    rep = Reproductor(audios, ruta_memoria=base / "datos" / "memoriamusical.json", restaurar_pista=False)
    for n in nombres:
        rep.memoria_musical["sonido"][rep._clave_archivo(ruta[n])] = dict(SUAVE if "Calma" in n else ENERGICA)
    rep.duracion_segundos = lambda: 200.0

    def sonar(nombre, segundos, como="salto"):
        """Suena una canción y se corta a los «segundos» (como lo haría usted al pedir otra)."""
        rep.cancion_actual = ruta[nombre]
        rep._registrar_evento("reproduccion", ruta[nombre], 0)
        rep._calcular_tiempo_actual = lambda: float(segundos)
        rep._registrar_fin_actual(como)

    print("1. Sabe cómo se saltó cada canción")
    sonar("Rock0 - Fuerte 0", 5)
    sonar("Rock1 - Fuerte 1", 90)
    sonar("Rock2 - Fuerte 2", 160)
    sonar("Rock3 - Fuerte 3", 195)
    formas = [rep.registro_de(ruta[f"Rock{i} - Fuerte {i}"]) for i in range(4)]
    comprobar("a los 5 s: al principio", formas[0].get("saltos_inicio") == 1)
    comprobar("a los 90 s: a medias", formas[1].get("saltos_medias") == 1)
    comprobar("a los 160 s: casi al final (no cuenta como salto)", formas[2].get("saltos_tardios") == 1 and not formas[2]["saltos"])
    comprobar("a los 195 s: completa", formas[3]["terminadas"] == 1)
    comprobar("y recuerda el último", rep.ultimo_salto == ("Rock3 - Fuerte 3", "terminada"))
    r = rep.resumen_saltos()
    comprobar("el resumen de la semana lo cuenta por formas",
              (r["inicio"], r["medias"], r["final"], r["terminadas"]) == (1, 1, 1, 1), str(r))
    comprobar("al principio pesa más que a medias, y casi al final casi nada",
              rep._penalizacion_saltos(formas[0]) > rep._penalizacion_saltos(formas[1]) > rep._penalizacion_saltos(formas[2]))

    print("2. Cansancio no es disgusto")
    querida = "Querida - De siempre"
    for _ in range(4):
        sonar(querida, 200, "terminada")
    puntos_antes = rep.registro_de(ruta[querida])["puntuacion"]
    sonar(querida, 4)                                     # la salta al empezar, tras oírla mucho estos días
    rq = rep.registro_de(ruta[querida])
    comprobar("saltar al principio una que suele terminar, y que sonó mucho, es cansancio",
              rq.get("saltos_cansancio") == 1 and not rq.get("saltos_inicio"), str(rq))
    comprobar("no la castiga como si no le gustara", puntos_antes - rq["puntuacion"] < .5)
    comprobar("la deja descansar dos días", rq.get("descanso_hasta", 0) > time.time() + 86400)
    comprobar("el resumen lo dice", "Querida - De siempre" in rep.resumen_saltos()["descansando"])
    sonar("Rock4 - Fuerte 4", 4)
    comprobar("una que no conoce bien, saltada al principio, sí es «al principio»",
              rep.registro_de(ruta["Rock4 - Fuerte 4"]).get("saltos_inicio") == 1)

    print("3. Aparta la que siempre salta al empezar")
    for _ in range(3):
        sonar("Calma4 - Suave 4", 3)
    comprobar("saltada 3 veces al principio y nunca terminada: apartada", rep.apartada(rep.registro_de(ruta["Calma4 - Suave 4"])))
    rep.cancion_actual, rep.historial = None, []
    rep._cola_racha().clear()
    random.seed(3)
    elegidas = [Path(rep._seleccionar_aleatoria()).stem for _ in range(150)]
    comprobar("no la pone por su cuenta", "Calma4 - Suave 4" not in elegidas)
    comprobar("ni la que descansa", elegidas.count(querida) <= 3, f"{elegidas.count(querida)} veces")

    print("4. Racha de saltos: cambia de estilo")
    rep._cola_racha().clear()
    for i in range(3):                                    # salta tres enérgicas seguidas a medias
        sonar(f"Rock{i} - Fuerte {i}", 60)
    rep.cancion_actual = None
    random.seed(5)
    elegidas = [Path(rep._seleccionar_aleatoria()).stem for _ in range(200)]
    suaves = sum("Calma" in e for e in elegidas)
    comprobar("tras saltar varias enérgicas seguidas, elige sobre todo suaves", suaves / len(elegidas) > .7,
              f"{suaves}/{len(elegidas)}")
    comprobar("y explica que cambió de estilo", "cambié de estilo" in " ".join(rep.motivo["razones"]), str(rep.motivo))
    sonar("Calma0 - Suave 0", 200, "terminada")
    comprobar("si oye una entera, la racha se acaba", not rep._racha_actual())

    print("5. Explica por qué eligió cada canción")
    rep.fijar_gusto(ruta["Calma1 - Suave 1"], 1)
    rep._cola_racha().clear()
    rep.motivo = None
    rep.cancion_actual = None
    for _ in range(40):
        elegida = rep._seleccionar_aleatoria()
        if Path(elegida).stem == "Calma1 - Suave 1":
            break
    rep.cancion_actual = elegida
    texto = rep.motivo_actual()
    comprobar("dice sus razones", texto.startswith("Puse «") and " porque " in texto, texto)
    comprobar("la marcada con «me gusta» lo menciona", Path(elegida).stem != "Calma1 - Suave 1" or "me gusta" in texto, texto)
    rep.motivo = None
    comprobar("si la pidió usted, lo dice", rep.motivo_actual().endswith("porque usted la pidió, señor."))
    rep.cola = [ruta["Rock3 - Fuerte 3"]]
    rep.inicializado, rep.cerrado = True, False
    rep.siguiente()
    comprobar("si venía de la cola, lo dice", "estaba en su cola" in (rep.motivo_actual() or ""), rep.motivo_actual())

    print("6. Las órdenes de voz")
    from cerebro.cerebro import Cerebro
    c = Cerebro.__new__(Cerebro)
    for frase, esperada in (("por qué pusiste esta canción", "POR_QUE_CANCION"), ("qué canciones salto", "SALTOS_MUSICA"),
                            ("cómo salto las canciones", "SALTOS_MUSICA")):
        comprobar(f"«{frase}» → {esperada}", c.detectar_intencion(c.normalizar_texto(frase)) == esperada)
    from cerebro.comandos import Comandos
    com = Comandos.__new__(Comandos)
    com.reproductor = rep
    texto = com.saltos_musica()
    comprobar("«qué canciones salto» lo cuenta", "al principio" in texto and "a medias" in texto and "casi al final" in texto, texto)
    comprobar("«por qué pusiste esta» responde", "porque" in com.por_que_cancion())

    print("7. Se guarda y se recupera")
    rep.guardar_memoria_musical(inmediato=True)
    rep2 = Reproductor(audios, ruta_memoria=base / "datos" / "memoriamusical.json", restaurar_pista=False)
    r2 = rep2.registro_de(ruta[querida])
    comprobar("el descanso y las formas de saltar siguen al volver a abrir",
              r2.get("saltos_cansancio") == 1 and r2.get("descanso_hasta", 0) > time.time() and rep2.resumen_saltos()["inicio"] >= 2)
    rep2.cerrar()
finally:
    if rep is not None:
        try:
            rep.cerrar()
        except Exception:
            pass
    shutil.rmtree(base, ignore_errors=True)

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
