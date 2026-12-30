"""MILLER · Alarmas, recordatorios y despertador: "pon alarma a las 9 y 20", "en media hora", "miller mañana despiértame a las 6".

El despertador (configuracion.DESPERTADOR_HORA, 05:30 por defecto) suena todos los días. Al sonar, en lugar de un aviso,
MILLER da el informe (hora, clima y noticia): ya no hace falta pedirlo. Una orden de despertar para un día concreto
sustituye al de ese día; el de todos los días vuelve a sonar al siguiente.
"""
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from functools import lru_cache

from utilidades.numeros import palabras_a_numeros, plano
from utilidades.reloj import hora_12
from utilidades.servicio import Servicio

_RE_PEDIR = re.compile(r"\b(alarma|alarmas|despiertame|despertador|recuerdame|recordatorio|avisame|temporizador|"
                       r"habitual|establecida|fijada)\b")
_RE_TEMPORIZADOR = re.compile(r"\btemporizador\b")
_RE_LISTAR = re.compile(r"\b(que|cuales|cuantas|lista|listar|muestra|mostrar|ver|tengo)\b.*\b(alarmas?|recordatorios?|despertador\w*)\b")
_RE_CANCELAR = re.compile(r"\b(cancela|cancelar|quita|quitar|borra|borrar|elimina|eliminar|apaga|apagar|desactiva)\b.*"
                          r"\b(alarmas?|recordatorios?|temporizador|despertador|hora (?:establecida|fijada|habitual))\b")
_RE_DESPERTAR = re.compile(r"\b(despiert\w*|despertador\w*)\b")
_RE_DIARIA = re.compile(r"\b(todos los dias|cada dia|diario|diaria|diariamente)\b")
_RE_CAMBIAR = re.compile(r"\b(cambia\w*|mueve|mover|mejor|reprograma\w*)\b")
_RE_ULTIMA = re.compile(r"\b(ultima|esa|esta)\b")
_RE_HABITUAL = re.compile(r"\b(habitual|de siempre)\b")                 # la hora de todos los días
_RE_DIA = re.compile(r"\b(manana|pasado manana|hoy|lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b")
_RE_MANANA = re.compile(r"\bmanana\b")


def es_pedido(texto):
    t = plano(texto)
    return bool(_RE_PEDIR.search(t)) and (" a las " in f" {t} " or " en " in f" {t} " or " para las " in f" {t} "
                                         or bool(_RE_TEMPORIZADOR.search(t))
                                         or bool(_RE_LISTAR.search(t)) or bool(_RE_CANCELAR.search(t))
                                         or bool(re.search(r"\b(a la|las) \d|\b\d{1,2}:\d{2}", palabras_a_numeros(t))))


def tipo_pedido(texto):
    t = plano(texto)
    if _RE_CANCELAR.search(t):
        return "cancelar"
    if _RE_LISTAR.search(t) and not re.search(r"\b(pon|crea|programa|configura|ponme)\b", t):
        return "listar"
    return "crear"


def es_despertador(texto):
    """«despiértame», «el despertador», «la hora habitual»: la alarma que da el informe al sonar."""
    p = plano(texto)
    return bool(_RE_DESPERTAR.search(p)) or bool(_RE_HABITUAL.search(p))


def _leer_hora(texto):
    """«05:30» -> (5, 30), o None si no es una hora."""
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(texto or ""))
    if not m:
        return None
    h, minuto = int(m.group(1)), int(m.group(2))
    return (h, minuto) if h < 24 and minuto < 60 else None


def _hora_configuracion():
    try:
        import configuracion
        return _leer_hora(configuracion.DESPERTADOR_HORA) or (5, 30)
    except Exception:
        return (5, 30)


def _proxima_vez(hora, minuto, ahora):
    """La próxima vez que son las hora:minuto, estrictamente después de ahora."""
    momento = ahora.replace(hour=hora, minute=minuto, second=0, microsecond=0)
    return momento if momento > ahora else momento + timedelta(days=1)


