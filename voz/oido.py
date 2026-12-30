"""MILLER · Oído: baja el ruido de la habitación (ventilador, zumbido, siseo) antes de reconocer.

Aprende cómo suena la habitación cuando nadie habla y lo resta. No decide si lo que suena es una persona: eso descartaba
voces reales. Con la habitación callada no toca nada. Trabaja a 16 kHz, mono; sin numpy, disponible() es False.
"""
import math

try:
    import numpy as np
except Exception:                       # sin numpy se oye el sonido tal cual
    np = None

FRECUENCIA = 16000
VENTANA, SALTO = 512, 256               # 32 ms cada 16 ms


def disponible():
    return np is not None


class FiltroRuido:
    """Filtro de Wiener por bandas. suelo: lo mínimo que deja pasar (0,35 ≈ -9 dB); más bajo limpia más, pero deforma
    la voz y el reconocedor la entiende peor. Por eso limpia con mano suave: vale más una voz algo sucia que una voz
    rota, sobre todo cuando se habla bajito o de lejos."""

    RUIDO_NOTABLE, RUIDO_FUERTE = 60.0, 250.0      # nivel de la habitación: por debajo no se toca nada; por encima, filtro entero

    def __init__(self, suelo=0.35, sobreestima=1.25):
        self.suelo, self.sobreestima = float(suelo), float(sobreestima)
        self.ventana = np.sqrt(np.hanning(VENTANA + 1)[:-1])
        f = np.fft.rfftfreq(VENTANA, 1 / FRECUENCIA)
        self.graves = np.clip((f - 60) / 40, 0.0, 1.0)      # por debajo de 80 Hz no hay voz: golpes, viento, red eléctrica
        self.reiniciar()

    def reiniciar(self):
        """Empieza otra captura. Lo aprendido de la habitación se conserva."""
        self._entrada = np.zeros(VENTANA - SALTO)
        self._cola = np.zeros(VENTANA - SALTO)
        self._pendiente = np.zeros(0)
        self._gan_previa = None
        if not hasattr(self, "ruido"):
            self.ruido, self._suave, self._minimos, self._cuenta = None, None, [], 0
            self.nivel = 0.0

    def _aprender(self, potencia):
        """El ruido es lo que queda en cada banda cuando nadie habla: su mínimo de los últimos ~1,5 s."""
        self._suave = potencia if self._suave is None else 0.8 * self._suave + 0.2 * potencia
        if self._cuenta % 12 == 0:
            self._minimos = self._minimos[-7:] + [self._suave.copy()]
        else:
            np.minimum(self._minimos[-1], self._suave, out=self._minimos[-1])
        self._cuenta += 1
        self.ruido = np.min(self._minimos, axis=0) * 1.5 + 1e-3       # el mínimo se queda corto respecto a la media
        self.nivel = float(np.sqrt(2 * self.ruido[2:].sum() / (VENTANA * VENTANA / 2)))    # en la escala de las muestras

    def procesar(self, muestras):
        """muestras: int16 o float. Devuelve float64 con el mismo ritmo (32 ms de retraso)."""
        x = np.concatenate([self._pendiente, np.asarray(muestras, dtype=np.float64)])
        salidas, n = [], len(x) // SALTO
        for i in range(n):
            nuevo = x[i * SALTO:(i + 1) * SALTO]
            trama = np.concatenate([self._entrada, nuevo])
            self._entrada = nuevo
            espectro = np.fft.rfft(trama * self.ventana)
            potencia = espectro.real ** 2 + espectro.imag ** 2
            self._aprender(potencia)
            ruido = self.ruido * self.sobreestima
            posterior = potencia / ruido
            instantanea = np.maximum(posterior - 1.0, 0.0)
            previa = instantanea if self._gan_previa is None else self._gan_previa
            relacion = 0.9 * previa + 0.1 * instantanea      # suaviza en el tiempo: sin «burbujeo»
            relacion = np.maximum(relacion, 0.5 * instantanea)
            ganancia = np.maximum(relacion / (1.0 + relacion), self.suelo)
            self._gan_previa = ganancia ** 2 * posterior
            # Con la habitación en silencio la voz pasa intacta: filtrar por filtrar empeora el reconocimiento.
            fuerza = min(1.0, max(0.0, (self.nivel - self.RUIDO_NOTABLE) / (self.RUIDO_FUERTE - self.RUIDO_NOTABLE)))
            ganancia = 1.0 - fuerza * (1.0 - ganancia * self.graves)
            y = np.fft.irfft(espectro * ganancia) * self.ventana
            salidas.append(y[:SALTO] + self._cola)
            self._cola = y[SALTO:]
        self._pendiente = x[n * SALTO:]
        return np.concatenate(salidas) if salidas else np.zeros(0)


