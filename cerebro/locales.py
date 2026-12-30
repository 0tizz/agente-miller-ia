"""MILLER · Capacidades locales: lo que hace sin internet, con sus propios datos del equipo.

  · Sus documentos: buscar, indexar y resumir sus textos.          (utilidades/documentos.py)
  · Pendientes y lista de compras por voz.                          (utilidades/listas.py)
  · Libro de gastos en pesos.                                       (utilidades/gastos.py)
  · Cuánto ha escuchado.                                            (utilidades/escucha.py)
  · Días que faltan o que pasaron para una fecha.                   (utilidades/fechas.py)
  · Contraseñas seguras, al portapapeles y nunca en voz alta.       (utilidades/contrasenas.py)
  · Modo concentración (pomodoro con una alarma).
  · Resumen de su día, con lo que ya tiene anotado.
  · Resolver problemas: ecuaciones, regla de tres, unidades, porcentajes y promedios. (utilidades/problemas.py)
  · Qué sistema operativo es y en qué idioma le hablan.          (utilidades/plataforma.py, utilidades/idioma.py)

Aquí están la detección de esas órdenes (intencion_local) y los comandos que las hacen (LocalesComandos, la mezcla que
usa Comandos). Lo que se escribe queda solo en datos/ y en el portapapeles; nada sale del equipo.
"""
import re
from pathlib import Path

from utilidades import contrasenas, documentos, escucha, fechas, gastos, idioma, listas, plataforma, problemas, seguridad
from utilidades.numeros import palabras_a_numeros
from utilidades.periodos import NOMBRES, contar, periodo_de
from utilidades.texto import sin_tildes

# ------------------------------------------------------------ detección
# Orden importa: gana la primera que encaje. Las de escribir (gastos, listas) van antes que las de leer.
_ORDEN = [
    ("SISTEMA_OPERATIVO", r"\bsistema operativo\b|\b(que|cual) (sistema|so)\b.*\b(tengo|uso|usas|usamos|estas|corres|"
                          r"es este|hay|tiene)\b|\b(estoy|estas|estamos|corres) en (windows|linux|mac|macos|ubuntu)\b|"
                          r"\b(es|uso|tengo) (windows|linux|mac|macos) o (windows|linux|mac|macos)\b|"
                          r"\bque (version de )?(windows|linux|ubuntu|mac) (tengo|uso|es)\b"),
    ("IDIOMA", r"\b(en )?que idioma (te hablo|hablo|te escribo|escribo|es|esta|estoy hablando|le hablo)\b|"
               r"\b(detecta|reconoce|dime) (el )?idioma\b|\bque lengua es\b"),
    ("RESUMEN_DIA", r"\b(como (va|fue|anda|esta yendo|ha ido)|que tal (va|fue|anda)) mi dia\b|"
                    r"\bresumen (de |del )?(mi |este )?dia\b"),
    ("INDEXAR_DOCUMENTOS", r"\b(indexa|indexar|indexame|reindexa|reindexar|actualiza|actualizar|escanea|escanear)\b.*"
                           r"\bdocumentos\b|\bindexa(r)? (mis |los |tus )?textos\b"),
    ("RESUMIR_DOCUMENTO", r"^(resume|resumeme|resumir|haz (un )?resumen de|dame (un )?resumen de|hazme un resumen de)\s+"
                          r"(el |la |los |las |un |una )?(documento|archivo|texto|nota|escrito)\b|"
                          r"\bresumen (del|de la|de el) (documento|archivo|texto|nota|escrito)\b"),
    ("BUSCAR_DOCUMENTOS", r"\b(busca|buscar|buscame|encuentra|encontrar|encuentrame|revisa|revisar|mira|mirar)\b.*"
                          r"\b(mis|tus|sus) (documentos|textos|escritos)\b|"
                          r"\b(que|lo que) (tengo|hay|dije|escribi|escribiste|guarde)\b.*\b(en|de) (mis|tus) "
                          r"(documentos|textos|escritos)\b"),
    ("EXPORTAR_CONVERSACION", r"\bexport[ae]\w*\b.*\b(conversacion|charla|chat)\b|"
                              r"\b(guard[ae]|copi[ae]|pas[ae]|escrib[ae])\w*\b.*\b(conversacion|charla|chat)\b.*"
                              r"\b(archivo|documento|texto)\b"),
    ("LISTA_HECHO", r"\b(marca|marcar|completa|completar|termina|terminar|tacha|tachar|pon)\b.*\bhech[oa]s?\b.*"
                    r"\b(pendientes?|compras?)\b|"
                    r"\b(marca|marcar|completa|completar|termina|terminar|tacha|tachar)\b.*\b(pendientes?|compras?)\b"),
    ("LISTA_QUITAR", r"\b(quita|quitar|quitame|borra|borrar|elimina|eliminar|saca|sacar|retira|retirar)\b.*"
                     r"\b(pendientes?|compras?)\b"),
    ("LISTA_AGREGAR", r"\b(anota|anotame|agrega|agregame|anade|anademe|apunta|apuntame|pon|pone|mete|metele)\b.*"
                      r"\b(pendientes?|compras?)\b"),
    ("LISTA_VER", r"\b(que|cuales|cuantos|mis|ver|lee|leeme|dime|dame|muestrame|muestra|mira)\b.*"
                  r"\b(pendientes?|compras?)\b|\blista de (pendientes|compras)\b"),
    ("GASTO_BORRAR_ULTIMO", r"\b(borra|borrar|quita|quitar|elimina|eliminar|deshaz|deshacer|anula|anular)\b.*"
                            r"\bultim[oa] gasto\b"),
    ("GASTO_TOTAL", r"\bcuanto (he |llevo |llevas |lleva |hemos |llevamos |ha )?(gastado|gaste|gastamos)\b|"
                    r"\bmis gastos\b|\bcuanto (me )?ha costado\b"),
    ("GASTO_AGREGAR", r"^(por favor )?(hoy )?(gaste|gasto|pague|compre|anota (un |el )?gasto|registra (un |el )?gasto|"
                      r"apunta (un |el )?gasto|agrega (un )?gasto)\b"),
    ("CONTRASENA", r"\b(genera|generame|generar|crea|creame|crear|hazme|haz|saca|sacame|dame una|dame otra|dime una)\b"
                   r".*\b(contrasenas?|contrasenias?|password|clave segura|clave aleatoria|clave nueva)\b"),
    ("CONCENTRACION", r"\bpomodoro\b|\bmodo (de )?concentrac|\bmodo concentrad|\bquiero concentrarme\b|"
                      r"\bque me concentre\b"),
    ("DIAS_FECHA", r"\bcuant[oa]s? dias?\b.*\b(faltan|faltaban|quedan|quedaban|pasaron|pasan|han pasado|hace|hay|"
                   r"hasta|para|desde)\b|\bdias (para|hasta|desde) \w+"),
    ("ESCUCHA_TOTAL", r"\bcuant[oa]s? .*\b(escuch|sono|sonaron|oi)\w*|"
                      r"\bcuanta musica (he|has|ha|llevo) (escuchado|oido)\b|"
                      r"\b(artistas?|cancion) (mas|favorit[oa]s?) (escuchad|sonad)\w*|"
                      r"\bminutos escuchados\b|\bhoras escuchadas\b"),
]
_PATRONES = [(nombre, re.compile(patron)) for nombre, patron in _ORDEN]

