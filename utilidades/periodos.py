"""MILLER · Periodos para las cuentas: hoy, esta semana, este mes o en total. Sin internet: usa el reloj del equipo.

Lo usan el libro de gastos y las estadísticas de escucha. Las fechas se guardan como «AAAA-MM-DD».
"""
import re
from datetime import datetime

from utilidades.texto import sin_tildes

NOMBRES = {"hoy": "hoy", "semana": "esta semana", "mes": "este mes", "total": "en total"}


def periodo_de(texto, defecto="hoy"):
    """Lee el periodo de una frase («esta semana», «este mes», «en total»…). Sin nada claro, usa el defecto."""
    t = sin_tildes(texto)
    if re.search(r"\b(en total|total|siempre|hasta ahora|de todo el tiempo)\b", t):
        return "total"
    if re.search(r"\bsemana\b|\bsemanal\b", t):
        return "semana"
    if re.search(r"\bmes\b|\bmensual\b", t):
        return "mes"
    if re.search(r"\bhoy\b", t):
        return "hoy"
    return defecto


def fecha_de_clave(clave):
    """«2026-12-30» o «2026-12-30T12:00:00» -> date. Si no es una fecha, None."""
    try:
        return datetime.strptime(str(clave)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def en_periodo(clave, periodo, hoy):
    """¿La fecha de la clave cae dentro del periodo? «hoy» es un date."""
    f = fecha_de_clave(clave)
    if f is None:
        return False
    dias = (hoy - f).days
    if periodo == "hoy":
        return dias == 0
    if periodo == "semana":
        return 0 <= dias < 7
    if periodo == "mes":
        return (f.year, f.month) == (hoy.year, hoy.month)
    return True


def contar(n, singular, plural=None):
    """«1 día», «12 días», «1 canción», «3 canciones»."""
    return f"{n} {singular if n == 1 else (plural or singular + 's')}"
