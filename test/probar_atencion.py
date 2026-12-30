"""MILLER · test.probar_atencion: OÍR MEJOR, ENTENDER POR CONTEXTO Y RECORDAR LO QUE VIENE AL CASO

Todo con sonido fabricado y carpetas temporales; no usa el micrófono ni toca datos/ reales.
  1. Subida de la voz: una voz bajita o lejana llega al nivel que el reconocedor entiende; una voz normal casi no se
     toca; el ruido solo (sin voz) NO se sube; nunca satura.
  2. El nombre: «mila pon música» se atiende (solo se parece al nombre, pero detrás viene una orden clara) y
     «mira pon música» o «mi mamá pon música» no.
  3. Contexto: «y la fecha» después de «qué hora es»; «ponla otra vez» y «esa me gusta» saben de qué canción habla.
  4. Recuerdos: la pregunta saca el recuerdo que habla de eso (aunque las palabras no sean iguales) y ninguno cuando
     no hay nada que ver.
  5. Rescate por orden conocida: una frase mal oída que ES una orden no se tira por poca seguridad."""
import sys as _sys
import types
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import shutil
import tempfile

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


# ======================================================================================================================
print("1. Subida de la voz baja o lejana")
from voz import oido  # noqa: E402

if not oido.disponible():
    print("  AVISO numpy no está instalado: esta parte no se puede probar.")
else:
    import numpy as np

    R = 16000

    def voz(segundos, amplitud):
        """Algo parecido a la voz: armónicos de 120 Hz con envolvente de sílabas."""
        t = np.arange(int(R * segundos)) / R
        onda = sum(np.sin(2 * np.pi * 120 * k * t) / k for k in range(1, 12))
        y = onda * (0.5 + 0.5 * np.sin(2 * np.pi * 4 * t))
        return y / np.max(np.abs(y)) * amplitud

    def pasar(amplitud, ruido_amp=0.0, segundos=2, detector=False):
        """Un segundo de silencio y luego la voz, por el filtro y la subida. Devuelve (voz, silencio, ganancia, pico)."""
        muestras = int(R * (1 + segundos))
        ruido = np.random.RandomState(1).normal(0, ruido_amp, muestras) if ruido_amp else np.zeros(muestras)
        señal = np.concatenate([np.zeros(R), voz(segundos, amplitud) if amplitud else np.zeros(int(R * segundos))]) + ruido
        señal = np.clip(señal, -32768, 32767).astype(np.int16)
        filtro, ganancia = oido.FiltroRuido(), oido.Ganancia()
        # El ruido de la habitación lo da el escuchador (medido en los huecos); aquí se conoce: el del ventilador.
        # detector=True simula el detector de voz del escuchador: dice «voz» solo donde la hay (tras el primer segundo).
        salida = [ganancia.aplicar(filtro.procesar(señal[i:i + 1600]), ruido_amp, (i >= R and amplitud > 0) if detector else None)
                  for i in range(0, len(señal), 1600)]
        y = np.concatenate(salida)
        corte = len(y) // 3
        return (float(np.sqrt(np.mean(y[corte + 2000:] ** 2))), float(np.sqrt(np.mean(y[:corte] ** 2))),
                ganancia.ganancia, float(np.max(np.abs(y))))

    objetivo = oido.Ganancia.OBJETIVO
    nivel, _silencio, g_normal, pico = pasar(6000)
    comprobar("una voz normal apenas se toca", g_normal < 3.0, f"x{g_normal:.1f}")
    comprobar("y no satura", pico < 32767, pico)
    nivel_bajo, _s, g_bajo, pico_bajo = pasar(600)
    comprobar("una voz bajita sube de verdad", g_bajo > 8.0, f"x{g_bajo:.1f}")
    comprobar("y llega a un nivel de trabajo", nivel_bajo > objetivo * 0.5, f"{nivel_bajo:.0f}")
    comprobar("sin saturar", pico_bajo < 32767, pico_bajo)
    nivel_lejos, _s, g_lejos, _p = pasar(180)
    comprobar("una voz muy lejana sube al máximo", g_lejos > 15.0, f"x{g_lejos:.1f}")
    comprobar("y se oye mucho más que antes", nivel_lejos > 500, f"{nivel_lejos:.0f}")
    _v, _s, g_ruido, _p = pasar(0, ruido_amp=300)
    comprobar("el ruido solo, sin voz, NO se sube", g_ruido < 1.5, f"x{g_ruido:.1f}")
    voz_f, ruido_f, g_f, _p = pasar(250, ruido_amp=120, detector=True)
    tope = oido.Ganancia().maxima_por_ruido(120)
    comprobar("con ventilador, la voz sube lo que se puede sin subir el ventilador",
              tope * 0.8 < g_f <= tope + 0.01 and voz_f > ruido_f * 2, f"x{g_f:.1f} (tope x{tope:.1f}) voz {voz_f:.0f} ruido {ruido_f:.0f}")
    comprobar("y el ventilador no pasa del techo de ruido", ruido_f <= oido.Ganancia.RUIDO_TECHO, f"{ruido_f:.0f}")
    g = oido.Ganancia()
    for _ in range(40):
        g.aplicar(np.full(1600, 400.0) * np.sin(np.arange(1600) * 0.3), ruido=20, es_voz=False)
    comprobar("si el detector dice que no es voz, la subida no se mueve", g.ganancia == 1.0, f"x{g.ganancia:.1f}")
    comprobar("en una habitación tranquila puede subir mucho", oido.Ganancia().maxima_por_ruido(15) >= 19.9)
    comprobar("los decibelios se informan", oido.Ganancia().decibelios() == 0.0)