# Lo que se muestra en la lista de órdenes de la biblioteca (INTENCIONES_BIBLIOTECA). EXPORTAR_CONVERSACION lo
# atiende el cerebro, porque necesita la conversación.
DESCRIPCIONES = {
    "BUSCAR_DOCUMENTOS": "buscar en sus documentos",
    "INDEXAR_DOCUMENTOS": "indexar sus documentos",
    "RESUMIR_DOCUMENTO": "resumir un documento",
    "LISTA_AGREGAR": "agregar a una lista",
    "LISTA_VER": "decir una lista",
    "LISTA_HECHO": "marcar un pendiente como hecho",
    "LISTA_QUITAR": "quitar de una lista",
    "CONTRASENA": "generar una contraseña segura",
    "GASTO_AGREGAR": "anotar un gasto",
    "GASTO_TOTAL": "decir cuánto ha gastado",
    "GASTO_BORRAR_ULTIMO": "quitar el último gasto",
    "ESCUCHA_TOTAL": "decir cuánto ha escuchado",
    "DIAS_FECHA": "contar los días que faltan o pasaron",
    "CONCENTRACION": "modo concentración",
    "RESUMEN_DIA": "resumen de su día",
    "RESOLVER_PROBLEMA": "resolver un problema",
    "SISTEMA_OPERATIVO": "decir qué sistema operativo es",
    "IDIOMA": "detectar el idioma",
}
# Órdenes que no se atienden sin el nombre de MILLER (principal.py): leen o escriben datos del usuario.
SIN_NOMBRE = set(DESCRIPCIONES) | {"EXPORTAR_CONVERSACION"}


