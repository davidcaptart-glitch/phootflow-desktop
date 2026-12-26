"""La gráfica de este PC, en un solo sitio (D-453; sin Qt ni nada que instalar).

Quien tiene una cuenta pesada llama a `run("nombre", con_gráfica, con_procesador, píxeles)`: va a la gráfica solo si este PC tiene una
útil, si para esa cuenta sale más rápida (medido una vez y guardado, con la ida y la vuelta) y si da lo mismo. Si falla o no le cabe, se
hace con el procesador y la foto sale igual.

Dos caminos, los dos con lo que ya hay: `cv2.UMat` (OpenCL de OpenCV) y cuentas propias (`Program`) sobre el OpenCL.dll que instala el
controlador de cualquier marca. Una cuenta a la vez en la gráfica (`_LOCK`): con varias fotos en marcha, las demás esperan su turno.

Cada cuenta se declara con `register(nombre, prueba)`: `prueba()` → (con_gráfica, con_procesador) sobre una imagen inventada.
Lo medido y el interruptor, en %LOCALAPPDATA%\\PhootFlow\\grafica.json: es de este equipo y no viaja con los ajustes.
"""
from __future__ import annotations

import ctypes as C
import json
import os
import threading
import time

import cv2
import numpy as np

VERSION = 1                 # al cambiar una cuenta de la gráfica: se vuelve a medir
MIN_PIXELS = 1_000_000      # por debajo no compensa mandarlo
GAIN = 0.8                  # la gráfica tiene que tardar menos de esto respecto al procesador
MAX_DIFF = 1 / 255          # y dar lo mismo: como mucho un nivel de 8 bits…
STRAY = 1e-4                # …salvo, si acaso, uno de cada 10 000 valores: los que caen justo en el escalón de una tabla
FAILS = 3                   # fallos seguidos antes de dejarla hasta que se abra PhootFlow otra vez

_LOCK = threading.RLock()
_MEASURING = threading.Lock()
_STATE: dict = {"cfg": None, "device": None, "looked": False, "fails": {}, "why": ""}      # fails: seguidos, por cuenta
_TESTS: dict = {}


class Failed(RuntimeError):
    """La gráfica no ha podido con esa cuenta."""


# ------------------------------------------------------------------ qué hay y qué se ha decidido
def _path() -> str:
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "PhootFlow", "grafica.json")


def _cfg() -> dict:
    if _STATE["cfg"] is None:
        try:
            with open(_path(), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        _STATE["cfg"] = d if isinstance(d, dict) else {}
    return _STATE["cfg"]


def _save() -> None:
    p = _path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".part", "w", encoding="utf-8") as f:
            json.dump(_cfg(), f, ensure_ascii=False, indent=1)
        os.replace(p + ".part", p)
    except OSError:
        pass                                    # se volverá a medir otro día


def device() -> dict | None:
    """{"name", "driver", "memory" (MB)} de la gráfica que se usa, o None si no hay ninguna que sirva."""
    if not _STATE["looked"]:
        with _LOCK:
            if not _STATE["looked"]:
                try:
                    if cv2.ocl.haveOpenCL():
                        d = cv2.ocl.Device_getDefault()
                        if d.available() and d.type() & cv2.ocl.Device_TYPE_GPU:
                            _STATE["device"] = {"name": (_board() or d.name()).strip(), "driver": d.driverVersion(), "memory": int(d.globalMemSize() >> 20)}
                except Exception:  # noqa: BLE001 — un controlador roto es como no tener gráfica
                    _STATE["device"] = None
                _STATE["looked"] = True
    return _STATE["device"]


def _board() -> str:
    """El nombre comercial («Radeon RX 6800»): OpenCV da el de fábrica («gfx1030»)."""
    try:
        return _cl().board
    except Exception:  # noqa: BLE001
        return ""


def enabled() -> bool:
    """El interruptor de Ajustes › Rendimiento."""
    return bool(_cfg().get("on", True)) and os.environ.get("PHOOTFLOW_GPU", "1") != "0"


def set_enabled(on: bool) -> None:
    _cfg()["on"] = bool(on)
    _STATE.update(fails={}, why="")
    _save()


def _key() -> str:
    d = device()
    return f"{d['name']}|{d['driver']}|cv{cv2.__version__}|{VERSION}" if d else ""


def measured() -> dict:
    """{cuenta: {"gpu" y "cpu" en ms, "diff" 0..1, "stray" (los que se pasan), "use"}} de este equipo con su controlador de ahora."""
    m = _cfg().get("measured") or {}
    return m.get(_key()) or {} if isinstance(m, dict) else {}


def register(op: str, test) -> None:
    _TESTS[op] = test


def forget() -> None:
    """Volver a medir (Ajustes)."""
    _cfg().pop("measured", None)
    _STATE.update(fails={}, why="")
    _save()


