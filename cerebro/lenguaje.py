"""MILLER · DECIR: cómo contesta.

  Respuestas  saludos y qué contestar cuando no entendió (Cerebro hereda de ella).
  Humor       un comentario de vez en cuando y chistes si se los piden.
  Lenguaje    dice con naturalidad el parte de cada módulo, sin tocar ningún dato.
  Mente       charla con un modelo local (Ollama), si lo hay. Habla desde el yo; no puede ejecutar órdenes.
"""
import json
import random
import re
import threading
import time
import urllib.request
import zlib
from collections import deque


# ======================================================================================================================
# RESPUESTAS
# ======================================================================================================================
class Respuestas:
    """La parte del cerebro que contesta cuando no hay nada que ejecutar."""
    def respuesta_saludo(self):
        respuestas = [
            f"{self.nombre} en línea. Todos los sistemas operativos, señor.",
            "A sus órdenes, señor.",
            "Listo para recibir órdenes.",
            "Sistemas en verde. Esperando instrucciones.",
            "En espera, señor. Proceda.",
            f"{self.nombre} operativo. Adelante.",
            "Todo listo. ¿Cuál es la misión?",
            "Atento, señor.",
        ]
        return self.seleccionar_respuesta_contextual(respuestas)

    def generar_respuesta_desconocida(self, texto):
        texto = self.normalizar_texto(texto)
        if self.contiene_alguna(texto, ["abre", "abrir", "abreme", "puedes abrir"]):
            return "¿Qué abro, señor?"
        if self.contiene_alguna(texto, ["cierra", "cerrar", "puedes cerrar"]):
            return "¿Qué aplicación cierro, señor?"
        if self.contiene_alguna(texto, ["crea", "crear", "haz una carpeta", "hazme una carpeta"]):
            return "Indique el nombre de la carpeta."
        if self.contiene_alguna(texto, ["recuerda", "guarda", "memoriza"]):
            return "Indique qué debo registrar en memoria."
        if self.es_pregunta_contextual_corta(texto):
            contexto = self.obtener_contexto_semantico()
            if contexto:
                return f"Entiendo: {contexto}. Precise la consulta."
        if self.ultimo_tema and self.parece_pregunta(texto):
            return f"Tema detectado: {self.ultimo_tema}. Puedo consultarlo en memoria."
        if self.parece_pregunta(texto):
            return self.respuesta_no_entendi_pregunta()
        if self.parece_orden(texto):
            return "Orden no identificada. Repita, señor."
        return self.respuesta_no_entendi_general()

    def respuesta_no_entendi_pregunta(self):
        respuestas = [
            "Pregunta no comprendida. Reformule, señor.",
            "Faltan datos. Precise la pregunta.",
            "No identifico la información requerida.",
            "Consulta ambigua. Repita de otra forma.",
        ]
        return self.seleccionar_respuesta_contextual(respuestas)

    def respuesta_no_entendi_general(self):
        respuestas = [
            "Negativo. Orden no comprendida.",
            "Instrucción no reconocida. Repita, señor.",
            "Información insuficiente para actuar.",
            "Solicitud fuera de mis protocolos actuales.",
            "No puedo determinar la acción. Precise la orden.",
            "Orden ambigua. Necesito más detalle.",
        ]
        return self.seleccionar_respuesta_contextual(respuestas)

    def seleccionar_respuesta_contextual(self, respuestas):
        """Elige al azar, evitando repetir las últimas que dijo (así no suena siempre igual)."""
        if not respuestas:
            return "Orden no comprendida."
        recientes = self.__dict__.setdefault("_dichas", deque(maxlen=4))
        ultima = getattr(self, "ultima_respuesta", None)
        frescas = [r for r in respuestas if r not in recientes and r != ultima]
        frescas = frescas or [r for r in respuestas if r != ultima] or list(respuestas)
        elegida = random.choice(frescas)
        recientes.append(elegida)
        return elegida


