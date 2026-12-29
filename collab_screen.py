"""Colaboración como pantalla del Shell (maquetas APROBADAS Colab3 A, Colab1 y Colab2; D-256).

A la izquierda: Resumen (Te toca · Esperas a otros), las secciones (Bandeja, Revisiones), «Clientes» (de LIBRARY,
solo lo confirmado, `collab_clients`; sin cliente va en «Sin cliente», y desde ahí se le pone uno: nada se deduce
solo), «Por trabajo» como segunda forma de agrupar y «Enlaces compartidos ›» (los enlaces siguen allí: caducidad, marca y quitar el acceso no se repiten aquí). En el
centro, la sección elegida. Los datos salen de `collab_overview` (sin Qt) y de los motores de `collab/`; sin
`colab.db` no se crea nada y se dice qué hacer.

`show(shell, section)` la pone en la zona de trabajo con su pestaña («collab», por `shell.tab_handlers`); la abre
«Ver todo ›» del panel de Colaboración. Sin Shell, `CollabScreen` vale suelta (pruebas, capturas)."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu,
                               QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import collab_overview as CO
import collab_ui as CU
import settings_link as SL
import share_ui as SHU
import theme as T
from textos import claro

tr = SL.tr
_lbl, _btn = SHU._lbl, SHU._btn

QSS = f"""
QFrame#ccCard {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QFrame#ccCard:hover {{ border-color: {T.EDGE_HOVER}; }}
QFrame#ccCol {{ background: transparent; border: 0; }}
QLabel#ccTitle {{ color: {T.TEXT_STRONG}; font-size: 13px; font-weight: 600; }}
QLabel#ccCtx {{ color: {T.MUTED}; font-size: 11.5px; }}
QLabel#ccWhen {{ color: {T.FAINT}; font-size: 11px; }}
QLabel#ccHead {{ color: {T.TEXT_STRONG}; font-size: 14px; font-weight: 700; }}
QLabel#ccCount {{ color: {T.WHITE}; background: {T.ACCENT_FILL}; border-radius: 9px; padding: 1px 7px; font-size: 11px;
    font-weight: 700; }}
QLabel#ccCount[soft="true"] {{ background: {T.SURFACE_3}; color: {T.TEXT_SOFT}; }}
QLabel#ccUnv {{ color: {T.WARN}; font-size: 11px; }}
QPushButton#ccLink {{ border: 0; background: transparent; color: {T.ACCENT_HOVER}; font-size: 12px; font-weight: 600;
    padding: 0; text-align: left; }}
QPushButton#ccLink:hover {{ color: {T.lit()}; }}
QPushButton#ccNavN {{ border: 0; border-radius: 8px; padding: 7px 10px; text-align: left; color: {T.TEXT_SOFT}; }}
QPushButton#ccNavN:checked {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
QPushButton#ccNavN:hover {{ color: {T.lit()}; }}
QScrollArea {{ background: transparent; border: 0; }}
QWidget#ccBody {{ background: transparent; }}
QPushButton#ibChip {{ min-height: 24px; padding: 0 10px; border-radius: 12px; border: 1px solid {T.EDGE};
    background: transparent; color: {T.TEXT_SOFT}; font-size: 11.5px; }}
