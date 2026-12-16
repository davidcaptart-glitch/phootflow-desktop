"""Ventana de PHOOTFLOW LIBRARY (y la ficha de ENTITY HUB de cada entidad).

La abre el botón «Library» del carril: `shell_wiring.open_library(shell)` → `open_library(shell)`. Una sola ventana,
no modal, como Academy: el proyecto abierto sigue detrás.

- Explorar: buscar por texto, tipo (con subtipos) y **relaciones** (todas las entidades elegidas a la vez), con
  sugeridas o solo publicables.
- Entidades: las propias de LIBRARY y las de los workspaces (marcas, clubes, productos); la ficha es la de ENTITY HUB
  (áreas de su plantilla, proyectos, colaboradores, portal, actividad).
- Por decidir: lo sugerido (por el nombre, la IA…), que solo cuenta al confirmarlo.
- Añadir: indexar carpetas o archivos (por referencia), leer la biblioteca de Flow y los workspaces, duplicados.
- A la derecha, la ficha del archivo: tipo, estado, visibilidad, etiquetas, entidades, sugerencias, privacidad.

Estilo: solo tokens y objectNames de `theme.py` (docs/estilo_comun.md). Nada aquí toca un archivo del usuario.
"""
from __future__ import annotations

import os
import queue
import re
import sys
import time

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QImageReader, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSplitter, QStackedWidget,
                               QTextEdit, QVBoxLayout, QWidget)

import icons as IC
from entity_hub import hub as H
from library import catalog as C
from library import schema as S

PAGES = (("explore", "Explorar", "search"), ("entities", "Entidades", "group"),
         ("pending", "Por decidir", "review"), ("add", "Añadir", "plus"))
THUMB = 132
THUMB_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
TYPE_ICON = {"photo": "image", "image": "image", "video": "events", "animation": "events", "vector": "vector",
             "design": "graphics", "document": "text", "garment": "fashion", "footwear": "fashion",
             "accessory": "fashion", "product": "studio_photo", "model3d": "layers", "material": "palette",
             "pattern": "fashion", "production": "export", "font": "text", "resource": "lut", "template": "layers",
             "project_file": "folder", "file": "folder"}
OPEN_ENV = {"photo": "studio", "design": "graphics", "vector": "vector"}
_WINDOW = None


def _cfg_dir(shell) -> str:
    for mod in (sys.modules.get("__main__"), sys.modules.get("app")):
        if mod is not None and isinstance(getattr(mod, "CFG_DIR", None), str):
            return mod.CFG_DIR
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "PhootFlow")


def open_library(shell) -> "LibraryWindow":
    """Punto de entrada del carril. Una sola ventana; si ya está, la trae delante."""
    global _WINDOW
    if _WINDOW is None:
        _WINDOW = LibraryWindow(_cfg_dir(shell), host=shell, parent=shell)
    _WINDOW.show()
    _WINDOW.raise_()
    _WINDOW.activateWindow()
    return _WINDOW


def _label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def _button(text: str, name: str = "ghost", fn=None, icon: str | None = None) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    if icon:
        b.setIcon(IC.icon(icon, 16))
    if fn:
        b.clicked.connect(fn)
    return b


def _when(t: float) -> str:
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(t)) if t else ""


