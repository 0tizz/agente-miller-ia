"""MILLER · ENTENDER: qué quiso decir usted. Lo usa el cerebro (Cerebro hereda de Comprension). Aquí no se ejecuta nada.

  Comprension      las reglas: de una frase a una intención («sube el volumen» -> SUBIR_VOLUMEN) y sus datos.
  ContextoOrdenes  lo dicho por referencia: «otra vez», «más», «ciérralo».
  Corrector        palabras mal oídas -> la palabra conocida más parecida.
  Entendimiento    si ninguna regla la reconoce: a qué orden se parece. ORDENES es la lista de lo que puede ejecutar por
                   parecido; no meter ahí nada que borre, cierre o abra.
  Significado      modelo pequeño opcional (modelos/significado) para comparar por significado y no solo por palabras.
"""
import json
import math
import re
import threading
import time
import unicodedata
from collections import Counter
from difflib import get_close_matches
from functools import lru_cache
from pathlib import Path

from cerebro.conexion import RE_CONVERSACION_SOBRE
import configuracion
from cerebro import respuestas
from utilidades import alarmas as _alarmas, calculadora as _calculadora, navegacion as _navegacion
from utilidades.texto import limpio, plano, sin_tildes
from utilidades.numeros import NUMERICAS, palabras_a_numeros
from cerebro.locales import intencion_local as _intencion_local

# Números dichos en palabras que pueden ser un volumen (sin «un» ni «una», que suelen ser artículos).
_NUMEROS_RE = "|".join(sorted((re.escape(p) for p in NUMERICAS if p not in ("un", "una")), key=len, reverse=True))

try:
    from utilidades import nombre as _nombre         # el nombre del asistente, que se pone al iniciar
except Exception as _error_nombre:               # sin nombre, MILLER usa el de siempre
    _nombre = None
    print(f"[ENTENDER] Nombre no disponible: {_error_nombre}")

_CARGA_ENTENDIMIENTO = threading.RLock()


@lru_cache(maxsize=1024)
def _llanas(palabras):
    """Las palabras de una regla, normalizadas una sola vez."""
    return tuple(plano(p) for p in palabras)


def _como_miller(texto):
    """Si la frase normalizada empieza por el nombre elegido al iniciar, lo cambia por «miller»: así las órdenes
    (que empiezan por «miller») funcionan con cualquier nombre. Con el nombre predeterminado no cambia nada."""
    if _nombre is None:
        return texto
    nombre_norm = plano(_nombre.clave())
    if not nombre_norm or nombre_norm == "miller":
        return texto
    coincidencia = re.match(r"^" + re.escape(nombre_norm) + r"\b[\s,.:;!?¡¿]*", texto)
    if not coincidencia:
        return texto
    return ("miller " + texto[coincidencia.end():]).strip()


def como_miller_crudo(texto):
    """Lo mismo, sobre el texto tal como se escribió: así los módulos que quitan «miller» de la frase quitan también
    el nombre elegido."""
    if _nombre is None:
        return texto
    nombre_original = _nombre.clave()
    if not nombre_original or plano(nombre_original) == "miller":
        return texto
    coincidencia = re.match(r"^\s*" + re.escape(nombre_original) + r"\b[\s,.:;!?¡¿]*", texto, re.IGNORECASE)
    if not coincidencia:
        return texto
    return ("miller " + texto[coincidencia.end():]).strip()


# ======================================================================================================================
# REGLAS: DE LA FRASE A LA INTENCIÓN
# ======================================================================================================================
def numeros_de_volumen(texto):
    """«quince por ciento» -> «15 %»; «treinta y tres» -> «33»; «al máximo» -> «al 100 %»."""
    t = plano(texto).replace("por ciento", "porciento")
    t = re.sub(r"\b(al|a) (?:maximo|tope)\b", "al 100 %", t)
    t = re.sub(r"\b(al|a) la mitad\b", "al 50 %", t)
    return re.sub(r"\s*porciento\b", " %", palabras_a_numeros(t)).strip()


def _numero_suelto(texto):
    """«quince», «15 %», «ahora al cuarenta»: un número de volumen dicho solo. None si la frase es otra cosa."""
    m = re.fullmatch(r"(?:y |ahora |mejor |pon(?:lo)? |en |al |a )*(\d{1,3}) ?%?", numeros_de_volumen(texto))
    return min(100, int(m.group(1))) if m else None


