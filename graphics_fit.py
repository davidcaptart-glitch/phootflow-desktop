"""GRAPHICS · que la ventana quepa en pantallas bajas (768 o 900 px de alto).

Las columnas altas de Graphics (carril de iconos, panel de bibliotecas con sus pestañas, columna de herramientas)
sumaban su altura mínima a la vista entera: `GraphicsView` no bajaba de ~816 px y, como el `QStackedWidget` del Shell
toma la mayor de sus vistas, la ventana de PhootFlow no bajaba de ~956 px en ningún módulo. `vscroll(w)` mete una de
esas columnas en un `QScrollArea` vertical sin marco: con sitio se ve igual; sin él, se desplaza en lugar de empujar
la ventana. Conserva el ancho fijo de la columna y su visibilidad (ocultar la caja oculta la columna).
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QScrollArea, QSizePolicy, QTabWidget, QWidget

MAX_MIN_HEIGHT = 520   # lo más alto que puede pedir `GraphicsView` (lo comprueba tests/test_graphics_fit.py)
_QWIDGETSIZE_MAX = (1 << 24) - 1


class _Column(QScrollArea):
    """Caja de desplazamiento que deja ver y ocultar la columna como si fuera ella."""

    def __init__(self, inner: QWidget):
        super().__init__()
        self.inner = inner
        self.setObjectName((inner.objectName() or "col") + "Scroll")
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setSizePolicy(QSizePolicy.Fixed if inner.maximumWidth() < _QWIDGETSIZE_MAX else QSizePolicy.Preferred,
                           QSizePolicy.Expanding)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet("QScrollArea { background: transparent; border: 0; }")
        if inner.maximumWidth() < _QWIDGETSIZE_MAX:          # columna de ancho fijo: la caja, igual
            self.setFixedWidth(inner.maximumWidth())
        self.setWidget(inner)
        self.setMinimumHeight(0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if isinstance(self.inner, QTabWidget):               # las pestañas miden lo de la caja: la más ancha no corta a las demás
            self.inner.setMaximumWidth(max(1, self.viewport().width()))

    def minimumSizeHint(self):
        s = super().minimumSizeHint()
        s.setHeight(min(s.height(), 80))
        return s


def vscroll(w: QWidget) -> QScrollArea:
    """`w` dentro de una caja con desplazamiento vertical (ver el docstring del módulo)."""
    return _Column(w)
