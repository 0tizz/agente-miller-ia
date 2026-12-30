"""MILLER · Gestor de descargas de música: hasta TRES canciones a la vez, por URL o por nombre.

Lo usa la vista DESCARGAR MÚSICA, que vive en la zona de ENTORNO (interfaz/musica.py). Cada espacio tiene su
propio descargador, así que tres descargas corren de verdad al mismo tiempo. Si los tres están ocupados, la siguiente
espera en cola.

Si se corta internet NO es un fallo: el espacio pasa a «esperando_red», MILLER mira cada pocos segundos si volvió la
conexión y, al volver, sigue la descarga donde iba (yt-dlp continúa el archivo a medias). Solo si internet no vuelve en
DESCARGA_ESPERA_RED_S (10 minutos) se da por fallida. CANCELAR deja el espacio LIBRE y limpio al momento.

Un fallo se queda en su espacio, a la vista, hasta que el usuario pulse OK (limpiar) o REINTENTAR. Cada canción puede
reintentarse UNA sola vez: si el reintento también falla, solo queda OK. Mientras un espacio tiene un fallo, no recibe
canciones nuevas ni de la cola.

Nada de aquí toca la interfaz: la vista lee el estado con estado() unas veces por segundo. Así no hay llamadas a
Tk desde los hilos de descarga. Lo que pasa en una descarga (empieza, termina, falla) se escribe en la TERMINAL
mediante «informar», que ya es seguro desde cualquier hilo.
"""
import threading
import time
from collections import deque

import configuracion
from utilidades import cuota
from utilidades import conexion
from utilidades.descargar_musica import DescargadorMusica

ESPACIOS = 3                       # descargas simultáneas
MAX_ESPERA = 20                    # canciones que pueden esperar en cola
MAX_REINTENTOS = 1                 # cuántas veces se reintenta una canción que ha fallado
MB = 1024 * 1024
LIBRES = ("libre", "terminada", "cancelada")   # estados en los que un espacio puede recibir otra canción
# Antes de ocupar un espacio se mira qué tiene cada uno. Primero uno VACÍO; si no hay, uno cancelado; y solo si
# tampoco, uno cuya canción ya se descargó bien (la canción ya está en la biblioteca). Nunca uno que está
# descargando ni uno con un error esperando su OK o REINTENTAR: esos se respetan y la canción espera en cola.
PREFERENCIA = {"libre": 0, "cancelada": 1, "terminada": 2}
EN_CURSO = ("descargando", "esperando_red")      # una descarga viva: no se le quita el espacio
SONDEO_RED_S = 5.0                               # cada cuánto se mira si volvió internet


def hay_internet():
    """¿Responde alguno de los servidores públicos? (Una conexión TCP corta, sin enviar nada.)"""
    return any(conexion.probar(servidor, espera=2.0) is not None for servidor in conexion.SERVIDORES)


class Espacio:
    """Un espacio de descarga: su descargador y lo que está haciendo ahora."""

    def __init__(self, numero):
        self.numero = numero
        self.descargador = DescargadorMusica()
        self.estado = "libre"
        self.consulta = ""
        self.porcentaje = 0.0
        self.mensaje = "Libre"
        self.titulo = ""
        self.reintentos = 0                      # reintentos de la canción actual (como mucho MAX_REINTENTOS)
        self.hilo = None
        self.parar = threading.Event()           # CANCELAR mientras espera a que vuelva internet
        self.turno = 0                           # sube en cada lanzamiento: un hilo viejo (cancelado) ya no toca el espacio

    def foto(self):
        puede_reintentar = self.estado == "fallida" and self.reintentos < MAX_REINTENTOS
        return {"numero": self.numero, "estado": self.estado, "consulta": self.consulta,
                "porcentaje": self.porcentaje, "mensaje": self.mensaje, "titulo": self.titulo,
                "reintentos": self.reintentos, "puede_reintentar": puede_reintentar}