def ready(op: str) -> bool:
    """¿Va esa cuenta a la gráfica en este PC? La primera vez lo mide (unos segundos, una sola vez)."""
    if not enabled() or _STATE["fails"].get(op, 0) >= FAILS or device() is None:
        return False
    r = measured().get(op)
    if r is None:
        with _MEASURING:                        # varias fotos a la vez: mide una y las demás esperan el resultado
            r = measured().get(op) or _measure(op)
    return bool(r.get("use"))


def _measure(op: str) -> dict:
    test = _TESTS.get(op)
    if test is None:
        return {}
    r = {"use": False}
    try:
        on_gpu, on_cpu = test()
        with _LOCK:
            on_gpu()                            # la primera prepara el programa: no cuenta
            tg, a = _time(on_gpu)
        tc, b = _time(on_cpu)
        d = np.abs(np.asarray(a, np.float64) - np.asarray(b, np.float64))
        stray = float((d > MAX_DIFF).mean())
        r = {"gpu": round(tg * 1000, 1), "cpu": round(tc * 1000, 1), "diff": round(float(np.quantile(d, 1 - STRAY)), 6), "stray": stray,
             "use": bool(tg < GAIN * tc and stray <= STRAY)}
    except Exception as e:  # noqa: BLE001 — si no puede ni la prueba, esa cuenta es del procesador
        _failed(op, e)
        return r                                # puede ser cosa de este momento (sin memoria): no se guarda
    m = _cfg().get("measured")
    if not isinstance(m, dict):
        m = _cfg()["measured"] = {}
    m.setdefault(_key(), {})[op] = r
    _save()
    return r


def _time(fn) -> tuple[float, object]:
    best, out = 1e9, None
    for _ in range(2):
        t = time.perf_counter()
        out = fn()
        best = min(best, time.perf_counter() - t)
    return best, out


def run(op: str, on_gpu, on_cpu, pixels: int = MIN_PIXELS):
    """El resultado de la cuenta, venga de donde venga. `on_gpu` no debe modificar sus datos de entrada: si falla, `on_cpu` los usa."""
    if pixels >= MIN_PIXELS and ready(op):
        try:
            with _LOCK:
                out = on_gpu()
            _STATE["fails"].pop(op, None)
            return out
        except (cv2.error, Failed, MemoryError, OSError) as e:
            _failed(op, e)
    return on_cpu()


def _failed(op: str, e: Exception) -> None:
    """Sin memoria, o el controlador se ha reiniciado: esta vez, el procesador; la próxima se empieza con la gráfica de cero."""
    with _LOCK:
        _STATE["fails"][op] = _STATE["fails"].get(op, 0) + 1
        _STATE["why"] = f"{op}: {type(e).__name__}: {e}"[:200]
        _ONE.clear()


def state() -> dict:
    """Para Ajustes: {"device", "on", "off" (cuentas dejadas por fallos hasta volver a abrir), "why"}."""
    return {"device": device(), "on": enabled(), "off": sorted(k for k, n in _STATE["fails"].items() if n >= FAILS), "why": _STATE["why"]}


# ------------------------------------------------------------------ cuentas propias: OpenCL.dll con ctypes
class _CL:
    """Lo justo de OpenCL 1.2: contexto, cola, memoria y programas. Errores → `Failed`."""

    GPU, NAME, BOARD, MEM, MAXBUF = 4, 0x102B, 0x4038, 0x101F, 0x1010

    def __init__(self):
        try:
            self.dll = C.WinDLL("OpenCL.dll") if os.name == "nt" else C.CDLL("libOpenCL.so.1")
        except OSError as e:
            raise Failed(f"sin OpenCL: {e}") from e
        for n in ("clCreateContext", "clCreateCommandQueue", "clCreateBuffer", "clCreateProgramWithSource", "clCreateKernel"):
            getattr(self.dll, n).restype = C.c_void_p
        best = None
        n = C.c_uint()
        self.ok(self.dll.clGetPlatformIDs(0, None, C.byref(n)))
        ps = (C.c_void_p * n.value)()
        self.ok(self.dll.clGetPlatformIDs(n, ps, None))
        for p in ps:
            k = C.c_uint()
            if self.dll.clGetDeviceIDs(C.c_void_p(p), C.c_ulonglong(self.GPU), 0, None, C.byref(k)) or not k.value:
                continue
            ds = (C.c_void_p * k.value)()
            self.ok(self.dll.clGetDeviceIDs(C.c_void_p(p), C.c_ulonglong(self.GPU), k, ds, None))
            for d in ds:
                mem = self._num(d, self.MEM)
                if best is None or mem > best[0]:                     # la dedicada, si hay dos
                    best = (mem, d)
        if best is None:
            raise Failed("sin gráfica")
        self.dev = C.c_void_p(best[1])
        self.board = self._text(best[1], self.BOARD) or self._text(best[1], self.NAME)
        self.maxbuf = self._num(best[1], self.MAXBUF)
        err = C.c_int()
        self.ctx = C.c_void_p(self.dll.clCreateContext(None, 1, C.byref(self.dev), None, None, C.byref(err)))
        self.ok(err.value)
        self.queue = C.c_void_p(self.dll.clCreateCommandQueue(self.ctx, self.dev, C.c_ulonglong(0), C.byref(err)))
        self.ok(err.value)

    @staticmethod
    def ok(code: int) -> None:
        if code:
            raise Failed(f"OpenCL {code}")

    def _num(self, d, what: int) -> int:
        v = C.c_ulonglong()
        self.dll.clGetDeviceInfo(C.c_void_p(d), what, 8, C.byref(v), None)
        return v.value

    def _text(self, d, what: int) -> str:
        b = C.create_string_buffer(256)
        return "" if self.dll.clGetDeviceInfo(C.c_void_p(d), what, 256, b, None) else b.value.decode("utf-8", "replace").strip()


