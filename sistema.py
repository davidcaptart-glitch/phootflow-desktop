"""Lo que cada sistema hace a su manera, en un solo sitio (D-471; sin Qt, solo la biblioteca estándar).

Fuera de aquí nadie llama a `os.startfile`, `explorer`, `caffeinate`… Lo de Windows es lo de siempre; lo del Mac está escrito y **sin
probar en ninguno** (`docs/hoja_de_ruta/mac.md`). En el Mac todo va con programas suyos (`open`, `caffeinate`, `vm_stat`…), que si
fallan no se llevan PhootFlow por delante; las únicas llamadas directas son `idle_seconds` y el Llavero.

Aparte, por su tamaño: la Papelera (`trash`), los secretos (`storage.secrets`), cifrar (`scan.crypt`), el puente de la IA
(`ai_system.pipes`), las carpetas de datos (`storage.home`) y la tarjeta gráfica (`gpu`).
"""
from __future__ import annotations

import functools
import os
import re
import subprocess
import sys
import threading

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)       # que un programa auxiliar no saque una consola (0 fuera de Windows)
_awake: dict[int, subprocess.Popen] = {}


# ------------------------------------------------------------------ abrir y enseñar
def _launch(args: list[str]) -> bool:
    """Lanza `open` y no espera. Las pruebas lo cambian (`aislar`)."""
    subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def open_path(path: str) -> bool:
    """Un archivo con su programa, o una carpeta. OSError si el sistema no puede; False si aquí no se sabe hacer."""
    if hasattr(os, "startfile"):
        os.startfile(path)                      # noqa: S606 — lo del propio usuario, con el programa que tenga para ello
        return True
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    return _launch(["open", os.path.abspath(path)]) if MAC else False


def reveal(path: str) -> bool:
    """La carpeta de ese archivo, con él marcado (Explorador o Finder). Si no está, su carpeta."""
    path = os.path.normpath(os.path.abspath(path))
    try:
        if WINDOWS:                             # el Explorador no entiende las comillas que pondría una lista
            subprocess.Popen(f'explorer.exe /select,"{path}"' if os.path.isfile(path) else f'explorer.exe "{os.path.dirname(path)}"')
            return True
        if MAC:
            return _launch(["open", "-R", path] if os.path.exists(path) else ["open", os.path.dirname(path)])
    except OSError:
        pass
    return False


def open_storage_settings() -> bool:
    """Los ajustes del sistema donde se ve qué ocupa el disco: qué borrar lo decide la persona."""
    if hasattr(os, "startfile"):
        os.startfile("ms-settings:storagesense")
        return True
    return _launch(["open", "x-apple.systempreferences:com.apple.settings.Storage"]) if MAC else False


# ------------------------------------------------------------------ el equipo
def keep_awake(on: bool, screen: bool = False) -> None:
    """Que el equipo no se duerma mientras se trabaja; `screen`: la pantalla tampoco. Cuenta para el hilo que lo llama."""
    try:
        if WINDOWS:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | ((0x3 if screen else 0x1) if on else 0))
        elif MAC:
            me = threading.get_ident()
            old = _awake.pop(me, None)
            if on:                              # -w: se acaba solo si PhootFlow se cierra
                _awake[me] = subprocess.Popen(["caffeinate", "-di" if screen else "-i", "-w", str(os.getpid())])
            if old is not None:
                old.terminate()
                old.wait(5)
    except Exception:                           # noqa: BLE001 — si no se puede, se trabaja igual
        pass


def idle_seconds() -> float:
    """Cuánto hace que nadie toca el ratón ni el teclado; 0 si no se puede saber."""
    try:
        import ctypes
        if WINDOWS:
            class Info(ctypes.Structure):
                _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]
            i = Info(ctypes.sizeof(Info), 0)
            if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i)):
                return 0.0
            return ((ctypes.windll.kernel32.GetTickCount() - i.time) & 0xFFFFFFFF) / 1000.0
        if MAC:
            f = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices").CGEventSourceSecondsSinceLastEventType
            f.restype, f.argtypes = ctypes.c_double, [ctypes.c_int32, ctypes.c_uint32]
            return max(0.0, float(f(0, 0xFFFFFFFF)))           # la sesión entera, cualquier entrada
    except Exception:                           # noqa: BLE001
        pass
    return 0.0


def reduce_motion() -> bool:
    """¿Tiene apagadas las animaciones? Windows › Accesibilidad › Efectos de animación; Mac › Accesibilidad › Reducir movimiento."""
    try:
        if WINDOWS:
            import ctypes
            v = ctypes.c_int(1)
            return bool(ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(v), 0)) and not v.value
        if MAC:
            return _mac_still()
    except Exception:                           # noqa: BLE001
        pass
    return False


@functools.lru_cache(maxsize=1)
def _mac_still() -> bool:                       # se pregunta una vez: lanzar un programa en cada animación se notaría
    r = subprocess.run(["/usr/bin/defaults", "read", "com.apple.universalaccess", "reduceMotion"], capture_output=True, text=True, timeout=5)
    return r.stdout.strip() == "1"


def _ask(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, timeout=5, check=True).stdout


