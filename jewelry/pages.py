"""Las pantallas de Joyería (Qt): elegir con qué se empieza, Diseño (con «Una joya, tres medidas») y Revisar (con «Ir al sitio» y Mi taller).

Láminas aprobadas: Joyeria (D-358) y la galería de Joyeria3 (D-368). Aquí no se calcula nada: se pregunta a la ventana (`view.JewelryView`).
"""
from __future__ import annotations

import json
import os
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout,
                               QWidget)

import theme as T
import ui as UI
import workspaces.view_kit as VK
from textos import coma

from . import checks as C
from . import checks_pieces as CP
from . import fixes as F
from . import gems as G
from . import gems_side as GS
from . import hand as HD
from . import hand_page as HP
from . import pieces as PC
from . import pieces_page as PP
from . import quick_pieces as QP
from . import rings as R
from . import shop as SH
from . import sizes as SZ
from . import stage as S
from . import stones as ST
from . import ui_kit as U
from . import versions as V
from . import words as W

MODELS = os.path.join(os.path.dirname(U.ART), "modelos.json")
VERSIONS = [("finished", "Terminada"), ("cast", "Fundida"), ("print", "Para imprimir")]
CAPTION = {"finished": "Es la joya acabada, como la llevará el cliente", "cast": "Como sale de fundir: con el metal que se irá al pulir",
           "print": "El modelo de cera: la fundida, agrandada lo que encoge el metal"}
HINT = "Los colores dicen cómo está cada parte de la joya terminada."


def models() -> dict:
    with open(MODELS, encoding="utf-8") as f:
        return json.load(f)


def column(parent=None, margins=(0, 0, 0, 0), spacing: int = 8) -> tuple[QWidget, QVBoxLayout]:
    w = QWidget(parent)
    v = QVBoxLayout(w)
    v.setContentsMargins(*margins)
    v.setSpacing(spacing)
    return w, v


class Side(QWidget):
    """Lo de la derecha, que se rehace entero."""

    def __init__(self):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(8)

    def fill(self, *widgets) -> None:
        VK.clear_layout(self.lay)
        for w in widgets:
            self.lay.addWidget(w)
            if not w.testAttribute(Qt.WA_WState_ExplicitShowHide):
                w.show()                                       # Qt lo enseña un paso después: mientras, no cuenta y el panel se medía vacío


