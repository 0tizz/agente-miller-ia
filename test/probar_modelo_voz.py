"""MILLER · Prueba del modelo de voz y del nombre dicho aparte.

- Usa el modelo grande si está completo, cabe en memoria y carga; si no, el básico (respaldo).
- El básico se carga siempre: sirve de respaldo y para volver a escuchar el nombre (el grande no admite listas).
- Si el grande no da abasto en este equipo, pasa al básico.
- «Miller» … pausa … «sube el volumen»: junta nombre y orden.
"""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
import types

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_modelo_"))
# Simulación de pyaudio y vosk: sin micrófono ni modelos reales.
_sys.modules.setdefault("pyaudio", types.ModuleType("pyaudio"))
vosk_falso = types.ModuleType("vosk")
cargados = []


class ModeloFalso:
    def __init__(self, ruta):
        if "roto" in str(ruta):
            raise RuntimeError("modelo dañado")
        self.nombre = _Path(ruta).name
        cargados.append(self.nombre)


vosk_falso.Model = ModeloFalso
vosk_falso.KaldiRecognizer = object
vosk_falso.SetLogLevel = lambda *a, **k: None
_sys.modules["vosk"] = vosk_falso

import configuracion  # noqa: E402
from voz import escuchador  # noqa: E402

E = escuchador.Escuchador
fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


def preparar(grande=None, basico=True, memoria=None):
    """grande: None (no está), "ok", "roto" o "incompleto"."""
    base = _Path(tempfile.mkdtemp(prefix="modelos_voz_"))
    rg = base / ("grande_roto" if grande == "roto" else "grande")
    rb = base / "basico"
    if grande:
        for archivo in E.ARCHIVOS_MODELO_GRANDE:
            if grande == "incompleto" and archivo.startswith("graph/HCLG"):
                continue
            (rg / archivo).parent.mkdir(parents=True, exist_ok=True)
            (rg / archivo).write_text("x")
    if basico:
        rb.mkdir()
    escuchador.RUTA_MODELO_VOZ_GRANDE = rg
    escuchador.RUTA_MODELO_VOZ_BASICO = rb
    E._memoria_libre_mb = staticmethod(lambda: memoria)
    cargados.clear()
    return E._cargar_modelo()


print("1. Qué modelo carga")
m, nombre, basico = preparar(None)
comprobar(nombre == "básico" and m is basico and cargados == ["basico"], f"sin grande: el básico ({cargados})")
m, nombre, basico = preparar("ok", memoria=16000)
comprobar(nombre == "grande" and m.nombre == "grande" and basico.nombre == "basico",
          f"con grande: el grande, y el básico al lado para el nombre ({cargados})")
m, nombre, basico = preparar("roto")
comprobar(nombre == "básico" and m is basico, f"grande dañado: el básico ({cargados})")
m, nombre, basico = preparar("incompleto")
comprobar(nombre == "básico" and "grande" not in cargados, f"grande a medio descargar: ni lo intenta ({cargados})")
m, nombre, basico = preparar("ok", memoria=2000)
comprobar(nombre == "básico" and "grande" not in cargados, f"sin memoria suficiente: el básico ({cargados})")
m, nombre, basico = preparar("ok", memoria=None)
comprobar(nombre == "grande", "si no se sabe la memoria, lo intenta")
configuracion.VOZ_MODELO_GRANDE = False
m, nombre, basico = preparar("ok", memoria=16000)
comprobar(nombre == "básico", "desactivado en configuracion.py: el básico")
configuracion.VOZ_MODELO_GRANDE = True
m, nombre, basico = preparar(None, basico=False)
comprobar(m is None and nombre is None, "sin ningún modelo: nada")

print("2. Si el grande no da abasto, pasa al básico")


def oyente(modelo="grande"):
    e = E.__new__(E)
    e.nombre_modelo, e.modelo, e.modelo_basico = modelo, "GRANDE", "BASICO"
    e._carga_audio = e._carga_tiempo = 0.0
    e._crear_reconocedor = lambda: True
    e._anotar = lambda *_: None
    return e