class Comprension:
    """La parte del cerebro que entiende. Usa self.memoria (lo aprendido) y self.ser (para importar un yo)."""
    # Bromas. La risa llega como Vosk la escribe: «jajaja», «ja ja ja», «jeje», «ji ji»… a veces con algo detrás.
    _RE_CHISTE = re.compile(
        r"(?:(?:cuenta(?:me)?|dime|di|echa(?:me)?|haz(?:me)?|suelta(?:me)?|sabes|conoces|tienes|quiero|otro|otra|un|una) )?"
        r"(?:algun |algunos? |alguna |un |una |otro |otra |otros |otras |mas )?"
        r"(?:chistes?|bromas?|adivinanzas?|colmos?|juegos? de palabras|algo (?:gracioso|divertido|chistoso))"
        r"(?: mas| bueno| buena| nuevo| nueva| corto| corta| por favor)*"
        r"|hazme reir|alegrame el dia|ponte gracioso|(?:dime|cuentame) algo para reir|cual es el colmo de (?:un|una) \w+")
    _RISA = r"(?:(?:ja|je|ji|jo|ha|jaj|jej)+[aá]?h?\s*){2,}|jaja\w*|jeje\w*|jiji\w*|jajá|ja+"
    _RE_RISA = re.compile(
        rf"(?:{_RISA})(?: .*)?|me (?:hiciste|hizo|has hecho|haces|haz) reir(?: mucho)?|me rei(?: mucho)?|me muero de (?:la )?risa|"
        r"que (?:gracioso|graciosa|chistoso|chistosa|risa|bueno|buena|buen chiste)(?: eres| estuvo| esta| ese| esa)?|"
        r"(?:eres )?(?:muy )?(?:gracioso|chistoso)|buena esa|buen chiste|buenisimo|buenisima|me encanto (?:el|ese|tu) chiste|"
        r"(?:ese|esa|eso) (?:estuvo|esta|fue) (?:bueno|buena|buenisimo|gracioso)|muy buena esa|tremendo chiste")
    _RE_RECHAZO_BROMA = re.compile(
        r"(?:que|muy|ese|esa|el|tu|vaya) (?:chiste |broma )?(?:es |esta |estuvo |fue )?(?:tan |muy )?"
        r"(?:malo|mala|fome|pesimo|pesima|horrible|terrible|aburrido|soso)(?: el chiste| la broma| ese chiste| esa broma)?|"
        r"malisimo|malisima|no (?:tiene|tuvo|le veo) gracia|no me (?:hizo|hace|dio|da) (?:gracia|risa)|no me rei|"
        r"no (?:fue|es|era) gracioso|que chiste tan (?:malo|fome|soso)|pesimo chiste|mal chiste|no me gusto (?:el|ese|tu) chiste|"
        r"no entendi el chiste|ese chiste no|no tiene sentido ese chiste")
    _RE_INTERROGATIVO = re.compile(
        r"^(?:miller )?(?:oye |dime |sabes |me puedes decir |puedes decirme |quiero saber )?"
        r"(que|quien|quienes|cuando|donde|adonde|cual|cuales|cuanto|cuanta|cuantos|cuantas|como|por que|porque)\b")
    _RE_NO_INTERNET = re.compile(r"\b(cancion|canciones|musica|cola|volumen|carpeta|archivo|memoria|recuerd|biblioteca|"
                                 r"cuarentena|supervisor|prueba|aplicacion)\w*")
    _RE_EXCLUIR_PROGRAMA = re.compile(r"\b(carpeta|cancion|canciones|musica|cola|lista|pagina|sitio|web|archivo|prueba|pruebas|"
                                      r"descarga|supervisor|rutina|biblioteca|cuarentena|sesion)\b")
    _PREFIJO = r"^(?:miller )?(?:por favor )?(?:puedes |quiero (?:que )?)?"
    _RE_ENSENAR = re.compile(r"^(?:miller )?(?:aprende que|cuando (?:te )?diga) (.+?) (?:significa|quiero decir|es|equivale a) (.+)$")
    _RE_ENSENAR_SINONIMO = re.compile(r"^(?:miller )?aprende (?!que\b)(.+?) (?:significa|quiere decir|equivale a) (.+)$")
    _RE_OLVIDAR_SINONIMO = re.compile(r"^(?:miller )?olvida (?:el |la )?sinonimo (.+)$")
    _RE_VERBO_ORDEN = re.compile(
        r"^(?:miller )?(?:por favor )?(?:pon|ponme|abre|abrir|abreme|cierra|cerrar|busca|buscar|buscame|encuentra|sube|baja|"
        r"reproduce|reproducir|para|pausa|deten|silencia|suma|resta|multiplica|divide|calcula|dime|crea|borra|quita|"
        r"agrega|anade|descarga|siguiente|anterior|recuerdame|apaga|cancela|muestra|lista|activa|desactiva|revisa|repara|"
        r"restaura|vacia|prueba|probar|cuanto es|que hora|que fecha|programa)\b")
    _RE_SEPARADOR = re.compile(r"\s*,?\s*\b(?:y luego|y despues|luego|despues|y tambien|y ademas|y enseguida)\b\s*")
    _RE_BUSCAR_VERBO = re.compile(r"^(?:miller )?(?:por favor )?(?:busca|buscar|buscame|busque|encuentra|encuentrame|localiza)\b")
    _RE_ARCHIVO = re.compile(r"\b(explorador|mis archivos|archivo|fichero|documento)\b|\b[\w-]+\.[a-z0-9]{2,5}\b|"
                             r"\bpunto (?:txt|pdf|docx?|xlsx?|pptx?|mp3|mp4|jpg|jpeg|png|zip|rar|exe|py|csv|json|wav)\b")
    _RE_EN_NAVEGADOR = re.compile(r"\ben (?:el )?navegador\b|\b(?:en|con) (?:youtube|google|bing)\b|\bbrave\b|\bchrome\b|"
                                  r"\bedge\b|\bfirefox\b|\bopera\b")
    _RE_EXTENSION = re.compile(r"\b[\w\-]+(?:\.| punto )[a-z0-9]{2,4}\b")
    _RE_WEB = re.compile(r"\.(?:com|org|net|es|co|io|tv|app|gov|edu)\b|\b(pagina|sitio|web|navegador|http|www)\b")
    _RELLENO_VALORACION = {"miller", "senor", "muy", "pero", "hoy", "hermano", "parcero", "amigo", "eso", "esto",
                           "si", "oye", "bueno", "ya", "otra", "vez", "de", "verdad", "la", "lo", "el", "un", "una",
                           "eres", "estas", "fue", "has", "hiciste", "a", "y", "que", "me", "te", "mucho", "todo"}
    _RE_BORRAR_CANCION = re.compile(
        r"\b(borra|borrar|borrame|borrala|borralo|elimina|eliminar|eliminame|eliminala|eliminalo|suprime|suprimir|"
        r"tira|tirar)\b|\b(manda|mandar|mueve|mover|envia|enviar|quita|quitar|saca|sacar)\b.*\b(papelera|biblioteca)\b")
    _RE_NO_ES_CANCION = re.compile(
        r"\b(cola|lista de reproduccion|cuarentena|recuerdo|recuerdos|memoria|carpeta|historial|descarga|supervisor|"
        r"definitivamente|para siempre)\b|\btod[oa]s? (?:las |los |la |el )?(?:canciones|musica|biblioteca|audios|archivos)\b|duplicad|danad|corrupt|adulterad|compatible|repetid|copias|defectuos")

    def normalizar_texto(self, texto):
        return _como_miller(plano(texto)) if texto else ""

    def contiene_alguna(self, texto, palabras):
        texto = self.normalizar_texto(texto)
        return any(p in texto for p in _llanas(tuple(palabras))) if texto else False

    def detectar_intencion(self, texto):
        """Igual frase -> igual intención: se memoriza (las órdenes repetidas no se recalculan)."""
        clave = self.normalizar_texto(texto)
        cache = self.__dict__.setdefault("_cache_intenciones", {})
        if clave in cache:
            return cache[clave]
        intencion = self._detectar_intencion(clave)
        if len(cache) >= 1024:
            cache.clear()
        cache[clave] = intencion
        return intencion

    def _detectar_intencion(self, texto):
        texto = self.normalizar_volumen(self.normalizar_texto(texto))
        if re.fullmatch(r"(oye |hey |hola )?miller[.!?]*", texto):
            return "SALUDO"
        # MODO LLAMADA: «hablemos», «activa el modo llamada»… y «fin de la llamada» (dichos o escritos en el Chat).
        from voz.conversacion import Conversacion
        if Conversacion.es_inicio(texto):
            return "MODO_LLAMADA"
        if Conversacion.es_fin_explicito(texto):
            return "FIN_LLAMADA"
        intencion_iniciativa = self.detectar_intencion_iniciativa(texto)
        if intencion_iniciativa:
            return intencion_iniciativa
        intencion_prediccion = self.detectar_intencion_prediccion(texto)
        if intencion_prediccion:
            return intencion_prediccion
        intencion_tecnica = self.detectar_intencion_tecnica(texto)
        if intencion_tecnica:
            return intencion_tecnica
        intencion_utilidad = self.detectar_intencion_utilidades(texto)
        if intencion_utilidad:
            return intencion_utilidad
        intencion_local = _intencion_local(texto)
        if intencion_local:
            return intencion_local
        if re.search(r"cancion (favorita|preferida)|musica (favorita|preferida)|que (cancion|musica) (me gusta|escucho mas)", texto):
            return "CANCION_FAVORITA"
        if re.search(r"que (has|haz) aprendido|que aprendiste|lo que (has )?aprendido|estadisticas de uso|"
                     r"mis habitos|que sabes de mis (gustos|habitos)|informe de aprendizaje", texto):
            return "RESUMEN_APRENDIZAJE"
        if self.es_orden_memoria(texto):
            return "GUARDAR_MEMORIA"
        if self.es_consulta_memoria_tematica(texto):
            return "BUSCAR_MEMORIA"
        if self.es_consulta_memoria_general(texto):
            return "CONSULTAR_MEMORIA"
        if self.contiene_alguna(texto, ["recuerdas", "te acuerdas de", "te acuerdas", "recuerdas algo"]):
            return "BUSCAR_MEMORIA"
        if self.es_saludo(texto):
            return "SALUDO"
        # Descarga de música (antes de volumen: "baja el volumen" no es descargar).
        intencion_descarga = self.detectar_intencion_descarga(texto)
        if intencion_descarga:
            return intencion_descarga
        # Pruebas de módulos (antes de biblioteca: "probar el supervisor").
        intencion_pruebas = self.detectar_intencion_pruebas(texto)
        if intencion_pruebas:
            return intencion_pruebas
        # Supervisor de biblioteca (antes de las reglas de música y de estado).
        intencion_biblioteca = self.detectar_intencion_biblioteca(texto)
        if intencion_biblioteca:
            return intencion_biblioteca
        # Orden explícita de consultar internet: "busca en internet ...", "averigua ...".
        if self.es_orden_internet(texto):
            return "PREGUNTA_INTERNET"
        reglas = [
            ("IDENTIDAD", ["quien eres", "como te llamas", "cual es tu nombre", "dime tu nombre", "que eres", "presentate"]),
            ("HORA", ["que hora es", "que horas son", "que horas es", "que horas tienes", "me dices la hora", "dime la hora", "hora actual", "hora tenemos", "hora tienes"]),
            ("FECHA", ["que fecha es", "dime la fecha", "fecha actual", "que dia es", "que dia estamos", "en que fecha estamos"]),
            ("ESTADO", ["como estas", "como te encuentras", "estas funcionando", "estas activo", "estado del sistema", "estado de miller", "como funciona miller", "todo bien miller"]),
            ("QUITAR_SILENCIO", ["quita el silencio", "quitar silencio", "desilenciar", "desmutea", "desmute", "activar sonido", "activa el sonido", "vuelve a activar el sonido"]),
            ("SILENCIAR", ["silencia", "silenciar", "silencio", "quita el sonido", "quita sonido", "mutea", "mute"]),
        ]
        for intencion, palabras in reglas:
            if self.contiene_alguna(texto, palabras):
                return intencion
        if self.es_orden_volumen_numerico(texto):
            return "ESTABLECER_VOLUMEN"
        # «pon el volumen» sin número: no es una canción llamada «el volumen»; pregunta a cuánto.
        if re.fullmatch(r"(?:miller )?(?:pon|ponme|poner|cambia|cambiar|ajusta|ajustar|establece|fija|regula)\s+"
                        r"(?:el\s+)?(?:volumen|sonido)(?:\s+a)?", texto):
            return "ESTABLECER_VOLUMEN"
        # «cambia de canción», «cambia esta canción», «cámbiala»: la siguiente (no una canción llamada «de canción»).
        if re.fullmatch(r"(?:miller )?(?:cambia(?:r|la|le)?|cambiame)(?: (?:de|la|esta|esa) (?:cancion|musica|tema|pista))?"
                        r"(?: por favor)?", texto):
            return "SIGUIENTE_CANCION"
        reglas_musica = [
            ("SUBIR_VOLUMEN", ["sube el volumen", "que se oiga mas", "que suene mas fuerte", "que suene mas duro", "aumenta el sonido", "sube el sonido", "aumenta un poco el sonido", "sube un poco el volumen", "ponle mas fuerza", "subir el volumen", "aumenta el volumen", "aumentar el volumen", "sube volumen", "subir volumen", "aumenta volumen", "aumentar volumen", "mas volumen", "sube el audio", "subir el audio", "aumenta el audio", "aumentar el audio", "sube la musica", "subir la musica", "mas alto", "sube el sonido", "subir el sonido"]),
            ("BAJAR_VOLUMEN", ["baja el volumen", "que se oiga menos", "que suene mas bajito", "que suene menos", "que suene mas bajo", "que suene mas bajo", "que suene mas suave", "reduce el sonido", "disminuye el sonido", "baja el sonido", "baja un poco el volumen", "ponlo mas bajito", "bajar el volumen", "disminuye el volumen", "disminuir el volumen", "reduce el volumen", "reducir el volumen", "baja volumen", "bajar volumen", "menos volumen", "baja el audio", "bajar el audio", "disminuye el audio", "reduce el audio", "baja la musica", "bajar la musica", "mas bajo", "baja el sonido", "bajar el sonido"]),
            ("PAUSAR_MUSICA", ["pausa la musica", "pausar musica", "pausa musica", "pausa la cancion", "pausar la cancion", "pausa", "pausar"]),
            ("REANUDAR_MUSICA", ["reanuda la musica", "vuelve a sonar", "sigue la cancion", "sigue la musica", "sigue sonando", "reanudar musica", "continua la musica", "continuar musica", "continua la cancion", "reanuda", "continuar", "continua"]),
            ("DETENER_MUSICA", ["deten la musica", "detener musica", "para la musica", "parar musica", "deten la cancion", "para la cancion", "detener", "parar"]),
            ("SIGUIENTE_CANCION", ["siguiente cancion", "la proxima cancion", "salta esta cancion", "salta a la siguiente", "pasa a la siguiente", "la siguiente", "cancion siguiente", "siguiente musica", "siguiente", "pasa la cancion", "pasa de cancion", "otra cancion", "pon otra", "siguiente pista", "pista siguiente"]),
            ("ANTERIOR_CANCION", ["cancion anterior", "anterior cancion", "musica anterior", "anterior", "vuelve a la cancion anterior", "pon la anterior", "pista anterior"]),
            ("ALEATORIO_MUSICA", ["activa aleatorio", "activar aleatorio", "modo aleatorio", "reproduccion aleatoria", "musica aleatoria", "pon aleatorio", "aleatorio"]),
            ("REPETIR_AUDIO", ["activa repetir", "activar repetir", "repetir musica", "repetir cancion", "modo repetir", "repeticion"]),
            ("MOSTRAR_COLA_AUDIO", [
                "muestra la lista de reproduccion", "mostrar la lista de reproduccion",
                "ver la lista de reproduccion", "lista de reproduccion",
                "que hay en la lista de reproduccion", "canciones en la lista de reproduccion",
                "muestra la cola", "mostrar cola", "ver cola", "que hay en la cola",
                "canciones en cola", "lista de espera musical",
            ]),
            ("LIMPIAR_COLA_AUDIO", [
                "limpia la lista de reproduccion", "limpiar la lista de reproduccion",
                "vaciar la lista de reproduccion", "vacia la lista de reproduccion",
                "borra la lista de reproduccion", "limpia la cola", "limpiar la cola",
                "vaciar cola", "vacia la cola", "borra la cola",
            ]),
            ("LISTAR_AUDIOS", ["lista las canciones", "listar canciones", "muestra las canciones", "mostrar canciones", "que canciones tengo", "que musica tengo", "lista de canciones", "biblioteca musical"]),
            ("ESTADO_REPRODUCTOR", ["estado de la musica", "estado del reproductor", "que esta sonando", "que cancion esta sonando", "cual es la cancion actual", "que estoy escuchando", "que reproduces", "informacion de la musica"]),
        ]
        verbo_cola = re.search(r"\b(agrega|agregar|anade|añade|anadir|añadir|pon|mete|meter|quita|quitar|elimina|eliminar|"
                               r"borra|borrar|saca|sacar|limpia|limpiar|vacia|vaciar)\b", texto)
        for intencion, palabras in reglas_musica:
            if intencion == "MOSTRAR_COLA_AUDIO" and verbo_cola:
                continue
            if self.contiene_alguna(texto, palabras):
                return intencion
        # Quitar una canción de la cola o lista de reproducción. Solo si la frase nombra la cola (o una posición de la
        # cola): «borra la canción de la papelera» o «quita el silencio» no son de la cola.
        verbo_quitar = r"\b(?:quita|quitar|quitame|elimina|eliminar|saca|sacar|borra|borrar)\b"
        if re.search(verbo_quitar, texto) and (
                re.search(r"\b(?:cola|lista\s+de\s+reproduccion)\b", texto)
                or re.search(r"\b(?:cancion|pista|tema)\s+(?:en\s+la\s+)?(?:posicion|numero)\b", texto)):
            return "QUITAR_COLA_AUDIO"
        if self.es_orden_agregar_cola(texto):
            return "AGREGAR_COLA_AUDIO"
        if self.es_orden_reproducir_cancion(texto):
            return "REPRODUCIR_CANCION"
        if self.contiene_alguna(
            texto,
            ["reproduce musica", "pon musica", "reproducir musica", "pon una cancion", "ponme una cancion",
             "reproduce una cancion", "pon canciones", "reproduce canciones",
             "quiero escuchar musica", "ponme musica", "pon algo de musica",
             "quiero musica", "inicia la musica", "reproduce algo", "pon algo"],
        ):
            return "REPRODUCIR_MUSICA"
        if self.es_orden_abrir_web(texto):
            return "ABRIR_SITIO_WEB"
        if not re.search(r"biblioteca", texto) and re.search(
                r"^(miller )?(lista de |que |cuales son |muestra |muestrame |dime |ver )?(mis |tus )?(comandos|ordenes)"
                r"( disponibles| tengo| hay| de mi (version|plan))?$|\b(que comandos|comandos disponibles|lista de comandos|"
                r"que ordenes|que puedo decir)\b", texto):
            return "AYUDA"
        if self.es_orden_abrir_aplicacion(texto):
            return "ABRIR_APLICACION"
        if self.es_orden_cerrar_aplicacion(texto):
            return "CERRAR_APLICACION"
        reglas_sistema = [
            ("CREAR_CARPETA", ["crea una carpeta", "crear una carpeta", "crea carpeta", "crear carpeta", "haz una carpeta", "hazme una carpeta", "necesito una carpeta"]),
            ("ABRIR_CARPETA", ["abre la carpeta", "abrir la carpeta", "abre carpeta", "abrir carpeta", "quiero abrir la carpeta", "puedes abrir la carpeta"]),
            ("ESTADO_SISTEMA", ["informacion del sistema", "informacion de mi pc", "informacion de mi computadora", "datos de mi computadora", "datos de mi pc", "informacion del ordenador", "datos del sistema", "caracteristicas de mi pc"]),
            ("AYUDA", ["ayuda", "que puedes hacer", "que sabes hacer", "cuales son tus funciones", "que funciones tienes", "como puedes ayudarme", "que puedes hacer por mi"]),
        ]
        for intencion, palabras in reglas_sistema:
            if self.contiene_alguna(texto, palabras):
                return intencion
        # Pregunta general que ninguna regla local resuelve: se consulta en internet.
        if self.es_pregunta_internet(texto):
            return "PREGUNTA_INTERNET"
        return "DESCONOCIDA"

    def es_orden_internet(self, texto):
        if self._RE_NO_INTERNET.search(texto):
            return False
        return bool(re.search(r"\b(busca|buscar|buscame|investiga|investigar|averigua|averiguar|consulta|consultar|pregunta)\b"
                              r".*\b(internet|la web|en linea|online|google)\b", texto)
                    or re.match(r"^(?:miller )?(investiga|averigua|averiguame|investigame)\b", texto))

    def es_pregunta_internet(self, texto):
        if self._RE_NO_INTERNET.search(texto) or not self._RE_INTERROGATIVO.search(texto):
            return False
        palabras = [p for p in re.findall(r"\w+", texto) if p != "miller"]
        return len(palabras) >= 3

    # Volumen dicho en palabras («quince por ciento», «treinta y tres», «al máximo») o en cifras con «por ciento».
    _RE_VOLUMEN_EN_PALABRAS = re.compile(
        rf"\b(?:volumen|audio|sonido|musica)\b.*\b(?:{_NUMEROS_RE})\b|"
        rf"\b(?:{_NUMEROS_RE}|\d{{1,3}})\s*(?:%|por ?ciento|porciento)|"
        r"\b(?:al|a) (?:maximo|tope|la mitad)\b")

    def normalizar_volumen(self, texto):
        """Antes de decidir la orden: un volumen en palabras pasa a cifras, para que «pon el volumen al quince por
        ciento» sea de volumen y no de reproducir una canción."""
        return numeros_de_volumen(texto) if self._RE_VOLUMEN_EN_PALABRAS.search(plano(texto)) else texto

    def es_orden_volumen_numerico(self, texto):
        return bool(re.search(
            r"\b(?:volumen|audio|musica|sonido)\b.{0,25}?(?<!de los )(?<!de las )(?<!anos )(?<!ano )\b\d{1,3}\s*%?\b(?!\s*s\b)|"
            r"\b(?:pon|establece|coloca|ajusta)\s+(?:el\s+)?volumen\s+(?:al|a|en)\s*\d{1,3}|"
            r"^\s*\d{1,3}\s*%\s*$",
            texto
        ))

    def extraer_porcentaje_volumen(self, texto):
        """0-100 de la frase: «al 15 %», «quince por ciento», «treinta y tres», o solo el número cuando ya se preguntó."""
        t = numeros_de_volumen(texto)
        match = re.search(r"(?:volumen|audio|musica|sonido).{0,35}?(\d{1,3})\s*%?", t)
        if not match:
            match = re.search(r"\b(?:al|a|en)\s+(\d{1,3})\s*%?\b", t)
        if not match:
            match = re.fullmatch(r"(?:miller )?(\d{1,3})\s*%?", t.strip())
        return max(0, min(100, int(match.group(1)))) if match else None

    # LISTA DE REPRODUCCIÓN: COMPATIBILIDAD CON LOS NOMBRES INTERNOS ANTIGUOS
    def es_orden_agregar_cola(self, texto):
        texto = self.normalizar_texto(texto)
        verbos = [
            "agrega", "agregar", "anade", "anadir", "pon", "poner",
            "mete", "meter", "introduce", "introducir",
        ]
        destinos = [
            "a la lista de reproduccion", "en la lista de reproduccion",
            "a lista de reproduccion", "en lista de reproduccion",
            "a la cola", "en la cola", "a cola", "en cola", "cola",
        ]
        tiene_verbo = any(texto.startswith(v + " ") or f" {v} " in texto for v in verbos)
        tiene_destino = any(d in texto for d in destinos)
        return tiene_verbo and tiene_destino

    def es_saludo(self, texto):
        patrones = [
            r"^hola$", r"^hola miller$", r"^hey$", r"^hey miller$",
            r"^buenos dias$", r"^buenos dias miller$", r"^buenas tardes$",
            r"^buenas tardes miller$", r"^buenas noches$", r"^buenas noches miller$",
            r"^saludos$", r"^que tal$", r"^hola que tal$",
        ]
        return any(re.search(p, texto) for p in patrones)

    def es_orden_abrir_web(self, texto):
        sitios = [
            "youtube", "google", "bing", "yahoo", "duckduckgo", "netflix",
            "twitch", "prime video", "disney plus", "disney+", "facebook",
            "instagram", "tiktok", "twitter", "reddit", "linkedin", "pinterest",
            "gmail", "google drive", "google maps", "google docs", "google sheets",
            "google meet", "github", "gitlab", "stackoverflow", "npm", "pypi",
            "codepen", "replit", "chatgpt", "claude", "gemini", "perplexity",
            "spotify", "soundcloud", "deezer", "whatsapp", "telegram", "discord",
            "amazon", "mercado libre", "ebay", "wikipedia", "quora", "bbc", "cnn",
            "outlook", "onedrive", "office", "canva", "figma",
        ]
        verbos = [
            "abre", "abrir", "abreme", "abrirme", "puedes abrir",
            "puedes abrirme", "quiero abrir", "quiero entrar", "quiero entrar a",
            "quiero entrar en", "entra a", "entra en", "llevame a", "ir a",
            "ve a", "accede a", "acceder a",
        ]
        return any(s in texto for s in sitios) and any(v in texto for v in verbos)

    def es_orden_abrir_aplicacion(self, texto):
        """Cualquier programa: "abre spotify", "ejecuta el programa de recortes"..."""
        return bool(re.search(self._PREFIJO + r"(abre|abrir|abreme|abrirme|inicia|iniciar|iniciame|ejecuta|ejecutar|"
                              r"ejecutame|lanza|lanzar|arranca|arrancar)\s+\S", texto)) and not self._RE_EXCLUIR_PROGRAMA.search(texto)

    def es_orden_cerrar_aplicacion(self, texto):
        return bool(re.search(self._PREFIJO + r"(cierra|cerrar|cierrame|termina|terminar|finaliza|finalizar|mata|matar)\s+\S",
                              texto)) and not self._RE_EXCLUIR_PROGRAMA.search(texto) \
            and not re.search(r"(cierra|cerrar|cierrame|termina|terminar|finaliza|finalizar|mata|matar)\s+(a\s+)?miller\b", texto)

    def es_orden_reproducir_cancion(self, texto):
        patrones = [
            "reproduce la cancion ", "reproduce el audio ", "reproduce ",
            "reproducir ", "pon la cancion ", "pon el audio ", "ponme ",
            "pon ", "escucha ", "escuchar ", "quiero escuchar ",
        ]
        for patron in patrones:
            if texto.startswith(patron):
                resto = texto[len(patron):].strip()
                if resto and resto not in ("musica", "algo de musica", "algo", "una cancion", "canciones",):
                    return True
        return False

    def limpiar_nombre_cancion(self, nombre):
        nombre = self.normalizar_texto(nombre).strip(" .,!¡¿?\"'")
        nombre = re.sub(r"\s+(?:a|en)\s+(?:la\s+)?(?:cola|lista de reproduccion)\s*$", "", nombre,)
        nombre = re.sub(r"\s+(?:de|del)\s+la\s+lista de reproduccion\s*$", "", nombre,)
        nombre = re.sub(r"\s+cola\s*$", "", nombre)
        nombre = re.sub(r"^(?:la|el|una|un)\s+", "", nombre)
        return nombre.strip(" .,!¡¿?\"'")

    def es_nombre_cancion_posible(self, texto):
        texto = self.normalizar_texto(texto).strip()
        if not texto or len(texto) > 160:
            return False
        if texto in {
            "si", "no", "cancelar", "cancela", "ninguna", "ninguno",
            "no importa", "olvidalo", "olvidalo miller", "ayuda",
            "pausa", "pausar", "detener", "parar", "siguiente", "anterior",
            "sube el volumen", "baja el volumen",
        }:
            return False
        if self.detectar_intencion(texto) != "DESCONOCIDA":
            return False
        return bool(re.search(r"[a-z0-9]", texto))

    def extraer_nombre_cancion(self, texto):
        texto = self.normalizar_texto(texto).strip()
        patrones_lista = [
            "agrega a la lista de reproduccion",
            "agregar a la lista de reproduccion",
            "anade a la lista de reproduccion",
            "anadir a la lista de reproduccion",
            "agrega en la lista de reproduccion",
            "agregar en la lista de reproduccion",
            "pon en la lista de reproduccion",
            "poner en la lista de reproduccion",
            "mete en la lista de reproduccion",
            "meter en la lista de reproduccion",
            "agrega a la cola", "agregar a la cola", "anade a la cola",
            "anadir a la cola", "agrega en la cola", "agregar en la cola",
            "anade en la cola", "pon en la cola", "poner en la cola",
            "mete en la cola", "meter en la cola",
        ]
        for patron in patrones_lista:
            if texto.startswith(patron):
                nombre = self.limpiar_nombre_cancion(texto[len(patron):])
                if nombre:
                    return nombre
        inicios_lista = [
            "agrega ", "agregar ", "anade ", "anadir ", "pon ",
            "poner ", "mete ", "meter ", "introduce ", "introducir ",
        ]
        for patron in inicios_lista:
            if texto.startswith(patron):
                nombre = self.limpiar_nombre_cancion(texto[len(patron):])
                if nombre and nombre not in ("musica", "algo", "algo de musica"):
                    return nombre
        patrones_cancion = [
            "reproduce la cancion", "reproduce el audio", "reproduce musica de",
            "reproduce", "reproducir la cancion", "reproducir el audio",
            "reproducir", "quiero escuchar", "escucha", "escuchar",
            "pon la cancion", "pon el audio", "ponme", "pon",
        ]
        for patron in patrones_cancion:
            if texto.startswith(patron):
                nombre = self.limpiar_nombre_cancion(texto[len(patron):])
                if nombre and nombre not in ("musica", "algo de musica", "algo"):
                    return nombre
        return None

    def es_orden_memoria(self, texto):
        patrones = [
            "recuerda que", "recuerda mi", "recuerda mis", "recuerda el",
            "recuerda la", "recuerda los", "recuerda las", "recuerda esto",
            "guarda esto", "guarda que", "memoriza esto", "memoriza que",
            "quiero que recuerdes", "quiero que guardes", "no olvides que",
            "ten presente que", "anota que",
        ]
        if self.contiene_alguna(texto, patrones):
            return True
        # «miller recuerda tal cosa»: guardar, aunque no lleve «que» (no «recuérdame», que es una alarma, ni «recuerdas»).
        t = re.sub(r"^(?:miller\s+)?(?:por favor\s+)?", "", texto)
        return bool(re.match(r"recuerda\s+(?!de\b|sobre\b|cuando\b|si\b|lo que\b)\S+(?:\s+\S+){1,}", t))

    def es_consulta_memoria_general(self, texto):
        if self.es_consulta_memoria_tematica(texto):
            return False
        patrones = [
            "que recuerdas", "que recuerdas de mi", "que sabes de mi",
            "muestrame mi memoria", "muestra mi memoria", "mis recuerdos",
            "dime mis recuerdos", "que tienes guardado", "que tienes en memoria",
            "que sabes sobre mi",
        ]
        return self.contiene_alguna(texto, patrones)

    def es_consulta_memoria_tematica(self, texto):
        patrones = [
            "que recuerdas de ", "que recuerdas sobre ", "que recuerdas acerca de ",
            "te acuerdas de ", "te acuerdas sobre ", "te acuerdas acerca de ",
            "que sabes sobre ", "que sabes de ", "que tienes sobre ", "que tienes de ",
        ]
        return any(p in texto and texto.split(p, 1)[1].strip() for p in patrones)

    def dividir_ordenes(self, texto):
        """"busca netflix en el navegador y luego sube el volumen" -> dos órdenes. Solo divide si cada parte
        empieza por un verbo de orden y MILLER la entiende; "suma 2 y 3" o "a las 9 y 20" no se dividen."""
        t = self.normalizar_texto(texto)
        piezas = [p for p in self._RE_SEPARADOR.split(t) if p.strip()]
        resultado = []
        for pieza in piezas:
            trozos = re.split(r"\s+y\s+(?=(?:miller )?(?:por favor )?\S)", pieza)
            actual = trozos[0]
            for trozo in trozos[1:]:
                if self._RE_VERBO_ORDEN.match(trozo) and self._RE_VERBO_ORDEN.match(actual):
                    resultado.append(actual)
                    actual = trozo
                else:
                    actual = f"{actual} y {trozo}"
            resultado.append(actual)
        if len(resultado) < 2:
            return [texto]
        if any(self.detectar_intencion(p) == "DESCONOCIDA" for p in resultado):
            return [texto]
        return resultado

    def detectar_intencion_tecnica(self, texto):
        """Ventanas (minimizar, maximizar, restaurar), archivos, batería y ecualizador."""
        t = re.sub(r"^(?:miller\s+)?(?:por favor\s+)?", "", re.sub(r"[?!,¿¡]", " ", texto)).strip()
        t = re.sub(r"\s+", " ", t).strip(" .")
        if re.match(r"(minimiza|minimizar|minimizame|minimizate|esconde|maximiza|maximizar|maximizame|agranda)\b", t) or \
                re.match(r"(restaura|restaurar|muestra|trae)( la| el)? ventana\b", t) or \
                re.match(r"(pon|pone|deja|muestra)\b.+ en pantalla completa$", t):
            return "VENTANA"
        es_archivo = re.search(r"\b(archivo|documento|fichero)\b", t) or (self._RE_EXTENSION.search(t) and not self._RE_WEB.search(t))
        if es_archivo and re.match(r"(abre|abrir|abreme)\b", t):
            return "ABRIR_ARCHIVO"
        if es_archivo and re.match(r"(cierra|cerrar|cierrame)\b", t):
            return "CERRAR_ARCHIVO"
        if re.search(r"\b(bateria|baterias|pila del (equipo|portatil|computador)|nivel de carga|cuanta carga( tiene| queda)?)\b", t):
            return "BATERIA"
        if re.search(r"\b(cuanto|que tanto) (espacio|disco)( libre)?( (me )?queda| hay| tengo| tiene)?\b|\bespacio (libre|en (el )?disco)\b|"
                     r"\b(como|que tal) (esta|va|anda) el disco\b|\bdisco (lleno|libre)\b", t):
            return "ESPACIO_DISCO"
        if re.search(r"\b(sube|subir|subele|aumenta|aumentar|baja|bajar|bajale|reduce|reducir|mas|menos)\b(?:\s+\w+){0,3}?\s+"
                     r"(graves|bajos|medios|agudos|brillo)\b", t):
            return "ECUALIZADOR_AJUSTE"
        ecualizador_perfil = bool(re.search(r"\bperfil(es)?\b", t) and re.search(
            r"\b(crea|crear|creame|guarda|guardar|guardame|borra|borrar|elimina|eliminar|lista|que|pon|activa|usa|nuevo)\b", t))
        ecualizador_banda = bool(re.search(r"\b(pon|pone|deja|ajusta|ajustar|fija|fijar)\b.*\b(graves|bajos|medios|agudos|"
                                           r"brillo|altos)\b\s*(en|a|de|al)?\s*-?\d", t))
        ecualizador_modo = bool(re.fullmatch(r"(pon |activa )?(el )?modo (automatico|inteligente)", t))
        if re.search(r"\becualiz", t) or ecualizador_perfil or ecualizador_banda or ecualizador_modo or \
                re.fullmatch(r"(pon |activa )?(el )?(perfil|modo) (graves|agudos|voz|rock|pop|electronica|"
                             r"clasica|acustico|suave|plano)", t):
            return "ECUALIZADOR"
        return None

    def detectar_intencion_utilidades(self, texto):
        """Alarmas, cálculo, búsquedas en el navegador y en el explorador."""
        t = re.sub(r"^miller\s+", "", re.sub(r"[?!.,¿¡]", " ", texto)).strip()
        t = re.sub(r"\s+", " ", t)
        if _alarmas.es_pedido(t):
            return "ALARMA"
        if re.search(r"\b(dime|dame|cuentame|lee|leeme|que)\b.*\b(noticias?|titulares)\b|"
                     r"^(?:las |unas |dos |otras |mas |ultimas |nuevas |alguna |otra |algunas )*noticias?"
                     r"(?: (?:de hoy|del dia|nuevas|mas|de colombia|por favor))*$|"
                     r"\bque hay de nuevo\b|\bque esta pasando\b|\bque (?:ha pasado|paso) hoy en (?:el pais|colombia|el mundo)\b", t):
            return "NOTICIAS"
        if _calculadora.es_operacion(t):
            return "CALCULAR"
        if self._RE_BUSCAR_VERBO.match(t):
            if self._RE_ARCHIVO.search(t) and not re.search(r"\b(cancion|musica|internet|youtube|google)\b", t):
                return "BUSCAR_ARCHIVO"
            if self._RE_EN_NAVEGADOR.search(t):
                return "BUSCAR_NAVEGADOR"
        if re.match(r"^(?:por favor )?(?:abre|abrir|abreme|entra a|entra en|ve a|llevame a)\b", t) and (
                _navegacion.detectar_navegador(t) or re.search(r"\ben (?:el )?navegador\b", t)):
            return "ABRIR_SITIO_WEB"
        return None

    # Predicciones: qué canción saltará, lo que suele pedir a cada hora y lo que se ve venir en el equipo. Va antes que las
    # reglas de música («salta…», «pon…») y de batería o disco, que si no se quedarían estas frases.
    _RE_LISTA_SEGURA = re.compile(
        r"\b(?:arma|armame|haz|hazme|crea|creame|pon|ponme|prepara|preparame|dame|quiero)\b.*\blista\b.*"
        r"\b(?:que no (?:vaya a |voy a |vayas a )?(?:salt\w*|cort\w*|quit\w*)|segura|sin saltos|que no salto|de las que no salto)\b|"
        r"\blista (?:segura|sin saltos|que no (?:vaya a |voy a )?salt\w*)\b|"
        r"\b(?:pon|ponme|reproduce)\b.*\b(?:canciones|musica|temas)\b.*\bque no (?:vaya a |voy a )?salt\w*")
    _RE_PREDICCION_SALTO = re.compile(
        r"\b(?:crees|cree|piensas|calculas|sabes|adivinas|predices) (?:que|si) (?:la |lo |esta |esto )?(?:cancion )?"
        r"(?:voy a |vaya a |la voy a |la vaya a )?salt\w*|"
        r"\b(?:probabilidad|posibilidad|chance|prediccion)\w*(?: \w+){0,4}? (?:la |lo )?(?:salte|saltar|salto|saltos|saltarla)\b|"
        r"^(?:la|lo|esta|esto) (?:la )?(?:voy|vaya) a saltar$|^voy a saltar (?:esta|esto|la que suena)(?: cancion)?$")
    _RE_PREVISION = re.compile(
        r"\bprevision\b|\bcuando se (?:va a )?llen\w* (?:el|la|mi) (?:disco|biblioteca|cuota)|"
        r"\b(?:a que|que) ritmo se (?:llena|esta llenando|va llenando) (?:el|la|mi) (?:disco|biblioteca)|"
        r"\bse (?:esta|va) llenando (?:el|la|mi) (?:disco|biblioteca)|\bcuanto le queda al disco\b|"
        r"\b(?:cuanto|que tanto|a que ritmo) (?:crece|ha crecido|esta creciendo) (?:la|mi) biblioteca|"
        r"\bsalud de (?:la )?bateria\b|\bbateria (?:esta )?(?:gastada|desgastada|vieja|danada|en mal estado)|"
        r"\bdesgaste de (?:la )?bateria|\bcapacidad (?:original |real )?de (?:la )?bateria|"
        r"\b(?:audios?|archivos?|canciones?) (?:en riesgo|que (?:pueden|puedan|podrian|van a) (?:fallar|danarse|dar error)|"
        r"a punto de (?:danarse|fallar))|\b(?:que|cuales|hay) (?:audios?|archivos?|canciones?) (?:pueden|podrian) fallar")
    _RE_RUTINAS = re.compile(
        r"\b(?:que|cuales) (?:son )?(?:mis )?rutinas\b|\bmis rutinas\b|\bque rutinas (?:tengo|ves|conoces|has visto|sabes)\b|"
        r"\bque (?:suelo|acostumbro a) pedirte\b|\bque te (?:suelo|acostumbro a) pedir\b|"
        r"\bque (?:me )?(?:vas a|piensas) ofrecer a (?:cada|que) hora\b")

    def detectar_intencion_prediccion(self, texto):
        t = re.sub(r"[?!.,¿¡]", "", texto).strip()
        t = re.sub(r"^miller\s+", "", t)
        if self._RE_RUTINAS.search(t) and not re.search(r"\b(?:inicia|empieza|haz|ejecuta|activa)\b", t):
            return "RUTINAS"
        if self._RE_PREVISION.search(t):
            return "PREVISION"
        if self._RE_LISTA_SEGURA.search(t):
            return "LISTA_SEGURA"
        if self._RE_PREDICCION_SALTO.search(t):
            return "PREDICCION_SALTO"
        return None

    def detectar_intencion_iniciativa(self, texto):
        """Hablar por iniciativa propia y nombre aprendido."""
        t = re.sub(r"[?!.,¿¡]", "", texto).strip()
        t = re.sub(r"^miller\s+", "", t)
        if re.search(r"(formas|maneras|variantes|variaciones) de (tu|su) nombre|nombres? (aprendidos?|que reconoces)|"
                     r"como reconoces tu nombre|que nombres reconoces", t):
            return "NOMBRES_APRENDIDOS"
        if re.match(r"olvida (el nombre|la forma|la variante|la variacion) ", t):
            return "OLVIDAR_NOMBRE"
        descanso = self.detectar_intencion_descanso(t)
        if descanso:
            return descanso
        if re.search(r"\bno (me )?interrump\w*|no pidas permiso|desactiva (la )?iniciativa|no hables por tu cuenta", t):
            return "PAUSAR_INICIATIVA"
        if re.search(r"activa (la )?iniciativa|puedes (volver a )?(hablar|pedir permiso)|habla cuando (quieras|tengas)", t):
            return "REANUDAR_INICIATIVA"
        if re.fullmatch(r"(exporta|guarda|copia|salva) (tu yo|tu esencia|tu ser)", t):
            return "EXPORTAR_YO"
        if re.fullmatch(r"(importa|carga|restaura|recupera) (tu yo|tu esencia|el yo|otro yo)", t):
            return "IMPORTAR_YO"
        if re.search(r"\b(tu|la) trinidad\b|tu (yo|cuerpo|mente) (y|,)? ?tu (yo|cuerpo|mente)", t):
            return "TRINIDAD"
        if re.search(r"tus limites|tus limitaciones|que no puedes hacer|que limites tienes", t):
            return "LIMITES"
        if re.search(r"que (has|hemos) vivido|tus (propios )?recuerdos|que recuerdas (de ti|de nosotros)|nuestra historia", t):
            return "MIS_RECUERDOS"
        if re.fullmatch(r"(?:de|sobre) que (?:estabamos|estamos|hablabamos|ibamos a|estuvimos) ?(?:hablando|hablar)?|"
                        r"cual (?:era|es) el tema|en que (?:estabamos|ibamos|quedamos)|que (?:estabamos|ibamos) diciendo|"
                        r"de que va (?:la|esta) conversacion|cual era el hilo|que temas hemos (?:hablado|tocado)", t):
            return "TEMA_CONVERSACION"
        if re.fullmatch(r"amplia la ultima consulta|(?:cuentame|dime) mas de lo que buscaste|sigue con lo de internet", t):
            return "AMPLIAR_CONSULTA"
        if re.fullmatch(r"(?:cuanto|que tanto) (?:contexto|espacio del chat|memoria del chat|capacidad del chat) (?:queda|te queda|"
                        r"tienes|llevas|hay|usas)|(?:como (?:va|esta)|estado de|nivel de|uso de) (?:el |la |tu )?(?:contexto|capacidad del chat|"
                        r"ventana de contexto)|(?:cuanto|como) (?:esta|va) (?:de )?lleno el chat|capacidad del chat|contexto del chat", t):
            return "ESTADO_CONTEXTO"
        if RE_CONVERSACION_SOBRE.fullmatch(t):
            return "CONVERSACION_SOBRE"
        if re.fullmatch(r"que (?:te )?(?:he dicho|dije|decia|te dije|te pregunte|te he preguntado|te pedi|te he pedido)"
                        r"(?: antes| hace un momento| hace rato| hasta ahora| hoy| primero| al principio)?|"
                        r"que fue lo (?:ultimo|primero) que te (?:dije|pregunte|pedi)|que te estaba (?:diciendo|preguntando)|"
                        r"(?:recuerdas|te acuerdas de) (?:lo )?que te (?:dije|pregunte|pedi)(?: antes)?", t):
            return "CONVERSACION_USUARIO"
        if re.fullmatch(r"que (?:me )?(?:dijiste|has dicho|respondiste|contestaste|me dijiste|me respondiste)"
                        r"(?: antes| hace un momento| hace rato)?|repite(?:me)? lo (?:que|ultimo que) (?:dijiste|me dijiste)|"
                        r"(?:como|que) dijiste|no te (?:entendi|escuche|oi)(?: bien)?|puedes repetir(?: lo que dijiste)?|"
                        r"que fue lo (?:ultimo|que) que (?:me )?dijiste", t):
            return "CONVERSACION_MILLER"
        if re.fullmatch(r"(?:haz(?:me)? un |dame un |un )?resumen de (?:la|nuestra|esta) (?:conversacion|charla)|"
                        r"que recuerdas de (?:esta|nuestra|la) (?:conversacion|charla|platica)(?: de hoy)?|"
                        r"que (?:sabes|recuerdas) de lo que (?:hemos hablado|hablamos)|"
                        r"resume(?:me)? (?:la|nuestra|esta) (?:conversacion|charla)|que hemos hablado(?: hasta ahora| hoy)?|"
                        r"de que hemos hablado(?: hasta ahora| hoy)?|resumen de lo (?:hablado|que hablamos)", t):
            return "RESUMEN_CONVERSACION"
        if re.fullmatch(r"(?:olvida|olvidate de|reinicia) (?:toda |todo )?(?:la conversacion|el contexto|lo que hablamos|"
                        r"lo hablado)(?: entera)?|borra el contexto|empieza de cero|empecemos de (?:cero|nuevo)|(?:vamos a )?empezar de cero", t):
            return "OLVIDAR_CONVERSACION"
        if re.fullmatch(r"(?:limpia|limpiar|limpiame|vacia|vaciar|borra|borrar)\s+(?:la\s+|de\s+la\s+|el\s+|del\s+)?"
                        r"(?:terminal|pantalla|consola|chat|conversacion)", t):
            return "LIMPIAR_CHAT"
        if re.search(r"tu cuerpo|(que|cuanta|tu) energia( tienes)?$|estas cansado|tus sentidos", t):
            return "CUERPO"
        if re.search(r"hablame de ti|cuentame (de|sobre) ti|tu (yo|esencia|identidad|ser)\b|quien eres (realmente|en realidad|de verdad)|"
                     r"que te hace unico", t):
            return "QUIEN_SOY"
        gusto = self.detectar_gusto(t)                            # antes que los elogios: «me gusta esta canción» no es un cumplido
        if gusto:
            return gusto
        valoracion = self.detectar_valoracion(t)
        if valoracion:
            return valoracion
        if re.search(r"\b(adivinanzas?|acertijos?)\b", t) and (self._RE_CHISTE.fullmatch(t) or re.search(
                r"\b(juguemos|jugar|juega|juegas|hazme|ponme|dime|cuentame|echame|quiero|otra|una)\b", t)):
            return "ADIVINANZA"
        if self._RE_CHISTE.fullmatch(t):
            return "CHISTE"
        if self._RE_RISA.fullmatch(t):
            return "RISA"
        if self._RE_RECHAZO_BROMA.fullmatch(t):
            return "RECHAZO_BROMA"
        if re.fullmatch(r"(no (hagas|digas|quiero) (mas )?(bromas|chistes)|no bromees|deja (las|de hacer) bromas|sin (bromas|chistes)|deja los chistes)( por favor)?", t):
            return "BROMAS_NO"
        if re.fullmatch(r"(puedes|vuelve a) (bromear|hacer bromas)|haz bromas|activa (tu |el )?humor", t):
            return "BROMAS_SI"
        if re.search(r"^(en )?que (estas |andas )?(piensas|pensando)$|en que piensas|que tienes en (la|tu) (cabeza|mente)|que pasa por tu (cabeza|mente)", t):
            return "PENSAMIENTO"
        if re.search(r"^(?:a ti )?(?:que|cuales?) (?:musica|canciones?|artistas?|temas?) no te gusta|que (?:cancion|musica|tema) te gusta menos|"
                     r"cual es la (?:cancion|musica) que menos te gusta|que no te gusta (?:escuchar|oir)|que (?:canciones|musica) odias|"
                     r"hay (?:alguna|algo) (?:cancion |musica )?que no te guste", t):
            return "DISGUSTO_MUSICAL"
        if re.search(r"^(a ti )?te gusta (esta|esa|la|lo que) ?(cancion|musica|tema|suena|esta sonando)?|que (musica|canciones|artistas?) te gustan?|"
                     r"cual es tu (musica|cancion|artista) favorit[ao]|que opinas de (esta|la) (cancion|musica)|"
                     r"que te parece (esta|la) (cancion|musica)|(te gusta|que opinas de|que te parece) (el tema|la cancion) \w", t):
            return "GUSTO_MUSICAL"
        if re.search(r"(que|que es lo que) (necesitas|te hace falta)$|te falta algo|como (te )?has estado|(tu|su|el) equilibrio|tus necesidades|tus (tres )?circulos|como (estan|van) tus (necesidades|circulos)|"
                     r"equilibrio (emocional|interior)|estas equilibrado|que te falta", t):
            return "EQUILIBRIO"
        if re.search(r"\b(conexiones|asociaciones)\b|\bque se relaciona\b|\bque (recuerdos|cosas) (se )?relacion", t):
            return "CONEXIONES"
        if re.search(r"que sabes de ti|conocete|aprende de ti( mismo)?|mirate a ti( mismo)?|tu (cache|cacheo)|"
                     r"que tienes en (cache|memoria cache)|autoconocimiento|cuanto sabes de ti", t):
            return "AUTOCONOCIMIENTO"
        if re.search(r"como te sientes|que sientes|como (te )?(encuentras|estas) de animo|tu (estado de )?animo|"
                     r"(que tal|como) (va |te va |te fue |fue |ha ido |te ha ido )?(tu|el) dia|como te (va|ha ido|fue)( hoy)?$|"
                     r"estado (emocional|de animo)|tus emociones|estas (feliz|contento|triste|enojado|aburrido|preocupado)|"
                     r"que emocion", t):
            return "EMOCION"
        if re.search(r"tu (personalidad|caracter|forma de ser|temperamento)|como es tu (personalidad|caracter)", t):
            return "PERSONALIDAD"
        if self._RE_ENSENAR.match(t) or self._RE_ENSENAR.match("miller " + t):
            return "ENSENAR_ORDEN"
        if self._RE_ENSENAR_SINONIMO.match(t):
            return "ENSENAR_SINONIMO"
        if re.fullmatch(r"(ejecuta |aplica |haz |lanza )?(el )?plan de olvido", t):
            return "PLAN_OLVIDO"
        if re.search(r"\b(que|cuales?|lo que) (he |has |ha )?olvid(ado|aste)\b", t):
            return "OLVIDADOS"
        if re.search(r"memoria (a |de )?(corto|corta) plazo|que (recuerdas|recuerda) de hoy|de que (hablamos|hablabamos)|"
                     r"que te he dicho", t):
            return "MEMORIA_CORTO"
        if re.search(r"memoria (a |de )?larg[oa] plazo|cuantos recuerdos (tienes|tengo|guardas)", t):
            return "MEMORIA_LARGO"
        if re.match(r"olvida (todo )?lo de ", t):
            return "OLVIDAR_TEMA"
        if re.match(r"recupera (lo olvidado|lo que olvidaste|los recuerdos olvidados) (de|sobre) ", t):
            return "RECUPERAR_OLVIDADO"
        if self._RE_OLVIDAR_SINONIMO.match(t):
            return "OLVIDAR_SINONIMO"
        if re.search(r"(que|cuales) sinonimos (has|tienes|aprendiste)|sinonimos aprendidos", t):
            return "SINONIMOS_APRENDIDOS"
        if re.search(r"(que|cuales) ordenes (has aprendido|aprendiste)|ordenes aprendidas", t):
            return "ORDENES_APRENDIDAS"
        if re.search(r"que (musica|canciones) (escuche|he escuchado|sono|sonaron|oi)|musica (de hoy|de ayer)|"
                     r"(resumen|diario) musical|que escuche (hoy|ayer)", t):
            return "MUSICA_DEL_DIA"
        if re.search(r"cambia(r)? (de |la |tu )?voz|otra voz|usa (la )?voz|pon (la )?voz|voz (mexicana|latina|espanola|de espana)|"
                     r"que voz (tienes|usas)|cual es tu voz", t):
            return "CAMBIAR_VOZ"
        if re.search(r"\b(?:sell|cell)(?:ar|a|ame) (?:(?:el|tu|su|este|mi) )?(?:codigo|programa|sistema)\b|\b(?:sell|cell)alo\b|acepta (?:los )?cambios del codigo", t):
            return "SELLAR_CODIGO"
        if re.search(r"estado de (la )?seguridad|seguridad del sistema|hay (alertas|ataques|amenazas)|informe de seguridad", t):
            return "SEGURIDAD"
        if re.fullmatch(r"que sabes|dime (todo )?lo que sabes|todo lo que sabes|que conoces|que sabes de todo|"
                        r"informe general|reporte general", t):
            return "CONOCIMIENTO_GENERAL"
        if re.fullmatch(r"que (tienes|tiene) (que|para) decir(me)?|tienes algo (que|para) decir(me)?|"
                        r"(alguna |hay |tienes |que )?novedad(es)?|que (me )?querias decir|adelante|diga|digame|siga|"
                        r"hable|habla|proceda|permiso concedido|tiene permiso|tienes permiso", t):
            return "NOVEDADES"
        return None

    _RE_DE_MUSICA = re.compile(r"\b(cancion(es)?|tema|temas|musica|rola|tonada)\b|\b(esta|este|esa)$|lo que (suena|esta sonando)")

    _RE_DORMIR = re.compile(
        r"\b(?:me voy a|voy a|ya me voy a|ya voy a|me vo a|nos vamos a|ya nos vamos a) (?:dormir|acostar|la cama)\b|"
        r"\bhora de (?:dormir|acostarse|acostarme|ir a la cama)\b|\bme (?:estoy quedando|voy a quedar) dormido\b|"
        r"\b(?:activa |pon |entra en |inicia )?(?:el )?modo (?:noche|nocturno|descanso|dormir|sueno)\b")

    def detectar_intencion_descanso(self, t):
        """«me voy a dormir». La bitácora es interna: no tiene órdenes de voz."""
        if self._RE_DORMIR.search(t):
            return "DORMIR"
        return None

    def detectar_gusto(self, t):
        """Lo que usted opina de una canción, y pedir las que le gustan."""
        if re.fullmatch(r"(pon|ponme|poner|reproduce|toca|quiero (oir|escuchar)) tu (cancion|musica|tema) (favorit[ao]|preferid[ao])", t):
            return "PONER_FAVORITA_DE_MILLER"
        if re.fullmatch(r"((cual|que) (es|era) )?tu (cancion|musica|tema) (favorit[ao]|preferid[ao])|(cual|que) (cancion|musica|tema) te gusta mas|"
                        r"(cual|que) es la (cancion|musica|tema) que mas te gusta", t):
            return "FAVORITA_DE_MILLER"
        if re.fullmatch(r"((cual|que) (es|era) )?mi (cancion|musica|tema) (favorit[ao]|preferid[ao])|(cual|que) (cancion|musica|tema) me gusta mas", t):
            return "FAVORITA_DEL_USUARIO"
        if re.fullmatch(r"por ?que (?:pusiste|elegiste|escogiste|suena|sono|me pusiste|has puesto|reproduces|tocas) "
                        r"(?:esta|esa|este|ese)?(?: (?:cancion|musica|tema|pista))?|por ?que (?:esta|esa) (?:cancion|musica|tema)|"
                        r"por ?que suena (?:esto|eso)", t):
            return "POR_QUE_CANCION"
        if re.fullmatch(r"(?:que|cuales) canciones (?:me )?(?:salto|salte|he saltado|quito|paso)(?: mas)?|"
                        r"como (?:salto|he saltado|me salto) (?:las )?canciones|que sabes de (?:mis|como hago los) saltos|"
                        r"(?:dime|dame) (?:mis|los) saltos|como voy saltando (?:las )?canciones|(?:mis|los) saltos de (?:musica|canciones)|"
                        r"que (?:cancion|canciones) (?:me canso|me cansan|estan descansando)", t):
            return "SALTOS_MUSICA"
        if re.search(r"^(pon|ponme|poner|reproduce|toca|quiero (oir|escuchar)) .*(favoritas|que (mas )?me gustan)$", t):
            return "PONER_FAVORITAS"
        if re.search(r"^(que|cuales|lista|dime|muestra(me)?) .*\b(canciones|musica|temas)\b.*\bme gustan?$|^mis (canciones )?favoritas$", t):
            return "LISTAR_FAVORITAS"
        if re.search(r"\bquita(le)? (el|mi) me gusta\b", t):
            return "QUITAR_GUSTO"
        if re.search(r"\bcual es$|^(que|cual|quien|como|si) ", t) or not self._RE_DE_MUSICA.search(t):
            return None
        if re.search(r"\bno me (gusta|gusto|agrada|encanta)\b|\bodio\b", t):
            return None if re.search(r"\b(cambia(la)?|pon otra|quita(la)?|salta(la)?|siguiente)\b", t) else "NO_ME_GUSTA_CANCION"
        if re.search(r"\bme (gusta|encanta|gusto|fascina)\b|\b(dale|ponle|marca) (un |el |como )?me gusta\b|\bamo (esta|este)\b", t):
            return None if re.search(r"\b(pon|ponme|repite|reproduce)\b(?! (un )?me gusta)", t) else "ME_GUSTA_CANCION"
        return None

    def detectar_valoracion(self, t):
        """Felicitación o regaño SIN otra orden dentro ("muy bien Miller" sí; "muy bien, pon música" no)."""
        try:
            from cerebro.emociones import Emociones
        except Exception:
            return None
        for patron, intencion in ((Emociones._RE_REPROCHE, "REPROCHE"), (Emociones._RE_ELOGIO, "ELOGIO")):
            if patron.search(t):
                resto = [p for p in patron.sub(" ", t).split() if p not in self._RELLENO_VALORACION]
                if len(resto) <= 1:
                    return intencion
        return None

    def detectar_intencion_descarga(self, texto):
        t = texto
        if not re.search(r"descarg", t) and not re.search(r"\b(baja|bajar|bajame)\b.*\b(cancion|tema|musica|tonada)\b", t):
            return None
        if re.search(r"\b(volumen|carpeta)\b", t):
            return None
        if not re.search(r"descarg", t) and re.search(r"\b(baja|bajar|bajame)\b\s+(?:la |una |esa |esta |mi )?(cancion|tema|musica|tonada)\s*$", t.strip()):
            return None                              # "baja la música" sin nombre es bajar el volumen, no descargar
        if re.search(r"\b(cancela|cancelar|deten|detener|para|parar|aborta|abortar)\b", t):
            return "CANCELAR_DESCARGA"
        if re.search(r"(como va|estado|progreso|avance|termino|ya termino|ya acabo).*descarg|descarg\w* (va|lleva)", t):
            return "ESTADO_DESCARGA"
        return "DESCARGAR_MUSICA"

    def detectar_intencion_pruebas(self, texto):
        """Pruebas de la carpeta test/: "probar voz", "probar todos los módulos"..."""
        t = texto
        if re.search(r"\b(resultado|resultados|resumen|informe)\b.*\bpruebas?\b|"
                     r"como (salieron|fueron|fue|salio|van|va) (las |la )?pruebas?", t):
            return "RESULTADO_PRUEBAS"
        if re.search(r"\b(que|cuales) pruebas\b|lista de (las )?pruebas|pruebas (hay|disponibles|tienes|puedes)", t):
            return "LISTAR_PRUEBAS"
        verbo = re.search(r"\b(prueba|probar|pruebame|pruebalo|pruebala|testea|testear|testeame|diagnostica|diagnosticar)\b", t) \
            or re.search(r"\b(ejecuta|ejecutar|corre|correr|lanza|lanzar|haz|hacer|inicia|iniciar)\b.*\b(prueba|pruebas|test|tests)\b", t)
        if not verbo:
            return None
        if re.search(r"\b(todos|todas|todo|completo|completa|general|cada)\b", t):
            return "PROBAR_TODOS_MODULOS"
        return "PROBAR_MODULO"

    def detectar_intencion_papelera(self, t):
        """Papelera de canciones: borrar una, ver qué hay, vaciarla."""
        if "papelera" in t:
            if re.search(r"\b(vacia|vaciar|vaciala|limpia|limpiar)\b", t):
                return "VACIAR_PAPELERA"
            if re.search(r"\b(que hay|que tiene|lista|listar|muestra|mostrar|ver|contenido|cuantas|cuantos|revisa)\b", t):
                return "LISTAR_PAPELERA"
        if self._RE_BORRAR_CANCION.search(t) and not self._RE_NO_ES_CANCION.search(t):
            return "BORRAR_CANCION"
        return None

    def detectar_intencion_biblioteca(self, texto):
        """Devuelve la intención del supervisor de biblioteca o None."""
        t = texto
        if re.search(r"\b(confirma|confirmar|confirmo)\b.*\blimpieza\b", t):
            return "CONFIRMAR_LIMPIEZA"
        if re.search(r"\b(cancela|cancelar)\b.*\blimpieza\b", t):
            return "CANCELAR_LIMPIEZA"
        intencion_papelera = self.detectar_intencion_papelera(t)
        if intencion_papelera:
            return intencion_papelera
        # Ayuda y supervisor
        if re.search(r"\b(ayuda|comandos|que puedes hacer|opciones)\b.*\bbiblioteca\b", t):
            return "AYUDA_BIBLIOTECA"
        if "supervisor" in t:
            if re.search(r"\b(pausa|pausar|pausalo|suspende|suspender|deten|detener|apaga|apagar|desactiva|desactivar)\b", t):
                return "PAUSAR_SUPERVISOR"
            if re.search(r"\b(reanuda|reanudar|continua|continuar|activa|activar|enciende|encender|inicia|iniciar|arranca)\b", t):
                return "REANUDAR_SUPERVISOR"
            return "ESTADO_SUPERVISOR"
        nombres = r"\b(nombres?|titulos?)\b.*\b(cancion(es)?|musica|biblioteca|archivos)\b"
        if re.search(nombres, t) or re.search(r"\b(cancion(es)?|musica|biblioteca)\b.*\bnombres?\b", t):
            if re.search(r"\b(deshaz|deshacer|devuelve|devolver|restaura|regresa|vuelve a poner)\b", t):
                return "DESHACER_NOMBRES"
            if re.search(r"\b(ordena|ordenar|estandariza\w*|arregla|arreglar|limpia|limpiar|corrige|corregir|organiza|organizar|normaliza)\b", t):
                return "ORDENAR_NOMBRES"
        if re.search(r"\brescat\w*\b.*\b(cancion(es)?|musica|biblioteca|cuarentena)\b|"
                     r"\b(recupera|recuperar|devuelve|devuelveme|restaura|restaurar)\b.*\b(mis canciones|las canciones|"
                     r"mi musica|la musica)\b", t) and not self.contiene_alguna(t, ["recuerdo", "memoria", "papelera"]):
            return "RESCATAR_CANCIONES"
        # Restaurar desde cuarentena
        verbo_restaurar = re.search(r"\b(restaura|restaurar|restaurame|recupera|recuperar|devuelve|devolver)\b", t)
        if verbo_restaurar and not self.contiene_alguna(t, ["recuerdo", "memoria"]):
            return "RESTAURAR_CUARENTENA"
        if re.search(r"\b(saca|sacar)\b.*\bcuarentena\b", t):
            return "RESTAURAR_CUARENTENA"
        # Eliminar definitivamente / plan de eliminación (antes que "limpiar")
        borrar = r"\b(elimina|eliminar|eliminame|borra|borrar|borrame|suprime|suprimir|destruye)\b"
        if re.search(r"\b(vacia|vaciar|vacíala|vaciala)\b.*\bcuarentena\b", t) or (
                re.search(borrar, t) and re.search(r"cuarentena|defectuos|definitivamente|para siempre", t)):
            return "VACIAR_CUARENTENA"
        if re.search(r"plan de (eliminacion|borrado)|eliminacion automatica|borrado automatico|"
                     r"que (se va|vas) a (eliminar|borrar)|cuando (se )?(eliminan|borran|elimina|borra|eliminaras|borraras)", t):
            return "PLAN_ELIMINACION"
        if re.search(r"\b(repara|reparar|reparame|arregla|arreglar|arreglame|corrige|corregir)\b", t) and re.search(
                r"biblioteca|archivo|cancion|musica|audio|adulterad|extension|formato", t):
            return "REPARAR_BIBLIOTECA"
        # Resultado de la limpieza / reparación
        if re.search(r"(resultado|resumen|como (fue|salio|quedo)).*\b(reparacion|arreglo)\b|\bque (reparaste|arreglaste)\b", t):
            return "RESULTADO_LIMPIEZA"
        if re.search(r"(resultado|resumen|como (fue|salio|quedo)).*\blimpieza\b|\bque (limpiaste|moviste)\b", t):
            return "RESULTADO_LIMPIEZA"
        objetos = r"(biblioteca|duplicad|repetid|copias|danad|corrupt|ilegible|no (son |es )?compatible|incompatible|adulterad)"
        es_cola = self.contiene_alguna(t, ["cola", "lista de reproduccion"])
        # Limpiar (pide confirmación en Comandos)
        if not es_cola and re.search(
            r"\b(limpia|limpiar|limpiame|elimina|eliminar|borra|borrar|quita|quitar|"
            r"aparta|apartar|mueve|mover|manda|ordena|ordenar|depura|depurar)\b", t
        ) and (re.search(objetos, t) or "cuarentena" in t):
            return "LIMPIAR_BIBLIOTECA"
        # Revisar / escanear
        if re.search(r"\b(revisa|revisar|analiza|analizar|escanea|escanear|examina|examinar|"
                     r"comprueba|comprobar|verifica|verificar)\b", t) and re.search(
                r"\b(biblioteca|mis canciones|la musica|mi musica|los audios|mis audios|archivos de audio)\b", t):
            return "REVISAR_BIBLIOTECA"
        if "cuarentena" in t:
            return "LISTAR_CUARENTENA"
        if re.search(r"adulterad|disfrazad|incongruen|mal etiquetad|extension (falsa|incorrecta|equivocada|mala)|"
                     r"(falsa|incorrecta|equivocada) extension|extensiones (falsas|incorrectas)", t):
            return "LISTAR_ADULTERADOS"
        if re.search(r"danad|corrupt|ilegible|no (se pueden|puedes|puedo) reproducir", t):
            return "LISTAR_DANADOS_BIBLIOTECA"
        if re.search(r"duplicad|(canciones|archivos|audios|pistas) repetid|copias", t):
            return "LISTAR_DUPLICADOS_BIBLIOTECA"
        if re.search(r"no (son |es |sean |)compatible|incompatible|formatos? (raro|desconocido|que no)", t):
            return "LISTAR_NO_COMPATIBLES_BIBLIOTECA"
        if re.search(r"\b(estado|informe|reporte|resumen|salud|como esta|como va)\b.*\bbiblioteca\b", t):
            return "ESTADO_BIBLIOTECA"
        return None

    def parece_pregunta(self, texto):
        palabras = [
            "que", "como", "cuando", "donde", "porque", "por que", "cual",
            "cuales", "quien", "cuanto", "cuantos", "puedes", "sabes",
        ]
        if "?" in texto:
            return True
        palabras_texto = texto.split()
        return bool(palabras_texto) and palabras_texto[0] in palabras

    def parece_orden(self, texto):
        verbos = [
            "abre", "abrir", "cierra", "cerrar", "crea", "crear", "ejecuta",
            "ejecutar", "inicia", "iniciar", "pon", "reproduce", "reproducir",
            "pausa", "reanuda", "deten", "detener", "siguiente", "anterior",
            "agrega", "agregar", "anade", "meter", "mete", "haz", "hacer",
            "dime", "muestrame", "muestra", "guarda", "recuerda", "sube", "subir",
            "baja", "bajar", "aumenta", "aumentar", "disminuye", "disminuir",
            "reduce", "reducir", "silencia", "silenciar", "empieza", "comienza",
            "activa", "activar", "realiza",
        ]
        return any(texto.startswith(v) or f" {v} " in texto for v in verbos)

    def es_pregunta_contextual_corta(self, texto):
        palabras = texto.split()
        frases = [
            "y para que", "y eso", "y porque", "y por que", "por que", "porque",
            "como", "y como", "y despues", "y luego", "para que", "que pasa",
            "y entonces",
        ]
        return texto in frases or (len(palabras) <= 4 and any(texto.startswith(f) for f in frases))

    def corregir_patron(self, texto):
        """Palabras mal oídas -> la orden conocida más parecida. Devuelve (frase, intención) o None."""
        if self.corrector is None or not texto:
            return None
        try:
            if not getattr(self, "_vocabulario_memoria", False):     # lo que ya funcionó también es vocabulario
                self._vocabulario_memoria = True
                comandos = self.memoria._aprendizaje().get("comandos", {}) if hasattr(self.memoria, "_aprendizaje") else {}
                self.corrector.agregar_frases(f for d in comandos.values() for f in d.get("frases", {}))
            corregida = self.corrector.corregir(texto)
        except Exception:
            return None
        if corregida == texto:
            return None
        intencion = self.detectar_intencion(corregida)
        return (corregida, intencion) if intencion != "DESCONOCIDA" else None

    # ------------------------------------------------------------ cuando ninguna regla la reconoce
    def interpretar(self, texto):
        """Lo que quiso decir, cuando ninguna regla lo reconoce. None si no es una orden."""
        with _CARGA_ENTENDIMIENTO:
            if "_entendimiento" not in self.__dict__:
                self._preparar_entendimiento()
        return self._entendimiento.interpretar(re.sub(r"^miller\s+", "", texto)) if self._entendimiento else None

    def _preparar_entendimiento(self):
        try:
            e = Entendimiento(significado=Significado(configuracion.RUTA_MODELOS / "significado"))
            alias = self.memoria._aprendizaje().get("alias", {}) if hasattr(getattr(self, "memoria", None), "_aprendizaje") else {}
            for frase, a in alias.items():                   # lo que ya le enseñó también son ejemplos
                if isinstance(a, dict) and a.get("intencion") in e.ordenes:
                    e._aprendidas[frase] = a["intencion"]
            e._entrenar()
            e.interpretar("hola")
            self._entendimiento = e
        except Exception as error:
            print(f"[CEREBRO] Entendimiento no disponible: {error}")
            self._entendimiento = None

    def _comprender(self, normalizado, intencion):
        """Ninguna regla la reconoció: ¿qué quiso decir? Devuelve (frase, intención, pregunta)."""
        if intencion == "PREGUNTA_INTERNET" and self.es_orden_internet(normalizado):
            return normalizado, intencion, None
        r = self.interpretar(normalizado)
        if not r:
            return normalizado, intencion, None
        delicada = r["intencion"] == "REPARAR_BIBLIOTECA"      # toca archivos: siempre pregunta
        if r["certeza"] == "segura" and not delicada:
            return r["orden"], self.detectar_intencion(r["orden"]), None
        if intencion == "PREGUNTA_INTERNET":
            return normalizado, intencion, None
        self.pedir_confirmacion({"tipo": "orden", "frase": re.sub(r"^miller\s+", "", normalizado), "orden": r["orden"],
                                 "intencion": r["intencion"]})
        return normalizado, intencion, f"¿Quiere que {r['pregunta']}, señor?"

    def pedir_confirmacion(self, asunto, segundos=None):
        """Deja una pregunta de sí o no en el aire. La respuesta la atiende _resolver_confirmacion. Si nadie contesta en
        RESPUESTA_ESPERA_S, MILLER deja de esperar."""
        segundos = segundos if segundos is not None else getattr(configuracion, "RESPUESTA_ESPERA_S", 15)
        self._confirmar = {**asunto, "hasta": time.monotonic() + float(segundos)}

    def hay_confirmacion_pendiente(self):
        c = getattr(self, "_confirmar", None)
        return bool(c and time.monotonic() < c["hasta"])

    def _respuesta_rutina(self, c, acepto):
        """Apunta el sí o el no a una rutina ofrecida (tres «no» de más y no la vuelve a ofrecer). True si queda callada."""
        if not isinstance(c, dict) or c.get("tipo") != "rutina":
            return False
        anotar = getattr(getattr(self, "memoria", None), "respuesta_rutina", None)
        try:
            return bool(anotar(c.get("clave", ""), acepto)) if callable(anotar) else False
        except Exception as error:
            print(f"[CEREBRO] Rutina: {error}")
            return False

    def _resolver_confirmacion(self, normalizado):
        """Sí o no a «¿quiere que…?», dicho como se habla («sí», «sisas», «claro», «sí, pon la música», «no gracias»).
        Devuelve (respuesta, None), (None, orden confirmada) o (None, None) si habla de otra cosa.
        «No, sube el volumen»: no a lo preguntado y la orden nueva sigue su camino (None, «sube el volumen»)."""
        c, self._confirmar = self._confirmar, None
        r = respuestas.entender(normalizado)
        if r.clase == "no":
            callada = self._respuesta_rutina(c, False)
            if r.resto and self.detectar_intencion(r.resto) != "DESCONOCIDA":
                return None, r.resto
            return ("De acuerdo, señor. No se lo vuelvo a ofrecer." if callada else "De acuerdo, señor."), None
        if r.clase != "si":
            return None, None
        if c["tipo"] == "rutina":                       # la rutina que le ofreció a su hora: dijo que sí, se hace
            self._respuesta_rutina(c, True)
            self.ultima_entrada = c["orden"]            # lo que se aprende es la orden, no el «sí»
            return None, c["orden"]
        if c["tipo"] == "yo":
            return self.ser.confirmar_importacion(c["ruta"]), None
        if c["tipo"] == "limpiar_chat":                  # «¿Lo limpio ya?» (contexto casi lleno): sí
            self.ultima_intencion = "LIMPIAR_CHAT"
            return self.limpiar_chat(), None
        self._entendimiento.aprender(c["frase"], c["intencion"])
        if hasattr(self.memoria, "aprender_alias"):
            self.memoria.aprender_alias(c["frase"], c["orden"], c["intencion"], "confirmada")
        return None, c["orden"]


