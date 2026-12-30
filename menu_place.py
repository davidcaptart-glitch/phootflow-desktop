"""Dónde se abre un menú que cuelga de un botón. Con el marco nuevo ese botón puede estar escondido (se pide desde «Más», con el teclado o desde
la búsqueda) y el menú salía en la esquina de la ventana, encima de la P: entonces va junto a «Más», y siempre dentro de la ventana."""
from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QMenu, QWidget

GAP = 8


def at(view: QWidget, button: QWidget, menu: QMenu, shown: QPoint | None = None) -> QPoint:
    """El punto (de la pantalla) para `menu.exec`: el de siempre si el botón se ve (`shown`, o debajo de él); si no, junto a «Más»."""
    if button.isVisible():
        return shown if shown is not None else button.mapToGlobal(button.rect().bottomLeft())
    menu.ensurePolished()
    z, win = menu.sizeHint(), view.window()
    mc = getattr(view, "mc", None)
    more = getattr(mc, "bt", {}).get("more")
    side = mc.pen_side() if hasattr(mc, "pen_side") else ""
    if more is not None and more.isVisible():
        p = more.mapTo(win, QPoint(0, 0))
        x, y = p.x(), p.y() - z.height() - GAP
        if side:                                                                       # la barra va por un lado: junto a «Más»
            x, y = p.x() + more.width() + GAP if side == "left" else p.x() - z.width() - GAP, p.y()
        elif y < GAP and p.y() + more.height() + z.height() + GAP <= win.height():        # la barra está arriba: debajo
            y = p.y() + more.height() + GAP
    else:
        c = view.mapTo(win, view.rect().center())
        x, y = c.x() - z.width() // 2, c.y() - z.height() // 2
    x = max(GAP, min(x, win.width() - z.width() - GAP))
    y = max(GAP, min(y, win.height() - z.height() - GAP))
    return win.mapToGlobal(QPoint(x, y))
