"""MILLER · Prueba de las noticias: dos del día, y cada vez que las pide, otras."""
import sys as _sys
from pathlib import Path as _Path
RAIZ = _Path(__file__).resolve().parent.parent
if str(RAIZ) not in _sys.path:
    _sys.path.insert(0, str(RAIZ))
import os
import tempfile
from datetime import datetime, timedelta, timezone

os.environ.setdefault("MILLER_DIR_SEGURIDAD", tempfile.mkdtemp(prefix="msec_noticias_"))
import utilidades.noticias as mod  # noqa: E402

fallos = []


def comprobar(condicion, mensaje):
    print(("  OK    " if condicion else "  FALLO ") + mensaje)
    if not condicion:
        fallos.append(mensaje)


def rss(items):
    cuerpo = "".join(f"<item><title>{t} - {f}</title><link>https://x/{i}</link><pubDate>{d}</pubDate><source url='https://{f}'>{f}"
                     f"</source></item>" for i, (t, f, d) in enumerate(items))
    return f"<?xml version='1.0'?><rss><channel>{cuerpo}</channel></rss>"


def fecha_rfc(horas_atras):
    return (datetime.now(timezone.utc) - timedelta(hours=horas_atras)).strftime("%a, %d %b %Y %H:%M:%S GMT")


print("1. Lee el RSS de Google Noticias")
ahora_local = datetime.now()
horas = min(1, max(0, ahora_local.hour - 0.2))         # algo de hoy aunque sea muy temprano
lista = mod.Noticias.leer_rss(rss([("El Congreso aprueba la reforma", "El Tiempo", fecha_rfc(horas))]))
comprobar(lista[0]["titulo"] == "El Congreso aprueba la reforma" and lista[0]["fuente"] == "El Tiempo",
          f"título sin « - periódico» y su fuente: {lista[0]}")
comprobar(lista[0]["fecha"][:10] == ahora_local.strftime("%Y-%m-%d") or ahora_local.hour == 0, "con su fecha en hora local")

print("2. Dos del día, y cada vez otras")
datos = _Path(tempfile.mkdtemp())
mod._RUTA_DATOS = datos
n = mod.Noticias()
hoy = datetime.now().isoformat(timespec="minutes")
viejo = (datetime.now() - timedelta(days=3)).isoformat(timespec="minutes")
lote = [{"titulo": t, "fuente": f, "fecha": hoy} for t, f in (
    ("El Congreso aprueba la reforma pensional", "El Tiempo"), ("Congreso aprueba reforma pensional en último debate", "Semana"),
    ("Sube el precio del dólar en Colombia", "Portafolio"), ("Nueva línea del metro de Bogotá avanza", "El Espectador"),
    ("Millonarios gana la final del torneo", "AS"), ("Llegan lluvias al Caribe colombiano", "El Heraldo"), ("Abren un nuevo hospital en Cali", "El País"))]
lote.append({"titulo": "Noticia de hace tres días sobre el clima", "fuente": "X", "fecha": viejo})
llamadas = []
n._obtener_noticias_red = lambda cantidad, tema: (llamadas.append(1), list(lote))[1]
vistas = []
for vez in range(3):
    r = n.obtener_resumen()
    comprobar(r.startswith("Noticias de hoy,") and " 1. " in r and " 2. " in r and " 3. " not in r, f"vez {vez + 1}: {r[:110]}…")
    vistas.append(r)
titulares = [t for r in vistas for t in r.split(" 1. ")[1].split(" 2. ")]
comprobar(len(set(titulares)) == 6, "cada vez, otras dos")
comprobar(sum("reforma pensional" in r for r in vistas) == 1, "la misma noticia de dos periódicos se cuenta una vez")
comprobar(not any("tres días" in r for r in vistas), "nunca las de otros días")
r = n.obtener_resumen()
comprobar(r.startswith("Ya le conté"), f"cuando se le acaban, lo dice: {r}")
comprobar(len(llamadas) >= 2, "y antes vuelve a buscar por si hay nuevas")

print("3. Lo contado se recuerda (aunque se cierre MILLER)")
n2 = mod.Noticias()
n2._obtener_noticias_red = lambda cantidad, tema: list(lote)
comprobar(n2.obtener_resumen().startswith("Ya le conté"), "otra sesión no las repite")
lote.append({"titulo": "Récord de turistas en Cartagena esta temporada", "fuente": "El Universal", "fecha": hoy})
n2._cache.clear()
r = n2.obtener_resumen()
comprobar("Cartagena" in r and " 2. " not in r, f"si sale una nueva, cuenta esa: {r}")

print("4. Sin internet")
n3 = mod.Noticias()
n3._obtener_noticias_red = lambda cantidad, tema: []
r = n3.obtener_resumen()
comprobar(r.startswith("Sin conexión") and "tres días" not in r, f"lo dice, sin contar noticias viejas: {r}")
mod._RUTA_DATOS = _Path(tempfile.mkdtemp())
n4 = mod.Noticias()
n4._obtener_noticias_red = lambda cantidad, tema: list(lote)
n4._lote()
n4._cache.clear()
n4._obtener_noticias_red = lambda cantidad, tema: []
r = n4.obtener_resumen()
comprobar(r.startswith("Sin conexión. De las noticias de hoy") and " 2. " in r, f"con las de hoy guardadas: {r[:90]}…")

print()
print("RESULTADO:", "OK" if not fallos else f"FALLO ({len(fallos)})")
if fallos:
    raise SystemExit(1)