# ======================================================================================================================
# CONTEXTO DE LAS ÓRDENES
# ======================================================================================================================
# "otra vez" / "de nuevo" / "repítelo"        -> repite la última orden
# "más" / "un poco más" / "menos"             -> sigue con lo último (volumen, graves, agudos...)
# "ciérralo" / "minimízalo" / "maximízalo"    -> sobre el último programa o archivo abierto o nombrado
# "y en brave" / "ahora en firefox"           -> repite la última búsqueda o página en otro navegador
# "y los agudos" (tras subir los graves)      -> misma acción sobre otra banda del ecualizador
NO_REPETIR = {"SALIR", "LIMPIAR_CHAT", "CONVERSACION_SOBRE", "CONVERSACION_USUARIO", "CONVERSACION_MILLER", "OLVIDAR_CONVERSACION", "BORRAR_CANCION", "VACIAR_PAPELERA", "VACIAR_CUARENTENA", "CONFIRMAR_LIMPIEZA",
              "OLVIDAR_NOMBRE", "DESCONOCIDA", "ELOGIO", "REPROCHE", "CERRAR_APLICACION", "CERRAR_ARCHIVO"}
VIGENCIA = 900.0                                     # s: pasado ese tiempo ya no se da por supuesto el contexto
MAX_HISTORIAL_CONTEXTO = 30                          # órdenes seguidas que tiene presentes
_NAVEGADORES = r"(chrome|google chrome|edge|microsoft edge|firefox|brave|opera)"
_BANDA = r"(graves|bajos|medios|agudos|brillo)"
_PRONOMBRE = r"(?:lo|la|los|las)"


