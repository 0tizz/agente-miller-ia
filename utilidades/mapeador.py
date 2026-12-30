"""MILLER · Mapeador: escribe MAPA.txt, el índice del programa (archivos, clases y funciones con su línea).

Sirve para ir directo al sitio sin leer archivos enteros. Se usa así, desde la carpeta de MILLER:
    python utilidades/mapeador.py                 rehace MAPA.txt
    python utilidades/mapeador.py volumen fundido  busca esas palabras en el mapa y no escribe nada
"""
import ast
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETAS = ("", "interfaz", "cerebro", "audio", "voz", "utilidades")


def _primera(nodo):
    texto = (ast.get_docstring(nodo) or "").strip().split("\n")[0]
    return texto if len(texto) <= 110 else texto[:109] + "…"


def mapear(ruta):
    """Líneas del mapa de un archivo: su resumen, sus clases con métodos y sus funciones."""
    codigo = ruta.read_text(encoding="utf-8")
    arbol = ast.parse(codigo)
    nombre = ruta.relative_to(RAIZ).as_posix()
    lineas = [f"## {nombre} ({len(codigo.splitlines())} líneas) {_primera(arbol)}".rstrip()]
    funciones = (ast.FunctionDef, ast.AsyncFunctionDef)
    sueltas = [f"{n.name}:{n.lineno}" for n in arbol.body if isinstance(n, funciones)]
    if sueltas:
        lineas.append("  " + " ".join(sueltas))
    for clase in (n for n in arbol.body if isinstance(n, ast.ClassDef)):
        lineas.append(f"  {clase.name}:{clase.lineno} · " +
                      " ".join(f"{m.name}:{m.lineno}" for m in clase.body if isinstance(m, funciones)))
    return lineas


def construir():
    salida = ["# MAPA DE MILLER · nombre:línea · lo escribe utilidades/mapeador.py (no editar a mano)"]
    for carpeta in CARPETAS:
        for ruta in sorted((RAIZ / carpeta).glob("*.py")):
            if ruta.name == "__init__.py":
                continue
            try:
                salida += mapear(ruta)
            except (SyntaxError, UnicodeDecodeError) as error:
                salida.append(f"## {ruta.name} (no se pudo leer: {error})")
    return salida


if __name__ == "__main__":
    mapa = construir()
    buscadas = [p.lower() for p in sys.argv[1:]]
    if buscadas:
        archivo = ""
        for linea in mapa[1:]:
            if linea.startswith("## "):
                archivo = linea.split()[1]
            for trozo in linea.split():
                if ":" in trozo and any(p in trozo.lower() for p in buscadas):
                    print(f"{archivo}  {trozo}")
    else:
        (RAIZ / "MAPA.txt").write_text("\n".join(mapa) + "\n", encoding="utf-8")
        print(f"MAPA.txt escrito: {len(mapa)} líneas.")
