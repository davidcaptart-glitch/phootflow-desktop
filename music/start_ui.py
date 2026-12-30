"""El principio de COMPOSE: cinco canciones de partida que ya suenan, una en blanco, un sonido del equipo y las de antes."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

import music.starts as MS
import shell_buttons as B
import theme as T
from music.song_ui import cut, mix


class Card(QAbstractButton):
    """Una de partida: su nombre, cómo es y su ritmo dibujado con las notas que lleva de verdad."""

    def __init__(self, view, key: str):
        super().__init__()
        self.view, self.key = view, key
        name, what, *_ = MS.STYLES[key]
        self.setText(name)
        self.what = what
        self.renew()
        self.setAccessibleName(f"Empezar una canción: {name}. {what}")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(150, 150)

    def renew(self) -> None:
        """Otra canción del mismo estilo: la que se ve es la que sale al pulsar."""
        self.song = MS.draw(self.key)
        self.small = f"{self.song['bpm']} pulsos  ·  {self.song['key']}"
        self.update()

    def sizeHint(self):
        return QSize(260, 260)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        tone, r = self.view.tone(), QRectF(self.rect()).adjusted(1, 1, -1, -1)
        hot = self.underMouse() or self.hasFocus()
        p.setPen(QPen(QColor(T.TEXT_STRONG if self.hasFocus() else B.tone_of(tone) if hot else T.EDGE), 2 if hot else 1))
        p.setBrush(QColor(T.SURFACE_3 if hot else T.SURFACE_2))
        p.drawPath(B.frame_path(r, 12, 18))
        beat, (_b, bass), (chords, _h, how) = self.song["drums"], self.song["bass"], self.song["chords"]
        rows = [(MS.COLORS["drums"], [(i, 1) for i in range(16) if any(line[i] != "." for line in beat[1].values())])] if beat else []
        rows += [(MS.COLORS["bass"], [(s[0], s[1]) for s in bass[0]]), (MS.COLORS[chords], [(s[0], s[1]) for s in how[0]])]
        top, h = 18, max(40.0, self.height() - 126)
        rh = min(96.0, h * .8 / len(rows))
        y = top + (h - rh * len(rows)) / 2
        w = (self.width() - 36) / 16
        for c, notes in rows:
            p.setPen(Qt.NoPen)
            p.setBrush(mix(c, T.SURFACE, .72))
            p.drawPath(cut(QRectF(18, y, w * 16, rh - 5), 6))
            p.setBrush(QColor(B.tone_of(c)))
            for a, n in notes:
                p.drawRect(QRectF(18 + a * w + 2, y + (rh - 5) / 2 - rh / 9, max(3.0, n * w - 4), rh / 4.5))
            y += rh
        x, by, wide = 18, self.height() - 100, self.width() - 36
        for text, px, weight, color, dy, hh in ((self.text(), 21, 600, T.TEXT_STRONG, 0, 28), (self.what, 14.5, 500, T.TEXT_SOFT, 29, 38), (self.small, 13, 500, T.TEXT_SOFT, 68, 20)):
            p.setPen(QColor(color))
            p.setFont(T.ui_font(T.UI_TITLE if px > 20 else T.UI_TEXT, px, weight))
            p.drawText(QRectF(x, by + dy, wide, hh), Qt.TextWordWrap | Qt.AlignLeft | (Qt.AlignVCenter if dy != 29 else Qt.AlignTop), text)
        p.end()


class Start(QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        v.addStretch(2)
        a, b = QLabel("Empieza tu canción"), QLabel("Elige cómo suena y ya se puede escuchar. Luego cambias los acordes, los instrumentos y lo que quieras.")
        a.setObjectName("mStart")
        b.setObjectName("vSoft")
        for w in (a, b):
            w.setAlignment(Qt.AlignHCenter)
            w.setWordWrap(True)
            v.addWidget(w)
        v.addSpacing(12)
        h = QHBoxLayout()
        h.setSpacing(14)
        self.cards = {k: Card(view, k) for k in MS.STYLES}
        for k, c in self.cards.items():
            c.clicked.connect(lambda _=False, k=k: view.begin(k))
            h.addWidget(c, 1)
        v.addLayout(h, 40)
        v.addSpacing(12)
        h = QHBoxLayout()
        h.setSpacing(6)
        h.addStretch(1)
        self.buttons = [view._frame_button(view.blank, "En blanco", "", "Una pista de piano vacía, para tocarla o escribir sus notas"),
                        view._frame_button(view.from_disk, "Con un sonido del equipo", "", "Una grabación, una voz o una música tuya: se queda en su sitio y aquí se usa")]
        for x in self.buttons:
            h.addWidget(x)
        h.addStretch(1)
        v.addLayout(h)
        v.addSpacing(10)
        self.l_old = QLabel("Las de antes")
        self.l_old.setObjectName("vSoft")
        self.l_old.setAlignment(Qt.AlignHCenter)
        v.addWidget(self.l_old)
        self.old = QGridLayout()
        self.old.setSpacing(4)
        v.addLayout(self.old)
        v.addStretch(2)

    def fit(self, h: int) -> None:
        """Las tarjetas crecen con la ventana: el inicio la llena."""
        for c in self.cards.values():
            c.setMaximumHeight(max(220, h * 11 // 20))

    def fill(self) -> None:
        """Las últimas canciones guardadas, y otras cinco para empezar."""
        for c in self.cards.values():
            c.renew()
        while self.old.count():
            w = self.old.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        rows = self.view.STORE.list_projects(self.view.cfg)[:4]
        self.l_old.setVisible(bool(rows))
        self.old.setColumnStretch(0, 1)
        self.old.setColumnStretch(len(rows) + 1, 1)
        for i, r in enumerate(rows):
            b = self.view._frame_button(lambda i=r["id"]: self.view.open_project(i), self.fontMetrics().elidedText(r["name"], Qt.ElideRight, 220), "", r["name"])
            b.set_mode(self.view.mode())
            self.old.addWidget(b, 0, i + 1)
