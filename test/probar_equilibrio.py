"""MILLER · Prueba de sus necesidades, pensamientos, humor, gusto musical, mirada y nubes; y de la corrección de palabras y rutinas."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import random
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from utilidades import seguridad
fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


base = Path(tempfile.mkdtemp())
seguridad.DIR_SEGURIDAD = base / "seguridad"
seguridad._clave = None
from cerebro.emociones import Emociones
from cerebro.lenguaje import CHISTES, Humor
from cerebro.necesidades import CALMARSE, IDEAS, NECESIDADES, Necesidades, bienestar
from cerebro.yo import Yo


def pasar(n, horas, paso=30.0):
    """Deja correr el tiempo sin esperar."""
    t = n._ultimo_tick
    for _ in range(int(horas * 3600 / paso)):
        t += paso
        n.tick(t)
    return t


print("1. Las necesidades van a ritmo de horas y cada cosa llena lo suyo")
n = Necesidades(None)
pasar(n, 1)
comprobar(all(v > 0.55 for v in n.niveles.values()), f"en una hora casi no cambia ({n.niveles})")
pasar(n, 5)
comprobar(n.niveles["compania"] < 0.2 and n.niveles["tranquilidad"] > 0.7, "tras horas solo echa de menos hablar, pero sigue tranquilo")
comprobar(all(v >= 0.05 for v in n.niveles.values()), "nunca llega a cero")
antes = dict(n.niveles)
n.experiencia("EMOCION", "como te sientes")
comprobar(n.niveles["compania"] > antes["compania"] + 0.1, "que le pregunten cómo está le da compañía")
n.experiencia("PREGUNTA_INTERNET", "que es un volcan")
comprobar(n.niveles["curiosidad"] > antes["curiosidad"] + 0.1, "una pregunta nueva alimenta su curiosidad")
antes = dict(n.niveles)
n.resultado("HORA", True)
comprobar(n.niveles["utilidad"] > antes["utilidad"], "que algo salga bien le hace sentirse útil")
n.resultado("ABRIR_ARCHIVO", False)
comprobar(n.niveles["tranquilidad"] < antes["tranquilidad"], "un fallo le quita tranquilidad")
r = Necesidades(None)
r.niveles["compania"] = 0.2
ganado = []
for _ in range(4):
    v = r.niveles["compania"]
    r.experiencia("SALUDO", "hola")
    ganado.append(r.niveles["compania"] - v)
comprobar(ganado[3] < 0.6 * ganado[0], f"lo repetido llena cada vez menos ({ganado[0]:.3f} -> {ganado[3]:.3f})")

print("2. Carácter, prioridades y relación")
social, reservado = Necesidades(None), Necesidades(None)
social.fuente_rasgos, reservado.fuente_rasgos = (lambda: {"sociabilidad": 0.85}), (lambda: {"sociabilidad": 0.15})
pasar(social, 3), pasar(reservado, 3)
comprobar(social.niveles["compania"] < reservado.niveles["compania"] - 0.1, "el sociable echa de menos hablar antes")
c = Necesidades(None)
c.niveles.update(curiosidad=0.1, descanso=0.7)
descansado = c.urgencia("curiosidad")
c.niveles["descanso"] = 0.1
comprobar(c.urgencia("curiosidad") < 0.6 * descansado, "cansado, lo demás le importa menos")
antes = c.cercania
for _ in range(10):
    c.experiencia("ELOGIO", "muy bien hecho")
comprobar(0 < c.cercania - antes < 0.15, f"la confianza crece, pero despacio ({antes:.2f} -> {c.cercania:.2f})")
comprobar(bienestar(dict.fromkeys(NECESIDADES, 0.7)) > bienestar({**dict.fromkeys(NECESIDADES, 0.9), "compania": 0.05}), "con una carencia fuerte no está bien")

print("3. Equilibrio de emociones y de pensamientos")
emociones = Emociones(None)
e = Necesidades(None)
e._obtener_emociones = lambda: emociones
emociones.intensidad["frustracion"] = 0.8
comprobar(e.regular(0.0) is None and e.regular(100.0) is None, "un enfado reciente lo vive, no lo tapa")
comprobar(e.regular(200.0) == "frustracion" and emociones.intensidad["frustracion"] < 0.7, "si le dura, se calma él solo")
comprobar(e.pensamiento == CALMARSE["frustracion"], f"y piensa cómo ({e.pensamiento})")
t = 200.0
while emociones.intensidad["frustracion"] >= 0.35:
    t += 200
    e.regular(t)
aplomo = e.aplomo
e.regular(t + 10)
comprobar(e.aplomo > aplomo, "salir de ello le da aplomo")
x = Necesidades(None, azar=random.Random(4))
x.niveles.update(compania=0.05, tranquilidad=0.1, disfrute=0.1)
x.tick(x._ultimo_tick + 1)
malas = {i for lista in IDEAS.values() for i in lista}
racha = mayor = 0
vistas, t = set(), 0.0
for _ in range(200):
    t += 61
    x.pensar(t)
    vistas.add(x.pensamiento)
    racha = racha + 1 if x.pensamiento in malas else 0
    mayor = max(mayor, racha)
comprobar(vistas & malas and vistas - malas, "piensa en lo que le falta, y también en otras cosas")
comprobar(mayor <= 3, f"no se queda dando vueltas a lo malo (racha más larga: {mayor})")
x.niveles.update(compania=0.05, tranquilidad=0.8)
avisos = x.revisar(0.0)
comprobar(any(a[0] == "falta_compania" for a in avisos) and not x.revisar(600.0), "lo siente, sin repetirlo cada poco")
comprobar(all(emociones.registrar_evento(tipo) is None for tipo, _, _ in avisos), "y llega a sus emociones")

print("4. Lo cuenta como una persona")
textos = []
for niveles in ({}, {"compania": 0.1}, {"compania": 0.1, "disfrute": 0.1, "curiosidad": 0.15}, {"descanso": 0.1, "utilidad": 0.2}):
    d = Necesidades(None)
    d.niveles.update(niveles)
    textos += [d.describir() for _ in range(6)]
comprobar(all("%" not in t and not any(p in t.lower() for p in ("oráculo", "placer", "círculo", "nivel")) for t in textos), "sin porcentajes ni palabras de máquina")
comprobar(len(set(textos)) >= 10, f"no dice siempre lo mismo ({len(set(textos))} formas)")
for t in textos[::5]:
    print("        ·", t)
d = Necesidades(None)
d.foco, d.niveles["compania"] = "compania", 0.05
comprobar(d.deseo_de_hablar()[0] == "compania" and d.factor_iniciativa() < 0.9, "si lo echa de menos, tiene más ganas de pedir la palabra")

print("5. Se guarda, y el tiempo cerrado también cuenta")
ruta = base / "equilibrio.json"
g = Necesidades(ruta)
g.niveles.update(compania=0.8)
g.cercania = 0.62
g.guardar()
g2 = Necesidades(ruta)
comprobar(abs(g2.niveles["compania"] - 0.8) < 0.01 and g2.cercania == 0.62, "recuerda cómo estaba")
from utilidades import seguridad
datos = seguridad.leer_json(ruta)
datos["visto"] = (datetime.now() - timedelta(days=3)).isoformat(timespec="seconds")
seguridad.escribir_json(ruta, datos)
g3 = Necesidades(ruta)
comprobar(g3.ausencia > 70 and 0.25 < g3.niveles["compania"] < 0.6, f"tres días cerrado: lo ha echado de menos ({g3.niveles['compania']:.2f})")
seguridad.escribir_json(base / "viejo.json", {"version": 2, "niveles": {"placer": 0.1, "oraculo": 0.9, "vinculo": 0.0}})
v2 = Necesidades(base / "viejo.json")
comprobar(v2.niveles["curiosidad"] > 0.7 and 0.3 < v2.niveles["compania"] < 0.4, "lo que sentía con el sistema anterior se conserva")

print("5b. Sentido del humor")
h = Humor(azar=random.Random(1))
h.datos["gracia"] = 1.0
dichos = [h.comentario("REPRODUCIR_CANCION", "Suena One.", 0.8, 0.9, 0.8, ahora=k * 60.0) for k in range(200)]
veces = sum(bool(x) for x in dichos)
comprobar(5 <= veces <= 34, f"bromea de vez en cuando, no siempre ({veces} de 200)")
comprobar(not any(h.comentario("REPRODUCIR_CANCION", r, a, 1, 1, ahora=1e6 + k * 1e4) for k, (r, a) in
                  enumerate((("No encuentro esa canción.", 0.9), ("¿Cuál quiere?", 0.9), ("Suena One.", -1.0)) * 20)),
          "nunca encima de un error, una pregunta o un mal momento")
comprobar(len({h.chiste() for _ in CHISTES}) == len(CHISTES), "no repite chiste hasta contarlos todos")
gracia = h.datos["gracia"]
h.permitir(False)
comprobar(not any(h.comentario("REPRODUCIR_CANCION", "Suena One.", 1, 1, 1, ahora=2e7 + k * 1e4) for k in range(50)) and h.datos["gracia"] < gracia,
          "si le dice que sin bromas, se calla")

print("5c. Su gusto musical")
yo = Yo(base / "yo.json")
gustos = [yo.gusto_por(f"artista {i}") for i in range(60)]
comprobar(min(gustos) < -0.1 and max(gustos) > 0.1 and max(map(abs, gustos)) <= 0.21, "nace con inclinaciones propias, suaves")
artista = "artista 1"
nada = yo.gusto_por(artista)
comprobar(yo.gusto_por(artista, {"terminadas": 9}) > nada + 0.15 > yo.gusto_por(artista, {"saltos": 9}) + 0.3,
          "le contagia si usted la deja sonar o la salta (pero su gusto es suyo)")
for _ in range(20):
    yo.oir(artista, 0.1)
comprobar(yo.gusto_por(artista) > nada + 0.4, "lo que oye a gusto se hace querer")
comprobar(yo.gusto_por("artista 2", {"preferencia_explicita": "me gusta"}) > yo.gusto_por("artista 2") + 0.15,
          "y le influye lo que usted le dice")
comprobar(yo.gusto_por("desconocido") == 0.0, "sin artista ni canción, no opina")
comprobar(yo.gusto_por("desconocido", cancion="Flaca") != 0.0, "sin artista, opina por la canción")

from cerebro.cerebro import Cerebro
val = Cerebro.__new__(Cerebro)
casos = {"muy bien miller": "ELOGIO", "te felicito": "ELOGIO", "gracias por todo": "ELOGIO",
         "lo hiciste mal": "REPROCHE", "eres un inutil": "REPROCHE", "muy bien pon musica": None}
comprobar(all(Cerebro.detectar_valoracion(val, t) == e for t, e in casos.items()),
          "reconoce felicitaciones y regaños (y no confunde «muy bien, pon música»)")
val.iniciativa = val.activador = None
for frase, esperada in (("cuentame un chiste", "CHISTE"), ("jajaja", "RISA"), ("no hagas bromas", "BROMAS_NO"), ("en que piensas", "PENSAMIENTO"),
                        ("te gusta esta cancion", "GUSTO_MUSICAL"), ("que musica te gusta", "GUSTO_MUSICAL"), ("que necesitas", "EQUILIBRIO"),
                        ("como estan tus necesidades", "EQUILIBRIO"), ("me gusta esta cancion", "ME_GUSTA_CANCION"),
                        ("miller me encanta este tema", "ME_GUSTA_CANCION"), ("esta cancion me gusta mucho", "ME_GUSTA_CANCION"),
                        ("no me gusta esta cancion", "NO_ME_GUSTA_CANCION"), ("miller ya no me gusta esta cancion", "NO_ME_GUSTA_CANCION"),
                        ("quita el me gusta", "QUITAR_GUSTO"), ("que canciones me gustan", "LISTAR_FAVORITAS"),
                        ("pon las canciones que me gustan", "PONER_FAVORITAS"), ("no me gusta esta cancion pon otra", "SIGUIENTE_CANCION")):
    obtenida = val.detectar_intencion(frase)
    comprobar(obtenida == esperada, f"«{frase}» -> {obtenida}")

print("6. Corrección de palabras mal oídas")
from cerebro.cerebro import _vocabulario
from cerebro.entendimiento import Corrector
from cerebro.memoria import Rutinas
corrector = Corrector(frases=_vocabulario())
comprobar(corrector.corregir("reprodusir musica") == "reproducir musica", "«reprodusir» -> «reproducir»")
comprobar(corrector.corregir("sube el volumem") == "sube el volumen", "«volumem» -> «volumen»")
comprobar(corrector.corregir("hola que tal") == "hola que tal", "lo que ya es correcto no se toca")
inicio = time.perf_counter()
for _ in range(2000):
    corrector.corregir("reprodusir musica")
comprobar(time.perf_counter() - inicio < 0.5, "la corrección repetida sale de la caché")

print("7. Rutinas: misma orden, misma hora, 3 días")
ahora = datetime(2026, 11, 7, 20, 15)
historial = [{"fecha": (ahora - timedelta(days=d)).replace(minute=5).isoformat(), "entrada": "pon musica",
              "intencion": "REPRODUCIR_MUSICA", "ok": True} for d in (1, 2, 3)]
historial.append({"fecha": (ahora - timedelta(days=1)).isoformat(), "entrada": "que hora es", "intencion": "HORA", "ok": True})
rutinas = Rutinas()
encontradas = rutinas.para_ahora(historial, ahora)
comprobar(len(encontradas) == 1 and encontradas[0]["frase"] == "pon musica", "detecta «pon musica» a las 20 h")
historial.append({"fecha": ahora.isoformat(), "entrada": "pon musica", "intencion": "REPRODUCIR_MUSICA", "ok": True})
comprobar(rutinas.para_ahora(historial, ahora) == [], "si hoy ya se hizo, no la ofrece")
comprobar(rutinas.para_ahora(historial, ahora.replace(hour=9)) == [], "a otra hora no la ofrece")

print("8. La esencia: mirada libre y nubes")
from interfaz import esencia
from interfaz.esencia import ME_GUSTA, NO_ME_VA, Atencion, color_del_yo


def miradas(estado, energia=0.6, segundos=600):
    """Parte del tiempo que sigue a un ratón que no para."""
    at, mira = Atencion(random.Random(7)), 0
    for k in range(segundos * 10):
        mira += at.mirar(k / 10, (0.5, 0.2), True, estado, energia) is not None
    return mira / (segundos * 10)


curioso = miradas({"emocion": "curiosidad", "rasgos": {"curiosidad": 0.85}})
apagado = miradas({"emocion": "tristeza", "rasgos": {"curiosidad": 0.2}}, 0.2)
comprobar(0.10 < curioso < 0.65, f"aunque el ratón no pare, no siempre lo mira ({curioso:.0%} del tiempo)")
comprobar(apagado < 0.6 * curioso, f"desanimado le interesa menos ({apagado:.0%})")
comprobar(Atencion().mirar(0.0, None, True, {}) is None, "si está lejos, no lo busca")
comprobar(color_del_yo(None, "#12604c") is None and color_del_yo({"nombre": "One", "gusto": 0.1}, "#12604c") is None,
          "sin música, o si le da igual, no hay nube")
comprobar(color_del_yo({"nombre": "One", "gusto": 0.7}, "#12604c") in ME_GUSTA, "si le gusta, viva")
comprobar(color_del_yo({"nombre": "One", "gusto": -0.7}, "#12604c") in NO_ME_VA, "si no va con él, apagada")
comprobar(esencia.VentanaEsencia(None, 330, alto_panel=0)._musica() is None, "la ventana funciona sin cerebro")

print("\nRESULTADO:", "TODO CORRECTO" if not fallos else f"{len(fallos)} FALLO(S)")
_sys.exit(1 if fallos else 0)
