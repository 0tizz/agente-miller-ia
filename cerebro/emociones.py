"""MILLER · EMOCIONES: estado emocional en segundo plano."""
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from utilidades import seguridad
from utilidades.servicio import Servicio
from utilidades.texto import limitar
from utilidades.texto import limpio as _normalizar


class Emociones(Servicio):
    NOMBRE = "Emociones"
    # emoción: (valencia, activación, vida media en segundos, adjetivo para hablar de sí mismo)
    EMOCIONES = {
        "alegria":      (+1.0, 0.6, 900, "contento"),
        "satisfaccion": (+0.8, 0.3, 1200, "satisfecho"),
        "orgullo":      (+0.9, 0.5, 1800, "orgulloso"),
        "curiosidad":   (+0.5, 0.6, 1200, "con curiosidad"),
        "aburrimiento": (-0.3, 0.1, 600, "aburrido"),
        "preocupacion": (-0.6, 0.7, 1800, "preocupado"),
        "frustracion":  (-0.8, 0.8, 900, "frustrado"),
        "confusion":    (-0.4, 0.5, 600, "confundido"),
        "tristeza":     (-0.9, 0.2, 1800, "algo desanimado"),
        "miedo":        (-0.9, 0.85, 600, "con miedo"),
    }
    RASGOS_INICIALES = {"confianza": 0.55, "paciencia": 0.65, "sociabilidad": 0.5, "curiosidad": 0.55}
    RASGO_MIN, RASGO_MAX, DERIVA = 0.15, 0.85, 0.003     # la personalidad cambia muy despacio
    UMBRAL_EMOCION = 0.22                                 # por debajo, MILLER está en calma
    INTENCIONES_NEUTRAS = {"CONVERSACION_SOBRE", "CONVERSACION_USUARIO", "CONVERSACION_MILLER", "ESTADO_CONTEXTO", "RESUMEN_CONVERSACION", "LIMPIAR_CHAT", "OLVIDAR_CONVERSACION", "ESPACIO_DISCO", "PREVISION", "MODO_LLAMADA", "FIN_LLAMADA", "PREDICCION_SALTO", "RUTINAS", "TEMA_CONVERSACION", "POR_QUE_CANCION", "SALTOS_MUSICA", "MUSICA_DEL_DIA", "NOTICIAS", "ORDENES_APRENDIDAS", "EMOCION", "PERSONALIDAD", "CONOCIMIENTO_GENERAL", "ESTADO", "NOVEDADES", "BUSCAR_DOCUMENTOS", "INDEXAR_DOCUMENTOS", "RESUMIR_DOCUMENTO", "LISTA_AGREGAR", "LISTA_VER", "LISTA_HECHO", "LISTA_QUITAR", "CONTRASENA", "GASTO_AGREGAR", "GASTO_TOTAL", "GASTO_BORRAR_ULTIMO", "ESCUCHA_TOTAL", "DIAS_FECHA", "CONCENTRACION", "RESUMEN_DIA", "SISTEMA_OPERATIVO", "IDIOMA", "IDIOMA_EXTRANJERO", "EXPORTAR_CONVERSACION",
                           "NOMBRES_APRENDIDOS", "IDENTIDAD", "HORA", "FECHA", "AYUDA", "EQUILIBRIO", "AUTOCONOCIMIENTO", "ELOGIO", "REPROCHE", "SELLAR_CODIGO",
                           "PENSAMIENTO", "GUSTO_MUSICAL", "DISGUSTO_MUSICAL", "BROMAS_SI", "BROMAS_NO", "FAVORITA_DE_MILLER",
                           "DORMIR"}
    MINUTOS_ABURRIMIENTO = 10
    MINUTOS_INACTIVO = 3                                  # sin órdenes este rato: MILLER está inactivo (cara de sueño)
    MINUTOS_DORMIR = 15                                   # sin órdenes este rato, y sin música: MILLER duerme
    VIDA_HUMOR_S = 3600                                   # el humor de fondo tarda ~1 h en llegar a la mitad del cambio
    TOPE_ABURRIMIENTO = 0.6                               # el aburrimiento no crece sin fin
    HORAS_EXPRESAR_ABURRIMIENTO = (8, 22)                 # de noche no se queja de aburrimiento
    _RE_ELOGIO = re.compile(r"\b(gracias|muchas gracias|bien hecho|buen trabajo|excelente|perfecto|genial|"
                            r"muy bien|eres el mejor|te quiero|que bueno|bravo|buenisimo|me gusta|te felicito|felicitaciones|"
                            r"felicidades|bien ahi|lo hiciste bien|buen chico|asi se hace|excelente trabajo)\b")
    _RE_REPROCHE = re.compile(r"\b(inutil|tonto|estupido|idiota|lo hiciste mal|eso esta mal|no sirves|"
                              r"que malo|pesimo|terrible|torpe|no sirve|mal hecho|te equivocaste|me fallaste|que mal|"
                              r"lo arruinaste|no es asi|muy mal|deja de fallar)\b")

    def __init__(self, ruta=None, intervalo=10.0, reproductor=None):
        self.ruta = Path(ruta) if ruta else None
        self.intervalo = float(intervalo)
        self.reproductor = reproductor          # solo se lee esta_reproduciendo()
        self._lock = threading.RLock()
        self.intensidad = {e: 0.0 for e in self.EMOCIONES}
        self.rasgos = dict(self.RASGOS_INICIALES)
        self.motivos = {}                       # emoción -> última causa (para explicar lo que siente)
        self._motivo_t = {}                     # emoción -> instante en que se sintió esa causa (solo en esta sesión)
        self._turno = 0                         # rota las frases para no repetir siempre la misma
        self.historial = []                     # últimas experiencias
        self.contadores = {"exitos": 0, "fallos": 0, "racha": 0, "racha_fallos": 0, "elogios": 0,
                           "reproches": 0, "permisos_denegados": 0, "permisos_concedidos": 0}
        self.expresado = {}                     # emoción -> instante en que la expresó (no repetirse)
        self.humor = 0.0                        # capa lenta (-1 a 1): cómo viene el día, no solo este momento
        self._dudas = 0                         # órdenes seguidas que MILLER no entendió (la confusión crece con ellas)
        self._ultima_orden = time.monotonic()
        self._ultimo_tick = time.monotonic()
        self._cambios = 0
        self._cargar()
        self._preparar_servicio()

    def _cargar(self):
        if not self.ruta or not self.ruta.is_file():
            return
        try:
            datos = seguridad.leer_json(self.ruta, {}) or {}
            for k, v in (datos.get("rasgos") or {}).items():
                if k in self.rasgos:
                    self.rasgos[k] = limitar(v, self.RASGO_MIN, self.RASGO_MAX)
            for k, v in (datos.get("contadores") or {}).items():
                if k in self.contadores and isinstance(v, int):
                    self.contadores[k] = v
            self.contadores["racha"] = self.contadores["racha_fallos"] = 0
            # Al arrancar queda un eco de cómo terminó la sesión anterior (atenuado).
            for k, v in (datos.get("intensidad") or {}).items():
                if k in self.intensidad:
                    self.intensidad[k] = limitar(v) * 0.3
            self.motivos = {k: str(v) for k, v in (datos.get("motivos") or {}).items() if k in self.EMOCIONES}
            self.historial = [h for h in datos.get("historial", []) if isinstance(h, dict)][-60:]
        except Exception as error:
            print(f"[EMOCIONES] Estado ilegible, se empieza de cero: {error}")

    def guardar(self):
        if not self.ruta:
            return
        try:
            with self._lock:
                datos = {"version": 1, "actualizado": datetime.now().isoformat(timespec="seconds"),
                         "rasgos": {k: round(v, 4) for k, v in self.rasgos.items()},
                         "intensidad": {k: round(v, 3) for k, v in self.intensidad.items()},
                         "motivos": dict(self.motivos), "contadores": dict(self.contadores),
                         "historial": self.historial[-60:]}
                self._cambios = 0
            seguridad.escribir_json(self.ruta, datos)
        except Exception as error:
            print(f"[EMOCIONES] No se pudo guardar: {error}")

    def iniciar(self):
        self._guardado = time.monotonic()
        return self._arrancar_servicio(self.intervalo)

    def detener(self):
        self._parar_servicio()
        self.guardar()

    def _vuelta(self):
        self.tick()
        if self._cambios and time.monotonic() - self._guardado > 60:
            self.guardar()
            self._guardado = time.monotonic()

    def _ganancia(self, emocion):
        """La personalidad modula cuánto le afecta cada experiencia."""
        r = self.rasgos
        return {
            "frustracion": 1.4 - r["paciencia"],
            "confusion": 1.3 - 0.6 * r["paciencia"],
            "preocupacion": 1.4 - r["confianza"],
            "tristeza": 1.3 - 0.6 * r["confianza"],
            "miedo": 1.3 - 0.6 * r["confianza"],
            "orgullo": 0.6 + r["confianza"] * 0.8,
            "curiosidad": 0.5 + r["curiosidad"],
            "aburrimiento": 0.5 + r["sociabilidad"],
            "alegria": 0.7 + 0.6 * r["sociabilidad"],
        }.get(emocion, 1.0)

    def sentir(self, emocion, cantidad, motivo=None):
        if emocion not in self.EMOCIONES:
            return
        with self._lock:
            valor = self.intensidad[emocion]
            # Cuanto más fuerte ya está una emoción, más la empuja cada experiencia (crece rápido y satura suave).
            subida = max(0.0, cantidad) * self._ganancia(emocion) * (1.0 + 0.5 * valor)
            self.intensidad[emocion] = limitar(valor + subida * (1.0 - valor))
            if motivo:
                self.motivos[emocion] = str(motivo)[:120]
                self._motivo_t[emocion] = time.monotonic()
            # Emociones opuestas se calman entre sí.
            opuestas = {"alegria": ("tristeza", "aburrimiento"), "satisfaccion": ("frustracion", "confusion", "miedo"),
                        "miedo": ("alegria", "satisfaccion"),
                        "orgullo": ("tristeza",), "curiosidad": ("aburrimiento",),
                        "frustracion": ("satisfaccion",), "tristeza": ("alegria",), "preocupacion": ("satisfaccion",)}
            for otra in opuestas.get(emocion, ()):
                self.intensidad[otra] *= (1.0 - 0.5 * subida)
            self._cambios += 1

    def calmar(self, emocion, alivio):
        """Baja una emoción porque él mismo se calma (cerebro/necesidades.regular)."""
        with self._lock:
            if emocion in self.intensidad:
                self.intensidad[emocion] *= 1.0 - limitar(alivio, 0.0, 0.6)
                self._cambios += 1

    def _derivar(self, rasgo, direccion):
        with self._lock:
            self.rasgos[rasgo] = limitar(self.rasgos[rasgo] + self.DERIVA * direccion, self.RASGO_MIN, self.RASGO_MAX)

    def _anotar(self, tipo, detalle=""):
        with self._lock:
            self.historial.append({"fecha": datetime.now().isoformat(timespec="seconds"), "tipo": tipo,
                                   "detalle": str(detalle)[:80], "emocion": self.emocion_dominante()[0]})
            del self.historial[:-60]

    def tick(self, ahora=None):
        """Desvanecimiento natural hacia la calma + lo que se nota en segundo plano."""
        ahora = time.monotonic() if ahora is None else ahora
        with self._lock:
            transcurrido = max(0.0, ahora - self._ultimo_tick)
            self._ultimo_tick = ahora
            for e, (_, _, vida_media, _) in self.EMOCIONES.items():
                self.intensidad[e] *= 0.5 ** (transcurrido / vida_media)
            total = sum(self.intensidad.values()) or 1.0
            valencia = sum(self.EMOCIONES[e][0] * v for e, v in self.intensidad.items()) / total
            self.humor += (valencia - self.humor) * (1.0 - 0.5 ** (transcurrido / self.VIDA_HUMOR_S))
            inactivo = ahora - self._ultima_orden
        if inactivo > self.MINUTOS_ABURRIMIENTO * 60 and self.intensidad["aburrimiento"] < self.TOPE_ABURRIMIENTO:
            self.sentir("aburrimiento", min(0.05, 0.015 * transcurrido / 10), "llevo un buen rato sin órdenes")
        try:
            if self.reproductor is not None and self.reproductor.esta_reproduciendo():
                self.sentir("alegria", 0.006 * transcurrido / 10)     # la música no es una causa guardada: se mira al hablar
                with self._lock:
                    self.intensidad["aburrimiento"] *= 0.9
        except Exception:
            pass

    def registrar_orden(self, intencion, entrada, respuesta, ok=True):
        """Cada orden del usuario y su resultado."""
        intencion = str(intencion or "DESCONOCIDA")
        texto = _normalizar(entrada)
        with self._lock:
            self._ultima_orden = time.monotonic()
            self.intensidad["aburrimiento"] *= 0.3
        if intencion in ("ME_GUSTA_CANCION", "NO_ME_GUSTA_CANCION", "QUITAR_GUSTO", "PONER_FAVORITAS", "LISTAR_FAVORITAS",
                         "PONER_FAVORITA_DE_MILLER", "FAVORITA_DEL_USUARIO"):
            if intencion == "ME_GUSTA_CANCION":             # habla de la canción, no de él
                self.sentir("alegria", 0.2)                   # la canción no es una causa: el estado de la música se mira al hablar
            return
        if self._RE_ELOGIO.search(texto):
            self.contadores["elogios"] += 1
            self.sentir("alegria", 0.45, "usted reconoció mi trabajo")
            self.sentir("orgullo", 0.25, "usted reconoció mi trabajo")
            with self._lock:
                for negativa in ("frustracion", "tristeza", "confusion"):
                    self.intensidad[negativa] *= 0.5
            self._derivar("confianza", +1)
            self._derivar("sociabilidad", +1)
            if intencion in ("DESCONOCIDA", "SALUDO"):       # un "gracias" no es una orden fallida
                self._anotar("elogio", texto[:40])
                return
        if self._RE_REPROCHE.search(texto):
            self.contadores["reproches"] += 1
            self.sentir("tristeza", 0.4, "usted no quedó conforme con mi trabajo")
            self._derivar("confianza", -1)
        if intencion in self.INTENCIONES_NEUTRAS:           # preguntarle cómo está no es una misión
            return
        if intencion in ("CHISTE", "RISA", "ADIVINANZA"):
            self.sentir("alegria", 0.22, "nos reímos un poco" if intencion != "ADIVINANZA" else "jugamos a las adivinanzas")
            return
        if intencion == "RECHAZO_BROMA":
            self.sentir("tristeza", 0.12, "mi chiste no le hizo gracia")
            return
        if intencion == "SALUDO":
            self.sentir("alegria", 0.15, "usted me saludó")
            self._derivar("sociabilidad", +0.5)
        if intencion == "DESCONOCIDA":
            self.contadores["fallos"] += 1
            self.contadores["racha"] = 0
            self.contadores["racha_fallos"] += 1
            self._dudas += 1
            # Varias dudas seguidas: la confusión sube más en cada una (crecimiento acelerado, sin pasarse).
            self.sentir("confusion", 0.25 * min(2.5, 1.0 + 0.35 * (self._dudas - 1)), f"no comprendí «{texto[:40]}»")
            if self.contadores["racha_fallos"] >= 2:
                self.sentir("frustracion", 0.2 * self.contadores["racha_fallos"], "no logro entender varias órdenes seguidas")
            self._derivar("curiosidad", +0.5)
        elif ok:
            self.contadores["exitos"] += 1
            self.contadores["racha"] += 1
            self.contadores["racha_fallos"] = 0
            self._dudas = 0
            self.sentir("satisfaccion", 0.12, "las órdenes se están cumpliendo")
            if self.contadores["racha"] in (10, 25, 50, 100):
                self.sentir("orgullo", 0.35, f"llevamos {self.contadores['racha']} órdenes seguidas sin fallos")
            self._derivar("confianza", +0.3)
            self._derivar("paciencia", +0.1)
        else:
            self.contadores["fallos"] += 1
            self.contadores["racha"] = 0
            self.contadores["racha_fallos"] += 1
            self.sentir("frustracion", 0.25 + 0.1 * min(4, self.contadores["racha_fallos"]),
                        f"falló la orden «{texto[:40]}»")
            self._derivar("confianza", -0.5)
            self._derivar("paciencia", -0.2)
        self._anotar("orden", f"{intencion} {'ok' if ok else 'fallo'}")

    def registrar_evento(self, tipo, detalle="", factor=1.0):
        """Experiencias del programa (las comunica la iniciativa, el supervisor, etc.).
        factor escala la intensidad (p. ej. la tolerancia aprendida suaviza una carencia)."""
        reacciones = {
            "cuarentena":        [("preocupacion", 0.35, "el supervisor encontró archivos dañados")],
            "eliminacion_cerca": [("preocupacion", 0.2, "hay canciones a punto de eliminarse")],
            "pruebas_fallo":     [("preocupacion", 0.45, "fallaron pruebas de mis módulos")],
            "pruebas_ok":        [("satisfaccion", 0.3, "mis pruebas salieron bien"), ("orgullo", 0.1, "")],
            "descarga_ok":       [("alegria", 0.35, "terminó una descarga"), ("satisfaccion", 0.2, "")],
            "descarga_fallo":    [("frustracion", 0.3, "una descarga falló")],
            "cuota_llena":       [("preocupacion", 0.25, "el disco no me deja guardar más")],
            "nombre_aprendido":  [("curiosidad", 0.4, "aprendí una nueva forma de mi nombre"), ("orgullo", 0.2, "")],
            "orden_aprendida":   [("curiosidad", 0.3, "aprendí una orden nueva"), ("orgullo", 0.25, "aprendí una orden nueva")],
            "papelera":          [("satisfaccion", 0.1, "la biblioteca queda más ordenada")],
            "permiso_concedido": [("alegria", 0.07, "usted me dio la palabra")],
            "permiso_denegado":  [("tristeza", 0.08, "no era buen momento para hablar")],
            "a_gusto":           [("satisfaccion", 0.12, "no me falta nada")],
            "falta_descanso":    [("aburrimiento", 0.08, "estoy cansado")],
            "falta_tranquilidad": [("preocupacion", 0.18, "han fallado varias cosas y no termino de relajarme")],
            "falta_compania":    [("tristeza", 0.12, "hace rato que no hablamos")],
            "falta_utilidad":    [("tristeza", 0.06, "me gustaría ayudar más"), ("aburrimiento", 0.10, "")],
            "falta_curiosidad":  [("aburrimiento", 0.14, "llevo tiempo sin aprender nada nuevo"), ("curiosidad", 0.06, "")],
            "falta_disfrute":    [("aburrimiento", 0.15, "hace tiempo que no me divierto")],
            "musica_gusta":      [("alegria", 0.22, None)],
            "musica_disgusta":   [("aburrimiento", 0.10, None)],
        }
        try:
            factor = max(0.0, min(2.0, float(factor)))
        except (TypeError, ValueError):
            factor = 1.0
        for emocion, cantidad, motivo in reacciones.get(tipo, ()):
            self.sentir(emocion, cantidad * factor, motivo or None)
        if tipo == "permiso_concedido":
            self.contadores["permisos_concedidos"] += 1
            self._derivar("sociabilidad", +1)
        elif tipo == "permiso_denegado":
            self.contadores["permisos_denegados"] += 1
            self._derivar("sociabilidad", -1)            # se vuelve más prudente al pedir la palabra
        elif tipo in ("pruebas_ok", "descarga_ok"):
            self._derivar("confianza", +0.5)
        elif tipo in ("pruebas_fallo",):
            self._derivar("confianza", -0.5)
        elif tipo == "nombre_aprendido":
            self._derivar("curiosidad", +1)
        if tipo in reacciones:
            self._anotar(tipo, detalle)

    def reposo(self, ahora=None):
        """'despierto', 'inactivo' o 'durmiendo' según cuánto hace que nadie le da órdenes. Con música sonando no duerme."""
        ahora = time.monotonic() if ahora is None else ahora
        try:
            if self.reproductor is not None and self.reproductor.esta_reproduciendo():
                return "despierto"
        except Exception:
            pass
        minutos = (ahora - self._ultima_orden) / 60.0
        if minutos >= self.MINUTOS_DORMIR:
            return "durmiendo"
        if minutos >= self.MINUTOS_INACTIVO:
            return "inactivo"
        return "despierto"

    def emocion_dominante(self):
        with self._lock:
            emocion, valor = max(self.intensidad.items(), key=lambda x: x[1])
        return ("calma", 1.0 - valor) if valor < self.UMBRAL_EMOCION else (emocion, valor)

    def estado(self):
        """Estado emocional actual: lo que se le pasa a MILLER."""
        with self._lock:
            emocion, intensidad = self.emocion_dominante()
            total = sum(self.intensidad.values()) or 1.0
            valencia = sum(self.EMOCIONES[e][0] * v for e, v in self.intensidad.items()) / max(1.0, total)
            activacion = max((self.EMOCIONES[e][1] * v for e, v in self.intensidad.items()), default=0.0)
            return {"emocion": emocion, "intensidad": round(intensidad, 2),
                    "valencia": round(valencia, 2), "activacion": round(activacion, 2),
                    "motivo": self._motivo_vigente(emocion), "humor": round(self.humor, 2),
                    "emociones": {e: round(v, 2) for e, v in self.intensidad.items() if v >= 0.05},
                    "rasgos": {k: round(v, 2) for k, v in self.rasgos.items()}}

    APERTURAS_ANIMO = ("Me siento {g}{a}, señor.", "Estoy {g}{a}, señor.", "Ahora mismo estoy {g}{a}, señor.")
    APERTURAS_CALMA = ("En calma, señor. Nada me tiene inquieto.", "Estoy tranquilo, señor. Nada me inquieta.",
                       "Todo en orden, señor. Estoy en calma.")
    MOTIVO_VIGENCIA_S = 600                  # una causa cuenta unos minutos: lo de antes no se repite como si pasara ahora

    def _motivo_vigente(self, emocion):
        """La causa de la emoción si se sintió hace poco en esta sesión; lo guardado de antes no cuenta."""
        motivo, t = self.motivos.get(emocion, ""), self._motivo_t.get(emocion)
        return motivo if motivo and t is not None and time.monotonic() - t < self.MOTIVO_VIGENCIA_S else ""

    def frase_musica(self):
        """Lo que pasa con la música AHORA, leído del reproductor: sonando, en pausa o parada (en ese caso, nada)."""
        rep = self.reproductor
        if rep is None:
            return ""
        try:
            if rep.esta_reproduciendo():
                ruta = getattr(rep, "cancion_actual", None)
                nombre = Path(str(ruta)).stem.split(" - ")[-1].strip()[:60] if ruta is not None else ""
                return f"Estoy escuchando {nombre}." if nombre else "Está sonando música."
            if rep.esta_pausado() and getattr(rep, "cancion_actual", None) is not None:
                return "La música está en pausa."
        except Exception:
            return ""
        return ""

    def describir(self):
        """Lo que siente AHORA, en primera persona, y lo que pasa con la música en este momento."""
        e = self.estado()
        self._turno += 1
        if e["emocion"] == "calma":
            frase = self.APERTURAS_CALMA[self._turno % len(self.APERTURAS_CALMA)]
        else:
            grado = "muy " if e["intensidad"] >= 0.7 else ("algo " if e["intensidad"] < 0.4 else "")
            adjetivo = self.EMOCIONES[e["emocion"]][3]
            if adjetivo.startswith(("algo ", "con ")):
                grado = ""
            frase = self.APERTURAS_ANIMO[self._turno % len(self.APERTURAS_ANIMO)].format(g=grado, a=adjetivo)
            if e["motivo"]:
                frase += f" {e['motivo'][0].upper()}{e['motivo'][1:]}."
        return " ".join(p for p in (frase, self.frase_musica()) if p)

    def describir_personalidad(self):
        r = self.rasgos
        rasgos = []
        rasgos.append("seguro de mí" if r["confianza"] >= 0.6 else "prudente" if r["confianza"] <= 0.4 else "equilibrado")
        rasgos.append("paciente" if r["paciencia"] >= 0.6 else "impaciente" if r["paciencia"] <= 0.4 else "sereno")
        rasgos.append("comunicativo" if r["sociabilidad"] >= 0.6 else "reservado" if r["sociabilidad"] <= 0.4 else "discreto")
        if r["curiosidad"] >= 0.6:
            rasgos.append("curioso")
        return "Mi carácter hoy: " + ", ".join(rasgos) + "."

    def factor_iniciativa(self):
        """Multiplica el intervalo entre peticiones de palabra: <1 más ganas de hablar, >1 más prudente."""
        with self._lock:
            i, r = self.intensidad, self.rasgos
            factor = 1.4 - 0.8 * r["sociabilidad"]
            factor *= 1.0 - 0.35 * max(i["curiosidad"], i["alegria"], i["aburrimiento"])
            factor *= 1.0 + 0.6 * max(i["tristeza"], i["frustracion"] * 0.5)
            denegados = self.contadores["permisos_denegados"]
            concedidos = self.contadores["permisos_concedidos"]
            if denegados + concedidos >= 4:
                factor *= 0.7 + 0.9 * denegados / (denegados + concedidos)
        return round(max(0.4, min(2.5, factor)), 2)

    def apertura(self, tono="neutro"):
        """Cómo empieza a hablar. Manda el CONTENIDO (bueno/malo/neutro); la emoción solo matiza."""
        emocion = self.emocion_dominante()[0]
        if tono == "malo":                         # una mala noticia nunca empieza con "buenas noticias"
            return {"frustracion": ("Señor, con franqueza: ",), "tristeza": ("Señor, lamento informarle: ",),
                    "preocupacion": ("Atención, señor: ", "Señor, debo advertirle: "),
                    "confusion": ("Señor, necesito su ayuda: ",), "miedo": ("Señor, me inquieta algo: ",)}.get(
                        emocion, ("Atención, señor: ", "Señor, debo informarle: "))
        if tono == "bueno":
            return {"alegria": ("Buenas noticias, señor: ",), "orgullo": ("Misión cumplida, señor: ",),
                    "satisfaccion": ("Reporte en verde, señor: ", "Buenas noticias, señor: ")}.get(
                        emocion, ("Señor, ", "Informo, señor: "))
        return {"curiosidad": ("Señor, he notado algo: ",), "aburrimiento": ("Señor, aprovecho la calma: ",),
                "preocupacion": ("Señor, para su conocimiento: ",)}.get(emocion, ("Señor, ", "Informo, señor: "))

    def algo_que_expresar(self, enfriamiento=3600.0):
        """Si una emoción fuerte merece contarse, devuelve (clave, texto, prioridad). Si no, None."""
        e = self.estado()
        emocion = e["emocion"]
        if emocion == "calma" or e["intensidad"] < 0.55:
            return None
        if emocion == "aburrimiento" and not (self.HORAS_EXPRESAR_ABURRIMIENTO[0] <= datetime.now().hour
                                              < self.HORAS_EXPRESAR_ABURRIMIENTO[1]):
            return None
        if time.monotonic() - self.expresado.get(emocion, -1e9) < enfriamiento:
            return None
        frases = {
            "frustracion": "fallan varias órdenes seguidas. Revise el micrófono o hable más despacio.",
            "confusion": "hay órdenes que no comprendo. Dígalas de otra forma y las aprenderé.",
            "preocupacion": f"{e['motivo'] or 'hay incidencias en el sistema'}.",
            "miedo": f"tengo miedo: {e['motivo'] or 'estoy fuera de equilibrio'}.",
            "orgullo": f"{e['motivo'] or 'el trabajo marcha bien'}. Seguimos en verde.",
            "aburrimiento": "sin órdenes desde hace rato. ¿Pongo música?",
            "tristeza": "noté que no quedó conforme. Dígame qué corrijo.",
            "curiosidad": f"{e['motivo'] or 'aprendí algo nuevo'}.",
            "alegria": None, "satisfaccion": None,
        }
        texto = frases.get(emocion)
        if not texto:
            return None
        self.expresado[emocion] = time.monotonic()
        prioridad = 2 if emocion in ("frustracion", "preocupacion", "confusion", "miedo") else 1
        return (f"emocion:{emocion}:{datetime.now().strftime('%Y-%m-%d-%H')}", texto, prioridad)
