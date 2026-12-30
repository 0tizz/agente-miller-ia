"""MILLER · Texto: la única copia de las funciones que limpian y comparan texto y rutas.

  sin_tildes  «Canción Ñ» -> «cancion n»                     (minúsculas, sin acentos; respeta espacios y signos)
  plano       además junta los espacios y recorta los bordes
  limpio      además quita los signos: solo letras, cifras y espacios
  busqueda    para comparar nombres de canciones: también quita _ . ( ) [ ] { } -
  clave_ruta  la misma ruta escrita de dos formas da la misma clave

Antes cada módulo tenía su copia. No depende de nada de MILLER: cualquiera puede importarlo.
"""
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

_ESPACIOS = re.compile(r"\s+")
_SIGNOS = re.compile(r"[^a-z0-9 ]+")
_SEPARADORES = re.compile(r"[_.()\[\]{}-]+")


def sin_tildes(texto):
    s = str(texto or "").lower()
    if s.isascii():                              # lo más frecuente: no hay nada que quitar
        return s
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


@lru_cache(maxsize=8192)
def _plano(s):
    return _ESPACIOS.sub(" ", sin_tildes(s)).strip()


def plano(texto):
    return _plano(str(texto or ""))


@lru_cache(maxsize=8192)
def _limpio(s):
    return _ESPACIOS.sub(" ", _SIGNOS.sub(" ", sin_tildes(s))).strip()


def limpio(texto):
    return _limpio(str(texto or ""))


@lru_cache(maxsize=4096)
def _busqueda(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", s.casefold()) if not unicodedata.combining(c))
    return " ".join(_SEPARADORES.sub(" ", s).split())


def busqueda(texto):
    return _busqueda(str(texto or ""))


def clave_ruta(ruta):
    try:
        return str(Path(ruta).resolve()).casefold()
    except (OSError, RuntimeError, TypeError):
        return str(ruta).casefold()


def sin_extension(nombre):
    """«Mi canción.mp3» → «Mi canción»."""
    return re.sub(r"\.[A-Za-z0-9]{2,5}$", "", str(nombre or ""))


def limitar(valor, minimo=0.0, maximo=1.0):
    """El número, sin salirse de los topes."""
    return max(minimo, min(maximo, float(valor)))