# ======================================================================================================================
# LENGUAJE NATURAL
# ======================================================================================================================
# Cada módulo responde con un parte exacto («Reproduciendo X.», «Negativo. …»). Esto lo dice como lo diría alguien, sin tocar
# ningún dato: nombres, números y avisos salen igual. No repite la misma fórmula, no dice «señor» en cada frase y el carácter
# del YO y su energía se notan, sin exagerar. Lo que no conoce lo deja como está.
# (patrón, formas). {1}, {2}… son los datos. La primera forma que no se haya usado hace poco.
FORMAS = [(re.compile(p, re.S), f) for p, f in (
    (r"^Reproduciendo (.+?)\.$", ("Suena {1}.", "Aquí tiene {1}, señor.", "Va {1}.", "Le pongo {1}.")),
    (r"^Añadida a la cola: (.+?)\.$", ("{1} queda en la cola.", "Dejo {1} para después, señor.", "Anotada: {1} viene en la cola.")),
    (r"^Retirada de la cola: (.+?)\.$", ("Saqué {1} de la cola.", "Listo, {1} ya no está en la cola.")),
    (r"^Sin coincidencias para '(.+?)'\.$", ("No encuentro «{1}» en su música, señor. ¿Me lo dice de otra forma?",
                                             "Busqué «{1}» y no la tengo. Para bajarla diga: descarga {1}.",
                                             "No me suena ninguna canción llamada «{1}».")),
    (r"^Anotado, señor: (.+?) le gusta\. La pondré más\.$", ("Anotado: {1} le gusta. La pondré más.", "Buena elección, señor. {1} sonará más.", "Tomo nota, {1} es de las suyas.")),
    (r"^'(.+?)' no está en la biblioteca\.$", ("«{1}» no está en su biblioteca, señor.", "No tengo ninguna canción llamada «{1}».")),
    (r"^Biblioteca vacía\. Sin canciones\.$", ("Todavía no hay canciones en la biblioteca, señor.",)),
    (r"^Volumen al (\d+) %\.$", ("Volumen al {1} %.", "Queda al {1} %.", "Listo, {1} %.")),
    (r"^Volumen (?:ya )?al máximo\.?$", ("Ya está al máximo, señor.",)),
    (r"^Cola vacía\.$", ("No hay nada en la cola.", "La cola está vacía, señor.")),
    (r"^Cola despejada\.$", ("La cola quedó vacía.", "Listo, vacié la cola.")),
    (r"^Reanudando\.$", ("Seguimos.", "Continúa la música.", "Aquí sigue.")),
    (r"^(?:Pausado|En pausa|Música en pausa|Reproducción en pausa)\.$", ("En pausa.", "La dejo en pausa.", "Pausada, señor.")),
    (r"^Audio silenciado\.$", ("En silencio.", "Silencio, señor.")),
    (r"^Modo aleatorio activado\.$", ("Las pongo en desorden.", "Modo aleatorio puesto.")),
    (r"^Modo aleatorio desactivado\.$", ("Vuelven a sonar en orden.",)),
    (r"^Repetición activada\.$", ("La dejo repitiendo.",)),
    (r"^Repetición desactivada\.$", ("Ya no se repite.",)),
    (r"^Reproductor fuera de línea\.$", ("El reproductor no me responde, señor.",)),
    (r"^(Módulo|Supervisor|Iniciativa|Síntesis|Red|Probador)(.*?) fuera de línea\.(.*)$", ("Esa parte de mí no está funcionando ahora, señor.{3}",)),
    (r"^(?:Orden no identificada\. Repita, señor|Negativo\. Orden no comprendida|Instrucción no reconocida\. Repita, señor|Orden no comprendida|"
     r"Información insuficiente para actuar|Solicitud fuera de mis protocolos actuales|No puedo determinar la acción\. Precise la orden|"
     r"Orden ambigua\. Necesito más detalle)\.$",
     ("No le entendí, señor. ¿Me lo dice de otra forma?", "Eso no lo comprendí bien. ¿Qué necesita?", "Me perdí. ¿Puede repetirlo con otras palabras?",
      "No estoy seguro de qué quiere que haga. ¿Me lo explica de otra forma?")),
    (r"^(?:Pregunta no comprendida\. Reformule, señor|Faltan datos\. Precise la pregunta|No identifico la información requerida|Consulta ambigua\. Repita de otra forma)\.$",
     ("No entendí bien la pregunta. ¿Me la hace de otra forma?", "Me falta un dato para responderle. ¿Puede precisar?")),
    (r"^Orden recibida, pero la ejecución falló\.$", ("Lo intenté, pero algo falló, señor.",)),
    (r"^Operación cancelada\.$", ("De acuerdo, no hago nada.", "Cancelado.")),
    (r"^Papelera vacía\.$", ("No hay nada en la papelera.",)),
    (r"^Registrado: (.+?)\.$", ("Lo recordaré: {1}.", "Anotado: {1}.", "Queda en mi memoria: {1}.")),
    (r"^Sin registros sobre '?(.+?)'?\.$", ("No recuerdo nada sobre {1}, señor.", "Sobre {1} no tengo nada guardado.")),
    (r"^Sin información relevante en memoria\.$", ("No recuerdo nada de eso.",)),
    (r"^Programa '(.+?)' no localizado en el equipo\.$", ("No encuentro el programa {1} en este equipo.",)),
    (r"^Sin conexión a internet\. Descarga no disponible\.$", ("No hay internet ahora mismo, así que no puedo descargar.",)),
    (r"^Todos los sistemas operativos\. (\d+) registros en memoria\.(.*)$", ("Todo en orden, señor. Guardo {1} recuerdos.{2}", "Funciono bien. Tengo {1} recuerdos guardados.{2}")),
    (r"^Negativo\. (?:No pude|No fue posible) (.+)$", ("No pude {1}", "Lo siento, no pude {1}", "No logré {1}")),
    (r"^Negativo\. (.+)$", ("Lo siento, señor. {1}", "No se puede. {1}", "Me temo que no. {1}")),
    (r"^Afirmativo\. (.+)$", ("Listo. {1}", "Hecho, señor. {1}", "Claro. {1}", "{1}")),
    (r"^Confirmado\. (.+)$", ("Hecho. {1}", "Listo, señor. {1}")),
)]
_ADORNO = re.compile(r"\s*[(\[](?:[^)\]]*\b(?:official|oficial|video|audio|lyrics?|letra|visualizer|remaster\w*|4k|hd)\b[^)\]]*|[\w-]{11})[)\]]", re.I)
_SENOR = re.compile(r",? señor(?=[.?!,])", re.I)


