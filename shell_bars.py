"""Barras de arriba del Shell (diseño común aprobado, al estilo de la suite Affinity):

- `MenuStrip`: menús de la aplicación (los rellena el Shell) y, a la derecha, el modo de entrada
  Ratón / Lápiz / Táctil (`InputMode`), que agranda lo que se toca con lápiz o con el dedo; con la «A»
  (automático, por defecto) cambia solo según lo que uses (`input_auto.AutoInput`).
- `SessionTabs`: la sesión abierta y una pestaña por cada módulo en el que se ha trabajado en ella, con su logo y el
  nombre de lo que tiene abierto; la pestaña activa enseña el recorrido (Events › Studio › Graphics…).

Solo interfaz y estado sencillo: qué hace cada cosa lo decide el Shell."""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QMenuBar, QPushButton, QSpinBox, QToolButton, QWidget)

import brand_icons as BI
import theme as T

MODES = (("mouse", "Ratón", "Ratón y teclado: controles compactos"),
         ("pen", "Lápiz", "Tableta o pantalla con lápiz: controles más grandes y herramientas a mano"),
         ("touch", "Táctil", "Con el dedo: controles grandes"))

# altura mínima de lo que se pulsa en cada modo (px); el ratón deja el tema como está
MIN_HIT = {"mouse": 0, "pen": 36, "touch": 44}

NAMES = {"events": "Events", "studio": "Studio", "edits": "Edits", "graphics": "Graphics", "vector": "Vector",
         "flow": "Flow", "fashion": "Fashion", "render": "Render", "forms": "Forms",
         "sculpt": "Sculpt", "video": "Video"}

QSS = f"""
QFrame#menuStrip {{ background: {T.BORDER}; border-bottom: 1px solid #141927; }}
QFrame#menuStrip QMenuBar {{ background: transparent; color: {T.TEXT_SOFT}; font-size: 12.5px; }}
QFrame#menuStrip QMenuBar::item {{ padding: 5px 9px; background: transparent; border-radius: 5px; }}
QFrame#menuStrip QMenuBar::item:selected {{ background: {T.SURFACE_3}; color: #FFFFFF; }}
QFrame#inputSeg {{ border: 1px solid {T.LINE}; border-radius: 7px; }}
QPushButton#segBtn {{ height: 24px; padding: 0 10px; border: 0; border-radius: 5px; background: transparent;
    color: {T.MUTED}; font-size: 11.5px; }}
QPushButton#segBtn:checked {{ background: {T.SURFACE_3}; color: #FFFFFF; }}
QPushButton#segAuto {{ width: 18px; min-width: 18px; height: 24px; padding: 0; border: 0; border-radius: 5px;
    background: transparent; color: #5A6278; font-size: 9.5px; font-weight: 700; }}
QPushButton#segAuto:checked {{ color: #FF6BB0; }}
QFrame#sessionTabs {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QToolButton#sessionName {{ border: 0; background: transparent; color: #FFFFFF; font-size: 12.5px; font-weight: 600;
    padding: 0 4px 0 0; }}
QLabel#viewLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; margin: 0 4px 0 10px; }}
QFrame#docTab {{ border-radius: 8px; background: transparent; }}
QFrame#docTab[active="true"] {{ background: {T.SURFACE_3}; border: 1px solid {T.EDGE}; }}
QFrame#docTab QLabel#docName {{ color: {T.MUTED}; font-size: 12.5px; }}
QFrame#docTab[active="true"] QLabel#docName {{ color: #FFFFFF; font-weight: 600; }}
QToolButton#docClose {{ border: 0; background: transparent; color: {T.FAINT}; font-size: 13px; padding: 0 2px; }}
QToolButton#docClose:hover {{ color: #FFFFFF; }}
"""


AUTO = "auto"


