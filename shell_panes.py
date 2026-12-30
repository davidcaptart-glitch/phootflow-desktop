"""Vistas Una / Dividida / Cuatro del Shell y «Exportar lo que ves» (maqueta aprobada «B + C · vista dividida»).

El modelo es `shell_views` (estado en QSettings `views/state` con `to_dict`/`from_dict`); esto es la ventana:
- `install(shell)`: enciende «VISTA Una · Dividida · Cuatro» de `SessionTabs`, el Exportar del carril y Archivo ›
  «Exportar lo que ves…» (con más de un panel abre el panel flotante; con uno, el exportar del módulo de siempre).
- Dividida y Cuatro: cada panel lleva **la vista real** de su módulo (los módulos son únicos: un módulo solo puede
  estar en un panel; el otro panel ofrece elegir otro). Cabecera con su logo, nombre, lo abierto y «enfocado»; el
  panel activo con el borde del acento. Clic dentro de un panel = ese módulo pasa a ser el actual (`Shell.switch`,
  la puerta de siempre: lo que la licencia no da no se puede poner). Al volver a Una, las vistas vuelven a su sitio.
- `ExportPanel`: una fila por panel visible con lo que exportaría (`export_visible.plan` y los exportadores de
  cada módulo, hoy el de Events: `events_export_visible.exporter`); un módulo sin exportador común abre su exportar
  de siempre; «Todo lo que ves» exporta a una carpeta los que saben (`export_visible.run` en un hilo).
- Ventanas sueltas (`shell_detach`, `shell.detach`): un módulo puede ir a su propia ventana; aquí su panel queda
  vacío, se salta al montar la vista y elegirlo de nuevo lo trae de vuelta. «Exportar lo que ves» las cuenta.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QObject, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu,
                               QMessageBox, QProgressDialog, QPushButton, QScrollArea, QSplitter, QToolButton, QVBoxLayout,
                               QWidget)

import brand_icons as BI
import export_visible as EV
import settings_link as SL
import shell_views as SV
import theme as T

tr = SL.tr
ENVS = ("events", "studio", "edits", "graphics", "vector", "flow", "fashion", "render", "forms", "sculpt")
CHOICES = ENVS + ("library",)            # lo que se puede poner en un panel (LIBRARY = destino especial, SV.SPECIAL)
NAMES = {"events": "Events", "studio": "Studio", "edits": "Edits", "graphics": "Graphics", "vector": "Vector",
         "flow": "Flow", "fashion": "Fashion", "render": "Render", "forms": "Forms", "sculpt": "Sculpt", "video": "Video", "motion": "Motion", "music": "Compose", "podcast": "Podcast", "broadcast": "Broadcast", "library": "Library"}
KEY = "views/state"
UI_MODE = {"one": "one", "split": "split", "four": "quad", "quad": "quad"}   # botones de SessionTabs → shell_views

QSS = f"""
QFrame#paneFrame {{ border: 1px solid {T.LINE}; background: {T.CHROME}; }}
QFrame#paneFrame[active="true"] {{ border: 1px solid {T.ACCENT}; }}
QScrollArea#paneArea {{ background: {T.CHROME}; border: 0; }}
QFrame#paneHead {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QLabel#paneName {{ color: {T.TEXT_STRONG}; font-size: 12.5px; font-weight: 700; }}
QLabel#paneDoc {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#paneFocus {{ color: {T.ACCENT}; font-size: 11px; }}
QToolButton#paneMenu {{ border: 0; background: transparent; color: {T.MUTED}; padding: 0 4px; }}
QToolButton#paneMenu:hover {{ color: {T.TEXT_STRONG}; }}
QToolButton#paneMenu::menu-indicator {{ image: none; }}
QPushButton#panePick {{ min-height: 34px; padding: 0 14px; border-radius: 8px; border: 1px solid {T.LINE};
  background: {T.SURFACE}; color: {T.TEXT_STRONG}; text-align: left; }}
QPushButton#panePick:hover {{ border-color: {T.ACCENT}; }}
QPushButton#panePick:disabled {{ color: {T.FAINT}; }}
QSplitter::handle {{ background: {T.LINE}; }}
QFrame#exportPanel {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 12px; }}
QLabel#exportTitle {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QPushButton#exportRow {{ min-height: 34px; border: 0; border-radius: 8px; background: {T.CHROME};
  color: {T.TEXT_STRONG}; text-align: left; padding: 0 12px; font-size: 12.5px; }}
