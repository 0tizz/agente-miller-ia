"""MILLER · Previsión del equipo y de la biblioteca: lo que se ve venir antes de que pase.

Como mucho cada 6 horas guarda la medida del día (datos/prevision.json): espacio libre del disco, lo que ocupa y cuántas
canciones tiene la biblioteca, lo que hay en cuarentena y la salud de la batería. Con la tendencia de los últimos 30
días (una recta por mínimos cuadrados) calcula:
- cuándo llega el disco al límite (la reserva que MILLER no toca): «Al ritmo actual, el disco llega al límite en 9 días»;
- cuánto crece la biblioteca y cuándo llena su cuota de archivos;
- cuánto conserva la batería de su capacidad original y, si baja, cuándo estará gastada;
- qué audios pueden fallar antes de que fallen (ya fallaron al sonar, el analizador no pudo leerlos enteros o el
  agente los vio con advertencias).
Solo mide y calcula: nunca borra ni mueve nada. Los avisos los da la iniciativa, siempre con permiso.
"""
import time
import zlib
from datetime import datetime
from pathlib import Path

try:
    import configuracion
except ImportError:
    configuracion = None
try:
    from utilidades import seguridad
except Exception:
    seguridad = None

MB, GB = 1024 ** 2, 1024 ** 3
DIA = 86400.0


def pendiente(puntos):
    """Ritmo por día de una serie [(segundos, valor)] (recta de mínimos cuadrados). None con menos de 3 medidas o si
    no abarcan al menos 2 días: con eso no se puede hablar de ritmo."""
    puntos = [(float(t) / DIA, float(v)) for t, v in puntos if v is not None]
    if len(puntos) < 3 or max(x for x, _ in puntos) - min(x for x, _ in puntos) < 2:
        return None
    n = len(puntos)
    mx, my = sum(x for x, _ in puntos) / n, sum(y for _, y in puntos) / n
    sxx = sum((x - mx) ** 2 for x, _ in puntos)
    if sxx <= 0:
        return None
    return sum((x - mx) * (y - my) for x, y in puntos) / sxx


def _gb(b):
    v = b / GB
    if v >= 10 or abs(v - round(v)) < .05:
        return f"{round(v)} GB"
    return f"{v:.1f}".replace(".", ",") + " GB"


def _dias(n):
    n = max(0, int(round(n)))
    if n == 0:
        return "hoy mismo"
    if n < 60:
        return f"{n} {'día' if n == 1 else 'días'}"
    if n < 730:
        return f"unos {round(n / 30)} meses"
    return f"unos {round(n / 365)} años"


def _lista(nombres):
    nombres = [f"«{n}»" for n in nombres]
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


