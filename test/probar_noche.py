"""MILLER · test.probar_noche: la vigilia nocturna, el estudio con su bitácora, el repaso de la mañana y el despertar
al compás del timbre. No toca datos reales: todo va a carpetas temporales, con un reproductor y un pygame de mentira."""
import os
import sys
import tempfile
import threading
import time
import types
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ["MILLER_DIR_SEGURIDAD"] = tempfile.mkdtemp(prefix="msec_noche_")

from cerebro.cerebro import Cerebro  # noqa: E402
from cerebro.descanso import Descanso, clasificar_respuesta  # noqa: E402
from cerebro.estudio import Estudio, dia_logico, ventana_del_dia  # noqa: E402
from cerebro.memoria import Memoria  # noqa: E402
from cerebro.yo import Yo  # noqa: E402
from utilidades import alarmas, purga, rutina  # noqa: E402

fallos = 0


def comprobar(nombre, condicion, detalle=""):
    global fallos
    fallos += not condicion
    print(f"  {'OK   ' if condicion else 'FALLO'} {nombre} {'' if condicion else detalle}")


class Reproductor:
    """Lo justo de audio/reproductor.py para la vigilia."""

    def __init__(self, volumen=0.6, sonando=True, dias_con_musica=None):
        self.volumen, self.sonando, self.pausas, self.cambios = volumen, sonando, 0, []
        self.dias_con_musica = dias_con_musica           # None: todos los días tuvieron música
        self.memoria_musical = {}

    def esta_reproduciendo(self):
        return self.sonando

    def establecer_volumen(self, v):
        self.volumen = v
        self.cambios.append(round(v, 4))
        return True

    def pausar(self):
        self.sonando = False
        self.pausas += 1
        return True

    def resumen_dia(self, dia):
        if self.dias_con_musica is not None and dia not in self.dias_con_musica:
            return None
        return {"reproducciones": 12, "minutos": 47, "saltos": 2, "top": ["Cancion A", "Cancion B"]}

    def acierto_red(self, cual="red"):
        return (78, 40)


class EstudioFalso:
    def __init__(self):
        self.estudios, self.repasos, self.textos = 0, 0, []

    def estudiar(self, segundos, parar, nocturno=True, dia=None, solo_si_hay=False):
        self.estudios += 1
        return {"dia": "2026-12-22", "importante": ["algo"]}

    def repasar(self):
        self.repasos += 1

    def informar(self, texto):
        self.textos.append(texto)


class Reloj:
    def __init__(self, momento):
        self.momento, self.mono = momento, 1000.0

    def pasar(self, segundos):
        self.momento += timedelta(seconds=segundos)
        self.mono += segundos

    def ahora(self):
        return self.momento

    def monotonico(self):
        return self.mono


def nueva_vigilia(reproductor, momento=datetime(2026, 12, 22, 23, 0), estudio=None, preguntas=2):
    reloj = Reloj(momento)
    cerebro = types.SimpleNamespace(comandos=types.SimpleNamespace(reproductor=reproductor),
                                    detectar_intencion=lambda t: "DESCONOCIDA")
    d = Descanso(cerebro, estudio or EstudioFalso(), sin_senales_min=30, sin_musica_min=45, preguntas=preguntas,
                 espera_respuesta_s=45, bajada_min=8, estudio_min=0, reloj=reloj.ahora, monotonico=reloj.monotonico)
    return d, reloj


def avanzar(d, reloj, segundos, paso=5):
    for _ in range(int(segundos / paso)):
        reloj.pasar(paso)
        d.tick()


def esperar_estado(d, estado, limite=3.0):
    fin = time.monotonic() + limite
    while d.estado != estado and time.monotonic() < fin:
        time.sleep(0.02)
    return d.estado == estado


