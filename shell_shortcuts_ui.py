"""Los atajos en la ventana (D-441…D-443): una sola lista (`shell_shortcuts.Store`) en tres sitios.

- En la bienvenida, solo en modo Manual, «Tus atajos» en los tres estilos: los suyos primero y un «＋» al final (`home_row`).
- «Atajos ▴» en la barra de abajo, junto a «Colaboración ▴», en todos los módulos y modos: `Panel` sale hacia arriba encima del botón, sin
  mover la zona de trabajo. Un clic abre, el asa de la izquierda ordena, «⋯» cambia o quita. Esc o un clic fuera lo cierra.
- «Guardar esta pantalla como atajo…» (menú Espacios, el panel y Ctrl+K): `Editor`, la ventanita con nombre, icono, sitio, reparto y con qué
  empieza.

`shell.shortcuts` = `Ctl`, el único que abre, guarda, ordena y quita. Abrir guarda antes lo que haya (`K.leave`); si algo no se puede guardar,
pregunta. La vuelta es un viaje de `shell_open` y sale como primera línea del panel.
"""
from __future__ import annotations

import os
import traceback

from PySide6.QtCore import QObject, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QGuiApplication, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMenu, QMessageBox, QPushButton, QRadioButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

import icons as I
import settings_link as SL
import shell_shortcuts as K
import theme as T
import work_copy as WC

tr = SL.tr
PANEL_W, ROW_H = 372, 50
COLS, SHOWN = 4, 8                     # en Tarjetas: cuatro por fila y dos filas; el resto, en «Ver los N ›»
ICONS = ("star", "pen", "part3d", "person", "crown")

QSS = f"""
QFrame#scPanel QLabel, QDialog#scEditor QLabel {{ background: transparent; }}
QLabel#scTitle {{ color: {T.TEXT_STRONG}; font-size: 13.5px; font-weight: 700; }}
QLabel#scName {{ color: {T.TEXT_STRONG}; font-weight: 600; }}
QLabel#scSub {{ color: {T.MUTED}; font-size: 8.5pt; }}
QLabel#scGrip {{ color: {T.MUTED}; font-size: 13pt; }}
QFrame#scRow {{ background: transparent; border: 1px solid transparent; border-radius: 8px; }}
QFrame#scRow:hover {{ background: {T.SURFACE_2}; }}
QFrame#scRow:focus {{ border-color: {T.ACCENT}; }}
QFrame#scRow[moving="true"] {{ background: {T.SURFACE_3}; border-color: {T.ACCENT}; }}
QFrame#scRow[locked="true"] QLabel#scName {{ color: {T.MUTED}; }}
QToolButton#scMore {{ background: transparent; border: 0; border-radius: 6px; color: {T.TEXT}; font-size: 13pt; }}
QToolButton#scMore:hover, QToolButton#scMore:focus {{ background: {T.SURFACE_3}; color: {T.WHITE}; }}
QPushButton#scAdd, QPushButton#scBack {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 8px; color: {T.TEXT_STRONG};
    padding: 0 12px; min-height: 40px; text-align: left; font-weight: 600; }}
QPushButton#scAdd {{ border-style: dashed; border-color: {T.EDGE_HOVER}; }}
QPushButton#scAdd:hover, QPushButton#scBack:hover, QPushButton#scAdd:focus, QPushButton#scBack:focus {{ border-color: {T.ACCENT}; }}
QPushButton#scLink {{ background: transparent; border: 0; color: {T.ACCENT_HOVER}; padding: 2px 0; }}
QPushButton#scLink:hover {{ text-decoration: underline; }}
QScrollArea#scScroll, QScrollArea#scScroll > QWidget > QWidget {{ background: transparent; border: 0; }}
"""


RADIO = f"""
QRadioButton {{ color: {T.TEXT}; spacing: 9px; }}
QRadioButton:checked {{ color: {T.TEXT_STRONG}; }}
QRadioButton:disabled {{ color: {T.FAINT}; }}
QRadioButton::indicator {{ width: 10px; height: 10px; border-radius: 8px; border: 3px solid {T.SURFACE_3}; background: {T.SURFACE_2}; }}
QRadioButton::indicator:checked {{ border-color: {T.ACCENT}; background: {T.WHITE}; }}
QRadioButton:focus {{ text-decoration: underline; }}
"""


class Elide(QLabel):
    """Una línea que se corta con «…» y dice el texto entero al pasar por encima: un nombre largo nunca ensancha la ventana."""

    def __init__(self, text: str, name: str, right: bool = False):
        super().__init__(text)
        self.setObjectName(name)
        self.side = Qt.AlignRight if right else Qt.AlignLeft
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setMinimumWidth(30)
        self.setAccessibleName(text)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setFont(self.font())
        p.setPen(self.palette().color(self.foregroundRole()))
        t = QFontMetrics(self.font()).elidedText(self.text(), Qt.ElideRight, self.width())
        p.drawText(self.rect(), int(self.side | Qt.AlignVCenter), t)
        self.setToolTip(self.text() if t != self.text() else "")


def picture(icon: str, size: int, dim: bool = False, env: str = "") -> QPixmap:
    """El logo del sitio, o uno de los iconos sueltos."""
    if icon in ICONS or icon not in K.ENVS and icon != K.LIBRARY and not icon.startswith("ws:"):
        return I.pixmap(icon, size, T.MUTED if dim else T.ACCENT_HOVER)
    if icon == K.LIBRARY:
        return I.pixmap("library", size, T.MUTED if dim else T.ACCENT_HOVER)
    import shell_welcome_ui as WU
    return WU.icon_pixmap(icon, size, dim, env)


