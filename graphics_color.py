"""Selector de color de Graphics (ColorButton) y cuentagotas de pantalla.

Sale de graphics.py (G12); graphics.py lo reexporta: `graphics.<nombre>` sigue valiendo."""
from __future__ import annotations

import copy
import json
import math
import os
import threading
import time

import numpy as np
from PySide6.QtCore import QMimeData, QObject, QPointF, QRectF, QSettings, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QIcon, QImage, QPainter, QPainterPath, QPen,
                           QPixmap, QTransform)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFontComboBox, QFormLayout, QFrame,
                               QGraphicsItem, QGraphicsScene, QGraphicsView, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QMenuBar, QMessageBox,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QStackedWidget, QTabWidget, QToolButton,
                               QVBoxLayout,
                               QWidget, QWidgetAction)

import actions.bind as AB
import engine as E
import export_formats as EF
import fx_engine as FX
import fx_ui as FXU
import graphics_engine as G
import graphics_history as GH
import graphics_textfx as TFX
import icons as I
import theme as T
import ui as PUI
from graphics_style import (  # noqa: F401
    _swatch_icon,
)

class ColorButton(QPushButton):
    """Botón de color con la paleta de la marca, los colores del diseño y «Personalizado…»."""
    changed = Signal(str)

    def __init__(self, value="#000000", allow_none=False, extra=None):
        super().__init__()
        self.value = value
        self.allow_none = allow_none
        self.extra = extra or (lambda: [])
        self.setFixedHeight(26)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._menu)
        self.set(value)

    def set(self, v):
        self.value = v or "#00000000"
        self.setIcon(_swatch_icon(self.value, 14))
        self.setText(" Sin color" if self.value.endswith("00") and len(self.value) == 9 else " " + self.value[:7])

    def _menu(self):
        """Panel de color: los del documento y la marca, una paleta por defecto, código hex, cuentagotas
        (cualquier punto de la pantalla), sin color y el selector completo."""
        m = QMenu(self)
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)

        def grid(title, cols):
            if not cols:
                return
            lab = QLabel(title)
            lab.setObjectName("muted")
            v.addWidget(lab)
            g = QGridLayout()
            g.setSpacing(4)
            for i, c in enumerate(cols):
                b = QToolButton()
                b.setFixedSize(24, 24)
                b.setToolTip(c[:7].upper())
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(f"QToolButton {{ background: {G.qcolor(c).name()}; border: 1px solid {T.EDGE_HOVER}; "
                                "border-radius: 4px; } QToolButton:hover { border: 2px solid white; }")
                b.clicked.connect(lambda _=False, c=c: (m.close(), self._pick(c)))
                g.addWidget(b, i // 8, i % 8)
            v.addLayout(g)
        doc = [c for c in dict.fromkeys(self.extra()) if not (len(c) == 9 and c.endswith("00"))][:16]
        grid("Colores del documento y de la marca", doc)
        grid("Por defecto", DEFAULT_COLORS)
        row = QHBoxLayout()
        hx = QLineEdit(self.value[:7])
        hx.setPlaceholderText("#RRGGBB")
        hx.setMaximumWidth(100)

        def take_hex():
            t = hx.text().strip()
            t = t if t.startswith("#") else "#" + t
            if QColor(t).isValid() and len(t) in (4, 7, 9):
                m.close()
                self._pick(QColor(t).name(QColor.HexRgb).upper() if len(t) == 4 else t.upper())
        hx.returnPressed.connect(take_hex)
        row.addWidget(hx)
        drop = QPushButton("Cuentagotas")
        drop.setToolTip("Clic en cualquier punto de la pantalla (una foto del lienzo, por ejemplo)")
        drop.clicked.connect(lambda: (m.close(), QTimer.singleShot(80, self._eyedropper)))
        row.addWidget(drop)
        v.addLayout(row)
        row2 = QHBoxLayout()
        if self.allow_none:
            nb = QPushButton("Sin color")
            nb.clicked.connect(lambda: (m.close(), self._pick("#00000000")))
            row2.addWidget(nb)
        more = QPushButton("Más colores…")
        more.clicked.connect(lambda: (m.close(), self._custom()))
        row2.addWidget(more)
        v.addLayout(row2)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(box)
        m.addAction(wa)
        m.exec(self.mapToGlobal(self.rect().bottomLeft()))

    def _eyedropper(self):
        """El siguiente clic, en cualquier sitio, toma el color de ese píxel de la pantalla (Esc: cancelar)."""
        self._dropper = _EyeDropper(self._pick)
        QApplication.instance().installEventFilter(self._dropper)
        QApplication.setOverrideCursor(Qt.CrossCursor)

    def _custom(self):
        c = QColorDialog.getColor(G.qcolor(self.value), self, "Color", QColorDialog.ShowAlphaChannel)
        if c.isValid():
            self._pick(c.name(QColor.HexRgb).upper() + ("" if c.alpha() == 255 else f"{c.alpha():02X}"))

    def _pick(self, c):
        self.set(c)
        self.changed.emit(c)


DEFAULT_COLORS = ["#000000", "#545454", "#737373", "#A6A6A6", "#D9D9D9", "#FFFFFF", "#FF3131", "#FF5757",
                  "#FF66C4", "#CB6CE6", "#8C52FF", "#5E17EB", "#0097B2", "#0CC0DF", "#5CE1E6", "#38B6FF",
                  "#5271FF", "#004AAD", "#00BF63", "#7ED957", "#C1FF72", "#FFDE59", "#FFBD59", "#FF914D"]


class _EyeDropper(QObject):
    def __init__(self, cb):
        super().__init__()
        self.cb = cb

    def _end(self):
        QApplication.instance().removeEventFilter(self)
        QApplication.restoreOverrideCursor()

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QCursor, QGuiApplication
        if ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Escape:
            self._end()
            return True
        if ev.type() == QEvent.MouseButtonPress:
            pos = QCursor.pos()
            scr = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
            g = scr.geometry()
            img = scr.grabWindow(0, pos.x() - g.x(), pos.y() - g.y(), 1, 1).toImage()
            self._end()
            if not img.isNull():
                self.cb(img.pixelColor(0, 0).name(QColor.HexRgb).upper())
            return True
        return False