print("1. La noche: preguntas, bajada de la música y pausa")
rep = Reproductor(0.6)
d, reloj = nueva_vigilia(rep)
comprobar("las 11 p. m. son de noche", d.es_noche(datetime(2026, 12, 22, 23, 0)))
comprobar("las 3 a. m. también", d.es_noche(datetime(2026, 12, 23, 3, 0)))
comprobar("las 7 a. m. no", not d.es_noche(datetime(2026, 12, 23, 7, 0)))
avanzar(d, reloj, 29 * 60)
comprobar("antes de 30 min no pregunta", not d.hay_pregunta() and d.estado == "despierto")
avanzar(d, reloj, 90)
comprobar("a los 30 min sin señales quiere preguntar", d.hay_pregunta() and d.estado == "preguntando")
p1 = d.tomar_pregunta()
comprobar("primera pregunta: ¿sigue despierto?", p1 == "¿Sigue despierto, señor?", str(p1))
comprobar("ya espera respuesta", d.esperando_respuesta())
avanzar(d, reloj, 50)
p2 = d.tomar_pregunta()
comprobar("sin respuesta, segunda pregunta que avisa", p2 and "bajaré la música" in p2, str(p2))
avanzar(d, reloj, 50)
comprobar("sin respuesta otra vez: baja la música", d.estado == "bajando", d.estado)
avanzar(d, reloj, 4 * 60)
comprobar("a mitad de la bajada el volumen ya bajó", 0.02 < rep.volumen < 0.6, str(rep.volumen))
comprobar("baja poco a poco, nunca sube", rep.cambios == sorted(rep.cambios, reverse=True) and len(rep.cambios) >= 10,
          str(rep.cambios[:6]))
avanzar(d, reloj, 5 * 60)
comprobar("al terminar la bajada la música queda en pausa", rep.pausas == 1 and not rep.sonando)
comprobar("y el volumen vuelve a lo de antes para la próxima vez", abs(rep.volumen - 0.6) < 1e-9, str(rep.volumen))
comprobar("después estudia y queda en reposo", esperar_estado(d, "reposo"), d.estado)
comprobar("el estudio se hizo una vez", d.estudio.estudios == 1)
comprobar("en reposo MILLER no pide la palabra", d.en_reposo())

print("2. Respuestas y señales suyas")
rep = Reproductor(0.5)
d, reloj = nueva_vigilia(rep)
avanzar(d, reloj, 31 * 60)
d.tomar_pregunta()
r = d.responder("sí, sigo despierto")
comprobar("«sí, sigo despierto» lo deja despierto", d.estado == "despierto" and "Sigo con la música" in (r or ""), str(r))
avanzar(d, reloj, 20 * 60)
comprobar("y la cuenta vuelve a empezar", not d.hay_pregunta())
avanzar(d, reloj, 11 * 60)
d.tomar_pregunta()
r = d.responder("no")
comprobar("«no» empieza a bajar la música", d.estado == "bajando" and "Que descanse" in (r or ""), str(r))
avanzar(d, reloj, 3 * 60)
bajado = rep.volumen
d.actividad("orden")
comprobar("una orden suya mientras baja: recupera el volumen", d.estado == "despierto" and abs(rep.volumen - 0.5) < 1e-9
          and bajado < 0.5, f"{bajado} -> {rep.volumen}")
comprobar("una frase cualquiera no es respuesta", clasificar_respuesta("la la la amor mio") is None)
comprobar("«aquí estoy» es despierto", clasificar_respuesta("miller aqui estoy") == "despierto")
comprobar("«buenas noches» es irse a dormir", clasificar_respuesta("buenas noches") == "dormir")
comprobar("«no estoy dormido» es despierto", clasificar_respuesta("no estoy dormido") == "despierto")
d2, _ = nueva_vigilia(Reproductor())
d2.cerebro.detectar_intencion = lambda t: "SIGUIENTE_CANCION"
d2.estado, d2._preguntas_hechas = "preguntando", 1
comprobar("si la respuesta trae una orden, la orden se cumple aparte", d2.responder("si pon la siguiente") is None)

print("3. Sin música no pregunta: le da por dormido en silencio")
rep = Reproductor(0.5, sonando=False)
estudio = EstudioFalso()
d, reloj = nueva_vigilia(rep, estudio=estudio)
avanzar(d, reloj, 44 * 60)
comprobar("antes de 45 min sigue despierto", d.estado == "despierto")
avanzar(d, reloj, 2 * 60)
comprobar("ninguna pregunta en voz alta", not d.hay_pregunta())
comprobar("a los 45 min estudia", esperar_estado(d, "reposo"), d.estado)
d.actividad("orden")
time.sleep(0.1)
comprobar("al despertar repasa la bitácora", estudio.repasos == 1 and d.estado == "despierto")
d, reloj = nueva_vigilia(Reproductor(0.5, sonando=False), momento=datetime(2026, 12, 22, 15, 0))
avanzar(d, reloj, 120 * 60, paso=30)
comprobar("de día no pasa nada", d.estado == "despierto")

