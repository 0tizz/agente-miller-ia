"""MILLER · Prueba de las capacidades locales: documentos, listas, gastos, escucha, fechas, contraseñas, concentración,
exportación y resumen del día. Todo sin internet y con carpetas temporales (no toca datos/ reales)."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
import time
import types
from datetime import date, datetime
from pathlib import Path

try:
    import pygame  # noqa: F401
except ImportError:
    class _M:
        def __getattr__(self, n):
            return lambda *a, **k: None
    pygame = types.ModuleType("pygame"); pygame.mixer = _M(); pygame.mixer.music = _M(); pygame.init = lambda *a, **k: None
    _sys.modules["pygame"] = pygame

from cerebro import locales
from cerebro.locales import LocalesComandos, intencion_local
from utilidades import contrasenas, documentos, escucha, exportar, fechas, gastos, listas, periodos

fallos = []


def comprobar(nombre, condicion, detalle=""):
    print(("OK    " if condicion else "FALLO ") + nombre + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(nombre)


HOY = date(2026, 12, 30)
AHORA = datetime(2026, 12, 30, 12, 30)


# ------------------------------------------------------------ detección de órdenes
ORDENES = [
    ("miller cuanto he escuchado hoy", "ESCUCHA_TOTAL"),
    ("cuantas canciones escuche esta semana", "ESCUCHA_TOTAL"),
    ("miller cuales son mis artistas mas escuchados", "ESCUCHA_TOTAL"),
    ("miller anota en pendientes llamar al medico", "LISTA_AGREGAR"),
    ("miller agrega leche a la lista de compras", "LISTA_AGREGAR"),
    ("miller que tengo pendiente", "LISTA_VER"),
    ("miller que hay en la lista de compras", "LISTA_VER"),
    ("miller marca hecho el pendiente dos", "LISTA_HECHO"),
    ("miller quita el pendiente tres", "LISTA_QUITAR"),
    ("miller gaste 45 mil en almuerzo", "GASTO_AGREGAR"),
    ("miller anota un gasto de 20 mil en gasolina", "GASTO_AGREGAR"),
    ("miller cuanto he gastado esta semana", "GASTO_TOTAL"),
    ("miller borra el ultimo gasto", "GASTO_BORRAR_ULTIMO"),
    ("miller genera una contrasena de 20 caracteres", "CONTRASENA"),
    ("miller modo concentracion de 50 minutos", "CONCENTRACION"),
    ("miller pon un pomodoro", "CONCENTRACION"),
    ("miller cuantos dias faltan para navidad", "DIAS_FECHA"),
    ("miller cuantos dias pasaron desde el 1 de enero", "DIAS_FECHA"),
    ("miller indexa mis documentos", "INDEXAR_DOCUMENTOS"),
    ("miller busca en mis documentos el plan de viaje", "BUSCAR_DOCUMENTOS"),
    ("miller resume el archivo plan de viaje", "RESUMIR_DOCUMENTO"),
    ("miller exporta la conversacion", "EXPORTAR_CONVERSACION"),
    ("miller guarda la conversacion en un archivo", "EXPORTAR_CONVERSACION"),
    ("miller como va mi dia", "RESUMEN_DIA"),
    ("miller resumen de mi dia", "RESUMEN_DIA"),
]
# Órdenes que ya existían: no deben robarse
ANTERIORES = [
    ("miller que canciones escuche hoy", None),          # eso lo atiende MUSICA_DEL_DIA, no esta capacidad
    ("miller pon la musica suave", None),
    ("miller que hora es", None),
    ("miller cuanto es doce por cuatro", None),
    ("miller limpia el chat", None),
    ("miller anota una idea en la pizarra", None),
]
print("== Detección de órdenes")
for frase, esperado in ORDENES:
    real = intencion_local(frase)
    comprobar(f"«{frase}» -> {esperado}", real == esperado, f"salió {real}")
for frase, esperado in ANTERIORES:
    real = intencion_local(frase)
    comprobar(f"no roba: «{frase}»", real == esperado, f"salió {real}")
comprobar("todas las intenciones nuevas están en SIN_NOMBRE (requieren «Miller»)",
          set(locales.DESCRIPCIONES) <= locales.SIN_NOMBRE and "EXPORTAR_CONVERSACION" in locales.SIN_NOMBRE)

# ------------------------------------------------------------ periodos y escucha
print("== Periodos y escucha")
comprobar("periodo: «esta semana»", periodos.periodo_de("cuanto he escuchado esta semana") == "semana")
comprobar("periodo: «en total» gana a «hoy»", periodos.periodo_de("en total hoy") == "total")
comprobar("periodo: sin nada claro usa el defecto", periodos.periodo_de("cuanto", defecto="mes") == "mes")
comprobar("en_periodo: hoy solo cuenta el mismo día",
          periodos.en_periodo("2026-12-30", "hoy", HOY) and not periodos.en_periodo("2026-12-29", "hoy", HOY))
comprobar("en_periodo: la semana cubre 6 días atrás y no 7",
          periodos.en_periodo("2026-12-24", "semana", HOY) and not periodos.en_periodo("2026-12-23", "semana", HOY))
comprobar("en_periodo: el mes no pasa de diciembre", not periodos.en_periodo("2026-11-30", "mes", HOY))
MEMORIA = {"diario": {
    "2026-12-30": {"minutos": 75.5, "reproducciones": 12, "artistas": {"Shakira": 5, "Metallica": 3},
                   "canciones": {"Hips Don't Lie": 4}},
    "2026-12-25": {"minutos": 30.0, "reproducciones": 4, "artistas": {"Metallica": 4}, "canciones": {"Enter Sandman": 2}},
    "2026-11-10": {"minutos": 100.0, "reproducciones": 9, "artistas": {"Queen": 9}, "canciones": {}},
}}
r = escucha.resumen(MEMORIA, "hoy", hoy=HOY)
comprobar("escucha hoy: minutos y reproducciones", r["minutos"] == 75.5 and r["reproducciones"] == 12, str(r))
comprobar("escucha hoy: artista más sonado", r["artistas"][0] == "Shakira", str(r["artistas"]))
r = escucha.resumen(MEMORIA, "semana", hoy=HOY)
comprobar("escucha semana: suma los días de la semana", r["minutos"] == 105.5 and r["artistas"][0] == "Metallica", str(r))
r = escucha.resumen(MEMORIA, "total", hoy=HOY)
comprobar("escucha total: incluye noviembre", r["minutos"] == 205.5, str(r["minutos"]))
comprobar("escucha: sin datos responde None", escucha.resumen({}, "hoy", hoy=HOY) is None)
comprobar("duración: 75,5 min son «1 hora y 16 minutos»", escucha.duracion(75.5) == "1 hora y 16 minutos",
          escucha.duracion(75.5))
comprobar("duración: 1 minuto en singular", escucha.duracion(1) == "1 minuto")

# ------------------------------------------------------------ fechas
print("== Fechas")
comprobar("navidad desde el 30 de diciembre: 360 días",
          fechas.calcular("cuantos dias faltan para navidad", hoy=HOY) == "Faltan 360 días para navidad, señor.",
          fechas.calcular("cuantos dias faltan para navidad", hoy=HOY))
comprobar("«el 25 de diciembre» con año si cambia",
          "de 2027" in (fechas.calcular("cuantos dias faltan para el 25 de diciembre", hoy=HOY) or ""))
comprobar("«desde el 1 de enero» cuenta los días pasados",
          fechas.calcular("cuantos dias pasaron desde el 1 de enero", hoy=HOY) ==
          "Desde el 1 de enero han pasado 363 días, señor.", fechas.calcular("cuantos dias pasaron desde el 1 de enero", hoy=HOY))
comprobar("hoy mismo: «Hoy es…»",
          (fechas.calcular("cuantos dias faltan para el 30 de diciembre", hoy=HOY) or "").startswith("Hoy es"))
comprobar("singular: «Faltan 1 día»", fechas.calcular("cuantos dias faltan para el 31 de diciembre", hoy=HOY)
          == "Faltan 1 día para el 31 de diciembre, señor.")
comprobar("fecha pasada con año: «fue hace»",
          "fue hace 5 días" in (fechas.calcular("cuantos dias faltan para el 25 de diciembre de 2026", hoy=HOY) or ""))
comprobar("sin fecha no inventa", fechas.calcular("cuantos dias faltan", hoy=HOY) is None)

# ------------------------------------------------------------ gastos
print("== Gastos")
comprobar("monto: «45 mil» = 45000", gastos.monto_en("gasté 45 mil en almuerzo") == 45000)
comprobar("monto: en palabras «cuarenta y cinco mil»", gastos.monto_en("cuarenta y cinco mil en almuerzo") == 45000)
comprobar("monto: «dos millones»", gastos.monto_en("dos millones de arriendo") == 2000000)
comprobar("monto: cifra exacta", gastos.monto_en("gaste 20000 en gasolina") == 20000)
comprobar("monto: ninguno da None", gastos.monto_en("hola miller") is None)
comprobar("concepto: lo que sigue a «en»", gastos.concepto_en("gasté 45 mil en almuerzo") == "almuerzo")
comprobar("concepto: sin preposición es «varios»", gastos.concepto_en("gaste 45000") == "varios")
comprobar("pesos con punto de miles", gastos.pesos(45000) == "45.000 pesos" and gastos.pesos(2000000) == "2.000.000 pesos")

# ------------------------------------------------------------ listas
print("== Listas")
comprobar("lista: el nombre sale de la frase", listas.nombre_de("que hay en la lista de compras") == "compras"
          and listas.nombre_de("anota en pendientes") == "pendientes")

# ------------------------------------------------------------ contraseñas
print("== Contraseñas")
clave = contrasenas.generar(16)
comprobar("contraseña: 16 caracteres", len(clave) == 16, str(len(clave)))
comprobar("contraseña: tiene minúscula, mayúscula, cifra y símbolo",
          any(c.islower() for c in clave) and any(c.isupper() for c in clave)
          and any(c.isdigit() for c in clave) and any(c in contrasenas.SIMBOLOS for c in clave))
comprobar("contraseña: el mínimo es 8 y el máximo 64",
          len(contrasenas.generar(2)) == 8 and len(contrasenas.generar(500)) == 64)
comprobar("contraseñas distintas cada vez", contrasenas.generar() != contrasenas.generar())
from utilidades import plataforma as _plataforma
comprobar("sin programa de portapapeles, copiar devuelve False (y no muestra nada)",
          contrasenas.copiar("x") is False if _plataforma._orden_portapapeles() is None else True)

# ------------------------------------------------------------ exportar
print("== Exportar")
with tempfile.TemporaryDirectory() as tmp:
    ruta = exportar.escribir([{"momento": "2026-12-30T12:00:00", "usuario": "hola", "miller": "buenas"}],
                             Path(tmp) / "exp")
    texto = ruta.read_text(encoding="utf-8")
    comprobar("exportar: crea el archivo Markdown", ruta.suffix == ".md" and ruta.exists())
    comprobar("exportar: separa usted y MILLER", "**Usted** (2026-12-30 12:00): hola" in texto
              and "**MILLER**: buenas" in texto, texto[:120])

# ------------------------------------------------------------ documentos (índice local)
print("== Documentos")
with tempfile.TemporaryDirectory() as tmp:
    carpeta = Path(tmp) / "docs"
    (carpeta / ".oculto").mkdir(parents=True)
    (carpeta / "plan_viaje.txt").write_text(
        "Plan de viaje a Cartagena. Reservar hotel frente al mar. Comprar tiquetes de avión para enero. "
        "El viaje dura cinco días.", encoding="utf-8")
    (carpeta / "notas_trabajo.md").write_text(
        "Notas del proyecto de software. Revisar el código del reproductor. Preparar la presentación del proyecto.",
        encoding="utf-8")
    (carpeta / "receta.txt").write_text(
        "Receta de sancocho. Cocinar la carne con yuca y plátano. Servir caliente con arroz.", encoding="utf-8")
    (carpeta / ".oculto" / "secreto.txt").write_text("contraseña secreta del banco", encoding="utf-8")
    (carpeta / "imagen.png").write_bytes(b"\x89PNG")
    datos = Path(tmp) / "datos"
    datos.mkdir()
    docs = documentos.Documentos(carpetas=[carpeta], ruta=datos / "documentos.json")
    r = docs.indexar()
    comprobar("índice: indexa solo los textos (3), ni oculto ni imagen", r["total"] == 3 and r["nuevos"] == 3, str(r))
    r = docs.indexar()
    comprobar("índice: si nada cambió no reindexa", r["nuevos"] == 0 and r["actualizados"] == 0, str(r))
    hallados = docs.buscar("viaje cartagena", n=3)
    comprobar("buscar: el documento correcto va primero", hallados and hallados[0][0] == "plan_viaje", str(hallados))
    comprobar("buscar: la frase contiene la palabra buscada", hallados and "Cartagena" in hallados[0][2],
              hallados[0][2] if hallados else "")
    comprobar("buscar: sin acentos encuentra «avión» con «avion»",
              docs.buscar("tiquetes avion")[0][0] == "plan_viaje")
    comprobar("buscar: una palabra que no existe no devuelve nada", docs.buscar("zeppelin") == [])
    comprobar("encontrar: por parte del nombre", docs.encontrar("plan viaje") and
              Path(docs.encontrar("plan viaje")).name == "plan_viaje.txt")
    comprobar("encontrar: nombre inexistente da None", docs.encontrar("inexistente") is None)
    frases = docs.resumir(carpeta / "plan_viaje.txt", frases=2)
    comprobar("resumir: a lo sumo las frases pedidas, en orden", 1 <= len(frases) <= 2)
    # cambiar un archivo y quitar otro
    (carpeta / "plan_viaje.txt").write_text("Plan nuevo: viaje a Santa Marta en marzo con amigos.", encoding="utf-8")
    os.utime(carpeta / "plan_viaje.txt", (time.time() + 20, time.time() + 20))
    (carpeta / "receta.txt").unlink()
    r = docs.indexar()
    comprobar("índice: cambia lo modificado y quita lo borrado", r["actualizados"] == 1 and r["quitados"] == 1, str(r))
    docs2 = documentos.Documentos(carpetas=[carpeta], ruta=datos / "documentos.json")
    comprobar("índice: se guarda y se recupera tras reiniciar", len(docs2.indice) == 2)
    comprobar("buscar tras cambios: lo nuevo aparece", docs2.buscar("Santa Marta")[0][0] == "plan_viaje")

def _sin_portapapeles(comandos):
    original = contrasenas.copiar
    contrasenas.copiar = lambda t: False
    try:
        return comandos.generar_contrasena("genera una contrasena")
    finally:
        contrasenas.copiar = original

# ------------------------------------------------------------ comandos con datos temporales
print("== Comandos (con datos temporales)")


class _Alarmas:
    def __init__(self):
        self.textos = []

    def crear(self, texto, ahora=None):
        self.textos.append(texto)
        return "Alarma en 50 minutos (2:20 p. m.)."


class _Comandos(LocalesComandos):
    def __init__(self, carpeta, datos):
        self.alarmas = _Alarmas()
        self.reproductor = None
        self._servicio_documentos = documentos.Documentos(carpetas=[carpeta], ruta=datos / "documentos.json")
        self._servicio_listas = listas.Listas(ruta=datos / "listas.json")
        self._servicio_gastos = gastos.Gastos(ruta=datos / "gastos.json")

    def _memoria_musical(self):
        hoy = time.strftime("%Y-%m-%d")
        return {"diario": {hoy: {"minutos": 42.0, "reproducciones": 6, "artistas": {"Shakira": 4},
                                 "canciones": {"Hips Don't Lie": 2}}}}


with tempfile.TemporaryDirectory() as tmp:
    carpeta = Path(tmp) / "docs"
    carpeta.mkdir()
    (carpeta / "plan_viaje.txt").write_text("Plan de viaje a Cartagena. Comprar tiquetes para enero.", encoding="utf-8")
    datos = Path(tmp) / "datos"
    datos.mkdir()
    c = _Comandos(carpeta, datos)

    comprobar("pendientes: anotar con la forma «anota en pendientes…»",
              c.lista_agregar("Miller, anota en pendientes: Llamar al médico.") ==
              "Anotado en pendientes, señor: Llamar al médico.")
    comprobar("compras: anotar con «agrega leche a la lista de compras»",
              c.lista_agregar("agrega leche a la lista de compras") == "Anotado en compras, señor: leche.")
    comprobar("ver: lista numerada solo con lo que falta",
              c.lista_ver("que tengo pendiente") == "En pendientes tiene 1 sin hacer: 1, Llamar al médico.")
    comprobar("hecho: marca el número que oyó", c.lista_hecho("marca hecho el pendiente uno") ==
              "Listo, señor: Llamar al médico queda hecho.")
    comprobar("ver: ya no aparece lo hecho", c.lista_ver("que tengo pendiente") == "No tiene nada en pendientes, señor.")
    comprobar("quitar: número fuera de rango", "No hay un número 5" in c.lista_quitar("quita el pendiente cinco"))
    comprobar("compras: quitar", c.lista_quitar("quita la compra uno") == "Quité leche de compras, señor.")
    comprobar("agregar sin decir qué: pregunta", c.lista_agregar("anota en pendientes") == "¿Qué agrego a pendientes, señor?")

    comprobar("gasto: anota con monto y concepto",
              c.gasto_agregar("gasté 45 mil en almuerzo").startswith("Anotado, señor: 45.000 pesos en almuerzo."))
    comprobar("gasto: sin monto pide el monto", "No escuché cuánto" in c.gasto_agregar("gasté en almuerzo"))
    comprobar("gasto: total del mes", c.gasto_total("cuanto he gastado este mes") ==
              "Ha gastado 45.000 pesos este mes, en 1 gasto, señor.")
    comprobar("gasto: borrar el último", c.gasto_borrar_ultimo("borra el ultimo gasto") ==
              "Quité el último gasto: 45.000 pesos en almuerzo, señor.")
    comprobar("gasto: sin gastos avisa", c.gasto_total("cuanto he gastado este mes") ==
              "No tiene gastos anotados este mes, señor.")

    comprobar("documentos: indexar", c.indexar_documentos("indexa mis documentos").startswith("Listo, señor. Tengo 1 documento"))
    frase = c.buscar_documentos("busca en mis documentos viaje")
    comprobar("documentos: buscar encuentra el archivo", frase.startswith("Encontré 1 documento, señor. El más cercano es plan_viaje"),
              frase)
    comprobar("documentos: resumir un archivo indexado", c.resumir_documento("resume el archivo plan de viaje").startswith(
        "Resumen de plan_viaje, señor:"))
    comprobar("documentos: resumir uno que no existe lo dice", "No encuentro" in c.resumir_documento("resume el archivo zeppelin"))

    comprobar("escucha: cuánto ha escuchado hoy",
              c.escucha_total("cuanto he escuchado hoy") ==
              "Ha escuchado 42 minutos de música hoy, en 6 reproducciones. Su artista más sonado es Shakira.")
    comprobar("escucha: artistas más sonados", "Sus artistas más sonados: Shakira" in
              c.escucha_total("mis artistas mas escuchados hoy"))
    comprobar("fechas: responde algo con la cuenta", c.dias_fecha("cuantos dias faltan para navidad").endswith("señor."))
    comprobar("fechas: sin fecha lo dice", "No reconozco la fecha" in c.dias_fecha("cuantos dias faltan"))

    comprobar("concentración: alarma de 50 minutos", "50 minutos" in c.concentracion("modo concentracion de 50 minutos")
              and "50 minutos" in c.alarmas.textos[-1], str(c.alarmas.textos))
    original_crear = c.alarmas.crear
    c.alarmas.crear = lambda texto, ahora=None: "¿A qué hora, señor? Por ejemplo: a las 9 y 20."
    try:
        comprobar("concentración: si la alarma no se pone, dice por qué",
                  c.concentracion("modo concentracion de 40 minutos") == "¿A qué hora, señor? Por ejemplo: a las 9 y 20.")
    finally:
        c.alarmas.crear = original_crear
    comprobar("concentración: por defecto 25 minutos", "25 minutos" in c.concentracion("pon un pomodoro"))

    resumen = c.resumen_dia("como va mi dia")
    comprobar("resumen del día: empieza por «Hoy, señor» y dice lo escuchado", resumen.startswith("Hoy, señor:")
              and "42 minutos" in resumen, resumen)

    # contraseña: lo que se copia no se dice
    capturado = {}
    original = contrasenas.copiar
    contrasenas.copiar = lambda t: capturado.setdefault("clave", t) and True
    try:
        respuesta = c.generar_contrasena("genera una contrasena de 12 caracteres")
    finally:
        contrasenas.copiar = original
    comprobar("contraseña: se copia de 12 caracteres", len(capturado.get("clave", "")) == 12)
    comprobar("contraseña: la respuesta no dice la clave", capturado.get("clave", "x") not in respuesta
              and "portapapeles" in respuesta, respuesta)
    comprobar("contraseña: sin portapapeles no la muestra",
              "No pude copiarla" in _sin_portapapeles(c))

print("")
if fallos:
    print(f"{len(fallos)} FALLO(S):")
    for f in fallos:
        print("  -", f)
    raise SystemExit(1)
print("Todas las pruebas de capacidades pasaron.")

