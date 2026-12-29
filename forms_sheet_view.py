"""Chapa en la ventana de FORMS (lámina «FormsChapa», D-275): desplegar una pieza plegada y hacer pestañas.

`SheetDesk` = lo que se ve con la herramienta «Desplegar»: el desplegado junto a la pieza, la lista de pliegues debajo y el panel
de la derecha. Leer la chapa y desplegarla van en el proceso del motor (`forms.sheet`), con plazo y con Cancelar; mientras tanto
sigue a la vista el desplegado de antes. Lo que elige el usuario (factor K, descuento, radio, cara) se guarda con la pieza en
`part["sheet"]` y se deshace; el desplegado no se guarda: se calcula. `FlangeCard` = la tarjeta de «Pestaña», que prueba lo escrito
sin tocar la receta.
"""
from __future__ import annotations

import copy
import json
import math
import os

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QHeaderView, QLineEdit, QPushButton, QScrollArea,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import brand_icons as BI
import settings_link as SL
import render_icons as RI
import theme as T
from forms import doc as D
from forms import sheet as S
from forms import sheet_check as SC
from forms import sheet_out as SO
from forms.engine import EngineError
from textos import claro

tr = SL.tr
num = S.num
ACCENT = BI.ACCENT["forms"]
DIR = {"up": ("arriba", T.TECH), "down": ("abajo", T.CROSS_WARN)}
HEAD = ("N.º", "Ángulo", "Hacia", "Radio", "Factor K", "Ancho", "Descuento")
# qué se puede hacer con lo que no sale: por el aviso, o por la forma que no se abre
FIX = {"sharp": "Dale un radio a ese pliegue en la pieza, o pide el STEP con los pliegues redondeados.",
       "torus": "Una zona embutida se hace con un molde, no doblando. Quítala de la pieza para desplegar el resto.",
       "sphere": "Una zona embutida se hace con un molde, no doblando. Quítala de la pieza para desplegar el resto.",
       "ring": "Haz en la pieza un corte por donde quieras abrirla.",
       "overlap": "Recorta o acorta en la pieza las partes que se tocan, o hazla en dos chapas.",
       "volume": "Busca en la pieza un rebaje, un refuerzo o una zona más gruesa, y quítalo.",
       "": "Cambia esa parte en la pieza para que sea plana o un pliegue redondo."}
WARNS = {"curved": ("Agujero encima de un pliegue", "Al doblar se deforma. Si tiene que quedar redondo, hazlo después de plegar."),
         "slanted": ("Borde biselado o avellanado", "El dibujo lleva el borde de la cara que se ve."),
         "thick": ("", "Es muy gruesa para su tamaño: parece más un bloque que una chapa.")}

QSS = f"""
QFrame#fsPane {{ background: {T.BG}; border-left: 1px solid {T.LINE}; }}
QFrame#fsHead {{ background: {T.SURFACE}; border: 0; }}
QFrame#fsList {{ background: {T.SURFACE}; border-top: 1px solid {T.LINE}; }}
QFrame#fsOk {{ background: {RI.veil(T.OK, 26)}; border: 1px solid {T.OK}; border-radius: 9px; }}
QFrame#fsCard {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 9px; }}
QLabel#fsBad {{ color: {T.DANGER}; font-size: 12px; }}
QLabel#fsStrong {{ color: {RI.STRONG}; font-weight: 700; font-size: 12.5px; }}
QTableWidget#fsTable {{ background: transparent; border: 0; outline: 0; gridline-color: transparent; }}
QTableWidget#fsTable::item {{ padding-left: 8px; border: 0; }}
QTableWidget#fsTable::item:selected {{ background: {RI.veil(ACCENT, 40)}; color: {RI.STRONG}; }}
QTableWidget#fsTable QHeaderView::section {{ background: transparent; border: 0; color: {T.MUTED}; padding: 4px 8px; font-weight: 400; }}
"""


def polyline(cv, n: int = 64) -> list:
    from sketch2d import geom as GE
    return [cv.point(t) for t in ((cv.t0, cv.t1) if isinstance(cv, GE.Line) else cv.samples(n))]


