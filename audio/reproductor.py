"""MILLER · Reproductor de audio 3.6."""
from pathlib import Path
from difflib import SequenceMatcher
from collections import Counter, deque
import json, math, os, random, re, threading, time
import pygame
from .fade_controller import FadeController
from . import sonido
from . import prediccion
try:
    import configuracion
except ImportError:                                   # pruebas sueltas del reproductor
    configuracion = None
from utilidades import texto as texto_comun
from utilidades.formatos import REPRODUCIBLES, buscar_ffmpeg, opciones_proceso
try:
    from utilidades import seguridad
except Exception:
    seguridad = None
class Reproductor:
    EXTENSIONES_AUDIO = REPRODUCIBLES          # audio/formatos.py: el mismo criterio que el supervisor y la subida
    VOLUMEN_MINIMO, VOLUMEN_MAXIMO, VOLUMEN_INICIAL = 0.0, 1.0, 0.8
    INCREMENTO_VOLUMEN = 0.10
    MAX_HISTORIAL, CANCIONES_RECIENTES_A_EVITAR = 20, 5
    INTERVALO_MONITOR, UMBRAL_BUSQUEDA_APROXIMADA = 0.25, 0.45
    DURACION_FADE_IN, DURACION_FADE_OUT = 2.0, 1.2
    # Cuando usted cambia o detiene la canción, el fundido de salida es corto: MILLER responde sin hacerle esperar.
    # (El de entrada va siempre en segundo plano.)
    DURACION_FADE_OUT_ORDEN = 0.5
    DURACION_FADE_VOLUMEN = 0.9          # subir / bajar volumen con fundido
    VERSION_MEMORIA_MUSICAL, MAX_CANCIONES_RECIENTES = 4, 50
    ENTRADAS_RED, NEURONAS_OCULTAS = 8, 12
    ENTRADAS_SONIDO, NEURONAS_SONIDO = 15, 8         # red del sonido: 4 rasgos + hora (2) + fin de semana + 8 cruces
    MAX_TRANSICIONES_CANCIONES, MAX_TRANSICIONES_ARTISTAS = 3000, 1500
    VENTANA_ACIERTO = 200                            # el acierto se mide sobre las últimas tantas escuchas
    # Lo que enseña cada cosa que usted hace: (objetivo de la red, confianza). Un salto pesa según cuánto la oyó.
    # Cómo se saltó (lo clasifica _clase_de_salto por la parte que oyó):
    #   salto_temprano = al principio (no le apetecía o no le gusta) · salto = a medias · salto_tardio = casi al final
    #   (le gustaba; solo quería otra) · terminada = completa · salto_cansancio = al principio, pero es una que suele
    #   terminar y ha sonado mucho estos días: está cansado de ella, no es que no le guste (la deja descansar).
    OBJETIVOS = {"terminada": (.88, 1), "reproduccion": (.58, .25), "salto": (.12, .8), "salto_temprano": (.04, 1),
                 "salto_tardio": (.45, .3), "salto_cansancio": (.55, .2), "interrupcion": (.32, .35), "me gusta": (.98, 1),
                 "like": (.98, 1),
                 "favorita": (.98, 1), "favorito": (.98, 1), "no me gusta": (.02, 1), "dislike": (.02, 1), "rechazo": (.02, 1)}
    ETIQUETAS_ACIERTO = {"terminada": 1, "salto": 0, "salto_temprano": 0}    # lo que sirve para medir si acierta
    PESO_TRANSICION = {"terminada": (1, 0), "salto_tardio": (.3, 0), "salto": (0, .7), "salto_temprano": (0, 1),
                       "salto_cansancio": (0, .3)}
    NOMBRE_SALTO = {"salto_temprano": "al principio", "salto": "a medias", "salto_tardio": "casi al final",
                    "salto_cansancio": "por cansancio", "terminada": "completa"}
    DESCANSO_CANSANCIO_S = 2 * 86400        # una canción de la que está cansado descansa 2 días
    RACHA_S = 600                           # saltos seguidos dentro de 10 min: no le apetece ese estilo ahora
    APARTADA_SALTOS = 3                     # saltada al principio 3 veces sin terminarla nunca: no la pone solo
    TASA_APRENDIZAJE, DECAY_ADAM, DECAY_ADAM_CUADRADO, EPSILON_ADAM = 0.008, 0.9, 0.999, 1e-8
    ESPERA_COPIA_INICIO = 3.0                    # al empezar una canción cuya copia ecualizada aún se crea (máx. s)

    def __init__(self, carpeta_audios, ruta_memoria=None, restaurar_pista=True):
        self.carpeta = Path(carpeta_audios)
        self.canciones, self.cola, self.historial = [], [], []
        self.cancion_actual, self.indice_actual, self._indice_historial = None, -1, -1
        self.reproduciendo = self.pausado = False
        self.volumen = self.VOLUMEN_INICIAL
        self._volumen_antes_silencio = self.VOLUMEN_INICIAL
        self.modo_aleatorio = self.modo_repetir = False
        self.tiempo_inicio, self.tiempo_acumulado = None, 0.0
        self.inicializado = self.cerrado = False
        self._lock = threading.RLock()
        self._lock_disco = threading.Lock()
        self._monitor_activo, self._monitor_hilo = False, None
        self._procesando_fin, self._inicio_monotono = False, None
        self.ruta_memoria = Path(ruta_memoria) if ruta_memoria else self.carpeta.parent / "datos" / "memoriamusical.json"
        self.memoria_musical = self._cargar_memoria_musical()
        self._cambios_memoria = 0
        self._estado_guardado = self.memoria_musical.get("estado_reproductor", {})
        self._pista_pendiente = None             # restauración aplazada hasta continuar_al_iniciar()
        self.ecualizador = None                  # utilidades/ecualizador.py (lo conecta Comandos)
        self.fuente_actual = None                # archivo que suena de verdad (original o copia ecualizada)
        self._cambios_pedidos = set()            # canciones cuyo cambio de ecualización pidió el usuario
        self._restaurar_pista_al_crear = bool(restaurar_pista)
        self._ganancia = 1.0                     # nivelado: factor de la canción que suena (1 = tal cual)
        self._salida = None                      # crossfade: (canción, desde s, PCM, formato) preparado para su final
        self._preparando_salida = None
        self._anticipado = None                  # canción cuyo final ya se adelantó (no se repite)
        self._fin_natural = False                # el cambio de canción lo pidió el final, no usted
        self._canal_salida = None
        self._racha = deque()                    # (instante, canción) de los saltos seguidos recientes
        self.motivo = None                       # por qué eligió la canción que suena (la última elegida por él)
        self.ultimo_salto = None                 # (nombre, forma) del último salto
        self._inicializar_audio()
        self.fade_controller = FadeController(self._leer_volumen, self._poner_volumen)
        self.actualizar_lista()
        self._restaurar_estado()
        if self.inicializado:
            self._iniciar_monitor()
            self._iniciar_analisis()
    @staticmethod
    def _numero(valor, defecto=0.0):
        try:
            n = float(valor)
            return n if math.isfinite(n) else defecto
        except (TypeError, ValueError):
            return defecto
    @classmethod
    def _modelo_nuevo(cls, n=None, h=None, semilla=7341):
        rng = random.Random(semilla)
        h, n = h or cls.NEURONAS_OCULTAS, n or cls.ENTRADAS_RED
        return {
            "arquitectura": [n, h, 1],
            "wi": [[rng.uniform(-.18, .18) for _ in range(n)] for _ in range(h)],
            "bh": [0.0] * h,
            "wo": [rng.uniform(-.18, .18) for _ in range(h)],
            "bo": 0.0, "pasos": 0,
            "adam": {
                "m_wi": [[0.0] * n for _ in range(h)],
                "v_wi": [[0.0] * n for _ in range(h)],
                "m_bh": [0.0] * h, "v_bh": [0.0] * h,
                "m_wo": [0.0] * h, "v_wo": [0.0] * h,
                "m_bo": 0.0, "v_bo": 0.0
            }
        }
    def _memoria_base(self):
        return {
            "version": self.VERSION_MEMORIA_MUSICAL, "canciones": {},
            "artistas": {}, "generos": {}, "recientes": [],
            "preferencias": {"likes": 0, "dislikes": 0}, "sesiones": 0,
            "modelo": self._modelo_nuevo(), "estado_reproductor": {},
            "modelo_sonido": self._modelo_sonido_nuevo(), "sonido": {},
            "transiciones": {"canciones": {}, "artistas": {}}, "acierto": {},
            "modelo_salto": prediccion.nuevo(),
            "actualizada": time.time()
        }
    @classmethod
    def _modelo_sonido_nuevo(cls):
        return cls._modelo_nuevo(cls.ENTRADAS_SONIDO, cls.NEURONAS_SONIDO, 9157)
    @classmethod
    def _modelo_valido(cls, m, n=None, h=None):
        try:
            h, n, a = h or cls.NEURONAS_OCULTAS, n or cls.ENTRADAS_RED, m["adam"]
            return (
                len(m["wi"]) == h and all(len(r) == n for r in m["wi"])
                and len(m["bh"]) == h and len(m["wo"]) == h
                and all(len(a[k]) == h for k in ("m_bh", "v_bh", "m_wo", "v_wo"))
                and len(a["m_wi"]) == h and len(a["v_wi"]) == h
                and all(len(r) == n for r in a["m_wi"] + a["v_wi"])
            )
        except (TypeError, KeyError, IndexError):
            return False
    def _cargar_memoria_musical(self):
        base = self._memoria_base()
        try:
            if not self.ruta_memoria.exists():
                return base
            if seguridad is not None:
                datos = seguridad.leer_json(self.ruta_memoria, None)
            else:
                with self.ruta_memoria.open(encoding="utf-8") as f:
                    datos = json.load(f)
            if not isinstance(datos, dict):
                return base
            datos = datos.get("memoria_musical", datos)
            if not isinstance(datos, dict):
                return base
            base.update(datos)
            for k in ("canciones", "artistas", "generos", "preferencias"):
                if not isinstance(base.get(k), dict):
                    base[k] = {}
            if not isinstance(base.get("recientes"), list):
                base["recientes"] = []
            base["recientes"] = base["recientes"][-self.MAX_CANCIONES_RECIENTES:]
            if not isinstance(base.get("estado_reproductor"), dict):
                base["estado_reproductor"] = {}
            base.pop("eventos", None)
            if not self._modelo_valido(base.get("modelo")):
                base["modelo"] = self._modelo_nuevo()
            if not self._modelo_valido(base.get("modelo_sonido"), self.ENTRADAS_SONIDO, self.NEURONAS_SONIDO):
                base["modelo_sonido"] = self._modelo_sonido_nuevo()
            if not prediccion.valido(base.get("modelo_salto")):
                base["modelo_salto"] = prediccion.nuevo()
            for k in ("sonido", "acierto"):
                if not isinstance(base.get(k), dict):
                    base[k] = {}
            t = base.get("transiciones") if isinstance(base.get("transiciones"), dict) else {}
            base["transiciones"] = {g: {k: v for k, v in (t.get(g) or {}).items()
                                        if isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) for x in v)}
                                    for g in ("canciones", "artistas")}
            for r in base["canciones"].values():
                if isinstance(r, dict):
                    r.pop("tokens", None)
                    r.pop("ruta", None)
            base["version"] = self.VERSION_MEMORIA_MUSICAL
            return base
        except (OSError, json.JSONDecodeError, TypeError) as e:
            print(f"[ AUDIO/IA ] No se pudo leer memoria musical: {e}")
            return base
    def _crear_estado_persistente(self):
        pendiente = getattr(self, "_pista_pendiente", None)
        if pendiente and self.cancion_actual is None:      # se cerró antes de continuar: no perder la canción
            return dict(self._estado_guardado or {}, cancion_actual=str(Path(pendiente[0]).resolve()),
                        posicion_segundos=round(pendiente[1], 2), guardado=int(time.time()))
        return {
            "cancion_actual": str(self.cancion_actual.resolve()) if self.cancion_actual else None,
            "posicion_segundos": round(self._calcular_tiempo_actual(), 2),
            "reproduciendo": bool(self.reproduciendo), "pausado": bool(self.pausado),
            "volumen": round(float(self.volumen), 4),
            "volumen_antes_silencio": round(float(getattr(self, "_volumen_antes_silencio", self.VOLUMEN_INICIAL)), 4),
            "aleatorio": bool(self.modo_aleatorio), "repetir": bool(self.modo_repetir),
            "cola": [str(p.resolve()) for p in self.cola],
            "historial": [str(p.resolve()) for p in self.historial[-self.MAX_HISTORIAL:]],
            "indice_historial": self._indice_historial, "guardado": int(time.time())
        }
    RETRASO_GUARDADO = 4.0               # s: varios cambios seguidos (cambio de canción) = una sola escritura
    def guardar_memoria_musical(self, inmediato=False):
        """Guarda la memoria musical SIN frenar la reproducción: se agrupa y se escribe en segundo plano."""
        if inmediato:
            return self._guardar_ahora()
        with self._lock:
            self._cambios_memoria = getattr(self, "_cambios_memoria", 0) + 1
            if getattr(self, "_guardado_programado", False):
                return True
            self._guardado_programado = True
        def diferido():
            time.sleep(self.RETRASO_GUARDADO)
            self._guardado_programado = False
            if not self.cerrado:
                self._guardar_ahora()
        threading.Thread(target=diferido, daemon=True, name="MILLER-GuardarMusica").start()
        return True
    def _guardar_ahora(self):
        with self._lock:                                  # bajo el candado solo se toma una copia (rápido)
            temporal = None
            try:
                self.ruta_memoria.parent.mkdir(parents=True, exist_ok=True)
                self.memoria_musical["actualizada"] = int(time.time())
                self.memoria_musical["recientes"] = self.memoria_musical.get("recientes", [])[-self.MAX_CANCIONES_RECIENTES:]
                self.memoria_musical.pop("eventos", None)
                self.memoria_musical["estado_reproductor"] = self._crear_estado_persistente()
                copia = json.loads(json.dumps(self.memoria_musical, allow_nan=False)) if seguridad is not None else None
                self._cambios_memoria = 0
            except (OSError, TypeError, ValueError) as e:
                print(f"[ AUDIO ] Error preparando la memoria musical: {e}")
                return False
        if copia is not None:                             # el disco (firma, fsync) fuera del candado
            try:
                with self._lock_disco:
                    return bool(seguridad.escribir_json(self.ruta_memoria, copia, sincronizar=True))
            except (OSError, TypeError, ValueError) as e:
                print(f"[ AUDIO ] Error guardando memoria musical: {e}")
                return False
        with self._lock:
            try:
                temporal = self.ruta_memoria.with_name(self.ruta_memoria.name + ".tmp")
                with temporal.open("w", encoding="utf-8") as f:
                    json.dump(self.memoria_musical, f, ensure_ascii=False, indent=2, allow_nan=False)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(temporal, self.ruta_memoria)
                self._cambios_memoria = 0
                return True
            except (OSError, TypeError, ValueError) as e:
                print(f"[ AUDIO ] Error guardando memoria musical: {e}")
                try:
                    if temporal and temporal.exists():
                        temporal.unlink()
                except OSError:
                    pass
                return False
    @staticmethod
    def _clave_archivo(archivo):
        return texto_comun.clave_ruta(archivo)
    _texto_busqueda = staticmethod(texto_comun.busqueda)
    def _metadatos_archivo(self, archivo):
        if " - " in Path(archivo).stem:                       # nombre estándar: el artista va delante
            return {"nombre": Path(archivo).stem,
                    "artista_estimado": self._texto_busqueda(Path(archivo).stem.split(" - ")[0]) or "desconocido"}
        nombre = self._texto_busqueda(Path(archivo).stem)
        palabras = [p for p in nombre.split() if len(p) > 1]
        ignorar = {"official", "video", "audio", "lyrics", "letra", "visualizer", "remix", "live", "version", "hd", "4k"}
        limpias = [p for p in palabras if p not in ignorar]
        return {"nombre": Path(archivo).stem, "artista_estimado": limpias[0] if len(limpias) > 1 else "desconocido"}
    def _restaurar_estado(self):
        e = self._estado_guardado
        if not isinstance(e, dict):
            return
        self.volumen = max(0.0, min(1.0, self._numero(e.get("volumen"), self.VOLUMEN_INICIAL)))
        self._volumen_antes_silencio = max(0.01, min(1.0, self._numero(e.get("volumen_antes_silencio"), self.volumen or self.VOLUMEN_INICIAL)))
        self.modo_aleatorio, self.modo_repetir = bool(e.get("aleatorio", False)), bool(e.get("repetir", False))
        self.cola = [Path(p) for p in e.get("cola", []) if isinstance(p, str) and Path(p).is_file() and Path(p).suffix.lower() in self.EXTENSIONES_AUDIO]
        self.historial = [Path(p) for p in e.get("historial", []) if isinstance(p, str) and Path(p).is_file()][-self.MAX_HISTORIAL:]
        try:
            self._indice_historial = max(-1, min(len(self.historial) - 1, int(e.get("indice_historial", len(self.historial) - 1))))
        except (TypeError, ValueError):
            self._indice_historial = len(self.historial) - 1
        ruta = e.get("cancion_actual")
        archivo = Path(ruta) if isinstance(ruta, str) else None
        if (archivo and archivo.is_file() and archivo.suffix.lower() in self.EXTENSIONES_AUDIO and self.inicializado
                and not self._restaurar_pista_al_crear):
            self._pista_pendiente = (archivo, max(0.0, self._numero(e.get("posicion_segundos"))))
            try:
                self._poner_volumen(0.0)
            except pygame.error:
                pass
        elif archivo and archivo.is_file() and archivo.suffix.lower() in self.EXTENSIONES_AUDIO and self.inicializado:
            self._restaurar_pista(archivo, max(0.0, self._numero(e.get("posicion_segundos"))), bool(e.get("reproduciendo")), bool(e.get("pausado")))
        else:
            try:
                self._poner_volumen(0.0)
            except pygame.error:
                pass
    def _restaurar_pista(self, archivo, posicion, estaba_reproduciendo, estaba_pausado):
        try:
            self.fade_controller.cancelar()
            pygame.mixer.music.stop()
            fuente = self._fuente(archivo)
            pygame.mixer.music.load(str(fuente))
            self.fuente_actual = fuente
            self._ganancia = self._ganancia_de(archivo)
            self._poner_volumen(0.0)
            pygame.mixer.music.play()
            if posicion > 0:
                try:
                    pygame.mixer.music.set_pos(posicion)
                except (pygame.error, AttributeError):
                    pygame.mixer.music.stop()
                    pygame.mixer.music.play(start=posicion)
            self.cancion_actual = archivo
            try:
                self.indice_actual = self.canciones.index(archivo)
            except ValueError:
                self.indice_actual = -1
            self.tiempo_acumulado = posicion
            self._inicio_monotono = time.monotonic()
            activa = bool(estaba_reproduciendo and not estaba_pausado)
            self.tiempo_inicio = time.time() if activa else None
            self.reproduciendo, self.pausado = bool(estaba_reproduciendo or estaba_pausado), not activa
            if self.pausado:
                pygame.mixer.music.pause()
            else:
                self._fundido_volumen(self.volumen, self.DURACION_FADE_IN)
            print(f"[ AUDIO ] ♻ Estado restaurado: {archivo.name} ({int(posicion)} s).")
            return True
        except Exception as e:
            self.cancion_actual = None
            self.reproduciendo = self.pausado = False
            self.tiempo_inicio, self.tiempo_acumulado = None, 0.0
            try:
                pygame.mixer.music.stop()
                self._poner_volumen(self.volumen)
            except Exception:
                pass
            print(f"[ AUDIO ] No se pudo restaurar la pista: {e}")
            return False
    @staticmethod
    def _sigmoide(v):
        v = max(-30.0, min(30.0, float(v)))
        return 1.0 / (1.0 + math.exp(-v))
    def _caracteristicas_musicales(self, r):
        rep = max(0, self._numero(r.get("reproducciones")))
        fin, saltos, inter = (max(0, self._numero(r.get(k))) for k in ("terminadas", "saltos", "interrupciones"))
        escuchados, puntos = max(0, self._numero(r.get("segundos_escuchados"))), self._numero(r.get("puntuacion"))
        total = max(1, fin + saltos + inter)
        pref = str(r.get("preferencia_explicita", ""))
        like = 1 if pref in {"me gusta", "like", "favorita", "favorito"} else -1 if pref in {"no me gusta", "dislike", "rechazo"} else 0
        ultima = max(0, self._numero(r.get("ultima_reproduccion")))
        dias = max(0, time.time() - ultima) / 86400 if ultima else 365
        return [min(1, math.log1p(rep) / 6), min(1, fin / total), min(1, saltos / total),
                min(1, inter / total), min(1, math.log1p(escuchados) / 11),
                max(-1, min(1, puntos / 12)), like, min(1, dias / 90)]
    @classmethod
    def _pasada(cls, m, x):
        h = [math.tanh(sum(w * v for w, v in zip(fila, x)) + b) for fila, b in zip(m["wi"], m["bh"])]
        return x, h, cls._sigmoide(sum(w * v for w, v in zip(m["wo"], h)) + m["bo"])
    def _pasada_red(self, registro, modelo=None):
        return self._pasada(modelo or self.memoria_musical["modelo"], self._caracteristicas_musicales(registro))
    def _predecir_afinidad_red(self, registro):
        m = self.memoria_musical.get("modelo")
        if not self._modelo_valido(m):
            m = self.memoria_musical["modelo"] = self._modelo_nuevo()
        return max(-1, min(1, (self._pasada_red(registro, m)[2] - .5) * 2))
    def _entrenar_red(self, registro, tipo):
        if tipo not in self.OBJETIVOS:
            return
        m = self.memoria_musical["modelo"]
        if not self._modelo_valido(m):
            m = self.memoria_musical["modelo"] = self._modelo_nuevo()
        self._ajustar_modelo(m, self._caracteristicas_musicales(registro), *self.OBJETIVOS[tipo])
    def _ajustar_modelo(self, m, x, objetivo, confianza):
        """Un paso de aprendizaje (Adam) de una red pequeña hacia el objetivo, con la fuerza que da la confianza."""
        x, h, y = self._pasada(m, x)
        error = max(-1, min(1, (objetivo - y) * confianza))
        wo, gwo, gbo = m["wo"][:], [], error
        gwo = [error * v for v in h]
        gh = [error * wo[i] * (1 - h[i] * h[i]) for i in range(len(h))]
        gwi = [[gh[i] * x[j] for j in range(len(x))] for i in range(len(h))]
        grad = gwo + [gbo] + gh + [v for fila in gwi for v in fila]
        norma = math.sqrt(sum(v * v for v in grad)) or 1
        escala = min(1, 2 / norma)
        gwi = [[v * escala for v in fila] for fila in gwi]
        gh, gwo, gbo = [v * escala for v in gh], [v * escala for v in gwo], gbo * escala
        a, paso = m["adam"], int(m.get("pasos", 0)) + 1
        b1, b2 = self.DECAY_ADAM, self.DECAY_ADAM_CUADRADO
        def upd(p, g, mk, vk, idx=None):
            if idx is None:
                oldm, oldv = a[mk], a[vk]
            elif isinstance(idx, tuple):
                oldm, oldv = a[mk][idx[0]][idx[1]], a[vk][idx[0]][idx[1]]
            else:
                oldm, oldv = a[mk][idx], a[vk][idx]
            mm, vv = b1 * oldm + (1 - b1) * g, b2 * oldv + (1 - b2) * g * g
            if idx is None:
                a[mk], a[vk] = mm, vv
            elif isinstance(idx, tuple):
                a[mk][idx[0]][idx[1]], a[vk][idx[0]][idx[1]] = mm, vv
            else:
                a[mk][idx], a[vk][idx] = mm, vv
            mc, vc = mm / (1 - b1 ** paso), vv / (1 - b2 ** paso)
            return max(-5, min(5, p + self.TASA_APRENDIZAJE * mc / (math.sqrt(vc) + self.EPSILON_ADAM)))
        for i in range(len(h)):
            for j in range(len(x)):
                m["wi"][i][j] = upd(m["wi"][i][j], gwi[i][j], "m_wi", "v_wi", (i, j))
            m["bh"][i] = upd(m["bh"][i], gh[i], "m_bh", "v_bh", i)
            m["wo"][i] = upd(m["wo"][i], gwo[i], "m_wo", "v_wo", i)
        m["bo"] = upd(m["bo"], gbo, "m_bo", "v_bo")
        m["pasos"] = paso
    # ------------------------------------------------ red del sonido: qué suena y a qué hora le gusta
    def _rasgos_de(self, archivo):
        v = (self.memoria_musical.get("sonido") or {}).get(self._clave_archivo(archivo))
        return sonido.caracteristicas(v)
    @staticmethod
    def _vector_sonido(rasgos, ctx):
        """Rasgos, momento y sus cruces (energía × hora…): así la red aprende «enérgica de mañana, suave de noche»."""
        return rasgos + ctx + [(r - .5) * c for r in rasgos for c in ctx[:2]]
    def _entrada_sonido(self, archivo, ctx=None):
        rasgos = self._rasgos_de(archivo)
        return self._vector_sonido(rasgos, ctx if ctx is not None else sonido.contexto()) if rasgos else None
    def _modelo_sonido(self):
        m = self.memoria_musical.get("modelo_sonido")
        if not self._modelo_valido(m, self.ENTRADAS_SONIDO, self.NEURONAS_SONIDO):
            m = self.memoria_musical["modelo_sonido"] = self._modelo_sonido_nuevo()
        return m
    def _afinidad_sonido(self, archivo, ctx=None):
        """-1 a 1: cuánto le gustaría esta canción por cómo suena, a esta hora. 0 si aún no se ha analizado."""
        x = self._entrada_sonido(archivo, ctx)
        return max(-1, min(1, (self._pasada(self._modelo_sonido(), x)[2] - .5) * 2)) if x else 0.0
    def _entrenar_sonido(self, archivo, tipo):
        x = self._entrada_sonido(archivo)
        if x and tipo in self.OBJETIVOS:
            self._ajustar_modelo(self._modelo_sonido(), x, *self.OBJETIVOS[tipo])
    @staticmethod
    def _peso_sonido(rep):
        return .4 + 1.6 / math.sqrt(1 + rep)          # pesa más cuanto menos la conoce: una canción nueva vive de su sonido
    def _preferencia_por_momento(self):
        """Lo que la red del sonido aprendió de la hora, en palabras. "" si aún no hay diferencia clara."""
        m = self._modelo_sonido()
        if int(m.get("pasos", 0)) < 30:
            return ""
        energica, suave = [.85, .75, .7, .4], [.25, .3, .25, .3]
        def gusto(rasgos, hora):
            return self._pasada(m, self._vector_sonido(rasgos, sonido.contexto_hora(hora)))[2]
        manana, noche = gusto(energica, 9) - gusto(suave, 9), gusto(energica, 22) - gusto(suave, 22)
        if manana > .05 and noche < -.05:
            return "de mañana prefiere música enérgica y de noche más suave"
        if manana < -.05 and noche > .05:
            return "de mañana prefiere música suave y de noche más enérgica"
        if manana > .05 and noche > .05:
            return "prefiere música enérgica a cualquier hora"
        if manana < -.05 and noche < -.05:
            return "prefiere música suave a cualquier hora"
        return ""
    # ------------------------------------------------ acierto: ¿la red adivina lo que usted hará?
    def _anotar_acierto(self, cual, probabilidad, etiqueta):
        a = self.memoria_musical.setdefault("acierto", {})
        a[cual] = (str(a.get(cual, "")) + ("1" if (probabilidad >= .5) == bool(etiqueta) else "0"))[-self.VENTANA_ACIERTO:]
    def acierto_red(self, cual="red"):
        """(porcentaje, escuchas medidas) de las últimas escuchas, o None si aún hay menos de 10."""
        marcas = str((self.memoria_musical.get("acierto") or {}).get(cual, ""))
        if len(marcas) < 10:
            return None
        return round(100 * marcas.count("1") / len(marcas)), len(marcas)
    # ------------------------------------------------ transiciones: qué va bien después de qué
    def _aprender_transicion(self, archivo, tipo):
        previa, peso = getattr(self, "_transicion", None), self.PESO_TRANSICION.get(tipo)
        if not previa or peso is None or self.cancion_actual is None \
                or self._clave_archivo(archivo) != self._clave_archivo(self.cancion_actual):
            return
        self._transicion = None                          # cada paso de una canción a otra se aprende una sola vez
        clave, artista, ahora = self._clave_archivo(archivo), self.artista_de(archivo), int(time.time())
        tablas = self.memoria_musical.setdefault("transiciones", {})
        pares = [("canciones", f"{previa[0]}>{clave}", self.MAX_TRANSICIONES_CANCIONES)]
        if "desconocido" not in (previa[1], artista):
            pares.append(("artistas", f"{previa[1]}>{artista}", self.MAX_TRANSICIONES_ARTISTAS))
        for grupo, llave, tope in pares:
            tabla = tablas.setdefault(grupo, {})
            bien, mal, _ = tabla.get(llave) or (0, 0, 0)
            tabla[llave] = [round(bien + peso[0], 2), round(mal + peso[1], 2), ahora]
            if len(tabla) > tope:
                for vieja in sorted(tabla, key=lambda k: tabla[k][2])[:len(tabla) - tope]:
                    tabla.pop(vieja, None)
    def _afinidad_transicion(self, desde, hacia):
        """-1 a 1: qué tal le suele sentar «hacia» justo después de «desde». 0 si no hay experiencia."""
        if desde is None or hacia is None:
            return 0.0
        tablas = self.memoria_musical.get("transiciones") or {}
        def nota(grupo, llave):
            v = (tablas.get(grupo) or {}).get(llave)
            return (v[0] - v[1]) / (v[0] + v[1] + 2) if v else None
        c = nota("canciones", f"{self._clave_archivo(desde)}>{self._clave_archivo(hacia)}")
        a1, a2 = self.artista_de(desde), self.artista_de(hacia)
        a = None if "desconocido" in (a1, a2) else nota("artistas", f"{a1}>{a2}")
        if c is None and a is None:
            return 0.0
        if c is None or a is None:
            return a if c is None else c
        return .65 * c + .35 * a
    def _clase_de_salto(self, segundos):
        """Saltar a los 5 s no es lo mismo que a los 3 min: el salto se clasifica por la parte que oyó."""
        b = self.bordes_de(self.cancion_actual)
        if b:                                    # sin contar los silencios del principio y del final
            total = max(1.0, float(b.get("fin") or b["dur"]) - float(b.get("inicio") or 0))
            segundos = max(0.0, segundos - float(b.get("inicio") or 0))
        else:
            try:
                total = self.duracion_segundos()
            except Exception:
                total = None
        parte = segundos / total if total else None
        if parte is not None and parte >= .9:
            return "terminada"
        if parte is not None and parte >= .6:
            return "salto_tardio"
        if segundos < 15 or (parte is not None and parte < .15):
            return "salto_temprano"
        return "salto"
    # ------------------------------------------------ análisis del sonido de la biblioteca, en segundo plano
    def _iniciar_analisis(self):
        if not getattr(configuracion, "REPRODUCTOR_ANALIZAR_SONIDO", True) or not self._ruta_ffmpeg():
            return
        self._parar_analisis = threading.Event()
        threading.Thread(target=self._analizar_biblioteca, daemon=True, name="MILLER-SonidoBiblioteca").start()
    def _pendiente_de_analisis(self):
        ahora = time.time()
        with self._lock:
            hechas = self.memoria_musical.get("sonido") or {}
            orden = ([self.cancion_actual] if self.cancion_actual else []) + list(self.cola) + list(self.canciones)
            for p in orden:
                if not any(self._falta_analizar(hechas.get(self._clave_archivo(p)), ahora)):
                    continue
                try:
                    if ahora - Path(p).stat().st_mtime < 60:      # recién llegada: el agente aún puede renombrarla
                        continue
                except OSError:
                    continue
                return p
        return None
    @staticmethod
    def _falta_analizar(v, ahora):
        """(faltan los rasgos, faltan los bordes) de una canción."""
        v = v if isinstance(v, dict) else {}
        reciente = lambda d: d.get("fallo") and ahora - d.get("t", 0) < 7 * 86400
        if reciente(v):                                       # ffmpeg no pudo leerla hace poco: se deja
            return False, False
        b = v.get("bordes")
        bordes_ok = isinstance(b, dict) and (b.get("vb") == sonido.VERSION_BORDES or reciente(b))
        return v.get("v") != sonido.VERSION, not bordes_ok
    def _olvidar_sonidos_ausentes(self):
        with self._lock:
            hechas = self.memoria_musical.get("sonido") or {}
            vivas = {self._clave_archivo(p) for p in self.canciones} | set(self.memoria_musical.get("canciones") or {})
            for k in [k for k in hechas if k not in vivas]:
                hechas.pop(k, None)
    def _analizar_biblioteca(self):
        parar = self._parar_analisis
        if parar.wait(float(getattr(configuracion, "REPRODUCTOR_ESPERA_ANALISIS", 20))):
            return
        sin_guardar = 0
        while not parar.is_set() and not self.cerrado:
            pista = self._pendiente_de_analisis()
            if pista is None:
                if sin_guardar:
                    self._olvidar_sonidos_ausentes()
                    self.guardar_memoria_musical()
                    sin_guardar = 0
                if parar.wait(120):
                    return
                try:
                    self.actualizar_lista()
                except Exception:
                    pass
                continue
            clave = self._clave_archivo(pista)
            with self._lock:
                previa = dict((self.memoria_musical.get("sonido") or {}).get(clave) or {})
            falta_rasgos, falta_bordes = self._falta_analizar(previa, time.time())
            entrada = previa
            if falta_rasgos:
                entrada = dict(sonido.analizar(pista, self._ffmpeg) or {"fallo": True, "t": int(time.time())})
                if "bordes" in previa:
                    entrada["bordes"] = previa["bordes"]
            if falta_bordes and not entrada.get("fallo"):
                entrada["bordes"] = sonido.bordes(pista, self._ffmpeg) or {"fallo": True, "t": int(time.time())}
            with self._lock:
                actual = (self.memoria_musical.get("sonido") or {}).get(clave) or {}
                if isinstance(actual.get("bordes"), dict) and "bordes" not in entrada:
                    entrada["bordes"] = actual["bordes"]           # medidos mientras tanto al empezar a sonar
                self.memoria_musical.setdefault("sonido", {})[clave] = entrada
            sin_guardar += 1
            if sin_guardar >= 10:
                self.guardar_memoria_musical()
                sin_guardar = 0
            if parar.wait(1.5):
                return
    def _registro_cancion(self, archivo):
        clave = self._clave_archivo(archivo)
        canciones = self.memoria_musical.setdefault("canciones", {})
        r = canciones.setdefault(clave, {
            "nombre": Path(archivo).name, "reproducciones": 0, "terminadas": 0,
            "saltos": 0, "interrupciones": 0, "segundos_escuchados": 0.0,
            "segundos_ultima_sesion": 0.0, "ultima_reproduccion": 0,
            "ultima_interaccion": 0,
            "artista_estimado": self._metadatos_archivo(archivo)["artista_estimado"],
            "puntuacion": 0.0
        })
        for k in ("reproducciones", "terminadas", "saltos", "interrupciones", "segundos_escuchados", "puntuacion"):
            r.setdefault(k, 0)
        r.setdefault("artista_estimado", self._metadatos_archivo(archivo)["artista_estimado"])
        return r
    def _registrar_evento(self, tipo, archivo=None, segundos=0):
        if archivo is None:
            return
        with self._lock:
            r, ahora = self._registro_cancion(archivo), time.time()
            salto = self._foto_salto(archivo, tipo)          # antes de tocar la ficha: lo que se sabía al empezar
            etiqueta = self.ETIQUETAS_ACIERTO.get(tipo)
            if etiqueta is not None:                     # antes de aprender: ¿lo habría adivinado?
                p_red = self._pasada_red(r)[2]
                x = self._entrada_sonido(archivo)
                p_son = self._pasada(self._modelo_sonido(), x)[2] if x else None
                self._anotar_acierto("red", p_red if p_son is None else (p_red + p_son) / 2, etiqueta)
                if p_son is not None:
                    self._anotar_acierto("sonido", p_son, etiqueta)
            segundos = max(0, self._numero(segundos))
            r["ultima_interaccion"], r["segundos_ultima_sesion"] = ahora, segundos
            r["segundos_escuchados"] = self._numero(r.get("segundos_escuchados")) + segundos
            if tipo == "reproduccion":
                r["reproducciones"] += 1
                r["ultima_reproduccion"] = ahora
            elif tipo in {"terminada", "salto", "salto_temprano", "interrupcion"}:
                r[{"terminada": "terminadas", "salto": "saltos", "salto_temprano": "saltos",
                   "interrupcion": "interrupciones"}[tipo]] += 1
            if tipo in self.CAMPO_SALTO:                 # y cuántas veces de cada forma
                campo = self.CAMPO_SALTO[tipo]
                r[campo] = int(self._numero(r.get(campo))) + 1
            if tipo == "salto_cansancio":                # la deja descansar en vez de aprender que no le gusta
                r["descanso_hasta"] = int(ahora + self.DESCANSO_CANSANCIO_S)
            if tipo in ("salto", "salto_temprano"):
                self._cola_racha().append((time.monotonic(), self._clave_archivo(archivo)))
            elif tipo in ("terminada", "salto_tardio"):
                self._cola_racha().clear()                      # si escucha una entera, la racha de saltos se acaba
            if tipo in self.PESO_TRANSICION or tipo == "interrupcion":
                self._ultimo_fin = time.monotonic()
            pesos = {"reproduccion": .15, "terminada": 1, "salto": -1.25, "salto_temprano": -1.8,
                     "salto_tardio": -.15, "salto_cansancio": -.2, "interrupcion": -.25}
            r["puntuacion"] = max(-20, min(100, self._numero(r.get("puntuacion")) + pesos.get(tipo, 0)))
            artista = r.get("artista_estimado", "desconocido")
            ar = self.memoria_musical.setdefault("artistas", {}).setdefault(artista, {"reproducciones": 0, "terminadas": 0, "saltos": 0, "puntuacion": 0})
            for campo, ev in (("reproducciones", "reproduccion"), ("terminadas", "terminada"), ("saltos", "salto"),
                              ("saltos", "salto_temprano")):
                if tipo == ev:
                    ar[campo] = int(ar.get(campo, 0)) + 1
            ar["puntuacion"] = max(-100, min(500, self._numero(ar.get("puntuacion")) + pesos.get(tipo, 0)))
            if tipo == "reproduccion":
                rec = self.memoria_musical.setdefault("recientes", [])
                rec.append({"ruta": self._clave_archivo(archivo), "nombre": Path(archivo).name, "tiempo": int(ahora)})
                del rec[:-self.MAX_CANCIONES_RECIENTES]
            self._registrar_diario(tipo, archivo, segundos, artista)
            if salto is not None:
                self._aprender_salto(salto, tipo, r, ar)
            if tipo == "terminada":
                r.pop("errores", None)                       # sonó entera: el fallo de antes ya no preocupa
            self._entrenar_red(r, tipo)
            self._entrenar_sonido(archivo, tipo)
            self._aprender_transicion(archivo, tipo)
            self.guardar_memoria_musical()
    NIVEL_POR_DEFECTO = 0.15                     # RMS típico de una canción si aún no se ha medido
    def nivel_cancion_actual(self):
        """Volumen real (RMS 0-1) de la canción que suena, medido una vez y guardado en la memoria musical."""
        actual = self.cancion_actual
        if actual is None:
            return None
        r = (self.memoria_musical.get("canciones") or {}).get(self._clave_archivo(actual)) or {}
        try:
            return float(r["rms"]) * (self._ganancia or 1.0)        # el que se oye, ya nivelado
        except (KeyError, TypeError, ValueError):
            return None
    def posicion_segundos(self):
        """Segundos reproducidos de la canción actual. Solo lectura: no toma el candado del reproductor."""
        if self.cancion_actual is None:
            return 0.0
        return float(self._calcular_tiempo_actual())

    def duracion_segundos(self):
        """Duración de la canción actual. ffmpeg la mide en segundo plano una vez por archivo; hasta entonces da None."""
        actual = self.cancion_actual
        if actual is None:
            return None
        try:
            from utilidades import duracion
            return duracion.duracion_de(actual, self._ruta_ffmpeg())
        except Exception:
            return None

    def golpe_actual(self):
        """Cuánto suena la canción justo ahora (0-1), o None si aún no se sabe. La ventana lo usa para su onda."""
        from utilidades import duracion
        actual = self.cancion_actual
        onda = duracion.onda_de(actual, self._ruta_ffmpeg()) if actual is not None else None
        return duracion.golpe(onda, self.posicion_segundos()) if onda else None
    def _ruta_ffmpeg(self):
        """FFmpeg para medir y analizar canciones: se busca una vez (audio/formatos.py)."""
        if getattr(self, "_ffmpeg", "?") != "?":
            return self._ffmpeg
        self._ffmpeg = buscar_ffmpeg(None, self.carpeta.parent / "modelos")
        return self._ffmpeg

    def _medir_nivel(self, archivo):
        """En segundo plano y solo una vez por canción: ffmpeg volumedetect sobre 60 s del tema."""
        if self.nivel_cancion_actual() is not None or not self._ruta_ffmpeg():
            return
        def medir():
            import subprocess
            try:
                extra = opciones_proceso()
                r = subprocess.run([self._ffmpeg, "-hide_banner", "-nostats", "-ss", "30", "-t", "60", "-i", str(archivo),
                                    "-af", "volumedetect", "-vn", "-f", "null", "-"], capture_output=True, text=True,
                                   timeout=60, stdin=subprocess.DEVNULL, **extra)
                m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr or "")
                if not m:
                    return
                rms = round(10 ** (float(m.group(1)) / 20), 4)
                with self._lock:
                    self._registro_cancion(archivo)["rms"] = rms
                print(f"[ AUDIO ] Nivel medido: {Path(archivo).stem} = {m.group(1)} dB")
            except Exception as e:
                print(f"[ AUDIO ] No se pudo medir el nivel: {e}")
        threading.Thread(target=medir, daemon=True, name="MILLER-NivelCancion").start()
    DIAS_DIARIO = 90
    def _registrar_diario(self, tipo, archivo, segundos, artista):
        """Memoria musical por secciones diarias: qué sonó, cuánto y qué se saltó cada día."""
        hoy = time.strftime("%Y-%m-%d")
        diario = self.memoria_musical.setdefault("diario", {})
        dia = diario.setdefault(hoy, {"reproducciones": 0, "terminadas": 0, "saltos": 0, "minutos": 0.0,
                                      "canciones": {}, "artistas": {}, "primera": time.strftime("%H:%M"), "ultima": ""})
        nombre = Path(archivo).stem
        dia["minutos"] = round(self._numero(dia.get("minutos")) + segundos / 60.0, 1)
        dia["ultima"] = time.strftime("%H:%M")
        if tipo == "reproduccion":
            dia["reproducciones"] += 1
            dia["canciones"][nombre] = int(dia["canciones"].get(nombre, 0)) + 1
            dia["artistas"][artista] = int(dia["artistas"].get(artista, 0)) + 1
        elif tipo in ("terminada", "salto", "salto_temprano"):
            dia["terminadas" if tipo == "terminada" else "saltos"] += 1
        if tipo in self.CAMPO_SALTO:                       # cómo se saltó: al principio, a medias, casi al final…
            formas = dia.setdefault("formas", {})
            formas[tipo] = int(formas.get(tipo, 0)) + 1
            if tipo == "salto_temprano":
                al_inicio = dia.setdefault("al_inicio", {})
                al_inicio[nombre] = int(al_inicio.get(nombre, 0)) + 1
        for viejo in sorted(diario)[:-self.DIAS_DIARIO]:          # conserva los últimos 90 días
            diario.pop(viejo, None)
    def resumen_dia(self, fecha=None):
        """Resumen corto de la música de un día ("hoy", "ayer" o AAAA-MM-DD)."""
        import datetime as _dt
        hoy = _dt.date.today()
        fecha = {"hoy": hoy, "ayer": hoy - _dt.timedelta(days=1), None: hoy}.get(fecha, fecha)
        clave = fecha.isoformat() if hasattr(fecha, "isoformat") else str(fecha)
        with self._lock:
            dia = dict((self.memoria_musical.get("diario") or {}).get(clave) or {})
        if not dia or not dia.get("reproducciones"):
            return None
        top = sorted(dia.get("canciones", {}).items(), key=lambda x: -x[1])[:3]
        return {"fecha": clave, "reproducciones": dia["reproducciones"], "minutos": dia.get("minutos", 0),
                "saltos": dia.get("saltos", 0), "top": [n for n, _ in top]}
    CAMPO_SALTO = {"salto_temprano": "saltos_inicio", "salto": "saltos_medias", "salto_tardio": "saltos_tardios",
                   "salto_cansancio": "saltos_cansancio"}

    def _registrar_fin_actual(self, tipo):
        if self.cancion_actual:
            segundos = self._calcular_tiempo_actual()
            dur = self.duracion_segundos()
            if dur:                                      # lo que dura: el modelo de saltos lo usa sin medirla otra vez
                self._registro_cancion(self.cancion_actual)["duracion"] = round(float(dur), 1)
            if tipo == "salto":
                tipo = self._clase_de_salto(segundos)
                if tipo == "salto_temprano" and self._es_cansancio(self.cancion_actual):
                    tipo = "salto_cansancio"
            self.ultimo_salto = (Path(self.cancion_actual).stem, tipo)
            self._registrar_evento(tipo, self.cancion_actual, segundos)

    def _es_cansancio(self, archivo):
        """Saltarse al principio una canción que suele oír entera, y que ha sonado varias veces estos días, es cansancio,
        no disgusto: «me la sé de memoria», no «no me gusta»."""
        r = self.registro_de(archivo)
        fin = self._numero(r.get("terminadas"))
        saltos = self._numero(r.get("saltos"))
        querida = r.get("preferencia_explicita") == "me gusta" or (fin >= 3 and fin >= 2 * saltos)
        if not querida:
            return False
        clave, hace_3_dias = self._clave_archivo(archivo), time.time() - 3 * 86400
        veces = sum(1 for x in self.memoria_musical.get("recientes", [])
                    if isinstance(x, dict) and x.get("ruta") == clave and self._numero(x.get("tiempo")) >= hace_3_dias)
        return veces >= 3
    version_gustos = 0                           # cambia al marcar un «me gusta»: la ventana sabe que debe repintar
    def registro_de(self, archivo):
        """La ficha de una canción, solo para leer (no la crea). Vacía si no tiene."""
        return (self.memoria_musical.get("canciones") or {}).get(self._clave_archivo(archivo)) or {}

    def artista_de(self, archivo):
        """El artista de una canción según su ficha o su nombre. No crea la ficha."""
        return self.registro_de(archivo).get("artista_estimado") or self._metadatos_archivo(archivo)["artista_estimado"]

    def gusto_de(self, archivo):
        """1 le gusta a usted, -1 no le gusta, 0 no lo ha dicho."""
        r = (self.memoria_musical.get("canciones") or {}).get(self._clave_archivo(archivo)) or {}
        return {"me gusta": 1, "no me gusta": -1}.get(r.get("preferencia_explicita"), 0)
    def fijar_gusto(self, archivo, valor):
        """Lo que usted dice de una canción: 1, -1 o 0 (quitar la marca). Decirlo dos veces no cuenta doble."""
        with self._lock:
            r, antes, puntos = self._registro_cancion(archivo), self.gusto_de(archivo), {1: 4, 0: 0, -1: -6}
            if valor == antes:
                return True
            r["puntuacion"] = max(-20, min(100, self._numero(r.get("puntuacion")) + puntos[valor] - puntos[antes]))
            r["ultima_interaccion"] = time.time()
            if valor:
                r["preferencia_explicita"] = "me gusta" if valor > 0 else "no me gusta"
                self._entrenar_red(r, r["preferencia_explicita"])
                self._entrenar_sonido(archivo, r["preferencia_explicita"])
            else:
                r.pop("preferencia_explicita", None)
            self.version_gustos += 1
            return self.guardar_memoria_musical()
    def canciones_que_gustan(self):
        return [p for p in self.actualizar_lista() if self.gusto_de(p) > 0]
    def recomendar_canciones(self, limite=10, excluir_actual=False):
        try:
            limite = max(1, int(limite))
        except (TypeError, ValueError):
            limite = 10
        with self._lock:
            biblioteca = self.actualizar_lista()
            actual = self._clave_archivo(self.cancion_actual) if self.cancion_actual else None
            recientes = Counter(x.get("ruta") for x in self.memoria_musical.get("recientes", []) if isinstance(x, dict))
            ctx, desde = sonido.contexto(), self.cancion_actual
            c_salto, m_salto = self._contexto_salto(), self._modelo_salto()
            valores = []
            for p in biblioteca:
                clave = self._clave_archivo(p)
                if excluir_actual and clave == actual:
                    continue
                r = self.memoria_musical.get("canciones", {}).get(clave, {})
                art = r.get("artista_estimado", self._metadatos_archivo(p)["artista_estimado"])
                ar = self.memoria_musical.get("artistas", {}).get(art, {})
                rep, fin, saltos = (self._numero(r.get(k)) for k in ("reproducciones", "terminadas", "saltos"))
                v = self._numero(r.get("puntuacion")) + .15 * self._numero(ar.get("puntuacion"))
                v += 2 * self._predecir_afinidad_red(r) + min(1.5, fin * .25) - self._penalizacion_saltos(r)
                if self.apartada(r) or self._numero(r.get("descanso_hasta")) > time.time():
                    v -= 5                                    # apartada o descansando: al final de la lista
                v += 1.5 / math.sqrt(1 + rep) - min(3, recientes[clave] * .8)
                if rep == 0:
                    v += .5
                gusto = {"me gusta": 1, "no me gusta": -1}.get(r.get("preferencia_explicita"), 0)
                if gusto < 0:
                    continue                                  # lo que no le gusta no se recomienda nunca
                v += 1.2 * gusto
                v += self._peso_sonido(rep) * self._afinidad_sonido(p, ctx) + 2.0 * self._afinidad_transicion(desde, p)
                v += self._valor_prediccion(prediccion.probabilidad(m_salto, self._entrada_salto(p, c_salto)), gusto)
                valores.append((v + random.uniform(-.15, .15), p))
            valores.sort(reverse=True, key=lambda x: x[0])
            return [p for _, p in valores[:limite]]
    def favoritas(self, limite=3):
        """Sus canciones favoritas para el asistente: primero las que marcó con ♥, luego lo que la red y las escuchas dicen
        que más le gusta (al menos dos escuchas). Solo canciones que siguen en la biblioteca; nunca las de «no me gusta»."""
        with self._lock:
            canciones = self.memoria_musical.get("canciones") or {}
            puntos = []
            for p in self.actualizar_lista():
                r = canciones.get(self._clave_archivo(p))
                if not r:
                    continue
                pref = r.get("preferencia_explicita")
                if pref == "no me gusta":
                    continue
                rep, fin, saltos = (self._numero(r.get(k)) for k in ("reproducciones", "terminadas", "saltos"))
                if pref != "me gusta" and rep < 2:
                    continue
                v = (10 if pref == "me gusta" else 0) + self._numero(r.get("puntuacion")) * .3
                v += 3 * self._predecir_afinidad_red(r) + min(3, fin * .3) - min(3, saltos * .5)
                if pref != "me gusta" and (v <= 0 or saltos > fin):
                    continue                                  # la que se salta más de lo que se escucha no es favorita
                puntos.append((v, p.stem))
        puntos.sort(key=lambda x: (-x[0], x[1]))
        return [n for _, n in puntos[:max(1, int(limite))]]
    def resumen_aprendizaje_musical(self):
        """Lo que la red del reproductor ha aprendido, en una frase corta para el asistente. "" si aún no sabe nada."""
        with self._lock:
            canciones = self.memoria_musical.get("canciones") or {}
            pasos = int((self.memoria_musical.get("modelo") or {}).get("pasos", 0))
            gustan = sum(1 for r in canciones.values() if r.get("preferencia_explicita") == "me gusta")
            no_gustan = sum(1 for r in canciones.values() if r.get("preferencia_explicita") == "no me gusta")
            artistas = [(n, self._numero(a.get("puntuacion"))) for n, a in (self.memoria_musical.get("artistas") or {}).items()
                        if n and n != "desconocido" and int(a.get("reproducciones", 0) or 0) >= 2]
            acierto = self.acierto_red("red")
            analizadas = sum(1 for v in (self.memoria_musical.get("sonido") or {}).values()
                             if isinstance(v, dict) and not v.get("fallo"))
            pasos_seguidos = len((self.memoria_musical.get("transiciones") or {}).get("canciones") or {})
            momento = self._preferencia_por_momento()
        if not pasos and not gustan:
            return ""
        partes = [f"Red musical entrenada con {pasos} escuchas y marcas"]
        if gustan or no_gustan:
            partes.append(f"{gustan} canciones le gustan y {no_gustan} no")
        if artistas:
            partes.append(f"artista preferido: {max(artistas, key=lambda x: x[1])[0].title()}")
        favoritas = self.favoritas(1)
        if favoritas:
            partes.append(f"favorita: {favoritas[0]}")
        if acierto:
            partes.append(f"acierta el {acierto[0]} % de las veces si una canción le gustará (últimas {acierto[1]} escuchas)")
        acierto_salto = self.acierto_red("salto")
        if acierto_salto:
            partes.append(f"adivina antes de que suene si la saltará el {acierto_salto[0]} % de las veces")
        if analizadas:
            partes.append(f"conoce el sonido de {analizadas} canciones")
        if momento:
            partes.append(momento)
        if pasos_seguidos:
            partes.append(f"aprendió {pasos_seguidos} pasos de una canción a otra")
        return "; ".join(partes) + "."
    def fusionar_aprendizaje(self, quitada, conservada):
        """El agente apartó una copia: lo aprendido de ella (escuchas, saltos, ♥) pasa a la canción que se queda."""
        with self._lock:
            canciones = self.memoria_musical.get("canciones") or {}
            (self.memoria_musical.get("sonido") or {}).pop(self._clave_archivo(quitada), None)
            r = canciones.pop(self._clave_archivo(quitada), None)
            if not r:
                return False
            destino = self._registro_cancion(conservada)
            self._sumar_registro(destino, r)
            self.guardar_memoria_musical()
            return True
    def _sumar_registro(self, destino, r):
        for k in ("reproducciones", "terminadas", "saltos", "interrupciones", "segundos_escuchados"):
            destino[k] = self._numero(destino.get(k)) + self._numero(r.get(k))
        destino["puntuacion"] = max(-20, min(100, self._numero(destino.get("puntuacion")) + self._numero(r.get("puntuacion"))))
        for k in ("ultima_reproduccion", "ultima_interaccion"):
            destino[k] = max(self._numero(destino.get(k)), self._numero(r.get(k)))
        if r.get("preferencia_explicita") and not destino.get("preferencia_explicita"):
            destino["preferencia_explicita"] = r["preferencia_explicita"]
        for k in ("rms",):
            if k in r and k not in destino:
                destino[k] = r[k]
    def obtener_perfil_musical(self):
        with self._lock:
            canciones = self.memoria_musical.get("canciones", {})
            fav = sorted(canciones.values(), key=lambda r: self._numero(r.get("puntuacion")), reverse=True)[:10]
            arts = sorted(self.memoria_musical.get("artistas", {}).items(), key=lambda x: self._numero(x[1].get("puntuacion")), reverse=True)[:10]
            return {
                "canciones_aprendidas": len(canciones),
                "canciones_recientes": len(self.memoria_musical.get("recientes", [])),
                "entrenamientos_red": int(self.memoria_musical.get("modelo", {}).get("pasos", 0)),
                "canciones_favoritas": [{"nombre": r.get("nombre"), "puntuacion": round(self._numero(r.get("puntuacion")), 2),
                    "reproducciones": r.get("reproducciones", 0), "terminadas": r.get("terminadas", 0), "saltos": r.get("saltos", 0)} for r in fav],
                "artistas_estimados": [{"nombre": n, "puntuacion": round(self._numero(r.get("puntuacion")), 2)} for n, r in arts],
                "ruta_memoria": str(self.ruta_memoria)
            }
    def _inicializar_audio(self):
        with self._lock:
            try:
                if self.cerrado:
                    return False
                if not pygame.mixer.get_init():
                    pygame.mixer.init()
                self.inicializado, self.cerrado = True, False
                self._poner_volumen(self.volumen)
                try:
                    self._canal_de_salida()            # reservado desde el principio: la voz nunca lo toma
                except Exception as e:
                    print(f"[ AUDIO ] Canal de mezcla no disponible: {e}")
                print(f"[ AUDIO ] Motor 3.6 inicializado. Volumen: {self.obtener_volumen()}%")
                return True
            except Exception as e:
                self.inicializado = False
                print(f"[ AUDIO ] Error inicializando pygame: {e}")
                return False
    def asegurar_carpeta(self):
        try:
            self.carpeta.mkdir(parents=True, exist_ok=True)
            return True
        except Exception as e:
            print(f"[ AUDIO ] Error creando carpeta: {e}")
            return False
    def actualizar_lista(self):
        with self._lock:
            if not self.asegurar_carpeta():
                self.canciones, self.indice_actual = [], -1
                return []
            try:
                # Caché: solo se vuelve a leer el disco si la carpeta cambió (alta, baja o renombrado).
                firma = self.carpeta.stat().st_mtime_ns
                if firma != getattr(self, "_firma_biblioteca", None) or not self.canciones:
                    self.canciones = sorted((p for p in self.carpeta.iterdir() if p.is_file() and p.suffix.lower() in self.EXTENSIONES_AUDIO), key=lambda p: p.name.lower())
                    self._firma_biblioteca = firma
                if self.cancion_actual is not None:
                    try:
                        self.indice_actual = self.canciones.index(self.cancion_actual)
                    except ValueError:
                        self.indice_actual = -1
                return self.canciones.copy()
            except Exception as e:
                print(f"[ AUDIO ] Error actualizando biblioteca: {e}")
                self.canciones, self.indice_actual = [], -1
                return []
    def obtener_canciones(self):
        return self.actualizar_lista()
    def cantidad_canciones(self):
        with self._lock:
            return len(self.canciones)
    def obtener_nombre_actual(self):
        with self._lock:
            return self.cancion_actual.name if self.cancion_actual else None
    def obtener_ruta_actual(self):
        with self._lock:
            return self.cancion_actual
    def esta_reproduciendo(self):
        with self._lock:
            return self.reproduciendo and not self.pausado
    def esta_pausado(self):
        with self._lock:
            return self.pausado
    def _normalizar_texto(self, texto):
        return self._texto_busqueda(texto)
    def buscar_cancion(self, nombre):
        q = self._normalizar_texto(nombre)
        if not q:
            return None
        self.actualizar_lista()
        for p in self.canciones:
            if self._normalizar_texto(p.name) == q or self._normalizar_texto(p.stem) == q:
                return p
        candidatas = [p for p in self.canciones if q in self._normalizar_texto(p.stem)]
        if candidatas:
            return candidatas[0]
        mejor = max(self.canciones, key=lambda p: SequenceMatcher(None, q, self._normalizar_texto(p.stem)).ratio(), default=None)
        return mejor if mejor and SequenceMatcher(None, q, self._normalizar_texto(mejor.stem)).ratio() >= self.UMBRAL_BUSQUEDA_APROXIMADA else None
    def buscar_canciones(self, consulta):
        q = self._normalizar_texto(consulta)
        if not q:
            return []
        self.actualizar_lista()
        r = [(1 if (n := self._normalizar_texto(p.stem)) == q else .9 if q in n else SequenceMatcher(None, q, n).ratio(), p) for p in self.canciones]
        return [p for score, p in sorted(r, key=lambda x: x[0], reverse=True) if score >= .35]
    def _penalizacion_saltos(self, r):
        """Cuánto resta lo saltado, según CÓMO se saltó: al principio pesa mucho, a medias algo, casi al final casi nada
        y por cansancio nada (de eso se encarga el descanso)."""
        inicio, medias = self._numero(r.get("saltos_inicio")), self._numero(r.get("saltos_medias"))
        sin_clase = max(0.0, self._numero(r.get("saltos")) - inicio - medias)       # saltos de antes de saber la forma
        return min(2.6, .8 * inicio + .45 * medias + .65 * sin_clase + .05 * self._numero(r.get("saltos_tardios")))

    def apartada(self, r):
        """Saltada al principio una y otra vez y nunca terminada: no la pone por su cuenta (usted sí puede pedirla)."""
        return (self._numero(r.get("saltos_inicio")) >= self.APARTADA_SALTOS and not self._numero(r.get("terminadas"))
                and r.get("preferencia_explicita") != "me gusta")

    def _cola_racha(self):
        return self.__dict__.setdefault("_racha", deque())

    def _racha_actual(self):
        """Las canciones saltadas seguidas en los últimos 10 min (sin oír ninguna entera entre medias)."""
        ahora, racha = time.monotonic(), self._cola_racha()
        while racha and ahora - racha[0][0] > self.RACHA_S:
            racha.popleft()
        return [k for _, k in racha]

    @staticmethod
    def _parecido(a, b):
        """0 a 1: cuánto se parecen dos canciones por cómo suenan (energía, tempo, brillo, dinámica)."""
        if not a or not b:
            return 0.0
        return max(0.0, 1.0 - math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b))) / 1.2)

    def _seleccionar_aleatoria(self):
        if not self.canciones:
            return None
        disp = [p for p in self.canciones if p != self.cancion_actual] or self.canciones.copy()
        recientes = Counter(x.get("ruta") for x in self.memoria_musical.get("recientes", []) if isinstance(x, dict))
        locales = {self._clave_archivo(p) for p in self.historial[-self.CANCIONES_RECIENTES_A_EVITAR:]}
        ctx = sonido.contexto()
        artistas = Counter(self._metadatos_archivo(x.get("nombre", "")).get("artista_estimado", "desconocido")
                           for x in self.memoria_musical.get("recientes", [])[-15:] if isinstance(x, dict))
        ahora = time.time()
        # Racha de saltos: si se saltó dos o más seguidas, no le apetece eso ahora: busca otro estilo y apuesta segura.
        racha = self._racha_actual()
        racha = racha if len(racha) >= 2 else []
        canciones = self.memoria_musical.get("canciones", {})
        sonido_saltado = [self._rasgos_de(Path(k)) for k in racha]
        sonido_saltado = [x for x in sonido_saltado if x]
        artistas_saltados = {canciones.get(k, {}).get("artista_estimado") for k in racha} - {None, "desconocido"}
        c_salto, m_salto = self._contexto_salto(ahora), self._modelo_salto()
        vals = []
        for p in disp:
            k = self._clave_archivo(p)
            r = canciones.get(k, {})
            art = r.get("artista_estimado", self._metadatos_archivo(p)["artista_estimado"])
            rep, fin, inter = (max(0, self._numero(r.get(x))) for x in ("reproducciones", "terminadas", "interrupciones"))
            gusto = self.gusto_de(p)
            p_salto = prediccion.probabilidad(m_salto, self._entrada_salto(p, c_salto))
            partes = {
                "historial": .42 * self._numero(r.get("puntuacion")) + min(1.3, fin * .22),
                "red": 1.8 * self._predecir_afinidad_red(r),
                "saltos": -self._penalizacion_saltos(r) - min(.8, inter * .12),
                "novedad": 1.65 / math.sqrt(1 + rep) + (.45 if rep == 0 else 0),
                "gusto": {1: 1.2, -1: -5}.get(gusto, 0),                      # lo que usted dijo manda
                "sonido": self._peso_sonido(rep) * self._afinidad_sonido(p, ctx),   # cómo suena, a esta hora
                "transicion": 2.0 * self._afinidad_transicion(self.cancion_actual, p),
                "repeticion": -(min(3, recientes[k] * .9) + (1.2 if k in locales else 0) + min(1.4, artistas[art] * .35)),
                # ¿la saltará si suena ahora? Lo que le gusta no se aparta por esto: como mucho baja un poco.
                "prediccion": self._valor_prediccion(p_salto, gusto),
            }
            ultima = self._numero(r.get("ultima_reproduccion"))
            if ultima:
                partes["repeticion"] += min(.8, math.log1p(max(0, ahora - ultima) / 86400) / 5)
            if self._numero(r.get("descanso_hasta")) > ahora:
                partes["descanso"] = -4.0                               # está cansado de ella: que descanse
            if self.apartada(r):
                partes["apartada"] = -6.0
            if racha:
                parecido = max((self._parecido(self._rasgos_de(p), x) for x in sonido_saltado), default=0.0)
                partes["cambio"] = -1.6 * parecido - (1.0 if art in artistas_saltados else 0) + .5 * min(1, fin / 3)
            v = sum(partes.values())
            partes["_r"], partes["_p"] = r, p_salto
            vals.append((v + random.uniform(-.18, .18), p, partes))
        mx = max(v for v, _, _ in vals)
        pesos = [math.exp(max(-20, min(0, (v - mx) / 1.35))) for v, _, _ in vals]
        try:
            elegida, partes = random.choices([(p, d) for _, p, d in vals], weights=pesos, k=1)[0]
        except (ValueError, IndexError, OverflowError):
            return random.choice(disp)
        self._anotar_motivo(elegida, partes, bool(racha))
        return elegida

    MOTIVOS = {"gusto": "usted la marcó con «me gusta»", "historial": "suele escucharla entera",
               "red": "por lo que he aprendido de sus gustos le va a gustar", "sonido": "suena a lo que le gusta a esta hora",
               "transicion": "va bien después de la anterior", "novedad": "casi no la ha oído y quiero ver si le gusta",
               "cambio": "saltó varias seguidas y cambié de estilo",
               "prediccion": "calculo que ahora no la va a saltar"}

    def _anotar_motivo(self, archivo, partes, racha=False):
        """Por qué eligió esta canción: las dos razones que más pesaron (para «¿por qué pusiste esta?»). Lo que usted dijo
        («me gusta») va siempre primero, y no se dan razones que se contradigan (nueva y «suele escucharla entera»)."""
        r = partes.get("_r") or {}
        validas = {k: v for k, v in partes.items() if k in self.MOTIVOS and v > .25}
        if self._numero(r.get("reproducciones")) > 1:
            validas.pop("novedad", None)
        if self._numero(r.get("terminadas")) < 2:
            validas.pop("historial", None)
        if self._numero(r.get("reproducciones")) < 2:
            validas.pop("prediccion", None)              # sin escucharla antes, no lo afirma
        if "gusto" in validas:
            validas["gusto"] = 99.0
        razones = sorted(((v, k) for k, v in validas.items()), reverse=True)
        textos = [self.MOTIVOS[k] for _, k in razones[:2]]
        if racha and self.MOTIVOS["cambio"] not in textos:
            textos = [self.MOTIVOS["cambio"]] + textos[:1]
        self.motivo = {"cancion": self._clave_archivo(archivo), "razones": textos or ["la elegí al azar entre las que le gustan"],
                       "p_salto": partes.get("_p")}

    def motivo_actual(self):
        """Por qué suena lo que suena, en una frase. None si no suena nada."""
        actual = self.cancion_actual
        if actual is None:
            return None
        nombre = Path(actual).stem
        m = getattr(self, "motivo", None) or {}
        if m.get("cancion") != self._clave_archivo(actual):
            return f"Suena «{nombre}» porque usted la pidió, señor."
        return f"Puse «{nombre}» porque " + " y ".join(m["razones"]) + "."

    def resumen_saltos(self, dias=7):
        """Cómo ha saltado las canciones estos días: al principio, a medias, casi al final, por cansancio; y cuál se
        salta más al principio. None si no hay escuchas."""
        diario = self.memoria_musical.get("diario") or {}
        formas, terminadas, al_inicio = Counter(), 0, Counter()
        for fecha in sorted(diario)[-max(1, int(dias)):]:
            dia = diario[fecha] or {}
            formas.update({k: int(v) for k, v in (dia.get("formas") or {}).items()})
            terminadas += int(dia.get("terminadas", 0) or 0)
            al_inicio.update({k: int(v) for k, v in (dia.get("al_inicio") or {}).items()})
        if not terminadas and not formas:
            return None
        canciones = self.memoria_musical.get("canciones") or {}
        apartadas = sorted(Path(r.get("nombre") or k).stem for k, r in canciones.items() if self.apartada(r))
        cansadas = sorted(Path(r.get("nombre") or k).stem for k, r in canciones.items()
                          if self._numero(r.get("descanso_hasta")) > time.time())
        return {"terminadas": terminadas, "inicio": formas["salto_temprano"], "medias": formas["salto"],
                "final": formas["salto_tardio"], "cansancio": formas["salto_cansancio"],
                "mas_saltada": al_inicio.most_common(1)[0][0] if al_inicio else None,
                "apartadas": apartadas, "descansando": cansadas}

    # ------------------------------------------------ predicción de saltos: ¿la saltará si suena ahora?
    ETIQUETA_SALTO = {"terminada": 0, "salto_tardio": 0, "salto": 1, "salto_temprano": 1}    # para medir el acierto
    LISTA_SEGURA_POR_ARTISTA = 2

    def _modelo_salto(self):
        m = self.memoria_musical.get("modelo_salto")
        if not prediccion.valido(m):
            m = self.memoria_musical["modelo_salto"] = prediccion.nuevo()
        return m

    @staticmethod
    def _valor_prediccion(p_salto, gusto=0):
        """Lo que suma (o resta) al elegir una canción con esa probabilidad de salto. Lo marcado con «me gusta» no baja
        de -0,4: el modelo puede dudar, pero lo que a usted le gusta no se aparta."""
        valor = 2.2 * (.35 - float(p_salto))
        return max(-.4, valor) if gusto > 0 else valor

    def _contexto_salto(self, momento=None):
        """Lo que vale igual para todas las canciones en un momento (se calcula una vez por elección)."""
        momento = time.time() if momento is None else float(momento)
        recientes = Counter(x.get("ruta") for x in self.memoria_musical.get("recientes", [])
                            if isinstance(x, dict) and 0 <= momento - self._numero(x.get("tiempo")) < 86400)
        return {"momento": momento, "hora": sonido.contexto(momento),
                "franja": prediccion.franja(time.localtime(momento).tm_hour),
                "racha": len(self._racha_actual()), "recientes": recientes}

    def _entrada_salto(self, archivo, c=None):
        """Lo que el modelo mira de una canción si sonara en ese momento: hora, día, racha, duración, artista, cómo le
        fue a ella (también a esta hora), si le gusta, si es nueva y si sonó hace poco."""
        c = c or self._contexto_salto()
        clave, n = self._clave_archivo(archivo), self._numero
        r = (self.memoria_musical.get("canciones") or {}).get(clave) or {}
        art = r.get("artista_estimado") or self._metadatos_archivo(archivo)["artista_estimado"]
        ar = {} if art == "desconocido" else ((self.memoria_musical.get("artistas") or {}).get(art) or {})
        rep = n(r.get("reproducciones"))
        b = self.bordes_de(archivo)
        dur = n(b.get("dur")) if b else n(r.get("duracion"))
        hora = c["hora"]
        return prediccion.vector(
            hora_sen=hora[0], hora_cos=hora[1], fin_de_semana=hora[2], racha=min(1.0, c["racha"] / 3),
            duracion=math.log(dur / 210.0) if dur > 20 else 0.0,
            artista=prediccion.tasa(ar.get("saltos"), ar.get("terminadas")) if ar else 0.0,
            cancion=prediccion.tasa(r.get("saltos"), n(r.get("terminadas")) + n(r.get("saltos_tardios"))),
            cancion_franja=prediccion.tasa_franja(r, c["franja"]), artista_franja=prediccion.tasa_franja(ar, c["franja"]),
            conocida=min(1.0, math.log1p(rep) / 4), gusto=self.gusto_de(archivo),
            reciente=min(1.0, c["recientes"][clave] / 2), nueva=1.0 if rep == 0 else 0.0)

    def _foto_salto(self, archivo, tipo):
        """Al empezar a sonar guarda lo que el modelo veía y lo que predijo. Al acabar devuelve esa foto para aprender de
        ella (o la hace en ese momento si la canción empezó antes, por ejemplo al restaurarla). None si no toca."""
        clave = self._clave_archivo(archivo)
        if tipo != "reproduccion" and tipo not in prediccion.OBJETIVOS:
            return None
        foto = None if tipo == "reproduccion" else self.__dict__.pop("_prevision_salto", None)
        if not foto or foto.get("cancion") != clave:
            c = self._contexto_salto()
            x = self._entrada_salto(archivo, c)
            foto = {"cancion": clave, "x": x, "p": prediccion.probabilidad(self._modelo_salto(), x), "franja": c["franja"]}
        if tipo == "reproduccion":
            self._prevision_salto = foto
            return None
        return foto

    def _aprender_salto(self, foto, tipo, r, ar):
        etiqueta = self.ETIQUETA_SALTO.get(tipo)
        if etiqueta is not None:                         # antes de aprender: ¿lo había adivinado?
            self._anotar_acierto("salto", foto["p"], etiqueta)
        prediccion.aprender(self._modelo_salto(), foto["x"], tipo)
        prediccion.anotar_franja(r, foto["franja"], tipo)
        if isinstance(ar, dict) and r.get("artista_estimado", "desconocido") != "desconocido":
            prediccion.anotar_franja(ar, foto["franja"], tipo)

    def probabilidad_salto(self, archivo, momento=None):
        """0 a 1: probabilidad de que usted salte esta canción si suena en ese momento (ahora, si no se dice)."""
        with self._lock:
            return prediccion.probabilidad(self._modelo_salto(), self._entrada_salto(archivo, self._contexto_salto(momento)))

    def prediccion_actual(self):
        """Para «¿la voy a saltar?»: {nombre, probabilidad, razones, pasos, acierto} de lo que suena, o None."""
        actual = self.cancion_actual
        if actual is None:
            return None
        with self._lock:
            m, foto = self._modelo_salto(), self.__dict__.get("_prevision_salto")
            if foto and foto.get("cancion") == self._clave_archivo(actual):
                x, p = foto["x"], foto["p"]
            else:
                x = self._entrada_salto(actual)
                p = prediccion.probabilidad(m, x)
            return {"nombre": Path(actual).stem, "probabilidad": p, "razones": prediccion.razones(m, x, p >= .5),
                    "pasos": int(m.get("pasos", 0)), "acierto": self.acierto_red("salto")}

    def lista_segura(self, cantidad=10):
        """Canciones que casi nunca saltaría AHORA, de la más segura a la menos: sin las de «no me gusta», las apartadas,
        las que descansan, la que suena ni las que ya están en la cola; como mucho 2 por artista. Las que le gustan
        entran aunque el modelo dude (un tercio de la lista es suyo si las tiene): no se quita nada. [(archivo, prob.)]"""
        try:
            cantidad = max(1, min(40, int(cantidad)))
        except (TypeError, ValueError):
            cantidad = 10
        with self._lock:
            c, m, ahora = self._contexto_salto(), self._modelo_salto(), time.time()
            fichas = self.memoria_musical.get("canciones") or {}
            fuera = {self._clave_archivo(x) for x in self.cola}
            if self.cancion_actual is not None:
                fuera.add(self._clave_archivo(self.cancion_actual))
            candidatas = []
            for p in list(self.canciones):
                k = self._clave_archivo(p)
                r = fichas.get(k) or {}
                gusto = self.gusto_de(p)
                if k in fuera or gusto < 0 or self.apartada(r) or self._numero(r.get("descanso_hasta")) > ahora:
                    continue
                prob = prediccion.probabilidad(m, self._entrada_salto(p, c))
                art = r.get("artista_estimado") or self._metadatos_archivo(p)["artista_estimado"]
                candidatas.append((prob - (.1 if gusto > 0 else 0) + random.uniform(0, .03), p, prob, art, gusto > 0))
        candidatas.sort(key=lambda x: x[0])
        elegidas, por_artista = [], Counter()

        def tomar(fila):
            if fila in elegidas or len(elegidas) >= cantidad:
                return
            if fila[3] != "desconocido" and por_artista[fila[3]] >= self.LISTA_SEGURA_POR_ARTISTA:
                return
            por_artista[fila[3]] += 1
            elegidas.append(fila)

        for fila in [f for f in candidatas if f[4]][:max(1, cantidad // 3)]:
            tomar(fila)
        for fila in candidatas:
            tomar(fila)
        elegidas.sort(key=lambda x: x[0])
        return [(p, prob) for _, p, prob, _, _ in elegidas]

    def audios_en_riesgo(self):
        """Canciones de la biblioteca que pueden fallar al sonar, antes de que lo hagan: ya fallaron al reproducirse, o
        ffmpeg no pudo leerlas enteras al analizarlas. [(nombre, motivo)]"""
        with self._lock:
            sonidos = self.memoria_musical.get("sonido") or {}
            fichas = self.memoria_musical.get("canciones") or {}
            salida = []
            for p in list(self.canciones):
                k = self._clave_archivo(p)
                v = sonidos.get(k) if isinstance(sonidos.get(k), dict) else {}
                b = v.get("bordes") if isinstance(v.get("bordes"), dict) else {}
                errores = int(self._numero((fichas.get(k) or {}).get("errores")))
                if errores:
                    salida.append((p.stem, f"falló {errores} {'vez' if errores == 1 else 'veces'} al sonar"))
                elif v.get("fallo") or b.get("fallo"):
                    salida.append((p.stem, "no se pudo leer entera al analizarla"))
        return salida

    def fundir_salida(self, duracion=None):
        """Desvanece la música hasta el silencio y espera a que acabe (se usa antes de cerrar por una purga)."""
        return self._fundir_salida(duracion)

    def _fundir_salida(self, duracion=None):
        """Fundido de salida síncrono: no permite detener/cambiar antes de acabar."""
        duracion = self.DURACION_FADE_OUT if duracion is None else max(0.0, float(duracion))
        try:
            if not self.inicializado or not pygame.mixer.get_init():
                return False
            if self.pausado or not self.reproduciendo or not pygame.mixer.music.get_busy():
                return True
            if duracion <= 0:
                self._poner_volumen(0.0)
                return True
            # FadeController realiza la transición de volumen.
            self.fade_controller.fade_out(duracion)
            # Salvaguarda: esperar al volumen cero aunque el controlador
            limite = time.monotonic() + duracion + 0.75
            while time.monotonic() < limite:
                if not pygame.mixer.get_init():
                    return False
                if self._leer_volumen() <= 0.005:
                    break
                time.sleep(0.02)
            self._poner_volumen(0.0)
            return True
        except Exception as e:
            print(f"[ AUDIO ] Error en fade-out: {e}")
            try:
                if pygame.mixer.get_init():
                    self._poner_volumen(0.0)
            except Exception:
                pass
            return False
    # ------------------------------------------------ nivelado, silencios y mezcla entre canciones (crossfade)
    def _poner_volumen(self, v):
        """Volumen que usted elige → mezclador, con el nivelado de la canción que suena encima."""
        try:
            v = float(v)
        except (TypeError, ValueError):
            v = 0.0
        pygame.mixer.music.set_volume(max(0.0, min(1.0, v * (self._ganancia or 1.0))))
    def _leer_volumen(self):
        try:
            return float(pygame.mixer.music.get_volume() or 0.0) / (self._ganancia or 1.0)
        except (TypeError, ValueError, pygame.error):
            return 0.0
    def bordes_de(self, archivo):
        """Sonoridad y silencios medidos de una canción, o None si aún no se midieron."""
        if archivo is None:
            return None
        v = (self.memoria_musical.get("sonido") or {}).get(self._clave_archivo(archivo))
        b = v.get("bordes") if isinstance(v, dict) else None
        return b if isinstance(b, dict) and b.get("vb") == sonido.VERSION_BORDES and b.get("dur") else None
    REFERENCIA_SONORIDAD = {"lufs": -11.0, "media": -16.0}       # hasta tener 5 canciones medidas
    def _referencia_sonoridad(self, medida):
        """La sonoridad típica de SU biblioteca (la mediana): la canción típica no cambia; solo las que se salen."""
        hechas = self.memoria_musical.get("sonido") or {}
        valores = sorted(float(v["bordes"]["lufs"]) for v in hechas.values() if isinstance(v, dict)
                         and isinstance(v.get("bordes"), dict) and v["bordes"].get("medida") == medida
                         and v["bordes"].get("lufs") is not None)
        if len(valores) < 5:
            return self.REFERENCIA_SONORIDAD.get(medida)
        return valores[len(valores) // 2]
    def _ganancia_de(self, archivo):
        if not getattr(configuracion, "REPRODUCTOR_NIVELAR", True):
            return 1.0
        b = self.bordes_de(archivo)
        if not b or b.get("lufs") is None:
            return 1.0
        return sonido.ganancia(b["lufs"], self._referencia_sonoridad(b.get("medida")))
    def ganancia_actual(self):
        """Factor de nivelado de lo que suena (1 = tal cual). Para mostrar o probar."""
        return self._ganancia
    def _bordes_al_empezar(self, archivo):
        """Si la canción que empieza aún no está medida, se mide ya en segundo plano y el nivelado entra suave al llegar."""
        if self.bordes_de(archivo) is not None or not self._ruta_ffmpeg():
            return
        if not getattr(configuracion, "REPRODUCTOR_ANALIZAR_SONIDO", True):
            return
        def medir():
            b = sonido.bordes(archivo, self._ffmpeg)
            with self._lock:
                entrada = self.memoria_musical.setdefault("sonido", {}).setdefault(self._clave_archivo(archivo), {})
                entrada["bordes"] = b or {"fallo": True, "t": int(time.time())}
                if not b or self.cerrado or self.cancion_actual != archivo:
                    return
                nueva = self._ganancia_de(archivo)
                if abs(nueva - self._ganancia) < 0.02:
                    return
                self._ganancia = nueva                    # lo que suena no salta: _leer_volumen lo ve distinto y
                if self.pausado or not self.reproduciendo:  # el fundido lo lleva a su sitio poco a poco
                    return
            self._fundido_volumen(self.volumen, 1.5)
            self.guardar_memoria_musical()
        threading.Thread(target=medir, daemon=True, name="MILLER-BordesCancion").start()
    def _inicio_de(self, archivo):
        """Desde dónde empezar: después del silencio del principio, si lo hay."""
        if not getattr(configuracion, "REPRODUCTOR_SALTAR_SILENCIOS", True):
            return 0.0
        b = self.bordes_de(archivo)
        inicio = float(b.get("inicio") or 0) if b else 0.0
        return inicio if inicio >= 0.5 else 0.0
    def _fin_efectivo(self):
        """Dónde acaba de verdad la canción que suena (sin el silencio final), o None si no está medida."""
        b = self.bordes_de(self.cancion_actual)
        if not b:
            return None
        if getattr(configuracion, "REPRODUCTOR_SALTAR_SILENCIOS", True):
            return float(b.get("fin") or b["dur"])
        return float(b["dur"])
    def _crossfade(self, manual=False):
        nombre, defecto = ("REPRODUCTOR_CROSSFADE_MANUAL_S", 2.5) if manual else ("REPRODUCTOR_CROSSFADE_S", 5.0)
        try:
            return max(0.0, float(getattr(configuracion, nombre, defecto)))
        except (TypeError, ValueError):
            return 0.0
    def _formato_mezclador(self):
        """(frecuencia, canales, flotante) del mezclador, o None si no se puede mezclar."""
        try:
            frecuencia, tamano, canales = tuple(pygame.mixer.get_init())[:3]
        except Exception:
            return None
        if tamano not in (-16, 16, 32, -32) or not frecuencia or not canales:
            return None
        return int(frecuencia), int(canales), abs(tamano) == 32
    def _canal_de_salida(self):
        """Un canal del mezclador reservado para la canción que se va (la voz y las alarmas usan los demás)."""
        if self._canal_salida is None:
            if pygame.mixer.get_num_channels() < 2:
                pygame.mixer.set_num_channels(8)
            pygame.mixer.set_reserved(1)
            self._canal_salida = pygame.mixer.Channel(0)
        return self._canal_salida
    def _parar_salida(self, fundido=0.0):
        canal = self._canal_salida
        if canal is None:
            return
        try:
            if fundido > 0:
                canal.fadeout(int(fundido * 1000))
            else:
                canal.stop()
        except Exception:
            pass
    def mezclando(self):
        """True mientras el final de la canción anterior aún suena debajo de la nueva."""
        try:
            return bool(self._canal_salida is not None and self._canal_salida.get_busy())
        except Exception:
            return False
    def _preparar_salida(self, archivo, fuente, desde, segundos):
        """Antes del final, en segundo plano: decodifica el último tramo para que la mezcla empiece sin esperar."""
        if self._preparando_salida == archivo or (self._salida and self._salida[0] == archivo):
            return
        formato = self._formato_mezclador()
        if formato is None or not self._ruta_ffmpeg():
            return
        self._preparando_salida = archivo
        def tarea():
            datos = sonido.cola_de_salida(fuente, self._ffmpeg, desde, segundos, *formato)
            with self._lock:
                if self._preparando_salida != archivo:
                    return
                self._preparando_salida = None
                if datos and self.cancion_actual == archivo:
                    self._salida = (archivo, desde, datos, formato)
        threading.Thread(target=tarea, daemon=True, name="MILLER-Mezcla").start()
    def _soltar_en_salida(self, manual):
        """La canción que suena pasa al canal de salida y se apaga sola mientras entra la siguiente.
        Devuelve los segundos de mezcla (0 si no se pudo: entonces se usa el fundido de antes)."""
        segundos = self._crossfade(manual)
        actual = self.cancion_actual
        fuente = self.fuente_actual or actual
        formato = self._formato_mezclador()
        if segundos <= 0 or actual is None or formato is None or not self._ruta_ffmpeg():
            return 0.0
        frecuencia, canales, flotante = formato
        cuadro = canales * (4 if flotante else 2)
        self.fade_controller.cancelar()
        pos = self._calcular_tiempo_actual()
        preparada, self._salida, self._preparando_salida = self._salida, None, None
        if (preparada and preparada[0] == actual and preparada[3] == formato
                and preparada[1] - 0.5 <= pos <= preparada[1] + segundos * 0.6):
            desde, datos = preparada[1], preparada[2]
        else:
            fin = self._fin_efectivo() or self.duracion_segundos()
            if fin:
                segundos = min(segundos, fin - pos - 0.35)
            if segundos < 0.5:
                return 0.0
            desde = pos + 0.35                              # lo que tarda ffmpeg: la mezcla empieza justo ahí
            datos = sonido.cola_de_salida(fuente, self._ffmpeg, desde, segundos, frecuencia, canales, flotante)
        if not datos:
            return 0.0
        pos = self._calcular_tiempo_actual()
        if pos < desde:
            time.sleep(min(1.0, desde - pos))
        else:
            datos = datos[int((pos - desde) * frecuencia) * cuadro:]
        restante = len(datos) / cuadro / frecuencia
        if restante < 0.4:
            return 0.0
        try:
            tramo = pygame.mixer.Sound(buffer=datos)
            canal = self._canal_de_salida()
            canal.set_volume(max(0.0, min(1.0, float(pygame.mixer.music.get_volume() or 0.0))))
            canal.play(tramo)
            pygame.mixer.music.stop()
            canal.fadeout(int(restante * 1000))
        except Exception as e:
            print(f"[ AUDIO ] Mezcla no disponible: {e}")
            self._parar_salida()
            return 0.0
        return round(restante, 2)
    def _vigilar_final(self):
        """Cerca del final: prepara la mezcla y, al llegar el momento, pasa a la siguiente sin esperar el silencio."""
        actual = self.cancion_actual
        if actual is None or self._anticipado == actual or self._procesando_fin:
            return
        if self._inicio_monotono is not None and time.monotonic() - self._inicio_monotono < 2.0:
            return
        fin = self._fin_efectivo()
        if fin is None:
            return
        pos = self._calcular_tiempo_actual()
        mezcla = self._crossfade()
        if fin < mezcla * 3:                                 # tema muy corto: sin mezcla
            mezcla = 0.0
        if mezcla > 0 and self._formato_mezclador() is not None and self._ruta_ffmpeg():
            if fin - mezcla - 4 <= pos < fin - mezcla:
                self._preparar_salida(actual, self.fuente_actual or actual, fin - mezcla, mezcla)
            elif pos >= fin - mezcla:
                self._anticipado = actual
                self._manejar_fin_cancion(anticipado=True)
            return
        b = self.bordes_de(actual)
        if b and fin < float(b["dur"]) - 0.5 and pos >= fin + 0.2:   # sin mezcla: no esperar el silencio final
            self._anticipado = actual
            self._manejar_fin_cancion(anticipado=True)
    def _reproducir_archivo(self, archivo, registrar_historial=True):
        if archivo is None:
            return False
        archivo = Path(archivo)
        if not archivo.is_file() or archivo.suffix.lower() not in self.EXTENSIONES_AUDIO or not self.inicializado or self.cerrado:
            print(f"[ AUDIO ] Archivo no disponible o formato incompatible: {archivo}")
            return False
        with self._lock:
            anterior = self.cancion_actual
            estaba_sonando = bool(anterior is not None and self.reproduciendo and not self.pausado)
            seguida = anterior is not None and Path(anterior) != archivo and (
                estaba_sonando or time.monotonic() - getattr(self, "_ultimo_fin", -1e9) < 120)
            previa = (self._clave_archivo(anterior), self.artista_de(anterior)) if seguida else None
            # Registrar el salto antes de modificar la pista actual.
            if anterior is not None and self.reproduciendo and anterior != archivo and not self._fin_natural:
                self._registrar_fin_actual("salto")
            try:
                fuente = self._fuente_al_empezar(archivo)      # mientras, la anterior sigue sonando
                mezcla = 0.0
                if estaba_sonando:                       # la anterior se mezcla con esta; si no se puede, fundido
                    mezcla = self._soltar_en_salida(manual=not self._fin_natural)
                    if not mezcla:                       # si ya solo quedaba el silencio final, no se espera
                        fin = self._fin_efectivo()
                        callada = self._fin_natural and fin is not None and self._calcular_tiempo_actual() >= fin
                        self._fundir_salida(0.1 if callada else self.DURACION_FADE_OUT if self._fin_natural
                                            else self.DURACION_FADE_OUT_ORDEN)
                else:
                    self.fade_controller.cancelar()
                pygame.mixer.music.stop()
                pygame.mixer.music.load(str(fuente))
                self.fuente_actual = fuente
                self._ganancia = self._ganancia_de(archivo)
                self._salida, self._preparando_salida, self._anticipado = None, None, None
                self._poner_volumen(0.0)
                inicio = self._inicio_de(archivo)
                pygame.mixer.music.play()
                if inicio:                               # el silencio del principio no se espera
                    try:
                        pygame.mixer.music.set_pos(inicio)
                    except (pygame.error, AttributeError, TypeError):
                        try:
                            pygame.mixer.music.stop()
                            pygame.mixer.music.play(start=inicio)
                        except (pygame.error, TypeError):
                            pygame.mixer.music.play()
                            inicio = 0.0
                self.cancion_actual = archivo
                self._transicion = previa              # de qué canción venimos: su final enseña si esta va bien detrás
                self._preparar_siguiente()
                self._medir_nivel(archivo)
                self.duracion_segundos()               # que la duración esté lista para juzgar un salto
                try:
                    self.indice_actual = self.canciones.index(archivo)
                except ValueError:
                    self.indice_actual = -1
                self.reproduciendo, self.pausado = True, False
                self.tiempo_inicio, self.tiempo_acumulado = time.time(), inicio
                self._inicio_monotono = time.monotonic()
                self._bordes_al_empezar(archivo)
                if registrar_historial:
                    self._agregar_historial(archivo)
                self._registrar_evento("reproduccion", archivo, 0)
                # El fundido de entrada comienza desde volumen cero. Con mezcla dura lo mismo que ella y va en segundo
                # plano: la anterior ya se apaga sola en su canal y las órdenes no tienen que esperar.
                # Siempre en segundo plano: la orden responde ya y el volumen sube mientras MILLER habla.
                self._fundido_volumen(self.volumen, mezcla or self.DURACION_FADE_IN)
                self.guardar_memoria_musical()
                print(f"[ AUDIO ] ▶ Reproduciendo: {archivo.name}" + (f" (mezcla {mezcla:.1f} s)" if mezcla else ""))
                return True
            except Exception as e:
                print(f"[ AUDIO ] Error reproduciendo {archivo.name}: {e}")
                try:                                     # cuenta para avisar de audios en riesgo
                    ficha = self._registro_cancion(archivo)
                    ficha["errores"] = int(self._numero(ficha.get("errores"))) + 1
                except Exception:
                    pass
                self.reproduciendo = self.pausado = False
                self.tiempo_inicio, self.tiempo_acumulado = None, 0
                return False
    def reproducir(self, nombre=None):
        with self._lock:
            if self.cerrado or not self.inicializado:
                print("[ AUDIO ] Reproductor cerrado o motor no inicializado.")
                return False
            self.actualizar_lista()
            if not self.canciones:
                print("[ AUDIO ] No hay canciones.")
                return False
            if nombre:
                archivo = self.buscar_cancion(nombre)
                if archivo is None:
                    print(f"[ AUDIO ] No encontré: {nombre}")
                    return False
                self.motivo = None                       # la pidió usted
                return self._reproducir_archivo(archivo)
            # La reproducción automática utiliza el mismo flujo que "siguiente":
            return self.siguiente()
    def continuar_al_iniciar(self):
        """Arranque de MILLER (con la ventana ya abierta): la música sigue donde quedó y sonando.
        Si no había canción guardada, empieza la biblioteca. Devuelve True si suena."""
        with self._lock:
            if self.cerrado or not self.inicializado:
                return False
            pendiente, self._pista_pendiente = self._pista_pendiente, None
            if pendiente and Path(pendiente[0]).is_file():
                return bool(self._restaurar_pista(pendiente[0], pendiente[1], True, False))
            if self.reproduciendo and self.pausado:
                return self.continuar()
            if self.reproduciendo:
                return True
        return self.reproducir()
    def pausar(self):
        with self._lock:
            if not self.inicializado or self.cerrado or not self.reproduciendo or self.pausado:
                return False
            try:
                self.tiempo_acumulado = self._calcular_tiempo_actual()
                # Primero termina el fundido (corto: es una orden suya); después se pausa el canal en silencio.
                self._parar_salida(self.DURACION_FADE_OUT_ORDEN)
                self._fundir_salida(self.DURACION_FADE_OUT_ORDEN)
                self.fade_controller.cancelar()
                self._poner_volumen(0.0)
                pygame.mixer.music.pause()
                self.tiempo_inicio, self.pausado = None, True
                self.guardar_memoria_musical()
                print("[ AUDIO ] ⏸ Pausado.")
                return True
            except Exception as e:
                print(f"[ AUDIO ] Error pausando: {e}")
                return False
    def continuar(self):
        with self._lock:
            if not self.inicializado or self.cerrado or not self.reproduciendo or not self.pausado:
                return False
            try:
                self.fade_controller.cancelar()
                self._poner_volumen(0.0)
                pygame.mixer.music.unpause()
                self.tiempo_inicio, self.pausado = time.time(), False
                self._fundido_volumen(self.volumen, self.DURACION_FADE_IN)
                self.guardar_memoria_musical()
                print("[ AUDIO ] ▶ Continuando.")
                return True
            except Exception as e:
                print(f"[ AUDIO ] Error continuando: {e}")
                return False
    def detener(self):
        with self._lock:
            if not self.inicializado or self.cerrado:
                return False
            try:
                if self.reproduciendo and not self.pausado:
                    self._registrar_fin_actual("interrupcion")
                    self._parar_salida(self.DURACION_FADE_OUT_ORDEN)
                    self._fundir_salida(self.DURACION_FADE_OUT_ORDEN)
                self.fade_controller.cancelar()
                pygame.mixer.music.stop()
                self._poner_volumen(self.volumen)
                self.reproduciendo = self.pausado = False
                self.tiempo_inicio, self.tiempo_acumulado = None, 0
                self.guardar_memoria_musical()
                print("[ AUDIO ] ⏹ Detenido.")
                return True
            except Exception as e:
                print(f"[ AUDIO ] Error deteniendo: {e}")
                return False
    def siguiente(self):
        """Avanza respetando estrictamente la prioridad y recuperando fallos."""
        with self._lock:
            if not self.inicializado or self.cerrado:
                return False
            self.actualizar_lista()
            if not self.canciones:
                return False
            intentadas = set()
            # 1. FIFO: no se consulta ningún otro modo mientras quede cola.
            while self.cola:
                pista = self.cola.pop(0)
                self.guardar_memoria_musical()
                clave = self._clave_archivo(pista)
                if clave in intentadas:
                    continue
                intentadas.add(clave)
                if pista.is_file() and pista.suffix.lower() in self.EXTENSIONES_AUDIO:
                    self.motivo = {"cancion": clave, "razones": ["estaba en su cola"]}
                    if self._reproducir_archivo(pista):
                        self.guardar_memoria_musical()
                        return True
                print(f"[ AUDIO ] Pista de cola omitida: {pista.name}")
            # 2. Repetir solo después de agotar la cola.
            if self.modo_repetir and self.cancion_actual:
                pista = self.cancion_actual
                clave = self._clave_archivo(pista)
                if clave not in intentadas and pista.is_file():
                    intentadas.add(clave)
                    self.motivo = {"cancion": clave, "razones": ["está activado el modo repetir"]}
                    if self._reproducir_archivo(pista):
                        self.guardar_memoria_musical()
                        return True
            # 3. Construir candidatos sin duplicar intentos fallidos.
            disponibles = [p for p in self.canciones if p.is_file()
                           and p.suffix.lower() in self.EXTENSIONES_AUDIO
                           and self._clave_archivo(p) not in intentadas]
            if self.modo_aleatorio:
                if disponibles:
                    candidata = self._seleccionar_aleatoria()
                    if candidata in disponibles:
                        disponibles.remove(candidata)
                        disponibles.insert(0, candidata)
                    if len(disponibles) > 1:
                        resto = disponibles[1:]
                        random.shuffle(resto)
                        disponibles = disponibles[:1] + resto
            else:
                disponibles.sort(key=lambda p: p.name.casefold())
                if self.indice_actual >= 0 and self.canciones:
                    siguiente_indice = self.indice_actual + 1
                    orden = self.canciones[siguiente_indice:] + self.canciones[:siguiente_indice]
                    posiciones = {self._clave_archivo(p): i for i, p in enumerate(orden)}
                    disponibles.sort(key=lambda p: posiciones.get(self._clave_archivo(p), len(orden)))
            # 4. Si falla una pista, probar la siguiente alternativa.
            elegida = (getattr(self, "motivo", None) or {}).get("cancion") if self.modo_aleatorio else None
            for pista in disponibles:
                if self.cerrado or not self.inicializado:
                    return False
                if self._clave_archivo(pista) != elegida:
                    self.motivo = {"cancion": self._clave_archivo(pista),
                                   "razones": ["la elegí al azar" if self.modo_aleatorio else "sigue en el orden de su biblioteca"]}
                if self._reproducir_archivo(pista):
                    self.guardar_memoria_musical()
                    return True
                print(f"[ AUDIO ] Pista omitida por error: {pista.name}")
            # 5. No quedan pistas reproducibles.
            self.reproduciendo = self.pausado = False
            self.tiempo_inicio, self.tiempo_acumulado = None, 0.0
            try:
                if pygame.mixer.get_init():
                    self.fade_controller.cancelar()
                    pygame.mixer.music.stop()
                    self._poner_volumen(self.volumen)
            except Exception as e:
                print(f"[ AUDIO ] Error recuperando el motor: {e}")
            self.guardar_memoria_musical()
            print("[ AUDIO ] No quedan pistas reproducibles.")
            return False
    def anterior(self):
        with self._lock:
            if not self.inicializado or self.cerrado or len(self.historial) < 2:
                return False
            nuevo = len(self.historial) - 2 if self._indice_historial >= len(self.historial) - 1 else self._indice_historial - 1
            self._indice_historial = max(0, nuevo)
            p = self.historial[self._indice_historial]
            if not p.exists():
                print(f"[ AUDIO ] La canción del historial ya no existe: {p.name}")
                return False
            return self._reproducir_archivo(p, registrar_historial=False)
    def agregar_a_cola(self, nombre):
        if not nombre:
            return False
        p = self.buscar_cancion(nombre)
        if p is None:
            print(f"[ AUDIO ] No encontré: {nombre}")
            return False
        return self.agregar_archivo_a_cola(p)
    def agregar_archivo_a_cola(self, archivo):
        if archivo is None:
            return False
        p = Path(archivo)
        if not p.is_file() or p.suffix.lower() not in self.EXTENSIONES_AUDIO:
            return False
        with self._lock:
            if self.cerrado:
                return False
            self.cola.append(p)
            if not self.guardar_memoria_musical():
                self.cola.pop()
                return False
            print(f"[ AUDIO ] ➕ Cola ({len(self.cola)}): {p.name}")
            return True
    def mover_en_cola(self, posicion, destino):
        """Cambia de puesto una canción de la cola (1 = la siguiente). Si no puede guardar, lo deshace."""
        try:
            i, j = int(posicion) - 1, int(destino) - 1
        except (TypeError, ValueError):
            return False
        with self._lock:
            if i == j or not (0 <= i < len(self.cola) and 0 <= j < len(self.cola)):
                return False
            p = self.cola.pop(i)
            self.cola.insert(j, p)
            if not self.guardar_memoria_musical():
                self.cola.pop(j)
                self.cola.insert(i, p)
                return False
            print(f"[ AUDIO ] ↕ Cola: {p.name} pasa al puesto {j + 1}")
            return True

    def eliminar_de_cola(self, posicion):
        try:
            i = int(posicion) - 1
        except (TypeError, ValueError):
            return False
        with self._lock:
            if not 0 <= i < len(self.cola):
                return False
            p = self.cola.pop(i)
            if not self.guardar_memoria_musical():
                self.cola.insert(i, p)
                return False
            print(f"[ AUDIO ] ❌ Eliminada de cola: {p.name}")
            return True
    def quitar_de_cola(self, nombre_o_posicion):
        if nombre_o_posicion is None:
            return False
        texto = str(nombre_o_posicion).strip()
        if texto.isdigit():
            return self.eliminar_de_cola(int(texto))
        q = self._normalizar_texto(texto)
        if not q:
            return False
        with self._lock:
            indice = next((i for i, p in enumerate(self.cola)
                           if q == self._normalizar_texto(p.name)
                           or q == self._normalizar_texto(p.stem)
                           or q in self._normalizar_texto(p.stem)), None)
            if indice is None:
                return False
            p = self.cola.pop(indice)
            if not self.guardar_memoria_musical():
                self.cola.insert(indice, p)
                return False
            print(f"[ AUDIO ] ❌ Eliminada de cola: {p.name}")
            return True
    def limpiar_cola(self):
        with self._lock:
            anterior = self.cola.copy()
            self.cola.clear()
            if not self.guardar_memoria_musical():
                self.cola = anterior
                return False
            print(f"[ AUDIO ] 🧹 Cola limpiada: {len(anterior)} canciones.")
            return True
    def obtener_cola(self):
        with self._lock:
            return self.cola.copy()
    def cantidad_en_cola(self):
        with self._lock:
            return len(self.cola)
    def alternar_aleatorio(self):
        with self._lock:
            self.modo_aleatorio = not self.modo_aleatorio
            activo = self.modo_aleatorio
            self.guardar_memoria_musical()
        print(f"[ AUDIO ] 🔀 Aleatorio {'activado' if activo else 'desactivado'}.")
        return activo
    def alternar_repetir(self):
        with self._lock:
            self.modo_repetir = not self.modo_repetir
            activo = self.modo_repetir
            self.guardar_memoria_musical()
        print(f"[ AUDIO ] 🔁 Repetición {'activada' if activo else 'desactivada'}.")
        return activo
    def renombrar_cancion(self, vieja, nueva):
        """Cambia el nombre de un archivo y lo lleva a la cola, el historial y lo aprendido de esa canción. False si está
        sonando o el reproductor está ocupado (se intenta más tarde)."""
        vieja, nueva = Path(vieja), Path(nueva)
        if not self._lock.acquire(timeout=2):
            return False
        try:
            k, n = self._clave_archivo(vieja), self._clave_archivo(nueva)
            pendiente = getattr(self, "_pista_pendiente", None)
            for usada in (self.cancion_actual, pendiente[0] if pendiente else None):
                if usada and self._clave_archivo(usada) == k:
                    return False
            os.rename(vieja, nueva)
            for lista in (self.cola, self.historial):
                for i, p in enumerate(lista):
                    if self._clave_archivo(p) == k:
                        lista[i] = type(p)(nueva)
            m = self.memoria_musical
            canciones = m.get("canciones") or {}
            if k in canciones:
                r = canciones.pop(k)
                antes, despues = r.get("artista_estimado"), self._metadatos_archivo(nueva)["artista_estimado"]
                r["nombre"], r["artista_estimado"] = nueva.name, despues
                if n in canciones:                         # ya había ficha con ese nombre: se suman, no se pisa
                    self._sumar_registro(canciones[n], r)
                else:
                    canciones[n] = r
                self._mover_artista(antes, despues, r)
            sonidos = m.get("sonido") or {}
            if k in sonidos:
                sonidos.setdefault(n, sonidos.pop(k))      # el sonido es el mismo: no hace falta analizarla otra vez
            for r in m.get("recientes") or []:
                if isinstance(r, dict) and r.get("ruta") == k:
                    r["ruta"], r["nombre"] = n, nueva.name
            for dia in (m.get("diario") or {}).values():
                oidas = dia.get("canciones") if isinstance(dia, dict) else None
                for forma, otra in ((vieja.name, nueva.name), (vieja.stem, nueva.stem)):
                    if isinstance(oidas, dict) and forma in oidas:
                        oidas[otra] = oidas.pop(forma) + oidas.get(otra, 0)
            self.guardar_memoria_musical()
            return True
        finally:
            self._lock.release()
    def _mover_artista(self, antes, despues, r):
        """Al corregirse el nombre puede cambiar el artista: sus escuchas pasan al artista correcto."""
        if not antes or antes == despues:
            return
        artistas = self.memoria_musical.setdefault("artistas", {})
        viejo = artistas.get(antes)
        nuevo = artistas.setdefault(despues, {"reproducciones": 0, "terminadas": 0, "saltos": 0, "puntuacion": 0})
        for campo in ("reproducciones", "terminadas", "saltos"):
            n = int(self._numero(r.get(campo)))
            nuevo[campo] = int(nuevo.get(campo, 0)) + n
            if viejo is not None:
                viejo[campo] = max(0, int(viejo.get(campo, 0)) - n)
        if viejo is not None and not any(viejo.get(c) for c in ("reproducciones", "terminadas", "saltos")):
            artistas.pop(antes, None)
    def _agregar_historial(self, archivo):
        if archivo is None:
            return
        p = Path(archivo)
        if self._indice_historial >= 0 and self._indice_historial < len(self.historial) - 1:
            self.historial = self.historial[:self._indice_historial + 1]
        if self.historial and self.historial[-1] == p:
            self._indice_historial = len(self.historial) - 1
            return
        self.historial.append(p)
        self.historial = self.historial[-self.MAX_HISTORIAL:]
        self._indice_historial = len(self.historial) - 1
    def obtener_historial(self):
        with self._lock:
            return self.historial.copy()
    def limpiar_historial(self):
        with self._lock:
            self.historial.clear()
            self._indice_historial = -1
            self.guardar_memoria_musical()
        return True
    def establecer_volumen(self, volumen):
        try:
            v = max(0.0, min(1.0, float(volumen)))
        except (TypeError, ValueError):
            return False
        with self._lock:
            anterior = self.volumen
            if v == 0.0 and anterior > 0.0:
                self._volumen_antes_silencio = anterior
            elif v > 0.0:
                self._volumen_antes_silencio = v
            self.volumen = v
            try:
                if self.inicializado and not self.cerrado:
                    if v == 0.0 and self.reproduciendo and not self.pausado:
                        self._fundir_salida(self.DURACION_FADE_OUT_ORDEN)
                    elif v > 0.0 and self.reproduciendo and not self.pausado and anterior == 0.0:
                        self.fade_controller.cancelar()
                        self._poner_volumen(0.0)
                        self._fundido_volumen(v, self.DURACION_FADE_IN)
                    elif self.reproduciendo and not self.pausado:
                        # Subir / bajar: transición suave desde el nivel actual, nunca de golpe.
                        self._fundido_volumen(v, self.DURACION_FADE_VOLUMEN)
                    else:
                        self.fade_controller.cancelar()
                        self._poner_volumen(v if not self.pausado else 0.0)
                return self.guardar_memoria_musical()
            except Exception as e:
                print(f"[ AUDIO ] Error volumen: {e}")
                return False
    def _fundido_volumen(self, objetivo, duracion):
        """Lanza la transición de volumen en segundo plano (no bloquea el lock ni la respuesta)."""
        fade = self.fade_controller
        def tarea():
            try:
                fade.transicionar(objetivo, duracion)
            except Exception as e:
                print(f"[ AUDIO ] Error en fundido de volumen: {e}")
                try:
                    self._poner_volumen(objetivo)
                except Exception:
                    pass
        threading.Thread(target=tarea, daemon=True, name="MILLER-FundidoVolumen").start()
        return True
    def silenciar(self):
        """Silencia con fundido y conserva el último volumen audible."""
        return self.establecer_volumen(0.0)
    def restaurar_volumen(self):
        """Recupera el volumen anterior al silencio mediante fundido de entrada."""
        with self._lock:
            objetivo = max(0.01, min(1.0, self._numero(getattr(self, "_volumen_antes_silencio", self.VOLUMEN_INICIAL), self.VOLUMEN_INICIAL)))
        return self.establecer_volumen(objetivo)
    def subir_volumen(self, cantidad=None):
        try:
            cantidad = self.INCREMENTO_VOLUMEN if cantidad is None else float(cantidad)
        except (TypeError, ValueError):
            return False
        return self.establecer_volumen(self.volumen + cantidad)
    def bajar_volumen(self, cantidad=None):
        try:
            cantidad = self.INCREMENTO_VOLUMEN if cantidad is None else float(cantidad)
        except (TypeError, ValueError):
            return False
        return self.establecer_volumen(self.volumen - cantidad)
    def obtener_volumen(self):
        with self._lock:
            return round(self.volumen * 100)
    # ------------------------------------------------------------ ecualizador
    def _fuente(self, archivo):
        """Qué cargar: la copia ecualizada si está lista; si no, el original."""
        if self.ecualizador is None:
            return Path(archivo)
        try:
            return Path(self.ecualizador.fuente_para(archivo))
        except Exception as e:
            print(f"[ AUDIO ] Ecualizador: {e}")
            return Path(archivo)
    def _preparar_siguiente(self):
        """Deja ecualizada de antemano la siguiente de la cola (así suena ya ecualizada desde el inicio)."""
        if self.ecualizador is not None and self.cola:
            try:
                self.ecualizador.preparar(self.cola[0], avisar=False)
            except Exception:
                pass
    def cambiar_fuente_en_vivo(self, original, nueva=None):
        """La copia ecualizada de la canción que suena ya está lista: se pasa a ella en el mismo segundo."""
        with self._lock:
            if self.cerrado or not self.inicializado or self.cancion_actual is None:
                return False
            if Path(original) != Path(self.cancion_actual):
                return False
            nueva = Path(nueva) if nueva else self._fuente(self.cancion_actual)
            if self.fuente_actual is not None and Path(self.fuente_actual) == nueva:
                return False
            posicion = self._calcular_tiempo_actual()
            sonando = self.reproduciendo and not self.pausado
            try:
                if sonando:
                    self._fundir_salida(0.08)
                pygame.mixer.music.stop()
                pygame.mixer.music.load(str(nueva))
                self._poner_volumen(0.0)
                pygame.mixer.music.play(start=posicion)
                self.fuente_actual = nueva
                self.tiempo_acumulado, self._inicio_monotono = posicion, time.monotonic()
                self.tiempo_inicio = time.time() if sonando else None
                if sonando:
                    self._fundido_volumen(self.volumen, 0.2)
                else:
                    pygame.mixer.music.pause()
                print(f"[ AUDIO ] 🎚 Ecualizada: {Path(original).name}")
                return True
            except Exception as e:
                print(f"[ AUDIO ] No se pudo aplicar la ecualización: {e}")
                return False
    def _fuente_al_empezar(self, archivo):
        """Al empezar una canción: si su copia ecualizada se está creando, espera un poco (máx. ESPERA_COPIA_INICIO)
        para sonar ya ecualizada desde el primer segundo. Si no llega a tiempo, suena la original."""
        fuente = self._fuente(archivo)
        eq = self.ecualizador
        if eq is None or Path(fuente) != Path(archivo) or not eq.preparando(archivo):
            return fuente
        limite = time.monotonic() + self.ESPERA_COPIA_INICIO
        while time.monotonic() < limite and eq.preparando(archivo):
            time.sleep(0.1)
            lista = Path(eq.fuente_para(archivo, preparar=False))
            if lista != Path(archivo):
                return lista
        return Path(eq.fuente_para(archivo, preparar=False))

    def reaplicar_ecualizacion(self):
        """Cambio pedido por el usuario: suena ya si la copia existe; si se está creando, cambia en cuanto esté lista."""
        actual = self.cancion_actual
        if self.ecualizador is None or actual is None:
            return False
        ruta, eq = Path(actual), self.ecualizador
        if eq.sin_efecto(ruta):
            return self.cambiar_fuente_en_vivo(actual, ruta)
        destino = Path(eq.fuente_para(ruta))
        if destino != ruta:
            return self.cambiar_fuente_en_vivo(actual, destino)
        self._cambios_pedidos.add(ruta)              # aún creándose: el aviso la cambiará, sin cortes antes
        return True

    def ecualizada_lista(self, original):
        """Aviso de una copia terminada en segundo plano. Solo cambia si el usuario acaba de pedir ese cambio:
        nunca cambia sola a mitad de canción (eso sonaba a bajón de volumen)."""
        ruta = Path(original)
        if ruta not in self._cambios_pedidos:
            return False
        self._cambios_pedidos.discard(ruta)
        return self.cambiar_fuente_en_vivo(ruta)
    def _calcular_tiempo_actual(self):
        return max(0, self.tiempo_acumulado + (time.time() - self.tiempo_inicio if self.tiempo_inicio is not None else 0))
    def obtener_tiempo_reproduccion(self):
        with self._lock:
            return int(self._calcular_tiempo_actual()) if self.cancion_actual else 0
    def _iniciar_monitor(self):
        with self._lock:
            if self._monitor_activo or self.cerrado or not self.inicializado:
                return
            self._monitor_activo = True
            self._monitor_hilo = threading.Thread(target=self._monitor_reproduccion, daemon=True, name="MILLER-AudioMonitor")
            self._monitor_hilo.start()
        print("[ AUDIO ] Monitor automático iniciado.")
    def _monitor_reproduccion(self):
        while self._monitor_activo:
            try:
                with self._lock:
                    if self.cerrado:
                        break
                    if self.inicializado and self.reproduciendo and not self.pausado and not pygame.mixer.music.get_busy():
                        self._manejar_fin_cancion()
                    elif self.reproduciendo and not self.pausado:
                        self._vigilar_final()
                        self._guardar_estado_silencioso()
            except Exception as e:
                print(f"[ AUDIO ] Error monitor: {e}")
            time.sleep(self.INTERVALO_MONITOR)
    def _guardar_estado_silencioso(self):
        ahora = time.monotonic()
        if not hasattr(self, "_ultimo_guardado_estado"):
            self._ultimo_guardado_estado = 0
        if ahora - self._ultimo_guardado_estado >= 15:          # menos escrituras a disco (firma y respaldo)
            self._ultimo_guardado_estado = ahora
            self.guardar_memoria_musical()
    def _manejar_fin_cancion(self, anticipado=False):
        """Gestiona el fin de pista y mantiene la reproducción continua. anticipado: el final de verdad llegó antes que
        el del archivo (silencio final o mezcla con la siguiente): pasa a la siguiente mientras esta aún suena."""
        with self._lock:
            if self.cerrado or not self.reproduciendo or self._procesando_fin:
                return
            if anticipado:
                self._procesando_fin = True
                try:
                    print(f"[ AUDIO ] ✓ Terminó: {self.obtener_nombre_actual()}")
                    self._registrar_fin_actual("terminada")
                    self._fin_natural = True
                    if not self.siguiente():
                        print("[ AUDIO ] No se pudo reproducir la siguiente pista.")
                except Exception as e:
                    print(f"[ AUDIO ] Error gestionando fin de canción: {e}")
                finally:
                    self._fin_natural = False
                    self._procesando_fin = False
                return
            # No interpretar una carga reciente como un final real.
            if self._inicio_monotono is not None:
                if time.monotonic() - self._inicio_monotono < 1.0:
                    return
            self._procesando_fin = True
            try:
                actual = self.cancion_actual
                print(f"[ AUDIO ] ✓ Terminó: {self.obtener_nombre_actual()}")
                # Registrar el final una sola vez (si ya se adelantó, no otra vez).
                if actual is not None and self._anticipado != actual:
                    self._registrar_fin_actual("terminada")
                self.reproduciendo = False
                self.pausado = False
                self.tiempo_inicio = None
                self.tiempo_acumulado = 0.0
                # siguiente() prioriza la cola, luego repetir,
                if not self.siguiente():
                    print("[ AUDIO ] No se pudo reproducir la siguiente pista.")
            except Exception as e:
                print(f"[ AUDIO ] Error gestionando fin de canción: {e}")
            finally:
                self._procesando_fin = False
    def obtener_estado(self):
        with self._lock:
            ruta = self.cancion_actual
            return {
                "inicializado": self.inicializado, "cerrado": self.cerrado,
                "reproduciendo": self.reproduciendo, "pausado": self.pausado,
                "cancion_actual": self.obtener_nombre_actual(), "ruta_actual": str(ruta) if ruta else None,
                "indice_actual": self.indice_actual, "cantidad_canciones": len(self.canciones),
                "cantidad_en_cola": len(self.cola), "volumen": self.obtener_volumen(),
                "aleatorio": self.modo_aleatorio, "repetir": self.modo_repetir,
                "tiempo_reproduccion": self.obtener_tiempo_reproduccion(),
                "historial": [p.name for p in self.historial], "indice_historial": self._indice_historial,
                "cola": [p.name for p in self.cola], "fade": self.fade_controller.obtener_estado(),
                "memoria_musical": self.obtener_perfil_musical()
            }
    def cerrar(self):
        """Guarda, espera al monitor, desvanece el audio y libera pygame."""
        with self._lock:
            if self.cerrado:
                return
            print("[ AUDIO ] Guardando estado y cerrando reproductor...")
            if getattr(self, "_parar_analisis", None) is not None:
                self._parar_analisis.set()
            try:
                if self.reproduciendo and not self.pausado:
                    self.tiempo_acumulado = self._calcular_tiempo_actual()
                self.tiempo_inicio = None
                self.guardar_memoria_musical(inmediato=True)
            except Exception as e:
                print(f"[ AUDIO ] Error guardando memoria musical: {e}")
            self._monitor_activo = False
            monitor = self._monitor_hilo
        # Esperar fuera del bloqueo para no bloquear el hilo del monitor.
        try:
            if monitor and monitor.is_alive() and monitor is not threading.current_thread():
                monitor.join(timeout=3.0)
                if monitor.is_alive():
                    print("[ AUDIO ] Aviso: el monitor sigue activo.")
        except Exception as e:
            print(f"[ AUDIO ] Error esperando al monitor: {e}")
        # El reproductor sigue marcado como abierto durante el fade-out.
        try:
            if self.inicializado and pygame.mixer.get_init() and self.reproduciendo and not self.pausado and pygame.mixer.music.get_busy():
                self._fundir_salida(self.DURACION_FADE_OUT)
        except Exception as e:
            print(f"[ AUDIO ] Error durante fade-out de cierre: {e}")
        # Marcar cerrado solamente después del fundido.
        with self._lock:
            self.cerrado = True
        try:
            if getattr(self, "fade_controller", None) is not None:
                self.fade_controller.cerrar()
        except Exception as e:
            print(f"[ AUDIO ] Error cerrando FadeController: {e}")
        try:
            if self.inicializado and pygame.mixer.get_init():
                self._parar_salida()
                pygame.mixer.music.stop()
                pygame.mixer.quit()
        except Exception as e:
            print(f"[ AUDIO ] Error cerrando pygame: {e}")
        with self._lock:
            self.reproduciendo = self.pausado = False
            self.inicializado = False
            self._procesando_fin = False
            self._monitor_hilo = None
        print("[ AUDIO ] Reproductor cerrado correctamente.")
