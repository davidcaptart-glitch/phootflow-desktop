"""Ayuda del carril (aprobada con «¿Qué hace cada módulo?»): al dejar el ratón medio segundo sobre un módulo del carril,
o al llegar a él con el teclado, sale a su derecha una tarjeta pequeña con su logo, su nombre, «Se parece a…», su frase
y «Qué hace ›» (su ficha en la pantalla). Reglas: nunca tapa el carril (sale a la derecha de su borde), nunca sale
mientras hay un botón del ratón o el lápiz pulsado (se está dibujando o arrastrando), Esc la cierra y F1 con el módulo
enfocado abre su ficha. Lo «próximamente» sigue con su tarjeta al hacer clic (`shell_rail.ComingCard`).

Textos de `module_cards` por `modules_help`, colores de `theme.py`. `install(rail, on_more, ent_fn)`."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import brand_icons as BI
import modules_help as H
import settings_link as SL
import theme as T

DELAY_MS = 500        # medio segundo encima antes de salir
HIDE_MS = 250         # margen para pasar del botón a la tarjeta
GAP = 8               # separación con el borde derecho del carril

QSS = f"""
QFrame#railHelp {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 12px; }}
QLabel#rhName {{ color: {T.TEXT_STRONG}; font-size: 13px; font-weight: 800; letter-spacing: 0.4px; }}
QLabel#rhLike {{ color: {T.MUTED}; font-size: 11px; }}
QLabel#rhText {{ color: {T.TEXT_SOFT}; font-size: 12px; }}
QLabel#rhTag {{ color: {T.MUTED}; font-size: 9.5px; font-weight: 700; letter-spacing: 0.5px; }}
QLabel#rhLock {{ color: {T.WARN}; font-size: 11px; }}
QPushButton#rhMore {{ border: 0; background: transparent; padding: 0; color: {T.ACCENT}; font-size: 12px;
    text-align: left; }}
