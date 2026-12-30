
"""MILLER · Voz neural local (Piper): voces masculinas de modelos/voces, sin internet."""

import io
import threading
import time
import wave
from collections import OrderedDict
from pathlib import Path

try:
    from piper import PiperVoice
except Exception as _error_piper:
    PiperVoice = None
    ERROR_PIPER = str(_error_piper)
else:
    ERROR_PIPER = ""

try:
    from piper import SynthesisConfig
except Exception:
    SynthesisConfig = None

try:
    import numpy as np
except Exception:
    np = None


VOCES = {
    "es_MX-ald-medium": "latina (México)",
    "es_ES-davefx-medium": "española (España)",
}

NIVEL_VOZ_RMS = 0.22


def voces_instaladas(carpeta):
    """Devuelve las voces que tienen sus modelos ONNX y archivos JSON."""
    carpeta = Path(carpeta)

    return [
        nombre
        for nombre in VOCES
        if (
            (carpeta / nombre / f"{nombre}.onnx").is_file()
            and (carpeta / nombre / f"{nombre}.onnx.json").is_file()
        )
    ]


class VozNeural:
    """Motor de síntesis y reproducción de voz neural mediante Piper."""

    MAX_CACHE = 64

    def __init__(self, carpeta, nombre, velocidad=185, suavizar=True):
        if PiperVoice is None:
            raise RuntimeError(
                f"piper-tts no disponible: {ERROR_PIPER}"
            )

        self.carpeta = Path(carpeta)
        self.velocidad = max(80, min(350, int(velocidad)))
        self.suavizar = bool(suavizar)

        self._lock = threading.RLock()
        self._lock_sintesis = threading.Lock()
        self._lock_reproduccion = threading.Lock()

        self._cache = OrderedDict()
        self.nombre = None
        self.voz = None

        self.cargar(nombre)

    def cargar(self, nombre):
        """Carga o cambia el modelo neural."""
        ruta = self.carpeta / nombre / f"{nombre}.onnx"
        ruta_json = Path(str(ruta) + ".json")

        if not ruta.is_file():
            raise FileNotFoundError(
                f"No está la voz {nombre} en {self.carpeta}"
            )

        if not ruta_json.is_file():
            raise FileNotFoundError(
                f"No está la configuración de la voz: {ruta_json}"
            )

        try:
            voz = PiperVoice.load(
                str(ruta),
                config_path=str(ruta_json)
            )

        except TypeError:
            # Compatibilidad con versiones que no aceptan config_path.
            voz = PiperVoice.load(str(ruta))

        with self._lock:
            self.voz = voz
            self.nombre = nombre
            self._cache.clear()

        return nombre

    def descripcion(self):
        """Descripción legible de la voz actual."""
        with self._lock:
            return VOCES.get(self.nombre, self.nombre)

    def sintetizar(self, texto):
        """Convierte texto en audio WAV almacenado en memoria."""
        texto = str(texto or "").strip()

        if not texto:
            return b""

        with self._lock:
            nombre_voz = self.nombre
            clave = (nombre_voz, self.velocidad, texto)

            if clave in self._cache:
                self._cache.move_to_end(clave)
                return self._cache[clave]

        # Evita sintetizaciones simultáneas del mismo motor.
        with self._lock_sintesis:
            with self._lock:
                if clave in self._cache:
                    self._cache.move_to_end(clave)
                    return self._cache[clave]

                voz = self.voz

            if voz is None:
                raise RuntimeError("No hay un modelo neural cargado.")

            escala = round(185 / self.velocidad, 2)
            buffer = io.BytesIO()

            with wave.open(buffer, "wb") as wav:
                if hasattr(voz, "synthesize_wav"):
                    self._sintetizar_moderno(
                        voz,
                        texto,
                        wav,
                        escala
                    )
                else:
                    self._sintetizar_antiguo(
                        voz,
                        texto,
                        wav,
                        escala
                    )

            datos = buffer.getvalue()

            if not datos:
                raise RuntimeError("Piper no generó datos de audio.")

            if self.suavizar:
                datos = suavizar_wav(
                    datos,
                    frecuencia_mezclador()
                )

            with self._lock:
                # No guardar en caché si entretanto se cambió de voz.
                if self.nombre == nombre_voz:
                    self._cache[clave] = datos
                    self._cache.move_to_end(clave)

                    while len(self._cache) > self.MAX_CACHE:
                        self._cache.popitem(last=False)

            return datos

    @staticmethod
    def _sintetizar_moderno(voz, texto, wav, escala):
        """Compatible con la API moderna de Piper."""
        if SynthesisConfig is not None:
            ajustes = SynthesisConfig(length_scale=escala)

            try:
                voz.synthesize_wav(
                    texto,
                    wav,
                    syn_config=ajustes
                )
                return

            except TypeError:
                # Algunas versiones tienen otra firma.
                pass

        try:
            voz.synthesize_wav(texto, wav)
        except TypeError:
            voz.synthesize_wav(
                texto,
                wav,
                syn_config=None
            )

    @staticmethod
    def _sintetizar_antiguo(voz, texto, wav, escala):
        """Compatibilidad con la API antigua de Piper."""
        try:
            voz.synthesize(
                texto,
                wav,
                length_scale=escala
            )
        except TypeError:
            voz.synthesize(texto, wav)

    @staticmethod
    def reproducir(datos, volumen=1.0):
        """Reproduce el WAV y espera hasta que termine."""
        if not datos:
            return False

        return _reproducir(datos, volumen)


