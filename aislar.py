"""Pruebas, capturas y `--selftest` sin tocar nada de quien usa este equipo. Un solo sitio para todo.

`activate()` se llama ANTES de importar el resto de PhootFlow. Desde ahí, en este proceso y en los Python que lance:
- **Ajustes:** `QSettings(organización, aplicación)` va a un .ini de una carpeta temporal. Nadie cambia de nombre: los módulos siguen
  escribiendo `QSettings("PhootFlow", "PhootFlow")`. (`QSettings.setDefaultFormat` no sirve: ese constructor usa siempre el registro.)
- **Registro de Windows:** escribir en HKEY_CURRENT_USER da PermissionError.
- **Datos:** %APPDATA% y %LOCALAPPDATA% pasan a esa carpeta, y abrir, borrar o mover algo de la carpeta PhootFlow de verdad da
  PermissionError. Los modelos y motores ya descargados se ven por enlaces duros (no ocupan) y son de solo lectura.
- **Red:** solo 127.0.0.1. **Portapapeles:** uno propio, también para Ctrl+C y Ctrl+V de los campos. **Impresora:** nada sale en papel. **Abrir** webs, carpetas y archivos: se apunta
  en `OPENED` y no se abre.
Lo cortado queda en `BLOCKED` y se resume al salir. El programa normal no importa este archivo.

La llaman `tests/__init__.py` (`python -m unittest tests.X`), `tests/test_000_aislado.py` (`discover -s tests`, que no importa el paquete),
los guiones de `tools/` que abren ventanas y `app.py --selftest`. Sin Qt al importarse: lo de Qt se cambia cuando alguien lo importa.
"""
import atexit
import errno
import importlib.util
import os
import socket
import sys
import tempfile
import threading

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")      # como en app.py: antes de numpy
ENV = "PHOOTFLOW_AISLADO"
PREFIX, HOUR = "phootflow-aislado-", 3600.0
READ_ONLY = ("modelos", "motores", "herramientas")
PROBE = "Software\\PhootFlow-prueba-"      # clave propia que algunas pruebas crean y borran entera (test_visor_assoc)
OPENED: list[str] = []
BLOCKED: list[str] = []
_keep: list = []            # funciones que Windows llama: si se recogen, se cae
ROOT = ""          # la carpeta temporal ("" = sin aislar)
REAL = ""          # la carpeta PhootFlow de verdad
_mine = ""         # dentro de ROOT, lo enlazado con archivos de verdad


def active() -> bool:
    return bool(ROOT)


def activate(temp: bool = False) -> str:
    """Aísla este proceso (una sola vez) y devuelve la carpeta temporal. `temp`: lo que se cree con `tempfile` va también ahí (las
    pruebas), y así se borra con ella; antes quedaban miles de carpetas «tmp…» en %TEMP%."""
    global ROOT, REAL, _mine
    if ROOT:
        return ROOT
    given = os.environ.get(ENV, "")
    if given and os.path.isdir(given):                    # lo lanzó un proceso ya aislado: la misma carpeta
        ROOT, REAL = given, os.environ.get(ENV + "_REAL", "")
        _mine = os.path.join(ROOT, "Roaming", "PhootFlow")
    else:
        real = os.environ.get("APPDATA", "")
        REAL = os.path.join(real, "PhootFlow") if real else ""
        import temporales
        # lo de un proceso que se cayó o acabó con `os._exit`; `base`, porque con `temp` el temporal de este proceso cambia enseguida
        threading.Thread(target=_sweep, args=(tempfile.gettempdir(),), daemon=True, name="aislar-sobras").start()
        ROOT = temporales.carpeta(PREFIX)
        _mine = os.path.join(ROOT, "Roaming", "PhootFlow")
        os.makedirs(_mine)
        os.makedirs(os.path.join(ROOT, "Local"))
        for d in READ_ONLY:
            _link(os.path.join(REAL, d), os.path.join(_mine, d)) if REAL else None
        os.environ.update({"APPDATA": os.path.join(ROOT, "Roaming"), "LOCALAPPDATA": os.path.join(ROOT, "Local"),
                           ENV: ROOT, ENV + "_REAL": REAL})
        if temp:
            tempfile.tempdir = os.environ["TEMP"] = os.environ["TMP"] = ROOT
        _children()
        atexit.register(_finish)
    _patch_open()
    for name in _QT:
        if name in sys.modules:
            _QT[name](sys.modules[name])
    sys.meta_path.insert(0, _Finder())
    sys.addaudithook(_guard)
    return ROOT


