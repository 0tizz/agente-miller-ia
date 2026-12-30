"""MILLER · Ventana y ESENCIA: el rostro (ojos, cejas y boca) sobre un fondo del color de su ánimo.

La esencia se ve cuando no hay ninguna página abierta. Si nadie toca la ventana durante INTERFAZ_INACTIVIDAD_S, la página se
cierra sola y la esencia vuelve. Mientras hay una página encima, el rostro no se dibuja. Al pie se lee lo que está pensando.
MIRADA: decide él. Si algo se mueve cerca puede seguirlo, echarle un vistazo o no hacerle caso (clase Atencion).
MÚSICA: mientras suena, una onda verde recorre el contorno y late con la canción (clase Contorno).
NUBE: su yo. Sale arriba, en el centro, solo si lo que suena le mueve algo: viva si le gusta, apagada si no va con él.
Aquí está la única ventana del programa. Las páginas las lleva interfaz/panel.py.
"""
import json
import math
import random
import threading
import time
import zlib
from collections import deque
from pathlib import Path

from interfaz import tema
from interfaz.tema import ANIMOS, en_hilo, mezclar, paleta_de
from utilidades.explorador_archivos import tamano_legible

# ========================================================================================================================
# ROSTRO Y FONDO
# ========================================================================================================================
# MILLER · El rostro de la esencia: ojos, cejas y boca que se mueven según lo que siente, y el fondo de su ánimo.
#
#   - EXPRESIONES: una cara por emoción (solo números). Añadir o retocar una emoción es tocar esa tabla.
#   - Rostro: lleva cada número hacia su meta poco a poco, así que una cara se funde en la siguiente sin saltos.
#     Parpadea, mira alrededor, mueve la boca al hablar y tiembla con el miedo.
#   - FondoAnimo: degradado de dos colores. Solo se recalcula mientras cambia de color; quieto no gasta nada.
#
# Dibuja con un Canvas de Tk, sin librerías añadidas. Solo se toca desde el hilo de la ventana.

# abrir: apertura del ojo · sup/inf: cuánto tapan los párpados · incl: inclinación (+ enfado, - pena) · pupila: tamaño
# ceja: altura · ceja_incl: inclinación (+ enfado) · asim: una ceja más alta que la otra
# boca: ancho · curva: + sonrisa, - pena · abre: apertura · ladeo: boca torcida · temblor: miedo
NEUTRA = {"abrir": 1.0, "sup": 0.08, "inf": 0.0, "incl": 0.0, "pupila": 1.0, "ceja": 0.0, "ceja_incl": 0.0,
          "asim": 0.0, "boca": 0.8, "curva": 0.25, "abre": 0.0, "ladeo": 0.0, "temblor": 0.0}
EXPRESIONES = {
    "calma": {},
    "alegria": {"abrir": 1.05, "sup": 0.0, "inf": 0.36, "pupila": 1.2, "ceja": 0.7, "boca": 1.25, "curva": 1.0,
                "abre": 0.95},
    "satisfaccion": {"abrir": 0.92, "sup": 0.16, "inf": 0.24, "pupila": 1.05, "ceja": 0.25, "boca": 1.05, "curva": 0.85},
    "orgullo": {"abrir": 0.95, "sup": 0.26, "inf": 0.16, "ceja": 0.6, "ceja_incl": 0.12, "boca": 1.0, "curva": 0.7,
                "ladeo": 0.45},
    "curiosidad": {"abrir": 1.18, "sup": 0.0, "pupila": 1.35, "ceja": 0.8, "asim": 0.75, "boca": 0.5, "curva": 0.3,
                   "abre": 0.22, "ladeo": 0.2},
    "aburrimiento": {"abrir": 0.85, "sup": 0.47, "pupila": 0.9, "ceja": -0.25, "boca": 0.75, "curva": -0.08,
                     "ladeo": 0.3},
    "preocupacion": {"abrir": 1.05, "sup": 0.06, "incl": -0.32, "pupila": 0.85, "ceja": 0.35, "ceja_incl": -0.6,
                     "boca": 0.7, "curva": -0.45},
    "frustracion": {"abrir": 0.9, "sup": 0.2, "inf": 0.12, "incl": 0.62, "pupila": 0.75, "ceja": -0.75,
                    "ceja_incl": 0.95, "boca": 0.95, "curva": -0.75, "abre": 0.12},
    "confusion": {"abrir": 1.0, "sup": 0.1, "incl": -0.1, "pupila": 0.95, "ceja": 0.3, "asim": 1.0, "ceja_incl": -0.15,
                  "boca": 0.65, "curva": -0.15, "ladeo": 0.85},
    "tristeza": {"abrir": 0.88, "sup": 0.26, "incl": -0.5, "pupila": 1.1, "ceja": 0.15, "ceja_incl": -0.85,
                 "boca": 0.75, "curva": -0.9},
    "durmiendo": {"abrir": 0.04, "sup": 0.0, "inf": 0.0, "incl": 0.0, "pupila": 0.8, "ceja": -0.35, "ceja_incl": -0.1,
                  "boca": 0.55, "curva": 0.05, "abre": 0.0, "ladeo": 0.22},
    "inactivo": {"abrir": 0.5, "sup": 0.4, "inf": 0.0, "pupila": 0.9, "ceja": -0.2, "ceja_incl": -0.05, "boca": 0.65,
                 "curva": -0.05, "ladeo": 0.2},
    "miedo": {"abrir": 1.28, "sup": 0.0, "incl": -0.12, "pupila": 0.42, "ceja": 0.95, "ceja_incl": -0.65, "boca": 0.8,
              "curva": -0.3, "abre": 0.75, "temblor": 1.0},
}
# Lo que el modo suma a la cara, encima de la emoción.
MODO = {"escuchando": {"abrir": 0.06, "ceja": 0.2}, "pensando": {"sup": 0.1, "ladeo": 0.35, "asim": 0.3, "boca": -0.15},
        "permiso": {"ceja": 0.4, "asim": 0.4}, "llamada": {"ceja": 0.15}, "hablando": {}, "espera": {}}
MIRADA_MODO = {"pensando": (0.55, -0.75), "escuchando": (0.0, 0.0), "hablando": (0.0, 0.0), "permiso": (0.0, -0.05)}


def expresion(estado, modo="espera"):
    """Los números de la cara para un estado emocional: más intensidad, más se aleja de la cara neutra."""
    emocion = (estado or {}).get("emocion", "calma")
    fuerza = min(1.0, 0.55 + 0.75 * float((estado or {}).get("intensidad", 0.3)))
    cara = dict(NEUTRA)
    for clave, valor in EXPRESIONES.get(emocion, {}).items():
        cara[clave] += (valor - cara[clave]) * fuerza
    for clave, valor in MODO.get(modo, {}).items():
        cara[clave] += valor
    return cara


class FondoAnimo:
    """Degradado radial (centro -> borde) del tamaño de la ventana, hecho una vez como mapa de índices.
    Cambiar de color es traducir ese mapa con una tabla de 256 colores: unos pocos milisegundos."""

    def __init__(self, tk, lienzo, ancho, alto, foco=(0.5, 0.46)):
        self.ancho, self.alto = int(ancho), int(alto)
        self._mapa = self._crear_mapa(foco)
        self._cabecera = b"P6 %d %d 255\n" % (self.ancho, self.alto)
        self.imagen = tk.PhotoImage(master=lienzo, width=self.ancho, height=self.alto)
        self.item = lienzo.create_image(0, 0, image=self.imagen, anchor="nw")
        self.colores = None

    def _crear_mapa(self, foco):
        """Índice 0-255 por píxel (0 = centro). Lleva un grano mínimo para que no se vean franjas."""
        fx, fy = self.ancho * foco[0], self.alto * foco[1]
        grano = [random.uniform(-3.5, 3.5) for _ in range(4099)]
        dx2 = [((x - fx) / (self.ancho * 0.62)) ** 2 for x in range(self.ancho)]
        mapa, n = bytearray(self.ancho * self.alto), 0
        for y in range(self.alto):
            dy2 = ((y - fy) / (self.alto * 0.72)) ** 2
            for d in dx2:
                r = d + dy2
                v = 255.0 * (r * (2.0 - r) if r < 1.0 else 1.0) ** 0.8 + grano[n % 4099]
                mapa[n] = 0 if v < 0 else 255 if v > 255 else int(v)
                n += 1
        return bytes(mapa)

    def pintar(self, centro, borde):
        if (centro, borde) == self.colores:
            return False
        self.colores = (centro, borde)
        datos = bytearray(3 * len(self._mapa))
        for canal, i in enumerate((1, 3, 5)):
            a, b = int(centro[i:i + 2], 16), int(borde[i:i + 2], 16)
            datos[canal::3] = self._mapa.translate(bytes(round(a + (b - a) * k / 255) for k in range(256)))
        self.imagen.configure(data=self._cabecera + bytes(datos), format="ppm")
        return True


