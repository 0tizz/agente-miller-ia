
"""MILLER · v0.1 · Punto de entrada: arranque, bucle de voz/texto y cierre ordenado."""
import os
import queue
import re
import sys
import threading
import time
from contextlib import nullcontext
from pathlib import Path

import configuracion
from utilidades import entorno

if __name__ == "__main__" and "--instalar" in sys.argv:
    from utilidades import instalador
    sys.exit(0 if instalador.instalar_todo(print) else 1)

if __name__ == "__main__" and not entorno.comprobar():
    sys.exit(1)

if __name__ == "__main__":
    from utilidades import instalador
    _faltan = [m["nombre"] for m in instalador.MODELOS.values() if not m["prueba"]()]
    if _faltan:
        print(f"[INSTALADOR] Falta: {'; '.join(_faltan)}. Instálelo desde INSTALACIÓN, en la página PERFIL, "
              "o con: python principal.py --instalar. Mientras tanto MILLER sigue con lo que tiene.")

from cerebro.cerebro import Cerebro
from voz.activador import Activador
from voz import conversacion as conversacion_compartida
from configuracion import USAR_PALABRA_ACTIVACION, MODO_VOZ, HABLAR_RESPUESTAS
from utilidades import nombre
from cerebro.locales import SIN_NOMBRE as _SIN_NOMBRE_LOCAL

sys.setswitchinterval(0.002)


def _registrar_error_hilo(info):
    """Un fallo en un hilo de fondo se registra y MILLER sigue funcionando."""
    try:
        print(f"[MILLER] Error en {info.thread.name if info.thread else 'hilo'}: {info.exc_value}")
        from utilidades import seguridad
        seguridad.anexar_log(
            configuracion.RUTA_DATOS / "errores.log",
            f"{time.strftime('%Y-%m-%d %H:%M:%S')} "
            f"{info.thread.name if info.thread else ''}: "
            f"{info.exc_type.__name__}: {info.exc_value}"
        )
    except Exception:
        pass


threading.excepthook = _registrar_error_hilo

try:
    from voz.escuchador import Escuchador
except Exception as _error_escuchador:
    Escuchador = None
    print(f"[MILLER] Reconocimiento de voz no disponible: {_error_escuchador}")

try:
    from voz.hablador import Hablador
except Exception as _error_hablador:
    Hablador = None
    print(f"[MILLER] Síntesis de voz no disponible: {_error_hablador}")


def mostrar_encabezado():
    print(
        f"\n{'=' * 60}\n"
        "                     M I L L E R\n"
        f"{'=' * 60}\n"
        "      Asistente Personal de Inteligencia Artificial\n"
        f"{'=' * 60}\n"
    )


def conectar_control_escucha(hablador, escuchador):
    """
    Conecta el micrófono con el hablador.

    Durante una respuesta:
    - El hablador pausa la captura del micrófono.
    - Reproduce la respuesta.
    - Reactiva la captura al terminar.

    Es opcional para conservar compatibilidad con versiones anteriores.
    """
    if hablador is None or escuchador is None:
        return False

    metodo = getattr(hablador, "conectar_escuchador", None)

    if not callable(metodo):
        print("[VOZ] El hablador no dispone de control automático del micrófono.")
        return False

    try:
        metodo(escuchador)
        print("[MILLER] Control de escucha y reproducción conectado.")
        return True
    except Exception as error:
        print(f"[VOZ] No se pudo conectar el control del micrófono: {error}")
        return False


def _sin_progreso(texto=None, fraccion=None):
    return None


def crear_componentes(progreso=_sin_progreso):
    """Todo de una vez (sin pantalla de carga): el cerebro, el oído, la voz y el activador."""
    cerebro = crear_cerebro(progreso)
    return (cerebro, *crear_voz(cerebro, progreso))


def crear_cerebro(progreso=_sin_progreso):
    print("[MILLER] Inicializando cerebro...")
    progreso("Despertando el cerebro: memoria, emociones y música…", 0.08)
    cerebro = Cerebro()
    print("[MILLER] Cerebro preparado.")
    return cerebro


def crear_voz(cerebro, progreso=_sin_progreso):
    """El oído (Vosk), la voz y el activador del nombre. Es lo lento: con pantalla de carga se hace detrás."""
    escuchador = None

    if MODO_VOZ:
        try:
            print("[MILLER] Inicializando reconocimiento de voz...")
            grande = getattr(configuracion, "RUTA_MODELO_VOZ_GRANDE", None)
            progreso("Afinando el oído (modelo grande de voz)…" if grande is not None and Path(grande).is_dir()
                     else "Afinando el oído…", 0.35)

            if Escuchador is None:
                raise RuntimeError("faltan vosk o PyAudio")

            escuchador = Escuchador()

            print(
                "MILLER: Micrófono preparado."
                if getattr(escuchador, "microfono_disponible", False)
                else "MILLER: Micrófono no disponible."
            )

        except Exception as error:
            print(f"MILLER: Error inicializando el reconocimiento de voz.\n[VOZ] {error}")
            escuchador = None

    hablador = None

    if HABLAR_RESPUESTAS:
        try:
            print("[MILLER] Inicializando síntesis de voz...")
            progreso("Preparando la voz…", 0.62)

            if Hablador is None:
                raise RuntimeError("falta pyttsx3")

            hablador = Hablador()

            print(
                "MILLER: Síntesis de voz preparada."
                if getattr(hablador, "disponible", False)
                else "MILLER: Síntesis de voz no disponible."
            )

        except Exception as error:
            print(f"MILLER: Error inicializando síntesis de voz.\n[VOZ] {error}")
            hablador = None

        if hablador is not None:
            # NUEVO: conectar el micrófono con el hablador.
            # Esto evita que MILLER se escuche a sí mismo mientras responde.
            conectar_control_escucha(hablador, escuchador)

            conectar_atenuador(hablador, cerebro)
            cerebro.hablador = hablador

    activador = None

    if USAR_PALABRA_ACTIVACION:
        try:
            print("[MILLER] Inicializando activador...")
            progreso("Aprendiendo a oír su nombre…", 0.72)

            activador = Activador(nombre.clave(), aprender=False,
                                  es_orden=lambda texto: _es_orden_inofensiva(cerebro, texto))
            cerebro.activador = activador

            try:
                palabra = activador.obtener_palabra()
            except Exception:
                palabra = nombre.clave()

            print(f"MILLER: Palabra de activación: '{palabra}'.")

        except Exception as error:
            print(f"MILLER: Error inicializando el activador.\n[ACTIVADOR] {error}")
            activador = None

    return escuchador, hablador, activador


class CargaDeFondo:
    """El oído, la voz y el precalentado siguen cargando aquí detrás: la pantalla de carga dura siempre lo mismo y MILLER
    se muestra aunque el modelo grande de voz aún no haya terminado. Antes de escuchar, se espera a que acabe."""

    def __init__(self, cerebro, progreso=_sin_progreso):
        self.cerebro, self.progreso = cerebro, progreso
        self.resultado, self.error = (None, None, None), None
        self.inicio = time.monotonic()
        self._hilo = threading.Thread(target=self._cargar, daemon=True, name="MILLER-Carga")
        self._hilo.start()

    def _cargar(self):
        try:
            self.resultado = crear_voz(self.cerebro, self.progreso)
            precalentar(self.cerebro, *self.resultado[:2], self.progreso)
        except Exception as error:
            self.error = error
            print(f"[CARGA] {error}")

    def lista(self):
        return not self._hilo.is_alive()

    def esperar(self):
        if not self.lista():
            print("[MILLER] Terminando de cargar el oído y la voz…")
            interfaz("registrar", "miller", "Termino de preparar el oído y la voz, señor. Un momento.")
            self._hilo.join()
            interfaz("registrar", "miller", "Oído y voz listos, señor.")
        print(f"[MILLER] Oído y voz listos ({time.monotonic() - self.inicio:.1f} s).")
        return self.resultado


def conectar_atenuador(hablador, cerebro):
    """La música baja mientras MILLER habla."""
    if not getattr(configuracion, "ATENUACION_ACTIVA", True):
        return

    try:
        from audio.atenuador import AtenuadorVoz

        reproductor = getattr(
            getattr(cerebro, "comandos", None),
            "reproductor",
            None
        )

        if reproductor is None:
            return

        hablador.conectar_atenuador(
            AtenuadorVoz(
                reproductor,
                factor=getattr(configuracion, "ATENUACION_FACTOR", 0.40),
                factor_voz=getattr(configuracion, "VOZ_FACTOR_SOBRE_MUSICA", 1.2),
                minimo_voz=getattr(configuracion, "VOZ_VOLUMEN_MINIMO", 0.06),
                maximo_voz=getattr(configuracion, "VOZ_VOLUMEN_MAXIMO", 1.0),
                db_sobre_musica=getattr(configuracion, "VOZ_DB_SOBRE_MUSICA", 1.0)
            )
        )

        print("[MILLER] Atenuación de música al hablar: activa.")

    except Exception as error:
        print(f"[VOZ] Atenuación no disponible: {error}")