def _env(x: dict) -> str:
    """El entorno del trabajo que abre un atajo; si solo va a una pantalla, el de la casa del módulo."""
    import brand_icons as BI
    st = x.get("start") or {}
    return BI.env_of_work(x["icon"], str(st.get("value") or "") if st.get("kind") == "file" else "")


def _pic(icon: str, size: int, dim: bool = False, env: str = "") -> QLabel:
    lb = QLabel()
    lb.setPixmap(picture(icon, size, dim, env))
    lb.setFixedSize(size, size)
    return lb


def _texts(x: dict, note: str) -> QVBoxLayout:
    c = QVBoxLayout()
    c.setContentsMargins(0, 0, 0, 0)
    c.setSpacing(1)
    c.addWidget(Elide(x["name"], "scName"))
    c.addWidget(Elide(note or K.line(x), "scSub"))
    return c


# ------------------------------------------------------------------ el que manda
class Ctl(QObject):
    changed = Signal()

    stand_in: QWidget | None = None        # el grupo del marco nuevo, encendido: el panel sale de él y no de la barra

    def __init__(self, shell, cfg: str):
        super().__init__(shell)
        self.shell, self.cfg = shell, cfg
        self.store = K.Store(cfg)
        self.gone: tuple[dict, int] | None = None          # lo último quitado, para «Deshacer»
        self.panel: Panel | None = None
        self.changed.connect(self._home)
        if self.store.note:
            self.say(self.store.note)

    # ---- lo que hacen los botones
    def look(self, x: dict) -> tuple[bool, str]:
        """(con candado, qué pasa si se pulsa hoy). Barato: no lee documentos ni catálogos."""
        return K.look(x, self.shell._entitlements())

    def open(self, sid: str) -> K.Result | None:
        x = self.store.get(sid)
        if x is None:
            return None
        self.close_panel()
        if not self._safe():
            return None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            r = K.jump(self.shell, x)
        finally:
            QApplication.restoreOverrideCursor()
        for n in r.notes:
            self.say(n)
        self.changed.emit()
        return r

    def back(self) -> None:
        import shell_open as SO
        self.close_panel()
        if K.way_back(self.shell) and self._safe():
            SO.go_back(self.shell, True)

    def _safe(self) -> bool:
        """Lo abierto, guardado. Si no se puede, decide la persona."""
        try:
            why = K.leave(self.shell)
        except Exception as e:  # noqa: BLE001  (un fallo raro al guardar tampoco se calla)
            traceback.print_exc()
            why = K.claro(e)
        return not why or self._ask_leave(why)

    def _ask_leave(self, why: str) -> bool:
        box = QMessageBox(self.shell)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(tr("No se ha podido guardar"))
        box.setText(why)
        box.setInformativeText(tr("Si vas al atajo ahora, puedes perder lo último que has hecho aquí."))
        stay = box.addButton(tr("Quedarme aquí"), QMessageBox.RejectRole)
        go = box.addButton(tr("Ir igualmente"), QMessageBox.DestructiveRole)
        box.setDefaultButton(stay)
        box.setEscapeButton(stay)
        box.exec()
        return box.clickedButton() is go

    def say(self, text: str) -> None:
        bar = getattr(self.shell, "notice_bar", None)
        if bar is not None:
            bar.push(SL.Notice("shortcut/" + K.new_id(), text, "", "", "warn"))

    def new(self) -> None:
        """«Guardar esta pantalla como atajo…»; desde el inicio, uno nuevo eligiendo el sitio."""
        self.close_panel()
        here = K.at_work(self.shell)
        sc = K.capture(self.shell) if here else {"target": "vector", "start": {"kind": "last"}}
        self._edit(sc, shot=self.shell.grab() if here else None, file=K.open_file(self.shell, sc["target"]) if here else "")

    def change(self, sid: str) -> None:
        self.close_panel()
        x = self.store.get(sid)
        if x is not None:
            here = K.at_work(self.shell) and K.current(self.shell) == x["target"]
            self._edit(x, file=K.open_file(self.shell, x["target"]) if here else "", sid=sid)

    def _edit(self, sc: dict, shot: QPixmap | None = None, file: str = "", sid: str = "") -> None:
        d = Editor(self.shell, self.cfg, sc, shot, file, sid)
        if d.exec() == QDialog.Accepted:
            self._do(lambda: self.store.update(sid, **d.value()) if sid else self.store.add(d.value()))
        d.deleteLater()

    def _do(self, fn) -> None:
        try:
            fn()
        except (OSError, ValueError, KeyError) as e:
            QMessageBox.warning(self.shell, tr("Atajos"), tr("No se ha podido guardar: {e}").format(e=K.claro(e)))
        self.changed.emit()

    def remove(self, sid: str) -> None:
        i = next((n for n, x in enumerate(self.store.items) if x["id"] == sid), -1)
        if i >= 0:
            def go():
                self.gone = (self.store.remove(sid), i)
            self._do(go)

    def undo_remove(self) -> None:
        if self.gone:
            x, i = self.gone

            def go():
                self.store.insert(x, i)
                self.gone = None
            self._do(go)

    def move(self, sid: str, to: int) -> None:
        self._do(lambda: self.store.move(sid, to))

    def shift(self, sid: str, by: int) -> None:
        i = next((n for n, x in enumerate(self.store.items) if x["id"] == sid), -1)
        if 0 <= i + by < len(self.store.items):
            self.move(sid, i + by)

    def menu(self, sid: str, at: QPoint) -> None:
        self.build_menu(sid).exec(at)

    def build_menu(self, sid: str) -> QMenu:
        m = QMenu(self.panel if self.panel is not None and self.panel.isVisible() else self.shell)
        m.setAttribute(Qt.WA_DeleteOnClose)
        n = [x["id"] for x in self.store.items].index(sid)
        m.addAction(I.icon("open", 16), tr("Abrir"), lambda: self.open(sid))
        m.addAction(I.icon("pencil", 16), tr("Cambiar nombre, icono o cómo empieza…"), lambda: self.change(sid))
        m.addSeparator()
        m.addAction(I.icon("chev_up", 16), tr("Mover antes"), lambda: self.shift(sid, -1)).setEnabled(n > 0)
        m.addAction(I.icon("chev_down", 16), tr("Mover después"), lambda: self.shift(sid, 1)).setEnabled(n < len(self.store.items) - 1)
        m.addSeparator()
        m.addAction(I.icon("trash", 16), tr("Quitar el atajo"), lambda: self.remove(sid))
        return m

    # ---- dónde se ve
    def show_panel(self, near: QWidget | None = None) -> None:
        """Encima del botón de la barra; con `near` (el enlace del inicio), pegado a él."""
        if self.panel is None:
            self.panel = Panel(self)
        if self.stand_in is not None:                    # el marco nuevo: su forma y su letra
            import shell_buttons as B
            B.skin(self.panel, True, "scTitle", paint=False)
        self.panel.pop(near)

    def toggle(self) -> None:
        if self.panel is not None and self.panel.isVisible():
            self.close_panel()
        else:
            self.show_panel()

    def close_panel(self) -> None:
        if self.panel is not None:
            self.panel.hide()

    def button(self) -> "BarButton | None":
        host = getattr(self.shell, "history_host", None)
        return getattr(getattr(host, "bar", None), "shortcuts", None)

    def home(self) -> None:
        import shell_welcome_host as WH
        self.close_panel()
        WH.home(self.shell)

    def _mode(self) -> None:
        """Cambia el modo con la bienvenida a la vista: se rehace entera (su estilo, la IA y la fila de atajos)."""
        import shell_welcome_host as WH
        scr = getattr(self.shell, "welcome", None)
        if scr is not None and self.shell.stack.currentWidget() is scr:
            WH.refresh(self.shell)

    def _home(self) -> None:
        import shell_welcome_host as WH
        scr = getattr(self.shell, "welcome", None)
        if scr is not None and self.shell.stack.currentWidget() is scr:
            scr.shortcuts = self if WH.manual(self.shell) else None
            scr.rebuild()


