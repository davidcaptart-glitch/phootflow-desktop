"""Pulsa de verdad todo lo que hay en un espacio, dentro de la ventana de PhootFlow y con un trabajo ya hecho, y lo apunta.

    python tools/recorrido_botones.py <carpeta> portrait|celebration|sports|product|realestate|nightlife|food|live [1366x768] [aceptar] [superficies] [dia] [solo=<apartado>]

El trabajo sale del recorrido de pruebas de cada espacio (fotos dibujadas, Drive simulado). En cada apartado se pulsa cada botón, casilla, lista
desplegable y entrada de menú. Sin «aceptar», todo diálogo que se abre se cancela, y entonces el trabajo no puede cambiar. Con «aceptar» se
rellenan y se aceptan, y después se deshace. Queda `<espacio>_<tamaño>.json` con lo que hizo cada uno, los errores, lo que no hizo nada, lo que no
cabe y los iconos sin nombre, y una captura por apartado y por diálogo."""
import faulthandler
import json
import os
import re
import shutil
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import aislar  # noqa: E402

aislar.activate(temp=True)
if "dia" in sys.argv:
    os.environ["PHOOTFLOW_TEMA"] = "dia"                      # antes de cargar `theme`
SIZE = next((x for x in sys.argv[3:] if x[0].isdigit()), "1366x768")
W, H = (int(n) for n in SIZE.split("x"))
_f = os.path.join(tempfile.mkdtemp(), "pantalla.json")
with open(_f, "w") as _fh:
    json.dump({"screens": [{"name": "una", "x": 0, "y": 0, "width": W, "height": H, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]}, _fh)
os.chdir(os.path.dirname(_f))
os.environ["QT_QPA_PLATFORM"] = "offscreen:configfile=pantalla.json"
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QCoreApplication, QItemSelectionModel, QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractScrollArea, QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDialog,  # noqa: E402
                               QFileDialog, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QProgressDialog, QTableView, QTabBar, QWidget)
import PySide6.QtWidgets as _QW  # noqa: E402


class Menu(QMenu):
    """`QMenu.exec` no se deja cambiar (es a la vez de clase y de objeto): los menús del programa se hacen con esta."""
    on = staticmethod(lambda m: None)

    def exec(self, *_a):
        self.aboutToShow.emit()                 # como el de verdad: ahí se apaga lo que no toca
        return Menu.on(self)

    exec_ = popup = exec


_QW.QMenu = Menu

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
keep(_QW.QMenuBar)
keep(Menu.__mro__[1])

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
ACCEPT = "aceptar" in sys.argv
ONLY = next((x[5:] for x in sys.argv if x.startswith("solo=")), "")
WS = {"realestate": "real-estate"}
FOOD = ["overview", "amount", "clean", "background", "crops", "deliver"]


def pump(s: float = .1) -> None:
    t = time.time() + s
    while time.time() < t:
        QCoreApplication.processEvents()
        time.sleep(.003)


def seed(space: str) -> tuple:
    """Hace el recorrido de pruebas del espacio y se queda con su carpeta: (carpeta de datos, Drive simulado)."""
    import importlib
    m = importlib.import_module(f"tests.test_{space}_recorrido")
    t = m.Recorrido("test_whole_job" if space == "realestate" else "test_copias" if space == "sports" else "test_recorrido")
    real, shutil.rmtree = shutil.rmtree, lambda *a, **k: None
    try:
        t.setUp()
        (t.full if hasattr(t, "full") else getattr(t, t._testMethodName))()
        if hasattr(t, "close"):
            t.close()
    finally:
        shutil.rmtree = real
    return t.cfg, getattr(t, "drive", None)