class InputMode(QFrame):
    """«A» (automático) + Ratón / Lápiz / Táctil. `changed(modo)` con lo elegido («auto» o uno fijo); `mode` = lo
    elegido; `active` = lo que se ve marcado (en automático, lo detectado: `set_active`)."""

    changed = Signal(str)

    def __init__(self, mode: str = AUTO, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("inputSeg")
        h = QHBoxLayout(self)
        h.setContentsMargins(2, 2, 2, 2)
        h.setSpacing(2)
        self.auto_btn = QPushButton("A")
        self.auto_btn.setObjectName("segAuto")
        self.auto_btn.setCheckable(True)
        self.auto_btn.setCursor(Qt.PointingHandCursor)
        self.auto_btn.setToolTip("Automático: cambia solo según uses el ratón, el lápiz o el dedo")
        self.auto_btn.clicked.connect(lambda: self.set_mode(AUTO, emit=True))
        h.addWidget(self.auto_btn)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for key, text, tip in MODES:
            b = QPushButton(text)
            b.setObjectName("segBtn")
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _, k=key: self.set_mode(k, emit=True))
            self.group.addButton(b)
            h.addWidget(b)
            self.buttons[key] = b
        self.mode = ""
        self.active = "mouse"
        self.set_mode(mode if mode in self.buttons or mode == AUTO else AUTO)
        # clic derecho en cualquiera de los botones: lo mismo y «Entrada y tableta en Ajustes ›»
        for w in (self, self.auto_btn, *self.buttons.values()):
            w.setContextMenuPolicy(Qt.CustomContextMenu)
            w.customContextMenuRequested.connect(lambda pos, w=w: self.context_menu().exec(w.mapToGlobal(pos)))
        self.auto_btn.setToolTip(self.auto_btn.toolTip() + "\nClic derecho: presión de la tableta y más, en Ajustes")

    def context_menu(self):
        """Menú del selector: los cuatro modos y el enlace a Ajustes › Entrada y tableta (`settings_link`)."""
        from PySide6.QtWidgets import QMenu
        import settings_link as SL
        m = QMenu(self)
        for key, text in ((AUTO, SL.tr("Automático")), *((k, t) for k, t, _ in MODES)):
            a = m.addAction(text, lambda k=key: self.set_mode(k, emit=True))
            a.setCheckable(True)
            a.setChecked(self.mode == key)
        m.addSeparator()
        m.addAction(SL.tr("Entrada y tableta en Ajustes ›"), lambda: SL.open_settings("input", "input_mode"))
        return m

    def set_mode(self, mode: str, emit: bool = False) -> None:
        if mode != AUTO and mode not in self.buttons:
            return
        self.auto_btn.setChecked(mode == AUTO)
        if mode != AUTO:
            self.active = mode
        self.buttons[self.active].setChecked(True)
        self._tips()
        if mode != self.mode:
            self.mode = mode
            if emit:
                self.changed.emit(mode)

    def set_active(self, mode: str) -> None:
        """Lo que se marca en automático (lo detectado); con un modo fijo no hace nada."""
        if self.mode != AUTO or mode not in self.buttons:
            return
        self.active = mode
        self.buttons[mode].setChecked(True)
        self._tips()

    def _tips(self) -> None:
        for key, text, tip in MODES:
            self.buttons[key].setToolTip(tip + ("\nAhora en automático: púlsalo para dejarlo fijo"
                                                if self.mode == AUTO and key == self.active else ""))


def input_mode_qss(mode: str) -> str:
    """Hoja de estilo que se añade a la de la aplicación en el modo de lápiz o táctil (vacía con ratón)."""
    h = MIN_HIT.get(mode, 0)
    if not h:
        return ""
    return (f"\nQPushButton, QToolButton {{ min-height: {h}px; }}"
            f"\nQComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{ min-height: {h - 4}px; }}"
            f"\nQSlider::handle:horizontal {{ width: {h // 2}px; margin: -{h // 4}px 0; }}"
            f"\nQScrollBar:vertical {{ width: {h // 2}px; }} QScrollBar:horizontal {{ height: {h // 2}px; }}")


class MenuStrip(QFrame):
    """Fila de menús (`menubar`, la rellena el Shell) + modo de entrada a la derecha."""

    def __init__(self, mode: str = AUTO, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("menuStrip")
        self.setStyleSheet(QSS)
        self.setFixedHeight(34)
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 0, 8, 0)
        h.setSpacing(6)
        self.menubar = QMenuBar()
        self.menubar.setNativeMenuBar(False)
        h.addWidget(self.menubar)
        h.addStretch(1)
        self.extra = QHBoxLayout()
        self.extra.setSpacing(4)
        h.addLayout(self.extra)
        self.input = InputMode(mode)
        h.addWidget(self.input)

    def add_right(self, w: QWidget) -> None:
        """Algo más a la derecha, antes del modo de entrada (la lupa de Ctrl+K…)."""
        self.extra.addWidget(w)


