"""Plantillas propias en la ventana de GRAPHICS (D-433, pieza 4; lámina «VersionesPlantillas», hojas 6-9).

- `SaveDialog` (hoja 6): «Guardar como plantilla»: nombre, carpeta y qué puede cambiar quien la use.
- `LibraryDialog` (hoja 7): «Mis plantillas» por carpetas; doble clic = usarla; clic derecho = renombrar, duplicar,
  mover de carpeta, exportar o borrar; importar.
- `UseDialog` (hoja 8): rellenar lo que se puede cambiar y verlo al momento en todos los formatos; se crea un diseño
  aparte.
- `ReviseDialog` (hoja 9): «Has cambiado la plantilla»: lo que cambia y qué diseños se ponen al día (nunca los
  entregados ni los que van por su cuenta); se deshace de una vez.

Motor: `graphics_mytemplates`. Estilo: theme.py por los nombres de `workspaces.view_kit`.
"""
from __future__ import annotations

import copy
import os

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

import graphics_engine as G
import graphics_mytemplates as GT
import graphics_versions as GV
import graphics_versions_ui as GVU
import shell_inside_old as OLD
import theme
import workspaces.view_kit as VK


def _section(t: str) -> QLabel:
    lab = QLabel(t)
    lab.setObjectName("sectionTitle")
    return lab


def _thumb(d: dict, side: int) -> QPixmap:
    try:
        return GVU.thumb(d, side)
    except Exception:
        return QPixmap()


# ---------------------------------------------------------------------------------------------- hoja 6
class _Choice(QWidget):
    """«Se puede cambiar» / «Bloqueado»."""

    def __init__(self, locked: bool):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        bar = QFrame()
        bar.setObjectName("segBar")
        bh = QHBoxLayout(bar)
        bh.setContentsMargins(2, 2, 2, 2)
        self.group = QButtonGroup(self)
        self.free = QPushButton("Se puede cambiar")
        self.lock = QPushButton("Bloqueado")
        for b in (self.free, self.lock):
            b.setObjectName("seg")
            b.setCheckable(True)
            self.group.addButton(b)
            bh.addWidget(b)
        (self.lock if locked else self.free).setChecked(True)
        h.addWidget(bar)

    def locked(self) -> bool:
        return self.lock.isChecked()


