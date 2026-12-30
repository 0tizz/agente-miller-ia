"""MILLER · La ventana de contexto de la conversación (como la de Claude).

  1. Cada frase ocupa fichas; la ventana tiene capacidad y un porcentaje que ve el Chat.
  2. Al 80 % avisa (nivel «aviso»); al 100 % queda «lleno» y, si no se limpia, lo más antiguo se resume solo: nunca se
     pasa de la capacidad.
  3. Limpiar el chat COMPACTA: un resumen (temas, cosas nombradas, lo pedido, lo último dicho) y los últimos turnos.
  4. «Olvida la conversación» empieza de cero. Lo muy antiguo no se pierde: pasa al resumen.
  5. En el cerebro: las órdenes nuevas, limpiar con el «sí» a la pregunta, el resumen para la mente conversadora.
  6. La iniciativa pide permiso para avisar antes de llenarse (una vez por llenado) y ofrece limpiar.
  7. principal.py: «limpia el chat» compacta y «olvida la conversación» borra todo.
Sin datos reales: todo en memoria o en carpetas temporales."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
import types
from datetime import datetime, timedelta

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_ctx_"))
from cerebro.ventana_contexto import VentanaContexto, fichas  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


print("1. Fichas, capacidad y porcentaje")
cambios = []
v = VentanaContexto(capacidad=400, aviso=0.8, conservar=4, describir={"SUBIR_VOLUMEN": "subir el volumen",
                                                                      "REPRODUCIR_CANCION": "poner una canción"}.get)
v.al_cambiar = cambios.append
comprobar("unas 4 letras por ficha", fichas("a" * 40) == 10 and fichas("") == 1)
v.agregar("usuario", "pon amorfoda de bad bunny")
v.anotar_ultimo("usuario", intencion="REPRODUCIR_CANCION", entidad="Amorfoda", tema="la música")
v.agregar("miller", "Afirmativo. Reproduciendo Amorfoda.")
e = v.estado()
comprobar("cuenta lo usado y el porcentaje", e["usadas"] == fichas("pon amorfoda de bad bunny") + fichas(
    "Afirmativo. Reproduciendo Amorfoda.") and e["porcentaje"] == round(e["usadas"] / 400 * 100), str(e))
comprobar("avisa a la barrita del Chat en cada cambio", len(cambios) == 2 and cambios[-1]["nivel"] == "normal")

print("2. Aviso al 80 % y lleno al 100 % (sin desbordarse)")
frase = "x" * 40                                  # 10 fichas
while v.estado()["uso"] < 0.8:
    v.agregar("usuario", "sube el volumen " + frase)
    v.anotar_ultimo("usuario", intencion="SUBIR_VOLUMEN", tema="el volumen")
comprobar("al 80 % el nivel es «aviso»", v.estado()["nivel"] == "aviso", str(v.estado()))
for i in range(40):
    v.agregar("miller", f"respuesta larga número {i} " + frase * 2)
e = v.estado()
comprobar("al llenarse: «lleno», al 100 %", e["nivel"] == "lleno" and e["porcentaje"] == 100, str(e))
comprobar("pero nunca pasa de su capacidad: lo más antiguo se resume solo", v.usadas() <= 400 and v.resumen is not None,
          str(v.usadas()))

print("3. Limpiar el chat compacta y sigue la conversación")
v.agregar("usuario", "hablame de los agujeros negros")
v.anotar_ultimo("usuario", intencion="PREGUNTA_INTERNET", tema="agujeros negros")
v.agregar("miller", "Un agujero negro es una región donde la gravedad no deja escapar ni la luz.")
texto = v.compactar()
e = v.estado()
comprobar("quedan solo los últimos turnos (4)", len(v.turnos) == 4, str(len(v.turnos)))
comprobar("ya no está lleno y baja el porcentaje", e["nivel"] == "normal" and e["porcentaje"] < 50, str(e))
comprobar("el resumen dice de qué se habló, qué se nombró y qué pidió", "la música" in texto and "Amorfoda" in texto
          and "subir el volumen" in texto, texto)
comprobar("y lo último que dijo antes", "Lo último que dijo antes" in texto, texto)
comprobar("los temas siguen sabiéndose (recientes primero)", v.temas()[0] == "agujeros negros" and "la música" in v.temas(),
          str(v.temas()))
comprobar("para conversar: primero el resumen", v.para_conversar()[0]["rol"] == "resumen")
comprobar("«resume la conversación»", v.describir_resumen().startswith("Resumen de la conversación")
          and "agujeros negros" in v.describir_resumen() or "Hablamos de" in v.describir_resumen(), v.describir_resumen())
comprobar("«¿cuánto contexto queda?»", v.describir_estado().startswith("Contexto al ") and "resumen" in v.describir_estado(),
          v.describir_estado())

print("4. Olvidar y lo muy antiguo")
v.olvidar()
comprobar("olvidar: sin turnos ni resumen, al 0 %", not v.turnos and v.resumen is None and v.estado()["porcentaje"] == 0)
viejo = datetime.now() - timedelta(minutes=200)
w = VentanaContexto(capacidad=2000, conservar=2)
for i in range(4):
    w.agregar("usuario", f"pon la cancion numero {i}", momento=viejo)
    w.anotar_ultimo("usuario", tema=f"tema {i}")
w.agregar("usuario", "y ahora que hora es", caducar_minutos=120)
comprobar("lo de hace más de 2 horas no se pierde: pasa al resumen", len(w.turnos) == 2 and w.resumen
          and "tema 0" in w.resumen["texto"], str([t["contenido"] for t in w.turnos]))
w.reemplazar([])
comprobar("asignar una lista vacía deja la ventana vacía", w.estado()["turnos"] == 0 and w.resumen is None)

print("5. En el cerebro")
from cerebro.cerebro import Cerebro  # noqa: E402
c = Cerebro.__new__(Cerebro)
casos = {"cuanto contexto queda": "ESTADO_CONTEXTO", "como va el contexto": "ESTADO_CONTEXTO",
         "resume la conversacion": "RESUMEN_CONVERSACION", "de que hemos hablado": "RESUMEN_CONVERSACION",
         "olvida la conversacion": "OLVIDAR_CONVERSACION", "empecemos de cero": "OLVIDAR_CONVERSACION",
         "limpia el chat": "LIMPIAR_CHAT", "borra la conversacion": "LIMPIAR_CHAT",
         "que musica no te gusta": "DISGUSTO_MUSICAL", "te gusta esta cancion": "GUSTO_MUSICAL",
         "que musica te gusta": "GUSTO_MUSICAL", "te gusta la cancion amorfoda": "GUSTO_MUSICAL", "que te parece la cancion one": "GUSTO_MUSICAL"}
malas = {t: c.detectar_intencion(t) for t, esperada in casos.items() if c.detectar_intencion(t) != esperada}
comprobar("entiende las órdenes nuevas", not malas, str(malas))
comprobar("«borra la canción» no limpia el chat", c.detectar_intencion("borra la cancion") != "LIMPIAR_CHAT")
c.contexto = [{"rol": "usuario", "contenido": "hola"}]
comprobar("la lista de siempre sigue funcionando (asignar y leer)", [t["contenido"] for t in c.contexto] == ["hola"])
vaciados = []
c.al_limpiar_chat = vaciados.append
for i in range(10):
    c.agregar_contexto("usuario", f"pon la cancion {i}")
    c.ventana_contexto.anotar_ultimo("usuario", intencion="REPRODUCIR_CANCION", entidad=f"canción {i}", tema="la música")
    c.agregar_contexto("miller", f"Reproduciendo canción {i}.")
r = c.limpiar_chat()
comprobar("limpiar el chat compacta y lo dice", r.startswith("Chat limpio") and "resumen" in r and len(c.contexto) == 6, r)
comprobar("y la ventana del Chat recibe el resumen para enseñarlo", vaciados and "canción" in (vaciados[-1] or ""), str(vaciados))
c.pedir_confirmacion({"tipo": "limpiar_chat"})
r, orden = c._resolver_confirmacion("si")
comprobar("«¿Lo limpio ya?» → «sí» limpia", r and r.startswith("Chat limpio") and orden is None, str((r, orden)))
r = c.limpiar_chat(completo=True)
comprobar("olvidar la conversación: de cero, sin resumen", "de cero" in r and c.ventana_contexto.resumen is None
          and not c.contexto and vaciados[-1] is None, r)

print("6. La iniciativa pide permiso antes de que se llene")
from cerebro.iniciativa import Iniciativa  # noqa: E402
base = _Path(tempfile.mkdtemp(prefix="ctx_ini_"))
ventana = VentanaContexto(capacidad=200, aviso=0.8)
cer = types.SimpleNamespace(descanso=None, comandos=None, emociones=None, necesidades=None, memoria=None,
                            ventana_contexto=ventana, pedir_confirmacion=lambda *a, **k: None)
i = Iniciativa(cer, ruta_estado=base / "iniciativa.json", intervalo_minimo=900, intervalo_urgente=60, silencio_previo=0,
               espera_autorizacion=5, max_peticiones_hora=4)
i._observar_contexto(False)
comprobar("con poco contexto, nada que decir", not [p for p in i.pendientes() if p["clave"].startswith("contexto:")])
for _ in range(17):
    ventana.agregar("usuario", "x" * 40)
i._observar_contexto(False)
aviso = [p for p in i.pendientes() if p["clave"].startswith("contexto:")]
comprobar("al 80 %: un asunto que ofrece limpiar (con permiso)", len(aviso) == 1 and aviso[0]["accion"] == {"tipo": "limpiar_chat"}
          and "¿Lo limpio ya?" in aviso[0]["texto"], str(aviso))
i._sacar() if hasattr(i, "_sacar") else None
i._observar_contexto(False)
comprobar("una sola vez por llenado", not [p for p in i.pendientes() if p["clave"].startswith("contexto:")])
for _ in range(10):
    ventana.agregar("usuario", "x" * 40)
i.agregar("contexto:aviso:x", "prueba", una_vez=False)
i._observar_contexto(False)
comprobar("lleno: el aviso «casi lleno» se retira (lo pide el Chat con su botón)",
          not [p for p in i.pendientes() if p["clave"].startswith("contexto:aviso")])

print("7. principal.py: limpiar el chat")
import principal  # noqa: E402


class CerebroFalso:
    def __init__(self):
        self.llamadas = []

    def limpiar_chat(self, completo=False):
        self.llamadas.append(completo)
        return "ok"


falso = CerebroFalso()
for frase, completo in (("limpia el chat", False), ("Miller, limpia la conversación", False), ("vacía la terminal", False),
                        ("olvida la conversación", True), ("empecemos de cero", True), ("borra el contexto", True)):
    hecho = principal._comando_de_terminal(falso, frase)
    comprobar(f"«{frase}» → {'olvidar todo' if completo else 'compactar'}", hecho and falso.llamadas[-1] is completo,
              str(falso.llamadas))
comprobar("«pon música» no es una orden del chat", not principal._comando_de_terminal(falso, "pon música"))

print()
print("RESULTADO: " + ("OK" if not fallos else f"FALLO ({len(fallos)})"))
sys = _sys
sys.exit(1 if fallos else 0)
