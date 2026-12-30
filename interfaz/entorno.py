"""MILLER · Página ENTORNO: el Chat, la biblioteca musical con tarjetas, las descargas y la papelera.

- Izquierda, la barra lateral (al modo de Claude): Buscar y, en este orden, Chat, Biblioteca musical, Descargar música y
  Papelera. Un punto verde en Chat avisa de mensajes nuevos mientras se mira otra cosa.
- El Chat (antes «terminal», debajo de la barra) es ahora una vista propia: la conversación y la caja para escribir.
- Derecha: tarjetas de canciones, lista de archivos, cola o descargas. Selección múltiple con Ctrl y Mayús.
- Clic derecho o teclas: F2 nombre, Supr eliminar, Alt+Intro propiedades, F5 actualizar.

La lógica está en utilidades/explorador_archivos.py. Lo que puede tardar corre en un hilo aparte; la ventana solo se toca
desde su propio hilo. La cola, las descargas y el reproductor están en interfaz/musica.py.
"""
import base64
import contextlib
import os
import queue
import shutil
import string
import time
from datetime import datetime
from pathlib import Path

from interfaz import tema as _tema
from interfaz.tema import (Dialogo, ElementoLateral, Redondeado, ZonaDesplazable, barra_verde, boton, en_hilo,
                           mezclar)
import configuracion
from audio import ingreso
from audio.caratula import Caratulas
from utilidades import explorador_archivos as ex
from utilidades.formatos import CANCIONES, buscar_ffmpeg
from utilidades.sistema import abrir_con_su_programa
from utilidades import plataforma

# ========================================================================================================================
# TARJETAS DE LA BIBLIOTECA
# ========================================================================================================================
# Plantilla de tarjeta de la Biblioteca musical de MILLER.
#
# - Una tarjeta por canción o carpeta.
# - A la izquierda, la carátula de la canción (audio/caratula.py: la del archivo o la del catálogo de iTunes).
# - Junto al corazón: + (a la cola) o − (quitar de la cola) y el icono de la papelera.
# - Debajo del nombre, las insignias; abajo, Reproducir.
# - Actualización en sitio: no reconstruye tarjetas ni produce parpadeos.
# - Compatible con las acciones anteriores.
# - El estado de Me gusta se sincroniza mediante acciones["me_gusta"].

# ------------------------------------------------------------
# TEXTO Y ESTADOS
# ------------------------------------------------------------

def texto_boton_cola(en_cola):
    """El icono de cola: − si la canción ya está en la cola (la quita), + si no (la añade)."""
    return "−" if en_cola else "+"


def botones_de(entrada, en_cola=None):
    """Botones de la fila de abajo según el tipo de entrada."""
    if entrada.get("carpeta"):
        return (("abrir", "Abrir"),)
    return (("reproducir", "Reproducir"),)


def iconos_de(entrada):
    """Iconos junto al corazón (solo canciones): cola (+ / −) y papelera."""
    return () if entrada.get("carpeta") else ("cola", "papelera")


def dibujar_papelera(lienzo, color):
    """El icono de la papelera dibujado con líneas: se ve igual en cualquier sistema (no depende de emojis)."""
    lienzo.delete("all")
    lienzo.create_line(4, 6, 18, 6, fill=color, width=2, capstyle="round")           # tapa
    lienzo.create_line(9, 3, 13, 3, fill=color, width=2, capstyle="round")           # asa
    lienzo.create_polygon(6, 8, 16, 8, 15, 19, 7, 19, outline=color, fill="", width=2, joinstyle="round")
    lienzo.create_line(9.5, 10, 9.5, 17, fill=color)
    lienzo.create_line(12.5, 10, 12.5, 17, fill=color)


def insignias(info):
    """Etiquetas de reproducción."""
    salida = []

    if info.get("sonando"):
        salida.append("SONANDO")
    elif info.get("pausada"):
        salida.append("PAUSADA")

    if info.get("en_cola"):
        salida.append(f"EN COLA {info['en_cola']}")

    if info.get("gusto", 0) < 0:
        salida.append("NO LE GUSTA")

    return salida


def estado_de(info):
    """Estado dinámico de la tarjeta."""
    return (
        info.get("en_cola"),
        bool(info.get("sonando")),
        bool(info.get("pausada")),
        info.get("gusto", 0),
    )


def _texto_insignia(info):
    return "  ".join(insignias(info))


# Color de cada insignia (una clave del tema): verde suena, ámbar en cola o pausa, rojo no le gusta.
_COLOR_INSIGNIA = {"SONANDO": "VERDE", "PAUSADA": "AMBAR", "EN COLA": "AMBAR", "NO LE GUSTA": "ROJO"}


def _nombre_tarjeta(entrada):
    """El nombre de la tarjeta: sin extensión y como mucho TARJETA_NOMBRE_MAX caracteres (después se ajusta al ancho
    que deja el corazón, con «…»)."""
    nombre = entrada["nombre"] if entrada.get("carpeta") else Path(entrada["nombre"]).stem
    maximo = configuracion.TARJETA_NOMBRE_MAX
    return nombre if len(nombre) <= maximo else nombre[:maximo - 1].rstrip() + "…"


def _recortar_a(medir, texto, ancho):
    """El texto más largo que cabe en «ancho» píxeles (con «…» si hubo que cortar). medir(t) da los píxeles de t."""
    if ancho <= 0 or medir(texto) <= ancho:
        return texto
    bajo, alto = 0, len(texto)
    while bajo < alto:                                  # búsqueda binaria: pocas medidas aunque el nombre sea largo
        medio = (bajo + alto + 1) // 2
        if medir(texto[:medio].rstrip() + "…") <= ancho:
            bajo = medio
        else:
            alto = medio - 1
    return (texto[:bajo].rstrip() + "…") if bajo else "…"


def _es_favorita(info):
    return info.get("gusto", 0) > 0


# ------------------------------------------------------------
# CONSTRUCCIÓN DE TARJETA
# ------------------------------------------------------------