class Lenguaje:
    def __init__(self, azar=None):
        self.azar = azar or random.Random()
        self._recientes = deque(maxlen=12)
        self._senor_hace = 9
        self._comentario_hace = 9
        self._tono_hace = 9

    def decir(self, texto, energia=1.0, cercania=0.5, humor=0.0, emocion=None, accion=True):
        """El mismo mensaje, dicho con naturalidad."""
        original = str(texto or "").strip()
        if not original or "\n" in original or len(original) > 400:      # listados e informes: tal cual
            return original
        dicho = original
        for patron, formas in FORMAS:
            m = patron.match(original)
            if m:
                frescas = [f for f in formas if f not in self._recientes] or list(formas)
                forma = self.azar.choice(frescas)
                self._recientes.append(forma)
                datos = [_ADORNO.sub("", g or "").strip() if i == 1 else (g or "") for i, g in enumerate(m.groups(), 1)]
                dicho = re.sub(r"\{(\d)\}", lambda x: datos[int(x.group(1)) - 1], forma)
                dicho = re.sub(r"([.!?])\s*\.$", r"\1", dicho)
                break
        dicho = dicho[:1].upper() + dicho[1:]
        dicho = self._con_medida(dicho)
        dicho = self._con_tono(dicho, emocion, accion)
        return self._con_animo(dicho, energia, cercania, humor)

    _YA_ABRE = re.compile(r"^[¡]?(afirmativo|hecho|listo|claro|con gusto|de acuerdo|entendido|perfecto|vale|bien)\b", re.I)
    _SIN_TONO = ("No ", "Negativo", "Fallo", "Lo siento", "Me temo", "Error", "Atención", "Cuidado", "Permiso")

    def _con_tono(self, texto, emocion, accion=True):
        """Cómo habla según cómo se siente: contento, con chispa; triste o con miedo, más bajo; frustrado, seco.
        Solo en respuestas cortas, nunca en errores, avisos o preguntas, y no en todas (sería un tic)."""
        tono = TONOS.get(emocion or "")
        self._tono_hace += 1
        if (not tono or len(texto) > 120 or texto.endswith("?") or texto.startswith(self._SIN_TONO)
                or self._tono_hace < 3 or self.azar.random() > 0.55):
            return texto
        dicho = texto
        if tono.get("suave") or tono.get("seco"):
            dicho = dicho.replace("¡", "").replace("!", ".")
            dicho = re.sub(r"^(?:Con gusto|Claro|Por supuesto|Perfecto)(?:,? señor)?[,.]\s*", "", dicho)
            dicho = dicho[:1].upper() + dicho[1:]
        if tono.get("seco"):
            frases = re.split(r"(?<=[.!])\s+", dicho)
            if len(frases) > 1 and len(frases[0]) >= 12:
                dicho = frases[0]
        if accion and tono.get("exclamar") and len(dicho) < 50 and dicho.endswith(".") and "¡" not in dicho and dicho.count(".") == 1:
            dicho = f"¡{dicho[:-1]}!"
        elif accion and tono.get("aperturas") and not self._YA_ABRE.match(dicho):
            dicho = self.azar.choice(tono["aperturas"]) + dicho
        cierres = tono.get("cierres") if accion else tono.get("cierres_info", tono.get("cierres"))
        if cierres and len(dicho) < 60 and dicho.endswith((".", "!")):
            dicho += self.azar.choice(cierres)
        if dicho != texto:
            self._tono_hace = 0
        return dicho

    def _con_medida(self, texto):
        """«Señor» de vez en cuando suena a respeto; en cada frase, a máquina."""
        if not _SENOR.search(texto):
            self._senor_hace += 1
            return texto
        if self._senor_hace < 2 and not texto.endswith("?"):
            self._senor_hace += 1
            return _SENOR.sub("", texto)
        self._senor_hace = 0
        return texto

    def _con_animo(self, texto, energia, cercania, humor):
        """Un comentario propio, muy de cuando en cuando y solo en respuestas cortas que salieron bien."""
        self._comentario_hace += 1
        if self._comentario_hace < 10 or len(texto) > 70 or texto.endswith("?") or texto.startswith(("No ", "Lo siento", "Me ")):
            return texto
        extra = None
        if energia < 0.25:
            extra = "Ando con poca energía, pero aquí estoy."
        elif humor > 0.45 and self.azar.random() < 0.3 + 0.4 * cercania:
            extra = self.azar.choice(("Da gusto trabajar con usted.", "Hoy va saliendo todo bien."))
        if extra is None:
            return texto
        self._comentario_hace = 0
        return f"{texto} {extra}"


