"""MILLER · Cadencia: que un mismo gesto no se repita en cadena al pulsar muchas veces seguidas.

Cada clave tiene su propia espera. permitir() devuelve True la primera vez y False mientras la espera no ha pasado.
Es seguro entre hilos: la ventana y los hilos de trabajo pueden consultarlo a la vez.
"""
import threading
import time


class Cadencia:
    def __init__(self):
        self._hasta = {}                  # clave -> instante (monotonic) hasta el que está cerrada
        self._candado = threading.Lock()

    def permitir(self, clave, espera_s):
        """True si la clave puede actuar ahora; en ese caso la cierra durante espera_s segundos."""
        ahora = time.monotonic()
        with self._candado:
            if ahora < self._hasta.get(clave, 0.0):
                return False
            self._hasta[clave] = ahora + max(0.0, float(espera_s))
            return True

    def reiniciar(self, clave=None):
        """Abre de nuevo una clave, o todas si no se indica ninguna."""
        with self._candado:
            if clave is None:
                self._hasta.clear()
            else:
                self._hasta.pop(clave, None)
