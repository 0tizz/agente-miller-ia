"""MILLER · Detección del idioma, sin internet.

detectar(texto) → (idioma, confianza): «es», «en», «pt», «fr» o «it», según las palabras más frecuentes de cada idioma
(artículos, pronombres, preposiciones…) y algunas letras propias. Con frases muy cortas la confianza es baja.

orden_en_espanol(texto) → la misma orden en español para lo más habitual dicho en inglés («play music», «next song»,
«volume up», «what time is it»…), o None. Así MILLER cumple aunque se lo pidan en inglés.
"""
import re

from utilidades.texto import sin_tildes as _sin_tildes

NOMBRES = {"es": "español", "en": "inglés", "pt": "portugués", "fr": "francés", "it": "italiano"}

_FRECUENTES = {
    "es": """el la los las un una unos unas a de del al y o que en es son por para con sin como pero mas muy ya yo tu
             usted me te se lo le les mi mis su sus este esta esto eso hay donde cuando quien cual porque si no
             tengo tiene quiero puedes dime pon hola gracias bueno hoy ahora musica cancion toca suena""",
    "en": """the a an of and or to in is are was were be been for with without as but more very i you he she it
             we they me my your his her our their this that these those there where when who what which why how
             if not do does did can could would should will please play stop next song music volume up down time
             hello thanks good today now tell show open close""",
    "pt": """o a os as um uma de do da dos das e ou que em no na nos nas por para com sem como mas mais muito eu
             voce ele ela nos eles meu minha seu sua este esta isso isto onde quando quem qual porque se nao sim
             tenho tem quero pode obrigado obrigada bom hoje agora toca musica""",
    "fr": """le la les un une des de du et ou que qui en dans est sont pour avec sans comme mais plus tres je tu
             il elle nous vous ils elles me te se mon ma mes ton ta son sa ce cette ces ou quand pourquoi si ne pas
             oui ai as avez veux peux bonjour merci bien aujourd hui maintenant joue musique""",
    "it": """il lo la i gli le un uno una di del della dei e o che in nel nella per con senza come ma piu molto io
             tu lui lei noi voi loro mi ti si mio mia tuo tua suo sua questo questa quello dove quando chi perche
             se non si ho hai ha voglio puoi ciao grazie buono oggi adesso suona musica""",
}
_PALABRAS = {idioma: set(lista.split()) for idioma, lista in _FRECUENTES.items()}
# Letras o grupos que casi solo usa un idioma (se miran en el texto original, con tildes).
_SENALES = {
    "es": re.compile(r"[ñ¿¡]|ción\b|ciones\b"),
    "pt": re.compile(r"[ãõ]|ção\b|ções\b|\bnão\b|\bvocê\b|lh[aeo]|nh[aeo]"),
    "fr": re.compile(r"[èêëàùç]|\bqu'|\bc'est\b|\bj'|\bl'|\bd'|eau\b|aux\b"),
    "it": re.compile(r"[ìò]|zione\b|zioni\b|\bgli\b|\bche\b.*\bè\b|cch|gn[aeio]"),
    "en": re.compile(r"\b(the|you|what|is|are|please|how)\b|'s\b|n't\b|\bi'm\b"),
}


def _palabras(texto):
    return re.findall(r"[a-z]+", _sin_tildes(texto))


def puntuaciones(texto):
    palabras = _palabras(texto)
    puntos = {idioma: 0.0 for idioma in _PALABRAS}
    for idioma, frecuentes in _PALABRAS.items():
        puntos[idioma] += sum(1.0 for p in palabras if p in frecuentes)
        puntos[idioma] += 1.5 * len(_SENALES[idioma].findall(str(texto or "").lower()))
    return puntos, len(palabras)


