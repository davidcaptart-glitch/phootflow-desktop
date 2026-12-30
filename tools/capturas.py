"""El programa común de capturas para ver PhootFlow de una vez: la misma pantalla, en el mismo estado, de noche y de día.

    python tools/capturas.py <receta>                         noche y día a 1920x1080, y las principales de noche a 1366x768
    python tools/capturas.py <receta> dia 1920x1080           solo esa vuelta
    ... carpeta=<ruta>                                        en otro sitio (por defecto, «PhootFlow Capturas\\<entorno>\\<modulo>», junto al programa)

Una receta es `tools/capturas_recetas/<receta>.py` con ENVIRONMENT, MODULE y `run(c)` (y `GL = True` si enseña una vista 3D). `c` es `Camera`:
    c.sh, c.tmp                        la ventana y una carpeta de usar y tirar (se ve en pantalla: no lleva nombres del equipo)
    c.save(nombre, para_qué, main)     la ventana entera tal como está; main = también a 1366
    c.over(nombre, para_qué, fn, main, inside=, wait=)   lo que abre `fn` (ventana, aviso o menú), sobre la ventana, y se cancela
    c.pop(nombre, para_qué, cual)      un menú del marco: p, name, view…
    c.skip()                           guarda el número de una que no se puede hacer
Los números salen del orden: noche y día coinciden. Contenido siempre inventado; nada sale a internet ni toca los datos del equipo."""
import csv
import faulthandler
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARGS = sys.argv[1:]
THEME = next((a for a in ARGS if a in ("noche", "dia")), "")
SIZE = next((a for a in ARGS if re.fullmatch(r"\d+x\d+", a)), "")
W, H = (int(n) for n in (SIZE or "1920x1080").split("x"))
SMALL = W < 1900
HEAD = ["archivo", "entorno", "modulo", "pantalla", "aspecto", "tamaño", "qué se hace aquí", "estado"]


def all_rounds() -> int:
    """Cada vuelta en su propio proceso: el tema se elige al abrir PhootFlow."""
    bad = 0
    for theme, size in (("noche", "1920x1080"), ("dia", "1920x1080"), ("noche", "1366x768")):
        bad |= subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), *ARGS, theme, size], cwd=ROOT).returncode
    return bad


