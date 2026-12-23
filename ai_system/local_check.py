"""¿Puede este PC con la IA en el equipo? (D-260). Sin Qt, sin enviar nada y sin instalar nada.

Solo dos respuestas: **sí** (se puede descargar) o **no** (no se puede, con el motivo en llano y la IA con clave como
alternativa). Si no se puede leer la tarjeta, es «no»: no se supone.

Lo que se mide:
- tarjeta, memoria de vídeo total y libre: DXGI (`IDXGIAdapter1.GetDesc1` → `DedicatedVideoMemory`, 64 bits; libre =
  `IDXGIAdapter3.QueryVideoMemoryInfo` presupuesto − uso). `AdapterRAM` de WMI no vale: es de 32 bits y en el PC de
  David dice 4 GB de una tarjeta de 16. Si `llama-server` ya está, `--list-devices` confirma (manda lo que dice él).
- RAM total (`GlobalMemoryStatusEx`) y disco libre donde irá el modelo.

`MINIMUMS` = los mínimos, en un solo sitio. **Provisionales**: medidos en un solo PC (el de David: RX 6800 de 16 GB,
Ryzen 5 5600X, 32 GB). Los rehace la batería (`tools/bateria_ia.py <módulo> --local`) cuando haya más equipos.
Banco de 30 encargos de Graphics (23/12/2026, qwen3.5-9b en ese PC, `tools/banco_ia.py local`): nota 59,7, termina
22/30, 70 min (63–330 s por encargo), hasta ≈ 15,7 GB de memoria. Mirados a ojo, unos 10 sirven tal cual: deja textos
de la plantilla que no son del encargo, solapa textos, tapa con recuadros y falla medidas con nombre. Aún no se ofrece.
Ese banco se pasó sin las fuentes de Windows. Con ellas y con doc.check, medidas y «no lo hago yo» (23/12/2026, tarde):
nota 44,3, termina 17/30, 187 min; 13 se cortaban repitiendo lo mismo (no podía quitar textos de ejemplo: ahora los
oculta). Mirados a ojo, 8 de 30 sirven tal cual. Por D-260: no se ofrece. Batería de Flow (`--local`): 1 de 4.
Después de descargar, `speed_test` mide la velocidad; por debajo de `MINIMUMS["tokens_s"]` se avisa y se ofrece
quitarlo.
"""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field

GB = 1024 ** 3
MINIMUMS = {
    "provisional": True,
    "measured_on": "1 PC: AMD Radeon RX 6800 16 GB (Vulkan), Ryzen 5 5600X, 32 GB",
    "vram_free_gb": 11.0,          # modelo 7,0 GB + proyector 0,9 + 32k de contexto ≈ 2 + margen
    "ram_gb": 16.0,
    "disk_gb": 10.0,               # 8,4 GB de modelo + programa
    "tokens_s": 20.0,              # medido: 54–59 t/s; por debajo de 20 un encargo se hace largo
}
MODEL_GB = 8.4


@dataclass
class Gpu:
    name: str
    total_gb: float
    free_gb: float | None = None
    source: str = ""


@dataclass
class Verdict:
    ok: bool
    title: str                      # «Va a ir bien» / «Tu equipo no llega»
    text: str                       # el motivo en llano
    gpu: Gpu | None = None
    ram_gb: float = 0.0
    disk_gb: float = 0.0
    provisional: bool = True
    details: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- DXGI
class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]


def _guid(s: str) -> _GUID:
    import uuid
    u = uuid.UUID(s)
    g = _GUID()
    g.a, g.b, g.c = u.fields[0], u.fields[1], u.fields[2]
    g.d[:] = list(u.bytes[8:])
    return g


