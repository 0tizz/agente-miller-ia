"""MILLER · La conexión entre mensajes (cerebro/conexion.py).

Una frase que solo se entiende por lo de antes se completa con la conversación:
  1. Preguntas de seguimiento sobre lo mismo: «quién es Shakira» → «¿cuántos años tiene?», «¿dónde nació ella?»,
     «¿cuál es su canción más famosa?»; y siguen apuntando a lo mismo pregunta tras pregunta.
  2. «¿Y …?» cambiando una sola cosa: «¿y Karol G?», «¿y en Medellín?».
  3. «¿Y a ti?», «¿y tú?».
  4. «Guárdalo» / «recuerda eso»: guarda lo último que dijo MILLER.
  5. Lo que se entiende solo no se toca; un foco viejo (más de 15 min) ya no vale.
  6. Hablar de la propia conversación: «qué recuerdas de esta conversación», «qué te dije», «qué me dijiste».
  7. Sin decir «Miller»: lo completado cuenta como lo que es (charla), y «más» tras subir el volumen, como orden.
Sin datos reales: el cerebro sin arrancar (Cerebro.__new__), solo con su ventana de contexto."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
from datetime import datetime, timedelta

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_con_"))
from cerebro.cerebro import Cerebro  # noqa: E402
from cerebro.conexion import lo_que_dijo_miller, lo_que_dijo_usted  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


def nuevo():
    return Cerebro.__new__(Cerebro)


def turno(c, frase, intencion=None, foco=None, respuesta=None, **extra):
    """Una frase ya entendida (con lo que se supo de ella) y la respuesta de MILLER."""
    c.agregar_contexto("usuario", frase)
    c.ventana_contexto.anotar_ultimo("usuario", intencion=intencion, foco=foco, tema=foco, resuelto=frase, **extra)
    c.agregar_contexto("miller", respuesta or "De acuerdo, señor.")


def completar(c, frase):
    """Lo que hace procesar(): la frase entra en la conversación y se completa con lo de antes."""
    c.agregar_contexto("usuario", frase)
    r = c._conexion().resolver(frase)
    c.ventana_contexto.anotar_ultimo("usuario", resuelto=r or frase, foco=c._conexion().foco,
                                     intencion=c.detectar_intencion(r or frase))
    c.agregar_contexto("miller", "Respuesta.")
    return r


print("1. Seguir preguntando de lo mismo")
c = nuevo()
turno(c, "quien es shakira", "PREGUNTA_INTERNET", "shakira", "Shakira es una cantante colombiana.")
comprobar("«¿cuántos años tiene?» → de Shakira", completar(c, "cuantos anos tiene") == "cuantos anos tiene shakira")
comprobar("«¿dónde nació ella?» → Shakira", completar(c, "donde nacio ella") == "donde nacio shakira")
comprobar("«¿cuál es su canción más famosa?» → de Shakira",
          completar(c, "cual es su cancion mas famosa") == "cual es cancion mas famosa de shakira")
comprobar("«¿y dónde vive?» sigue siendo de Shakira (no cambia de tema)", completar(c, "y donde vive") == "donde vive shakira")
comprobar("la frase completada queda anotada con su foco", c.ventana_contexto.turnos[-2].get("foco") == "shakira")

c3 = nuevo()
turno(c3, "quien es shakira", "PREGUNTA_INTERNET", "shakira")
turno(c3, "pon metallica", "REPRODUCIR_CANCION", "metallica")
comprobar("una pregunta sigue con lo que se PREGUNTÓ (Shakira), no con la música que se puso después",
          completar(c3, "cuantos anos tiene") == "cuantos anos tiene shakira")

print("2. «¿Y …?» cambiando una cosa")
comprobar("«¿y Karol G?» → la última pregunta, de Karol G", completar(c, "y karol g") == "donde vive karol g")
c2 = nuevo()
turno(c2, "quien es shakira", "PREGUNTA_INTERNET", "shakira")
comprobar("tras «quién es Shakira», «¿y Karol G?» → quién es Karol G", completar(c2, "y karol g") == "quien es karol g")
comprobar("y desde ahí, «¿cuántos años tiene?» ya es de Karol G", completar(c, "cuantos anos tiene") == "cuantos anos tiene karol g")
c = nuevo()
turno(c, "que tal el clima en bogota", "PREGUNTA_INTERNET", "clima bogota", "En Bogotá hay 14 grados.")
comprobar("«¿y en Medellín?» → el clima en Medellín", completar(c, "y en medellin") == "que tal el clima en medellin")
comprobar("«¿y ahora?» no es un tema nuevo", completar(c, "y ahora") is None)

from cerebro.temas import HiloConversacion  # noqa: E402
h = HiloConversacion()
h.anotar("shakira")
h.anotar("karol g")
h.anotar("banda favorita queen")
h.anotar("queen")
comprobar("dos temas distintos con las mismas letras no se funden (shakira / karol g)", h.recientes(5)[1:] == ["karol g", "shakira"],
          str(h.recientes(5)))
comprobar("el mismo tema dicho más corto sí («queen»)", h.recientes(5)[0] == "queen" and len(h.temas) == 3, str(h.temas))

print("3. «¿Y a ti?»")
c = nuevo()
turno(c, "me gusta esta cancion", "ME_GUSTA_CANCION", None, "Anotado, señor.")
comprobar("tras «me gusta esta canción», «¿y a ti?» = ¿te gusta?", completar(c, "y a ti") == "te gusta esta cancion")
c = nuevo()
turno(c, "estoy cansado", "DESCONOCIDA", None, "Lo siento, señor.")
comprobar("tras «estoy cansado», «¿y tú?» = ¿cómo estás?", completar(c, "y tu") == "como estas")

print("4. «Guárdalo»")
c = nuevo()
turno(c, "cual es la capital de australia", "PREGUNTA_INTERNET", "capital australia",
      "La capital de Australia es Canberra. Fuente: Wikipedia.")
r = completar(c, "guardalo")
comprobar("guarda lo último que dijo MILLER (sin la fuente)", r == "recuerda que La capital de Australia es Canberra.", str(r))
comprobar("y eso es «guardar en memoria»", c.detectar_intencion(c.normalizar_texto(r)) == "GUARDAR_MEMORIA",
          c.detectar_intencion(c.normalizar_texto(r)))

print("5. Lo que se entiende solo no se toca")
c = nuevo()
turno(c, "quien es shakira", "PREGUNTA_INTERNET", "shakira")
for frase in ("que hora es", "quien es messi", "pon musica", "sube el volumen", "cuantos anos tiene messi"):
    comprobar(f"«{frase}» queda igual", completar(c, frase) is None)
c = nuevo()
comprobar("sin nada de qué hablar, «¿cuántos años tiene?» no se inventa a quién", completar(c, "cuantos anos tiene") is None)
c = nuevo()
turno(c, "quien es shakira", "PREGUNTA_INTERNET", "shakira")
for t in c.ventana_contexto.turnos:
    t["momento"] = (datetime.now() - timedelta(minutes=30)).isoformat()
comprobar("de lo que se habló hace media hora ya no se da por supuesto", completar(c, "cuantos anos tiene") is None)

print("6. Hablar de la propia conversación")
casos = {"que recuerdas de esta conversacion": "RESUMEN_CONVERSACION", "que te dije antes": "CONVERSACION_USUARIO",
         "que te pregunte": "CONVERSACION_USUARIO", "que fue lo ultimo que te dije": "CONVERSACION_USUARIO",
         "que me dijiste": "CONVERSACION_MILLER", "no te entendi": "CONVERSACION_MILLER",
         "repite lo que dijiste": "CONVERSACION_MILLER"}
c = nuevo()
malas = {t: c.detectar_intencion(t) for t, e in casos.items() if c.detectar_intencion(t) != e}
comprobar("las entiende", not malas, str(malas))
turno(c, "pon metallica", "REPRODUCIR_MUSICA", None, "Afirmativo. Reproduciendo One.")
turno(c, "quien es shakira", "PREGUNTA_INTERNET", "shakira", "Shakira es una cantante colombiana.")
c.agregar_contexto("usuario", "que te dije antes")
r = lo_que_dijo_usted(c.ventana_contexto)
comprobar("«¿qué te dije?»: lo último que dijo usted, sin contar la pregunta",
          r.startswith("Lo último que me dijo fue «quien es shakira»") and "pon metallica" in r, r)
r = lo_que_dijo_miller(c.ventana_contexto)
comprobar("«¿qué me dijiste?»: su última respuesta", r == "Le dije: Shakira es una cantante colombiana.", r)

print("7. Sin decir «Miller»")
c = nuevo()
turno(c, "quien es shakira", "PREGUNTA_INTERNET", "shakira")
c.agregar_contexto("usuario", "cuantos anos tiene")
comprobar("«¿cuántos años tiene?» completada es una pregunta (charla: lleva el nombre fuera de una llamada)",
          c.intencion_sin_nombre("cuantos anos tiene") == "PREGUNTA_INTERNET")

print()
print("RESULTADO: " + ("OK" if not fallos else f"FALLO ({len(fallos)})"))
_sys.exit(1 if fallos else 0)
