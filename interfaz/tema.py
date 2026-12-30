"""MILLER · Tema y piezas de la ventana: el único sitio donde viven los colores, las fuentes, los ánimos y las piezas que
comparten todas las páginas (botones, barra de progreso, barra verde, zona con desplazamiento y diálogo).

Cambiar aquí un color, una fuente o un botón lo cambia en ESENCIA, PERFIL y ENTORNO. No importa nada más de interfaz/.
"""
import math
import os
import threading
import tkinter as tk
import tkinter.font as tkfont
from functools import lru_cache
from pathlib import Path
from utilidades import plataforma

# ========================================================================================================================
# COLORES, FUENTES Y ÁNIMOS
# ========================================================================================================================

# ------------------------------------------------------------ superficies y texto (páginas)
FONDO = "#0b1211"            # fondo de las páginas
CAMPO = "#121d1a"            # casillas de texto
VERDE = "#4be3a0"            # texto principal y acciones
VERDE_OSCURO = "#18332a"     # botones, bordes y selección
GRIS = "#86a297"             # texto secundario
ROJO = "#ff7a6b"
AMBAR = "#ffc857"
# Tonos de la capa de estilo (al modo de Claude: superficies suaves, bordes finos, esquinas redondeadas). Todos salen de
# la misma paleta: mezclas de los colores de arriba, ninguno nuevo.
def _mezcla(a, b, t):
    x, y = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(u + (v - u) * t) for u, v in zip(x, y))


LATERAL = _mezcla(FONDO, CAMPO, 0.55)            # la barra lateral, un punto distinta del contenido
TARJETA = CAMPO                                  # fondo de las tarjetas
BORDE_SUAVE = _mezcla(CAMPO, VERDE_OSCURO, 0.75) # borde fino de tarjetas y cajas
SELECCION = _mezcla(FONDO, VERDE_OSCURO, 0.85)   # lo elegido en la barra lateral
SOBRE = _mezcla(FONDO, VERDE_OSCURO, 0.45)       # al pasar el ratón
TEXTO = _mezcla(VERDE, "#ffffff", 0.78)          # texto largo (el chat): claro, con un toque del verde
TEXTO_SUAVE = _mezcla(GRIS, VERDE, 0.25)         # lo que no está elegido
BURBUJA = _mezcla(CAMPO, VERDE_OSCURO, 0.9)      # sus mensajes en el chat
TEMA = {"VERDE": VERDE, "VERDE_OSCURO": VERDE_OSCURO, "GRIS": GRIS, "ROJO": ROJO, "FONDO": FONDO, "AMBAR": AMBAR,
        "CAMPO": CAMPO, "BORDE": VERDE_OSCURO, "BORDE_BOTON": VERDE_OSCURO, "LATERAL": LATERAL, "TARJETA": TARJETA,
        "BORDE_SUAVE": BORDE_SUAVE, "SELECCION": SELECCION, "SOBRE": SOBRE, "TEXTO": TEXTO, "TEXTO_SUAVE": TEXTO_SUAVE,
        "BURBUJA": BURBUJA}

# ------------------------------------------------------------ ánimos: (centro del fondo, borde del fondo, rostro, nombre)
ANIMOS = {
    "calma":        ("#12604c", "#05110e", "#8dffd0", "En calma"),
    "alegria":      ("#b07a1c", "#2b1605", "#ffe594", "Feliz"),
    "satisfaccion": ("#34803c", "#08190c", "#c0ffa8", "Satisfecho"),
    "orgullo":      ("#8a3f9c", "#1c0a24", "#f6ccff", "Orgulloso"),
    "curiosidad":   ("#12809c", "#04161f", "#94f1ff", "Con curiosidad"),
    "aburrimiento": ("#44515b", "#0e1317", "#c0ccd5", "Aburrido"),
    "preocupacion": ("#94501a", "#1e0f05", "#ffc887", "Preocupado"),
    "frustracion":  ("#ad2222", "#240505", "#ffa594", "Enojado"),
    "confusion":    ("#6340b4", "#130a28", "#d2bdff", "Confundido"),
    "tristeza":     ("#234fa2", "#060e25", "#aacaff", "Triste"),
    "miedo":        ("#3d4274", "#06060e", "#e8eaff", "Asustado"),
    "inactivo":     ("#2d4450", "#05121a", "#cfe3ee", "Inactivo"),
    "durmiendo":    ("#1b2a36", "#03070b", "#a9c4d6", "Durmiendo"),
}

# ------------------------------------------------------------ fuentes: la primera que exista en el equipo
_TEXTO = ("Cascadia Mono", "JetBrains Mono", "Consolas", "Ubuntu Mono", "Noto Sans Mono", "Liberation Mono",
          "DejaVu Sans Mono")
_TITULO = ("Inter", "Segoe UI", "Ubuntu", "Cantarell", "Noto Sans", "Liberation Sans", "DejaVu Sans")
_elegidas = {}


def familia(clase="texto"):
    """Familia instalada para «texto» (ancho fijo), «titulo» o «ui» (la letra de la interfaz: sin serifa, como la de
    Claude). Se busca una vez; sin ventana, la de siempre."""
    if clase not in _elegidas:
        opciones = _TITULO if clase in ("titulo", "ui") else _TEXTO
        try:
            from tkinter import font
            hay = set(font.families())
        except Exception:
            return "Consolas" if clase == "texto" else "Segoe UI"      # aún no hay ventana: no se recuerda
        _elegidas[clase] = next((f for f in opciones if f in hay), opciones[-1])
    return _elegidas[clase]


