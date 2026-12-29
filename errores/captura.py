"""Captura: ganchos, cierre en seco y contexto (§2 de docs/registro_errores.md). Sin Qt.

`install()` engancha `sys.excepthook` y `threading.excepthook` (encadenados con los de antes), abre faulthandler
sobre un archivo propio de esta ejecución y deja un `sesion.<pid>.json` que se borra al cerrar bien. Al arrancar,
una sesión anterior que no se cerró bien y dejó un volcado se convierte en un informe `nativo`.
Nunca lanza, nunca cierra nada (sin `os._exit`) y frena repeticiones."""
from __future__ import annotations

import atexit
import collections
import faulthandler
import json
import locale
import os
import platform
import sys
import threading
import time

from . import cola as Q
from . import huella as H
from . import limpiar as L

SCHEMA = 1
RASTRO = 20
NOTIFY_PER_MIN = 3
NOTICE_LEVELS = ("error", "fatal", "nativo")
LIBS = (("numpy", "numpy"), ("opencv", "opencv-python-headless"), ("rawpy", "rawpy"),
        ("onnxruntime", "onnxruntime"), ("pillow", "Pillow"), ("pyside6", "PySide6"))
TRACE_KINDS = ("entorno", "workspace", "accion", "qt")


class _State:
    def __init__(self):
        self.installed = False
        self.prev_hook = None
        self.prev_thread_hook = None
        self.fault_file = None
        self.session_file = None
        self.start = time.time()
        self.trace = collections.deque(maxlen=RASTRO)
        self.ctx = {"entorno": None, "workspace": None, "accion": None, "sesion_fotos": None}
        self.static = None
        self.seen = {}               # huella → veces en esta sesión
        self.noticed = set()         # huellas que ya avisaron en pantalla
        self.notices = collections.deque(maxlen=NOTIFY_PER_MIN)
        self.listeners = []
        self.lock = threading.RLock()
        self.native = None           # informe de un cierre en seco de la ejecución anterior


S = _State()


# ---------------------------------------------------------------- contexto y rastro
def _static() -> dict:
    if S.static is not None:
        return S.static
    d = {}
    try:
        from version import __version__ as v
    except Exception:
        v = "0"
    d["version"] = v
    d["version_principal"] = ".".join(v.split(".")[:2])
    try:
        import updater
        d["canal"] = updater.mode()
    except Exception:
        d["canal"] = "?"
    try:
        rel = platform.release()
        build = platform.version().split(".")[-1]
        if platform.system() == "Windows" and build.isdigit() and int(build) >= 22000:
            rel = "11"
        d["so"] = "%s %s %s %s" % (platform.system(), rel, build, platform.machine() or "")
    except Exception:
        d["so"] = "?"
    d["python"] = platform.python_version()
    libs = {}
    try:
        from importlib import metadata
        for key, dist in LIBS:
            try:
                libs[key] = metadata.version(dist)
            except Exception:
                pass
    except Exception:
        pass
    d["qt"] = libs.pop("pyside6", None)
    d["libs"] = libs
    try:
        lang = (locale.getlocale()[0] or "")
        d["idioma"] = lang.split("_")[0][:2].lower() or None
    except Exception:
        d["idioma"] = None
    S.static = d
    return d


def _memory() -> dict:
    out = {}
    if os.name != "nt":
        import sistema
        total = sistema.memory().get("total")
        return {"ram_gb": int(round(total / 2 ** 30))} if total else out
    try:
        import ctypes
        from ctypes import wintypes

        class MS(ctypes.Structure):
            _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MS()
        m.dwLength = ctypes.sizeof(MS)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            out["ram_gb"] = int(round(m.ullTotalPhys / 2 ** 30))

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + \
                       [(n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize",
                                                        "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                                                        "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                                                        "PagefileUsage", "PeakPagefileUsage")]
        p = PMC()
        p.cb = ctypes.sizeof(PMC)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        f = k32.K32GetProcessMemoryInfo
        f.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
        if f(k32.GetCurrentProcess(), ctypes.byref(p), p.cb):
            out["proceso_mb"] = int(round(p.WorkingSetSize / 2 ** 20, -1))
    except Exception:
        pass
    return out