def _png(ancho, alto, datos, paleta, transparencia):
    """PNG de 256 colores con su transparencia. Cambiar de color o de fuerza no obliga a recalcular la forma («datos»)."""
    trozo = lambda tipo, d: len(d).to_bytes(4, "big") + tipo + d + zlib.crc32(tipo + d).to_bytes(4, "big")
    return (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", ancho.to_bytes(4, "big") + alto.to_bytes(4, "big") + b"\x08\x03\0\0\0")
            + trozo(b"PLTE", paleta) + trozo(b"tRNS", transparencia) + trozo(b"IDAT", datos) + trozo(b"IEND", b""))


class Contorno:
    """La música en el borde de la ventana: cuatro tiras verdes que se apagan hacia dentro, con el filo en forma de onda. Corren
    alrededor de la ventana y crecen con cada golpe de la canción. Las imágenes se hacen una vez; luego solo se mueven."""
    FONDO = 74                             # hasta dónde entra la luz, en píxeles, con la música a tope
    ONDA = 240                             # largo de una onda
    VELOCIDAD = 46                         # píxeles por segundo
    FUERZA = 215

    def __init__(self, tk, lienzo, ancho, alto):
        self.lienzo, self.ancho, self.alto = lienzo, ancho, alto
        self.d = max(20, int(self.FONDO * min(ancho / 720, alto / 520)))
        self.fuerza, self._pintada, self.nivel, self._ultimo = 0.0, None, 0.0, None
        # La paleta va del verde hondo (casi transparente) al verde claro del filo de la ventana.
        self._paleta = b"".join(bytes(int(mezclar("#0a8f4a", "#7dffb4", (k / 255) ** 1.6)[i:i + 2], 16) for i in (1, 3, 5)) for k in range(256))
        self._tiras = []
        for lado, largo in (("arriba", ancho), ("derecha", alto), ("abajo", ancho), ("izquierda", alto)):
            datos, w, h = self._tira(lado, largo + self.ONDA)
            imagen = tk.PhotoImage(master=lienzo)
            self._tiras.append({"lado": lado, "datos": datos, "w": w, "h": h, "imagen": imagen,
                                "item": lienzo.create_image(0, 0, image=imagen, anchor="nw", state="hidden")})

    def _tira(self, lado, largo):
        """Una tira más larga que su lado (una onda de sobra): al desplazarla parece que la onda no se acaba."""
        d, onda = self.d, self.ONDA
        filo = []
        for x in range(onda):
            a = 2 * math.pi * x / onda
            filo.append(d * (0.60 + 0.20 * math.sin(a) + 0.11 * math.sin(2 * a + 1.1) + 0.07 * math.sin(3 * a + 2.3)))
        veces = largo // onda + 1
        filas = []                                                # filas[y][x] con y = distancia al borde
        for y in range(d):
            fila = bytes(int(255 * (1 - y / f) ** 1.7) if y < f else 0 for f in filo)
            filas.append((fila * veces)[:largo])
        if lado in ("arriba", "abajo"):
            filas = filas if lado == "arriba" else filas[::-1]
            return zlib.compress(b"".join(b"\0" + f for f in filas), 6), largo, d
        columnas = filas if lado == "izquierda" else filas[::-1]
        return zlib.compress(b"".join(b"\0" + bytes(col[k] for col in columnas) for k in range(largo)), 6), d, largo

    def avanzar(self, ahora, suena, golpe=None):
        """golpe: 0-1, lo que suena en este instante; None si no se sabe (late a su aire). True mientras se ve."""
        dt = min(0.3, ahora - self._ultimo) if self._ultimo is not None else 0.0
        self._ultimo = ahora
        self.fuerza += max(-dt / 1.0, min(dt / 1.2, (1.0 if suena else 0.0) - self.fuerza))
        if self.fuerza <= 0.01:
            if self._pintada is not None:
                self._pintada = None
                for t in self._tiras:
                    self.lienzo.itemconfigure(t["item"], state="hidden")
            return False
        paso = round(self.fuerza * 8) / 8 or 0.125
        if paso != self._pintada:
            transparencia = bytes(round(k * paso * self.FUERZA / 255) for k in range(256))
            for t in self._tiras:
                t["imagen"].configure(data=_png(t["w"], t["h"], t["datos"], self._paleta, transparencia), format="png")
                if self._pintada is None:
                    self.lienzo.itemconfigure(t["item"], state="normal")
            self._pintada = paso
        if golpe is None:
            golpe = 0.45 + 0.3 * math.sin(ahora * 3.1) * math.sin(ahora * 1.3)
        rapidez = 0.05 if golpe > self.nivel else 0.28            # sube de golpe y baja despacio, como un vúmetro
        self.nivel += (golpe - self.nivel) * (1 - math.exp(-dt / rapidez))
        escondido = round(self.d * 0.45 * (1 - self.nivel))       # con poca música, la tira queda casi fuera de la ventana
        corre = round(ahora * self.VELOCIDAD) % self.ONDA
        sitios = {"arriba": (corre - self.ONDA, -escondido), "derecha": (self.ancho - self.d + escondido, corre - self.ONDA),
                  "abajo": (-corre, self.alto - self.d + escondido), "izquierda": (-escondido, -corre)}
        for t in self._tiras:
            self.lienzo.coords(t["item"], *sitios[t["lado"]])
        return True


class Nube:
    """Su yo cuando algo le mueve: una mancha suave en la mitad de arriba, centrada, que apenas se mece. La forma se calcula una vez; cambiar de color o de fuerza
    solo cambia la paleta de la imagen (PNG de 256 niveles de transparencia), así que apenas cuesta."""
    FUERZA = 165                           # opacidad máxima (0-255)

    def __init__(self, tk, lienzo, ancho, alto, semilla=3):
        self.lienzo, self.ancho, self.alto = lienzo, ancho, alto
        self.w, self.h = int(ancho * 0.66), int(alto * 0.46)
        self._azar = random.Random(semilla)
        self._datos = zlib.compress(self._forma(), 6)
        self.imagen = tk.PhotoImage(master=lienzo)              # sin tamaño fijo: lo pone el PNG
        self.item = lienzo.create_image(0, 0, image=self.imagen, anchor="center", state="hidden")
        self.color, self.meta_color, self.fuerza, self._pintada, self._sitio, self._ultimo = None, None, 0.0, None, None, -1.0

    def _forma(self):
        """Varias bolas suaves juntas y un grano fino, con el borde siempre a cero."""
        a, w, h = self._azar, self.w, self.h
        bolas = []
        for _ in range(8):
            x, y = a.uniform(0.24, 0.76) * w, a.uniform(0.30, 0.70) * h
            rx, ry = a.uniform(0.12, 0.19) * w, a.uniform(0.15, 0.23) * h
            f = a.uniform(0.35, 0.65)
            bolas.append(([math.exp(-((i - x) / rx) ** 2) * f for i in range(w)], [math.exp(-((j - y) / ry) ** 2) for j in range(h)]))
        borde = lambda i, n: math.sin(math.pi / 2 * min(1.0, 2.9 * min(i, n - 1 - i) / n)) ** 2      # se apaga sin que se note el corte
        bx = [borde(i, w) for i in range(w)]
        grano, filas, n = [a.uniform(-0.018, 0.018) for _ in range(4099)], bytearray(), 0
        columnas = [col for col, _ in bolas]
        for j in range(h):
            filas.append(0)
            by = borde(j, h)
            pesos = [fila[j] for _, fila in bolas]
            for i, valores in enumerate(zip(*columnas)):
                v = 0.0
                for p, q in zip(pesos, valores):
                    v += p * q
                n += 1
                v = (1 - math.exp(-1.5 * v)) * by * bx[i]
                filas.append(max(0, min(255, int(255 * (v + (grano[n % 4099] if v > 0.03 else 0))))))
        return bytes(filas)

    def _imagen(self, color, fuerza):
        rgb = bytes(int(color[i:i + 2], 16) for i in (1, 3, 5))
        return _png(self.w, self.h, self._datos, rgb * 256, bytes(round(k * fuerza * self.FUERZA / 255) for k in range(256)))

    def avanzar(self, ahora, color, viveza=0.0):
        """color: el que debe tener, o None para irse. Aparece, cambia y se va en unos segundos. True si se ve."""
        dt = min(0.5, ahora - self._ultimo) if self._ultimo >= 0 else 0.0
        self._ultimo = ahora
        if color and self.fuerza <= 0.01:
            self.color = color
        cambia = color is not None and color != self.color          # otro color: primero se apaga un poco y vuelve con el nuevo
        meta = 0.0 if color is None or cambia else 1.0
        self.fuerza += max(-dt / 1.6, min(dt / 3.0, meta - self.fuerza))
        if cambia and self.fuerza <= 0.02:
            self.color = color
        if self.fuerza <= 0.01:
            if self._pintada is not None:
                self._pintada = None
                self.lienzo.itemconfigure(self.item, state="hidden")
            return False
        paso = (self.color, round(self.fuerza * 20) / 20)
        if paso != self._pintada:
            self.imagen.configure(data=self._imagen(*paso), format="png")
            if self._pintada is None:
                self.lienzo.itemconfigure(self.item, state="normal")
            self._pintada = paso
        t = ahora * (0.22 + 0.10 * viveza)
        sitio = (round(self.ancho * (0.5 + 0.06 * math.sin(t))), round(self.alto * (0.25 + 0.02 * math.sin(t * 0.73 + 0.9))))
        if sitio != self._sitio:
            self._sitio = sitio
            self.lienzo.coords(self.item, *sitio)
        return True