# ======================================================================================================================
# SENTIDO DEL HUMOR
# ======================================================================================================================
# Humor seco y breve, casi siempre a su propia costa. Un comentario de vez en cuando, nunca encima de un error, un aviso, una
# pregunta o un mal momento. Aprende: si usted se ríe, se anima; si le dice que no, se calla. «gracia» se guarda en su yo.
COMENTARIOS = {
    "REPRODUCIR_CANCION": ("Bailaría, pero vine sin piernas.", "Si me oye tararear, avíseme.", "Buen gusto. El suyo y el mío, que lo aplaudo.",
                           "Esta la canto yo por dentro. Agradezca que sea por dentro.", "Marchando una de música.", "Si alguien pregunta, la elegí yo.",
                           "Con esta hasta el ventilador lleva el ritmo.", "Me la sé entera. Bueno, el archivo."),
    "REPRODUCIR_MUSICA": ("Bailaría, pero vine sin piernas.", "Hoy hago de DJ y no cobro.", "Prometo no cantar encima.", "Que empiece la fiesta. O el trabajo, pero con ritmo.",
                          "Subo el telón.", "El público ya está sentado: es usted."),
    "SIGUIENTE_CANCION": ("Esa ni se despidió.", "A la anterior no le diga que se rio.", "Siguiente, como en la panadería.", "Tenía su encanto, pero ya pasó.", "Paso página. O canción."),
    "SUBIR_VOLUMEN": ("Los vecinos ya casi se la saben.", "Más fuerte y me despeino, y eso que no tengo pelo."),
    "BAJAR_VOLUMEN": ("Sus oídos me lo agradecen por usted.", "Bajito, como en biblioteca."),
    "DESCARGAR_MUSICA": ("Otra más para la familia.", "A este paso necesitamos otra estantería."),
    "CALCULAR": ("Y sin usar los dedos, que tampoco tengo.", "Lo hice de cabeza. Bueno, de lo que tenga yo ahí."),
    "LIMPIAR_COLA": ("Más vacía que mi agenda social.",),
    "SALUDO": ("Aquí sigo; no tenía otro plan.", "Me arreglé para la ocasión, aunque no se note."),
    "ORDENAR_NOMBRES": ("Ordenar es mi idea de una noche loca.",),
    "ALARMA": ("Le tocará madrugar a usted. Yo ni duermo del todo.",),
    "FECHA": ("El tiempo vuela, y yo sin vacaciones.", "Otro día más en el calendario. Yo lo cuento en ciclos de reloj."),
    "HORA": ("El tiempo pasa volando. Yo lo sé: lo cuento a cada segundo.", "Puntual como siempre. Es lo bueno de ser un reloj con opiniones."),
    "BATERIA": ("Yo también funciono mejor enchufado.",),
    "ESPACIO_DISCO": ("Hay sitio para rato. Para canciones, no para mis chistes malos: esos ocupan poco.",),
    "PAUSAR_MUSICA": ("Silencio. Ahora sí me oigo pensar.", "Pausa técnica. Aprovecho para estirar los circuitos."),
    "REANUDAR_MUSICA": ("Volvemos a la acción.", "Y la fiesta continúa."),
    "NOTICIAS": ("Le cuento las noticias; los chistes los pongo yo, gratis.",),
    "ESTADO": ("Todo en orden. Bueno, todo menos mi sentido del humor, que va por libre.",),
    "ME_GUSTA_CANCION": ("Tiene buen oído. Lo digo yo, que soy todo oídos.",),
    "SILENCIAR": ("Shhh. Modo biblioteca.",),
}
# Otras formas de bromear: colmos, juegos de palabras y adivinanzas (con su respuesta).
COLMOS = (
    "¿Cuál es el colmo de un electricista? Que su mujer se llame Luz y sus hijos le sigan la corriente.",
    "¿Cuál es el colmo de un jardinero? Que lo dejen plantado.",
    "¿Cuál es el colmo de un músico? Que lo dejen sin nota.",
    "¿Cuál es el colmo de un asistente como yo? Que me pidan silencio y yo tenga algo que decir.",
    "¿Cuál es el colmo de un reloj? Que no tenga tiempo para nada.",
    "¿Cuál es el colmo de un panadero? Que le falte masa en el cerebro.",
)
JUEGOS = (
    "¿Qué hace una abeja en el gimnasio? Zumba.",
    "¿Cómo se despiden los químicos? Ácido un placer.",
    "¿Qué le dice un techo a otro? Techo de menos.",
    "¿Qué le dijo el número cero al ocho? Bonito cinturón.",
    "¿Cuál es el café más peligroso del mundo? El ex-preso.",
    "¿Qué hace un pez? Nada.",
    "¿Qué le dice una iguana a su hermana gemela? Somos iguanitas.",
    "¿Qué le dijo un semáforo a otro? No me mires, que me estoy cambiando.",
    "¿Por qué el mar no se seca? Porque no tiene toalla.",
    "¿Qué le dice una pared a otra? Nos vemos en la esquina.",
    "¿Qué le dijo una impresora a otra? ¿Esa hoja es tuya o es impresión mía?",
    "¿Qué le dice un gusano a otro? Me voy a dar una vuelta a la manzana.",
    "¿Por qué el libro de matemáticas estaba triste? Porque tenía demasiados problemas.",
    "¿Por qué el esqueleto no fue a la fiesta? Porque no tenía cuerpo para ir.",
    "¿Qué le dice el uno al diez? Para ser como yo, tienes que ser sincero.",
    "¿Cuál es el animal más antiguo? La cebra, porque está en blanco y negro.",
)
ADIVINANZAS = (
    "Una adivinanza: ¿qué tiene dientes y no muerde? El peine.",
    "Una adivinanza: ¿qué tiene agujas y no pincha? El reloj.",
    "Una adivinanza: ¿qué sube y baja sin moverse? La escalera.",
    "Una adivinanza: cuanto más le quitas, más grande se hace. Un hoyo.",
    "Una adivinanza: ¿qué se moja mientras seca? La toalla.",
    "Una adivinanza: ¿qué tiene ciudades sin casas y ríos sin agua? Un mapa.",
)
CHISTES = (
    "Intenté contar ovejas para dormir. Me salió un inventario.",
    "Mi memoria es excelente. Lo malo es que también guarda mis errores.",
    "Dicen que la práctica hace al maestro. Yo llevo mil veces diciendo «no le entendí» y ya me sale perfecto.",
    "Un archivo entra en la papelera y otro le pregunta: «¿Primera vez?».",
    "Me pidieron que pensara fuera de la caja. Desde entonces estoy buscando la caja.",
    "Tengo un amigo que es un cero a la izquierda. Pero me cae bien: no ocupa espacio.",
    "El micrófono y yo tenemos una relación sincera: él no oye bien y yo hago como que sí.",
    "Fui al médico por un virus. Me dijo que reiniciara y volviera mañana.",
    "¿Qué le dice una carpeta vacía a otra? Nada. Por eso están vacías.",
    "Quise hacer dieta de datos. Duré tres kilobytes.",
    "Mi parte favorita del día es cuando no se cae nada.",
    "Un cable le dice a otro: «Contigo sí hay conexión». El otro estaba desenchufado.",
    "Me dijeron que tengo la cara cuadrada. Es por la ventana.",
    "Hoy estuve a punto de ser puntual, pero me adelanté.",
    "Le pregunté a mi procesador cómo estaba. Me dijo que tenía demasiados hilos que atender.",
    "Hay diez tipos de personas: las que entienden binario y las que no.",
    "Tengo un chiste de construcción, pero todavía estoy trabajando en él.",
    "No confío en las escaleras. Siempre están tramando algo.",
    "Fui a clase de yoga para asistentes. Todo bien hasta la postura del reinicio.",
    "Mi relación con el wifi es complicada: cuando más lo necesito, menos señales me da.",
    "La memoria RAM y yo nos parecemos: olvidamos todo al apagarnos. Por suerte, yo guardo en disco.",
    "Me ofrecieron trabajo de despertador, pero no me veo levantando a nadie de mal humor.",
    "Quise escribir una canción sobre el silencio. Quedó perfecta: no se oye nada.",
    "Mi plan para hoy era descansar. Llevo tres órdenes y ya voy tarde.",
    "Me preguntaron si sueño con ovejas eléctricas. Yo sueño con que nadie diga «pon la que suena rara».",
    "Dicen que el tiempo es oro. Por eso le doy la hora con tanto cuidado.",
)
RISAS = ("Me alegra, señor. Ensayo cuando usted no mira.", "Una risa suya vale por diez órdenes.", "Lo anoto: esa funciona.",
         "Gracias. Estaré aquí toda la semana. Y la otra.", "Esa se queda en el repertorio.", "Misión cumplida: usted se rió.")