def photo_band(n) -> str | None:
    """Tramo del número de fotos de la sesión (nunca el número exacto)."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return None
    for lo, hi in ((0, 0), (1, 99), (100, 499), (500, 2000)):
        if lo <= n <= hi:
            return "%d-%d" % (lo, hi) if hi else "0"
    return "2000+"


def set_context(**kw) -> None:
    """entorno, workspace, accion (ids de PhootFlow), sesion_fotos (número → tramo)."""
    try:
        for k, v in kw.items():
            if k == "sesion_fotos":
                S.ctx[k] = photo_band(v)
            elif k in S.ctx:
                S.ctx[k] = None if v is None else str(v)[:80]
                if k in ("entorno", "workspace", "accion") and v is not None:
                    trace(k, v)
    except Exception as e:
        Q.log("set_context: %s" % type(e).__name__)


def trace(kind: str, value) -> None:
    """Rastro: solo ids de PhootFlow y mensajes de Qt (que se limpian)."""
    try:
        if kind not in TRACE_KINDS:
            return
        v = L.clean_text(value, 200) if kind == "qt" else str(value)[:80]
        if kind != "qt" and not all(c.isalnum() or c in "._:-" for c in v):
            return
        S.trace.append((time.time(), kind, v))
    except Exception:
        pass


def context() -> dict:
    d = dict(_static())
    d["memoria"] = _memory()
    d.update(S.ctx)
    d["uptime_s"] = int(time.time() - S.start)
    return d


def _trace_list() -> list[dict]:
    now = time.time()
    return [{"t": round(t - now, 1), "k": k, "v": v} for t, k, v in list(S.trace)]


# ---------------------------------------------------------------- informes
def build(desc: dict, nivel: str, hilo: str | None = None, accion: str | None = None) -> dict:
    ctx = context()
    if accion:
        ctx["accion"] = str(accion)[:80]
    tipo = desc.get("tipo", "Exception")
    hu = None if nivel == "manual" else H.fingerprint(tipo, desc.get("pila"),
                                                       desc.get("mensaje") if not desc.get("pila") else None)
    rep = {"schema": SCHEMA, "equipo": Q.report_id(), "nivel": nivel, "ocurrido": Q.now_iso(), "veces": 1,
           "huella": hu, "huella_v": H.with_version(hu, ctx["version_principal"]) if hu else None,
           "tipo": tipo, "mensaje": desc.get("mensaje", ""), "pila": desc.get("pila", []),
           "causas": desc.get("causas", []), "hilo": _thread_name(hilo), "contexto": ctx,
           "rastro": _trace_list(), "comentario": None, "contactar": False}
    for k in ("grupo", "hilos"):
        if desc.get(k):
            rep[k] = desc[k]
    return _fit(rep)


def _thread_name(h) -> str | None:
    if not h:
        return None
    h = str(h)
    return h if all(c.isalnum() or c in "_-." for c in h) else "<hilo>"


def _fit(rep: dict, limit: int = 64 * 1024) -> dict:
    if len(json.dumps(rep, ensure_ascii=False)) <= limit:
        return rep
    rep["recortado"] = True
    rep["rastro"] = rep["rastro"][-5:]
    rep["causas"] = [{"tipo": c.get("tipo"), "mensaje": c.get("mensaje")} for c in rep["causas"]]
    rep.pop("grupo", None)
    rep.pop("hilos", None)
    p = rep["pila"]
    if len(p) > 20:
        rep["pila"] = p[:5] + [{"omitidos": len(p) - 20}] + p[-15:]
    for fr in rep["pila"]:
        fr.pop("c", None)
    return rep


def capture(exc, nivel: str = "error", hilo: str | None = None, accion: str | None = None,
            notify: bool = True) -> dict | None:
    """Apunta una excepción (ya limpia) y avisa si toca. Nunca lanza."""
    if not Q.enabled():
        return None
    try:
        with S.lock:
            rep = build(H.describe(exc), nivel, hilo, accion)
            n = S.seen.get(rep["huella"], 0)
            S.seen[rep["huella"]] = n + 1
            rep = Q.save(rep)
        if notify and nivel in NOTICE_LEVELS:
            _notify(rep)
        return rep
    except BaseException as e:            # el capturador nunca rompe nada
        Q.log("capture: %s %s" % (type(e).__name__, e))
        return None


def save_desc(desc: dict, nivel: str, notify: bool = True) -> dict | None:
    """Un informe ya descrito (fatal de Qt, cierre nativo)."""
    if not Q.enabled():
        return None
    try:
        rep = Q.save(build(desc, nivel))
        if notify and nivel in NOTICE_LEVELS:
            _notify(rep)
        return rep
    except BaseException as e:
        Q.log("save_desc: %s" % type(e).__name__)
        return None


def manual(comentario: str | None = None) -> dict | None:
    """«Informar de un problema»: contexto + rastro + comentario, sin pila."""
    if not Q.enabled():
        return None
    try:
        rep = build({"tipo": "manual", "mensaje": "", "pila": []}, "manual")
        if comentario:
            rep["comentario"] = L.clean_comment(comentario)
        return Q.save(rep)
    except BaseException as e:
        Q.log("manual: %s" % type(e).__name__)
        return None


def qt_message(kind: str, msg: str) -> dict | None:
    """Mensajes de Qt: «fatal» → informe guardado antes de que Qt aborte; «critical» → rastro."""
    if kind == "critical":
        trace("qt", msg)
        return None
    if kind == "fatal":
        return save_desc({"tipo": "QtFatal", "mensaje": L.clean_text(msg), "pila": []}, "fatal", notify=False)
    return None


def add_listener(fn) -> None:
    """`fn(informe)` cuando un fallo merece aviso en pantalla (puede llegar desde cualquier hilo)."""
    if fn not in S.listeners:
        S.listeners.append(fn)


def remove_listener(fn) -> None:
    if fn in S.listeners:
        S.listeners.remove(fn)


def _notify(rep: dict) -> None:
    with S.lock:
        h = rep.get("huella")
        if h in S.noticed:
            return
        now = time.time()
        if len(S.notices) >= NOTIFY_PER_MIN and now - S.notices[0] < 60:
            return
        S.noticed.add(h)
        S.notices.append(now)
    for fn in list(S.listeners):
        try:
            fn(rep)
        except BaseException as e:
            Q.log("listener: %s" % type(e).__name__)


# ---------------------------------------------------------------- ganchos
def _excepthook(t, v, tb):
    try:
        if v is not None and v.__traceback__ is None:
            v = v.with_traceback(tb)
        if not issubclass(t, KeyboardInterrupt):
            capture(v, "error", threading.current_thread().name)
    except BaseException:
        pass
    prev = S.prev_hook or sys.__excepthook__
    try:
        prev(t, v, tb)
    except BaseException:
        pass


def _thread_hook(args):
    try:
        if args.exc_type is not SystemExit and args.exc_value is not None:
            capture(args.exc_value, "error", getattr(args.thread, "name", None))
    except BaseException:
        pass
    prev = S.prev_thread_hook or threading.__excepthook__
    try:
        prev(args)
    except BaseException:
        pass


def _pid_alive(pid: int) -> bool:
    if pid == os.getpid():
        return True
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            code = ctypes.c_ulong()
            ok = k.GetExitCodeProcess(h, ctypes.byref(code))
            k.CloseHandle(h)
            return bool(ok) and code.value == 259            # STILL_ACTIVE
        except Exception:
            return False
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def check_previous() -> dict | None:
    """Sesiones anteriores que no se cerraron bien: con volcado → informe `nativo` (sin volcado, nada)."""
    found = None
    d = Q.base_dir()
    try:
        names = [n for n in os.listdir(d) if n.startswith("sesion.") and n.endswith(".json")]
    except OSError:
        return None
    for n in names:
        path = os.path.join(d, n)
        s = Q._read_json(path, {}) or {}
        pid = s.get("pid")
        if pid and _pid_alive(pid):
            continue                     # otra ventana de PhootFlow abierta
        log = os.path.join(d, s.get("log") or "nativo.log")
        text = ""
        try:
            with open(log, encoding="utf-8", errors="replace") as f:
                text = f.read(256 * 1024)
        except OSError:
            pass
        desc = H.parse_native(text)
        if desc:
            rep = save_desc(desc, "nativo", notify=False)
            if rep:
                rep["contexto"]["version"] = s.get("version", rep["contexto"]["version"])
                found = Q.update(rep["id"], contexto=rep["contexto"]) or rep
        for p in (path, log):
            try:
                os.remove(p)
            except OSError:
                pass
    return found


def _open_fault_log() -> None:
    d = Q.base_dir()
    os.makedirs(d, exist_ok=True)
    name = "nativo.%d.log" % os.getpid()
    S.fault_file = open(os.path.join(d, name), "w", encoding="utf-8")
    faulthandler.enable(S.fault_file, all_threads=True)
    S.session_file = os.path.join(d, "sesion.%d.json" % os.getpid())
    Q._write(S.session_file, json.dumps({"pid": os.getpid(), "inicio": Q.now_iso(),
                                         "version": _static()["version"], "log": name}))


def install(fault: bool = True) -> bool:
    """Engancha todo una vez. Devuelve False si está apagado (`PHOOTFLOW_ERRORES=off`) o ya estaba."""
    if S.installed or not Q.enabled():
        return False
    try:
        S.start = time.time()
        _static()
        S.native = check_previous()
        S.prev_hook = sys.excepthook
        sys.excepthook = _excepthook
        S.prev_thread_hook = threading.excepthook
        threading.excepthook = _thread_hook
        if fault:
            try:
                _open_fault_log()
            except Exception as e:
                Q.log("faulthandler: %s %s" % (type(e).__name__, e))
        atexit.register(closed_well)
        S.installed = True
        return True
    except BaseException as e:
        Q.log("install: %s %s" % (type(e).__name__, e))
        return False


def closed_well() -> None:
    """Cierre limpio: se borran la marca de sesión y su volcado (vacío). Se puede llamar varias veces."""
    try:
        if S.fault_file is not None:
            try:
                faulthandler.disable()
            except Exception:
                pass
            path = S.fault_file.name
            S.fault_file.close()
            S.fault_file = None
            try:
                if os.path.getsize(path) == 0:
                    os.remove(path)
            except OSError:
                pass
        if S.session_file:
            try:
                os.remove(S.session_file)
            except OSError:
                pass
            S.session_file = None
    except BaseException:
        pass


def uninstall() -> None:
    """Devuelve los ganchos de antes (pruebas y selftest)."""
    try:
        if sys.excepthook is _excepthook:
            sys.excepthook = S.prev_hook or sys.__excepthook__
        if threading.excepthook is _thread_hook:
            threading.excepthook = S.prev_thread_hook or threading.__excepthook__
        closed_well()
        try:
            atexit.unregister(closed_well)
        except Exception:
            pass
    finally:
        S.installed = False
        S.listeners.clear()
        S.seen.clear()
        S.noticed.clear()
        S.notices.clear()
        S.trace.clear()
