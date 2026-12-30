"""MILLER · Informe contextual y lo que dice al despertar.

partes_despertar(): el saludo, una frase de ánimo (una distinta cada día), la hora con la fecha y una noticia. El
despertador (principal.py) las dice al compás del timbre.
"""
import random
from datetime import datetime

from utilidades.reloj import Reloj, frase_hora
from utilidades.clima import Clima
from utilidades.noticias import Noticias
from configuracion import (LATITUD, LONGITUD, NOMBRE_UBICACION)

# Una sola frase, corta. Propias de MILLER (no son citas de nadie).
FRASES_ANIMO = (
    "Hoy es un buen día para avanzar un paso más.",
    "Lo que empiece con calma esta mañana saldrá mejor.",
    "Un día nuevo es una página en blanco: escríbala bien.",
    "La constancia de hoy es el resultado de mañana.",
    "No hace falta hacerlo todo, solo empezar.",
    "Cada mañana trae una oportunidad que ayer no existía.",
    "Paso a paso también se llega lejos.",
    "Lo difícil de hoy será lo fácil de mañana.",
    "Empiece por lo importante y el resto encontrará su sitio.",
    "Un pequeño avance diario suma mucho al final del mes.",
    "El mejor momento para empezar es ahora.",
    "Su esfuerzo de hoy construye la versión que quiere ser.",
    "Hoy no se trata de ser perfecto, sino de ser mejor que ayer.",
    "Las grandes cosas se hacen con pequeños hábitos.",
    "Respire hondo: el día es suyo.",
    "Concéntrese en lo que depende de usted y suelte lo demás.",
    "Hoy puede ser el día en que todo empiece a encajar.",
    "Termine lo que empiece y el día habrá valido la pena.",
    "Un objetivo claro convierte la mañana en impulso.",
    "Si ayer costó, hoy ya sabe un poco más.",
    "Hágalo simple, hágalo hoy.",
    "Una mente despejada resuelve en minutos lo que cansada tarda horas.",
    "Hoy es otra oportunidad para sorprenderse a sí mismo.",
    "Una buena mañana empieza con una sola decisión acertada.",
    "Lo que hace cada día pesa más que lo que hace de vez en cuando.",
    "Avance aunque sea despacio: detenerse es lo único que no suma.",
    "Hoy cuenta, y usted también.",
    "Prepare el día como una buena canción: con ritmo.",
    "Con orden y calma, cualquier lista de tareas se termina.",
    "La motivación arranca el día; el hábito lo sostiene.",
    "Hoy es buen día para aprender algo nuevo.",
    "Póngase una meta pequeña y cúmplala antes del mediodía.",
    "Confíe en lo que ya sabe y aprenda lo que le falta.",
    "Un día productivo empieza con una idea clara.",
    "La energía de la mañana es la mejor herramienta del día.",
    "Hoy tiene todo lo necesario para hacerlo bien.",
)


_ORDEN_ANIMO = list(FRASES_ANIMO)
random.Random(137).shuffle(_ORDEN_ANIMO)


def frase_animo(momento=None):
    """La frase de ánimo del día. Va por días seguidos en un orden barajado: no se repite hasta pasar por todas."""
    momento = momento or datetime.now()
    return _ORDEN_ANIMO[momento.toordinal() % len(_ORDEN_ANIMO)]


def frase_hora_y_fecha(momento=None):
    """«Son las 5:30 a. m. Hoy es miércoles 23 de diciembre.»"""
    momento = momento or datetime.now()
    hora = frase_hora(momento)
    dia = Reloj.DIAS[momento.weekday()]
    return f"{hora}{'' if hora.endswith('.') else '.'} Hoy es {dia} {momento.day} de {Reloj.MESES[momento.month - 1]}."