QPushButton#rhMore:hover {{ color: {T.ACCENT_HOVER}; }}
QLabel#rhKey {{ color: {T.FAINT}; font-size: 10.5px; }}
"""


def pressed() -> bool:
    """Hay un botón del ratón o la punta del lápiz abajo: se está dibujando o arrastrando."""
    return QApplication.mouseButtons() != Qt.NoButton


class RailHelp(QFrame):
    """La tarjeta. Ventana sin marco que no se lleva el foco (el teclado sigue en el carril)."""

    def __init__(self, on_more, parent: QWidget | None = None):
        super().__init__(parent, Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus)
        self.setObjectName("railHelp")
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setStyleSheet(QSS)
        self.setFixedWidth(280)
        self.on_more = on_more
        self.module = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.logo = QLabel()
        self.logo.setFixedSize(30, 30)
        head.addWidget(self.logo)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.name = QLabel()
        self.name.setObjectName("rhName")
        self.like = QLabel()
        self.like.setObjectName("rhLike")
        col.addWidget(self.name)
        col.addWidget(self.like)
        head.addLayout(col, 1)
        v.addLayout(head)
        self.text = QLabel()
        self.text.setObjectName("rhText")
        self.text.setWordWrap(True)
        v.addWidget(self.text)
        self.lock = QLabel()
        self.lock.setObjectName("rhLock")
        self.lock.setWordWrap(True)
        v.addWidget(self.lock)
        row = QHBoxLayout()
        self.more = QPushButton(SL.tr("Qué hace ›"))
        self.more.setObjectName("rhMore")
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.setFocusPolicy(Qt.NoFocus)
        self.more.clicked.connect(self._more)
        row.addWidget(self.more)
        row.addStretch(1)
        key = QLabel("F1")
        key.setObjectName("rhKey")
        key.setToolTip(SL.tr("F1 con el módulo elegido en el carril: qué hace"))
        row.addWidget(key)
        v.addLayout(row)

    def fill(self, module: str, ent=None) -> bool:
        e = H.entry(module, ent)
        if e is None:
            return False
        self.module = module
        self.logo.setPixmap(BI.pixmap(module, 30, muted=e.state == "soon"))
        self.name.setText(e.name.upper())
        like = SL.tr("Próximamente") if e.state == "soon" else (SL.tr("Se parece a") + " " + e.like if e.like else "")
        self.like.setText(like)
        self.like.setVisible(bool(like))
        self.text.setText(e.tagline)
        self.lock.setText("🔒  " + e.message if e.state == "lock" and e.message else "")
        self.lock.setVisible(e.state == "lock" and bool(e.message))
        self.adjustSize()
        return True

    def show_by(self, button: QWidget, rail: QWidget) -> None:
        """A la derecha del borde del carril (nunca encima de él), a la altura del botón, sin salirse de la pantalla."""
        self.adjustSize()
        x = rail.mapToGlobal(QPoint(rail.width(), 0)).x() + GAP
        y = button.mapToGlobal(QPoint(0, 0)).y() + (button.height() - self.height()) // 2
        scr = button.screen().availableGeometry() if button.screen() else None
        if scr is not None:
            y = max(scr.top() + 4, min(y, scr.bottom() - self.height() - 4))
        self.move(x, y)
        self.show()
        self.raise_()

    def _more(self) -> None:
        m = self.module
        self.hide()
        if m:
            self.on_more(m)


class Controller(QObject):
    """Mira los botones de módulo del carril (ratón y teclado) y enseña la tarjeta cuando toca."""

    def __init__(self, rail, on_more, ent_fn=None):
        super().__init__(rail)
        self.rail = rail
        self.ent_fn = ent_fn or (lambda: None)
        self.card = RailHelp(on_more)
        self.target: QWidget | None = None
        self._show_t = QTimer(self)
        self._show_t.setSingleShot(True)
        self._show_t.setInterval(DELAY_MS)
        self._show_t.timeout.connect(self._show_now)
        self._hide_t = QTimer(self)
        self._hide_t.setSingleShot(True)
        self._hide_t.setInterval(HIDE_MS)
        self._hide_t.timeout.connect(self._hide_if_away)
        self.card.installEventFilter(self)
        self.watched: dict[QWidget, str] = {}
        self.attach_all()

    def attach_all(self) -> None:
        for d in (getattr(self.rail, "buttons", {}), getattr(self.rail, "coming_buttons", {})):
            for key, b in d.items():
                self.attach(key, b)

    def attach(self, key: str, b: QWidget) -> None:
        if b in self.watched:
            return
        self.watched[b] = key
        if b.toolTip():   # la tarjeta sustituye al tooltip; lo que decía queda para los lectores de pantalla
            b.setAccessibleDescription(b.toolTip())
            b.setToolTip("")
        b.installEventFilter(self)

    # -------------------------------------------------------------- mostrar / esconder
    def _show_now(self) -> None:
        b = self.target
        if b is None or pressed() or not b.isVisible():
            return
        if self.card.fill(self.watched[b], self.ent_fn()):
            self.card.show_by(b, self.rail)

    def hide(self) -> None:
        self._show_t.stop()
        self._hide_t.stop()
        self.card.hide()

    def _hide_if_away(self) -> None:
        if self.card.underMouse() or (self.target is not None and self.target.underMouse()):
            return
        if self.target is not None and self.target.hasFocus() and self._by_keyboard:
            return
        self.hide()

    _by_keyboard = False

    def eventFilter(self, obj, e):
        t = e.type()
        if obj is self.card:
            if t == QEvent.Enter:
                self._hide_t.stop()
            elif t == QEvent.Leave:
                self._hide_t.start()
            return False
        if obj not in self.watched:
            return False
        if t == QEvent.Enter:
            self._by_keyboard = False
            self.target = obj
            self._hide_t.stop()
            if pressed():   # se pasa por encima arrastrando o dibujando: nada
                return False
            if self.card.isVisible():
                self._show_now()   # de un módulo al de al lado, sin volver a esperar
            else:
                self._show_t.start()
        elif t == QEvent.Leave:
            self._show_t.stop()
            if self.card.isVisible():
                self._hide_t.start()
        elif t in (QEvent.MouseButtonPress, QEvent.TabletPress, QEvent.Wheel):
            self.hide()
        elif t == QEvent.FocusIn and getattr(e, "reason", lambda: None)() in (
                Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason, Qt.OtherFocusReason):
            self._by_keyboard = True
            self.target = obj
            self._show_now()
        elif t == QEvent.FocusOut:
            if self._by_keyboard:
                self.hide()
                self._by_keyboard = False
        elif t == QEvent.KeyPress:
            if e.key() == Qt.Key_Escape and self.card.isVisible():
                self.hide()
                return True
            if e.key() == Qt.Key_F1:
                self.hide()
                self.card.on_more(self.watched[obj])
                return True
        return False


def install(rail, on_more, ent_fn=None) -> Controller:
    """Engancha la ayuda a los botones de módulo que ya tiene el carril (y a los que se añadan, con `attach_all`)."""
    ctl = getattr(rail, "help", None)
    if ctl is None:
        ctl = Controller(rail, on_more, ent_fn)
        rail.help = ctl
    else:
        ctl.attach_all()
    return ctl