def intencion_local(texto):
    """La intención de una orden local, o None. Recibe el texto ya normalizado o el que se escribió."""
    t = sin_tildes(texto)
    t = re.sub(r"^\s*(?:oye |hey |hola )?miller[\s,.!?]+", "", t)
    t = " ".join(re.sub(r"[?!.¿¡,]+", " ", t).split())
    if problemas.es_problema(t):                     # ecuaciones, regla de tres, unidades, porcentajes, promedios
        return "RESOLVER_PROBLEMA"
    for intencion, patron in _PATRONES:
        if patron.search(t):
            return intencion
    return None


# ------------------------------------------------------------ lectura de la orden
_PALABRAS_DOCUMENTOS = set("""
busca buscame buscar encuentra encontrar encuentrame revisa mira en mis tus sus los las dentro documentos documento
textos texto escritos notas sobre acerca de del que tengo hay dije escribi escribiste guarde dime lo la el por favor
cual cuales
""".split())
_VERBOS_AGREGAR = r"(?:anota|anotame|agrega|agregame|anade|anademe|añade|añademe|apunta|apuntame|pon|pone|mete|metele)"
_LISTA = r"(?:lista de (?:pendientes|compras)|pendientes|pendiente|compras|compra)\b"
_RE_AGREGAR = (
    re.compile(rf"^{_VERBOS_AGREGAR}\s+(?:(?:en|a|al|de|la|el|mi|mis)\s+)*{_LISTA}\s*:?\s*(.+)$", re.IGNORECASE),
    re.compile(rf"^{_VERBOS_AGREGAR}\s+(.+?)\s+(?:a|en|para)\s+(?:(?:la|mi|mis|el)\s+)?{_LISTA}$", re.IGNORECASE),
)


def _sin_nombre_de_miller(texto):
    return re.sub(r"^\s*(?:oye |hey |hola )?miller[\s,.!?]+", "", texto, flags=re.IGNORECASE).strip(" .?!¿¡")


def _item_a_agregar(texto):
    limpio = _sin_nombre_de_miller(texto)
    for patron in _RE_AGREGAR:
        m = patron.match(limpio)
        if m:
            return m.group(1).strip(" .,:;")
    return ""


def _consulta_documentos(texto):
    t = sin_tildes(_sin_nombre_de_miller(texto))
    return " ".join(p for p in re.findall(r"[a-z0-9]+", t) if p not in _PALABRAS_DOCUMENTOS)


def _cifras(texto):
    """El texto con los números dichos en palabras convertidos a cifras (sin tildes)."""
    return palabras_a_numeros(sin_tildes(texto), unir_y=True)


def _numero_de_lista(texto):
    m = re.search(r"\b(\d+)\b", _cifras(texto))
    return int(m.group(1)) if m else None


def _longitud(texto):
    m = re.search(r"\b(\d+)\s*(?:caracteres|digitos|letras|cifras|simbolos)\b|\bde (\d+)\b", _cifras(texto))
    if not m:
        return None
    return int(m.group(1) or m.group(2))


def _minutos(texto):
    m = re.search(r"\b(\d+)\s*(?:minutos?|min)\b|\bde (\d+)\b", _cifras(texto))
    if not m:
        return None
    return int(m.group(1) or m.group(2))