SESSION_MODULES = ("events", "studio", "edits")   # trabajan con las fotos de la sesión: van en sus chips
DOC_MODULES = ("graphics", "vector", "flow", "fashion", "render", "forms", "sculpt", "video")  # con documento propio: pestaña aparte si tienen uno


class _Chip(QToolButton):
    """Chip del recorrido dentro de la pestaña de la sesión (maqueta aprobada: logo + nombre, relleno el actual)."""

    def __init__(self, key: str, owner: "SessionTabs"):
        super().__init__()
        self.key = key
        self.setObjectName("journeyChip")
        self.setText(NAMES.get(key, key))
        self.setIcon(BI.qicon(key, 14))
        self.setIconSize(QSize(13, 13))
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"Ir a {NAMES.get(key, key)}")
        self.clicked.connect(lambda: owner.activated.emit(key))

    def set_current(self, on: bool) -> None:
        c = BI.ACCENT.get(self.key, T.MUTED)
        self.setStyleSheet(
            f"QToolButton#journeyChip {{ height: 20px; padding: 0 6px; border-radius: 5px; font-size: 11px; "
            f"border: 1px solid {c}; color: {'#05070F' if on else c}; background: {c if on else 'transparent'}; "
            f"font-weight: {'700' if on else '500'}; }}")


class ElidedLabel(QLabel):
    """Un nombre que, si no hay sitio, se corta con «…» en vez de ensanchar la ventana."""
    LEAST = 56

    def minimumSizeHint(self):
        s = super().minimumSizeHint()
        return QSize(min(self.LEAST, s.width()), s.height())

    def paintEvent(self, e):
        if self.fontMetrics().horizontalAdvance(self.text()) <= self.contentsRect().width():
            return super().paintEvent(e)
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.contentsRect(), Qt.AlignLeft | Qt.AlignVCenter,
                   self.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.contentsRect().width()))
        p.end()


class _DocTab(QFrame):
    """Pestaña de un documento abierto en un módulo (Graphics, Vector, Flow, Fashion): logo + nombre + ×."""

    def __init__(self, key: str, owner: "SessionTabs"):
        super().__init__()
        self.setObjectName("docTab")
        self.key = key
        self.owner = owner
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(32)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 0, 6, 0)
        h.setSpacing(8)
        self.icon = QLabel()
        if key in BI.MODULES:
            self.icon.setPixmap(BI.pixmap(key, 18))
        h.addWidget(self.icon)
        self.name = ElidedLabel(NAMES.get(key, key))
        self.name.setObjectName("docName")
        h.addWidget(self.name)
        self.journey = QLabel()   # (compatibilidad: el recorrido va en la pestaña de la sesión)
        self.journey.hide()
        self.close = QToolButton()
        self.close.setObjectName("docClose")
        self.close.setText("×")
        self.close.setToolTip("Quitar la pestaña (el documento no se cierra)")
        self.close.clicked.connect(lambda: owner.remove(key))
        h.addWidget(self.close)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.owner.activated.emit(self.key)
        super().mousePressEvent(e)

    def set_active(self, on: bool) -> None:
        self.setProperty("active", on)
        for w in (self, self.name):
            w.style().unpolish(w)
            w.style().polish(w)