def frecuencia_mezclador():
    """Obtiene la frecuencia del mezclador de pygame."""
    try:
        import pygame

        info = pygame.mixer.get_init()

        return int(info[0]) if info else 44100

    except Exception:
        return 44100


def suavizar_wav(datos, frecuencia_salida=44100):
    """
    Normaliza y suaviza la voz neural.
    Mantiene la reproducción compatible con pygame.
    """
    if np is None:
        return datos

    try:
        with wave.open(io.BytesIO(datos), "rb") as wav:
            frecuencia = wav.getframerate()
            canales = wav.getnchannels()
            ancho = wav.getsampwidth()
            crudo = wav.readframes(wav.getnframes())

        if ancho != 2 or not crudo or frecuencia <= 0:
            return datos

        x = (
            np.frombuffer(crudo, dtype="<i2")
            .astype(np.float32) / 32768.0
        )

        if canales > 1:
            x = x.reshape(-1, canales).mean(axis=1)

        if len(x) == 0:
            return datos

        # Eliminar componente continua.
        x -= float(x.mean())

        # Filtro suave para reducir asperezas.
        filtro = np.array(
            [0.25, 0.5, 0.25],
            dtype=np.float32
        )

        x = np.convolve(x, filtro, mode="same")

        # Normalización y compresión suave.
        for _ in range(2):
            rms = float(np.sqrt(np.mean(x * x)))

            if rms > 0.00001:
                x *= min(8.0, NIVEL_VOZ_RMS / rms)

            x = 0.95 * np.tanh(x / 0.95)

        # Fundidos cortos para evitar clics al inicio y final.
        n_in = int(frecuencia * 0.012)
        n_out = int(frecuencia * 0.04)

        if len(x) > n_in + n_out:
            x[:n_in] *= np.linspace(
                0.0,
                1.0,
                n_in,
                dtype=np.float32
            )

            x[-n_out:] *= np.linspace(
                1.0,
                0.0,
                n_out,
                dtype=np.float32
            )

        # Remuestreo lineal.
        if frecuencia_salida and frecuencia_salida != frecuencia:
            cantidad = int(
                len(x) * frecuencia_salida / frecuencia
            )

            if cantidad > 1:
                t = (
                    np.arange(cantidad)
                    * (frecuencia / frecuencia_salida)
                )

                x = np.interp(
                    t,
                    np.arange(len(x)),
                    x
                ).astype(np.float32)

                frecuencia = frecuencia_salida

        salida = io.BytesIO()

        with wave.open(salida, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(frecuencia)

            wav.writeframes(
                (
                    np.clip(x, -1.0, 1.0) * 32767
                ).astype("<i2").tobytes()
            )

        return salida.getvalue()

    except Exception as error:
        print(f"[VOZ] Suavizado no aplicado: {error}")
        return datos


def _reproducir(datos, volumen=1.0):
    """
    Reproduce audio neural.

    Primero intenta pygame para permitir la mezcla con la música.
    Si falla, intenta winsound en Windows.
    """
    if not datos:
        return False

    try:
        import pygame

        if not pygame.mixer.get_init():
            pygame.mixer.init()

        sonido = pygame.mixer.Sound(
            file=io.BytesIO(datos)
        )

        sonido.set_volume(
            max(0.0, min(1.0, float(volumen)))
        )

        canal = sonido.play()

        if canal is None:
            raise RuntimeError(
                "Pygame no pudo asignar un canal de reproducción."
            )

        limite = (
            time.monotonic()
            + sonido.get_length()
            + 3.0
        )

        while (
            canal.get_busy()
            and time.monotonic() < limite
        ):
            time.sleep(0.02)

        if canal.get_busy():
            canal.stop()
            raise RuntimeError(
                "La reproducción superó el tiempo permitido."
            )

        return True

    except Exception as error:
        print(
            f"[VOZ] pygame no pudo reproducir la voz neural: {error}"
        )

    # Alternativa para Windows.
    try:
        import winsound

        winsound.PlaySound(
            datos,
            winsound.SND_MEMORY
        )

        return True

    except Exception as error:
        print(
            f"[VOZ] No se pudo reproducir la voz neural: {error}"
        )

        return False
