"""MILLER · v0.1 · Configuración general. Edite los valores; validar() corrige los que estén fuera de rango."""
import sys
import unicodedata
from pathlib import Path

# IDENTIDAD
NOMBRE_ASISTENTE = "MILLER"
VERSION = "0.1.0"
DESCRIPCION = "Sistema de Inteligencia Artificial de asistencia táctica"
PYTHON_MINIMO = (3, 10)
PYTHON_RECOMENDADO = (3, 13)          # PyAudio aún no publica instalador para 3.14


def _ruta_base():
    """Carpeta de MILLER. En el .exe: la carpeta (o una superior) que contiene modelos/ o audios/."""
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parent
    carpeta = Path(sys.executable).resolve().parent
    for candidata in (carpeta, *list(carpeta.parents)[:3]):
        if (candidata / "modelos").is_dir() or (candidata / "audios").is_dir():
            return candidata
    return carpeta


# RUTAS
EJECUTABLE = bool(getattr(sys, "frozen", False))
RUTA_BASE = _ruta_base()
RUTA_DATOS = RUTA_BASE / "datos"
RUTA_MEMORIA = RUTA_DATOS / "memoria.json"
RUTA_MODELOS = RUTA_BASE / "modelos"
# Modelo de voz: el grande se usa si está instalado y funciona; si no, se usa el básico (respaldo).
RUTA_MODELO_VOZ_BASICO = RUTA_MODELOS / "voz" / "vosk-model-small-es-0.42"
RUTA_MODELO_VOZ_GRANDE = RUTA_MODELOS / "voz" / "vosk-model-es-0.42"
RUTA_MODELO_VOZ = RUTA_MODELO_VOZ_BASICO   # compatibilidad: el respaldo siempre debe existir
RUTA_VOCES = RUTA_MODELOS / "voces"
RUTA_AUDIOS = RUTA_BASE / "audios"
# Carpetas de textos que MILLER indexa al decir «indexa mis documentos». Solo lee archivos de texto.
CARPETAS_DOCUMENTOS = [c for c in (Path.home() / "Documents", Path.home() / "Documentos") if c.is_dir()]
ICONO_MILLER = RUTA_BASE / "miller_icono.ico"       # ventana, barra de tareas y el .exe
RUTA_NOMBRE_ASISTENTE = RUTA_DATOS / "nombre_asistente.json"   # el nombre que se pone al iniciar
RUTA_EMOCIONES = RUTA_DATOS / "emociones.json"

# VOZ
MODO_VOZ = True                       # False = modo texto (teclado)
HABLAR_RESPUESTAS = True
# La palabra de activación es el nombre del asistente, que se pone al iniciar (utilidades/nombre.py).
USAR_PALABRA_ACTIVACION = True
IDIOMA_VOZ = "es-CO"
VOZ_MOTOR = "neural"                  # "neural" (voz de modelos/voces) | "sapi5" (voz de Windows)
VOZ_NEURAL = "es_ES-davefx-medium"    # voz predeterminada: masculina española
VOZ_GENERO = "masculino"              # para la voz de Windows: "masculino" | "femenino"
VOZ_VELOCIDAD = 185                   # palabras por minuto
VOZ_SILENCIO_FIN_FRASE = 0.6          # s de silencio que cierran una frase (más bajo = más ágil)
VOZ_FACTOR_SOBRE_MUSICA = 1.2         # sin música: la voz suena un 20 % más que el volumen actual
VOZ_DB_SOBRE_MUSICA = 1.0             # con música: la voz suena 1 dB sobre la canción a su volumen normal
VOZ_VOLUMEN_MINIMO = 0.06             # audible aunque la música esté casi en silencio
VOZ_VOLUMEN_MAXIMO = 1.0              # la voz puede llegar al máximo si la música está muy alta
VOZ_FILTRO_RUIDO = True               # baja el ruido de la habitación antes de reconocer la voz
VOZ_DISTINGUIR_MUSICA = True   # con música alta, lo que no sobresale del fondo (un altavoz lejano) no es su voz
VOZ_MUSICA_MARGEN = 1.8        # cuánto más fuerte que la música debe llegar su voz (1,8 ≈ +5 dB)
INTERFAZ_ANIMACIONES = True    # el paso entre PERFIL, ENTORNO y sus vistas se anima
INTERFAZ_TRANSICION_MS = 220   # lo que dura cada transición
VOZ_GANANCIA_AUTOMATICA = True        # sube la voz baja o lejana hasta el nivel que el reconocedor entiende
VOZ_GANANCIA_MAXIMA = 20.0            # cuánto puede subirla como mucho (20 = 26 dB; más sube también el ruido)
VOZ_ESPERA_TRAS_NOMBRE = 4.0          # s para decir la orden si dice «Miller» y hace una pausa (0 = no esperar)
VOZ_MODELO_GRANDE = True              # usar modelos/voz/vosk-model-es-0.42 si está (False = siempre el básico)
VOZ_MEMORIA_MODELO_GRANDE_MB = 5000   # memoria libre que pide el modelo grande (ocupa unos 4,2 GB); si no hay, básico
VOZ_CARGA_MAXIMA = 0.95               # si el grande tarda más que esto por segundo de audio, pasa al básico
VOZ_SUAVIZADO = True                  # iguala la voz al nivel de la música, sin picos ásperos