def _sweep(base: str) -> None:
    """Las carpetas aisladas de procesos ya muertos, a la hora y no al día: cada una guarda un enlace de cada modelo y Windows solo admite
    1024 por archivo. Lo demás, con el plazo de siempre."""
    import temporales
    temporales.limpiar(base, 120, age=HOUR, prefix=PREFIX)
    temporales.limpiar(base)


def _link(src: str, dst: str) -> None:
    """Los archivos de `src`, visibles en `dst` sin copiarlos. Borrar o sustituir el enlace no toca el de verdad."""
    bad, why = [], None
    for folder, _dirs, files in os.walk(src):
        to = os.path.join(dst, os.path.relpath(folder, src))
        os.makedirs(to, exist_ok=True)
        for f in files:
            try:
                os.link(os.path.join(folder, f), os.path.join(to, f))
            except OSError as e:
                bad.append(f)
                why = why or e
    if bad:                                               # se dice: si no, parecería que el modelo no está descargado
        full = why.errno == errno.EMLINK or getattr(why, "winerror", None) == 1142
        text = ("ya tienen 1024 enlaces, el tope de Windows, por carpetas «phootflow-aislado-» de %TEMP% sin borrar; se están quitando las de "
                "procesos muertos: repítelo en un minuto" if full else str(why))
        _say(f"aislar: AVISO, {len(bad)} archivos de «{os.path.basename(src)}» están en el equipo pero aquí no se verán "
             f"({', '.join(bad[:4])}{'...' if len(bad) > 4 else ''}): {text}")


def _say(text: str) -> None:
    utf = (getattr(sys.stderr, "encoding", "") or "").lower() in ("utf-8", "utf8")
    print(text if utf else text.encode("ascii", "replace").decode(), file=sys.stderr)


def _children() -> None:
    """Un Python lanzado desde aquí se aísla solo, antes de ejecutar nada suyo."""
    d = os.path.join(ROOT, "py")
    os.makedirs(d)
    with open(os.path.join(d, "sitecustomize.py"), "w", encoding="utf-8") as f:
        f.write("import importlib.util as u, sys\n"
                f"s = u.spec_from_file_location('aislar', {os.path.abspath(__file__)!r})\n"
                "m = sys.modules['aislar'] = u.module_from_spec(s)\n"
                "s.loader.exec_module(m)\n"
                "m.activate()\n")
    if not getattr(sys, "frozen", False):
        os.environ["PYTHONPATH"] = os.pathsep.join(x for x in (d, os.environ.get("PYTHONPATH", "")) if x)


def _finish() -> None:
    """Al salir. Un guion que acaba con `os._exit` lo llama justo antes: si no, su carpeta se queda."""
    if BLOCKED:
        seen = list(dict.fromkeys(BLOCKED))
        _say(f"aislar: {len(BLOCKED)} intentos cortados: " + "; ".join(seen[:12]) + ("; ..." if len(seen) > 12 else ""))
    tempfile.tempdir = None
    import temporales
    if not temporales.quitar(ROOT):                       # bases de datos que nadie cerró: en Windows no dejan borrar
        _close_databases()
        temporales.quitar(ROOT)


