"""Pulsa de verdad todo lo que hay en SCULPT, con la ventana entera y una figura hecha aquí, y apunta lo que hace cada cosa.

    python tools/recorrido_sculpt.py <carpeta> [1366x768] [noche|dia] [solo=<situación>+<otra>]

En cada situación (cada fila, cada página del panel, cada paso) se pulsa cada botón, casilla, lista, número y regulador, y cada entrada de menú. Los
diálogos que se abren se cancelan. Queda `sculpt_<tamaño>.json` con lo que hizo cada uno, los errores, lo que no hizo nada y lo que no cabe."""
import hashlib
import json
import os
import sys
import time
import traceback

THEME = "dia" if "dia" in sys.argv else "noche"
os.environ["PHOOTFLOW_TEMA"] = THEME
os.environ["QT_QPA_PLATFORM"] = "windows"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import aislar  # noqa: E402

aislar.activate(temp=True)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
SIZE = next((x for x in sys.argv[1:] if x[0].isdigit() and "x" in x), "1366x768")
W, H = (int(n) for n in SIZE.split("x"))
ONLY = next((x[5:] for x in sys.argv if x.startswith("solo=")), "")
import PySide6.QtWidgets as QW  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, Qt, QEvent  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402


class Menu(QW.QMenu):
    """`QMenu.exec` no se deja cambiar: los menús del programa se hacen con esta."""
    on = staticmethod(lambda m, at=None: None)

    def exec(self, *a):
        return Menu.on(self, *a)

    exec_ = popup = exec


QW.QMenu = Menu
from tests.shell_frame_case import FrameCase, pump  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
import numpy as np  # noqa: E402


class Stage:
    """PhootFlow de verdad, con el marco nuevo y en SCULPT, fuera de la vista para no molestar."""

    def __init__(self):
        import shell_frame
        FrameCase.setUpClass()
        self.sh, self.f, self.cfg = FrameCase.sh, FrameCase.f, FrameCase.cfg
        self.sh.move(6000, 40)
        self.sh.resize(W, H)
        shell_frame.set_on(self.sh, True)
        self.f.set_environment("PF-3D")
        self.sh.switch("sculpt")
        self.v = self.sh.made("sculpt")
        self.wait(700)

    def wait(self, ms: int = 300) -> None:
        t = time.time()
        while time.time() - t < ms / 1000 or self.v.busy and time.time() - t < 60:
            QW.QApplication.processEvents()
            time.sleep(.003)
        pump(3)

    def figure(self) -> None:
        """Una seta inventada: cuatro partes, una de ellas de un dibujo."""
        from sculpt import doc as D
        from sculpt import shapes as SH
        v = self.v
        m = D.Model(D.new_doc("Seta del bosque"))
        for name, kind, size, color, at in (("Sombrero", "sphere", 62, "#C04A32", (0, 40, 0)), ("Pie", "capsule", 60, "#EADCC4", (0, 0, 0)), ("Aro", "ring", 40, "#D9B45A", (0, 14, 0)),
                                            ("Base", "slab", 70, "#6B8F4E", (0, -36, 0))):
            pid = m.add_models({"layers": [{"name": name, "color": color, "tex": None, "mesh": SH.shape(kind, size)}]})[0]
            q = m.mesh(pid)
            if name == "Sombrero":                                       # más ancho que alto
                q = {**q, "pos": q["pos"] * (1.25, .72, 1.25), "rest": q["rest"] * (1.25, .72, 1.25)}
            m.set_mesh(pid, {**q, "pos": q["pos"] + (off := np.array(at, float) - (q["pos"].max(0) + q["pos"].min(0)) / 2), "rest": q["rest"] + off}, {"kind": "model"})
        v._put(m)
        self.wait(1200)

    def character(self) -> None:
        """La figura de prueba de siempre, desde su dibujo de VECTOR."""
        import vector_model as VM
        from tests import sculpt_drawing as SD
        p = os.path.join(self.cfg, "Brote" + VM.EXT)
        VM.save(SD.character(), p)
        self.v.import_drawing(p)
        self.wait(2500)

    def drag(self, *pts, mods=Qt.NoModifier) -> None:
        w = self.v.viewer

        def ev(k, p, b, bs):
            QW.QApplication.sendEvent(w, QMouseEvent(k, QPointF(*p), QPointF(w.mapToGlobal(QPoint(*map(int, p)))), b, bs, mods))
        ev(QEvent.MouseMove, pts[0], Qt.NoButton, Qt.NoButton)
        ev(QEvent.MouseButtonPress, pts[0], Qt.LeftButton, Qt.LeftButton)
        for a, b in zip(pts, pts[1:]):
            for i in range(1, 9):
                ev(QEvent.MouseMove, (a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8), Qt.NoButton, Qt.LeftButton)
                QTest.qWait(4)
        ev(QEvent.MouseButtonRelease, pts[-1], Qt.LeftButton, Qt.NoButton)
        self.wait(150)

    def close(self) -> None:
        try:
            self.v.save_now(wait=True)
        except Exception:      # noqa: BLE001 - se está cerrando
            pass
        FrameCase.tearDownClass()


