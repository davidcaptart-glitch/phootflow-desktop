"""El botón de noche y día (D-536): una luna o un sol a la izquierda de «Vista»; un clic cambia al momento, clic derecho = Noche, Día o Como Windows.
También en Ajustes › General, «Apariencia». El cambio lo hace `theme_live`; aquí solo se elige y se recuerda.

`READY = False`: no se enseña a nadie hasta que lo visible cambie bien en todos los módulos. Para probarlo, PHOOTFLOW_NOCHE_DIA=1."""
from __future__ import annotations

import os

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication

import shell_buttons as B
import sistema
import theme as T
import theme_live as TL
from settings_link import tr

READY = False
KEY = "look/theme"
CHOICES = ((T.NIGHT, "Noche", "luna"), (T.DAY, "Día", "sol"), (TL.SYSTEM, "Como el Mac" if sistema.MAC else "Como Windows", "pantalla"))


def offered() -> bool:
    return READY or os.environ.get("PHOOTFLOW_NOCHE_DIA", "") == "1"


def chosen(s) -> str:
    v = str(s.value(KEY, T.NIGHT) or T.NIGHT)
    return v if v in [k for k, *_ in CHOICES] else T.NIGHT


def resolved(choice: str) -> str:
    """El tema que toca ahora: el elegido o, «como Windows», el que tenga puesto el equipo."""
    if choice != TL.SYSTEM:
        return choice
    app = QApplication.instance()
    return T.DAY if app is not None and app.styleHints().colorScheme() == Qt.ColorScheme.Light else T.NIGHT


def start(s) -> None:
    """Al abrir, antes de crear la ventana: el aspecto elegido la última vez. PHOOTFLOW_TEMA manda (capturas y pruebas)."""
    if offered() and not os.environ.get("PHOOTFLOW_TEMA"):
        TL.switch(resolved(chosen(s)))


def choose(shell, choice: str) -> None:
    shell.s.setValue(KEY, choice)
    b = getattr(shell.frame_c, "b_look", None)
    if b is not None and b.isVisible() and resolved(choice) != T.THEME["id"]:
        b.set_icon("sol" if resolved(choice) != T.NIGHT else "luna")       # contesta al momento; lo demás viene detrás
        b.repaint()
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        TL.switch(resolved(choice), later=True)
    finally:
        QApplication.restoreOverrideCursor()
    sync(shell)


def toggle(shell) -> None:
    choose(shell, T.NIGHT if T.THEME["id"] != T.NIGHT else T.DAY)


def menu(shell, at: QPoint | None = None) -> None:
    from PySide6 import QtWidgets
    b = shell.frame_c.b_look
    m, now = QtWidgets.QMenu(b), chosen(shell.s)
    for key, name, sign in CHOICES:
        a = m.addAction(B.sign(sign, 18), tr(name) + ("\t✓" if key == now else ""), lambda k=key: choose(shell, k))
        if key == now:
            m.setDefaultAction(a)
            f = a.font()
            f.setBold(True)
            a.setFont(f)
    m.setStyleSheet(f"QMenu::item:default {{ background: {T.SURFACE_3}; }}")
    b.set_on(True)
    m.exec(at or b.mapToGlobal(QPoint(0, b.height() + 10)))
    b.set_on(False)


def button(frame) -> B.FrameButton:
    """El del marco. Se crea siempre y solo se ve si `offered()`."""
    b = B.FrameButton("", "luna")
    b.clicked.connect(lambda: toggle(frame.shell))
    b.setContextMenuPolicy(Qt.CustomContextMenu)
    b.customContextMenuRequested.connect(lambda _p: menu(frame.shell))
    b.setVisible(offered())
    _dress(b)
    return b


def _dress(b) -> None:
    day = T.THEME["id"] != T.NIGHT
    b.set_icon("sol" if day else "luna")
    tip = tr("Pasar a noche") if day else tr("Pasar a día")
    b.setToolTip(tip + "\n" + tr("Botón derecho: noche, día o como el equipo"))
    b.setAccessibleName(tip)


def sync(shell) -> None:
    """El dibujo del botón, la fila de Ajustes y lo que el marco calcula de una vez (la flecha del modo)."""
    fc = shell.frame_c
    b = getattr(fc, "b_look", None)
    if b is not None:
        _dress(b)
    if fc.on:
        fc.refresh()
    w = getattr(getattr(shell, "settings_screen", None), "w_look", None)
    if w is not None and w.currentData() != chosen(shell.s):
        w.blockSignals(True)
        w.setCurrentIndex(max(0, w.findData(chosen(shell.s))))
        w.blockSignals(False)


def install(shell) -> None:
    import weakref

    import shiboken6
    ref = weakref.ref(shell)

    def after(_was, _now):
        sh = ref()
        if sh is not None and shiboken6.isValid(sh):
            sync(sh)

    def system(_scheme):
        sh = ref()
        if sh is not None and shiboken6.isValid(sh) and offered() and chosen(sh.s) == TL.SYSTEM:
            TL.switch(resolved(TL.SYSTEM), later=True)
    TL.after(after)
    QApplication.instance().styleHints().colorSchemeChanged.connect(system)
    sync(shell)
