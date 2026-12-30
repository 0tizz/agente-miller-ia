"""MILLER · INICIATIVA: hablar por cuenta propia, siempre con permiso."""
import json
import random
from utilidades.reloj import hora_12_de
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from utilidades import seguridad
from utilidades.servicio import Servicio
try:
    import configuracion
except ImportError:
    configuracion = None
from utilidades.texto import sin_extension
from utilidades.texto import limpio as _normalizar

ALTA, MEDIA, BAJA = 3, 2, 1


class Iniciativa(Servicio):
    NOMBRE, ESPERA_INICIAL = "Iniciativa", 5.0
    # Palabras de autorización / negación (la frase completa, sin "miller" ni "señor").
    _RE_AUTORIZA = re.compile(
        r"(?:si |claro |bien |ok |vale )?(?:adelante|diga|digame|dime|siga|sigue|hable|habla|hablame|"
        r"proceda|procede|continue|continua|te escucho|lo escucho|le escucho|escucho|autorizado|autorizo|"
        r"permiso concedido|concedido|tiene permiso|tienes permiso|cuentame|cuenteme|a ver|que pasa|"
        r"que sucede|que ocurre|que hay|informe|reporte|si)(?: por favor)?")
    _RE_DENIEGA = re.compile(
        r"(?:no|ahora no|ahora mismo no|despues|luego|mas tarde|en otro momento|negativo|denegado|"
        r"permiso denegado|no gracias|espera|espere|silencio|callate|calla|no es momento|"
        r"no me interrumpas|ahora no puedo)(?: por favor)?")
    _RE_RELLENO = re.compile(r"\b(miller|senor|señor|por favor|oye|bueno|pues)\b")
    FRASES_PERMISO = ("Permiso para hablar, señor.",)
    ESPERA_RESPUESTA_PREGUNTA = 90.0
    APERTURAS = ("Señor, ", "Informo, señor: ", "Novedad, señor: ", "Reporte: ")
    # Si nadie contesta a «Permiso para hablar», retira la petición. Lo NORMAL espera cada vez más para volver a pedirla
    # (15 min, 45 min, luego cada hora). Lo URGENTE (un reporte de prioridad ALTA: una descarga lista o fallida, pruebas
    # fallidas, el disco lleno) INSISTE: vuelve a pedir la palabra cada INTERVALO_URGENTE (1 min) hasta que usted
    # conteste. Lo que quería decir NUNCA se dice ni se escribe sin permiso.
    PAUSA_MAXIMA = 3600.0
    ESPERA_TRAS_NO = 1800.0
    ESPERA_TRAS_NO_URGENTE = 300.0          # tras «ahora no», lo urgente vuelve a pedir la palabra a los 5 min                 # s tras un «ahora no» (también para lo urgente: antes volvía al minuto)

    def __init__(self, cerebro, ruta_estado=None, activa=True, intervalo_minimo=900.0,
                 intervalo_urgente=60.0, silencio_previo=20.0, espera_autorizacion=15.0,
                 intervalo_observacion=120.0, max_peticiones_hora=4, frases_permiso=None):
        self.cerebro = cerebro
        self.activa = bool(activa)
        self.intervalo_minimo = float(intervalo_minimo)          # entre peticiones por asuntos normales
        self.intervalo_urgente = float(intervalo_urgente)        # entre peticiones por asuntos importantes
        self.silencio_previo = float(silencio_previo)            # s sin órdenes ni voz antes de pedir permiso
        self.espera_autorizacion = float(espera_autorizacion)    # s esperando "adelante"
        self.intervalo_observacion = float(intervalo_observacion)
        self.max_peticiones_hora = int(max_peticiones_hora)
        if frases_permiso:
            self.FRASES_PERMISO = tuple(frases_permiso)
        self.ruta_estado = Path(ruta_estado) if ruta_estado else None
        self._lock = threading.RLock()
        self._pendientes = []               # [{clave, texto, prioridad, creado}]
        self._ocupado = 0                   # órdenes en ejecución (contador anidable)
        self._esperando_desde = None        # instante en que se pidió permiso
        self._sin_respuesta = 0             # peticiones seguidas que nadie contestó
        self._caducada = False              # la última petición caducó sin respuesta (para que la cara deje de pedir)
        self._pausa_hasta = 0.0             # no pide la palabra antes de esto
        self._ultima_actividad = time.monotonic()
        self._ultima_peticion = 0.0
        self._peticiones = []               # instantes de peticiones (límite por hora)
        self._ultima_descarga_vista = None
        self._estado = self._cargar_estado()
        self._linea_base_hecha = False
        self._preparar_servicio()

    @property
    def emociones(self):
        """Estado emocional de MILLER (cerebro/emociones.py), si está disponible."""
        return getattr(self.cerebro, "emociones", None)

    def _sentir(self, tipo, detalle=""):
        emociones = self.emociones
        if emociones is not None:
            try:
                emociones.registrar_evento(tipo, detalle)
            except Exception as error:
                print(f"[INICIATIVA] Emociones: {error}")

    def _factor_emocional(self):
        emociones = self.emociones
        try:
            return float(emociones.factor_iniciativa()) if emociones is not None else 1.0
        except Exception:
            return 1.0

    def _factor_necesidades(self):
        """Si echa de menos hablar, pide la palabra antes; si está cansado, menos (nunca sin permiso)."""
        necesidades = getattr(self.cerebro, "necesidades", None)
        try:
            return float(necesidades.factor_iniciativa()) if necesidades is not None else 1.0
        except Exception:
            return 1.0

    def _cargar_estado(self):
        estado = {"dichos": {}, "cuarentena_vista": [], "pruebas_vistas": {}}
        if self.ruta_estado and self.ruta_estado.is_file():
            try:
                leido = seguridad.leer_json(self.ruta_estado, {}) or {}
                for clave, valor in estado.items():
                    if isinstance(leido.get(clave), type(valor)):
                        estado[clave] = leido[clave]
            except Exception as error:
                print(f"[INICIATIVA] Estado ilegible, se empieza de cero: {error}")
        return estado

    def _guardar_estado(self):
        if not self.ruta_estado:
            return
        try:
            with self._lock:
                dichos = sorted(self._estado["dichos"].items(), key=lambda x: x[1])[-300:]
                self._estado["dichos"] = dict(dichos)
                self._estado["cuarentena_vista"] = self._estado["cuarentena_vista"][-500:]
                datos = json.loads(json.dumps(self._estado))
            seguridad.escribir_json(self.ruta_estado, datos)
        except Exception as error:
            print(f"[INICIATIVA] No se pudo guardar el estado: {error}")

    def iniciar(self):
        return self._arrancar_servicio(self.intervalo_observacion)

    def detener(self):
        self._parar_servicio()
        self._guardar_estado()

    def _vuelta(self):
        self.observar()

    @contextmanager
    def ocupado(self):
        """Envuelve la ejecución de una orden: mientras dure, MILLER no pide permiso."""
        with self._lock:
            self._ocupado += 1
        try:
            yield
        finally:
            with self._lock:
                self._ocupado = max(0, self._ocupado - 1)
                self._ultima_actividad = time.monotonic()

    def marcar_actividad(self):
        """Se ha oído hablar a alguien (aunque no fuera a MILLER): no interrumpir."""
        with self._lock:
            self._ultima_actividad = time.monotonic()

    def tareas_en_curso(self):
        """Órdenes que siguen en marcha o esperando respuesta del usuario."""
        tareas = []
        c = self.cerebro
        comandos = getattr(c, "comandos", None)
        try:
            if comandos is not None and callable(getattr(comandos, "tareas_en_curso", None)):
                tareas.extend(comandos.tareas_en_curso())
        except Exception:
            pass
        if getattr(c, "rutina_matutina_activa", False):
            tareas.append("rutina")
        # Una pregunta de MILLER sin contestar ("¿qué canción reproduzco?") cuenta como orden
        reciente = time.monotonic() - self._ultima_actividad < self.ESPERA_RESPUESTA_PREGUNTA
        if reciente and any(getattr(c, a, None) for a in ("cancion_pendiente", "cola_pendiente",
                                                         "volumen_pendiente", "tema_memoria_pendiente")):
            tareas.append("pregunta")
        return tareas

    _RE_MALO = re.compile(r"\b(fall\w*|dañad\w*|danad\w*|elimin\w*|error\w*|cuarentena|no (?:comprendo|entiendo|logro)|"
                          r"preocup\w*|problema\w*|perdid\w*|sin conexi\w*|incidencia\w*|no qued\w*|incorrect\w*)", re.I)
    _RE_BUENO = re.compile(r"\b(complet\w*|lista|listo|aprend\w*|recomiendo|sin fallos|en verde|reparad\w*|"
                           r"exito\w*|éxito\w*|correct\w*)", re.I)

    @classmethod
    def clasificar_tono(cls, texto):
        """'malo', 'bueno' o 'neutro' según el contenido, para que el tono sea congruente."""
        if cls._RE_MALO.search(texto or ""):
            return "malo"
        return "bueno" if cls._RE_BUENO.search(texto or "") else "neutro"

    def agregar(self, clave, texto, prioridad=MEDIA, una_vez=True, tono=None, adjunto=None, vence=None, accion=None):
        """Añade algo que MILLER quiere decir. una_vez: no se repite nunca (clave guardada).
        adjunto: texto que se escribe en la TERMINAL junto con la frase, en el momento en que MILLER la dice.
        vence: instante (time.time()) en que deja de tener sentido decirlo (una rutina pasada su hora); se retira solo.
        accion: lo que MILLER ofrece hacer al decirlo ({"tipo": "rutina", "orden": …}); solo lo hace si usted dice sí."""
        texto = str(texto or "").strip()
        tono = tono or self.clasificar_tono(texto)
        if not texto:
            return False
        with self._lock:
            if una_vez and clave in self._estado["dichos"]:
                return False
            if any(p["clave"] == clave for p in self._pendientes):
                return False
            self._pendientes.append({"clave": clave, "texto": texto, "prioridad": int(prioridad),
                                     "creado": time.time(), "una_vez": una_vez, "tono": tono,
                                     "adjunto": adjunto, "vence": vence, "accion": accion})
            self._pendientes.sort(key=lambda p: (-p["prioridad"], p["creado"]))
            del self._pendientes[12:]
        return True

    def _quitar_vencidos(self):
        """Lo que ya no tiene sentido decir (una rutina cuya hora pasó) se retira sin decirlo."""
        ahora = time.time()
        with self._lock:
            self._pendientes = [p for p in self._pendientes if not p.get("vence") or p["vence"] > ahora]

    def pendientes(self):
        self._quitar_vencidos()
        with self._lock:
            return [dict(p) for p in self._pendientes]

    def nombre_aprendido(self, variante):
        """Callback del activador."""
        self._sentir("nombre_aprendido", variante)
        self.agregar(f"nombre:{variante}", f"aprendí a reconocer «{variante}» como mi nombre.", MEDIA, tono="bueno")

    def esta_esperando(self):
        with self._lock:
            if self._esperando_desde is None:
                return False
            if time.monotonic() - self._esperando_desde > self.espera_autorizacion:
                self._sin_contestar()
                return False
            return True

    def _sin_contestar(self):
        """Pidió la palabra y nadie contestó (usted no está o está ocupado). No insiste: retira la petición y espera cada
        vez más para volver a pedirla (15 min, 45 min, luego cada hora). El asunto sigue guardado: solo se dice con
        permiso, nunca por otro camino."""
        with self._lock:
            self._esperando_desde = None
            self._caducada = True
            self._sin_respuesta += 1
            if self._hay_urgente():                           # un suceso urgente: insiste, siempre pidiendo permiso
                self._pausa_hasta = time.monotonic() + self.intervalo_urgente
                return
            base = max(self.intervalo_minimo, 600.0)
            self._pausa_hasta = time.monotonic() + min(self.PAUSA_MAXIMA, base * (3 ** (self._sin_respuesta - 1)))

    def _hay_urgente(self):
        self._quitar_vencidos()
        with self._lock:
            return bool(self._pendientes) and self._pendientes[0]["prioridad"] >= ALTA

    def tomar_caducada(self):
        """True una sola vez cuando la petición de permiso expiró sin respuesta (para que la cara deje de pedir)."""
        with self._lock:
            if self._esperando_desde is not None and time.monotonic() - self._esperando_desde > self.espera_autorizacion:
                self._sin_contestar()
            caduco, self._caducada = self._caducada, False
        return caduco

    def debe_pedir_permiso(self):
        if not self.activa:
            return False
        descanso = getattr(self.cerebro, "descanso", None)
        try:
            if descanso is not None and descanso.en_reposo():       # usted duerme (o eso parece): MILLER calla
                return False
        except Exception:
            pass
        self._quitar_vencidos()
        with self._lock:
            if self._ocupado or not self._pendientes or self._esperando_desde is not None:
                return False
            ahora = time.monotonic()
            if ahora - self._ultima_actividad < self.silencio_previo or ahora < self._pausa_hasta:
                return False
            urgente = self._pendientes[0]["prioridad"] >= ALTA
            # Las emociones y la personalidad dan más o menos ganas de hablar (nunca sin permiso).
            intervalo = self.intervalo_urgente if urgente else (self.intervalo_minimo * self._factor_emocional()
                                                                 * self._factor_necesidades())
            if ahora - self._ultima_peticion < intervalo:
                return False
            self._peticiones = [t for t in self._peticiones if ahora - t < 3600]
            if not urgente and len(self._peticiones) >= self.max_peticiones_hora:
                return False
        return not self.tareas_en_curso()

    def pedir_permiso(self):
        with self._lock:
            ahora = time.monotonic()
            self._esperando_desde = ahora
            self._ultima_peticion = ahora
            self._peticiones.append(ahora)
        return random.choice(self.FRASES_PERMISO)

    def interpretar(self, texto):
        """'autoriza', 'deniega' o None (no es una respuesta al permiso)."""
        t = self._RE_RELLENO.sub(" ", _normalizar(texto))
        t = re.sub(r"\s+", " ", t).strip()
        if not t:
            return None
        if self._RE_DENIEGA.fullmatch(t):
            return "deniega"
        if self._RE_AUTORIZA.fullmatch(t):
            return "autoriza"
        # Cualquier sí o no dicho como se habla («sisas», «claro», «de una», «hágale», «mejor luego»), siempre que no
        # venga con otra cosa detrás (eso sería una orden y la orden manda).
        from cerebro.respuestas import entender
        r = entender(texto)
        if r.clase and len(r.resto.split()) <= 2:
            return "autoriza" if r.clase == "si" else "deniega"
        return None

    def retirar_peticion(self):
        """Llegó otra orden: la orden manda y el asunto queda para más tarde (usted está ahí: no cuenta como ignorado)."""
        with self._lock:
            self._esperando_desde = None
            self._sin_respuesta = 0

    def posponer(self):
        """«Ahora no»: lo normal, media hora sin pedir la palabra; lo urgente, 5 minutos."""
        with self._lock:
            self._esperando_desde = None
            self._sin_respuesta = 0
            ahora = time.monotonic()
            self._ultima_peticion = ahora
            self._pausa_hasta = ahora + (self.ESPERA_TRAS_NO_URGENTE if self._hay_urgente() else self.ESPERA_TRAS_NO)
        self._sentir("permiso_denegado")
        return random.choice(("Entendido, señor. Queda para más tarde.", "Recibido. Lo informo después.",
                              "Afirmativo. En espera."))

    def _sacar(self):
        self._quitar_vencidos()
        with self._lock:
            if not self._pendientes:
                return None
            asunto = self._pendientes.pop(0)
            if asunto.get("una_vez", True):
                self._estado["dichos"][asunto["clave"]] = datetime.now().isoformat(timespec="seconds")
        return asunto

    def _formular(self, texto, tono="neutro"):
        texto = texto.strip()
        if re.match(r"^(señor|senor)\b", texto, re.I):
            return texto[0].upper() + texto[1:]
        aperturas = {"malo": ("Atención, señor: ",), "bueno": ("Señor, ",)}.get(tono, self.APERTURAS)
        emociones = self.emociones
        if emociones is not None:
            try:
                aperturas = emociones.apertura(tono) or aperturas   # contenido + emoción, siempre congruentes
            except Exception:
                pass
        return random.choice(aperturas) + texto

    def entregar(self, maximo=1):
        """Dice el/los asunto(s) pendientes más importantes."""
        with self._lock:
            con_permiso = self._esperando_desde is not None
            self._esperando_desde = None
            self._sin_respuesta = 0
        if con_permiso:
            self._sentir("permiso_concedido")
        partes, ofrecida = [], None
        for _ in range(max(1, maximo)):
            asunto = self._sacar()
            if not asunto:
                break
            if asunto.get("adjunto"):
                self._adjunto_entregado = asunto["adjunto"]
            if asunto.get("accion") and ofrecida is None:
                ofrecida = asunto["accion"]
            partes.append(self._formular(asunto["texto"], asunto.get("tono") or self.clasificar_tono(asunto["texto"]))
                          if not partes else asunto["texto"][0].upper() + asunto["texto"][1:])
        self._guardar_estado()
        if not partes:
            return "Sin novedades, señor."
        necesidades = getattr(self.cerebro, "necesidades", None)
        if necesidades is not None:                 # contarle algo también es compañía
            try:
                necesidades.compartio(len(partes))
            except Exception:
                pass
        restantes = len(self.pendientes())
        texto = " ".join(p if p.endswith((".", "?", "!")) else p + "." for p in partes)
        if ofrecida is not None:
            self._ofrecer(ofrecida, texto)
            return texto + (f" Hay {restantes} más." if restantes else "")     # termina en la pregunta: espera su sí
        cierre = f" Hay {restantes} más." if restantes else " Fin del reporte."
        return texto + cierre

    def _ofrecer(self, accion, texto):
        """Deja la pregunta («¿Lo hago?») esperando su sí o su no. El tiempo cuenta desde que MILLER acaba de hablar."""
        pedir = getattr(self.cerebro, "pedir_confirmacion", None)
        if not callable(pedir):
            return
        espera = float(getattr(configuracion, "RESPUESTA_ESPERA_S", 15)) if configuracion else 15.0
        try:
            pedir(dict(accion), espera + .45 * len(str(texto).split()))
        except Exception as error:
            print(f"[INICIATIVA] No pude dejar la pregunta: {error}")

    def adjunto_terminal(self):
        """Texto para la terminal que acompaña a lo último que MILLER dijo. Se consume una vez."""
        with self._lock:
            texto = getattr(self, "_adjunto_entregado", None)
            self._adjunto_entregado = None
        return texto

    def entregar_novedades(self):
        """Orden directa: "Miller, novedades" / "¿tienes algo que decir?"."""
        try:
            self.observar()
        except Exception:
            pass
        return self.entregar(maximo=3)

    def observar(self):
        """Revisa todo lo que MILLER sabe y anota lo que merece la pena contar."""
        primera = not self._linea_base_hecha
        for fuente in (self._observar_supervisor, self._observar_descarga, self._observar_pruebas,
                       self._observar_aprendizaje, self._observar_emociones, self._observar_necesidades,
                       self._observar_conexiones, self._observar_disco, self._observar_rutinas,
                       self._observar_prevision, self._observar_contexto):
            try:
                fuente(primera)
            except Exception as error:
                print(f"[INICIATIVA] Fuente {fuente.__name__} falló: {error}")
        self._linea_base_hecha = True

    def _comandos(self):
        return getattr(self.cerebro, "comandos", None)

    def _observar_supervisor(self, primera):
        supervisor = getattr(self._comandos(), "supervisor", None)
        if supervisor is None:
            return
        vistas = set(self._estado["cuarentena_vista"])
        nuevas = [e for e in supervisor.listar_cuarentena()
                  if e.get("id") not in vistas and e.get("categoria") != "papelera"]
        for e in supervisor.listar_cuarentena():
            if e.get("id") not in vistas:
                self._estado["cuarentena_vista"].append(e.get("id"))
        if nuevas and not primera:
            self._sentir("cuarentena", len(nuevas))
            nombres = [sin_extension(e.get("nombre")) for e in nuevas]
            lista = ", ".join(nombres[:3]) + (f" y {len(nombres) - 3} más" if len(nombres) > 3 else "")
            self.agregar(f"cuarentena:{nuevas[-1].get('id')}",
                         f"{len(nuevas)} {'archivo dañado' if len(nuevas) == 1 else 'archivos dañados'} a cuarentena: {lista}.",
                         MEDIA, tono="malo")
        hoy = datetime.now().strftime("%Y-%m-%d")
        rotas = (supervisor.obtener_informe() or {}).get("sin_arreglo") or []
        if rotas and not primera:
            titulo = sin_extension(rotas[0])
            self.agregar(f"sin_arreglo:{rotas[0]}", f"{titulo} está dañada y no pude salvarla. Para bajarla otra vez diga: descarga {titulo}.",
                         MEDIA, tono="malo")
        automatica = getattr(getattr(supervisor, "cfg", None), "eliminacion_automatica", True)
        vencidos = supervisor.vencidos() if hasattr(supervisor, "vencidos") else []
        if vencidos and not automatica:
            self.agregar(f"vencidos:{hoy}", f"{len(vencidos)} {'archivo cumplió' if len(vencidos) == 1 else 'archivos cumplieron'} su plazo "
                         "en la papelera. No borro nada sin su permiso: ábrala y confírmelo.", BAJA, tono="neutro")
        for p in supervisor.plan_eliminacion() if automatica else ():
            dias = p.get("dias_restantes")
            if dias is not None and dias < 2:
                cuando = "hoy" if dias < 1 else "mañana"
                donde = "la papelera" if p.get("categoria") == "papelera" else "la cuarentena"
                if self.agregar(f"eliminacion:{p.get('id')}:{hoy}",
                             f"{sin_extension(p.get('nombre'))} se elimina {cuando} de {donde}. "
                             f"Para conservarla: restaura {sin_extension(p.get('nombre'))}.", MEDIA, tono="malo"):
                    self._sentir("eliminacion_cerca", p.get("nombre"))
                break

    def _observar_descarga(self, primera):
        r = getattr(self._comandos(), "_ultima_descarga", None)
        if not r or r is self._ultima_descarga_vista:
            return
        self._ultima_descarga_vista = r
        clave = f"descarga:{r.get('titulo') or r.get('mensaje')}:{int(time.time() // 60)}"
        self._sentir("descarga_ok" if r.get("exito") else "descarga_fallo", r.get("titulo", ""))
        if r.get("exito"):
            self.agregar(clave, f"descarga lista: {r.get('titulo')}.", ALTA, False, tono="bueno")
        else:
            self.agregar(clave, f"falló la descarga. {r.get('mensaje', '')}".strip(), ALTA, False, tono="malo")

    def _observar_pruebas(self, primera):
        probador = getattr(self._comandos(), "probador", None)
        if probador is None or probador.en_curso().get("activo"):
            return
        vistas = self._estado["pruebas_vistas"]
        fallidas, nuevas = [], 0
        for nombre, r in probador.resultados().items():
            fecha = r.get("fecha")
            if vistas.get(nombre) == fecha:
                continue
            vistas[nombre] = fecha
            nuevas += 0 if primera else 1
            if r.get("estado") not in ("ok", "omitida", "interactiva") and not primera:
                fallidas.append(probador.nombre_legible(nombre) if hasattr(probador, "nombre_legible") else nombre)
        if nuevas:
            self._sentir("pruebas_fallo" if fallidas else "pruebas_ok", ", ".join(fallidas))
        if fallidas:
            self.agregar(f"pruebas:{'-'.join(fallidas)}:{int(time.time() // 60)}",
                         f"{'falló la prueba' if len(fallidas) == 1 else f'fallaron {len(fallidas)} pruebas'}: "
                         f"{', '.join(fallidas[:4])}.", ALTA, False, tono="malo")

    def _observar_aprendizaje(self, primera):
        """Lo aprendido de la memoria y de los hábitos: como mucho una observación por día y tipo."""
        memoria = getattr(self.cerebro, "memoria", None)
        if memoria is None:
            return
        hoy = datetime.now().strftime("%Y-%m-%d")
        a = memoria._aprendizaje() if hasattr(memoria, "_aprendizaje") else {}
        top = lambda d: sorted(d.items(), key=lambda x: (-x[1], x[0]))[0] if d else None
        # 1. Órdenes que el usuario repite y MILLER no entiende: lo más útil de contar.
        no_entendida = top(a.get("no_entendidas", {}))
        if no_entendida and no_entendida[1] >= 3 and no_entendida[0] not in a.get("alias", {}):
            self.agregar(f"no_entendida:{no_entendida[0]}",
                         f"no entiendo «{no_entendida[0]}». Dígalo de otra forma justo después y lo aprenderé.",
                         MEDIA, tono="neutro")
        # 2. Música.
        musica = a.get("musica", {})
        favorita = top(musica.get("pedidas", {})) or top(musica.get("escuchadas", {}))
        rep = getattr(self._comandos(), "reproductor", None)
        sonando = False
        try:
            sonando = bool(rep and rep.esta_reproduciendo())
        except Exception:
            pass
        if favorita and favorita[1] >= 3 and not sonando:
            nombre = sin_extension(favorita[0])
            self.agregar(f"favorita:{hoy}", f"su canción más pedida: {nombre}.", BAJA, tono="neutro")
        clave_rec = f"recomendacion:{hoy}"
        ya_decidida = clave_rec in self._estado["dichos"] or any(p["clave"] == clave_rec for p in self.pendientes())
        if rep is not None and not sonando and not ya_decidida:      # cálculo costoso: una vez al día
            try:
                recomendadas = rep.recomendar_canciones(limite=1)
                if recomendadas:
                    r = recomendadas[0]
                    nombre = sin_extension(getattr(r, "name", None) or (r.get("nombre") if isinstance(r, dict) else r))
                    self.agregar(f"recomendacion:{hoy}", f"le recomiendo {nombre}.", BAJA, tono="bueno")
            except Exception:
                pass
        # 3. Hábitos.
        hora = top(a.get("horario", {}))
        if hora and sum(a.get("horario", {}).values()) >= 30:
            self.agregar(f"habito_hora:{hora[0]}", f"su hora de más actividad: las {hora_12_de(hora[0])}", BAJA, tono="neutro")
        volumen = (musica.get("volumen") or {}).get("promedio")
        if volumen is not None and (musica.get("volumen") or {}).get("muestras", 0) >= 5:
            self.agregar(f"volumen_preferido:{round(volumen / 10)}",
                         f"su volumen preferido: {round(volumen)} %.", BAJA, tono="neutro")
        # 3b. Las rutinas las ofrece _observar_rutinas (a su hora, con permiso y solo si dice que sí).
        # 4. Recuerdos guardados.
        try:
            recuerdos = memoria.obtener_recuerdos() or []
        except Exception:
            recuerdos = []
        if recuerdos:
            elegido = random.Random(hoy).choice(recuerdos)
            contenido = str(elegido.get("contenido", "")).strip()
            if contenido:
                self.agregar(f"recuerdo:{hoy}", f"recuerdo que {contenido}.", BAJA, tono="neutro")

    def _observar_conexiones(self, primera):
        """Cuando la red de recuerdos crece de verdad (3 conexiones nuevas o más), lo cuenta una vez al día."""
        red = getattr(self.cerebro, "_conexiones", None)
        if red is None or not callable(red):
            return
        try:
            red = red()
            if red is None:
                return
            total = red.cantidad()
        except Exception:
            return
        anterior = self._estado.get("conexiones")
        if primera or anterior is None:
            self._estado["conexiones"] = total
            return
        nuevas = total - anterior
        if nuevas >= 3:
            hoy = datetime.now().strftime("%Y-%m-%d")
            self.agregar(f"conexiones:{hoy}",
                         f"he encontrado {nuevas} conexiones nuevas entre mis recuerdos; ya son {total}.",
                         BAJA, tono="neutro")
            self._estado["conexiones"] = total

    def _observar_disco(self, primera):
        """Avisa una vez cada vez que el disco cambia de nivel (poco espacio, crítico o recuperado)."""
        try:
            from utilidades import cuota
            estado = cuota.estado_disco()
        except Exception:
            return
        nivel = estado["nivel"]
        anterior = self._estado.get("disco")
        self._estado["disco"] = nivel
        if primera or anterior is None or nivel == anterior:
            return
        hoy = datetime.now().strftime("%Y-%m-%d")
        libre = estado["libre"] / (1024 ** 3)
        if nivel == "critica":
            self.agregar(f"disco:{hoy}:critica",
                         f"el disco casi no tiene espacio, quedan {libre:.1f} gigas; no descargo nada y reduzco mi memoria.",
                         ALTA, tono="neutro")
        elif nivel == "baja":
            self.agregar(f"disco:{hoy}:baja",
                         f"queda poco espacio en el disco, {libre:.1f} gigas; reviso mi memoria con cuidado.",
                         MEDIA, tono="neutro")
        elif anterior != "normal":
            self.agregar(f"disco:{hoy}:normal",
                         f"el disco vuelve a tener espacio libre, {libre:.1f} gigas.",
                         BAJA, tono="neutro")

    # Cómo ofrece cada rutina. Lo que no está aquí: «a esta hora suele pedirme «<frase>». ¿Lo hago?».
    OFERTAS = {"NOTICIAS": "las noticias. ¿Se las doy?", "CLIMA": "el clima. ¿Se lo digo?",
               "PONER_FAVORITAS": "sus favoritas. ¿Las pongo?", "LISTA_SEGURA": "una lista de las que no salta. ¿La armo?"}
    CUANDO = {"a diario": "a esta hora", "entre semana": "entre semana, a esta hora",
              "el fin de semana": "los fines de semana, a esta hora"}

    def _texto_rutina(self, r):
        oferta = self.OFERTAS.get(r["intencion"]) or f"«{r['frase']}». ¿Lo hago?"
        return f"{self.CUANDO.get(r.get('tipo'), 'a esta hora')} suele pedirme {oferta}"

    def _observar_rutinas(self, primera):
        """Lo que usted suele pedir a esta hora: MILLER se adelanta y lo ofrece. Pide permiso para hablar y solo lo hace
        si usted dice que sí. Si usted lo hace antes por su cuenta, o pasa su hora, la oferta se retira sin decirla.
        Las noticias las deja preparadas unos minutos antes para darlas al instante."""
        memoria = getattr(self.cerebro, "memoria", None)
        if memoria is None or not callable(getattr(memoria, "patrones_rutina", None)):
            return
        ahora = datetime.now()
        try:
            rutinas = [r for r in memoria.patrones_rutina(ahora) if r["intencion"] != "RUTINA_MATUTINA"]
            preparar = memoria.rutinas_para_preparar(ahora) if hasattr(memoria, "rutinas_para_preparar") else []
        except Exception as error:
            print(f"[INICIATIVA] Rutinas: {error}")
            return
        vigentes = set()
        for r in rutinas[:2]:
            clave = f"rutina:{r['clave']}:{ahora:%Y-%m-%d}"
            vigentes.add(clave)
            self.agregar(clave, self._texto_rutina(r), MEDIA, tono="neutro", vence=r.get("vence"),
                         accion={"tipo": "rutina", "orden": r["frase"], "intencion": r["intencion"], "clave": r["clave"]})
        with self._lock:                         # lo que ya hizo usted, o cuya hora pasó, no se ofrece
            self._pendientes = [p for p in self._pendientes
                                if not str(p["clave"]).startswith("rutina:") or p["clave"] in vigentes]
        for r in preparar:
            self._preparar_rutina(r)

    def _preparar_rutina(self, r):
        """Deja listo antes lo que se pueda: las noticias se descargan en segundo plano unos minutos antes."""
        if r.get("intencion") != "NOTICIAS":
            return
        hoy = datetime.now().strftime("%Y-%m-%d")
        if self.__dict__.get("_preparada") == (r["clave"], hoy):
            return
        self._preparada = (r["clave"], hoy)
        rutina = getattr(self._comandos(), "rutina", None)
        noticias = getattr(rutina, "noticias", None)
        if noticias is None or not callable(getattr(noticias, "preparar", None)):
            return
        threading.Thread(target=noticias.preparar, daemon=True, name="MILLER-PrepararNoticias").start()

    def retirar(self, prefijo):
        """Quita, sin decirlos, los asuntos pendientes cuya clave empieza por «prefijo» (ya no tienen sentido)."""
        with self._lock:
            self._pendientes = [p for p in self._pendientes if not str(p["clave"]).startswith(prefijo)]

    def _observar_contexto(self, primera):
        """La conversación se está llenando (cerebro/ventana_contexto.py): antes de que se llene, MILLER pide permiso para
        avisar, y ofrece limpiar el chat (solo si usted dice que sí). Una vez por llenado; al limpiar se retira."""
        ventana = getattr(self.cerebro, "ventana_contexto", None)
        if ventana is None or primera:
            return
        e = ventana.estado()
        ciclo = e["compactaciones"]
        if e["nivel"] == "normal":
            return
        if e["nivel"] == "lleno":                # lleno: lo pide el Chat con su botón; el aviso «casi lleno» sobra
            self.retirar("contexto:aviso")
            return
        if self.__dict__.get("_contexto_avisado") == ciclo:
            return
        self._contexto_avisado = ciclo
        self.agregar(f"contexto:aviso:{ciclo}",
                     f"la conversación va por el {e['porcentaje']} % de su capacidad. Cuando se llene le pediré limpiar "
                     "el chat; guardaré un resumen para seguir con lo que hablamos. ¿Lo limpio ya?",
                     MEDIA, una_vez=False, tono="neutro", accion={"tipo": "limpiar_chat"})

    def _observar_prevision(self, primera):
        """Lo que se ve venir en el equipo y la biblioteca (disco que se llena, batería gastada, audios que pueden
        fallar): utilidades/prevision.py mide y calcula; aquí solo se convierte en asuntos (con permiso)."""
        prevision = getattr(self._comandos(), "prevision", None)
        if prevision is None:
            return
        try:
            prevision.muestrear()
            avisos = prevision.avisos()
        except Exception as error:
            print(f"[INICIATIVA] Previsión: {error}")
            return
        for a in avisos:
            self.agregar(a["clave"], a["texto"], {"alta": ALTA, "media": MEDIA}.get(a.get("prioridad"), BAJA),
                         tono=a.get("tono", "neutro"))

    def _observar_necesidades(self, primera):
        """Si le falta compañía, aprender o pasarlo bien y no tiene nada más que contar, lo dice (con permiso, cada tres horas)."""
        necesidades = getattr(self.cerebro, "necesidades", None)
        ahora = datetime.now()
        if necesidades is None or primera or self.pendientes() or not 8 <= ahora.hour < 22:
            return
        deseo = necesidades.deseo_de_hablar()
        if deseo:
            self.agregar(f"necesidad:{deseo[0]}:{ahora:%Y-%m-%d}-{ahora.hour // 3}", deseo[1], BAJA, tono="neutro")

    def _observar_emociones(self, primera):
        """Cuando una emoción es fuerte y tiene motivo, MILLER quiere expresarla (con permiso)."""
        emociones = self.emociones
        if emociones is None or primera:
            return
        deseo = emociones.algo_que_expresar()
        if deseo:
            clave, texto, prioridad = deseo
            self.agregar(clave, texto, prioridad)

    def conocimiento_general(self):
        """Miller, ¿qué sabes?": resumen de todo lo que conoce de sí mismo, del programa y del usuario."""
        partes = []
        c = self.cerebro
        comandos = self._comandos()
        rep = getattr(comandos, "reproductor", None)
        try:
            if rep is not None:
                partes.append(f"Biblioteca: {rep.cantidad_canciones()} canciones.")
        except Exception:
            pass
        supervisor = getattr(comandos, "supervisor", None)
        try:
            if supervisor is not None:
                entradas = supervisor.listar_cuarentena()
                papelera = sum(1 for e in entradas if e.get("categoria") == "papelera")
                if len(entradas) - papelera:
                    partes.append(f"Cuarentena: {len(entradas) - papelera}.")
                if papelera:
                    partes.append(f"Papelera: {papelera}.")
        except Exception:
            pass
        try:
            partes.append(f"Memoria: {c.memoria.cantidad_recuerdos()} recuerdos.")
        except Exception:
            pass
        activador = getattr(c, "activador", None)
        try:
            aprendidas = activador.variantes_aprendidas() if activador else []
            if aprendidas:
                partes.append(f"Reconozco mi nombre de {len(aprendidas)} formas aprendidas.")
        except Exception:
            pass
        try:
            resumen = c.memoria.resumen_aprendizaje(getattr(c, "INTENCIONES_BIBLIOTECA", None))
            if resumen and not resumen.startswith("Sin datos"):
                partes.append(resumen)
        except Exception:
            pass
        emociones = self.emociones
        if emociones is not None:
            try:
                partes.append(emociones.describir())
                partes.append(emociones.describir_personalidad())
            except Exception:
                pass
        n = len(self.pendientes())
        if n:
            partes.append(f"Tengo {n} {'asunto' if n == 1 else 'asuntos'} por informar.")
        return " ".join(partes) or "Sin datos todavía, señor."

    def estado(self):
        with self._lock:
            return {"activa": self.activa, "pendientes": len(self._pendientes), "ocupado": bool(self._ocupado),
                    "esperando": self._esperando_desde is not None}