QPushButton#exportRow:hover {{ background: {T.LINE}; }}
QPushButton#exportRow:disabled {{ color: {T.FAINT}; }}
"""


def _detach(shell):
    return getattr(shell, "detach", None)


def _views(shell, create: str = "") -> dict:
    """Las vistas que pueden ir en un panel: los módulos y, si existe (o se pide con `create`), LIBRARY."""
    made = getattr(shell, "made", None)          # las que aún no existen no se crean, salvo la que se pide
    out = {e: (getattr(shell, e) if e == create or not callable(made) else made(e)) for e in ENVS}
    out = {e: v for e, v in out.items() if v is not None}
    scr = getattr(shell, "library_screen", None)
    if scr is None and create == "library":
        import shell_wiring as SW
        scr = SW.library_screen(shell)
    if scr is not None:
        out["library"] = scr
    return out


def _icon(env: str, size: int):
    if env in BI.ACCENT:
        return BI.qicon(env, size)
    import icons as I
    return I.icon(env, size)


def _pixmap(env: str, size: int):
    if env in BI.ACCENT:
        return BI.pixmap(env, size)
    return _icon(env, size).pixmap(size, size)


def exporters(shell) -> dict:
    """Los exportadores comunes que hay (`export_visible`): hoy, Events."""
    out = {}
    try:
        import events_export_visible as EEV
        out["events"] = EEV.exporter(shell.events)
    except Exception:   # noqa: BLE001
        pass
    for env, view in _views(shell).items():      # un módulo que traiga el suyo (`visible_exporter()`)
        fn = getattr(view, "visible_exporter", None)
        if env not in out and callable(fn):
            try:
                out[env] = fn()
            except Exception:   # noqa: BLE001
                pass
    return out


def doc_text(shell, env: str) -> str:
    """Lo que tiene abierto ese módulo, para la cabecera del panel (la pestaña del documento si la hay)."""
    if env == "library":
        t = getattr(getattr(shell, "library_screen", None), "pf_tab_title", "") or ""
        return t.split(" · ", 1)[1] if " · " in t else ""
    tab = getattr(getattr(shell, "tabs", None), "tabs", {}).get(env)
    for attr in ("title", "doc_title"):
        lb = getattr(tab, attr, None)
        if lb is not None and hasattr(lb, "text") and lb.text():
            return lb.text()
    folder = getattr(shell, "folder", "") or ""
    return os.path.basename(os.path.normpath(folder)) if folder else ""


# ======================================================================= un panel
class PaneFrame(QFrame):
    pick = Signal(int, str)          # (panel, módulo) elegido en la cabecera o en el panel vacío

    def __init__(self, index: int, host: "PaneHost"):
        super().__init__()
        self.index = index
        self.host = host
        self.env = ""
        self.widget: QWidget | None = None
        self.fill = False
        self.mc, self.edge = None, ""       # lo que le pone el marco nuevo (shell_frame_views)
        self.setObjectName("paneFrame")
        v = QVBoxLayout(self)
        v.setContentsMargins(1, 1, 1, 1)
        v.setSpacing(0)
        head = self.head = QFrame()
        head.setObjectName("paneHead")
        head.setFixedHeight(38)
        h = QHBoxLayout(head)
        h.setContentsMargins(12, 0, 8, 0)
        h.setSpacing(6)
        self.icon = QLabel()
        h.addWidget(self.icon)
        self.name = QLabel()
        self.name.setObjectName("paneName")
        h.addWidget(self.name)
        self.doc = QLabel()
        self.doc.setObjectName("paneDoc")
        h.addWidget(self.doc, 1)
        self.focus = QLabel(tr("enfocado"))
        self.focus.setObjectName("paneFocus")
        h.addWidget(self.focus)
        self.menu_btn = QToolButton()
        self.menu_btn.setObjectName("paneMenu")
        self.menu_btn.setText("▾")
        self.menu_btn.setToolTip(tr("Poner otro módulo en este panel"))
        self.menu_btn.setPopupMode(QToolButton.InstantPopup)
        self.menu_btn.setCursor(Qt.PointingHandCursor)
        self.menu = QMenu(self.menu_btn)
        self.menu.aboutToShow.connect(self._fill_menu)
        self.menu_btn.setMenu(self.menu)
        h.addWidget(self.menu_btn)
        v.addWidget(head)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        v.addLayout(self.body, 1)
        self.empty = self._empty_view()
        self.area = QScrollArea()          # lo que no quepa se desplaza: partir la zona de trabajo nunca agranda la ventana
        self.area.setObjectName("paneArea")
        self.area.setFrameShape(QFrame.NoFrame)
        self.area.setWidgetResizable(True)
        self.area.setMinimumSize(200, 120)
        self.area.setWidget(self.empty)
        self.body.addWidget(self.area)
        self.setAcceptDrops(True)          # soltar aquí lo arrastrado desde LIBRARY = abrirlo en este panel

    def _empty_view(self) -> QWidget:
        w = QWidget()
        g = QVBoxLayout(w)
        g.setAlignment(Qt.AlignCenter)
        g.setSpacing(8)
        lb = QLabel(tr("Elige qué ver en este panel"))
        lb.setObjectName("paneDoc")
        lb.setAlignment(Qt.AlignCenter)
        g.addWidget(lb)
        self.pick_buttons = {}
        for env in CHOICES:
            b = QPushButton(NAMES[env])
            b.setObjectName("panePick")
            b.setIcon(_icon(env, 18))
            b.setFixedWidth(200)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, e=env: self.pick.emit(self.index, e))
            g.addWidget(b, 0, Qt.AlignHCenter)
            self.pick_buttons[env] = b
        return w

    @staticmethod
    def _library_rows(e) -> list:
        from library import link as LK
        md = e.mimeData()
        return LK.read_payload(bytes(md.data(LK.MIME))) if md is not None and md.hasFormat(LK.MIME) else []

    def dragEnterEvent(self, e):
        if self._library_rows(e):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if self._library_rows(e):
            e.acceptProposedAction()

    def dropEvent(self, e):
        rows = self._library_rows(e)
        if rows and self.env != "library":
            e.acceptProposedAction()
            self.host.open_here(self.index, rows[0])

    def _fill_menu(self) -> None:
        self.menu.clear()
        for env in CHOICES:
            a = self.menu.addAction(_icon(env, 16), NAMES[env], lambda e=env: self.pick.emit(self.index, e))
            a.setEnabled(self.host.can_use(env))
            a.setCheckable(True)
            a.setChecked(env == self.env)
        d = _detach(self.host.shell)
        if d is not None and self.env:
            self.menu.addSeparator()
            a = self.menu.addAction(tr("Abrir en otra pantalla"), lambda e=self.env: d.detach(e))
            a.setEnabled(d.can_detach(self.env))

    def show_env(self, env: str, widget: QWidget | None) -> None:
        """Pone en el panel la vista del módulo (o el panel vacío para elegir)."""
        self.env = env if widget is not None else ""
        want = self.empty if widget is None else widget
        if self.area.widget() is not want:
            self.area.takeWidget()
            self.fill = want.autoFillBackground()
            self.area.setWidget(want)
        self.widget = widget
        want.show()
        if widget is None:
            for e, b in self.pick_buttons.items():
                b.setEnabled(self.host.can_use(e) and not self.host.shown_elsewhere(e, self.index))
        self.refresh()

    def take(self) -> QWidget | None:
        """Suelta la vista que tiene, sin borrarla."""
        w, self.widget = self.widget, None
        if w is not None and self.area.widget() is w:
            self.area.takeWidget()
            w.setAutoFillBackground(self.fill)        # QScrollArea lo enciende: fuera del panel, la vista salía con el fondo en blanco
        return w

    def refresh(self) -> None:
        if self.env:
            self.icon.setPixmap(_pixmap(self.env, 18))
            self.name.setText(NAMES[self.env])
            d = doc_text(self.host.shell, self.env)
            self.doc.setText(f"· {d}" if d else "")
        else:
            self.icon.clear()
            self.name.setText(tr("Panel {n}").format(n=self.index + 1))
            self.doc.setText("")
        self._dress()

    def _dress(self) -> None:
        import shell_frame_views as FV
        fc = FV.frame_of(self.host.shell)
        if fc is not None:
            FV.pane(fc, self)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.edge:
            import shell_frame_views as FV
            FV.edge(self)

    def set_active(self, on: bool) -> None:
        self.setProperty("active", on)
        self.style().unpolish(self)
        self.style().polish(self)
        self.focus.setVisible(on and bool(self.env))
        self._dress()


# ======================================================================= la rejilla de paneles
class PaneHost(QWidget):
    """Dividida (2) o Cuatro (2×2) con las vistas reales; se pone en `shell.stack` mientras dura."""

    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.setObjectName("paneHost")
        self.setStyleSheet(QSS)
        self.state = SV.new(getattr(shell, "env", "events") if getattr(shell, "env", "") in ENVS else "events")
        self.frames: list[PaneFrame] = []
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.split: QSplitter | None = None
        self._busy = False
        self.last = None               # el último panel enfocado que no es LIBRARY (adonde va lo que se abre en ella)
        self.pending = None            # panel elegido al soltar desde LIBRARY

    # -------------------------------------------------------------- consultas
    def can_use(self, env: str) -> bool:
        if env in SV.SPECIAL:
            return True                 # sin puerta: lo que se abre desde ella pasa por la del Shell
        fn = getattr(self.shell, "_can_enter", None)
        return bool(fn(env, True)) if callable(fn) else True

    def shown_elsewhere(self, env: str, index: int) -> bool:
        return any(f.env == env and f.index != index for f in self.frames)

    def holds(self, widget) -> str:
        """El módulo de esa vista si está en algún panel; vacío si no."""
        for f in self.frames:
            if f.widget is widget:
                return f.env
        return ""

    def mode(self) -> str:
        return self.state["mode"]

    def active_env(self) -> str:
        a = self.state["active"]
        return self.frames[a].env if 0 <= a < len(self.frames) else ""

    # -------------------------------------------------------------- construir
    def build(self, state: dict) -> None:
        """Monta los paneles del estado: saca de `shell.stack` las vistas que van en un panel."""
        self.release()
        self.state = state
        views = _views(self.shell, "library" if any(p["env"] == "library" for p in state["panes"]) else "")
        for p in state["panes"]:                  # un módulo que va en un panel y aún no tenía vista: se crea
            if p.get("env") in ENVS and p["env"] not in views and getattr(self.shell, p["env"], None) is not None:
                views[p["env"]] = getattr(self.shell, p["env"])
        n = SV.COUNT[state["mode"]]
        self.frames = [PaneFrame(i, self) for i in range(n)]
        for f in self.frames:
            f.pick.connect(self.put)
        if state["mode"] == "split":
            self.split = QSplitter(Qt.Horizontal)
            for f in self.frames:
                self.split.addWidget(f)
            r = state["ratios"][0]
            self.split.setSizes([int(1000 * r), int(1000 * (1 - r))])
            self.split.splitterMoved.connect(self._moved)
            self.lay.addWidget(self.split)
        else:
            outer = QSplitter(Qt.Vertical)
            rows = []
            for k in range(2):
                row = QSplitter(Qt.Horizontal)
                row.addWidget(self.frames[2 * k])
                row.addWidget(self.frames[2 * k + 1])
                c = state["ratios"][0]
                row.setSizes([int(1000 * c), int(1000 * (1 - c))])
                row.splitterMoved.connect(self._moved)
                outer.addWidget(row)
                rows.append(row)
            r = state["ratios"][1]
            outer.setSizes([int(1000 * r), int(1000 * (1 - r))])
            outer.splitterMoved.connect(self._moved)
            self.split = outer
            self._rows = rows
            self.lay.addWidget(outer)
        used = set()
        for i, p in enumerate(state["panes"][:n]):
            env = p["env"]
            w = views.get(env)
            d = _detach(self.shell)
            if w is None or env in used or not self.can_use(env) or (d is not None and d.is_detached(env)):
                self.frames[i].show_env("", None)
                continue
            used.add(env)
            self._take(w)
            self.frames[i].show_env(env, w)
        for f in self.frames:            # los vacíos, con lo que ya está en otro panel desactivado
            if not f.env:
                f.show_env("", None)
        self._paint_active()

    def _take(self, w: QWidget) -> None:
        st = self.shell.stack
        if st.indexOf(w) >= 0:
            st.removeWidget(w)

    def release(self) -> None:
        """Devuelve todas las vistas a `shell.stack` y quita los paneles."""
        st = self.shell.stack
        for f in self.frames:
            if f.widget is not None:
                st.addWidget(f.take())
        self.frames = []
        if self.split is not None:
            self.lay.removeWidget(self.split)
            self.split.deleteLater()
            self.split = None

    # -------------------------------------------------------------- cambios
    def put(self, index: int, env: str) -> None:
        """Pone `env` en el panel `index`: si ya estaba en otro, ese otro queda vacío (las vistas son únicas)."""
        if not self.can_use(env):
            self.shell._can_enter(env)          # dice por qué
            return
        d = _detach(self.shell)
        if d is not None and d.is_detached(env):              # estaba suelto: su ventana se cierra y viene aquí
            d.take_back(env)
        views = _views(self.shell, env)
        w = views.get(env)
        if w is None:
            return
        for f in self.frames:
            if f.env == env and f.index != index:
                f.take()
                f.show_env("", None)
        f = self.frames[index]
        if f.widget is not None and f.widget is not w:      # la que había vuelve a su sitio de siempre
            self.shell.stack.addWidget(f.take())
        self._take(w)
        f.show_env(env, w)
        panes = [dict(p) for p in self.state["panes"]]
        panes[index] = SV.pane(env)
        self.state = dict(self.state, panes=panes)
        for g in self.frames:
            if not g.env:
                g.show_env("", None)
        self.activate(index)

    def activate(self, index: int) -> None:
        if not (0 <= index < len(self.frames)) or self._busy:
            return
        self.state = SV.set_active(self.state, index)
        self._paint_active()
        env = self.frames[index].env
        if env and env not in SV.SPECIAL:
            self.last = index
        if env == "library":
            self._busy = True
            try:
                import shell_wiring as SW
                SW.show_library(self.shell)
            finally:
                self._busy = False
        elif env and (env != getattr(self.shell, "env", "") or self._screen_shown()):
            self._busy = True
            try:
                self.shell.switch(env, quiet=True)
            finally:
                self._busy = False
        self.save()

    def _screen_shown(self) -> bool:
        """¿Se veía LIBRARY (activa) en vez del módulo? Entonces hay que volver a él aunque sea el mismo."""
        rail = getattr(self.shell, "rail", None)
        return bool(rail is not None and rail.b_library.property("active"))

    def follow(self, env: str) -> None:
        """El Shell cambió de módulo (carril, Ctrl+K…): si está en un panel, ese panel pasa a ser el activo; si no,
        entra en el panel activo. Lo que se abre desde LIBRARY va a otro panel (`SV.target_from`) o al que se soltó."""
        if self.pending is not None and env not in SV.SPECIAL:
            i, self.pending = self.pending, None
            if not self._busy:
                self._busy = True
                try:
                    self.put(i, env)
                finally:
                    self._busy = False
            return
        a = self.state["active"]
        if env not in SV.SPECIAL and 0 <= a < len(self.frames) and self.frames[a].env in SV.SPECIAL and \
                not any(f.env == env for f in self.frames):
            st, i = SV.target_from(self.state, a, self.last)
            if not self._busy:
                self._busy = True
                try:
                    self.put(i, env)
                finally:
                    self._busy = False
            return
        for f in self.frames:
            if f.env == env:
                self.state = SV.set_active(self.state, f.index)
                self._paint_active()
                self.save()
                return
        if not self._busy:
            self._busy = True
            try:
                self.put(self.state["active"], env)
            finally:
                self._busy = False

    def open_here(self, index: int, row: dict) -> None:
        """Lo soltado desde LIBRARY se abre en este panel (por la puerta de siempre: LIBRARY y `Shell.open_in`)."""
        self.pending = index
        scr = getattr(self.shell, "library_screen", None)
        try:
            if scr is not None and hasattr(scr, "open_asset"):
                scr.open_asset(row["id"])
            elif hasattr(self.shell, "open_in"):
                self.shell.open_in(None, row["path"])
        finally:
            self.pending = None

    def _paint_active(self) -> None:
        for f in self.frames:
            f.set_active(f.index == self.state["active"])

    def _moved(self, *_a) -> None:
        if self.state["mode"] == "split":
            a, b = self.split.sizes()
            self.state = SV.set_ratios(self.state, [a / max(1, a + b)])
        else:
            a, b = self._rows[0].sizes()
            c, d = self.split.sizes()
            self.state = SV.set_ratios(self.state, [a / max(1, a + b), c / max(1, c + d)])
        self.save()

    def refresh(self) -> None:
        for f in self.frames:
            f.refresh()

    def save(self) -> None:
        s = getattr(self.shell, "s", None)
        if s is not None:
            import json
            s.setValue(KEY, json.dumps(SV.to_dict(self.state)))

    def pane_of(self, obj) -> int:
        for f in self.frames:
            if f is obj or f.isAncestorOf(obj):
                return f.index
        return -1


class _Clicks(QObject):
    """Un clic dentro de un panel lo hace el activo."""

    def __init__(self, host: PaneHost):
        super().__init__(host)
        self.host = host

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.MouseButtonPress and self.host.isVisible() and isinstance(obj, QWidget):
            i = self.host.pane_of(obj)
            if i >= 0 and i != self.host.state["active"]:
                self.host.activate(i)
        return False


# ======================================================================= «Exportar lo que ves»
class _Run(QThread):
    step = Signal(float)
    done = Signal(object)

    def __init__(self, tasks, exps):
        super().__init__()
        self.tasks, self.exps, self.stop = tasks, exps, False

    def run(self):
        res = EV.run(self.tasks, self.exps, lambda f: self.step.emit(f), lambda: self.stop)
        self.done.emit(res)


class ExportPanel(QFrame):
    """Panel flotante abajo a la izquierda de los paneles: una fila por panel y «Todo lo que ves»."""

    def __init__(self, ctl: "Panes"):
        super().__init__(ctl.host)
        self.ctl = ctl
        self.setObjectName("exportPanel")
        self.setStyleSheet(QSS)
        self.setFixedWidth(300)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(14, 12, 14, 12)
        self.v.setSpacing(6)
        self.rows: list[QPushButton] = []
        self.hide()

    def fill(self) -> None:
        while self.v.count():
            it = self.v.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        h = QHBoxLayout()
        t = QLabel(tr("EXPORTAR LO QUE VES"))
        t.setObjectName("exportTitle")
        h.addWidget(t, 1)
        x = QToolButton()
        x.setObjectName("paneMenu")
        x.setText("×")
        x.clicked.connect(self.hide)
        h.addWidget(x)
        self.v.addLayout(h)
        tasks = self.ctl.plan()
        self.rows = []
        for t in tasks:
            env = t.env
            dot = BI.ACCENT.get(env, T.MUTED)
            text = t.label if t.ok else tr("{m} · Exportar…").format(m=NAMES.get(env, env))
            b = QPushButton(text)
            b.setObjectName("exportRow")
            b.setToolTip(t.reason if not t.ok else t.path)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, task=t: self.ctl.export_one(task))
            self._dot(b, dot)
            self.v.addWidget(b)
            self.rows.append(b)
        allb = QPushButton(tr("Todo lo que ves a una carpeta…"))
        allb.setObjectName("exportRow")
        allb.setEnabled(any(t.ok for t in tasks))
        allb.setToolTip(tr("Lo de los paneles que saben exportar desde aquí; nunca pisa un archivo"))
        allb.clicked.connect(self.ctl.export_all)
        self.v.addWidget(allb)
        self.rows.append(allb)
        self.adjustSize()

    @staticmethod
    def _dot(b: QPushButton, color: str) -> None:
        from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
        pm = QPixmap(16, 16)
        pm.fill(Qt.transparent)
        pa = QPainter(pm)
        pa.setRenderHint(QPainter.Antialiasing)
        pa.setBrush(QColor(color))
        pa.setPen(Qt.NoPen)
        pa.drawEllipse(4, 4, 8, 8)
        pa.end()
        b.setIcon(QIcon(pm))

    def place(self) -> None:
        host = self.parentWidget() or self.ctl.host
        self.move(14, max(14, host.height() - self.height() - 14))
        self.raise_()

    def toggle(self) -> None:
        if not self.isHidden():
            self.hide()
            return
        self.fill()
        self.show()
        self.place()


# ======================================================================= el control
class Panes:
    """Lo que `install` deja en `shell.panes`."""

    def __init__(self, shell):
        self.shell = shell
        self.host = PaneHost(shell)
        self.panel = ExportPanel(self)
        self.clicks = _Clicks(self.host)
        QApplication.instance().installEventFilter(self.clicks)
        self._run: _Run | None = None
        self.folder_choice = None          # pruebas: fn() -> carpeta

    # -------------------------------------------------------------- modos
    def active(self) -> bool:
        return self.host.mode() != "one" and self.shell.stack.indexOf(self.host) >= 0

    def set_mode(self, ui_mode: str) -> None:
        mode = UI_MODE.get(ui_mode, "one")
        st = self.shell.stack
        cur = getattr(self.shell, "env", "events")
        if mode == "one":
            if st.indexOf(self.host) >= 0:
                lib = self.host.active_env() == "library"
                self.host.release()
                st.removeWidget(self.host)
                self.host.state = SV.set_mode(self.host.state, "one")
                self.host.save()
                d = _detach(self.shell)
                if d is not None and (cur in d.wins or (lib and "library" in d.wins)):
                    rep = d._replacement(cur)
                    lib, cur = rep == "library", rep or cur
                if lib:
                    import shell_wiring as SW
                    SW.show_library(self.shell)
                else:
                    self.shell.switch(cur if cur in ENVS else "events", quiet=True)
            self.panel.hide()
        else:
            base = self.host.state
            scr = getattr(self.shell, "library_screen", None)
            if scr is not None and st.currentWidget() is scr:      # se veía LIBRARY: va al panel activo
                cur = "library"
            if not any(p["env"] == cur for p in base["panes"]) and cur in CHOICES:
                base = SV.open_in(base, base["active"], cur)
            state = SV.set_mode(base, mode)
            state = self._fill_new(state)
            if st.indexOf(self.host) < 0:
                st.addWidget(self.host)
            self.host.build(state)
            self.host.save()
            self._real_set(self.host)
            self.panel.hide()
        self._sync_buttons(mode)

    def _fill_new(self, state: dict) -> dict:
        """Los paneles nuevos salen con el entorno del activo: se les pone el siguiente módulo que no se ve."""
        seen = []
        panes = [dict(p) for p in state["panes"]]
        for i, p in enumerate(panes):
            if p["env"] in seen:
                nxt = next((e for e in ENVS if e not in seen and e not in [q["env"] for q in panes[i + 1:]]
                            and self.host.can_use(e)), None)
                if nxt:
                    panes[i] = SV.pane(nxt)
            seen.append(panes[i]["env"])
        return dict(state, panes=panes)

    def _sync_buttons(self, mode: str) -> None:
        tabs = getattr(self.shell, "tabs", None)
        if tabs is None:
            return
        key = {"one": "one", "split": "split", "quad": "four"}[mode]
        b = tabs.view_buttons.get(key)
        if b is not None:
            b.setChecked(True)

    def _real_set(self, w) -> None:
        QWidgetStack = type(self.shell.stack)
        QWidgetStack.setCurrentWidget(self.shell.stack, w)

    def set_current(self, w) -> None:
        """Sustituye a `shell.stack.setCurrentWidget`: una vista que está en un panel activa su panel; una que está
        en una ventana suelta trae esa ventana al frente."""
        d = _detach(self.shell)
        if d is not None and d.holds(w):
            if not d.busy() or not d.wins[d.holds(w)].isActiveWindow():
                d.raise_env(d.holds(w))
            return
        env = self.host.holds(w) if self.host.frames else ""
        if env and self.shell.stack.indexOf(self.host) >= 0:
            self.host.follow(env)
            self._real_set(self.host)
            return
        if self.shell.stack.indexOf(self.host) >= 0 and self.active() and w in _views(self.shell).values():
            self.host.follow(next(e for e, v in _views(self.shell).items() if v is w))
            self._real_set(self.host)
            return
        self._real_set(w)

    # -------------------------------------------------------------- exportar
    def plan(self, folder: str = "") -> list:
        d = _detach(self.shell)
        if self.active():
            state = self.host.state
        else:
            cur = getattr(self.shell, "env", "events")
            if d is not None and cur in d.wins:                       # la principal enseña otro
                cw = self.shell.stack.currentWidget()
                cur = next((e for e, v in _views(self.shell).items() if v is cw), "") or cur
            state = SV.new(cur if cur in ENVS else "events")
        panes = [p for p in state["panes"] if p["env"] not in SV.SPECIAL]   # LIBRARY no exporta: lo de los módulos
        if d is not None:                                                  # y lo de las ventanas sueltas
            have = {p["env"] for p in panes}
            panes += [SV.pane(e) for e in d.wins if e in ENVS and e not in have]
        if not panes:
            return []
        state = dict(state, panes=panes, active=0)
        return EV.plan(state, exporters(self.shell), folder or self._default_folder())

    def _default_folder(self) -> str:
        ev = getattr(self.shell, "events", None)
        try:
            out = ev.out_dir() if ev is not None and ev.src.text().strip() else ""
        except Exception:   # noqa: BLE001
            out = ""
        return out or os.path.join(os.path.expanduser("~"), "Documents")

    def export(self) -> None:
        """Exportar del carril y de Archivo: con varios paneles (o ventanas sueltas), el panel flotante; con uno, el
        de siempre."""
        d = _detach(self.shell)
        if self.active() or (d is not None and d.wins):
            par = self.host if self.active() else (self.shell.stack.currentWidget() or self.shell)
            if self.panel.parentWidget() is not par:      # en Una, encima de lo que se ve
                self.panel.setParent(par)
                self.panel.hide()
            self.panel.toggle()
        else:
            type(self.shell).export_current(self.shell)

    def export_one(self, task) -> None:
        self.panel.hide()
        if not task.ok:                       # sin exportador común: el exportar de siempre de ese módulo
            if self.active() and task.pane < len(self.host.frames) and self.host.frames[task.pane].env == task.env:
                self.host.activate(task.pane)
            else:
                self.shell.switch(task.env, quiet=True)
            type(self.shell).export_current(self.shell)
            return
        self._start([task])

    def export_all(self) -> None:
        self.panel.hide()
        self._start(None)

    def _ask_folder(self) -> str:
        if self.folder_choice is not None:
            return self.folder_choice()
        return QFileDialog.getExistingDirectory(self.shell, tr("Exportar lo que ves en…"), self._default_folder())

    def _start(self, only) -> None:
        folder = self._ask_folder()
        if not folder:
            return
        tasks = [t for t in self.plan(folder) if t.ok and (only is None or t.pane in {x.pane for x in only})]
        if not tasks:
            return
        dlg = QProgressDialog(tr("Exportando lo que ves…"), tr("Cancelar"), 0, 1000, self.shell)
        dlg.setWindowTitle(tr("Exportar lo que ves"))
        dlg.setMinimumDuration(300)
        self._run = _Run(tasks, exporters(self.shell))
        self._run.step.connect(lambda f: dlg.setValue(int(f * 1000)))
        dlg.canceled.connect(lambda: setattr(self._run, "stop", True))

        def done(res):
            dlg.close()
            self.last = res
            QMessageBox.information(self.shell, tr("Exportar lo que ves"), EV.summary(res))
        self._run.done.connect(done)
        self._run.start()
        # cerrar PhootFlow a mitad: para al acabar lo que está exportando y lo espera (nunca un archivo a medias)
        __import__("qt_threads").finish_on_quit(self._run, lambda r=self._run: setattr(r, "stop", True))


def install(shell) -> Panes:
    """Enciende las vistas en el Shell (después de crear `shell.stack` y los módulos)."""
    import json
    p = Panes(shell)
    shell.panes = p
    shell.stack.setCurrentWidget = p.set_current
    tabs = getattr(shell, "tabs", None)
    if tabs is not None:
        for k, b in tabs.view_buttons.items():
            b.setEnabled(True)
            b.setToolTip({"one": tr("Un módulo a pantalla completa"),
                          "split": tr("Dos módulos lado a lado"),
                          "four": tr("Cuatro módulos a la vez")}[k])
        tabs.view_mode.connect(p.set_mode)
    rail = getattr(shell, "rail", None)
    if rail is not None:
        try:
            rail.export_clicked.disconnect(shell.export_current)
        except (RuntimeError, TypeError):
            pass
        rail.export_clicked.connect(p.export)
    raw = getattr(shell, "s", None) and shell.s.value(KEY, "")
    if raw:
        try:
            st = SV.from_dict(json.loads(raw))
            p.host.state = SV.set_mode(st, "one") if st["mode"] == "one" else st
        except Exception:   # noqa: BLE001
            pass
    mode = p.host.state["mode"]
    if mode != "one" and getattr(shell, "remember_start", True):   # el selftest arranca siempre en Una
        QTimer.singleShot(0, lambda: p.set_mode(mode))
    return p
