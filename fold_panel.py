"""Paneles plegables comunes (aprobado en «Varias pantallas»: «se abren al tocar algo, Fijar los deja abiertos, Tab los
oculta», como Graphics, Flow y Fashion). Una sola pieza para Events, Studio, Edits y Vector.

`Fold(módulo, clave, panel, título, lado)` no reconstruye el panel: lo deja donde está y pone a su lado (en el mismo
layout) la tira plegada —«›» y «Título · Tab» en vertical, o en horizontal si el panel va abajo— y, en la cabecera
del panel (`header()` o `attach_header(layout)`), «Fijar» y «‹». Abierto/fijado se recuerda por módulo en QSettings
(`fold/<módulo>.<clave>/open|pin`). `touch()` = se tocó el fondo del lienzo: lo pliega si no está fijado (sin
recordarlo). `install_tab(vista, folds)`: Tab pliega todos los abiertos del módulo o vuelve a abrir los que plegó;
dentro de un campo de texto, Tab sigue pasando al campo siguiente. Un panel flotante (sin layout, como Capas de Vector)
no lleva tira: se pliega y se abre con su botón.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRectF, QSettings, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeyEvent, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QTextEdit, QWidget)

import theme as T

try:
    from settings_link import tr
except Exception:                                  # pragma: no cover
    def tr(t):
        return t

STRIP = 30            # ancho de la tira plegada (alto si el panel va abajo)
PIN_PINK = "#FF6BB0"

QSS = (f"QPushButton#foldPin {{ border: 1px solid {T.LINE}; border-radius: 10px; background: transparent;"
       f" color: {T.MUTED}; font-size: 11px; padding: 2px 9px; }}"
       f"QPushButton#foldPin:hover {{ color: {T.TEXT}; }}"
       f"QPushButton#foldPin:checked {{ background: #2A1530; border-color: #2A1530; color: {PIN_PINK};"
       f" font-weight: 600; }}"
       f"QPushButton#foldBtn {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 15px;"
       f" padding: 0 4px; }}"
       f"QPushButton#foldBtn:hover {{ color: {T.TEXT_STRONG}; }}")


def _settings() -> QSettings:
    return QSettings("PhootFlow", "PhootFlow")


def _bool(v, default: bool) -> bool:
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        return v
    return str(v).lower() in ("true", "1", "yes")


class Strip(QWidget):
    """La tira del panel plegado: «›» y «Título · Tab»; un clic lo abre."""
    clicked = Signal()

    def __init__(self, title: str, side: str = "left", parent=None):
        super().__init__(parent)
        self.title, self.side = title, side
        self.setObjectName("foldStrip")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("Abrir «{t}» (Tab)").format(t=title))
        if side == "bottom":
            self.setFixedHeight(STRIP - 4)
        else:
            self.setFixedWidth(STRIP)
        self.hover = False

    def enterEvent(self, _e):
        self.hover = True
        self.update()

    def leaveEvent(self, _e):
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def arrow(self) -> str:
        return {"left": "›", "right": "‹", "bottom": "︿"}.get(self.side, "›")

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(T.CHROME))
        pen = QPen(QColor(T.LINE), 1)
        p.setPen(pen)
        r = self.rect()
        if self.side == "left":
            p.drawLine(r.right(), 0, r.right(), r.bottom())
        elif self.side == "right":
            p.drawLine(0, 0, 0, r.bottom())
        else:
            p.drawLine(0, 0, r.right(), 0)
        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)
        col = QColor(T.TEXT_STRONG if self.hover else T.MUTED)
        text = f"{self.title} · Tab"
        if self.side == "bottom":
            p.setPen(col)
            p.drawText(QRectF(r), Qt.AlignCenter, f"{self.arrow()}   {text}")
        else:
            p.setPen(col)
            f2 = QFont(f)
            f2.setPixelSize(15)
            p.setFont(f2)
            p.drawText(QRectF(0, 8, r.width(), 20), Qt.AlignHCenter | Qt.AlignTop, self.arrow())
            p.setFont(f)
            p.save()
            p.translate(r.width() / 2 + 4, 38)
            p.rotate(90)
            p.drawText(0, 0, text)
            p.restore()
        p.end()


class Fold(QObject):
    """Un panel plegable de un módulo (ver el docstring del archivo)."""
    changed = Signal(bool)

    def __init__(self, module: str, key: str, panel: QWidget, title: str, side: str = "left",
                 default_open: bool = True, default_pin: bool = False, legacy_open: str = "", parent=None):
        super().__init__(parent or panel)
        self.module, self.key, self.panel, self.title, self.side = module, key, panel, title, side
        self.base = f"fold/{module}.{key}"
        s = _settings()
        dflt = default_open
        if legacy_open and s.value(self.base + "/open") is None:
            dflt = _bool(s.value(legacy_open), default_open)
        self._open = _bool(s.value(self.base + "/open"), dflt)
        self._pin = _bool(s.value(self.base + "/pin"), default_pin)
        self.enabled = True             # False = el panel es el contenido (Rejilla de Events): ni se pliega ni tira
        self.by_tab = False             # lo plegó Tab: Tab lo vuelve a abrir
        self.strip = None
        lay = find_layout(panel)
        idx = lay.indexOf(panel) if lay is not None else -1
        if idx >= 0:
            self.strip = Strip(title, side)
            self.strip.clicked.connect(lambda: self.set_open(True))
            lay.insertWidget(idx + (1 if side in ("right",) else 0), self.strip)
        self.pin_btn = QPushButton(tr("Fijar"), panel)     # con padre: suelto se vería como ventana
        self.pin_btn.setObjectName("foldPin")
        self.pin_btn.setCheckable(True)
        self.pin_btn.setChecked(self._pin)
        self.pin_btn.setCursor(Qt.PointingHandCursor)
        self.pin_btn.setToolTip(tr("Fijado, el panel no se pliega al tocar el lienzo"))
        self.pin_btn.setStyleSheet(QSS)
        self.pin_btn.toggled.connect(self.set_pinned)
        self.fold_btn = QPushButton({"right": "›", "bottom": "﹀"}.get(side, "‹"), panel)
        self.fold_btn.setObjectName("foldBtn")
        self.fold_btn.setCursor(Qt.PointingHandCursor)
        self.fold_btn.setToolTip(tr("Plegar el panel (Tab)"))
        self.fold_btn.setStyleSheet(QSS)
        self.fold_btn.clicked.connect(lambda: self.set_open(False))
        self._apply()

    # ---------------------------------------------------------- cabecera
    def header(self) -> QWidget:
        """«Fijar ‹» en un widget para poner en la cabecera del panel."""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        h.addWidget(self.pin_btn)
        h.addWidget(self.fold_btn)
        return w

    def title_bar(self, name: str = "foldTitle") -> QWidget:
        """Cabecera completa para un panel que no tenía: título, «Fijar» y «‹»."""
        w = QWidget()
        w.setObjectName("foldBar")
        h = QHBoxLayout(w)
        h.setContentsMargins(14, 12, 10, 4)
        h.setSpacing(4)
        t = QLabel(self.title)
        t.setObjectName(name)
        t.setStyleSheet(f"color: {T.TEXT_STRONG}; font-size: 12.5px; font-weight: 700;")
        h.addWidget(t, 1)
        self.attach_header(h)
        return w

    def attach_header(self, layout) -> None:
        layout.addWidget(self.pin_btn)
        layout.addWidget(self.fold_btn)

    # ---------------------------------------------------------- estado
    def is_open(self) -> bool:
        return self._open or not self.enabled

    def pinned(self) -> bool:
        return self._pin

    def set_pinned(self, on: bool) -> None:
        self._pin = bool(on)
        if self.pin_btn.isChecked() != self._pin:
            self.pin_btn.blockSignals(True)
            self.pin_btn.setChecked(self._pin)
            self.pin_btn.blockSignals(False)
        _settings().setValue(self.base + "/pin", self._pin)

    def set_open(self, on: bool, remember: bool = True) -> None:
        on = bool(on)
        if not on:
            self.by_tab = False
        changed = on != self._open
        self._open = on
        if remember:
            _settings().setValue(self.base + "/open", on)
        self._apply()
        if changed:
            self.changed.emit(on)

    def toggle(self) -> None:
        self.set_open(not self._open)

    def set_enabled(self, on: bool) -> None:
        self.enabled = bool(on)
        self._apply()

    def touch(self) -> None:
        """Se tocó el fondo del lienzo: se pliega si no está fijado (no se recuerda)."""
        if self.enabled and self._open and not self._pin:
            self.set_open(False, remember=False)

    def _apply(self) -> None:
        show = self.is_open()
        self.panel.setVisible(show)
        if self.strip is not None:
            self.strip.setVisible(not show and self.enabled)
        self.pin_btn.setVisible(self.enabled)
        self.fold_btn.setVisible(self.enabled)


def find_layout(w: QWidget):
    """El layout (quizá anidado) del padre de `w` que lo contiene directamente."""
    par = w.parentWidget()
    root = par.layout() if par is not None else None
    if root is None:
        return None
    todo = [root]
    while todo:
        lay = todo.pop()
        if lay.indexOf(w) >= 0:
            return lay
        for i in range(lay.count()):
            sub = lay.itemAt(i).layout()
            if sub is not None:
                todo.append(sub)
    return None


class Many:
    """Varios widgets que Tab oculta y vuelve a enseñar a la vez (paneles acoplados); no se recuerda."""

    def __init__(self, widgets):
        self.widgets = widgets          # función -> lista de widgets
        self.hidden: list = []
        self.enabled = True
        self.by_tab = False

    def is_open(self) -> bool:
        return any(w.isVisible() for w in self.widgets())

    def set_open(self, on: bool, remember: bool = True) -> None:
        if on:
            for w in self.hidden:
                w.show()
            self.hidden = []
        else:
            self.hidden = [w for w in self.widgets() if w.isVisible()]
            for w in self.hidden:
                w.hide()


def _is_text(w) -> bool:
    if w is None:
        return False
    if isinstance(w, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)):
        return not getattr(w, "isReadOnly", lambda: False)()
    return isinstance(w, QComboBox) and w.isEditable()


def tab(folds) -> None:
    """Tab: pliega todos los abiertos; si no hay ninguno abierto, abre los que plegó Tab (o todos)."""
    folds = [f for f in folds if f.enabled]
    if not folds:
        return
    opened = [f for f in folds if f.is_open()]
    if opened:
        for f in opened:
            f.set_open(False)
            f.by_tab = True
        return
    back = [f for f in folds if f.by_tab] or folds
    for f in back:
        f.set_open(True)


def install_tab(view: QWidget, folds) -> QShortcut:
    """Tab en el módulo pliega o abre sus paneles; en un campo de texto, Tab sigue al campo siguiente."""
    folds = list(folds)

    def run():
        w = QApplication.focusWidget()
        if _is_text(w):
            sc.setEnabled(False)              # si no, la pulsación reenviada vuelve a disparar este atajo, sin fin
            try:
                QApplication.sendEvent(w, QKeyEvent(QEvent.KeyPress, Qt.Key_Tab, Qt.NoModifier))
            finally:
                sc.setEnabled(True)
            return
        tab(folds)
    sc = QShortcut(QKeySequence(Qt.Key_Tab), view)
    sc.setContext(Qt.WidgetWithChildrenShortcut)
    sc.activated.connect(run)
    view.fold_tab = sc
    view.fold_panels = folds
    return sc
