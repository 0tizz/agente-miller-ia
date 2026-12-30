"""MILLER · Contraseñas seguras, hechas aquí y sin internet.

La contraseña nunca se guarda y nunca se dice en voz alta: va directo al portapapeles del sistema (clip en Windows,
pbcopy en macOS, wl-copy, xclip o xsel en Linux; ver utilidades/plataforma.py). Si no se puede copiar, no se muestra.
"""
import secrets
import string

from utilidades import plataforma

MINIMO, MAXIMO, PREDETERMINADA = 8, 64, 16
SIMBOLOS = "!#$%&*+-=?@_"


def generar(longitud=PREDETERMINADA):
    """Una contraseña con minúsculas, mayúsculas, cifras y símbolos, con criterio criptográfico (secrets)."""
    longitud = max(MINIMO, min(MAXIMO, int(longitud)))
    grupos = [string.ascii_lowercase, string.ascii_uppercase, string.digits, SIMBOLOS]
    caracteres = [secrets.choice(grupo) for grupo in grupos]
    todos = "".join(grupos)
    caracteres += [secrets.choice(todos) for _ in range(longitud - len(caracteres))]
    secrets.SystemRandom().shuffle(caracteres)
    return "".join(caracteres)


def copiar(texto):
    """True si quedó en el portapapeles del sistema."""
    return plataforma.copiar_portapapeles(texto)


def que_falta():
    """Qué instalar para poder copiar («xclip», «wl-clipboard»…), o "" si ya se puede."""
    return plataforma.que_falta_para_portapapeles()