INTERFAZ = None
CIERRE = threading.Event()
HABLA = threading.RLock()
TERMINADO = threading.Event()
ORDEN = threading.RLock()
ORDENES_ESCRITAS = queue.Queue()


def interfaz(metodo, *argumentos):
    """Avisa a la ventana sin que un fallo gráfico afecte a MILLER."""
    if INTERFAZ is not None:
        try:
            getattr(INTERFAZ, metodo)(*argumentos)
        except Exception:
            pass


def conectar_contexto(cerebro):
    """La ventana de contexto (cerebro/ventana_contexto.py) y el Chat: la barrita con su porcentaje y limpiar el chat."""
    try:
        def al_limpiar(resumen=None):
            interfaz("limpiar_terminal")
            if resumen:                      # se ve qué se guardó: la conversación sigue desde aquí
                interfaz("registrar", "Contexto", f"Resumen guardado · {resumen}")
        cerebro.al_limpiar_chat = al_limpiar
        ventana = cerebro.ventana_contexto
        ventana.al_cambiar = lambda estado: interfaz("contexto", estado)
        interfaz("contexto", ventana.estado())
        mensajes = ventana.para_el_chat()             # la conversación de la última vez, como al reabrirla en Claude
        if mensajes:
            interfaz("restaurar_chat", mensajes)
    except Exception as error:
        print(f"[CONTEXTO] No disponible: {error}")


def abrir_interfaz(cerebro):
    global INTERFAZ

    if not getattr(configuracion, "INTERFAZ_ACTIVA", True):
        return

    try:
        from interfaz import esencia

        INTERFAZ = esencia.crear(
            cerebro,
            getattr(configuracion, "INTERFAZ_ANCHO", 300),
            getattr(configuracion, "INTERFAZ_SIEMPRE_ENCIMA", True),
            al_cerrar=CIERRE.set,
            ruta_movimiento=configuracion.RUTA_DATOS / "movimiento.json",
            alto_panel=getattr(configuracion, "INTERFAZ_ALTO_PANEL", 210),
            al_escribir=ORDENES_ESCRITAS.put,
            ruta_programa=configuracion.RUTA_BASE
        )

        if INTERFAZ is not None:
            INTERFAZ.al_purgar = CIERRE.set
            print("[MILLER] Ventana de la esencia abierta.")

            try:
                cerebro.comandos.minimizar_propia = INTERFAZ.minimizar
            except Exception:
                pass

    except Exception as error:
        print(f"[INTERFAZ] No disponible: {error}")


def abrir_pantalla_carga(inicio=None):
    """La ventana de MILLER se abre ya, con la pantalla de carga, antes de cargar nada pesado. Dura SIEMPRE
    CARGA_MINIMA_S segundos contados desde «inicio»."""
    global INTERFAZ

    if not getattr(configuracion, "INTERFAZ_ACTIVA", True) or not getattr(configuracion, "PANTALLA_CARGA", True):
        return

    try:
        from interfaz import esencia

        INTERFAZ = esencia.crear(
            None,
            getattr(configuracion, "INTERFAZ_ANCHO", 300),
            getattr(configuracion, "INTERFAZ_SIEMPRE_ENCIMA", True),
            al_cerrar=CIERRE.set,
            ruta_movimiento=configuracion.RUTA_DATOS / "movimiento.json",
            alto_panel=getattr(configuracion, "INTERFAZ_ALTO_PANEL", 210),
            al_escribir=ORDENES_ESCRITAS.put,
            ruta_programa=configuracion.RUTA_BASE,
            carga=True,
            inicio=inicio,
            duracion_carga=float(getattr(configuracion, "CARGA_MINIMA_S", 3.0))
        )

    except Exception as error:
        print(f"[INTERFAZ] Pantalla de carga no disponible: {error}")
        INTERFAZ = None


def precalentar(cerebro, escuchador, hablador, progreso=_sin_progreso):
    """Lo que tarda la primera vez se hace ahora, con la pantalla de carga: luego nada va lento."""
    progreso("Entendiendo el lenguaje…", 0.80)
    try:
        cerebro.interpretar("hola")                      # el modelo de significado se entrena la primera vez
        # Frases que recorren TODA la cadena de reglas: así las expresiones se compilan ahora y no en su primera orden.
        for frase in ("pon musica", "que hora es", "sube el volumen", "cuentame una adivinanza", "resuelve 2x = 4",
                      "que tengo pendiente", "abre la carpeta descargas", "frase de prueba sin ningun sentido"):
            cerebro.detectar_intencion(frase)
        _corrector = getattr(cerebro, "corrector", None)
        if _corrector is not None:
            _corrector.vocabulario                       # el vocabulario del corrector, ahora y no en la primera duda
    except Exception as error:
        print(f"[CARGA] Comprensión: {error}")

    progreso("Ensayando las primeras palabras…", 0.87)
    _preparar_voz(hablador, (
        "Sí. Estoy escuchando.", "De acuerdo, señor.", "Le escucho, señor.", "Dígame, señor.",
        "No le entendí, señor. ¿Me lo dice de otra forma?", configuracion.MENSAJE_DESPEDIDA,
    ))

    if escuchador is not None and callable(getattr(escuchador, "precalentar", None)):
        progreso("Calentando el oído…", 0.94)
        escuchador.precalentar()


def conectar_interfaz(cerebro, inicio_carga):
    """El cerebro ya existe: MILLER se construye bajo la pantalla de carga y aparece cuando esta cumple su tiempo (la
    ventana lleva la cuenta desde inicio_carga). Si no hubo pantalla de carga, la ventana se abre como siempre."""
    if INTERFAZ is None or not callable(getattr(INTERFAZ, "conectar", None)):
        abrir_interfaz(cerebro)
        return

    INTERFAZ.conectar(cerebro, float(getattr(configuracion, "CARGA_MINIMA_S", 3.0)) + 8.0)
    INTERFAZ.al_purgar = CIERRE.set
    print("[MILLER] Ventana de la esencia abierta.")

    try:
        cerebro.comandos.minimizar_propia = INTERFAZ.minimizar
    except Exception:
        pass


def iniciar_musica(cerebro):
    """La música continúa normal al arrancar, cuando la ventana ya está abierta."""
    if not getattr(configuracion, "MUSICA_AL_INICIAR", True):
        return

    reproductor = getattr(
        getattr(cerebro, "comandos", None),
        "reproductor",
        None
    )

    if reproductor is None or not hasattr(reproductor, "continuar_al_iniciar"):
        return

    def arrancar():
        if INTERFAZ is not None:
            time.sleep(0.8)

        try:
            if reproductor.continuar_al_iniciar():
                print("[MILLER] La música continúa.")
        except Exception as error:
            print(f"[AUDIO] No se pudo continuar la música: {error}")

    threading.Thread(
        target=arrancar,
        daemon=True,
        name="MILLER-MusicaInicio"
    ).start()


def _maximo_hablado(cerebro=None):
    """Cuántas palabras dice en voz alta como mucho (lo completo va a la TERMINAL)."""
    intencion = getattr(cerebro, "ultima_intencion", None)
    if intencion in getattr(configuracion, "VOZ_INFORMES", ("NOTICIAS",)):
        return int(getattr(configuracion, "VOZ_MAX_PALABRAS_INFORME", 70))
    return int(getattr(configuracion, "VOZ_MAX_PALABRAS", 30))


AL_CALLAR = None     # callable(): lo pone el bucle de voz; abre la escucha sin nombre en cuanto MILLER termina de hablar
AL_ESCRIBIR = None   # callable(): lo pone el bucle de voz; cierra esa escucha cuando usted escribe en el Chat
# Hilo que atiende lo que usted ESCRIBE: sus respuestas no abren la escucha sin nombre. Si usted está escribiendo, lo
# que oiga el micrófono (una tele, un vídeo, la propia voz de MILLER) no es suyo y no debe salir en el Chat como suyo.
_ESCRITO = threading.local()