class ContextoOrdenes:
    def __init__(self):
        self.ultima = None                           # {"frase", "intencion", "momento"}
        self.objetivo = None                         # último programa o archivo abierto / nombrado
        self.cancion = None                          # última canción nombrada por usted
        self.historial = []

    def registrar(self, intencion, frase, **entidades):
        if not intencion or intencion == "DESCONOCIDA":
            return
        self.ultima = {"frase": frase, "intencion": intencion, "momento": time.monotonic()}
        self.historial = (self.historial + [self.ultima])[-MAX_HISTORIAL_CONTEXTO:]
        if entidades.get("objetivo"):
            self.objetivo = entidades["objetivo"]
        if entidades.get("cancion"):
            self.cancion = entidades["cancion"]

    def ultima_de(self, *intenciones):
        """La última orden de alguno de esos tipos que siga vigente, o None. Para preguntas de seguimiento."""
        ahora = time.monotonic()
        for entrada in reversed(self.historial):
            if entrada["intencion"] in intenciones and ahora - entrada["momento"] < VIGENCIA:
                return entrada
        return None

    def _vigente(self):
        return self.ultima if self.ultima and time.monotonic() - self.ultima["momento"] < VIGENCIA else None

    def resolver(self, frase):
        """La frase completa a la que se refiere, o None si la frase ya es una orden por sí misma."""
        t = re.sub(r"[?!.,¿¡]", "", str(frase or "")).strip()
        t = re.sub(r"^miller\s+", "", t)
        ultima = self._vigente()
        objetivo = self.objetivo if ultima else None
        if objetivo:
            if re.fullmatch(rf"(cierra{_PRONOMBRE}|cierra eso|cierra esa ventana|ya cierra{_PRONOMBRE})", t):
                return f"cierra {objetivo}"
            if re.fullmatch(rf"(minimiza{_PRONOMBRE}|minimiza eso|esconde{_PRONOMBRE})", t):
                return f"minimiza {objetivo}"
            if re.fullmatch(rf"(maximiza{_PRONOMBRE}|agranda{_PRONOMBRE}|pon{_PRONOMBRE} en grande)", t):
                return f"maximiza {objetivo}"
            if re.fullmatch(rf"(restaura{_PRONOMBRE}|muestra{_PRONOMBRE}|trae{_PRONOMBRE}|vuelve a mostrar{_PRONOMBRE})", t):
                return f"restaura la ventana de {objetivo}"
        cancion = self.cancion if ultima else None
        if cancion:
            if re.fullmatch(rf"(pon{_PRONOMBRE}(?: otra vez| de nuevo)?|pon esa(?: cancion)?|vuelve a poner{_PRONOMBRE}|"
                            rf"pon la de antes|pon esa de antes)", t):
                return f"pon {cancion}"
            if re.fullmatch(rf"(agrega{_PRONOMBRE} a la cola|pon{_PRONOMBRE} en la cola|a la cola)", t):
                return f"agrega {cancion} a la cola"
            if re.fullmatch(rf"(esa me gusta|esta me gusta|me gusta esa|me gusta esta|marca{_PRONOMBRE} como favorita)", t):
                return f"me gusta {cancion}"
        if not ultima:
            return None
        intencion, anterior = ultima["intencion"], ultima["frase"]
        ajuste = self._ajuste_de_lo_anterior(t, intencion, anterior)
        if ajuste:
            return ajuste
        if re.fullmatch(r"(otra vez|de nuevo|repitelo|repite eso|hazlo otra vez|hazlo de nuevo|una vez mas|"
                        r"vuelve a hacerlo|lo mismo)", t):
            return None if intencion in NO_REPETIR else anterior
        if re.fullmatch(r"(mas|un poco mas|otro poco|aun mas|todavia mas|mas fuerte|sube mas)", t):
            if intencion in ("SUBIR_VOLUMEN", "ECUALIZADOR_AJUSTE"):
                return anterior if not re.search(r"\b(baja|reduce|disminuye|menos)\b", anterior) else None
            if intencion == "BAJAR_VOLUMEN":
                return "sube el volumen"
        if re.fullmatch(r"(menos|un poco menos|mas bajo|mas suave|baja mas)", t):
            if intencion in ("BAJAR_VOLUMEN", "SUBIR_VOLUMEN"):
                return "baja el volumen"
            if intencion == "ECUALIZADOR_AJUSTE":
                return re.sub(r"\b(sube|aumenta|mas)\b", "baja", anterior)
        m = re.fullmatch(r"(?:y|ahora|mejor)?\s*(?:en|con)?\s*(?:el )?(?:navegador )?" + _NAVEGADORES, t)
        if m and intencion in ("BUSCAR_NAVEGADOR", "ABRIR_SITIO_WEB"):
            sin_nav = re.sub(r"\s*(?:en|con)\s+(?:el\s+)?(?:navegador\s+)?" + _NAVEGADORES + r"\b", "", anterior)
            sin_nav = re.sub(r"\s*en (?:el )?navegador\b", "", sin_nav)
            return f"{sin_nav} en {m.group(1)}"
        m = re.fullmatch(r"(?:y|ahora)\s+(?:los |el |la )?" + _BANDA, t)
        if m and intencion == "ECUALIZADOR_AJUSTE":
            return re.sub(_BANDA, m.group(1), anterior)
        return self._seguimiento(t)

    def _ajuste_de_lo_anterior(self, t, intencion, anterior):
        """«ahora al 40», «mejor a las 7», «cancélala»: cambia un dato de la orden anterior, no la orden entera."""
        if intencion == "ESTABLECER_VOLUMEN":
            n = _numero_suelto(t)
            if n is not None:
                return f"pon el volumen al {n} %"
        if intencion == "ALARMA":
            if re.fullmatch(r"(?:cancel|quit|borr|elimin)\w*(?: (?:la|esa|esta|eso))?(?: alarma)?", t):
                return "cancela la ultima alarma"
            m = re.fullmatch(r"(?:no,? |mejor |ahora |cambial[oa] )?(?:a las|a la|para las) (.+)", t)
            if m:
                objeto = "el despertador" if re.search(r"despi?ert", anterior) else "la alarma"
                return f"cambia {objeto} a las {m.group(1)}"
        return None

    # Preguntas de seguimiento: «¿y la fecha?» después de «¿qué hora es?». La frase sola no dice nada; con lo anterior sí.
    SEGUIMIENTOS = (
        (r"(?:y )?(?:la )?fecha|(?:y )?que dia(?: es)?", "que dia es hoy"),
        (r"(?:y )?(?:la )?hora|(?:y )?que hora(?: es)?", "que hora es"),
        (r"(?:y )?(?:la )?bateria|(?:y )?cuanta bateria", "cuanta bateria queda"),
        (r"(?:y )?(?:las )?noticias", "dime las noticias"),
        (r"(?:y )?(?:el )?clima|(?:y )?(?:el )?tiempo", "que clima hace"),
    )
    PREGUNTAS_CORTAS = ("HORA", "FECHA", "BATERIA", "NOTICIAS", "CLIMA", "PREGUNTA_INTERNET")

    def _seguimiento(self, t):
        """«y la fecha», «y el clima»: solo vale justo después de otra pregunta corta, para que una palabra suelta
        en mitad de una charla no se tome por una orden."""
        if not t.startswith("y ") and len(t.split()) > 3:
            return None
        if self.ultima_de(*self.PREGUNTAS_CORTAS) is None:
            return None
        for patron, orden in self.SEGUIMIENTOS:
            if re.fullmatch(patron, t):
                return orden
        return None


