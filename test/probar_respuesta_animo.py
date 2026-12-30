"""MILLER · test.probar_respuesta_animo: «cómo te sientes» responde según lo que pasa AHORA. Si la música suena,
pausada o parada, la frase lo dice o lo calla; una causa de hace horas o de otra sesión no se repite."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from cerebro.emociones import Emociones  # noqa: E402

fallos = 0


def comprobar(nombre, cumple, detalle=""):
    global fallos
    fallos += not cumple
    print(f"  {'OK   ' if cumple else 'FALLO'} {nombre}" + (f"  ({detalle})" if detalle and not cumple else ""))


class Reproductor:
    def __init__(self):
        self.reproduciendo, self.pausado, self.cancion_actual = False, False, None

    def esta_reproduciendo(self):
        return self.reproduciendo and not self.pausado

    def esta_pausado(self):
        return self.pausado


print("1. Con música sonando, la respuesta dice qué suena")
r = Reproductor()
e = Emociones(ruta=None, reproductor=r)
r.reproduciendo, r.cancion_actual = True, Path("audios/Bad Bunny - Amorfoda.mp3")
texto = e.describir()
comprobar("nombra la canción que suena", "Amorfoda" in texto, texto)

print("2. En pausa, lo dice y no afirma que suena")
r.pausado = True
texto = e.describir()
comprobar("dice que está en pausa", "en pausa" in texto, texto)
comprobar("no dice que suena", "escuchando" not in texto and "Está sonando" not in texto, texto)

print("3. Parada, no menciona la música")
r.reproduciendo = r.pausado = False
texto = e.describir()
comprobar("no menciona música", "música" not in texto and "escuchando" not in texto, texto)

print("4. Una causa de música de otra sesión no se cuenta")
e2 = Emociones(ruta=None, reproductor=r)
e2.motivos["alegria"] = "está sonando música"              # guardada antes, sin fecha de esta sesión
e2.sentir("alegria", 0.5)
comprobar("la causa vieja no aparece", "sonando música" not in e2.describir())

print("5. Las aperturas rotan, no siempre «Me siento»")
e3 = Emociones(ruta=None, reproductor=Reproductor())
e3.sentir("alegria", 0.8)
frases = {e3.describir().split(",")[0] for _ in range(6)}
comprobar("más de una apertura", len(frases) >= 2, str(frases))

print("RESULTADO:", "OK" if fallos == 0 else f"{fallos} FALLO(S)")
sys.exit(1 if fallos else 0)