# ------------------------------------------------------------------ empezar
class GalleryPage(QWidget):
    def __init__(self, view):
        super().__init__()
        self.v, self.cur, self.what = view, "", "all"
        self.models = {m["id"]: m for m in models()["models"]}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.pages = QStackedWidget()
        outer.addWidget(self.pages)
        self.start = PP.StartPage(view, lambda: self.open("all"), lambda: self.open("mine"))
        self.pages.addWidget(self.start)
        self.body = QWidget()
        self.pages.addWidget(self.body)
        lay = QHBoxLayout(self.body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        left, v = column(margins=(18, 14, 18, 14), spacing=10)
        h1 = QLabel("Elige con qué empiezas")
        h1.setObjectName("h1")
        self.b_back = U.act("‹ " + PP.ASK, lambda: self.pages.setCurrentIndex(0), "flat")
        v.addWidget(U.row(self.b_back, h1, U.plain("Todo se puede cambiar después"), None))
        self.chips = {}
        for k, t in (("all", "Todos"), ("stone", "Con piedra"), ("many", "Varias piedras"), ("band", "Alianzas"), ("mine", "Los míos")):
            b = self.chips[k] = UI.chip(t)
            b.clicked.connect(lambda _=False, k=k: self.show_group(k))
        v.addWidget(U.row(*self.chips.values(), None))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.hold, self.grid = QWidget(), QVBoxLayout()
        self.hold.setLayout(self.grid)
        self.grid.setContentsMargins(0, 0, 6, 0)
        self.grid.setSpacing(10)
        scroll.setWidget(self.hold)
        v.addWidget(scroll, 1)
        lay.addWidget(left, 1)
        right = QFrame()
        right.setObjectName("jwSide")
        right.setStyleSheet(f"QFrame#jwSide {{ background: {T.SURFACE}; border: none; border-left: 1px solid {T.LINE}; }}")
        right.setFixedWidth(300)
        s = QVBoxLayout(right)
        s.setContentsMargins(14, 14, 14, 14)
        s.setSpacing(8)
        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setFixedHeight(210)
        self.pic.setStyleSheet(f"background: {T.SURFACE_2}; border-radius: 10px;")
        self.name, self.text = U.strong(px=16), VK.note("")
        self.name.setWordWrap(True)
        self.ask = U.title("¿Sabes la talla?")
        self.b_size = VK.button("")
        self.m_size = QMenu(self.b_size)
        self.m_size.aboutToShow.connect(self._size_menu)
        self.b_size.setMenu(self.m_size)
        self.size_note = VK.note("Si no la sabes, sigue: se cambia cuando quieras.")
        self.b_go = U.act("Empezar", self.go, "primary")
        self.b_go.setMinimumHeight(36)
        for w in (self.pic, self.name, self.text, self.ask, self.b_size, self.size_note):
            s.addWidget(w)
        s.addStretch(1)
        s.addWidget(self.b_go)
        lay.addWidget(right)
        self.mm, self.picks = 54.0, None
        self.show_group("all")

    def open(self, k: str) -> None:
        """La galería de anillos, o las joyas guardadas."""
        self.show_group(k)
        self.pages.setCurrentWidget(self.body)

    def show_group(self, k: str) -> None:
        self.what = k
        for n, b in self.chips.items():
            b.setChecked(n == k)
        VK.clear_layout(self.grid)
        if k == "mine":
            rows = self.v.projects()
            items = [(p["id"], p["name"], self.v.thumb_path(p["id"]), p.get("what", "")) for p in rows]
        else:
            items = [(m["id"], m["name"], "modelo_" + m["id"]) for m in self.models.values() if k in ("all", m["group"])]
        self.picks = U.Picks(self.v.color, items, 5, height=172, spacing=10)
        self.picks.picked.connect(self.choose)
        self.grid.addWidget(self.picks)
        if k == "mine" and not items:
            self.grid.addWidget(VK.note("Todavía no has guardado ninguna joya. Empieza por una de la galería.", "empty"))
        if k == "all":
            soon = QWidget()
            g = QGridLayout(soon)
            g.setContentsMargins(0, 0, 0, 0)
            g.setSpacing(10)
            for i, t in enumerate(models()["soon"]):
                box = QFrame()
                box.setObjectName("jwSoon")
                box.setStyleSheet(f"QFrame#jwSoon {{ border: 1px dashed {T.EDGE}; border-radius: 9px; }}")
                b = QVBoxLayout(box)
                b.setContentsMargins(10, 7, 10, 7)
                b.setSpacing(0)
                b.addWidget(U.strong(t))
                b.addWidget(VK.note("Próximamente", "faint"))
                g.addWidget(box, 0, i)
            self.grid.addWidget(soon)
        self.grid.addStretch(1)
        self.choose(self.cur if self.cur in self.picks.by else next(iter(self.picks.by), ""))

    def choose(self, key: str) -> None:
        self.cur = key
        self.picks.set(key)
        mine = self.what == "mine"
        for w in (self.ask, self.b_size, self.size_note):
            w.setVisible(not mine)
        self.b_go.setEnabled(bool(key))
        self.b_go.setText("Abrir" if mine else "Empezar")
        if not key:
            self.pic.clear()
            self.name.setText("")
            self.text.setText("")
            return
        b = self.picks.by[key]
        pix = U.art(b.pic) if b.pic else None
        if pix is not None and not pix.isNull():
            self.pic.setPixmap(pix.scaled(260, 196, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.pic.setText("Sin imagen todavía")
        self.name.setText(b.text())
        self.text.setText(b.sub if mine else self.models[key]["text"])
        self._size_text()

    def _size_text(self) -> None:
        sys = self.v.system
        self.b_size.setText(f"Talla {SZ.label(self.mm, sys)}  ·  {SZ.SYSTEMS[sys]}")

    def _size_menu(self) -> None:
        self.m_size.clear()
        for mm in range(46, 69):
            self.m_size.addAction(f"{SZ.label(mm, self.v.system)}  ·  {mm} mm", lambda mm=mm: self._set_size(float(mm)))
        self.m_size.addSeparator()
        self.m_size.addAction("Escribirla…", self._write)

    def _write(self) -> None:
        mm = self.v.ask_size(self.mm)
        if mm:
            self._set_size(mm)

    def _set_size(self, mm: float) -> None:
        self.mm = mm
        self._size_text()

    def go(self) -> None:
        if self.what == "mine":
            self.v.open_project(self.cur)
        elif self.cur:
            m = self.models[self.cur]
            self.v.new_project(m["ring"], self.mm)

    def refresh(self) -> None:
        if self.what == "mine":
            self.show_group("mine")
        self._size_text()


# ------------------------------------------------------------------ con el anillo delante
class StagePage(QWidget):
    """Una página con el visor común; `take` lo trae."""

    def __init__(self, view):
        super().__init__()
        self.v = view
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.pages = QStackedWidget()
        lay.addWidget(self.pages)
        self.main, self.box = column(spacing=0)
        self.tools = QWidget()
        self.bar = QHBoxLayout(self.tools)
        self.bar.setContentsMargins(12, 8, 12, 8)
        self.bar.setSpacing(8)
        self.box.addWidget(self.tools)
        self.hold = S.Bleed()
        self.box.addWidget(self.hold, 1)
        self.foot: QWidget | None = None                       # lo de debajo del visor
        self.groups: list = []                                 # con el marco nuevo, las herramientas y lo de debajo flotan sobre el visor
        self.pages.addWidget(self.main)

    def take(self) -> None:
        self.hold.put(self.v.stage)

    def stage_showing(self) -> bool:
        return self.pages.currentWidget() is self.main

    def set_air(self, air: tuple | None) -> None:
        """`air` = lo que el marco y el panel ocupan (izquierda, arriba, derecha, abajo): el visor llega a los bordes y lo demás flota dentro de lo libre.
        None = todo en su sitio, una cosa debajo de otra."""
        self.air = air
        if air is None:
            if self.groups:
                self.box.insertWidget(0, self.tools)
                self.box.addWidget(self.foot)
                self._bare(False)
                for g in self.groups:
                    g.shade.deleteLater()
                    g.deleteLater()
                self.groups = []
            self.hold.set_air(0, 0, 0, 0)
            return
        if not self.groups:
            from shell_frame import Group
            for w, name in ((self.tools, "Herramientas del visor"), (self.foot, "Los datos de la joya")):
                g = Group(self.main, name)
                g.square = True
                g.setProperty("assistantAvoid", True)
                h = QHBoxLayout(g)
                h.setContentsMargins(0, 0, 0, 0)
                h.addWidget(w)
                self.groups.append(g)
            self._bare(True)
        self._lay()

    def _bare(self, on: bool) -> None:
        if isinstance(self.foot, U.Facts):
            self.foot.bare(on)

    def _lay(self) -> None:
        if not self.groups:
            return
        l, t, r, b = self.air
        room, (top, low) = self.main.width() - l - r, self.groups
        heights = []
        for g, least in ((top, 0), (low, 940 if isinstance(self.foot, U.Facts) else 0)):
            g.layout().invalidate()
            w, h = min(room, max(least, g.layout().sizeHint().width())), g.layout().sizeHint().height()
            g.setGeometry(l + (room - w) // 2, t if g is top else self.main.height() - b - h, w, h)
            heights.append(h)
            g.show()
            g.raise_()
        self.hold.set_air(l, t + heights[0] + 6, r, b + heights[1] + 6)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._lay()


class DesignPage(StagePage):
    def __init__(self, view):
        super().__init__(view)
        c = view.color
        self.seg = U.Segments(c, VERSIONS)
        self.seg.picked.connect(view.set_version)
        self.bar.addWidget(self.seg)
        self.b_three = U.act("¿Por qué tres?", lambda: self.three(True), "flat", tip="Qué cambia de una a otra y por qué")
        self.bar.addWidget(self.b_three)
        self.bar.addStretch(1)
        self.b_spin = U.act("Girar", self._spin, tip="Da vueltas sola. También puedes girarla arrastrando")
        self.b_fit = U.act("Encuadrar", view.stage.home, tip="Vuelve a ver la joya entera")
        self.b_forms = VK.button("Seguir a mano", "ghost")
        m = QMenu(self.b_forms)
        m.addAction("Diseño libre: añadir formas y piedras…", view.free).setToolTip("Pega bolas, corazones u otro diseño tuyo y engasta piedras donde toques, con vuelta a esta misma joya")
        m.addAction("En FORMS, con medidas…", view.to_forms).setToolTip("Con sus medidas y sus gemas, y vuelta a esta misma joya")
        m.addAction("Grabar un nombre o un dibujo…", view.engrave).setToolTip("Abre FORMS con «Grabar y relieve»: toca la cara y escribe")
        m.addAction("En SCULPT, un relieve…", view.to_sculpt).setToolTip("Con las gemas y lo que las sujeta, bloqueados")
        m.setToolTipsVisible(True)
        self.b_forms.setMenu(m)
        for b in (self.b_spin, self.b_fit, self.b_forms):
            self.bar.addWidget(b)
        self.facts = U.Facts([("size", "Talla"), ("weight", "Peso"), ("stone", "Piedra"), ("issues", "Avisos")])
        self.foot = self.facts
        self.box.addWidget(self.facts)
        self._make_three()
        self._make_side()

    # --- los mandos
    def _make_side(self) -> None:
        v, c = self.v, self.v.color
        self.side, s = column(spacing=4)
        self.tab = U.Segments(c, [("hand", "A mano"), ("band", "Aro y metal"), ("fit", ""), ("gems", "Gemas")])
        self.tab.picked.connect(self.show_tab)
        s.addWidget(self.tab)
        self.band_box, s = column(spacing=4)
        self.ring_box, s = column(spacing=4)                   # lo del anillo; las otras joyas llevan lo suyo
        self.band_box.layout().addWidget(self.ring_box)
        self.piece, self.fit = PP.PieceSide(v), PP.FitSide(v)
        self.band_box.layout().addWidget(self.piece)
        self.gems_box = GS.GemsSide(v)
        self.hand_box = HP.HandSide(v)
        self.side.layout().addWidget(self.hand_box)
        self.side.layout().addWidget(self.band_box)
        self.side.layout().addWidget(self.fit)
        self.side.layout().addWidget(self.gems_box)
        self.show_tab("band")
        s.addWidget(U.title("Aro"))
        self.bands = U.Picks(c, [(k, t.split(",")[0], "aro_" + k, t) for k, t in R.BANDS.items()], 3, height=66)
        self.bands.picked.connect(lambda k: v.edit(lambda r: r["band"].update(type=k), "Cambiar el aro"))
        s.addWidget(self.bands)
        self.wide = U.Dial(c, "Ancho", 1.0, 8.0, 0.1)
        self.thick = U.Dial(c, "Grosor", 0.8, 3.5, 0.1)
        self.wide.moved.connect(lambda x: v.try_edit(lambda r: r["band"].update(width=x)))
        self.wide.done.connect(lambda x: v.edit(lambda r: r["band"].update(width=x), "Ancho del aro", "width"))
        self.thick.moved.connect(lambda x: v.try_edit(lambda r: r.update(R.resized(r, thick=x))))
        self.thick.done.connect(lambda x: v.edit(lambda r: r.update(R.resized(r, thick=x)), "Grosor del aro", "thick"))
        s.addWidget(U.row(self.wide, self.thick, spacing=14))
        s = self.band_box.layout()
        self.b_gold = VK.button("", "flat")
        m = QMenu(self.b_gold)
        for k, t in (("750", "18 quilates"), ("585", "14 quilates")):
            m.addAction(t, lambda k=k: v.set_karat(k))
        self.b_gold.setMenu(m)
        s.addWidget(U.row(U.title("Metal"), None, self.b_gold))
        self.metals = U.Picks(c, [("y", "Oro", "metal_gold750y"), ("r", "Rosa", "metal_gold750r"), ("w", "Blanco", "metal_gold750w"),
                                  ("silver925", "Plata", "metal_silver925"), ("platinum950", "Platino", "metal_platinum950")], 5, height=64, spacing=4)
        self.metals.picked.connect(v.set_metal)
        s.addWidget(self.metals)

    def show_tab(self, k: str) -> None:
        self.tab.set(k)
        self.band_box.setVisible(k == "band")
        self.gems_box.setVisible(k == "gems")
        self.fit.setVisible(k == "fit")
        if k == "fit" and self.v.ring and PC.ours(self.v.ring):
            self.fit.refresh()
        self.hand_box.setVisible(k == "hand")
        if k == "hand" and self.v.doc:
            self.hand_box.refresh()

    def _spin(self) -> None:
        st = self.v.stage
        st.spin(not st.spinning())
        self.b_spin.setText("Parar" if st.spinning() else "Girar")

    # --- una joya, tres medidas
    def _make_three(self) -> None:
        self.three_page, v = column(margins=(18, 12, 18, 14), spacing=12)
        h1 = QLabel("Una joya, tres medidas")
        h1.setObjectName("h1")
        self.b_one = U.act("Ver una a una", lambda: self.three(False))
        self.b_ok = U.act("Entendido", lambda: (self.v.set_version("finished"), self.three(False)), "primary")
        v.addWidget(U.row(h1, U.plain("Tú solo cambias la primera; las otras salen solas"), None, self.b_one, self.b_ok))
        self.cards = {}
        h = QHBoxLayout()
        h.setSpacing(16)
        for i, (k, t) in enumerate(VERSIONS, 1):
            f = QFrame()
            f.setObjectName("jwThree")
            f.setStyleSheet(f"QFrame#jwThree {{ background: {T.SURFACE_2}; border-radius: 12px; border: {2 if i == 1 else 1}px solid {self.v.color if i == 1 else T.LINE}; }}")
            c = QVBoxLayout(f)
            c.setContentsMargins(14, 10, 14, 10)
            c.setSpacing(4)
            pic = QLabel()
            pic.setAlignment(Qt.AlignCenter)
            pic.setWordWrap(True)
            pic.setMinimumHeight(150)
            pic.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
            c.addWidget(pic, 1)
            c.addWidget(U.strong(f"{i} · {t}", 15))
            c.addWidget(VK.note({"finished": "Lo que diseñas y lleva el cliente.", "cast": "Con el metal que se irá al pulir y las garras rectas.",
                                 "print": "La fundida, agrandada lo que encoge el metal."}[k]))
            rows = [U.line("Por dentro"), U.line("Grosor del aro"), U.line("Agrandada" if k == "print" else "Peso")]
            for r in rows:
                c.addWidget(r)
            self.cards[k] = (pic, rows)
            h.addWidget(f, 1)
        v.addLayout(h, 1)
        self.three_notes = QHBoxLayout()
        self.three_notes.setSpacing(12)
        v.addLayout(self.three_notes)
        self.pages.addWidget(self.three_page)

    def three(self, on: bool) -> None:
        self.pages.setCurrentWidget(self.three_page if on else self.main)
        self.v.sides()
        self.refresh()

    def three_pictures(self) -> None:
        """Las tres versiones, sobre el fondo de ahora. Las que no se podían dibujar siguen con su texto."""
        if self.v.page() == "design" and not self.stage_showing():
            for k, (pic, _rows) in self.cards.items():
                if not pic.pixmap().isNull() and (im := self.v.picture(k, 360, 260)) is not None:
                    pic.setPixmap(im)

    def _refresh_three(self) -> None:
        v = self.v
        ring, shop = v.ring, v.shop
        lost = V.missing(ring, shop, shape=True)
        try:
            size = V.sizes(ring, shop)
        except ValueError as e:
            size, lost = {"finished": ring["size"]}, lost or [str(e)]
        ours = PC.ours(ring)
        out = sum((SH.get(shop, k) or 0) for k in (("polish_out", "polish_out") if ours else ("polish_out", "polish_in")))
        fine, now = CP.thin(ring) if ours else ("Grosor del aro", ring["band"]["thick"])
        thick = {"finished": now, "cast": now + out}
        grow = None
        if "print" in size:
            grow = V.scale(ring, shop)
            thick["print"] = thick["cast"] * grow
        for k, (pic, rows) in self.cards.items():
            ok = k in size
            im = v.picture(k, 360, 260) if ok else None
            if im is not None and not im.isNull():
                pic.setPixmap(im)
            else:
                pic.setText("" if ok else "Falta de tu taller:\n" + "\n".join(lost if lost else [SH.METAL["shrink"][0].split(" (")[0]]))
            rows[0].value.setText(f"{U.num(size[k], 1)} mm" if ok else "—")
            rows[0].name.setText(QP.span(ring)[0] if ours else "Por dentro")
            rows[1].name.setText(fine if not ours else fine.removeprefix("El ").removeprefix("La ").capitalize() + ", lo más fino")
            rows[1].value.setText(f"{U.num(thick[k])} mm" if ok else "—")
        a, b = v.weight("finished"), v.weight("cast")
        for k, w in (("finished", a), ("cast", b)):
            self.cards[k][1][2].value.setText(U.grams(w) if w else ("calculando…" if k in size and v.busy() else "—"))
        self.cards["print"][1][2].value.setText(f"un {U.short(SH.get(shop, 'shrink', ring['metal']))} %" if grow else "—")
        VK.clear_layout(self.three_notes)
        if a and b and a.known and b.known:
            more = round(100 * ((b.low + b.high) / (a.low + a.high) - 1))
            self.three_notes.addWidget(U.Notice("warn", "Compra metal para la fundida", f"Pesa un {more} % más que la terminada, sin contar el canal por donde entra."), 1)
        if "print" not in size:
            what = "«Fundida» y «Para imprimir» esperan" if "cast" not in size else "«Para imprimir» espera"
            self.three_notes.addWidget(U.Notice("bad", "Si falta un dato, no se inventa", f"{what} a que tu taller diga lo que falta.", side=U.act("Mi taller ›", v.open_shop)), 1)

    # --- poner al día
    def refresh(self) -> None:
        v, r = self.v, self.v.ring
        if r is None:
            return
        self.take()
        if not self.stage_showing():
            self._refresh_three()
            return
        self.seg.set(v.version)
        self.b_spin.setText("Parar" if v.stage.spinning() else "Girar")
        ours = PC.ours(r)
        self.ring_box.setVisible(not ours)
        self.piece.setVisible(ours)
        self.tab.by["fit"].setVisible(ours)
        self.tab.by["band"].setText("Base" if ours else "Aro y metal")
        if ours:
            self.tab.by["fit"].setText(PP.TAB[r["kind"]])
            self.piece.refresh()
            if not self.fit.isHidden():
                self.fit.refresh()
        else:
            self.bands.set(r["band"]["type"])
            self.wide.set(r["band"]["width"])
            self.thick.set(r["band"]["thick"])
            if not self.fit.isHidden():
                self.show_tab("band")
        made = HD.made(r) or v.trips.waiting("forms") or v.trips.waiting("sculpt")
        self.tab.by["hand"].setVisible(made)
        if not made and not self.hand_box.isHidden():
            self.show_tab("band")
        elif not self.hand_box.isHidden():
            self.hand_box.refresh()
        self.gems_box.refresh()
        m = r["metal"]
        gold = m.startswith("gold")
        self.metals.set(m[-1] if gold else m)
        self.b_gold.setVisible(gold)
        if gold:
            self.b_gold.setText("18 quilates" if "750" in m else "14 quilates")
        self.refresh_facts()

    def refresh_facts(self) -> None:
        v, r = self.v, self.v.ring
        if PC.ours(r):
            self._facts_piece(r)
            return
        mm = r["size"]
        name = "Talla"
        if v.version != "finished":
            try:
                mm, name = V.sizes(r, v.shop)[v.version], "Por dentro"
            except (KeyError, ValueError):
                pass
        if name == "Talla":
            self.facts.set("size", SZ.label(mm, v.system), f"{coma(mm):g} mm · {U.num(SZ.diameter(mm))} mm de diámetro", name)
        else:
            self.facts.set("size", f"{U.num(mm, 1)} mm", f"{U.num(SZ.diameter(mm))} mm de diámetro", name)
        k = "cast" if v.version != "finished" else "finished"
        w = v.weight(k)
        if w is None:
            self.facts.set("weight", "…" if v.busy() else "—", v.trouble or ("calculando" if v.busy() else ""))
        elif not w.known:
            self.facts.set("weight", "—", "falta la densidad de tu aleación")
        else:
            self.facts.set("weight", U.grams(w), "fundida, calculado" if k == "cast" else "calculado")
        self._facts_rest(r)

    def _facts_piece(self, r: dict) -> None:
        """Un colgante, unos pendientes o una pulsera: su alto o su contorno, lo que pesa y lo demás."""
        v, k = self.v, "cast" if self.v.version != "finished" else "finished"
        name, sub = QP.span(r)[0], ""
        try:
            mm = V.sizes(r, v.shop)[v.version] if v.version != "finished" else None
        except (KeyError, ValueError):
            mm = None
        if mm is None:
            mm = QP.span(r)[1]
            if r["kind"] == "pendant":
                mm, name = QP.tall(r), "Alto con el asa" if r["fit"]["type"] == "drop" else "Alto"
            elif r["kind"] == "earrings":
                mm, name = QP.tall(r), "Largo con el gancho" if r["fit"]["type"] == "hook" else "Alto"
            elif r["base"] not in PC.RIGID:
                mm, name, sub = PC.closed(r), "Cerrada mide", f"{PC.count(r)} eslabones"
        self.facts.set("size", f"{coma(mm / 10):.1f} cm" if mm >= 100 else f"{U.num(mm, 1)} mm", sub, name)
        w, pair = v.weight(k), r["kind"] == "earrings" and r["fit"]["pair"] == "mirror"
        title = "Cada oreja" if r["kind"] == "earrings" else "Peso sin cierre" if r["kind"] == "bracelet" and r["base"] not in PC.RIGID else "Peso"
        if w is None:
            self.facts.set("weight", "…" if v.busy() else "—", v.trouble or ("calculando" if v.busy() else ""), title)
        elif not w.known:
            self.facts.set("weight", "—", "falta la densidad de tu aleación", title)
        else:
            one = replace(w, low=w.low / 2, high=w.high / 2) if pair else w
            self.facts.set("weight", U.grams(one), (f"el par, {U.grams(w)}" if pair else "") + ("" if k == "finished" else " · fundida" if pair else "fundida, calculado") or "calculado", title)
        self._facts_rest(r)

    def _facts_rest(self, r: dict) -> None:
        v = self.v
        n, ct = G.total(r), G.carats(r)
        if n > 1:
            self.facts.set("stone", str(n), f"{U.num(ct)} ct en total" if ct else "", "Gemas")
        elif n:
            one = G.stones(r)[0][0]
            self.facts.set("stone", f"{U.num(ct)} ct" if ct else f"{U.short(one['w'])} mm", "calculado" if ct else "", "Piedra")
        else:
            self.facts.set("stone", "Sin piedra", "", "Piedra")
        live = v.live_issues()
        bad, ask = sum(i.level == C.STOP for i in live), sum(i.level == C.ASK for i in live)
        lost = sum(i.level == C.MISSING for i in live)
        if bad:
            self.facts.set("issues", str(bad), "así no sale" + (f" · {ask} para tu taller" if ask else ""), color=T.DANGER)
        elif ask:
            self.facts.set("issues", str(ask), "para tu taller", color=T.WARN)
        else:
            self.facts.set("issues", "Ninguno" if not lost else str(lost), "" if not lost else "sin comprobar")


# ------------------------------------------------------------------ por qué importa
class WhyPic(QWidget):
    """Un dibujo de lo que va mal o de lo que va bien."""

    def __init__(self, color: str, code: str, good: bool):
        super().__init__()
        self.color, self.code, self.good = color, code, good
        self.setMinimumSize(110, 96)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = min(self.width() / 130, self.height() / 96)
        p.translate((self.width() - 130 * k) / 2, 0)
        p.scale(k, k)
        gold, stone, red, skin = QColor(U.TINT["warn"]), QColor(self.color), QColor(T.DANGER), QColor(T.EDGE_HOVER)
        good, c = self.good, self.code
        stone.setAlpha(190)

        def rod(w, *pts):
            path = QPainterPath(QPointF(*pts[0]))
            for q in pts[1:]:
                path.lineTo(*q)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(gold, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)

        def gem(dx=0.0, dy=0.0):
            p.setPen(Qt.NoPen)
            p.setBrush(stone)
            p.drawPolygon(QPolygonF([QPointF(x + dx, y + dy) for x, y in ((30, 34), (48, 18), (126, 18), (126, 40), (88, 78))]))

        def cracks(x, y):
            p.setPen(QPen(red, 2))
            for d in (0, 5):
                p.drawLine(QPointF(x - 5, y - 2 + d), QPointF(x + 5, y + 2 + d))
        if c == "band":
            w = 13 if good else 5
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(gold, w))
            p.drawEllipse(QRectF(33, 14, 64, 68) if good else QRectF(24, 24, 82, 52))
        elif c == "prong":
            gem()
            rod(11 if good else 5, (44, 88), (30, 36), (46, 20))
            if not good:
                cracks(36, 60)
        elif c == "wall":
            p.setPen(Qt.NoPen)
            p.setBrush(stone)
            p.drawPolygon(QPolygonF([QPointF(*q) for q in ((30, 34), (46, 22), (84, 22), (100, 34), (65, 74))]))
            w = 11 if good else 4
            rod(w, (26 if good else 28, 84), (26 if good else 28, 30), (34, 24))
            rod(w, (104 if good else 102, 84), (104 if good else 102, 30), (96, 24))
            if not good:
                cracks(28, 58)
        elif c == "seat":
            rod(13, (44, 88), (30, 36), (46, 20))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_2))
            d = 3 if good else 9
            p.drawPolygon(QPolygonF([QPointF(40 - d + 4, 34), QPointF(66, 14), QPointF(66, 58)]))
            gem(6 if good else -1)
            if not good:
                cracks(27, 36)
        elif c == "cover":
            gem()
            rod(9, (44, 88), (29, 36), (50, 15) if good else (34, 30))
        elif c in ("touch", "between", "rim", "under"):
            p.setPen(Qt.NoPen)
            if c == "under":                                   # el aro cortado, con su gema dentro
                p.setBrush(gold)
                p.drawRoundedRect(QRectF(16, 34, 98, 48 if good else 28), 6, 6)
                p.setBrush(stone)
                p.drawPolygon(QPolygonF([QPointF(*q) for q in ((42, 34), (50, 24), (80, 24), (88, 34), (65, 60))]))
                if not good:
                    cracks(65, 66)
                return
            if c != "touch":                                   # desde arriba
                p.setBrush(gold)
                p.drawRoundedRect(QRectF(8, 12, 114, 72) if good or c == "between" else QRectF(8, 24, 114, 48), 6, 6)
            d = {"touch": 32 if good else 20, "between": 28 if good else 22.5, "rim": 27}[c]
            p.setBrush(stone)
            p.setPen(QPen(QColor(T.WHITE), 1))
            for x in (65 - d, 65 + d):
                p.drawEllipse(QPointF(x, 48), 22, 22)
            if c == "between" and good:
                p.setPen(Qt.NoPen)
                p.setBrush(gold.lighter(130))
                for y in (32, 64):
                    p.drawEllipse(QPointF(65, y), 5, 5)
            if not good:
                cracks(65 if c != "rim" else 38, 48 if c != "rim" else 26)
        elif c == "relief":                                    # el lomo del aro, con sus hojas
            p.setPen(Qt.NoPen)
            p.setBrush(gold)
            p.drawRoundedRect(QRectF(8, 50, 114, 34), 6, 6)
            for x in (30, 65, 100):
                d = 20 if good else 5
                p.drawEllipse(QRectF(x - 15, 50 - d, 30, 2 * d))
            if not good:
                cracks(65, 40)
        elif c in ("chain", "end"):                            # la cadena, cortada, y el asa
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(gold, 7))
            p.drawEllipse(QPointF(65, 48), 32, 34)
            d = 11 if good else 25
            p.setPen(QPen(QColor(T.WHITE), 1))
            p.setBrush(skin)
            p.drawEllipse(QPointF(65, 25 + d if good else 48), d, d)
            if not good:
                cracks(93, 48)
        elif c in ("lean", "weight"):                          # colgando
            p.setPen(QPen(skin, 2, Qt.DashLine))
            p.drawLine(QPointF(65, 4), QPointF(65, 92))
            p.translate(65, 12)
            p.rotate(0 if good or c == "weight" else 16)
            rod(3, (0, 0), (0, 26))
            p.setPen(Qt.NoPen)
            p.setBrush(gold)
            big = 15 if c == "lean" or good else 25
            p.drawEllipse(QPointF(0, 26 + big), big, big)
            p.setBrush(stone)
            p.drawEllipse(QPointF(0, 26 + big), big * 0.6, big * 0.6)
            p.resetTransform()
        elif c in ("wrist", "hand"):                           # desde arriba
            p.setPen(Qt.NoPen)
            p.setBrush(skin)
            big = (30, 24) if good or c == "wrist" else (48, 40)
            p.drawEllipse(QPointF(65, 48), *big)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(gold, 6, Qt.SolidLine, Qt.FlatCap))
            if c == "wrist":
                half = 62 if good else 26
                p.drawArc(QRectF(23, 12, 84, 72), (90 + half) * 16, (360 - 2 * half) * 16)
            else:
                p.drawEllipse(QPointF(65, 48), 42, 36)
        elif c == "thin":
            rod(11 if good else 3.5, (20, 78), (50, 30), (82, 62), (112, 20))
            if not good:
                cracks(66, 46)
        elif c.startswith("engrave"):                          # la chapa cortada, con su letra hundida; o de frente, con sus letras
            p.setPen(Qt.NoPen)
            p.setBrush(gold)
            if c == "engrave":
                p.drawPolygon(QPolygonF([QPointF(*q) for q in ((14, 34), (48, 34), (54, 46 if good else 62), (76, 46 if good else 62), (82, 34), (116, 34), (116, 68), (14, 68))]))
                if not good:
                    cracks(65, 63)
            else:
                p.drawRoundedRect(QRectF(14, 26, 102, 44), 6, 6)
                p.setPen(QPen(QColor(T.BG), 4, Qt.SolidLine, Qt.RoundCap))
                for x in ((38, 56, 74, 92) if good else (22, 44, 66, 88, 110)):
                    p.drawLine(QPointF(x, 38), QPointF(x, 58))
                if not good:
                    cracks(116, 48)
        elif c == "gap":
            for x in ((38, 65, 92) if good else (53, 65, 77)):
                rod(8, (x, 84), (65 + (x - 65) * 1.35, 20))
            rod(5, (28, 84), (102, 84))
        else:                                                  # la punta de la piedra y el dedo
            p.setPen(Qt.NoPen)
            p.setBrush(skin)
            p.drawRoundedRect(QRectF(14, 64, 102, 40), 18, 18)
            up = -8 if good else 14 if c == "culet" else 4
            p.setBrush(stone)
            p.drawPolygon(QPolygonF([QPointF(x, y + up) for x, y in ((32, 20), (46, 8), (84, 8), (98, 20), (65, 58))]))
            if not good:
                cracks(65, 66)


