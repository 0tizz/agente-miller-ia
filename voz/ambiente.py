"""MILLER · Ambiente sonoro: ¿suena música alta? Y lo oído, ¿es usted hablando o la música de un altavoz?

Dos señales separan la voz de la música, sin ningún modelo:
  · RITMO: la voz va a golpes de sílaba, con huecos entre palabras; la música es un sonido seguido, casi sin huecos.
    Se mide cada bloque en tramos de 20 ms y se cuenta qué parte cae muy por debajo de lo más alto («huecos»).
  · CERCANÍA: usted habla cerca del micrófono; un altavoz lejano llega a un nivel parecido todo el rato. Lo que se
    oye mientras suena música tiene que subir claramente por ENCIMA del fondo musical para ser su voz.

Con música (la detecta aquí o el reproductor de MILLER está sonando y el fondo es alto), el oído se vuelve exigente:
lo que no sobresale del fondo se descarta, y una orden mal oída ya no se «rescata» por parecerse a una orden.
Sin música no cambia nada. Solo mira volúmenes: no guarda sonido ni lo que se dice.
"""
import collections
import time

try:
    import numpy as np
except Exception:                          # sin numpy, solo el nivel por bloque
    np = None

TRAMO_MS = 20
VENTANA_S = 5.0                 # cuánto se mira para decidir si hay música
NIVEL_MINIMO = 350              # por debajo (RMS en int16) no hay «música alta» de la que preocuparse
HUECO = 0.30                    # un tramo por debajo del 30 % de lo alto cuenta como hueco
HUECOS_MUSICA = 0.12            # menos huecos que esto en la ventana: suena a música seguida
HUECOS_MUSICA_PROPIA = 0.22     # si el reproductor de MILLER está sonando, se le cree antes
MARGEN = 1.8                    # su voz debe llegar 1,8 veces (≈ +5 dB) por encima del fondo musical
HUECO_FRASE = 0.45              # en la frase, un tramo por debajo del 45 % de su pico cuenta como hueco de sílaba
HUECOS_FRASE_MINIMOS = 0.08     # la voz tiene al menos este tanto de huecos; un estribillo fuerte, casi ninguno
MANTENER_S = 4.0                # la música se da por presente un rato aunque baje un momento


def _percentil(valores, p):
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    return float(ordenados[min(len(ordenados) - 1, int(p * len(ordenados)))])


