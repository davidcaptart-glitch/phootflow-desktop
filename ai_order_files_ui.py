"""Fichas de los adjuntos del encargo a la IA (D-254): qué es, para qué es y si sale del equipo.

- `FileCard(ficha)`: miniatura o icono, nombre, si sale o se queda (con el motivo), «Usar en el diseño» / «Solo
  referencia» y ×. Solo enseña un `ai_order.File`.
- `Tray(cfg, …)`: lo que se va añadiendo antes de enviarlo; lo lee en un hilo (`ai_order_files.read`) y propone el uso
  según lo escrito hasta que la persona lo elige. Se usa en la bienvenida y en el campo de abajo de la conversación.
- `add_menu`: Archivo, Pegar, Library y Referencias. `from_mime`: lo pegado o soltado."""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QImageReader, QKeySequence, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QPushButton, QVBoxLayout, QWidget)

import ai_attachments as AT
import ai_order as O
import ai_order_files as F
import ai_order_ui as OU
import icons
import settings_link as SL
import theme as T
from shell_bars import ElidedLabel

tr = SL.tr
SHOWN = 3               # fichas a la vista; las demás, con «Ver todas»
THUMB = 44

QSS = f"""
QFrame#afCard {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 9px; }}
QLabel#afThumb {{ background: {T.SURFACE_4}; border-radius: 6px; }}
QLabel#afName {{ color: {T.TEXT_STRONG}; font-size: 9.5pt; font-weight: 700; }}
QLabel#afWhy {{ color: {T.TEXT_SOFT}; font-size: 9pt; }}
QLabel#afWarn {{ color: {T.WARN}; font-size: 9pt; }}
QFrame#afSeg {{ background: {T.CHROME}; border: 1px solid {T.LINE}; border-radius: 7px; }}
QPushButton#afUse {{ min-height: 22px; padding: 0 9px; border: 0; border-radius: 6px; background: transparent;
  color: {T.TEXT_SOFT}; font-size: 9pt; }}
QPushButton#afUse:hover {{ color: {T.TEXT_STRONG}; }}
QPushButton#afUse:checked {{ background: {T.SURFACE_4}; color: {T.TEXT_STRONG}; }}
QPushButton#afUse:focus {{ border: 1px solid {T.ACCENT}; }}
"""


