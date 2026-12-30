"""MILLER · RECORDAR: todo lo que MILLER sabe y cómo habla de ello.

  Memoria     los recuerdos y lo aprendido, en disco (datos/memoria.json): alias, sinónimos, horarios, plan de olvido.
  Conexiones  qué recuerdos se relacionan entre sí.
  Rutinas     hábitos: la misma orden, a la misma hora, varios días.
  Recuerdos   la parte del cerebro que contesta sobre la memoria (Cerebro hereda de ella) y el corto plazo.
"""
import re
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

import configuracion
from utilidades import seguridad
from utilidades.texto import sin_tildes
from cerebro.ventana_contexto import VentanaContexto

def _ruta_memoria_defecto():
    try:
        from configuracion import RUTA_MEMORIA
        return RUTA_MEMORIA
    except Exception:
        return Path(__file__).resolve().parent.parent / "datos" / "memoria.json"


@lru_cache(maxsize=4096)
def _normalizar(texto):
    return re.sub(r"\s+", " ", re.sub(r"[.,;:!?¡¿]+", " ", sin_tildes(texto))).strip()

# Palabras que no distinguen un recuerdo de otro: si solo coinciden estas, no se parecen en nada.
VACIAS = frozenset("""el la los las un una unos unas de del al a ante bajo con contra desde en entre hacia hasta para por
segun sin sobre tras y o u e ni que quien cual cuyo como cuando donde mi mis tu tus su sus me te se nos les lo yo tu el
ella ellos ellas usted ustedes es son fue era ser estar esta este esto estos estas eso esa ese hay ha han he has muy mas
menos tambien tampoco si no ya pero aunque porque pues entonces señor miller""".split())


def _raiz(palabra):
    """La parte estable de una palabra: así «llaves» encuentra «llave» y «guardé» encuentra «guardar»."""
    palabra = palabra.rstrip("s") if len(palabra) > 4 else palabra
    for final in ("mente", "cion", "ando", "iendo", "ado", "ido", "aba", "ar", "er", "ir", "es", "e", "a", "o"):
        if len(palabra) > len(final) + 3 and palabra.endswith(final):
            return palabra[:-len(final)]
    return palabra