# CONVERSACIÓN (como una llamada)
CONVERSACION_ACTIVA = True
CONVERSACION_VENTANA = 15             # s de escucha sin decir "Miller" DESPUÉS de que MILLER termina de hablar (vale si
                                      # usted empieza a hablar dentro de la ventana, aunque acabe fuera). Todas las esperas
                                      # de escucha son como mucho 15 s (respuesta, permiso, «¿sigue despierto?», chistes)
PANTALLA_CARGA = True                 # al abrir: pantalla de carga mientras se preparan modelos y estados
CARGA_MINIMA_S = 3.0                  # …dura SIEMPRE estos segundos; lo pesado que falte sigue cargando detrás
CIERRE_MINIMO_S = 3.0                 # al cerrar (por orden o con la X): pantalla de cierre estos segundos y desvanecido
VOZ_MAX_PALABRAS = 30                 # lo que dice en voz alta, como mucho (lo completo sale en el Chat)
VOZ_MAX_PALABRAS_INFORME = 70         # …y para lo que es un informe que usted pidió (las dos noticias, enteras)
VOZ_INFORMES = ("NOTICIAS",)
RESPUESTA_ESPERA_S = 15               # s que espera la respuesta a una pregunta suya («¿Quiere que ponga música?»);
                                      # se contesta sin decir "Miller". Pasado ese tiempo deja de esperar.
CONVERSACION_FIN_INACTIVIDAD = 60     # s sin ninguna orden que cuelgan solo el modo llamada («Miller, hablemos»)

# NOMBRE DEL ASISTENTE
# Se pone al iniciar el programa, una sola vez (PURGAR lo borra). Es la palabra de activación.
# No aprende formas nuevas de oírlo.
NOMBRE_PREDETERMINADO = "Miller"       # si no se pone otro (Enter, o sin consola)
NOMBRE_LONGITUD_MINIMA = 3
NOMBRE_LONGITUD_MAXIMA = 20
TARJETA_NOMBRE_MAX = 90              # tope de caracteres del nombre en la tarjeta; además se ajusta al ancho, sin tapar el corazón
TARJETA_CARATULA = 56              # px del lado de la carátula en la tarjeta de cada canción
TARJETA_CARATULA_INTERNET = True   # si la canción no trae carátula, buscarla en el catálogo de iTunes (artista y título)
SUBIDA_BLOQUE = 5                  # al subir o corregir muchas canciones, la biblioteca se repinta cada tantas
REPRODUCTOR_ANALIZAR_SONIDO = True   # el reproductor mide cómo suena cada canción (energía, tempo, brillo) para aprender sus gustos
REPRODUCTOR_ESPERA_ANALISIS = 20     # s tras arrancar antes de empezar a analizar la biblioteca (no frena el inicio)
REPRODUCTOR_NIVELAR = True           # todas las canciones suenan igual de fuertes (mide su sonoridad una vez)
REPRODUCTOR_SALTAR_SILENCIOS = True  # salta el silencio del principio y no espera el del final
REPRODUCTOR_CROSSFADE_S = 5.0        # s que se mezclan el final de una canción y el principio de la siguiente (0 = sin mezcla)
REPRODUCTOR_CROSSFADE_MANUAL_S = 2.5 # s de mezcla al cambiar usted de canción (0 = fundido de antes)

