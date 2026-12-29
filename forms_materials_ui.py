"""De qué está hecha la pieza (D-293, lámina FormsMaterial): el buscador de materiales, el de los tuyos y la ficha que va en las propiedades de FORMS.
La biblioteca es `render3d.materials`, la misma de RENDER; ponerlo en la receta, `forms.materials`."""
from __future__ import annotations

import html

from PySide6.QtCore import QEvent, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QToolButton, QVBoxLayout,
                               QWidget)

import render_icons as RI
import shell_inside_old as OLD
import theme as T
from forms import materials as FM
from forms_canvas import ACCENT
from forms_panels import QSS, button, label, put, tr
from render3d import materials as MT
from textos import claro

KINDS = ("Metal", "Madera", "Plástico", "Cristal", "Piedra", "Tela y cuero", "Pintura", "Joyería", "Luz")
GROUPS = (("fav", "Favoritos"), ("shop", "Los de mi taller"), ("mine", "Los míos"))
STYLE = QSS + f"""
QDialog {{ background: {T.SURFACE}; }}
QPushButton#mtGroup {{ background: transparent; border: 0; border-radius: 7px; color: {T.TEXT_SOFT}; text-align: left; padding: 0 9px; min-height: 30px; font-size: 13px; }}
QPushButton#mtGroup:hover {{ background: {T.SURFACE_2}; color: {RI.STRONG}; }}
QPushButton#mtGroup:checked {{ background: {RI.veil(ACCENT, 36)}; color: {RI.STRONG}; font-weight: 700; }}
QPushButton#mtGroup:focus {{ border: 1px solid {ACCENT}; }}
QWidget#mtHost {{ background: transparent; }}
QPushButton#mtCard {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QPushButton#mtCard:hover {{ border-color: {T.EDGE_HOVER}; }}
QPushButton#mtCard:checked, QPushButton#mtCard:focus {{ border: 2px solid {ACCENT}; }}
QToolButton#mtStar {{ background: transparent; border: 0; border-radius: 6px; font-size: 17px; color: {T.MUTED}; }}
QToolButton#mtStar:hover {{ background: {T.SURFACE_3}; }}
QToolButton#mtStar:checked {{ color: {T.WARN}; }}
QPushButton#mtNow {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; text-align: left; }}
QPushButton#mtNow[empty="true"] {{ background: transparent; border: 1px dashed {T.EDGE}; }}
QPushButton#mtNow:hover, QPushButton#mtNow:focus {{ border-color: {ACCENT}; }}
"""


def amount(v: float | None) -> str:
    """7850 → «7.850 kg/m³»."""
    if v is None:
        return tr("sin densidad")
    t = f"{v:,.1f}".removesuffix(".0")
    return t.replace(",", "·").replace(".", ",").replace("·", ".") + " kg/m³"


def density_of(m: dict) -> float | None:
    return (MT.fact(m, "density") or {}).get("value")


def ball_of(m: dict, px: int, samples=None):
    """La muestra de RENDER si ya está hecha; si no, una esfera de su color."""
    from render_panels import ball
    x = m["material"]
    pm = samples.get(m) if samples else None
    if pm is None or pm.isNull():
        pm = ball(x.get("color", "#CCCCCC"), x.get("metallic", 0), x.get("roughness", 0.5))
    k = pm.devicePixelRatio()
    out = pm.scaled(round(px * 2), round(px * 2), Qt.KeepAspectRatio, Qt.SmoothTransformation) if pm.width() / k != px else pm
    out.setDevicePixelRatio(2 if out is not pm else k)
    return out


