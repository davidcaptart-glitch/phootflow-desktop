"""SPORTS STUDIO: «Buscar fotos» (maqueta aprobada D-317, SportsBuscar). Las fotos de un deportista en todos los
partidos del club, sobre `sports.finder` y el kit común (`workspaces.view_kit`); colores solo de `theme`.

- Izquierda: deportistas (nombre o dorsal, equipo), con sus fotos confirmadas y las que esperan (en ámbar) y la frase
  de su permiso. Arriba, el club: el abierto, otro guardado o «Todos los clubes» en **solo lectura** (cada uno sigue
  en su `.pfsports`; nada se mezcla y no se puede confirmar ni copiar).
- Derecha: su ficha (dorsal, menor, frase de `finder.consent_phrase`) y las fotos agrupadas por partido, categoría o
  equipo (`finder.group_hits`); Todas · Confirmadas · Por confirmar, «Añadir las de su equipo», temporada.
  Una sugerida se confirma o rechaza en la miniatura; clic derecho = «Esta foto es de…».
- «Por confirmar»: de una en una («¿Es X?», el motivo de la propuesta, Sí · No · Es otra persona · Saltar; deshacer).
  Dónde estaba el dorsal depende del lector, que es opcional y se descarga desde Clasificar.
- «Copiar sus fotos…»: `finder.export_plan` antes de copiar (cuántas se copian, cuáles faltan por exportar en
  EVENTS, las por confirmar no van) y carpetas club / categoría / deportista / partido a elegir. Sin permiso de
  imagen, el aviso con lo que dice `can_export` y nada se copia.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QSizePolicy, QStyle, QStyledItemDelegate, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QProgressDialog, QPushButton,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget)

import icons as I
import sports.assign as SA
import sports.finder as F
import sports.model as SM
import theme as T
from sports.store import STORE
from textos import claro
from workspaces import cards as WC, view_kit as VK

ALL_CLUBS = "*"
TILE_W, TILE_H = 262, 176
FILTERS = (("all", "Todas"), ("confirmed", "Confirmadas"), ("suggested", "Por confirmar"))
ROW = Qt.UserRole + 1
# color del punto del permiso (D-317): verde publicable, azul entrega privada, ámbar pendiente, rojo sin permiso
STATE_COLOR = {"ok": T.OK, "private": T.TECH, "pending": T.WARN, "tutor": T.WARN, "no": T.DANGER}


class AthleteDelegate(QStyledItemDelegate):
    """Fila de la lista: dorsal, nombre, «equipo · n fotos» con el «+n» por confirmar en ámbar y el punto del permiso
    con su color."""

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), max(62, 3 * (option.fontMetrics.height() + 1) + 12))   # las tres líneas enteras

    def paint(self, p, option, index):
        d = index.data(ROW) or {}
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = option.rect
        if option.state & QStyle.State_Selected:
            p.fillRect(r, QColor(T.SURFACE_3))
        elif option.state & QStyle.State_MouseOver:
            p.fillRect(r, QColor(T.SURFACE_2))
        icon = index.data(Qt.DecorationRole)
        if icon is not None:
            icon.paint(p, r.x() + 10, r.y() + 16, 30, 30)
        x = r.x() + 50
        fm = p.fontMetrics()
        y = r.y() + 6 + fm.ascent()
        f = QFont(option.font)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(x, y, d.get("name", ""))
        p.setFont(option.font)
        y += fm.height() + 1
        p.setPen(QColor(T.MUTED))
        p.drawText(x, y, d.get("line2", ""))
        if d.get("more"):
            p.setPen(QColor(T.WARN))
            p.drawText(x + fm.horizontalAdvance(d.get("line2", "") + " "), y, d["more"])
        y += fm.height() + 1
        col = QColor(STATE_COLOR.get(d.get("state"), T.MUTED))
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(x, y - fm.ascent() / 2 - 3, 6, 6))
        p.setPen(col)
        p.drawText(x + 11, y, fm.elidedText(d.get("state_text", ""), Qt.ElideRight, r.right() - x - 16))
        p.restore()


def _why(h: F.Hit) -> str:
    """Por qué se propone: «Dorsal 9 · 68 %», «Equipación», «Por su equipo»…"""
    if h.via_team:
        return "Por su equipo"
    a = next((x for x in h.assigns if x["state"] == h.state), h.assigns[0] if h.assigns else None)
    if a is None:
        return ""
    src = a["note"] or SA.SOURCES.get(a["source"], "")
    return src + (f" · {round(a['score'] * 100)} %" if a["source"] != "manual" and a["score"] else "")


def _rgba(col: str, a: float) -> str:
    c = col.lstrip("#")
    return f"rgba({int(c[0:2], 16)}, {int(c[2:4], 16)}, {int(c[4:6], 16)}, {a})"


def _mark_qss(col: str) -> str:
    """✓ y ✗ sobre la foto: círculo lleno de su color con el signo en blanco (se leen sobre cualquier foto)."""
    return (f"QToolButton {{ background: {col}; border: 1px solid {_rgba(T.WHITE, 0.55)}; border-radius: 12px; }}"
            f"QToolButton:hover {{ border: 2px solid {T.WHITE}; }}")


def _warn_qss() -> str:
    """El aviso de permiso va en ámbar (algo que revisar), no en el magenta de la marca."""
    return (f"QFrame#banner {{ background: {_rgba(T.WARN, 0.10)}; border: 1px solid {_rgba(T.WARN, 0.55)};"
            f" border-radius: 6px; }} QLabel#cardTitle {{ color: {T.WARN}; }}")


class Tile(QFrame):
    """Una foto: miniatura, estado debajo y, si es sugerida, ✓ y ✗ encima."""
    decided = Signal(object, str)
    menu = Signal(object, object)
    opened = Signal(object)

    def __init__(self, hit: F.Hit, read_only: bool, title: str = ""):
        super().__init__()
        self.hit = hit
        self.title = title or os.path.splitext(hit.photo)[0]
        self.setToolTip(f"{hit.photo} · {hit.session['label']}")
        self.setFixedSize(TILE_W, TILE_H + 22)
        self.setCursor(Qt.PointingHandCursor)
        pm = QPixmap(hit.thumb())
        self.pm = pm.scaled(TILE_W, TILE_H, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation) \
            if not pm.isNull() else QPixmap()
        if hit.state == "suggested" and not hit.via_team and not read_only:
            for i, (icon, state, tip) in enumerate((("check", "confirmed", "Sí, es"), ("x", "rejected", "No es"))):
                b = QToolButton(self)
                b.setObjectName("approve" if state == "confirmed" else "reject")
                b.setStyleSheet(_mark_qss(T.OK if state == "confirmed" else T.DANGER))
                b.setIcon(I.icon(icon, 14, T.WHITE))
                b.setToolTip(tip)
                b.setGeometry(TILE_W - 58 + i * 28, TILE_H - 30, 24, 24)
                b.clicked.connect(lambda _c=False, s=state: self.decided.emit(self.hit, s))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, TILE_W - 2, TILE_H - 2)
        p.fillRect(r, QColor(T.SURFACE))
        if not self.pm.isNull():
            p.drawPixmap(0, 0, self.pm, (self.pm.width() - TILE_W) // 2, (self.pm.height() - TILE_H) // 2,
                         TILE_W, TILE_H)
        h = self.hit
        if h.state == "suggested" and not h.via_team:
            pen = QPen(QColor(T.WARN), 2, Qt.DashLine)
            p.setPen(pen)
            p.drawRect(r)
        f = QFont(self.font())
        f.setPointSizeF(max(7.5, f.pointSizeF() - 1))
        p.setFont(f)
        y = TILE_H + 15
        if h.via_team:
            col, txt = T.MUTED, "Por su equipo"
        elif h.state == "confirmed":
            col, txt = T.OK, "✓ Confirmada"
        else:
            col, txt = T.WARN, _why(h)
        p.setPen(QColor(col))
        p.drawText(2, y, txt)
        p.setPen(QColor(T.FAINT))
        p.drawText(QRectF(0, TILE_H + 3, TILE_W - 2, 16), Qt.AlignRight | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self.title, Qt.ElideRight, TILE_W - 90))

    def mouseDoubleClickEvent(self, _e):
        self.opened.emit(self.hit)

    def contextMenuEvent(self, e):
        self.menu.emit(self.hit, e.globalPos())


class FinderPage(QWidget):
    """La sección «Buscar fotos» de `SportsView` (`view.doc`, `view.cfg`, `view._changed`)."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.club_id = ""            # "" = el abierto; ALL_CLUBS = todos (solo lectura); o el id de otro
        self._clubs: list = []
        self.athlete = ""
        self.hits: list = []
        self._queue: list = []
        self._last: tuple | None = None
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.side = WC.FloatList(self._left(), self.list, "Deportistas")
        h.addWidget(self.side)
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        self.page = VK.Page("Buscar fotos", "Las fotos de un deportista en todos los partidos del club, juntas.")
        self.stack.addWidget(self.page)
        self._build_main()
        self.review = self._build_review()
        self.stack.addWidget(self.review)
        for pg in (self.page, self.review):          # lo que no cabe se encoge; nunca barra horizontal
            pg.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    # ------------------------------------------------------------------ izquierda
    def _left(self) -> QWidget:
        w = QFrame()
        w.setObjectName("sidebar")
        w.setFixedWidth(270)
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 16, 12, 12)
        v.setSpacing(8)
        self.c_club = QComboBox()
        self.c_club.setToolTip("Otro club guardado, o todos juntos en solo lectura: cada club sigue en su archivo.")
        self.c_club.activated.connect(lambda _i: self.set_club(self.c_club.currentData()))
        v.addWidget(self.c_club)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Nombre o dorsal")
        self.q.textChanged.connect(lambda _t: self.fill_athletes())
        v.addWidget(self.q)
        self.c_cat = QComboBox()
        self.c_cat.setToolTip("La categoría de su equipo en esta temporada.")
        self.c_cat.currentIndexChanged.connect(lambda _i: self.fill_athletes())
        v.addWidget(self.c_cat)
        self.c_team = QComboBox()
        self.c_team.currentIndexChanged.connect(lambda _i: self.fill_athletes())
        v.addWidget(self.c_team)
        self.list = QListWidget()
        self.list.setObjectName("list")
        self.list.setIconSize(QSize(30, 30))
        self.list.setItemDelegate(AthleteDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(lambda it, _p: self.show_athlete(it.data(Qt.UserRole) if it else ""))
        v.addWidget(self.list, 1)
        v.addWidget(VK.note("El número en ámbar son las fotos por confirmar.", "faint"))
        return w

    def docs(self) -> list[dict]:
        """Los clubes que se ven: el abierto, otro (leído de su archivo) o todos."""
        cur = self.view.doc
        if self.club_id == "":
            return [cur] if cur else []
        self._clubs = F.clubs(self.view.cfg, cur)
        return [d for d in self._clubs if self.club_id == ALL_CLUBS or d["id"] == self.club_id]

    @property
    def read_only(self) -> bool:
        return self.club_id != "" and not (self.view.doc and self.club_id == self.view.doc["id"])

    def refresh(self) -> None:
        """Al entrar en la sección o cambiar el club abierto."""
        cur = self.view.doc
        self.c_club.blockSignals(True)
        self.c_club.clear()
        self.c_club.addItem(cur["name"] if cur else "—", "")
        for p in STORE.list_projects(self.view.cfg):
            if not cur or p["id"] != cur["id"]:
                self.c_club.addItem(f"{p['name']} · solo lectura", p["id"])
        self.c_club.addItem("Todos los clubes · solo lectura", ALL_CLUBS)
        self.c_club.setCurrentIndex(max(0, self.c_club.findData(self.club_id)))
        self.c_club.blockSignals(False)
        self.c_team.blockSignals(True)
        self.c_team.clear()
        self.c_team.addItem("Todos los equipos", "")
        for d in self.docs():
            for t in d["teams"]:
                self.c_team.addItem(t["name"] if len(self.docs()) == 1 else f"{t['name']} · {d['name']}",
                                    f"{d['id']}/{t['id']}")
        self.c_team.blockSignals(False)
        import sports.catalog as SCAT
        cats = SCAT.categories()
        used = sorted({t["category"] for d in self.docs() for t in d["teams"] if t["category"]},
                      key=lambda c: list(cats).index(c) if c in cats else 999)
        self.c_cat.blockSignals(True)
        self.c_cat.clear()
        self.c_cat.addItem("Todas las categorías", "")
        for c in used:
            self.c_cat.addItem(cats.get(c, c), c)
        self.c_cat.blockSignals(False)
        self.c_cat.setVisible(bool(used))
        self.fill_athletes()

    def set_club(self, club_id: str) -> None:
        self.club_id = club_id or ""
        self.athlete = ""
        self.refresh()

    def fill_athletes(self) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        team = self.c_team.currentData() or ""
        keep = None
        for d in self.docs():
            counts = F.counts_by_athlete(d)
            for a in SM.find_athletes(d, self.q.text(), team.split("/")[1] if team.startswith(d["id"] + "/")
                                      else None):
                if team and not team.startswith(d["id"] + "/") or not a["active"]:
                    continue
                cat = self.c_cat.currentData() or ""
                if cat and not any((SM.item(d, "teams", t) or {}).get("category") == cat for t in a["teams"]):
                    continue
                c = counts.get(a["id"], {"confirmed": 0, "suggested": 0})
                teams = ", ".join(t["name"] for t in (SM.item(d, "teams", x) for x in a["teams"]) if t)
                line2 = f"{teams} · {SM.count(c['confirmed'], 'foto')}" + (f" +{c['suggested']}" if c["suggested"] else "")
                if len(self.docs()) > 1:
                    line2 += f" · {d['name']}"
                it = QListWidgetItem(f"{a['name']}\n{line2}\n● {SM.CONSENT_TEXT[SM.consent_state(a)]}")
                more = f"+{c['suggested']}" if c["suggested"] else ""
                it.setData(ROW, {"name": a["name"], "line2": line2.replace(" " + more, "") if more else line2,
                                 "more": more, "state": SM.consent_state(a),
                                 "state_text": SM.CONSENT_TEXT[SM.consent_state(a)]})
                it.setData(Qt.UserRole, f"{d['id']}/{a['id']}")
                it.setIcon(self._badge(a["number"] or "·"))
                st = SM.consent_state(a)
                it.setForeground(QColor(T.TEXT if st == "ok" else T.TEXT_SOFT))
                it.setToolTip(F.consent_phrase(a))
                self.list.addItem(it)
                if it.data(Qt.UserRole) == self.athlete:
                    keep = it
        self.list.blockSignals(False)
        if keep is not None:
            self.list.setCurrentItem(keep)
        else:
            self.show_athlete("")

    @staticmethod
    @T.picture
    def _badge(text: str):
        pm = QPixmap(30, 30)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(T.DANGER))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(0, 0, 30, 30, 6, 6)
        p.setPen(QColor(T.WHITE))
        f = p.font()
        f.setBold(True)
        p.setFont(f)
        p.drawText(pm.rect(), Qt.AlignCenter, str(text)[:3])
        p.end()
        return QIcon(pm)

    # ------------------------------------------------------------------ derecha
    def _build_main(self) -> None:
        pg = self.page
        self.b_copy = pg.primary("Copiar sus fotos…", "export")
        self.b_copy.clicked.connect(self.copy_dialog)
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        self.banner.setStyleSheet(_warn_qss())
        bl = QVBoxLayout(self.banner)
        self.ban_title = QLabel()
        self.ban_title.setObjectName("cardTitle")
        self.ban_text = VK.note("", "muted")
        brow = QHBoxLayout()
        self.b_sign = VK.button("Poner quién firma…", "ghost")
        self.b_sign.clicked.connect(self.set_signer)
        b_priv = VK.button("Ver en Privacidad", "ghost")
        b_priv.clicked.connect(lambda: self.view.show_section("privacy"))
        brow.addWidget(self.b_sign)
        brow.addWidget(b_priv)
        brow.addStretch(1)
        bl.addWidget(self.ban_title)
        bl.addWidget(self.ban_text)
        bl.addLayout(brow)
        pg.add(self.banner)
        self.out_row = QWidget()                         # copias que hoy no irían
        orow = QHBoxLayout(self.out_row)
        orow.setContentsMargins(0, 0, 0, 0)
        self.out_text = VK.note("", "warn")
        orow.addWidget(self.out_text, 1)
        self.b_drop = VK.button("Quitar esas copias", "ghost", "trash", "A la Papelera, y solo las que nadie ha cambiado")
        self.b_drop.clicked.connect(self.drop_copies)
        orow.addWidget(self.b_drop)
        self.out_row.hide()
        pg.add(self.out_row)
        bar = QHBoxLayout()
        self.chips = {}
        self._fg = QButtonGroup(self)                 # dos grupos de chips en la misma fila: cada uno el suyo
        for k, t in FILTERS:
            b = QPushButton(t)
            b.setObjectName("chip")
            b.setCheckable(True)
            self._fg.addButton(b)
            b.clicked.connect(lambda _c=False, key=k: self._filter(key))
            bar.addWidget(b)
            self.chips[k] = b
        self.chips["all"].setChecked(True)
        bar.addStretch(1)
        self.c_with_team = QCheckBox("Añadir las de su equipo")
        self.c_with_team.setToolTip("Las fotos confirmadas de su equipo en esos partidos, para encontrar las que "
                                    "faltan. No se copian hasta que las marques.")
        self.c_with_team.toggled.connect(lambda _v: self.load_hits())
        bar.addWidget(self.c_with_team)
        by = QHBoxLayout()                    # en su fila: con todo en una, a 1366 se salía por la derecha
        by.addWidget(VK.note("Agrupar por", "faint"))
        self.c_group = QComboBox()            # el dato; los chips son su cara visible (como en EVENTS)
        self.c_group.hide()
        self.group_chips = {}
        self._gg = QButtonGroup(self)
        for k, v in F.GROUP_BY.items():
            self.c_group.addItem(v, k)
            b = QPushButton(v)
            b.setObjectName("chip")
            b.setCheckable(True)
            self._gg.addButton(b)
            b.clicked.connect(lambda _c=False, key=k: self.c_group.setCurrentIndex(self.c_group.findData(key)))
            by.addWidget(b)
            self.group_chips[k] = b
        self.group_chips["event"].setChecked(True)
        self.c_group.currentIndexChanged.connect(lambda _i: (
            self.group_chips[self.c_group.currentData()].setChecked(True), self.draw()))
        self.c_season = QComboBox()
        self.c_season.setMinimumWidth(170)
        self.c_season.currentIndexChanged.connect(lambda _i: self.load_hits())
        by.addStretch(1)
        by.addWidget(self.c_season)
        self.bar = QWidget()
        rows = QVBoxLayout(self.bar)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.addLayout(bar)
        rows.addLayout(by)
        pg.add(self.bar)
        self.team_note = VK.note("", "muted")
        pg.add(self.team_note)
        self.grid_host = QWidget()
        self.grid = QVBoxLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(10)
        pg.add(self.grid_host)
        self.done_note = VK.note("", "muted")
        self.b_open_copied = VK.button("Abrir la carpeta", "ghost", "folder")
        self.b_open_copied.clicked.connect(self.open_copied)
        self.b_see_missing = VK.button("", "ghost", "events")
        self.b_see_missing.clicked.connect(self.see_missing)
        self.done_row = QWidget()
        drow = QHBoxLayout(self.done_row)
        drow.setContentsMargins(0, 0, 0, 0)
        drow.addWidget(self.done_note, 1)
        drow.addWidget(self.b_open_copied)
        drow.addWidget(self.b_see_missing)
        self.done_row.hide()
        pg.add(self.done_row)
        self.folders = VK.Card("Cómo quedan las carpetas al copiar")
        self.folders_text = QLabel()
        self.folders.add(self.folders_text)
        self.folders.add(VK.note("Se eligen al copiar (club, categoría, deportista, partido). Las reglas de permiso son "
                                 "las de siempre: sin permiso de imagen no se copia.", "faint"))
        pg.add(self.folders)
        self.lost_card = self._lost_card()
        pg.add(self.lost_card)
        self.empty = self._empty_state()
        pg.add(self.empty)

    def _empty_state(self) -> QWidget:
        """Lo que se ve sin fotos: una tarjeta según el momento (elige a alguien / aún no hay suyas), la de la carpeta que
        falta solo si falta, y de dónde salen las propuestas."""
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)

        def card(title, text, btns=()):
            c = VK.Card(title)
            n = VK.note(text, "muted")
            c.add(n)
            row = QHBoxLayout()
            for t, fn in btns:
                b = VK.button(t, "ghost")
                b.clicked.connect(fn)
                row.addWidget(b)
            row.addStretch(1)
            if btns:
                c.add(row)
            v.addWidget(c)
            return c, n
        self.e_pick, self.e_pick_text = card("Elige a un deportista", "")
        self.e_none, _n = card(
            "Aún no hay fotos suyas", "Clasifica un partido o márcalas a mano: «Esta foto es de…».",
            (("Ir a Clasificar", lambda: self.view.show_section("classify")),
             ("Ver las de su equipo", lambda: self.c_with_team.setChecked(True))))
        c = self.e_sources = VK.Card("De dónde salen las propuestas")
        for t in ("✓ A mano · lo que tú marcas manda siempre",
                  "✓ Color de la equipación · dice el equipo, no la persona",
                  "✓ Número del dorsal · propone a la persona. El lector se descarga aparte, en "
                  "«Clasificar»"):
            c.add(VK.note(t, "muted"))
        self.faces_note = VK.note("", "faint")
        c.add(self.faces_note)
        v.addWidget(c)
        return w

    def _lost_card(self) -> QWidget:
        c = VK.Card("Falta una carpeta")
        self.e_lost_text = VK.note("", "warn")
        c.add(self.e_lost_text)
        self.b_relink = VK.button("Buscar la carpeta…", "ghost", "folder")
        self.b_relink.clicked.connect(lambda: self.relink())
        row = QHBoxLayout()
        row.addWidget(self.b_relink)
        row.addStretch(1)
        c.add(row)
        return c

    def lost(self) -> list[tuple[dict, dict, dict]]:
        """(club, evento, sesión) de los partidos cuya carpeta ya no está donde estaba."""
        return [(d, e, s) for d in self.docs() for e in d["events"] for s in e["sessions"]
                if not os.path.isdir(s["folder"])]

    def relink(self, folder: str = "") -> bool:
        """Dice dónde está ahora la carpeta de un partido perdido. Solo cambia el enlace; no toca archivos."""
        gone = self.lost()
        if not gone or self.read_only:
            return False
        k = 0
        if folder and len(gone) > 1:                         # lo clasificado dentro dice de qué partido es
            like = SM.missing_like(gone[0][0], folder)
            k = next((i for i, x in enumerate(gone) if like and x[2] is like[1]), 0)
        if len(gone) > 1 and not folder:
            names = [f"{F.event_label(d, e)} · {s['folder']}" for d, e, s in gone]
            pick, ok = QInputDialog.getItem(self, "Buscar la carpeta", "¿De qué partido?", names, 0, False)
            if not ok:
                return False
            k = names.index(pick)
        _d, e, s = gone[k]
        if not self.view.find_session(folder, e, s):
            return False
        self.fill_athletes()
        return True

    # ---- datos
    def _doc_of(self, key: str) -> tuple[dict | None, dict | None]:
        if not key or "/" not in key:
            return None, None
        cid, aid = key.split("/", 1)
        d = next((x for x in self.docs() if x["id"] == cid), None)
        return d, (SM.item(d, "athletes", aid) if d else None)

    def show_athlete(self, key: str) -> None:
        self.athlete = key or ""
        self.done_row.hide()                    # lo copiado era de otra persona
        d, a = self._doc_of(self.athlete)
        self.c_season.blockSignals(True)
        self.c_season.clear()
        self.c_season.addItem("Todas las temporadas", "")
        for s in (d["seasons"] if d else []):
            self.c_season.addItem(s["name"], s["id"])
        self.c_season.blockSignals(False)
        self.load_hits()

    def load_hits(self) -> None:
        d, a = self._doc_of(self.athlete)
        self.hits = F.find(d, athlete=a["id"], season=self.c_season.currentData() or "",
                           with_team=self.c_with_team.isChecked()) if a else []
        self.draw()

    def _filter(self, key: str) -> None:
        if key == "suggested" and not self.read_only:
            self.start_review()
            return
        self._filter_key = key
        self.draw()

    def visible_hits(self) -> list:
        k = getattr(self, "_filter_key", "all")
        return [h for h in self.hits if k == "all" or (h.state == k and not h.via_team)]

    def draw(self) -> None:
        d, a = self._doc_of(self.athlete)
        VK.clear_layout(self.grid)
        has = a is not None
        for w in (self.bar, self.grid_host, self.folders):
            w.setVisible(has)
        self.team_note.hide()
        gone = self.lost()
        self.lost_card.setVisible(bool(gone))
        if gone:
            self.e_lost_text.setText(f"No se encuentra la carpeta de «{F.event_label(gone[0][0], gone[0][1])}»"
                                     + (f" ni otras {len(gone) - 1}" if len(gone) > 1 else "")
                                     + ". Lo demás se sigue viendo.")
            self.b_relink.setVisible(not self.read_only)
        self.empty.setVisible(not self.hits)
        self.e_pick.setVisible(not has)
        self.e_none.setVisible(has)
        self.e_pick_text.setText("Verás sus fotos de todos los partidos del club, juntas." if self.list.count() else
                                 "Aquí no sale nadie todavía. Añade a los deportistas en «Deportistas».")
        self.b_copy.setVisible(has)
        self.b_copy.setEnabled(has and not self.read_only and F.can_export(a)[0])
        blocked = has and not F.can_export(a)[0]
        self.b_copy.setToolTip(F.can_export(a)[1] if blocked else "")
        self.banner.setVisible(blocked)
        out = self.view.copies_text(a["id"]) if has and not self.read_only else ""
        self.out_text.setText("⚠ " + out + "." if out else "")
        self.out_row.setVisible(bool(out))
        cur = self.view.doc
        on = bool(cur and cur["privacy"].get("face_recognition"))
        self.faces_note.setText(f"Reconocer caras · {'encendido' if on else 'apagado'}. Se cambia "
                                "en Privacidad.")
        if not has:
            self.page.set_title("Buscar fotos", "Las fotos de un deportista en todos los partidos del club.")
            return
        parts = tuple(self.view.qs.value("sports/copy_parts", "") or F.DEFAULT_PARTS)
        h0 = self.hits[0] if self.hits else None
        bits = {"club": d["name"], "category": (F.category_of(d, a, h0.event) if h0 else "") or "Categoría",
                "athlete": a["name"], "event": F.event_label(d, h0.event) if h0 else "Partido"}
        self.folders_text.setText("  ›  ".join("📁 " + bits[p] for p in F.PARTS if p in parts))
        self.folders.setVisible(not self.read_only and bool(self.hits))
        s = F.summary(self.hits)
        ev = s["events"]
        minor = " · MENOR" if a["minor"] else ""
        num = f"{a['number']} · " if a["number"] else ""
        self.page.set_title(f"{num}{a['name']}{minor}",
                            f"{SM.count(s['confirmed'] + s['suggested'], 'foto')} en {SM.count(ev, 'partido')} · "
                            f"{F.consent_phrase(a)}" + (" · solo lectura" if self.read_only else ""))
        self.chips["all"].setText(f"Todas  {s['confirmed'] + s['suggested']}")
        self.chips["confirmed"].setText(f"Confirmadas  {s['confirmed']}")
        self.chips["suggested"].setText(f"Por confirmar  {s['suggested']}")
        self.chips["suggested"].setEnabled(not self.read_only)
        if blocked:
            ok, why = F.can_export(a)
            st = SM.consent_state(a)
            self.ban_title.setText(f"{a['name']}: {SM.CONSENT_TEXT[st].lower()}")
            self.ban_text.setText(why.split(". ", 1)[-1] + " Puedes seguir buscando y confirmando fotos.")
            self.b_sign.setVisible(st == "tutor" and not self.read_only)
        self.team_note.setVisible(self.c_with_team.isChecked() and s["team"] > 0)
        self.team_note.setText(f"+ {SM.count(s['team'], 'foto')} de su equipo en esos partidos. Se ve a su equipo, pero nadie "
                               f"ha dicho que salga {a['name'].split()[0]}. No se copian hasta que las marques.")
        stems: dict = {}
        for h in self.hits:                                    # dos cámaras, el mismo DSC0001: se dice de cuál es
            stems.setdefault((h.event["id"], os.path.splitext(h.photo)[0].casefold()), set()).add(h.session["id"])
        for title, hits in F.group_hits(d, a, self.visible_hits(), self.c_group.currentData() or "event"):
            conf = sum(1 for h in hits if h.state == "confirmed" and not h.via_team)
            sug = sum(1 for h in hits if h.state == "suggested" and not h.via_team)
            head = QHBoxLayout()
            lab = QLabel(title)
            lab.setObjectName("blockTitle")
            head.addWidget(lab)
            head.addStretch(1)
            head.addWidget(VK.note(SM.count(conf, "confirmada") + (f" · {sug} por confirmar" if sug else ""), "faint"))
            self.grid.addLayout(head)
            g = QGridLayout()
            g.setSpacing(10)
            width = self.page.viewport().width() if self.page.isVisible() else self.width() - 290
            cols = self._cols = max(1, (width - 60) // (TILE_W + 10))
            for i, h in enumerate(hits):
                stem = os.path.splitext(h.photo)[0]
                t = Tile(h, self.read_only, f"{stem} · {h.session['label']}"
                         if len(stems[h.event["id"], stem.casefold()]) > 1 else "")
                t.decided.connect(self.decide)
                t.menu.connect(self.photo_menu)
                t.opened.connect(self.open_photo)
                t.setToolTip("Doble clic: abrirla en STUDIO. Clic derecho: de quién es")
                g.addWidget(t, i // cols, i % cols)
            g.setColumnStretch(cols, 1)
            self.grid.addLayout(g)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.stack.currentWidget() is self.review:
            self._fit_review()
        width = self.page.viewport().width() if self.page.isVisible() else self.width() - 290
        cols = max(1, (width - 60) // (TILE_W + 10))
        if self.hits and cols != getattr(self, "_cols", cols):
            self.draw()

    # ---- decidir
    def decide(self, hit: F.Hit, state: str) -> None:
        d, a = self._doc_of(self.athlete)
        if self.read_only or a is None:
            return
        if self._try(lambda: F.decide(d, hit, state, athlete=a["id"])):
            self._last = (hit, a["id"])
            self.view._changed("Decidir una foto")
        self.load_hits()

    def _try(self, fn):
        """Guardar en la carpeta de la sesión; si se ha movido o el disco no está, se dice y nada cambia."""
        try:
            return fn()
        except OSError as e:
            self.view._info(f"No se ha guardado: {claro(e)}")
            return None

    def photo_menu(self, hit: F.Hit, pos) -> None:
        d, a = self._doc_of(self.athlete)
        if self.read_only or a is None:
            return
        m = QMenu(self)
        m.addSection("Esta foto es de…")
        cands = [x for x in d["athletes"] if x["active"] and set(x["teams"]) & set(hit.event["teams"])][:8]
        for x in cands:
            act = m.addAction(f"{x['number'] or '·'}  {x['name']}" + ("  ✓" if x["id"] == a["id"] else ""))
            act.triggered.connect(lambda _c=False, aid=x["id"]: self.assign(hit, aid))
        m.addSeparator()
        m.addAction("Otra persona del club…").triggered.connect(lambda: self.assign_other(hit))
        m.exec(pos)

    def open_photo(self, hit: F.Hit) -> bool:
        """Doble clic en una foto: se abre en STUDIO, donde esté su original."""
        path = os.path.join(hit.session["folder"], hit.photo)
        host = self.view.host
        if not os.path.isfile(path):
            self.view._info("Esa foto ya no está en su carpeta. Si la has movido, dilo en «Eventos».")
            return False
        if host is None or not hasattr(host, "open_from_flow"):
            return False
        host.open_from_flow("studio", path)
        return True

    def assign(self, hit: F.Hit, aid: str) -> None:
        d, _a = self._doc_of(self.athlete)
        self._try(lambda: F.assign_photo(d, hit.session["id"], hit.photo, "athlete", aid))
        self.view._changed("Esta foto es de…")
        self.load_hits()

    def assign_other(self, hit: F.Hit) -> bool:
        d, _a = self._doc_of(self.athlete)
        people = [x for x in d["athletes"] if x["active"]]
        names = SM.athlete_labels(d, people)
        name, ok = QInputDialog.getItem(self, "Esta foto es de…", "Deportista:", names, 0, False)
        if not ok or name not in names:
            return False
        self.assign(hit, people[names.index(name)]["id"])
        return True

    def _other(self) -> None:
        """«Es otra persona»: se le pone a quien digas, deja de proponerse para esta y pasa a la siguiente."""
        d, a = self._doc_of(self.athlete)
        if not self._queue or a is None or not self.assign_other(self._queue[0]):
            return
        hit = self._queue[0]
        x = SA.find(F._load(d, *F._event_session(d, hit.session["id"])), hit.photo, "athlete", a["id"])
        self._answer("confirmed" if x and x["state"] == "confirmed" else "rejected")      # ¿ha elegido a la misma?

    def set_signer(self) -> None:
        d, a = self._doc_of(self.athlete)
        if a is None or self.read_only:
            return
        by, ok = QInputDialog.getText(self, "Quién firma", f"Quién firma por {a['name']} (madre, padre o tutor):")
        if ok and by.strip():
            a["consent"]["by"] = by.strip()
            SM.log(d, "consentimiento", f"{a['name']}: firma {by.strip()}")
            self.view._changed("Quién firma")
            self.fill_athletes()

    # ------------------------------------------------------------------ de una en una
    def _build_review(self) -> QWidget:
        pg = VK.Page("Por confirmar", "")
        back = pg.ghost("‹ Volver a sus fotos")
        back.clicked.connect(self.end_review)
        row = QHBoxLayout()
        self.r_img = QLabel()
        self.r_img.setMinimumSize(320, 240)
        self.r_img.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.r_img.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._r_pm = QPixmap()
        row.addWidget(self.r_img, 3)
        side = QVBoxLayout()
        self.r_q = QLabel()
        self.r_q.setObjectName("h1")
        side.addWidget(self.r_q)
        self.r_why = VK.Card("")
        self.r_why_text = VK.note("", "muted")
        self.r_why.add(self.r_why_text)
        side.addWidget(self.r_why)
        self.r_yes = VK.button("Sí", "primary", "check")
        self.r_yes.clicked.connect(lambda: self._answer("confirmed"))
        self.r_no = VK.button("No", "ghost", "x")
        self.r_no.clicked.connect(lambda: self._answer("rejected"))
        side.addWidget(self.r_yes)
        side.addWidget(self.r_no)
        h = QHBoxLayout()
        other = VK.button("Es otra persona ▾", "ghost")
        other.clicked.connect(self._other)
        skip = VK.button("Saltar", "ghost")
        skip.clicked.connect(self._skip)
        h.addWidget(other)
        h.addWidget(skip)
        side.addLayout(h)
        side.addWidget(VK.note("Si dices que no, esta foto no se le vuelve a proponer.", "faint"))
        side.addStretch(1)
        row.addLayout(side, 2)
        pg.add(row)
        self.r_after = VK.Card("Al contestar")
        h = QHBoxLayout()
        self.r_last = VK.note("", "muted")
        h.addWidget(self.r_last, 1)
        self.r_undo = VK.button("Deshacer", "ghost", "undo")
        self.r_undo.clicked.connect(self._undo)
        h.addWidget(self.r_undo)
        self.r_after.add(h)
        pg.add(self.r_after)
        self.r_page = pg
        return pg

    def start_review(self) -> None:
        self._queue = [h for h in self.hits if h.state == "suggested" and not h.via_team]
        self._done: list = []
        self.r_after.setVisible(False)
        self.stack.setCurrentWidget(self.review)
        self._show_next()

    def end_review(self) -> None:
        self.stack.setCurrentWidget(self.page)
        self.chips["all"].setChecked(True)
        self._filter_key = "all"
        self.load_hits()

    def _show_next(self) -> None:
        d, a = self._doc_of(self.athlete)
        total = len(self._queue) + len(self._done)
        if not self._queue or a is None:
            self.end_review()
            return
        h = self._queue[0]
        self.r_page.set_title("Por confirmar", f"{len(self._done) + 1} de {total} · {F.event_label(d, h.event)}")
        self.r_q.setText(f"¿Es {a['name']}?")
        srcs = sorted({SA.SOURCES[x["source"]].lower() for x in h.assigns})
        self.r_why_text.setText(f"{_why(h)}. Lo propongo por {' y '.join('el ' + x for x in srcs)}. Tú decides.")
        pm = QPixmap(self._big(h))
        self._r_pm = pm
        self._fit_review()
        if pm.isNull():
            self.r_img.setText(h.photo)
        first = a["name"].split()[0]
        self.r_yes.setText(f"  Sí, es {first}")
        self.r_no.setText(f"  No es {first}")

    @staticmethod
    def _big(h: F.Hit) -> str:
        """La vista previa grande del análisis de Events si está; si no, la miniatura."""
        import sports.classify as SCL
        row = SCL.analysis_rows(h.session).get(h.photo) or {}
        prev = (row.get("data") or {}).get("preview_path") or ""
        return prev if prev and os.path.isfile(prev) else h.thumb()

    def _fit_review(self) -> None:
        """La foto ocupa el sitio que hay: el ancho de su columna y el alto de la página menos la cabecera."""
        if self._r_pm.isNull():
            return
        vp = self.review.viewport()
        w = max(320, self.r_img.width())
        hgt = max(240, vp.height() - 220)
        self.r_img.setMinimumHeight(hgt)
        self.r_img.setPixmap(self._r_pm.scaled(w, hgt, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _answer(self, state: str) -> None:
        if not self._queue:
            return
        h = self._queue.pop(0)
        d, a = self._doc_of(self.athlete)
        if self._try(lambda: F.decide(d, h, state, athlete=a["id"])) is None:
            self._queue.insert(0, h)
            return
        self.view._changed("Decidir una foto")
        self._done.append(h)
        self._last = (h, a["id"])
        self.r_after.setVisible(True)
        self.r_last.setText(f"✓ {os.path.splitext(h.photo)[0]} {'es' if state == 'confirmed' else 'no es'} de "
                            f"{a['name']}. Pasa sola a la siguiente; deshacer la devuelve a «Por confirmar».")
        self._show_next()

    def _skip(self) -> None:
        if self._queue:
            self._done.append(self._queue.pop(0))
            self._show_next()

    def _undo(self) -> None:
        if self._last is None:
            return
        h, aid = self._last
        d, _a = self._doc_of(self.athlete)
        self._try(lambda: F.decide(d, h, "suggested", athlete=aid))
        self.view._changed("Deshacer")
        self._last = None
        self.r_after.setVisible(False)
        if self.stack.currentWidget() is self.review:
            if h in self._done:
                self._done.remove(h)
            self._queue.insert(0, h)
            self._show_next()
        else:
            self.load_hits()

    # ------------------------------------------------------------------ copiar
    def copy_dialog(self, dest: str | None = None, parts=None, run=None) -> dict | None:
        """`dest`, `parts` y `run` (True/False) para las pruebas, sin ventana modal."""
        d, a = self._doc_of(self.athlete)
        if a is None or self.read_only:
            return None
        ok, why = F.can_export(a)
        if not ok:
            self.view._info(why)
            return None
        dlg = CopyDialog(self, d, a, self.hits, dest or self.view.qs.value("sports/copy_dest", "") or "",
                         parts or tuple(self.view.qs.value("sports/copy_parts", "") or F.DEFAULT_PARTS))
        if run is None:
            if dlg.exec() != QDialog.Accepted:
                return None
        elif not run:
            return {"plan": dlg.plan}
        if not dlg.dest:
            return None
        self.view.qs.setValue("sports/copy_dest", dlg.dest)
        self.view.qs.setValue("sports/copy_parts", list(dlg.parts()))
        n = len(dlg.plan["jobs"])
        wait = QProgressDialog(f"Copiando las fotos de {a['name']}…", "Cancelar", 0, n, self)
        wait.setWindowModality(Qt.WindowModal)
        wait.setMinimumDuration(600)
        try:
            rep = F.export_athlete(d, a["id"], self.hits, dlg.dest, parts=dlg.parts(), cfg=self.view.cfg,
                                   progress=lambda i, _n: wait.setValue(i), cancel=wait.wasCanceled)
        except OSError as e:
            self.view._info(f"No se ha podido terminar la copia: {claro(e)}\n\nLo ya copiado está bien. Al repetirla, sigue "
                            "donde se quedó.")
            return None
        finally:
            wait.close()
        self.view._changed("Copiar fotos")
        self.draw()
        bits = [SM.count(rep["copied"], "foto copiada", "fotos copiadas")]
        if rep["same"]:
            bits.append("1 ya estaba" if rep["same"] == 1 else f"{rep['same']} ya estaban")
        if rep["updated"]:
            bits.append(SM.count(rep["updated"], "cambiada por la que has exportado después",
                                 "cambiadas por las que has exportado después"))
        if rep["removed"]:
            bits.append(SM.count(rep["removed"], "copia que ya no va, a la Papelera", "copias que ya no van, a la Papelera"))
        if rep["blocked"]:
            bits.append(f"{len(rep['blocked'])} sin copiar ({_reasons(rep['blocked'])})")
        self.done_note.setText(", ".join(bits)
                               + (". Has cancelado: al repetirla, sigue donde se quedó" if rep["cancelled"] else "")
                               + (f". {_missing(rep['missing'])}" if rep["missing"] else "") + ".")
        self._copied = rep
        n = rep["missing"]
        self.b_see_missing.setText("Ver esa en EVENTS" if n == 1 else f"Ver esas {n} en EVENTS")
        self.b_see_missing.setToolTip(", ".join(rep["missing_names"][:12]) + ("…" if n > 12 else ""))
        self.b_see_missing.setVisible(bool(n))
        self.done_row.show()
        return rep

    def drop_copies(self) -> None:
        _d, a = self._doc_of(self.athlete)
        if a is not None and not self.read_only and self.view._ask(
                self.view.copies_text(a["id"]) + ".\n\n¿Quitar esas copias? Van a la Papelera. Si ya se las has dado a "
                "alguien, tendrás que pedirle que las borre."):
            self.view.drop_copies(a["id"])
            self.draw()

    def see_missing(self) -> None:
        """La sesión de EVENTS donde faltan por exportar; si son de varios partidos, pregunta cuál."""
        by = {}
        for h in (getattr(self, "_copied", None) or {}).get("missing_hits", []):
            by.setdefault(h.session["id"], (h, []))[1].append(h.photo)
        opts = {f"{F.event_label(self.view.doc, h.event)} · {len(ph)}": h.session for h, ph in by.values()}
        if not opts:
            return
        name = next(iter(opts))
        if len(opts) > 1:
            name, ok = QInputDialog.getItem(self, "Ver en EVENTS", "¿De qué partido?", list(opts), 0, False)
            if not ok:
                return
        self.view.open_session(opts[name])

    def open_copied(self) -> None:
        rep = getattr(self, "_copied", None)
        if rep:
            QDesktopServices.openUrl(QUrl.fromLocalFile(rep["folder"]))


def _reasons(blocked: list) -> str:
    """«2 descartadas en EVENTS; 1: también sale Leo, sin permiso»."""
    by: dict = {}
    for _h, why in blocked:
        by[why] = by.get(why, 0) + 1
    return "; ".join(f"{n}: {w}" for w, n in list(by.items())[:3]) + ("…" if len(by) > 3 else "")


def _missing(n: int) -> str:
    return "Falta 1: aún no está exportada en EVENTS" if n == 1 else f"Faltan {n}: aún no están exportadas en EVENTS"


class CopyDialog(QDialog):
    """Antes de copiar: cuántas se copian, cuáles faltan en EVENTS, las por confirmar no van, permiso y carpetas."""

    def __init__(self, parent, doc: dict, a: dict, hits: list, dest: str, parts):
        super().__init__(parent)
        self.doc, self.a, self.hits, self.dest = doc, a, hits, dest
        self.setWindowTitle(f"Copiar las fotos de {a['name']}")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.setSpacing(12)
        t = QLabel(f"Copiar las fotos de {a['name']}")
        t.setObjectName("h1")
        v.addWidget(t)
        row = QHBoxLayout()
        self.n_copy, self.n_missing, self.n_pending = (QLabel(), QLabel(), QLabel())
        for lab in (self.n_copy, self.n_missing, self.n_pending):
            c = VK.Card()
            lab.setWordWrap(True)
            c.add(lab)
            row.addWidget(c, 1)
        v.addLayout(row)
        perm = VK.Card(SM.CONSENT_TEXT[SM.consent_state(a)])
        perm.add(VK.note(F.consent_phrase(a) + ("." if SM.consent_state(a) == "ok" else
                                                ": se le pueden entregar, pero no publicar."), "muted"))
        v.addWidget(perm)
        h = QHBoxLayout()
        h.addWidget(QLabel("Carpeta"))
        self.e_dest = QLineEdit(dest)
        self.e_dest.textChanged.connect(lambda txt: (setattr(self, "dest", txt.strip()), self.update_plan()))
        h.addWidget(self.e_dest, 1)
        b = VK.button("Cambiar…", "ghost")
        b.clicked.connect(self._pick)
        h.addWidget(b)
        v.addLayout(h)
        h = QHBoxLayout()
        h.addWidget(VK.note("Carpetas:", "muted"))
        self.c_parts = {}
        for k, txt in F.PARTS.items():
            c = QCheckBox(txt)
            c.setObjectName("chip")
            c.setChecked(k in parts)
            c.toggled.connect(lambda _v: self.update_plan())
            h.addWidget(c)
            self.c_parts[k] = c
        h.addStretch(1)
        v.addLayout(h)
        self.tree = VK.note("", "muted")
        self.tree.setTextFormat(Qt.PlainText)
        v.addWidget(self.tree)
        self.missing = VK.note("", "warn")
        v.addWidget(self.missing)
        v.addWidget(VK.note("Se copian las fotos ya acabadas. Las originales no se mueven ni se tocan.", "faint"))
        h = QHBoxLayout()
        h.addStretch(1)
        cancel = VK.button("Cancelar", "ghost")
        cancel.clicked.connect(self.reject)
        self.go = VK.button("Copiar", "primary")
        self.go.clicked.connect(self.accept)
        h.addWidget(cancel)
        h.addWidget(self.go)
        v.addLayout(h)
        self.update_plan()

    def parts(self) -> tuple:
        return tuple(k for k, c in self.c_parts.items() if c.isChecked())

    def _pick(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Carpeta donde copiar", self.dest or "")
        if d:
            self.e_dest.setText(d)

    def update_plan(self) -> None:
        self.plan = F.export_plan(self.doc, self.a["id"], self.hits, self.dest or ".", self.parts())
        photos = {h.key for h, _bw in self.plan["of"]}
        n, m, p = len(photos), len(self.plan["missing"]), self.plan["pending"]
        self.n_copy.setText(f"<b>{n}</b><br>" + ("se copia" if n == 1 else "se copian"))
        self.n_missing.setText(f"<b>{m}</b><br>sin exportar en EVENTS")
        self.n_pending.setText(f"<b>{p}</b><br>por confirmar: no van")
        tops: dict = {}
        for _s, dst in self.plan["jobs"]:
            rel = os.path.relpath(os.path.dirname(dst), self.dest or ".")
            tops[rel] = tops.get(rel, 0) + 1
        self.tree.setText("\n".join(f"📁 {k}   {v}" for k, v in sorted(tops.items())[:12]) or "Nada que copiar.")
        names = ", ".join(os.path.splitext(h.photo)[0] for h in self.plan["missing"][:8])
        k, b = len(self.plan["edited"]), self.plan["blocked"]
        lines = []
        if m:
            lines.append(f"{_missing(m)} ({names}{'…' if m > 8 else ''}). Expórtalas allí y vuelve a copiar.")
        if b:
            lines.append(f"No {'va' if len(b) == 1 else 'van'} {len(b)} ({_reasons(b)}).")
        if k:
            lines.append(("1 está retocada" if k == 1 else f"{k} están retocadas") + " en STUDIO o EDITS después de exportarla"
                         + ("" if k == 1 else "s") + ": se copia lo exportado, sin ese retoque.")
        if SM.lost(self.doc):
            lines.append(SM.lost_text(self.doc) + ".")
        self.missing.setText("\n".join(lines))
        self.missing.setVisible(bool(lines))
        self.go.setText(f"Copiar {SM.count(n, 'foto')}")
        self.go.setEnabled(bool(n and self.dest))
