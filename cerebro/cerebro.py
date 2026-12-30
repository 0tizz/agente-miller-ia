"""MILLER · EL CEREBRO: coordina. Recibe una frase, decide qué hacer y a quién encargárselo, y guarda lo que pasó.

    frase -> ENTENDER (entendimiento.py) -> DECIDIR (aquí) -> HACER (comandos.py) -> DECIR (lenguaje.py)
                                               |                                          |
                                         RECORDAR (memoria.py)                    SER (yo.py: yo, cuerpo,
                                                                                  emociones, necesidades)

No reconoce frases, no guarda recuerdos, no siente y no toca el equipo: cada cosa es de su módulo. INICIATIVA
(iniciativa.py) es lo que MILLER propone por su cuenta, siempre pidiendo permiso. DESCANSO (descanso.py) se da cuenta de
que usted se durmió; ESTUDIO (estudio.py) repasa el día por la noche y escribe la bitácora.
"""
import inspect
import re
import threading
import time
from datetime import datetime

import configuracion
from cerebro.comandos import Comandos
from cerebro.entendimiento import Comprension, ContextoOrdenes, Corrector, como_miller_crudo
from cerebro.juegos import JuegosCerebro, pide_adivinanza
from cerebro import respuestas, variantes
from cerebro import locales as _locales
from utilidades import idioma as _idioma
from utilidades import exportar as _exportar
from cerebro.temas import HiloConversacion
from cerebro.conexion import (CON_FOCO as CON_FOCO_TEMA, Conexion, asunto_de_conversacion, lo_que_dijo_miller,
                              lo_que_dijo_usted)
from cerebro.lenguaje import Respuestas
from cerebro.memoria import Memoria, Recuerdos
from cerebro.yo import Ser
from utilidades import nombre as _nombre, seguridad

try:
    from cerebro.iniciativa import Iniciativa
except Exception as _error_iniciativa:          # MILLER sigue funcionando sin iniciativa
    Iniciativa = None
    print(f"[CEREBRO] Iniciativa no disponible: {_error_iniciativa}")

try:
    from cerebro.estudio import Estudio
    from cerebro.descanso import Descanso
except Exception as _error_descanso:            # sin vigilia nocturna ni bitácora, todo lo demás sigue igual
    Estudio = Descanso = None
    print(f"[CEREBRO] Descanso y bitácora no disponibles: {_error_descanso}")


def _vocabulario():
    """Las palabras de las reglas: con ellas se corrige lo mal oído. Solo las clases que tratan frases, no todo el archivo:
    con palabras de más, el corrector da por buena una mal oída."""
    try:
        return [inspect.getsource(clase) for clase in (Comprension, Recuerdos, Respuestas, Cerebro, Ser)]
    except (OSError, TypeError):
        return []


def _del_ser(parte):
    """cerebro.emociones es cerebro.ser.emociones: un solo dato, sin copias que se desajusten."""
    return property(lambda self: getattr(self.ser, parte), lambda self, valor: setattr(self.ser, parte, valor))


