"""MILLER · Prueba de la conversación fluida (seguimiento sin nombre y modo llamada)."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import time
from voz.conversacion import Conversacion
fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


c = Conversacion(ventana=0.5, fin_inactividad=0.6)
print("1. Seguimiento tras una respuesta")
comprobar(not c.acepta_sin_nombre(), "sin respuesta previa exige el nombre")
c.abrir_seguimiento()
comprobar(c.acepta_sin_nombre() and c.en_seguimiento(), "justo después acepta sin nombre")
time.sleep(0.6)
comprobar(not c.acepta_sin_nombre(), "pasada la ventana vuelve a exigir el nombre")
print("2. Modo llamada")
for t in ("modo llamada", "Miller, hablemos", "conversemos", "activar modo llamada", "activa el modo llamada",
          "miller hablemos un rato", "quiero hablar contigo", "inicia la llamada"):
    comprobar(c.es_inicio(t), f"'{t}' inicia llamada")
for t in ("fin de la llamada", "cuelga", "desactiva el modo llamada", "sal del modo llamada"):
    comprobar(c.es_fin(t), f"'{t}' cuelga")
comprobar(not c.es_fin("eso es todo"), "'eso es todo' fuera de una llamada no cuelga nada")
comprobar(not c.es_inicio("pon musica") and not c.es_fin("pon musica"), "una orden normal no inicia ni cuelga")
comprobar(not c.es_inicio("limpia la conversacion") and not c.es_inicio("borra la conversacion"),
          "«limpia la conversación» no es el modo llamada")
avisos = []
c.al_cambiar = avisos.append
c.iniciar_llamada()
comprobar(avisos and avisos[-1] is not None, "al empezar avisa a la ventana (píldora «En llamada»)")
comprobar(c.es_fin("eso es todo") and c.es_fin("corto"), "en llamada, 'eso es todo' y 'corto' cuelgan")
comprobar(c.solo_ordenes() is False, "en llamada la ventana no es «solo órdenes»")
time.sleep(0.4)
c.interaccion()
time.sleep(0.4)
comprobar(c.en_llamada() and c.acepta_sin_nombre(), "una orden mantiene viva la llamada")
time.sleep(0.4)
comprobar(c.debe_caducar() and c.llamada_caducada() and not c.en_llamada(), "silencio largo: cuelga sola")
comprobar(not c.llamada_caducada(), "avisa una sola vez")
comprobar(avisos[-1] is None, "y al colgar avisa a la ventana para quitar la píldora")
print("3. Ventana tras lo escrito")
c.abrir_seguimiento(solo_ordenes=True)
comprobar(c.solo_ordenes() and c.acepta_sin_nombre(), "tras lo escrito: escucha, pero solo órdenes")
c.abrir_seguimiento()
comprobar(not c.solo_ordenes(), "tras hablarle en voz: escucha normal")
from voz import conversacion as _m  # noqa: E402
comprobar(_m.actual() is _m.actual(), "la conversación es una sola, compartida")
print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
