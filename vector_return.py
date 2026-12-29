"""«Volver a FORMS» en VECTOR: la nota sobre el lienzo cuando el dibujo abierto es el desplegado que acaba de llegar de una chapa
(D-275, lámina FormsChapa 5). Solo se ve con ese dibujo y mientras el viaje siga pendiente (`shell_open.trip`)."""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

import brand_icons as BI
import settings_link as SL
import theme as T

ACCENT = BI.ACCENT["forms"]


def _same(a: str, b: str) -> bool:
    return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


class ReturnNote(QFrame):
    def __init__(self, view):
        super().__init__(view.canvas)
        self.v = view
        self.setObjectName("vxBack")
        self.setStyleSheet(f"QFrame#vxBack {{ background: {T.CHROME}; border: 1px solid {T.EDGE}; border-radius: 9px; }}"
                           f"QFrame#vxBack QLabel {{ color: {T.TEXT_STRONG}; font-size: 12.5px; background: transparent; }}"
                           f"QFrame#vxBack QPushButton {{ color: {ACCENT}; font-weight: 700; background: transparent; border: 0; padding: 4px 6px; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 5, 6, 5)
        self.text = QLabel()
        self.back = QPushButton(SL.tr("Volver a FORMS") + " ›")
        self.back.setCursor(Qt.PointingHandCursor)
        self.back.clicked.connect(self.go)
        h.addWidget(self.text)
        h.addWidget(self.back)
        self.hide()
        self._soon = QTimer(self, singleShot=True, interval=0, timeout=self.sync)
        view.canvas.installEventFilter(self)
        view.name_edit.textChanged.connect(lambda _t: self._soon.start())     # otro dibujo en la ventana

    def _shell(self):
        w = self.v.window()
        return w if hasattr(w, "open_in") and hasattr(w, "switch") else None

    def pending(self) -> bool:
        shell = self._shell()
        if shell is None:
            return False
        import shell_open as SO
        t = SO.trip(shell)
        return bool(t) and t["desde"] == "forms" and t["destino"] == "vector" and _same(str(t["ref"]), self.v.path)

    def words(self) -> str:
        name = (self.v.doc.get("name") or "").rsplit(" · " + SL.tr("desplegado"), 1)[0]
        ln = self.v.doc.get("laser")
        if not ln:
            return SL.tr("Desplegado de «{n}», a tamaño real. Es un dibujo nuevo: la pieza no cambia.").format(n=name)
        k = len(ln["pieces"])
        return (SL.tr("1 pieza de «{n}», a tamaño real y enlazada.") if k == 1 else SL.tr("{k} piezas de «{n}», a tamaño real y enlazadas.")).format(k=k, n=ln["name"])

    def sync(self) -> None:
        import shell_frame_back as FBK
        on = self.pending() and not FBK.framed(self._shell())     # con el marco nuevo, lo dice él
        if on:
            self.text.setTextFormat(Qt.PlainText)
            self.text.setText(self.words())
        self.setVisible(on)
        self.place()

    def place(self) -> None:
        if self.isHidden():
            return
        self.adjustSize()
        c = self.v.canvas
        # a la derecha de la paleta y debajo de los avisos, sin salirse
        self.move(max(96, min((c.width() - self.width()) // 2, c.width() - self.width() - 12)), 46)
        self.raise_()

    def go(self) -> None:
        self.v.save_now()
        shell = self._shell()
        self.hide()
        if shell is not None:
            import shell_open as SO
            SO.go_back(shell, True)

    def eventFilter(self, o, e) -> bool:
        if e.type() == QEvent.Show:
            self._soon.start()
        elif e.type() == QEvent.Resize:
            self.place()
        return False


def install(view) -> None:
    view.vx_back = ReturnNote(view)
