"""El motor de sólidos en su proceso: lanzarlo, hablarle, ponerle límites y matarlo (sin Qt).

Una línea JSON por mensaje; lo grande va en archivos de la carpeta del trabajo (§6.5). Reglas:
- El trabajador recibe una **copia** de la receta y solo escribe en su carpeta de trabajo: nunca ve el documento.
- Un trabajo a la vez. Pasado su tiempo, cancelado o caído, se mata el proceso entero y el siguiente trabajo arranca
  otro; quien llamó recibe un `EngineError` con `code`, nunca una espera sin fin.
- En Windows va en un «job» del sistema: muere con PhootFlow (aunque PhootFlow se cierre de golpe) y no pasa de `mb`.
  Fuera de Windows no hay job: si PhootFlow se cierra de golpe, acaba lo que esté calculando y sale; y no hay techo de memoria.
"""
from __future__ import annotations

import atexit
import collections
import contextlib
import itertools
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import weakref

import temporales

from . import clock as CK

ENV = "PHOOTFLOW_OCCT"
START_SECONDS = 30.0
SECONDS, MB = 60.0, 4000
PER_FACE = 0.1                  # s de más por cada cara importada: una chapa con 2.500 agujeros tarda medio minuto en rehacerse
STOP_SECONDS = 30.0             # lo que se espera a que deje un cálculo antes de parar el proceso (OCCT no se puede interrumpir a mitad de una operación)
CODES = {
    "missing": "El motor de sólidos no está instalado.",
    "start": "El motor de sólidos no ha podido arrancar.",
    "crashed": "El motor de sólidos se ha cerrado a mitad del trabajo. Tu documento está intacto: vuelve a intentarlo.",
    "timeout": "El motor de sólidos ha tardado demasiado y se ha parado. Tu documento está intacto.",
    "cancelled": "Cancelado.",
    "failed": "El motor de sólidos no ha podido hacerlo.",
}


class EngineError(RuntimeError):
    def __init__(self, code: str, detail: str = "", said: str = ""):
        """`said`: el motivo, ya en palabras claras; entonces es lo único que se dice."""
        super().__init__(said or CODES.get(code, code) + (f" ({detail})" if detail else ""))
        self.code, self.detail = code, detail


def find() -> str | None:
    """Carpeta de paquetes con OCCT, o None."""
    for d in (os.environ.get(ENV), home()):
        if d and os.path.isdir(os.path.join(d, "OCP")) and python_of(d):
            return d
    return None


def home() -> str:
    """Donde lo pone `forms.installer`."""
    from storage import home
    return home.data("motores", "occt", fallback="")


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def own_python(packages: str) -> str:
    return os.path.join(packages, "python", *(("python.exe",) if os.name == "nt" else ("bin", "python3")))


def python_of(packages: str) -> str | None:
    """Con qué Python se lanza: el suyo si lo trae; si no, el de PhootFlow si es de la misma versión. En el .exe no hay otro:
    ahí `sys.executable` es PhootFlow.exe y abriría otra ventana."""
    own = own_python(packages)
    if os.path.isfile(own):
        return own
    if frozen():
        return None
    try:
        made = [n for n in os.listdir(os.path.join(packages, "OCP")) if n.startswith("OCP.cp") and n.endswith((".pyd", ".so"))]
    except OSError:
        made = []
    v = f"{sys.version_info[0]}{sys.version_info[1]}-"            # OCP.cp313-win_amd64.pyd · OCP.cpython-313-darwin.so
    return sys.executable if not made or any(n.startswith((f"OCP.cp{v}", f"OCP.cpython-{v}")) for n in made) else None


def script() -> str:
    """El programa del proceso. El otro Python lo lee del disco: en el .exe, `build.yml` deja `forms` y `sketch2d` en `motor_forms`."""
    here = os.path.dirname(os.path.abspath(__file__))
    if frozen():
        here = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "motor_forms", "forms")
    return os.path.join(here, "occt_worker.py")


@contextlib.contextmanager
def clean_dlls():
    """El .exe (PyInstaller) pone su carpeta de DLL delante y los procesos que lanza la heredan: el motor cargaría las de
    PhootFlow en lugar de las suyas. Se quita solo mientras se lanza."""
    if not (frozen() and os.name == "nt" and getattr(sys, "_MEIPASS", None)):
        yield
        return
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.SetDllDirectoryW.argtypes = [ctypes.c_wchar_p]
    k.SetDllDirectoryW(None)
    try:
        yield
    finally:
        k.SetDllDirectoryW(sys._MEIPASS)


