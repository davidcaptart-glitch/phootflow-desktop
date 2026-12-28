"""Ancho mínimo de la zona de trabajo del Shell = el del módulo que se ve.

Un `QStackedWidget` pide el mínimo de su página más ancha, se vea o no: con RENDER creado, la ventana no bajaba de
1435 px aunque se estuviera en Graphics. Aquí, las páginas que no se ven pasan a `QSizePolicy.Ignored` y mínimo
0 (el layout deja de contarlas) y la que se ve vuelve a su política de siempre. Vale para todo lo que se ponga en la pila
(módulos, espacios, Library, Ajustes) y para quien cambie la página por su cuenta (`shell_panes`).

Lo mismo al entrar una página nueva sin verse (un módulo que se prepara por detrás, `Shell._prewarm_try`): antes solo se
miraba al cambiar de página, y mientras tanto su mínimo ensanchaba la ventana (de 1440 a 1843 px con STUDIO), que no vuelve sola.

`watch(shell)` se engancha una vez a `shell.stack` (la llama `shell_wiring.on_switch`: la pila no existe aún cuando
se instala lo demás)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QSizePolicy

_KEY = "_pf_fit_policy"        # política de cada página antes de esconderla


class _Leave(QObject):
    """Una página que sale de la pila (vista dividida, ventana suelta, vista prestada) recupera su política."""

    def __init__(self, stack):
        super().__init__(stack)
        self.stack = stack

    def eventFilter(self, w, ev):
        if ev.type() == QEvent.Type.ParentChange and self.stack.indexOf(w) < 0:
            restore(w)
        return False


class _Enter(QObject):
    """Una página recién llegada, antes de que la pila se recoloque. PySide6 6.8 no tiene `widgetAdded`; donde está, llega antes."""

    def eventFilter(self, stack, ev):
        if ev.type() == QEvent.Type.LayoutRequest:
            fit_new(stack)
        return False


def fit_new(stack) -> None:
    cur = stack.currentWidget()
    if any(w is not cur and w.property(_KEY) is None for w in map(stack.widget, range(stack.count()))):
        fit(stack)


def restore(w) -> None:
    saved = w.property(_KEY)
    if saved is not None:
        h, v, mw, mh = saved
        w.setSizePolicy(QSizePolicy.Policy(h), QSizePolicy.Policy(v))
        w.setMinimumSize(mw, mh)
        w.setProperty(_KEY, None)


def watch(shell) -> None:
    stack = getattr(shell, "stack", None)
    if stack is None or not hasattr(stack, "currentChanged") or getattr(stack, "_pf_fit", False):
        if stack is not None and getattr(stack, "_pf_fit", False):
            fit(stack)
        return
    stack._pf_fit = True
    stack._pf_leave = _Leave(stack)
    stack.currentChanged.connect(lambda _i: fit(stack))
    stack._pf_enter = _Enter(stack)
    stack.installEventFilter(stack._pf_enter)
    if hasattr(stack, "widgetAdded"):
        stack.widgetAdded.connect(lambda _i: fit_new(stack))
    fit(stack)


def fit(stack) -> None:
    """La página que se ve con su política; las demás, ignoradas para el tamaño."""
    cur = stack.currentWidget()
    for i in range(stack.count()):
        w = stack.widget(i)
        if w is None:
            continue
        if w is cur:
            restore(w)
        elif w.property(_KEY) is None:
            sp = w.sizePolicy()
            w.setProperty(_KEY, [sp.horizontalPolicy().value, sp.verticalPolicy().value,
                                 w.minimumWidth(), w.minimumHeight()])
            w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            w.setMinimumSize(0, 0)       # un mínimo puesto a mano también contaría
            leave = getattr(stack, "_pf_leave", None)
            if leave is not None:
                w.removeEventFilter(leave)
                w.installEventFilter(leave)
    if stack.layout() is not None:
        stack.layout().invalidate()      # el mínimo guardado se rehace ya, no al siguiente repintado
    stack.updateGeometry()