class Prevision:
    INTERVALO_S = 6 * 3600          # una medida cada 6 h como mucho (la del día se va actualizando)
    DIAS_GUARDADOS, VENTANA_DIAS = 120, 30
    RITMO_MINIMO_DISCO = 50 * MB    # menos de 50 MB al día no es «llenarse»: es ruido
    AVISO_DISCO_DIAS, URGENTE_DISCO_DIAS = 14, 3
    BATERIA_GASTADA = 70.0          # % de la capacidad original por debajo del cual la batería está gastada
    MAX_EN_RIESGO = 5

    def __init__(self, reproductor=None, supervisor=None, ruta=None):
        self.reproductor = reproductor
        self.supervisor = supervisor
        if ruta is None and configuracion is not None:
            ruta = Path(configuracion.RUTA_DATOS) / "prevision.json"
        self.ruta = Path(ruta) if ruta else None
        self._datos = None

    # ------------------------------------------------------------ disco de datos
    def _leer(self):
        if self._datos is None:
            datos = {}
            if self.ruta and seguridad is not None:
                try:
                    datos = seguridad.leer_json(self.ruta, {}) or {}
                except Exception:
                    datos = {}
            datos = datos if isinstance(datos, dict) else {}
            if not isinstance(datos.get("dias"), dict):
                datos["dias"] = {}
            if not isinstance(datos.get("avisados"), list):
                datos["avisados"] = []
            self._datos = datos
        return self._datos

    def _escribir(self):
        if not self.ruta or seguridad is None:
            return
        try:
            seguridad.escribir_json(self.ruta, self._leer())
        except Exception as error:
            print(f"[PREVISION] No se pudo guardar: {error}")

    # ------------------------------------------------------------ medir
    def _supervisor_estado(self):
        try:
            return self.supervisor.obtener_estado() if self.supervisor is not None else {}
        except Exception:
            return {}

    def medir(self):
        """Una medida de ahora: disco, biblioteca, cuarentena y batería."""
        from utilidades import cuota, bateria
        libre, total = cuota.espacio_disco()
        try:
            uso = cuota.uso()
            tope = cuota._limites(uso, libre)["archivos"]
        except Exception:
            uso, tope = {"archivos": None}, None
        canciones = None
        if self.reproductor is not None:
            try:
                canciones = len(self.reproductor.canciones)
            except Exception:
                canciones = None
        salud = None
        try:
            salud = bateria.salud()
        except Exception:
            salud = None
        return {"t": int(time.time()), "libre": int(libre), "total": int(total),
                "archivos": uso.get("archivos"), "tope_archivos": int(tope) if tope else None,
                "canciones": canciones, "cuarentena": self._supervisor_estado().get("en_cuarentena"),
                "bateria": (salud or {}).get("salud"), "ciclos": (salud or {}).get("ciclos")}

    def muestrear(self, forzar=False):
        """Guarda la medida de hoy si hace más de 6 h de la última. True si midió."""
        datos = self._leer()
        ultima = max((int(m.get("t", 0)) for m in datos["dias"].values() if isinstance(m, dict)), default=0)
        if not forzar and time.time() - ultima < self.INTERVALO_S:
            return False
        medida = self.medir()
        datos["dias"][datetime.fromtimestamp(medida["t"]).strftime("%Y-%m-%d")] = medida
        for viejo in sorted(datos["dias"])[:-self.DIAS_GUARDADOS]:
            datos["dias"].pop(viejo, None)
        self._escribir()
        return True

    def _serie(self, campo, ahora=None):
        """[(t, valor)] de los últimos 30 días (y la medida de ahora, si se da)."""
        limite = time.time() - self.VENTANA_DIAS * DIA
        serie = sorted((int(m["t"]), m.get(campo)) for m in self._leer()["dias"].values()
                       if isinstance(m, dict) and m.get("t", 0) >= limite and m.get(campo) is not None)
        if ahora is not None and ahora.get(campo) is not None:
            serie = [p for p in serie if p[0] < ahora["t"] - 3600] + [(ahora["t"], ahora[campo])]
        return serie

    # ------------------------------------------------------------ calcular
    def disco(self, ahora=None):
        """{libre, total, limite, ritmo (bytes/día, negativo = se llena), dias (hasta el límite) o None, medidas}."""
        ahora = ahora or self.medir()
        libre, total = ahora["libre"], ahora["total"]
        reserva = float(getattr(configuracion, "CUOTA_RESERVA_DISCO_MB", 1024)) * MB if configuracion else GB
        critico = float(getattr(configuracion, "CUOTA_CRITICA_DISCO_PCT", .02)) if configuracion else .02
        limite = max(reserva, critico * total)
        serie = self._serie("libre", ahora)
        ritmo = pendiente(serie)
        dias = None
        if libre <= limite:
            dias = 0.0
        elif ritmo is not None and ritmo < -self.RITMO_MINIMO_DISCO:
            dias = (libre - limite) / -ritmo
        return {"libre": libre, "total": total, "limite": limite, "ritmo": ritmo, "dias": dias, "medidas": len(serie)}

    def biblioteca(self, ahora=None):
        """{canciones, por_semana, gb_mes, dias_cuota (hasta llenar su cuota de archivos) o None, cuarentena_30d}."""
        ahora = ahora or self.medir()
        canciones = pendiente(self._serie("canciones", ahora))
        archivos = pendiente(self._serie("archivos", ahora))
        dias_cuota = None
        if archivos and archivos > MB and ahora.get("tope_archivos") and ahora.get("archivos") is not None:
            dias_cuota = max(0.0, (ahora["tope_archivos"] - ahora["archivos"]) / archivos)
        cuarentena = self._serie("cuarentena", ahora)
        crecio = (cuarentena[-1][1] - cuarentena[0][1]) if len(cuarentena) >= 2 else 0
        return {"canciones": ahora.get("canciones"), "por_semana": canciones * 7 if canciones is not None else None,
                "gb_mes": archivos * 30 / GB if archivos is not None else None, "dias_cuota": dias_cuota,
                "cuarentena_30d": max(0, int(crecio))}

    def bateria(self, ahora=None):
        """{salud %, ciclos, gastada, dias (hasta quedar gastada) o None} o None si no hay batería o no se puede leer."""
        ahora = ahora or self.medir()
        if ahora.get("bateria") is None:
            return None
        salud = float(ahora["bateria"])
        ritmo = pendiente(self._serie("bateria", ahora))
        dias = None
        if salud > self.BATERIA_GASTADA and ritmo is not None and ritmo < -.005:
            dias = (salud - self.BATERIA_GASTADA) / -ritmo
        return {"salud": salud, "ciclos": ahora.get("ciclos"), "gastada": salud <= self.BATERIA_GASTADA, "dias": dias}

    def en_riesgo(self):
        """[(nombre, motivo)] de los audios que pueden fallar antes de que fallen."""
        vistos, salida = set(), []
        if self.reproductor is not None and callable(getattr(self.reproductor, "audios_en_riesgo", None)):
            try:
                for nombre, motivo in self.reproductor.audios_en_riesgo():
                    vistos.add(nombre.lower())
                    salida.append((nombre, motivo))
            except Exception:
                pass
        try:
            informe = self.supervisor.obtener_informe() if self.supervisor is not None else {}
        except Exception:
            informe = {}
        for a in (informe or {}).get("advertencias") or []:
            nombre = Path(str(a.get("archivo", ""))).stem
            if nombre and nombre.lower() not in vistos:
                vistos.add(nombre.lower())
                salida.append((nombre, "el agente la vio con fallos al decodificarla"))
        return salida

    # ------------------------------------------------------------ contar
    def _frase_disco(self, d):
        if d["dias"] is not None and d["dias"] < 1:
            return f"El disco ya está en el límite: quedan {_gb(d['libre'])} libres y no toco la reserva."
        if d["dias"] is not None:
            if d["dias"] > 730:
                return f"El disco se llena muy despacio: quedan {_gb(d['libre'])} libres para años."
            return (f"Al ritmo actual, el disco llega al límite en {_dias(d['dias'])}: se llena unos "
                    f"{_gb(-d['ritmo'])} al día y quedan {_gb(d['libre'])} libres.")
        if d["ritmo"] is None:
            return (f"Quedan {_gb(d['libre'])} libres en el disco. Aún no tengo días suficientes medidos para saber a qué "
                    "ritmo se llena: necesito al menos tres.")
        return f"El disco no se está llenando: quedan {_gb(d['libre'])} libres."

    def _frase_biblioteca(self, b):
        n = b["canciones"]
        base = f"La biblioteca tiene {n} canciones" if n is not None else "La biblioteca"
        if b["por_semana"] is None:
            return base + "; aún no sé a qué ritmo crece."
        if b["por_semana"] >= .5:
            frase = f"{base} y crece unas {round(b['por_semana'])} por semana"
            if b["gb_mes"] and b["gb_mes"] >= .05:
                frase += f" ({_gb(b['gb_mes'] * GB)} al mes)"
            if b["dias_cuota"] is not None and b["dias_cuota"] < 365:
                frase += f"; su cuota de archivos se llena en {_dias(b['dias_cuota'])}"
        else:
            frase = f"{base} y casi no crece"
        if b["cuarentena_30d"] >= 3:
            frase += f". El agente apartó {b['cuarentena_30d']} archivos dañados este mes: más de lo normal"
        return frase + "."

    def _frase_bateria(self, b):
        if b is None:
            from utilidades import bateria as _b
            return ("Este equipo no tiene batería." if not _b.estado().get("hay_bateria")
                    else "Este equipo no me deja leer la salud de la batería.")
        frase = f"La batería conserva el {b['salud']:.0f} % de su capacidad original"
        if b.get("ciclos"):
            frase += f" ({b['ciclos']} ciclos)"
        if b["gastada"]:
            return frase + ": está gastada; conviene cambiarla."
        if b["dias"] is not None and b["dias"] < 730:
            return frase + f"; al ritmo actual estará gastada en {_dias(b['dias'])}."
        return frase + "."

    def _frase_riesgo(self, riesgo):
        if not riesgo:
            return "No veo audios con riesgo de fallar."
        nombres = [n for n, _ in riesgo[:self.MAX_EN_RIESGO]]
        resto = len(riesgo) - len(nombres)
        frase = (f"Hay {len(riesgo)} {'audio que puede' if len(riesgo) == 1 else 'audios que pueden'} fallar al sonar: "
                 + _lista(nombres))
        if len(riesgo) == 1:
            frase += f" ({riesgo[0][1]})"
        if resto > 0:
            frase += f" y {resto} más"
        return frase + ". No he tocado ninguno."

    def resumen(self, foco=None):
        """La previsión en palabras. foco: «disco», «biblioteca», «bateria», «audios» o None (todo, en corto)."""
        ahora = self.medir()
        if foco == "disco":
            return self._frase_disco(self.disco(ahora))
        if foco == "biblioteca":
            return self._frase_biblioteca(self.biblioteca(ahora))
        if foco == "bateria":
            return self._frase_bateria(self.bateria(ahora))
        if foco == "audios":
            return self._frase_riesgo(self.en_riesgo())
        partes = [self._frase_disco(self.disco(ahora)), self._frase_biblioteca(self.biblioteca(ahora))]
        b = self.bateria(ahora)
        if b is not None:
            partes.append(self._frase_bateria(b))
        riesgo = self.en_riesgo()
        if riesgo:
            partes.append(self._frase_riesgo(riesgo))
        return " ".join(partes)

    # ------------------------------------------------------------ avisos para la iniciativa
    def avisos(self):
        """[{clave, texto, prioridad, tono}] de lo que conviene contar (con permiso). Con las medidas guardadas, sin
        recorrer el disco otra vez. Cada aviso tiene una clave con fecha: no se repite cada vez que se mira."""
        dias = self._leer()["dias"]
        if not dias:
            return []
        ultima = dias[max(dias)]
        hoy, semana = datetime.now().strftime("%Y-%m-%d"), datetime.now().strftime("%G-%V")
        salida = []
        d = self.disco(ultima)
        if d["dias"] is not None and 0 < d["dias"] <= self.AVISO_DISCO_DIAS:
            urgente = d["dias"] <= self.URGENTE_DISCO_DIAS
            texto = self._frase_disco(d)
            salida.append({"clave": f"prevision:disco:{'urgente:' + hoy if urgente else semana}",
                           "texto": texto[0].lower() + texto[1:], "prioridad": "alta" if urgente else "media",
                           "tono": "malo" if urgente else "neutro"})
        b = self.biblioteca(ultima)
        if b["dias_cuota"] is not None and b["dias_cuota"] <= self.AVISO_DISCO_DIAS:
            salida.append({"clave": f"prevision:cuota:{semana}", "prioridad": "media", "tono": "neutro",
                           "texto": f"al ritmo actual, la cuota de archivos de la biblioteca se llena en "
                                    f"{_dias(b['dias_cuota'])}."})
        bat = self.bateria(ultima)
        if bat is not None and (bat["gastada"] or (bat["dias"] is not None and bat["dias"] <= 60)):
            texto = self._frase_bateria(bat)
            salida.append({"clave": f"prevision:bateria:{datetime.now():%Y-%m}", "prioridad": "baja", "tono": "neutro",
                           "texto": texto[0].lower() + texto[1:]})
        riesgo = self.en_riesgo()
        avisados = set(self._leer()["avisados"])
        nuevos = [(n, m) for n, m in riesgo if n.lower() not in avisados]
        if nuevos:
            huella = zlib.crc32("|".join(sorted(n.lower() for n, _ in nuevos)).encode()) & 0xFFFFFFFF
            texto = self._frase_riesgo(nuevos)
            salida.append({"clave": f"prevision:riesgo:{huella:08x}", "prioridad": "media", "tono": "malo",
                           "texto": texto[0].lower() + texto[1:]})
            self._leer()["avisados"] = (list(avisados) + [n.lower() for n, _ in nuevos])[-300:]
            self._escribir()
        return salida
