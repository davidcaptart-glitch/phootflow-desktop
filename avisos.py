"""Un aviso corto encima del lienzo que se va solo: para que una orden sin nada que hacer lo diga en vez de quedarse callada.

`say(lienzo, texto)`. Es de quien no tenga ya el suyo (VECTOR, EDITS, EVENTS y FASHION tienen el de su distribución)."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QWidget

import theme as T

TOP, MS = 78, 4500                          # debajo de la barra de arriba del marco


def say(parent: QWidget, text: str) -> QLabel | None:
    lab = parent.__dict__.get("_aviso")
    if not text:
        if lab is not None:
            lab.hide()
        return None
    if lab is None:
        lab = parent.__dict__["_aviso"] = QLabel(parent)
        lab.setObjectName("aviso")
        lab.setAttribute(Qt.WA_TransparentForMouseEvents)
        lab.setStyleSheet(f"QLabel#aviso {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 16px; color: {T.TEXT_STRONG};"
                          " padding: 6px 14px; font-size: 13px; }")
        lab.timer = QTimer(lab)
        lab.timer.setSingleShot(True)
        lab.timer.timeout.connect(lab.hide)
    lab.setMinimumSize(0, 0)
    lab.setMaximumSize(16777215, 16777215)
    lab.setWordWrap(False)
    lab.setText(text)
    lab.adjustSize()
    room = max(160, parent.width() - 40)
    if lab.width() > room:
        lab.setWordWrap(True)
        lab.setFixedWidth(room)
        lab.setFixedHeight(lab.heightForWidth(room))
    lab.move((parent.width() - lab.width()) // 2, min(TOP, max(8, parent.height() - lab.height() - 8)))
    lab.show()
    lab.raise_()
    lab.timer.start(MS)
    return lab
