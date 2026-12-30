"""MILLER · Prueba de las adivinanzas que esperan respuesta, la resolución de problemas, la detección del idioma y la del
sistema operativo. Sin internet y sin tocar datos/ (el cerebro no se crea: se usa con Cerebro.__new__ para detectar)."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import random
import types

try:
    import pygame  # noqa: F401
except ImportError:
    class _M:
        def __getattr__(self, n):
            return lambda *a, **k: None
    pygame = types.ModuleType("pygame"); pygame.mixer = _M(); pygame.mixer.music = _M(); pygame.init = lambda *a, **k: None
    _sys.modules["pygame"] = pygame

from cerebro import adivinanzas as adv
from cerebro.juegos import pide_adivinanza
from cerebro.locales import intencion_local
from utilidades import idioma, plataforma, problemas
from utilidades.numeros import multiplos_en_cifras

fallos = []


def comprobar(nombre, condicion, detalle=""):
    print(("OK    " if condicion else "FALLO ") + nombre + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(nombre)


class Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


# ------------------------------------------------------------ adivinanzas
print("1. Adivinanzas que esperan respuesta")
reloj = Reloj()
juego = adv.JuegoAdivinanzas(espera_s=10, azar=random.Random(3), reloj=reloj)
pregunta = juego.nueva(0)                                         # ¿Qué tiene dientes y no muerde? → peine
comprobar("la pregunta no trae la respuesta", "peine" not in pregunta.lower() and "?" in pregunta, pregunta)
comprobar("queda esperando respuesta", juego.activo() and not juego.vencida())
j = juego.juzgar("una silla")
comprobar("una frase que no es la respuesta no se juzga sola (la decide quien llama)", j is None)
j = juego.intento("una silla")
comprobar("un fallo tiene su respuesta", j.tipo == "fallo" and j.texto, j)
j = juego.juzgar("dame una pista")
comprobar("pide pista y la recibe", j.tipo == "pista" and "espejo" in j.texto, j)
j = juego.juzgar("es el peinee")
comprobar("acierta aunque se oiga mal («peinee»)", j.tipo == "acierto" and "peine" in j.texto and "¿Otra?" in j.texto, j)
comprobar("tras acertar, el juego termina", not juego.activo())

juego.nueva(1)                                                    # reloj
j = juego.juzgar("me rindo")
comprobar("«me rindo» le da la respuesta", j.tipo == "revelar" and "reloj" in j.texto, j)

juego.nueva(2)                                                    # escalera
for intento in ("una mesa", "un gato"):
    juego.intento(intento)
j = juego.intento("la luna")
comprobar("al tercer fallo pregunta si se rinde o quiere otra oportunidad",
          "rinde" in j.texto and "oportunidad" in j.texto, j)
j = juego.juzgar("no")
comprobar("«no» (no me rindo) le da otra oportunidad y repite la pregunta", j.tipo == "otra" and "sube y baja" in j.texto, j)
j = juego.juzgar("escaleras")
comprobar("y luego puede acertar", j.tipo == "acierto", j)

juego.nueva(4)                                                    # toalla
reloj.t += 11
comprobar("callado más del tiempo: vence", juego.vencida())
texto = juego.por_silencio()
comprobar("silencio → pregunta si se rinde o quiere otra oportunidad", texto and "rinde" in texto, texto)
comprobar("y sigue esperando", juego.activo() and not juego.vencida())
j = juego.juzgar("si")
comprobar("«sí» a «¿se rinde?» le da la respuesta", j.tipo == "revelar" and "toalla" in j.texto, j)

juego.nueva(5)                                                    # mapa
reloj.t += 11
juego.por_silencio()
reloj.t += 11
texto = juego.por_silencio()
comprobar("dos silencios seguidos: le dice la respuesta y termina", texto and "mapa" in texto and not juego.activo(), texto)

juego.nueva(17)                                                   # kilo de hierro o de plumas
j = juego.juzgar("pesan igual")
comprobar("acepta respuestas de varias palabras", j.tipo == "acierto" and "lo mismo" in j.texto, j)
print("1b. Oportunidades limitadas y la respuesta dicha UNA sola vez")
for a in adv.ADIVINANZAS:
    comprobar(f"la explicación de «{a.pregunta[:28]}…» no repite la respuesta",
              not a.explicacion or adv.parecido(a.explicacion, a.respuestas[0]) < adv.JuegoAdivinanzas.ACIERTO,
              a.explicacion)
juego.nueva(9)                                                    # la pera
j = juego.juzgar("me rindo")
comprobar("«me rindo» dice la respuesta una vez", j.tipo == "revelar" and j.texto.lower().count("pera") == 1, j.texto)
comprobar("un segundo «me rindo» (o su eco) no la repite", adv.es_rendirse("me rindo") and "pera" not in juego.ya_dicha())
comprobar("ni la repite si se oye la respuesta otra vez", juego.juzgar_repetido("la pera"))
juego.nueva(2)
for intento in ("mesa", "gato", "luna"):
    j = juego.intento(intento)
pedidas, fin = 0, None
for ronda in range(10):                                           # pide otra oportunidad sin parar
    j = juego.juzgar("otra oportunidad")
    if j.tipo != "otra":
        fin = j
        break
    pedidas += 1
    for intento in ("perro", "sol"):
        j = juego.intento(intento)
        if j.tipo == "revelar":
            fin = j
            break
    if fin:
        break
comprobar(f"las oportunidades NO son infinitas (como mucho {adv.MAX_OPORTUNIDADES})",
          pedidas == adv.MAX_OPORTUNIDADES and fin is not None and fin.tipo == "revelar", f"{pedidas} {fin}")
comprobar("al acabarse, dice la respuesta y termina", "escalera" in fin.texto and not juego.activo(), fin.texto)
juego.nueva(3)
for k in range(adv.MAX_OPORTUNIDADES + 1):
    reloj.t += 11
    texto = juego.por_silencio()
    if juego.activo():
        juego.juzgar("no")
comprobar("callando y pidiendo «otra» también se acaba", not juego.activo() and "hoyo" in texto, texto)

comprobar("pide_adivinanza reconoce el pedido", pide_adivinanza("juguemos a las adivinanzas") and not pide_adivinanza("pon musica"))
comprobar("«otra» tras terminar pide otra", adv.pide_otra("cuentame otra") and not adv.pide_otra("pon musica"))

# ------------------------------------------------------------ problemas
print("2. Resolución de problemas")
CASOS = [
    ("resuelve 2x + 3 = 11", "x vale 4"),
    ("dos equis mas tres igual a once", "x vale 4"),
    ("despeja x en 5x - 2 = 3x + 8", "x vale 5"),
    ("3x = 2", "2/3"),
    ("si 3 kilos cuestan 12 mil cuanto cuestan 5 kilos", "20.000"),
    ("si 4 obreros tardan 10 dias cuanto tardan 8 obreros", "5 dias"),
    ("cuantos metros son 3 kilometros", "3.000 metros"),
    ("convierte 100 fahrenheit a celsius", "37,78"),
    ("cuantos megas son 2 gigas", "2.048"),
    ("cuantos litros son 5 kilos", "miden cosas distintas"),
    ("que porcentaje es 30 de 120", "25 %"),
    ("descuento del 20 por ciento a 50 mil", "40.000"),
    ("sumale el 19 por ciento a 100 mil", "119.000"),
    ("promedio de 4, 8 y 9", "7"),
]
for frase, esperado in CASOS:
    r = problemas.resolver(frase) or ""
    comprobar(f"«{frase}» → {esperado}", esperado in r and problemas.es_problema(frase), r)
for frase in ("pon musica", "cuanto es 2 mas 2", "baja el volumen en 10", "cuantos dias faltan para navidad",
              "cuanto he gastado esta semana", "pasa a la siguiente cancion", "pon la cancion 5 de la lista"):
    comprobar(f"«{frase}» no es un problema", not problemas.es_problema(frase))
comprobar("«45 mil» y «2,5 millones» en cifras (una sola función para gastos y problemas)",
          multiplos_en_cifras("gaste 45 mil y 2,5 millones") == "gaste 45000 y 2500000")

# ------------------------------------------------------------ idioma
print("3. Detección del idioma")
for frase, esperado in (("what time is it", "en"), ("como você está hoje", "pt"), ("je voudrais écouter de la musique", "fr"),
                        ("vorrei ascoltare la musica adesso", "it"), ("pon la musica por favor", "es"),
                        ("toca a música", "es"), ("me gusta esa canción", "es")):
    comprobar(f"«{frase}» → {esperado}", idioma.detectar(frase)[0] == esperado, idioma.detectar(frase))
for frase, esperado in (("play music", "pon musica"), ("can you play some music please", "pon musica"),
                        ("next song", "siguiente cancion"), ("volume up", "sube el volumen"),
                        ("set the volume to 40", "volumen 40"), ("what time is it", "que hora es"),
                        ("play bohemian rhapsody", "reproduce bohemian rhapsody"), ("tell me a riddle", "cuentame una adivinanza")):
    comprobar(f"«{frase}» → «{esperado}»", idioma.orden_en_espanol(frase) == esperado, idioma.orden_en_espanol(frase))
comprobar("lo dicho en español no se traduce", idioma.orden_en_espanol("pon musica") is None)

# ------------------------------------------------------------ plataforma
print("4. Sistema operativo")
comprobar("detecta un sistema", plataforma.SISTEMA in ("windows", "linux", "macos", "otro"))
comprobar("solo una bandera a la vez", sum((plataforma.ES_WINDOWS, plataforma.ES_LINUX, plataforma.ES_MAC)) <= 1)
comprobar("describir() lo dice en una frase", plataforma.describir().startswith("Estoy corriendo en"), plataforma.describir())
comprobar("sin ventana: banderas solo en Windows", (plataforma.SIN_VENTANA != 0) == plataforma.ES_WINDOWS)
comprobar("ffmpeg con .exe solo en Windows", plataforma.ejecutable("ffmpeg") == ("ffmpeg.exe" if plataforma.ES_WINDOWS else "ffmpeg"))
comprobar("raíz del disco", plataforma.raiz_del_disco() == ("C:\\" if plataforma.ES_WINDOWS else "/"))
falta = plataforma.que_falta_para_portapapeles()
comprobar("dice qué falta para el portapapeles (o nada)", falta == "" or isinstance(falta, str) and falta)

# ------------------------------------------------------------ detección de órdenes
print("5. Detección de las órdenes nuevas")
for frase, esperada in (("miller que sistema operativo tengo", "SISTEMA_OPERATIVO"),
                        ("miller estoy en windows o linux", "SISTEMA_OPERATIVO"),
                        ("miller en que idioma te hablo", "IDIOMA"),
                        ("miller que idioma es je voudrais un cafe", "IDIOMA"),
                        ("miller resuelve 2x + 3 = 11", "RESOLVER_PROBLEMA"),
                        ("miller cuantos metros son 3 kilometros", "RESOLVER_PROBLEMA"),
                        ("miller cuantos dias faltan para navidad", "DIAS_FECHA"),
                        ("miller gaste 45 mil en almuerzo", "GASTO_AGREGAR")):
    comprobar(f"«{frase}» → {esperada}", intencion_local(frase) == esperada, intencion_local(frase))
try:
    from cerebro.cerebro import Cerebro
    c = Cerebro.__new__(Cerebro)
    for frase, esperada in (("miller cuentame una adivinanza", "ADIVINANZA"), ("juguemos a las adivinanzas", "ADIVINANZA"),
                            ("hazme un acertijo", "ADIVINANZA"), ("cuentame un chiste", "CHISTE"),
                            ("cual es el colmo de un jardinero", "CHISTE")):
        obtenida = c.detectar_intencion(c.normalizar_texto(frase))
        comprobar(f"«{frase}» → {esperada}", obtenida == esperada, obtenida)
except Exception as error:
    comprobar("detección con el cerebro", False, repr(error))

print()
print("Todas las pruebas de juegos y habilidades pasaron." if not fallos else f"FALLARON {len(fallos)}: {fallos}")
if fallos:
    raise SystemExit(1)