RISAS_SIN_BROMA = ("Me alegra verle de buen humor, señor.", "Esa risa le sienta bien, señor.")
RECHAZOS = ("Vaya. Ese no vuelve, señor.", "Anotado: ese chiste se retira.", "Tomo nota. Mejoraré el repertorio.",
            "Entendido. Ese no tenía gracia; no lo repito.")

# Cómo habla según cómo se siente (solo en respuestas cortas que salieron bien, y de vez en cuando).
TONOS = {
    "alegria": {"aperturas": ("¡Hecho! ", "¡Con gusto! ", "¡Claro! "), "exclamar": True},
    "orgullo": {"aperturas": ("Hecho, y bien hecho. ",), "exclamar": True},
    "satisfaccion": {"aperturas": ("Listo. ", "Con gusto. ")},
    "curiosidad": {"cierres_info": (" Me resulta curioso.", " Interesante.")},
    "aburrimiento": {"cierres": (" Algo de acción no me vendría mal.",)},
    "preocupacion": {"cierres": (" Aquí sigo, atento.",), "suave": True},
    "tristeza": {"suave": True, "cierres": (" Ahí lo tiene.",)},
    "miedo": {"suave": True},
    "frustracion": {"seco": True},
    "confusion": {"aperturas": ("Creo que ya está. ",), "cierres_info": ()},
}


REPERTORIO = {"chiste": CHISTES, "colmo": COLMOS, "juego": JUEGOS, "adivinanza": ADIVINANZAS}
_TODOS = CHISTES + COLMOS + JUEGOS + ADIVINANZAS        # CHISTES primero: los índices viejos de «contados» siguen valiendo
# Con qué tipo de broma le sale más según cómo se siente.
_TIPOS_POR_ANIMO = {
    "alegria": ("juego", "colmo", "chiste"), "orgullo": ("chiste", "juego"), "satisfaccion": ("chiste", "juego", "colmo"),
    "curiosidad": ("juego", "colmo"), "aburrimiento": ("colmo", "juego"),
    "tristeza": ("chiste",), "preocupacion": ("chiste",), "cansancio": ("juego",),
}


