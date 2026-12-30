"""FASHION · Colecciones (maqueta aprobada «A, tabla»): la vista sobre `fashion_collection`.

`CollectionsPage(view)` (QWidget) = a la izquierda las colecciones (nombre, temporada · categoría · n prendas;
«Nueva»; clic derecho: nombre, temporada, categoría, notas, duplicar, borrar); arriba «Añadir prenda ▾», «Añadir
todas sus combinaciones» y «Exportar hoja»; en medio las miniaturas lado a lado (arrastrar = ordenar, × = quitar;
doble clic = abrir la prenda con esa combinación); debajo la tabla «Solo lo que cambia» (`compare_rows` + `differs`,
columnas que cambian en negrita y la línea «Igual en todas: …») o «Todo».

La pone en su sitio `fashion_layout.show_collections(view, on)` (sesión de diseño); `show(view)` la abre así o, si
la distribución aún no la tiene, en una ventana aparte. Todo cambio pasa por `view.commit` (un paso de Ctrl+Z).
Las miniaturas se pintan con el `OffscreenRenderer` de la vista sobre la prenda ya caída; sin OpenGL, o mientras
cae, una tarjeta con sus colores.
"""
from __future__ import annotations

import hashlib
import json

from PySide6.QtCore import QMimeData, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QDrag, QFont, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea, QTableWidget,
                               QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

import fashion_collection as FC
import fashion_doc as FD
import theme as T

THUMB = QSize(180, 225)
MIME = "application/x-phootflow-collection-item"
ROLE = Qt.UserRole


