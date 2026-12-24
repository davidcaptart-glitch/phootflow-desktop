"""Pruebas, capturas y `--selftest` sin tocar nada de quien usa este equipo. Un solo sitio para todo.

`activate()` se llama ANTES de importar el resto de PhootFlow. Desde ahí, en este proceso y en los Python que lance:
- **Ajustes:** `QSettings(organización, aplicación)` va a un .ini de una carpeta temporal. Nadie cambia de nombre: los módulos siguen
  escribiendo `QSettings("PhootFlow", "PhootFlow")`. (`QSettings.setDefaultFormat` no sirve: ese constructor usa siempre el registro.)
- **Registro de Windows:** escribir en HKEY_CURRENT_USER da PermissionError.
- **Datos:** %APPDATA% y %LOCALAPPDATA% pasan a esa carpeta, y abrir, borrar o mover algo de la carpeta PhootFlow de verdad da
  PermissionError. Los modelos y motores ya descargados se ven por enlaces duros (no ocupan) y son de solo lectura.
- **Red:** solo 127.0.0.1. **Portapapeles:** uno propio. **Impresora:** nada sale en papel. **Abrir** webs, carpetas y archivos: se apunta
  en `OPENED` y no se abre.
Lo cortado queda en `BLOCKED` y se resume al salir. El programa normal no importa este archivo.

La llaman `tests/__init__.py` (`python -m unittest tests.X`), `tests/test_000_aislado.py` (`discover -s tests`, que no importa el paquete),
los guiones de `tools/` que abren ventanas y `app.py --selftest`. Sin Qt al importarse: lo de Qt se cambia cuando alguien lo importa.
"""
import atexit
import importlib.util
import os
import shutil
import socket
import sys
import tempfile

ENV = "PHOOTFLOW_AISLADO"
READ_ONLY = ("modelos", "motores", "herramientas")
PROBE = "Software\\PhootFlow-prueba-"      # clave propia que algunas pruebas crean y borran entera (test_visor_assoc)
OPENED: list[str] = []
BLOCKED: list[str] = []
ROOT = ""          # la carpeta temporal ("" = sin aislar)
REAL = ""          # la carpeta PhootFlow de verdad
_mine = ""         # dentro de ROOT, lo enlazado con archivos de verdad


def active() -> bool:
    return bool(ROOT)


def activate() -> str:
    """Aísla este proceso (una sola vez) y devuelve la carpeta temporal."""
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
        ROOT = tempfile.mkdtemp(prefix=f"phootflow-aislado-{os.getpid()}-")
        _mine = os.path.join(ROOT, "Roaming", "PhootFlow")
        os.makedirs(_mine)
        os.makedirs(os.path.join(ROOT, "Local"))
        for d in READ_ONLY:
            _link(os.path.join(REAL, d), os.path.join(_mine, d)) if REAL else None
        os.environ.update({"APPDATA": os.path.join(ROOT, "Roaming"), "LOCALAPPDATA": os.path.join(ROOT, "Local"),
                           ENV: ROOT, ENV + "_REAL": REAL})
        _children()
        atexit.register(_finish)
    _patch_open()
    for name in _QT:
        if name in sys.modules:
            _QT[name](sys.modules[name])
    sys.meta_path.insert(0, _Finder())
    sys.addaudithook(_guard)
    return ROOT


def _link(src: str, dst: str) -> None:
    """Los archivos de `src`, visibles en `dst` sin copiarlos. Borrar o sustituir el enlace no toca el de verdad."""
    for folder, _dirs, files in os.walk(src):
        to = os.path.join(dst, os.path.relpath(folder, src))
        os.makedirs(to, exist_ok=True)
        for f in files:
            try:
                os.link(os.path.join(folder, f), os.path.join(to, f))
            except OSError:                               # otro disco: esa prueba se saltará por falta de modelo
                pass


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
    if BLOCKED:
        seen = list(dict.fromkeys(BLOCKED))
        text = f"aislar: {len(BLOCKED)} intentos cortados: " + "; ".join(seen[:12]) + ("; ..." if len(seen) > 12 else "")
        print(text.encode("ascii", "replace").decode() if (sys.stderr.encoding or "").lower() not in ("utf-8", "utf8") else text, file=sys.stderr)
    shutil.rmtree(ROOT, ignore_errors=True)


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


def _gui(m) -> None:
    from PySide6.QtCore import QMimeData, QObject, Signal
    app, real = m.QGuiApplication, m.QGuiApplication.clipboard
    if getattr(app, "_aislado", False):
        return

    class Clipboard(QObject):
        """Lo que se usa de QClipboard, sin salir del proceso."""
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

    def clipboard():
        if app.platformName() != "windows":               # «offscreen» ya tiene uno propio, que también usan los campos de texto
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


_QT = {"PySide6.QtCore": _core, "PySide6.QtGui": _gui, "PySide6.QtPrintSupport": _print}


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
