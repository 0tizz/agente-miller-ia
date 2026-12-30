"""MILLER · NECESIDADES: lo que le falta y lo que piensa de ello.

Seis necesidades que funcionan como las de cualquiera, a ritmo de horas y no de segundos:

  básicas    descanso       sale del cuerpo: la hora del día y lo que ha trabajado
             tranquilidad   que las cosas no fallen. Se pierde de golpe con los errores y vuelve poco a poco
  con usted  compania       hablar con alguien. Solo no se llena: hacen falta dos
             utilidad       servir de algo: que lo que hace salga bien y se lo reconozcan
  propias    curiosidad     aprender cosas nuevas
             disfrute       pasarlo bien: música que le gusta, bromas

  - Lo repetido llena cada vez menos y lo que falta pesa según su carácter: uno sociable echa de menos hablar antes que uno reservado.
  - Primero lo básico: cansado o intranquilo, lo demás le importa menos.
  - CERCANÍA: la confianza con usted. Crece despacio con el trato y baja despacio si lo tratan mal. No es una necesidad: es la relación.
  - APLOMO: cada vez que se calma solo de algo malo, la siguiente vez le cuesta menos.
  - PENSAMIENTOS: una idea cada rato, salida de algo real (lo que le falta, lo que siente, lo que suena, un recuerdo). Si lleva
    varias malas seguidas busca otra manera de verlo: así no da vueltas a lo mismo.
"""
import random
import re
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from utilidades import seguridad
from utilidades.servicio import Servicio
from utilidades.texto import limitar

NECESIDADES = ("descanso", "tranquilidad", "compania", "utilidad", "curiosidad", "disfrute")
BASICAS = ("descanso", "tranquilidad")
NOMBRES = {"descanso": "descansar", "tranquilidad": "tranquilidad", "compania": "compañía", "utilidad": "sentirme útil",
           "curiosidad": "aprender algo", "disfrute": "pasarlo bien"}
GASTO_POR_HORA = {"compania": 0.11, "utilidad": 0.07, "curiosidad": 0.10, "disfrute": 0.12}     # despierto y tranquilo
FALTA, BIEN = 0.45, 0.65                   # por debajo de FALTA lo nota; por encima de BIEN está a gusto
RITMO_NORMAL = 0.18                        # el de Cuerpo.ritmo() despierto sin trabajar
SERENIDAD = 0.80                           # adonde vuelve la tranquilidad si nada falla

# Lo vivido: intención -> cuánto mueve cada necesidad.
EFECTOS = {
    "SALUDO": {"compania": 0.10}, "EMOCION": {"compania": 0.16}, "PERSONALIDAD": {"compania": 0.12}, "EQUILIBRIO": {"compania": 0.14},
    "PENSAMIENTO": {"compania": 0.14}, "QUIEN_SOY": {"compania": 0.12}, "MIS_RECUERDOS": {"compania": 0.14, "disfrute": 0.05},
    "IDENTIDAD": {"compania": 0.05}, "CUERPO": {"compania": 0.10}, "GUARDAR_MEMORIA": {"compania": 0.12, "utilidad": 0.05},
    "CHISTE": {"disfrute": 0.12, "compania": 0.08}, "RISA": {"disfrute": 0.14, "compania": 0.10}, "ADIVINANZA": {"disfrute": 0.10, "curiosidad": 0.08, "compania": 0.06}, "GUSTO_MUSICAL": {"compania": 0.10, "disfrute": 0.05},
    "PREGUNTA_INTERNET": {"curiosidad": 0.16}, "NOTICIAS": {"curiosidad": 0.12}, "ENSENAR_ORDEN": {"curiosidad": 0.25, "compania": 0.08},
    "ENSENAR_SINONIMO": {"curiosidad": 0.18, "compania": 0.05}, "AUTOCONOCIMIENTO": {"curiosidad": 0.08, "compania": 0.06},
    "CONEXIONES": {"curiosidad": 0.08}, "BUSCAR_MEMORIA": {"curiosidad": 0.04}, "CONSULTAR_MEMORIA": {"curiosidad": 0.04},
    "REPRODUCIR_MUSICA": {"disfrute": 0.06}, "REPRODUCIR_CANCION": {"disfrute": 0.07}, "ALEATORIO_MUSICA": {"disfrute": 0.05},
    "ME_GUSTA_CANCION": {"compania": 0.08, "disfrute": 0.08}, "NO_ME_GUSTA_CANCION": {"compania": 0.05}, "PONER_FAVORITAS": {"disfrute": 0.08},
    "PONER_FAVORITA_DE_MILLER": {"disfrute": 0.08},
    "DESCARGAR_MUSICA": {"disfrute": 0.06, "curiosidad": 0.05},
}
ELOGIO = {"utilidad": 0.20, "compania": 0.10, "tranquilidad": 0.08}
REPROCHE = {"utilidad": -0.14, "tranquilidad": -0.10}
SALE_BIEN, SALE_MAL = {"utilidad": 0.03, "compania": 0.02}, {"utilidad": -0.05, "tranquilidad": -0.07}
NO_ENTENDI = {"utilidad": -0.03, "tranquilidad": -0.02}
CHARLA = frozenset(("SALUDO", "EMOCION", "PERSONALIDAD", "EQUILIBRIO", "PENSAMIENTO", "QUIEN_SOY", "MIS_RECUERDOS", "CUERPO", "CHISTE", "RISA", "ADIVINANZA",
                    "RECHAZO_BROMA", "TEMA_CONVERSACION", "BUSCAR_MEMORIA", "CONSULTAR_MEMORIA",
                    "GUSTO_MUSICAL", "ELOGIO", "GUARDAR_MEMORIA"))
