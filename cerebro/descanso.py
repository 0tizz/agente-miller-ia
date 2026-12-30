"""MILLER · DESCANSO: darse cuenta de que usted se quedó dormido.

De noche (NOCHE_DESDE a NOCHE_HASTA), si pasa un rato sin señales suyas:
  · con música: le pregunta si sigue despierto (SUENO_PREGUNTAS veces, con SUENO_ESPERA_RESPUESTA_S entre una y otra).
    Si nadie contesta, baja la música poco a poco (SUENO_BAJADA_MIN) hasta pausarla, y deja el volumen como estaba
    para la próxima vez.
  · sin música: no pregunta, para no despertarle. Pasado SUENO_SIN_MUSICA_MIN le da por dormido.
Dormido usted, MILLER estudia un rato corto (ESTUDIO_NOCTURNO_MIN, cerebro/estudio.py), escribe la bitácora y queda en
reposo: no pide la palabra. «Miller, me voy a dormir» empieza la bajada sin preguntar.

Señales suyas: una orden (principal.ejecutar_orden), una respuesta a la pregunta, una tecla o un clic en la ventana.
Lo que el micrófono oiga sin ir dirigido a MILLER no cuenta: la letra de una canción no lo mantiene despierto.
Con una señal todo vuelve: si la música estaba bajando recupera el volumen, y si es un día nuevo repasa la bitácora.

Estados: despierto -> preguntando -> bajando -> estudiando -> reposo -> (una señal o el despertador) despierto
"""
import re
import threading
import time
from datetime import datetime

import configuracion
from utilidades.servicio import Servicio
from utilidades.texto import limpio

DESPIERTO, PREGUNTANDO, BAJANDO, ESTUDIANDO, REPOSO = "despierto", "preguntando", "bajando", "estudiando", "reposo"


def _minutos(hhmm, defecto):
    try:
        h, m = (int(x) for x in str(hhmm).split(":"))
        return (h % 24) * 60 + m % 60
    except (TypeError, ValueError):
        return defecto


def _hora_hhmm(hhmm, defecto):
    """«04:30» -> (4, 30); si no es una hora, el defecto."""
    try:
        h, m = (int(x) for x in str(hhmm).split(":"))
        return (h % 24, m % 60)
    except (TypeError, ValueError):
        return defecto


def clasificar_respuesta(texto):
    """¿Qué contestó a «¿sigue despierto?»? 'despierto', 'dormir' o None (no es una respuesta)."""
    t = re.sub(r"\b(miller|senor|por favor|oye|pues|bueno|eh|ah|mm+)\b", " ", limpio(texto))
    t = " ".join(t.split())
    if not t or len(t.split()) > 8:
        return None
    if re.search(r"\b(sigo despierto|estoy despierto|no estoy dormido|no me he dormido|no me dormi|aqui estoy|"
                 r"sigo aqui|aun no|todavia no|aun estoy|todavia estoy)\b", t):
        return "despierto"
    if re.search(r"\b(dormir|dormido|dormida|acostar|acostarme|cama|sueno|buenas noches|apaga\w*|pausa\w*|"
                 r"quita la musica|para la musica|ya no|no gracias|bajala|baja la musica)\b", t) or t == "no":
        return "dormir"
    if re.search(r"\b(si|claro|sigo|sigue|despierto|despierta|todavia|aun|continua|continue|dejala|deja la musica|"
                 r"presente|vale|ok|listo|por supuesto)\b", t):
        return "despierto"
    from cerebro.respuestas import entender           # «sisas», «de una», «mejor no»…
    r = entender(t)
    return {"si": "despierto", "no": "dormir"}.get(r.clase)


