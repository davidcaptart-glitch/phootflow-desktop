"""Página «Entrega» de CELEBRATION STUDIO (Qt; lámina aprobada CelebrationEntrega, D-338). Lógica en `celebration.final`.

Pantallas: preparar (qué fotos, qué lleva, dónde, cómo quedan las carpetas) · quién sale (solo para el enlace) · ver unas
fotos · preparada (qué ha cambiado desde entonces, mandarla por Google Drive). Lo que cuesta —mirar los archivos, preparar,
subir— va en un hilo y se puede seguir trabajando; una tira dice por dónde va y deja parar. Lo hecho se apunta en la
celebración a la que pertenece, aunque mientras tanto se haya abierto otra.

`drive_factory`, `share_dialog` y `ask_folder` se sustituyen en las pruebas: ninguna llama a Drive de verdad."""
from __future__ import annotations

import copy
import datetime as dt
import os

from PySide6.QtCore import QObject, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QImage, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

import celebration.album as CA
import celebration.delivery as CD
import celebration.final as CF
import celebration.model as CM
import celebration.thumbs as CT
import icons as I
import theme
import workspaces.cards as WC
import workspaces.view_kit as VK
from celebration.gallery_view import NO_DRIVE, _Job, _n
from celebration.selection_view import _label, _scroll
from workspaces.view_kit import Notice
from disco import gb
from textos import claro

CHIPS = {"all": "Todas las que has conservado", "picked": "Selección", "client": "Las que han pedido"}
SHOWN = 12                       # fotos cambiadas a la vista; las demás se cuentan


def when(at: float) -> str:
    d, now = dt.datetime.fromtimestamp(at), dt.datetime.now()
    days = (now.date() - d.date()).days
    return (("hoy" if days == 0 else "ayer") if days in (0, 1) else f"el {d:%d/%m/%Y}") + f" a las {d:%H:%M}"


def crumbs(path: str) -> str:
    return " › ".join([x for x in os.path.normpath(path).split(os.sep) if x][-3:])


def open_folder(path: str) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


class Folders(QWidget):
    """Las carpetas que quedarán: su primera foto, el nombre y cuántas lleva. Pinta y lee solo lo que se ve."""
    ROW = 40

    def __init__(self, thumbs):
        super().__init__()
        self.thumbs, self.items = thumbs, []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        thumbs.ready.connect(lambda _p: self.update())

    def set_items(self, items: list[dict]) -> None:
        self.items = items
        self.setFixedHeight(max(1, len(items) * self.ROW))
        self.setAccessibleDescription("; ".join(f"{x['name']}: {x['photos']}" for x in items))
        self.update()

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        a, b = max(0, e.rect().top() // self.ROW), min(len(self.items), e.rect().bottom() // self.ROW + 1)
        for i in range(a, b):
            x, y = self.items[i], i * self.ROW
            CT.cover(p, QRectF(0, y + 5, 45, 30), self.thumbs.get(x["thumb"]), 4)
            n = str(x["photos"])
            w = p.fontMetrics().horizontalAdvance(n)
            p.setPen(QColor(theme.TEXT_STRONG))
            r = QRectF(56, y, self.width() - 56 - w - 12, self.ROW)
            p.drawText(r, Qt.AlignVCenter, p.fontMetrics().elidedText(x["name"], Qt.ElideRight, int(r.width())))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(0, y, self.width() - 2, self.ROW), Qt.AlignRight | Qt.AlignVCenter, n)
            if i:
                p.setPen(QPen(QColor(theme.LINE), 1))
                p.drawLine(0, y, self.width(), y)


class Marked(CT.PhotoGrid):
    """Fotos con una etiqueta encima («Editada después», «Ya no va»)."""
    GAP, CAP = 12, 0

    def _paint(self, p: QPainter, i: int) -> None:
        t, r = self.tiles[i], self.rect_of(i)
        CT.cover(p, r, self.thumbs.get(t.thumb), 8)
        w = p.fontMetrics().horizontalAdvance(t.caption) + 16
        z = QRectF(r.left() + 6, r.bottom() - 28, min(w, r.width() - 12), 22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(5, 7, 15, 220))
        p.drawRoundedRect(z, 6, 6)
        p.setPen(QColor(theme.TEXT_STRONG))
        p.drawText(z, Qt.AlignCenter, p.fontMetrics().elidedText(t.caption, Qt.ElideRight, int(z.width()) - 8))


class Shows(CT.PhotoGrid):
    """«¿Sale…?»: cada foto con su momento y dos botones, Sale y No sale. `said(clave, sí o no)`. Con el teclado, S y N."""
    said = Signal(str, bool)
    GAP, CAP = 12, 62

    def __init__(self, thumbs, accent: str, min_w: int):
        super().__init__(thumbs, accent, min_w)
        self.on_text = max((theme.CHROME, theme.TEXT_STRONG), key=lambda c: VK.contrast(c, accent))

    def buttons(self, i: int) -> dict:
        r = self.rect_of(i)
        y = r.bottom() + 28
        return {"yes": QRectF(r.left() + 10, y, 54, 26), "no": QRectF(r.left() + 70, y, 72, 26)}

    def index_at(self, pos) -> int:                    # la tarjeta entera, no solo la foto
        return next((i for i in range(len(self.tiles)) if self.rect_of(i).adjusted(0, 0, 0, self.CAP).contains(pos)), -1)

    def _paint(self, p: QPainter, i: int) -> None:
        t, r = self.tiles[i], self.rect_of(i)
        yes, no = t.state == "yes", t.state == "no"
        box = r.adjusted(.5, .5, -.5, self.CAP - .5)
        p.setPen(QPen(QColor(theme.DANGER if yes else theme.TEXT_SOFT if i == self.focus and self.hasFocus() else theme.LINE), 1))
        p.setBrush(QColor(theme.SURFACE_2))
        p.drawRoundedRect(box, 9, 9)
        CT.cover(p, r.adjusted(1, 1, -1, 0), self.thumbs.get(t.thumb), 8)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(r.left() + 10, r.bottom() + 5, r.width() - 20, 20), Qt.AlignVCenter,
                   p.fontMetrics().elidedText(t.caption, Qt.ElideRight, int(r.width()) - 20))
        for k, z in self.buttons(i).items():
            on = yes if k == "yes" else no
            p.setPen(QPen(self.accent if on else QColor(theme.LINE), 1))
            p.setBrush(self.accent if on else QColor(theme.SURFACE_3))
            p.drawRoundedRect(z, 13, 13)
            p.setPen(QColor(self.on_text if on else theme.TEXT_SOFT))
            p.drawText(z, Qt.AlignCenter, "Sale" if k == "yes" else "No sale")

    def mouseMoveEvent(self, e) -> None:
        self.setCursor(Qt.PointingHandCursor if self.index_at(e.position()) >= 0 else Qt.ArrowCursor)

    def mousePressEvent(self, e) -> None:
        i, z = self.zone_at(e.position())
        if i < 0 or e.button() != Qt.LeftButton:
            return
        self.focus = i
        self.update()
        self.said.emit(self.tiles[i].key, z == "yes") if z else self.opened.emit(self.tiles[i].key)

    def keyPressEvent(self, e) -> None:
        if 0 <= self.focus < len(self.tiles) and e.key() in (Qt.Key_S, Qt.Key_N) and not e.modifiers():
            self.said.emit(self.tiles[self.focus].key, e.key() == Qt.Key_S)
        elif e.key() not in (Qt.Key_P, Qt.Key_X):
            super().keyPressEvent(e)