class Walk:
    def __init__(self, dest: str, space: str):
        self.dest, self.space, self.rows, self.now, self.page = dest, space, [], None, ""
        self.shots, self.choice = set(), None

    # ------------------------------------------------ lo que se abre
    def shot(self, w: QWidget, name: str) -> str:
        f = f"{self.space}_{SIZE}_{re.sub('[^0-9a-záéíóúñA-Z]+', '_', name)[:70]}.png"
        if f not in self.shots:
            self.shots.add(f)
            w.grab().save(os.path.join(self.dest, f))
        return f

    def note(self, kind: str, text: str) -> None:
        if self.now is not None:
            self.now["did"].append(f"{kind}: {text}"[:300])

    def install(self) -> None:
        me = self

        def dlg(d, *_a):
            d.show()
            pump(.12)
            t = d.windowTitle() or type(d).__name__
            me.note("diálogo", t)
            me.shot(d, f"{me.page}_dialogo_{t}")
            bad = me.layout(d)
            if bad and me.now is not None:
                me.now["layout"] = bad
            r = 0
            if ACCEPT:
                for e in d.findChildren(QLineEdit):
                    if e.isVisible() and e.isEnabled() and not e.text() and e.objectName() != "qt_spinbox_lineedit":
                        e.setText("Prueba larga de nombre y apellidos")
                d.accept()
                pump(.05)
                r = int(not d.isVisible())
            else:
                d.reject()
            d.hide()
            return r

        def box(d, *_a):
            me.note("pregunta", d.text())
            me.shot(d, f"{me.page}_pregunta_{d.text()[:30]}") if d.show() is None and pump(.05) is None else None
            d.hide()
            bs = d.buttons()
            pick = [b for b in bs if d.buttonRole(b) in ((QMessageBox.AcceptRole, QMessageBox.YesRole, QMessageBox.DestructiveRole) if ACCEPT
                                                        else (QMessageBox.RejectRole, QMessageBox.NoRole))]
            if pick:
                pick[0].click()
                return d.standardButton(pick[0])
            return QMessageBox.Cancel

        def menu(m, *_a):
            acts = [a for a in m.actions() if not a.isSeparator() and a.isVisible()]
            flat = [x for a in acts for x in ([y for y in a.menu().actions() if not y.isSeparator()] if a.menu() and a.isEnabled() else [a])]
            me.found = [(a.text(), a.isEnabled()) for a in flat]
            me.note("menú", " | ".join(a.text() + ("" if a.isEnabled() else " (apagado)") for a in flat))
            if me.choice is not None and me.choice < len(flat) and flat[me.choice].isEnabled():
                a = flat[me.choice]
                a.trigger()
                return a
            return None

        QDialog.exec, QMessageBox.exec, Menu.on = dlg, box, menu
        for n in ("question", "warning", "information", "critical", "about"):
            setattr(QMessageBox, n, staticmethod(lambda *a, n=n, **k: (me.note("aviso", str(a[2] if len(a) > 2 else "")), QMessageBox.Yes if ACCEPT else QMessageBox.Cancel)[1]))
        box_dir = tempfile.mkdtemp()
        for n in ("getOpenFileName", "getSaveFileName"):
            setattr(QFileDialog, n, staticmethod(lambda *a, n=n, **k: (me.note("archivo", str(a[1] if len(a) > 1 else n)),
                                                                     (me.save_name(box_dir, a), "") if ACCEPT and "Save" in n else ("", ""))[1]))
        from PIL import Image
        pics = [os.path.join(tempfile.mkdtemp(), f"referencia {i}.jpg") for i in (1, 2)]
        for i, p in enumerate(pics):
            Image.new("RGB", (600, 400 + 100 * i), (180, 120 + 40 * i, 90)).save(p)
        QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: (me.note("archivos", str(a[1] if len(a) > 1 else "")), (pics if ACCEPT else [], ""))[1])
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: (me.note("carpeta", str(a[1] if len(a) > 1 else "")), box_dir if ACCEPT else "")[1])
        for n, v in (("getText", lambda a: ("Prueba", True)), ("getMultiLineText", lambda a: ("Prueba", True)), ("getItem", lambda a: (a[3][0] if a[3] else "", True)),
                     ("getInt", lambda a: (1, True)), ("getDouble", lambda a: (1.0, True))):
            no = {"getInt": (0, False), "getDouble": (0.0, False)}.get(n, ("", False))
            setattr(QInputDialog, n, staticmethod(lambda *a, v=v, no=no, **k: (me.note("pregunta", str(a[2] if len(a) > 2 else "")), v(a) if ACCEPT else no)[1]))

        def hook(tp, e, tb):
            me.note("ERROR", "".join(traceback.format_exception(tp, e, tb))[-280:])
            traceback.print_exception(tp, e, tb)
        sys.excepthook = hook

    @staticmethod
    def save_name(d: str, a) -> str:
        return os.path.join(d, os.path.basename(str(a[2] if len(a) > 2 and a[2] else "salida")) or "salida")

    # ------------------------------------------------ lo que se ve
    def layout(self, root: QWidget) -> list:
        """Lo cortado, lo que se sale, lo que se pisa y los iconos sin nombre."""
        out, ctrls = [], []

        def area(w):
            p = w.parentWidget()
            while p is not None and p is not root:
                if isinstance(p, QAbstractScrollArea):
                    return p
                p = p.parentWidget()
            return None
        for w in root.findChildren(QWidget):
            if not w.isVisible() or w.visibleRegion().isEmpty() and area(w) is None or w.width() < 4:
                continue
            if isinstance(w, QAbstractButton):
                txt = QAbstractButton.text(w).replace("&", "")
                own = w.objectName().startswith("qt_") or w.parentWidget().__class__.__module__.startswith("PySide6") and isinstance(w.parentWidget(), (QAbstractSpinBox, QLineEdit))
                if not own and not txt.strip() and not (w.accessibleName() or w.toolTip()):
                    out.append(f"icono sin nombre: {type(w).__name__} {w.objectName()} {w.geometry().getRect()}")
                if txt and type(w).__name__ in ("QPushButton", "QCheckBox", "QRadioButton") and w.sizeHint().width() > w.width() + 3:
                    out.append(f"cortado: «{txt}» {w.width()} de {w.sizeHint().width()} px")
            elif isinstance(w, QLabel) and w.text() and w.pixmap().isNull() and not w.wordWrap() and "<" not in w.text() and w.sizeHint().width() > w.width() + 3 \
                    and "…" not in w.text():
                out.append(f"cortado: «{w.text()[:60]}» {w.width()} de {w.sizeHint().width()} px")
            elif isinstance(w, QLabel) and w.wordWrap() and w.text() and w.hasHeightForWidth() and w.heightForWidth(w.width()) > w.height() + 4:
                out.append(f"cortado en alto: «{w.text()[:60]}» {w.height()} de {w.heightForWidth(w.width())} px")
            if isinstance(w, (QAbstractButton, QComboBox, QLineEdit, QAbstractSpinBox)) and not isinstance(w.parentWidget(), (QAbstractSpinBox, QComboBox, QLineEdit)):
                ctrls.append((w, area(w), w.rect().translated(w.mapTo(root, QPoint(0, 0)))))
        for i, (a, sa, ra) in enumerate(ctrls):
            if sa is None and not root.rect().adjusted(-2, -2, 2, 2).contains(ra):
                out.append(f"se sale: {self.name(a)} {ra.getRect()}")
            if sa is not None and hasattr(sa, "horizontalScrollBar") and not isinstance(sa, QAbstractItemView):
                x = a.mapTo(sa.viewport(), QPoint(0, 0)).x() if sa.viewport().isAncestorOf(a) else 0
                if x + a.width() > sa.viewport().width() + 3:
                    out.append(f"se sale por la derecha: {self.name(a)}")
            for b, sb, rb in ctrls[i + 1:]:
                if sa is sb and not a.isAncestorOf(b) and not b.isAncestorOf(a):
                    x = ra.intersected(rb)
                    if x.width() > 3 and x.height() > 3:
                        out.append(f"se pisan: {self.name(a)} y {self.name(b)}")
        return sorted(set(out))

    @staticmethod
    def name(w) -> str:
        t = QAbstractButton.text(w).replace("&", "") if isinstance(w, QAbstractButton) else w.text().replace("&", "") if callable(getattr(w, "text", None)) and not isinstance(w, QLineEdit) else ""
        if isinstance(w, QComboBox):
            t = f"[{w.currentText()}]"
        return f"{t or w.accessibleName() or w.toolTip()[:50] or w.objectName() or type(w).__name__}"

    # ------------------------------------------------ pulsar
    def doc(self) -> str:
        d = getattr(self.v, "doc", None)
        if not isinstance(d, dict):
            return ""
        d = {k: x for k, x in d.items() if k not in ("modified", "updated", "last_page", "ui", "log", "history")}
        if isinstance(d.get("privacy"), dict):
            d["privacy"] = {k: x for k, x in d["privacy"].items() if k != "log"}
        return json.dumps(d, sort_keys=True, default=str, ensure_ascii=False)

    def look(self) -> bytes:
        """Solo el espacio y sin foco: la mascota se mueve sola y el botón pulsado se queda marcado, y con eso todo parecía responder."""
        f = QApplication.focusWidget()
        if f is not None:
            f.clearFocus()
            pump(.02)
        im = self.v.grab().toImage()
        return bytes(im.constBits())

    def idle(self, secs: float = 60) -> None:
        end = time.time() + secs
        while time.time() < end:
            pump(.03)
            busy = [x for x in vars(self.v).values() if hasattr(x, "isRunning") and callable(x.isRunning)]
            try:
                if not any(x.isRunning() for x in busy) and not any(isinstance(w, QProgressDialog) and w.isVisible() for w in QApplication.topLevelWidgets()):
                    return
            except RuntimeError:
                return
        self.note("ERROR", "sigue trabajando al minuto")

    def controls(self) -> list:
        root = self.sh
        top = getattr(getattr(self.v, "mc", None), "top", None)      # sin segunda barra, el menú de los trabajos va arriba, junto al nombre
        out = []
        for w in root.findChildren(QWidget):
            if not w.isVisible() or w.width() < 6:
                continue
            if isinstance(w, QAbstractButton) and not w.objectName().startswith("qt_") and not isinstance(w.parentWidget(), (QLineEdit, QAbstractSpinBox)) or isinstance(w, QComboBox):
                if self.v.isAncestorOf(w) or top is not None and top.isAncestorOf(w):
                    out.append(w)
        return out

    def surfaces(self) -> list:
        """Lo que se toca con el ratón y no es un botón: miniaturas, planos, guías… (dos de cada clase, las que hacen algo al tocarlas)."""
        out, n = [], {}
        for w in self.v.findChildren(QWidget):
            t = type(w)
            if not w.isVisible() or w.visibleRegion().isEmpty() or isinstance(w, (QAbstractButton, QAbstractItemView)) or not t.__module__.startswith(self.v.__class__.__module__.split(".")[0] + "."):
                continue
            if any(k in t.__dict__ for k in ("mousePressEvent", "mouseReleaseEvent", "mouseDoubleClickEvent")) and n.get(t, 0) < 2:
                n[t] = n.get(t, 0) + 1
                out.append((w, n[t]))
        return out

    def touch(self, w, how: str) -> None:
        if how == "arrastrar":
            a, b = QPoint(w.width() // 3, w.height() // 3), QPoint(w.width() * 2 // 3, w.height() * 2 // 3)
            QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, a)
            for i in range(1, 6):
                QTest.mouseMove(w, a + (b - a) * i / 5)
                pump(.01)
            QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, b)
        elif how == "doble clic":
            QTest.mouseDClick(w, Qt.LeftButton, Qt.NoModifier, w.rect().center())
        else:
            x, y = (float(k) for k in how.split()[1:])
            QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, QPoint(int(w.width() * x), int(w.height() * y)))

    def press(self, w, kind: str, choice=None) -> dict:
        nm = self.name(w)
        row = self.now = {"page": self.page, "control": nm, "kind": kind, "did": []}
        self.rows.append(row)
        self.choice, self.found, t0 = choice, [], time.time()
        before, look, opened = self.doc(), self.look(), len(aislar.OPENED)
        tops = {id(x) for x in QApplication.topLevelWidgets() if x.isVisible()}
        try:
            if kind == "superficie":
                row["control"] = f"{type(w).__name__} · {choice}"
                self.choice = None
                self.touch(w, choice)
            elif kind == "lista":
                n = w.count()
                if not n:
                    row["did"].append("lista vacía")
                    return row
                was = w.currentIndex()
                w.setCurrentIndex((was + 1) % n)
                w.activated.emit(w.currentIndex())
                pump(.06)
                row["did"].append(f"{n} opciones")
            elif isinstance(w, QAbstractButton) and w.menu() is not None if hasattr(w, "menu") else False:
                w.menu().aboutToShow.emit()
                Menu.on(w.menu())
            else:
                a = w.parentWidget()
                while a is not None:
                    if hasattr(a, "ensureWidgetVisible"):
                        a.ensureWidgetVisible(w)
                        pump(.02)
                        break
                    a = a.parentWidget()
                p = w.rect().center() if not isinstance(w, QCheckBox) else QPoint(10, w.height() // 2)
                g = w.mapTo(self.sh, p)
                top = self.sh.childAt(g)
                if top is not w and not (top is not None and (w.isAncestorOf(top) or top.isAncestorOf(w))):
                    row["did"].append(f"TAPADO por {type(top).__name__} {top.objectName() if top else ''}")
                QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, p)
            pump(.05)
            self.idle()
        except RuntimeError:
            pass
        except Exception:
            row["did"].append("ERROR: " + traceback.format_exc()[-280:])
            traceback.print_exc()
        for x in QApplication.topLevelWidgets():
            if x.isVisible() and id(x) not in tops and x is not self.sh and not isinstance(x, QMenu) and type(x).__name__ != "QTipLabel":
                row["did"].append(f"ventana: {x.windowTitle() or type(x).__name__}")
                self.shot(x, f"{self.page}_ventana_{x.windowTitle() or type(x).__name__}")
                x.hide()
        row["did"] += [f"abre fuera: {os.path.basename(o)}" for o in aislar.OPENED[opened:]]
        cur = self.sh.stack.currentWidget()
        if cur is not self.v:
            row["did"].append(f"va a {type(cur).__name__}")
            self.shot(self.sh, f"{self.page}_va_a_{type(cur).__name__}")
            self.sh.switch(self.key, quiet=True)
            pump(.2)
        elif self.v.frame.current() != self.page:
            row["did"].append(f"va al apartado {self.v.frame.current()}")
        elif self.look() != look:
            row["did"].append("cambia lo que se ve")
        after = self.doc()
        if after != before:
            row["did"].append("cambia el trabajo")
            if not ACCEPT and any(x.startswith(("diálogo", "pregunta", "archivo", "carpeta")) for x in row["did"]):
                row["did"].append("OJO: cambió aunque se canceló")
            u = getattr(self.v, "undo", None)
            if callable(u):
                u()
                pump(.05)
                row["undo"] = self.doc() == before
                if not row["undo"] and self.v.doc is not None:
                    a, b = json.loads(before), json.loads(self.doc())
                    row["differs"] = [k for k in {*a, *b} if a.get(k) != b.get(k)]
        if self.space == "live":
            if self.v.s is None:                               # se ha parado el evento: se sigue
                self.v._ask = lambda *_a: True
                self.v.resume_event(self.event)
                del self.v._ask
                pump(.3)
        elif after != before and self.v.doc is not None and self.v.doc.get("id") != self.pid:
            row.pop("undo", None)                              # es otro trabajo: no hay nada que deshacer
        if self.space != "live" and (self.v.doc is None or self.v.doc.get("id") != self.pid):
            self.reopen_doc()
        self.go(self.page)
        self.unfold()
        self.now = None
        row["secs"] = round(time.time() - t0, 1)
        if os.environ.get("VER"):
            print(row["secs"], row["page"], "·", nm, "·", row["did"], flush=True)
        return row

    def reopen_doc(self) -> None:
        if self.base is not None and self.pid not in [x["id"] for x in self.store.list_projects(self.cfg)]:
            self.store.save(self.cfg, json.loads(self.base))          # se acaba de eliminar: vuelve como estaba
        for n in ("open_project", "open_event", "open_club", "open_property"):
            if callable(getattr(self.v, n, None)):
                getattr(self.v, n)(self.pid)
                break
        else:
            self.v._set_doc(self.store.load(self.v.cfg_dir, self.pid))
        pump(.3)

    def go(self, key: str) -> None:
        if self.space == "food" and key in FOOD:               # Mejorar y Entrega llevan sus pantallas dentro
            self.v.show_step(key)
            pump(.15)
            self.idle()
            return
        if self.v.frame.current() != key:
            if self.space == "live" and key in ("close", "receive"):
                (self.v.open_close if key == "close" else self.v.open_receive)()
            else:
                self.v.frame.go(key)
            pump(.08)
            self.idle()

    def page_walk(self, key: str) -> None:
        self.page = key
        self.go(key)
        pump(.3)
        self.shot(self.sh, f"apartado_{key}")
        self.rows.append({"page": key, "control": "(el apartado)", "kind": "pantalla", "did": [], "layout": self.layout(self.sh)})
        if "superficies" in sys.argv:
            return self.surface_sweep()
        done, off = set(), {}
        pages = self.v.frame.pages
        for tb in [t for t in pages.findChildren(QTabBar) if t.isVisible()]:
            for i in range(tb.count()):
                tb.setCurrentIndex(i)
                pump(.1)
                if i:
                    self.shot(self.sh, f"apartado_{key}_{tb.tabText(i)}")
                    self.rows.append({"page": key, "control": f"(pestaña {tb.tabText(i)})", "kind": "pantalla", "did": [], "layout": self.layout(self.sh)})
                self.sweep(key, done, off, tb.tabText(i))
        self.sweep(key, done, off, "")
        for (name, _c), tip in off.items():
            self.rows.append({"page": key, "control": name, "kind": "apagado", "did": [tip]})

    def unfold(self) -> None:
        """La tira y las propiedades, a la vista: al pulsar «›» se pliegan y sus botones se quedaban sin pulsar en lo que faltaba."""
        s = getattr(getattr(self.v, "frame", None), "_sides", None)
        for x in s._shown() if s is not None else ():
            if not x.fold.is_open():
                x.fold.set_open(True, remember=False)
                pump(.1)

    def pick(self, how: int) -> None:
        """Elige en las listas y tablas a la vista: nada, la primera, las dos primeras o la última (-1)."""
        for w in self.v.findChildren(QAbstractItemView):
            if w.isVisible() and w.model() is not None and not isinstance(w.parentWidget(), QComboBox) and w.model().rowCount():
                try:
                    if how == 0:
                        w.clearSelection()
                    else:
                        w.setCurrentIndex(w.model().index(0 if how > 0 else w.model().rowCount() - 1, 0))
                        for r in range(1, min(how, w.model().rowCount())):
                            w.selectionModel().select(w.model().index(r, 0), QItemSelectionModel.Select | (QItemSelectionModel.Rows if isinstance(w, QTableView) else QItemSelectionModel.Select))
                except RuntimeError:
                    pass
        pump(.05)

    def sweep(self, key: str, done: set, off: dict, tab: str) -> None:
        self.unfold()
        for how in (1, 2, -1, 0):                                  # lo que aparece o se enciende al elegir también se pulsa
            self.pick(how)
            new = [w for w in self.controls() if (self.name(w), type(w).__name__) not in done]
            new.sort(key=lambda w: isinstance(w, QComboBox))    # los filtros al final: al cambiarlos se esconde lo demás
            for w in new:
                try:
                    k = (self.name(w), type(w).__name__)
                    if k in done:
                        continue
                    if how and not w.isVisible():
                        self.pick(how)
                    if not w.isVisible():
                        continue
                    if self.done_all.get(k, 0) >= 1 and self.common(w):
                        continue
                    if how:
                        self.pick(how)
                    if not w.isEnabled():
                        off[k] = w.toolTip()[:160]
                        continue
                    off.pop(k, None)
                    done.add(k)
                    self.done_all[k] = 1
                    kind = "lista" if isinstance(w, QComboBox) else "botón"
                    self.press(w, kind)
                    menu = list(self.found)
                    for i, (_t, on) in enumerate(menu):
                        if on:
                            r = self.press(w, kind, i)
                            r["control"] += f" › {_t}"
                except RuntimeError:                            # se rehízo la página
                    pass

    def surface_sweep(self) -> None:
        self.unfold()
        self.pick(1)
        did, again = set(), 0
        while len(did) < 80:                                    # tocar abre otra vista con superficies nuevas: hasta agotarlas
            new = next(((w, t, h) for w, i in self.surfaces() for t in [(type(w).__name__, i)]
                        for h in ("clic .5 .5", "clic .2 .3", "clic .8 .7", "arrastrar", "doble clic") if (t, h) not in did), None)
            if new is None:
                if again == len(did):
                    break
                again = len(did)                                # se vuelve a entrar, por si quedó algo en la primera vista
                self.go("panel")
                self.go(self.page)
                self.pick(1)
                continue
            did.add(new[1:])
            self.press(new[0], "superficie", new[2])

    def common(self, w) -> bool:
        """Fuera de las páginas (cabecera, lados): basta una vez."""
        return not self.v.frame.pages.isAncestorOf(w)

    def run(self) -> None:
        import app as A
        A.make_app()                                           # antes de nada: si no, sin el fondo ni los botones en español
        cfg, drive = (tempfile.mkdtemp(), None) if self.space == "live" else seed(self.space)
        import entitlements as EN
        import settings_link as SL
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = cfg
        A.Main.load_models = lambda s: None
        A.Main.check_update = lambda s, manual: None
        self.install()
        A.Shell.remember_start = False
        sh = self.sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh._rights_timer.stop()                          # a los 10 minutos volvería a mirar la licencia, que aquí no hay, y saltaría a otro módulo
        sh.apply_rights()
        sh.resize(W, H)
        sh.show()
        sh.frame_c.set_on(True)
        self.key = "ws:" + WS.get(self.space, self.space)
        sh.switch(self.key, quiet=True)
        pump(1.5)
        self.v = sh.stack.currentWidget()
        if drive is not None:
            self.v.drive_factory = lambda: drive
        if self.space == "live":                              # no es un documento: es un evento que sigue llegando
            return self.live()
        import importlib
        self.store = importlib.import_module(self.space + ".store").STORE
        self.pid = max(self.store.list_projects(cfg), key=lambda x: str(x.get("modified", "")))["id"]
        self.cfg, self.base = cfg, None
        self.reopen_doc()
        pump(.5)
        self.base = json.dumps(self.v.doc)
        if self.v.doc is None:
            raise SystemExit("no se ha abierto el trabajo")
        self.all_pages()

    def live(self) -> None:
        import tools.directo_de_muestra as DM
        self.pid = self.base = None
        self.root = tempfile.mkdtemp()
        DM.start(self.v, self.root)
        self.event = dict(self.v.info, folder=self.v.folder)
        self.all_pages()
        for key, op in (("close", self.v.open_close), ("receive", self.v.open_receive)):
            if not ONLY or key == ONLY:
                op()
                DM.wait(lambda: key != "close" or self.v.close_page.plan is not None and self.v.close_page.job is None)
                self.page_walk(key)
                self.save()

    def all_pages(self) -> None:
        self.done_all = {}
        fr = self.v.frame
        keys = [k for k in fr.keys() if not fr.is_locked(k)]
        if self.space == "food":
            keys = [k for k in keys if k not in ("improve", "delivery")] + FOOD
        for key in [k for k in keys if not ONLY or k == ONLY]:
            self.page_walk(key)
            self.save()
        self.save()

    def save(self) -> None:
        with open(os.path.join(self.dest, f"{self.space}_{SIZE}{'_superficies' if 'superficies' in sys.argv else ''}{'_aceptar' if ACCEPT else ''}.json"), "w", encoding="utf-8") as f:
            json.dump(self.rows, f, ensure_ascii=False, indent=1)


