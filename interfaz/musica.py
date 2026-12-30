"""MILLER · Todo lo de música que se ve en la ventana: acciones, barra del reproductor, COLA y DESCARGAR MÚSICA.

Cada control ejecuta la misma orden que la voz, en un hilo aparte, y su respuesta se escribe en el Chat.
"""
import math
import os
import threading
import time
import tkinter as tk
from pathlib import Path

import configuracion
from interfaz import tema
from utilidades import explorador_archivos as ex
from interfaz.tema import BotonPildora, BotonRedondeado, Redondeado, ZonaDesplazable, boton, en_hilo
from utilidades import duracion as _duracion
from utilidades.cadencia import Cadencia

# ========================================================================================================================
# ACCIONES: REPRODUCIR, COLA Y PAPELERA
# ========================================================================================================================
# Acciones de la Biblioteca musical del explorador: reproducir y cola, y la papelera del supervisor.
#
# Usan los mismos métodos que la voz:
# - reproducir  -> reproductor.reproducir
# - cola        -> agregar_archivo_a_cola / eliminar_de_cola
# - papelera    -> comandos.enviar_a_papelera (el supervisor la lleva a la papelera, recuperable)
# Los textos se devuelven para que la ventana los escriba en la terminal. Las lecturas de cola y de canción
# actual no toman el candado del reproductor.

def _clave(ruta):
    return os.path.normcase(os.path.abspath(str(ruta)))


def _mover_en(estado, origen, destino):
    """Estado previsto al mover una canción de un puesto a otro (1 = la siguiente)."""
    cola = estado["cola"]
    if 1 <= origen <= len(cola) and 1 <= destino <= len(cola):
        cola.insert(destino - 1, cola.pop(origen - 1))
    return estado


def _quitar_en(estado, posicion):
    cola = estado["cola"]
    if 1 <= posicion <= len(cola):
        cola.pop(posicion - 1)
    return estado


def _reproducir_en(estado, posicion):
    cola = estado["cola"]
    if 1 <= posicion <= len(cola):
        ruta = cola.pop(posicion - 1)
        return dict(estado, actual=ruta, suena=True, pausada=False)
    return estado


def _siguiente_en(estado):
    """Como el reproductor: la cola va primero; si está vacía, la siguiente sale de la biblioteca (no se prevé)."""
    cola = estado["cola"]
    if cola:
        return dict(estado, cola=cola[1:], actual=cola[0], suena=True, pausada=False)
    return estado


def _alternar_en(estado, ruta):
    """Como texto_cola: si la canción está en la cola la quita; si no, la pone al final."""
    cola, clave = estado["cola"], _clave(ruta)
    indice = next((i for i, p in enumerate(cola) if _clave(p) == clave), None)
    if indice is None:
        cola.append(str(ruta))
    else:
        cola.pop(indice)
    return estado