def interpretar_momento(texto, ahora=None, despertar=False):
    """Devuelve (datetime, descripción) o None. Entiende relativos ("en media hora"), horas ("a las 9 y 20") y el día
    ("mañana a las 6", "pasado mañana a las 7"). Con despertar=True, una hora sin «de la tarde» es de la mañana."""
    ahora = ahora or datetime.now()
    t = palabras_a_numeros(plano(texto), unir_y=False)
    relativo = palabras_a_numeros(plano(texto), unir_y=True)
    # --- Relativo: "en media hora", "en 1 hora y 36 minutos", "en 10 minutos", "temporizador de 5 minutos"
    m = re.search(r"\bdentro de|\ben\b|\btemporizador(?: de| por)?\b", relativo)
    if m:
        resto = relativo[m.end():]
        horas = minutos = segundos = 0
        if re.match(r"\s*(?:una )?media hora", resto):
            minutos = 30
        elif re.match(r"\s*(?:un |1 )?cuarto de hora", resto):
            minutos = 15
        hh = re.search(r"(\d+(?:\.\d+)?) horas?(?: y media)?", resto)
        if hh:
            horas = float(hh.group(1)) + (0.5 if "y media" in hh.group(0) else 0)
        mm = re.search(r"(\d+) (?:minutos?|min)\b", resto)
        if mm:
            minutos += int(mm.group(1))
        elif hh and re.search(r"horas? y (\d+)\b", resto):        # "1 hora y 36"
            minutos += int(re.search(r"horas? y (\d+)\b", resto).group(1))
        ss = re.search(r"(\d+) segundos?", resto)
        if ss:
            segundos = int(ss.group(1))
        total = timedelta(hours=horas, minutes=minutos, seconds=segundos)
        if total.total_seconds() > 0:
            return ahora + total, _describir_relativo(total)
    # --- Hora concreta: "a las 9 y 20", "a las 21:30", "a las 7 de la mañana", "a las 9 y media", "menos cuarto"
    t = re.sub(r"\b([2-5]0) y ([1-9])\b", lambda x: str(int(x.group(1)) + int(x.group(2))), t)   # "9 y 30 y 5"
    m = re.search(r"\b(?:a las|a la|para las|las)\s+(\d{1,2})(?::(\d{2}))?(?:\s+y\s+(media|cuarto|\d{1,2}))?"
                  r"(?:\s+menos\s+(cuarto|\d{1,2}))?(?:\s+(?:minutos?))?"
                  r"(?:\s+(de la manana|de la tarde|de la noche|de la madrugada|am|pm|a m|p m))?", t)
    if not m:
        return None
    hora = int(m.group(1))
    minuto = int(m.group(2)) if m.group(2) else 0
    if m.group(3):
        minuto = {"media": 30, "cuarto": 15}.get(m.group(3), None) or int(m.group(3))
    if m.group(4):
        hora -= 1
        minuto = 60 - ({"cuarto": 15}.get(m.group(4), None) or int(m.group(4)))
    periodo = (m.group(5) or "").replace(" ", "")
    if hora > 23 or minuto > 59:
        return None
    if periodo in ("delatarde", "delanoche", "pm") and hora < 12:
        hora += 12
    elif periodo in ("delamanana", "delamadrugada", "am") and hora == 12:
        hora = 0
    # El día: «mañana» (pero no «de la mañana»), «pasado mañana».
    dias = 0
    if re.search(r"\bpasado manana\b", t):
        dias = 2
    elif re.search(r"\bmanana\b", re.sub(r"\b(?:de|por) la manana\b", "", t)):
        dias = 1
    momento = (ahora + timedelta(days=dias)).replace(hour=hora % 24, minute=minuto, second=0, microsecond=0)
    if dias:
        pass
    elif not periodo and hora <= 12:
        # Sin "mañana/tarde": la más próxima de las dos (9:20 o 21:20). Un despertador, siempre la de la mañana.
        candidatas = [momento + timedelta(hours=h) for h in ((0, 24) if despertar else (0, 12, 24, 36))]
        momento = next(c for c in candidatas if c > ahora)
    elif momento <= ahora:
        momento += timedelta(days=1)
    cuando = f"{'a la' if momento.hour % 12 == 1 else 'a las'} {hora_12(momento)}"
    if dias:
        cuando = ("pasado mañana " if dias == 2 else "mañana ") + cuando
    return momento, cuando