def why(color: str, code: str, ring: dict) -> QWidget:
    a, a2, b, b2, _more = (W.skin(ring, t) for t in W.WHY[code])
    boxes = []
    for good, head, text in ((False, a, a2), (True, b, b2)):
        f = QFrame()
        f.setObjectName("jwWhy")
        f.setStyleSheet(f"QFrame#jwWhy {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}")
        v = QVBoxLayout(f)
        v.setContentsMargins(6, 8, 6, 8)
        v.setSpacing(2)
        v.addWidget(WhyPic(color, code, good))
        h = QLabel(head)
        h.setAlignment(Qt.AlignCenter)
        h.setStyleSheet(f"color: {T.OK if good else T.DANGER}; font-weight: 700;")
        t = VK.note(text)
        t.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        v.addWidget(h)
        v.addWidget(t, 1)
        boxes.append(f)
    return U.row(*boxes)


# ------------------------------------------------------------------ revisar
class CheckPage(StagePage):
    def __init__(self, view):
        super().__init__(view)
        self.at = ""                                           # el aviso en el que se está («Ir al sitio»)
        self.found: list[C.Issue] = []
        self.b_back = U.act("‹ Los avisos", lambda: self.go_to(""))
        self.bar.addWidget(self.b_back)
        self.hint = U.plain(HINT)
        self.bar.addWidget(self.hint, 1)
        self.b_fit = U.act("Encuadrar", view.stage.home)
        self.bar.addWidget(self.b_fit)
        self.key = QLabel(" &nbsp; ".join(f"<span style='color:{c}'>{s}</span> {t}" for c, s, t in ((T.DANGER, "■", "Así no sale"), (T.CROSS_WARN, "■", "Pregunta al taller"), (T.TEXT, "□", "Bien o sin comprobar"))))
        self.key.setObjectName("muted")
        self.key.setContentsMargins(14, 8, 14, 10)
        self.foot = self.key
        self.box.addWidget(self.key)
        self.side = Side()
        self.shop = ShopPage(view)                             # página propia del espacio («Mi taller» no es un apartado de Revisar)
        self.dial = None
        view.stage.marked.connect(self._marked)

    def _marked(self, i: int) -> None:
        if self.v.page() == "check" and not self.at and i < len(self._marks):
            self.go_to(self._marks[i])

    def show_shop(self, on: bool) -> None:
        self.v.show_shop(on)

    def go_to(self, code: str) -> None:
        self.at = code
        self.v.refresh()
        if code:
            self.v.stage.go_to(self.v.spots()[code])
        else:
            self.v.stage.home()

    def refresh(self) -> None:
        v = self.v
        if v.ring is None:
            return
        self.take()
        self.found = v.issues()
        live = v.live_issues()
        if self.at and self.at not in {i.code for i in self.found}:
            self.at = ""                                       # ya está arreglado
            v.stage.home()
        self.b_back.setVisible(bool(self.at))
        n = sum(i.level != C.MISSING for i in live)
        self.b_back.setText("‹ Los avisos" if n != 1 else "‹ El aviso")
        self.hint.setText("" if self.at else HINT)
        self.points()
        self.side.fill(*(self._place(next(x for x in self.found if x.code == self.at)) if self.at else self._list(live)))

    def points(self) -> None:
        """Los avisos, señalados sobre la joya."""
        v = self.v
        if v.page() != "check" or v.ring is None:
            return
        places = v.spots()
        self._marks = [i.code for i in self.found if i.level != C.MISSING and i.code in places]
        color = {C.STOP: T.DANGER, C.ASK: T.CROSS_WARN}
        if self.at:
            i = next(x for x in self.found if x.code == self.at)
            text = W.value(i.code, i.value) if i.value is not None and i.code != "culet" else "Aquí"
            v.stage.marks = [(text, color.get(i.level, T.TEXT_SOFT), places[self.at])] if self.at in places else []
        else:
            v.stage.marks = [(str(k + 1), color[next(i.level for i in self.found if i.code == c)], places[c]) for k, c in enumerate(self._marks)]
        v.stage.update()

    def _ways(self, i: C.Issue) -> list[tuple[str, dict]]:
        """[(botón, el anillo arreglado)]"""
        v = self.v
        if F.field(v.ring, i.code) is None:
            return F.options(v.ring, i, v.limits())
        got = F.fix(v.ring, i, v.limits())
        return [(f"Poner {W.value(i.code, got[1])}" if i.code not in W.DO else W.DO[i.code], got[0])] if got else []

    def _list(self, live: list) -> list[QWidget]:
        v, out = self.v, []
        n, lost = sum(i.level != C.MISSING for i in live), {C.base(i.code)[0]: i for i in reversed(self.found) if i.level == C.MISSING}
        lost = [replace(i, code=k) for k, i in reversed(lost.items())]      # el dato que falta es uno, lo pidan los grupos que lo pidan
        head = [f"{n} aviso{'' if n == 1 else 's'}"] if n else ["Sin avisos"]
        if lost:
            head.append(f"{len(lost)} sin comprobar")
        out.append(U.title(" · ".join(head)))
        k = 0
        for i in self.found:
            if i.level == C.MISSING:
                continue
            title, more = (W.skin(v.ring, t) for t in W.issue(i))
            done = i not in live
            k += i.code in self._marks
            b = [("Ir al sitio", lambda c=i.code: self.go_to(c))] if i.code in self._marks else []
            if done:
                b.append(("Quitar la nota", lambda c=i.code: v.accept(c, None)))
                more = "Anotado: irá en la ficha del taller."
            else:
                b += [(t, lambda x=x, c=i.code: v.replace(x, "Arreglar: " + W.dial(c).lower())) for t, x in self._ways(i)]
            out.append(U.Notice("bad" if i.level == C.STOP else "missing" if done else "warn", title, more, b, str(k) if i.code in self._marks else ""))
        if lost:
            parts = [W.skin(v.ring, W.issue(i)[0]).removesuffix(": sin comprobar") for i in lost if C.base(i.code)[0] in W.ISSUE]
            need = [W.skin(v.ring, x["label"]) for x in W.needed(v.ring, v.shop) if x["key"] not in {C.base(i.code)[0] for i in lost}]
            if parts:
                out.append(U.Notice("missing", "Sin comprobar", "Falta el límite de tu taller: " + "; ".join(t[0].lower() + t[1:] for t in parts) + ".", [("Mi taller ›", v.open_shop)], "?"))
            if need:
                out.append(U.Notice("missing", "Para fundirla falta", "; ".join(need) + ".", [("Mi taller ›", v.open_shop)] if not parts else (), "?"))
        spare, s = column()
        spare.setMinimumHeight(4)
        out.append(spare)
        if HD.made(v.ring):
            out += self._hand()
        elif v.solid_ok():
            skin, parts = "la piel" if PC.ours(v.ring) else "el dedo", sum(PC.counts(v.ring).values()) if PC.ours(v.ring) else 1
            out.append(U.Notice("ok", "Lo demás, bien", ("Es una sola pieza" if parts == 1 else "Cada pieza sale entera") + (
                "" if not (n := G.total(v.ring)) or any(C.base(i.code)[0] == "culet" for i in self.found) else " y la piedra no toca " + skin if n == 1 else " y ninguna piedra toca " + skin) + "."))
        elif v.busy():
            out.append(VK.note("Comprobando que la pieza sale entera…"))
        elif v.trouble:
            out.append(U.Notice("bad", "No se ha podido comprobar la pieza", v.trouble))
        todo = [i for i in live if i.level == C.ASK]
        if todo:
            out.append(U.act("Seguir y anotarlo en la ficha", lambda: v.accept_all(todo), tip="El taller lo verá en su ficha y decidirá"))
        return out

    def _hand(self) -> list[QWidget]:
        """Con algo hecho a mano: qué se ha mirado sobre la forma final y qué no se puede saber desde aquí (D-370)."""
        v, r, out = self.v, self.v.ring, [U.title("Comprobado")]
        n, bad = G.total(r), {C.base(i.code)[0] for i in self.found if i.level == C.STOP}
        if v.solid_ok():
            out.append(U.line("✓ Es una sola pieza y está cerrada", "FORMS y malla" if HD.relief(r) else "FORMS", T.OK))
            real = v.inside() if not PC.ours(r) else None
            if real is None:
                pass
            elif abs(real - r["size"]) <= 0.05:
                out.append(U.line(f"✓ Por dentro sigue siendo la talla {SZ.label(r['size'], v.system)}", f"{coma(real):.1f} mm", T.OK))
            else:
                out.append(U.Notice("bad", "Por dentro ya no es esa talla", f"Mide {coma(real):.1f} mm de perímetro y tenía que medir {coma(r['size']):.1f}. Algo hecho en FORMS toca el hueco del dedo."))
        else:
            out.append(VK.note("Comprobando que la pieza sale entera…" if v.busy() else v.trouble or "La pieza no sale entera."))
        if n > 1 and "touch" not in bad:
            out.append(U.line(f"✓ Las {n} gemas no se tocan", "", T.OK))
        out.append(U.title("No se puede comprobar"))
        out.append(VK.note("· Si se llenará bien al fundir."))
        if HD.relief(r):
            out.append(VK.note("· La medida exacta del relieve: es una malla, no una pieza con cotas."))
        if r.get("extra"):
            out.append(VK.note("· Si lo que sujeta las gemas aguantará: lo dice quien engasta."))
        if HD.bent(r) or HD.form(r).get("params") or any(x["type"] not in ("gems", "sketch") for x in HD.form(r).get("extras", ())):
            out.append(VK.note("· Si lo que has cambiado a mano en FORMS cumple los mínimos de tu taller: aquí solo se miran las medidas del diseño."))
        return out

    def next(self) -> tuple:
        """El siguiente paso, fijo abajo a la derecha."""
        v = self.v
        if self.at:
            return "", None
        can = sum(F.fix(v.ring, i, v.limits()) is not None for i in v.live_issues())
        if not can:
            return "Peso y coste", lambda: v.frame.go("cost")
        return f"Arreglar los {can}" if can > 1 else "Arreglarlo", lambda: v.replace(F.fix_all(v.ring, v.limits(), v.doc["accepted"]), "Arreglar los avisos")

    def _place(self, i: C.Issue) -> list[QWidget]:
        v = self.v
        title = W.skin(v.ring, W.issue(i)[0])
        code = C.base(i.code)[0]
        head = U.strong(title, 17)
        head.setWordWrap(True)
        out = [head, U.title("Por qué importa"), why(v.color, code, v.ring), VK.note(W.skin(v.ring, W.WHY[code][4]))]
        if code in W.OWN:                                      # no es un límite del taller: son dos cosas que se comparan
            one, two = W.OWN[code]
            out.append(U.line(one, W.value(i.code, i.value), T.WARN))
            if i.limit is not None and two:
                out.append(U.line(two, W.value(i.code, i.limit)))
        elif i.limit is not None:
            out += [U.title("De quién es el límite"), U.line("La tuya" if code in ("prong", "wall") else "El tuyo", W.value(i.code, i.value), T.WARN)]
            f = SH.fact(v.shop, "between" if code == "rim" else ("band" if not PC.ours(v.ring) or v.ring["base"] in PC.RIGID and v.ring["kind"] == "bracelet" else "thin") if code == "engrave" else code) or {}
            out.append(U.line(v.shop["name"] if f.get("confirmed") else i.source.split(" · ")[0].split(",")[0], W.value(i.code, i.limit)))
            if f.get("confirmed"):
                by = f"Lo dio {f['source']}" if f["source"] and f["source"] != v.shop["name"] else "Lo dio tu taller"
                out.append(VK.note(f"{by}, el {day(f['date'])}. No es una norma: otro taller puede pedir otra cosa."))
            else:
                out.append(VK.note(f"Es orientativo y tu taller aún no lo ha confirmado. {f.get('note', '')}".strip()))
        at = F.field(v.ring, i.code)
        if at:
            box, key = at
            lo, hi, _t = R.RANGES[key] if not PC.ours(v.ring) or F.home(i.code) == "setting" or key == "gap" and "@" in i.code else PC.ranges(v.ring)[F.home(i.code), key][1:]
            pct = code in W.PCT
            d = self.dial = U.Dial(v.color, W.DIAL[code], lo, {**({} if PC.ours(v.ring) else {"thick": 3.5}), "prong": 1.6, "wall": 1.6, "air": 2.5, "gap": 1.0}.get(key, hi), 0.01, "%" if pct else "mm", 0 if pct else 2, 100.0 if pct else 1.0)
            d.set(box[key])
            d.moved.connect(lambda x: v.try_edit(lambda r: r.update(F.put(r, i.code, x))))
            d.done.connect(lambda x: v.edit(lambda r: r.update(F.put(r, i.code, x)), W.DIAL[code], key + i.code))
            out.append(d)
        b = []
        if i.level == C.ASK and v.doc["accepted"].get(i.code) != i.value:
            b.append(U.act("Dejarlo y anotarlo", lambda: (v.accept(i.code, i.value), self.go_to(""))))
        b += [U.act(t, lambda x=x: v.replace(x, "Arreglar: " + W.dial(i.code).lower()), "ghost" if k else "primary") for k, (t, x) in enumerate(self._ways(i))]
        if b:
            out.append(U.row(*b))
        return out


