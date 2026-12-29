"""FASHION sin ninguna prenda, en el marco nuevo: las del catálogo a la vista, para empezar con un clic, y «Abrir un proyecto».

La pone `fashion_frame` en la zona de trabajo (`fa_work`) mientras el proyecto está vacío. No guarda nada suyo: añade con
`FashionView.add_from_catalog`, abre con `open_projects` y las miniaturas son las del catálogo del panel Modelo."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget

import shell_buttons as B
import theme as T
from settings_link import tr

GAP = 12


def two_lines(name: str) -> str:
    """Partido por el espacio que deja las dos líneas más parecidas."""
    at = min((i for i, c in enumerate(name) if c == " "), key=lambda i: abs(i - len(name) / 2))
    return name[:at] + "\n" + name[at + 1:]


class StartPage(QScrollArea):
    def __init__(self, view):
        super().__init__()
        self.view, self.cards, self._cols = view, [], (0, 0)
        self.setObjectName("fsStart")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w = QWidget()
        w.setObjectName("fsBody")
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(6)
        v.addStretch(1)
        for name, text in (("fsTitle", "¿Con qué prenda empezamos?"), ("fsText", "Pulsa una y ya puedes darle color, estamparla y verla vestida.")):
            lb = QLabel(tr(text))
            lb.setObjectName(name)
            lb.setAlignment(Qt.AlignCenter)
            lb.setWordWrap(True)
            v.addWidget(lb)
        v.addSpacing(20)
        self.grid = QGridLayout()
        self.grid.setSpacing(GAP)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addLayout(self.grid)
        row.addStretch(1)
        v.addLayout(row)
        v.addSpacing(20)
        self.b_open = QPushButton(tr("Abrir un proyecto…"))
        self.b_open.setObjectName("fsOpen")
        self.b_open.setToolTip(tr("Los guardados, y los eliminados por si quieres recuperar uno"))
        self.b_open.clicked.connect(lambda: view.open_projects())
        v.addWidget(self.b_open, 0, Qt.AlignCenter)
        v.addStretch(1)
        self.setWidget(w)
        view.catalog.itemChanged.connect(lambda *_: self.fill())              # cada miniatura, en cuanto está
        self.fill()

    def fill(self) -> None:
        cat = self.view.catalog
        while len(self.cards) < cat.count():
            b = QToolButton()
            b.setObjectName("fsCard")
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setCursor(Qt.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            b.clicked.connect(lambda _=False, b=b: self.view.add_from_catalog(b.property("gid")))
            self.cards.append(b)
            self._cols = (0, 0)
        while len(self.cards) > cat.count():
            self.cards[-1].hide()
            self.cards.pop().deleteLater()
        for i, b in enumerate(self.cards):
            it = cat.item(i)
            b.setProperty("gid", it.data(Qt.UserRole))
            if b.accessibleName() != it.text():
                b.setText(it.text())
                b.setAccessibleName(it.text())
                self._cols = (0, 0)
            b.setToolTip(it.toolTip())
            b.setIcon(it.icon())
        self.lay_cards()

    def lay_cards(self) -> None:
        """Las que quepan por fila, y todas las filas parecidas: siete van juntas o cuatro y tres, nunca seis y una."""
        n, room = len(self.cards), self.viewport().width() - 48
        if not n or room < 100:
            return
        fit = max(1, (room + GAP) // (150 + GAP))
        rows = -(-n // fit)
        cols = -(-n // rows)
        w = max(120, min(210, (room - GAP * (cols - 1)) // cols))
        if (cols, w) == self._cols:
            return
        self._cols = (cols, w)
        two = False
        for i, b in enumerate(self.cards):                                    # un nombre que no cabe, en dos líneas
            name = b.accessibleName()
            long = " " in name and b.fontMetrics().horizontalAdvance(name) * 1.12 > w - 14
            b.setText(two_lines(name) if long else name)
            two = two or long
        for i, b in enumerate(self.cards):
            self.grid.removeWidget(b)
            b.setIconSize(QSize(w - 24, int((w - 24) * 160 / 132)))
            b.setFixedSize(w, int((w - 24) * 160 / 132) + (66 if two else 46))
            self.grid.addWidget(b, i // cols, i % cols)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.lay_cards()

    def paint(self, tone: str) -> None:
        css = f"""
QScrollArea#fsStart, QWidget#fsBody {{ background: {T.BG}; border: 0; }}
QLabel#fsTitle {{ {T.ui_css(T.UI_TITLE)} font-size: 28px; font-weight: 600; color: {T.TEXT_STRONG}; }}
QLabel#fsText {{ font-size: 15px; color: {T.TEXT_SOFT}; }}
QToolButton#fsCard {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 12px; color: {T.TEXT_STRONG}; font-size: 14px; font-weight: 600;
    padding: 8px 4px; }}
QToolButton#fsCard:hover, QToolButton#fsCard:focus {{ background: {T.SURFACE_3}; border: 2px solid {B.tone_of(tone)}; }}
QPushButton#fsOpen {{ background: {T.SURFACE_3}; border: 1px solid {T.EDGE}; border-radius: 10px; color: {T.TEXT_STRONG}; font-size: 14px; font-weight: 600;
    min-height: 42px; padding: 0 22px; }}
QPushButton#fsOpen:hover, QPushButton#fsOpen:focus {{ border-color: {B.tone_of(tone)}; }}"""
        if css != self.styleSheet():
            self.setStyleSheet(css)
