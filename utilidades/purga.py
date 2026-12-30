"""MILLER · Purga (reestablecimiento de fábrica): borra recuerdos, aprendizaje, cachés, el nombre y el historial de
órdenes de la terminal para que MILLER empiece de cero.

Se pide desde PERFIL (botón PURGAR): un panel deja elegir qué olvidar. Antes de borrar guarda una copia, que se puede recuperar
durante 30 días. No se hace en ese momento: se ejecuta al cerrar
MILLER, cuando ya están parados el reproductor, la escucha y los hilos de fondo. Al volver a abrirlo, MILLER empieza
sin recuerdos, sin aprendizaje, sin cachés y sin nombre.

No toca: el código, las canciones (audios/, con la papelera), los modelos, las alarmas, el ecualizador, el registro
del supervisor. No toca clave.bin, sellos, alertas ni los yo que usted
exportó (datos/yo).
"""
import hashlib
import os
import shutil
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

import configuracion

# Lo que se puede olvidar, por partes: (clave, qué es, archivos de datos/). Cada archivo va con su .bak y su .firma.
GRUPOS = (
    ("recuerdos", "Recuerdos y lo aprendido (órdenes, sinónimos, hábitos y la bitácora)", ("memoria.json", "bitacora")),
    ("musica", "Gustos musicales y cuántas veces oyó cada canción", ("memoriamusical.json",)),
    ("caracter", "Su yo: carácter, emociones, necesidades y lo vivido", ("emociones.json", "equilibrio.json", "iniciativa.json", "yo.json")),
    ("nombre", "El nombre del asistente", ("nombre_aprendido.json", "nombre_asistente.json")),
    ("ventana", "Historial del chat, la conversación guardada y costumbres de la ventana",
     ("terminal_historial.json", "contexto.json", "movimiento.json", "aplicaciones.json", "orbe.json")),
    ("caches", "Cachés (se rehacen solas; no se pierde nada suyo)", ()),
)
ARCHIVOS_DATOS = tuple(a for _c, _t, archivos in GRUPOS for a in archivos)
# Estado del supervisor de la biblioteca. Su registro supervisor.log se conserva.
ARCHIVOS_SUPERVISOR = ("estado_supervisor.json", "informe_biblioteca.json")
# Carpetas que nunca se recorren buscando cachés de Python.
NO_RECORRER = {"datos", "audios", "modelos", "dist", "build", "graphify-out", ".git", ".venv", "venv"}

DIAS_RESPALDO = 30
_pedida = threading.Event()
_encargo = {"grupos": None, "recuperar": False}


def pedir(grupos=None):
    """Marca la purga: se hará cuando MILLER se cierre. grupos: claves de GRUPOS (None = todos)."""
    _encargo.update(grupos=set(grupos) if grupos is not None else None, recuperar=False)
    _pedida.set()


def pedir_recuperacion():
    """Al cerrarse, MILLER deja sus datos como estaban antes de la última purga."""
    _encargo.update(grupos=None, recuperar=True)
    _pedida.set()


def pedida():
    """True mientras la purga está pedida y aún no se ha hecho."""
    return _pedida.is_set()


def _borrar(ruta, base, borrados, errores):
    try:
        if ruta.is_dir() and not ruta.is_symlink():
            shutil.rmtree(ruta)
        else:
            ruta.unlink()
        borrados.append(ruta.relative_to(base).as_posix())
    except OSError as error:
        errores.append(f"{ruta.name}: {error}")


def purgar(raiz=None, grupos=None):
    """Borra recuerdos, aprendizaje y cachés. Devuelve (borrados, errores), listas de texto.
    grupos: qué partes (None = todas). raiz: carpeta de MILLER. Por defecto, la real; las pruebas pasan una carpeta temporal."""
    base = Path(raiz or configuracion.RUTA_BASE)
    datos = base / "datos"
    borrados, errores = [], []
    grupos = {c for c, _t, _a in GRUPOS} if grupos is None else set(grupos)
    for clave, _titulo, archivos in GRUPOS:
        for nombre in archivos if clave in grupos else ():
            for ruta in sorted(datos.glob(nombre + "*")):
                _borrar(ruta, base, borrados, errores)
    if "caches" not in grupos:
        return borrados, errores
    for nombre in ARCHIVOS_SUPERVISOR:
        for ruta in sorted((datos / "supervisor").glob(nombre + "*")):
            _borrar(ruta, base, borrados, errores)
    cache = datos / "cache"
    if cache.is_dir():
        for ruta in sorted(cache.iterdir()):          # la carpeta cache se queda, vacía
            _borrar(ruta, base, borrados, errores)
    for carpeta, subcarpetas, _ in os.walk(base):
        for nombre in list(subcarpetas):
            if nombre in NO_RECORRER:
                subcarpetas.remove(nombre)
            elif nombre == "__pycache__":
                subcarpetas.remove(nombre)
                _borrar(Path(carpeta) / nombre, base, borrados, errores)
    return borrados, errores


