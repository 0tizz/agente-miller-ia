"""MILLER · Resolución de problemas, en este equipo y sin internet.

Resuelve y explica el paso (en una frase corta, para decirla en voz alta):
  · Ecuaciones de primer grado: «resuelve 2x + 3 = 11», «dos equis más tres igual a once».
  · Regla de tres: «si 3 kilos cuestan 12 mil, cuánto cuestan 5 kilos».
  · Conversión de unidades: «cuántos metros son 3 kilómetros», «convierte 100 fahrenheit a celsius».
  · Porcentajes: «qué porcentaje es 30 de 120», «descuento del 20 % a 50 mil», «súmale el 19 por ciento a 100 mil».
  · Promedios: «promedio de 4, 8 y 9».
Nada se evalúa como código: los números se leen con expresiones regulares y se calculan aquí.
"""
import re
from fractions import Fraction

from utilidades.calculadora import formatear
from utilidades.numeros import multiplos_en_cifras, palabras_a_numeros
from utilidades.texto import plano

_NUM = r"-?\d+(?:[.,]\d+)?"


def _a_numero(texto):
    return float(str(texto).replace(",", "."))


def _preparar(texto):
    """Minúsculas, sin tildes, números en cifras («dos mil» → 2000, «45 mil» → 45000), «por ciento» → %."""
    t = plano(texto)
    t = re.sub(r"^(?:oye |hey )?miller\s+", "", t)
    t = re.sub(r"\bpor ?cientos?\b|\bporciento\b", "%", t)            # antes de los números: «ciento» no es 100 aquí
    t = palabras_a_numeros(multiplos_en_cifras(t))
    t = re.sub(r"(\d)\s+%", r"\1%", t)
    return " ".join(t.split())


# ------------------------------------------------------------ ecuaciones de primer grado
_RE_ECUACION = re.compile(r"\b(resuelve|resolver|despeja|despejar|ecuacion|cuanto vale (?:la )?(?:x|equis)|"
                          r"valor de (?:la )?(?:x|equis))\b|(?:x|equis).*(?:=|\bigual(?: a)?\b)|(?:=|\bigual a\b).*(?:x|equis)")


def _lado(texto):
    """Un lado de la ecuación como (coeficiente de x, constante). Admite «2x», «2 x», «x», «-x», «3», «2*x»."""
    t = texto.replace("equis", "x").replace("por x", "x").replace("*", " ")
    t = re.sub(r"\bmas\b", "+", t)
    t = re.sub(r"\bmenos\b", "-", t)
    t = t.replace(" ", "")
    if not t:
        raise ValueError("lado vacío")
    if not re.fullmatch(r"[-+]?(?:\d+(?:[.,]\d+)?x?|x)(?:[-+](?:\d+(?:[.,]\d+)?x?|x))*", t):
        raise ValueError("no es lineal")
    coef, const = Fraction(0), Fraction(0)
    for signo, numero, equis in re.findall(r"([-+]?)(\d+(?:[.,]\d+)?)?(x?)", t):
        if not numero and not equis:
            continue
        valor = Fraction(str(_a_numero(numero))) if numero else Fraction(1)
        valor = -valor if signo == "-" else valor
        if equis:
            coef += valor
        else:
            const += valor
    return coef, const


def _fraccion_texto(valor):
    if valor.denominator == 1:
        return formatear(float(valor))
    decimal = formatear(float(valor))
    return f"{valor.numerator}/{valor.denominator} (unos {decimal})" if abs(valor.numerator) < 1000 else decimal


def ecuacion(texto):
    t = _preparar(texto)
    t = re.sub(r"\b(?:despeja|despejar)(?: la)? (?:x|equis)(?: en| de)?\b", " ", t)
    t = re.sub(r"\b(resuelve|resolver|despeja|despejar|la ecuacion|ecuacion|cuanto vale (?:la )?(?:x|equis)|"
               r"el valor de (?:la )?(?:x|equis)|valor de (?:la )?(?:x|equis)|si|en|dime|calcula)\b", " ", t)
    t = re.sub(r"\bes igual a\b|\bigual a\b|\bigual\b", "=", t)
    t = t.replace(":", " ").strip(" ,")
    if t.count("=") != 1:
        return None
    izquierda, derecha = t.split("=")
    try:
        a1, b1 = _lado(izquierda.strip())
        a2, b2 = _lado(derecha.strip())
    except ValueError:
        return None
    coef, const = a1 - a2, b2 - b1
    if coef == 0:
        return ("Esa ecuación se cumple con cualquier valor de x, señor." if const == 0
                else "Esa ecuación no tiene solución, señor: se contradice.")
    x = const / coef
    paso = f"{_fraccion_texto(coef)}x = {_fraccion_texto(const)}"
    return f"x vale {_fraccion_texto(x)}, señor. Agrupando: {paso}, y divido entre {_fraccion_texto(coef)}."