# ======================================================================================================================
# CORRECTOR DE PALABRAS MAL OÍDAS
# ======================================================================================================================
_PYTHON = {"self", "def", "return", "none", "true", "false", "elif", "else", "import", "from", "class", "try",
           "except", "lambda", "while", "for", "not", "and", "with", "print", "str", "int", "len", "dict", "list",
           "getattr", "hasattr", "isinstance", "texto", "intencion", "respuesta", "normalizado", "fullmatch", "search"}


class Corrector:
    """Vocabulario de órdenes: las palabras de las reglas del cerebro y las frases que ya funcionaron.
    Una palabra desconocida se cambia por la más parecida del vocabulario (p. ej. «reprodusir» -> «reproducir»)."""
    MINIMO_LETRAS, PARECIDO = 4, 0.78

    def __init__(self, fuentes=(), frases=()):
        """frases puede ser una función: entonces el vocabulario se arma la primera vez que hace falta corregir algo
        (leer y limpiar el código del cerebro costaba ~0,1 s en cada arranque, y casi nunca se usa)."""
        self._fuentes = [Path(f) for f in fuentes]
        self._extra = set()
        self._vocabulario = None
        self._perezosas = frases if callable(frases) else None
        if self._perezosas is None:
            self.agregar_frases(frases)

    def _cargar(self):
        if self._perezosas is not None:
            fabrica, self._perezosas = self._perezosas, None
            self.agregar_frases(fabrica())
        palabras = set()
        for fuente in self._fuentes:
            try:
                palabras.update(re.findall(r"[a-z]{3,}", sin_tildes(fuente.read_text(encoding="utf-8"))))
            except OSError:
                pass
        self._vocabulario = frozenset((palabras | self._extra) - _PYTHON)
        self._ordenado = sorted(self._vocabulario)
        self.corregir_palabra.cache_clear()

    def agregar_frases(self, frases):
        nuevas = {p for f in frases for p in re.findall(r"[a-z]{3,}", sin_tildes(f))} - self._extra
        if nuevas:
            self._extra |= nuevas
            if self._vocabulario is not None:
                self._vocabulario = None                  # se reconstruye en la próxima corrección

    @property
    def vocabulario(self):
        if self._vocabulario is None:
            self._cargar()
        return self._vocabulario

    @lru_cache(maxsize=2048)
    def corregir_palabra(self, palabra):
        if len(palabra) < self.MINIMO_LETRAS or palabra.isdigit() or palabra in self.vocabulario:
            return palabra
        candidatas = [p for p in self._ordenado if abs(len(p) - len(palabra)) <= 2 and p[0] == palabra[0]]
        mejor = get_close_matches(palabra, candidatas, n=1, cutoff=self.PARECIDO)
        return mejor[0] if mejor else palabra

    def corregir(self, frase):
        """Devuelve la frase con las palabras mal oídas corregidas (o la misma si no hay nada que corregir)."""
        palabras = sin_tildes(frase).split()
        vocabulario = self.vocabulario
        return " ".join(self.corregir_palabra(p) if p not in vocabulario else p for p in palabras)

    def __hash__(self):
        return id(self)


