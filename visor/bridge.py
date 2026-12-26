"""El Visor y PhootFlow se hablan por una tubería de este usuario de Windows: «abre este archivo en este módulo».

Lo del Visor es `send`; lo de PhootFlow, `install` (una línea en `app.main`). Por aquí solo viaja un destino de la lista
y la ruta de un archivo que existe: nada se ejecuta y nada se escribe. La licencia la decide `Shell.switch`, como siempre.
"""
from __future__ import annotations

import getpass
import hashlib
import json
import os
import subprocess
import sys

from PySide6.QtCore import QObject, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from visor import files as F

OPT = "--abrir-en="
MAX_BYTES = 70_000                             # de sobra para una ruta larga de Windows (32 767 letras)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# por tipo de archivo: (destino de `Shell.open_in`, nombre, qué se hace allí)
TARGETS = {
    "photo": (("studio", "STUDIO", "Revelar esta foto"), ("edits", "EDITS", "Retocarla"), ("events", "EVENTS", "Abrir toda la carpeta")),
    "svg": (("vector", "VECTOR", "Editar el dibujo"), ("graphics", "GRAPHICS", "Ponerlo en un diseño")),
    "figure": (("sculpt", "SCULPT", "Esculpirla o pintarla"), ("render", "RENDER", "Ponerle luz y materiales")),
    "statue": (("sculpt", "SCULPT", "Seguir con la figura"),),
    "print": (("sculpt", "SCULPT", "Esculpirla o pintarla"),),
    "solid": (("forms", "FORMS", "Cambiar la pieza"),),
}


def targets(path: str) -> tuple:
    kind = F.kind_of(path)
    if F.ext_of(path) in F.BREP or F.ext_of(path) == ".gltf":      # se miran; ningún módulo los trae todavía
        return ()
    key = {"raw": "photo", "image": "photo", "svg": "svg", "solid": "solid"}.get(kind)
    if kind == "mesh":
        key = "figure" if F.ext_of(path) in (".glb", ".obj") else "statue" if F.ext_of(path) in F.FIGURE else "print"
    return TARGETS.get(key, ())


def valid(dest, path) -> bool:
    return isinstance(path, str) and os.path.isabs(path) and os.path.isfile(path) and any(dest == t[0] for t in targets(path))


def name() -> str:
    """Una tubería por usuario: en un equipo compartido no se cruzan."""
    who = f"{os.environ.get('USERDOMAIN', '')}\\{getpass.getuser()}"
    return "PhootFlow-" + hashlib.sha256(who.lower().encode()).hexdigest()[:16]


# ------------------------------------------------------------------ el lado del Visor
def send(dest: str, path: str, pipe: str = "") -> bool:
    """Se lo pasa a PhootFlow si está abierto. False = no hay nadie escuchando."""
    if not valid(dest, path):
        return False
    s = QLocalSocket()
    s.connectToServer(pipe or name())
    if not s.waitForConnected(400):
        return False
    if sys.platform == "win32":                # que PhootFlow pueda ponerse delante: se lo cede quien está delante
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    s.write(json.dumps({"dest": dest, "path": path}).encode() + b"\n")
    s.waitForBytesWritten(1000)
    _pending.append(s)                         # si está ocupado contestará luego; colgar antes perdería el aviso
    s.readyRead.connect(lambda: _done(s))
    s.disconnected.connect(lambda: _done(s))
    return True


_pending: list = []


def _done(s) -> None:
    if s in _pending:
        _pending.remove(s)
        s.deleteLater()


def finish(ms: int = 20_000) -> None:
    """Al cerrar el Visor, ya sin ventana: espera a que PhootFlow recoja lo que se le ha mandado."""
    for s in list(_pending):
        if not s.bytesAvailable() and s.state() == QLocalSocket.ConnectedState:
            s.waitForReadyRead(ms)
        _done(s)


def command(dest: str, path: str) -> list[str]:
    base = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(ROOT, "app.py")]
    return base + [OPT + dest, path]


