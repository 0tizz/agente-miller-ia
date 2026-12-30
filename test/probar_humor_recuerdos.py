"""MILLER · Prueba del humor que aprende, del tono según el ánimo, del hilo de la conversación y de los recuerdos híbridos
(lo que usted le cuenta + lo que MILLER vive)."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import random
import tempfile
import types

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_humor_"))
try:
    import pygame  # noqa: F401
except ImportError:
    class _M:
        def __getattr__(self, n):
            return lambda *a, **k: None
    pygame = types.ModuleType("pygame"); pygame.mixer = _M(); pygame.mixer.music = _M(); pygame.init = lambda *a, **k: None
    _sys.modules["pygame"] = pygame

from cerebro import lenguaje
from cerebro.lenguaje import Humor, Lenguaje
from cerebro.temas import HiloConversacion, tema_de_frase

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


print("1. Repertorio y formas de bromear")
total = len(lenguaje.CHISTES) + len(lenguaje.COLMOS) + len(lenguaje.JUEGOS) + len(lenguaje.ADIVINANZAS)
comprobar(total >= 50, f"{total} chistes de cuatro clases (antes 12)")
h = Humor({}, random.Random(1))
for tipo, grupo in (("adivinanza", lenguaje.ADIVINANZAS), ("colmo", lenguaje.COLMOS), ("juego", lenguaje.JUEGOS)):
    comprobar(h.chiste(tipo) in grupo, f"si le piden un {tipo}, cuenta un {tipo}")
comprobar(h.tipo_pedido("cuéntame una adivinanza") == "adivinanza" and h.tipo_pedido("dime un chiste") is None, "entiende qué tipo le piden")
vistos = {h.chiste("colmo") for _ in range(len(lenguaje.COLMOS))}
comprobar(len(vistos) >= len(lenguaje.COLMOS) - 1, "no repite hasta haber contado los de ese tipo")
datos_viejos = {"gracia": 0.5, "activo": True, "contados": [0, 3, 5]}
comprobar(Humor(datos_viejos).chiste() and "puntos" in datos_viejos, "lee el humor guardado de antes (sin notas)")

print("2. Aprende de la risa y del «qué malo»")
h = Humor({}, random.Random(2))
chiste = h.chiste("chiste", ahora=100.0)
comprobar(h.esperando_reaccion(110.0) and not h.esperando_reaccion(200.0), "tras un chiste escucha su reacción un rato")
gracia = h.datos["gracia"]
h.risa(ahora=105.0)
comprobar(h.nota(chiste) == 1 and h.datos["gracia"] > gracia and h.ultimo_resultado == ("rio", chiste), "si se ríe, ese chiste sube")
comprobar(not h.esperando_reaccion(106.0), "y deja de esperar")
malo = h.chiste("juego", ahora=300.0)
comprobar(h.rechazo(ahora=301.0) in lenguaje.RECHAZOS and h.nota(malo) == -1, "si no le gustó, baja")
h._marcar(malo, 400.0)
h.rechazo(ahora=401.0)
comprobar(h.nota(malo) <= Humor.RETIRADO, "a la segunda, se retira")
salen = {h.chiste("juego") for _ in range(60)}
comprobar(malo not in salen, "y no lo vuelve a contar")
comprobar(h.rechazo(ahora=10_000.0) is None, "un «qué malo» sin chiste reciente no cuenta como rechazo")
comprobar(h.risa(ahora=10_001.0) in lenguaje.RISAS_SIN_BROMA, "una risa sin chiste: se alegra, sin anotar nada")
bueno = h.chiste("chiste", ahora=500.0)
h.risa(ahora=501.0)
h._marcar(bueno, 600.0); h.risa(ahora=601.0)
comprobar(bueno in h.mejores(3), "sabe cuáles le funcionan mejor")

print("3. Habla según su ánimo")
lng = Lenguaje(random.Random(5))
lng._tono_hace = 9
for _ in range(20):
    contento = lng._con_tono("Música en marcha.", "alegria", True)
    if contento != "Música en marcha.":
        break
comprobar(contento != "Música en marcha." and ("¡" in contento or contento.startswith(("¡", "Con gusto", "Claro"))), f"contento: «{contento}»")
lng._tono_hace = 9
seco = "Música en marcha."
for _ in range(20):
    lng._tono_hace = 9
    seco = lng._con_tono("¡Con gusto, señor! Música en marcha. Disfrútela.", "frustracion", True)
    if seco != "¡Con gusto, señor! Música en marcha. Disfrútela.":
        break
comprobar("¡" not in seco and len(seco) < 40, f"frustrado, seco: «{seco}»")
lng._tono_hace = 9
comprobar(lng._con_tono("No encuentro esa canción, señor.", "alegria", True) == "No encuentro esa canción, señor.", "un fallo nunca se dice alegre")
comprobar(lng._con_tono("¿Quiere que ponga música?", "alegria", True) == "¿Quiere que ponga música?", "una pregunta, tampoco")
lng._tono_hace = 9
info = [lng._con_tono("Hablábamos de Queen, señor.", "alegria", False) for _ in range(10)]
comprobar(all(not i.startswith(("¡Hecho", "¡Claro", "¡Con gusto")) for i in info), "«¡Hecho!» solo tras hacer algo, no al informar")
comprobar(lng.decir("Volumen al 35 %.") == "Volumen al 35 %." or "35" in lng.decir("Volumen al 35 %."), "sin ánimo, como siempre")

print("4. El hilo de la conversación")
hilo = HiloConversacion()
comprobar(tema_de_frase("miller qué es un agujero negro") == "agujero negro", "«qué es un agujero negro» → agujero negro")
comprobar(tema_de_frase("que recuerdas de mi color favorito") == "color favorito", "«qué recuerdas de mi color favorito» → color favorito")
hilo.anotar_turno("PREGUNTA_INTERNET", "que es un agujero negro", ahora=10.0)
comprobar(hilo.resolver("háblame más de eso", ahora=20.0) == "amplia la ultima consulta", "«háblame más de eso» tras internet: sigue la consulta")
comprobar(hilo.resolver("y de eso qué recuerdas", ahora=20.0) == "que recuerdas de agujero negro", "«y de eso qué recuerdas»")
hilo.anotar_turno("HORA", "que hora es", ahora=30.0)
comprobar(hilo.actual(40.0)["tema"] == "agujero negro", "preguntar la hora no rompe el hilo")
hilo.anotar_turno("CHISTE", "cuentame un chiste", ahora=50.0)
comprobar(hilo.resolver("otro", ahora=60.0) == "cuentame otro chiste", "«otro» tras un chiste: otro chiste")
comprobar(hilo.resolver("otro", ahora=400.0) is None, "…pero no mucho después")
hilo.anotar_turno("REPRODUCIR_CANCION", "pon queen", entidad="queen", ahora=70.0)
hilo.anotar_turno("GUARDAR_MEMORIA", "recuerda que mi banda favorita es queen", ahora=80.0)
comprobar(hilo.recientes(5, 90.0).count("queen") == 1 and "banda favorita queen" not in hilo.recientes(5, 90.0),
          f"«queen» y «banda favorita queen» son el mismo tema {hilo.recientes(5, 90.0)}")
comprobar(hilo.describir(90.0).startswith("Hablábamos de queen"), hilo.describir(90.0))
repetidos = []
hilo.al_repetirse = repetidos.append
hilo.anotar("queen", "BUSCAR_MEMORIA", 95.0)
comprobar(repetidos == ["queen"], "a la tercera vez, el tema se vuelve un recuerdo suyo")
comprobar(hilo.actual(95.0 + 16 * 60) is None, "un cuarto de hora después ya no es «eso»")
comprobar(hilo.resolver("pon musica", ahora=96.0) is None, "una orden normal no se toca")

print("5. Entiende lo que se dice de chistes, temas y recuerdos")
from cerebro.cerebro import Cerebro  # noqa: E402
c = Cerebro.__new__(Cerebro)
for frase, esperada in (("cuéntame un chiste", "CHISTE"), ("dime una adivinanza", "ADIVINANZA"), ("cuál es el colmo de un pez", "CHISTE"),
                        ("un juego de palabras", "CHISTE"), ("jajaja", "RISA"), ("ja ja ja", "RISA"), ("jeje", "RISA"),
                        ("me hiciste reír", "RISA"), ("no tiene gracia", "RECHAZO_BROMA"), ("qué chiste tan malo", "RECHAZO_BROMA"),
                        ("de qué estábamos hablando", "TEMA_CONVERSACION"), ("qué recuerdas", "CONSULTAR_MEMORIA"),
                        ("qué recuerdas de queen", "BUSCAR_MEMORIA"), ("te acuerdas del viaje", "BUSCAR_MEMORIA"),
                        ("recuerdas el viaje a cartagena", "BUSCAR_MEMORIA"), ("recuerda que el mar es azul", "GUARDAR_MEMORIA"),
                        ("recuerda comprar pan mañana", "GUARDAR_MEMORIA"), ("recuérdame comprar pan a las 5", "ALARMA"),
                        ("qué recuerdas de ti", "MIS_RECUERDOS"), ("pon música", "REPRODUCIR_MUSICA")):
    obtenida = c.detectar_intencion(c.normalizar_texto(frase))
    comprobar(obtenida == esperada, f"«{frase}» → {obtenida}")

print("6. Recuerdos híbridos, de punta a punta")
import configuracion  # noqa: E402
datos = _Path(tempfile.mkdtemp(prefix="datos_humor_"))
configuracion.RUTA_DATOS = datos
for nombre in dir(configuracion):
    valor = getattr(configuracion, nombre)
    if isinstance(valor, _Path) and "datos" in str(valor) and nombre != "RUTA_DATOS":
        try:
            setattr(configuracion, nombre, datos / valor.name)
        except Exception:
            pass
m = Cerebro()


def di(frase):
    return str(m.expresar(m.procesar(frase)))


di("recuerda que mi banda favorita es queen")
r = di("qué recuerdas de queen")
comprobar("su banda favorita es queen" in r, f"lo que usted le contó, en su voz: «{r}»")
m.ser.yo.vivencia("le puse «Bohemian Rhapsody»", 0.3, "queen")
r = di("qué recuerdas de queen")
comprobar("su banda favorita" in r and "le puse «Bohemian Rhapsody»" in r, f"y lo que vivió: «{r}»")
r = di("qué recuerdas")
comprobar("¿De qué tema" in r and "queen" in r.lower(), f"«qué recuerdas» cuenta algo y ofrece más: «{r}»")
comprobar("De acuerdo" in di("no"), "un «no» a «¿de qué tema?» se contesta")
r = di("qué recuerdas de los dinosaurios")
comprobar(r.startswith("No tengo nada sobre"), f"lo que no sabe, lo dice: «{r}»")
chiste = di("cuéntame un chiste")
comprobar(m.ser.humor.esperando_reaccion(), "tras contarlo, espera la reacción")
comprobar(m.es_para_mi("no") and m.es_para_mi("jajaja"), "sin decir «Miller», un «no» o una risa tras el chiste le llegan")
r = di("qué malo")
comprobar(m.ultima_intencion == "RECHAZO_BROMA", f"«qué malo» tras el chiste habla del chiste, no de su trabajo ({m.ultima_intencion})")
comprobar("no le gustó mi chiste" in di("qué recuerdas de los chistes"), "y lo recuerda")
di("cuéntame un chiste")
di("muy bueno")
comprobar(m.ultima_intencion == "RISA", "«muy bueno» tras un chiste es que le gustó")
di("cuéntame una adivinanza")
comprobar(m._pregunta_abierta is None, "un chiste con «¿…?» no deja una pregunta abierta")
comprobar(m.adivinanza_activa() and m.esperando_respuesta(), "la adivinanza espera su respuesta")
comprobar(m.es_para_mi("háblame más de eso") or m._hilo().actual() is not None, "«háblame más de eso» se entiende por el hilo")
r = di("de qué estábamos hablando")
comprobar(r.startswith("Hablábamos de"), f"«{r}»")
m.cerrar()

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
