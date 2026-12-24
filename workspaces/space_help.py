"""La ayuda «?» de un espacio: su ficha en «¿Qué hace cada módulo?» (`assets/modulos/espacios/<id>.json`).

`install(frame)` pone el botón en la cabecera del espacio y F1 en toda su ventana. Sin el Shell no abre nada."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut

import modules_help as MH
import workspaces.view_kit as VK


def install(frame):
    """El botón «?» arriba a la derecha y F1. Devuelve el botón."""
    target = f"ws:{frame.ws.id}"

    def show():
        MH.open_screen(target)
    b = VK.button("?", "flat", tip="Qué hace este espacio y cómo empezar (F1)")
    b.setAccessibleName("Ayuda de este espacio")
    b.setFixedWidth(28)
    b.clicked.connect(show)
    frame.header_right(b)
    key = QShortcut(QKeySequence(Qt.Key_F1), frame)
    key.setContext(Qt.WidgetWithChildrenShortcut)
    key.activated.connect(show)
    return b
