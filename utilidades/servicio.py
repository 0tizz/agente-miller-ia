"""MILLER · Servicio: una tarea que se repite en su propio hilo. La única copia de arrancar, repetir y parar.

Lo usan las emociones, las necesidades, la iniciativa y las alarmas. La clase que hereda define _vuelta(); si una vuelta
falla, se anota y la siguiente sigue. parar() espera al hilo y guarda.
"""
import threading


class Servicio:
    NOMBRE = "Servicio"                  # nombre del hilo y de los avisos
    INTERVALO = 1.0
    ESPERA_INICIAL = None                # s antes de la primera vuelta (None = un intervalo)
    _hilo = None

    def _preparar_servicio(self):
        self._stop = threading.Event()
        self._hilo = None

    def _arrancar_servicio(self, intervalo=None):
        if self._hilo is not None and self._hilo.is_alive():
            return True
        if intervalo is not None:
            self._cada = float(intervalo)
        self._stop.clear()
        self._hilo = threading.Thread(target=self._repetir, daemon=True, name=f"MILLER-{self.NOMBRE}")
        self._hilo.start()
        return True

    def _parar_servicio(self, espera=3.0):
        self._stop.set()
        hilo, self._hilo = self._hilo, None
        if hilo is not None and hilo.is_alive() and hilo is not threading.current_thread():
            hilo.join(timeout=espera)

    def _repetir(self):
        cada = getattr(self, "_cada", self.INTERVALO)
        espera = cada if self.ESPERA_INICIAL is None else self.ESPERA_INICIAL
        while not self._stop.wait(espera):
            espera = cada
            try:
                self._vuelta()
            except Exception as error:
                print(f"[{self.NOMBRE.upper()}] {error}")

    def _vuelta(self):
        raise NotImplementedError