print("4. La ventana es una señal y «me voy a dormir» no pregunta")
rep = Reproductor(0.7)
d, reloj = nueva_vigilia(rep)
toque = {"t": 0.0}
d.agregar_fuente(lambda: toque["t"])
avanzar(d, reloj, 20 * 60)
toque["t"] = reloj.mono
avanzar(d, reloj, 15 * 60)
comprobar("un clic en la ventana reinicia la cuenta", not d.hay_pregunta(), d.estado)
r = d.a_dormir("orden")
comprobar("«me voy a dormir» baja la música sin preguntar", d.estado == "bajando" and "8 minutos" in r, r)
d, reloj = nueva_vigilia(Reproductor(0.5))
avanzar(d, reloj, 31 * 60)
avanzar(d, reloj, 50)
avanzar(d, reloj, 50)
avanzar(d, reloj, 50)
comprobar("si nadie puede hacer la pregunta (sin voz), sigue igual y baja", d.estado == "bajando", d.estado)
d.detener()
comprobar("al cerrar MILLER mientras baja, el volumen vuelve", abs(d._reproductor().volumen - 0.5) < 1e-9)

print("5. El estudio y la bitácora")
carpeta = Path(tempfile.mkdtemp(prefix="noche_"))
c = object.__new__(Cerebro)
c.memoria = Memoria(carpeta / "memoria.json")
c.comandos = types.SimpleNamespace(reproductor=Reproductor(dias_con_musica={dia_logico()}))
for _ in range(5):
    c.memoria.aprender("sube el volumen", "SUBIR_VOLUMEN", "Volumen al 60 %.")
for _ in range(3):
    c.memoria.aprender("que hora es", "HORA", "Son las 9:00 p. m.")
for _ in range(2):
    c.memoria.aprender("subele un poquito", "DESCONOCIDA", "No identifico la orden.")
c.memoria.aprender("blablabla cosa rara", "DESCONOCIDA", "No identifico la orden.")
c.memoria.aprender("blablabla cosa rara", "DESCONOCIDA", "No identifico la orden.")
c.memoria.aprender("abre spotify", "ABRIR_APLICACION", "Negativo. No encontré spotify.")
c.memoria.aprender("abre spotify", "ABRIR_APLICACION", "Negativo. No encontré spotify.")
viejo = (datetime.now() - timedelta(days=20)).isoformat()
c.memoria.memoria.append({"id": 1, "contenido": "el cajon azul esta en la cocina", "categoria": "general", "fecha": viejo,
                          "importancia": 1.0, "frecuencia": 0, "ultimo_acceso": viejo})
c.memoria.guardar_recuerdo("la llave del carro esta en el cajon azul")
c.ser.yo = Yo(carpeta / "yo.json")
e = Estudio(c, carpeta / "bitacora.json")
textos = []
e.al_informar = textos.append
inicio = time.monotonic()
b = e.estudiar(segundos=0.7, parar=threading.Event(), nocturno=True)
tardo = time.monotonic() - inicio
comprobar("el estudio dura el rato que se le da", 0.6 <= tardo < 5, f"{tardo:.2f} s")
comprobar("cuenta las órdenes del día", b["ordenes"]["total"] == 14 and b["ordenes"]["bien"] == 8, str(b["ordenes"]))
ne = {x["frase"]: x for x in b["no_entendidas"]}
comprobar("vuelve a pensar lo que no entendió", (ne.get("subele un poquito") or {}).get("propuesta", {}).get("intencion")
          == "SUBIR_VOLUMEN", str(ne.get("subele un poquito")))
comprobar("lo que sigue sin sentido queda sin propuesta", ne.get("blablabla cosa rara", {}).get("propuesta") is None)
comprobar("anota los fallos repetidos", any(x["intencion"] == "ABRIR_APLICACION" and x["veces"] == 2 for x in b["errores"]))
comprobar("ve el recuerdo nuevo", b["recuerdos"]["total_nuevos"] == 1)
comprobar("y con qué se relaciona", b["recuerdos"]["conexiones"]
          and b["recuerdos"]["conexiones"][0][1] == "el cajon azul esta en la cocina", str(b["recuerdos"]["conexiones"]))
comprobar("lo que se relaciona pasa a la memoria de largo plazo",
          b["recuerdos"].get("largo_plazo") == ["la llave del carro esta en el cajon azul"], str(b["recuerdos"].get("largo_plazo")))
comprobar("con la importancia protegida contra el olvido",
          any(r.get("largo_plazo") and float(r.get("importancia", 0)) >= 1.5 for r in c.memoria.memoria
              if r.get("contenido") == "la llave del carro esta en el cajon azul"))
comprobar("la música del día", b["musica"]["reproducciones"] == 12 and b["musica"]["top"][0] == "Cancion A")
comprobar("lo más importante: entre 1 y 4 cosas", 1 <= len(b["importante"]) <= 4, str(b["importante"]))
comprobar("lo más importante empieza por lo que entendió por fin", b["importante"][0].startswith("Entendí por fin"),
          str(b["importante"]))
