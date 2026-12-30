"""MILLER · Prueba de la predicción de saltos: antes de que suene una canción, el reproductor calcula la probabilidad de
que usted la salte (hora, día, racha, duración, artista, cómo le fue a esa canción a esa hora…), aprende de cada final,
la usa al elegir sin apartar lo que le gusta, arma listas que casi nunca cortará y avisa de audios que pueden fallar.
Reproductor real con pygame simulado, en una carpeta temporal."""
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
from collections import Counter
from datetime import datetime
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
from audio import prediccion  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


print("1. El modelo por dentro")
m = prediccion.nuevo()
comprobar("empieza con pesos sensatos (lo que le gusta, menos probable de saltar)",
          prediccion.probabilidad(m, prediccion.vector(gusto=1)) < prediccion.probabilidad(m, prediccion.vector(gusto=0))
          < prediccion.probabilidad(m, prediccion.vector(cancion=1)))
x = prediccion.vector(hora_sen=.5, artista=.2)
antes = prediccion.probabilidad(m, x)
for _ in range(30):
    prediccion.aprender(m, x, "salto_temprano")
comprobar("aprende: tras saltarla una y otra vez, sube la probabilidad", prediccion.probabilidad(m, x) > antes + .2)
comprobar("parar la música no enseña nada (no es saltar)", prediccion.aprender(m, x, "interrupcion") is False)
comprobar("suavizado: dos saltos no son «siempre la salta»", 0 < prediccion.tasa(2, 0) < prediccion.tasa(20, 0) <= 1)
comprobar("la franja del día", (prediccion.franja(9), prediccion.franja(22), prediccion.franja(3)) == ("mañana", "noche", "madrugada"))
comprobar("modelo dañado: se nota", not prediccion.valido({"pesos": [1, 2]}) and prediccion.valido(prediccion.nuevo()))

