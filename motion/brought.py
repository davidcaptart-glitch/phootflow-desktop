"""«Traído»: los dibujos y diseños enlazados de la animación, cada uno con su miniatura y si su original ha cambiado."""
from __future__ import annotations

import copy

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

import brand_icons as BI
import motion.link as L
import motion.model as M
import motion.paint as P
import shell_frame as SF
import shell_inside as IN
import theme as T

WIDTH, THUMB = 208, (164, 92)
SAYS = {"ok": "Enlazado · {}", "changed": "Ha cambiado", "missing": "No se encuentra", "broken": "No se puede leer"}


def thumb(view, g: dict, dpr: float) -> QPixmap:
    """El grupo solo, sin moverse. Detrás, claro u oscuro: lo que lo deje ver."""
    w, h = (round(v * dpr) for v in THUMB)
    kids = [copy.copy(c) for c in M.inside(view.doc, g["id"])]
    for c in kids:
        c.update(parent="" if c["parent"] == g["id"] else c["parent"], start=0, dur=M.LAYER_DUR, keys={}, moves={})
    doc = {"w": g["w"], "h": g["h"], "bg": "", "fps": "25", "layers": kids}
    k = min(w / g["w"], h / g["h"]) * .92
    im = P.Painter(view.painter.photos).frame(doc, 0, max(1, round(g["w"] * k)), max(1, round(g["h"] * k)), skip=view._unread())
    small = im.scaled(24, 24, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_ARGB32)
    ink = [(q.alpha(), q.lightness()) for x in range(24) for y in range(24) for q in [small.pixelColor(x, y)]]
    mass = sum(a for a, _v in ink)
    light = mass > 0 and sum(a * v for a, v in ink) / mass > 170
    out = QPixmap(w, h)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), 7 * dpr, 7 * dpr)
    p.fillPath(path, QColor(T.SURFACE_3 if light else T.TEXT_STRONG))
    p.setClipPath(path)
    p.drawImage((w - im.width()) // 2, (h - im.height()) // 2, im)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class Card(QFrame):
    def __init__(self, view, key: tuple):
        super().__init__()
        self.view, self.key, self.state, self.on = view, key, "", False
        self.setFocusPolicy(Qt.TabFocus)
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(9, 9, 9, 9)
        v.setSpacing(4)
        self.pic, self.name, self.kind, self.says = QLabel(), QLabel(), QLabel(), QLabel()
        self.pic.setFixedSize(QSize(*THUMB))
        self.kind.setTextFormat(Qt.PlainText)
        self.name.setTextFormat(Qt.PlainText)
        self.b = IN.button("Actualizar", lambda: self.view.link_do(self.key, self.state))
        for w in (self.pic, self.name, self.kind, self.says, self.b):
            v.addWidget(w)
            if isinstance(w, QLabel):
                w.setAttribute(Qt.WA_TransparentForMouseEvents)

    def show_as(self, g: dict, n: int, state: str, on: bool) -> None:
        self.state, self.on = state, on
        kind, _env = L.KINDS[g["link"]["kind"]]
        name = M.layer_name(g)
        fm = self.name.fontMetrics()
        self.name.setText(fm.elidedText(name, Qt.ElideRight, THUMB[0] - 4))
        self.name.setStyleSheet("font-weight: 600;")
        self.kind.setText(kind)
        self.kind.setStyleSheet(f"color: {T.TEXT_SOFT}; font-size: 14px;")
        many = "1 capa" if n == 1 else f"{n} capas"
        self.says.setText(SAYS[state].format(many))
        self.says.setStyleSheet(f"font-size: 14px; color: {self.view.tone() if state == 'ok' else T.WARN};")
        self.b.setText({"changed": "Actualizar", "missing": "Buscar…", "broken": "Buscar…"}.get(state, ""))
        self.b.setVisible(state != "ok")
        where = " · ".join(x for x in (g["link"]["orig"], g["link"].get("sheet_name")) if x)
        self.setToolTip(where)
        self.setAccessibleName(f"{name}, {kind}, {self.says.text()}")
        self.pic.setPixmap(thumb(self.view, g, self.devicePixelRatioF()))
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(self.view.tone() if self.on or self.hasFocus() else T.EDGE), 1.5 if self.on or self.hasFocus() else 1))
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 9, 9)
        p.end()

    def mousePressEvent(self, e):
        self.view.choose_link(self.key)
        e.accept()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.view.choose_link(self.key)
        else:
            super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        self.view.choose_link(self.key)
        self.view.link_menu(self.key, e.globalPos())


class Brought(SF.Group):
    """La columna de la izquierda. Sin nada enlazado, no está."""

    def __init__(self, view):
        super().__init__(view, "Traído de otros módulos")
        self.view, self.cards, self.cut = view, {}, 18
        v = QVBoxLayout(self)
        v.setContentsMargins(9, 12, 6, 14)
        v.setSpacing(8)
        head = QLabel("Traído")
        head.setStyleSheet(f"{T.ui_css(T.UI_TITLE)} font-size: 19px; font-weight: 600; padding-left: 4px;")
        self.box = QWidget()
        self.rows = QVBoxLayout(self.box)
        self.rows.setContentsMargins(0, 0, 4, 0)
        self.rows.setSpacing(8)
        foot = QLabel("Si cambias el original, te avisa. Nada se actualiza solo.")
        foot.setWordWrap(True)
        foot.setStyleSheet(f"color: {T.TEXT_SOFT}; font-size: 13px;")
        foot.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self.rows.addWidget(foot)
        self.rows.addStretch(1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        self.box.setAutoFillBackground(False)
        IN.dress(self.box, "motion", "PF-VID")
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.scroll.setWidget(self.box)
        v.addWidget(head)
        v.addWidget(self.scroll, 1)

    def wanted(self) -> int:
        """El alto que pide lo que lleva."""
        self.rows.activate()
        w = WIDTH - 24
        return self.rows.totalHeightForWidth(w) + 64 if self.rows.hasHeightForWidth() else self.rows.sizeHint().height() + 64

    def sync(self) -> None:
        got = L.linked(self.view.doc)
        for key in [k for k in self.cards if k not in got]:
            c = self.cards.pop(key)
            c.hide()
            c.deleteLater()
        for i, (key, gs) in enumerate(got.items()):
            if key not in self.cards:
                self.cards[key] = Card(self.view, key)
            c = self.cards[key]
            if self.rows.indexOf(c) != i:
                self.rows.insertWidget(i, c)
            pieces = [x for x in L.pieces(self.view.doc, gs[0]["id"]) if x["piece"].get("id") != "bg"]
            c.show_as(gs[0], len(pieces), self.view.link_state(gs[0]["link"]), any(g["id"] in self.view.tl.sel for g in gs))


def icon(link: dict, size: int, muted: bool = False) -> QPixmap:
    return BI.pixmap(L.KINDS[link["kind"]][1], size, muted)