class Big(QDialog):
    """Una foto en grande para mirar si alguien sale."""

    def __init__(self, parent, name: str):
        super().__init__(parent)
        self.setWindowTitle(f"¿Sale {name}?")
        self.resize(1000, 720)
        v = QVBoxLayout(self)
        self.pic = QLabel("Abriendo la foto…")
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setMinimumSize(300, 200)
        v.addWidget(self.pic, 1)
        h = QHBoxLayout()
        self.cap = _label("", "muted", False)
        h.addWidget(self.cap, 1)
        self.answer: bool | None = None
        for t, val in (("Sale", True), ("No sale", False)):
            b = VK.button(t, "ghost")
            b.clicked.connect(lambda _=False, x=val: self._say(x))
            h.addWidget(b)
        v.addLayout(h)
        self.img = QImage()
        self.large = CT.Large(self)
        self.large.ready.connect(self._got)

    def ask(self, row: dict) -> None:
        self.cap.setText(row.get("title") or row["name"])
        self.large.ask(row["key"], row["path"], CD._delivered(row))

    def _got(self, _key: str, img: QImage) -> None:
        self.img = img
        self._fit()

    def _fit(self) -> None:
        if not self.img.isNull():
            from PySide6.QtGui import QPixmap
            self.pic.setPixmap(QPixmap.fromImage(self.img.scaled(self.pic.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit()

    def _say(self, val: bool) -> None:
        self.answer = val
        self.accept()


class DeliverySection(QObject):
    drive_factory = None          # pruebas: función que da el Drive simulado
    share_dialog = None           # pruebas: función(datos) → resultado de la ventana, o None si se cancela
    ask_folder = None             # pruebas: función() → carpeta elegida, o ""
    trash = None                  # pruebas: función(rutas) en lugar de la Papelera

    def __init__(self, view):
        super().__init__(view)
        self.v, self.sel = view, view.selection
        self.sync = False
        self.job: _Job | None = None
        self.reader: _Job | None = None
        self.gen = 0
        self.info: dict | None = None             # lo leído de los archivos (`_read`)
        self.doc_id = ""
        self.screen = "prepare"
        self.back = "prepare"                     # adónde vuelve «Volver a la entrega»
        self.editing = False                      # cambiando lo que lleva una entrega ya hecha
        self.pid = ""                             # persona de «¿Sale…?»
        self.dest = ""
        self.page = self._build()
        self.sel.loaded.connect(self._loaded)

    @property
    def doc(self) -> dict | None:
        return self.v.doc

    # ------------------------------------------------------------------ construcción
    def _build(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.stack = QStackedWidget()
        self.screens = {}
        for k, fn in (("prepare", self._b_prepare), ("who", self._b_who), ("list", self._b_list), ("ready", self._b_ready)):
            area, lay = _scroll((24, 20, 24, 24))
            fn(lay)
            lay.addStretch(1)
            self.screens[k] = area
            self.stack.addWidget(area)
        root.addWidget(self.stack, 1)
        self.run = Notice("ok", "Parar", self.halt)              # lo que está en marcha, en cualquier pantalla
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        box = QVBoxLayout()
        box.setContentsMargins(24, 0, 24, 14)
        box.setSpacing(4)
        box.addWidget(self.run)
        box.addWidget(self.bar)
        root.addLayout(box)
        self.run.hide()
        self.bar.hide()
        return w

    def _head(self, lay, title: str, *right) -> tuple[QLabel, QLabel]:
        h = QHBoxLayout()
        h.setSpacing(10)
        t = _label(title, "", False)
        t.setObjectName("h1")
        h.addWidget(t)
        sub = _label("", "muted", False)
        sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        h.addWidget(sub, 1)
        for b in right:
            h.addWidget(b)
        lay.addLayout(h)
        return t, sub

    @staticmethod
    def _cap(t: str) -> QLabel:
        lab = QLabel(t.upper())
        lab.setObjectName("cardTitle")
        return lab

    def _b_prepare(self, lay) -> None:
        self.b_keep = VK.button("‹ Dejarla como estaba", "ghost")
        self.b_keep.clicked.connect(self._leave_editing)
        self.b_make = VK.button("Preparar la entrega", "primary")
        self.b_make.clicked.connect(lambda: self.prepare())
        _t, self.p_sub = self._head(lay, "Entrega", self.b_keep, self.b_make)
        cols = QHBoxLayout()
        cols.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(self._cap("Qué fotos"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.chips, grp = {}, QButtonGroup(self)
        for k, t in CHIPS.items():
            b = QPushButton(t)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False: self._look())
            grp.addButton(b)
            row.addWidget(b)
            self.chips[k] = b
        self.chips["all"].setChecked(True)
        row.addStretch(1)
        left.addLayout(row)
        left.addWidget(self._cap("Qué lleva"))
        card = VK.Card()
        self.opts, self.opt_note = {}, {}
        for k, t, n in (("full", "Fotos a tamaño completo", "una carpeta por momento"),
                        ("web", "Una copia para el móvil", f"{CF.WEB_PX} px"), ("album", "El álbum en PDF", ""),
                        ("pack", "Un ZIP con todo", "ocupa el doble")):
            r = QHBoxLayout()
            c = QCheckBox(t)
            c.setChecked(k in ("full", "web"))
            c.clicked.connect(lambda _=False: self._look())
            r.addWidget(c, 1)
            self.opt_note[k] = _label(n, "muted", False)
            r.addWidget(self.opt_note[k])
            card.add(r)
            self.opts[k] = c
        self.opts["full"].setEnabled(False)
        self.opts["full"].setToolTip("Siempre van: es la entrega")
        left.addWidget(card)
        left.addWidget(self._cap("Dónde"))
        card = VK.Card()
        r = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(I.icon("folder", 18).pixmap(18, 18))
        r.addWidget(ic)
        self.where = _label("", "", True)
        r.addWidget(self.where, 1)
        self.b_where = VK.button("Cambiar…", "ghost")
        self.b_where.clicked.connect(lambda: self.choose())
        r.addWidget(self.b_where)
        card.add(r)
        left.addWidget(card)
        self.room = _label("", "muted")
        left.addWidget(self.room)
        self.n_room = Notice("warn")
        left.addWidget(self.n_room)
        self.before = QVBoxLayout()
        self.before.setSpacing(10)
        left.addLayout(self.before)
        left.addWidget(_label("Son copias. Los originales no se tocan.", "muted"))
        left.addStretch(1)
        cols.addLayout(left, 1)
        side = QVBoxLayout()
        side.setSpacing(10)
        side.addWidget(self._cap("Así quedan las carpetas"))
        card = VK.Card()
        self.folders = Folders(self.sel.thumbs)
        card.add(self.folders)
        self.no_folders = card.add(_label("", "muted"))
        side.addWidget(card)
        side.addStretch(1)
        sw = QWidget()
        sw.setLayout(side)
        side.setContentsMargins(0, 0, 0, 0)
        sw.setFixedWidth(330)
        cols.addWidget(sw)
        lay.addLayout(cols)

    def _b_who(self, lay) -> None:
        b = VK.button("‹ Volver a la entrega", "ghost")
        b.clicked.connect(self.leave_who)
        self.b_done = VK.button("Listo", "primary")
        self.b_done.clicked.connect(self.next_who)
        self.w_t, sub = self._head(lay, "", b, self.b_done)
        sub.setText("Solo hace falta para mandarla con un enlace")
        self.w_note = _label("", "")
        lay.addWidget(self.w_note)
        self.shows = Shows(self.sel.thumbs, VK.active_colors(VK._ws("celebration"))["color"], 200)
        self.shows.said.connect(self.answer)
        self.shows.opened.connect(self.enlarge)
        lay.addWidget(self.shows)
        r = QHBoxLayout()
        r.setSpacing(12)
        self.w_out = Notice("error")
        self.w_left = Notice("warn", "No sale en ninguna de esas", self.none_left)
        r.addWidget(self.w_out, 1)
        r.addWidget(self.w_left, 1)
        lay.addLayout(r)
        self.w_cap = self._cap("Si cambia de idea")
        lay.addWidget(self.w_cap)
        self.w_yes = Notice("ok", "Ir a Privacidad", lambda: self.v.show_section("privacy"))
        lay.addWidget(self.w_yes)

    def _b_list(self, lay) -> None:
        b = VK.button("‹ Volver a la entrega", "ghost")
        b.clicked.connect(lambda: self.show(self.back))
        self.l_t, self.l_sub = self._head(lay, "", b)
        self.l_grid = CT.PhotoGrid(self.sel.thumbs, theme.ACCENT, 170)
        self.l_grid.opened.connect(self.open_photo)
        lay.addWidget(self.l_grid)

    def _b_ready(self, lay) -> None:
        self.b_edit = VK.button("Cambiar lo que lleva…", "ghost")
        self.b_edit.clicked.connect(self.edit)
        self.b_update = VK.button("Ponerla al día", "primary")
        self.b_update.clicked.connect(lambda: self.prepare(update=True))
        _t, self.r_sub = self._head(lay, "Entrega", self.b_edit, self.b_update)
        self.r_ok = Notice("ok", "Abrir la carpeta", self.open_dest)
        lay.addWidget(self.r_ok)
        self.r_gone = Notice("warn", "Prepararla otra vez", self.edit)
        lay.addWidget(self.r_gone)
        self.r_room = Notice("warn", "Elegir otra carpeta…", self.edit)
        self.r_touch = Notice("warn")
        self.r_cap = self._cap("")
        lay.addWidget(self.r_cap)
        self.changed = Marked(self.sel.thumbs, theme.ACCENT, 150)
        lay.addWidget(self.changed)
        self.r_note = _label("", "muted")
        lay.addWidget(self.r_note)
        lay.addWidget(self.r_room)
        lay.addWidget(self.r_touch)
        self.c_drive = VK.Card()
        r = QHBoxLayout()
        r.setSpacing(12)
        ic = QLabel()
        ic.setPixmap(I.icon("send", 20, VK.active_colors(VK._ws("celebration"))["color"]).pixmap(20, 20))
        r.addWidget(ic)
        v = QVBoxLayout()
        v.setSpacing(2)
        v.addWidget(_label("Mandarla por Google Drive", "h2"))
        self.d_sub = _label("", "muted")
        v.addWidget(self.d_sub)
        r.addLayout(v, 1)
        self.b_copy = VK.button("Copiar el enlace", "ghost", "paste")
        self.b_copy.clicked.connect(self.copy_link)
        r.addWidget(self.b_copy)
        self.b_links = VK.button("Enlaces compartidos ›", "ghost", None, "Alargarlo o quitar el acceso")
        self.b_links.clicked.connect(self._open_links)
        r.addWidget(self.b_links)
        self.b_share = VK.button("Subir y copiar el enlace…", "ghost")
        self.b_share.clicked.connect(lambda: self.share())
        r.addWidget(self.b_share)
        self.c_drive.add(r)
        self.d_bad = self.c_drive.add(Notice("warn", "Enlaces compartidos ›", self._open_links))
        self.d_doubt = self.c_drive.add(Notice("warn", "Contestar", lambda: self.ask_who()))
        self.d_out = self.c_drive.add(Notice("plain", "Verlo", lambda: self.ask_who()))
        self.d_album = self.c_drive.add(Notice("warn"))
        self.r_what = self._cap("Lo que lleva")
        self.r_wall = WC.Cards(VK.space_color(VK._ws("celebration")), self.sel.thumbs, "Lo que lleva la entrega")
        self.r_wall.setMinimumHeight(280)
        self.r_wall.setToolTip("Doble clic: abrir la carpeta")
        self.r_wall.opened.connect(lambda _i: self.open_dest())
        self.d_cut = self.c_drive.add(Notice("warn", "Seguir", lambda: self.share(again=True)))
        lay.addWidget(self.c_drive)
        lay.addWidget(self.r_what)
        lay.addWidget(self.r_wall, 100)

    # ------------------------------------------------------------------ leer
    def entry(self) -> dict | None:
        return CF.last_of(self.doc) if self.doc else None

    def reload(self) -> None:
        """Al entrar o al deshacer: la Selección lee lo de Events (en su hilo) y avisa."""
        if self.doc is not None:
            if self.doc["id"] != self.doc_id:
                self.doc_id, self.info, self.editing, self.pid = self.doc["id"], None, False, ""
                self._from_entry()
                self.show("ready" if self.entry() else "prepare")
            self.sel.reload()

    def _from_entry(self) -> None:
        """Las opciones de la última vez; sin entrega, las de partida."""
        e = self.entry() or {}
        kinds = {f["kind"] for f in e.get("files") or []}
        self.dest = e.get("dest") or CF.base_dir(self.doc)
        self.chips[e.get("scope") if e.get("scope") in CHIPS else "all"].setChecked(True)
        self.opts["web"].setChecked("web" in kinds or not e)
        self.opts["pack"].setChecked("zip" in kinds)
        self.opts["album"].setChecked("album" in kinds or not e and bool(CA.entry_of(self.doc)) and not CA.pdf_blocked())

    def _loaded(self) -> None:
        if self.v.frame.current() == "delivery":
            self._look()

    def scope(self) -> str:
        return next(k for k, b in self.chips.items() if b.isChecked())

    def want(self, k: str) -> bool:
        """Lo que se quiere que lleve. No vale mirar si la casilla está en gris: también lo está mientras se prepara, y al poner
        al día la entrega se quitaban la copia para el móvil y el ZIP."""
        return self.opts[k].isChecked() and (k != "album" or bool(CA.entry_of(self.doc)) and not CA.pdf_blocked())

    def _look(self) -> None:
        """Vuelve a mirar los archivos con las opciones de ahora, en un hilo. Solo vale lo último pedido."""
        if self.doc is None:
            return
        self.gen += 1
        self.refresh()
        if self.reader is not None:                          # al acabar, vuelve a mirar
            return
        gen, cfg, doc = self.gen, self.v.cfg, copy.deepcopy(self.doc)
        photos, assigned, kinds = list(self.sel.photos), dict(self.sel.assigned), self.sel._kinds()
        scope, dest, web, pack = self.scope(), self.dest, self.want("web"), self.want("pack")
        j = self.reader = _Job(lambda _p, _c: self._read(cfg, doc, photos, assigned, kinds, scope, dest, web, pack))
        if self.sync:
            j.run()
            self._read_done(j, gen, doc["id"])
        else:
            j.finished.connect(lambda: self._read_done(j, gen, doc["id"]))
            j.start()

    @staticmethod
    def _read(cfg, doc, photos, assigned, kinds, scope, dest, web, pack) -> dict:
        sets = {k: CF.scope_rows(doc, photos, assigned, kinds, k) for k in CHIPS}
        rows = sets[scope]
        every = {p["key"]: r for p in photos if (r := CD.row_of(doc, p, assigned.get(p["key"]) or "", ""))}
        for rs in sets.values():
            every.update({r["key"]: r for r in rs})
        e = CF.last_of(doc, dest)
        import celebration.photos as CPH
        out = {"lost": CPH.lost_text(doc), "counts": {k: len(v) for k, v in sets.items()}, "rows": rows, "every": every, "look": CF.look(doc, rows),
               "folders": CF.outline(rows), "pv": None, "error": "", "album": 0, "album_error": "", "album_new": False}
        try:
            out["pv"] = CF.preview(doc, rows, dest, web, pack)
        except (CD.NotAllowed, OSError) as x:
            out["error"] = claro(x)
        a = CA.entry_of(doc)
        if a:
            try:
                al = CA.Album.open(cfg, a)
                out["album"] = len(al.d["pages"])
                f = CF.album_file(e or {})
                out["album_new"] = bool(f and f.get("sig") != str(al.stamp))
            except (CA.AlbumError, OSError, ValueError) as x:
                out["album_error"] = claro(x)
        if e:
            st = out["link"] = CF.link_state(cfg, doc, rows, e, every)
            ask = {r["key"] for _p, rs in st["doubt"] for r in rs}
            no = {r["key"] for r, _w in st["out"] if CD.finished(r)[0] != "missing"}
            sent = set(e.get("sent") or [])
            st["exposed"] = [k for k in sent if k in no or k in ask]
            st["exposed_album"] = "album" in sent and bool(st["album"])
        return out

    def _read_done(self, j: _Job, gen: int, doc_id: str) -> None:
        self.reader = None
        if self.doc is None:
            return
        if gen != self.gen or doc_id != self.doc["id"]:
            return self._look()
        if j.error:
            self.info = None
            self.p_sub.setText("No se han podido leer las fotos: " + j.error)
            return
        self.info = j.result
        self.refresh()

    # ------------------------------------------------------------------ pintar
    def show(self, k: str) -> None:
        self.screen = k
        self.stack.setCurrentWidget(self.screens[k])
        self.refresh()

    def _who(self) -> str:
        return "la pareja" if self.doc["type"] == "boda" else "el cliente"

    def refresh(self) -> None:
        if self.doc is None:
            return
        if self.screen == "prepare" and self.entry() and not self.editing:
            self.screen = "ready"
        elif self.screen == "ready" and not self.entry():       # sin entrega ya no hay nada que enseñar ahí
            self.screen = "prepare"
        self.stack.setCurrentWidget(self.screens[self.screen])
        {"prepare": self._f_prepare, "who": self._f_who, "list": lambda: None, "ready": self._f_ready}[self.screen]()
        self._f_run()

    def _f_prepare(self) -> None:
        x, idle = self.info, self.job is None
        self.p_sub.setText("Las fotos acabadas, para dárselas " + ("a la pareja" if self.doc["type"] == "boda" else "al cliente")
                           if x else "Leyendo las fotos…")
        self.b_keep.setVisible(self.entry() is not None)
        for k, b in self.chips.items():
            n = x["counts"][k] if x else 0
            b.setText(f"{CHIPS[k]}  {n}" if x else CHIPS[k])
            b.setEnabled(idle and (n > 0 or b.isChecked() or not x))
        why = CA.pdf_blocked() or ((x["album_error"] if x else "") if CA.entry_of(self.doc) else "aún no lo has hecho")
        self.opts["album"].setEnabled(idle and not why)
        self.opt_note["album"].setText((why if len(why) < 40 else "ahora no se puede") if why else
                                       _n(x["album"], "página", "páginas") if x else "")
        self.opt_note["album"].setToolTip(why)
        for k in ("web", "pack"):
            self.opts[k].setEnabled(idle)
        self.b_where.setEnabled(idle)
        self.where.setText(crumbs(self.dest))
        self.where.setToolTip(self.dest)
        pv = x and x["pv"]
        self.room.setText((f"Unos {gb(pv['bytes'])}. En el disco quedan {gb(pv['free'])}." if pv["bytes"] else
                           "Ya está todo: no hay que escribir ninguna foto.") if pv and x["rows"] else "")
        self.n_room.say("No se puede guardar ahí" if x and x["error"] else "No cabe en el disco" if pv and not pv["fits"] else "",
                        x["error"] if x and x["error"] else
                        f"Faltan {gb(pv['missing_bytes'])}. Elige otra carpeta: no se deja nada a medias." if pv else "")
        VK.clear_layout(self.before)
        if x and x["lost"]:
            self.n_room.say("Faltan fotos", x["lost"])
        rows = self._warnings() if x else []
        if rows:
            self.before.addWidget(self._cap("Antes de prepararla"))
            for w in rows:
                self.before.addWidget(w)
        self.folders.set_items(x["folders"] if x else [])
        none = bool(x) and not x["rows"]
        self.no_folders.setText("No hay fotos que entregar. Enlaza las sesiones en «Fotos» o elige otras arriba." if none else "")
        self.no_folders.setVisible(none)
        self.b_make.setEnabled(bool(idle and pv and pv["fits"] and x["rows"] and not x["lost"]))

    def _warnings(self) -> list[Notice]:
        x, out = self.info, []

        def add(title, text, button="", fn=None):
            n = Notice("warn", button, fn)
            n.say(title, text)
            out.append(n)
        k = x["look"]
        if k["base"]:
            t = f"{_n(len(k['base']))} sin editar"
            add(t, "Sale con el revelado de partida." if len(k["base"]) == 1 else "Salen con el revelado de partida.",
                "Verla" if len(k["base"]) == 1 else "Verlas",
                lambda: self.see(t, "Pulsa una para abrirla en STUDIO.", k["base"]))
        if k["missing"]:
            t = f"{_n(len(k['missing']))} que no se {'encuentra' if len(k['missing']) == 1 else 'encuentran'}"
            add(t, "No está ni el original ni la foto editada: no irán en la entrega.", "Verla" if len(k["missing"]) == 1 else "Verlas",
                lambda: self.see(t, "Conecta el disco donde estaban y vuelve a entrar aquí.", k["missing"]))
        for p, rs in k["people"]:
            add(f"{p['name']} no ha dado permiso de imagen y puede salir en {len(rs)}" if CD.why_not(p, "mail") == "no da permiso"
                else f"{p['name']} es menor, falta su permiso firmado y puede salir en {len(rs)}",
                f"Entregarlas {'a la pareja' if self.doc['type'] == 'boda' else 'al cliente'} en mano es privado: es un aviso y "
                "decides tú.", "Verla" if len(rs) == 1 else "Verlas", lambda i=p["id"]: self.ask_who(i))
        pv = x["pv"]
        if pv and pv["touched"]:
            add(*self._touched(pv))
        if pv and self.entry():
            gone = [_n(len(pv["gone"]), "foto que ya no va", "fotos que ya no van")] if pv["gone"] else []
            have = {f["kind"] for f in (CF.last_of(self.doc, self.dest) or {}).get("files") or []}
            gone += [t for kind, opt, t in (("web", "web", "la copia para el móvil"), ("album", "album", "el álbum en PDF"),
                                            ("zip", "pack", "el ZIP")) if kind in have and not self.want(opt)]
            if gone:
                add("De la entrega anterior sobra: " + ", ".join(gone), "Va a la Papelera, si nadie lo ha tocado.")
        return out

    @staticmethod
    def _touched(pv: dict) -> tuple[str, str]:
        n = len(pv["touched"])
        return (f"Ya tocaste {_n(n, 'archivo', 'archivos')} de esa carpeta",
                ("No se pisa ni se borra" if n == 1 else "No se pisan ni se borran") + ": lo nuevo se guarda al lado.")

    def changes(self) -> list[CT.Tile]:
        x = self.info
        if not x or not x["pv"]:
            return []
        had = {f["source"] for f in (self.entry() or {}).get("files") or []}
        out = [(k, "Editada después") for k in x["pv"]["edited"]]
        out += [(k, "Falta en la carpeta" if k in had else "Nueva") for k in x["pv"]["new"]]
        th = {r["key"]: r["thumb"] for r in x["every"].values()}
        return [CT.Tile(k, th.get(k, ""), "plain", t, actions=False) for k, t in out] + \
            [CT.Tile(f["source"], th.get(f["source"]) or f["path"], "plain", "Ya no va", actions=False) for f in x["pv"]["gone"]]

    def _f_ready(self) -> None:
        e, x, idle = self.entry(), self.info, self.job is None
        there = os.path.isdir(e["dest"])
        kinds = {f["kind"] for f in e["files"]}
        size = sum(f["size"] for f in e["files"])
        n = len({os.path.dirname(f["path"]) for f in e["files"] if f["kind"] == "full"})
        self.r_ok.say(f"Preparada {when(e['at'])}" if there else "", " · ".join(
            [f"{_n(e['photos'])} en {_n(n, 'carpeta', 'carpetas')}"] + [t for k, t in (
                ("web", "copia para el móvil"), ("album", "álbum en PDF"), ("zip", "ZIP")) if k in kinds] + [gb(size)]))
        self.r_ok.setToolTip(e["dest"])
        self.r_gone.say("" if there else "No encuentro la carpeta de la entrega",
                        f"Estaba en {e['dest']}. Conecta ese disco o prepárala otra vez.")
        lost = x["lost"] if x else ""
        ts = self.changes() if there and not lost else []
        album = bool(there and x and x["album_new"])
        news = bool(ts or album) and not lost
        self.r_sub.setText("Faltan fotos" if lost else "" if not there else "Leyendo las fotos…" if x is None else
                           "Hay cambios desde que la preparaste" if news else "Está al día")
        fs = x["folders"] if x and there else []
        self.r_wall.fill([WC.Item(str(i), f["name"], CM.count(f["photos"], "foto"), pic=f["thumb"]) for i, f in enumerate(fs)])
        self.r_what.setVisible(bool(fs))
        self.r_wall.setVisible(bool(fs))
        self.b_edit.setEnabled(idle)
        self.b_edit.setVisible(there)
        pv = x and x["pv"]
        self.b_update.setVisible(news)
        self.b_update.setEnabled(bool(idle and pv and pv["fits"] and x["rows"]))
        self.r_cap.setText(f"HA CAMBIADO DESDE ENTONCES · {_n(len(ts)).upper()}")
        self.changed.set_tiles(ts[:SHOWN])
        for w in (self.r_cap, self.changed):
            w.setVisible(bool(ts))
        redo, gone = sum(t.caption != "Ya no va" for t in ts), sum(t.caption == "Ya no va" for t in ts)
        bits = ([f"Y {len(ts) - SHOWN} más."] if len(ts) > SHOWN else []) + \
            ([f"Solo se {'hace' if redo == 1 else 'hacen'} {'esa' if redo == 1 else 'esas'} {redo}."] if redo else []) + \
            ([f"{'La que sobra va' if gone == 1 else f'Las {gone} que sobran van'} a la Papelera, si nadie "
              f"{'la' if gone == 1 else 'las'} ha tocado."] if gone else []) + \
            (["El álbum también ha cambiado."] if album else [])
        self.r_note.setText(lost or " ".join(bits))
        self.r_note.setVisible(news or bool(lost))
        short = bool(pv and news and not pv["fits"])
        self.r_room.say("No cabe en el disco" if short else "",
                        f"Faltan {gb(pv['missing_bytes'])}. Elige otra carpeta: no se deja nada a medias." if short else "")
        self.r_touch.say(*(self._touched(pv) if there and pv and pv["touched"] else ("",)))
        self._f_drive(e, there and x is not None)

    def _f_drive(self, e: dict, ready: bool) -> None:
        self.c_drive.setVisible(ready)
        if not ready:
            return
        st, idle = self.info.get("link") or {}, self.job is None
        rec = self.link()
        until = rec and rec["status"]["expires"]
        if rec:
            self.d_sub.setText("Compartida" + (f" hasta el {dt.datetime.fromtimestamp(until):%d/%m/%Y}." if until else
                                               ", sin caducidad.") + " Al volver a subirla, el enlace es el mismo.")
        else:
            import share_core as SC
            days = SC.default_days("delivery", self.v.cfg)
            self.d_sub.setText("A su tamaño y sin marca de agua. El enlace " + (f"dura {days} días y lo puedes alargar." if days
                                                                                 else "no caduca."))
        self.b_copy.setVisible(bool(rec and rec.get("url")))
        self.b_links.setVisible(rec is not None)
        doubt, out = st.get("doubt") or [], st.get("out") or []
        bad = (st.get("exposed") or []) if rec else []
        ab = bool(rec and st.get("exposed_album"))
        what = " y ".join(([_n(len(bad))] if bad else []) + (["el álbum en PDF"] if ab else []))
        self.d_bad.say(f"En el enlace ya hay algo que hoy no podría salir: {what}" if what else "",
                       ("Di quién sale y vuelve a subirla: se quita del enlace. " if doubt else "Vuelve a subirla y se quita del "
                        "enlace. ") + "Si no puede esperar, quita el acceso en «Enlaces compartidos».")
        self.b_share.setText("Volver a subirla…" if rec else "Subir y copiar el enlace…")
        self.b_share.setEnabled(bool(idle and st.get("ok") and not doubt and not self.info["lost"]))
        self.b_share.setToolTip(self.info["lost"] or ("Antes, di quién sale" if doubt else ""))
        if doubt:
            who, rs = doubt[0]
            said = [r for p, a in self.persons() if p["id"] == who["id"] for r in a if self.said(r["key"], p["id"]) is not None]
            yes = sum(self.said(r["key"], who["id"]) is True for r in said)
            more = f"Y falta {', '.join(p['name'] for p, _r in doubt[1:4])}." if len(doubt) > 1 else ""
            self.d_doubt.say(f"Antes de subir, di si {who['name']} sale en {_n(len(rs))}", " ".join(x for x in (
                (f"Ya has contestado {len(said)}: " + ("no sale en ninguna." if not yes else
                 f"sale en {yes} y {'esa no irá' if yes == 1 else 'esas no irán'} en el enlace.")) if said else "", more) if x))
        else:
            self.d_doubt.say("")
        why = sorted({w for _r, w in out})
        self.d_out.say(f"{_n(len(out))} no {'irá' if len(out) == 1 else 'irán'} en el enlace" if out and not doubt else "",
                       " ".join(why[:3]) + (f" Y {len(why) - 3} motivos más." if len(why) > 3 else ""))
        self.d_out.b.setVisible(bool(out and self.persons()))
        no = st.get("album") if not doubt else ""
        self.d_album.say("El álbum en PDF no irá en el enlace" if no else "", (no[:1].upper() + no[1:] + ("" if no.endswith(".")
                         else ".")) if no else "")
        cut = e.get("cut") and idle
        self.d_cut.say("Subida a medias" + (f" · {e['cut']['done']} de {e['cut']['total']}" if e["cut"].get("total") else "")
                       if cut else "", "Sigue por donde iba: lo que ya está arriba no se repite." +
                       ("" if rec else " Hasta que acabe no hay enlace y nadie la ve."))
        self.d_cut.b.setEnabled(not doubt and not self.info["lost"])

    def link(self) -> dict | None:
        import workspaces.photo_delivery as FD
        return next((r for r in FD.links(self.v.cfg, CD.MODULE, [CF.ref_of(self.doc)]) if r["revoked_at"] is None), None)

    # ------------------------------------------------------------------ ver y contestar
    def see(self, title: str, sub: str, rows: list[dict]) -> None:
        self.back = "prepare"
        self.l_t.setText(title)
        self.l_sub.setText(sub)
        self.l_grid.set_tiles([CT.Tile(r["key"], r["thumb"], "plain", r["title"], actions=False) for r in rows])
        self.show("list")

    def open_photo(self, key: str) -> None:
        r, h = (self.info or {"every": {}})["every"].get(key), self.v.host
        if r and os.path.isfile(r["path"]) and h is not None and hasattr(h, "open_in"):
            h.open_in("studio", r["path"], "ws:celebration", True)

    def persons(self) -> list:
        x = self.info
        return CF.who_rows(self.doc, CF.link_rows(self.entry(), x["rows"], x["every"])) if x else []

    def said(self, key: str, pid: str):
        return (self.doc.get("who") or {}).get(key, {}).get(pid)

    def _left(self, pid: str, rows: list[dict]) -> list[dict]:
        return [r for r in rows if self.said(r["key"], pid) is None]

    def ask_who(self, pid: str = "") -> None:
        ps = self.persons()
        if not ps:
            return
        self.pid = pid or next((p["id"] for p, rs in ps if self._left(p["id"], rs)), ps[0][0]["id"])
        if self.screen != "who":
            self.back = self.screen
        self.show("who")

    def _f_who(self) -> None:
        ps = {p["id"]: (p, rs) for p, rs in self.persons()}
        if self.pid not in ps:                               # dio su permiso, o ya no está
            if self.info is not None:
                self.leave_who()
            return
        p, rs = ps[self.pid]
        names = {m["id"]: m["name"] for m in self.doc["moments"]}
        n = len(rs)
        self.w_t.setText(f"¿Sale {p['name']}?")
        self.w_note.setText(f"{'Estaba en este momento' if len({r['moment'] for r in rs}) == 1 else 'Estaba en estos momentos'} y "
                            + ("deja que se entreguen sus fotos, pero no que se publiquen" if CM.consent_state(p) == "private"
                               else "es menor y falta su permiso firmado" if CD.why_not(p) != "no da permiso" else
                               "no ha dado permiso de imagen") +
                            ". PhootFlow no reconoce caras aquí: míralas y dilo tú. Pulsa una foto para verla en grande.")
        st = {True: "yes", False: "no", None: "ask"}
        self.shows.set_tiles([CT.Tile(r["key"], r["thumb"], st[self.said(r["key"], p["id"])], names.get(r["moment"], CF.LOOSE),
                                      actions=False) for r in rs])
        yes, left = sum(self.said(r["key"], p["id"]) is True for r in rs), self._left(p["id"], rs)
        who = "la pareja" if self.doc["type"] == "boda" else "el cliente"
        self.w_out.say(f"{_n(yes)} no {'irá' if yes == 1 else 'irán'} en el enlace" if yes else "",
                       f"{p['name'].split()[0]} sale en {'ella' if yes == 1 else 'ellas'}. En la carpeta para {who} sí "
                       f"{'puede' if yes == 1 else 'pueden'} estar.")
        self.w_left.say(f"{_n(len(left))} por contestar" if left else "", "Hasta que lo digas no se sube nada.")
        self.w_yes.say(f"{p['name'].split()[0]} da su permiso",
                       f"Se apunta en Privacidad y {'esa vuelve' if n == 1 else f'las {n} vuelven'} a la entrega.")
        others = [i for i, (_p, r) in ps.items() if i != self.pid and self._left(i, r)]
        self.b_done.setText("Siguiente persona ›" if others and not left else "Listo")

    def answer(self, key: str, shows: bool) -> None:
        CD.answer(self.doc, [key], self.pid, shows)
        self._answered()

    def none_left(self) -> None:
        ps = {p["id"]: (p, rs) for p, rs in self.persons()}
        p, rs = ps[self.pid]
        left = self._left(self.pid, rs)
        if left and self.v._ask(f"¿Seguro que {p['name']} no sale en {'esa foto' if len(left) == 1 else f'ninguna de esas {len(left)}'}? "
                                "Podrán ir en el enlace."):
            CD.answer(self.doc, [r["key"] for r in left], self.pid, False)
            self._answered()

    def _answered(self) -> None:
        self.v._changed("Decir quién sale")
        self._f_who()

    def enlarge(self, key: str) -> None:
        r = self.info["every"].get(key)
        p = CM.item(self.doc, "participants", self.pid)
        if r is None or p is None:
            return
        d = Big(self.page, p["name"])
        d.ask(r)
        if d.exec() == QDialog.Accepted and d.answer is not None:
            self.answer(key, d.answer)

    def next_who(self) -> None:
        nxt = next((p["id"] for p, rs in self.persons() if p["id"] != self.pid and self._left(p["id"], rs)), "")
        rs = dict((p["id"], r) for p, r in self.persons()).get(self.pid, [])
        if nxt and not self._left(self.pid, rs):
            self.pid = nxt
            return self._f_who()
        self.leave_who()

    def leave_who(self) -> None:
        self.screen = self.back if self.back != "who" else "prepare"
        self._look()

    # ------------------------------------------------------------------ preparar
    def edit(self) -> None:
        self.editing = True
        self.screen = "prepare"
        self._look()

    def _leave_editing(self) -> None:
        self.editing = False
        self._from_entry()
        self.screen = "ready"
        self.info = None
        self._look()

    def choose(self) -> None:
        up = self.dest
        while up and not os.path.isdir(up) and os.path.dirname(up) != up:
            up = os.path.dirname(up)
        d = self.ask_folder() if self.ask_folder is not None else QFileDialog.getExistingDirectory(
            self.page, "Dónde guardar la entrega", up)
        if not d:
            return
        d, name = os.path.normpath(d), CF.clean_name(self.doc["name"])
        mine = CF.last_of(self.doc, d) is not None or os.path.basename(d) == name
        try:
            mine = mine or not os.listdir(d)
        except OSError:
            pass
        self.dest = d if mine else os.path.join(d, name)     # en una con cosas dentro, una carpeta para la entrega
        self._look()

    def prepare(self, update: bool = False) -> None:
        x = self.info
        if self.job is not None or not x or not x["rows"] or not x["pv"] or x["lost"]:
            return
        cfg, snap, did = self.v.cfg, copy.deepcopy(self.doc), self.doc["id"]
        rows, scope, dest, web, pack, album = x["rows"], self.scope(), self.dest, self.want("web"), self.want("pack"), None
        if self.want("album") or update and self.opts["album"].isChecked():
            try:
                album = CA.Album.open(cfg, CA.entry_of(self.doc) or {"doc": ""})
                if album.busy():
                    raise CA.Busy("El álbum tiene cambios sin guardar en FLOW. Guárdalos allí o descártalos.")
            except (CA.AlbumError, OSError, ValueError) as e:
                self.v._info(f"El álbum no se puede poner en PDF: {claro(e)}\n\nArréglalo en «Álbum» o quítalo de lo que lleva.")
                return

        def done(res, err):
            if err or not res:
                self._look()
                self.v._info("No se ha preparado:\n" + err)
                return
            if res["cancelled"]:
                self.v.saved_lbl.setText("Parada: la carpeta queda como estaba")
                return self._look()
            self._apply(did, lambda d: CF.record(d, res, scope), "Preparar la entrega")
            if res["stale"]:
                return self._start(lambda _p, _c: self._tidy(snap, res, scope), 1, "Recogiendo lo que sobra", "",
                                   lambda out, e2: self._prepared(did, res, out, e2), stop=False)
            self._prepared(did, res, None, "")
        self._start(lambda pr, ca: CF.prepare(cfg, snap, rows, dest, web, pack, album, progress=pr, cancel=ca), 0, "Preparando",
                    "Puedes seguir trabajando. Si la paras, la carpeta queda como estaba.", done)

    def _tidy(self, snap: dict, res: dict, scope: str) -> dict:
        """Lo que sobra, a la Papelera (en el hilo). Devuelve qué se ha ido, para apuntarlo en la celebración."""
        CF.record(snap, res, scope)
        return CF.clean(snap, res["stale"], self.trash)

    def _prepared(self, did: str, res: dict, tidy: dict | None, err: str) -> None:
        if tidy and tidy["done"]:
            gone = {os.path.normcase(p) for p in tidy["done"]}

            def drop(d):
                for e in d["deliverables"]:
                    e["files"] = [f for f in e.get("files") or [] if os.path.normcase(f["path"]) not in gone]
            self._apply(did, drop, "Preparar la entrega")
        if self.doc is not None and self.doc["id"] == did:
            self.editing, self.screen = False, "ready"
        self._look()
        say = []
        if res["errors"]:
            say.append(f"No se {'ha' if len(res['errors']) == 1 else 'han'} podido preparar {_n(len(res['errors']))}:\n" +
                       "\n".join(f"· {n}: {w}" for n, w in res["errors"][:8]))
        if err:
            say.append("Lo que sobra no se ha podido mandar a la Papelera: " + err)
        elif tidy and tidy["kept"]:
            say.append(f"{_n(len(tidy['kept']), 'archivo que sobra se queda', 'archivos que sobran se quedan')} en la carpeta "
                       "porque alguien los ha tocado.")
        self.v.saved_lbl.setText("Entrega preparada")
        if say:
            self.v._info("\n\n".join(say))

    def open_dest(self) -> None:
        open_folder(self.entry()["dest"])

    # ------------------------------------------------------------------ mandarla por Drive
    def _drive(self):
        if self.drive_factory is not None:
            return self.drive_factory()
        import module_share_ui as MSU
        return MSU._drive(self.v.cfg)

    def _dialog(self, n: int) -> dict | None:
        rows = [r for r in self.info["rows"] if r["key"] in set(self.info["link"]["ok"])]
        if self.share_dialog is not None:
            return self.share_dialog({"count": n, "name": self.doc["name"]})
        import share_ui as SU
        ims = [im for im in (SU.qimage_rgb(QImage(r["thumb"])) for r in rows[:7] if r["thumb"]) if im is not None]
        dlg = SU.ShareDialog(self.page, "delivery", self.doc["name"], n, ims, self.v.cfg)
        return dlg.result if dlg.exec() == QDialog.Accepted else None

    def share(self, again: bool = False) -> None:
        """Sube y copia el enlace. `again` = seguir una subida parada, con lo que ya se eligió."""
        d, e, x = self.doc, self.entry(), self.info
        if self.job is not None or not e or not x or not x.get("link") or x["lost"]:
            return
        st = CF.link_state(self.v.cfg, d, x["rows"], e, x["every"])            # los permisos, como están ahora
        if st["doubt"] or not st["ok"]:
            return self._look()
        x["link"] = st
        have = {f["source"] for f in e["files"] if f["kind"] == "full"}
        n = len(set(st["ok"]) & have)
        res = e.get("share") if again else None
        if res is None:
            res = self._dialog(n)
            if not res:
                return
            lines = [f"{'Sale' if n == 1 else 'Salen'} {_n(n)} a su tamaño y sin marca de agua, con un enlace que abre cualquiera "
                     "que lo tenga."]
            lines += [f"No {'sale' if len(st['out']) == 1 else 'salen'} {len(st['out'])}."] if st["out"] else []
            lines += ["El álbum en PDF no va: " + st["album"]] if st["album"] else []
            lines += ["Has cambiado cosas desde que la preparaste: sube lo que hay en la carpeta."] if self.changes() else []
            lines += st["notes"]
            if not self.v._ask("\n".join(lines) + "\n\n¿Subirlas a tu Drive y compartirlas?"):
                return
        drive = self._drive()
        if drive is None:
            self.v._info(NO_DRIVE)
            return
        did, eid, cfg = d["id"], e["id"], self.v.cfg
        keep = {"name": res.get("name") or d["name"], "days": res.get("days", "default"), "comments": res.get("comments", True)}
        total = n + bool(CF.album_file(e) and not st["album"])

        def at(fn):
            return lambda doc: next((fn(y) for y in doc["deliverables"] if y["id"] == eid), None)
        self._apply(did, at(lambda y: y.update(share=keep, cut={"done": st["up"], "total": total})), "Subir la entrega")
        snap = copy.deepcopy(self.doc)
        work = next(y for y in snap["deliverables"] if y["id"] == eid)
        seen = {"n": st["up"]}

        def up(pr, ca):
            def step(a, b, *_):
                seen["n"] = a
                pr(a, b)
            return CF.publish(drive, cfg, snap, work, x["rows"], keep["name"], keep["days"], step, ca, x["every"],
                              keep["comments"])

        def done(out, err):
            def note(y):
                if out:
                    y.update(ref=work["ref"], url=work["url"], sent=work["sent"])
                    y.pop("cut", None)
                else:
                    y["cut"] = {"done": seen["n"], "total": total}
            self._apply(did, at(note), "Subir la entrega")
            self._look()
            if out:
                QGuiApplication.clipboard().setText(out["url"])
                self.v._info("Entrega subida. El enlace está copiado: pégalo en el mensaje.")
            elif j_stopped():
                self.v.saved_lbl.setText("Subida parada: puedes seguir por donde iba")
            else:
                self.v._info("La subida se ha cortado; al seguir no se repite lo que ya está arriba:\n" + err)

        def j_stopped() -> bool:
            return self._halted
        self._start(up, total, "Subiendo", "Puedes seguir trabajando. Si se corta la conexión, sigue por donde iba.", done)

    def copy_link(self) -> None:
        r = self.link()
        if r and r.get("url"):
            QGuiApplication.clipboard().setText(r["url"])
            self.v.saved_lbl.setText("Enlace copiado")

    def _open_links(self) -> None:
        import settings_link as SL
        if not SL.open_links():
            self.v._info("«Enlaces compartidos» se abre desde la ventana principal de PhootFlow.")

    # ------------------------------------------------------------------ trabajo en marcha
    _halted = False

    def _start(self, fn, n: int, label: str, note: str, done, stop: bool = True) -> None:
        """En un hilo, sin parar la ventana. `done(resultado, error)` en el hilo de la ventana."""
        if self.job is not None:
            return
        self._halted = False
        j = self.job = _Job(fn)
        if self.sync:
            j.run()
            self.job = None
            return done(j.result, j.error)
        self.doing = [label, note, 0, n, stop]

        def step(a, b):
            self.doing[2:4] = [a, b]
            self._f_run()

        def fin():
            self.job = None
            self._f_run()
            done(j.result, j.error)
        j.progress.connect(step)
        j.finished.connect(fin)
        j.start()
        self.refresh()

    def _f_run(self) -> None:
        on = self.job is not None and not self.sync
        self.bar.setVisible(on)
        if not on:
            return self.run.say("")
        label, note, a, n, stop = self.doing
        self.run.say(label + (f" · {a} de {n}" if n > 1 else "…"), "Parando…" if self._halted else note)
        self.run.b.setVisible(stop)
        self.run.b.setEnabled(not self._halted)
        self.bar.setRange(0, n if n > 1 else 0)
        self.bar.setValue(a)

    def halt(self) -> None:
        if self.job is not None:
            self._halted = self.job.stop = True
            self._f_run()

    def _apply(self, did: str, fn, label: str) -> None:
        """Apunta lo hecho en su celebración, aunque se haya abierto otra, y lo guarda."""
        if self.doc is not None and self.doc["id"] == did:
            fn(self.doc)
            self.v._changed(label)
            self.v.save_now()
            self.v._refresh_panel()
            return
        import celebration.store as CS
        try:
            d = CS.load(self.v.cfg, did)
            fn(d)
            CS.save(self.v.cfg, d)
        except (OSError, ValueError) as e:
            self.v._info("No se ha podido apuntar la entrega en su celebración: " + claro(e))

    def stop(self) -> None:
        for j in (self.job, self.reader):
            if j is not None:
                j.stop = True
                j.wait(8000)
