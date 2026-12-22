"""Portal del cliente desde ENTITY HUB, antes de publicar (maqueta APROBADA Colab5 A + «Ver como…» de la B, D-256).

Una columna por papel con lo que **verá** y lo que **no verá**, con el motivo; «Qué cambiaría» a la derecha; «Ver
como…» enseña la carpeta tal cual la verá una persona; «Publicar el portal» solo al pulsarlo y con la confirmación de
siempre (qué sale, a quién y el aviso de Google). Todo lo que se ve sale de `collab_portal.view`, el mismo cálculo que
usa `portal.publish` para subir. Lo abre «Compartir portal» de la entidad en LIBRARY (`open_in(library_screen, ref)`).

`PortalView(hub, ref, drive_factory, on_back, on_edit)`: `drive_factory()` = el Drive (por defecto `drive.Drive`);
en pruebas, uno simulado, y `sync = True` publica sin hilo. `_ask` se sustituye en pruebas."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QMenu, QMessageBox, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

import collab_portal as CP
import collab_ui as CU
import settings_link as SL
import share_ui as SHU
import theme as T
import ui as UI

tr = SL.tr
_lbl, _btn = SHU._lbl, SHU._btn
COL_W = 290

QSS = f"""
QFrame#ptCol {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 12px; }}
QFrame#ptSide {{ border-left: 1px solid {T.LINE}; }}
QFrame#ptNote {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QFrame#ptThumb {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 8px; }}
QLabel#ptName {{ color: {T.WHITE}; font-size: 14px; font-weight: 700; }}
QLabel#ptSee {{ color: {T.OK}; font-size: 10.5px; font-weight: 700; letter-spacing: 1px; }}
QLabel#ptNot {{ color: {T.WARN}; font-size: 10.5px; font-weight: 700; letter-spacing: 1px; }}
QLabel#ptRow {{ color: {T.TEXT_STRONG}; font-size: 12.5px; }}
QPushButton#ptOpen {{ border: 0; background: transparent; color: {T.TEXT_STRONG}; font-size: 12.5px; padding: 1px 0;
    text-align: left; }}
QPushButton#ptOpen:hover {{ color: {T.WHITE}; }}
QLabel#ptN {{ color: {T.TEXT_SOFT}; font-size: 12px; font-weight: 600; }}
QPushButton#ccLink {{ border: 0; background: transparent; color: {T.ACCENT_HOVER}; font-size: 12px; font-weight: 600;
    padding: 0; text-align: left; }}