# ======================================================================================================================
# ENTENDER POR PARECIDO
# ======================================================================================================================
# MILLER · Entendimiento: comprender lo que se quiere decir, no solo las palabras exactas.
#
# Las reglas del cerebro van primero (son exactas). Cuando ninguna encaja, esto compara la frase con EJEMPLOS de cada orden y
# con lo que usted le ha ido enseñando, por raíces de palabras, trozos de palabra y sinónimos. No necesita internet ni modelos.
#
# Da la intención y su certeza:
#   «segura»  se hace sin preguntar      «duda»  se pregunta «¿quiere que…?» y, si dice que sí, se aprende para siempre.
# Las órdenes que borran o cierran algo no están aquí: esas se dicen claras.
SEGURA, DUDA = "segura", "duda"
MINIMO_SEGURA, MINIMO_DUDA, MARGEN = 0.50, 0.34, 0.06            # solo con palabras
SIG_SEGURA, SIG_DUDA, SIG_MARGEN = 0.42, 0.22, 0.12               # con el modelo de significado
FRENO, AGUDEZA = 0.3, 6.0

# intención: (orden exacta que ejecuta el cerebro, cómo se pregunta, ejemplos)
ORDENES = {
    "SUBIR_VOLUMEN": ("sube el volumen", "suba el volumen", (
        "mas volumen", "mas fuerte", "mas duro", "mas alto", "no se escucha", "casi no se oye", "esta muy bajito", "suena muy bajo",
        "no escucho nada", "dale volumen", "subele", "ponle mas volumen", "hazlo sonar mas fuerte", "sube eso", "no alcanzo a oir",
        "no se oye casi nada", "ponlo mas fuerte", "dale mas duro a eso", "quiero que suene mas alto",
        "echale mas volumen a esa vaina", "apenas se alcanza a escuchar", "metele mas potencia")),
    "BAJAR_VOLUMEN": ("baja el volumen", "baje el volumen", (
        "menos volumen", "mas bajo", "mas suave", "mas bajito", "mas pasito", "esta muy fuerte", "esta muy alto", "esta muy duro",
        "suena muy duro", "bajale", "hace mucho ruido la musica", "me aturde", "me duelen los oidos", "no tan fuerte", "demasiado alto",
        "eso esta muy duro", "me esta aturdiendo la musica", "ponlo mas pasito", "suena demasiado fuerte",
        "tengo dolor de cabeza bajale un poquito", "los vecinos se van a quejar del ruido",
        "mas despacio la musica que hay gente durmiendo")),
    "SIGUIENTE_CANCION": ("siguiente cancion", "pase a la siguiente canción", (
        "cambia la cancion", "cambiala", "pon otra", "otra cancion", "salta la cancion", "pasa esta", "quita esta y pon otra",
        "estoy cansado de esta", "la que sigue", "adelanta la cancion", "pasala", "me aburrio esta cancion",
        "esta no me gusta cambiala", "salta esta", "pon otra distinta", "ya me canse de esta cancion",
        "que cancion tan fea ponme otra", "adelantala", "vamos con la proxima")),
    "ANTERIOR_CANCION": ("cancion anterior", "vuelva a la canción anterior", (
        "la de antes", "la que estaba antes", "regresa a la anterior", "devuelve la cancion", "vuelve a poner la pasada",
        "la cancion pasada", "ponme de nuevo la que acaba de sonar", "retrocede una cancion",
        "devuelvete a la que sonaba antes", "quiero oir otra vez la de antes", "echate para atras una cancion")),
    "PAUSAR_MUSICA": ("pausa la musica", "pause la música", (
        "para la cancion", "deten un momento la musica", "ponle pausa", "un momento", "espera un segundo", "me llaman por telefono",
        "estoy en una llamada", "frena la musica", "deja la musica quieta un rato", "me estan hablando",
        "para un momento la musica", "espera que me estan llamando", "congela la cancion",
        "dame un minuto de silencio que voy a contestar", "deten eso un segundito")),
    "REANUDAR_MUSICA": ("continua la musica", "siga con la música", (
        "sigue la musica", "quita la pausa", "dale otra vez a la musica", "continua sonando", "vuelve a poner la musica",
        "ya puedes seguir", "sigue la cancion", "retoma la musica",
        "sigue con la musica", "ya puedes seguir sonando", "listo ya volvi dale a la musica")),
    "DETENER_MUSICA": ("deten la musica", "quite la música", (
        "quita la musica", "apaga la musica", "ya no quiero musica", "no mas musica", "corta la musica", "quita eso que suena",
        "deja de sonar", "termina la musica", "basta de musica",
        "quita esa musica", "no quiero mas musica", "ya estuvo bueno de musica por hoy")),
    "REPRODUCIR_MUSICA": ("pon musica", "ponga música", (
        "quiero musica", "ponme algo", "suelta un tema", "animame", "algo de ambiente", "quiero escuchar algo", "pon un temazo",
        "hace falta musica", "alegra esto con musica", "una rolita", "musica por favor", "que suene algo",
        "ambienta esto con algo", "quiero oir algo bueno", "animame con un temita", "ponle sabor a esto",
        "quisiera escuchar musica un rato")),
    "ESTADO_REPRODUCTOR": ("que esta sonando", "le diga qué está sonando", (
        "como se llama esta cancion", "que cancion es esta", "quien canta", "de quien es esta cancion", "que tema es este",
        "nombre de la cancion", "que estamos oyendo", "que artista es", "cual es esta cancion",
        "como se llama este tema", "quien canta esto", "que es lo que esta sonando ahorita", "me gusta esta cancion cual es",
        "de que grupo es lo que suena")),
    "HORA": ("que hora es", "le diga la hora", (
        "dime la hora", "dame la hora", "que hora tienes", "hora actual", "me das la hora", "sabes que hora es",
        "que horas tenemos", "que hora sera",
        "me dices la hora", "que horas son", "ya es muy tarde o que hora tenemos", "oye tienes la hora")),
    "FECHA": ("que fecha es hoy", "le diga la fecha", (
        "que dia es hoy", "dime la fecha", "a que fecha estamos", "a como estamos hoy", "que dia estamos", "en que fecha vamos",
        "fecha de hoy",
        "en que dia estamos", "a cuanto estamos hoy", "hoy que dia cae")),
    "BATERIA": ("estado de la bateria", "revise la batería", (
        "cuanta bateria queda", "como va la bateria", "cuanta pila tiene el computador", "queda carga", "hay que conectar el cargador",
        "nivel de bateria", "aguanta la bateria", "porcentaje de carga del portatil",
        "cuanta carga le queda al computador", "me va a aguantar la pila del portatil",
        "se va a apagar el portatil o todavia tiene carga")),
    "NOTICIAS": ("noticias", "le cuente las noticias", (
        "que hay de nuevo en el mundo", "dame las noticias", "que ha pasado hoy en el pais", "titulares de hoy", "ponme al dia",
        "cuentame las novedades del mundo", "que dicen los periodicos", "ultimas noticias", "lo ultimo que ha pasado",
        "que esta pasando en el mundo", "cuentame lo ultimo que ha ocurrido", "leeme los titulares")),
    "EMOCION": ("como te sientes", "le cuente cómo me siento", (
        "como estas", "como andas", "que tal estas", "estas bien", "como va tu animo", "te sientes bien", "que tal te va",
        "como amaneciste", "estas contento", "te pasa algo", "te noto raro",
        "como andas de animo", "que tal te sientes hoy", "estas bien", "como te encuentras hoy amigo", "te sientes triste")),
    "MOSTRAR_COLA_AUDIO": ("muestra la cola", "le diga qué hay en la cola", (
        "que cancion viene", "que sigue despues", "que canciones vienen", "proximas canciones", "que hay en la cola",
        "que va a sonar luego",
        "cual sigue",
        "que viene despues", "que canciones siguen", "que tenemos preparado para despues de esta")),
    "LISTAR_AUDIOS": ("lista las canciones", "liste las canciones", (
        "que canciones hay", "que musica hay guardada", "muestrame los temas que tienes", "cuales canciones tienes",
        "todas las canciones que hay",
        "que temas hay", "ver mi musica",
        "dime que temas tienes guardados", "que musica tengo en el computador")),
    "SILENCIAR": ("silencia el audio", "silencie el audio", (
        "sin sonido", "quita el sonido", "ponlo en mudo", "mutea", "silencio por favor", "calla la musica", "que no suene", "callate",
        "callate un rato la musica", "quitale el sonido", "deja todo en silencio")),
    "QUITAR_SILENCIO": ("quita el silencio", "devuelva el sonido", (
        "devuelve el sonido", "activa el sonido", "que vuelva el sonido", "ya puede sonar", "quita el mudo", "desmutea")),
    "AYUDA": ("comandos", "le muestre lo que sé hacer", (
        "que puedes hacer", "que sabes hacer", "en que me ayudas", "como te uso", "que funciones tienes", "para que sirves",
        "que te puedo pedir",
        "necesito ayuda contigo",
        "que sabes hacer", "en que me puedes ayudar", "explicame que cosas haces")),
    "ESTADO_BIBLIOTECA": ("estado de la biblioteca", "revise cómo está la biblioteca", (
        "como esta mi musica", "como esta la biblioteca", "cuantas canciones hay", "mi coleccion esta bien",
        "hay canciones danadas en mi coleccion",
        "como esta mi coleccion de musica")),
    "REPARAR_BIBLIOTECA": ("repara la biblioteca", "repare la biblioteca", (
        "arregla los archivos de musica", "hay canciones que no suenan", "repara las canciones danadas", "corrige los formatos",
        "convierte las canciones", "algunas canciones no se reproducen",
        "arreglame las canciones que no suenan")),
    "CANCION_FAVORITA": ("cual es mi cancion favorita", "le diga su canción favorita", (
        "que cancion escucho mas", "mi cancion preferida", "la que mas me gusta", "lo que mas oigo", "la cancion que mas pongo",
        "cual es la que mas escucho")),
    "ALEATORIO_MUSICA": ("modo aleatorio", "active el modo aleatorio", (
        "mezcla la musica", "en desorden", "revuelve las canciones", "ponlas al azar", "que salgan al azar", "orden aleatorio", "barajalas",
        "mezclame las canciones", "pon las canciones salteadas")),
    "REPETIR_AUDIO": ("repite la cancion", "repita esta canción", (
        "en bucle", "que se repita", "dejala repitiendo", "ponla en repeticion", "la misma una y otra vez", "no la cambies repitela",
        "que esta se quede sonando en bucle", "ponla otra vez cuando termine y asi")),
    "NOVEDADES": ("novedades", "le cuente lo que tengo pendiente", (
        "tienes algo que contarme", "que me cuentas", "que has hecho", "alguna noticia tuya", "ha pasado algo por aqui")),
    "ELOGIO": ("bien hecho", "", (
        "que bueno eres", "lo haces muy bien", "que inteligente", "me encanta como trabajas", "estuvo genial", "eres un crack",
        "buenisimo lo tuyo",
        "que bien lo haces")),
    "QUIEN_SOY": ("hablame de ti", "le hable de mí", (
        "cuentame de ti", "quien eres realmente", "cual es tu esencia", "que te hace unico", "como eres tu", "que piensas de ti mismo",
        "que te hace diferente a otros asistentes")),
    "CUERPO": ("como esta tu cuerpo", "le diga cómo estoy de energía", (
        "estas cansado", "tienes energia", "necesitas descansar", "como estas de energia", "tienes sueno", "estas agotado",
        "te ves cansado")),
}
from cerebro.variantes import ejemplos_extra as _ejemplos_extra  # noqa: E402
_ejemplos_extra(ORDENES)

