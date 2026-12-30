"""MILLER · Los juegos dentro del cerebro: la partida de adivinanzas y su turno de palabra.

La partida se atiende ANTES que el contexto de las órdenes: mientras espera su respuesta, «otra vez» o «otra» hablan
de la adivinanza, no de la orden anterior. Si en vez de contestar da una orden clara, el juego se deja y la orden se hace.
"""
import re
import time

import configuracion
from cerebro import respuestas
from cerebro.adivinanzas import JuegoAdivinanzas, es_rendirse, pide_otra

# Lo que puede ser un intento de respuesta: frases cortas que no son una orden que MILLER entienda.
_PUEDE_SER_INTENTO = {"DESCONOCIDA", "SALUDO"}
_MAX_PALABRAS_INTENTO = 6
_RE_PIDE_ADIVINANZA = re.compile(r"\b(adivinanzas?|acertijos?|adivina adivinador|juguemos a adivinar|"
                                 r"(?:jugar|juguemos|juega|juegas)(?: a)?(?: las)? adivinanzas?)\b")


def pide_adivinanza(texto):
    return bool(_RE_PIDE_ADIVINANZA.search(str(texto or "")))


class JuegosCerebro:
    """Mixin del Cerebro. Usa self.detectar_intencion, self.agregar_contexto, self.ser y self.guardar_respuesta."""
    _otra_adivinanza_hasta = 0.0

    @staticmethod
    def _espera_juego():
        return float(getattr(configuracion, "ADIVINANZA_ESPERA_S", getattr(configuracion, "RESPUESTA_ESPERA_S", 15)))

    def _juego(self):
        return self.__dict__.setdefault("_juego_adivinanzas", JuegoAdivinanzas(espera_s=self._espera_juego()))

    # ------------------------------------------------------------ lo que consulta el exterior
    def adivinanza_activa(self):
        """¿Espera la respuesta a una adivinanza (o a su «¿Otra?»)?"""
        return self._juego().activo() or time.monotonic() < self._otra_adivinanza_hasta

    def adivinanza_vencida(self):
        """¿Se acabó el tiempo de contestar? El bucle de voz lo usa para despertar y preguntar si se rinde."""
        return self._juego().vencida()

    def adivinanza_por_silencio(self):
        """Lo que dice MILLER si usted no contesta a tiempo («¿Se rinde?» o, a la segunda, la respuesta), o None."""
        texto = self._juego().por_silencio()
        if texto:
            self.agregar_contexto("miller", texto)
            self.guardar_respuesta(texto)
        return texto

    # ------------------------------------------------------------ jugar
    def empezar_adivinanza(self):
        self._otra_adivinanza_hasta = 0.0
        self.ultima_intencion = "ADIVINANZA"
        humor = getattr(getattr(self, "ser", None), "humor", None)
        if humor is not None:
            humor.silencio()                     # una adivinanza no espera risa: espera respuesta
        return self._juego().nueva()

    def _parece_intento(self, texto):
        """Una frase corta que no es una orden ni algo que solo se entiende por lo que se venía hablando
        («háblame más de eso», «más»): eso es un intento de respuesta."""
        if len(texto.split()) > _MAX_PALABRAS_INTENTO:
            return False
        try:
            if self.detectar_intencion(texto) not in _PUEDE_SER_INTENTO:
                return False
            for resolutor in ("_contexto_ordenes", "_hilo", "_conexion"):
                metodo = getattr(self, resolutor, None)
                if callable(metodo) and metodo().resolver(texto):
                    return False
        except Exception:
            return True
        return True

    def _atender_adivinanza(self, normalizado):
        """La respuesta del juego a lo que dijo, o None si la frase no es para el juego (se procesa como siempre)."""
        juego = self._juego()
        t = re.sub(r"^miller\s+", "", str(normalizado or "")).strip()
        if not t:
            return None
        if not juego.activo():
            if time.monotonic() >= self._otra_adivinanza_hasta:
                return None
            r = respuestas.entender(t)
            if es_rendirse(t) or juego.juzgar_repetido(t):
                self.ultima_intencion = "ADIVINANZA"         # «me rindo» otra vez: no repite la respuesta
                return juego.ya_dicha()
            if re.search(r"\b(oportunidad|otro intento|intentarlo otra vez)\b", t):
                self.ultima_intencion = "ADIVINANZA"         # esa ya terminó: no se reabre
                return "Esa ya terminó, señor: no le quedan oportunidades. ¿Le cuento otra?"
            self._otra_adivinanza_hasta = 0.0            # «¿Otra?» → «sí» / «otra» / «no»
            if (r.clase == "si" and not r.resto) or (pide_otra(t) and len(t.split()) <= 4):
                return self.empezar_adivinanza()
            if r.clase == "no" and not r.resto:
                self.ultima_intencion = "ADIVINANZA"
                return "De acuerdo, señor. Cuando quiera otra, me dice."
            return None
        juicio = juego.juzgar(t)
        if juicio is None:
            if not self._parece_intento(t):
                juego.abandonar()                        # dio una orden: se deja el juego y se hace la orden
                return None
            juicio = juego.intento(t)
        if juicio.tipo in ("acierto", "revelar"):
            self._otra_adivinanza_hasta = time.monotonic() + self._espera_juego()
        self.ultima_intencion = "ADIVINANZA"
        if juicio.tipo == "acierto":
            emociones = getattr(getattr(self, "ser", None), "emociones", None)
            sentir = getattr(emociones, "sentir", None)
            if callable(sentir):
                try:
                    sentir("alegria", 0.15, "usted acertó mi adivinanza")
                except Exception:
                    pass
        return juicio.texto