def prepare(gl: bool = False) -> str:
    """Los datos, a una carpeta de usar y tirar con una ruta que no dice nada del equipo; y una pantalla de mentira de la medida pedida."""
    os.environ["PHOOTFLOW_TEMA"] = THEME
    os.environ.pop("PHOOTFLOW_MARCO_C", None)
    pub = os.environ.get("PUBLIC") or "/Users/Shared"
    base = tempfile.mkdtemp(prefix="Fotos ", dir=pub if os.path.isdir(pub) else None)
    os.environ["TEMP"] = os.environ["TMP"] = os.environ["TMPDIR"] = tempfile.tempdir = base
    sys.path.insert(0, ROOT)
    import aislar
    aislar.activate(temp=True)
    with open(os.path.join(base, "pantalla.json"), "w") as f:
        json.dump({"screens": [{"name": "una", "x": 0, "y": 0, "width": W, "height": H, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}, f)
    os.chdir(base)                                       # el nombre no admite los dos puntos de «C:»
    if gl:                                               # vistas 3D: la ventana de verdad, sin enseñarla
        os.environ.update(QT_QPA_PLATFORM="windows" if sys.platform == "win32" else "cocoa", QT_ENABLE_HIGHDPI_SCALING="0", QT_SCALE_FACTOR="1")
    else:
        os.environ["QT_QPA_PLATFORM"] = "offscreen:configfile=pantalla.json"
    __import__("tests._qt_env")                          # las letras de Windows
    from PySide6 import QtWidgets

    class Menu(QtWidgets.QMenu):
        """`QMenu.exec` no se deja cambiar: los menús del programa se hacen con esta, que se deja fotografiar."""
        on = staticmethod(lambda m, *_a: None)

        def exec(self, *a):
            return Menu.on(self, *a)

        exec_ = popup = exec
    QtWidgets.QMenu = Menu

    def keep(owner):
        """Los submenús que Qt hace por su cuenta (`addMenu("Capa")`) también, o el programa no los encuentra."""
        add = owner.addMenu

        def add_menu(self, *a):
            if a and isinstance(a[-1], str):
                m = Menu(a[-1], self)
                if len(a) > 1:
                    m.setIcon(a[0])
                add(self, m)
                return m
            return add(self, *a)
        owner.addMenu = add_menu
    keep(QtWidgets.QMenuBar)
    keep(Menu.__mro__[1])
    return base


def pump(s: float = .15) -> None:
    from PySide6.QtCore import QCoreApplication
    end = time.time() + s
    while time.time() < end:
        QCoreApplication.processEvents()
        time.sleep(.004)


class Camera:
    def __init__(self, recipe, dest: str, tmp: str):
        self.recipe, self.dest, self.tmp = recipe, dest, tmp
        self.n, self.rows, self.on_top, self.want, self.trouble = 0, [], [], None, []

    # ------------------------------------------------ la ventana
    def start(self, environment: str = "PF-PHO"):
        import app as A
        import entitlements as EN
        import graphics_fonts
        import settings_link as SL
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = os.path.join(self.tmp, "datos")
        A.Main.load_models = lambda s: None
        A.Main.check_update = lambda s, manual: None
        qt = A.make_app()
        graphics_fonts.load()
        from PySide6.QtGui import QFont, QFontDatabase
        for fam in ("Segoe UI", "Helvetica Neue"):       # sin pantalla no hay letra del sistema: se pone la que daría
            if fam in QFontDatabase.families():
                qt.setFont(QFont(fam, 9))
                break
        self._quiet()
        A.Shell.remember_start = False
        sh = self.sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh._rights_timer.stop()                          # a los 10 minutos relee la licencia, y aquí no hay: solo quedan los 3D y se iba a RENDER
        sh.apply_rights()
        sh.resize(W, H)
        self._unseen(sh)
        sh.show()
        sh.frame_c.set_on(True)
        sh.frame_c.set_environment(environment)
        pump(.6)
        return sh

    def _unseen(self, w) -> None:
        if getattr(self.recipe, "GL", False):
            from PySide6.QtCore import Qt
            w.setAttribute(Qt.WA_DontShowOnScreen, True)

    # ------------------------------------------------ guardar
    def skip(self) -> None:
        self.n += 1

    def save(self, name: str, what: str, main: bool = False) -> None:
        self.n += 1
        if SMALL and not main:
            return
        from PySide6.QtCore import QPoint, QRect, Qt
        from PySide6.QtGui import QColor, QPainter, QPen
        from PySide6.QtWidgets import QApplication, QMenu
        import theme as T
        pump(.35)
        pm = self.sh.grab()
        loose = [(w, None) for w in QApplication.topLevelWidgets()
                 if w.isVisible() and w is not self.sh and w.width() > 60 and w.height() > 40 and w not in [x for x, _ in self.on_top]]
        p = QPainter(pm)
        for w, at in [*self.on_top, *loose]:
            if at is None:
                q = self.sh.mapFromGlobal(w.pos())
                at = QPoint(max(0, min(q.x(), W - w.width())), max(0, min(q.y(), H - w.height())))
            framed = not isinstance(w, QMenu) and not w.windowFlags() & Qt.FramelessWindowHint and w.windowType() in (Qt.Window, Qt.Dialog)
            if w.width() >= W - 40 and w.height() >= H - 60:     # una que ocupa la pantalla
                framed, at = False, QPoint(0, 0)
                p.fillRect(pm.rect(), QColor(T.SURFACE))
            if framed:
                p.fillRect(pm.rect(), QColor(0, 0, 0, 70))
            if w.width() > W or w.height() + (30 if framed else 0) > H:
                self.trouble.append(f"{name}: no cabe ({w.width()}x{w.height()})")
            p.drawPixmap(at, w.grab())
            if framed:                                   # la barra de título la pone el sistema: aquí se dibuja para que se lea
                bar = QRect(at.x(), at.y() - 30, w.width(), 30)
                p.fillRect(bar, QColor(T.SURFACE_3))
                p.setPen(QColor(T.TEXT))
                p.drawText(bar.adjusted(12, 0, -40, 0), Qt.AlignVCenter, w.windowTitle())
                p.drawText(bar.adjusted(0, 0, -14, 0), Qt.AlignVCenter | Qt.AlignRight, "✕")
                p.setPen(QPen(QColor(128, 128, 140, 120)))
                p.drawRect(QRect(at, w.size()))
        p.end()
        f = f"{self.n:02d}_{name}_{THEME}{'_1366' if SMALL else ''}.png"
        pm.save(os.path.join(self.dest, f))
        self.rows.append([f, self.recipe.ENVIRONMENT, self.recipe.MODULE, name.replace("_", " "), THEME, SIZE, what, "cerrada"])
        print(f, flush=True)

    # ------------------------------------------------ lo que se abre encima
    def over(self, name: str, what: str, fn, main: bool = False, inside=None, wait: float = .6) -> None:
        self.want, self.inside, self.wait = (name, what, main), inside, wait
        try:
            fn()
        except Exception:
            traceback.print_exc()
        pump(.1)
        if self.want is not None:
            from PySide6.QtWidgets import QApplication, QDialog
            loose = [w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible() and w is not self.sh]
            if loose:                                    # una ventana que no espera respuesta
                self._shoot(loose[-1])
                loose[-1].close()
            else:
                self.trouble.append(f"{name}: no se abrió")
                self.want = None
                self.n += 1

    def pop(self, name: str, what: str, which: str, main: bool = False) -> None:
        self.sh.frame_c.open_pop(which)
        pump(.6)
        self.save(name, what, main)
        self.sh.frame_c.close_pop()

    def _shoot(self, d) -> None:
        from PySide6.QtCore import QPoint
        pump(self.wait)
        if self.want and self.inside:
            self.inside(d)
            pump(.2)
        self.on_top = [(d, QPoint((W - d.width()) // 2, max(30, (H - d.height() + 30) // 2)))]
        if self.want:
            want, self.want = self.want, None
            self.save(*want)
        self.on_top = []

    def _quiet(self) -> None:
        """Lo que espera a una persona se fotografía y se cancela; nada llega al navegador, al Explorador ni a otra aplicación."""
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMenu, QMessageBox

        def dialog(d, *_a):
            self._unseen(d)
            d.show()
            self._shoot(d)
            d.reject()
            d.hide()
            return 0

        def menu(m, at=None, *_a):
            m.aboutToShow.emit()
            m.ensurePolished()
            m.adjustSize()
            q = self.sh.mapFromGlobal(at) if isinstance(at, QPoint) else QPoint(W // 2, H // 2)
            self.on_top = [(m, QPoint(max(8, min(q.x(), W - m.width() - 8)), max(8, min(q.y(), H - m.height() - 8))))]
            if self.want:
                want, self.want = self.want, None
                self.save(*want)
            self.on_top = []

        QDialog.exec, QMessageBox.exec, QMenu.on = dialog, dialog, menu
        for n in ("information", "warning", "question", "critical"):
            def say(_parent, title, text, *_a, n=n, **_k):
                buttons = QMessageBox.Yes | QMessageBox.No if n == "question" else QMessageBox.Ok
                box = QMessageBox({"question": QMessageBox.Question, "information": QMessageBox.Information}.get(n, QMessageBox.Warning), title, text, _a[0] if _a else buttons, self.sh)
                if len(_a) > 1:                          # el que pulsa Intro
                    box.setDefaultButton(_a[1])
                dialog(box)
                return QMessageBox.Cancel
            setattr(QMessageBox, n, staticmethod(say))
        for n in ("getOpenFileName", "getSaveFileName"):
            setattr(QFileDialog, n, staticmethod(lambda *a, **k: ("", "")))
        QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
        for n, v in (("getText", ("", False)), ("getInt", (0, False)), ("getDouble", (0.0, False)), ("getMultiLineText", ("", False))):
            setattr(QInputDialog, n, staticmethod(lambda *a, v=v, **k: v))

        def get_item(parent, title, label, items, current=0, editable=True, *_a, **_k):
            d = QInputDialog(self.sh)                    # la pregunta de verdad, con su lista
            d.setWindowTitle(title)
            d.setLabelText(label)
            d.setComboBoxItems(list(items))
            d.setComboBoxEditable(editable)
            d.setTextValue(list(items)[current] if items else "")
            dialog(d)
            return "", False
        QInputDialog.getItem = staticmethod(get_item)
        QDesktopServices.openUrl = staticmethod(lambda *a: False)
        os.startfile = lambda *a, **k: None
        import webbrowser
        webbrowser.open = lambda *a, **k: False

    # ------------------------------------------------ la lista
    def index(self) -> None:
        p, old = os.path.join(self.dest, "indice.csv"), []
        if os.path.exists(p):
            with open(p, encoding="utf-8-sig", newline="") as f:
                old = list(csv.reader(f, delimiter=";"))[1:]
        rows = [r for r in old if r and (r[4], r[5]) != (THEME, SIZE) and os.path.exists(os.path.join(self.dest, r[0]))] + self.rows
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f, delimiter=";").writerows([HEAD, *sorted(rows)])


def main() -> int:
    names = [a for a in ARGS if a not in ("noche", "dia") and not re.fullmatch(r"\d+x\d+", a) and "=" not in a]
    if not names:
        print(__doc__)
        return 2
    if not THEME or not SIZE:
        return all_rounds()
    with open(os.path.join(ROOT, "tools", "capturas_recetas", names[0] + ".py"), encoding="utf-8") as f:
        gl = re.search(r"^GL = True", f.read(), re.M) is not None
    tmp = prepare(gl)
    recipe = importlib.import_module("tools.capturas_recetas." + names[0])
    dest = next((a.split("=", 1)[1] for a in ARGS if a.startswith("carpeta=")), os.path.join(ROOT + " Capturas", recipe.ENVIRONMENT, recipe.MODULE))
    os.makedirs(dest, exist_ok=True)
    faulthandler.enable()
    faulthandler.dump_traceback_later(getattr(recipe, "LIMIT", 420), exit=True)
    c, t, bad = Camera(recipe, dest, tmp), time.time(), 0
    try:
        recipe.run(c)
    except BaseException:
        traceback.print_exc()
        bad = 1
    c.index()
    for x in c.trouble:
        print("  OJO", x)
    print(f"{len(c.rows)} capturas en {time.time() - t:.0f} s")
    sys.stdout.flush()
    os.chdir(ROOT)
    shutil.rmtree(tmp, ignore_errors=True)               # la que ha creado este mismo proceso
    os._exit(bad)


if __name__ == "__main__":
    sys.exit(main())