ME_GUSTA, NO_ME_VA = ("#ffcf5e", "#ff7fb0", "#7dffb0", "#7fd4ff"), ("#5d6678", "#6b5563", "#4b5a58")


def _distancia(a, b):
    return sum((int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) ** 2 for i in (1, 3, 5))


def color_del_yo(musica, fondo):
    """El de la nube, o None si no suena nada o le da igual: vivo si le gusta, apagado si no va con él. Siempre distinto del fondo."""
    gusto = float(musica.get("gusto", 0.0)) if musica else 0.0
    if abs(gusto) < 0.35:
        return None
    return max(ME_GUSTA if gusto > 0 else NO_ME_VA, key=lambda x: _distancia(x, fondo))


class Atencion:
    """Decide si mira lo que se mueve. No es un reflejo: depende de su curiosidad, de cómo está, de si algo le sorprende y de si ya
    se cansó de seguirlo. Devuelve hacia dónde mirar, o None para que mire donde quiera."""

    def __init__(self, azar=random):
        self.azar = azar
        self._hasta, self._modo, self._fijo, self.hartazgo, self._antes = -1.0, "libre", None, 0.0, None

    def ganas(self, estado, energia=0.6, sorpresa=0.0):
        """0-1: probabilidad de hacerle caso."""
        rasgo = float((estado.get("rasgos") or {}).get("curiosidad", 0.5))
        animo = {"curiosidad": 0.25, "alegria": 0.12, "aburrimiento": 0.10, "miedo": 0.25, "tristeza": -0.18, "frustracion": -0.15,
                 "inactivo": -0.30, "durmiendo": -1.0}.get(estado.get("emocion"), 0.0)
        return max(0.0, min(0.85, 0.12 + 0.35 * rasgo + animo + 0.15 * (energia - 0.5) + 0.3 * sorpresa - 0.5 * self.hartazgo))

    def mirar(self, ahora, punto, moviendo, estado, energia=0.6, sorpresa=0.0):
        """punto: dirección (-1..1) de lo que se mueve, o None si está lejos."""
        dt = max(0.0, ahora - self._antes) if self._antes is not None else 0.0
        self._antes = ahora
        self.hartazgo = max(0.0, self.hartazgo - dt / 45)
        if punto is None:
            return None
        if ahora < self._hasta:
            if self._modo == "sigue":
                self.hartazgo = min(1.0, self.hartazgo + dt / 9)
                return punto
            if self._modo == "vistazo":
                return self._fijo
            return None if sorpresa < 0.8 else self._decidir(ahora, punto, estado, energia, sorpresa)
        if not moviendo:
            self._modo = "libre"
            return None
        return self._decidir(ahora, punto, estado, energia, sorpresa)

    def _decidir(self, ahora, punto, estado, energia, sorpresa):
        if self.azar.random() >= self.ganas(estado, energia, sorpresa):
            self._modo, self._hasta = "ignora", ahora + self.azar.uniform(2.5, 8.0)
            return None
        if self.azar.random() < 0.45:                             # solo un vistazo a donde estaba
            self._modo, self._fijo, self._hasta = "vistazo", punto, ahora + self.azar.uniform(0.5, 1.4)
            self.hartazgo = min(1.0, self.hartazgo + 0.08)
        else:
            self._modo, self._hasta = "sigue", ahora + self.azar.uniform(1.0, 3.8)
        return punto


