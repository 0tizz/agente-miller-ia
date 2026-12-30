"""MILLER · test.probar_despertador_volumen: volumen en palabras, despertador de todos los días y seguimientos.
No toca datos reales: el despertador se prueba con un archivo temporal."""
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ["MILLER_DIR_SEGURIDAD"] = tempfile.mkdtemp(prefix="msec_despertador_")

from cerebro.cerebro import Cerebro  # noqa: E402
from cerebro import entendimiento  # noqa: E402
from utilidades import alarmas  # noqa: E402

fallos = 0


def comprobar(nombre, condicion, detalle=""):
    global fallos
    fallos += not condicion
    print(f"  {'OK   ' if condicion else 'FALLO'} {nombre} {'' if condicion else detalle}")


print("1. Volumen dicho en palabras, en cifras y por ciento")
c = object.__new__(Cerebro)
casos = [
    ("pon el volumen al 15 %", "ESTABLECER_VOLUMEN", 15),
    ("pon el volumen al quince por ciento", "ESTABLECER_VOLUMEN", 15),
    ("pon el volumen al treinta y tres por ciento", "ESTABLECER_VOLUMEN", 33),
    ("volumen al 33%", "ESTABLECER_VOLUMEN", 33),
    ("pon el volumen en 33 por ciento", "ESTABLECER_VOLUMEN", 33),
    ("pon el volumen al cien por ciento", "ESTABLECER_VOLUMEN", 100),
    ("pon el volumen al maximo", "ESTABLECER_VOLUMEN", 100),
    ("pon el volumen a la mitad", "ESTABLECER_VOLUMEN", 50),
    ("pon el volumen al cero", "ESTABLECER_VOLUMEN", 0),
    ("33 por ciento", "ESTABLECER_VOLUMEN", 33),
]
for frase, intencion, numero in casos:
    comprobar(f"{frase!r}", c.detectar_intencion(frase) == intencion and c.extraer_porcentaje_volumen(frase) == numero,
              f"{c.detectar_intencion(frase)} {c.extraer_porcentaje_volumen(frase)}")
comprobar("«reproduce la canción» sigue siendo reproducir",
          c.detectar_intencion("reproduce la cancion") == "REPRODUCIR_CANCION")
comprobar("respuesta suelta cuando se pidió el volumen: «quince»",
          c.extraer_porcentaje_volumen("quince") == 15)
comprobar("respuesta suelta: «treinta y tres por ciento»",
          c.extraer_porcentaje_volumen("treinta y tres por ciento") == 33)
comprobar("una frase sin número no da volumen", c.extraer_porcentaje_volumen("nada de eso") is None)

print("2. Despertador: el día, la hora y el de todos los días")
ahora = datetime(2026, 12, 22, 16, 40)
comprobar("«mañana» con hora de la mañana", alarmas.interpretar_momento(
    "miller mañana despiertame a las 6", ahora, despertar=True)[0] == datetime(2026, 12, 23, 6, 0))
comprobar("«de la mañana» no cuenta como mañana", alarmas.interpretar_momento(
    "pon alarma a las 9 de la mañana", ahora)[0] == datetime(2026, 12, 23, 9, 0))
comprobar("«pasado mañana»", alarmas.interpretar_momento(
    "despiertame pasado mañana a las 7", ahora, despertar=True)[0] == datetime(2026, 12, 24, 7, 0))
comprobar("sin periodo y ya pasó: la de la mañana siguiente", alarmas.interpretar_momento(
    "despiertame a las 6", ahora, despertar=True)[0] == datetime(2026, 12, 23, 6, 0))
comprobar("«de la tarde» en un despertador", alarmas.interpretar_momento(
    "despiertame a las 6 de la tarde", ahora, despertar=True)[0] == datetime(2026, 12, 22, 18, 0))
comprobar("es un despertador", alarmas.es_despertador("miller despiertame a las 6"))
comprobar("una alarma normal no lo es", not alarmas.es_despertador("pon alarma a las 6"))

ruta = Path(tempfile.mkdtemp(prefix="alarmas_")) / "alarmas.json"
g = alarmas.GestorAlarmas(ruta=ruta)
diarias = [a for a in g._alarmas if a["diaria"]]
comprobar("por defecto hay un despertador diario", len(diarias) == 1 and diarias[0]["rutina"])
comprobar("el despertador por defecto es a las 05:30",
          diarias and diarias[0]["cuando"].strftime("%H:%M") == "05:30")

r = g.crear("miller mañana despiertame a las 6", ahora)
comprobar("la orden de mañana se entiende", "Despertador" in r and "6:00" in r, r)
comprobar("el despertador de ese día pasa al siguiente",
          any(a["diaria"] and a["cuando"] == datetime(2026, 12, 24, 5, 30) for a in g._alarmas), str(g._alarmas))
comprobar("la de las 6 es de despertar", any(a["rutina"] and not a["diaria"] and a["cuando"] == datetime(2026, 12, 23, 6, 0)
                                             for a in g._alarmas))

r = g.crear("pon el despertador todos los dias a las 7", datetime(2026, 12, 22, 4, 0))
comprobar("«todos los días» reemplaza el diario", "todos los días" in r, r)
comprobar("solo queda un despertador diario", sum(1 for a in g._alarmas if a["diaria"]) == 1)
comprobar("ese es el de las 7", any(a["diaria"] and a["cuando"].strftime("%H:%M") == "07:00" for a in g._alarmas))

g.cancelar("cancela el despertador")
comprobar("cancelar el despertador deja la hora habitual", any(a["diaria"] for a in g._alarmas))
g2 = alarmas.GestorAlarmas(ruta=ruta)
comprobar("y la habitual sigue al reiniciar", any(a["diaria"] for a in g2._alarmas))

