"""Selector Manual · Híbrido · IA en la barra de menús (aprobado por David: «En la barra de menús»), a la izquierda de
Espacio. Guarda en QSettings `ai/mode` (`ai_mode`). De momento solo cambia lo que se ve: quien quiera enterarse se
apunta con `on_change(shell, fn)` (el asistente de Híbrido, el Control Center).

`install(shell)` lo pone en `shell.menus`; `set_mode(shell, modo)` lo cambia desde Ajustes, Ctrl+K o la tecla."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QWidget

import ai_mode as AM
import theme as T

SHORTCUT = "Ctrl+Alt+H"   # pasa al modo siguiente (19_AI_CONVERSATION_INTERFACE)

QSS = f"""
QFrame#aiModeSeg {{ border: 1px solid {T.LINE}; border-radius: 7px; }}
QPushButton#aiModeBtn {{ height: 24px; padding: 0 10px; border: 0; border-radius: 5px; background: transparent;
    color: {T.MUTED}; font-size: 11.5px; }}
QPushButton#aiModeBtn:hover {{ color: {T.TEXT_STRONG}; }}
QPushButton#aiModeBtn:checked {{ color: #FFFFFF; font-weight: 600;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {T.ACCENT_FILL}, stop:1 {T.VIOLET}); }}
"""


class ModeSeg(QFrame):
    """Segmentado con el destello y los tres modos. `changed(modo)` al cambiar; `chosen(modo)` cada vez que se elige uno,
    aunque ya fuera el puesto; clic derecho = menú explicado."""

    changed = Signal(str)
    chosen = Signal(str)

    def __init__(self, mode: str = AM.DEFAULT, parent: QWidget | None = None):
        super().__init__(parent)
        import icons
        import settings_link as SL
        self.setObjectName("aiModeSeg")
        self.setStyleSheet(QSS)
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 2, 2, 2)
        h.setSpacing(2)
        self.spark = QLabel()
        self.spark.setPixmap(icons.pixmap("spark", 13, T.ACCENT_HOVER))
        h.addWidget(self.spark)
        self.group = QButtonGroup(self)
        self.buttons: dict[str, QPushButton] = {}
        for key, name, desc in AM.MODES:
            b = QPushButton(SL.tr(name))
            b.setObjectName("aiModeBtn")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(SL.tr(desc) + "\n" + SL.tr("Clic derecho: qué hace cada modo y Ajustes"))
            b.clicked.connect(lambda _=False, k=key: self.set_mode(k, emit=True))
            self.group.addButton(b)
            h.addWidget(b)
            self.buttons[key] = b
        self.mode = ""
        self.set_mode(mode)
        for w in (self, self.spark, *self.buttons.values()):
            w.setContextMenuPolicy(Qt.CustomContextMenu)
            w.customContextMenuRequested.connect(lambda pos, w=w: self.menu().exec(w.mapToGlobal(pos)))

    def set_mode(self, mode: str, emit: bool = False) -> None:
        m = AM.clean(mode)
        self.buttons[m].setChecked(True)
        if m != self.mode:
            self.mode = m
            if emit:
                self.changed.emit(m)
        if emit:
            self.chosen.emit(m)

    def menu(self) -> QMenu:
        """Los tres modos con lo que hace cada uno y «Lo que la IA puede hacer sola · Cambiar en Ajustes ›»."""
        import settings_link as SL
        m = QMenu(self)
        for key, name, desc in AM.MODES:
            a = m.addAction(SL.tr(name) + "  —  " + SL.tr(desc), lambda k=key: self.set_mode(k, emit=True))
            a.setCheckable(True)
            a.setChecked(key == self.mode)
            if key == AM.HYBRID:
                a.setShortcut(QKeySequence(SHORTCUT))
        m.addSeparator()
        m.addAction(SL.tr("Lo que la IA puede hacer sola · Cambiar en Ajustes ›"),
                    lambda: SL.open_settings("ai", "ai_mode"))
        return m


def current(shell) -> str:
    return AM.get(shell.s) if hasattr(shell, "s") else AM.DEFAULT


def on_change(shell, fn) -> None:
    """`fn(modo)` cada vez que cambia el modo (un fallo del oyente no para nada)."""
    shell.__dict__.setdefault("_ai_mode_listeners", []).append(fn)


def set_mode(shell, mode: str) -> str:
    """Cambia el modo: lo guarda, mueve el selector y avisa a quien escucha. Devuelve el modo puesto."""
    m = AM.put(shell.s, mode) if hasattr(shell, "s") else AM.clean(mode)
    seg = getattr(shell, "ai_mode_seg", None)
    if seg is not None:
        seg.set_mode(m)
    shell.ai_mode = m
    for fn in list(getattr(shell, "_ai_mode_listeners", [])):
        try:
            fn(m)
        except Exception:
            import traceback
            traceback.print_exc()
    return m


def go_home(shell, mode: str) -> None:
    """Elegir «IA» lleva a su pantalla de inicio, la de pedírselo todo (con un encargo abierto, a ese encargo)."""
    if AM.clean(mode) != AM.AUTONOMOUS or not hasattr(shell, "stack") or getattr(shell, "first_run", None) is not None:
        return
    try:
        import shell_welcome_host as SWH
        SWH.show(shell)
        SWH.focus_order(shell)
    except Exception:
        import traceback
        traceback.print_exc()


def choose(shell, mode: str) -> None:
    set_mode(shell, mode)
    go_home(shell, mode)


def install(shell) -> ModeSeg:
    """Pone el selector a la derecha de los menús (antes de Espacio), la tecla y las acciones de Ctrl+K."""
    mode = current(shell)
    shell.ai_mode = mode
    seg = ModeSeg(mode)
    seg.changed.connect(lambda m: set_mode(shell, m))
    seg.chosen.connect(lambda m: go_home(shell, m))
    shell.ai_mode_seg = seg
    if hasattr(shell, "menus"):
        shell.menus.add_right(seg)
        gap = QLabel()
        gap.setFixedWidth(6)
        shell.menus.add_right(gap)
    sc = QShortcut(QKeySequence(SHORTCUT), shell)
    sc.setContext(Qt.ApplicationShortcut)
    sc.activated.connect(lambda: set_mode(shell, AM.next_mode(current(shell))))
    shell._ai_mode_shortcut = sc
    try:   # la mascota del modo Híbrido, abajo a la derecha (assistant_ui)
        import assistant_ui as AU
        import library_ui as LU
        AU.install(shell, LU._cfg_dir(shell))
    except Exception:
        import traceback
        traceback.print_exc()
    try:
        from actions import bind as AB, registry as R
        R.load_builtin()
        h = {"shell.ai.mode." + k: (lambda k=k: choose(shell, k)) for k in AM.KEYS}
        h["shell.ai.assistant.demo"] = lambda: __import__("assistant_ui").demo(shell)
        AB.bind(R.SHELL, h)
    except Exception:
        import traceback
        traceback.print_exc()
    return seg