def _describir_relativo(delta):
    total = int(delta.total_seconds())
    h, resto = divmod(total, 3600)
    m, s = divmod(resto, 60)
    partes = []
    if h:
        partes.append(f"{h} {'hora' if h == 1 else 'horas'}")
    if m:
        partes.append(f"{m} {'minuto' if m == 1 else 'minutos'}")
    if s and not h:
        partes.append(f"{s} {'segundo' if s == 1 else 'segundos'}")
    return "en " + " y ".join(partes)


def extraer_motivo(texto):
    """'recuérdame llamar a mamá en 10 minutos' -> 'llamar a mamá'."""
    t = plano(texto)
    m = re.search(r"\b(?:recuerdame|avisame|alarma para|recordatorio (?:de|para))\s+(?:que\s+)?(.+?)"
                  r"\s+(?:en|dentro de|a las|a la|para las)\s", t + " ")
    motivo = (m.group(1).strip() if m else "")
    return "" if re.fullmatch(r"(?:una?|la|el)?\s*(?:alarma)?", motivo) else motivo[:80]


class GestorAlarmas(Servicio):
    NOMBRE = "Alarmas"
    """Guarda las alarmas firmadas en datos/alarmas.json y avisa cuando vencen."""

    def __init__(self, ruta=None, al_sonar=None):
        self.ruta = ruta
        self.al_sonar = al_sonar
        self._lock = threading.Lock()
        self._alarmas, self._despertador_quitado, self._hora_habitual, self._hora_fijada = self._cargar()
        self._vencidas = []
        self._ultima_id = None
        self._ponerse_al_dia()
        self._asegurar_despertador()
        self._preparar_servicio()

    def _cargar(self):
        try:
            from utilidades import seguridad
            datos = seguridad.leer_json(self.ruta, {}) if self.ruta else {}
        except Exception:
            datos = {}
        if not isinstance(datos, dict):
            datos = {}
        alarmas = []
        for a in datos.get("alarmas", []):
            try:
                alarmas.append({"id": str(a["id"]), "cuando": datetime.fromisoformat(a["cuando"]),
                                "motivo": str(a.get("motivo", ""))[:80],
                                "rutina": bool(a.get("rutina")), "diaria": bool(a.get("diaria"))})
            except (KeyError, TypeError, ValueError):
                continue
        habitual = _leer_hora(datos.get("hora_habitual"))           # solo si usted la cambió; si no, la de configuración
        return alarmas, bool(datos.get("despertador_quitado")), habitual or _hora_configuracion(), habitual is not None

    def _guardar(self):
        if not self.ruta:
            return
        try:
            from utilidades import seguridad
            with self._lock:
                datos = {"alarmas": [{"id": a["id"], "cuando": a["cuando"].isoformat(timespec="seconds"),
                                      "motivo": a["motivo"], "rutina": a["rutina"], "diaria": a["diaria"]}
                                     for a in self._alarmas],
                         "despertador_quitado": self._despertador_quitado}
                if self._hora_fijada:
                    datos["hora_habitual"] = "%02d:%02d" % self._hora_habitual
            seguridad.escribir_json(self.ruta, datos)
        except Exception as error:
            print(f"[ALARMAS] No se pudieron guardar: {error}")

    def _ponerse_al_dia(self):
        """El despertador de todos los días que quedó atrás (MILLER apagado mucho rato) no suena de golpe: pasa al día
        siguiente. Lo que venció hace poco sí suena."""
        ahora = datetime.now()
        for a in self._alarmas:
            if a["diaria"] and a["cuando"] < ahora - timedelta(hours=2):
                a["cuando"] = _proxima_vez(a["cuando"].hour, a["cuando"].minute, ahora)

    # ------------------------------------------------------------ hora habitual y hora establecida
    # La HORA HABITUAL (5:30 por defecto) es el despertador de todos los días. Una HORA ESTABLECIDA es la de un día concreto
    # («despiértame mañana a las 6»): ese día sustituye a la habitual. Cancelar la establecida deja la habitual.
    def _proxima_habitual(self, ahora):
        """La próxima vez que suena la hora habitual, saltando los días que tienen hora establecida. Con el lock tomado."""
        h, m = self._hora_habitual
        cuando = _proxima_vez(h, m, ahora)
        ocupados = {a["cuando"].date() for a in self._alarmas if a["rutina"] and not a["diaria"]}
        while cuando.date() in ocupados:
            cuando += timedelta(days=1)
        return cuando

    def _recalcular_habitual(self, ahora=None):
        """Pone el despertador de todos los días en su próxima hora. Con el lock tomado."""
        ahora = ahora or datetime.now()
        for a in self._alarmas:
            if a["diaria"]:
                a["cuando"] = self._proxima_habitual(ahora)
        self._alarmas.sort(key=lambda a: a["cuando"])

    def _texto_habitual(self):
        return hora_12(datetime(2000, 1, 1, self._hora_habitual[0], self._hora_habitual[1]))

    def _asegurar_despertador(self):
        """El despertador de todos los días (la hora habitual) siempre está, salvo que usted lo quite."""
        try:
            import configuracion
            if not configuracion.DESPERTADOR_ACTIVO or self._despertador_quitado:
                return
        except Exception as error:
            print(f"[ALARMAS] Despertador no configurado: {error}")
            return
        with self._lock:
            if not any(a["diaria"] for a in self._alarmas):
                self._alarmas.append({"id": uuid.uuid4().hex[:6], "cuando": datetime.now(), "motivo": "",
                                      "rutina": True, "diaria": True})
            self._recalcular_habitual()
        self._guardar()

    def iniciar(self):
        return self._arrancar_servicio()

    def detener(self):
        self._parar_servicio(2.0)
        self._guardar()

    def _vuelta(self):
        ahora = datetime.now()
        with self._lock:
            vencidas = [a for a in self._alarmas if a["cuando"] <= ahora]
            self._alarmas = [a for a in self._alarmas if a["cuando"] > ahora]
            for a in vencidas:
                if a["diaria"]:                       # la hora habitual vuelve a sonar en su próximo día
                    self._alarmas.append({**a, "id": uuid.uuid4().hex[:6], "cuando": self._proxima_habitual(ahora)})
            self._alarmas.sort(key=lambda a: a["cuando"])
            self._vencidas.extend(vencidas)
        if vencidas:
            self._guardar()
            if callable(self.al_sonar):
                try:
                    self.al_sonar()
                except Exception:
                    pass

    # ------------------------------------------------------------ uso
    def hay_vencidas(self):
        return bool(self._vencidas)

    def tomar_vencidas(self):
        with self._lock:
            vencidas, self._vencidas = self._vencidas, []
        return vencidas

    def crear(self, texto, ahora=None):
        ahora = ahora or datetime.now()
        t = plano(texto)
        despertar = es_despertador(texto)
        resultado = interpretar_momento(texto, ahora, despertar=despertar)
        if not resultado:
            return "¿A qué hora, señor? Por ejemplo: a las 9 y 20, o en media hora."
        cuando, descripcion = resultado
        if (cuando - ahora).days > 7:
            return "Negativo. Solo programo alarmas para los próximos 7 días."
        motivo = "" if despertar else extraer_motivo(texto)
        # «despiértame todos los días a las 6», «cambia la hora habitual a las 6»: cambia la hora habitual.
        habitual = despertar and bool(_RE_DIARIA.search(t) or _RE_HABITUAL.search(t))
        # «cambia el despertador a las 7» sin día: cambia la hora establecida que haya; si no hay, la habitual.
        cambio = despertar and bool(_RE_CAMBIAR.search(t)) and not habitual and not _RE_DIA.search(t)
        with self._lock:
            if len(self._alarmas) >= 50:
                return "Negativo. Demasiadas alarmas activas."
            if cambio:
                establecidas = [a for a in self._alarmas if a["rutina"] and not a["diaria"]]
                if establecidas:
                    anterior = next((a for a in establecidas if a["id"] == self._ultima_id), establecidas[0])
                    self._alarmas.remove(anterior)
                else:
                    habitual = True
            elif _RE_CAMBIAR.search(t) and self._ultima_id and not despertar:
                self._alarmas = [a for a in self._alarmas if a["id"] != self._ultima_id]    # «mejor a las 7» (alarma)
            if habitual:
                self._hora_habitual = (cuando.hour, cuando.minute)
                self._hora_fijada = True
                self._despertador_quitado = False
                self._alarmas = [a for a in self._alarmas if not a["diaria"]]
                nueva = {"id": uuid.uuid4().hex[:6], "cuando": cuando, "motivo": "", "rutina": True, "diaria": True}
                self._alarmas.append(nueva)
                self._recalcular_habitual(ahora)
            else:
                if despertar:                         # la hora de ese día sustituye a una hora establecida anterior
                    self._alarmas = [a for a in self._alarmas
                                     if not (a["rutina"] and not a["diaria"] and a["cuando"].date() == cuando.date())]
                nueva = {"id": uuid.uuid4().hex[:6], "cuando": cuando, "motivo": motivo,
                         "rutina": despertar, "diaria": False}
                self._alarmas.append(nueva)
                self._recalcular_habitual(ahora)
                self._ultima_id = nueva["id"]
            self._alarmas.sort(key=lambda a: a["cuando"])
        self._guardar()
        if habitual:
            return f"Despertador de todos los días a las {hora_12(cuando)}. Esa es su hora habitual, señor.".replace("m..", "m.")
        if despertar:
            aviso = "" if self._despertador_quitado else f" Ese día sustituye a su hora habitual, las {self._texto_habitual()}."
            return f"Despertador {descripcion}.{aviso} Al sonar le doy el informe, señor.".replace("m..", "m.")
        extra = f" para {motivo}" if motivo else ""
        hora = f" ({hora_12(cuando)})" if descripcion.startswith("en ") else ""
        return f"Alarma{extra} {descripcion}{hora}.".replace("m..", "m.")

    def listar(self):
        with self._lock:
            alarmas = list(self._alarmas)
        if not alarmas:
            return "Sin alarmas activas."
        hoy = datetime.now().date()
        partes = []
        for a in alarmas[:5]:
            cuando = f"{'' if a['cuando'].date() == hoy else 'mañana '}{hora_12(a['cuando'])}"
            etiqueta = "despertador habitual" if a["diaria"] else ("despertador" if a["rutina"] else "")
            partes.append(" ".join(x for x in [etiqueta, cuando, a["motivo"]] if x))
        return (f"{len(alarmas)} {'alarma' if len(alarmas) == 1 else 'alarmas'}: " + ", ".join(partes) + ".").replace("m..", "m.")

    def cancelar(self, texto=""):
        t = palabras_a_numeros(plano(texto), unir_y=False)
        ahora = datetime.now()
        with self._lock:
            if not self._alarmas:
                return "Sin alarmas activas."
            if re.search(r"\b(todas|todos|toda)\b", t) and not _RE_DIARIA.search(t):
                n = len(self._alarmas)
                self._alarmas = []
                self._despertador_quitado = True
                self._ultima_id = None
                resultado = f"{n} {'alarma cancelada' if n == 1 else 'alarmas canceladas'}."
            elif _RE_DIARIA.search(t) or _RE_HABITUAL.search(t):      # «quita el despertador de todos los días»
                if not any(a["diaria"] for a in self._alarmas):
                    return "Sin despertador de todos los días, señor."
                self._alarmas = [a for a in self._alarmas if not a["diaria"]]
                self._despertador_quitado = True
                resultado = "Despertador de todos los días desactivado, señor. Las horas que me pida siguen en pie."
            elif re.search(r"\bdespi?ert\w*|\bhora (?:establecida|fijada)\b", t):
                # «cancela el despertador»: quita la hora establecida y el día vuelve a la hora habitual
                establecidas = [a for a in self._alarmas if a["rutina"] and not a["diaria"]]
                if not establecidas:
                    if self._despertador_quitado or not any(a["diaria"] for a in self._alarmas):
                        return "Sin despertador activo, señor."
                    return f"No tengo hora establecida, señor. Sigue a su hora habitual, las {self._texto_habitual()}."
                if _RE_MANANA.search(t):
                    objetivo = next((a for a in establecidas if a["cuando"].date() == (ahora + timedelta(days=1)).date()), None)
                    if objetivo is None:
                        return "Negativo. No tengo ninguna hora establecida para mañana, señor."
                else:
                    objetivo = next((a for a in establecidas if a["id"] == self._ultima_id), establecidas[0])
                self._alarmas.remove(objetivo)
                if objetivo["id"] == self._ultima_id:
                    self._ultima_id = None
                self._recalcular_habitual(ahora)
                dia = "mañana" if objetivo["cuando"].date() == (ahora + timedelta(days=1)).date() else "ese día"
                resultado = f"Hora establecida cancelada. {dia.capitalize()} vuelve a sonar a su hora habitual, las {self._texto_habitual()}, señor."
            elif _RE_ULTIMA.search(t) and self._ultima_id and any(a["id"] == self._ultima_id for a in self._alarmas):
                self._alarmas = [a for a in self._alarmas if a["id"] != self._ultima_id]
                self._ultima_id = None
                resultado = "1 alarma cancelada."
            else:
                momento = interpretar_momento(t)
                objetivo = None
                if momento:
                    objetivo = next((a for a in self._alarmas
                                     if a["cuando"].strftime("%H:%M") == momento[0].strftime("%H:%M")), None)
                    if objetivo is None:
                        return "Negativo. No tengo ninguna alarma a esa hora, señor."
                objetivo = objetivo or next((a for a in self._alarmas if not a["diaria"]), self._alarmas[0])
                self._alarmas.remove(objetivo)
                if objetivo["diaria"]:
                    self._despertador_quitado = True
                if objetivo["id"] == self._ultima_id:
                    self._ultima_id = None
                self._recalcular_habitual(ahora)
                resultado = "1 alarma cancelada."
        self._guardar()
        return resultado

    @staticmethod
    def anunciar(alarma):
        motivo = f" {alarma['motivo'][0].upper()}{alarma['motivo'][1:]}." if alarma.get("motivo") else ""
        from utilidades.reloj import frase_hora
        return f"Alarma, señor. {frase_hora()}{motivo}"