# AUDIO
ATENUACION_ACTIVA = True              # la música baja mientras MILLER habla
ATENUACION_FACTOR = 0.40              # mientras habla, la música baja al 40 % (atenuación marcada)
VOLUMEN_DURACION_FUNDIDO = 0.9        # s del fundido al subir/bajar volumen (0 = de golpe)

# ANTI-REBOTE: un mismo gesto no se repite en cadena al pulsar varias veces seguidas.
CLIC_ESPERA_TARJETA_S = 1.2           # s entre dos reproducciones desde las tarjetas (clic o doble clic)
CLIC_ESPERA_PANEL_S = 0.6             # s entre dos pulsaciones del mismo botón del panel del reproductor

# ALARMA: cuánto suena y con qué volumen mínimo (nunca por debajo del que MILLER tenga puesto).
ALARMA_DURACION_S = 8.0               # s que suena la alarma
ALARMA_VOLUMEN_MINIMO = 0.7           # 0-1: suena al menos así de fuerte, aunque el volumen de MILLER esté bajo
DESPERTADOR_ACTIVO = True             # el despertador de todos los días: al sonar, MILLER da el informe
DESPERTADOR_HORA = "05:30"            # hora del despertador de todos los días (HH:MM)

# ====== NOCHE: SUEÑO, ESTUDIO Y BITÁCORA (cerebro/descanso.py y cerebro/estudio.py) ======
VIGILIA_NOCTURNA_ACTIVA = True        # de noche, si usted se duerme, MILLER baja la música, estudia y escribe la bitácora
NOCHE_DESDE = "21:00"                 # desde esta hora cuenta como noche (HH:MM)
NOCHE_HASTA = "05:00"                 # hasta esta hora; también es cuando empieza el día nuevo de la bitácora
BITACORA_HORA = "04:30"               # a esta hora, antes de que acabe la noche, escribe la bitácora del día (dormido o no)
SUENO_SIN_SENALES_MIN = 30            # min sin señales suyas, con música, antes de preguntar si sigue despierto
SUENO_SIN_MUSICA_MIN = 45             # min sin señales y sin música para darle por dormido (sin preguntar)
SUENO_PREGUNTAS = 2                   # preguntas de confirmación antes de bajar la música
SUENO_ESPERA_RESPUESTA_S = 15         # s de espera tras cada pregunta
SUENO_BAJADA_MIN = 8                  # min que tarda la música en bajar hasta pausarse
ESTUDIO_NOCTURNO_MIN = 10             # min que dura el estudio de la noche antes de quedar en reposo

# SUPERVISOR DE BIBLIOTECA Y PAPELERA
SUPERVISOR_ACTIVO = True
SUPERVISOR_MODO = "cuarentena"        # "observar" | "cuarentena"
SUPERVISOR_INTERVALO = 300            # s entre revisiones completas
SUPERVISOR_VERIFICACION_PROFUNDA = True
SUPERVISOR_REPARACION_AUTOMATICA = True
SUPERVISOR_FFMPEG = None              # None = buscar en modelos/ y en el PATH
SUPERVISOR_RECUPERAR_DANADOS = True   # salva lo que aún suena de una canción dañada antes de apartarla
SUPERVISOR_NOMBRES_ESTANDAR = True    # renombra a «Artista - Canción» y quita (Video Oficial), [códigos]…
SUPERVISOR_ELIMINACION_AUTOMATICA = False   # False = nunca borra solo: al cumplirse el plazo pide confirmación en PAPELERA
SUPERVISOR_PLAN_ELIMINACION = {       # plazo en días; al cumplirse, PAPELERA pregunta (None = sin plazo)
    "danados": 15,
    "duplicados": 7,
    "adulterados_reparados": 7,
    "adulterados": None,
    "papelera": 30,                   # "Miller, borra <canción>"
    "no_compatibles": None,
}

