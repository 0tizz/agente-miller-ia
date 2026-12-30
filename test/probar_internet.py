"""MILLER · test.probar_internet: la consulta a internet sin red. Wikipedia con 429 (límite) se pausa y se explica;
DuckDuckGo con verificación antirrobots se detecta como bloqueo; Wikipedia responde con su resumen; el User-Agent
que se envía a Wikimedia es descriptivo, no un navegador falso."""
import sys
import json
import time
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from utilidades import consulta_internet as ci  # noqa: E402

fallos = 0


def comprobar(nombre, cumple, detalle=""):
    global fallos
    fallos += not cumple
    print(f"  {'OK   ' if cumple else 'FALLO'} {nombre}" + (f"  ({detalle})" if detalle and not cumple else ""))


RESUMEN = "La fotosíntesis es el proceso mediante el que las plantas convierten la luz en energía química. Ocurre en los cloroplastos."
DUCK_BLOQUEADO = "<html><body><div class='anomaly-modal'>Unusual traffic from your network</div></body></html>"


def red(wiki="ok", duck="bloqueado", error_wiki=None):
    """Sustituye _leer: devuelve lo que diría cada servicio y cuenta las llamadas."""
    llamadas = []

    def leer(url, datos=None, agente=ci.AGENTE):
        llamadas.append(("wikipedia" if "wikipedia" in url else "duckduckgo", agente))
        if "wikipedia" in url:
            if wiki == "limite":
                raise ci._Limitado(120)
            if error_wiki:
                raise error_wiki
            if "api.php" in url:
                return json.dumps({"query": {"search": [{"title": "Fotosíntesis"}]}})
            return json.dumps({"extract": RESUMEN})
        if duck == "bloqueado":
            return DUCK_BLOQUEADO
        return "<html></html>"
    return leer, llamadas


def consultor(leer):
    c = ci.ConsultorInternet()
    c.hay_conexion = lambda: True
    c._leer = leer
    return c


print("1. Una definición se responde con Wikipedia")
leer, llamadas = red(wiki="ok")
r = consultor(leer).consultar("que es la fotosintesis")
comprobar("respuesta correcta", r.get("ok") and "fotosíntesis" in r["texto"].lower(), str(r)[:120])
comprobar("la fuente es Wikipedia", r.get("fuente") == "Wikipedia", str(r.get("fuente")))
comprobar("usa el User-Agent de Wikimedia", llamadas and llamadas[0] == ("wikipedia", ci.AGENTE_WIKIMEDIA), str(llamadas[:1]))

print("2. Límite de Wikipedia (429): se explica, no se dice «abortada»")
leer, llamadas = red(wiki="limite", duck="bloqueado")
c = consultor(leer)
r = c.consultar("que es la fotosintesis")
comprobar("motivo límite", r.get("motivo") == "limite", str(r))
n = len(llamadas)
r2 = c.consultar("que es el agua")
comprobar("con Wikipedia en pausa no vuelve a llamarla", not any(l[0] == "wikipedia" for l in llamadas[n:]), str(llamadas[n:]))
comprobar("y sigue explicando el límite", r2.get("motivo") == "limite", str(r2))

print("3. DuckDuckGo con verificación antirrobots: bloqueo, no «sin resultados»")
leer, llamadas = red(wiki="error_no", duck="bloqueado")
r = consultor(leer).consultar("quien gano la copa")
comprobar("Wikipedia responde, DuckDuckGo bloquea: el resultado es de Wikipedia",
          r.get("ok") and r.get("fuente") == "Wikipedia", str(r)[:120])
leer, llamadas = red(wiki="limite", duck="bloqueado")
r = consultor(leer).consultar("quien gano la copa")
comprobar("ambos fallan: se explica el límite de Wikipedia", r.get("motivo") == "limite", str(r))

print("4. Un error de red real se marca como error")
leer, llamadas = red(wiki="error_si", duck="bloqueado", error_wiki=OSError("red caída"))
r = consultor(leer).consultar("que es la fotosintesis")
comprobar("motivo error", r.get("motivo") == "error", str(r))

print("5. Sin resultados en ningún sitio")
def vacio(url, datos=None, agente=ci.AGENTE):
    if "wikipedia" in url:
        return json.dumps({"query": {"search": []}})
    return "<html></html>"
r = consultor(vacio).consultar("cuantos planetas hay en el sistema solar fuera de todo")
comprobar("motivo sin_resultados", r.get("motivo") == "sin_resultados", str(r))

print("6. El 429 real de urllib llega como límite con el espera del servidor")
cabeceras_enviadas = {}
def urlopen_falso(peticion, timeout=None):
    cabeceras_enviadas.update(dict(peticion.header_items()))
    raise HTTPError(peticion.full_url, 429, "Too Many Requests", {"Retry-After": "240"}, BytesIO(b""))
original = ci.urlopen
ci.urlopen = urlopen_falso
try:
    c = ci.ConsultorInternet()
    try:
        c._leer("https://es.wikipedia.org/w/api.php?action=query", agente=ci.AGENTE_WIKIMEDIA)
        comprobar("lanza el límite", False)
    except ci._Limitado as limite:
        comprobar("lanza _Limitado con el Retry-After", limite.espera == 240, str(limite.espera))
finally:
    ci.urlopen = original
comprobar("el agente enviado es el descriptivo", cabeceras_enviadas.get("User-agent") == ci.AGENTE_WIKIMEDIA, str(cabeceras_enviadas))
comprobar("y lleva Api-User-Agent", cabeceras_enviadas.get("Api-user-agent") == ci.AGENTE_WIKIMEDIA)

print("7. Preguntas, analizador de resultados y sin conexión (lo que comprobaba la prueba anterior, sin red)")
c = ci.ConsultorInternet()
comprobar("limpia la palabra de activación", c.limpiar_pregunta("miller cuando juega nacional") == "cuando juega nacional")
comprobar("limpia 'busca en internet'", c.limpiar_pregunta("busca en internet quien es Shakira") == "quien es Shakira")
muestra = ('<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.ejemplo.com%2Fx">Titulo</a>'
           '<a class="result__snippet" href="x">Atlético Nacional juega el sábado a las 8 p. m. contra '
           'Millonarios en el estadio Atanasio Girardot de Medellín.</a>')
analizador = ci._ParserDuck()
analizador.feed(muestra)
comprobar("el analizador extrae el fragmento", bool(analizador.resultados) and "sábado" in analizador.resultados[0]["fragmento"])
comprobar("identifica la fuente", c._dominio(analizador.resultados[0]["url"]) == "ejemplo.com")
comprobar("acorta respuestas largas", len(c._acortar("Frase uno. " * 60)) <= c.MAX_CARACTERES + 1)
sin_red = ci.ConsultorInternet()
sin_red._conexion = (time.monotonic() + 999, False)
inicio = time.monotonic()
resultado = sin_red.consultar("cuando juega nacional")
comprobar("sin conexión responde al instante", resultado == {"ok": False, "motivo": "sin_conexion"} and time.monotonic() - inicio < 0.5, str(resultado))

print("RESULTADO:", "OK" if fallos == 0 else f"{fallos} FALLO(S)")
sys.exit(1 if fallos else 0)