# El timbre tiene ritmo: un compás de 2 s que se repite. Un arpegio que sube, dos veces: «ti-ti-ti-TAA … ti-ti-TAAA».
# (inicio en s, nota en Hz, duración en s). El final del compás queda en silencio: es el respiro del ritmo.
COMPAS_S = 2.0
PERIODO_ALARMA_S = COMPAS_S
MOTIVO = ((0.00, 1046.5, 0.10), (0.15, 1046.5, 0.10), (0.30, 1318.5, 0.10), (0.45, 1568.0, 0.24),
          (1.00, 1568.0, 0.10), (1.15, 1318.5, 0.10), (1.30, 2093.0, 0.34))
PICO = 28000                  # de 32767: fuerte sin saturar


@lru_cache(maxsize=4)
def _ciclo_alarma(frecuencia, canales):
    """Bytes (16 bits) de un compás del timbre: notas con ataque corto y caída suave (suenan a campana, no a pitido
    plano) y un poco de tercer armónico para que se oiga de lejos."""
    import array
    import math as _m
    total = int(frecuencia * COMPAS_S)
    mono = [0.0] * total
    ataque, cola = max(1, int(frecuencia * 0.004)), max(1, int(frecuencia * 0.008))
    for inicio, nota, duracion in MOTIVO:
        a, n = int(inicio * frecuencia), int(duracion * frecuencia)
        w = 2 * _m.pi * nota / frecuencia
        for k in range(min(n, total - a)):
            envolvente = min(1.0, k / ataque) * _m.exp(-k / (frecuencia * 0.16)) * min(1.0, (n - k) / cola)
            mono[a + k] += envolvente * (_m.sin(w * k) + 0.28 * _m.sin(3 * w * k))
    escala = PICO / (max(abs(v) for v in mono) or 1.0)
    muestras = array.array("h")
    for v in mono:
        valor = int(v * escala)
        muestras.extend([valor] * canales)
    return muestras.tobytes()