class Rostro:
    """Ojos, cejas y boca sobre un Canvas. avanzar() mueve la cara y dice si sigue en movimiento; dibujar() la pinta."""
    PUNTOS_OJO = 36
    PUNTOS_BOCA = 21
    TRANSICION = 2.6                       # s que tarda un color de ánimo en fundirse en el siguiente

    def __init__(self, lienzo, ancho, alto, azar=random):
        self.lienzo, self.azar = lienzo, azar
        self.ancho, self.alto = ancho, alto
        self.e = min(ancho / 720, alto / 520)                     # escala: todo está medido para 720 × 520
        self.cx, self.cy = ancho / 2, alto * 0.43
        self.actual = dict(NEUTRA)
        self.mirada, self.meta_mirada = [0.0, 0.0], (0.0, 0.0)
        self.colores = paleta_de(None)
        self._desde, self._hasta, self._t_color = self.colores, self.colores, 1.0
        self._parpadeo, self._proximo_parpadeo, self._proxima_mirada = None, 2.0, 1.0
        self._cerrado, self._voz, self._t = 0.0, 0.0, 0.0
        self.baile, self._baile, self._gesto = 0.0, 0.0, None      # cuánto se mueve con la música; gesto: (nombre, desde)
        self._pintado = {}
        # Halo (tres capas) y forma. El halo suaviza el borde y da la luz.
        poligono = lambda **k: lienzo.create_polygon(0, 0, 0, 0, 0, 0, joinstyle="round", **k)
        self._ojos = []
        for _ in (0, 1):
            self._ojos.append({"halo": [poligono(width=w * self.e) for w in (26, 14, 5)], "forma": poligono(width=1),
                               "pupila": poligono(width=1), "brillo": lienzo.create_oval(0, 0, 0, 0, outline="")})
        linea = lambda ancho_: lienzo.create_line(0, 0, 1, 1, width=ancho_ * self.e, capstyle="round", smooth=True)
        self._cejas = [[linea(w) for w in (20, 13, 9)] for _ in (0, 1)]
        self._boca = [poligono(width=w * self.e) for w in (24, 14, 8)]

    # ------------------------------------------------------------ movimiento
    def avanzar(self, dt, estado, modo="espera", puntero=None):
        """dt en segundos. puntero: dirección (-1..1, -1..1) hacia donde mirar, o None. Devuelve True si se mueve."""
        dt = max(0.0, min(0.25, dt))
        self._t += dt
        metas = expresion(estado, modo)
        gesto = self._gesto_activo()
        if gesto:
            metas["curva"], metas["inf"] = max(metas["curva"], 0.9), metas["inf"] + 0.12
        self._baile += (self.baile - self._baile) * (1 - math.exp(-dt / 1.2))
        if self._baile > 0.02:
            metas["ladeo"] += 0.35 * self._baile * math.sin(self._t * 2.6)
        paso, movido = 1 - math.exp(-dt / 0.22), 0.0
        for clave, meta in metas.items():
            falta = meta - self.actual[clave]
            self.actual[clave] += falta * paso
            movido = max(movido, abs(falta))
        self._mirar(dt, modo, puntero)
        falta = max(abs(self.meta_mirada[i] - self.mirada[i]) for i in (0, 1))
        rapidez = 1 - math.exp(-dt / 0.07)                        # los ojos saltan rápido, como los de verdad
        for i in (0, 1):
            self.mirada[i] += (self.meta_mirada[i] - self.mirada[i]) * rapidez
        self._parpadear(estado)
        hablando = modo == "hablando"
        voz = (0.32 + 0.3 * math.sin(self._t * 17) + 0.22 * math.sin(self._t * 27.3 + 1)) if hablando else 0.0
        self._voz += (max(0.0, voz) - self._voz) * (1 - math.exp(-dt / 0.05))
        self._mover_color(dt, estado)
        return (movido > 0.01 or falta > 0.02 or self._parpadeo is not None or hablando or self._voz > 0.02
                or self._t_color < 1.0 or self.actual["temblor"] > 0.1 or self._baile > 0.05 or gesto is not None)

    DURA_GESTO = {"guino": 1.6, "sonrisa": 2.6}

    def gesto(self, nombre):
        """Una sola vez: «guino» (al bromear) o «sonrisa»."""
        if nombre in self.DURA_GESTO:
            self._gesto = (nombre, self._t)

    def _gesto_activo(self):
        if self._gesto and self._t - self._gesto[1] >= self.DURA_GESTO[self._gesto[0]]:
            self._gesto = None
        return self._gesto[0] if self._gesto else None

    def _cierre(self, lado):
        """Cuánto tiene cerrado ese ojo: el parpadeo, o el guiño (solo el derecho)."""
        if lado > 0 and self._gesto and self._gesto[0] == "guino":
            f = (self._t - self._gesto[1] - 0.25) / 0.55
            if 0 < f < 1:
                return max(self._cerrado, min(1.0, 2.2 * math.sin(math.pi * f)))
        return self._cerrado

    def _mirar(self, dt, modo, puntero):
        fija = MIRADA_MODO.get(modo)
        if puntero is not None and modo != "pensando":
            self.meta_mirada = puntero
        elif fija is not None:
            self.meta_mirada = fija
        elif self._t >= self._proxima_mirada:
            self._proxima_mirada = self._t + self.azar.uniform(1.4, 4.0)
            self.meta_mirada = ((0.0, 0.0) if self.azar.random() < 0.45
                                else (self.azar.uniform(-0.8, 0.8), self.azar.uniform(-0.5, 0.5)))

    def mirar_a(self, x, y, segundos=2.0):
        """Mira hacia un punto (-1..1) durante un rato, si no está haciendo otra cosa."""
        self.meta_mirada, self._proxima_mirada = (x, y), self._t + segundos

    def _parpadear(self, estado):
        if self._parpadeo is None and self._t >= self._proximo_parpadeo:
            self._parpadeo = self._t
        self._cerrado = 0.0
        if self._parpadeo is not None:
            f = (self._t - self._parpadeo) / 0.2
            if f >= 1:
                self._parpadeo = None
                nervioso = float((estado or {}).get("activacion", 0.2))
                doble = self.azar.random() < 0.15
                self._proximo_parpadeo = self._t + (0.12 if doble else self.azar.uniform(2.6, 6.5) * (1.2 - 0.5 * nervioso))
            else:
                self._cerrado = math.sin(math.pi * f)

    def _mover_color(self, dt, estado):
        meta = paleta_de(estado)
        if meta != self._hasta:                                   # ánimo nuevo: parte del color que se ve ahora
            self._desde, self._hasta, self._t_color = self.colores, meta, 0.0
        if self._t_color < 1.0:
            self._t_color = min(1.0, self._t_color + dt / self.TRANSICION)
            t = self._t_color
            t = t * t * (3 - 2 * t)
            self.colores = tuple(mezclar(a, b, round(t, 3)) for a, b in zip(self._desde, self._hasta))

    # ------------------------------------------------------------ dibujo
    def _pintar(self, item, **campos):
        """Solo habla con Tk si algo cambió."""
        if self._pintado.get(item) != campos:
            self._pintado[item] = campos
            self.lienzo.itemconfigure(item, **campos)

    def puntos_ojo(self, lado, cx, cy):
        """Contorno del ojo ya recortado por los párpados, y el de la pupila. lado: -1 izquierdo, 1 derecho."""
        a, e = self.actual, self.e
        w = 60 * e * (1 + 0.04 * (a["abrir"] - 1))
        asim = 1 - 0.12 * max(0.0, a["asim"]) * (1 if lado < 0 else 0)
        h = max(3.0 * e, 68 * e * a["abrir"] * asim * (1 - 0.96 * self._cierre(lado)))

        def recortar(x, y):
            arriba = -h + 2 * h * a["sup"] - lado * a["incl"] * x * (h / w)
            abajo = h - 2 * h * a["inf"] * (1 - 0.45 * (x / w) ** 2)
            if arriba > abajo:
                return (arriba + abajo) / 2
            return max(arriba, min(abajo, y))

        ojo, pupila = [], []
        for k in range(self.PUNTOS_OJO):
            t = 2 * math.pi * k / self.PUNTOS_OJO
            c, s = math.cos(t), math.sin(t)
            x = w * math.copysign(abs(c) ** 0.72, c)              # cuadrado muy redondeado
            y = recortar(x, h * math.copysign(abs(s) ** 0.72, s))
            ojo += (cx + x, cy + y)
        r = 27 * e * a["pupila"]
        px = self.mirada[0] * max(0.0, w - r - 8 * e)
        py = self.mirada[1] * max(0.0, h - r - 4 * e) * 0.8 + 2 * h * (a["sup"] - a["inf"]) * 0.3
        for k in range(24):
            t = 2 * math.pi * k / 24
            x, y = px + r * math.cos(t), py + r * math.sin(t)
            margen = 2 * e
            pupila += (cx + x, cy + max(recortar(x, -h) + margen, min(recortar(x, h) - margen, y)))
        bx, by, br = px - r * 0.34, py - r * 0.36, r * 0.24
        visible = recortar(bx, by - br) == by - br and recortar(bx, by + br) == by + br
        return ojo, pupila, (cx + bx, cy + by, br if visible else 0)

    def puntos_boca(self, cx, cy):
        a, e = self.actual, self.e
        w = 74 * e * a["boca"] * (1 - 0.14 * self._voz)
        abre = min(1.0, a["abre"] + 0.75 * self._voz)
        arriba, abajo = [], []
        for k in range(self.PUNTOS_BOCA):
            u = 2 * k / (self.PUNTOS_BOCA - 1) - 1
            arco = 1 - u * u
            y = a["curva"] * 34 * e * (arco - 0.5) + a["ladeo"] * -13 * e * u
            if a["temblor"] > 0.02:
                y += a["temblor"] * 3.4 * e * math.sin(u * 8 + self._t * 19) * (1 - abs(u) ** 4)
            grosor = 34 * e * abre * arco ** 0.6
            reparto = 0.5 - 0.32 * max(0.0, min(1.0, a["curva"]))  # al sonreír, el labio de arriba queda más recto
            arriba.append((cx + w * u, cy + y - grosor * reparto * 0.9))
            abajo.append((cx + w * u, cy + y + grosor * (1 - reparto)))
        return [v for p in arriba + abajo[::-1] for v in p]

    def dibujar(self):
        a, e, lienzo = self.actual, self.e, self.lienzo
        centro, borde, luz = self.colores
        respira = math.sin(self._t * 1.5) * 3.0 * e
        nervio = a["temblor"] * 2.0 * e
        cx = self.cx + self.mirada[0] * 9 * e + math.sin(self._t * 41) * nervio + math.sin(self._t * 2.6) * 11 * e * self._baile
        cy = self.cy + respira + self.mirada[1] * 6 * e + math.cos(self._t * 37) * nervio - abs(math.sin(self._t * 5.2)) * 6 * e * self._baile
        halos = tuple(mezclar(centro, luz, f) for f in (0.10, 0.24, 0.62))
        oscuro = mezclar(borde, "#000000", 0.35)
        for ojo, cejas, lado in zip(self._ojos, self._cejas, (-1, 1)):
            ox = cx + lado * 112 * e
            contorno, pupila, (bx, by, br) = self.puntos_ojo(lado, ox, cy)
            for item, color in zip((*ojo["halo"], ojo["forma"]), (*halos, luz)):
                lienzo.coords(item, *contorno)
                self._pintar(item, fill=color, outline=color)
            lienzo.coords(ojo["pupila"], *pupila)
            self._pintar(ojo["pupila"], fill=oscuro, outline=mezclar(oscuro, luz, 0.45))
            lienzo.coords(ojo["brillo"], bx - br, by - br, bx + br, by + br)
            self._pintar(ojo["brillo"], fill="#ffffff", state="normal" if br and self._cierre(lado) < 0.4 else "hidden")
            alto_ceja = a["ceja"] * 20 * e + (a["asim"] * 17 * e if lado > 0 else 0)
            by_ = cy - 68 * e * a["abrir"] - 27 * e - alto_ceja + self._cierre(lado) * 7 * e
            giro = a["ceja_incl"] * 21 * e
            linea = (ox + lado * 46 * e, by_ - giro + 7 * e, ox, by_ - 5 * e, ox - lado * 46 * e, by_ + giro + 4 * e)
            for item, color in zip(cejas, (halos[0], halos[2], luz)):
                lienzo.coords(item, *linea)
                self._pintar(item, fill=color)
        boca = self.puntos_boca(cx + self.mirada[0] * 4 * e, cy + 134 * e)
        for item, color in zip(self._boca, (halos[0], halos[1], luz)):
            lienzo.coords(item, *boca)
            self._pintar(item, fill=oscuro if color == luz else color, outline=color)


class RostroMini:
    """La misma cara en pequeño para la barra de páginas y el perfil. Se pinta solo cuando cambia."""

    def __init__(self, tk, padre, lado, fondo):
        self.lado = lado
        self.lienzo = tk.Canvas(padre, width=lado, height=lado, bg=fondo, highlightthickness=0, bd=0)
        self._visto = None

    def pintar(self, estado, colores, cerrado=False):
        emocion = (estado or {}).get("emocion", "calma")
        clave = (emocion, colores, cerrado)
        if clave == self._visto:
            return
        self._visto = clave
        c, n = self.lienzo, self.lado
        centro, _, luz = colores
        cara = {**NEUTRA, **EXPRESIONES.get(emocion, {})}
        c.delete("all")
        c.create_oval(1, 1, n - 2, n - 2, fill=centro, outline=mezclar(centro, luz, 0.5))
        alto = 0.02 if cerrado else 0.13 * cara["abrir"] * (1 - cara["sup"])
        for lado in (-1, 1):
            x, y = n * (0.5 + 0.17 * lado), n * 0.42
            giro = cara["ceja_incl"] * 0.09 * n
            c.create_polygon(x - n * .08, y - n * alto + (giro if lado > 0 else 0), x + n * .08,
                             y - n * alto + (giro if lado < 0 else 0), x + n * .08, y + n * alto, x - n * .08,
                             y + n * alto, fill=luz, outline="")
        k = cara["curva"] * 0.11 * n
        c.create_line(n * .32, n * .69 - k * .5, n * .5, n * .69 + k, n * .68, n * .69 - k * .5, fill=luz, smooth=True,
                      width=max(1.5, n * 0.06), capstyle="round")