class AccionesAudio:
    def __init__(self, comandos, informar=None, cambio=None, prever=None):
        self.comandos = comandos
        self.reproductor = getattr(comandos, "reproductor", None)
        self.cambio = cambio if callable(cambio) else (lambda: None)   # avisa a la ventana: la cola cambió
        self.informar = informar                 # recibe el texto de la respuesta (puede llamarse desde otro hilo)
        self.prever = prever if callable(prever) else (lambda: None)   # repinta ya lo que la orden va a cambiar
        self._cerrojo = threading.Lock()         # protege _pred y _pendientes (hilo de Tk y hilos de órdenes)
        self._pred = None                        # estado previsto mientras hay órdenes en curso
        self._pendientes = 0
        self._cadencia = Cadencia()              # anti-rebote: un clic repetido no se ejecuta en cadena

    # ------------------------------------------------------------ lectura de estado
    def cola(self):
        return list(getattr(self.reproductor, "cola", []) or [])

    def posicion_en_cola(self, ruta):
        """Puesto (1 = primero) de la canción en la cola, o None si no está."""
        destino = _clave(ruta)
        for i, p in enumerate(self.cola(), start=1):
            if _clave(p) == destino:
                return i
        return None

    def reproduciendo_ahora(self):
        """Ruta de la canción que suena de verdad, o None. cancion_actual no se borra al parar ni al terminar,
        así que además se mira si está sonando y no en pausa."""
        rep = self.reproductor
        actual = getattr(rep, "cancion_actual", None)
        if actual is None or not getattr(rep, "reproduciendo", False) or getattr(rep, "pausado", False):
            return None
        return actual

    def sonando(self, ruta):
        actual = self.reproduciendo_ahora()
        return actual is not None and _clave(actual) == _clave(ruta)

    def pausada(self, ruta):
        """True si es la canción actual y está en pausa."""
        rep = self.reproductor
        actual = getattr(rep, "cancion_actual", None)
        return bool(actual is not None and getattr(rep, "reproduciendo", False)
                    and getattr(rep, "pausado", False) and _clave(actual) == _clave(ruta))

    def estado_real(self):
        """Cola y reproducción tal como están ahora, en una sola lectura."""
        rep = self.reproductor
        actual = getattr(rep, "cancion_actual", None)
        activa = actual is not None and bool(getattr(rep, "reproduciendo", False))
        pausa = bool(getattr(rep, "pausado", False))
        return {"cola": [str(p) for p in self.cola()], "actual": str(actual) if actual is not None else None,
                "suena": activa and not pausa, "pausada": activa and pausa}

    def estado_visible(self):
        """Lo que la ventana debe mostrar: lo previsto mientras una orden está en curso, si no lo real."""
        with self._cerrojo:
            pred = self._pred
        return pred if pred is not None else self.estado_real()

    def foto_de(self, estado):
        """Índice de puestos y estados para pintar muchas tarjetas de golpe, sin recorrer la cola por cada una."""
        puestos = {}
        for i, p in enumerate(estado["cola"], start=1):
            puestos.setdefault(_clave(p), i)
        actual = estado["actual"]
        return {"puestos": puestos, "actual": _clave(actual) if actual else None,
                "suena": estado["suena"], "pausada": estado["pausada"],
                "nombre": Path(actual).name if actual and (estado["suena"] or estado["pausada"]) else ""}

    def instantanea(self):
        return self.foto_de(self.estado_visible())

    def info_de(self, ruta, foto=None):
        """Puesto en la cola, si suena y si está en pausa, para una tarjeta."""
        foto = foto if foto is not None else self.instantanea()
        clave = _clave(ruta)
        es_actual = foto["actual"] == clave
        return {"en_cola": foto["puestos"].get(clave), "sonando": foto["suena"] and es_actual,
                "pausada": foto["pausada"] and es_actual, "gusto": self.gusto_de(ruta)}

    # ------------------------------------------------------------ me gusta
    def gusto_de(self, ruta):
        """1 le gusta a usted, -1 no le gusta, 0 sin marcar. Lo mismo que se marca de voz."""
        leer = getattr(self.reproductor, "gusto_de", None)
        return leer(ruta) if callable(leer) else 0

    def marcar_gusto(self, ruta, valor):
        """El corazón de la tarjeta y el de la barra: la misma orden que «me gusta esta canción»."""
        self._en_hilo(lambda: self.comandos.marcar_gusto(valor, ruta=ruta))

    def firma(self):
        """Cambia cuando cambia lo que suena (canción, reproducir, pausa, parar) o la cola; sirve para repintar."""
        rep = self.reproductor
        actual = getattr(rep, "cancion_actual", None)
        return (str(actual) if actual else "", bool(getattr(rep, "reproduciendo", False)),
                bool(getattr(rep, "pausado", False)), tuple(str(p) for p in self.cola()), getattr(rep, "version_gustos", 0))

    # ------------------------------------------------------------ textos de cada acción (sin hilos)
    def texto_reproducir(self, ruta):
        nombre = Path(ruta).name
        if self.reproductor is None:
            return "Negativo. El reproductor no está disponible, señor."
        if self.reproductor.reproducir(nombre):
            return f"Afirmativo. Reproduciendo {nombre}, señor."
        return f"Negativo. No pude reproducir {nombre}, señor."

    def texto_cola(self, ruta):
        nombre = Path(ruta).name
        if self.reproductor is None:
            return "Negativo. El reproductor no está disponible, señor."
        pos = self.posicion_en_cola(ruta)
        if pos is None:
            if self.reproductor.agregar_archivo_a_cola(Path(ruta)):
                return f"Afirmativo. {nombre} en la cola, señor."
            return f"Negativo. No pude poner {nombre} en la cola, señor."
        if self.reproductor.eliminar_de_cola(pos):
            return f"Afirmativo. {nombre} quitada de la cola, señor."
        return f"Negativo. No pude quitar {nombre} de la cola, señor."

    # ------------------------------------------------ PAPELERA (interfaz/entorno.py)
    def _supervisor(self):
        return getattr(self.comandos, "supervisor", None)

    def apartados(self, base):
        """Todo lo borrado o apartado, con lo que sabe el supervisor. Sin él se ven al menos los archivos borrados."""
        supervisor = self._supervisor()
        if supervisor is not None:
            return supervisor.apartados()
        sin_supervisor = [{**e, "id": "x:" + e["ruta"].name, "categoria": "archivo", "unica": False, "dias": None, "copia": "",
                           "danado": False, "sola": True, "clase": "carpeta" if e["ruta"].is_dir() else "archivo"}
                          for e in ex.en_papelera(base)]
        return [{**e, "seccion": ex.seccion_de_papelera(e)} for e in sin_supervisor]

    def devolver(self, entrada, base):
        """A su sitio. Si de una canción solo queda el original en otro formato, vuelve convertida a MP3."""
        supervisor, nombre = self._supervisor(), Path(entrada["nombre"]).stem
        if entrada.get("unica"):
            return f"Afirmativo. Convierto {nombre} a MP3 y vuelve a la biblioteca." if supervisor.rescatar_unicas([entrada["id"]]) > 0 \
                else "Negativo. Hace falta FFmpeg para devolverla."
        if entrada["categoria"] == "archivo":
            return f"Afirmativo. {entrada['nombre']} está otra vez en {ex.devolver_de_papelera(base, entrada).parent.name}."
        return f"Afirmativo. {nombre} está otra vez en la biblioteca." if supervisor.restaurar_de_cuarentena(entrada["id"]) \
            else f"Negativo. No pude devolver {nombre}."

    def borrar_apartados(self, entradas, base):
        supervisor = self._supervisor()
        if supervisor is not None:
            return supervisor.eliminar_de_cuarentena(ids={e["id"] for e in entradas})
        return ex.borrar_de_papelera(base, [e["ruta"] for e in entradas if e["categoria"] == "archivo"])

    def cuidar_papelera(self):
        """Hay algo nuevo en la papelera: que el supervisor lo revise."""
        if self.comandos is not None and hasattr(self.comandos, "cuidar_papelera"):
            self.comandos.cuidar_papelera()

    def texto_papelera(self, ruta):
        if self.comandos is None:
            return "Negativo. Sin el supervisor de MILLER no puedo mover la canción a la papelera, señor."
        texto = self.comandos.enviar_a_papelera(Path(ruta))
        return texto

    # ------------------------------------------------------------ la cola (vista COLA de ENTORNO)
    def _nombre_en_cola(self, posicion):
        cola = self.cola()
        if 1 <= posicion <= len(cola):
            return cola[posicion - 1].name
        return None

    def texto_mover_cola(self, posicion, destino):
        if self.reproductor is None:
            return "Negativo. El reproductor no está disponible, señor."
        nombre = self._nombre_en_cola(posicion)
        if nombre is None:
            return "Negativo. Esa canción ya no está en la cola, señor."
        total = len(self.cola())
        if not 1 <= destino <= total:
            return ("Negativo. Ya está en el último puesto de la cola, señor." if destino > total
                    else "Negativo. Ya está en el primer puesto de la cola, señor.")
        if self.reproductor.mover_en_cola(posicion, destino):
            return f"Afirmativo. {nombre} pasa al puesto {destino} de la cola, señor."
        return f"Negativo. No pude mover {nombre} en la cola, señor."

    def texto_quitar_de_cola(self, posicion):
        if self.reproductor is None:
            return "Negativo. El reproductor no está disponible, señor."
        nombre = self._nombre_en_cola(posicion)
        if nombre is None:
            return "Negativo. Esa canción ya no está en la cola, señor."
        if self.reproductor.eliminar_de_cola(posicion):
            return f"Afirmativo. {nombre} quitada de la cola, señor."
        return f"Negativo. No pude quitar {nombre} de la cola, señor."

    def texto_reproducir_de_cola(self, posicion):
        if self.reproductor is None:
            return "Negativo. El reproductor no está disponible, señor."
        nombre = self._nombre_en_cola(posicion)
        if nombre is None:
            return "Negativo. Esa canción ya no está en la cola, señor."
        if not self.reproductor.reproducir(nombre):
            return f"Negativo. No pude reproducir {nombre}, señor."
        self.reproductor.eliminar_de_cola(posicion)      # ya suena: sale de su puesto
        return f"Afirmativo. Reproduciendo {nombre} ahora, señor."

    def texto_vaciar_cola(self):
        if self.reproductor is None:
            return "Negativo. El reproductor no está disponible, señor."
        if not self.cola():
            return "Negativo. La cola ya está vacía, señor."
        if self.reproductor.limpiar_cola():
            return "Afirmativo. Cola vaciada, señor."
        return "Negativo. No pude vaciar la cola, señor."

    def subir_cola(self, posicion):
        self._en_hilo(lambda: self.texto_mover_cola(posicion, posicion - 1),
                      previsto=lambda e: _mover_en(e, posicion, posicion - 1))

    def bajar_cola(self, posicion):
        self._en_hilo(lambda: self.texto_mover_cola(posicion, posicion + 1),
                      previsto=lambda e: _mover_en(e, posicion, posicion + 1))

    def quitar_de_cola(self, posicion):
        self._en_hilo(lambda: self.texto_quitar_de_cola(posicion),
                      previsto=lambda e: _quitar_en(e, posicion))

    def reproducir_de_cola(self, posicion):
        self._en_hilo(lambda: self.texto_reproducir_de_cola(posicion),
                      previsto=lambda e: _reproducir_en(e, posicion))

    def vaciar_cola(self):
        self._en_hilo(self.texto_vaciar_cola, previsto=lambda e: dict(e, cola=[]))

    # ------------------------------------------------------------ botones (no bloquean la ventana)
    def reproducir(self, ruta):
        """Reproducir desde una tarjeta (botón o doble clic). Suena una vez: las demás pulsaciones de la espera se ignoran."""
        if not self._cadencia.permitir("tarjeta", configuracion.CLIC_ESPERA_TARJETA_S):
            return
        self._en_hilo(lambda: self.texto_reproducir(ruta),
                      previsto=lambda e: dict(e, actual=str(ruta), suena=True, pausada=False))

    def controlar(self, clave):
        """Controles de la barra: pausa, siguiente, anterior y parar. Se llama desde la ventana (hilo de Tk), así que
        la vista se anticipa en el mismo clic; lo real llega al terminar la orden. La espera entre pulsaciones la pone la barra."""
        estado = self.estado_visible()
        if clave == "pausa":
            if estado["pausada"]:
                return self._en_hilo(lambda: self.comandos.ejecutar("CONTINUAR_AUDIO"),
                                     previsto=lambda e: dict(e, suena=True, pausada=False))
            if estado["suena"]:
                return self._en_hilo(lambda: self.comandos.ejecutar("PAUSAR_AUDIO"),
                                     previsto=lambda e: dict(e, suena=False, pausada=True))
            return self._en_hilo(lambda: self.comandos.ejecutar("REPRODUCIR_MUSICA"))
        if clave == "siguiente":
            return self._en_hilo(lambda: self.comandos.ejecutar("SIGUIENTE_AUDIO"), previsto=_siguiente_en)
        if clave == "anterior":
            return self._en_hilo(lambda: self.comandos.ejecutar("ANTERIOR_AUDIO"))
        if clave == "detener":
            return self._en_hilo(lambda: self.comandos.ejecutar("DETENER_AUDIO"),
                                 previsto=lambda e: dict(e, suena=False, pausada=False))

    def alternar_cola(self, ruta):
        """Pone o quita una canción de la cola. La misma canción no se alterna dos veces seguidas por error."""
        if not self._cadencia.permitir(("cola", _clave(ruta)), configuracion.CLIC_ESPERA_TARJETA_S):
            return
        self._en_hilo(lambda: self.texto_cola(ruta), previsto=lambda e: _alternar_en(e, ruta))

    def informar_texto(self, texto):
        if texto and self.informar is not None:
            self.informar(str(texto))

    def _anticipar(self, transformar):
        """Aplica ya a la vista lo que la orden va a hacer, sin esperar al disco, y avisa para repintar."""
        with self._cerrojo:
            base = self._pred if self._pred is not None else self.estado_real()
            self._pred = transformar(dict(base, cola=list(base["cola"])))
            self._pendientes += 1
        try:
            self.prever()
        except Exception:
            pass

    def _en_hilo(self, funcion, previsto=None):
        anticipado = previsto is not None
        if anticipado:
            self._anticipar(previsto)

        def trabajo():
            try:
                texto = funcion()
            except Exception as error:
                texto = f"Negativo. No pude completar la orden: {error}"
            self.informar_texto(texto)
            self._terminar(anticipado)
        en_hilo(trabajo)

    def _terminar(self, anticipado):
        """La orden acabó (en su hilo). Cuando no queda ninguna anticipada, la vista vuelve a lo real."""
        if anticipado:
            with self._cerrojo:
                self._pendientes = max(0, self._pendientes - 1)
                if self._pendientes == 0:
                    self._pred = None
        try:
            self.cambio()
        except Exception:
            pass