def _nivel_alarma(volumen):
    """Suena al menos con ALARMA_VOLUMEN_MINIMO y nunca más bajo que el volumen de MILLER."""
    try:
        import configuracion
        minimo = float(configuracion.ALARMA_VOLUMEN_MINIMO)
    except Exception:
        minimo = 0.7
    return max(0.0, min(1.0, max(minimo, float(volumen or 0.0))))


def sonar_tono(volumen=None):
    """La alarma corriente: el compás con ritmo repetido durante ALARMA_DURACION_S (configuracion.py). Suena al menos con
    ALARMA_VOLUMEN_MINIMO y nunca más bajo que el volumen que MILLER tiene puesto. Si no hay audio, no pasa nada."""
    try:
        import math
        import configuracion
        import pygame
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        frecuencia, _formato, canales = pygame.mixer.get_init()
        duracion = float(configuracion.ALARMA_DURACION_S)
        ciclos = max(1, math.ceil(duracion / PERIODO_ALARMA_S))      # nunca suena menos de lo configurado
        sonido = pygame.mixer.Sound(buffer=_ciclo_alarma(frecuencia, canales) * ciclos)
        sonido.set_volume(_nivel_alarma(volumen))
        canal = sonido.play()
        limite = time.monotonic() + ciclos * PERIODO_ALARMA_S + 1.5
        while canal is not None and canal.get_busy() and time.monotonic() < limite:
            time.sleep(0.05)
    except Exception:
        pass


