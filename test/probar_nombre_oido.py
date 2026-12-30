"""MILLER · test.probar_nombre_oido: QUE OIGA SU NOMBRE AUNQUE LO OIGA MAL

En modo normal el nombre suele oírse mal y con poca seguridad, y eso hundía la confianza de toda la frase: «Miller,
pon música» se descartaba y en modo llamada (sin decir el nombre) se oía mejor. Comprueba, sin micrófono ni modelo
(Vosk y PyAudio simulados):
  1. Las formas mal oídas del nombre se escriben «miller».
  2. Con el nombre al principio (o tras «oye»), la confianza se mide con la orden, no con el nombre.
  3. Ruido con el nombre delante sigue descartándose; una frase sin nombre se mide como siempre.
  4. El activador acepta una muletilla delante del nombre y las formas nuevas, y no se activa con frases corrientes."""
import sys as _sys
import types
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))

for nombre_modulo in ("vosk", "pyaudio"):                    # sin micrófono ni modelo en la prueba
    if nombre_modulo not in _sys.modules:
        falso = types.ModuleType(nombre_modulo)
        falso.Model = falso.KaldiRecognizer = falso.PyAudio = object
        falso.SetLogLevel = lambda *a: None
        falso.paInt16 = 8
        _sys.modules[nombre_modulo] = falso

from voz.activador import Activador  # noqa: E402
from voz.escuchador import Escuchador  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


def palabras(*pares):
    """[(palabra, confianza), …] → resultado de Vosk con tiempos seguidos."""
    salida, t = [], 0.0
    for palabra, conf in pares:
        salida.append({"word": palabra, "conf": conf, "start": t, "end": t + 0.4})
        t += 0.45
    return salida


e = Escuchador.__new__(Escuchador)
e._fin_nombre, e.modelo, e.es_orden = None, None, None
e.ultima_confianza = e.ultima_confianza_minima = None
e._clave = lambda: "miller"

print("1. Formas mal oídas del nombre")
for oido, esperado in (("Mi yer pon música", "miller pon musica"), ("miyer pausa", "miller pausa"),
                       ("mil ler siguiente", "miller siguiente"), ("mil le sube", "miller sube"),
                       ("mi canción favorita", "mi cancion favorita")):
    comprobar(f"«{oido}» → «{esperado}»", e._procesar_texto_reconocido(oido) == esperado, e._procesar_texto_reconocido(oido))

print("2. La confianza se mide con la orden, no con el nombre mal oído")
frase = palabras(("miller", 0.03), ("pon", 0.30), ("musica", 0.26))
comprobar("antes: la frase entera no llegaba al mínimo", not e._analizar_confianza({"result": frase}), str(e.ultima_confianza))
comprobar("lleva el nombre", e._lleva_nombre("miller pon musica"))
comprobar("ahora: con el nombre, la orden se entiende y se acepta", e._confianza_tras_nombre(frase))
frase_oye = palabras(("oye", 0.2), ("miller", 0.05), ("sube", 0.4), ("volumen", 0.3))
comprobar("«oye Miller sube volumen»: lleva el nombre", e._lleva_nombre("oye miller sube volumen"))
comprobar("«oye Miller sube volumen»: se acepta", e._confianza_tras_nombre(frase_oye))
e._fin_nombre = 0.4                                          # la segunda escucha dijo dónde acaba el nombre
comprobar("con la segunda escucha, cuenta lo que va tras el nombre", e._confianza_tras_nombre(frase))
comprobar("solo el nombre confirmado por la segunda escucha vale", e._confianza_tras_nombre(palabras(("miguel", 0.1))))
e._fin_nombre = None
comprobar("solo el nombre, sin confirmar, no vale", not e._confianza_tras_nombre(palabras(("miller", 0.1))))

print("3. El ruido sigue fuera")
ruido = palabras(("miller", 0.05), ("la", 0.10), ("de", 0.12), ("se", 0.15))
comprobar("ruido detrás del nombre: se descarta", not e._confianza_tras_nombre(ruido))
comprobar("sin nombre no hay rebaja", not e._lleva_nombre("miguel pon musica") and not e._lleva_nombre("pon musica"))
comprobar("una muletilla sola no es el nombre", not e._lleva_nombre("oye"))

print("4. El activador")
a = Activador("miller", aprender=False)
for frase_txt, orden in (("miller pon musica", "pon musica"), ("oye miller pon musica", "pon musica"),
                         ("eh miller sube el volumen", "sube el volumen"), ("miyer pausa", "pausa"),
                         ("mayer siguiente", "siguiente")):
    r = a.procesar(frase_txt)
    comprobar(f"«{frase_txt}» activa con «{orden}»", r["activado"] and r["orden"] == orden, str(r))
for frase_txt in ("oye pon musica", "mi cancion favorita", "mira esto", "mil veces gracias", "pon musica miller", "oye"):
    comprobar(f"«{frase_txt}» no activa", not a.procesar(frase_txt)["activado"])
otro = Activador("jarvis", aprender=False)
comprobar("con otro nombre, las formas de «miller» no valen", not otro.procesar("miyer pon musica")["activado"])
comprobar("con otro nombre, «oye jarvis pausa» activa", otro.procesar("oye jarvis pausa")["orden"] == "pausa")

print("TODO OK" if not fallos else f"{len(fallos)} FALLO(S)")
if fallos:
    raise SystemExit(1)