def crear_tarjeta(
    tk,
    padre,
    entrada,
    info,
    tema,
    fuente,
    acciones,
    seleccionada=False
):
    """
    Construye una tarjeta.

    Acciones anteriores:
        reproducir, cola, papelera, abrir,
        doble, seleccionar, menu.

    Acción nueva opcional:
        me_gusta(entrada, nuevo_estado)

    También admite:
        me_gusta(entrada)
    """

    fondo = tema["FONDO"]
    verde = tema["VERDE"]
    verde_oscuro = tema["VERDE_OSCURO"]
    gris = tema["GRIS"]

    rojo = tema.get("ROJO", "#ff526b")
    borde = tema.get("BORDE", verde_oscuro)
    borde_boton = tema.get("BORDE_BOTON", verde)

    chica = (fuente[0], max(7, fuente[1] - 1))
    negrita = (fuente[0], fuente[1], "bold")
    fuente_corazon = (fuente[0], max(11, fuente[1] + 3))
    fuente_icono = (fuente[0], max(12, fuente[1] + 4), "bold")
    ambar = tema.get("AMBAR", "#ffc857")

    favorita = _es_favorita(info)

    # Marco exterior: esquinas redondeadas; el borde se marca en verde cuando la tarjeta está seleccionada.
    marco = Redondeado(
        padre,
        tema,
        fondo=fondo,
        borde=verde if seleccionada else borde,
        radio=10,
        grosor=2 if seleccionada else 1,
        pad=2
    )

    # Contenido: va dentro del marco redondeado. A la izquierda la carátula; a la derecha nombre, insignias y botones.
    interior = marco.interior
    portada, lado = None, int(getattr(configuracion, "TARJETA_CARATULA", 56))
    if not entrada.get("carpeta"):
        portada = tk.Canvas(interior, width=lado, height=lado, bg=mezclar(fondo, verde, .08), highlightthickness=0, bd=0)
        portada.pack(side="left", padx=(6, 0), pady=6)
        portada.create_text(lado // 2, lado // 2, text="♪", fill=mezclar(fondo, verde, .45),
                            font=(fuente[0], max(14, lado // 3)))
    cuerpo = tk.Frame(interior, bg=fondo)
    cuerpo.pack(side="left", fill="both", expand=True)

    def poner_caratula(png):
        """Pone la carátula (bytes PNG). Sin carátula se queda la nota musical."""
        if portada is None or not png:
            return False
        try:
            foto = tk.PhotoImage(master=portada, data=base64.b64encode(png).decode("ascii"), format="png")
            portada.delete("all")
            portada.create_image(lado // 2, lado // 2, image=foto)
            portada.foto = foto                          # que Tk no la pierda
            return True
        except Exception:
            return False
    marco.poner_caratula = poner_caratula

    # Cabecera.
    cabecera = tk.Frame(cuerpo, bg=fondo)
    cabecera.pack(fill="x", padx=6, pady=(5, 1))

    # Botón de corazón: se coloca primero, así el nombre nunca lo tapa ni lo empuja fuera.
    boton_me_gusta = None

    if not entrada.get("carpeta"):

        boton_me_gusta = tk.Button(
            cabecera,
            text="♥" if favorita else "♡",
            font=fuente_corazon,
            bg=fondo,
            fg=rojo if favorita else gris,
            activebackground=fondo,
            activeforeground=rojo,
            relief="flat",
            bd=0,
            padx=5,
            cursor="hand2",
            highlightthickness=0
        )

        boton_me_gusta.pack(side="right", padx=(2, 2))

    # Junto al corazón: papelera y cola (+ / −). Se colocan antes que el nombre: nunca quedan tapados.
    partes_iconos = {}
    for clave in reversed(iconos_de(entrada)):
        if clave == "papelera":
            icono = tk.Canvas(cabecera, width=22, height=22, bg=fondo, highlightthickness=0, bd=0, cursor="hand2")
            dibujar_papelera(icono, gris)
            icono.bind("<Enter>", lambda e, c=icono: dibujar_papelera(c, rojo))
            icono.bind("<Leave>", lambda e, c=icono: dibujar_papelera(c, gris))
        else:
            en_cola = info.get("en_cola")
            icono = tk.Label(cabecera, text=texto_boton_cola(en_cola), font=fuente_icono, bg=fondo,
                             fg=ambar if en_cola else verde, cursor="hand2", padx=4, pady=0)
            icono.bind("<Enter>", lambda e, c=icono: c.configure(bg=verde_oscuro))
            icono.bind("<Leave>", lambda e, c=icono: c.configure(bg=fondo))
        icono.bind("<Button-1>", lambda e, c=clave: (acciones[c](entrada), "break")[1])
        icono.bind("<Button-3>", lambda ev: acciones["menu"](ev, entrada))
        icono.pack(side="right", padx=(2, 0))
        partes_iconos[clave] = icono

    completo = _nombre_tarjeta(entrada)
    titulo = tk.Label(
        cabecera,
        text=completo,
        font=negrita,
        bg=fondo,
        fg=verde,
        anchor="w",
        width=1                                          # no pide sitio: ocupa lo que queda junto al corazón
    )
    titulo.pack(side="left", fill="x", expand=True)

    def ajustar_titulo(_evento=None):
        """El nombre ocupa todo el ancho que deja el corazón; si no cabe, se corta con «…» justo antes."""
        try:
            ancho = titulo.winfo_width() - 4
            if ancho <= 10:
                return
            medir = lambda t: int(titulo.tk.call("font", "measure", titulo.cget("font"), t))
            texto = _recortar_a(medir, completo, ancho)
            if titulo.cget("text") != texto:
                titulo.configure(text=texto)
        except Exception:
            pass

    titulo.bind("<Configure>", ajustar_titulo)

    # Insignias: una fila propia bajo el nombre, con color por estado; así se leen aunque el nombre sea largo.
    chips = tk.Frame(cuerpo, bg=fondo)
    chips.pack(fill="x", padx=6, pady=(0, 3))
    fuente_insignia = (fuente[0], max(8, fuente[1] - 1), "bold")

    def enlazar(widget):
        widget.bind("<Button-1>", lambda ev: acciones["seleccionar"](ev, entrada))
        widget.bind("<Double-1>", lambda ev: acciones["doble"](entrada))
        widget.bind("<Button-3>", lambda ev: acciones["menu"](ev, entrada))

    def pintar_insignias(datos):
        for hijo in chips.winfo_children():
            hijo.destroy()
        for texto in insignias(datos):
            color = next((tema.get(nombre, verde) for clave, nombre in _COLOR_INSIGNIA.items() if texto.startswith(clave)), verde)
            etiqueta = tk.Label(chips, text=texto, font=fuente_insignia, bg=fondo, fg=color, padx=0, pady=0)
            etiqueta.pack(side="left", padx=(0, 10))
            enlazar(etiqueta)

    pintar_insignias(info)

    # Fila de botones (la tarjeta solo lleva nombre, insignias y botones).
    fila = tk.Frame(cuerpo, bg=fondo)
    fila.pack(fill="x", padx=5, pady=(3, 5))

    partes = {
        "insignia": chips,
    }
    marco.pintar_insignias = pintar_insignias

    mostrado = {
        "insignia": _texto_insignia(info),
        "me_gusta": favorita,
    }
    if "cola" in partes_iconos:
        partes["cola"] = partes_iconos["cola"]
        mostrado["cola"] = texto_boton_cola(info.get("en_cola"))

        def pintar_cola(en_cola):
            partes["cola"].configure(text=texto_boton_cola(en_cola), fg=ambar if en_cola else verde)
        marco.pintar_cola = pintar_cola

    # Botones de acciones.
    for indice, (clave, texto) in enumerate(botones_de(entrada, info.get("en_cola"))):

        boton = tk.Button(
            fila,
            text=texto,
            font=chica,
            bg=fondo,
            fg=verde,
            activebackground=verde_oscuro,
            activeforeground=verde,
            relief="solid",
            bd=1,
            padx=4,
            pady=2,
            cursor="hand2",
            highlightthickness=1,
            highlightbackground=borde_boton,
            highlightcolor=verde,
            command=lambda c=clave: acciones[c](entrada)
        )

        # reparto en columnas iguales: los botones comparten el ancho de la tarjeta sin salirse
        boton.grid(row=0, column=indice, sticky="ew", padx=(0 if indice == 0 else 4, 0))
        fila.grid_columnconfigure(indice, weight=1, uniform="acciones")

        boton.bind(
            "<Enter>",
            lambda e, b=boton: b.configure(
                bg=verde_oscuro,
                fg=verde
            )
        )

        boton.bind(
            "<Leave>",
            lambda e, b=boton: b.configure(
                bg=fondo,
                fg=verde
            )
        )

        boton.bind(
            "<Button-3>",
            lambda ev: acciones["menu"](ev, entrada)
        )

    # --------------------------------------------------------
    # ME GUSTA
    # --------------------------------------------------------

    estado_local = {"activo": favorita}

    def alternar_me_gusta(_evento=None):
        nuevo = not estado_local["activo"]

        callback = acciones.get("me_gusta")

        if callable(callback):
            try:
                resultado = callback(entrada, nuevo)
            except TypeError:
                resultado = callback(entrada)

            # Si el callback devuelve un booleano, se respeta
            # el estado confirmado por el sistema principal.
            if isinstance(resultado, bool):
                nuevo = resultado

        estado_local["activo"] = nuevo

        if boton_me_gusta is not None:
            boton_me_gusta.configure(
                text="♥" if nuevo else "♡",
                fg=rojo if nuevo else gris,
                activeforeground=rojo
            )

        mostrado["me_gusta"] = nuevo

        return "break"

    if boton_me_gusta is not None:
        boton_me_gusta.configure(
            command=alternar_me_gusta
        )

        boton_me_gusta.bind(
            "<Enter>",
            lambda e: boton_me_gusta.configure(
                fg=rojo
            )
        )

        boton_me_gusta.bind(
            "<Leave>",
            lambda e: boton_me_gusta.configure(
                fg=rojo if estado_local["activo"] else gris
            )
        )

        partes["me_gusta"] = boton_me_gusta

    # --------------------------------------------------------
    # EVENTOS DE LA TARJETA
    # --------------------------------------------------------

    for widget in (marco, marco.lienzo, interior, cuerpo, cabecera, titulo, chips, fila) + ((portada,) if portada else ()):
        enlazar(widget)

    # Datos para actualizar sin reconstruir.
    marco.partes = partes
    marco.mostrado = mostrado
    marco.colores = (verde, borde)
    marco.estado = estado_de(info)
    marco.estado_me_gusta = estado_local

    return marco


# ------------------------------------------------------------
# ACTUALIZACIÓN EN SITIO
# ------------------------------------------------------------

def actualizar_tarjeta(marco, info, seleccionada=None):
    """
    Actualiza la tarjeta existente.

    No reconstruye botones ni marcos.
    Devuelve True cuando cambia el puesto en la cola.
    """

    partes = getattr(marco, "partes", None) or {}
    previo = getattr(marco, "estado", None)
    nuevo = estado_de(info)

    marco.estado = nuevo

    mostrado = getattr(marco, "mostrado", None) or {}

    textos = {
        "insignia": _texto_insignia(info),
    }

    if "cola" in partes:
        textos["cola"] = texto_boton_cola(
            info.get("en_cola")
        )

    for clave, texto in textos.items():

        if clave in partes and mostrado.get(clave) != texto:
            if clave == "insignia":
                marco.pintar_insignias(info)
            elif clave == "cola" and hasattr(marco, "pintar_cola"):
                marco.pintar_cola(info.get("en_cola"))
            else:
                partes[clave].configure(text=texto)
            mostrado[clave] = texto

    # Actualizar Me gusta.
    favorita = _es_favorita(info)

    if "me_gusta" in partes:

        boton = partes["me_gusta"]

        if mostrado.get("me_gusta") != favorita:

            boton.configure(
                text="♥" if favorita else "♡",
                fg="#ff526b" if favorita else "#8a9690",
                activeforeground="#ff526b"
            )

            mostrado["me_gusta"] = favorita

            estado_local = getattr(
                marco,
                "estado_me_gusta",
                None
            )

            if estado_local is not None:
                estado_local["activo"] = favorita

    marco.mostrado = mostrado

    # Borde de selección.
    colores = getattr(marco, "colores", None)

    if seleccionada is not None and colores is not None:

        verde, borde = colores

        marco.pintar_borde(
            verde if seleccionada else borde,
            grosor=2 if seleccionada else 1
        )

    return (
        previo is not None
        and previo[0] != nuevo[0]
    )


# ========================================================================================================================
# VISTA PAPELERA
# ========================================================================================================================
# Cuatro secciones; cada cosa sale en una sola (la decide el supervisor). Arriba, «VACIAR TODO» borra BORRADOS, DUPLICADOS y
# DAÑADOS de una vez; RIESGO se vacía aparte, porque ahí está lo que no tiene otra copia. Dentro de cada sección, cada botón
# vacía solo esa sección. Nada se borra sin un panel que dice qué es y si es la única copia.


class VistaPapelera:
    # (sección, botón, qué hay dentro, qué decir si está vacía)
    SECCIONES = (
        ("borrados", "BORRADOS", "Lo que usted mandó a la papelera y no tiene problemas. Puede devolverlo o borrarlo cuando quiera.",
         "No hay nada borrado."),
        ("duplicados", "DUPLICADOS", "Ya hay otra copia igual en su sitio: se puede borrar sin perder nada.", "No hay nada repetido."),
        ("danados", "DAÑADOS", "No se abren bien, o tienen un formato que MILLER no puede reproducir.", "No hay nada dañado."),
        ("riesgo", "RIESGO", "Borrarlos los pierde para siempre: son la única copia, o les quedan tres días o menos.", "Nada está en riesgo."),
    )
    POR_TANDA = 12
    NOMBRE_DE = {clave: nombre for clave, nombre, *_r in SECCIONES}

    def __init__(self, tk, padre, tema, fuente, base, audio, dialogo, en_hilo_de_la_vista, avisar):
        self.tk, self.t, self.fuente, self.base = tk, tema, fuente, base
        self.negrita = (fuente[0], fuente[1], "bold")
        self.audio, self.dialogo, self._en_hilo, self._avisar = audio, dialogo, en_hilo_de_la_vista, avisar
        self.marco = tk.Frame(padre, bg=tema["FONDO"])
        self.pestanas = tk.Frame(self.marco, bg=tema["FONDO"])      # siempre a la vista: no se van al bajar
        self.pestanas.pack(side="top", fill="x", padx=8, pady=(8, 2))
        self.general = tk.Frame(self.marco, bg=tema["FONDO"])        # «VACIAR TODO», también siempre a la vista
        self.general.pack(side="top", fill="x", padx=8, pady=(0, 4))
        self.zona = ZonaDesplazable(self.marco, tema)
        self.zona.marco.pack(side="top", fill="both", expand=True)
        self.interior = self.zona.interior
        self.seccion, self._ver = "borrados", self.POR_TANDA
        self._firma, self._preguntado = None, False

    # ------------------------------------------------------------ datos
    def _leer(self):
        """{sección: [entradas]}, de lo más nuevo a lo más viejo. Cada cosa sale en una sola sección."""
        grupos = {clave: [] for clave, *_ in self.SECCIONES}
        for e in self.audio.apartados(self.base) if self.audio is not None else ():
            grupos.setdefault(e.get("seccion") or "borrados", []).append(e)
        return grupos

    def al_mostrar(self):
        self._ver, self._firma, self._preguntado = self.POR_TANDA, None, False
        self.refrescar()

    def elegir(self, seccion):
        self.seccion, self._ver = seccion, self.POR_TANDA
        self.refrescar()

    def refrescar(self):
        grupos = self._leer()
        firma = (self.seccion, self._ver, tuple((c, tuple((e["id"], e.get("copia"), e.get("danado"), e.get("sola"), int(e["dias"] or 0))
                                                          for e in lista)) for c, lista in grupos.items()))
        if firma == self._firma:
            return
        self._firma = firma
        for w in (*self.interior.winfo_children(), *self.pestanas.winfo_children(), *self.general.winfo_children()):
            w.destroy()
        self._pintar_pestanas(grupos)
        self._pintar_general(grupos)
        self._pintar(grupos)
        vencidos = {e["id"]: e for lista in grupos.values() for e in lista if e.get("dias") is not None and e["dias"] <= 0}
        if vencidos and not self._preguntado and not self.dialogo.abierto():
            self._preguntado = True                       # se pregunta una vez cada vez que se abre
            self.confirmar(vencidos.values(), "PLAZO CUMPLIDO", "Ya cumplieron su plazo. ")

    # ------------------------------------------------------------ pintar
    def _pintar_pestanas(self, grupos):
        for i, (clave, nombre, *_r) in enumerate(self.SECCIONES):
            n, activa = len(grupos[clave]), clave == self.seccion
            alerta = clave == "riesgo" and n
            b = boton(self.pestanas, f"{nombre}\n{n}", lambda c=clave: self.elegir(c), self.t, self.negrita, solido=True, padx=4, pady=5,
                      fg=self.t["AMBAR"] if alerta else self.t["VERDE"] if n or activa else self.t["GRIS"])
            b.configure(bg=self.t["VERDE_OSCURO"] if activa else self.t["FONDO"], highlightthickness=1,
                        highlightbackground=self.t["AMBAR"] if alerta and activa else self.t["VERDE"] if activa else self.t["VERDE_OSCURO"])
            b.grid(row=0, column=i, sticky="ew", padx=2)
            self.pestanas.grid_columnconfigure(i, weight=1, uniform="secciones")

    def _pintar_general(self, grupos):
        """Lo que se vacía de una vez: BORRADOS, DUPLICADOS y DAÑADOS. RIESGO no entra: se vacía desde su pestaña."""
        F = self.t["FONDO"]
        entradas = self._vaciado_general(grupos)
        if not entradas:
            self.tk.Label(self.general, text="Nada que vaciar fuera de RIESGO.", font=self.fuente, bg=F, fg=self.t["GRIS"],
                          anchor="w").pack(side="left")
            return
        self.tk.Label(self.general, text="Vaciar todo, menos RIESGO", font=self.fuente, bg=F, fg=self.t["GRIS"], anchor="w").pack(side="left")
        boton(self.general, "VACIAR TODO", lambda: self._vaciar_todo(grupos), self.t, self.negrita, solido=True, padx=8).pack(side="right")

    @staticmethod
    def _vaciado_general(grupos):
        return [e for clave in ex.SECCIONES_VACIADO_GENERAL for e in grupos.get(clave, [])]

    def _pintar(self, grupos):
        F = self.t["FONDO"]
        _c, nombre, nota, vacia = next(c for c in self.SECCIONES if c[0] == self.seccion)
        entradas = grupos[self.seccion]
        if not entradas:
            self._nota(vacia, arriba=10)
            return
        self._nota(nota, arriba=6)
        fila = self.tk.Frame(self.interior, bg=F)
        fila.pack(fill="x", padx=10, pady=(0, 4))
        total = ex.tamano_legible(sum(int(e.get("tamano") or 0) for e in entradas))
        self.tk.Label(fila, text=f"{len(entradas)} · {total}", font=self.fuente, bg=F, fg=self.t["GRIS"], anchor="w").pack(side="left")
        boton(fila, "VACIAR ESTA SECCIÓN", lambda: self.confirmar(entradas, f"VACIAR {nombre}"), self.t, self.negrita, solido=True,
              padx=8).pack(side="right")
        if self.seccion in ("borrados", "riesgo"):
            boton(fila, "DEVOLVER TODO", lambda: self._devolver(entradas), self.t, self.negrita, solido=True, padx=8).pack(side="right", padx=(0, 6))
        for e in entradas[:self._ver]:
            self._fila(e)
        if len(entradas) > self._ver:
            boton(self.interior, f"VER MÁS ({len(entradas) - self._ver})", self._ver_mas, self.t, self.negrita, solido=True,
                  padx=10).pack(anchor="w", padx=10, pady=6)

    def _ver_mas(self):
        self._ver += 2 * self.POR_TANDA
        self.refrescar()

    def _nota(self, texto, arriba=0):
        e = self.tk.Label(self.interior, text=texto, font=self.fuente, bg=self.t["FONDO"], fg=self.t["GRIS"], anchor="w", justify="left")
        e.pack(fill="x", padx=10, pady=(arriba, 4))
        e.bind("<Configure>", lambda ev: e.configure(wraplength=max(120, ev.width - 4)))

    def _motivo(self, e):
        """Solo lo que explica por qué está en ESTA sección. Lo que ya dice la cabecera no se repite."""
        if self.seccion == "duplicados":
            otra = e.get("copia") or e.get("conservado") or ""
            return "igual a " + (otra if len(otra) <= 26 else otra[:25] + "…")
        if self.seccion == "danados":
            if e.get("categoria") == "no_compatibles":
                return "formato que no se reproduce"
            if e.get("categoria") == "adulterados":
                return "formato equivocado" + ("; su MP3 ya está en la biblioteca" if e.get("reparado") else "")
            return "no se abre bien" + ("; ya se salvó una parte" if e.get("reparado") else "")
        if self.seccion == "riesgo":
            return "su original ya no está en la biblioteca" if e.get("categoria") == "duplicados" else "única copia, no está en la biblioteca"
        return ""

    @staticmethod
    def _plazo(e):
        if e.get("dias") is None:
            return ""
        if e["dias"] <= 0:
            return "plazo cumplido"
        if e["dias"] < 1:
            return "queda el último día"
        dias = int(e["dias"])
        return f"queda {dias} día" if dias == 1 else f"quedan {dias} días"

    def _fila(self, e):
        F, V, G = self.t["FONDO"], self.t["VERDE"], self.t["GRIS"]
        borde = self.tk.Frame(self.interior, bg=F, highlightthickness=1, highlightbackground=self.t["VERDE_OSCURO"])
        borde.pack(fill="x", padx=10, pady=2)
        botones = self.tk.Frame(borde, bg=F)
        botones.pack(side="right", padx=6, pady=5)
        boton(botones, "BORRAR", lambda: self.confirmar([e], "BORRAR PARA SIEMPRE"), self.t, self.fuente, solido=True, padx=6).pack(side="right")
        boton(botones, "DEVOLVER", lambda: self._devolver([e]), self.t, self.fuente, solido=True, padx=6).pack(side="right", padx=(0, 4))
        textos = self.tk.Frame(borde, bg=F)
        textos.pack(side="left", fill="x", expand=True, padx=8, pady=4)
        nombre = e["nombre"] if len(e["nombre"]) <= 44 else e["nombre"][:43] + "…"
        self.tk.Label(textos, text=nombre, font=self.negrita, bg=F, fg=V, anchor="w").pack(fill="x")
        # Dos líneas: por qué está aquí y cuánto le queda; luego tamaño y fecha. Así nada se corta por la derecha.
        porque = [p for p in (self._motivo(e), self._plazo(e)) if p]
        if porque:
            self._linea(textos, " · ".join(porque), self.t["AMBAR"] if self.seccion == "riesgo" else G)
        cuando = [ex.tamano_legible(int(e.get("tamano") or 0)), datetime.fromtimestamp(e.get("ts") or 0).strftime("%d/%m/%Y")]
        self._linea(textos, " · ".join(cuando), G)

    def _linea(self, padre, texto, color):
        """Una línea de texto que se parte si no cabe: nada se corta por la derecha."""
        etiqueta = self.tk.Label(padre, text=texto, font=self.fuente, bg=self.t["FONDO"], fg=color, anchor="w", justify="left")
        etiqueta.pack(fill="x")
        etiqueta.bind("<Configure>", lambda ev, w=etiqueta: w.configure(wraplength=max(120, ev.width - 4)))

    # ------------------------------------------------------------ acciones
    def confirmar(self, entradas, titulo, antes=""):
        """El panel de confirmación: qué se borra, cuánto ocupa y cuáles son la única copia."""
        entradas = list(entradas)
        nombres = "\n".join("  · " + (e["nombre"] if len(e["nombre"]) <= 58 else e["nombre"][:57] + "…") for e in entradas[:8])
        if len(entradas) > 8:
            nombres += f"\n  … y {len(entradas) - 8} más"
        total = ex.tamano_legible(sum(int(e.get("tamano") or 0) for e in entradas))
        cuantos = "1 elemento" if len(entradas) == 1 else f"{len(entradas)} elementos"
        unicas = sum(1 for e in entradas if e.get("sola"))
        texto = f"{antes}Se borrarán para siempre {cuantos} ({total}):\n\n{nombres}\n\n"
        if unicas:
            texto += (f"Atención: {unicas} {'es la única copia' if unicas == 1 else 'son la única copia'}; "
                      "no está en ningún otro sitio.\n")
        self.dialogo.confirmar(titulo, texto + "No se puede deshacer.", lambda: self._borrar(entradas), "BORRAR")

    def _vaciar_todo(self, grupos):
        entradas = self._vaciado_general(grupos)
        riesgo = len(grupos.get("riesgo", []))
        nombres = ", ".join(self.NOMBRE_DE[c] for c in ex.SECCIONES_VACIADO_GENERAL if grupos.get(c))
        antes = f"Se vacían {nombres}. " + (f"RIESGO ({riesgo}) no se toca: se vacía desde su pestaña. " if riesgo else "")
        self.confirmar(entradas, "VACIAR TODO", antes)

    def _borrar(self, entradas):
        def trabajo():
            return self.audio.borrar_apartados(entradas, self.base)

        def despues(n, error):
            self._avisar(f"Negativo. No pude borrarlo todo: {error}, señor." if error else
                         f"Afirmativo. {n} {'elemento borrado' if n == 1 else 'elementos borrados'} para siempre, señor.")
            self.refrescar()
        self._en_hilo("Borrando", trabajo, despues)

    def _devolver(self, entradas):
        unicas, otras = [e for e in entradas if e.get("unica")], [e for e in entradas if not e.get("unica")]

        def trabajo():
            bien, textos = 0, []
            if len(unicas) > 1:                               # van a una lista: el supervisor las convierte de a pocas
                textos.append(self.audio.comandos.rescatar_canciones())
            for e in otras + (unicas if len(unicas) == 1 else []):
                try:
                    textos.append(self.audio.devolver(e, self.base))
                    bien += not textos[-1].startswith("Negativo")
                except OSError as error:                      # uno que falla no detiene a los demás
                    textos.append(f"Negativo. No pude devolver {e['nombre']}: {error}.")
            return textos[0] if len(textos) == 1 else (textos[0] + " " if len(unicas) > 1 else "") + f"{bien} de {len(otras) + (len(unicas) == 1)} devueltos a su sitio, señor."

        def despues(texto, error):
            self._avisar(f"Negativo. No pude devolverlo: {error}, señor." if error else texto)
            self.refrescar()
        self._en_hilo("Devolviendo", trabajo, despues)


# ========================================================================================================================
# EXPLORADOR
# ========================================================================================================================

COLUMNAS = (("nombre", "Nombre", 120, True), ("tipo", "Tipo", 142, False),
            ("tamano", "Tamaño", 58, False), ("modificado", "Modificado", 116, False))
PRIMERAS_TARJETAS = 14     # las que se crean al instante (llenan la zona); el resto entra a ratos, sin congelar la ventana
PRESUPUESTO_S = 0.025      # tiempo máximo de cada rato creando tarjetas
ESPERA_BUSCAR_MS = 120     # se filtra cuando se deja de teclear, no en cada letra
ANCHO_IZQUIERDA = 206      # barra lateral: Buscar y las cuatro vistas (Chat, Biblioteca musical, Descargar, Papelera)


def _ignorar_enlaces(carpeta, nombres):
    """Al copiar una carpeta no se siguen ni se copian enlaces (apuntarían fuera de MILLER)."""
    return [n for n in nombres if os.path.islink(os.path.join(carpeta, n))]


_CARPETAS_DE_USUARIO = (("Música", ("Música", "Music")), ("Descargas", ("Descargas", "Downloads")),
                        ("Escritorio", ("Escritorio", "Desktop")), ("Documentos", ("Documentos", "Documents")))


def _lugares_para_subir():
    """Atajos para elegir de dónde subir música, en Windows y en Linux: las carpetas del usuario, las unidades de Windows
    y los discos o memorias USB montados (en Linux, /media y /run/media)."""
    casa = Path.home()
    lugares = []
    for etiqueta, nombres in _CARPETAS_DE_USUARIO:
        ruta = next((casa / n for n in nombres if (casa / n).is_dir()), None)
        if ruta is not None:
            lugares.append((etiqueta, str(ruta)))
    if plataforma.ES_WINDOWS:
        lugares += [(f"Unidad {letra}:", f"{letra}:\\") for letra in string.ascii_uppercase if os.path.isdir(f"{letra}:\\")]
    else:
        usuario = os.environ.get("USER") or casa.name
        for base in (Path("/media") / usuario, Path("/run/media") / usuario):
            try:
                montados = sorted((r for r in base.iterdir() if r.is_dir() and not r.name.startswith(".")), key=lambda r: r.name.lower())
            except OSError:
                continue
            lugares += [(f"USB: {r.name}", str(r)) for r in montados]
    return lugares[:12]


class ExploradorArchivos:
    """Se dibuja dentro de «padre» (el marco de la página EXPLORADOR). No abre ventanas propias."""

    def __init__(self, padre, base, tema, fuente, en_uso=None, audio=None, panel_terminal=None,
                 informar=None, gestor_descargas=None):
        self._gestor_descargas = gestor_descargas      # DESCARGAR MÚSICA: su vista usa estos tres espacios (si hay)
        self._panel_terminal = panel_terminal          # monta el Chat (lo crea el panel) en su vista
        self._informar = informar                      # mensajes de ENTORNO al Chat (desde cualquier hilo)
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        self.ventana = padre
        self.t, self.fuente = tema, fuente
        self.fuente_negrita = (fuente[0], fuente[1], "bold")
        self.fuente_chica = (fuente[0], max(7, fuente[1] - 1))
        self.base = Path(base).resolve()
        self._en_uso_fn = en_uso if callable(en_uso) else (lambda: set())
        self.actual = None                        # None = la raíz de MILLER (sus dos discos)
        self._todas, self._entradas = [], []
        self._orden = ("nombre", False)
        self._portapapeles = None                 # ("copiar" | "cortar", [rutas])
        self._tarea = None                        # trabajo de disco en curso (hilo aparte)
        self._firma_carpeta = None               # vigilancia del disco: se refresca sola, sin botón
        self._ultima_vigilancia = 0.0
        self._total_canciones, self._total_t, self._n_cola = None, -10.0, 0      # total de la biblioteca junto a su título
        self._subiendo = False                    # mientras se suben canciones la biblioteca se refresca por bloques
        self._vistos = None                       # nombres de la carpeta la última vez que se pintó
        self._refresco_pendiente = False          # hubo cambios que aún no se pintaron (se espera al bloque)
        self._buffer, self._buffer_t = "", 0.0
        self._seguimiento = None
        self.audio = audio                        # AccionesAudio: cola, reproducir y papelera de las canciones
        if audio is not None:
            audio.prever = self._repintar_audio     # la vista se pinta al instante, antes del disco
        self._modo_tarjetas, self._marcos = False, []
        self._colocado = None                         # (franja, vista) que se ven ahora
        self._pendientes, self._creando = [], None    # tarjetas por crear y su siguiente turno
        self._busqueda = None                         # filtrado a la espera de que se deje de teclear
        self._modo_cola = False                       # la derecha muestra la COLA de reproducción
        self._modo_papelera = False                   # la derecha muestra la PAPELERA
        self._modo_descarga = False                   # la derecha muestra DESCARGAR MÚSICA (en lugar de las tarjetas)
        self._modo_chat = False                       # la derecha muestra el Chat
        self.chat = None                              # la vista del Chat (la crea el panel en _construir)
        self.vista_descarga = None                    # la vista de DESCARGAR MÚSICA (la crea _construir_descargas)
        self._sel_rutas, self._ancla_ruta = set(), None
        self._firma_audio, self._orden_tarjetas = None, None
        self._tarjetas_cache = {}                # ruta -> tarjeta ya construida (se reutiliza)
        self._caratulas, self._caratulas_listas = None, queue.Queue()   # audio/caratula.py; llegan desde su hilo
        self._estilos()
        self._construir()
        self.vista_papelera = VistaPapelera(self.tk, self._zona_derecha, tema, fuente, self.base, self.audio, None, self._en_hilo, self._avisar)
        self.dialogo = self.vista_papelera.dialogo = Dialogo(padre, tema, fuente)   # preguntas y avisos dentro de la ventana, nunca aparte
        # Se lee la biblioteca musical (sus tarjetas) y se abre en el Chat, la primera vista de la barra lateral.
        self.ir(self._carpeta_biblioteca() or ex.raiz_de(self.base, "archivos"), forzar=True)
        if self.chat is not None:
            self.ir_chat()
        self._tick()

    def al_mostrar(self):
        """La página EXPLORADOR se ha abierto otra vez: se actualiza el contenido y el modo."""
        self.recargar()
        if self._modo_chat and self.chat is not None and "chat" in self.botones_nav:
            self.botones_nav["chat"].avisar(False)            # se está viendo el Chat: ya no hay nada sin ver
            self.chat._bajar()

    def ocupado(self):
        """True mientras hay una copia, un pegado, un borrado o una medición en curso, o una pregunta abierta
        (el panel no cierra la página)."""
        return self._tarea is not None or self.dialogo.abierto()

    def _en_uso(self):
        try:
            return set(self._en_uso_fn() or ())
        except Exception:
            return set()

    # ------------------------------------------------------------ construcción
    def _estilos(self):
        st = self.ttk.Style(self.ventana)
        st.theme_use("clam")
        F, V, VO = self.t["FONDO"], self.t["VERDE"], self.t["VERDE_OSCURO"]
        st.layout("Miller.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])      # sin el marco claro de Linux
        st.configure("Miller.Treeview", background=F, fieldbackground=F, foreground=V, bordercolor=F,
                     borderwidth=0, rowheight=20, font=self.fuente)
        st.map("Miller.Treeview", background=[("selected", VO)], foreground=[("selected", V)])
        st.configure("Miller.Treeview.Heading", background=VO, foreground=V, relief="flat", borderwidth=0,
                     font=self.fuente_negrita)
        st.map("Miller.Treeview.Heading", background=[("active", V)], foreground=[("active", F)])

    def _boton(self, padre, texto, orden, fuente=None):
        return boton(padre, texto, orden, self.t, fuente or self.fuente)

    def _construir(self):
        tk, F, V, VO, G = self.tk, self.t["FONDO"], self.t["VERDE"], self.t["VERDE_OSCURO"], self.t["GRIS"]
        L = self.t.get("LATERAL", F)
        v = self.ventana
        fuente_ui = (self.fuente[0], self.fuente[1] + 1)

        # Resumen y estado: ya no se muestran (el espacio está en la ventana MILLER); se crean por si algo los usa.
        pie = tk.Frame(v, bg=F)
        self.resumen = tk.Label(pie, text="", anchor="w", font=self.fuente_chica, bg=F, fg=G)
        self.estado = tk.Label(pie, text="", anchor="w", font=self.fuente, bg=F, fg=V)

        # Cuerpo: la barra lateral a la izquierda (con una línea fina que la separa) y el contenido a la derecha.
        cuerpo = tk.Frame(v, bg=F)
        cuerpo.pack(side="top", fill="both", expand=True)
        izquierda = tk.Frame(cuerpo, bg=L, width=ANCHO_IZQUIERDA)
        izquierda.pack(side="left", fill="y")
        izquierda.pack_propagate(False)
        tk.Frame(cuerpo, bg=self.t.get("BORDE_SUAVE", VO), width=1).pack(side="left", fill="y")
        # Buscar: una caja redondeada arriba de la barra lateral.
        caja = Redondeado(izquierda, dict(self.t, FONDO=L), fondo=self.t.get("CAMPO", F),
                          borde=self.t.get("BORDE_SUAVE", VO), radio=10, grosor=1, pad=2)
        caja.pack(side="top", fill="x", padx=10, pady=(12, 10))
        lupa = tk.Canvas(caja.interior, width=18, height=18, bg=self.t.get("CAMPO", F), highlightthickness=0)
        lupa.create_oval(3, 3, 12, 12, outline=G, width=1.6)
        lupa.create_line(11, 11, 15, 15, fill=G, width=1.8)
        lupa.pack(side="left", padx=(6, 2))
        self.buscar_var = tk.StringVar(master=v)
        self.buscar_var.trace_add("write", self._buscar_pronto)
        self.caja_buscar = tk.Entry(caja.interior, textvariable=self.buscar_var, width=10, bg=self.t.get("CAMPO", F),
                                    fg=self.t.get("TEXTO", V), insertbackground=V, font=fuente_ui, relief="flat",
                                    highlightthickness=0, bd=0)
        self.caja_buscar.pack(side="left", fill="x", expand=True, ipady=4, padx=(2, 6))
        marcador = tk.Label(caja.interior, text="Buscar", font=fuente_ui, bg=self.t.get("CAMPO", F), fg=G, cursor="xterm")
        marcador.bind("<Button-1>", lambda e: self.caja_buscar.focus_set())

        def pintar_marcador(*_):
            if self.buscar_var.get():
                marcador.place_forget()
            else:
                marcador.place(in_=self.caja_buscar, x=1, rely=0.5, anchor="w")
        self.buscar_var.trace_add("write", pintar_marcador)
        pintar_marcador()
        self.caja_buscar.bind("<Escape>", lambda e: self.buscar_var.set(""))
        self.caja_buscar.bind("<Return>", self._buscar_ya)
        self._caja_buscar_marco = caja
        self.caja_buscar.bind("<FocusIn>", lambda e: caja.pintar_borde(mezclar(self.t.get("BORDE_SUAVE", VO), V, 0.55)))
        self.caja_buscar.bind("<FocusOut>", lambda e: caja.pintar_borde(self.t.get("BORDE_SUAVE", VO)))
        # Las vistas, en este orden: Chat, Biblioteca musical, Descargar música, Papelera.
        self.botones_nav = {}
        botones = [("chat", "Chat", "chat", self.ir_chat) if callable(self._panel_terminal) else None,
                   ("biblioteca", "Biblioteca musical", "musica", self._ir_biblioteca),
                   ("descargar", "Descargar música", "descarga", self._ir_descargas)
                   if self._gestor_descargas is not None else None,
                   ("papelera", "Papelera", "papelera", self._ir_papelera)]
        for clave, texto, icono, orden in filter(None, botones):
            b = ElementoLateral(izquierda, texto, icono, orden, self.t, fuente_ui, fondo=L)
            b.pack(side="top", fill="x", padx=4, pady=1)
            self.botones_nav[clave] = b
        derecha = tk.Frame(cuerpo, bg=F)
        derecha.pack(side="left", fill="both", expand=True, padx=(4, 0))
        self.franja_biblioteca = tk.Frame(derecha, bg=F)
        self.titulo_franja = tk.Label(self.franja_biblioteca, text="Biblioteca musical", font=(self.fuente[0], self.fuente[1] + 2, "bold"),
                                      bg=F, fg=self.t.get("TEXTO", V), anchor="w")
        self.titulo_franja.pack(side="left", fill="x", expand=True, padx=(8, 0), pady=(8, 6))
        self.boton_cola = boton(self.franja_biblioteca, "Cola", self._alternar_cola_vista, self.t, self.fuente_negrita,
                                solido=True, padx=10, pady=3)
        self.boton_cola.pack(side="right", padx=(4, 8), pady=(8, 6))
        self.boton_subir = boton(self.franja_biblioteca, "Subir música", self._subir_musica, self.t, self.fuente_negrita,
                                 solido=True, padx=10, pady=3)
        self.boton_subir.pack(side="right", padx=(0, 0), pady=(8, 6))
        self._titulos_base = {clave: titulo for clave, titulo, _, _ in COLUMNAS}
        self.vista_lista = tk.Frame(derecha, bg=F)            # la lista de siempre (carpetas y documentos)
        self.lista = self.ttk.Treeview(self.vista_lista, columns=[c[0] for c in COLUMNAS], show="headings",
                                       style="Miller.Treeview", selectmode="extended")
        for clave, titulo, ancho, estira in COLUMNAS:
            self.lista.heading(clave, text=titulo, anchor="w", command=lambda c=clave: self._ordenar_por(c))
            self.lista.column(clave, width=ancho, minwidth=40, anchor="w", stretch=estira)
        self.lista.tag_configure("gris", foreground=G)
        barra_l = barra_verde(self.vista_lista, self.lista.yview, self.t)
        self.lista.configure(yscrollcommand=barra_l.set)
        barra_l.pack(side="right", fill="y")
        self.lista.pack(side="left", fill="both", expand=True)
        self.vista_lista.pack(side="left", fill="both", expand=True)
        self._construir_tarjetas(derecha)
        self._construir_descargas(derecha)
        self._zona_derecha = derecha
        self.vista_chat = tk.Frame(derecha, bg=F)           # el Chat: lo construye el panel dentro de esta vista
        if callable(self._panel_terminal):
            try:
                self.chat = self._panel_terminal(self.vista_chat)
                if self.chat is not None:
                    self.chat.al_mensaje = self._mensaje_nuevo
            except Exception as error:
                print(f"[ENTORNO] Chat no disponible: {error}")
                self.chat = None
        self.vista_cola = None
        if self.audio is not None:
            from interfaz.musica import VistaCola
            self.vista_cola = VistaCola(tk, derecha, self.t, self.fuente, self.audio)
        self.lista.bind("<<TreeviewSelect>>", self._seleccion_lista)
        self.lista.bind("<Double-1>", self._doble_clic)
        self.lista.bind("<Return>", self._doble_clic)
        self.lista.bind("<Alt-Return>", lambda e: self._propiedades())
        self.lista.bind("<BackSpace>", lambda e: self.subir())
        self.lista.bind("<F2>", lambda e: self._renombrar())
        self.lista.bind("<Delete>", lambda e: self._eliminar())
        self.lista.bind("<Control-x>", lambda e: self._cortar())
        self.lista.bind("<Control-c>", lambda e: self._copiar())
        self.lista.bind("<Control-v>", lambda e: self._pegar())
        self.lista.bind("<Control-a>", self._seleccionar_todo)
        self.lista.bind("<Control-n>", lambda e: self._nueva_carpeta())
        self.lista.bind("<Control-N>", lambda e: self._nueva_carpeta())
        self.lista.bind("<Button-3>", self._menu_contextual)
        self.lista.bind("<KeyPress>", self._teclear)
        for widget in (self.lista, self.caja_buscar, self.lienzo_tarjetas):  # (el Chat tiene sus propias teclas)
            widget.bind("<F5>", lambda e: self.recargar())
            widget.bind("<Alt-Up>", lambda e: self.subir())
            widget.bind("<Alt-Home>", lambda e: self.ir(None))
            widget.bind("<Control-f>", lambda e: self._enfocar_seleccionando(self.caja_buscar))

        self.menu = tk.Menu(v, tearoff=0, bg=F, fg=V, activebackground=VO, activeforeground=V,
                            font=self.fuente, bd=1, relief="flat")
        for entrada in (("Abrir", self._doble_clic, "Intro"), ("Cortar", self._cortar, "Ctrl+X"),
                                       ("Copiar", self._copiar, "Ctrl+C"), ("Pegar", self._pegar, "Ctrl+V"),
                                       ("Copiar ruta", self._copiar_ruta, ""), None,
                                       ("Nueva carpeta", self._nueva_carpeta, "Ctrl+N"),
                                       ("Cambiar nombre", self._renombrar, "F2"),
                                       ("Eliminar", self._eliminar, "Supr"), None,
                                       ("Propiedades", self._propiedades, "Alt+Intro"), None,
                                       ("Actualizar", self.recargar, "F5")):
            if entrada is None:
                self.menu.add_separator()
            else:
                etiqueta, orden, atajo = entrada
                self.menu.add_command(label=etiqueta, command=orden, accelerator=atajo)

    def _enfocar(self, widget):
        widget.focus_set()
        return "break"

    def _enfocar_seleccionando(self, entrada):
        entrada.focus_set()
        entrada.select_range(0, "end")
        return "break"

    # ------------------------------------------------------------ barra de navegación
    def _carpeta_biblioteca(self):
        """La primera carpeta de Archivos de MILLER que pertenece a la sección «Biblioteca musical»."""
        pendientes = [ex.raiz_de(self.base, "archivos")]
        while pendientes:
            carpeta = pendientes.pop(0)
            if ex.seccion_de(self.base, carpeta) == "Biblioteca musical":
                return carpeta
            pendientes += [s["ruta"] for s in ex.subcarpetas(carpeta, self.base)]
        return None

    def _carpeta_papelera(self):
        return self.base / "datos" / "papelera_explorador"

    def _ir_biblioteca(self):
        carpeta = self._carpeta_biblioteca()
        if carpeta is None:
            self._avisar("Negativo. No encuentro la carpeta de la biblioteca musical, señor.")
            return
        self._modo_descarga = self._modo_cola = self._modo_papelera = self._modo_chat = False
        self.ir(carpeta, forzar=True)
        self._marcar_boton()

    def _ir_papelera(self):
        """La PAPELERA ocupa la zona de las tarjetas: lo borrado, con DEVOLVER y BORRAR (este siempre pregunta)."""
        self._modo_descarga = self._modo_cola = self._modo_chat = False
        self._modo_papelera = True
        self._colocar_vistas()
        self._marcar_boton()
        self.vista_papelera.al_mostrar()

    def ir_chat(self):
        """El Chat ocupa la zona derecha: la conversación con MILLER y la caja para escribirle (con el cursor puesto)."""
        if self.chat is None:
            return
        self._modo_chat = True
        self._modo_descarga = self._modo_cola = self._modo_papelera = False
        self._colocar_vistas()
        self._marcar_boton()
        if "chat" in self.botones_nav:
            self.botones_nav["chat"].avisar(False)
        self.chat._bajar()
        self.ventana.after_idle(self.chat.enfocar)

    _ir_chat = ir_chat

    def _mensaje_nuevo(self, clase):
        """Llegó un mensaje al Chat: si no se está mirando, un punto verde en «Chat» lo avisa."""
        mirando = self._modo_chat
        try:
            mirando = mirando and self.vista_chat.winfo_ismapped()
        except Exception:
            pass
        if not mirando and clase != "usted" and "chat" in self.botones_nav:
            self.botones_nav["chat"].avisar(True)

    def _marcar_boton(self):
        """Resalta la vista en la que se está."""
        activo = ("chat" if self._modo_chat else "descargar" if self._modo_descarga else
                  "papelera" if self._modo_papelera else None)
        if activo is None and self.actual is not None:
            if ex.dentro_de(self._carpeta_papelera(), self.actual):
                activo = "papelera"
            elif ex.seccion_de(self.base, self.actual) == "Biblioteca musical":
                activo = "biblioteca"
        for clave, b in self.botones_nav.items():
            b.marcar(clave == activo)

    # ------------------------------------------------------------ navegación
    def ir(self, ruta, registrar=True, forzar=False):
        """ruta None = la raíz de MILLER (sus dos discos). Ir a la misma carpeta no hace nada salvo forzar."""
        if ruta is not None:
            ruta = Path(ruta).resolve()
            if not ex.dentro_de(self.base, ruta) or not ex.navegable(self.base, ruta):
                self._avisar("Negativo. Esa carpeta no pertenece a MILLER, señor.")
                return
        if ruta == self.actual and not forzar:
            return
        if ruta != self.actual:
            self._modo_descarga = self._modo_papelera = False     # otra carpeta: esas vistas se cierran y se ve la lista
        self.actual = ruta
        if registrar and self.buscar_var.get():
            self.buscar_var.set("")               # como el Explorador: la búsqueda se limpia al cambiar de carpeta
        self._llenar_lista()
        self._marcar_boton()

    def subir(self):
        self.ir(ex.subir(self.base, self.actual))

    def recargar(self):
        """Vuelve a leer la carpeta."""
        self.ir(self.actual, registrar=False, forzar=True)

    # ------------------------------------------------------------ contenido
    def _llenar_lista(self):
        if self.actual is None:
            self._todas = ex.unidades(self.base)
        else:
            self._todas = ex.listar(self.actual, self.base)
        self._mostrar_entradas()

    def _buscar_pronto(self, *_):
        if self.buscar_var.get().strip() and (self._modo_chat or self._modo_descarga or self._modo_papelera):
            self._ir_biblioteca()                         # buscar es buscar en la biblioteca: se pasa a ella
        if self._busqueda is not None:
            self.ventana.after_cancel(self._busqueda)
        self._busqueda = self.ventana.after(ESPERA_BUSCAR_MS, self._mostrar_entradas)

    def _buscar_ya(self, _evento=None):
        """Intro en Buscar: filtra sin esperar y pasa a los resultados."""
        self._mostrar_entradas()
        return self._enfocar(self.lienzo_tarjetas if self._modo_tarjetas else self.lista)

    def _mostrar_entradas(self):
        """Ordena y filtra lo que ya se leyó. Buscar y ordenar no vuelven a leer el disco."""
        if self._busqueda is not None:
            self.ventana.after_cancel(self._busqueda)
            self._busqueda = None
        self.lista.delete(*self.lista.get_children())
        clave, descendente = self._orden
        buscado = self.buscar_var.get().strip().lower()
        otra_busqueda = buscado != self.__dict__.get("_buscado", "")
        self._buscado = buscado
        self._entradas = ex.filtrar(ex.ordenar(self._todas, clave, descendente), self.buscar_var.get())
        for indice, e in enumerate(() if self._es_biblioteca() else self._entradas):   # la biblioteca se ve en tarjetas
            tipo = e["tipo"]
            if e["protegida"]:
                tipo += " · protegida"
            elif e["solo_lectura"]:
                tipo += " · solo lectura"
            gris = bool(e["protegida"] or e["solo_lectura"])
            self.lista.insert("", "end", iid=str(indice), tags=("gris",) if gris else (), values=(
                e["nombre"], tipo, ex.tamano_legible(e["tamano"]), e["modificado"]))
        self._pintar_resumen()
        self._titulos_columnas()
        self._aplicar_vista()
        if otra_busqueda:
            self._ir_arriba()

    def _ir_arriba(self):
        """Al buscar (o borrar la búsqueda), los resultados se ven desde arriba: la canción buscada sale la primera y a la
        vista, aunque antes se estuviera muy abajo en la biblioteca."""
        def subir():
            try:
                self.interior_tarjetas.update_idletasks()
                self.lienzo_tarjetas.zona._ajustar()
                self.lienzo_tarjetas.yview_moveto(0)
                hijos = self.lista.get_children()
                if hijos:
                    self.lista.see(hijos[0])
                    self.lista.yview_moveto(0)
            except Exception:                             # la vista se cerró entretanto
                pass
        subir()
        self.ventana.after_idle(subir)                    # y otra vez cuando Tk ya ha medido las tarjetas recolocadas

    def _pintar_resumen(self):
        if self.actual is None:
            cuenta = f"{len(self._todas)} discos"
        else:
            cuenta = ex.resumen(self._entradas)
        if self.buscar_var.get().strip():
            cuenta = f"coinciden {len(self._entradas)} de {len(self._todas)}  ·  {cuenta}"
        self.resumen.configure(text=f"{ex.direccion(self.base, self.actual)}  ·  {cuenta}")

    def _ordenar_por(self, clave):
        actual, descendente = self._orden
        self._orden = (clave, (not descendente) if actual == clave else False)
        self._mostrar_entradas()

    def _titulos_columnas(self):
        for clave, titulo in self._titulos_base.items():
            if clave == self._orden[0]:
                titulo += " ▼" if self._orden[1] else " ▲"
            self.lista.heading(clave, text=titulo)

    def _seleccionadas(self):
        if self._modo_tarjetas:
            return [e for e in self._entradas if str(e["ruta"]) in self._sel_rutas]
        return [self._entradas[int(i)] for i in self.lista.selection()
                if i.isdigit() and int(i) < len(self._entradas)]

    def _seleccion_lista(self, _evento=None):
        sel = self._seleccionadas()
        if not sel:
            self._estado("")
            return
        if len(sel) == 1:
            e = sel[0]
            texto = f"{e['nombre']}  ·  {e['tipo']}"
            if not e["carpeta"]:
                texto += f"  ·  {ex.tamano_exacto(e['tamano'])}"
        else:
            total = sum(e["tamano"] or 0 for e in sel if not e["carpeta"])
            texto = f"{len(sel)} elementos seleccionados  ·  {ex.tamano_exacto(total)} en archivos"
        self._estado(texto)

    def _seleccionar_todo(self, _evento=None):
        if self._modo_tarjetas:
            self._sel_rutas = {str(e["ruta"]) for e in self._entradas}
            self._pintar_seleccion()
            self._seleccion_lista()
            return "break"
        self.lista.selection_set(self.lista.get_children())
        return "break"

    def _doble_clic(self, _evento=None):
        sel = self._seleccionadas()
        if len(sel) != 1:
            if sel:
                self._avisar("Negativo. Seleccione un solo elemento para abrirlo, señor.")
            return "break"
        e = sel[0]
        if e["carpeta"]:
            self.ir(e["ruta"])
        else:
            self.abrir(e)
        return "break"

    def _teclear(self, evento):
        """Escribir letras salta al primer elemento cuyo nombre empieza por lo escrito (como el Explorador)."""
        if not evento.char or len(evento.char) != 1 or not evento.char.isprintable() or evento.state & 0x0C:
            return None
        ahora = time.monotonic()
        self._buffer = (self._buffer if ahora - self._buffer_t < 1.0 else "") + evento.char.lower()
        self._buffer_t = ahora
        for i, e in enumerate(self._entradas):
            if e["nombre"].lower().startswith(self._buffer):
                self.lista.selection_set(str(i))
                self.lista.focus(str(i))
                self.lista.see(str(i))
                break
        return "break"

    def _menu_contextual(self, evento):
        if evento.widget is self.lista:
            fila = self.lista.identify_row(evento.y)
            if fila and fila not in self.lista.selection():
                self.lista.selection_set(fila)
            if fila:
                self.lista.focus(fila)
        self._abrir_menu(evento)

    def _abrir_menu(self, evento):
        """Menú contextual con las opciones que valen para la selección actual."""
        hay = bool(self._seleccionadas())
        for etiqueta in ("Abrir", "Cortar", "Copiar", "Cambiar nombre", "Eliminar", "Propiedades"):
            self.menu.entryconfigure(etiqueta, state="normal" if hay else "disabled")
        self.menu.entryconfigure("Pegar", state="normal" if self._portapapeles and self.actual is not None
                                 else "disabled")
        try:
            self.menu.tk_popup(evento.x_root, evento.y_root)
        finally:
            self.menu.grab_release()

    def _copiar_ruta(self):
        sel = self._seleccionadas()
        ruta = sel[0]["ruta"] if len(sel) == 1 else self.actual
        texto = ex.direccion(self.base, ruta)
        self.ventana.clipboard_clear()
        self.ventana.clipboard_append(texto)
        self._avisar(f"Afirmativo. Ruta copiada: {texto}, señor.")

    def abrir(self, entrada):
        ok, motivo = ex.abrir_permitido(self.base, entrada["ruta"])
        if not ok:
            self._avisar(motivo)
            return
        try:
            abrir_con_su_programa(entrada["ruta"])
            self._avisar(f"Afirmativo. Abriendo {entrada['nombre']}, señor.")
        except OSError as error:
            self._avisar(f"Negativo. No pude abrir {entrada['nombre']}: {error}, señor.")

    def _avisar(self, texto):
        """Resultado de una acción: se ve en la barra de estado y se escribe en el Chat."""
        self._estado(texto)
        if callable(self._informar):
            self._informar(texto)

    def _estado(self, texto):
        self.estado.configure(text=texto)

    # ------------------------------------------------------------ biblioteca musical: tarjetas
    def _construir_descargas(self, derecha):
        """DESCARGAR MÚSICA: la vista de tres espacios ocupa la zona de las tarjetas (ver _colocar_vistas)."""
        if self._gestor_descargas is None:
            return
        from interfaz.musica import VistaDescarga
        self.vista_descarga = VistaDescarga(derecha, self._gestor_descargas, self.t, self.fuente)

    def _ir_descargas(self):
        """DESCARGAR MÚSICA ocupa la zona de las tarjetas: tres espacios, la cola y OK o REINTENTAR en los fallos."""
        if self.vista_descarga is None:
            return
        self._modo_descarga = True
        self._modo_cola = self._modo_papelera = self._modo_chat = False
        self._colocar_vistas()
        self._marcar_boton()
        self.vista_descarga.al_mostrar()

    def _construir_tarjetas(self, derecha):
        """Vista de tarjetas (una por canción). Ocupa el mismo sitio que la lista; _aplicar_vista la muestra."""
        zona = ZonaDesplazable(derecha, self.t)
        self.vista_tarjetas, self.lienzo_tarjetas, self.interior_tarjetas = zona.marco, zona.lienzo, zona.interior
        self.lienzo_tarjetas.bind("<Button-1>", lambda e: self._sin_seleccion())
        self.lienzo_tarjetas.bind("<Button-3>", self._abrir_menu)
        for tecla, orden in (("<Delete>", lambda e: self._eliminar()), ("<Return>", lambda e: self._doble_clic()),
                             ("<Control-c>", lambda e: self._copiar()), ("<Control-x>", lambda e: self._cortar()),
                             ("<Control-v>", lambda e: self._pegar()), ("<Control-a>", self._seleccionar_todo),
                             ("<F2>", lambda e: self._renombrar())):
            self.lienzo_tarjetas.bind(tecla, orden)

    def _es_cancion(self, e):
        return (not e["carpeta"]) and ex.categoria_de(e["nombre"]) == "Biblioteca musical"

    def _es_biblioteca(self):
        return self.audio is not None and self.actual is not None \
            and ex.seccion_de(self.base, self.actual) == "Biblioteca musical"

    def _aplicar_vista(self):
        """En «Biblioteca musical» se ven tarjetas; en el resto de carpetas, la lista de siempre."""
        tarjetas = self._es_biblioteca()
        if tarjetas != self._modo_tarjetas:
            self._modo_tarjetas = tarjetas
            self._orden_tarjetas = None
        self._colocar_vistas()
        self._actualizar_franja()
        if self._modo_papelera:
            self.vista_papelera.refrescar()
        elif tarjetas and not self._modo_cola and not self._modo_descarga and not self._modo_chat:
            self._pintar_tarjetas()

    def _franja_visible(self):
        return (not self._modo_descarga and not self._modo_papelera and not self._modo_chat and self.vista_cola is not None
                and (self._es_biblioteca() or self._modo_cola))

    def _colocar_vistas(self):
        """La derecha es un solo sitio: arriba la franja de la biblioteca (cuando toca) y debajo UNA vista."""
        if self._modo_chat and self.chat is not None:
            vista = self.vista_chat
        elif self._modo_descarga and self.vista_descarga is not None:
            vista = self.vista_descarga.marco
        elif self._modo_papelera:
            vista = self.vista_papelera.marco
        elif self._modo_cola and self.vista_cola is not None:
            vista = self.vista_cola.marco
        else:
            vista = self.vista_tarjetas if self._modo_tarjetas else self.vista_lista
        colocado = (self._franja_visible(), vista)
        if colocado == self._colocado:
            return                                    # ya está así: no se quita y se pone para nada
        anterior, self._colocado = self._colocado, colocado
        contenedor = self.vista_lista.master
        for pieza in contenedor.pack_slaves():
            pieza.pack_forget()
        if colocado[0]:
            self.franja_biblioteca.pack(side="top", fill="x", pady=(0, 2))
        vista.pack(side="left", fill="both", expand=True)
        if anterior is not None and anterior[1] is not vista:   # cambio de vista (no la primera vez): animado
            _tema.barrido(contenedor, 1)

    def _actualizar_franja(self):
        """El botón COLA queda fijo y activo mientras haya canciones en cola (o la cola esté abierta, para cerrarla)."""
        if self.vista_cola is None or self.audio is None:
            return
        try:
            n = len(self.audio.estado_visible()["cola"])
        except Exception:
            n = 0
        activo = bool(n) or self._modo_cola
        self.boton_cola.configure(text=f"Cola ({n})",
                                  bg=self.t["VERDE"] if activo else self.t["VERDE_OSCURO"],
                                  fg=self.t["FONDO"] if activo else self.t["GRIS"],
                                  activebackground=self.t["VERDE"], activeforeground=self.t["FONDO"],
                                  relief="sunken" if self._modo_cola else "flat",
                                  state="normal" if activo else "disabled")
        self._n_cola = n
        self.titulo_franja.configure(text=self._texto_titulo())

    def _texto_titulo(self):
        """«Biblioteca musical · 1234 canciones»: el total de la biblioteca, siempre, aunque se navegue por otra carpeta.
        Las canciones en cola ya salen en el botón Cola."""
        if self._total_canciones is None:
            return "Biblioteca musical"
        n = self._total_canciones
        return f"Biblioteca musical · {n} {'canción' if n == 1 else 'canciones'}"

    def _refrescar_total(self, forzar=False):
        """Cuenta las canciones de la Biblioteca musical (las de audios que la sección enseña) como mucho cada tres
        segundos. La sección es una vista, no una carpeta: se cuenta en audios."""
        ahora = time.monotonic()
        if not forzar and ahora - self._total_t < 3.0:
            return
        self._total_t = ahora
        total = self._contar_canciones()
        if total is not None and total != self._total_canciones:
            self._total_canciones = total
            self.titulo_franja.configure(text=self._texto_titulo())

    def _contar_canciones(self):
        try:
            with os.scandir(ex.raiz_de(self.base, "archivos")) as iterador:
                return sum(1 for e in iterador if e.is_file(follow_symlinks=False)
                           and ex.categoria_de(e.name) == "Biblioteca musical")
        except OSError:
            return None

    def refrescar_cola(self):
        """Lo llama la orden al terminar (o la voz): repinta lo real. Sin esperar al siguiente ciclo."""
        self._firma_audio = None
        self._repintar_audio()

    def _repintar_audio(self):
        """Repinta la franja COLA y la vista activa con lo que se ve: lo previsto si hay órdenes en curso, si no lo real.
        Si la cola abierta se queda vacía, se cierra sola."""
        if self.audio is None:
            return
        if self._modo_cola and not self.audio.estado_visible()["cola"]:
            self._modo_cola = False
            self._orden_tarjetas = None
            self._colocar_vistas()
        self._actualizar_franja()
        if self._modo_cola:
            self._pintar_cola()
        elif self._modo_tarjetas:
            self._pintar_tarjetas()

    def _alternar_cola_vista(self, _evento=None):
        """El botón COLA de la biblioteca abre y cierra la cola de reproducción."""
        if self.vista_cola is None:
            self._avisar("Negativo. La cola solo está disponible con el reproductor, señor.")
            return
        self._modo_cola = not self._modo_cola
        if self._modo_cola:
            self._pintar_cola()
        else:
            self._orden_tarjetas = None           # al volver, las tarjetas se repintan enteras
            self._firma_audio = None
        self._colocar_vistas()
        self._actualizar_franja()
        if not self._modo_cola and self._modo_tarjetas:
            self._pintar_tarjetas()

    def _pintar_cola(self):
        if self.vista_cola is None or self.audio is None:
            return
        foto = self.audio.instantanea()
        self.vista_cola.pintar(self.audio.estado_visible()["cola"], foto["nombre"], pausada=foto["pausada"])
        self._firma_audio = self.audio.firma()

    def _pintar_tarjetas(self):
        """Las tarjetas se crean una vez y se guardan en caché (una por archivo). Al cambiar la cola o lo que suena
        solo se actualiza su texto; al buscar u ordenar solo se recolocan. Crear una es lo caro: las primeras salen
        al instante y el resto entra a ratos (_crear_pendientes), así la ventana nunca se congela."""
        foto = self.audio.instantanea()          # una sola lectura de la cola para todas las tarjetas
        cache = self._tarjetas_cache
        en_disco = {str(e["ruta"]) for e in self._todas}
        for ruta in [r for r in cache if r not in en_disco]:   # solo si la canción ya no está, no por filtrar
            cache.pop(ruta).destroy()
        marcos, pendientes = [], []
        for i, e in enumerate(self._entradas):
            if i >= PRIMERAS_TARJETAS and str(e["ruta"]) not in cache:
                pendientes = self._entradas[i:]
                break
            marcos.append((str(e["ruta"]), self._tarjeta(e, foto)))
        rutas = [ruta for ruta, _marco in marcos]
        if rutas != self._orden_tarjetas:          # solo si cambió el orden o entró/salió alguna canción
            for marco in self.interior_tarjetas.pack_slaves():
                marco.pack_forget()
            for _ruta, marco in marcos:
                marco.pack(fill="x", padx=3, pady=2)
            self._orden_tarjetas = rutas
        self._marcos = marcos
        self._pendientes = pendientes
        if pendientes and self._creando is None:
            self._creando = self.ventana.after(10, self._crear_pendientes)
        self._firma_audio = self.audio.firma()

    def _tarjeta(self, e, foto):
        """La tarjeta de una entrada: la de la caché puesta al día, o una nueva."""
        ruta = str(e["ruta"])
        info, seleccionada = self._info_tarjeta(e, foto), ruta in self._sel_rutas
        marco = self._tarjetas_cache.get(ruta)
        if marco is None:
            marco = crear_tarjeta(self.tk, self.interior_tarjetas, e, info, self.t, self.fuente,
                                          self._acciones_de(e), seleccionada=seleccionada)
            self._tarjetas_cache[ruta] = marco
            if not e.get("carpeta"):
                self._pedir_caratula(e["ruta"], marco)
        elif actualizar_tarjeta(marco, info, seleccionada):
            self._transicion_cola(marco)
        return marco

    def _servicio_caratulas(self):
        if self._caratulas is None:
            ffmpeg = buscar_ffmpeg(configuracion.SUPERVISOR_FFMPEG, configuracion.RUTA_MODELOS)
            self._caratulas = Caratulas(self.base / "datos" / "cache" / "caratulas", ffmpeg,
                                        internet=getattr(configuracion, "TARJETA_CARATULA_INTERNET", True),
                                        tam=getattr(configuracion, "TARJETA_CARATULA", 56))
        return self._caratulas

    def _pedir_caratula(self, ruta, marco):
        """La carátula de una tarjeta: al momento si ya se conoce; si no, la trae otro hilo y la pinta _tick."""
        try:
            png = self._servicio_caratulas().pedir(ruta, lambda r, png: self._caratulas_listas.put((str(r), png)))
        except Exception as error:
            print(f"[ENTORNO] Carátula: {error}")
            return
        if png:
            marco.poner_caratula(png)

    def _tick_caratulas(self):
        for _ in range(12):                             # unas pocas por vuelta: la ventana no se nota
            try:
                ruta, png = self._caratulas_listas.get_nowait()
            except queue.Empty:
                return
            marco = self._tarjetas_cache.get(ruta)
            if marco is not None and png:
                marco.poner_caratula(png)

    def _crear_pendientes(self):
        """Un rato corto creando las tarjetas que faltan, y se cede el turno a la ventana."""
        self._creando = None
        if not self._modo_tarjetas:
            self._pendientes, self._orden_tarjetas = [], None
            return
        foto, fin = self.audio.instantanea(), time.perf_counter() + PRESUPUESTO_S
        hechas = 0
        for e in self._pendientes:
            marco = self._tarjeta(e, foto)
            marco.pack(fill="x", padx=3, pady=2)
            self._marcos.append((str(e["ruta"]), marco))
            self._orden_tarjetas.append(str(e["ruta"]))
            hechas += 1
            if time.perf_counter() > fin:
                break
        self._pendientes = self._pendientes[hechas:]
        if self._pendientes:
            self._creando = self.ventana.after(10, self._crear_pendientes)

    def _transicion_cola(self, marco, pasos=8):
        """Al entrar o salir de la cola, el botón se enciende en ámbar y vuelve a su color poco a poco."""
        boton = getattr(marco, "partes", {}).get("cola")
        if boton is None:
            return
        ambar, base = self.t.get("AMBAR", self.t["VERDE"]), self.t["VERDE_OSCURO"]

        def paso(n=0):
            try:
                boton.configure(bg=mezclar(ambar, base, n / pasos))
                if n < pasos:
                    self.ventana.after(40, lambda: paso(n + 1))
            except self.tk.TclError:
                pass                                  # la tarjeta ya no existe

        paso(0)

    def _info_tarjeta(self, e, foto=None):
        return self.audio.info_de(e["ruta"], foto)

    def _acciones_de(self, entrada):
        """Lo que hace cada botón y cada gesto de la tarjeta. Las canciones pasan por el supervisor."""
        ruta = entrada["ruta"]

        def reproducir(_e=None):
            self.audio.reproducir(ruta)

        def cola(_e=None):
            self.audio.alternar_cola(ruta)

        def me_gusta(_e, activo):
            self.audio.marcar_gusto(ruta, 1 if activo else 0)
            return activo

        def papelera(_e=None):
            self._seleccion_unica(entrada)
            self._eliminar()

        def abrir(_e=None):
            self.ir(ruta)

        def doble(_e=None):
            if entrada["carpeta"]:
                self.ir(ruta)
            else:
                self.audio.reproducir(ruta)

        def seleccionar(evento, _e=None):
            self._seleccionar_tarjeta(entrada, evento)

        def menu(evento, _e=None):
            if str(ruta) not in self._sel_rutas:
                self._seleccionar_tarjeta(entrada)
            self._abrir_menu(evento)

        return {"reproducir": reproducir, "cola": cola, "me_gusta": me_gusta, "papelera": papelera,
                "abrir": abrir, "doble": doble, "seleccionar": seleccionar, "menu": menu}

    def _seleccionar_tarjeta(self, entrada, evento=None):
        """Clic = solo esta; Ctrl = añadir o quitar; Mayús = rango desde la última marcada."""
        self.lienzo_tarjetas.focus_set()
        ruta = str(entrada["ruta"])
        estado = getattr(evento, "state", 0) or 0
        orden = [str(x["ruta"]) for x in self._entradas]
        if (estado & 0x0001) and self._ancla_ruta in orden and ruta in orden:
            a, b = sorted((orden.index(self._ancla_ruta), orden.index(ruta)))
            self._sel_rutas = set(orden[a:b + 1])
        elif estado & 0x0004:
            self._sel_rutas ^= {ruta}
            self._ancla_ruta = ruta
        else:
            self._sel_rutas = {ruta}
            self._ancla_ruta = ruta
        self._pintar_seleccion()
        self._seleccion_lista()

    def _seleccion_unica(self, entrada):
        self._sel_rutas = {str(entrada["ruta"])}
        self._ancla_ruta = str(entrada["ruta"])
        self._pintar_seleccion()

    def _sin_seleccion(self):
        self.lienzo_tarjetas.focus_set()
        self._sel_rutas, self._ancla_ruta = set(), None
        self._pintar_seleccion()
        self._seleccion_lista()

    def _pintar_seleccion(self):
        V, VO = self.t["VERDE"], self.t["VERDE_OSCURO"]
        for ruta, marco in self._marcos:
            try:
                marco.configure(highlightbackground=V if ruta in self._sel_rutas else VO)
            except self.tk.TclError:
                pass                                  # la tarjeta ya no existe (la lista se rehízo)

    # ------------------------------------------------------------ trabajo en otro hilo
    def _en_hilo(self, etiqueta, trabajo, despues):
        """Corre «trabajo» en un hilo aparte. Cuando termina, «despues(resultado, error)» se llama desde la ventana."""
        if self._tarea is not None:
            self._avisar("Negativo. Espere, hay otra operación en curso, señor.")
            return False
        tarea = {"hecho": False, "resultado": None, "error": None, "despues": despues}

        def correr():
            try:
                tarea["resultado"] = trabajo()
            except Exception as error:
                tarea["error"] = error
            tarea["hecho"] = True
        self._tarea = tarea
        self._avisar(f"En curso: {etiqueta}…")
        en_hilo(correr)
        return True

    # ------------------------------------------------------------ modificar
    def _nueva_carpeta(self):
        if self.actual is None:
            self._avisar("Negativo. Entre primero en un disco para crear una carpeta, señor.")
            return
        ok, motivo = ex.puede_crear_en(self.base, self.actual)
        if not ok:
            self._avisar(motivo)
            return
        carpeta = self.actual

        def crear(nombre):
            """Un texto devuelto es un error: se ve en el diálogo, que sigue abierto para corregirlo."""
            ok, limpio = ex.nombre_valido(nombre)
            if not ok:
                return limpio
            if (carpeta / limpio).exists():
                return "Negativo. Ya existe algo con ese nombre, señor."
            try:
                (carpeta / limpio).mkdir()
            except OSError as error:
                return f"Negativo. No pude crear la carpeta: {error}, señor."
            self.recargar()
            self._avisar(f"Afirmativo. Carpeta creada: {limpio}, señor.")
        self.dialogo.pedir_texto("Nueva carpeta", "Nombre de la carpeta:", ex.nombre_nueva_carpeta(carpeta), crear)

    def _renombrar(self):
        sel = self._seleccionadas()
        if len(sel) != 1:
            self._avisar("Negativo. Seleccione un solo elemento para renombrarlo, señor.")
            return
        e = sel[0]
        ok, motivo = ex.modificable(self.base, e["ruta"])
        if not ok:
            self._avisar(motivo)
            return
        if ex.en_uso_bajo(e["ruta"], self._en_uso()):
            self._avisar("Negativo. Esa canción está sonando o en la cola: no se renombra, señor.")
            return

        def renombrar(nuevo):
            ok, limpio = ex.nombre_valido(nuevo)
            if not ok:
                return limpio
            if limpio == e["nombre"]:
                return None
            if ex.en_uso_bajo(e["ruta"], self._en_uso()):        # pudo empezar a sonar con la pregunta abierta
                return "Negativo. Esa canción está sonando o en la cola: no se renombra, señor."
            destino = e["ruta"].with_name(limpio)
            if destino.exists() and destino.name.lower() != e["nombre"].lower():
                return "Negativo. Ya existe algo con ese nombre, señor."
            try:
                e["ruta"].rename(destino)
                supervisor = getattr(getattr(self.audio, "comandos", None), "supervisor", None)
                if supervisor is not None and self._es_cancion(e):
                    supervisor.respetar_nombre(destino.name)       # lo eligió usted: el supervisor no lo cambia
            except OSError as error:
                return f"Negativo. No pude cambiar el nombre: {error}, señor."
            self.recargar()
            self._avisar(f"Afirmativo. Nombre cambiado a {limpio}, señor.")
        self.dialogo.pedir_texto("Cambiar nombre", "Nombre nuevo:", e["nombre"], renombrar)

    def _eliminar(self):
        sel = self._seleccionadas()
        if not sel:
            self._avisar("Negativo. Seleccione primero un elemento, señor.")
            return
        for e in sel:
            ok, motivo = ex.modificable(self.base, e["ruta"])
            if not ok:
                self._avisar(motivo)
                return
            if ex.en_uso_bajo(e["ruta"], self._en_uso()):
                self._avisar(f"Negativo. {e['nombre']} está sonando o en la cola: no se borra, señor.")
                return
        canciones = [e for e in sel if self._es_cancion(e)]
        otros = [e for e in sel if not self._es_cancion(e)]
        if canciones and self.audio is None:
            self._avisar("Negativo. Las canciones solo se borran con el supervisor de MILLER, señor.")
            return
        aviso = ""
        if any(ex.vista_de(self.base, e["ruta"]) == "programa" for e in otros):
            aviso = "Es parte del programa: MILLER podría no arrancar sin ello. "
        nombres = ", ".join(e["nombre"] for e in sel[:3]) + (" y más" if len(sel) > 3 else "")
        if not otros:
            pregunta = (f"¿Mandar a la papelera de MILLER: {nombres}? "
                        "El supervisor la guarda y se puede restaurar.")
        elif canciones:
            pregunta = (f"{aviso}¿Mandar a la papelera de MILLER las canciones y a la papelera del explorador "
                        f"el resto: {nombres}? Se puede devolver desde PAPELERA.")
        else:
            pregunta = (f"{aviso}¿Mover a la papelera del explorador: {nombres}? "
                        "Se puede devolver desde PAPELERA.")
        self.dialogo.confirmar("Eliminar", pregunta, lambda: self._mover_a_papelera(sel, canciones, otros), "ELIMINAR")

    def _mover_a_papelera(self, sel, canciones, otros):
        ocupada = next((e for e in sel if ex.en_uso_bajo(e["ruta"], self._en_uso())), None)
        if ocupada is not None:                       # pudo empezar a sonar con la pregunta abierta
            self._avisar(f"Negativo. {ocupada['nombre']} está sonando o en la cola: no se borra, señor.")
            return
        base, audio = self.base, self.audio

        def trabajo():
            ahora = datetime.now()
            respuestas = [audio.texto_papelera(e["ruta"]) for e in canciones]
            for e in otros:
                destino = ex.destino_papelera(base, e["ruta"], ahora)
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(e["ruta"]), str(destino))
                ex.anotar_origen(base, destino, e["ruta"])
            return respuestas, len(otros)

        def despues(resultado, error):
            if error:
                self._avisar(f"Negativo. No pude mover a la papelera: {error}, señor.")
            else:
                respuestas, cuantos = resultado
                for texto in respuestas:
                    audio.informar_texto(texto)       # la respuesta queda en la terminal, como una orden de voz
                if cuantos:
                    audio.cuidar_papelera() if audio is not None else None
                    self._avisar(f"Afirmativo. {'1 archivo' if cuantos == 1 else f'{cuantos} archivos'} a la papelera. El supervisor lo cuida, señor.")
                elif respuestas:
                    self._avisar("Afirmativo. Canciones enviadas a la papelera de MILLER, señor.")
            self.recargar()
        self._en_hilo("Eliminando", trabajo, despues)

    def _copiar(self):
        self._llevar(cortar=False)

    def _cortar(self):
        self._llevar(cortar=True)

    def _llevar(self, cortar):
        sel = self._seleccionadas()
        if not sel:
            self._avisar("Negativo. Seleccione primero un elemento, señor.")
            return
        rutas = []
        for e in sel:
            ok, motivo = ex.copiable(self.base, e["ruta"])
            if not ok:
                self._avisar(motivo)
                return
            if cortar:
                ok, motivo = ex.modificable(self.base, e["ruta"])
                if not ok:
                    self._avisar(motivo)
                    return
                if ex.en_uso_bajo(e["ruta"], self._en_uso()):
                    self._avisar(f"Negativo. {e['nombre']} está sonando o en la cola: no se corta, señor.")
                    return
            rutas.append(e["ruta"])
        self._portapapeles = ("cortar" if cortar else "copiar", rutas)
        self._avisar(f"Afirmativo. {'Cortado' if cortar else 'Copiado'}: {len(rutas)} elemento(s). Pegue con Ctrl+V, señor.")

    def _pegar(self):
        if self._portapapeles is None:
            self._avisar("Negativo. No hay nada copiado ni cortado, señor.")
            return
        destino = self.actual
        if destino is None:
            self._avisar("Negativo. Entre primero en un disco para pegar, señor.")
            return
        ok, motivo = ex.puede_crear_en(self.base, destino)
        if not ok:
            self._avisar(motivo)
            return
        modo, rutas = self._portapapeles
        for r in rutas:
            if not r.exists() and not r.is_symlink():
                self._portapapeles = None
                self._avisar(f"Negativo. Ya no existe {r.name}, señor.")
                return
            if r.is_dir() and ex.dentro_de(r, destino):
                self._avisar("Negativo. No puedo pegar una carpeta dentro de sí misma, señor.")
                return
            if modo == "cortar":
                ok, motivo = ex.modificable(self.base, r)
                if not ok or ex.en_uso_bajo(r, self._en_uso()):
                    self._avisar(motivo if not ok else f"Negativo. {r.name} está sonando o en la cola, señor.")
                    return

        def trabajo():
            hechos = 0
            for r in rutas:
                if not r.exists() or (modo == "cortar" and r.parent == destino):
                    continue
                nombre = r.name
                if (destino / nombre).exists():
                    nombre = ex.nombre_copia(destino, r.name)
                final = destino / nombre
                if modo == "cortar":
                    shutil.move(str(r), str(final))
                elif r.is_dir():
                    shutil.copytree(str(r), str(final), ignore=_ignorar_enlaces)
                else:
                    shutil.copy2(str(r), str(final))
                hechos += 1
            return hechos

        def despues(resultado, error):
            if error:
                self._avisar(f"Negativo. No pude pegar: {error}, señor.")
            else:
                if modo == "cortar":
                    self._portapapeles = None
                self._avisar(f"Afirmativo. Pegado: {resultado} elemento(s), señor.")
            self.recargar()
        self._en_hilo("Pegando", trabajo, despues)

    # ------------------------------------------------------------ subir música desde este equipo
    def _subir_musica(self, _evento=None):
        """SUBIR MÚSICA: se marcan uno o varios archivos de este equipo (o de un USB). Antes de copiarlos los revisa el
        agente asistente (audio/ingreso.py): comprueba que sean audio, pasa a mp3 lo que MILLER no reproduce y pone el nombre."""
        if self._tarea is not None:
            self._avisar("Negativo. Espere, hay otra operación en curso, señor.")
            return
        lugares = _lugares_para_subir()
        inicio = next((Path(ruta) for nombre, ruta in lugares if nombre == "Música"), Path.home())
        self.dialogo.elegir_archivos("Subir música desde el dispositivo", self._archivos_para_subir,
                                     extensiones=CANCIONES, inicio=inicio, lugares=lugares)

    def _archivos_para_subir(self, rutas):
        """Pide confirmación con el tamaño de lo marcado; si se acepta, el agente lo pasa a la biblioteca."""
        origenes = [Path(r) for r in rutas]
        total = 0
        for ruta in origenes:
            try:
                total += ruta.stat().st_size
            except OSError:
                pass
        n = len(origenes)
        destino = ex.raiz_de(self.base, "archivos")
        self.dialogo.confirmar(
            "Subir música",
            f"Se pasarán {n} {'archivo' if n == 1 else 'archivos'} ({ex.tamano_legible(total)}) por el agente asistente: "
            "comprobará cada uno, pasará a mp3 los que MILLER no reproduce (como .m4a) y les pondrá el nombre «Artista - Canción». "
            "Las que ya existen se guardan con «copia». ¿Seguimos, señor?",
            lambda: self._ingresar_canciones(origenes, destino), accion="SUBIR")
        return None

    def _ingresar_canciones(self, origenes, destino):
        """El agente trabaja en segundo plano: enciende el robot mientras pasan las canciones y, al terminar, pide
        una revisión. Al acabar MILLER dice el resultado y la biblioteca se recarga."""
        def trabajo():
            ffmpeg = buscar_ffmpeg(configuracion.SUPERVISOR_FFMPEG, configuracion.RUTA_MODELOS)
            comandos = getattr(self.audio, "comandos", None)
            sup = getattr(comandos, "supervisor", None)
            if comandos is not None and (sup is None or not sup.esta_activo() or sup.esta_pausado()):
                comandos.activar_supervisor()                       # lo enciende o lo reanuda
                sup = getattr(comandos, "supervisor", None)
            marca = (sup.trabajo_en_curso(f"pasando {len(origenes)} canción(es) por el agente")
                     if sup is not None else contextlib.nullcontext())
            with marca:
                informe = ingreso.ingresar(origenes, destino, ffmpeg)
            if sup is not None:
                sup.escanear_ahora()                                # revisa lo que acaba de entrar, sin esperar al periodo
            return informe

        def despues(resultado, error):
            self._subiendo = False
            if error:
                self._avisar(f"Negativo, señor. No pude subir la música: {error}.")
            else:
                self._avisar(ingreso.resumen(resultado))
            self._pintar_ya()                        # lo que falte del último bloque se pinta al terminar
        self._subiendo = True
        self._en_hilo("Pasando por el agente", trabajo, despues)
        return None

    # ------------------------------------------------------------ propiedades (tamaños exactos)
    def _propiedades(self):
        sel = self._seleccionadas()
        if not sel:
            self._avisar("Negativo. Seleccione primero un elemento, señor.")
            return
        if len(sel) > 1:
            total = sum(e["tamano"] or 0 for e in sel if not e["carpeta"])
            self.dialogo.mostrar("Propiedades", f"{len(sel)} elementos\nTamaño de los archivos: {ex.tamano_exacto(total)}")
            return
        e = sel[0]
        if not e["carpeta"]:
            self._mostrar_propiedades(e, None)
            return

        def despues(resultado, error):
            if error:
                self._avisar(f"Negativo. No pude medir la carpeta: {error}, señor.")
            else:
                self._mostrar_propiedades(e, resultado)
        self._en_hilo("Midiendo la carpeta", lambda: ex.medir_carpeta(e["ruta"], self.base), despues)

    def _mostrar_propiedades(self, e, medicion):
        ruta = e["ruta"]
        try:
            st = ruta.stat()
        except OSError:
            st = None
        if e.get("unidad"):
            lineas = [f"Nombre: {e['nombre']}", f"Tipo: {e['tipo']}", "Ubicación: MILLER"]
        else:
            lineas = [f"Nombre: {e['nombre']}", f"Tipo: {e['tipo']}",
                      f"Ubicación: {ex.direccion(self.base, ruta.parent)}"]
        lineas.append(f"Ruta: {ex.direccion(self.base, ruta)}")
        if medicion is not None:
            lineas.append(f"Contiene: {medicion['archivos']} archivos y {medicion['carpetas']} carpetas")
            lineas.append(f"Tamaño total: {ex.tamano_exacto(medicion['bytes'])}")
            if medicion["errores"]:
                lineas.append(f"No se pudo leer: {medicion['errores']} elemento(s)")
        elif not e["carpeta"]:
            lineas.append(f"Tamaño: {ex.tamano_exacto(e['tamano'])}")
        if st is not None:
            lineas.append(f"Creado: {ex.fecha_legible(st.st_ctime)}")
            lineas.append(f"Modificado: {ex.fecha_legible(st.st_mtime)}")
        lineas.append(f"Permisos: {self._permiso_de(e)}")
        self.dialogo.mostrar(f"Propiedades de {e['nombre']}", "\n".join(lineas))

    def _permiso_de(self, e):
        if e["protegida"]:
            return "protegida: se ve, no se abre ni se copia"
        if e["solo_lectura"]:
            return "solo lectura (datos)"
        return "modificable"

    def _vigilar_carpeta(self):
        """Refresca sola la carpeta cuando cambia el disco: ya no hace falta el botón de recargar. Las secciones
        (Biblioteca musical…) no son carpetas de verdad: se vigila audios, de donde salen. Así una canción recién
        descargada aparece sola. Mientras se suben canciones o el agente las corrige, se pinta por bloques
        (configuracion.SUBIDA_BLOQUE canciones), no con cada archivo; al terminar, una vez más."""
        ahora = time.monotonic()
        if ahora - self._ultima_vigilancia < 1.0:
            return
        self._ultima_vigilancia = ahora
        trabajando = self._agente_trabajando()
        if not trabajando:
            self._refrescar_total()
        ruta = self.actual if self.actual is not None else self.base
        if ex.seccion_de(self.base, ruta) is not None:
            ruta = ex.raiz_de(self.base, "archivos")
        try:
            firma = (str(ruta), os.stat(ruta).st_mtime_ns)
        except OSError:
            firma = None
        previa, self._firma_carpeta = self._firma_carpeta, firma
        if firma is None or previa is None or firma[0] != previa[0]:
            self._vistos = self._nombres_en(ruta) if firma is not None else None
            self._refresco_pendiente = False
            return                                   # primera vez, carpeta no legible, o cambió al navegar
        if firma[1] != previa[1]:
            self._refresco_pendiente = True
        if not self._refresco_pendiente:
            return
        ahora_nombres = self._nombres_en(ruta)
        if trabajando and self._vistos is not None and ahora_nombres is not None:
            nuevos, idos = len(ahora_nombres - self._vistos), len(self._vistos - ahora_nombres)
            if max(nuevos, idos) < configuracion.SUBIDA_BLOQUE:
                return                               # aún no hay un bloque entero: se espera
        self._pintar_ya()

    def _pintar_ya(self):
        ruta = self.actual if self.actual is not None else self.base
        if ex.seccion_de(self.base, ruta) is not None:
            ruta = ex.raiz_de(self.base, "archivos")
        self._vistos, self._refresco_pendiente = self._nombres_en(ruta), False
        self.recargar()
        self._refrescar_total(forzar=True)

    def _agente_trabajando(self):
        """True mientras se suben canciones o el agente está corrigiendo la biblioteca."""
        if self._subiendo:
            return True
        sup = getattr(getattr(self.audio, "comandos", None), "supervisor", None)
        try:
            return bool(sup is not None and sup.ocupado())
        except Exception:
            return False

    @staticmethod
    def _nombres_en(ruta):
        try:
            with os.scandir(ruta) as iterador:
                return {e.name for e in iterador}
        except OSError:
            return None

    def _tick(self):
        """Ciclo de 120 ms. Cada parte va aislada: si una falla, las demás siguen. La cola va antes que el disco."""
        try:
            if not self.ventana.winfo_exists():
                return
        except Exception:
            return
        self._paso("tareas", self._tick_tareas)
        self._paso("reproductor", self._tick_audio)
        self._paso("disco", self._tick_disco)
        self._paso("caratulas", self._tick_caratulas)
        try:
            self._seguimiento = self.ventana.after(120, self._tick)
        except Exception:
            pass

    def _paso(self, nombre, funcion):
        try:
            funcion()
        except Exception as error:
            print(f"[ENTORNO] Error en {nombre}: {error}")

    def _tick_tareas(self):
        tarea = self._tarea
        if tarea is not None and tarea["hecho"]:
            self._tarea = None
            try:
                tarea["despues"](tarea["resultado"], tarea["error"])
            except Exception as error:
                self._avisar(f"Negativo. Algo falló: {error}, señor.")

    def _tick_audio(self):
        if self.audio is None:
            return
        firma = self.audio.firma()
        if firma != self._firma_audio:               # cambió lo que suena (reproducir, pausa, parar) o la cola
            self._firma_audio = firma
            self._repintar_audio()

    def _tick_disco(self):
        self._vigilar_carpeta()
