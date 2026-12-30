"""MILLER · Prueba de la charla: toda pregunta suya admite un sí o un no, no da vueltas sin fin al no entender, y lo
que dice en voz alta es corto (lo completo va a la TERMINAL)."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
import time
import types

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_conv_"))
try:
    import pygame  # noqa: F401
except ImportError:
    class _M:
        def __getattr__(self, n):
            return lambda *a, **k: None
    pygame = types.ModuleType("pygame"); pygame.mixer = _M(); pygame.mixer.music = _M(); pygame.init = lambda *a, **k: None
    _sys.modules["pygame"] = pygame

from cerebro.cerebro import Cerebro
from cerebro.lenguaje import para_voz

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


def cerebro_de_prueba():
    c = Cerebro.__new__(Cerebro)
    c.__dict__["_ser"] = types.SimpleNamespace(expresar=lambda r: r)
    c.cancion_pendiente = c.cola_pendiente = c.volumen_pendiente = False
    c.tema_memoria_pendiente = None
    c.comandos = types.SimpleNamespace(hay_limpieza_pendiente=lambda: False)
    c.ultima_intencion = None
    return c


print("1. Toda pregunta de MILLER admite un sí o un no")
c = cerebro_de_prueba()
c.ultima_intencion = "DESCONOCIDA"
c.expresar("No le entendí, señor. ¿Me lo dice de otra forma?")
comprobar(c.esperando_respuesta(), "tras «¿Me lo dice de otra forma?» espera respuesta (no ignora un «no»)")
comprobar(c._atender_pendiente("no")[0] == "De acuerdo, señor. Aquí estoy si me necesita.", "«no» → «De acuerdo, señor…»")
comprobar(not c.esperando_respuesta(), "y deja de esperar")
c = cerebro_de_prueba(); c.ultima_intencion = "DESCONOCIDA"
c.expresar("Me perdí. ¿Puede repetirlo con otras palabras?")
comprobar(c._atender_pendiente("si")[0] == "Le escucho, señor.", "«sí» → «Le escucho, señor.»")
c = cerebro_de_prueba(); c.ultima_intencion = "DESCONOCIDA"
c.expresar("No le entendí, señor. ¿Me lo dice de otra forma?")
comprobar(c._atender_pendiente("no, pausa") == (None, "pausa"), "«no, pausa» → hace la pausa")
c = cerebro_de_prueba(); c.ultima_intencion = "SALUDO"
c.expresar("Buenas tardes, señor. ¿Qué hacemos?")
comprobar(c._atender_pendiente("nada")[0] == "De acuerdo, señor.", "saludo «¿Qué hacemos?» → «nada» → «De acuerdo, señor.»")
c = cerebro_de_prueba(); c.ultima_intencion = "SALUDO"
c.expresar("Buenas tardes, señor. ¿Qué hacemos?")
comprobar(c._atender_pendiente("pon musica") == (None, "pon musica"), "o con otra frase: se atiende como orden")
c = cerebro_de_prueba()
c.expresar("Volumen al 60 %.")
comprobar(not c.esperando_respuesta(), "si no pregunta nada, no espera respuesta")
c = cerebro_de_prueba(); c.ultima_intencion = "DESCONOCIDA"
c.expresar("¿Me lo dice de otra forma?")
c._pregunta_abierta["hasta"] = time.monotonic() - 1
comprobar(not c.esperando_respuesta(), "pasado el tiempo, deja de esperar")

print("2. Al no entender, no da vueltas sin fin")
c = cerebro_de_prueba()
r1, r2, r3 = (c._no_entendi("Orden no identificada. Repita, señor.") for _ in range(3))
comprobar(r1 == "Orden no identificada. Repita, señor.", "la primera vez pide que lo diga de otra forma")
comprobar("por ejemplo" in r2 and "?" not in r2, "la segunda da un ejemplo")
comprobar("chat" in r3 and "?" not in r3 and c._sin_entender == 0, "la tercera lo reconoce y deja de preguntar")

print("3. Lo que dice en voz alta es corto")
largo = ("Sesiones: 7. Orden más usada: subir volumen, 11 veces. Mayor actividad: hacia las 1 p. m. Canción más pedida: "
         "Believer. Volumen preferido: 66 %. Efectividad: 90 %. Aprendí 4 alias y 2 sinónimos. Frases que no entendí: 3.")
corto = para_voz(largo, 30)
comprobar(len(corto.split()) <= 36 and corto.endswith("El resto está en el chat."), f"lo largo se acorta ({len(corto.split())} palabras)")
comprobar(para_voz("Volumen al 60 %.", 30) == "Volumen al 60 %.", "lo corto queda igual")
pregunta = para_voz("Soy Miller. " + "Me gusta aprender de usted cada día. " * 6 + "¿Quiere que le cuente más?", 30)
comprobar(pregunta.endswith("¿Quiere que le cuente más?"), "si termina preguntando, la pregunta se dice")
lista = para_voz("Noticias:\n1. Primera noticia larga de varias palabras para leer.\n2. Segunda noticia también larga y "
                 "con más palabras.\n3. Tercera noticia con todavía más palabras para que no quepa.", 20)
import re
comprobar(not re.search(r"\b\d\.\s+El resto", lista) and lista.endswith("chat."),
          "en una lista, no deja un número suelto al cortar")

print("4. Frases que antes acababan en internet")
c = Cerebro.__new__(Cerebro)
for frase, esperada in (("que tal tu dia", "EMOCION"), ("como esta el equilibrio", "EQUILIBRIO"),
                        ("cuanto espacio queda", "ESPACIO_DISCO"), ("como va el disco", "ESPACIO_DISCO")):
    comprobar(c.detectar_intencion(frase) == esperada, f"«{frase}» → {esperada}")
from cerebro.comandos import Comandos
comprobar(Comandos.espacio_disco().startswith("Quedan "), f"responde el espacio: «{Comandos.espacio_disco()}»")

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