assert set(EXPRESIONES) == set(ANIMOS), "cada ánimo necesita su cara y su color"


# ========================================================================================================================
# VENTANA
# ========================================================================================================================

POSITIVAS = {"alegria", "satisfaccion", "orgullo", "curiosidad"}
NEGATIVAS = {"preocupacion", "frustracion", "confusion", "tristeza", "miedo"}
MODOS = {"espera": "En espera", "escuchando": "Escuchando", "pensando": "Pensando",
         "hablando": "Hablando", "permiso": "Pide permiso", "llamada": "En llamada"}
OMITIR_TAMANO = {"__pycache__", "build", "dist", ".git", "graphify-out"}   # copias de compilación y cachés


CARPETAS_CODIGO = ("cerebro", "audio", "interfaz", "utilidades", "voz", "test")


def medir_programa(ruta):
    """Suma solo el código de MILLER. No recorre audios, modelos ni datos (miles de archivos que
    ralentizaban la ventana mientras dibujaba)."""
    import os
    total = 0
    base = str(ruta)
    for carpeta in CARPETAS_CODIGO:
        for raiz, subcarpetas, archivos in os.walk(os.path.join(base, carpeta)):
            subcarpetas[:] = [d for d in subcarpetas if d not in OMITIR_TAMANO]
            for nombre in archivos:
                try:
                    total += os.path.getsize(os.path.join(raiz, nombre))
                except OSError:
                    pass
    for nombre in os.listdir(base):
        if nombre.endswith(".py"):
            try:
                total += os.path.getsize(os.path.join(base, nombre))
            except OSError:
                pass
    return total