CTRL = (QW.QAbstractButton, QW.QComboBox, QW.QAbstractSpinBox, QW.QAbstractSlider, QW.QLineEdit)


class Walk:
    def __init__(self, st: Stage, dest: str):
        self.st, self.v, self.dest, self.rows, self.did, self.ctx, self.bad, self.pick = st, st.v, dest, [], [], "", {}, None
        self.seen: set = set()
        self.quiet, self.frame = False, False
        self.install()

    def note(self, kind: str, text: str) -> None:
        self.did.append(f"{kind}: {text}"[:260])

    def install(self) -> None:
        me = self

        def dlg(d, *_a):
            d.show()
            me.st.wait(150)
            t = d.windowTitle() or type(d).__name__
            me.note("diálogo", t)
            me.check("ventana " + t, d)
            d.reject()
            d.hide()
            return 0

        def box(d, *_a):
            me.note("pregunta", d.text() or d.windowTitle())
            d.hide()
            no = [b for b in d.buttons() if d.buttonRole(b) in (QW.QMessageBox.RejectRole, QW.QMessageBox.NoRole)]
            if no:
                no[0].click()
                return d.standardButton(no[0])
            return QW.QMessageBox.Cancel

        def menu(m, *_a):
            m.aboutToShow.emit()
            def leaves(q):
                for a in q.actions():
                    if a.menu() is not None and a.menu().actions():
                        yield from leaves(a.menu())
                    elif not a.isSeparator():
                        yield a
            flat = list(leaves(m))
            me.menu = [(a.text().split("\t")[0], a.isEnabled()) for a in flat]
            me.note("menú", " | ".join(t + ("" if on else " (apagado)") for t, on in me.menu))
            if me.pick is not None and me.pick < len(flat) and flat[me.pick].isEnabled():
                flat[me.pick].trigger()
            return None
        self.menu = []
        QW.QDialog.exec, QW.QMessageBox.exec, Menu.on = dlg, box, menu
        for n in ("question", "warning", "information", "critical", "about"):
            setattr(QW.QMessageBox, n, staticmethod(lambda *a, **k: (me.note("aviso", str(a[2] if len(a) > 2 else "")), QW.QMessageBox.Cancel)[1]))
        for n in ("getOpenFileName", "getSaveFileName"):
            setattr(QW.QFileDialog, n, staticmethod(lambda *a, **k: (me.note("archivo", str(a[1] if len(a) > 1 else "")), ("", ""))[1]))
        QW.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: (me.note("carpeta", str(a[1] if len(a) > 1 else "")), "")[1])
        for n, no in (("getText", ""), ("getItem", ""), ("getInt", 0), ("getDouble", 0.0), ("getMultiLineText", "")):
            setattr(QW.QInputDialog, n, staticmethod(lambda *a, no=no, **k: (me.note("pregunta", str(a[2] if len(a) > 2 else "")), (no, False))[1]))

        def hook(tp, e, tb):
            me.note("ERROR", "".join(traceback.format_exception(tp, e, tb))[-230:])
            traceback.print_exception(tp, e, tb)
        sys.excepthook = hook

    # ------------------------------------------------ lo que cambia
    def still(self) -> None:
        """Ni la mascota ni el foco cuentan como respuesta: se quitan antes de mirar."""
        a, f = getattr(self.st.sh, "assistant", None), QW.QApplication.focusWidget()
        if a is not None and a.isVisible():
            a.hide()
        if f is not None and f.window() is self.st.sh and not isinstance(f, QW.QLineEdit):
            f.clearFocus()

    def state(self) -> dict:
        self.still()
        v, vw = self.v, self.v.viewer
        lay = vw.layout3d
        view = [(getattr(c, "yaw", 0), getattr(c, "pitch", 0), getattr(c, "dist", 0), str(getattr(c, "target", ""))) for c in (lay.cams.values() if isinstance(lay.cams, dict) else lay.cams)]
        doc = json.dumps(v.model.doc, sort_keys=True, default=lambda x: hashlib.md5(np.ascontiguousarray(x).tobytes()).hexdigest() if isinstance(x, np.ndarray) else str(x))
        mesh = {k: hashlib.md5(m["pos"].tobytes() + m["mask"].tobytes()).hexdigest() for k, m in v.model._mesh.items()}
        im = self.st.sh.grab().toImage().convertToFormat(self.st.sh.grab().toImage().Format.Format_RGB32)
        im = im.scaled(W // 2, H // 2)
        return {"figura": hashlib.md5((doc + str(sorted(mesh.items()))).encode()).hexdigest(), "herramienta": f"{v.kind} {vw.tool} {v.sel} {v.step}",
                "vista": str((view, lay.mode, lay.active)), "dibujo": np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.width(), 4)[..., :3].astype(np.int16).copy()}

    @staticmethod
    def differ(a: dict, b: dict) -> list:
        out = [k for k in ("figura", "herramienta", "vista") if a[k] != b[k]]
        d = np.abs(a["dibujo"] - b["dibujo"]).max(-1) > 24
        if d.sum() > 12:
            out.append(f"pantalla {int(d.sum())}")
        return out

    # ------------------------------------------------ lo que hay
    @staticmethod
    def name(w) -> str:
        t = w.text().replace("&", "") if isinstance(w, QW.QAbstractButton) else ""
        t = t or w.accessibleName() or getattr(w, "tip", "") or w.toolTip()
        if type(w).__name__ == "Task":
            t = str(t).split(", ")[0]                                    # sin su valor, que cambia
        return f"{type(w).__name__}:{' '.join(str(t).split())[:60] or w.objectName()}"

    def controls(self) -> list:
        out, f = [], self.st.f
        ours = (f.left, f.right, f.low_left, f.low_right)
        for w in f.root.findChildren(QW.QWidget):
            if self.frame:
                if not any(g.isAncestorOf(w) for g in ours):
                    continue
            elif any(g.isAncestorOf(w) for g in ours) or not (self.v.isAncestorOf(w) or self.deck_has(w)):
                continue
            if not isinstance(w, CTRL) or not w.isVisible() or isinstance(w, QW.QScrollBar) or w.objectName().startswith("qt_") or w.width() < 5:
                continue
            if isinstance(w.parentWidget(), (QW.QAbstractSpinBox, QW.QComboBox)):
                continue
            out.append(w)
        return out

    def deck_has(self, w) -> bool:
        d = self.deck()
        return any(g.isAncestorOf(w) for g in (d.bar, d.panel, *d.extra, *d.rows.values()) if isinstance(g, QW.QWidget))

    def check(self, where: str, root=None) -> None:
        """Lo cortado, lo que se sale y los iconos sin nombre."""
        root = root or self.st.f.root
        bad = []
        for w in root.findChildren(QW.QWidget):
            if not w.isVisible() or w.width() < 5:
                continue
            p, area = w.parentWidget(), None
            while p is not None and p is not root:
                if isinstance(p, QW.QAbstractScrollArea):
                    area = p
                p = p.parentWidget()
            if isinstance(w, QW.QAbstractButton):
                if not w.objectName().startswith("qt_") and self.name(w).endswith(":") and not isinstance(w.parentWidget(), (QW.QAbstractSpinBox, QW.QLineEdit, QW.QTabBar)):
                    bad.append(f"icono sin nombre {type(w).__name__} {w.geometry().getRect()}")
                if w.text() and type(w).__name__ in ("QPushButton", "QCheckBox") and w.sizeHint().width() > w.width() + 3:
                    bad.append(f"cortado «{w.text()}» {w.width()} de {w.sizeHint().width()}")
            elif isinstance(w, QW.QLabel) and w.text() and w.pixmap().isNull():
                if not w.wordWrap() and "<" not in w.text() and "…" not in w.text() and w.sizeHint().width() > w.width() + 3:
                    bad.append(f"cortado «{w.text()[:50]}» {w.width()} de {w.sizeHint().width()}")
                elif w.wordWrap() and w.hasHeightForWidth() and w.heightForWidth(w.width()) > w.height() + 4:
                    bad.append(f"cortado en alto «{w.text()[:50]}» {w.height()} de {w.heightForWidth(w.width())}")
            if isinstance(w, CTRL) and not isinstance(w, QW.QScrollBar) and not w.objectName().startswith("qt_"):
                r = w.rect().translated(w.mapTo(root, QPoint(0, 0)))
                if area is None and not root.rect().adjusted(-2, -2, 2, 2).contains(r):
                    bad.append(f"se sale {self.name(w)} {r.getRect()}")
            if isinstance(w, CTRL) and w.parentWidget() is not None and not w.objectName().startswith("qt_"):
                for x in w.parentWidget().children():
                    if isinstance(x, CTRL) and x is not w and x.isVisible() and (g := x.geometry() & w.geometry()).width() > 3 and g.height() > 1 and not x.objectName().startswith("qt_"):
                        bad.append(f"se pisan {self.name(w)} y {self.name(x)}")
        if bad:
            self.bad.setdefault(where, sorted(set(bad)))

    # ------------------------------------------------ pulsar
    def poke(self, w) -> None:
        if (p := w.parentWidget()) is not None:
            while p is not None and not isinstance(p, QW.QScrollArea):
                p = p.parentWidget()
            if p is not None:
                p.ensureWidgetVisible(w, 0, 40)
                pump(2)
        if isinstance(w, QW.QComboBox):
            w.setCurrentIndex((w.currentIndex() + 1) % max(1, w.count()))
            w.activated.emit(w.currentIndex())
        elif isinstance(w, QW.QAbstractSpinBox):
            w.stepBy(1 if w.stepEnabled() & w.StepEnabledFlag.StepUpEnabled else -1)
            w.editingFinished.emit()
        elif isinstance(w, QW.QAbstractSlider):
            k = (w.maximum() - w.minimum()) // 4 or 1
            w.setSliderDown(True)
            w.setValue(w.value() + k if w.value() + k <= w.maximum() else w.value() - k)
            w.setSliderDown(False)
        elif isinstance(w, QW.QLineEdit):
            w.setText("Prueba")
            w.returnPressed.emit()
        elif isinstance(w, (QW.QPushButton, QW.QToolButton)) and w.menu() is not None:
            w.menu().aboutToShow.emit()
            Menu.on(w.menu())
        else:
            at = QPoint(12, w.height() // 2) if isinstance(w, QW.QCheckBox) else w.rect().center()
            QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, at)

    def situation(self, name: str, make) -> None:
        if ONLY and not any(o in name for o in ONLY.split("+")):
            return
        self.ctx = name

        def again():
            self.quiet = True
            self.base()
            make()
            self.st.wait(350)
            self.quiet = False
        again()
        self.check(name)
        self.st.sh.grab().save(os.path.join(self.dest, f"{SIZE}_{len(self.rows):03d}_{name.replace(' ', '_').replace(':', '')}.png"))
        todo = []
        for w in self.controls():
            k = self.name(w)
            if k in self.seen:
                continue
            if w.isEnabled():
                self.seen.add(k)
            todo.append((k, w.isEnabled()))
        print(f"== {name}: {len(todo)}", flush=True)
        for k, on in todo:
            if not on:
                self.rows.append({"situación": name, "qué": k, "hace": ["apagado"]})
                continue
            n, i = 1, None
            while i is None or i < n:
                w = next((x for x in self.controls() if self.name(x) == k), None)
                if w is None:
                    again()
                    w = next((x for x in self.controls() if self.name(x) == k), None)
                if w is None:
                    self.rows.append({"situación": name, "qué": k, "hace": ["ya no está"]})
                    break
                was, checked = self.state(), isinstance(w, QW.QAbstractButton) and w.isCheckable() and w.isChecked()
                self.did, self.menu, self.pick = [], [], i
                label = k
                try:
                    self.poke(w)
                    self.st.wait(260)
                except Exception as e:      # noqa: BLE001 - se apunta
                    self.note("ERROR", repr(e))
                if i is not None and i < len(self.menu):
                    label = f"{k} › {self.menu[i][0]}"
                for t in QW.QApplication.topLevelWidgets():              # lo que se abre sin esperar respuesta
                    if t.isVisible() and t is not self.st.sh and t.width() > 60 and not isinstance(t, QW.QMenu) and type(t).__name__ != "QTipLabel":
                        self.note("ventana", t.windowTitle() or type(t).__name__)
                        self.check("ventana " + (t.windowTitle() or type(t).__name__), t)
                        t.close()
                did = [x for x in self.did if i is None or not x.startswith("menú")] + self.differ(was, self.state())
                if self.menu and i is None:
                    n, i = len(self.menu), -1
                elif i is not None and i < len(self.menu) and not self.menu[i][1]:
                    did = ["apagado"]
                self.rows.append({"situación": name, "qué": label, "hace": did or (["ya estaba elegido"] if checked else ["NADA"])})
                if did:
                    again()
                if i is None:
                    break
                i += 1

    def base(self) -> None:
        from sculpt import doc as D      # noqa: F401
        v = self.v
        if v.create.look is not None:
            v.create._leave_look()
        if not v.create.shade.isHidden():
            v.create._close()
        if self.st.sh.made("sculpt") is not v or not v.isVisible():
            self.st.sh.switch("sculpt")
            self.st.wait(400)
        v._put(self.keep())
        v.ui.set_mode("single")
        v.viewer.symmetry = None
        v.viewer.relief["stamp"] = False
        d = self.deck()
        d.close()
        self.st.wait(150)
        if d.part != "sculpt":
            d.choose("sculpt")

    def deck(self):
        import shell_frame_tasks as FT
        return FT.here(self.st.f)

    def hold(self) -> None:
        self.saved = self.v.snapshot()

    def keep(self):
        cur, self.v.model = self.v.model, self.saved
        try:
            return self.v.snapshot()
        finally:
            self.v.model = cur

    def save(self) -> None:
        with open(os.path.join(self.dest, f"sculpt_{SIZE}.json"), "w", encoding="utf-8") as f:
            json.dump({"tamaño": SIZE, "pulsado": self.rows, "no cabe": self.bad}, f, ensure_ascii=False, indent=1)
        n = [r for r in self.rows if r["hace"] == ["NADA"]]
        e = [r for r in self.rows if any("ERROR" in x for x in r["hace"])]
        print(f"{len(self.rows)} cosas · {len(n)} sin efecto · {len(e)} con error · {len(self.bad)} sitios donde algo no cabe")
        for r in n + e:
            print("  ", r["situación"], "·", r["qué"], "·", r["hace"])
        for k, b in self.bad.items():
            print("  [", k, "]", *b, sep="\n      ")