# ------------------------------------------------------------ regla de tres
_RE_REGLA_TRES = re.compile(rf"\bsi\b.*?({_NUM})\s*([a-z]+)?.*?\b(cuestan|cuesta|valen|vale|son|pesan|pesa|dan|da|rinden|"
                            rf"rinde|tardan|tarda|hacen|hace|gastan|gasta|recorren|recorre|equivalen|equivale)\b\s*"
                            rf"({_NUM})\s*([a-z]+)?.*?\bcuant[oa]s?\b.*?({_NUM})\s*([a-z]+)?")


def regla_de_tres(texto):
    t = _preparar(texto)
    m = _RE_REGLA_TRES.search(t)
    if not m:
        return None
    a, unidad_a, verbo, b, unidad_b, c, unidad_c = m.groups()
    a, b, c = _a_numero(a), _a_numero(b), _a_numero(c)
    if a == 0:
        return "No puedo repartir entre cero, señor."
    inversa = verbo in ("tardan", "tarda") and re.search(r"\b(personas|obreros|trabajadores|maquinas|hombres|"
                                                          r"mujeres|grifos|llaves)\b", f"{unidad_a or ''} {unidad_c or ''}")
    if inversa:                                                   # más obreros → menos tiempo
        resultado = a * b / c if c else None
        if resultado is None:
            return "No puedo repartir entre cero, señor."
        explicacion = "es inversa: más manos, menos tiempo"
    else:
        resultado = b * c / a
        explicacion = f"{formatear(b)} entre {formatear(a)}, por {formatear(c)}"
    unidad = f" {unidad_b}" if unidad_b and unidad_b not in ("cuanto", "cuantos", "cuanta", "cuantas") else ""
    return f"Son {formatear(resultado)}{unidad}, señor. Regla de tres: {explicacion}."


# ------------------------------------------------------------ unidades
# Cada unidad: (magnitud, factor a la unidad base). Temperatura aparte.
_UNIDADES = {}


def _registrar(magnitud, factor, *nombres):
    for n in nombres:
        _UNIDADES[n] = (magnitud, factor)


_registrar("longitud", 1000, "kilometro", "kilometros", "km")
_registrar("longitud", 1, "metro", "metros", "m")
_registrar("longitud", 0.01, "centimetro", "centimetros", "cm")
_registrar("longitud", 0.001, "milimetro", "milimetros", "mm")
_registrar("longitud", 1609.344, "milla", "millas")
_registrar("longitud", 0.9144, "yarda", "yardas")
_registrar("longitud", 0.3048, "pie", "pies")
_registrar("longitud", 0.0254, "pulgada", "pulgadas")
_registrar("masa", 1000, "kilo", "kilos", "kilogramo", "kilogramos", "kg")
_registrar("masa", 1, "gramo", "gramos", "g")
_registrar("masa", 0.001, "miligramo", "miligramos", "mg")
_registrar("masa", 1_000_000, "tonelada", "toneladas")
_registrar("masa", 453.59237, "libra", "libras")
_registrar("masa", 28.349523, "onza", "onzas")
_registrar("volumen", 1, "litro", "litros", "l")
_registrar("volumen", 0.001, "mililitro", "mililitros", "ml")
_registrar("volumen", 3.785411784, "galon", "galones")
_registrar("volumen", 0.24, "taza", "tazas")
_registrar("volumen", 1000, "metro cubico", "metros cubicos")
_registrar("tiempo", 1, "segundo", "segundos")
_registrar("tiempo", 60, "minuto", "minutos")
_registrar("tiempo", 3600, "hora", "horas")
_registrar("tiempo", 86400, "dia", "dias")
_registrar("tiempo", 604800, "semana", "semanas")
_registrar("tiempo", 31_536_000, "ano", "anos")
_registrar("datos", 1, "byte", "bytes")
_registrar("datos", 1024, "kilobyte", "kilobytes", "kb")
_registrar("datos", 1024 ** 2, "megabyte", "megabytes", "megas", "mega", "mb")
_registrar("datos", 1024 ** 3, "gigabyte", "gigabytes", "gigas", "giga", "gb")
_registrar("datos", 1024 ** 4, "terabyte", "terabytes", "teras", "tb")
_registrar("velocidad", 1, "kilometros por hora", "kilometro por hora", "km/h")
_registrar("velocidad", 3.6, "metros por segundo", "metro por segundo")
_registrar("velocidad", 1.609344, "millas por hora", "milla por hora")
_TEMPERATURAS = {"celsius": "C", "centigrados": "C", "grados celsius": "C", "fahrenheit": "F", "grados fahrenheit": "F",
                 "kelvin": "K"}
