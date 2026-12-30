"""MILLER · Cuánto ha escuchado: sale de su memoria musical local (la que guarda el reproductor). Sin internet."""
from datetime import datetime

from utilidades.periodos import en_periodo


def resumen(memoria, periodo="hoy", hoy=None, top=3):
    """Minutos, reproducciones y los artistas y canciones más sonados del periodo. None si no hay nada."""
    hoy = hoy or datetime.now().date()
    diario = memoria.get("diario") if isinstance(memoria, dict) else None
    if not isinstance(diario, dict):
        return None
    dias = [d for k, d in diario.items() if isinstance(d, dict) and en_periodo(k, periodo, hoy)]
    if not dias:
        return None
    artistas, canciones = {}, {}
    for dia in dias:
        for nombre, veces in (dia.get("artistas") or {}).items():
            artistas[nombre] = artistas.get(nombre, 0) + int(veces or 0)
        for nombre, veces in (dia.get("canciones") or {}).items():
            canciones[nombre] = canciones.get(nombre, 0) + int(veces or 0)
    return {
        "minutos": sum(float(d.get("minutos") or 0) for d in dias),
        "reproducciones": sum(int(d.get("reproducciones") or 0) for d in dias),
        "artistas": _mejores(artistas, top),
        "canciones": _mejores(canciones, top),
    }


def _mejores(conteo, top):
    return [nombre for nombre, veces in sorted(conteo.items(), key=lambda x: (-x[1], x[0]))[:top] if veces > 0]


def duracion(minutos):
    """«45 minutos», «1 hora», «2 horas y 5 minutos»."""
    total = int(round(float(minutos or 0)))
    horas, minutos_resto = divmod(total, 60)
    if horas == 0:
        return f"{minutos_resto} minuto" + ("" if minutos_resto == 1 else "s")
    texto = f"{horas} hora" + ("" if horas == 1 else "s")
    if minutos_resto:
        texto += f" y {minutos_resto} minuto" + ("" if minutos_resto == 1 else "s")
    return texto