# INICIATIVA (habla solo con permiso)
INICIATIVA_ACTIVA = True
INICIATIVA_FRASES_PERMISO = ["Permiso para hablar, señor."]
INICIATIVA_SILENCIO_PREVIO = 20
INICIATIVA_ESPERA_AUTORIZACION = 15
INICIATIVA_INTERVALO_MINIMO = 900
INICIATIVA_INTERVALO_URGENTE = 60
INICIATIVA_MAX_PETICIONES_HORA = 4
INICIATIVA_AUTORIZAR_SIN_NOMBRE = True

# MENTE CONVERSADORA (Mente, en cerebro/lenguaje.py): un modelo de lenguaje en ESTE equipo, con Ollama. Sin él, MILLER funciona igual.
MENTE_LOCAL = True                    # usarla si está; nunca se conecta fuera de este equipo
MENTE_DIRECCION = "http://127.0.0.1:11434"
MENTE_MODELO = None                   # None = el mejor de los instalados; o su nombre, p. ej. "qwen2.5:3b"

# EMOCIONES
EMOCIONES_ACTIVAS = True

# INTERFAZ: ventana con la esencia de MILLER
INTERFAZ_ACTIVA = True                # el rostro de MILLER y las páginas PERFIL y ENTORNO
MUSICA_AL_INICIAR = True              # al arrancar, la música sigue donde quedó (siempre sonando)
MUSICA_TRAS_VENTANA = True            # ...pero solo después de que se abra la ventana de MILLER
INTERFAZ_ANCHO = 720                  # px (ancho fijo de la ventana)
INTERFAZ_ALTO_PANEL = 600             # px de la zona fija: esencia y páginas (PERFIL con su sección INSTALACIÓN, ENTORNO con el Chat); 0 = sin panel
INTERFAZ_INACTIVIDAD_S = 60            # segundos sin tocar la ventana para cerrar la página y volver a la esencia; 0 = nunca
INTERFAZ_SIEMPRE_ENCIMA = True

# CEREBRO Y MENSAJES
MAXIMO_CONTEXTO = 60                # (antiguo; ahora manda CONTEXTO_CAPACIDAD)
MEMORIA_CORTO_MINUTOS = 120         # lo dicho hace más de esto pasa al resumen de la conversación (no se pierde)
# VENTANA DE CONTEXTO (cerebro/ventana_contexto.py), como la de Claude: el Chat la enseña en una barrita con su %.
CONTEXTO_CAPACIDAD = 6000           # fichas (unas 4 letras cada una): unos 180 intercambios cortos
CONTEXTO_AVISO = 0.80               # a esta fracción pide permiso para avisar de que se llena (y ofrece limpiar)
CONTEXTO_CONSERVAR = 6              # mensajes que se quedan tal cual al limpiar el chat (el resto, en un resumen)
MENSAJE_INICIO = "Sistemas en línea."
MENSAJE_NUCLEO = "Núcleo operativo."
MENSAJE_ESPERA = "A la espera de órdenes, señor."
MENSAJE_DESPEDIDA = "Sistemas en reposo. Hasta pronto, señor."
MENSAJE_SALUDO_PRIMERA_VEZ = ("Buenas, señor. Soy MILLER, su asistente. Póngame un nombre en la sección INSTALACIÓN de la página PERFIL; "
                              "si lo deja vacío, me quedo como Miller.")
MENSAJE_DESPEDIDA_PURGA = "Hasta luego, señor. Procedo con la purga."
MENSAJE_COMANDO_DESCONOCIDO = "Orden no comprendida."
COMANDOS_SALIDA = ["salir", "exit", "cerrar", "cerrar miller", "apagar", "apagate", "apagar miller",
                   "apagar sistema", "terminar", "adios", "adios miller"]

# UBICACIÓN (clima)
LATITUD = 1.8
LONGITUD = -75.1
NOMBRE_UBICACION = "mi ubicación"

AVISOS_CONFIGURACION = []


def _plano(texto):
    texto = unicodedata.normalize("NFD", str(texto or "").lower().strip())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return " ".join(texto.strip(" .,;:!?¡¿").split())


def es_comando_salida(texto):
    """True si el usuario pide cerrar MILLER ("salir", "Miller, apágate", "adiós"...)."""
    return bool(texto) and _plano(texto) in {_plano(c) for c in COMANDOS_SALIDA}