# ------------------------------------------------------------------ una ficha
class FileCard(QFrame):
    use = Signal(str, str)
    remove = Signal(str)

    def __init__(self, f: O.File, wide: bool = False, actions: bool = True, plain: bool = False, reading: bool = False):
        super().__init__()
        self.setObjectName("afCard")
        self.setStyleSheet(QSS + OU.QSS)
        self.file = f
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 8, 6, 8)
        h.setSpacing(10)
        th = QLabel()
        th.setObjectName("afThumb")
        th.setFixedSize(THUMB, THUMB)
        th.setAlignment(Qt.AlignCenter)
        pm = QPixmap()
        if f.thumb and not f.removed:
            pm.loadFromData(f.thumb)
        if pm.isNull():
            th.setPixmap(icons.pixmap(F.icon(f.kind), 20, T.MUTED))
        else:
            d = self.devicePixelRatioF()
            pm = pm.scaled(int(THUMB * d), int(THUMB * d), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(d)
            th.setPixmap(pm)
        h.addWidget(th, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(3)
        name = ElidedLabel(f.title or tr("Adjunto"))
        name.setTextFormat(Qt.PlainText)
        name.setObjectName("afName")
        name.setToolTip("\n".join(x for x in (f.title, f.summary) if x))
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(name, 1)
        col.addLayout(head)
        self.why = None
        if f.removed:
            col.addWidget(OU.lbl(tr("Quitado del encargo"), "afWhy"))
        elif reading:
            r = QHBoxLayout()
            r.setSpacing(6)
            r.addWidget(OU.Spin(13))
            r.addWidget(OU.lbl(tr("Leyendo en tu equipo…"), "afWhy", False), 1)
            col.addLayout(r)
        elif not plain:
            ic, c = (("warn", T.DANGER) if not f.ok else ("export", T.WARN) if f.can_send else ("lock", T.OK))
            r = QHBoxLayout()
            r.setSpacing(6)
            r.addWidget(OU.pic(ic, 14, c), 0, Qt.AlignTop)
            text = f.why or (tr("Sale del equipo.") if f.can_send else tr("Se queda en tu equipo."))
            if not f.ok and f.kind != "folder":
                text = tr("No se ha podido leer.") + " " + text
            self.why = OU.lbl(text, "afWhy")
            r.addWidget(self.why, 1)
            col.addLayout(r)
            for w in f.warnings[:2]:
                col.addWidget(OU.lbl(w, "afWarn"))
        self.uses = {}
        seg = None
        if not (f.removed or reading or plain) and f.ok:
            if f.fixed or not actions:
                seg = OU.lbl(tr(AT.USES[f.use]), "aoLook", False)
                seg.setSizePolicy(seg.sizePolicy().Policy.Fixed, seg.sizePolicy().Policy.Fixed)
                if f.fixed:
                    seg.setToolTip(tr("Este adjunto solo puede servir de referencia"))
            else:
                seg = QFrame()
                seg.setObjectName("afSeg")
                s = QHBoxLayout(seg)
                s.setContentsMargins(2, 2, 2, 2)
                s.setSpacing(2)
                g = QButtonGroup(seg)
                for k, tip in ((AT.DESIGN, tr("Va dentro de lo que se hace")),
                               (AT.REFERENCE, tr("Da ideas o información, pero no aparece en lo que se hace"))):
                    b = QPushButton(tr(AT.USES[k]))
                    b.setObjectName("afUse")
                    b.setCheckable(True)
                    b.setChecked(k == f.use)
                    b.setAutoDefault(False)
                    b.setCursor(Qt.PointingHandCursor)
                    b.setToolTip(tip)
                    b.clicked.connect(lambda _=False, k=k: self.use.emit(f.id, k))
                    g.addButton(b)
                    s.addWidget(b)
                    self.uses[k] = b
        if seg is not None and not wide:
            col.addLayout(OU.row(seg))
        h.addLayout(col, 1)
        if seg is not None and wide:
            h.addWidget(seg, 0, Qt.AlignVCenter)
        self.x = None
        if actions and not f.removed:
            self.x = OU.tool("", tr("Quitar") + (f" «{f.title}»" if f.title else ""), lambda: self.remove.emit(f.id), "aoBare", "×")
            h.addWidget(self.x, 0, Qt.AlignTop)


# ------------------------------------------------------------------ lo que se está añadiendo
@dataclass
class Item:
    n: int
    entry: object                       # ruta, `library:…`, `ref:…` o los bytes de una imagen pegada
    title: str
    att: AT.Attachment | None = None
    hand: bool = False                  # el uso lo ha elegido la persona


class _Reader(QObject):
    done = Signal(object, object)       # Item, Attachment

    def __init__(self, cfg: str, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self._lock = threading.Lock()
        self._todo: list = []
        self._run = False

    def ask(self, items) -> None:
        with self._lock:
            self._todo += items
            if self._run or not self._todo:
                return
            self._run = True
        threading.Thread(target=self._loop, name="encargo-adjuntos", daemon=True).start()

    def _loop(self) -> None:
        while True:
            with self._lock:
                if not self._todo:
                    self._run = False
                    return
                it = self._todo.pop(0)
            try:
                a = F.read(it.entry, self.cfg, None, it.n)
            except Exception:           # nunca se queda «leyendo»
                import traceback
                traceback.print_exc()
                a = AT.Attachment(f"adj{it.n}", title=it.title, ok=False, why=tr("No sale del equipo."))
            try:
                self.done.emit(it, a)
            except RuntimeError:        # la ventana ya no está
                return


class Tray(QWidget):
    """`items` = lo añadido, en orden. `atts()` = lo leído; `reading` = aún falta algo por leer."""
    changed = Signal()

    def __init__(self, cfg: str = "", wide: bool = False, first=lambda: 1, parent=None):
        super().__init__(parent)
        self.cfg, self.wide, self.first = cfg, wide, first
        self.plain = False              # el servicio aún no dice qué pasa con cada uno: solo el nombre
        self.items: list[Item] = []
        self.said: dict = {}            # lo que dice el motor de cada ficha, por id
        self.all = False
        self._text = ""
        self._sig = None
        self.cards: dict = {}
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(6)
        self.reader = _Reader(cfg, self)
        self.reader.done.connect(self._read)
        self.hide()

    @property
    def reading(self) -> bool:
        return any(i.att is None for i in self.items)

    def atts(self) -> list:
        return [i.att for i in self.items if i.att is not None]

    def add(self, entries) -> None:
        new = []
        for e in entries:
            if isinstance(e, str) and not e.startswith(("library:", "ref:")):
                e = os.path.normpath(e)
            if any(i.entry == e for i in self.items):
                continue
            n = max([self.first() - 1] + [i.n for i in self.items]) + 1
            title = tr("Imagen pegada") if isinstance(e, bytes) else os.path.basename(e) if ":" not in e[2:] else tr("Adjunto")
            new.append(Item(n, e, title))
            self.items.append(new[-1])
        if new:
            self.reader.ask(new)
            self._paint()
            self.changed.emit()

    def restore(self, items) -> None:
        self.items = list(items)
        self.reader.ask([i for i in self.items if i.att is None])
        self._paint()

    def take(self) -> list:
        out, self.items = self.atts(), []
        self.said, self.all = {}, False
        self._paint()
        return out

    def _read(self, it: Item, a) -> None:
        if it not in self.items:
            return
        it.att = a
        self._propose()
        self.changed.emit()

    def set_text(self, text: str) -> None:
        """Lo escrito cambia la propuesta, nunca lo que ha elegido la persona."""
        self._text = text
        self._propose()

    def _propose(self) -> None:
        nth = 0
        for i in self.items:
            if i.att is None:
                continue
            if not i.hand:
                i.att = F.with_use(i.att, F.propose(self._text, i.att, nth))
            nth += i.att.kind == "image" and i.att.ok
        self._paint()

    def set_said(self, files) -> None:
        self.said = {f.id: f for f in files}
        self._paint()

    def set_use(self, fid: str, use: str) -> None:
        for i in self.items:
            if i.att is not None and i.att.id == fid:
                i.att, i.hand = F.with_use(i.att, use), True
        self._paint()
        self.changed.emit()

    def remove(self, fid: str) -> None:
        self.items = [i for i in self.items if f"adj{i.n}" != fid]
        self._paint()
        self.changed.emit()

    def _file(self, i: Item) -> O.File:
        if i.att is None:
            return O.File(f"adj{i.n}", i.title)
        f, said = F.file_of(i.att), self.said.get(i.att.id)
        if said is not None:
            from dataclasses import replace
            f = replace(f, can_send=f.can_send and said.can_send, why=said.why or f.why)
        return f

    def _paint(self) -> None:
        files = [(self._file(i), i.att is None) for i in self.items]
        sig = (tuple(files), self.all, self.plain)
        if sig == self._sig:
            return
        self._sig = sig
        fw = QApplication.focusWidget()
        back = next(((k, u) for k, c in self.cards.items() for u, b in c.uses.items() if b is fw), None)
        OU.clear(self.lay)
        self.cards = {}
        for f, reading in files if self.all else files[:SHOWN]:
            c = FileCard(f, self.wide, True, self.plain, reading)
            c.use.connect(self.set_use, Qt.QueuedConnection)
            c.remove.connect(self.remove, Qt.QueuedConnection)
            self.lay.addWidget(c)
            self.cards[f.id] = c
        if len(files) > SHOWN:
            def flip():
                self.all = not self.all
                self._paint()
            t = tr("Ver menos") if self.all else tr("Ver todos") + f" ({len(files)})"
            self.lay.addLayout(OU.row(OU.btn(t, flip, name="aoFlat")))
        self.setVisible(bool(files))
        if back is not None and back[0] in self.cards and back[1] in self.cards[back[0]].uses:
            self.cards[back[0]].uses[back[1]].setFocus()    # con el teclado se sigue donde se estaba


# ------------------------------------------------------------------ pegar, soltar y elegir
def from_mime(md, text_wins: bool = False) -> list:
    """Lo que trae el portapapeles o un arrastre: archivos (también de LIBRARY y de otros módulos) o una imagen.
    `text_wins`: al pegar, si hay texto se pega el texto (Word y Excel copian además una imagen)."""
    if md is None:
        return []
    import library_drag as LD
    paths = LD.dropped_paths(md)
    if paths:
        return paths
    if md.hasImage() and not (text_wins and md.hasText() and md.text().strip()):
        img = md.imageData()
        img = img if isinstance(img, QImage) else QImage(img)
        if not img.isNull():
            import references_ui as RU
            return [RU.image_to_png(img)]
    return []


def can_drop(md) -> bool:
    from library import link as LK
    return md.hasFormat(LK.MIME) or md.hasImage() or (md.hasUrls() and any(u.isLocalFile() for u in md.urls()))


def paste_key(e) -> bool:
    return e.type() == e.Type.KeyPress and e.matches(QKeySequence.Paste)


def choose_files(parent) -> list:
    from PySide6.QtWidgets import QFileDialog
    ex = " ".join("*" + x for x in O.IMAGE_EXT)
    docs = " ".join("*" + x for x in sorted(AT.TEXT_EXT | AT.TABLE_EXT | AT.DOC_EXT | AT.PDF_EXT | {".json"}))
    fs, _ = QFileDialog.getOpenFileNames(parent, tr("Añadir al encargo"), "",
                                         f"{tr('Imágenes y documentos')} ({ex} {docs});;{tr('Todos')} (*.*)")
    return fs


def choose_library(parent, cfg: str) -> list:
    d = LibraryPicker(cfg, parent)
    out = d.chosen() if d.exec() == QDialog.Accepted else []
    d.deleteLater()
    return out


def choose_references(parent, cfg: str) -> list:
    d = references_dialog(parent, cfg)
    out = [f"ref:{b.project}::{it['id']}" for b, it in d.chosen()] if d.exec() == QDialog.Accepted else []
    d.deleteLater()
    return out


def references_dialog(parent, cfg: str):
    import references_ui as RU

    class Dialog(RU.FromOthersDialog):
        def _count(self):
            n = len(self.grid.selectedItems())
            self.ok.setText(tr("Añadir") + (f" {n}" if n else ""))
            self.ok.setEnabled(n > 0)
            self.note.setText(tr("Entran como «Solo referencia» si están marcadas así.") if n else "")

    d = Dialog(cfg, parent=parent)
    d.setWindowTitle(tr("Añadir desde Referencias"))
    d.empty.setText(tr("Todavía no tienes referencias guardadas."))
    return d


def add_menu(parent, cfg: str, add) -> QMenu:
    m = QMenu(parent)
    m.addAction(icons.icon("folder", 16, T.ICON), tr("Archivo…"), lambda: add(choose_files(parent)))
    a = m.addAction(icons.icon("paste", 16, T.ICON), tr("Pegar") + "\tCtrl+V",
                    lambda: add(from_mime(QApplication.clipboard().mimeData())))
    a.setEnabled(can_drop(QApplication.clipboard().mimeData()))
    m.addSeparator()
    m.addAction(icons.icon("library", 16, T.ICON), tr("Desde Library…"), lambda: add(choose_library(parent, cfg)))
    m.addAction(icons.icon("image", 16, T.ICON), tr("Desde Referencias…"), lambda: add(choose_references(parent, cfg)))
    return m


class LibraryPicker(QDialog):
    """Buscar en LIBRARY y elegir uno o varios. Solo lee el catálogo; las miniaturas, en un hilo."""
    _thumb = Signal(int, int, QImage)
    LIMIT = 200

    def __init__(self, cfg: str, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle(tr("Añadir desde Library"))
        self.resize(820, 560)
        v = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Buscar por nombre, etiqueta o lo que sale en la foto…"))
        self.search.setClearButtonEnabled(True)
        v.addWidget(self.search)
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(120, 100))
        self.grid.setGridSize(QSize(140, 138))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setTextElideMode(Qt.ElideMiddle)
        self.grid.setSelectionMode(QAbstractItemView.MultiSelection)
        self.grid.itemSelectionChanged.connect(self._count)
        v.addWidget(self.grid, 1)
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        f = QHBoxLayout()
        f.addWidget(self.note, 1)
        no = QPushButton(tr("Cancelar"))
        no.clicked.connect(self.reject)
        self.ok = QPushButton(tr("Añadir"))
        self.ok.setObjectName("primary")
        self.ok.clicked.connect(self.accept)
        f.addWidget(no)
        f.addWidget(self.ok)
        v.addLayout(f)
        self.rows: list = []
        self._gen = 0
        self._thumb.connect(self._got)
        from PySide6.QtCore import QTimer
        self._wait = QTimer(self)
        self._wait.setSingleShot(True)
        self._wait.setInterval(200)
        self._wait.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda _t: self._wait.start())
        self.refresh()

    def refresh(self) -> None:
        from library import catalog as C
        self._gen += 1
        self.rows = []
        if os.path.exists(C.default_path(self.cfg)):
            cat = C.Catalog.for_cfg(self.cfg, with_adapters=False)
            try:
                self.rows = [a for a in cat.find(self.search.text(), limit=self.LIMIT)
                             if a["provider"] == "local" and a["path"]]
            finally:
                cat.close()
        self.grid.clear()
        ph = QIcon(icons.pixmap("image", 40, T.FAINT))
        for i, a in enumerate(self.rows):
            li = QListWidgetItem(ph, a["name"])
            li.setData(Qt.UserRole, i)
            li.setToolTip(a["path"])
            self.grid.addItem(li)
        self._count()
        gen, paths = self._gen, [a["path"] for a in self.rows]
        threading.Thread(target=self._thumbs, args=(gen, paths), name="library-elegir", daemon=True).start()

    def _thumbs(self, gen: int, paths) -> None:
        for i, p in enumerate(paths):
            if gen != self._gen:
                return
            r = QImageReader(p)
            r.setAutoTransform(True)
            s = r.size()
            if s.isValid():
                if max(s.width(), s.height()) > 240:
                    r.setScaledSize(s.scaled(240, 240, Qt.KeepAspectRatio))
                img = r.read()
            else:
                img = self._first_frame(p)
            try:
                if not img.isNull():
                    self._thumb.emit(gen, i, img)
            except RuntimeError:
                return

    @staticmethod
    def _first_frame(path: str) -> QImage:
        """La primera imagen de un vídeo; vacía si no lo es o no se puede leer."""
        import video.media as MD
        import video.player as VP
        try:
            if MD.kind_of(path) != "video":
                return QImage()
            r = MD.Reader(path)
            try:
                return VP.to_qimage(r.at(0)).scaled(240, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            finally:
                r.close()
        except Exception:  # noqa: BLE001 - sin miniatura se puede elegir igual
            return QImage()

    def _got(self, gen: int, i: int, img: QImage) -> None:
        if gen == self._gen and i < self.grid.count():
            self.grid.item(i).setIcon(QIcon(QPixmap.fromImage(img)))

    def done(self, r: int) -> None:
        self._gen += 1                  # para el hilo de las miniaturas
        super().done(r)

    def _count(self) -> None:
        n = len(self.grid.selectedItems())
        self.ok.setText(tr("Añadir") + (f" {n}" if n else ""))
        self.ok.setEnabled(n > 0)
        self.note.setText(tr("Aquí no hay nada con ese nombre.") if not self.rows and self.search.text() else
                          tr("Library aún está vacía: ábrela una vez para que se llene.") if not self.rows else
                          tr("Se enseñan los {0} más recientes: escribe para encontrar otros.").format(self.LIMIT)
                          if len(self.rows) >= self.LIMIT else "")

    def chosen(self) -> list:
        return ["library:" + self.rows[li.data(Qt.UserRole)]["id"] for li in self.grid.selectedItems()]