class GestorDescargas:
    def __init__(self, informar=None, evento=None, hay_red=None, espera_red_s=None, sondeo_s=SONDEO_RED_S):
        self._hay_red = hay_red or hay_internet
        self._espera_red_s = float(espera_red_s if espera_red_s is not None
                                   else getattr(configuracion, "DESCARGA_ESPERA_RED_S", 600))
        self._sondeo_s = float(sondeo_s)
        self._informar = informar                # texto para la TERMINAL (seguro desde cualquier hilo)
        self._evento_fn = evento                 # avisa a las emociones de MILLER (descarga ok, fallo, disco lleno)
        self._bloqueo = threading.RLock()
        self.espacios = [Espacio(n) for n in range(1, ESPACIOS + 1)]
        self._espera = deque()
        self.version = 0                         # sube con cada cambio: la vista repinta solo si cambió
        self._al_terminar = []                   # fn(consulta, resultado): p. ej. refrescar la biblioteca

    def suscribir(self, fn):
        """fn(consulta, resultado) al acabar cada descarga (bien o mal), desde el hilo de la descarga."""
        with self._bloqueo:
            if fn not in self._al_terminar:
                self._al_terminar.append(fn)

    @staticmethod
    def preparar():
        """Mide el disco en otro hilo al abrir la vista: así DESCARGAR responde al instante."""
        def medir():
            try:
                cuota.uso()
            except Exception as error:
                print(f"[DESCARGAS] No pude medir el disco: {error}")
        threading.Thread(target=medir, daemon=True, name="MILLER-Disco").start()

    # ------------------------------------------------------------ órdenes
    def enviar(self, consulta):
        """(ok, mensaje). Con ok, la vista vacía su campo: la canción ya está en un espacio o en cola."""
        consulta = (consulta or "").strip()
        if not consulta:
            return False, "Escriba una URL o el nombre de una canción, señor."
        ok_cuota, aviso = cuota.puede_crecer("archivos", configuracion.CUOTA_DESCARGA_ESTIMADA_MB * MB)
        if not ok_cuota:
            self._evento("cuota_llena")
            return False, aviso
        with self._bloqueo:
            libre = self._espacio_libre()
            if libre is not None:
                self._arrancar(libre, consulta)
                return True, f"Descargando en el espacio {libre.numero}."
            if len(self._espera) >= MAX_ESPERA:
                return False, "Hay demasiadas canciones en cola. Espere a que termine alguna, señor."
            self._espera.append(consulta)
            self.version += 1
            return True, f"Los tres espacios están ocupados. Queda en cola: posición {len(self._espera)}."

    def cancelar(self, numero):
        with self._bloqueo:
            espacio = self._espacio(numero)
            if espacio is None or espacio.estado not in EN_CURSO:
                return "Ese espacio no está descargando, señor."
            espacio.parar.set()                      # si espera a internet, deja de esperar ya
            descargador, consulta = espacio.descargador, espacio.consulta
            self._liberar(espacio)                   # el espacio queda libre y limpio al momento
        descargador.cancelar()
        if self._informar:
            self._informar(f"Descarga cancelada: {consulta}, señor.")
        with self._bloqueo:
            self._avanzar_cola()                     # la siguiente de la cola puede usar el espacio
        return "Descarga cancelada, señor."

    def reintentar(self, numero):
        """(ok, mensaje). Solo para un fallo, y solo una vez por canción."""
        with self._bloqueo:
            espacio = self._espacio(numero)
            if espacio is None or espacio.estado != "fallida":
                return False, "Ese espacio no tiene un fallo que reintentar, señor."
            if espacio.reintentos >= MAX_REINTENTOS:
                return False, "Ya se reintentó una vez. Pulse OK para limpiar el espacio, señor."
        ok_cuota, aviso = cuota.puede_crecer("archivos", configuracion.CUOTA_DESCARGA_ESTIMADA_MB * MB)
        if not ok_cuota:
            self._evento("cuota_llena")
            return False, aviso
        with self._bloqueo:
            if espacio.estado != "fallida":          # cambió mientras se miraba la cuota
                return False, "Ese espacio ya no tiene un fallo, señor."
            consulta = espacio.consulta
            self._arrancar(espacio, consulta, reintentos=espacio.reintentos + 1)
            if self._informar:
                self._informar(f"Reintentando «{consulta}», señor.")
            return True, f"Reintentando «{consulta}»."

    def limpiar(self, numero):
        """(ok, mensaje). El OK de una descarga terminada o fallida: el espacio vuelve a estar libre y la cola pasa a él.
        Una descarga en marcha no se limpia: primero hay que cancelarla."""
        with self._bloqueo:
            espacio = self._espacio(numero)
            if espacio is None or espacio.estado not in ("fallida", "terminada"):
                return False, "Ese espacio no tiene nada que limpiar, señor."
            self._liberar(espacio)
            self._avanzar_cola()
            return True, "Espacio limpio, señor."

    def _liberar(self, espacio):
        """El espacio vuelve a estar vacío. Hay que llamarlo con el cerrojo tomado."""
        espacio.estado, espacio.consulta, espacio.titulo = "libre", "", ""
        espacio.porcentaje, espacio.mensaje, espacio.reintentos = 0.0, "Libre", 0
        self.version += 1

    def estado(self):
        """Foto para la vista: los tres espacios y lo que espera."""
        with self._bloqueo:
            return {"version": self.version, "espacios": [e.foto() for e in self.espacios],
                    "espera": list(self._espera)}

    def en_marcha(self):
        """True mientras hay una descarga bajando o canciones en cola (un fallo esperando OK no cuenta)."""
        with self._bloqueo:
            return any(e.estado in EN_CURSO for e in self.espacios) or bool(self._espera)

    # ------------------------------------------------------------ trabajo interno
    def _espacio(self, numero):
        return next((e for e in self.espacios if e.numero == numero), None)

    def _arrancar(self, espacio, consulta, reintentos=0):
        """Lanza la descarga en su propio hilo. Hay que llamarlo con el cerrojo tomado."""
        espacio.estado, espacio.consulta, espacio.reintentos = "descargando", consulta, reintentos
        espacio.porcentaje, espacio.titulo = 0.0, ""
        espacio.mensaje = "Conectando…"
        espacio.parar = threading.Event()        # nuevo: el del lanzamiento cancelado sigue marcado para su hilo
        espacio.turno += 1
        if getattr(espacio.descargador, "_descarga_activa", False):
            espacio.descargador = DescargadorMusica()   # el anterior aún se está cerrando tras cancelar
        self.version += 1
        hilo = threading.Thread(target=self._trabajo, args=(espacio, consulta, espacio.turno),
                                name=f"MILLER-Descarga-{espacio.numero}", daemon=True)
        espacio.hilo = hilo
        hilo.start()

    def _avanzar_cola(self):
        """Cada espacio libre recibe la siguiente canción de la cola. Hay que llamarlo con el cerrojo tomado."""
        while self._espera:
            espacio = self._espacio_libre()
            if espacio is None:
                break
            self._arrancar(espacio, self._espera.popleft())

    def _espacio_libre(self):
        """El espacio que puede recibir una canción, según PREFERENCIA (vacío antes que terminado). None si todos
        descargan o tienen un error pendiente. Hay que llamarlo con el cerrojo tomado."""
        candidatos = [e for e in self.espacios if e.estado in PREFERENCIA]
        return min(candidatos, key=lambda e: (PREFERENCIA[e.estado], e.numero), default=None)

    def _trabajo(self, espacio, consulta, turno=None):
        """Descarga; si se corta internet, espera a que vuelva y sigue donde iba (sin anunciarlo como fallo)."""
        turno = espacio.turno if turno is None else turno
        descargador, parar = espacio.descargador, espacio.parar
        esperando_desde = None
        while True:
            try:
                resultado = descargador.descargar(consulta, lambda p: self._progreso(espacio, p, turno))
            except Exception as error:                   # una descarga rota no debe parar a las demás
                resultado = {"exito": False, "mensaje": f"Error inesperado: {error}", "titulo": "", "codigo_error": "ERROR"}
            if parar.is_set():
                resultado = {"exito": False, "mensaje": "Descarga cancelada.", "titulo": "", "codigo_error": "CANCELADA"}
                break
            if resultado.get("codigo_error") != "SIN_RED":
                break
            if esperando_desde is None:
                esperando_desde = time.monotonic()
                if self._informar:
                    self._informar(f"Se cortó internet, señor. La descarga de «{consulta}» sigue en cuanto vuelva.")
            if not self._esperar_red(espacio, esperando_desde, parar, turno):
                if parar.is_set():
                    resultado = {"exito": False, "mensaje": "Descarga cancelada.", "titulo": "", "codigo_error": "CANCELADA"}
                else:
                    minutos = round(self._espera_red_s / 60)
                    resultado = {"exito": False, "titulo": resultado.get("titulo", ""), "codigo_error": "SIN_RED",
                                 "mensaje": f"No volvió internet en {minutos} minutos. Pulse REINTENTAR cuando haya conexión."}
                break
            with self._bloqueo:
                if espacio.turno != turno or espacio.estado != "esperando_red":   # la cancelaron mientras esperaba
                    return
                espacio.estado, espacio.mensaje = "descargando", "Conexión recuperada. Sigo donde iba…"
                self.version += 1
            if self._informar:
                self._informar(f"Volvió internet, señor. Sigo con «{consulta}».")
            esperando_desde = None
        self._terminar(espacio, consulta, resultado, turno)

    def _esperar_red(self, espacio, desde, parar, turno):
        """Espera a que vuelva internet. True si volvió; False si se canceló o pasó el tiempo máximo."""
        with self._bloqueo:
            if espacio.turno != turno or espacio.estado not in EN_CURSO:
                return False
            espacio.estado = "esperando_red"
            espacio.mensaje = "Sin conexión. Sigo en cuanto vuelva internet."
            self.version += 1
        while time.monotonic() - desde < self._espera_red_s:
            if parar.wait(self._sondeo_s):
                return False
            try:
                if self._hay_red():
                    return True
            except Exception:
                pass
        return False

    def _progreso(self, espacio, progreso, turno=None):
        with self._bloqueo:
            if turno is not None and espacio.turno != turno:
                return                                   # una descarga ya cancelada: el espacio es de otra
            espacio.porcentaje = float(progreso.get("porcentaje", espacio.porcentaje) or 0.0)
            espacio.mensaje = str(progreso.get("mensaje", espacio.mensaje))
            espacio.titulo = str(progreso.get("titulo", espacio.titulo) or espacio.titulo)
            self.version += 1

    def _evento(self, tipo, detalle=""):
        if self._evento_fn is not None:
            try:
                self._evento_fn(tipo, detalle)
            except Exception:                           # las emociones nunca deben parar una descarga
                pass

    def _terminar(self, espacio, consulta, resultado, turno=None):
        with self._bloqueo:
            vigente = (turno is None or espacio.turno == turno) and not espacio.parar.is_set()
        if not vigente:
            return                                       # cancelada: el espacio ya quedó libre al pulsar CANCELAR
        if resultado.get("codigo_error") == "CANCELADA":  # cancelada por otra vía (el propio descargador)
            with self._bloqueo:
                if espacio.turno == turno or turno is None:
                    self._liberar(espacio)
                    espacio.hilo = None
                    self._avanzar_cola()
            if self._informar:
                self._informar(f"Descarga cancelada: {consulta}, señor.")
            return
        exito = bool(resultado.get("exito"))
        self._evento("descarga_ok" if exito else "descarga_fallo", consulta)
        for fn in list(self._al_terminar):
            try:
                fn(consulta, resultado)
            except Exception as error:                   # un aviso roto no para las descargas
                print(f"[DESCARGAS] Aviso al terminar: {error}")
        with self._bloqueo:
            if exito:
                espacio.estado, espacio.porcentaje = "terminada", 100.0
            else:
                espacio.estado = "fallida"              # el fallo se queda aquí hasta que pulsen OK
            espacio.mensaje = str(resultado.get("mensaje") or ("Lista." if exito else "No se pudo descargar."))
            espacio.titulo = str(resultado.get("titulo") or espacio.titulo)
            espacio.hilo = None
            self.version += 1
            if self._informar:
                if exito:
                    texto = f"Descarga terminada: {espacio.titulo or consulta}, señor."
                else:
                    texto = f"No pude descargar «{consulta}»: {espacio.mensaje}"
                self._informar(texto)
            self._avanzar_cola()                        # un espacio libre (no uno con un fallo) recibe la siguiente


# ------------------------------------------------------------ uno solo para todo MILLER
_compartido = None
_cerrojo_compartido = threading.Lock()


def compartido(informar=None, evento=None):
    """El gestor de toda la aplicación: lo que se pide en el Chat («descarga …») ocupa el primer espacio libre de la
    vista DESCARGAR MÚSICA. Quien lo crea primero no importa: informar y evento se añaden cuando llegan."""
    global _compartido
    with _cerrojo_compartido:
        if _compartido is None:
            _compartido = GestorDescargas(informar=informar, evento=evento)
        else:
            if informar is not None:
                _compartido._informar = informar
            if evento is not None:
                _compartido._evento_fn = evento
        return _compartido
