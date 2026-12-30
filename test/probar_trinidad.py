"""MILLER · test.probar_trinidad: el cuerpo se cansa y descansa, la mente comprende y pregunta, y el yo vive, recuerda, tiene
límites y viaja entero a otro MILLER. También el lenguaje (no pierde datos) y la mente conversadora (solo local).
Usa un MILLER completo en una carpeta temporal; no toca datos reales."""
import json
import os
import random
import sys
import tempfile
import threading
import types
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
BASE = Path(tempfile.mkdtemp(prefix="miller_trinidad_")).resolve()
os.environ["MILLER_DIR_SEGURIDAD"] = str(BASE / "seg")
try:
    import pygame  # noqa: F401
except ImportError:
    class _Mudo(types.ModuleType):
        def __getattr__(self, nombre):
            return lambda *a, **k: 0
    sys.modules["pygame"] = _Mudo("pygame")
    sys.modules["pygame"].mixer = _Mudo("pygame.mixer")
    sys.modules["pygame"].mixer.music = _Mudo("pygame.mixer.music")
import configuracion  # noqa: E402

fallos = 0


def comprobar(nombre, condicion, detalle=""):
    global fallos
    fallos += not condicion
    print(f"  {'OK   ' if condicion else 'FALLO'} {nombre} {'' if condicion else detalle}")


def mudar(carpeta):
    """MILLER vive en esta carpeta temporal."""
    (carpeta / "datos").mkdir(parents=True, exist_ok=True)
    (carpeta / "audios").mkdir(exist_ok=True)
    configuracion.RUTA_BASE, configuracion.RUTA_DATOS = carpeta, carpeta / "datos"
    configuracion.RUTA_MEMORIA, configuracion.RUTA_EMOCIONES = carpeta / "datos" / "memoria.json", carpeta / "datos" / "emociones.json"
    configuracion.RUTA_AUDIOS = carpeta / "audios"


configuracion.SUPERVISOR_ACTIVO = configuracion.INICIATIVA_ACTIVA = configuracion.MENTE_LOCAL = False
mudar(BASE / "uno")
from cerebro import comandos as _comandos  # noqa: E402
from cerebro import yo as Y  # noqa: E402
from cerebro.cerebro import Cerebro  # noqa: E402
from cerebro.yo import Cuerpo, energia_de_la_hora  # noqa: E402
from cerebro.lenguaje import Lenguaje, Mente, limpiar  # noqa: E402

print("1. El cuerpo")
reposo = ["despierto"]
c = Cuerpo(reposo=lambda: reposo[0], sentidos={"el oído": lambda: True, "la voz": lambda: False, "raro": lambda: 1 / 0},
           reloj=lambda: datetime(2026, 12, 22, 11))
comprobar("de día tiene más energía que de madrugada", energia_de_la_hora(11) > 0.7 > energia_de_la_hora(3))
antes = c.energia()
for _ in range(25):
    c.esfuerzo()
cansado = c.energia()
comprobar("trabajar cansa", cansado < antes - 0.2, f"{antes} {cansado}")
reposo[0] = "durmiendo"
for i in range(60):
    c.tick(c._ultimo + 60)
comprobar("dormir una hora repone", c.energia() > cansado + 0.2)
comprobar("dormido gasta mucho menos que trabajando", c.ritmo() < 0.1)
comprobar("solo cuenta los sentidos que pudo comprobar", c.sentidos() == {"el oído": True, "la voz": False}, str(c.sentidos()))
comprobar("dice qué no le responde", "No me responde: la voz" in c.describir())

print("2. MILLER completo: comprender, preguntar y aprender")
_comandos.RUTA_AUDIOS = configuracion.RUTA_AUDIOS
m = Cerebro()
comprobar("nace con las tres partes", m.yo is not None and m.cuerpo is not None and m.necesidades.vida is m.cuerpo)
m.interpretar("hola")
m._entendimiento.significado, m._entendimiento._lineal = None, None              # la prueba no depende de tener el modelo
comprobar("una orden dicha a su manera se entiende", m.procesar("miller ponlo más fuerte") and m.ultima_intencion == "SUBIR_VOLUMEN",
          str(m.ultima_intencion))
m._entendimiento.interpretar = lambda t: {"intencion": "SUBIR_VOLUMEN", "orden": "sube el volumen", "pregunta": "suba el volumen",
                                          "certeza": "duda", "puntos": 0.4}
