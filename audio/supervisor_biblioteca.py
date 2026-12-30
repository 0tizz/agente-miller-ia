"""MILLER · Supervisor de biblioteca 1.0."""
from __future__ import annotations
import argparse
import atexit
import contextlib
import copy
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional
if __name__ == "__main__":                       # lanzado como script: que encuentre utilidades/
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utilidades.texto import busqueda as _texto_busqueda, clave_ruta as _clave   # las mismas que el reproductor
from utilidades.duracion import medir as _medir_duracion
from utilidades import plataforma
from utilidades.formatos import (  # noqa: E402  (un solo sitio para los formatos de audio)
    AJENAS, NO_COMPATIBLES, REPRODUCIBLES, TEMPORALES,
    buscar_ffmpeg, comando_mp3, diagnosticar_extension, identificar_contenido, opciones_proceso, validar_estructura,
)
__all__ = ["SupervisorBiblioteca", "ConfigSupervisor", "validar_estructura"]
VERSION = "2.0"
_RE_COPIA = re.compile(r"(\s*\(\d+\)|[\s_-]+(copy|copia)(\s*\(?\d+\)?)?)$", re.IGNORECASE)

@dataclass
class ConfigSupervisor:
    modo: str = "cuarentena"                 # "observar" (solo informa) | "cuarentena"
    intervalo_ciclo: float = 300.0           # revisión completa periódica (s)
    intervalo_vigilancia: float = 5.0        # sondeo ligero de cambios (s)
    retraso_inicial: float = 5.0             # espera antes del primer ciclo (s)
    estabilidad_segundos: float = 15.0       # un archivo debe llevar este tiempo sin cambiar
    tamano_minimo_bytes: int = 64
    verificacion_profunda: bool = True       # decodificar en un subproceso aislado
    timeout_verificacion: float = 30.0
    max_bytes_decodificacion_completa: int = 64 * 1024 * 1024
    pausa_entre_archivos: float = 0.05       # cortesía de CPU/disco
    pausa_entre_verificaciones: float = 0.25
    proteger_historial: bool = True          # el historial cuenta como "en uso"
    mover_no_compatibles: bool = False       # por defecto solo se informa de ellos
    purgar_cuarentena_dias: Optional[float] = None   # None = nunca borrar
    carpeta_datos: Optional[Path] = None     # por defecto: <carpeta de la memoria>/supervisor
    carpeta_cuarentena: Optional[Path] = None   # por defecto: <audios>/cuarentena
    # Reparación de adulterados (extensión que no coincide con el contenido real).
    reparacion_automatica: bool = True
    ruta_ffmpeg: Optional[str] = None         # None = buscar en modelos/ y en el PATH
    timeout_conversion: float = 600.0
    max_conversiones_por_ciclo: int = 3       # el resto sigue en los ciclos siguientes
    espacio_minimo_mb: int = 300              # no convierte ni copia si queda menos espacio libre
    verificar_duracion: bool = True           # con ffprobe: el MP3 debe durar lo mismo que el original
    recuperar_danados: bool = True            # antes de apartar una dañada, intenta salvar lo que aún suena
    segundos_minimos_recuperados: float = 20.0
    estandarizar_nombres: bool = False        # «Artista - Canción» (audio/nombres.py)
    # Plan de eliminación: días en cuarentena antes de borrar (None = nunca automáticamente).
    eliminacion_automatica: bool = False
    plan_eliminacion: dict = field(default_factory=lambda: {
        "danados": 15,                # dañados o irreparables
        "duplicados": 7,              # copias exactas (solo si el original sigue en la biblioteca)
        "adulterados_reparados": 7,   # originales ya convertidos a MP3
        "adulterados": None,          # sin convertir: nunca solos (son tu música)
        "papelera": 30,               # canciones que el usuario mandó borrar ("Miller, borra ...")
        "no_compatibles": None,
    })

def _iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _leer_json(ruta: Path, defecto):
    try:
        with ruta.open(encoding="utf-8") as f:
            datos = json.load(f)
        return datos if isinstance(datos, type(defecto)) else defecto
    except (OSError, ValueError):
        return defecto

def _escribir_json(ruta: Path, datos) -> bool:
    tmp = ruta.with_name(ruta.name + ".tmp")
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ruta)
        return True
    except (OSError, TypeError, ValueError):
        try:
            tmp.unlink()
        except OSError:
            pass
        return False

def _pid_activo(pid: int) -> bool:
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if plataforma.ES_WINDOWS:
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            h = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            codigo = ctypes.c_ulong()
            ok = k32.GetExitCodeProcess(h, ctypes.byref(codigo))
            k32.CloseHandle(h)
            return bool(ok) and codigo.value == 259   # STILL_ACTIVE
        except Exception:
            return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True
# Validación e identificación de formatos: en audio/formatos.py (la usan también la subida y el reproductor).

# Verificación profunda: se ejecuta en un PROCESO APARTE con el controlador de
_SCRIPT_VERIFICACION = r'''
import json, os, sys, time
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
ruta, completa = sys.argv[1], sys.argv[2] == "1"
def emitir(**d):
    print(json.dumps(d), flush=True)
try:
    import pygame
    pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=1024)
except BaseException as e:
    emitir(estado="inconcluso", detalle="mixer no disponible: %s" % e)
    sys.exit(0)
print("INIT_OK", flush=True)
try:
    pygame.mixer.music.load(ruta)
    pygame.mixer.music.set_volume(0.0)
    pygame.mixer.music.play()
    time.sleep(0.3)
    pygame.mixer.music.stop()
except Exception as e:
    emitir(estado="danado", detalle="pygame.mixer.music no puede abrirlo: %s" % str(e)[:160])
    sys.exit(0)
if completa:
    try:
        if pygame.mixer.Sound(ruta).get_length() <= 0:
            raise ValueError("duración cero")
    except Exception as e:
        emitir(estado="advertencia", detalle="la decodificación completa falló: %s" % str(e)[:160])
        sys.exit(0)
emitir(estado="ok")
'''