def medir(raiz=None):
    """{clave: bytes} de cada grupo, para enseñarlo antes de borrar."""
    base = Path(raiz or configuracion.RUTA_BASE)
    datos, salida = base / "datos", {}
    for clave, _titulo, archivos in GRUPOS:
        rutas = [r for a in archivos for r in datos.glob(a + "*")]
        if clave == "caches":
            rutas = [r for a in ARCHIVOS_SUPERVISOR for r in (datos / "supervisor").glob(a + "*")]
            rutas += [r for r in (datos / "cache").rglob("*")] if (datos / "cache").is_dir() else []
        total = 0
        for r in rutas:
            try:
                total += r.stat().st_size if r.is_file() else 0
            except OSError:
                pass
        salida[clave] = total
    return salida


def respaldar(raiz=None, grupos=None):
    """Copia lo que se va a olvidar (menos las cachés) en datos/respaldos_purga. Devuelve la ruta o None si no había nada."""
    base = Path(raiz or configuracion.RUTA_BASE)
    datos, carpeta = base / "datos", base / "datos" / "respaldos_purga"
    rutas = [r for clave, _t, archivos in GRUPOS if grupos is None or clave in grupos for a in archivos for r in sorted(datos.glob(a + "*"))]
    if not rutas:
        return None
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"{datetime.now():%Y%m%d-%H%M%S}.zip"
    temporal = destino.with_suffix(".tmp")
    with zipfile.ZipFile(temporal, "w", zipfile.ZIP_DEFLATED) as z:
        for r in rutas:
            z.write(r, r.name)
    temporal.replace(destino)
    limite = time.time() - DIAS_RESPALDO * 86400
    for vieja in carpeta.glob("*.zip"):
        if vieja != destino and vieja.stat().st_mtime < limite:
            vieja.unlink(missing_ok=True)
    return destino


def ultimo_respaldo(raiz=None):
    carpeta = Path(raiz or configuracion.RUTA_BASE) / "datos" / "respaldos_purga"
    copias = sorted(carpeta.glob("*.zip")) if carpeta.is_dir() else []
    return copias[-1] if copias else None


def recuperar(raiz=None):
    """Pone de nuevo los datos de la última copia. Solo acepta los archivos conocidos. Devuelve cuántos."""
    copia = ultimo_respaldo(raiz)
    if copia is None:
        return 0
    datos, n = Path(raiz or configuracion.RUTA_BASE) / "datos", 0
    with zipfile.ZipFile(copia) as z:
        for nombre in z.namelist():
            if Path(nombre).name == nombre and any(nombre.startswith(a) for a in ARCHIVOS_DATOS):
                (datos / nombre).write_bytes(z.read(nombre))
                n += 1
    copia.rename(copia.with_suffix(".usada"))
    return n


def ejecutar_si_pedida(raiz=None):
    """Lo llama el cierre de MILLER. Si se pidió la purga, la hace ahora y lo dice en la consola.
    Devuelve (borrados, errores), o None si no se pidió."""
    if not _pedida.is_set():
        return None
    _pedida.clear()
    if _encargo["recuperar"]:
        n = recuperar(raiz)
        print(f"MILLER: Recuperé {n} archivos de antes de la purga. Reábrame, señor.")
        return [], []
    try:
        copia = respaldar(raiz, _encargo["grupos"])
    except OSError as error:                       # sin copia no se borra: olvidar no tiene vuelta atrás
        print(f"[PURGA] No pude guardar la copia de seguridad ({error}). No he borrado nada.")
        return [], [str(error)]
    if copia is not None:
        print(f"MILLER: Copia guardada en datos/respaldos_purga/{copia.name} ({DIAS_RESPALDO} días).")
    borrados, errores = purgar(raiz, _encargo["grupos"])
    print(f"MILLER: Purga hecha: {len(borrados)} {'elemento borrado' if len(borrados) == 1 else 'elementos borrados'}.")
    for texto in errores:
        print(f"[PURGA] No se pudo borrar {texto}")
    print("MILLER: Reabra MILLER para empezar de nuevo, señor.")
    return borrados, errores