comprobar("de noche el yo también estudia", "creencias" in b)
comprobar("el yo lo apunta entre sus recuerdos", any("estudié lo del día" in r["texto"] for r in c.ser.yo.datos["recuerdos"]))
comprobar("se guarda firmada", (carpeta / "bitacora.json").exists())
comprobar("no hay versión de texto: es interna", not (carpeta / "bitacora.txt").exists())
comprobar("la bitácora del día se encuentra", e.bitacora(dia_logico())["dia"] == dia_logico().isoformat())

print("6. El repaso de la mañana ajusta lo que corresponde")
manana = dia_logico() + timedelta(days=1)
importancia_antes = next(r for r in c.memoria.memoria if "cocina" in r["contenido"])["importancia"]
repaso = e.repasar(hoy=manana)
comprobar("repasa la bitácora de ayer", repaso and repaso["dia"] == dia_logico().isoformat(), str(repaso))
comprobar("aprende la frase que entendió (orden segura)", c.memoria.alias_para("subele un poquito") is not None)
comprobar("el ajuste queda dicho", any("subele un poquito" in a for a in repaso["ajustes"]), str(repaso["ajustes"]))
comprobar("refuerza los recuerdos que se relacionan",
          next(r for r in c.memoria.memoria if "cocina" in r["contenido"])["importancia"] > importancia_antes)
comprobar("no lo repasa dos veces", e.repasar(hoy=manana) is None)
comprobar("el repaso queda en la bitácora", e.bitacora(dia_logico()).get("repaso"))
comprobar("y en el yo", any("repasé la bitácora" in r["texto"] for r in c.ser.yo.datos["recuerdos"]))
comprobar("el día de antes de las 5 a. m. es el de ayer", dia_logico(datetime(2026, 12, 23, 3, 0)).isoformat() == "2026-12-22")
inicio_dia, fin_dia = ventana_del_dia(dia_logico(datetime(2026, 12, 23, 3, 0)))
comprobar("el día va de 5 a 5", inicio_dia == datetime(2026, 12, 22, 5, 0) and fin_dia == datetime(2026, 12, 23, 5, 0))
peligrosa = {"no_entendidas": [{"frase": "arregla eso", "veces": 3, "propuesta": {
    "orden": "repara la biblioteca", "intencion": "REPARAR_BIBLIOTECA", "via": "significado", "certeza": "segura"}}]}
e._ajustar(peligrosa)
comprobar("nunca aprende sola una orden que toca archivos", c.memoria.alias_para("arregla eso") is None)
e2 = Estudio(c, carpeta / "vacia.json")
e2.estudiar(0, None, nocturno=False, dia=dia_logico() - timedelta(days=40), solo_si_hay=True)
comprobar("un día sin nada no escribe bitácora al cerrar", not (carpeta / "vacia.json").exists())
comprobar("la purga se lleva la bitácora con los recuerdos", any("bitacora" in a for c_, _t, a in purga.GRUPOS
                                                                for a in a if c_ == "recuerdos"))

print("7. Las órdenes de la noche")
o = object.__new__(Cerebro)
for frase, intencion in (("miller me voy a dormir", "DORMIR"), ("activa el modo noche", "DORMIR"),
                         ("lee la bitácora", "DESCONOCIDA"), ("haz la bitácora", "DESCONOCIDA"),
                         ("qué has aprendido", "RESUMEN_APRENDIZAJE"),
                         ("buenas noches", "SALUDO"), ("pon música", "REPRODUCIR_MUSICA")):
    comprobar(f"«{frase}» -> {intencion}", o.detectar_intencion(frase) == intencion, o.detectar_intencion(frase))

print("8. El despertar al compás del timbre")
registro = []


class Canal:
    def set_volume(self, v):
        registro.append(("volumen", round(v, 3)))

    def fadeout(self, ms):
        registro.append(("fundido", ms))

    def stop(self):
        registro.append(("stop",))


class Sonido:
    def __init__(self, buffer):
        self.buffer = buffer

    def play(self, loops=0):
        registro.append(("suena", loops))
        return Canal()


sys.modules["pygame"] = types.SimpleNamespace(mixer=types.SimpleNamespace(
    get_init=lambda: (22050, -16, 1), init=lambda: None, Sound=Sonido))