class Memoria:
    PORCENTAJE_SIMILITUD = 0.85
    MAX_RECUERDOS_RELEVANTES = 5
    RELEVANCIA_MINIMA = 0.18            # por debajo, el recuerdo no tiene nada que ver con la pregunta: no se saca
    def __init__(self, ruta=None):
        self.ruta = Path(ruta) if ruta else _ruta_memoria_defecto()
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.memoria = []
        self.aprendizaje = self._aprendizaje_vacio()
        self.cargar()
    def cargar(self):
        try:
            if not self.ruta.exists():
                self.memoria = []
                self.guardar_archivo()
                return
            contenido = seguridad.leer_json(self.ruta, None)
            if isinstance(contenido, list):              # formato antiguo: solo recuerdos
                self.memoria = contenido
                self.normalizar_recuerdos_antiguos()
                self.guardar_archivo()
            elif isinstance(contenido, dict):
                self.memoria = [r for r in contenido.get("recuerdos", []) if isinstance(r, dict)]
                self.aprendizaje = contenido.get("aprendizaje")
                self._aprendizaje()
                self.normalizar_recuerdos_antiguos()
            else:
                self.memoria = []
        except Exception as error:
            print(f"[MEMORIA] Error cargando: {error}")
            self.memoria = []
            try:                                          # conserva el archivo dañado en lugar de pisarlo
                if self.ruta.exists():
                    self.ruta.replace(self.ruta.with_name(f"memoria_corrupta_{datetime.now():%Y%m%d_%H%M%S}.json"))
            except OSError:
                pass
    def normalizar_recuerdos_antiguos(self):
        cambios = False
        for recuerdo in self.memoria:
            if "importancia" not in recuerdo:
                recuerdo["importancia"] = 1.0
                cambios = True
            if "frecuencia" not in recuerdo:
                recuerdo["frecuencia"] = 0
                cambios = True
            if "ultimo_acceso" not in recuerdo:
                recuerdo["ultimo_acceso"] = recuerdo.get("fecha", datetime.now().isoformat())
                cambios = True
            if "categoria" not in recuerdo:
                recuerdo["categoria"] = "general"
                cambios = True
        if cambios:
            self.guardar_archivo()
    def guardar_archivo(self):
        try:
            datos = {"version": 2, "recuerdos": self.memoria, "aprendizaje": self._aprendizaje(),
                     "actualizada": datetime.now().isoformat(timespec="seconds")}
            seguridad.escribir_json(self.ruta, datos)
            self._pendientes_guardar = 0
            return True
        except Exception as error:
            print(f"[MEMORIA] Error guardando: {error}")
            return False
    def normalizar_texto(self, texto):
        return _normalizar(texto) if texto is not None else ""
    def obtener_palabras(self, texto):
        texto = self.normalizar_texto(texto)
        return texto.split() if texto else []
    def palabras_utiles(self, texto):
        """Las palabras que de verdad dicen algo, por su raíz: sin artículos, preposiciones ni muletillas."""
        return {_raiz(p) for p in self.obtener_palabras(texto) if p not in VACIAS and len(p) > 2}
    def calcular_similitud(self, texto1, texto2):
        """Devuelve una similitud entre 0.0 y 1.0."""
        texto1, texto2 = self.normalizar_texto(texto1), self.normalizar_texto(texto2)
        if not texto1 or not texto2:
            return 0.0
        if texto1 == texto2:
            return 1.0
        directa = SequenceMatcher(None, texto1, texto2).ratio()
        palabras1, palabras2 = set(self.obtener_palabras(texto1)), set(self.obtener_palabras(texto2))
        similitud_palabras = len(palabras1 & palabras2) / len(palabras1 | palabras2) if palabras1 and palabras2 else 0.0
        return directa * 0.65 + similitud_palabras * 0.35
    def uno_contiene_al_otro(self, texto1, texto2):
        """Detecta si un recuerdo es una versión incompleta del otro."""
        texto1, texto2 = self.normalizar_texto(texto1), self.normalizar_texto(texto2)
        return bool(texto1 and texto2 and (texto1 in texto2 or texto2 in texto1))
    def es_mas_completo(self, nuevo, existente):
        nuevo, existente = self.normalizar_texto(nuevo), self.normalizar_texto(existente)
        palabras_nuevo, palabras_existente = len(nuevo.split()), len(existente.split())
        if palabras_nuevo != palabras_existente:
            return palabras_nuevo > palabras_existente
        return len(nuevo) > len(existente)
    def buscar_similar(self, contenido, categoria="general"):
        contenido, categoria = self.normalizar_texto(contenido), self.normalizar_texto(categoria)
        resultados = []
        for recuerdo in self.memoria:
            existente = recuerdo.get("contenido", "")
            categoria_existente = self.normalizar_texto(recuerdo.get("categoria", "general"))
            if categoria and categoria != "general" and categoria_existente != categoria:
                continue
            similitud = self.calcular_similitud(contenido, existente)
            contiene = self.uno_contiene_al_otro(contenido, existente)
            if similitud >= self.PORCENTAJE_SIMILITUD or contiene:
                resultados.append({"recuerdo": recuerdo, "similitud": similitud})
        return resultados
    def obtener_nuevo_id(self):
        ids = []
        for recuerdo in self.memoria:
            try:
                ids.append(int(recuerdo.get("id", 0)))
            except (ValueError, TypeError):
                pass
        return max(ids) + 1 if ids else 1
    def guardar_recuerdo(self, contenido, categoria="general"):
        self.ultimo_error = ""
        if seguridad.es_peligroso(contenido):
            seguridad.alerta("Recuerdo rechazado: contenía órdenes de sistema.")
            return False
        contenido = seguridad.sanear_conocimiento(contenido, 400)
        categoria = seguridad.sanear_conocimiento(categoria, 40)
        contenido, categoria = self.normalizar_texto(contenido), self.normalizar_texto(categoria)
        if not contenido:
            return False
        if not categoria:
            categoria = "general"
        similares = self.buscar_similar(contenido, categoria)
        if similares:
            similares.sort(key=lambda elemento: elemento["similitud"], reverse=True)
            for elemento in similares:
                existente = elemento["recuerdo"]
                contenido_existente = existente.get("contenido", "")
                if self.es_mas_completo(contenido, contenido_existente):
                    existente["contenido"] = contenido
                    existente["categoria"] = categoria
                    existente["fecha"] = datetime.now().isoformat()
                    existente["importancia"] = max(float(existente.get("importancia", 1.0)), 1.0)
                    print("[MEMORIA] Recuerdo actualizado con información más completa.")
                    return self.guardar_archivo()
                print("[MEMORIA] Recuerdo similar detectado. Se conserva el más completo.")
                return True
        if not self._hay_margen():
            self.ultimo_error = "disco"
            print("[MEMORIA] Sin margen en el disco: no guardo recuerdos nuevos.")
            return False
        ahora = datetime.now().isoformat()
        self.memoria.append({
            "id": self.obtener_nuevo_id(),
            "contenido": contenido,
            "categoria": categoria,
            "fecha": ahora,
            "importancia": 1.0,
            "frecuencia": 0,
            "ultimo_acceso": ahora
        })
        print("[MEMORIA] Nuevo recuerdo guardado.")
        return self.guardar_archivo()
    @staticmethod
    def _hay_margen():
        try:
            from utilidades import cuota
            return cuota.puede_guardar(4096)
        except Exception:
            return True

    def registrar_acceso(self, recuerdo):
        if not recuerdo:
            return
        try:
            frecuencia = int(recuerdo.get("frecuencia", 0))
        except (ValueError, TypeError):
            frecuencia = 0
        recuerdo["frecuencia"] = frecuencia + 1
        recuerdo["ultimo_acceso"] = datetime.now().isoformat()
        try:
            importancia = float(recuerdo.get("importancia", 1.0))
        except (ValueError, TypeError):
            importancia = 1.0
        recuerdo["importancia"] = min(importancia + 0.05, 2.0)
    def calcular_recencia(self, recuerdo):
        fecha_texto = recuerdo.get("ultimo_acceso", recuerdo.get("fecha", ""))
        try:
            fecha = datetime.fromisoformat(fecha_texto)
        except (ValueError, TypeError):
            return 0.5
        dias = max((datetime.now() - fecha).total_seconds() / 86400, 0)
        return 1 / (1 + dias / 30)
    def calcular_relevancia(self, recuerdo, consulta=""):
        contenido = self.normalizar_texto(recuerdo.get("contenido", ""))
        consulta_normal = self.normalizar_texto(consulta)
        if consulta_normal:
            similitud = self.calcular_similitud(contenido, consulta_normal)
            # Solo cuentan las palabras con significado y por su raíz: «¿dónde están mis llaves?» encuentra
            # «guardé la llave en el cajón», aunque ni una palabra coincida letra por letra.
            utiles_consulta = self.palabras_utiles(consulta_normal)
            utiles_contenido = self.palabras_utiles(contenido)
            if utiles_consulta:
                coincidencia = len(utiles_consulta & utiles_contenido) / len(utiles_consulta)
            else:                                        # la pregunta era todo muletillas: se mira como antes
                palabras_consulta = set(self.obtener_palabras(consulta_normal))
                coincidencia = (len(palabras_consulta & set(self.obtener_palabras(contenido))) / len(palabras_consulta)
                                if palabras_consulta else 0.0)
            categoria = self.normalizar_texto(recuerdo.get("categoria", ""))
            if categoria and categoria != "general" and _raiz(categoria) in utiles_consulta:
                coincidencia = min(1.0, coincidencia + 0.3)      # pregunta por el tema del recuerdo
        else:
            similitud = coincidencia = 0.0
        try:
            importancia = float(recuerdo.get("importancia", 1.0))
        except (ValueError, TypeError):
            importancia = 1.0
        importancia = min(importancia / 2.0, 1.0)
        try:
            frecuencia = int(recuerdo.get("frecuencia", 0))
        except (ValueError, TypeError):
            frecuencia = 0
        frecuencia = min(frecuencia / 10.0, 1.0)
        recencia = self.calcular_recencia(recuerdo)
        if consulta:
            return (similitud * 0.35 + coincidencia * 0.35 +
                    importancia * 0.12 + frecuencia * 0.08 + recencia * 0.10)
        return importancia * 0.45 + frecuencia * 0.25 + recencia * 0.30
    def viene_al_caso(self, recuerdo, consulta):
        """¿Este recuerdo habla de lo que usted pregunta? Tienen que compartir algo con significado (no «el», «de»…),
        o decir casi lo mismo. Sin esto, cualquier recuerdo reciente salía en cualquier pregunta."""
        utiles = self.palabras_utiles(consulta)
        if not utiles:
            return True                                   # pregunta sin palabras propias: no hay nada que exigir
        suyas = (self.palabras_utiles(recuerdo.get("contenido", ""))
                 | self.palabras_utiles(recuerdo.get("categoria", "")))
        if utiles & suyas:
            return True
        return self.calcular_similitud(recuerdo.get("contenido", ""), consulta) >= 0.6

    def recuperar_relevantes(self, consulta="", limite=None):
        if limite is None:
            limite = self.MAX_RECUERDOS_RELEVANTES
        try:
            limite = int(limite)
        except (ValueError, TypeError):
            limite = self.MAX_RECUERDOS_RELEVANTES
        limite = max(limite, 1)
        candidatos = [
            {"recuerdo": recuerdo, "relevancia": self.calcular_relevancia(recuerdo, consulta)}
            for recuerdo in self.memoria
        ]
        candidatos.sort(key=lambda elemento: elemento["relevancia"], reverse=True)
        if consulta:
            # Con una pregunta concreta, un recuerdo que no tiene nada que ver no se saca: antes salían los 5 primeros
            # aunque ninguno hablara del tema, y MILLER contestaba con algo que no venía a cuento.
            candidatos = [e for e in candidatos
                          if e["relevancia"] >= self.RELEVANCIA_MINIMA and self.viene_al_caso(e["recuerdo"], consulta)]
        resultados = []
        for elemento in candidatos[:limite]:
            recuerdo = elemento["recuerdo"]
            self.registrar_acceso(recuerdo)
            resultados.append(recuerdo)
        if resultados:
            self.guardar_archivo()
        return resultados
    def obtener_recuerdos(self):
        return self.memoria.copy()
    def buscar_recuerdo(self, consulta):
        """Los recuerdos que hablan de eso: primero los que lo dicen con esas mismas palabras y, si no hay ninguno,
        los que comparten lo que la pregunta tiene de propio (por la raíz de cada palabra)."""
        consulta = self.normalizar_texto(consulta)
        if not consulta:
            return []
        exactos = [
            recuerdo for recuerdo in self.memoria
            if consulta in self.normalizar_texto(recuerdo.get("contenido", ""))
            or consulta in self.normalizar_texto(recuerdo.get("categoria", ""))
        ]
        if exactos:
            return exactos
        utiles = self.palabras_utiles(consulta)
        if not utiles:
            return []
        parecidos = []
        for recuerdo in self.memoria:
            suyas = self.palabras_utiles(recuerdo.get("contenido", "")) | self.palabras_utiles(recuerdo.get("categoria", ""))
            comunes = len(utiles & suyas)
            if comunes:
                parecidos.append((comunes / len(utiles), recuerdo))
        parecidos.sort(key=lambda par: par[0], reverse=True)
        return [recuerdo for puntos, recuerdo in parecidos if puntos >= 0.5]
    def buscar_por_tema(self, tema):
        tema = self.normalizar_texto(tema)
        if not tema:
            return []
        resultados = [
            recuerdo for recuerdo in self.memoria
            if self.normalizar_texto(recuerdo.get("categoria", "")) == tema
        ]
        if resultados:
            return resultados
        return [
            recuerdo for recuerdo in self.memoria
            if tema in self.normalizar_texto(recuerdo.get("categoria", ""))
            or tema in self.normalizar_texto(recuerdo.get("contenido", ""))
        ]
    def cantidad_recuerdos(self):
        return len(self.memoria)
    def limpiar(self):
        self.memoria = []
        return self.guardar_archivo()
    MAX_HISTORIAL, MAX_LISTA, MAX_FRASES = 400, 30, 8          # 400: cabe un día entero para la bitácora
    _FALLO = re.compile(r"^(negativo|fallo|sin conexion|error|orden no|instruccion no|pregunta no|solicitud fuera|"
                        r"informacion insuficiente|no puedo|no identifico|consulta ambigua|orden ambigua|faltan datos)")
    @staticmethod
    def _aprendizaje_vacio():
        return {"sesiones": {"total": 0, "inicio_actual": None, "ultima_fin": None, "minutos_totales": 0.0},
                "comandos": {}, "horario": {}, "dias": {}, "musica": {"pedidas": {}, "escuchadas": {}, "artistas": {},
                "volumen": {"promedio": None, "muestras": 0}, "descargas": []}, "aplicaciones": {}, "sitios": {},
                "internet": [], "no_entendidas": {}, "errores": [], "historial": [], "alias": {}, "candidatos_alias": {}, "sinonimos": {}, "candidatos_sinonimos": {}, "olvidados": [], "ultimo_olvido": {},
                "habitos": {}, "rutinas_respuesta": {}}
    def _aprendizaje(self):
        base = self._aprendizaje_vacio()
        datos = getattr(self, "aprendizaje", None)
        if not isinstance(datos, dict):
            self.aprendizaje = base
            return base
        for clave, valor in base.items():             # completa claves que falten (versiones anteriores)
            if not isinstance(datos.get(clave), type(valor)):
                datos[clave] = valor
        for clave, valor in base["musica"].items():
            if not isinstance(datos["musica"].get(clave), type(valor)):
                datos["musica"][clave] = valor
        return datos
    @staticmethod
    def _sumar(diccionario, clave, limite=200):
        clave = str(clave or "").strip()[:120]
        if not clave:
            return
        diccionario[clave] = diccionario.get(clave, 0) + 1
        if len(diccionario) > limite:                 # conserva solo lo más frecuente
            for k, _ in sorted(diccionario.items(), key=lambda x: x[1])[:len(diccionario) - limite]:
                diccionario.pop(k, None)
    def _recortar(self, lista, maximo=None):
        maximo = maximo or self.MAX_LISTA
        del lista[:-maximo]
    def iniciar_sesion(self):
        a = self._aprendizaje()
        a["sesiones"]["total"] += 1
        a["sesiones"]["inicio_actual"] = datetime.now().isoformat(timespec="seconds")
        self.guardar_archivo()
        self._plan_diario()
    def finalizar_sesion(self):
        a = self._aprendizaje()
        ahora = datetime.now()
        inicio = a["sesiones"].get("inicio_actual")
        try:
            a["sesiones"]["minutos_totales"] = round(a["sesiones"].get("minutos_totales", 0)
                                                     + (ahora - datetime.fromisoformat(inicio)).total_seconds() / 60, 1)
        except (TypeError, ValueError):
            pass
        a["sesiones"]["ultima_fin"], a["sesiones"]["inicio_actual"] = ahora.isoformat(timespec="seconds"), None
        self.guardar_archivo()
    def aprender(self, entrada, intencion, respuesta, entidad=None, contexto=None):
        """Registra una interacción completa. contexto: datos del sistema (canción actual, volumen...)."""
        try:
            a, ahora = self._aprendizaje(), datetime.now()
            contexto = contexto or {}
            intencion = str(intencion or "DESCONOCIDA")
            respuesta = str(respuesta or "")
            ok = not self._FALLO.match(self.normalizar_texto(respuesta))
            fecha = ahora.isoformat(timespec="seconds")
            frase = self.normalizar_texto(entrada)[:120]
            c = a["comandos"].setdefault(intencion, {"usos": 0, "fallos": 0, "ultimo": None, "frases": {}})
            c["usos"] += 1
            c["fallos"] += 0 if ok else 1
            c["ultimo"] = fecha
            self._sumar(c["frases"], frase, self.MAX_FRASES)
            self._sumar(a["horario"], f"{ahora.hour:02d}")
            self._sumar(a["dias"], ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"][ahora.weekday()])
            if intencion == "DESCONOCIDA" or not ok and intencion in ("SALUDO", "DESCONOCIDA"):
                self._sumar(a["no_entendidas"], frase, 50)
            elif not ok:
                a["errores"].append({"fecha": fecha, "intencion": intencion, "entrada": frase, "respuesta": respuesta[:160]})
                self._recortar(a["errores"])
            m = a["musica"]
            if intencion in ("REPRODUCIR_CANCION", "AGREGAR_COLA_AUDIO") and entidad and ok:
                self._sumar(m["pedidas"], entidad)
            actual = contexto.get("cancion_actual")
            if actual and intencion in ("REPRODUCIR_CANCION", "REPRODUCIR_MUSICA", "SIGUIENTE_CANCION", "ANTERIOR_CANCION",
                                        "REANUDAR_MUSICA", "AGREGAR_COLA_AUDIO"):
                self._sumar(m["escuchadas"], actual)
                if " - " in actual:
                    self._sumar(m["artistas"], actual.split(" - ")[0].strip())
            volumen = contexto.get("volumen")
            if intencion in ("ESTABLECER_VOLUMEN", "SUBIR_VOLUMEN", "BAJAR_VOLUMEN") and isinstance(volumen, (int, float)) and ok:
                v, n = m["volumen"], m["volumen"]["muestras"]
                v["promedio"] = round(((v["promedio"] or volumen) * n + volumen) / (n + 1), 1)
                v["muestras"] = min(n + 1, 50)         # media móvil: pesa más lo reciente
            if ok and intencion in ("ABRIR_APLICACION", "CERRAR_APLICACION", "ABRIR_SITIO_WEB"):
                objetivo = re.search(r"(?:abriendo|cerrando)\s+(.+?)\.?$", self.normalizar_texto(respuesta))
                if objetivo:
                    self._sumar(a["sitios" if intencion == "ABRIR_SITIO_WEB" else "aplicaciones"], objetivo.group(1))
            if intencion == "PREGUNTA_INTERNET" and ok and contexto.get("fuente_internet"):
                a["internet"] = [x for x in a["internet"] if x.get("pregunta") != frase]
                a["internet"].append({"pregunta": frase, "respuesta": seguridad.sanear_conocimiento(respuesta, 400),
                                      "fecha": fecha})
                self._recortar(a["internet"], 60)
            if intencion == "DESCARGAR_MUSICA" and ok and entidad:
                m["descargas"].append({"consulta": str(entidad)[:120], "fecha": fecha})
                self._recortar(m["descargas"])
            a["historial"].append({"fecha": fecha, "entrada": frase, "intencion": intencion, "ok": ok})
            self._recortar(a["historial"], self.MAX_HISTORIAL)
            self._anotar_habito(a, ahora, intencion, seguridad.sanear_texto(str(entrada or ""), 120) or frase, ok)
            self._pendientes_guardar = getattr(self, "_pendientes_guardar", 0) + 1
            if self._pendientes_guardar >= 3 or not ok:
                self.guardar_archivo()
        except Exception as error:                     # aprender nunca debe romper una respuesta
            print(f"[MEMORIA] Error aprendiendo: {error}")
    # ------------------------------------------------ aprendizaje autónomo de órdenes
    _VACIAS = {"el", "la", "los", "las", "un", "una", "de", "del", "a", "al", "en", "y", "o", "que", "me", "mi", "por",
               "favor", "miller", "lo", "le", "se", "con", "para", "esa", "ese", "esta", "este", "algo", "porfa"}
    UMBRAL_SIMILAR, UMBRAL_ALIAS, MAX_ALIAS = 0.84, 0.9, 200

    def _palabras_clave(self, texto):
        return {p for p in self.normalizar_texto(texto).split() if p not in self._VACIAS and len(p) > 2}

    def alias_para(self, frase):
        """Orden aprendida para una frase que MILLER antes no entendía (o None)."""
        frase = self.normalizar_texto(frase)
        alias = self._aprendizaje()["alias"]
        if frase in alias:
            return alias[frase]
        clave = (frase, len(alias))
        cache = self.__dict__.setdefault("_cache_alias", {})
        if clave not in cache:                         # misma frase y mismos alias -> mismo resultado
            mejor, puntos = None, self.UMBRAL_ALIAS
            for conocida in alias:
                m = SequenceMatcher(None, frase, conocida)
                if m.real_quick_ratio() >= puntos and m.quick_ratio() >= puntos and m.ratio() >= puntos:
                    mejor, puntos = conocida, m.ratio()
            if len(cache) > 512:
                cache.clear()
            cache[clave] = mejor
        mejor = cache[clave]
        return alias.get(mejor) if mejor else None

    def similar_conocida(self, frase):
        """Frase ya cumplida antes que se parece mucho a esta: (frase, intención) o None."""
        frase = self.normalizar_texto(frase)
        comandos = self._aprendizaje()["comandos"]
        version = sum(d.get("usos", 0) for d in comandos.values())   # cambia con cada orden aprendida
        cache = self.__dict__.setdefault("_cache_similar", {})
        if (frase, version) in cache:
            return cache[(frase, version)]
        mejor, puntos = None, self.UMBRAL_SIMILAR
        for intencion, datos in comandos.items():
            if intencion in ("DESCONOCIDA", "SALIR") or datos.get("usos", 0) <= datos.get("fallos", 0):
                continue
            for conocida in datos.get("frases", {}):
                if conocida == frase:
                    continue
                m = SequenceMatcher(None, frase, conocida)
                if m.real_quick_ratio() < puntos or m.quick_ratio() < puntos:   # descarte barato
                    continue
                r = m.ratio()
                if r >= puntos:
                    mejor, puntos = (conocida, intencion), r
        if len(cache) > 512:
            cache.clear()
        cache[(frase, version)] = mejor
        return mejor

    def aprender_alias(self, frase, texto, intencion, origen):
        frase, texto = self.normalizar_texto(frase), self.normalizar_texto(texto)
        if not frase or not texto or frase == texto or seguridad.es_peligroso(frase + " " + texto):
            return None
        a = self._aprendizaje()
        if len(a["alias"]) >= self.MAX_ALIAS:
            a["alias"].pop(min(a["alias"], key=lambda k: a["alias"][k].get("usos", 0)), None)
        a["alias"][frase] = {"texto": texto, "intencion": intencion, "origen": origen, "usos": 0,
                             "desde": datetime.now().isoformat(timespec="seconds")}
        a["no_entendidas"].pop(frase, None)
        a["candidatos_alias"].pop(frase, None)
        self.guardar_archivo()
        return a["alias"][frase]

    # ------------------------------------------------ rutinas: lo que suele pedir y a qué hora
    MAX_DIAS_HABITOS, MAX_HABITOS_DIA = 42, 60

    def _anotar_habito(self, a, ahora, intencion, frase, ok=True):
        """Registro de días para las rutinas: cada orden, la primera vez que la da en cada hora (minuto del día y frase).
        El día queda anotado aunque solo hable con MILLER: así se sabe qué días estuvo (para medir la costumbre)."""
        dias = a["habitos"]
        hoy = ahora.strftime("%Y-%m-%d")
        lista = dias.setdefault(hoy, [])
        for viejo in sorted(dias)[:-self.MAX_DIAS_HABITOS]:
            dias.pop(viejo, None)
        if not ok or intencion in NO_RUTINA or len(lista) >= self.MAX_HABITOS_DIA:
            return
        minuto = ahora.hour * 60 + ahora.minute
        if any(e[1] == intencion and abs(e[0] - minuto) < 60 for e in lista):
            return
        frase = re.sub(r"^\s*miller[\s,]+", "", str(frase or ""), flags=re.I).strip(" .¡!¿?").lower()
        lista.append([minuto, intencion, frase[:80]])

    def registro_habitos(self):
        """{fecha: [[minuto, intención, frase], ...]}. La primera vez se rellena con el historial que ya había."""
        a = self._aprendizaje()
        if not a["habitos"] and a.get("historial"):
            for e in a["historial"]:
                try:
                    fecha = datetime.fromisoformat(str(e.get("fecha")))
                except ValueError:
                    continue
                self._anotar_habito(a, fecha, str(e.get("intencion") or "DESCONOCIDA"), e.get("entrada", ""),
                                    e.get("ok", True))
        return a["habitos"]

    def _detector_rutinas(self):
        return self.__dict__.setdefault("_rutinas", Rutinas())

    def patrones_rutina(self, ahora=None):
        """Las rutinas que tocan ahora (o en unos minutos) y que hoy aún no hizo ni rechazó."""
        return self._detector_rutinas().predecir(self.registro_habitos(), ahora, self._aprendizaje()["rutinas_respuesta"])

    def rutinas_conocidas(self):
        """Todas las costumbres que ve, de la más fiel a la menos (sin las que usted ya no quiere que ofrezca)."""
        respuestas = self._aprendizaje()["rutinas_respuesta"]
        return [r for r in self._detector_rutinas().habitos(self.registro_habitos())
                if not Rutinas.silenciada(respuestas.get(r["clave"]))]

    def rutinas_para_preparar(self, ahora=None):
        """Rutinas que empiezan en los próximos minutos: lo que se pueda dejar listo antes (las noticias)."""
        return self._detector_rutinas().proximas(self.registro_habitos(), ahora, self._aprendizaje()["rutinas_respuesta"])

    def respuesta_rutina(self, clave, acepto):
        """Lo que contestó cuando MILLER le ofreció una rutina. Tras tres «no» sin ningún «sí», deja de ofrecerla.
        Devuelve True si queda silenciada."""
        r = self._aprendizaje()["rutinas_respuesta"].setdefault(str(clave)[:80], {"si": 0, "no": 0})
        r["si" if acepto else "no"] = int(r.get("si" if acepto else "no", 0)) + 1
        r["ultimo"] = datetime.now().strftime("%Y-%m-%d")
        r["respuesta"] = "si" if acepto else "no"
        self.guardar_archivo()
        return Rutinas.silenciada(r)

    def proponer_alias(self, frase_no_entendida, texto_cumplido, intencion):
        """El usuario dijo algo que no entendí y enseguida lo reformuló con éxito.
        Aprende si comparten palabras clave o si el mismo par se repite."""
        frase = self.normalizar_texto(frase_no_entendida)
        texto = self.normalizar_texto(texto_cumplido)
        if not frase or frase == texto:
            return None
        if self._palabras_clave(frase) & self._palabras_clave(texto):
            return self.aprender_alias(frase, texto, intencion, "reformulación")
        cand = self._aprendizaje()["candidatos_alias"].setdefault(frase, {})
        cand[texto] = cand.get(texto, 0) + 1
        if cand[texto] >= 2:
            return self.aprender_alias(frase, texto, intencion, "reformulación repetida")
        self.guardar_archivo()
        return None

    def usar_alias(self, frase):
        alias = self.alias_para(frase)
        if alias:
            alias["usos"] = alias.get("usos", 0) + 1
            alias["ultimo_uso"] = datetime.now().isoformat(timespec="seconds")
        return alias

    MAX_SINONIMOS = 300
    CONFIRMACIONES_SINONIMO = 2

    @staticmethod
    def _limpiar_sinonimo(texto):
        return " ".join(re.sub(r"[^a-z0-9 ]", " ", str(texto or "")).split())[:60]

    def aprender_sinonimo(self, original, equivalente, ambito=None, origen="enseñanza"):
        """«equal isolar» significa «ecualizador». Sin ámbito vale para todas las órdenes;
        con ámbito (una intención), solo cuando esa orden no se entiende de otra forma."""
        if seguridad.es_peligroso(f"{original} {equivalente}"):          # se mira antes de limpiar
            return None
        original = self._limpiar_sinonimo(self.normalizar_texto(original))
        equivalente = self._limpiar_sinonimo(self.normalizar_texto(equivalente))
        if not original or not equivalente or original == equivalente or len(original) < 2:
            return None
        a = self._aprendizaje()
        sinonimos = a["sinonimos"]
        if original not in sinonimos and len(sinonimos) >= self.MAX_SINONIMOS:
            sinonimos.pop(min(sinonimos, key=lambda k: sinonimos[k].get("usos", 0)), None)
        sinonimos[original] = {"texto": equivalente, "ambito": ambito, "origen": origen, "usos": 0,
                               "desde": datetime.now().isoformat(timespec="seconds")}
        for clave in [k for k in a["candidatos_sinonimos"] if k.startswith(original + "|")]:
            a["candidatos_sinonimos"].pop(clave, None)
        self.guardar_archivo()
        return {"original": original, "texto": equivalente, "ambito": ambito}

    @staticmethod
    def _reemplazar_sinonimos(texto, diccionario):
        usados = []
        for original in sorted(diccionario, key=len, reverse=True):          # la frase más larga primero
            patron = r"(?<![a-z0-9])" + re.escape(original) + r"(?![a-z0-9])"
            if re.search(patron, texto):
                texto = re.sub(patron, diccionario[original]["texto"], texto)
                usados.append(original)
        return re.sub(r"\s+", " ", texto).strip(), usados

    def sinonimos_para(self, texto, ambito=None):
        """Texto con los sinónimos globales (o los de un ámbito) sustituidos. Devuelve (texto, usados)."""
        if not texto:
            return texto, []
        sinonimos = self._aprendizaje()["sinonimos"]
        if ambito:
            dicc = {k: v for k, v in sinonimos.items() if v.get("ambito") == ambito}
        else:
            dicc = {k: v for k, v in sinonimos.items() if not v.get("ambito")}
        if not dicc:
            return texto, []
        nuevo, usados = self._reemplazar_sinonimos(texto, dicc)
        for clave in usados:
            dicc[clave]["usos"] = dicc[clave].get("usos", 0) + 1
            dicc[clave]["ultimo_uso"] = datetime.now().isoformat(timespec="seconds")
        return nuevo, usados

    def sinonimos_de_orden(self, texto):
        """Orden no entendida: si un sinónimo de cierta orden la vuelve una orden conocida, (texto, ámbito, usados)."""
        sinonimos = self._aprendizaje()["sinonimos"]
        for ambito in sorted({v.get("ambito") for v in sinonimos.values() if v.get("ambito")}):
            nuevo, usados = self.sinonimos_para(texto, ambito)
            if usados:
                return nuevo, ambito, usados
        return None

    def observar_sinonimo(self, frase, texto, intencion):
        """Compara lo que no entendió con la reformulación que sí funcionó. Si solo cambia un tramo corto,
        ese tramo es un sinónimo de esa orden: lo aprende tras varias confirmaciones."""
        a_tokens = self.normalizar_texto(frase).split()
        b_tokens = self.normalizar_texto(texto).split()
        if not a_tokens or not b_tokens or a_tokens == b_tokens or intencion in (None, "DESCONOCIDA", "SALIR"):
            return None
        cambios = [op for op in SequenceMatcher(None, a_tokens, b_tokens, autojunk=False).get_opcodes()
                   if op[0] != "equal"]
        if len(cambios) != 1 or cambios[0][0] != "replace":
            return None
        _, i1, i2, j1, j2 = cambios[0]
        if not (1 <= i2 - i1 <= 3 and 1 <= j2 - j1 <= 3):
            return None
        original = self._limpiar_sinonimo(" ".join(a_tokens[i1:i2]))
        equivalente = self._limpiar_sinonimo(" ".join(b_tokens[j1:j2]))
        a = self._aprendizaje()
        if not original or original in a["sinonimos"] or original == equivalente:
            return None
        clave = f"{original}|{equivalente}|{intencion}"
        cand = a["candidatos_sinonimos"]
        cand[clave] = cand.get(clave, 0) + 1
        if len(cand) > 200:
            cand.pop(next(iter(cand)))
        if cand[clave] < self.CONFIRMACIONES_SINONIMO:
            self.guardar_archivo()
            return None
        return self.aprender_sinonimo(original, equivalente, intencion, "aprendido solo")

    def olvidar_sinonimo(self, original):
        clave = self._limpiar_sinonimo(self.normalizar_texto(original))
        if self._aprendizaje()["sinonimos"].pop(clave, None) is None:
            return False
        self.guardar_archivo()
        return True

    def listar_sinonimos(self):
        return [(o, v.get("texto", ""), v.get("ambito")) for o, v in self._aprendizaje()["sinonimos"].items()]

    # ---------------------------------------------------------- memoria a largo plazo y plan de olvido
    MEDIA_VIDA_DIAS = 60          # sin uso, un recuerdo pierde la mitad de su fuerza cada 60 días
    DIAS_MINIMOS_OLVIDO = 60      # nunca se olvida antes de 60 días sin usarlo
    FUERZA_MINIMA = 0.25          # por debajo, el plan de olvido lo archiva
    DIAS_ALIAS_SIN_USO = 90
    DIAS_SINONIMO_SIN_USO = 120
    MAX_OLVIDADOS = 300
    IMPORTANCIA_PROTEGIDA = 1.5   # un recuerdo así nunca se olvida por el paso del tiempo
    FRECUENCIA_PROTEGIDA = 3      # ni uno que MILLER ha usado varias veces
    SIMILITUD_PARECIDOS = 0.9     # con poco espacio solo se quita lo casi idéntico a otro que se queda

    @staticmethod
    def _fecha(texto):
        try:
            return datetime.fromisoformat(str(texto))
        except (ValueError, TypeError):
            return None

    def _dias_sin_uso(self, recuerdo, ahora):
        fecha = self._fecha(recuerdo.get("ultimo_acceso", recuerdo.get("fecha")))
        if fecha is None:
            return 0.0                                  # sin fecha fiable, no se olvida
        return max((ahora - fecha).total_seconds() / 86400, 0.0)

    def fuerza_recuerdo(self, recuerdo, ahora=None):
        """Cuánto lo recuerda MILLER ahora (0 a 1): la importancia y el uso lo sostienen; el tiempo sin usarlo lo apaga."""
        ahora = ahora or datetime.now()
        try:
            importancia = min(max(float(recuerdo.get("importancia", 1.0)), 0.0), 2.0)
        except (ValueError, TypeError):
            importancia = 1.0
        try:
            frecuencia = min(max(int(recuerdo.get("frecuencia", 0)), 0), 10)
        except (ValueError, TypeError):
            frecuencia = 0
        base = 0.4 + importancia / 2.0 * 0.3 + frecuencia / 10.0 * 0.3      # entre 0.4 y 1
        return round(base * 0.5 ** (self._dias_sin_uso(recuerdo, ahora) / self.MEDIA_VIDA_DIAS), 3)

    @staticmethod
    def _olvidar_sin_uso(diccionario, ahora, dias):
        """Quita los alias o sinónimos que llevan «dias» sin usarse. Devuelve sus claves."""
        quitados = []
        for clave, datos in list(diccionario.items()):
            if not isinstance(datos, dict):
                continue
            ultimo = Memoria._fecha(datos.get("ultimo_uso") or datos.get("desde"))
            if ultimo is None or (ahora - ultimo).days < dias:
                continue
            diccionario.pop(clave, None)
            quitados.append(clave)
        return quitados

    def valor_recuerdo(self, recuerdo, ahora=None):
        """Clasifica un recuerdo: «importante» (no se olvida por el tiempo), «util» o «debil» (candidato a olvido)."""
        ahora = ahora or datetime.now()
        try:
            importancia = float(recuerdo.get("importancia", 1.0))
        except (ValueError, TypeError):
            importancia = 1.0
        try:
            frecuencia = int(recuerdo.get("frecuencia", 0))
        except (ValueError, TypeError):
            frecuencia = 0
        if importancia >= self.IMPORTANCIA_PROTEGIDA or frecuencia >= self.FRECUENCIA_PROTEGIDA:
            return "importante"
        return "util" if self.fuerza_recuerdo(recuerdo, ahora) >= self.FUERZA_MINIMA * 2 else "debil"

    def clasificar_recuerdos(self, ahora=None):
        """Marca cada recuerdo con su valor y devuelve cuántos hay de cada clase."""
        ahora = ahora or datetime.now()
        cuenta = {"importante": 0, "util": 0, "debil": 0}
        for recuerdo in self.memoria:
            valor = self.valor_recuerdo(recuerdo, ahora)
            recuerdo["valor"] = valor
            cuenta[valor] += 1
        return cuenta

    def _parecidos_a_olvidar(self, ahora):
        """Recuerdos casi idénticos (similitud ≥ SIMILITUD_PARECIDOS) a otro que se conserva. La red de conexiones
        propone los pares y la similitud decide. Entre dos importantes no se olvida ninguno."""
        sobran, marcados = [], set()
        for ra, rb in Conexiones(self).pares():
            if id(ra) in marcados or id(rb) in marcados:
                continue
            if self.calcular_similitud(ra.get("contenido", ""), rb.get("contenido", "")) < self.SIMILITUD_PARECIDOS:
                continue
            importante_a = self.valor_recuerdo(ra, ahora) == "importante"
            importante_b = self.valor_recuerdo(rb, ahora) == "importante"
            if importante_a and importante_b:
                continue
            if importante_a:
                victima = rb
            elif importante_b:
                victima = ra
            else:
                victima = min((ra, rb), key=lambda r: (self.fuerza_recuerdo(r, ahora),
                                                       len(str(r.get("contenido", "")))))
            sobran.append(victima)
            marcados.add(id(victima))
        return sobran

    @staticmethod
    def _presion_disco():
        try:
            from utilidades import cuota
            return cuota.presion()
        except Exception:
            return "normal"

    def plan_de_olvido(self, ahora=None):
        """Olvida con calma. Con disco normal: archiva lo débil que lleva mucho sin usarse (lo importante nunca).
        Con poco espacio: solo archiva lo casi idéntico a otro recuerdo que se conserva.
        Nada se borra del todo: queda en «olvidados» y se puede recuperar."""
        ahora = ahora or datetime.now()
        presion = self._presion_disco()
        clasificacion = self.clasificar_recuerdos(ahora)
        if presion == "normal":
            archivados = [r for r in self.memoria
                          if self.valor_recuerdo(r, ahora) == "debil"
                          and self._dias_sin_uso(r, ahora) >= self.DIAS_MINIMOS_OLVIDO
                          and self.fuerza_recuerdo(r, ahora) < self.FUERZA_MINIMA]
        else:
            archivados = self._parecidos_a_olvidar(ahora)
        a = self._aprendizaje()
        if archivados:
            ids = {id(r) for r in archivados}
            self.memoria[:] = [r for r in self.memoria if id(r) not in ids]
            hoy = ahora.isoformat(timespec="seconds")
            a["olvidados"] = (a["olvidados"] + [{**r, "olvidado": hoy} for r in archivados])[-self.MAX_OLVIDADOS:]
        resumen = {"fecha": ahora.isoformat(timespec="seconds"), "presion": presion,
                   "recuerdos": len(archivados), "clasificacion": clasificacion,
                   "alias": self._olvidar_sin_uso(a["alias"], ahora, self.DIAS_ALIAS_SIN_USO),
                   "sinonimos": self._olvidar_sin_uso(a["sinonimos"], ahora, self.DIAS_SINONIMO_SIN_USO)}
        a["ultimo_olvido"] = resumen
        self.guardar_archivo()
        return resumen

    def _plan_diario(self):
        """Como mucho un plan de olvido al día, al arrancar. Con poco espacio, se planifica también si hoy
        el último plan se hizo con disco normal."""
        ultimo = self._aprendizaje().get("ultimo_olvido") or {}
        if self._presion_disco() != "normal" and ultimo.get("presion", "normal") == "normal":
            return self.plan_de_olvido()
        if str(ultimo.get("fecha", ""))[:10] != datetime.now().date().isoformat():
            return self.plan_de_olvido()
        return None

    def olvidar_internet_viejo(self, dias=30, ahora=None):
        """Las respuestas de internet de hace más de «dias» días: precios, resultados y noticias cambian, y una respuesta
        vieja dicha sin conexión sería falsa. Devuelve cuántas olvidó."""
        ahora = ahora or datetime.now()
        a = self._aprendizaje()
        antes = len(a.get("internet", []))
        a["internet"] = [x for x in a.get("internet", [])
                         if (self._fecha(x.get("fecha")) or ahora) > ahora - timedelta(days=dias)]
        quitadas = antes - len(a["internet"])
        if quitadas:
            self.guardar_archivo()
        return quitadas

    def olvidar_tema(self, tema):
        """Archiva los recuerdos de un tema (palabra o frase del contenido o de la categoría). Devuelve cuántos."""
        clave = self.normalizar_texto(tema).strip()
        if len(clave) < 3:
            return 0
        a = self._aprendizaje()
        archivar = [r for r in self.memoria
                    if clave in self.normalizar_texto(f"{r.get('contenido', '')} {r.get('categoria', '')}")]
        if archivar:
            ids = {id(r) for r in archivar}
            self.memoria[:] = [r for r in self.memoria if id(r) not in ids]
            hoy = datetime.now().isoformat(timespec="seconds")
            a["olvidados"] = (a["olvidados"] + [{**r, "olvidado": hoy} for r in archivar])[-self.MAX_OLVIDADOS:]
            self.guardar_archivo()
        return len(archivar)

    def recuperar_olvidado(self, tema):
        """Devuelve al recuerdo los archivados que tratan de ese tema. Devuelve cuántos."""
        clave = self.normalizar_texto(tema).strip()
        a = self._aprendizaje()
        if len(clave) < 3:
            return 0
        volver = [r for r in a["olvidados"] if clave in self.normalizar_texto(f"{r.get('contenido', '')} {r.get('categoria', '')}")]
        if not volver:
            return 0
        ids = {id(r) for r in volver}
        a["olvidados"] = [r for r in a["olvidados"] if id(r) not in ids]
        ahora = datetime.now().isoformat(timespec="seconds")
        for r in volver:
            recuperado = {k: v for k, v in r.items() if k != "olvidado"}
            recuperado["ultimo_acceso"] = ahora                  # así no vuelve a olvidarse de inmediato
            self.memoria.append(recuperado)
        self.guardar_archivo()
        return len(volver)

    def olvidados_recientes(self, cantidad=5):
        return [r.get("contenido", "") for r in self._aprendizaje()["olvidados"][-cantidad:]][::-1]

    def resumen_largo_plazo(self):
        temas = {}
        for r in self.memoria:
            temas[r.get("categoria", "general")] = temas.get(r.get("categoria", "general"), 0) + 1
        return {"activos": len(self.memoria), "olvidados": len(self._aprendizaje()["olvidados"]),
                "temas": sorted(temas.items(), key=lambda par: par[1], reverse=True)[:5]}

    def registrar_descarga(self, titulo, ok=True):
        a = self._aprendizaje()
        if ok and titulo:
            a["musica"]["descargas"].append({"titulo": str(titulo)[:160], "fecha": datetime.now().isoformat(timespec="seconds")})
            self._recortar(a["musica"]["descargas"])
            self.guardar_archivo()
    def respuesta_aprendida(self, pregunta, umbral=0.82):
        """Respuesta de internet ya aprendida para una pregunta parecida (para usar sin conexión)."""
        frase, mejor = self.normalizar_texto(pregunta), None
        for item in self._aprendizaje()["internet"]:
            similitud = SequenceMatcher(None, frase, item.get("pregunta", "")).ratio()
            if similitud >= umbral and (mejor is None or similitud > mejor[0]):
                mejor = (similitud, item)
        return mejor[1] if mejor else None
    @staticmethod
    def _top(diccionario, n=1):
        return sorted(diccionario.items(), key=lambda x: (-x[1], x[0]))[:n]
    def resumen_aprendizaje(self, nombres_intenciones=None):
        a = self._aprendizaje()
        nombres = nombres_intenciones or {}
        partes = [f"Sesiones: {a['sesiones']['total']}."]
        comandos = {k: v["usos"] for k, v in a["comandos"].items() if k not in ("DESCONOCIDA", "RESUMEN_APRENDIZAJE")}
        if comandos:
            k, n = self._top(comandos)[0]
            partes.append(f"Orden más usada: {nombres.get(k, k.lower().replace('_', ' '))}, {n} veces.")
        if a["horario"]:
            from utilidades.reloj import hora_12_de
            partes.append(f"Mayor actividad: hacia las {hora_12_de(self._top(a['horario'])[0][0])}")
        m = a["musica"]
        favorita = self._top(m["pedidas"]) or self._top(m["escuchadas"])
        if favorita:
            partes.append(f"Canción más pedida: {re.sub(r'[.][a-z0-9]{2,4}$', '', favorita[0][0])}.")
        if m["volumen"]["promedio"] is not None:
            partes.append(f"Volumen preferido: {round(m['volumen']['promedio'])} %.")
        if a["aplicaciones"]:
            partes.append(f"Programa más usado: {self._top(a['aplicaciones'])[0][0]}.")
        if a["internet"]:
            partes.append(f"{len(a['internet'])} respuestas de internet aprendidas.")
        fallos = sum(v["fallos"] for v in a["comandos"].values())
        total = sum(v["usos"] for v in a["comandos"].values())
        if total:
            partes.append(f"Efectividad: {round(100 * (total - fallos) / total)} %.")
        return " ".join(partes) if total else "Sin datos de aprendizaje todavía."
    def cancion_favorita(self, perfil_reproductor=None):
        m = self._aprendizaje()["musica"]
        candidatas = self._top(m["pedidas"], 3) or self._top(m["escuchadas"], 3)
        if not candidatas and isinstance(perfil_reproductor, list):
            candidatas = [(x, 0) for x in perfil_reproductor[:3]]
        return [re.sub(r"[.][a-z0-9]{2,4}$", "", c[0]) for c in candidatas]


# ======================================================================================================================
# CONEXIONES ENTRE RECUERDOS
# ======================================================================================================================
# Es una red ligera: cada recuerdo es un nodo y dos recuerdos se unen si comparten suficientes palabras.
# Se calcula con un índice por palabra (no compara todos contra todos) y solo se recalcula cuando cambian los recuerdos.
# Es información para MILLER y para usted: no cambia cómo se buscan los recuerdos.
MINIMO_LETRAS = 4          # palabras más cortas no cuentan (de, la, que…)
UMBRAL = 0.2               # proporción de palabras compartidas (Jaccard) para unir dos recuerdos
MAXIMO_RECUERDOS = 400     # solo los más recientes
MAXIMA_FRECUENCIA = 0.2    # una palabra que aparece en más de este porcentaje de recuerdos no une nada


class Conexiones:
    def __init__(self, memoria):
        self.memoria = memoria
        self._cerrojo = threading.Lock()
        self._firma = None
        self._textos = []
        self._refs = []
        self._palabras = []
        self._aristas = {}

    def _palabras_de(self, texto):
        return {p for p in self.memoria.obtener_palabras(texto) if len(p) >= MINIMO_LETRAS}

    def _actualizar(self):
        refs = self.memoria.obtener_recuerdos()[-MAXIMO_RECUERDOS:]
        textos = [str(r.get("contenido", "")) for r in refs]
        firma = (len(textos), hash(tuple(textos)))
        with self._cerrojo:
            if firma == self._firma:
                return
            palabras = [self._palabras_de(t) for t in textos]
            indice = defaultdict(list)
            for i, ps in enumerate(palabras):
                for p in ps:
                    indice[p].append(i)
            tope = max(6, int(len(textos) * MAXIMA_FRECUENCIA))
            aristas = {}
            for ids in indice.values():
                if len(ids) < 2 or len(ids) > tope:
                    continue
                for a in range(len(ids)):
                    for b in range(a + 1, len(ids)):
                        i, j = ids[a], ids[b]
                        if (i, j) in aristas:
                            continue
                        union = palabras[i] | palabras[j]
                        if not union:
                            continue
                        similitud = len(palabras[i] & palabras[j]) / len(union)
                        if similitud >= UMBRAL:
                            aristas[(i, j)] = round(similitud, 2)
            self._textos, self._refs, self._palabras, self._aristas, self._firma = textos, refs, palabras, aristas, firma

    def cantidad(self):
        """Cuántas conexiones hay entre los recuerdos."""
        self._actualizar()
        return len(self._aristas)

    def pares(self):
        """Pares de recuerdos (los mismos dicts de la memoria) que comparten palabras con sentido.
        Es solo una pista: quien quiera olvidar tiene que comprobar la similitud de cada par."""
        self._actualizar()
        return [(self._refs[i], self._refs[j]) for (i, j) in self._aristas]

    def recuerdos_conectados(self):
        self._actualizar()
        return len({i for par in self._aristas for i in par})

    def asociados(self, texto, limite=3):
        """Recuerdos que comparten al menos dos palabras con el texto, del más parecido al menos."""
        self._actualizar()
        buscadas = self._palabras_de(texto)
        if not buscadas:
            return []
        puntuados = []
        for i, ps in enumerate(self._palabras):
            comunes = buscadas & ps
            if len(comunes) >= 2:
                puntuados.append((len(comunes) / len(buscadas | ps), self._textos[i]))
        puntuados.sort(key=lambda par: -par[0])
        return [texto_recuerdo for _, texto_recuerdo in puntuados[:limite]]

    def resumen(self):
        self._actualizar()
        n, e = len(self._textos), len(self._aristas)
        if not n:
            return "Todavía no tengo recuerdos que relacionar."
        if not e:
            return f"Entre mis {n} recuerdos todavía no veo conexiones."
        return (f"Veo {e} {'conexión' if e == 1 else 'conexiones'} entre mis {n} recuerdos; "
                f"{self.recuerdos_conectados()} de ellos están relacionados.")


# ======================================================================================================================
# RUTINAS
# ======================================================================================================================
# Intenciones que no son una rutina (preguntarle cómo está no es un hábito que automatizar).
NO_RUTINA = {"DESCONOCIDA", "SALIR", "SALUDO", "EMOCION", "PERSONALIDAD", "IDENTIDAD", "HORA", "FECHA", "AYUDA",
             "NOVEDADES", "EQUILIBRIO", "PENSAMIENTO", "GUSTO_MUSICAL", "DISGUSTO_MUSICAL", "FAVORITA_DE_MILLER", "FAVORITA_DEL_USUARIO", "CHISTE", "ADIVINANZA", "RISA", "BROMAS_SI", "BROMAS_NO", "RECHAZO_BROMA", "CONVERSACION_SOBRE", "CONVERSACION_USUARIO", "CONVERSACION_MILLER", "ESTADO_CONTEXTO", "RESUMEN_CONVERSACION", "LIMPIAR_CHAT", "OLVIDAR_CONVERSACION", "TEMA_CONVERSACION", "AMPLIAR_CONSULTA", "AUTOCONOCIMIENTO", "ELOGIO", "REPROCHE", "CANCELAR_LIMPIEZA", "CONFIRMAR_LIMPIEZA", "BORRAR_CANCION", "VACIAR_PAPELERA",
             "VACIAR_CUARENTENA", "OLVIDAR_NOMBRE", "ENSENAR_ORDEN", "CALCULAR", "ALARMA", "DORMIR", "RUTINAS",
             "PREDICCION_SALTO", "POR_QUE_CANCION", "SALTOS_MUSICA", "SIGUIENTE_CANCION", "ANTERIOR_CANCION",
             "PAUSAR_MUSICA", "REANUDAR_MUSICA", "DETENER_MUSICA", "SUBIR_VOLUMEN", "BAJAR_VOLUMEN", "ESTABLECER_VOLUMEN",
             "SILENCIAR", "QUITAR_SILENCIO", "ME_GUSTA_CANCION", "NO_ME_GUSTA_CANCION", "QUE_SUENA"}


class Rutinas:
    """Descubre hábitos en el historial: la misma orden, a la misma hora, en 3 o más días distintos.
    El cálculo se cachea una hora: el historial solo crece de a poco."""
    MINIMO_DIAS, VIGENCIA = 3, 3600.0

    def __init__(self):
        self._cache, self._calculado, self._tamano = [], 0.0, -1

    def detectar(self, historial, ahora=None):
        ahora_mono = time.monotonic()
        if (self._tamano == len(historial) or ahora_mono - self._calculado < self.VIGENCIA) and self._tamano >= 0:
            return self._cache
        dias, frases = defaultdict(set), defaultdict(Counter)
        for e in historial or ():
            intencion = e.get("intencion")
            if not e.get("ok", True) or intencion in NO_RUTINA:
                continue
            try:
                fecha = datetime.fromisoformat(str(e.get("fecha")))
            except ValueError:
                continue
            clave = (intencion, fecha.hour)
            dias[clave].add(fecha.date())
            frases[clave][str(e.get("entrada", ""))] += 1
        patrones = [{"intencion": i, "hora": h, "dias": len(d), "frase": frases[(i, h)].most_common(1)[0][0]}
                    for (i, h), d in dias.items() if len(d) >= self.MINIMO_DIAS]
        patrones.sort(key=lambda p: (-p["dias"], p["hora"]))
        self._cache, self._calculado, self._tamano = patrones, ahora_mono, len(historial or ())
        return patrones

    # --- rutinas predictivas: sobre el registro de días (memoria.registro_habitos) -----------------------------------
    VENTANA_DIAS, MARGEN_MIN = 28, 40          # se mira el último mes; «a la misma hora» = 40 min arriba o abajo
    FRECUENCIA_MINIMA = .5                     # la hace al menos la mitad de los días que usa MILLER (de ese tipo)
    ANTES_MIN, DESPUES_MIN, PREPARAR_MIN = 10, 45, 15
    TIPOS = (("a diario", lambda d: True), ("entre semana", lambda d: d.weekday() < 5),
             ("el fin de semana", lambda d: d.weekday() >= 5))

    @staticmethod
    def silenciada(respuesta):
        """Usted la rechazó tres veces más de las que la aceptó: no se ofrece más (sí puede pedirla)."""
        r = respuesta if isinstance(respuesta, dict) else {}
        return int(r.get("no", 0)) - int(r.get("si", 0)) >= 3

    def _agrupar(self, dias, tipo):
        """Costumbres en estos días: la misma orden cerca de la misma hora en 3 o más días y al menos en la mitad."""
        activos = len(dias)
        if activos < self.MINIMO_DIAS:
            return []
        por_orden = defaultdict(list)
        for fecha, entradas in dias.items():
            for e in entradas:
                if isinstance(e, list) and len(e) == 3:
                    por_orden[e[1]].append((fecha, int(e[0]), str(e[2])))
        rutinas = []
        for intencion, puntos in por_orden.items():
            while len({f for f, _, _ in puntos}) >= self.MINIMO_DIAS:
                mejor = None
                for _, centro, _ in puntos:
                    cerca = {}
                    for f, minuto, frase in puntos:            # en cada día, la vez más cercana a ese centro
                        if abs(minuto - centro) <= self.MARGEN_MIN and (
                                f not in cerca or abs(minuto - centro) < abs(cerca[f][0] - centro)):
                            cerca[f] = (minuto, frase)
                    clave_orden = (len(cerca), -sum(abs(m - centro) for m, _ in cerca.values()))
                    if mejor is None or clave_orden > mejor[0]:
                        mejor = (clave_orden, cerca)
                cerca = mejor[1]
                if len(cerca) < self.MINIMO_DIAS or len(cerca) / activos < self.FRECUENCIA_MINIMA:
                    break
                minutos = sorted(m for m, _ in cerca.values())
                minuto = minutos[len(minutos) // 2]
                rutinas.append({"intencion": intencion, "minuto": minuto, "hora": minuto // 60, "dias": len(cerca),
                                "activos": activos, "frecuencia": round(len(cerca) / activos, 2), "tipo": tipo,
                                "frase": Counter(fr for _, fr in cerca.values()).most_common(1)[0][0],
                                "clave": f"{intencion}@{minuto // 60:02d}"})
                usados = {(f, m) for f, (m, _) in cerca.items()}
                puntos = [p for p in puntos if (p[0], p[1]) not in usados]
        return rutinas

    def habitos(self, registro, ahora=None):
        """Todas las rutinas que se ven en el último mes (sin contar hoy), de la más fiel a la menos. Una costumbre de
        días de semana se distingue de una diaria: «a diario», «entre semana» o «el fin de semana»."""
        ahora = ahora or datetime.now()
        desde, hoy = ahora.date() - timedelta(days=self.VENTANA_DIAS), ahora.date()
        dias = {}
        for texto, entradas in (registro or {}).items():
            try:
                fecha = datetime.strptime(texto, "%Y-%m-%d").date()
            except (TypeError, ValueError):
                continue
            if desde <= fecha < hoy and isinstance(entradas, list):
                dias[fecha] = entradas
        candidatas = []
        for tipo, es_del_tipo in self.TIPOS:
            candidatas += self._agrupar({f: e for f, e in dias.items() if es_del_tipo(f)}, tipo)
        # Lo diario gana si es igual de fiel; una de días de semana gana si lo es claramente más.
        candidatas.sort(key=lambda r: (-(r["frecuencia"] + (.1 if r["tipo"] == "a diario" else 0)), -r["dias"]))
        elegidas = []
        for r in candidatas:
            if not any(e["intencion"] == r["intencion"] and abs(e["minuto"] - r["minuto"]) <= 60 for e in elegidas):
                elegidas.append(r)
        return elegidas

    def _hoy(self, registro, ahora):
        return [e for e in (registro or {}).get(ahora.strftime("%Y-%m-%d"), []) if isinstance(e, list) and len(e) == 3]

    def _de_hoy(self, r, ahora):
        tipo = {"entre semana": ahora.weekday() < 5, "el fin de semana": ahora.weekday() >= 5}
        return tipo.get(r["tipo"], True)

    def predecir(self, registro, ahora=None, respuestas=None):
        """Las rutinas que tocan AHORA: de 10 min antes a 45 min después de su hora, del tipo de día de hoy, que hoy aún
        no hizo, ni rechazó, ni están silenciadas. Cada una con «vence» (cuándo deja de tener sentido ofrecerla)."""
        ahora, respuestas = ahora or datetime.now(), respuestas or {}
        minuto, hoy = ahora.hour * 60 + ahora.minute, ahora.strftime("%Y-%m-%d")
        hechas = self._hoy(registro, ahora)
        salida = []
        for r in self.habitos(registro, ahora):
            resp = respuestas.get(r["clave"]) or {}
            if not self._de_hoy(r, ahora) or self.silenciada(resp) or resp.get("ultimo") == hoy:
                continue
            if not r["minuto"] - self.ANTES_MIN <= minuto <= r["minuto"] + self.DESPUES_MIN:
                continue
            if any(e[1] == r["intencion"] and e[0] >= r["minuto"] - 90 for e in hechas):
                continue                                       # ya la hizo hoy por su cuenta
            fin = ahora.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(
                minutes=r["minuto"] + self.DESPUES_MIN)
            salida.append(dict(r, vence=fin.timestamp()))
        return salida

    def proximas(self, registro, ahora=None, respuestas=None):
        """Las rutinas de hoy que empiezan en los próximos 15 min (para dejar algo listo antes, como las noticias)."""
        ahora, respuestas = ahora or datetime.now(), respuestas or {}
        minuto = ahora.hour * 60 + ahora.minute
        hechas = self._hoy(registro, ahora)
        return [r for r in self.habitos(registro, ahora)
                if self._de_hoy(r, ahora) and not self.silenciada(respuestas.get(r["clave"]))
                and r["minuto"] - self.PREPARAR_MIN <= minuto <= r["minuto"]
                and not any(e[1] == r["intencion"] and e[0] >= r["minuto"] - 90 for e in hechas)]

    def para_ahora(self, historial, ahora=None):
        """Rutinas de esta hora que hoy todavía no se han hecho."""
        ahora = ahora or datetime.now()
        hoy = ahora.date()
        hechas = set()
        for e in historial or ():
            try:
                fecha = datetime.fromisoformat(str(e.get("fecha")))
            except ValueError:
                continue
            if fecha.date() == hoy:
                hechas.add(e.get("intencion"))
        return [p for p in self.detectar(historial) if p["hora"] == ahora.hour and p["intencion"] not in hechas]


# ======================================================================================================================
# HABLAR DE LA MEMORIA
# ======================================================================================================================
class Recuerdos:
    """La parte del cerebro que guarda, busca, enseña y olvida. Usa self.memoria y self.contexto (corto plazo)."""
    def _conexiones(self):
        """La red de conexiones entre recuerdos (se crea al primer uso; None si no se puede)."""
        if "_red_conexiones" not in self.__dict__:
            try:
                self.__dict__["_red_conexiones"] = Conexiones(self.memoria)
            except Exception:
                self.__dict__["_red_conexiones"] = None
        return self.__dict__["_red_conexiones"]

    def describir_conexiones(self, texto):
        """«conexiones» da el resumen; «conexiones de <tema>» dice qué recuerdos se relacionan con ese tema."""
        red = self._conexiones()
        if red is None:
            return "Red de conexiones fuera de línea."
        m = re.search(r"\b(?:conexiones|asociaciones|relaciona\w*)\s*(?:tienes |hay |veo )?(?:de |con |entre |sobre )?(.*)$", texto)
        tema = m.group(1).strip() if m else ""
        if not tema:
            return red.resumen()
        encontrados = red.asociados(tema)
        if not encontrados:
            return f"Negativo. Ningún recuerdo se relaciona con «{tema}»."
        return f"Se relacionan con «{tema}»: " + " · ".join(e[:80] for e in encontrados) + "."

    def _anunciar_aprendizaje(self, alias):
        frase = self.normalizar_texto(alias.get("frase", ""))
        print(f"[CEREBRO] 🧠 Aprendí: «{frase}» = «{alias.get('texto')}»")
        if self.iniciativa is not None:
            self.iniciativa.agregar(f"alias:{frase}", f"aprendí que «{frase}» significa «{alias.get('texto')}».",
                                    2, tono="bueno")
        if self.emociones is not None:
            try:
                self.emociones.registrar_evento("orden_aprendida", frase)
            except Exception:
                pass

    def ensenar_orden(self, texto):
        m = self._RE_ENSENAR.match(self.normalizar_texto(texto))
        if not m:
            return "Formato: aprende que <frase> significa <orden>."
        frase, orden = m.group(1).strip(), m.group(2).strip()
        intencion = self.detectar_intencion(orden)
        if intencion in ("DESCONOCIDA", "ENSENAR_ORDEN"):
            return f"Negativo. «{orden}» tampoco la conozco."
        if not self.memoria.aprender_alias(frase, orden, intencion, "enseñanza"):
            return "Negativo. No pude aprenderla."
        return f"Aprendido: «{frase}» = «{orden}»."

    def ensenar_sinonimo(self, texto):
        m = self._RE_ENSENAR_SINONIMO.match(self.normalizar_texto(texto))
        if not m:
            return "Formato: aprende <palabra> significa <orden o palabra>."
        aprendido = self.memoria.aprender_sinonimo(m.group(1), m.group(2), None, "enseñanza")
        if not aprendido:
            return "Negativo. No pude aprender ese sinónimo."
        return f"Afirmativo. Aprendido: «{aprendido['original']}» significa «{aprendido['texto']}»."

    def olvidar_sinonimo_orden(self, texto):
        m = self._RE_OLVIDAR_SINONIMO.match(self.normalizar_texto(texto))
        if not m:
            return "Formato: olvida sinónimo <palabra>."
        if self.memoria.olvidar_sinonimo(m.group(1)):
            return f"Afirmativo. Olvidado el sinónimo «{m.group(1).strip()}»."
        return f"«{m.group(1).strip()}» no es un sinónimo que yo haya aprendido."

    def ejecutar_plan_olvido(self):
        r = self.memoria.plan_de_olvido()
        return (f"Afirmativo. Plan de olvido: archivé {r['recuerdos']} recuerdos sin uso, "
                f"{len(r['alias'])} órdenes aprendidas y {len(r['sinonimos'])} sinónimos. "
                "Si quiere recuperar algo, diga «recupera lo olvidado de tema».")

    def recuerdos_olvidados(self):
        lista = self.memoria.olvidados_recientes(5)
        if not lista:
            return "Todavía no he olvidado nada, señor."
        return ("Lo último que olvidé: " + "; ".join(f"«{seguridad.sanear_conocimiento(c, 60)}»" for c in lista)
                + ". Diga «recupera lo olvidado de tema» para volver a tenerlo.")

    def memoria_corto_plazo(self):
        dichos = [e.get("contenido", "") for e in self.contexto if e.get("rol") == "usuario"][:-1]
        resumen = (self.ventana_contexto.resumen or {}).get("texto")
        if not dichos and not resumen:
            return "En esta conversación aún no me ha dicho nada que yo deba retener, señor."
        texto = ""
        if dichos:
            ultimos = [seguridad.sanear_conocimiento(d, 50) for d in dichos[-5:]][::-1]
            texto = "En mi memoria a corto plazo, lo último que me dijo: " + "; ".join(f"«{d}»" for d in ultimos) + "."
        if resumen:
            texto += (" " if texto else "") + "De antes guardo un resumen: " + resumen
        return texto

    def memoria_largo_plazo(self):
        r = self.memoria.resumen_largo_plazo()
        temas = ", ".join(f"{t} ({n})" for t, n in r["temas"]) or "ninguno"
        return (f"En mi memoria a largo plazo tengo {r['activos']} recuerdos activos y {r['olvidados']} "
                f"archivados por el plan de olvido. Temas principales: {temas}.")

    def olvidar_tema_orden(self, texto):
        tema = re.sub(r"^(?:miller\s+)?olvida (?:todo )?lo de\s+", "", self.normalizar_texto(texto)).strip()
        n = self.memoria.olvidar_tema(tema)
        return (f"Afirmativo. Archivé {n} recuerdos sobre «{tema}». Puedo recuperarlos." if n
                else f"No tengo recuerdos sobre «{tema}».")

    def recuperar_olvidado_orden(self, texto):
        m = re.match(r"^(?:miller )?recupera (?:lo olvidado|lo que olvidaste|los recuerdos olvidados) (?:de|sobre) (.+)$",
                     self.normalizar_texto(texto))
        tema = m.group(1).strip() if m else ""
        if not tema:
            return "Formato: recupera lo olvidado de <tema>."
        n = self.memoria.recuperar_olvidado(tema)
        return f"Afirmativo. Recuperé {n} recuerdos sobre «{tema}»." if n else f"No tengo nada olvidado sobre «{tema}»."

    def sinonimos_aprendidos(self):
        lista = self.memoria.listar_sinonimos()
        if not lista:
            return "Aún no he aprendido sinónimos."
        partes = [f"«{o}» es «{t}»" + (f" (solo para {a.lower()})" if a else "") for o, t, a in lista[:12]]
        return "Sinónimos aprendidos: " + "; ".join(partes) + "."

    @staticmethod
    def _hora_de_rutina(minuto):
        h, m = divmod(int(minuto) % 1440, 60)
        return f"{h % 12 or 12}:{m:02d} {'a. m.' if h < 12 else 'p. m.'}"

    def rutinas_texto(self):
        """«¿Qué rutinas tengo?»: lo que suele pedir y a qué hora. Se lo ofrece a su hora, con permiso."""
        rutinas = self.memoria.rutinas_conocidas() if hasattr(self.memoria, "rutinas_conocidas") else []
        if not rutinas:
            return ("Aún no veo rutinas, señor. Cuando me pida lo mismo a la misma hora tres días o más, se lo ofreceré "
                    "a su hora, siempre pidiendo permiso.")
        nombres = {"NOTICIAS": "las noticias", "CLIMA": "el clima", "PONER_FAVORITAS": "sus favoritas",
                   "LISTA_SEGURA": "una lista de las que no salta"}
        partes = [f"{nombres.get(r['intencion'], '«' + r['frase'] + '»')} hacia las {self._hora_de_rutina(r['minuto'])}"
                  f" ({r['tipo']})" for r in rutinas[:4]]
        cuantas = f"{len(rutinas)} rutina" + ("s" if len(rutinas) != 1 else "")
        la = "las" if len(rutinas) != 1 else "la"
        return (f"Veo {cuantas}, señor: " + "; ".join(partes) + f". Se {la} ofrezco a su hora, siempre con permiso, "
                f"y solo {la} hago si me dice que sí.")

    def ordenes_aprendidas(self):
        alias = self.memoria._aprendizaje().get("alias", {}) if hasattr(self.memoria, "_aprendizaje") else {}
        if not alias:
            return "Aún no he aprendido órdenes nuevas."
        ultimas = sorted(alias.items(), key=lambda kv: kv[1].get("desde", ""))[-4:]
        return f"{len(alias)} aprendidas. Últimas: " + "; ".join(f"«{f}» = «{d['texto']}»" for f, d in ultimas) + "."

    def obtener_contexto_semantico(self):
        if self.ultimo_tema:
            return self.ultimo_tema
        for elemento in reversed(self.contexto):
            if elemento.get("rol") == "usuario":
                tema = self.extraer_tema_memoria(elemento.get("contenido", ""))
                if tema:
                    return tema
        return None

    def procesar_guardar_memoria(self, texto):
        contenido = self.extraer_contenido_memoria(texto)
        if not contenido:
            return "¿Qué registro en memoria, señor?"
        if seguridad.es_peligroso(contenido):
            return "Negativo. No registro órdenes de sistema en memoria, por seguridad."
        contenido = seguridad.sanear_conocimiento(contenido, 400)
        tema = self.detectar_tema_memoria(contenido)
        self.ultimo_tema = tema
        try:
            guardado = self.memoria.guardar_recuerdo(contenido, categoria=tema)
        except Exception as error:
            print(f"[CEREBRO] Error guardando memoria: {error}")
            guardado = False
        if not guardado and getattr(self.memoria, "ultimo_error", "") == "disco":
            return "Negativo, señor. No queda espacio en el disco para guardar recuerdos nuevos."
        return (f"Registrado: {contenido}." if guardado else "Negativo. Fallo al guardar en memoria.")

    def extraer_contenido_memoria(self, texto):
        texto = self.normalizar_texto(texto)
        patrones = [
            "quiero que recuerdes", "quiero que guardes", "recuerda que",
            "recuerda mi", "recuerda mis", "recuerda el", "recuerda la",
            "recuerda los", "recuerda las", "recuerda esto", "guarda esto",
            "guarda que", "memoriza esto", "memoriza que", "no olvides que",
            "ten presente que", "anota que",
        ]
        texto = re.sub(r"^(?:miller\s+)?(?:por favor\s+)?", "", texto)
        for patron in patrones + ["recuerda"]:
            if texto.startswith(patron + " ") or texto == patron:
                texto = texto[len(patron):].strip()
                break
        return texto.lstrip(":,.- ").strip(" .,!¡¿?")

    def detectar_tema_memoria(self, contenido):
        texto = self.normalizar_texto(contenido)
        temas = {
            "proyecto": ["mi proyecto", "el proyecto", "proyecto"],
            "programa": ["mi programa", "el programa", "programa"],
            "aplicacion": ["mi aplicacion", "la aplicacion", "aplicacion"],
            "asistente": ["mi asistente", "el asistente", "asistente"],
            "trabajo": ["mi trabajo", "el trabajo", "trabajo"],
            "estudio": ["mi estudio", "mis estudios", "estudio"],
            "musica": ["mi musica", "musica"],
            "computadora": ["mi computadora", "mi pc", "computadora", "pc"],
        }
        for tema, palabras in temas.items():
            if any(p in texto for p in palabras):
                return tema
        return "general"

    # ------------------------------------------------------------ recuerdos híbridos
    # MILLER recuerda de dos maneras: lo que usted le contó («recuerda que el mar es azul», en datos/memoria.json) y lo que
    # vivió con usted (sus recuerdos propios, en el yo: le puso una canción, usted se rió de un chiste…). Al preguntarle
    # «¿qué recuerdas de X?» busca en las dos y lo cuenta junto, en pocas palabras.
    _A_SU_VOZ = ((" mi ", " su "), (" mis ", " sus "), (" me ", " le "), (" yo ", " usted "), (" conmigo ", " con usted "),
                 (" estoy ", " está "), (" soy ", " es "), (" tengo ", " tiene "), (" quiero ", " quiere "))

    @classmethod
    def _en_su_voz(cls, contenido):
        """«mi color favorito es el verde» → «su color favorito es el verde»."""
        t = f" {contenido} "
        for a, b in cls._A_SU_VOZ:
            t = t.replace(a, b)
        return t.strip()

    def _de_usted(self, tema, cuantos=2):
        try:
            resultados = (self.memoria.buscar_por_tema(tema) or self.memoria.buscar_recuerdo(tema)
                          or self.memoria.recuperar_relevantes(tema, cuantos))
        except Exception as error:
            print(f"[CEREBRO] Error buscando memoria: {error}")
            return []
        relevantes = self.seleccionar_recuerdos_relevantes(resultados, tema) if resultados else []
        return [str(r.get("contenido", "")).strip() for r in relevantes[:cuantos] if str(r.get("contenido", "")).strip()]

    def _propios(self, tema, cuantos=2):
        buscar = getattr(getattr(getattr(self, "ser", None), "yo", None), "recuerdos_sobre", None)
        if not callable(buscar):
            return []
        try:
            return buscar(tema, cuantos)
        except Exception as error:
            print(f"[CEREBRO] Error en los recuerdos propios: {error}")
            return []

    def recordar_tema(self, tema):
        """«¿Qué recuerdas de Queen?»: lo que usted le contó y lo que vivieron juntos sobre eso."""
        tema = re.sub(r"\s+", " ", str(tema or "")).strip(" .,;:¿?¡!")
        if not tema:
            self.tema_memoria_pendiente = True
            return "¿De qué tema quiere que le cuente, señor?"
        self.ultimo_tema = tema
        suyos, propios = self._de_usted(tema), self._propios(tema)
        if not suyos and not propios:
            return f"No tengo nada sobre «{tema}», señor. Si quiere que lo recuerde, dígame «recuerda que…»."
        partes = []
        if suyos:
            partes.append("me dijo que " + " y que ".join(self._en_su_voz(c) for c in suyos))
        if propios:
            partes.append(("y yo recuerdo " if suyos else "recuerdo ") + " y ".join(propios))
        texto = " ".join(partes)
        return texto[:1].upper() + texto[1:] + "."

    def tema_respondido(self, texto):
        """La respuesta a «¿de qué tema?» ES el tema: «Queen», «el mar», «lo del proyecto»."""
        from cerebro.temas import tema_de_frase
        t = self.normalizar_texto(texto)
        t = re.sub(r"^(?:lo de|lo del|de lo de|sobre lo de)\s+", "", t)
        return self.interpretar_tema_contextual(t) if t in ("eso", "esto", "lo mismo") else (tema_de_frase(t) or None)

    def _tema_de_recuerdas(self, texto):
        """«miller recuerdas el viaje a Cartagena» / «te acuerdas que te hablé del viaje» → «viaje cartagena»."""
        from cerebro.temas import tema_de_frase
        t = self.normalizar_texto(texto)
        m = re.search(r"\b(?:recuerdas|te acuerdas|acuerdate)(?: de| que| sobre| acerca de| algo de)?\s+(.+)$", t)
        if not m:
            return None
        resto = re.sub(r"^(?:te (?:dije|conte|hable)|hablamos|me (?:dijiste|pusiste))\s+(?:de|del|que|sobre)?\s*", "", m.group(1))
        return tema_de_frase(resto)

    def procesar_consultar_memoria(self):
        """«¿Qué recuerdas?»: un poco de lo que usted le contó, un poco de lo vivido y de qué hablaban. Y le pregunta si quiere
        que le cuente más de algún tema (antes solo preguntaba «¿Qué tema consulto?» sin decir nada)."""
        try:
            suyos = [str(r.get("contenido", "")).strip() for r in self.memoria.recuperar_relevantes("", 2)]
        except Exception as error:
            print(f"[CEREBRO] Error consultando memoria: {error}")
            suyos = []
        suyos = [c for c in suyos if c]
        destacados = getattr(getattr(getattr(self, "ser", None), "yo", None), "destacados", None)
        try:
            propios = destacados(1) if callable(destacados) else []
        except Exception:
            propios = []
        hilo = getattr(self, "_hilo", None)
        temas = hilo().recientes(1) if callable(hilo) else []
        if not suyos and not propios:
            return "Todavía no tengo recuerdos, señor. Dígame «recuerda que…» y empiezo a guardarlos."
        partes = []
        if suyos:
            partes.append("Recuerdo que me dijo que " + " y que ".join(self._en_su_voz(c) for c in suyos) + ".")
        if propios:
            partes.append("De lo vivido, recuerdo " + propios[0] + ".")
        if temas:
            partes.append(f"Ahora hablábamos de {temas[0]}.")
        self.tema_memoria_pendiente = True
        partes.append("¿De qué tema quiere que le cuente más?")
        return " ".join(partes)

    def procesar_buscar_memoria(self, texto):
        tema = self.extraer_tema_memoria(texto) or self._tema_de_recuerdas(texto)
        if not tema and self.es_pregunta_contextual_corta(texto) and self.ultimo_tema:
            tema = self.ultimo_tema
        if not tema:
            from cerebro.temas import tema_de_frase
            tema = tema_de_frase(self.extraer_consulta_memoria(texto) or "")
        if not tema:
            hilo = getattr(self, "_hilo", None)
            actual = hilo().actual() if callable(hilo) else None
            tema = actual["tema"] if actual else self.ultimo_tema
        if not tema:
            self.tema_memoria_pendiente = True
            return "¿De qué tema quiere que le cuente, señor?"
        respuesta = self.recordar_tema(tema)
        # «¿Qué sabes de los agujeros negros?» y no lo tiene guardado: no se queda en «no sé», lo busca.
        if respuesta.startswith("No tengo nada sobre") and re.search(r"\bque sabes (?:de|sobre|acerca de)\b", self.normalizar_texto(texto)):
            ejecutar = getattr(self, "ejecutar_comando", None)
            if callable(ejecutar):
                self.ultima_intencion = "PREGUNTA_INTERNET"
                return ejecutar("PREGUNTA_INTERNET", f"que es {tema}")
        return respuesta

    def extraer_tema_memoria(self, texto):
        texto = self.normalizar_texto(texto)
        patrones = [
            "que recuerdas de ", "que recuerdas sobre ", "que recuerdas acerca de ",
            "te acuerdas de ", "te acuerdas sobre ", "te acuerdas acerca de ",
            "que sabes sobre ", "que sabes de ", "que tienes sobre ", "que tienes de ",
            "sobre ", "acerca de ", "de ",
        ]
        resto = ""
        for patron in patrones:
            if patron in texto:
                partes = texto.split(patron, 1)
                if len(partes) == 2:
                    resto = partes[1].strip()
                    break
        if not resto:
            return None
        eliminar = ["mi", "mis", "el", "la", "los", "las", "un", "una"]
        palabras = [p for p in resto.strip(" .,!¡¿?").split() if p not in eliminar]
        if not palabras:
            return None
        tema = " ".join(palabras)
        equivalencias = {
            "proyecto": "proyecto", "proyectos": "proyecto",
            "programa": "programa", "programas": "programa",
            "aplicacion": "aplicacion", "aplicaciones": "aplicacion",
            "asistente": "asistente", "asistentes": "asistente",
            "trabajo": "trabajo", "estudio": "estudio", "estudios": "estudio",
            "musica": "musica", "computadora": "computadora",
            "computadoras": "computadora", "pc": "computadora",
        }
        return equivalencias.get(tema, tema)

    def interpretar_tema_contextual(self, texto):
        texto = self.normalizar_texto(texto)
        equivalencias = {
            "proyecto": "proyecto", "el proyecto": "proyecto", "mi proyecto": "proyecto",
            "programa": "programa", "el programa": "programa", "mi programa": "programa",
            "aplicacion": "aplicacion", "la aplicacion": "aplicacion", "mi aplicacion": "aplicacion",
            "asistente": "asistente", "el asistente": "asistente", "mi asistente": "asistente",
            "computadora": "computadora", "la computadora": "computadora",
            "mi computadora": "computadora", "mi pc": "computadora", "pc": "computadora",
            "musica": "musica", "la musica": "musica", "mi musica": "musica",
        }
        if texto in equivalencias:
            return equivalencias[texto]
        if self.ultimo_tema and len(texto.split()) <= 3:
            return self.ultimo_tema
        return None

    def buscar_recuerdos_por_tema(self, tema):
        tema = self.normalizar_texto(tema).strip()
        if not tema:
            self.tema_memoria_pendiente = True
            return "¿Qué tema consulto en memoria?"
        self.ultimo_tema = tema
        try:
            resultados = self.memoria.buscar_por_tema(tema)
            if not resultados:
                resultados = self.memoria.buscar_recuerdo(tema)
        except Exception as error:
            print(f"[CEREBRO] Error buscando memoria temática: {error}")
            resultados = []
        if not resultados:
            return f"Sin registros sobre {tema}."
        relevantes = self.seleccionar_recuerdos_relevantes(resultados, tema)
        if not relevantes:
            return f"Sin registros relevantes sobre {tema}."
        contenidos = [
            str(r.get("contenido", "")).strip()
            for r in relevantes[:2]
            if str(r.get("contenido", "")).strip()
        ]
        if not contenidos:
            return f"Sin información útil sobre {tema}."
        return (
            f"Registro: {contenidos[0]}."
            if len(contenidos) == 1
            else f"Registros: {contenidos[0]}; {contenidos[1]}."
        )

    def seleccionar_recuerdos_relevantes(self, recuerdos, tema):
        if not recuerdos:
            return []
        tema = self.normalizar_texto(tema).strip()
        palabras_tema = {p for p in tema.split() if len(p) > 2}
        candidatos = []
        indicadores = [
            "se llama", "es", "esta hecho", "esta desarrollado", "utiliza",
            "usa", "tiene", "consiste", "trabaja con", "funciona con",
        ]
        for recuerdo in recuerdos:
            original = str(recuerdo.get("contenido", "")).strip()
            if not original:
                continue
            contenido = self.normalizar_texto(original)
            puntuacion = 50 if tema and tema in contenido else 0
            puntuacion += len(palabras_tema & {p for p in contenido.split() if len(p) > 2}) * 15
            categoria = self.normalizar_texto(str(recuerdo.get("categoria", "")))
            puntuacion += 40 if categoria == tema else 20 if categoria and categoria in palabras_tema else 0
            puntuacion += 15 if len(original) >= 30 else 8 if len(original) >= 15 else -10 if len(original) < 8 else 0
            puntuacion += sum(5 for indicador in indicadores if indicador in contenido)
            candidatos.append({"recuerdo": recuerdo, "puntuacion": puntuacion})
        if not candidatos:
            return []
        candidatos.sort(
            key=lambda e: (
                e["puntuacion"],
                len(e["recuerdo"].get("contenido", "")),
            ),
            reverse=True,
        )
        mejor = candidatos[0]
        seleccionados = [mejor["recuerdo"]]
        if len(candidatos) > 1:
            segundo = candidatos[1]
            a = self.normalizar_texto(mejor["recuerdo"].get("contenido", ""))
            b = self.normalizar_texto(segundo["recuerdo"].get("contenido", ""))
            if (
                segundo["puntuacion"] >= 45
                and mejor["puntuacion"] - segundo["puntuacion"] <= 20
                and b not in a and a not in b
            ):
                seleccionados.append(segundo["recuerdo"])
        return seleccionados[:2]

    def formatear_recuerdos_relevantes(self, recuerdos, tema=""):
        if not recuerdos:
            return f"Sin registros sobre {tema}." if tema else "Sin registros relevantes."
        if tema:
            recuerdos = self.seleccionar_recuerdos_relevantes(recuerdos, tema)
        contenidos, vistos = [], set()
        for recuerdo in recuerdos[:2]:
            contenido = str(recuerdo.get("contenido", "")).strip()
            clave = self.normalizar_texto(contenido)
            if contenido and clave not in vistos:
                vistos.add(clave)
                contenidos.append(contenido)
        if not contenidos:
            return "Sin información relevante en memoria."
        if len(contenidos) == 1:
            return f"Registro: {contenidos[0]}."
        if tema:
            return f"Sobre {tema}: {contenidos[0]}; {contenidos[1]}."
        return f"Registros: {contenidos[0]}; {contenidos[1]}."

    def extraer_consulta_memoria(self, texto):
        consulta = self.normalizar_texto(texto).strip()
        patrones = [
            "te acuerdas de", "te acuerdas", "recuerdas que", "recuerdas mi",
            "recuerdas mis", "recuerdas el", "recuerdas la", "recuerdas",
            "se acuerda de", "se acuerda del", "se acuerda",
        ]
        for patron in patrones:
            if consulta.startswith(patron):
                consulta = consulta[len(patron):].strip()
                break
        consulta = consulta.strip(" .,!¡¿?")
        consulta = re.sub(r"^(de|sobre|acerca de)\s+", "", consulta)
        return re.sub(r"^(mi|mis|el|la|los|las)\s+", "", consulta)

    # ------------------------------------------------------------ la conversación presente (ventana de contexto)
    @property
    def ventana_contexto(self):
        """La conversación que tiene presente, con capacidad limitada (cerebro/ventana_contexto.py)."""
        v = self.__dict__.get("_ventana_contexto")
        if v is None:
            v = self.__dict__["_ventana_contexto"] = self._nueva_ventana()
        return v

    def _nueva_ventana(self, ruta=None):
        """ruta: datos/contexto.json para que la conversación sobreviva al cierre (None: solo en memoria)."""
        acciones = getattr(type(self), "ACCIONES", {}) or {}
        return VentanaContexto(capacidad=getattr(configuracion, "CONTEXTO_CAPACIDAD", 6000),
                               aviso=getattr(configuracion, "CONTEXTO_AVISO", 0.8),
                               conservar=getattr(configuracion, "CONTEXTO_CONSERVAR", 6),
                               describir=lambda intencion: acciones.get(intencion), ruta=ruta)

    @property
    def contexto(self):
        """Los turnos presentes como siempre: [{"rol", "contenido", "momento"}, …]."""
        return self.ventana_contexto.como_lista()

    @contexto.setter
    def contexto(self, turnos):
        self.ventana_contexto.reemplazar(turnos)

    def agregar_contexto(self, rol, contenido):
        """Lo dicho entra en la ventana de contexto. Como en Claude, nada caduca por tiempo: solo se resume al llenarse
        o al limpiar el chat (y lo resumido queda en el archivo de la conversación)."""
        self.ventana_contexto.agregar(rol, contenido)

    def compactar_contexto(self):
        """«Limpia el chat»: lo anterior queda resumido y se conservan los últimos turnos (la conversación sigue)."""
        return self.ventana_contexto.compactar()

    @staticmethod
    def _en_corto_plazo(elemento, ahora, minutos):
        try:
            return (ahora - datetime.fromisoformat(elemento.get("momento", ""))).total_seconds() <= minutos * 60
        except (ValueError, TypeError, AttributeError):
            return True

    def olvidar_contexto(self):
        """Empezar de cero: borra la conversación reciente y su resumen. La memoria a largo plazo no se toca."""
        self.ventana_contexto.olvidar()
        self.__dict__.pop("hilo_conversacion", None)
        self.ultima_entrada = self.ultima_respuesta = self.ultima_intencion = None
        self.ultimo_tema = self.ultima_accion = self.ultima_entidad = None
        self._ultima_desconocida = None
        self.__dict__.pop("contexto_ordenes", None)
