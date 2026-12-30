"""MILLER · Cuotas de disco: cuánto puede ocupar, en dos secciones, y cómo está el disco.

- ASISTENTE: código, modelos y memorias (todo lo de la carpeta del proyecto salvo audios, dist y graphify-out).
- ARCHIVOS: lo que guarda para el usuario: canciones, vídeos, PDF... (carpeta audios).
- Cada sección tiene un tope total. Lo que ya existe no se borra, pero no puede crecer si pasa del tope.
- Puede usar hasta CUOTA_DISCO_MAX del espacio libre del disco, repartido entre el asistente y los archivos.
- PRESIÓN DEL DISCO según el espacio libre del disco:
  «normal»; «baja» (poco % libre: MILLER avisa y su memoria poda solo lo muy parecido);
  «critica» (casi sin espacio: no descarga nada y no guarda recuerdos nuevos sin margen).
"""
import os
import shutil
import threading
import time
from pathlib import Path

import configuracion

MB = 1024 * 1024
GB = 1024 * MB
VIGENCIA_S = 60.0                 # segundos que vale la medida de la sección ASISTENTE
FUERA_DE_CUENTA = {"audios", "dist", "graphify-out", "__pycache__"}
NORMAL, BAJA, CRITICA = "normal", "baja", "critica"
NOMBRE_SECCION = {"asistente": "del asistente (código, modelos y memorias)", "archivos": "de archivos (canciones)"}


def _base():
    return Path(configuracion.RUTA_BASE)


def _libre():
    return shutil.disk_usage(_base()).free


def _disco():
    """(libre, total) en una sola medición; el libre sale de _libre()."""
    return _libre(), espacio_disco()[1]


def espacio_disco():
    """(libre, total) del disco donde está MILLER, en bytes."""
    uso_disco = shutil.disk_usage(_base())
    return uso_disco.free, uso_disco.total


def _tamano(ruta):
    if ruta.is_file():
        try:
            return ruta.stat().st_size
        except OSError:
            return 0
    total = 0
    for dirpath, _, nombres in os.walk(ruta):
        for nombre in nombres:
            try:
                total += os.path.getsize(os.path.join(dirpath, nombre))
            except OSError:
                pass
    return total


_medida = {"base": None, "hora": 0.0, "bytes": 0}
_cerrojo_medida = threading.Lock()


def _uso_asistente(base):
    """Código, modelos y .venv son miles de archivos y casi no cambian: se recorren como mucho cada VIGENCIA_S.
    El cerrojo evita que dos hilos hagan a la vez el mismo recorrido."""
    with _cerrojo_medida:
        if _medida["base"] != base or time.monotonic() - _medida["hora"] > VIGENCIA_S:
            total = sum(_tamano(e) for e in base.iterdir() if e.name not in FUERA_DE_CUENTA)
            _medida.update(base=base, hora=time.monotonic(), bytes=total)
        return _medida["bytes"]


def uso():
    """Lo que ocupa cada sección. Las canciones se miden siempre: son las que crecen."""
    base = _base()
    return {"asistente": _uso_asistente(base), "archivos": _tamano(base / "audios")}


def _presion_con(libre, total):
    """Nivel del disco con «libre» bytes libres de «total». No mide nada por su cuenta."""
    pct = libre / total if total else 1.0
    if libre < configuracion.CUOTA_RESERVA_DISCO_MB * MB or pct < configuracion.CUOTA_CRITICA_DISCO_PCT:
        return CRITICA
    if pct < configuracion.CUOTA_AVISO_DISCO_PCT:
        return BAJA
    return NORMAL


def estado_disco():
    """{'nivel', 'libre', 'total'}: cuánto queda en el disco y en qué nivel está."""
    libre, total = _disco()
    return {"nivel": _presion_con(libre, total), "libre": libre, "total": total}


def presion():
    return estado_disco()["nivel"]


def _limites(usado=None, libre=None):
    """Topes de cada sección. Recibe lo ya medido para no recorrer el disco dos veces."""
    usado = uso() if usado is None else usado
    libre = _libre() if libre is None else libre
    total = usado["asistente"] + usado["archivos"] + configuracion.CUOTA_DISCO_MAX * libre
    reparto = configuracion.CUOTA_REPARTO_ASISTENTE
    return {"asistente": total * reparto, "archivos": total * (1 - reparto)}


def limites():
    return _limites()


def instantanea():
    """Una sola medición para la ventana: disco libre y total, presión, lo usado y los topes."""
    usado = uso()
    libre, total = _disco()
    return {"libre": libre, "total": total, "presion": _presion_con(libre, total), "uso": usado,
            "limites": _limites(usado, libre)}