def situations(w: Walk) -> list:
    v = w.v

    def part(p, task=None, page=None, sel=0):
        def go():
            d = w.deck()
            if d.part != p:
                d.choose(p)
            w.st.wait(150)
            if sel is not None and v.model.doc["parts"]:
                v.select(v.model.doc["parts"][sel]["id"])
            if task and d.task != task:
                d.press(task)
            if page:
                d.at == page or d.open(page)
            d.sync()
        return go

    def stroke(kind):
        def go():
            v.set_brush(kind)
            v.look_front()
            w.st.wait(400)
            from render3d import gizmo as GZ
            vw = v.viewer
            m = v.model.mesh(v.sel)["pos"]
            q, _ok = GZ.project(vw.layout3d.cams[vw.layout3d.active], vw.width(), vw.height(), ((m.max(0) + m.min(0)) / 2)[None])
            x, y = float(q[0][0]), float(q[0][1])
            for d in (-20, 0, 20):
                w.st.drag((x - 40, y + d), (x + 40, y + d))
        return go

    def then(first, *fns):
        def go():
            first()
            w.st.wait(200)
            for f in fns:
                f()
                w.st.wait(200)
        return go
    return [("marco", part("sculpt")), ("esculpir pinceles", part("sculpt")), ("esculpir partes", part("sculpt", page="parts")), ("esculpir sin elegir", part("sculpt", page="parts", sel=None)),
            ("esculpir pincel", part("sculpt", page="size")), ("esculpir textura", then(part("sculpt"), lambda: v.press("texture"))),
            ("esculpir máscara", then(part("sculpt"), lambda: w.deck().press("mask"))), ("esculpir malla", part("sculpt", page="mesh")),
            ("construir crear", part("build", "create")), ("construir formas", part("build", "shapes")), ("construir líneas", part("build", "line", "parts")),
            ("construir colocar", part("build", "place")), ("construir doblar", then(part("build", "place"), lambda: v.press("bend"))),
            ("construir retorcer", then(part("build", "place"), lambda: v.press("twist"))), ("construir profundidad", part("build", page="depth")),
            ("construir malla", part("build", page="mesh")), ("construir unir", then(part("build", page="parts"), v.join_start)),
            ("esculpir con trazo", then(part("sculpt", page="parts"), stroke("clay"))), ("esculpir con máscara", then(part("sculpt"), stroke("mask"), lambda: w.deck().press("mask"))),
            ("construir unir a la vista", then(part("build", page="parts"), v.join_start, lambda: v.join_with(v.model.doc["parts"][1]["id"]), lambda: w.st.wait(2500))),
            ("pintar con trazo", then(part("paint", page="color"), stroke("paint"))),
            ("pintar color", part("paint", page="color")), ("pintar pincel", part("paint", page="size")), ("pintar partes", part("paint", page="parts"))]