# Charla corriente: para reconocer que NO es una orden.
CHARLA = (
    "voy a salir un rato", "manana tengo clase", "que rico estuvo el almuerzo", "mi tia vive lejos", "hay que comprar pan",
    "no encuentro las llaves",
    "llego tarde al trabajo", "el perro esta ladrando", "me duele la espalda", "esta haciendo frio", "se fue la luz",
    "van a venir unos amigos",
    "compre unos zapatos", "ese equipo juega mal", "tengo hambre", "que pelicula tan buena", "la reunion es a las tres",
    "cuanto vale el dolar",
    "quien invento el telefono", "cual es la capital de francia", "cuantos planetas hay", "como se hace una torta",
    "que es la fotosintesis",
    "mi hijo saco buenas notas", "toca pagar el arriendo", "abre la ventana que hace calor", "pasame el control", "cierra la puerta",
    "estoy esperando un paquete", "el bus no llega", "ayer me acoste tarde", "vamos a comer", "dile que ya voy", "eso no es asi",
    "si claro",
    "no te creo", "que pena con usted", "como se llama tu primo", "donde queda la farmacia", "estoy agotado de trabajar",
    "el jefe esta bravo",
    "la nina esta dormida", "hay mucho trafico", "se dano la nevera", "me voy a hacer un cafe", "manana tengo que ir al banco",
    "la vecina compro un perro", "el partido estuvo buenisimo", "no se que hacer con el carro", "mi mama viene el domingo",
    "pasame la sal", "esta lloviendo muy fuerte", "cuanto cuesta un kilo de arroz", "quien descubrio america",
    "el tema de la reunion es importante", "que bonito esta el dia", "voy a pasear al perro", "la comida quedo deliciosa",
    "recuerdale a juan lo de la factura", "tengo sueno me voy a dormir", "que calor hace", "mi hermano se compro un computador",
    "estoy cansado del trabajo",
    "la fuerza de la gravedad es constante", "manana juega la seleccion", "cuantos habitantes tiene colombia",
    "el volumen de una esfera", "esa pelicula estuvo aburrida", "hay que cambiar el bombillo",
    "la temperatura del agua", "la velocidad de la luz")