class _DESC1(ctypes.Structure):
    _fields_ = [("Description", ctypes.c_wchar * 128), ("VendorId", ctypes.c_uint), ("DeviceId", ctypes.c_uint),
                ("SubSysId", ctypes.c_uint), ("Revision", ctypes.c_uint), ("DedicatedVideoMemory", ctypes.c_size_t),
                ("DedicatedSystemMemory", ctypes.c_size_t), ("SharedSystemMemory", ctypes.c_size_t),
                ("LuidLow", ctypes.c_uint32), ("LuidHigh", ctypes.c_int32), ("Flags", ctypes.c_uint)]


class _MEMINFO(ctypes.Structure):
    _fields_ = [("Budget", ctypes.c_uint64), ("CurrentUsage", ctypes.c_uint64),
                ("AvailableForReservation", ctypes.c_uint64), ("CurrentReservation", ctypes.c_uint64)]


def _vcall(obj, index: int, restype, *args):
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *[type(a) for a in args])(vtbl[index])
    return fn(obj, *args)


def dxgi_gpus() -> list[Gpu]:
    """Las tarjetas de verdad (sin el adaptador por software), con su memoria dedicada y la libre."""
    out = []
    try:
        dxgi = ctypes.windll.dxgi
    except (AttributeError, OSError):
        return out
    factory = ctypes.c_void_p()
    if dxgi.CreateDXGIFactory1(ctypes.byref(_guid("770aae78-f26f-4dba-a829-253c83d1b387")),
                               ctypes.byref(factory)) != 0:
        return out
    try:
        i = 0
        while True:
            ad = ctypes.c_void_p()
            if _vcall(factory, 12, ctypes.c_long, ctypes.c_uint(i), ctypes.pointer(ad)) != 0:   # EnumAdapters1
                break
            i += 1
            try:
                d = _DESC1()
                if _vcall(ad, 10, ctypes.c_long, ctypes.pointer(d)) != 0:                       # GetDesc1
                    continue
                if d.Flags & 2:                                                              # SOFTWARE
                    continue
                g = Gpu(d.Description, d.DedicatedVideoMemory / GB, None, "DXGI")
                a3 = ctypes.c_void_p()
                if _vcall(ad, 0, ctypes.c_long, ctypes.pointer(_guid("645967a4-1392-4310-a798-8053ce3e93fd")),
                          ctypes.pointer(a3)) == 0:                                            # QueryInterface
                    try:
                        m = _MEMINFO()
                        if _vcall(a3, 14, ctypes.c_long, ctypes.c_uint(0), ctypes.c_int(0), ctypes.pointer(m)) == 0:
                            g.free_gb = max(0.0, (m.Budget - m.CurrentUsage) / GB)
                    finally:
                        _vcall(a3, 2, ctypes.c_ulong)                                        # Release
                if g.total_gb > 0.5:                     # integradas con poca memoria propia no cuentan
                    out.append(g)
            finally:
                _vcall(ad, 2, ctypes.c_ulong)
    finally:
        _vcall(factory, 2, ctypes.c_ulong)
    return out


def llama_devices(exe: str, timeout: float = 30) -> list[Gpu]:
    """Lo que ve `llama-server --list-devices` («Vulkan0: AMD Radeon RX 6800 (16368 MiB, 15543 MiB free)»)."""
    if not exe or not os.path.isfile(exe):
        return []
    try:
        r = subprocess.run([exe, "--list-devices"], capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return []
    out = []
    for m in re.finditer(r"^\s*\w+\d+:\s*(.+?)\s*\((\d+)\s*MiB,\s*(\d+)\s*MiB free\)", r.stdout + r.stderr, re.M):
        out.append(Gpu(m.group(1), int(m.group(2)) / 1024, int(m.group(3)) / 1024, "llama-server"))
    return out


def ram_gb() -> float:
    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                    ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64)]
    try:
        m = MS()
        m.dwLength = ctypes.sizeof(m)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return m.ullTotalPhys / GB
    except (AttributeError, OSError):
        pass
    return 0.0


def disk_gb(path: str) -> float:
    p = path
    while p and not os.path.exists(p):
        p = os.path.dirname(p)
    try:
        return shutil.disk_usage(p or ".").free / GB
    except OSError:
        return 0.0


