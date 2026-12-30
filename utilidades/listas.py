"""MILLER · Listas por voz: pendientes y lista de compras. Se guardan en datos/listas.json, firmadas como el resto.

Los números que oye el usuario son la posición entre los que no están hechos: «marca hecho el 2» marca el segundo
de los que aún faltan, que es el que MILLER acaba de leer.
"""
import re
import time
from pathlib import Path

from utilidades import seguridad
from utilidades.texto import sin_tildes

LISTAS = ("pendientes", "compras")
MAX_ITEMS = 200
VERSION = 1


def nombre_de(texto):
    return "compras" if re.search(r"\bcompras?\b", sin_tildes(texto)) else "pendientes"


class Listas:
    def __init__(self, ruta=None):
        import configuracion
        self.ruta = Path(ruta) if ruta else configuracion.RUTA_DATOS / "listas.json"
        datos = seguridad.leer_json(self.ruta, None)
        listas = datos.get("listas") if isinstance(datos, dict) and VERSION == datos.get("version") else None
        self.listas = {n: list(listas.get(n, [])) if isinstance(listas, dict) else [] for n in LISTAS}

    def _guardar(self):
        seguridad.escribir_json(self.ruta, {"version": VERSION, "listas": self.listas})

    def no_hechos(self, nombre):
        return [i for i in self.listas[nombre] if not i["hecho"]]

    def agregar(self, nombre, texto):
        """True si se añadió; False si la lista está llena; None si el texto estaba vacío."""
        texto = " ".join(str(texto).split()).strip(" .,:;")
        if not texto:
            return None
        if len(self.listas[nombre]) >= MAX_ITEMS:
            return False
        self.listas[nombre].append({"texto": texto[:200], "hecho": False, "creado": time.strftime("%Y-%m-%d %H:%M")})
        self._guardar()
        return True

    def _elegido(self, nombre, numero):
        pendientes = self.no_hechos(nombre)
        if 1 <= numero <= len(pendientes):
            return pendientes[numero - 1]
        return None

    def marcar(self, nombre, numero):
        item = self._elegido(nombre, numero)
        if item is None:
            return None
        item["hecho"] = True
        self._guardar()
        return item

    def quitar(self, nombre, numero):
        item = self._elegido(nombre, numero)
        if item is None:
            return None
        self.listas[nombre] = [i for i in self.listas[nombre] if i is not item]
        self._guardar()
        return item
