"""MILLER · Prueba de la previsión del equipo y de la biblioteca: con la tendencia de los últimos días calcula cuándo se
llena el disco («Al ritmo actual, el disco llega al límite en 9 días»), cuánto crece la biblioteca, cuánto conserva la
batería y qué audios pueden fallar antes de que fallen. Los avisos los da la iniciativa, con permiso. Nunca borra nada.
Carpeta temporal; el disco y la batería se simulan."""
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

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_prev_"))
from utilidades import prevision as P  # noqa: E402
from utilidades import bateria  # noqa: E402

fallos = []
GB, DIA = P.GB, P.DIA


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


print("1. El ritmo (recta de mínimos cuadrados)")
ahora = time.time()
comprobar("baja 2 por día → -2", abs(P.pendiente([(ahora - d * DIA, 100 + 2 * d) for d in range(10)]) + 2) < 1e-6)
comprobar("con menos de 3 medidas no habla de ritmo", P.pendiente([(ahora, 1), (ahora - DIA, 2)]) is None)
comprobar("ni si todas son del mismo día", P.pendiente([(ahora - h * 3600, h) for h in range(5)]) is None)

base = _Path(tempfile.mkdtemp(prefix="miller_prev_"))
try:
    from utilidades import seguridad
    seguridad.DIR_SEGURIDAD = base / "seguridad"
    seguridad._clave = None
    riesgo_rep = [("Tema roto", "falló 1 vez al sonar")]
    rep = types.SimpleNamespace(canciones=list(range(140)), audios_en_riesgo=lambda: list(riesgo_rep))
    informe = {"advertencias": [{"archivo": "Mal decodificada.mp3", "detalles": ["la decodificación completa falló"]},
                                {"archivo": "Tema roto.mp3", "detalles": ["x"]}]}
    sup = types.SimpleNamespace(obtener_estado=lambda: {"en_cuarentena": 2}, obtener_informe=lambda: informe)
    p = P.Prevision(rep, sup, ruta=base / "prevision.json")

    def historia(dias, libre_hoy, gb_dia, canciones_hoy=140, por_dia=2, salud_hoy=None, salud_dia=0.0):
        """Medidas diarias de los últimos días: el disco pierde gb_dia GB al día, la biblioteca gana por_dia canciones."""
        datos = p._leer()
        datos["dias"] = {}
        for d in range(dias, 0, -1):
            t = int(ahora - d * DIA)
            datos["dias"][time.strftime("%Y-%m-%d", time.localtime(t))] = {
                "t": t, "libre": int(libre_hoy + gb_dia * d * GB), "total": 500 * GB,
                "archivos": int((20 - .05 * d) * GB), "tope_archivos": int(200 * GB),
                "canciones": canciones_hoy - por_dia * d, "cuarentena": 2,
                "bateria": None if salud_hoy is None else salud_hoy + salud_dia * d, "ciclos": 300}

    def medida(libre, canciones=140, salud=None):
        return {"t": int(ahora), "libre": int(libre), "total": 500 * GB, "archivos": int(20 * GB),
                "tope_archivos": int(200 * GB), "canciones": canciones, "cuarentena": 2, "bateria": salud, "ciclos": 300}

    print("2. El disco: cuándo llega al límite")
    historia(10, 30 * GB, 2.0)
    p.medir = lambda: medida(30 * GB)
    d = p.disco()
    limite = d["limite"]
    esperado = (30 * GB - limite) / (2 * GB)
    comprobar("se llena 2 GB al día", abs(-d["ritmo"] / GB - 2) < .01, str(d["ritmo"]))
    comprobar("y calcula los días hasta el límite (la reserva que no toca)", abs(d["dias"] - esperado) < .5,
              f"{d['dias']:.1f} vs {esperado:.1f}")
    texto = p.resumen("disco")
    comprobar("lo dice como se habla", texto.startswith("Al ritmo actual, el disco llega al límite en ") and "días" in texto,
              texto)
    print("        → " + texto)
    historia(10, 30 * GB, 0.0)
    comprobar("si no se llena, lo dice", p.resumen("disco").startswith("El disco no se está llenando"))
    p._leer()["dias"] = {}
    comprobar("sin días medidos, no inventa un ritmo", "necesito al menos tres" in p.resumen("disco"))

    print("3. Los avisos (los dice la iniciativa, con permiso)")
    historia(10, 30 * GB, 2.0)
    avisos = {a["clave"].split(":")[1]: a for a in p.avisos()}
    comprobar("a menos de 14 días avisa (prioridad media)", avisos.get("disco", {}).get("prioridad") == "media", str(avisos))
    comprobar("la clave es de la semana: no lo repite cada vez", p.avisos()[0]["clave"] == avisos["disco"]["clave"])
    historia(10, 14 * GB, 2.0)                           # el límite son 10 GB (2 % de 500): faltan 2 días
    urgente = [a for a in p.avisos() if a["clave"].startswith("prevision:disco")]
    comprobar("a 3 días o menos es urgente (insiste, siempre pidiendo permiso)",
              urgente and urgente[0]["prioridad"] == "alta", str(urgente))
    historia(10, 300 * GB, 2.0)
    comprobar("con meses por delante no molesta", not [a for a in p.avisos() if a["clave"].startswith("prevision:disco")])

    print("4. La biblioteca")
    historia(10, 300 * GB, 0.0, canciones_hoy=140, por_dia=2)
    p.medir = lambda: medida(300 * GB, 140)
    b = p.biblioteca()
    comprobar("crece unas 14 canciones por semana", abs(b["por_semana"] - 14) < .5, str(b))
    texto = p.resumen("biblioteca")
    comprobar("y lo cuenta", "140 canciones" in texto and "14 por semana" in texto, texto)
    print("        → " + texto)

    print("5. La batería")
    historia(30, 300 * GB, 0.0, salud_hoy=80.0, salud_dia=.1)
    p.medir = lambda: medida(300 * GB, salud=80.0)
    b = p.bateria()
    comprobar("conserva el 80 % y pierde 0,1 al día: gastada en unos 100 días", b and abs(b["dias"] - 100) < 3, str(b))
    texto = p.resumen("bateria")
    comprobar("lo dice", texto.startswith("La batería conserva el 80 %") and "estará gastada en" in texto, texto)
    print("        → " + texto)
    p.medir = lambda: medida(300 * GB, salud=64.0)
    comprobar("por debajo del 70 % está gastada", "está gastada" in p.resumen("bateria"))
    historia(30, 300 * GB, 0.0, salud_hoy=64.0, salud_dia=0.0)
    comprobar("y la iniciativa lo avisa una vez al mes",
              any(a["clave"].startswith("prevision:bateria:") and a["prioridad"] == "baja" for a in p.avisos()))
    sys_bat = base / "power_supply" / "BAT0"
    sys_bat.mkdir(parents=True)
    for nombre, valor in (("type", "Battery"), ("energy_full", "41000000"), ("energy_full_design", "50000000"),
                          ("cycle_count", "312")):
        (sys_bat / nombre).write_text(valor)
    comprobar("lee la salud real en Linux (capacidad actual / de diseño)",
              bateria._salud_linux(base / "power_supply") == {"salud": 82.0, "ciclos": 312})

    print("6. Audios que pueden fallar")
    p._leer()["avisados"] = []                           # los avisos de arriba ya los habían contado
    riesgo = p.en_riesgo()
    comprobar("junta los del reproductor y las advertencias del agente, sin repetir",
              [n for n, _ in riesgo] == ["Tema roto", "Mal decodificada"], str(riesgo))
    texto = p.resumen("audios")
    comprobar("y lo dice sin tocar nada", texto.startswith("Hay 2 audios que pueden fallar") and "No he tocado" in texto, texto)
    print("        → " + texto)
    historia(10, 300 * GB, 0.0)
    primeros = [a for a in p.avisos() if a["clave"].startswith("prevision:riesgo")]
    comprobar("avisa de los nuevos", len(primeros) == 1 and primeros[0]["prioridad"] == "media")
    comprobar("y no vuelve a avisar de los mismos", not [a for a in p.avisos() if a["clave"].startswith("prevision:riesgo")])
    riesgo_rep.append(("Otro tema", "no se pudo leer entera al analizarla"))
    otra = [a for a in p.avisos() if a["clave"].startswith("prevision:riesgo")]
    comprobar("solo de los que aparecen después", len(otra) == 1 and "Otro tema" in otra[0]["texto"]
              and "Tema roto" not in otra[0]["texto"], str(otra))

    print("7. Medir y guardar")
    p2 = P.Prevision(rep, sup, ruta=base / "prevision2.json")
    p2.medir = lambda: medida(50 * GB)
    comprobar("mide y guarda la medida del día", p2.muestrear() is True)
    comprobar("no vuelve a medir antes de 6 horas", p2.muestrear() is False)
    p3 = P.Prevision(rep, sup, ruta=base / "prevision2.json")
    comprobar("lo guardado (firmado) se lee al volver a abrir", len(p3._leer()["dias"]) == 1)
    real = P.Prevision(rep, sup, ruta=base / "prevision3.json").medir()
    comprobar("la medida real del disco funciona", real["libre"] > 0 and real["total"] >= real["libre"], str(real))

    print("8. Órdenes de voz y la iniciativa")
    from cerebro.cerebro import Cerebro
    c = Cerebro.__new__(Cerebro)
    for frase, esperada in (("cuándo se llena el disco", "PREVISION"), ("previsión del equipo", "PREVISION"),
                            ("cómo está la salud de la batería", "PREVISION"), ("hay audios que pueden fallar", "PREVISION"),
                            ("cuánto crece la biblioteca", "PREVISION"), ("cuánta batería queda", "BATERIA"),
                            ("cuánto espacio queda", "ESPACIO_DISCO")):
        obtenida = c.detectar_intencion(c.normalizar_texto(frase))
        comprobar(f"«{frase}» → {esperada}", obtenida == esperada, obtenida)
    from cerebro.comandos import Comandos
    com = Comandos.__new__(Comandos)
    historia(10, 30 * GB, 2.0)
    p.medir = lambda: medida(30 * GB, salud=80.0)
    p.muestrear = lambda forzar=False: False
    com.prevision = p
    comprobar("«cuándo se llena el disco» habla del disco",
              com.prevision_equipo(c.normalizar_texto("cuándo se llena el disco")).startswith("Al ritmo actual"))
    comprobar("«salud de la batería» habla de la batería",
              com.prevision_equipo(c.normalizar_texto("cómo está la salud de la batería")).startswith("La batería"))
    todo = com.prevision_equipo("prevision del equipo")
    comprobar("«previsión del equipo» lo cuenta todo", "disco" in todo and "biblioteca" in todo and "batería" in todo, todo)
    from cerebro.iniciativa import ALTA, Iniciativa
    cerebro = types.SimpleNamespace(descanso=None, comandos=types.SimpleNamespace(prevision=p), emociones=None,
                                    necesidades=None, memoria=None)
    i = Iniciativa(cerebro, ruta_estado=base / "iniciativa.json", silencio_previo=0)
    historia(10, 14 * GB, 2.0)
    i._observar_prevision(False)
    pend = i.pendientes()
    comprobar("la iniciativa lo convierte en asunto urgente (pide permiso para decirlo)",
              any(x["clave"].startswith("prevision:disco") and x["prioridad"] == ALTA for x in pend), str(pend))
finally:
    shutil.rmtree(base, ignore_errors=True)

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
