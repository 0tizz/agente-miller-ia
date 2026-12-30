"""MILLER · test.probar_nombres_canciones: el corrector de nombres quita lo que sobra de un nombre de canción: «Video Oficial»,
«ofical video», lo que va entre corchetes o paréntesis, códigos y etiquetas como [HD] o prod. Entre paréntesis no queda nada,
salvo la palabra de la versión (sin paréntesis: «Remix») y el invitado (ft.). El nombre no pasa de 70 caracteres.
Sin pantalla ni disco: solo funciones."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from audio.nombres import estandar  # noqa: E402

fallos = 0
CASOS = [
    ("Bad Bunny - Amorfoda (Video Oficial) [HD]", "Bad Bunny - Amorfoda"),
    ("Bad Bunny - Amorfoda (ofical video)", "Bad Bunny - Amorfoda"),
    ("Bad Bunny - Amorfoda ofical video", "Bad Bunny - Amorfoda"),
    ("Bad Bunny - Amorfoda video ofical", "Bad Bunny - Amorfoda"),
    ("Bad Bunny - Amorfoda [Lyrics]", "Bad Bunny - Amorfoda"),
    ("Bad Bunny - Amorfoda (ofical video) [HD] (prod. by X)", "Bad Bunny - Amorfoda"),
    ("Plan B - Es Un Secreto (Video Oficial) (Letra)", "Plan B - Es Un Secreto"),
    ("Metallica_ One (Official Music Video)", "Metallica - One"),
    ("Queen – Bohemian Rhapsody (Official Video) [fJ9rUz8Lk2a]", "Queen - Bohemian Rhapsody"),
    ("Bad Bunny - Amorfoda ft. Fulano (Remix) [4K]", "Bad Bunny - Amorfoda ft. Fulano Remix"),
    ("La Etnnia - Asesino por Naturaleza (El Ataque del Metano)", "La Etnnia - Asesino por Naturaleza"),
    ("Jon Z - 0 Sentimientos (Remix) ft. Baby Rasta", "Jon Z - 0 Sentimientos Remix ft. Baby Rasta"),
    ("Artista - Tema (En vivo en Buenos Aires 1986)", "Artista - Tema En vivo"),
    ("Artista - Tema (Real 2004)", "Artista - Tema"),
]
CASOS_LARGOS = [
    ("Joan Sebastian - Marco Antonio Solís Diego Verdaguer Sus Mejores Exitos Canciones",
     "Joan Sebastian - Marco Antonio Solís Diego Verdaguer Sus Mejores"),
]
for entrada, esperada in CASOS_LARGOS:
    obtenida = estandar(entrada)
    ok = obtenida == esperada and len(obtenida) <= 70
    fallos += not ok
    print(f"  {'OK   ' if ok else 'FALLO'} largo {entrada[:30]!r}... -> {obtenida!r} ({len(obtenida)} caracteres)")
for entrada, _ in CASOS:
    a = estandar(entrada)
    ok = estandar(a) == a
    fallos += not ok
    if not ok:
        print(f"  FALLO no es estable: {entrada!r} -> {a!r} -> {estandar(a)!r}")
print("Estable: aplicar el corrector dos veces da lo mismo")
print("El corrector quita lo que sobra y conserva lo que distingue la versión")
for entrada, esperada in CASOS:
    obtenida = estandar(entrada)
    ok = obtenida == esperada
    fallos += not ok
    print(f"  {'OK   ' if ok else 'FALLO'} {entrada!r} -> {obtenida!r}" + ("" if ok else f" (esperaba {esperada!r})"))
print("RESULTADO:", "OK" if fallos == 0 else f"{fallos} FALLO(S)")
sys.exit(1 if fallos else 0)