def _orden_escrita():
    return bool(getattr(_ESCRITO, "activo", False))

# Su propia voz. Cuando MILLER habla desde otro hilo (la respuesta a algo escrito en el Chat, un aviso…), el oído sigue
# abierto y le oye a él: «…dígame recuerda que» se tomaba por una orden de usted, salía en el Chat como suya y MILLER se
# respondía solo. Se recuerda cuándo habla y qué dice, y es_eco() lo descarta.
VOZ_PROPIA = {"desde": 0.0, "hasta": 0.0, "texto": ""}
ECO_MEMORIA_S = 20.0          # un trozo de lo que dijo, oído hasta 20 s después, es eco…
ECO_COLA_S = 1.5              # …si empezó a sonar mientras hablaba o hasta 1,5 s después (el eco de la sala, no usted)


def _palabras(texto):
    from utilidades.texto import sin_tildes
    return re.findall(r"[a-zñ0-9]+", sin_tildes(str(texto or "")).lower())


def es_eco(entrada, inicio=None, nombre_activacion=None):
    """¿Lo oído es la propia voz de MILLER? Lo es si empezó mientras él hablaba (salvo que usted dijera su nombre) o si
    es un trozo de lo que acaba de decir (al menos dos palabras seguidas, o tres casi todas suyas) y empezó a sonar
    justo al terminar él. Usted puede repetir lo que MILLER sugirió («qué hora es») pasado ese instante."""
    v = VOZ_PROPIA
    if not v["texto"]:
        return False
    ahora = time.monotonic()
    oidas = _palabras(entrada)
    nombre = _palabras(nombre_activacion)[:1]
    con_nombre = bool(nombre) and nombre[0] in oidas
    if con_nombre and oidas[0] == nombre[0]:
        oidas = oidas[1:]
    dichas = _palabras(v["texto"])
    # Lo último que dijo, oído justo al callar (el eco de la sala de «…le cuente más?» → «más»): eco aunque sea una palabra.
    if oidas and inicio is not None and float(inicio) < v["hasta"] + 1.0 and dichas[-len(oidas):] == oidas:
        return True
    cerca = inicio is None or float(inicio) < v["hasta"] + ECO_COLA_S
    if oidas and cerca and ahora - v["hasta"] < ECO_MEMORIA_S:
        n = len(oidas)
        seguidas = n >= 2 and any(dichas[i:i + n] == oidas for i in range(len(dichas) - n + 1))
        casi = n >= 3 and sum(1 for p in oidas if p in set(dichas)) / n >= 0.8
        if seguidas or casi:
            return True
    durante = inicio is not None and v["desde"] <= float(inicio) < v["hasta"]
    return durante and not con_nombre


def _al_callar(solo_ordenes=False):
    if callable(AL_CALLAR):
        try:
            AL_CALLAR(solo_ordenes=solo_ordenes)
        except Exception as error:
            print(f"[VOZ] {error}")


def responder(hablador, respuesta, en_terminal=None, maximo=None, abrir_escucha=True):
    """
    Dice la respuesta: en voz, corta (VOZ_MAX_PALABRAS); en la terminal, entera.
    En la terminal sale lo mismo, o en_terminal si se pide algo más.
    Al terminar de hablar abre los 15 s de escucha sin nombre (sea una respuesta, un reporte, una alarma…), salvo
    abrir_escucha=False.
    """
    if respuesta is None:
        return

    voz = getattr(respuesta, "voz", None)
    respuesta = str(respuesta).strip()

    if not respuesta:
        return

    hablado = str(voz).strip() if voz else respuesta
    try:
        from cerebro.lenguaje import para_voz
        hablado = para_voz(hablado, maximo or int(getattr(configuracion, "VOZ_MAX_PALABRAS", 30)))
    except Exception as error:
        print(f"[VOZ] No se pudo acortar la respuesta: {error}")

    with HABLA:
        print(f"\nMILLER: {respuesta}")

        interfaz(
            "registrar",
            "MILLER",
            f"{respuesta} {en_terminal}" if en_terminal else respuesta
        )

        interfaz("publicar", hablado, "miller")
        interfaz("modo", "hablando")

        if HABLAR_RESPUESTAS and hablador is not None:
            VOZ_PROPIA.update(desde=time.monotonic(), hasta=float("inf"), texto=hablado)
            try:
                if getattr(hablador, "disponible", True):
                    hablador.hablar(hablado)
            except Exception as error:
                print(f"[VOZ] No fue posible reproducir la respuesta:\n[VOZ] {error}")
            finally:
                VOZ_PROPIA["hasta"] = time.monotonic()

        interfaz("modo", "llamada" if conversacion_compartida.actual().en_llamada() else "escuchando")
        if abrir_escucha and not _orden_escrita():
            # La ventana empieza AHORA, cuando MILLER calla. Tras algo ESCRITO no se abre: usted está escribiendo, y
            # una tele o un vídeo de fondo se colaba en el Chat como si fuera suyo («No tengo nada sobre esta compra»).
            _al_callar()
        print()


def gestor_alarmas(cerebro):
    return getattr(
        getattr(cerebro, "comandos", None),
        "alarmas",
        None
    )


def _preparar_voz(hablador, textos):
    """Sintetiza de antemano (queda en la caché de la voz neural): así cada frase sale justo al compás."""
    neural = getattr(hablador, "neural", None)
    if neural is None or not callable(getattr(neural, "sintetizar", None)):
        return
    for texto in textos:
        try:
            neural.sintetizar(texto)
        except Exception:
            return


def despertar_en_sintonia(cerebro, hablador, volumen):
    """El despertador. Suena el timbre con su ritmo y, al compás: «Buenos días, señor», el timbre otro poco, una frase de
    ánimo mientras el timbre se apaga, la hora y la fecha, y una noticia. La noticia se busca mientras suena el timbre."""
    from utilidades.alarmas import Timbre
    from utilidades import rutina as _rutina

    descanso = getattr(cerebro, "descanso", None)
    if descanso is not None:
        descanso.despertar("despertador")              # el día empieza: repasa la bitácora de ayer
    informe = getattr(getattr(cerebro, "comandos", None), "rutina", None)
    partes = {}
    if informe is not None:
        partes.update(informe.partes_despertar(con_noticia=False))
    else:
        partes.update(saludo="Buenos días, señor.", animo=_rutina.frase_animo(), hora_fecha=_rutina.frase_hora_y_fecha())

    def preparar():
        _preparar_voz(hablador, [partes["saludo"], partes["animo"], partes["hora_fecha"]])
        try:
            partes["noticia"] = informe.noticia_despertar() if informe is not None else ""
        except Exception as error:
            print(f"[DESPERTADOR] Noticia no disponible: {error}")
            partes["noticia"] = ""
        _preparar_voz(hablador, [partes["noticia"]] if partes["noticia"] else [])

    preparacion = threading.Thread(target=preparar, daemon=True, name="MILLER-Despertar")
    preparacion.start()
    cerebro.rutina_matutina_activa = True               # la iniciativa no se mete en medio
    timbre = Timbre(volumen)
    try:
        timbre.sonar()
        timbre.esperar_compases(2)                      # suena
        timbre.bajar()
        responder(hablador, partes["saludo"])           # «Buenos días, señor.»
        timbre.subir()
        timbre.esperar_compases(1)                      # suena otro poco
        timbre.bajar()
        timbre.parar(fundido_s=3.0)                     # se va apagando mientras dice la frase de ánimo
        responder(hablador, partes["animo"])
        responder(hablador, partes["hora_fecha"])
        preparacion.join(timeout=12)
        responder(hablador, partes.get("noticia") or "No tengo conexión para las noticias, señor.")
    finally:
        timbre.parar(fundido_s=0.5)
        cerebro.rutina_matutina_activa = False


def adivinanza_vencida(cerebro):
    """¿Hay una adivinanza sin contestar cuyo tiempo se acabó? (Despierta la escucha para preguntar si se rinde.)"""
    metodo = getattr(cerebro, "adivinanza_vencida", None)
    try:
        return bool(callable(metodo) and metodo())
    except Exception:
        return False


def preguntar_por_adivinanza(cerebro, hablador, abrir_escucha=True):
    """Nadie contestó a la adivinanza: MILLER pregunta si se rinde (o, a la segunda, dice la respuesta). True si habló."""
    metodo = getattr(cerebro, "adivinanza_por_silencio", None)
    try:
        texto = metodo() if callable(metodo) else None
    except Exception as error:
        print(f"[ADIVINANZA] {error}")
        return False
    if not texto:
        return False
    responder(hablador, texto, abrir_escucha=abrir_escucha)
    return True