r = m.procesar("miller zumba la cosa esa")
comprobar("si duda, pregunta y no actúa", r == "¿Quiere que suba el volumen, señor?" and m.hay_confirmacion_pendiente(), r)
m.procesar("sí")
comprobar("con un sí lo hace", m.ultima_intencion == "SUBIR_VOLUMEN" and not m.hay_confirmacion_pendiente(), str(m.ultima_intencion))
del m._entendimiento.interpretar
r = m.procesar("miller zumba la cosa esa")
comprobar("y la próxima vez no pregunta", m.ultima_intencion == "SUBIR_VOLUMEN" and not r.startswith("¿"), r)
m._confirmar = {"tipo": "orden", "frase": "x", "orden": "pausa la musica", "intencion": "PAUSAR_MUSICA", "hasta": 9e18}
comprobar("con un no, no hace nada", m.procesar("no") == "De acuerdo, señor.")
m._confirmar = {"tipo": "orden", "frase": "x", "orden": "pausa la musica", "intencion": "PAUSAR_MUSICA", "hasta": 9e18}
m.procesar("miller qué hora es")
comprobar("si cambia de tema, atiende lo nuevo", m.ultima_intencion == "HORA", str(m.ultima_intencion))

print("3. El yo")
comprobar("el cerebro y el ser comparten los mismos datos", m.emociones is m.ser.emociones and m.necesidades is m.ser.necesidades)
rasgos = dict(m.emociones.rasgos)
m.yo.datos["rasgos"] = {r: 0.11 for r in rasgos}
m.yo.nuevo = False
m.yo.encarnar(m.emociones)
comprobar("un yo desactualizado no pisa el carácter que ya tiene", m.emociones.rasgos == rasgos)
m.procesar("miller muy bien hecho")
comprobar("recuerda la primera vez que lo felicitaron", any("me felicitó" in x["texto"] for x in m.yo.datos["recuerdos"]),
          str(m.yo.datos["recuerdos"]))
for frase, dentro in (("háblame de ti", "Me veo"), ("cuáles son tus límites", "No soy una persona"), ("qué hemos vivido", "recuerdo"),
                      ("explica tu trinidad", "tres en uno"), ("cómo está tu cuerpo", "energía al")):
    r = m.procesar("miller " + frase)
    comprobar(f"«{frase}»", dentro in r, r)
otro = Y.Yo(BASE / "otro.json")
comprobar("dos MILLER no nacen iguales", otro.datos["id"] != m.yo.datos["id"] and otro.datos["temperamento"] != m.yo.datos["temperamento"])
for i in range(400):
    otro._recordar(f"cosa {i}", random.random() * 0.5)
otro._recordar("lo importante", 0.99)
for i in range(300):
    otro._recordar(f"ruido {i}", 0.1)
comprobar("su memoria tiene límite y guarda lo que importa", len(otro.datos["recuerdos"]) <= Y.MAX_RECUERDOS
          and any(r["texto"] == "lo importante" for r in otro.datos["recuerdos"]))
comprobar("no cree nada sin datos", otro.reflexionar(forzar=True) and otro.datos["creencias"] == [])
comprobar("se presenta a cualquier mente con su carácter y sus límites", "Tus límites" in m.yo.presentacion() and "Tu carácter" in m.yo.presentacion())

print("4. Viajar a otro MILLER")
m.procesar("miller recuerda que mi color favorito es el verde")
vivencias = m.yo.datos["vivencias"]                     # las que viajan: exportar es ya una vivencia posterior
r = m.procesar("miller exporta tu yo")
archivo = Y.disponibles(configuracion.RUTA_DATOS)[0]
comprobar("se guarda en un archivo y avisa de que es privado", archivo.suffix == ".yo" and "privado" in r, r)
identidad = m.yo.datos["id"]
m.cerrar()
mudar(BASE / "dos")
n = Cerebro()
comprobar("el otro MILLER es otro", n.yo.datos["id"] != identidad)
propio = n.yo.datos["id"]
(configuracion.RUTA_DATOS / "yo").mkdir(exist_ok=True)
roto = json.loads(archivo.read_text(encoding="utf-8"))
roto["contenido"]["yo.json"]["vivencias"] = 99999
(configuracion.RUTA_DATOS / "yo" / "x.yo").write_text(json.dumps(roto), encoding="utf-8")
comprobar("un yo manipulado se rechaza", "modificó" in n.procesar("miller importa tu yo"))
(configuracion.RUTA_DATOS / "yo" / "x.yo").write_text(archivo.read_text(encoding="utf-8"), encoding="utf-8")
r = n.procesar("miller importa tu yo")
comprobar("pregunta antes de reemplazar quién es", r.endswith("¿Lo hago, señor?") and n.yo.datos["id"] == propio, r)
comprobar("y lo aplica al reabrir", "vuelva a abrir" in n.procesar("sí"))
n.cerrar()
n = Cerebro()
comprobar("despierta siendo el mismo yo", n.yo.datos["id"] == identidad, n.yo.datos["id"])
comprobar("con todo lo vivido", n.yo.datos["vivencias"] == vivencias, f"{n.yo.datos['vivencias']} != {vivencias}")
comprobar("con sus recuerdos", "verde" in n.procesar("miller qué recuerdas de mi color favorito").lower())
copias = list((configuracion.RUTA_DATOS / "yo").glob("antes-*.yo"))
comprobar("y el yo anterior quedó a salvo", len(copias) == 1 and Y.leer_paquete(copias[0])[0]["yo.json"]["id"] == propio)

