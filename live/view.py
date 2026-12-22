"""PhootFlow en directo: la ventana (Qt). Láminas aprobadas D-217 y D-221; motor en `live/session.py`.

`LiveView(cfg_dir, host)` con el kit común de los espacios (`workspaces/view_kit`). **Aún no está dado de alta** en
`workspaces.registry` ni en las licencias (falta el sí de David): `SPACE` es solo para pintar la cabecera y no se registra.

- Panel: el evento abierto y los últimos.
- Evento: «Empezar un evento» (dónde llegan las fotos, con qué estilo, qué pasa con cada una). Abierto uno, cambia el estilo.
- En directo: `now_view.NowPage`.
- Revisar, Pantalla del evento, Invitados y Cámara conectada: se ven con candado hasta que existan.

El motor avisa desde sus hilos (`on_change`); `_Bridge` lo pasa al hilo de la ventana, un aviso a la vez.
"""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)

import icons as I
import session_presets as SP
import theme as T
from settings_link import tr
from workspaces import view_kit as VK
from workspaces.registry import Workspace

from . import events as EV
from . import session as L
from . import store as ST
from .now_view import NowPage
from .ui_kit import LIVE, Option, Step, Strip, Switch, Tag, ago, count, gb

APP = "PhootFlow"
SPACE = Workspace(id="live", name="LIVE STUDIO", icon="events", tip="", grant="", product="WS-LIVE", requires=("events",))


class _Bridge(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self._waiting = False

    def poke(self) -> None:
        """Desde cualquier hilo. Si la ventana va con retraso, los avisos no se amontonan."""
        if not self._waiting:
            self._waiting = True
            self.changed.emit()

    def taken(self) -> None:
        self._waiting = False


class _SetupHost(QWidget):
    """Lo que «¿Cómo quieres editar esta sesión?» pide a Events, sin tocar Events: solo enseña y devuelve valores."""

    def __init__(self, parent, folder: str, out: str, values: dict, preset: str):
        super().__init__(parent)
        self.hide()
        self.src, self._out, self._values, self.preset_name = QLineEdit(folder), out, values, preset

    def out_dir(self) -> str:
        return self._out

    def snapshot(self) -> dict:
        return dict(self._values)

    def reload_presets(self, _name="") -> None:
        pass


def _dot_icon(name: str) -> QIcon:
    """El icono de la sección con el punto rojo: el directo está en marcha."""
    pm = QPixmap(I.pixmap(name, 18))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(LIVE))
    p.drawEllipse(11, 0, 7, 7)
    p.end()
    return QIcon(pm)