# ------------------------------------------------------------ de qué está hecho MILLER (para la página PERFIL)
# MENTE: lo que piensa y decide (su código y su modelo de entendimiento). LO QUE SABE: recuerdos, lo aprendido de usted,
# sus gustos musicales, noticias y previsiones. SU YO: quién es (yo.json y sus copias, emociones, equilibrio, nombre y lo
# que ya le dijo). CUERPO: con lo que oye y habla (modelos de voz y oído). CANCIONES: la biblioteca. OTROS: programas
# instalados (.venv), pruebas, textos, cachés, respaldos, papelera y seguridad.
PARTES = ("mente", "saber", "yo", "cuerpo", "canciones", "otros")
_MENTE_CARPETAS = {"cerebro", "audio", "interfaz", "utilidades", "voz"}
_MENTE_ARCHIVOS = {"principal.py", "configuracion.py"}
_YO_DATOS = {"yo.json", "emociones.json", "equilibrio.json", "nombre_asistente.json", "iniciativa.json", "yo"}
_SABER_DATOS = {"memoria.json", "memoriamusical.json", "noticias.json", "prevision.json", "historial_descargas.json",
                "terminal_historial.json", "contexto.json", "ecualizador.json", "bitacora", "estudio"}
_desglose = {"base": None, "hora": 0.0, "valor": None}
_cerrojo_desglose = threading.Lock()


def _base_de_datos(nombre):
    """«memoria.json.bak.firma» cuenta como «memoria.json»: sus copias y firmas son parte de lo mismo."""
    for sufijo in (".firma", ".bak"):
        if nombre.endswith(sufijo):
            nombre = nombre[: -len(sufijo)]
    return nombre


def _parte_de_datos(nombre):
    base = _base_de_datos(nombre)
    if base in _YO_DATOS or base.startswith("yo"):
        return "yo"
    if base in _SABER_DATOS or base.startswith(("bitacora", "estudio")):
        return "saber"
    return "otros"


def desglose(forzar=False):
    """{parte: bytes} de lo que ocupa MILLER, por partes (ver PARTES). Recorre las carpetas como mucho cada VIGENCIA_S."""
    base = _base()
    with _cerrojo_desglose:
        if (not forzar and _desglose["base"] == base and _desglose["valor"] is not None
                and time.monotonic() - _desglose["hora"] <= VIGENCIA_S):
            return dict(_desglose["valor"])
        partes = dict.fromkeys(PARTES, 0)
        try:
            entradas = list(base.iterdir())
        except OSError:
            entradas = []
        for e in entradas:
            nombre = e.name
            if nombre in ("dist", "graphify-out"):
                continue
            if nombre == "audios":
                partes["canciones"] += _tamano(e)
            elif nombre in _MENTE_CARPETAS or nombre in _MENTE_ARCHIVOS:
                partes["mente"] += _tamano(e)
            elif nombre == "modelos" and e.is_dir():
                for m in e.iterdir():
                    partes["mente" if m.name == "significado" else "cuerpo"] += _tamano(m)
            elif nombre == "datos" and e.is_dir():
                for d in e.iterdir():
                    partes[_parte_de_datos(d.name)] += _tamano(d)
            else:
                partes["otros"] += _tamano(e)
        _desglose.update(base=base, hora=time.monotonic(), valor=dict(partes))
        return partes


def puede_crecer(seccion, bytes_nuevos):
    """(ok, aviso). Mira el disco actual; no cambia nada. Si no cabe, el aviso dice por qué y qué hacer."""
    if not getattr(configuracion, "CUOTA_ACTIVA", True):
        return True, ""
    usado = uso()
    libre, total = _disco()
    actual = usado[seccion]
    tope = _limites(usado, libre)[seccion]
    if actual + bytes_nuevos > tope:
        falta = (actual + bytes_nuevos - tope) / MB
        return False, (f"Negativo, señor. La cuota {NOMBRE_SECCION[seccion]} está llena: "
                       f"ocupa {actual / MB:.0f} MB de {tope / MB:.0f} MB y harían falta {falta:.0f} MB libres "
                       "en esa cuota. Borre algo de ese espacio.")
    despues = libre - bytes_nuevos
    if despues < configuracion.CUOTA_RESERVA_DISCO_MB * MB or _presion_con(despues, total) == CRITICA:
        return False, (f"Negativo, señor. El disco está al límite: quedan {libre / MB:.0f} MB libres y MILLER "
                       f"guarda una reserva de {configuracion.CUOTA_RESERVA_DISCO_MB} MB que no toca. "
                       "Libere espacio en el disco y vuelva a intentarlo.")
    return True, ""


def puede_guardar(bytes_nuevos=0):
    """Para recuerdos y ajustes pequeños: solo mira que quede un margen mínimo en el disco."""
    if not getattr(configuracion, "CUOTA_ACTIVA", True):
        return True
    return _libre() - bytes_nuevos >= configuracion.CUOTA_ESCRITURA_MINIMA_MB * MB


def resumen():
    s = instantanea()
    l = s["limites"]
    nivel = {NORMAL: "normal", BAJA: "poco espacio", CRITICA: "crítico"}[s["presion"]]
    return (f"Disco: {s['libre'] / GB:.1f} GB libres de {s['total'] / GB:.1f} GB ({nivel}). "
            f"Asistente: {s['uso']['asistente'] / MB:.0f} MB de {l['asistente'] / MB:.0f} MB; "
            f"archivos: {s['uso']['archivos'] / MB:.0f} MB de {l['archivos'] / MB:.0f} MB.")