class Flat(QWidget):
    """El desplegado en 2D, con sus medidas, sus pliegues numerados y los avisos en su sitio. La rueda acerca y arrastrar mueve."""
    picked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(1)
        self.setMouseTracking(True)
        self.setAccessibleName(tr("Desplegado"))
        self.u: dict | None = None
        self.cut = QPainterPath()
        self.sel, self.note = 0, None
        self.k, self.off = 1.0, QPointF()
        self._down = None
        self.marks, self.draw = [], None                       # cosas por revisar: [(n, sitio, color, elegida, hecha)], y un dibujo encima
        self.focus, self.numbers, self.quiet = None, True, False      # (centro, mm a la vista); números de pliegue; solo las líneas

    def show_unfold(self, u: dict | None) -> None:
        if u is not self.u:
            from sketch2d import geom as GE
            from sketch2d import model as M
            if u is None or self.u is None or [round(v) for v in u["size"]] != [round(v) for v in self.u["size"]]:
                self.k, self.off = 1.0, QPointF()
            self.u, self.cut = u, QPainterPath()
            for e in M.curves(u["sketch"]) if u else ():
                if e.get("layer") == S.CUT:
                    pts = polyline(GE.curve(u["sketch"], e))
                    self.cut.moveTo(pts[0][0], -pts[0][1])
                    for p in pts[1:]:
                        self.cut.lineTo(p[0], -p[1])
        self.update()

    def fit(self) -> None:
        self.k, self.off = 1.0, QPointF()
        self.update()

    def _scale(self) -> float:
        w, h = self.u["size"]
        if self.focus:
            return max(1e-9, min(self.width(), self.height()) / self.focus[1]) * self.k
        return max(1e-9, min((self.width() - 120) / max(w, 1e-9), (self.height() - 90) / max(h, 1e-9))) * self.k

    def at(self, p) -> QPointF:
        """Un punto del desplegado (mm, y hacia arriba) en la pantalla."""
        s, (w, h) = self._scale(), self.u["size"]
        if self.focus:
            c = self.focus[0]
            return QPointF(self.width() / 2 + (p[0] - c[0]) * s, self.height() / 2 - (p[1] - c[1]) * s) + self.off
        return QPointF(self.width() / 2 + 18 + (p[0] - w / 2) * s, self.height() / 2 - 12 - (p[1] - h / 2) * s) + self.off

    def spots(self) -> dict:
        """{n: dónde va su número}. Uno al lado de otro no se tapan: se corren por su línea."""
        out, busy = {}, [self.at(q) for x in (self.u["notes"] if self.u else ()) for q in x.get("at2") or ()]
        for b in self.u["bends"] if self.u else ():
            if not b["line"]:
                continue
            a, z = max(b["line"], key=lambda s: math.dist(*s))
            a, z = self.at(a), self.at(z)
            for f in (0.5, 0.3, 0.7, 0.15, 0.85):
                p = a + (z - a) * f
                if all(math.hypot(p.x() - q.x(), p.y() - q.y()) > 22 for q in out.values()) and all(math.hypot(p.x() - q.x(), p.y() - q.y()) > 60 for q in busy):
                    break
            out[b["n"]] = p
        return out

    def bend_at(self, x: float, y: float) -> int:
        """El pliegue que se toca: su número o su franja."""
        if not self.u:
            return 0
        for n, q, _c, _on, done in self.marks:
            p = self.at(q)
            if not done and math.hypot(p.x() - x, p.y() - y) <= 13:
                return -n
        if not self.numbers:
            return 0
        for n, p in self.spots().items():
            if math.hypot(p.x() - x, p.y() - y) <= 13:
                return n
        best, most = 0, 8.0
        for b in self.u["bends"]:
            for a, z in b["line"]:
                a, z = self.at(a), self.at(z)
                d = z - a
                f = max(0.0, min(1.0, ((x - a.x()) * d.x() + (y - a.y()) * d.y()) / max(d.x() ** 2 + d.y() ** 2, 1e-12)))
                far = math.hypot(a.x() + d.x() * f - x, a.y() + d.y() * f - y)
                if far < max(most, b["width"] / 2 * self._scale() if not best else most):
                    best, most = b["n"], far
        return best

    def wheelEvent(self, e) -> None:
        if not self.u:
            return
        f = 1.2 ** (e.angleDelta().y() / 120)
        new = max(0.5, min(60.0, self.k * f))
        c = QPointF(self.width() / 2 + 18, self.height() / 2 - 12)
        self.off = (e.position() - c) - ((e.position() - c) - self.off) * (new / self.k)
        self.k = new
        self.update()

    def mousePressEvent(self, e) -> None:
        self._down = (e.position(), QPointF(self.off), False)

    def mouseMoveEvent(self, e) -> None:
        if self._down and e.buttons():
            at, off, moved = self._down
            d = e.position() - at
            if moved or abs(d.x()) + abs(d.y()) > 4:
                self._down = (at, off, True)
                self.off = off + d
                self.update()
        else:
            self.setCursor(Qt.PointingHandCursor if self.bend_at(e.position().x(), e.position().y()) else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e) -> None:
        d, self._down = self._down, None
        if d and not d[2] and e.button() == Qt.LeftButton:
            self.picked.emit(self.bend_at(e.position().x(), e.position().y()))

    def mouseDoubleClickEvent(self, _e) -> None:
        self.fit()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(T.BG))
        if not self.u:
            return
        s = self._scale()
        p.save()
        p.translate(self.at((0, 0)))
        p.scale(s, s)
        pen = QPen(QColor(RI.STRONG), 1.6)
        pen.setCosmetic(True)
        p.setPen(pen)
        p.drawPath(self.cut)
        p.restore()
        for b in self.u["bends"]:
            for a, z in b["line"]:
                a, z = self.at(a), self.at(z)
                if b["n"] == self.sel:
                    glow = QColor(ACCENT)
                    glow.setAlpha(90)
                    p.setPen(QPen(glow, 9, Qt.SolidLine, Qt.RoundCap))
                    p.drawLine(a, z)
                p.setPen(QPen(QColor(DIR[b["dir"]][1]), 1.8, Qt.DashLine if b["dir"] == "up" else Qt.DashDotLine))
                p.drawLine(a, z)
        if self.numbers:
            for n, q in self.spots().items():
                number(p, q, n, n == self.sel)
        if self.quiet:
            return
        if not self.focus:
            self._sizes(p)
        if self.draw:
            self.draw(p, self)
        if self.marks:
            from forms_sheet_fix_view import badge
            for n, q, color, on, done in self.marks:
                badge(p, self.at(q), str(n), color, on, done)
        if not self.numbers:
            return
        for i, x in enumerate(self.u["notes"]):
            self._mark(p, x, i == self.note)

    def _sizes(self, p) -> None:
        """Ancho abajo y alto a la izquierda."""
        w, h = self.u["size"]
        a, b, c = self.at((0, 0)), self.at((w, 0)), self.at((0, h))
        p.setPen(QPen(QColor(T.MUTED), 1))
        y, x = a.y() + 26, a.x() - 26
        p.drawLine(QPointF(a.x(), y), QPointF(b.x(), y))
        p.drawLine(QPointF(x, a.y()), QPointF(x, c.y()))
        for q in (a.x(), b.x()):
            p.drawLine(QPointF(q, y - 7), QPointF(q, y + 7))
        for q in (a.y(), c.y()):
            p.drawLine(QPointF(x - 7, q), QPointF(x + 7, q))
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        for text, at, turn in ((num(w), QPointF((a.x() + b.x()) / 2, y), 0), (num(h), QPointF(x, (a.y() + c.y()) / 2), -90)):
            wide = p.fontMetrics().horizontalAdvance(text) + 14
            p.save()
            p.translate(at)
            p.rotate(turn)
            box = QRectF(-wide / 2, -10, wide, 20)
            p.fillRect(box, QColor(T.BG))
            p.setPen(QColor(RI.STRONG))
            p.drawText(box, Qt.AlignCenter, text)
            p.restore()

    def _mark(self, p, x: dict, on: bool) -> None:
        color = QColor(T.DANGER if x["stop"] else T.WARN)
        if x.get("line2"):
            p.setPen(QPen(color, 3))
            p.drawLine(*(self.at(q) for q in x["line2"]))
        pts = [self.at(q) for q in x.get("at2") or ()]
        if not pts:
            return
        r = 7.0
        if x["code"] == "curved":                              # un solo aro alrededor de cada corte, no uno por trozo
            groups: list[list] = []
            near = max(30.0, 6 * self._scale() * max(b["width"] for b in self.u["bends"]))
            for q in pts:
                g = next((g for g in groups if any(math.hypot(q.x() - o.x(), q.y() - o.y()) < near for o in g)), None)
                g.append(q) if g else groups.append([q])
            pts = [QPointF(sum(q.x() for q in g) / len(g), sum(q.y() for q in g) / len(g)) for g in groups]
            r = 10 + max(math.hypot(q.x() - o.x(), q.y() - o.y()) for g, o in zip(groups, pts) for q in g)
            r = max(18.0, r)
        done: list = []
        for q in pts:
            if any(math.hypot(q.x() - o.x(), q.y() - o.y()) < 1.6 * r for o in done):
                continue
            done.append(q)
            p.setBrush(color if x["stop"] else Qt.NoBrush)
            p.setPen(QPen(QColor(RI.STRONG) if x["stop"] else color, 3 if on else 1.6, Qt.SolidLine if x["stop"] else Qt.DashLine))
            p.drawEllipse(q, 5.0 if x["stop"] else r, 5.0 if x["stop"] else r)
        if x["code"] in ("curved", "odd") or on:
            say = {"curved": "Aproximado", "odd": "Falta lo que sigue aquí"}.get(x["code"], "Aquí")
            pill(p, done[0] + QPointF(-14, -(r + 20) if not x["stop"] else -26), tr(say), color, self.width())