def niveles_de_tramos(datos, frecuencia, tramo_ms=TRAMO_MS):
    """RMS de cada tramo de 20 ms de un bloque PCM16 mono. Sin numpy, el del bloque entero."""
    if not datos:
        return []
    if np is None:
        return []
    muestras = np.frombuffer(datos[:len(datos) // 2 * 2], dtype=np.int16).astype(np.float32)
    paso = max(1, int(frecuencia * tramo_ms / 1000))
    n = len(muestras) // paso
    if n == 0:
        return [float(np.sqrt(np.mean(muestras ** 2)))] if len(muestras) else []
    tramos = muestras[:n * paso].reshape(n, paso)
    return [float(x) for x in np.sqrt(np.mean(tramos ** 2, axis=1))]


def nivel_rms(datos):
    """El RMS de un bloque PCM16 (con numpy, mucho más rápido que sumar muestra a muestra en Python)."""
    if not datos:
        return 0
    if np is not None:
        muestras = np.frombuffer(datos[:len(datos) // 2 * 2], dtype=np.int16).astype(np.float32)
        return int(np.sqrt(np.mean(muestras ** 2))) if len(muestras) else 0
    return None                                  # quien llama usa su cálculo de siempre


class Ambiente:
    """Se alimenta con cada bloque del micrófono. reloj: para las pruebas. musica_propia: callable → bool
    (el reproductor de MILLER está sonando)."""
    HISTORIA_S = 12.0

    def __init__(self, reloj=time.monotonic, musica_propia=None, margen=MARGEN):
        self.reloj = reloj
        self.musica_propia = musica_propia
        self.margen = float(margen)
        self._tramos = collections.deque()       # (momento, nivel) de los tramos de 20 ms de la ventana
        self._bloques = collections.deque()      # (momento, nivel) de los bloques de 100 ms de los últimos 12 s
        self._historia = collections.deque()     # (momento, nivel) de los tramos de 20 ms de los últimos 12 s
        self._musica_hasta = 0.0
        self._inicio_frase = None
        self.ultimo_motivo = ""

    # ------------------------------------------------------------ alimentar
    def alimentar(self, nivel_bloque, tramos=None):
        """nivel_bloque: RMS del bloque; tramos: RMS de sus tramos de 20 ms (si hay numpy)."""
        ahora = self.reloj()
        for nivel in (tramos or [nivel_bloque]):
            self._tramos.append((ahora, float(nivel)))
            self._historia.append((ahora, float(nivel)))
        while self._historia and ahora - self._historia[0][0] > self.HISTORIA_S:
            self._historia.popleft()
        while self._tramos and ahora - self._tramos[0][0] > VENTANA_S:
            self._tramos.popleft()
        self._bloques.append((ahora, float(nivel_bloque)))
        while self._bloques and ahora - self._bloques[0][0] > self.HISTORIA_S:
            self._bloques.popleft()
        if self._parece_musica():
            self._musica_hasta = ahora + MANTENER_S

    def empieza_frase(self, momento=None):
        """El detector de voz oyó que empieza algo (solo la primera vez cuenta, hasta terminar_frase)."""
        if self._inicio_frase is None:
            self._inicio_frase = self.reloj() if momento is None else momento

    def _niveles(self):
        return [n for _t, n in self._tramos]

    def _propia(self):
        try:
            return bool(self.musica_propia and self.musica_propia())
        except Exception:
            return False

    def huecos(self):
        """Qué parte de la ventana son huecos (tramos muy por debajo de lo alto). Voz: muchos. Música: casi ninguno."""
        niveles = self._niveles()
        if len(niveles) < 25:
            return 1.0
        alto = _percentil(niveles, 0.90)
        if alto <= 0:
            return 1.0
        return sum(1 for n in niveles if n < HUECO * alto) / len(niveles)

    def fondo(self):
        """El nivel típico de lo que suena (la mediana de la ventana)."""
        return _percentil(self._niveles(), 0.5)

    def _parece_musica(self):
        niveles = self._niveles()
        if len(niveles) < 25 or self.fondo() < NIVEL_MINIMO:
            return False
        limite = HUECOS_MUSICA_PROPIA if self._propia() else HUECOS_MUSICA
        return self.huecos() < limite

    def hay_musica(self):
        """¿Suena música alta ahora (o hace un momento)?"""
        return self.reloj() <= self._musica_hasta

    # ------------------------------------------------------------ juzgar una frase
    def terminar_frase(self):
        """Lo oído acabó de reconocerse: (vale, motivo). Sin música, siempre vale.
        La frase son los bloques desde que empezó (o los 2 últimos segundos); el fondo, la mediana de lo que sonaba
        ANTES de la frase. Su voz cerca del micrófono sobresale del fondo; la música del altavoz, no."""
        ahora, inicio = self.reloj(), self._inicio_frase
        self._inicio_frase = None
        if not self.hay_musica():
            self.ultimo_motivo = ""
            return True, ""
        desde = inicio if inicio is not None and ahora - inicio <= 8.0 else ahora - 2.0
        frase = [n for t, n in self._bloques if t >= desde]
        antes = [n for t, n in self._bloques if t < desde]
        if not frase:
            frase = [n for _t, n in list(self._bloques)[-20:]]
        if len(antes) < 10:
            antes = [n for _t, n in self._bloques]           # poco antes: el fondo es lo que suena en general
        fondo = max(_percentil(antes, 0.5), 1.0)
        pico = _percentil(frase[-40:], 0.75)                  # lo fuerte de la frase (sus últimos 4 s)
        if pico < self.margen * fondo:
            self.ultimo_motivo = f"suena como la música de fondo (frase {pico:.0f} / fondo {fondo:.0f})"
            return False, self.ultimo_motivo
        tramos = [n for t, n in self._historia if t >= desde][-200:]
        if len(tramos) >= 15:                                 # ¿tiene el ritmo de la voz (huecos entre sílabas)?
            alto = _percentil(tramos, 0.90)
            huecos = sum(1 for n in tramos if n < HUECO_FRASE * alto) / len(tramos)
            if huecos < HUECOS_FRASE_MINIMOS:
                self.ultimo_motivo = f"sonido seguido, sin el ritmo de la voz (huecos {huecos:.2f})"
                return False, self.ultimo_motivo
        self.ultimo_motivo = ""
        return True, ""

    def descartar_frase(self):
        self._inicio_frase = None