def anunciar_alarmas(cerebro, hablador):
    """Las alarmas vencidas se anuncian sin pedir permiso."""
    gestor = gestor_alarmas(cerebro)

    if gestor is None or not gestor.hay_vencidas():
        return False

    from utilidades.alarmas import sonar_tono

    for alarma in gestor.tomar_vencidas():
        with HABLA:
            try:
                volumen = cerebro.comandos.reproductor.volumen
            except Exception:
                volumen = 0.5

            if alarma.get("rutina"):           # el despertador: timbre con ritmo y el buenos días a su compás
                try:
                    despertar_en_sintonia(cerebro, hablador, volumen)
                    continue
                except Exception as error:
                    print(f"[DESPERTADOR] {error}")

            sonar_tono(volumen)                # la alarma nunca suena más baja que el volumen de MILLER
            responder(hablador, gestor.anunciar(alarma))

    return True


def reiniciar_activador(activador):
    if activador is None:
        return

    try:
        activador.desactivar()
    except Exception:
        pass


def obtener_palabra_activacion(activador):
    if activador is not None:
        try:
            palabra = activador.obtener_palabra()

            if palabra:
                return str(palabra).strip().lower()

        except Exception:
            pass

    return str(nombre.clave()).strip().lower()


def pedir_permiso_para_hablar(iniciativa, hablador, escuchador=None):
    frase = iniciativa.pedir_permiso()

    responder(hablador, frase)
    interfaz("modo", "permiso")
    descartar_eco(escuchador)

    print("✋ MILLER espera su autorización (adelante / diga / siga / ahora no).")


def descartar_eco(escuchador):
    """Evita que MILLER se oiga a sí mismo justo después de hablar."""
    metodo = getattr(escuchador, "descartar_eco", None)

    if callable(metodo):
        try:
            metodo()
        except Exception:
            pass


def revisar_permiso_caducado(iniciativa):
    """Pidió la palabra y nadie contestó en 15 s: la cara deja de «pedir permiso» y MILLER lo volverá a pedir más tarde
    (antes se quedaba pidiendo permiso sin fin). Lo que quería decir no se dice ni se escribe sin permiso."""
    if iniciativa is None or not callable(getattr(iniciativa, "tomar_caducada", None)):
        return
    if iniciativa.tomar_caducada():
        interfaz("modo", "escuchando")
        print("✋ MILLER retira su petición de palabra: nadie contestó. La pedirá más tarde.")


def atender_permiso(iniciativa, hablador, escuchador, decision):
    if decision == "autoriza":
        print("✅ MILLER: permiso concedido.")

        texto = iniciativa.entregar()

        responder(
            hablador,
            texto,
            en_terminal=iniciativa.adjunto_terminal()
        )

    else:
        print("⛔ MILLER: permiso denegado. Queda para más tarde.")
        responder(hablador, iniciativa.posponer())

    descartar_eco(escuchador)


def decidir_permiso(iniciativa, activado, orden, entrada):
    """Durante la espera: ¿la frase autoriza, deniega o es otra orden?"""
    if not iniciativa.esta_esperando():
        return None

    if activado and not orden:
        return "autoriza"

    if activado:
        return iniciativa.interpretar(orden)

    if getattr(configuracion, "INICIATIVA_AUTORIZAR_SIN_NOMBRE", True):
        return iniciativa.interpretar(entrada)

    return None


def atender_descanso(cerebro, entrada):
    """¿La frase contesta a «¿sigue despierto, señor?»? Devuelve lo que MILLER dice, o None si es otra cosa."""
    descanso = getattr(cerebro, "descanso", None)
    if descanso is None or not descanso.esperando_respuesta():
        return None
    texto = re.sub(r"^\s*miller\b[\s,.:]*", "", str(entrada or ""), flags=re.I).strip()
    try:
        return descanso.responder(texto)
    except Exception as error:
        print(f"[DESCANSO] {error}")
        return None


def conectar_descanso(cerebro):
    """La vigilia nocturna ve también la ventana (una tecla o un clic es una señal) y escribe en la TERMINAL."""
    estudio = getattr(cerebro, "estudio", None)
    if estudio is not None:
        estudio.al_informar = lambda texto: interfaz("registrar", "MILLER", texto)
    descanso = getattr(cerebro, "descanso", None)
    if descanso is not None and INTERFAZ is not None:
        descanso.agregar_fuente(lambda: getattr(getattr(INTERFAZ, "panel", None), "_ultima_actividad", 0.0))


def espera_respuesta(cerebro):
    """Comprueba si MILLER está esperando una respuesta (y la olvida si pasó el tiempo de contestar)."""
    metodo = getattr(cerebro, "esperando_respuesta", None)
    if callable(metodo):
        try:
            return bool(metodo())
        except Exception:
            pass
    pendiente = any(
        getattr(cerebro, atributo, False)
        for atributo in (
            "cancion_pendiente",
            "cola_pendiente",
            "volumen_pendiente",
            "tema_memoria_pendiente"
        )
    )

    try:
        return (pendiente or bool(cerebro.comandos.hay_limpieza_pendiente())
                or cerebro.hay_confirmacion_pendiente())
    except Exception:
        return pendiente


def _comando_de_terminal(cerebro, orden):
    """Órdenes que actúan sobre el propio Chat (antes «terminal»): «limpia el chat», «borra la conversación»…"""
    from utilidades.texto import sin_tildes

    texto = sin_tildes(orden).strip(" .,!¡¿?")

    texto = re.sub(r"^miller[\s,]+", "", texto)

    texto = texto.lower()
    # «Olvida la conversación», «empecemos de cero»: se borra también el resumen (de cero de verdad).
    completo = re.fullmatch(
        r"(?:olvida|olvidate de|reinicia|reiniciar) (?:toda |todo )?(?:la conversacion|el contexto|lo que hablamos|"
        r"lo hablado)(?: entera)?|borra el contexto|empieza de cero|empecemos de (?:cero|nuevo)|(?:vamos a )?empezar de cero",
        texto
    )
    # «Limpia el chat»: la ventana se vacía y la conversación se compacta (resumen + últimos turnos: sigue con continuidad).
    limpiar = re.fullmatch(
        r"(?:limpia|limpiar|limpiame|borra|borrar|vacia|vaciar)\s+"
        r"(?:la\s+|de\s+la\s+|el\s+|del\s+)?(?:terminal|pantalla|consola|chat|conversacion)(?:\s+de\s+miller)?",
        texto
    )
    if not (completo or limpiar):
        return False

    try:
        respuesta = cerebro.limpiar_chat(completo=bool(completo))
    except Exception as error:
        print(f"[TERMINAL] No pude limpiar la conversación: {error}")
        interfaz("limpiar_terminal")
        respuesta = "Chat limpio, señor."

    interfaz("registrar", "MILLER", respuesta)

    return True


def ejecutar_orden(cerebro, hablador, orden, iniciativa=None):
    """Ejecuta una orden sin que la iniciativa pueda interrumpirla."""
    if _comando_de_terminal(cerebro, orden):
        return

    interfaz("publicar", orden, "usuario")
    # Lo escrito sale como suyo; lo oído, marcado «por voz», para que nunca parezca algo que usted escribió.
    interfaz("registrar", "Tú" if _orden_escrita() else "Tú · voz", orden)
    interfaz("modo", "pensando")
    conversacion_compartida.actual().interaccion()          # una orden de verdad: la llamada sigue viva

    descanso = getattr(cerebro, "descanso", None)
    if descanso is not None:
        descanso.actividad("orden")                # una orden suya: está despierto

    with ORDEN, (
        iniciativa.ocupado()
        if iniciativa is not None
        else nullcontext()
    ):
        try:
            respuesta = cerebro.procesar(orden)
            try:                                       # se guarda si fue escrita o dicha (el Chat lo enseña al volver)
                cerebro.ventana_contexto.anotar_ultimo("usuario", via="chat" if _orden_escrita() else "voz")
            except Exception:
                pass

        except Exception as error:
            print(f"[CEREBRO] Error procesando la orden:\n[CEREBRO] {error}")
            respuesta = "Se produjo un error inesperado al procesar la instrucción."

        expresada = cerebro.expresar(respuesta)
        try:                                           # la conversación guarda lo que de verdad se le dijo
            cerebro.ventana_contexto.corregir_ultimo("miller", expresada)
        except Exception:
            pass
        responder(
            hablador,
            expresada,
            en_terminal=(
                iniciativa.adjunto_terminal()
                if iniciativa is not None
                else None
            ),
            maximo=_maximo_hablado(cerebro),
        )