# ======================================================================================================================
print("2. Detección del nombre")
from voz.activador import Activador  # noqa: E402

ORDENES = {"pon musica", "sube el volumen", "que hora es", "siguiente cancion", "pausa la musica"}
activador = Activador("miller", aprender=False, es_orden=lambda t: t in ORDENES)
# Nombre mal oído + orden precisa: se atiende si lo oído tiene al menos una vocal del nombre (i, e en «miller»).
for frase in ("miller pon musica", "mila pon musica", "mi la sube el volumen", "mile que hora es",
              "miye pon musica", "oye mila pon musica", "milo siguiente cancion", "mira pon musica", "mil pon musica",
              "vida sube el volumen", "miguel que hora es"):
    comprobar(f"atiende «{frase}»", activador.procesar(frase)["activado"])
for frase in ("mi mama pon musica", "pon musica", "la casa esta sucia", "hola pon musica", "ojo pon musica",
              "mila cuentame un secreto", "dame mil pesos", "mire usted que cosas", "sube el volumen",
              "vida pon musica que te quiero mucho y no me olvides nunca jamas"):
    comprobar(f"NO atiende «{frase}»", not activador.procesar(frase)["activado"])
comprobar("sin saber qué es una orden, solo vale el nombre de verdad",
          not Activador("miller", aprender=False).procesar("mila pon musica")["activado"])
comprobar("la orden sale limpia, sin el nombre", activador.procesar("mila pon musica")["orden"] == "pon musica")

# ======================================================================================================================
print("3. Contexto de la conversación")
from cerebro.entendimiento import ContextoOrdenes  # noqa: E402

ctx = ContextoOrdenes()
ctx.registrar("HORA", "que hora es")
comprobar("«y la fecha» tras preguntar la hora", ctx.resolver("y la fecha") == "que dia es hoy")
comprobar("«y el clima» también", ctx.resolver("y el clima") == "que clima hace")
otro = ContextoOrdenes()
otro.registrar("REPRODUCIR_MUSICA", "pon musica")
comprobar("«y la fecha» suelta, sin pregunta antes, no se inventa nada", otro.resolver("y la fecha") is None)
comprobar("una frase larga no se toma por seguimiento", ctx.resolver("y la fecha de mi cumpleanos cuando es") is None)
musica = ContextoOrdenes()
musica.registrar("REPRODUCIR_CANCION", "pon thunderstruck", cancion="thunderstruck")
comprobar("«ponla otra vez» sabe cuál", musica.resolver("ponla otra vez") == "pon thunderstruck")
comprobar("«agrégala a la cola» también", musica.resolver("agregala a la cola") == "agrega thunderstruck a la cola")
comprobar("«esa me gusta» también", musica.resolver("esa me gusta") == "me gusta thunderstruck")
comprobar("sin canción, no se inventa", ContextoOrdenes().resolver("ponla otra vez") is None)
ctx_largo = ContextoOrdenes()
for i in range(25):
    ctx_largo.registrar("HORA", f"orden {i}")