def _close_databases() -> None:
    import gc
    import sqlite3
    try:
        hs = sys.modules.get("history_shell")
        if hs is not None:
            hs.stop()
    except Exception:  # noqa: BLE001
        pass
    for c in [o for o in gc.get_objects() if isinstance(o, sqlite3.Connection)]:
        try:
            c.close()
        except Exception:  # noqa: BLE001 - de otro hilo: se queda para la próxima limpieza
            pass


# ------------------------------------------------------------------ lo que Windows y Python dejan vigilar
def _under(path, folder: str) -> bool:
    if not folder or not isinstance(path, (str, bytes, os.PathLike)):
        return False
    try:
        p = os.path.normcase(os.path.abspath(os.fsdecode(path)))
    except (TypeError, ValueError):
        return False
    f = os.path.normcase(os.path.abspath(folder))
    return p == f or p.startswith(f + os.sep)


def _stop(what: str, error=PermissionError) -> None:
    BLOCKED.append(what)
    raise error(f"prueba aislada: {what}")


def _local(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    return host in (None, "", "localhost", "::1", "0.0.0.0", "::") or str(host).startswith("127.")


_CHANGE = {"os.remove": (0,), "os.rename": (0, 1), "os.rmdir": (0,), "os.truncate": (0,), "os.mkdir": (0,), "shutil.rmtree": (0,),
           "sqlite3.connect": (0,), "os.link": (0, 1), "os.listdir": (0,), "os.scandir": (0,)}


def _guard(event: str, args) -> None:
    if event == "open":
        path, mode, flags = args
        if not isinstance(path, (str, bytes)):
            return
        if _under(path, REAL):
            _stop(f"abrir «{os.path.basename(os.fsdecode(path))}» de los datos de verdad")
        writes = any(c in mode for c in "wax+") if isinstance(mode, str) else bool((flags or 0) & (os.O_WRONLY | os.O_RDWR))
        if writes and any(_under(path, os.path.join(_mine, d)) for d in READ_ONLY) and _shared(path):
            _stop(f"escribir en el modelo «{os.path.basename(os.fsdecode(path))}»")
    elif event in _CHANGE:
        for i in _CHANGE[event]:
            if i < len(args) and _under(args[i], REAL):
                _stop(f"{event} en los datos de verdad")
    elif event in ("socket.connect", "socket.sendto"):
        a = args[1]
        if isinstance(a, tuple) and not _local(a[0]):
            _stop(f"red: {a[0]}", OSError)
    elif event == "socket.getaddrinfo":
        if not _local(args[0]):
            _stop(f"red: {args[0]}", socket.gaierror)
    elif event.startswith("winreg."):
        _registry(event, args)


def _shared(path) -> bool:
    try:
        return os.stat(path).st_nlink > 1
    except OSError:
        return False


def _registry(event: str, args) -> None:
    import winreg
    key = args[0] if args else None
    if not isinstance(key, int) or (key ^ winreg.HKEY_CURRENT_USER) & 0xFFFFFFFF:   # una clave ya abierta: se decidió al abrirla
        return
    write = event in ("winreg.CreateKey", "winreg.DeleteKey", "winreg.SetValue", "winreg.DeleteValue", "winreg.LoadKey")
    if event == "winreg.OpenKey" and len(args) > 2 and isinstance(args[2], int):
        write = bool(args[2] & (winreg.KEY_SET_VALUE | winreg.KEY_CREATE_SUB_KEY))
    if write and not str(args[1] if len(args) > 1 else "").startswith(PROBE):
        _stop(f"escribir en el registro: {args[1] if len(args) > 1 else ''}")


def _patch_open() -> None:
    import webbrowser
    if hasattr(os, "startfile"):
        os.startfile = lambda path, *a, **k: OPENED.append(str(path))
    webbrowser.open = lambda url, *a, **k: OPENED.append(str(url)) is None


# ------------------------------------------------------------------ Qt, cuando se importe
def _core(m) -> None:
    real = m.QSettings
    if getattr(real, "_aislado", False):
        return

    class QSettings(real):
        """El de siempre, salvo que organización y aplicación llevan a un .ini de la carpeta temporal."""
        _aislado = True

        def __init__(self, *a, **k):
            parent = k.pop("parent", None)
            if a and isinstance(a[-1], m.QObject):
                a, parent = a[:-1], a[-1]
            if len(a) == 2 and isinstance(a[0], str) and isinstance(a[1], real.Format) and a[1] != real.Format.NativeFormat:
                super().__init__(a[0], a[1], parent)      # un archivo concreto
                return
            names = [x for x in a if isinstance(x, str)] or [m.QCoreApplication.organizationName(), m.QCoreApplication.applicationName()]
            names += [str(v) for v in k.values() if isinstance(v, str)]
            safe = ["".join(c if c.isalnum() or c in " -_" else "_" for c in n) or "_" for n in names]
            super().__init__(os.path.join(ROOT, "ajustes", *safe) + ".ini", real.Format.IniFormat, parent)

    m.QSettings = QSettings


def _own_clipboard() -> bool:
    """El portapapeles de Qt para ventanas, dentro de este proceso: también Ctrl+C y Ctrl+V de los campos de texto, que no pasan por Python.

    Qt llega al de Windows solo por cuatro funciones de OLE que importa `qwindows.dll`. Se cambian en la tabla de importación de esa DLL ya
    cargada (memoria de este proceso; el archivo no se toca), y lo copiado se queda en una variable."""
    if sys.platform != "win32":
        return False
    import ctypes as C
    from ctypes import wintypes as W
    from PySide6.QtCore import QLibraryInfo
    dll = os.path.join(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath), "platforms", "qwindows.dll")
    if not os.path.isfile(dll):
        return False
    k = C.WinDLL("kernel32", use_last_error=True)
    k.LoadLibraryW.restype, k.LoadLibraryW.argtypes = C.c_void_p, [C.c_wchar_p]
    k.VirtualProtect.argtypes = [C.c_void_p, C.c_size_t, W.DWORD, C.POINTER(W.DWORD)]
    base = k.LoadLibraryW(os.path.abspath(dll))           # la misma que cargará Qt: se queda con lo cambiado
    if not base:
        return False
    held = [0]                                            # el IDataObject copiado, con su referencia

    def count(obj, slot):                                 # IUnknown: 1 = AddRef, 2 = Release
        if obj:
            table = C.cast(C.c_void_p(obj), C.POINTER(C.POINTER(C.c_void_p)))[0]
            C.WINFUNCTYPE(C.c_ulong, C.c_void_p)(table[slot])(obj)

    def put(obj):
        old, held[0] = held[0], obj or 0
        count(obj, 1)
        count(old, 2)
        return 0

    def get(out):
        count(held[0], 1)
        out[0] = held[0] or None
        return 0

    one = C.WINFUNCTYPE(C.c_long, C.c_void_p)
    ours = {b"OleSetClipboard": one(put), b"OleIsCurrentClipboard": one(lambda obj: 0 if obj and obj == held[0] else 1),
            b"OleGetClipboard": C.WINFUNCTYPE(C.c_long, C.POINTER(C.c_void_p))(get), b"OleFlushClipboard": C.WINFUNCTYPE(C.c_long)(lambda: 0)}
    u32 = lambda at: C.c_uint32.from_address(base + at).value                      # noqa: E731
    imports = u32(u32(0x3C) + 24 + 112 + 8)               # PE de 64 bits: segunda entrada del directorio de datos
    if C.sizeof(C.c_void_p) != 8 or not imports:
        return False
    slots = {}
    while u32(imports + 12):
        names, table, i = u32(imports), u32(imports + 16), 0
        while names and (at := C.c_uint64.from_address(base + names + 8 * i).value):
            if not at >> 63:
                name = C.string_at(base + at + 2)
                if name in ours:
                    slots[name] = base + table + 8 * i
            i += 1
        imports += 20
    if set(slots) != set(ours):                           # otra versión de Qt: se queda el de respaldo
        return False
    for name, at in slots.items():
        old = W.DWORD()
        if not k.VirtualProtect(at, 8, 4, C.byref(old)):
            return False
        C.c_void_p.from_address(at).value = C.cast(ours[name], C.c_void_p).value
        k.VirtualProtect(at, 8, old.value, C.byref(old))
    _keep.append(ours)
    return True