QScrollArea {{ background: transparent; border: 0; }}
QWidget#ccBody {{ background: transparent; }}
"""


class _Bridge(QObject):
    done = Signal(object)


class PortalView(QWidget):
    published = Signal(object)

    def __init__(self, hub, ref: str, drive_factory=None, on_back=None, on_edit=None, parent=None):
        super().__init__(parent)
        self.setObjectName("portalView")
        self.setStyleSheet(SHU.ASU.QSS + SHU.QSS + QSS)
        self.hub, self.ref = hub, ref
        self.drive_factory = drive_factory
        self.on_back, self.on_edit = on_back, on_edit
        self.sync = False
        self.busy = False
        self.as_who = ""                       # «Ver como…»: la persona elegida
        self.last_note = ""
        self.v: dict = {}
        self._bridge = _Bridge()
        self._bridge.done.connect(self._done)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.center = QWidget()
        QVBoxLayout(self.center).setContentsMargins(26, 16, 22, 16)
        root.addWidget(self.center, 1)
        root.addWidget(self._side())
        self.refresh()

    # -------------------------------------------------------------- derecha
    def _side(self) -> QWidget:
        f = QFrame()
        f.setObjectName("ptSide")
        f.setFixedWidth(270)
        v = QVBoxLayout(f)
        v.setContentsMargins(18, 20, 18, 16)
        v.setSpacing(8)
        v.addWidget(_lbl(tr("QUÉ CAMBIARÍA"), "shLbl"))
        v.addWidget(_lbl(tr("Nada sale hasta que confirmes."), "shTitle", True))
        self.changes_box = QVBoxLayout()
        self.changes_box.setSpacing(6)
        v.addLayout(self.changes_box)
        v.addSpacing(6)                         # los botones junto a lo que confirman (abajo los tapa la mascota)
        self.status_lb = _lbl("", "shMuted", True)
        v.addWidget(self.status_lb)
        self.b_as = _btn(tr("Ver como…"))         # uno debajo de otro: el texto entero, a cualquier ancho
        self.as_menu = QMenu(self.b_as)
        self.b_as.setMenu(self.as_menu)
        v.addWidget(self.b_as)
        self.b_publish = _btn(tr("Publicar el portal"), "shPrimary")
        self.b_publish.clicked.connect(self.publish)
        v.addWidget(self.b_publish)
        v.addStretch(1)
        return f

    # -------------------------------------------------------------- datos
    def refresh(self) -> None:
        self.v = CP.view(self.hub, self.ref)
        CU._clear(self.changes_box)
        for c in self.v["changes"]:
            self.changes_box.addWidget(_lbl("· " + c, "shMuted", True))
        self.as_menu.clear()
        self.as_menu.addAction(tr("Todos los papeles"), lambda: self.see_as(""))
        for p in CP.people(self.v):
            self.as_menu.addAction(f"{p['name']} · {p['group']}", lambda pid=p["id"]: self.see_as(pid))
        self.b_publish.setEnabled(bool(self.v["groups"]) and self.v["enabled"] and not self.busy)
        if not self.v["enabled"]:
            self.status_lb.setText(tr("El portal de esta entidad está desactivado: actívalo en «Cambiar lo que ve…»."))
        elif not self.v["groups"]:
            self.status_lb.setText(tr("Nadie entra todavía: añade personas con correo y qué pueden ver."))
        self._paint()

    def see_as(self, principal: str) -> None:
        self.as_who = principal
        self._paint()

    # -------------------------------------------------------------- centro
    def _paint(self) -> None:
        v = self.center.layout()
        CU._clear(v)
        top = QHBoxLayout()
        back = QPushButton(tr("‹ Volver"))
        back.setObjectName("ccLink")
        back.setCursor(Qt.PointingHandCursor)
        back.clicked.connect(lambda: self.on_back() if self.on_back else None)
        top.addWidget(back)
        top.addStretch(1)
        v.addLayout(top)
        h = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(_lbl(tr("Portal de {t} · antes de publicar").format(t=self.v["title"]), "shH1", True))
        col.addWidget(_lbl(tr("Qué ve cada papel. Lo que sale es una lista cerrada: lo que añadas después no entra "
                              "solo."), "shMuted", True))
        h.addLayout(col, 1)
        pill = _lbl(tr("Publicado") if self.v["published"] else tr("Sin publicar"), "shPill")
        c = T.OK if self.v["published"] else T.TEXT_SOFT
        pill.setStyleSheet(f"color: {c}; background: {CU._alpha(c, 38)}; border-radius: 9px; padding: 2px 9px; "
                           f"font-size: 11px; font-weight: 600;")
        h.addWidget(pill, 0, Qt.AlignTop)
        v.addLayout(h)
        note = QFrame()
        note.setObjectName("ptNote")
        nh = QHBoxLayout(note)
        nh.setContentsMargins(12, 8, 12, 8)
        nh.addWidget(_lbl(tr("Con Drive: una carpeta por papel en tu Drive, compartida por correo con cada persona. "
                             "Dentro no hay navegación ni permisos por área. El portal con navegación, por persona y "
                             "con su apariencia, más adelante con PhootFlow Cloud."), "shMuted", True), 1)
        v.addWidget(note)
        if self.as_who:
            self._paint_as(v)
        else:
            self._paint_roles(v)

    def _paint_roles(self, v) -> None:
        sc = QScrollArea()                      # los papeles bajan de línea: nunca hay que desplazarse a un lado
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setMinimumWidth(COL_W + 4)
        body = QWidget()
        body.setObjectName("ccBody")
        row = UI.FlowLayout(body, 14)
        for g in self.v["groups"]:
            row.addWidget(self._column(g))
        if not self.v["groups"]:
            row.addWidget(_lbl(tr("Nadie entra todavía en el portal."), "shMuted"))
        sc.setWidget(body)
        self.roles_body = body
        v.addWidget(sc, 1)
        prof = self.v["profile"] or tr("Media (la de siempre)")
        v.addWidget(_lbl(tr("Protección: {p} · copias reducidas con marca · {c}").format(
            p=prof, c=tr("caducidad a mano: se avisa, no se cierra sola")), "shMuted", True))

    def _column(self, g: CP.Group) -> QFrame:
        f = QFrame()
        f.setObjectName("ptCol")
        f.setFixedWidth(COL_W)
        v = QVBoxLayout(f)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(6)
        h = QHBoxLayout()
        h.addWidget(_lbl(g.name, "ptName", True), 1)
        for p in g.people[:4]:
            h.addWidget(CU._avatar(p["name"]))
        v.addLayout(h)
        v.addWidget(_lbl(tr("Puede comentar") if g.comment else tr("Solo ver"), "shMuted"))
        v.addWidget(_lbl(tr("VERÁ"), "ptSee"))
        for what, n, ids in g.see:
            v.addWidget(self._see_row(what, ids))
        if not g.see:
            v.addWidget(_lbl(tr("Nada"), "shMuted"))
        v.addWidget(_lbl(tr("NO VERÁ"), "ptNot"))
        for what, n, why in g.not_see:
            v.addLayout(self._row(what, n, why))
        if not g.not_see:
            v.addWidget(_lbl(tr("Nada se le oculta"), "shMuted"))
        b = QPushButton(tr("Cambiar lo que ve…"))
        b.setObjectName("ccLink")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda: self.on_edit() if self.on_edit else None)
        v.addWidget(b)
        return f

    def _see_row(self, what: str, ids) -> QWidget:
        """«Elegidos a mano · 6 fotos ▸»: clic = la lista de lo que verá."""
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        b = QPushButton(f"{what} · {CP.count_text(self.v, ids)}  ▸")
        b.setObjectName("ptOpen")
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip(tr("Ver la lista"))
        names = sorted(self.v["names"].get(i, i) for i in ids)
        lst = _lbl("\n".join(names[:40]) + (tr("\n… y {n} más").format(n=len(names) - 40) if len(names) > 40 else ""),
                   "shMuted", True)
        lst.hide()

        def toggle():
            lst.setVisible(not lst.isVisible())
            b.setText(b.text()[:-1] + ("▾" if lst.isVisible() else "▸"))
        b.clicked.connect(toggle)
        v.addWidget(b)
        v.addWidget(lst)
        w.lst = lst
        w.btn = b
        return w

    @staticmethod
    def _row(what: str, n: int, why: str = "") -> QHBoxLayout:
        h = QHBoxLayout()
        h.addWidget(_lbl(what + (f" · {why}" if why else ""), "ptRow", True), 1)
        h.addWidget(_lbl(str(n), "ptN"), 0, Qt.AlignTop)
        return h

    def _paint_as(self, v) -> None:
        g = CP.as_person(self.v, self.as_who)
        p = next((x for x in CP.people(self.v) if x["id"] == self.as_who), None)
        h = QHBoxLayout()
        h.addWidget(CU._avatar(p["name"] if p else "?"))
        col = QVBoxLayout()
        col.addWidget(_lbl(tr("Ver como {w}").format(w=p["name"] if p else "?"), "shTitle"))
        col.addWidget(_lbl(g.name if g else tr("No entra en el portal"), "shMuted"))
        h.addLayout(col, 1)
        back = _btn(tr("Volver a los papeles"))
        back.clicked.connect(lambda: self.see_as(""))
        h.addWidget(back)
        v.addLayout(h)
        if g is None:
            v.addStretch(1)
            return
        v.addWidget(_lbl(tr("Verá {n}, en copias reducidas con marca. {c}").format(
            n=CP.count_text(self.v, g.items), c=tr("Puede comentar.") if g.comment else tr("Solo ver.")), "shMuted", True))
        for what, n, why in g.not_see:
            v.addWidget(_lbl(tr("No verá: {w} ({n}) · {y}").format(w=what, n=n, y=why), "shMuted", True))
        v.addWidget(_lbl(tr("Así lo verá en su Drive («Compartido conmigo › {g}»). No puede pasar a otras carpetas.")
                         .format(g=g.name), "shMuted", True))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        body = QWidget()
        body.setObjectName("ccBody")
        grid = QGridLayout(body)
        grid.setSpacing(10)
        for i, aid in enumerate(g.items[:60]):
            grid.addWidget(self._thumb(aid), i // 5, i % 5)
        sc.setWidget(body)
        v.addWidget(sc, 1)
        if len(g.items) > 60:
            v.addWidget(_lbl(tr("… y {n} más").format(n=len(g.items) - 60), "shMuted"))

    def _thumb(self, aid: str) -> QFrame:
        f = QFrame()
        f.setObjectName("ptThumb")
        f.setFixedSize(150, 130)
        v = QVBoxLayout(f)
        v.setContentsMargins(6, 6, 6, 6)
        img = _lbl("", "")
        img.setAlignment(Qt.AlignCenter)
        a = self.hub.cat.asset(aid) if hasattr(self.hub.cat, "asset") else None
        path = (a or {}).get("path") or ""
        pm = QPixmap(path) if path and os.path.isfile(path) else QPixmap()
        if not pm.isNull():
            img.setPixmap(pm.scaled(136, 90, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            img.setText(os.path.splitext(path)[1].upper().lstrip(".") or "·")
        v.addWidget(img, 1)
        v.addWidget(_lbl(self.v["title"].upper()[:22], "shLbl"))
        return f

    # -------------------------------------------------------------- publicar
    def _ask(self, title: str, text: str) -> bool:          # se sustituye en pruebas
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def _drive(self):
        if self.drive_factory is not None:
            return self.drive_factory()
        try:
            import drive as D
            return D.Drive(self.hub.cfg)
        except Exception:  # noqa: BLE001
            return None

    def publish(self) -> None:
        """Solo al pulsarlo y con la confirmación de siempre: qué sale, a quién y el aviso de Google."""
        if self.busy or not self.v.get("groups"):
            return
        text = "\n".join(["· " + c for c in self.v["changes"]] + ["", self.v["notice"], "",
                                                                 tr("¿Publicar el portal?")])
        if not self._ask(tr("Publicar el portal"), text):
            return
        drive = self._drive()
        if drive is None or (hasattr(drive, "connected") and not drive.connected()):
            self.say(tr("Conecta Google Drive para publicar el portal (Ajustes › Almacenamiento y nube)."))
            return
        self.busy = True
        self.b_publish.setEnabled(False)
        self.say(tr("Publicando…"))

        def run():
            from collab.transport import portal as PT
            try:
                out = PT.publish(drive, self.hub, self.ref)
            except Exception as e:  # noqa: BLE001 - PortalBlocked y fallos de Drive: se dicen
                out = {"error": str(e)}
            self._bridge.done.emit(out)
        if self.sync:
            run()
        else:
            threading.Thread(target=run, daemon=True).start()

    def _done(self, out: dict) -> None:
        self.busy = False
        if out.get("error"):
            self.say(tr("No se ha publicado: {e}").format(e=out["error"]))
        else:
            self.say(tr("Publicado: {u} archivos subidos, {s} personas con acceso.").format(
                u=out.get("uploaded", 0) + out.get("updated", 0), s=out.get("shared", 0)))
            self.published.emit(out)
        self.refresh()

    def say(self, text: str) -> None:
        self.last_note = text
        self.status_lb.setText(text)


def open_in(screen, ref: str) -> PortalView:
    """Desde «Compartir portal» de LIBRARY: el portal en la pila de la pantalla, con «Volver» a la entidad."""
    view = PortalView(screen.hub, ref, on_back=lambda: _back(screen, view),
                      on_edit=lambda: _edit(screen, view, ref))
    panel = getattr(getattr(screen, "scr", None), "panel", None)
    if panel is not None:                       # «Archivo elegido» no sirve aquí: su sitio, para el portal
        view.hid_panel = panel.isVisible()
        panel.hide()
    screen.stack.addWidget(view)
    screen.stack.setCurrentWidget(view)
    return view


def _back(screen, view) -> None:
    screen.stack.removeWidget(view)
    panel = getattr(getattr(screen, "scr", None), "panel", None)
    if panel is not None and getattr(view, "hid_panel", False):
        panel.show()
    view.deleteLater()
    board = getattr(screen, "board", None)
    if board is not None:
        screen.stack.setCurrentWidget(board)


def _edit(screen, view, ref: str) -> None:
    """«Cambiar lo que ve…»: el área de colaboración de la entidad (miembros, alcance y portal)."""
    _back(screen, view)
    area = next((a["id"] for a in screen.hub.areas(ref) if a["kind"] == "collaboration"), None)
    if area and hasattr(screen, "show_area"):
        screen.show_area(area)