QPushButton#ibChip:checked {{ border-color: {T.ACCENT}; color: {T.lit()}; background: {T.SURFACE_3}; }}
"""


def _count(n: int, soft: bool = False) -> QLabel:
    lb = _lbl(str(n), "ccCount")
    lb.setProperty("soft", soft)
    return lb


NO_CLIENT = "-"


class Card(QFrame):
    """Una tarjeta de «Te toca» o «Esperas a otros»."""

    def __init__(self, card: CO.Card, screen: "CollabScreen"):
        super().__init__()
        self.setObjectName("ccCard")
        self.card = card
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(6)
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(CU._avatar(card.who), 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(1)
        t = _lbl(card.title, "ccTitle", True)
        col.addWidget(t)
        col.addWidget(_lbl(card.context, "ccCtx", True))
        if card.unverified:
            col.addWidget(_lbl(tr("{w} · desde Drive, sin verificar").format(w=card.who), "ccUnv", True))
        h.addLayout(col, 1)
        h.addWidget(_lbl(CO.ago(card.at), "ccWhen"), 0, Qt.AlignTop)
        v.addLayout(h)
        b = QHBoxLayout()
        b.setSpacing(8)
        self.primary = _btn(card.action)
        self.primary.clicked.connect(lambda: screen.act(card))
        b.addWidget(self.primary)
        if card.module:
            o = QPushButton(tr("Abrir en {m}").format(m=card.module))
            o.setObjectName("ccLink")
            o.setCursor(Qt.PointingHandCursor)
            o.clicked.connect(lambda: screen.open_card(card))
            b.addWidget(o)
        if screen.client == NO_CLIENT and not card.client and any(card.paths):
            pc = QPushButton(tr("Ponerle cliente…"))
            pc.setObjectName("ccLink")
            pc.setCursor(Qt.PointingHandCursor)
            pc.clicked.connect(lambda: screen.client_menu(card, pc))
            b.addWidget(pc)
        b.addStretch(1)
        if card.link_url:
            lk = QPushButton("🔗")
            lk.setObjectName("ccLink")
            lk.setToolTip(tr("Su ficha en «Enlaces compartidos»"))
            lk.setCursor(Qt.PointingHandCursor)
            lk.clicked.connect(screen.open_links)
            b.addWidget(lk)
        v.addLayout(b)


class CollabScreen(QWidget):
    titleChanged = Signal(str)

    def __init__(self, cfg_dir: str, shell=None, drive_factory=None, parent=None):
        super().__init__(parent)
        self.setObjectName("collabScreen")
        self.setStyleSheet(SHU.ASU.QSS + SHU.QSS + QSS)
        self.cfg = cfg_dir
        self.shell = shell
        self.section = "summary"
        self.group = ""
        self.client = ""                       # ref del cliente, NO_CLIENT o «» (todos)
        self.data: dict = {"mine": [], "theirs": [], "groups": [], "links": 0, "clients": [], "no_client": 0}
        self.copied = ""                       # el último recordatorio copiado (pruebas)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._nav())
        self.pages = QStackedWidget()
        self.page_of: dict[str, QWidget] = {}
        self._add_page("summary", self._summary())
        import collab_inbox_ui as CIU
        self.inbox = CIU.InboxPage(cfg_dir, self, drive_factory)
        self.add_section("inbox", tr("Bandeja"), self.inbox)
        import collab_reviews_ui as CRU
        self.reviews = CRU.ReviewsPage(cfg_dir, self)
        self.add_section("reviews", tr("Revisiones"), self.reviews)
        root.addWidget(self.pages, 1)
        self.refresh()

    # -------------------------------------------------------------- izquierda
    def _nav(self) -> QWidget:
        f = QFrame()
        f.setObjectName("shSide")
        f.setFixedWidth(248)
        f.setStyleSheet(f"QFrame#shSide {{ border-right: 1px solid {T.LINE}; }}")
        v = QVBoxLayout(f)
        v.setContentsMargins(12, 16, 12, 14)
        v.setSpacing(3)
        v.addWidget(_lbl(tr("COLABORACIÓN"), "shLbl"))
        self.nav_group = QButtonGroup(self)
        self.nav: dict[str, QPushButton] = {}
        self.nav_n: dict[str, QLabel] = {}
        self.nav_box = v
        for key, text in (("summary", tr("Resumen")),):
            self._nav_button(key, text)
        self.sections_at = v.count()
        v.addSpacing(10)
        v.addWidget(_lbl(tr("CLIENTES"), "shLbl"))
        self.clients_box = QVBoxLayout()
        self.clients_box.setSpacing(2)
        v.addLayout(self.clients_box)
        v.addSpacing(10)
        v.addWidget(_lbl(tr("POR TRABAJO"), "shLbl"))
        self.groups_box = QVBoxLayout()
        self.groups_box.setSpacing(2)
        v.addLayout(self.groups_box)
        v.addSpacing(10)
        self.links_btn = QPushButton(tr("Enlaces compartidos ›"))
        self.links_btn.setObjectName("shNav")
        self.links_btn.setCursor(Qt.PointingHandCursor)
        self.links_btn.clicked.connect(self.open_links)
        v.addWidget(self.links_btn)
        v.addWidget(_lbl(tr("Caducidad, marca y quitar el acceso, allí. Aquí, solo lo que espera respuesta."),
                         "shMuted", True))
        v.addStretch(1)
        v.addWidget(_lbl(tr("Equipos, tiempo real y «compartido contigo»: más adelante, con PhootFlow Cloud."),
                         "shMuted", True))
        return f

    def _nav_button(self, key: str, text: str, at: int | None = None) -> None:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        b = QPushButton(text)
        b.setObjectName("shNav")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, k=key: self.go(k))
        self.nav_group.addButton(b)
        h.addWidget(b, 1)
        n = _count(0, soft=True)
        n.hide()
        h.addWidget(n)
        self.nav[key], self.nav_n[key] = b, n
        if at is None:
            self.nav_box.addWidget(row)
        else:
            self.nav_box.insertWidget(at, row)

    def add_section(self, key: str, text: str, page: QWidget) -> None:
        """Una sección más (bandeja, revisiones): botón en la izquierda y su página."""
        self._nav_button(key, text, self.sections_at)
        self.sections_at += 1
        self._add_page(key, page)

    def _add_page(self, key: str, w: QWidget) -> None:
        self.page_of[key] = w
        self.pages.addWidget(w)

    # -------------------------------------------------------------- resumen
    def _summary(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(26, 18, 26, 18)
        v.setSpacing(12)
        h = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(_lbl(tr("Colaboración"), "shH1"))
        self.sub = _lbl(tr("Qué espera respuesta, y de quién. Sin cuentas: todo va por tu Drive."), "shMuted")
        col.addWidget(self.sub)
        h.addLayout(col, 1)
        self.search = QLineEdit()
        self.search.setObjectName("shField")
        self.search.setPlaceholderText(tr("Buscar…"))
        self.search.setFixedWidth(240)
        self.search.textChanged.connect(lambda *_: self._fill())
        h.addWidget(self.search)
        v.addLayout(h)
        self.empty = _lbl("", "shMuted", True)
        v.addWidget(self.empty)
        cols = QHBoxLayout()
        cols.setSpacing(18)
        self.col = {}
        for side, title, sub in (("mine", tr("Te toca"), tr("lo que te han devuelto")),
                                 ("theirs", tr("Esperas a otros"), tr("lo que has enviado y aún no contestan"))):
            box = QFrame()
            box.setObjectName("ccCol")
            bv = QVBoxLayout(box)
            bv.setContentsMargins(0, 0, 0, 0)
            bv.setSpacing(8)
            hh = QHBoxLayout()
            hh.addWidget(_lbl(title, "ccHead"))
            hh.addWidget(_lbl(sub, "ccCtx"))
            hh.addStretch(1)
            n = _count(0, soft=side == "theirs")
            hh.addWidget(n)
            bv.addLayout(hh)
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            body = QWidget()
            body.setObjectName("ccBody")
            lay = QVBoxLayout(body)
            lay.setContentsMargins(0, 0, 4, 0)
            lay.setSpacing(8)
            lay.addStretch(1)
            sc.setWidget(body)
            bv.addWidget(sc, 1)
            cols.addWidget(box, 1)
            self.col[side] = (n, lay)
        v.addLayout(cols, 1)
        return w

    # -------------------------------------------------------------- datos
    def title(self) -> str:
        return tr("Colaboración")

    def refresh(self) -> None:
        self.data = CO.overview(self.cfg)
        n_mine, n_theirs = len(self.data["mine"]), len(self.data["theirs"])
        self._set_n("summary", n_mine)
        while self.groups_box.count():
            it = self.groups_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for name, n in self.data["groups"][:12]:
            self.groups_box.addWidget(self._filter_row(name, n, name == self.group,
                                                       lambda _=False, g=name: self.set_group(g)))
        while self.clients_box.count():
            it = self.clients_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for ref, name, n in self.data.get("clients") or []:
            self.clients_box.addWidget(self._filter_row(name, n, ref == self.client,
                                                        lambda _=False, r=ref: self.set_client(r)))
        if self.data.get("no_client"):
            self.clients_box.addWidget(self._filter_row(tr("Sin cliente"), self.data["no_client"],
                                                        self.client == NO_CLIENT,
                                                        lambda _=False: self.set_client(NO_CLIENT)))
        if not self.data.get("clients") and not self.data.get("no_client"):
            self.clients_box.addWidget(_lbl(tr("Nada pendiente."), "shMuted"))
        self.links_btn.setText(tr("Enlaces compartidos · {n} ›").format(n=self.data["links"]) if self.data["links"]
                               else tr("Enlaces compartidos ›"))
        self._fill()
        for page in self.page_of.values():
            if page is not self.page_of["summary"] and hasattr(page, "refresh"):
                page.refresh()
        self.go(self.section)
        _ = n_theirs

    def _filter_row(self, name: str, n: int, checked: bool, fn) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        import collab_reviews_ui as CRU
        b = CRU.RowButton(name)                 # puntos suspensivos y el nombre entero al pasar el ratón
        b.setObjectName("ccNavN")
        b.setCheckable(True)
        b.setChecked(checked)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(fn)
        h.addWidget(b, 1)
        h.addWidget(_count(n, soft=True))
        return row

    def _set_n(self, key: str, n: int) -> None:
        lb = self.nav_n.get(key)
        if lb is not None:
            lb.setText(str(n))
            lb.setVisible(n > 0)

    def visible_cards(self, side: str) -> list[CO.Card]:
        text = self.search.text()
        return [c for c in self.data[side] if c.matches(text) and (not self.group or c.group == self.group)
                and (not self.client or c.client == ("" if self.client == NO_CLIENT else self.client))]

    def _fill(self) -> None:
        total = 0
        for side, (n, lay) in self.col.items():
            while lay.count() > 1:
                it = lay.takeAt(0)
                if it.widget():
                    it.widget().deleteLater()
            cards = self.visible_cards(side)
            total += len(cards)
            n.setText(str(len(cards)))
            for c in cards:
                lay.insertWidget(lay.count() - 1, Card(c, self))
            if not cards:
                lay.insertWidget(0, _lbl(tr("Nada por aquí.") if side == "mine" else
                                         tr("Nadie tiene nada tuyo pendiente."), "shMuted", True))
        if not CO.exists(self.cfg):
            self.empty.setText(tr("Aún no compartes nada desde PhootFlow. Se comparte desde Flow (galería o revisión), "
                                  "la entrega de Events o «Proponer al cliente» del historial."))
        elif self.client == NO_CLIENT and total:
            self.empty.setText(tr("Trabajos sin cliente en LIBRARY: «Ponerle cliente…» lo deja apuntado en sus "
                                  "archivos. PhootFlow no lo adivina."))
        elif not total and (self.search.text() or self.group or self.client):
            self.empty.setText(tr("Nada coincide con lo que buscas."))
        else:
            self.empty.setText("")
        self.empty.setVisible(bool(self.empty.text()))

    def set_group(self, name: str) -> None:
        self.group = "" if self.group == name else name
        self.go("summary")
        self.refresh()

    def set_client(self, ref: str) -> None:
        self.client = "" if self.client == ref else ref
        self.go("summary")
        self.refresh()

    def client_menu(self, card: CO.Card, anchor: QWidget | None = None) -> None:
        """«Ponerle cliente…»: uno de LIBRARY o uno nuevo. Se apunta, confirmado, en los archivos del trabajo."""
        import collab_clients as CC
        cat = CC.open_catalog(self.cfg)
        try:
            known = CC.clients(cat)
        finally:
            if cat is not None:
                cat.close()
        m = QMenu(self)
        for e in known:
            m.addAction(e["name"], lambda r=e["ref"]: self.set_card_client(card, r))
        if known:
            m.addSeparator()
        m.addAction(tr("Nuevo cliente…"), lambda: self.set_card_client(card, "", self._ask_name()))
        m.popup((anchor or self).mapToGlobal((anchor or self).rect().bottomLeft()))
        self._menu = m

    def _ask_name(self) -> str:                             # se sustituye en pruebas
        name, ok = QInputDialog.getText(self, tr("Nuevo cliente"), tr("Nombre del cliente o la empresa:"))
        return name.strip() if ok else ""

    def set_card_client(self, card: CO.Card, ref: str = "", new_name: str = "") -> None:
        import collab_clients as CC
        if not ref and not new_name:
            return
        try:
            CC.assign(self.cfg, card.paths, ref, new_name)
        except Exception as e:  # noqa: BLE001 - se dice
            self.sub.setText(claro(e))
            return
        self.sub.setText(tr("Cliente apuntado en LIBRARY para «{t}».").format(t=card.group or card.title))
        self.refresh()

    def go(self, section: str, **kw) -> None:
        if section not in self.page_of:
            section = "summary"
        self.section = section
        page = self.page_of[section]
        if kw and hasattr(page, "focus_on"):
            page.focus_on(**kw)
        self.pages.setCurrentWidget(page)
        for k, b in self.nav.items():
            b.setChecked(k == section)
        self.titleChanged.emit(self.title())

    # -------------------------------------------------------------- acciones
    def act(self, card: CO.Card) -> None:
        if card.action == tr("Copiar recordatorio"):
            self.copied = CO.reminder(card)
            QGuiApplication.clipboard().setText(self.copied)
            self.sub.setText(tr("Recordatorio copiado: pégalo en tu correo o mensaje. PhootFlow no envía nada."))
            return
        sec = card.target.get("section", "summary")
        kw = {k: v for k, v in card.target.items() if k != "section"}
        self.go(sec, **kw)

    def open_card(self, card: CO.Card) -> None:
        sh = self.shell
        if sh is None:
            return
        env = card.module.lower()
        if card.path and os.path.exists(card.path) and hasattr(sh, "open_in"):
            try:
                sh.open_in(None, card.path, "collab", False)
                return
            except Exception:  # noqa: BLE001 - si no se puede abrir el archivo, al menos el módulo
                pass
        if hasattr(sh, "switch"):
            sh.switch(env)

    def open_links(self) -> None:
        SL.open_links()


def show(shell, section: str = "summary", **kw) -> bool:
    """La pantalla en la zona de trabajo del Shell (pestaña «collab», ningún módulo marcado)."""
    scr = getattr(shell, "collab_screen", None)
    if scr is None:
        try:
            import library_ui as LU
            scr = CollabScreen(LU._cfg_dir(shell), shell)
        except Exception:
            import traceback
            traceback.print_exc()
            return False
        shell.collab_screen = scr
        shell.stack.addWidget(scr)
        handlers = getattr(shell, "tab_handlers", None)
        if handlers is None:
            handlers = shell.tab_handlers = {}
        handlers["collab"] = lambda: show(shell)
    else:
        scr.refresh()
    shell.stack.setCurrentWidget(scr)
    if hasattr(shell, "env_group"):
        shell.env_group.setExclusive(False)
        for b in shell.env_btn.values():
            b.setChecked(False)
        shell.env_group.setExclusive(True)
    if hasattr(shell, "rail"):
        shell.rail.set_library_active(False)
    if hasattr(shell, "tabs"):
        shell.tabs.show_screen("collab", scr.title(), SHU.icon("link", 16, "#FF6BB0"))
    scr.go(section, **kw)
    return True