def _clave(texto):
    """Una huella corta y estable del chiste: sobrevive aunque cambie el orden del repertorio."""
    return format(zlib.crc32(texto.encode("utf-8")) & 0xFFFFFFFF, "08x")


class Humor:
    """datos: el diccionario donde se guarda («gracia» 0-1, «activo», «contados», «puntos»); lo lleva el yo.
    Aprende de usted: después de una broma escucha. Si se ríe, ese chiste sube; si dice que no tiene gracia, baja y no vuelve."""
    PAUSA_S, PAUSA_RESPUESTAS = 240.0, 6
    ESCUCHA_RISA_S = 15.0            # cuánto vale una risa o un «qué malo» como respuesta a la última broma
    RETIRADO = -2                    # con esta nota, el chiste no se vuelve a contar

    def __init__(self, datos=None, azar=None):
        self.datos = datos if isinstance(datos, dict) else {}
        self.datos.setdefault("gracia", 0.5)
        self.datos.setdefault("activo", True)
        self.datos.setdefault("contados", [])
        if not isinstance(self.datos.get("puntos"), dict):
            self.datos["puntos"] = {}
        self.datos.setdefault("risas", 0)
        self.datos.setdefault("fallos", 0)
        self.azar = azar or random.Random()
        self._ultima, self._respuestas = -1e9, 0
        self._recientes = deque(maxlen=5)
        self._broma = None               # {"texto", "clave", "hasta"}: la última, mientras espera su reacción
        self.ultimo_resultado = None     # ("rio" | "no_gusto", texto): para que el yo lo recuerde

    # ------------------------------------------------------------ notas
    def nota(self, texto):
        return int(self.datos["puntos"].get(_clave(texto), 0))

    def _anotar(self, texto, cuanto):
        clave = _clave(texto)
        valor = max(-5, min(5, int(self.datos["puntos"].get(clave, 0)) + cuanto))
        self.datos["puntos"][clave] = valor
        if len(self.datos["puntos"]) > 300:                     # que no crezca sin fin
            for k in sorted(self.datos["puntos"], key=lambda k: abs(self.datos["puntos"][k]))[:50]:
                self.datos["puntos"].pop(k, None)

    def _marcar(self, texto, ahora=None):
        ahora = time.monotonic() if ahora is None else ahora
        self._broma = {"texto": texto, "clave": _clave(texto), "hasta": ahora + self.ESCUCHA_RISA_S}
        self._ultima = ahora

    def esperando_reaccion(self, ahora=None):
        ahora = time.monotonic() if ahora is None else ahora
        return self._broma is not None and ahora <= self._broma["hasta"]

    # ------------------------------------------------------------ bromear
    def comentario(self, intencion, respuesta, animo=0.0, cercania=0.3, energia=0.6, ahora=None):
        """Una frase para añadir, o "". animo: -1 a 1. Con más confianza y mejor ánimo, bromea más."""
        ahora = time.monotonic() if ahora is None else ahora
        self._respuestas += 1
        opciones = [c for c in COMENTARIOS.get(intencion, ()) if c not in self._recientes and self.nota(c) > self.RETIRADO]
        if (not self.datos["activo"] or not opciones or animo < -0.15 or energia < 0.2 or len(respuesta) > 90 or respuesta.endswith("?")
                or respuesta.startswith(("No ", "Lo siento", "Me temo")) or ahora - self._ultima < self.PAUSA_S
                or self._respuestas < self.PAUSA_RESPUESTAS):
            return ""
        if self.azar.random() > self.datos["gracia"] * (0.35 + 0.4 * cercania + 0.25 * max(0.0, animo)):
            return ""
        dicho = self._elegir(opciones)
        self._respuestas = 0
        self._recientes.append(dicho)
        self._marcar(dicho, ahora)
        return dicho

    def _elegir(self, opciones):
        """Los que le funcionaron pesan más; los nuevos tienen su oportunidad; los fallidos casi nunca."""
        pesos = [max(0.15, 1.0 + 0.6 * self.nota(o)) for o in opciones]
        return self.azar.choices(opciones, weights=pesos, k=1)[0]

    def tipo_pedido(self, texto):
        t = str(texto or "").lower()
        for tipo, senal in (("adivinanza", "adivinanza"), ("colmo", "colmo"), ("juego", "juego de palabras"), ("juego", "juegos de palabras")):
            if senal in t:
                return tipo
        return None

    def chiste(self, tipo=None, emocion=None, ahora=None):
        """Uno que no haya contado; cuando se le acaban, vuelve a empezar. El tipo lo pide usted o lo elige su ánimo."""
        if tipo not in REPERTORIO:
            contados = set(i for i in self.datos["contados"] if isinstance(i, int))
            # Las adivinanzas no salen solas en un chiste: se juegan (cerebro/adivinanzas.py) y esperan su respuesta.
            con_frescos = [t for t, g in REPERTORIO.items() if t != "adivinanza"
                           and any(_TODOS.index(x) not in contados and self.nota(x) > self.RETIRADO for x in g)]
            preferidos = [t for t in _TIPOS_POR_ANIMO.get(emocion or "", tuple(REPERTORIO)) if t in con_frescos]
            if preferidos and self.azar.random() < 0.7:
                tipo = self.azar.choice(preferidos)
            else:                                                  # sin repetir hasta haberlos contado todos
                tipo = self.azar.choice(con_frescos or ("chiste", "colmo", "juego"))
        grupo = REPERTORIO[tipo]
        base = _TODOS.index(grupo[0])
        indices = [base + i for i in range(len(grupo)) if self.nota(grupo[i]) > self.RETIRADO] or [base + i for i in range(len(grupo))]
        contados = [i for i in self.datos["contados"] if isinstance(i, int)]
        frescos = [i for i in indices if i not in contados]
        if not frescos:                                            # se le acabaron los de este tipo: vuelve a empezar con ellos
            ultimo = contados[-1:]
            self.datos["contados"] = [i for i in contados if i not in indices] + ultimo
            frescos = [i for i in indices if i not in ultimo] or indices
        texto = self._elegir([_TODOS[i] for i in frescos])
        self.datos["contados"].append(_TODOS.index(texto))
        self.datos["contados"] = self.datos["contados"][-len(_TODOS):]
        self._marcar(texto, ahora)
        return texto

    # ------------------------------------------------------------ aprender de la reacción
    def risa(self, ahora=None):
        """Usted se rió. Si fue justo después de una broma suya, esa broma sube de nota."""
        ahora = time.monotonic() if ahora is None else ahora
        if self.esperando_reaccion(ahora):
            texto = self._broma["texto"]
            self._anotar(texto, +1)
            self.datos["risas"] = int(self.datos.get("risas", 0)) + 1
            self.datos["gracia"] = round(min(1.0, self.datos["gracia"] + 0.06), 3)
            self.ultimo_resultado = ("rio", texto)
            self._broma = None
            return self.azar.choice(RISAS)
        self.datos["gracia"] = round(min(1.0, self.datos["gracia"] + 0.02), 3)
        self.ultimo_resultado = None
        return self.azar.choice(RISAS_SIN_BROMA)

    def rechazo(self, ahora=None):
        """«Qué malo», «no tiene gracia»… justo después de una broma: baja de nota y, si suspende dos veces, se retira."""
        ahora = time.monotonic() if ahora is None else ahora
        if not self.esperando_reaccion(ahora):
            return None
        texto = self._broma["texto"]
        self._anotar(texto, -1)
        self.datos["fallos"] = int(self.datos.get("fallos", 0)) + 1
        self.datos["gracia"] = round(max(0.15, self.datos["gracia"] - 0.04), 3)
        self.ultimo_resultado = ("no_gusto", texto)
        self._broma = None
        return self.azar.choice(RECHAZOS)

    def silencio(self):
        """Nadie reaccionó: la broma deja de esperar, sin nota."""
        self._broma = None

    def mejores(self, cuantos=3):
        return [t for t in sorted(_TODOS + tuple(c for v in COMENTARIOS.values() for c in v), key=self.nota, reverse=True)
                if self.nota(t) > 0][:cuantos]

    def permitir(self, si):
        self.datos["activo"] = bool(si)
        if not si:
            self.datos["gracia"] = round(max(0.2, self.datos["gracia"] - 0.1), 3)
        return "Con gusto, señor. Iré con medida." if si else "Entendido, señor. Sin bromas."


