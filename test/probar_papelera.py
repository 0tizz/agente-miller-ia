"""MILLER · test.probar_papelera: PRUEBA: "Miller, borra <canción>" la mueve a cuarentena/papelera y se puede restaurar."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent      # carpeta raíz de MILLER
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import tempfile
import wave
from pathlib import Path
try:
    import pygame  # noqa: F401
except ImportError:                       # entorno sin pygame: módulo simulado
    import types
    class _M:
        def __getattr__(self, n):
            return lambda *a, **k: None
    pygame = types.ModuleType("pygame"); pygame.mixer = _M(); pygame.mixer.music = _M(); pygame.init = lambda *a, **k: None
    _sys.modules["pygame"] = pygame
from audio.supervisor_biblioteca import ConfigSupervisor, SupervisorBiblioteca
from cerebro.comandos import Comandos
from cerebro.cerebro import Cerebro
fallos = []
def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)
base = Path(tempfile.mkdtemp())
audios = base / "audios"; audios.mkdir(); (base / "datos").mkdir()
def wav(nombre):
    with wave.open(str(audios / nombre), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\0\0" * 8000)
    return audios / nombre
for n in ("La Resaca.wav", "Amorfoda.wav", "Soy Peor.wav", "Flaca.wav"):
    wav(n)
class ReproductorFalso:
    EXTENSIONES_AUDIO = {".wav", ".mp3"}
    def __init__(self):
        self.carpeta, self.ruta_memoria = audios, base / "datos" / "memoriamusical.json"
        self.cancion_actual, self.cola, self.historial = None, [], []
        self.cerrado, self.memoria_musical, self.sonando = False, {}, False
    def obtener_canciones(self):
        return sorted(p for p in audios.iterdir() if p.is_file())
    def actualizar_lista(self):
        return self.obtener_canciones()
    def obtener_ruta_actual(self):
        return self.cancion_actual
    def obtener_cola(self):
        return list(self.cola)
    def quitar_de_cola(self, nombre):
        self.cola = [p for p in self.cola if p.name != nombre]
        return True
    def esta_reproduciendo(self):
        return self.sonando
    def siguiente(self):
        if self.cancion_actual:
            self.historial.append(self.cancion_actual)
        otras = [p for p in self.obtener_canciones() if p != self.cancion_actual]
        self.cancion_actual = otras[0] if otras else None
        return True
    def detener(self):
        self.sonando = False
        return True
rep = ReproductorFalso()
sup = SupervisorBiblioteca(rep, config=ConfigSupervisor(modo="observar", eliminacion_automatica=True))
com = object.__new__(Comandos)
com.reproductor, com.supervisor, com._limpieza_por_confirmar = rep, sup, None
print("1. Reconoce la orden")
cer = object.__new__(Cerebro)
for frase, esperada in (("borra la resaca", "BORRAR_CANCION"), ("miller elimina la cancion amorfoda", "BORRAR_CANCION"),
                        ("manda soy peor a la papelera", "BORRAR_CANCION"), ("borra esta cancion", "BORRAR_CANCION"),
                        ("que hay en la papelera", "LISTAR_PAPELERA"), ("vacia la papelera", "VACIAR_PAPELERA"),
                        ("quita la resaca de la cola", "QUITAR_COLA_AUDIO"), ("borra los duplicados", "LIMPIAR_BIBLIOTECA"),
                        ("vacia la cuarentena", "VACIAR_CUARENTENA"), ("restaura la resaca", "RESTAURAR_CUARENTENA")):
    obtenida = cer.detectar_intencion(frase)
    comprobar(obtenida == esperada, f"'{frase}' -> {obtenida}")
print("2. Mueve la canción a cuarentena/papelera")
r = com.borrar_cancion("borra la resaca")
comprobar(not (audios / "La Resaca.wav").exists(), f"sale de la biblioteca ({r})")
comprobar(any(p.name.endswith("La Resaca.wav") for p in (audios / "cuarentena" / "papelera").iterdir()), "está en cuarentena/papelera")
comprobar("La Resaca" in com.listar_papelera(), "aparece en la papelera")
print("3. Canción sonando o en cola: se suelta antes de moverla")
rep.cancion_actual, rep.sonando = audios / "Amorfoda.wav", True
rep.cola = [audios / "Soy Peor.wav"]
r = com.borrar_cancion("borra esta cancion")
comprobar(not (audios / "Amorfoda.wav").exists() and rep.cancion_actual != audios / "Amorfoda.wav", f"la actual pasa a la siguiente y se borra ({r})")
r = com.borrar_cancion("borra soy peor")
comprobar(not (audios / "Soy Peor.wav").exists() and not rep.cola, f"retirada de la cola y borrada ({r})")
print("4. No borra a ciegas")
r = com.borrar_cancion("borra la cancion despacito")
comprobar((audios / "Flaca.wav").exists() and "no está" in r, f"nombre inexistente: {r}")
print("5. Restaurar y plan de eliminación")
comprobar(sup.restaurar_de_cuarentena(next(e["id"] for e in sup.listar_cuarentena() if e["nombre"] == "La Resaca.wav")),
          "restaurada")
comprobar((audios / "La Resaca.wav").exists(), "vuelve a la biblioteca")
plan = [p for p in sup.plan_eliminacion() if p["categoria"] == "papelera"]
comprobar(plan and all(29 <= p["dias_restantes"] <= 30 for p in plan), "papelera: el plazo es de 30 días")
print("6. Archivos sueltos: ver, devolver a su sitio y borrar")
import shutil
from datetime import datetime
from utilidades import explorador_archivos as ex
nota = base / "datos" / "notas.txt"; nota.write_text("hola")
otra = base / "datos" / "otra.txt"; otra.write_text("chao")
for ruta in (nota, otra):
    destino = ex.destino_papelera(base, ruta, datetime.now())
    destino.parent.mkdir(exist_ok=True)
    shutil.move(str(ruta), str(destino)); ex.anotar_origen(base, destino, ruta)
lista = ex.en_papelera(base)
comprobar({e["nombre"] for e in lista} == {"notas.txt", "otra.txt"}, f"se ven con su nombre ({[e['nombre'] for e in lista]})")
nota.write_text("una nueva")
vuelta = ex.devolver_de_papelera(base, next(e for e in lista if e["nombre"] == "notas.txt"))
comprobar(vuelta.parent == nota.parent and vuelta != nota and nota.read_text() == "una nueva", f"vuelve a su carpeta sin pisar nada ({vuelta.name})")
comprobar(ex.borrar_de_papelera(base, [nota]) == 0 and nota.exists(), "no borra nada que esté fuera de la papelera")
comprobar(ex.borrar_de_papelera(base, [e["ruta"] for e in ex.en_papelera(base)]) == 1 and not ex.en_papelera(base), "borra lo que se confirma")
print("7. Órdenes nuevas")
for frase, esperada in (("rescata mis canciones", "RESCATAR_CANCIONES"), ("ordena los nombres de las canciones", "ORDENAR_NOMBRES"),
                        ("deshaz los nombres de las canciones", "DESHACER_NOMBRES"), ("como se llama esta cancion", None)):
    obtenida = cer.detectar_intencion(frase)
    comprobar(obtenida == esperada if esperada else obtenida not in ("ORDENAR_NOMBRES", "DESHACER_NOMBRES"), f"'{frase}' -> {obtenida}")
print("8. El supervisor cuida lo que uno borra")
import os
cuidador = SupervisorBiblioteca(rep, config=ConfigSupervisor(modo="cuarentena", verificacion_profunda=False, estabilidad_segundos=0,
                                                             eliminacion_automatica=False, carpeta_datos=base / "datos" / "supervisor"))
com.supervisor = cuidador
docs = base / "docs"; docs.mkdir()
(docs / "a.txt").write_text("igual" * 90); (docs / "b.txt").write_text("igual" * 90); (docs / "solo.txt").write_text("unico" * 90)
for nombre in ("a.txt", "solo.txt"):
    destino = ex.destino_papelera(base, docs / nombre, datetime.now())
    shutil.move(str(docs / nombre), str(destino)); ex.anotar_origen(base, destino, docs / nombre)
shutil.copy2(audios / "Flaca.wav", audios / "Flaca copia.wav")
cuidador.mover_a_papelera(audios / "Flaca copia.wav")
(audios / "Rota.wav").write_bytes(b"RIFF" + bytes(3000))
cuidador.mover_a_papelera(audios / "Rota.wav")
informe = cuidador.escanear_una_vez()
todo = {e["nombre"]: e for e in cuidador.apartados()}
comprobar(todo["a.txt"]["copia"] == "b.txt" and todo["solo.txt"]["copia"] == "", "sabe de cuál queda otra copia igual")
comprobar(todo["Flaca copia.wav"]["copia"] and todo["Rota.wav"]["danado"], f"también de las canciones, y si están dañadas ({todo['Flaca copia.wav']['copia']}, {todo['Rota.wav']['danado']})")
comprobar(all(29 < todo[n]["dias"] <= 30 for n in ("a.txt", "Rota.wav")), "a todo le lleva su plazo")
comprobar(sum(a["accion"] == "papelera" for a in informe["acciones"]) >= 4 and not any(
    a["accion"] == "papelera" for a in cuidador.escanear_una_vez()["acciones"]), "lo revisa una vez, no en cada vuelta")
(docs / "b.txt").unlink()
cuidador.escanear_una_vez()
comprobar({e["nombre"]: e for e in cuidador.apartados()}["a.txt"]["copia"] == "", "si la otra copia desaparece, ya no dice que sobra")
r = com.listar_papelera()
comprobar("6 elementos" in r and "2 borrados" in r and "3 duplicados" in r and "1 dañado" in r,
          f"de voz se cuentan por sección ({r})")
comprobar("Restaurado" in com.restaurar_cuarentena("restaura solo.txt") and (docs / "solo.txt").exists(), "«restaura solo» lo devuelve a su carpeta")
from interfaz.entorno import VistaPapelera
from interfaz.musica import AccionesAudio
vista = object.__new__(VistaPapelera)
vista.base, vista.audio = base, AccionesAudio(com)
grupos = {c: {e["nombre"] for e in lista} for c, lista in vista._leer().items()}
comprobar("a.txt" in grupos["borrados"] and "Flaca copia.wav" in grupos["duplicados"] and "Amorfoda.wav" in grupos["duplicados"]
          and "Rota.wav" in grupos["danados"], f"la ventana los reparte en sus secciones ({grupos})")
n = cuidador.eliminar_de_cuarentena(ids={todo["a.txt"]["id"]})
comprobar(n == 1 and not any(e["nombre"] == "a.txt" for e in cuidador.apartados()), "y borra solo lo que se confirma")
print("8b. Cuatro secciones: cada cosa en una sola, RIESGO aparte")
ahora = cuidador.apartados()
por_seccion = vista._leer()
apariciones = [e["nombre"] for lista in por_seccion.values() for e in lista]
comprobar(len(apariciones) == len(set(apariciones)) == len(ahora), "ninguna cosa sale en dos secciones")
comprobar(set(por_seccion) == {"borrados", "duplicados", "danados", "riesgo"}, f"son cuatro: {sorted(por_seccion)}")
suelta = wav("Suelta.wav")
cuidador._mover_a_cuarentena(suelta, "danados", "prueba: sin reparar", {"reparado": False})
en_riesgo = {e["nombre"]: e for e in cuidador.apartados()}["Suelta.wav"]
comprobar(en_riesgo["seccion"] == "riesgo" and en_riesgo["sola"], "un dañado sin reparar es la única copia: va a RIESGO")
general = {e["nombre"] for e in VistaPapelera._vaciado_general(vista._leer())}
comprobar("Suelta.wav" not in general and "Rota.wav" in general, "«vaciar todo» no toca RIESGO")
avisos = []
vista.dialogo = type("Dialogo", (), {"confirmar": lambda self, titulo, texto, *a, **k: avisos.append((titulo, texto))})()
vista._vaciar_todo(vista._leer())
comprobar(avisos and avisos[0][0] == "VACIAR TODO" and "RIESGO (1) no se toca" in avisos[0][1], "el panel de «VACIAR TODO» dice que RIESGO no se toca")
r = com.vaciar_cuarentena("vacia la papelera")
comprobar("RIESGO (1) no se toca" in r, f"de voz, «vacía la papelera» avisa de RIESGO ({r})")
com.confirmar_limpieza()
quedan = {e["nombre"] for e in cuidador.apartados()}
comprobar("Suelta.wav" in quedan and "Rota.wav" not in quedan and "Flaca copia.wav" not in quedan,
          f"lo confirmado se borra y RIESGO se queda ({sorted(quedan)})")
r = com.vaciar_cuarentena("vacia el riesgo")
com.confirmar_limpieza()
comprobar("Suelta.wav" not in {e["nombre"] for e in cuidador.apartados()}, f"«vacía el riesgo» lo vacía aparte ({r})")
print("9. Me gusta")
from audio.reproductor import Reproductor
real = Reproductor.__new__(Reproductor)
import threading
real._lock, real.carpeta, real.memoria_musical, real.cancion_actual, real.reproduciendo = threading.RLock(), audios, {"canciones": {}}, audios / "Flaca.wav", True
real.guardar_memoria_musical, real._entrenar_red = (lambda *a, **k: True), (lambda *a: None)
real.buscar_cancion = lambda q: next((p for p in rep.obtener_canciones() if q in p.stem.lower()), None)
real.actualizar_lista = rep.obtener_canciones
com.reproductor = real
r = com.marcar_gusto(1, "me gusta esta cancion")
comprobar(real.gusto_de(audios / "Flaca.wav") == 1 and "Flaca le gusta" in r, f"marca la que suena ({r})")
comprobar("Ya lo tenía" in com.marcar_gusto(1, "miller me encanta este tema"), "dos veces no cuenta doble")
puntos = real.memoria_musical["canciones"][real._clave_archivo(audios / "Flaca.wav")]["puntuacion"]
com.marcar_gusto(-1, "no me gusta esta cancion"); com.marcar_gusto(1, "me gusta")
comprobar(real.memoria_musical["canciones"][real._clave_archivo(audios / "Flaca.wav")]["puntuacion"] == puntos, "cambiar de idea deja las cuentas como estaban")
comprobar(com.listar_favoritas().startswith("1 canción le gusta"), com.listar_favoritas())
comprobar("La Resaca no le gusta" in com.marcar_gusto(-1, "no me gusta la cancion la resaca"), "también por su nombre")
comprobar(AccionesAudio(com).info_de(audios / "Flaca.wav")["gusto"] == 1, "la tarjeta enseña lo mismo que se dijo de voz")
real.reproduciendo = False
comprobar("no suena nada" in com.marcar_gusto(1, "me gusta esta cancion"), "si no suena nada, lo dice")
cuidador.detener()
com.memoria = None
comprobar("3 convertidas a MP3" in com.resumen_supervisor([{"accion": "convertido"}] * 3), "el resumen cuenta lo que hizo")
sup.detener()
print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