def _voz_disponible(escuchador):
    """Comprueba si el reconocimiento local puede escuchar."""
    try:
        return bool(escuchador.esta_disponible())
    except Exception:
        return False


# Órdenes que puede atender aunque su nombre solo «se parezca»: ninguna borra, cierra, abre ni apaga nada.
ORDENES_INOFENSIVAS = {
    "SUBIR_VOLUMEN", "BAJAR_VOLUMEN", "ESTABLECER_VOLUMEN", "SIGUIENTE_CANCION", "ANTERIOR_CANCION", "PAUSAR_MUSICA",
    "REANUDAR_MUSICA", "DETENER_MUSICA", "REPRODUCIR_MUSICA", "REPRODUCIR_CANCION", "AGREGAR_COLA_AUDIO",
    "MOSTRAR_COLA_AUDIO", "LISTAR_AUDIOS", "ESTADO_REPRODUCTOR", "CANCION_FAVORITA", "ALEATORIO_MUSICA", "REPETIR_AUDIO",
    "SILENCIAR", "QUITAR_SILENCIO", "HORA", "FECHA", "BATERIA", "NOTICIAS", "EMOCION", "ESTADO", "AYUDA", "NOVEDADES",
    "MUSICA_DEL_DIA", "DORMIR", "CHISTE", "RISA", "RECHAZO_BROMA", "TEMA_CONVERSACION", "BUSCAR_MEMORIA", "CONSULTAR_MEMORIA",
    "MIS_RECUERDOS", "AMPLIAR_CONSULTA", "POR_QUE_CANCION", "SALTOS_MUSICA",
}


# Órdenes que nunca se aceptan por haberlas oído con dudas: con poca seguridad, mejor que repita con «Miller».
ORDENES_DELICADAS = {"SALIR", "CERRAR_APLICACION", "CERRAR_ARCHIVO", "BORRAR_CANCION", "BORRAR_LISTA_REPRODUCCION",
                     "LIMPIAR_BIBLIOTECA", "LIMPIAR_COLA_AUDIO", "VACIAR_PAPELERA", "VACIAR_CUARENTENA", "OLVIDAR_NOMBRE",
                     "OLVIDAR_SINONIMO", "OLVIDAR_TEMA", "GUARDAR_MEMORIA", "SELLAR_CODIGO", "DESCARGAR_MUSICA",
                     "SISTEMA", "APAGAR_SISTEMA", "PURGAR"}


def _es_para_mi(cerebro, texto):
    """Sin decir el nombre: ¿la frase es para MILLER? (una orden, «háblame más de eso», un «no» tras un chiste…)."""
    metodo = getattr(cerebro, "es_para_mi", None)
    if callable(metodo):
        return bool(metodo(texto))
    return cerebro.detectar_intencion(texto) != "DESCONOCIDA"


# Palabras sueltas que el oído saca de un ruido («el», «eh», «de la»…): nunca son, solas, la respuesta a una pregunta.
RELLENO_SUELTO = set("""el la los las lo le les un una unos unas de del al a en y e o u que se me te mi tu su sus con por
para sin es son eh em mm mmm hm hmm ah oh uh este esto eso esa ese pues entonces mas tambien aqui alli ahi asi""".split())
CONFIANZA_RESPUESTA = 0.5       # una respuesta libre (un tema, un nombre) sin decir «Miller» pide oírse con claridad


def _respuesta_creible(cerebro, entrada, escuchador=None):
    """MILLER preguntó algo y espera respuesta sin nombre. ¿Lo oído parece de verdad su respuesta, o un ruido o una voz de
    fondo que el oído convirtió en palabras? Vale un sí o un no, una orden que entiende, o una frase con alguna palabra
    con sentido que se haya oído con claridad. Antes valía cualquier cosa: «el» salía en el Chat como suyo."""
    palabras = _palabras(re.sub(r"^\s*miller\b[\s,.:]*", "", str(entrada or ""), flags=re.I))
    if not palabras:
        return False
    try:
        from cerebro.respuestas import entender
        if entender(" ".join(palabras)).clase is not None:
            return True
    except Exception:
        pass
    if _orden_clara(cerebro, entrada, escuchador):
        return True
    if len(palabras) > MAX_PALABRAS_SIN_NOMBRE:
        return False                     # un discurso no es la respuesta a una pregunta suya (se contesta corto)
    if not [p for p in palabras if p not in RELLENO_SUELTO and len(p) > 1]:
        return False
    confianza = getattr(escuchador, "ultima_confianza", None)
    return confianza is None or float(confianza) >= CONFIANZA_RESPUESTA


# Sin decir «Miller», lo oído tiene que sonar a una orden de verdad: corta, y de las que se dan de viva voz. Preguntas a
# internet, recuerdos, charla o frases largas son justo lo que suena en una tele o un vídeo de fondo: esas llevan el
# nombre (salvo en modo llamada, y aun así oídas con claridad).
MAX_PALABRAS_SIN_NOMBRE = 8
CHARLA_SIN_NOMBRE = {"PREGUNTA_INTERNET", "BUSCAR_MEMORIA", "CONSULTAR_MEMORIA", "GUARDAR_MEMORIA", "MIS_RECUERDOS",
                     "TEMA_CONVERSACION", "RESUMEN_CONVERSACION", "AMPLIAR_CONSULTA", "BUSCAR_NAVEGADOR", "ABRIR_SITIO_WEB",
                     "DESCARGAR_MUSICA", "QUIEN_SOY", "PERSONALIDAD", "AUTOCONOCIMIENTO", "CONOCIMIENTO_GENERAL",
                     "ENSENAR_ORDEN", "ELOGIO", "REPROCHE", "TRINIDAD", "LIMITES", "PENSAMIENTO", "EQUILIBRIO", "CUERPO",
                     "EMOCION", "RECUERDO_CONVERSACION", "CALCULAR", "BUSCAR_ARCHIVO", *_SIN_NOMBRE_LOCAL}
CONFIANZA_CHARLA = 0.6
MAX_PALABRAS_CHARLA = 14


def _intencion_oida(cerebro, texto):
    """La intención de lo oído, ya completada con el contexto si el cerebro sabe hacerlo («más», «¿y cuántos años tiene?»)."""
    completa = getattr(cerebro, "intencion_sin_nombre", None)
    if callable(completa):
        try:
            return completa(texto)
        except Exception:
            pass
    for metodo in ("intencion_probable", "detectar_intencion"):
        f = getattr(cerebro, metodo, None)
        if callable(f):
            try:
                normalizar = getattr(cerebro, "normalizar_texto", None)
                return f(normalizar(texto) if callable(normalizar) else texto)
            except Exception:
                continue
    return "DESCONOCIDA"


def _orden_clara(cerebro, entrada, escuchador=None, charla=False):
    """¿Lo oído sin nombre es una orden clara para MILLER? Corta y de las de viva voz (volumen, música, la hora…).
    charla=True (modo llamada): también preguntas y charla, pero oídas con claridad y sin ser un discurso."""
    palabras = _palabras(re.sub(r"^\s*miller\b[\s,.:]*", "", str(entrada or ""), flags=re.I))
    if not palabras or not _es_para_mi(cerebro, entrada):
        return False
    if _intencion_oida(cerebro, entrada) not in CHARLA_SIN_NOMBRE and len(palabras) <= MAX_PALABRAS_SIN_NOMBRE:
        return True
    if not charla:
        return False                     # fuera de una llamada, la charla o una frase larga se dicen con «Miller»
    confianza = getattr(escuchador, "ultima_confianza", None)
    return len(palabras) <= MAX_PALABRAS_CHARLA and (confianza is None or float(confianza) >= CONFIANZA_CHARLA)


def _vale_sin_nombre(cerebro, conversacion, entrada, inicio=None, escuchador=None):
    """Lo oído SIN decir «Miller» dentro de la ventana o en modo llamada: ¿se hace?
    · Tras algo ESCRITO en el Chat (ventana «solo órdenes»): solo una orden clara que entiende.
    · En modo llamada o tras hablarle de viva voz: una orden clara; o, si MILLER preguntó algo, una respuesta creíble
      (un sí, un no, o algo con sentido oído con claridad).
    Lo demás (una tele, un vídeo, palabras sueltas, lo que no entiende) se ignora sin salir en el Chat."""
    if conversacion.solo_ordenes():
        return _orden_clara(cerebro, entrada, escuchador)
    if espera_respuesta(cerebro):
        return _respuesta_creible(cerebro, entrada, escuchador)
    return _orden_clara(cerebro, entrada, escuchador, charla=conversacion.en_llamada())