class SaveDialog(QDialog):
    """«Guardar como plantilla»: tus fotos no se guardan; los textos se quedan de ejemplo."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.cfg = view.cfg_dir
        self.setWindowTitle("Guardar como plantilla")
        self.resize(980, 620)
        self.src = GV.stored(view.d)
        self.fields = GT.fields_of(self.src)
        lay = QVBoxLayout(self)
        t = QLabel("Guardar como plantilla")
        t.setObjectName("h1")
        lay.addWidget(t)
        lay.addWidget(VK.note("Tus fotos no se guardan. Los textos se quedan de ejemplo.", "muted"))
        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(_section("ASÍ SE GUARDA"))
        img = QLabel()
        img.setPixmap(_thumb(GT.make(self.src, "x")["design"], 340))
        img.setAlignment(Qt.AlignCenter)
        left.addWidget(img, 1)
        left.addWidget(VK.note("Tu foto no se guarda dentro: queda el hueco.", "muted"))
        body.addLayout(left, 2)
        right = QVBoxLayout()
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(VK.note("Nombre", "muted"))
        self.name = QLineEdit(self.src.get("name") or "")
        col.addWidget(self.name)
        row.addLayout(col, 2)
        col = QVBoxLayout()
        col.addWidget(VK.note("Carpeta", "muted"))
        self.folder = QComboBox()
        self.folder.setEditable(True)
        for f, _n in GT.folders(self.cfg):
            if f:
                self.folder.addItem(f)
        self.folder.setCurrentText("")
        self.folder.lineEdit().setPlaceholderText("Sin carpeta")
        col.addWidget(self.folder)
        row.addLayout(col, 1)
        right.addLayout(row)
        box = QFrame()
        box.setObjectName("wsCard")
        bv = QVBoxLayout(box)
        tt = QLabel("Quien la use, ¿qué puede cambiar?")
        tt.setObjectName("cardTitle")
        bv.addWidget(tt)
        self.choices = {}
        for f in self.fields:
            r = QHBoxLayout()
            c = QVBoxLayout()
            n = QLabel(f["label"])
            n.setObjectName("cardTitle")
            c.addWidget(n)
            c.addWidget(VK.note(f["hint"], "muted"))
            r.addLayout(c, 1)
            ch = _Choice(f["locked"])
            self.choices[f["key"]] = ch
            r.addWidget(ch)
            bv.addLayout(r)
        right.addWidget(box)
        nv = len(self.src.get("versions") or [])
        self.c_versions = QCheckBox(f"Guardar también sus {nv} versiones" if nv != 1 else
                                    "Guardar también su versión")
        self.c_versions.setChecked(nv > 0)
        self.c_versions.setVisible(nv > 0)
        self.c_colors = QCheckBox("Poner los colores de cada club")
        self.c_colors.setChecked(True)
        h = QHBoxLayout()
        h.addWidget(self.c_versions)
        h.addWidget(self.c_colors)
        h.addStretch(1)
        right.addLayout(h)
        right.addStretch(1)
        body.addLayout(right, 3)
        lay.addLayout(body, 1)
        foot = QHBoxLayout()
        foot.addWidget(VK.note("Para llevarla a otro equipo: «Exportar plantilla» en Mis plantillas.", "muted"), 1)
        cancel = VK.button("Cancelar", "ghost")
        cancel.clicked.connect(self.reject)
        ok = VK.button("Guardar plantilla", "primary")
        ok.clicked.connect(self.save)
        foot.addWidget(cancel)
        foot.addWidget(ok)
        lay.addLayout(foot)
        self.saved = None

    def save(self):
        fl = copy.deepcopy(self.fields)
        for f in fl:
            f["locked"] = self.choices[f["key"]].locked()
        t = GT.make(self.src, self.name.text(), self.folder.currentText(), fl, self.c_versions.isChecked(),
                    self.c_colors.isChecked())
        GT.save(self.cfg, t)
        self.saved = t
        self.accept()


# ---------------------------------------------------------------------------------------------- hoja 7
class LibraryDialog(QDialog):
    """«Mis plantillas» por carpetas."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.cfg = view.cfg_dir
        self.setWindowTitle("Mis plantillas")
        self.resize(1060, 640)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.title = QLabel("Mis plantillas")
        self.title.setObjectName("h1")
        top.addWidget(self.title, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar…")
        self.search.setMaximumWidth(220)
        from PySide6.QtCore import QTimer
        self._typing = QTimer(self)
        self._typing.setSingleShot(True)
        self._typing.setInterval(150)                  # al teclear, una búsqueda cuando se para
        self._typing.timeout.connect(self.fill)
        self.search.textChanged.connect(lambda _t: self._typing.start())
        self.use_box = QComboBox()                     # para qué es: partido, invitación, currículum…
        self.use_box.setMinimumWidth(200)
        self.use_box.setToolTip("Ver solo las de un uso")
        self.use_box.activated.connect(lambda _i: self.fill())
        top.addWidget(self.use_box)
        top.addWidget(self.search)
        lay.addLayout(top)
        self.sub = VK.note("Doble clic para usar una.", "muted")
        lay.addWidget(self.sub)
        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(_section("MIS PLANTILLAS"))
        self.folders = QListWidget()
        self.folders.currentRowChanged.connect(lambda _r: self.fill())
        left.addWidget(self.folders, 1)
        nf = VK.button("＋ Nueva carpeta", "ghost")
        nf.clicked.connect(self.new_folder)
        imp = VK.button("Importar plantilla…", "ghost")
        imp.clicked.connect(self.import_one)
        left.addWidget(nf)
        left.addWidget(imp)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(220)
        body.addWidget(lw)
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(170, 220))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setSpacing(10)
        self.grid.setWordWrap(True)
        self.grid.itemDoubleClicked.connect(lambda _i: self.use())
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self.menu)
        body.addWidget(self.grid, 1)
        lay.addLayout(body, 1)
        from PySide6.QtCore import QTimer
        self._todo: list = []
        self._thumb_timer = QTimer(self)
        self._thumb_timer.setSingleShot(True)
        self._thumb_timer.timeout.connect(self._thumbs_step)
        self.grid.verticalScrollBar().valueChanged.connect(lambda _v: self._thumb_timer.start(0))
        foot = QHBoxLayout()
        foot.addWidget(VK.note("Clic derecho: renombrar, duplicar, mover de carpeta, exportar o borrar.", "muted"), 1)
        self.b_change = VK.button("Cambiar la plantilla", "ghost", tip="Abrirla en el lienzo para cambiarla; lo "
                                                                       "hecho con ella no cambia solo")
        self.b_change.clicked.connect(self.change)
        self.b_use = VK.button("Usarla", "primary")
        self.b_use.clicked.connect(self.use)
        foot.addWidget(self.b_change)
        foot.addWidget(self.b_use)
        lay.addLayout(foot)
        from PySide6.QtWidgets import QApplication
        QApplication.setOverrideCursor(Qt.WaitCursor)   # la primera vez lee el catálogo (1.100: ≈1,4 s)
        try:
            self.fill_folders()
        finally:
            QApplication.restoreOverrideCursor()

    def fill_folders(self):
        cur = self.current_folder()
        self.folders.blockSignals(True)
        self.folders.clear()
        total = sum(n for _f, n in GT.folders(self.cfg))
        tr = GT.trades()
        it = QListWidgetItem(f"Todas  {total + sum(n for _k, n in tr)}")
        it.setData(Qt.UserRole, None)
        self.folders.addItem(it)
        for f, n in GT.folders(self.cfg):
            it = QListWidgetItem(f"{f or 'Sin carpeta'}  {n}")
            it.setData(Qt.UserRole, f)
            self.folders.addItem(it)
        if tr:
            head = QListWidgetItem("CATÁLOGO")
            head.setFlags(Qt.NoItemFlags)
            head.setData(Qt.UserRole, ("head",))
            self.folders.addItem(head)
            for k, n in tr:
                it = QListWidgetItem(f"{k}  {n}")
                it.setData(Qt.UserRole, ("trade", k))
                self.folders.addItem(it)
        rows = [i for i in range(self.folders.count()) if self.folders.item(i).data(Qt.UserRole) == cur]
        self.folders.setCurrentRow(rows[0] if rows else 0)
        self.folders.blockSignals(False)
        self._head_look()
        self.fill()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        QTimer.singleShot(0, self, self._head_look)

    def _head_look(self) -> None:
        """«Catálogo», entre las carpetas: con el marco nuevo, un título y no una fila en mayúsculas."""
        for i in range(self.folders.count()):
            it = self.folders.item(i)
            if it.data(Qt.UserRole) == ("head",) or it.data(Qt.UserRole) == ["head"]:
                on = bool(OLD.tone(self.folders, ""))
                it.setText("Catálogo" if on else "CATÁLOGO")
                it.setData(Qt.FontRole, theme.ui_font(theme.UI_TITLE, 14, 600) if on else None)
                it.setData(Qt.ForegroundRole, QColor(theme.TEXT_SOFT) if on else None)

    @staticmethod
    def _blank() -> QPixmap:
        pm = QPixmap(170, 220)
        pm.fill(QColor(0, 0, 0, 0))
        return pm

    BATCH = 6

    def _thumbs_step(self):
        """Miniaturas perezosas: solo las que se ven, unas pocas cada vez y en caché en el disco."""
        view_r = self.grid.viewport().rect()
        done = 0
        for it in list(self._todo):
            if done >= self.BATCH:
                break
            if not self.grid.visualItemRect(it).intersects(view_r):
                continue
            self._todo.remove(it)
            t = it.data(Qt.UserRole + 1)
            path = GT.thumb_file(self.cfg, t)
            pm = QPixmap(path) if os.path.exists(path) else QPixmap()
            if pm.isNull():
                pm = _thumb(t["design"], 220)
                if not pm.isNull() and not t.get("thumb"):
                    pm.save(path, "PNG")
            it.setIcon(QIcon(pm))
            done += 1
        if done:
            self._thumb_timer.start(0)

    def thumbs_now(self):
        """Para pruebas: todas las que se ven, de una vez."""
        while True:
            n = len(self._todo)
            self._thumbs_step()
            if len(self._todo) == n:
                return

    def current_folder(self):
        it = self.folders.currentItem() if hasattr(self, "folders") else None
        return it.data(Qt.UserRole) if it is not None else None

    def fill(self):
        f = self.current_folder()
        q = self.search.text().strip()
        self.grid.clear()
        if isinstance(f, tuple):                       # un oficio del catálogo
            ts = GT.search(self.cfg, q, trade=f[1], mine=False)
            title = f[1]
        elif f is None:                                # todas: las tuyas primero y luego el catálogo
            ts = GT.search(self.cfg, q)
            title = "Mis plantillas"
        else:
            ts = GT.search(self.cfg, q, folder=f, cat=False)
            title = f
        ts = self._by_use(ts)
        self.title.setText(title)
        self._only_catalog = all(GT.is_catalog(t) for t in ts)       # si todas lo son, no se repite en cada una
        n_t = len(ts)
        self.sub.setText(f"{n_t} plantilla{'s' if n_t != 1 else ''}. Doble clic para usar una." if n_t else
                         f"Ninguna plantilla con «{q}». Prueba con otra palabra." if q else "Aquí no hay ninguna plantilla todavía.")
        self._todo = []
        blank = QIcon(self._blank())                   # una para todas: con 1.100 abrir no espera
        self.grid.setUpdatesEnabled(False)
        for t in ts:
            n, pages = 1 + len(t["design"].get("versions") or []), len(t["design"].get("pages") or [0])
            size = f"{pages} páginas" if pages > 1 and n == 1 else f"{n} formato{'s' if n != 1 else ''}"
            tag = " · del catálogo" if GT.is_catalog(t) and f is None and not self._only_catalog else ""
            uses = t.get("uses", 0)
            used = f" · usada {uses} {'vez' if uses == 1 else 'veces'}" if uses else ""
            it = QListWidgetItem(blank, f"{t['name']}\n{size}{used}{tag}")
            it.setData(Qt.UserRole, t["id"])
            it.setData(Qt.UserRole + 1, t)
            it.setToolTip("\n".join(x for x in (t["name"], t.get("use_name", ""), t.get("notice", "")) if x))
            self.grid.addItem(it)
            self._todo.append(it)
        self.grid.setUpdatesEnabled(True)
        self._thumb_timer.start(0)
        if self.grid.count():
            self.grid.setCurrentRow(0)
        on = bool(self.grid.count())
        self.b_use.setEnabled(on)
        self.b_change.setEnabled(on)

    def _by_use(self, ts: list) -> list:
        """Los usos que hay en lo que se ve; con uno elegido, solo esas."""
        cur = self.use_box.currentData()
        names = GT.uses(ts)
        self.use_box.clear()
        self.use_box.addItem("Todos los usos", None)
        for name, n in names:
            self.use_box.addItem(f"{name}  {n}", name)
        self.use_box.setVisible(bool(names))
        i = self.use_box.findData(cur) if cur else 0
        self.use_box.setCurrentIndex(max(i, 0))
        return [t for t in ts if t.get("use_name") == cur] if i > 0 else ts

    def current(self):
        it = self.grid.currentItem()
        return GT.get(self.cfg, it.data(Qt.UserRole)) if it is not None else None

    def new_folder(self):
        name, ok = QInputDialog.getText(self, "Nueva carpeta", "Nombre:")
        if ok and name.strip():
            GT.new_folder(self.cfg, name)
            self.fill_folders()

    def import_one(self, path: str | None = None):
        path = path or QFileDialog.getOpenFileName(self, "Importar plantilla", "", f"Plantillas (*{GT.EXT})")[0]
        if not path:
            return None
        try:
            t = GT.import_file(self.cfg, path)
        except (OSError, ValueError) as ex:
            QMessageBox.warning(self, "Importar plantilla", f"No se pudo importar: {ex}")
            return None
        self.fill_folders()
        return t

    def menu(self, pos):
        t = self.current()
        if t is None:
            return
        m = QMenu(self)
        if GT.is_catalog(t):                           # las del catálogo no se tocan: se copian a las tuyas
            a1 = m.addAction("Copiar a mis plantillas")
            a2 = m.addAction("Exportar plantilla…")
            a = m.exec(self.grid.mapToGlobal(pos))
            if a is a1:
                GT.to_mine(self.cfg, t["id"])
                self.fill_folders()
            elif a is a2:
                self.act("export", t)
            return
        acts = {m.addAction("Renombrar…"): "rename", m.addAction("Duplicar"): "dup",
                m.addAction("Mover de carpeta…"): "move", m.addAction("Exportar plantilla…"): "export",
                m.addAction("Borrar"): "del"}
        a = m.exec(self.grid.mapToGlobal(pos))
        self.act(acts.get(a), t)

    def act(self, what, t, value: str | None = None):
        if what == "rename":
            name = value
            if name is None:
                name, ok = QInputDialog.getText(self, "Renombrar", "Nombre:", text=t["name"])
                if not ok:
                    return
            GT.rename(self.cfg, t["id"], name)
        elif what == "dup":
            GT.duplicate(self.cfg, t["id"])
        elif what == "move":
            name = value
            if name is None:
                names = [f for f, _n in GT.folders(self.cfg) if f]
                name, ok = QInputDialog.getItem(self, "Mover de carpeta", "Carpeta:", names + ["Sin carpeta"], 0, True)
                if not ok:
                    return
            GT.move(self.cfg, t["id"], "" if name == "Sin carpeta" else name)
        elif what == "export":
            path = value or QFileDialog.getSaveFileName(self, "Exportar plantilla", t["name"] + GT.EXT,
                                                        f"Plantillas (*{GT.EXT})")[0]
            if path:
                GT.export(t, path)
        elif what == "del":
            if value is None and QMessageBox.question(
                    self, "Borrar plantilla", f"¿Borrar «{t['name']}»? Lo que hiciste con ella no cambia.") \
                    != QMessageBox.Yes:
                return
            GT.remove(self.cfg, t["id"])
        else:
            return
        self.fill_folders()

    def use(self):
        t = self.current()
        if t is not None:
            self.accept()
            UseDialog(self.view, t).exec()

    def change(self):
        t = self.current()
        if t is not None:
            if GT.is_catalog(t):                       # cambiar una del catálogo = cambiar tu copia
                t = GT.to_mine(self.cfg, t["id"])
            self.accept()
            start_revision(self.view, t)


