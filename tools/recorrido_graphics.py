"""Pulsa de verdad todo GRAPHICS en la ventana de PhootFlow, con un diseño inventado, y apunta qué ha hecho cada cosa.

    python tools/recorrido_graphics.py <carpeta> graphics [1366x768] [solo=<apartado>[,<apartado>]]

Apartados: el inicio, cada tarea de la barra, cada tipo de elemento elegido (su barra corta, «···» y Capas), los menús y cada acción del registro.
Lo que abre una ventana se recorre también por dentro y se cancela: el diseño no puede cambiar. Lo que cambia el diseño se deshace. Queda
`graphics_<tamaño>.json` y una captura por apartado y por ventana. Es `recorrido_botones` (los espacios) con lo propio de Graphics."""
import faulthandler
import json
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tools.recorrido_botones as RB  # noqa: E402
from tools.recorrido_botones import SIZE, H, W, aislar, pump  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QLabel, QLineEdit,  # noqa: E402
                               QListWidget, QMenu, QSlider, QSpinBox, QWidget)

ONLY = [x for x in RB.ONLY.split(",") if x]
SKIP = ("quit", "close_window")
MAX_IN_DIALOG = 70


def photo(path: str, hue: int = 0) -> str:
    """Una figura dibujada sobre un cielo: nadie de verdad."""
    im = Image.linear_gradient("L").resize((1500, 1000))
    im = Image.merge("RGB", (im.point(lambda x: 60 + x // 3 + hue), im.point(lambda x: 90 + x // 3), im.point(lambda x: 150 + x // 4)))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 760, 1500, 1000), fill=(58, 92, 62))
    d.ellipse((680, 190, 820, 350), fill=(222, 178, 148))
    d.rounded_rectangle((620, 345, 880, 700), 70, fill=(214, 74, 60))
    d.rectangle((650, 690, 735, 930), fill=(34, 40, 60))
    d.rectangle((765, 690, 850, 930), fill=(34, 40, 60))
    im.save(path, quality=92)
    return path


class Graphics(RB.Walk):
    depth, t0 = 0, time.time()

    # ------------------------------------------------ el diseño
    def design(self) -> dict:
        import graphics_engine as G
        d = G.design_from_preset("Instagram vertical 4:5")
        G.ensure_pages(d)
        ph, a, b = G.image_el(d, self.ph, 1.5), G.text_el(d, "TORNEO DE VERANO"), G.text_el(d, "Sábado 14 · 18:00")
        ph.update(x=60, y=60, w=960, h=640)
        a.update(x=60, y=760, w=960, h=150)
        b.update(x=60, y=940, w=700, h=90)
        s, e = G.shape_el(d, "rect"), G.shape_el(d, "ellipse")
        s.update(x=60, y=1120, w=420, h=150)
        e.update(x=560, y=1100, w=190, h=190)
        vec = {**G.shape_el(d, "rect"), "x": 800, "y": 1100, "w": 200, "h": 190}
        try:
            vec = G.path_from(vec) if hasattr(G, "path_from") else vec
        except Exception:
            traceback.print_exc()
        d["elements"] += [s, e, vec, ph, a, b]
        self.els = {"image": [ph["id"]], "text": [a["id"]], "shape": [s["id"]], "many": [s["id"], e["id"]], "all": [x["id"] for x in d["elements"]]}
        return d

    def fresh(self, pick: str = "") -> None:
        self.v._start(self.design())
        self.v.set_tool("select")
        pump(.12)
        self.pick(pick)
        self.base = self.doc()

    def pick(self, what: str) -> None:
        self.sel = what
        self.v.rebuild(select=self.els.get(what, []))
        pump(.08)

    def doc(self) -> str:
        d = {k: x for k, x in self.v.d.items() if k not in ("modified", "updated", "page", "id", "created")}
        return json.dumps(d, sort_keys=True, default=str, ensure_ascii=False)

    # ------------------------------------------------ las ventanas, también por dentro
    def install(self) -> None:
        super().install()
        me, outer = self, QDialog.exec

        def dlg(d, *a):
            if me.depth or type(d).__name__ in ("QMessageBox", "QProgressDialog"):
                return outer(d, *a)
            me.depth += 1
            now = me.now
            d.show()
            pump(.5)
            t = d.windowTitle() or type(d).__name__
            me.note("diálogo", t)
            me.shot(d, f"dialogo_{t}")
            row = {"page": f"ventana «{t}»", "control": "(la ventana)", "kind": "pantalla", "did": [], "layout": me.layout(d),
                   "size": [d.width(), d.height()]}
            if d.width() > W or d.height() > H:
                row["layout"].append(f"no cabe: {d.width()} × {d.height()} en {W} × {H}")
            me.rows.append(row)
            if t not in me.walked:
                me.walked.add(t)
                me.inside(d, t)
            me.now, me.depth = now, me.depth - 1
            try:
                d.reject()
                d.hide()
            except RuntimeError:
                pass
            return 0
        QDialog.exec = dlg
        QColorDialog.getColor = staticmethod(lambda *a, **k: (me.note("diálogo", "elegir un color"), QColor())[1])

    def look(self) -> bytes:
        """La ventana entera, sin la mascota ni el foco: en los módulos la barra y los paneles son del marco, no de la vista."""
        a = getattr(self.sh, "assistant", None)
        if a is not None and a.isVisible():
            a.hide()
        f = QApplication.focusWidget()
        if f is not None and f.window() is self.sh:
            f.clearFocus()
            pump(.02)
        return self.pixels(self.sh)

    @staticmethod
    def pixels(w) -> bytes:
        im = w.grab().toImage()                                # con nombre: sus bits se van con ella
        return bytes(im.constBits())

    def inside(self, d, title: str) -> None:
        done, n = set(), 0
        while n < MAX_IN_DIALOG:
            todo = [w for w in self.widgets(d) if (self.name(w), type(w).__name__) not in done]
            if not todo:
                break
            w = todo[0]
            k = (self.name(w), type(w).__name__)
            done.add(k)
            if not w.isEnabled():
                self.rows.append({"page": f"ventana «{title}»", "control": k[0], "kind": "apagado", "did": [w.toolTip()[:120]]})
                continue
            n += 1
            row = self.now = {"page": f"ventana «{title}»", "control": k[0], "kind": type(w).__name__, "did": []}
            self.rows.append(row)
            w.setFocus()
            pump(.03)
            look = self.pixels(d)
            try:
                self.act(w)
                pump(.15)
                if not d.isVisible():
                    row["did"].append("cierra la ventana")
                    d.show()
                    pump(.1)
                elif self.pixels(d) != look:
                    row["did"].append("cambia lo que se ve")
            except RuntimeError:
                row["did"].append("se rehace")
            except Exception:
                row["did"].append("ERROR: " + traceback.format_exc()[-280:])

    def widgets(self, root) -> list:
        out = []
        for w in root.findChildren(QWidget):
            if not w.isVisible() or w.width() < 6 or w.objectName().startswith("qt_") or isinstance(w.parentWidget(), (QLineEdit, QAbstractSpinBox, QComboBox)):
                continue
            if isinstance(w, (QAbstractButton, QComboBox, QSlider, QSpinBox, QDoubleSpinBox)) or type(w).__name__ == "QListWidget" and w.count():
                out.append(w)
        return out

    def act(self, w) -> None:
        """Pulsa. Lo que ya estaba elegido (una opción de un grupo, una lista de uno) se apunta: no es un botón mudo."""
        was = isinstance(w, QAbstractButton) and w.isCheckable() and w.isChecked() or isinstance(w, QComboBox) and w.count() < 2
        self.hit(w)
        try:
            if was and self.now is not None and (isinstance(w, QComboBox) or w.isChecked()):
                self.note("ya estaba", "elegido")
        except RuntimeError:                                   # se rehízo: respondió
            pass

    def hit(self, w) -> None:
        a = w.parentWidget()
        while a is not None:
            if hasattr(a, "ensureWidgetVisible"):
                a.ensureWidgetVisible(w)
                pump(.02)
                break
            a = a.parentWidget()
        if isinstance(w, QComboBox):
            n = w.count()
            if n > 1:
                w.setCurrentIndex((w.currentIndex() + 1) % n)
                w.activated.emit(w.currentIndex())
            self.note("lista", f"{n} opciones")
        elif isinstance(w, (QSlider, QSpinBox, QDoubleSpinBox)):
            was = w.value()
            w.setValue(was + (w.maximum() - w.minimum()) / 4 if isinstance(w, QDoubleSpinBox) else was + max(1, (w.maximum() - w.minimum()) // 4))
            if w.value() == was:
                w.setValue(w.minimum())
            for s in ("sliderReleased", "editingFinished"):
                if hasattr(w, s):
                    getattr(w, s).emit()
        elif isinstance(w, QListWidget):
            it = next((w.item(i) for i in range(w.count()) if w.item(i).flags() & Qt.ItemIsSelectable), None)
            if it is not None:
                w.scrollToItem(it)
                c = w.visualItemRect(it).center()
                QTest.mouseClick(w.viewport(), Qt.LeftButton, Qt.NoModifier, c)
        elif hasattr(w, "menu") and w.menu() is not None:
            w.menu().aboutToShow.emit()
            w.menu().exec()
        else:
            p = QPoint(10, w.height() // 2) if type(w).__name__ == "QCheckBox" else w.rect().center()
            top = w.window().childAt(w.mapTo(w.window(), p))
            if top is not w and not (top is not None and (w.isAncestorOf(top) or top.isAncestorOf(w))):
                self.note("TAPADO", f"por {type(top).__name__} {top.objectName() if top else ''}")
            QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, p)

    def idle(self, secs: float = 60) -> None:
        """Los hilos de Graphics (miniaturas, internet) van a su aire: aquí solo se espera a un aviso de progreso."""
        end = time.time() + secs
        while time.time() < end and any(type(w).__name__ == "QProgressDialog" and w.isVisible() for w in QApplication.topLevelWidgets()):
            pump(.05)

    # ------------------------------------------------ pulsar en la ventana
    def one(self, name: str, kind: str, fn, w=None) -> dict:
        row = self.now = {"page": self.page, "control": name, "kind": kind, "did": []}
        self.rows.append(row)
        if w is not None and w.focusPolicy() != Qt.NoFocus:          # el marco del foco no cuenta como «ha hecho algo»
            w.setFocus()
            pump(.03)
        for t in self.sh.findChildren(QLabel):                       # un aviso que sigue puesto taparía que ahora se dice lo mismo
            if (t.objectName().lower().endswith(("toast", "aviso")) or t.objectName() == "gSay") and t.isVisible():
                t.hide()
        self.found, before, look, opened = [], self.doc(), self.look(), len(aislar.OPENED)
        tops = {id(x) for x in QApplication.topLevelWidgets() if x.isVisible()}
        try:
            fn()
            pump(.12)
            self.idle(40)
        except RuntimeError as e:
            row["did"].append(f"ERROR: {e}")
        except Exception:
            row["did"].append("ERROR: " + traceback.format_exc()[-280:])
        for x in QApplication.topLevelWidgets():
            if x.isVisible() and id(x) not in tops and x is not self.sh and not isinstance(x, QMenu) and type(x).__name__ != "QTipLabel":
                t = x.windowTitle() or type(x).__name__
                row["did"].append(f"ventana: {t}")
                self.shot(x, f"ventana_{t}")
                if t not in self.walked:
                    self.walked.add(t)
                    self.rows.append({"page": f"ventana «{t}»", "control": "(la ventana)", "kind": "pantalla", "did": [], "layout": self.layout(x)})
                    self.depth += 1
                    self.inside(x, t)
                    self.depth -= 1
                    self.now = row
                x.close()
        row["did"] += [f"abre fuera: {os.path.basename(str(o))}" for o in aislar.OPENED[opened:]]
        cur = self.sh.stack.currentWidget()
        if cur is not self.v:
            row["did"].append(f"va a {type(cur).__name__}")
            self.shot(self.sh, f"{self.page}_va_a_{type(cur).__name__}")
            self.sh.switch(self.space, quiet=True)
            pump(.3)
        elif self.look() != look or (pump(.3), self.look() != look)[1]:        # hay avisos que salen un poco después
            row["did"].append("cambia lo que se ve")
        if self.doc() != before:
            row["did"].append("cambia el diseño")
            if any(x.startswith(("diálogo", "archivo", "carpeta")) for x in row["did"]):
                row["did"].append("OJO: cambió aunque se canceló")
            self.v.undo()
            pump(.05)
            row["undo"] = self.doc() == before
            for _ in range(8 if any(x.startswith(("diálogo", "ventana")) for x in row["did"]) else 0):      # dentro de una ventana se hacen varias cosas
                if self.doc() == before:
                    row["undo"] = True
                    break
                self.v.undo()
            if row["undo"] is False:
                import difflib
                row["diff"] = [x for x in difflib.unified_diff(json.dumps(json.loads(before), indent=1).split("\n"), json.dumps(json.loads(self.doc()), indent=1).split("\n"), lineterm="", n=0)][2:12]
        self.now = None
        faulthandler.dump_traceback_later(150, exit=True)
        if "-v" in sys.argv:
            print(f"{time.time() - self.t0:.1f}", self.page, "|", name, "|", "; ".join(row["did"])[:160], flush=True)
        return row

    def scope(self) -> list:
        d = self.v.mc
        roots = [self.v] + [x for x in (d.bar, d.sel, d.panel, d.near) if x is not None]
        out, seen = [], set()
        for r in roots:
            for w in self.widgets(r):
                if id(w) not in seen:
                    seen.add(id(w))
                    out.append(w)
        return out

    def state(self) -> None:
        """Vuelve al apartado tal cual, sin rehacer el diseño si no ha cambiado."""
        v = self.v
        if self.where[0] == "home":
            v.open_home() if v.root_stack.currentWidget() is v.editor else None
            pump(.05)
            return
        if v.root_stack.currentWidget() is not v.editor or self.doc() != self.base:
            self.fresh(self.where[1])
        elif [e["id"] for e in v.selected()] != self.els.get(self.where[1], []):
            self.pick(self.where[1])
        if v.canvas.tool != "select":
            v.set_tool("select")
        if self.where[0] and v.mc.at != self.where[0]:
            v.mc.open(self.where[0])
        if self.where[2] and not v.mc.b_wide.isChecked():
            v.mc.b_wide.click()
        pump(.05)

    def part(self, name: str, task: str, sel: str = "", wide: bool = False) -> None:
        if ONLY and name not in ONLY:
            return
        self.page, self.where = name, (task, sel, wide)
        self.state()
        pump(.6)
        self.shot(self.sh, f"apartado_{name}")
        self.rows.append({"page": name, "control": "(el apartado)", "kind": "pantalla", "did": [], "layout": self.layout(self.sh)})
        done = set()
        for _ in range(400):
            new = None
            for w in self.scope():
                k = (self.name(w), type(w).__name__)
                if k not in done and not (k in self.done_all and self.common(w)):
                    new = (w, k)
                    break
            if new is None:
                break
            w, k = new
            done.add(k)
            self.done_all[k] = 1
            if not w.isEnabled():
                self.rows.append({"page": name, "control": k[0], "kind": "apagado", "did": [w.toolTip()[:120]]})
                continue
            self.choice = None
            r = self.one(k[0], type(w).__name__, lambda: self.act(w), w)
            menu = list(self.found)
            self.state()
            for i, (t, on) in enumerate(menu[:40]):
                if on:
                    try:
                        self.choice = i
                        x = next((y for y in self.scope() if (self.name(y), type(y).__name__) == k), None)
                        if x is not None:
                            r = self.one(f"{k[0]} › {t}", "menú", lambda: self.act(x), x)
                            r["did"] = [y for y in r["did"] if not y.startswith("menú: ")]        # la lista ya está en su botón
                    finally:
                        self.choice = None
                    self.state()
        self.save()

    def common(self, w) -> bool:
        d = self.v.mc
        return any(x is not None and x.isAncestorOf(w) for x in (d.bar, d.sel)) or w.window() is not self.sh

    def actions(self) -> None:
        from actions import bind as AB
        from actions import registry as R
        for sel in ("image", "text", "many"):
            name = f"acciones con {sel}"
            if ONLY and "acciones" not in ONLY:
                return
            self.page, self.where = name, ("", sel, False)
            for a in R.actions("graphics"):
                if a.id.rsplit(".", 1)[-1] in SKIP or a.params and any(p.get("required") for p in (a.params.values() if isinstance(a.params, dict) else a.params) if isinstance(p, dict)):
                    continue
                if sel != "image" and not a.id.startswith(("graphics.object", "graphics.text", "graphics.edit")):
                    continue
                self.state()
                self.one(f"{a.id} ({a.name})", "acción", lambda: AB.run(a.id))
            self.save()

    def windows(self) -> None:
        """Las ventanas que solo salen con un trabajo ya empezado, y el botón derecho del lienzo, con el ratón."""
        if ONLY and "ventanas" not in ONLY:
            return
        import tempfile
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QContextMenuEvent
        import tools.capturas_graphics as CG
        import app as A
        v, c = self.v, self.v.canvas
        self.page, self.where = "ventanas", ("", "", False)
        self.fresh()

        def right(x: float, y: float) -> None:
            q = c.mapFromScene(x, y)
            QApplication.sendEvent(c.viewport(), QContextMenuEvent(QContextMenuEvent.Mouse, q, c.viewport().mapToGlobal(q)))
        self.one("botón derecho en un texto", "ratón", lambda: right(300, 830))
        if self.v.selected() != [e for e in v.d["elements"] if e.get("text") == "TORNEO DE VERANO"]:
            self.rows[-1]["did"].append("ERROR: no elige el texto que hay debajo")
        self.one("botón derecho en la página", "ratón", lambda: right(20, 20))
        s = CG.Shots(tempfile.mkdtemp())
        s.sh, s.v, s.save, s.made = self.sh, v, lambda *a, **k: None, []
        for tid in (CG.TEMPLATE, "celebracion-bodas-oro"):
            import graphics_engine as G
            import graphics_mytemplates as GT
            t = next(x for x in GT.catalog() if x["id"] == tid)
            d = GT.fill(t, {"photo": (t.get("examples") or {}).get("photo")})
            GT.own_examples(d, v.ddir)
            d["id"] = G.new_id()
            G.save(d, v.ddir)
            s.made.append(d)
        self.one("diseñar con las fotos de la sesión", "ventana", lambda: s.session(A.CFG_DIR))
        self.one("versión atrasada y plantilla cambiada", "ventana", lambda: s.changed(A.CFG_DIR))
        self.one("vista previa de la animación", "ventana", v.preview_animation)

        def loose(w, name: str, *_a, **_k) -> None:                      # las que no son un diálogo: se recorren igual
            pump(1)
            self.depth += 1
            self.rows.append({"page": f"ventana «{name}»", "control": "(la ventana)", "kind": "pantalla", "did": [], "layout": self.layout(w)})
            self.inside(w, name)
            self.depth -= 1
            w.hide()
        s.window = loose
        import graphics_mytemplates as GT
        import graphics_mytemplates_ui as GTU
        t = next(x for x in GT.catalog() if x["id"] == CG.TEMPLATE)
        self.one("usar una plantilla", "ventana", lambda: GTU.UseDialog(v, t).exec())
        self.one("la serie, con equipos", "ventana", lambda: s.series(A.CFG_DIR))
        self.one("packs", "ventana", lambda: s.packs(A.CFG_DIR))
        self.one("comprobar la marca", "ventana", lambda: s.brand(A.CFG_DIR))
        self.part("marca puesta", "brand")

        def flat(*_a, **_k) -> None:                                     # la página que se abre en el sitio del diseño
            loose(v.flat_page, "Cartel en diseño")
            v.flat_page.show()
        s.save = flat
        self.one("cartel plano", "página", lambda: s.flat(A.CFG_DIR))

    def run(self) -> None:
        import tempfile

        import app as A
        import entitlements as EN
        import graphics_fonts
        import settings_link as SL
        self.walked, self.done_all = set(), {}
        SL.notices = lambda *a, **k: []
        A.CFG_DIR = tempfile.mkdtemp()
        A.Main.load_models = lambda s: None
        A.Main.check_update = lambda s, manual: None
        self.ph = photo(os.path.join(tempfile.mkdtemp(), "verano.jpg"))
        A.make_app()
        graphics_fonts.load()
        self.install()
        A.Shell.remember_start = False
        sh = self.sh = A.Shell()
        sh._ent = EN.Entitlements(None)
        sh._rights_timer.stop()                          # a los 10 minutos volvería a mirar la licencia, que aquí no hay, y saltaría a otro módulo
        sh.apply_rights()
        sh.resize(W, H)
        sh.show()
        sh.frame_c.set_on(True)
        sh.frame_c.set_environment("PF-CRV")
        sh.switch("graphics", quiet=True)
        pump(1)
        self.v = sh.made("graphics")
        self.fresh()
        self.v.open_home()
        self.part("inicio", "home")
        for t in ("templates", "elements", "text", "photos", "draw", "brand", "styles", "bg", "size", "versions", "series", "anim", "pages", "layers", "refs", "mine"):
            self.part(t, t)
        self.part("fx con foto", "fx", "image")
        self.part("fx con texto", "fx", "text")
        self.part("animar elegido", "anim", "text")
        for s in ("image", "text", "shape", "many"):
            self.part(f"elegido {s}", "layers", s, True)
        self.actions()
        self.windows()
        self.save()


def main() -> None:
    dest = os.path.abspath(sys.argv[1]) if os.path.isabs(sys.argv[1]) else os.path.join(aislar.__file__.rsplit(os.sep, 1)[0], sys.argv[1])
    os.makedirs(dest, exist_ok=True)
    faulthandler.enable()
    faulthandler.dump_traceback_later(int(os.environ.get("TOPE", 3300)), exit=True)
    w, t0 = Graphics(dest, "graphics"), time.time()
    try:
        w.run()
    except BaseException:
        traceback.print_exc()
        w.save()
    n = [r for r in w.rows if r["kind"] not in ("pantalla", "apagado")]
    dead = [r for r in n if not r["did"]]
    print(f"GRAPHICS {SIZE}: pulsados {len(n)} · sin efecto {len(dead)} · errores {sum(any('ERROR' in d for d in r['did']) for r in n)} · {time.time() - t0:.0f} s")
    for r in w.rows:
        flags = [d for d in r["did"] if d.startswith(("ERROR", "OJO", "TAPADO"))] + (["NO SE DESHACE", *r.get("diff", [])] if r.get("undo") is False else []) + (["SIN EFECTO"] if r in dead else [])
        if flags or r.get("layout"):
            print("-", r["page"], "·", r["control"], "·", flags, *(["\n     " + x for x in r.get("layout", [])]))
    sys.stdout.flush()
    aislar._finish()                                      # `os._exit` no pasa por atexit: si no, la carpeta temporal se queda
    os._exit(0)


if __name__ == "__main__":
    main()
