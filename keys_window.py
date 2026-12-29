"""La ventana de atajos de FORMS y RENDER: cabe en la pantalla, se desplaza y se busca. Escape o «Cerrar» la quitan."""
from __future__ import annotations

import unicodedata

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

import shell_inside_old as OLD
from settings_link import tr


def _flat(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not unicodedata.combining(c))


class KeysWindow(QDialog):
    """`rows` = [(qué hace, teclas)…]; `intro` = lo que se dice antes, en llano."""

    def __init__(self, parent, title: str, intro: str, rows):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(title)
        self.setModal(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)
        t = QLabel(intro)
        t.setWordWrap(True)
        lay.addWidget(t)
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Buscar un atajo o una tecla"))
        self.find.setAccessibleName(tr("Buscar un atajo o una tecla"))
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self._filter)
        lay.addWidget(self.find)
        body = QWidget()
        g = QGridLayout(body)
        g.setContentsMargins(0, 0, 10, 0)
        g.setHorizontalSpacing(18)
        g.setVerticalSpacing(7)
        g.setColumnStretch(1, 1)
        self.rows = []
        for i, (name, keys) in enumerate(rows):
            k, n = QLabel(keys), QLabel(name)
            f = k.font()
            f.setBold(True)
            k.setFont(f)
            n.setWordWrap(True)
            g.addWidget(k, i, 0, Qt.AlignTop)
            g.addWidget(n, i, 1, Qt.AlignTop)
            self.rows.append((_flat(f"{name} {keys}"), k, n))
        g.setRowStretch(len(self.rows), 1)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setWidget(body)
        lay.addWidget(self.area, 1)
        self.none = QLabel(tr("Ningún atajo se llama así."))
        self.none.hide()
        lay.addWidget(self.none)
        close = QPushButton(tr("Cerrar"))
        close.setDefault(True)
        close.clicked.connect(self.accept)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(close)
        lay.addLayout(h)
        room = parent.window().height() if parent is not None else 800
        self.resize(520, max(360, min(760, room - 120)))

    def _filter(self, text: str) -> None:
        words, any_ = _flat(text).split(), False
        for hay, k, n in self.rows:
            on = all(w in hay for w in words)
            k.setVisible(on)
            n.setVisible(on)
            any_ |= on
        self.none.setVisible(not any_)


def show(parent, title: str, intro: str, rows, env: str) -> KeysWindow:
    d = KeysWindow(parent, title, intro, rows)
    OLD.wear(d, env)
    d.open()
    return d