_RELLENO = {"miller", "senor", "por", "favor", "porfa", "oye", "hey", "el", "la", "los", "las", "un", "una", "me", "te", "se", "lo", "le", "que",
            "de", "a", "y", "es", "eso", "esto", "ya", "ahi", "ahorita", "ahora", "bueno", "pues", "si", "al", "en", "con", "mi",
            "del", "puedes",
            "podrias", "quiero", "quisiera", "necesito", "dime", "muy", "para", "hoy", "esta", "este", "estan", "no", "hay", "tan"}
# Palabras que quieren decir lo mismo al hablar de estas órdenes (raíz -> raíz común).
_IGUALES = {g[0]: g for g in (
    ("cancion", "tema", "temita", "temazo", "rola", "rolita", "pista"), ("fuerte", "duro", "alto", "alta", "durisimo", "aturde", "aturdiendo", "ruidoso"),
    ("bajo", "bajito", "pasito", "suave", "suavecito"), ("oir", "escuchar", "oye", "escucha", "escucho", "oigo", "oyendo", "escuchando"),
    ("quita", "quitale", "saca", "apaga", "corta"), ("cambia", "cambiala", "pasa", "pasala", "salta", "saltala", "brinca"),
    ("cansado", "cansé", "canse", "aburrio", "aburri", "harto", "agotado"), ("bateria", "pila", "carga"), ("computador", "portatil", "ordenador", "equipo", "pc"),
    ("sigue", "seguir", "siguen", "continua", "retoma", "viene", "vienen", "sigan"), ("para", "frena", "congela", "deten", "quieta", "pausa"),
    ("mezcla", "mezclame", "revuelve", "baraja", "barajalas"), ("bucle", "repite", "repitiendo", "repeticion", "repita"),
    ("animo", "sientes", "andas", "estado"), ("falta", "faltan", "perdieron", "desaparecieron"), ("devuelve", "devuelveme", "devuelvemelas", "devuelvete", "regresa", "vuelve"),
    ("arregla", "arreglame", "repara", "corrige"), ("llaman", "llamando", "llamada", "telefono"), ("pasado", "ocurrido", "sucedido", "pasando", "pasa"),
    ("guardados", "guardada", "tienes", "hay"), ("coleccion", "biblioteca", "discografia"), ("hora", "horas"), ("antes", "anterior", "pasada"))}
_RAIZ = {}
for _comun, _grupo in _IGUALES.items():
    for _p in _grupo:
        _RAIZ.setdefault(_p, _comun)


def rasgos(texto):
    """Lo que caracteriza una frase: palabras (por su sentido), parejas y trozos de palabra."""
    palabras = [_RAIZ.get(p, p) for p in limpio(texto).split()]
    utiles = [p for p in palabras if p not in _RELLENO]
    r = Counter()
    for p in utiles:
        r["=" + p] += 1.0
        if len(p) > 4:
            r["~" + p[:5]] += 0.6
            for i in range(len(p) - 3):
                r["." + p[i:i + 4]] += 0.12
    for p in palabras:                                        # el relleno distingue poco, pero «no se oye» no es «se oye»
        if p in _RELLENO and p != "miller":
            r["-" + p] += 0.18
    for a, b in zip(palabras, palabras[1:]):
        r[f"{a}_{b}"] += 0.5
    return r, len(utiles)


class Entendimiento:
    def __init__(self, ordenes=None, significado=None):
        self.ordenes = ordenes or ORDENES
        self.significado = significado if significado is not None and significado.disponible() else None
        self._lineal = None                                   # clasificador sobre los vectores de significado
        self._ejemplos = []                                   # [(intención, vector unitario)]
        self._aprendidas = {}
        self._entrenar()

    def _entrenar(self):
        crudos = [(i, rasgos(e)[0]) for i, (orden, _p, ejemplos) in self.ordenes.items() for e in (orden, *ejemplos)]
        crudos += [(i, rasgos(e)[0]) for e, i in self._aprendidas.items()]
        en = {}
        for i, r in crudos:                                   # en cuántas órdenes DISTINTAS sale cada rasgo
            for k in r:
                en.setdefault(k, set()).add(i)
        total = len(self.ordenes)
        self._peso = {k: math.log(1 + total / len(v)) for k, v in en.items()}
        self._raro = math.log(1 + total)
        self._ejemplos = [(i, self._vector(r)) for i, r in crudos]

    def _entrenar_significado(self):
        """Un clasificador lineal (mínimos cuadrados con freno) sobre los vectores de los ejemplos. Tarda ~1 s, una vez."""
        import numpy as np
        frases = [(i, limpio(e)) for i, (orden, _p, ejemplos) in self.ordenes.items() for e in (orden, *ejemplos)]
        frases += [(i, e) for e, i in self._aprendidas.items()] + [("", e) for e in CHARLA]
        X = [self.significado.vector(e) for _i, e in frases]
        if any(x is None for x in X):
            self.significado = None
            return
        X, clases = np.array(X), [*self.ordenes, ""]
        self._centro = X.mean(axis=0)
        X = X - self._centro
        X /= np.linalg.norm(X, axis=1, keepdims=True)
        Y = -np.ones((len(X), len(clases)))
        for fila, (i, _e) in enumerate(frases):
            Y[fila, clases.index(i)] = 1.0
        peso = np.array([1.0 / sum(1 for j, _e in frases if j == i) ** 0.5 for i, _e in frases])
        K = X @ X.T                                            # forma dual: tantas incógnitas como ejemplos
        A = np.linalg.solve(K + np.diag(FRENO / peso), Y + 1.0)
        self._lineal, self._clases = X.T @ A, clases

    def por_significado(self, texto):
        """{intención: probabilidad} ('' = charla). {} si no hay modelo."""
        if self.significado is None:
            return {}
        import numpy as np
        if self._lineal is None:
            self._entrenar_significado()
        v = self.significado.vector(limpio(texto)) if self.significado is not None else None
        if v is None:
            return {}
        v = v - self._centro
        notas = (v / (float(np.linalg.norm(v)) or 1.0)) @ self._lineal
        e = np.exp((notas - notas.max()) * AGUDEZA)
        return dict(zip(self._clases, (e / e.sum()).tolist()))

    def _vector(self, r):
        v = {k: n * self._peso.get(k, self._raro) for k, n in r.items()}
        norma = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {k: x / norma for k, x in v.items()}

    def aprender(self, frase, intencion):
        """Una frase confirmada por usted se vuelve un ejemplo más."""
        frase = limpio(frase)
        if intencion in self.ordenes and frase and self._aprendidas.get(frase) != intencion:
            self._aprendidas[frase] = intencion
            for vieja in list(self._aprendidas)[:-300]:
                del self._aprendidas[vieja]
            self._entrenar()
            self._lineal = None

    def puntuar(self, texto):
        """[(puntos 0-1, intención)] de mejor a peor."""
        r, utiles = rasgos(texto)
        if not r:
            return []
        v = self._vector(r)
        por = {}
        for i, e in self._ejemplos:
            corto, largo = (v, e) if len(v) < len(e) else (e, v)
            por.setdefault(i, []).append(sum(x * largo.get(k, 0.0) for k, x in corto.items()))
        salida = []
        for i, notas in por.items():
            notas.sort(reverse=True)
            salida.append((round(0.8 * notas[0] + 0.2 * sum(notas[:3]) / min(3, len(notas)), 4), i))
        salida.sort(reverse=True)
        return salida

    # Palabras que por sí solas no dicen qué hacer: «dime algo» no es «ponme algo» (el «pon» es lo que manda).
    _GENERICAS = {"algo", "cosa", "cosas", "nada", "todo", "otra", "otro", "mas", "aqui", "alla", "asi"}

    def interpretar(self, texto):
        """{'intencion', 'orden', 'pregunta', 'certeza', 'puntos'} o None si no se parece a ninguna orden."""
        if len(limpio(texto).split()) > 14:                   # una explicación larga no es una orden suelta
            return None
        utiles = [p for p in (_RAIZ.get(p, p) for p in limpio(texto).split()) if p not in _RELLENO]
        if utiles and all(p in self._GENERICAS for p in utiles):
            return None                                       # charla: que la atienda la conversación
        notas = self.puntuar(texto)
        prob = self.por_significado(texto)
        if prob:                                              # las dos miradas juntas: lo que dice y lo que significa
            palabras = {i: n for n, i in notas}
            juntas = sorted(((0.65 * p + 0.35 * min(1.0, palabras.get(i, 0.0) * 1.2), i) for i, p in prob.items()), reverse=True)
            return self._decidir(juntas, SIG_SEGURA, SIG_DUDA, SIG_MARGEN)
        if not notas or notas[0][0] < MINIMO_DUDA:
            return None
        puntos, intencion = notas[0]
        # Palabras con contenido que ninguna orden usa («lloviendo», «carro»): probablemente se habla de otra cosa.
        ajenas = [p for p in (_RAIZ.get(p, p) for p in limpio(texto).split())
                  if p not in _RELLENO and "=" + p not in self._peso and "~" + p[:5] not in self._peso]
        puntos *= 0.8 ** len(ajenas)
        if puntos < MINIMO_DUDA:
            return None
        return self._decidir([(puntos, intencion), *((n - (notas[0][0] - puntos), i) for n, i in notas[1:2])], MINIMO_SEGURA, MINIMO_DUDA, MARGEN)

    def _decidir(self, notas, minimo_segura, minimo_duda, margen):
        puntos, intencion = notas[0]
        if not intencion or puntos < minimo_duda:
            return None
        segunda = notas[1][0] if len(notas) > 1 else 0.0
        orden, pregunta, _e = self.ordenes[intencion]
        segura = puntos >= minimo_segura and puntos - segunda >= margen
        if not segura and (not pregunta or puntos - segunda < 0.02):
            return None
        return {"intencion": intencion, "orden": orden, "pregunta": pregunta, "certeza": SEGURA if segura else DUDA, "puntos": round(puntos, 3)}


# ======================================================================================================================
# MODELO DE SIGNIFICADO (OPCIONAL)
# ======================================================================================================================
# MILLER · Significado: convierte una frase en un vector, de modo que «no alcanzo a oír» quede cerca de «sube el volumen».
#
# Usa un modelo pequeño que corre en este equipo (modelos/significado, 135 MB, ~10 ms por frase). No sale nada a internet.
# Solo necesita onnxruntime y numpy, que ya vienen con la voz neural; el lector de vocabulario está escrito aquí.
# Sin el modelo, disponible() es False y MILLER entiende por palabras, como siempre.
INICIO, FIN, DESCONOCIDO = 0, 2, 3
MAX_PIEZAS = 64


class Significado:
    ARCHIVOS = ("model_quantized.onnx", "tokenizer.json")

    def __init__(self, carpeta):
        self.carpeta = Path(carpeta)
        self._lock = threading.Lock()
        self._sesion = self._vocabulario = None
        self._fallo = False
        self._cache = {}

    def disponible(self):
        return not self._fallo and all((self.carpeta / a).is_file() for a in self.ARCHIVOS)

    def _cargar(self):
        import onnxruntime as ort
        vocabulario = json.loads((self.carpeta / "tokenizer.json").read_text(encoding="utf-8"))["model"]["vocab"]
        self._vocabulario = {pieza: (i, puntos) for i, (pieza, puntos) in enumerate(vocabulario)}
        self._largo = 20
        opciones = ort.SessionOptions()
        opciones.intra_op_num_threads = 2                      # no acapara el equipo mientras suena la música
        opciones.log_severity_level = 3
        self._sesion = ort.InferenceSession(str(self.carpeta / "model_quantized.onnx"), opciones, providers=["CPUExecutionProvider"])
        self._entradas = {e.name for e in self._sesion.get_inputs()}

    def piezas(self, texto):
        """La división en piezas más probable (Viterbi sobre el vocabulario unigrama)."""
        s = "▁" + "▁".join(unicodedata.normalize("NFKC", str(texto)).split())
        mejor = [(0.0, 0, DESCONOCIDO)] + [(-1e18, 0, DESCONOCIDO)] * len(s)
        for fin in range(1, len(s) + 1):
            for ini in range(max(0, fin - self._largo), fin):
                pieza = self._vocabulario.get(s[ini:fin])
                if pieza is None and fin - ini > 1:
                    continue
                i, puntos = pieza or (DESCONOCIDO, -30.0)
                total = mejor[ini][0] + puntos
                if total > mejor[fin][0]:
                    mejor[fin] = (total, ini, i)
        ids, fin = [], len(s)
        while fin > 0:
            _p, ini, i = mejor[fin]
            ids.append(i)
            fin = ini
        return [INICIO, *ids[::-1][:MAX_PIEZAS - 2], FIN]

    def vector(self, texto):
        """Vector unitario de la frase, o None si el modelo no está o falla."""
        import numpy as np
        texto = str(texto).strip()
        if texto in self._cache:
            return self._cache[texto]
        if not texto or not self.disponible():
            return None
        try:
            with self._lock:
                if self._sesion is None:
                    self._cargar()
                ids = np.array([self.piezas(texto)], dtype=np.int64)
                todo = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
                salida = self._sesion.run(None, {k: v for k, v in todo.items() if k in self._entradas})[0][0].mean(axis=0)
        except Exception as error:
            print(f"[SIGNIFICADO] Modelo no disponible: {error}")
            self._fallo = True
            return None
        v = salida / (float(np.linalg.norm(salida)) or 1.0)
        if len(self._cache) > 2000:
            self._cache.clear()
        self._cache[texto] = v
        return v