_NOMBRES = sorted(list(_UNIDADES) + list(_TEMPERATURAS), key=len, reverse=True)
_RE_UNIDAD = "|".join(re.escape(n) for n in _NOMBRES)
_RE_CONVERSION = [
    re.compile(rf"\bcuant[oa]s? (?P<destino>{_RE_UNIDAD}) (?:son|hay en|tiene|tienen|equivalen a|caben en|es|serian)\s+"
               rf"(?P<cantidad>{_NUM}) ?(?P<origen>{_RE_UNIDAD})\b"),
    re.compile(rf"(?P<cantidad>{_NUM}) ?(?P<origen>{_RE_UNIDAD}) (?:a|en|son cuant[oa]s?|cuant[oa]s? son en|"
               rf"cuant[oa]s? son|pasados? a|convertidos? a|equivalen a cuant[oa]s?) (?P<destino>{_RE_UNIDAD})\b"),
    re.compile(rf"\b(?:convierte|convertir|pasa|pasar|cambia)\s+(?P<cantidad>{_NUM}) ?(?P<origen>{_RE_UNIDAD})\s+"
               rf"(?:a|en)\s+(?P<destino>{_RE_UNIDAD})\b"),
]


def _temperatura(valor, origen, destino):
    celsius = {"C": valor, "F": (valor - 32) * 5 / 9, "K": valor - 273.15}[origen]
    return {"C": celsius, "F": celsius * 9 / 5 + 32, "K": celsius + 273.15}[destino]


def _nombre_unidad(nombre, valor):
    """«kilometros» con 1 → «kilometro»: concuerda en número con la cantidad."""
    if abs(valor - 1) < 1e-9 and nombre.endswith("s") and nombre[:-1] in _UNIDADES:
        return nombre[:-1]
    return nombre


def convertir(texto):
    t = _preparar(texto)
    t = re.sub(r"\bgrados (celsius|fahrenheit|centigrados)\b", r"\1", t)
    for patron in _RE_CONVERSION:
        m = patron.search(t)
        if not m:
            continue
        cantidad = _a_numero(m.group("cantidad"))
        origen, destino = m.group("origen"), m.group("destino")
        if origen in _TEMPERATURAS and destino in _TEMPERATURAS:
            resultado = _temperatura(cantidad, _TEMPERATURAS[origen], _TEMPERATURAS[destino])
            return f"{formatear(cantidad)} grados {origen} son {formatear(round(resultado, 2))} grados {destino}, señor."
        if origen not in _UNIDADES or destino not in _UNIDADES:
            return None
        magnitud_o, factor_o = _UNIDADES[origen]
        magnitud_d, factor_d = _UNIDADES[destino]
        if magnitud_o != magnitud_d:
            return f"No se pueden pasar {origen} a {destino}, señor: miden cosas distintas."
        resultado = cantidad * factor_o / factor_d
        redondeado = round(resultado, 4) if abs(resultado) < 1 else round(resultado, 2)
        return (f"{formatear(cantidad)} {_nombre_unidad(origen, cantidad)} son {formatear(redondeado)} "
                f"{_nombre_unidad(destino, redondeado)}, señor.")
    return None