def _gb(x: float) -> str:
    return f"{x:.1f}".replace(".", ",") + " GB"


# --------------------------------------------------------------------------- el veredicto
def check(target_dir: str, exe: str = "", gpus=None, ram=None, disk=None, mins: dict | None = None) -> Verdict:
    """Sí o no, con el motivo en llano. `gpus`, `ram`, `disk` = valores dados (pruebas); si no, se miden."""
    mins = dict(MINIMUMS, **(mins or {}))
    found = list(gpus) if gpus is not None else dxgi_gpus()
    confirm = llama_devices(exe) if gpus is None else []
    if confirm:                                          # lo que ve llama.cpp manda: es lo que va a usar
        found = confirm
    ram_v = ram if ram is not None else ram_gb()
    disk_v = disk if disk is not None else disk_gb(target_dir)
    best = max(found, key=lambda g: (g.free_gb if g.free_gb is not None else -1, g.total_gb), default=None)
    alt = " Puedes usar la IA con clave de un proveedor (Ajustes › IA y modelos)."
    no = lambda why, **kw: Verdict(False, "Tu equipo no llega", why + alt, best, ram_v, disk_v,
                                   mins["provisional"], kw)
    if best is None:
        return no("No he podido leer tu tarjeta gráfica, así que no puedo asegurar que la IA vaya a funcionar.")
    if best.free_gb is None:
        return no(f"No he podido leer cuánta memoria libre tiene tu tarjeta ({best.name}).")
    if best.free_gb < mins["vram_free_gb"]:
        return no(f"Tu tarjeta ({best.name}) tiene {_gb(best.free_gb)} libres de memoria de vídeo y la IA necesita "
                  f"unos {_gb(mins['vram_free_gb'])}.", need=mins["vram_free_gb"])
    if ram_v < mins["ram_gb"]:
        return no(f"Tu equipo tiene {_gb(ram_v)} de memoria y la IA necesita al menos {_gb(mins['ram_gb'])}.")
    if disk_v < mins["disk_gb"]:
        return no(f"Hay {_gb(disk_v)} libres en el disco y la IA ocupa unos {_gb(MODEL_GB)}; hacen falta "
                  f"{_gb(mins['disk_gb'])}.")
    return Verdict(True, "Va a ir bien",
                   f"Tu tarjeta ({best.name}, {_gb(best.free_gb)} libres), {_gb(ram_v)} de memoria y "
                   f"{_gb(disk_v)} libres en el disco. La descarga ocupa unos {_gb(MODEL_GB)}."
                   + (" (Mínimos provisionales: medidos en un solo equipo.)" if mins["provisional"] else ""),
                   best, ram_v, disk_v, mins["provisional"])


def speed_test(provider, mins: dict | None = None) -> tuple[bool, float, str]:
    """Después de descargar: una respuesta corta y su velocidad. (ok, tokens/s, texto en llano)."""
    import time
    from ai_system import providers as PV
    mins = dict(MINIMUMS, **(mins or {}))
    req = PV.Request(model=provider.default_model, system="Responde en español.",
                     messages=[PV.Msg(PV.USER, [PV.Text("Describe en cinco frases cómo se diseña un cartel.")])],
                     max_output=200)
    provider.send(PV.Request(model=req.model, system="", messages=[PV.Msg(PV.USER, [PV.Text("Hola")])],
                             max_output=4))          # arranque y carga, fuera de la medida
    t0 = time.time()
    t = provider.send(req)
    dt = max(1e-3, time.time() - t0)
    tps = t.usage.output / dt
    if tps < mins["tokens_s"]:
        return False, tps, (f"La IA de tu equipo escribe a {tps:.0f} palabras-token por segundo y hace falta al "
                            f"menos {mins['tokens_s']:.0f} para que un encargo no se haga largo. Puedes quitarla y "
                            "usar la IA con clave.")
    return True, tps, f"Va bien: {tps:.0f} tokens por segundo."