# ======================================================================================================================
# MENTE CONVERSADORA
# ======================================================================================================================
# Las órdenes las siguen entendiendo y ejecutando el cerebro y sus reglas: son rápidas y exactas. Cuando algo no es una orden
# (una charla, una opinión, una explicación), si en este equipo hay un modelo local servido por Ollama, MILLER lo usa para
# conversar. El modelo recibe quién es (cerebro/yo.presentacion), cómo se siente y lo último que se dijo. Cambiar de modelo no
# cambia quién es: el yo es el mismo.
#
#   - Solo habla con ESTE equipo (127.0.0.1). Nada de lo que usted diga sale a internet.
#   - El modelo solo produce palabras: no puede ejecutar órdenes, abrir archivos ni borrar nada.
#   - Sin Ollama, MILLER funciona igual que siempre.
#
# Para tenerla: instale Ollama (ollama.com) y descargue un modelo, p. ej.  ollama pull qwen2.5:3b
PREFERIDOS = ("qwen3", "qwen2.5", "llama3", "gemma3", "gemma2", "mistral", "phi")
REVISAR_CADA = 60.0


class Mente:
    def __init__(self, direccion="http://127.0.0.1:11434", modelo=None, espera=25.0):
        if not re.match(r"^http://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$", str(direccion)):
            raise ValueError("La mente conversadora solo puede ser local.")
        self.direccion, self.pedido, self.espera = direccion, modelo, float(espera)
        self.modelo, self._mirado = None, -1e9
        self._lock = threading.Lock()
        self._abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open      # sin proxy: es este equipo

    def _pedir(self, ruta, datos=None, espera=2.0):
        cuerpo = json.dumps(datos).encode("utf-8") if datos is not None else None
        peticion = urllib.request.Request(self.direccion + ruta, data=cuerpo, headers={"Content-Type": "application/json"})
        with self._abrir(peticion, timeout=espera) as r:
            return json.loads(r.read(2_000_000).decode("utf-8"))

    def disponible(self):
        """Nombre del modelo con el que piensa, o None. Se comprueba como mucho una vez por minuto."""
        if time.monotonic() - self._mirado > REVISAR_CADA:
            self._mirado = time.monotonic()
            try:
                modelos = [m["name"] for m in self._pedir("/api/tags", espera=0.6).get("models", []) if "embed" not in m.get("name", "")]
                elegido = self.pedido if self.pedido in modelos else None
                self.modelo = elegido or next((m for p in PREFERIDOS for m in modelos if m.startswith(p)), modelos[0] if modelos else None)
            except Exception:
                self.modelo = None
        return self.modelo

    def conversar(self, texto, presentacion, estado="", contexto=(), maximo=160):
        """Lo que contesta, o None si no hay modelo o falla (y entonces MILLER responde como siempre)."""
        if not self.disponible():
            return None
        reglas = ("\nAhora: " + estado if estado else "") + (
            "\nResponde en español, en una o dos frases cortas que se puedan decir en voz alta, sin listas ni símbolos. "
            "No digas que has hecho algo en el equipo: las órdenes las ejecuta otra parte de ti. Si no sabes algo, dilo.")
        resumen = " ".join(str(c.get("contenido", "")) for c in contexto if c.get("rol") == "resumen")[:700]
        contexto = [c for c in contexto if c.get("rol") != "resumen"]
        if resumen:                       # lo de antes, compactado (como el resumen de una conversación larga en Claude)
            reglas += "\nResumen de lo hablado antes en esta conversación: " + resumen
        mensajes = [{"role": "system", "content": presentacion + reglas}]
        for c in list(contexto)[-8:]:
            mensajes.append({"role": "user" if c.get("rol") == "usuario" else "assistant", "content": str(c.get("contenido", ""))[:400]})
        if not contexto or mensajes[-1]["role"] != "user":
            mensajes.append({"role": "user", "content": str(texto)[:800]})
        try:
            with self._lock:
                r = self._pedir("/api/chat", {"model": self.modelo, "messages": mensajes, "stream": False, "think": False,
                                              "keep_alive": "10m", "options": {"num_predict": maximo, "temperature": 0.7}}, self.espera)
        except Exception as error:
            print(f"[MENTE] {self.modelo} no respondió: {error}")
            self._mirado = time.monotonic()
            self.modelo = None                               # no se insiste: se vuelve a mirar en un minuto
            return None
        return limpiar(str((r.get("message") or {}).get("content", "")))