class SupervisorBiblioteca:
    LATIDO_CADUCADO = 90.0
    ARCHIVO_ESTADO = "estado_supervisor.json"
    ARCHIVO_NOMBRES = "nombres.json"
    ARCHIVO_INFORME = "informe_biblioteca.json"
    ARCHIVO_MANIFIESTO = "manifiesto.json"
    def __init__(self, reproductor=None, carpeta=None, config: Optional[ConfigSupervisor] = None):
        self._rep = reproductor
        origen = carpeta if carpeta is not None else getattr(reproductor, "carpeta", None)
        if origen is None:
            raise ValueError("Indica un reproductor o la carpeta de audios.")
        self.cfg = config or ConfigSupervisor()
        if self.cfg.modo not in ("observar", "cuarentena"):
            raise ValueError("modo debe ser 'observar' o 'cuarentena'.")
        self.carpeta = Path(origen).resolve()
        ruta_mem = getattr(reproductor, "ruta_memoria", None)
        self.ruta_memoria = Path(ruta_mem) if ruta_mem else self.carpeta.parent / "datos" / "memoriamusical.json"
        base = Path(self.cfg.carpeta_datos) if self.cfg.carpeta_datos else self.ruta_memoria.parent / "supervisor"
        self.dir_datos = base.resolve()
        self.dir_cuarentena = (Path(self.cfg.carpeta_cuarentena) if self.cfg.carpeta_cuarentena
                               else self.carpeta / "cuarentena").resolve()
        self.dir_datos.mkdir(parents=True, exist_ok=True)
        self._ext_ok = {e.lower() for e in (getattr(reproductor, "EXTENSIONES_AUDIO", None) or REPRODUCIBLES)}
        self._mutex = threading.RLock()          # solo estado interno; jamás se toma el lock del reproductor
        self._ciclo_lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._hilo: Optional[threading.Thread] = None
        self._proc: Optional[subprocess.Popen] = None
        self._pausado = False
        self._solicitud = False
        self._profunda_desactivada = False
        self._token = uuid.uuid4().hex
        self._tiene_instancia = False
        self._ruta_lock = self.dir_datos / "supervisor.lock"
        self._snap_abiertos = (0.0, set())
        self._memo_cache = None
        self._n_ciclos = 0
        self._ultimo_ciclo_t: Optional[float] = None
        self._reintento_t: Optional[float] = None    # cuándo volver a mirar lo que acababa de cambiar (aún no estable)
        self._firma_ciclo = None
        self._informe: dict = {}
        self._contenido: dict = {}          # clave -> (huella, diagnóstico de extensión)
        self._sin_arreglo: dict = {}        # clave -> huella de lo que no se pudo convertir (no se reintenta sin cambios)
        self._veredictos = _leer_json(self.dir_datos / self.ARCHIVO_PAPELERA, {})      # lo que sabe de cada cosa que usted borró
        self._sin_contar = []                # acciones que la ventana aún no ha contado
        self._fase = ""                      # qué está haciendo ahora; "" = en reposo (lo mira el robot de la ventana)
        self._ajenas: list = []              # tareas hechas fuera del ciclo (p. ej. pasar canciones subidas): el robot las muestra
        self.al_renombrar = None             # callable(nombre viejo, nombre nuevo): lo conecta Comandos
        self._nombres = _leer_json(self.dir_datos / self.ARCHIVO_NOMBRES, {})      # lo renombrado y lo que no se toca
        self._rescate_ids = None             # cuáles (None = todas)
        self._rescate = False               # hay canciones por devolver desde la cuarentena
        self._ffmpeg: Optional[str] = None
        self._ffmpeg_buscado = False
        self._limpieza_pedida: Optional[set] = None   # categorías pedidas por el usuario
        self._ultima_limpieza: dict = {}
        estado = _leer_json(self.dir_datos / self.ARCHIVO_ESTADO, {})
        self._cache = {k: v for k, v in estado.get("archivos", {}).items()
                       if isinstance(v, dict) and isinstance(v.get("fp"), list) and len(v["fp"]) == 2}
        self._restaurados = {k: v for k, v in estado.get("restaurados", {}).items()
                             if isinstance(v, list) and len(v) == 2}
        man = _leer_json(self.dir_cuarentena / self.ARCHIVO_MANIFIESTO, {})
        self._manifiesto = [e for e in man.get("entradas", []) if isinstance(e, dict)]
        self._log = self._configurar_log()
        atexit.register(self.detener)
    def _configurar_log(self) -> logging.Logger:
        log = logging.getLogger("MILLER.supervisor")
        if not getattr(log, "_miller_configurado", False):
            log.setLevel(logging.INFO)
            log.propagate = False
            consola = logging.StreamHandler()
            consola.setFormatter(logging.Formatter("[ SUPERVISOR ] %(message)s"))
            log.addHandler(consola)
            try:
                arch = RotatingFileHandler(self.dir_datos / "supervisor.log", maxBytes=512_000,
                                           backupCount=3, encoding="utf-8")
                arch.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
                log.addHandler(arch)
            except OSError:
                pass
            log._miller_configurado = True
        return log
    def iniciar(self) -> bool:
        with self._mutex:
            if self.esta_activo():
                return True
            if self._rep is not None and getattr(self._rep, "cerrado", False):
                self._log.warning("El reproductor ya está cerrado; no se inicia el supervisor.")
                return False
            if not self._adquirir_instancia():
                self._log.warning("Ya hay otro supervisor activo sobre esta biblioteca.")
                return False
            self._stop.clear()
            self._wake.clear()
            self._mantenimiento()
            self._hilo = threading.Thread(target=self._bucle, daemon=True, name="MILLER-SupervisorBiblioteca")
            self._hilo.start()
        self._log.info(f"Supervisor {VERSION} iniciado (modo: {self.cfg.modo}). Biblioteca: {self.carpeta}")
        return True
    def detener(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        proc = self._proc
        if proc is not None:
            try:
                proc.kill()
            except OSError:
                pass
        h = self._hilo
        if h is not None and h.is_alive() and h is not threading.current_thread():
            h.join(timeout)
        self._liberar_instancia()
    def ocupado(self) -> str:
        """Qué está haciendo en este momento, en palabras; "" si está en reposo."""
        with self._mutex:
            ajena = self._ajenas[-1] if self._ajenas else ""
        return ajena or self._fase or ("devolviendo canciones a la biblioteca" if self._rescate and self.esta_activo() and not self._pausado else "")

    @contextlib.contextmanager
    def trabajo_en_curso(self, texto: str):
        """Marca una tarea hecha fuera del ciclo: mientras dura, ocupado() la dice y el robot de la ventana se pinta en verde."""
        with self._mutex:
            self._ajenas.append(texto)
        try:
            yield
        finally:
            with self._mutex:
                if texto in self._ajenas:
                    self._ajenas.remove(texto)

    def recoger_acciones(self) -> list:
        """Lo hecho desde la última vez que se preguntó (para contarlo una sola vez al terminar)."""
        with self._mutex:
            hechas, self._sin_contar = self._sin_contar, []
        return hechas
    def vueltas(self) -> int:
        return self._n_ciclos
    def esta_pausado(self) -> bool:
        return self._pausado
    def esta_activo(self) -> bool:
        return bool(self._hilo and self._hilo.is_alive())
    def pausar(self) -> None:
        self._pausado = True
    def reanudar(self) -> None:
        self._pausado = False
        self._wake.set()
    def escanear_ahora(self) -> None:
        """Pide un ciclo inmediato al hilo en segundo plano (no bloquea)."""
        self._solicitud = True
        self._wake.set()
    def escanear_una_vez(self) -> Optional[dict]:
        """Ejecuta un ciclo síncrono (útil desde la CLI). None si hay otro supervisor activo."""
        if self.esta_activo():
            self.escanear_ahora()
            return None
        if not self._adquirir_instancia():
            self._log.warning("Ya hay otro supervisor activo sobre esta biblioteca.")
            return None
        try:
            self._mantenimiento()
            return self._ciclo("manual")
        finally:
            self._liberar_instancia()
    CATEGORIAS_LIMPIEZA = ("danados", "duplicados", "no_compatibles", "adulterados")
    def solicitar_limpieza(self, categorias=("danados", "duplicados")) -> bool:
        """Pide al hilo una limpieza inmediata (no bloquea)."""
        cats = {c for c in categorias if c in self.CATEGORIAS_LIMPIEZA}
        if not cats or not self.esta_activo():
            return False
        with self._mutex:
            self._limpieza_pedida = cats
            self._ultima_limpieza = {"estado": "en_curso", "categorias": sorted(cats), "solicitada": _iso()}
        self._wake.set()
        return True
    def obtener_ultima_limpieza(self) -> dict:
        with self._mutex:
            return copy.deepcopy(self._ultima_limpieza)
    def obtener_informe(self) -> dict:
        with self._mutex:
            return copy.deepcopy(self._informe)
    def obtener_estado(self) -> dict:
        with self._mutex:
            return {"activo": self.esta_activo(), "pausado": self._pausado, "modo": self.cfg.modo,
                    "ciclos": self._n_ciclos, "biblioteca": str(self.carpeta),
                    "carpeta_datos": str(self.dir_datos),
                    "en_cuarentena": sum(1 for e in self._manifiesto if self._vigente(e)),
                    "verificacion_profunda": self.cfg.verificacion_profunda and not self._profunda_desactivada,
                    "reparacion_automatica": self.cfg.reparacion_automatica,
                    "eliminacion_automatica": self.cfg.eliminacion_automatica,
                    "carpeta_cuarentena": str(self.dir_cuarentena)}
    def __enter__(self):
        self.iniciar()
        return self
    def __exit__(self, *_):
        self.detener()
    def _adquirir_instancia(self) -> bool:
        if self._tiene_instancia:
            return True
        self.dir_datos.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(str(self._ruta_lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                try:
                    edad = time.time() - self._ruta_lock.stat().st_mtime
                    pid = int(_leer_json(self._ruta_lock, {}).get("pid", 0))
                except (OSError, ValueError, TypeError):
                    edad, pid = self.LATIDO_CADUCADO + 1, 0
                if edad < self.LATIDO_CADUCADO and _pid_activo(pid):
                    return False
                try:
                    self._ruta_lock.unlink()
                except OSError:
                    return False
                continue
            except OSError:
                return False
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "token": self._token, "inicio": _iso()}, f)
            self._tiene_instancia = True
            return True
        return False
    def _liberar_instancia(self) -> None:
        if not self._tiene_instancia:
            return
        self._tiene_instancia = False
        try:
            if _leer_json(self._ruta_lock, {}).get("token") == self._token:
                self._ruta_lock.unlink()
        except OSError:
            pass
    def _latido(self) -> None:
        try:
            os.utime(self._ruta_lock, None)
        except OSError:
            pass
    def _datos_memoria_json(self):
        """Solo modo independiente (sin objeto reproductor). Lectura de milisegundos."""
        try:
            st = self.ruta_memoria.stat()
        except OSError:
            return {}, set()
        llave = (st.st_mtime_ns, st.st_size)
        if self._memo_cache and self._memo_cache[0] == llave:
            return self._memo_cache[1], self._memo_cache[2]
        datos = None
        for _ in range(3):
            try:
                datos = json.loads(self.ruta_memoria.read_bytes().decode("utf-8"))
                break
            except (OSError, ValueError):
                time.sleep(0.05)
        if isinstance(datos, dict):
            datos = datos.get("memoria_musical", datos)
        if not isinstance(datos, dict):
            return {}, set()
        estado = datos.get("estado_reproductor")
        canciones = datos.get("canciones")
        estado = estado if isinstance(estado, dict) else {}
        claves = set(canciones) if isinstance(canciones, dict) else set()
        self._memo_cache = (llave, estado, claves)
        return estado, claves
    def _protegidos(self, rapido: bool = False, historial: Optional[bool] = None) -> set:
        """Claves de los archivos que NO se pueden tocar ahora mismo."""
        historial = self.cfg.proteger_historial if historial is None else historial
        claves: set = set()
        rep = self._rep
        if rep is not None:
            try:  # lecturas de atributos públicos, sin tomar ningún lock
                actual = getattr(rep, "cancion_actual", None)
                if actual:
                    claves.add(_clave(actual))
                for p in list(getattr(rep, "cola", None) or ()):
                    claves.add(_clave(p))
                if historial:
                    for p in list(getattr(rep, "historial", None) or ()):
                        claves.add(_clave(p))
            except Exception as e:
                self._log.debug(f"No se pudo leer el estado del reproductor: {e}")
        elif not rapido:
            estado, _ = self._datos_memoria_json()
            if isinstance(estado.get("cancion_actual"), str):
                claves.add(_clave(estado["cancion_actual"]))
            for campo in (("cola", "historial") if historial else ("cola",)):
                for p in estado.get(campo, []) if isinstance(estado.get(campo), list) else []:
                    if isinstance(p, str):
                        claves.add(_clave(p))
        return claves
    def _claves_memoria(self) -> set:
        rep = self._rep
        if rep is not None:
            try:
                return set(list((getattr(rep, "memoria_musical", None) or {}).get("canciones", {})))
            except Exception:
                return set()
        return self._datos_memoria_json()[1]
    def _abiertos_linux(self) -> set:
        t, conjunto = self._snap_abiertos
        if time.monotonic() - t < 2.0:
            return conjunto
        base, nuevo = str(self.carpeta) + os.sep, set()
        try:
            for pid_dir in os.scandir("/proc"):
                if not pid_dir.name.isdigit():
                    continue
                try:
                    for fd in os.scandir(f"/proc/{pid_dir.name}/fd"):
                        try:
                            destino = os.readlink(fd.path)
                        except OSError:
                            continue
                        if destino.startswith(base):
                            nuevo.add(destino)
                except OSError:
                    continue
        except OSError:
            pass
        self._snap_abiertos = (time.monotonic(), nuevo)
        return nuevo
    def _abierto_por_otro(self, ruta: Path) -> bool:
        """Bloqueo a nivel de sistema operativo (segunda barrera)."""
        try:
            if plataforma.ES_WINDOWS:
                try:
                    os.rename(ruta, ruta)   # no-op; falla con PermissionError si está abierto
                except PermissionError:
                    return True
                except OSError:
                    return False
                return False
            if os.path.isdir("/proc/self/fd"):
                return os.path.realpath(ruta) in self._abiertos_linux()
        except Exception:
            return False
        return False
    def _apto(self, ruta: Path):
        if _clave(ruta) in self._protegidos():
            return False, "en uso por el reproductor (actual, cola o historial)"
        if self._abierto_por_otro(ruta):
            return False, "abierto por el sistema o por otro proceso"
        return True, ""
    def _dentro_biblioteca(self, ruta: Path) -> bool:
        try:
            return ruta.parent.resolve() == self.carpeta and not ruta.is_symlink()
        except OSError:
            return False
    def _es_manual(self, e: dict) -> bool:
        return self._restaurados.get(e["clave"]) == list(e["fp"])
    @staticmethod
    def _fp_actual(ruta: Path):
        try:
            st = ruta.stat()
            return (st.st_size, st.st_mtime_ns)
        except OSError:
            return None
    def _cuando_estable(self, firma) -> Optional[float]:
        """Si el archivo más reciente aún no es estable, el momento (monótono) en que lo será; None si todo está quieto."""
        if not firma:
            return None
        ahora_ns = time.time_ns()
        mas_reciente = max(m for _nombre, _tam, m in firma)
        restante_ns = self.cfg.estabilidad_segundos * 1e9 - (ahora_ns - mas_reciente)
        return time.monotonic() + restante_ns / 1e9 + 0.5 if restante_ns > 0 else None

    def _firma(self):
        try:
            with os.scandir(self.carpeta) as it:
                return tuple(sorted((e.name, e.stat(follow_symlinks=False).st_size,
                                     e.stat(follow_symlinks=False).st_mtime_ns)
                                    for e in it if e.is_file(follow_symlinks=False)))
        except OSError:
            return None
    def _inventario(self):
        try:
            with os.scandir(self.carpeta) as it:
                crudos = sorted((e for e in it if e.is_file(follow_symlinks=False)),
                                key=lambda e: e.name.casefold())
        except OSError:
            return None
        ahora_ns, salida = time.time_ns(), []
        for e in crudos:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            ruta = Path(e.path)
            ext = ruta.suffix.lower()
            clase = ("temporal" if ext in TEMPORALES else
                     "soportado" if ext in self._ext_ok else
                     "no_compatible" if ext in NO_COMPATIBLES else "otro")
            edad = (ahora_ns - st.st_mtime_ns) / 1e9
            salida.append({"ruta": ruta, "nombre": e.name, "ext": ext, "clase": clase,
                           "size": st.st_size, "fp": (st.st_size, st.st_mtime_ns),
                           "clave": _clave(ruta),
                           "estable": not (0 <= edad < self.cfg.estabilidad_segundos)})
        return salida
    def _verificacion_profunda(self, ruta: Path, size: int):
        if self._profunda_desactivada or getattr(sys, "frozen", False) or not sys.executable:
            return "inconcluso", "verificación profunda no disponible"
        completa = size <= self.cfg.max_bytes_decodificacion_completa
        env = dict(os.environ, SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1")
        extra = opciones_proceso()
        try:
            proc = subprocess.Popen(
                [sys.executable, "-c", _SCRIPT_VERIFICACION, str(ruta), "1" if completa else "0"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, env=env, cwd=str(self.dir_datos), **extra)
        except OSError as e:
            return "inconcluso", f"no se pudo lanzar el verificador: {e}"
        self._proc = proc
        limite = time.monotonic() + self.cfg.timeout_verificacion
        try:
            while True:
                try:
                    salida, _err = proc.communicate(timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    if self._stop.is_set() or time.monotonic() > limite:
                        proc.kill()
                        proc.communicate()
                        return "inconcluso", "tiempo agotado o supervisor detenido"
        finally:
            self._proc = None
        lineas = [l.strip() for l in (salida or "").splitlines() if l.strip()]
        for l in reversed(lineas):
            if l.startswith("{"):
                try:
                    d = json.loads(l)
                except ValueError:
                    continue
                estado = d.get("estado") if d.get("estado") in ("ok", "advertencia", "danado", "inconcluso") else "inconcluso"
                return estado, str(d.get("detalle", ""))
        if "INIT_OK" in lineas:
            return "danado", f"el decodificador terminó de forma anómala (código {proc.returncode})"
        return "inconcluso", "el verificador no devolvió resultado"
    def _verificar(self, e: dict) -> Optional[dict]:
        ruta = e["ruta"]
        try:
            with ruta.open("rb") as f:
                estado, detalles = validar_estructura(f, e["size"], e["ext"], self.cfg.tamano_minimo_bytes)
        except OSError as ex:
            return {"estado": "inconcluso", "detalles": [f"no se pudo leer: {ex}"]}
        if estado != "danado" and self.cfg.verificacion_profunda and not self._profunda_desactivada:
            time.sleep(self.cfg.pausa_entre_verificaciones)
            pe, pd = self._verificacion_profunda(ruta, e["size"])
            if pd.startswith("mixer no disponible"):
                self._profunda_desactivada = True
                self._log.info("pygame/mixer no disponible para el verificador: verificación profunda desactivada.")
            elif pe == "danado":
                estado = "danado"
                detalles.append(pd)
            elif pe == "advertencia":
                estado = "advertencia" if estado == "ok" else estado
                detalles.append(pd)
        # Descartar si el archivo cambió o pasó a estar en uso durante el análisis.
        if self._fp_actual(ruta) != tuple(e["fp"]) or e["clave"] in self._protegidos(rapido=True):
            return None
        return {"estado": estado, "detalles": detalles, "comprobado": int(time.time())}
    def _calcular_hash(self, e: dict) -> Optional[str]:
        h, n = hashlib.sha256(), 0
        try:
            with e["ruta"].open("rb") as f:
                while True:
                    if self._stop.is_set():
                        return None
                    bloque = f.read(1 << 20)
                    if not bloque:
                        break
                    h.update(bloque)
                    n += 1
                    if n % 8 == 0 and e["clave"] in self._protegidos(rapido=True):
                        return None
                    time.sleep(0.002)
        except OSError:
            return None
        if self._fp_actual(e["ruta"]) != tuple(e["fp"]) or e["clave"] in self._protegidos(rapido=True):
            return None
        return h.hexdigest()
    def _obtener_hash(self, e: dict) -> Optional[str]:
        c = self._cache.get(e["clave"])
        vigente = bool(c and c["fp"] == list(e["fp"]))
        if vigente and c.get("sha256"):
            return c["sha256"]          # un archivo en uso solo aporta su hash ya guardado
        if not e["estable"] or not self._apto(e["ruta"])[0]:
            return None
        h = self._calcular_hash(e)
        if h:
            if vigente:
                c["sha256"] = h
            else:
                self._cache[e["clave"]] = {"fp": list(e["fp"]), "salud": None, "sha256": h}
        return h
    def _vigente(self, entrada: dict) -> bool:
        return not (entrada.get("restaurado") or entrada.get("purgado") or entrada.get("eliminado") or entrada.get("perdido"))
    def _ruta_en_cuarentena(self, entrada: dict) -> Optional[Path]:
        try:
            ruta = (self.dir_cuarentena / entrada["ruta_cuarentena"]).resolve()
            ruta.relative_to(self.dir_cuarentena.resolve())
            return ruta
        except (KeyError, ValueError, OSError, TypeError):
            return None
    @staticmethod
    def _destino_unico(sub: Path, nombre: str) -> Path:
        base = f"{time.strftime('%Y%m%d-%H%M%S')}_{Path(nombre).name}"
        destino, n = sub / base, 1
        while destino.exists():
            n += 1
            destino = sub / f"{Path(base).stem}~{n}{Path(base).suffix}"
        return destino
    @staticmethod
    def _copiar_y_borrar(origen: Path, destino: Path) -> bool:
        try:
            shutil.copy2(origen, destino)
            if destino.stat().st_size != origen.stat().st_size:
                destino.unlink()
                return False
            try:
                origen.unlink()
            except OSError:
                destino.unlink()
                return False
            return True
        except OSError:
            return False
    def _guardar_manifiesto(self) -> None:
        _escribir_json(self.dir_cuarentena / self.ARCHIVO_MANIFIESTO,
                       {"version": 1, "entradas": self._manifiesto})
    def _mover_a_cuarentena(self, ruta: Path, categoria: str, motivo: str, extra: Optional[dict] = None,
                            nombre_destino: Optional[str] = None, proteger_historial: Optional[bool] = None):
        with self._mutex:
            clave = _clave(ruta)
            if clave in self._protegidos(historial=proteger_historial) or not ruta.is_file() or not self._dentro_biblioteca(ruta):
                return None
            if self._abierto_por_otro(ruta):
                return None
            try:
                tam = ruta.stat().st_size
                sub = self.dir_cuarentena / categoria
                sub.mkdir(parents=True, exist_ok=True)
                destino = self._destino_unico(sub, nombre_destino or ruta.name)
            except OSError as e:
                self._log.warning(f"No se pudo preparar la cuarentena: {e}")
                return None
            try:
                os.replace(ruta, destino)
            except PermissionError:
                self._log.info(f"Omitido (el sistema lo mantiene en uso): {ruta.name}")
                return None
            except OSError:
                if not self._copiar_y_borrar(ruta, destino):
                    self._log.warning(f"No se pudo mover a cuarentena: {ruta.name}")
                    return None
            # Última barrera: si el reproductor lo eligió justo ahora, se devuelve a su sitio.
            if clave in self._protegidos(historial=proteger_historial):
                try:
                    if not ruta.exists():
                        os.replace(destino, ruta)
                        self._log.warning(f"Reproductor y supervisor coincidieron en {ruta.name}: restaurado.")
                        return None
                except OSError:
                    pass
            entrada = {"id": uuid.uuid4().hex[:8], "nombre": ruta.name, "categoria": categoria,
                       "ruta_cuarentena": f"{categoria}/{destino.name}", "motivo": motivo,
                       "tamano": tam, "ts": time.time(), "fecha": _iso(), **(extra or {})}
            self._manifiesto.append(entrada)
            self._guardar_manifiesto()
            self._cache.pop(clave, None)
            self._log.info(f"→ cuarentena/{categoria}: {ruta.name} ({motivo})")
            return entrada
    def mover_a_papelera(self, ruta, motivo: str = "orden del usuario") -> Optional[dict]:
        """Papelera: aparta una canción que el usuario mandó borrar a cuarentena/papelera/."""
        ruta = Path(ruta)
        if not ruta.is_absolute():
            ruta = self.carpeta / ruta
        return self._mover_a_cuarentena(ruta, "papelera", motivo, proteger_historial=False)
    def listar_cuarentena(self) -> list:
        with self._mutex:
            return [dict(e) for e in self._manifiesto if self._vigente(e)]
    def restaurar_de_cuarentena(self, id_o_nombre: str) -> bool:
        """Devuelve un archivo a la biblioteca. Queda exento de nuevas acciones mientras no cambie."""
        q = str(id_o_nombre or "").strip().casefold()
        if q.startswith("x:"):
            from utilidades import explorador_archivos as ex
            e = next((a for a in self.archivos_borrados() if a["id"].casefold() == q), None)
            if e is not None:
                ex.devolver_de_papelera(self._base(), e)
            return e is not None
        with self._mutex:
            entrada = next((e for e in reversed(self._manifiesto)
                            if self._vigente(e) and q in (str(e.get("id", "")).casefold(),
                                                          str(e.get("nombre", "")).casefold())), None)
            origen = self._ruta_en_cuarentena(entrada) if entrada else None
            if origen is None or not origen.is_file():
                return False
            nombre = Path(entrada.get("nombre_restaurar") or entrada["nombre"]).name   # solo el nombre
            destino, n = self.carpeta / nombre, 0
            while destino.exists():
                n += 1
                destino = self.carpeta / f"{Path(nombre).stem} (restaurado {n}){Path(nombre).suffix}"
            try:
                os.replace(origen, destino)
            except OSError:
                if not self._copiar_y_borrar(origen, destino):
                    return False
            entrada["restaurado"] = _iso()
            fp = self._fp_actual(destino)
            if fp:
                self._restaurados[_clave(destino)] = list(fp)
            self._guardar_manifiesto()
            self._guardar_estado()
            self._log.info(f"Restaurado: {destino.name}")
            return True
    def _buscar_ffmpeg(self) -> Optional[str]:
        """FFmpeg es opcional: config > modelos/ del proyecto > PATH. Se busca una vez (audio/formatos.py)."""
        if self._ffmpeg_buscado:
            return self._ffmpeg
        self._ffmpeg_buscado = True
        self._ffmpeg = buscar_ffmpeg(self.cfg.ruta_ffmpeg, self.carpeta.parent / "modelos")
        if self._ffmpeg:
            self._log.info(f"FFmpeg disponible para reparar archivos: {self._ffmpeg}")
        else:
            self._log.info("FFmpeg no disponible: los adulterados no compatibles solo se corrigen y se apartan.")
        return self._ffmpeg

    def _contenido_de(self, e: dict) -> Optional[dict]:
        """Diagnóstico de extensión (con caché por huella). None = coherente o desconocido."""
        guardado = self._contenido.get(e["clave"])
        if guardado and guardado[0] == tuple(e["fp"]):
            return guardado[1]
        try:
            with e["ruta"].open("rb") as f:
                diag = diagnosticar_extension(e["ext"], identificar_contenido(f, e["size"]))
        except OSError:
            return None
        self._contenido[e["clave"]] = (tuple(e["fp"]), diag)
        return diag
    @staticmethod
    def _nombre_libre(carpeta: Path, base: str, ext: str) -> Path:
        destino, n = carpeta / f"{base}{ext}", 1
        while destino.exists():
            destino = carpeta / f"{base} (reparado{'' if n == 1 else ' ' + str(n)}){ext}"
            n += 1
        return destino
    def _convertir_a_mp3(self, ffmpeg: str, origen: Path, destino: Path, tolerante: bool = False) -> bool:
        cmd = comando_mp3(ffmpeg, origen, destino, tolerante)
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE, text=True, **opciones_proceso())
        except OSError as ex:
            self._log.warning(f"No se pudo lanzar FFmpeg: {ex}")
            return False
        self._proc = proc
        limite = time.monotonic() + self.cfg.timeout_conversion
        try:
            while True:
                try:
                    _, err = proc.communicate(timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    self._latido()
                    if self._stop.is_set() or time.monotonic() > limite:
                        proc.kill()
                        proc.communicate()
                        return False
        finally:
            self._proc = None
        if proc.returncode != 0 and not (tolerante and destino.is_file()):
            self._log.warning(f"FFmpeg no pudo convertir {origen.name}: {(err or '').strip()[:160]}")
            return False
        try:
            size = destino.stat().st_size
            with destino.open("rb") as f:
                estado, _ = validar_estructura(f, size, ".mp3", self.cfg.tamano_minimo_bytes)
            if size <= 1024 or estado == "danado":
                return False
        except OSError:
            return False
        if self.cfg.verificar_duracion:
            antes, despues = self._duracion(origen), self._duracion(destino)
            if antes and despues and despues < antes * 0.9:
                self._log.warning(f"Conversión incompleta de {origen.name}: {despues:.0f}s de {antes:.0f}s")
                return False
        return True
    def _duracion(self, ruta: Path) -> Optional[float]:
        """Duración en segundos, medida con el mismo FFmpeg (utilidades/duracion.py). None si no se puede medir."""
        return _medir_duracion(ruta, self._ffmpeg) if self._ffmpeg else None

    def _hay_espacio(self, necesario: int) -> bool:
        try:
            libre = shutil.disk_usage(self.carpeta).free
        except OSError:
            return True
        return libre - necesario > self.cfg.espacio_minimo_mb * 1024 * 1024
    def podar_historial(self, dias: float = 60, maximo: int = 100) -> int:
        """El manifiesto guarda también lo que ya se borró o se restauró: es historia, y crecía sin fin (se lee y se
        escribe entero en cada revisión). Conserva TODO lo que sigue en cuarentena o en la papelera, y de la historia
        solo lo de los últimos «dias» días, como mucho «maximo» entradas. Devuelve cuántas quitó."""
        limite = time.time() - float(dias) * 86400

        def cuando(e):
            for clave in ("eliminado", "restaurado", "purgado", "perdido"):
                try:
                    return datetime.fromisoformat(str(e[clave])).timestamp()
                except (KeyError, ValueError, TypeError):
                    continue
            return float(e.get("ts", 0) or 0)

        with self._mutex:
            vigentes = [e for e in self._manifiesto if self._vigente(e)]
            historia = sorted((e for e in self._manifiesto if not self._vigente(e)), key=cuando)
            historia = [e for e in historia if cuando(e) >= limite][-int(maximo):] if maximo > 0 else []
            quitadas = len(self._manifiesto) - len(vigentes) - len(historia)
            if quitadas:
                guardar = set(map(id, vigentes + historia))
                self._manifiesto = [e for e in self._manifiesto if id(e) in guardar]
                self._guardar_manifiesto()
                self._log.info(f"Historial de la cuarentena podado: {quitadas} entradas antiguas.")
        return quitadas

    def _mantenimiento(self) -> None:
        """Al arrancar: borra temporales huérfanos y marca entradas cuyo archivo ya no existe."""
        temporal = self.dir_cuarentena / "_temporal"
        if temporal.is_dir():
            for f in temporal.iterdir():
                try:
                    f.unlink()
                    self._log.info(f"Temporal huérfano eliminado: {f.name}")
                except OSError:
                    pass
        with self._mutex:
            perdidos = 0
            for e in self._manifiesto:
                ruta = self._ruta_en_cuarentena(e) if self._vigente(e) else None
                if self._vigente(e) and (ruta is None or not ruta.is_file()):
                    e["perdido"] = _iso()
                    perdidos += 1
            if perdidos:
                self._guardar_manifiesto()
                self._log.warning(f"{perdidos} entradas de la cuarentena sin archivo: marcadas como perdidas.")
    def _reparar(self, e: dict, d: dict) -> Optional[dict]:
        """Corrige un archivo adulterado. Nunca toca archivos en uso ni borra nada."""
        ruta = e["ruta"]
        if self._stop.is_set() or (self._rep is not None and getattr(self._rep, "cerrado", False)):
            return None
        if not self._apto(ruta)[0] or self._fp_actual(ruta) != tuple(e["fp"]):
            return None
        base, desc = ruta.stem, d["descripcion"]
        if d["compatible"]:
            with self._mutex:
                if _clave(ruta) in self._protegidos() or self._abierto_por_otro(ruta):
                    return None
                destino = self._nombre_libre(self.carpeta, base, d["ext_correcta"])
                try:
                    os.replace(ruta, destino)
                except OSError as ex:
                    self._log.warning(f"No se pudo corregir la extensión de {ruta.name}: {ex}")
                    return None
            self._log.info(f"Reparado: {ruta.name} → {destino.name} (era {desc})")
            return {"accion": "extension_corregida", "archivo": e["nombre"], "nuevo": destino.name,
                    "motivo": f"era {desc} con extensión {d['ext_actual']}"}
        nombre_real = base + d["ext_correcta"]
        info = {"tipo_real": d["real"], "contenido": desc, "nombre_restaurar": nombre_real}
        if not d["audio"]:
            r = self._mover_a_cuarentena(ruta, "danados", f"{desc} con extensión {d['ext_actual']}: no tiene audio",
                                         {**info, "irreparable": True}, nombre_destino=nombre_real)
            return r and {"accion": "cuarentena", "archivo": e["nombre"], "motivo": r["motivo"]}
        convertido = None
        ffmpeg = self._buscar_ffmpeg()
        if not ffmpeg:                            # sin él no se puede convertir: la canción se queda donde está
            self._sin_arreglo[e["clave"]] = tuple(e["fp"])
            self._log.warning(f"{ruta.name}: {desc}. Hace falta FFmpeg para convertirlo; no se mueve.")
            return None
        if ffmpeg and not self._hay_espacio(e["size"] * 3):
            self._log.warning(f"Espacio en disco insuficiente: no se convierte {ruta.name}.")
            return None
        if ffmpeg:
            temporal = self.dir_cuarentena / "_temporal"
            temporal.mkdir(parents=True, exist_ok=True)
            tmp = temporal / f"{uuid.uuid4().hex}.mp3"
            if self._convertir_a_mp3(ffmpeg, ruta, tmp):
                convertido = tmp
            else:
                tmp.unlink(missing_ok=True)
                if d.get("coherente"):            # bien nombrada pero no se pudo convertir: no se aparta
                    self._sin_arreglo[e["clave"]] = tuple(e["fp"])
                    return None
        def descartar():
            if convertido is not None:
                convertido.unlink(missing_ok=True)
        if self._stop.is_set() or self._fp_actual(ruta) != tuple(e["fp"]) or not self._apto(ruta)[0]:
            descartar()
            return None
        motivo = (f"{desc}: formato que no puedo reproducir; convertido a MP3" if d.get("coherente") else
                  f"{desc} con extensión {d['ext_actual']}" +
                  ("; convertido a MP3" if convertido else "; sin FFmpeg para convertirlo"))
        r = self._mover_a_cuarentena(ruta, "adulterados", motivo, {**info, "reparado": False, "coherente": bool(d.get("coherente"))},
                                     nombre_destino=nombre_real)
        if not r:
            descartar()
            return None
        if convertido is None:
            return {"accion": "cuarentena", "archivo": e["nombre"], "motivo": motivo}
        destino = ruta if ruta.suffix.lower() == ".mp3" and not ruta.exists() else \
            self._nombre_libre(self.carpeta, base, ".mp3")
        try:
            os.replace(convertido, destino)
        except OSError:
            if not self._copiar_y_borrar(convertido, destino):
                descartar()
                return {"accion": "cuarentena", "archivo": e["nombre"], "motivo": motivo}
        with self._mutex:
            r["reparado"], r["reparado_como"] = True, destino.name
            self._guardar_manifiesto()
        self._log.info(f"Reparado: {e['nombre']} convertido a MP3 real → {destino.name}")
        return {"accion": "convertido", "archivo": e["nombre"], "nuevo": destino.name, "motivo": motivo}
    def _es_unica_copia(self, entrada: dict) -> bool:
        """True si el original apartado es lo único que queda de esa canción: su MP3 ya no está en la biblioteca."""
        if entrada.get("categoria") not in ("adulterados", "danados") or not entrada.get("reparado"):
            return False
        return not (self.carpeta / str(entrada.get("reparado_como") or "")).is_file()
    def unicas_copias(self) -> list:
        """Canciones que solo existen en la cuarentena (se pueden rescatar)."""
        with self._mutex:
            return [e.get("nombre") for e in self._manifiesto if self._vigente(e) and self._es_unica_copia(e)]
    def rescatar_unicas(self, ids=None) -> int:
        """Pide devolver a la biblioteca, en MP3, las canciones que solo quedan en la cuarentena. Devuelve cuántas son."""
        with self._mutex:
            n = sum(1 for e in self._manifiesto if self._vigente(e) and self._es_unica_copia(e) and (ids is None or e.get("id") in ids))
        if n and self._buscar_ffmpeg():
            self._rescate_ids = None if ids is None else set(ids)
            self._rescate, self._solicitud = True, True
            self._wake.set()
            return n
        return -n
    def _rescatar_pendientes(self) -> list:
        """Unas pocas por vuelta, hasta acabar. El original sigue en la cuarentena: nada se pierde si algo falla."""
        if not self._rescate or not self._buscar_ffmpeg():
            return []
        with self._mutex:
            faltan = [e for e in self._manifiesto if self._vigente(e) and self._es_unica_copia(e) and not e.get("rescate_fallido")
                      and (self._rescate_ids is None or e.get("id") in self._rescate_ids)]
        hechas = []
        for e in faltan[:self.cfg.max_conversiones_por_ciclo]:
            origen = self._ruta_en_cuarentena(e)
            if self._stop.is_set() or origen is None or not origen.is_file() or not self._hay_espacio(origen.stat().st_size * 3):
                break
            temporal = self.dir_cuarentena / "_temporal"
            temporal.mkdir(parents=True, exist_ok=True)
            tmp = temporal / f"{uuid.uuid4().hex}.mp3"
            if self._convertir_a_mp3(self._ffmpeg, origen, tmp):
                destino = self._nombre_libre(self.carpeta, Path(str(e.get("reparado_como") or e["nombre"])).stem, ".mp3")
                if self._copiar_y_borrar(tmp, destino):
                    with self._mutex:
                        e["reparado_como"], e["ts"] = destino.name, time.time()     # el plazo de borrado empieza de nuevo
                        self._guardar_manifiesto()
                    self._log.info(f"Rescatada de la cuarentena: {destino.name}")
                    hechas.append({"accion": "rescatada", "archivo": e["nombre"], "nuevo": destino.name,
                                   "motivo": "su MP3 ya no estaba en la biblioteca"})
                    continue
            tmp.unlink(missing_ok=True)
            if self._stop.is_set():
                break
            with self._mutex:
                e["rescate_fallido"] = _iso()
                self._guardar_manifiesto()
        sin_espacio = bool(faltan) and not hechas and not any(e.get("rescate_fallido") for e in faltan)
        self._rescate = self._solicitud = len(faltan) > self.cfg.max_conversiones_por_ciclo and not sin_espacio
        return hechas
    # ------------------------------------------------------------ vía «dañada»: salvar lo que aún suena
    def _recuperar(self, e: dict, salud: dict) -> Optional[dict]:
        """Vuelve a grabar la parte legible en un MP3 sano. El original dañado va a la cuarentena. None si no hay nada que salvar."""
        ruta, ffmpeg = e["ruta"], self._buscar_ffmpeg()
        if not self.cfg.recuperar_danados or not ffmpeg or not self._hay_espacio(e["size"] * 3):
            return None
        temporal = self.dir_cuarentena / "_temporal"
        temporal.mkdir(parents=True, exist_ok=True)
        tmp = temporal / f"{uuid.uuid4().hex}.mp3"
        prometida, revisar = self._duracion(ruta), self.cfg.verificar_duracion
        self.cfg.verificar_duracion = False                       # aquí sí se espera que dure menos
        try:
            hecho = self._convertir_a_mp3(ffmpeg, ruta, tmp, tolerante=True)
        finally:
            self.cfg.verificar_duracion = revisar
        dura = self._duracion(tmp) if hecho else None
        if not dura or dura < self.cfg.segundos_minimos_recuperados or self._fp_actual(ruta) != tuple(e["fp"]):
            tmp.unlink(missing_ok=True)
            return None
        falta = bool(prometida and dura < prometida * 0.95)
        detalle = "; ".join(salud["detalles"]) or "dañado"
        r = self._mover_a_cuarentena(ruta, "danados", detalle, {"reparado": False})
        if not r:
            tmp.unlink(missing_ok=True)
            return None
        destino = self._nombre_libre(self.carpeta, ruta.stem, ".mp3")
        if not self._copiar_y_borrar(tmp, destino):
            self.restaurar_de_cuarentena(r["id"])
            return None
        with self._mutex:
            r["reparado"], r["reparado_como"] = True, destino.name
            self._guardar_manifiesto()
        suena = f"{int(dura // 60)}:{int(dura % 60):02d}"
        self._log.info(f"Recuperada: {ruta.name} ({suena}{', incompleta' if falta else ''})")
        return {"accion": "recuperada", "archivo": e["nombre"], "nuevo": destino.name, "incompleta": falta,
                "motivo": f"{detalle}; salvé {suena}" + (f" de {int(prometida // 60)}:{int(prometida % 60):02d}" if falta else "")}
    # ------------------------------------------------------------ vía «nombre»: Artista - Canción
    def _etiqueta(self, ruta: Path):
        """(artista, título) escritos dentro del archivo, o None."""
        ffmpeg = self._buscar_ffmpeg()
        ffprobe = Path(ffmpeg).with_name("ffprobe" + Path(ffmpeg).suffix) if ffmpeg else None
        if ffprobe is None or not ffprobe.is_file():
            return None
        extra = opciones_proceso()
        try:
            r = subprocess.run([str(ffprobe), "-v", "error", "-show_entries", "format_tags=artist,title", "-of", "json", str(ruta)],
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15, **extra)
            t = {k.lower(): str(v).strip() for k, v in json.loads(r.stdout or "{}").get("format", {}).get("tags", {}).items()}
            return (t["artist"], t["title"]) if t.get("artist") and t.get("title") else None
        except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
            return None
    def _guardar_nombres(self) -> None:
        self._nombres["hechos"] = self._nombres.get("hechos", [])[-1000:]
        self._nombres["respetar"] = self._nombres.get("respetar", [])[-1000:]
        _escribir_json(self.dir_datos / self.ARCHIVO_NOMBRES, self._nombres)
    def respetar_nombre(self, nombre: str) -> None:
        """Un nombre que eligió el usuario: no se vuelve a cambiar."""
        with self._mutex:
            lista = self._nombres.setdefault("respetar", [])
            if nombre not in lista:
                lista.append(nombre)
                self._guardar_nombres()
    def _estandarizar_nombres(self) -> list:
        from audio.nombres import artistas_de, estandar, trocear
        with self._mutex:
            respetar = set(self._nombres.get("respetar", []))         # lo que el usuario dejó como está; el resto se revisa
            apartados = [str(e.get("nombre", "")) for e in self._manifiesto]
        inv = [e for e in (self._inventario() or []) if e["clase"] == "soportado"]
        pendientes = [e for e in inv if e["nombre"] not in respetar and e["estable"] and not self._es_manual(e)]
        if not pendientes:
            return []
        conocidos = {Path(n).stem for n in [*apartados, *(e["nombre"] for e in inv)]}
        artistas, hechas, cambiado = artistas_de(sorted(conocidos)), [], False
        for e in pendientes:
            if self._stop.is_set():
                break
            ruta = e["ruta"]
            etiqueta = self._etiqueta(ruta) if len(trocear(ruta.stem)) < 2 else None
            nuevo = estandar(ruta.stem, artistas, etiqueta) + ruta.suffix.lower()
            if nuevo == ruta.name:
                continue
            destino = ruta.with_name(nuevo)
            if destino.exists() and nuevo.casefold() != ruta.name.casefold():
                # Ya hay una con ese nombre. Si es la misma canción («… - copia»), la copia sale de la biblioteca
                # (a cuarentena, recuperable); si es otra versión, se queda como está.
                if self._misma_cancion(ruta, destino):
                    self._fase = f"apartando la copia {ruta.name[:50]}"
                    r = self._mover_a_cuarentena(ruta, "duplicados", f"copia de {destino.name}", {"conservado": destino.name})
                    if r:
                        self._heredar_aprendizaje(ruta, destino)
                        hechas.append({"accion": "cuarentena", "archivo": ruta.name, "motivo": r["motivo"]})
                continue
            if not self._renombrar(ruta, destino):
                continue                                          # está sonando: se hará en otra vuelta
            hechas.append({"accion": "renombrada", "archivo": ruta.name, "nuevo": nuevo, "motivo": "nombre estándar"})
            with self._mutex:
                self._nombres.setdefault("hechos", []).append({"de": ruta.name, "a": nuevo, "fecha": _iso()})
                cambiado = True
        if cambiado:
            with self._mutex:
                self._guardar_nombres()
        return hechas
    def _heredar_aprendizaje(self, quitada: Path, conservada: Path) -> None:
        """Lo que el reproductor aprendió de la copia apartada (escuchas, ♥) pasa a la canción que se queda."""
        fusionar = getattr(self._rep, "fusionar_aprendizaje", None)
        if not callable(fusionar):
            return
        try:
            if fusionar(quitada, conservada):
                self._log.info(f"Lo aprendido de {quitada.name} pasa a {conservada.name}.")
        except Exception as ex:
            self._log.warning(f"No se pudo pasar lo aprendido de {quitada.name}: {ex}")
    def _misma_cancion(self, a: Path, b: Path) -> bool:
        """True si dos archivos son la misma canción: el mismo contenido o, con FFmpeg, la misma duración (±2 s)."""
        try:
            if a.stat().st_size == b.stat().st_size:
                ha = self._huella(a)
                if ha and ha == self._huella(b):
                    return True
        except OSError:
            return False
        self._buscar_ffmpeg()
        da, db = self._duracion(a), self._duracion(b)
        return bool(da and db and abs(da - db) <= 2.0)
    def _renombrar(self, ruta: Path, destino: Path) -> bool:
        """Cambia el nombre en el disco y en todo lo que lo recuerda. No toca la canción que suena."""
        clave, nueva = _clave(ruta), _clave(destino)
        if self._abierto_por_otro(ruta):
            return False
        cambiar = getattr(self._rep, "renombrar_cancion", None)
        try:
            if callable(cambiar):
                if not cambiar(ruta, destino):
                    return False
            else:
                if clave in self._protegidos(historial=False):
                    return False
                os.rename(ruta, destino)
        except OSError as ex:
            self._log.warning(f"No se pudo renombrar {ruta.name}: {ex}")
            return False
        with self._mutex:
            for tabla in (self._cache, self._contenido, self._restaurados, self._sin_arreglo):
                if clave in tabla:
                    tabla[nueva] = tabla.pop(clave)
            tocado = False
            for m in self._manifiesto:                            # quién conserva a quién
                for campo in ("reparado_como", "conservado"):
                    if m.get(campo) == ruta.name:
                        m[campo], tocado = destino.name, True
            if tocado:
                self._guardar_manifiesto()
        self._log.info(f"Renombrada: {ruta.name} → {destino.name}")
        if callable(self.al_renombrar):
            try:
                self.al_renombrar(ruta.name, destino.name)
            except Exception as ex:
                self._log.warning(f"No se pudo avisar del nombre nuevo: {ex}")
        return True
    def pedir_nombres(self) -> None:
        """Vuelve a mirar todos los nombres, menos los que eligió el usuario."""
        with self._mutex:
            self._nombres["hechos"] = []
            self._guardar_nombres()
        self.cfg.estandarizar_nombres = True
        self.escanear_ahora()
    def deshacer_nombres(self) -> int:
        """Devuelve los nombres de antes y ya no los vuelve a cambiar. Devuelve cuántos."""
        n = 0
        with self._mutex:
            hechos = list(self._nombres.get("hechos", []))
        quedan = []
        for h in reversed(hechos):
            actual, antes = self.carpeta / h["a"], self.carpeta / h["de"]
            if actual.is_file() and not antes.exists() and self._renombrar(actual, antes):
                n += 1
                self.respetar_nombre(h["de"])
            elif actual.is_file():
                quedan.append(h)
        with self._mutex:
            self._nombres["hechos"] = quedan[::-1]
            self._guardar_nombres()
        return n
    # ------------------------------------------------------------ plazos: nada se borra sin confirmación
    def vencidos(self) -> list:
        """Lo que ya cumplió su plazo en la papelera o la cuarentena y espera que el usuario confirme el borrado."""
        ahora, salida = time.time(), []
        with self._mutex:
            for e in self._manifiesto:
                dias = self._dias_plan(e) if self._vigente(e) else None
                if dias is None or e.get("ts", ahora) + dias * 86400 > ahora:
                    continue
                if e.get("categoria") == "duplicados" and not (self.carpeta / str(e.get("conservado", ""))).is_file():
                    continue
                salida.append(dict(e))
        return salida + [e for e in self.archivos_borrados() if e["dias"] is not None and e["dias"] <= 0]
    def apartados(self) -> list:
        """Todo lo apartado, con lo que la ventana PAPELERA y la voz necesitan saber. Cada cosa lleva UNA sección."""
        from utilidades import explorador_archivos as ex
        ahora, salida = time.time(), []
        with self._mutex:
            for e in self._manifiesto:
                if not self._vigente(e):
                    continue
                dias = self._dias_plan(e)
                salida.append({**e, "unica": self._es_unica_copia(e),
                               "dias": None if dias is None else round((e.get("ts", ahora) + dias * 86400 - ahora) / 86400, 1)})
        salida = [self._con_veredicto(e) for e in salida + self.archivos_borrados()]
        for e in salida:
            e["sola"] = self._sola_copia(e)
            e["seccion"] = ex.seccion_de_papelera(e)
        return sorted(salida, key=lambda x: -x.get("ts", 0))
    def _sola_copia(self, e: dict) -> bool:
        """True si borrarlo lo pierde para siempre: no queda otra copia igual en la biblioteca ni en su carpeta."""
        cat = e.get("categoria")
        if cat in ("papelera", "archivo"):
            return not e.get("copia")                 # lo suyo: sola si no hay otra igual (lo mira _cuidar_papelera)
        if cat == "duplicados":                       # su original ya no está: lo que queda es lo único
            return not (self.carpeta / str(e.get("conservado", ""))).is_file()
        if cat in ("adulterados", "danados"):         # sin reparar, o reparado pero su MP3 ya no está: único
            return not e.get("reparado") or not (self.carpeta / str(e.get("reparado_como") or "")).is_file()
        return True                                   # formato no compatible: no hay otra copia suya
    # ------------------------------------------------------------ la papelera del usuario
    # Lo que usted borra (canciones y cualquier otro archivo de ENTORNO) también lo cuida el supervisor: lleva su plazo, comprueba
    # si está dañado y busca si queda otra copia igual. Así se sabe qué se puede borrar tranquilo y qué se perdería.
    ARCHIVO_PAPELERA = "papelera.json"
    MAXIMO_COMPARAR = 300 * 1024 * 1024
    def _base(self) -> Path:
        return self.dir_datos.parent.parent
    def archivos_borrados(self) -> list:
        """Los archivos y carpetas borrados desde ENTORNO, con la misma forma que el resto. Su id empieza por «x:»."""
        from utilidades import explorador_archivos as ex
        dias = (self.cfg.plan_eliminacion or {}).get("papelera")
        return [{**e, "id": "x:" + e["ruta"].name, "categoria": "archivo", "unica": False, "clase": "carpeta" if e["ruta"].is_dir() else "archivo",
                 "dias": None if dias is None else round((e["ts"] + float(dias) * 86400 - time.time()) / 86400, 1)} for e in ex.en_papelera(self._base())]
    def _huella(self, ruta: Path) -> Optional[str]:
        try:
            h = hashlib.sha256()
            with open(ruta, "rb") as f:
                for bloque in iter(lambda: f.read(1 << 20), b""):
                    if self._stop.is_set():
                        return None
                    h.update(bloque)
            return h.hexdigest()
        except OSError:
            return None
    def _cuidar_papelera(self) -> list:
        """Da un veredicto a lo que aún no lo tiene: {"copia": dónde hay otra igual, "danado": bool}. Vuelve a mirar si la copia se fue."""
        suyos = [(e["id"], self._ruta_en_cuarentena(e), "") for e in self.listar_cuarentena() if e.get("categoria") == "papelera"]
        suyos += [(e["id"], e["ruta"], e.get("origen") or "") for e in self.archivos_borrados()]
        antes, ahora, nuevos = self._veredictos, {}, []
        for ident, ruta, origen in suyos:
            v = antes.get(ident)
            if v and (not v.get("copia") or Path(v["copia"]).is_file()):
                ahora[ident] = v
                continue
            if ruta is None or not ruta.is_file() or self._stop.is_set():
                continue                                          # una carpeta, o ya no está
            tam = ruta.stat().st_size
            carpetas = {self.carpeta, *([Path(origen).parent] if origen else [])}
            iguales = [p for c in carpetas if c.is_dir() for p in c.iterdir() if p.is_file() and p.stat().st_size == tam]
            suya = self._huella(ruta) if iguales and 0 < tam <= self.MAXIMO_COMPARAR else None
            copia = next((str(p) for p in iguales if suya and self._huella(p) == suya), "")
            danado = False
            if ruta.suffix.lower() in REPRODUCIBLES:
                try:
                    with open(ruta, "rb") as f:
                        danado = validar_estructura(f, tam, ruta.suffix.lower(), self.cfg.tamano_minimo_bytes)[0] == "danado"
                except OSError:
                    pass
            ahora[ident] = {"copia": copia, "danado": danado}
            nuevos.append({"accion": "papelera", "archivo": ruta.name, "motivo": "hay otra copia igual" if copia else "dañado" if danado else "sin copia"})
        if ahora != antes:
            self._veredictos = ahora
            _escribir_json(self.dir_datos / self.ARCHIVO_PAPELERA, ahora)
        return nuevos
    def _con_veredicto(self, e: dict) -> dict:
        v = self._veredictos.get(e["id"]) or {}
        copia = v.get("copia") or ""
        return {**e, "copia": Path(copia).name if copia and Path(copia).is_file() else "", "danado": bool(v.get("danado"))}
    def _dias_plan(self, entrada: dict) -> Optional[float]:
        cat = entrada.get("categoria")
        if entrada.get("coherente") or self._es_unica_copia(entrada):
            return None                          # un original sano, o la única copia: nunca se borra solo
        if cat == "adulterados":
            cat = "adulterados_reparados" if entrada.get("reparado") else "adulterados"
        dias = (self.cfg.plan_eliminacion or {}).get(cat)
        return float(dias) if dias is not None else None
    def plan_eliminacion(self) -> list:
        """Cuándo se eliminará cada archivo de la cuarentena (None = nunca automáticamente)."""
        ahora, salida = time.time(), []
        with self._mutex:
            for e in self._manifiesto:
                if not self._vigente(e):
                    continue
                dias = self._dias_plan(e) if self.cfg.eliminacion_automatica else None
                cuando = None if dias is None else e.get("ts", ahora) + dias * 86400
                salida.append({"id": e.get("id"), "nombre": e.get("nombre"), "categoria": e.get("categoria"),
                               "motivo": e.get("motivo"), "en_cuarentena_desde": e.get("fecha"),
                               "eliminar_en": None if cuando is None else
                               datetime.fromtimestamp(cuando).astimezone().isoformat(timespec="minutes"),
                               "dias_restantes": None if cuando is None else max(0.0, round((cuando - ahora) / 86400, 1))})
        return sorted(salida, key=lambda x: (x["dias_restantes"] is None, x["dias_restantes"] or 0))
    def _eliminar_entrada(self, entrada: dict, motivo: str) -> bool:
        ruta = self._ruta_en_cuarentena(entrada)
        if ruta is not None and ruta.is_file():
            try:
                ruta.unlink()
            except OSError as ex:
                self._log.warning(f"No se pudo eliminar {entrada.get('nombre')}: {ex}")
                return False
        entrada["eliminado"], entrada["motivo_eliminacion"] = _iso(), motivo
        self._log.info(f"Eliminado definitivamente ({motivo}): {entrada.get('nombre')}")
        return True
    def _ejecutar_plan_eliminacion(self) -> list:
        if not self.cfg.eliminacion_automatica:
            return []
        ahora, eliminados = time.time(), []
        with self._mutex:
            for e in self._manifiesto:
                dias = self._dias_plan(e) if self._vigente(e) else None
                if dias is None or e.get("ts", ahora) + dias * 86400 > ahora:
                    continue
                # Un duplicado solo se borra si el original conservado sigue en la biblioteca.
                if e.get("categoria") == "duplicados" and not (self.carpeta / str(e.get("conservado", ""))).is_file():
                    continue
                if self._eliminar_entrada(e, f"plan automático ({dias:g} días)"):
                    eliminados.append({"accion": "eliminado", "archivo": e.get("nombre"),
                                       "motivo": f"{e.get('categoria')}: {dias:g} días en cuarentena"})
            if eliminados:
                self._guardar_manifiesto()
        return eliminados
    def eliminar_de_cuarentena(self, ids=None, categorias=None) -> int:
        """Elimina YA de la cuarentena (orden explícita del usuario). Devuelve cuántos. Al vaciarla entera, las canciones
        que solo existen ahí se quedan: para borrar una de esas hay que nombrarla (ids)."""
        from utilidades import explorador_archivos as ex
        suyos = self.archivos_borrados() if ids is not None or not categorias or "papelera" in categorias else []
        n = ex.borrar_de_papelera(self._base(), [e["ruta"] for e in suyos if ids is None or e["id"] in ids])
        with self._mutex:
            for e in self._manifiesto:
                if not self._vigente(e):
                    continue
                if ids is not None and e.get("id") not in ids:
                    continue
                if categorias and e.get("categoria") not in categorias:
                    continue
                if ids is None and self._es_unica_copia(e):
                    continue
                if self._eliminar_entrada(e, "orden del usuario"):
                    n += 1
            if n:
                self._guardar_manifiesto()
        return n
    def _purgar_cuarentena(self) -> None:
        dias = self.cfg.purgar_cuarentena_dias
        if not dias:
            return
        limite = time.time() - dias * 86400
        with self._mutex:
            cambio = False
            for e in self._manifiesto:
                if self._vigente(e) and e.get("ts", time.time()) < limite:
                    ruta = self._ruta_en_cuarentena(e)
                    if ruta is not None and ruta.is_file():
                        try:
                            ruta.unlink()
                        except OSError:
                            continue
                    e["purgado"] = _iso()
                    cambio = True
            if cambio:
                self._guardar_manifiesto()
    def _guardar_estado(self) -> None:
        with self._mutex:
            _escribir_json(self.dir_datos / self.ARCHIVO_ESTADO,
                           {"version": 1, "archivos": self._cache, "restaurados": self._restaurados})
    def _ciclo(self, motivo: str = "periodico", limpiar: Optional[set] = None) -> Optional[dict]:
        if not self._ciclo_lock.acquire(blocking=False):
            return None
        self._fase = "revisando la biblioteca"
        try:
            return self._ciclo_interno(motivo, limpiar)
        finally:
            self._fase = ""
            self._ciclo_lock.release()
    def _salud_de(self, e: dict) -> Optional[dict]:
        c = self._cache.get(e["clave"])
        return c["salud"] if c and c.get("salud") and c["fp"] == list(e["fp"]) else None
    @staticmethod
    def _elegir_conservar(grupo, protegidos, claves_mem, es_manual):
        def llave(e):
            return (e["clave"] not in protegidos, not es_manual(e), e["clave"] not in claves_mem,
                    bool(_RE_COPIA.search(e["ruta"].stem)), len(e["nombre"]), e["fp"][1], e["nombre"].casefold())
        return sorted(grupo, key=llave)[0]
    def _ciclo_interno(self, motivo: str, limpiar: Optional[set] = None) -> Optional[dict]:
        t0 = time.monotonic()
        inv = self._inventario()
        if inv is None:
            self._log.debug("La carpeta de audios no existe todavía.")
            return None
        with self._mutex:
            self._n_ciclos += 1
            n_ciclo = self._n_ciclos
        omitidos, pendientes, acciones = [], [], []
        # 0) Nombres primero: «Artista - Canción» se corrige al entrar, sin esperar a verificar cada canción.
        renombradas = []
        if self.cfg.estandarizar_nombres and self.cfg.modo == "cuarentena" and not limpiar:
            self._fase = "ordenando los nombres"
            renombradas = self._estandarizar_nombres()
            acciones += renombradas
            if renombradas:
                inv = self._inventario() or []           # los nombres cambiaron: el resto del ciclo usa los nuevos
        soportados = [e for e in inv if e["clase"] == "soportado"]
        no_compat = [e for e in inv if e["clase"] == "no_compatible"]
        # 0) Adulterados: el contenido real no coincide con la extensión (p. ej. MP4 llamado .mp3).
        adulterados, reparaciones, claves_adulteradas = [], [], set()
        reparar = self.cfg.reparacion_automatica or bool(limpiar and "adulterados" in limpiar)
        conversiones = 0
        sin_convertir = []
        otros = [e for e in inv if e["clase"] == "otro" and e["ext"] not in AJENAS]
        for e in soportados + no_compat + otros:
            if self._stop.is_set():
                return None
            if self._es_manual(e) or not e["estable"] or not self._apto(e["ruta"])[0]:
                guardado = self._contenido.get(e["clave"])
                if guardado and guardado[1]:
                    claves_adulteradas.add(e["clave"])
                continue
            d = self._contenido_de(e)
            if not d or (e["clase"] == "otro" and (d["video"] or not d["audio"])):
                continue                         # de lo desconocido solo interesa lo que por dentro es una canción
            if self._sin_arreglo.get(e["clave"]) == tuple(e["fp"]):
                sin_convertir.append(e["nombre"])   # ya se intentó y no se pudo: no se repite en cada vuelta
                continue
            claves_adulteradas.add(e["clave"])
            convierte = not d["compatible"] and d["audio"]
            if reparar and not (convierte and conversiones >= self.cfg.max_conversiones_por_ciclo):
                self._fase = f"{'convirtiendo' if convierte else 'corrigiendo'} {e['nombre'][:50]}"
                self._latido()
                resultado = self._reparar(e, d)
                conversiones += convierte        # cuenta intentos: una conversión fallida también cuesta
                if resultado:
                    reparaciones.append(resultado)
                    acciones.append(resultado)
                    continue
            elif reparar:
                self._solicitud = True           # quedan más por convertir: otra vuelta en seguida, sin esperar 5 minutos
            adulterados.append({"archivo": e["nombre"], "contenido": d["descripcion"],
                                "extension": d["ext_actual"], "extension_correcta": d["ext_correcta"],
                                "reproducible_al_corregir": d["compatible"]})
        self._fase = "devolviendo canciones a la biblioteca" if self._rescate else self._fase
        rescatadas = self._rescatar_pendientes()
        self._fase = "comprobando cada canción"
        reparaciones += rescatadas
        acciones += rescatadas
        if reparaciones:
            inv = self._inventario() or []
            soportados = [e for e in inv if e["clase"] == "soportado"]
            no_compat = [e for e in inv if e["clase"] == "no_compatible"]
        # 1) Salud de cada archivo (los protegidos / en uso ni se abren).
        for e in soportados:
            if self._stop.is_set():
                return None
            self._latido()
            if self._es_manual(e) or e["clave"] in claves_adulteradas:
                continue
            ok, razon = self._apto(e["ruta"])
            if not ok:
                omitidos.append({"archivo": e["nombre"], "motivo": razon})
                continue
            if not e["estable"]:
                pendientes.append(e["nombre"])
                continue
            if self._salud_de(e):
                continue
            salud = self._verificar(e)
            if salud is None or salud["estado"] == "inconcluso":
                continue
            self._cache[e["clave"]] = {"fp": list(e["fp"]), "salud": salud, "sha256": None}
            time.sleep(self.cfg.pausa_entre_archivos)
        danados = [(e, self._salud_de(e)) for e in soportados]
        danados = [(e, s) for e, s in danados if s and s["estado"] == "danado" and not self._es_manual(e)
                   and e["clave"] not in claves_adulteradas]
        advertencias = [{"archivo": e["nombre"], "detalles": s["detalles"]} for e in soportados
                        if (s := self._salud_de(e)) and s["estado"] == "advertencia"]
        claves_danadas = {e["clave"] for e, _ in danados}
        # 2) Duplicados exactos (tamaño -> SHA-256). Los dañados ya se tratan aparte.
        por_tam = defaultdict(list)
        for e in soportados:
            if e["size"] > 0 and e["clave"] not in claves_danadas and e["clave"] not in claves_adulteradas:
                por_tam[e["size"]].append(e)
        por_hash = defaultdict(list)
        for grupo in por_tam.values():
            if len(grupo) < 2:
                continue
            for e in grupo:
                if self._stop.is_set():
                    return None
                self._latido()
                h = self._obtener_hash(e)
                if h:
                    por_hash[h].append(e)
                time.sleep(self.cfg.pausa_entre_archivos)
        duplicados = [(h, g) for h, g in por_hash.items() if len(g) > 1]
        # 3) Mismo título en distintos archivos (solo informativo).
        hash_de = {e["clave"]: h for h, g in duplicados for e in g}
        por_titulo = defaultdict(list)
        for e in soportados + no_compat:
            titulo = _texto_busqueda(e["ruta"].stem)
            if titulo:
                por_titulo[titulo].append(e)
        posibles = [[e["nombre"] for e in g] for g in por_titulo.values()
                    if len(g) > 1 and len({hash_de.get(e["clave"], e["clave"]) for e in g}) > 1]
        informe_duplicados = []
        for h, g in duplicados:
            conservar = self._elegir_conservar(g, self._protegidos(), self._claves_memoria(), self._es_manual)
            informe_duplicados.append({"sha256": h, "conservar": conservar["nombre"],
                                       "duplicados": [e["nombre"] for e in g if e is not conservar]})
        # 4) Acciones (modo cuarentena o limpieza pedida; cada una revalida protección y estado).
        sin_arreglo = []
        def mover(cat):
            return cat in limpiar if limpiar else True
        if self.cfg.modo == "cuarentena" or limpiar:
            for e, s in (danados if mover("danados") else []):
                if self._stop.is_set():
                    return None
                if not e["estable"] or not self._apto(e["ruta"])[0] or self._fp_actual(e["ruta"]) != tuple(e["fp"]):
                    continue
                confirmado = self._verificar(e)          # segunda comprobación independiente
                if confirmado and confirmado["estado"] == "danado":
                    self._fase = f"intentando salvar {e['nombre'][:50]}"
                    salvada = self._recuperar(e, confirmado)
                    if salvada:
                        acciones.append(salvada)
                        reparaciones.append(salvada)
                        continue
                    r = self._mover_a_cuarentena(e["ruta"], "danados", "; ".join(confirmado["detalles"]) or "dañado")
                    if r:
                        sin_arreglo.append(e["nombre"])
                        acciones.append({"accion": "cuarentena", "archivo": e["nombre"], "motivo": r["motivo"]})
            for h, g in (duplicados if mover("duplicados") else []):
                conservar = self._elegir_conservar(g, self._protegidos(), self._claves_memoria(), self._es_manual)
                for e in g:
                    if e is conservar or self._es_manual(e) or not e["estable"]:
                        continue
                    if self._fp_actual(conservar["ruta"]) != tuple(conservar["fp"]) or self._fp_actual(e["ruta"]) != tuple(e["fp"]):
                        continue
                    r = self._mover_a_cuarentena(e["ruta"], "duplicados", f"duplicado exacto de {conservar['nombre']}",
                                                 {"sha256": h, "conservado": conservar["nombre"]})
                    if r:
                        self._heredar_aprendizaje(e["ruta"], conservar["ruta"])
                        acciones.append({"accion": "cuarentena", "archivo": e["nombre"], "motivo": r["motivo"]})
            if (limpiar and "no_compatibles" in limpiar) or (not limpiar and self.cfg.mover_no_compatibles):
                for e in no_compat:
                    if e["estable"] and self._apto(e["ruta"])[0]:
                        r = self._mover_a_cuarentena(e["ruta"], "no_compatibles", f"formato {e['ext']} no compatible")
                        if r:
                            acciones.append({"accion": "cuarentena", "archivo": e["nombre"], "motivo": r["motivo"]})
        if not limpiar:
            self._fase = "cuidando la papelera"
            acciones += self._cuidar_papelera()
        acciones.extend(self._ejecutar_plan_eliminacion())
        self._purgar_cuarentena()
        # 6) Persistencia e informe.
        with self._mutex:
            self._sin_contar = (self._sin_contar + [{"accion": a.get("accion")} for a in acciones])[-2000:]
        vivos = {e["clave"] for e in inv}
        for k in [k for k in self._cache if k not in vivos]:
            del self._cache[k]
        for k in [k for k in self._restaurados if k not in vivos]:
            del self._restaurados[k]
        self._guardar_estado()
        prot = self._protegidos()
        informe = {
            "version": VERSION, "ciclo": n_ciclo, "motivo": motivo, "generado": _iso(),
            "duracion_s": round(time.monotonic() - t0, 2), "biblioteca": str(self.carpeta), "modo": self.cfg.modo,
            "totales": {"archivos": len(inv), "audio_soportado": len(soportados), "no_compatibles": len(no_compat),
                        "otros": sum(1 for e in inv if e["clase"] == "otro"),
                        "temporales": sum(1 for e in inv if e["clase"] == "temporal"),
                        "protegidos": sum(1 for e in inv if e["clave"] in prot),
                        "en_cuarentena": sum(1 for m in self._manifiesto if self._vigente(m)),
                        "adulterados": len(adulterados), "reparados": len(reparaciones)},
            "danados": [{"archivo": e["nombre"], "detalles": s["detalles"]} for e, s in danados],
            "advertencias": advertencias, "duplicados": informe_duplicados, "posibles_duplicados": posibles,
            "no_compatibles": [e["nombre"] for e in no_compat if e["clave"] not in claves_adulteradas],
            "adulterados": adulterados, "reparaciones": reparaciones, "sin_convertir": sin_convertir,
            "renombradas": renombradas, "sin_arreglo": sin_arreglo,
            "omitidos_por_uso": omitidos, "pendientes_de_estabilidad": pendientes, "acciones": acciones,
        }
        with self._mutex:
            self._informe = informe
        _escribir_json(self.dir_datos / self.ARCHIVO_INFORME, informe)
        self._log.info(f"Ciclo {n_ciclo} ({motivo}): {len(soportados)} pistas, {len(danados)} dañadas, "
                       f"{len(duplicados)} grupos duplicados, {len(adulterados)} adulterados, {len(reparaciones)} reparados, "
                       f"{len(no_compat)} no compatibles, "
                       f"{len(omitidos)} en uso omitidas, {len(acciones)} acciones.")
        return informe
    def _bucle(self) -> None:
        inicio, firma_previa, errores = time.monotonic(), None, 0
        try:
            while not self._stop.is_set():
                self._wake.wait(self.cfg.intervalo_vigilancia)
                self._wake.clear()
                if self._stop.is_set():
                    break
                try:
                    self._latido()
                    if self._rep is not None and getattr(self._rep, "cerrado", False):
                        self._log.info("El reproductor se cerró: supervisor detenido.")
                        break
                    if self._pausado or (self._limpieza_pedida is None
                                         and time.monotonic() - inicio < self.cfg.retraso_inicial):
                        continue
                    ahora, firma, motivo = time.monotonic(), self._firma(), None
                    with self._mutex:
                        limpiar, self._limpieza_pedida = self._limpieza_pedida, None
                    if limpiar:
                        motivo = "limpieza"
                    elif self._solicitud:
                        self._solicitud, motivo = False, "solicitado"
                    elif self._ultimo_ciclo_t is None:
                        motivo = "inicial"
                    elif firma is not None and firma != self._firma_ciclo and firma == firma_previa:
                        motivo = "cambios en la biblioteca"
                    elif self._reintento_t is not None and ahora >= self._reintento_t:
                        motivo = "archivos recién estables"
                    elif ahora - self._ultimo_ciclo_t >= self.cfg.intervalo_ciclo:
                        motivo = "periódico"
                    firma_previa = firma
                    if motivo:
                        self._firma_ciclo, self._reintento_t = firma, None
                        informe = None
                        try:
                            informe = self._ciclo(motivo, limpiar)
                        except Exception:
                            self._log.exception("Error inesperado en el ciclo del supervisor")
                        if limpiar:
                            with self._mutex:
                                self._ultima_limpieza.update({
                                    "estado": "terminada" if informe else "fallida", "terminada": _iso(),
                                    "acciones": list((informe or {}).get("acciones", [])),
                                    "omitidos_por_uso": len((informe or {}).get("omitidos_por_uso", []))})
                        self._ultimo_ciclo_t = time.monotonic()
                        self._reintento_t = self._cuando_estable(firma)
                        errores = 0
                except Exception:
                    errores += 1
                    self._log.exception(f"Error en el bucle del supervisor ({errores}); continúa.")
                    time.sleep(min(30, 2 * errores))
        finally:
            self._liberar_instancia()
# CLI opcional:  python -m audio.supervisor_biblioteca --una-vez

def _main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Supervisor de biblioteca de MILLER (modo independiente).")
    ap.add_argument("--carpeta", default=str(Path(__file__).resolve().parent.parent / "audios"))
    ap.add_argument("--una-vez", action="store_true", help="un solo ciclo y salir")
    ap.add_argument("--observar", action="store_true", help="no mover nada, solo informar")
    ap.add_argument("--sin-profunda", action="store_true", help="omitir la verificación por decodificación")
    a = ap.parse_args(argv)
    cfg = ConfigSupervisor(modo="observar" if a.observar else "cuarentena",
                           verificacion_profunda=not a.sin_profunda)
    sup = SupervisorBiblioteca(carpeta=a.carpeta, config=cfg)
    if a.una_vez:
        informe = sup.escanear_una_vez()
        print(json.dumps(informe, ensure_ascii=False, indent=2) if informe else "Sin informe (¿otro supervisor activo?).")
        return 0 if informe is not None else 1
    if not sup.iniciar():
        return 1
    try:
        while sup.esta_activo():
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        sup.detener()
    return 0
if __name__ == "__main__":
    sys.exit(_main())
