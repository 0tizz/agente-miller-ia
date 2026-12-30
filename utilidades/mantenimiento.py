"""MILLER · Mantenimiento diario: un solo sitio para lo que hay que olvidar, podar y limpiar.

Se hace UNA VEZ AL DÍA: de madrugada, mientras usted duerme (cerebro/descanso.py, a la hora de la bitácora), o al
arrancar si ese día todavía no se hizo. Va en segundo plano: no retrasa nada.

  · Memoria: el plan de olvido (archiva lo débil que lleva mucho sin usarse; lo importante nunca) y las respuestas
    de internet de más de DIAS_INTERNET días (precios, resultados, noticias: cambian).
  · Cuarentena: el historial de lo que ya se borró o se restauró deja de crecer sin fin (DIAS_HISTORIAL_CUARENTENA,
    MAX_HISTORIAL_CUARENTENA). Lo que sigue en la papelera NO se toca: eso solo se borra con su confirmación.
  · Caché del ecualizador: las copias ecualizadas que no han sonado en DIAS_CACHE_ECUALIZADOR días y los temporales
    que quedaron a medias. Son copias: la canción original sigue en audios/.
  · Carátulas: los «no encontré carátula» de más de DIAS_CARATULA_NEGATIVA días, para volver a intentarlo.
  · Copias aisladas y archivos retirados de más de DIAS_COPIAS días (seguridad.limpiar_antiguos).

Nada de esto toca canciones, recuerdos importantes ni la papelera.
"""
import threading
import time
from datetime import datetime
from pathlib import Path

import configuracion

DIAS_INTERNET = 30
DIAS_CACHE_ECUALIZADOR = 45
DIAS_CARATULA_NEGATIVA = 14
DIAS_HISTORIAL_CUARENTENA = 60
MAX_HISTORIAL_CUARENTENA = 100
DIAS_COPIAS = 30

_lock = threading.Lock()


def _ruta_registro(base=None):
    return Path(base or configuracion.RUTA_BASE) / "datos" / "mantenimiento.json"


def ultimo(base=None):
    """Lo que hizo el último mantenimiento (o {} si nunca se hizo)."""
    try:
        from utilidades import seguridad
        return seguridad.leer_json(_ruta_registro(base), {}) or {}
    except Exception:
        return {}


def toca(base=None, ahora=None):
    """¿Falta el mantenimiento de hoy?"""
    hoy = (ahora or datetime.now()).date().isoformat()
    return str(ultimo(base).get("fecha", ""))[:10] != hoy


def _viejos(carpeta, patron, dias, ahora_s):
    """Archivos de «carpeta» que cumplen «patron» y no se han tocado en «dias» días."""
    limite = ahora_s - dias * 86400
    try:
        return [p for p in Path(carpeta).glob(patron) if p.is_file() and p.stat().st_mtime < limite]
    except OSError:
        return []


def _borrar(archivos):
    n = 0
    for p in archivos:
        try:
            p.unlink()
            n += 1
        except OSError:
            pass
    return n


def limpiar_caches(base=None, ahora_s=None):
    """Copias ecualizadas sin sonar, temporales a medias y carátulas no encontradas viejas. Devuelve (copias, MB, carátulas)."""
    ahora_s = ahora_s or time.time()
    cache = Path(base or configuracion.RUTA_BASE) / "datos" / "cache"
    copias = _viejos(cache / "ecualizador", "*.ogg", DIAS_CACHE_ECUALIZADOR, ahora_s)
    copias = [p for p in copias if not p.name.endswith(".tmp.ogg")]
    temporales = _viejos(cache / "ecualizador", "*.tmp.ogg", 1, ahora_s)
    try:
        megas = round(sum(p.stat().st_size for p in copias + temporales) / 1048576, 1)
    except OSError:
        megas = 0.0
    n_copias = _borrar(copias + temporales)
    n_caratulas = _borrar(_viejos(cache / "caratulas", "*.sin", DIAS_CARATULA_NEGATIVA, ahora_s))
    return n_copias, megas, n_caratulas


def ejecutar(cerebro=None, base=None, ahora=None, forzar=False):
    """El mantenimiento del día. Devuelve un resumen, o None si hoy ya se hizo (o lo está haciendo otro hilo)."""
    ahora = ahora or datetime.now()
    if not _lock.acquire(blocking=False):
        return None
    try:
        if not forzar and not toca(base, ahora):
            return None
        resumen = {"fecha": ahora.isoformat(timespec="seconds")}
        memoria = getattr(cerebro, "memoria", None)
        comandos = getattr(cerebro, "comandos", None)
        pasos = (
            # _plan_diario no repite el olvido si ya se hizo hoy (al arrancar): entonces devuelve None.
            ("olvido", lambda: (memoria._plan_diario() or {}).get("recuerdos") if memoria is not None
             and hasattr(memoria, "_plan_diario") else None),
            ("internet", lambda: memoria.olvidar_internet_viejo(DIAS_INTERNET, ahora)
             if memoria is not None and hasattr(memoria, "olvidar_internet_viejo") else None),
            ("cuarentena", lambda: comandos.supervisor.podar_historial(DIAS_HISTORIAL_CUARENTENA, MAX_HISTORIAL_CUARENTENA)
             if getattr(comandos, "supervisor", None) is not None and hasattr(comandos.supervisor, "podar_historial")
             else None),
            ("caches", lambda: limpiar_caches(base)),
            ("copias", lambda: __import__("utilidades.seguridad", fromlist=["x"]).limpiar_antiguos(DIAS_COPIAS)),
        )
        for nombre, paso in pasos:
            try:
                resumen[nombre] = paso()
            except Exception as error:                # un paso que falla no impide los demás
                resumen[nombre] = f"error: {error}"
        try:
            from utilidades import seguridad
            seguridad.escribir_json(_ruta_registro(base), resumen, respaldo=False)
        except Exception:
            pass
        copias = resumen.get("caches") or (0, 0, 0)
        print(f"[MANTENIMIENTO] Olvido: {resumen.get('olvido')} recuerdos; internet: {resumen.get('internet')}; "
              f"historial de cuarentena: {resumen.get('cuarentena')}; caché: {copias[0] if isinstance(copias, tuple) else copias} "
              f"copias ({copias[1] if isinstance(copias, tuple) else 0} MB).")
        return resumen
    finally:
        _lock.release()


def en_segundo_plano(cerebro=None, base=None, retraso=60.0):
    """Al arrancar: si hoy no se hizo, lo hace pasado un minuto (cuando MILLER ya está escuchando) en otro hilo."""
    def trabajo():
        time.sleep(max(0.0, retraso))
        ejecutar(cerebro, base)
    threading.Thread(target=trabajo, daemon=True, name="MILLER-Mantenimiento").start()