def _rango(nombre, minimo, maximo, tipo=float):
    valor = globals()[nombre]
    try:
        corregido = min(maximo, max(minimo, tipo(valor)))
    except (TypeError, ValueError):
        corregido = tipo(minimo)
    if corregido != valor:
        AVISOS_CONFIGURACION.append(f"{nombre}={valor!r} fuera de rango; se usa {corregido!r}.")
        globals()[nombre] = corregido


def validar():
    """Corrige valores imposibles y crea las carpetas. Los avisos quedan en AVISOS_CONFIGURACION."""
    AVISOS_CONFIGURACION.clear()
    if sys.version_info < PYTHON_MINIMO:
        AVISOS_CONFIGURACION.append(f"Python {sys.version.split()[0]} es antiguo; se requiere 3.10 o superior.")
    elif sys.version_info[:2] > PYTHON_RECOMENDADO:
        AVISOS_CONFIGURACION.append(f"Python {sys.version.split()[0]}: PyAudio puede no instalarse; use Python 3.13.")
    for nombre, minimo, maximo, tipo in (
            ("VOZ_VELOCIDAD", 80, 350, int), ("VOZ_SILENCIO_FIN_FRASE", 0.3, 3.0, float),
            ("VOZ_GANANCIA_MAXIMA", 1.0, 40.0, float), ("VOZ_ESPERA_TRAS_NOMBRE", 0.0, 10.0, float),
            ("VOZ_MEMORIA_MODELO_GRANDE_MB", 1000, 64000, float), ("VOZ_CARGA_MAXIMA", 0.3, 3.0, float),
            ("CONVERSACION_VENTANA", 0, 60, float), ("RESPUESTA_ESPERA_S", 5, 120, float),
            ("VOZ_MAX_PALABRAS", 8, 200, int), ("CARGA_MINIMA_S", 0.0, 15.0, float), ("CIERRE_MINIMO_S", 0.0, 10.0, float), ("VOZ_MAX_PALABRAS_INFORME", 8, 400, int), ("CONVERSACION_FIN_INACTIVIDAD", 15, 3600, float),
            ("ATENUACION_FACTOR", 0.0, 1.0, float),
            ("VOZ_FACTOR_SOBRE_MUSICA", 1.0, 3.0, float), ("VOZ_DB_SOBRE_MUSICA", 0.0, 12.0, float), ("VOZ_VOLUMEN_MINIMO", 0.0, 1.0, float),
            ("VOZ_VOLUMEN_MAXIMO", 0.1, 1.0, float), ("INTERFAZ_ANCHO", 200, 900, int), ("INTERFAZ_ALTO_PANEL", 0, 800, int),
            ("INTERFAZ_INACTIVIDAD_S", 0, 3600, float),
            ("VOLUMEN_DURACION_FUNDIDO", 0.0, 5.0, float), ("SUPERVISOR_INTERVALO", 30, 86400, float),
            ("CLIC_ESPERA_TARJETA_S", 0.0, 10.0, float), ("CLIC_ESPERA_PANEL_S", 0.0, 10.0, float),
            ("ALARMA_DURACION_S", 2.0, 60.0, float), ("ALARMA_VOLUMEN_MINIMO", 0.0, 1.0, float),
            ("SUENO_SIN_SENALES_MIN", 1, 600, float), ("SUENO_SIN_MUSICA_MIN", 1, 600, float),
            ("SUENO_PREGUNTAS", 0, 5, int), ("SUENO_ESPERA_RESPUESTA_S", 5, 600, float),
            ("SUENO_BAJADA_MIN", 0.5, 60, float), ("ESTUDIO_NOCTURNO_MIN", 0, 120, float),
            ("INICIATIVA_SILENCIO_PREVIO", 0, 600, float), ("INICIATIVA_ESPERA_AUTORIZACION", 5, 120, float),
            ("INICIATIVA_INTERVALO_MINIMO", 30, 86400, float), ("INICIATIVA_INTERVALO_URGENTE", 0, 3600, float),
            ("INICIATIVA_MAX_PETICIONES_HORA", 1, 60, int), ("MAXIMO_CONTEXTO", 2, 200, int), ("CONTEXTO_CAPACIDAD", 200, 50000, int),
            ("CONTEXTO_AVISO", 0.3, 0.98, float), ("CONTEXTO_CONSERVAR", 2, 40, int), ("TARJETA_NOMBRE_MAX", 12, 120, int), ("TARJETA_CARATULA", 32, 128, int), ("SUBIDA_BLOQUE", 1, 100, int), ("REPRODUCTOR_ESPERA_ANALISIS", 0, 600, int), ("REPRODUCTOR_CROSSFADE_S", 0.0, 12.0, float), ("REPRODUCTOR_CROSSFADE_MANUAL_S", 0.0, 6.0, float),
            ("LATITUD", -90.0, 90.0, float), ("LONGITUD", -180.0, 180.0, float)):
        _rango(nombre, minimo, maximo, tipo)
    global SUPERVISOR_MODO, VOZ_GENERO, INICIATIVA_FRASES_PERMISO
    for nombre, defecto in (("DESPERTADOR_HORA", "05:30"), ("NOCHE_DESDE", "21:00"), ("NOCHE_HASTA", "05:00"),
                            ("BITACORA_HORA", "04:30")):
        valor = str(globals().get(nombre, defecto)).strip()
        partes = valor.split(":")
        if not (len(partes) == 2 and all(p.isdigit() for p in partes) and int(partes[0]) < 24 and int(partes[1]) < 60):
            AVISOS_CONFIGURACION.append(f"{nombre}={valor!r} no es una hora HH:MM; se usa {defecto}.")
            globals()[nombre] = defecto
    if SUPERVISOR_MODO not in ("observar", "cuarentena"):
        AVISOS_CONFIGURACION.append(f"SUPERVISOR_MODO={SUPERVISOR_MODO!r} no válido; se usa 'observar'.")
        SUPERVISOR_MODO = "observar"
    if str(VOZ_GENERO).lower() not in ("masculino", "femenino"):
        VOZ_GENERO = "masculino"
    if not isinstance(INICIATIVA_FRASES_PERMISO, (list, tuple)) or not INICIATIVA_FRASES_PERMISO:
        INICIATIVA_FRASES_PERMISO = ["Permiso para hablar, señor."]
    if not isinstance(SUPERVISOR_PLAN_ELIMINACION, dict):
        AVISOS_CONFIGURACION.append("SUPERVISOR_PLAN_ELIMINACION debe ser un diccionario; se ignora.")
        globals()["SUPERVISOR_PLAN_ELIMINACION"] = {}
    for carpeta in (RUTA_DATOS, RUTA_AUDIOS, RUTA_MODELOS):
        carpeta.mkdir(parents=True, exist_ok=True)
    if MODO_VOZ and not RUTA_MODELO_VOZ_BASICO.is_dir():
        AVISOS_CONFIGURACION.append(f"No se encontró el modelo de voz básico en {RUTA_MODELO_VOZ_BASICO}.")
    return AVISOS_CONFIGURACION


# ====== CUOTAS DE DISCO (sin llaves: todo está disponible) ======
CUOTA_ACTIVA = True                   # limita cuánto puede ocupar MILLER en disco
CUOTA_RESERVA_DISCO_MB = 1024         # espacio libre del disco que nunca se toca
CUOTA_DISCO_MAX = 0.90                # puede usar hasta este % del espacio libre del disco
CUOTA_REPARTO_ASISTENTE = 0.30        # parte para el asistente; el resto para archivos
CUOTA_DESCARGA_ESTIMADA_MB = 20       # espacio que se reserva antes de descargar una canción
DESCARGA_ESPERA_RED_S = 600           # si se corta internet, cuánto espera una descarga a que vuelva antes de fallar
CUOTA_AVISO_DISCO_PCT = 0.05          # disco con menos de este % libre: presión baja (MILLER avisa y poda con cuidado)
CUOTA_CRITICA_DISCO_PCT = 0.02        # menos de este % libre: presión crítica (no se descarga nada)
CUOTA_ESCRITURA_MINIMA_MB = 16        # por debajo de este margen no se guardan recuerdos nuevos

validar()
