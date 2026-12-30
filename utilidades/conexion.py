"""MILLER · ¿Hay internet? Un vigilante en segundo plano para el punto de la barra de arriba (junto al robot).

Cada pocos segundos intenta abrir una conexión TCP corta (no envía nada) con varios servidores públicos conocidos, por su
IP (así no depende del DNS), y mide cuánto tarda. Con lo de las últimas vueltas decide:
  - «conectado» (verde): responden y rápido;
  - «inestable» (amarillo): a veces fallan, tardan mucho o la espera sube y baja mucho;
  - «sin conexion» (rojo): no responde ninguno dos vueltas seguidas;
  - «comprobando» (gris): aún no hay medida.
No guarda nada en disco ni manda datos: solo mira si se puede llegar.
"""
import socket
import statistics
import threading
import time

SERVIDORES = (("1.1.1.1", 443), ("8.8.8.8", 443), ("9.9.9.9", 443))
ESPERA_S = 2.5                  # cuánto se espera a cada servidor
CADA_S, CADA_MAL_S = 15.0, 5.0  # cada cuánto se mira: tranquilo si va bien; más seguido si falla, para notar que volvió
VUELTAS = 6                     # las últimas vueltas que cuentan (un minuto y medio, más o menos)
LENTO_MS, VAIVEN_MS, FALLOS_INESTABLE = 600, 400, 0.2

CONECTADO, INESTABLE, SIN_CONEXION, COMPROBANDO = "conectado", "inestable", "sin conexion", "comprobando"


def probar(servidor, espera=ESPERA_S):
    """Milisegundos que tarda en abrirse la conexión, o None si no se pudo."""
    inicio = time.perf_counter()
    try:
        with socket.create_connection(servidor, timeout=espera):
            return (time.perf_counter() - inicio) * 1000.0
    except OSError:
        return None


def clasificar(vueltas):
    """vueltas: lista (la más nueva al final) de listas de resultados (ms o None), una por servidor."""
    if not vueltas:
        return COMPROBANDO
    ultima = vueltas[-1]
    if not any(r is not None for r in ultima):
        anterior = vueltas[-2] if len(vueltas) >= 2 else None
        if anterior is not None and not any(r is not None for r in anterior):
            return SIN_CONEXION
        return INESTABLE if len(vueltas) >= 2 else SIN_CONEXION
    # Fallos sueltos (unos responden y otros no) son inestabilidad; un corte entero ya lo mira la regla de las 3 últimas.
    intentos = [r for v in vueltas if any(x is not None for x in v) for r in v]
    fallos = sum(1 for r in intentos if r is None) / len(intentos)
    mejores = [min(r for r in v if r is not None) for v in vueltas if any(r is not None for r in v)]
    mediana = statistics.median(mejores)
    vaiven = max(mejores) - min(mejores) if len(mejores) >= 3 else 0.0
    if fallos > FALLOS_INESTABLE or mediana > LENTO_MS or vaiven > VAIVEN_MS \
            or any(not any(r is not None for r in v) for v in vueltas[-3:]):
        return INESTABLE
    return CONECTADO


class Vigilante:
    def __init__(self, servidores=SERVIDORES, sonda=probar):
        self.servidores, self.sonda = tuple(servidores), sonda
        self._vueltas, self._lock = [], threading.Lock()
        self._parar = threading.Event()
        self._hilo = None
        self.latencia = None

    def iniciar(self):
        if self._hilo is None or not self._hilo.is_alive():
            self._parar.clear()
            self._hilo = threading.Thread(target=self._bucle, daemon=True, name="MILLER-Internet")
            self._hilo.start()
        return self

    def detener(self):
        self._parar.set()

    def vuelta(self):
        """Una medida ahora (prueba los servidores a la vez)."""
        resultados = [None] * len(self.servidores)

        def medir(i, servidor):
            resultados[i] = self.sonda(servidor)
        hilos = [threading.Thread(target=medir, args=(i, s), daemon=True) for i, s in enumerate(self.servidores)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join(ESPERA_S + 1.0)
        with self._lock:
            self._vueltas = (self._vueltas + [resultados])[-VUELTAS:]
            buenos = [r for r in resultados if r is not None]
            self.latencia = round(min(buenos)) if buenos else None
        return self.estado()

    def estado(self):
        with self._lock:
            return clasificar(list(self._vueltas))

    def describir(self):
        e = self.estado()
        if e == CONECTADO:
            return f"Internet: conectado ({self.latencia} ms)."
        if e == INESTABLE:
            return "Internet: inestable" + (f" (ahora {self.latencia} ms)." if self.latencia is not None else ".")
        if e == SIN_CONEXION:
            return "Internet: sin conexión."
        return "Internet: comprobando…"

    def _bucle(self):
        while not self._parar.is_set():
            estado = self.vuelta()
            if self._parar.wait(CADA_S if estado == CONECTADO else CADA_MAL_S):
                return


_vigilante = None
_cerrojo = threading.Lock()


def vigilante():
    """El vigilante de siempre (uno para todo MILLER), ya en marcha."""
    global _vigilante
    with _cerrojo:
        if _vigilante is None:
            _vigilante = Vigilante().iniciar()
        return _vigilante