_ONE: dict = {}


def _cl() -> _CL:
    with _LOCK:
        if "cl" not in _ONE:
            try:
                _ONE["cl"] = _CL()
            except Failed as e:
                _ONE["cl"] = e
        if isinstance(_ONE["cl"], Exception):
            raise _ONE["cl"]
        return _ONE["cl"]


class Program:
    """Una cuenta por píxel escrita en OpenCL C, por franjas de filas.

    `src` con un núcleo `f(__global const float *a, __global float *o, …tablas y números…)` que recibe y deja RGB en float32.
    `rows(imagen, args, strip)`: `args` = arrays float32 (van como `__global const float *`), float o int, en el orden del núcleo."""

    def __init__(self, src: str):
        self.src, self.kernel, self.cl = src, None, None

    def _build(self, cl: _CL):
        if self.kernel is None or self.cl is not cl:
            err, s = C.c_int(), C.c_char_p(self.src.encode())
            p = C.c_void_p(cl.dll.clCreateProgramWithSource(cl.ctx, 1, C.byref(s), None, C.byref(err)))
            cl.ok(err.value)
            if cl.dll.clBuildProgram(p, 1, C.byref(cl.dev), b"-cl-std=CL1.2", None, None):
                b = C.create_string_buffer(4096)
                cl.dll.clGetProgramBuildInfo(p, cl.dev, 0x1183, 4096, b, None)
                raise Failed("no compila: " + b.value.decode("utf-8", "replace")[:300])
            k = C.c_void_p(cl.dll.clCreateKernel(p, b"f", C.byref(err)))
            cl.ok(err.value)
            self.kernel, self.cl = k, cl
        return self.kernel

    def rows(self, img: np.ndarray, args: list, strip: int = 1024) -> np.ndarray:
        """`get_global_offset(0)` = el primer píxel de la franja, para quien necesite saber en qué fila está."""
        cl = _cl()
        k = self._build(cl)
        h, w = img.shape[:2]
        out = np.empty((h, w, 3), np.float32)
        row = w * 12
        strip = max(16, min(strip, h, int(cl.maxbuf // (row * 2)) or 16))
        bufs: list = []

        def buffer(flags: int, size: int, host=None):
            err = C.c_int()
            b = C.c_void_p(cl.dll.clCreateBuffer(cl.ctx, C.c_ulonglong(flags), C.c_size_t(size), host, C.byref(err)))
            cl.ok(err.value)
            bufs.append(b)
            return b
        try:
            a, o = buffer(4, row * strip), buffer(2, row * strip)
            vals: list = [a, o]
            for v in args:
                if isinstance(v, np.ndarray):
                    v = np.ascontiguousarray(v, np.float32)
                    vals.append(buffer(4 | 32, max(4, v.nbytes), v.ctypes.data_as(C.c_void_p)))
                else:
                    vals.append(C.c_int(v) if isinstance(v, (int, np.integer)) else C.c_float(v))
            for i, v in enumerate(vals):
                cl.ok(cl.dll.clSetKernelArg(k, i, C.c_size_t(C.sizeof(v)), C.byref(v)))
            for y in range(0, h, strip):
                s = np.ascontiguousarray(img[y:y + strip], np.float32)
                n = C.c_size_t(s.shape[0] * w)
                cl.ok(cl.dll.clEnqueueWriteBuffer(cl.queue, a, 1, C.c_size_t(0), C.c_size_t(s.nbytes), s.ctypes.data_as(C.c_void_p), 0, None, None))
                ev, at = C.c_void_p(), C.c_size_t(y * w)
                cl.ok(cl.dll.clEnqueueNDRangeKernel(cl.queue, k, 1, C.byref(at), C.byref(n), None, 0, None, C.byref(ev)))
                d = out[y:y + strip]
                cl.ok(cl.dll.clEnqueueReadBuffer(cl.queue, o, 1, C.c_size_t(0), C.c_size_t(d.nbytes), d.ctypes.data_as(C.c_void_p), 0, None, None))
                st = C.c_int(-1)                # leer va bien aunque la cuenta se haya cortado a medias: hay que preguntarlo
                cl.dll.clGetEventInfo(ev, 0x11D3, C.c_size_t(4), C.byref(st), None)
                cl.dll.clReleaseEvent(ev)
                cl.ok(st.value)
        finally:
            for b in bufs:
                cl.dll.clReleaseMemObject(b)
        return out


# Color Lab como lo hace OpenCV, para las cuentas que lo usen (`lab_table()` va entre sus datos)
CL_LAB = """
// RGB -> Lab con la tabla de 33 x 33 x 33 y los 16 pasos entre puntos que usa OpenCV: exacto daria otro color en las sombras
float3 lab_of(float3 c, __global const float *t) {
    int3 v = convert_int3(rint(clamp(c, 0.0f, 1.0f) * 16384.0f)), a = v >> 9, b = min(a + 1, 32);
    float3 f = convert_float3((v >> 5) & 15) / 16.0f, r = 0;
    for (int k = 0; k < 8; k++) {
        int3 p = (int3)(k & 1 ? b.x : a.x, k & 2 ? b.y : a.y, k & 4 ? b.z : a.z);
        r += (k & 1 ? f.x : 1 - f.x) * (k & 2 ? f.y : 1 - f.y) * (k & 4 ? f.z : 1 - f.z) * vload3((p.x * 33 + p.y) * 33 + p.z, t);
    }
    return r;
}
float lab_i(float t) { return t > 0.206893f ? t * t * t : (t - 16.0f / 116.0f) / 7.787f; }
float lab_enc(float v) { return clamp(v <= 0.0031308f ? 12.92f * v : 1.055f * pow(v, 1 / 2.4f) - 0.055f, 0.0f, 1.0f); }
float3 rgb_of_lab(float3 q) {
    float fy = (q.x + 16) / 116;
    float3 c = (float3)(lab_i(fy + q.y / 500) * 0.950456f, lab_i(fy), lab_i(fy - q.z / 200) * 1.088754f);
    c = clamp((float3)(dot(c, (float3)(3.240479f, -1.53715f, -0.498535f)), dot(c, (float3)(-0.969256f, 1.875991f, 0.041556f)),
                       dot(c, (float3)(0.055648f, -0.204043f, 1.057311f))), 0.0f, 1.0f);
    return (float3)(lab_enc(c.x), lab_enc(c.y), lab_enc(c.z));
}
"""
_CACHE: dict = {}


def lab_table() -> np.ndarray:
    """La tabla de OpenCV, preguntándosela a él en sus propios puntos."""
    if "labs" not in _CACHE:
        n = np.arange(33, dtype=np.float32) / 32
        _CACHE["labs"] = cv2.cvtColor(np.stack(np.meshgrid(n, n, n, indexing="ij"), -1).reshape(-1, 33, 3), cv2.COLOR_RGB2Lab)
    return _CACHE["labs"]


# ------------------------------------------------------------------ piezas con OpenCV
def nlm(u: np.ndarray, h: float, search: int, template: int = 7, strip: int = 1536) -> np.ndarray:
    """`cv2.fastNlMeansDenoising` (uint16, L1) en la gráfica, por franjas con el margen que mira cada píxel."""
    m = search // 2 + template // 2
    out = np.empty_like(u)
    for y in range(0, u.shape[0], strip):
        a, b = max(0, y - m), min(u.shape[0], y + strip + m)
        r = cv2.fastNlMeansDenoising(cv2.UMat(np.ascontiguousarray(u[a:b])), h=[h], templateWindowSize=template, searchWindowSize=search,
                                     normType=cv2.NORM_L1).get()
        out[y:y + strip] = r[y - a:y - a + min(strip, u.shape[0] - y)]
    return out


def sample(h: int = 1024, w: int = 2048, ch: int = 3, seed: int = 3) -> np.ndarray:
    """Imagen inventada para medir: degradados, bordes, luces altas y ruido (float32, 0..1)."""
    r = np.random.default_rng(seed)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    a = np.stack([x / w, y / h, (x + y) % 256 / 256][:ch], -1) if ch > 1 else (x / w)[..., None]
    a = a ** 2 + r.standard_normal((h, w, ch), np.float32) * 0.02
    a[(x // 90 + y // 70) % 7 == 0] *= 0.05
    a = np.clip(a, 0, 1).astype(np.float32)
    return a if ch > 1 else a[..., 0]