e = oyente()
for _ in range(31):
    e._vigilar_carga(1.0, 0.5)
comprobar(e.nombre_modelo == "grande", "va sobrado (0,5 s por segundo): sigue el grande")
e = oyente()
cambio = any(e._vigilar_carga(1.0, 1.3) for _ in range(31))
comprobar(cambio and e.nombre_modelo == "básico" and e.modelo == "BASICO", "va lento (1,3 s por segundo): pasa al básico")
e = oyente("básico")
comprobar(not any(e._vigilar_carga(1.0, 3.0) for _ in range(31)), "con el básico no vigila nada")

print("3. Nombre y orden dichos por separado")
configuracion.VOZ_ESPERA_TRAS_NOMBRE = 4.0
ORDENES = {"sube el volumen", "pon musica", "que hora es"}


def oyente_nombre():
    e = E.__new__(E)
    e.es_orden = lambda t: t in ORDENES
    e._nombre_en_espera, e._nombre_dudoso, e._espera_muestras = None, None, 0
    e._clave = lambda: "miller"
    e._limpiar_reconocedor = lambda: None
    e.escuchar_parcial = lambda: ""
    return e


e = oyente_nombre()
texto, listo = e._unir_con_nombre("miller")
comprobar(not listo and e._nombre_en_espera is not None, "dice «Miller» solo: espera la orden")
texto, listo = e._unir_con_nombre("sube el volumen")
comprobar(listo and texto == "miller sube el volumen", f"y la junta con el nombre: «{texto}»")
e = oyente_nombre()
e._unir_con_nombre("oye miller")
texto, _ = e._unir_con_nombre("cuentame algo")
comprobar(texto == "oye miller cuentame algo", "con el nombre seguro, cualquier frase va detrás")
e = oyente_nombre()
e._unir_con_nombre("miller")
texto, _ = e._unir_con_nombre("miller pon musica")
comprobar(texto == "miller pon musica", "si repite el nombre con la orden, no lo duplica")
e = oyente_nombre()
e._nombre_dudoso = "mira"
e._unir_con_nombre("miller")
texto, _ = e._unir_con_nombre("que bonito dia")
comprobar(texto == "que bonito dia", "«mira» + algo que no es orden: no era el nombre")
e = oyente_nombre()
e._nombre_dudoso = "mira"
e._unir_con_nombre("miller")
texto, _ = e._unir_con_nombre("pon musica")
comprobar(texto == "miller pon musica", "«mira» + orden precisa: se atiende")
e = oyente_nombre()
e._unir_con_nombre("miller")
e._espera_muestras = int(4.1 * E.FRECUENCIA_VOSK)
comprobar(e._espera_vencida() and e._terminar_espera() == "miller", "nadie dice nada en 4 s: queda el nombre solo")
e = oyente_nombre()
e._unir_con_nombre("miller")
e.escuchar_parcial = lambda: "sube el"
e._espera_muestras = int(4.1 * E.FRECUENCIA_VOSK)
comprobar(not e._espera_vencida(), "si a los 4 s está hablando, espera a que acabe")
e = oyente_nombre()
e._nombre_dudoso = "mira"
e._unir_con_nombre("miller")
comprobar(e._terminar_espera() == "mira", "«mira» sin orden detrás: se entrega lo que se oyó, no el nombre")
configuracion.VOZ_ESPERA_TRAS_NOMBRE = 0
e = oyente_nombre()
comprobar(e._unir_con_nombre("miller") == ("miller", True), "con espera 0, el nombre solo se entrega al momento")
configuracion.VOZ_ESPERA_TRAS_NOMBRE = 4.0

print("4. Vocal del nombre")
e = oyente_nombre()
comprobar(e._comparte_vocal("mira") and e._comparte_vocal("vida") and e._comparte_vocal("mel"), "«mira», «vida», «mel»: sí")
comprobar(not e._comparte_vocal("hola") and not e._comparte_vocal("ojo") and not e._comparte_vocal("su"),
          "«hola», «ojo», «su»: no")

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