# ========================================================================================================================
# BARRA DEL REPRODUCTOR
# ========================================================================================================================
# Barra del reproductor de la ventana MILLER: canción, tiempo, progreso y los controles.
#
# Va empaquetada abajo, dentro del contenedor de páginas: se ve en todas las páginas de MILLER.
# Cada control ejecuta la misma orden que la voz (comandos.ejecutar), en un hilo aparte. Su respuesta se
# escribe en la terminal («MILLER: ...»), igual que una orden de voz; la barra no muestra texto propio.
# Los datos se leen sin tomar el candado del reproductor.

VERDE, VERDE_OSCURO, GRIS, FONDO = tema.VERDE, tema.VERDE_OSCURO, tema.GRIS, tema.FONDO

REFRESCO_MS = 250
ALTO = 97                       # la tarjeta del reproductor: título y tiempo, progreso (con sus llamas) y controles
LARGO_TITULO = 40
BOTONES = (
    ("anterior", "<<"), ("pausa", "Pausa"), ("siguiente", ">>"), ("detener", "Parar"),
    ("bajar", "Vol-"), ("subir", "Vol+"), ("aleatorio", "Aleat."), ("repetir", "Repetir"), ("silencio", "Mudo"),
)
# Botones que no se pueden repetir seguidos (el volumen sí: se sube y baja de a poco).
CONTROLES_CON_ESPERA = ("pausa", "siguiente", "anterior", "detener", "aleatorio", "repetir", "silencio")
INTENCION = {"anterior": "ANTERIOR_AUDIO", "siguiente": "SIGUIENTE_AUDIO", "detener": "DETENER_AUDIO",
             "aleatorio": "ALEATORIO_AUDIO", "repetir": "REPETIR_AUDIO"}


TRANSICION_MS = 560              # cambio de canción en la tarjeta: lo viejo se desvanece y lo nuevo entra (en este tiempo)
TRANSICION_PASO_MS = 30
TRANSICION_SALIDA = 0.42         # parte del tiempo en que se va la canción anterior (el resto, entra la nueva)
DESLIZ_PX = 10                   # el título se desliza estos píxeles al irse y al llegar
FUEGO_MS = 70                    # cada cuánto se mueven las llamas de la barra de progreso (solo mientras suena)
ALTO_PROGRESO = 20               # el lienzo del progreso: la barra (5 px, abajo) y encima el aire de las llamas
GROSOR_BARRA = 5
ALCANCE_LLAMAS = 260              # hasta dónde, desde la punta, hay llamas (más atrás solo brasas: menos dibujo)


def color_progreso(frac):
    """El color de la canción según por dónde va: empieza al rojo vivo, pasa por el ámbar y termina en verde."""
    frac = max(0.0, min(1.0, float(frac or 0.0)))
    if frac < 0.5:
        return tema.mezclar(tema.ROJO, tema.AMBAR, frac / 0.5)
    return tema.mezclar(tema.AMBAR, VERDE, (frac - 0.5) / 0.5)


def _suave(k):
    """0..1 → 0..1 con arranque y llegada suaves."""
    k = max(0.0, min(1.0, k))
    return k * k * (3 - 2 * k)


def _vaiven(t, i, a, b):
    """Un temblor suave y distinto para cada llama (dos senos que no coinciden nunca)."""
    return 0.5 + 0.3 * math.sin(t * a + i * 1.7) + 0.2 * math.sin(t * b + i * 2.9 + 1.3)


