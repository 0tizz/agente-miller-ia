"""MILLER · test.probar_aprendizaje_real: LAS CUATRO MEJORAS DE APRENDIZAJE DEL REPRODUCTOR

Con un reproductor real (pygame simulado) en una carpeta TEMPORAL; no toca audios/ ni datos/ reales:
  1. Sonido: ffmpeg mide energía, tempo, brillo y dinámica; un tono continuo no tiene tempo.
  2. La red del sonido generaliza: si termina las canciones enérgicas y salta las suaves, una canción enérgica que
     nunca ha sonado sube por encima de una suave que tampoco ha sonado.
  3. Momento: la misma red aprende que de mañana quiere una cosa y de noche otra, y lo dice en el resumen.
  4. Saltos con matiz: a los 5 s es un rechazo fuerte, a la mitad uno normal, cerca del final casi nada, y al 90 %
     cuenta como terminada.
  5. Transiciones: aprende qué canción va bien detrás de cuál a partir de lo que pasa al cambiar de una a otra.
  6. Acierto: antes de aprender anota si habría adivinado; el resumen da el porcentaje.
  7. Renombrar conserva el sonido; apartar una copia lo olvida; todo se guarda y se recupera; una memoria antigua sin
     estos campos se carga sin perder nada.
  8. El análisis en segundo plano mide las canciones de la biblioteca y se detiene al cerrar."""
import sys as _sys
import types
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import json
import os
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

import configuracion  # noqa: E402
from utilidades import seguridad  # noqa: E402
from audio import sonido  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


FFMPEG = shutil.which("ffmpeg")
ENERGICA = {"v": sonido.VERSION, "energia": .85, "tempo": 150, "brillo": .75, "dinamica": .4}
SUAVE = {"v": sonido.VERSION, "energia": .25, "tempo": 75, "brillo": .2, "dinamica": .3}

