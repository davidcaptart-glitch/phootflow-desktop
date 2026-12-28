"""Ventanas sueltas del Shell (maqueta aprobada «Varias pantallas · A · Ventanas sueltas»).

Decisión de David: tantas ventanas como hagan falta, dentro del programa (Una / Dividida / Cuatro de
`shell_panes`) o repartidas por los monitores, todo modular. El modelo es `shell_windows` (sin Qt); esto es Qt:

- `install(shell)` deja `shell.detach` (`Detach`). Cualquier módulo o LIBRARY pasa a su propia ventana
  (`detach(env)`): desde el ▾ de la cabecera de un panel, «Pantallas ▾» junto a VISTA, Ventana › «Abrir … en otra
  pantalla» o Ctrl+Mayús+→ (con el módulo ya suelto, Ctrl+Mayús+→ lo lleva a la pantalla siguiente).
- La ventana (`FloatWindow`) lleva **la vista real** del módulo (son únicas: está en un solo sitio), con su barra
  propia (logo, módulo, lo abierto, «Devolver a la principal», minimizar / maximizar / cerrar) y los atajos del Shell
  (Ctrl+K, Ctrl+O… y los de los menús) copiados (`_proxy_shortcuts`) salvo los que el módulo ya trae.
- Activar la ventana = ese módulo pasa a ser el actual (`Shell.switch`, la puerta de siempre). Pedir un módulo
  suelto (carril, Ctrl+K, Library…) trae su ventana al frente (`Panes.set_current` → `raise_env`).
- Cerrar la ventana o «Devolver a la principal» = la vista vuelve: a un panel vacío de la vista, si no al activo, y
  en Una a la pantalla (`dock`). Nada se pierde.
- La colocación se guarda en QSettings `views/windows` por combinación de monitores (`SW.remember`); al arrancar se
  abren las de la combinación conectada. Al desconectar un monitor sus ventanas pasan a la principal y lo dice un
  aviso; al volver a conectarlo, vuelven a su sitio.
"""
from __future__ import annotations

import json
import os

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSizeGrip,
                               QToolButton, QVBoxLayout, QWidget)

import settings_link as SL
import shell_views as SV
import shell_windows as SWN
import theme as T

tr = SL.tr
KEY = "views/windows"
KEY_NEW = "views/new_window"          # «other» (otra pantalla) | «same» (encima de esta)
KEY_RESTORE = "views/restore_windows"  # volver a abrir las sueltas al arrancar
SHORT_DETACH = "Ctrl+Shift+Right"

QSS = f"""
QWidget#floatWin {{ background: {T.BG}; }}
QFrame#floatBar {{ background: {T.CHROME}; border-bottom: 1px solid {T.LINE}; }}
QLabel#floatName {{ color: {T.TEXT_STRONG}; font-size: 12.5px; font-weight: 600; }}
QLabel#floatDoc {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#floatHint {{ color: {T.FAINT}; font-size: 11px; }}
QPushButton#floatDock {{ min-height: 26px; padding: 0 12px; border-radius: 7px; border: 1px solid {T.LINE};
  background: {T.SURFACE}; color: {T.TEXT_STRONG}; font-size: 12px; }}
QPushButton#floatDock:hover {{ border-color: {T.ACCENT}; }}
QToolButton#floatWinBtn {{ border: 0; background: transparent; color: {T.MUTED}; padding: 0 10px; font-size: 13px; }}
QToolButton#floatWinBtn:hover {{ color: {T.TEXT_STRONG}; }}
QToolButton#screensBtn {{ min-height: 26px; padding: 0 8px; border-radius: 7px; border: 1px solid {T.LINE};
  background: transparent; color: {T.MUTED}; font-size: 12px; }}
QToolButton#screensBtn[on="true"] {{ border-color: {T.ACCENT}; color: {T.TEXT_STRONG}; }}
QToolButton#screensBtn::menu-indicator {{ image: none; }}
"""