def _es_orden_inofensiva(cerebro, texto):
    """¿La frase es una orden de las que no tocan nada? Se prueba tal cual y, si no, como se diría hablando
    («ponme algo de música» → «pon algo de música»): el oído lo usa para fiarse de lo que oyó."""
    if cerebro.detectar_intencion(texto) in ORDENES_INOFENSIVAS:
        return True
    try:
        from cerebro import variantes
        for variante in variantes.candidatos(texto):
            if cerebro.detectar_intencion(variante) in ORDENES_INOFENSIVAS:
                return True
    except Exception:
        pass
    return False


def _musica_de_miller_sonando(cerebro):
    """¿Suena la música de MILLER con volumen? (Ayuda al oído a no tomar la música por su voz.)"""
    try:
        reproductor = cerebro.comandos.reproductor
        return bool(reproductor.esta_reproduciendo()) and float(getattr(reproductor, "volumen", 0.0)) >= 0.25
    except Exception:
        return False


def conectar_escucha(escuchador, cerebro):
    """Le dice al oído qué frases son órdenes, para la segunda escucha del nombre."""
    cerebro.escuchador = escuchador                    # su cuerpo sabe si oye
    escuchador.es_orden = lambda texto: _es_orden_inofensiva(cerebro, texto)
    escuchador.musica_propia = lambda: _musica_de_miller_sonando(cerebro)   # el oído se vuelve exigente con música


def procesar_voz(cerebro, escuchador, hablador, activador):
    if escuchador is None:
        print("MILLER: El reconocimiento de voz no está disponible.")
        return

    conectar_escucha(escuchador, cerebro)

    try:
        disponible = escuchador.esta_disponible()

    except Exception as error:
        print(f"MILLER: No se pudo comprobar el reconocimiento de voz.\n[VOZ] {error}")
        return

    if not disponible:
        print("MILLER: El sistema de reconocimiento local no está disponible.")

        error_voz = getattr(escuchador, "error", None)

        if error_voz:
            print(f"[VOZ] {error_voz}")

        return

    if USAR_PALABRA_ACTIVACION and activador is None:
        print("MILLER: El activador no está disponible.")
        return

    palabra = obtener_palabra_activacion(activador)
    reiniciar_activador(activador)

    print(
        f"\nMILLER: Estoy esperando la palabra '{palabra}'."
        if USAR_PALABRA_ACTIVACION
        else "\nMILLER: Estoy escuchando."
    )

    if USAR_PALABRA_ACTIVACION:
        print("MILLER: Las frases sin la palabra de activación serán ignoradas.")

    print()

    iniciativa = getattr(cerebro, "iniciativa", None)

    # La conversación es UNA y compartida: «hablemos» se puede decir o escribir en el Chat (lo atiende el cerebro).
    conversacion = conversacion_compartida.actual().configurar(
        ventana=getattr(configuracion, "CONVERSACION_VENTANA", 15),
        fin_inactividad=getattr(configuracion, "CONVERSACION_FIN_INACTIVIDAD", 60),
        activa=getattr(configuracion, "CONVERSACION_ACTIVA", True)
    )
    conversacion.terminar_llamada()
    conversacion.microfono = True                        # con el oído en marcha, el modo llamada es posible
    conversacion.al_cambiar = lambda restante: interfaz("llamada", restante)

    def quiere_hablar():
        return iniciativa is not None and iniciativa.debe_pedir_permiso()

    alarmas = gestor_alarmas(cerebro)
    descanso = getattr(cerebro, "descanso", None)

    def hay_evento():
        return (
            CIERRE.is_set()
            or conversacion.debe_caducar()
            or quiere_hablar()
            or (alarmas is not None and alarmas.hay_vencidas())
            or (descanso is not None and descanso.hay_pregunta())
            or adivinanza_vencida(cerebro)
        )

    espera_contestar = float(getattr(configuracion, "RESPUESTA_ESPERA_S", 15))

    global AL_CALLAR, AL_ESCRIBIR
    AL_CALLAR = conversacion.abrir_seguimiento          # toda voz de MILLER abre la escucha al terminar
    AL_ESCRIBIR = conversacion.cerrar_seguimiento       # …salvo si usted está escribiendo en el Chat

    def es_orden_oida(texto):
        """Para el oído: ¿se fía de lo oído aunque el reconocedor dude? Siempre si es una orden inofensiva; y dentro de
        los 15 s tras hablar MILLER, también cualquier orden que entienda (menos las que apagan, cierran o borran)."""
        if _es_orden_inofensiva(cerebro, texto):
            return True
        if not conversacion.acepta_sin_nombre():
            return False
        try:
            intencion = cerebro.intencion_probable(texto)
        except Exception:
            return False
        return intencion != "DESCONOCIDA" and intencion not in ORDENES_DELICADAS

    escuchador.es_orden = es_orden_oida

    def hablar(texto, seguir=True, pregunta=False):
        responder(hablador, texto, abrir_escucha=seguir)
        descartar_eco(escuchador)

        if seguir:
            conversacion.abrir_seguimiento(espera_contestar if pregunta else None)

    while True:
        try:
            entrada = escuchador.escuchar(interrumpir=hay_evento)

        except KeyboardInterrupt:
            print("\nMILLER: Escucha interrumpida.")
            break

        except Exception as error:
            print(f"[VOZ] Error escuchando: {error}")
            reiniciar_activador(activador)
            continue

        entrada = str(entrada or "").strip()

        if CIERRE.is_set():
            print("\nMILLER: Ventana cerrada. Apagando.")
            break

        if conversacion.llamada_caducada():
            print("📞 MILLER: llamada colgada por inactividad.")
            hablar("Cuelgo la llamada, señor: un rato sin órdenes. Para volver, diga «Miller, hablemos».", seguir=False)
            reiniciar_activador(activador)
            continue

        if not entrada:
            if anunciar_alarmas(cerebro, hablador):
                descartar_eco(escuchador)
                continue

            if descanso is not None and descanso.hay_pregunta():
                pregunta = descanso.tomar_pregunta()      # «¿Sigue despierto, señor?»

                if pregunta:
                    hablar(pregunta, pregunta=True)

                continue

            if adivinanza_vencida(cerebro):               # «¿Se rinde, señor, o quiere otra oportunidad?»
                if preguntar_por_adivinanza(cerebro, hablador):
                    descartar_eco(escuchador)
                    conversacion.abrir_seguimiento(espera_contestar)
                continue

            revisar_permiso_caducado(iniciativa)

            if quiere_hablar():
                pedir_permiso_para_hablar(iniciativa, hablador, escuchador)

            continue

        inicio = getattr(escuchador, "inicio_frase", None)      # cuándo empezó a hablar (cuenta para la ventana)
        if es_eco(entrada, inicio, palabra):
            print(f"🔇 Eco de MILLER descartado (era su propia voz): {entrada}")
            reiniciar_activador(activador)
            continue

        print(f"🎙️ Detectado: {entrada}")

        if iniciativa is not None:
            iniciativa.marcar_actividad()

        respuesta_descanso = atender_descanso(cerebro, entrada)

        if respuesta_descanso:
            print("🌙 MILLER: respuesta a la pregunta de la noche.")
            hablar(respuesta_descanso, seguir=False)
            reiniciar_activador(activador)
            continue

        if USAR_PALABRA_ACTIVACION:
            try:
                resultado = activador.procesar(entrada)

            except Exception as error:
                print(f"[ACTIVADOR] Error procesando frase: {error}")
                reiniciar_activador(activador)
                continue

            if not isinstance(resultado, dict):
                print("[ACTIVADOR] Resultado inválido.")
                reiniciar_activador(activador)
                continue

            activado = bool(resultado.get("activado", False))
            orden = resultado.get("orden", "")
            orden = "" if orden is None else str(orden).strip()

        else:
            activado, orden = True, entrada

        if iniciativa is not None:
            decision = decidir_permiso(iniciativa, activado, orden, entrada)

            if decision:
                atender_permiso(iniciativa, hablador, escuchador, decision)
                reiniciar_activador(activador)
                continue

            if (
                (activado and orden or conversacion.acepta_sin_nombre(inicio))
                and iniciativa.esta_esperando()
            ):
                iniciativa.retirar_peticion()
                print("✋ MILLER retira su petición de palabra: hay una orden.")

        frase = orden if activado else entrada

        if (activado or conversacion.acepta_sin_nombre(inicio)) and conversacion.en_llamada() and conversacion.es_fin(frase):
            # «fin de la llamada» (y, en llamada, «eso es todo», «corto»…): cuelga. «Hablemos» lo atiende el cerebro.
            interfaz("registrar", "Tú · voz", frase)
            conversacion.terminar_llamada()
            print("📞 MILLER: llamada finalizada.")
            hablar("Llamada finalizada, señor.", seguir=False)
            reiniciar_activador(activador)
            continue

        if not activado and conversacion.acepta_sin_nombre(inicio):
            if not _vale_sin_nombre(cerebro, conversacion, entrada, inicio, escuchador):
                # Se ignora, pero la ventana (o la llamada) SIGUE abierta: un eco o un ruido no le quita el turno.
                print("💬 MILLER: frase ignorada (no es una orden clara para mí); sigo escuchando sin nombre.")
                reiniciar_activador(activador)
                continue

            activado, orden = True, entrada

            print(
                "💬 MILLER: "
                + ("en llamada." if conversacion.en_llamada() else "seguimiento sin nombre.")
            )

        if USAR_PALABRA_ACTIVACION:
            if not activado:
                print("🔒 MILLER: frase ignorada (sin palabra activadora).")
                reiniciar_activador(activador)
                continue

            print("🔓 MILLER: palabra activadora detectada.")

            if not orden:
                print("🔓 MILLER: activación sin comando.")
                hablar("Sí. Estoy escuchando.")
                reiniciar_activador(activador)
                print("🔒 MILLER volvió a ESPERA.")
                continue

            print(f"🔓 Comando autorizado: {orden}")

        orden = str(orden).strip()

        if not orden:
            reiniciar_activador(activador)
            continue

        ejecutar_orden(cerebro, hablador, orden, iniciativa)
        descartar_eco(escuchador)
        # Si MILLER acaba de preguntar algo, le da más tiempo para contestar sin decir su nombre.
        conversacion.abrir_seguimiento(espera_contestar if espera_respuesta(cerebro) else None)

        if USAR_PALABRA_ACTIVACION:
            reiniciar_activador(activador)
            print("🔒 MILLER volvió a ESPERA.")

        try:
            if cerebro.debe_cerrar():
                break

        except Exception as error:
            print(f"[CEREBRO] Error comprobando salida: {error}")
            continue

    conversacion.microfono = False                       # sin oído no hay modo llamada
    conversacion.terminar_llamada()


