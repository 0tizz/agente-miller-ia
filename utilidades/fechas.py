"""MILLER · Días que faltan o que pasaron desde una fecha. Cuenta con el reloj del equipo: no necesita internet.

Entiende «25 de diciembre», «25 de diciembre de 2028» y algunas fechas fijas (navidad, año nuevo…). Sin año, toma la
próxima vez que cae; con «desde» o «pasaron», la última.
"""
import re
from datetime import date, datetime

from utilidades.periodos import contar
from utilidades.texto import sin_tildes

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
         "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
FIJAS = {"nochebuena": (12, 24), "navidad": (12, 25), "fin de ano": (12, 31), "ano nuevo": (1, 1),
         "san valentin": (2, 14)}
_RE_FECHA = re.compile(r"\b(\d{1,2}) de (" + "|".join(MESES) + r")(?: de (\d{4}))?\b")
_RE_PASADO = re.compile(r"\b(pasaron|pasado|pasan|hace|desde|han pasado)\b")


def _proxima(mes, dia, hoy):
    try:
        f = date(hoy.year, mes, dia)
    except ValueError:
        return None
    return f if f >= hoy else date(hoy.year + 1, mes, dia)


def _ultima(mes, dia, hoy):
    try:
        f = date(hoy.year, mes, dia)
    except ValueError:
        return None
    return f if f <= hoy else date(hoy.year - 1, mes, dia)


def _fecha_en(t, hoy, pasado):
    """(fecha, nombre_para_decir) de la frase, o (None, None). t ya viene sin tildes."""
    for nombre, (mes, dia) in FIJAS.items():
        if nombre in t:
            return (_ultima if pasado else _proxima)(mes, dia, hoy), nombre
    m = _RE_FECHA.search(t)
    if not m:
        return None, None
    dia, mes = int(m.group(1)), MESES[m.group(2)]
    if m.group(3):
        try:
            return date(int(m.group(3)), mes, dia), None
        except ValueError:
            return None, None
    return (_ultima if pasado else _proxima)(mes, dia, hoy), None


def _como_se_dice(f, nombre, hoy):
    if nombre:
        return nombre
    mes = next(k for k, v in MESES.items() if v == f.month)
    return f"el {f.day} de {mes}" + (f" de {f.year}" if f.year != hoy.year else "")


def calcular(texto, hoy=None):
    """La frase con la cuenta, o None si no hay fecha que entender."""
    hoy = hoy or datetime.now().date()
    if isinstance(hoy, datetime):
        hoy = hoy.date()
    t = sin_tildes(texto)
    pasado = bool(_RE_PASADO.search(t))
    f, nombre = _fecha_en(t, hoy, pasado)
    if f is None:
        return None
    dife = (hoy - f).days if pasado else (f - hoy).days
    if pasado:
        if dife == 0:
            return f"Hoy es {_como_se_dice(f, nombre, hoy)}, señor."
        if dife < 0:
            return f"Eso queda en el futuro, señor: faltan {contar(-dife, 'día')} para {_como_se_dice(f, nombre, hoy)}."
        return f"Desde {_como_se_dice(f, nombre, hoy)} han pasado {contar(dife, 'día')}, señor."
    if dife == 0:
        return f"Hoy es {_como_se_dice(f, nombre, hoy)}, señor."
    if dife < 0:
        return f"Eso ya pasó, señor: fue hace {contar(-dife, 'día')}, {_como_se_dice(f, nombre, hoy)}."
    return f"Faltan {contar(dife, 'día')} para {_como_se_dice(f, nombre, hoy)}, señor."