def _names():
    import shell_panes as SP
    return SP.NAMES


def qscreen_id(s) -> str:
    """Id de un QScreen: «modelo~nombre de Windows@ancho x alto» (dos monitores iguales no se confunden)."""
    model, name = (s.model() or "").strip(), (s.name() or "").strip()
    g = s.geometry()
    return SWN.screen_id(f"{model}~{name}" if model else name, g.width(), g.height())


def display_name(sid: str) -> str:
    """Lo que se enseña de un monitor: su modelo; vacío si Windows solo da «\\\\.\\DISPLAY1»."""
    n = sid.rsplit("@", 1)[0].split("~", 1)[0].strip()
    return "" if n.startswith("\\\\") else n


def screens() -> tuple[list[SWN.Screen], str]:
    """Las pantallas conectadas (escritorio virtual) y la principal."""
    out = []
    for s in QGuiApplication.screens():
        g = s.geometry()
        out.append(SWN.Screen(qscreen_id(s), g.x(), g.y(), g.width(), g.height()))
    p = QGuiApplication.primaryScreen()
    return out, (qscreen_id(p) if p else "")


def _bool(v, default: bool) -> bool:
    if v is None or v == "":
        return default
    return str(v).lower() in ("true", "1", "yes")


def new_window_pref(s) -> str:
    v = str(s.value(KEY_NEW, "other") or "other") if s is not None else "other"
    return v if v in ("other", "same") else "other"


def restore_pref(s) -> bool:
    return _bool(s.value(KEY_RESTORE, True) if s is not None else True, True)


def open_names(d) -> list[str]:
    """«Library → Pantalla 2», … de las ventanas sueltas abiertas (para Ajustes)."""
    if d is None:
        return []
    scr, _p = screens()
    out = []
    for env, win in d.wins.items():
        rec = SWN.get(d.state, win.wid)
        out.append(f"{_names().get(env, env)} → {screen_label(rec['screen'], scr).split(' · ')[0]}" if rec
                   else _names().get(env, env))
    return out


def _layouts(s, d) -> dict:
    if d is not None:
        return dict(d.layouts)
    try:
        v = json.loads(s.value(KEY, "") or "{}")
    except (TypeError, ValueError):
        v = {}
    return v if isinstance(v, dict) else {}


def combo_text(key: str) -> str:
    """«Portátil + DELL U2720Q» de una clave de combinación."""
    names = [display_name(p) or tr("pantalla") for p in key.split("|") if p and p != "-"]
    return " + ".join(names) or tr("una pantalla")


def remembered(s, d) -> list[str]:
    """Las combinaciones de monitores con algo guardado (la actual primero)."""
    lay = _layouts(s, d)
    cur = d._combo if d is not None else SWN.combo_key(screens()[0])
    keys = [k for k, v in lay.items() if isinstance(v, dict) and v.get("windows")]
    keys.sort(key=lambda k: (k != cur, k))
    return [combo_text(k) + (" " + tr("(ahora)") if k == cur else "") for k in keys]


def forget_others(s, d) -> None:
    """Olvida lo guardado de las combinaciones que no son la conectada."""
    cur = d._combo if d is not None else SWN.combo_key(screens()[0])
    lay = {k: v for k, v in _layouts(s, d).items() if k == cur}
    if d is not None:
        d.layouts = lay
    if s is not None:
        s.setValue(KEY, json.dumps(lay))


def screen_label(sid: str, scr: list) -> str:
    """«Pantalla 2 · DELL U2720Q» (numeradas de izquierda a derecha)."""
    order = sorted(scr, key=lambda s: (s.x, s.y))
    n = next((i + 1 for i, s in enumerate(order) if s.id == sid), 0)
    name = display_name(sid)
    return tr("Pantalla {n}").format(n=n) + (f" · {name}" if name else "")