# ====================================================================== miniaturas
class ThumbLoader(QThread):
    """Miniaturas de las imágenes en un hilo (solo lee el archivo, nunca el catálogo)."""
    ready = Signal(str, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.q: queue.Queue = queue.Queue()
        self.done: set[str] = set()
        self._stop = False

    def want(self, aid: str, path: str) -> None:
        if aid not in self.done and os.path.splitext(path)[1].lower() in THUMB_EXT:
            self.done.add(aid)
            self.q.put((aid, path))

    def stop(self) -> None:
        self._stop = True
        self.q.put(None)
        self.wait(2000)

    def run(self) -> None:
        while not self._stop:
            job = self.q.get()
            if job is None:
                break
            aid, path = job
            r = QImageReader(path)
            r.setAutoTransform(True)
            sz = r.size()
            if sz.isValid() and sz.width() > 0:
                k = THUMB / max(sz.width(), sz.height())
                r.setScaledSize(QSize(max(1, int(sz.width() * k)), max(1, int(sz.height() * k))))
            img = r.read()
            if not img.isNull():
                self.ready.emit(aid, img)


class AssetGrid(QListWidget):
    """Rejilla de activos (miniatura o icono del tipo). Emite el id del elegido."""
    picked = Signal(str)

    def __init__(self, win: "LibraryWindow"):
        super().__init__()
        self.win = win
        self.setObjectName("grid")
        self.setViewMode(QListWidget.IconMode)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setIconSize(QSize(THUMB, THUMB))
        self.setGridSize(QSize(THUMB + 28, THUMB + 44))
        self.setWordWrap(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.currentItemChanged.connect(lambda it, _p: it and self.picked.emit(it.data(Qt.UserRole)))
        self.itemDoubleClicked.connect(lambda it: self.win.open_asset(it.data(Qt.UserRole)))
        self._items: dict[str, QListWidgetItem] = {}

    def fill(self, rows: list[dict]) -> None:
        self.clear()
        self._items = {}
        for r in rows:
            it = QListWidgetItem(self.win.type_icon(r["type"]), r["name"])
            it.setData(Qt.UserRole, r["id"])
            it.setToolTip(f"{r['name']}\n{self.win.cat.schema.asset_label(r['type'])}\n{r['path']}")
            pm = self.win.thumbs.get(r["id"])
            if pm is not None:
                it.setIcon(QIcon(pm))
            else:
                self.win.loader.want(r["id"], r["path"])
            self.addItem(it)
            self._items[r["id"]] = it

    def set_thumb(self, aid: str, pm: QPixmap) -> None:
        it = self._items.get(aid)
        if it is not None:
            it.setIcon(QIcon(pm))

    def selected_ids(self) -> list[str]:
        return [it.data(Qt.UserRole) for it in self.selectedItems()]


# ====================================================================== diálogos
class EntityPicker(QDialog):
    """Elegir una entidad (de LIBRARY o de un workspace), con buscador y filtro de tipo."""

    def __init__(self, cat: C.Catalog, types=None, title: str = "Elegir una entidad", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(460, 520)
        self.cat = cat
        self.types = list(types or [])
        v = QVBoxLayout(self)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Buscar por nombre…")
        self.kind = QComboBox()
        self.kind.addItem("Todos los tipos", "")
        for t in (self.types or sorted(cat.schema.entities, key=cat.schema.entity_label)):
            if t != S.ANY and t in cat.schema.entities:
                self.kind.addItem(cat.schema.entity_label(t), t)
        row = QHBoxLayout()
        row.addWidget(self.q, 1)
        row.addWidget(self.kind)
        v.addLayout(row)
        self.list = QListWidget()
        self.list.setObjectName("list")
        self.list.itemDoubleClicked.connect(lambda _: self.accept())
        v.addWidget(self.list, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.q.textChanged.connect(self.fill)
        self.kind.currentIndexChanged.connect(self.fill)
        self.fill()

    def fill(self) -> None:
        self.list.clear()
        t = self.kind.currentData()
        types = [t] if t else (self.types or [None])
        for tt in types:
            for e in self.cat.entities(type=tt, text=self.q.text()):
                it = QListWidgetItem(f"{e['name']}   ·   {self.cat.schema.entity_label(e['type'])}")
                it.setData(Qt.UserRole, e["ref"])
                self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    def ref(self) -> str | None:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None


class NewEntityDialog(QDialog):
    def __init__(self, cat: C.Catalog, parent=None, kind: str = "client"):
        super().__init__(parent)
        self.setWindowTitle("Nueva entidad")
        self.cat = cat
        f = QFormLayout(self)
        self.kind = QComboBox()
        for t in sorted(cat.schema.entities, key=cat.schema.entity_label):
            self.kind.addItem(cat.schema.entity_label(t), t)
        self.kind.setCurrentIndex(max(0, self.kind.findData(kind)))
        self.name = QLineEdit()
        self.desc = QTextEdit()
        self.desc.setMaximumHeight(90)
        self.email = QLineEdit()
        self.phone = QLineEdit()
        f.addRow("Tipo", self.kind)
        f.addRow("Nombre", self.name)
        f.addRow("Descripción", self.desc)
        f.addRow("Correo", self.email)
        f.addRow("Teléfono", self.phone)
        f.addRow(_label("Los clubes, marcas y productos se crean en su workspace (SPORTS, BRAND, PRODUCT) y aparecen "
                        "aquí solos.", "faint", True))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def values(self) -> dict:
        data = {k: w.text().strip() for k, w in (("email", self.email), ("phone", self.phone)) if w.text().strip()}
        return {"type": self.kind.currentData(), "name": self.name.text().strip(),
                "description": self.desc.toPlainText().strip(), "data": data}


class RelateDialog(QDialog):
    """«<esto> <predicado> <entidad>»: solo los predicados que el esquema admite para lo elegido."""

    def __init__(self, cat: C.Catalog, subject: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Relacionar")
        self.cat = cat
        self.subject = subject
        st = cat.type_of(subject)
        v = QVBoxLayout(self)
        self.pred = QComboBox()
        for pid, p in cat.schema.predicates.items():
            if S.ANY in p["subject"] or st in p["subject"]:
                self.pred.addItem(p["label"], pid)
        v.addWidget(_label("Relación", "meta"))
        v.addWidget(self.pred)
        v.addWidget(_label("Con", "meta"))
        self.target = _label("—", "muted")
        self.target_ref: str | None = None
        pick = _button("Elegir entidad…", "ghost", self.choose)
        row = QHBoxLayout()
        row.addWidget(self.target, 1)
        row.addWidget(pick)
        v.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def choose(self) -> None:
        p = self.cat.schema.predicates.get(self.pred.currentData(), {})
        types = [t for t in p.get("object", []) if t not in (S.ANY, S.ASSET)] if S.ANY not in p.get("object", [S.ANY]) else []
        d = EntityPicker(self.cat, types, parent=self)
        if d.exec() and d.ref():
            self.target_ref = d.ref()
            self.target.setText(self.cat.entity(self.target_ref)["name"])


class MemberDialog(QDialog):
    def __init__(self, hub: H.Hub, ref: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Añadir colaborador")
        self.hub, self.ref = hub, ref
        f = QFormLayout(self)
        self.name = QLineEdit()
        self.email = QLineEdit()
        self.role = QComboBox()
        for rid, r in hub.roles.items():
            self.role.addItem(r.get("label", rid), rid)
        self.areas = QListWidget()
        self.areas.setObjectName("list")
        for a in hub.areas(ref):
            if a["kind"] in ("assets", "archive", "entities", "people", "projects"):
                it = QListWidgetItem(a["label"])
                it.setData(Qt.UserRole, a["id"])
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Unchecked)
                self.areas.addItem(it)
        self.role.currentIndexChanged.connect(self._defaults)
        f.addRow("Nombre", self.name)
        f.addRow("Correo", self.email)
        f.addRow("Rol", self.role)
        f.addRow("Puede ver", self.areas)
        f.addRow(_label("Formar parte de la entidad no da acceso a nada: solo verá las áreas marcadas.", "faint", True))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self._defaults()

    def _defaults(self) -> None:
        d = set(self.hub.roles.get(self.role.currentData(), {}).get("default_areas") or [])
        for i in range(self.areas.count()):
            it = self.areas.item(i)
            it.setCheckState(Qt.Checked if "*" in d or it.data(Qt.UserRole) in d else Qt.Unchecked)

    def values(self) -> dict:
        areas = [self.areas.item(i).data(Qt.UserRole) for i in range(self.areas.count())
                 if self.areas.item(i).checkState() == Qt.Checked]
        return {"name": self.name.text().strip(), "email": self.email.text().strip(),
                "role": self.role.currentData(), "areas": areas}


# ====================================================================== ficha del activo
class AssetPanel(QScrollArea):
    """Panel derecho: el archivo elegido, sus entidades, sugerencias, privacidad y rastro."""

    def __init__(self, win: "LibraryWindow"):
        super().__init__()
        self.win = win
        self.cat = win.cat
        self.aid: str | None = None
        self.setWidgetResizable(True)
        self.setMinimumWidth(320)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self._busy = False
        body = QWidget()
        self.v = QVBoxLayout(body)
        self.v.setContentsMargins(18, 18, 18, 18)
        self.v.setSpacing(8)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(160)
        self.title = _label("Elige un archivo", "h1", True)
        self.path = _label("", "faint", True)
        self.path.setMinimumWidth(1)
        self.path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row = QHBoxLayout()
        self.b_open = _button("Abrir", "ghost", lambda: self.aid and self.win.open_asset(self.aid), "open")
        self.b_show = _button("Mostrar en la carpeta", "ghost", self.reveal, "folder")
        row.addWidget(self.b_open)
        row.addWidget(self.b_show)
        row.addStretch(1)
        form = QFormLayout()
        self.type = QComboBox()
        for t in sorted(self.cat.schema.assets, key=lambda t: (self.cat.schema.root(t), self.cat.schema.depth(t), t)):
            self.type.addItem(("    " * self.cat.schema.depth(t)) + self.cat.schema.asset_label(t), t)
        self.type.activated.connect(self.change_type)
        self.status = QComboBox()
        for k, lb in C.STATUSES.items():
            self.status.addItem(lb, k)
        self.status.activated.connect(lambda _: self._update(status=self.status.currentData()))
        self.vis = QComboBox()
        for k, lb in C.VISIBILITY.items():
            self.vis.addItem(lb, k)
        self.vis.activated.connect(lambda _: self._update(perms={"visibility": self.vis.currentData()}))
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("etiquetas, separadas por comas")
        self.tags.editingFinished.connect(
            lambda: self._update(tags=[t.strip() for t in self.tags.text().split(",") if t.strip()]))
        for w in (self.type, self.status, self.vis, self.tags):
            w.setMinimumWidth(80)
            w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon) if isinstance(w, QComboBox) else None
        form.addRow("Tipo", self.type)
        form.addRow("Estado", self.status)
        form.addRow("Visible para", self.vis)
        form.addRow("Etiquetas", self.tags)
        self.privacy = _label("", "warn", True)
        self.link = _label("", "meta")
        ent_head = QHBoxLayout()
        ent_head.addWidget(_label("ENTIDADES", "cardTitle"))
        ent_head.addStretch(1)
        ent_head.addWidget(_button("Relacionar…", "ghost", self.relate, "plus"))
        self.facets = QListWidget()
        self.facets.setObjectName("list")
        self.facets.setMaximumHeight(170)
        self.facets.itemDoubleClicked.connect(lambda it: self.win.show_entity(it.data(Qt.UserRole)))
        self.pending = QListWidget()
        self.pending.setObjectName("list")
        self.pending.setMaximumHeight(120)
        prow = QHBoxLayout()
        prow.addWidget(_button("Confirmar", "ghost", lambda: self._decide(True), "check"))
        prow.addWidget(_button("No es", "ghost", lambda: self._decide(False), "x"))
        prow.addStretch(1)
        self.trail = _label("", "faint", True)
        for w in (self.preview, self.title, self.path):
            self.v.addWidget(w)
        self.v.addLayout(row)
        self.v.addLayout(form)
        self.v.addWidget(self.link)
        self.v.addWidget(self.privacy)
        self.v.addLayout(ent_head)
        self.v.addWidget(self.facets)
        self.v.addWidget(_label("SUGERENCIAS", "cardTitle"))
        self.v.addWidget(self.pending)
        self.v.addLayout(prow)
        self.v.addWidget(_label("HISTORIAL", "cardTitle"))
        self.v.addWidget(self.trail)
        self.v.addStretch(1)
        self.setWidget(body)
        self.show_asset(None)

    def show_asset(self, aid: str | None) -> None:
        self.aid = aid
        card = None
        if aid:
            try:
                card = self.cat.asset_card(aid)
            except C.CatalogError:
                card = None
        for w in (self.b_open, self.b_show, self.type, self.status, self.vis, self.tags, self.facets, self.pending):
            w.setEnabled(card is not None)
        if not card:
            self.title.setText("Elige un archivo")
            for w in (self.path, self.link, self.privacy, self.trail):
                w.setText("")
            self.preview.clear()
            self.facets.clear()
            self.pending.clear()
            return
        a = card["asset"]
        self._busy = True
        self.title.setText(a["name"])
        self.path.setText(a["path"])
        pm = self.win.thumbs.get(a["id"])
        self.preview.setPixmap(pm if pm is not None else self.win.type_icon(a["type"]).pixmap(64, 64))
        self.type.setCurrentIndex(max(0, self.type.findData(a["type"])))
        self.status.setCurrentIndex(max(0, self.status.findData(a["status"])))
        self.vis.setCurrentIndex(max(0, self.vis.findData(a["perms"].get("visibility", "private"))))
        self.tags.setText(", ".join(a["tags"]))
        origin = a["workspace"] or a["module"]
        link = {"ok": "", "modified": " · cambió desde que se indexó", "missing": " · no se encuentra el archivo"}
        self.link.setText(f"De {origin} · añadido {_when(a['added'])}{link.get(card['link'], '')}")
        pv = card["privacy"]
        self.privacy.setText("No se puede publicar: " + " ".join(pv["reasons"]) if pv["blocked"] else "")
        self.privacy.setVisible(pv["blocked"])
        self.facets.clear()
        for etype, items in card["facets"].items():
            for x in items:
                e = x["entity"]
                how = "por estar en" if x["predicate"] == "via" else \
                    self.cat.schema.predicates.get(x["predicate"], {}).get("label", x["predicate"])
                it = QListWidgetItem(f"{self.cat.schema.entity_label(etype)}: {e['name']}   ({how})")
                it.setData(Qt.UserRole, e["ref"])
                self.facets.addItem(it)
        self.pending.clear()
        for r in card["pending"]:
            e = self.cat.entity(r["object"])
            it = QListWidgetItem(f"{self.cat.schema.predicates.get(r['predicate'], {}).get('label', '')} "
                                 f"{e['name'] if e else r['object']} · {C.SOURCES.get(r['source'], r['source'])} "
                                 f"{int(r['score'] * 100)} %")
            it.setData(Qt.UserRole, r["id"])
            self.pending.addItem(it)
        lines = []
        for t in card["trail"][-6:]:
            who = t["by"] or C.SOURCES.get(t["source"], t["source"])
            lines.append(f"{_when(t['at'])} · {t['field']}: {t['old'] or '—'} → {t['new']} ({who})")
        self.trail.setText("\n".join(lines))
        self._busy = False

    def _update(self, **kw) -> None:
        if self._busy or not self.aid:
            return
        self.cat.update_asset(self.aid, by="", **kw)
        self.show_asset(self.aid)

    def change_type(self, _i=None) -> None:
        if self._busy or not self.aid:
            return
        self.cat.set_type(self.aid, self.type.currentData())
        self.show_asset(self.aid)
        self.win.refresh_results()

    def relate(self) -> None:
        if not self.aid:
            return
        d = RelateDialog(self.cat, C.asset_ref(self.aid), self)
        if d.exec() and d.target_ref:
            try:
                self.cat.relate(C.asset_ref(self.aid), d.pred.currentData(), d.target_ref)
            except C.CatalogError as exc:
                self.win.info(str(exc))
            self.show_asset(self.aid)

    def _decide(self, yes: bool) -> None:
        it = self.pending.currentItem()
        if not it:
            return
        (self.cat.confirm if yes else self.cat.reject)(it.data(Qt.UserRole))
        self.show_asset(self.aid)
        self.win.refresh_pending()

    def reveal(self) -> None:
        a = self.cat.asset(self.aid) if self.aid else None
        if a and os.path.exists(a["path"]) and sys.platform == "win32":
            import subprocess
            subprocess.Popen(["explorer", "/select,", os.path.normpath(a["path"])])


# ====================================================================== ficha de la entidad (ENTITY HUB)
class EntityView(QWidget):
    def __init__(self, win: "LibraryWindow"):
        super().__init__()
        self.win = win
        self.cat, self.hub = win.cat, win.hub
        self.ref: str | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 12)
        v.setSpacing(8)
        self.title = _label("Elige una entidad", "h1")
        self.sub = _label("", "muted", True)
        bar = QHBoxLayout()
        self.b_edit = _button("Editar…", "ghost", self.edit, "pencil")
        self.b_ws = _button("Abrir en su espacio", "ghost", self.open_ws, "open")
        self.b_rel = _button("Relacionar…", "ghost", self.relate, "plus")
        self.b_proj = _button("Nuevo proyecto…", "ghost", self.new_project, "flow")
        self.tpl = QComboBox()
        for tid, t in self.hub.templates.items():
            self.tpl.addItem("Estructura: " + t.get("label", tid), tid)
        self.tpl.activated.connect(self.change_template)
        for b in (self.b_edit, self.b_ws, self.b_rel, self.b_proj):
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(self.tpl)
        v.addWidget(self.title)
        v.addWidget(self.sub)
        v.addLayout(bar)
        split = QSplitter(Qt.Horizontal)
        self.areas = QListWidget()
        self.areas.setObjectName("wsNav")
        self.areas.setFixedWidth(210)
        self.areas.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.areas.setTextElideMode(Qt.ElideRight)
        self.areas.currentItemChanged.connect(lambda it, _p: it and self.show_area(it.data(Qt.UserRole)))
        split.addWidget(self.areas)
        self.body = QStackedWidget()
        split.addWidget(self.body)
        split.setStretchFactor(1, 1)
        v.addWidget(split, 1)
        self.set_entity(None)

    def set_entity(self, ref: str | None) -> None:
        self.ref = ref
        e = self.cat.entity(ref) if ref else None
        for w in (self.b_edit, self.b_ws, self.b_rel, self.b_proj, self.tpl):
            w.setEnabled(e is not None)
        self.areas.clear()
        if not e:
            self.title.setText("Elige una entidad")
            self.sub.setText("Clientes, marcas, clubes, productos… con todo lo suyo, venga del espacio que venga.")
            self._set_body(_label("", "empty"))
            return
        self.title.setText(e["name"])
        src = "LIBRARY" if e["source"] == "library" else {"brand": "BRAND STUDIO", "sports": "SPORTS STUDIO",
                                                          "product": "PRODUCT STUDIO"}.get(e["source"], e["source"])
        self.sub.setText(f"{self.cat.schema.entity_label(e['type'])} · de {src}"
                         + (f" · {e['description']}" if e.get("description") else ""))
        self.b_edit.setVisible(e["source"] == "library")
        self.b_ws.setVisible(bool(e.get("editable_in")))
        cfg = self.hub.config(ref)
        self.tpl.setCurrentIndex(max(0, self.tpl.findData(cfg["template"])))
        for a in self.hub.areas(ref, cfg):
            it = QListWidgetItem(a["label"])
            it.setData(Qt.UserRole, a["id"])
            self.areas.addItem(it)
        self.areas.setCurrentRow(0)

    def _set_body(self, w: QWidget) -> None:
        while self.body.count():
            old = self.body.widget(0)
            self.body.removeWidget(old)
            old.deleteLater()
        self.body.addWidget(w)

    def show_area(self, area_id: str) -> None:
        if not self.ref:
            return
        try:
            c = self.hub.area_content(self.ref, area_id)
        except H.HubError as exc:
            self._set_body(_label(str(exc), "warn", True))
            return
        kind = c["area"]["kind"]
        if kind == "overview":
            self._set_body(self._overview(c["overview"]))
        elif kind == "collaboration":
            self._set_body(self._collab(c))
        elif kind == "activity":
            self._set_body(self._activity(c["activity"]))
        else:
            self._set_body(self._content(c))

    # ---------------------------------------------------------- páginas
    def _scroll(self, inner: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(inner)
        return sc

    def _card(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        f = QFrame()
        f.setObjectName("card")
        v = QVBoxLayout(f)
        v.setContentsMargins(14, 12, 14, 12)
        v.addWidget(_label(title.upper(), "cardTitle"))
        return f, v

    def _entity_list(self, ents: list[dict], groups: dict | None = None) -> QListWidget:
        lw = QListWidget()
        lw.setObjectName("list")
        if groups:
            for g, items in sorted(groups.items()):
                head = QListWidgetItem(g)
                head.setFlags(Qt.NoItemFlags)
                lw.addItem(head)
                for e in items:
                    it = QListWidgetItem("    " + e["name"])
                    it.setData(Qt.UserRole, e["ref"])
                    lw.addItem(it)
        else:
            for e in ents:
                it = QListWidgetItem(f"{e['name']}   ·   {self.cat.schema.entity_label(e['type'])}")
                it.setData(Qt.UserRole, e["ref"])
                lw.addItem(it)
        lw.itemDoubleClicked.connect(lambda it: it.data(Qt.UserRole) and self.win.show_entity(it.data(Qt.UserRole)))
        return lw

    def _overview(self, o: dict) -> QWidget:
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(14, 4, 4, 4)
        g.setSpacing(14)
        nums, v = self._card("En esta entidad")
        v.addWidget(_label(f"{o['asset_total']} archivos", "h1"))
        names = {a["id"]: a["label"] for a in self.hub.areas(self.ref)}
        for aid, n in o["areas"].items():
            if n:
                v.addWidget(_label(f"{names.get(aid, aid)}: {n}", "meta"))
        g.addWidget(nums, 0, 0)
        ws, v = self._card("Espacios que lo han hecho")
        for k, n in list(o["workspaces"].items())[:8]:
            v.addWidget(_label(f"{k}: {n}", "meta"))
        if not o["workspaces"]:
            v.addWidget(_label("Aún nada.", "faint"))
        g.addWidget(ws, 0, 1)
        rel, v = self._card("Relacionado")
        for key, lb in (("brands", "Marcas"), ("projects", "Proyectos"), ("products", "Productos"),
                        ("collections", "Colecciones")):
            if o[key]:
                v.addWidget(_label(f"{lb}: " + ", ".join(e["name"] for e in o[key][:6]), "meta", True))
        c = o["contact"]
        contact = " · ".join(x for x in (c.get("email"), c.get("phone"), c.get("web"), c.get("city")) if x)
        if contact:
            v.addWidget(_label(contact, "muted", True))
        if o["responsible"]:
            v.addWidget(_label("Responsables: " + ", ".join(m["name"] for m in o["responsible"]), "meta", True))
        g.addWidget(rel, 1, 0)
        col, v = self._card("Colaboración")
        cs = o["collaboration"]
        v.addWidget(_label(f"{cs['members']} colaboradores · portal {'activo' if cs['portal'] else 'apagado'}"
                           f" · {cs['pending']} por revisar", "meta", True))
        if cs["expired"]:
            v.addWidget(_label("El portal ha caducado: sigue abierto hasta que lo cierres.", "warn", True))
        g.addWidget(col, 1, 1)
        act, v = self._card("Actividad reciente")
        for x in o["activity"][:8]:
            v.addWidget(_label(f"{_when(x['at'])} · {self._act_text(x)}", "meta", True))
        g.addWidget(act, 2, 0, 1, 2)
        g.setRowStretch(3, 1)
        return self._scroll(w)

    def _act_text(self, x: dict) -> str:
        names = {"asset.new": "Nuevo archivo", "asset.updated": "Archivo actualizado", "asset.type": "Tipo cambiado",
                 "asset.status": "Estado cambiado", "entity.create": "Creado", "entity.relate": "Relación",
                 "entity.update": "Editado", "hub.member.add": "Colaborador añadido",
                 "hub.member.permissions": "Permisos cambiados", "hub.portal": "Portal", "hub.decision": "Revisión",
                 "hub.comment": "Comentario", "hub.project": "Nuevo proyecto", "hub.template": "Estructura"}
        detail = re.sub(r"\b(asset:a[0-9a-f]{12}|lib:[0-9a-f]+|[a-z]+:[^\s,]+)", self._ref_name, x["detail"] or "")
        for pid, p in self.cat.schema.predicates.items():
            detail = re.sub(rf"\b{pid}\b", p["label"], detail)
        return f"{names.get(x['kind'], x['kind'])}: {detail}" + (f" ({x['by']})" if x.get("by") else "")

    def _ref_name(self, m) -> str:
        ref = m.group(1)
        try:
            if C.is_asset_ref(ref):
                a = self.cat.asset(C.aid_of(ref))
                return a["name"] if a else ref
            e = self.cat.entity(ref)
            return e["name"] if e else ref
        except Exception:                      # noqa: BLE001 — un texto raro no rompe la lista
            return ref

    def _activity(self, acts: list[dict]) -> QWidget:
        lw = QListWidget()
        lw.setObjectName("list")
        for x in acts:
            lw.addItem(f"{_when(x['at'])}   {self._act_text(x)}")
        if not acts:
            lw.addItem("Sin actividad todavía.")
        return lw

    def _content(self, c: dict) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(14, 4, 4, 4)
        if c["entities"]:
            v.addWidget(_label(f"{len(c['entities'])} relacionadas", "meta"))
            lst = self._entity_list(c["entities"], c["groups"] or None)
            lst.setMaximumHeight(220 if c["area"]["kind"] == "assets" else 16777215)
            v.addWidget(lst, 0 if c["area"]["kind"] == "assets" else 1)
        if c["area"]["kind"] in ("assets", "archive"):
            v.addWidget(_label(f"{len(c['assets'])} archivos · el mismo archivo puede salir en varias áreas", "meta"))
            grid = AssetGrid(self.win)
            grid.picked.connect(self.win.panel.show_asset)
            self.win.grids.append(grid)
            grid.fill(c["assets"])
            v.addWidget(grid, 1)
        if not c["entities"] and not c["assets"]:
            v.addWidget(_label("Aún no hay nada en esta área. Relaciona archivos o entidades con «Relacionar…».",
                               "empty", True))
            v.addStretch(1)
        return w

    def _collab(self, c: dict) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(14, 4, 4, 4)
        mem, mv = self._card("Colaboradores")
        self.members = QListWidget()
        self.members.setObjectName("list")
        for m in c["members"]:
            role = self.hub.roles.get(m["role"], {}).get("label", m["role"])
            scope = ", ".join(m["areas"]) if m["areas"] else ("su equipo o ficha" if m["entities"] else "nada todavía")
            it = QListWidgetItem(f"{m['name']} · {role} · ve: {scope}")
            it.setData(Qt.UserRole, m["id"])
            self.members.addItem(it)
        mv.addWidget(self.members)
        row = QHBoxLayout()
        row.addWidget(_button("Añadir…", "ghost", self.add_member, "plus"))
        row.addWidget(_button("Quitar", "ghost", self.remove_member, "minus"))
        row.addStretch(1)
        mv.addLayout(row)
        v.addWidget(mem)
        por, pv = self._card("Portal de la entidad")
        portal = c["portal"]
        self.p_on = QCheckBox("Portal activo")
        self.p_on.setChecked(bool(portal.get("enabled")))
        pv.addWidget(self.p_on)
        self.p_areas = QListWidget()
        self.p_areas.setObjectName("list")
        self.p_areas.setMaximumHeight(160)
        for a in self.hub.areas(self.ref):
            if a["kind"] in ("assets", "archive"):
                it = QListWidgetItem(a["label"])
                it.setData(Qt.UserRole, a["id"])
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if a["id"] in (portal.get("areas") or []) else Qt.Unchecked)
                self.p_areas.addItem(it)
        pv.addWidget(_label("Áreas que se comparten", "meta"))
        pv.addWidget(self.p_areas)
        row = QHBoxLayout()
        row.addWidget(_button("Guardar", "ghost", self.save_portal, "save"))
        row.addWidget(_button("Ver qué vería cada uno", "ghost", self.show_plan, "eye"))
        row.addStretch(1)
        pv.addLayout(row)
        pv.addWidget(_label(f"{len(c['pending_reviews'])} archivos esperan revisión. Publicar el portal llegará con "
                            "COLLABORATION; de momento se prepara aquí.", "faint", True))
        v.addWidget(por)
        v.addStretch(1)
        return self._scroll(w)

    # ---------------------------------------------------------- acciones
    def edit(self) -> None:
        e = self.cat.entity(self.ref)
        d = NewEntityDialog(self.cat, self, e["type"])
        d.setWindowTitle("Editar entidad")
        d.kind.setEnabled(False)
        d.name.setText(e["name"])
        d.desc.setPlainText(e.get("description", ""))
        d.email.setText(e["data"].get("email", ""))
        d.phone.setText(e["data"].get("phone", ""))
        if d.exec():
            vals = d.values()
            try:
                self.cat.update_entity(self.ref, name=vals["name"], description=vals["description"],
                                       data={"email": vals["data"].get("email"), "phone": vals["data"].get("phone")})
            except C.CatalogError as exc:
                self.win.info(str(exc))
            self.set_entity(self.ref)
            self.win.refresh_entities()

    def open_ws(self) -> None:
        e = self.cat.entity(self.ref)
        host = self.win.host
        if e and e.get("editable_in") and host is not None and hasattr(host, "switch"):
            host.switch(e["editable_in"])
            host.raise_()

    def relate(self) -> None:
        d = RelateDialog(self.cat, self.ref, self)
        if d.exec() and d.target_ref:
            try:
                self.cat.relate(self.ref, d.pred.currentData(), d.target_ref)
            except C.CatalogError as exc:
                self.win.info(str(exc))
            self.set_entity(self.ref)

    def new_project(self) -> None:
        d = QDialog(self)
        d.setWindowTitle("Nuevo proyecto")
        f = QFormLayout(d)
        name = QLineEdit()
        tpl = QComboBox()
        for tid, t in self.hub.project_templates.items():
            tpl.addItem(t.get("label", tid), tid)
        f.addRow("Nombre", name)
        f.addRow("Tipo", tpl)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if d.exec() and name.text().strip():
            try:
                p = self.hub.new_project(self.ref, name.text().strip(), tpl.currentData())
                self.win.show_entity(p["ref"])
            except (H.HubError, C.CatalogError) as exc:
                self.win.info(str(exc))

    def change_template(self, _i=None) -> None:
        if self.ref:
            self.hub.set_template(self.ref, self.tpl.currentData())
            self.set_entity(self.ref)

    def add_member(self) -> None:
        d = MemberDialog(self.hub, self.ref, self)
        if d.exec():
            vals = d.values()
            try:
                self.hub.add_member(self.ref, vals["name"], vals["role"], areas=vals["areas"], email=vals["email"])
            except H.HubError as exc:
                self.win.info(str(exc))
            self.show_area("collaboration")

    def remove_member(self) -> None:
        it = self.members.currentItem()
        if it and self.win.ask(f"¿Quitar a {it.text().split(' · ')[0]}? Sus comentarios se conservan."):
            self.hub.remove_member(self.ref, it.data(Qt.UserRole))
            self.show_area("collaboration")

    def save_portal(self) -> None:
        areas = [self.p_areas.item(i).data(Qt.UserRole) for i in range(self.p_areas.count())
                 if self.p_areas.item(i).checkState() == Qt.Checked]
        self.hub.set_portal(self.ref, enabled=self.p_on.isChecked(), areas=areas)
        self.win.info("Portal guardado.")

    def show_plan(self) -> None:
        plan = self.hub.portal_plan(self.ref)
        lines = [f"«{plan['title']}»: {len(plan['items'])} archivos."]
        for g in plan["grants"]:
            lines.append(f"• {g['display']}: {len(g['items'])} archivos · {', '.join(g['permissions'])}")
        if not plan["grants"]:
            lines.append("Nadie ve nada todavía: añade colaboradores y elige qué ve cada uno.")
        lines += plan["notes"]
        self.win.info("\n".join(lines))


# ====================================================================== ventana
class LibraryWindow(QDialog):
    def __init__(self, cfg_dir: str, host=None, catalog: C.Catalog | None = None, parent=None):
        super().__init__(parent, Qt.Window)
        self.setWindowTitle("Library · PhootFlow")
        self.setModal(False)
        self.resize(1280, 800)
        self.cfg = cfg_dir
        self.host = host
        self.cat = catalog or C.Catalog.for_cfg(cfg_dir)
        self.hub = H.Hub(self.cat, cfg_dir)
        self._closed = False
        self.thumbs: dict[str, QPixmap] = {}
        self.grids: list[AssetGrid] = []
        self.related: list[str] = []
        self.loader = ThumbLoader(self)
        self.loader.ready.connect(self._thumb_ready)
        self.loader.start()
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_nav())
        split = QSplitter(Qt.Horizontal)
        self.pages = QStackedWidget()
        self.panel = AssetPanel(self)
        self.pages.addWidget(self._build_explore())
        self.pages.addWidget(self._build_entities())
        self.pages.addWidget(self._build_pending())
        self.pages.addWidget(self._build_add())
        split.addWidget(self.pages)
        split.addWidget(self.panel)
        split.setStretchFactor(0, 1)
        split.setCollapsible(1, False)
        split.setSizes([900, 340])
        root.addWidget(split, 1)
        self.go("explore")
        QTimer.singleShot(0, self.reload_workspaces)

    # ---------------------------------------------------------- utilidades
    def info(self, text: str) -> None:
        QMessageBox.information(self, "Library", text)

    def ask(self, text: str) -> bool:
        return QMessageBox.question(self, "Library", text) == QMessageBox.Yes

    def type_icon(self, tid: str) -> QIcon:
        return IC.icon(TYPE_ICON.get(self.cat.schema.root(tid), "folder"), 40)

    def _thumb_ready(self, aid: str, img: QImage) -> None:
        pm = QPixmap.fromImage(img)
        self.thumbs[aid] = pm
        self.grids = [g for g in self.grids if _alive(g)]
        for g in self.grids:
            g.set_thumb(aid, pm)
        if self.panel.aid == aid:
            self.panel.preview.setPixmap(pm)

    def closeEvent(self, ev) -> None:
        super().closeEvent(ev)

    def shutdown(self) -> None:
        """Al cerrar PhootFlow (o en las pruebas): para el hilo y los temporizadores y cierra el catálogo."""
        self._closed = True
        self._debounce.stop()
        self.loader.stop()
        self.cat.close()

    def open_asset(self, aid: str) -> None:
        """En su módulo si lo hay (foto → Studio, diseño → Graphics, vector → Vector); si no, con Windows."""
        a = self.cat.asset(aid)
        if not a or not os.path.exists(a["path"]):
            self.info("No se encuentra el archivo.")
            return
        root = self.cat.schema.root(a["type"])
        env = OPEN_ENV.get(root)
        if a["type"] == "document.layout":
            env = "flow"
        if root == "vector" and not a["path"].lower().endswith((".pfvector", ".svg")):
            env = None
        if env and self.host is not None and hasattr(self.host, "open_from_flow"):
            self.host.open_from_flow(env, a["path"])
            self.host.raise_()
        elif sys.platform == "win32":
            os.startfile(a["path"])          # noqa: S606 — el archivo del propio usuario, con su programa

    # ---------------------------------------------------------- navegación
    def _build_nav(self) -> QWidget:
        nav = QFrame()
        nav.setObjectName("sidebar")
        nav.setFixedWidth(200)
        v = QVBoxLayout(nav)
        v.setContentsMargins(12, 16, 12, 12)
        v.setSpacing(4)
        v.addWidget(_label("Library", "h1"))
        v.addWidget(_label("Todo lo tuyo y de quién es, sin copias.", "muted", True))
        v.addSpacing(10)
        self.nav = QListWidget()
        self.nav.setObjectName("wsNav")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for key, name, ic in PAGES:
            it = QListWidgetItem(IC.icon(ic, 16), name)
            it.setData(Qt.UserRole, key)
            self.nav.addItem(it)
        self.nav.currentItemChanged.connect(lambda it, _p: it and self.go(it.data(Qt.UserRole)))
        v.addWidget(self.nav, 1)
        self.stats = _label("", "faint", True)
        v.addWidget(self.stats)
        return nav

    def go(self, page: str) -> None:
        keys = [k for k, _, _ in PAGES]
        i = keys.index(page)
        if self.nav.currentRow() != i:
            self.nav.setCurrentRow(i)
            return
        self.pages.setCurrentIndex(i)
        {"explore": self.refresh_results, "entities": self.refresh_entities, "pending": self.refresh_pending,
         "add": self.refresh_stats}[page]()

    def show_entity(self, ref: str) -> None:
        self.go("entities")
        self.refresh_entities(select=ref)
        self.entity_view.set_entity(ref)

    # ---------------------------------------------------------- explorar
    def _build_explore(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(20, 18, 20, 12)
        v.setSpacing(8)
        v.addWidget(_label("Explorar", "h1"))
        v.addWidget(_label("Busca por texto, tipo y relaciones: «fotos de este club y de esta temporada».", "muted"))
        row = QHBoxLayout()
        self.q = QLineEdit()
        self.q.setPlaceholderText("Buscar…")
        self.q.setClearButtonEnabled(True)
        self.kind = QComboBox()
        self.kind.addItem("Todos los tipos", "")
        sch = self.cat.schema
        for t in sorted(sch.assets, key=lambda t: (sch.root(t), sch.depth(t), t)):
            self.kind.addItem(("    " * sch.depth(t)) + sch.asset_label(t), t)
        self.sort = QComboBox()
        for k, lb in (("created", "Más recientes"), ("added", "Añadidos últimos"), ("name", "Por nombre")):
            self.sort.addItem(lb, k)
        row.addWidget(self.q, 1)
        row.addWidget(self.kind)
        row.addWidget(self.sort)
        v.addLayout(row)
        rel = QHBoxLayout()
        self.rel_box = QHBoxLayout()
        rel.addWidget(_label("De:", "meta"))
        rel.addLayout(self.rel_box)
        rel.addWidget(_button("＋ Entidad", "ghost", self.add_related))
        rel.addStretch(1)
        self.sugg = QCheckBox("Contar sugeridas")
        self.publ = QCheckBox("Solo publicables")
        rel.addWidget(self.sugg)
        rel.addWidget(self.publ)
        v.addLayout(rel)
        self.count = _label("", "meta")
        v.addWidget(self.count)
        self.results = AssetGrid(self)
        self.results.picked.connect(self.panel.show_asset)
        self.grids.append(self.results)
        v.addWidget(self.results, 1)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(220)
        self._debounce.timeout.connect(self.refresh_results)
        self.q.textChanged.connect(lambda _: self._debounce.start())
        for c in (self.kind, self.sort):
            c.currentIndexChanged.connect(lambda _: self.refresh_results())
        for c in (self.sugg, self.publ):
            c.toggled.connect(lambda _: self.refresh_results())
        return w

    def add_related(self) -> None:
        d = EntityPicker(self.cat, parent=self)
        if d.exec() and d.ref() and d.ref() not in self.related:
            self.related.append(d.ref())
            self._fill_related()
            self.refresh_results()

    def _fill_related(self) -> None:
        while self.rel_box.count():
            it = self.rel_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for ref in self.related:
            e = self.cat.entity(ref)
            b = QPushButton(f"{e['name'] if e else ref}  ×")
            b.setObjectName("chipAccent")
            b.clicked.connect(lambda _=False, r=ref: (self.related.remove(r), self._fill_related(),
                                                      self.refresh_results()))
            self.rel_box.addWidget(b)

    def refresh_results(self) -> None:
        if self._closed:
            return
        t = self.kind.currentData()
        rows = self.cat.find(text=self.q.text(), types=[t] if t else (), related=self.related,
                             include_suggested=self.sugg.isChecked(), publishable=self.publ.isChecked(),
                             sort=self.sort.currentData(), limit=2000)
        self.results.fill(rows)
        self.count.setText(f"{len(rows)} archivos" + (" (los primeros 2000)" if len(rows) == 2000 else ""))
        self.refresh_stats()

    # ---------------------------------------------------------- entidades
    def _build_entities(self) -> QWidget:
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        v = QVBoxLayout(left)
        v.setContentsMargins(14, 18, 8, 12)
        self.eq = QLineEdit()
        self.eq.setPlaceholderText("Buscar entidad…")
        self.ekind = QComboBox()
        self.ekind.addItem("Todas", "")
        for t in sorted(self.cat.schema.entities, key=self.cat.schema.entity_label):
            self.ekind.addItem(self.cat.schema.entity_label(t), t)
        self.elist = QListWidget()
        self.elist.setObjectName("list")
        self.elist.currentItemChanged.connect(
            lambda it, _p: it and it.data(Qt.UserRole) and self.entity_view.set_entity(it.data(Qt.UserRole)))
        v.addWidget(self.eq)
        v.addWidget(self.ekind)
        v.addWidget(self.elist, 1)
        v.addWidget(_button("Nueva entidad…", "primary", self.new_entity))
        self.eq.textChanged.connect(lambda _: self.refresh_entities())
        self.ekind.currentIndexChanged.connect(lambda _: self.refresh_entities())
        left.setMinimumWidth(230)
        split.addWidget(left)
        self.entity_view = EntityView(self)
        split.addWidget(self.entity_view)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 700])
        return split

    def refresh_entities(self, select: str | None = None) -> None:
        cur = select or (self.elist.currentItem().data(Qt.UserRole) if self.elist.currentItem() else None)
        self.elist.blockSignals(True)
        self.elist.clear()
        t = self.ekind.currentData() or None
        for e in self.cat.entities(type=t, text=self.eq.text()):
            it = QListWidgetItem(f"{e['name']}\n{self.cat.schema.entity_label(e['type'])}")
            it.setData(Qt.UserRole, e["ref"])
            self.elist.addItem(it)
            if e["ref"] == cur:
                self.elist.setCurrentItem(it)
        self.elist.blockSignals(False)

    def new_entity(self) -> None:
        d = NewEntityDialog(self.cat, self)
        if d.exec():
            vals = d.values()
            try:
                e = self.cat.create_entity(vals["type"], vals["name"], vals["description"], data=vals["data"])
            except C.CatalogError as exc:
                self.info(str(exc))
                return
            self.show_entity(e["ref"])

    # ---------------------------------------------------------- por decidir
    def _build_pending(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(20, 18, 20, 12)
        v.addWidget(_label("Por decidir", "h1"))
        v.addWidget(_label("Lo que PhootFlow sospecha (por el nombre, la IA…). Nada cuenta hasta que lo confirmas, y "
                           "lo que rechazas no vuelve.", "muted", True))
        self.plist = QListWidget()
        self.plist.setObjectName("list")
        self.plist.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.plist.currentItemChanged.connect(lambda it, _p: it and self.panel.show_asset(it.data(Qt.UserRole + 1)))
        v.addWidget(self.plist, 1)
        row = QHBoxLayout()
        row.addWidget(_button("Confirmar las elegidas", "ghost", lambda: self._decide(True), "check"))
        row.addWidget(_button("No es", "ghost", lambda: self._decide(False), "x"))
        row.addStretch(1)
        row.addWidget(_button("Proponer por el nombre", "ghost", self.propose_names, "wand"))
        v.addLayout(row)
        return w

    def refresh_pending(self) -> None:
        self.plist.clear()
        for r in self.cat.pending():
            a = self.cat.asset(r["subject"]) if C.is_asset_ref(r["subject"]) else None
            e = self.cat.entity(r["object"])
            subj = a["name"] if a else (self.cat.entity(r["subject"]) or {}).get("name", r["subject"])
            pred = self.cat.schema.predicates.get(r["predicate"], {}).get("label", r["predicate"])
            it = QListWidgetItem(f"{subj}  {pred}  {e['name'] if e else r['object']}   ·   "
                                 f"{C.SOURCES.get(r['source'], r['source'])} {int(r['score'] * 100)} %"
                                 + (f"\n{r['note']}" if r.get("note") else ""))
            it.setData(Qt.UserRole, r["id"])
            it.setData(Qt.UserRole + 1, a["id"] if a else None)
            self.plist.addItem(it)
        if not self.plist.count():
            self.plist.addItem("Nada por decidir.")
        self.refresh_stats()

    def _decide(self, yes: bool) -> None:
        for it in self.plist.selectedItems():
            rid = it.data(Qt.UserRole)
            if rid:
                (self.cat.confirm if yes else self.cat.reject)(rid)
        self.refresh_pending()

    def propose_names(self) -> None:
        n = 0
        for a in self.cat.find():
            n += len(self.cat.suggest_from_names(a["id"]))
        self.refresh_pending()
        self.info(f"{n} propuestas nuevas. Ninguna cuenta hasta que la confirmes.")

    # ---------------------------------------------------------- añadir
    def _build_add(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(20, 18, 20, 12)
        v.setSpacing(10)
        v.addWidget(_label("Añadir", "h1"))
        v.addWidget(_label("Library guarda dónde están tus archivos y de quién son: no copia, no mueve ni borra nada.",
                           "muted", True))
        for title, text, btn, fn, name in (
                ("Una carpeta", "Todo lo de dentro (sin .phootflow ni ocultas).", "Añadir una carpeta…",
                 self.add_folder, "primary"),
                ("Archivos sueltos", "Logos, documentos, modelos 3D…", "Añadir archivos…", self.add_files, "ghost"),
                ("Biblioteca de Flow", "Sus recursos, con el mismo id (las colecciones siguen en Flow).",
                 "Leer la biblioteca de Flow", self.sync_flow, "ghost"),
                ("Espacios", "Marcas de BRAND STUDIO, clubes de SPORTS y productos de PRODUCT, sin copiarlos.",
                 "Volver a leerlos", self.reload_workspaces, "ghost"),
                ("Duplicados", "Archivos con el mismo contenido. Solo te lo dice: tú decides.", "Buscar duplicados",
                 self.find_dupes, "ghost")):
            f = QFrame()
            f.setObjectName("card")
            h = QHBoxLayout(f)
            h.setContentsMargins(14, 12, 14, 12)
            col = QVBoxLayout()
            col.addWidget(_label(title.upper(), "cardTitle"))
            col.addWidget(_label(text, "muted", True))
            h.addLayout(col, 1)
            h.addWidget(_button(btn, name, fn))
            v.addWidget(f)
        v.addStretch(1)
        return w

    def add_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Añadir una carpeta a Library")
        if d:
            n = self.cat.index_folder(d)
            self.info(f"{n} archivos en Library (por referencia).")
            self.refresh_stats()

    def add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Añadir archivos a Library")
        for p in paths:
            self.cat.add_asset(p)
        if paths:
            self.info(f"{len(paths)} archivos en Library.")
            self.refresh_stats()

    def sync_flow(self) -> None:
        n = self.cat.sync_flow_library(os.path.join(self.cfg, "flow", "biblioteca.json"))
        self.info(f"{n} recursos leídos de la biblioteca de Flow.")
        self.refresh_stats()

    def reload_workspaces(self) -> None:
        errors = self.cat.refresh()
        if errors:
            self.stats.setText("No se pudo leer: " + "; ".join(errors))
        self.refresh_stats()
        if self.pages.currentIndex() == 1:
            self.refresh_entities()

    def find_dupes(self) -> None:
        groups = self.cat.duplicates()
        if not groups:
            self.info("No hay archivos repetidos.")
            return
        lines = []
        for g in groups[:20]:
            lines.append(" = ".join(a["name"] for a in self.cat.assets(g)))
        self.info(f"{len(groups)} grupos de archivos iguales:\n" + "\n".join(lines))

    def refresh_stats(self) -> None:
        if self._closed:
            return
        n = self.cat.count_assets()
        ents = len(self.cat.entities())
        self.stats.setText(f"{n} archivos · {ents} entidades")


def _alive(w) -> bool:
    try:
        w.objectName()
        return True
    except RuntimeError:
        return False