# ------------------------------------------------------------ porcentajes y promedios
def porcentaje(texto):
    t = _preparar(texto)
    m = re.search(rf"\bque (?:porcentaje|%) (?:es|representa|son)\s+({_NUM})\s+(?:de|del total de|sobre)\s+({_NUM})", t)
    if m:
        parte, total = _a_numero(m.group(1)), _a_numero(m.group(2))
        if total == 0:
            return "No puedo sacar porcentaje de cero, señor."
        return f"{formatear(parte)} es el {formatear(round(parte * 100 / total, 2))} % de {formatear(total)}, señor."
    m = re.search(rf"\b(?:descuento|descontar|descuentale|rebaja|rebajale|quitale|quita|menos)\b(?: (?:de|del))?\s*"
                  rf"(?:el |un )?({_NUM})%\s*(?:a|de|sobre|en)?\s*({_NUM})", t)
    if m:
        p, base = _a_numero(m.group(1)), _a_numero(m.group(2))
        rebaja = base * p / 100
        return (f"Con el {formatear(p)} % de descuento quedan {formatear(round(base - rebaja, 2))}, señor. "
                f"Le rebajan {formatear(round(rebaja, 2))}.")
    m = re.search(rf"\b(?:aumenta|aumentale|incrementa|subele|sumale|suma|agrega|agregale|mas|con iva del|iva del|iva de)\b"
                  rf"(?: (?:de|del))?\s*(?:el |un )?({_NUM})%\s*(?:a|de|sobre|en)?\s*({_NUM})", t)
    if m:
        p, base = _a_numero(m.group(1)), _a_numero(m.group(2))
        extra = base * p / 100
        return f"Con el {formatear(p)} % más quedan {formatear(round(base + extra, 2))}, señor. Son {formatear(round(extra, 2))} de más."
    m = re.search(rf"\b({_NUM}) (?:con|mas) (?:el )?iva\b", t)
    if m:
        base = _a_numero(m.group(1))
        return f"Con el IVA del 19 % quedan {formatear(round(base * 1.19, 2))}, señor. El IVA son {formatear(round(base * 0.19, 2))}."
    return None


def promedio(texto):
    t = _preparar(texto)
    if not re.search(r"\b(promedio|media|promediar|promedia)\b", t):
        return None
    numeros = [_a_numero(n) for n in re.findall(_NUM, t.split("promedi")[-1] if "promedi" in t else t)]
    if len(numeros) < 2:
        return None
    media = sum(numeros) / len(numeros)
    return f"El promedio es {formatear(round(media, 2))}, señor: suman {formatear(sum(numeros))} entre {len(numeros)} números."


# ------------------------------------------------------------ entrada única
_RESOLUTORES = (ecuacion, regla_de_tres, convertir, porcentaje, promedio)
_RE_ES_PROBLEMA = re.compile(
    r"\b(resuelve|resolver|despeja|despejar|ecuacion|regla de tres|convierte|convertir|pasa|pasar|promedio|media de|"
    r"promedia|porcentaje|descuento|descontar|rebaja|rebajale|aumenta|aumentale|incrementa|sumale|iva)\b|"
    r"(?:\d\s*x\b|\bx\b|\bequis\b).*(?:=|\bigual\b)|"
    r"\bcuant[oa]s? (?:" + _RE_UNIDAD + r") (?:son|hay en|tiene|tienen|equivalen a|caben en|es|serian)\b|"
    r"\b(?:" + _RE_UNIDAD + r") (?:a|en) (?:" + _RE_UNIDAD + r")\b|"
    r"\bsi\b.*\b(cuestan|cuesta|valen|vale|pesan|rinden|tardan|recorren|gastan)\b.*\bcuant[oa]s?\b")


def es_problema(texto):
    """¿La frase pide resolver un problema que este módulo sabe resolver?"""
    t = _preparar(texto)
    return bool(_RE_ES_PROBLEMA.search(t)) and any(r(texto) for r in _RESOLUTORES)


def resolver(texto):
    """La respuesta en una frase, o None si no sabe resolverlo."""
    for resolutor in _RESOLUTORES:
        try:
            respuesta = resolutor(texto)
        except (ValueError, ZeroDivisionError, OverflowError):
            continue
        if respuesta:
            return respuesta
    return None