def _vm_free(text: str) -> int:
    """La memoria que se puede usar, de lo que escribe `vm_stat`: la libre y la que el sistema suelta en cuanto se pide."""
    page = int(re.search(r"page size of (\d+)", text)[1])
    got = {k: int(v) for k, v in re.findall(r"^Pages (free|inactive|speculative):\s+(\d+)", text, re.M)}
    return page * sum(got.values()) if "free" in got else 0


def memory() -> dict:
    """{total, free} en bytes, de la memoria del equipo; {} si no se sabe."""
    try:
        if WINDOWS:
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in (
                    "total", "free", "page_total", "page_free", "virtual_total", "virtual_free", "more")]
            s = Status()
            s.size = ctypes.sizeof(s)
            return {"total": s.total, "free": s.free} if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else {}
        if MAC:
            free = _vm_free(_ask("/usr/bin/vm_stat"))
            return {"total": int(_ask("/usr/sbin/sysctl", "-n", "hw.memsize")), "free": free} if free else {}
    except Exception:                           # noqa: BLE001
        pass
    return {}


def alive(pid: int) -> bool:
    """¿Sigue en marcha ese proceso?"""
    if pid == os.getpid():
        return True
    if not WINDOWS:
        try:
            os.kill(pid, 0)
        except PermissionError:
            return True
        except OSError:
            return False
        return True
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, pid)                     # solo preguntar
    if not h:
        return ctypes.get_last_error() == 5                    # existe y es de otro
    code = ctypes.c_ulong()
    k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(h))
    return code.value == 259


def lock(fd: int) -> None:
    """Se queda el archivo abierto en `fd` para este proceso; OSError si lo tiene otro. Se suelta con `unlock`, al cerrarlo o al morir."""
    if WINDOWS:
        import msvcrt
        os.lseek(fd, 0, 0)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def unlock(fd: int) -> None:
    if WINDOWS:
        import msvcrt
        os.lseek(fd, 0, 0)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


# ------------------------------------------------------------------ carpetas de cada sistema
def font_dirs() -> list[str]:
    """Donde están las letras del equipo y las de la persona."""
    if MAC:
        return ["/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "/Library/Fonts", os.path.expanduser("~/Library/Fonts")]
    return [os.path.join(os.environ.get("WINDIR") or r"C:\Windows", "Fonts"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")]


def color_dirs() -> list[str]:
    """Los perfiles de color (ICC) instalados; el primero, donde se empieza a buscar."""
    if MAC:
        return ["/Library/ColorSync/Profiles", os.path.expanduser("~/Library/ColorSync/Profiles"), "/System/Library/ColorSync/Profiles"]
    return [os.path.join(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows", "System32", "spool", "drivers", "color")]


def camera_raw_dirs(*parts: str) -> list[str]:
    """Lo que instala Adobe para sus reveladores (perfiles de cámara y de lente): lo del equipo y lo de la persona."""
    tops = ["/Library/Application Support", os.path.expanduser("~/Library/Application Support")] if MAC else \
        [os.environ.get("ProgramData", r"C:\ProgramData"), os.environ.get("APPDATA", os.path.expanduser("~"))]
    return [os.path.join(t, "Adobe", "CameraRaw", *parts) for t in tops]


def dng_converters() -> list[str]:
    """Dónde puede estar el Adobe DNG Converter."""
    if MAC:
        return ["/Applications/Adobe DNG Converter.app/Contents/MacOS/Adobe DNG Converter"]
    tops = (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", ""), os.environ.get("LOCALAPPDATA", ""))
    return [os.path.join(t, "Adobe", "Adobe DNG Converter", "Adobe DNG Converter.exe") for t in tops if t]


# ------------------------------------------------------------------ el Llavero del Mac
def keychain_key(service: str, account: str) -> bytes:
    """Una clave de 32 bytes guardada en el Llavero de la persona; la primera vez la crea. OSError si el Llavero no deja: quien llama
    nunca guarda nada sin cifrar en su lugar."""
    if not MAC:
        raise OSError("El Llavero solo existe en Mac.")
    import ctypes as C
    sec = C.CDLL("/System/Library/Frameworks/Security.framework/Security")
    s, a = service.encode(), account.encode()
    who = [C.c_void_p, C.c_uint32, C.c_char_p, C.c_uint32, C.c_char_p]
    find, add, drop = sec.SecKeychainFindGenericPassword, sec.SecKeychainAddGenericPassword, sec.SecKeychainItemFreeContent
    find.argtypes = [*who, C.POINTER(C.c_uint32), C.POINTER(C.c_void_p), C.c_void_p]
    add.argtypes = [*who, C.c_uint32, C.c_char_p, C.c_void_p]
    drop.argtypes = [C.c_void_p, C.c_void_p]
    find.restype = add.restype = drop.restype = C.c_int32

    def look() -> tuple[int, bytes]:
        n, p = C.c_uint32(), C.c_void_p()
        st = find(None, len(s), s, len(a), a, C.byref(n), C.byref(p), None)
        if st:
            return st, b""
        try:
            return 0, C.string_at(p, n.value)
        finally:
            drop(None, p)
    st, key = look()
    if st == -25300:                             # no está: solo entonces se crea
        made = os.urandom(32)
        st = add(None, len(s), s, len(a), a, len(made), made, None)
        if st in (0, -25299):                    # -25299: otra ventana la ha creado a la vez, y vale la suya
            st, key = look()
    if st or len(key) != 32:
        raise OSError(f"El Llavero del Mac no ha dado la clave ({st}).")
    return key