class Descanso(Servicio):
    NOMBRE, INTERVALO, ESPERA_INICIAL = "Descanso", 5.0, 10.0
    PREGUNTAS = ("¿Sigue despierto, señor?",
                 "¿Señor? Si no me responde, bajaré la música poco a poco.")
    PASO_BAJADA_S = 20.0               # cada cuánto baja un poco la música
    PISO = 0.02                        # hasta dónde baja antes de pausar (0-1)

    def __init__(self, cerebro, estudio=None, activa=True, desde="21:00", hasta="05:00", sin_senales_min=30,
                 sin_musica_min=45, preguntas=2, espera_respuesta_s=15, bajada_min=8, estudio_min=10,
                 reloj=None, monotonico=None):
        self.cerebro = cerebro
        self.estudio = estudio
        self.activa = bool(activa)
        self.desde, self.hasta = _minutos(desde, 21 * 60), _minutos(hasta, 5 * 60)
        self.sin_senales_s = max(60.0, float(sin_senales_min) * 60)
        self.sin_musica_s = max(60.0, float(sin_musica_min) * 60)
        self.max_preguntas = max(0, int(preguntas))
        self.espera_s = max(5.0, float(espera_respuesta_s))
        self.bajada_s = max(30.0, float(bajada_min) * 60)
        self.estudio_s = max(0.0, float(estudio_min) * 60)
        self.reloj = reloj or datetime.now
        self.monotonico = monotonico or time.monotonic
        self._lock = threading.RLock()
        self.estado = DESPIERTO
        self._ultima_senal = self.monotonico()
        self._fuentes = []
        self._preguntas_hechas = 0
        self._momento_pregunta = None
        self._pregunta_lista = False
        self._lista_desde = None
        self._volumen_original = None
        self._bajada_inicio = None
        self._ultimo_paso = None
        self._parar_estudio = threading.Event()
        self._hilo_estudio = None
        self._bitacora_dia = None          # el día lógico cuya bitácora de la madrugada ya se escribió
        self._preparar_servicio()

    # ------------------------------------------------------------ servicio
    def iniciar(self):
        return self._arrancar_servicio(self.INTERVALO)

    def detener(self):
        self._parar_servicio()
        self._parar_estudio.set()
        with self._lock:
            if self.estado == BAJANDO:
                self._recuperar_volumen()            # al cerrar no se queda la música baja para la próxima vez

    def _vuelta(self):
        self.tick()

    # ------------------------------------------------------------ alrededores
    def agregar_fuente(self, fuente):
        """fuente(): instante (time.monotonic) de la última vez que usted tocó algo (la ventana, por ejemplo)."""
        if callable(fuente):
            self._fuentes.append(fuente)

    def _senal_de_fuentes(self):
        ultima = 0.0
        for fuente in self._fuentes:
            try:
                ultima = max(ultima, float(fuente() or 0.0))
            except Exception:
                continue
        return ultima

    def _reproductor(self):
        return getattr(getattr(self.cerebro, "comandos", None), "reproductor", None)

    def _suena(self):
        rep = self._reproductor()
        try:
            return bool(rep is not None and rep.esta_reproduciendo())
        except Exception:
            return False

    def _informar(self, texto):
        estudio = self.estudio
        if estudio is not None and callable(getattr(estudio, "informar", None)):
            estudio.informar(texto)
        else:
            print(f"[DESCANSO] {texto}")

    def es_noche(self, momento=None):
        momento = momento or self.reloj()
        minuto = momento.hour * 60 + momento.minute
        if self.desde > self.hasta:                  # cruza la medianoche (21:00 a 05:00)
            return minuto >= self.desde or minuto < self.hasta
        return self.desde <= minuto < self.hasta

    def en_reposo(self):
        """Mientras no esté despierto del todo (preguntando, bajando, estudiando o en reposo), MILLER no pide la palabra."""
        return self.activa and self.estado != DESPIERTO

    # ------------------------------------------------------------ cada vuelta
    def tick(self, ahora=None, mono=None):
        if not self.activa:
            return self.estado
        ahora = ahora or self.reloj()
        mono = self.monotonico() if mono is None else mono
        self._bitacora_de_la_noche(ahora)
        with self._lock:
            senal = self._senal_de_fuentes()
            if senal > self._ultima_senal:
                self._ultima_senal = senal
                if self.estado != DESPIERTO:
                    self._despertar("la ventana")
            quieto = mono - self._ultima_senal
            if self.estado == DESPIERTO:
                if not self.es_noche(ahora):
                    return self.estado
                if self._suena():
                    if quieto >= self.sin_senales_s and self.max_preguntas:
                        self._empezar_preguntas(mono)
                    elif quieto >= self.sin_senales_s:
                        self._empezar_bajada(mono)
                elif quieto >= self.sin_musica_s:
                    self._dormirse("sin señales suyas y sin música")
            elif self.estado == PREGUNTANDO:
                if not self._suena():                # la música se acabó sola: ya no hace falta preguntar
                    self.estado = DESPIERTO
                elif self._pregunta_lista:
                    if mono - self._lista_desde >= self.espera_s:      # nadie pudo hacerla (sin voz): cuenta como hecha
                        self._pregunta_lista = False
                        self._preguntas_hechas += 1
                        self._momento_pregunta = mono
                elif self._momento_pregunta is not None and mono - self._momento_pregunta >= self.espera_s:
                    if self._preguntas_hechas < self.max_preguntas:
                        self._pregunta_lista, self._lista_desde = True, mono
                    else:
                        self._empezar_bajada(mono)
            elif self.estado == BAJANDO:
                self._paso_bajada(mono)
            return self.estado

    # ------------------------------------------------------------ bitácora de la madrugada
    def _bitacora_de_la_noche(self, ahora):
        """A la hora fija (BITACORA_HORA, antes de que acabe la noche) escribe la bitácora del día, esté usted dormido o no.
        Una vez por día lógico: si al dormirse ya la escribió, esta la pone al día con todo lo que pasó después."""
        from cerebro.estudio import dia_logico, hora_de_corte
        if self.estudio is None or not callable(getattr(self.estudio, "estudiar", None)):
            return
        inicio = _hora_hhmm(getattr(configuracion, "BITACORA_HORA", "04:30"), (4, 30))
        hora = (ahora.hour, ahora.minute)
        if not (inicio <= hora < hora_de_corte()):
            return
        dia = dia_logico(ahora)
        with self._lock:
            if self._bitacora_dia == dia:
                return
            self._bitacora_dia = dia
        threading.Thread(target=self._escribir_bitacora_de_la_noche, args=(dia,), daemon=True,
                         name="MILLER-Bitacora").start()

    def _escribir_bitacora_de_la_noche(self, dia):
        try:
            self.estudio.estudiar(0, None, nocturno=False, dia=dia, solo_si_hay=True)     # interna: no se muestra
        except Exception as error:
            print(f"[DESCANSO] La bitácora de la noche falló: {error}")
        try:                                            # y, como quien ordena antes de despertar, el mantenimiento
            from utilidades import mantenimiento
            mantenimiento.ejecutar(self.cerebro)
        except Exception as error:
            print(f"[DESCANSO] El mantenimiento de la noche falló: {error}")

    # ------------------------------------------------------------ preguntar
    def _empezar_preguntas(self, mono):
        self.estado = PREGUNTANDO
        self._preguntas_hechas = 0
        self._momento_pregunta = None
        self._pregunta_lista, self._lista_desde = True, mono
        self._informar(f"Noche sin señales suyas desde hace {round(self.sin_senales_s / 60)} min: le pregunto si sigue despierto.")

    def hay_pregunta(self):
        """principal.py la mira en su bucle: hay una pregunta que hacer en voz alta."""
        return self.activa and self._pregunta_lista

    def tomar_pregunta(self):
        """La pregunta que toca hacer ahora (y queda contada), o None."""
        with self._lock:
            if not self._pregunta_lista:
                return None
            texto = self.PREGUNTAS[min(self._preguntas_hechas, len(self.PREGUNTAS) - 1)]
            self._preguntas_hechas += 1
            self._pregunta_lista = False
            self._momento_pregunta = self.monotonico()
            return texto

    def esperando_respuesta(self):
        """Ya preguntó y aún puede contestar (también mientras la música baja)."""
        return self.activa and self.estado in (PREGUNTANDO, BAJANDO) and self._preguntas_hechas > 0

    def responder(self, texto):
        """Lo que usted contestó. Devuelve lo que MILLER dice, o None si la frase no era una respuesta (entonces es una
        orden normal, o nada)."""
        detectar = getattr(self.cerebro, "detectar_intencion", None)
        try:
            if callable(detectar) and detectar(texto) not in ("DESCONOCIDA", "SALUDO", "PREGUNTA_INTERNET"):
                return None                          # es una orden: que la cumpla (y eso ya es una señal)
        except Exception:
            pass
        clase = clasificar_respuesta(texto)
        if clase == "despierto":
            suena = self._suena()
            self.actividad("respuesta")
            return "Entendido, señor. Sigo con la música." if suena else "Entendido, señor."
        if clase == "dormir":
            return self.a_dormir("respuesta")
        return None

    # ------------------------------------------------------------ señales suyas
    def actividad(self, motivo=""):
        """Una señal suya: una orden, una respuesta. Si estaba bajando la música o descansando, vuelve."""
        with self._lock:
            self._ultima_senal = self.monotonico()
            if self.estado != DESPIERTO:
                self._despertar(motivo)

    def despertar(self, motivo="despertador"):
        """El despertador sonó: el día empieza (y repasa la bitácora de ayer)."""
        with self._lock:
            self._ultima_senal = self.monotonico()
            estaba = self.estado
            self._despertar(motivo)
            if estaba == DESPIERTO:
                self._repasar()

    def _despertar(self, motivo):
        estaba = self.estado
        self.estado = DESPIERTO
        self._pregunta_lista = False
        self._preguntas_hechas = 0
        self._momento_pregunta = None
        if estaba == BAJANDO:
            self._recuperar_volumen()
            self._informar("Señal suya: la música vuelve a su volumen.")
        if estaba == ESTUDIANDO:
            self._parar_estudio.set()                # termina rápido y escribe la bitácora igual
        if estaba in (ESTUDIANDO, REPOSO):
            self._repasar()

    def _repasar(self):
        estudio = self.estudio
        if estudio is not None and callable(getattr(estudio, "repasar", None)):
            threading.Thread(target=estudio.repasar, daemon=True, name="MILLER-Repaso").start()

    # ------------------------------------------------------------ dormirse
    def a_dormir(self, motivo="orden"):
        """«Me voy a dormir»: baja la música poco a poco (sin preguntar) o, si no suena, empieza a estudiar."""
        with self._lock:
            self._ultima_senal = self.monotonico()
            if self._suena():
                if self.estado != BAJANDO:
                    self._empezar_bajada(self.monotonico())
                return f"Que descanse, señor. Bajo la música poco a poco en {round(self.bajada_s / 60)} minutos."
            self._dormirse(motivo)
            return "Que descanse, señor."

    def _empezar_bajada(self, mono):
        rep = self._reproductor()
        try:
            volumen = float(rep.volumen) if rep is not None else 0.0
        except (TypeError, ValueError, AttributeError):
            volumen = 0.0
        if rep is None or volumen <= self.PISO:
            self._terminar_bajada()
            return
        self.estado = BAJANDO
        self._volumen_original = volumen
        self._bajada_inicio = mono
        self._ultimo_paso = mono
        self._pregunta_lista = False
        self._informar(f"Bajo la música poco a poco ({round(self.bajada_s / 60)} min) hasta pausarla.")

    def volumen_en(self, progreso):
        """El volumen a mitad de la bajada: cae en proporción (como lo oye el oído), no en línea recta."""
        v0 = self._volumen_original or 0.0
        if v0 <= self.PISO:
            return v0
        progreso = max(0.0, min(1.0, progreso))
        return v0 * (self.PISO / v0) ** progreso

    def _paso_bajada(self, mono):
        if not self._suena():                        # la pausó usted o se acabó la cola
            self._terminar_bajada(pausar=False)
            return
        progreso = (mono - self._bajada_inicio) / self.bajada_s
        if progreso >= 1.0:
            self._terminar_bajada()
            return
        if mono - self._ultimo_paso >= self.PASO_BAJADA_S:
            self._ultimo_paso = mono
            try:
                self._reproductor().establecer_volumen(self.volumen_en(progreso))
            except Exception as error:
                print(f"[DESCANSO] No pude bajar la música: {error}")

    def _terminar_bajada(self, pausar=True):
        rep = self._reproductor()
        if pausar and rep is not None:
            try:
                rep.pausar()
            except Exception as error:
                print(f"[DESCANSO] No pude pausar la música: {error}")
        self._recuperar_volumen()                    # pausada, el volumen vuelve a lo de antes: la próxima vez suena igual
        self._dormirse("la música terminó de bajar")

    def _recuperar_volumen(self):
        v0, self._volumen_original = self._volumen_original, None
        rep = self._reproductor()
        if v0 is not None and rep is not None:
            try:
                rep.establecer_volumen(v0)
            except Exception as error:
                print(f"[DESCANSO] No pude recuperar el volumen: {error}")

    def _dormirse(self, motivo):
        self.estado = ESTUDIANDO
        self._pregunta_lista = False
        self._parar_estudio.clear()
        if self.estudio is None:
            self.estado = REPOSO
            return
        if self._hilo_estudio is not None and self._hilo_estudio.is_alive():
            return                                   # el estudio que ya iba sigue a su ritmo: no se abre otro
        self._informar(f"Le doy por dormido ({motivo}). Estudio un rato lo de hoy y luego descanso.")
        self._hilo_estudio = threading.Thread(target=self._estudiar, daemon=True, name="MILLER-Estudio")
        self._hilo_estudio.start()

    def _estudiar(self):
        try:
            self.estudio.estudiar(self.estudio_s, self._parar_estudio, nocturno=True)     # interna: no se muestra
        except Exception as error:
            print(f"[DESCANSO] El estudio falló: {error}")
        with self._lock:
            if self.estado == ESTUDIANDO:
                self.estado = REPOSO
