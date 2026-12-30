"""MILLER · Sus propios gustos musicales.

  1. Tiene un «oído» propio (cómo le gusta que suene la música), distinto en cada MILLER y estable.
  2. Opina de cada canción por cómo suena, por lo vivido con el artista y con la canción; lo que hace usted le contagia,
     pero poco. Sin artista también opina (por la canción y su sonido).
  3. Dice por qué: «me gusta lo enérgica que es», «es demasiado lenta para mí»…
  4. Aprende: lo que oye entero y a gusto se hace querer y le afina el oído; lo que usted salta se le hace pesado.
  5. Con el cerebro: «¿te gusta esta canción?», «¿te gusta la canción X?», «¿qué música te gusta?», «¿qué música no te
     gusta?», su favorita, y su respuesta cuando usted marca un «me gusta».
Sin datos reales: yo.json en una carpeta temporal y un reproductor de mentira."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
import time
import types

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_gus_"))
from cerebro.yo import Ser, Yo  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


base = _Path(tempfile.mkdtemp(prefix="gusto_"))
yo = Yo(base / "yo.json")
otro = Yo(base / "otro.json")

print("1. Su oído")
o = yo.oido()
comprobar("un valor entre 0 y 1 por rasgo", set(o) == {"energia", "tempo", "brillo", "dinamica"}
          and all(0.2 <= x <= 0.8 for x in o.values()), str(o))
comprobar("estable: es el mismo cada vez", yo.oido() == o)
comprobar("cada MILLER tiene el suyo", otro.oido() != o)

print("2. Opina por sí mismo")
igual = [o["energia"], o["tempo"], o["brillo"], o["dinamica"]]
lejos = [0.0 if x >= 0.5 else 1.0 for x in igual]          # lo más lejos posible de su oído
medio = [(a + b) / 2 for a, b in zip(igual, lejos)]
comprobar("lo que suena como le gusta, le gusta", yo.afinidad_sonido(igual) == 1.0)
comprobar("lo que suena muy distinto, no", yo.afinidad_sonido(lejos) < 0, str(yo.afinidad_sonido(lejos)))
comprobar("sin analizar el sonido, no juzga el sonido", yo.afinidad_sonido(None) is None)
bien = yo.opinion("", "Canción Uno", igual)
mal = yo.opinion("", "Canción Dos", lejos)
comprobar("sin artista también opina (por la canción y su sonido)", bien["valor"] > 0.3 and mal["valor"] < -0.1,
          f"{bien} {mal}")
comprobar("dice por qué le gusta", (bien["motivo"] or "").endswith("justo como a mí me va"), str(bien))
comprobar("y por qué no", (mal["motivo"] or "").startswith("es demasiado ") and mal["motivo"].endswith("para mí"), str(mal))
suyo = yo.opinion("", "Canción Dos", lejos, {"preferencia_explicita": "me gusta", "terminadas": 5})
comprobar("lo que hace usted le contagia, pero poco: sigue sin gustarle", mal["valor"] < suyo["valor"] < mal["valor"] + 0.45
          and suyo["propio"] == mal["propio"], f"{mal} {suyo}")
comprobar("«propio» es solo lo suyo", bien["propio"] == yo.opinion("", "Canción Uno", igual, {"saltos": 9})["propio"])

print("3. Aprende")
antes = yo.opinion("", "Canción Tres", None)["valor"]
for _ in range(6):
    yo.oir_cancion("Canción Tres", 0.1)
comprobar("lo que oye entero y a gusto se hace querer", yo.opinion("", "Canción Tres", None)["valor"] > antes + 0.3)
comprobar("y entonces su motivo es lo vivido", yo.opinion("", "Canción Tres", None)["motivo"] == "la he disfrutado mucho con usted")
nuevo = [min(1.0, x + 0.15) for x in igual]
energia = yo.oido()["energia"]
yo.oir_cancion("Canción Cuatro", 0.1, nuevo, afinar=0.03)
comprobar("lo que disfruta le afina el oído (poco a poco)", energia < yo.oido()["energia"] < energia + 0.01,
          f"{energia} → {yo.oido()['energia']}")
antes_cinco = yo.opinion("", "Canción Cinco", None)["valor"]   # su inclinación innata (al azar en cada MILLER)
for _ in range(6):
    yo.oir_cancion("Canción Cinco", -0.06)
despues_cinco = yo.opinion("", "Canción Cinco", None)["valor"]
comprobar("lo que usted salta se le hace pesado", despues_cinco < antes_cinco - 0.2 and despues_cinco < 0,
          f"{antes_cinco} → {despues_cinco}")
yo.guardar()
comprobar("y se guarda con su yo", Yo(base / "yo.json").datos.get("canciones", {}).get("canción tres", 0) > 0.3)

print("4. Con el cerebro")
canciones = [_Path(f"/m/{n}.mp3") for n in ("Uno - Brisa", "Dos - Trueno", "Tres - Lluvia", "Cuatro - Niebla")]
rasgos = {"Uno - Brisa": igual, "Dos - Trueno": lejos, "Tres - Lluvia": medio, "Cuatro - Niebla": lejos}


class Rep:
    cancion_actual, reproduciendo, pausado = canciones[0], True, False
    memoria_musical = {"canciones": {}}

    @staticmethod
    def _clave_archivo(r):
        return _Path(r).name

    @staticmethod
    def _metadatos_archivo(r):
        return {"artista_estimado": "desconocido"}

    @staticmethod
    def _rasgos_de(r):
        return rasgos.get(_Path(r).stem)

    @staticmethod
    def obtener_canciones():
        return list(canciones)

    @staticmethod
    def buscar_cancion(nombre):
        return next((c for c in canciones if nombre.lower() in c.stem.lower()), None)


rep = Rep()
ser = Ser(types.SimpleNamespace(comandos=types.SimpleNamespace(reproductor=rep)))
ser.yo = yo
r = ser.gusto_musical("te gusta esta cancion")
comprobar("«¿te gusta esta canción?»: lo que suena, con su motivo", (r.startswith("Brisa me encanta") or
          r.startswith("Sí, Brisa me gusta")) and "justo como a mí me va" in r, r)
r = ser.gusto_musical("te gusta la cancion trueno")
comprobar("«¿te gusta la canción Trueno?»: la nombrada", "Trueno" in r and ("no es de mi estilo" in r or "no me convence" in r)
          and "demasiado" in r, r)
r = ser.gusto_musical("que musica te gusta")
comprobar("«¿qué música te gusta?»: lo que más le gusta y cómo le gusta", r.startswith("Lo que más me gusta de su biblioteca: Brisa")
          and "Me va la música" in r or "Me gusta un poco de todo" in r, r)
r = ser.disgusto_musical()
comprobar("«¿qué música no te gusta?»: las que menos, con respeto", "Trueno" in r and "Pero si a usted le gustan" in r, r)
comprobar("su favorita sale de su gusto propio", ser.favorita_de_miller() == "Uno - Brisa.mp3", str(ser.favorita_de_miller()))
r = ser.opinar_tras_su_gusto(canciones[1], 1)
comprobar("usted marca «me gusta» en una que a él no: lo dice con respeto", r == " A mí no tanto, pero es su música.", r)
r = ser.opinar_tras_su_gusto(canciones[0], 1)
comprobar("y si a él también le gusta, lo dice", r == " A mí también me gusta.", r)
ser._oyendo["desde"] -= 70                            # «sonó» un minuto entero
antes = yo.datos["canciones"].get("uno - brisa", 0.0)
rep.cancion_actual = canciones[2]
ser.lo_que_suena()
comprobar("al terminar una canción que oyó a gusto, le gusta más", yo.datos["canciones"].get("uno - brisa", 0) > antes)

print()
print("RESULTADO: " + ("OK" if not fallos else f"FALLO ({len(fallos)})"))
_sys.exit(1 if fallos else 0)
