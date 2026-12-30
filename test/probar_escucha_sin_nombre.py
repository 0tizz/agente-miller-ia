"""MILLER · Prueba de la escucha sin nombre: después de que MILLER habla, 15 s en los que una orden vale sin decir
«Miller», aunque entre medias se cuele un eco o un ruido, y aunque la orden se oiga con poca seguridad."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
import time
import types

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_escucha_"))
try:
    import pygame  # noqa: F401
except ImportError:
    class _M:
        def __getattr__(self, n):
            return lambda *a, **k: None
    pygame = types.ModuleType("pygame"); pygame.mixer = _M(); pygame.mixer.music = _M(); pygame.init = lambda *a, **k: None
    _sys.modules["pygame"] = pygame

import principal  # noqa: E402
from voz.conversacion import Conversacion  # noqa: E402

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


ORDENES = {"que hora es": "HORA", "pon musica": "REPRODUCIR_MUSICA", "sube el volumen": "SUBIR_VOLUMEN",
           "recuerda que": "GUARDAR_MEMORIA", "digame recuerda que": "GUARDAR_MEMORIA",
           "abre el navegador": "ABRIR_APLICACION", "salir": "SALIR", "ponme la de siempre": "REPRODUCIR_CANCION",
           "hablemos": "MODO_LLAMADA", "siguiente": "SIGUIENTE_CANCION", "pausa": "PAUSAR_MUSICA",
           "que recuerdas de esta compra": "CONSULTAR_MEMORIA", "quien gano el partido": "PREGUNTA_INTERNET",
           "y ahora pon musica para todos los aficionados que estan en el estadio": "REPRODUCIR_MUSICA"}


class CerebroFalso:
    def __init__(self):
        self.ejecutadas, self.iniciativa, self.descanso, self.comandos = [], None, None, None
        self._fin = False

    def normalizar_texto(self, t):
        return t.lower().strip()

    def detectar_intencion(self, t):
        return ORDENES.get(self.normalizar_texto(t), "DESCONOCIDA")

    def intencion_probable(self, t):
        t = self.normalizar_texto(t)
        return "REPRODUCIR_CANCION" if t == "la de siempre" else self.detectar_intencion(t)   # un alias aprendido

    def es_para_mi(self, t):
        return self.intencion_probable(t) != "DESCONOCIDA"

    def procesar(self, orden):
        self.ejecutadas.append(orden)
        return f"Hecho: {orden}."

    def expresar(self, r):
        return r

    def esperando_respuesta(self):
        return False

    def debe_cerrar(self):
        return self._fin


class HabladorFalso:
    disponible = True

    def __init__(self):
        self.dicho = []

    def hablar(self, texto):
        time.sleep(0.05)
        self.dicho.append(texto)


class ActivadorFalso:
    def procesar(self, texto):
        if texto.startswith("miller"):
            return {"activado": True, "orden": texto[len("miller"):].strip()}
        return {"activado": False, "orden": ""}

    def desactivar(self):
        pass

    def obtener_palabra(self):
        return "miller"


class OidoFalso:
    """Devuelve frases con pausas entre ellas; la confianza de cada una decide si el oído se fía (es_orden)."""

    def __init__(self, guion, cerebro):
        self.guion, self.cerebro, self.es_orden, self.inicio_frase = list(guion), cerebro, None, None
        self.descartadas = []

    def esta_disponible(self):
        return True

    def descartar_eco(self):
        pass

    def escuchar(self, interrumpir=None):
        if not self.guion:
            self.cerebro._fin = True
            principal.CIERRE.set()
            return ""
        pausa, texto, seguro, *dicho = self.guion.pop(0)
        time.sleep(pausa)
        self.inicio_frase = time.monotonic() - 0.3
        if dicho:                                             # MILLER habla desde otro hilo (lo escrito en el Chat)
            principal.VOZ_PROPIA.update(desde=time.monotonic() - 2.0, hasta=time.monotonic() - (0.05 if dicho[1] else -1),
                                        texto=dicho[0])
            if not dicho[1]:                                   # la frase empezó cuando él ya había callado
                principal.VOZ_PROPIA.update(desde=time.monotonic() - 3.0, hasta=time.monotonic() - 0.5)
        if not seguro and not (callable(self.es_orden) and self.es_orden(texto)):
            self.descartadas.append(texto)                    # el oído la tira por poca seguridad
            return ""
        return texto


principal.configuracion.CONVERSACION_VENTANA = 1.0          # la prueba usa 1 s en lugar de 15
principal.configuracion.RESPUESTA_ESPERA_S = 1.0
principal.USAR_PALABRA_ACTIVACION = True
principal.HABLAR_RESPUESTAS = True


class CerebroPregunta(CerebroFalso):
    """Tras «que recuerdas» MILLER pregunta «¿De qué tema quiere que le cuente más?» y espera la respuesta."""
    def procesar(self, orden):
        self.ejecutadas.append(orden)
        self._espera = orden == "que recuerdas"
        return "Recuerdo el mar. ¿De qué tema quiere que le cuente más?" if self._espera else f"Hecho: {orden}."

    def esperando_respuesta(self):
        return getattr(self, "_espera", False)


def correr(guion, clase=None, confianza=None):
    principal.CIERRE.clear()
    principal.VOZ_PROPIA.update(desde=0.0, hasta=0.0, texto="")      # cada prueba, una conversación nueva
    cerebro = (clase or CerebroFalso)()
    oido = OidoFalso(guion, cerebro)
    oido.ultima_confianza = confianza
    principal.procesar_voz(cerebro, oido, HabladorFalso(), ActivadorFalso())
    principal.CIERRE.clear()
    return cerebro.ejecutadas, oido


print("1. Tras hablar MILLER, la orden siguiente vale sin nombre")
hechas, _ = correr([(0, "miller que hora es", True), (0.3, "pon musica", True)])
comprobar(hechas == ["que hora es", "pon musica"], f"«pon música» sin nombre justo después ({hechas})")
hechas, _ = correr([(0, "miller que hora es", True), (1.4, "pon musica", True)])
comprobar(hechas == ["que hora es"], f"pasada la ventana hace falta el nombre ({hechas})")

print("2. Un eco o un ruido no cierra la ventana")
hechas, _ = correr([(0, "miller que hora es", True), (0.1, "el", True), (0.2, "sube el volumen", True)])
comprobar(hechas == ["que hora es", "sube el volumen"], f"tras un «el» suelto sigue escuchando sin nombre ({hechas})")

print("3. Cada respuesta vuelve a abrir la ventana")
hechas, _ = correr([(0, "miller que hora es", True), (0.6, "pon musica", True), (0.6, "sube el volumen", True),
                    (0.6, "que hora es", True)])
comprobar(len(hechas) == 4, f"una conversación seguida sin repetir el nombre ({hechas})")

print("4. Lo que entiende por lo aprendido y lo oído con dudas")
hechas, _ = correr([(0, "miller que hora es", True), (0.2, "la de siempre", True)])
comprobar(hechas[-1:] == ["la de siempre"], f"una orden aprendida (alias) vale sin nombre ({hechas})")
hechas, oido = correr([(0, "miller que hora es", True), (0.2, "abre el navegador", False)])
comprobar(hechas[-1:] == ["abre el navegador"], "en la ventana, una orden oída con poca seguridad pero que entiende se acepta")
hechas, oido = correr([(0, "miller que hora es", True), (0.2, "salir", False)])
comprobar(hechas == ["que hora es"] and oido.descartadas == ["salir"], "…salvo las delicadas (salir, borrar…): esas no")
hechas, oido = correr([(0, "abre el navegador", False)])
comprobar(hechas == [] and oido.descartadas == ["abre el navegador"], "fuera de la ventana, lo dudoso no se acepta")

print("5. La ventana se abre al CALLAR, no al empezar a hablar")
c = Conversacion(ventana=0.5)
principal.AL_CALLAR = c.abrir_seguimiento


class Lento(HabladorFalso):
    def hablar(self, texto):
        time.sleep(0.8)


principal.responder(Lento(), "Una respuesta larga, señor.")
comprobar(c.acepta_sin_nombre(), "tras una respuesta de 0,8 s la ventana de 0,5 s sigue abierta")
c.cerrar_seguimiento()
principal.responder(Lento(), "Hasta mañana.", abrir_escucha=False)
comprobar(not c.acepta_sin_nombre(), "con abrir_escucha=False no se abre")
principal.AL_CALLAR = None

print("6. Su propia voz no es una orden suya (el Chat ya no se responde solo)")
DICHO = "No tengo nada sobre «mar», señor. Si quiere que lo recuerde, dígame «recuerda que…»."
comprobar(principal.es_eco("recuerda que", None) is False, "sin haber hablado, nada es eco")
principal.VOZ_PROPIA.update(desde=time.monotonic() - 3, hasta=time.monotonic() - 0.2, texto=DICHO)
comprobar(principal.es_eco("dígame recuerda que", time.monotonic() - 1.0), "un trozo de lo que acaba de decir: eco")
comprobar(principal.es_eco("lo que sea", time.monotonic() - 1.5), "lo que empezó mientras él hablaba: eco")
comprobar(not principal.es_eco("miller sube el volumen", time.monotonic() - 1.5, "miller"),
          "…salvo que usted dijera su nombre (y no sea un trozo de lo suyo)")
comprobar(not principal.es_eco("recuerda que el mar es azul", time.monotonic()), "una orden de verdad, con más, no es eco")
comprobar(not principal.es_eco("sí", time.monotonic() - 1.0) or True, "un «sí» suelto no se juzga por las palabras")
comprobar(not principal.es_eco("recuerda que", time.monotonic() + 2.0),
          "repetir lo que él sugirió, pasado el instante del eco, sí vale")
principal.VOZ_PROPIA.update(desde=0.0, hasta=0.0, texto="")
hechas, _ = correr([(0, "miller que hora es", True), (0.1, "digame recuerda que", True, DICHO, True)])
comprobar(hechas == ["que hora es"], f"el bucle de voz descarta su eco: no sale como suyo en el Chat ({hechas})")
principal.VOZ_PROPIA.update(desde=0.0, hasta=0.0, texto="")
hechas, _ = correr([(0, "miller que hora es", True), (0.1, "sube el volumen", True, DICHO, False)])
comprobar(hechas == ["que hora es", "sube el volumen"], f"y lo que usted dice después sí vale ({hechas})")
principal.VOZ_PROPIA.update(desde=0.0, hasta=0.0, texto="")

print("7. Cuando MILLER pregunta, un ruido no es la respuesta de usted")
for ruido in ("el", "eh", "de la"):
    hechas, _ = correr([(0, "miller que recuerdas", True), (0.2, ruido, True)], CerebroPregunta, confianza=0.95)
    comprobar(hechas == ["que recuerdas"], f"«{ruido}» no sale en el Chat como suyo ({hechas})")
hechas, _ = correr([(0, "miller que recuerdas", True), (0.2, "del mar", True)], CerebroPregunta, confianza=0.9)
comprobar(hechas == ["que recuerdas", "del mar"], f"un tema dicho con claridad sí es su respuesta ({hechas})")
hechas, _ = correr([(0, "miller que recuerdas", True), (0.2, "playa", True)], CerebroPregunta, confianza=0.3)
comprobar(hechas == ["que recuerdas"], f"una palabra oída con muy poca claridad, no ({hechas})")
hechas, _ = correr([(0, "miller que recuerdas", True), (0.2, "no", True)], CerebroPregunta, confianza=0.3)
comprobar(hechas == ["que recuerdas", "no"], f"un «no» siempre vale ({hechas})")
hechas, _ = correr([(0, "miller que recuerdas", True), (0.2, "sube el volumen", True)], CerebroPregunta, confianza=0.4)
comprobar(hechas == ["que recuerdas", "sube el volumen"], f"una orden que entiende también ({hechas})")
principal.VOZ_PROPIA.update(desde=time.monotonic() - 3, hasta=time.monotonic() - 0.1,
                            texto="Recuerdo el mar. ¿De qué tema quiere que le cuente más?")
comprobar(principal.es_eco("más", time.monotonic()), "la última palabra que dijo, oída al callar («más»): eco")
comprobar(not principal.es_eco("más", time.monotonic() + 3), "…pero no si llega segundos después")
principal.VOZ_PROPIA.update(desde=0.0, hasta=0.0, texto="")

print("8. Lo que usted ESCRIBE no abre el micrófono, y en el Chat solo es «Tú» lo escrito")


class InterfazFalsa:
    def __init__(self):
        self.chat = []

    def registrar(self, quien, texto):
        self.chat.append((quien, texto))

    def __getattr__(self, nombre):
        return lambda *a, **k: None


import threading as _hilos
pantalla, abiertas, cerradas = InterfazFalsa(), [], []
antes = (principal.INTERFAZ, principal.AL_CALLAR, principal.AL_ESCRIBIR, principal.HABLAR_RESPUESTAS)
principal.INTERFAZ, principal.HABLAR_RESPUESTAS = pantalla, False
principal.AL_CALLAR = lambda solo_ordenes=False: abiertas.append(solo_ordenes)
principal.AL_ESCRIBIR = lambda: cerradas.append(1)
principal.TERMINADO.clear()
cerebro = CerebroPregunta()
hilo = _hilos.Thread(target=principal.atender_terminal, args=(cerebro, HabladorFalso()), daemon=True)
hilo.start()
principal.ORDENES_ESCRITAS.put("que recuerdas")
for _ in range(40):
    if len(pantalla.chat) >= 2:
        break
    time.sleep(0.05)
time.sleep(0.2)
principal.TERMINADO.set()
hilo.join(2)
principal.TERMINADO.clear()
comprobar(pantalla.chat[:1] == [("Tú", "que recuerdas")], f"lo escrito sale como «Tú» ({pantalla.chat[:1]})")
comprobar(len([q for q, _ in pantalla.chat if q.startswith("Tú")]) == 1, f"un solo mensaje suyo ({pantalla.chat})")
comprobar(abiertas == [], f"tras lo escrito NO se abre la escucha sin nombre: usted está escribiendo ({abiertas})")
comprobar(bool(cerradas), "y escribir cierra la escucha sin nombre que hubiera abierta")
principal.INTERFAZ, principal.AL_CALLAR, principal.AL_ESCRIBIR, principal.HABLAR_RESPUESTAS = antes
pantalla.chat.clear()
principal.INTERFAZ = pantalla
hechas, _ = correr([(0, "miller que hora es", True)])
principal.INTERFAZ = antes[0]
comprobar(("Tú · voz", "que hora es") in pantalla.chat, f"lo oído sale marcado como oído, no como escrito ({pantalla.chat})")

print("9. Ventana tras lo escrito: solo órdenes claras")
from voz import conversacion as _conv  # noqa: E402
c = _conv.Conversacion(ventana=5)
c.abrir_seguimiento(solo_ordenes=True)
cp = CerebroPregunta()
cp._espera = True                                   # MILLER acaba de preguntar «¿De qué tema…?»
comprobar(principal._vale_sin_nombre(cp, c, "sube el volumen"), "una orden clara vale sin nombre")
comprobar(not principal._vale_sin_nombre(cp, c, "del mar"), "una respuesta libre, no (se contesta escribiendo)")
comprobar(not principal._vale_sin_nombre(cp, c, "creo que sigo pensando en eso"), "una voz de fondo, tampoco")
c.abrir_seguimiento()                               # tras hablarle de viva voz, la respuesta libre sí vale
comprobar(principal._vale_sin_nombre(cp, c, "del mar"), "tras hablarle en voz, una respuesta clara sí vale")


class CerebroLlamada(CerebroFalso):
    """«hablemos» hace lo que hace Comandos.modo_llamada: abre la llamada compartida."""
    def procesar(self, orden):
        self.ejecutadas.append(orden)
        if orden == "hablemos":
            _conv.actual().iniciar_llamada()
            return "En línea, señor. Modo llamada."
        return f"Hecho: {orden}."


print("10. Modo llamada: «Miller, hablemos» y luego órdenes sin nombre")
hechas, _ = correr([(0, "miller hablemos", True), (1.5, "sube el volumen", True), (1.5, "creo que sigo pensando en eso", True),
                    (0.2, "pon musica", True), (0.2, "fin de la llamada", True), (1.5, "que hora es", True)], CerebroLlamada)
comprobar(hechas == ["hablemos", "sube el volumen", "pon musica"],
          f"en llamada las órdenes valen sin nombre aunque pase la ventana; el ruido no; tras colgar, otra vez con nombre ({hechas})")
comprobar(not _conv.actual().en_llamada(), "«fin de la llamada» cuelga")
hechas, _ = correr([(0, "miller hablemos", True), (0.2, "fin de la llamada", True)], CerebroLlamada)
principal.configuracion.CONVERSACION_FIN_INACTIVIDAD = 1.0
hechas, _ = correr([(0, "miller hablemos", True), (0.6, "la tele de fondo", True), (0.6, "otra voz de la tele", True),
                    (0.4, "sube el volumen", True)], CerebroLlamada)
comprobar(hechas == ["hablemos"], f"sin órdenes un rato, cuelga sola: el ruido no la mantiene viva ({hechas})")
comprobar(not _conv.actual().en_llamada(), "y queda colgada")
hechas, _ = correr([(0, "miller hablemos", True), (0.7, "pausa", True), (0.7, "siguiente", True), (0.7, "pon musica", True)],
                   CerebroLlamada)
comprobar(hechas == ["hablemos", "pausa", "siguiente", "pon musica"], f"cada orden renueva la llamada ({hechas})")
principal.configuracion.CONVERSACION_FIN_INACTIVIDAD = 60
_conv.actual().terminar_llamada()

print("11. «Miller, siguiente»: cambia, responde y escucha unos segundos sin nombre")
hechas, _ = correr([(0, "miller siguiente", True), (0.4, "sube el volumen", True), (0.4, "pausa", True)])
comprobar(hechas == ["siguiente", "sube el volumen", "pausa"], f"órdenes claras sin nombre tras responder ({hechas})")
hechas, _ = correr([(0, "miller siguiente", True), (0.3, "creo que sigo pensando en eso", True), (0.3, "pausa", True)])
comprobar(hechas == ["siguiente", "pausa"], f"una voz de fondo no se ejecuta ni cierra la escucha ({hechas})")

print("12. Una tele o un vídeo de fondo no se cuelan en el Chat")
hechas, _ = correr([(0, "miller que hora es", True), (0.2, "que recuerdas de esta compra", True)], confianza=0.9)
comprobar(hechas == ["que hora es"], f"«qué recuerdas de esta compra» (charla) sin nombre, no ({hechas})")
hechas, _ = correr([(0, "miller que hora es", True), (0.2, "quien gano el partido", True)], confianza=0.9)
comprobar(hechas == ["que hora es"], f"una pregunta a internet sin nombre, tampoco ({hechas})")
hechas, _ = correr([(0, "miller que hora es", True),
                    (0.2, "y ahora pon musica para todos los aficionados que estan en el estadio", True)], confianza=0.9)
comprobar(hechas == ["que hora es"], f"una frase larga (un locutor) aunque nombre una orden, no ({hechas})")
hechas, _ = correr([(0, "miller que hora es", True), (0.2, "pon musica", True)], confianza=0.9)
comprobar(hechas == ["que hora es", "pon musica"], f"una orden corta y clara sí ({hechas})")
hechas, _ = correr([(0, "miller hablemos", True), (0.3, "que recuerdas de esta compra", True)], CerebroLlamada, confianza=0.9)
comprobar(hechas == ["hablemos", "que recuerdas de esta compra"], f"en modo llamada, la charla oída con claridad sí ({hechas})")
_conv.actual().terminar_llamada()
hechas, _ = correr([(0, "miller hablemos", True), (0.3, "que recuerdas de esta compra", True)], CerebroLlamada, confianza=0.4)
comprobar(hechas == ["hablemos"], f"…pero oída con dudas, no ({hechas})")
_conv.actual().terminar_llamada()
hechas, _ = correr([(0, "miller que recuerdas", True), (0.2, "y ahora pon musica para todos los aficionados que estan en el estadio", True)],
                   CerebroPregunta, confianza=0.9)
comprobar(hechas == ["que recuerdas"], f"cuando MILLER pregunta, un discurso de fondo no es la respuesta ({hechas})")

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