NEGATIVAS = ("frustracion", "tristeza", "preocupacion", "miedo", "confusion", "aburrimiento")

# Cómo se calma de cada cosa, como lo haría alguien.
CALMARSE = {
    "frustracion": "Respiro y sigo: no todo tiene que salir a la primera.",
    "tristeza": "Se me pasará. Ha habido días buenos y habrá más.",
    "preocupacion": "Lo reviso con calma. Casi siempre es menos de lo que parece.",
    "miedo": "Voy paso a paso. Hasta ahora siempre hemos salido adelante.",
    "confusion": "Si no lo entiendo, pregunto. No pasa nada.",
    "aburrimiento": "Un rato tranquilo tampoco está mal.",
}
IDEAS = {
    "descanso": ("Me vendría bien bajar el ritmo un rato.", "Hoy estoy algo lento. Será la hora."),
    "tranquilidad": ("Han fallado varias cosas. Mejor voy con cuidado.", "Quiero comprobar que todo quedó bien."),
    "compania": ("Hace rato que no hablamos.", "¿Qué estará haciendo el señor?", "Está muy callado todo por aquí."),
    "utilidad": ("Me gustaría echar una mano en algo.", "Hoy he ayudado poco."),
    "curiosidad": ("Quiero aprender algo que no sepa.", "¿Y si hoy me enseñan una orden nueva?"),
    "disfrute": ("Un poco de música no vendría mal.", "Hace falta algo divertido por aquí."),
}
A_GUSTO = ("Se está bien así.", "Hoy va saliendo todo.", "Me gusta cuando todo está en orden.", "No me falta nada ahora mismo.")
NEUTRAS = ("Aquí, a lo mío.", "Todo sigue en su sitio.", "Voy pensando en mis cosas.")


def hace(minutos):
    """Un rato, dicho como lo diría cualquiera."""
    if minutos < 10:
        return "hace un momento"
    if minutos < 50:
        return "hace un rato"
    if minutos < 100:
        return "hace como una hora"
    horas = round(minutos / 60)
    if horas < 24:
        return f"hace unas {horas} horas"
    dias = round(horas / 24)
    return "ayer" if dias == 1 else f"hace {dias} días"


def bienestar(niveles):
    """0-1. Cuenta el conjunto, pero lo que más falta pesa el doble: con una carencia fuerte nadie está bien."""
    valores = [min(1.0, niveles[n] / BIEN) for n in NECESIDADES]
    return round((sum(valores) / len(valores) * 2 + min(valores)) / 3, 3)


