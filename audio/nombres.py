"""MILLER · Nombre estándar de una canción: «Artista - Canción».

  «Metallica_ One (Official Music Video)»                  -> «Metallica - One»
  «Queen – Bohemian Rhapsody (Official Video) [fJ9rUz…]»   -> «Queen - Bohemian Rhapsody»
  «CEJAZ NEGRAZ  CRACK FAMILY BUENA CEJON»                 -> «Cejaz Negraz - Crack Family Buena Cejon»
  «Jon Z - 0 Sentimientos (Remix) ft. Baby Rasta»          -> «Jon Z - 0 Sentimientos Remix ft. Baby Rasta»

Sin paréntesis ni corchetes: lo que va entre ellos se quita (coletillas, códigos, álbumes, años). Solo sobreviven la palabra
que dice la versión (Remix, Live, En vivo, Acústico…) y el invitado (ft. Fulano). Si no está claro quién es el artista, limpia
el nombre pero no se lo inventa. Los nombres que se repiten en la biblioteca ayudan a saber quién es artista.
"""
import re
from collections import Counter

from utilidades.texto import limpio

MAXIMO = 70
_RUIDO = (r"(?:v[ií]deo|audio|clip|videoclip|official|ofi?c?i?al|lyrics?|letra|visuali[sz]er|remaster(?:ed|izado|izada)?|hd|hq|4k|8k|"
          r"full|music|m[uú]sica|animated|animado|explicit|prod(?:ucido)?\.?(?: by| por)?|mv|m/v|karaoke|subtitulad[oa]|sub(?:s|titulos)?|"
          r"en|con|la|descripci[oó]n|the|by|version|versi[oó]n|estreno|nuevo|new|premiere|directo)")
_SOLO_RUIDO = re.compile(rf"^[\s\W_]*(?:{_RUIDO}|(?:19|20)\d\d|\d+k|[\W_])+(?:[\s\W_]|$)*$", re.I)
_NUCLEO = re.compile(r"\b(?:v[ií]deo\s*clip|v[ií]deo|audio|official|ofi?c?i?al|lyrics?|letra|visuali[sz]er|remaster\w*|hd|hq|4k|8k|prod|clip|mv|explicit|"
                     r"beat|records?|karaoke)\b", re.I)
# Lo que distingue una grabación de otra: se queda.
_VERSION = re.compile(r"\b(?:remix|live|en vivo|ac[uú]stic[oa]|acoustic|unplugged|cover|instrumental|session|sesi[oó]n|sold out|mashup|bootleg|"
                      r"slowed|sped up|nightcore|parte|part|pt|vol|demo)\b", re.I)
_INVITADO = re.compile(r"\b(?:ft|feat|featuring|con la participaci[oó]n de)\b\.?\s*", re.I)
_COLA = re.compile(r"(?:[\s,_|·/-]+|^)(?:\(?(?:official|ofi?c?i?al)\b.*|v[ií]deo\s*(?:clip\s*)?ofi?c?i?al.*|v[ií]deo\s+letra.*|v[ií]deo\s+lyrics?.*|lyrics?\s+v[ií]deo.*|"
                   r"(?:official\s+)?(?:music\s+)?v[ií]deo\)?|visuali[sz]er|lyrics?|letra(?:\s+en\s+la\s+descripci[oó]n.*)?|"
                   r"prod(?:\.|\b)\s*(?:by|por|_)?.*|full\s+(?:hd|audio|video)|hd|hq|4k)\s*$", re.I)
_SELLO = re.compile(r"\b(?:records?|recordz|music|entertainment|films|studios?|producciones|home music|tv)\b(?:\s+(?:19|20)\d\d)?\s*$", re.I)
_MINUSCULAS = {"de", "del", "la", "las", "el", "los", "y", "e", "o", "a", "al", "en", "con", "por", "para", "un", "una", "que", "mi", "tu", "su",
               "of", "the", "and", "to", "in", "on", "for", "you", "me", "ft.", "x"}


def _espacios(t):
    return re.sub(r"\s{2,}", " ", t).strip(" .,;:_-–—|·\"'")


def _es_ruido(trozo):
    """True si el trozo no dice nada de la canción: «Video Oficial», «DEL Records 2023», «Audio Directo»…"""
    t = trozo.strip()
    if not t or not re.search(r"[^\W\d_]", t) and not re.fullmatch(r"\d{1,3}", t):
        return True
    return bool(_NUCLEO.search(t) and _SOLO_RUIDO.match(t)) or bool(re.fullmatch(r"[\w &.]{2,22}", t) and _SELLO.search(t) and len(t.split()) <= 4
                                                                   and re.search(r"records?|recordz|entertainment|producciones|home music", t, re.I))