base = Path(tempfile.mkdtemp(prefix="miller_aprende_"))
reproductores = []
try:
    seguridad.DIR_SEGURIDAD = base / "seguridad"
    seguridad._clave = None
    configuracion.REPRODUCTOR_ANALIZAR_SONIDO = False         # la biblioteca falsa no se analiza (se prueba aparte)
    audios = base / "audios"
    audios.mkdir()
    (base / "datos").mkdir()
    from audio.reproductor import Reproductor

    print("1. Medir el sonido")
    if FFMPEG:
        muestras = base / "muestras"
        muestras.mkdir()
        subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine=f=220:d=50", "-af", "volume=0.3",
                        "-f", "mp3", str(muestras / "tono.mp3")], check=True)
        subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "anoisesrc=d=50:c=pink:a=0.5", "-af",
                        "volume='if(lt(mod(t,0.4286),0.06),1,0.08)':eval=frame", "-f", "mp3",
                        str(muestras / "golpes140.mp3")], check=True)
        tono, golpes = sonido.analizar(muestras / "tono.mp3", FFMPEG), sonido.analizar(muestras / "golpes140.mp3", FFMPEG)
        comprobar("un tono continuo no tiene tempo", tono and tono["tempo"] is None, str(tono))
        comprobar("pulsos a 140 por minuto dan tempo ~140", golpes and abs((golpes["tempo"] or 0) - 140) <= 8, str(golpes))
        comprobar("el ruido con golpes es más brillante que un tono grave", golpes["brillo"] > tono["brillo"] + .3)
        comprobar("rasgos entre 0 y 1 para la red", all(0 <= v <= 1 for v in sonido.caracteristicas(golpes)))
    else:
        print("  (sin ffmpeg en este equipo: se salta la medición real)")
    comprobar("archivo ilegible: None, sin romper", sonido.analizar(base / "no_existe.mp3", FFMPEG or "ffmpeg") is None)

    nombres = [f"Banda{i} - Energica {i}" for i in range(6)] + [f"Grupo{i} - Suave {i}" for i in range(6)] \
        + ["Nueva - Energica sin oir", "Otra - Suave sin oir"]
    for n in nombres:
        (audios / f"{n}.mp3").write_bytes(b"ID3" + b"\0" * 2048)
    ruta = {n: audios / f"{n}.mp3" for n in nombres}
    rep = Reproductor(audios, ruta_memoria=base / "datos" / "memoriamusical.json", restaurar_pista=False)
    reproductores.append(rep)
    for n in nombres:
        rep.memoria_musical["sonido"][rep._clave_archivo(ruta[n])] = dict(ENERGICA if "Energica" in n else SUAVE)

    print("2. La red del sonido generaliza a canciones nunca oídas")
    nueva_e, nueva_s = ruta["Nueva - Energica sin oir"], ruta["Otra - Suave sin oir"]
    antes = rep._afinidad_sonido(nueva_e) - rep._afinidad_sonido(nueva_s)
    for _ in range(25):
        for i in range(6):
            rep._registrar_evento("reproduccion", ruta[f"Banda{i} - Energica {i}"], 0)
            rep._registrar_evento("terminada", ruta[f"Banda{i} - Energica {i}"], 200)
            rep._registrar_evento("reproduccion", ruta[f"Grupo{i} - Suave {i}"], 0)
            rep._registrar_evento("salto_temprano", ruta[f"Grupo{i} - Suave {i}"], 4)
    despues = rep._afinidad_sonido(nueva_e) - rep._afinidad_sonido(nueva_s)
    comprobar("la enérgica sin oír vale más que la suave sin oír", despues > .3 and despues > antes + .3,
              f"antes {antes:.2f}, después {despues:.2f}")
    orden = [p.stem for p in rep.recomendar_canciones(limite=len(nombres))]
    comprobar("y la recomienda antes", orden.index("Nueva - Energica sin oir") < orden.index("Otra - Suave sin oir"), str(orden))
    comprobar("una canción sin analizar no suma ni resta", rep._afinidad_sonido(audios / "nada.mp3") == 0.0)

    print("3. Gustos según el momento")
    rep2 = Reproductor(audios, ruta_memoria=base / "datos" / "momento.json", restaurar_pista=False)
    reproductores.append(rep2)
    rep2.memoria_musical["sonido"] = json.loads(json.dumps(rep.memoria_musical["sonido"]))
    contexto_real = sonido.contexto
    try:
        for _ in range(30):
            for hora, quiere in ((9, "Energica"), (22, "Suave")):
                sonido.contexto = lambda momento=None, h=hora: sonido.contexto_hora(h)
                for i in range(6):
                    for n in (f"Banda{i} - Energica {i}", f"Grupo{i} - Suave {i}"):
                        rep2._registrar_evento("terminada" if quiere in n else "salto_temprano", ruta[n], 100)
    finally:
        sonido.contexto = contexto_real
    manana = rep2._afinidad_sonido(nueva_e, sonido.contexto_hora(9)) - rep2._afinidad_sonido(nueva_s, sonido.contexto_hora(9))
    noche = rep2._afinidad_sonido(nueva_e, sonido.contexto_hora(22)) - rep2._afinidad_sonido(nueva_s, sonido.contexto_hora(22))
    comprobar("de mañana prefiere la enérgica", manana > .2, f"{manana:.2f}")
    comprobar("de noche prefiere la suave", noche < -.2, f"{noche:.2f}")
    comprobar("el resumen lo dice", "de mañana prefiere música enérgica y de noche más suave" in rep2.resumen_aprendizaje_musical(),
              rep2.resumen_aprendizaje_musical())

    print("4. Saltos con matiz")
    rep.duracion_segundos = lambda: 200.0
    clases = [rep._clase_de_salto(s) for s in (5, 60, 150, 185)]
    comprobar("5 s temprano, 60 s normal, 150 s tardío, 185 s terminada",
              clases == ["salto_temprano", "salto", "salto_tardio", "terminada"], str(clases))
    rep.duracion_segundos = lambda: None
    comprobar("sin duración: por los segundos", [rep._clase_de_salto(s) for s in (5, 60)] == ["salto_temprano", "salto"])
    rep.duracion_segundos = lambda: 200.0
    r_t, r_n, r_l = (rep._registro_cancion(audios / f"{x}.mp3") for x in ("salto_t", "salto_n", "salto_l"))
    rep._registrar_evento("salto_temprano", audios / "salto_t.mp3", 5)
    rep._registrar_evento("salto", audios / "salto_n.mp3", 60)
    rep._registrar_evento("salto_tardio", audios / "salto_l.mp3", 150)
    comprobar("el temprano resta más que el normal y el tardío casi nada",
              r_t["puntuacion"] < r_n["puntuacion"] < r_l["puntuacion"] < 0 and r_l["puntuacion"] > -.5,
              f'{r_t["puntuacion"]} {r_n["puntuacion"]} {r_l["puntuacion"]}')
    comprobar("el tardío no cuenta como salto", r_l["saltos"] == 0 and r_l.get("saltos_tardios") == 1 and r_t["saltos"] == 1)
    rep.cancion_actual = ruta["Banda0 - Energica 0"]
    rep._calcular_tiempo_actual = lambda: 190.0
    antes_fin = rep._registro_cancion(rep.cancion_actual)["terminadas"]
    rep._registrar_fin_actual("salto")
    comprobar("saltar al 95 % cuenta como terminada", rep._registro_cancion(rep.cancion_actual)["terminadas"] == antes_fin + 1)
    del rep._calcular_tiempo_actual

    print("5. Qué va bien detrás de qué")
    a, b, c = ruta["Banda1 - Energica 1"], ruta["Banda2 - Energica 2"], ruta["Grupo3 - Suave 3"]
    for _ in range(3):
        rep._reproducir_archivo(a)
        rep._reproducir_archivo(b)                       # a se salta: b empieza «detrás de a»
        rep._registrar_fin_actual("terminada")           # b se oye entera: a → b va bien
        rep.reproduciendo = False
        rep._reproducir_archivo(c)                       # sigue c justo después
        rep._reproducir_archivo(a)                       # c se salta a los pocos segundos: b → c va mal
    ab, bc = rep._afinidad_transicion(a, b), rep._afinidad_transicion(b, c)
    comprobar("a → b aprendida como buena", ab > .3, f"{ab:.2f}")
    comprobar("b → c aprendida como mala", bc < -.3, f"{bc:.2f}")
    comprobar("sin experiencia: 0", rep._afinidad_transicion(c, b) == 0.0 or rep._afinidad_transicion(nueva_s, nueva_e) == 0.0)
    comprobar("los artistas también aprenden (Banda1 → Banda2)",
              "banda1>banda2" in rep.memoria_musical["transiciones"]["artistas"], str(list(rep.memoria_musical["transiciones"]["artistas"])[:5]))
    rep.reproduciendo, rep.pausado = True, True
    rep._ultimo_fin = -1e9
    rep._reproducir_archivo(c)
    comprobar("tras una pausa larga no se aprende transición", rep._transicion is None)

    print("6. Acierto medido antes de aprender")
    acierto = rep.acierto_red()
    comprobar("hay porcentaje de acierto", acierto is not None and acierto[1] >= 10, str(acierto))
    comprobar("y es alto con gustos claros", acierto and acierto[0] >= 70, str(acierto))
    resumen = rep.resumen_aprendizaje_musical()
    for trozo in ("acierta el", "conoce el sonido de", "pasos de una canción a otra"):
        comprobar(f"el resumen dice «{trozo}»", trozo in resumen, resumen)

    print("7. Renombrar, apartar copias, guardar y recuperar")
    vieja, nueva = ruta["Grupo5 - Suave 5"], audios / "Grupo5 - Suave Cinco.mp3"
    rep.cancion_actual = None
    comprobar("renombrar funciona", rep.renombrar_cancion(vieja, nueva))
    comprobar("el sonido pasa al nombre nuevo", rep._rasgos_de(nueva) is not None and rep._rasgos_de(vieja) is None)
    rep.fusionar_aprendizaje(ruta["Grupo4 - Suave 4"], ruta["Grupo3 - Suave 3"])
    comprobar("la copia apartada olvida su sonido", rep._rasgos_de(ruta["Grupo4 - Suave 4"]) is None)
    pasos_sonido = rep.memoria_musical["modelo_sonido"]["pasos"]
    rep.guardar_memoria_musical(inmediato=True)
    otro = Reproductor(audios, ruta_memoria=base / "datos" / "memoriamusical.json", restaurar_pista=False)
    reproductores.append(otro)
    comprobar("la red del sonido se recupera", otro.memoria_musical["modelo_sonido"]["pasos"] == pasos_sonido)
    comprobar("las transiciones se recuperan", otro._afinidad_transicion(a, b) > .3)
    comprobar("el acierto se recupera", otro.acierto_red() == rep.acierto_red())
    antigua = base / "datos" / "antigua.json"
    vieja_mem = {k: v for k, v in rep.memoria_musical.items() if k not in ("modelo_sonido", "sonido", "transiciones", "acierto")}
    seguridad.escribir_json(antigua, vieja_mem)
    carga = Reproductor(audios, ruta_memoria=antigua, restaurar_pista=False)
    reproductores.append(carga)
    comprobar("memoria antigua: conserva la red y las escuchas",
              carga.memoria_musical["modelo"]["pasos"] == rep.memoria_musical["modelo"]["pasos"]
              and len(carga.memoria_musical["canciones"]) == len(rep.memoria_musical["canciones"]))
    comprobar("memoria antigua: crea lo nuevo vacío",
              carga.memoria_musical["sonido"] == {} and carga.memoria_musical["transiciones"] == {"canciones": {}, "artistas": {}})

    print("8. Análisis de la biblioteca en segundo plano")
    if FFMPEG:
        biblio = base / "biblio"
        biblio.mkdir()
        for nombre in ("tono.mp3", "golpes140.mp3"):
            shutil.copy(muestras / nombre, biblio / nombre)
            os.utime(biblio / nombre, (time.time() - 600, time.time() - 600))
        configuracion.REPRODUCTOR_ANALIZAR_SONIDO, configuracion.REPRODUCTOR_ESPERA_ANALISIS = True, 0
        fondo = Reproductor(biblio, ruta_memoria=base / "datos" / "fondo.json", restaurar_pista=False)
        reproductores.append(fondo)
        limite = time.time() + 20
        while time.time() < limite and len(fondo.memoria_musical["sonido"]) < 2:
            time.sleep(.3)
        comprobar("analiza las canciones de la biblioteca", len(fondo.memoria_musical["sonido"]) == 2,
                  str(fondo.memoria_musical["sonido"]))
        fondo.cerrar()
        hilos = [h for h in __import__("threading").enumerate() if h.name == "MILLER-SonidoBiblioteca" and h.is_alive()]
        time.sleep(2)
        hilos = [h for h in hilos if h.is_alive()]
        comprobar("el análisis se detiene al cerrar", not hilos)
    else:
        print("  (sin ffmpeg: se salta)")
finally:
    for r in reproductores:
        try:
            r.cerrar()
        except Exception:
            pass
    shutil.rmtree(base, ignore_errors=True)

print("\nTODO OK" if not fallos else f"\n{len(fallos)} FALLOS: {fallos}")
_sys.exit(1 if fallos else 0)