class LiveView(QWidget):
    def __init__(self, cfg_dir: str, host=None, session_kw: dict | None = None):
        super().__init__()
        self.cfg, self.host, self._kw = cfg_dir, host, dict(session_kw or {})
        self.s: L.LiveSession | None = None
        self.info: dict = {}                                    # {name, preset, values, propose} del evento abierto
        self.folder, self.values, self.preset = "", {}, ""      # lo elegido en «Evento»
        self.bridge = _Bridge()
        self.bridge.changed.connect(self._changed, Qt.QueuedConnection)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.frame = VK.WorkspaceFrame(SPACE)
        v.addWidget(self.frame)
        self.frame.layout().insertWidget(1, Strip())
        self.title = self.frame.header_left(QLabel(""))
        self.title.setObjectName("h1")
        self.frame.add_page("panel", tr("Panel"), "info", self._panel_page())
        self.frame.add_page("event", tr("Evento"), "folder", self._event_page())
        self.now = NowPage()
        self.now.go.connect(self.frame.go)
        self.now.edit.connect(self.open_studio)
        self.frame.add_page("now", tr("En directo"), "eye", self.now)
        for key, name, icon in (("review", tr("Revisar"), "review"), ("wall", tr("Pantalla del evento"), "monitor"),
                                ("guests", tr("Invitados"), "send"),
                                ("camera", tr("Cámara conectada"), "lock")):
            self.frame.add_locked(key, name, icon)
        it = self.frame.nav.item(self.frame.keys().index("camera"))
        it.setText(tr("Cámara conectada") + "\n" + tr("Próximamente · Sony"))
        self.frame.set_enabled("now", False)
        self.frame.pageChanged.connect(self._page)
        self.frame.go("panel")
        self._fill_event()
        self._refresh_panel()
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    # ------------------------------------------------------------------ Panel
    def _panel_page(self) -> QWidget:
        page = VK.Page(tr("Live Studio"), tr("Cada foto que llega a una carpeta se revela sola, y decides mientras disparas."))
        page.primary(tr("Empezar un evento"), "plus").clicked.connect(self.new_event)
        self.c_now = page.card(tr("Ahora"))
        self.now_name = QLabel("")
        self.now_name.setObjectName("h1")
        self.now_text = VK.note("", "muted")
        self.c_now.add(self.now_name)
        self.c_now.add(self.now_text)
        row = QHBoxLayout()
        self.b_open = VK.button(tr("Ver en directo"), "ghost", "eye")
        self.b_open.clicked.connect(lambda: self.frame.go("now"))
        self.b_stop = VK.button(tr("Dejar de recibir"), "ghost", "stop",
                                tr("Cierra el directo sin entregar nada. Se puede seguir cuando quieras donde estaba"))
        self.b_stop.clicked.connect(self.stop_event)
        for b in (self.b_open, self.b_stop):
            b.setMinimumHeight(44)
            row.addWidget(b)
        row.addStretch(1)
        self.c_now.add(row)
        self.c_last = page.card(tr("Últimos eventos"))
        self.last_box = QVBoxLayout()
        self.last_box.setSpacing(6)
        self.c_last.add(self.last_box)
        return page

    def _refresh_panel(self) -> None:
        on = self.s is not None
        self.c_now.setVisible(on)
        if on:
            st = self.s.status()
            self.now_name.setText(self.info["name"])
            bits = [count(st["photos"], "foto recibida", "fotos recibidas"), tr("{n} por revisar").format(n=st["to_review"]),
                    count(st["favourites"], "favorita", "favoritas")]
            self.now_text.setText((tr("En pausa") if st["paused"] else tr("Recibiendo fotos")) + " · " + " · ".join(bits))
        VK.clear_layout(self.last_box)
        rows = [e for e in EV.recent(self.cfg) if not on or not EV._same(e["folder"], self.s.folder)][:8]
        if not rows:
            self.last_box.addWidget(VK.note(tr("Aquí saldrán tus eventos.") if not on else tr("No hay más eventos."), "empty"))
        for e in rows:
            self.last_box.addLayout(self._recent_row(e))

    def _recent_row(self, e: dict) -> QHBoxLayout:
        h = QHBoxLayout()
        here = os.path.isdir(e["folder"])
        name = QLabel(e.get("name") or EV.default_name(e["folder"]))
        where = QLabel((ago(time.time() - e["at"]) if e.get("at") else "") + " · " + e["folder"] +
                       ("" if here else " · " + tr("la carpeta no está")))
        where.setObjectName("meta")
        where.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(name)
        col.addWidget(where)
        h.addLayout(col, 1)
        b = VK.button(tr("Seguir"), "ghost", "play")
        b.setMinimumHeight(44)
        b.setEnabled(here)
        b.clicked.connect(lambda _=False, e=e: self.resume_event(e))
        x = VK.button("", "flat", "x", tr("Quitar de la lista. No borra nada de la carpeta"))
        x.setFixedSize(44, 44)
        x.setAccessibleName(tr("Quitar de la lista"))
        x.clicked.connect(lambda _=False, e=e: (EV.forget(self.cfg, e["folder"]), self._refresh_panel()))
        h.addWidget(b)
        h.addWidget(x)
        return h

    # ------------------------------------------------------------------ Evento
    def _card(self, row: QHBoxLayout, n: int, title: str) -> VK.Card:
        c = VK.Card()
        h = QHBoxLayout()
        h.setSpacing(9)
        t = QLabel(title)
        t.setObjectName("h1")
        t.setWordWrap(True)
        h.addWidget(Step(n))
        h.addWidget(t, 1)
        c.add(h)
        c.setMinimumWidth(270)
        row.addWidget(c, 1)
        return c

    def _switch_row(self, card, title: str, text: str, on: bool, live: bool = True, tag: str = "") -> Switch:
        h = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        a = QLabel(title)
        a.setWordWrap(True)
        col.addWidget(a)
        if text:
            col.addWidget(VK.note(text, "muted"))
        h.addLayout(col, 1)
        if tag:
            h.addWidget(Tag(tag))
        sw = Switch(on, title)
        sw.setEnabled(live)
        h.addWidget(sw)
        card.add(h)
        return sw

    def _event_page(self) -> QWidget:
        page = self.ev_page = VK.Page(tr("Empezar un evento"), tr("Tres cosas y a trabajar. Todo se puede cambiar durante el evento."))
        self.b_start = page.primary(tr("Empezar a recibir fotos"))
        self.b_start.setMinimumHeight(44)
        self.b_start.clicked.connect(self.start_event)
        self.ev_error = page.add(VK.note("", "warn"))
        self.ev_error.hide()
        row = QHBoxLayout()
        row.setSpacing(16)
        page.add(row)

        c = self._card(row, 1, tr("¿Dónde llegan las fotos?"))
        h = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setMinimumHeight(44)
        self.path.setPlaceholderText(tr("Elige la carpeta"))
        self.b_pick = VK.button(tr("Elegir…"), "ghost", "folder")
        self.b_pick.setMinimumHeight(44)
        self.b_pick.clicked.connect(self.pick_folder)
        h.addWidget(self.path, 1)
        h.addWidget(self.b_pick)
        c.add(h)
        self.checks = VK.note("", "muted")
        c.add(self.checks)
        self.name = QLineEdit()
        self.name.setMinimumHeight(40)
        self.name.setPlaceholderText(tr("Nombre del evento"))
        self.name.setAccessibleName(tr("Nombre del evento"))
        self.name.editingFinished.connect(self._renamed)
        c.add(self.name)
        o1 = Option(tr("Una carpeta donde la cámara o su programa dejan las fotos"),
                    tr("Por cable con el programa de la cámara, tarjeta con Wi-Fi o un FTP local: si llegan a la carpeta, valen"))
        o1.setChecked(True)
        o2 = Option(tr("Controlar la cámara desde PhootFlow"), tr("Sony primero"), tr("Próximamente"))
        o2.setEnabled(False)
        for o in (o1, o2):
            c.add(o)
        c.add(VK.note(tr("RAW + JPG gemelos = una foto. Nunca se mueve ni se borra nada."), "faint"))
        self.b_card = VK.button(tr("Copiar también desde una tarjeta…"), "ghost", "down")
        self.b_card.setMinimumHeight(44)
        self.b_card.setToolTip(tr("Copia a la carpeta del evento lo que haya y lo que vaya llegando. De la tarjeta no se borra nada"))
        self.b_card.clicked.connect(self.add_card)
        c.add(self.b_card)
        c.lay.addStretch(1)

        c = self._card(row, 2, tr("¿Con qué estilo?"))
        self.style_box = QVBoxLayout()
        self.style_box.setSpacing(6)
        c.add(self.style_box)
        self.style_group = QButtonGroup(self)
        c.add(VK.note(tr("Se cambia en cualquier momento; lo ya revelado se rehace solo, detrás de lo que llegue."), "muted"))
        b = VK.button(tr("Abrir «¿Cómo editar esta sesión?» ›"), "flat")
        b.setMinimumHeight(44)
        b.clicked.connect(self.open_setup)
        c.add(b)
        c.lay.addStretch(1)

        c = self._card(row, 3, tr("¿Qué pasa con cada foto?"))
        self._switch_row(c, tr("Revelar con el estilo al llegar"), tr("Primero una versión rápida; la definitiva, al cerrar el evento"),
                         True, live=False).setToolTip(tr("Siempre. Para parar un rato, «Pausar»"))
        self.sw_propose = self._switch_row(c, tr("Proponer descartar las movidas, repetidas y con ojos cerrados"),
                                           tr("Se marcan en la tira; decides tú. Nada se retira solo"), True)
        self.sw_propose.toggled.connect(self._propose_changed)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {T.LINE};")
        c.add(line)
        for text in (tr("¿Qué se publica?"), tr("Galería de invitados con QR")):
            h = QHBoxLayout()
            lab = QLabel(text)
            lab.setObjectName("faint")
            h.addWidget(lab, 1)
            h.addWidget(Tag(tr("SIN DECIDIR")))
            c.add(h)
        h = QHBoxLayout()
        lab = QLabel(tr("Pantalla del evento en el segundo monitor"))
        lab.setObjectName("faint")
        lab.setWordWrap(True)
        h.addWidget(lab, 1)
        h.addWidget(Tag(tr("PRÓXIMAMENTE"), T.MUTED, dashed=False))
        c.add(h)
        c.add(VK.note(tr("Ahora mismo no se publica nada: todo se queda en este equipo."), "muted"))
        c.lay.addStretch(1)
        return page

    def _fill_event(self) -> None:
        """Pone la página de acuerdo con lo elegido y con si hay un evento en marcha."""
        on = self.s is not None
        self.ev_page.set_title(tr("Evento en marcha") if on else tr("Empezar un evento"),
                               tr("Los cambios se aplican al momento.") if on
                               else tr("Tres cosas y a trabajar. Todo se puede cambiar durante el evento."))
        self.b_start.setText(tr("Volver al directo") if on else tr("Empezar a recibir fotos"))
        self.b_start.setEnabled(on or bool(self.folder))
        self.b_card.setVisible(on)
        self.path.setText(self.folder)
        self.path.setToolTip(self.folder)
        self.path.setCursorPosition(len(self.folder))              # lo que distingue una carpeta es el final
        chk = EV.check_folder(self.folder) if self.folder else None
        self.checks.setVisible(bool(chk))
        if chk:
            self.checks.setText("✓ " + tr("Se puede escribir") + "   ✓ " + tr("{n} libres").format(n=gb(chk["free"]))
                                if chk["ok"] else "✕ " + chk["why"])
            self.checks.setStyleSheet(f"color: {T.OK if chk['ok'] else T.DANGER};")
            if not on:
                self.b_start.setEnabled(chk["ok"])
        self._fill_styles()

    def _fill_styles(self) -> None:
        for b in self.style_group.buttons():
            self.style_group.removeButton(b)
        VK.clear_layout(self.style_box)
        rows: list[tuple[str, str, dict]] = []                  # (nombre, explicación, valores)
        last = next((e for e in EV.recent(self.cfg) if e.get("values") and not (self.folder and EV._same(e["folder"], self.folder))), None)
        for name, p in SP.all_presets(self.cfg).items():
            rows.append((name, SP.describe(p), {k: v for k, v in p.items() if not k.startswith("_")}))
        if last:
            rows.append((tr("El del último evento"), last.get("name", ""), last["values"]))
        if self.values and self.preset not in [r[0] for r in rows]:
            rows.insert(0, (self.preset or tr("Elegido a mano"), tr("Lo que has puesto en «¿Cómo editar esta sesión?»"), self.values))
        if not self.values:
            self.preset, self.values = rows[0][0], dict(EV.base_values(), **rows[0][2])
        for name, text, values in rows:
            o = Option(name, text if len(text) < 90 else text[:88].rsplit(" ", 1)[0] + "…")
            o.setToolTip(text)
            o.setChecked(name == self.preset)
            self.style_group.addButton(o)
            o.clicked.connect(lambda _=False, n=name, v=values: self.set_style(n, dict(EV.base_values(), **v)))
            self.style_box.addWidget(o)

    # ------------------------------------------------------------------ elegir
    def new_event(self) -> None:
        if self.s is not None and not self._ask(tr("¿Empezar otro evento?"), tr(
                "«{n}» deja de recibir fotos. No se pierde nada: se puede seguir donde estaba.").format(n=self.info["name"])):
            return
        self.stop_event()
        self.folder, self.values, self.preset = "", {}, ""
        self.name.clear()
        self._fill_event()
        self.frame.go("event")

    def pick_folder(self) -> None:
        d = self._choose_dir(tr("La carpeta donde llegan las fotos"), self.folder)
        if not d or (self.s is not None and EV._same(d, self.s.folder)):
            return
        if self.s is not None:
            if not self._ask(tr("¿Cambiar de carpeta?"), tr(
                    "Es otro evento: «{n}» deja de recibir fotos y se queda guardado como está.").format(n=self.info["name"])):
                return
            keep = self.values, self.preset
            self.stop_event()
            self.values, self.preset = keep
        self.folder = os.path.normpath(d)
        self.name.setText(EV.default_name(d))
        self._fill_event()

    def set_style(self, preset: str, values: dict) -> None:
        if (preset, values) == (self.preset, self.values):
            return
        self.preset, self.values = preset, values
        if self.s is not None:
            self.s.set_settings(EV.settings_from(values, self.cfg))
            for n in [n for n in self.s.notices if n["kind"] == "scene"]:
                self.s.ack(n["id"])
            self._save_info()
        self._fill_styles()

    def open_setup(self) -> None:
        """El panel de Events, con los valores de aquí: no toca lo que haya abierto en Events."""
        import session_setup_ui as SSUI
        out = os.path.join(self.folder, "Editadas") if self.folder else ""
        dlg = SSUI.SessionSetupDialog(_SetupHost(self, self.folder, out, dict(EV.base_values(), **self.values), self.preset), self.cfg)
        for b in dlg.findChildren(QPushButton):                 # abre los ajustes de Events: aquí no pinta nada
            if QPushButton.text(b).strip() == "Más ajustes":     # alguna tarjeta tapa `text` con su etiqueta
                b.hide()
        if self._exec(dlg) == QDialog.Accepted:
            self.set_style(dlg.preset_name or tr("Elegido a mano"), dlg.values())

    def _propose_changed(self, on: bool) -> None:
        if self.s is not None:
            self.s.set_propose(on)
            self._save_info()
            self._changed()

    def _renamed(self) -> None:
        if self.s is not None and self.name.text().strip():
            self._save_info()
            self.title.setText(self.info["name"])

    def add_card(self) -> None:
        d = self._choose_dir(tr("La tarjeta o carpeta de la que copiar"), "")
        if not d or self.s is None:
            return
        a, b = os.path.normcase(os.path.abspath(d)), os.path.normcase(self.s.folder)
        if a == b or b.startswith(a.rstrip("\\/") + os.sep) or a.startswith(b + os.sep):
            return self._warn(tr("Esa carpeta es la del evento, está dentro de ella o la contiene. Elige la de la tarjeta."))
        self.s.add_source(d)
        self.frame.go("now")

    # ------------------------------------------------------------------ empezar y parar
    def start_event(self) -> bool:
        if self.s is not None:
            self.frame.go("now")
            return True
        return self._open(self.folder, self.name.text().strip(), self.preset, self.values, self.sw_propose.isChecked())

    def resume_event(self, e: dict) -> bool:
        """Seguir un evento donde estaba, con su estilo."""
        if self.s is not None:
            if not self._ask(tr("¿Cambiar de evento?"), tr("«{n}» deja de recibir fotos. Se puede seguir donde estaba.").format(
                    n=self.info["name"])):
                return False
            self.stop_event()
        return self._open(e["folder"], e.get("name", ""), e.get("preset", ""), e.get("values") or {}, e.get("propose", True))

    def _open(self, folder: str, name: str, preset: str, values: dict, propose: bool) -> bool:
        self.ev_error.hide()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        s = None
        try:
            values = values or EV.base_values()
            s = L.LiveSession(folder, st=EV.settings_from(values, self.cfg), on_change=self.bridge.poke, **self._kw)
            s.propose = propose
            s.open()                                            # aquí, no en un hilo: los detectores se crean en el principal
        except (OSError, ST.InUse) as e:
            why = str(e) if isinstance(e, (ST.InUse, FileNotFoundError)) and not getattr(e, "errno", None) else (
                getattr(e, "strerror", "") or str(e))
            self.ev_error.setText(tr("No se ha podido empezar: {e}").format(e=why))
            self.ev_error.show()
            self.folder, self.values, self.preset = folder, values, preset
            self.name.setText(name or EV.default_name(folder))
            self._fill_event()
            self.frame.go("event")
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self.s, self.folder, self.values, self.preset = s, folder, values, preset
        self.name.setText(name or EV.default_name(folder))
        self.sw_propose.blockSignals(True)
        self.sw_propose.setChecked(propose)
        self.sw_propose.blockSignals(False)
        self._save_info()
        self.title.setText(self.info["name"])
        self.now.bind(s)
        self.frame.set_enabled("now", True)
        self.frame.nav.item(self.frame.keys().index("now")).setIcon(_dot_icon("eye"))
        self._fill_event()
        self._refresh_panel()
        s.start()
        self.frame.go("now")
        return True

    def _save_info(self) -> None:
        self.info = {"name": self.name.text().strip() or EV.default_name(self.folder), "preset": self.preset,
                     "values": self.values, "propose": self.sw_propose.isChecked()}
        self.s.style_label = self.preset
        self.s.store.put("meta", "event", self.info)
        try:
            self.s.store.flush()
            EV.remember(self.cfg, self.folder, self.info)
        except OSError as e:
            self._warn(tr("No se ha podido guardar el evento: {e}").format(e=e.strerror or e))

    def stop_event(self) -> None:
        """Deja de recibir y guarda. No entrega nada (eso es cerrar el evento)."""
        if self.s is None:
            return
        s, self.s = self.s, None
        s.on_change = None
        self.now.bind(None)
        QApplication.setOverrideCursor(Qt.WaitCursor)           # termina la foto que tenga a medias
        try:
            s.close()
        finally:
            QApplication.restoreOverrideCursor()
        self.title.setText("")
        self.frame.nav.item(self.frame.keys().index("now")).setIcon(I.icon("eye", 18))
        self.frame.set_enabled("now", False)
        self._fill_event()
        self._refresh_panel()

    # ------------------------------------------------------------------ puesta al día
    def _changed(self) -> None:
        self.bridge.taken()
        if self.s is None:
            return
        if self.frame.current() == "now" and self.isVisible():
            self.now.refresh()
        elif self.frame.current() == "panel":
            self._refresh_panel()

    def _page(self, key: str) -> None:
        if key == "panel":
            self._refresh_panel()
        elif key == "event":
            self._fill_event()
        elif key == "now":
            QTimer.singleShot(0, self, self.now.refresh)

    def open_studio(self, path: str) -> None:
        """Retocar en Studio con ida y vuelta: al guardar, el directo la vuelve a revelar con el retoque."""
        if self.host is None or not hasattr(self.host, "open_in"):
            return self._warn(tr("Desde aquí no se puede abrir Studio."))
        import studio_engine as SE
        ph = self.s.photos[os.path.basename(path)]
        style = ph.live_style or self.s.st.style                # lo mismo que hace la revisión de Events, con el estilo de aquí
        init = SE.from_style(SE.auto_settings(ph), style)
        if style.get("cube"):
            init.update(lut=style["cube"], lut_strength=int(100 * float(style.get("cube_strength", 1.0))))
        self.host.open_in("studio", path, SPACE.env, True, init=init)

    # ------------------------------------------------------------------ contrato con el Shell
    def save_now(self) -> None:
        """Al salir del espacio: el directo sigue recibiendo; lo decidido ya está guardado."""

    def shutdown(self) -> None:
        self.stop_event()

    # ------------------------------------------------------------------ diálogos (sustituibles en pruebas)
    def _choose_dir(self, title: str, start: str) -> str:
        return QFileDialog.getExistingDirectory(self, title, start)

    def _ask(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, APP, text)

    def _exec(self, dlg) -> int:
        return dlg.exec()