def _parentesis(m):
    """Lo de dentro de un paréntesis no se queda: solo la palabra que dice la versión («Remix») y el invitado («ft. X»)."""
    dentro = m.group(1).replace("_", " ").strip()
    if _INVITADO.match(dentro):
        return " ft. " + _INVITADO.sub("", dentro, count=1) + " "
    version = _VERSION.search(dentro)
    if version and not _es_ruido(dentro):
        palabra = version.group(0)
        return " " + palabra[:1].upper() + palabra[1:] + " "
    return " \x00 "                                         # deja la marca de que ahí había un corte


def _grita(t):
    letras = [c for c in t if c.isalpha()]
    return len(letras) >= 5 and "." not in t.strip(".") and sum(c.isupper() for c in letras) > 0.85 * len(letras)


_GRITO = re.compile(r"(?<![\w.])(?:[A-ZÁÉÍÓÚÜÑ]{1,}[ ]+)*[A-ZÁÉÍÓÚÜÑ]{5,}(?:[ ]+[A-ZÁÉÍÓÚÜÑ]{2,})*(?![\w.])")


def _escritura(t):
    """TODO EN MAYÚSCULAS -> Título. Una sigla corta (AC-DC, TCE) no se toca; y siempre empieza en mayúscula."""
    def calmar(m):
        return " ".join(p if i and p in _MINUSCULAS else p[:1].upper() + p[1:] for i, p in enumerate(m[0].lower().split()))
    t = _GRITO.sub(calmar, t)
    return t[:1].upper() + t[1:]


def trocear(nombre):
    """Las partes con sentido del nombre, en orden: [artista, canción] si está claro."""
    t = str(nombre).replace("＂", '"').replace("｜", "|").replace("：", ":").replace("⧸", "/")
    t = re.sub(r"\[[^\]]*\]?", " \x00 ", t)                 # corchetes: códigos de YouTube, [HD]…
    t = re.sub(r"\s*\(([^()]*)\)?\s*", _parentesis, t)
    t = re.sub(r"(?<=\s)_([^_]{2,60})_(?=\s|$)", lambda m: _parentesis(re.match(r"(.*)", m[1])) , t)     # «_Official Video_»
    t = re.sub(r"^AC[_/ ]DC\b", "AC-DC", t)                 # el nombre propio más famoso con barra
    t = re.sub(r"\s\((?=\S)", " ", t)
    # Un « - », una raya, «_ » (eran dos puntos o barra) o un hueco doble (YouTube quitó el guion) separan partes.
    partes = re.split(r"\s+[-–—|·~]+\s+|\s*[–—|]\s*|(?<=\w)_+\s+|\s+_+\s+|\s{2,}|\x00|(?<=\w):\s+", t)
    salida = []
    for p in partes:
        p = _espacios(_COLA.sub("", _espacios(p)) if not _es_ruido(p) else "")
        if p and not _es_ruido(p):
            salida.append(p)
    # Un invitado suelto («ft. X») pertenece a lo anterior.
    juntas = []
    for p in salida:
        if juntas and _INVITADO.match(p):
            juntas[-1] += " " + p
        else:
            juntas.append(p)
    return juntas


def _principal(t):
    """El artista sin sus invitados: «Don Omar ft. Plan B» -> «don omar»."""
    t = re.split(r"\s+(?:ft|feat)\b|\s+[x&]\s+|,", t, flags=re.I)[0]
    return limpio(t)


def artistas_de(nombres):
    """{artista normalizado: mejor forma de escribirlo}. Es artista quien va delante en dos canciones o más; o quien va detrás
    en dos distintas sin que lo de delante sea ya un artista («Volver - Los Inquietos», «Primavera Azul - Los Inquietos»)."""
    delante, detras, formas = Counter(), {}, {}
    for n in nombres:
        p = trocear(n)
        if len(p) < 2:
            continue
        primero = _principal(p[0])
        for i, trozo in enumerate(p[:2]):
            clave = _principal(trozo)
            if 2 < len(clave) <= 40:
                if i:
                    detras.setdefault(clave, set()).add(primero)
                else:
                    delante[clave] += 1
                forma = re.split(r"\s+(?:ft|feat)\b|,", trozo, flags=re.I)[0].strip()
                if limpio(forma) == clave:
                    formas.setdefault(clave, Counter())[_escritura(forma)] += 1 if _grita(forma) else 2
    seguros = {c for c, n in delante.items() if n >= 2}
    seguros |= {c for c, con in detras.items() if len(con) >= 2 and not delante[c] and not con & seguros}
    return {c: formas[c].most_common(1)[0][0] if c in formas else c.title() for c in seguros}


