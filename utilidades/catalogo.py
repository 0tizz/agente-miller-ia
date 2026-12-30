"""MILLER · Catálogo de comandos.

Cada ejemplo es una frase que MILLER entiende. Todos los comandos están siempre disponibles.
La validez de los ejemplos la comprueba test/probar_catalogo.py contra la detección de intenciones.
"""

COMANDOS = (
    ("pon música", "reproduce la biblioteca"),
    ("siguiente canción", "pasa a la siguiente"),
    ("hablemos", "modo llamada: le habla sin decir «Miller» hasta «fin de la llamada» o un rato sin órdenes"),
    ("fin de la llamada", "termina el modo llamada"),
    ("sube el volumen", "cambia el volumen con fundido"),
    ("qué hora es", "hora en formato de 12 horas"),
    ("calcula 25 por 4", "operaciones sencillas"),
    ("resuelve 2x más 3 igual a 11", "resuelve problemas: ecuaciones, regla de tres, unidades, porcentajes y promedios"),
    ("cuántos metros son 3 kilómetros", "convierte unidades"),
    ("cuéntame una adivinanza", "juego de adivinanzas: espera su respuesta, da pistas y pregunta si se rinde"),
    ("qué sistema operativo tengo", "el sistema operativo del equipo"),
    ("en qué idioma te hablo", "detecta el idioma; entiende órdenes comunes en inglés"),
    ("pon una alarma para las 7", "alarmas"),
    ("estado de la batería", "batería del equipo"),
    ("quita de la cola la canción 2", "quita de la cola por número o por nombre"),
    ("limpia la cola", "vacía la cola de reproducción"),
    ("limpia el chat", "borra la conversación del chat y lo reciente de la charla"),
    ("qué sabes de ti", "lo que MILLER sabe de sí mismo"),
    ("conexiones de gatos", "qué recuerdos se relacionan con un tema"),
    ("qué has olvidado", "recuerdos archivados"),
    ("resume la memoria a largo plazo", "cuántos recuerdos guarda"),
    ("busca en internet cómo hacer pan", "consulta a internet"),
    ("abre la carpeta descargas", "carpetas del equipo"),
    ("qué hay en la papelera", "lo que está en la papelera"),
    ("novedades", "lo que MILLER tiene que contarle"),
    ("pon música y sube el volumen", "varios comandos en una frase"),
    ("estado del supervisor", "el supervisor de la biblioteca"),
    ("revisa la biblioteca", "revisión de la biblioteca"),
    ("repara la biblioteca", "reparación de la biblioteca"),
    ("ordena los nombres de las canciones", "los deja como Artista - Canción"),
    ("deshaz los nombres de las canciones", "devuelve los de antes"),
    ("rescata mis canciones", "devuelve a la biblioteca las que solo quedan en la cuarentena"),
    ("háblame de ti", "quién es MILLER, su yo"),
    ("qué necesitas", "cómo está y qué le falta"),
    ("en qué piensas", "lo que tiene en la cabeza"),
    ("me gusta esta canción", "la marca con el corazón y la pone más"),
    ("no me gusta esta canción", "la pone mucho menos"),
    ("qué canciones me gustan", "las que ha marcado"),
    ("pon las canciones que me gustan", "solo las marcadas"),
    ("pon tu canción favorita", "la que MILLER elige por su propio gusto"),
    ("cuál es tu canción favorita", "la suya, según lo que ha vivido oyendo"),
    ("cuál es mi canción favorita", "la que usted marcó o la que más ha sonado"),
    ("te gusta esta canción", "su opinión de lo que suena"),
    ("cuéntame un chiste", "su sentido del humor; «no hagas bromas» lo calla"),
    ("cómo está tu cuerpo", "su energía y sus sentidos"),
    ("qué hemos vivido", "los recuerdos propios de MILLER"),
    ("cuáles son tus límites", "lo que no hace"),
    ("explica tu trinidad", "cuerpo, mente y yo"),
    ("exporta tu yo", "guarda su esencia en un archivo para llevarla a otro MILLER"),
    ("importa tu yo", "carga una esencia guardada (pregunta antes)"),
    ("sella el código", "sellado del código"),
)


class Respuesta(str):
    """Texto para el chat que además trae lo que MILLER dice en voz alta (atributo «voz»)."""

    def __new__(cls, texto, voz=None):
        obj = super().__new__(cls, texto)
        obj.voz = voz
        return obj


VOZ_COMANDOS = "Los comandos están en el chat."


def listado_completo():
    """Todos los comandos, en una sola lista. En voz solo se dice que están en el chat."""
    lineas = ["Comandos de MILLER:"]
    lineas.extend(f"  · {frase} — {descripcion}" for frase, descripcion in COMANDOS)
    lineas.append("Diga «comandos» de nuevo para verlos; con las flechas ↑ y ↓ repite órdenes anteriores.")
    return Respuesta("\n".join(lineas), voz=VOZ_COMANDOS)