# ------------------------------------------------------------ archivos que ya no usa el programa
# 22/12/2026: la interfaz pasó de 18 archivos a 5 y el cerebro de 15 a 9; las llaves se quitaron; el orbe también.
# Cada uno con su huella: si usted lo cambió, no se toca.
SUSTITUIDOS = {
    "cerebro/conexiones.py": "683938805e7393c90133cbc5f6b35448",
    "cerebro/contexto_ordenes.py": "58f64d9ea9c98211017cd4d119fb1adf",
    "cerebro/patrones.py": "b319cfb1859ca2d79a2b10a5897aef67",
    "cerebro/cuerpo.py": "13449e7dabeb2d837207c70f83efec82",
    "cerebro/mente.py": "70613eba47b7ba3d6c62125a5e7394fe",
    "cerebro/significado.py": "d5727340b8f9b0e8f6d00f7a0b338f00",
    "utilidades/acceso.py": "6b10c98dae3918bd80aba418ed08b905",
    "utilidades/llave_boy.py": "42dd74e3789233845b90ce96e6d0c13a",
    "utilidades/coincidencia.py": "321f87ab2d5761e30d62a16b855d0c51",
    "test/ayuda_llave_boy.py": "534959f0d81acd4db68da59ab6301908",
    "test/ayuda_llave_pro.py": "a49425bfa77ae01b15a800d7e016cd3c",
    "test/probar_acceso.py": "4eb84b63ee10d9249d926cd216cc7fc5",
    "test/probar_panel_llaves.py": "d04797d4a2357271bf2c6d66e8053679",
    "test/probar_canciones.py": "dba78c50a88976f70141b9ac7bbd6f7c",
    "test/probar_formatos.py": "cd2cfe9f57f46a5062fb6ed73daee482",
    "interfaz/acciones_audio.py": "483fd4e76be7d1df61538a285a62c2cb",
    "interfaz/barra_reproductor.py": "2417a8fd9fb78b8971cd9d7f758385af",
    "interfaz/dialogo.py": "2e521f1a4d9e08731ea9def88928a7e0",
    "interfaz/explorador.py": "0372618da591d58b5465df97ae01e451",
    "interfaz/frases.py": "ae12cc0f040d1d9deaf030d170193cea",
    "interfaz/instalacion_ui.py": "df3358e0e1bed58a8db14de36760ef2f",
    "interfaz/orbe_flotante.py": "2cb65f338dd3897356959603cfc3cfe5",
    "interfaz/pensamiento.py": "2eb61314d0a83fb37602edc119c95981",
    "interfaz/piezas.py": "dd9ecf8e9dde22d2d0df969d8f3f6788",
    "interfaz/rostro.py": "8c403c73f4e43f371015780ad30f303d",
    "interfaz/tarjeta_cancion.py": "8e7cecea42cac7b8277872bf478e65f7",
    "interfaz/ventana_descarga.py": "ef106c05ae4eabe44ff4fcd89bf43875",
    "interfaz/vista_cola.py": "d38f17bddb0442326bd6fe38d832262b",
    "interfaz/vista_descarga.py": "449cd8c97e4147e349908f79cf52b51f",
    "test/probar_pensamiento.py": "2432205540ae675e97166408f3e13115",
    "utilidades/orbe_entorno.py": "64fe14d6d65d5cd5eb21ce05c3c9a6de",
    "test/probar_orbe.py": "8987d8a8259bd3350b7c6173965831eb",
}


def retirar_sustituidos(base=None):
    """Aparta (no borra) los archivos que ya no se usan a datos/respaldos_interfaz, donde se conservan 30 días.
    Devuelve cuántos movió. Si falta algún archivo nuevo, no hace nada."""
    base = Path(base or configuracion.RUTA_BASE)
    nuevos = [base / "interfaz" / f"{n}.py" for n in ("tema", "esencia", "panel", "entorno", "musica")]
    nuevos += [base / "cerebro" / f"{n}.py" for n in ("cerebro", "entendimiento", "memoria", "yo", "lenguaje")]
    try:
        if not all(p.is_file() for p in nuevos) or "class Ser:" not in nuevos[-2].read_text(encoding="utf-8"):
            return 0
    except OSError:
        return 0
    destino, movidos = base / "datos" / "respaldos_interfaz", 0
    for nombre, huella in SUSTITUIDOS.items():
        ruta = base / nombre
        try:
            if not ruta.is_file() or hashlib.sha256(ruta.read_bytes()).hexdigest()[:32] != huella:
                continue
            destino.mkdir(parents=True, exist_ok=True)
            os.utime(ruta)                       # los 30 días empiezan hoy
            shutil.move(str(ruta), str(destino / nombre.replace("/", "_")))
            movidos += 1
        except OSError as error:
            print(f"[LIMPIEZA] {nombre}: {error}")
    return movidos
