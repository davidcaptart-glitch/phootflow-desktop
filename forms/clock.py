"""En qué se va el tiempo cuando el motor de sólidos tarda (sin Qt). Un registro en este equipo, que no se envía a ningún sitio.

Solo se apunta lo que tarda de más: `%APPDATA%\\PhootFlow\\forms\\tiempos.jsonl`, las últimas `KEEP`, sin nombres de piezas, archivos ni carpetas. De
cada trabajo se sabe cuánto ha esperado a otro, cuánto ha tardado en arrancar el motor, cuánto en escribir y leer sus archivos (ahí se nota un
antivirus), cuánto ha calculado de verdad (procesador) y cuánto ha estado parado, y cómo iba el equipo de memoria.

    python -m forms.clock          # lo apuntado, con su motivo
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time

SLOW, IDLE = 20.0, 3.0           # s: lo que tarda un trabajo, o lo que pasa parado, para que se apunte
KEEP = 300
_lock = threading.Lock()


def path() -> str:
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "PhootFlow", "forms", "tiempos.jsonl")


def memory() -> dict:
    """{ram, commit}: lo que queda libre, en MB, de memoria y de memoria virtual. {} si no se sabe."""
    if os.name != "nt":
        return {}
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in (
            "ram_all", "ram", "commit_all", "commit", "virtual_all", "virtual", "more")]
    s = Status()
    s.size = ctypes.sizeof(s)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
        return {}
    return {"ram": s.ram >> 20, "commit": s.commit >> 20}


def faults() -> int:
    """Cuántas veces ha tenido que ir este proceso a por una página de memoria que no tenía a mano."""
    if os.name != "nt":
        return 0
    import ctypes

    class Counters(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [(f"x{i}", ctypes.c_size_t) for i in range(8)]
    c = Counters()
    c.size = ctypes.sizeof(c)
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    ok = k.K32GetProcessMemoryInfo(ctypes.c_void_p(k.GetCurrentProcess()), ctypes.byref(c), c.size)
    return int(c.faults) if ok else 0


def idle(r: dict) -> float:
    """Segundos en los que nadie calculaba."""
    return max(0.0, r["total"] - r.get("cpu", 0.0) - r.get("start_cpu", 0.0))


def why(r: dict) -> str:
    """En una frase, dónde se ha ido el tiempo de un apunte."""
    parts = {"queue": r.get("queue", 0.0), "start": max(0.0, r.get("start", 0.0) - r.get("start_cpu", 0.0)), "files": r.get("files", 0.0),
             "stuck": max(0.0, r.get("work", 0.0) - r.get("cpu", 0.0))}
    parts["between"] = max(0.0, r["total"] - r.get("queue", 0.0) - r.get("start", 0.0) - r.get("files", 0.0) - r.get("work", 0.0))
    k = max(parts, key=parts.get)
    s = parts[k]
    if s < IDLE or s < r.get("cpu", 0.0) / 2:
        return "Calculando: la pieza da ese trabajo"
    low = min(r.get("ram", 1 << 20), r.get("commit", 1 << 20)) < 1024
    tail = ". El equipo estaba casi sin memoria" if low else ""
    return {"queue": f"Esperando a que acabara otro trabajo del motor, {s:.0f} s",
            "start": f"Arrancando el motor, {s:.0f} s parado: Windows, el disco o el antivirus al cargarlo",
            "files": f"Escribiendo y leyendo sus archivos, {s:.0f} s: el disco o el antivirus",
            "stuck": f"El motor, a mitad del cálculo, {s:.0f} s sin procesador: falta de memoria u otros programas",
            "between": f"El motor había contestado o no le llegaba el encargo, {s:.0f} s: es cosa de PhootFlow"}[k] + tail


def note(r: dict) -> bool:
    """Apunta un trabajo si ha tardado de más. Nunca falla: un registro no puede estropear nada."""
    try:
        if r["total"] < SLOW and idle(r) < IDLE:
            return False
        r = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), **{k: round(v, 2) if isinstance(v, float) else v for k, v in r.items()}, **memory()}
        line = json.dumps({**r, "why": why(r)}, ensure_ascii=False)
        with _lock:
            p = path()
            os.makedirs(os.path.dirname(p), exist_ok=True)
            old = read(p, raw=True)
            if len(old) >= KEEP:
                with open(p + ".part", "w", encoding="utf-8") as f:
                    f.write("\n".join([*old[-KEEP // 2:], line]) + "\n")
                os.replace(p + ".part", p)
            else:
                with open(p, "a", encoding="utf-8") as f:
                    f.write("\n" + line + "\n")                # por si la última se quedó a medias
        return True
    except Exception:                                          # noqa: BLE001
        return False


def read(p: str | None = None, raw: bool = False) -> list:
    try:
        with open(p or path(), encoding="utf-8", errors="replace") as f:
            lines = [x.strip() for x in f if x.strip()]
    except OSError:
        return []
    if raw:
        return lines
    out = []
    for x in lines:
        try:
            out.append(json.loads(x))
        except ValueError:                                     # una línea a medias, de un apagón
            continue
    return [r for r in out if isinstance(r, dict) and "total" in r]


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    for x in read():
        print(f"{x['when']}  {x.get('op', '')}  {x['total']:.0f} s (calculando, {x.get('cpu', 0):.0f})  {x.get('why', '')}")