class Card(QPushButton):
    starred = Signal(bool)
    opened = Signal()

    def __init__(self, m: dict, fav: bool, samples):
        super().__init__()
        self.m = m
        self.setObjectName("mtCard")
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setFixedSize(136, 146)
        d = density_of(m)
        self.setAccessibleName(f"{m['name']}, {amount(d)}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(11, 10, 11, 9)
        lay.setSpacing(3)
        self.pic = QLabel()
        self.pic.setFixedSize(56, 56)
        self.show_pic(samples)
        name = label(m["name"], "fmBody")
        name.setStyleSheet(f"color: {RI.STRONG}; font-weight: 700;")
        self.say = label(amount(d))
        if d is None:
            self.say.setStyleSheet(f"color: {T.WARN};")
        for w in (self.pic, name, self.say):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(w)
        lay.addStretch(1)
        self.star = QToolButton(self)
        self.star.setObjectName("mtStar")
        self.star.setCheckable(True)
        self.star.setGeometry(104, 6, 26, 26)
        self.star.setFocusPolicy(Qt.TabFocus)
        self.star.clicked.connect(self._star)
        put(self.star, fav)
        self._draw()

    def show_pic(self, samples) -> None:
        self.pic.setPixmap(ball_of(self.m, 56, samples))

    def _draw(self) -> None:
        on = self.star.isChecked()
        self.star.setText("★" if on else "☆")
        self.star.setToolTip(tr("Quitar de favoritos") if on else tr("Añadir a favoritos"))
        self.star.setAccessibleName(self.star.toolTip() + ": " + self.m["name"])

    def _star(self, on: bool) -> None:
        self._draw()
        self.starred.emit(on)

    def mouseDoubleClickEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self.opened.emit()


class MaterialsDialog(QDialog):
    """`chosen` = la ficha elegida al aceptar."""

    COLS = 3

    def __init__(self, parent, cfg: str, now: str = "", act: str = "", some: str = "", whole: bool = True):
        """`some` = lo que hay elegido, dicho en palabras: entonces se elige entre eso y toda la pieza (`whole`)."""
        super().__init__(parent)
        from render_panels import Samples
        self.cfg, self.lib = cfg, MT.Library(cfg)
        self.act, self.whole = act, whole or not some
        self.group, self.m, self.chosen, self.cards = "", None, None, {}
        self.setWindowTitle(tr("Materiales"))
        self.setStyleSheet(STYLE)
        self.resize(930, 620)
        self.samples = Samples(self, self._sample)
        out = QVBoxLayout(self)
        out.setContentsMargins(20, 16, 20, 16)
        out.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(14)
        top.addWidget(label("Materiales", "fmTitle", False))
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Buscar: acero, roble, EN 10025…"))
        self.find.setAccessibleName(tr("Buscar un material"))
        self.find.setClearButtonEnabled(True)
        self.find.setMinimumHeight(34)
        self.find.textChanged.connect(lambda _t: self.fill())
        self.find.installEventFilter(self)
        top.addWidget(self.find, 1)
        out.addLayout(top)
        mid = QHBoxLayout()
        mid.setSpacing(16)
        out.addLayout(mid, 1)
        left = QWidget()
        left.setFixedWidth(178)
        lf = QVBoxLayout(left)
        lf.setContentsMargins(0, 0, 0, 0)
        lf.setSpacing(1)
        self.groups = {}
        for k, t in (("", "Todos"), *GROUPS, (None, ""), *((k, k) for k in KINDS)):
            if k is None:
                ln = QFrame()
                ln.setFixedHeight(1)
                ln.setStyleSheet(f"background: {T.LINE};")
                lf.addSpacing(6)
                lf.addWidget(ln)
                lf.addSpacing(6)
                continue
            b = QPushButton()
            b.setObjectName("mtGroup")
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setProperty("text0", tr(t))
            h = QHBoxLayout(b)
            h.setContentsMargins(9, 0, 9, 0)
            h.addStretch(1)
            n = label("", "fmHint", False)
            n.setAttribute(Qt.WA_TransparentForMouseEvents)
            h.addWidget(n)
            b.setText(("★  " if k == "fav" else "") + tr(t))
            b.clicked.connect(lambda _=0, k=k: self.show_group(k))
            lf.addWidget(b)
            self.groups[k] = (b, n)
        lf.addStretch(1)
        mid.addWidget(left)
        self.area = QScrollArea()
        self.area.setObjectName("fmScroll")
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setMinimumWidth(self.COLS * 146 + 16)
        mid.addWidget(self.area, 1)
        side = QWidget()
        side.setFixedWidth(256)
        self.side = QVBoxLayout(side)
        self.side.setContentsMargins(0, 0, 0, 0)
        self.side.setSpacing(8)
        mid.addWidget(side)
        if some:
            seg = QFrame()
            seg.setObjectName("fmSeg")
            h = QHBoxLayout(seg)
            h.setContentsMargins(3, 3, 3, 3)
            h.setSpacing(2)
            self.to = {}
            for t, k in (("Toda la pieza", True), ("Lo elegido", False)):
                b = self.to[k] = QPushButton(tr(t))
                b.setCheckable(True)
                b.setAutoDefault(False)
                b.clicked.connect(lambda _=0, k=k: self.put_to(k))
                h.addWidget(b, 1)
            self.side.addWidget(seg)
            self.to_say = label(some)
            self.side.addWidget(self.to_say)
        head = QHBoxLayout()
        self.pic = QLabel()
        self.pic.setFixedSize(56, 56)
        head.addWidget(self.pic)
        v = QVBoxLayout()
        self.name, self.what = label("", "fmTitle"), label("")
        v.addWidget(self.name)
        v.addWidget(self.what)
        head.addLayout(v, 1)
        self.side.addLayout(head)
        self.facts = QWidget()
        self.fg = QGridLayout(self.facts)
        self.fg.setContentsMargins(0, 4, 0, 0)
        self.fg.setHorizontalSpacing(10)
        self.fg.setVerticalSpacing(8)
        self.fg.setColumnStretch(1, 1)
        self.side.addWidget(self.facts)
        self.note = label("")
        self.side.addWidget(self.note)
        self.have = QCheckBox(tr("Lo tengo en el taller"))
        self.have.clicked.connect(self._have)
        self.side.addWidget(self.have)
        self.side.addStretch(1)
        self.b_write = button("Escribir la densidad", self.write_density)
        self.b_own = button("Hacer uno mío a partir de este…", self.make_own)
        self.b_drop = button("Borrar este material mío", self.drop)
        for b in (self.b_write, self.b_own, self.b_drop):
            b.setAutoDefault(False)
            b.setMinimumHeight(32)
            self.side.addWidget(b)
        foot = QHBoxLayout()
        foot.addWidget(label("Es la misma biblioteca en FORMS, SCULPT y RENDER."), 1)
        no = button("Cancelar", self.reject)
        no.setAutoDefault(False)
        self.ok = button(act or "Poner a toda la pieza", self.accept, "Intro", True)
        self.ok.setDefault(True)
        foot.addWidget(no)
        foot.addWidget(self.ok)
        out.addLayout(foot)
        if some:
            self.put_to(self.whole)
        got = self.lib.named(now)
        self.m = got
        self.show_group("shop" if not got and self.lib.marks()["shop"] else got["kind"] if got and got["kind"] in KINDS else "")
        self.find.setFocus()
        OLD.wear(self, "forms")                          # con el marco nuevo, su letra, sus medidas y el color de FORMS

    def put_to(self, whole: bool) -> None:
        self.whole = whole
        for k, b in self.to.items():
            put(b, k == whole)
        self.to_say.setVisible(not whole)
        self.ok.setText(tr("Poner a toda la pieza" if whole else "Poner a lo elegido"))

    # --- lo que se enseña
    def show_group(self, k: str) -> None:
        self.group = k
        self.fill()

    def fill(self) -> None:
        self.samples.todo.clear()
        text, marks = self.find.text(), self.lib.marks()
        for k, (b, n) in self.groups.items():
            put(b, k == self.group)
            c = len(self.lib.search(text, k))
            n.setText(str(c))
            b.setAccessibleName(f"{b.property('text0')}, {c}")
        items = self.lib.search(text, self.group)
        if self.m is None or self.m["id"] not in {m["id"] for m in items}:
            self.m = items[0] if items else None
        host = QWidget()
        host.setObjectName("mtHost")
        g = QGridLayout(host)
        g.setContentsMargins(2, 2, 8, 2)
        g.setSpacing(10)
        self.cards = {}
        for i, m in enumerate(items):
            c = Card(m, m["id"] in marks["fav"], self.samples)
            c.clicked.connect(lambda _=0, m=m: self.pick(m))
            c.opened.connect(self.accept)
            c.starred.connect(lambda on, m=m: self._mark(m, "fav", on))
            c.installEventFilter(self)
            g.addWidget(c, i // self.COLS, i % self.COLS)
            self.cards[m["id"]] = c
        if not items:
            t = ({"fav": "Aún no tienes favoritos. Márcalos con la estrella.", "shop": "Aún no has dicho cuáles tienes. Elige uno y marca «Lo tengo en el taller».",
                  "mine": "Aún no has hecho ninguno. Elige uno y pulsa «Hacer uno mío a partir de este…»."}.get(self.group, "") if not text.strip() else "") or "No hay ninguno que se llame así."
            g.addWidget(label(t, "fmBody"), 0, 0, 1, self.COLS)
        g.setRowStretch(len(items) // self.COLS + 1, 1)
        g.setColumnStretch(self.COLS, 1)
        self.area.setWidget(host)
        self.card()
        if self.m and self.m["id"] in self.cards:
            c = self.cards[self.m["id"]]
            host.adjustSize()
            self.area.ensureWidgetVisible(c, 0, 20)

    def pick(self, m: dict) -> None:
        self.m = m
        self.card()

    def card(self) -> None:
        m = self.m
        for i, c in self.cards.items():
            put(c, m is not None and i == m["id"])
        while self.fg.count():
            w = self.fg.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        for w in (self.pic, self.name, self.what, self.note, self.have, self.b_own, self.ok):
            w.setVisible(m is not None)
        self.b_write.setVisible(m is not None and density_of(m) is None)
        self.b_drop.setVisible(bool(m and m["mine"]))
        if m is None:
            return
        self.pic.setPixmap(ball_of(m, 56, self.samples))
        self.name.setText(m["name"])
        base = m.get("base_name")
        kind = tr(m["kind"]) if m["kind"] != MT.MINE else tr("Mío")
        self.what.setText(kind + (f" · {tr('parte de')} «{base}»" if base else f" · {tr('se ve como')} «{m['looks']}»" if m.get("looks") else ""))
        for r, (k, t, unit) in enumerate((("density", "Densidad", ""), ("yield", "Límite elástico", " MPa"))):
            d = MT.fact(m, k)
            self.fg.addWidget(label(t, "fmHint", False), r, 0, Qt.AlignTop)
            if d:
                src, much = html.escape(d["source"]), amount(d["value"]) if k == "density" else f"{d['value']:g}".replace(".", ",") + unit
                if d["url"].startswith("https://"):
                    src = f"<a href='{html.escape(d['url'], True)}' style='color: {T.MUTED};'>{src}</a>"
                v = QLabel(f"<b style='color: {RI.STRONG};'>{much}</b><br>"
                           f"<span style='color: {T.MUTED}; font-size: 12px;'>{src or tr('Sin fuente')}</span>")
                v.linkActivated.connect(lambda u: QDesktopServices.openUrl(QUrl(u)))
            else:
                v = QLabel(f"<span style='color: {T.WARN};'>{tr('No lo sabemos')}</span><br><span style='color: {T.MUTED}; font-size: 12px;'>{tr('Vacío hasta tener una fuente')}</span>")
            v.setWordWrap(True)
            v.setObjectName("fmBody")
            self.fg.addWidget(v, r, 1)
        self.note.setText(tr(m.get("note") or ""))
        self.note.setVisible(bool(m.get("note")))
        put(self.have, m["id"] in self.lib.marks()["shop"])

    def _sample(self, lib_id: str, _pm) -> None:
        if lib_id in self.cards:
            self.cards[lib_id].show_pic(self.samples)
        if self.m and self.m["id"] == lib_id:
            self.pic.setPixmap(ball_of(self.m, 56, self.samples))

    # --- marcar y hacer uno propio
    def _mark(self, m: dict, what: str, on: bool) -> None:
        self.lib.mark(m["id"], what, on)
        if self.group == what:
            self.fill()
        else:
            for k in MT.MARKS:
                self.groups[k][1].setText(str(len(self.lib.search(self.find.text(), k))))

    def _have(self, on: bool) -> None:
        if self.m:
            self._mark(self.m, "shop", on)

    def _own_dialog(self, m: dict, edit: bool):
        return OwnDialog(self, self.lib, m, edit)

    def make_own(self) -> None:
        self._own(False)

    def write_density(self) -> None:
        """La de uno tuyo se escribe en él; la de uno incluido, en uno tuyo que sale de él."""
        self._own(bool(self.m and self.m["mine"]))

    def _own(self, edit: bool) -> None:
        if not self.m:
            return
        d = self._own_dialog(self.m, edit)
        if d.exec() == QDialog.Accepted:
            self.m = self.lib.get(d.made)
            self.find.blockSignals(True)
            self.find.clear()
            self.find.blockSignals(False)
            self.show_group("mine")

    def _ask(self, text: str) -> bool:
        from PySide6.QtWidgets import QMessageBox
        return QMessageBox.question(self, "FORMS", text) == QMessageBox.Yes

    def drop(self) -> None:
        if self.m and self.m["mine"] and self._ask(tr("¿Borrar «{}»? Las piezas que ya lo llevan lo conservan.").format(self.m["name"])):
            self.lib.delete(self.m["id"])
            self.m = None
            self.fill()

    # --- teclado y cierre
    def eventFilter(self, o, e) -> bool:
        if e.type() == QEvent.KeyPress and self.cards:
            ids = list(self.cards)
            at = ids.index(self.m["id"]) if self.m and self.m["id"] in ids else 0
            step = {Qt.Key_Down: self.COLS, Qt.Key_Up: -self.COLS}.get(e.key(), 0)
            if o is not self.find:
                step = step or {Qt.Key_Left: -1, Qt.Key_Right: 1}.get(e.key(), 0)
                if e.key() in (Qt.Key_Return, Qt.Key_Enter):
                    self.pick(o.m)
                    self.accept()
                    return True
            if step:
                c = self.cards[ids[min(len(ids) - 1, max(0, at + step))]]
                self.pick(c.m)
                self.area.ensureWidgetVisible(c, 0, 20)
                if o is not self.find:
                    c.setFocus()
                return True
        return super().eventFilter(o, e)

    def accept(self) -> None:
        if self.m:
            self.chosen = self.m
            super().accept()

    def done(self, r: int) -> None:
        self.samples.stop()
        super().done(r)


class OwnDialog(QDialog):
    """Un material tuyo a partir de otro (o el tuyo, para corregirlo). `made` = su id."""

    def __init__(self, parent, lib: MT.Library, m: dict, edit: bool = False):
        super().__init__(parent)
        self.lib, self.m, self.edit, self.made = lib, m, edit, ""
        self.setWindowTitle(tr("Un material tuyo"))
        self.setStyleSheet(STYLE)
        OLD.wear(self, "forms")                          # con el marco nuevo, su letra, sus medidas y el color de FORMS
        self.setMinimumWidth(420)
        out = QVBoxLayout(self)
        out.setContentsMargins(20, 16, 20, 16)
        out.setSpacing(10)
        out.addWidget(label(m["name"] if edit else "Un material tuyo", "fmTitle"))
        if not edit:
            out.addWidget(label(f"{tr('Parte de')}: {m['name']}"))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        d = MT.fact(m, "density")
        self.name = QLineEdit(m["name"] if edit else tr("{} mío").format(m["name"]))
        self.density = QLineEdit(amount(d["value"]).removesuffix(" kg/m³") if d else "")
        self.density.setPlaceholderText(tr("vacía: no se podrá pesar"))
        self.source = QLineEdit(d["source"] if d else "")
        self.source.setPlaceholderText(tr("La ficha del proveedor, una norma…"))
        for i, (t, e) in enumerate((("Nombre", self.name), ("Densidad, en kg/m³", self.density), ("De dónde sale", self.source))):
            g.addWidget(label(t, "fmHint", False), i, 0)
            e.setAccessibleName(tr(t))
            e.setMinimumHeight(32)
            g.addWidget(e, i, 1)
        out.addLayout(g)
        self.bad = label("")
        self.bad.setStyleSheet(f"color: {T.DANGER};")
        self.bad.hide()
        out.addWidget(self.bad)
        foot = QHBoxLayout()
        foot.addWidget(label("Aparece en «Los míos», también en SCULPT y en RENDER."), 1)
        no = button("Cancelar", self.reject)
        no.setAutoDefault(False)
        ok = button("Guardar el material", self.accept, "Intro", True)
        ok.setDefault(True)
        foot.addWidget(no)
        foot.addWidget(ok)
        out.addLayout(foot)
        (self.density if d is None else self.name).setFocus()

    def accept(self) -> None:
        t, s = self.density.text().strip(), self.source.text().strip()
        try:
            if t and MT.number(t) is None:
                raise ValueError("La densidad es un número mayor que cero, en kg/m³")
            was = MT.fact(self.m, "density")
            if was and t and MT.number(t) != was["value"] and s == was["source"]:
                s = ""                                             # otra cifra ya no sale de esa fuente
            if self.edit:
                self.lib.set_density(self.m["id"], t, s, self.name.text())
                self.made = self.m["id"]
            else:
                self.made = self.lib.make(self.m["id"], self.name.text())
                self.lib.set_density(self.made, t, s)
        except (ValueError, OSError) as e:
            self.bad.setText(tr(claro(e)))
            self.bad.show()
            return
        super().accept()


class NowCard(QPushButton):
    """El material que lleva, en las propiedades: clic = cambiarlo."""

    def __init__(self, lib: MT.Library, part: dict, names: list[str], fn):
        super().__init__()
        self.setObjectName("mtNow")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(58)
        self.setStyleSheet(STYLE)
        name = names[0] if len(names) == 1 else ""
        m = lib.named(name)
        known = FM.densities(lib, part)
        if name:
            big, small, bad = name, amount(known.get(name)), name not in known
        elif len(names) > 1:
            lack = [n for n in names if n not in known]
            big, small, bad = tr("{} materiales").format(len([n for n in names if n])), tr("a algo le falta el material o su densidad") if lack else tr("cada cosa, el suyo"), bool(lack)
        else:
            big, small, bad = tr("Sin material"), tr("Aún no se puede pesar"), False
        self.setProperty("empty", names in ([], [""]))
        h = QHBoxLayout(self)
        h.setContentsMargins(11, 8, 11, 8)
        h.setSpacing(11)
        pic = QLabel()
        pic.setFixedSize(36, 36)
        if m:
            pic.setPixmap(ball_of(m, 36))
        else:
            pic.setStyleSheet(f"border: 1px dashed {T.EDGE}; border-radius: 18px;")
        v = QVBoxLayout()
        v.setSpacing(1)
        a, b = label(big, "fmBody"), label(small)
        a.setStyleSheet(f"color: {RI.STRONG}; font-weight: 700;")
        if bad:
            b.setStyleSheet(f"color: {T.WARN};")
        v.addWidget(a)
        v.addWidget(b)
        h.addWidget(pic)
        h.addLayout(v, 1)
        for w in (pic, a, b):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAccessibleName(f"{tr('Material')}: {big}. {small}")
        self.setToolTip(tr("Elegir el material"))
        self.clicked.connect(lambda _=0: fn())

    def sizeHint(self) -> QSize:
        return self.layout().sizeHint().expandedTo(QSize(120, 58))
