"""MILLER · Barra de páginas, página PERFIL (el espacio por colores, INSTALACIÓN y acciones) y el CHAT.
Monta también ENTORNO (interfaz/entorno.py); el Chat es una de sus vistas. La barra lleva la cara en pequeño y el color del
ánimo. El estilo (tarjetas, pestañas y barra lateral redondeadas, letra sin serifa) sigue el de Claude con la misma paleta.
"""
import queue
import time

import configuracion
from interfaz import tema
from interfaz.tema import (BotonRedondeado, Dialogo, Pestana, Redondeado, ZonaDesplazable, en_hilo,
                           pintar_progreso)
from utilidades import instalador, nombre as nombre_asistente, plan_instalacion as plan
from utilidades.explorador_archivos import tamano_legible

# ========================================================================================================================
# SECCIÓN INSTALACIÓN
# ========================================================================================================================
# MILLER · Sección INSTALACIÓN (dentro de la página MILLER).
#
# Disposición (de arriba abajo):
#   - Zona con desplazamiento (rueda del ratón o barra lateral): resumen, lista compacta
#     (✓ verde instalado, ✗ rojo falta, con la ruta encontrada en este equipo) y bitácora corta.
#   - Barras de progreso: la de la descarga o paso actual, y la del progreso total.
#   - Botones compactos, siempre al pie.
#
# Reglas de los botones:
#   - COMPROBAR ESTADO: disponible cuando no hay trabajo en curso. Vuelve a mirar qué falta.
#   - INSTALAR LO QUE FALTA (n): solo si falta algo. Sigue el plan predefinido de plan_instalacion.
#   - 📂 (buscar en este equipo) y ELEGIR CARPETA…: solo si falta algo. Buscar copia a modelos/ lo que encuentra
#     con nombre exacto; si copió bien, estos dos botones se ocultan y solo quedan COMPROBAR e INSTALAR.
#
# El trabajo pesado corre en hilos. Todo cambio de la ventana vuelve al hilo de la interfaz por la cola del panel.

LARGO_RUTA = 54      # caracteres de ruta que se muestran en la lista; si es más larga, se corta por delante