# ======================================================================= la ventana
class _Bar(QFrame):
    def __init__(self, win: "FloatWindow"):
        super().__init__()
        self.win = win
        self.setObjectName("floatBar")
        self.setFixedHeight(38)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 0, 4, 0)
        h.setSpacing(8)
        logo = QLabel()
        mark = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "mark.png")
        if os.path.exists(mark):
            from PySide6.QtGui import QPixmap
            logo.setPixmap(QPixmap(mark).scaled(18, 18, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        h.addWidget(logo)
        self.icon = QLabel()
        h.addWidget(self.icon)
        self.name = QLabel()
        self.name.setObjectName("floatName")
        h.addWidget(self.name)
        self.doc = QLabel()
        self.doc.setObjectName("floatDoc")
        h.addWidget(self.doc, 1)
        self.dock = QPushButton(tr("Devolver a la principal"))
        self.dock.setObjectName("floatDock")
        self.dock.setCursor(Qt.PointingHandCursor)
        self.dock.setToolTip(tr("La vista vuelve a la ventana de PhootFlow"))
        self.dock.clicked.connect(win.close)
        h.addWidget(self.dock)
        hint = QLabel(tr("Ctrl+K · los atajos de siempre"))
        hint.setObjectName("floatHint")
        h.addWidget(hint)
        for text, tip, fn in (("–", tr("Minimizar"), win.showMinimized), ("▢", tr("Maximizar"), self._toggle),
                              ("×", tr("Cerrar (vuelve a la principal)"), win.close)):
            b = QToolButton()
            b.setObjectName("floatWinBtn")
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            h.addWidget(b)

    def _toggle(self):
        self.win.showNormal() if self.win.isMaximized() else self.win.showMaximized()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.win.windowHandle() is not None:
            self.win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._toggle()


class FloatWindow(QWidget):
    """Una ventana suelta con la vista de un módulo."""

    def __init__(self, ctl: "Detach", env: str, wid: str):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        self.ctl, self.env, self.wid = ctl, env, wid
        self.view: QWidget | None = None
        self.closing = False
        self.mc, self.edge = None, ""        # lo que le pone el marco nuevo (shell_frame_views)
        self.setObjectName("floatWin")
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setStyleSheet(QSS)
        self.setWindowTitle(f"PhootFlow · {_names().get(env, env)}")
        icon = ctl.shell.windowIcon() if hasattr(ctl.shell, "windowIcon") else None
        if icon is not None:
            self.setWindowIcon(icon)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.bar = _Bar(self)
        v.addWidget(self.bar)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        v.addLayout(self.body, 1)
        self.grip = QSizeGrip(self)          # en la esquina, encima de la vista (sin franja propia)
        self.grip.resize(14, 14)
        self._shortcuts: list[QShortcut] = []
        self._geo = QTimer(self, singleShot=True, interval=400, timeout=lambda: ctl.store_geometry(self))
        self.refresh()

    def set_view(self, w: QWidget) -> None:
        self.view = w
        self.body.addWidget(w, 1)
        w.show()
        self._proxy_shortcuts()

    def take_view(self) -> QWidget | None:
        w, self.view = self.view, None
        if w is not None:
            self.body.removeWidget(w)
        for sc in self._shortcuts:
            sc.setEnabled(False)
            sc.deleteLater()
        self._shortcuts = []
        return w

    def refresh(self) -> None:
        import shell_panes as SP
        self.bar.icon.setPixmap(SP._pixmap(self.env, 16))
        self.bar.name.setText(_names().get(self.env, self.env))
        d = SP.doc_text(self.ctl.shell, self.env)
        self.bar.doc.setText(f"· {d}" if d else "")
        self._dress()

    def _dress(self) -> None:
        import shell_frame_views as FV
        fc = FV.frame_of(self.ctl.shell)
        if fc is not None:
            FV.window(fc, self)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.edge:
            import shell_frame_views as FV
            FV.edge(self)

    # -------------------------------------------------------------- atajos
    def _proxy_shortcuts(self) -> None:
        """Los atajos del Shell (Ctrl+K, Ctrl+O, los de los menús) también aquí, salvo los que la vista ya trae."""
        shell, view = self.ctl.shell, self.view
        own = set()
        for o in view.findChildren(QShortcut):
            own.add(o.key().toString())
        for a in view.findChildren(QAction) + list(view.actions()):
            for k in a.shortcuts():
                own.add(k.toString())
        done = set()

        def add(seq: QKeySequence, fn):
            k = seq.toString()
            if not k or k in own or k in done:
                return
            done.add(k)
            sc = QShortcut(seq, self)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(fn)
            self._shortcuts.append(sc)

        views = set(self.ctl.all_views().values())

        def inside(o) -> bool:
            p = o.parent() if hasattr(o, "parent") else None
            while p is not None:
                if p in views:
                    return True
                p = p.parent()
            return False
        for sc in shell.findChildren(QShortcut):
            if sc.isEnabled() and not inside(sc):
                add(sc.key(), sc.activated.emit)
        for a in shell.findChildren(QAction):
            if a.isEnabled() and not inside(a):
                for k in a.shortcuts():
                    add(k, a.trigger)

    # -------------------------------------------------------------- eventos
    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and self.isActiveWindow():
            self.ctl.activated(self.env)
            self._dress()
            if self.mc is not None and self.view is not None and self.focusWidget() in (None, *self.mc["words"]):
                self.view.setFocus(Qt.ActiveWindowFocusReason)     # al abrirse, las teclas van al trabajo y no a «Devolver»
        elif e.type() == QEvent.ActivationChange:
            self._dress()
        elif e.type() == QEvent.WindowStateChange:
            self._geo.start()
        super().changeEvent(e)

    def moveEvent(self, e):
        self._geo.start()
        super().moveEvent(e)

    def resizeEvent(self, e):
        self.grip.move(self.width() - self.grip.width(), self.height() - self.grip.height())
        self.grip.raise_()
        if self.mc is not None:
            self._dress()
        self._geo.start()
        super().resizeEvent(e)

    def closeEvent(self, e):
        if not self.closing:
            self.ctl.dock(self.env)
        super().closeEvent(e)


# ======================================================================= el control
class Detach(QObject):
    """Lo que `install` deja en `shell.detach`."""

    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell
        self.state = SWN.new()
        self.layouts: dict = {}
        self.wins: dict[str, FloatWindow] = {}
        self._busy = False
        self.notify = self._notice            # pruebas: fn(texto)
        app = QGuiApplication.instance()
        if app is not None:
            app.screenAdded.connect(lambda _s: QTimer.singleShot(300, self.screens_changed))
            app.screenRemoved.connect(lambda _s: QTimer.singleShot(300, self.screens_changed))
        self._combo = SWN.combo_key(screens()[0])
        shell.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if obj is self.shell:
            t = ev.type()
            if t == QEvent.ActivationChange and self.shell.isActiveWindow() and not self._busy:
                self._main_active()
            elif t == QEvent.Close:            # al cerrar PhootFlow, las sueltas también (si de verdad se cierra)
                QTimer.singleShot(0, lambda: None if self.shell.isVisible() else self.shutdown())
        return False

    def _main_active(self) -> None:
        """Se vuelve a la ventana principal: el módulo actual es el que se ve en ella."""
        env = getattr(self.shell, "env", "")
        if env not in self.wins:
            return
        main = self.main_env()
        if main and main not in SV.SPECIAL and main != env:
            self._busy = True
            try:
                self.shell.switch(main, quiet=True)
            finally:
                self._busy = False

    def main_env(self) -> str:
        """El módulo que se ve en la principal, aunque el actual sea el de una ventana suelta; "" = una pantalla."""
        host, panes = self._host(), self._panes()
        if panes is not None and panes.active():
            return host.active_env()
        cur = self.shell.stack.currentWidget()
        return next((e for e, v in self.all_views().items() if v is cur), "")

    # -------------------------------------------------------------- consultas
    def all_views(self) -> dict:
        import shell_panes as SP
        return SP._views(self.shell)

    def holds(self, widget) -> str:
        for env, win in self.wins.items():
            if win.view is widget:
                return env
        return ""

    def is_detached(self, env: str) -> bool:
        return env in self.wins

    def can_detach(self, env: str) -> bool:
        """Se puede si existe la vista y en la principal queda algo que ver."""
        import shell_panes as SP
        if env in self.wins or env not in SP.CHOICES:
            return False
        host = self._host()
        left = [e for e in SP.CHOICES if e != env and e not in self.wins and (host is None or host.can_use(e))]
        return bool(left)

    def _host(self):
        p = getattr(self.shell, "panes", None)
        return p.host if p is not None else None

    def _panes(self):
        return getattr(self.shell, "panes", None)

    # -------------------------------------------------------------- soltar
    def detach(self, env: str = "", screen: str | None = None) -> FloatWindow | None:
        """Pone `env` (por defecto el actual) en una ventana propia en otra pantalla. Si ya está suelto, lo trae."""
        import shell_panes as SP
        env = env or self._current()
        if env in self.wins:
            self.raise_env(env)
            return self.wins[env]
        host, panes = self._host(), self._panes()
        if host is not None and not host.can_use(env):
            self.shell._can_enter(env)
            return None
        if not self.can_detach(env):
            return None
        w = SP._views(self.shell, env).get(env)
        if w is None:
            return None
        self._busy = True
        try:
            in_split = panes is not None and panes.active()
            showing = not in_split and self._shown_main() is w
            if in_split:                                  # su panel queda vacío para elegir otro
                for f in host.frames:
                    if f.widget is w:
                        f.take()
                        f.show_env("", None)
                        prs = [dict(p) for p in host.state["panes"]]
                        prs[f.index] = SV.pane(SV.DEFAULT_ENV)
                        host.state = dict(host.state, panes=prs)
            st = self.shell.stack
            if st.indexOf(w) >= 0:
                st.removeWidget(w)
            scr, prim = screens()
            if screen is None and new_window_pref(getattr(self.shell, "s", None)) == "same":
                screen = self._main_screen() or prim
            self.state, rec = SWN.open_window(self.state, env, scr, prim, screen)
            win = FloatWindow(self, env, rec["id"])
            win.set_view(w)
            self.wins[env] = win
            self._place(win, rec, scr)
            if showing:                                   # en Una se veía: la principal pasa a otro
                other = self._replacement(env)
                if other == "library":
                    import shell_wiring as SWI
                    SWI.show_library(self.shell)
                elif other:
                    self.shell.switch(other, quiet=True)
            if in_split:
                for f in host.frames:
                    if not f.env:
                        f.show_env("", None)
                host.save()
        finally:
            self._busy = False
        win.activateWindow()
        win.raise_()
        self.save()
        self._sync_button()
        return win

    def _current(self) -> str:
        host, panes = self._host(), self._panes()
        if panes is not None and panes.active():
            return host.active_env() or getattr(self.shell, "env", "")
        scr = getattr(self.shell, "library_screen", None)
        if scr is not None and self.shell.stack.currentWidget() is scr:
            return "library"
        return getattr(self.shell, "env", "")

    def _main_screen(self) -> str:
        h = self.shell.windowHandle() if hasattr(self.shell, "windowHandle") else None
        s = h.screen() if h is not None else None
        return qscreen_id(s) if s else ""

    def _shown_main(self):
        return self.shell.stack.currentWidget()

    def _replacement(self, gone: str) -> str:
        """Lo que pasa a verse en la principal: el último usado que no está suelto; si no, el primero que se pueda."""
        import shell_panes as SP
        host = self._host()
        order = list(reversed(getattr(getattr(self.shell, "tabs", None), "order", []) or []))
        for e in order + list(SP.CHOICES):
            if e != gone and e not in self.wins and e in SP.CHOICES and (host is None or host.can_use(e)):
                return e
        return ""

    def _place(self, win: FloatWindow, rec: dict, scr: list) -> None:
        g = SWN.global_rect(rec, scr)
        if g is not None:
            win.setGeometry(QRect(*g))
        if rec.get("max"):
            win.showMaximized()
        else:
            win.show()

    # -------------------------------------------------------------- devolver
    def take_back(self, env: str) -> QWidget | None:
        """Cierra la ventana de `env` y devuelve su vista a `shell.stack` (sin enseñarla): lo usa quien la pone en
        otro sitio (un panel)."""
        win = self.wins.pop(env, None)
        if win is None:
            return None
        w = win.take_view()
        if w is not None:
            self.shell.stack.addWidget(w)
        win.closing = True
        win.close()
        win.deleteLater()
        self.state = SWN.close_window(self.state, win.wid)
        self.save()
        self._sync_button()
        return w

    def dock(self, env: str) -> None:
        """La vista vuelve a la principal: en Dividida/Cuatro a un panel vacío (si no, al activo); en Una, a la
        pantalla."""
        if env not in self.wins:
            return
        w = self.take_back(env)
        if w is None:
            return
        host, panes = self._host(), self._panes()
        if panes is not None and panes.active():
            empty = next((f.index for f in host.frames if not f.env), None)
            host.put(host.state["active"] if empty is None else empty, env)
        elif env == "library":
            import shell_wiring as SWI
            SWI.show_library(self.shell)
        else:
            self.shell.switch(env, quiet=True)

    def dock_all(self) -> None:
        for env in list(self.wins):
            self.dock(env)

    def raise_env(self, env: str) -> None:
        win = self.wins.get(env)
        if win is None:
            return
        if win.isMinimized():
            win.showNormal()
        win.raise_()
        win.activateWindow()

    def activated(self, env: str) -> None:
        """La ventana suelta se activó: ese módulo pasa a ser el actual (sin mover nada)."""
        if self._busy or env not in self.wins:
            return
        self._busy = True
        try:
            if env == "library":
                pass                                       # LIBRARY no es un módulo: el actual no cambia
            elif env != getattr(self.shell, "env", ""):
                self.shell.switch(env, quiet=True)
            self.wins[env].refresh()
        finally:
            self._busy = False

    def busy(self) -> bool:
        return self._busy

    def shortcut(self) -> None:
        """Ctrl+Mayús+→: suelta el módulo actual; si ya está suelto, lo lleva a la pantalla siguiente."""
        env = self._current()
        active = next((e for e, w in self.wins.items() if w.isActiveWindow()), "")
        env = active or env
        if env in self.wins:
            win = self.wins[env]
            scr, _prim = screens()
            rec = SWN.get(self.state, win.wid)
            nxt = SWN.next_screen(scr, rec["screen"]) if rec else None
            if nxt:
                self.state = SWN.move_to_screen(self.state, win.wid, scr, nxt)
                win.showNormal()
                self._place(win, SWN.get(self.state, win.wid), scr)
                self.save()
            return
        self.detach(env)

    # -------------------------------------------------------------- dónde están
    def store_geometry(self, win: FloatWindow) -> None:
        if win.env not in self.wins or win.closing:
            return
        scr, prim = screens()
        g = win.normalGeometry() if win.isMaximized() else win.geometry()
        if win.isMaximized() and not g.isValid():
            g = win.geometry()
        sid, rect = SWN.locate(scr, g.x(), g.y(), g.width(), g.height(), prim)
        if win.isMaximized() and win.windowHandle() is not None and win.windowHandle().screen() is not None:
            sid = qscreen_id(win.windowHandle().screen())
        self.state = SWN.set_geometry(self.state, win.wid, sid, rect, win.isMaximized())
        self.save()
        self._tab_pills()

    def screens_changed(self) -> None:
        scr, prim = screens()
        key = SWN.combo_key(scr)
        if key == self._combo:
            return
        self.layouts = SWN.remember(self.layouts, self._combo, self.state)
        self._combo = key
        self.state, moved, back = SWN.reconcile(self.state, scr, prim)
        self.state = SWN.apply_saved(self.state, self.layouts.get(key), scr)
        for env, win in self.wins.items():
            rec = SWN.get(self.state, win.wid)
            if rec is not None:
                win.showNormal()
                self._place(win, rec, scr)
        if moved:
            names = ", ".join(_names().get(self.wins[e].env, e) for e in self.wins
                              if self.wins[e].wid in moved)
            self.notify(tr("Se ha desconectado una pantalla: {n} ha vuelto a esta. Al conectarla otra vez, volverá "
                           "a su sitio.").format(n=names))
        self.save()

    def _notice(self, text: str) -> None:
        bar = getattr(self.shell, "notice_bar", None)
        if bar is None:
            return
        import time
        bar.push(SL.Notice("screens.unplugged." + time.strftime("%Y%m%d%H%M"), text, "general", "screens", "warn"))

    # -------------------------------------------------------------- guardar y leer
    def save(self) -> None:
        self.layouts = SWN.remember(self.layouts, self._combo, self.state)
        s = getattr(self.shell, "s", None)
        if s is not None:
            s.setValue(KEY, json.dumps(self.layouts))

    def restore(self) -> None:
        """Al arrancar: las ventanas que había en esta combinación de monitores."""
        s = getattr(self.shell, "s", None)
        raw = s.value(KEY, "") if s is not None else ""
        try:
            self.layouts = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            self.layouts = {}
        if not isinstance(self.layouts, dict):
            self.layouts = {}
        import shell_panes as SP
        saved = SWN.recall(self.layouts, self._combo, set(SP.CHOICES))
        if not restore_pref(s):
            saved = SWN.new()
        scr, _p = screens()
        for rec in saved["windows"]:
            win = self.detach(rec["env"], rec["screen"])
            if win is not None:
                self.state = SWN.set_geometry(self.state, win.wid, rec["screen"], rec["rect"], rec["max"])
                win.showNormal()
                self._place(win, SWN.get(self.state, win.wid), scr)
        self.save()

    def shutdown(self) -> None:
        """Al cerrar PhootFlow: se guarda dónde estaba cada una y las vistas vuelven (para que cierren como siempre)."""
        self.save()
        for env in list(self.wins):
            win = self.wins.pop(env)
            w = win.take_view()
            if w is not None:
                self.shell.stack.addWidget(w)
            win.closing = True
            win.close()
            win.deleteLater()

    # -------------------------------------------------------------- menús
    def fill_menu(self, menu: QMenu, tag: bool = False) -> list:
        """«Pantallas»: abrir lo actual en otra, las ventanas sueltas (traer / devolver) y traer todo."""
        out = []

        def keep(a):
            if tag:
                a.setProperty("pf_extra", True)
            out.append(a)
            return a
        cur = self._current()
        names = _names()
        scr, _p = screens()
        if cur and cur not in self.wins:
            a = keep(menu.addAction(tr("Abrir {m} en otra pantalla").format(m=names.get(cur, cur)),
                                    lambda e=cur: self.detach(e)))
            a.setShortcut(QKeySequence(SHORT_DETACH))
            a.setShortcutVisibleInContextMenu(True)
            a.setEnabled(self.can_detach(cur))
        for env, win in self.wins.items():
            rec = SWN.get(self.state, win.wid)
            where = screen_label(rec["screen"], scr) if rec else ""
            sub = menu.addMenu(f"{names.get(env, env)}  →  {where}")
            keep(sub.menuAction())
            sub.addAction(tr("Traer al frente"), lambda e=env: self.raise_env(e))
            for s in sorted(scr, key=lambda s: (s.x, s.y)):
                if rec and s.id != rec["screen"]:
                    sub.addAction(tr("Llevar a {p}").format(p=screen_label(s.id, scr)),
                                  lambda e=env, sid=s.id: self.move(e, sid))
            sub.addAction(tr("Devolver a la principal"), lambda e=env: self.dock(e))
        if self.wins:
            keep(menu.addAction(tr("Traer todo a la principal"), self.dock_all))
        keep(menu.addSeparator())
        keep(menu.addAction(tr("Pantallas · Cambiar en Ajustes ›"), lambda: SL.open_settings("screens", "screens_new")))
        return out

    def move(self, env: str, sid: str) -> None:
        win = self.wins.get(env)
        if win is None:
            return
        scr, _p = screens()
        self.state = SWN.move_to_screen(self.state, win.wid, scr, sid)
        win.showNormal()
        self._place(win, SWN.get(self.state, win.wid), scr)
        self.save()

    def _sync_button(self) -> None:
        b = getattr(self, "button", None)
        if b is None:
            return
        n = len(self.wins)
        b.setText(f" {n + 1} ▾" if n else " ▾")
        b.setProperty("on", bool(n))
        b.style().unpolish(b)
        b.style().polish(b)
        for win in self.wins.values():
            win.refresh()
        self._tab_pills()

    def _tab_pills(self) -> None:
        """La pestaña de un módulo suelto dice en qué pantalla está («↗ Pantalla 2»); un clic la trae al frente."""
        tabs = getattr(self.shell, "tabs", None)
        if tabs is None:
            return
        scr, _p = screens()
        for env, t in getattr(tabs, "tabs", {}).items():
            pill = getattr(t, "screen_pill", None)
            win = self.wins.get(env)
            if win is None:
                if pill is not None:
                    pill.hide()
                continue
            if pill is None:
                pill = QLabel()
                pill.setStyleSheet(f"QLabel {{ color: {T.MUTED}; background: {T.SURFACE}; border-radius: 9px;"
                                   f" padding: 1px 8px; font-size: 11px; }}")
                lay = t.layout()
                lay.insertWidget(max(0, lay.indexOf(t.close)), pill)
                t.screen_pill = pill
            rec = SWN.get(self.state, win.wid)
            pill.setText("↗ " + (screen_label(rec["screen"], scr).split(" · ")[0] if rec else tr("Ventana")))
            pill.setToolTip(tr("En su propia ventana: un clic la trae al frente"))
            pill.show()


def install(shell) -> Detach:
    """Enciende las ventanas sueltas (después de `shell_panes.install`)."""
    d = Detach(shell)
    shell.detach = d
    tabs = getattr(shell, "tabs", None)
    if tabs is not None:
        import icons as I
        b = QToolButton()
        b.setObjectName("screensBtn")
        b.setStyleSheet(QSS)
        b.setIcon(I.icon("monitor", 14, T.MUTED))
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setToolTip(tr("Pantallas: abrir lo que ves en otra ventana o en otro monitor"))
        b.setPopupMode(QToolButton.InstantPopup)
        b.setCursor(Qt.PointingHandCursor)
        m = QMenu(b)
        m.aboutToShow.connect(lambda: (m.clear(), d.fill_menu(m)))
        b.setMenu(m)
        tabs.layout().addWidget(b)
        d.button = b
        d._sync_button()
    sc = QShortcut(QKeySequence(SHORT_DETACH), shell)
    sc.activated.connect(d.shortcut)
    d.short = sc
    if getattr(shell, "remember_start", True):          # el selftest arranca siempre sin ventanas sueltas
        QTimer.singleShot(0, d.restore)
    app = QApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(d.save)
    return d
