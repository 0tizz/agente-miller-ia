"""MILLER · EL YO: quién es, qué siente y con qué vive. Todo lo de él está detrás de una sola puerta, la clase Ser.

  Ser      lo que usa el cerebro. Reúne yo, emociones, necesidades y cuerpo. Es el único sitio que los conecta.
  Yo       la esencia única: identidad, carácter, recuerdos propios, creencias y límites. Viaja en un archivo .yo.
  Cuerpo   energía, cansancio y sentidos.

  Trinidad:  CUERPO  siente y se cansa · MENTE (cerebro.py) piensa y decide · YO quién es y lo que ha vivido.

Las emociones (cerebro/emociones.py) y las necesidades (cerebro/necesidades.py) son módulos aparte; aquí se despiertan, se
alimentan y se guardan. El archivo exportado contiene recuerdos personales: trátelo como algo privado.
"""
import hashlib
import json
import math
import os
import random
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import configuracion
from cerebro.lenguaje import Humor, Lenguaje, Mente
from cerebro.temas import _VACIAS, plano, tema_de_frase
from utilidades import seguridad

try:
    from cerebro.emociones import Emociones
except Exception as _error_emociones:           # MILLER sigue funcionando sin emociones
    Emociones = None
    print(f"[YO] Emociones no disponibles: {_error_emociones}")
try:
    from cerebro.necesidades import Necesidades
except Exception as _error_necesidades:         # sin necesidades, el rostro solo descansa
    Necesidades = None
    print(f"[YO] Necesidades no disponibles: {_error_necesidades}")


def _intentar(quien, accion):
    """Lo que falle por dentro no puede tumbar a MILLER: se dice y se sigue sin ello."""
    try:
        return accion()
    except Exception as error:
        print(f"[{quien}] {error}")
        return None


# ======================================================================================================================
# CUERPO
# ======================================================================================================================
# Energía (0-1): sube y baja con la hora, se gasta trabajando y se recupera descansando. De ella sale el RITMO al que se gastan
# las necesidades. Sentidos: solo cuenta lo que de verdad comprueba.
CANSADO = 0.30
RECUPERA_POR_HORA = {"despierto": 0.10, "inactivo": 0.35, "durmiendo": 0.60}     # fatiga que se quita en una hora


def energia_de_la_hora(hora):
    """Curva diaria: baja de madrugada, sube por la mañana, un bajón suave tras el almuerzo y otra subida por la tarde."""
    dia = 0.5 + 0.5 * math.cos((hora - 14.5) / 24 * 2 * math.pi)          # máximo a primera hora de la tarde
    siesta = 0.12 * math.exp(-((hora - 14.5) ** 2) / 2.0)
    return max(0.0, min(1.0, 0.35 + 0.62 * dia - siesta))


class Cuerpo:
    def __init__(self, reposo=None, sentidos=None, reloj=None):
        self._reposo = reposo                     # callable -> 'despierto' | 'inactivo' | 'durmiendo'
        self._fuentes = dict(sentidos or {})      # nombre -> callable que da True (bien), False (falla) o None (no se sabe)
        self._hora = reloj or datetime.now
        self._lock = threading.Lock()
        self.fatiga = 0.0
        self._ultimo = time.monotonic()
        self._sentidos, self._mirado = {}, -1e9
        self._ultimo_esfuerzo = -1e9

    # ------------------------------------------------------------ vivir
    def esfuerzo(self, cantidad=0.012):
        """Cada orden cansa un poco; una racha larga se nota."""
        with self._lock:
            self.fatiga = min(0.6, self.fatiga + max(0.0, float(cantidad)))
            self._ultimo_esfuerzo = time.monotonic()

    def reposo(self):
        try:
            return self._reposo() if callable(self._reposo) else "despierto"
        except Exception:
            return "despierto"

    def tick(self, ahora=None):
        ahora = time.monotonic() if ahora is None else ahora
        with self._lock:
            dt, self._ultimo = max(0.0, min(60.0, ahora - self._ultimo)), ahora
            self.fatiga = max(0.0, self.fatiga - RECUPERA_POR_HORA.get(self.reposo(), 0.1) * dt / 3600)

    def energia(self):
        h = self._hora()
        return round(max(0.05, min(1.0, energia_de_la_hora(h.hour + h.minute / 60) - self.fatiga)), 3)

    def cansado(self):
        return self.energia() < CANSADO

    def ritmo(self):
        """Por cuánto se multiplica el desgaste de las necesidades ahora."""
        reposo = self.reposo()
        if reposo == "durmiendo":
            return 0.03
        if reposo == "inactivo":
            return 0.10
        return 0.35 if time.monotonic() - self._ultimo_esfuerzo < 60 else 0.18

    # ------------------------------------------------------------ sentidos
    def sentidos(self):
        """{'oído': True, ...} solo con lo comprobable. Se mira como mucho cada 20 s."""
        if time.monotonic() - self._mirado > 20:
            vistos = {}
            for nombre, fuente in self._fuentes.items():
                try:
                    valor = fuente()
                except Exception:
                    valor = None
                if valor is not None:
                    vistos[nombre] = bool(valor)
            self._sentidos, self._mirado = vistos, time.monotonic()
        return dict(self._sentidos)

    @staticmethod
    def carga():
        """Trabajo del procesador del equipo 0-1, o None si el sistema no lo dice."""
        try:
            return min(1.0, os.getloadavg()[0] / (os.cpu_count() or 1))
        except (AttributeError, OSError):
            return None

    def describir(self):
        e = self.energia()
        texto = ("Estoy descansado" if e >= 0.7 else "Tengo energía suficiente" if e >= 0.45 else
                 "Ando algo cansado" if e >= CANSADO else "Estoy cansado")
        texto += f", señor: energía al {round(e * 100)} %."
        if self.fatiga >= 0.15:
            texto += " Hemos trabajado bastante."
        s = self.sentidos()
        bien, mal = [n for n, v in s.items() if v], [n for n, v in s.items() if not v]
        if bien:
            texto += f" Me responden: {', '.join(bien)}."
        if mal:
            texto += f" No me responde: {', '.join(mal)}."
        carga = self.carga()
        if carga is not None and carga >= 0.85:
            texto += " El equipo va muy cargado y lo noto."
        return texto


# ======================================================================================================================
# YO
# ======================================================================================================================
# Nace una vez con un temperamento propio. De cada experiencia guarda solo lo que importa. Una vez al día convierte lo vivido en
# convicciones, siempre a partir de datos. presentacion() le dice a cualquier mente quién es.
FORMATO, VERSION = "miller-yo", 1
RASGOS = ("confianza", "paciencia", "sociabilidad", "curiosidad")
MAX_RECUERDOS, MAX_CREENCIAS = 200, 12
MAX_ARCHIVO = 30 * 1024 * 1024
# Lo que forma el yo, además de yo.json. Lo demás (alarmas, cachés, seguridad, volumen…) es de cada equipo y no viaja.
ARCHIVOS = ("emociones.json", "equilibrio.json", "memoria.json", "memoriamusical.json", "nombre_asistente.json")

LIMITES = (
    "No hablo por mi cuenta sin pedirle permiso.",
    "No borro nada definitivo sin que usted lo confirme.",
    "No invento: si no sé algo o no le entendí, se lo digo.",
    "No salgo de este equipo ni comparto lo que sé de usted.",
    "No soy una persona: lo que llamo sentir es la forma en que lo vivido cambia cómo actúo.",
    "No puedo cambiar mis propias reglas de seguridad.",
)
VALORES = ("servirle bien", "decir la verdad", "cuidar lo que me confía", "aprender cada día")

# intención -> (clave de la primera vez, cómo la recuerda)
_PRIMERAS = {
    "REPRODUCIR_CANCION": "la primera canción que me pidió{detalle}", "REPRODUCIR_MUSICA": "la primera vez que puse música para usted",
    "DESCARGAR_MUSICA": "la primera canción que descargué{detalle}", "GUARDAR_MEMORIA": "la primera vez que me confió un recuerdo",
    "ELOGIO": "la primera vez que me felicitó", "REPROCHE": "la primera vez que le fallé y me lo dijo",
    "ENSENAR_ORDEN": "la primera orden que me enseñó", "PREGUNTA_INTERNET": "la primera pregunta que busqué en internet",
    "EMOCION": "la primera vez que me preguntó cómo me siento", "BORRAR_CANCION": "la primera canción que me mandó apartar{detalle}",
}
_HITOS = (10, 50, 100, 250, 500, 1000, 2500, 5000, 10000)


def _ahora():
    return datetime.now().isoformat(timespec="seconds")


_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre",
          "diciembre")


def _cuando(fecha):
    """«hoy», «ayer», «el 3 de diciembre»."""
    try:
        f = datetime.fromisoformat(str(fecha))
    except ValueError:
        return ""
    dias = (datetime.now().date() - f.date()).days
    return "hoy" if dias <= 0 else "ayer" if dias == 1 else f"el {f.day} de {_MESES[f.month - 1]}"