class SessionTabs(QFrame):
    """Pestañas como en las maquetas aprobadas: la primera es la sesión, con el recorrido en chips
    (Events › Studio › Graphics…, el actual relleno); detrás, una pestaña por documento abierto en Graphics, Vector,
    Flow o Fashion; a la derecha, VISTA Una / Dividida / Cuatro. Señales: `activated(módulo)`, `session_clicked()`,
    `view_mode(modo)`."""

    activated = Signal(str)
    session_clicked = Signal()
    view_mode = Signal(str)
    changed = Signal()       # cambia el nombre, lo abierto, «Seguir en» o el aviso (lo escucha `shell_frame`)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("sessionTabs")
        self.setStyleSheet(QSS)
        self.setFixedHeight(42)
        h = QHBoxLayout(self)
        h.setSizeConstraint(QHBoxLayout.SetNoConstraint)     # el mínimo lo dice `minimumSizeHint`
        h.setContentsMargins(8, 0, 8, 0)
        h.setSpacing(4)
        self.session = QFrame()
        self.session.setObjectName("docTab")
        self.session.setFixedHeight(32)
        sh = QHBoxLayout(self.session)
        sh.setContentsMargins(10, 0, 8, 0)
        sh.setSpacing(6)
        self.pill = QToolButton()
        self.pill.setObjectName("sessionName")
        self.pill.setToolTip("Elegir otra sesión (Ctrl+O)")
        self.pill.setCursor(Qt.PointingHandCursor)
        self.pill.clicked.connect(self.session_clicked)
        sh.addWidget(self.pill)
        self._chips_box = QHBoxLayout()
        self._chips_box.setSpacing(3)
        sh.addLayout(self._chips_box)
        self.follow = QToolButton()   # «Seguir en ›»: los siguientes pasos habituales (shell_route.next_steps)
        self.follow.setObjectName("followBtn")
        self.follow.setText("Seguir en ›")
        self.follow.setToolTip("Lo que se suele hacer después con esta sesión")
        self.follow.setCursor(Qt.PointingHandCursor)
        self.follow.setPopupMode(QToolButton.InstantPopup)
        self.follow.setStyleSheet(f"QToolButton#followBtn {{ border: 0; background: transparent; color: {T.MUTED}; "
                                  "font-size: 11px; padding: 0 4px; } QToolButton#followBtn:hover { color: #FF6BB0; }"
                                  " QToolButton#followBtn::menu-indicator { image: none; }")
        self.follow.hide()
        sh.addWidget(self.follow)
        h.addWidget(self.session)
        h.addSpacing(4)
        self._tabs_box = QHBoxLayout()
        self._tabs_box.setSpacing(2)
        h.addLayout(self._tabs_box)
        self._notice_box = QHBoxLayout()     # aviso de la IA (ai_order_host): aquí no tapa ni mueve el lienzo
        self._notice_box.setContentsMargins(8, 0, 0, 0)
        h.addLayout(self._notice_box)
        h.addStretch(1)
        self.right = QHBoxLayout()
        self.right.setSpacing(6)
        h.addLayout(self.right)
        lbl = self.view_lbl = QLabel("VISTA")
        lbl.setObjectName("viewLbl")
        h.addWidget(lbl)
        seg = QFrame()
        seg.setObjectName("inputSeg")
        sg = QHBoxLayout(seg)
        sg.setContentsMargins(2, 2, 2, 2)
        sg.setSpacing(2)
        self.view_group = QButtonGroup(self)
        self.view_buttons = {}
        for key, text, tip in (("one", "Una", "Un módulo a pantalla completa"),
                               ("split", "Dividida", "Dos módulos lado a lado"),
                               ("four", "Cuatro", "Cuatro a la vez")):
            b = QPushButton(text)
            b.setObjectName("segBtn")
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setEnabled(key == "one")
            b.clicked.connect(lambda _, k=key: self.view_mode.emit(k))
            self.view_group.addButton(b)
            sg.addWidget(b)
            self.view_buttons[key] = b
        self.view_buttons["one"].setChecked(True)
        h.addWidget(seg)
        self.chips: dict[str, _Chip] = {}
        self.tabs: dict[str, _DocTab] = {}
        self.order: list[str] = []   # recorrido: módulos en el orden en que se ha trabajado en la sesión
        self.current = ""
        self.next_keys: list[str] = []
        self._fitted = ""
        self.tight = 0      # 1: el recorrido, solo con sus logos; 2: también las pestañas que no se ven, y sin ×
        self.set_session("")

    # -------------------------------------------------------- con muchos módulos abiertos la ventana no crece
    def _saved(self, level: int) -> int:
        """Lo que se ahorra en cada nivel. El módulo actual conserva siempre su nombre."""
        n = 0
        if level >= 1:
            n += sum(c.fontMetrics().horizontalAdvance(c.text()) + 10 for k, c in self.chips.items() if k != self.current)
        if level >= 2:
            n += sum(t.name.minimumSizeHint().width() + t.close.minimumSizeHint().width() + 2 * t.layout().spacing() for k, t in self.tabs.items() if k != self.current)
        return n

    def _need(self, level: int) -> int:
        return super().minimumSizeHint().width() + self._saved(self.tight) - self._saved(level)

    def minimumSizeHint(self):
        return QSize(self._need(2), super().minimumSizeHint().height())

    def _fit(self) -> None:
        level = next((i for i in (0, 1) if self._need(i) <= self.width()), 2)
        if level == self.tight and self.current == self._fitted:
            return
        self.tight, self._fitted = level, self.current
        for k, c in self.chips.items():
            c.setToolButtonStyle(Qt.ToolButtonIconOnly if level and k != self.current else Qt.ToolButtonTextBesideIcon)
        for k, t in self.tabs.items():
            t.name.setVisible(level < 2 or k == self.current)
            t.close.setVisible(level < 2 or k == self.current)
        self.updateGeometry()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def event(self, e):
        out = super().event(e)
        if e.type() == QEvent.LayoutRequest:        # ya colocado lo nuevo: ahora se sabe lo que ocupa
            self._fit()
        return out

    def set_session(self, name: str) -> None:
        self.pill.setText(name or "Abrir carpeta…")
        self.changed.emit()

    def reset(self) -> None:
        """Sesión nueva: sin recorrido ni pestañas de documento."""
        for k in list(self.tabs):
            self.remove(k, emit=False)
        for c in self.chips.values():
            for w in (c, getattr(c, "sep", None)):
                if w is not None:
                    self._chips_box.removeWidget(w)
                    w.hide()            # hasta que Qt lo borre, suelto tapaba la pestaña entera
                    w.deleteLater()
        self.chips.clear()
        self.order.clear()

    def _add_chip(self, key: str) -> None:
        if key not in self.order:
            self.order.append(key)
        if key in self.chips:
            return
        c = _Chip(key, self)
        if self.chips:   # «›» entre los pasos del recorrido, como en la maqueta
            sep = QLabel("›")
            sep.setStyleSheet(f"color: {T.FAINT}; font-size: 12px;")
            self._chips_box.addWidget(sep)
            c.sep = sep
        self._chips_box.addWidget(c)
        self.chips[key] = c
        c.set_current(key == self.current)

    def set_route(self, keys) -> None:
        """La ruta guardada de la sesión (shell_route.route): sus módulos en chips, en el orden en que se usaron."""
        for k in keys:
            if k in NAMES:
                self._add_chip(k)

    def set_next(self, items) -> None:
        """«Seguir en ›»: [(clave, nombre)…]; cada una emite `activated(clave)`. Sin nada, no se ve."""
        from PySide6.QtWidgets import QMenu
        m = QMenu(self.follow)
        for key, label in items:
            a = m.addAction(label, lambda k=key: self.activated.emit(k))
            if key in BI.MODULES:
                a.setIcon(BI.qicon(key, 16))
        old = self.follow.menu()
        self.follow.setMenu(m)
        if old is not None:
            old.deleteLater()
        self.follow.setVisible(bool(items))
        self.next_keys = [k for k, _ in items]
        self.changed.emit()

    def show_module(self, key: str, title: str = "") -> None:
        """Entrar en un módulo: entra en el recorrido; si tiene documento propio con nombre, su pestaña."""
        self.current = key
        if key in NAMES:
            self._add_chip(key)
            if key in DOC_MODULES and key not in self.tabs:
                t = _DocTab(key, self)
                self._tabs_box.addWidget(t)
                self.tabs[key] = t
            self.set_title(key, title)
        for k, c in self.chips.items():
            c.set_current(k == key)
        for k, t in self.tabs.items():
            t.set_active(k == key)
        self.changed.emit()
        on_session = key in NAMES and key not in self.tabs
        self.session.setProperty("active", on_session)
        self.session.style().unpolish(self.session)
        self.session.style().polish(self.session)

    def show_screen(self, key: str, title: str, pixmap=None) -> None:
        """Una pantalla del Shell que no es un módulo (Library): su pestaña, activa, sin tocar el recorrido."""
        t = self.tabs.get(key)
        if t is None:
            t = _DocTab(key, self)
            if pixmap is not None:
                t.icon.setPixmap(pixmap)
            self._tabs_box.addWidget(t)
            self.tabs[key] = t
        t.name.setText(title)
        t.setToolTip(title)
        self.current = key
        for k, c in self.chips.items():
            c.set_current(False)
        for k, tb in self.tabs.items():
            tb.set_active(k == key)
        self.changed.emit()
        self.session.setProperty("active", False)
        self.session.style().unpolish(self.session)
        self.session.style().polish(self.session)

    def set_notice(self, w: QWidget | None) -> None:
        """Un aviso detrás de las pestañas (uno como mucho); None lo quita."""
        while self._notice_box.count():
            old = self._notice_box.takeAt(0).widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        self.view_lbl.setVisible(w is None)      # sitio para el aviso: el rótulo cede, los botones no
        if w is not None:
            self._notice_box.addWidget(w)
            texts = w.findChildren(ElidedLabel)
            for t in texts:                      # el aviso se lee entero; antes se acortan los nombres de las pestañas
                t.LEAST = 10_000
                t.updateGeometry()
            self.layout().activate()
            if self.layout().minimumSize().width() > self.width():
                for t in texts:
                    t.LEAST = ElidedLabel.LEAST
                    t.updateGeometry()
        self.changed.emit()

    def set_title(self, key: str, title: str) -> None:
        t = self.tabs.get(key)
        if t is not None:
            t.name.setText(title or NAMES.get(key, key))
            t.setToolTip(f"{NAMES.get(key, key)} · {title}" if title else NAMES.get(key, key))
        self.changed.emit()

    def remove(self, key: str, emit: bool = True) -> None:
        t = self.tabs.pop(key, None)
        if t is None:
            return
        self._tabs_box.removeWidget(t)
        t.hide()
        t.deleteLater()
        self.changed.emit()

    def add_right(self, w: QWidget) -> None:
        self.right.addWidget(w)


