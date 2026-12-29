"""Carpetas temporales que se quitan solas (sin Qt).

`carpeta("pf_noche_")` = una carpeta nueva en %TEMP% con el número de este proceso en el nombre y una marca dentro (`MARK`: el proceso y
cuándo arrancó). Se borra con `quitar` o, si nadie lo hace, al salir. Si el programa se cae, `limpiar()` la quita la próxima vez.

`limpiar` solo toca lo que hizo esta pieza: nombre con su forma, marca que coincide, un proceso que ya no existe y más de un día. Una
carpeta sin marca, aunque se llame parecido, no se toca nunca.
"""
import atexit
import os
import re
import shutil
import sys
import tempfile
import threading
import time

MARK = ".phootflow-temporal"
GONE = ".quitar"                       # apartada para borrarla: si se corta a medias, la próxima vez se acaba
DAY = 86400.0
_NAME = re.compile(r"(?:phootflow|pf|visor)[\w-]*-(\d+)-[a-z0-9_]{8}(\.quitar)?", re.I)
_mine: set[str] = set()
_lock = threading.Lock()


def _started(pid: int) -> str | None:
    """Cuándo arrancó ese proceso, como texto; None si ya no existe, "" si existe y no se puede saber."""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return None
        except OSError:
            pass
        return ""
    import ctypes as C
    from ctypes import wintypes as W
    k = C.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype, k.OpenProcess.argtypes = W.HANDLE, [W.DWORD, W.BOOL, W.DWORD]
    k.CloseHandle.argtypes = [W.HANDLE]
    k.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
    k.GetProcessTimes.argtypes = [W.HANDLE] + [C.POINTER(W.FILETIME)] * 4
    h = k.OpenProcess(0x1000 | 0x100000, False, pid)        # consultar y esperar, nada más
    if not h:
        return None if C.get_last_error() == 87 else ""     # 87 = no hay ninguno con ese número
    try:
        if k.WaitForSingleObject(h, 0) == 0:                # terminado, aunque alguien guarde su referencia
            return None
        t = [W.FILETIME() for _ in range(4)]
        return str(t[0].dwHighDateTime << 32 | t[0].dwLowDateTime) if k.GetProcessTimes(h, *map(C.byref, t)) else ""
    finally:
        k.CloseHandle(h)


def carpeta(prefix: str, base: str | None = None) -> str:
    """Una carpeta temporal nueva. `prefix` empieza por «phootflow», «pf» o «visor»."""
    prefix = prefix.rstrip("-") + f"-{os.getpid()}-"
    if not _NAME.fullmatch(prefix + "xxxxxxxx"):
        raise ValueError(prefix)
    path = tempfile.mkdtemp(prefix=prefix, dir=base)
    with open(os.path.join(path, MARK), "w", encoding="ascii") as f:
        f.write(f"{os.getpid()} {_started(os.getpid()) or ''}")
    with _lock:
        _mine.add(path)
    return path


def quitar(path: str) -> bool:
    """Borra una carpeta de `carpeta`. Lo que siga abierto se queda, sin fallar, para la próxima vez."""
    with _lock:
        known = path in _mine
    if not known:
        return False
    _rmtree(path)
    done = not os.path.isdir(path)
    if done:
        with _lock:
            _mine.discard(path)
    return done


def _rmtree(path: str) -> None:
    """La marca, al final: una carpeta a medio borrar se sigue reconociendo."""
    try:
        names = os.listdir(path)
    except OSError:
        return
    for n in names:
        p = os.path.join(path, n)
        if n == MARK:
            continue
        if os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(p, ignore_errors=True)
        else:
            try:
                os.remove(p)
            except OSError:
                pass
    try:
        if set(os.listdir(path)) <= {MARK}:
            shutil.rmtree(path, ignore_errors=True)
    except OSError:
        pass


def sobras(base: str | None = None, now: float | None = None, age: float = DAY) -> list[str]:
    """Las que dejó un proceso que ya no existe, de hace más de un día. Solo mira."""
    base, now, out = base or tempfile.gettempdir(), now or time.time(), []
    try:
        entries = list(os.scandir(base))
    except OSError:
        return out
    for e in entries:
        m = _NAME.fullmatch(e.name)
        if not m:
            continue
        mark = os.path.join(e.path, MARK)
        try:
            if e.is_symlink() or not e.is_dir(follow_symlinks=False) or now - os.stat(mark).st_mtime < age:
                continue
            with open(mark, encoding="ascii") as f:
                pid, _sp, start = f.read(80).partition(" ")
        except (OSError, ValueError):                       # sin marca: no es nuestra
            continue
        if pid != m.group(1):
            continue
        live = _started(int(pid))
        if live is None or live and start and live != start:         # no existe, o su número lo lleva ahora otro programa
            out.append(e.path)
    return out


def limpiar(base: str | None = None, seconds: float = 20.0, now: float | None = None, age: float = DAY, prefix: str = "") -> int:
    """Quita las sobras (de más de `age` segundos y cuyo nombre empiece por `prefix`) y devuelve cuántas. Si algo de dentro sigue abierto, no se toca. Nunca falla."""
    end, n = time.monotonic() + seconds, 0
    try:
        for p in sobras(base, now, age):
            if not os.path.basename(p).startswith(prefix):
                continue
            if time.monotonic() > end:
                break
            try:
                if not p.endswith(GONE):
                    os.rename(p, p + GONE)                  # Windows no deja si hay algo abierto dentro
                    p += GONE
                _rmtree(p)
                n += not os.path.isdir(p)
            except OSError:
                pass
    except Exception as e:  # noqa: BLE001 - limpiar nunca impide trabajar
        print(f"temporales: {e}", file=sys.stderr)
    return n


def limpiar_aparte() -> threading.Thread:
    """`limpiar` en un hilo, sin esperar: al abrir PhootFlow."""
    t = threading.Thread(target=limpiar, daemon=True, name="temporales")
    t.start()
    return t


@atexit.register
def _at_exit() -> None:
    for p in list(_mine):
        quitar(p)