class CuerpoAprendiz:
    """El núcleo decide a dónde moverse y aprende de la experiencia (Q-learning en una rejilla 6×4).
    Premios: explorar sitios poco visitados, subir si está feliz, bajar si está triste, el centro en calma.
    Castigos: chocar con los bordes o ir y volver sin sentido. Lo aprendido se guarda en datos/movimiento.json."""
    COLS, FILAS = 6, 4
    ACCIONES = [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
    ALFA, GAMMA = 0.2, 0.8

    def __init__(self, ruta=None):
        self.ruta = Path(ruta) if ruta else None
        self.q, self.visitas, self.pasos, self.choques = {}, {}, 0, 0
        self.celda, self.ultima_accion = (self.COLS // 2, self.FILAS // 2), 0
        self._cargar()

    def _cargar(self):
        datos = None
        if self.ruta:
            try:
                from utilidades import seguridad
                datos = seguridad.leer_json(self.ruta, None)
            except Exception:
                try:
                    datos = json.loads(self.ruta.read_text(encoding="utf-8")) if self.ruta.is_file() else None
                except Exception:
                    datos = None
        if isinstance(datos, dict):
            self.q = {k: v for k, v in (datos.get("q") or {}).items() if isinstance(v, list) and len(v) == len(self.ACCIONES)}
            self.visitas = {k: int(v) for k, v in (datos.get("visitas") or {}).items()}
            self.pasos = int(datos.get("pasos", 0))
            self.choques = int(datos.get("choques", 0))

    def guardar(self):
        if not self.ruta:
            return
        datos = {"version": 1, "pasos": self.pasos, "choques": self.choques, "q": self.q, "visitas": self.visitas}
        try:
            from utilidades import seguridad
            seguridad.escribir_json(self.ruta, datos, indent=None)
        except Exception:
            try:
                self.ruta.write_text(json.dumps(datos), encoding="utf-8")
            except Exception:
                pass

    @property
    def exploracion(self):
        return max(0.05, 0.5 * math.exp(-self.pasos / 1500))     # explora mucho al principio, luego domina

    def _clave(self, celda, animo):
        return f"{celda[0]},{celda[1]},{animo}"

    def decidir(self, animo, curiosidad=0.2):
        """Elige la siguiente celda y aprende de la recompensa. Devuelve la celda objetivo."""
        estado = self._clave(self.celda, animo)
        valores = self.q.setdefault(estado, [0.0] * len(self.ACCIONES))
        accion = (random.randrange(len(self.ACCIONES)) if random.random() < self.exploracion
                  else max(range(len(valores)), key=lambda i: valores[i] + random.uniform(0, 1e-6)))
        dx, dy = self.ACCIONES[accion]
        destino = (self.celda[0] + dx, self.celda[1] + dy)
        recompensa = 0.0
        if not (0 <= destino[0] < self.COLS and 0 <= destino[1] < self.FILAS):
            recompensa -= 1.0                                     # chocó con el borde
            self.choques += 1
            destino = self.celda
        clave_celda = f"{destino[0]},{destino[1]}"
        visitas = self.visitas.get(clave_celda, 0)
        recompensa += (0.3 + curiosidad) / (1 + visitas) ** 0.5  # curiosidad: sitios nuevos
        altura = 1 - destino[1] / (self.FILAS - 1)               # 1 arriba, 0 abajo
        centro = 1 - abs(destino[0] - (self.COLS - 1) / 2) / ((self.COLS - 1) / 2)
        recompensa += {"positivo": 0.6 * altura, "negativo": 0.6 * (1 - altura), "neutro": 0.4 * centro}[animo]
        ax, ay = self.ACCIONES[self.ultima_accion]
        if (dx, dy) != (0, 0) and (dx, dy) == (-ax, -ay):
            recompensa -= 0.3                                     # ir y volver sin sentido
        siguiente = self.q.setdefault(self._clave(destino, animo), [0.0] * len(self.ACCIONES))
        valores[accion] += self.ALFA * (recompensa + self.GAMMA * max(siguiente) - valores[accion])
        self.visitas[clave_celda] = visitas + 1
        if self.pasos and self.pasos % 500 == 0:                 # la curiosidad se renueva poco a poco
            self.visitas = {k: v // 2 for k, v in self.visitas.items()}
        self.celda, self.ultima_accion = destino, accion
        self.pasos += 1
        return destino


class VentanaEsencia:
    """Corre en su propio hilo; MILLER solo llama a publicar(), modo() y cerrar()."""
    FPS = 24                              # con la cara en movimiento
    FPS_REPOSO = 10                       # quieta: solo respira
    ESPERA_OCULTA_MS = 250                # con una página encima no se dibuja la cara

    ALFA = 0.97                           # transparencia normal de la ventana
    ALTO_BARRA = 42                       # la barra de páginas, encima de la zona fija
    FUNDIDO_CARGA = 0.35                  # s que tarda la pantalla de carga en desvanecerse (dentro de su duración)
    CONSTRUIR_S = 0.6                     # s que se reservan al final para construir MILLER (la carga ya «en sintonía»)
    FUNDIDO_CIERRE = 0.6                  # s del desvanecido final al cerrar (dentro de la duración del cierre)

    def __init__(self, cerebro=None, ancho=300, siempre_encima=True, al_cerrar=None, ruta_movimiento=None,
                 alto_panel=210, al_escribir=None, ruta_programa=None, version=None, carga=False, inicio=None,
                 duracion_carga=3.0):
        self.cerebro = cerebro
        self.carga = bool(carga) and cerebro is None              # pantalla de carga hasta conectar(cerebro)
        self._inicio_carga = float(inicio) if inicio is not None else time.monotonic()
        self._duracion_carga = max(0.5, float(duracion_carga or 3.0))   # SIEMPRE esto, cargue mucho o poco
        self._cierre_reloj = (None, None)                         # (inicio, duración) de la pantalla de cierre
        self._pantalla = None                                     # la pantalla de carga o de cierre, si se ve
        self._progreso = (None, None)                             # (texto, fracción) que escribe principal.py
        self._conectar = threading.Event()
        self._ui_lista = threading.Event()
        self._pedir_pantalla_cierre = False
        self._desvanecer = False
        self._desvaneciendo = False
        self.ancho = max(200, int(ancho))
        self.alto = int(alto_panel) if alto_panel else int(min(self.ancho, 330) * 0.96)   # alto de la zona fija
        self.alto_panel = max(0, int(alto_panel))                 # zona de interacción debajo
        self.panel = None
        self._pendientes_registro = deque(maxlen=50)
        self.siempre_encima = siempre_encima
        self.al_cerrar = al_cerrar
        self.al_escribir = al_escribir                            # órdenes escritas en la TERMINAL
        self.al_purgar = None                                     # lo fija principal: cierre tras la purga
        self.ruta_programa = ruta_programa
        self._tamano = "midiendo…"
        self._lock = threading.Lock()
        self._modo = "espera"
        self._dicho = ""                                          # lo que está diciendo: subtítulo de la esencia
        self._estado = {"emocion": "calma", "intensidad": 0.3, "valencia": 0.0, "activacion": 0.2}
        self._cerrar = threading.Event()
        self._lista = threading.Event()
        self.activa = False
        self.cuerpo = CuerpoAprendiz(ruta_movimiento)             # aprende hacia dónde le gusta mirar
        self.necesidades = getattr(cerebro, "necesidades", None)     # lo que piensa y cuánto le gusta lo que suena
        self.atencion = Atencion()
        self._hilo = threading.Thread(target=self._ejecutar, daemon=True, name="MILLER-Esencia")

    # ------------------------------------------------------------ API para MILLER
    def iniciar(self):
        self._hilo.start()
        self._lista.wait(3.0)
        return self.activa

    def publicar(self, texto, tipo="miller"):
        """Lo último que dice MILLER: se lee como subtítulo mientras habla."""
        if tipo == "miller" and texto:
            self._dicho = " ".join(str(texto).split())

    def registrar(self, quien, texto):
        """Añade una línea al registro de la conversación del panel."""
        if self.panel is not None:
            self.panel.registrar(quien, texto)
        else:
            self._pendientes_registro.append((quien, texto))

    def llamada(self, restante):
        """Modo llamada: la píldora «En llamada» del panel (restante = segundos hasta colgar solo; None = terminó)."""
        self._llamada_pendiente = restante
        if self.panel is not None:
            self.panel.llamada(restante)

    def restaurar_chat(self, mensajes):
        """La conversación guardada vuelve al Chat al abrir MILLER."""
        if self.panel is not None:
            self.panel.restaurar_chat(mensajes)

    def contexto(self, estado):
        """La ventana de contexto de la conversación: la barrita del Chat y el aviso de chat lleno."""
        if self.panel is not None:
            self.panel.contexto(estado)

    def limpiar_terminal(self):
        """Vacía el texto de la TERMINAL (se puede llamar desde el hilo de MILLER)."""
        if self.panel is not None:
            self.panel.limpiar_terminal()

    def modo(self, modo):
        with self._lock:
            self._modo = modo if modo in MODOS else "espera"

    def cerrar(self, desvanecer=False):
        """Cierra la ventana. Con desvanecer=True se apaga poco a poco (cierre ordenado)."""
        self._desvanecer = bool(desvanecer)
        self._cerrar.set()

    # ------------------------------------------------------------ pantalla de carga y de cierre
    def progreso(self, texto=None, fraccion=None):
        """Lo que se está haciendo, para la pantalla de carga o de cierre (desde cualquier hilo)."""
        self._progreso = (texto, fraccion)

    def _leer_progreso(self):
        return self._progreso

    def conectar(self, cerebro, espera=30.0):
        """Todo está cargado: la ventana se construye bajo la pantalla de carga y esta se desvanece. Espera a que MILLER
        se vea (o «espera» segundos)."""
        self.cerebro = cerebro
        self.necesidades = getattr(cerebro, "necesidades", None)
        self._conectar.set()
        return self._ui_lista.wait(espera)

    def mostrar_cierre(self, inicio=None, duracion=None):
        """Pone encima la pantalla de cierre (desde cualquier hilo; se dibuja en el siguiente fotograma). Con duracion, su
        barra se llena en esos segundos (menos el desvanecido final), contados desde inicio."""
        self._cierre_reloj = (time.monotonic() if inicio is None else float(inicio), duracion)
        self._progreso = ("Cerrando en orden…", 0.0)            # lo de la carga («Listo.», 1.0) ya no vale
        self._pedir_pantalla_cierre = True

    def esperar_fin(self, segundos=5.0):
        """Espera a que la ventana termine de cerrarse (tras el desvanecido)."""
        if self._hilo.is_alive() and self._hilo is not threading.current_thread():
            self._hilo.join(segundos)

    def minimizar(self):
        """La minimiza desde cualquier hilo (Tk solo se toca en su propio hilo, en el siguiente fotograma)."""
        self._pedir_minimizar = True

    # ------------------------------------------------------------ pensamientos

    # ------------------------------------------------------------ pensamientos
    def _con_reposo(self, e):
        """Si nadie le da órdenes desde hace rato, la cara es la de sueño: inactivo, o durmiendo."""
        try:
            reposo = self.cerebro.emociones.reposo()
        except Exception:
            return e
        if reposo == "despierto":
            return e
        motivo = "durmiendo: nadie me da órdenes" if reposo == "durmiendo" else "inactivo: nadie me da órdenes"
        return dict(e, emocion=reposo, intensidad=max(0.6, float(e.get("intensidad", 0.0) or 0.0)), motivo=motivo)

    def _reflexionar(self):
        """Cómo se siente ahora. Se mira en otro hilo: la ventana nunca espera a MILLER."""
        try:
            e = self._con_reposo(self.cerebro.estado_emocional() or {}) if self.cerebro is not None else None
            if e:
                self._estado = e
        except Exception:
            pass

    def _pensar(self):
        while not self._cerrar.wait(1.0):
            self._reflexionar()

    # ------------------------------------------------------------ hilo de la ventana
    def _aplicar_icono(self, ventana):
        """Icono de la ventana y de la barra de tareas: miller_icono.ico de la carpeta de MILLER."""
        try:
            import configuracion
            ruta = Path(getattr(configuracion, "ICONO_MILLER", ""))
            if ruta.is_file():
                ventana.iconbitmap(default=str(ruta))
        except Exception:
            pass

    def _ejecutar(self):
        try:
            import tkinter as tk
            tema.preparar_teclado()                              # la ñ y las tildes (Linux con IBus o Fcitx)
            self.raiz = tk.Tk()
            tema.activar_teclado(self.raiz)
        except Exception as error:
            print(f"[INTERFAZ] Ventana no disponible: {error}")
            self._lista.set()
            return
        r = self.raiz
        r.title("MILLER")
        self._aplicar_icono(r)
        r.configure(bg=tema.FONDO)
        for opcion, valor in (("highlightThickness", 0), ("highlightBackground", tema.VERDE_OSCURO), ("borderWidth", 0)):
            r.option_add(f"*Button.{opcion}", valor)              # en Linux los botones traen un marco blanco
        r.resizable(False, False)
        r.geometry("+40+40")                                     # el alto se ajusta solo (páginas abiertas o no)
        try:
            r.attributes("-topmost", bool(self.siempre_encima))
            r.attributes("-alpha", 0.97)
        except Exception:
            pass
        r.protocol("WM_DELETE_WINDOW", self._cerrar_por_usuario)      # cerrar la ventana apaga MILLER
        self._tk = tk
        if self.carga:
            # Primero la pantalla de carga; la interfaz se construye cuando principal.py la conecta (conectar).
            from interfaz.carga import PantallaCarga
            alto = self.alto + self.ALTO_BARRA                    # el mismo tamaño que tendrá MILLER
            r.geometry(f"{self.ancho}x{alto}+40+40")
            self._pantalla = PantallaCarga(r, self.ancho, alto, leer_progreso=self._leer_progreso,
                                           duracion=self._duracion_barra(), inicio=self._inicio_carga)
            self.activa = True
            self._lista.set()
            r.after(50, self._esperar_conexion)
        else:
            self._construir_ui()
            self._ui_lista.set()
        try:
            r.mainloop()
        except Exception:
            pass
        self.activa = False
        self.cuerpo.guardar()

    def _duracion_barra(self):
        """La barra se llena antes de los 3 s: lo que queda es para construir MILLER y desvanecer la carga."""
        return max(0.4, self._duracion_carga - self.FUNDIDO_CARGA - self.CONSTRUIR_S)

    def _esperar_conexion(self):
        """Mientras carga: la ventana responde y la pantalla se anima. Construir MILLER ocupa el hilo de la ventana
        medio segundo y la animación se queda quieta: por eso se construye cuando la barra ya está llena y la pantalla
        está «en sintonía» (los anillos cerrados y quietos, a propósito). Antes se construía en cuanto llegaba el
        cerebro, con la barra a medias: se veía la carga congelada como una imagen, un parpadeo y otra vez la carga."""
        if self._cerrar.is_set():
            self._destruir()
            return
        lista = time.monotonic() - self._inicio_carga >= self._duracion_barra()
        if not self._conectar.is_set() or not lista:
            self.raiz.after(30, self._esperar_conexion)
            return
        if self._pantalla is not None:
            self._pantalla.sintonizar()
            self.raiz.update_idletasks()                       # que se vea ya «en sintonía» antes de construir
        inicio = time.monotonic()
        self._construir_tapado()
        print(f"[INTERFAZ] MILLER construido en {time.monotonic() - inicio:.2f} s bajo la pantalla de carga.")
        if self._pantalla is not None:
            self._pantalla.encima()                  # el texto sigue diciendo lo que aún carga detrás (el oído, la voz…)
        self.raiz.after(60, self._revelar)

    def _construir_tapado(self):
        """Construye MILLER DEBAJO de la pantalla de carga sin que se vea a medias. Al construirse, la ventana se mide
        (update_idletasks) y Tk la dibuja: los widgets nuevos quedaban encima de la pantalla de carga y se veía un
        parpadeo (la ventana a medio hacer) antes de volver la carga. Ahora, antes de cada dibujo, la carga sube arriba."""
        import tkinter
        original = tkinter.Misc.update_idletasks
        pantalla = self._pantalla

        def tapado(widget):
            if pantalla is not None:
                pantalla.encima()
            return original(widget)
        tkinter.Misc.update_idletasks = tapado       # solo este hilo toca Tk: el cambio no afecta a nadie más
        try:
            self._construir_ui()
        except Exception as error:
            print(f"[INTERFAZ] No se pudo construir la ventana: {error}")
        finally:
            tkinter.Misc.update_idletasks = original

    def _revelar(self):
        """La barra llega al final, la pantalla de carga se desvanece y aparece MILLER."""
        from interfaz.carga import fundido
        falta = self._inicio_carga + self._duracion_carga - self.FUNDIDO_CARGA - time.monotonic()
        if self._pantalla is not None and (not self._pantalla.lleno() or falta > 0.02) and not self._cerrar.is_set():
            self.raiz.after(max(10, min(60, int(falta * 1000))), self._revelar)   # el desvanecido acaba a los 3 s
            return

        def aparecer():
            if self._pantalla is not None:
                self._pantalla.destruir()
                self._pantalla = None
            fundido(self.raiz, 0.0, self.ALFA, 0.35, self._ui_lista.set)
        fundido(self.raiz, self.ALFA, 0.0, self.FUNDIDO_CARGA, aparecer)

    def _destruir(self):
        try:
            self.raiz.destroy()
        except Exception:
            pass

    def _construir_ui(self):
        """La ventana de MILLER: barra de páginas, esencia y panel. (Antes de conectar, solo la pantalla de carga.)"""
        tk, r = self._tk, self.raiz
        self._tamano_mostrado = self._tamano
        if self.ruta_programa:
            en_hilo(self._medir_tamano, "MILLER-Tamano")
        # Arriba, la barra de páginas; debajo, una zona de tamaño fijo. La esencia ocupa la zona y las páginas se
        # superponen encima: la ventana no cambia de tamaño.
        zona = tk.Frame(r, bg=tema.FONDO, width=self.ancho, height=self.alto)
        zona.pack_propagate(False)
        if self.alto_panel:
            try:
                from interfaz.panel import PanelInteraccion
                self.panel = PanelInteraccion(tk, r, self.ancho, self.alto_panel, al_enviar=self.al_escribir,
                                              al_redimensionar=self._ajustar_alto, al_cerrar=self._cerrar_por_usuario,
                                              al_purgar=self._purgar, zona=zona, en_uso=self._archivos_en_uso,
                                              comandos=getattr(self.cerebro, "comandos", None),
                                              emociones=getattr(self.cerebro, "emociones", None))
                for quien, texto in list(self._pendientes_registro):
                    self.panel.registrar(quien, texto)
            except Exception as error:
                print(f"[INTERFAZ] Panel de interacción no disponible: {error}")
        zona.pack()
        self.lienzo = tk.Canvas(zona, width=self.ancho, height=self.alto, bg=tema.FONDO, highlightthickness=0)
        self.lienzo.place(x=0, y=0)
        if self.panel is not None:
            self.panel.marco.lift()
        self._ajustar_alto()
        self._construir_esencia(tk)
        self._ultimo_guardado = 0.0
        self._ultimo_dibujo = time.monotonic()
        self.activa = True
        self._lista.set()
        en_hilo(self._pensar, "MILLER-Pensamientos")
        self._fotograma()

    def _construir_esencia(self, tk):
        """Fondo del ánimo, nube, contorno, rostro y textos. Los elementos se crean una vez y luego se mueven."""
        c, an, al = self.lienzo, self.ancho, self.alto
        self.fondo = FondoAnimo(tk, c, an, al)
        self.nube, self.contorno = Nube(tk, c, an, al), Contorno(tk, c, an, al)
        self.rostro = Rostro(c, an, al)
        self._visto = {}
        e = self.rostro.e
        titulo = tema.familia("titulo")
        self.texto_animo = c.create_text(an / 2, 26 * e + 6, text="", font=(titulo, max(9, round(15 * e)), "bold"))
        self.texto_modo = c.create_text(an / 2, 48 * e + 10, text="", font=(titulo, max(7, round(10 * e))))
        # Subtítulo: lo que dice MILLER en hasta tres líneas, medidas con la misma letra que se dibuja.
        import tkinter.font as tkfont
        self._fuente_dicho = tkfont.Font(root=c, family=titulo, size=max(8, round(12 * e)))
        self._ancho_dicho = an * 0.8 - 6
        self._dicho_visto, self._dicho_lineas = None, ""
        self.texto_dicho = c.create_text(an / 2, al - 92 * e, text="", font=(titulo, max(8, round(12 * e))),
                                         width=an * 0.8, justify="center")
        self.texto_pienso = c.create_text(an / 2, al - 30 * e, text="", font=(titulo, max(8, round(11 * e)), "italic"), width=an * 0.8,
                                          justify="center")

    def _musica_suena(self):
        try:
            rep = self.cerebro.comandos.reproductor
            return bool(getattr(rep, "reproduciendo", False) and not getattr(rep, "pausado", False))
        except Exception:
            return False

    def _archivos_en_uso(self):
        """Rutas que MILLER está usando ahora (canción sonando, cola e historial): el explorador no las toca."""
        from pathlib import Path
        try:
            rep = self.cerebro.comandos.reproductor
            rutas = [getattr(rep, "cancion_actual", None), *list(getattr(rep, "cola", None) or []),
                     *list(getattr(rep, "historial", None) or [])]
        except Exception:
            return set()
        usadas = set()
        for ruta in rutas:
            if ruta:
                try:
                    usadas.add(str(Path(ruta).resolve()))
                except OSError:
                    pass
        return usadas

    def _ajustar_alto(self):
        """Ajusta la ventana a su tamaño pedido. La página abierta se superpone a la zona fija, así que la
        altura no cambia al abrir o cerrar una página."""
        try:
            self.raiz.update_idletasks()
            self.raiz.geometry(f"{self.ancho}x{self.raiz.winfo_reqheight()}")
        except Exception:
            pass

    def _medir_tamano(self):
        """Mide el código de MILLER en segundo plano: primero a los 20 s y luego cada 10 minutos."""
        if self._cerrar.wait(20):
            return
        while True:
            try:
                self._tamano = tamano_legible(medir_programa(self.ruta_programa))
            except Exception:
                self._tamano = "?"
            if self._cerrar.wait(600):
                return

    def _purgar(self):
        """La purga no cierra la ventana: avisa a MILLER, que se despide y luego la cierra."""
        if callable(self.al_purgar):
            try:
                self.al_purgar()
            except Exception:
                pass

    def _cerrar_por_usuario(self):
        """La X de la ventana no la cierra de golpe: principal se detiene, funde el sonido y cierra con cerrar()."""
        if callable(self.al_cerrar):
            try:
                self.al_cerrar()
                return
            except Exception:
                pass
        self._cerrar.set()

    # ------------------------------------------------------------ fotogramas
    def _pagina_abierta(self):
        return self.panel is not None and getattr(self.panel, "actual", None) is not None

    def _fotograma(self):
        if self._cerrar.is_set():
            if self._desvanecer and not self._desvaneciendo:          # cierre ordenado: se apaga poco a poco
                self._desvaneciendo = True
                from interfaz.carga import fundido
                fundido(self.raiz, self.ALFA, 0.0, self.FUNDIDO_CIERRE, self._destruir, pasos=18)
            elif not self._desvanecer:
                self._destruir()
            return
        if self._pedir_pantalla_cierre and self._pantalla is None:  # cierre por orden: la pantalla de cierre encima
            self._pedir_pantalla_cierre = False
            try:
                from interfaz.carga import PantallaCarga
                self.raiz.update_idletasks()
                desde, dura = self._cierre_reloj
                self._pantalla = PantallaCarga(self.raiz, self.raiz.winfo_width(), self.raiz.winfo_height(),
                                               cierre=True, leer_progreso=self._leer_progreso,
                                               duracion=max(0.2, dura - self.FUNDIDO_CIERRE) if dura else None,
                                               inicio=desde)
            except Exception as error:
                print(f"[INTERFAZ] Pantalla de cierre: {error}")
        ahora = time.monotonic()
        if getattr(self, "_pedir_minimizar", False):
            self._pedir_minimizar = False
            try:
                self.raiz.iconify()
            except Exception:
                pass
        if ahora - getattr(self, "_revision_visible", 0.0) > 1.0:  # minimizada: no se dibuja nada
            self._revision_visible = ahora
            try:
                self._minimizada = self.raiz.state() == "iconic"
            except Exception:
                self._minimizada = False
        espera = self.ESPERA_OCULTA_MS
        try:
            if ahora - self._ultimo_guardado > 60:
                self._ultimo_guardado = ahora
                en_hilo(self._guardar_aprendizaje)
            if self._tamano != self._tamano_mostrado and self.panel is not None:   # el hilo midió: se pinta en PERFIL
                self._tamano_mostrado = self._tamano
                self.panel.mostrar_tamano(self._tamano)
            if not getattr(self, "_minimizada", False):
                en_movimiento = self._dibujar(ahora)
                if not self._pagina_abierta():
                    espera = 1000 / (self.FPS if en_movimiento else self.FPS_REPOSO)
        except Exception as error:
            print(f"[INTERFAZ] {error}")
        # Si el equipo va cargado, espera algo más en vez de amontonar fotogramas (nunca se congela).
        gastado = (time.monotonic() - ahora) * 1000
        self.raiz.after(int(max(15, espera - gastado)), self._fotograma)

    def _guardar_aprendizaje(self):
        self.cuerpo.guardar()

    def _dibujar(self, ahora):
        """Mueve la cara y, si la esencia está a la vista, la pinta. Devuelve True mientras algo se mueve."""
        dt, self._ultimo_dibujo = ahora - self._ultimo_dibujo, ahora
        estado = self._estado
        with self._lock:
            modo = self._modo
        abierta = self._pagina_abierta()
        musica = self._musica()
        gusto = float(musica["gusto"]) if musica else 0.0
        self.rostro.baile = min(1.0, max(0.0, gusto) * 1.3) if gusto >= 0.35 and modo == "espera" else 0.0
        self._hacer_gesto(ahora)
        movido = self.rostro.avanzar(dt, estado, modo, None if abierta else self._puntero(ahora))
        if self.panel is not None:                                # la barra de páginas lleva siempre el color del ánimo
            self.panel.pintar_animo(estado, self.rostro.colores)
        if abierta:
            return False
        if self.rostro._t_color >= 1.0 or ahora - getattr(self, "_fondo_pintado", 0.0) >= 0.08:
            if self.fondo.pintar(*self.rostro.colores[:2]):       # el degradado cambia a unos 12 pasos por segundo
                self._fondo_pintado = ahora
        if ahora - getattr(self, "_nube_movida", 0.0) >= 0.1:      # va despacio: diez pasos por segundo sobran
            self._nube_movida = ahora
            self.nube.avanzar(ahora, color_del_yo(musica, self.rostro.colores[0]), abs(gusto))
        movido = self.contorno.avanzar(ahora, musica is not None, self._golpe() if musica else None) or movido
        self._mirar_alrededor(ahora, estado, modo)
        self.rostro.dibujar()
        self._dibujar_textos(ahora, estado, modo)
        return movido

    def _musica(self):
        """Lo que suena y cuánto le gusta, o None."""
        if self.necesidades is not None:
            return self.necesidades.musica
        return {"nombre": "", "gusto": 0.0} if self._musica_suena() else None

    def _golpe(self):
        try:
            return self.cerebro.comandos.reproductor.golpe_actual()
        except Exception:
            return None

    def _hacer_gesto(self, ahora):
        """El guiño o la sonrisa que pidió al bromear."""
        gesto = getattr(getattr(self.cerebro, "ser", None), "gesto", None)
        if gesto and gesto != getattr(self, "_gesto_hecho", None):
            self._gesto_hecho = gesto
            if ahora - gesto[1] < 5:
                self.rostro.gesto(gesto[0])

    def _energia(self):
        return self.necesidades.niveles["descanso"] if self.necesidades is not None else 0.6

    def _puntero(self, ahora):
        """Dónde está el ratón, si MILLER decide mirarlo (Atencion). None: mira donde quiere."""
        try:
            x, y = self.raiz.winfo_pointerxy()
            antes, self._raton = getattr(self, "_raton", None), (x, y)
            dt = max(0.02, ahora - getattr(self, "_raton_visto", ahora - 1))
            self._raton_visto = ahora
            salto = math.hypot(x - antes[0], y - antes[1]) if antes else 0.0
            if salto:
                self._raton_movido = ahora
            dx = (x - self.lienzo.winfo_rootx() - self.rostro.cx) / self.ancho
            dy = (y - self.lienzo.winfo_rooty() - self.rostro.cy) / self.alto
        except Exception:
            return None
        punto = (max(-1.0, min(1.0, dx * 2)), max(-1.0, min(1.0, dy * 2))) if math.hypot(dx, dy) <= 1.6 else None
        return self.atencion.mirar(ahora, punto, ahora - getattr(self, "_raton_movido", -9.0) < 0.4, self._estado, self._energia(),
                                   min(1.0, salto / dt / 4000))

    def _mirar_alrededor(self, ahora, estado, modo):
        """En espera mira donde le nace: a usted, a una nube, hacia arriba si está pensando algo nuevo, o donde ha aprendido a mirar."""
        if modo != "espera" or ahora < getattr(self, "_proximo_vistazo", 0.0):
            return
        self._proximo_vistazo = ahora + random.uniform(2.5, 9.0)
        idea = self.necesidades.pensamiento if self.necesidades is not None else ""
        if idea and idea != getattr(self, "_idea_mirada", None):
            self._idea_mirada = idea
            self.rostro.mirar_a(random.choice((-0.6, 0.6)), -0.7, random.uniform(1.2, 2.4))
            return
        suerte = random.random()
        nube = self.nube
        if suerte < 0.25 and nube.fuerza > 0.5 and nube._sitio:
            self.rostro.mirar_a(max(-1.0, min(1.0, (nube._sitio[0] / self.ancho - 0.5) * 2.6)), max(-0.9, min(0.9, (nube._sitio[1] / self.alto - 0.43) * 3)),
                                random.uniform(1.5, 3.0))
            return
        if suerte < 0.50:
            self.rostro.mirar_a(0.0, 0.0, random.uniform(1.5, 4.0))
            return
        emocion = estado.get("emocion", "calma")
        animo = "positivo" if emocion in POSITIVAS else "negativo" if emocion in NEGATIVAS else "neutro"
        col, fila = self.cuerpo.decidir(animo, float((estado.get("emociones") or {}).get("curiosidad", 0.2)))
        self.rostro.mirar_a(2 * col / (self.cuerpo.COLS - 1) - 1, 1.4 * fila / (self.cuerpo.FILAS - 1) - 0.7)

    def _poner(self, item, **campos):
        """Solo habla con Tk si algo cambió: mucho menos trabajo por fotograma."""
        if self._visto.get(item) != campos:
            self._visto[item] = campos
            self.lienzo.itemconfigure(item, **campos)

    def _lineas_del_dicho(self, texto, maximo=3):
        """Parte el texto en líneas que caben en el subtítulo. Como mucho `maximo` líneas: si sobra texto, la última
        acaba en «…». Una palabra más ancha que el subtítulo se parte en trozos."""
        f, ancho = self._fuente_dicho, self._ancho_dicho
        partes = []
        for palabra in texto.split():
            resto = palabra
            while len(resto) > 1 and f.measure(resto) > ancho:
                n = len(resto) - 1
                while n > 1 and f.measure(resto[:n]) > ancho:
                    n -= 1
                partes.append(resto[:n])
                resto = resto[n:]
            partes.append(resto)
        lineas, actual = [], ""
        for parte in partes:
            prueba = f"{actual} {parte}" if actual else parte
            if f.measure(prueba) <= ancho:
                actual = prueba
            else:
                if actual:
                    lineas.append(actual)
                actual = parte
        if actual:
            lineas.append(actual)
        if len(lineas) <= maximo:
            return "\n".join(lineas)
        ultima = lineas[maximo - 1]
        while ultima and f.measure(ultima + "…") > ancho:
            ultima = ultima[:-1]
        return "\n".join(lineas[:maximo - 1] + [ultima.rstrip() + "…"])

    def _dibujar_textos(self, ahora, estado, modo):
        centro, borde, luz = self.rostro.colores
        self._poner(self.texto_animo, text=tema.nombre_animo(estado.get("emocion", "calma")), fill=luz)
        self._poner(self.texto_modo, text=MODOS.get(modo, ""), fill=tema.mezclar(centro, luz, 0.62))
        dicho = self._dicho if modo == "hablando" else ""
        if dicho != self._dicho_visto:                      # se mide solo cuando cambia lo que dice
            self._dicho_visto = dicho
            self._dicho_lineas = self._lineas_del_dicho(dicho) if dicho else ""
        self._poner(self.texto_dicho, text=self._dicho_lineas, fill="#ffffff")
        idea = self.necesidades.pensamiento if self.necesidades is not None and modo == "espera" else ""
        self._poner(self.texto_pienso, text=idea, fill=tema.mezclar(centro, luz, 0.55))


def crear(cerebro=None, ancho=300, siempre_encima=True, al_cerrar=None, ruta_movimiento=None, alto_panel=210,
          al_escribir=None, ruta_programa=None, version=None, carga=False, inicio=None, duracion_carga=3.0):
    """Abre la ventana si el sistema lo permite; si no, devuelve None y MILLER sigue igual. Con carga=True (y sin cerebro)
    empieza con la pantalla de carga, que dura duracion_carga segundos desde inicio; principal.py llama a
    conectar(cerebro) en cuanto el cerebro existe y MILLER aparece al cumplirse ese tiempo."""
    try:
        ventana = VentanaEsencia(cerebro, ancho, siempre_encima, al_cerrar, ruta_movimiento, alto_panel,
                                 al_escribir, ruta_programa, version, carga, inicio, duracion_carga)
        return ventana if ventana.iniciar() else None
    except Exception as error:
        print(f"[INTERFAZ] No se pudo abrir la ventana: {error}")
        return None
