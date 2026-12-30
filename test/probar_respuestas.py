"""MILLER · Prueba de las respuestas a sus preguntas: sí y no dichos como se hablan, tiempo para contestar y ventana
para seguir hablando sin decir «Miller»."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
import time
import types

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_resp_"))
try:
    import pygame  # noqa: F401
except ImportError:
    class _M:
        def __getattr__(self, n):
            return lambda *a, **k: None
    pygame = types.ModuleType("pygame"); pygame.mixer = _M(); pygame.mixer.music = _M(); pygame.init = lambda *a, **k: None
    _sys.modules["pygame"] = pygame

import configuracion
from cerebro.cerebro import Cerebro
from cerebro.descanso import clasificar_respuesta
from cerebro.iniciativa import Iniciativa
from cerebro.respuestas import entender
from voz.conversacion import Conversacion

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


print("1. Sí y no como se hablan")
for f in ("sí", "si", "sisas", "sizas", "claro", "claro que sí", "sí señor", "de una", "dale", "hágale", "hazlo",
          "por supuesto", "cómo no", "no hay problema", "ok", "eh sí por favor", "miller sí", "bueno", "listo", "va"):
    comprobar(entender(f).clase == "si", f"«{f}» es sí")
for f in ("no", "no gracias", "ahora no", "mejor no", "así está bien", "déjalo", "olvídalo", "para nada", "nel",
          "después", "nada", "no señor"):
    comprobar(entender(f).clase == "no", f"«{f}» es no")
for f in ("no sé", "no lo sé", "si quieres", "tal vez", "siempre", "sinfonía", "la de queen", "sube el volumen"):
    comprobar(entender(f).clase is None, f"«{f}» no es ni sí ni no")
r = entender("sí, pon la música")
comprobar(r.clase == "si" and r.resto == "pon la musica", f"«sí, pon la música»: sí + «{r.resto}»")
r = entender("no, sube el volumen")
comprobar(r.clase == "no" and r.resto == "sube el volumen", f"«no, sube el volumen»: no + «{r.resto}»")
comprobar(entender("sí").fuerte and entender("dale").fuerte and not entender("bueno").fuerte and not entender("ya").fuerte,
          "«sí», «dale» son un sí claro; «bueno», «ya» no")


class _Memoria:
    def aprender_alias(self, *a, **k):
        pass


class _Entendimiento:
    def aprender(self, *a, **k):
        pass


def cerebro_de_prueba():
    c = Cerebro.__new__(Cerebro)
    c.memoria, c._entendimiento = _Memoria(), _Entendimiento()
    c.cancion_pendiente = c.cola_pendiente = c.volumen_pendiente = False
    c.tema_memoria_pendiente = None
    c.comandos = types.SimpleNamespace(hay_limpieza_pendiente=lambda: False)
    c._con_cancion = lambda intencion, nombre: f"{intencion}:{nombre}"
    c.ejecutar_comando = lambda intencion, texto: intencion
    c.INTENCIONES_BIBLIOTECA = {"CONFIRMAR_LIMPIEZA": "confirmar", "CANCELAR_LIMPIEZA": "cancelar"}
    return c


def preguntar_musica(c):
    c.pedir_confirmacion({"tipo": "orden", "frase": "pon la etnia", "orden": "pon musica", "intencion": "REPRODUCIR_MUSICA"})


print("2. «¿Quiere que ponga música?»")
for respuesta in ("sí", "sisas", "sí pon la etnia", "claro que sí señor", "de una", "hágale"):
    c = cerebro_de_prueba(); preguntar_musica(c)
    texto, orden = c._resolver_confirmacion(respuesta)
    comprobar(orden == "pon musica" and texto is None, f"«{respuesta}» → pone la música")
c = cerebro_de_prueba(); preguntar_musica(c)
comprobar(c._resolver_confirmacion("no gracias") == ("De acuerdo, señor.", None), "«no gracias» → no la pone")
c = cerebro_de_prueba(); preguntar_musica(c)
comprobar(c._resolver_confirmacion("no, sube el volumen") == (None, "sube el volumen"),
          "«no, sube el volumen» → no a la música, y sube el volumen")
c = cerebro_de_prueba(); preguntar_musica(c)
comprobar(c._resolver_confirmacion("que hora es") == (None, None) and not c.hay_confirmacion_pendiente(),
          "si habla de otra cosa, la pregunta se olvida y la frase sigue su camino")
c = cerebro_de_prueba()
c.pedir_confirmacion({"tipo": "orden", "frase": "x", "orden": "pon musica", "intencion": "REPRODUCIR_MUSICA"}, 0.05)
time.sleep(0.1)
comprobar(not c.hay_confirmacion_pendiente() and not c.esperando_respuesta(), "sin respuesta a tiempo, deja de esperar")

print("3. Preguntas de dato («¿Qué canción reproduzco?»)")
c = cerebro_de_prueba(); c.cancion_pendiente = True; c._pregunta_hasta = time.monotonic() + 25
comprobar(c._atender_pendiente("no")[0] == "De acuerdo, señor." and not c.cancion_pendiente, "«no» → deja de esperar")
c = cerebro_de_prueba(); c.cancion_pendiente = True; c._pregunta_hasta = time.monotonic() + 25
comprobar(c._atender_pendiente("si")[0] == "Dígame cuál, señor." and c.cancion_pendiente, "«sí» a secas → pide cuál")
c = cerebro_de_prueba(); c.cancion_pendiente = True; c._pregunta_hasta = time.monotonic() + 25
respuesta, _ = c._atender_pendiente("si la de queen")
comprobar(respuesta == "REPRODUCIR_CANCION:la de queen" or (respuesta or "").endswith("queen"),
          f"«sí, la de queen» → pone esa ({respuesta})")
c = cerebro_de_prueba(); c.cancion_pendiente = True; c._pregunta_hasta = time.monotonic() - 1
comprobar(not c.esperando_respuesta() and not c.cancion_pendiente, "pasado el tiempo, ya no espera la canción")
c = cerebro_de_prueba(); c.volumen_pendiente = True; c._pregunta_hasta = time.monotonic() + 25
comprobar(c._atender_pendiente("no, pon musica") == (None, "pon musica") and not c.volumen_pendiente,
          "«no, pon música» a «¿volumen?» → cambia de orden")

print("4. Limpieza irreversible: solo con un sí claro")
for frase, esperada in (("si", "CONFIRMAR_LIMPIEZA"), ("dale", "CONFIRMAR_LIMPIEZA"), ("confirmo", "CONFIRMAR_LIMPIEZA"),
                        ("no", "CANCELAR_LIMPIEZA"), ("mejor no", "CANCELAR_LIMPIEZA"), ("bueno", None), ("ya", None)):
    c = cerebro_de_prueba(); c.comandos = types.SimpleNamespace(hay_limpieza_pendiente=lambda: True)
    obtenida = c._atender_pendiente(frase)[0]
    comprobar(obtenida == esperada, f"«{frase}» → {esperada or 'no decide'}")

print("5. Permiso para hablar y «¿Sigue despierto?»")
ini = Iniciativa.__new__(Iniciativa)
for frase, esperada in (("adelante", "autoriza"), ("sisas", "autoriza"), ("claro", "autoriza"), ("de una", "autoriza"),
                        ("hágale", "autoriza"), ("ahora no", "deniega"), ("mejor luego", "deniega"),
                        ("no gracias", "deniega"), ("pon musica de queen", None)):
    comprobar(ini.interpretar(frase) == esperada, f"permiso: «{frase}» → {esperada}")
for frase, esperada in (("sí", "despierto"), ("sisas", "despierto"), ("aquí estoy", "despierto"),
                        ("no", "dormir"), ("mejor no", "dormir"), ("ya me voy a dormir", "dormir")):
    comprobar(clasificar_respuesta(frase) == esperada, f"¿sigue despierto?: «{frase}» → {esperada}")

print("6. Ventana para hablar sin decir «Miller»")
comprobar(configuracion.CONVERSACION_VENTANA == 15, f"dura {configuracion.CONVERSACION_VENTANA} s después de que MILLER habla")
comprobar(max(configuracion.RESPUESTA_ESPERA_S, configuracion.INICIATIVA_ESPERA_AUTORIZACION, configuracion.SUENO_ESPERA_RESPUESTA_S) <= 15, "ninguna espera de escucha pasa de 15 s")
comprobar(configuracion.RESPUESTA_ESPERA_S >= configuracion.CONVERSACION_VENTANA, "tras una pregunta, lo mismo")
v = Conversacion(ventana=0.2)
v.abrir_seguimiento()
inicio = time.monotonic()
time.sleep(0.3)
comprobar(v.acepta_sin_nombre(desde=inicio) and not v.acepta_sin_nombre(),
          "empezó a hablar dentro de la ventana y acabó fuera: vale")
v = Conversacion(ventana=0.1)
v.abrir_seguimiento(segundos=0.4)
time.sleep(0.2)
comprobar(v.acepta_sin_nombre(), "tras una pregunta, la ventana es más larga")
time.sleep(0.3)
comprobar(not v.acepta_sin_nombre(), "y luego se cierra: no espera más")

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