def procesar_texto(cerebro, hablador):
    print("MILLER: Modo texto activado.")
    print("MILLER: Escribe 'salir' para cerrar.\n")

    iniciativa = getattr(cerebro, "iniciativa", None)

    def vigilar_alarmas():
        while not TERMINADO.is_set():
            time.sleep(1.0)

            ocupado = (
                iniciativa is not None
                and iniciativa.estado().get("ocupado")
            )

            if not ocupado:
                anunciar_alarmas(cerebro, hablador)

                descanso = getattr(cerebro, "descanso", None)

                if descanso is not None and descanso.hay_pregunta():
                    pregunta = descanso.tomar_pregunta()

                    if pregunta:
                        responder(hablador, pregunta)

                if adivinanza_vencida(cerebro):
                    preguntar_por_adivinanza(cerebro, hablador)

    threading.Thread(
        target=vigilar_alarmas,
        daemon=True,
        name="MILLER-AvisoAlarmas"
    ).start()

    while True:
        revisar_permiso_caducado(iniciativa)
        if iniciativa is not None and iniciativa.debe_pedir_permiso():
            pedir_permiso_para_hablar(iniciativa, hablador)

        try:
            entrada = input("Tú: ").strip()

        except (KeyboardInterrupt, EOFError):
            print()
            break

        if not entrada:
            continue

        respuesta_descanso = atender_descanso(cerebro, entrada)

        if respuesta_descanso:
            responder(hablador, respuesta_descanso)
            continue

        if iniciativa is not None:
            iniciativa.marcar_actividad()

            sin_miller = re.sub(
                r"^\s*miller\b[\s,.:]*",
                "",
                entrada,
                flags=re.I
            ).strip()

            nombrado = sin_miller != entrada

            decision = decidir_permiso(
                iniciativa,
                nombrado or not sin_miller,
                sin_miller,
                entrada
            )

            if decision:
                atender_permiso(iniciativa, hablador, None, decision)
                continue

            iniciativa.retirar_peticion()

        ejecutar_orden(cerebro, hablador, entrada, iniciativa)

        try:
            if cerebro.debe_cerrar():
                break

        except Exception as error:
            print(f"[CEREBRO] Error comprobando salida: {error}")


def atender_terminal(cerebro, hablador):
    """Hilo del Chat: lo que usted escribe."""
    iniciativa = getattr(cerebro, "iniciativa", None)

    while not TERMINADO.is_set():
        try:
            entrada = ORDENES_ESCRITAS.get(timeout=0.5).strip()

        except queue.Empty:
            continue

        if not entrada:
            continue

        if callable(AL_ESCRIBIR):
            try:
                AL_ESCRIBIR()          # usted escribe: lo que oiga ahora el micrófono sin su nombre no es suyo
            except Exception as error:
                print(f"[VOZ] {error}")

        _ESCRITO.activo = True
        try:
            _atender_escrito(cerebro, hablador, iniciativa, entrada)
        except Exception as error:
            print(f"[TERMINAL] Error: {error}")
        finally:
            _ESCRITO.activo = False


def _atender_escrito(cerebro, hablador, iniciativa, entrada):
    """Una orden escrita en el Chat (en el hilo del Chat)."""
    conversacion = conversacion_compartida.actual()
    if conversacion.en_llamada() and conversacion.es_fin(entrada):
        interfaz("registrar", "Tú", entrada)
        conversacion.terminar_llamada()
        responder(hablador, "Llamada finalizada, señor.", abrir_escucha=False)
        return
    conversacion.interaccion()
    respuesta_descanso = atender_descanso(cerebro, entrada)

    if respuesta_descanso:
        interfaz("registrar", "Tú", entrada)
        responder(hablador, respuesta_descanso)
        return

    if iniciativa is not None:
        iniciativa.marcar_actividad()

        sin_miller = re.sub(r"^\s*miller\b[\s,.:]*", "", entrada, flags=re.I).strip()
        nombrado = sin_miller != entrada

        decision = decidir_permiso(iniciativa, nombrado or not sin_miller, sin_miller, entrada)

        if decision:
            interfaz("registrar", "Tú", entrada)
            atender_permiso(iniciativa, hablador, None, decision)
            return

        iniciativa.retirar_peticion()

    ejecutar_orden(cerebro, hablador, entrada, iniciativa)

    if cerebro.debe_cerrar():
        CIERRE.set()


def _fundir_musica(cerebro):
    """La música baja hasta el silencio antes de cerrar."""
    reproductor = getattr(
        getattr(cerebro, "comandos", None),
        "reproductor",
        None
    )

    if reproductor is None:
        return

    try:
        reproductor.fundir_salida()

    except Exception as error:
        print(f"[PURGA] No se pudo fundir la música: {error}")


