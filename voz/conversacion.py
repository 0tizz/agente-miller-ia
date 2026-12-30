"""MILLER · Conversación fluida: seguimiento sin repetir el nombre y modo llamada.

Hay UNA conversación compartida (actual()): la usan el bucle de voz, el Chat y los comandos («Miller, hablemos» se
puede decir o escribir). En MODO LLAMADA no hace falta decir «Miller» para dar una orden; se cuelga con «fin de la
llamada» o sola, tras CONVERSACION_FIN_INACTIVIDAD segundos sin ninguna orden (el ruido de fondo no la mantiene viva).
"""
import re
import threading
import time

from utilidades.texto import limpio as _normalizar


# «hablemos», «Miller, hablemos», «activa el modo llamada», «modo conversación», «llámame»… (texto ya normalizado)
PATRON_INICIO = (r"(?:miller )?(?:(?:por favor )?(?:activa(?:r)?|activame|enciende|encender|pon(?:me)?|poner|entra(?:r)? en|"
                 r"inicia(?:r)?|abre|abrir|empieza|empezar|comienza|comenzar|vamos a|quiero)\s+(?:el |la |un |una )?)?"
                 r"(?:modo (?:llamada|conversacion|charla)|llamada|conversacion)(?: por favor)?|"
                 r"(?:miller )?(?:hablemos|conversemos|charlemos|platiquemos)(?: un rato| un poco)?(?: por favor)?|"
                 r"(?:miller )?(?:vamos a|quiero) (?:hablar|conversar|charlar)(?: contigo)?(?: un rato| un poco)?|"
                 r"(?:miller )?modo llamada (?:activado|activo|on)")
# «fin de la llamada», «desactiva el modo llamada», «cuelga», «sal del modo llamada»… (siempre cuelgan)
PATRON_FIN = (r"(?:miller )?(?:fin (?:de la|del modo) (?:llamada|conversacion)|fin de llamada|cuelga(?: la llamada)?|colgar|"
              r"(?:desactiva(?:r)?|apaga(?:r)?|quita(?:r)?|termina(?:r)?|cierra(?:r)?|acaba(?:r)?|finaliza(?:r)?)\s+"
              r"(?:el |la )?(?:modo (?:llamada|conversacion|charla)|llamada|conversacion)|"
              r"sal(?:ir)? del modo (?:llamada|conversacion)|modo llamada (?:desactivado|off))(?: por favor)?")
# Solo DURANTE la llamada también cuelgan: «eso es todo», «gracias, eso es todo», «corto», «hasta luego Miller».
PATRON_FIN_EN_LLAMADA = r"(?:miller )?(?:eso es todo|gracias eso es todo|corto|cambio y fuera|hasta luego miller|hasta luego)"