def _rematar(t):
    t = _INVITADO.sub("ft. ", t).replace("@", "")
    t = re.sub(r"[()<>:\"/\\|?*\x00-\x1f]", " ", t).replace("_", " ")
    return _espacios(t)


_COPIA = re.compile(r"(?:[\s_-]*\(?\b(?:copia|copy)\b\)?(?:\s*\(?\d+\)?)?|\s*\(\d+\))\s*$", re.I)


def sin_copia(nombre):
    """«AC/DC - Thunderstruck - copia (2)» → «AC/DC - Thunderstruck»: quita las marcas de copia del final."""
    t, previo = str(nombre).strip(), None
    while t != previo:
        previo, t = t, _COPIA.sub("", t).strip(" -_")
    original = str(nombre).strip()
    if not t or (" - " in original and "-" not in t):      # «Shakira - Copia»: «Copia» es el título, no una marca
        return original
    return t


def estandar(nombre, artistas=None, etiqueta=None):
    """El nombre estándar (sin extensión). artistas: lo que da artistas_de(); etiqueta: (artista, título) escritos dentro del
    archivo, si los hay. Si no queda nada con sentido, devuelve el nombre tal cual."""
    artistas = artistas or {}
    nombre = sin_copia(nombre)
    p = trocear(nombre)
    if not p:
        return str(nombre).strip()
    if len(p) == 1:
        unico = p[0]
        if etiqueta and all(etiqueta) and limpio(etiqueta[1]) and limpio(etiqueta[1]) in limpio(unico):
            p = [etiqueta[0], etiqueta[1]]
        else:
            # «Cali Pachanguero Grupo Niche»: solo si uno de los extremos es un artista conocido.
            unico = re.sub(r"(?<=[a-záéíóúñ])(?=[A-ZÁÉÍÓÚÑ][a-záéíóúñ])", " ", unico) if any(
                limpio(unico).endswith(c) for c in artistas) else unico       # «MiRealidad Mental»: perdió el guion y el espacio
            n = limpio(unico)
            for clave, forma in sorted(artistas.items(), key=lambda x: -len(x[0])):
                if len(clave) > 4 and n != clave and n.startswith(clave + " "):
                    k = len(clave.split())
                    p = [forma, " ".join(unico.split()[k:])]
                    break
                if len(clave) > 4 and n != clave and n.endswith(" " + clave):
                    k = len(clave.split())
                    p = [forma, " ".join(unico.split()[:-k])]
                    break
    if len(p) >= 3 and re.match(r"the\s", p[1], re.I) and not _grita(p[1]):         # «Bob Marley  The Wailers  …»: se perdió la &
        p = [f"{p[0]} & {p[1]}", *p[2:]]
    elif len(p) >= 3 and limpio(p[0]) in ("wisin", "jowell", "zion", "simon", "chino", "alexis"):
        p = [f"{p[0]} & {p[1]}", *p[2:]]
    if len(p) >= 2:
        a, b = _principal(p[0]), _principal(p[-1] if len(p) == 2 else p[1])
        conocido = lambda c: c in artistas or any(len(k) > 4 and c.startswith(k + " ") for k in artistas)
        if conocido(b) and not conocido(a):                     # «Hooka - Don Omar ft. Plan B»: venía al revés
            p = [p[1], p[0], *p[2:]]
            invitado = re.search(r"\s*\bft\.?\s.*|\s*\bfeat\.?\s.*", p[0], re.I)
            if invitado:
                p[0], p[1] = p[0][:invitado.start()], p[1] + " " + invitado[0].strip()
        p[0] = artistas.get(limpio(p[0]), p[0])
        if len(p) > 2 and limpio(p[-1]) == limpio(p[0]):
            p.pop()
        final = f"{_rematar(_escritura(p[0]))} - {_rematar(_escritura(' '.join(p[1:])))}"
    else:
        final = _rematar(_escritura(p[0]))
    if len(final) > MAXIMO:
        final = final[:MAXIMO].rsplit(" ", 1)[0].rstrip(" -(,")
    return final if len(re.findall(r"\w", final)) >= 2 else str(nombre).strip()