# ------------------------------------------------------------ colores
@lru_cache(maxsize=4096)
def mezclar(color_a, color_b, t):
    """Color intermedio entre dos colores #rrggbb (t=0 -> a, t=1 -> b)."""
    t = max(0.0, min(1.0, t))
    a = [int(color_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(color_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def paleta_de(estado):
    """(centro, borde, rostro) del ánimo. Si siente otra cosa a la vez, el borde toma algo de ese segundo color."""
    emocion = (estado or {}).get("emocion", "calma")
    centro, borde, rostro, _ = ANIMOS.get(emocion, ANIMOS["calma"])
    otras = {e: v for e, v in ((estado or {}).get("emociones") or {}).items() if e != emocion and e in ANIMOS}
    if otras:
        segunda = max(otras, key=otras.get)
        borde = mezclar(borde, ANIMOS[segunda][0], round(min(0.45, 0.6 * float(otras[segunda])), 2))
    return centro, borde, rostro


def nombre_animo(emocion):
    return ANIMOS.get(emocion, ANIMOS["calma"])[3]


# ========================================================================================================================
# PIEZAS COMUNES
# ========================================================================================================================
# MILLER · Piezas comunes de la ventana: botones, barra de progreso, barra verde y zona con desplazamiento.
#
# Todas las páginas usan estas. La rueda del ratón se atiende en un solo sitio para toda la ventana: mueve la zona que
# está bajo el puntero (y si esa ya cabe entera, la que la contiene). Vale para Windows (<MouseWheel>) y Linux (botones 4 y 5).

def boton(padre, texto, orden, tema, fuente, solido=False, **extra):
    """solido=True: fondo verde oscuro (acción). Si no, plano sobre el fondo (navegación)."""
    F, V, VO = tema["FONDO"], tema["VERDE"], tema["VERDE_OSCURO"]
    opciones = dict(text=texto, font=fuente, bg=VO if solido else F, fg=V, activebackground=V if solido else VO,
                    activeforeground=F if solido else V, relief="flat", bd=0, cursor="hand2", command=orden)
    opciones.update(dict(highlightthickness=0) if solido else dict(padx=3))
    opciones.update(extra)
    return tk.Button(padre, **opciones)


def en_hilo(funcion, nombre=None, *argumentos):
    """Corre algo lento sin congelar la ventana. La función no debe tocar Tk."""
    threading.Thread(target=funcion, args=argumentos, daemon=True, name=nombre).start()


def contorno_redondeado(x1, y1, x2, y2, radio, pasos=8):
    """Lista plana de coordenadas de un rectángulo de esquinas redondeadas, con el radio exacto.

    Cada esquina se muestrea sobre su arco; el polígono resultante se rellena sin trazo de contorno."""
    r = max(0.0, min(float(radio), (x2 - x1) / 2, (y2 - y1) / 2))
    if r < 1:
        return [x1, y1, x2, y1, x2, y2, x1, y2]
    puntos = []
    # centro de cada esquina y su arco, en sentido horario (y crece hacia abajo)
    esquinas = (
        (x1 + r, y1 + r, 180, 270),   # arriba izquierda
        (x2 - r, y1 + r, 270, 360),   # arriba derecha
        (x2 - r, y2 - r, 0, 90),      # abajo derecha
        (x1 + r, y2 - r, 90, 180),    # abajo izquierda
    )
    for cx, cy, desde, hasta in esquinas:
        for i in range(pasos + 1):
            a = math.radians(desde + (hasta - desde) * i / pasos)
            puntos.extend((cx + r * math.cos(a), cy + r * math.sin(a)))
    return puntos


def redondear(lienzo, x1, y1, x2, y2, radio, fill, borde=None, grosor=0):
    """Rectángulo redondeado relleno. Con borde y grosor, el borde es un anillo:
    un polígono del color del borde y otro, más pequeño, del relleno encima. Devuelve el id del relleno."""
    if borde and grosor > 0:
        lienzo.create_polygon(contorno_redondeado(x1, y1, x2, y2, radio), fill=borde, outline="")
        x1, y1, x2, y2 = x1 + grosor, y1 + grosor, x2 - grosor, y2 - grosor
        radio = max(0.0, radio - grosor)
    return lienzo.create_polygon(contorno_redondeado(x1, y1, x2, y2, radio), fill=fill, outline="")


class Redondeado(tk.Frame):
    """Contenedor de esquinas redondeadas. Un lienzo pinta el fondo y el borde por detrás; el contenido va en .interior."""

    def __init__(self, padre, tema, fondo=None, borde=None, radio=10, grosor=1, pad=3):
        super().__init__(padre, bg=tema["FONDO"], bd=0, highlightthickness=0)
        self.radio, self.grosor = radio, grosor
        self.color_fondo = fondo or tema["FONDO"]
        self.color_borde = borde or self.color_fondo
        self.lienzo = tk.Canvas(self, bg=tema["FONDO"], highlightthickness=0, bd=0)
        self.lienzo.place(x=0, y=0, relwidth=1, relheight=1)
        self.interior = tk.Frame(self, bg=self.color_fondo, bd=0, highlightthickness=0)
        self.interior.pack(fill="both", expand=True, padx=pad, pady=pad)
        self.interior.tkraise()                               # el contenido va encima del fondo redondeado
        self.bind("<Configure>", lambda _e: self._dibujar())

    def pintar_borde(self, color, grosor=None):
        """Cambia el color (y el grosor) del borde, p. ej. para marcar la selección."""
        self.color_borde = color
        if grosor is not None:
            self.grosor = grosor
        self._dibujar()

    def _dibujar(self):
        ancho, alto = self.winfo_width(), self.winfo_height()
        if ancho < 4 or alto < 4:
            return
        self.lienzo.delete("all")
        redondear(self.lienzo, 0, 0, ancho - 1, alto - 1, self.radio, fill=self.color_fondo,
                  borde=self.color_borde, grosor=self.grosor)


class BotonRedondeado(tk.Canvas):
    """Botón de esquinas redondeadas (el botón de tk no se puede redondear). Se comporta como boton(): solido = acción."""

    def __init__(self, padre, texto, orden, tema, fuente, solido=True, radio=8, padx=12, pady=5, fondo=None):
        medida = tkfont.Font(root=padre, font=fuente)
        ancho, alto = medida.measure(texto) + 2 * padx, medida.metrics("linespace") + 2 * pady
        self.fondo = fondo or tema["FONDO"]                   # lo que hay detrás (una tarjeta, la barra lateral…)
        super().__init__(padre, width=ancho, height=alto, bg=self.fondo, highlightthickness=0, bd=0, cursor="hand2")
        self.t, self.texto, self.fuente, self.orden = tema, texto, fuente, orden
        self.solido, self.radio, self._medidas = solido, radio, (ancho, alto)
        self._pad, self.activo, self.color_texto = (padx, pady), True, None
        self.bind("<Enter>", lambda _e: self._pintar(True))
        self.bind("<Leave>", lambda _e: self._pintar(False))
        self.bind("<Button-1>", lambda _e: self.invoke())
        self._pintar(False)

    def invoke(self):
        if self.activo:
            return self.orden()

    def configurar(self, texto=None, activo=None, color=None):
        """Cambia el texto (y el ancho), si se puede pulsar o el color del texto (por ejemplo, rojo para «Purgar»)."""
        if texto is not None and texto != self.texto:
            self.texto = texto
            medida = tkfont.Font(root=self, font=self.fuente)
            self._medidas = (medida.measure(texto) + 2 * self._pad[0], medida.metrics("linespace") + 2 * self._pad[1])
            super().configure(width=self._medidas[0], height=self._medidas[1])
        if activo is not None:
            self.activo = bool(activo)
            super().configure(cursor="hand2" if self.activo else "arrow")
        if color is not None:
            self.color_texto = color
        self._pintar(False)

    def _pintar(self, sobre):
        t, ancho, alto = self.t, *self._medidas
        sobre = sobre and getattr(self, "activo", True)
        if self.solido:
            fondo, texto = (t["VERDE"], t["FONDO"]) if sobre else (t["VERDE_OSCURO"], t["VERDE"])
        else:
            fondo, texto = (t["VERDE_OSCURO"], t["VERDE"]) if sobre else (self.fondo, t["VERDE"])
        if not getattr(self, "activo", True):
            fondo, texto = (self.fondo if not self.solido else mezclar(t["VERDE_OSCURO"], self.fondo, 0.5)), t["GRIS"]
        elif getattr(self, "color_texto", None) and not sobre:
            texto = self.color_texto
        self.delete("all")
        redondear(self, 0, 0, ancho - 1, alto - 1, self.radio, fill=fondo,
                  borde=None if self.solido else t["VERDE_OSCURO"], grosor=1)
        self.create_text(ancho / 2, alto / 2, text=self.texto, font=self.fuente, fill=texto)


# ------------------------------------------------------------ iconos de la barra lateral (líneas finas, 16 × 16)
def dibujar_icono(lienzo, nombre, cx, cy, color, fondo):
    """Dibuja un icono sencillo centrado en (cx, cy): chat, musica, descarga o papelera."""
    x, y = cx - 8, cy - 8
    if nombre == "chat":
        lienzo.create_polygon(contorno_redondeado(x + 1, y + 2, x + 15, y + 12, 4), fill=fondo, outline=color, width=1.6)
        lienzo.create_line(x + 5, y + 12, x + 4, y + 15, x + 8, y + 12, fill=color, width=1.6)
        for dx in (5, 8, 11):
            lienzo.create_oval(x + dx - 1, y + 6, x + dx + 1, y + 8, fill=color, outline="")
    elif nombre == "musica":
        lienzo.create_oval(x + 2, y + 10, x + 7, y + 14, fill=color, outline="")
        lienzo.create_oval(x + 9, y + 8, x + 14, y + 12, fill=color, outline="")
        lienzo.create_line(x + 6.5, y + 12, x + 6.5, y + 3, x + 13.5, y + 1, x + 13.5, y + 10, fill=color, width=1.6)
    elif nombre == "descarga":
        lienzo.create_line(x + 8, y + 1, x + 8, y + 10, fill=color, width=1.6)
        lienzo.create_line(x + 4, y + 6.5, x + 8, y + 10.5, x + 12, y + 6.5, fill=color, width=1.6)
        lienzo.create_line(x + 2, y + 11, x + 2, y + 14.5, x + 14, y + 14.5, x + 14, y + 11, fill=color, width=1.6)
    elif nombre == "papelera":
        lienzo.create_line(x + 2, y + 4, x + 14, y + 4, fill=color, width=1.6)
        lienzo.create_line(x + 6, y + 4, x + 6, y + 2, x + 10, y + 2, x + 10, y + 4, fill=color, width=1.4)
        lienzo.create_polygon(x + 3.5, y + 5, x + 12.5, y + 5, x + 11.5, y + 15, x + 4.5, y + 15, fill=fondo, outline=color,
                              width=1.6)
        lienzo.create_line(x + 8, y + 7.5, x + 8, y + 12.5, fill=color, width=1.2)


class ElementoLateral(tk.Canvas):
    """Una entrada de la barra lateral, al modo de Claude: icono y texto; la elegida, con fondo redondeado; un punto
    verde si hay algo nuevo que ver. Se pulsa como un botón (invoke)."""
    ALTO = 36

    def __init__(self, padre, texto, icono, orden, tema, fuente, fondo=None):
        self.fondo = fondo or tema.get("LATERAL", tema["FONDO"])
        super().__init__(padre, height=self.ALTO, bg=self.fondo, highlightthickness=0, bd=0, cursor="hand2")
        self.t, self.texto, self.icono, self.orden, self.fuente = tema, texto, icono, orden, fuente
        self.activo = self.sobre = self.aviso = False
        self.bind("<Enter>", lambda _e: self._fijar(sobre=True))
        self.bind("<Leave>", lambda _e: self._fijar(sobre=False))
        self.bind("<Button-1>", lambda _e: self.invoke())
        self.bind("<Configure>", lambda _e: self._pintar())

    def invoke(self):
        return self.orden()

    def marcar(self, activo):
        self._fijar(activo=bool(activo))

    def avisar(self, hay):
        self._fijar(aviso=bool(hay))

    def _fijar(self, **cambios):
        if any(getattr(self, k) != v for k, v in cambios.items()):
            for k, v in cambios.items():
                setattr(self, k, v)
            self._pintar()

    def _pintar(self):
        t, ancho, alto = self.t, max(self.winfo_width(), 40), self.ALTO
        self.delete("all")
        relleno = t.get("SELECCION") if self.activo else t.get("SOBRE") if self.sobre else None
        if relleno:
            redondear(self, 6, 2, ancho - 6, alto - 2, 9, fill=relleno)
        color = t["VERDE"] if self.activo else t.get("TEXTO", t["VERDE"]) if self.sobre else t.get("TEXTO_SUAVE", t["GRIS"])
        dibujar_icono(self, self.icono, 26, alto / 2, color, relleno or self.fondo)
        self.create_text(44, alto / 2, text=self.texto, anchor="w", font=self.fuente, fill=color)
        if self.aviso:
            self.create_oval(ancho - 22, alto / 2 - 4, ancho - 14, alto / 2 + 4, fill=t["VERDE"], outline="")


class Pestana(tk.Canvas):
    """Pestaña de la barra de arriba: una píldora redondeada cuando está abierta, un punto rojo si pide atención."""

    def __init__(self, padre, texto, orden, tema, fuente, fondo=None):
        medida = tkfont.Font(root=padre, font=fuente)
        self._medidas = (medida.measure(texto) + 32, medida.metrics("linespace") + 12)
        self.fondo = fondo or tema["FONDO"]
        super().__init__(padre, width=self._medidas[0], height=self._medidas[1], bg=self.fondo, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.t, self.texto, self.fuente, self.orden = tema, texto, fuente, orden
        self._estado = (False, False, tema["VERDE_OSCURO"], tema["GRIS"])
        self._sobre = False
        self.bind("<Enter>", lambda _e: self._con_sobre(True))
        self.bind("<Leave>", lambda _e: self._con_sobre(False))
        self.bind("<Button-1>", lambda _e: self.orden())
        self._pintar()

    def invoke(self):
        return self.orden()

    def pintar(self, activo, alerta=False, relleno=None, color=None):
        nuevo = (bool(activo), bool(alerta), relleno or self.t["VERDE_OSCURO"], color or self.t["VERDE"])
        if nuevo != self._estado:
            self._estado = nuevo
            self._pintar()

    def _con_sobre(self, sobre):
        self._sobre = sobre
        self._pintar()

    def _pintar(self):
        activo, alerta, relleno, color = self._estado
        ancho, alto = self._medidas
        self.delete("all")
        if activo or self._sobre:
            redondear(self, 0, 0, ancho - 1, alto - 1, alto / 2, fill=relleno if activo else self.t.get("SOBRE", relleno))
        tinta = color if activo else (self.t["ROJO"] if alerta else self.t.get("TEXTO_SUAVE", self.t["GRIS"]))
        self.create_text(ancho / 2, alto / 2, text=self.texto, font=self.fuente, fill=tinta)
        if alerta:
            self.create_oval(ancho - 12, 5, ancho - 6, 11, fill=self.t["ROJO"], outline="")


class BotonPildora(tk.Canvas):
    """Botón redondeado que ocupa el ancho que le den (pack con fill y expand): para filas de controles, como los del
    reproductor. «marcado» = encendido (aleatorio, repetir…): fondo de selección y texto verde."""

    def __init__(self, padre, texto, orden, tema, fuente, fondo=None, alto=26):
        self.fondo = fondo or tema["FONDO"]
        super().__init__(padre, height=alto, width=36, bg=self.fondo, highlightthickness=0, bd=0, cursor="hand2")
        self.t, self.texto, self.orden, self.fuente = tema, texto, orden, fuente
        self.color, self.marcado, self._sobre, self._pulsado = None, False, False, False
        self.bind("<Enter>", lambda _e: self._fijar(_sobre=True))
        self.bind("<Leave>", lambda _e: self._fijar(_sobre=False, _pulsado=False))
        self.bind("<ButtonPress-1>", lambda _e: self._fijar(_pulsado=True))
        self.bind("<ButtonRelease-1>", self._soltar)
        self.bind("<Configure>", lambda _e: self._pintar())

    def invoke(self):
        return self.orden()

    def cambiar(self, texto=None, color=None, marcado=None):
        cambios = {}
        if texto is not None and texto != self.texto:
            cambios["texto"] = texto
        if color is not None and color != self.color:
            cambios["color"] = color
        if marcado is not None and bool(marcado) != self.marcado:
            cambios["marcado"] = bool(marcado)
        if cambios:
            self._fijar(**cambios)

    def _soltar(self, evento):
        dentro = 0 <= evento.x <= self.winfo_width() and 0 <= evento.y <= self.winfo_height()
        self._fijar(_pulsado=False)
        if dentro:
            self.invoke()

    def _fijar(self, **cambios):
        for k, v in cambios.items():
            setattr(self, k, v)
        self._pintar()

    def _pintar(self):
        t = self.t
        ancho, alto = max(self.winfo_width(), 20), max(self.winfo_height(), 16)
        self.delete("all")
        reposo = mezclar(self.fondo, t["VERDE_OSCURO"], 0.55)
        relleno = (t["VERDE"] if self._pulsado else t.get("SELECCION", t["VERDE_OSCURO"]) if self.marcado
                   else mezclar(reposo, t["VERDE_OSCURO"], 0.8) if self._sobre else reposo)
        redondear(self, 1, 1, ancho - 1, alto - 1, (alto - 2) / 2, fill=relleno)
        tinta = t["FONDO"] if self._pulsado else (self.color or t["VERDE"])
        self.create_text(ancho / 2, alto / 2, text=self.texto, font=self.fuente, fill=tinta)


def pintar_progreso(lienzo, fraccion, color, fondo=None):
    """Barra horizontal 0..1 que ocupa todo el lienzo, con los extremos redondeados."""
    ancho, alto = max(1, lienzo.winfo_width()), max(1, lienzo.winfo_height())
    lienzo.delete("all")
    radio = max(1, min(alto // 2, 6))
    if fondo:
        redondear(lienzo, 0, 0, ancho, alto, radio, fill=fondo)
    relleno = int(ancho * max(0.0, min(1.0, float(fraccion))))
    if relleno > 0:
        redondear(lienzo, 0, 0, relleno, alto, radio, fill=color)


# ------------------------------------------------------------ desplazamiento
def paso_rueda(evento):
    """-1 hacia arriba, 1 hacia abajo, en Windows y en Linux."""
    if getattr(evento, "num", None) in (4, 5):
        return -1 if evento.num == 4 else 1
    return -1 if getattr(evento, "delta", 0) > 0 else 1


def _al_girar(evento):
    widget, paso = evento.widget, paso_rueda(evento)
    while widget is not None and not isinstance(widget, str):
        zona = getattr(widget, "zona", None)
        if zona is not None and zona.desplazar(paso):
            return
        widget = getattr(widget, "master", None)


def _activar_rueda(widget):
    raiz = widget._root()
    if not getattr(raiz, "rueda_miller", False):
        raiz.rueda_miller = True
        for evento in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            raiz.bind_all(evento, _al_girar, add="+")


def barra_verde(padre, comando, tema, ancho=8):
    """Barra de desplazamiento fina, dibujada a mano (el ancho de la nativa de Windows no se puede cambiar). Discreta,
    al modo de Claude: sin carril y con el deslizador redondeado; si todo cabe no se ve; al pasar el ratón se aviva.
    Sirve para cualquier cosa con yview. Tiene «set», como tk.Scrollbar."""
    lienzo = tk.Canvas(padre, width=ancho, bg=tema["FONDO"], highlightthickness=0, bd=0)
    est = {"a": 0.0, "b": 1.0, "arrastre": None, "sobre": False}

    def dibujar(_evento=None):
        lienzo.delete("all")
        if est["a"] <= 0.0 and est["b"] >= 1.0:
            return                                          # todo cabe: no hay nada que mover
        alto = max(lienzo.winfo_height(), 1)
        y1 = int(est["a"] * alto)
        y2 = min(max(int(est["b"] * alto), y1 + 24), alto)
        color = tema["VERDE"] if est["sobre"] or est["arrastre"] is not None else \
            mezclar(tema["VERDE_OSCURO"], tema["GRIS"], 0.35)
        redondear(lienzo, 2, y1 + 1, ancho - 2, y2 - 1, (ancho - 4) / 2, fill=color)

    def fijar(primera, ultima):
        nuevo = (float(primera), float(ultima))
        if nuevo != (est["a"], est["b"]):
            est["a"], est["b"] = nuevo
            dibujar()

    def fraccion(evento):
        return min(max(evento.y / max(lienzo.winfo_height(), 1), 0.0), 1.0)

    def pulsar(evento):
        f = fraccion(evento)
        if est["a"] <= f <= est["b"]:
            est["arrastre"] = f - est["a"]                  # agarra el deslizador donde se pulsó
        else:
            est["arrastre"] = (est["b"] - est["a"]) / 2     # salta: el deslizador se centra en el clic
            comando("moveto", max(0.0, f - est["arrastre"]))

    def mover(evento):
        if est["arrastre"] is not None:
            tope = max(0.0, 1.0 - (est["b"] - est["a"]))
            comando("moveto", max(0.0, min(fraccion(evento) - est["arrastre"], tope)))

    def soltar(_evento=None):
        est["arrastre"] = None
        dibujar()

    def sobre(dentro):
        est["sobre"] = dentro
        dibujar()

    lienzo.bind("<Configure>", dibujar)
    lienzo.bind("<Enter>", lambda _e: sobre(True))
    lienzo.bind("<Leave>", lambda _e: sobre(False))
    lienzo.bind("<Button-1>", pulsar)
    lienzo.bind("<B1-Motion>", mover)
    lienzo.bind("<ButtonRelease-1>", soltar)
    for evento in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        lienzo.bind(evento, lambda e: comando("scroll", paso_rueda(e), "units"))
    lienzo.set = fijar
    return lienzo


class ZonaDesplazable:
    """Coloque «marco» donde haga falta y ponga el contenido en «interior»: si no cabe, se desplaza."""

    def __init__(self, padre, tema, al_ancho=None):
        F = tema["FONDO"]
        self.al_ancho = al_ancho                 # se llama con el ancho nuevo (para partir textos)
        self.marco = tk.Frame(padre, bg=F)
        self.lienzo = tk.Canvas(self.marco, bg=F, highlightthickness=0, bd=0)
        self.barra = barra_verde(self.marco, self.lienzo.yview, tema)
        self.lienzo.configure(yscrollcommand=self.barra.set)
        self.barra.pack(side="right", fill="y")
        self.lienzo.pack(side="left", fill="both", expand=True)
        self.interior = tk.Frame(self.lienzo, bg=F)
        self._ventana = self.lienzo.create_window((0, 0), window=self.interior, anchor="nw")
        self.interior.bind("<Configure>", self._ajustar)
        self.lienzo.bind("<Configure>", self._ajustar_ancho)
        self.lienzo.zona = self
        _activar_rueda(self.lienzo)

    def _ajustar(self, _evento=None):
        """Nunca menor que lo visible: un contenido corto no se puede arrastrar fuera de su sitio. Si el contenido
        encoge (p. ej. al filtrar) y ya cabe, vuelve arriba: nunca queda fuera de la vista."""
        alto = max(self.lienzo.winfo_height(), self.interior.winfo_reqheight())
        self.lienzo.configure(scrollregion=(0, 0, self.lienzo.winfo_width(), alto))
        if self.interior.winfo_reqheight() <= self.lienzo.winfo_height() and self.lienzo.canvasy(0) > 0:
            self.lienzo.yview_moveto(0)

    def _ajustar_ancho(self, evento):
        self.lienzo.itemconfigure(self._ventana, width=evento.width)
        if self.al_ancho:
            self.al_ancho(evento.width)
        self._ajustar()

    def desplazar(self, paso):
        """True si se ha movido; False si todo cabe y no hay nada que mover."""
        if self.interior.winfo_reqheight() <= self.lienzo.winfo_height():
            return False
        self.lienzo.yview_scroll(paso, "units")
        return True


# ========================================================================================================================
# DIÁLOGO DENTRO DE LA VENTANA
# ========================================================================================================================
# MILLER · Diálogo dentro de la ventana: preguntar, confirmar, mostrar datos y elegir una carpeta.
#
# MILLER tiene una sola ventana. Esto sustituye a los avisos del sistema (simpledialog, messagebox y filedialog): se dibuja
# encima de la página y no bloquea el programa. La respuesta llega a la función que se le pasa. Intro acepta, Escape cancela.

class Dialogo:
    def __init__(self, padre, tema, fuente):
        self.padre, self.t, self.fuente = padre, tema, fuente
        self.negrita = (fuente[0], fuente[1], "bold")
        self.marco = self.entrada = self._aceptar = None

    def abierto(self):
        return self.marco is not None

    # ------------------------------------------------------------ los cuatro usos
    def pedir_texto(self, titulo, etiqueta, inicial, al_aceptar):
        """al_aceptar(texto). Si devuelve un texto, es un error: se muestra y el diálogo sigue abierto."""
        caja = self._abrir(titulo)
        self._texto(caja, etiqueta)
        self._campo(caja, inicial)
        self._botones(caja, "ACEPTAR", lambda: al_aceptar(self.entrada.get()))

    def confirmar(self, titulo, pregunta, al_aceptar, accion="ACEPTAR"):
        caja = self._abrir(titulo)
        self._texto(caja, pregunta)
        self._botones(caja, accion, al_aceptar).focus_set()

    def elegir(self, titulo, texto, opciones, al_aceptar, accion="ACEPTAR", otro=None):
        """Casillas. opciones: [(clave, texto, marcada)]. al_aceptar(claves marcadas). otro: (texto, función) de un botón más."""
        caja = self._abrir(titulo)
        self._texto(caja, texto)
        F, V = self.t["FONDO"], self.t["VERDE"]
        marcas = {}
        for clave, nombre, marcada in opciones:
            marcas[clave] = tk.BooleanVar(master=caja, value=marcada)
            tk.Checkbutton(caja, text=nombre, variable=marcas[clave], font=self.fuente, bg=F, fg=V, selectcolor=self.t["VERDE_OSCURO"],
                           activebackground=F, activeforeground=V, highlightthickness=0, bd=0, anchor="w",
                           cursor="hand2").pack(fill="x", padx=16, pady=1)
        self.marcas = marcas

        def aceptar():
            elegidas = [c for c, v in marcas.items() if v.get()]
            return al_aceptar(elegidas) if elegidas else "Marque al menos una, señor."
        if otro:
            boton(caja, otro[0], lambda: (self.cerrar(), otro[1]()), self.t, self.fuente, fg=self.t["GRIS"]).pack(anchor="w", padx=12, pady=(6, 0))
        self._botones(caja, accion, aceptar).focus_set()

    def mostrar(self, titulo, texto):
        caja = self._abrir(titulo)
        self._texto(caja, texto)
        self._botones(caja, "OK", lambda: None, cancelar=False).focus_set()

    def elegir_carpeta(self, titulo, al_aceptar, inicio=None, lugares=()):
        """Elegir una carpeta sin salir de la ventana. Doble clic entra; escribir la ruta y pulsar Intro (o ELEGIR) la acepta.
        lugares: atajos (nombre, ruta) que se ven como botones."""
        caja = self._abrir(titulo)
        self._campo(caja, "")
        if lugares:
            self._atajos(caja, lugares, lambda r: ir(r))
        zona = tk.Frame(caja, bg=self.t["FONDO"])
        zona.pack(fill="both", expand=True, padx=12, pady=(6, 0))
        lista = self._lista(zona)
        aqui = {"ruta": None}

        def ir(ruta):
            try:
                ruta = Path(ruta).expanduser().resolve()
                with os.scandir(ruta) as entradas:
                    nombres = sorted((e.name for e in entradas if e.is_dir() and not e.name.startswith(".")), key=str.lower)
            except (OSError, RuntimeError):
                return "Esa carpeta no existe o no se puede abrir, señor."
            aqui["ruta"] = ruta
            self.entrada.delete(0, "end")
            self.entrada.insert(0, str(ruta))
            lista.delete(0, "end")
            lista.insert("end", "..", *nombres)
            return None

        def entrar(_evento=None):
            if lista.curselection():
                nombre = lista.get(lista.curselection()[0])
                self._error(ir(aqui["ruta"].parent if nombre == ".." else aqui["ruta"] / nombre))
            return "break"

        def aceptar():
            escrita = self.entrada.get().strip()
            if escrita and escrita != str(aqui["ruta"]):          # una ruta escrita a mano: se acepta si existe
                try:
                    ruta = Path(escrita).expanduser().resolve()
                except (OSError, RuntimeError):
                    return "Esa ruta no se puede leer, señor."
                if not ruta.is_dir():
                    return "Esa carpeta no existe, señor. Compruebe la ruta."
                return al_aceptar(str(ruta))
            return al_aceptar(str(aqui["ruta"]))                  # la carpeta que se ve: un solo clic
        lista.bind("<Double-1>", entrar)
        lista.bind("<Return>", entrar)
        self._botones(caja, "ELEGIR ESTA CARPETA", aceptar)
        if ir(inicio or Path.home()):
            ir(plataforma.raiz_del_disco())

    def elegir_archivos(self, titulo, al_aceptar, extensiones, inicio=None, lugares=()):
        """Elegir uno o varios archivos sin salir de la ventana. Clic marca solo ese; Ctrl+clic suma o quita; Mayús+clic
        marca un rango. Doble clic (o Intro sin marcas) entra en una carpeta; las marcas se conservan al cambiar de carpeta.
        extensiones: las que se muestran y se pueden marcar. al_aceptar(lista de rutas, ordenadas por nombre)."""
        caja = self._abrir(titulo)
        self._campo(caja, "")
        if lugares:
            self._atajos(caja, lugares, lambda r: ir(r))
        rotulo = tk.Label(caja, text="", font=self.fuente, bg=self.t["FONDO"], fg=self.t["VERDE"],
                          anchor="w", justify="left")
        rotulo.pack(fill="x", padx=12, pady=(6, 0))
        zona = tk.Frame(caja, bg=self.t["FONDO"])
        zona.pack(fill="both", expand=True, padx=12, pady=(4, 0))
        lista = self._lista(zona, modo="extended")
        vista = {"filas": []}                     # [(tipo, ruta)] de lo que se ve: «subir», «carpeta» o «archivo»
        marcados = set()                          # archivos marcados, también los de otras carpetas

        def contar():
            n = len(marcados)
            rotulo.configure(text=f"{n} marcado{'s' if n > 1 else ''}" if n else "Ninguno marcado todavía")

        def ir(ruta):
            try:
                ruta = Path(ruta).expanduser().resolve()
                carpetas, archivos = [], []
                with os.scandir(ruta) as entradas:
                    for e in entradas:
                        if e.name.startswith("."):
                            continue
                        if e.is_dir():
                            carpetas.append(e.name)
                        elif e.is_file() and Path(e.name).suffix.lower() in extensiones:
                            archivos.append(e.name)
            except (OSError, RuntimeError):
                return "Esa carpeta no existe o no se puede abrir, señor."
            filas = [("subir", ruta.parent)]
            filas += [("carpeta", ruta / n) for n in sorted(carpetas, key=str.lower)]
            filas += [("archivo", ruta / n) for n in sorted(archivos, key=str.lower)]
            vista["filas"] = filas
            self.entrada.delete(0, "end")
            self.entrada.insert(0, str(ruta))
            lista.delete(0, "end")
            for tipo, r in filas:
                lista.insert("end", ".." if tipo == "subir" else r.name + ("/" if tipo == "carpeta" else ""))
            for i, (tipo, r) in enumerate(filas):
                if tipo == "archivo" and r in marcados:
                    lista.selection_set(i)
            contar()
            return None

        def marcar(_evento=None):
            elegidas = set(lista.curselection())
            for i, (tipo, r) in enumerate(vista["filas"]):
                if tipo == "archivo":
                    (marcados.add if i in elegidas else marcados.discard)(r)
            contar()

        def entrar_en_seleccion():
            sel = lista.curselection()
            if sel:
                tipo, r = vista["filas"][sel[0]]
                if tipo in ("subir", "carpeta"):
                    self._error(ir(r))

        def doble(_evento=None):
            entrar_en_seleccion()
            return "break"

        def intro(_evento=None):
            if marcados:
                aceptar()
            else:
                entrar_en_seleccion()
            return "break"

        def aceptar():
            if not marcados:
                return "Marque al menos un archivo, señor."
            return al_aceptar([str(p) for p in sorted(marcados, key=lambda p: p.name.lower())])

        def marcar_todas():
            for i, (tipo, r) in enumerate(vista["filas"]):
                if tipo == "archivo":
                    marcados.add(r)
                    lista.selection_set(i)
            contar()

        lista.bind("<<ListboxSelect>>", marcar)
        lista.bind("<Double-1>", doble)
        lista.bind("<Return>", intro)
        boton(caja, "MARCAR TODAS ESTAS", marcar_todas, self.t, self.fuente).pack(anchor="w", padx=12, pady=(6, 0))
        self._botones(caja, "SUBIR MARCADOS", aceptar)
        def ir_a_lo_escrito(_evento=None):                     # Intro en la ruta escrita: la vista salta allí
            escrita = self.entrada.get().strip()
            if escrita:
                self._error(ir(escrita))
            return "break"
        self.entrada.bind("<Return>", ir_a_lo_escrito)
        if ir(inicio or Path.home()):
            ir(plataforma.raiz_del_disco())

    def _atajos(self, caja, lugares, ir):
        """Botones de atajo (Música, Descargas…). ir(ruta) lleva la vista allí y devuelve un error o None."""
        atajos = tk.Frame(caja, bg=self.t["FONDO"])
        atajos.pack(fill="x", padx=12, pady=(6, 0))
        atajos.grid_columnconfigure(0, weight=1)
        atajos.grid_columnconfigure(1, weight=1)
        for i, (nombre, ruta) in enumerate(lugares):
            b = boton(atajos, nombre, lambda r=ruta: self._error(ir(r)), self.t, self.fuente)
            b.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 4) if i % 2 == 0 else (4, 0), pady=1)

    def _lista(self, padre, modo="browse"):
        """Lista de nombres con su barra verde a la derecha. modo: «browse» (una) o «extended» (varias)."""
        lista = tk.Listbox(padre, height=8, selectmode=modo, bg=self.t["FONDO"], fg=self.t["VERDE"], font=self.fuente,
                           relief="flat", bd=0, highlightthickness=0, selectbackground=self.t["VERDE_OSCURO"],
                           selectforeground=self.t["VERDE"])
        barra = barra_verde(padre, lista.yview, self.t)
        lista.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        lista.pack(side="left", fill="both", expand=True)
        return lista

    # ------------------------------------------------------------ construcción
    def _abrir(self, titulo):
        self.cerrar()
        F, V = self.t["FONDO"], self.t["VERDE"]
        self.marco = tk.Frame(self.padre, bg=F)             # tapa la página: lo de debajo no recibe clics
        self.marco.place(relx=0, rely=0, relwidth=1, relheight=1)
        caja = tk.Frame(self.marco, bg=F, highlightthickness=1, highlightbackground=V)
        caja.place(relx=0.5, rely=0.45, anchor="center", relwidth=0.8)
        tk.Label(caja, text=titulo.upper(), font=self.negrita, bg=F, fg=V, anchor="w").pack(fill="x", padx=12, pady=(10, 4))
        self.marco.lift()
        return caja

    def _texto(self, caja, texto):
        etiqueta = tk.Label(caja, text=texto, font=self.fuente, bg=self.t["FONDO"], fg=self.t["VERDE"], anchor="w",
                            justify="left")
        etiqueta.pack(fill="x", padx=12)
        caja.bind("<Configure>", lambda e: etiqueta.configure(wraplength=max(120, e.width - 28)))

    def _campo(self, caja, inicial):
        t = self.t
        self.entrada = tk.Entry(caja, bg=t.get("CAMPO", t["FONDO"]), fg=t["VERDE"], insertbackground=t["VERDE"],
                                font=self.fuente, relief="flat", highlightthickness=1,
                                highlightbackground=t["VERDE_OSCURO"], highlightcolor=t["VERDE"])
        self.entrada.insert(0, inicial)
        self.entrada.pack(fill="x", padx=12, pady=(4, 0), ipady=3)
        self.entrada.select_range(0, "end")
        self.entrada.focus_set()

    def _botones(self, caja, accion, al_aceptar, cancelar=True):
        self.aviso = tk.Label(caja, text="", font=self.fuente, bg=self.t["FONDO"], fg=self.t.get("ROJO", self.t["VERDE"]),
                              anchor="w", justify="left")
        self.aviso.pack(fill="x", padx=12)
        fila = tk.Frame(caja, bg=self.t["FONDO"])
        fila.pack(fill="x", padx=12, pady=(4, 10))
        self._aceptar = al_aceptar
        principal = boton(fila, accion, self.aceptar, self.t, self.negrita, solido=True, padx=10)
        principal.pack(side="right")
        controles = [principal]
        if cancelar:
            otro = boton(fila, "CANCELAR", self.cerrar, self.t, self.fuente, solido=True, padx=10)
            otro.pack(side="right", padx=(0, 6))
            controles.append(otro)
        for widget in controles + ([self.entrada] if self.entrada is not None else []):
            widget.bind("<Escape>", lambda e: self.cerrar())
        principal.bind("<Return>", lambda e: self.aceptar())
        if self.entrada is not None:
            self.entrada.bind("<Return>", lambda e: self.aceptar())
        return principal

    # ------------------------------------------------------------ respuesta
    def _error(self, texto):
        self.aviso.configure(text=texto or "")

    def aceptar(self):
        marco = self.marco
        if marco is None:
            return
        error = self._aceptar()
        if isinstance(error, str):
            if self.marco is marco:
                self._error(error)
        elif self.marco is marco:                 # la respuesta pudo abrir otro diálogo: ese se queda
            self.cerrar()

    def cerrar(self):
        if self.marco is not None:
            self.marco.destroy()
        self.marco = self.entrada = self._aceptar = None


# ========================================================================================================================
# TECLADO EN ESPAÑOL: la ñ, las tildes y los signos ¿ ¡
# ========================================================================================================================
# En Linux, con un método de entrada como IBus o Fcitx, Tk a veces recibe la tecla de la ñ (o de una tilde) SIN la
# letra, y no escribe nada: «mañana» quedaba «maana». Dos arreglos:
#   1. preparar_teclado(), antes de crear la ventana: Tk usa el método de entrada propio de X (@im=none), con el que la
#      ñ y las teclas muertas (´ + a = á, ~ + n = ñ) funcionan.
#   2. activar_teclado(raiz), justo después: cada caja de texto (Entry, Text) mira las teclas que le llegan sin letra y
#      escribe ella misma la que corresponde; y si llega una tecla muerta suelta, la combina con la siguiente.
LETRAS_ESPANOL = {"ntilde": "ñ", "Ntilde": "Ñ", "aacute": "á", "eacute": "é", "iacute": "í", "oacute": "ó", "uacute": "ú",
                  "Aacute": "Á", "Eacute": "É", "Iacute": "Í", "Oacute": "Ó", "Uacute": "Ú", "udiaeresis": "ü",
                  "Udiaeresis": "Ü", "questiondown": "¿", "exclamdown": "¡"}
TECLAS_MUERTAS = {
    "dead_tilde": {"n": "ñ", "N": "Ñ", " ": "~"},
    "dead_acute": {"a": "á", "e": "é", "i": "í", "o": "ó", "u": "ú", "A": "Á", "E": "É", "I": "Í", "O": "Ó", "U": "Ú",
                   " ": "´"},
    "dead_diaeresis": {"u": "ü", "U": "Ü", "i": "ï", " ": "¨"},
}
_ETIQUETA_TECLADO = "MillerTeclado"
_muerta_pendiente = {}


def preparar_teclado():
    """Antes de crear la ventana (solo Linux): el método de entrada propio de X, con el que Tk escribe la ñ y las tildes."""
    if not plataforma.ES_LINUX:
        return
    os.environ["XMODIFIERS"] = "@im=none"
    if not any("UTF-8" in os.environ.get(v, "").upper() or "UTF8" in os.environ.get(v, "").upper()
               for v in ("LC_ALL", "LC_CTYPE", "LANG")):
        os.environ["LC_CTYPE"] = "C.UTF-8"           # sin una configuración UTF-8, X no entrega la ñ


def _insertar_letra(widget, letra):
    try:
        if widget.winfo_class() == "Text":
            if widget.tag_ranges("sel"):                 # lo seleccionado se sustituye, como al teclear
                widget.mark_set("insert", "sel.first")
                widget.delete("sel.first", "sel.last")
            widget.insert("insert", letra)
        else:
            if widget.selection_present():
                inicio = widget.index("sel.first")
                widget.delete("sel.first", "sel.last")
                widget.icursor(inicio)
            widget.insert("insert", letra)
        return True
    except (tk.TclError, AttributeError):
        return False


def tecla_espanol(evento):
    """Para la etiqueta de teclado de las cajas de texto. Devuelve "break" si escribió la letra ella misma."""
    widget, simbolo, letra = evento.widget, getattr(evento, "keysym", ""), getattr(evento, "char", "")
    clave = str(widget)
    muerta = _muerta_pendiente.pop(clave, None)
    if simbolo in TECLAS_MUERTAS:
        _muerta_pendiente[clave] = simbolo
        return "break"
    if muerta:
        compuesta = TECLAS_MUERTAS[muerta].get(letra or ("" if simbolo != "space" else " "))
        if compuesta and _insertar_letra(widget, compuesta):
            return "break"
    if not letra and simbolo in LETRAS_ESPANOL and _insertar_letra(widget, LETRAS_ESPANOL[simbolo]):
        return "break"
    return None


def _con_teclado(widget):
    """Pone la etiqueta de teclado delante de la de su clase (para poder escribir la letra antes que Tk)."""
    try:
        etiquetas = list(widget.bindtags())
        if _ETIQUETA_TECLADO not in etiquetas:
            posicion = etiquetas.index(widget.winfo_class()) if widget.winfo_class() in etiquetas else 1
            widget.bindtags(tuple(etiquetas[:posicion] + [_ETIQUETA_TECLADO] + etiquetas[posicion:]))
    except tk.TclError:
        pass


def activar_teclado(raiz):
    """Justo después de crear la ventana: todas las cajas de texto (las de ahora y las que se creen) escriben la ñ."""
    raiz.bind_class(_ETIQUETA_TECLADO, "<KeyPress>", tecla_espanol)
    if getattr(tk.Entry, "_teclado_espanol", False):
        return
    clases = [tk.Entry, tk.Text]
    try:
        from tkinter import ttk
        clases.append(ttk.Entry)
    except ImportError:
        pass
    for clase in clases:
        original = clase.__init__

        def iniciar(self, *args, _original=original, **kwargs):
            _original(self, *args, **kwargs)
            _con_teclado(self)
        clase.__init__ = iniciar
        clase._teclado_espanol = True


# ======================================================================================================================
# TRANSICIONES: el paso de una ventana a otra se anima (PERFIL ↔ ENTORNO, abrir y cerrar, y las vistas de ENTORNO).
# Tk no tiene transparencia por elemento, así que se anima con movimiento: la página entra o sale deslizándose, y al
# cambiar de vista un velo del color del fondo, con un filo verde, se retira y descubre la vista nueva. Solo se mueve
# un marco por fotograma (barato) y cada transición nueva corta la anterior del mismo sitio.
# ======================================================================================================================
TRANSICION_MS = 220             # lo que dura una transición
TRANSICION_PASO_MS = 15         # ~60 fotogramas por segundo, solo mientras dura


def _animaciones_activas():
    try:
        import configuracion
        return bool(getattr(configuracion, "INTERFAZ_ANIMACIONES", True))
    except Exception:
        return True


def _duracion():
    try:
        import configuracion
        return max(60, int(getattr(configuracion, "INTERFAZ_TRANSICION_MS", TRANSICION_MS)))
    except Exception:
        return TRANSICION_MS


def suavizar(t):
    """Curva de salida suave (rápido al principio, se posa al final)."""
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def _cancelar(widget, atributo):
    tarea = getattr(widget, atributo, None)
    if tarea is not None:
        try:
            widget.after_cancel(tarea)
        except Exception:
            pass
        setattr(widget, atributo, None)


def deslizar(widget, desde, hasta, al_terminar=None, duracion_ms=None, **lugar):
    """Mueve un widget colocado con place() de relx=desde a relx=hasta. lugar: el resto de place (rely, relwidth…).
    Al terminar deja relx=hasta y llama a al_terminar. Sin animaciones, salta al final."""
    _cancelar(widget, "_miller_deslizar")
    lugar.setdefault("rely", 0)
    lugar.setdefault("relwidth", 1)
    lugar.setdefault("relheight", 1)
    if not _animaciones_activas():
        widget.place(relx=hasta, **lugar)
        if al_terminar:
            al_terminar()
        return
    total = duracion_ms or _duracion()
    inicio = [None]

    def paso():
        import time as _t
        ahora = _t.monotonic()
        if inicio[0] is None:
            inicio[0] = ahora
        t = (ahora - inicio[0]) * 1000 / total
        try:
            widget.place(relx=desde + (hasta - desde) * suavizar(t), **lugar)
        except tk.TclError:
            return
        if t >= 1:
            widget._miller_deslizar = None
            if al_terminar:
                al_terminar()
            return
        widget._miller_deslizar = widget.after(TRANSICION_PASO_MS, paso)

    widget.place(relx=desde, **lugar)
    paso()


def barrido(contenedor, direccion=1, color=None, filo=None, duracion_ms=None):
    """Descubre lo que acaba de aparecer en el contenedor: un velo lo tapa y se retira hacia un lado (direccion 1 =
    hacia la derecha, -1 = hacia la izquierda), con un filo verde en el borde que se mueve."""
    if not _animaciones_activas():
        return None
    anterior = getattr(contenedor, "_miller_velo", None)
    if anterior is not None:
        _cancelar(anterior, "_miller_deslizar")
        try:
            anterior.destroy()
        except Exception:
            pass
    try:
        velo = tk.Frame(contenedor, bg=color or FONDO, highlightthickness=0, bd=0)
        borde = tk.Frame(velo, bg=filo or VERDE, width=2, highlightthickness=0, bd=0)
        borde.place(relx=0.0 if direccion > 0 else 1.0, x=0 if direccion > 0 else -2, rely=0, relheight=1)
    except tk.TclError:
        return None
    contenedor._miller_velo = velo

    def quitar():
        if getattr(contenedor, "_miller_velo", None) is velo:
            contenedor._miller_velo = None
        try:
            velo.destroy()
        except Exception:
            pass

    velo.place(relx=0, rely=0, relwidth=1, relheight=1)
    velo.lift()
    deslizar(velo, 0.0, 1.0 if direccion > 0 else -1.0, al_terminar=quitar, duracion_ms=duracion_ms)
    return velo
