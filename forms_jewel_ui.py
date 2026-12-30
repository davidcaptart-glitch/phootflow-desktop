"""Los paneles «Añadir» y «Piedra» de «Diseño libre» (D-539): lámina «DisenoLibre». Lo que hacen, en `forms_jewel`."""
from __future__ import annotations

import threading

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QCursor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton, QVBoxLayout, QWidget

import brand_icons as BI
import forms_jewel as JW
import icons
import settings_link as SL
import theme as T
import workspaces.view_kit as VK
from forms import gems as GM
from forms import stick as SK
from forms import stick_copy as SC
from jewelry import stones as ST
from jewelry import ui_kit as U

tr = SL.tr
COLOR = BI.tones("forms", "PF-3D")[0]                       # el verde de FORMS
SHAPES = ("ball", "drop", "bar", "ring", "heart", "star", "rope")
LESS = ("disc", "dome", "moon", "cross", "leaf", "flower", "pyramid")
TURNED = ("bar", "drop", "heart", "star", "rope", "moon", "cross", "leaf", "flower", "pyramid", "own")      # las que se ven distintas al girarlas
CUTS = (("brilliant", "Brillante"), ("oval", "Oval"), ("emerald", "Esmer."), ("baguette", "Baguette"), ("cabochon", "Cabujón"))
STONES = (("diamond", "Diamante"), ("sapphire", "Zafiro"), ("ruby", "Rubí"), ("emerald", "Esmeralda"), ("amethyst", "Amatista"))
HOLDS = (("prongs", "Garras", "puesta_one"), ("bezel", "Bisel", "engaste_bezel"), ("rail", "Carril", "puesta_rail"), ("beads", "Pavé", "puesta_pave"))
MANY = (("one", "Una", "puesta_one"), ("row", "En fila", "puesta_row"), ("round", "En círculo", "puesta_halo"), ("zone", "Cubrir zona", "puesta_pave"))
TALL = {"mouse": 1.0, "pen": 1.08, "touch": 1.2}
BEND, THIN = 25.0, 0.5                                         # grados entre vecinas y mm de metal debajo desde los que se dice sin preguntar


def times(m: dict) -> str:
    """Lo que se repite, con palabras."""
    n = m["count"]
    if m["round"]:
        return tr("toda la vuelta")
    if n == 1:
        return tr("una a cada lado") if m["both"] else tr("solo una")
    return (tr("{} a cada lado") if m["both"] else tr("{} en fila")).format(n) + ", " + (tr("iguales") if m["shrink"] == 1 else tr("cada vez menores"))