class Conversacion:
    """Tras cada respuesta deja unos segundos para seguir hablando sin decir "Miller"; en modo llamada, todo el rato."""
    _RE_INICIO = re.compile(rf"^(?:{PATRON_INICIO})$")
    _RE_FIN = re.compile(rf"^(?:{PATRON_FIN})$")
    _RE_FIN_EN_LLAMADA = re.compile(rf"^(?:{PATRON_FIN_EN_LLAMADA})$")

    def __init__(self, ventana=8.0, fin_inactividad=60.0, activa=True):
        self.ventana = float(ventana)
        self.fin_inactividad = float(fin_inactividad)
        self.activa = bool(activa)
        self.microfono = False                 # lo pone el bucle de voz: sin micrófono no hay modo llamada
        self.al_cambiar = None                 # callable(restante_s o None): avisa a la ventana (indicador «En llamada»)
        self._lock = threading.Lock()
        self._seguimiento_hasta = 0.0
        self._solo_ordenes = False             # ventana abierta tras algo ESCRITO: solo órdenes claras, nada de charla
        self._llamada = False
        self._ultima_voz = time.monotonic()

    def configurar(self, ventana=None, fin_inactividad=None, activa=None):
        with self._lock:
            if ventana is not None:
                self.ventana = float(ventana)
            if fin_inactividad is not None:
                self.fin_inactividad = float(fin_inactividad)
            if activa is not None:
                self.activa = bool(activa)
        return self

    # ------------------------------------------------------------ frases
    @classmethod
    def es_inicio(cls, texto):
        return bool(cls._RE_INICIO.match(_normalizar(texto)))

    def es_fin(self, texto):
        """¿Cuelga? Las órdenes claras siempre; «eso es todo» o «corto», solo si hay llamada."""
        t = _normalizar(texto)
        return bool(self._RE_FIN.match(t) or (self._llamada and self._RE_FIN_EN_LLAMADA.match(t)))

    @classmethod
    def es_fin_explicito(cls, texto):
        return bool(cls._RE_FIN.match(_normalizar(texto)))

    # ------------------------------------------------------------ modo llamada
    def iniciar_llamada(self):
        with self._lock:
            self._llamada, self._ultima_voz = True, time.monotonic()
        self._avisar()

    def terminar_llamada(self):
        with self._lock:
            estaba = self._llamada
            self._llamada, self._seguimiento_hasta, self._solo_ordenes = False, 0.0, False
        self._avisar()
        return estaba

    def en_llamada(self):
        return self._llamada

    def interaccion(self):
        """Hubo una orden de verdad (dicha o escrita): la llamada sigue viva. El ruido no cuenta."""
        with self._lock:
            self._ultima_voz = time.monotonic()
        if self._llamada:
            self._avisar()

    oido = interaccion                         # nombre antiguo

    def restante(self):
        """Segundos hasta que la llamada se cuelgue sola (None si no hay llamada)."""
        with self._lock:
            if not self._llamada:
                return None
            return max(0.0, self.fin_inactividad - (time.monotonic() - self._ultima_voz))

    def debe_caducar(self):
        return self._llamada and time.monotonic() - self._ultima_voz > self.fin_inactividad

    def llamada_caducada(self):
        """True (una sola vez) si la llamada lleva demasiado tiempo sin ninguna orden."""
        with self._lock:
            caducada = self._llamada and time.monotonic() - self._ultima_voz > self.fin_inactividad
            if caducada:
                self._llamada = False
        if caducada:
            self._avisar()
        return caducada

    def _avisar(self):
        if callable(self.al_cambiar):
            try:
                self.al_cambiar(self.restante())
            except Exception as error:
                print(f"[CONVERSACION] {error}")

    # ------------------------------------------------------------ ventana tras hablar
    def abrir_seguimiento(self, segundos=None, solo_ordenes=False):
        """Llamar justo después de que MILLER termina de responder. «segundos»: más tiempo si acaba de preguntar algo.
        solo_ordenes=True (tras algo escrito en el Chat): en esa ventana solo valen órdenes claras."""
        if self.activa:
            with self._lock:
                duracion = max(self.ventana, float(segundos or 0))
                self._seguimiento_hasta = max(self._seguimiento_hasta, time.monotonic() + duracion)
                self._solo_ordenes = bool(solo_ordenes)

    def cerrar_seguimiento(self):
        with self._lock:
            self._seguimiento_hasta = 0.0

    def solo_ordenes(self):
        return self._solo_ordenes and not self._llamada

    def _momento(self, desde):
        """La frase cuenta desde que usted EMPEZÓ a hablar: si empezó dentro de la ventana, vale aunque acabe fuera."""
        ahora = time.monotonic()
        return ahora if desde is None else min(ahora, float(desde))

    def acepta_sin_nombre(self, desde=None):
        with self._lock:
            return self.activa and (self._llamada or self._momento(desde) < self._seguimiento_hasta)

    def en_seguimiento(self, desde=None):
        with self._lock:
            return self.activa and not self._llamada and self._momento(desde) < self._seguimiento_hasta


_ACTUAL = None
_CERROJO = threading.Lock()


def actual():
    """La conversación de MILLER (una sola, compartida por la voz, el Chat y los comandos)."""
    global _ACTUAL
    with _CERROJO:
        if _ACTUAL is None:
            try:
                import configuracion
                _ACTUAL = Conversacion(ventana=getattr(configuracion, "CONVERSACION_VENTANA", 15),
                                       fin_inactividad=getattr(configuracion, "CONVERSACION_FIN_INACTIVIDAD", 60),
                                       activa=getattr(configuracion, "CONVERSACION_ACTIVA", True))
            except Exception:
                _ACTUAL = Conversacion()
        return _ACTUAL