def launch(dest: str, path: str) -> subprocess.Popen | None:
    """Arranca PhootFlow con ese archivo."""
    if not valid(dest, path):
        return None
    try:
        return subprocess.Popen(command(dest, path), cwd=None if getattr(sys, "frozen", False) else ROOT, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return None


def show_in_folder(path: str) -> bool:
    if sys.platform != "win32":
        return False
    path = os.path.normpath(os.path.abspath(path))
    try:                                       # el Explorador no entiende las comillas que pondría una lista
        subprocess.Popen(f'explorer.exe /select,"{path}"' if os.path.isfile(path) else f'explorer.exe "{os.path.dirname(path)}"')
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ el lado de PhootFlow
class Door(QObject):
    """Escucha mientras PhootFlow está abierto. Vive con el Shell."""

    def __init__(self, shell, pipe: str = ""):
        super().__init__(shell)
        self.shell = shell
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self._new)
        self.ok = self.server.listen(pipe or name())

    def _new(self):
        while (s := self.server.nextPendingConnection()) is not None:
            buf = bytearray()
            s.readyRead.connect(lambda s=s, b=buf: self._read(s, b))
            s.disconnected.connect(s.deleteLater)
            if s.bytesAvailable():             # llegó junto con la conexión: ya no habrá aviso
                self._read(s, buf)

    def _read(self, s, buf):
        buf += bytes(s.readAll())
        if s.property("done"):
            return
        if b"\n" not in buf:
            if len(buf) > MAX_BYTES:
                s.abort()
            return
        s.setProperty("done", True)
        try:
            m = json.loads(bytes(buf).split(b"\n", 1)[0])
            dest, path = m["dest"], m["path"]
        except (ValueError, KeyError, TypeError):
            dest = path = None
        good = valid(dest, path)
        s.write(b"ok\n" if good else b"no\n")
        s.flush()
        if good:
            self.deliver(dest, path)

    def deliver(self, dest: str, path: str):
        """Con un diálogo abierto, espera a que se cierre: no se cambia de módulo por debajo."""
        from PySide6.QtWidgets import QApplication
        w = self.shell.window()
        if w.isMinimized():
            w.showNormal()
        w.raise_()
        w.activateWindow()
        if QApplication.activeModalWidget() is not None:
            QTimer.singleShot(500, self, lambda: self.deliver(dest, path))
            return
        if dest == "graphics":
            import shell_open as SO
            SO.place_in(self.shell, dest, path)
        else:
            self.shell.open_in(dest, path)


def argument(argv: list[str]) -> tuple[str, str] | None:
    """(destino, ruta) de `--abrir-en=<destino> <ruta>`."""
    dest = next((a[len(OPT):] for a in argv if a.startswith(OPT)), "")
    path = F.argument(argv[1:])
    return (dest, path) if dest and valid(dest, path) else None


def document(argv: list[str]) -> tuple[str, str] | None:
    """(módulo, ruta) de un documento de PhootFlow pasado sin más («PhootFlow.exe soporte.pfpart»): el módulo lo dice
    `shell_open`. Las sesiones, las carpetas y los documentos de los espacios ya los abre `app.main`."""
    import session_file as SF
    import shell_open as SO
    from workspaces import gate as WG
    if any(a.startswith(OPT) for a in argv) or SF.session_arg(argv):
        return None
    files = [os.path.abspath(a) for a in argv[1:] if not a.startswith("--") and os.path.isfile(a)]
    if any(WG.workspace_for_file(p) for p in files):
        return None
    return next(((SO.DOC_EXT[F.ext_of(p)], p) for p in files if F.ext_of(p).startswith(".pf") and F.ext_of(p) in SO.DOC_EXT), None)


def install(shell, argv=()) -> Door:
    """Lo único que PhootFlow tiene que llamar, ya con la ventana a la vista."""
    door = Door(shell)
    got = argument(list(argv)) or document(list(argv))
    if got:
        QTimer.singleShot(0, door, lambda: door.deliver(*got))
    return door
