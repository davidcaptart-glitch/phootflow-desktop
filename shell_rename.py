"""Cambiar el nombre del trabajo en su sitio: se escribe encima del propio nombre, arriba a la izquierda, sin ninguna ventana.

Intro (o pinchar fuera) lo guarda y Esc deja el de antes. Lo usan el nombre del marco nuevo (`clicked`: pinchar en las letras lo cambia; la
flecha o el dibujo abren tus trabajos) y los menús, los botones y Ctrl+K de cada módulo (`here`). Con el marco apagado `here` da False y cada
módulo sigue como siempre. En Events, Studio y Edits el nombre es el de la carpeta o la foto del disco: no se cambia desde aquí."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt
from PySide6.QtWidgets import QLineEdit

import theme as T
from settings_link import tr

ARROW = 32           # lo que ocupa la flecha, a la derecha del nombre
MIN_W, MAX_LEN = 300, 200


class NameEdit(QLineEdit):
    def __init__(self, parent, text: str, apply, *, place=None, height: int = 40, font: int = 15):
        super().__init__(text, parent)
        self.before, self.apply, self.place, self.h, self.over = text, apply, place, height, False
        self.setObjectName("mcRename")
        self.setMaxLength(MAX_LEN)
        self.setAccessibleName(tr("Nombre del trabajo"))
        self.setToolTip(tr("Intro lo guarda · Esc deja el de antes"))
        self.setStyleSheet(f"QLineEdit#mcRename {{ {T.ui_css(T.UI_TEXT)} font-size: {font}px; font-weight: 600; color: {T.TEXT_STRONG};"
                           f" background: {T.SURFACE_3}; border: 2px solid {T.TEXT_STRONG}; border-radius: 9px; padding: 0 9px;"
                           f" selection-background-color: {T.TEXT_STRONG}; selection-color: {T.CHROME}; }}")
        parent.installEventFilter(self)
        self.put()
        self.show()
        self.raise_()
        self.selectAll()
        self.activateWindow()
        self.setFocus(Qt.OtherFocusReason)

    def put(self) -> None:
        """Encima del nombre; si no está a la vista, arriba y centrado."""
        w, p = self.parentWidget(), self.place
        if p is not None and p.isVisible():
            at = p.mapTo(w, QPoint(0, 0))
            r = QRect(at.x(), at.y() + (p.height() - self.h) // 2, max(MIN_W, p.width()), self.h)
        else:
            r = QRect((w.width() - MIN_W - 80) // 2, 8, MIN_W + 80, self.h)
        r.setWidth(min(r.width(), w.width() - 16))
        r.moveLeft(max(8, min(r.x(), w.width() - r.width() - 8)))
        self.setGeometry(r)

    def finish(self, keep: bool) -> None:
        if self.over:
            return
        self.over = True
        self.parentWidget().removeEventFilter(self)
        self.hide()
        self.deleteLater()
        n = " ".join(self.text().split())
        if keep and n and n != self.before:
            self.apply(n)

    def eventFilter(self, w, e) -> bool:
        if w is self.parentWidget() and e.type() == QEvent.Resize:
            self.put()
        return False

    def event(self, e) -> bool:
        if e.type() == QEvent.ShortcutOverride:          # mientras se escribe, ninguna tecla es un atajo del módulo
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.finish(True)
        elif e.key() == Qt.Key_Escape:
            self.finish(False)
        else:
            super().keyPressEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if e.reason() not in (Qt.ActiveWindowFocusReason, Qt.PopupFocusReason):          # otra ventana delante, o su menú de pegar
            self.finish(True)


def _frame(widget):
    """El marco nuevo encendido de esa ventana (o de la principal, si es una ventana suelta); None = apagado."""
    w = widget.window()
    shell = w if hasattr(w, "frame_c") else getattr(getattr(w, "ctl", None), "shell", None)
    fc = getattr(shell, "frame_c", None)
    return fc if fc is not None and fc.on else None


def here(widget, text: str, apply) -> bool:
    """Escribir el nombre ahí mismo; `apply(nombre)` lo guarda como lo haga su módulo. False = sin marco nuevo."""
    fc = _frame(widget)
    if fc is None:
        return False
    old = getattr(fc, "renaming", None)
    if old is not None:
        try:
            old.finish(True)
        except RuntimeError:                             # Qt ya lo borró
            pass
    if fc.pop is not None:
        fc.close_pop()

    def done(n: str) -> None:
        apply(n)
        fc._soon.start()
    main = widget.window() is fc.shell
    fc.renaming = NameEdit(fc.root if main else widget.window(), text, done, place=fc.b_name if main else None, height=max(34, fc.b_name.height() - 6),
                           font=17 if fc.d["group"] > 56 else 15)
    return True


def target(shell):
    """(nombre, cambiarlo) de lo que dice el nombre de arriba; None = no se cambia desde aquí."""
    import shell_wiring as SW
    v = shell.stack.currentWidget()
    if SW.current_space(shell):
        if hasattr(v, "set_name"):                       # CINEMATICS y ENGINEERING: el nombre es de la escena abierta
            return (v.doc["name"], v.set_name) if v.doc else None
        fr = getattr(v, "frame", None)
        ed = next((x for x in fr.header.findChildren(QLineEdit) if x.objectName() == "wsTitle"), None) if hasattr(fr, "header") else None
        return (ed.text(), lambda n: field(ed, n)) if ed is not None and ed.isEnabled() and ed.text().strip() else None
    fc = shell.frame_c
    env = fc.env
    if fc.key() != env or not SW._doc_title(shell, env):
        return None
    v = getattr(shell, env, None)
    if env == "graphics":
        return v.name.text(), lambda n: (v.name.setText(n), v._rename())
    if env in ("flow", "vector"):
        return v.doc.get("name", ""), lambda n: (v.name_edit.setText(n), v._rename())
    if env == "fashion":
        return v.name.text(), lambda n: (v.name.setText(n), v._rename_project())
    if env == "forms":
        v = v.inside.asm if v.inside else v.front
        return (v.doc if hasattr(v, "doc") else v.s.doc)["name"], v.set_name
    if env == "sculpt":
        return v.model.doc["name"], v.set_name
    if env in ("render", "video", "motion", "music", "podcast", "broadcast"):
        return v.doc["name"], v.set_name
    return None


def field(ed: QLineEdit, n: str) -> None:
    ed.setText(n)
    ed.editingFinished.emit()


def clicked(fc) -> None:
    """Las letras, para cambiarlo; la flecha, el dibujo o el teclado, tus trabajos."""
    x, fc.name_x = getattr(fc, "name_x", None), None
    b = fc.b_name
    pm = b._pm(T.TEXT_STRONG)
    left = (pm.deviceIndependentSize().width() if pm is not None else 0) + 12
    if x is not None and fc.pop is None and left < x < b.width() - ARROW and rename(fc.shell):
        return
    fc.toggle("name")


def rename(shell) -> bool:
    t = target(shell)
    return t is not None and here(shell, *t)


class Taps(QObject):
    """Mira dónde se pulsa el nombre y F2, sin quedarse con nada."""

    def __init__(self, fc):
        super().__init__(fc.b_name)
        self.fc = fc
        fc.b_name.installEventFilter(self)

    def eventFilter(self, w, e) -> bool:
        if e.type() == QEvent.MouseButtonRelease:
            self.fc.name_x = e.position().x()
        elif e.type() == QEvent.KeyPress:
            self.fc.name_x = None
            if e.key() == Qt.Key_F2:
                return rename(self.fc.shell)
        return False