print("2b. Hora habitual y hora establecida")
rh = os.path.join(tempfile.mkdtemp(prefix="alarmas_hab_"), "alarmas.json")
gh = alarmas.GestorAlarmas(ruta=rh)
# «mañana» al cancelar se cuenta desde hoy: la escena va con la fecha del día en que se ejecuta la prueba.
noche = datetime.now().replace(hour=20, minute=0, second=0, microsecond=0)
gh.crear("miller mañana despiértame a las 6", noche)
comprobar("una hora establecida para mañana", any(a["rutina"] and not a["diaria"] for a in gh._alarmas))
comprobar("mañana la habitual salta ese día",
          all(a["cuando"].date() != (noche + timedelta(days=1)).date() for a in gh._alarmas if a["diaria"]))
gh.cancelar("cancela la hora establecida de mañana")
comprobar("cancelar la hora establecida deja la habitual", any(a["diaria"] for a in gh._alarmas)
          and not any(a["rutina"] and not a["diaria"] for a in gh._alarmas))
gh.crear("cambia la hora habitual a las 6", noche)
comprobar("cambiar la hora habitual", gh._hora_habitual == (6, 0) and any(a["diaria"] and a["cuando"].hour == 6 for a in gh._alarmas))
gh.cancelar("cancela el despertador")
comprobar("«cancela el despertador» sin hora establecida no quita la habitual",
          any(a["diaria"] for a in gh._alarmas))
gh.cancelar("quita el despertador de todos los días")
comprobar("quitar el despertador de todos los días lo desactiva", not any(a["diaria"] for a in gh._alarmas))
comprobar("y queda desactivado al reiniciar", not any(a["diaria"] for a in alarmas.GestorAlarmas(ruta=rh)._alarmas))
gh.crear("despiértame todos los días a las 7", noche)
comprobar("«despiértame todos los días» vuelve a poner la habitual", gh._hora_habitual == (7, 0))
comprobar("mañana a las 6 queda como hora establecida", gh.crear("despiértame mañana a las 6", noche).startswith("Despertador")
          and any(a["rutina"] and not a["diaria"] and a["cuando"].hour == 6 for a in gh._alarmas))
comprobar("«cambia el despertador a las 8» cambia la hora establecida",
          "establecida" not in gh.crear("cambia el despertador a las 8", noche)
          and any(a["rutina"] and not a["diaria"] and a["cuando"].hour == 8 for a in gh._alarmas))
comprobar("hora habitual se mantiene a las 7", gh._hora_habitual == (7, 0))

print("3. El despertador suena y se repite al día siguiente")
g3 = alarmas.GestorAlarmas(ruta=Path(tempfile.mkdtemp(prefix="alarmas_")) / "a.json")
for a in g3._alarmas:
    a["cuando"] = datetime.now().replace(microsecond=0)        # ya vencida
g3._vuelta()
vencidas = g3.tomar_vencidas()
comprobar("la vencida sale para dar el informe", vencidas and vencidas[0]["rutina"])
comprobar("y queda programada para mañana",
          any(a["diaria"] and a["cuando"] > datetime.now() for a in g3._alarmas))

print("4. Cambiar, cancelar la última y contexto")
g4 = alarmas.GestorAlarmas(ruta=Path(tempfile.mkdtemp(prefix="alarmas_")) / "b.json")
g4.crear("pon alarma a las 9 y 20", datetime(2026, 12, 22, 8, 0))
g4.crear("mejor cambia la alarma a las 10 y 10", datetime(2026, 12, 22, 8, 0))
comprobar("«mejor» reemplaza la anterior", sum(1 for a in g4._alarmas if not a["diaria"]) == 1)
comprobar("y queda la nueva", any(a["cuando"].strftime("%H:%M") == "10:10" for a in g4._alarmas))
g4.cancelar("cancela la ultima alarma")
comprobar("cancelar la última la quita", not any(not a["diaria"] for a in g4._alarmas))
comprobar("una hora sin alarma no quita otra",
          "No tengo" in g4.cancelar("cancela la alarma de las 3") and any(a["diaria"] for a in g4._alarmas))

ctx = entendimiento.ContextoOrdenes()
ctx.registrar("ESTABLECER_VOLUMEN", "pon el volumen al 20 %")
comprobar("«ahora al cuarenta» cambia el volumen", ctx.resolver("ahora al cuarenta") == "pon el volumen al 40 %",
          str(ctx.resolver("ahora al cuarenta")))
comprobar("«quince» solo también", ctx.resolver("quince") == "pon el volumen al 15 %")
ctx2 = entendimiento.ContextoOrdenes()
ctx2.registrar("ALARMA", "miller despiertame a las 6")
comprobar("«mejor a las 7» cambia el despertador", ctx2.resolver("mejor a las 7") == "cambia el despertador a las 7",
          str(ctx2.resolver("mejor a las 7")))
comprobar("«cancélala» cancela la última", ctx2.resolver("cancelala") == "cancela la ultima alarma")
ctx3 = entendimiento.ContextoOrdenes()
ctx3.registrar("ALARMA", "pon alarma a las 9")
comprobar("«cambiala a las 8» en alarma normal", ctx3.resolver("cambiala a las 8") == "cambia la alarma a las 8",
          str(ctx3.resolver("cambiala a las 8")))
comprobar("una frase cualquiera no cambia nada", ctx3.resolver("hola que tal") is None)

print()
print("TODO CORRECTO" if fallos == 0 else f"{fallos} FALLO(S)")
sys.exit(1 if fallos else 0)
