"""MILLER · test.probar_interfaz_chat: LA CAPA DE INTERFAZ AL MODO DE CLAUDE

Comprueba, con la ventana de verdad (sin tocar audios/ ni datos/ reales):
  1. La barra lateral de ENTORNO va en este orden: Chat, Biblioteca musical, Descargar música, Papelera; y ya no hay una
     terminal debajo de ella.
  2. El Chat es su propia vista: los mensajes de usted van en burbuja a la derecha, los de MILLER con su nombre; se
     agrupan los seguidos; «escribiendo…» mientras espera; la caja de escribir envía con Intro y recuerda órdenes (↑).
  3. Un punto en «Chat» avisa de mensajes nuevos mientras se mira otra vista; al volver, se apaga.
  4. Buscar desde el Chat pasa a la biblioteca. «limpia el chat» vacía la conversación y vuelve el saludo.
  5. PERFIL: «MILLER por dentro» con el peso de la mente, lo que sabe y su yo, y el espacio consumido frente al total.
  6. La paleta no cambia: los colores nuevos son mezclas de los de siempre.
Necesita pantalla: correrla bajo xvfb-run."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import shutil
import tempfile
import time
import tkinter as tk
from pathlib import Path

base = Path(tempfile.mkdtemp(prefix="miller_ui_"))
os.environ.setdefault("MILLER_DIR_SEGURIDAD", str(base / "seg"))
import configuracion  # noqa: E402
configuracion.RUTA_BASE = base
configuracion.RUTA_DATOS = base / "datos"
from interfaz import panel as panel_mod  # noqa: E402
from interfaz import tema  # noqa: E402
from utilidades import cuota  # noqa: E402

fallos = []


def comprobar(mensaje, condicion, detalle=""):
    print(("  OK    " if condicion else "  FALLO ") + mensaje + (f"  [{detalle}]" if detalle and not condicion else ""))
    if not condicion:
        fallos.append(mensaje)


class Falso:
    def __init__(self, **atributos):
        self.__dict__.update(atributos)


def girar(raiz, segundos=0.4):
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        raiz.update()
        time.sleep(0.02)


try:
    for carpeta in ("datos", "audios", "cerebro", "modelos/voz"):
        (base / carpeta).mkdir(parents=True, exist_ok=True)
    (base / "cerebro" / "cerebro.py").write_bytes(b"#" * 40_000)
    (base / "datos" / "memoria.json").write_bytes(b"x" * 20_000)
    (base / "datos" / "memoria.json.firma").write_bytes(b"x" * 64)
    (base / "datos" / "yo.json").write_bytes(b"x" * 5_000)
    (base / "datos" / "emociones.json").write_bytes(b"x" * 3_000)
    (base / "modelos" / "voz" / "voz.onnx").write_bytes(b"x" * 90_000)
    (base / "audios" / "Tema - Uno.mp3").write_bytes(b"x" * 50_000)

    print("6. La paleta es la misma")
    for nombre in ("LATERAL", "TARJETA", "BORDE_SUAVE", "SELECCION", "SOBRE", "TEXTO", "TEXTO_SUAVE", "BURBUJA"):
        comprobar(f"{nombre} existe en el tema", nombre in tema.TEMA and tema.TEMA[nombre].startswith("#"))
    comprobar("los de siempre no cambian", (tema.FONDO, tema.VERDE, tema.VERDE_OSCURO, tema.GRIS, tema.CAMPO)
              == ("#0b1211", "#4be3a0", "#18332a", "#86a297", "#121d1a"))

    print("5a. De qué está hecho MILLER (cuota.desglose)")
    d = cuota.desglose(forzar=True)
    comprobar("mente = su código", d["mente"] >= 40_000, str(d))
    comprobar("lo que sabe = memoria (con sus firmas y copias)", d["saber"] == 20_064, str(d))
    comprobar("su yo = yo y emociones", d["yo"] == 8_000, str(d))
    comprobar("cuerpo = voz y oído; canciones aparte", d["cuerpo"] == 90_000 and d["canciones"] == 50_000, str(d))

    for i in range(40):                              # muchas canciones debajo de la que se busca (4c)
        (base / "audios" / f"Zz Relleno {i:02d}.mp3").write_bytes(b"x" * 100)
    raiz = tk.Tk()
    raiz.geometry("720x640")
    enviados = []
    comandos = Falso(supervisor=None, resumen_supervisor=lambda acciones: "", reproductor=None)
    panel = panel_mod.PanelInteraccion(tk, raiz, 720, 560, comandos=comandos, al_enviar=enviados.append)
    panel.marco.pack(fill="both", expand=True)
    girar(raiz)
    e = panel._explorador
    comprobar("ENTORNO montado con su Chat", e is not None and panel.chat is not None and e.chat is panel.chat)

    print("1. Barra lateral")
    comprobar("orden: Chat, Biblioteca musical, Descargar música, Papelera",
              [b.texto for b in e.botones_nav.values()] == ["Chat", "Biblioteca musical", "Descargar música", "Papelera"],
              str([b.texto for b in e.botones_nav.values()]))
    comprobar("las entradas son de la barra nueva (icono y fondo redondeado)",
              all(isinstance(b, tema.ElementoLateral) for b in e.botones_nav.values()))
    comprobar("ya no hay terminal: no queda ningún Text de conversación en la página",
              not hasattr(panel, "terminal"))
    comprobar("las pestañas de arriba son las nuevas", all(isinstance(b, tema.Pestana) for b in panel.botones.values()))

    print("1b. El punto de internet")
    barra = panel.robot.lienzo.master
    derecha = [w for w in barra.pack_slaves() if w.pack_info().get("side") == "right"]
    comprobar("está a la derecha del robot, entre el robot y la fecha",
              derecha.index(panel.etiqueta_reloj) < derecha.index(panel.red.lienzo) < derecha.index(panel.robot.lienzo))
    for estado, color in (("conectado", tema.VERDE), ("inestable", tema.AMBAR), ("sin conexion", tema.ROJO)):
        panel.red.pintar(estado)
        relleno = panel.red.lienzo.itemcget(panel.red.lienzo.find_all()[-1], "fill")
        comprobar(f"{estado}: {color}", relleno == color, relleno)
    panel._vigilante_red = Falso(estado=lambda: "inestable", describir=lambda: "Internet: inestable (ahora 900 ms).",
                                 vuelta=lambda: "inestable")
    panel._vigilar_red()
    comprobar("se pinta con lo que diga el vigilante", panel.red.estado == "inestable")

    print("1c. Modo llamada: la píldora «En llamada»")
    ind = panel.indicador_llamada
    comprobar("sin llamada no se ve", not ind.lienzo.winfo_ismapped())
    panel.llamada(45)
    girar(raiz, 0.3)
    derecha = [w for w in barra.pack_slaves() if w.pack_info().get("side") == "right"]
    comprobar("con llamada aparece, a la izquierda del robot", ind.lienzo.winfo_ismapped()
              and derecha.index(ind.lienzo) > derecha.index(panel.robot.lienzo))
    comprobar("con la cuenta atrás hasta colgar sola", ind.texto in ("En llamada · 0:45", "En llamada · 0:44"), ind.texto)
    colgar = []
    antes_enviar = panel.al_enviar
    panel.al_enviar = colgar.append
    panel._pulsar_llamada()
    panel.al_enviar = antes_enviar
    comprobar("un clic cuelga («fin de la llamada»)", colgar == ["fin de la llamada"], str(colgar))
    panel.llamada(None)
    girar(raiz, 0.3)
    comprobar("al colgar desaparece", not ind.lienzo.winfo_ismapped())

    print("2. El Chat")
    panel.mostrar("explorador")
    girar(raiz)
    comprobar("ENTORNO se abre en el Chat", e._modo_chat and e.botones_nav["chat"].activo)
    panel.registrar("Tú", "pon música")
    panel.registrar("MILLER", "Afirmativo. Reproduciendo Tema - Uno.")
    panel.registrar("MILLER", "Y la cola está vacía.")
    girar(raiz)
    chat = panel.chat
    comprobar("los mensajes llegan al chat", chat.textos()[-3:] == ["pon música", "Afirmativo. Reproduciendo Tema - Uno.",
                                                                    "Y la cola está vacía."], str(chat.textos()))
    filas = [m[0] for m in chat._mensajes[-3:]]
    burbuja = filas[0].winfo_children()[0]
    comprobar("lo suyo va en una burbuja redondeada", isinstance(burbuja, tema.Redondeado))
    comprobar("lo de MILLER lleva su nombre una vez", len(filas[1].winfo_children()) == 2 and len(filas[2].winfo_children()) == 1)
    panel.registrar("Tú", "previsión del equipo")
    girar(raiz, 0.5)
    comprobar("mientras espera la respuesta: escribiendo…", chat._esperando is not None and chat._escribiendo.winfo_ismapped())
    panel.registrar("MILLER", "Al ritmo actual, el disco llega al límite en 10 días.")
    girar(raiz)
    comprobar("al responder, se van los puntos", chat._esperando is None and not chat._escribiendo.winfo_ismapped())
    chat.entrada.insert(0, "qué hora es")
    girar(raiz, 0.2)
    comprobar("con texto, el botón de enviar se enciende y se va la ayuda", not chat.marcador.winfo_ismapped())
    chat.entrada.focus_force()
    girar(raiz, 0.2)
    chat.entrada.event_generate("<Return>")
    girar(raiz)
    comprobar("Intro envía la orden", enviados == ["qué hora es"] and chat.entrada.get() == "", str(enviados))
    comprobar("y la ayuda vuelve con la caja vacía", chat.marcador.winfo_ismapped())
    chat.entrada.focus_force()
    chat.entrada.event_generate("<Up>")
    girar(raiz, 0.2)
    comprobar("↑ recupera la orden anterior", chat.entrada.get() == "qué hora es", chat.entrada.get())
    chat.entrada.delete(0, "end")

    print("3. Aviso de mensajes nuevos")
    e._ir_biblioteca()
    girar(raiz)
    comprobar("al ir a la biblioteca, el Chat se oculta", not e.vista_chat.winfo_ismapped() and e.botones_nav["biblioteca"].activo)
    panel.registrar("MILLER", "Descarga terminada.")
    girar(raiz)
    comprobar("un punto en Chat avisa del mensaje nuevo", e.botones_nav["chat"].aviso)
    e.botones_nav["chat"].invoke()
    girar(raiz)
    comprobar("al volver al Chat, el punto se apaga", not e.botones_nav["chat"].aviso and e.vista_chat.winfo_ismapped())
    e.botones_nav["papelera"].invoke()
    girar(raiz)
    comprobar("Papelera ocupa la zona", e._modo_papelera and not e._modo_chat)
    e.botones_nav["descargar"].invoke()
    girar(raiz)
    comprobar("Descargar música ocupa la zona", e._modo_descarga and not e._modo_chat)
    panel.mostrar(None)
    panel.mostrar("terminal")
    girar(raiz)
    comprobar("abrir «terminal» (nombre antiguo) lleva al Chat", panel.actual == "explorador" and e._modo_chat)

    panel._pulsar_red()
    girar(raiz)
    comprobar("un clic en el punto de internet lo cuenta en el Chat", chat.textos()[-1] == "Internet: inestable (ahora 900 ms).",
              chat.textos()[-1])

    print("4. Buscar y limpiar")
    e.buscar_var.set("tema")
    girar(raiz, 0.5)
    comprobar("buscar desde el Chat pasa a la biblioteca", not e._modo_chat and e.botones_nav["biblioteca"].activo)
    e.buscar_var.set("")
    e.ir_chat()
    panel.limpiar_chat()
    girar(raiz)
    comprobar("«limpia el chat» vacía la conversación y vuelve el saludo",
              chat.cantidad() == 0 and chat._vacio.winfo_ismapped())

    print("4b. Contexto: la barrita, el aviso de chat lleno y su botón")
    chat = panel.chat
    def textos_contexto():
        z = chat.indicador_contexto
        return [z.itemcget(i, "text") for i in z.find_all() if z.type(i) == "text"]
    def colores_contexto():
        z = chat.indicador_contexto
        return [z.itemcget(i, "fill") for i in z.find_all() if z.type(i) == "line"]
    panel.contexto({"uso": 0.34, "porcentaje": 34, "nivel": "normal", "total": 680, "capacidad": 2000, "usadas": 680})
    girar(raiz, 0.3)
    comprobar("la barrita dice cuánto contexto se usa", "Contexto" in textos_contexto() and "34 %" in textos_contexto(),
              str(textos_contexto()))
    comprobar("en verde mientras hay sitio", tema.VERDE in colores_contexto(), str(colores_contexto()))
    comprobar("sin aviso de chat lleno", not chat.aviso_lleno_visible())
    panel.contexto({"uso": 0.85, "porcentaje": 85, "nivel": "aviso", "total": 1700})
    girar(raiz, 0.3)
    comprobar("al acercarse al límite, en ámbar", tema.AMBAR in colores_contexto() and "85 %" in textos_contexto())
    panel.contexto({"uso": 1.0, "porcentaje": 100, "nivel": "lleno", "total": 2100})
    girar(raiz, 0.3)
    comprobar("lleno: en rojo, «lleno»", tema.ROJO in colores_contexto() and "lleno" in textos_contexto(), str(textos_contexto()))
    comprobar("y el chat pide confirmación para limpiarse", chat.aviso_lleno_visible())
    botones = {b.texto: b for b in chat._aviso_lleno.interior.winfo_children()[-1].winfo_children()}
    comprobar("con su botón «Limpiar chat» y «Ahora no»", set(botones) == {"Limpiar chat", "Ahora no"}, str(list(botones)))
    enviados.clear()
    botones["Limpiar chat"].orden()
    girar(raiz, 0.2)
    comprobar("«Limpiar chat» se lo pide a MILLER", enviados == ["limpia el chat"], str(enviados))
    botones["Ahora no"].orden()
    girar(raiz, 0.2)
    comprobar("«Ahora no» lo quita", not chat.aviso_lleno_visible())
    panel.contexto({"uso": 1.0, "porcentaje": 100, "nivel": "lleno", "total": 2300})
    girar(raiz, 0.2)
    comprobar("y no insiste enseguida", not chat.aviso_lleno_visible())
    panel.contexto({"uso": 1.0, "porcentaje": 100, "nivel": "lleno", "total": 2700})
    girar(raiz, 0.2)
    comprobar("vuelve a pedirlo cuando entra otro 25 % de conversación", chat.aviso_lleno_visible())
    panel.contexto({"uso": 0.12, "porcentaje": 12, "nivel": "normal", "total": 2700})
    girar(raiz, 0.2)
    comprobar("tras limpiar (compactado), se va y la barra baja", not chat.aviso_lleno_visible() and "12 %" in textos_contexto())
    enviados.clear()
    chat.indicador_contexto.event_generate("<Button-1>", x=5, y=5)
    girar(raiz, 0.2)
    comprobar("un clic en la barrita pregunta cuánto queda", enviados == ["¿cuánto contexto queda?"], str(enviados))

    print("4d. Al abrir MILLER, el chat recupera la conversación guardada")
    chat.vaciar()
    chat._restaurado = False
    antes_aviso = []
    chat.al_mensaje = antes_aviso.append
    ayer = "2026-12-29T23:10:00"
    panel.restaurar_chat([("Contexto", "Resumen guardado · Hablamos de shakira.", None),
                          ("Tú", "quien es shakira", ayer), ("MILLER", "Shakira es una cantante colombiana.", ayer),
                          ("Tú · voz", "cuantos anos tiene", ayer), ("MILLER", "Tiene 49 años.", ayer)])
    girar(raiz, 0.4)
    comprobar("vuelven el resumen y los mensajes, y una nota de que sigue", chat.textos() == [
        "Resumen guardado · Hablamos de shakira.", "quien es shakira", "Shakira es una cantante colombiana.",
        "cuantos anos tiene", "Tiene 49 años.", "Conversación recuperada: seguimos donde la dejamos."], str(chat.textos()))
    comprobar("no se queda «escribiendo…» ni avisa de mensajes nuevos", chat._esperando is None and not antes_aviso)
    cabeceras = [w.cget("text") for fila, *_ in chat._mensajes for cab in fila.winfo_children()
                 if isinstance(cab, tk.Frame) for w in cab.winfo_children() if isinstance(w, tk.Label)]
    comprobar("los de otro día llevan su fecha y su hora", any(t.startswith("29/12 · ") for t in cabeceras), str(cabeceras))
    burbuja_voz = chat._mensajes[3][0].winfo_children()[0]
    notas = [w.cget("text") for w in burbuja_voz.interior.winfo_children() if isinstance(w, tk.Label)]
    comprobar("lo que fue por voz sigue marcado «Oído por el micrófono»", "Oído por el micrófono" in notas, str(notas))
    panel.restaurar_chat([("Tú", "otra vez", None)])
    girar(raiz, 0.2)
    comprobar("solo se recupera una vez", "otra vez" not in chat.textos())
    chat.al_mensaje = None

    print("4c. Buscar una canción estando abajo en la biblioteca")
    from utilidades import explorador_archivos as ex
    nombres = [x["nombre"] for x in ex.filtrar([{"nombre": n} for n in ("Remix de Uno.mp3", "Uno en vivo.mp3", "Uno.mp3",
                                                                       "Zeta - Unos.mp3", "Otra.mp3")], "uno")]
    comprobar("la más parecida primero: igual, empieza por, una palabra, contiene",
              nombres == ["Uno.mp3", "Uno en vivo.mp3", "Remix de Uno.mp3", "Zeta - Unos.mp3"], str(nombres))
    comprobar("sin distinguir tildes ni separadores", [x["nombre"] for x in ex.filtrar([{"nombre": "Canción_Ñandú-Más.mp3"}],
                                                                                       "cancion nandu mas")] == ["Canción_Ñandú-Más.mp3"])
    e._ir_biblioteca()
    fin = time.monotonic() + 8
    while time.monotonic() < fin and (e._pendientes or len(e._marcos) < 41):
        girar(raiz, 0.2)
    girar(raiz, 0.5)
    e.lienzo_tarjetas.yview_moveto(1.0)
    girar(raiz, 0.3)
    abajo = e.lienzo_tarjetas.yview()[0]
    e.buscar_var.set("uno")
    girar(raiz, 1.0)
    comprobar("estaba abajo del todo", abajo > 0.5, str(abajo))
    comprobar("al buscar, la lista vuelve arriba", e.lienzo_tarjetas.yview()[0] == 0.0, str(e.lienzo_tarjetas.yview()))
    comprobar("la canción buscada sale la primera", e._entradas and e._entradas[0]["nombre"] == "Tema - Uno.mp3",
              str([x["nombre"] for x in e._entradas][:3]))
    tarjeta = e._marcos[0][1]
    comprobar("y se ve (dentro de la zona visible)", tarjeta.winfo_ismapped()
              and 0 <= tarjeta.winfo_y() < e.lienzo_tarjetas.winfo_height(), str(tarjeta.winfo_y()))
    e.buscar_var.set("")
    girar(raiz, 0.8)
    comprobar("al borrar la búsqueda, también desde arriba", e.lienzo_tarjetas.yview()[0] == 0.0)

    print("5b. PERFIL")
    panel.mostrar("perfil")
    fin = time.monotonic() + 8
    while time.monotonic() < fin and (panel._instantanea is None or panel._desglose is None):
        girar(raiz, 0.2)
    girar(raiz, 1.0)
    valores = {k: v.cget("text") for k, v in panel._leyenda.items()}
    comprobar("sin la tarjeta «MILLER por dentro»", not hasattr(panel, "_filas_peso") and not hasattr(panel, "peso_total"))
    comprobar("una sola barra de espacio, sin la barra aparte de consumido", not hasattr(panel, "espacio_barra"))
    comprobar("la leyenda nombra cada color: mente, lo que sabe, voz y oído, canciones y otros (su yo va con otros)",
              list(valores) == ["mente", "saber", "cuerpo", "canciones", "otros"], str(valores))
    comprobar("cada color dice cuánto ocupa", all(v and v != "…" for v in valores.values()), str(valores))
    comprobar("lo que sabe, con el peso medido", valores["saber"].startswith("19,6 KB"), valores["saber"])
    tramos = [i for i in panel.desglose_barra.find_all() if panel.desglose_barra.type(i) in ("rectangle", "polygon")]
    colores = {panel.desglose_barra.itemcget(i, "fill") for i in tramos}
    fusion = dict(panel._desglose)
    fusion["otros"] = fusion.get("otros", 0) + fusion.get("yo", 0)
    con_peso = sum(1 for k, *_ in panel_mod.PARTES_ESPACIO if fusion.get(k, 0))
    comprobar("la barra está repartida en un color por cada parte que ocupa algo", len(colores - {""}) == con_peso,
              f"{len(colores)} colores, {con_peso} partes")
    comprobar("el espacio consumido frente al total", " de " in panel.espacio_texto.cget("text")
              and panel.disco_libre.cget("text").startswith("Disco: "), panel.espacio_texto.cget("text"))
    comprobar("PURGAR y SELLAR siguen ahí", panel.boton_purgar.texto == "Purgar" and panel.boton_sellar.texto == "Sellar")
    inst = panel.inst
    fin = time.monotonic() + 8
    while time.monotonic() < fin and inst.filas is None:
        girar(raiz, 0.2)
    girar(raiz, 0.5)
    comprobar("instalación: el resumen y su barra", " de " in inst.resumen.cget("text") and inst.barra_listos.find_all(),
              inst.resumen.cget("text"))
    comprobar("instalación: cada componente en su celda, en dos columnas",
              len(inst.lista.grid_slaves()) == len(inst.filas) and {int(c.grid_info()["column"]) for c in inst.lista.grid_slaves()} <= {0, 1})
    faltan = inst._faltan()
    comprobar("instalación: el botón principal dice cuánto falta",
              inst.b_instalar.texto == (f"Instalar lo que falta ({faltan})" if faltan else "Todo instalado"), inst.b_instalar.texto)
    comprobar("instalación: el progreso y la bitácora no se ven sin trabajo",
              not inst.progreso.winfo_ismapped() and not inst.bitacora.winfo_ismapped())
    panel.cola.put(("bitacora", "Descargando la voz…"))
    girar(raiz, 0.5)
    comprobar("instalación: la bitácora aparece al escribir en ella", inst.bitacora.winfo_ismapped())
    raiz.destroy()
finally:
    shutil.rmtree(base, ignore_errors=True)

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
