"""MILLER · Nivel de la batería del equipo (Windows: GetSystemPowerStatus; Linux: /sys). Sin librerías extra."""
from pathlib import Path
from utilidades import plataforma


def estado():
    """{'porcentaje': int|None, 'cargando': bool|None, 'enchufado': bool|None, 'minutos': int|None, 'hay_bateria': bool}"""
    if plataforma.ES_WINDOWS:
        try:
            import ctypes

            class _Estado(ctypes.Structure):
                _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                            ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                            ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
            e = _Estado()
            if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(e)):
                return {"hay_bateria": False}
            sin_bateria = e.BatteryFlag == 128 or e.BatteryFlag == 255 and e.BatteryLifePercent == 255
            porcentaje = None if e.BatteryLifePercent == 255 else int(e.BatteryLifePercent)
            enchufado = {0: False, 1: True}.get(e.ACLineStatus)
            minutos = None if e.BatteryLifeTime in (0xFFFFFFFF, -1) else int(e.BatteryLifeTime) // 60
            return {"hay_bateria": not sin_bateria and porcentaje is not None, "porcentaje": porcentaje,
                    "enchufado": enchufado, "cargando": bool(e.BatteryFlag & 8), "minutos": minutos}
        except Exception:
            return {"hay_bateria": False}
    base = Path("/sys/class/power_supply")
    try:
        for d in base.iterdir():
            if (d / "type").read_text().strip() == "Battery":
                porcentaje = int((d / "capacity").read_text().strip())
                st = (d / "status").read_text().strip().lower()
                return {"hay_bateria": True, "porcentaje": porcentaje, "cargando": st == "charging",
                        "enchufado": st in ("charging", "full", "not charging"), "minutos": None}
    except OSError:
        pass
    return {"hay_bateria": False}


_salud_cache = {"t": -1e9, "valor": None}
SALUD_VIGENCIA_S = 3600.0          # la salud de la batería cambia en meses: se lee como mucho una vez por hora


def _leer_entero(ruta):
    try:
        return int(Path(ruta).read_text().strip())
    except (OSError, ValueError):
        return None


def _salud_linux(base=Path("/sys/class/power_supply")):
    try:
        carpetas = list(base.iterdir())
    except OSError:
        return None
    for d in carpetas:
        try:
            if (d / "type").read_text().strip() != "Battery":
                continue
        except OSError:
            continue
        for lleno, diseno in (("energy_full", "energy_full_design"), ("charge_full", "charge_full_design")):
            actual, original = _leer_entero(d / lleno), _leer_entero(d / diseno)
            if actual and original and original > 0:
                ciclos = _leer_entero(d / "cycle_count")
                return {"salud": round(min(100.0, 100.0 * actual / original), 1), "ciclos": ciclos or None}
    return None


def _salud_windows():
    """Capacidad de diseño y actual por WMI (root/wmi), con PowerShell sin ventana ni shell."""
    import subprocess
    try:
        from utilidades.formatos import opciones_proceso
        extra = opciones_proceso()
    except Exception:
        extra = {}
    orden = ("$f=(Get-CimInstance -Namespace root/wmi -ClassName BatteryFullChargedCapacity -ErrorAction Stop)"
             "|Select-Object -First 1 -ExpandProperty FullChargedCapacity;"
             "$d=(Get-CimInstance -Namespace root/wmi -ClassName BatteryStaticData -ErrorAction Stop)"
             "|Select-Object -First 1 -ExpandProperty DesignedCapacity;"
             "$c=(Get-CimInstance -Namespace root/wmi -ClassName BatteryCycleCount -ErrorAction SilentlyContinue)"
             "|Select-Object -First 1 -ExpandProperty CycleCount;"
             "Write-Output \"$f;$d;$c\"")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", orden], capture_output=True,
                           text=True, timeout=15, stdin=subprocess.DEVNULL, **extra)
        partes = (r.stdout or "").strip().split(";")
        actual, original = int(partes[0]), int(partes[1])
        ciclos = int(partes[2]) if len(partes) > 2 and partes[2].strip().isdigit() else None
    except Exception:
        return None
    if original <= 0 or actual <= 0:
        return None
    return {"salud": round(min(100.0, 100.0 * actual / original), 1), "ciclos": ciclos or None}


def salud(forzar=False):
    """Cuánto conserva la batería de su capacidad original: {'salud': % , 'ciclos': n|None}, o None si no hay batería o
    el equipo no lo dice. Se guarda una hora."""
    import time
    if not forzar and time.monotonic() - _salud_cache["t"] < SALUD_VIGENCIA_S:
        return _salud_cache["valor"]
    valor = None
    if estado().get("hay_bateria"):
        valor = _salud_windows() if plataforma.ES_WINDOWS else _salud_linux()
    _salud_cache.update(t=time.monotonic(), valor=valor)
    return valor


def describir(e=None):
    e = estado() if e is None else e
    if not e.get("hay_bateria"):
        return "Este equipo no tiene batería: funciona conectado a la corriente."
    p = e.get("porcentaje")
    partes = [f"Batería al {p} %"]
    if e.get("cargando"):
        partes.append("cargando")
    elif e.get("enchufado"):
        partes.append("conectada a la corriente")
    texto = ", ".join(partes) + "."
    minutos = e.get("minutos")
    if minutos and not e.get("enchufado"):
        h, m = divmod(minutos, 60)
        texto += f" Quedan unas {h} h {m:02d} min." if h else f" Quedan unos {m} minutos."
    if p is not None and p <= 15 and not e.get("enchufado"):
        texto += " Conviene conectar el cargador, señor."
    return texto