comprobar("recuerda muchas órdenes seguidas", len(ctx_largo.historial) > 10, len(ctx_largo.historial))

# ======================================================================================================================
print("4. Recuerdos que vienen al caso")
from utilidades import seguridad  # noqa: E402

base = Path = _Path(tempfile.mkdtemp(prefix="miller_atencion_"))
try:
    seguridad.DIR_SEGURIDAD = base / "seguridad"
    from cerebro.memoria import Memoria  # noqa: E402

    memoria = Memoria(ruta=base / "memoria.json")
    for contenido, categoria in (("guarde las llaves en el cajon de la cocina", "objetos"),
                                 ("el cumpleanos de mi hermana es el 14 de marzo", "fechas"),
                                 ("la clave del wifi la cambie el mes pasado", "casa"),
                                 ("mi equipo favorito juega los domingos", "deporte")):
        memoria.guardar_recuerdo(contenido, categoria)

    def primero(consulta):
        salida = memoria.recuperar_relevantes(consulta, limite=3)
        return salida[0]["contenido"] if salida else ""

    comprobar("«dónde están mis llaves» saca el de las llaves", "llaves" in primero("donde estan mis llaves"))
    comprobar("y solo ese", len(memoria.recuperar_relevantes("donde estan mis llaves", limite=3)) == 1)
    comprobar("«cuándo cumple años mi hermana»", "hermana" in primero("cuando cumple anos mi hermana"))
    comprobar("«qué sabes de deporte» (por la categoría)", "equipo" in primero("que sabes de deporte"))
    comprobar("una pregunta de otro tema no saca nada",
              memoria.recuperar_relevantes("a que hora sale el tren a paris") == [])
    comprobar("un saludo tampoco", memoria.recuperar_relevantes("hola que tal") == [])
    comprobar("buscar «llave» encuentra «llaves»", len(memoria.buscar_recuerdo("llave")) == 1)
    comprobar("buscar algo que no tiene no devuelve nada", memoria.buscar_recuerdo("dinosaurios") == [])
    comprobar("sin pregunta, sigue dando los más importantes", len(memoria.recuperar_relevantes()) >= 3)
finally:
    shutil.rmtree(base, ignore_errors=True)

# ======================================================================================================================
print("5. Rescate de lo mal oído que sí es una orden")


class _Musica:
    def __init__(self):
        self.volumen, self.sonando = 0.0, False
    def set_volume(self, v): self.volumen = v
    def get_volume(self): return self.volumen
    def get_busy(self): return self.sonando
    def __getattr__(self, n): return lambda *a, **k: None


class _Mixer:
    def __init__(self): self.music = _Musica()
    def get_init(self): return (16000, -16, 1)
    def __getattr__(self, n): return lambda *a, **k: None


pygame = types.ModuleType("pygame")
pygame.mixer, pygame.init, pygame.error = _Mixer(), (lambda *a, **k: None), Exception
_sys.modules.setdefault("pygame", pygame)
_sys.modules.setdefault("pyaudio", types.ModuleType("pyaudio"))
vosk = types.ModuleType("vosk")
vosk.Model = vosk.KaldiRecognizer = lambda *a, **k: None
vosk.SetLogLevel = lambda *a, **k: None
_sys.modules.setdefault("vosk", vosk)
from voz.escuchador import Escuchador  # noqa: E402

oyente = Escuchador.__new__(Escuchador)
oyente.es_orden = lambda texto: texto in ORDENES
oyente.ultima_confianza = 0.15
comprobar("una orden conocida mal oída se acepta", oyente._es_orden_clara("pon musica"))
comprobar("algo que no es una orden, no", not oyente._es_orden_clara("la casa esta sucia"))
oyente.ultima_confianza = 0.02
comprobar("si se oyó malísimo, ni aun siendo orden", not oyente._es_orden_clara("pon musica"))
oyente.ultima_confianza, oyente.es_orden = 0.15, None
comprobar("sin saber qué es una orden, no rescata nada", not oyente._es_orden_clara("pon musica"))

print("\nTODO OK" if not fallos else f"\n{len(fallos)} FALLOS: {fallos}")
_sys.exit(1 if fallos else 0)