class Cerebro(JuegosCerebro, Comprension, Recuerdos, Respuestas):
    emociones, necesidades, cuerpo, yo, mente = (_del_ser(p) for p in ("emociones", "necesidades", "cuerpo", "yo", "mente"))
    iniciativa = corrector = activador = hablador = escuchador = None      # los tres últimos los conecta principal.py
    descanso = estudio = None

    @property
    def ser(self):
        """La única puerta al yo (cerebro/yo.py)."""
        if "_ser" not in self.__dict__:
            self.__dict__["_ser"] = Ser(self)
        return self.__dict__["_ser"]

    # ------------------------------------------------------------ nacer
    def __init__(self):
        Ser.recibir_importado()                            # antes de leer ningún dato
        self.nombre = _nombre.clave()
        self.activo = True
        self._limitador = seguridad.LimitadorOrdenes()
        self.ultima_entrada = self.ultima_respuesta = self.ultima_intencion = None
        self.ultimo_tema = self.ultima_accion = self.ultima_entidad = None
        # La conversación de la última vez vuelve (datos/contexto.json): sobrevive al cierre, como en Claude.
        self.__dict__["_ventana_contexto"] = self._nueva_ventana(ruta=configuracion.RUTA_DATOS / "contexto.json")
        self.ventana_contexto.cargar()
        self.maximo_contexto = getattr(configuracion, "MAXIMO_CONTEXTO", 20)
        self.cancion_pendiente = self.cola_pendiente = self.volumen_pendiente = False
        self.tema_memoria_pendiente = None
        self.volumen_antes_silencio = None
        self.rutina_matutina_activa = False
        self.memoria = Memoria(configuracion.RUTA_MEMORIA)
        self.comandos = Comandos()
        self.comandos.memoria = self.memoria          # p. ej. respuestas de internet aprendidas, usadas sin conexión
        try:
            self.memoria.iniciar_sesion()
        except Exception as error:
            print(f"[CEREBRO] Memoria de aprendizaje no disponible: {error}")
        self.corrector = Corrector(frases=_vocabulario)        # se arma la primera vez que corrija
        self.comandos.favorita_de_miller = self.ser.favorita_de_miller     # su gusto propio elige la canción (cerebro/yo.py)
        self.comandos.opinion_tras_gusto = self.ser.opinar_tras_su_gusto    # y dice lo suyo cuando usted marca un «me gusta»
        self.ser.despertar()
        self._iniciar_iniciativa()
        self._iniciar_descanso()
        try:                                     # olvido, papelera, cachés: una vez al día, en segundo plano
            from utilidades import mantenimiento
            mantenimiento.en_segundo_plano(self)
        except Exception as error:
            print(f"[CEREBRO] Mantenimiento no disponible: {error}")
        threading.Thread(target=self.interpretar, args=("hola",), daemon=True, name="MILLER-Entendimiento").start()

    def _iniciar_iniciativa(self):
        """MILLER habla por su cuenta, pidiendo siempre permiso. Si falla, todo sigue igual."""
        if Iniciativa is None or not getattr(configuracion, "INICIATIVA_ACTIVA", True):
            return
        try:
            g = lambda clave, defecto: getattr(configuracion, clave, defecto)
            self.iniciativa = Iniciativa(
                self, ruta_estado=configuracion.RUTA_DATOS / "iniciativa.json",
                intervalo_minimo=g("INICIATIVA_INTERVALO_MINIMO", 900),
                intervalo_urgente=g("INICIATIVA_INTERVALO_URGENTE", 60),
                silencio_previo=g("INICIATIVA_SILENCIO_PREVIO", 20),
                espera_autorizacion=g("INICIATIVA_ESPERA_AUTORIZACION", 15),
                max_peticiones_hora=g("INICIATIVA_MAX_PETICIONES_HORA", 4),
                frases_permiso=g("INICIATIVA_FRASES_PERMISO", None))
            self.iniciativa.iniciar()
        except Exception as error:
            print(f"[CEREBRO] No se pudo iniciar la iniciativa: {error}")
            self.iniciativa = None

    def _iniciar_descanso(self):
        """De noche se da cuenta de que usted se durmió, estudia y escribe la bitácora. Si falla, todo sigue igual."""
        if Estudio is None:
            return
        g = lambda clave, defecto: getattr(configuracion, clave, defecto)
        try:
            self.estudio = Estudio(self)
        except Exception as error:
            print(f"[CEREBRO] Bitácora no disponible: {error}")
            return
        threading.Thread(target=self.estudio.repasar, daemon=True, name="MILLER-Repaso").start()   # ¿un día nuevo?
        if not g("VIGILIA_NOCTURNA_ACTIVA", True):
            return
        try:
            self.descanso = Descanso(
                self, self.estudio, desde=g("NOCHE_DESDE", "21:00"), hasta=g("NOCHE_HASTA", "05:00"),
                sin_senales_min=g("SUENO_SIN_SENALES_MIN", 30), sin_musica_min=g("SUENO_SIN_MUSICA_MIN", 45),
                preguntas=g("SUENO_PREGUNTAS", 2), espera_respuesta_s=g("SUENO_ESPERA_RESPUESTA_S", 15),
                bajada_min=g("SUENO_BAJADA_MIN", 8), estudio_min=g("ESTUDIO_NOCTURNO_MIN", 10))
            self.descanso.iniciar()
        except Exception as error:
            print(f"[CEREBRO] Vigilia nocturna no disponible: {error}")
            self.descanso = None

    # ------------------------------------------------------------ una orden, de principio a fin
    def procesar(self, texto):
        if texto is None or isinstance(texto, str) and not texto.strip():
            return "Sin instrucción recibida."
        if not isinstance(texto, str):
            return "Instrucción no válida."
        texto = seguridad.sanear_entrada(texto)
        texto = como_miller_crudo(texto)      # «Jarvis, ...» se lee como «miller, ...»
        if not self._limitador.permitir():
            return "Demasiadas órdenes seguidas. Espere un momento, señor."
        if not texto:
            return "Sin instrucción recibida."
        if not getattr(self, "_en_compuesta", False):        # varias órdenes en una frase
            partes = self.dividir_ordenes(texto)
            if len(partes) > 1:
                self._en_compuesta = True
                try:
                    respuestas = [self.procesar(p) for p in partes[:3]]
                finally:
                    self._en_compuesta = False
                return " ".join(r.strip() for r in respuestas if r)
        self.ultima_entrada = texto
        self.ultima_entidad = None                       # la entidad se fija en cada turno
        normalizado = self.normalizar_texto(texto)
        self.agregar_contexto("usuario", texto)
        if configuracion.es_comando_salida(normalizado):
            self.ultima_intencion, self.activo = "SALIR", False
            respuesta = configuracion.MENSAJE_DESPEDIDA
            self.guardar_respuesta(respuesta)
            return respuesta
        respuesta = self._atender_adivinanza(normalizado)            # «el peine», «me rindo», «una pista», «otra vez»
        if respuesta:
            self.ser.experiencia("ADIVINANZA", texto)
            self.guardar_respuesta(respuesta)
            return respuesta
        # "otra vez", "más", "corrígelo", "y en brave"... se refieren a la orden anterior.
        normalizado = self._contexto_ordenes().resolver(normalizado) or self._hilo().resolver(normalizado) or normalizado
        # «¿cuántos años tiene?», «¿y en Medellín?», «guárdalo»: la frase se completa con lo que se venía hablando.
        self._foco_turno = None
        conectada = self._conexion().resolver(normalizado)
        if conectada:
            normalizado = self.normalizar_texto(conectada)
            self._foco_turno = self._conexion().foco
        respuesta, normalizado = self._atender_pendiente(normalizado)
        hubo_pregunta = self._hay_pregunta_de_dato()
        if respuesta is None:
            if _idioma.es_otro_idioma(texto) == "en" and _idioma.orden_en_espanol(texto):
                normalizado = self.normalizar_texto(_idioma.orden_en_espanol(texto))     # la orden, ya en español
            normalizado, intencion, aprendida, pregunta = self._decidir_intencion(normalizado)
            if intencion == "DESCONOCIDA":                           # ¿se lo dijeron en otro idioma?
                normalizado, intencion, aprendida, pregunta = self._en_otro_idioma(texto, normalizado, intencion,
                                                                                   aprendida, pregunta)
            self._aprender_de_la_frase(normalizado, intencion, aprendida)
            self.ultima_intencion = intencion
            if intencion != "DESCONOCIDA":
                self._sin_entender = 0
            self.ser.experiencia(intencion, texto)
            respuesta = pregunta
            if not respuesta and intencion == "DESCONOCIDA":       # con el resumen de lo anterior, como Claude
                respuesta = self.ser.conversar(texto, self.ventana_contexto.para_conversar())
            if not respuesta:
                respuesta = self.generar_respuesta(normalizado, intencion)
            self._contexto_ordenes().registrar(intencion, normalizado, objetivo=getattr(self.comandos, "ultimo_objetivo", None),
                                               cancion=self._cancion_en_curso())
        self._anotar_tema(normalizado)
        if self._hay_pregunta_de_dato() and (not hubo_pregunta or "¿" in str(respuesta or "")):
            self._pregunta_hasta = time.monotonic() + self._espera_respuesta()     # preguntó: le da tiempo a contestar
        self.guardar_respuesta(respuesta)
        return respuesta

    def _en_otro_idioma(self, texto, normalizado, intencion, aprendida, pregunta):
        """Una orden conocida dicha en otro idioma se cumple en español; otra frase clara en otro idioma recibe un aviso
        (utilidades/idioma.py). Si no, todo queda como estaba. Aquí no se escriben palabras extranjeras: el corrector
        aprende su vocabulario de este código."""
        traducida = _idioma.orden_en_espanol(texto)
        if traducida:
            resultado = self._decidir_intencion(self.normalizar_texto(traducida))
            if resultado[1] != "DESCONOCIDA":
                return resultado
        otro = _idioma.es_otro_idioma(texto)
        if otro:
            return normalizado, "IDIOMA_EXTRANJERO", aprendida, _idioma.aviso_otro_idioma(otro)
        return normalizado, intencion, aprendida, pregunta

    # ------------------------------------------------------------ preguntas que esperan respuesta
    _pregunta_hasta = 0.0

    @staticmethod
    def _espera_respuesta():
        return float(getattr(configuracion, "RESPUESTA_ESPERA_S", 15))

    def _hay_pregunta_de_dato(self):
        """«¿Qué canción reproduzco?», «¿Volumen objetivo?», «¿Qué tema busco en memoria?»."""
        return bool(getattr(self, "cancion_pendiente", False) or getattr(self, "cola_pendiente", False)
                    or getattr(self, "volumen_pendiente", False) or getattr(self, "tema_memoria_pendiente", None))

    def _olvidar_pregunta_de_dato(self):
        self.cancion_pendiente = self.cola_pendiente = self.volumen_pendiente = False
        self.tema_memoria_pendiente = None

    def _caducar_preguntas(self):
        """Nadie contestó a tiempo: MILLER deja de esperar (así una frase dicha mucho después no se toma por respuesta)."""
        if self._hay_pregunta_de_dato() and time.monotonic() > self._pregunta_hasta:
            self._olvidar_pregunta_de_dato()

    def esperando_respuesta(self):
        """¿Hay una pregunta de MILLER que aún puede contestar? (Cualquiera: sí/no, un dato o confirmar una limpieza.)"""
        self._caducar_preguntas()
        limpieza = getattr(getattr(self, "comandos", None), "hay_limpieza_pendiente", None)
        try:
            limpieza = bool(callable(limpieza) and limpieza())
        except Exception:
            limpieza = False
        return (self._hay_pregunta_de_dato() or self.hay_confirmacion_pendiente() or limpieza
                or self._pregunta_abierta_vigente() is not None or self.adivinanza_activa())

    _pregunta_abierta = None

    def _pregunta_abierta_vigente(self):
        p = self._pregunta_abierta
        if p is not None and time.monotonic() > p["hasta"]:
            self._pregunta_abierta = p = None
        return p

    def _contexto_ordenes(self):
        return self.__dict__.setdefault("contexto_ordenes", ContextoOrdenes())

    def _conexion(self):
        """La conexión entre mensajes (cerebro/conexion.py): completa lo que solo se entiende por lo de antes."""
        return self.__dict__.setdefault("_conexion_mensajes", Conexion(self))

    def intencion_sin_nombre(self, frase):
        """La intención que tendría la frase ya completada con el contexto («más» tras subir el volumen = SUBIR_VOLUMEN;
        «¿cuántos años tiene?» tras preguntar por alguien = PREGUNTA_INTERNET). Para decidir qué vale sin decir «Miller»."""
        normalizado = self.normalizar_texto(frase)
        completa = (self._contexto_ordenes().resolver(normalizado) or self._hilo().resolver(normalizado)
                    or self._conexion().resolver(normalizado) or normalizado)
        return self.intencion_probable(self.normalizar_texto(completa))

    def _hilo(self):
        """De qué se está hablando (cerebro/temas.py): para «háblame más de eso» y para recordar temas, no frases."""
        hilo = self.__dict__.get("hilo_conversacion")
        if hilo is None:
            hilo = self.__dict__["hilo_conversacion"] = HiloConversacion()
            ser = getattr(self, "ser", None)
            hilo.al_repetirse = getattr(ser, "tema_repetido", None)
        return hilo

    def intencion_probable(self, frase):
        """La intención que procesar() le daría, sin aprender ni gastar nada: lo que le enseñó (alias, sinónimos), las
        reglas, lo parecido a una orden ya cumplida, lo mal oído y otras formas de decirlo. Antes, en la ventana sin
        nombre solo valían las reglas: una orden que con «Miller» sí entendía (por un alias o mal oída) se ignoraba."""
        normalizado = self.normalizar_texto(frase)
        memoria = getattr(self, "memoria", None)
        try:
            alias = memoria.alias_para(normalizado) if hasattr(memoria, "alias_para") else None
            if isinstance(alias, dict) and alias.get("intencion"):
                return alias["intencion"]
            if isinstance(alias, dict) and alias.get("texto"):
                normalizado = alias["texto"]
            elif hasattr(memoria, "sinonimos_para"):
                normalizado, _ = memoria.sinonimos_para(normalizado)
        except Exception:
            pass
        intencion = self.detectar_intencion(normalizado)
        if intencion != "DESCONOCIDA":
            return intencion
        for paso in ("sinonimos_de_orden", "similar_conocida"):
            try:
                candidato = getattr(memoria, paso)(normalizado) if hasattr(memoria, paso) else None
            except Exception:
                candidato = None
            if candidato and candidato[1] and candidato[1] != "DESCONOCIDA":
                return candidato[1]
        try:
            corregida = self.corregir_patron(normalizado)
            if corregida:
                return corregida[1]
            for variante in variantes.candidatos(normalizado):
                intento = self.detectar_intencion(variante)
                if intento != "DESCONOCIDA":
                    return intento
        except Exception:
            pass
        return "DESCONOCIDA"

    def es_para_mi(self, frase):
        """En la ventana sin nombre: ¿esta frase va dirigida a MILLER? Lo es una orden que entiende, y también lo que solo
        tiene sentido por lo que se estaba hablando: «háblame más de eso», «otro» tras un chiste, o un «no» justo después
        de una broma (no le hizo gracia)."""
        try:
            normalizado = self.normalizar_texto(frase)
            if self.adivinanza_activa() and normalizado.strip():
                return True                               # la respuesta a su adivinanza no lleva «Miller»
            if self.intencion_probable(normalizado) != "DESCONOCIDA":
                return True
            if (self._contexto_ordenes().resolver(normalizado) or self._hilo().resolver(normalizado)
                    or self._conexion().resolver(normalizado)):
                return True
            humor = getattr(getattr(self, "ser", None), "humor", None)
            if humor is not None and humor.esperando_reaccion():
                return respuestas.entender(normalizado).clase is not None
        except Exception as error:
            print(f"[CEREBRO] es_para_mi: {error}")
        return False

    def _anotar_tema(self, normalizado):
        intencion, tema = self.ultima_intencion, None
        foco = getattr(self, "_foco_turno", None)      # completada con el contexto: sigue siendo de lo mismo
        try:
            if foco:
                anotado = self._hilo().anotar(foco, intencion)
                tema = anotado["tema"] if anotado else foco
            else:
                tema = self._hilo().anotar_turno(intencion, normalizado, entidad=self.ultima_entidad,
                                                 tema_memoria=self.ultimo_tema if intencion == "BUSCAR_MEMORIA" else None)
        except Exception as error:
            print(f"[TEMAS] {error}")
        entidad = self.ultima_entidad if isinstance(self.ultima_entidad, str) else None
        if intencion in ("ME_GUSTA_CANCION", "NO_ME_GUSTA_CANCION", "GUSTO_MUSICAL", "SIGUIENTE_CANCION",
                         "REPRODUCIR_MUSICA") and not entidad:
            entidad = self._cancion_en_curso()                # «esa me gusta»: la que sonaba queda en el contexto
        # La frase queda anotada con lo que se entendió: el resumen de la conversación sale de aquí.
        self.ventana_contexto.anotar_ultimo("usuario", intencion=intencion, entidad=entidad, tema=tema,
                                            foco=foco or (tema if intencion in CON_FOCO_TEMA else None),
                                            resuelto=normalizado)

    # ------------------------------------------------------------ limpiar el chat (y la conversación)
    al_limpiar_chat = None          # lo pone principal.py: fn(resumen) vacía el Chat y enseña el resumen guardado

    def limpiar_chat(self, completo=False):
        """«Limpia el chat»: la ventana se vacía y la conversación se COMPACTA (queda un resumen y los últimos turnos,
        para seguir con continuidad). completo=True («olvida la conversación»): se empieza de cero."""
        if completo:
            self.olvidar_contexto()
        else:
            self.compactar_contexto()
        if callable(self.al_limpiar_chat):
            try:
                self.al_limpiar_chat(None if completo else (self.ventana_contexto.resumen or {}).get("texto"))
            except Exception as error:
                print(f"[CEREBRO] No pude vaciar el chat: {error}")
        iniciativa = getattr(self, "iniciativa", None)
        if iniciativa is not None and callable(getattr(iniciativa, "retirar", None)):
            iniciativa.retirar("contexto:")                  # el aviso de que se llenaba ya no tiene sentido
        if completo:
            return "Chat limpio y conversación olvidada, señor. Empezamos de cero."
        if self.ventana_contexto.resumen:
            return "Chat limpio, señor. Guardé un resumen de lo hablado para seguir la conversación."
        return "Chat limpio, señor."

    def _cancion_en_curso(self):
        """El nombre de lo que suena: así «ponla otra vez» o «esa me gusta» saben a qué canción se refiere usted."""
        try:
            return self.comandos.reproductor.obtener_nombre_actual() or None
        except Exception:
            return None

    def _atender_pendiente(self, normalizado):
        """MILLER había preguntado algo. Devuelve (respuesta o None, frase): la frase cambia si se confirma una orden."""
        if self.hay_confirmacion_pendiente():                             # «¿Quiere que…?»
            respuesta, orden = self._resolver_confirmacion(normalizado)
            if respuesta:
                self.ultima_intencion = "NOVEDADES"
                return respuesta, normalizado
            normalizado = orden or normalizado
        hay_limpieza = getattr(self.comandos, "hay_limpieza_pendiente", None)
        if callable(hay_limpieza) and hay_limpieza():                     # sí / no a limpiar la biblioteca
            r = respuestas.entender(normalizado)
            # No se puede deshacer: solo con un sí claro («sí», «confirmo», «dale»), no con un «bueno» o un «ya».
            intencion = ("CONFIRMAR_LIMPIEZA" if r.clase == "si" and r.fuerte else
                         "CANCELAR_LIMPIEZA" if r.clase == "no" else None)
            if intencion:
                self.ultima_intencion, self.ultima_accion = intencion, self.INTENCIONES_BIBLIOTECA[intencion]
                return self.ejecutar_comando(intencion, normalizado), normalizado
        self._caducar_preguntas()
        if self._hay_pregunta_de_dato():                                  # «¿Qué canción reproduzco?» → «no», «sí, la de…»
            r = respuestas.entender(normalizado)
            if r.clase == "no" and not (r.resto and self.detectar_intencion(r.resto) != "DESCONOCIDA"):
                self._olvidar_pregunta_de_dato()
                self.ultima_intencion = "NOVEDADES"
                return "De acuerdo, señor.", normalizado
            if r.clase == "no":
                self._olvidar_pregunta_de_dato()
                return None, r.resto                                      # «no, mejor sube el volumen»
            if r.clase == "si" and not r.resto:
                self._pregunta_hasta = time.monotonic() + self._espera_respuesta()
                return "Dígame cuál, señor.", normalizado
            if r.clase == "si":
                normalizado = r.resto                                     # «sí, la de Queen» → «la de queen»
        humor = getattr(getattr(self, "ser", None), "humor", None)
        if humor is not None and humor.esperando_reaccion():               # justo después de un chiste, un «no» es «no tuvo gracia»
            t = re.sub(r"^miller\s+", "", normalizado)
            r = respuestas.entender(t)
            if (r.clase == "no" and not r.resto) or self._RE_RECHAZO_BROMA.fullmatch(t) or self.detectar_valoracion(t) == "REPROCHE":
                self.ultima_intencion = "RECHAZO_BROMA"                   # «qué malo» tras un chiste habla del chiste
                return self.ser.responder("RECHAZO_BROMA", t), normalizado
            if (self._RE_RISA.fullmatch(t) or (self.detectar_valoracion(t) == "ELOGIO" and len(t.split()) <= 4)
                    or re.fullmatch(r"(?:muy |que )?(?:bueno|buena|genial|excelente|divertido|divertida|gracioso|graciosa|bien)"
                                    r"(?: ese| esa| el chiste| la broma)?|me gusto|me encanto|ese me gusto|si (?:muy )?bueno", t)):
                self.ultima_intencion = "RISA"                            # «muy bueno» tras un chiste: le gustó el chiste
                return self.ser.responder("RISA", t), normalizado
        abierta = self._pregunta_abierta_vigente()
        if abierta is not None:                                           # «¿Me lo dice de otra forma?» → «no»
            self._pregunta_abierta = None
            r = respuestas.entender(normalizado)
            orden_detras = bool(r.resto) and self.detectar_intencion(r.resto) != "DESCONOCIDA"
            if r.clase == "no" and not orden_detras:
                self._sin_entender = 0
                self.ultima_intencion = "NOVEDADES"
                return ("De acuerdo, señor. Aquí estoy si me necesita." if abierta["repetir"] else "De acuerdo, señor."), normalizado
            if r.clase == "si" and not r.resto:
                self.ultima_intencion = "NOVEDADES"
                return ("Le escucho, señor." if abierta["repetir"] else "Dígame, señor."), normalizado
            if r.clase:
                return None, r.resto                                      # «no, pon música» / «sí, pon música»
        if self.volumen_pendiente:
            volumen = self.extraer_porcentaje_volumen(normalizado)
            if volumen is not None:
                self.volumen_pendiente, self.ultima_intencion = False, "ESTABLECER_VOLUMEN"
                return self.ejecutar_comando("ESTABLECER_VOLUMEN", f"volumen {volumen}"), normalizado
        if self.tema_memoria_pendiente:                                   # «¿De qué tema le cuento?» → «de Queen» / «el mar»
            tema = self.extraer_tema_memoria(normalizado) or self.tema_respondido(normalizado)
            if tema:
                self.ultima_intencion = "BUSCAR_MEMORIA"
                respuesta = self.recordar_tema(tema)
                self.tema_memoria_pendiente, self.ultimo_tema = None, tema
                return respuesta, normalizado
        if self.cancion_pendiente or self.cola_pendiente:                 # puede contestar solo con el nombre de la canción
            nombre = self.extraer_nombre_cancion(normalizado)
            if not nombre and self.es_nombre_cancion_posible(normalizado):
                nombre = self.limpiar_nombre_cancion(normalizado)
            if nombre:
                intencion = "AGREGAR_COLA_AUDIO" if self.cola_pendiente else "REPRODUCIR_CANCION"
                self.cancion_pendiente = self.cola_pendiente = False
                return self._con_cancion(intencion, nombre), normalizado
        return None, normalizado

    def _decidir_intencion(self, normalizado):
        """De lo seguro a lo dudoso: lo que le enseñó, las reglas, lo parecido a algo ya cumplido, lo mal oído y, al final,
        lo que se parece por significado. Devuelve (frase, intención, lo aprendido por el camino, pregunta)."""
        aprendida = None
        if not normalizado.startswith(("aprende ", "cuando diga", "cuando te diga")):
            alias = self.memoria.usar_alias(normalizado) if hasattr(self.memoria, "usar_alias") else None
            if alias and alias.get("texto"):
                normalizado = alias["texto"]
            elif hasattr(self.memoria, "sinonimos_para"):          # «equal isolar» -> «ecualizador»
                normalizado, _ = self.memoria.sinonimos_para(normalizado)
        intencion = self.detectar_intencion(normalizado)
        if intencion == "DESCONOCIDA" and hasattr(self.memoria, "sinonimos_de_orden"):
            candidato = self.memoria.sinonimos_de_orden(normalizado)   # sinónimo aprendido para esa orden
            if candidato and self.detectar_intencion(candidato[0]) == candidato[1]:
                normalizado, intencion = candidato[0], candidato[1]
        if intencion == "DESCONOCIDA" and hasattr(self.memoria, "similar_conocida"):
            parecida = self.memoria.similar_conocida(normalizado)
            if parecida:                                   # se parece mucho a una orden ya cumplida
                aprendida = self.memoria.aprender_alias(normalizado, parecida[0], parecida[1], "similitud")
                normalizado, intencion = parecida[0], parecida[1]
        if intencion == "DESCONOCIDA":
            corregida = self.corregir_patron(normalizado)
            if corregida:                                  # patrón: era una orden conocida mal oída
                if hasattr(self.memoria, "aprender_alias"):
                    aprendida = self.memoria.aprender_alias(normalizado, corregida[0], corregida[1], "patrón")
                normalizado, intencion = corregida
        if intencion == "DESCONOCIDA":
            for variante in variantes.candidatos(normalizado):   # «ponme», «porfa», «bajale»: otra forma de decirlo
                intento = self.detectar_intencion(variante)
                if intento != "DESCONOCIDA":
                    normalizado, intencion = variante, intento
                    break
        pregunta = None
        if intencion in ("DESCONOCIDA", "PREGUNTA_INTERNET"):
            normalizado, intencion, pregunta = self._comprender(normalizado, intencion)
        return normalizado, intencion, aprendida, pregunta

    def _aprender_de_la_frase(self, normalizado, intencion, aprendida):
        """Si no lo entendió y usted lo repitió de otra forma, une las dos."""
        if intencion == "DESCONOCIDA":
            self._ultima_desconocida = (normalizado, time.monotonic())
        else:
            previa, self._ultima_desconocida = getattr(self, "_ultima_desconocida", None), None
            if previa and time.monotonic() - previa[1] < 40 and hasattr(self.memoria, "observar_sinonimo"):
                nuevo = self.memoria.observar_sinonimo(previa[0], normalizado, intencion)
                if nuevo:
                    self._anunciar_aprendizaje({"frase": nuevo["original"], "texto": nuevo["texto"]})
            if previa and time.monotonic() - previa[1] < 40 and hasattr(self.memoria, "proponer_alias"):
                aprendida = self.memoria.proponer_alias(previa[0], normalizado, intencion)
                aprendida = aprendida and dict(aprendida, frase=previa[0])
            elif aprendida:
                aprendida = dict(aprendida, frase=self.ultima_entrada)
        if aprendida:
            self._anunciar_aprendizaje(aprendida)

    # ------------------------------------------------------------ a quién le toca
    # intención -> (método que habla de la memoria, si necesita la frase)
    DE_LA_MEMORIA = {
        "ENSENAR_ORDEN": ("ensenar_orden", True), "ENSENAR_SINONIMO": ("ensenar_sinonimo", True),
        "OLVIDAR_SINONIMO": ("olvidar_sinonimo_orden", True), "OLVIDAR_TEMA": ("olvidar_tema_orden", True),
        "RECUPERAR_OLVIDADO": ("recuperar_olvidado_orden", True), "CONEXIONES": ("describir_conexiones", True),
        "GUARDAR_MEMORIA": ("procesar_guardar_memoria", True), "BUSCAR_MEMORIA": ("procesar_buscar_memoria", True),
        "CONSULTAR_MEMORIA": ("procesar_consultar_memoria", False), "SINONIMOS_APRENDIDOS": ("sinonimos_aprendidos", False),
        "ORDENES_APRENDIDAS": ("ordenes_aprendidas", False), "PLAN_OLVIDO": ("ejecutar_plan_olvido", False),
        "OLVIDADOS": ("recuerdos_olvidados", False), "MEMORIA_CORTO": ("memoria_corto_plazo", False),
        "MEMORIA_LARGO": ("memoria_largo_plazo", False), "RUTINAS": ("rutinas_texto", False),
    }
    DE_LA_INICIATIVA = {"PAUSAR_INICIATIVA", "REANUDAR_INICIATIVA", "CONOCIMIENTO_GENERAL", "NOVEDADES"}
    DEL_DESCANSO = {"DORMIR"}
    DEL_SISTEMA = {"NOMBRES_APRENDIDOS", "OLVIDAR_NOMBRE", "SEGURIDAD", "SELLAR_CODIGO", "CAMBIAR_VOZ"}
    # intención -> cómo se llama lo que hace (las ejecuta comandos.py)
    # SUPERVISOR DE BIBLIOTECA
    INTENCIONES_BIBLIOTECA = {
        "ESTADO_BIBLIOTECA": "consultar biblioteca",
        "LISTAR_DANADOS_BIBLIOTECA": "listar canciones dañadas",
        "LISTAR_DUPLICADOS_BIBLIOTECA": "listar canciones duplicadas",
        "LISTAR_NO_COMPATIBLES_BIBLIOTECA": "listar formatos no compatibles",
        "LISTAR_CUARENTENA": "listar cuarentena",
        "ESTADO_SUPERVISOR": "consultar supervisor",
        "RESULTADO_LIMPIEZA": "consultar limpieza",
        "AYUDA_BIBLIOTECA": "ayuda de la biblioteca",
        "REVISAR_BIBLIOTECA": "revisar biblioteca",
        "LIMPIAR_BIBLIOTECA": "limpiar biblioteca",
        "CONFIRMAR_LIMPIEZA": "confirmar limpieza",
        "CANCELAR_LIMPIEZA": "cancelar limpieza",
        "RESTAURAR_CUARENTENA": "restaurar de cuarentena",
        "PAUSAR_SUPERVISOR": "pausar supervisor",
        "REANUDAR_SUPERVISOR": "reanudar supervisor",
        "LISTAR_ADULTERADOS": "listar archivos adulterados",
        "PLAN_ELIMINACION": "consultar plan de eliminación",
        "REPARAR_BIBLIOTECA": "reparar biblioteca",
        "VACIAR_CUARENTENA": "vaciar cuarentena",
        "RESCATAR_CANCIONES": "rescatar canciones",
        "ME_GUSTA_CANCION": "marcar que le gusta una canción",
        "NO_ME_GUSTA_CANCION": "marcar que no le gusta una canción",
        "QUITAR_GUSTO": "quitar el me gusta",
        "LISTAR_FAVORITAS": "decir las canciones que le gustan",
        "PONER_FAVORITAS": "poner las canciones que le gustan",
        "PONER_FAVORITA_DE_MILLER": "poner la canción favorita de MILLER",
        "FAVORITA_DE_MILLER": "decir la canción favorita de MILLER",
        "FAVORITA_DEL_USUARIO": "decir la canción favorita del usuario",
        "POR_QUE_CANCION": "explicar por qué eligió la canción",
        "LISTA_SEGURA": "armar una lista de canciones que no saltará",
        "PREDICCION_SALTO": "calcular si saltará la canción",
        "PREVISION": "prever el disco, la biblioteca y la batería",
        "MODO_LLAMADA": "entrar en modo llamada",
        "FIN_LLAMADA": "terminar el modo llamada",
        "SALTOS_MUSICA": "contar cómo salta las canciones",
        "ORDENAR_NOMBRES": "ordenar los nombres de las canciones",
        "DESHACER_NOMBRES": "deshacer los nombres de las canciones",
        "BORRAR_CANCION": "mover canción a la papelera",
        "MUSICA_DEL_DIA": "consultar música del día",
        "BUSCAR_NAVEGADOR": "buscar en el navegador",
        "BUSCAR_ARCHIVO": "buscar archivo",
        "CALCULAR": "calcular",
        **_locales.DESCRIPCIONES,
        "NOTICIAS": "consultar noticias",
        "ALARMA": "gestionar alarma",
        "LISTAR_PAPELERA": "listar papelera",
        "VACIAR_PAPELERA": "vaciar papelera",
        "PREGUNTA_INTERNET": "consultar internet",
        "AMPLIAR_CONSULTA": "ampliar consulta",
        "DESCARGAR_MUSICA": "descargar música",
        "ESTADO_DESCARGA": "consultar descarga",
        "CANCELAR_DESCARGA": "cancelar descarga",
        "BATERIA": "consultar batería",
        "ESPACIO_DISCO": "consultar espacio en disco",
        "ABRIR_ARCHIVO": "abrir archivo",
        "CERRAR_ARCHIVO": "cerrar archivo",
        "VENTANA": "controlar ventana",
        "ECUALIZADOR": "ajustar ecualizador",
        "ECUALIZADOR_AJUSTE": "ajustar ecualizador",
        "PROBAR_MODULO": "probar módulo",
        "PROBAR_TODOS_MODULOS": "probar todos los módulos",
        "RESULTADO_PRUEBAS": "consultar resultado de las pruebas",
        "LISTAR_PRUEBAS": "listar pruebas",
    }
    ACCIONES = {**INTENCIONES_BIBLIOTECA, "QUITAR_COLA_AUDIO": "quitar canción de la cola",
        "ABRIR_SITIO_WEB": "abrir sitio web",
        "ABRIR_APLICACION": "abrir aplicación",
        "CERRAR_APLICACION": "cerrar aplicación",
        "CREAR_CARPETA": "crear carpeta",
        "ABRIR_CARPETA": "abrir carpeta",
        "ESTADO_SISTEMA": "consultar sistema",
        "REPRODUCIR_MUSICA": "reproducir música",
        "PAUSAR_MUSICA": "pausar música",
        "REANUDAR_MUSICA": "reanudar música",
        "DETENER_MUSICA": "detener música",
        "SIGUIENTE_CANCION": "siguiente canción",
        "ANTERIOR_CANCION": "canción anterior",
        "ALEATORIO_MUSICA": "modo aleatorio",
        "REPETIR_AUDIO": "repetición musical",
        "ESTADO_REPRODUCTOR": "consultar reproductor",
        "LISTAR_AUDIOS": "listar canciones",
        "MOSTRAR_COLA_AUDIO": "mostrar lista de reproducción",
        "LIMPIAR_COLA_AUDIO": "limpiar lista de reproducción",
        "SUBIR_VOLUMEN": "subir volumen",
        "BAJAR_VOLUMEN": "bajar volumen",
        "ESTADO_BIBLIOTECA": "consultar biblioteca",
        "REVISAR_BIBLIOTECA": "revisar biblioteca",
    }
    def _exportar_conversacion(self):
        """Guarda la conversación completa (la archivada y la presente) en datos/exportaciones, como Markdown."""
        mensajes = self.ventana_contexto.intercambios()
        if not mensajes:
            return "No hay conversación que exportar, señor."
        ruta = _exportar.escribir(mensajes, configuracion.RUTA_DATOS / "exportaciones")
        return f"Listo, señor. Guardé la conversación en {ruta.name}, en la carpeta exportaciones de MILLER."

    def generar_respuesta(self, texto, intencion):
        """Reparte: el ser habla de sí mismo, la memoria de lo que recuerda, y comandos hace el resto."""
        if intencion not in Ser.HUMOR:
            humor = getattr(self.ser, "humor", None)
            if humor is not None:
                humor.silencio()                                  # pasó a otra cosa: el chiste ya no espera su risa
        if intencion == "ADIVINANZA" or (intencion == "CHISTE" and pide_adivinanza(texto)):
            return self.empezar_adivinanza()
        if intencion in Ser.INTENCIONES:
            return self.ser.responder(intencion, texto)
        if intencion == "TEMA_CONVERSACION":
            if self._hilo().actual() is None and self.ventana_contexto.temas():
                temas = self.ventana_contexto.temas()       # el hilo caducó, pero el resumen lo recuerda
                return f"Hablábamos de {temas[0]}, señor." + (f" Antes, de {' y '.join(temas[1:3])}." if len(temas) > 1 else "")
            return self._hilo().describir()
        if intencion == "EXPORTAR_CONVERSACION":
            return self._exportar_conversacion()
        if intencion == "ESTADO_CONTEXTO":
            return self.ventana_contexto.describir_estado()
        if intencion == "CONVERSACION_USUARIO":
            return lo_que_dijo_usted(self.ventana_contexto)
        if intencion == "CONVERSACION_MILLER":
            return lo_que_dijo_miller(self.ventana_contexto)
        if intencion == "CONVERSACION_SOBRE":
            asunto = asunto_de_conversacion(texto)
            if asunto and re.fullmatch(r"(?:el|ella|ellos|ellas|eso|esto|eso que|lo mismo)", asunto):
                asunto = self._conexion().foco_actual()[0] or asunto      # «¿qué me dijiste de ella?»
            return self.ventana_contexto.describir_busqueda(asunto) if asunto else lo_que_dijo_miller(self.ventana_contexto)
        if intencion == "RESUMEN_CONVERSACION":
            return self.ventana_contexto.describir_resumen()
        if intencion in ("LIMPIAR_CHAT", "OLVIDAR_CONVERSACION"):
            return self.limpiar_chat(completo=intencion == "OLVIDAR_CONVERSACION")
        if intencion in self.DE_LA_MEMORIA:
            metodo, con_frase = self.DE_LA_MEMORIA[intencion]
            return getattr(self, metodo)(texto) if con_frase else getattr(self, metodo)()
        if intencion in self.DE_LA_INICIATIVA:
            return self._responder_iniciativa(intencion)
        if intencion in self.DEL_DESCANSO:
            return self._responder_descanso(intencion)
        if intencion in self.DEL_SISTEMA:
            return self._responder_sistema(intencion, texto)
        if intencion in ("REPRODUCIR_CANCION", "AGREGAR_COLA_AUDIO"):
            nombre = self.extraer_nombre_cancion(texto)
            if nombre:
                return self._con_cancion(intencion, nombre)
            self.cola_pendiente = intencion == "AGREGAR_COLA_AUDIO"
            self.cancion_pendiente = not self.cola_pendiente
            return "¿Qué canción añado a la cola, señor?" if self.cola_pendiente else "¿Qué canción reproduzco, señor?"
        if intencion == "ESTABLECER_VOLUMEN":
            volumen = self.extraer_porcentaje_volumen(texto)
            if volumen is None:
                self.volumen_pendiente = True
                return "¿Volumen objetivo, señor? Indique el porcentaje."
            self.ultima_accion, self.ultima_entidad = "establecer volumen", str(volumen)
            return self.ejecutar_comando(intencion, f"volumen {volumen}")
        if intencion in ("SILENCIAR", "QUITAR_SILENCIO"):
            return self.controlar_silencio(intencion)
        if intencion in self.ACCIONES or intencion == "RUTINA_MATUTINA":
            if intencion == "DESCARGAR_MUSICA":         # la URL, con sus mayúsculas tal como se escribió
                texto = self.comandos.con_url_original(texto, getattr(self, "ultima_entrada", ""))
                self.ultima_entidad = self.comandos.extraer_cancion_descarga(texto) or None
            self.rutina_matutina_activa = intencion == "RUTINA_MATUTINA"
            self.ultima_accion = self.ACCIONES.get(intencion, "ejecutar rutina matutina")
            return self.ejecutar_comando(intencion, texto)
        return self._responder_directo(intencion, texto)

    def _responder_directo(self, intencion, texto):
        """Lo que se contesta sin ejecutar nada."""
        if intencion == "SALUDO":
            return self.ser.saludo() or self.respuesta_saludo()
        if intencion == "IDENTIDAD":
            return f"Soy {self.nombre}, su sistema de inteligencia artificial. A sus órdenes, señor."
        if intencion == "HORA":
            from utilidades.reloj import frase_hora
            return frase_hora()
        if intencion == "FECHA":
            return f"Hoy es {datetime.now().strftime('%d/%m/%Y')}."
        if intencion == "ESTADO":
            try:
                cantidad = self.memoria.cantidad_recuerdos()
            except Exception:
                cantidad = 0
            animo = self.ser.animo()
            return f"Todos los sistemas operativos. {cantidad} registros en memoria." + (f" Ánimo: {animo}." if animo else "")
        if intencion == "RESUMEN_APRENDIZAJE":
            texto_resumen = self.memoria.resumen_aprendizaje(self.INTENCIONES_BIBLIOTECA)
            musica = self._aprendizaje_musical("resumen_aprendizaje_musical", "")
            if musica:
                texto_resumen = (musica if texto_resumen.startswith("Sin datos") else f"{texto_resumen} {musica}")
            return texto_resumen
        if intencion == "CANCION_FAVORITA":
            # Primero lo que aprendió el reproductor (sus ♥ y su red); si aún no sabe, lo que más se pidió por voz.
            canciones = self._aprendizaje_musical("favoritas", []) or self.memoria.cancion_favorita()
            if not canciones:
                return "Sin datos suficientes. Siga escuchando música, señor."
            return f"Canción favorita: {canciones[0]}." + (f" Le siguen: {', '.join(canciones[1:])}." if len(canciones) > 1 else "")
        if intencion == "AYUDA":
            from utilidades import catalogo
            return catalogo.listado_completo()
        return self._no_entendi(self.generar_respuesta_desconocida(texto))

    _sin_entender = 0

    def _no_entendi(self, respuesta):
        """No entendió. La primera vez pregunta si se lo dice de otra forma; la segunda da un ejemplo; a la tercera lo
        reconoce y deja de preguntar (no da vueltas sin fin)."""
        self._sin_entender += 1
        if self._sin_entender == 2:
            return "Sigo sin entenderle, señor. Dígalo en pocas palabras, por ejemplo: «pon música» o «qué hora es»."
        if self._sin_entender >= 3:
            self._sin_entender = 0
            return "No lo consigo, señor. Lo que sé hacer está en el chat: diga «comandos»."
        return respuesta

    def _aprendizaje_musical(self, que, por_defecto):
        """Lo que aprendió la red del reproductor (audio/reproductor.py), para responder con ello."""
        rep = getattr(getattr(self, "comandos", None), "reproductor", None)
        funcion = getattr(rep, que, None)
        if not callable(funcion):
            return por_defecto
        try:
            return funcion() or por_defecto
        except Exception as error:
            print(f"[CEREBRO] Aprendizaje musical no disponible: {error}")
            return por_defecto

    def _responder_iniciativa(self, intencion):
        ini = self.iniciativa
        if ini is None:
            return "Iniciativa fuera de línea."
        if intencion == "PAUSAR_INICIATIVA":
            ini.activa = False
            ini.retirar_peticion()
            return "Entendido. No hablaré por mi cuenta hasta nueva orden."
        if intencion == "REANUDAR_INICIATIVA":
            ini.activa = True
            return "Afirmativo. Pediré permiso cuando tenga algo que informar."
        return ini.conocimiento_general() if intencion == "CONOCIMIENTO_GENERAL" else ini.entregar_novedades()

    def _responder_descanso(self, intencion):
        """«Me voy a dormir». La bitácora es interna: MILLER la usa sola para repasar."""
        if intencion == "DORMIR":
            if self.descanso is None:
                return "Que descanse, señor. La vigilia nocturna está desactivada."
            return self.descanso.a_dormir("orden")

    def _responder_sistema(self, intencion, texto):
        act = self.activador
        if intencion == "NOMBRES_APRENDIDOS":
            aprendidas = act.variantes_aprendidas() if act else []
            if not aprendidas:
                return f"Mi nombre es {self.nombre}, fijado al iniciar el programa. No aprendo formas nuevas de oírlo, señor."
            return (f"{len(aprendidas)} {'forma aprendida' if len(aprendidas) == 1 else 'formas aprendidas'}: "
                    f"{', '.join(aprendidas[:6])}.")
        if intencion == "OLVIDAR_NOMBRE":
            variante = re.sub(r"^(?:miller\s+)?olvida (?:el nombre|la forma|la variante|la variacion)\s+", "", texto).strip()
            if act and act.olvidar_variante(variante):
                return f"Afirmativo. «{variante}» olvidado."
            return f"«{variante}» no figura entre las formas aprendidas."
        if intencion == "SEGURIDAD":
            return seguridad.resumen()
        if intencion == "SELLAR_CODIGO":
            return f"Código sellado: {seguridad.sellar_codigo()} archivos. Avisaré si alguno cambia sin que usted lo diga."
        if self.hablador is None:                                  # CAMBIAR_VOZ
            return "Síntesis de voz fuera de línea."
        if re.search(r"que voz|cual es tu voz", texto):
            return f"Uso la {self.hablador.voz_actual()}."
        return self.hablador.cambiar_voz(texto)

    # ------------------------------------------------------------ hacer
    def _con_cancion(self, intencion, nombre):
        self.ultima_intencion, self.ultima_entidad = intencion, nombre
        self.ultima_accion = ("reproducir canción" if intencion == "REPRODUCIR_CANCION"
                              else "agregar canción a la lista de reproducción")
        return self.ejecutar_comando(intencion, nombre)

    def ejecutar_comando(self, intencion, texto):
        try:
            return self.comandos.ejecutar(intencion, texto) or "Acción procesada. Sin respuesta del módulo."
        except Exception as error:
            print(f"[CEREBRO] Error ejecutando {intencion}: {error}")
            return "Orden recibida, pero la ejecución falló."
        finally:
            if intencion == "RUTINA_MATUTINA":
                self.rutina_matutina_activa = False

    def controlar_silencio(self, intencion):
        reproductor = getattr(self.comandos, "reproductor", None)
        if reproductor is None:
            return "Reproductor fuera de línea."
        try:
            if intencion == "SILENCIAR":
                if self.volumen_antes_silencio is None:
                    self.volumen_antes_silencio = reproductor.obtener_volumen()
                if reproductor.establecer_volumen(0.0):
                    return "Audio silenciado."
                return "Negativo. No fue posible silenciar el audio."
            if self.volumen_antes_silencio is None:
                return "El audio no está silenciado."
            volumen = max(0, min(100, int(self.volumen_antes_silencio)))
            if reproductor.establecer_volumen(volumen / 100):
                self.volumen_antes_silencio = None
                return f"Audio restablecido. Volumen al {volumen} %."
            return "Negativo. No fue posible restaurar el volumen."
        except Exception as error:
            print(f"[CEREBRO] Error controlando silencio: {error}")
            return "Negativo. No fue posible cambiar el audio."

    # ------------------------------------------------------------ después de cada orden
    def guardar_respuesta(self, respuesta):
        """Lo que pasó va al contexto, a la memoria y al ser."""
        self.ultima_respuesta = respuesta
        self.agregar_contexto("miller", respuesta)
        ok = True
        if callable(getattr(self.memoria, "aprender", None)):
            self.memoria.aprender(self.ultima_entrada, self.ultima_intencion, respuesta, self.ultima_entidad, self._circunstancias(respuesta))
            fallo = getattr(self.memoria, "_FALLO", None)
            ok = not (fallo and fallo.match(self.memoria.normalizar_texto(respuesta)))
        self.ser.vivir(self.ultima_intencion, self.ultima_entrada, respuesta, self.ultima_entidad, ok)

    def _circunstancias(self, respuesta):
        """Qué sonaba y a qué volumen: también se aprende."""
        datos = {"fuente_internet": " Fuente: " in str(respuesta)}
        reproductor = getattr(self.comandos, "reproductor", None)
        try:
            if reproductor is not None:
                datos["cancion_actual"] = reproductor.obtener_nombre_actual()
                datos["volumen"] = reproductor.obtener_volumen()
        except Exception:
            pass
        return datos

    # ------------------------------------------------------------ lo que ve el resto del programa
    def estado_emocional(self):
        """Lo único que la ventana y la iniciativa reciben de sus emociones: cómo se siente ahora."""
        return self.ser.estado()

    def expresar(self, respuesta):
        """La respuesta como la diría MILLER. Si termina preguntando algo, la pregunta queda abierta: un «sí» o un «no»
        suyo tendrá respuesta (antes, a «¿Me lo dice de otra forma?», un «no» se quedaba sin contestar)."""
        dicho = self.ser.expresar(respuesta)
        try:
            texto = str(getattr(dicho, "voz", None) or dicho or "")
            self._pregunta_abierta = None
            # Solo si TERMINA preguntando: un chiste («¿Qué hace una abeja…? Zumba.») no es una pregunta.
            if (re.search(r"\?[\s»\"')]*$", texto) and self.ultima_intencion not in Ser.HUMOR
                    and not self.esperando_respuesta()):
                self._pregunta_abierta = {"repetir": self.ultima_intencion == "DESCONOCIDA",
                                          "hasta": time.monotonic() + self._espera_respuesta()}
        except Exception as error:
            print(f"[CEREBRO] Pregunta abierta: {error}")
        return dicho

    def debe_cerrar(self):
        return not self.activo

    def cerrar(self):
        """Primero calla la iniciativa, luego el ser piensa en el día y se duerme, y al final se cierran memoria y módulos."""
        self.activo = False
        iniciativa, self.iniciativa = self.iniciativa, None
        descanso, self.descanso = self.descanso, None
        estudio = self.estudio
        def bitacora():
            # La bitácora se escribe de noche: a su hora de la madrugada o al dormirse. De día, al cerrar, no.
            if estudio is None or descanso is None or not descanso.es_noche():
                return None
            return estudio.estudiar(0, None, nocturno=False, solo_si_hay=True)
        pasos = [("la iniciativa", getattr(iniciativa, "detener", None)), ("el descanso", getattr(descanso, "detener", None)),
                 ("la bitácora", bitacora), ("el ser", self.ser.dormir),
                 ("el aprendizaje", getattr(self.memoria, "finalizar_sesion", None)), ("los comandos", getattr(self.comandos, "cerrar", None)),
                 ("la conversación", self.ventana_contexto.cerrar)]
        for quien, accion in pasos:
            if callable(accion):
                try:
                    accion()
                except Exception as error:
                    print(f"[CEREBRO] Error cerrando {quien}: {error}")