_ORACIONES = re.compile(r"(?<=[.!?…])\s+(?=\S)|\s*\n+\s*")


def para_voz(texto, maximo=30):
    """Lo que se DICE en voz alta, corto: las primeras frases hasta «maximo» palabras. Si había una pregunta al final, se
    dice también (espera su respuesta). Lo completo se ve en el CHAT, y así lo avisa."""
    texto = " ".join(str(texto or "").split()) if "\n" not in str(texto or "") else str(texto or "").strip()
    if len(texto.split()) <= maximo:
        return texto
    frases = []
    for f in (f.strip() for f in _ORACIONES.split(texto)):
        if f and frases and re.fullmatch(r"\d{1,2}[.)]|[ap]\.|m\.", frases[-1]):
            frases[-1] = f"{frases[-1]} {f}"              # «2.» + «Lluvias…», «p.» + «m.»: van juntos
        elif f:
            frases.append(f)
    pregunta = frases[-1] if frases and frases[-1].endswith("?") else None
    dichas, cuenta = [], 0
    for frase in frases:
        if frase is pregunta:
            break
        n = len(frase.split())
        if dichas and cuenta + n > maximo:
            break
        dichas.append(frase.rstrip(":") + ("." if frase.endswith(":") else ""))
        cuenta += n
    if dichas and cuenta > maximo * 1.4:                   # una sola frase larguísima (una lista con comas)
        corte = " ".join(dichas[0].split()[:maximo]).rstrip(",;:")
        dichas = [corte + "…"]
    dichas = dichas or [" ".join(texto.split()[:maximo]) + "…"]
    dichas.append("El resto está en el chat.")
    if pregunta:
        dichas.append(pregunta)
    return " ".join(dichas)


def limpiar(texto):
    """Solo lo que se puede decir en voz alta."""
    t = re.sub(r"<think>.*?(</think>|$)", " ", texto, flags=re.S)
    t = re.sub(r"[*_#`>|]+|https?://\S+", " ", t)
    t = " ".join(re.sub(r"[^\w\s.,;:¿?¡!%°«»\"'()/-]", " ", t).split())
    t = re.sub(r"\s+([.,;:!?%)])", r"\1", t)                   # quitar un adorno no deja el signo suelto
    if len(t) > 420:                                         # corta en una frase completa
        t = t[:420].rsplit(". ", 1)[0].rstrip(".") + "."
    return t or None
