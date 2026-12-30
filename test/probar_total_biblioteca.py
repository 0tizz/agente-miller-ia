"""MILLER · test.probar_total_biblioteca: EL TOTAL JUNTO A «BIBLIOTECA MUSICAL» Y EL REFRESCO POR BLOQUES

Con una carpeta TEMPORAL (no toca audios/ ni datos/ reales):
  1. El total cuenta las canciones que enseña la sección Biblioteca musical (las de audios), no lo que no es canción
     ni lo que está en cuarentena, y se actualiza cuando entran o salen canciones.
  2. Mientras se suben canciones o el agente corrige, la biblioteca se repinta por bloques de SUBIDA_BLOQUE, no con
     cada archivo; sin trabajo en curso, con cada cambio; al terminar la subida, se pinta lo que faltaba."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import shutil
import tempfile
from pathlib import Path

import configuracion
from interfaz import entorno
from utilidades import explorador_archivos as ex

fallos = []
E = entorno.ExploradorArchivos


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


class Etiqueta:
    def __init__(self):
        self.texto = ""

    def configure(self, text=None, **_):
        if text is not None:
            self.texto = text


class Falso:
    def __init__(self, **atributos):
        self.__dict__.update(atributos)


def tocar_carpeta(carpeta):
    """Asegura que cambie la marca de tiempo de la carpeta (algunos discos la guardan con poca precisión)."""
    st = os.stat(carpeta)
    os.utime(carpeta, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))


base = Path(tempfile.mkdtemp(prefix="miller_total_"))
try:
    audios = ex.raiz_de(base, "archivos")
    (audios / "cuarentena").mkdir(parents=True)
    (audios / "cuarentena" / "vieja.mp3").write_bytes(b"x")
    for nombre in ("a.mp3", "b.wav", "notas.txt"):
        (audios / nombre).write_bytes(b"x")

    print("1. Total de canciones")
    yo = Falso(base=base, _total_canciones=None, _total_t=-10.0, titulo_franja=Etiqueta(), _n_cola=0)
    yo._texto_titulo = lambda: E._texto_titulo(yo)
    yo._contar_canciones = lambda: E._contar_canciones(yo)
    recontar = lambda forzar=False: E._refrescar_total(yo, forzar)
    comprobar("sin contar todavía, el título es el de siempre", E._texto_titulo(yo) == "Biblioteca musical")
    recontar()
    comprobar("cuenta las canciones de la biblioteca (ni el .txt ni la cuarentena)", yo._total_canciones == 2,
              str(yo._total_canciones))
    comprobar("el título lleva el total", yo.titulo_franja.texto == "Biblioteca musical · 2 canciones", yo.titulo_franja.texto)
    (audios / "c.mp3").write_bytes(b"x")
    recontar()
    comprobar("no recuenta antes de 3 segundos", yo._total_canciones == 2)
    recontar(True)
    comprobar("al refrescar se actualiza: entra una", yo.titulo_franja.texto == "Biblioteca musical · 3 canciones",
              yo.titulo_franja.texto)
    (audios / "a.mp3").unlink()
    (audios / "b.wav").unlink()
    yo._total_t = -10.0
    recontar()
    comprobar("salen dos: una canción, en singular", yo.titulo_franja.texto == "Biblioteca musical · 1 canción",
              yo.titulo_franja.texto)

    print("2. Refresco por bloques")
    pintadas = []
    trabajo = {"sup": ""}
    sup = Falso(ocupado=lambda: trabajo["sup"])
    vista = Falso(base=base, actual=ex.raiz_de(base, "archivos") / "Biblioteca musical", _ultima_vigilancia=0.0,
                  _firma_carpeta=None, _vistos=None, _refresco_pendiente=False, _subiendo=False,
                  audio=Falso(comandos=Falso(supervisor=sup)), _total_canciones=None, _total_t=-10.0,
                  titulo_franja=Etiqueta(), _n_cola=0, recargar=lambda: pintadas.append(len(os.listdir(audios))))
    for nombre in ("_texto_titulo", "_contar_canciones", "_agente_trabajando", "_pintar_ya"):
        setattr(vista, nombre, (lambda f: (lambda *a, **k: f(vista, *a, **k)))(getattr(E, nombre)))
    vista._refrescar_total = lambda forzar=False: E._refrescar_total(vista, forzar)
    vista._nombres_en = E._nombres_en

    def mirar():
        vista._ultima_vigilancia = 0.0
        E._vigilar_carpeta(vista)

    mirar()                                                  # primera mirada: solo toma nota
    comprobar("la primera mirada no repinta", pintadas == [])
    (audios / "d.mp3").write_bytes(b"x")
    tocar_carpeta(audios)
    mirar()
    comprobar("sin trabajo en curso, un cambio se pinta enseguida", len(pintadas) == 1, str(pintadas))

    vista._subiendo = True                                   # empieza una subida de 12 canciones
    bloque = configuracion.SUBIDA_BLOQUE
    for i in range(12):
        (audios / f"subida {i:02d}.mp3").write_bytes(b"x")
        tocar_carpeta(audios)
        mirar()
    repintes = len(pintadas) - 1
    comprobar(f"12 canciones subiendo: se repinta por bloques de {bloque} ({12 // bloque} veces), no 12",
              repintes == 12 // bloque, str(repintes))
    comprobar("mientras sube, el total cambia con cada bloque, no con cada canción",
              vista._total_canciones == 2 + (12 // bloque) * bloque, str(vista._total_canciones))
    vista._subiendo = False
    E._pintar_ya(vista)                                      # lo que hace la subida al terminar
    comprobar("al terminar se pinta lo que faltaba del último bloque", pintadas[-1] == len(os.listdir(audios)))
    comprobar("y el total queda al día", vista.titulo_franja.texto == f"Biblioteca musical · {2 + 12} canciones",
              vista.titulo_franja.texto)

    antes = len(pintadas)
    trabajo["sup"] = "ordenando los nombres"                 # el agente corrige: también por bloques
    for i in range(3):
        (audios / f"subida {i:02d}.mp3").rename(audios / f"Artista - Tema {i}.mp3")
        tocar_carpeta(audios)
        mirar()
    comprobar("el agente corrige 3 (menos de un bloque): no repinta aún", len(pintadas) == antes, str(pintadas[antes:]))
    trabajo["sup"] = ""
    mirar()
    comprobar("cuando el agente termina, repinta una vez", len(pintadas) == antes + 1, str(pintadas[antes:]))
finally:
    shutil.rmtree(base, ignore_errors=True)

print("TODO OK" if not fallos else f"{len(fallos)} FALLO(S)")
if fallos:
    raise SystemExit(1)