def install(shell, cfg: str) -> Ctl | None:
    """Al montar el Shell. Un fallo aquí deja PhootFlow como estaba, sin atajos."""
    try:
        c = shell.shortcuts = Ctl(shell, cfg)
        b = c.button()
        if b is not None:
            b.clicked.connect(c.toggle)
        from actions import bind as AB, registry as R
        AB.bind(R.SHELL, {"shell.home": c.home, "shell.shortcuts.save": c.new, "shell.shortcuts.show": c.show_panel})
        AB.set_palette_source("shortcuts", lambda: [
            (x["icon"] if x["icon"] in ICONS else "star", tr("Atajo › {n}").format(n=x["name"]), "atajo mio " + K.line(x), lambda i=x["id"]: c.open(i))
            for x in c.store.items])
        try:
            import ai_mode_ui as AMU
            AMU.on_change(shell, lambda _m: c._mode())
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        return c
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return None


# ------------------------------------------------------------------ la barra de abajo
class BarButton(QPushButton):
    """«Atajos ▴», con el aspecto de «Colaboración ▴» (su QSS: `cbBtn`)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        import collab_ui as CU
        self.setObjectName("cbBtn")
        self.setStyleSheet(CU.QSS)
        self.setIcon(I.icon("star", 14, T.ACCENT_HOVER))
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("Tus atajos: ir a tus pantallas preparadas desde cualquier sitio"))
        self.setAccessibleName(tr("Atajos"))
        self.setFixedHeight(26)
        self.narrow = False
        self.set_narrow(False)

    def set_narrow(self, on: bool) -> None:
        self.narrow = on
        self.setText("" if on else tr("Atajos") + " " + ("▾" if self.isDown() or self.property("open") else "▴"))

    def set_open(self, on: bool) -> None:
        self.setProperty("open", on)
        self.setCheckable(True)
        self.setChecked(on)
        self.set_narrow(self.narrow)


class HomeButton(QPushButton):
    """«Inicio» en la barra de abajo (D-462): vuelve a la pantalla de inicio sin cerrar nada. Marcado = ya estás en ella."""

    def __init__(self, parent=None):
        super().__init__(parent)
        import collab_ui as CU
        self.setObjectName("cbBtn")
        self.setStyleSheet(CU.QSS)
        self.setIcon(I.icon("home", 14, T.ACCENT_HOVER))
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("Vuelve a tu pantalla de inicio; lo que tienes abierto sigue en su pestaña"))
        self.setAccessibleName(tr("Inicio"))
        self.setFixedHeight(26)
        self.setCheckable(True)
        self.set_narrow(False)

    def set_narrow(self, on: bool) -> None:
        self.setText("" if on else tr("Inicio"))


class _Grip(QLabel):
    """El asa: se arrastra con ratón, dedo o lápiz."""

    def __init__(self, row: "Row"):
        super().__init__("⠿")
        self.row = row
        self.at: QPoint | None = None
        self.setObjectName("scGrip")
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(30, ROW_H - 6)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip(tr("Arrastra para ordenar (o Alt + ↑ ↓)"))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.setCursor(Qt.ClosedHandCursor)
            self.at = e.globalPosition().toPoint()
            e.accept()

    def mouseMoveEvent(self, e):
        at = e.globalPosition().toPoint()
        if self.at is not None and abs(at.y() - self.at.y()) < QApplication.startDragDistance():
            return                                 # el temblor del dedo no ordena
        self.at = None
        self.row.panel.drag(self.row, at)

    def mouseReleaseEvent(self, e):
        self.setCursor(Qt.OpenHandCursor)
        self.row.panel.drop(self.row)


class Row(QFrame):
    def __init__(self, panel: "Panel", x: dict):
        super().__init__()
        self.panel, self.sid = panel, x["id"]
        locked, note = panel.ctl.look(x)
        self.setObjectName("scRow")
        self.setProperty("locked", locked)
        self.setFixedHeight(ROW_H)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(f"{x['name']}. {note or K.line(x)}")
        self.setToolTip(note)
        h = QHBoxLayout(self)
        h.setContentsMargins(2, 2, 6, 2)
        h.setSpacing(8)
        self.grip = _Grip(self)
        h.addWidget(self.grip)
        h.addWidget(_pic(x["icon"], 26, locked, _env(x)))
        h.addLayout(_texts(x, note), 1)
        if locked:
            h.addWidget(QLabel("🔒"))
        self.more = QToolButton()
        self.more.setObjectName("scMore")
        self.more.setText("⋯")
        self.more.setFixedSize(36, 36)
        self.more.setToolTip(tr("Cambiar, mover o quitar"))
        self.more.setAccessibleName(tr("Más de {n}").format(n=x["name"]))
        self.more.clicked.connect(lambda: panel.ctl.menu(self.sid, self.more.mapToGlobal(QPoint(0, self.more.height()))))
        h.addWidget(self.more)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.panel.ctl.open(self.sid)

    def contextMenuEvent(self, e):
        self.panel.ctl.menu(self.sid, e.globalPos())

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.panel.ctl.open(self.sid)
        elif k in (Qt.Key_Up, Qt.Key_Down):
            by = -1 if k == Qt.Key_Up else 1
            if e.modifiers() & Qt.AltModifier:
                self.panel.focus = self.sid
                self.panel.ctl.shift(self.sid, by)
            else:
                self.panel.step(self, by)
        else:
            super().keyPressEvent(e)


class HomeRow(QFrame):
    """«Inicio», fijo y el primero (D-462): ni se ordena ni se quita, y no es uno de tus atajos."""

    def __init__(self, panel: "Panel"):
        super().__init__()
        self.panel = panel
        self.setObjectName("scRow")
        self.setFixedHeight(ROW_H)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(tr("Inicio. Tu pantalla de inicio"))
        h = QHBoxLayout(self)
        h.setContentsMargins(40, 2, 6, 2)                    # su icono, en línea con los de debajo
        h.setSpacing(8)
        h.addWidget(_pic("home", 26))
        c = QVBoxLayout()
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(1)
        c.addWidget(Elide(tr("Inicio"), "scName"))
        c.addWidget(Elide(tr("Tu pantalla de inicio"), "scSub"))
        h.addLayout(c, 1)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.panel.ctl.home()

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.panel.ctl.home()
        elif k == Qt.Key_Down:
            (self.panel.rows[0] if self.panel.rows else self.panel.b_add).setFocus()
        else:
            super().keyPressEvent(e)


class Panel(QFrame):
    """La lista que sale hacia arriba. Es una ventana emergente: no ocupa sitio y se cierra al pulsar fuera."""

    def __init__(self, ctl: Ctl):
        super().__init__(ctl.shell, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.ctl = ctl
        self.setObjectName("scPanel")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(QSS)
        self.setFixedWidth(PANEL_W)
        self.setFocusPolicy(Qt.StrongFocus)
        self.near: QWidget | None = None
        self.focus = ""
        self.rows: list[Row] = []
        self._moved = False
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(8)
        self.title = QLabel(tr("Tus atajos"))
        self.title.setObjectName("scTitle")
        v.addWidget(self.title)
        self.b_back = QPushButton()
        self.b_back.setObjectName("scBack")
        self.b_back.clicked.connect(ctl.back)
        v.addWidget(self.b_back)
        self.home = HomeRow(self)
        v.addWidget(self.home)
        self.empty = QLabel(tr("Guarda una pantalla tal como te gusta tenerla y vuelve a ella con un clic, estés donde estés."))
        self.empty.setObjectName("scSub")
        self.empty.setWordWrap(True)
        v.addWidget(self.empty)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("scScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.box = QWidget()
        self.list = QVBoxLayout(self.box)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(2)
        self.scroll.setWidget(self.box)
        v.addWidget(self.scroll, 1)
        self.b_undo = QPushButton()
        self.b_undo.setObjectName("scLink")
        self.b_undo.clicked.connect(ctl.undo_remove)
        v.addWidget(self.b_undo, 0, Qt.AlignLeft)
        self.b_add = QPushButton()
        self.b_add.setObjectName("scAdd")
        self.b_add.setIcon(I.icon("plus", 14, T.ACCENT_HOVER))
        self.b_add.clicked.connect(ctl.new)
        v.addWidget(self.b_add)
        ctl.changed.connect(self._changed)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(T.SURFACE))
        p.setPen(QColor(T.EDGE_HOVER))
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if getattr(self.ctl, "stand_in", None) is not None:                # la forma del marco nuevo
            import shell_buttons as B
            p.drawPath(B.frame_path(r, 14, 18))
        else:
            p.drawRoundedRect(r, 12, 12)

    def fill(self) -> None:
        while self.list.count():
            w = self.list.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        items = self.ctl.store.items
        self.rows = [Row(self, x) for x in items]
        for r in self.rows:
            self.list.addWidget(r)
        self.list.addStretch(1)
        self.empty.setVisible(not items)
        self.scroll.setVisible(bool(items))
        back = K.way_back(self.ctl.shell)
        self.b_back.setVisible(bool(back))
        self.b_back.setText("‹  " + QFontMetrics(self.b_back.font()).elidedText(back, Qt.ElideRight, PANEL_W - 90))
        gone = self.ctl.gone
        self.b_undo.setVisible(bool(gone))
        if gone:
            name = QFontMetrics(self.font()).elidedText(gone[0]["name"], Qt.ElideRight, 170)
            self.b_undo.setText(tr("«{n}» quitado · Deshacer").format(n=name))
        self.b_add.setText("  " + (tr("Guardar esta pantalla como atajo…") if K.at_work(self.ctl.shell) else tr("Nuevo atajo…")))

    def _changed(self) -> None:
        if self.isVisible():
            self.fill()
            self.place()
            r = next((r for r in self.rows if r.sid == self.focus), None)
            if r is not None:
                r.setFocus()

    def pop(self, near: QWidget | None = None) -> None:
        self.near, self.focus = near, ""
        self.fill()
        self.place()
        self.show()
        self.raise_()
        self.setFocus(Qt.PopupFocusReason)              # ↓ entra en la lista
        b = self.ctl.button()
        if b is not None:
            b.set_open(True)

    def place(self) -> None:
        """Pegado a su botón, hacia arriba (o hacia abajo si se pidió desde el inicio), dentro de la pantalla."""
        self.ensurePolished()
        anchor = self.near or self.ctl.stand_in or self.ctl.button() or self.ctl.shell
        n = len(self.rows)
        want = n * (ROW_H + 2) if n else 0
        scr = (anchor.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        top = anchor.mapToGlobal(QPoint(0, 0))
        up = self.near is None
        room = (top.y() - scr.top() if up else scr.bottom() - top.y() - anchor.height()) - 16
        self.scroll.setFixedHeight(max(ROW_H, want) if n else 0)
        h = self.layout().totalHeightForWidth(PANEL_W) if self.layout().hasHeightForWidth() else self.sizeHint().height()
        if h > room and n:
            self.scroll.setFixedHeight(max(ROW_H, want - (h - room)))
            h = min(h, room)
        self.layout().activate()
        self.setFixedHeight(max(80, h))
        x = max(scr.left() + 6, min(top.x() + anchor.width() - PANEL_W, scr.right() - PANEL_W - 6))
        self.move(x, top.y() - self.height() - 8 if up else top.y() + anchor.height() + 6)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.ctl.gone = None                       # «Deshacer» vale mientras se ve
        b = self.ctl.button()
        if b is not None:
            b.set_open(False)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()
        elif e.key() in (Qt.Key_Down, Qt.Key_Up) and self.hasFocus():
            (self.home if e.key() == Qt.Key_Down else self.rows[-1] if self.rows else self.b_add).setFocus()
        else:
            super().keyPressEvent(e)

    def step(self, row: Row, by: int) -> None:
        i = self.rows.index(row) + by
        if 0 <= i < len(self.rows):
            self.rows[i].setFocus()
            self.scroll.ensureWidgetVisible(self.rows[i])
        elif by > 0:
            self.b_add.setFocus()
        else:
            self.home.setFocus()

    # ---- ordenar arrastrando
    def drag(self, row: Row, at: QPoint) -> None:
        y = self.box.mapFromGlobal(at).y()
        to = max(0, min(int(y // (ROW_H + 2)), len(self.rows) - 1))
        if not row.property("moving"):
            self._mark(row, True)
        if self.rows.index(row) != to:
            self._moved = True
            self.rows.remove(row)
            self.rows.insert(to, row)
            self.list.removeWidget(row)
            self.list.insertWidget(to, row)
        self.scroll.ensureWidgetVisible(row, 0, ROW_H // 2)

    def drop(self, row: Row) -> None:
        self._mark(row, False)
        if self._moved:
            self._moved = False
            self.focus = row.sid
            self.ctl.move(row.sid, self.rows.index(row))

    @staticmethod
    def _mark(row: Row, on: bool) -> None:
        row.setProperty("moving", on)
        row.style().unpolish(row)
        row.style().polish(row)


# ------------------------------------------------------------------ la fila del inicio
def _tile(ctl: Ctl, x: dict, flat: bool = False) -> QFrame:
    import shell_welcome_ui as WU
    locked, note = ctl.look(x)
    r = WU._Click("wcLine" if flat else "wcRow", locked)
    r.sid = x["id"]
    r.setToolTip(note)
    r.setAccessibleName(f"{x['name']}. {note or K.line(x)}")
    h = QHBoxLayout(r)
    h.setContentsMargins(*((8, 6, 8, 6) if flat else (12, 9, 12, 9)))
    h.setSpacing(10)
    h.addWidget(_pic(x["icon"], 22 if flat else 30, locked, _env(x)))
    if flat:
        h.addWidget(Elide(x["name"], "scName"), 3)
        sub = Elide(("🔒  " if locked else "") + (note or K.line(x)), "scSub", right=True)
        h.addWidget(sub, 4)
    else:
        h.addLayout(_texts(x, note), 1)
        if locked:
            h.addWidget(QLabel("🔒"))
    r.setStyleSheet(QSS)
    r.clicked.connect(lambda: ctl.open(x["id"]))
    r.setContextMenuPolicy(Qt.CustomContextMenu)
    r.customContextMenuRequested.connect(lambda p: ctl.menu(x["id"], r.mapToGlobal(p)))
    return r


def _link(text: str, fn) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("wcLink")
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(fn)
    return b


def home_row(scr, ctl: Ctl, style: str) -> QWidget:
    """«Tus atajos» para la bienvenida: `cards` en una fila, `list` en líneas, `search` de dos en dos, `diary` solo una fila."""
    w = QWidget()
    w.setObjectName("scHome")
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(2 if style == "list" else 10)
    items = ctl.store.items
    head = QHBoxLayout()
    head.addWidget(scr._section(tr("Tus atajos")))
    head.addStretch(1)
    manage = _link("", lambda: ctl.show_panel(manage))
    shown = 3 if style == "diary" else SHOWN
    more = len(items) - shown
    manage.setText(tr("Ver los {n} y ordenar ›").format(n=len(items)) if more > 0 else tr("Ordenar y cambiar ›"))
    manage.setVisible(bool(items))
    head.addWidget(manage)
    v.addLayout(head)
    w.tiles = [_tile(ctl, x, style == "list") for x in items[:shown]]
    w.manage = manage
    if style == "list":
        for t in w.tiles:
            v.addWidget(t)
        w.plus = _link("＋  " + tr("Nuevo atajo"), ctl.new)
        v.addWidget(w.plus, 0, Qt.AlignLeft)
        return w
    w.plus = QPushButton("＋")
    w.plus.setStyleSheet(f"QPushButton {{ background: transparent; border: 1px dashed {T.EDGE_HOVER}; border-radius: 6px; color: {T.TEXT_STRONG};"
                         f" font-size: 15pt; min-height: 52px; padding: 0 14px; }} QPushButton:hover, QPushButton:focus {{ border-color: {T.ACCENT}; }}")
    w.plus.setCursor(Qt.PointingHandCursor)
    w.plus.setToolTip(tr("Nuevo atajo"))
    w.plus.setAccessibleName(tr("Nuevo atajo"))
    w.plus.clicked.connect(ctl.new)
    if not items:
        w.plus.setText("＋  " + tr("Tu primer atajo: una pantalla preparada, a un clic"))
        w.plus.setStyleSheet(w.plus.styleSheet().replace("15pt", "10pt"))
        v.addWidget(w.plus)
        return w
    cols = {"cards": COLS, "diary": 3}.get(style, 2)
    g = QGridLayout()
    g.setSpacing(12 if style == "cards" else 10)
    for n, t in enumerate(w.tiles):
        g.addWidget(t, n // cols, n % cols)
    n = len(w.tiles)
    # el «＋» va detrás del último; con la fila llena, en una columna estrecha a su lado
    for c in range(cols):
        g.setColumnStretch(c, 1)
    if n % cols:
        g.addWidget(w.plus, n // cols, n % cols, Qt.AlignLeft)
        w.plus.setFixedWidth(62)
    else:
        w.plus.setFixedWidth(62)
        g.addWidget(w.plus, (n - 1) // cols, cols)
    v.addLayout(g)
    return w


# ------------------------------------------------------------------ la ventanita
LOOKS = {"ws:tattoo": (("2d", "Dibujo"), ("both", "Dibujo + 3D"), ("3d", "3D"))}


class Editor(QDialog):
    def __init__(self, shell, cfg: str, sc: dict, shot: QPixmap | None = None, file: str = "", sid: str = ""):
        super().__init__(shell)
        import shell_welcome_ui as WU
        self.shell, self.cfg, self.sid = shell, cfg, sid
        self.sc = K.clean(sc)
        self.shot, self.file = shot, file
        self._auto = "" if sid else self.sc["name"]              # el nombre propuesto cambia con el sitio hasta que se escribe otro
        self.setObjectName("scEditor")
        self.setWindowTitle(tr("Cambiar el atajo") if sid else tr("Guardar esta pantalla como atajo") if shot is not None else tr("Nuevo atajo"))
        self.setStyleSheet(WU.QSS + QSS + RADIO)
        self.setFixedWidth(700)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(24, 20, 24, 18)
        self.root.setSpacing(10)
        h = QLabel(self.windowTitle())
        h.setObjectName("wcH1")
        h.setStyleSheet("font-size: 15pt;")
        self.root.addWidget(h)
        self.root.addWidget(WU._label(tr("Un botón que te trae siempre aquí, desde el inicio y desde «Atajos ▴»."), "wcMuted"))
        self._sec(self.root, tr("Nombre e icono"))
        r = QHBoxLayout()
        r.setSpacing(8)
        self.e_name = QLineEdit(self.sc["name"])
        self.e_name.setMaxLength(K.MAX_NAME)
        self.e_name.setMinimumHeight(38)
        self.e_name.setAccessibleName(tr("Nombre"))
        self.e_name.textChanged.connect(self._preview)
        r.addWidget(self.e_name, 1)
        self.icons = QButtonGroup(self)
        self.icon_btn: list[QToolButton] = []
        for n in range(len(ICONS) + 1):
            b = QToolButton()
            b.setCheckable(True)
            b.setFixedSize(38, 38)
            b.setIconSize(QSize(24, 24))
            b.setStyleSheet(f"QToolButton {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 8px; }}"
                            f"QToolButton:checked {{ border: 2px solid {T.ACCENT}; }} QToolButton:focus {{ border-color: {T.ACCENT_HOVER}; }}")
            self.icons.addButton(b, n)
            self.icon_btn.append(b)
            r.addWidget(b)
        self.icons.idClicked.connect(lambda _i: self._preview())
        self.root.addLayout(r)
        self.body = QWidget()                                     # lo que depende del sitio; se rehace al cambiarlo
        self.root.addWidget(self.body)
        self._sec(self.root, tr("Así se verá"))
        self.tile_box = QHBoxLayout()
        self.root.addLayout(self.tile_box)
        foot = QHBoxLayout()
        foot.addWidget(WU._label(tr("No guarda ni cambia tu trabajo: solo el camino."), "wcFaint"))
        foot.addStretch(1)
        no = QPushButton(tr("Cancelar"))
        no.clicked.connect(self.reject)
        self.b_ok = QPushButton(tr("Guardar atajo"))
        self.b_ok.setObjectName("primary")
        self.b_ok.setMinimumHeight(36)
        self.b_ok.setDefault(True)
        self.b_ok.clicked.connect(self.accept)
        foot.addWidget(no)
        foot.addWidget(self.b_ok)
        self.root.addSpacing(6)
        self.root.addLayout(foot)
        self._pick_icon(self.sc["icon"])
        self._fill()
        self.e_name.selectAll()
        self.e_name.setFocus()

    @staticmethod
    def _sec(v, text: str) -> None:
        import shell_welcome_ui as WU
        v.addSpacing(4)
        v.addWidget(WU._label(text.upper(), "wcSection"))

    def _pick_icon(self, icon: str) -> None:
        t = self.sc["target"]
        self._icons = [t, *ICONS]
        if icon not in self._icons:
            self._icons[-1] = icon
        for b, ic in zip(self.icon_btn, self._icons):
            b.setIcon(picture(ic, 24))
            b.setChecked(ic == icon)
            b.setToolTip(K.target_name(ic) if ic == t else tr("Otro icono"))

    # ---- lo que depende del sitio
    def _fill(self) -> None:
        import shell_welcome_ui as WU
        t = self.sc["target"]
        old = self.body
        self.body = QWidget()
        v = QVBoxLayout(self.body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self._sec(v, tr("Te lleva a"))
        w = QFrame()
        w.setObjectName("wcRow")
        h = QHBoxLayout(w)
        h.setContentsMargins(12, 9, 12, 9)
        h.setSpacing(12)
        h.addWidget(_pic(t, 28))
        c = QVBoxLayout()
        c.setSpacing(1)
        c.addWidget(WU._label(K.target_name(t), "wcTitle"))
        c.addWidget(WU._label(K.section_name(self.shell, self.sc), "wcSub"))
        h.addLayout(c, 1)
        self.b_target = _link(tr("Cambiar"), self._targets)
        h.addWidget(self.b_target)
        v.addWidget(w)
        self._looks(v)
        self._starts(v)
        self.root.replaceWidget(old, self.body)
        old.hide()
        old.deleteLater()
        self._preview()
        self.adjustSize()

    def _targets(self) -> None:
        self.target_menu().exec(self.b_target.mapToGlobal(QPoint(0, self.b_target.height())))

    def target_menu(self) -> QMenu:
        m = QMenu(self)
        m.setToolTipsVisible(True)
        ent = self.shell._entitlements()
        from workspaces import registry as R
        spaces = sorted(("ws:" + w.id if not w.id.startswith("ws:") else w.id for w in R.all_workspaces()), key=K.target_name)
        for group, ts in ((tr("Módulos"), [*K.ENVS, K.LIBRARY]), (tr("Espacios"), spaces)):
            m.addSection(group)
            for t in ts:
                ok, why = K._access(t, ent)
                a = m.addAction(picture(t, 18, not ok), K.target_name(t), lambda t=t: self.go_to(t))
                a.setEnabled(ok)
                a.setToolTip(why)
        return m

    def go_to(self, t: str) -> None:
        """Otro sitio: lo de la pantalla de antes (sección, reparto, archivo) ya no vale."""
        if t == self.sc["target"]:
            return
        if self.e_name.text().strip() in ("", self._auto):
            self._auto = K.target_name(t)
            self.e_name.setText(self._auto)
        self.shot, self.file = None, ""
        self.sc = K.clean({**self.sc, "name": self.sc["name"], "target": t, "section": "", "inner": "", "views": None, "windows": [],
                           "start": {"kind": "stay" if t == K.LIBRARY else "last"}})
        self._pick_icon(t if self.icons.checkedId() <= 0 else self._icons[self.icons.checkedId()])
        self._fill()

    def _looks(self, v) -> None:
        import shell_welcome_ui as WU
        t = self.sc["target"]
        opts = LOOKS.get(t)
        self._sec(v, tr("Cómo está la pantalla"))
        r = QHBoxLayout()
        r.setSpacing(12)
        if self.shot is not None and not self.shot.isNull():
            im = QLabel()
            im.setFixedSize(176, 110)
            pm = self.shot.scaled(352, 220, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation).copy(0, 0, 352, 220)
            pm = WU._rounded(pm, 12)
            pm.setDevicePixelRatio(2.0)
            im.setPixmap(pm)
            r.addWidget(im)
        c = QVBoxLayout()
        c.setSpacing(8)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.look_btn: dict[str, QPushButton] = {}
        grp = QButtonGroup(self.body)
        views = self.sc["views"]
        mode = views["mode"] if views else "one"
        if opts:
            now, rows = self.sc["inner"], [(k, n, True) for k, n in opts]
            note = tr("El dibujo a la izquierda y la piel a la derecha.") if now == "both" else ""
        else:
            now = mode
            rows = [("one", tr("Una"), True), ("split", tr("Dividida"), mode == "split"), ("quad", tr("Cuatro"), mode == "quad")]
            if t.startswith("ws:"):
                note = tr("{m} es un espacio: usa toda la ventana y no se reparte con otros módulos.").format(m=K.target_name(t))
            elif views:
                note = " + ".join(K.target_name(p["env"]) for p in views["panes"])
            else:
                note = tr("Para guardarla repartida, ponla antes así y guárdala desde allí.")
        self._views = views
        for k, n, on in rows:
            b = QPushButton(n)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setChecked(k == now)
            b.setEnabled(on)
            b.clicked.connect(lambda _=False, k=k: self._look(k))
            grp.addButton(b)
            chips.addWidget(b)
            self.look_btn[k] = b
        self.c_wins = None
        if self.sc["windows"]:
            self.c_wins = QPushButton(tr("Con sus ventanas sueltas ({n})").format(n=len(self.sc["windows"])))
            self.c_wins.setObjectName("chip")
            self.c_wins.setCheckable(True)
            self.c_wins.setChecked(True)
            self.c_wins.toggled.connect(self._preview)
            chips.addWidget(self.c_wins)
        chips.addStretch(1)
        c.addLayout(chips)
        c.addWidget(WU._label(note, "wcMuted", True))
        c.addStretch(1)
        r.addLayout(c, 1)
        v.addLayout(r)

    def _look(self, k: str) -> None:
        if self.sc["target"] in LOOKS:
            self.sc["inner"] = k
            self.sc["section"] = "body_mapping"                 # las dos mitades están en «Probar en 3D»
        else:
            self.sc["views"] = None if k == "one" else self._views
        self._preview()

    def _starts(self, v) -> None:
        t, s = self.sc["target"], self.sc["start"]
        self.start_btn: dict[str, QRadioButton] = {}
        self.what = None
        if t == K.LIBRARY:
            return
        self._sec(v, tr("Con qué empieza"))
        grp = QButtonGroup(self.body)
        ch = K.choices(t, self.cfg)
        self.path = s["value"] if s["kind"] in ("file", "copy") else self.file
        kind = s["kind"]
        if not self.sid and kind == "last" and ch:
            kind = "new"

        def row(k: str, text: str, right=()) -> None:
            h = QHBoxLayout()
            b = QRadioButton(text)
            b.setMinimumHeight(30)
            b.setChecked(kind == k)
            b.toggled.connect(self._preview)
            grp.addButton(b)
            h.addWidget(b)
            h.addStretch(1)
            for x in right:
                h.addWidget(x)
            v.addLayout(h)
            self.start_btn[k] = b
        if ch:
            self.what = QComboBox()
            self.what.setMinimumWidth(290)
            self.what.setMaxVisibleItems(14)
            self.what.setAccessibleName(tr("Qué se empieza"))
            for i, n, g in ch:
                self.what.addItem(f"{g} · {n}" if g and g != n else n, i)
            if s["kind"] == "new":
                self.what.setCurrentIndex(max(0, self.what.findData(s["value"])))
            self.what.activated.connect(lambda _i: self.start_btn["new"].setChecked(True))
            self.what.currentIndexChanged.connect(self._preview)
            row("new", tr("Algo nuevo"), [self.what])
        row("last", tr("Lo último que tuviera abierto"))
        if kind == "stay":
            row("stay", tr("Solo ir, sin abrir nada"))
        self.l_file = Elide("", "scSub", right=True)
        self.l_file.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.l_file.setFixedWidth(230)
        self.b_file = _link(tr("Elegir…"), self._choose)
        row("file", tr("Siempre este trabajo"), [self.l_file, self.b_file])
        row("copy", tr("Una copia de este trabajo"), [])
        self.l_copy = QLabel(tr("El original no se toca"))
        self.l_copy.setObjectName("scSub")
        v.itemAt(v.count() - 1).layout().addWidget(self.l_copy)
        self._file()

    def _file(self) -> None:
        there = bool(self.path)
        self.l_file.setText(K.work_name(self.path) if there else tr("Ábrelo antes, o elígelo"))
        self.l_file.setToolTip(self.path)
        self.start_btn["file"].setEnabled(there)
        ok = there and (WC.can_copy(self.path) or not os.path.exists(self.path) and self.start_btn["copy"].isChecked())
        self.start_btn["copy"].setEnabled(ok)
        self.l_copy.setText(tr("El original no se toca") if ok or not there else tr("De este tipo de trabajo no se hacen copias"))

    def _choose(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, tr("Elegir el trabajo"), os.path.dirname(self.path), K.file_filter(self.sc["target"]))
        if p:
            self.path = os.path.normpath(p)
            self._file()
            if not self.start_btn["copy"].isChecked() or not self.start_btn["copy"].isEnabled():
                self.start_btn["file"].setChecked(True)
            self._preview()

    # ---- lo elegido
    def value(self) -> dict:
        kind = next((k for k, b in self.start_btn.items() if b.isChecked()), "stay")
        val = self.what.currentData() if kind == "new" else self.path if kind in ("file", "copy") else ""
        i = max(0, self.icons.checkedId())
        out = K.clean({**self.sc, "name": self.e_name.text(), "icon": self._icons[i], "start": {"kind": kind, "value": val or ""},
                       "windows": self.sc["windows"] if self.c_wins is None or self.c_wins.isChecked() else []})
        out["sub"] = K.say(out)
        return out

    def _preview(self, *_a) -> None:
        if not hasattr(self, "start_btn") or not hasattr(self, "tile_box"):
            return
        import shell_welcome_ui as WU
        while self.tile_box.count():
            w = self.tile_box.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        x = self.value()
        r = QFrame()
        r.setObjectName("wcRow")
        r.setFixedWidth(330)
        h = QHBoxLayout(r)
        h.setContentsMargins(12, 9, 12, 9)
        h.setSpacing(11)
        h.addWidget(_pic(x["icon"], 30, env=_env(x)))
        h.addLayout(_texts(x, ""), 1)
        self.tile_box.addWidget(r)
        self.tile_box.addWidget(WU._label("", "wcFaint"), 1)
        self.b_ok.setEnabled(bool(self.e_name.text().strip()))
