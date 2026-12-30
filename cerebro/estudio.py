"""MILLER · ESTUDIO: de noche repasa lo que vivió en el día, lo escribe en la bitácora y, al empezar el día siguiente,
la repasa y ajusta lo que corresponde.

Solo estudia su propio conocimiento: las órdenes del día, lo que no entendió, sus fallos, los recuerdos, la música, los
hábitos y sus creencias. Nunca código.

  estudiar(segundos, parar, nocturno)   las lecciones, repartidas en un rato corto -> la bitácora del día
  repasar(hoy)                          al empezar el día: lee la bitácora de ayer y ajusta (una vez por bitácora)
  bitacora(dia)                         la bitácora de un día (o la última)

Lo que ajusta al repasar, y nada más:
  · una frase que no entendió y que el estudio entendió con seguridad, si la orden no borra, cierra ni abre nada:
    la aprende (la próxima vez la entiende a la primera);
  · los recuerdos nuevos que se relacionan con otros pesan un poco más (no se borra ninguno).

Se guarda en datos/bitacora.json, firmada y solo para uso interno de MILLER (los últimos 30 días). No hay versión de texto.
El día de la bitácora va de NOCHE_HASTA a NOCHE_HASTA: lo de las 2 de la madrugada aún es del día anterior.
"""
import re
import threading
import time
from collections import Counter
from datetime import datetime, time as dtime, timedelta
from pathlib import Path

import configuracion
from utilidades import seguridad
from utilidades.reloj import hora_12_de

DIAS_GUARDADOS = 30
# Órdenes sobre la propia noche: no cuentan entre las «más pedidas» del día.
DE_LA_NOCHE = {"DORMIR"}
# Nombres para las órdenes que no tienen uno en Cerebro.ACCIONES.
NOMBRES = {"HORA": "decir la hora", "FECHA": "decir la fecha", "ESTABLECER_VOLUMEN": "fijar el volumen",
           "SALUDO": "saludar", "REPRODUCIR_CANCION": "poner una canción", "AGREGAR_COLA_AUDIO": "añadir a la cola",
           "GUARDAR_MEMORIA": "guardar un recuerdo", "BUSCAR_MEMORIA": "buscar un recuerdo", "SILENCIAR": "silenciar",
           "QUITAR_SILENCIO": "quitar el silencio", "EMOCION": "contarle cómo estoy"}
MAX_NO_ENTENDIDAS = 8
MAX_IMPORTANTES = 4
MAX_LARGO_PLAZO = 3                  # recuerdos nuevos que, por noche, pasan a la memoria de largo plazo


def hora_de_corte():
    """(hora, minuto) en que empieza el día nuevo de la bitácora: NOCHE_HASTA."""
    try:
        h, m = (int(x) for x in str(getattr(configuracion, "NOCHE_HASTA", "05:00")).split(":"))
        return h % 24, m % 60
    except (TypeError, ValueError):
        return 5, 0


def dia_logico(momento=None):
    """El día al que pertenece un momento. Hasta las 05:00 (NOCHE_HASTA) sigue siendo el día anterior."""
    momento = momento or datetime.now()
    h, m = hora_de_corte()
    return (momento - timedelta(hours=h, minutes=m)).date()


def ventana_del_dia(dia):
    h, m = hora_de_corte()
    inicio = datetime.combine(dia, dtime(h, m))
    return inicio, inicio + timedelta(days=1)


def _momento(texto):
    try:
        return datetime.fromisoformat(str(texto)[:19])
    except (TypeError, ValueError):
        return None


def _en(texto_fecha, inicio, fin):
    m = _momento(texto_fecha)
    return m is not None and inicio <= m < fin


def _corto(texto, n=60):
    texto = str(texto or "").strip()
    return texto if len(texto) <= n else texto[:n - 1].rstrip() + "…"


def _plural(n, singular, plural):
    return singular if n == 1 else plural


def intenciones_seguras():
    """Órdenes que el estudio puede aprender solo: las que MILLER ya ejecuta por parecido (no borran, cierran ni abren
    nada), menos reparar la biblioteca, que toca archivos."""
    try:
        from cerebro.entendimiento import ORDENES
        return frozenset(ORDENES) - {"REPARAR_BIBLIOTECA"}
    except Exception:
        return frozenset()