class Ganancia:
    """Sube la voz baja o lejana hasta un nivel que el reconocedor entienda.

    Vosk acierta mucho menos cuando la voz llega floja: no es que no la oiga, es que la oye deformada. Esto la sube
    hasta un nivel de trabajo y la mantiene ahí, igual que haría una persona acercándose al que habla.
      - Solo se ajusta con VOZ HUMANA (lo dice el detector de voz) que suene por encima del ruido de la habitación:
        ni el silencio, ni el ventilador, ni un golpe mueven la ganancia.
      - Nunca deja el ruido de fondo por encima de RUIDO_TECHO: en una habitación ruidosa sube poco (subir más solo
        convertiría el ruido en «palabras»); en una tranquila puede subir mucho.
      - Sube deprisa (para no perder el principio de la frase) y baja despacio.
      - Nunca satura: si un pico se pasa, lo recorta suave en vez de cortarlo en seco.
    Va DESPUÉS del filtro de ruido: así sube la voz ya limpia y no el ventilador.
    """

    OBJETIVO = 3500.0                  # el nivel al que se quiere dejar la voz (RMS de muestras int16)
    MAXIMA, MINIMA = 20.0, 1.0         # cuánto puede subir como mucho (20 veces = 26 dB) y nunca baja del original
    MARGEN_RUIDO = 1.8                 # sin detector de voz: tiene que sonar esto por encima del ruido para ser voz
    MARGEN_CON_VOZ = 1.15              # si el detector confirma que es voz, basta con que asome sobre el ruido
    VOZ_MINIMA = 25.0                  # por debajo no hay nada que subir (micrófono mudo o habitación en calma)
    SEGUIR_ARRIBA, SEGUIR_ABAJO = 0.5, 0.02    # el nivel seguido sube deprisa y baja muy despacio
    SUBIDA, BAJADA = 0.35, 0.05        # qué parte del camino recorre la ganancia en cada bloque
    TECHO = 29000.0                    # deja margen antes del máximo (32767)
    RUIDO_TECHO = 350.0                # el ruido de fondo, ya subido, no pasa de esto (si no, el reconocedor «oye» palabras)

    def __init__(self, objetivo=None, maxima=None):
        self.objetivo = float(objetivo if objetivo is not None else self.OBJETIVO)
        self.maxima = float(maxima if maxima is not None else self.MAXIMA)
        self.ganancia = 1.0
        self.nivel_voz = 0.0            # el nivel que sigue de la voz (antes de subirla)
        self.reiniciar()

    def reiniciar(self):
        """Otra captura. La ganancia aprendida se conserva: la distancia al micrófono no suele cambiar."""
        self._picos = 0

    def maxima_por_ruido(self, ruido):
        """Lo más que se puede subir sin que el ruido de la habitación pase de RUIDO_TECHO."""
        return max(self.MINIMA, min(self.maxima, self.RUIDO_TECHO / max(1.0, float(ruido))))

    def aplicar(self, muestras, ruido=0.0, es_voz=None):
        """muestras: int16 o float. ruido: nivel de la habitación. es_voz: lo que dice el detector de voz de este trozo
        (None = no hay detector: decide solo el nivel). Devuelve float64 amplificado.

        Mide la voz con un seguidor que sube deprisa y baja muy despacio: así la ganancia la pone lo MÁS FUERTE que
        se dijo hace poco, no los huecos entre sílabas (si no, subiría de más en cada pausa y la voz «bombearía»)."""
        x = np.asarray(muestras, dtype=np.float64)
        if x.size == 0:
            return x
        nivel = float(np.sqrt(np.mean(x * x)))
        tope = self.maxima_por_ruido(ruido)
        margen = self.MARGEN_CON_VOZ if es_voz else self.MARGEN_RUIDO
        if es_voz is not False and nivel > max(self.VOZ_MINIMA, float(ruido) * margen):   # voz: se sigue su nivel
            paso = self.SEGUIR_ARRIBA if nivel > self.nivel_voz else self.SEGUIR_ABAJO
            self.nivel_voz += paso * (nivel - self.nivel_voz)
            deseada = max(self.MINIMA, min(tope, self.objetivo / max(1.0, self.nivel_voz)))
            paso = self.SUBIDA if deseada > self.ganancia else self.BAJADA
            self.ganancia += paso * (deseada - self.ganancia)
        if self.ganancia > tope:                    # la habitación se volvió más ruidosa: se baja enseguida
            self.ganancia += 0.5 * (tope - self.ganancia)
        y = x * self.ganancia
        pico = float(np.max(np.abs(y))) if y.size else 0.0
        if pico > self.TECHO:                       # recorte suave: baja todo el bloque en vez de cortar los picos
            y *= self.TECHO / pico
            self._picos += 1
            if self._picos % 50 == 1:
                self.ganancia = max(self.MINIMA, self.ganancia * 0.85)
        return y

    def decibelios(self):
        """Cuánto está subiendo ahora mismo, en dB (0 = tal cual)."""
        return round(20 * math.log10(max(1e-6, self.ganancia)), 1)