t = alarmas.Timbre(0.9, compas_s=0.05)
t.sonar()
comprobar("el timbre suena en bucle", ("suena", -1) in registro)
comprobar("empieza suave para no sobresaltar", registro[1] == ("volumen", round(0.6 * 0.9, 3)), str(registro[:2]))
antes = time.monotonic()
t.esperar_compases(2)
comprobar("espera dos compases", 0.08 <= time.monotonic() - antes < 0.4, f"{time.monotonic() - antes:.3f}")
t.bajar(0.02)
comprobar("se aparta cuando MILLER habla", registro[-1] == ("volumen", round(0.25 * 0.9, 3)), str(registro[-1]))
t.subir(0.02)
t.parar(3.0)
comprobar("se apaga con fundido", registro[-1] == ("fundido", 3000))
comprobar("hablar empieza al inicio de un compás", abs((t.proximo_compas(1, ahora=t._inicio + 0.07) - t._inicio) / 0.05
                                                       - round((t.proximo_compas(1, ahora=t._inicio + 0.07) - t._inicio) / 0.05)) < 1e-6)

import principal  # noqa: E402

dicho = []
hablador = types.SimpleNamespace(disponible=True, hablar=lambda texto: (dicho.append(texto), registro.append(("dice", texto))))
Original = alarmas.Timbre
alarmas.Timbre = lambda volumen: Original(volumen, compas_s=0.05)
informe = rutina.RutinaMatutina.__new__(rutina.RutinaMatutina)
informe.noticia_despertar = lambda: "La noticia de hoy: Todo en orden. Fuente: Prueba."
estudio = EstudioFalso()
falso = types.SimpleNamespace(comandos=types.SimpleNamespace(rutina=informe), rutina_matutina_activa=False,
                              descanso=Descanso(types.SimpleNamespace(comandos=None), estudio))
registro.clear()
principal.despertar_en_sintonia(falso, hablador, 0.5)
alarmas.Timbre = Original
comprobar("dice cuatro cosas", len(dicho) == 4, str(dicho))
comprobar("primero los buenos días", dicho and dicho[0] in ("Buenos días, señor.", "Buenas tardes, señor.", "Buenas noches, señor."),
          str(dicho[:1]))
comprobar("luego una frase de ánimo (una sola frase)", len(dicho) > 1 and dicho[1] in rutina.FRASES_ANIMO, str(dicho[1:2]))
comprobar("luego la hora y la fecha", len(dicho) > 2 and "Hoy es" in dicho[2], str(dicho[2:3]))
comprobar("y al final una noticia", len(dicho) > 3 and dicho[3].startswith("La noticia de hoy"), str(dicho[3:]))
eventos = [x[0] for x in registro]
i_buenos = eventos.index("dice")
comprobar("los buenos días llegan con el timbre sonando, apartado", "suena" in eventos[:i_buenos]
          and registro[i_buenos - 1][0] == "volumen", str(registro[:i_buenos + 1][-3:]))
i_animo = [i for i, x in enumerate(registro) if x[0] == "dice"][1]
comprobar("el timbre vuelve a sonar entre los buenos días y el ánimo",
          any(x == ("volumen", 0.7) for x in registro[i_buenos:i_animo]), str(registro[i_buenos:i_animo][:5]))
comprobar("el timbre se apaga mientras empieza la frase de ánimo", ("fundido", 3000) in registro[i_buenos:i_animo])
time.sleep(0.1)
comprobar("al sonar el despertador, el día empieza y repasa la bitácora", estudio.repasos == 1)
comprobar("la iniciativa vuelve a poder hablar al acabar", falso.rutina_matutina_activa is False)

print("9. La bitácora de la madrugada")
eb = EstudioFalso()
d9, _r9 = nueva_vigilia(Reproductor(sonando=False), momento=datetime(2026, 12, 23, 4, 0), estudio=eb)
comprobar("de noche es noche; de día no", d9.es_noche(datetime(2026, 12, 23, 23, 0)) and not d9.es_noche(datetime(2026, 12, 23, 12, 0)))
d9.tick(ahora=datetime(2026, 12, 23, 4, 0))
time.sleep(0.2)
comprobar("a las 4:00 aún no escribe la bitácora", eb.estudios == 0)
d9.tick(ahora=datetime(2026, 12, 23, 4, 31))
for _ in range(60):
    if eb.estudios:
        break
    time.sleep(0.05)
comprobar("a las 4:31 escribe la bitácora de la noche", eb.estudios == 1)
d9.tick(ahora=datetime(2026, 12, 23, 4, 40))
time.sleep(0.2)
comprobar("una sola vez por día", eb.estudios == 1)

print()
print("TODO CORRECTO" if fallos == 0 else f"{fallos} FALLO(S)")
sys.exit(1 if fallos else 0)