# ---------------------------------------------------------------------------------------------- hoja 8
class _Lines(QPlainTextEdit):
    """Una casilla de varias líneas que se usa como un `QLineEdit`."""

    def __init__(self, text: str):
        super().__init__(text)
        self.setTabChangesFocus(True)
        self.setFixedHeight(78 if text.count("\n") < 3 and len(text) < 130 else 118)

    def text(self) -> str:
        return self.toPlainText()

    def setText(self, text: str) -> None:
        self.setPlainText(text)


def _reading(d: dict, ids: list) -> list:
    """Los textos en el orden en que se leen: por página, de arriba abajo y de izquierda a derecha."""
    where = {}
    for n, pg in enumerate(d.get("pages") or [d]):
        for e in pg["elements"]:
            where[e.get("id")] = (n, round(e["y"] / max(1.0, d["h"] * .02)), e["x"])
    return sorted(ids, key=lambda i: where.get(i, (0, 0, 0)))


class UseDialog(QDialog):
    """«Nuevo desde …»: rellenas la izquierda y se ve al momento en todos los formatos."""

    def __init__(self, view, t):
        super().__init__(view)
        self.view, self.t = view, t
        self.cfg = view.cfg_dir
        self.values: dict = {k: v for k, v in (t.get("examples") or {}).items() if k in ("photo", "sponsor", "colors")}
        self.unlock = False
        self.setWindowTitle(f"Nuevo desde «{t['name']}»")
        self.resize(1100, 680)
        lay = QVBoxLayout(self)
        tt = QLabel(f"Nuevo desde «{t['name']}»")
        tt.setObjectName("h1")
        lay.addWidget(tt)
        lay.addWidget(VK.note("Rellenas la izquierda y se ve al momento en todos los formatos.", "muted"))
        if t.get("notice"):
            import theme as T
            warn = VK.note(t["notice"], "warn")
            warn.setStyleSheet(f"color: {T.WARN}; border: 1px solid {T.WARN}; border-radius: 6px; padding: 6px 10px;")
            lay.addWidget(warn)
        from PySide6.QtCore import QTimer
        self._typing = QTimer(self)
        self._typing.setSingleShot(True)
        self._typing.setInterval(200)                  # al escribir se pinta cuando se para
        self._typing.timeout.connect(self.refresh)
        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(_section("RELLENA ESTO"))
        self.fits: dict = {}
        self.texts: dict = {}                          # {id del texto: (su casilla, lo que ponía)}
        design = t["design"]
        by = GV._by_id(design)
        locked = []
        self.photos: dict = dict((t.get("examples") or {}).get("photos") or {})
        for f in sorted(t["fields"], key=lambda f: f["key"] != "title"):      # el título, lo primero
            if f.get("locked"):
                if f["key"] != "style":
                    locked.append(f)
                continue
            ids = [i for i in f["ids"] if i in by]
            if f["key"] == "title":
                if ids:
                    self._text_row(left, "Título", "title", by[ids[0]].get("text", ""))
                    for i in ids:
                        if i not in GT.echoes(by, ids):
                            self._text_id(left, by[i])
            elif f["key"] == "info":
                ids = _reading(design, ids)
                self.info = [self._text_id(left, by[i], "Fecha" if n == 0 else "Lugar" if n == 1 else "Texto")
                             for n, i in enumerate(ids)]
            elif f["key"] in GT.PHOTO_FIELDS:
                for i in ids:
                    self._file_row(left, (by[i].get("name") or f["label"]) if len(ids) > 1 else f["label"], f["key"], i)
            elif f["key"] == "qr" and ids and by[ids[0]].get("qr"):
                self.e_qr = self._text_row(left, "Enlace del código QR", None, by[ids[0]]["qr"])
            elif f["key"] == "colors":
                self._colors_row(left)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        scroll = QScrollArea()                         # un currículum tiene más de veinte textos
        scroll.setWidget(lw)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFixedWidth(330)
        body.addWidget(scroll)
        self.big = QLabel()
        self.big.setAlignment(Qt.AlignCenter)
        body.addWidget(self.big, 2)
        self.small = QVBoxLayout()
        sw = QWidget()
        sw.setLayout(self.small)
        body.addWidget(sw, 1)
        right = QVBoxLayout()
        for f in locked:
            card = QFrame()
            card.setObjectName("wsCard")
            cv = QVBoxLayout(card)
            n = QLabel(f"{f['label']} está bloqueado" if f["key"] != "crest" else "El escudo está bloqueado")
            n.setObjectName("cardTitle")
            cv.addWidget(n)
            cv.addWidget(VK.note("Lo decide la plantilla.", "muted"))
            un = QPushButton("Quitar bloqueos en este diseño")
            un.setFlat(True)
            un.setCheckable(True)
            un.toggled.connect(lambda on: setattr(self, "unlock", on))
            cv.addWidget(un)
            right.addWidget(card)
        right.addStretch(1)
        rw = QWidget()
        rw.setLayout(right)
        rw.setFixedWidth(220)
        body.addWidget(rw)
        rw.setVisible(bool(locked))
        lay.addLayout(body, 1)
        foot = QHBoxLayout()
        foot.addWidget(VK.note("Se crea un diseño aparte. La plantilla no cambia.", "muted"), 1)
        cancel = VK.button("Cancelar", "ghost")
        cancel.clicked.connect(self.reject)
        ok = VK.button("Crear", "primary", tip="Crear el diseño y abrirlo en el lienzo")
        ok.clicked.connect(self.create)
        foot.addWidget(cancel)
        foot.addWidget(ok)
        lay.addLayout(foot)
        self.made = None
        self.refresh()

    def _text_row(self, lay, label, key, text):
        r = QHBoxLayout()
        r.addWidget(VK.note(label, "muted"))
        r.addStretch(1)
        fit = VK.note("cabe", "faint")
        r.addWidget(fit)
        fit.setVisible(bool(key))                      # solo se mide el título
        lay.addLayout(r)
        ed = _Lines(text) if "\n" in text or len(text) > 44 else QLineEdit(text)
        ed.textChanged.connect(lambda *_: self._typing.start())
        lay.addWidget(ed)
        if key:
            self.fits[key] = (ed, fit)
            setattr(self, "e_" + key, ed)
        return ed

    def _text_id(self, lay, e: dict, fallback: str = "Texto"):
        """Una casilla para este texto, con su nombre."""
        label = GV.label(e) if e.get("name") else fallback
        ed = self._text_row(lay, label[:1].upper() + label[1:], None, e.get("text", ""))
        self.texts[e["id"]] = (ed, e.get("text", ""))
        return ed

    def _file_row(self, lay, label, key, el: str):
        lay.addWidget(VK.note(label, "muted"))
        r = QHBoxLayout()
        empty = "Vacío: no se ve" if key == "sponsor" else "Sin foto: queda el hueco"
        name = VK.note("De ejemplo: pon la tuya" if self.photos.get(el) else empty, "faint")
        r.addWidget(name, 1)
        b = VK.button("Elegir…", "ghost")
        b.clicked.connect(lambda: self._pick(key, name, None, el))
        r.addWidget(b)
        q = VK.button("Quitar", "ghost", tip="Dejar el hueco vacío")
        q.clicked.connect(lambda: self._clear(key, name, el, empty))
        r.addWidget(q)
        lay.addLayout(r)

    def _pick(self, key, lab, path: str | None = None, el: str = ""):
        path = path or QFileDialog.getOpenFileName(self, "Elegir", "", "Imágenes (*.png *.jpg *.jpeg *.webp)")[0]
        if path:
            self.photos[el] = path
            if key == "sponsor":
                self.values[key] = path
            lab.setText(os.path.basename(path))
            self.refresh()

    def _clear(self, key, lab, el, text):
        self.photos[el] = ""
        self.values.pop(key, None)
        lab.setText(text)
        self.refresh()

    def _colors_row(self, lay):
        lay.addWidget(VK.note("Colores", "muted"))
        brand = G.load_brand(self.cfg)
        sets = [list(p.get("colors") or []) for p in brand.get("palettes") or []]
        if brand.get("colors"):
            sets.insert(0, list(brand["colors"]))
        sets.insert(0, list(self.t.get("palette") or []))
        self.color_sets = [s for s in sets if s]
        self.c_combo = QComboBox()
        self.c_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)    # cuatro códigos no ensanchan la columna
        self.c_combo.setMinimumContentsLength(12)
        self.c_combo.setIconSize(QSize(72, 18))
        for s in self.color_sets:
            pm = QPixmap(18 * max(1, len(s[:4])), 18)
            pm.fill(Qt.transparent)
            from PySide6.QtGui import QPainter
            p = QPainter(pm)
            for n, c in enumerate(s[:4]):
                p.fillRect(n * 18, 0, 18, 18, QColor(c))
            p.end()
            self.c_combo.addItem(QIcon(pm), " ".join(s[:4]) if len(self.color_sets) > 1 else "Los de la plantilla")
            self.c_combo.setItemData(self.c_combo.count() - 1, " ".join(s[:4]), Qt.ToolTipRole)
        self.c_combo.currentIndexChanged.connect(self.refresh)
        lay.addWidget(self.c_combo)

    def collect(self) -> dict:
        v = dict(self.values)
        if hasattr(self, "e_title"):
            v["title"] = self.e_title.text()
        v["texts"] = {i: ed.text() for i, (ed, was) in self.texts.items() if ed.text() != was}
        v["photos"] = dict(self.photos)
        if hasattr(self, "e_qr"):
            v["qr"] = self.e_qr.text().strip()
        if hasattr(self, "c_combo") and self.c_combo.currentIndex() > 0:
            v["colors"] = self.color_sets[self.c_combo.currentIndex()]
        if "sponsor" in [f["key"] for f in self.t["fields"]] and "sponsor" not in v:
            v["sponsor"] = ""
        return v

    def refresh(self):
        for key, (ed, lab) in self.fits.items():
            ok = GT.fits(self.t, key, ed.text())
            lab.setText("cabe" if ok else "no cabe: baja la letra")
            lab.setObjectName("faint" if ok else "warn")
            lab.style().unpolish(lab)
            lab.style().polish(lab)
        d = GT.fill(self.t, self.collect())
        self.big.setPixmap(_thumb(GV.view(d, GV.MAIN), 420))
        while self.small.count():
            w = self.small.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
        more = [(v["name"], GV.view(d, v["id"])) for v in (d.get("versions") or [])[:3]]
        if not more:                                   # sin otras medidas: sus otras páginas
            more = [(f"Página {n + 2}", p) for n, p in enumerate(G.page_views(d)[1:4])]
            for _n, p in more:
                p["pages"], p["page"] = [{"bg": p["bg"], "elements": p["elements"]}], 0
        for name, w in more:
            lab = QLabel()
            lab.setPixmap(_thumb(w, 180))
            lab.setToolTip(name)
            self.small.addWidget(lab)
        self.small.addStretch(1)

    def create(self):
        d = GT.fill(self.t, self.collect())
        if self.unlock:
            GT.unlock(d)
        GT.own_examples(d, self.view.ddir)
        path = G.save(d, self.view.ddir)
        t = GT.get(self.cfg, self.t["id"])
        GT.note_made(t, d, path)
        GT.save(self.cfg, t)
        self.made = d
        self.view.load_design(G.load(path))
        self.accept()