FREE = 16777215        # QWIDGETSIZE_MAX: sin alto máximo
COMMENT = re.compile(r"/\*.*?\*/", re.S)
KEEP = re.compile(r"([^{}]*#[^{}]*)\{[^}]*?min-height:\s*([^;}]+)")      # con nombre propio: «QPushButton#chip»
HIT_KINDS = (QPushButton, QToolButton, QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox)      # los que agranda `input_mode_qss`


MARK, END = "\n/* modo de entrada */", "\n/* fin del modo */"      # el trozo del modo, al final de la hoja de cada zona
STACK = "inputStack"                   # propiedad de la pila de módulos: cada página es una zona


def _hit_widgets(unit: QWidget) -> list:
    return [w for w in (unit, *unit.findChildren(QWidget)) if isinstance(w, HIT_KINDS)]


def _keep_heights(unit: QWidget) -> None:
    """Antes de agrandar: apunta el alto mínimo de cada mando. Un `min-height` de la hoja lo pisa y, al quitarla, Qt lo deja en 0."""
    for w in _hit_widgets(unit):
        w.setProperty("ownHeight", [w.minimumHeight(), w.maximumHeight()] if w.minimumHeight() else None)


def _own_heights(unit: QWidget, mode: str) -> None:
    """Después de cambiar la hoja: nadie se queda por debajo del alto que tenía puesto."""
    mouse = not MIN_HIT.get(mode, 0)
    for w in _hit_widgets(unit):
        low, high, own = w.minimumHeight(), w.maximumHeight(), w.property("ownHeight")
        if own and own[1] == high:
            want = own[0]
        else:                              # nació, o cambió de alto fijo, con el modo puesto: solo queda su máximo
            want = high if mouse and not low and high < FREE else 0
        if low < want:
            w.setMinimumHeight(want)


