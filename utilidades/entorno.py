"""MILLER · Comprobación del entorno: versión de Python y librerías necesarias."""
import importlib.util
import sys

# módulo importable: (paquete pip, para qué sirve, imprescindible)
LIBRERIAS = {
    "pygame": ("pygame>=2.6.1", "reproductor de música", True),
    "pyttsx3": ("pyttsx3>=2.98", "voz de MILLER", False),
    "vosk": ("vosk>=0.3.45", "reconocimiento de voz local", False),
    "pyaudio": ("PyAudio>=0.2.14", "micrófono", False),
    "yt_dlp": ("yt-dlp>=2025.1.1", "descarga de música", False),
    "piper": ("piper-tts==1.3.0", "voces neurales masculinas", False),
    "numpy": ("numpy>=1.26", "filtro de ruido y medida rápida del oído", False),
    "webrtcvad": ("webrtcvad-wheels>=2.0.14", "detector de voz (distingue voz de ruido y música)", False),
    "onnxruntime": ("onnxruntime>=1.18", "comprensión por significado", False),
}
# Lo que no se instala con pip sino con el sistema (en Windows ya viene con Python).
LIBRERIAS_SISTEMA = {
    "tkinter": ("python3-tk", "la ventana de MILLER", True),
}


def _comando_sistema(paquete):
    """Cómo se instala un paquete del sistema en este equipo."""
    import shutil
    if shutil.which("apt"):
        version = f"{sys.version_info.major}.{sys.version_info.minor}"
        return f"sudo apt install {paquete}   (si usa Python {version} de otro origen: python{version}-tk)"
    if shutil.which("dnf"):
        return f"sudo dnf install {paquete.replace('python3-tk', 'python3-tkinter')}"
    if shutil.which("pacman"):
        return "sudo pacman -S tk"
    if shutil.which("brew"):
        return "brew install python-tk"
    return f"instale {paquete} con el gestor de paquetes de su sistema"


def faltan_del_sistema():
    return {m: datos for m, datos in LIBRERIAS_SISTEMA.items() if importlib.util.find_spec(m) is None}


def faltantes():
    return {m: datos for m, datos in LIBRERIAS.items() if importlib.util.find_spec(m) is None}


def comprobar(imprimir=True):
    """Devuelve True si MILLER puede arrancar. Muestra qué falta y cómo instalarlo."""
    import configuracion
    avisos = list(getattr(configuracion, "AVISOS_CONFIGURACION", []))
    falta = faltantes()
    if imprimir:
        print(f"[ENTORNO] Python {sys.version.split()[0]}")
        for aviso in avisos:
            print(f"[ENTORNO] ⚠ {aviso}")
        for modulo, (paquete, uso, _) in falta.items():
            print(f"[ENTORNO] Falta {modulo} ({uso}).")
        if falta:
            paquetes = " ".join(f'"{p}"' for p, _, _ in falta.values())
            print(f"[ENTORNO] Instale con:  {sys.executable} -m pip install {paquetes}")
            print("[ENTORNO] O todo de una vez:  python -m pip install -r requirements.txt")
    sistema = faltan_del_sistema()
    if imprimir:
        for modulo, (paquete, uso, _) in sistema.items():
            print(f"[ENTORNO] Falta {modulo} ({uso}). Instálelo con:  {_comando_sistema(paquete)}")
        if sys.version_info < (3, 10):
            print(f"[ENTORNO] MILLER necesita Python 3.10 o más nuevo (tiene {sys.version.split()[0]}).")
    imprescindibles = [d for d in falta.values() if d[2]] + [d for d in sistema.values() if d[2]]
    return not imprescindibles and sys.version_info >= (3, 10)


if __name__ == "__main__":
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    print("Entorno correcto." if comprobar() else "Faltan componentes imprescindibles.")