def day(d: str) -> str:
    y = d.split("-")
    months = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
    return f"{int(y[2])} de {months[int(y[1]) - 1]}" if len(y) == 3 and all(x.isdigit() for x in y) else d or "día sin apuntar"


# ------------------------------------------------------------------ mi taller
class Fact:
    """Una fila de la tabla: el valor y quién lo dio se escriben en su sitio."""

    def __init__(self, page, x: dict, grid: QGridLayout, r: int):
        self.p, self.x = page, x
        lab = QLabel(x["label"])
        lab.setWordWrap(True)
        self.val = QLineEdit()
        self.val.setPlaceholderText("Escribir…")
        self.val.setAccessibleName(x["label"])
        self.val.editingFinished.connect(self._value)
        self.pick = VK.button("")
        m = QMenu(self.pick)
        for k, t in SH.SEATS.items():
            m.addAction(t, lambda k=k: page.put(x, k))
        m.addAction("No lo sé", lambda: page.put(x, None))
        self.pick.setMenu(m)
        mode = x["key"] == "seat_mode"
        self.val.setVisible(not mode)
        self.pick.setVisible(mode)
        self.who = QLineEdit()
        self.who.setPlaceholderText("—")
        self.who.setAccessibleName(f"{x['label']}: quién lo dio")
        self.who.editingFinished.connect(self._who)
        self.who.setStyleSheet(f"QLineEdit {{ background: transparent; border: 1px solid transparent; color: {T.MUTED}; }} QLineEdit:focus {{ background: {T.SURFACE_2}; border-color: {T.EDGE}; }}")
        self.state = QLabel()
        self.b_ok = U.act("Confirmar", lambda: page.confirm(x), "small", tip="Tu taller te ha dicho que sí")
        for c, w in enumerate((lab, self.pick if mode else self.val, self.who, U.row(self.state, None, self.b_ok))):
            grid.addWidget(w, r, c)
        self.refresh()

    def refresh(self) -> None:
        f = SH.fact(self.p.v.shop, self.x["key"], self.x["metal"])
        text = W.shown(self.x, f["value"]) if f else ""
        self.val.setText(text)
        self.pick.setText(text or "Elegir…")
        self.val.setStyleSheet(f"QLineEdit {{ background: transparent; border: 1px solid transparent; color: {T.TEXT_STRONG}; font-weight: 700; }}"
                               f" QLineEdit:hover, QLineEdit:focus {{ background: {T.SURFACE_2}; border-color: {T.EDGE_HOVER}; }}" if f else
                               f"QLineEdit {{ background: transparent; border: 1px dashed {T.EDGE_HOVER}; }} QLineEdit:focus {{ border-style: solid; }}")
        self.who.setEnabled(bool(f))
        self.who.setText((f["source"] + (f" · {day(f['date'])}" if f["date"] and f["confirmed"] else "")) if f else "")
        self.who.setCursorPosition(0)
        self.who.setToolTip("\n".join(t for t in ((f or {}).get(k, "") for k in ("source", "note", "url")) if t))
        name, color = ("Falta", T.MUTED) if not f else ("Confirmado", T.OK) if f["confirmed"] else ("Sin confirmar", T.WARN)
        self.state.setText(f"● {name}")
        self.state.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.b_ok.setVisible(bool(f) and not f["confirmed"])

    def _value(self) -> None:
        f, t = SH.fact(self.p.v.shop, self.x["key"], self.x["metal"]), self.val.text().strip()
        if t == (W.shown(self.x, f["value"]) if f else ""):
            return
        try:
            self.p.put(self.x, None if not t else (U.euros if self.x["key"] in SH.TARIFFS else U.read)(t) / self.x["scale"])
        except ValueError as e:
            self.p.v.toast("Escribe solo el número, por ejemplo 0,8" if "convert" in str(e) else str(e))
            self.refresh()

    def _who(self) -> None:
        f = SH.fact(self.p.v.shop, self.x["key"], self.x["metal"])
        t = self.who.text().split(" · ")[0].strip()
        if f and t and t != f["source"]:
            f["source"] = t[:80]
            self.p.changed()
        self.refresh()