def _gui(m) -> None:
    from PySide6.QtCore import QMimeData, QObject, Signal
    app, real = m.QGuiApplication, m.QGuiApplication.clipboard
    if getattr(app, "_aislado", False):
        return

    class Clipboard(QObject):
        """De respaldo, si no se puede cambiar el de Qt: lo que se usa de QClipboard, sin salir del proceso."""
        dataChanged = Signal()

        def __init__(self):
            super().__init__()
            self._m = QMimeData()

        def mimeData(self, *_a):
            return self._m

        def setMimeData(self, md, *_a):
            self._m = md
            self.dataChanged.emit()

        def clear(self, *_a):
            self.setMimeData(QMimeData())

        def text(self, *_a):
            return self._m.text()

        def setText(self, t, *_a):
            md = QMimeData()
            md.setText(t)
            self.setMimeData(md)

        def image(self, *_a):
            return m.QImage(self._m.imageData()) if self._m.hasImage() else m.QImage()

        def setImage(self, im, *_a):
            md = QMimeData()
            md.setImageData(im)
            self.setMimeData(md)

        def pixmap(self, *_a):
            return m.QPixmap.fromImage(self.image())

        def setPixmap(self, pm, *_a):
            self.setImage(pm.toImage())

    box: list = []
    own = _own_clipboard()

    def clipboard():
        if own or app.platformName() != "windows":        # «offscreen» ya tiene uno propio
            return real()
        if not box:
            box.append(Clipboard())
        return box[0]

    app.clipboard = staticmethod(clipboard)
    app._aislado = True
    m.QDesktopServices.openUrl = staticmethod(lambda url: OPENED.append(url.toString()) is None)


