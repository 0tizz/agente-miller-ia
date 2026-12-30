
"""MILLER · voz.escuchador
Reconocimiento local Vosk con VAD opcional, control de confianza,
umbral ambiental adaptable y remuestreo continuo.
Mantiene la API pública compatible con MILLER.
"""

import collections
import json
import os
import math
import re
import time
import threading
import unicodedata
import sys
from array import array

import pyaudio
from vosk import Model, KaldiRecognizer
import configuracion
from configuracion import RUTA_MODELO_VOZ_BASICO, RUTA_MODELO_VOZ_GRANDE
from voz import ambiente as _ambiente, oido

try:
    from vosk import SetLogLevel
    SetLogLevel(-1)
except Exception:
    pass

# WebRTC VAD es opcional. Si no está instalado, MILLER conserva
# el reconocimiento Vosk y utiliza el detector de nivel adaptable.
try:
    import webrtcvad
except Exception:
    webrtcvad = None


class Escuchador:

    FRECUENCIA_VOSK = 16000
    TAMANO_BLOQUE = 1600
    CANALES = 1
    DURACION_BLOQUE_MS = 100

    NIVEL_AUDIO_MINIMO = 45          # una voz lejana apenas pasa de 60: antes no contaba como sonido
    USAR_REMUESTREO = True

    VARIANTES_MILLER = {
        "miler": "miller",
        "mille": "miller",
        "mil ler": "miller",
        "mil er": "miller",
        "miller": "miller",
        "miyer": "miller",
        "mayer": "miller",
        "meyer": "miller",
        "millers": "miller",
        "mailer": "miller",
    }
    # Muletillas que pueden ir antes del nombre («oye Miller…»).
    MULETILLAS = ("oye", "oiga", "ey", "hey", "eh", "e", "a", "ah", "ok", "okey", "hola", "bueno", "pues", "este")

    # Configuración del reconocimiento.
    CONFIANZA_MINIMA = 0.22
    CONFIANZA_SIN_VOZ = 0.60            # si además el VAD no oyó a nadie, se pide más seguridad
    CONFIANZA_TRAS_NOMBRE = 0.20        # con el nombre oído, lo que sigue basta con esta seguridad (el nombre no cuenta)
    CONFIANZA_ORDEN_CONOCIDA = 0.10     # si lo oído ES una orden que sabe cumplir, se acepta con mucha menos seguridad
    CONFIANZA_ORDEN_CON_MUSICA = 0.60   # …salvo con música alta: un trozo de letra puede sonar a orden
    SEGUNDOS_RECIENTES = 20

    # Palabras que se parecen a «miller» y compiten con él en la segunda escucha.
    RIVALES = ("miguel", "mira", "mía", "villa", "mil", "mi", "billete", "miércoles", "mis", "millones", "mierda", "hola",
               "el", "y", "sube", "vamos", "una", "qué", "pon", "baja", "yerno", "hermano")
    CONFIANZA_PALABRA_MINIMA = 0.20
    USAR_VAD = True
    NIVEL_RUIDO_INICIAL = 100
    FACTOR_UMBRAL_RUIDO = 1.7          # sobre el ruido de la habitación (2,2 dejaba fuera la voz suave)
    UMBRAL_MINIMO_ADAPTATIVO = 45
    UMBRAL_MAXIMO_ADAPTATIVO = 1800

    # VAD: agresividad de 0 a 3. 1 = deja pasar voz floja o lejana; el VAD aquí solo aconseja.
    VAD_AGRESIVIDAD = 1
    VAD_DURACION_FRAME_MS = 20

    def __init__(self):
        self.microfono_disponible = False
        self.modelo_disponible = False
        self.inicializado = False
        self.error = None

        self.frecuencia_muestreo = self.FRECUENCIA_VOSK
        self.tamano_bloque = self.TAMANO_BLOQUE
        self.tamano_bloque_captura = self.tamano_bloque
        self.canales = self.CANALES

        self.remuestreo_activo = False
        self.ultima_frecuencia_captura = self.FRECUENCIA_VOSK

        self.indice_microfono = None
        self.nombre_microfono = None
        self.frecuencia_dispositivo = None

        self.audio = None
        self.flujo = None
        self.modelo = None
        self.modelo_basico = None           # el pequeño: respaldo y segunda escucha del nombre
        self.nombre_modelo = None           # "grande" | "básico"
        self._carga_audio = 0.0             # segundos de audio que ha reconocido el modelo grande…
        self._carga_tiempo = 0.0            # …y lo que tardó en hacerlo
        self.reconocedor = None

        self.audio_detectado = False
        self.ultimo_nivel_audio = 0

        # Confianza de la última transcripción.
        self.ultima_confianza = None
        self.ultima_confianza_minima = None
        self.ultima_transcripcion_rechazada = False
        self.ultimo_texto_reconocido = ""

        # Detector ambiental.
        self.nivel_ruido = float(self.NIVEL_RUIDO_INICIAL)
        self._niveles = collections.deque(maxlen=50)      # niveles de los últimos 5 s (bloques de 100 ms)
        # ¿Suena música alta? Y lo oído, ¿es su voz cerca o la música de un altavoz? (voz/ambiente.py)
        self.musica_propia = None                         # callable → bool: el reproductor de MILLER está sonando
        self.ambiente = None
        if getattr(configuracion, "VOZ_DISTINGUIR_MUSICA", True):
            self.ambiente = _ambiente.Ambiente(musica_propia=lambda: bool(callable(self.musica_propia)
                                                                           and self.musica_propia()),
                                               margen=float(getattr(configuracion, "VOZ_MUSICA_MARGEN",
                                                                    _ambiente.MARGEN)))
        self.umbral_audio_adaptativo = self.NIVEL_AUDIO_MINIMO

        # Estado del VAD.
        self.vad_disponible = False
        self.vad = None
        self.vad_detecto_voz = False
        self.vad_frames_voz = 0
        self.vad_frames_silencio = 0

        # Estado del remuestreo continuo.
        self._remuestreo_buffer = []
        self._remuestreo_posicion = 0.0
        self._ultima_muestra_remuestreo = 0

        # Filtro del ruido de la habitación y subida de la voz baja o lejana (voz/oido.py).
        self.filtro = None
        if getattr(configuracion, "VOZ_FILTRO_RUIDO", True) and oido.disponible():
            self.filtro = oido.FiltroRuido()
        self.ganancia = None
        if getattr(configuracion, "VOZ_GANANCIA_AUTOMATICA", True) and oido.disponible():
            self.ganancia = oido.Ganancia(maxima=getattr(configuracion, "VOZ_GANANCIA_MAXIMA", 20.0))

        # Segunda escucha del nombre.
        self.es_orden = None                # callable(texto) -> True si es una orden conocida (la pone principal.py)
        self._reciente = bytearray()        # lo último que oyó el reconocedor
        self._oido_total = 0                # muestras que ha oído desde que se creó
        self._gramaticas = None
        self._fin_nombre = None             # segundo en que acabó el nombre (lo pone la segunda escucha)
        self._nombre_dudoso = None          # la palabra que «sonó a» nombre sin estar seguro (p. ej. «mira»)
        self._nombre_en_espera = None       # dijo el nombre solo: se espera la orden (ver _unir_con_nombre)
        self._inicio_voz = None             # instante en que empezó a sonar la voz de la frase en curso
        self.inicio_frase = None            # …y el de la última frase entregada (principal.py cuenta la ventana con él)
        self._espera_muestras = 0

        # Control de pausa y concurrencia.
        self._pausado = threading.Event()
        self._deteniendo = threading.Event()
        self._lock_audio = threading.RLock()

        self._inicializar()
        self._inicializar_vad()

    # ---------------------------------------------------------
    # INICIALIZACIÓN
    # ---------------------------------------------------------

    # Archivos sin los que el modelo grande no funciona (si falta uno, la descarga quedó a medias).
    ARCHIVOS_MODELO_GRANDE = ("am/final.mdl", "conf/model.conf", "graph/HCLG.fst", "graph/words.txt", "ivector/final.ie")

    @staticmethod
    def _memoria_libre_mb():
        """Memoria libre del equipo en MB, o None si no se puede saber."""
        try:
            import psutil
            return int(psutil.virtual_memory().available // (1024 * 1024))
        except Exception:
            pass
        try:
            with open("/proc/meminfo", encoding="ascii") as archivo:
                for linea in archivo:
                    if linea.startswith("MemAvailable:"):
                        return int(linea.split()[1]) // 1024
        except Exception:
            pass
        try:
            import ctypes

            class _Estado(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            estado = _Estado()
            estado.dwLength = ctypes.sizeof(_Estado)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(estado)):
                return int(estado.ullAvailPhys // (1024 * 1024))
        except Exception:
            pass
        return None

    @classmethod
    def _grande_utilizable(cls):
        """(True, "") si el modelo grande se puede cargar sin riesgo; si no, (False, motivo)."""
        if not getattr(configuracion, "VOZ_MODELO_GRANDE", True):
            return False, "desactivado en configuracion.py"
        ruta = str(RUTA_MODELO_VOZ_GRANDE)
        if not os.path.isdir(ruta):
            return False, "no está instalado"
        faltan = [a for a in cls.ARCHIVOS_MODELO_GRANDE if not os.path.isfile(os.path.join(ruta, a))]
        if faltan:
            return False, f"está incompleto (falta {faltan[0]})"
        necesaria = float(getattr(configuracion, "VOZ_MEMORIA_MODELO_GRANDE_MB", 5000))
        libre = cls._memoria_libre_mb()
        if libre is not None and libre < necesaria:
            return False, f"no hay memoria suficiente ({libre} MB libres; necesita unos {necesaria:.0f})"
        return True, ""

    @classmethod
    def _cargar_modelo(cls):
        """Carga el modelo grande si está completo, cabe en memoria y carga bien; si no, el básico.
        Devuelve (modelo, nombre, basico): «basico» es el modelo pequeño, que se usa también para volver a escuchar
        el nombre (el grande no admite listas de palabras) y como respaldo si el grande no da abasto."""
        basico = None
        if os.path.isdir(str(RUTA_MODELO_VOZ_BASICO)):
            try:
                basico = Model(str(RUTA_MODELO_VOZ_BASICO))
            except Exception as error:
                print(f"[VOZ] El modelo básico no funciona ({error}).")
        utilizable, motivo = cls._grande_utilizable()
        if utilizable:
            try:
                print("[VOZ] Cargando modelo grande...")
                return Model(str(RUTA_MODELO_VOZ_GRANDE)), "grande", basico
            except Exception as error:
                motivo = f"no carga ({error})"
        if motivo != "no está instalado":
            print(f"[VOZ] Modelo grande sin usar: {motivo}. Uso el básico.")
        return (basico, "básico", basico) if basico is not None else (None, None, None)

    def _inicializar(self):
        try:
            self.modelo, nombre, self.modelo_basico = self._cargar_modelo()
            self.nombre_modelo = nombre
            if self.modelo is None:
                self.error = "No se encontró el modelo de voz local."
                print(f"[VOZ] {self.error}")
                return
            self.modelo_disponible = True
            print(f"[VOZ] Modelo {nombre} cargado.")

        except Exception as error:
            self.error = f"Error cargando modelo: {error}"
            print(f"[VOZ] {self.error}")
            return

        try:
            self.audio = pyaudio.PyAudio()
            cantidad = self.audio.get_device_count()
            print(f"[VOZ] Dispositivos de audio detectados: {cantidad}")

            if not self._buscar_microfono():
                self.error = (
                    "No se encontró ningún micrófono de entrada disponible."
                )
                print(f"[VOZ] {self.error}")
                return

            self.microfono_disponible = True

        except Exception as error:
            self.error = f"Error inicializando audio: {error}"
            print(f"[VOZ] {self.error}")
            return

        if not self._crear_reconocedor():
            return

        self.inicializado = True

        print("[VOZ] Reconocimiento de voz LOCAL activado.")
        print(f"[VOZ] Micrófono seleccionado: {self.nombre_microfono}")
        print(f"[VOZ] Índice del micrófono: {self.indice_microfono}")
        print(f"[VOZ] Frecuencia objetivo Vosk: {self.FRECUENCIA_VOSK} Hz")
        print(f"[VOZ] Frecuencia del dispositivo: {self.frecuencia_dispositivo} Hz")

    def _inicializar_vad(self):
        if not self.USAR_VAD or webrtcvad is None:
            self.vad_disponible = False
            print("[VOZ] VAD WebRTC no disponible. Se usará detección adaptable.")
            return

        try:
            self.vad = webrtcvad.Vad(self.VAD_AGRESIVIDAD)
            self.vad_disponible = True
            print("[VOZ] VAD WebRTC activado.")
        except Exception as error:
            self.vad = None
            self.vad_disponible = False
            print(f"[VOZ] No se pudo activar WebRTC VAD: {error}")

    def _buscar_microfono(self):
        """Busca exclusivamente dispositivos con entrada de audio."""
        if self.audio is None:
            return False

        print("[VOZ] Buscando micrófonos de entrada...")
        dispositivos = []

        try:
            for indice in range(self.audio.get_device_count()):
                try:
                    info = self.audio.get_device_info_by_index(indice)
                except Exception as error:
                    print(f"[VOZ] No se pudo consultar dispositivo {indice}: {error}")
                    continue

                nombre = info.get("name", "Dispositivo desconocido")
                canales = int(info.get("maxInputChannels", 0))
                frecuencia = info.get("defaultSampleRate", 0)

                print(
                    f"[VOZ] [{indice}] {nombre} | "
                    f"entradas={canales} | frecuencia={frecuencia}"
                )

                if canales > 0:
                    dispositivos.append(
                        (indice, nombre, frecuencia, canales)
                    )

            if not dispositivos:
                return False

            try:
                predeterminado = self.audio.get_default_input_device_info()
                indice_predeterminado = int(predeterminado.get("index"))

                for dispositivo in dispositivos:
                    if dispositivo[0] == indice_predeterminado:
                        self._seleccionar_microfono(dispositivo)
                        print("[VOZ] Se utilizará el micrófono predeterminado.")
                        return True

            except Exception as error:
                print(f"[VOZ] No se pudo obtener el micrófono predeterminado: {error}")

            self._seleccionar_microfono(dispositivos[0])
            print("[VOZ] Se utilizará el primer dispositivo de entrada.")
            return True

        except Exception as error:
            self.error = f"Error buscando micrófonos: {error}"
            print(f"[VOZ] {self.error}")
            return False

    def _seleccionar_microfono(self, dispositivo):
        self.indice_microfono = dispositivo[0]
        self.nombre_microfono = str(dispositivo[1])

        try:
            frecuencia = int(float(dispositivo[2]))
        except Exception:
            frecuencia = 44100

        self.frecuencia_dispositivo = (
            frecuencia if frecuencia > 0 else 44100
        )
        self.frecuencia_muestreo = self.FRECUENCIA_VOSK

    # ---------------------------------------------------------
    # RECONOCEDOR VOSK
    # ---------------------------------------------------------

    def _crear_reconocedor(self):
        try:
            if self.modelo is None:
                return False

            self.reconocedor = KaldiRecognizer(
                self.modelo,
                self.FRECUENCIA_VOSK
            )
            self._oido_total = 0            # sus tiempos empiezan de cero
            self._reciente = bytearray()

            # Necesario para obtener confianza por palabra.
            try:
                self.reconocedor.SetWords(True)
            except Exception:
                pass

            try:
                self.reconocedor.SetPartialWords(False)
            except Exception:
                pass

            silencio = float(
                getattr(configuracion, "VOZ_SILENCIO_FIN_FRASE", 0.6)
            )

            try:
                self.reconocedor.SetEndpointerDelays(
                    5.0,
                    max(0.3, silencio),
                    15.0
                )
            except Exception:
                pass

            return True

        except Exception as error:
            self.error = f"Error creando reconocedor: {error}"
            print(f"[VOZ] {self.error}")
            return False

    def _reiniciar_reconocedor(self):
        if self.modelo is None:
            return False
        return self._crear_reconocedor()

    def _limpiar_reconocedor(self):
        try:
            if self.reconocedor is not None:
                self.reconocedor.Reset()
                return
        except Exception:
            pass

        self._reiniciar_reconocedor()

    # ---------------------------------------------------------
    # FRECUENCIA Y CAPTURA
    # ---------------------------------------------------------

    def _frecuencia_soportada(self, frecuencia):
        if self.audio is None or self.indice_microfono is None:
            return False

        try:
            return bool(
                self.audio.is_format_supported(
                    frecuencia,
                    input_device=self.indice_microfono,
                    input_channels=self.canales,
                    input_format=pyaudio.paInt16
                )
            )
        except Exception:
            return False

    def _calcular_bloque_captura(self, frecuencia):
        try:
            frecuencia = int(frecuencia)
        except Exception:
            frecuencia = self.FRECUENCIA_VOSK

        if frecuencia <= 0:
            frecuencia = self.FRECUENCIA_VOSK

        muestras = int(
            round(frecuencia * self.DURACION_BLOQUE_MS / 1000.0)
        )

        return muestras if muestras > 0 else self.tamano_bloque

    def _configurar_frecuencia_captura(self, frecuencia):
        try:
            frecuencia = int(frecuencia)
        except Exception:
            frecuencia = self.FRECUENCIA_VOSK

        if frecuencia <= 0:
            frecuencia = self.FRECUENCIA_VOSK

        self.ultima_frecuencia_captura = frecuencia
        self.tamano_bloque_captura = self._calcular_bloque_captura(frecuencia)

        self.remuestreo_activo = bool(
            self.USAR_REMUESTREO
            and frecuencia != self.FRECUENCIA_VOSK
        )

        self.frecuencia_muestreo = self.FRECUENCIA_VOSK
        self._reiniciar_estado_remuestreo()

    def _abrir_flujo(self, frecuencia):
        self._configurar_frecuencia_captura(frecuencia)

        self.flujo = self.audio.open(
            format=pyaudio.paInt16,
            channels=self.canales,
            rate=frecuencia,
            input=True,
            input_device_index=self.indice_microfono,
            frames_per_buffer=self.tamano_bloque_captura,
            start=True
        )

        return True

    def _abrir_microfono(self):
        if self.audio is None:
            print("[VOZ] PyAudio no está inicializado.")
            return False

        if not self.microfono_disponible:
            print("[VOZ] No hay micrófono disponible.")
            return False

        if self.flujo is not None:
            try:
                if self.flujo.is_active():
                    return True
            except Exception:
                pass

            self._cerrar_microfono()

        if self._frecuencia_soportada(self.FRECUENCIA_VOSK):
            try:
                print("[VOZ] Intentando abrir micrófono a 16000 Hz...")
                self._abrir_flujo(self.FRECUENCIA_VOSK)
                print("[VOZ] Micrófono abierto correctamente.")
                return True

            except Exception as error:
                print(f"[VOZ] No fue posible abrir 16000 Hz: {error}")
                self._cerrar_microfono()

        frecuencia = self.frecuencia_dispositivo

        if frecuencia and frecuencia > 0:
            try:
                print(f"[VOZ] Intentando frecuencia nativa: {frecuencia} Hz...")
                self._abrir_flujo(frecuencia)

                if self.remuestreo_activo:
                    print(
                        f"[VOZ] Remuestreo: {frecuencia} Hz → "
                        f"{self.FRECUENCIA_VOSK} Hz."
                    )

                print("[VOZ] Micrófono abierto correctamente.")
                return True

            except Exception as error:
                print(f"[VOZ] No fue posible abrir frecuencia nativa: {error}")
                self._cerrar_microfono()

        self.error = "No fue posible abrir el micrófono."
        print(f"[VOZ] {self.error}")
        return False

    # ---------------------------------------------------------
    # MEDICIÓN Y UMBRAL ADAPTABLE
    # ---------------------------------------------------------

    def _medir_nivel_audio(self, datos):
        if not datos:
            return 0
        rapido = _ambiente.nivel_rms(datos)              # con numpy: sin recorrer las muestras en Python
        if rapido is not None:
            return rapido

        try:
            muestras = array("h")
            muestras.frombytes(datos[:len(datos) // 2 * 2])

            if not muestras:
                return 0

            if sys.byteorder != "little":
                muestras.byteswap()

            suma = sum(muestra * muestra for muestra in muestras)
            return max(0, int(math.sqrt(suma / len(muestras))))

        except Exception:
            return 0

    def _actualizar_umbral_adaptativo(self, nivel, hay_voz=False):
        """
        Aprende lentamente el ruido ambiental cuando no hay voz.
        No modifica ni recorta las muestras enviadas a Vosk.
        """
        try:
            nivel = max(0, float(nivel))
            # El ruido es lo que suena en los huecos: el nivel bajo (percentil 20) de los últimos 5 s. No se fía del
            # detector de voz: con la voz subida, el detector tomaba el ruido por voz y la medida se congelaba.
            self._niveles.append(nivel)
            if len(self._niveles) >= 10:
                ordenados = sorted(self._niveles)
                estimado = ordenados[len(ordenados) // 5] * 1.1
                factor = 0.3 if estimado < self.nivel_ruido else 0.1
                self.nivel_ruido += factor * (estimado - self.nivel_ruido)

            umbral = max(
                self.UMBRAL_MINIMO_ADAPTATIVO,
                self.nivel_ruido * self.FACTOR_UMBRAL_RUIDO
            )

            self.umbral_audio_adaptativo = int(
                min(self.UMBRAL_MAXIMO_ADAPTATIVO, umbral)
            )

            return self.umbral_audio_adaptativo

        except Exception:
            return self.NIVEL_AUDIO_MINIMO

    # ---------------------------------------------------------
    # REMUESTREO CONTINUO PCM16
    # ---------------------------------------------------------

    def _reiniciar_estado_remuestreo(self):
        self._remuestreo_buffer = []
        self._remuestreo_posicion = 0.0
        self._ultima_muestra_remuestreo = 0

    def _remuestrear_pcm16(self, datos, frecuencia_origen):
        """
        Remuestreo lineal con continuidad entre bloques.
        Conserva la última muestra pendiente para evitar saltos
        en las fronteras de los bloques de captura.
        """
        if not datos:
            return b""

        try:
            frecuencia_origen = int(frecuencia_origen)
        except Exception:
            return datos

        if (
            frecuencia_origen <= 0
            or frecuencia_origen == self.FRECUENCIA_VOSK
            or not self.USAR_REMUESTREO
        ):
            return datos

        if oido.np is not None and sys.byteorder == "little":
            return self._remuestrear_numpy(datos, frecuencia_origen)

        try:
            cantidad = len(datos) // 2

            if cantidad <= 0:
                return b""

            muestras = array("h")
            muestras.frombytes(datos[:cantidad * 2])

            if sys.byteorder != "little":
                muestras.byteswap()

            self._remuestreo_buffer.extend(int(x) for x in muestras)

            paso = frecuencia_origen / float(self.FRECUENCIA_VOSK)
            buffer = self._remuestreo_buffer
            posicion = self._remuestreo_posicion

            salida = array("h")

            while posicion < len(buffer) - 1:
                base = int(posicion)
                fraccion = posicion - base

                actual = buffer[base]
                siguiente = buffer[base + 1]

                muestra = int(round(
                    actual + (siguiente - actual) * fraccion
                ))

                salida.append(max(-32768, min(32767, muestra)))
                posicion += paso

            # Retener la muestra necesaria para continuar el siguiente bloque.
            consumidas = max(0, len(buffer) - 1)

            self._remuestreo_buffer = buffer[consumidas:]
            self._remuestreo_posicion = posicion - consumidas

            if salida:
                self._ultima_muestra_remuestreo = int(salida[-1])

            if sys.byteorder != "little":
                salida.byteswap()

            return salida.tobytes()

        except Exception as error:
            print(f"[VOZ] Error remuestreando audio: {error}")
            self._reiniciar_estado_remuestreo()
            return b""

    def _remuestrear_numpy(self, datos, frecuencia_origen):
        """El mismo remuestreo lineal y continuo, con numpy (unas 40 veces más rápido que muestra a muestra)."""
        np = oido.np
        try:
            nuevas = np.frombuffer(datos[:len(datos) // 2 * 2], dtype=np.int16).astype(np.float64)
            if not len(nuevas):
                return b""
            buffer = np.concatenate([np.asarray(self._remuestreo_buffer, dtype=np.float64), nuevas])
            paso = frecuencia_origen / float(self.FRECUENCIA_VOSK)
            posicion = float(self._remuestreo_posicion)
            limite = len(buffer) - 1
            if posicion >= limite:
                cantidad = 0
            else:
                cantidad = int(np.ceil((limite - posicion) / paso))
            if cantidad > 0:
                indices = posicion + paso * np.arange(cantidad)
                indices = indices[indices < limite]
                base = indices.astype(np.int64)
                fraccion = indices - base
                salida = buffer[base] + (buffer[base + 1] - buffer[base]) * fraccion
                salida = np.clip(np.rint(salida), -32768, 32767).astype(np.int16)
                posicion = posicion + paso * len(indices)
            else:
                salida = np.zeros(0, dtype=np.int16)
            consumidas = max(0, limite)
            self._remuestreo_buffer = [int(x) for x in buffer[consumidas:]]
            self._remuestreo_posicion = posicion - consumidas
            if len(salida):
                self._ultima_muestra_remuestreo = int(salida[-1])
            return salida.tobytes()
        except Exception as error:
            print(f"[VOZ] Error remuestreando audio: {error}")
            self._reiniciar_estado_remuestreo()
            return b""

    def _preparar_audio_para_vosk(self, datos):
        if not datos:
            return b""

        if self.ultima_frecuencia_captura == self.FRECUENCIA_VOSK:
            return datos

        return self._remuestrear_pcm16(
            datos,
            self.ultima_frecuencia_captura
        )

    # ---------------------------------------------------------
    # VAD WEBRTC
    # ---------------------------------------------------------

    def _evaluar_vad(self, datos):
        """
        Evalúa audio PCM16 mono a 16000 Hz.
        WebRTC acepta frames de 10, 20 o 30 ms.
        """
        if not self.vad_disponible or self.vad is None:
            return None

        if not datos:
            return False

        try:
            tamano_frame = int(
                self.FRECUENCIA_VOSK
                * self.VAD_DURACION_FRAME_MS / 1000
            ) * 2

            if len(datos) < tamano_frame:
                return False

            detectada = False

            for inicio in range(0, len(datos) - tamano_frame + 1, tamano_frame):
                frame = datos[inicio:inicio + tamano_frame]

                if self.vad.is_speech(frame, self.FRECUENCIA_VOSK):
                    detectada = True
                    self.vad_frames_voz += 1
                    self.vad_frames_silencio = 0
                else:
                    self.vad_frames_silencio += 1

            if detectada:
                self.vad_detecto_voz = True

            return detectada

        except Exception:
            return None

    def _reiniciar_estado_vad(self):
        self.vad_detecto_voz = False
        self.vad_frames_voz = 0
        self.vad_frames_silencio = 0

    # ---------------------------------------------------------
    # TEXTO Y VARIANTES MILLER
    # ---------------------------------------------------------

    def _normalizar_texto(self, texto):
        if texto is None:
            return ""

        texto = str(texto).strip().lower()

        if not texto:
            return ""

        texto = unicodedata.normalize("NFD", texto)
        texto = "".join(
            caracter for caracter in texto
            if unicodedata.category(caracter) != "Mn"
        )

        texto = texto.replace("’", "'").replace("´", "'").replace("`", "'")
        texto = re.sub(r"[^a-z0-9áéíóúüñ' ]+", " ", texto)

        return re.sub(r"\s+", " ", texto).strip()

    def _corregir_variantes_miller(self, texto):
        if not texto:
            return ""

        palabras = texto.split()
        resultado = []
        indice = 0

        while indice < len(palabras):
            palabra = palabras[indice]

            if palabra in self.VARIANTES_MILLER:
                resultado.append("miller")
                indice += 1
                continue

            if palabra in ("mil", "mi") and indice + 1 < len(palabras):
                siguientes = ("ler", "er", "le", "lerr", "yer", "ller") if palabra == "mil" else ("ler", "lerr", "yer", "ller")
                if palabras[indice + 1] in siguientes:
                    resultado.append("miller")
                    indice += 2
                    continue

            resultado.append(palabra)
            indice += 1

        return " ".join(resultado)

    def _procesar_texto_reconocido(self, texto):
        texto = self._normalizar_texto(texto)

        if not texto:
            return ""

        return self._corregir_variantes_miller(texto).strip()

    # ---------------------------------------------------------
    # CONFIANZA VOSK
    # ---------------------------------------------------------

    def _analizar_confianza(self, datos):
        """
        Calcula promedio y mínimo de las confianzas por palabra.
        Vosk ofrece valores orientativos, no probabilidades calibradas.
        """
        palabras = datos.get("result", [])

        confianzas = []

        if isinstance(palabras, list):
            for palabra in palabras:
                if not isinstance(palabra, dict):
                    continue

                try:
                    confianza = float(palabra.get("conf"))
                except (TypeError, ValueError):
                    continue

                if math.isfinite(confianza):
                    confianzas.append(max(0.0, min(1.0, confianza)))

        if not confianzas:
            self.ultima_confianza = None
            self.ultima_confianza_minima = None
            return True

        promedio = sum(confianzas) / len(confianzas)
        minimo = min(confianzas)

        self.ultima_confianza = round(promedio, 3)
        self.ultima_confianza_minima = round(minimo, 3)

        if promedio < self.CONFIANZA_MINIMA:
            return False

        # Una palabra dudosa no invalida la frase: suele ser el nombre de una canción.
        dudosas = sum(1 for c in confianzas if c < self.CONFIANZA_PALABRA_MINIMA)

        return dudosas * 2 <= len(confianzas)

    def _extraer_datos_resultado(self, resultado):
        if not resultado:
            return {}

        try:
            datos = json.loads(resultado)
            return datos if isinstance(datos, dict) else {}
        except Exception:
            return {}

    # ---------------------------------------------------------
    # CONTROL DE PAUSA Y ECO
    # ---------------------------------------------------------

    def pausar(self):
        """Pausa la aceptación de audio durante la voz de MILLER."""
        self._pausado.set()
        self.descartar_eco()

    def reanudar(self):
        """Reanuda la escucha después de terminar la reproducción."""
        self.descartar_eco()
        self._pausado.clear()

    def descartar_eco(self):
        """Vacía el audio pendiente y reinicia el estado del reconocedor."""
        try:
            if self.flujo is not None:
                pendiente = self.flujo.get_read_available()

                while pendiente > 0:
                    cantidad = min(pendiente, 8192)
                    self.flujo.read(
                        cantidad,
                        exception_on_overflow=False
                    )
                    pendiente = self.flujo.get_read_available()

        except Exception:
            self._cerrar_microfono()

        self._reiniciar_estado_vad()
        self._reiniciar_estado_remuestreo()
        self._limpiar_reconocedor()

    def _cerrar_microfono(self):
        if self.flujo is None:
            return

        try:
            self.flujo.stop_stream()
        except Exception:
            pass

        try:
            self.flujo.close()
        except Exception:
            pass

        self.flujo = None
        self.remuestreo_activo = False
        self.ultima_frecuencia_captura = self.FRECUENCIA_VOSK
        self.tamano_bloque_captura = self.tamano_bloque

        self._reiniciar_estado_remuestreo()
        self._reiniciar_estado_vad()

    # ---------------------------------------------------------
    # ESCUCHA PRINCIPAL
    # ---------------------------------------------------------

    def escuchar(self, interrumpir=None):
        """Espera una frase y devuelve su texto reconocido."""
        proxima_consulta = time.monotonic() + 1.0

        self.ultima_confianza = None
        self.ultima_confianza_minima = None
        self.ultima_transcripcion_rechazada = False
        self.ultimo_texto_reconocido = ""

        if not self.inicializado:
            print("[VOZ] El escuchador no está inicializado.")
            return ""

        if not self.modelo_disponible or not self.microfono_disponible:
            return ""

        if not self._abrir_microfono():
            return ""

        self._deteniendo.clear()
        self._reiniciar_estado_vad()
        self._nombre_en_espera = None

        print("")
        print("🎙️ MILLER está escuchando...")
        print("[VOZ] Habla ahora...")
        print("[VOZ] Esperando una frase...")

        while not self._deteniendo.is_set():

            if self._pausado.is_set():
                time.sleep(0.03)
                continue

            try:
                datos = self.flujo.read(
                    self.tamano_bloque_captura,
                    exception_on_overflow=False
                )

            except Exception as error:
                if self._pausado.is_set():
                    continue

                print(f"[VOZ] Error leyendo audio: {error}")
                self._cerrar_microfono()
                return ""

            if not datos:
                continue

            if interrumpir is not None and time.monotonic() >= proxima_consulta:
                proxima_consulta = time.monotonic() + 1.0

                try:
                    if interrumpir() and not self.escuchar_parcial():
                        return ""
                except Exception:
                    pass

            nivel = self._medir_nivel_audio(datos)
            self.ultimo_nivel_audio = nivel
            self._latido(nivel)

            audio_vosk = self._preparar_audio_para_vosk(datos)

            if not audio_vosk:
                continue

            # Primero se quita el ruido de la habitación y después se sube la voz: así sube la voz, no el ventilador.
            # El VAD mira ya el sonido subido, para que una voz floja o lejana cuente como voz.
            if self.ambiente is not None:                   # el ambiente se mide con el sonido tal como llega
                self.ambiente.alimentar(nivel, _ambiente.niveles_de_tramos(audio_vosk, self.FRECUENCIA_VOSK))
            audio_vosk = self._limpiar_ruido(audio_vosk)
            # ¿Habla alguien? Se mira el sonido limpio ANTES de subirlo: subido, el ruido también parecía voz.
            es_voz = self._es_voz(audio_vosk)
            if es_voz and self._inicio_voz is None:
                self._inicio_voz = time.monotonic() - len(audio_vosk) / 2 / self.FRECUENCIA_VOSK
                if self.ambiente is not None:
                    self.ambiente.empieza_frase(self._inicio_voz)
            audio_vosk = self._subir_voz(audio_vosk, es_voz)
            voz_vad = self._evaluar_vad(audio_vosk)
            if self._nombre_en_espera is not None:
                self._espera_muestras += len(audio_vosk) // 2
                if self._espera_vencida():
                    return self._terminar_espera()
            self._recordar(audio_vosk)

            hay_voz = (
                voz_vad if voz_vad is not None
                else nivel >= self.umbral_audio_adaptativo
            )

            self._actualizar_umbral_adaptativo(nivel, hay_voz)

            if (
                nivel >= self.umbral_audio_adaptativo
                and not self.audio_detectado
            ):
                self.audio_detectado = True
                print("[VOZ] 🔊 Actividad de audio detectada.")
                print(f"[VOZ] Nivel: {nivel}")

            try:
                comienzo = time.perf_counter()
                aceptado = self.reconocedor.AcceptWaveform(audio_vosk)
                if self._vigilar_carga(len(audio_vosk) / 2 / self.FRECUENCIA_VOSK, time.perf_counter() - comienzo):
                    continue

            except Exception as error:
                print(f"[VOZ] Error procesando audio: {error}")
                self._reiniciar_reconocedor()
                self._reiniciar_estado_vad()
                continue

            if not aceptado:
                continue

            try:
                resultado = self.reconocedor.Result()

            except Exception as error:
                print(f"[VOZ] Error obteniendo resultado: {error}")
                self._reiniciar_reconocedor()
                continue

            # Cuándo empezó a hablar: la ventana sin nombre cuenta desde ahí, no desde que terminó la frase.
            self.inicio_frase, self._inicio_voz = self._inicio_voz or time.monotonic(), None

            datos_resultado = self._extraer_datos_resultado(resultado)
            texto_original = datos_resultado.get("text", "")

            confianza_aceptada = self._analizar_confianza(datos_resultado)
            texto = self._procesar_texto_reconocido(texto_original)
            self._fin_nombre = None
            texto = self._buscar_nombre(texto, datos_resultado.get("result"))
            if not confianza_aceptada and self._lleva_nombre(texto):
                # El nombre suele oírse mal y con poca seguridad, y hundía toda la frase: cuenta solo lo que le sigue.
                confianza_aceptada = self._confianza_tras_nombre(datos_resultado.get("result"))

            # Guardar diagnóstico antes de limpiar el reconocedor.
            self.ultimo_texto_reconocido = texto

            # Reiniciar Vosk para la siguiente frase.
            self._limpiar_reconocedor()

            # El VAD solo aconseja: descarta si no oyó a nadie Y además el reconocedor duda.
            vad_rechazado = (
                self.vad_disponible
                and not self.vad_detecto_voz
                and (self.ultima_confianza or 0.0) < self.CONFIANZA_SIN_VOZ
            )

            self._reiniciar_estado_vad()
            self.audio_detectado = False

            if not texto:
                if self.ambiente is not None:
                    self.ambiente.descartar_frase()
                continue

            if self.ambiente is not None:
                vale, motivo = self.ambiente.terminar_frase()
                if not vale and not self._muy_seguro_con_nombre(texto):
                    self.ultima_transcripcion_rechazada = True
                    print(f"[VOZ] 🎵 Descartado: {motivo}.")
                    self._anotar(f"descartado con música: {motivo}")
                    continue

            if vad_rechazado and self._es_orden_clara(texto):
                vad_rechazado = False
                print("[VOZ] El detector de voz dudó, pero es una orden que entiendo: la acepto.")

            if vad_rechazado:
                self.ultima_transcripcion_rechazada = True
                print("[VOZ] Transcripción descartada: no se detectó voz.")
                self._anotar(f"descartado: sin voz, confianza {self.ultima_confianza}")
                continue

            if not confianza_aceptada and self._es_orden_clara(texto):
                # Lo que oyó ES una orden que sabe cumplir: eso vale más que la seguridad del reconocedor.
                confianza_aceptada = True
                print(f"[VOZ] Poca seguridad ({self.ultima_confianza}), pero es una orden que entiendo: la acepto.")
                self._anotar(f"rescatada por ser orden conocida, confianza {self.ultima_confianza}")

            if not confianza_aceptada:
                self.ultima_transcripcion_rechazada = True
                print(
                    "[VOZ] Transcripción descartada por baja confianza: "
                    f"{self.ultima_confianza}"
                )
                self._anotar(f"descartado: «{texto.split()[0]}…» confianza {self.ultima_confianza}")
                continue

            texto, listo = self._unir_con_nombre(texto)
            if not listo:
                continue

            print(f"🎙️ Detectado: {texto}")
            self._anotar(f"oído: «{texto.split()[0]}…» {len(texto.split())} palabras, confianza {self.ultima_confianza}")

            if self.ultima_confianza is not None:
                print(
                    f"[VOZ] Confianza orientativa: "
                    f"{self.ultima_confianza:.2f}"
                )

            return texto

        return ""

    # ---------------------------------------------------------
    # FILTRO DE RUIDO Y SEGUNDA ESCUCHA DEL NOMBRE
    # ---------------------------------------------------------

    def _anotar(self, que):
        """Diagnóstico en datos/oido.log: volúmenes y motivos, nunca lo que se dijo (solo la primera palabra)."""
        try:
            ruta = configuracion.RUTA_DATOS / "oido.log"
            if ruta.is_file() and ruta.stat().st_size > 200_000:
                ruta.write_text("", encoding="utf-8")
            with open(ruta, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {que}\n")
        except Exception:
            pass

    def _latido(self, nivel):
        """Cada medio minuto anota qué volumen llega; avisa una vez si el micrófono no da señal."""
        self._nivel_max = max(getattr(self, "_nivel_max", 0), nivel)
        ahora = time.monotonic()
        if ahora - getattr(self, "_latido_hora", 0.0) < 30:
            return
        if getattr(self, "_latido_hora", 0.0):
            subida = f" | subiendo {self.ganancia.decibelios()} dB" if self.ganancia is not None else ""
            self._anotar(f"nivel máximo {self._nivel_max} | ruido {self.nivel_ruido:.0f}{subida} | {self.nombre_microfono}")
            if self._nivel_max < 5 and not getattr(self, "_aviso_mudo", False):
                self._aviso_mudo = True
                print(f"[VOZ] ⚠ El micrófono «{self.nombre_microfono}» no da sonido. ¿Está silenciado o es otro?")
        self._latido_hora, self._nivel_max = ahora, 0

    def _es_orden_clara(self, texto):
        """¿Lo oído es una orden que MILLER sabe cumplir? Entonces no hace falta que el reconocedor esté seguro:
        «pon música» mal oído no se parece a nada, pero «pon música» bien oído es exactamente una orden."""
        if not texto or not callable(self.es_orden):
            return False
        minima = self.CONFIANZA_ORDEN_CONOCIDA
        if self.hay_musica():
            minima = self.CONFIANZA_ORDEN_CON_MUSICA         # con música alta, la letra de una canción no es una orden
        if (self.ultima_confianza or 0.0) < minima:
            return False                                  # tan mal oído que ni siquiera eso vale
        try:
            return bool(self.es_orden(texto))
        except Exception:
            return False
    def hay_musica(self):
        """¿Suena música alta en la habitación? (El oído se vuelve exigente mientras tanto.)"""
        try:
            return bool(self.ambiente is not None and self.ambiente.hay_musica())
        except Exception:
            return False

    def _muy_seguro_con_nombre(self, texto):
        """Con música, una frase que no sobresale del fondo solo vale si dice su nombre y se oyó con mucha seguridad
        (usted hablándole desde lejos, por encima de la música)."""
        try:
            return self._lleva_nombre(texto) and (self.ultima_confianza or 0.0) >= 0.85
        except Exception:
            return False

    def _es_voz(self, datos):
        """¿Hay voz humana en este trozo? Sin cambiar el estado del detector. None si no hay detector."""
        if not self.vad_disponible or self.vad is None or not datos:
            return None
        try:
            paso = int(self.FRECUENCIA_VOSK * self.VAD_DURACION_FRAME_MS / 1000) * 2
            tramas = [datos[i:i + paso] for i in range(0, len(datos) - paso + 1, paso)]
            if not tramas:
                return None
            con_voz = sum(1 for t in tramas if self.vad.is_speech(t, self.FRECUENCIA_VOSK))
            return con_voz * 10 >= len(tramas) * 3                 # 30 % del trozo con voz
        except Exception:
            return None

    def _subir_voz(self, datos, es_voz=None):
        """La voz baja o lejana, subida al nivel que el reconocedor entiende. Si algo falla, el sonido tal cual."""
        if self.ganancia is None:
            return datos
        try:
            # Ruido de la habitación medido en los huecos (_actualizar_umbral_adaptativo); con él la subida sabe
            # cuánto puede subir sin que el ruido se convierta en «palabras».
            ruido = float(getattr(self, "nivel_ruido", 0.0) or 0.0)
            subido = self.ganancia.aplicar(oido.np.frombuffer(datos, dtype=oido.np.int16), ruido, es_voz)
            return oido.np.clip(subido, -32768, 32767).astype(oido.np.int16).tobytes() or datos
        except Exception as error:
            print(f"[VOZ] Subida de voz desactivada: {error}")
            self.ganancia = None
            return datos
    def _limpiar_ruido(self, datos):
        """El sonido sin el ruido de la habitación. Si algo falla, el original."""
        if self.filtro is None:
            return datos
        try:
            limpio = self.filtro.procesar(oido.np.frombuffer(datos, dtype=oido.np.int16))
            return oido.np.clip(limpio, -32768, 32767).astype(oido.np.int16).tobytes() or datos
        except Exception as error:
            print(f"[VOZ] Filtro de ruido desactivado: {error}")
            self.filtro = None
            return datos

    def _recordar(self, datos):
        self._reciente += datos
        self._oido_total += len(datos) // 2
        sobra = len(self._reciente) - self.SEGUNDOS_RECIENTES * self.FRECUENCIA_VOSK * 2
        if sobra > 0:
            del self._reciente[:sobra]

    def _clave(self):
        try:
            from utilidades import nombre
            return self._normalizar_texto(nombre.clave()) or "miller"
        except Exception:
            return "miller"

    def _suena_a_nombre(self, clave, inicio, estricto):
        """Vuelve a oír el comienzo de la frase pudiendo entender solo el nombre (y, si es estricto, sus parecidos).
        Devuelve el segundo en que acaba el nombre, o None."""
        if self._gramaticas is None or self._gramaticas[0] != clave:
            rivales = [r for r in self.RIVALES if self._normalizar_texto(r) != clave]
            self._gramaticas = (clave, {e: json.dumps([clave, *(rivales if e else ()), "[unk]"], ensure_ascii=False) for e in (True, False)})
        base = self._oido_total - len(self._reciente) // 2
        desde = max(0, int((inicio - 0.6) * self.FRECUENCIA_VOSK) - base)
        hasta = int((inicio + 0.7) * self.FRECUENCIA_VOSK) - base
        if hasta <= desde:
            return None
        trozo = bytes(self._reciente[desde * 2:hasta * 2])
        modelo = self.modelo_basico if self.modelo_basico is not None else self.modelo
        if self.nombre_modelo == "grande" and self.modelo_basico is None:
            return None                     # el grande no sabe escuchar «solo el nombre»
        otro = KaldiRecognizer(modelo, self.FRECUENCIA_VOSK, self._gramaticas[1][estricto])
        otro.SetWords(True)
        otro.AcceptWaveform(bytes(6400) + trozo + bytes(9600))
        for p in json.loads(otro.FinalResult()).get("result", []):
            if self._normalizar_texto(p.get("word")) == clave:
                return (desde + base) / self.FRECUENCIA_VOSK + p["end"] - 0.2
        return None

    def _lleva_nombre(self, texto):
        """True si la frase empieza por el nombre (con una muletilla delante como mucho)."""
        palabras = (texto or "").split()
        clave = self._clave()
        if palabras[:1] and palabras[0] in self.MULETILLAS:
            palabras = palabras[1:]
        return bool(palabras) and palabras[0] == clave

    def _confianza_tras_nombre(self, palabras):
        """¿Se entiende lo que va después del nombre? Mira solo esas palabras (el nombre y la muletilla no cuentan)."""
        if not isinstance(palabras, list) or not palabras:
            return False
        if self._fin_nombre is not None:
            resto = [p for p in palabras if (p.get("start", 0) + p.get("end", 0)) / 2 > self._fin_nombre]
        else:
            salto = 2 if self._normalizar_texto(palabras[0].get("word")) in self.MULETILLAS else 1
            resto = palabras[salto:]
        confianzas = []
        for p in resto:
            try:
                c = float(p.get("conf"))
            except (TypeError, ValueError):
                continue
            if math.isfinite(c):
                confianzas.append(max(0.0, min(1.0, c)))
        if not confianzas:
            return self._fin_nombre is not None       # solo el nombre: vale si la segunda escucha lo confirmó
        promedio = sum(confianzas) / len(confianzas)
        dudosas = sum(1 for c in confianzas if c < self.CONFIANZA_PALABRA_MINIMA)
        aceptada = promedio >= self.CONFIANZA_TRAS_NOMBRE and dudosas * 2 <= len(confianzas)
        if aceptada:
            print(f"[VOZ] Oí mi nombre: la orden se entiende (confianza {promedio:.2f}).")
            self.ultima_confianza = round(promedio, 3)
        return aceptada

    def _buscar_nombre(self, texto, palabras):
        """El reconocedor confunde a menudo el nombre con «miguel», «villa»… Si el comienzo suena a su nombre, lo pone.
        Se acepta si gana a sus parecidos, o si solo se parece pero lo que sigue es una orden conocida."""
        if not texto or not isinstance(palabras, list) or not palabras or self.modelo is None:
            return texto
        clave = self._clave()
        self._nombre_dudoso = None
        if clave in texto.split()[:2]:
            return texto
        if texto.split()[0] in self.MULETILLAS and len(palabras) > 1:
            palabras = palabras[1:]                       # «oye …»: el nombre se busca tras la muletilla
        primera = self._normalizar_texto(palabras[0].get("word"))
        if not self._comparte_vocal(primera):
            return texto                                  # sin ninguna vocal del nombre, no puede ser el nombre
        try:
            inicio = float(palabras[0]["start"])
            for estricto in (True, False):
                fin = self._suena_a_nombre(clave, inicio, estricto)
                if fin is None:
                    continue
                resto = self._procesar_texto_reconocido(
                    " ".join(p["word"] for p in palabras if (p["start"] + p["end"]) / 2 > fin))
                if estricto or (resto and callable(self.es_orden) and self.es_orden(resto)):
                    print(f"[VOZ] Segunda escucha: oí mi nombre («{texto}»).")
                    self._fin_nombre = fin
                    return f"{clave} {resto}".strip()
                if not resto and len(texto.split()) <= 2:
                    # Solo eso, y suena a su nombre: quizá lo dijo y la orden viene detrás (ver _unir_con_nombre).
                    self._fin_nombre = fin
                    self._nombre_dudoso = texto
                    return clave
        except Exception as error:
            print(f"[VOZ] Segunda escucha no disponible: {error}")
        return texto

    def precalentar(self):
        """Una primera pasada de los reconocedores con silencio: el modelo grande prepara cosas la primera vez. Se hace en
        la pantalla de carga, para que su primera orden no lo pague."""
        if self.modelo is None:
            return False
        try:
            silencio = b"\x00" * (self.FRECUENCIA_VOSK * 2)
            prueba = KaldiRecognizer(self.modelo, self.FRECUENCIA_VOSK)
            prueba.AcceptWaveform(silencio)
            prueba.FinalResult()
            if self.modelo_basico is not None:                  # la segunda escucha del nombre, con su lista de palabras
                clave = self._clave()
                gramatica = json.dumps([clave, "[unk]"], ensure_ascii=False)
                nombre = KaldiRecognizer(self.modelo_basico, self.FRECUENCIA_VOSK, gramatica)
                nombre.AcceptWaveform(silencio[: self.FRECUENCIA_VOSK])
                nombre.FinalResult()
            return True
        except Exception as error:
            print(f"[VOZ] Precalentamiento: {error}")
            return False

    # ---------------------------------------------------------
    # NOMBRE Y ORDEN DICHOS POR SEPARADO
    # ---------------------------------------------------------

    def _vocales_del_nombre(self):
        return set(self._clave()) & set("aeiou")

    def _comparte_vocal(self, palabra):
        """Lo que se oyó en lugar del nombre tiene al menos una vocal del nombre («mira» sí, «hola» no)."""
        return bool(set(self._normalizar_texto(palabra)) & self._vocales_del_nombre())

    def _solo_nombre(self, texto):
        palabras = (texto or "").split()
        if palabras[:1] and palabras[0] in self.MULETILLAS:
            palabras = palabras[1:]
        return palabras == [self._clave()]

    def _espera_tras_nombre(self):
        try:
            return max(0.0, float(getattr(configuracion, "VOZ_ESPERA_TRAS_NOMBRE", 4.0)))
        except (TypeError, ValueError):
            return 4.0

    def _espera_vencida(self):
        """Pasó el tiempo de espera y nadie sigue hablando (o se pasó de largo)."""
        limite = self._espera_tras_nombre() * self.FRECUENCIA_VOSK
        if self._espera_muestras >= limite + 8 * self.FRECUENCIA_VOSK:
            return True
        return self._espera_muestras >= limite and not self.escuchar_parcial()

    def _terminar_espera(self):
        """Nadie dijo la orden: entrega el nombre solo (MILLER contesta «Estoy escuchando») o, si no era seguro que
        fuera el nombre, lo que de verdad se oyó."""
        pendiente, self._nombre_en_espera = self._nombre_en_espera, None
        self._limpiar_reconocedor()
        if pendiente["dudoso"]:
            print(f"[VOZ] «{pendiente['original']}» no vino seguido de una orden: no era mi nombre.")
            return pendiente["original"]
        print("[VOZ] Solo oí mi nombre.")
        return pendiente["texto"]

    def _unir_con_nombre(self, texto):
        """(texto, listo). Si dijo el nombre solo, espera la orden (listo=False). Si ya esperaba, junta los dos."""
        pendiente = self._nombre_en_espera
        if pendiente is not None:
            self._nombre_en_espera = None
            if self._lleva_nombre(texto):                       # lo repitió con la orden
                return texto, True
            if pendiente["dudoso"] and not (callable(self.es_orden) and self.es_orden(texto)):
                return texto, True                              # no era el nombre: la frase va tal cual
            print(f"[VOZ] Nombre y orden dichos por separado: «{pendiente['texto']}» + «{texto}».")
            return f"{pendiente['texto']} {texto}".strip(), True
        if self._espera_tras_nombre() > 0 and self._solo_nombre(texto):
            self._nombre_en_espera = {"texto": texto, "dudoso": self._nombre_dudoso is not None,
                                      "original": self._nombre_dudoso or texto}
            self._espera_muestras = 0
            print("[VOZ] Oí mi nombre: le doy tiempo para decir la orden...")
            return texto, False
        return texto, True

    def _vigilar_carga(self, segundos_audio, segundos_proceso):
        """Si el modelo grande no da abasto (tarda más en entender que lo que dura el audio), pasa al básico.
        Devuelve True si acaba de cambiar."""
        if self.nombre_modelo != "grande" or self.modelo_basico is None:
            return False
        self._carga_audio += segundos_audio
        self._carga_tiempo += segundos_proceso
        if self._carga_audio < 30.0:
            return False
        carga = self._carga_tiempo / self._carga_audio
        self._carga_audio = self._carga_tiempo = 0.0
        limite = float(getattr(configuracion, "VOZ_CARGA_MAXIMA", 0.95))
        if carga <= limite:
            return False
        print(f"[VOZ] ⚠ El modelo grande va lento en este equipo (carga {carga:.2f}): paso al básico.")
        self._anotar(f"modelo grande lento (carga {carga:.2f}): paso al básico")
        self.modelo, self.nombre_modelo = self.modelo_basico, "básico"
        self._crear_reconocedor()
        return True

    # ---------------------------------------------------------
    # RESULTADOS PARCIALES Y ESTADO
    # ---------------------------------------------------------

    def escuchar_parcial(self):
        if self.reconocedor is None:
            return ""

        try:
            resultado = self.reconocedor.PartialResult()
            datos = json.loads(resultado)
            parcial = datos.get("partial", "")

            if parcial:
                return self._procesar_texto_reconocido(parcial)

        except Exception:
            pass

        return ""

    def esta_disponible(self):
        return bool(
            self.inicializado
            and self.microfono_disponible
            and self.modelo_disponible
            and self.audio is not None
            and self.modelo is not None
            and self.reconocedor is not None
            and self.indice_microfono is not None
        )

    def estado(self):
        return {
            "inicializado": self.inicializado,
            "microfono_disponible": self.microfono_disponible,
            "modelo_disponible": self.modelo_disponible,
            "flujo_abierto": self.flujo is not None,
            "indice_microfono": self.indice_microfono,
            "nombre_microfono": self.nombre_microfono,
            "frecuencia_muestreo": self.frecuencia_muestreo,
            "frecuencia_dispositivo": self.frecuencia_dispositivo,
            "frecuencia_captura": self.ultima_frecuencia_captura,
            "tamano_bloque": self.tamano_bloque,
            "tamano_bloque_captura": self.tamano_bloque_captura,
            "remuestreo_activo": self.remuestreo_activo,
            "audio_detectado": self.audio_detectado,
            "ultimo_nivel_audio": self.ultimo_nivel_audio,
            "nivel_ruido": round(self.nivel_ruido, 2),
            "umbral_audio_adaptativo": self.umbral_audio_adaptativo,
            "vad_disponible": self.vad_disponible,
            "filtro_ruido": self.filtro is not None,
            "vad_detecto_voz": self.vad_detecto_voz,
            "confianza": self.ultima_confianza,
            "confianza_minima": self.ultima_confianza_minima,
            "transcripcion_rechazada": self.ultima_transcripcion_rechazada,
            "texto_reconocido": self.ultimo_texto_reconocido,
            "pausado": self._pausado.is_set(),
            "error": self.error,
        }

    def detener(self):
        self._deteniendo.set()
        self._pausado.clear()

        self._cerrar_microfono()

        if self.audio is not None:
            try:
                self.audio.terminate()
            except Exception:
                pass

            self.audio = None

        self.reconocedor = None
        self.inicializado = False
        self.audio_detectado = False
        self.ultimo_nivel_audio = 0

        print("[VOZ] Escuchador detenido.")
    