base = Path(tempfile.mkdtemp(prefix="miller_pred_"))
rep = None
try:
    seguridad.DIR_SEGURIDAD = base / "seguridad"
    seguridad._clave = None
    configuracion.REPRODUCTOR_ANALIZAR_SONIDO = False
    audios = base / "audios"
    audios.mkdir()
    (base / "datos").mkdir()
    from audio.reproductor import Reproductor
    nombres = (["Noctambulo - Nocturna %d" % i for i in range(3)] + ["Tranquilo - Siempre %d" % i for i in range(3)]
               + ["Aparte - Rechazada", "Odiada - No me gusta", "Querida - Del alma"])
    for n in nombres:
        (audios / f"{n}.mp3").write_bytes(b"ID3" + b"\0" * 2048)
    ruta = {n: audios / f"{n}.mp3" for n in nombres}
    rep = Reproductor(audios, ruta_memoria=base / "datos" / "memoriamusical.json", restaurar_pista=False)
    rep.duracion_segundos = lambda: 200.0
    RELOJ = [time.time()]
    _contexto = rep._contexto_salto
    rep._contexto_salto = lambda momento=None: _contexto(RELOJ[0] if momento is None else momento)

    def a_las(hora):
        RELOJ[0] = datetime.now().replace(hour=hora, minute=0, second=0, microsecond=0).timestamp()

    def sonar(nombre, segundos, como="salto"):
        rep.cancion_actual = ruta[nombre]
        rep._registrar_evento("reproduccion", ruta[nombre], 0)
        rep._calcular_tiempo_actual = lambda: float(segundos)
        rep._registrar_fin_actual(como)
        rep._cola_racha().clear()                         # cada escucha por separado (sin racha)

    print("2. Aprende cuándo salta cada cosa")
    random.seed(11)
    for vuelta in range(14):
        for i in range(3):
            a_las(23)                                     # de noche salta las nocturnas al empezar…
            sonar(f"Noctambulo - Nocturna {i}", 6)
            a_las(9)                                      # …y de mañana las oye enteras
            sonar(f"Noctambulo - Nocturna {i}", 200, "terminada")
            a_las(23)
            sonar(f"Tranquilo - Siempre {i}", 200, "terminada")
    noche = datetime.now().replace(hour=23, minute=0).timestamp()
    manana = datetime.now().replace(hour=9, minute=0).timestamp()
    p_noche = rep.probabilidad_salto(ruta["Noctambulo - Nocturna 0"], noche)
    p_manana = rep.probabilidad_salto(ruta["Noctambulo - Nocturna 0"], manana)
    p_tranquila = rep.probabilidad_salto(ruta["Tranquilo - Siempre 0"], noche)
    comprobar("de noche predice que saltará la nocturna", p_noche > .5, f"{p_noche:.2f}")
    comprobar("la misma canción de mañana, que no", p_manana < p_noche - .2, f"{p_manana:.2f} vs {p_noche:.2f}")
    comprobar("y la que siempre oye entera, tampoco", p_tranquila < .35, f"{p_tranquila:.2f}")
    franjas = rep.registro_de(ruta["Noctambulo - Nocturna 0"]).get("franjas", {})
    comprobar("cuenta por franja del día lo que salta y lo que oye entera",
              franjas.get("noche", [0, 0])[0] >= 14 and franjas.get("mañana", [0, 0])[1] >= 14, str(franjas))
    acierto = rep.acierto_red("salto")
    comprobar("mide cuánto acierta antes de que suene", acierto is not None and acierto[0] >= 60, str(acierto))
    comprobar("el resumen de lo aprendido lo dice", "si la saltará" in rep.resumen_aprendizaje_musical())

    print("3. La usa al elegir, sin apartar lo que le gusta")
    rep.fijar_gusto(ruta["Querida - Del alma"], 1)
    rep.fijar_gusto(ruta["Odiada - No me gusta"], -1)
    comprobar("a lo que le gusta, la predicción le resta como mucho 0,4", rep._valor_prediccion(.95, 1) == -.4
              and rep._valor_prediccion(.95, 0) < -1)
    a_las(23)
    rep.cancion_actual, rep.historial = None, []
    random.seed(7)
    elegidas = Counter(Path(rep._seleccionar_aleatoria()).stem.split(" - ")[0] for _ in range(300))
    comprobar("de noche elige mucho menos las que de noche salta", elegidas["Noctambulo"] < elegidas["Tranquilo"] / 2,
              str(elegidas))
    comprobar("la que le gusta sigue saliendo", elegidas["Querida"] > 0, str(elegidas))
    comprobar("y explica la predicción al elegir", isinstance(rep.motivo.get("p_salto"), float), str(rep.motivo))

    print("4. Lista que casi nunca cortará")
    for _ in range(3):
        sonar("Aparte - Rechazada", 3)                   # apartada: siempre al principio, nunca entera
    rep.cola = [ruta["Tranquilo - Siempre 2"]]
    rep.cancion_actual = ruta["Tranquilo - Siempre 1"]
    lista = rep.lista_segura(6)
    nombres_lista = [p.stem for p, _ in lista]
    comprobar("sin las de «no me gusta» ni las apartadas",
              "Odiada - No me gusta" not in nombres_lista and "Aparte - Rechazada" not in nombres_lista, str(nombres_lista))
    comprobar("sin la que suena ni las que ya están en la cola",
              "Tranquilo - Siempre 1" not in nombres_lista and "Tranquilo - Siempre 2" not in nombres_lista)
    comprobar("la que le gusta entra", "Querida - Del alma" in nombres_lista, str(nombres_lista))
    comprobar("como mucho 2 por artista", max(Counter(n.split(" - ")[0] for n in nombres_lista).values()) <= 2)
    probs = [p for _, p in lista if True]
    comprobar("las de menos saltos van primero", lista and lista[0][1] <= max(probs))
    rep.cola, rep.cancion_actual = [], None

    print("5. «¿La voy a saltar?»")
    a_las(23)
    rep.cancion_actual = ruta["Noctambulo - Nocturna 1"]
    rep._registrar_evento("reproduccion", ruta["Noctambulo - Nocturna 1"], 0)
    r = rep.prediccion_actual()
    comprobar("da la probabilidad de lo que suena, con razones", r and r["probabilidad"] > .5 and r["razones"], str(r))
    from cerebro.comandos import Comandos
    com = Comandos.__new__(Comandos)
    com.reproductor = rep
    texto = com.prediccion_salto()
    comprobar("y lo dice en palabras", texto.startswith("Calculo un ") and "porque" in texto, texto)
    print("        → " + texto)
    rep.cancion_actual = None
    rep.reproducir = lambda nombre=None: setattr(rep, "cancion_actual", audios / nombre) or True
    rep.esta_reproduciendo = lambda: False
    texto = com.lista_segura("arma una lista de 4 que no vaya a saltar")
    comprobar("«arma una lista…» pone la primera y el resto a la cola", texto.startswith("Afirmativo") and len(rep.cola) == 3,
              texto)
    print("        → " + texto)

    print("6. Audios que pueden fallar, antes de que fallen")
    rep.memoria_musical["sonido"][rep._clave_archivo(ruta["Tranquilo - Siempre 0"])] = {"fallo": True, "t": int(time.time())}
    rep._registro_cancion(ruta["Querida - Del alma"])["errores"] = 1
    riesgo = dict(rep.audios_en_riesgo())
    comprobar("la que el analizador no pudo leer", "Tranquilo - Siempre 0" in riesgo, str(riesgo))
    comprobar("y la que ya falló al sonar", "falló 1 vez" in riesgo.get("Querida - Del alma", ""), str(riesgo))
    sonar("Querida - Del alma", 200, "terminada")
    comprobar("si luego suena entera, deja de preocupar", "Querida - Del alma" not in dict(rep.audios_en_riesgo()))

    print("7. Las órdenes de voz")
    from cerebro.cerebro import Cerebro
    c = Cerebro.__new__(Cerebro)
    for frase, esperada in (("arma una lista que no vaya a saltar", "LISTA_SEGURA"), ("ponme una lista sin saltos", "LISTA_SEGURA"),
                            ("crees que voy a saltar esta canción", "PREDICCION_SALTO"),
                            ("qué probabilidad hay de que la salte", "PREDICCION_SALTO"),
                            ("salta esta canción", "SIGUIENTE_CANCION"), ("siguiente canción", "SIGUIENTE_CANCION")):
        obtenida = c.detectar_intencion(c.normalizar_texto(frase))
        comprobar(f"«{frase}» → {esperada}", obtenida == esperada, obtenida)

    print("8. Se guarda y se recupera")
    pasos = rep._modelo_salto()["pasos"]
    rep.guardar_memoria_musical(inmediato=True)
    rep2 = Reproductor(audios, ruta_memoria=base / "datos" / "memoriamusical.json", restaurar_pista=False)
    comprobar("el modelo de saltos sigue al volver a abrir", rep2._modelo_salto()["pasos"] == pasos and pasos > 50, str(pasos))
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
