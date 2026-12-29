"""«Antes y después», siempre a la vista junto a la foto (D-511): la misma pieza en EVENTS, STUDIO y EDITS con el marco nuevo.

Tres botones en columna, arriba a la derecha de la foto y a la izquierda del panel: «Antes» (mantenerlo pulsado = verlo mientras aprietas; un
clic = dejarlo), cortina vertical y cortina horizontal. Otro clic en lo elegido lo quita. La vista le deja su franja (`Dock.lay` aparta la foto), así
que no la tapa. Se quita al recortar y mientras se arrastra encima. El modo es el de siempre (`compare.CompareState`), así que las teclas \\ e Y, los
menús y estos botones dicen lo mismo.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QFontMetricsF, QPainter, QPen, QColor
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QVBoxLayout

import shell_buttons as B
import theme as T
from shell_frame import EDGE_GAP, Group, tr

HOLD_S = 0.3                      # más que esto es «mientras aprietas»
SIZE = {"mouse": (62, 34, 21, 15), "pen": (66, 40, 22, 15), "touch": (72, 50, 26, 17)}       # ancho, alto, dibujo y letra
AIR = 10
ROOM = 400                        # con menos foto que esto, la franja no se aparta y los botones van encima
TIPS = (("full", "Antes", "", "Ver el antes: mantenlo pulsado para verlo mientras aprietas; con un clic se queda (\\)"),
        ("v", "", "cortina_v", "Cortina vertical: el antes a la izquierda; arrastra la línea (Y)"),
        ("h", "", "cortina_h", "Cortina horizontal: el antes arriba; arrastra la línea (Y)"))


class Key(QAbstractButton):
    def __init__(self, word: str, sign: str, tip: str):
        super().__init__()
        self.sign, self.color, self.mode, self.on = sign, T.TEXT_STRONG, "mouse", False
        self.setText(word)
        self.setToolTip(tip)
        self.setAccessibleName(tip.split(":")[0])
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def _font(self):
        return T.ui_font(T.UI_TEXT, SIZE[self.mode][3], 700 if self.on else 500)

    def sizeHint(self) -> QSize:
        w, h, _z, _f = SIZE[self.mode]
        return QSize(max(w, int(QFontMetricsF(T.ui_font(T.UI_TEXT, SIZE[self.mode][3], 700)).horizontalAdvance(self.text())) + 14), h)

    minimumSizeHint = sizeHint

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = B.frame_path(QRectF(self.rect()).adjusted(1, 1, -1, -1), 9, 2.7)
        if self.on or self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(self.color if self.on else T.SURFACE_3))
            p.drawPath(path)
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(T.TEXT_STRONG), 2))
            p.drawPath(path)
        ink = T.CHROME if self.on else T.TEXT_STRONG
        if self.sign:
            z = SIZE[self.mode][2]
            p.drawPixmap(QPoint((self.width() - z) // 2, (self.height() - z) // 2), B.sign(self.sign, z, ink if self.on else ""))
        else:
            p.setFont(self._font())
            p.setPen(QColor(ink))
            p.drawText(self.rect(), Qt.AlignCenter, self.text())
        p.end()


class Dock(Group):
    """`deck` = las tareas del módulo (`shell_frame_tasks.Deck`); `canvas` = su foto, con `cmp`; `put(modo)` = el `set_compare` de siempre."""

    def __init__(self, deck, canvas, put):
        super().__init__(deck.host, tr("Antes y después"))
        self.deck, self.canvas, self.put = deck, canvas, put
        self.away = self.want = False
        self._t, self._was, self._seen = 0.0, "off", None
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 4, 4, 4)
        v.setSpacing(2)
        self.b: dict[str, Key] = {}
        for mode, word, sign, tip in TIPS:
            b = self.b[mode] = Key(tr(word) if word else "", sign, tr(tip))
            v.addWidget(b)
        self.b["full"].pressed.connect(self._down)
        self.b["full"].released.connect(self._up)
        for mode in ("v", "h"):
            self.b[mode].clicked.connect(lambda _=False, m=mode: self.choose(m))
        canvas.installEventFilter(self)

    def choose(self, mode: str) -> None:
        self.put("off" if self.canvas.cmp.mode == mode else mode)
        self.sync()

    def _down(self) -> None:
        self._t, self._was = time.monotonic(), self.canvas.cmp.mode
        if self._was != "full":
            self.put("full")
            self.sync()

    def _up(self) -> None:
        if time.monotonic() - self._t >= HOLD_S:            # mientras se aprieta: al soltar, como estaba
            self.put(self._was if self._was != "full" else "off")
        elif self._was == "full":
            self.put("off")
        self.sync()

    def sync(self) -> None:
        now = (self.canvas.cmp.mode, self.deck.fc.shade(self.deck.env) and B.color_of(self.deck.env, self.deck.fc.shade(self.deck.env)), self.deck.fc.mode)
        if now == self._seen:
            return
        again = self._seen is None or self._seen[2] != now[2]
        self._seen = now
        for mode, b in self.b.items():
            b.on, b.color, b.mode = mode == now[0], now[1] or B.color_of(self.deck.env), now[2]
            b.setAccessibleDescription(tr("Puesto") if b.on else "")
            if again:
                b.updateGeometry()
            b.update()
        if again:
            self.layout().invalidate()                       # escondido, no se entera de que sus botones miden otra cosa

    def lay(self, d: dict, show: bool, m: list) -> None:
        """Su sitio, y lo que se aparta la foto (`m`)."""
        k = self.deck
        self.want = show
        self.sync()
        r, z = d["r"], self.layout().totalSizeHint()
        x = r.right() + 1 - EDGE_GAP - z.width()
        if k.pen_side() == "right":
            x -= k.side_w() + 12
        if k.at and k.has_panel() and k.panel_side() == "right":
            x = k.panel.x() - AIR - z.width()
        self.setGeometry(x, d["top"], z.width(), z.height())
        if show and x - AIR - r.left() - m[0] >= ROOM:
            m[2] = max(m[2], r.right() + 1 - x + AIR)
        self.setVisible(show and not self.away)
        self.canvas.cmp.top = self._top(d)

    def _top(self, d: dict) -> int:
        """Por debajo de los grupos de arriba: ahí se leen «ANTES» y «DESPUÉS»."""
        c, h = self.canvas, self.deck.host
        return max(0, d["top"] - c.mapTo(h, QPoint(0, 0)).y()) if h.isAncestorOf(c) else 0

    def _aside(self, on: bool) -> None:
        if on != self.away:
            self.away = on
            self.setVisible(self.want and not on)

    def eventFilter(self, w, e):
        t = e.type()
        if t == QEvent.Paint:
            self.sync()                                      # el modo también cambia con las teclas y los menús
        elif t == QEvent.MouseMove and e.buttons() and not w.cmp.dragging:
            near = QRect(self.mapToGlobal(QPoint(0, 0)), self.size()).adjusted(-24, -24, 24, 24)
            self._aside(near.contains(e.globalPosition().toPoint()) or self.away)
        elif t in (QEvent.MouseButtonRelease, QEvent.Leave):
            self._aside(False)
        return False
