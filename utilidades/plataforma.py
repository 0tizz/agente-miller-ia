"""MILLER · Plataforma: en qué sistema operativo corre y cómo hacer en él lo que cambia de uno a otro.

Es el ÚNICO sitio que mira el sistema operativo. El resto del programa pregunta aquí (ES_WINDOWS, SIN_VENTANA,
copiar_portapapeles, abrir…) en vez de repetir sus propias comprobaciones de os.name o sys.platform.
"""
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ES_WINDOWS = os.name == "nt"
ES_MAC = sys.platform == "darwin"
ES_LINUX = sys.platform.startswith("linux")
SISTEMA = "windows" if ES_WINDOWS else "macos" if ES_MAC else "linux" if ES_LINUX else "otro"

# Banderas de subprocess en Windows: sin abrir una consola negra (y, si se pide, con prioridad baja).
CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
SIN_VENTANA = CREATE_NO_WINDOW if ES_WINDOWS else 0
SIN_VENTANA_BAJA = (CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS) if ES_WINDOWS else 0


def opciones_sin_ventana(baja_prioridad=False):
    """Argumentos extra para subprocess: {"creationflags": …} en Windows, {} en los demás."""
    if not ES_WINDOWS:
        return {}
    return {"creationflags": SIN_VENTANA_BAJA if baja_prioridad else SIN_VENTANA}


def ejecutable(nombre):
    """El nombre del programa como se llama en este sistema: «ffmpeg» → «ffmpeg.exe» en Windows."""
    return f"{nombre}.exe" if ES_WINDOWS and not nombre.lower().endswith(".exe") else nombre


def escritorio_grafico():
    """En Linux: «wayland», «x11» o «» (sin entorno gráfico). En los demás: el nombre del sistema."""
    if not ES_LINUX:
        return SISTEMA
    tipo = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if tipo in ("wayland", "x11"):
        return tipo
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    return "x11" if os.environ.get("DISPLAY") else ""


def _os_release(ruta="/etc/os-release"):
    datos = {}
    try:
        for linea in Path(ruta).read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in linea:
                clave, valor = linea.split("=", 1)
                datos[clave.strip()] = valor.strip().strip('"')
    except OSError:
        pass
    return datos


def nombre_legible():
    """«Windows 11», «Ubuntu 24.04.1 LTS», «macOS 14.5»…"""
    if ES_WINDOWS:
        version = platform.release() or ""
        try:                                                          # Windows 11 se presenta como 10 con build ≥ 22000
            if version == "10" and int(platform.version().split(".")[-1]) >= 22000:
                version = "11"
        except (ValueError, IndexError):
            pass
        return f"Windows {version}".strip()
    if ES_MAC:
        return f"macOS {platform.mac_ver()[0]}".strip()
    if ES_LINUX:
        datos = _os_release()
        return datos.get("PRETTY_NAME") or datos.get("NAME") or "Linux"
    return platform.system() or "un sistema desconocido"


def describir():
    """Una frase para decir en voz alta qué sistema es."""
    partes = [nombre_legible()]
    arquitectura = platform.machine()
    if arquitectura:
        partes.append({"AMD64": "de 64 bits", "x86_64": "de 64 bits", "arm64": "ARM de 64 bits",
                       "aarch64": "ARM de 64 bits"}.get(arquitectura, arquitectura))
    grafico = escritorio_grafico()
    if ES_LINUX and grafico:
        partes.append(f"con escritorio {'Wayland' if grafico == 'wayland' else 'X11'}")
    return "Estoy corriendo en " + ", ".join(partes) + ", señor."


# ------------------------------------------------------------ portapapeles
def _orden_portapapeles():
    """La orden que copia texto en este sistema, o None si no hay ninguna instalada."""
    if ES_WINDOWS:
        return ["clip"], "utf-16"
    if ES_MAC:
        return (["pbcopy"], "utf-8") if shutil.which("pbcopy") else None
    if ES_LINUX:
        candidatas = [["wl-copy"]] if escritorio_grafico() == "wayland" else []
        candidatas += [["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"], ["wl-copy"]]
        for orden in candidatas:
            if shutil.which(orden[0]):
                return orden, "utf-8"
    return None


def copiar_portapapeles(texto):
    """Copia el texto al portapapeles del sistema. True si se pudo. Nunca lo escribe en pantalla ni en registros."""
    orden = _orden_portapapeles()
    if orden is None:
        return False
    programa, codificacion = orden
    try:
        resultado = subprocess.run(programa, input=str(texto).encode(codificacion), timeout=5, check=False,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **opciones_sin_ventana())
        return resultado.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def que_falta_para_portapapeles():
    """Qué instalar para poder copiar, o "" si ya se puede."""
    if _orden_portapapeles() is not None:
        return ""
    if ES_LINUX:
        return "wl-clipboard" if escritorio_grafico() == "wayland" else "xclip"
    return "un programa de portapapeles"


# ------------------------------------------------------------ abrir archivos y carpetas
def abrir(ruta):
    """Abre un archivo o carpeta con el programa que el sistema tenga asociado. True si se lanzó."""
    try:
        if ES_WINDOWS:
            os.startfile(str(ruta))                                     # noqa: S606 (ruta ya validada por quien llama)
            return True
        programa = "open" if ES_MAC else "xdg-open"
        if not shutil.which(programa):
            return False
        subprocess.Popen([programa, str(ruta)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


def raiz_del_disco():
    """Desde dónde empieza el árbol de carpetas: «C:\\» en Windows, «/» en los demás."""
    return "C:\\" if ES_WINDOWS else "/"


def carpetas_de_usuario(*nombres):
    """Las carpetas del usuario que existan entre los nombres dados (en inglés y en español): Documents, Documentos…"""
    casa = Path.home()
    vistas, encontradas = set(), []
    for nombre in nombres:
        carpeta = casa / nombre
        try:
            clave = carpeta.resolve()
        except OSError:
            continue
        if carpeta.is_dir() and clave not in vistas:
            vistas.add(clave)
            encontradas.append(carpeta)
    return encontradas