def number(p, q, n: int, on: bool) -> None:
    f = QFont(p.font())
    f.setBold(True)
    p.setFont(f)
    p.setPen(QPen(QColor(T.INK if on else RI.STRONG), 1.4))
    p.setBrush(QColor(ACCENT if on else T.CHROME))
    p.drawEllipse(q, 10.5, 10.5)
    p.setPen(QColor(T.INK if on else RI.STRONG))
    p.drawText(QRectF(q.x() - 11, q.y() - 11, 22, 22), Qt.AlignCenter, str(n))


def pill(p, q, text: str, color, most: int) -> None:
    wide = p.fontMetrics().horizontalAdvance(text) + 18
    box = QRectF(max(4.0, min(q.x() - wide / 2, most - wide - 4)), max(4.0, q.y() - 12), wide, 24)
    p.setPen(QPen(QColor(color), 1.2))
    p.setBrush(QColor(T.CHROME))
    p.drawRoundedRect(box, 6, 6)
    p.drawText(box, Qt.AlignCenter, text)


class SheetDesk(QObject):
    """La herramienta «Desplegar» de una `FormsView`."""

    def __init__(self, ui):
        super().__init__(ui)
        self.ui, self.v = ui, ui.v
        self.sheet: dict | None = None                       # la chapa leída
        self.u: dict | None = None                           # el desplegado que se ve
        self.error, self.stopped = "", False                 # por qué no hay desplegado; si lo paró el usuario
        self.sel, self.note = 0, None
        self.body, self.bad = "", ""                         # el cuerpo que se despliega; lo último escrito que no vale
        self.lost: list[int] = []                            # ajustes de pliegues que ya no son como eran
        self._read = self._asked = self._gave = None
        self._spot = 0
        self._again = QTimer(self, singleShot=True, interval=80, timeout=self.look)
        self._late = QTimer(self, singleShot=True, interval=300, timeout=lambda: self._calc(True))
        from forms_sheet_fix_view import FixDesk
        self.fix = FixDesk(self)                             # lo que hay que revisar y arreglar (D-277)
        self._parts()

    # ------------------------------------------------------------------ piezas de la ventana
    def _parts(self) -> None:
        from forms_panels import button, label
        self.head3d = QFrame()
        self.head3d.setObjectName("fsHead")
        self.head3d.setStyleSheet(QSS)
        h = QHBoxLayout(self.head3d)
        h.setContentsMargins(14, 8, 12, 8)
        self.t3d, self.tflat = label("Pieza doblada", "fmTitle", False), label("Desplegado", "fmTitle", False)
        h.addWidget(self.t3d)
        self.from_lbl = label("", "fmHint", False)
        h.addWidget(self.from_lbl, 1)
        self.pane = QFrame()
        self.pane.setObjectName("fsPane")
        self.pane.setMinimumWidth(1)
        self.pane.setStyleSheet(QSS)
        lay = QVBoxLayout(self.pane)
        lay.setContentsMargins(1, 0, 0, 0)
        lay.setSpacing(0)
        top = QFrame()
        top.setObjectName("fsHead")
        h = QHBoxLayout(top)
        h.setContentsMargins(14, 8, 12, 8)
        h.addWidget(self.tflat)
        self.unit = label("en milímetros", "fmHint", False)
        h.addWidget(self.unit)
        self.calc = label("Calculando…", "fmHint", False)
        self.calc.setStyleSheet(f"color: {ACCENT}; font-weight: 700;")
        self.stop = button("Cancelar", self.v.cancel.set, "El desplegado de antes se queda como está")
        h.addWidget(self.calc)
        h.addWidget(self.stop)
        h.addStretch(1)
        self.legend = label(f"<span style='color:{RI.STRONG}'>━</span> {tr('Corte')}&nbsp;&nbsp;<span style='color:{DIR['up'][1]}'>╍</span> {tr('Arriba')}"
                            f"&nbsp;&nbsp;<span style='color:{DIR['down'][1]}'>╍·</span> {tr('Abajo')}", "fmHint", False)
        h.addWidget(self.legend)
        lay.addWidget(top)
        self.flat = Flat()
        self.flat.picked.connect(self.pick)
        lay.addWidget(self.flat, 1)
        self.none = label("", "fmBody")
        self.none.setAlignment(Qt.AlignCenter)
        self.none.setContentsMargins(30, 0, 30, 0)
        lay.addWidget(self.none, 1)
        self.list = QFrame()
        self.list.setObjectName("fsList")
        self.list.setStyleSheet(QSS)
        self.list.setFixedHeight(230)
        lay = QVBoxLayout(self.list)
        lay.setContentsMargins(12, 10, 12, 6)
        lay.setSpacing(4)
        h = QHBoxLayout()
        for b in self.fix.tabs.values():
            h.addWidget(b)
        self.list_hint = label("Elige uno aquí, en la pieza o en el desplegado: se marca en los tres sitios", "fmHint", False)
        self.list_hint.setMinimumWidth(1)
        h.addWidget(self.list_hint, 1)
        lay.addLayout(h)
        t = self.table = QTableWidget(0, len(HEAD))
        t.setObjectName("fsTable")
        t.setHorizontalHeaderLabels([tr(x) for x in HEAD])
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(30)
        t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        t.horizontalHeader().setStretchLastSection(True)
        for i, w in enumerate((58, 78, 84, 88, 88, 100)):
            t.setColumnWidth(i, w)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setFocusPolicy(Qt.StrongFocus)
        t.setShowGrid(False)
        t.setAccessibleName(tr("Lista de pliegues"))
        t.itemSelectionChanged.connect(self._row)
        lay.addWidget(t, 1)
        lay.addWidget(self.fix.area, 1)
        # el panel de la derecha
        self.panel = QWidget()
        self.panel.setStyleSheet(QSS)
        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        area = QScrollArea()
        area.setObjectName("fmScroll")
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.box = QWidget()
        self.box.setObjectName("fmTools")
        self.p = QVBoxLayout(self.box)
        self.p.setContentsMargins(0, 4, 4, 0)
        self.p.setSpacing(8)
        area.setWidget(self.box)
        lay.addWidget(area, 1)
        self.to_vector = button("Llevar a VECTOR", self.send_vector, "Un dibujo nuevo a tamaño real, con el corte y los pliegues en capas", True)
        self.to_dxf = button("Guardar DXF…", self.save_dxf, "El corte y los pliegues, en capas y en milímetros")
        self.to_dxf.setMinimumHeight(32)
        lay.addWidget(self.to_vector)
        lay.addWidget(self.to_dxf)
        foot = label("El DXF va en mm y lleva solo las líneas, no los textos")
        foot.setAlignment(Qt.AlignCenter)
        lay.addWidget(foot)
        self.out = (self.to_vector, self.to_dxf, foot)
        self.fields: dict[str, QLineEdit] = {}
        self._calc(False)

    @property
    def on(self) -> bool:
        return self.v.tool == "unfold"

    def show(self, on: bool) -> None:
        """Pone o quita la mesa de desplegar."""
        for w in (self.head3d, self.pane, self.list, self.panel):
            w.setVisible(on)
        self.v.v.folds = {}
        if not on:
            self.sel, self.note, self.bad = 0, None, ""
            self._again.stop()
            self.fix.mode, self.fix.after, self.fix.auto = "", None, True
            self.fix.before.hide()
            self.v.v.show()
        else:
            self._gave = None
            self.look()

    def clear(self) -> None:
        """Otra pieza."""
        self.sheet = self.u = self._read = self._asked = self._gave = None
        self.error, self.body, self.sel, self.note, self.bad, self.lost = "", "", 0, None, "", []
        self.fix.clear()

    # ------------------------------------------------------------------ lo que ha elegido el usuario, en la pieza
    @property
    def conf(self) -> dict:
        c = self.v.part.get("sheet")
        c = c if isinstance(c, dict) else {}
        more = {k: c[k] for k, kind in (("mins", dict), ("kept", list), ("shop", str), ("material", str), ("only", bool)) if isinstance(c.get(k), kind)}
        if "mins" in more and self.sheet:
            try:
                SC.minimums(self.sheet["t"], more["mins"])
            except (ValueError, TypeError):
                del more["mins"]
        return {**more, "rule": dict(c["rule"]) if isinstance(c.get("rule"), dict) else {}, "bends": dict(c["bends"]) if isinstance(c.get("bends"), dict) else {},
                "out": bool(c.get("out"))}

    def rule(self, t: float | None = None) -> dict:
        """El factor K o el descuento de todos: el de la pieza; si no tiene, el guardado para su taller, material y espesor."""
        got = self.conf["rule"]
        t = t or (self.sheet["t"] if self.sheet else None)
        return got if got or not t else self.fix.used(t)["rule"]

    def _own(self) -> dict:
        """Los ajustes propios de cada pliegue que siguen siendo suyos: si la pieza cambió y ese número es otro pliegue, no se usan."""
        now, out = S.folds(self.sheet) if self.sheet else {}, {}
        self.lost = []
        for n, r in self.conf["bends"].items():
            if n.isdigit() and int(n) in now and isinstance(r, dict) and list(now[int(n)]) == list(r.get("of") or ()):
                out[int(n)] = {k: v for k, v in r.items() if k in ("k", "bd", "r")}
            elif n.isdigit():
                self.lost.append(int(n))
        return out

    def _keep(self, name: str, fn) -> None:
        """Cambia los ajustes: un paso que se deshace. El sólido es el mismo: no se rehace."""
        self.v.keep(name, lambda p: p.__setitem__("sheet", fn(self.conf)))

    def set_rule(self, rule: dict, name: str) -> bool:
        """La regla del pliegue elegido, o la de todos. False si no vale (se dice en el panel)."""
        n, own = self.sel, self._own()
        try:
            self._try({n: rule} if n else own, self.rule() if n else rule)
        except ValueError as e:
            self.bad = str(e)
            self.fill()
            return False
        self.bad = ""

        def go(c):
            if not n:
                return {**c, "rule": rule}
            mine = {**rule, "of": list(S.folds(self.sheet)[n])}
            return {**c, "bends": {**{k: v for k, v in c["bends"].items() if k != str(n)}, **({str(n): mine} if rule else {})}}
        self._keep(f"{name} {tr('del pliegue')} {n}" if n else name, go)
        return True

    def _try(self, own: dict, rule: dict) -> None:
        for n, (a, r) in S.folds(self.sheet).items():
            mine = {**rule, **own.get(n, {})}
            if "k" in own.get(n, {}):
                mine.pop("bd", None)
            if S.width(math.radians(a), r, self.sheet["t"], mine) <= 0:
                raise ValueError(f"{tr('En el pliegue')} {n} {tr('el descuento es mayor que el propio pliegue')}")

    def set_out(self, out: bool) -> None:
        if out != self.conf["out"]:
            self._keep("Cara que se ve", lambda c: {**c, "out": out})

    # ------------------------------------------------------------------ calcular
    def _solid(self) -> str:
        """Lo que hace que la chapa sea otra."""
        p = self.v.part
        return json.dumps([p["features"], p["params"], self.v.s.doc["params"], self.body, self.v.s.doc["id"]], sort_keys=True, default=str)

    def look(self) -> None:
        """¿Lo que se ve es lo que toca? Si no, se calcula; lo de antes sigue a la vista."""
        if not self.on:
            return
        have = D.alive(self.v.part)
        if self.body not in have:
            self.body = self.v.sel if self.v.sel in have else have[0] if have else ""
        solid = self._solid()
        same = solid == self._read and self.sheet is not None
        conf, own = self.conf, self._own() if same else None
        want = (solid, json.dumps(conf, sort_keys=True), self.sel if own and self.sel in own else 0)
        if want in (self._asked, self._gave) or not want[2] and self._asked is None and self._gave and want[:2] == self._gave[:2]:
            self.fill()
            return
        if self.v.busy:
            self._again.start()
            return
        if not have:
            self.error, self.sheet, self.u = tr("La pieza no tiene volumen"), None, None
            self.fill()
            return
        self._asked, self.stopped = want, False
        plan = D.plan(self.v.part, common=self.v.s.doc["params"], files=self.v.s.files)
        eng, cancel, body, sheet, but = self.v.engine, self.v.cancel, self.body, self.sheet if same else None, want[2]

        def work():
            sh = sheet or S.read(eng, plan, body, cancel=cancel)
            self.sheet, self._read = sh, solid
            side = S.inside(sh)
            return S.unfold_in(eng, sh, conf["rule"] or self.rule(sh["t"]), self._own(), 1 - side if conf["out"] else side, but, cancel=cancel)

        def end(u, err):
            self._late.stop()
            self._calc(False)
            now, self._asked, self._gave = self._asked, None, want
            if err is None:
                self.u, self.error = u, ""
                if self.sel not in {b["n"] for b in u["bends"]}:
                    self.sel = 0
                self.note = None
            elif isinstance(err, EngineError) and err.code == "cancelled":
                self.stopped = True
            else:
                if self._read != solid:                        # ni siquiera se ha podido leer: lo de antes era de otra pieza
                    self.sheet = None
                self.u, self.error = None, claro(err)
            if now == want and self.on:
                self.fill()
                self.look()
                if not self.stopped:
                    self.fix.look()
        if self.v.work(work, end, "Desplegando…"):
            self._late.start()
            self.fill()                                        # lo que se ve ya no es lo que se pide: mientras tanto no se saca
        else:
            self._asked = None

    def again(self) -> None:
        self._gave = None
        self.look()

    def _calc(self, on: bool) -> None:
        for w in (self.calc, self.stop):
            w.setVisible(on)
        self.unit.setVisible(not on)

    # ------------------------------------------------------------------ elegir
    def pick(self, n: int) -> None:
        """Un pliegue (0 = ninguno), venga de la lista, de la pieza o del desplegado; en negativo, una cosa por revisar."""
        if n < 0 or self.fix.tab == "review":
            if n <= 0 and not self.fix.mode:
                self.fix.pick_n(-n)
            return
        if n != self.sel:
            self.sel, self.bad = n, ""
            self.fill()
            self.look()                                        # su «antes y ahora»

    def _row(self) -> None:
        got = self.table.selectedItems()
        self.pick(int(got[0].text()) if got else 0)

    def where(self, i: int) -> None:
        """«Ver dónde»: señala el aviso en la pieza y en el desplegado; otra vez, el siguiente sitio."""
        x = self.u["notes"][i]
        self._spot = (self._spot + 1) % max(1, len(x.get("at3") or ())) if self.note == i else 0
        self.note = i
        self.flat.note = i
        self.flat.update()
        self._marks()

    # ------------------------------------------------------------------ enseñar
    def fill(self) -> None:
        if not self.on:
            return
        u = self.u
        self.flat.sel, self.flat.note = self.sel, self.note
        self.flat.show_unfold(u)
        self.flat.setVisible(u is not None)
        self.none.setVisible(u is None)
        self.none.setText(self.error if self.error else tr("Has cancelado el cálculo") if self.stopped else tr("Leyendo la chapa…"))
        self.unit.setText(tr("en milímetros" if u is None or u["ok"] else "solo la parte que se abre"))
        src = next((f for f in self.v.part["features"] if f["type"] == "import" and f.get("source")), None)
        got = self.v.source_of(src)[0] if src else None
        self.from_lbl.setText(os.path.basename(got["path"]) if got else "")
        self._fill_table()
        self._fill_panel()
        self._marks()
        self.fix.fill()
        good = bool(u and u["ok"]) and self._gave is not None and not self._stale()
        for b in (self.to_vector, self.to_dxf):
            b.setEnabled(good)
        self.ui.options()

    def _stale(self) -> bool:
        """El dibujo que se ve no es el de lo que hay escrito (se canceló, o aún se está calculando)."""
        return self.stopped or self._asked is not None and self._asked[:2] != (self._gave or (None, None))[:2]

    def _fill_table(self) -> None:
        t, rows = self.table, self.u["bends"] if self.u else []
        t.blockSignals(True)
        t.setRowCount(len(rows))
        for i, b in enumerate(rows):
            way, color = DIR[b["dir"]]
            cells = [str(b["n"]), num(b["angle"]) + "°", tr(way), num(b["r"]) + " mm", "—" if b["k"] is None else num(b["k"], 3), num(b["width"], 3) + " mm",
                     ("—" if b["deduction"] is None else num(b["deduction"], 3) + " mm") + ("   " + tr("solo este") if b["own"] else "")]
            for j, x in enumerate(cells):
                it = QTableWidgetItem(x)
                it.setForeground(QColor(color if j == 2 else ACCENT if j == 6 and b["own"] else T.TEXT_STRONG))
                t.setItem(i, j, it)
        row = next((i for i, b in enumerate(rows) if b["n"] == self.sel), -1)
        if row >= 0:
            t.selectRow(row)
        else:
            t.clearSelection()
            t.setCurrentCell(-1, -1)
        t.blockSignals(False)
        self.list_hint.setText(tr("Elige uno aquí, en la pieza o en el desplegado: se marca en los tres sitios" if rows else "Esta chapa no tiene pliegues que abrir"
                                  if self.u and self.u["ok"] else "" if self.u is None else "La parte que se abre no tiene pliegues"))

    def _marks(self) -> None:
        """Los pliegues y el aviso elegido, en la pieza."""
        rev = self.fix.tab == "review"
        out = {"sel": self.sel, "bends": [(b["n"], b["line3"]) for b in self.u["bends"]] if self.u and not rev else [], "note": None}
        if rev:
            self.v.v.folds = out
            return
        if self.u and self.note is not None:
            x = self.u["notes"][self.note]
            if x.get("at3"):
                out["note"] = (x["at3"][self._spot % len(x["at3"])], tr({"curved": "Agujero en el pliegue", "slanted": "Borde biselado"}.get(
                    x["code"], {"sharp": "Pliegue sin radio"}.get(x.get("kind", ""), "Aquí"))), T.DANGER if x["stop"] else T.WARN)
        self.v.v.folds = out
        self.v.v.update()

    # --- el panel
    def _line(self, name: str, value: str, to=None) -> None:
        from forms_panels import label
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(label(name, "fmHint", False), 1)
        h.addWidget(label(value, "fsStrong", False))
        (to or self.p).addWidget(w)

    def _card(self, kind: str, title: str, text: str, *buttons) -> None:
        from forms_panels import label
        f = QFrame()
        f.setObjectName({"ok": "fsOk", "warn": "fmNote", "bad": "fmWarn"}.get(kind, "fsCard"))
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        mark = {"ok": f"<span style='color:{T.OK}'>✓</span>  ", "warn": f"<span style='color:{T.WARN}'>!</span>  ", "bad": f"<span style='color:{T.DANGER}'>×</span>  "}
        if title:
            t = label("", "fsStrong")
            t.setText(mark.get(kind, "") + tr(title))
            lay.addWidget(t)
        if text:
            lay.addWidget(label(text, "fmBody"))
        if buttons:
            h = QHBoxLayout()
            for b in buttons:
                h.addWidget(b)
            h.addStretch(1)
            lay.addLayout(h)
        self.p.addWidget(f)

    def _seg(self, items, now: int, fn) -> None:
        f = QFrame()
        f.setObjectName("fmSeg")
        h = QHBoxLayout(f)
        h.setContentsMargins(3, 3, 3, 3)
        h.setSpacing(2)
        for i, t in enumerate(items):
            b = QPushButton(tr(t))
            b.setCheckable(True)
            b.setChecked(i == now)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=0, i=i, b=b: (b.setChecked(i == now), fn(i)))
            h.addWidget(b, 1)
        self.p.addWidget(f)

    def _field(self, key: str, name: str, value: str, unit: str, fn, empty: str = "") -> None:
        from forms_panels import label
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        lb = label(name, "fmHint", False)
        lb.setFixedWidth(98)
        lb.setWordWrap(True)
        e = QLineEdit(value)
        e.setPlaceholderText(tr(empty))
        e.setAccessibleName(tr(name))
        e.editingFinished.connect(lambda: e.text().strip() != value and self.fields.get(key) is e and fn(e.text().strip()))
        h.addWidget(lb)
        h.addWidget(e, 1)
        h.addWidget(label(unit, "fmHint", False))
        self.p.addWidget(w)
        self.fields[key] = e

    def _number(self, text: str) -> float | None:
        from forms import draft as DR
        v = DR.number(text.removesuffix("mm").strip()) if text else None
        if text and v is None:
            raise ValueError(f"«{text}» {tr('no es un número')}")
        return v

    def _fill_panel(self) -> None:
        from forms_panels import button, label
        keep = next((k for k, e in self.fields.items() if e.hasFocus()), "")
        self.fields = {}
        while self.p.count():
            w = self.p.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        u, have = self.u, D.alive(self.v.part)
        if len(have) > 1:
            c = QComboBox()
            for k in have:
                c.addItem(self.v.op_name(k), k)
            c.setCurrentIndex(max(0, c.findData(self.body)))
            c.setAccessibleName(tr("Cuerpo que se despliega"))
            c.activated.connect(lambda _i: (setattr(self, "body", c.currentData()), setattr(self, "sel", 0), self.look()))
            self.p.addWidget(label("CUERPO QUE SE DESPLIEGA", "fmLbl"))
            self.p.addWidget(c)
        if self.stopped:
            self._card("warn", "Has cancelado el cálculo", "Lo que se ve es el desplegado de antes." if u else "", button("Volver a calcular", self.again))
        if self.fix.panel():
            self.p.addStretch(1)
            return
        if u is None:
            if self.error:
                self._card("bad", "No se puede desplegar", self.error + ".", button("Volver a intentarlo", self.again))
            self.p.addStretch(1)
            return
        if self.sel and u["ok"]:
            self._one(next(b for b in u["bends"] if b["n"] == self.sel))
        else:
            self._all()
        if self.bad:
            self.p.addWidget(label(self.bad, "fsBad"))
        self.p.addStretch(1)
        if keep in self.fields:
            self.fields[keep].setFocus()
            self.fields[keep].selectAll()

    def _all(self) -> None:
        from forms_panels import button, label
        u = self.u
        n, h = len(u["bends"]), u["holes"]
        stops = [(i, x) for i, x in enumerate(u["notes"]) if x["stop"]]
        if stops:
            i, x = stops[0]
            see = [button("Ver dónde", lambda: self.where(i))] if x.get("at3") or x.get("at2") else []
            self._card("bad", "No se puede sacar", x["text"] + "." + (f" {tr('Y')} {len(stops) - 1} {tr('más')}." if len(stops) > 1 else ""), *see)
            if self.fix.todo("safe") and x.get("kind") == "sharp":
                self._card("", "Se puede arreglar", "FORMS le da un radio sin cambiar lo que mide por fuera.", button("Arreglar", lambda: self.fix.show_tab("review")))
                return
            self._card("", "Qué puedes hacer", FIX.get(x["code"]) or FIX.get(x.get("kind", ""), FIX[""]))
        elif u["notes"]:
            self._card("warn", "Sale, con partes aproximadas" if any(x["code"] != "thick" for x in u["notes"]) else "Sale, pero míralo antes",
                       "Puedes llevarlo a VECTOR o guardarlo, pero revisa antes lo marcado.")
            for i, x in sorted(enumerate(u["notes"]), key=lambda p: [*WARNS, p[1]["code"]].index(p[1]["code"])):
                title, text = WARNS.get(x["code"], ("", x["text"]))
                bs = [button("Ver dónde", lambda i=i: self.where(i))] if x.get("at3") else []
                if x["code"] == "slanted":
                    bs.append(button("Ver la otra cara", lambda: self.set_out(not self.conf["out"])))
                self._card("warn", title, text, *bs)
        else:
            what = f"{n} {tr('pliegue' if n == 1 else 'pliegues')}" + (f" {tr('y')} {h} {tr('agujero' if h == 1 else 'agujeros')}" if h else "")
            self._card("ok", "Sale exacto", f"{what}. " + tr("Cierra bien y nada se pisa al abrirse."))
        if self.lost:
            self._card("warn", "", f"{tr('La pieza ha cambiado: ya no se usa el ajuste propio del pliegue')} {', '.join(map(str, sorted(self.lost)))}.")
        self._line("Espesor detectado", num(u["t"], 3) + " mm")
        self._line("Medida abierta" if u["ok"] else "Medida de esta parte", " × ".join(num(v) for v in u["size"]) + " mm")
        if stops:
            return
        self.p.addWidget(label("CARA QUE SE VE", "fmLbl"))
        self._seg(("La de dentro", "La de fuera"), int(self.conf["out"]), lambda i: self.set_out(bool(i)))
        if n:
            self.p.addWidget(label("ALARGAMIENTO DE TODOS LOS PLIEGUES", "fmLbl"))
            self._stretch(self.rule(), u["bends"][0])

    def _one(self, b: dict) -> None:
        from forms_panels import button, label
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(label(f"{tr('PLIEGUE')} {b['n']}", "fmLbl", False), 1)
        h.addWidget(button("Ver todos", lambda: self.pick(0)))
        self.p.addWidget(w)
        f = QFrame()
        f.setObjectName("fsCard")
        lay = QVBoxLayout(f)
        self._line("Ángulo", f"{num(b['angle'])}° {tr('hacia ' + DIR[b['dir']][0])}", lay)
        self._line("Largo", num(sum(math.dist(*s) for s in b["line"])) + " mm", lay)
        self.p.addWidget(f)
        own = self._own().get(b["n"], {})
        rule = {**self.rule(), **own}
        if "k" in own:
            rule.pop("bd", None)
        self._stretch(rule, b)
        if not own:
            return
        x = button("Igual que los demás", lambda: self.set_rule({}, "Ajuste"))
        self.p.addWidget(x, 0, Qt.AlignLeft)
        if "plain" in self.u:
            f = QFrame()
            f.setObjectName("fsCard")
            lay = QVBoxLayout(f)
            for name, was, now in zip(("Ancho", "Alto"), self.u["plain"], self.u["size"]):
                if abs(was - now) > 5e-4:
                    self._line(tr(name) + ", " + tr("antes"), num(was) + " mm", lay)
                    self._line(tr(name) + ", " + tr("ahora"), num(now) + " mm", lay)
            if lay.count():
                self.p.addWidget(f)

    def _stretch(self, rule: dict, b: dict) -> None:
        """Factor K o descuento, y el radio. `b` = el pliegue elegido, o el primero si es para todos."""
        from forms_panels import label
        if b["deduction"] is None and self.sel:                # 180° o más
            self._field("k", "Factor K", num(rule.get("k", S.K), 4), tr("hasta 0,5"), lambda t: self._type("k", t, {}))
            self.p.addWidget(label("En un pliegue de 180° o más solo se puede usar el factor K, con el radio que trae la pieza."))
            return
        bd = rule.get("bd") is not None
        r = {"r": rule["r"]} if rule.get("r") else {}
        self._seg(("Factor K", "Descuento"), int(bd), lambda i: int(bd) != i and self.set_rule(
            {**r, "bd": round(b["deduction"], 4)} if i and b["deduction"] is not None else {**r, "k": S.K}, "Descuento" if i else "Factor K"))
        if bd:
            self._field("bd", "Descuento", num(rule["bd"], 4), "mm", lambda t: self._type("bd", t, r))
            self.p.addWidget(label("Lo que tu taller resta por este pliegue. La pieza doblada mide lo mismo por fuera." if self.sel else
                                   "Lo que tu taller resta en cada pliegue. La pieza doblada mide lo mismo por fuera."))
        else:
            self._field("k", "Factor K", num(rule.get("k", S.K), 4), tr("hasta 0,5"), lambda t: self._type("k", t, r))
            self.p.addWidget(label("Orientativo: depende del material y de la máquina. Antes de cortar muchas, haz una prueba en el taller."))
        same = len({round(x["r"], 4) for x in self.u["bends"]}) == 1
        left = {k: rule[k] for k in ("k", "bd") if k in rule}
        self._field("r", "Radio interior", num(rule["r"], 4) if rule.get("r") else "", "mm", lambda t: self._type("r", t, left),
                    f"{tr('El de la pieza')}" + (f" · {num(b['r'])}" if not rule.get("r") and (self.sel or same) else ""))

    def _type(self, key: str, text: str, rest: dict) -> None:
        names = {"k": "Factor K", "bd": "Descuento", "r": "Radio interior"}
        try:
            v = self._number(text)
        except ValueError as e:
            self.bad = str(e)
            self.fill()
            return
        self.set_rule({**rest, **({} if v is None else {key: v})}, names[key])

    # ------------------------------------------------------------------ sacar
    def _name(self) -> str:
        return f"{self.v.s.doc['name']} · {tr('desplegado')}"

    def _ready(self) -> bool:
        if self.to_vector.isEnabled() and self.on:
            return True
        self.ui.say("Abre antes la chapa con «Desplegar»" if not self.on else "Espera un momento: aún está calculando" if self.v.busy else
                    "Este desplegado no se puede sacar: mira por qué en el panel")
        return False

    def send_vector(self) -> bool:
        if not self._ready() or not self.fix.warn_out():
            return False
        try:
            path = SO.save_vector(self.u, self._name(), self.v.cfg)
        except (OSError, ValueError) as e:
            self.v._warn(tr("No se ha podido llevar a VECTOR: ") + claro(e))
            return False
        self._note(path)
        if self.v.shell is None or not hasattr(self.v.shell, "open_in"):
            self.v._info(tr("Guardado en los dibujos de VECTOR: ") + os.path.basename(path))
            return True
        return bool(self.v.shell.open_in("vector", path, "forms", True))

    def save_dxf(self) -> str:
        import free_export as FE
        import free_export_ui as FEU
        if FEU.deny(self.v, "forms", FE.PRINT, tr("El desplegado en DXF")):     # versión gratuita (D-281)
            return ""
        if not self._ready() or not self.fix.warn_out():
            return ""
        path = self.v._save_path(tr("Guardar el desplegado"), self._name() + ".dxf", "DXF (*.dxf)")
        if not path:
            return ""
        try:
            SO.save_dxf(self.u, path)
        except (OSError, ValueError) as e:
            self.v._warn(tr("No se ha guardado el DXF: ") + claro(e))
            return ""
        self._note(path)
        self.ui.say(tr("DXF guardado en milímetros: ") + os.path.basename(path))
        return path

    def _note(self, path: str) -> None:
        from export_visible import note_exports
        self.v.save_now()
        note_exports([path], self.v.path() if not self.v.fresh else "", "forms")