def _units(top: QWidget) -> list:
    """Las zonas que llevan la hoja del modo: una ventana entera o, en la que tiene los módulos, cada módulo y cada trozo de alrededor.
    Rehacer el estilo de toda la aplicación la paraba 20 segundos con ocho módulos abiertos."""
    # con `children()`, PySide ata lo de dentro a un envoltorio de paso y, al soltarse este, los objetos que otros guardan dejan de valer
    kids = [w for w in top.findChildren(QWidget, options=Qt.FindDirectChildrenOnly) if not w.isWindow()]
    if top.property(STACK):
        return kids
    if not any(w.property(STACK) for w in top.findChildren(QWidget)):
        return [top]
    return [u for w in kids for u in _units(w)]


class _Later(QObject):
    """Lo que no se ve se pone al día al enseñarse."""

    def eventFilter(self, obj, e):   # noqa: N802
        if e.type() == QEvent.Show and isinstance(obj, QWidget):
            _fit(obj, QApplication.instance().property("inputMode") or "mouse")
        return False


class _Windows(QObject):
    """En Lápiz y Táctil, las ventanas y los diálogos que se abren salen ya con su tamaño (con ratón no hay filtro)."""

    def eventFilter(self, obj, e):   # noqa: N802
        if e.type() == QEvent.Show and isinstance(obj, QWidget) and obj.isWindow():
            spread(obj)
        return False