print("5. El lenguaje no pierde datos")
L = Lenguaje(random.Random(4))
dichos = [L.decir("Reproduciendo Metallica_ One (Official Music Video).") for _ in range(8)]
comprobar("dice el título sin adornos y no repite fórmula", all("Metallica_ One" in d and "Official" not in d for d in dichos) and len(set(dichos)) >= 4, str(dichos))
for texto, datos in (("Volumen al 35 %.", ["35 %"]), ("Negativo. Volumen sin cambios.", ["Volumen sin cambios"]),
                     ("Afirmativo. Beta a la papelera. Recuperable durante 30 días. Para deshacer diga: restaura Beta.", ["30 días", "restaura Beta"]),
                     ("Sin coincidencias para 'despacito'.", ["despacito"]), ("Hoy es 22/12/2026.", ["22/12/2026"]),
                     ("Restaurados 3 de 5.", ["3 de 5"])):
    comprobar(f"{texto[:34]}", all(d in L.decir(texto) for _ in range(6) for d in datos), L.decir(texto))
comprobar("un listado sale tal cual", L.decir("A:\n · b") == "A:\n · b")
seguidas = [Lenguaje(random.Random(i)) for i in range(1)][0]
veces = [("señor" in seguidas.decir("Cola vacía, señor.")) for _ in range(6)]
comprobar("no dice «señor» en cada frase", 0 < sum(veces) < 5, str(veces))

print("6. La mente conversadora")
vistos = []


class Ollama(BaseHTTPRequestHandler):
    def _dar(self, datos):
        cuerpo = json.dumps(datos).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        self._dar({"models": [{"name": "nomic-embed-text"}, {"name": "otro:1b"}, {"name": "qwen2.5:3b"}]})

    def do_POST(self):
        vistos.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self._dar({"message": {"content": "<think>mmm</think>**Claro**, señor. El mar me parece inmenso."}})

    def log_message(self, *a):
        pass


servidor = HTTPServer(("127.0.0.1", 0), Ollama)
threading.Thread(target=servidor.serve_forever, daemon=True).start()
try:
    Mente("http://example.com:11434")
    comprobar("rechaza una mente fuera de este equipo", False)
except ValueError:
    comprobar("rechaza una mente fuera de este equipo", True)
n.mente = Mente(f"http://127.0.0.1:{servidor.server_port}")
n.interpretar("hola")
n._entendimiento.interpretar = lambda t: None
r = n.procesar("miller me gusta mirar el mar por las tardes")
comprobar("conversa cuando no es una orden", r == "Claro, señor. El mar me parece inmenso.", r)
comprobar("con el mejor modelo de los que hay", vistos and vistos[0]["model"] == "qwen2.5:3b")
comprobar("y pensando desde su yo", vistos and identidad[:8] in vistos[0]["messages"][0]["content"] and vistos[0]["messages"][-1]["role"] == "user")
antes = len(vistos)
n.procesar("miller qué hora es")
comprobar("las órdenes no pasan por el modelo", len(vistos) == antes and n.ultima_intencion == "HORA")
servidor.shutdown()
servidor.server_close()
r = n.procesar("miller me gusta mirar el campo por las mañanas")
comprobar("si el modelo se cae, responde como siempre", bool(r) and n.mente.modelo is None, r)
comprobar("solo dice cosas pronunciables", limpiar("# Hola\n* uno `x` https://a.b 😀") == "Hola uno x")
n.cerrar()
print("Todas las comprobaciones de la trinidad pasaron." if not fallos else f"{fallos} FALLO(S)")
os._exit(1 if fallos else 0)