class Card(QFrame):
    """Una prenda de la colección: miniatura, nombre, ×; se arrastra para ordenarla."""

    def __init__(self, page: "CollectionsPage", item: dict, label: str):
        super().__init__()
        self.page, self.item = page, item
        self.setObjectName("wsCard")
        self.setAcceptDrops(True)
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(4)
        top = QHBoxLayout()
        top.addStretch(1)
        self.x = QToolButton()
        self.x.setText("×")
        self.x.setToolTip("Quitar de la colección")
        self.x.setAccessibleName("Quitar de la colección")
        self.x.setObjectName("fcOut")              # como `fcAdd`: sin vestir salía blanco, con el × invisible
        self.x.setStyleSheet(f"QToolButton#fcOut {{ background: transparent; border: 0; border-radius: 6px; min-width: 24px; min-height: 24px;"
                             f" color: {T.TEXT_SOFT}; font-size: 15px; }}"
                             f"QToolButton#fcOut:hover {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}")
        self.x.clicked.connect(lambda: page.remove_item(item["id"]))
        top.addWidget(self.x)
        v.addLayout(top)
        self.img = QLabel()
        self.img.setFixedSize(THUMB)
        self.img.setAlignment(Qt.AlignCenter)
        v.addWidget(self.img)
        self.name = QLabel(label)
        self.name.setWordWrap(True)
        self.name.setMaximumWidth(THUMB.width())
        v.addWidget(self.name)
        self._press = None

    def set_image(self, img: QImage) -> None:
        self.img.setPixmap(QPixmap.fromImage(img).scaled(THUMB, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def mousePressEvent(self, e) -> None:
        self._press = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self._press is not None and (e.position().toPoint() - self._press).manhattanLength() > 8:
            self._press = None
            md = QMimeData()
            md.setData(MIME, self.item["id"].encode())
            drag = QDrag(self)
            drag.setMimeData(md)
            pm = self.img.pixmap()
            if pm is not None and not pm.isNull():
                drag.setPixmap(pm.scaled(90, 112, Qt.KeepAspectRatio))
            drag.exec(Qt.MoveAction)
        super().mouseMoveEvent(e)

    def mouseDoubleClickEvent(self, e) -> None:
        self.page.open_item(self.item["id"])

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        iid = bytes(e.mimeData().data(MIME)).decode()
        self.page.move_to(iid, self.item["id"])
        e.acceptProposedAction()


class CollectionsPage(QWidget):
    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.v = view
        self.mode = "diff"
        self.cid: str | None = None
        self.cards: dict[str, Card] = {}
        self._thumbs: dict[str, QImage] = {}       # firma → imagen
        self._pending: set = set()                 # mallas pedidas
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)
        # ---- izquierda: colecciones
        left = QVBoxLayout()
        h = QLabel("Colecciones")
        h.setObjectName("h1")
        left.addWidget(h)
        self.lst = QListWidget()
        self.lst.setMinimumWidth(220)
        self.lst.setMaximumWidth(280)
        self.lst.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lst.customContextMenuRequested.connect(self._list_menu)
        self.lst.currentItemChanged.connect(self._picked)
        left.addWidget(self.lst, 1)
        self.b_new = QPushButton("Nueva")
        self.b_new.clicked.connect(lambda: self.new_collection())
        left.addWidget(self.b_new)
        root.addLayout(left)
        # ---- derecha: cabecera, miniaturas, tabla
        right = QVBoxLayout()
        head = QHBoxLayout()
        self.title = QLabel("")
        self.title.setObjectName("h1")
        self.meta = QLabel("")
        self.meta.setObjectName("muted")
        tb = QVBoxLayout()
        tb.addWidget(self.title)
        tb.addWidget(self.meta)
        head.addLayout(tb, 1)
        self.b_add = QToolButton()
        self.b_add.setText("Añadir prenda ▾")
        self.b_add.setPopupMode(QToolButton.InstantPopup)
        self.b_add.setObjectName("fcAdd")          # el estilo común no viste los QToolButton: salía blanco
        self.b_add.setStyleSheet(
            f"QToolButton#fcAdd {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 8px;"
            f" padding: 7px 14px; color: {T.TEXT}; }}"
            f"QToolButton#fcAdd:hover {{ background: {T.SURFACE_3}; }}"
            f"QToolButton#fcAdd:disabled {{ color: {T.FAINT}; }}"
            "QToolButton#fcAdd::menu-indicator { image: none; }")
        self.add_menu = QMenu(self.b_add)
        self.add_menu.aboutToShow.connect(self._fill_add_menu)
        self.b_add.setMenu(self.add_menu)
        self.b_all = QPushButton("Añadir todas sus combinaciones")
        self.b_all.setToolTip("La prenda abierta con cada una de sus combinaciones de color")
        self.b_all.clicked.connect(lambda: self.add_all_colorways())
        self.b_sheet = QPushButton("Exportar hoja")
        self.b_sheet.setObjectName("primary")
        self.b_sheet.clicked.connect(lambda: self.export_sheet())
        for b in (self.b_add, self.b_all, self.b_sheet):
            head.addWidget(b)
        right.addLayout(head)
        self.strip = QWidget()
        self.strip_lay = QHBoxLayout(self.strip)
        self.strip_lay.setContentsMargins(0, 0, 0, 0)
        self.strip_lay.setSpacing(10)
        self.strip_lay.addStretch(1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(self.strip)
        sc.setMinimumHeight(THUMB.height() + 90)
        right.addWidget(sc)
        self.thumbs = sc
        self.empty = QLabel("")
        self.empty.setObjectName("empty")
        self.empty.setWordWrap(True)
        right.addWidget(self.empty)
        mode = QHBoxLayout()
        self.b_diff = QPushButton("Solo lo que cambia")
        self.b_all_cols = QPushButton("Todo")
        for b, m in ((self.b_diff, "diff"), (self.b_all_cols, "all")):
            b.setCheckable(True)
            b.setObjectName("chip")
            b.clicked.connect(lambda _=False, m=m: self.set_mode(m))
            mode.addWidget(b)
        mode.addStretch(1)
        right.addLayout(mode)
        self.same = QLabel("")
        self.same.setObjectName("muted")
        self.same.setWordWrap(True)
        right.addWidget(self.same)
        self.table = QTableWidget(0, 0)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.cellDoubleClicked.connect(lambda r, c: self.open_item(self._row_ids[r]))
        right.addWidget(self.table, 1)
        self.space = QWidget()                     # sin prendas: el aviso arriba y nada debajo, no una tabla en blanco
        right.addWidget(self.space, 1)
        root.addLayout(right, 1)
        self._row_ids: list[str] = []
        self.rows: list[dict] = []
        self.differs: set = set()
        if hasattr(view, "loader"):
            view.loader.done.connect(self._mesh_done)
        self.set_mode("diff")

    # ------------------------------------------------------------------ avisos (sustituibles)
    def _ask_text(self, label: str, text: str = "") -> str | None:
        s, ok = QInputDialog.getText(self, "Colecciones", label, text=text)
        return s if ok else None

    def _ask_multi(self, label: str, text: str = "") -> str | None:
        s, ok = QInputDialog.getMultiLineText(self, "Colecciones", label, text)
        return s if ok else None

    def _ask(self, text: str) -> bool:
        return QMessageBox.question(self, "Colecciones", text) == QMessageBox.Yes

    def _ask_path(self, name: str) -> str | None:
        p, _ = QFileDialog.getSaveFileName(self, "Exportar hoja de la colección", name + ".png", "Imagen PNG (*.png)")
        return p or None

    def _info(self, text: str) -> None:
        QMessageBox.information(self, "Colecciones", text)

    # ------------------------------------------------------------------ datos
    @property
    def doc(self) -> dict | None:
        return self.v.doc

    def coll(self) -> dict | None:
        return FC.find(self.doc, self.cid) if self.doc else None

    def _commit(self, label: str) -> None:
        self.v.commit(label, what="none")
        self.refresh()

    def refresh(self) -> None:
        """Vuelve a leer el proyecto (tras deshacer, abrir otro proyecto…)."""
        if not self.doc:
            self.lst.clear()
            self._show(None)
            return
        if FC.clean(self.doc):
            self.v.commit("Colecciones: quitar lo borrado", what="none")
        cols = FC.collections(self.doc)
        if self.cid not in {c["id"] for c in cols}:
            self.cid = cols[0]["id"] if cols else None
        self.lst.blockSignals(True)
        self.lst.clear()
        for c in cols:
            sub = " · ".join(x for x in (c.get("season"), c.get("category"), f"{len(c['items'])} prendas") if x)
            it = QListWidgetItem(f"{c['name']}\n{sub}")
            it.setData(ROLE, c["id"])
            self.lst.addItem(it)
            if c["id"] == self.cid:
                self.lst.setCurrentItem(it)
        self.lst.blockSignals(False)
        self._show(self.coll())

    def _picked(self, it, _prev=None) -> None:
        if it is not None:
            self.cid = it.data(ROLE)
            self._show(self.coll())

    def _show(self, c: dict | None) -> None:
        for b in (self.b_add, self.b_all, self.b_sheet, self.b_diff, self.b_all_cols):
            b.setEnabled(c is not None)
        full = bool(c and c["items"])
        for w in (self.thumbs, self.table, self.b_diff, self.b_all_cols, self.same):
            w.setVisible(full)
        self.space.setVisible(not full)
        self.title.setText(c["name"] if c else "")
        self.meta.setText(" · ".join(x for x in (c.get("season"), c.get("category")) if x) if c else "")
        while self.strip_lay.count() > 1:
            w = self.strip_lay.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        self.cards = {}
        if c is None:
            self.empty.setText("Crea una colección con «Nueva» para ver prendas y combinaciones lado a lado.")
            self.empty.show()
            self._fill_table()
            return
        self.empty.setText("Añade prendas con «Añadir prenda ▾».")
        self.empty.setVisible(not c["items"])
        for it in c["items"]:
            card = Card(self, it, FC.item_label(self.doc, it))
            self.cards[it["id"]] = card
            self.strip_lay.insertWidget(self.strip_lay.count() - 1, card)
            card.set_image(self._thumb(it))
        self._fill_table()

    # ------------------------------------------------------------------ miniaturas
    def _sig(self, g: dict, key) -> str:
        data = {k: g.get(k) for k in ("material", "pieces", "layers", "wash", "lining", "size", "garment")}
        return hashlib.sha1((json.dumps(data, sort_keys=True, default=str) + repr(key)).encode()).hexdigest()

    def _placeholder(self, g: dict | None) -> QImage:
        img = QImage(THUMB, QImage.Format_ARGB32_Premultiplied)
        img.fill(QColor("#FFFFFF"))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        cols = FD.colorway_swatches({"data": FD.capture_colors(g)}) if g else []
        w = THUMB.width() - 40
        for i, c in enumerate(cols[:5] or ["#D8D8D8"]):
            p.setBrush(QColor(c))
            p.setPen(QColor("#C9CBD1"))
            p.drawRoundedRect(20 + i * (w // 5), THUMB.height() // 2 - 18, w // 5 - 6, 36, 6, 6)
        p.end()
        return img

    def _thumb(self, item: dict) -> QImage:
        g = FC.item_garment(self.doc, item)
        defn = self.v.defn(g) if g else None
        if g is None or defn is None:
            return self._placeholder(g)
        key = self.v._key(g)
        sig = self._sig(g, key)
        if sig in self._thumbs:
            return self._thumbs[sig]
        mesh = self.v.meshes.get(key)
        if mesh is None:
            if key not in self.v.loading and getattr(self.v, "gl_ok", False):
                self._pending.add(key)
                self.v._build_async(key, defn, g["size"])
            return self._placeholder(g)
        off = self._renderer()
        if off is None:
            return self._placeholder(g)
        try:
            img = FC.render_thumbs(off, self.doc, {"items": [item]}, {g["garment"]: defn},
                                   lambda _g, _d: mesh, (THUMB.width() * 2, THUMB.height() * 2))[0][1]
        except Exception:  # noqa: BLE001  (una miniatura que falla no tumba la página)
            return self._placeholder(g)
        self._thumbs[sig] = img
        return img

    def _renderer(self):
        if not getattr(self.v, "gl_ok", False):
            return None
        if not hasattr(self.v, "_off"):
            import fashion_gl as FGL
            self.v._off = FGL.OffscreenRenderer()
        return self.v._off if self.v._off.ok else None

    def _mesh_done(self, key, _res) -> None:
        if key in self._pending:
            self._pending.discard(key)
            QTimer.singleShot(0, self._redraw_thumbs)

    def _redraw_thumbs(self) -> None:
        c = self.coll()
        if c is None:
            return
        for it in c["items"]:
            card = self.cards.get(it["id"])
            if card is not None:
                card.set_image(self._thumb(it))

    def thumbs_for_sheet(self, c: dict) -> list:
        return [(it["id"], self._thumb(it)) for it in c["items"]]

    # ------------------------------------------------------------------ tabla
    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.b_diff.setChecked(mode == "diff")
        self.b_all_cols.setChecked(mode == "all")
        self._fill_table()

    def _cell(self, key: str, v) -> str:
        if key == "colors":
            return " ".join(v)
        return str(v) if v not in (None, "") else "—"

    def _fill_table(self) -> None:
        c = self.coll()
        cat = getattr(self.v, "cat", {}) or {}
        self.rows, self.differs = FC.compare_rows(self.doc, c, cat) if c else ([], set())
        self._row_ids = [r["id"] for r in self.rows]
        cols = [(k, n) for k, n in FC.COLUMNS if self.mode == "all" or k in self.differs]
        same = [(k, n) for k, n in FC.COLUMNS if k not in self.differs]
        if self.rows and same:
            first = self.rows[0]
            self.same.setText("Igual en todas: " + " · ".join(f"{n}: {self._cell(k, first[k])}" for k, n in same))
        else:
            self.same.setText("")
        self.same.setVisible(bool(self.rows) and bool(same))
        headers = ["Prenda"] + [n for _, n in cols]
        self.table.clear()
        self.table.setColumnCount(len(headers))
        self.table.setRowCount(len(self.rows))
        self.table.setHorizontalHeaderLabels(headers)
        bold = QFont(self.table.font())
        bold.setBold(True)
        for j, (k, _n) in enumerate(cols, 1):
            if k in self.differs:
                self.table.horizontalHeaderItem(j).setFont(bold)
        for i, r in enumerate(self.rows):
            self.table.setItem(i, 0, QTableWidgetItem(r["label"]))
            for j, (k, _n) in enumerate(cols, 1):
                it = QTableWidgetItem(self._cell(k, r[k]))
                if k in self.differs:
                    it.setFont(bold)
                self.table.setItem(i, j, it)
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)     # sobre sus datos: «Capas de arte» quedaba lejos de su número
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        if headers:
            hh.setStretchLastSection(True)

    # ------------------------------------------------------------------ colecciones
    def new_collection(self, name: str | None = None) -> dict | None:
        if self.doc is None:
            return None
        name = name if name is not None else self._ask_text("Nombre de la colección:", "Nueva colección")
        if name is None:
            return None
        c = FC.new_collection(self.doc, name)
        self.cid = c["id"]
        self._commit("Nueva colección")
        return c

    def _list_menu(self, pos) -> None:
        it = self.lst.itemAt(pos)
        if it is None:
            return
        self.cid = it.data(ROLE)
        m = QMenu(self)
        for text, op in (("Nombre…", "name"), ("Temporada…", "season"), ("Categoría…", "category"),
                         ("Notas…", "notes"), (None, None), ("Duplicar", "dup"), ("Borrar", "del")):
            if text is None:
                m.addSeparator()
            else:
                m.addAction(text, lambda op=op: self.collection_op(op))
        m.exec(self.lst.mapToGlobal(pos))

    def collection_op(self, op: str, value: str | None = None) -> bool:
        c = self.coll()
        if c is None:
            return False
        if op in ("name", "season", "category"):
            lab = {"name": "Nombre:", "season": "Temporada (p. ej. Primavera-Verano 27):",
                   "category": "Categoría (p. ej. Equipación deportiva):"}[op]
            value = value if value is not None else self._ask_text(lab, c.get(op, ""))
            if value is None or not FC.update(self.doc, c["id"], **{op: value}):
                return False
            self._commit({"name": "Renombrar la colección", "season": "Temporada de la colección",
                          "category": "Categoría de la colección"}[op])
        elif op == "notes":
            value = value if value is not None else self._ask_multi("Notas:", c.get("notes", ""))
            if value is None or not FC.update(self.doc, c["id"], notes=value):
                return False
            self._commit("Notas de la colección")
        elif op == "dup":
            d = FC.new_collection(self.doc, c["name"] + " (copia)", c.get("season", ""), c.get("category", ""),
                                  c.get("notes", ""))
            for it in c["items"]:
                FC.add_item(self.doc, d["id"], it["garment"], it.get("colorway"), it.get("note", ""))
            self.cid = d["id"]
            self._commit("Duplicar la colección")
        elif op == "del":
            if not self._ask(f"¿Borrar la colección «{c['name']}»? Las prendas siguen en el proyecto."):
                return False
            FC.remove_collection(self.doc, c["id"])
            self.cid = None
            self._commit("Borrar la colección")
        else:
            return False
        return True

    # ------------------------------------------------------------------ prendas
    def _fill_add_menu(self) -> None:
        self.add_menu.clear()
        if not self.doc:
            return
        for g in self.doc["garments"]:
            if not g.get("colorways"):
                self.add_menu.addAction(f"{g['name']} · {g['size']}", lambda g=g: self.add_item(g["id"], None))
                continue
            sub = self.add_menu.addMenu(f"{g['name']} · {g['size']}")
            sub.addAction("Colores de ahora", lambda g=g: self.add_item(g["id"], None))
            for cw in g["colorways"]:
                sub.addAction(cw["name"], lambda g=g, cw=cw: self.add_item(g["id"], cw["id"]))

    def add_item(self, gid: str, colorway: str | None) -> bool:
        c = self.coll() or self.new_collection("Nueva colección")
        if c is None:
            return False
        if FC.add_item(self.doc, c["id"], gid, colorway) is None:
            self._info("Esa prenda con esa combinación ya está en la colección.")
            return False
        self._commit("Añadir a la colección")
        return True

    def add_all_colorways(self) -> int:
        g, c = self.v.cur(), self.coll()
        if g is None or c is None:
            self._info("Abre primero la prenda en el proyecto.")
            return 0
        n = len(FC.add_all_colorways(self.doc, c["id"], g["id"]))
        if n:
            self._commit("Añadir todas sus combinaciones")
        return n

    def remove_item(self, iid: str) -> None:
        c = self.coll()
        if c and FC.remove_item(self.doc, c["id"], iid):
            self._commit("Quitar de la colección")

    def move_to(self, iid: str, before: str) -> None:
        c = self.coll()
        if c is None or iid == before:
            return
        ids = [it["id"] for it in c["items"]]
        if iid in ids and before in ids and FC.move_item(self.doc, c["id"], iid, ids.index(before)):
            self._commit("Ordenar la colección")

    def open_item(self, iid: str) -> None:
        """La prenda abierta en el proyecto, con la combinación del elemento."""
        c = self.coll()
        it = next((x for x in (c or {}).get("items", []) if x["id"] == iid), None)
        g = next((x for x in self.doc["garments"] if it and x["id"] == it["garment"]), None)
        if g is None:
            return
        self.doc["active"] = g["id"]
        if it.get("colorway") and FD.apply_colorway(g, it["colorway"]):
            self.v.commit("Aplicar combinación", what="all")
        else:
            self.v.refresh_all(refit=True)
        show(self.v, False)

    def export_sheet(self, path: str | None = None) -> str | None:
        c = self.coll()
        if c is None or not c["items"]:
            self._info("La colección no tiene prendas.")
            return None
        import free_export_ui as FEU
        if not FEU.ask(self, "fashion"):                 # versión gratuita (D-274): 2048 px, se dice una vez
            return None
        path = path or self._ask_path(c["name"])
        if not path:
            return None
        rows, _ = FC.compare_rows(self.doc, c, getattr(self.v, "cat", {}) or {})
        out = FC.export_sheet(path, self.doc, c, self.thumbs_for_sheet(c), rows, cell=(THUMB.width(), THUMB.height()))
        if hasattr(self.v, "_note_export"):
            self.v._note_export(out)
        return out


def page(view) -> CollectionsPage:
    """La página de la vista (una sola)."""
    p = getattr(view, "collections_page", None)
    if p is None:
        p = view.collections_page = CollectionsPage(view)
    return p


def show(view, on: bool | None = None) -> bool:
    """Enseña u oculta Colecciones: en la distribución (`fashion_layout.show_collections`) o en una ventana."""
    p = page(view)
    if on is None:
        on = not p.isVisible()
    if on:
        p.refresh()
    try:
        import fashion_layout as FL
        fn = getattr(FL, "show_collections", None)
    except ImportError:
        fn = None
    if fn is not None:
        fn(view, on)
        return on
    if on:
        if p.parent() is None:
            p.setWindowTitle("Fashion · Colecciones")
            p.resize(1180, 760)
        p.show()
        p.raise_()
    else:
        p.hide()
    return on

