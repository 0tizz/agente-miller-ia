"""MILLER · Exportar la conversación a un archivo de texto (Markdown) en datos/exportaciones. Sin internet."""
import time
from pathlib import Path


def escribir(intercambios, carpeta, ahora=None):
    """intercambios: [{"momento", "usuario", "miller"}] en orden. Devuelve la ruta del archivo escrito."""
    ahora = ahora or time.localtime()
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / time.strftime("conversacion_%Y-%m-%d_%H-%M-%S.md", ahora)
    lineas = ["# Conversación con MILLER", "", time.strftime("Exportada el %d/%m/%Y a las %H:%M", ahora), ""]
    for pareja in intercambios:
        hora = str(pareja.get("momento") or "")[:16].replace("T", " ")
        if pareja.get("usuario"):
            lineas.append(f"**Usted** ({hora}): {pareja['usuario']}")
            lineas.append("")
        if pareja.get("miller"):
            lineas.append(f"**MILLER**: {pareja['miller']}")
            lineas.append("")
    ruta.write_text("\n".join(lineas), encoding="utf-8")
    return ruta
