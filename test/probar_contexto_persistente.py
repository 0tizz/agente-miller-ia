"""MILLER · La conversación sobrevive al cierre, y el contexto es más potente.

  1. Se guarda en datos/contexto.json (firmado) poco después de cada cambio y siempre al cerrar; al abrir vuelve entera:
     mensajes (con su intención, foco y si fueron por voz), resumen, archivo y la cuenta de la barrita.
  2. Al compactar, el resumen guarda LO QUE SE CONTESTÓ (no solo los temas); una respuesta fallida no es un hecho.
  3. Lo compactado va al archivo: «¿qué me dijiste de Shakira?» lo encuentra aunque ya no esté en la ventana.
  4. El Chat recibe la conversación para enseñarla al abrir (el resumen primero; lo dicho por voz, marcado).
  5. «Olvida la conversación» la borra también del disco; un archivo ilegible no rompe nada; PURGAR la incluye.
Sin datos reales: todo en carpetas temporales."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import json
import os
import tempfile
import time

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_cp_"))
from cerebro import ventana_contexto as vc  # noqa: E402
from cerebro.ventana_contexto import VentanaContexto  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


base = _Path(tempfile.mkdtemp(prefix="ctx_disco_"))
ruta = base / "contexto.json"
describir = {"REPRODUCIR_MUSICA": "poner música", "PREGUNTA_INTERNET": "consultar internet"}.get


def intercambio(v, frase, intencion, respuesta, foco=None, via="chat"):
    v.agregar("usuario", frase)
    v.anotar_ultimo("usuario", intencion=intencion, foco=foco, tema=foco, resuelto=frase, via=via)
    v.agregar("miller", respuesta)


print("1. Se guarda y vuelve al abrir")
vc.GUARDAR_TRAS_S = 0.3
v = VentanaContexto(capacidad=3000, conservar=4, describir=describir, ruta=ruta)
intercambio(v, "quien es shakira", "PREGUNTA_INTERNET", "Shakira es una cantante colombiana. Fuente: Wikipedia.", "shakira")
intercambio(v, "cuantos anos tiene", "PREGUNTA_INTERNET", "Shakira tiene 49 años.", "shakira", via="voz")
intercambio(v, "pon metallica", "REPRODUCIR_MUSICA", "Afirmativo. Reproduciendo One.", "metallica")
intercambio(v, "que tal el clima en bogota", "PREGUNTA_INTERNET", "Sin conexión a internet, señor.", "clima bogota")
intercambio(v, "hola", "SALUDO", "Buenas noches, señor.")
time.sleep(0.8)
comprobar("poco después de hablar ya está en el disco", ruta.is_file() and len(json.loads(ruta.read_text("utf-8"))["turnos"]) == 10)
texto = v.compactar()
v.cerrar()
w = VentanaContexto(capacidad=3000, conservar=4, describir=describir, ruta=ruta)
n = w.cargar()
comprobar("al abrir vuelven los mensajes", n == 4 and [t["contenido"] for t in w.turnos] == [t["contenido"] for t in v.turnos],
          str(n))
comprobar("con lo que se supo de cada uno (intención, foco, por dónde llegó)",
          w.turnos[0].get("intencion") == "PREGUNTA_INTERNET" and w.turnos[0].get("foco") == "clima bogota")
comprobar("el resumen también", w.resumen and w.resumen["texto"] == texto, str(w.resumen))
comprobar("y el archivo, y la cuenta de la barrita", len(w.archivo) == 3 and w.estado()["total"] == v.estado()["total"]
          and w.estado()["compactaciones"] == 1, str(w.estado()))

print("2. El resumen guarda lo que se contestó")
comprobar("«Lo que le conté»: de cada pregunta, su respuesta", "Lo que le conté:" in texto
          and "shakira: Shakira es una cantante colombiana." in texto and "Shakira tiene 49 años." in texto, texto)
comprobar("sin la fuente", "Wikipedia" not in texto)
comprobar("una respuesta fallida no es un hecho", "Sin conexión" not in texto.split("Lo que le conté:")[1].split(".")[0], texto)

print("3. Buscar en toda la conversación (también en lo archivado)")
r = w.describir_busqueda("shakira")
comprobar("«¿qué me dijiste de Shakira?» lo encuentra en el archivo", r.startswith("Sí, señor: hace un rato me preguntó «")
          and "le contesté:" in r and "Hablamos de eso 2 veces" in r, r)
comprobar("con la pregunta más reciente primero", "«cuantos anos tiene»" in r, r)
comprobar("«¿hablamos de Metallica?»", "One" in w.describir_busqueda("metallica"), w.describir_busqueda("metallica"))
comprobar("de lo que no se habló, lo dice", w.describir_busqueda("el mundial").startswith("En nuestra conversación no hemos"),
          w.describir_busqueda("el mundial"))
comprobar("sin distinguir tildes ni mayúsculas", w.buscar("SHAKÍRA") != [])

comprobar("si entonces no pudo contestar, lo dice (no repite el fallo)",
          "no pude contestarle" in w.describir_busqueda("bogota"), w.describir_busqueda("bogota"))

print("4. Para el Chat al abrir")
chat = w.para_el_chat()
comprobar("primero el resumen guardado", chat[0][0] == "Contexto" and chat[0][1].startswith("Resumen guardado · "))
comprobar("luego los mensajes, con quién los dijo", [q for q, _t, _m in chat[1:]] == ["Tú", "MILLER", "Tú", "MILLER"],
          str([q for q, _t, _m in chat]))
x = VentanaContexto(ruta=None)
intercambio(x, "sube el volumen", "SUBIR_VOLUMEN", "Hecho.", via="voz")
comprobar("lo dicho por voz, marcado", x.para_el_chat()[0][0] == "Tú · voz")

print("5. Olvidar, archivos raros y PURGAR")
w.olvidar()
datos = json.loads(ruta.read_text("utf-8"))
comprobar("«olvida la conversación» la borra también del disco, al momento", datos["turnos"] == [] and datos["resumen"] is None
          and datos["archivo"] == [])
ruta.write_text("{esto no es json", encoding="utf-8")
z = VentanaContexto(ruta=ruta)
comprobar("un archivo ilegible no rompe nada", z.cargar() == 0 and z.turnos == [])
otra = base / "nada.json"
comprobar("sin archivo, empieza vacía", VentanaContexto(ruta=otra).cargar() == 0)
from utilidades import cuota, purga  # noqa: E402
comprobar("PURGAR la borra (con el historial del chat)", "contexto.json" in purga.ARCHIVOS_DATOS)
comprobar("y cuenta en «Lo que sabe» de Espacio", cuota._clasificar(_Path("datos/contexto.json")) == "saber"
          if hasattr(cuota, "_clasificar") else "contexto.json" in cuota._SABER_DATOS)

print("6. En el cerebro: «¿qué me dijiste de…?»")
from cerebro.cerebro import Cerebro  # noqa: E402
from cerebro.conexion import asunto_de_conversacion  # noqa: E402
c = Cerebro.__new__(Cerebro)
casos = {"que me dijiste de shakira": "shakira", "que hablamos de la liga": "liga", "que te pregunte sobre el clima": "clima",
         "hablamos de metallica": "metallica", "recuerdas lo que me dijiste de canberra": "canberra"}
malas = {t: (c.detectar_intencion(t), asunto_de_conversacion(t)) for t, a in casos.items()
         if c.detectar_intencion(t) != "CONVERSACION_SOBRE" or asunto_de_conversacion(t) != a}
comprobar("las entiende y saca de qué", not malas, str(malas))
for frase, intencion, respuesta, foco in (("quien es shakira", "PREGUNTA_INTERNET", "Shakira es una cantante colombiana.", "shakira"),
                                          ("pon metallica", "REPRODUCIR_MUSICA", "Reproduciendo One.", "metallica")):
    c.agregar_contexto("usuario", frase)
    c.ventana_contexto.anotar_ultimo("usuario", intencion=intencion, foco=foco, tema=foco)
    c.agregar_contexto("miller", respuesta)
c.agregar_contexto("usuario", "que me dijiste de ella")
r = c.generar_respuesta("que me dijiste de ella", "CONVERSACION_SOBRE")
comprobar("«¿qué me dijiste de ella?» → de lo último de lo que se habló", "Shakira es una cantante" in r or "One" in r, r)

print()
print("RESULTADO: " + ("OK" if not fallos else f"FALLO ({len(fallos)})"))
_sys.exit(1 if fallos else 0)