def pintar_fuego(lienzo, frac, fase=0.0, vivo=True, fondo=None):
    """La barra de progreso como una mecha encendida: la parte recorrida arde, del color de color_progreso(frac)
    (rojo al empezar, ámbar a la mitad y verde al acabar), más brasa al principio y más viva en la punta. Encima,
    llamas que tiemblan (más altas cerca de la punta) y chispas que saltan de la punta. vivo=False (en pausa): solo
    las brasas, sin llamas."""
    ancho, alto = max(1, lienzo.winfo_width()), max(1, lienzo.winfo_height())
    lienzo.delete("all")
    g = min(GROSOR_BARRA, alto)
    y0 = alto - g - 1
    r = g / 2
    tema.redondear(lienzo, 0, y0, ancho, y0 + g, r, fill=tema.BORDE_SUAVE)
    relleno = int(ancho * max(0.0, min(1.0, float(frac or 0.0))))
    if relleno <= 0:
        return
    color = color_progreso(frac)
    fondo = fondo or tema.TARJETA                             # el color de detrás (para fundir llamas y brasas)
    brasa = tema.mezclar(fondo, color, 0.45)                  # la cola, ya quemada
    if vivo:                                                  # resplandor de la punta, detrás de todo
        brillo = 0.7 + 0.3 * _vaiven(fase, 0, 11.0, 17.0)
        lienzo.create_oval(relleno - 26, y0 - 9 * brillo, relleno + 6, y0 + g + 3,
                           fill=tema.mezclar(fondo, color, 0.16 * brillo), outline="")
        tema.redondear(lienzo, 0, y0, ancho, y0 + g, r, fill=tema.BORDE_SUAVE)
    # Brasas: de la cola (oscura) a la punta (viva), en tramos.
    tramos = max(1, min(24, relleno // 6))
    paso = relleno / tramos
    for k in range(tramos):
        x1, x2 = k * paso, (k + 1) * paso
        tono = tema.mezclar(brasa, color, (k + 1) / tramos)
        if vivo:                                              # las brasas laten un poco
            tono = tema.mezclar(tono, "#ffffff", 0.10 * _vaiven(fase, k, 5.1, 8.3) * (k + 1) / tramos)
        lienzo.create_rectangle(max(x1, r) if k == 0 else x1, y0, min(x2 + 1, relleno), y0 + g, fill=tono, outline="")
    lienzo.create_oval(0, y0, g, y0 + g, fill=brasa, outline="")
    lienzo.create_oval(max(0, relleno - g), y0, relleno, y0 + g, fill=color, outline="")
    if not vivo:
        return
    caliente = tema.mezclar(color, "#ffffff", 0.5)
    # Llamas: lenguas que suben desde la barra y tiemblan; altas y claras en la punta, bajas hacia la cola.
    techo = y0 - 1
    x, i = relleno - 3.0, 0
    while x > max(2.0, relleno - ALCANCE_LLAMAS):           # lejos de la punta solo quedan las brasas
        distancia = relleno - x
        cerca = math.exp(-distancia / 55.0)                  # 1 en la punta; se apaga hacia la cola
        vaiven = _vaiven(fase, i, 9.7, 14.3)
        h = techo * (0.2 + 0.8 * cerca) * (0.55 + 0.45 * vaiven)
        if h >= 1.5:
            w = 1.8 + 2.4 * cerca
            ladeo = (1.0 + 2.0 * cerca) * math.sin(fase * 7.0 + i * 1.3)
            base = y0 + 1
            exterior = tema.mezclar(fondo, color, 0.5 + 0.5 * cerca)
            lienzo.create_polygon(x - w, base, x - w * 0.8, base - h * 0.45, x + ladeo, base - h,
                                  x + w * 0.8, base - h * 0.45, x + w, base, fill=exterior, outline="", smooth=True)
            if h > 4:                                         # el corazón de la llama, más caliente
                lienzo.create_polygon(x - w * 0.45, base, x + ladeo * 0.5, base - h * 0.6, x + w * 0.45, base,
                                      fill=tema.mezclar(exterior, caliente, 0.45 + 0.55 * cerca), outline="", smooth=True)
        x -= 4.0 + 5.0 * (1 - cerca) + 1.5 * math.sin(i * 2.1)   # juntas en la punta, más separadas atrás
        i += 1
    # Chispas: puntitos que saltan de la punta y se apagan al subir.
    for j in range(4):
        vida = (fase * 1.4 + j / 4.0) % 1.0
        cx = relleno - 2 - vida * 12 * (1 + j * 0.35) + 2.5 * math.sin(fase * 6 + j * 2)
        cy = y0 - 2 - vida * (y0 + 1)
        if cx > 1 and cy > 0:
            tono = tema.mezclar(caliente, fondo, vida * 0.9)
            lienzo.create_oval(cx - 1, cy - 1, cx + 1, cy + 1, fill=tono, outline="")


def texto_titulo(nombre, pausado=False):
    """Nombre de la canción recortado, con «En pausa ·» o una nota delante. Sin canción: Sin reproducción."""
    if not nombre:
        return "Sin reproducción"
    texto = nombre if len(nombre) <= LARGO_TITULO else nombre[:LARGO_TITULO - 3] + "..."
    return ("En pausa · " if pausado else "♪ ") + texto


class BarraReproductor:
    """Barra fija abajo, en una tarjeta de bordes redondeados (la misma distribución de siempre): título, corazón y
    tiempo; la barra de progreso; y la fila de controles, ahora botones redondeados (los encendidos —aleatorio,
    repetir— con fondo). Se refresca cada REFRESCO_MS."""

    def __init__(self, tk, padre, comandos, raiz, informar=None, acciones=None):
        self.tk, self.comandos, self.raiz = tk, comandos, raiz
        self._cadencia = Cadencia()                  # anti-rebote de los botones del panel
        self.acciones = acciones                  # AccionesAudio: pausa, siguiente, anterior y parar se ven al instante
        self.reproductor = getattr(comandos, "reproductor", None)
        self.informar = informar                  # recibe el texto de la respuesta (se llama desde otro hilo)
        texto = tema.familia("ui")                   # la letra de la interfaz (sin serifa, como la de Claude)
        FUENTE, FUENTE_BOTON = (texto, 10), (texto, 9, "bold")
        T = tema.TARJETA
        self.marco = tk.Frame(padre, bg=FONDO, height=ALTO, highlightthickness=0)
        self.marco.pack_propagate(False)
        self.marco.pack(side="bottom", fill="x")
        tarjeta = Redondeado(self.marco, tema.TEMA, fondo=T, borde=tema.BORDE_SUAVE, radio=14, grosor=1, pad=1)
        tarjeta.pack(fill="both", expand=True, padx=8, pady=(4, 6))
        caja = tk.Frame(tarjeta.interior, bg=T)
        caja.pack(fill="both", expand=True, padx=10, pady=(5, 7))
        fila = tk.Frame(caja, bg=T)
        fila.pack(side="top", fill="x")
        self.titulo = tk.Label(fila, text="Sin reproducción", font=FUENTE, bg=T, fg=tema.TEXTO, anchor="w")
        self.titulo.pack(side="left", fill="x", expand=True)
        self.tiempo = tk.Label(fila, text="", font=FUENTE, bg=T, fg=GRIS, anchor="e")
        self.tiempo.pack(side="right")
        self.corazon = tk.Label(fila, text="", font=(texto, 12), bg=T, fg=GRIS, cursor="hand2")
        self.corazon.pack(side="right", padx=(6, 6))
        self.corazon.bind("<Button-1>", lambda e: self._pulsar_corazon())
        # El progreso arde: la misma barra de siempre, con llamas encima (en el aire que antes era margen).
        self.progreso = tk.Canvas(caja, height=ALTO_PROGRESO, bg=T, highlightthickness=0)
        self.progreso.pack(side="top", fill="x", pady=(0, 0))
        self._fuego = {"frac": 0.0, "vivo": False, "fase": 0.0, "animando": False}
        self._cancion_vista, self._trans = None, None      # para la transición suave al cambiar de canción
        fila_botones = tk.Frame(caja, bg=T)
        fila_botones.pack(side="top", fill="x")
        self.botones = {}
        for clave, texto in BOTONES:
            control = BotonPildora(fila_botones, texto, lambda c=clave: self.pulsar(c), tema.TEMA, FUENTE_BOTON, fondo=T)
            control.pack(side="left", fill="x", expand=True, padx=2)
            self.botones[clave] = control
        self._ultimo = None
        self._tick()

    # ---------------------------------------------------------------- lectura del estado
    def _estado_reproductor(self):
        """Lo que se pinta ahora. Solo lectura: no toma el candado del reproductor."""
        r = self.reproductor
        if r is None:
            return {"titulo": "Reproductor no disponible", "tiempo": "", "frac": 0.0, "pausado": False,
                    "sonando": False, "aleatorio": False, "repetir": False, "mudo": False, "volumen": 0}
        actual = getattr(r, "cancion_actual", None)
        volumen = float(getattr(r, "volumen", 0.0) or 0.0)
        # cancion_actual sigue puesta al parar: "suena" mira si de verdad se reproduce.
        datos = {"pausado": bool(getattr(r, "pausado", False)),
                 "sonando": actual is not None and bool(getattr(r, "reproduciendo", False)),
                 "aleatorio": bool(getattr(r, "modo_aleatorio", False)),
                 "repetir": bool(getattr(r, "modo_repetir", False)),
                 "mudo": volumen <= 0.001, "volumen": round(volumen * 100),
                 "gusto": self.acciones.gusto_de(actual) if actual is not None and getattr(self, "acciones", None) is not None else None}
        datos["cancion"] = None if actual is None else str(actual)
        if actual is None:
            datos.update(titulo=texto_titulo(None), tiempo="", frac=0.0)
        else:
            pos, dur = r.posicion_segundos(), r.duracion_segundos()
            nombre = getattr(actual, "name", None) or Path(str(actual)).name   # ruta o texto: ambos sirven
            datos.update(titulo=texto_titulo(nombre, datos["pausado"]),
                         tiempo=f"{_duracion.formatear(pos)} / {_duracion.formatear(dur)}",
                         frac=_duracion.fraccion(pos, dur))
        return datos

    def _pulsar_corazon(self):
        actual = getattr(self.reproductor, "cancion_actual", None)
        if actual is not None and self.acciones is not None:
            self.acciones.marcar_gusto(actual, 0 if self.acciones.gusto_de(actual) > 0 else 1)

    def _tick(self):
        try:
            if self.marco.winfo_ismapped():
                self.refrescar()
                f = self._fuego
                if f["vivo"] and not f["animando"]:          # volvió a verse mientras suena: las llamas siguen
                    self._dibujar(f["frac"], True)
        except Exception:
            pass                                   # un fallo de pintado no debe parar el refresco
        try:
            self.raiz.after(REFRESCO_MS, self._tick)
        except Exception:
            pass                                   # la ventana se cerró: se deja de refrescar

    def refrescar(self):
        """Repinta los textos y los botones solo si el estado cambió. Si cambió la CANCIÓN, el cambio es suave: la
        anterior se desvanece y se desliza, la barra vuelve a cero, y la nueva entra (ver _paso_transicion)."""
        d = self._estado_reproductor()
        cancion = d.get("cancion")
        if self._trans is None and cancion and cancion != self._cancion_vista:
            self._empezar_transicion(d, solo_entrada=self._cancion_vista is None)
        self._cancion_vista = cancion
        if self._trans is not None:
            self._trans["d"] = d                       # la transición pinta lo último al terminar
            self._pintar_botones(d)
            return
        clave = (d["titulo"], d["tiempo"], d["volumen"], round(d["frac"], 3), d["pausado"], d["sonando"],
                 d["aleatorio"], d["repetir"], d["mudo"], d.get("gusto"), self.progreso.winfo_width())
        if clave == self._ultimo:
            return
        self._ultimo = clave
        gusto = d.get("gusto")                                      # sin canción no hay corazón
        self.corazon.configure(text="" if gusto is None else "♥" if gusto > 0 else "♡", fg=tema.ROJO if gusto and gusto > 0 else GRIS)
        self.titulo.configure(text=d["titulo"])
        self.tiempo.configure(text="  ·  ".join(p for p in (d["tiempo"], f"vol {d['volumen']} %") if p))
        self._pintar_botones(d)
        self._dibujar(d["frac"], vivo=d["sonando"] and not d["pausado"])

    def _pintar_botones(self, d):
        if not d["sonando"]:
            pausa = "Play"
        else:
            pausa = "Seguir" if d["pausado"] else "Pausa"
        self.botones["pausa"].cambiar(texto=pausa)
        self.botones["aleatorio"].cambiar(color=VERDE if d["aleatorio"] else GRIS, marcado=d["aleatorio"])
        self.botones["repetir"].cambiar(color=VERDE if d["repetir"] else GRIS, marcado=d["repetir"])
        self.botones["silencio"].cambiar(texto="Reactivar" if d["mudo"] else "Mudo", marcado=d["mudo"])

    # ---------------------------------------------------------------- transición al cambiar de canción
    def _empezar_transicion(self, d, solo_entrada=False):
        """La canción cambió: empieza el fundido. solo_entrada (no sonaba nada): la nueva solo entra."""
        ahora = time.monotonic()
        if solo_entrada:
            ahora -= TRANSICION_SALIDA * TRANSICION_MS / 1000.0
        self._trans = {"t0": ahora, "frac0": self._fuego["frac"], "d": d, "cambiada": solo_entrada}
        if solo_entrada:
            self._poner_textos(d)
        self._paso_transicion()

    def _poner_textos(self, d):
        gusto = d.get("gusto")
        self.corazon.configure(text="" if gusto is None else "♥" if gusto > 0 else "♡",
                               fg=tema.ROJO if gusto and gusto > 0 else GRIS)
        self.titulo.configure(text=d["titulo"])
        self.tiempo.configure(text="  ·  ".join(p for p in (d["tiempo"], f"vol {d['volumen']} %") if p))

    def _paso_transicion(self):
        tr = self._trans
        if tr is None:
            return
        try:
            T = tema.TARJETA
            t = (time.monotonic() - tr["t0"]) / (TRANSICION_MS / 1000.0)
            d = tr["d"]
            vivo = d["sonando"] and not d["pausado"]
            if t < TRANSICION_SALIDA:                       # se va la anterior: se apaga y se desliza a la derecha
                k = _suave(t / TRANSICION_SALIDA)
                texto, gris, desliz = tema.mezclar(tema.TEXTO, T, k), tema.mezclar(GRIS, T, k), int(DESLIZ_PX * k)
                frac = tr["frac0"] * (1 - k)
            else:                                           # entra la nueva: aparece y llega desde la izquierda
                if not tr["cambiada"]:
                    tr["cambiada"] = True
                    self._poner_textos(d)
                k = _suave((t - TRANSICION_SALIDA) / (1 - TRANSICION_SALIDA))
                texto, gris, desliz = tema.mezclar(T, tema.TEXTO, k), tema.mezclar(T, GRIS, k), int(DESLIZ_PX * (1 - k))
                frac = d["frac"] * k
            self.titulo.configure(fg=texto)
            self.tiempo.configure(fg=gris)
            self.titulo.pack_configure(padx=(desliz, 0))
            self._fuego["frac"] = frac
            pintar_fuego(self.progreso, frac, self._fuego["fase"], vivo)
            if t >= 1.0:
                self._terminar_transicion()
                return
            self.raiz.after(TRANSICION_PASO_MS, self._paso_transicion)
        except Exception:
            self._trans = None                          # la ventana se cerró: sin transición

    def _terminar_transicion(self):
        self._trans = None
        self.titulo.configure(fg=tema.TEXTO)
        self.tiempo.configure(fg=GRIS)
        self.titulo.pack_configure(padx=(0, 0))
        self._ultimo = None                             # repinta todo con el estado de ahora
        self.refrescar()

    def _dibujar(self, frac, vivo=False):
        """La barra de progreso. Si la canción suena (no en pausa), arde y se anima; si no, quedan las brasas."""
        f = self._fuego
        f["frac"], f["vivo"] = frac, bool(vivo)
        pintar_fuego(self.progreso, frac, f["fase"], vivo)
        if vivo and not f["animando"]:
            f["animando"] = True
            self.raiz.after(FUEGO_MS, self._animar_fuego)

    def _animar_fuego(self):
        """Mueve las llamas mientras suena. Se detiene sola en pausa, al parar o si la barra no se ve."""
        f = self._fuego
        try:
            if not f["vivo"] or not self.progreso.winfo_ismapped():
                f["animando"] = False
                return
            f["fase"] += FUEGO_MS / 1000.0
            pintar_fuego(self.progreso, f["frac"], f["fase"], True)
            self.raiz.after(FUEGO_MS, self._animar_fuego)
        except Exception:
            f["animando"] = False                  # la ventana se cerró

    # ---------------------------------------------------------------- controles
    def pulsar(self, clave):
        """Ejecuta el control sin bloquear la ventana. Desde la ventana (hilo de Tk) los controles de reproducción
        pasan por AccionesAudio, que los refleja al instante en las tarjetas y en la cola. Un botón pulsado
        muchas veces seguidas actúa una sola vez y luego espera CLIC_ESPERA_PANEL_S (el volumen no espera)."""
        if clave in CONTROLES_CON_ESPERA and not self._cadencia.permitir(("panel", clave), configuracion.CLIC_ESPERA_PANEL_S):
            return
        if self.acciones is not None and clave in ("pausa", "siguiente", "anterior", "detener"):
            self.acciones.controlar(clave)
            return
        en_hilo(self._accion, None, clave)

    def _accion(self, clave):
        try:
            respuesta = self._orden(clave)
        except Exception as error:
            respuesta = f"Negativo. No pude completar el control: {error}"
        if respuesta and self.informar is not None:
            self.informar(str(respuesta))

    def _orden(self, clave):
        """Ejecuta el control con la misma orden que usa la voz y devuelve la respuesta de MILLER."""
        r = self.reproductor
        if self.comandos is None or r is None:
            return "Negativo. El reproductor no está disponible, señor."
        if clave == "silencio":
            return self._silencio(r)
        if clave == "pausa":
            if getattr(r, "cancion_actual", None) is None:
                return self.comandos.ejecutar("REPRODUCIR_MUSICA")
            return self.comandos.ejecutar("CONTINUAR_AUDIO" if getattr(r, "pausado", False) else "PAUSAR_AUDIO")
        if clave in ("bajar", "subir"):
            return self.comandos.ejecutar("VOLUMEN_AUDIO", "bajar volumen" if clave == "bajar" else "subir volumen")
        intencion = INTENCION.get(clave)
        if intencion is None:
            return "Negativo. Control desconocido, señor."
        return self.comandos.ejecutar(intencion)

    def _silencio(self, r):
        if float(getattr(r, "volumen", 0.0) or 0.0) <= 0.001:
            return "Afirmativo. Sonido recuperado, señor." if r.restaurar_volumen() \
                else "Negativo. No pude recuperar el sonido, señor."
        return "Afirmativo. Silencio, señor." if r.silenciar() else "Negativo. No pude silenciar, señor."


# ========================================================================================================================
# VISTA COLA
# ========================================================================================================================
# MILLER · Vista COLA dentro de ENTORNO (biblioteca musical).
#
# Muestra las canciones de la cola en su orden. ▲ y ▼ cambian una canción de puesto, ▶ la pone a sonar ahora y
# ✕ la quita; VACIAR COLA borra toda la cola. Cada orden pasa por AccionesAudio, la misma que usa la voz, y su
# respuesta se escribe en la terminal.
#
# Las filas se crean una sola vez y se reutilizan: al cambiar la cola solo se reordenan, se renumeran o se quitan
# las que sobran. Así la vista se actualiza en línea sin rehacerse entera ni parpadear.

LARGO_NOMBRE = 56
SUBIR, BAJAR, REPRODUCIR, QUITAR = "subir", "bajar", "reproducir", "quitar"


def _nombre_corto(nombre):
    return nombre if len(nombre) <= LARGO_NOMBRE else nombre[: LARGO_NOMBRE - 1] + "…"


class VistaCola:
    def __init__(self, tk, padre, tema, fuente, acciones):
        self.tk, self.t, self.acciones = tk, tema, acciones
        self.fuente = fuente
        self.fuente_negrita = (fuente[0], fuente[1], "bold")
        F, V, G = tema["FONDO"], tema["VERDE"], tema["GRIS"]
        self.ambar = tema.get("AMBAR", V)
        self.marco = tk.Frame(padre, bg=F)
        cabecera = tk.Frame(self.marco, bg=F)
        cabecera.pack(side="top", fill="x", padx=4, pady=(2, 4))
        boton(cabecera, "VACIAR COLA", acciones.vaciar_cola, tema, self.fuente_negrita, solido=True).pack(side="right")
        self.titulo = tk.Label(cabecera, text="", font=self.fuente_negrita, bg=F, fg=V, anchor="w")
        self.titulo.pack(side="left", fill="x", expand=True, padx=(0, 6))
        zona = ZonaDesplazable(self.marco, tema)
        zona.marco.pack(side="top", fill="both", expand=True, padx=2)
        self.lienzo, self.interior = zona.lienzo, zona.interior
        self._vacia = tk.Label(self.interior, text="La cola está vacía. Ponga canciones desde la biblioteca musical.",
                               font=self.fuente, bg=F, fg=G, anchor="w", justify="left")
        self._filas = {}      # clave -> fila creada; se reutiliza mientras la canción siga en la cola
        self._orden = []      # claves en el orden actual de la cola

    def pintar(self, cola, sonando="", pausada=False):
        """cola: rutas en orden. sonando: nombre de la canción que suena. Actualiza en sitio, sin rehacer las filas."""
        rutas = [str(p) for p in cola]
        texto = f"COLA · {len(rutas)} canción(es)" if len(rutas) != 1 else "COLA · 1 canción"
        if sonando:
            texto += f"   ·   {'PAUSADA' if pausada else 'SONANDO'}: {_nombre_corto(sonando)}"
        self.titulo.configure(text=texto)
        if not rutas:
            for fila in self._filas.values():
                fila["marco"].destroy()
            self._filas, self._orden = {}, []
            self._vacia.pack(fill="x", padx=6, pady=8)
            return
        self._vacia.pack_forget()
        # Una misma canción puede estar dos veces: la clave lleva el número de repetición.
        claves, repetidas = [], {}
        for ruta in rutas:
            n = repetidas.get(ruta, 0)
            repetidas[ruta] = n + 1
            claves.append((ruta, n))
        vivas = set(claves)
        for clave in [c for c in self._filas if c not in vivas]:
            self._filas.pop(clave)["marco"].destroy()
        total = len(claves)
        for pos, clave in enumerate(claves, start=1):
            if clave not in self._filas:
                self._filas[clave] = self._crear_fila(clave)
            self._actualizar_fila(self._filas[clave], clave, pos, total, sonando, pausada)
        if claves != self._orden:                       # solo si cambió el orden o entró/salió alguna canción
            for clave in claves:
                marco = self._filas[clave]["marco"]
                marco.pack_forget()
                marco.pack(fill="x", padx=3, pady=2)
            self._orden = claves

    def _crear_fila(self, clave):
        tk, t = self.tk, self.t
        F, V, VO, G = t["FONDO"], t["VERDE"], t["VERDE_OSCURO"], t["GRIS"]
        marco = tk.Frame(self.interior, bg=F, highlightthickness=1, highlightbackground=VO)
        botones = tk.Frame(marco, bg=F)
        botones.pack(side="right", padx=3, pady=3)          # primero los botones: el nombre no los empuja
        fila = {"marco": marco, "botones": []}
        for texto, orden in (("▲", SUBIR), ("▼", BAJAR), ("▶", REPRODUCIR), ("✕", QUITAR)):
            control = boton(botones, texto, lambda o=orden, c=clave: self._ordenar(o, c), self.t, self.fuente_negrita, solido=True, width=2)
            control.pack(side="left", padx=1)
            fila["botones"].append((orden, control))
        fila["badge"] = tk.Label(marco, text="", font=self.fuente_negrita, bg=F, fg=self.ambar)
        fila["badge"].pack(side="right", padx=(0, 4))
        fila["numero"] = tk.Label(marco, text="", font=self.fuente_negrita, bg=F, fg=G, width=3)
        fila["numero"].pack(side="left")
        fila["nombre"] = tk.Label(marco, text=_nombre_corto(Path(clave[0]).name), font=self.fuente, bg=F, fg=V,
                                  anchor="w")
        fila["nombre"].pack(side="left", fill="x", expand=True, padx=(2, 4))
        return fila

    def _actualizar_fila(self, fila, clave, pos, total, sonando, pausada=False):
        V, VO = self.t["VERDE"], self.t["VERDE_OSCURO"]
        suena = bool(sonando) and Path(clave[0]).name == sonando
        for orden, control in fila["botones"]:
            apagado = (orden == SUBIR and pos == 1) or (orden == BAJAR and pos == total)
            control.configure(state="disabled" if apagado else "normal")
        fila["numero"].configure(text=f"{pos:>2}")
        fila["badge"].configure(text=("PAUSADA" if pausada else "SONANDO") if suena else "")
        fila["nombre"].configure(fg=self.ambar if suena else V)
        fila["marco"].configure(highlightbackground=self.ambar if suena else VO)

    def _ordenar(self, orden, clave):
        """La posición se calcula al pulsar, así que siempre es la actual aunque la cola haya cambiado."""
        if clave not in self._orden:
            return
        pos = self._orden.index(clave) + 1
        if orden == SUBIR:
            self.acciones.subir_cola(pos)
        elif orden == BAJAR:
            self.acciones.bajar_cola(pos)
        elif orden == REPRODUCIR:
            self.acciones.reproducir_de_cola(pos)
        else:
            self.acciones.quitar_de_cola(pos)


# ========================================================================================================================
# VISTA DESCARGAR MÚSICA
# ========================================================================================================================
# MILLER · Vista DESCARGAR MÚSICA: una canción por URL o por nombre, con tres espacios a la vez.
#
# Se dibuja dentro de ENTORNO, en la zona donde están las tarjetas de canciones (entorno.py la muestra al pulsar
# DESCARGAR MÚSICA). No abre ventanas propias. Lo que hace cada espacio lo lleva utilidades/gestor_descargas.py; esta
# vista solo lo muestra, unas veces por segundo, y solo se toca desde el hilo de la interfaz.
#
# Un fallo se queda en su espacio con dos botones: OK (deja el espacio limpio) y REINTENTAR (solo una vez por canción).

INTERVALO_MS = 300
ETIQUETAS = {"libre": "Libre", "terminada": "Terminada", "fallida": "Fallida", "cancelada": "Libre",
             "esperando_red": "Sin conexión · esperando"}
MARGEN_TEXTO, MARGEN_TITULO, MARGEN_MENSAJE = 40, 90, 170     # cuánto resta cada texto del ancho de la zona


class VistaDescarga:
    def __init__(self, padre, gestor, tema, fuente):
        self.gestor, self.t = gestor, tema
        self.c = {"fondo": tema["FONDO"], "campo": tema.get("CAMPO", tema["FONDO"]), "verde": tema["VERDE"],
                  "verde_oscuro": tema["VERDE_OSCURO"], "gris": tema["GRIS"], "rojo": tema["ROJO"], "ambar": tema["AMBAR"]}
        self.f, self.fn = fuente, (fuente[0], fuente[1], "bold")
        self.version, self._vivo = -1, True
        self._envolver = []                     # (etiqueta, margen): el texto se ajusta al ancho disponible
        self.zona = ZonaDesplazable(padre, tema, al_ancho=self._ajustar_ancho)
        self.marco, self.lienzo, self.interior = self.zona.marco, self.zona.lienzo, self.zona.interior
        self._construir()
        self._animando = False
        self._tick()

    def al_mostrar(self):
        """La vista se acaba de abrir: se mide el disco en segundo plano y el cursor queda en el campo."""
        self.gestor.preparar()
        self.version = -1
        self.entrada.focus_set()

    # ------------------------------------------------------------ construcción
    def _construir(self):
        c, F, M = self.c, self.c["fondo"], self.interior
        cabecera = tk.Frame(M, bg=F)
        cabecera.pack(side="top", fill="x", padx=14, pady=(4, 0))
        tk.Label(cabecera, text="Descargar música", font=(self.f[0], self.f[1] + 2, "bold"), bg=F, fg=tema.TEXTO,
                 anchor="w").pack(fill="x")
        self._etiqueta(cabecera, "URL o nombre de la canción. Tres a la vez; el resto espera.",
                       MARGEN_TEXTO, c["gris"], fill="x", pady=(2, 0))

        fila = tk.Frame(M, bg=F)
        fila.pack(side="top", fill="x", padx=14, pady=(6, 0))
        # El campo va dentro de un recuadro redondeado que se marca en verde mientras se escribe.
        self._campo = Redondeado(fila, self.t, fondo=c["campo"], borde=c["verde_oscuro"], radio=9, pad=3)
        self._campo.pack(side="left", fill="x", expand=True)
        self.entrada = tk.Entry(self._campo.interior, bg=c["campo"], fg=c["verde"], insertbackground=c["verde"], font=self.f,
                                relief="flat", bd=0, highlightthickness=0)
        self.entrada.pack(fill="x", expand=True, padx=8, pady=5)
        self.entrada.bind("<Return>", lambda e: self._enviar())
        self.entrada.bind("<FocusIn>", lambda e: self._campo.pintar_borde(c["verde"], grosor=1))
        self.entrada.bind("<FocusOut>", lambda e: self._campo.pintar_borde(c["verde_oscuro"], grosor=1))
        self.boton = self._boton(fila, "Descargar", self._enviar)
        self.boton.pack(side="left", padx=(6, 0))

        self.aviso = self._etiqueta(M, "", MARGEN_TEXTO, c["gris"], side="top", fill="x", padx=14, pady=(1, 1))

        self.espacios = [self._ranura(numero) for numero in range(1, len(self.gestor.espacios) + 1)]

        self.cola = self._etiqueta(M, "", MARGEN_TEXTO, c["gris"], side="top", fill="x", padx=14, pady=(2, 4))

    def _etiqueta(self, padre, texto, margen, color, **empaque):
        etiqueta = tk.Label(padre, text=texto, font=self.f, bg=self.c["fondo"], fg=color, anchor="w", justify="left")
        self._envolver.append((etiqueta, margen))
        etiqueta.pack(**empaque)
        return etiqueta

    def _boton(self, padre, texto, orden, fuente=None):
        return BotonRedondeado(padre, texto, orden, self.t, fuente or self.fn, solido=True)

    def _ranura(self, numero):
        c, F = self.c, self.c["fondo"]
        marco = Redondeado(self.interior, self.t, fondo=F, borde=c["verde_oscuro"], radio=12, pad=4)
        marco.pack(side="top", fill="x", padx=14, pady=3)
        cuerpo = marco.interior
        cabecera = tk.Frame(cuerpo, bg=F)
        cabecera.pack(fill="x", padx=8, pady=(5, 0))
        tk.Label(cabecera, text=f"Espacio {numero}", font=self.fn, bg=F, fg=c["verde"], anchor="w").pack(side="left")
        estado = tk.Label(cabecera, text="Libre", font=self.f, bg=F, fg=c["gris"], anchor="e")
        estado.pack(side="right")
        titulo = self._etiqueta(cuerpo, "", MARGEN_TITULO, c["verde"], fill="x", padx=8)
        barra = tk.Canvas(cuerpo, height=ALTO_PROGRESO, bg=F, highlightthickness=0, bd=0)
        barra.pack(fill="x", padx=8, pady=(2, 2))
        pie = tk.Frame(cuerpo, bg=F)
        pie.pack(fill="x", padx=8, pady=(0, 5))
        mensaje = self._etiqueta(pie, "", MARGEN_MENSAJE, c["gris"], side="left", fill="x", expand=True)
        cancelar = self._boton(pie, "CANCELAR", lambda n=numero: self._cancelar(n), fuente=self.f)
        # Terminada o fallida: OK, que deja el espacio limpio. Un fallo ofrece además REINTENTAR (una vez).
        acciones = tk.Frame(pie, bg=F)
        reintentar = self._boton(acciones, "REINTENTAR", lambda n=numero: self._reintentar(n))
        ok = self._boton(acciones, "OK", lambda n=numero: self._limpiar(n))
        ok.pack(side="right")
        return {"estado": estado, "titulo": titulo, "barra": barra, "mensaje": mensaje, "marco": marco,
                "frac": 0.0, "vivo": False, "fase": numero * 0.37,       # la barra de fuego (como la del reproductor)
                "cancelar": cancelar, "cancelar_visible": False,
                "acciones": acciones, "acciones_visible": False,
                "reintentar": reintentar, "reintentar_visible": False}

    # ------------------------------------------------------------ órdenes
    def _enviar(self):
        ok, mensaje = self.gestor.enviar(self.entrada.get())
        self._aviso(mensaje, ok)
        if ok:
            self.entrada.delete(0, "end")                 # la canción ya es nuestra: se vacía el campo
        self.entrada.focus_set()
        self.version = -1                                 # repintar ya, sin esperar al siguiente ciclo

    def _cancelar(self, numero):
        self._aviso(self.gestor.cancelar(numero), True)

    def _reintentar(self, numero):
        ok, mensaje = self.gestor.reintentar(numero)
        self._aviso(mensaje, ok)
        self.version = -1

    def _limpiar(self, numero):
        ok, mensaje = self.gestor.limpiar(numero)
        self._aviso(mensaje, ok)
        self.version = -1

    def _aviso(self, texto, ok):
        self.aviso.configure(text=texto, fg=self.c["verde"] if ok else self.c["rojo"])

    def _ajustar_ancho(self, ancho):
        for etiqueta, margen in self._envolver:
            etiqueta.configure(wraplength=max(160, ancho - margen))
        self.version = -1                                 # las barras se dibujan al ancho nuevo

    # ------------------------------------------------------------ repintado
    def _tick(self):
        if not self._vivo:
            return
        try:
            foto = self.gestor.estado() if self.marco.winfo_viewable() else {"version": self.version}   # oculta no gasta
            if foto["version"] != self.version:
                self.version = foto["version"]
                self._repintar(foto)
            self.marco.after(INTERVALO_MS, self._tick)
        except tk.TclError:                               # la zona se ha destruido (la aplicación se cierra)
            self._vivo = False

    def _repintar(self, foto):
        c = self.c
        for ranura, espacio in zip(self.espacios, foto["espacios"]):
            estado = espacio["estado"]
            fallida = estado == "fallida"
            if estado == "descargando":
                texto, color = f"Descargando · {espacio['porcentaje']:.0f} %", c["verde"]
            else:
                texto = ETIQUETAS.get(estado, estado)
                color = {"terminada": c["verde"], "fallida": c["rojo"], "esperando_red": c["ambar"]}.get(estado, c["gris"])
            ranura["estado"].configure(text=texto, fg=color)
            ranura["titulo"].configure(text=espacio["titulo"] or (espacio["consulta"] if estado != "libre" else ""))
            ranura["mensaje"].configure(text=espacio["mensaje"] if estado != "libre" else "",
                                        fg=c["rojo"] if fallida else c["gris"])
            # La misma barra de fuego que la canción que suena: arde mientras descarga (rojo → ámbar → verde) y,
            # terminada, queda entera en brasas verdes. Libre, solo la pista vacía.
            ranura["frac"] = (espacio["porcentaje"] / 100 if estado in ("descargando", "fallida", "esperando_red")
                              else float(estado == "terminada"))
            ranura["vivo"] = estado == "descargando"
            pintar_fuego(ranura["barra"], ranura["frac"], ranura["fase"], ranura["vivo"], fondo=c["fondo"])
            self._alternar(ranura, "cancelar", estado in ("descargando", "esperando_red"), side="right", padx=(6, 0))
            self._alternar(ranura, "acciones", fallida or estado == "terminada", side="right")
            self._alternar(ranura, "reintentar", fallida and espacio["puede_reintentar"], side="right", padx=(0, 6))
        if any(r["vivo"] for r in self.espacios) and not self._animando:
            self._animando = True
            self.marco.after(FUEGO_MS, self._animar_fuego)
        espera = foto["espera"]
        if espera:
            visibles = " · ".join(espera[:3]) + (" …" if len(espera) > 3 else "")
            self.cola.configure(text=f"En cola ({len(espera)}): {visibles}")
        else:
            self.cola.configure(text="")

    def _animar_fuego(self):
        """Mueve las llamas de los espacios que descargan. Se para sola si ninguno descarga o la vista no se ve."""
        try:
            vivas = [r for r in self.espacios if r["vivo"]]
            if not self._vivo or not vivas or not self.marco.winfo_viewable():
                self._animando = False
                return
            for r in vivas:
                r["fase"] += FUEGO_MS / 1000.0
                pintar_fuego(r["barra"], r["frac"], r["fase"], True, fondo=self.c["fondo"])
            self.marco.after(FUEGO_MS, self._animar_fuego)
        except tk.TclError:
            self._animando = False

    @staticmethod
    def _alternar(ranura, clave, visible, **empaque):
        """Muestra u oculta un control de la ranura sin volver a empaquetar lo que ya está en su sitio."""
        if visible and not ranura[clave + "_visible"]:
            ranura[clave].pack(**empaque)
        elif not visible and ranura[clave + "_visible"]:
            ranura[clave].pack_forget()
        ranura[clave + "_visible"] = visible