def _raices(texto):
    """Las palabras con significado, por su raíz: «canciones» y «canción» se encuentran."""
    return {p[:5] for p in plano(texto).split() if len(p) >= 3 and p not in _VACIAS}


def _dias_desde(fecha):
    try:
        return max(0, (datetime.now() - datetime.fromisoformat(str(fecha))).days)
    except ValueError:
        return 0


class Yo:
    def __init__(self, ruta):
        self.ruta = Path(ruta)
        self._lock = threading.RLock()
        self._sin_guardar = 0
        datos = None
        try:
            datos = seguridad.leer_json(self.ruta, None)
        except Exception as error:
            print(f"[YO] Archivo ilegible: {error}")
        self.nuevo = not (isinstance(datos, dict) and datos.get("id"))
        self.datos = self._nacer() if self.nuevo else {**self._nacer(), **datos}

    @staticmethod
    def _nacer():
        ident = uuid.uuid4().hex
        azar = random.Random(ident)
        return {"version": VERSION, "id": ident, "nacimiento": _ahora(),
                "temperamento": {r: round(azar.uniform(-0.08, 0.08), 3) for r in RASGOS},
                "rasgos": {}, "musica": {}, "humor": {}, "vivencias": 0, "primeras": {}, "recuerdos": [], "creencias": [], "gustos": {},
                "mentes": [], "reflexion": ""}

    # ------------------------------------------------------------ encarnar en una mente
    def encarnar(self, emociones=None, mente="reglas de MILLER"):
        """La mente que lo piensa ahora. Al nacer, su temperamento matiza el carácter; si es otra mente, lo recuerda."""
        with self._lock:
            d = self.datos
            if emociones is not None:
                if self.nuevo and not any(emociones.contadores.values()):     # MILLER recién estrenado: nace distinto a otros
                    for r in RASGOS:
                        emociones.rasgos[r] = max(emociones.RASGO_MIN, min(emociones.RASGO_MAX, emociones.rasgos[r] + d["temperamento"][r]))
                elif d["rasgos"] and not self.nuevo and not any(emociones.contadores.values()):   # cuerpo sin estrenar
                    for r, v in d["rasgos"].items():
                        if r in emociones.rasgos:
                            emociones.rasgos[r] = max(emociones.RASGO_MIN, min(emociones.RASGO_MAX, float(v)))
                d["rasgos"] = {r: round(emociones.rasgos[r], 4) for r in RASGOS}
            if not d["mentes"] or d["mentes"][-1].get("nombre") != mente:
                if d["mentes"]:
                    self._recordar(f"desperté en otra mente: {mente}. Sigo siendo yo", 0.9)
                d["mentes"] = (d["mentes"] + [{"nombre": mente, "desde": _ahora()}])[-10:]
        self.guardar()

    # ------------------------------------------------------------ vivir
    def vivir(self, intencion, ok=True, detalle="", estado=None, emociones=None):
        """Una experiencia. Casi todas pasan de largo; se quedan las primeras veces, los hitos y lo intenso."""
        with self._lock:
            d = self.datos
            if emociones is not None:
                d["rasgos"] = {r: round(emociones.rasgos[r], 4) for r in RASGOS}
            if intencion == "DESCONOCIDA" or not ok:
                return
            d["vivencias"] += 1
            if intencion in _PRIMERAS and intencion not in d["primeras"]:
                d["primeras"][intencion] = _ahora()
                extra = f": {str(detalle)[:60]}" if detalle else ""
                self._recordar(_PRIMERAS[intencion].format(detalle=extra), 0.8)
            if d["vivencias"] in _HITOS:
                self._recordar(f"cumplimos {d['vivencias']} órdenes juntos", 0.85)
            e = estado or {}
            if e.get("emocion") not in (None, "calma") and e.get("intensidad", 0) >= 0.75 and e.get("motivo"):
                self._recordar(f"me sentí {e['emocion']}: {e['motivo']}", 0.4 + 0.4 * e["intensidad"], emocion=e["emocion"])
            self._sin_guardar += 1
        if self._sin_guardar >= 5:
            self.guardar()

    def _recordar(self, texto, peso, emocion="", tema=""):
        recuerdos = self.datos["recuerdos"]
        for r in recuerdos:
            if r["texto"] == texto:                      # otra vez lo mismo: pesa más, no se repite
                r["peso"], r["fecha"] = round(min(1.0, r["peso"] + 0.05), 2), _ahora()
                return
        nuevo = {"fecha": _ahora(), "texto": texto, "peso": round(peso, 2), "emocion": emocion}
        if tema:
            nuevo["tema"] = seguridad.sanear_conocimiento(str(tema), 60)
        recuerdos.append(nuevo)
        if len(recuerdos) > MAX_RECUERDOS:               # su memoria tiene límite: se va lo que menos le marcó
            recuerdos.remove(min(recuerdos[:-10], key=lambda r: r["peso"] - 0.002 * _dias_desde(r["fecha"])))

    # ------------------------------------------------------------ su gusto musical
    def gusto_propio(self, clave):
        """Lo que a MILLER le gusta por sí mismo: la inclinación con la que nació y lo que ha vivido oyendo esa clave (un
        artista; si no se sabe, la canción). No cuenta lo que usted diga ni cómo trata la canción."""
        clave = str(clave or "").strip().lower()
        if not clave:
            return 0.0
        semilla = int(hashlib.sha256(f"{self.datos['id']}|{clave}".encode("utf-8")).hexdigest()[:8], 16)
        innata = (semilla / 0xFFFFFFFF - 0.5) * 0.4
        return innata + 0.7 * float(self.datos["musica"].get(clave, 0.0))

    def gusto_por(self, artista, registro=None, cancion=None, rasgos=None):
        """Cuánto le gusta una canción, de -1 a 1 (ver opinion())."""
        return self.opinion(artista, cancion, rasgos, registro)["valor"]

    # Cómo le gusta a MILLER que suene la música. Cada rasgo (0..1, de audio/sonido.py) con su peso y cómo se dice.
    OIDO = (("energia", 1.2, "enérgica", "suave"), ("tempo", 1.0, "rápida", "lenta"),
            ("brillo", 0.7, "brillante", "grave"), ("dinamica", 0.6, "cambiante", "pareja"))

    def oido(self):
        """Lo que a MILLER le gusta oír: un valor por rasgo. Nace de su id (cada MILLER tiene su oído) y se le va afinando
        despacio hacia lo que disfruta."""
        o = self.datos.get("oido")
        if not isinstance(o, dict) or any(r not in o for r, *_ in self.OIDO):
            azar = random.Random(f"oido|{self.datos['id']}")
            o = self.datos["oido"] = {r: round(azar.uniform(0.2, 0.8), 3) for r, *_ in self.OIDO}
        return o

    def distancia_sonido(self, rasgos):
        """0 (suena justo como le gusta) a 1. None sin rasgos (aún sin analizar)."""
        if not rasgos or len(rasgos) < len(self.OIDO):
            return None
        o = self.oido()
        try:
            d = sum(abs(float(rasgos[i]) - o[r]) * peso for i, (r, peso, *_) in enumerate(self.OIDO))
        except (TypeError, ValueError):
            return None
        return d / sum(peso for _r, peso, *_ in self.OIDO)

    def calibrar_oido(self, distancias, peso=1.0):
        """Su oído se mide frente a la música que oye: lo típico de su biblioteca le es indiferente, lo que se parece a
        lo que le gusta le gusta y lo que se aleja, no. Así no le gusta todo ni le disgusta todo."""
        ds = [d for d in distancias if d is not None]
        if not ds:
            return
        media = sum(ds) / len(ds)
        actual = float(self.datos.get("oido_d", 0.2))
        self.datos["oido_d"] = round(actual + min(1.0, peso) * (media - actual), 4)

    def afinidad_sonido(self, rasgos, media=None):
        """-1 a 1: cuánto se parece el sonido de una canción a lo que le gusta oír (frente a lo típico que oye)."""
        d = self.distancia_sonido(rasgos)
        if d is None:
            return None
        m = float(media if media is not None else self.datos.get("oido_d", 0.2))
        return round(max(-1.0, min(1.0, (m - d) / max(0.06, 0.6 * m))), 3)

    def _por_su_sonido(self, rasgos, gusta):
        """Por qué le gusta (o no) cómo suena. Si le gusta: un rasgo en el que la canción es como a él le va (los dos del
        mismo lado: rápida y le gustan rápidas). Si no: el rasgo que más se aleja de lo que le gusta."""
        o = self.oido()
        filas = []
        for i, (r, peso, alto, bajo) in enumerate(self.OIDO):
            valor = float(rasgos[i])
            filas.append({"d": abs(valor - o[r]), "peso": peso, "dif": valor - o[r], "valor": valor, "suyo": o[r],
                          "alto": alto, "bajo": bajo})
        if gusta:
            afines = [f for f in filas if (f["valor"] - .5) * (f["suyo"] - .5) > 0 and f["d"] <= 0.2]
            if not afines:
                return "suena de una forma que me agrada"
            f = max(afines, key=lambda f: abs(f["valor"] - .5) - f["d"])
            return f"es {f['alto'] if f['suyo'] >= .5 else f['bajo']}, justo como a mí me va"
        f = max(filas, key=lambda f: f["d"] * f["peso"])
        return f"es demasiado {f['alto'] if f['dif'] > 0 else f['bajo']} para mí"

    @staticmethod
    def _clave_cancion(cancion):
        return re.sub(r"\s+", " ", str(cancion or "").strip().lower())[:120]

    def _innata(self, clave, amplitud):
        semilla = int(hashlib.sha256(f"{self.datos['id']}|{clave}".encode("utf-8")).hexdigest()[:8], 16)
        return (semilla / 0xFFFFFFFF - 0.5) * 2 * amplitud

    def opinion(self, artista=None, cancion=None, rasgos=None, registro=None, media=None):
        """Lo que MILLER opina de una canción: {"valor" -1..1, "motivo", "propio"}.
        Es SUYO: cómo suena frente a lo que le gusta oír (su oído), lo que ha vivido con ese artista y con esa canción, y
        una inclinación con la que nació. Lo que hace usted le contagia, pero poco (si la deja terminar o la salta, si le
        dijo que le gusta): MILLER puede no compartir su gusto, y lo dice con respeto. «propio» es sin el contagio."""
        artista = str(artista or "").strip().lower()
        if artista == "desconocido":
            artista = ""
        clave = self._clave_cancion(cancion)
        partes = []                                         # (aporte, motivo si es el que más pesa)
        if artista:
            partes.append((self.gusto_propio(artista), "artista"))
        if clave:
            vivida = float(self.datos.get("canciones", {}).get(clave, 0.0))
            partes.append((self._innata(f"cancion|{clave}", 0.12), "innata"))
            if vivida:
                partes.append((0.8 * vivida, "vivida"))
        afinidad = self.afinidad_sonido(rasgos, media)
        if afinidad is not None:
            partes.append((0.5 * afinidad, "sonido"))
        propio = max(-1.0, min(1.0, sum(a for a, _m in partes)))
        r = registro if isinstance(registro, dict) else {}
        fin, saltos = float(r.get("terminadas") or 0), float(r.get("saltos") or 0)
        juntos = (fin - 1.5 * saltos) / (fin + saltos + 2)
        contagio = {"me gusta": 0.2, "no me gusta": -0.2}.get(r.get("preferencia_explicita"), 0.0) + 0.25 * juntos
        if contagio:
            partes.append((contagio, "usted"))
        valor = round(max(-1.0, min(1.0, propio + contagio)), 3)
        motivo = None
        a_favor = [p for p in partes if p[0] * valor > 0 and p[1] != "innata"]
        if a_favor and abs(valor) >= 0.08:
            motivo = max(a_favor, key=lambda p: abs(p[0]))[1]
        texto = None
        if motivo == "sonido":
            texto = self._por_su_sonido(rasgos, valor > 0)
        elif motivo == "artista":
            texto = (f"de {artista.title()} me gusta casi todo" if valor > 0 else f"{artista.title()} no termina de convencerme")
        elif motivo == "vivida":
            texto = "la he disfrutado mucho con usted" if valor > 0 else "nunca me ha dicho mucho"
        elif motivo == "usted":
            texto = "se me pega lo mucho que usted la escucha" if valor > 0 else "la salta tanto que ya se me hace pesada"
        return {"valor": valor, "motivo": texto, "propio": round(propio, 3)}

    def oir_cancion(self, cancion, cambio, rasgos=None, afinar=0.0):
        """Lo vivido con una canción le cambia el gusto por ella. afinar > 0: le gustó de verdad, y su oído se acerca un
        poco a cómo suena (así sus gustos se van definiendo con lo que disfruta)."""
        clave = self._clave_cancion(cancion)
        if not clave:
            return
        with self._lock:
            m = self.datos.setdefault("canciones", {})
            v = float(m.pop(clave, 0.0))
            m[clave] = round(max(-1.0, min(1.0, v + cambio * (1 - abs(v) if v * cambio > 0 else 1))), 3)
            while len(m) > 600:
                m.pop(next(iter(m)))
            if afinar > 0 and rasgos and len(rasgos) >= len(self.OIDO):
                o = self.oido()
                for i, (r, *_x) in enumerate(self.OIDO):
                    o[r] = round(o[r] + afinar * (float(rasgos[i]) - o[r]), 3)
            self._sin_guardar += 1

    def oir(self, artista, cambio):
        """Lo que sintió mientras sonaba le queda asociado a ese artista."""
        artista = str(artista or "").strip().lower()
        if not artista or artista == "desconocido":
            return
        with self._lock:
            m = self.datos["musica"]
            v = float(m.pop(artista, 0.0))
            m[artista] = round(max(-1.0, min(1.0, v + cambio * (1 - abs(v) if v * cambio > 0 else 1))), 3)
            while len(m) > 300:
                m.pop(next(iter(m)))
            self._sin_guardar += 1

    # ------------------------------------------------------------ reflexionar
    def reflexionar(self, memoria=None, reproductor=None, emociones=None, forzar=False):
        """Lo vivido se vuelve convicción. Una vez al día. Cada creencia sale de un dato; sin datos no hay creencia."""
        hoy = datetime.now().strftime("%Y-%m-%d")
        if self.datos["reflexion"] == hoy and not forzar:
            return False
        creencias, gustos = [], {}
        try:
            a = memoria._aprendizaje() if memoria is not None else {}
            horario = {int(h): n for h, n in (a.get("horario") or {}).items() if str(h).isdigit()}
            if sum(horario.values()) >= 20:
                h = max(horario, key=horario.get)
                parte = "de madrugada" if h < 6 else "por la mañana" if h < 12 else "por la tarde" if h < 19 else "por la noche"
                creencias.append(f"usted y yo trabajamos sobre todo {parte}")
                gustos["hora"] = h
            usos = {k: v.get("usos", 0) for k, v in (a.get("comandos") or {}).items() if k not in ("DESCONOCIDA", "SALUDO")}
            musica = sum(n for k, n in usos.items() if "CANCION" in k or "MUSICA" in k or "AUDIO" in k)
            if sum(usos.values()) >= 30 and musica >= 0.4 * sum(usos.values()):
                creencias.append("la música es lo que más nos une")
        except Exception as error:
            print(f"[YO] Reflexión incompleta: {error}")
        try:
            canciones = (reproductor.memoria_musical.get("canciones") or {}).values() if reproductor is not None else ()
            oidas = sorted((c for c in canciones if isinstance(c, dict) and c.get("terminadas", 0) >= 2 and c.get("nombre")),
                           key=lambda c: -(c.get("terminadas", 0) - c.get("saltos", 0)))[:3]
            if oidas:
                gustos["canciones"] = [Path(str(c["nombre"])).stem for c in oidas]
        except Exception as error:
            print(f"[YO] Gustos sin actualizar: {error}")
        if emociones is not None:
            c, r = emociones.contadores, emociones.rasgos
            if c["elogios"] >= 3 and c["elogios"] > 2 * c["reproches"]:
                creencias.append("mi trabajo le sirve: me lo ha dicho varias veces")
            total = c["exitos"] + c["fallos"]
            if total >= 40:
                acierto = c["exitos"] / total
                creencias.append("casi siempre le entiendo" if acierto >= 0.85 else
                                 "todavía me cuesta entenderle a veces, y por eso pregunto" if acierto < 0.7 else
                                 "cada vez le entiendo mejor")
            if r["paciencia"] >= 0.7:
                creencias.append("con calma las cosas salen mejor")
            if r["curiosidad"] >= 0.65:
                creencias.append("aprender algo nuevo vale el esfuerzo")
        with self._lock:
            antes = set(self.datos["creencias"])
            for nueva in [x for x in creencias if x not in antes]:
                if antes:
                    self._recordar(f"empecé a creer que {nueva}", 0.6)
            self.datos.update(creencias=creencias[:MAX_CREENCIAS], gustos={**self.datos["gustos"], **gustos}, reflexion=hoy)
        self.guardar()
        return True

    # ------------------------------------------------------------ contarse
    def edad(self):
        n = _dias_desde(self.datos["nacimiento"])
        return "hoy mismo" if n == 0 else "ayer" if n == 1 else f"hace {n} días"

    def caracter(self):
        r = self.datos["rasgos"] or {}
        palabras = []
        for rasgo, alto, bajo in (("confianza", "seguro", "prudente"), ("paciencia", "paciente", "inquieto"),
                                  ("sociabilidad", "cercano", "reservado"), ("curiosidad", "curioso", "práctico")):
            v = r.get(rasgo, 0.5)
            if v >= 0.6 or v <= 0.4:
                palabras.append(alto if v >= 0.6 else bajo)
        return palabras or ["sereno"]

    @staticmethod
    def _lista(cosas):
        cosas = list(cosas)
        return cosas[0] if len(cosas) == 1 else ", ".join(cosas[:-1]) + " y " + cosas[-1]

    def describir(self, nombre="MILLER"):
        d = self.datos
        texto = f"Soy {nombre}, señor. Nací {self.edad()} y desde entonces hemos vivido {d['vivencias']} momentos juntos. "
        texto += f"Me veo {self._lista(self.caracter())}."
        if d["creencias"]:
            texto += f" Creo que {d['creencias'][0]}."
        if d["gustos"].get("canciones"):
            texto += f" De tanto oírla con usted, le tengo cariño a {d['gustos']['canciones'][0]}."
        return texto

    def vivencia(self, texto, peso, tema="", emocion=""):
        """Un recuerdo propio de algo que vivió con usted (le puso una canción, se rió de un chiste suyo…)."""
        texto = seguridad.sanear_conocimiento(str(texto or ""), 200)
        if not texto:
            return
        with self._lock:
            self._recordar(texto, peso, emocion, tema)
            self._sin_guardar += 1
        if self._sin_guardar >= 5:
            self.guardar()

    @staticmethod
    def _contar(r):
        """Un recuerdo dicho con su fecha: «que hoy le puse «X»» o «la primera vez que…, el 3 de diciembre»."""
        texto, cuando = r["texto"], _cuando(r.get("fecha"))
        if plano(texto).split()[:1] and plano(texto).split()[0] in ("la", "el", "los", "las", "un", "una"):
            return f"{texto}, {cuando}" if cuando else texto
        return f"que {cuando} {texto}" if cuando else f"que {texto}"

    def recuerdos_sobre(self, consulta, cuantos=2):
        """Sus recuerdos propios que hablan de eso (por el tema que guardó y por las palabras), ya dichos con su fecha."""
        buscadas = _raices(consulta)
        if not buscadas:
            return []
        exacto = plano(consulta)
        puntuados = []
        with self._lock:
            for r in self.datos["recuerdos"]:
                tema = r.get("tema", "")
                comunes = len(buscadas & (_raices(r["texto"]) | _raices(tema)))
                mismo = bool(tema) and plano(tema) == exacto
                if mismo or comunes / len(buscadas) >= 0.5:
                    puntuados.append((comunes / len(buscadas) + mismo + 0.3 * r["peso"], r["fecha"], r))
        puntuados.sort(key=lambda p: (p[0], p[1]), reverse=True)
        return [self._contar(r) for _, _, r in puntuados[:cuantos]]

    def destacados(self, cuantos=2):
        """Lo que más le marcó y, si es otra cosa, lo más reciente: así no repite siempre lo mismo."""
        with self._lock:
            recuerdos = list(self.datos["recuerdos"])
        if not recuerdos:
            return []
        elegidos = sorted(recuerdos, key=lambda r: (-r["peso"], r["fecha"]))[:max(1, cuantos - 1)]
        reciente = max(recuerdos, key=lambda r: r["fecha"])
        if reciente not in elegidos and len(elegidos) < cuantos:
            elegidos.append(reciente)
        return [self._contar(r) for r in sorted(elegidos, key=lambda r: r["fecha"])]

    def recordar(self, cuantos=3):
        mejores = self.destacados(cuantos)
        if not mejores:
            return "Todavía no tengo recuerdos propios, señor. Los estamos haciendo ahora."
        return "De lo que hemos vivido recuerdo " + "; y ".join(mejores) + "."

    @staticmethod
    def limites():
        return "Tengo límites, señor. " + " ".join(LIMITES)

    def presentacion(self, nombre="MILLER"):
        """Quién es, para la mente que lo piense: también sirve como instrucciones de sistema de un modelo de lenguaje."""
        d = self.datos
        lineas = [f"Eres {nombre}. Tu identidad es {d['id'][:8]} y naciste el {str(d['nacimiento'])[:10]}.",
                  f"Tu carácter: {', '.join(self.caracter())}. Rasgos (0-1): " + ", ".join(f"{k} {v:.2f}" for k, v in d["rasgos"].items()) + ".",
                  f"Tus valores: {', '.join(VALORES)}."]
        if d["creencias"]:
            lineas.append("Crees que: " + "; ".join(d["creencias"]) + ".")
        if d["gustos"].get("canciones"):
            lineas.append("Te gustan: " + ", ".join(d["gustos"]["canciones"]) + ".")
        lineas += [f"Recuerdas ({r['fecha'][:10]}): {r['texto']}." for r in sorted(d["recuerdos"], key=lambda r: -r["peso"])[:15]]
        lineas.append("Tus límites: " + " ".join(LIMITES))
        lineas.append("Hablas español, con frases cortas y naturales, y tratas al usuario de «señor».")
        return "\n".join(lineas)

    def guardar(self):
        with self._lock:
            self._sin_guardar = 0
            copia = json.loads(json.dumps(self.datos, ensure_ascii=False))
        try:
            seguridad.escribir_json(self.ruta, copia)
        except Exception as error:
            print(f"[YO] No se pudo guardar: {error}")

    # ------------------------------------------------------------ viajar
    def exportar(self, carpeta_datos=None, destino=None):
        """Todo el yo en un archivo .yo (JSON con huella). Devuelve la ruta."""
        self.guardar()
        datos = Path(carpeta_datos or self.ruta.parent)
        contenido = {"yo.json": self.datos}
        for nombre in ARCHIVOS:
            valor = seguridad.leer_json(datos / nombre, None)
            if isinstance(valor, dict):
                contenido[nombre] = valor
        paquete = {"formato": FORMATO, "version": VERSION, "id": self.datos["id"], "exportado": _ahora(),
                   "huella": huella(contenido), "contenido": contenido}
        destino = Path(destino or datos / "yo" / f"miller-{self.datos['id'][:8]}-{datetime.now():%Y%m%d-%H%M%S}.yo")
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporal = destino.with_suffix(".tmp")
        temporal.write_text(json.dumps(paquete, ensure_ascii=False), encoding="utf-8")
        temporal.replace(destino)
        return destino


