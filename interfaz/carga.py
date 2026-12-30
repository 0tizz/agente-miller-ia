"""MILLER · Pantalla de carga y de cierre.

Es la MISMA ventana de MILLER (no abre otra): un lienzo encima de todo.
  · Al arrancar: «Entrando en sintonía». Mientras se ve, principal.py carga el cerebro, el oído, la voz y precalienta
    lo lento, para que al mostrarse MILLER nada vaya lento. Al terminar se desvanece y aparece MILLER.
  · Al cerrar por orden (o con la X): «Cerrando en orden». Muestra lo que va guardando y, al final, toda la ventana se
    desvanece. Un cierre brusco no pasa por aquí (ya se recupera bien al volver a abrir).
Las dos duran lo mismo siempre (configuracion.CARGA_MINIMA_S y CIERRE_MINIMO_S, 3 s): la barra avanza con el reloj,
no con lo que falta por cargar. Lo pesado que no haya terminado sigue cargando detrás, con MILLER ya a la vista.
Solo se toca desde el hilo de la ventana. Lo que dice cada paso lo lee de leer_progreso() (otro hilo lo escribe).
"""
import math
import time

from interfaz import tema

PASO_MS = 33                         # ~30 fotogramas por segundo, solo mientras se ve


class PantallaCarga:
    def __init__(self, raiz, ancho, alto, cierre=False, leer_progreso=None, duracion=None, inicio=None):
        """duracion: segundos que tarda la barra en llenarse, pase lo que pase (contados desde «inicio», un
        time.monotonic()). Sin duracion, la barra sigue la fracción que da leer_progreso()."""
        import tkinter as tk
        self.raiz, self.cierre, self.leer_progreso = raiz, bool(cierre), leer_progreso
        self.duracion = float(duracion) if duracion else None
        self.ancho, self.alto = max(200, int(ancho)), max(160, int(alto))
        self.lienzo = tk.Canvas(raiz, width=self.ancho, height=self.alto, bg=tema.FONDO, highlightthickness=0, bd=0)
        self.lienzo.place(x=0, y=0, relwidth=1, relheight=1)
        self.encima()
        self._inicio = time.monotonic()
        self._desde = float(inicio) if inicio is not None else self._inicio     # el reloj de la barra
        self._terminado = False              # cierre: el guardado ya acabó (la fracción llegó a 1)
        self._fraccion = 0.0                 # la barra avanza suave hacia la fracción pedida
        self._vivo = True
        titulo, texto = tema.familia("titulo"), tema.familia("texto")
        c = self.lienzo
        self._ondas = [c.create_arc(0, 0, 1, 1, style="arc", width=w, outline=tema.VERDE_OSCURO, start=0, extent=e)
                       for w, e in ((3, 110), (2, 80), (1.5, 140))]
        self._titulo, self._texto = titulo, texto
        self._nombre = c.create_text(0, 0, text="M I L L E R", fill=tema.VERDE, font=(titulo, 20, "bold"))
        self._lema = c.create_text(0, 0, fill=tema.GRIS, font=(titulo, 10),
                                   text="Cerrando en orden" if self.cierre else "Entrando en sintonía")
        self._paso = c.create_text(0, 0, fill=tema.GRIS, font=(texto, 9), text="", justify="center")
        self._carril = c.create_line(0, 0, 1, 0, fill=tema.VERDE_OSCURO, width=4, capstyle="round")
        self._barra = c.create_line(0, 0, 1, 0, fill=tema.VERDE, width=4, capstyle="round")
        c.bind("<Configure>", lambda e: self._colocar(e.width, e.height))
        self._colocar(self.ancho, self.alto)
        self._animar()

    # ------------------------------------------------------------ dibujo
    def _colocar(self, ancho, alto):
        """Todo se escala con la ventana: el nombre dentro de las ondas, el lema debajo del nombre, y abajo la barra."""
        self.ancho, self.alto = max(200, int(ancho)), max(160, int(alto))
        c, cx, cy = self.lienzo, self.ancho / 2, self.alto * 0.42
        lado = min(self.ancho, self.alto - 80)
        letra = int(max(14, min(30, lado / 18)))
        c.itemconfigure(self._nombre, font=(self._titulo, letra, "bold"))
        c.itemconfigure(self._lema, font=(self._titulo, max(9, letra // 2 - 2)))
        c.itemconfigure(self._paso, width=max(120, self.ancho - 48))
        base = max(letra * 4.4, lado * 0.22)                 # el nombre cabe dentro de la onda más pequeña
        for i, onda in enumerate(self._ondas):
            r = min(base * (1.0 + 0.22 * i), (self.alto - 90) / 2, self.ancho * 0.46)
            c.coords(onda, cx - r, cy - r, cx + r, cy + r)
        c.coords(self._nombre, cx, cy - letra * 0.35)
        c.coords(self._lema, cx, cy + letra * 1.1)
        y = self.alto - 46
        self._x0, self._x1, self._y = self.ancho * 0.18, self.ancho * 0.82, y
        c.coords(self._carril, self._x0, y, self._x1, y)
        c.coords(self._paso, cx, y + 18)

    def _animar(self):
        if not self._vivo:
            return
        try:
            t = time.monotonic() - self._inicio
            c = self.lienzo
            for i, onda in enumerate(self._ondas):            # tres ondas que buscan la sintonía, cada una a su ritmo
                giro = (t * (70, -45, 30)[i]) % 360
                brillo = 0.35 + 0.35 * (0.5 + 0.5 * math.sin(t * 2.2 + i * 1.7))
                c.itemconfigure(onda, start=giro, outline=tema.mezclar(tema.VERDE_OSCURO, tema.VERDE, brillo))
            pulso = 0.75 + 0.25 * math.sin(t * 2.0)
            c.itemconfigure(self._nombre, fill=tema.mezclar(tema.VERDE_OSCURO, tema.VERDE, pulso))
            texto, fraccion = self._leer()
            if texto is not None:
                c.itemconfigure(self._paso, text=texto)
            if fraccion is not None:
                self._terminado = float(fraccion) >= 1.0
            if self.duracion:                                   # al ritmo del reloj: siempre los mismos segundos
                reloj = min(1.0, (time.monotonic() - self._desde) / self.duracion)
                self._fraccion = min(reloj, 0.96) if self.cierre and not self._terminado else reloj
            elif fraccion is not None:
                objetivo = max(0.0, min(1.0, float(fraccion)))
                self._fraccion += (objetivo - self._fraccion) * 0.12
            x = self._x0 + (self._x1 - self._x0) * self._fraccion
            c.coords(self._barra, self._x0, self._y, max(self._x0 + 1, x), self._y)
            self.raiz.after(PASO_MS, self._animar)
        except Exception:
            self._vivo = False

    def _leer(self):
        try:
            return self.leer_progreso() if callable(self.leer_progreso) else (None, None)
        except Exception:
            return None, None

    # ------------------------------------------------------------ vida
    def encima(self):
        """Por encima de todo lo demás de la ventana (en un Canvas, lift() sube dibujos, no el lienzo: se usa el de Tk)."""
        try:
            self.lienzo.tk.call("raise", self.lienzo._w)
        except Exception:
            pass

    def sintonizar(self):
        """Todo listo: la barra llena, los tres anillos se cierran y se quedan quietos, brillando. Es el final de la
        carga, mientras MILLER se construye debajo (ese rato la ventana no puede animar nada)."""
        self._vivo = False
        try:
            c = self.lienzo
            for onda in self._ondas:
                c.itemconfigure(onda, start=90, extent=359.9, outline=tema.VERDE)
            c.itemconfigure(self._nombre, fill=tema.VERDE)
            c.itemconfigure(self._lema, text="En sintonía")
            c.itemconfigure(self._paso, text="Todo listo, señor.")
            self._fraccion = 1.0
            c.coords(self._barra, self._x0, self._y, self._x1, self._y)
        except Exception:
            pass

    def lleno(self):
        """¿La barra ya llegó al final? (Para no desvanecer con la barra a medias.)"""
        if self.duracion:
            return time.monotonic() - self._desde >= self.duracion and (self._terminado or not self.cierre)
        return self._fraccion > 0.97

    def destruir(self):
        self._vivo = False
        try:
            self.lienzo.destroy()
        except Exception:
            pass


def fundido(raiz, desde, hasta, duracion, al_terminar=None, pasos=16):
    """Cambia la transparencia de toda la ventana poco a poco. Si el sistema no la admite, solo espera lo mismo."""
    pasos = max(1, int(pasos))

    def paso(i):
        try:
            raiz.attributes("-alpha", desde + (hasta - desde) * (i / pasos))
        except Exception:
            pass
        if i < pasos:
            raiz.after(max(1, int(duracion * 1000 / pasos)), paso, i + 1)
        elif callable(al_terminar):
            try:
                al_terminar()
            except Exception as error:
                print(f"[INTERFAZ] Fundido: {error}")
    paso(0)