class PaginaInstalacion:
    def __init__(self, panel, marco, tema, fuente, fuente_negrita):
        self.panel = panel
        self.tk = panel.tk
        self.t = tema                      # colores del panel: FONDO, VERDE, VERDE_OSCURO, ROJO, GRIS, AMBAR
        self.fuente, self.fuente_negrita = fuente, fuente_negrita
        self.filas = None                  # None = todavía no revisado; si no, estado() de instalador
        self.encontrados = {}              # clave -> carpeta encontrada en este equipo
        self.ocupado = False               # hay una instalación, copia o búsqueda en curso
        self.copia_hecha = False           # una búsqueda copió lo que encontró: ocultar BUSCAR y ELEGIR
        self._pulso, self._pulsando, self._latiendo = 0, False, False
        self._construir(marco)
        self.revisar()

    # ------------------------------------------------------------ construcción
    def _construir(self, marco):
        """Arriba, cuántos componentes están listos con su barra; debajo, cada componente en dos columnas (punto verde si
        está, rojo si falta, y qué se hará con él); el progreso solo mientras se trabaja; la bitácora solo si hay algo que
        contar; y abajo los botones (redondeados; INSTALAR a la derecha, el principal)."""
        f, t = self.t["FONDO"], self.t
        cabeza = self.tk.Frame(marco, bg=f)
        cabeza.pack(side="top", fill="x")
        self.resumen = self.tk.Label(cabeza, text="", anchor="w", font=self.fuente_negrita, bg=f, fg=t.get("TEXTO", t["VERDE"]))
        self.resumen.pack(side="left")
        self.detalle = self.tk.Label(cabeza, text="", anchor="e", font=self.fuente, bg=f, fg=t["GRIS"])
        self.detalle.pack(side="right")
        self.barra_listos = self.tk.Canvas(marco, height=6, bg=f, highlightthickness=0, bd=0)
        self.barra_listos.pack(side="top", fill="x", pady=(6, 10))
        self.barra_listos.bind("<Configure>", lambda e: self._pintar_resumen())
        self.lista = self.tk.Frame(marco, bg=f)
        self.lista.pack(side="top", fill="x")
        self.lista.columnconfigure(0, weight=1, uniform="col")
        self.lista.columnconfigure(1, weight=1, uniform="col")
        self.contenido = self.lista                       # (nombre de antes)
        # Progreso: solo se ve mientras hay trabajo.
        self.progreso = self.tk.Frame(marco, bg=f)
        self.texto_actual = self.tk.Label(self.progreso, text="", anchor="w", font=self.fuente, bg=f, fg=t["GRIS"])
        self.texto_actual.pack(fill="x")
        self.barra_actual = self.tk.Canvas(self.progreso, height=6, bg=f, highlightthickness=0)
        self.barra_actual.pack(fill="x", pady=(2, 6))
        self.texto_total = self.tk.Label(self.progreso, text="", anchor="w", font=self.fuente, bg=f, fg=t["GRIS"])
        self.texto_total.pack(fill="x")
        self.barra_total = self.tk.Canvas(self.progreso, height=6, bg=f, highlightthickness=0)
        self.barra_total.pack(fill="x", pady=(2, 0))
        # Bitácora: lo que va pasando al instalar; solo aparece cuando hay algo escrito.
        self.bitacora = self.tk.Text(marco, height=4, bg=self.t.get("CAMPO", f), fg=t["GRIS"], font=self.fuente,
                                     relief="flat", wrap="word", highlightthickness=0, bd=0, padx=8, pady=6)
        self.bitacora.configure(state="disabled")
        # Botones.
        botones = self.tk.Frame(marco, bg=f)
        botones.pack(side="bottom", fill="x", pady=(12, 0))
        self._fila_botones = botones
        self.b_comprobar = BotonRedondeado(botones, "Comprobar", self.revisar, t, self.fuente, solido=False, radio=9,
                                           padx=12, pady=5, fondo=f)
        self.b_comprobar.pack(side="left")
        self.b_buscar = BotonRedondeado(botones, "Buscar en este equipo", self.buscar, t, self.fuente, solido=False, radio=9,
                                        padx=12, pady=5, fondo=f)
        self.b_elegir = BotonRedondeado(botones, "Elegir carpeta…", self.elegir_carpeta, t, self.fuente, solido=False,
                                        radio=9, padx=12, pady=5, fondo=f)
        self.b_instalar = BotonRedondeado(botones, "Revisando…", self.instalar, t, self.fuente_negrita, radio=9, padx=14,
                                          pady=5, fondo=f)
        self.b_instalar.pack(side="right")

    def mostrar_bitacora(self):
        if not self.bitacora.winfo_ismapped():
            self.bitacora.pack(side="top", fill="x", pady=(10, 0), before=self._fila_botones)

    # ------------------------------------------------------------ hilos -> ventana
    def _ui(self, funcion):
        self.panel.cola.put(("ui", funcion))

    def _log(self, texto):
        self.panel.cola.put(("bitacora", texto))

    def _cb_actual(self, fraccion, texto):
        self._ui(lambda f=fraccion, t=texto: self._mostrar_actual(f, t))

    def _cb_total(self, fraccion, texto):
        self._ui(lambda f=fraccion, t=texto: self._mostrar_total(f, t))

    # ------------------------------------------------------------ dibujo
    def _pintar_barra(self, lienzo, fraccion):
        """fraccion 0..1 = barra fija; None = segmento que se desplaza (trabajo sin porcentaje). Extremos redondeados."""
        ancho, alto = max(lienzo.winfo_width(), 300), max(lienzo.winfo_height(), 6)
        lienzo.delete("all")
        fondo = self.t.get("BORDE_SUAVE", self.t["VERDE_OSCURO"])
        tema.redondear(lienzo, 0, 0, ancho, alto, alto / 2, fill=fondo)
        if fraccion is None:
            tramo = 80
            x = int(self._pulso / 100 * (ancho + tramo)) - tramo
            if x < ancho and x + tramo > 0:
                tema.redondear(lienzo, max(0, x), 0, min(ancho, x + tramo), alto, alto / 2, fill=self.t["VERDE"])
        elif fraccion > 0:
            tema.redondear(lienzo, 0, 0, max(alto, int(ancho * min(1.0, fraccion))), alto, alto / 2, fill=self.t["VERDE"])

    def _mostrar_actual(self, fraccion, texto):
        self.texto_actual.configure(text=texto)
        if fraccion is None:
            self._pulsando = True
            if not self._latiendo:
                self._latiendo = True
                self._latir()
        else:
            self._pulsando = False
            self._pintar_barra(self.barra_actual, fraccion)

    def _mostrar_total(self, fraccion, texto):
        self.texto_total.configure(text=texto)
        self._pintar_barra(self.barra_total, fraccion)

    def _latir(self):
        """Mueve la barra indeterminada mientras haya trabajo sin porcentaje."""
        if not self._pulsando:
            self._latiendo = False
            return
        self._pulso = (self._pulso + 2) % 100
        self._pintar_barra(self.barra_actual, None)
        self.panel.raiz.after(90, self._latir)

    def _corta(self, ruta):
        texto = str(ruta)
        return texto if len(texto) <= LARGO_RUTA else "…" + texto[-(LARGO_RUTA - 1):]

    def _pintar_lista(self):
        """Cada componente en su celda: un punto (verde = listo, rojo = falta), el nombre y, si falta, qué se hará."""
        for hijo in self.lista.winfo_children():
            hijo.destroy()
        f, t = self.t["FONDO"], self.t
        filas = sorted(self.filas or [], key=lambda x: bool(x[2]))          # lo que falta, primero
        for i, (clave, nombre, listo, tipo) in enumerate(filas):
            celda = self.tk.Frame(self.lista, bg=f)
            celda.grid(row=i // 2, column=i % 2, sticky="nwe", padx=(0, 10), pady=3)
            punto = self.tk.Canvas(celda, width=14, height=14, bg=f, highlightthickness=0)
            if listo:
                punto.create_oval(1, 1, 13, 13, fill=t["VERDE"], outline="")
                punto.create_line(4, 7, 6, 10, 10, 4, fill=f, width=1.8)
            else:
                punto.create_oval(2, 2, 12, 12, fill=f, outline=t["ROJO"], width=1.6)
            punto.pack(side="left", anchor="n", pady=(2, 0))
            textos = self.tk.Frame(celda, bg=f)
            textos.pack(side="left", fill="x", expand=True, padx=(7, 0))
            self.tk.Label(textos, text=nombre, anchor="w", font=self.fuente, bg=f, justify="left",
                          fg=t.get("TEXTO", t["VERDE"]) if not listo else t.get("TEXTO_SUAVE", t["GRIS"]),
                          wraplength=max(160, (self.panel.ancho - 120) // 2 - 30)).pack(fill="x")
            if not listo and tipo == "modelo":
                nota = (f"en este equipo: {self._corta(self.encontrados[clave])}" if self.encontrados.get(clave)
                        else "se descargará")
                self.tk.Label(textos, text=nota, anchor="w", font=(self.fuente[0], max(8, self.fuente[1] - 1)), bg=f,
                              fg=t["AMBAR"] if self.encontrados.get(clave) else t["GRIS"]).pack(fill="x")
        self._pintar_resumen()

    def _faltan(self):
        """Cuántos componentes faltan, o None si todavía no se ha revisado."""
        if self.filas is None:
            return None
        return sum(1 for _, _, listo, _ in self.filas if not listo)

    def _pendientes(self):
        """Modelos que faltan ahora mismo (no mira las librerías de Python)."""
        return [c for c, m in instalador.MODELOS.items() if not m["prueba"]()]

    def _pintar_resumen(self):
        total = len(self.filas or [])
        faltan = self._faltan()
        if faltan is None:
            texto, detalle, color = "Revisando componentes…", "", self.t["GRIS"]
        elif faltan:
            texto, detalle, color = f"{total - faltan} de {total} listos", f"faltan {faltan}", self.t["ROJO"]
        else:
            texto, detalle, color = f"{total} de {total} listos", "todo instalado", self.t["VERDE"]
        self.resumen.configure(text=texto)
        self.detalle.configure(text=detalle, fg=color)
        self._pintar_barra(self.barra_listos, (total - faltan) / total if total and faltan is not None else 0.0)

    def _pintar_botones(self):
        faltan = self._faltan()
        self.panel.faltan = faltan or 0                # la pestaña INSTALACIÓN se marca si falta algo
        libre = not self.ocupado
        self.b_comprobar.configurar(activo=libre)

        # BUSCAR y ELEGIR solo si falta algo y la última búsqueda no dejó ya copiado lo que había
        mostrar_buscar = bool(faltan) and not self.copia_hecha
        for boton in (self.b_buscar, self.b_elegir):
            if mostrar_buscar:
                if not boton.winfo_ismapped():
                    boton.pack(side="left", padx=(6, 0))
                boton.configurar(activo=libre)
            else:
                boton.pack_forget()

        if self.ocupado:
            texto, activo = "Trabajando…", False
        elif faltan is None:
            texto, activo = "Revisando…", False
        elif faltan:
            texto, activo = f"Instalar lo que falta ({faltan})", True
        else:
            texto, activo = "Todo instalado", False
        self.b_instalar.configurar(texto=texto, activo=activo)
        if self.ocupado and not self.progreso.winfo_ismapped():      # el progreso, solo mientras se trabaja
            self.progreso.pack(side="top", fill="x", pady=(10, 0), before=self._fila_botones)
        elif not self.ocupado and self.progreso.winfo_ismapped():
            self.progreso.pack_forget()

    def _aplicar_estado(self, filas):
        self.filas = filas
        if not self._faltan():
            self.copia_hecha = False                   # si luego falta algo otra vez, BUSCAR vuelve a aparecer
        self._pintar_lista()
        self._pintar_botones()

    def _guardar_hallazgos(self, hallados):
        self.encontrados.update({clave: ruta for clave, ruta in hallados.items() if ruta})
        self._pintar_lista()

    # ------------------------------------------------------------ acciones
    def _empezar(self):
        self.ocupado = True
        self._pintar_botones()
        self._mostrar_actual(None, "Preparando…")

    def _terminar(self, copia_ok=False):
        self.ocupado = False
        self._pulsando = False
        if copia_ok:
            self.copia_hecha = True
        self._mostrar_actual(0.0, "")
        self._pintar_botones()
        self.revisar()

    def revisar(self):
        """Vuelve a mirar qué está instalado. Es de solo lectura: se puede pulsar aunque haya trabajo."""
        def trabajo():
            try:
                filas = instalador.estado()
                self._ui(lambda f=filas: self._aplicar_estado(f))
            except Exception as error:
                self._log(f"No se pudo revisar: {error}")
        en_hilo(trabajo, "MILLER-Revisar")

    def _copiar(self, pasos):
        """Ejecuta solo las copias del plan. Devuelve True si todas quedaron verificadas."""
        plan.ejecutar_plan(pasos, avisar=self._log, progreso_paso=self._cb_actual, progreso_total=self._cb_total)
        return all(instalador.MODELOS[p["clave"]]["prueba"]() for p in pasos)

    def buscar(self):
        """Busca en este equipo los modelos que faltan, con nombre exacto, y los copia a modelos/ (sin descargar)."""
        if self.ocupado or not self._faltan():
            return
        self._empezar()

        def trabajo():
            copia_ok = False
            try:
                pendientes = self._pendientes()
                self._log("Buscando en este equipo: carpeta de MILLER, Escritorio, Documentos, Descargas…")
                hallados = plan.buscar_en_equipo(pendientes, progreso=self._cb_actual)
                self._ui(lambda h=hallados: self._guardar_hallazgos(h))
                for clave in pendientes:
                    nombre = instalador.MODELOS[clave]["nombre"]
                    if hallados.get(clave):
                        self._log(f"Encontrado: {nombre} en {hallados[clave]}")
                    else:
                        self._log(f"No está en este equipo: {nombre}")
                pasos = [p for p in plan.plan_instalacion(hallados, solo_copiar=True) if p["tipo"] == "copia"]
                if pasos:
                    copia_ok = self._copiar(pasos)
                    self._log("Copia terminada y verificada." if copia_ok else "Hubo un problema al copiar: revise la bitácora.")
                else:
                    self._log("Nada que copiar: no se encontró ningún modelo que falte.")
            except Exception as error:
                self._log(f"Error buscando: {error}")
            finally:
                self._ui(lambda ok=copia_ok: self._terminar(ok))
        en_hilo(trabajo, "MILLER-Buscar")

    def instalar(self):
        """Plan predefinido: 1) librerías si faltan, 2) buscar y copiar lo que haya en el equipo, 3) descargar el resto."""
        if self.ocupado or not self._faltan():
            return
        self._empezar()

        def trabajo():
            try:
                pendientes = self._pendientes()
                por_buscar = [c for c in pendientes if c not in self.encontrados]
                if por_buscar:
                    hallados = plan.buscar_en_equipo(por_buscar, progreso=self._cb_actual)
                    self._ui(lambda h=hallados: self._guardar_hallazgos(h))
                pasos = plan.plan_instalacion(dict(self.encontrados))
                self._log("Plan: " + " → ".join(
                    f"{p['nombre']} ({'copiar' if p['tipo'] == 'copia' else 'descargar' if p['tipo'] == 'descarga' else 'pip'})"
                    for p in pasos) if pasos else "Plan: nada que instalar.")
                ok = plan.ejecutar_plan(pasos, avisar=self._log, progreso_paso=self._cb_actual,
                                        progreso_total=self._cb_total)
                self._log("Instalación terminada. Reinicie MILLER para activar la voz." if ok
                          else "Terminó con avisos: revise la bitácora.")
            except Exception as error:
                self._log(f"Error inesperado instalando: {error}")
            finally:
                self._ui(self._terminar)
        en_hilo(trabajo, "MILLER-Instalador")

    def elegir_carpeta(self):
        """Usa los modelos de otra copia de MILLER: se elige su carpeta y se copian los que sirvan."""
        if self.ocupado:
            return
        self.panel.dialogo.elegir_carpeta("Carpeta de MILLER que tiene modelos", self._copiar_de_carpeta)

    def _copiar_de_carpeta(self, carpeta):
        if self.ocupado:
            return
        self._empezar()

        def trabajo():
            copia_ok = False
            try:
                hallados = plan.encontrados_en_carpeta(carpeta)
                self._ui(lambda h=hallados: self._guardar_hallazgos(h))
                pasos = [p for p in plan.plan_instalacion(hallados, solo_copiar=True) if p["tipo"] == "copia"]
                self._log(f"Copiando desde {carpeta}: {len(pasos)} paso(s).")
                if not pasos:
                    self._log("Esa carpeta no tiene modelos que falten aquí.")
                else:
                    copia_ok = self._copiar(pasos)
            except Exception as error:
                self._log(f"Error copiando modelos: {error}")
            finally:
                self._ui(lambda ok=copia_ok: self._terminar(ok))
        en_hilo(trabajo, "MILLER-Copiar")


# ========================================================================================================================
# BARRA DE PÁGINAS Y PERFIL
# ========================================================================================================================

VERDE, VERDE_OSCURO, GRIS, ROJO, FONDO, AMBAR = (tema.VERDE, tema.VERDE_OSCURO, tema.GRIS, tema.ROJO, tema.FONDO,
                                                 tema.AMBAR)
TEMA_INSTALACION = tema.TEMA
FUENTE, FUENTE_NEGRITA = ("Segoe UI", 10), ("Segoe UI", 10, "bold")
FUENTE_TITULO = ("Segoe UI", 16, "bold")      # se cambian por las del equipo al abrir la ventana (_elegir_fuentes)
FUENTE_CHAT, FUENTE_PEQUENA, FUENTE_SECCION = ("Segoe UI", 11), ("Segoe UI", 9), ("Segoe UI", 11, "bold")
ALIAS = {"esencia": None, "entorno": "explorador", "chat": "explorador",
         "registro": "explorador", "terminal": "explorador", "instalacion": "perfil"}      # nombres antiguos: INSTALACIÓN vive dentro de MILLER
AL_CHAT = {"chat", "terminal", "registro"}       # estas abren ENTORNO directamente en su vista Chat
BOTONES = (("perfil", "Perfil"),                 # la esencia es el círculo de MILLER (a la izquierda): sin página encima
           ("explorador", "Entorno"))
REFRESCO_PAGINA_MS = 700                         # cada cuánto se repinta la página PERFIL abierta
ALTO_MAX_ZONA = 150                              # alto máximo de la zona de INSTALACIÓN; si hay más, se desplaza
REFRESCO_DISCO_S = 5.0                           # cada cuánto se vuelve a medir el disco (en otro hilo)
HISTORIAL_MAXIMO = 100                           # órdenes escritas en el chat que se recuerdan (flechas ↑ ↓)
# En qué se va el espacio, en PERFIL: (clave de cuota.desglose, nombre, color). Una sola barra, un color por parte.
PARTES_ESPACIO = (("mente", "Mente", VERDE),
                  ("saber", "Lo que sabe", tema.ANIMOS["curiosidad"][2]),
                  ("cuerpo", "Voz y oído", tema.ANIMOS["confusion"][2]),
                  ("canciones", "Canciones", GRIS),
                  ("otros", "Otros", tema.mezclar(GRIS, FONDO, 0.55)))   # «Su yo» se suma a «Otros»
def _ruta_historial():
    return configuracion.RUTA_DATOS / "terminal_historial.json"


def _leer_historial():
    try:
        from utilidades import seguridad
        datos = seguridad.leer_json(_ruta_historial(), None) or {}
        ordenes = datos.get("ordenes", []) if isinstance(datos, dict) else []
        return [o for o in ordenes if isinstance(o, str) and o][-HISTORIAL_MAXIMO:]
    except Exception:
        return []


def _guardar_historial(ordenes):
    try:
        from utilidades import seguridad
        seguridad.escribir_json(_ruta_historial(), {"ordenes": list(ordenes)[-HISTORIAL_MAXIMO:]}, indent=None)
    except Exception:
        pass


def _elegir_fuentes():
    """Las fuentes que de verdad existen en este equipo (Windows o Linux). Hace falta que la ventana ya exista.
    La interfaz usa una letra sin serifa (Inter, Segoe UI, Ubuntu…), como la de Claude."""
    global FUENTE, FUENTE_NEGRITA, FUENTE_TITULO, FUENTE_CHAT, FUENTE_PEQUENA, FUENTE_SECCION
    ui = tema.familia("ui")
    FUENTE, FUENTE_NEGRITA = (ui, 10), (ui, 10, "bold")
    FUENTE_TITULO = (ui, 16, "bold")
    FUENTE_CHAT, FUENTE_PEQUENA, FUENTE_SECCION = (ui, 11), (ui, 9), (ui, 11, "bold")


class BotonRobot:
    """Robot pequeño junto a la fecha. Verde solo mientras el agente trabaja (revisa, corrige o borra): entonces además mueve
    los ojos y la antena. «apagado» (en reposo, parado o en pausa): gris."""
    ANCHO, ALTO = 26, 24

    def __init__(self, tk, padre, al_pulsar):
        self.lienzo = tk.Canvas(padre, width=self.ANCHO, height=self.ALTO, bg=FONDO, highlightthickness=0, cursor="hand2")
        self.lienzo.bind("<Button-1>", lambda e: al_pulsar())
        self._visto, self._latido = None, False
        self.pintar("apagado")

    def pintar(self, estado):
        self._latido = estado == "trabaja" and not self._latido
        if (estado, self._latido) == self._visto:
            return
        self._visto, z = (estado, self._latido), self.lienzo
        encendido = estado != "apagado"
        borde, cuerpo = (VERDE, VERDE) if encendido else (GRIS, FONDO)
        ojos = "#ffffff" if self._latido else FONDO if encendido else GRIS
        z.delete("all")
        z.create_line(13, 7, 13, 3, fill=borde, width=2)
        z.create_oval(11, 1, 15, 5, fill=AMBAR if self._latido else borde, outline="")
        z.create_rectangle(5, 7, 21, 19, fill=cuerpo, outline=borde, width=2)
        z.create_rectangle(1, 11, 3, 15, fill=borde, outline="")
        z.create_rectangle(23, 11, 25, 15, fill=borde, outline="")
        z.create_rectangle(9, 10, 12, 13, fill=ojos, outline="")
        z.create_rectangle(15, 10, 18, 13, fill=ojos, outline="")
        z.create_line(9, 16, 18, 16, fill=ojos, width=1)


class PuntoRed:
    """El punto de internet de la barra de arriba, a la derecha del robot: verde = conectado, amarillo = inestable,
    rojo = sin conexión, gris = comprobando. Lo decide utilidades/conexion.py en segundo plano; aquí solo se pinta."""
    LADO = 18
    COLORES = {"conectado": VERDE, "inestable": AMBAR, "sin conexion": ROJO, "comprobando": GRIS}

    def __init__(self, tk, padre, al_pulsar):
        self.lienzo = tk.Canvas(padre, width=self.LADO, height=self.LADO, bg=FONDO, highlightthickness=0, cursor="hand2")
        self.lienzo.bind("<Button-1>", lambda e: al_pulsar())
        self.estado = None
        self.pintar("comprobando")

    def pintar(self, estado):
        if estado == self.estado:
            return
        self.estado = estado
        color = self.COLORES.get(estado, GRIS)
        z, c = self.lienzo, self.LADO / 2
        z.delete("all")
        z.create_oval(c - 8, c - 8, c + 8, c + 8, fill=tema.mezclar(FONDO, color, 0.22), outline="")    # halo suave
        z.create_oval(c - 5, c - 5, c + 5, c + 5, fill=color, outline="")


class IndicadorLlamada:
    """Píldora «En llamada · 0:42» de la barra de arriba (a la izquierda del robot), solo mientras dura el modo llamada:
    sus órdenes valen sin decir «Miller». La cuenta atrás es lo que falta para que cuelgue solo si no hay órdenes; cada
    orden la renueva. Un clic: «fin de la llamada»."""
    ALTO = 22

    def __init__(self, tk, padre, fuente, al_pulsar):
        self.fuente = fuente
        self.lienzo = tk.Canvas(padre, width=120, height=self.ALTO, bg=FONDO, highlightthickness=0, cursor="hand2")
        self.lienzo.bind("<Button-1>", lambda e: al_pulsar())
        self.hasta, self._latido, self.texto = None, False, ""

    def activo(self):
        return self.hasta is not None

    def poner(self, restante):
        """restante: segundos hasta colgar solo (None = no hay llamada)."""
        self.hasta = None if restante is None else time.monotonic() + max(0.0, float(restante))
        self.pintar()

    def pintar(self):
        z = self.lienzo
        z.delete("all")
        if self.hasta is None:
            self.texto = ""
            return
        falta = max(0, int(round(self.hasta - time.monotonic())))
        self.texto = f"En llamada · {falta // 60}:{falta % 60:02d}"
        self._latido = not self._latido
        ancho = 34 + 7 * len(self.texto)
        z.configure(width=ancho)
        tema.redondear(z, 1, 1, ancho - 1, self.ALTO - 1, (self.ALTO - 2) / 2, fill=tema.mezclar(FONDO, VERDE, 0.16))
        r = 4.5 if self._latido else 3.5                        # el punto late, como una llamada en curso
        c = 13
        z.create_oval(c - r - 2, self.ALTO / 2 - r - 2, c + r + 2, self.ALTO / 2 + r + 2,
                      fill=tema.mezclar(FONDO, VERDE, 0.3), outline="")
        z.create_oval(c - 3.5, self.ALTO / 2 - 3.5, c + 3.5, self.ALTO / 2 + 3.5, fill=VERDE, outline="")
        z.create_text(24, self.ALTO / 2, text=self.texto, anchor="w", fill=VERDE, font=self.fuente)


class VistaChat:
    """El CHAT (antes «terminal»): la conversación con MILLER —lo que usted dice o escribe y lo que él contesta— y la caja
    para escribirle. Al modo de Claude: lo suyo, a la derecha en una burbuja; lo de MILLER, a la izquierda con su nombre y
    sin burbuja; los avisos del agente o del explorador, en gris. Mientras MILLER prepara la respuesta, tres puntos.
    Es una vista de ENTORNO (la primera de su barra lateral). Vive en el hilo de Tk."""
    MAX_MENSAJES = 200
    AGRUPAR_S = 120                    # dos mensajes seguidos del mismo, en menos de esto, van juntos (sin repetir nombre)
    ESPERA_RESPUESTA_S = 25            # los puntos de «escribiendo» se van solos si no llega respuesta
    SUGERENCIAS = ("Pon música", "¿Qué rutinas tengo?", "Previsión del equipo", "Arma una lista que no vaya a saltar")
    ANCHO_CONTEXTO = 150
    REPETIR_AVISO = 0.25               # tras «Ahora no», el aviso de chat lleno vuelve cuando entra otro 25 % de conversación
    USTED = {"tú", "tu", "usted"}
    NOMBRES = {"supervisor": "Agente de la biblioteca", "entorno": "Entorno", "aviso": "Aviso", "contexto": "Contexto"}

    def __init__(self, tk, padre, nombre, al_enviar, al_navegar, al_sugerir=None, crear_cara=None):
        self.tk, self.nombre = tk, nombre                 # nombre(): el de MILLER, como se llame ahora
        self.al_mensaje = None                            # ENTORNO lo usa para el punto de «hay algo nuevo»
        self._al_sugerir = al_sugerir                     # enviar una orden como si se escribiera (botones del chat)
        self._mensajes, self._ultimo, self._ancho = [], None, 520
        self._esperando, self._puntos_fase = None, 0
        self._contexto = {"uso": 0.0, "porcentaje": 0, "nivel": "normal", "total": 0, "capacidad": 2000, "usadas": 0}
        self._pospuesto = None                            # «Ahora no» al chat lleno: hasta cuánto más no se vuelve a pedir
        self.marco = tk.Frame(padre, bg=FONDO)
        # Abajo: la caja para escribir (redondeada, con el botón de enviar dentro) y una nota.
        pie = tk.Frame(self.marco, bg=FONDO)
        pie.pack(side="bottom", fill="x", padx=16, pady=(6, 8))
        self._aviso_lleno = self._construir_aviso_lleno(pie)
        self.caja = Redondeado(pie, tema.TEMA, fondo=tema.CAMPO, borde=tema.BORDE_SUAVE, radio=18, grosor=1, pad=4)
        self.caja.pack(fill="x")
        fila = self.caja.interior
        self.texto = tk.StringVar(master=fila)
        self.entrada = tk.Entry(fila, textvariable=self.texto, bg=tema.CAMPO, fg=tema.TEXTO, insertbackground=VERDE,
                                font=FUENTE_CHAT, relief="flat", bd=0, highlightthickness=0)
        self.entrada.pack(side="left", fill="x", expand=True, padx=(12, 6), ipady=8)
        self.boton_enviar = tk.Canvas(fila, width=32, height=32, bg=tema.CAMPO, highlightthickness=0, bd=0, cursor="hand2")
        self.boton_enviar.pack(side="right", padx=(0, 4))
        self.boton_enviar.bind("<Button-1>", lambda _e: al_enviar())
        self.marcador = tk.Label(fila, text=f"Escriba a {self._nombre_bonito()}…", font=FUENTE_CHAT, bg=tema.CAMPO,
                                 fg=GRIS, cursor="xterm")
        self.marcador.place(in_=self.entrada, x=1, rely=0.5, anchor="w")
        self.marcador.bind("<Button-1>", lambda _e: self.entrada.focus_set())
        self.marco.after_idle(self._pintar_contexto)
        self.texto.trace_add("write", lambda *_: self._pintar_caja())
        self.entrada.bind("<Return>", lambda _e: al_enviar())
        self.entrada.bind("<KP_Enter>", lambda _e: al_enviar())
        self.entrada.bind("<Up>", lambda _e: al_navegar(-1))
        self.entrada.bind("<Down>", lambda _e: al_navegar(1))
        self.entrada.bind("<FocusIn>", lambda _e: self.caja.pintar_borde(tema.mezclar(tema.BORDE_SUAVE, VERDE, 0.55)))
        self.entrada.bind("<FocusOut>", lambda _e: self.caja.pintar_borde(tema.BORDE_SUAVE))
        nota = tk.Frame(pie, bg=FONDO)
        nota.pack(fill="x", pady=(5, 0))
        # La barrita del contexto: cuánto de la conversación tiene presente MILLER (como la ventana de contexto de Claude).
        # Va primero para que nunca se corte; la nota de ayuda ocupa lo que quede.
        self.indicador_contexto = tk.Canvas(nota, width=self.ANCHO_CONTEXTO, height=16, bg=FONDO, highlightthickness=0,
                                            bd=0, cursor="hand2")
        self.indicador_contexto.pack(side="right", padx=(8, 2))
        self.indicador_contexto.bind("<Button-1>", lambda _e: self._sugerir("¿cuánto contexto queda?"))
        tk.Label(nota, text="Intro envía · ↑ ↓ órdenes anteriores", font=FUENTE_PEQUENA, bg=FONDO,
                 fg=tema.mezclar(GRIS, FONDO, 0.25), anchor="w").pack(side="left", fill="x", expand=True)
        # Arriba: la conversación, con desplazamiento.
        self.zona = ZonaDesplazable(self.marco, tema.TEMA, al_ancho=self._al_ancho)
        self.zona.marco.pack(side="top", fill="both", expand=True)
        self.interior = self.zona.interior
        self._vacio = self._construir_vacio(al_sugerir, crear_cara)
        self._escribiendo = tk.Frame(self.interior, bg=FONDO)
        self._lienzo_puntos = tk.Canvas(self._escribiendo, width=44, height=18, bg=FONDO, highlightthickness=0)
        self._lienzo_puntos.pack(side="left", padx=(42, 0), pady=(6, 10))
        self._menu = tk.Menu(self.marco, tearoff=0, bg=FONDO, fg=VERDE, activebackground=VERDE_OSCURO,
                             activeforeground=VERDE, font=FUENTE, bd=1, relief="flat")
        self._menu.add_command(label="Copiar el mensaje", command=self._copiar)
        self._para_copiar = ""
        self._pintar_caja()

    # ------------------------------------------------------------ piezas
    def _nombre_bonito(self):
        try:
            nombre = str(self.nombre() or "MILLER")
        except Exception:
            nombre = "MILLER"
        return nombre if not nombre.isupper() or len(nombre) <= 3 else nombre

    def _construir_vacio(self, al_sugerir, crear_cara):
        """Lo que se ve sin conversación: su cara, un saludo y sugerencias que se pueden pulsar."""
        vacio = self.tk.Frame(self.interior, bg=FONDO)
        cara = crear_cara(vacio, 56) if callable(crear_cara) else None
        if cara is not None:
            cara.lienzo.pack(pady=(56, 10))
        self.tk.Label(vacio, text="¿En qué le ayudo, señor?", font=FUENTE_TITULO, bg=FONDO, fg=tema.TEXTO).pack()
        self.tk.Label(vacio, text="Escríbale aquí o háblele: lo que se diga por voz también aparece en este chat.",
                      font=FUENTE, bg=FONDO, fg=GRIS, wraplength=380, justify="center").pack(pady=(4, 14))
        if callable(al_sugerir):
            filas = [self.tk.Frame(vacio, bg=FONDO) for _ in range(2)]
            for i, texto in enumerate(self.SUGERENCIAS):
                BotonRedondeado(filas[i // 2], texto, lambda t=texto: al_sugerir(t), tema.TEMA, FUENTE, solido=False,
                                radio=14, padx=14, pady=6).pack(side="left", padx=4)
            for fila in filas:
                fila.pack(pady=3)
        vacio.pack(fill="x")
        return vacio

    def _sugerir(self, texto):
        if callable(self._al_sugerir):
            self._al_sugerir(texto)

    # ------------------------------------------------------------ contexto: barrita y aviso de chat lleno
    def _construir_aviso_lleno(self, pie):
        """Lo que sale encima de la caja cuando la conversación llena su capacidad: pide confirmación para limpiar."""
        tarjeta = Redondeado(pie, tema.TEMA, fondo=tema.TARJETA, borde=tema.mezclar(ROJO, FONDO, 0.35), radio=14,
                             grosor=1, pad=6)
        dentro = tarjeta.interior
        self.tk.Label(dentro, text="El chat llegó a su capacidad", font=FUENTE_NEGRITA, bg=tema.TARJETA,
                      fg=tema.TEXTO, anchor="w").pack(fill="x", padx=8, pady=(2, 0))
        self._texto_aviso_lleno = self.tk.Label(
            dentro, text="¿Lo limpio? Guardo un resumen de lo hablado y los últimos mensajes, para seguir la conversación.",
            font=FUENTE, bg=tema.TARJETA, fg=GRIS, justify="left", anchor="w", wraplength=430)
        self._texto_aviso_lleno.pack(fill="x", padx=8, pady=(2, 6))
        botones = self.tk.Frame(dentro, bg=tema.TARJETA)
        botones.pack(fill="x", padx=6, pady=(0, 2))
        BotonRedondeado(botones, "Limpiar chat", lambda: self._sugerir("limpia el chat"), tema.TEMA, FUENTE,
                        solido=True, radio=12, padx=12, pady=4, fondo=tema.TARJETA).pack(side="left")
        BotonRedondeado(botones, "Ahora no", self._posponer_aviso, tema.TEMA, FUENTE, solido=False, radio=12, padx=12,
                        pady=4, fondo=tema.TARJETA).pack(side="left", padx=(8, 0))
        return tarjeta

    def poner_contexto(self, estado):
        """El estado de la ventana de contexto (cerebro/ventana_contexto.py). En el hilo de Tk."""
        if not isinstance(estado, dict):
            return
        self._contexto = {**self._contexto, **estado}
        e = self._contexto
        if e.get("nivel") != "lleno":
            self._pospuesto = None
            self._mostrar_aviso_lleno(False)
        elif self._pospuesto is None or e.get("total", 0) - self._pospuesto >= self.REPETIR_AVISO * e.get("capacidad", 2000):
            self._pospuesto = None
            self._mostrar_aviso_lleno(True)
        self._pintar_contexto()

    def _posponer_aviso(self):
        self._pospuesto = self._contexto.get("total", 0)
        self._mostrar_aviso_lleno(False)

    def _mostrar_aviso_lleno(self, ver):
        tarjeta = self._aviso_lleno
        visible = bool(tarjeta.winfo_manager())
        if ver and not visible:
            tarjeta.pack(fill="x", pady=(0, 8), before=self.caja)
            if self._al_fondo():
                self._bajar()
        elif not ver and visible:
            tarjeta.pack_forget()

    def aviso_lleno_visible(self):
        return bool(self._aviso_lleno.winfo_manager())

    def _pintar_contexto(self):
        """«Contexto ▬▬▬ 34 %»: verde, ámbar desde el aviso, rojo lleno."""
        z, e = self.indicador_contexto, self._contexto
        try:
            z.delete("all")
        except Exception:
            return
        uso, nivel = max(0.0, min(1.0, float(e.get("uso", 0)))), e.get("nivel", "normal")
        color = ROJO if nivel == "lleno" else AMBAR if nivel == "aviso" else VERDE
        suave = tema.mezclar(GRIS, FONDO, 0.25)
        z.create_text(0, 8, text="Contexto", anchor="w", fill=suave, font=FUENTE_PEQUENA)
        x0, x1, y = 58, self.ANCHO_CONTEXTO - 40, 8
        z.create_line(x0, y, x1, y, fill=tema.mezclar(GRIS, FONDO, 0.72), width=5, capstyle="round")
        if uso > 0:
            z.create_line(x0, y, x0 + max(1, (x1 - x0) * uso), y, fill=color, width=5, capstyle="round")
        texto = "lleno" if nivel == "lleno" else f"{round(uso * 100)} %"
        z.create_text(self.ANCHO_CONTEXTO - 1, 8, text=texto, anchor="e", fill=color if nivel != "normal" else suave,
                      font=FUENTE_PEQUENA)

    def _pintar_caja(self):
        """El botón de enviar se enciende cuando hay algo escrito; el texto de ayuda solo se ve con la caja vacía."""
        hay = bool(self.texto.get().strip())
        if hay:
            self.marcador.place_forget()
        else:
            self.marcador.place(in_=self.entrada, x=1, rely=0.5, anchor="w")
        z = self.boton_enviar
        z.delete("all")
        z.create_oval(2, 2, 30, 30, fill=VERDE if hay else VERDE_OSCURO, outline="")
        flecha = FONDO if hay else GRIS
        z.create_line(16, 22, 16, 10, fill=flecha, width=2.2, capstyle="round")
        z.create_line(11, 15, 16, 10, 21, 15, fill=flecha, width=2.2, capstyle="round", joinstyle="round")

    def _clase(self, quien):
        q = str(quien or "").strip().lower()
        if q in self.USTED or q.split("·")[0].strip() in self.USTED:
            return "usted"
        if q == "miller" or q == str(self._nombre_bonito()).lower():
            return "miller"
        return "nota"

    def _al_ancho(self, ancho):
        if abs(ancho - self._ancho) < 2:
            return
        self._ancho = ancho
        for _fila, etiqueta, factor, margen in self._mensajes:
            etiqueta.configure(wraplength=max(140, int((ancho - margen) * factor)))

    # ------------------------------------------------------------ mensajes
    def anadir(self, quien, texto, momento=None, restaurado=False):
        """momento: la hora del mensaje (ISO) si no es de ahora; restaurado: viene de la conversación guardada (al abrir
        MILLER), así que no se espera respuesta ni se avisa de «mensaje nuevo»."""
        clase, ahora = self._clase(quien), time.time()
        texto = str(texto or "").strip()
        if not texto:
            return
        from datetime import datetime
        try:
            cuando = datetime.fromisoformat(momento) if momento else None
        except (TypeError, ValueError):
            cuando = None
        if cuando is not None:
            ahora = cuando.timestamp()
        abajo = self._al_fondo()
        if self._vacio is not None:
            self._vacio.pack_forget()
        seguido = bool(self._ultimo and self._ultimo[0] == clase and self._ultimo[2] == quien
                       and ahora - self._ultimo[1] < self.AGRUPAR_S)
        fila = self.tk.Frame(self.interior, bg=FONDO)
        if clase == "usted":
            burbuja = Redondeado(fila, tema.TEMA, fondo=tema.BURBUJA, borde=tema.BURBUJA, radio=16, grosor=0, pad=5)
            if "voz" in str(quien).lower():
                # Lo que MILLER OYÓ (no lo que usted escribió) va marcado: así nunca parece un mensaje suyo escrito.
                self.tk.Label(burbuja.interior, text="Oído por el micrófono", font=FUENTE_PEQUENA, bg=tema.BURBUJA,
                              fg=GRIS, anchor="w").pack(fill="x", padx=9, pady=(2, 0))
            etiqueta = self.tk.Label(burbuja.interior, text=texto, font=FUENTE_CHAT, bg=tema.BURBUJA, fg=tema.TEXTO,
                                     justify="left", anchor="w")
            etiqueta.pack(padx=9, pady=3, anchor="w")
            burbuja.pack(side="right", padx=(60, 18), pady=(4 if seguido else 14, 0))
            factor, margen = 0.72, 110
        else:
            miller = clase == "miller"
            color = VERDE if miller else (AMBAR if str(quien).lower() == "supervisor" else GRIS)
            if not seguido:
                cabeza = self.tk.Frame(fila, bg=FONDO)
                cabeza.pack(fill="x", padx=(16, 16), pady=(14, 3))
                avatar = self.tk.Canvas(cabeza, width=20, height=20, bg=FONDO, highlightthickness=0)
                avatar.create_oval(1, 1, 19, 19, fill=tema.mezclar(FONDO, color, 0.22), outline=color)
                nombre = self._nombre_bonito() if miller else self.NOMBRES.get(str(quien).lower(), str(quien).title())
                avatar.create_text(10, 10.5, text=nombre[:1].upper(), fill=color, font=(FUENTE[0], 8, "bold"))
                avatar.pack(side="left")
                self.tk.Label(cabeza, text=nombre, font=FUENTE_NEGRITA, bg=FONDO, fg=tema.TEXTO if miller else color
                              ).pack(side="left", padx=(8, 0))
                from utilidades.reloj import hora_12
                hora = hora_12(cuando or datetime.now())
                if cuando is not None and cuando.date() != datetime.now().date():
                    hora = f"{cuando:%d/%m} · {hora}"
                self.tk.Label(cabeza, text=hora, font=FUENTE_PEQUENA, bg=FONDO,
                              fg=tema.mezclar(GRIS, FONDO, 0.2)).pack(side="left", padx=(8, 0))
            etiqueta = self.tk.Label(fila, text=texto, font=FUENTE_CHAT if miller else FUENTE, bg=FONDO,
                                     fg=tema.TEXTO if miller else GRIS, justify="left", anchor="w")
            etiqueta.pack(fill="x", padx=(44, 22), pady=(0, 2))
            factor, margen = 1.0, 72
        etiqueta.configure(wraplength=max(140, int((self._ancho - margen) * factor)))
        for widget in (etiqueta, fila):
            widget.bind("<Button-3>", lambda e, t=texto: self._abrir_menu(e, t))
        fila.pack(fill="x")
        self._mensajes.append((fila, etiqueta, factor, margen))
        while len(self._mensajes) > self.MAX_MENSAJES:
            self._mensajes.pop(0)[0].destroy()
        self._ultimo = (clase, ahora, quien)
        if restaurado:
            if abajo:
                self._bajar()
            return
        if clase == "usted":
            self._esperar_respuesta()
        elif clase == "miller":
            self._dejar_de_esperar()
        else:
            self._recolocar_puntos()
        if abajo or clase == "usted":
            self._bajar()
        if callable(self.al_mensaje):
            try:
                self.al_mensaje(clase)
            except Exception:
                pass

    def restaurar(self, mensajes):
        """La conversación guardada, al abrir MILLER: [(quien, texto, momento)] y una nota de que sigue."""
        if not mensajes or getattr(self, "_restaurado", False):
            return
        self._restaurado = True
        if self._vacio is not None:
            self._vacio.pack_forget()
        for quien, texto, momento in mensajes:
            self.anadir(quien, texto, momento=momento, restaurado=True)
        self.anadir("Contexto", "Conversación recuperada: seguimos donde la dejamos.", restaurado=True)
        self._bajar()

    def vaciar(self):
        """«Limpia el chat»: se va la conversación y vuelve el saludo."""
        for fila, *_ in self._mensajes:
            fila.destroy()
        self._mensajes, self._ultimo = [], None
        self._dejar_de_esperar()
        self._mostrar_aviso_lleno(False)
        if self._vacio is not None:
            self._vacio.pack(fill="x")
        self.zona.lienzo.yview_moveto(0)

    def cantidad(self):
        return len(self._mensajes)

    def textos(self):
        """Lo que hay en el chat, en orden (para pruebas y para copiar)."""
        return [m[1].cget("text") for m in self._mensajes]

    def enfocar(self):
        try:
            self.entrada.focus_set()
        except Exception:
            pass

    # ------------------------------------------------------------ «escribiendo…»
    def _esperar_respuesta(self):
        self._esperando = time.monotonic()
        self._recolocar_puntos()
        if self._puntos_fase == 0:
            self._animar_puntos()

    def _dejar_de_esperar(self):
        self._esperando = None
        self._escribiendo.pack_forget()

    def _recolocar_puntos(self):
        """Los puntos van siempre debajo del último mensaje."""
        if self._esperando is None:
            return
        self._escribiendo.pack_forget()
        self._escribiendo.pack(fill="x")

    def _animar_puntos(self):
        if self._esperando is None or time.monotonic() - self._esperando > self.ESPERA_RESPUESTA_S:
            self._dejar_de_esperar()
            self._puntos_fase = 0
            return
        self._puntos_fase += 1
        z = self._lienzo_puntos
        z.delete("all")
        for i in range(3):
            encendido = (self._puntos_fase % 3) == i
            z.create_oval(4 + i * 13, 6, 12 + i * 13, 14, fill=VERDE if encendido else VERDE_OSCURO, outline="")
        self.marco.after(380, self._animar_puntos)

    # ------------------------------------------------------------ desplazamiento y copiar
    def _al_fondo(self):
        try:
            return self.zona.lienzo.yview()[1] >= 0.98
        except Exception:
            return True

    def _bajar(self):
        def ir():
            try:
                self.interior.update_idletasks()
                self.zona._ajustar()
                self.zona.lienzo.yview_moveto(1.0)
            except Exception:
                pass
        self.marco.after_idle(ir)

    def _abrir_menu(self, evento, texto):
        self._para_copiar = texto
        try:
            self._menu.tk_popup(evento.x_root, evento.y_root)
        finally:
            self._menu.grab_release()

    def _copiar(self):
        self.marco.clipboard_clear()
        self.marco.clipboard_append(self._para_copiar)


class PanelInteraccion:
    """Vive en el hilo de Tk. El resto de MILLER le habla solo a través de una cola (seguro entre hilos).
    al_enviar(texto): se llama con cada orden escrita en la terminal (MILLER la ejecuta en otro hilo).
    al_redimensionar(): avisa a la ventana para que ajuste su alto al abrir o cerrar una página.
    al_cerrar(): cierra la ventana (PURGAR la usa al pedir la purga).
    Las respuestas de los botones van a la TERMINAL, nunca a la ventana MILLER."""
    MAX_LINEAS = 200

    def __init__(self, tk, raiz, ancho, alto, al_enviar=None, al_redimensionar=None, al_cerrar=None, al_purgar=None, emociones=None,
                 zona=None, en_uso=None, comandos=None):
        self.tk, self.raiz = tk, raiz
        self.al_enviar, self.al_redimensionar, self.al_cerrar = al_enviar, al_redimensionar, al_cerrar
        self.al_purgar = al_purgar          # la purga pide cerrar MILLER SIN cerrar la ventana todavía
        self._en_uso = en_uso if callable(en_uso) else (lambda: set())   # rutas que MILLER está usando
        self.cola = queue.Queue()
        self.historial = _leer_historial()
        self._borrador = ""                                    # lo escrito antes de empezar a subir por el historial
        self.pos_historial = len(self.historial)
        self._instantanea = None                       # última medición del disco y de los topes (la hace otro hilo)
        self._disco_medido, self._midiendo_disco = 0.0, False
        self._sellando = False
        self._alto_zona = None                         # alto que pide ahora la zona de INSTALACIÓN
        self.ancho = ancho
        self._nombrando = False                        # hay un guardado del nombre en curso (lo hace otro hilo)
        try:                                           # primera vez: el nombre se pone en la página INSTALACIÓN
            self.nombre_pendiente = not nombre_asistente.fijado()
        except Exception:
            self.nombre_pendiente = False
        _elegir_fuentes()
        barra = tk.Frame(raiz, bg=FONDO)
        barra.pack(fill="x")
        self.linea_animo = tk.Frame(raiz, bg=VERDE, height=2)      # toma el color del ánimo
        self.linea_animo.pack(fill="x")
        self.minis, self._animo_visto = [], None
        mini = self._crear_mini(barra, 30)
        if mini is not None:                           # el círculo de MILLER: un clic muestra la esencia
            mini.lienzo.pack(side="left", padx=(8, 4), pady=5)
            mini.lienzo.configure(cursor="hand2")
            mini.lienzo.bind("<Button-1>", lambda _e: self.mostrar(None))
            self.boton_esencia = mini.lienzo
        self.botones = {}
        for clave, texto in BOTONES:
            b = Pestana(barra, texto, lambda c=clave: self.alternar(c), tema.TEMA, FUENTE_NEGRITA, fondo=FONDO)
            b.pack(side="left", padx=3, pady=6)
            self.botones[clave] = b
        # Fecha y hora de 12 horas, a la derecha de la barra de páginas.
        self.etiqueta_reloj = tk.Label(barra, font=FUENTE, bg=FONDO, fg=GRIS)
        self.etiqueta_reloj.pack(side="right", padx=12, pady=2)
        self._pintar_reloj()
        # El punto de internet, a la DERECHA del robot (entre el robot y la fecha): verde, amarillo o rojo.
        self.red = PuntoRed(tk, barra, self._pulsar_red)
        self.red.lienzo.pack(side="right", padx=(6, 2))
        self.robot = BotonRobot(tk, barra, self._pulsar_robot)          # el agente supervisor: encendido mientras trabaja
        self.robot.lienzo.pack(side="right", padx=(8, 0))
        # Modo llamada: una píldora a la izquierda del robot, solo mientras dura («Miller, hablemos»).
        self.indicador_llamada = IndicadorLlamada(tk, barra, (tema.familia("ui"), 9, "bold"), self._pulsar_llamada)
        # Rótulo del agente, a la izquierda del robot: «trabajando» en verde, o en reposo con lo que falta para la revisión.
        self._robot_pedido, self._robot_ocupado, self._robot_vuelta = False, "", 0
        # Contenedor de páginas: solo se empaqueta cuando hay una abierta.
        self.marco = tk.Frame(zona if zona is not None else raiz, bg=FONDO, width=ancho, height=alto,
                              highlightthickness=0)
        self.marco.pack_propagate(False)
        # Barra del reproductor: fija abajo de la ventana MILLER. Va empaquetada antes que las páginas.
        self.comandos = comandos                  # órdenes de voz: la barra y la biblioteca las usan
        self.barra_reproductor = None
        self._audio = self._acciones_audio()          # un solo AccionesAudio: lo usan la barra y ENTORNO
        try:
            from interfaz.musica import BarraReproductor
            self.barra_reproductor = BarraReproductor(
                self.tk, self.marco, comandos, raiz,
                informar=self._informar_desde_hilo, acciones=self._audio)
        except Exception as error:
            print(f"[PANEL] Barra del reproductor no disponible: {error}")
        self._explorador = None                        # ENTORNO (con el Chat como vista) se monta al arrancar
        self.chat = None                               # el Chat: lo crea ENTORNO al montarse (_montar_chat)
        self._gestor_descargas = None                  # DESCARGAR MÚSICA: tres espacios (se crea con ENTORNO)
        self.emociones = emociones                     # las emociones de MILLER: las descargas le afectan
        self.paginas = {"perfil": self._pagina_miller(), "explorador": self._pagina_explorador()}
        self._montar_explorador()
        try:
            self._inactividad_s = max(0.0, float(getattr(configuracion, "INTERFAZ_INACTIVIDAD_S", 120)))
        except (TypeError, ValueError):
            self._inactividad_s = 120.0
        self._vigilar_robot()
        self._vigilar_red()
        self._ultima_actividad = time.monotonic()      # cualquier tecla o clic en la ventana lo renueva
        self.marco.bind_all("<Key>", self._marcar_actividad, add="+")
        self.marco.bind_all("<Button>", self._marcar_actividad, add="+")
        self.marco.bind_all("<MouseWheel>", self._marcar_actividad, add="+")
        self.marco.bind_all("<Motion>", self._marcar_movimiento, add="+")
        self.marco.after(1000, self._vigilar_inactividad)
        self.actual = None
        if self.nombre_pendiente:                      # saluda en el Chat y abre la página del nombre
            self.registrar("MILLER", configuracion.MENSAJE_SALUDO_PRIMERA_VEZ)
            self.cola.put(("mostrar", "instalacion"))
        self.actualizar_estado()                       # revisa en segundo plano; solo marca el botón
        self.raiz.after(150, self._atender_cola)
        self.raiz.after(REFRESCO_PAGINA_MS, self._refrescar_pagina)

    # ------------------------------------------------------------ páginas
    def _texto(self, padre, alto):
        t = self.tk.Text(padre, height=alto, bg=FONDO, fg=VERDE, insertbackground=VERDE, font=FUENTE, relief="flat",
                         wrap="word", highlightthickness=0, bd=0)
        t.tag_configure("tu", foreground="#d8ffd8")
        t.tag_configure("aviso", foreground=GRIS)
        t.configure(state="disabled")
        return t

    def restaurar_chat(self, mensajes):
        """Desde cualquier hilo: la conversación guardada vuelve al Chat al abrir MILLER."""
        self.cola.put(("ui", lambda m=list(mensajes): self.chat.restaurar(m) if getattr(self, "chat", None) else None))

    def contexto(self, estado):
        """Desde cualquier hilo: cómo va la ventana de contexto (la barrita del Chat y el aviso de chat lleno)."""
        self._contexto_estado = estado
        self.cola.put(("ui", lambda e=estado: self.chat.poner_contexto(e) if getattr(self, "chat", None) else None))

    def _montar_chat(self, marco):
        """El Chat (antes «terminal») dentro de 'marco': una vista de ENTORNO. Devuelve la vista."""
        self.chat = VistaChat(self.tk, marco, self._nombre_visible, al_enviar=self._enviar,
                              al_navegar=self._navegar, al_sugerir=self._sugerir, crear_cara=self._crear_mini)
        self.chat.marco.pack(fill="both", expand=True)
        self.entrada = self.chat.entrada
        if getattr(self, "_contexto_estado", None):
            self.chat.poner_contexto(self._contexto_estado)
        return self.chat

    def _sugerir(self, texto):
        """Una sugerencia del Chat vacío: se envía como si la hubiera escrito."""
        self.entrada.delete(0, "end")
        self.entrada.insert(0, texto)
        self._enviar()

    def _seccion_instalacion(self, padre):
        """INSTALACIÓN es una tarjeta de la página PERFIL, no una ventana aparte."""
        F = tema.TARJETA
        marco = self.tk.Frame(padre, bg=F)                # crece con lo que tiene: la página entera se desplaza
        self._marco_instalacion = marco
        marco.pack(side="top", fill="x", pady=(4, 0))
        # Nombre del asistente: solo la primera vez; se quita en cuanto queda fijado.
        self.bloque_nombre = self.tk.Frame(marco, bg=F, highlightthickness=1, highlightbackground=AMBAR)
        self.tk.Label(self.bloque_nombre, text=configuracion.MENSAJE_SALUDO_PRIMERA_VEZ, font=FUENTE, bg=F,
                      fg=AMBAR, justify="left", wraplength=max(200, self.ancho - 110)).pack(anchor="w", padx=8, pady=(6, 0))
        self.tk.Label(self.bloque_nombre, text="Nombre del asistente · se pone una sola vez", font=FUENTE_NEGRITA,
                      bg=F, fg=VERDE).pack(anchor="w", padx=8, pady=(4, 0))
        fila = self.tk.Frame(self.bloque_nombre, bg=F)
        fila.pack(fill="x", padx=8, pady=4)
        self.entrada_nombre = self.tk.Entry(fila, bg=FONDO, fg=tema.TEXTO, insertbackground=VERDE, font=FUENTE,
                                            relief="flat", highlightthickness=1, highlightbackground=tema.BORDE_SUAVE,
                                            highlightcolor=VERDE)
        self.entrada_nombre.pack(side="left", fill="x", expand=True, ipady=4)
        self.entrada_nombre.bind("<Return>", self._enviar_nombre)
        self.boton_nombre = BotonRedondeado(fila, "Guardar", self._enviar_nombre, tema.TEMA, FUENTE_NEGRITA, radio=8,
                                            fondo=F)
        self.boton_nombre.pack(side="left", padx=(6, 0))
        self.tk.Label(self.bloque_nombre, text="Vacío = Miller. Intro o Guardar lo guardan.", font=FUENTE_PEQUENA, bg=F,
                      fg=GRIS).pack(anchor="w", padx=8, pady=(0, 6))
        if self.nombre_pendiente:
            self.bloque_nombre.pack(fill="x", pady=(0, 12))
        # Componentes, botones, barras de progreso y bitácora: los lleva la sección, sobre el fondo de la tarjeta.
        self.inst = PaginaInstalacion(self, marco, dict(TEMA_INSTALACION, FONDO=F), FUENTE, FUENTE_NEGRITA)
        self.bitacora = self.inst.bitacora
        return marco

    def _pintar_reloj(self):
        """Fecha y hora (12 horas, a. m. / p. m.) en la barra de páginas. Se repinta cada segundo."""
        from datetime import datetime
        from utilidades.reloj import hora_12
        try:
            ahora = datetime.now()
            self.etiqueta_reloj.configure(text=f"{ahora:%d/%m/%Y}  {hora_12(ahora)}")
            self.raiz.after(1000, self._pintar_reloj)
        except Exception:
            pass

    def mostrar_tamano(self, texto):
        """Tamaño del programa (lo mide la ventana principal). PERFIL ya lo muestra repartido en la tarjeta Espacio."""
        try:
            self.etiqueta_tamano.configure(text="Programa: " + str(texto))
        except Exception:
            pass

    def _cambio_audio_desde_hilo(self):
        """Desde el hilo de una orden de audio: la ventana repinta la cola en su hilo, sin esperar."""
        self.cola.put(("ui", self._refrescar_entorno))

    def _refrescar_entorno(self):
        if self._explorador is not None:
            try:
                self._explorador.refrescar_cola()
            except Exception as error:
                print(f"[ENTORNO] No pude repintar la cola: {error}")

    def _informar_entorno(self, texto):
        """Mensajes de ENTORNO (explorador y cola): van a la terminal, como las órdenes de voz. Desde cualquier hilo."""
        self.cola.put(("ui", lambda t=texto: self.registrar("ENTORNO", t)))

    def _pagina_explorador(self):
        """Página EXPLORADOR: el explorador de archivos de MILLER dentro de la ventana (se monta al abrirla)."""
        return self.tk.Frame(self.marco, bg=FONDO)

    def _tarjeta(self, padre, titulo, subtitulo=""):
        """Una tarjeta de PERFIL: fondo suave, borde fino y esquinas redondeadas. Devuelve su interior."""
        t = Redondeado(padre, tema.TEMA, fondo=tema.TARJETA, borde=tema.BORDE_SUAVE, radio=14, grosor=1, pad=1)
        t.pack(side="top", fill="x", padx=14, pady=(0, 12))
        interior = self.tk.Frame(t.interior, bg=tema.TARJETA)
        interior.pack(fill="both", expand=True, padx=14, pady=12)
        self.tk.Label(interior, text=titulo, font=FUENTE_SECCION, bg=tema.TARJETA, fg=tema.TEXTO, anchor="w").pack(fill="x")
        if subtitulo:
            self.tk.Label(interior, text=subtitulo, font=FUENTE_PEQUENA, bg=tema.TARJETA, fg=GRIS, anchor="w",
                          justify="left").pack(fill="x", pady=(1, 4))
        return interior

    def _barra(self, padre, alto=6, fondo=None):
        lienzo = self.tk.Canvas(padre, height=alto, bg=fondo or tema.TARJETA, highlightthickness=0, bd=0)
        lienzo.bind("<Configure>", lambda e, z=lienzo: self._redibujar(z))
        return lienzo

    def _pagina_miller(self):
        """Página PERFIL, de arriba abajo y con desplazamiento: su cara, nombre, ánimo y sello, con PURGAR y SELLAR; la
        tarjeta «Espacio» (lo consumido frente al total y UNA barra por colores con en qué se va: su mente, lo que sabe,
        su yo, su voz y oído, las canciones y lo demás); e INSTALACIÓN."""
        marco = self.tk.Frame(self.marco, bg=FONDO)
        pagina = ZonaDesplazable(marco, tema.TEMA)
        pagina.marco.pack(side="top", fill="both", expand=True)
        contenido = pagina.interior
        self.lienzo, self.interior = pagina.lienzo, contenido
        # Cabecera: cara, nombre, ánimo y sello; a la derecha, las acciones.
        cabecera = self.tk.Frame(contenido, bg=FONDO)
        cabecera.pack(side="top", fill="x", padx=18, pady=(16, 14))
        avatar = self._crear_mini(cabecera, 64)                # su cara, con lo que siente ahora
        if avatar is not None:
            avatar.lienzo.pack(side="left", padx=(0, 12))
        acciones = self.tk.Frame(cabecera, bg=FONDO)
        acciones.pack(side="right", anchor="n", pady=(4, 0))
        cabecera_texto = self.tk.Frame(cabecera, bg=FONDO)
        cabecera_texto.pack(side="left", fill="x", expand=True)
        self.tk.Label(cabecera_texto, text=self._nombre_visible(), font=FUENTE_TITULO, bg=FONDO, fg="#ffffff",
                      anchor="w").pack(fill="x")
        self.etiqueta_animo = self.tk.Label(cabecera_texto, text="", font=FUENTE, bg=FONDO, fg=VERDE, anchor="w")
        self.etiqueta_animo.pack(fill="x", pady=(1, 0))
        self.etiqueta_sello = self.tk.Label(cabecera_texto, text="Sello: comprobando…", font=FUENTE_PEQUENA, bg=FONDO,
                                            fg=GRIS, anchor="w")
        self.etiqueta_sello.pack(fill="x", pady=(3, 0))
        self.etiqueta_tamano = self.tk.Label(cabecera_texto, text="", font=FUENTE_PEQUENA, bg=FONDO, fg=GRIS, anchor="w")
        self.boton_purgar = BotonRedondeado(acciones, "Purgar", self._pulsar_purgar, tema.TEMA, FUENTE_NEGRITA, solido=False,
                                            radio=10, padx=16, pady=6)
        self.boton_purgar.pack(side="left", padx=(0, 6))
        self.boton_sellar = BotonRedondeado(acciones, "Sellar", self._pulsar_sellar, tema.TEMA, FUENTE_NEGRITA, radio=10,
                                            padx=16, pady=6)
        self.boton_sellar.pack(side="left")
        # Espacio: lo consumido frente al total, y UNA barra repartida por colores con en qué se va.
        espacio = self._tarjeta(contenido, "Espacio")
        linea = self.tk.Frame(espacio, bg=tema.TARJETA)
        linea.pack(fill="x", pady=(4, 0))
        self.tk.Label(linea, text="Consumido", font=FUENTE, bg=tema.TARJETA, fg=GRIS).pack(side="left")
        self.espacio_texto = self.tk.Label(linea, text="", font=FUENTE_NEGRITA, bg=tema.TARJETA, fg=tema.TEXTO, anchor="e")
        self.espacio_texto.pack(side="right")
        self.desglose_barra = self.tk.Canvas(espacio, height=10, bg=tema.TARJETA, highlightthickness=0, bd=0)
        self.desglose_barra.pack(fill="x", pady=(8, 0))
        self.desglose_barra.bind("<Configure>", lambda e: self._pintar_desglose(forzar=True))
        leyenda = self.tk.Frame(espacio, bg=tema.TARJETA)
        leyenda.pack(fill="x", pady=(10, 0))
        leyenda.columnconfigure(0, weight=1, uniform="leyenda")
        leyenda.columnconfigure(1, weight=1, uniform="leyenda")
        self._leyenda = {}
        for i, (clave, nombre, color) in enumerate(PARTES_ESPACIO):     # cada color dice en qué se va y cuánto
            celda = self.tk.Frame(leyenda, bg=tema.TARJETA)
            celda.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, 16 if i % 2 == 0 else 0), pady=3)
            punto = self.tk.Canvas(celda, width=10, height=10, bg=tema.TARJETA, highlightthickness=0)
            punto.create_oval(1, 1, 9, 9, fill=color, outline="")
            punto.pack(side="left", padx=(0, 7))
            self.tk.Label(celda, text=nombre, font=FUENTE, bg=tema.TARJETA, fg=tema.TEXTO_SUAVE).pack(side="left")
            valor = self.tk.Label(celda, text="…", font=FUENTE_NEGRITA, bg=tema.TARJETA, fg=tema.TEXTO, anchor="e")
            valor.pack(side="right")
            self._leyenda[clave] = valor
        self.disco_libre = self.tk.Label(espacio, text="", font=FUENTE_PEQUENA, bg=tema.TARJETA, fg=GRIS, anchor="w")
        self.disco_libre.pack(fill="x", pady=(10, 0))
        self._desglose, self._desglose_visto = None, None
        # INSTALACIÓN, en su tarjeta.
        self.dialogo = Dialogo(marco, TEMA_INSTALACION, FUENTE)      # preguntas de PERFIL, dentro de la página
        self._seccion_instalacion(self._tarjeta(contenido, "Instalación", "Lo que necesita para oír, hablar y sonar."))
        return marco

    def _informar_reproductor(self, texto):
        """Respuesta de un control (barra o biblioteca): queda en la terminal igual que una orden de voz."""
        self.registrar("MILLER", texto)
        if getattr(self, "actual", None) == "explorador" and self._explorador is not None:
            self._explorador.recargar()          # la cola o la papelera pueden haber cambiado la lista

    def _informar_desde_hilo(self, texto):
        """Desde otro hilo: la respuesta llega a la ventana por la cola y se escribe en su hilo."""
        self.cola.put(("ui", lambda: self._informar_reproductor(texto)))

    def _acciones_audio(self):
        from interfaz.musica import AccionesAudio
        return AccionesAudio(self.comandos, informar=self._informar_desde_hilo,
                             cambio=self._cambio_audio_desde_hilo)

    def _montar_explorador(self):
        """Monta ENTORNO al arrancar: el explorador y la TERMINAL en su columna izquierda (se ve al abrir la página)."""
        try:
            from interfaz.entorno import ExploradorArchivos
            from utilidades import gestor_descargas
            self._gestor_descargas = gestor_descargas.compartido(informar=self._informar_desde_hilo,
                                                                 evento=self._evento_descarga)
            self._explorador = ExploradorArchivos(self.paginas["explorador"], configuracion.RUTA_BASE,
                                                  TEMA_INSTALACION, FUENTE, en_uso=self._en_uso,
                                                  audio=self._audio,
                                                  panel_terminal=self._montar_chat,
                                                  informar=self._informar_entorno,
                                                  gestor_descargas=self._gestor_descargas)
        except Exception as error:
            print(f"[PANEL] ENTORNO no disponible: {error}")

    def _evento_descarga(self, tipo, detalle=""):
        """Una descarga que acaba bien o mal le afecta a MILLER. Se llama desde el hilo de la descarga (Emociones tiene su cerrojo)."""
        if self.emociones is not None:
            self.emociones.registrar_evento(tipo, detalle)

    def _mostrar_explorador(self):
        """Al abrir ENTORNO: se actualiza el contenido (el explorador ya está montado)."""
        if self._explorador is None:
            print("[PANEL] ENTORNO no está montado")
            return
        self._explorador.al_mostrar()

    def _ajustar_zona(self):
        """PERFIL entera se desplaza (rueda o barra): ya no hay una zona aparte que medir. Nunca cambia la ventana."""
        return False

    def _marcar_actividad(self, _evento=None):
        self._ultima_actividad = time.monotonic()

    def _marcar_movimiento(self, evento=None):
        """El movimiento del ratón cuenta solo si ocurre dentro de la página abierta."""
        try:
            if str(evento.widget).startswith(str(self.marco)):
                self._ultima_actividad = time.monotonic()
        except Exception:
            pass

    def _pagina_ocupada(self):
        """Hay algo en marcha que no se debe cortar (una copia, un pegado): la página no se cierra sola."""
        return self.actual == "explorador" and self._explorador is not None and self._explorador.ocupado()

    def _vigilar_inactividad(self):
        """Si nadie toca la ventana durante INTERFAZ_INACTIVIDAD_S, la página se cierra y vuelve el fondo."""
        try:
            if (self.actual is not None and self._inactividad_s > 0
                    and time.monotonic() - self._ultima_actividad > self._inactividad_s
                    and not self._pagina_ocupada()):
                self.mostrar(None)
            self.marco.after(1000, self._vigilar_inactividad)
        except Exception:
            pass

    def alternar(self, clave):
        """Un clic abre la página; otro clic en el mismo botón la cierra y vuelve la esencia."""
        clave = ALIAS.get(clave, clave)
        self.mostrar(None if clave == self.actual else clave)

    def mostrar(self, clave):
        if clave in AL_CHAT and self._explorador is not None:     # «terminal»/«chat»: ENTORNO abierto en el Chat
            self._explorador.ir_chat()
        clave = ALIAS.get(clave, clave)
        if clave == self.actual:
            return
        anterior = self.actual
        if clave is None:
            # Se cierra deslizándose hacia la derecha y deja ver la esencia; al acabar, se quita de verdad.
            pagina = self.paginas.get(anterior)

            def cerrar():
                if self.actual is None:
                    if pagina is not None:
                        pagina.pack_forget()
                    self.marco.place_forget()
            tema.deslizar(self.marco, 0.0, 1.0, al_terminar=cerrar, x=0, y=0)
        else:
            destino = self.paginas[clave]
            for otra in self.paginas.values():                  # también la que se estaba cerrando
                if otra is not destino:
                    otra.pack_forget()
            self.marco.lift()
            self._ultima_actividad = time.monotonic()
            destino.pack(fill="both", expand=True)              # la página va primero: así nunca se queda vacía
            cerrada = anterior is None
            if cerrada:                                         # entra deslizándose desde la derecha
                tema.deslizar(self.marco, 1.0, 0.0, x=0, y=0)
            else:                                               # PERFIL ↔ ENTORNO: el velo se retira hacia un lado
                tema.deslizar(self.marco, 0.0, 0.0, x=0, y=0, duracion_ms=1)
                orden = list(self.paginas)
                tema.barrido(self.marco, -1 if orden.index(clave) > orden.index(anterior) else 1)
        self.actual = clave
        self._pintar_botones()
        if clave == "perfil":
            self.actualizar_estado()
            if self.nombre_pendiente:
                self.entrada_nombre.focus_set()
            self._pintar_espacio()
            self._medir_disco()
            self._comprobar_sello()
            self._ajustar_zona()
        elif clave == "explorador":
            self._mostrar_explorador()
        if callable(self.al_redimensionar):
            self.al_redimensionar()

    def _nombre_visible(self):
        try:
            return str(nombre_asistente.clave()).upper() if nombre_asistente.fijado() else "MILLER"
        except Exception:
            return "MILLER"

    # ------------------------------------------------------------ ánimo (lo manda la esencia, en el hilo de Tk)
    def _crear_mini(self, padre, lado):
        """La cara de MILLER en pequeño. Si no se puede dibujar, la ventana sigue sin ella."""
        try:
            from interfaz.esencia import RostroMini
            mini = RostroMini(self.tk, padre, lado, FONDO)
        except Exception as error:
            print(f"[PANEL] Cara pequeña no disponible: {error}")
            return None
        self.minis.append(mini)
        return mini

    def pintar_animo(self, estado, colores):
        """Lleva el ánimo a toda la ventana: la línea de la barra, la cara pequeña, el botón activo y el PERFIL."""
        clave = (estado.get("emocion"), estado.get("motivo"), colores, self.actual)
        if clave == self._animo_visto:
            return
        self._animo_visto = clave
        for mini in self.minis:
            mini.pintar(estado, colores)
        self._color_animo = colores
        self.linea_animo.configure(bg=tema.mezclar(colores[0], colores[2], 0.45))
        motivo = str(estado.get("motivo") or "")
        texto = tema.nombre_animo(estado.get("emocion", "calma")) + (f" · {motivo}" if motivo else "")
        self.etiqueta_animo.configure(text=texto if len(texto) <= 64 else texto[:63] + "…", fg=colores[2])
        self._pintar_botones()

    def _pintar_botones(self):
        nombres = dict(BOTONES)
        centro, _, luz = getattr(self, "_color_animo", (VERDE_OSCURO, FONDO, VERDE))
        if getattr(self, "boton_esencia", None) is not None:   # el círculo se ve activo cuando se ve la esencia
            self.boton_esencia.configure(bg=tema.mezclar(FONDO, centro, 0.55) if self.actual is None else FONDO)
        for nombre, pestana in self.botones.items():
            activo = nombre == self.actual
            alerta = bool(nombre == "perfil" and self.nombre_pendiente)
            pestana.pintar(activo, alerta, tema.mezclar(FONDO, centro, 0.55), luz)
        del nombres

    # ------------------------------------------------------------ nombre del asistente (solo la primera vez)
    def _enviar_nombre(self, _evento=None):
        """ENVIAR o Enter: pone el nombre. Vacío = el predeterminado. El guardado va en otro hilo."""
        if self._nombrando or not self.nombre_pendiente:
            return "break"
        texto = self.entrada_nombre.get().strip() or configuracion.NOMBRE_PREDETERMINADO
        self._nombrando = True

        def trabajo():
            try:
                ok, resultado = nombre_asistente.fijar(texto)
            except Exception as error:
                ok, resultado = False, f"No pude guardar el nombre ({error})."
            self.cola.put(("nombre", (ok, resultado)))
        en_hilo(trabajo, "MILLER-Nombre")
        return "break"

    def _resultado_nombre(self, ok, resultado):
        """La respuesta del guardado va al Chat. Con el nombre fijado, el campo desaparece."""
        self._nombrando = False
        if not ok:
            try:
                fijado = nombre_asistente.fijado()
            except Exception:
                fijado = False
            if fijado:                                 # ya estaba puesto: no vuelve a pedirse
                self.nombre_pendiente = False
                self.bloque_nombre.pack_forget()
                self.mostrar("terminal")
            self.registrar("MILLER", f"Negativo. {resultado}")
            return
        self.nombre_pendiente = False
        self.bloque_nombre.pack_forget()
        self.entrada_nombre.delete(0, "end")
        self.registrar("MILLER", f"Afirmativo, señor. Desde ahora me llamo {resultado}.")
        self.mostrar("terminal")

    # ------------------------------------------------------------ chat (escribir a MILLER)
    def _enviar(self, _evento=None):
        texto = self.entrada.get().strip()
        if not texto:
            return "break"
        self.entrada.delete(0, "end")
        if not self.historial or self.historial[-1] != texto:
            self.historial.append(texto)
            self.historial = self.historial[-HISTORIAL_MAXIMO:]
            _guardar_historial(self.historial)
        self.pos_historial = len(self.historial)
        self._borrador = ""
        if callable(self.al_enviar):
            try:
                self.al_enviar(texto)                  # la orden aparece como "Tú:" cuando MILLER la toma
            except Exception as error:
                self.chat.anadir("AVISO", f"Error: {error}")
        else:
            self.chat.anadir("AVISO", "Escribir a MILLER no está disponible ahora.")
        return "break"

    def _navegar(self, paso):
        """Flechas: ↑ va a órdenes anteriores, ↓ a las siguientes; al final vuelve lo que estaba escribiendo."""
        if not self.historial:
            return "break"
        if self.pos_historial >= len(self.historial) and paso < 0:
            self._borrador = self.entrada.get()
        self.pos_historial = max(0, min(len(self.historial), self.pos_historial + paso))
        self.entrada.delete(0, "end")
        if self.pos_historial < len(self.historial):
            self.entrada.insert(0, self.historial[self.pos_historial])
        else:
            self.entrada.insert(0, self._borrador)
        self.entrada.icursor("end")
        return "break"

    # ------------------------------------------------------------ MILLER: acciones y disco
    def _pulsar_purgar(self):
        """PURGAR abre un panel: qué olvidar (cada parte con lo que ocupa), qué no se toca y, si la hay, recuperar la copia de
        la última purga. Se hace al cerrarse MILLER, con todo parado, y antes se guarda una copia."""
        from utilidades import purga
        tamanos = purga.medir()
        opciones = [(clave, f"{titulo} · {tamano_legible(tamanos.get(clave, 0))}", True) for clave, titulo, _a in purga.GRUPOS]
        copia = purga.ultimo_respaldo()
        otro = ("RECUPERAR LO DE LA ÚLTIMA PURGA", self._pedir_recuperacion) if copia else None
        self.dialogo.elegir("PURGAR", "Marque lo que MILLER debe olvidar. Antes de borrar guarda una copia, que puede recuperar aquí "
                            f"durante {purga.DIAS_RESPALDO} días. No se tocan sus canciones, la papelera, las alarmas ni el código. "
                            "MILLER se cerrará para hacerlo.", opciones, self._purgar, "PURGAR Y CERRAR", otro)
        return "break"

    def _purgar(self, grupos):
        from utilidades import purga
        purga.pedir(grupos)
        self._cerrar_para_purga("Purga pedida: me despido, guardo una copia y olvido lo que marcó. Reábrame después, señor.")

    def _pedir_recuperacion(self):
        from utilidades import purga
        copia = purga.ultimo_respaldo()

        def recuperar():
            purga.pedir_recuperacion()
            self._cerrar_para_purga("Me cierro y dejo mis datos como estaban antes de la purga. Reábrame después, señor.")
        self.dialogo.confirmar("RECUPERAR", f"Se pondrán los datos de la copia {copia.stem} encima de los de ahora. Lo que MILLER aprendió "
                               "desde entonces en esas partes se pierde.", recuperar, "RECUPERAR Y CERRAR")

    def _cerrar_para_purga(self, texto):
        self.registrar("MILLER", texto)
        self.cola.put(("mostrar", "terminal"))
        if callable(self.al_purgar):
            self.al_purgar()                     # MILLER se despide, funde la música y cierra la ventana al final

    def _con_sello(self, despues):
        """Compara el código con el sello en otro hilo y llama a despues(estado) en el de la ventana."""
        def trabajo():
            from utilidades import seguridad
            try:
                estado = seguridad.estado_sello()
            except Exception as error:
                estado = {"error": str(error)}
            self.cola.put(("ui", lambda: despues(estado)))
        en_hilo(trabajo, "MILLER-Sello")

    def _comprobar_sello(self):
        self._con_sello(self._pintar_sello)

    def _pintar_sello(self, e):
        if e.get("error"):
            texto, color = "Sello: no se pudo comprobar", AMBAR
        elif not e["sellado"]:
            texto, color = "Sello: sin poner", AMBAR
        else:
            n = len(e["cambiados"]) + len(e["nuevos"]) + len(e["borrados"])
            fecha = f"{e['sellado'][8:10]}/{e['sellado'][5:7]}/{e['sellado'][:4]}"
            texto, color = (f"Sello del {fecha} · {n} {'cambio' if n == 1 else 'cambios'}", AMBAR) if n else (f"Sello intacto · {fecha}", VERDE)
        self.etiqueta_sello.configure(text=texto, fg=color)

    def _pulsar_sellar(self):
        """SELLAR enseña primero qué archivos del código cambiaron desde el último sello; solo al aceptar se guarda el nuevo."""
        if self._sellando:
            return "break"
        self._sellando = True
        self.etiqueta_sello.configure(text="Sello: comprobando…", fg=GRIS)
        self._con_sello(self._preguntar_sello)
        return "break"

    def _preguntar_sello(self, e):
        self._sellando = False
        self._pintar_sello(e)
        if e.get("error"):
            self.registrar("MILLER", f"Negativo. No pude comprobar el código: {e['error']}")
            return
        cambios = [("cambió", n) for n in e["cambiados"]] + [("nuevo", n) for n in e["nuevos"]] + [("borrado", n) for n in e["borrados"]]
        if not e["sellado"]:
            texto = f"El código no tiene sello. Sellar guarda la huella de sus {e['archivos']} archivos para avisarle si alguno cambia."
        elif not cambios:
            self.dialogo.mostrar("SELLO INTACTO", f"Ninguno de los {e['archivos']} archivos cambió desde el último sello. No hace falta sellar.")
            return
        else:
            lista = "\n".join(f"  · {n} ({que})" for que, n in cambios[:10]) + (f"\n  … y {len(cambios) - 10} más" if len(cambios) > 10 else "")
            texto = f"Desde el último sello:\n\n{lista}\n\nSelle solo si reconoce estos cambios (una actualización, o algo que hizo usted)."
        self.dialogo.confirmar("SELLAR EL CÓDIGO", texto, self._sellar, "SELLAR")

    def _sellar(self):
        def trabajo():
            from utilidades import seguridad
            try:
                texto = f"Código sellado: {seguridad.sellar_codigo()} archivos. Avisaré si alguno cambia sin que usted lo diga."
            except Exception as error:
                texto = f"Negativo. No se pudo sellar el código: {error}"
            self.cola.put(("ui", lambda: (self.registrar("MILLER", texto), self._comprobar_sello())))
        en_hilo(trabajo, "MILLER-Sello")

    # ------------------------------------------------------------ el robot del supervisor
    def _pulsar_robot(self):
        """Pide una revisión ahora; si el supervisor estaba parado o en pausa, lo enciende. La respuesta va a la TERMINAL."""
        if self.comandos is None or not hasattr(self.comandos, "activar_supervisor"):
            self.registrar("MILLER", "Negativo. El supervisor no está disponible.")
            return
        self._robot_pedido = True

        def trabajo():
            try:
                texto = self.comandos.activar_supervisor()
            except Exception as error:
                texto = f"Negativo. No pude activar el supervisor: {error}"
            self.cola.put(("ui", lambda: self.registrar("MILLER", texto)))
        en_hilo(trabajo, "MILLER-Robot")

    def llamada(self, restante):
        """Desde cualquier hilo: empezó o sigue el modo llamada (restante = segundos hasta colgar solo) o terminó (None)."""
        self.cola.put(("ui", lambda r=restante: self._pintar_llamada(r)))

    def _pintar_llamada(self, restante):
        ind = self.indicador_llamada
        ind.poner(restante)
        if restante is None:
            ind.lienzo.pack_forget()
        elif not ind.lienzo.winfo_ismapped():
            ind.lienzo.pack(side="right", padx=(6, 0), after=self.robot.lienzo)

    def _pulsar_llamada(self):
        """Clic en «En llamada»: cuelga, como si usted escribiera «fin de la llamada»."""
        if callable(self.al_enviar):
            try:
                self.al_enviar("fin de la llamada")
            except Exception as error:
                print(f"[PANEL] Llamada: {error}")

    def _vigilar_red(self):
        """Cada segundo pinta el punto de internet con lo que diga el vigilante (que mide en su propio hilo), y la cuenta
        atrás del modo llamada si lo hay."""
        try:
            if self.indicador_llamada.activo():
                self.indicador_llamada.pintar()
        except Exception as error:
            print(f"[PANEL] Llamada: {error}")
        try:
            if getattr(self, "_vigilante_red", None) is None:
                from utilidades import conexion
                self._vigilante_red = conexion.vigilante()
            self.red.pintar(self._vigilante_red.estado())
        except Exception as error:
            print(f"[PANEL] Punto de internet: {error}")
        self.raiz.after(1000, self._vigilar_red)

    def _pulsar_red(self):
        """Un clic en el punto: el Chat dice cómo está la conexión (y se vuelve a medir en segundo plano)."""
        vigilante = getattr(self, "_vigilante_red", None)
        if vigilante is None:
            return
        self.registrar("MILLER", vigilante.describir())

        def medir():
            vigilante.vuelta()
        en_hilo(medir, "MILLER-InternetYa")

    def _vigilar_robot(self):
        """Dos veces por segundo mira si el supervisor trabaja: el robot se enciende y, al terminar, la TERMINAL dice qué hizo."""
        try:
            sup = getattr(self.comandos, "supervisor", None)
            vivo = sup is not None and sup.esta_activo()
            fase = sup.ocupado() if vivo else ""
            vuelta = sup.vueltas() if vivo else 0
            termino = vuelta != self._robot_vuelta               # una revisión corta puede caber entre dos miradas
            self._robot_vuelta = vuelta
            activo = vivo and not sup.esta_pausado()
            self.robot.pintar("trabaja" if activo and (fase or termino) else "apagado")
            if (self._robot_ocupado or termino) and not fase:
                hecho = self.comandos.resumen_supervisor(sup.recoger_acciones() if sup is not None else ())
                if hecho or self._robot_pedido:
                    self.registrar("SUPERVISOR", f"Revisión terminada: {hecho}." if hecho else "Revisión terminada: todo en orden, señor.")
                self._robot_pedido = False
            self._robot_ocupado = fase
        except Exception as error:
            print(f"[PANEL] Robot del supervisor: {error}")
        self.raiz.after(500, self._vigilar_robot)

    def _pintar_espacio(self):
        """Lo que MILLER ocupa (asistente más archivos) frente a su tope, y el disco. Las cifras son de la última
        medición (cuota.instantanea y cuota.desglose), que corre en otro hilo."""
        s = self._instantanea
        if s is None:
            self.espacio_texto.configure(text="midiendo…", fg=tema.TEXTO)
            self.disco_libre.configure(text="")
        else:
            usado = s["uso"]["asistente"] + s["uso"]["archivos"]
            tope = s["limites"]["asistente"] + s["limites"]["archivos"]
            fraccion = usado / tope if tope else 1.0
            color = tema.TEXTO if fraccion < 0.8 else (AMBAR if fraccion < 0.95 else ROJO)
            pct = fraccion * 100
            porcentaje = ("menos del 0,1 %" if 0 < pct < 0.1 else f"{pct:.1f} %".replace(".", ",") if pct < 10
                          else f"{round(pct)} %")
            self.espacio_texto.configure(text=f"{tamano_legible(usado)} de {tamano_legible(tope)} · {porcentaje}", fg=color)
            self.disco_libre.configure(text=f"Disco: {tamano_legible(s['libre'])} libres de {tamano_legible(s['total'])}")
        self._pintar_desglose()

    def _pintar_desglose(self, forzar=False):
        """La barra del espacio, repartida por colores (cada tramo, lo que ocupa una parte), y su leyenda con el tamaño
        de cada una. Solo se repinta si cambió algo."""
        d = self._desglose
        z = self.desglose_barra
        ancho, alto = max(z.winfo_width(), 1), max(z.winfo_height(), 1)
        visto = (tuple(sorted(d.items())) if d else None, ancho)
        if visto == self._desglose_visto and not forzar:
            return
        self._desglose_visto = visto
        z.delete("all")
        r = alto / 2
        if not d:
            tema.redondear(z, 0, 0, ancho, alto, r, fill=tema.BORDE_SUAVE)
            return
        d = dict(d)
        d["otros"] = d.get("otros", 0) + d.get("yo", 0)      # «Su yo» no tiene leyenda propia: va con «Otros»
        total = sum(d.get(k, 0) for k, *_ in PARTES_ESPACIO)
        for clave, valor in self._leyenda.items():
            n = d.get(clave, 0)
            parte = f" · {round(100 * n / total)} %" if total and n and n * 100 >= total else ""
            valor.configure(text=(tamano_legible(n) + parte) if n else "—")
        tramos = [(d.get(k, 0), color) for k, _n, color in PARTES_ESPACIO if d.get(k, 0)]
        if not total or not tramos:
            tema.redondear(z, 0, 0, ancho, alto, r, fill=tema.BORDE_SUAVE)
            return
        # Cada parte visible aunque sea pequeña (al menos 5 px); las grandes ceden lo que haga falta.
        minimo = 7.0
        largos = [max(minimo, ancho * n / total) for n, _ in tramos]
        sobra = sum(largos) - ancho
        if sobra > 0:
            grandes = [i for i, l in enumerate(largos) if l > minimo]
            peso = sum(largos[i] - minimo for i in grandes) or 1
            for i in grandes:
                largos[i] -= sobra * (largos[i] - minimo) / peso
        # Tramos rectos y los dos extremos redondos (un círculo del color del primero y del último).
        x = 0.0
        for (_n, color), largo in zip(tramos, largos):
            z.create_rectangle(max(x, r), 0, min(x + largo, ancho - r), alto, fill=color, outline="")
            x += largo
        z.create_oval(0, 0, alto, alto, fill=tramos[0][1], outline="")
        z.create_oval(ancho - alto, 0, ancho, alto, fill=tramos[-1][1], outline="")
        if len(tramos) > 1:
            z.create_rectangle(r, 0, min(largos[0], ancho - r), alto, fill=tramos[0][1], outline="")
        x = 0.0
        for largo in largos[:-1]:                                      # separación fina entre tramos
            x += largo
            z.create_line(x, 0, x, alto, fill=tema.TARJETA, width=2)

    def _dibujar_barra(self, lienzo, fraccion, color=VERDE, fondo=None):
        lienzo.dato = (max(0.0, min(1.0, fraccion)), color, fondo or tema.BORDE_SUAVE)
        pintar_progreso(lienzo, lienzo.dato[0], color, fondo=lienzo.dato[2])

    def _redibujar(self, lienzo):
        fraccion, color, fondo = getattr(lienzo, "dato", (0.0, VERDE, tema.BORDE_SUAVE))
        self._dibujar_barra(lienzo, fraccion, color, fondo)

    def _medir_disco(self):
        """Mide el disco y los topes en otro hilo (recorrer las carpetas puede tardar). Se repite cada pocos segundos."""
        if self._midiendo_disco:
            return
        self._midiendo_disco = True
        self._disco_medido = time.monotonic()

        def trabajo():
            try:
                from utilidades import cuota
                self._instantanea = cuota.instantanea()
                self._desglose = cuota.desglose()            # mente, lo que sabe, su yo… (como mucho cada minuto)
            except Exception as error:
                print(f"[INTERFAZ] Disco: {error}")
            finally:
                self._midiendo_disco = False
        en_hilo(trabajo, "MILLER-Disco")

    def _refrescar_pagina(self):
        """Cada 0,7 s, con la página PERFIL abierta: repinta el espacio y vuelve a medir cuando toca."""
        try:
            if self.actual == "perfil":
                self._pintar_espacio()
                if self._ajustar_zona() and callable(self.al_redimensionar):
                    self.al_redimensionar()
                if time.monotonic() - self._disco_medido > REFRESCO_DISCO_S:
                    self._medir_disco()
        except Exception as error:
            print(f"[INTERFAZ] Página MILLER: {error}")
        self.raiz.after(REFRESCO_PAGINA_MS, self._refrescar_pagina)

    # ------------------------------------------------------------ instalación
    def actualizar_estado(self):
        """Vuelve a mirar qué hay instalado. La página INSTALACIÓN pinta el resultado (✓ verde / ✗ rojo)."""
        self.inst.revisar()

    # ------------------------------------------------------------ desde cualquier hilo
    def registrar(self, quien, texto):
        """Un mensaje para el Chat (de usted, de MILLER, del agente…). Seguro desde cualquier hilo."""
        self.cola.put(("registro", (str(quien), str(texto))))

    def _anadir(self, widget, linea, etiqueta=None):
        widget.configure(state="normal")
        widget.insert("end", linea + "\n", (etiqueta,) if etiqueta else ())
        lineas = int(widget.index("end-1c").split(".")[0])
        if lineas > self.MAX_LINEAS:
            widget.delete("1.0", f"{lineas - self.MAX_LINEAS}.0")
        widget.see("end")
        widget.configure(state="disabled")

    def limpiar_terminal(self):
        """Pide vaciar el Chat. Es seguro desde cualquier hilo: pasa por la cola."""
        self.cola.put(("limpiar", None))

    limpiar_chat = limpiar_terminal

    def _vaciar(self, widget):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.configure(state="disabled")

    def _atender_cola(self):
        """Procesa como mucho 20 mensajes por vuelta: la ventana nunca se satura."""
        for _ in range(20):
            try:
                tipo, dato = self.cola.get_nowait()
            except queue.Empty:
                break
            try:
                if tipo == "registro":
                    if self.chat is not None:
                        self.chat.anadir(*dato)
                    else:
                        print(f"[CHAT] {dato[0]}: {dato[1]}")
                elif tipo == "bitacora":
                    self._anadir(self.bitacora, dato)
                    if getattr(self, "inst", None) is not None:
                        self.inst.mostrar_bitacora()
                elif tipo == "ui":                       # cambio de la página de instalación, siempre en este hilo
                    dato()
                elif tipo == "mostrar":
                    self.mostrar(dato)
                elif tipo == "nombre":
                    self._resultado_nombre(*dato)
                elif tipo == "limpiar":
                    if self.chat is not None:
                        self.chat.vaciar()
            except Exception as error:
                print(f"[INTERFAZ] Panel: {error}")
                try:                                    # que el error también se vea en la ventana
                    self._anadir(self.bitacora, f"Error en la ventana: {error}")
                except Exception:
                    pass
        self.raiz.after(150, self._atender_cola)