def _print(m) -> None:
    real = m.QPrinter
    if getattr(real, "_aislado", False):
        return

    class QPrinter(real):
        """Siempre a un PDF de la carpeta temporal."""
        _aislado = True

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            super().setOutputFormat(real.OutputFormat.PdfFormat)
            super().setOutputFileName(os.path.join(ROOT, "impreso.pdf"))

        def setOutputFormat(self, _f):
            super().setOutputFormat(real.OutputFormat.PdfFormat)

        def setPrinterName(self, _n):
            pass

    def refuse(self, *_a, **_k):
        BLOCKED.append("diálogo de impresión")
        return 0

    m.QPrinter = QPrinter
    for n in ("QPrintDialog", "QPageSetupDialog", "QPrintPreviewDialog"):
        for f in ("exec", "open", "show"):
            setattr(getattr(m, n), f, refuse)


def _system(m) -> None:
    m._launch = lambda args: OPENED.append(str(args[-1])) is None      # en Mac, `open` tampoco abre nada


_QT = {"sistema": _system, "PySide6.QtCore": _core, "PySide6.QtGui": _gui, "PySide6.QtPrintSupport": _print}


class _Loader:
    def __init__(self, real, patch):
        self._real, self._patch = real, patch

    def create_module(self, spec):
        return self._real.create_module(spec)

    def exec_module(self, module):
        self._real.exec_module(module)
        self._patch(module)

    def __getattr__(self, k):
        return getattr(self._real, k)


class _Finder:
    """Al importar un módulo de Qt, lo carga como siempre y después le cambia lo suyo."""
    _busy = False

    def find_spec(self, name, path=None, target=None):
        if name not in _QT or self._busy:
            return None
        self._busy = True
        try:
            spec = importlib.util.find_spec(name)
        finally:
            self._busy = False
        if spec is not None and spec.loader is not None:
            spec.loader = _Loader(spec.loader, _QT[name])
        return spec