# ---------------------------------------------------------------------------------------------- hoja 9
def start_revision(view, t) -> dict:
    """«Cambiar la plantilla»: se abre en el lienzo (aparte de lo hecho con ella); al acabar, «Guardar como
    plantilla…» pregunta qué hacer con los diseños hechos."""
    d = copy.deepcopy(t["design"])
    d["id"] = G.new_id()
    d["name"] = f"{t['name']} · cambiando la plantilla"
    d["editing_template"] = t["id"]
    G.ensure_pages(d)
    view.load_design(d)
    try:
        view.saved_lbl.setText(f"Estás cambiando la plantilla «{t['name']}»: Archivo › «Guardar como plantilla…» "
                               "para acabar")
    except AttributeError:
        pass
    return d


class ReviseDialog(QDialog):
    """«Has cambiado la plantilla»: ¿qué hacemos con lo que hiciste con ella?"""

    def __init__(self, view, t):
        super().__init__(view)
        self.view, self.t = view, t
        self.cfg = view.cfg_dir
        self.setWindowTitle("Has cambiado la plantilla")
        self.resize(1000, 600)
        self.new = GV.stored(view.d)
        self.new.pop("editing_template", None)
        lay = QVBoxLayout(self)
        tt = QLabel("Has cambiado la plantilla")
        tt.setObjectName("h1")
        lay.addWidget(tt)
        lay.addWidget(VK.note("¿Qué hacemos con lo que ya hiciste con ella?", "muted"))
        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(_section("LO QUE HAS CAMBIADO"))
        imgs = QHBoxLayout()
        for doc in (t["design"], GT.make(self.new, "x")["design"]):
            lab = QLabel()
            lab.setPixmap(_thumb(GV.view(doc, GV.MAIN), 200))
            imgs.addWidget(lab)
        left.addLayout(imgs)
        for line in GT.changes(t["design"], self.new) or ["Nada que se vea."]:
            left.addWidget(VK.note(line, "muted"))
        ok = VK.note("✓ Los diseños ya hechos no cambian solos. Tú eliges cuáles se ponen al día. Los demás se "
                     "quedan como están.", "muted")
        ok.setWordWrap(True)
        left.addWidget(ok)
        left.addStretch(1)
        body.addLayout(left, 1)
        right = QVBoxLayout()
        self.states = GT.made_states(self.cfg, t, pending=True)
        right.addWidget(_section(f"{len(self.states)} DISEÑOS SALIERON DE ESTA PLANTILLA" if len(self.states) != 1
                                 else "1 DISEÑO SALIÓ DE ESTA PLANTILLA"))
        self.checks = []
        for m in self.states:
            r = QHBoxLayout()
            c = QCheckBox(m.get("name") or os.path.basename(m["path"]))
            can = m["state"] == "update"
            c.setChecked(can)
            c.setEnabled(can or m["state"] == "delivered")    # exportado: sin marcar, pero se puede elegir
            c.toggled.connect(self._count)
            self.checks.append((c, m))
            r.addWidget(c, 1)
            r.addWidget(VK.note(m["text"], "muted" if can else "warn" if m["state"] == "delivered" else "faint"))
            right.addLayout(r)
        right.addStretch(1)
        body.addLayout(right, 1)
        lay.addLayout(body, 1)
        foot = QHBoxLayout()
        foot.addWidget(VK.note("Ponerlos al día se deshace de una vez.", "muted"), 1)
        only = VK.button("Guardar solo la plantilla", "ghost")
        only.clicked.connect(lambda: self.save(False))
        self.b_all = VK.button("", "primary")
        self.b_all.clicked.connect(lambda: self.save(True))
        foot.addWidget(only)
        foot.addWidget(self.b_all)
        lay.addLayout(foot)
        self.undo = []
        self._count()

    def _count(self):
        n = sum(1 for c, _m in self.checks if c.isChecked())
        self.b_all.setText(f"Guardar y poner al día {n}")
        self.b_all.setEnabled(n > 0)

    def save(self, update: bool):
        t = GT.get(self.cfg, self.t["id"])
        GT.revise(t, self.new)
        GT.save(self.cfg, t)
        if update:
            self.undo = GT.update_made(self.cfg, t, [m["path"] for c, m in self.checks if c.isChecked()], chosen=True)
            GT.save(self.cfg, t)
            self.view._template_undo = self.undo
        self.view.d.pop("editing_template", None)
        self.accept()


# ---------------------------------------------------------------------------------------------- entradas
def save_as_template(view):
    """Archivo › «Guardar como plantilla…» (o, si se está cambiando una, «Has cambiado la plantilla»)."""
    tid = view.d.get("editing_template")
    if tid:
        try:
            t = GT.get(view.cfg_dir, tid)
        except (OSError, ValueError):
            t = None
        if t is not None:
            return ReviseDialog(view, t).exec()
    return SaveDialog(view).exec()


def open_library(view):
    return LibraryDialog(view).exec()


def undo_update(view) -> bool:
    """«Ponerlos al día se deshace de una vez»."""
    undo = getattr(view, "_template_undo", None)
    if not undo:
        return False
    GT.undo_made(undo)
    view._template_undo = None
    return True