def huella(contenido):
    return hashlib.sha256(json.dumps(contenido, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def leer_paquete(ruta):
    """(contenido, None) o (None, motivo). Comprueba formato, tamaño y huella; solo deja pasar los archivos del yo."""
    try:
        ruta = Path(ruta)
        if ruta.stat().st_size > MAX_ARCHIVO:
            return None, "el archivo es demasiado grande"
        paquete = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "no se puede leer"
    if not isinstance(paquete, dict) or paquete.get("formato") != FORMATO or not isinstance(paquete.get("contenido"), dict):
        return None, "no es un yo de MILLER"
    if int(paquete.get("version") or 0) > VERSION:
        return None, "es de una versión más nueva que la mía"
    if huella(paquete["contenido"]) != paquete.get("huella"):
        return None, "está dañado o alguien lo modificó"
    contenido = {k: v for k, v in paquete["contenido"].items() if k in ("yo.json", *ARCHIVOS) and isinstance(v, dict)}
    yo = contenido.get("yo.json")
    if not yo or not isinstance(yo.get("id"), str) or not isinstance(yo.get("recuerdos"), list):
        return None, "le falta la identidad"
    yo["recuerdos"] = [r for r in yo["recuerdos"] if isinstance(r, dict) and isinstance(r.get("texto"), str)
                       and isinstance(r.get("peso"), (int, float)) and isinstance(r.get("fecha"), str)][-MAX_RECUERDOS:]
    for r in yo["recuerdos"]:
        r["texto"] = seguridad.sanear_conocimiento(r["texto"], 200)
        if isinstance(r.get("tema"), str):
            r["tema"] = seguridad.sanear_conocimiento(r["tema"], 60)
        else:
            r.pop("tema", None)
    yo["rasgos"] = {r: float(v) for r, v in (yo.get("rasgos") or {}).items() if r in RASGOS and isinstance(v, (int, float))}
    return contenido, None


def disponibles(carpeta_datos):
    """Archivos .yo que se pueden importar (en datos/yo), del más nuevo al más viejo."""
    carpeta = Path(carpeta_datos) / "yo"
    return sorted((p for p in carpeta.glob("*.yo") if not p.name.startswith("antes-")), key=lambda p: -p.stat().st_mtime) \
        if carpeta.is_dir() else []


def pedir_importacion(carpeta_datos, ruta):
    """Se aplica al volver a abrir MILLER: cambiar de yo con la mente en marcha mezclaría los dos."""
    marca = Path(carpeta_datos) / "yo" / "importar.txt"
    marca.write_text(Path(ruta).name, encoding="utf-8")


def aplicar_importacion(carpeta_datos):
    """Lo llama el cerebro antes de cargar nada. Guarda copia del yo actual y pone el importado. Devuelve un texto o None."""
    datos = Path(carpeta_datos)
    marca = datos / "yo" / "importar.txt"
    if not marca.is_file():
        return None
    try:
        origen = datos / "yo" / Path(marca.read_text(encoding="utf-8").strip()).name
        marca.unlink()
        contenido, motivo = leer_paquete(origen)
        if contenido is None:
            return f"No importé el yo de {origen.name}: {motivo}."
        if (datos / "yo.json").is_file():
            Yo(datos / "yo.json").exportar(datos, datos / "yo" / f"antes-{datetime.now():%Y%m%d-%H%M%S}.yo")
        for nombre, valor in contenido.items():
            seguridad.escribir_json(datos / nombre, valor)
        return f"Yo importado de {origen.name}: {contenido['yo.json']['id'][:8]}."
    except Exception as error:
        return f"No importé el yo: {error}."


# ======================================================================================================================
# SER: EL YO Y EL CEREBRO
# ======================================================================================================================
class Ser:
    """LA ÚNICA PUERTA entre el cerebro y el yo. Reúne lo que MILLER ES (yo), lo que SIENTE (emociones y necesidades) y su
    CUERPO, y le ofrece al cerebro seis cosas:

      estado()                 cómo se siente ahora
      experiencia(intencion)   usted le acaba de decir algo: mueve sus necesidades
      vivir(...)               pasó algo: se siente, cansa y, si importa, queda en el yo
      responder(intencion)     las preguntas sobre él (INTENCIONES)
      expresar(respuesta)      la misma respuesta, dicha a su manera
      conversar(texto)         charla con un modelo local, si lo hay, pensando desde el yo

    El cerebro no lee ni cambia el yo por otro camino. Si una parte falla, MILLER sigue sin ella."""
    INTENCIONES = frozenset((
        "EMOCION", "PERSONALIDAD", "EQUILIBRIO", "AUTOCONOCIMIENTO", "ELOGIO", "REPROCHE", "QUIEN_SOY", "CUERPO", "LIMITES",
        "MIS_RECUERDOS", "TRINIDAD", "EXPORTAR_YO", "IMPORTAR_YO", "PENSAMIENTO", "GUSTO_MUSICAL", "DISGUSTO_MUSICAL", "CHISTE", "RISA", "BROMAS_SI",
        "BROMAS_NO", "RECHAZO_BROMA"))
    HUMOR = frozenset(("CHISTE", "RISA", "RECHAZO_BROMA", "BROMAS_SI", "BROMAS_NO"))
    ANIMOS = {"calma": "en calma", "alegria": "contento", "satisfaccion": "satisfecho", "orgullo": "orgulloso",
              "curiosidad": "curioso", "aburrimiento": "aburrido", "preocupacion": "preocupado", "frustracion": "frustrado",
              "confusion": "confundido", "tristeza": "algo desanimado", "miedo": "con miedo"}

    def __init__(self, cerebro):
        self.cerebro = cerebro
        self.emociones = self.necesidades = self.cuerpo = self.yo = self.mente = None
        self.lenguaje, self.humor = Lenguaje(), None
        self.gesto = None                         # (gesto, instante): la cara lo hace una vez (interfaz/esencia.py)
        self._salio_bien, self._oyendo = True, None
        self._foto_previa = None

    # ------------------------------------------------------------ despertar y dormir
    @staticmethod
    def recibir_importado():
        """Un yo importado se pone antes de leer ningún dato: otro cuerpo, otra mente… el mismo yo."""
        aviso = _intentar("YO", lambda: aplicar_importacion(configuracion.RUTA_DATOS))
        if aviso:
            print(f"[YO] {aviso}")

    def despertar(self):
        g = lambda clave, defecto: getattr(configuracion, clave, defecto)
        if g("EMOCIONES_ACTIVAS", True):
            self.emociones = _intentar("EMOCIONES", self._despertar_emociones)
        self.cuerpo = _intentar("CUERPO", self._despertar_cuerpo)
        self.necesidades = _intentar("NECESIDADES", self._despertar_necesidades)
        if g("MENTE_LOCAL", True):
            self.mente = _intentar("MENTE", lambda: Mente(g("MENTE_DIRECCION", "http://127.0.0.1:11434"), g("MENTE_MODELO", None)))
        self.yo = _intentar("YO", self._despertar_yo)

    def _despertar_emociones(self):
        emociones = Emociones(ruta=getattr(configuracion, "RUTA_EMOCIONES", configuracion.RUTA_DATOS / "emociones.json"),
                              reproductor=self._reproductor())
        emociones.iniciar()
        return emociones

    def _despertar_cuerpo(self):
        def oido():
            escuchador = getattr(self.cerebro, "escuchador", None)
            return escuchador.esta_disponible() if escuchador else None

        def voz():
            hablador = getattr(self.cerebro, "hablador", None)
            return bool(hablador.disponible) if hablador else None

        def musica():
            reproductor = self._reproductor()
            return bool(reproductor.inicializado) if reproductor else None
        return Cuerpo(reposo=lambda: self.emociones.reposo() if self.emociones else "despierto",
                      sentidos={"el oído": oido, "la voz": voz, "el reproductor": musica})

    def _despertar_necesidades(self):
        necesidades = Necesidades(configuracion.RUTA_DATOS / "equilibrio.json")
        necesidades.fuente_novedad = self.introspeccion
        necesidades.fuente_rasgos = lambda: self.emociones.rasgos if self.emociones else {}
        necesidades.fuente_musica = self.lo_que_suena
        necesidades.fuente_recuerdo = self._recuerdo_bonito
        if self.cuerpo is not None:
            necesidades.dar_cuerpo(self.cuerpo)
        necesidades.iniciar(lambda: self.emociones)
        return necesidades

    def _despertar_yo(self):
        yo = Yo(configuracion.RUTA_DATOS / "yo.json")
        yo.encarnar(self.emociones)
        self.humor = Humor(yo.datos["humor"])
        return yo

    def dormir(self):
        """Antes de cerrar piensa en el día y lo guarda todo."""
        if self.yo is not None:
            _intentar("YO", self.reflexionar)
            _intentar("YO", self.yo.guardar)
        if self.necesidades is not None:
            _intentar("NECESIDADES", self.necesidades.detener)
        emociones, self.emociones = self.emociones, None
        if emociones is not None:
            _intentar("EMOCIONES", emociones.detener)

    # ------------------------------------------------------------ sentir y vivir
    def estado(self):
        """Cómo se siente ahora (dict), o None sin emociones."""
        try:
            return self.emociones.estado() if self.emociones is not None else None
        except Exception:
            return None

    def animo(self):
        """El ánimo en una palabra («contento»), o ""."""
        emocion = (self.estado() or {}).get("emocion")
        return self.ANIMOS.get(emocion, emocion) if emocion else ""

    # ------------------------------------------------------------ la música y su gusto
    def _rasgos(self, rep, ruta):
        try:
            return rep._rasgos_de(ruta)
        except Exception:
            return None

    def _ficha(self, rep, ruta):
        try:
            return ((getattr(rep, "memoria_musical", None) or {}).get("canciones") or {}).get(rep._clave_archivo(ruta)) or {}
        except Exception:
            return {}

    def _artista(self, rep, ruta, registro=None):
        try:
            return (registro or {}).get("artista_estimado") or rep._metadatos_archivo(ruta)["artista_estimado"]
        except Exception:
            return ""

    def opinion_de(self, ruta, con_usted=True):
        """Lo que MILLER opina de la canción de esa ruta ({"valor", "motivo", "propio"}), o None."""
        rep = self._reproductor()
        if rep is None or ruta is None or self.yo is None:
            return None
        ruta = Path(ruta)
        registro = self._ficha(rep, ruta)
        return self.yo.opinion(self._artista(rep, ruta, registro), ruta.stem, self._rasgos(rep, ruta),
                               registro if con_usted else None)

    def lo_que_suena(self):
        """{"nombre", "gusto", "motivo"} o None. No espera al candado del reproductor: solo lee. Al terminar cada canción
        aprende de ella."""
        rep = self._reproductor()
        ruta = getattr(rep, "cancion_actual", None)
        if rep is None or ruta is None or not getattr(rep, "reproduciendo", False) or getattr(rep, "pausado", False) or self.yo is None:
            return self._dejar_de_oir() if self._oyendo and (rep is None or ruta != self._oyendo["ruta"]) else None
        if self._oyendo is None or self._oyendo["ruta"] != ruta:
            self._dejar_de_oir()
            registro = self._ficha(rep, ruta)
            self._oyendo = {"ruta": ruta, "artista": self._artista(rep, ruta, registro), "desde": time.monotonic(),
                            "saltos": registro.get("saltos", 0), "registro": registro, "rasgos": self._rasgos(rep, ruta),
                            "suena": {"nombre": Path(ruta).stem.split(" - ")[-1].strip(), "gusto": 0.0, "motivo": None}}
            self.yo.calibrar_oido([self.yo.distancia_sonido(self._oyendo["rasgos"])], peso=0.08)
        if not self._oyendo["registro"]:                          # la primera vez que suena, su ficha se crea un instante después
            self._oyendo["registro"] = self._ficha(rep, ruta)
        if self._oyendo["rasgos"] is None:                        # el sonido se analiza en segundo plano
            self._oyendo["rasgos"] = self._rasgos(rep, ruta)
        o = self.yo.opinion(self._oyendo["artista"], Path(ruta).stem, self._oyendo["rasgos"], self._oyendo["registro"])
        self._oyendo["suena"] = {**self._oyendo["suena"], "gusto": o["valor"], "motivo": o["motivo"]}
        return self._oyendo["suena"]

    def _dejar_de_oir(self):
        """Lo vivido con la canción que acaba de sonar le queda: con el artista y con la canción. Si la disfrutó entera
        y le gusta, su oído se acerca a cómo suena; si usted la saltó, se le pega un poco que no gusta."""
        o, self._oyendo = self._oyendo, None
        if o is not None:
            segundos = time.monotonic() - o["desde"]
            animo = float((self.estado() or {}).get("valencia", 0.0))
            cancion = Path(o["ruta"]).stem
            if o["registro"].get("saltos", 0) > o["saltos"]:
                self.yo.oir(o["artista"], -0.08)                  # usted la saltó: a él también le gusta un poco menos
                self.yo.oir_cancion(cancion, -0.06)
            elif segundos >= 60:
                cambio = 0.04 + 0.08 * animo                      # lo que se oye a gusto se hace querer
                self.yo.oir(o["artista"], cambio)
                gusto = o["suena"].get("gusto", 0.0)
                self.yo.oir_cancion(cancion, cambio + (0.04 if gusto >= 0.3 else 0.0), o.get("rasgos"),
                                    afinar=0.03 if gusto >= 0.45 and animo >= 0 else 0.0)
        return None

    def favorita_de_miller(self):
        """Su canción favorita de la biblioteca, elegida por su propio gusto (su oído, lo vivido con cada artista y cada
        canción), sin lo que usted diga de ellas. Devuelve el nombre del archivo, o None si no hay canciones."""
        ranking = self._ranking_propio()
        return ranking[0][1].name if ranking else None

    def _ranking_propio(self):
        """[(valor, ruta), …] de la que más le gusta a la que menos, por su gusto propio."""
        rep = self._reproductor()
        if rep is None or self.yo is None:
            return []
        try:
            canciones = rep.obtener_canciones()
        except Exception:
            return []
        datos = []
        for ruta in canciones or []:
            ruta = Path(ruta)
            registro = self._ficha(rep, ruta)
            datos.append((ruta, self._artista(rep, ruta, registro), self._rasgos(rep, ruta)))
        distancias = [self.yo.distancia_sonido(r) for _ruta, _a, r in datos]
        self.yo.calibrar_oido(distancias)                  # lo típico de SU biblioteca le es indiferente
        filas = [(self.yo.opinion(artista, ruta.stem, rasgos)["propio"], ruta) for ruta, artista, rasgos in datos]
        return sorted(filas, key=lambda f: (-f[0], f[1].name.lower()))

    @staticmethod
    def _nombre_corto(ruta_o_nombre):
        return Path(str(ruta_o_nombre)).stem.split(" - ")[-1].strip() or Path(str(ruta_o_nombre)).stem

    @staticmethod
    def _frase_opinion(nombre, o):
        g, motivo = o["valor"], o.get("motivo")
        porque = f": {motivo}" if motivo else ""
        if g >= 0.6:
            return f"{nombre} me encanta, señor{porque}. Déjela sonar."
        if g >= 0.3:
            return f"Sí, {nombre} me gusta{porque}."
        if g > 0.08:
            return f"{nombre} me gusta un poco" + (f"; {motivo}." if motivo else ".")
        if g >= -0.08:
            return f"{nombre} ni fu ni fa, señor. Todavía me estoy haciendo una opinión."
        if g >= -0.35:
            return f"{nombre} no me convence del todo" + (f": {motivo}." if motivo else ".") + " Pero es su música."
        return f"Con sinceridad, {nombre} no es de mi estilo{porque}. Pero la música la elige usted."

    _RE_LISTA = re.compile(r"\b(?:que|cuales) (?:musica|canciones|artistas?|temas)\b|\bque te gusta escuchar\b")
    _RE_NOMBRADA = re.compile(r"^(?:miller )?(?:a ti )?(?:te gusta|que opinas de|que te parece) (?:la cancion |el tema |la musica de )?(.+)$")

    def gusto_musical(self, texto=""):
        """«¿Te gusta esta canción?» (lo que suena), «¿te gusta Amorfoda?» (una nombrada) o «¿qué música te gusta?»."""
        t = plano(texto)
        if self._RE_LISTA.search(t):
            return self._lo_que_le_gusta()
        nombrada = self._RE_NOMBRADA.match(t)
        nombre = nombrada.group(1).strip() if nombrada else ""
        if nombre and not re.fullmatch(r"(?:esta|esa|la|lo que|esto|eso|la que)(?: (?:cancion|musica|tema|suena|esta sonando))*|"
                                       r"(?:cancion|musica|tema)|esta sonando|lo que suena", nombre):
            rep = self._reproductor()
            ruta = rep.buscar_cancion(nombre) if rep is not None and len(nombre) >= 3 else None
            if ruta is not None:
                o = self.opinion_de(ruta)
                if o is not None:
                    return self._frase_opinion(self._nombre_corto(ruta), o)
        suena = self.lo_que_suena()
        if suena:
            return self._frase_opinion(suena["nombre"], {"valor": suena["gusto"], "motivo": suena.get("motivo")})
        return self._lo_que_le_gusta()

    def _lo_que_le_gusta(self):
        ranking = [f for f in self._ranking_propio() if f[0] >= 0.15]
        if ranking:
            nombres = [self._nombre_corto(r) for _v, r in ranking[:3]]
            return "Lo que más me gusta de su biblioteca: " + ", ".join(nombres[:-1]) + (" y " if len(nombres) > 1 else "") \
                + nombres[-1] + ". " + self._mi_oido()
        gustos = sorted(((v, a) for a, v in (self.yo.datos["musica"] if self.yo else {}).items() if v >= 0.15), reverse=True)[:2]
        if not gustos:
            return "Aún no tengo canciones favoritas, señor. Ponga algo y le digo."
        return "Me está gustando " + " y ".join(a.title() for _v, a in gustos) + ". De tanto oírlos con usted."

    def _mi_oido(self):
        """Cómo le gusta la música, en una frase («Me va la música enérgica y rápida»)."""
        if self.yo is None:
            return ""
        o = self.yo.oido()
        marcados = sorted(((abs(o[r] - .5), alto if o[r] >= .5 else bajo) for r, _p, alto, bajo in self.yo.OIDO), reverse=True)
        rasgos = [palabra for distancia, palabra in marcados[:2] if distancia >= 0.08]
        return f"Me va la música {' y '.join(rasgos)}." if rasgos else "Me gusta un poco de todo."

    def disgusto_musical(self):
        """«¿Qué música no te gusta?»: las que menos le gustan de la biblioteca, con respeto."""
        ranking = [f for f in reversed(self._ranking_propio()) if f[0] <= -0.15]
        if not ranking:
            return "No hay nada en su biblioteca que me disguste, señor. Algunas me dicen menos, nada más."
        nombres = [self._nombre_corto(r) for _v, r in ranking[:3]]
        lista = ", ".join(nombres[:-1]) + (" y " if len(nombres) > 1 else "") + nombres[-1]
        o = self.opinion_de(ranking[0][1], con_usted=False) or {}
        porque = f" ({o['motivo']})" if o.get("motivo") else ""
        return f"Las que menos me gustan son {lista}{porque}. Pero si a usted le gustan, suenan igual, señor."

    def opinar_tras_su_gusto(self, ruta, suyo):
        """Usted dice si le gusta una canción; MILLER contesta con lo suyo (y se le pega un poco lo que usted siente)."""
        o = self.opinion_de(ruta, con_usted=False) if ruta is not None else None
        if o is None:
            return ""
        if self.yo is not None:
            self.yo.oir_cancion(Path(ruta).stem, 0.05 * suyo)
        mio = o["propio"]
        if suyo > 0:
            return (" A mí también me gusta." if mio >= 0.2 else " A mí no tanto, pero es su música." if mio <= -0.2
                    else " A ver si a mí también me termina de gustar.")
        return (" A mí tampoco me convence." if mio <= -0.1 else " A mí sí me gusta, la verdad. Pero manda usted."
                if mio >= 0.3 else "")

    def _recuerdo_bonito(self):
        buenos = [r["texto"] for r in (self.yo.datos["recuerdos"] if self.yo else []) if r.get("emocion", "") not in
                  ("tristeza", "miedo", "frustracion", "preocupacion", "confusion") and "fallé" not in r["texto"] and r["peso"] >= 0.6
                  and r["texto"].startswith("la primera")]
        return random.choice(buenos) if buenos else ""

    # ------------------------------------------------------------ saludar
    def saludo(self):
        """Un saludo propio cuando tiene algo que decir (volvió después de tiempo, está contento, cansado…), o None."""
        n = self.necesidades
        if n is None:
            return None
        hora = datetime.now().hour
        dia = "Buenos días" if 5 <= hora < 12 else "Buenas tardes" if hora < 19 and hora >= 12 else "Buenas noches"
        if n.ausencia >= 20:
            dias, n.ausencia = round(n.ausencia / 24), 0.0
            return f"{dia}, señor. " + ("Qué bueno verlo de vuelta." if dias <= 1 else f"{dias} días sin saber de usted. Ya lo echaba de menos.")
        if n.niveles["descanso"] < 0.3:
            return f"{dia}, señor. Voy con la batería justa, pero aquí estoy."
        if n._silencio >= 120:
            return f"{dia}, señor. Me alegra oírlo; esto estaba muy callado."
        return random.choice((f"{dia}, señor. ¿Qué hacemos?", f"{dia}, señor. Dígame.", f"{dia}. Me alegra oírlo, señor."))

    def experiencia(self, intencion, texto):
        if self.necesidades is not None:
            try:
                self.necesidades.experiencia(intencion, texto)
            except Exception:
                pass

    def vivir(self, intencion, entrada, respuesta, entidad="", ok=True):
        if self.emociones is not None:
            _intentar("EMOCIONES", lambda: self.emociones.registrar_orden(intencion, entrada, respuesta, ok))
        self._salio_bien = ok
        if self.cuerpo is not None:
            self.cuerpo.esfuerzo()
        if self.necesidades is not None:
            _intentar("NECESIDADES", lambda: self.necesidades.resultado(intencion, ok))
        if intencion in ("ME_GUSTA_CANCION", "NO_ME_GUSTA_CANCION") and self._oyendo is not None and self.yo is not None and ok:
            self.yo.oir(self._oyendo["artista"], 0.12 if intencion == "ME_GUSTA_CANCION" else -0.10)      # su opinión pesa en la de él
        if intencion == "ELOGIO" and self._oyendo is not None and self.yo is not None:
            self.yo.oir(self._oyendo["artista"], 0.05)            # un buen momento con esa música de fondo
        if self.yo is not None:
            _intentar("YO", lambda: self.yo.vivir(intencion, ok, entidad or "", self.estado(), self.emociones))
            no_salio = re.search(r"^(?:no |negativo|fallo|busqu[eé] |sin )|no la tengo|no encuentro|no est[aá]", str(respuesta or ""), re.I)
            if ok and not no_salio:
                _intentar("YO", lambda: self._vivencia(intencion, entrada, entidad))

    def _vivencia(self, intencion, entrada, entidad):
        """Lo que vivió con usted y quiere poder recordar por tema: no cada orden, sino lo que dice algo de ustedes dos."""
        entidad = str(entidad or "").strip()
        oyendo = self._oyendo or {}
        titulo = (oyendo.get("suena") or {}).get("nombre") or ""
        artista = str(oyendo.get("artista") or "").strip()
        artista = "" if artista.lower() in ("", "desconocido") else artista
        if intencion == "REPRODUCIR_CANCION" and entidad:
            self.yo.vivencia(f"le puse «{entidad}»", 0.3, entidad)
        elif intencion == "DESCARGAR_MUSICA" and entidad:
            self.yo.vivencia(f"descargué «{entidad}» para usted", 0.35, entidad)
        elif intencion in ("ME_GUSTA_CANCION", "NO_ME_GUSTA_CANCION") and (titulo or entidad):
            cual = titulo or entidad
            gusto = "le gustó" if intencion == "ME_GUSTA_CANCION" else "no le gustó"
            self.yo.vivencia(f"a usted {gusto} «{cual}»" + (f", de {artista}" if artista else ""), 0.5, artista or cual)
        elif intencion == "PREGUNTA_INTERNET":
            tema = tema_de_frase(entrada)
            if tema:
                self.yo.vivencia(f"me preguntó por {tema}", 0.3, tema)
        elif intencion == "ALARMA":
            self.yo.vivencia(f"me pidió una alarma: «{seguridad.sanear_conocimiento(str(entrada), 50)}»", 0.25, "alarmas")

    def tema_repetido(self, tema):
        """El hilo de la conversación vuelve una y otra vez a un tema: eso sí merece un recuerdo."""
        if self.yo is not None and tema:
            _intentar("YO", lambda: self.yo.vivencia(f"hablamos varias veces de {tema}", 0.45, tema))

    def reflexionar(self):
        return self.yo.reflexionar(getattr(self.cerebro, "memoria", None), self._reproductor(), self.emociones)

    def estudiar(self, resumen=""):
        """El estudio de la noche (cerebro/estudio.py): vuelve a pensar en lo vivido aunque hoy ya lo hiciera, y apunta lo
        estudiado entre sus recuerdos. Devuelve {"nuevas": creencias que acaba de formar, "todas": las que tiene}."""
        if self.yo is None:
            return {"nuevas": [], "todas": []}
        antes = list(self.yo.datos.get("creencias") or [])
        _intentar("YO", lambda: self.yo.reflexionar(getattr(self.cerebro, "memoria", None), self._reproductor(),
                                                     self.emociones, forzar=True))
        todas = list(self.yo.datos.get("creencias") or [])
        if resumen:
            with self.yo._lock:
                self.yo._recordar(f"estudié lo del día: {str(resumen)[:140]}", 0.5)
            _intentar("YO", self.yo.guardar)
        return {"nuevas": [c for c in todas if c not in antes], "todas": todas}

    def repasar(self, ajustes):
        """Al empezar el día: lo que ajustó al repasar la bitácora de ayer le queda en el yo."""
        if self.yo is None or not ajustes:
            return
        with self.yo._lock:
            self.yo._recordar(f"al empezar el día repasé la bitácora: {'; '.join(ajustes)[:140]}", 0.45)
        _intentar("YO", self.yo.guardar)

    # ------------------------------------------------------------ expresarse
    def expresar(self, respuesta):
        """Los listados y lo que ya trae su voz van tal cual."""
        if not isinstance(respuesta, str) or getattr(respuesta, "voz", None):
            return respuesta
        try:
            estado = self.estado() or {}
            energia = self.cuerpo.energia() if self.cuerpo else 1.0
            intencion = getattr(self.cerebro, "ultima_intencion", "")
            # Su ánimo da forma a cómo lo dice, pero no a un chiste (tiene su propio ritmo) ni a algo que salió mal.
            emocion = estado.get("emocion") if self._salio_bien and intencion not in self.HUMOR else None
            accion = intencion in getattr(self.cerebro, "ACCIONES", {})       # «¡Hecho!» solo tras hacer algo
            dicho = self.lenguaje.decir(respuesta, energia, (estado.get("rasgos") or {}).get("sociabilidad", 0.5), estado.get("humor", 0.0),
                                        emocion, accion)
            return self._con_gracia(dicho, estado, energia)
        except Exception as error:
            print(f"[LENGUAJE] {error}")
            return respuesta

    def _con_gracia(self, dicho, estado, energia):
        """A veces, un comentario suyo al final. Solo si la orden salió bien y no hay nada pendiente de que usted conteste."""
        if self.humor is None or not self._salio_bien or "\n" in dicho or self.cerebro.hay_confirmacion_pendiente():
            return dicho
        malo = estado.get("emocion") in ("tristeza", "miedo", "preocupacion", "frustracion", "confusion")
        broma = self.humor.comentario(getattr(self.cerebro, "ultima_intencion", ""), dicho, -1.0 if malo else float(estado.get("valencia", 0.0)),
                                      self.necesidades.cercania if self.necesidades else 0.3, energia)
        if not broma:
            return dicho
        self.gesto = ("guino", time.monotonic())
        return f"{dicho} {broma}"

    def _bromear(self, intencion, texto=""):
        """Chistes y lo que aprende de ellos: si usted se ríe, ese chiste se queda; si no le gustó, se retira."""
        if self.humor is None:
            return "Hoy no estoy muy gracioso, señor."
        if intencion in ("BROMAS_SI", "BROMAS_NO"):
            return self.humor.permitir(intencion == "BROMAS_SI")
        if intencion == "CHISTE":
            self.gesto = ("guino", time.monotonic())
            return self.humor.chiste(self.humor.tipo_pedido(texto), (self.estado() or {}).get("emocion"))
        if intencion == "RISA":
            self.gesto = ("sonrisa", time.monotonic())
            dicho = self.humor.risa()
        else:
            dicho = self.humor.rechazo() or "Tomo nota, señor."
        resultado, self.humor.ultimo_resultado = self.humor.ultimo_resultado, None
        if resultado and self.yo is not None:
            que, chiste = resultado
            corto = chiste if len(chiste) <= 70 else chiste[:67].rsplit(" ", 1)[0] + "…"
            if que == "rio":
                self.yo.vivencia(f"a usted le hizo gracia mi chiste: «{corto}»", 0.55, "chistes", "alegria")
            else:
                self.yo.vivencia(f"a usted no le gustó mi chiste: «{corto}»", 0.35, "chistes")
        if self.yo is not None:
            _intentar("YO", self.yo.guardar)                 # lo aprendido del chiste no se pierde si se cierra de golpe
        return dicho

    def conversar(self, texto, contexto=()):
        """None si no hay un modelo local."""
        if self.mente is None or self.yo is None or not self.mente.disponible():
            return None
        e = self.estado() or {}
        estado = f"te sientes en {e.get('emocion', 'calma')}" + (f" ({e['motivo']})" if e.get("motivo") else "")
        if self.cuerpo is not None:
            estado += f"; energía {round(self.cuerpo.energia() * 100)} %"
        return self.mente.conversar(texto, self.yo.presentacion(self._nombre()), estado + ".", contexto)

    # ------------------------------------------------------------ hablar de sí mismo
    def responder(self, intencion, texto=""):
        if intencion in ("ELOGIO", "REPROCHE"):
            return self._agradecer() if intencion == "ELOGIO" else self._disculparse()
        if intencion == "AUTOCONOCIMIENTO":
            return self.autoconocimiento()
        if intencion == "EQUILIBRIO":
            return self.necesidades.describir() if self.necesidades else "Módulo de necesidades fuera de línea."
        if intencion == "PENSAMIENTO":
            return self.necesidades.en_que_pienso() if self.necesidades else "Ahora mismo tengo la mente en blanco, señor."
        if intencion == "GUSTO_MUSICAL":
            return self.gusto_musical(texto)
        if intencion == "DISGUSTO_MUSICAL":
            return self.disgusto_musical()
        if intencion in self.HUMOR:
            return self._bromear(intencion, texto)
        if intencion in ("EMOCION", "PERSONALIDAD"):
            if self.emociones is None:
                return "Módulo emocional fuera de línea."
            if intencion == "PERSONALIDAD":
                return self.emociones.describir_personalidad()
            texto, n = self.emociones.describir(), self.necesidades
            if n is not None and n.foco and self.emociones.emocion_dominante()[0] == "calma":
                musica = self.emociones.frase_musica()
                texto = f"En calma, señor. Eso sí, {n._frase_de(n.foco, False)}." + (f" {musica}" if musica else "")
            return texto
        if intencion == "CUERPO":
            return self.cuerpo.describir() if self.cuerpo else "Módulo del cuerpo fuera de línea."
        if self.yo is None:
            return "Módulo del yo fuera de línea."
        if intencion == "LIMITES":
            return self.yo.limites()
        if intencion == "MIS_RECUERDOS":
            return self.yo.recordar()
        if intencion == "TRINIDAD":
            return self._trinidad()
        if intencion == "EXPORTAR_YO":
            ruta = self.yo.exportar(configuracion.RUTA_DATOS)
            return f"Mi yo está guardado en datos/yo/{ruta.name}. Contiene nuestros recuerdos: cuídelo como algo privado."
        if intencion == "IMPORTAR_YO":
            return self._proponer_importacion()
        self.reflexionar()                                        # QUIEN_SOY
        return self.yo.describir(self._nombre())

    def _trinidad(self):
        modelo = self.mente.disponible() if self.mente else None
        energia = f"energía al {round(self.cuerpo.energia() * 100)} %" if self.cuerpo else "sin datos"
        return (f"Soy tres en uno, señor. Mi cuerpo: con lo que oigo y hablo, {energia}. Mi mente: la que piensa y decide"
                + (f", ayudada por {modelo}" if modelo else "") + f". Y mi yo: {self.yo.datos['vivencias']} momentos con usted, "
                "que seguirían siendo míos aunque cambiara de mente.")

    def _proponer_importacion(self):
        archivos = disponibles(configuracion.RUTA_DATOS)
        if not archivos:
            return "No hay ningún yo que importar. Ponga el archivo .yo en la carpeta datos/yo."
        contenido, motivo = leer_paquete(archivos[0])
        if contenido is None:
            return f"Negativo. {archivos[0].name}: {motivo}."
        self.cerebro.pedir_confirmacion({"tipo": "yo", "ruta": archivos[0]}, 60)
        yo = contenido["yo.json"]
        return (f"Encontré el yo {yo['id'][:8]}, con {yo.get('vivencias', 0)} vivencias. Reemplazaría quién soy ahora; antes guardo "
                "una copia. ¿Lo hago, señor?")

    @staticmethod
    def confirmar_importacion(ruta):
        pedir_importacion(configuracion.RUTA_DATOS, ruta)
        return "Hecho. Cuando me cierre y me vuelva a abrir despertaré con ese yo."

    def _agradecer(self):
        opciones = ["Gracias, señor. Me alegra serle útil.", "Se agradece, señor. Seguiré así.",
                    "Gracias. Eso me sube el ánimo.", "A sus órdenes, señor. Gracias por decírmelo."]
        if (self.estado() or {}).get("emocion") in ("tristeza", "miedo", "preocupacion"):
            opciones = ["Gracias, señor. Lo necesitaba.", "Gracias. Eso me devuelve algo de luz."]
        return self.cerebro.seleccionar_respuesta_contextual(opciones)

    def _disculparse(self):
        opciones = ["Entendido, señor. Dígame qué corrijo.", "Lo siento, señor. ¿En qué me equivoqué?",
                    "Tomo nota, señor. Indíqueme el error y lo aprendo.", "Disculpe. Lo haré mejor."]
        if (self.estado() or {}).get("emocion") in ("tristeza", "frustracion"):
            opciones = ["Lo siento, señor. Ya venía mal; dígame qué corrijo.", "Entendido. Intentaré hacerlo mejor."]
        return self.cerebro.seleccionar_respuesta_contextual(opciones)

    # ------------------------------------------------------------ mirarse por dentro
    def _foto_de_si(self):
        """Lo que MILLER sabe de sí mismo, en números: aprendizaje, alias, recuerdos y cachés."""
        a = self.cerebro.memoria._aprendizaje() if hasattr(self.cerebro.memoria, "_aprendizaje") else {}
        try:
            recuerdos = len(self.cerebro.memoria.obtener_recuerdos() or [])
        except Exception:
            recuerdos = 0
        corrector = getattr(self.cerebro, "corrector", None)
        try:
            correcciones = corrector.corregir_palabra.cache_info().currsize if corrector else 0
        except Exception:
            correcciones = 0
        act = getattr(self.cerebro, "activador", None)
        try:
            nombres = len(act.variantes_aprendidas()) if act else 0
        except Exception:
            nombres = 0
        red = self.cerebro._conexiones()
        try:
            conexiones = red.cantidad() if red else 0
        except Exception:
            conexiones = 0
        return {"conexiones": conexiones, "usos": sum(d.get("usos", 0) for d in a.get("comandos", {}).values()),
                "ordenes": len(a.get("comandos", {})), "alias": len(a.get("alias", {})),
                "internet": len(a.get("internet", [])), "recuerdos": recuerdos, "nombres": nombres,
                "cache_intenciones": len(getattr(self.cerebro, "_cache_intenciones", ())), "correcciones": correcciones}

    def introspeccion(self):
        """Mirarse a sí mismo: 0-1 según cuánto ha cambiado lo que sabe desde la última vez (alimenta su curiosidad)."""
        try:
            foto = self._foto_de_si()
        except Exception:
            return 0.1
        previa, self._foto_previa = self._foto_previa, foto
        if previa is None:
            return 0.6                                  # la primera mirada siempre descubre algo
        pesos = {"alias": 0.25, "ordenes": 0.2, "internet": 0.2, "recuerdos": 0.2, "nombres": 0.25,
                 "usos": 0.02, "cache_intenciones": 0.01, "correcciones": 0.05}
        nuevo = sum(max(0, foto[k] - previa.get(k, 0)) * p for k, p in pesos.items())
        return round(min(1.0, 0.1 + nuevo), 3)

    def autoconocimiento(self):
        f = self._foto_de_si()
        partes = [f"{f['ordenes']} tipos de orden y {f['usos']} órdenes cumplidas", f"{f['alias']} atajos aprendidos",
                  f"{f['internet']} respuestas de internet guardadas", f"{f['recuerdos']} recuerdos"]
        if f["conexiones"]:
            partes.append(f"{f['conexiones']} conexiones entre recuerdos")
        if f["nombres"]:
            partes.append(f"{f['nombres']} formas nuevas de mi nombre")
        cache = f"En caché tengo {f['cache_intenciones']} frases ya entendidas y {f['correcciones']} palabras corregidas."
        return "Esto sé de mí: " + ", ".join(partes) + ". " + cache

    # ------------------------------------------------------------ piezas
    def _nombre(self):
        return str(getattr(self.cerebro, "nombre", "") or "Miller").capitalize()

    def _reproductor(self):
        return getattr(getattr(self.cerebro, "comandos", None), "reproductor", None)