class RutinaMatutina:
    """Coordinador del informe contextual de MILLER."""
    def __init__(self):
        self.reloj = Reloj()
        self.clima = Clima(latitud=LATITUD, longitud=LONGITUD, ubicacion=NOMBRE_UBICACION)
        self.noticias = Noticias()
    def obtener_informacion_reloj(self):
        try:
            informacion = (self.reloj .obtener_informacion())
            return informacion
        except Exception as error:
            print("[RUTINA] Error obteniendo reloj: " f"{error}")
            return None
    def obtener_informacion_clima(self):
        try:
            informacion = (self.clima .obtener_clima())
            return informacion
        except Exception as error:
            print("[RUTINA] Error obteniendo clima: " f"{error}")
            return None
    def obtener_informacion_noticias(self, cantidad=1):
        try:
            noticias = (self.noticias .obtener_noticias(cantidad=cantidad))
        except TypeError:
            # Compatibilidad con Noticias antiguo.
            try:
                noticias = (self.noticias .obtener_noticias())
            except Exception as error:
                print("[RUTINA] Error obteniendo noticias: " f"{error}")
                return []
        except Exception as error:
            print("[RUTINA] Error obteniendo noticias: " f"{error}")
            return []
        if not noticias:
            return []
        return list(noticias[:cantidad])
    def obtener_periodo(self, informacion_reloj=None):
        """mañana tarde noche"""
        # Intentar utilizar el periodo del reloj
        if informacion_reloj:
            periodo = informacion_reloj.get("periodo")
            if periodo:
                periodo = str(periodo).strip().lower()
                if periodo in ("mañana", "tarde", "noche"):
                    return periodo
        hora = None
        if informacion_reloj:
            hora = informacion_reloj.get("hora_24") or informacion_reloj.get("hora")
        # Intentar convertir la hora
        try:
            if isinstance(hora, str):
                # Ejemplo:
                hora = hora.strip()
                if ":" in hora:
                    hora = hora.split(":")[0]
                hora = int(hora)
            else:
                hora = int(hora)
        except Exception:
            hora = None
        if hora is None:
            return "mañana"
        if 0 <= hora < 12:
            return "mañana"
        if 12 <= hora < 19:
            return "tarde"
        return "noche"
    def generar_saludo(self, informacion_reloj):
        """Genera automáticamente el saludo según el momento actual."""
        periodo = self.obtener_periodo(informacion_reloj)
        if periodo == "mañana":
            return ("Buenos días, señor.")
        if periodo == "tarde":
            return ("Buenas tardes, señor.")
        if periodo == "noche":
            return ("Buenas noches, señor.")
        return ("Saludos, señor.")
    # HORA Y FECHA (una frase)
    def generar_hora(self, informacion_reloj):
        if not informacion_reloj:
            return ""
        hora, fecha, dia = (informacion_reloj.get(c) for c in ("hora", "fecha", "dia"))
        if not hora:
            return ""
        articulo = "Es la" if str(hora).startswith("1:") else "Son las"
        return f"{articulo} {hora}, {dia}." if dia else f"{articulo} {hora}"
    # CLIMA (una frase)
    def generar_clima(self, informacion_clima):
        if not informacion_clima:
            return "Clima: sin datos."
        temperatura = informacion_clima.get("temperatura")
        descripcion = informacion_clima.get("descripcion")
        lluvia = informacion_clima.get("probabilidad_lluvia")
        partes = []
        if temperatura is not None:
            try:
                partes.append(f"{round(float(temperatura))} grados")
            except (TypeError, ValueError):
                partes.append(f"{temperatura} grados")
        if descripcion:
            partes.append(str(descripcion))
        if lluvia:
            partes.append(f"lluvia {lluvia} %")
        return "Clima: " + (", ".join(partes) if partes else "sin datos") + "."
    # NOTICIAS (solo una)
    def generar_noticias(self, noticias):
        if not noticias:
            return "Noticias: sin conexión."
        noticia = noticias[0]
        if isinstance(noticia, dict):
            titulo = noticia.get("titulo", noticia.get("title", ""))
            fuente = noticia.get("fuente", noticia.get("source", ""))
        else:
            titulo = getattr(noticia, "titulo", getattr(noticia, "title", ""))
            fuente = getattr(noticia, "fuente", getattr(noticia, "source", ""))
        if not titulo:
            return "Noticias: sin titulares."
        guardada = noticia.get("guardada") if isinstance(noticia, dict) else None
        previo = f"Sin conexión. Último titular guardado ({guardada[:10]}): " if guardada else "Titular: "
        return f"{previo}{str(titulo).rstrip('.')}." + (f" Fuente: {fuente}." if fuente else "")
    # CONSTRUIR INFORME (corto: saludo, hora, clima y una noticia)
    def construir_rutina(self):
        informacion_reloj = self.obtener_informacion_reloj()
        partes = [self.generar_saludo(informacion_reloj), self.generar_hora(informacion_reloj),
                  self.generar_clima(self.obtener_informacion_clima()),
                  self.generar_noticias(self.obtener_informacion_noticias(cantidad=1))]
        return " ".join(p.strip() for p in partes if p and p.strip())
    def ejecutar(self):
        """Punto de entrada principal."""
        return self.construir_rutina()

    # LO QUE DICE AL DESPERTAR (al compás del timbre)
    def saludo_despertar(self, momento=None):
        momento = momento or datetime.now()
        return self.generar_saludo({"hora_24": momento.hour})

    def noticia_despertar(self):
        """Una noticia, dicha para la mañana. Sin conexión, el último titular guardado o un aviso corto."""
        noticias = self.obtener_informacion_noticias(cantidad=1)
        if not noticias:
            return "No tengo conexión para las noticias, señor."
        texto = self.generar_noticias(noticias)
        return texto.replace("Titular: ", "La noticia de hoy: ", 1)

    def partes_despertar(self, momento=None, con_noticia=True):
        """{saludo, animo, hora_fecha, noticia}: lo que el despertador dice, en ese orden."""
        momento = momento or datetime.now()
        partes = {"saludo": self.saludo_despertar(momento), "animo": frase_animo(momento),
                  "hora_fecha": frase_hora_y_fecha(momento)}
        if con_noticia:
            partes["noticia"] = self.noticia_despertar()
        return partes