def _parts(sheet: str) -> tuple[str, str, str]:
    if not sheet.endswith(END):                    # un módulo que copia la hoja de otro en la suya no es una zona
        return sheet, "", ""
    return sheet[:-len(END)].rpartition(MARK)


def _fit(unit: QWidget, mode: str) -> None:
    """Pone, cambia o quita la hoja del modo en una zona."""
    own, _m, mine = _parts(unit.styleSheet())
    add = (input_mode_qss(mode) + QApplication.instance().property("inputKeep")) if MIN_HIT.get(mode, 0) else ""
    for w in unit.findChildren(QWidget):            # un módulo que ahora está dentro de otra zona (vista dividida) no se queda con lo de antes
        if w.styleSheet().endswith(END):
            _fit(w, mode)
    if mine == add:
        return
    if not mine:
        _keep_heights(unit)
        if own.strip() and "{" not in own:            # solo declaraciones: valen para todo lo de dentro
            own = f"* {{ {own} }}"
    unit.setStyleSheet(own + (MARK + add + END if add else ""))
    _own_heights(unit, mode)


def spread(*tops) -> None:
    """Pone el modo en lo que se ve; lo demás espera a verse."""
    app = QApplication.instance()
    if app is None:
        return
    mode = app.property("inputMode") or "mouse"
    if not hasattr(spread, "later"):
        spread.later = _Later()
    for top in tops or app.topLevelWidgets():
        if top.inherits("QMenu") or top.inherits("QTipLabel"):
            continue
        for u in _units(top):
            if u.isVisible():
                _fit(u, mode)
            elif MIN_HIT.get(mode, 0) or u.styleSheet().endswith(END):
                u.installEventFilter(spread.later)          # repetirlo no lo pone dos veces


def apply_input_mode(mode: str, base_qss: str) -> None:
    """Pone el modo en la aplicación (lápiz y táctil: más grande). La hoja base solo se rehace si cambia."""
    app = QApplication.instance()
    if app is None:
        return
    base = hash(base_qss)
    if app.property("inputMode") == mode and app.property("inputBase") == base:
        return
    if app.property("inputBase") != base:
        app.setProperty("inputBase", base)
        # los altos que la hoja base da a mandos concretos siguen mandando sobre los del modo, como cuando iban en la misma hoja
        app.setProperty("inputKeep", "".join(f"\n{' '.join(sel.split())} {{ min-height: {px}; }}" for sel, px in KEEP.findall(COMMENT.sub("", base_qss))))
        if app.styleSheet() != base_qss:
            app.setStyleSheet(base_qss)
    app.setProperty("inputMode", mode)
    if not hasattr(apply_input_mode, "windows"):
        apply_input_mode.windows = _Windows()
    app.removeEventFilter(apply_input_mode.windows)
    if MIN_HIT.get(mode, 0):
        app.installEventFilter(apply_input_mode.windows)
    spread()