def cerrar_miller(escuchador, hablador, activador=None, cerebro=None):
    print(f"\n{'=' * 60}\nMILLER: Cerrando sistema...")
    inicio = time.monotonic()
    pantalla = INTERFAZ is not None and callable(getattr(INTERFAZ, "mostrar_cierre", None))
    duracion = float(getattr(configuracion, "CIERRE_MINIMO_S", 3.0))

    def progreso(texto, fraccion):
        interfaz("progreso", texto, fraccion)

    if pantalla:                                         # la pantalla de cierre: guarda y termina en orden, siempre lo mismo
        try:
            INTERFAZ.mostrar_cierre(inicio, duracion)
        except TypeError:                                # una ventana sin reloj de cierre
            INTERFAZ.mostrar_cierre()
        progreso("Deteniendo la escucha…", 0.10)

    # 1. Desactivar la palabra de activación.
    if activador is not None:
        try:
            activador.desactivar()
        except Exception as error:
            print(f"[ACTIVADOR] Error cerrando activador: {error}")

    # 2. Detener la escucha para impedir nuevas órdenes.
    if escuchador is not None:
        try:
            escuchador.detener()
        except Exception as error:
            print(f"[VOZ] Error cerrando escuchador: {error}")

    # 3. Despedida antes de ejecutar una purga.
    try:
        from utilidades import purga
        pedida = purga.pedida()
    except Exception:
        pedida = False

    if pedida:
        try:
            responder(hablador, configuracion.MENSAJE_DESPEDIDA_PURGA)
        except Exception as error:
            print(f"[PURGA] No se pudo despedir: {error}")

    # 4. Fundir la música.
    progreso("Bajando la música…", 0.30)
    _fundir_musica(cerebro)

    # 5. Cerrar el cerebro (guarda memoria, emociones, aprendizaje). La ventana se cierra al final, desvaneciéndose.
    progreso("Guardando memoria, emociones y aprendizaje…", 0.55)
    if cerebro is not None:
        try:
            cerebro.cerrar()
        except Exception as error:
            print(f"[CIERRE] Error cerrando cerebro: {error}")

    # 6. Detener el hablador después del cierre ordenado.
    progreso("Cerrando la voz y los módulos…", 0.85)
    if hablador is not None:
        try:
            hablador.detener()
        except Exception as error:
            print(f"[VOZ] Error cerrando hablador: {error}")

    # 7. Ejecutar la purga al final.
    try:
        from utilidades import purga
        purga.ejecutar_si_pedida()
    except Exception as error:
        print(f"[PURGA] Error: {error}")

    # 8. La ventana: unos segundos de pantalla de cierre y se desvanece (o se cierra sin más si no hay pantalla).
    progreso("Todo guardado. Hasta pronto, señor.", 1.0)
    if pantalla:
        # El desvanecido final cuenta dentro de la duración: la pantalla de cierre dura CIERRE_MINIMO_S en total.
        resto = duracion - float(getattr(INTERFAZ, "FUNDIDO_CIERRE", 0.6)) - (time.monotonic() - inicio)
        if resto > 0:
            time.sleep(resto)
        INTERFAZ.cerrar(desvanecer=True)
        INTERFAZ.esperar_fin(4.0)
    else:
        interfaz("cerrar")

    print(f"MILLER: {configuracion.MENSAJE_DESPEDIDA}\n{'=' * 60}")


def revisar_seguridad_al_iniciar():
    """Limpia copias viejas y comprueba la integridad del código."""
    def revisar():
        from utilidades import seguridad

        try:
            from utilidades import purga
            retirados = purga.retirar_sustituidos()

            if retirados:
                print(f"[LIMPIEZA] {retirados} archivos que ya no se usan apartados en datos/respaldos_interfaz (30 días).")

            cerrados = seguridad.proteger_datos()
            if cerrados:
                print(f"[SEGURIDAD] {cerrados} archivos y carpetas de datos/ ahora solo los puede leer su usuario.")

            # Las copias viejas las borra el mantenimiento diario (utilidades/mantenimiento.py).
            cambiados = seguridad.integridad_codigo()

            if cambiados:
                print(
                    f"[SEGURIDAD] ⚠ {len(cambiados)} archivos de código cambiaron desde el sello: "
                    f"{', '.join(sorted(cambiados)[:5])}. "
                    "Si fue usted: «Miller, sella tu código»."
                )

        except Exception as error:
            print(f"[SEGURIDAD] Revisión inicial: {error}")

    threading.Thread(
        target=revisar,
        daemon=True,
        name="MILLER-Seguridad"
    ).start()


def esperar_nombre_en_ventana():
    """Espera a que el nombre quede fijado desde la ventana."""
    while not nombre.esperar_fijado(0.5):
        if CIERRE.is_set():
            return False

    return True


def aplicar_nombre(cerebro, activador):
    """Aplica el nombre definitivo al cerebro y al activador."""
    nombre_final = nombre.clave()

    if cerebro is not None:
        cerebro.nombre = nombre_final

    if USAR_PALABRA_ACTIVACION:
        try:
            activador = Activador(nombre_final, aprender=False)

            if cerebro is not None:
                cerebro.activador = activador

        except Exception as error:
            activador = None
            print(f"MILLER: Error inicializando el activador.\n[ACTIVADOR] {error}")

    return activador


def _identidad_barra_tareas():
    """Windows muestra el icono de MILLER en la barra de tareas."""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MILLER.Asistente")
    except Exception:
        pass


def main():
    _identidad_barra_tareas()
    mostrar_encabezado()
    inicio_carga = time.monotonic()
    cambio_hilos = sys.getswitchinterval()
    sys.setswitchinterval(0.002)                         # mientras carga, la animación de la pantalla no se congela
    abrir_pantalla_carga(inicio_carga)
    revisar_seguridad_al_iniciar()

    def progreso(texto=None, fraccion=None):
        interfaz("progreso", texto, fraccion)

    try:
        cerebro = crear_cerebro(progreso)

    except Exception as error:
        print(f"\nMILLER: No se pudo iniciar.\n[INICIO] {error}")
        interfaz("cerrar")
        return

    # El oído (modelo grande de voz), la voz y el precalentado cargan detrás: la pantalla dura siempre lo mismo.
    fondo = CargaDeFondo(cerebro, progreso)
    conectar_interfaz(cerebro, inicio_carga)
    conectar_contexto(cerebro)

    if CIERRE.is_set():                                  # cerró la ventana mientras cargaba
        TERMINADO.set()
        cerrar_miller(*fondo.esperar(), cerebro)
        return

    if INTERFAZ is not None:
        if not nombre.fijado():
            print(f"\nMILLER: {configuracion.MENSAJE_SALUDO_PRIMERA_VEZ}")

            if not esperar_nombre_en_ventana():
                TERMINADO.set()
                cerrar_miller(*fondo.esperar(), cerebro)
                return

    else:
        nombre.configurar_al_iniciar()

    iniciar_musica(cerebro)                              # la música sigue en cuanto se ve MILLER, sin esperar al oído

    escuchador, hablador, activador = fondo.esperar()    # casi siempre ya terminó; si no, MILLER ya está a la vista
    sys.setswitchinterval(cambio_hilos)
    activador = aplicar_nombre(cerebro, activador)
    conectar_descanso(cerebro)

    if INTERFAZ is not None:
        threading.Thread(
            target=atender_terminal,
            args=(cerebro, hablador),
            daemon=True,
            name="MILLER-Terminal"
        ).start()

    def vigilar_cierre():
        """Al cerrar la ventana se apaga MILLER de forma ordenada."""
        CIERRE.wait()
        time.sleep(0.8)                                  # el bucle de voz suele cerrarlo antes; esto es por si no

        if not TERMINADO.is_set():
            TERMINADO.set()
            print("\nMILLER: Ventana cerrada. Apagando.")
            cerrar_miller(escuchador, hablador, activador, cerebro)
            os._exit(0)

    threading.Thread(
        target=vigilar_cierre,
        daemon=True,
        name="MILLER-Cierre"
    ).start()

    print(f"\nMILLER: {configuracion.MENSAJE_INICIO}")
    print(f"MILLER: {configuracion.MENSAJE_NUCLEO}")

    if MODO_VOZ:
        print(
            "MILLER: Reconocimiento de voz LOCAL activado."
            if escuchador is not None
            else "MILLER: Reconocimiento de voz no disponible."
        )
    else:
        print("MILLER: Modo texto activado.")

    if MODO_VOZ and USAR_PALABRA_ACTIVACION:
        palabra = obtener_palabra_activacion(activador)
        print(f"MILLER: Palabra de activación obligatoria: '{palabra}'.")
        print("MILLER: Las variaciones reconocidas por el activador también son válidas.")

    if getattr(cerebro, "iniciativa", None) is not None:
        print("MILLER: Iniciativa activa: pediré permiso para hablar ('Miller, adelante' para autorizar).")

    print(f"MILLER: {configuracion.MENSAJE_ESPERA}\n")

    try:
        if MODO_VOZ and escuchador is not None and _voz_disponible(escuchador):
            procesar_voz(cerebro, escuchador, hablador, activador)

        else:
            if MODO_VOZ:
                print(
                    "MILLER: Voz no disponible todavía. Cambio a modo texto: "
                    "instale los modelos desde la página INSTALACIÓN.\n"
                )

            procesar_texto(cerebro, hablador)

    except KeyboardInterrupt:
        print("\nMILLER: Interrupción detectada.")

    except Exception as error:
        print(f"\nMILLER: Error general.\n[PRINCIPAL] {error}")

    finally:
        if not TERMINADO.is_set():
            TERMINADO.set()
            cerrar_miller(escuchador, hablador, activador, cerebro)


if __name__ == "__main__":
    main()