class ShopPage(QWidget):
    def __init__(self, view):
        super().__init__()
        self.v, self.facts, self._sig, self.b_rest = view, [], None, None
        self.side, self.open = Side(), False
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 12, 18, 8)
        v.setSpacing(8)
        h1 = QLabel("Mi taller")
        h1.setObjectName("h1")
        self.name = QLineEdit()
        self.name.setPlaceholderText("Cómo se llama")
        self.name.setAccessibleName("Nombre del taller")
        self.name.setMaximumWidth(260)
        self.name.editingFinished.connect(self._rename)
        self.b_copy = U.act("Copiar orientativos…", self.copy)
        self.b_back = U.act("‹ Volver a la joya", lambda: view.check.show_shop(False), "primary")
        v.addWidget(U.row(h1, self.name, None, self.b_copy, self.b_back))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.hold = QWidget()
        self.box = QVBoxLayout(self.hold)
        self.box.setContentsMargins(0, 0, 10, 10)
        self.box.setSpacing(12)
        scroll.setWidget(self.hold)
        v.addWidget(scroll, 1)

    def begin(self) -> None:
        """Al entrar: arriba, lo que falta para esta joya. Mientras se escribe, las filas no cambian de sitio."""
        self._sig, self.open = None, False

    def next(self) -> tuple:
        return "", None

    def _card(self, title: str, note: str, xs: list) -> QFrame:
        """Un grupo de datos con su título. `xs` = [(grupo de `words.rows`, dato)]"""
        f = QFrame()
        f.setObjectName("jwKind")
        f.setStyleSheet(f"QFrame#jwKind {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 12px; }}")
        v = QVBoxLayout(f)
        v.setContentsMargins(16, 12, 16, 14)
        v.setSpacing(6)
        head = U.row(U.strong(title, 15), U.plain(note), None)
        v.addWidget(head)
        body = QWidget()
        g = QGridLayout(body)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(5)
        for c, (t, k) in enumerate((("Dato", 9), ("Valor", 5), ("Quién lo dio", 8), ("Estado", 7))):
            g.setColumnStretch(c, k)
            g.addWidget(U.title(t), 0, c)
        r, last = 1, xs[0][0] if title == xs[0][0] else ""
        for group, x in xs:
            if group != last:
                lab = U.title(group)
                lab.setContentsMargins(0, 8, 0, 0)
                g.addWidget(lab, r, 0, 1, 4)
                r, last = r + 1, group
            self.facts.append(Fact(self, x, g, r))
            r += 1
        v.addWidget(body)
        self.box.addWidget(f)
        return f

    def _unfold(self) -> None:
        self.open = not self.open
        self._show_rest()

    def _show_rest(self) -> None:
        if self.b_rest is not None:
            self.rest.setVisible(self.open)
            self.b_rest.setText(("Ocultar" if self.open else "Ver") + f" los otros {self.n_rest} datos" if self.n_rest > 1 else ("Ocultar" if self.open else "Ver") + " el otro dato")

    def refresh(self) -> None:
        self._refill()
        self.side.fill(*self.aside())

    def _refill(self) -> None:
        shop = self.v.shop
        if not self.name.hasFocus():
            self.name.setText(shop["name"] if self.v.has_shop() else "")
        groups = W.rows(self.v.ring, shop)
        sig = (shop["id"], tuple((x["key"], x["metal"]) for _g, xs in groups for x in xs))
        if sig == self._sig:
            for f in self.facts:
                f.refresh()
            return
        self._sig = sig
        VK.clear_layout(self.box)
        self.facts, self.b_rest = [], None
        every = [(g, x) for g, xs in groups for x in xs]
        need = {(x["key"], x["metal"]) for x in W.needed(self.v.ring, shop)}
        lack = [t for t in every if (t[1]["key"], t[1]["metal"]) in need]
        have = [t for t in every if SH.fact(shop, t[1]["key"], t[1]["metal"])]
        rest = [t for t in every if t not in lack and t not in have]
        if lack:
            self._card("Falta para esta joya", "Pregúntaselo a tu taller y escríbelo aquí", lack)
        if have:
            self._card("Lo que ya sabes de tu taller", "", have)
        if rest:
            self.n_rest = len(rest)
            self.b_rest = U.act("", self._unfold)
            self.box.addWidget(U.row(self.b_rest, U.plain("Precios y límites que esta joya no necesita"), None))
            self.rest = self._card("Para otras joyas y para el coste", "", rest)
            self._show_rest()
        self.box.addStretch(1)

    def aside(self) -> list[QWidget]:
        v, shop, ring = self.v, self.v.shop, self.v.ring
        need = W.needed(ring, shop)
        have = [f for f in self.facts if SH.fact(shop, f.x["key"], f.x["metal"])]
        sure = sum(SH.fact(shop, f.x["key"], f.x["metal"])["confirmed"] for f in have)
        out = [U.title("Cómo va"), U.line("Confirmados", str(sure), T.OK), U.line("Sin confirmar", str(len(have) - sure), T.WARN if len(have) - sure else ""),
               U.line("Faltan para esta joya", str(len(need)))]
        now = W.metal(ring["metal"])
        lost = V.missing(ring, shop)
        if not lost:
            out.append(U.Notice("ok", f"Con esto puedes fundir en {now}"))
        else:
            out.append(U.Notice("warn", f"Para fundir en {now} falta{'n' if len(lost) > 1 else ''} {len(lost)}", "; ".join(t.split(" (")[0].lower() for t in lost) + "."))
        if need:
            out += [U.title("Preguntárselo"), VK.note("Te preparo la lista de lo que falta, en palabras de taller. La envías tú."),
                    U.act(f"Copiar las {len(need)} preguntas" if len(need) > 1 else "Copiar la pregunta", lambda: v.copy_text(W.questions(need), "Preguntas copiadas. Pégalas en un mensaje para tu taller."))]
        out.append(U.Notice("info", "PhootFlow no pone números por su cuenta", "Cada uno dice de quién es."))
        return out

    def _rename(self) -> None:
        t = self.name.text().strip()
        if t and t != self.v.shop["name"]:
            self.v.shop["name"] = t[:80]
            self.changed()

    def put(self, x: dict, value) -> None:
        SH.put(self.v.shop, x["key"], value, x["metal"])
        self.changed()

    def confirm(self, x: dict) -> None:
        f = SH.fact(self.v.shop, x["key"], x["metal"])
        f.update(confirmed=True)
        self.changed()

    def changed(self) -> None:
        self.v.shop_changed()

    def copy(self) -> None:
        d = ReferencesDialog(self.v, self.v.shop)
        if self.v.run_dialog(d):
            done = SH.copy_values(self.v.shop, d.chosen())
            if done:
                self.changed()
                self.v.toast(f"Copiado{'s' if len(done) > 1 else ''} {len(done)}. Quedan sin confirmar hasta que tu taller diga que sí.")