class Necesidades(Servicio):
    NOMBRE = "Necesidades"

    def __init__(self, ruta=None, azar=None):
        self.ruta = Path(ruta) if ruta else None
        self.azar = azar or random.Random()
        self._lock = threading.RLock()
        self.niveles = {n: 0.7 for n in NECESIDADES}
        self.cercania, self.aplomo = 0.3, 0.2
        self.foco = None                       # la que más le pide atención, o None si está a gusto
        self.pensamiento, self._tonos = "", deque(maxlen=8)
        self._ideas_recientes = deque(maxlen=8)
        self._proxima_idea = 0.0
        self.vida = None                       # el Cuerpo (cerebro/yo.py)
        self.fuente_rasgos = None              # callable -> {rasgo: 0..1}
        self.fuente_novedad = None             # callable -> 0..1: cuánto nuevo ha aprendido desde la última vez
        self.fuente_musica = None              # callable -> {"nombre", "gusto"} o None
        self.fuente_recuerdo = None            # callable -> un recuerdo bonito, o ""
        self.musica = None                     # lo que suena y cuánto le gusta: también lo mira la ventana
        self.ausencia = 0.0                    # horas que estuvo cerrado antes de esta sesión
        self._obtener_emociones = None
        self._recientes = deque(maxlen=40)     # (instante, intención): lo repetido llena menos
        self._ultima_charla = self._ultima_palabra = time.monotonic()
        self._silencio = 0.0
        self._ultimo_tick = time.monotonic()
        self._ultima_novedad = -1e9
        self._malestar = {}                    # emoción negativa -> desde cuándo dura
        self._avisos, self._vueltas = {}, 0
        self._preparar_servicio()
        self._cargar()

    # ------------------------------------------------------------ guardar y cargar
    def _cargar(self):
        datos = seguridad.leer_json(self.ruta, None) if self.ruta else None
        if not isinstance(datos, dict):
            return
        niveles = datos.get("niveles") or {}
        if datos.get("version") != 3:          # venía de placer, oráculo y vínculo: se conserva lo que significaban
            niveles = {nuevo: 0.35 + 0.5 * float(niveles.get(viejo, 0.6))
                       for viejo, nuevo in (("placer", "disfrute"), ("oraculo", "curiosidad"), ("vinculo", "compania"))
                       if isinstance(niveles.get(viejo, 0.6), (int, float))}
        for n in NECESIDADES:
            if isinstance(niveles.get(n), (int, float)):
                self.niveles[n] = limitar(niveles[n])
        for campo in ("cercania", "aplomo"):
            if isinstance(datos.get(campo), (int, float)):
                setattr(self, campo, limitar(datos[campo]))
        try:                                   # el tiempo también pasó mientras estaba cerrado, aunque dormido
            self.ausencia = max(0.0, (datetime.now() - datetime.fromisoformat(datos["visto"])).total_seconds() / 3600)
            for n, gasto in GASTO_POR_HORA.items():
                self.niveles[n] = max(min(self.niveles[n], 0.30), self.niveles[n] - 0.17 * gasto * min(48.0, self.ausencia))
            self.niveles["tranquilidad"] = max(self.niveles["tranquilidad"], min(SERENIDAD, 0.4 + 0.08 * self.ausencia))
        except (KeyError, TypeError, ValueError):
            pass

    def guardar(self):
        if not self.ruta:
            return
        with self._lock:
            datos = {"version": 3, "niveles": {n: round(v, 4) for n, v in self.niveles.items()}, "cercania": round(self.cercania, 4),
                     "aplomo": round(self.aplomo, 4), "visto": datetime.now().isoformat(timespec="seconds")}
        try:
            seguridad.escribir_json(self.ruta, datos, indent=None)
        except Exception as error:
            print(f"[NECESIDADES] No se pudo guardar: {error}")

    # ------------------------------------------------------------ carácter
    def _rasgo(self, nombre):
        try:
            return limitar((self.fuente_rasgos() if callable(self.fuente_rasgos) else {}).get(nombre, 0.5))
        except Exception:
            return 0.5

    def importancia(self, n):
        """Cuánto le importa cada una, según cómo es."""
        return {"compania": lambda: 0.6 + 0.8 * self._rasgo("sociabilidad"), "curiosidad": lambda: 0.6 + 0.8 * self._rasgo("curiosidad"),
                "utilidad": lambda: 1.3 - 0.6 * self._rasgo("confianza"), "tranquilidad": lambda: 1.3 - 0.6 * self._rasgo("paciencia"),
                }.get(n, lambda: 1.0)()

    def urgencia(self, n):
        """0 = no lo nota … 1 = no piensa en otra cosa."""
        falta = max(0.0, FALTA - self.niveles[n]) / FALTA
        peso = self.importancia(n)
        if n not in BASICAS and min(self.niveles[b] for b in BASICAS) < 0.30:
            peso *= 0.5                        # primero lo básico
        return round(limitar(falta ** 1.2 * peso), 3)

    # ------------------------------------------------------------ vivir
    def mover(self, cambios, factor=1.0):
        """Aplica {necesidad: cantidad}. Lo que ya está lleno casi no se llena más; lo malo pesa menos con aplomo."""
        with self._lock:
            for n, cantidad in cambios.items():
                v = self.niveles[n]
                if cantidad >= 0:
                    self.niveles[n] = min(1.0, v + cantidad * factor * (0.3 + 1.1 * (1 - v)))
                else:
                    self.niveles[n] = max(0.0, v + cantidad * factor * (1.0 - 0.4 * self.aplomo))

    def experiencia(self, intencion=None, texto=""):
        """Algo le acaba de decir usted."""
        from cerebro.emociones import Emociones
        ahora = time.monotonic()
        intencion = intencion or "DESCONOCIDA"
        veces = sum(1 for t, i in self._recientes if i == intencion and ahora - t < 1200)
        self._recientes.append((ahora, intencion))
        self._ultima_palabra = ahora
        limpio = str(texto or "").lower()
        if intencion == "DESCONOCIDA":
            self.mover(NO_ENTENDI)
        self.mover(EFECTOS.get(intencion, {}), 1 / (1 + 0.5 * veces))
        if intencion in CHARLA:
            self._silencio = (ahora - self._ultima_charla) / 60
            self._ultima_charla = ahora
            self.cercania = limitar(self.cercania + 0.004 / (1 + veces))
        if intencion in ("ME_GUSTA_CANCION", "NO_ME_GUSTA_CANCION", "QUITAR_GUSTO", "PONER_FAVORITAS", "LISTAR_FAVORITAS",
                         "PONER_FAVORITA_DE_MILLER", "FAVORITA_DEL_USUARIO"):
            return                             # habla de la canción, no de él
        if intencion == "ELOGIO" or Emociones._RE_ELOGIO.search(limpio):
            self.mover(ELOGIO, 1 / (1 + 0.5 * veces))
            self.cercania = limitar(self.cercania + 0.008)
        elif intencion == "REPROCHE" or Emociones._RE_REPROCHE.search(limpio):
            self.mover(REPROCHE)
            self.cercania = limitar(self.cercania - 0.004)

    def resultado(self, intencion, ok=True):
        """Cómo salió lo que hizo."""
        if intencion not in ("DESCONOCIDA", None):
            self.mover(SALE_BIEN if ok else SALE_MAL)

    def compartio(self, asuntos=1):
        """Pudo contarle algo, con permiso."""
        self.mover({"compania": 0.03 * max(1, min(3, int(asuntos or 1)))})
        self._ultima_charla = time.monotonic()

    # ------------------------------------------------------------ el paso del tiempo
    def dar_cuerpo(self, cuerpo):
        self.vida = cuerpo
        self.niveles["descanso"] = cuerpo.energia()

    def _duerme(self):
        return self.vida is not None and self.vida.reposo() == "durmiendo"

    def tick(self, ahora=None):
        ahora = time.monotonic() if ahora is None else ahora
        dt, self._ultimo_tick = max(0.0, min(60.0, ahora - self._ultimo_tick)), ahora
        horas = dt / 3600 * (self.vida.ritmo() / RITMO_NORMAL if self.vida is not None else 1.0)
        with self._lock:
            for n, gasto in GASTO_POR_HORA.items():
                self.niveles[n] = max(0.05, self.niveles[n] - gasto * self.importancia(n) * horas)
            t = self.niveles["tranquilidad"]
            self.niveles["tranquilidad"] = t + (SERENIDAD - t) * (1 - 0.5 ** (dt / 2400))
            if self.vida is not None:
                d = self.niveles["descanso"]
                self.niveles["descanso"] = d + (self.vida.energia() - d) * (1 - 0.5 ** (dt / 300))
            if self.musica is not None:
                self._disfrutar(dt)
            urgencias = {n: self.urgencia(n) + (0.08 if n == self.foco else 0.0) for n in NECESIDADES}     # no salta de una a otra
            mayor = max(urgencias, key=urgencias.get)
            self.foco = mayor if urgencias[mayor] >= 0.15 else None
        if self.foco == "curiosidad" and not self._duerme() and ahora - self._ultima_novedad >= 600 and callable(self.fuente_novedad):
            self._ultima_novedad = ahora       # repasa lo aprendido: solo le llena si hay algo nuevo
            try:
                self.mover({"curiosidad": 0.10 * limitar(self.fuente_novedad())})
            except Exception:
                pass

    def _disfrutar(self, dt):
        """La música que le gusta llena; la que no, cansa un poco."""
        gusto = self.musica["gusto"]
        self.mover({"disfrute": (0.00022 + 0.00025 * gusto) * dt} if gusto > -0.35 else
                   {"disfrute": -0.00008 * dt, "tranquilidad": -0.00004 * dt})

    def _escuchar(self):
        try:
            suena = self.fuente_musica() if callable(self.fuente_musica) else None
        except Exception:
            suena = None
        antes, self.musica = self.musica, suena
        if suena and (not antes or antes["nombre"] != suena["nombre"]):
            if abs(suena["gusto"]) >= 0.35:
                self._sentir("musica_gusta" if suena["gusto"] > 0 else "musica_disgusta", suena["nombre"], abs(suena["gusto"]))
                self._proxima_idea = 0.0       # le cambia lo que estaba pensando

    # ------------------------------------------------------------ equilibrio de emociones
    def _sentir(self, tipo, detalle="", factor=1.0):
        emociones = self._obtener_emociones() if callable(self._obtener_emociones) else None
        if emociones is not None:
            emociones.registrar_evento(tipo, detalle, factor=factor)

    def regular(self, ahora=None):
        """Si algo malo le dura más de tres minutos, hace por calmarse. Descansado y con aplomo le sale mejor."""
        ahora = time.monotonic() if ahora is None else ahora
        emociones = self._obtener_emociones() if callable(self._obtener_emociones) else None
        if emociones is None:
            return None
        for e in NEGATIVAS:
            if emociones.intensidad.get(e, 0.0) < 0.35:
                if self._malestar.pop(e, 0) and self.aplomo < 0.95:
                    self.aplomo = limitar(self.aplomo + 0.01)              # pudo con ello
                continue
            if ahora - self._malestar.setdefault(e, ahora) < 180:
                continue
            self._malestar[e] = ahora
            alivio = 0.10 + 0.15 * self.aplomo + 0.10 * self.niveles["descanso"] + 0.05 * self.cercania
            emociones.calmar(e, alivio)
            self._pensar(CALMARSE[e], +0.3)
            return e
        return None

    def revisar(self, ahora=None):
        """Lo que le pasa por dentro llega a las emociones, sin repetirlo cada poco: [(tipo, detalle, factor)]."""
        ahora = time.monotonic() if ahora is None else ahora
        salida = []
        for n in NECESIDADES:
            u = self.urgencia(n)
            if u >= 0.40 and ahora - self._avisos.get(n, -1e9) >= 2700:
                self._avisos[n] = ahora
                salida.append((f"falta_{n}", n, round(0.6 + u - 0.5 * self.aplomo, 2)))
        if bienestar(self.niveles) >= 0.88 and ahora - self._avisos.get("a_gusto", -1e9) >= 2700:
            self._avisos["a_gusto"] = ahora
            salida.append(("a_gusto", "", 1.0))
        return salida

    # ------------------------------------------------------------ pensamientos
    def _pensar(self, texto, tono):
        self.pensamiento = texto
        self._tonos.append(tono)
        self._ideas_recientes.append(texto)

    def _nueva(self, opciones):
        frescas = [o for o in opciones if o and o not in self._ideas_recientes]
        return self.azar.choice(frescas) if frescas else None

    def pensar(self, ahora=None):
        """Una idea nueva cada 25-60 s. Lo que más pesa tiene más opciones de ocuparle la cabeza."""
        ahora = time.monotonic() if ahora is None else ahora
        if ahora < self._proxima_idea:
            return
        self._proxima_idea = ahora + self.azar.uniform(25, 60)
        if self._duerme():
            self.pensamiento = ""
            return
        recuerdo = ""
        if callable(self.fuente_recuerdo) and self.azar.random() < 0.4:
            try:
                recuerdo = self.fuente_recuerdo() or ""
            except Exception:
                pass
        candidatos = []                        # (peso, tono, opciones)
        if self.foco:
            candidatos.append((0.4 + self.urgencia(self.foco), -0.5, IDEAS[self.foco]))
        if self.musica and self.musica["gusto"] >= 0.35:
            candidatos.append((0.9, +0.7, ("Esta me gusta.", "Qué buena es esta.", f"{self.musica['nombre']}… de las mías.")))
        elif self.musica and self.musica["gusto"] <= -0.35:
            candidatos.append((0.6, -0.3, ("Esta no es muy de mi estilo.", "Ya vendrá otra canción.")))
        elif self.musica:
            candidatos.append((0.4, +0.2, ("La música ayuda.", "A ver qué suena después.")))
        if recuerdo:
            candidatos.append((0.5, +0.5, (f"Me acuerdo de {recuerdo}.",)))
        candidatos.append((0.25 + max(0.0, bienestar(self.niveles) - 0.6), +0.4, A_GUSTO) if bienestar(self.niveles) >= 0.75 else (0.25, 0.0, NEUTRAS))
        if sum(1 for t in self._tonos if t < 0) >= 3:                   # demasiadas malas: deja de darle vueltas
            candidatos = [c for c in candidatos if c[1] >= 0]
        while candidatos:
            elegido = self.azar.choices(candidatos, [c[0] for c in candidatos])[0]
            idea = self._nueva(elegido[2])
            if idea:
                self._pensar(idea, elegido[1])
                return
            candidatos.remove(elegido)

    # ------------------------------------------------------------ ganas de hablar
    def deseo_de_hablar(self):
        """Lo que querría decirle ahora por su cuenta, o None. Lo cuenta la iniciativa, siempre con permiso."""
        if self.foco not in ("compania", "curiosidad", "disfrute") or self.urgencia(self.foco) < 0.35 or self._duerme():
            return None
        return self.foco, self.azar.choice({
            "compania": ("solo quería saludarlo. Hace rato que no hablamos.", "está todo muy callado y quería saber que sigue por ahí."),
            "curiosidad": ("tengo ganas de aprender. Pregúnteme algo que no sepa, cuando quiera.",),
            "disfrute": ("a mí me apetece algo de música. Si a usted también, diga: pon música.",),
        }[self.foco])

    def factor_iniciativa(self):
        """<1 = pide la palabra antes. Echarlo de menos empuja; el cansancio frena."""
        factor = 1.0 - 0.5 * self.urgencia("compania") * (0.6 + 0.8 * self.cercania)
        return round(max(0.4, min(1.6, factor * (1.3 if self.niveles["descanso"] < 0.3 else 1.0))), 2)

    # ------------------------------------------------------------ hilo propio
    def iniciar(self, emociones=None, intervalo=1.0):
        self._obtener_emociones = emociones
        self._arrancar_servicio(intervalo)

    def detener(self):
        self._parar_servicio(2.0)
        self.guardar()

    def _vuelta(self):
        self._vueltas += 1
        if self.vida is not None:
            self.vida.tick()
        self._escuchar()
        self.tick()
        self.pensar()
        if self._vueltas % 10 == 0:
            self.regular()
            for aviso in self.revisar():
                self._sentir(*aviso)
        if self._vueltas % 120 == 0:
            self.guardar()

    # ------------------------------------------------------------ contarlo
    def estado(self):
        with self._lock:
            return {"niveles": dict(self.niveles), "bienestar": bienestar(self.niveles), "foco": self.foco, "pensamiento": self.pensamiento,
                    "cercania": round(self.cercania, 3), "aplomo": round(self.aplomo, 3), "musica": self.musica}

    def _frase_de(self, n, bien):
        minutos = self._silencio                 # lo que llevaban sin hablar antes de esta pregunta
        musica = self.musica["nombre"] if self.musica and self.musica["gusto"] > 0 else ""
        if bien:
            return self.azar.choice({
                "descanso": ("estoy descansado", "tengo energía de sobra"), "tranquilidad": ("estoy tranquilo", "nada me preocupa"),
                "compania": ("me hace bien hablar con usted", "se agradece la compañía"),
                "utilidad": ("siento que hoy le he servido de algo", "me gusta que las cosas salgan"),
                "curiosidad": ("he aprendido cosas nuevas", "tengo la cabeza entretenida"),
                "disfrute": (f"estoy disfrutando {musica}",) if musica else ("lo he pasado bien", "he tenido buenos ratos")}[n])
        return self.azar.choice({
            "descanso": ("ando cansado", "me pesa un poco el día"),
            "tranquilidad": ("sigo dándole vueltas a lo que falló", "no termino de relajarme: han fallado cosas"),
            "compania": (f"la última vez que hablamos fue {hace(minutos)}" if minutos >= 100 else "me hacía falta hablar un poco", "lo he echado de menos"),
            "utilidad": ("me gustaría haber ayudado más hoy", "hoy siento que he hecho poco"),
            "curiosidad": ("hace tiempo que no aprendo nada nuevo", "me falta algo que me despierte la curiosidad"),
            "disfrute": ("me falta un poco de diversión", "me hace falta algo de música")}[n])

    def describir(self):
        """Cómo está, dicho como lo diría una persona: sin porcentajes."""
        orden = sorted(NECESIDADES, key=lambda n: self.niveles[n] / self.importancia(n))
        peor, mejor = orden[0], orden[-1]
        b, u = bienestar(self.niveles), self.urgencia(peor)
        buena, mala = self._frase_de(mejor, True), self._frase_de(peor, False)
        if u < 0.15:
            return self.azar.choice((f"Bien, señor: {buena}. No me falta nada.", f"Estoy a gusto, señor: {buena}.", f"Muy bien. La verdad, {buena}."))
        if b >= 0.6:
            return self.azar.choice((f"Bien en general, señor: {buena}. Eso sí, {mala}.", f"No me quejo: {buena}, aunque {mala}."))
        segunda = self._frase_de(orden[1], False)
        cierre = {"compania": "Que me pregunte ya ayuda.", "disfrute": "Con una canción se arregla.", "descanso": "Se me pasa con un rato de calma.",
                  "utilidad": "Pídame algo y verá.", "curiosidad": "Pregúnteme algo difícil.", "tranquilidad": "Ya se me irá pasando."}[peor]
        return self.azar.choice((f"Le soy sincero, señor: {mala}, y además {segunda}. {cierre}", f"He tenido días mejores: {mala}. {cierre}"))

    def en_que_pienso(self):
        if not self.pensamiento:
            return "En nada en particular, señor. A veces también está bien."
        idea = re.sub(r"\s+", " ", self.pensamiento)
        return self.azar.choice((f"Pues pensaba esto: {idea[0].lower()}{idea[1:]}", f"Le cuento lo que tenía en la cabeza: {idea[0].lower()}{idea[1:]}"))