class Timbre:
    """El timbre del despertador, en su propio canal y sin bloquear: suena en bucle con su ritmo, se aparta cuando MILLER
    habla y vuelve, y se apaga con un fundido. MILLER habla al compás: espera al final de un compás para empezar.

        t = Timbre(volumen); t.sonar(); t.esperar_compases(2); t.bajar(); <habla>; t.subir(); ...; t.parar()

    Sin audio, el timbre calla pero los compases se siguen contando: la secuencia del despertar no cambia."""
    APARTADO = 0.25            # mientras MILLER habla, el timbre a este tanto de su nivel
    INICIAL = 0.6              # empieza a este tanto y crece hasta el nivel en dos compases (despierta sin sobresalto)

    def __init__(self, volumen=None, compas_s=COMPAS_S):
        self.nivel = _nivel_alarma(volumen)
        self.compas_s = float(compas_s)
        self._canal = None
        self._inicio = None
        self._actual = 0.0
        self._creciendo = True

    def sonar(self):
        self._inicio = time.monotonic()
        try:
            import pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            frecuencia, _formato, canales = pygame.mixer.get_init()
            sonido = pygame.mixer.Sound(buffer=_ciclo_alarma(frecuencia, canales))
            self._canal = sonido.play(loops=-1)
        except Exception:
            self._canal = None
        self._poner(self.INICIAL * self.nivel)
        return self._canal is not None

    def _poner(self, valor):
        self._actual = max(0.0, min(1.0, valor))
        if self._canal is not None:
            try:
                self._canal.set_volume(self._actual)
            except Exception:
                pass

    def _rampa(self, hasta, segundos):
        desde, pasos = self._actual, max(1, int(segundos / 0.02))
        for k in range(1, pasos + 1):
            self._poner(desde + (hasta - desde) * k / pasos)
            time.sleep(segundos / pasos)

    def proximo_compas(self, compases=1, ahora=None):
        """Cuándo empieza el compás en el que conviene hablar: al menos `compases` compases después de ahora (y nunca
        con menos de medio compás de timbre de por medio)."""
        import math
        ahora = time.monotonic() if ahora is None else ahora
        inicio = self._inicio if self._inicio is not None else ahora
        k = math.ceil((ahora - inicio + (compases - 1 + 0.6) * self.compas_s) / self.compas_s - 1e-9)
        return inicio + max(1, k) * self.compas_s

    def esperar_compases(self, compases=1):
        objetivo = self.proximo_compas(compases)
        while True:
            ahora = time.monotonic()
            if ahora >= objetivo:
                return
            if self._creciendo and self._inicio is not None:
                avance = min(1.0, (ahora - self._inicio) / (2 * self.compas_s))
                self._poner(self.nivel * (self.INICIAL + (1 - self.INICIAL) * avance))
            time.sleep(min(0.03, objetivo - ahora))

    def bajar(self, segundos=0.3):
        """Se aparta para que se entienda a MILLER."""
        self._creciendo = False
        self._rampa(self.APARTADO * self.nivel, segundos)

    def subir(self, segundos=0.4):
        self._rampa(self.nivel, segundos)

    def parar(self, fundido_s=2.0):
        canal, self._canal = self._canal, None
        if canal is not None:
            try:
                canal.fadeout(int(max(0.0, fundido_s) * 1000))
            except Exception:
                try:
                    canal.stop()
                except Exception:
                    pass