class Estudio:
    def __init__(self, cerebro, ruta=None):
        self.cerebro = cerebro
        self.ruta = Path(ruta) if ruta else configuracion.RUTA_DATOS / "bitacora.json"
        self._lock = threading.RLock()
        self.estudiando = False
        self.al_informar = None              # callback(texto): la TERMINAL (lo conecta principal.py)

    # ------------------------------------------------------------ lo que necesita del cerebro
    @property
    def memoria(self):
        return getattr(self.cerebro, "memoria", None)

    def _reproductor(self):
        return getattr(getattr(self.cerebro, "comandos", None), "reproductor", None)

    def _aprendizaje(self):
        memoria = self.memoria
        try:
            return memoria._aprendizaje() if memoria is not None else {}
        except Exception:
            return {}

    def _nombre_intencion(self, intencion):
        acciones = getattr(self.cerebro, "ACCIONES", None) or {}
        return NOMBRES.get(intencion) or acciones.get(intencion) or str(intencion).lower().replace("_", " ")

    def informar(self, texto):
        print(f"[ESTUDIO] {texto}")
        if callable(self.al_informar):
            try:
                self.al_informar(texto)
            except Exception:
                pass

    # ------------------------------------------------------------ guardar y leer
    def _leer(self):
        try:
            datos = seguridad.leer_json(self.ruta, {}) if self.ruta.exists() else {}
        except Exception as error:
            print(f"[ESTUDIO] Bitácora ilegible: {error}")
            datos = {}
        if not isinstance(datos, dict) or not isinstance(datos.get("dias"), dict):
            datos = {"dias": {}}
        return datos

    def _escribir(self, datos):
        dias = datos["dias"]
        for viejo in sorted(dias)[:-DIAS_GUARDADOS]:
            dias.pop(viejo, None)
        seguridad.escribir_json(self.ruta, datos)

    def bitacora(self, dia=None):
        """La bitácora de ese día (date o 'AAAA-MM-DD'), o la última que haya. None si no hay."""
        with self._lock:
            dias = self._leer()["dias"]
        if not dias:
            return None
        if dia is None:
            return dias[max(dias)]
        return dias.get(dia.isoformat() if hasattr(dia, "isoformat") else str(dia))

    def _guardar(self, b):
        with self._lock:
            datos = self._leer()
            previa = datos["dias"].get(b["dia"]) or {}
            if previa.get("repaso") and not b.get("repaso"):
                b["repaso"] = previa["repaso"]
            datos["dias"][b["dia"]] = b
            self._escribir(datos)

    # ------------------------------------------------------------ estudiar
    def estudiar(self, segundos=0, parar=None, nocturno=True, dia=None, solo_si_hay=False):
        """Las lecciones del día, repartidas en `segundos` (el rato corto de la noche). Si `parar` se activa (usted se
        despertó), las que faltan se hacen sin pausa: la bitácora siempre se escribe. nocturno=False (al cerrar MILLER o
        al pedirla): sin pausas y sin tocar sus creencias. solo_si_hay: no escribe nada si el día no tuvo nada."""
        dia = dia or dia_logico()
        inicio, fin = ventana_del_dia(dia)
        lecciones = [self._leccion_ordenes, self._leccion_no_entendidas, self._leccion_errores,
                     self._leccion_recuerdos, self._leccion_musica, self._leccion_habitos]
        if nocturno:
            lecciones.append(self._leccion_creencias)
        pausa = max(0.0, float(segundos or 0)) / len(lecciones)
        b = {"dia": dia.isoformat(), "nocturno": bool(nocturno), "empezada": datetime.now().isoformat(timespec="seconds")}
        importantes = []
        self.estudiando = True
        try:
            for leccion in lecciones:
                try:
                    parte, imp = leccion(dia, inicio, fin, b, importantes)
                    b.update(parte)
                    importantes.extend(imp)
                except Exception as error:
                    print(f"[ESTUDIO] Lección {leccion.__name__}: {error}")
                if pausa:
                    if parar is not None:
                        if parar.wait(pausa):
                            pausa = 0.0
                    else:
                        time.sleep(pausa)
        finally:
            self.estudiando = False
        importantes.sort(key=lambda x: -x[0])
        b["importante"] = [texto for _, texto in importantes[:MAX_IMPORTANTES]]
        b["escrita"] = datetime.now().isoformat(timespec="seconds")
        if solo_si_hay and not self._tiene_algo(b):
            return b
        try:
            self._guardar(b)
        except Exception as error:
            print(f"[ESTUDIO] No se pudo guardar la bitácora: {error}")
        return b

    @staticmethod
    def _tiene_algo(b):
        return bool((b.get("ordenes") or {}).get("total") or (b.get("recuerdos") or {}).get("total_nuevos")
                    or (b.get("musica") or {}).get("reproducciones"))

    def _historial_del_dia(self, inicio, fin):
        return [e for e in self._aprendizaje().get("historial", []) if isinstance(e, dict) and _en(e.get("fecha"), inicio, fin)]

    # -- 1. Órdenes: cuántas, cuántas bien, cuáles
    def _leccion_ordenes(self, dia, inicio, fin, b, importantes):
        hist = self._historial_del_dia(inicio, fin)
        total = len(hist)
        bien = sum(1 for e in hist if e.get("ok", True) and e.get("intencion") != "DESCONOCIDA")
        top = Counter(e.get("intencion") for e in hist
                      if e.get("intencion") not in DE_LA_NOCHE | {None, "DESCONOCIDA"}).most_common(3)
        horas = sorted(m for m in (_momento(e.get("fecha")) for e in hist) if m)
        parte = {"ordenes": {"total": total, "bien": bien, "top": [[self._nombre_intencion(i), n] for i, n in top],
                             "primera": horas[0].strftime("%H:%M") if horas else "",
                             "ultima": horas[-1].strftime("%H:%M") if horas else ""}}
        imp = []
        if total:
            pct = round(100 * bien / total)
            if pct < 70:
                imp.append((0.8, f"Solo cumplí {bien} de {total} órdenes ({pct} %): me costó entenderle."))
            else:
                imp.append((0.5, f"Cumplí {bien} de {total} órdenes ({pct} %)."))
        return parte, imp

    # -- 2. Lo que no entendió: ¿lo entiende ahora, con lo que sabe?
    def _leccion_no_entendidas(self, dia, inicio, fin, b, importantes):
        hist = self._historial_del_dia(inicio, fin)
        cuenta = Counter(re.sub(r"^miller\s+", "", str(e.get("entrada") or "")).strip()
                         for e in hist if e.get("intencion") == "DESCONOCIDA")
        lista, imp = [], []
        for frase, veces in cuenta.most_common():
            if len(frase) < 3 or len(lista) >= MAX_NO_ENTENDIDAS:
                continue
            propuesta = self.reentender(frase)
            lista.append({"frase": frase, "veces": veces, "propuesta": propuesta})
            if propuesta and propuesta.get("certeza") == "segura":
                imp.append((0.9, f"Entendí por fin «{_corto(frase, 40)}»: era «{_corto(propuesta['orden'], 40)}»."))
            elif veces >= 2:
                imp.append((0.6, f"Sigo sin entender «{_corto(frase, 40)}»; la oí {veces} veces."))
        return {"no_entendidas": lista}, imp[:3]

    def reentender(self, frase):
        """Lo que hoy entendería de una frase que no entendió, sin ejecutar ni aprender nada.
        {'orden', 'intencion', 'via', 'certeza'} o None."""
        c, memoria = self.cerebro, self.memoria
        t = re.sub(r"^miller\s+", "", str(frase or "")).strip()
        if not t:
            return None
        try:
            if memoria is not None and memoria.alias_para(t):
                return None                                   # ya la aprendió: no hay nada que proponer
        except Exception:
            pass
        detectar = getattr(c, "detectar_intencion", None)
        if not callable(detectar):
            return None

        def conocida(orden, via, certeza="segura"):
            intencion = detectar(orden)
            if intencion in ("DESCONOCIDA", "PREGUNTA_INTERNET", "SALUDO"):
                return None
            return {"orden": orden, "intencion": intencion, "via": via, "certeza": certeza}

        try:
            r = conocida(t, "reglas")
            if r:
                return r
            parecida = memoria.similar_conocida(t) if memoria is not None else None
            if parecida:
                return {"orden": parecida[0], "intencion": parecida[1], "via": "parecida a una orden cumplida",
                        "certeza": "segura"}
            corregida = c.corregir_patron(t) if callable(getattr(c, "corregir_patron", None)) else None
            if corregida:
                return {"orden": corregida[0], "intencion": corregida[1], "via": "palabras mal oídas", "certeza": "segura"}
            from cerebro import variantes
            for variante in variantes.candidatos(t):
                r = conocida(variante, "otra forma de decirlo")
                if r:
                    return r
            sentido = c.interpretar(t) if callable(getattr(c, "interpretar", None)) else None
            if sentido and sentido.get("orden"):
                return {"orden": sentido["orden"], "intencion": sentido.get("intencion"), "via": "significado",
                        "certeza": sentido.get("certeza") or "duda"}
        except Exception as error:
            print(f"[ESTUDIO] No pude volver a pensar «{t}»: {error}")
        return None

    # -- 3. Fallos repetidos
    def _leccion_errores(self, dia, inicio, fin, b, importantes):
        errores = [e for e in self._aprendizaje().get("errores", []) if isinstance(e, dict) and _en(e.get("fecha"), inicio, fin)]
        cuenta = Counter(e.get("intencion") for e in errores if e.get("intencion"))
        lista = [{"intencion": i, "accion": self._nombre_intencion(i), "veces": n} for i, n in cuenta.most_common(5)]
        imp = [(0.7, f"Fallé {x['veces']} veces al {x['accion']}.") for x in lista if x["veces"] >= 2][:2]
        return {"errores": lista}, imp

    # -- 4. Recuerdos nuevos y con qué se relacionan
    def _leccion_recuerdos(self, dia, inicio, fin, b, importantes):
        memoria = self.memoria
        recuerdos = list(getattr(memoria, "memoria", []) or [])
        nuevos = [r for r in recuerdos if isinstance(r, dict) and _en(r.get("fecha"), inicio, fin) and r.get("contenido")]
        conexiones = []
        if nuevos:
            try:
                from cerebro.memoria import Conexiones
                red = Conexiones(memoria)
                for r in nuevos[:10]:
                    for otro in red.asociados(r["contenido"], limite=3):
                        if otro != r["contenido"]:
                            conexiones.append([r["contenido"], otro])
                            break
            except Exception as error:
                print(f"[ESTUDIO] Conexiones: {error}")
        largo = self._a_largo_plazo(nuevos, conexiones)
        parte = {"recuerdos": {"total_nuevos": len(nuevos), "nuevos": [r["contenido"] for r in nuevos[:5]],
                               "conexiones": conexiones[:5], "largo_plazo": largo}}
        imp = []
        if nuevos:
            n = len(nuevos)
            imp.append((0.75, f"Guardé {n} {_plural(n, 'recuerdo nuevo', 'recuerdos nuevos')}: «{_corto(nuevos[0]['contenido'], 50)}»."))
        if conexiones:
            a, c = conexiones[0]
            imp.append((0.7, f"Relacioné «{_corto(a, 40)}» con «{_corto(c, 40)}»."))
        if largo:
            imp.append((0.8, f"A largo plazo guardé «{_corto(largo[0], 50)}»."))
        return parte, imp

    def _a_largo_plazo(self, nuevos, conexiones):
        """Decide qué recuerdos nuevos del día merecen la memoria de largo plazo: los que se relacionan con otros recuerdos
        (lo que encaja con lo que ya sabe). Con la importancia protegida no se olvidan por el paso del tiempo."""
        memoria = self.memoria
        if memoria is None or not conexiones:
            return []
        unidos = {texto for par in conexiones for texto in par}
        protegida = float(getattr(memoria, "IMPORTANCIA_PROTEGIDA", 1.5))
        guardados = []
        for r in nuevos:
            if r.get("contenido") not in unidos or len(guardados) >= MAX_LARGO_PLAZO:
                continue
            try:
                actual = float(r.get("importancia", 1.0))
            except (TypeError, ValueError):
                actual = 1.0
            r["importancia"] = max(actual, protegida)
            r["largo_plazo"] = True
            guardados.append(r["contenido"])
        if guardados:
            try:
                memoria.guardar_archivo()
            except Exception as error:
                print(f"[ESTUDIO] No se guardó la memoria de largo plazo: {error}")
        return guardados

    # -- 5. La música del día
    def _leccion_musica(self, dia, inicio, fin, b, importantes):
        rep = self._reproductor()
        if rep is None:
            return {}, []
        resumen = rep.resumen_dia(dia) if callable(getattr(rep, "resumen_dia", None)) else None
        acierto = rep.acierto_red("red") if callable(getattr(rep, "acierto_red", None)) else None
        if not resumen:
            return {"musica": {"reproducciones": 0, "acierto": list(acierto) if acierto else None}}, []
        musica = {"reproducciones": int(resumen.get("reproducciones") or 0), "minutos": round(float(resumen.get("minutos") or 0)),
                  "saltos": int(resumen.get("saltos") or 0), "top": list(resumen.get("top") or [])[:3],
                  "acierto": list(acierto) if acierto else None}
        imp = []
        r, s = musica["reproducciones"], musica["saltos"]
        if r:
            mas = f"; la más oída: {musica['top'][0]}" if musica["top"] else ""
            imp.append((0.55, f"Sonaron {r} {_plural(r, 'canción', 'canciones')} ({musica['minutos']} min){mas}."))
        if r >= 4 and s * 2 > r:
            imp.append((0.65, f"Saltó {s} de {r} canciones: debo afinar lo que elijo."))
        return {"musica": musica}, imp

    # -- 6. Hábitos: la misma orden, a la misma hora, varios días
    def _leccion_habitos(self, dia, inicio, fin, b, importantes):
        from cerebro.memoria import Rutinas
        patrones = Rutinas().detectar(self._aprendizaje().get("historial", []))
        habitos = [{"intencion": p["intencion"], "hora": p["hora"], "frase": p["frase"], "dias": p["dias"]} for p in patrones[:3]]
        anterior = self.bitacora(dia - timedelta(days=1)) or {}
        vistos = {(h.get("intencion"), h.get("hora")) for h in anterior.get("habitos") or []}
        imp = [(0.65, f"Descubrí un hábito: a las {hora_12_de(h['hora'])} suele pedir «{_corto(h['frase'], 40)}».")
               for h in habitos if (h["intencion"], h["hora"]) not in vistos][:1]
        return {"habitos": habitos}, imp

    # -- 7. Lo que cree (solo de noche): reflexión del yo
    def _leccion_creencias(self, dia, inicio, fin, b, importantes):
        ser = getattr(self.cerebro, "ser", None)
        if ser is None or not callable(getattr(ser, "estudiar", None)):
            return {}, []
        resumen = "; ".join(t for _, t in sorted(importantes, key=lambda x: -x[0])[:3])
        creencias = ser.estudiar(resumen)
        imp = [(0.85, f"Ahora creo que {c}.") for c in creencias.get("nuevas", [])][:2]
        return {"creencias": creencias}, imp

    # ------------------------------------------------------------ repasar (al empezar el día)
    def repasar(self, hoy=None):
        """Lee la bitácora más reciente de un día anterior y, si aún no la repasó, ajusta lo que corresponde.
        Devuelve el repaso {'fecha', 'dia', 'ajustes'} o None si no había nada que repasar."""
        hoy = hoy or dia_logico()
        with self._lock:
            datos = self._leer()
            anteriores = [d for d in datos["dias"] if d < hoy.isoformat()]
            if not anteriores:
                return None
            clave = max(anteriores)
            b = datos["dias"][clave]
            if b.get("repaso"):
                return None
            ajustes = self._ajustar(b)
            b["repaso"] = {"fecha": datetime.now().isoformat(timespec="seconds"),
                           "ajustes": ajustes or ["nada que cambiar: lo de ayer sigue en pie"]}
            try:
                self._escribir(datos)
            except Exception as error:
                print(f"[ESTUDIO] No se pudo guardar el repaso: {error}")
        ser = getattr(self.cerebro, "ser", None)
        if ajustes and ser is not None and callable(getattr(ser, "repasar", None)):
            try:
                ser.repasar(ajustes)
            except Exception as error:
                print(f"[ESTUDIO] El yo no anotó el repaso: {error}")
        puntos = (b.get("importante") or [])[:3]              # lo más importante del día anterior, para el repaso
        return dict(b["repaso"], dia=clave, puntos=puntos)

    def _ajustar(self, b):
        memoria = self.memoria
        if memoria is None:
            return []
        ajustes, seguras = [], intenciones_seguras()
        for ne in b.get("no_entendidas") or []:
            p = ne.get("propuesta") or {}
            frase = ne.get("frase")
            if not frase or p.get("certeza") != "segura" or p.get("via") == "reglas" or p.get("intencion") not in seguras:
                continue
            try:
                if memoria.alias_para(frase):
                    continue
                if memoria.aprender_alias(frase, p["orden"], p["intencion"], "estudio nocturno"):
                    ajustes.append(f"«{_corto(frase, 40)}» ahora significa «{_corto(p['orden'], 40)}»")
            except Exception as error:
                print(f"[ESTUDIO] No aprendí «{frase}»: {error}")
        unidos = {texto for par in (b.get("recuerdos") or {}).get("conexiones") or [] for texto in par}
        reforzados = 0
        for r in getattr(memoria, "memoria", []) or []:
            if isinstance(r, dict) and r.get("contenido") in unidos:
                try:
                    r["importancia"] = round(min(2.0, float(r.get("importancia", 1.0)) + 0.1), 3)
                    reforzados += 1
                except (TypeError, ValueError):
                    continue
        if reforzados:
            try:
                memoria.guardar_archivo()
            except Exception:
                pass
            ajustes.append(f"reforcé {reforzados} {_plural(reforzados, 'recuerdo que se relaciona', 'recuerdos que se relacionan')} con otros")
        return ajustes
