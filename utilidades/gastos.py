"""MILLER · Libro de gastos por voz. Lo que usted gasta se guarda solo en este equipo (datos/gastos.json, firmado).

Entiende «gasté 45 mil en almuerzo», «cuarenta y cinco mil en almuerzo» o «dos millones de arriendo». El monto se
toma en pesos y el concepto es lo que sigue a «en», «por», «de» o «para».
"""
import re
from datetime import datetime
from pathlib import Path

from utilidades import seguridad
from utilidades.numeros import multiplos_en_cifras, palabras_a_numeros
from utilidades.periodos import en_periodo
from utilidades.texto import plano

MAX_REGISTROS = 5000
VERSION = 1


def monto_en(texto):
    """El monto de la frase en pesos (entero), o None si no hay ninguno."""
    t = plano(texto)
    t = palabras_a_numeros(multiplos_en_cifras(t), unir_y=True)
    cifras = [int(c) for c in re.findall(r"\d+", t)]
    cifras = [c for c in cifras if c > 0]
    return max(cifras) if cifras else None


def concepto_en(texto):
    """Lo que sigue al monto: «en almuerzo» -> «almuerzo». Si no lo dice, «varios»."""
    t = plano(texto)
    m = re.search(r"\b(?:en|por|de|para)\s+(?:el |la |los |las |un |una )?(.+)$", t)
    concepto = " ".join(m.group(1).split()) if m else ""
    concepto = re.sub(r"\s*\d[\d.,]*\s*(mil|millones?)?$", "", concepto).strip(" .,")
    return concepto[:80] or "varios"


def pesos(n):
    """45000 -> «45.000 pesos»."""
    return f"{int(round(n)):,}".replace(",", ".") + " pesos"


class Gastos:
    def __init__(self, ruta=None):
        import configuracion
        self.ruta = Path(ruta) if ruta else configuracion.RUTA_DATOS / "gastos.json"
        datos = seguridad.leer_json(self.ruta, None)
        registros = datos.get("registros") if isinstance(datos, dict) and datos.get("version") == VERSION else None
        self.registros = [r for r in registros if isinstance(r, dict)] if isinstance(registros, list) else []

    def _guardar(self):
        seguridad.escribir_json(self.ruta, {"version": VERSION, "registros": self.registros})

    def agregar(self, monto, concepto, ahora=None):
        if len(self.registros) >= MAX_REGISTROS:
            return False
        ahora = ahora or datetime.now()
        self.registros.append({"fecha": ahora.strftime("%Y-%m-%d"), "hora": ahora.strftime("%H:%M"),
                               "monto": int(monto), "concepto": str(concepto)[:80]})
        self._guardar()
        return True

    def total(self, periodo, hoy=None):
        """(total, cuántos gastos) del periodo."""
        hoy = hoy or datetime.now().date()
        if isinstance(hoy, datetime):
            hoy = hoy.date()
        dentro = [r for r in self.registros if en_periodo(r.get("fecha"), periodo, hoy)]
        return sum(int(r.get("monto") or 0) for r in dentro), len(dentro)

    def borrar_ultimo(self):
        if not self.registros:
            return None
        registro = self.registros.pop()
        self._guardar()
        return registro