class ReferencesDialog(QDialog):
    """Números publicados por otros, uno a uno y con su nombre. Nada viene marcado."""

    def __init__(self, parent, shop: dict):
        super().__init__(parent)
        self.setWindowTitle("Copiar números orientativos")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        h1 = QLabel("Copiar números orientativos")
        h1.setObjectName("h1")
        v.addWidget(h1)
        v.addWidget(VK.note("Son de otros, no de tu taller. Se copian con su nombre al lado y quedan «sin confirmar»."))
        rows = {x["key"]: x for _g, xs in W.rows({"size": 54.0}, SH.new()) for x in xs}
        srcs = SH.references()
        keys = [k for k in rows if any(k in s["values"] for s in srcs)]
        self.boxes: dict[tuple, QCheckBox] = {}
        hold, g = QWidget(), QGridLayout()
        hold.setLayout(g)
        g.setContentsMargins(0, 0, 8, 0)
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(5)
        r = 0
        for k in keys:
            have = SH.fact(shop, k) is not None
            who = [s for s in srcs if k in s["values"]]
            lab = U.strong(rows[k]["label"])
            g.addWidget(lab, r, 0, 1, 2)
            if len({s["values"][k] for s in who}) > 1:
                n = QLabel("No se ponen de acuerdo")
                n.setStyleSheet(f"color: {T.WARN};")
                g.addWidget(n, r, 2)
            r += 1
            for s in who:
                b = QCheckBox(f"{W.shown(rows[k], s['values'][k])}")
                b.setAccessibleName(f"{rows[k]['label']}: {b.text()}, de {s['name']}")
                b.setEnabled(not have)
                b.toggled.connect(lambda on, k=k, i=s["id"]: self._one(k, i, on))
                self.boxes[(s["id"], k)] = b
                g.addWidget(b, r, 0)
                t = VK.note(s["name"].split(",")[0] + ("" if not s["notes"].get(k) else " · " + s["notes"][k]) + (" · Ya tienes este dato" if have else ""))
                g.addWidget(t, r, 1, 1, 2)
                r += 1
        g.setColumnStretch(1, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(hold)
        scroll.setMinimumHeight(340)
        v.addWidget(scroll, 1)
        v.addWidget(U.Notice("info", "Lo que encoge el metal no se copia", "Las cifras publicadas se contradicen: solo vale la que mide tu taller."))
        b_src = VK.button("Ver las fuentes", "flat")
        m = QMenu(b_src)
        for s in srcs:
            m.addAction(s["name"], lambda u=s["url"]: parent.open_url(u))
        b_src.setMenu(m)
        self.b_ok = U.act("Copiar", self.accept, "primary")
        v.addWidget(U.row(b_src, None, U.act("Cancelar", self.reject), self.b_ok))
        self._count()

    def _one(self, key: str, sid: str, on: bool) -> None:
        if on:                                                 # de cada dato, solo uno
            for (s, k), b in self.boxes.items():
                if k == key and s != sid:
                    b.setChecked(False)
        self._count()

    def _count(self) -> None:
        n = len(self.chosen())
        self.b_ok.setText(f"Copiar {n}" if n else "Copiar")
        self.b_ok.setEnabled(n > 0)

    def chosen(self) -> list[tuple[str, str]]:
        return [k for k, b in self.boxes.items() if b.isChecked()]