def main() -> None:
    dest = sys.argv[1]
    os.makedirs(dest, exist_ok=True)
    st = Stage()
    w = Walk(st, dest)
    import ai_mode_ui as AMU
    AMU.set_mode(st.sh, "manual")                                        # sin la mascota, que se mueve sola
    st.figure()
    w.hold()
    try:
        for name, make in situations(w):
            w.frame = name == "marco"
            w.situation("seta: " + name, make)
            w.save()
        w.frame = False
        st.character()
        w.hold()
        for name, make in (("dibujo: paso guiado", lambda: v_step(st, w, True)), ("dibujo: profundidad", lambda: v_step(st, w, False)),
                           ("dibujo: otra parte", lambda: (st.v.select(st.v.model.doc["parts"][8]["id"]), st.v.set_step(False), w.deck().open("depth"))), ("dibujo: partes", lambda: (st.v.select(st.v.model.doc["parts"][0]["id"]), w.deck().open("parts")))):
            w.situation(name, make)
        st.v.new_doc()
        st.wait(300)
        w.hold()
        w.seen = set()                                                   # sin figura, los mismos botones hacen otra cosa
        for name, p in (("vacío: construir", "build"), ("vacío: esculpir", "sculpt"), ("vacío: pintar", "paint")):
            w.situation(name, lambda p=p: w.deck().choose(p))
    finally:
        w.save()
    st.close()
    os._exit(0)


def v_step(st, w, on) -> None:
    st.v.select(st.v.model.doc["parts"][0]["id"])
    st.v.set_step(on)
    w.deck().open("depth")


if __name__ == "__main__":
    main()