# ---------------------------------------------------------------------------------------------- «job» de Windows
def job_object(pid_handle: int, mb: int):
    """Mete el proceso en un job que lo mata al cerrarse y le pone techo de memoria. None si no se puede."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes as W

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", W.DWORD), ("mi", ctypes.c_size_t),
                    ("ma", ctypes.c_size_t), ("n", W.DWORD), ("aff", ctypes.c_size_t), ("pri", W.DWORD),
                    ("sch", W.DWORD)]

    class Ext(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("proc_mem", ctypes.c_size_t),
                    ("job_mem", ctypes.c_size_t), ("p1", ctypes.c_size_t), ("p2", ctypes.c_size_t)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = W.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, W.LPCWSTR]
    k.SetInformationJobObject.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD]
    k.AssignProcessToJobObject.argtypes = [W.HANDLE, W.HANDLE]
    k.TerminateJobObject.argtypes = [W.HANDLE, W.UINT]
    k.CloseHandle.argtypes = [W.HANDLE]
    h = k.CreateJobObjectW(None, None)
    if not h:
        return None
    info = Ext()
    info.basic.flags = 0x2000 | 0x200                  # KILL_ON_JOB_CLOSE | JOB_MEMORY
    info.job_mem = int(mb) * 1024 * 1024
    if (not k.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info))
            or not k.AssignProcessToJobObject(h, pid_handle)):
        k.CloseHandle(h)
        return None
    return k, h


_clean_dlls, _job_object = clean_dlls, job_object            # como los llaman aún `cad_read` y `visor`


# ---------------------------------------------------------------------------------------------- motor
class Engine:
    def __init__(self, packages: str | None = None, seconds: float = SECONDS, mb: int = MB, test: bool = False):
        self.packages, self.seconds, self.mb, self.test = packages or find(), seconds, mb, test
        self.info: dict = {}
        self.start_ms = 0
        self.starts = 0
        self.broken = ""                               # por qué no arrancó la última vez
        self.log: collections.deque[str] = collections.deque(maxlen=200)
        self._p: subprocess.Popen | None = None
        self._job = None
        self._out: queue.Queue = queue.Queue()
        self._ids = itertools.count(1)
        self._lock = threading.RLock()
        self._work = ""

    # --- vida del proceso
    @property
    def python(self) -> str | None:
        return python_of(self.packages) if self.packages else None

    @property
    def running(self) -> bool:
        return self._p is not None and self._p.poll() is None

    @property
    def pid(self) -> int | None:
        return self._p.pid if self.running else None

    @property
    def work_dir(self) -> str:
        if not self._work or not os.path.isdir(self._work):
            self._work = temporales.carpeta("pf_forms_")
            me = weakref.ref(self)                     # si nadie lo cierra: el proceso la tiene abierta y no dejaría borrarla al salir
            atexit.register(lambda: (e := me()) is not None and e.close())
        return self._work

    def start(self) -> dict:
        """Lo arranca si no está en marcha; devuelve lo que dice de sí mismo."""
        with self._lock:
            if self.running:
                return self.info
            python = self.python
            if not python:
                raise EngineError("missing")
            self.kill()
            t = time.perf_counter()
            args = [python, "-I", "-u", "-X", "utf8", script(), "--packages", self.packages]
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "_PYI", "_MEI"))}
            try:
                with clean_dlls():
                    p = subprocess.Popen(args + (["--test"] if self.test else []), stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.work_dir, env=env,
                                         encoding="utf-8", errors="replace",
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError as e:
                self.broken = str(e) or "no se puede lanzar"
                raise EngineError("start", str(e)) from None
            self._p, self._out = p, queue.Queue()
            self._job = job_object(int(p._handle), self.mb) if os.name == "nt" else None
            threading.Thread(target=self._read, args=(p, self._out), daemon=True, name="forms-out").start()
            threading.Thread(target=self._read_log, args=(p,), daemon=True, name="forms-log").start()
            try:
                msg = self._out.get(timeout=START_SECONDS)
            except queue.Empty:
                msg = None
            if not msg or msg.get("event") != "ready":
                detail = (msg or {}).get("message") or "".join(list(self.log)[-1:]).strip()
                self.kill()
                self.broken = detail or "no contesta"
                raise EngineError("start", detail)
            self.start_ms = round((time.perf_counter() - t) * 1000)
            self.starts += 1
            self.broken = ""
            self.info = msg
            return msg

    @staticmethod
    def _read(p, out) -> None:
        with p.stdout:
            for line in p.stdout:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if isinstance(msg, dict):
                    out.put(msg)
        out.put(None)                                  # se ha cerrado

    def _read_log(self, p) -> None:
        with p.stderr:
            for line in p.stderr:
                self.log.append(line)

    def kill(self) -> None:
        """Para el proceso y todos sus hijos ya. No falla nunca."""
        p, job, self._p, self._job = self._p, self._job, None, None
        if job:
            k, h = job
            k.TerminateJobObject(h, 1)
            k.CloseHandle(h)
        if p:
            try:
                p.kill()
            except OSError:
                pass
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                pass
            try:
                p.stdin.close()
            except OSError:
                pass

    def close(self) -> None:
        self.kill()
        if self._work:
            shutil.rmtree(self._work, ignore_errors=True)
            self._work = ""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    # --- trabajos
    def call(self, op: str, data: dict | None = None, seconds: float | None = None, progress=None,
             cancel: threading.Event | None = None, soft: threading.Event | None = None) -> dict:
        """Hace `op` y devuelve su resultado. `progress(valor, texto)`; `cancel` = un `Event` (el de `ai_core.jobs.Job`): para el proceso en el
        acto. `soft` = otro: le pide que lo deje, y el proceso sigue vivo con lo que ya sabe; si tarda en contestar, se para."""
        log, t0 = {"op": op}, time.perf_counter()
        try:
            return self._call(op, data, seconds, progress, cancel, soft, log, t0)
        except EngineError as e:
            log["end"] = e.code
            raise
        finally:
            CK.note({**log, "total": time.perf_counter() - t0})      # solo lo que tarda de más, y solo en este equipo

    def _call(self, op, data, seconds, progress, cancel, soft, log: dict, t0: float) -> dict:
        with self._lock:
            t = time.perf_counter()
            log["queue"] = t - t0
            fresh = not self.running
            self.start()
            if fresh:
                log.update(start=time.perf_counter() - t, start_cpu=self.info.get("cpu_ms", 0) / 1000)
            t = time.perf_counter()
            n = next(self._ids)
            job = os.path.join(self.work_dir, f"{n}")
            os.makedirs(job, exist_ok=True)
            with open(os.path.join(job, "in.json"), "w", encoding="utf-8") as f:
                json.dump(data or {}, f, ensure_ascii=False)
            log.update(files=time.perf_counter() - t, steps=len((data or {}).get("steps") or ()))
            faces = sum(len(s.get("faces") or ()) for s in (data or {}).get("steps") or () if s.get("path"))
            asked, end = False, time.monotonic() + (seconds or max(self.seconds, PER_FACE * faces))
            try:
                self._p.stdin.write(json.dumps({"id": n, "op": op, "dir": job}) + "\n")
                self._p.stdin.flush()
            except (OSError, ValueError):
                self.kill()
                raise EngineError("crashed") from None
            while True:
                if cancel is not None and cancel.is_set():
                    self.kill()
                    raise EngineError("cancelled")
                if soft is not None and soft.is_set() and not asked:
                    asked, end = True, min(end, time.monotonic() + STOP_SECONDS)
                    open(os.path.join(job, "stop"), "w").close()
                left = end - time.monotonic()
                if left <= 0:
                    self.kill()
                    raise EngineError("cancelled" if asked else "timeout")
                try:
                    msg = self._out.get(timeout=min(left, 0.05 if cancel is not None or soft is not None and not asked else left))
                except queue.Empty:
                    continue
                if msg is None:
                    code = self._p.poll() if self._p else None
                    self.kill()
                    raise EngineError("crashed", "" if code is None else f"código {code}")
                if msg.get("id") != n:
                    continue
                if msg.get("event") == "progress":
                    if progress:
                        progress(float(msg.get("value") or 0), str(msg.get("text") or ""))
                elif msg.get("event") == "stopped":
                    raise EngineError("cancelled")
                elif msg.get("event") == "failed":
                    log.update(msg.get("clock") or {})
                    raise EngineError("failed", str(msg.get("message") or ""), str(msg.get("said") or ""))
                elif msg.get("event") == "done":
                    log.update(msg.get("clock") or {})
                    t = time.perf_counter()
                    with open(os.path.join(job, "out.json"), encoding="utf-8") as f:
                        out = json.load(f)
                    log["files"] += log.pop("worker_files", 0.0) + time.perf_counter() - t
                    out["dir"] = job
                    self._trim(n)
                    return out

    def _trim(self, n: int, keep: int = 3) -> None:
        """Solo quedan las carpetas de los últimos trabajos."""
        for d in os.listdir(self.work_dir):
            if d.isdigit() and int(d) <= n - keep:
                shutil.rmtree(os.path.join(self.work_dir, d), ignore_errors=True)