# ---------------------------------------------------------------------------------------------- pestañas
FLANGE = {"flange.l": "25", "flange.a": "90", "flange.r": "2", "flange.from": "0", "flange.to": "0"}


class FlangeCard(QObject):
    """Lo que falta para hacer una o varias pestañas: aristas y medidas. Se prueba en el motor sin cambiar la receta."""

    def __init__(self, ui):
        super().__init__(ui)
        self.ui, self.v = ui, ui.v
        self.trial: dict | None = None                       # {asked, bad}
        self._soon = QTimer(self, singleShot=True, interval=150, timeout=self.test)

    @property
    def on(self) -> bool:
        return self.v.tool == "flange"

    def edges(self) -> list[dict]:
        return self.v.v.chosen_edges() if self.on else []

    def values(self) -> dict:
        o = self.v.value
        return {"length": o("flange.l"), "angle": o("flange.a"), "radius": o("flange.r"), "from": o("flange.from"), "to": o("flange.to")}

    def _step(self) -> dict:
        es = self.edges()
        if not es:
            raise ValueError("Toca antes las aristas donde quieres una pestaña")
        if any(e["kind"] != "line" or e.get("ref") is None for e in es):
            raise ValueError("Una pestaña va en una arista recta")
        return {"edges": [copy.deepcopy(e["ref"]) for e in es], **self.values()}

    def changed(self) -> None:
        """Otras aristas u otra medida."""
        if self.on:
            self.trial = None
            self.v.v.promise(None)
            self.fill()
            self._soon.start()

    def test(self) -> None:
        if not self.on:
            return
        if self.v.busy:
            self._soon.start()
            return
        try:
            step = self._step()
        except ValueError as e:
            self.trial = {"bad": str(e) if self.edges() else ""}
            self.fill()
            return
        doc = self.v.s.doc

        def end(r, err):
            if not self.on or self.v.s.doc is not doc:
                return
            try:
                if self._step() != step:                       # ha cambiado mientras tanto
                    self._soon.start()
                    return
            except ValueError:
                self._soon.start()
                return
            bad = claro(err) if err else next((f["message"] for f in r["failed"] if f["feature"] == r["trial"]), "")
            self.trial = {"bad": bad}
            self.v.v.promise(None if bad else r, r["trial"] if r else "", f"{num(float(step['length']))} mm" if isinstance(step["length"], (int, float)) else "")
            self.fill()
        self.v.work(lambda: self.v.s.trial(lambda p: D.add(p, "flange", **copy.deepcopy(step))), end)

    def why(self) -> str:
        return (self.trial or {}).get("bad", "")

    def apply(self) -> None:
        step = self._step()
        if self.why():
            raise ValueError(self.why())
        many = len(step["edges"])
        self.v.v.promise(None)
        self.v.change("Pestaña" if many == 1 else f"{many} pestañas", lambda p: D.add(p, "flange", **copy.deepcopy(step)))

    def fill(self) -> None:
        if self.on and self.v.feature() is None:
            self.ui._fill_props()
            self.ui._fill_tree()
        self.ui.unfold_btn.setEnabled(not self.edges())

    def props(self) -> None:
        """La tarjeta, en el panel de la derecha."""
        from forms_panels import button, label
        ui, n = self.ui, len(self.edges())
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(label("PESTAÑA", "fmLbl", False), 1)
        got = label("Toca las aristas" if not n else "1 arista elegida" if n == 1 else f"{n} aristas elegidas", "fmHint", False)
        got.setStyleSheet(f"color: {ACCENT};")
        h.addWidget(got)
        ui.p_lay.addWidget(w)
        for key, name, unit in (("flange.l", "Largo por fuera", "mm"), ("flange.a", "Ángulo", "°"), ("flange.r", "Radio interior", "mm"),
                                ("", "SEPARACIÓN DE LAS ESQUINAS", ""), ("flange.from", "Al empezar", "mm"), ("flange.to", "Al acabar", "mm")):
            if not key:
                ui.p_lay.addWidget(label(name, "fmLbl"))
                continue
            e = QLineEdit(self.v.opts[key])
            e.setPlaceholderText(tr(unit))
            e.setToolTip(tr("Un número o una cuenta con tus parámetros") + f" ({unit})")
            e.editingFinished.connect(lambda key=key, e=e: ui.fields.get(key) is e and e.text() != self.v.opts[key] and self._type(key, e.text()))
            ui.fields[key] = e
            ui._row(name, e)
        if n > 1:
            ui.p_lay.addWidget(label(f"Las {n} llevan estas medidas. Si luego quieres una distinta, haz otra Pestaña."))
        if self.why():
            bad = label(self.why(), "")
            bad.setStyleSheet(f"color: {T.DANGER};")
            ui.p_lay.addWidget(bad)
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 2, 0, 6)
        self.go = button("Hacer la pestaña" if n < 2 else f"Hacer {n} pestañas", self.v.apply, "Intro", True)
        self.go.setEnabled(bool(n) and not self.why())
        h.addWidget(self.go)
        h.addWidget(button("Cancelar", lambda: self.v.set_tool("select")))
        h.addStretch(1)
        ui.p_lay.addWidget(w)

    def _type(self, key: str, text: str) -> None:
        self.v.opts[key] = text.strip() or ("0" if key in ("flange.from", "flange.to") else FLANGE[key])
        self.changed()