class Carry(QObject):
    """Llevar un dibujo del panel a la joya con el ratón, el lápiz o el dedo."""

    def __init__(self, panel):
        super().__init__(panel)
        self.p, self.at, self.on = panel, None, False

    def eventFilter(self, b, e) -> bool:
        k = e.type()
        if k == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            self.at, self.on = e.globalPosition().toPoint(), False
        elif k == QEvent.MouseMove and self.at is not None:
            if not self.on and (e.globalPosition().toPoint() - self.at).manhattanLength() > QApplication.startDragDistance():
                self.on = True
                pix = b.pix or U.art(b.pic)
                QApplication.setOverrideCursor(QCursor(pix.scaled(72, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            return self.on
        elif k == QEvent.MouseButtonRelease and self.at is not None:
            was, self.at, self.on = self.on, None, False
            if was:
                QApplication.restoreOverrideCursor()
                b.setDown(False)
                self.p.dropped(b, e.globalPosition().toPoint())
                return True
        elif k == QEvent.Hide and self.on:
            QApplication.restoreOverrideCursor()
            self.at, self.on = None, False
        return False


class Thumbs(QObject):
    """Las miniaturas de las figuras de SCULPT, de una en una y en un hilo."""
    ready = Signal(str, QImage)

    def __init__(self, cfg: str, parent=None):
        super().__init__(parent)
        self.cfg, self.got, self._gen = cfg, {}, 0

    def want(self, rows: list[dict]) -> None:
        self._gen += 1
        gen, todo = self._gen, [r for r in rows if (r["id"], r["modified"]) not in self.got]

        def go():
            from sculpt import picture as PI
            for r in todo:
                if gen != self._gen:
                    return
                try:
                    im = PI.of(self.cfg, r)
                except Exception:                              # noqa: BLE001 - sin dibujo se puede elegir igual
                    im = None
                q = QImage()
                if im is not None:
                    im = np.ascontiguousarray(im)
                    q = QImage(im.data, im.shape[1], im.shape[0], im.shape[1] * 4, QImage.Format_RGBA8888).copy()
                self.got[r["id"], r["modified"]] = q
                try:
                    self.ready.emit(r["id"], q)
                except RuntimeError:                           # se ha cerrado la ventana
                    return
        if todo:
            threading.Thread(target=go, name="joya-figuras", daemon=True).start()

    def of(self, row: dict) -> QPixmap | None:
        q = self.got.get((row["id"], row["modified"]))
        return QPixmap.fromImage(q) if q is not None and not q.isNull() else None


def figures(cfg: str) -> list[dict]:
    from sculpt import store as SST
    return [r for r in SST.listing(cfg) if r["state"] == "ok" and r.get("parts")]


def pieces(cfg: str, here: str) -> list[dict]:
    import forms_pictures as FP3
    return [r for r in FP3.listing(cfg) if r["kind"] != "assembly" and r.get("features") and r["state"] == "ok" and r["id"] != here]


class Own(QDialog):
    """Elegir uno de tus diseños por su dibujo: figuras de SCULPT o piezas de FORMS."""

    def __init__(self, title: str, rows: list[dict], thumbs, parent=None):
        super().__init__(parent)
        self.rows, self.thumbs = rows, thumbs
        self.setWindowTitle(title)
        self.resize(720, 500)
        v = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Buscar por el nombre…"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._find)
        v.addWidget(self.search)
        g = self.grid = QListWidget()
        g.setViewMode(QListWidget.IconMode)
        g.setIconSize(QSize(128, 100))
        g.setGridSize(QSize(152, 138))
        g.setResizeMode(QListWidget.Adjust)
        g.setMovement(QListWidget.Static)
        g.setTextElideMode(Qt.ElideMiddle)
        for r in rows:
            it = QListWidgetItem(QIcon(icons.pixmap("cube", 40, T.FAINT)), r["name"])
            it.setData(Qt.UserRole, r["id"])
            it.setToolTip(r["name"])
            g.addItem(it)
        g.itemDoubleClicked.connect(lambda _i: self.accept())
        g.itemSelectionChanged.connect(lambda: self.ok.setEnabled(bool(g.selectedItems())))
        v.addWidget(g, 1)
        self.ok = U.act(tr("Añadir"), self.accept, "primary")
        self.ok.setEnabled(False)
        v.addWidget(U.row(VK.note(tr("Se copia: el diseño de fuera no se toca.")), None, U.act(tr("Cancelar"), self.reject), self.ok))
        thumbs.ready.connect(self._got)
        for r in rows:
            if (px := self._pix(r)) is not None:
                self._set(r["id"], px)
        thumbs.want(rows)

    def _pix(self, r) -> QPixmap | None:
        got = self.thumbs.of(r)
        return got.get("pixmap") if isinstance(got, dict) else got

    def _got(self, rid: str, x) -> None:
        px = x.get("pixmap") if isinstance(x, dict) else QPixmap.fromImage(x)
        if px is not None and not px.isNull():
            self._set(rid, px)

    def _set(self, rid: str, px: QPixmap) -> None:
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            if it.data(Qt.UserRole) == rid:
                ic = QIcon(px)
                ic.addPixmap(px, QIcon.Selected)               # Qt lo teñiría de azul al elegirlo
                it.setIcon(ic)

    def _find(self, text: str) -> None:
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            it.setHidden(text.strip().casefold() not in it.text().casefold())

    def chosen(self) -> dict | None:
        it = next(iter(self.grid.selectedItems()), None)
        return next((r for r in self.rows if it and r["id"] == it.data(Qt.UserRole)), None)


def shelf(cfg: str, parent):
    """Lo que hay en Library que se puede copiar aquí: solo diseños 3D."""
    from ai_order_files_ui import LibraryPicker

    class Shelf(LibraryPicker):
        LIMIT = 5000

        def refresh(self) -> None:
            super().refresh()
            self._gen += 1                                     # sin miniaturas: no son fotos
            keep = [i for i, a in enumerate(self.rows) if a["path"].lower().endswith(SC.EXTS)]
            for i in range(self.grid.count()):
                self.grid.item(i).setHidden(i not in keep)
                self.grid.item(i).setIcon(QIcon(icons.pixmap("cube", 40, T.FAINT)))
            if not keep:
                self.note.setText(tr("En Library no hay ningún archivo 3D con ese nombre. Los tuyos de FORMS y SCULPT, en sus botones."))
    d = Shelf(cfg, parent)
    d.grid.setSelectionMode(QListWidget.SingleSelection)
    return d


# ------------------------------------------------------------------ el panel
class Panel(QWidget):
    """Lo común: frase de arriba, reguladores, estado y «Quitar · Listo». Se queda puesto mientras dure la herramienta."""

    def __init__(self, ui, tool: str):
        super().__init__()
        self.ui, self.v, self.tool = ui, ui.v, tool
        self.setObjectName("fmTools")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(7)
        self.build()
        self.bad = VK.note("", "warn")
        self.again = U.act(tr("Calcularlo otra vez"), self.v.jewel_retry)
        self.off = U.act(tr("Quitar"), self.v.jewel_off)
        self.ok = U.act(tr("Listo"), lambda: self.v.jewel_done(), "primary")
        self.ok.setObjectName("jwDone")                        # el degradado de siempre: el marco pinta los demás del color del módulo
        self.ok.setStyleSheet(f"QPushButton#jwDone {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT_FILL}, stop:1 {T.VIOLET}); border: none; border-radius: 8px;"
                              f" color: {T.WHITE}; font-weight: 600; padding: 7px 16px; }} QPushButton#jwDone:hover {{ background: {T.ACCENT_HOVER}; }}"
                              f" QPushButton#jwDone:focus {{ border: 2px solid {T.TEXT_STRONG}; }}"
                              f" QPushButton#jwDone:disabled {{ background: {T.SURFACE_3}; color: {T.MUTED}; }}")
        for b in (self.off, self.ok):
            b.setMinimumHeight(32)
        self.foot = QWidget()                                  # debajo de lo que se desplaza: siempre a la vista
        self.foot.setObjectName("fmTools")
        f = QVBoxLayout(self.foot)
        f.setContentsMargins(0, 2, 4, 2)
        f.setSpacing(6)
        f.addWidget(self.bad)
        f.addWidget(self.again)
        h = QHBoxLayout()
        h.addWidget(self.off, 1)
        h.addWidget(self.ok, 1)
        f.addLayout(h)

    def picks(self, title: str, items, cols: int, height: int, key: str) -> U.Picks:
        self.lay.addWidget(U.title(tr(title)))
        w = U.Picks(COLOR, [(k, tr(n), p) for k, n, p in items], cols, height)
        w.picked.connect(lambda k: self.v.use_jewel(**{key: k}))
        self.lay.addWidget(w)
        return w

    def dial(self, name: str, lo, hi, step, key: str, unit: str = "mm", n: int = 2) -> U.Dial:
        w = U.Dial(COLOR, tr(name), lo, hi, step, unit, n)
        w.done.connect(lambda x, key=key: self.v.use_jewel(**{key: x}))
        self.lay.addWidget(w)
        return w

    @staticmethod
    def put(w: U.Dial, x) -> None:
        """Una medida con nombre (de los parámetros) se deja como está: el regulador no se mueve."""
        if isinstance(x, (int, float)) and not w.slider.isSliderDown() and not w.edit.hasFocus():
            w.set(float(x))

    def state(self) -> str:
        """«empty» sin colocar, «busy», «bad», «left» parado, «ok»."""
        v = self.v
        return "empty" if not v.jw["spot"] else "left" if v.jw_left else "busy" if not v.jewel_ready() else "bad" if v.trial_bad() else "ok"

    def sync(self) -> None:
        v, s = self.v, self.state()
        bad = v.trial_bad() if s == "bad" else ""
        self.bad.setVisible(bool(bad))
        if bad:
            from textos import claro
            self.bad.setText(tr(claro(bad)))
        self.again.setVisible(s == "left")
        self.off.setEnabled(bool(v.jw["spot"]))
        self.ok.setEnabled(s != "bad")
        self.ok.setText(tr("Listo") if not v.jw_wait else tr("Un momento…"))
        self.show_it(v.jw, s)

    def say(self, line, value: str, color: str = "", name: str = "") -> None:
        line.value.setText(value)
        line.value.setStyleSheet(f"color: {color or T.TEXT_STRONG}; font-weight: 600;")
        if name:
            line.name.setText(name)


class Add(Panel):
    def build(self) -> None:
        self.carry = Carry(self)
        self.more = False
        self.shapes = self.picks("Formas", [(k, SK.SHAPES[k][0], "suelta_" + k) for k in SHAPES] + [("more", "Más…", "")] + [(k, SK.SHAPES[k][0], "suelta_" + k) for k in LESS], 4, 74, "shape")
        self.shapes.picked.disconnect()
        self.shapes.picked.connect(self.pick_shape)
        for k, b in self.shapes.by.items():
            if k != "more":
                b.installEventFilter(self.carry)
        self.mine = QWidget()
        m = QVBoxLayout(self.mine)
        m.setContentsMargins(0, 0, 0, 0)
        m.setSpacing(7)
        self.all = U.act(tr("Ver todas"), self.all_figures, "small")
        m.addWidget(U.row(U.title(tr("Tuyas de SCULPT")), None, self.all))
        self.lay.addWidget(self.mine)
        self.mine_lay, self.figs, self.rows = m, None, None
        self.thumbs = Thumbs(self.v.cfg, self)
        self.thumbs.ready.connect(self._thumb)
        self.lay.addWidget(U.title(tr("De otro diseño 3D")))
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        for text, fn in (("De FORMS…", self.from_forms), ("De Library…", self.from_library), ("Un archivo…", self.from_file)):
            b = U.act(tr(text), fn)
            b.setStyleSheet("padding: 6px 4px;")
            h.addWidget(b, 1)
        self.lay.addWidget(box)
        self.lay.addWidget(VK.note(tr("STEP, STL, OBJ, 3MF o GLB. Se copia: el diseño de fuera no se toca.")))
        self.name = U.title("")
        self.lay.addWidget(self.name)
        self.size = self.dial("Tamaño", 0.5, 12, 0.05, "size")
        self.sink = self.dial("Hundida en el metal", 0, 3, 0.05, "sink")
        self.turn = self.dial("Girada", -180, 180, 5, "turn", "°", 0)
        self.rep = QPushButton()
        self.rep.setCursor(Qt.PointingHandCursor)
        self.rep.setAccessibleName(tr("Repetir"))
        self.rep.setStyleSheet(f"QPushButton {{ background: transparent; border: none; padding: 4px 0; color: {T.TEXT_STRONG}; font-weight: 600; text-align: right; }}"
                               f" QPushButton:hover, QPushButton:focus {{ color: {T.TEXT_STRONG}; text-decoration: underline; }}")
        self.menu = QMenu(self.rep)
        self.menu.aboutToShow.connect(self._times)
        self.rep.clicked.connect(lambda: self.menu.popup(self.rep.mapToGlobal(QPoint(0, self.rep.height()))))
        self.lay.addWidget(U.row(U.plain(tr("Repetir")), None, self.rep))
        self.gap = self.dial("Separación", 0, 5, 0.05, "gap")
        self.one = U.line(tr("Unida a la joya"), "")
        self.lay.addWidget(self.one)
        self.note = VK.note("")
        self.lay.addWidget(self.note)

    # --- elegir
    def pick_shape(self, k: str) -> None:
        if k == "more":
            self.more = not self.more
            return self.sync()
        self.v.use_jewel(shape=k)

    def dropped(self, b, at: QPoint) -> None:
        c = self.v.v
        p = c.mapFromGlobal(at)
        if not c.rect().contains(p):
            return self.sync()
        fig = next((r for r in self.rows or () if self.figs and self.figs.by.get(r["id"]) is b), None)
        if fig is None and b.key != self.v.jw["shape"]:
            self.v.jw = JW.change(self.v.jw, shape=b.key)      # sin probarla donde estaba la de antes
        if self.v.drop_on_jewel(p.x(), p.y(), fig is None) and fig:
            self.v.bring_jewel("sculpt", fig["id"], fig["name"])
        self.sync()

    def _figures(self) -> None:
        """Las dos últimas figuras; la lista se lee una vez, al coger la herramienta."""
        self.rows = figures(self.v.cfg)
        self.mine.setVisible(bool(self.rows))
        if self.figs:
            self.figs.hide()
            self.figs.deleteLater()
        top = self.rows[:2]
        self.figs = U.Picks(COLOR, [(r["id"], r["name"], "") for r in top], 2, 92)
        self.figs.picked.connect(lambda i: self.v.bring_jewel("sculpt", i, next(r["name"] for r in self.rows if r["id"] == i)))
        for r in top:
            self.figs.by[r["id"]].installEventFilter(self.carry)
            self.figs.by[r["id"]].set_pic(self.thumbs.of(r))
        self.mine_lay.addWidget(self.figs)
        self.all.setVisible(len(self.rows) > 2)
        self.thumbs.want(top)

    def _thumb(self, rid: str, im: QImage) -> None:
        if self.figs and rid in self.figs.by and not im.isNull():
            self.figs.by[rid].set_pic(QPixmap.fromImage(im))

    def _own(self, kind: str, title: str, rows: list[dict], thumbs) -> None:
        d = Own(title, rows, thumbs, self.window())
        if d.exec() and (r := d.chosen()):
            self.v.bring_jewel(kind, r["id"], r["name"])
        self.sync()

    def all_figures(self) -> None:
        self._own("sculpt", tr("Tus figuras de SCULPT"), figures(self.v.cfg), self.thumbs)

    def from_forms(self) -> None:
        rows = pieces(self.v.cfg, self.v.s.doc["id"])
        if not rows:
            return self.v.ui.say("Aún no tienes otras piezas guardadas en FORMS")
        self._own("forms", tr("Tus piezas de FORMS"), rows, self.v.pictures)

    def from_library(self) -> None:
        d = shelf(self.v.cfg, self.window())
        if d.exec():
            i = next((x.data(Qt.UserRole) for x in d.grid.selectedItems()), None)
            if i is not None:
                self.v.bring_jewel("file", d.rows[i]["path"], d.rows[i]["name"])

    def from_file(self) -> None:
        import os
        p = QFileDialog.getOpenFileName(self.window(), tr("Un diseño 3D para la joya"), "", SC.masks())[0]
        if p:
            self.v.bring_jewel("file", p, os.path.basename(p))

    def _times(self) -> None:
        m, q = self.menu, self.v.jw
        m.clear()

        def add(text, on, **k):
            a = m.addAction(text, lambda: self.v.use_jewel(**k))
            a.setCheckable(True)
            a.setChecked(on)
        n, both, ring = q["count"], q["both"], q["round"]
        add(tr("Solo una"), n == 1 and not both and not ring, count=1, both=False, round=False)
        add(tr("Una a cada lado"), n == 1 and both and not ring, count=1, both=True, round=False)
        m.addSeparator()
        for k in (2, 3, 4, 5, 6):
            add(tr("{} a cada lado").format(k), n == k and both and not ring, count=k, both=True, round=False)
        m.addSeparator()
        for k in (2, 3, 5, 8, 12):
            add(tr("{} en fila").format(k), n == k and not both and not ring, count=k, both=False, round=False)
        add(tr("Toda la vuelta"), ring, round=True, count=1, both=False, shrink=1)
        if n > 1 and not ring:
            m.addSeparator()
            add(tr("Iguales"), q["shrink"] == 1, shrink=1)
            add(tr("Cada vez menores"), q["shrink"] != 1, shrink=0.8)

    # --- enseñarlo
    def show_it(self, m: dict, s: str) -> None:
        if self.rows is None:
            self._figures()
        self.shapes.set(m["shape"])
        more = self.more or m["shape"] in LESS
        for k in LESS:
            self.shapes.by[k].setVisible(more)
        self.shapes.by["more"].setText(tr("Menos") if more else tr("Más…"))
        src = m["source"] or {}
        self.figs.set(next((r["id"] for r in self.rows if m["shape"] == "own" and r["path"] == src.get("path")), ""))
        self.name.setText((tr("Lo elegido: ") + SK.name(m)).upper())
        self.put(self.size, m["size"])
        self.put(self.sink, m["sink"])
        self.put(self.turn, m["turn"])
        self.put(self.gap, m["gap"])
        self.turn.setVisible(m["shape"] in TURNED)
        self.gap.setVisible(m["count"] > 1 or m["round"])
        self.rep.setText(times(m) + "  ▾")
        got = self.v.jewel_got()
        text, color = {"empty": (tr("aún sin poner"), T.MUTED), "busy": (tr("uniéndola…"), T.MUTED), "left": (tr("sin calcular"), T.WARN), "bad": (tr("no se puede"), T.WARN)}.get(s, ("", ""))
        if got:
            text, color = (tr("✓ una sola pieza"), T.OK) if got["solids"] == 1 else (tr("hay algo suelto: húndela más"), T.WARN)
        self.say(self.one, text, color)
        self.note.setText("\n".join(tr(n) for n in m["notes"]))
        self.note.setVisible(bool(m["notes"]))


class Stone(Panel):
    def build(self) -> None:
        self.cut = self.picks("Forma", [(k, n, "forma_" + k) for k, n in CUTS], 5, 66, "cut")
        self.gem = self.picks("Cuál es", [(k, n, "gema_" + k) for k, n in STONES], 5, 62, "gem")
        self.hold = self.picks("Cómo se engasta", HOLDS, 4, 82, "hold")
        self.many = self.picks("Cuántas", MANY, 4, 82, "many")
        self.size = self.dial("Tamaño", 0.8, 8, 0.05, "w")
        self.gap = self.dial("Separación", 0.05, 1.5, 0.01, "gap")
        self.long = self.dial("Largo", 2, 60, 0.5, "long_", n=1)
        self.wide = self.dial("Ancho", 1, 30, 0.5, "wide_", n=1)
        self.span = QWidget()
        h = QHBoxLayout(self.span)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)
        for w in (self.long, self.wide):
            w.edit.setFixedWidth(80)
            h.addWidget(w, 1)
        self.lay.addWidget(self.span)
        for w, i in ((self.long, 0), (self.wide, 1)):
            w.done.disconnect()
            w.done.connect(lambda x, i=i: self.v.use_jewel(zone=[x, self.v.jw["zone"][1]] if i == 0 else [self.v.jw["zone"][0], x]))
        self.both = U.Segments(COLOR, [("", tr("A un lado")), ("1", tr("A los dos lados"))])
        self.both.picked.connect(lambda k: self.v.use_jewel(both=bool(k)))
        self.lay.addWidget(self.both)
        self.sum = U.line("", "")
        self.lay.addWidget(self.sum)
        self.note = VK.note("")
        self.lay.addWidget(self.note)

    def show_it(self, m: dict, s: str) -> None:
        self.cut.set(m["cut"])
        self.gem.set(m["gem"])
        self.hold.set(m["hold"])
        self.many.set(m["many"])
        rail = self.hold.by["rail"]
        rail.setEnabled(JW.rail_ok(m))
        rail.setToolTip("" if rail.isEnabled() else tr("El carril es para una fila o la vuelta entera del aro"))
        self.put(self.size, m["w"])
        self.put(self.gap, m["gap"])
        self.gap.setVisible(m["many"] != "one")
        for w, x in ((self.long, m["zone"][0]), (self.wide, m["zone"][1])):
            self.put(w, x)
        self.span.setVisible(m["many"] == "zone")
        self.both.setVisible(m["many"] == "row")
        self.both.set("1" if m["both"] else "")
        got = self.v.jewel_got()
        if got:
            n, c = len(got["at"]), JW.carats(got)
            self.say(self.sum, "" if c is None else U.num(c) + " ct", name=tr("1 piedra") if n == 1 else tr("{} piedras").format(n))
        else:
            self.say(self.sum, {"busy": tr("engastando…"), "left": tr("sin calcular"), "bad": tr("no se puede")}.get(s, ""), T.WARN if s in ("bad", "left") else T.MUTED,
                     tr("Toca el metal") if s == "empty" else tr("Piedras"))
        self.note.setText(self.words(m, s, got))
        self.note.setVisible(bool(self.note.text()))

    def words(self, m: dict, s: str, got) -> str:
        """Una frase con lo que se ha hecho y cómo cambiarlo; y lo que no ha cabido, siempre."""
        if s == "empty":
            return {"round": tr("Toca el aro para darle la vuelta entera, o una piedra para rodearla."), "zone": tr("Toca el centro de lo que quieres cubrir."),
                    "row": tr("Toca donde empieza la fila.")}.get(m["many"], tr("Toca el sitio donde la quieres."))
        if s == "busy" and m["many"] in ("round", "zone"):
            return tr("Con muchas piedras puede tardar cerca de un minuto. Puedes pararlo con «Cancelar».")
        if not got:
            return ""
        out = {"one": tr("Tócala otra vez con «Piedra» para moverla o cambiarla."), "row": tr("Arrastra los extremos de la fila para poner más o menos.") if m["both"] else tr("Arrastra el extremo de la fila para poner más o menos."),
               "zone": tr("Arrastra los bordes para cubrir más o menos. Si cambias la talla o el tamaño, se vuelven a repartir."),
               "round": tr("Sigue a la piedra del centro: si la cambias, el círculo se rehace.") if m["about"] is not None else tr("La vuelta entera. Si cambias la talla, se vuelven a repartir.")}[m["many"]]
        if m["hold"] == "rail":
            out = tr("Sin nada que se enganche. Las paredes se cierran sobre las piedras.") + " " + out
        more = GM.say(got)[1]
        self.sum.setToolTip(tr(more))
        return out + ("\n" + tr(more) if got["skipped"] or got["bend"] > BEND or (got["under"] or 9) < THIN else "")


def brief(ui, f: dict) -> bool:
    """Una forma o unas piedras elegidas en el árbol: qué son y «Cambiar…», que abre su panel. False = no son de aquí."""
    v = ui.v
    m = JW.of(f) if f["type"] == "stick" or f["type"] == "gems" and v.is_jewel() else None
    if m is None:
        return False
    if m["tool"] == JW.ADD:
        ui._row("Qué es", QLabel(SK.name(m)))
        ui._row("Repetir", QLabel(times(m)))
    else:
        got = ((v.s.result or {}).get("gems") or {}).get(f["id"])
        ui._row("Piedras", QLabel(str(len(got["at"])) if got else "—"))
    from forms_view import num
    x = m["size"] if m["tool"] == JW.ADD else m["w"]
    ui._row("Tamaño", QLabel(num(x) + " mm" if isinstance(x, (int, float)) else str(x)))
    b = U.act(tr("Cambiar…"), lambda: v.open_jewel(f["id"]))
    b.setMinimumHeight(30)
    b.setEnabled(v.has_engine)
    ui.p_lay.addWidget(b)
    return True


def fill(ui) -> None:
    """El panel de la herramienta en la mano; el mismo mientras no se cambie, para no perder el sitio ni el foco."""
    p = getattr(ui, "jw_panel", None)
    if p is None or p.tool != ui.v.tool:
        drop(ui)
        ui._clear()
        p = ui.jw_panel = (Add if ui.v.tool == JW.ADD else Stone)(ui, ui.v.tool)
        ui.p_lay.addWidget(p)
        ui.std.layout().addWidget(p.foot)
        ui.p_lay.addStretch(1)
        ui.sel_lbl = None
    p.sync()


def drop(ui) -> None:
    p = getattr(ui, "jw_panel", None)
    ui.jw_panel = None
    if p is not None:
        if hasattr(p, "thumbs"):
            p.thumbs._gen += 1
        for w in (p.foot, p):
            w.hide()
            w.deleteLater()
