"""MILLER · Prueba de las rutinas predictivas: MILLER ve lo que usted suele pedir a cada hora (a diario, entre semana o
el fin de semana), se adelanta y lo ofrece a su hora, SIEMPRE pidiendo permiso para hablar, y solo lo hace si usted dice
que sí. Si usted lo hace antes, o pasa la hora, no lo ofrece; tras tres «no», deja de ofrecerlo; las noticias las deja
preparadas unos minutos antes. Memoria real en una carpeta temporal."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import shutil
import tempfile
import time
import types
from datetime import datetime, timedelta

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_rut_"))
from cerebro.memoria import Memoria, Rutinas  # noqa: E402
from cerebro.iniciativa import MEDIA, Iniciativa  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


def lunes_pasado():
    hoy = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return hoy - timedelta(days=hoy.weekday() + 7)


def registro_de_prueba(hasta):
    """21 días antes de «hasta»: noticias entre semana hacia las 8:10, música a diario hacia las 21:00 (casi siempre) y
    alguna orden suelta."""
    registro = {}
    for d in range(21, 0, -1):
        dia = hasta - timedelta(days=d)
        entradas = []
        if dia.weekday() < 5:
            entradas.append([8 * 60 + 5 + d % 15, "NOTICIAS", "dame las noticias"])
        if d % 5:
            entradas.append([21 * 60 + (d % 7) - 3, "REPRODUCIR_MUSICA", "pon música de concentración"])
        if d == 4:
            entradas.append([15 * 60, "CLIMA", "como esta el clima"])
        registro[dia.strftime("%Y-%m-%d")] = entradas
    return registro


print("1. Ve las costumbres y de qué tipo son")
r = Rutinas()
miercoles = lunes_pasado() + timedelta(days=9)             # un miércoles, con 21 días antes
registro = registro_de_prueba(miercoles)
habitos = {h["intencion"]: h for h in r.habitos(registro, miercoles.replace(hour=12))}
comprobar("las noticias: entre semana, hacia las 8:10",
          habitos.get("NOTICIAS", {}).get("tipo") == "entre semana" and 8 * 60 <= habitos["NOTICIAS"]["minuto"] <= 8 * 60 + 20,
          str(habitos.get("NOTICIAS")))
comprobar("la música: a diario, hacia las 9 p. m.", habitos.get("REPRODUCIR_MUSICA", {}).get("tipo") == "a diario"
          and abs(habitos["REPRODUCIR_MUSICA"]["minuto"] - 21 * 60) <= 5, str(habitos.get("REPRODUCIR_MUSICA")))
comprobar("lo que pidió una vez no es rutina", "CLIMA" not in habitos)
comprobar("guarda la frase con que lo pide", habitos["REPRODUCIR_MUSICA"]["frase"] == "pon música de concentración")

print("2. Lo ofrece a su hora, y solo a su hora")
en = lambda h, m=0, dia=miercoles: [x["intencion"] for x in r.predecir(registro, dia.replace(hour=h, minute=m))]
comprobar("10 minutos antes ya lo ofrece (se adelanta)", "NOTICIAS" in en(8, 2))
comprobar("mucho antes, no", "NOTICIAS" not in en(7, 30))
comprobar("pasada su hora (45 min después), tampoco", "NOTICIAS" not in en(9, 15))
sabado = miercoles + timedelta(days=3)
comprobar("la de entre semana no se ofrece el sábado", "NOTICIAS" not in en(8, 10, sabado))
comprobar("la diaria sí, también el sábado", "REPRODUCIR_MUSICA" in en(21, 0, sabado))
oferta = r.predecir(registro, miercoles.replace(hour=8, minute=10))[0]
comprobar("cada oferta lleva cuándo vence", oferta["vence"] > miercoles.replace(hour=8, minute=10).timestamp())
hecho = dict(registro)
hecho[miercoles.strftime("%Y-%m-%d")] = [[8 * 60 + 1, "NOTICIAS", "noticias"]]
comprobar("si hoy ya lo pidió por su cuenta, no lo ofrece",
          "NOTICIAS" not in [x["intencion"] for x in r.predecir(hecho, miercoles.replace(hour=8, minute=10))])
comprobar("unos minutos antes avisa para prepararlo (las noticias)",
          "NOTICIAS" in [x["intencion"] for x in r.proximas(registro, miercoles.replace(hour=7, minute=58))])
clave = habitos["NOTICIAS"]["clave"]
comprobar("si hoy ya le dijo que no, no insiste hoy",
          "NOTICIAS" not in [x["intencion"] for x in r.predecir(registro, miercoles.replace(hour=8, minute=10),
                                                                 {clave: {"no": 1, "si": 0,
                                                                          "ultimo": miercoles.strftime("%Y-%m-%d")}})])
comprobar("tres «no» de más: no la ofrece nunca más", Rutinas.silenciada({"no": 3, "si": 0})
          and not Rutinas.silenciada({"no": 3, "si": 1}))

base = _Path(tempfile.mkdtemp(prefix="miller_rut_"))
try:
    print("3. La memoria anota cada orden y lo usa")
    memoria = Memoria(base / "memoria.json")
    ahora = datetime.now()
    memoria.aprender("dame las noticias", "NOTICIAS", "Noticias de hoy: 1. … 2. …")
    memoria.aprender("sube el volumen", "SUBIR_VOLUMEN", "Afirmativo.")
    memoria.aprender("dame las noticias", "NOTICIAS", "Noticias de hoy: …")
    hoy = memoria.registro_habitos().get(ahora.strftime("%Y-%m-%d"), [])
    comprobar("anota la orden de hoy con su minuto, una vez por hora", [e[1] for e in hoy] == ["NOTICIAS"], str(hoy))
    comprobar("subir el volumen no es una rutina que ofrecer", not any(e[1] == "SUBIR_VOLUMEN" for e in hoy))
    memoria.aprendizaje["habitos"] = registro_de_prueba(ahora.replace(hour=0, minute=0, second=0, microsecond=0))
    memoria.aprendizaje["habitos"][ahora.strftime("%Y-%m-%d")] = []
    conocidas = memoria.rutinas_conocidas()
    comprobar("las rutinas conocidas", {x["intencion"] for x in conocidas} >= {"REPRODUCIR_MUSICA"}, str(conocidas))
    comprobar("«sí» se apunta", memoria.respuesta_rutina("PRUEBA@10", True) is False
              and memoria.aprendizaje["rutinas_respuesta"]["PRUEBA@10"]["si"] == 1)
    memoria2 = Memoria(base / "memoria.json")
    comprobar("y se guarda en la memoria (firmada)",
              memoria2._aprendizaje()["rutinas_respuesta"].get("PRUEBA@10", {}).get("si") == 1)

    print("4. Con la iniciativa: pide permiso, lo ofrece y espera su sí")
    preguntas, preparadas = [], []
    noticias = types.SimpleNamespace(preparar=lambda: preparadas.append(1))
    comandos = types.SimpleNamespace(rutina=types.SimpleNamespace(noticias=noticias))
    cerebro = types.SimpleNamespace(descanso=None, comandos=comandos, emociones=None, necesidades=None, memoria=memoria,
                                    pedir_confirmacion=lambda asunto, segundos=None: preguntas.append((asunto, segundos)))
    i = Iniciativa(cerebro, ruta_estado=base / "iniciativa.json", intervalo_minimo=900, intervalo_urgente=60,
                   silencio_previo=0, espera_autorizacion=5, max_peticiones_hora=4)
    i._ultima_actividad -= 100
    i._ultima_peticion -= 2000
    musica = [x for x in memoria.rutinas_conocidas() if x["intencion"] == "REPRODUCIR_MUSICA"][0]
    minuto = musica["minuto"]
    momento = ahora.replace(hour=minuto // 60, minute=minuto % 60, second=0, microsecond=0)
    memoria.patrones_rutina = (lambda original: lambda a=None: original(momento))(memoria.patrones_rutina)
    memoria.rutinas_para_preparar = lambda a=None: []
    i._observar_rutinas(False)
    pend = [p for p in i.pendientes() if p["clave"].startswith("rutina:")]
    comprobar("a su hora queda un asunto de rutina pendiente", len(pend) == 1 and pend[0]["prioridad"] == MEDIA, str(pend))
    comprobar("no dice nada sin permiso: primero pide la palabra", i.debe_pedir_permiso() and not preguntas)
    i.pedir_permiso()
    texto = i.entregar()
    comprobar("con permiso lo ofrece, terminando en la pregunta", "suele pedirme" in texto and texto.rstrip().endswith("?"),
              texto)
    print("        → " + texto)
    comprobar("y deja la pregunta esperando su sí (más tiempo, por lo que tarda en decirlo)",
              preguntas and preguntas[0][0]["tipo"] == "rutina" and preguntas[0][0]["orden"] == "pon música de concentración"
              and preguntas[0][1] > 15, str(preguntas))
    i._observar_rutinas(False)
    comprobar("no lo vuelve a ofrecer hoy", not [p for p in i.pendientes() if p["clave"].startswith("rutina:")])

    print("5. Sí / no a la oferta")
    from cerebro.cerebro import Cerebro
    c = Cerebro.__new__(Cerebro)
    c.memoria = memoria
    c.pedir_confirmacion(dict(preguntas[0][0]), 20)
    respuesta, orden = c._resolver_confirmacion("si")
    comprobar("«sí»: hace lo de siempre", respuesta is None and orden == "pon música de concentración", str((respuesta, orden)))
    for _ in range(3):
        c.pedir_confirmacion({"tipo": "rutina", "orden": "dame las noticias", "intencion": "NOTICIAS",
                              "clave": "NOTICIAS@08"}, 20)
        respuesta, orden = c._resolver_confirmacion("no gracias")
    comprobar("tres «no»: dice que no lo vuelve a ofrecer", respuesta == "De acuerdo, señor. No se lo vuelvo a ofrecer."
              and orden is None, str(respuesta))
    comprobar("«no, sube el volumen»: no a la oferta y la orden nueva sigue",
              (c.pedir_confirmacion({"tipo": "rutina", "orden": "x", "clave": "X@01"}, 20)
               or c._resolver_confirmacion("no sube el volumen")) == (None, "sube el volumen"))

    print("6. Si usted lo hace antes, o pasa la hora, se retira sin decirlo")
    i2 = Iniciativa(cerebro, ruta_estado=base / "iniciativa2.json", silencio_previo=0)
    i2.agregar("rutina:PRUEBA@08:hoy", "a esta hora suele pedirme algo. ¿Lo hago?", MEDIA, vence=time.time() - 1,
               accion={"tipo": "rutina", "orden": "algo", "clave": "PRUEBA@08"})
    comprobar("pasada su hora, la oferta caduca sola", not i2.pendientes())
    i2.agregar("rutina:OTRA@08:hoy", "a esta hora suele pedirme otra cosa. ¿Lo hago?", MEDIA, vence=time.time() + 600)
    i2._observar_rutinas(False)
    comprobar("si ya no toca (lo hizo usted), se retira", not [p for p in i2.pendientes() if p["clave"] == "rutina:OTRA@08:hoy"])

    print("7. Prepara las noticias antes")
    i3 = Iniciativa(cerebro, ruta_estado=base / "iniciativa3.json", silencio_previo=0)
    memoria.rutinas_para_preparar = lambda a=None: [{"intencion": "NOTICIAS", "clave": "NOTICIAS@08"}]
    memoria.patrones_rutina = lambda a=None: []
    i3._observar_rutinas(False)
    time.sleep(.3)
    comprobar("las deja descargadas unos minutos antes", preparadas == [1])
    i3._observar_rutinas(False)
    time.sleep(.2)
    comprobar("una sola vez al día", preparadas == [1])

    print("8. «¿Qué rutinas tengo?»")
    for frase in ("qué rutinas tengo", "cuáles son mis rutinas", "qué suelo pedirte"):
        comprobar(f"«{frase}» → RUTINAS", c.detectar_intencion(c.normalizar_texto(frase)) == "RUTINAS")
    del memoria.rutinas_para_preparar, memoria.patrones_rutina
    texto = c.rutinas_texto()
    comprobar("lo cuenta con la hora y el tipo", texto.startswith("Veo ") and "p. m." in texto and "a diario" in texto, texto)
    print("        → " + texto)
finally:
    shutil.rmtree(base, ignore_errors=True)

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
