"""Todas las pantallas de un espacio de Graphic Design o Style, de noche y de día, con la ventana entera y contenido inventado.

    python tools/capturas_espacios.py <carpeta> <espacio> [1920x1080] [noche|dia] [gl] [página,página…]

Abre el espacio vacío, hace un trabajo de ejemplo (`tools/capturas_ejemplos.py`), fotografía cada página y pulsa sus botones: lo que se abre
(menús, ventanas, preguntas) se fotografía encima y se cancela. A 1366, solo las páginas. Deja `NN_pantalla_<aspecto>.png` y las apunta en
`indice.csv`. Los datos van a una carpeta de usar y tirar y nada sale a internet."""
import csv
import faulthandler
import json
import os
import re
import shutil
import sys
import tempfile
import time
import traceback

ARGS = sys.argv[1:]
THEME = "dia" if "dia" in ARGS else "noche"
os.environ["PHOOTFLOW_TEMA"] = THEME
SIZE = next((a for a in ARGS if re.fullmatch(r"\d+x\d+", a)), "1920x1080")
W, H = map(int, SIZE.split("x"))
SMALL = W < 1900
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
_f = os.path.join(tempfile.mkdtemp(), "pantalla.json")
with open(_f, "w") as f:
    json.dump({"screens": [{"name": "una", "x": 0, "y": 0, "width": W, "height": H, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}, f)
os.chdir(os.path.dirname(_f))                       # el nombre no admite los dos puntos de «C:»
GL = "gl" in ARGS                                  # con la tarjeta gráfica (vistas 3D): plataforma de Windows, sin enseñar la ventana
os.environ["QT_QPA_PLATFORM"] = ("windows" if sys.platform == "win32" else "cocoa") if GL else "offscreen:configfile=pantalla.json"
if GL:
    os.environ.update(QT_ENABLE_HIGHDPI_SCALING="0", QT_SCALE_FACTOR="1")
import tests._qt_env  # noqa: E402,F401
import numpy as np  # noqa: E402
from PySide6.QtCore import QCoreApplication, QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QDesktopServices, QImage, QPainter, QPen, QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QColorDialog, QDialog, QFileDialog, QInputDialog, QMenu, QMessageBox, QWidget  # noqa: E402

import theme as T  # noqa: E402

ENV = {"jewelry": "Style"}
SKIP = re.compile(r"deshacer|rehacer|eliminar est|^‹|^›|carpeta|navegador|enviar|publicar|compartir en|exportar plancha|cuerpo|modelo 3d|postura", re.I)


def pump(s: float = .15) -> None:
    end = time.time() + s
    while time.time() < end:
        QCoreApplication.processEvents()
        time.sleep(.004)


def _array(im: QImage) -> np.ndarray:
    return np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine() // 4, 4)[:, :im.width()].copy()


class Shots:
    def __init__(self, dest: str, space: str, title: str):
        self.dest, self.space, self.title, self.n, self.rows, self.seen, self.where = dest, space, title, 0, [], set(), ""
        self.end = time.time() + 900
        self.state, self.last = "cerrada", None

    def grab(self) -> QPixmap:
        """La ventana. Lo que una vista 3D pinta encima de su escena (asas, medidas) no sale en `grab`: se pone aparte, con lo que flota."""
        pm = self.sh.grab()
        if GL:
            from PySide6.QtOpenGLWidgets import QOpenGLWidget
            for w in self.sh.findChildren(QOpenGLWidget):
                if not w.isVisible():
                    continue
                at, k = w.mapTo(self.sh, QPoint(0, 0)), pm.devicePixelRatio()
                own, top = (_array(x.convertToFormat(QImage.Format_RGB32)) for x in (w.grab().toImage(), w.grabFramebuffer()))
                x, y = round(at.x() * k), round(at.y() * k)
                im = pm.toImage().convertToFormat(QImage.Format_RGB32)
                all_ = _array(im).copy()
                here = all_[y:y + own.shape[0], x:x + own.shape[1]]
                own, top = own[:here.shape[0], :here.shape[1]], top[:here.shape[0], :here.shape[1]]
                free = (here == own).all(axis=2)                                              # donde no hay nada de la ventana por encima…
                for c in w.children():
                    if isinstance(c, QWidget) and c.isVisible():                              # …ni nada que flote en la propia vista
                        g = c.geometry()
                        free[max(0, round(g.y() * k)):round((g.y() + g.height()) * k), max(0, round(g.x() * k)):round((g.x() + g.width()) * k)] = False
                here[free] = top[free]
                im = QImage(all_.tobytes(), all_.shape[1], all_.shape[0], all_.shape[1] * 4, QImage.Format_RGB32).copy()
                im.setDevicePixelRatio(k)
                pm = QPixmap.fromImage(im)
        return pm

    def save(self, name: str, what: str, over=None) -> None:
        self.n += 1
        pm = self.grab()
        if over is not None:
            w, at = over
            p = QPainter(pm)
            if not isinstance(w, QMenu):
                p.fillRect(pm.rect(), QColor(0, 0, 0, 70))
                bar = QRect(at.x(), at.y() - 30, w.width(), 30)      # la barra de título la pone Windows: aquí se dibuja para que se lea
                p.fillRect(bar, QColor(T.SURFACE_3))
                p.setPen(QColor(T.TEXT))
                p.drawText(bar.adjusted(12, 0, -40, 0), Qt.AlignVCenter, w.windowTitle())
                p.drawText(bar.adjusted(0, 0, -14, 0), Qt.AlignVCenter | Qt.AlignRight, "✕")
            p.drawPixmap(at, w.grab())
            p.setPen(QPen(QColor(128, 128, 140, 120)))
            p.drawRect(QRect(at, w.size()))
            p.end()
        slug = re.sub(r"[^0-9a-záéíóúñü]+", "_", name.lower()).strip("_")[:40]
        file = f"{self.n:02d}_{slug}_{THEME}{'_1366' if SMALL else ''}.png"
        pm.save(os.path.join(self.dest, file))
        self.rows.append([file, ENV.get(self.space, "Graphic Design"), self.title, name, THEME, SIZE, what, self.state])
        print(file, flush=True)

    def dialog(self, d) -> int:
        """En lugar de `exec`: se enseña, se fotografía encima de la ventana y se cancela."""
        text = d.text() if isinstance(d, QMessageBox) else ""
        key = (type(d).__name__, d.windowTitle(), re.sub(r"«.*?»|\d+", "", text)[:60])
        if key not in self.seen and not SMALL:
            self.seen.add(key)
            d.setAttribute(Qt.WA_DontShowOnScreen, True)
            d.show()
            pump(.4)
            at = QPoint(max(0, (self.sh.width() - d.width()) // 2), max(30, (self.sh.height() - d.height()) // 2))
            self.save(f"ventana {text or d.windowTitle()}"[:46], f"Se abre desde «{self.where}». {text}".strip(), (d, at))
            d.hide()
        return 0

    def menu(self, b, m: QMenu) -> None:
        key = ("menú", self.name(b))
        if key in self.seen or SMALL:
            return
        self.seen.add(key)
        m.aboutToShow.emit()
        at = b.mapTo(self.sh, QPoint(0, b.height()))
        m.setAttribute(Qt.WA_DontShowOnScreen, True)
        m.popup(b.mapToGlobal(QPoint(0, b.height())))
        pump(.2)
        at.setX(max(0, min(at.x(), self.sh.width() - m.width())))
        self.save("menú " + self.name(b), "Menú desplegado", (m, at))
        m.close()
        pump(.05)

    @staticmethod
    def name(b) -> str:
        return re.sub(r"\s+", " ", (b.text() or b.accessibleName() or b.toolTip() or type(b).__name__).replace("&", "")).strip()[:46]


def install(shots: Shots) -> None:
    QDialog.exec = lambda self, *a: shots.dialog(self)
    QMessageBox.exec = lambda self, *a: (shots.dialog(self), QMessageBox.Cancel)[1]

    def box(icon):
        def fn(parent, title, text, *_a, **_k):
            d = QMessageBox(icon, title, text, QMessageBox.Yes | QMessageBox.No if icon == QMessageBox.Question else QMessageBox.Ok, parent)
            shots.dialog(d)
            return QMessageBox.No
        return staticmethod(fn)
    for n, icon in (("question", QMessageBox.Question), ("warning", QMessageBox.Warning), ("information", QMessageBox.Information),
                    ("critical", QMessageBox.Critical)):
        setattr(QMessageBox, n, box(icon))
    for n, v in (("getOpenFileName", ("", "")), ("getSaveFileName", ("", "")), ("getOpenFileNames", ([], "")), ("getExistingDirectory", "")):
        setattr(QFileDialog, n, staticmethod(lambda *a, v=v, **k: v))

    def ask(kind):
        def fn(parent, title, label, *a, **k):
            d = QInputDialog(parent)
            d.setWindowTitle(title)
            d.setLabelText(label)
            if kind == "getItem":
                d.setComboBoxItems([str(x) for x in (a[0] if a else k.get("items", []))])
            elif kind == "getText":
                d.setTextValue(k.get("text", ""))
            shots.dialog(d)
            return {"getText": ("", False), "getMultiLineText": ("", False), "getItem": ("", False)}.get(kind, (0, False))
        return staticmethod(fn)
    for n in ("getText", "getMultiLineText", "getItem", "getInt", "getDouble"):
        setattr(QInputDialog, n, ask(n))

    def color(start=None, parent=None, title="", *_a, **_k):
        d = QColorDialog(QColor(start) if start is not None else QColor("#FFFFFF"), parent if parent is not None else shots.sh)
        d.setWindowTitle(title or "Color")
        shots.dialog(d)
        return QColor()
    QColorDialog.getColor = staticmethod(color)
    QDesktopServices.openUrl = staticmethod(lambda *_a: False)
    import webbrowser
    webbrowser.open = lambda *a, **k: False
    if hasattr(os, "startfile"):
        os.startfile = lambda *a, **k: None


def tame(shots: Shots) -> None:
    """Los menús que el espacio abre él mismo (`QMenu(…).exec`): cambiar `QMenu.exec` no vale, PySide llama al suyo y se queda esperando."""
    class Menu(QMenu):
        def exec(self, *_a, **_k):
            if shots.last is not None:
                shots.menu(shots.last, self)
    for name, m in list(sys.modules.items()):
        if name.split(".")[0] in (shots.space, shots.space + "_studio") and getattr(m, "QMenu", None) is QMenu:
            m.QMenu = Menu


def press(shots: Shots, v, page: str) -> None:
    """Los botones de la página: cada menú y cada ventana que abran."""
    tame(shots)
    if getattr(v.frame.pages.currentWidget(), "lends", lambda: False)():      # son las herramientas de Vector: se pulsan en lo suyo
        return
    for b in [b for b in v.findChildren(QAbstractButton) if b.isVisible() and b.isEnabled()]:
        if time.time() > shots.end:
            print("SIN TIEMPO en", page, flush=True)
            return
        try:
            n = shots.name(b)
            if not b.isVisible() or ("b", n) in shots.seen or type(b).__name__ == "Step":
                continue
            m = b.menu() if hasattr(b, "menu") else None
            if m is not None:
                shots.menu(b, m)
                continue
            if SKIP.search(n) or b.isCheckable():
                continue
            shots.seen.add(("b", n))
            shots.where = n
            steps = len(getattr(getattr(v, "hist", None), "undo_stack", ()))
            shots.last = b
            QTest.mouseClick(b, Qt.LeftButton)
            pump(.08)
            while len(getattr(getattr(v, "hist", None), "undo_stack", ())) > steps:
                v.undo()
            if v.frame.current() != page or not v.isVisible():
                shots.sh.switch("ws:" + shots.space)
                v.frame.go(page)
                pump(.1)
        except RuntimeError:                              # la página se ha rehecho al pulsar
            continue
        except Exception:
            traceback.print_exc()


def main() -> None:
    import app as A
    import entitlements as EN
    import settings_link as SL
    import tools.capturas_ejemplos as CE
    dest, space = ARGS[0], ARGS[1]
    only = next((a.split(",") for a in ARGS[2:] if a not in ("noche", "dia", "gl") and not re.fullmatch(r"\d+x\d+", a)), None)
    os.makedirs(dest, exist_ok=True)
    faulthandler.dump_traceback_later(1000, exit=True)
    base = os.environ.get("PUBLIC") or tempfile.gettempdir()      # una ruta sin el nombre de nadie: alguna página la enseña
    tmp = tempfile.mkdtemp(prefix="PhootFlow-", dir=base)
    try:
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = os.path.join(tmp, "PhootFlow")
        A.Main.load_models = lambda self: None
        A.Main.check_update = lambda self, manual: None
        A.Shell.remember_start = False
        A.make_app()
        import shell_spaces as SPACES
        from workspaces import registry as R
        shots = Shots(dest, space, SPACES.nice_name(R.get(space)))
        install(shots)
        sh = shots.sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh.apply_rights()
        if GL:
            sh.setAttribute(Qt.WA_DontShowOnScreen, True)
        sh.resize(W, H)
        sh.show()
        sh.frame_c.set_on(True)
        sh.switch("ws:" + space)
        pump(.8)
        v = next(x for k, x in sh._ws_views().items() if space in k)
        if only is None:
            pump(2)                                          # el carril termina de entrar
            shots.save("vacío", "Así se ve la primera vez, sin nada hecho")
        CE.MAKE[space](sh, v, A.CFG_DIR, tmp)
        pump(1)
        for k in only or [k for k in v.frame.keys() if not v.frame.is_locked(k)]:
            v.frame.go(k)
            CE.PAGE.get((space, k), lambda _v: None)(v)
            pump(1.2)
            shots.save(CE.title(v, k), CE.WHAT.get((space, k), "Página del espacio"))
            if not SMALL:
                press(shots, v, k)
                for name, what, fn in CE.MORE.get((space, k), ()):
                    v.frame.go(k)
                    shots.where = name
                    fn(v)
                    pump(.8)
                    shots.save(name, what)
                    press(shots, v, k)
        path = os.path.join(dest, "indice.csv")
        old = []
        if os.path.exists(path):
            with open(path, encoding="utf-8", newline="") as f:
                old = [r for r in csv.reader(f, delimiter=";")][1:]
        mine = {r[0] for r in shots.rows}
        old = [r for r in old if r and r[0] not in mine and os.path.exists(os.path.join(dest, r[0])) and (only or (r[4], r[5]) != (THEME, SIZE))]
        with open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["archivo", "entorno", "modulo", "pantalla", "aspecto", "tamaño", "qué se hace aquí", "estado"])
            w.writerows(sorted(old + shots.rows))
    except Exception:
        traceback.print_exc()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        sys.stdout.flush()
        import aislar

        aislar._finish()                  # si no, deja su carpeta temporal
        os._exit(0)


if __name__ == "__main__":
    main()