# ------------------------------------------------------------ comandos
class LocalesComandos:
    """Mezcla de Comandos: cada orden local. Los servicios se abren la primera vez que se usan."""

    def _servicio(self, atributo, fabrica):
        if getattr(self, atributo, None) is None:
            setattr(self, atributo, fabrica())
        return getattr(self, atributo)

    def _documentos(self):
        return self._servicio("_servicio_documentos", documentos.Documentos)

    def _listas(self):
        return self._servicio("_servicio_listas", listas.Listas)

    def _gastos(self):
        return self._servicio("_servicio_gastos", gastos.Gastos)

    def _memoria_musical(self):
        memoria = getattr(getattr(self, "reproductor", None), "memoria_musical", None)
        if isinstance(memoria, dict):
            return memoria
        import configuracion
        return seguridad.leer_json(configuracion.RUTA_DATOS / "memoriamusical.json", None) or {}

    # --- documentos
    def indexar_documentos(self, texto=""):
        docs = self._documentos()
        if not docs.carpetas:
            return "No encuentro carpetas de documentos en este equipo, señor."
        r = docs.indexar()
        frase = f"Listo, señor. Tengo {contar(r['total'], 'documento')} en el índice."
        if r["nuevos"] or r["actualizados"]:
            frase += f" Agregué {r['nuevos']} y actualicé {r['actualizados']}."
        if r["pendientes"]:
            frase += f" Me faltan {r['pendientes']}: diga otra vez indexa mis documentos para seguir."
        return frase

    def buscar_documentos(self, texto=""):
        docs = self._documentos()
        if not docs.indice:
            return "Aún no tengo sus documentos indexados, señor. Diga: indexa mis documentos."
        consulta = _consulta_documentos(texto)
        if not consulta:
            return "¿Qué busco en sus documentos, señor?"
        hallados = docs.buscar(consulta, n=3)
        if not hallados:
            return f"No encontré nada sobre {consulta} en sus documentos, señor."
        nombre, _ruta, frase = hallados[0]
        cita = f" Dice: {frase}" if frase else ""
        resto = f" También: {', '.join(h[0] for h in hallados[1:])}." if len(hallados) > 1 else ""
        return f"Encontré {contar(len(hallados), 'documento')}, señor. El más cercano es {nombre}.{cita}{resto}"

    def resumir_documento(self, texto=""):
        m = re.search(r"\b(?:documento|archivo|texto|nota|escrito)\s+(.+)$", sin_tildes(_sin_nombre_de_miller(texto)))
        nombre = m.group(1).strip() if m else ""
        if not nombre:
            return "¿Cuál documento resumo, señor?"
        docs = self._documentos()
        ruta = docs.encontrar(nombre)
        if ruta is None:
            return f"No encuentro un documento indexado llamado {nombre}, señor. Si es nuevo, diga: indexa mis documentos."
        frases = docs.resumir(ruta, frases=3)
        if not frases:
            return f"{_stem(ruta)} no tiene texto que pueda resumir, señor."
        return f"Resumen de {_stem(ruta)}, señor: " + " ".join(frases)

    # --- listas
    def lista_agregar(self, texto=""):
        nombre = listas.nombre_de(texto)
        item = _item_a_agregar(texto)
        if not item:
            return f"¿Qué agrego a {nombre}, señor?"
        if self._listas().agregar(nombre, item) is False:
            return f"La lista de {nombre} está llena, señor. Quite algo antes."
        return f"Anotado en {nombre}, señor: {item}."

    def lista_ver(self, texto=""):
        nombre = listas.nombre_de(texto)
        pendientes = self._listas().no_hechos(nombre)
        if not pendientes:
            return f"No tiene nada en {nombre}, señor."
        verbo = "por comprar" if nombre == "compras" else "sin hacer"
        partes = [f"{i}, {p['texto']}" for i, p in enumerate(pendientes[:10], 1)]
        extra = f" Y {len(pendientes) - 10} más." if len(pendientes) > 10 else ""
        return f"En {nombre} tiene {len(pendientes)} {verbo}: " + "; ".join(partes) + "." + extra

    def lista_hecho(self, texto=""):
        return self._cambiar_item(texto, marcar=True)

    def lista_quitar(self, texto=""):
        return self._cambiar_item(texto, marcar=False)

    def _cambiar_item(self, texto, marcar):
        nombre = listas.nombre_de(texto)
        numero = _numero_de_lista(texto)
        if numero is None:
            return f"¿Cuál número de {nombre} quiere cambiar, señor? Por ejemplo: marca hecho el dos."
        servicio = self._listas()
        item = servicio.marcar(nombre, numero) if marcar else servicio.quitar(nombre, numero)
        if item is None:
            return f"No hay un número {numero} entre lo que falta en {nombre}, señor."
        return f"Listo, señor: {item['texto']} queda hecho." if marcar else f"Quité {item['texto']} de {nombre}, señor."

    # --- contraseñas
    def generar_contrasena(self, texto=""):
        longitud = _longitud(texto) or contrasenas.PREDETERMINADA
        longitud = max(contrasenas.MINIMO, min(contrasenas.MAXIMO, longitud))
        clave = contrasenas.generar(longitud)
        if contrasenas.copiar(clave):
            return (f"Listo, señor. Una contraseña de {longitud} caracteres quedó en el portapapeles. "
                    "No la guardo ni la digo en voz alta.")
        falta = contrasenas.que_falta()
        consejo = f" Para poder copiarla, instale {falta}." if falta else ""
        return f"No pude copiarla al portapapeles, señor. Por seguridad no la digo en voz alta.{consejo}"

    # --- gastos
    def gasto_agregar(self, texto=""):
        monto = gastos.monto_en(texto)
        if not monto:
            return "No escuché cuánto gastó, señor. Diga, por ejemplo: gasté veinte mil en almuerzo."
        concepto = gastos.concepto_en(texto)
        servicio = self._gastos()
        if not servicio.agregar(monto, concepto):
            return "El libro de gastos está lleno, señor."
        hoy, _n = servicio.total("hoy")
        return f"Anotado, señor: {gastos.pesos(monto)} en {concepto}. Hoy lleva {gastos.pesos(hoy)}."

    def gasto_total(self, texto=""):
        periodo = periodo_de(texto, defecto="mes")
        total, n = self._gastos().total(periodo)
        if n == 0:
            return f"No tiene gastos anotados {NOMBRES[periodo]}, señor."
        if periodo == "total":
            return f"En total ha gastado {gastos.pesos(total)} en {contar(n, 'gasto')}, señor."
        return f"Ha gastado {gastos.pesos(total)} {NOMBRES[periodo]}, en {contar(n, 'gasto')}, señor."

    def gasto_borrar_ultimo(self, texto=""):
        quitado = self._gastos().borrar_ultimo()
        if quitado is None:
            return "No hay gastos que quitar, señor."
        return f"Quité el último gasto: {gastos.pesos(quitado['monto'])} en {quitado['concepto']}, señor."

    # --- escucha, fechas, concentración y resumen del día
    def escucha_total(self, texto=""):
        periodo = periodo_de(texto, defecto="total")
        r = escucha.resumen(self._memoria_musical(), periodo)
        if r is None:
            return f"No tengo registro de su música {NOMBRES[periodo]}, señor."
        frase = (f"Ha escuchado {escucha.duracion(r['minutos'])} de música {NOMBRES[periodo]}, en "
                 f"{contar(r['reproducciones'], 'reproducción', 'reproducciones')}.")
        if r["artistas"]:
            if "artista" in sin_tildes(texto):
                frase += f" Sus artistas más sonados: {', '.join(r['artistas'])}."
            else:
                frase += f" Su artista más sonado es {r['artistas'][0]}."
        return frase

    def dias_fecha(self, texto=""):
        return fechas.calcular(texto) or ("No reconozco la fecha, señor. Diga, por ejemplo: "
                                          "cuántos días faltan para el 25 de diciembre.")

    def concentracion(self, texto=""):
        minutos = max(1, min(180, _minutos(texto) or 25))
        if self.alarmas is None:
            return "Alarmas fuera de línea, señor."
        aviso = str(self.alarmas.crear(f"pon alarma en {minutos} minutos para terminar la concentración"))
        if not aviso.startswith("Alarma"):
            return aviso                                    # la alarma no se pudo poner: se dice por qué
        return (f"Concentración de {minutos} minutos, señor. {aviso.rstrip('.')}. "
                "Después, descanse cinco minutos.")

    # --- resolver problemas, sistema e idioma
    def resolver_problema(self, texto=""):
        return problemas.resolver(texto) or ("Ese problema todavía no lo sé resolver, señor. Sé de ecuaciones de primer "
                                             "grado, regla de tres, unidades, porcentajes y promedios.")

    def sistema_operativo(self, texto=""):
        return plataforma.describir()

    def detectar_idioma(self, texto=""):
        t = sin_tildes(texto)
        m = re.search(r"\b(?:que idioma es|que lengua es|idioma de|detecta el idioma de|detecta el idioma|"
                      r"reconoce el idioma de|dime el idioma de)\s*[:,]?\s*(.+)$", t)
        frase = (m.group(1) if m else "").strip(" «»\"'")
        if not frase or frase in ("esto", "eso", "este", "esta"):
            return "Usted me habla en español, señor. También reconozco inglés, portugués, francés e italiano."
        codigo, confianza = idioma.detectar(frase)
        if confianza < 0.3:
            return "No estoy seguro de qué idioma es, señor: es muy corto."
        return f"Eso está en {idioma.NOMBRES[codigo]}, señor."

    def resumen_dia(self, texto=""):
        partes = []
        pendientes = len(self._listas().no_hechos("pendientes"))
        if pendientes:
            partes.append(f"tiene {contar(pendientes, 'pendiente')} sin hacer")
        gastado, n = self._gastos().total("hoy")
        if n:
            partes.append(f"ha gastado {gastos.pesos(gastado)} en {contar(n, 'gasto')}")
        r = escucha.resumen(self._memoria_musical(), "hoy")
        if r and r["minutos"] >= 1:
            partes.append(f"ha escuchado {escucha.duracion(r['minutos'])} de música")
        if not partes:
            return "Hoy todavía no tengo nada anotado de usted, señor."
        return "Hoy, señor: " + "; ".join(partes) + "."


def _stem(ruta):
    return Path(ruta).stem