def main() -> None:
    dest = os.path.abspath(sys.argv[1]) if os.path.isabs(sys.argv[1]) else os.path.join(aislar.__file__.rsplit(os.sep, 1)[0], sys.argv[1])
    os.makedirs(dest, exist_ok=True)
    faulthandler.dump_traceback_later(int(os.environ.get("TOPE", 1500)), exit=True)
    w = Walk(dest, sys.argv[2])
    try:
        w.run()
    except BaseException:
        traceback.print_exc()
        w.save()
    n = [r for r in w.rows if r["kind"] not in ("pantalla", "apagado")]
    dead = [r for r in n if not r["did"]]
    print(sys.argv[2], SIZE, "pulsados", len(n), "· sin efecto", len(dead), "· errores", sum(any("ERROR" in d for d in r["did"]) for r in n))
    for r in w.rows:
        flags = [d for d in r["did"] if d.startswith(("ERROR", "OJO", "TAPADO"))] + (["NO SE DESHACE: " + ", ".join(r.get("differs", []))] if r.get("undo") is False else []) + (["SIN EFECTO"] if r in dead else [])
        if r["kind"] == "apagado":
            flags = ["APAGADO SIEMPRE: " + r["did"][0]]
        if flags or r.get("layout"):
            print("-", r["page"], "·", r["control"], "·", flags, *(["\n     " + x for x in r.get("layout", [])]))
    sys.stdout.flush()
    import aislar
    aislar._finish()                                     # `_exit` no pasa por la limpieza: sin esto queda la carpeta de prueba entera
    os._exit(0)


if __name__ == "__main__":
    main()