def detectar(texto):
    """(idioma, confianza 0-1). Ante la duda, español (es el idioma de MILLER)."""
    puntos, total = puntuaciones(texto)
    if total == 0:
        return "es", 0.0
    orden = sorted(puntos.items(), key=lambda par: par[1], reverse=True)
    (mejor, p1), (_, p2) = orden[0], orden[1]
    if p1 == 0 or (p1 == puntos["es"]):
        return "es", min(1.0, puntos["es"] / max(1, total))
    margen = (p1 - p2) / p1
    cobertura = min(1.0, p1 / total)
    confianza = round(min(1.0, 0.5 * margen + 0.5 * cobertura) * min(1.0, total / 3), 2)
    return mejor, confianza


def es_otro_idioma(texto, minimo=0.45):
    """El idioma si la frase está claramente en otro idioma que el español, o None."""
    idioma, confianza = detectar(texto)
    return idioma if idioma != "es" and confianza >= minimo else None


# ------------------------------------------------------------ órdenes habituales en inglés
_ORDENES_EN = [
    (r"(?:play|put on|start)(?: some| the)? music|play something", "pon musica"),
    (r"play (?:the song |song )?(.+)", r"reproduce \1"),
    (r"(?:next|skip)(?: song| track)?|skip (?:this|it)", "siguiente cancion"),
    (r"(?:previous|go back|last)(?: song| track)?", "cancion anterior"),
    (r"pause(?: the music| music| it)?", "pausa"),
    (r"(?:resume|continue|unpause)(?: the music| music)?", "continua la musica"),
    (r"stop(?: the music| music| it)?", "deten la musica"),
    (r"(?:turn (?:the )?)?volume up|louder|turn it up", "sube el volumen"),
    (r"(?:turn (?:the )?)?volume down|quieter|lower (?:the )?volume|turn it down", "baja el volumen"),
    (r"(?:set )?(?:the )?volume (?:to )?(\d{1,3})(?: percent| %)?", r"volumen \1"),
    (r"mute|silence", "silencia"),
    (r"what time is it|what's the time|whats the time|tell me the time|time please", "que hora es"),
    (r"what(?:'s| is) (?:the )?date(?: today)?|what day is (?:it|today)", "que fecha es"),
    (r"tell me a joke|say something funny|make me laugh", "cuentame un chiste"),
    (r"tell me a riddle|(?:let's )?play (?:a )?riddles?", "cuentame una adivinanza"),
    (r"(?:what(?:'s| is) )?the weather(?: like)?(?: today)?", "como esta el clima"),
    (r"(?:read|tell) me the news|news", "dime las noticias"),
    (r"(?:what(?:'s| is) )?the battery(?: level)?", "bateria"),
    (r"help|what can you do", "ayuda"),
    (r"open (.+)", r"abre \1"),
    (r"close (.+)", r"cierra \1"),
    (r"(?:set an? )?(?:alarm|timer) (?:in|for) (\d+) minutes?", r"pon alarma en \1 minutos"),
    (r"(?:hi|hello|hey)(?: miller)?", "hola miller"),
    (r"(?:thanks|thank you)(?: miller)?", "gracias"),
]
_PATRONES_EN = [(re.compile(rf"(?:hey |ok |okay )?(?:miller[, ]+)?(?:please |can you |could you )?(?:{p})(?: please)?"), r)
                for p, r in _ORDENES_EN]


def aviso_otro_idioma(codigo):
    """Lo que dice MILLER cuando le hablan claramente en otro idioma."""
    aviso = f"Señor, eso suena a {NOMBRES.get(codigo, 'otro idioma')}. Le entiendo mejor en español"
    if codigo == "en":
        return aviso + "; en inglés conozco órdenes como play music, next song, volume up o what time is it."
    return aviso + "."


def orden_en_espanol(texto):
    """«play music» → «pon musica». None si no es una orden en inglés que conozca."""
    t = " ".join(re.sub(r"[?!.,¿¡]+", " ", _sin_tildes(texto)).split())
    for patron, reemplazo in _PATRONES_EN:
        m = patron.fullmatch(t)
        if m:
            return m.expand(reemplazo).strip()
    return None
