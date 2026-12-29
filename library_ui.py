"""Pantalla de PHOOTFLOW LIBRARY (propuesta C aprobada: «Pantalla en el Shell») y la ficha de ENTITY HUB.

`LibraryScreen(cfg_dir, shell)` es la vista que el Shell pone en su zona de trabajo (con la pestaña
«Library · <entidad>» de `titleChanged`). Mientras el Shell no la enganche, `open_library(shell)` la abre en una
ventana aparte, una sola y no modal, como Academy.

- Entidades (izquierda, 248 px): árbol por grupos (clubes, marcas, clientes y eventos) con las áreas de la elegida y
  su número. En el centro, su cabecera con su color y logo, chips de proyectos y áreas, y el tablero del proyecto
  (tarjetas por paso con sus archivos, último comentario y el módulo donde se hace).

- Explorar: buscar por texto, tipo (con subtipos) y **relaciones** (todas las entidades elegidas a la vez), con
  sugeridas o solo publicables.
- Por decidir: lo sugerido (por el nombre, la IA…), que solo cuenta al confirmarlo.
- «Añadir» en Explorar: carpetas o archivos (por referencia), la biblioteca de Flow, los espacios, duplicados.
- Derecha (286 px): el archivo elegido, sus entidades, quién lo ve, su revisión (aprobar / pedir cambios como «Tú»,
  `entity_hub.hub.OWNER`) y, plegado, tipo, estado, visibilidad, etiquetas, sugerencias e historial.

Estilo: solo tokens y objectNames de `theme.py` (docs/estilo_comun.md). Nada aquí toca un archivo del usuario.
"""
from __future__ import annotations

import os
import queue
import re
import sys
import time
from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QMimeData, QRectF, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QFont, QIcon, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath,
                           QPixmap)
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QProgressBar, QPushButton,
                               QScrollArea, QSplitter, QStackedWidget, QTextEdit, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

import brand_icons as BI
import icons as IC
import shell_inside_old as OLD
import theme as T
import ui as UI
from diary_preview import NEEDS
from entity_hub import hub as H
from library import catalog as C
from library import link as LK
import library_models3d_ui as MU
from library import sessions as LS
from library import schema as S
from textos import claro

PAGES = (("entities", "Entidades", "group"), ("explore", "Explorar", "search"), ("pending", "Por decidir", "review"),
         ("models", "3D", "layers"))
THUMB = 132
THUMB_CACHE = 1500                   # miniaturas en memoria (≈100 MB); las demás se vuelven a leer al verse
THUMB_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
TYPE_ICON = {"photo": "image", "image": "image", "video": "events", "animation": "events", "vector": "vector",
             "design": "graphics", "document": "text", "garment": "fashion", "footwear": "fashion",
             "accessory": "fashion", "product": "studio_photo", "model3d": "layers", "material": "palette",
             "pattern": "fashion", "production": "export", "font": "text", "resource": "lut", "template": "layers",
             "project_file": "folder", "file": "folder",
             "model3d.part": "part3d", "model3d.weld": "weld3d", "model3d.assembly": "assembly3d"}
MODULE_NAME = {"events": "Events", "studio": "Studio", "edits": "Edits", "graphics": "Graphics", "vector": "Vector",
               "flow": "Flow", "fashion": "Fashion"}
_WINDOW = None


def _cfg_dir(shell) -> str:
    for mod in (sys.modules.get("__main__"), sys.modules.get("app")):
        if mod is not None and isinstance(getattr(mod, "CFG_DIR", None), str):
            return mod.CFG_DIR
    from storage import home
    return home.data()


def open_library(shell) -> "LibraryWindow":
    """Punto de entrada del carril. Una sola ventana; si ya está, la trae delante."""
    global _WINDOW
    if _WINDOW is None:
        _WINDOW = LibraryWindow(_cfg_dir(shell), host=shell, parent=shell)
        QCoreApplication.instance().aboutToQuit.connect(_WINDOW.shutdown)   # el Shell solo cierra su pantalla, no esta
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


def _rule() -> QFrame:
    f = QFrame()
    f.setObjectName("block")          # solo su borde inferior (LINE): una línea fina
    f.setFixedHeight(1)
    return f


def _bold(lb: QLabel, grow: float = 0.5) -> None:
    f = lb.font()
    f.setBold(True)
    f.setPointSizeF(f.pointSizeF() + grow)
    lb.setFont(f)


def _icon_btn(name: str, tip: str, fn) -> QToolButton:
    b = UI.icon_button(name, tip)
    b.clicked.connect(fn)
    return b


def _avatar(name: str) -> QLabel:
    words = [w for w in str(name).split() if w[:1].isalnum()]
    lb = QLabel("".join(w[0] for w in words[:2]).upper() or "?")
    lb.setObjectName("pill")
    lb.setAlignment(Qt.AlignCenter)
    lb.setFixedWidth(28)
    return lb


def _clear(layout) -> None:
    while layout.count():
        it = layout.takeAt(0)
        w = it.widget()
        if w is not None:
            w.deleteLater()
        elif it.layout() is not None:
            _clear(it.layout())


def _when(t: float) -> str:
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(t)) if t else ""


# ====================================================================== puesta al día
class RefreshThread(QThread):
    """Vuelve a leer los 7 módulos y los workspaces (`Catalog.refresh`) sin parar la ventana. Mientras lee, el
    catálogo sigue respondiendo con lo de antes."""
    done = Signal(list)

    def __init__(self, cat: C.Catalog):
        super().__init__()
        self.cat = cat

    def run(self) -> None:
        try:
            errors = self.cat.refresh()
        except Exception as exc:                     # noqa: BLE001  (un catálogo cerrado o roto: se dice)
            errors = [str(exc)]
        self.done.emit(errors)


class ContentThread(QThread):
    """EXIF y etiquetas de la IA local de lo que falta (`library.content.run`), sin parar la ventana. Sin el modelo
    de CLIP descargado, solo el EXIF; nunca descarga nada."""
    done = Signal(int)

    def __init__(self, cat: C.Catalog, cfg_dir: str):
        super().__init__()
        self.cat, self.cfg = cat, cfg_dir
        self._stop = False
        self.paused = None                           # función → True mientras se busca: cede el paso entre archivos

    def stop(self) -> None:
        self._stop = True

    def _cancelled(self) -> bool:
        while not self._stop and self.paused is not None and self.paused():
            time.sleep(0.05)
        return self._stop

    def run(self) -> None:
        from library import content as CT
        n = 0
        try:
            n = CT.run(self.cat, CT.Tagger.for_cfg(self.cfg), cancelled=self._cancelled)
        except Exception:                            # noqa: BLE001  (catálogo cerrado: no pasa nada)
            pass
        self.done.emit(n)


class SearchThread(QThread):
    """La búsqueda de Explorar sin parar la ventana: con su propia conexión de lectura (`Catalog.reader`), primero
    una página (`PAGE`) y luego el resto. `cancel()` la corta (otra búsqueda nueva la sustituye)."""
    page = Signal(int, list, bool)                   # generación, filas, ¿es la última parte?

    PAGE = 200

    def __init__(self, cat: C.Catalog, gen: int, kw: dict):
        super().__init__()
        self.cat, self.gen, self.kw = cat, gen, kw
        self._cancel = False
        self.db = None

    def cancel(self) -> None:
        self._cancel = True
        db = self.db
        if db is not None:
            try:
                db.interrupt()
            except Exception:                        # noqa: BLE001
                pass

    def run(self) -> None:
        try:
            self.db = self.cat.reader()
            first = self.cat.find(**dict(self.kw, limit=self.PAGE), db=self.db)
            if self._cancel:
                return
            self.page.emit(self.gen, first, len(first) < self.PAGE)
            if len(first) < self.PAGE:
                return
            rows = self.cat.find(**self.kw, db=self.db)
            if not self._cancel:
                self.page.emit(self.gen, rows[len(first):], True)
        except Exception:                            # noqa: BLE001 — cortada o catálogo cerrado
            if not self._cancel:
                self.page.emit(self.gen, [], True)
        finally:
            if self.db is not None:
                self.db.close()


# ====================================================================== miniaturas
SHUTDOWN_S = 120          # tope común al cerrar; en la práctica, lo que tarde en acabar de ponerse al día


class ThumbLoader(QThread):
    """Miniaturas de las imágenes en un hilo (solo lee el archivo, nunca el catálogo)."""
    ready = Signal(str, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.q: queue.Queue = queue.PriorityQueue()  # primero las imágenes, que son rápidas; en cada grupo, lo último pedido (lo que se ve ahora)
        self.n = 0
        self.docs = False                            # pintar también lo de VECTOR, GRAPHICS y FLOW: en las fichas grandes del marco nuevo
        self.when: dict[str, float] = {}             # {id: fecha del documento cuando se pintó}
        self.done: set[str] = set()
        self.px = THUMB                              # lado de la miniatura; el marco nuevo las pide más grandes
        self._stop = False

    def want(self, aid: str, path: str) -> None:
        doc = doc_module(path) if self.docs else ""
        if doc:
            try:
                t = os.path.getmtime(path)
            except OSError:
                return
            if self.when.get(aid) != t:                  # nuevo o cambiado desde que se pintó
                self.when[aid] = t
                self.done.discard(aid)
        elif os.path.splitext(path)[1].lower() not in THUMB_EXT:
            return
        if aid not in self.done:
            self.done.add(aid)
            if doc and NEEDS[doc] not in sys.modules:    # un módulo se carga por primera vez en el hilo principal (≈0,1 s)
                __import__(NEEDS[doc])
            self.n += 1
            self.q.put((1 if doc else 0, -self.n, aid, path))

    def forget(self, aid: str) -> None:
        """La miniatura salió de la memoria: se podrá volver a pedir."""
        self.done.discard(aid)

    def stop(self, wait_ms: int = 2000) -> bool:
        """Pide parar y espera hasta `wait_ms` (0 = solo pedirlo). Devuelve si ya ha parado."""
        self._stop = True
        self.q.put((-1, 0, "", ""))
        return self.wait(wait_ms) if wait_ms else self.isFinished()

    def run(self) -> None:
        while not self._stop:
            job = self.q.get()
            if job[0] < 0:
                break
            aid, path = job[2:]
            if job[0]:
                img = self._document(path)
                if img is not None and not img.isNull() and not self._stop:
                    self.ready.emit(aid, img)
                continue
            r = QImageReader(path)
            r.setAutoTransform(True)
            sz = r.size()
            if sz.isValid() and sz.width() > 0:
                k = self.px / max(sz.width(), sz.height())
                r.setScaledSize(QSize(max(1, int(sz.width() * k)), max(1, int(sz.height() * k))))
            img = r.read()
            del r                                   # suelta el archivo (en Windows, abierto impide borrarlo)
            if not img.isNull():
                self.ready.emit(aid, img)


    def _document(self, path: str) -> QImage | None:
        """Un dibujo de VECTOR, un diseño de GRAPHICS o un documento de FLOW, pintado como en «Diario»; None = se queda su icono."""
        import diary_preview as DP
        try:
            im = DP.render(SimpleNamespace(missing=False, kind="doc", target=doc_module(path), path=path, when=0.0, doc_id=""), max(self.px, 2 * THUMB))
            if isinstance(im, QImage) and not im.isNull():
                im = im.scaled(self.px, self.px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        except Exception:  # noqa: BLE001 — un documento dañado o de otra versión: su icono
            return None
        return im if isinstance(im, QImage) and not _blank(im) else None


def _blank(im: QImage) -> bool:
    """Una página en blanco: su icono dice más."""
    q = im.scaled(24, 24).convertToFormat(QImage.Format_RGB32)
    return all(q.pixel(x, y) & 0xFFFFFF == 0xFFFFFF for y in range(24) for x in range(24))


def doc_module(path: str) -> str:
    """El módulo de un documento que se sabe pintar («» si no lo es)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        return "graphics" if os.path.basename(os.path.dirname(path)).lower() == "diseños" else ""
    return {".pfvector": "vector", ".pfflow": "flow"}.get(ext, "")


class AssetGrid(QListWidget):
    """Rejilla de activos (miniatura o icono del tipo). Emite el id del elegido."""
    picked = Signal(str)

    def __init__(self, win: "LibraryScreen"):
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
        self.setDragEnabled(True)            # a Graphics, Flow, Vector, Edits o Fashion (`library.link`)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setUniformItemSizes(True)       # miles de fotos (una sesión de 10 000) sin medir cada una
        self.setLayoutMode(QListWidget.Batched)
        self.setBatchSize(400)
        self._paths: dict[str, str] = {}
        self._kick = QTimer(self)            # las miniaturas se piden solo para lo que se ve
        self._kick.setSingleShot(True)
        self._kick.setInterval(60)
        self._kick.timeout.connect(self.want_visible)
        self.verticalScrollBar().valueChanged.connect(lambda _v: self._kick.start())
        if getattr(win, "mc", None) is not None:     # el marco nuevo (`library_frame`): fichas grandes
            win.mc.dress(self)

    def mimeTypes(self) -> list[str]:
        return ["text/uri-list", LK.MIME]

    def mimeData(self, items) -> QMimeData:
        paths, data = LK.drag_payload(self.win.cat, [it.data(Qt.UserRole) for it in items])
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(p) for p in paths])
        md.setData(LK.MIME, data)
        return md

    def fill(self, rows: list[dict]) -> None:
        self.setUpdatesEnabled(False)
        self.clear()
        self._items = {}
        self._paths = {}
        self.append(rows)

    def append(self, rows: list[dict]) -> None:
        """Añade fichas al final (la segunda parte de una búsqueda): no cambia lo elegido ni el sitio."""
        self.setUpdatesEnabled(False)
        icons: dict[str, QIcon] = {}
        for r in rows:
            ic = icons.get(r["type"])
            if ic is None:
                ic = icons[r["type"]] = self.win.type_icon(r["type"])
            it = QListWidgetItem(ic, r["name"])
            it.setData(Qt.UserRole, r["id"])
            it.setToolTip(f"{r['name']}\n{self.win.cat.schema.asset_label(r['type'])}\n{r['path']}")
            pm = self.win.thumbs.get(r["id"])
            if pm is not None:
                it.setIcon(QIcon(pm))
            self.addItem(it)
            self._items[r["id"]] = it
            self._paths[r["id"]] = MU.thumb_source(self.win.cfg, r)
        self.setUpdatesEnabled(True)
        self._kick.start()

    def visible_ids(self) -> list[str]:
        """Ids de lo que se ve (y una fila más): búsqueda binaria de la primera fila a la vista."""
        n = self.count()
        if not n:
            return []
        h = self.viewport().height() + self.gridSize().height()
        lo, hi = 0, n - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if self.visualItemRect(self.item(mid)).bottom() < 0:
                lo = mid + 1
            else:
                hi = mid
        out = []
        for i in range(lo, n):
            it = self.item(i)
            if self.visualItemRect(it).top() > h:
                break
            out.append(it.data(Qt.UserRole))
        return out

    def want_visible(self) -> None:
        for aid in self.visible_ids():
            p = self._paths.get(aid, "")
            if self.win.thumbs.get(aid) is None or self.win.loader.docs and doc_module(p):      # un documento se vuelve a pintar si ha cambiado
                self.win.loader.want(aid, p)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._kick.start()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._kick.start()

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
        f.addRow(_label("Los clubes, marcas y productos se crean en su espacio (SPORTS, BRAND, PRODUCT) y aparecen "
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


# ====================================================================== ficha del activo
class AssetPanel(QScrollArea):
    """Columna derecha (286 px en la pantalla): el archivo elegido, sus entidades, quién lo ve y su revisión. Debajo,
    «Detalles» con tipo, estado, visibilidad, etiquetas, sugerencias e historial."""

    WIDTH = 286

    def __init__(self, win: "LibraryScreen"):
        super().__init__()
        self.win = win
        self.cat = win.cat
        self.aid: str | None = None
        self.ref: str | None = None          # la entidad abierta en el centro (para quién lo ve y la revisión)
        self.step: dict | None = None        # el paso del proyecto al que pertenece, si lo hay
        self.setObjectName("sidebar")
        self.setWidgetResizable(True)
        self.setFixedWidth(self.WIDTH)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._busy = False
        body = QWidget()
        self.v = QVBoxLayout(body)
        self.v.setContentsMargins(16, 16, 16, 16)
        self.v.setSpacing(10)
        self.v.addWidget(_label("ARCHIVO ELEGIDO", "cardTitle"))
        self.preview = QLabel()
        self.preview.setObjectName("card")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(254, 150)
        self.title = _label("Elige un archivo", "", True)
        self.title.setObjectName("h1")
        self.where = _label("", "meta", True)
        self.path = _label("", "faint", True)
        self.path.setMinimumWidth(1)
        self.path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.b_open = _button("Abrir", "ghost", lambda: self.aid and self.win.open_asset(self.aid), "open")
        self.b_more = QPushButton("▾")              # «Abrir en ▾»: los demás destinos (`library.link.open_choices`)
        self.b_more.setObjectName("ghost")
        self.b_more.setToolTip("Abrir en otro sitio")
        self.b_more.setFixedWidth(28)
        self.more_menu = QMenu(self.b_more)
        self.more_menu.aboutToShow.connect(self._fill_more)
        self.b_more.setMenu(self.more_menu)
        self.b_show = _button("Mostrar", "ghost", self.reveal, "folder")
        open_row = QHBoxLayout()
        open_row.setSpacing(0)
        open_row.addWidget(self.b_open)
        open_row.addWidget(self.b_more)
        row.addLayout(open_row)
        row.addWidget(self.b_show)
        row.addStretch(1)
        for w in (self.preview, self.title, self.where):
            self.v.addWidget(w)
        self.v.addLayout(row)
        self.link = _label("", "warn", True)
        self.privacy = _label("", "warn", True)
        self.v.addWidget(self.link)
        self.v.addWidget(self.privacy)
        self.model3d = MU.ModelSection(self)          # «MODELO 3D» y su licencia (solo en los modelos)
        self.model3d.hide()
        self.v.addWidget(self.model3d)
        # ---- entidades
        self.v.addWidget(_rule())
        head = QHBoxLayout()
        head.addWidget(_label("ENTIDADES", "cardTitle"))
        head.addStretch(1)
        head.addWidget(_icon_btn("plus", "Relacionar con una entidad…", self.relate))
        self.v.addLayout(head)
        self.ent_box = QWidget()
        self.ent_flow = UI.FlowLayout(self.ent_box, 6)
        self.v.addWidget(self.ent_box)
        # ---- dónde se usa (R3): documentos que usan el archivo y lo que usa él
        self.use_rule = _rule()
        self.use_head = _label("DÓNDE SE USA", "cardTitle")
        self.use_box = QVBoxLayout()
        self.use_box.setSpacing(4)
        self.v.addWidget(self.use_rule)
        self.v.addWidget(self.use_head)
        self.v.addLayout(self.use_box)
        # ---- quién lo ve
        self.who_head = _label("QUIÉN LO VE", "cardTitle")
        self.who_rule = _rule()
        self.who = QVBoxLayout()
        self.who.setSpacing(8)
        self.v.addWidget(self.who_rule)
        self.v.addWidget(self.who_head)
        self.v.addLayout(self.who)
        # ---- revisión
        self.rev_rule = _rule()
        self.rev_head = _label("REVISIÓN", "cardTitle")
        self.rev_state = _label("", "meta", True)
        self.rev_last = _label("", "muted", True)
        rrow = QHBoxLayout()
        rrow.setSpacing(8)
        self.b_approve = _button("Aprobar", "primary", lambda: self.decide("approved"))
        self.b_changes = _button("Pedir cambios", "ghost", lambda: self.decide("changes"))
        rrow.addWidget(self.b_approve)
        rrow.addWidget(self.b_changes)
        rrow.addStretch(1)
        for w in (self.rev_rule, self.rev_head, self.rev_state, self.rev_last):
            self.v.addWidget(w)
        self.v.addLayout(rrow)
        # ---- sugerencias
        self.sug_head = _label("SUGERENCIAS", "cardTitle")
        self.pending = QListWidget()
        self.pending.setObjectName("list")
        self.pending.setMaximumHeight(110)
        prow = QHBoxLayout()
        self.b_yes = _button("Confirmar", "ghost", lambda: self._decide(True), "check")
        self.b_no = _button("No es", "ghost", lambda: self._decide(False), "x")
        prow.addWidget(self.b_yes)
        prow.addWidget(self.b_no)
        prow.addStretch(1)
        self.sug_box = QWidget()
        sv = QVBoxLayout(self.sug_box)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.addWidget(_rule())
        sv.addWidget(self.sug_head)
        sv.addWidget(self.pending)
        sv.addLayout(prow)
        self.v.addWidget(self.sug_box)
        # ---- detalles (lo de siempre, plegado)
        self.v.addWidget(_rule())
        self.b_details = QPushButton("Detalles")
        self.b_details.setObjectName("flat")
        self.b_details.setCheckable(True)
        self.b_details.setIcon(IC.icon("down", 14))
        self.v.addWidget(self.b_details)
        self.details = QWidget()
        form = QFormLayout(self.details)
        form.setContentsMargins(0, 0, 0, 0)
        self.type = QComboBox()
        sch = self.cat.schema
        for t in sorted(sch.assets, key=lambda t: (sch.root(t), sch.depth(t), t)):
            self.type.addItem(sch.asset_label(t), t)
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
            w.setMinimumWidth(60)
        form.addRow("Tipo", self.type)
        form.addRow("Estado", self.status)
        form.addRow("Visible para", self.vis)
        form.addRow("Etiquetas", self.tags)
        self.origin = _label("", "faint", True)
        self.trail = _label("", "faint", True)
        form.addRow(self.path)
        form.addRow(self.origin)
        form.addRow(self.trail)
        self.details.setVisible(False)
        self.b_details.toggled.connect(self.details.setVisible)
        self.v.addWidget(self.details)
        self.v.addStretch(1)
        self.setWidget(body)
        self.show_asset(None)

    # ---------------------------------------------------------- contenido
    def set_context(self, ref: str | None, step: dict | None = None) -> None:
        """La entidad (y el paso) desde donde se mira: cambia «quién lo ve», la revisión y la línea de dónde está.
        Otra entidad = el archivo elegido era de la de antes: el panel se vacía (no se queda con lo de otra)."""
        changed = ref != getattr(self, "ref", None)
        self.ref, self.step = ref, step
        if changed and getattr(self, "aid", None):
            self.show_asset(None)

    def _fill_usage(self, card: dict) -> None:
        """«Dónde se usa»: un botón por documento (clic = abrirlo en su módulo); oculto si no hay nada."""
        _clear(self.use_box)
        rows = [("", b) for b in card.get("used_in") or []] + [("Usa ", b) for b in card.get("uses") or []]
        for pre, b in rows[:12]:
            mod = MODULE_NAME.get(b["module"], "")
            btn = QPushButton(f"{pre}{b['name'] or os.path.basename(b['path'] or '')}" + (f" · {mod}" if mod else ""))
            btn.setObjectName("flat")
            btn.setToolTip(b["path"] or "")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, i=b["id"]: self.win.open_asset(i))
            self.use_box.addWidget(btn)
        if len(rows) > 12:
            self.use_box.addWidget(_label(f"y {len(rows) - 12} más", "faint"))
        for w in (self.use_rule, self.use_head):
            w.setVisible(bool(rows))
        self.use_head.setText("DÓNDE SE USA" if card.get("used_in") else "LO QUE USA")

    def show_asset(self, aid: str | None) -> None:
        self.aid = aid
        card = None
        if aid:
            try:
                card = self.cat.asset_card(aid)
            except C.CatalogError:
                card = None
        for w in (self.b_open, self.b_more, self.b_show, self.details, self.b_details):
            w.setEnabled(card is not None)
        if not card:
            self.title.setText("Elige un archivo")
            for w in (self.where, self.path, self.link, self.privacy, self.trail, self.origin):
                w.setText("")
            self.link.hide()
            self.privacy.hide()
            self.preview.clear()
            self.preview.setText("")
            _clear(self.ent_flow)
            _clear(self.who)
            self._fill_usage({})
            self.model3d.show_asset(None)
            self.sug_box.hide()
            for w in (self.who_rule, self.who_head, self.rev_rule, self.rev_head, self.rev_state, self.rev_last,
                      self.b_approve, self.b_changes):
                w.hide()
            if getattr(self.win, "cloud", None) is not None:
                self.win.cloud.show_asset(None)
            return
        a = card["asset"]
        if getattr(self.win, "cloud", None) is not None:
            self.win.cloud.show_asset(a)
        sch = self.cat.schema
        self._busy = True
        self.title.setText(a["name"])
        self.path.setText(a["path"])
        pm = self.win.thumbs.get(a["id"])
        if pm is not None:
            self.preview.setPixmap(pm.scaled(254, 150, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.preview.setPixmap(self.win.type_icon(a["type"]).pixmap(56, 56))
            self.win.loader.want(a["id"], MU.thumb_source(self.win.cfg, a))
        bits = [sch.asset_label(a["type"])]
        if self.ref:
            areas = self.win.hub.areas_of_asset(self.ref, a["id"])
            names = {x["id"]: x["label"] for x in self.win.hub.areas(self.ref)}
            bits += [names.get(x, x) for x in areas[:2]]
        if self.step:
            bits.append(f"paso {self.step['n']} del proyecto")
        self.where.setText(" · ".join(bits))
        env = self.win.module_for(a)
        self.b_open.setText(f"Abrir en {MODULE_NAME.get(env, env.title())}" if env else "Abrir")
        if env in BI.GRADIENT:
            self.b_open.setIcon(QIcon(BI.pixmap(env, 16, env=BI.env_of_work(env, str(a.get("path") or "")))))
        else:
            self.b_open.setIcon(IC.icon("open", 16))
        self.link.setText({"modified": "Cambió desde que se añadió.",
                           "missing": "No se encuentra el archivo."}.get(card["link"], ""))
        self.link.setVisible(card["link"] != "ok")
        pv = card["privacy"]
        self.privacy.setText("No se puede publicar: " + " ".join(pv["reasons"]) if pv["blocked"] else "")
        self.privacy.setVisible(pv["blocked"])
        self.model3d.show_asset(a)
        # entidades, como chips que llevan a su ficha
        _clear(self.ent_flow)
        seen = set()
        for etype, items in card["facets"].items():
            for x in items:
                e = x["entity"]
                if e["ref"] in seen:
                    continue
                seen.add(e["ref"])
                how = "" if x["predicate"] in ("belongs_to", "via", "depicts") else \
                    f" ({sch.predicates.get(x['predicate'], {}).get('label', x['predicate'])})"
                text = e["name"] + how
                cut = OLD.frame_of(self.win) is not None and len(text) > 30       # más largo ensanchaba la ficha y escondía el «+»
                b = QPushButton(text[:29].rstrip() + "…" if cut else text)
                b.setObjectName("chip")
                b.setToolTip(f"{text} · {sch.entity_label(etype)}" if cut else sch.entity_label(etype))
                b.clicked.connect(lambda _=False, r=e["ref"]: self.win.show_entity(r))
                self.ent_flow.addWidget(b)
        if not seen:
            self.ent_flow.addWidget(_label("Sin entidades todavía.", "faint"))
        self._fill_usage(card)
        self._fill_who(a)
        self._fill_review(a)
        # sugerencias
        self.pending.clear()
        for r in card["pending"]:
            e = self.cat.entity(r["object"])
            it = QListWidgetItem(f"{sch.predicates.get(r['predicate'], {}).get('label', '')} "
                                 f"{e['name'] if e else r['object']} · {int(r['score'] * 100)} %")
            it.setData(Qt.UserRole, r["id"])
            it.setToolTip(C.SOURCES.get(r["source"], r["source"]))
            self.pending.addItem(it)
        self.sug_box.setVisible(bool(card["pending"]))
        # detalles
        self.type.setCurrentIndex(max(0, self.type.findData(a["type"])))
        self.status.setCurrentIndex(max(0, self.status.findData(a["status"])))
        self.vis.setCurrentIndex(max(0, self.vis.findData(a["perms"].get("visibility", "private"))))
        self.tags.setText(", ".join(a["tags"]))
        self.origin.setText(f"De {a['workspace'] or a['module']} · añadido {_when(a['added'])}")
        lines = []
        for t in card["trail"][-5:]:
            who = t["by"] or C.SOURCES.get(t["source"], t["source"])
            lines.append(f"{_when(t['at'])} · {t['field']}: {t['old'] or '—'} → {t['new']} ({who})")
        self.trail.setText("\n".join(lines))
        self._busy = False

    def _fill_who(self, a: dict) -> None:
        _clear(self.who)
        on = self.ref is not None
        for w in (self.who_rule, self.who_head):
            w.setVisible(on)
        if not on:
            return
        hub = self.win.hub
        rows = [("Tú", "Gestionas la entidad")]
        for m in hub.config(self.ref)["members"]:
            try:
                if a["id"] in hub.visible_assets(self.ref, m["id"]):
                    rows.append((m["name"], hub.roles.get(m["role"], {}).get("label", m["role"])))
            except H.HubError:
                continue
        for name, role in rows:
            r = QHBoxLayout()
            r.setSpacing(8)
            r.addWidget(_avatar(name))
            r.addWidget(_label(f"{name} · {role}", "muted", True), 1)
            self.who.addLayout(r)
        if len(rows) == 1:
            self.who.addWidget(_label("Nadie más: el portal no lo comparte con ningún colaborador.", "faint", True))

    def _fill_review(self, a: dict) -> None:
        on = self.ref is not None
        for w in (self.rev_rule, self.rev_head, self.rev_state, self.rev_last, self.b_approve, self.b_changes):
            w.setVisible(on)
        if not on:
            return
        hub = self.win.hub
        state = hub.review_state(self.ref, a["id"])
        self.rev_state.setText({"approved": "Aprobado", "changes": "Se pidieron cambios", "rejected": "Rechazado",
                                "pending": "Sin decidir"}.get(state, state))
        last = [r for r in hub.reviews(self.ref, a["id"]) if r.get("text")]
        if last:
            r = last[-1]
            self.rev_last.setText(f"«{r['text']}» · {r['by']}")
        else:
            self.rev_last.setText("Sin comentarios.")
        self.b_approve.setEnabled(state != "approved")

    # ---------------------------------------------------------- acciones
    def decide(self, decision: str) -> None:
        if not (self.aid and self.ref):
            return
        text = ""
        if decision == "changes":
            text = self.win.ask_text("Pedir cambios", "¿Qué hay que cambiar?")
            if text is None:
                return
        try:
            self.win.hub.decide(self.ref, H.OWNER, self.aid, decision, text)
        except H.HubError as exc:
            self.win.info(claro(exc))
        self.show_asset(self.aid)
        self.win.refresh_board()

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
                self.win.info(claro(exc))
            self.show_asset(self.aid)

    def _decide(self, yes: bool) -> None:
        it = self.pending.currentItem()
        if not it:
            return
        (self.cat.confirm if yes else self.cat.reject)(it.data(Qt.UserRole))
        self.show_asset(self.aid)
        self.win.refresh_pending()

    def _fill_more(self) -> None:
        self.more_menu.clear()
        for t in LK.open_choices(self.win.cat, self.aid) if self.aid else []:
            act = self.more_menu.addAction(t.label, lambda t=t: self.win.open_choice(t))
            if t.kind in ("env", "session") and (t.env or "events") in BI.GRADIENT:
                act.setIcon(QIcon(BI.pixmap(t.env or "events", 16)))

    def reveal(self) -> None:
        a = self.cat.asset(self.aid) if self.aid else None
        if a and os.path.exists(a["path"]) and sys.platform == "win32":
            import subprocess
            subprocess.Popen(["explorer", "/select,", os.path.normpath(a["path"])])


# ====================================================================== ficha de la entidad (ENTITY HUB)
class EntityView(QWidget):
    """La ficha de ENTITY HUB. Con `chrome=False` (en la pantalla) solo pinta el contenido del área: la cabecera y
    los chips los pone `EntityBoard`."""

    def __init__(self, win: "LibraryScreen", chrome: bool = True):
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
        self.chrome = chrome
        if not chrome:
            v.setContentsMargins(0, 0, 0, 0)
            for w in (self.title, self.sub, self.b_edit, self.b_ws, self.b_rel, self.b_proj, self.tpl, self.areas):
                w.hide()
        self.set_entity(None)

    def set_entity(self, ref: str | None) -> None:
        self.ref = ref
        e = self.cat.entity(ref) if ref else None
        for w in (self.b_edit, self.b_ws, self.b_rel, self.b_proj, self.tpl):
            w.setEnabled(e is not None)
        chrome = getattr(self, "chrome", True)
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
        self.b_edit.setVisible(chrome and e["source"] == "library")
        self.b_ws.setVisible(chrome and bool(e.get("editable_in")))
        cfg = self.hub.config(ref)
        self.tpl.setCurrentIndex(max(0, self.tpl.findData(cfg["template"])))
        for a in self.hub.areas(ref, cfg):
            it = QListWidgetItem(a["label"])
            it.setData(Qt.UserRole, a["id"])
            self.areas.addItem(it)
        if chrome:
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
            ov = getattr(self, "last_overview", None)       # el resumen que acaba de calcular la cabecera
            if ov is not None and ov["entity"]["ref"] == self.ref and self.hub.area(self.ref, area_id)["kind"] == "overview":
                c = {"area": self.hub.area(self.ref, area_id), "overview": ov}
            else:
                c = self.hub.area_content(self.ref, area_id)
        except H.HubError as exc:
            self._set_body(_label(str(exc), "warn", True))
            return
        kind = c["area"]["kind"]
        if kind == "overview":
            self._set_body(self._overview(c["overview"]))
            self.last_overview = None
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
            grid.picked.connect(lambda aid: self.win.pick_asset(aid))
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
                self.win.info(claro(exc))
            if self.chrome:
                self.set_entity(self.ref)
            else:
                self.win.board.set_entity(self.ref)
            self.win.refresh_entities()

    def open_ws(self) -> None:
        self.win.open_entity(self.ref)

    def relate(self) -> None:
        d = RelateDialog(self.cat, self.ref, self)
        if d.exec() and d.target_ref:
            try:
                self.cat.relate(self.ref, d.pred.currentData(), d.target_ref)
            except C.CatalogError as exc:
                self.win.info(claro(exc))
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
                if self.chrome:
                    self.win.show_entity(p["ref"])
                else:
                    self.win.board.set_entity(self.ref)
                    self.win.board.show_project(p["ref"])
            except (H.HubError, C.CatalogError) as exc:
                self.win.info(claro(exc))

    def change_template(self, _i=None) -> None:
        if self.ref:
            self.hub.set_template(self.ref, self.tpl.currentData())
            self.set_entity(self.ref)
            if not self.chrome:
                self.win.board.set_entity(self.ref)

    def add_member(self) -> None:
        d = MemberDialog(self.hub, self.ref, self)
        if d.exec():
            vals = d.values()
            try:
                self.hub.add_member(self.ref, vals["name"], vals["role"], areas=vals["areas"], email=vals["email"])
            except H.HubError as exc:
                self.win.info(claro(exc))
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


# ====================================================================== tablero de la entidad (propuesta C)
STEP_DOT = {"done": "OK", "doing": "WARN", "pending": "FAINT", "skipped": "MUTED"}
CARD_W, CARD_H = 252, 262
ALWAYS_SHOWN = ("overview", "collaboration", "activity")


def _dot(state: str, size: int = 8) -> QLabel:
    color = getattr(T, STEP_DOT.get(state, "FAINT"))
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.NoPen)
    p.drawEllipse(0, 0, size, size)
    p.end()
    lb = QLabel()
    lb.setPixmap(pm)
    lb.setFixedSize(size, size)
    return lb


def _monogram(name: str, color: str, size: int = 54) -> QPixmap:
    """Insignia de una entidad sin logo: sus iniciales sobre su color."""
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, c)
    g.setColorAt(1, c.darker(160))
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), size * 0.26, size * 0.26)
    p.fillPath(path, g)
    f = QFont()
    f.setPixelSize(int(size * 0.36))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(T.TEXT_STRONG))
    words = [w for w in str(name).split() if w[:1].isalnum()]
    p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, "".join(w[0] for w in words[:2]).upper() or "?")
    p.end()
    return pm


def _entity_color(appearance: dict, w: QWidget | None = None) -> str:
    """El color de la entidad; sin uno suyo, el de siempre (con el marco nuevo, `w` vestida, un gris: el magenta es solo de Exportar)."""
    cols = appearance.get("colors") or []
    c = cols[0] if cols else ""
    if isinstance(c, dict):
        c = c.get("hex", "")
    return c if QColor(c).isValid() and c else "#4A5470" if w is not None and OLD.frame_of(w) is not None else T.ACCENT


class StepCard(QFrame):
    """Un paso del proyecto: estado, nombre, miniaturas de sus archivos, resumen, último comentario y su módulo."""

    def __init__(self, scr: "LibraryScreen", ref: str, project_ref: str, step: dict):
        super().__init__()
        self.setObjectName("wsCard")
        self.setFixedSize(CARD_W, CARD_H)
        self.scr, self.step = scr, step
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(7)
        head.addWidget(_dot(step["state"]))
        head.addWidget(_label(H.STEP_STATES.get(step["state"], step["state"]), "meta"))
        head.addStretch(1)
        head.addWidget(_label(f"{step['n']}", "faint"))
        v.addLayout(head)
        name = _label(step.get("label", step["id"]), "", True)
        _bold(name)
        v.addWidget(name)
        aids = step.get("assets") or []
        thumbs = QGridLayout()
        thumbs.setSpacing(6)
        if not aids:
            empty = _label("Aún nada", "empty")
            empty.setAlignment(Qt.AlignCenter)
            empty.setFixedHeight(118)
            v.addWidget(empty)
        else:
            big = len(aids) == 1
            for i, aid in enumerate(aids[:1 if big else 4]):
                tb = QToolButton()
                tb.setObjectName("flat")
                tb.setFixedSize(QSize(226, 118) if big else QSize(110, 56))
                tb.setIconSize(tb.size())
                tb.setToolTip(scr.cat.asset(aid)["name"])
                tb.clicked.connect(lambda _=False, a=aid: scr.pick_asset(a, step))
                scr.thumb_button(tb, aid)
                thumbs.addWidget(tb, i // 2, i % 2)
            v.addLayout(thumbs)
        rows = scr.cat.assets(aids)
        approved = sum(1 for a in rows if a["status"] == "approved")
        blocked = sum(1 for a in rows if scr.cat.privacy(a["id"])["blocked"])
        bits = [f"{len(rows)} archivo{'s' if len(rows) != 1 else ''}"] if rows else []
        if approved:
            bits.append(f"{approved} aprobado{'s' if approved != 1 else ''}")
        if blocked:
            bits.append(f"{blocked} bloqueado{'s' if blocked != 1 else ''} por privacidad")
        if bits:
            v.addWidget(_label(" · ".join(bits), "meta", True))
        last = [r for r in scr.hub.reviews(ref) if r["asset"] in set(aids) and r.get("text")]
        if last:
            c = _label(f"«{last[-1]['text']}» · {last[-1]['by']}", "muted", True)
            c.setMaximumHeight(34)
            v.addWidget(c)
        v.addStretch(1)
        target = step.get("workspace") or ""
        if target:
            go = QPushButton(f"Abrir en {scr.target_name(target)}")
            go.setObjectName("flat")
            env = target.split(":", 1)[1] if target.startswith("env:") else ""
            go.setIcon(QIcon(BI.pixmap(env, 14)) if env in BI.GRADIENT else IC.icon("open", 14))
            go.clicked.connect(lambda: scr.open_target(target))
            v.addWidget(go, 0, Qt.AlignLeft)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: self._menu(project_ref, pos))

    def _menu(self, project_ref: str, pos) -> None:
        m = QMenu(self)
        for k, lb in H.STEP_STATES.items():
            act = m.addAction(lb)
            act.setCheckable(True)
            act.setChecked(k == self.step["state"])
            act.triggered.connect(lambda _=False, s=k: self.scr.set_step(project_ref, self.step["id"], s))
        m.exec(self.mapToGlobal(pos))


class ProjectBoard(QWidget):
    """El proyecto como tablero: título, avance, tarjetas de los pasos (3 por fila) y «Y después»."""
    SHOWN = 6

    def __init__(self, scr: "LibraryScreen"):
        super().__init__()
        self.scr = scr
        self.ref = self.project = None
        self.as_list = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.title = _label("", "")
        _bold(self.title, 1.5)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setFixedWidth(160)
        self.bar.setTextVisible(False)
        self.count = _label("", "muted")
        self.b_list = QPushButton("Ver como lista")
        self.b_list.setObjectName("chip")
        self.b_list.setCheckable(True)
        self.b_list.toggled.connect(self._toggle)
        for w in (self.title, self.bar, self.count):
            top.addWidget(w)
        top.addStretch(1)
        top.addWidget(self.b_list)
        v.addLayout(top)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        v.addWidget(self.scroll, 1)
        self.after = _label("", "meta", True)
        v.addWidget(self.after)

    def set_project(self, ref: str, project_ref: str) -> None:
        self.ref, self.project = ref, project_ref
        self.refresh()

    def _toggle(self, on: bool) -> None:
        self.as_list = on
        self.b_list.setText("Ver como tablero" if on else "Ver como lista")
        self.refresh()

    def refresh(self) -> None:
        if not self.project:
            return
        st = self.scr.hub.project_status(self.project)
        p = st["project"]
        steps = st["steps"]
        for i, s in enumerate(steps, 1):
            s["n"] = i
        done = sum(1 for s in steps if s["state"] in ("done", "skipped"))
        self.title.setText(p["name"])
        self.bar.setValue(int(st["progress"] * 100))
        due = p.get("data", {}).get("due")
        self.count.setText(f"{done} de {len(steps)}" + (f" · entrega {_due(due)}" if due else ""))
        inner = QWidget()
        if self.as_list:
            lv = QVBoxLayout(inner)
            lv.setContentsMargins(0, 0, 0, 0)
            lst = QListWidget()
            lst.setObjectName("list")
            for s in steps:
                it = QListWidgetItem(f"{s['n']}. {s.get('label', s['id'])}   ·   "
                                     f"{H.STEP_STATES.get(s['state'], s['state'])}   ·   {len(s['assets'])} archivos")
                lst.addItem(it)
            lv.addWidget(lst)
            self.after.setText("")
        else:
            grid = QGridLayout(inner)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(10)
            shown = steps[:self.SHOWN]
            for i, s in enumerate(shown):
                grid.addWidget(StepCard(self.scr, self.ref, self.project, s), i // 3, i % 3)
            grid.setColumnStretch(3, 1)
            grid.setRowStretch((len(shown) + 2) // 3, 1)
            rest = steps[self.SHOWN:]
            self.after.setText("Y después: " + " · ".join(s.get("label", s["id"]) for s in rest) if rest else "")
        self.scroll.setWidget(inner)
        if not steps:
            self.after.setText("Este proyecto no tiene pasos.")


class RestoreThread(QThread):
    """Saca de Originales.zip los originales que faltan (`library.sessions.restore`), fuera de la ventana."""
    progress = Signal(int, int)
    done = Signal(int, str)

    def __init__(self, folder: str, out: str):
        super().__init__()
        self.folder, self.out = folder, out
        self._stop = False
        self.n = 0

    def stop(self) -> None:
        """Parar al acabar el archivo que está sacando (nunca a medias: cada uno se escribe entero y con su fecha
        antes de avisar). Lo que falte sigue en el ZIP y se recupera otra vez."""
        self._stop = True

    def _step(self, i: int, t: int) -> None:
        self.n = i
        self.progress.emit(i, t)
        if self._stop and i < t:
            raise _Stopped

    def run(self) -> None:
        try:
            n = LS.restore(self.folder, self.out, self._step)
            self.done.emit(n, "")
        except _Stopped:
            self.done.emit(self.n, "")
        except Exception as exc:                 # noqa: BLE001  (se dice en la ficha)
            self.done.emit(0, str(exc))


class _Stopped(Exception):
    """Recuperar originales, parado entre dos archivos al cerrar."""


class SessionSheet(QWidget):
    """Ficha de una sesión de Events: lo editado delante (Entrega/Color; B/N y originales en sus chips), las
    descartadas nunca, y «Originales archivados (N, tamaño)» con «Recuperar originales»."""

    def __init__(self, scr: "LibraryScreen"):
        super().__init__()
        self.scr = scr
        self.ref: str | None = None
        self.data: dict = {}
        self._thread: RestoreThread | None = None
        self.sync_restore = False                # pruebas: recuperar aquí mismo
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.chips_box = QWidget()
        self.chips = UI.FlowLayout(self.chips_box, 6)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.b_kind = {}
        for key, label in (("edited", "Editadas"), ("bw", "Blanco y negro"), ("originals", "Originales")):
            b = QPushButton(label)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.show_kind(k))
            self.group.addButton(b)
            self.chips.addWidget(b)
            self.b_kind[key] = b
        v.addWidget(self.chips_box)
        self.band = QFrame()
        self.band.setObjectName("wsCard")
        h = QHBoxLayout(self.band)
        h.setContentsMargins(14, 10, 14, 10)
        txt = QVBoxLayout()
        txt.setSpacing(2)
        self.arch = _label("", "", True)
        _bold(self.arch, 0.3)
        self.arch_sub = _label("", "muted", True)
        txt.addWidget(self.arch)
        txt.addWidget(self.arch_sub)
        h.addLayout(txt, 1)
        self.b_restore = _button("Recuperar originales", "ghost", self.restore, "open")
        h.addWidget(self.b_restore)
        v.addWidget(self.band)
        self.share_row = QWidget()        # la entrega compartida (Compartir: «Enlaces compartidos»)
        sh = QHBoxLayout(self.share_row)
        sh.setContentsMargins(2, 0, 2, 0)
        self.share_text = _label("", "muted")
        sh.addWidget(self.share_text, 1)
        self.share_go = _button("Enlaces compartidos ›", "ghost", self._open_links)
        sh.addWidget(self.share_go)
        self.share_row.hide()
        v.addWidget(self.share_row)
        self.count = _label("", "meta")
        v.addWidget(self.count)
        self.grid = AssetGrid(scr)
        self.grid.picked.connect(lambda aid: scr.pick_asset(aid))
        scr.grids.append(self.grid)
        v.addWidget(self.grid, 1)
        self.empty = _label("", "empty", True)
        self.empty.setAlignment(Qt.AlignCenter)
        v.addWidget(self.empty, 1)
        self.kind = "edited"

    def set_session(self, ref: str) -> None:
        if ref != self.ref:
            self.kind = ""
        self.ref = ref
        self.refresh()

    def summary(self) -> str:
        d = self.data
        if not d:
            return ""
        parts = [f"{len(d['edited'])} editadas"]
        if d["bw"]:
            parts.append(f"{len(d['bw'])} en B/N")
        if d["discarded"]:
            parts.append(f"{d['discarded']} descartadas (no se muestran)")
        return " · ".join(parts)

    def refresh(self) -> None:
        if not self.ref:
            return
        self.data = d = LS.sheet(self.scr.cat, self.ref)
        for key, label in (("edited", "Editadas"), ("bw", "Blanco y negro"), ("originals", "Originales")):
            b = self.b_kind[key]
            b.setText(f"{label} · {len(d[key])}")
            b.setVisible(bool(d[key]) or key == "edited")
        self._fill_archive()
        self._fill_share()
        if not self.kind or not d.get(self.kind):
            self.kind = d["main"]
        self.show_kind(self.kind)

    def _fill_archive(self) -> None:
        a = self.data["archive"]
        busy = self._thread is not None and self._thread.isRunning()
        self.arch.setText(LS.archive_text(a))
        if not a["count"]:
            self.arch_sub.setText("Events guarda los originales aprobados en Originales.zip al exportar, "
                                  "si así lo eliges.")
        elif a["missing"]:
            self.arch_sub.setText("«Recuperar originales» los devuelve a la carpeta con su fecha de antes: "
                                  "el análisis y los retoques vuelven a valer. No pisa nada.")
        else:
            self.arch_sub.setText("Los originales también siguen en la carpeta de la sesión.")
        self.b_restore.setVisible(bool(a["count"]))
        self.b_restore.setEnabled(bool(a["missing"]) and not busy)

    def _fill_share(self) -> None:
        rec = None
        try:
            import share_core as SC
            rec = SC.delivery_of(getattr(self.scr, "cfg", None) or _cfg_dir(None), self.data.get("out", ""))
            self.share_text.setText(SC.delivery_text(rec) if rec else "")
        except Exception:   # noqa: BLE001
            rec = None
        self.share_row.setVisible(rec is not None)

    def _open_links(self) -> None:
        import settings_link as SL
        SL.open_links()

    def show_kind(self, kind: str) -> None:
        self.kind = kind
        self.b_kind[kind].setChecked(True)
        rows = self.data.get(kind) or []
        self.grid.fill(rows)
        what = {"edited": "editadas", "bw": "en blanco y negro", "originals": "originales conservados"}[kind]
        self.count.setText(f"{len(rows)} {what}")
        self.grid.setVisible(bool(rows))
        self.count.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        if not rows:
            self.empty.setText("Esta sesión aún no tiene nada exportado. Ábrela en Events para revisarla y "
                               "exportar: aquí se verá lo editado." if kind == "edited" else "No hay nada aquí.")

    def restore(self) -> None:
        d = self.data
        a = d.get("archive") or {}
        if not a.get("missing") or not d.get("folder"):
            return
        if not self.scr.ask(f"¿Recuperar {a['missing']} originales de {os.path.basename(a['zip'])} a la carpeta de "
                            f"la sesión?\nNo se pisa nada: solo vuelven los que faltan."):
            return
        if self.sync_restore:
            try:
                self._restored(LS.restore(d["folder"], d["out"]), "")
            except Exception as exc:             # noqa: BLE001
                self._restored(0, str(exc))
            return
        self._thread = RestoreThread(d["folder"], d["out"])
        self.scr._restore = self._thread         # al cerrar, la pantalla lo para entre dos archivos y lo espera
        self._thread.progress.connect(lambda i, t: self.arch_sub.setText(f"Recuperando {i} de {t}…"))
        self._thread.done.connect(self._restored)
        self.b_restore.setEnabled(False)
        self._thread.start()

    def _restored(self, n: int, err: str) -> None:
        self._thread = None
        if self.scr._closed:                     # cerrando PhootFlow: sin avisos ni volver a leer
            return
        if err:
            self.scr.info("No se pudieron recuperar los originales: " + err)
        else:
            self.scr.info(f"{n} originales de vuelta en la carpeta de la sesión.")
        self.scr.reload_workspaces()             # los originales vuelven a contar en LIBRARY
        if self.ref:
            self.refresh()


class EntityBoard(QWidget):
    """Centro de la pantalla para una entidad: cabecera con su color, chips de proyectos y áreas, y debajo el
    tablero del proyecto o el contenido del área (el de ENTITY HUB)."""

    def __init__(self, scr: "LibraryScreen"):
        super().__init__()
        self.scr = scr
        self.cat, self.hub = scr.cat, scr.hub
        self.ref: str | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.header = QFrame()
        self.header.setObjectName("libHeader")
        h = QHBoxLayout(self.header)
        h.setContentsMargins(20, 16, 20, 16)
        h.setSpacing(14)
        self.badge = QLabel()
        self.badge.setFixedSize(54, 54)
        self.badge.setAlignment(Qt.AlignCenter)
        txt = QVBoxLayout()
        txt.setSpacing(3)
        self.name = _label("", "h1")
        self.sub = _label("", "muted")
        txt.addWidget(self.name)
        txt.addWidget(self.sub)
        self.b_ws = _button("Abrir en…", "ghost", self.open_ws, "open")
        self.b_edit = _button("Editar…", "ghost", lambda: self.areas_view.edit(), "pencil")
        self.b_portal = _button("Compartir portal", "primary", self.portal)
        h.addWidget(self.badge)
        h.addLayout(txt)
        h.addStretch(1)
        self._head, self._head_text = h, txt
        h.addWidget(self.b_edit)
        h.addWidget(self.b_ws)
        h.addWidget(self.b_portal)
        v.addWidget(self.header)
        body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(20, 16, 20, 12)
        bv.setSpacing(12)
        self.chips_box = QWidget()
        self.chips = UI.FlowLayout(self.chips_box, 6)
        self.chip_group = QButtonGroup(self)
        self.chip_group.setExclusive(True)
        bv.addWidget(self.chips_box)
        self.stack = QStackedWidget()
        self.board = ProjectBoard(scr)
        self.areas_view = EntityView(scr, chrome=False)
        self.empty = _label("", "empty", True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.session = SessionSheet(scr)
        for w in (self.board, self.areas_view, self.empty, self.session):
            self.stack.addWidget(w)
        bv.addWidget(self.stack, 1)
        v.addWidget(body, 1)
        self.set_entity(None)

    def set_entity(self, ref: str | None, area: str | None = None) -> None:
        self.ref = ref
        e = self.cat.entity(ref) if ref else None
        _clear(self.chips)
        for b in self.chip_group.buttons():
            self.chip_group.removeButton(b)
        self.header.setVisible(e is not None)
        if not e:
            self.empty.setText("Elige una entidad a la izquierda: un club, una marca, un cliente…\n"
                               "Verás sus proyectos, sus áreas y todo lo suyo, venga del espacio que venga.")
            self.stack.setCurrentWidget(self.empty)
            self.scr.panel.set_context(None)
            return
        self.areas_view.set_entity(ref)
        ap = self.hub.appearance(ref)
        color = _entity_color(ap, self)
        new = OLD.frame_of(self) is not None
        tint = "rgba(%d, %d, %d, 90)" % QColor(color).getRgb()[:3] if new else QColor(color).name() + "40"
        self.header.setStyleSheet(
            f"QFrame#libHeader {{ border-bottom: 1px solid {T.LINE}; background: qlineargradient(x1:0, y1:0, x2:1,"
            f" y2:0, stop:0 {tint}, stop:0.6 transparent); }}")
        for w in (self.name, self.sub):                # un nombre largo, en dos líneas: con la letra nueva se cortaba
            w.setWordWrap(new)
            w.setMinimumWidth(230 if new else 0)
        self._head.setStretchFactor(self._head_text, 12 if new else 0)
        logo = ap.get("logo")
        pm = self.scr.thumbs.get(logo) if logo else None
        if logo and pm is None:
            a = self.cat.asset(logo)
            if a:
                self.scr.loader.want(logo, a["path"])
        self.badge.setPixmap(pm.scaled(54, 54, Qt.KeepAspectRatio, Qt.SmoothTransformation) if pm is not None
                             else _monogram(e["name"], color))
        self._logo = logo
        self.name.setText(e["name"])
        self.b_portal.setVisible(e["type"] != "session")
        if e["type"] == "session":            # una sesión de Events: lo editado delante, sin áreas ni proyectos
            ws = e.get("editable_in")
            self.b_ws.setVisible(bool(ws))
            if ws:
                self.b_ws.setText(f"Abrir en {self.scr.target_name(ws)}")
            self.b_edit.setVisible(False)
            self.chips_box.setVisible(False)
            self.session.set_session(ref)
            self.sub.setText("Sesión de fotos · " + self.session.summary())
            self.stack.setCurrentWidget(self.session)
            self.scr.panel.set_context(ref)
            return
        self.chips_box.setVisible(True)
        ov = self.hub.overview(ref)
        self.areas_view.last_overview = ov                 # una sola vez: el área «Resumen» lo reutiliza
        cfg = self.hub.config(ref)
        areas = self.hub.areas(ref, cfg)
        portal = "portal preparado" if cfg["portal"].get("enabled") else "sin portal"
        self.name.setText(e["name"])
        self.sub.setText(f"{self.cat.schema.entity_label(e['type'])} · {ov['asset_total']} archivos · "
                         f"{len(areas)} áreas · {portal}")
        ws = e.get("editable_in")
        self.b_ws.setVisible(bool(ws))
        if ws:
            self.b_ws.setText(f"Abrir en {self.scr.target_name(ws)}")
        self.b_edit.setVisible(e["source"] == "library")
        # chips: proyectos primero, luego las áreas con su número
        first = None
        for p in ov["projects"]:
            b = self._chip(f"Proyecto: {p['name']}", lambda _=False, r=p["ref"]: self.show_project(r))
            first = first or (b, p["ref"])
        more = []
        for a in areas:
            n = ov["areas"].get(a["id"])
            if n or a["kind"] in ALWAYS_SHOWN:
                b = self._chip(a["label"] + (f" · {n}" if n else ""), lambda _=False, i=a["id"]: self.show_area(i))
                b.setProperty("area", a["id"])
            else:
                more.append(a)
        if more:                              # las áreas vacías, en un menú: la fila no crece con la plantilla
            mb = self._chip(f"Más áreas · {len(more)}", None, checkable=False)
            menu = QMenu(mb)
            for a in more:
                menu.addAction(a["label"], lambda i=a["id"]: self.show_area(i))
            mb.setMenu(menu)
        self._chip("＋ Proyecto", lambda _=False: self.new_project(), checkable=False)
        if area:
            self.show_area(area)
        elif first:
            first[0].setChecked(True)
            self.show_project(first[1])
        else:
            self.show_area(areas[0]["id"] if areas else "overview")
        self.scr.panel.set_context(ref)

    def _chip(self, text: str, fn, checkable: bool = True) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("chip")
        b.setCheckable(checkable)
        if fn is not None:
            b.clicked.connect(fn)
        if checkable:
            self.chip_group.addButton(b)
        self.chips.addWidget(b)
        return b

    def _check(self, area: str) -> None:
        for b in self.chip_group.buttons():
            if b.property("area") == area:
                b.setChecked(True)

    def show_project(self, pref: str) -> None:
        self.board.set_project(self.ref, pref)
        self.stack.setCurrentWidget(self.board)

    def show_area(self, area: str) -> None:
        self._check(area)
        self.areas_view.show_area(area)
        self.stack.setCurrentWidget(self.areas_view)
        self.scr.panel.set_context(self.ref)

    def refresh(self) -> None:
        if self.stack.currentWidget() is self.board:
            self.board.refresh()
        elif self.stack.currentWidget() is self.session:
            self.session.refresh()

    def logo_ready(self, aid: str, pm: QPixmap) -> None:
        if self.ref and getattr(self, "_logo", None) == aid:
            self.badge.setPixmap(pm.scaled(54, 54, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def open_ws(self) -> None:
        if self.ref:
            self.scr.open_entity(self.ref)

    def portal(self) -> None:
        """«Compartir portal»: qué verá cada papel antes de publicar (Colab5, D-256)."""
        if self.ref:
            import collab_portal_ui as CPU
            CPU.open_in(self, self.ref)
            return
        area = next((a["id"] for a in self.hub.areas(self.ref) if a["kind"] == "collaboration"), None)
        if area:
            self.show_area(area)
        else:
            self.areas_view._set_body(self.areas_view._collab(
                {"members": self.hub.config(self.ref)["members"], "portal": self.hub.config(self.ref)["portal"],
                 "pending_reviews": self.hub.pending_reviews(self.ref)}))
            self.stack.setCurrentWidget(self.areas_view)

    def new_project(self) -> None:
        self.areas_view.ref = self.ref
        self.areas_view.new_project()


class EntityTree(QTreeWidget):
    """Árbol de entidades por grupos (clubes, marcas, clientes y eventos); la elegida se despliega con sus áreas de
    entidades y su número (Equipos · 6, Deportistas · 64…)."""
    GROUPS = (("Clubes", ("sports_club",)), ("Marcas", ("brand",)),
              ("Clientes y eventos", ("client", "company", "organization", "event", "person")),
              ("Proyectos", ("project", "campaign")))
    picked = Signal(str, str)        # (entidad, área o "")

    def __init__(self, scr: "LibraryScreen"):
        super().__init__()
        self.scr = scr
        self.setObjectName("libTree")
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(14)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.itemClicked.connect(self._clicked)
        self.text = ""

    def retone(self, _tone: str) -> None:
        """Sus filas llevan letra y color puestos a mano: se rehacen al encender o apagar el marco nuevo."""
        it = self.currentItem()
        self.fill(it.data(0, Qt.UserRole) if it is not None else None)

    def fill(self, select: str | None = None) -> None:
        new = OLD.frame_of(self) is not None
        self.clear()
        cat = self.scr.cat
        sel_item = None
        for title, types in self.GROUPS:
            ents = [e for t in types for e in cat.entities(type=t, text=self.text)]
            if not ents:
                continue
            g = QTreeWidgetItem([title if new else title.upper()])
            g.setFlags(Qt.ItemIsEnabled)
            g.setData(0, Qt.UserRole, None)
            f = g.font(0)
            if not new:
                f.setPointSizeF(max(7.0, f.pointSizeF() - 1.5))
            f.setBold(True)
            g.setFont(0, f)
            g.setForeground(0, QColor(T.TEXT_SOFT if new else T.MUTED))
            self.addTopLevelItem(g)
            for e in sorted(ents, key=lambda e: e["name"].lower()):
                it = QTreeWidgetItem([e["name"]])
                it.setData(0, Qt.UserRole, e["ref"])
                it.setToolTip(0, cat.schema.entity_label(e["type"]))
                g.addChild(it)
                if e["ref"] == select:
                    sel_item = it
            g.setExpanded(True)
        if sel_item is not None:
            self._expand(sel_item)
            self.setCurrentItem(sel_item)
        if not self.topLevelItemCount():
            self._empty(cat)

    EXPLORE = "__explore__"

    def _empty(self, cat) -> None:
        """Sin entidades que enseñar: qué hacer, en vez de un árbol vacío (quien solo usa EVENTS tiene sesiones,
        que no son de ningún grupo y están en Explorar)."""
        if self.text:
            lines = [(f"Nada con «{self.text}».", None)]
        else:
            n = len(cat.entities(type="session"))
            lines = [("Aún no hay clubes, marcas, clientes", None), ("ni proyectos. Crea uno con ＋.", None)]
            if n:
                lines += [("", None), (f"{n} sesi{'ón' if n == 1 else 'ones'} de EVENTS:", None),
                          ("Verlas en Explorar ›", self.EXPLORE)]
            else:
                lines += [("", None), ("Para traer tus fotos:", None), ("Añadir una carpeta en Explorar ›", self.EXPLORE)]
        for text, data in lines:
            it = QTreeWidgetItem([text])
            it.setFlags(Qt.ItemIsEnabled)
            it.setData(0, Qt.UserRole, data)
            it.setForeground(0, QColor(OLD.tone(self) if data else T.TEXT_SOFT if OLD.frame_of(self) is not None else T.MUTED))
            if data:
                it.setToolTip(0, "Abre Explorar")
            self.addTopLevelItem(it)

    def _expand(self, it: QTreeWidgetItem) -> None:
        """Las áreas de entidades de la elegida, con su número (las vacías no salen)."""
        it.takeChildren()
        ref = it.data(0, Qt.UserRole)
        hub = self.scr.hub
        try:
            counts = hub.entity_counts(ref)
            areas = hub.areas(ref)
        except (H.HubError, C.CatalogError):
            return
        for a in areas:
            if a["kind"] in ("entities", "people", "projects") and counts.get(a["id"]):
                ch = QTreeWidgetItem([f"{a['label']} · {counts[a['id']]}"])
                ch.setData(0, Qt.UserRole, ref)
                ch.setData(0, Qt.UserRole + 1, a["id"])
                ch.setForeground(0, QColor(T.MUTED))
                it.addChild(ch)
        it.setExpanded(True)

    def _clicked(self, it: QTreeWidgetItem, _col: int) -> None:
        ref = it.data(0, Qt.UserRole)
        if not ref:
            return
        if ref == self.EXPLORE:
            self.scr.go("explore")
            return
        area = it.data(0, Qt.UserRole + 1) or ""
        if not area:
            for i in range(self.topLevelItemCount()):
                g = self.topLevelItem(i)
                for j in range(g.childCount()):
                    if g.child(j) is not it:
                        g.child(j).takeChildren()
            self._expand(it)
        self.picked.emit(ref, area)


# ====================================================================== pantalla
class LibraryScreen(QWidget):
    """LIBRARY en la zona de trabajo del Shell (propuesta C aprobada): izquierda 248 px con las entidades, centro con
    el tablero de la entidad (o Explorar / Por decidir) y derecha 286 px con el archivo elegido.

    El Shell la pone en su pila de pantallas; `titleChanged` da el texto de la pestaña («Library · <entidad>»)."""
    titleChanged = Signal(str)
    LEFT = 248

    def __init__(self, cfg_dir: str, shell=None, catalog: C.Catalog | None = None, parent=None):
        super().__init__(parent)
        self.cfg = cfg_dir
        self.host = shell
        if shell is not None:                        # Ctrl+K «Library: …» (por si el Shell aún no las enlazó)
            try:
                import library_actions as LA
                LA.attach(shell)
            except Exception:                        # noqa: BLE001  (sin acciones, la pantalla funciona igual)
                pass
        self.cat = catalog or C.Catalog.for_cfg(cfg_dir)
        if catalog is None:
            self.cat.defer_adapters()                # se abre al momento; los módulos llegan del hilo
        self.hub = H.Hub(self.cat, cfg_dir)
        self._closed = False
        self._shut = False
        self._restore: RestoreThread | None = None   # «Recuperar originales» en marcha (SessionSheet)
        self.sync_refresh = False                    # las pruebas leen sin hilo
        self._refresher: RefreshThread | None = None
        self._content: ContentThread | None = None   # EXIF y etiquetas de la IA, tras ponerse al día
        self._refresh_again = False
        self._refreshed_at = 0.0
        self.thumbs: dict[str, QPixmap] = {}
        self._thumb_btns: dict[str, list] = {}
        self.thumb_cache = THUMB_CACHE
        self.grids: list[AssetGrid] = []
        self.related: list[str] = []
        self.page = "entities"
        self.loader = ThumbLoader(self)
        self.loader.ready.connect(self._thumb_ready)
        self.loader.start()
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.panel = AssetPanel(self)
        root.addWidget(self._build_left())
        self.center = QStackedWidget()
        self.board = EntityBoard(self)
        self.entity_view = self.board.areas_view
        self.center.addWidget(self.board)
        self.center.addWidget(self._build_explore())
        self.center.addWidget(self._build_pending())
        import library_models3d_ui as MU             # «Mis modelos 3D» (D-244): página y ficha propias
        self.models_page = MU.ModelsPage(self)
        self.center.addWidget(self.models_page)
        root.addWidget(self.center, 1)
        root.addWidget(self.panel)
        import library_cloud_ui as CU                # dónde está cada archivo (lámina LibraryNube, D-342)
        self.cloud = CU.install(self)
        self.go("entities")
        QTimer.singleShot(0, self.reload_workspaces)

    # ---------------------------------------------------------- utilidades
    def info(self, text: str) -> None:
        QMessageBox.information(self, "Library", text)

    def ask(self, text: str) -> bool:
        return QMessageBox.question(self, "Library", text) == QMessageBox.Yes

    def ask_text(self, title: str, label: str) -> str | None:
        text, ok = QInputDialog.getMultiLineText(self, title, label)
        return text.strip() if ok else None

    def type_icon(self, tid: str) -> QIcon:
        return IC.icon(TYPE_ICON.get(tid) or TYPE_ICON.get(self.cat.schema.root(tid), "folder"), 40)

    def target_name(self, target: str) -> str:
        """«env:fashion» → «Fashion», «ws:brand» → «Brand Studio»."""
        kind, _, tid = target.partition(":")
        if kind == "env" or not tid:
            return MODULE_NAME.get(tid or kind, (tid or kind).title())
        try:
            from workspaces import registry as R
            import shell_spaces as SS
            w = R.get(tid)
            if w:
                return SS.nice_name(w)
        except Exception:                      # noqa: BLE001 — un catálogo roto no impide nombrarlo
            pass
        return tid.replace("-", " ").title()

    def open_target(self, target: str) -> None:
        kind, _, tid = target.partition(":")
        if self.host is not None and hasattr(self.host, "switch"):
            self.host.switch(tid if kind == "env" else target)

    def open_entity(self, ref: str) -> None:
        """La entidad en su casa: una sesión en Events con su archivo, una marca o un club en su espacio."""
        t = LK.entity_target(self.cat, ref)
        if t is None or self.host is None:
            return
        if t.kind == "session" and hasattr(self.host, "open_session_file"):
            self.host.open_session_file(t.path)
        elif t.kind == "env":
            self.open_target("env:" + t.env)
        elif t.kind == "workspace":
            self.open_target(t.env)

    def module_for(self, a: dict) -> str | None:
        t = LK.open_target(self.cat, a["id"])
        return t.env if t is not None and t.kind == "env" else None

    def thumb_button(self, tb: QToolButton, aid: str) -> None:
        pm = self.thumbs.get(aid)
        if pm is not None:
            tb.setIcon(QIcon(_cover(pm, tb.size())))
        else:
            a = self.cat.asset(aid)
            tb.setIcon(self.type_icon(a["type"]) if a else IC.icon("image", 24))
            if a:
                self.loader.want(aid, a["path"])
            self._thumb_btns.setdefault(aid, []).append(tb)

    def _thumb_ready(self, aid: str, img: QImage) -> None:
        if self._closed:
            return
        pm = QPixmap.fromImage(img)
        self.thumbs[aid] = pm
        while len(self.thumbs) > self.thumb_cache:        # la más antigua fuera (los dict guardan el orden)
            old = next(iter(self.thumbs))
            self.thumbs.pop(old)
            self.loader.forget(old)
        self.grids = [g for g in self.grids if _alive(g)]
        for g in self.grids:
            g.set_thumb(aid, pm)
        for tb in self._thumb_btns.pop(aid, []):
            if _alive(tb):
                tb.setIcon(QIcon(_cover(pm, tb.size())))
        if self.panel.aid == aid:
            self.panel.preview.setPixmap(pm.scaled(254, 150, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.board.logo_ready(aid, pm)

    def shutdown(self) -> None:
        """Al cerrar PhootFlow (o en las pruebas; se puede llamar más de una vez): para los hilos y los temporizadores
        y cierra el catálogo. Pide parar a todos a la vez y los espera juntos hasta `SHUTDOWN_S`, con la ventana ya
        oculta para que no parezca colgada: las miniaturas y el contenido paran al momento, recuperar originales al
        acabar el archivo que está sacando, y ponerse al día no se puede cortar (lee y luego sustituye). Un QThread que
        sigue en marcha cuando Qt lo destruye tumba el proceso al salir («QThread: Destroyed while thread is still
        running»); y si alguno no acaba a tiempo, el catálogo no se cierra debajo de él."""
        if self._shut:
            return
        self._shut = self._closed = True
        self._debounce.stop()
        if getattr(self, "cloud", None) is not None:
            self.cloud.shutdown()
        for t in [getattr(self, "_search", None)] + getattr(self, "_searches_old", []):
            if t is not None:
                t.cancel()
        threads = [self.loader, self._content, self._refresher, self._restore, self.models_page.thread,
                   getattr(self, "_search", None)] + getattr(self, "_searches_old", [])
        threads = [t for t in threads if t is not None and t.isRunning()]
        self.loader.stop(0)
        for t in (self._content, self._restore, self.models_page.thread):
            if t is not None:
                t.stop()
        if threads:
            w = self.window()
            if w is not None and w.isVisible():
                w.hide()
            end = time.monotonic() + SHUTDOWN_S
            for t in threads:
                t.wait(max(1, int((end - time.monotonic()) * 1000)))
        if any(t.isRunning() for t in threads if t is not self.loader):
            return                                   # alguno sigue escribiendo o leyendo el catálogo: abierto
        self.cat.close()

    def open_asset(self, aid: str) -> None:
        """En su módulo si lo hay (foto → Studio, diseño → Graphics, vector → Vector); si no, con Windows."""
        a = self.cat.asset(aid)
        if not a or not os.path.exists(a["path"]):
            self.info("No se encuentra el archivo.")
            return
        self.open_choice(LK.open_target(self.cat, aid))

    def open_choice(self, t: "LK.Target | None") -> None:
        """Abre un destino de `library.link` (el de siempre o uno del menú «Abrir en ▾»)."""
        if t is None:
            self.info("No se encuentra el archivo.")
            return
        h = self.host
        if t.kind == "env" and t.env == "fashion" and not getattr(h, "opens_fashion", False):
            t = LK.Target("system", "", t.path)  # el Shell aún no abre prendas (docs/library_arquitectura.md §8)
        if t.kind == "env" and h is not None and hasattr(h, "open_from_flow"):
            h.open_from_flow(t.env, t.path)
        elif t.kind == "session" and h is not None and hasattr(h, "open_session_file"):
            h.open_session_file(t.path)
        elif t.kind == "workspace" and h is not None and hasattr(h, "switch"):
            h.switch(t.env)
        elif sys.platform == "win32" and t.path:
            os.startfile(t.path)             # noqa: S606 — el archivo del propio usuario, con su programa

    def pick_asset(self, aid: str, step: dict | None = None) -> None:
        self.panel.set_context(self.board.ref if self.page == "entities" else None, step)
        self.panel.show_asset(aid)

    def set_step(self, project_ref: str, step_id: str, state: str) -> None:
        self.hub.set_step(project_ref, step_id, state)
        self.refresh_board()

    def refresh_board(self) -> None:
        if not self._closed and self.page == "entities":
            self.board.refresh()

    # ---------------------------------------------------------- izquierda
    def _build_left(self) -> QWidget:
        nav = QFrame()
        nav.setObjectName("sidebar")
        nav.setFixedWidth(self.LEFT)
        v = QVBoxLayout(nav)
        v.setContentsMargins(10, 16, 10, 12)
        v.setSpacing(6)
        t = _label("Library", "h1")
        t.setContentsMargins(6, 0, 6, 0)
        v.addWidget(t)
        sub = _label("Todo lo tuyo y de quién es, sin copias.", "muted", True)
        sub.setContentsMargins(6, 0, 6, 6)
        v.addWidget(sub)
        bar = QFrame()
        bar.setObjectName("segBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        self.seg = QButtonGroup(self)
        self.nav_btn: dict[str, QPushButton] = {}
        for key, name, _ic in PAGES[:3]:
            b = QPushButton(name)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.go(k))
            self.seg.addButton(b)
            row.addWidget(b, 1)
            self.nav_btn[key] = b
        v.addWidget(bar)
        bar3d = QFrame()                             # cuarta página en su propia barra: con cuatro no caben los nombres
        bar3d.setObjectName("segBar")
        r3d = QHBoxLayout(bar3d)
        r3d.setContentsMargins(2, 2, 2, 2)
        b3d = QPushButton("Mis modelos 3D")
        b3d.setObjectName("seg")
        b3d.setIcon(IC.icon("layers", 16))
        b3d.setCheckable(True)
        b3d.clicked.connect(lambda _=False: self.go("models"))
        r3d.addWidget(b3d)
        v.addWidget(bar3d)
        self.nav_btn["models"] = b3d
        srow = QHBoxLayout()
        self.eq = QLineEdit()
        self.eq.setPlaceholderText("Buscar entidad…")
        self.eq.setClearButtonEnabled(True)
        self.eq.textChanged.connect(self._tree_filter)
        srow.addWidget(self.eq, 1)
        srow.addWidget(_icon_btn("plus", "Nueva entidad…", self.new_entity))
        v.addLayout(srow)
        self.tree = EntityTree(self)
        self.tree.picked.connect(self._tree_picked)
        v.addWidget(self.tree, 1)
        self.pend_card = QPushButton("")
        self.pend_card.setObjectName("ghost")
        self.pend_card.setIcon(IC.icon("review", 16))
        self.pend_card.clicked.connect(lambda: self.go("pending"))
        v.addWidget(self.pend_card)
        self.stats = _label("", "faint", True)
        v.addWidget(self.stats)
        self.left_v = v                              # `library_cloud_ui` pone ahí «DÓNDE ESTÁ»
        return nav

    def _tree_filter(self, text: str) -> None:
        self.tree.text = text
        self.tree.fill(self.board.ref)

    def _tree_picked(self, ref: str, area: str) -> None:
        if self.page != "entities":
            self.go("entities")
        if area:
            if self.board.ref != ref:
                self.board.set_entity(ref, area)
            else:
                self.board.show_area(area)
        elif self.board.ref != ref:
            self.board.set_entity(ref)
        self._title()

    def _title(self) -> None:
        e = self.cat.entity(self.board.ref) if self.board.ref else None
        self.titleChanged.emit(f"Library · {e['name']}" if e and self.page == "entities" else "Library")

    def go(self, page: str, refresh: bool = True) -> None:
        """Cambia de página. `refresh=False` = solo la enseña (quien llama la rellena: `show_entity`)."""
        self.page = page
        self.seg.setExclusive(page != "models")
        for k, b in self.nav_btn.items():
            b.setChecked(k == page)
        self.seg.setExclusive(True)
        self.center.setCurrentIndex([k for k, _, _ in PAGES].index(page))
        if getattr(self, "cloud", None) is not None:
            self.cloud.page_changed(page)
        if not refresh:
            return
        if page == "entities":
            self.tree.fill(self.board.ref)
            self.panel.set_context(self.board.ref)
        else:
            self.panel.set_context(None)
        {"entities": self.refresh_board, "explore": self.refresh_results, "pending": self.refresh_pending,
         "models": self.models_page.scan}[page]()
        self.refresh_stats()
        self._title()

    def show_entity(self, ref: str, area: str | None = None) -> None:
        self.go("entities", refresh=False)       # sin rehacer antes la entidad que había
        with self.cat.memo():
            self.board.set_entity(ref, area)
            self.tree.fill(ref)
        self.refresh_stats()
        self._title()

    def refresh_entities(self, select: str | None = None) -> None:
        if not self._closed:
            self.tree.fill(select or self.board.ref)

    def new_entity(self) -> None:
        d = NewEntityDialog(self.cat, self)
        if d.exec():
            vals = d.values()
            try:
                e = self.cat.create_entity(vals["type"], vals["name"], vals["description"], data=vals["data"])
            except C.CatalogError as exc:
                self.info(claro(exc))
                return
            self.show_entity(e["ref"])

    # ---------------------------------------------------------- explorar
    def _build_explore(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(20, 18, 20, 12)
        v.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(_label("Explorar", "h1"))
        head.addStretch(1)
        add = QPushButton("Añadir")
        add.setObjectName("ghost")
        add.setIcon(IC.icon("plus", 16))
        menu = QMenu(add)
        for text, fn in (("Una carpeta…", self.add_folder), ("Archivos sueltos…", self.add_files),
                         ("Escanear un objeto…", self.scan),
                         ("Leer la biblioteca de Flow", self.sync_flow), ("Volver a leer los espacios",
                                                                        self.reload_workspaces),
                         ("Buscar duplicados", self.find_dupes)):
            menu.addAction(text, fn)
        add.setMenu(menu)
        head.addWidget(add)
        v.addLayout(head)
        v.addWidget(_label("Busca por texto, tipo y relaciones: «fotos de este club y de esta temporada». Library "
                           "solo guarda dónde está cada archivo: no copia, no mueve ni borra nada.", "muted", True))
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
        self.client_sel = QCheckBox("Seleccionadas por el cliente")
        self.client_sel.setToolTip("Las fotos que el cliente eligió en sus comentarios y tú confirmaste en la "
                                   "bandeja. En Drive el cliente no elige: comenta, y lo confirmas tú.")
        rel.addWidget(self.sugg)
        rel.addWidget(self.publ)
        rel.addWidget(self.client_sel)
        v.addLayout(rel)
        self.count = _label("", "meta")
        v.addWidget(self.count)
        self.results = AssetGrid(self)
        self.explore_v = v                           # `library_cloud_ui` pone ahí los filtros y las barras
        self.results.picked.connect(lambda aid: self.pick_asset(aid))
        self.grids.append(self.results)
        v.addWidget(self.results, 1)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(220)
        self._debounce.timeout.connect(self.refresh_results)
        self.q.textChanged.connect(lambda _: self._debounce.start())
        for c in (self.kind, self.sort):
            c.currentIndexChanged.connect(lambda _: self.refresh_results())
        for c in (self.sugg, self.publ, self.client_sel):
            c.toggled.connect(lambda _: self.refresh_results())
        return w

    def add_related(self) -> None:
        d = EntityPicker(self.cat, parent=self)
        if d.exec() and d.ref() and d.ref() not in self.related:
            self.related.append(d.ref())
            self._fill_related()
            self.refresh_results()

    def _fill_related(self) -> None:
        _clear(self.rel_box)
        for ref in self.related:
            e = self.cat.entity(ref)
            b = QPushButton(f"{e['name'] if e else ref}  ×")
            b.setObjectName("chipAccent")
            b.clicked.connect(lambda _=False, r=ref: (self.related.remove(r), self._fill_related(),
                                                      self.refresh_results()))
            self.rel_box.addWidget(b)

    def _search_kw(self) -> dict:
        t = self.kind.currentData()
        return dict(text=self.q.text(), types=[t] if t else (), related=list(self.related),
                    include_suggested=self.sugg.isChecked(), publishable=self.publ.isChecked(),
                    sort=self.sort.currentData(), limit=2000, client_selected=self.client_sel.isChecked())

    def refresh_results(self) -> None:
        """Explorar: la búsqueda va en un hilo (`SearchThread`), primero una página y luego el resto; una búsqueda
        nueva corta la anterior. Lo elegido y el sitio de la lista se conservan. Las pruebas buscan sin hilo."""
        if self._closed:
            return
        kw = self._search_kw()
        if self.sync_refresh:
            self._show_results(self.cat.find(**kw), True, True)
            return
        self._search_gen = getattr(self, "_search_gen", 0) + 1
        old = getattr(self, "_search", None)
        if old is not None:
            old.cancel()
            self._searches_old = [t for t in getattr(self, "_searches_old", []) if t.isRunning()] + [old]
        th = SearchThread(self.cat, self._search_gen, kw)
        th.page.connect(self._search_page)
        self._search = th
        th.start()

    def searching(self) -> bool:
        th = getattr(self, "_search", None)
        return th is not None and th.isRunning()

    def _search_page(self, gen: int, rows: list, last: bool) -> None:
        if self._closed or gen != getattr(self, "_search_gen", 0):
            return                                   # de una búsqueda que ya se sustituyó
        first = not getattr(self, "_search_got", None) or self._search_got[0] != gen
        if first:
            self._search_got = (gen, list(rows))
        else:
            self._search_got[1].extend(rows)
        self._show_results(rows, first, last)

    def _show_results(self, rows: list, first: bool, last: bool) -> None:
        g = self.results
        keep = self.panel.aid
        if first:
            scroll = g.verticalScrollBar().value()
            g.fill(rows)
        else:
            scroll = None
            g.append(rows)
        if keep and keep in g._items and not g.currentItem():
            g.blockSignals(True)
            g.setCurrentItem(g._items[keep])         # lo elegido sigue elegido (sin volver a cargar la ficha)
            g.blockSignals(False)
        if scroll is not None:
            QTimer.singleShot(0, lambda v=scroll: _alive(g) and g.verticalScrollBar().setValue(v))
        if not last:
            self.count.setText(f"{g.count()} archivos…")
            return
        n = g.count()
        self.count.setText(f"{n} archivos" + (" (los primeros 2000)" if n == 2000 else ""))
        if getattr(self, "cloud", None) is not None:
            allrows = self._search_got[1] if not self.sync_refresh else rows
            self.cloud.results_filled(allrows)       # el estado de cada ficha, en un hilo
        self.refresh_stats()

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
        self.plist.currentItemChanged.connect(
            lambda it, _p: it and it.data(Qt.UserRole + 1) and self.pick_asset(it.data(Qt.UserRole + 1)))
        v.addWidget(self.plist, 1)
        row = QHBoxLayout()
        row.addWidget(_button("Confirmar las elegidas", "ghost", lambda: self._decide(True), "check"))
        row.addWidget(_button("No es", "ghost", lambda: self._decide(False), "x"))
        row.addStretch(1)
        row.addWidget(_button("Proponer por el nombre", "ghost", self.propose_names, "wand"))
        b = _button("Proponer por carpeta y fecha", "ghost", self.propose_neighbors, "wand")
        b.setToolTip("Lo que ya confirmaste enseña lo que falta: los demás archivos de esa carpeta o de ese día "
                     "(y de la misma escena) se proponen. Nada cuenta hasta que lo confirmes.")
        row.addWidget(b)
        v.addLayout(row)
        return w

    def refresh_pending(self) -> None:
        if self._closed:
            return
        self.plist.clear()
        from library import moves as MV
        for p in MV.proposals(self.cfg):                   # sesiones de Events que puede que se hayan movido
            it = QListWidgetItem(f"¿La sesión «{os.path.basename(p['old'])}» está ahora en {p['new']}?   ·   "
                                 f"{p['photos']} fotos iguales\n{p['why']} Si dices que sí, lo hecho a mano pasa "
                                 f"a la nueva; si no, son dos sesiones distintas.")
            it.setData(Qt.UserRole + 2, p["id"])
            self.plist.addItem(it)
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
        from library import moves as MV
        moved = False
        for it in self.plist.selectedItems():
            pid = it.data(Qt.UserRole + 2)
            if pid:
                try:
                    if yes:
                        MV.accept(self.cat, self.cfg, pid)
                        moved = True
                    else:
                        MV.reject(self.cfg, pid)
                except KeyError:
                    pass
                continue
            rid = it.data(Qt.UserRole)
            if rid:
                (self.cat.confirm if yes else self.cat.reject)(rid)
        if moved:
            self.cat.refresh()
            self.refresh_entities()
        self.refresh_pending()

    def propose_names(self) -> None:
        n = 0
        for a in self.cat.find():
            n += len(self.cat.suggest_from_names(a["id"]))
        self.refresh_pending()
        self.info(f"{n} propuestas nuevas. Ninguna cuenta hasta que la confirmes.")

    def propose_neighbors(self) -> None:
        from library import suggest as LSG
        n = len(LSG.suggest(self.cat))
        self.refresh_pending()
        self.info(f"{n} propuestas nuevas por carpeta, fecha y escena. Ninguna cuenta hasta que la confirmes."
                  if n else "Nada que proponer: confirma antes algunos archivos de la carpeta o del día.")

    # ---------------------------------------------------------- añadir
    def add_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Añadir una carpeta a Library")
        if d:
            n = self.cat.index_folder(d)
            from library import modules as LM
            ses = LM.add_sessions_under(self.cfg, d)      # sus sesiones de Events, con lo decidido en la revisión
            if ses:
                self.cat.refresh()
                self.refresh_entities()
            extra = f" y {len(ses)} sesiones de Events" if len(ses) > 1 else (" y su sesión de Events" if ses else "")
            self.info(f"{n} archivos en Library (por referencia){extra}.")
            self.refresh_results()

    def add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Añadir archivos a Library")
        for p in paths:
            self.cat.add_asset(p)
        if paths:
            self.info(f"{len(paths)} archivos en Library.")
            self.refresh_results()

    def scan(self) -> None:
        import scan_ui
        scan_ui.open_scan(self.shell or self.window())

    def sync_flow(self) -> None:
        n = self.cat.sync_flow_library(os.path.join(self.cfg, "flow", "biblioteca.json"))
        self.info(f"{n} recursos leídos de la biblioteca de Flow.")
        self.refresh_stats()

    REFRESH_EVERY = 60                               # s: al volver a la pantalla, si hace más, se pone al día

    def reload_workspaces(self) -> None:
        """Pone LIBRARY al día con los módulos y workspaces, en un hilo (`sync_refresh` = aquí mismo)."""
        if self._closed:
            return
        if self.sync_refresh:
            self._refreshed(self.cat.refresh())
            return
        if self._refresher is not None and self._refresher.isRunning():
            self._refresh_again = True               # algo cambió mientras leía: otra vuelta al acabar
            return
        self.stats.setText("Poniendo Library al día…")
        self._refresher = RefreshThread(self.cat)
        self._refresher.done.connect(self._refreshed)
        self._refresher.start()

    def _refreshed(self, errors: list) -> None:
        if self._closed:
            return
        self._refreshed_at = time.time()
        self.refresh_stats()
        if errors:
            self.stats.setText("No se pudo leer: " + "; ".join(errors))
        self.tree.fill(self.board.ref)
        if self.board.ref and self.cat.entity(self.board.ref):
            self.board.refresh()
        if self.page == "explore":
            self.refresh_results()
        elif self.page == "pending":
            self.refresh_pending()
        if self._refresh_again:
            self._refresh_again = False
            QTimer.singleShot(0, self.reload_workspaces)
        else:
            self.index_content()

    def index_content(self) -> None:
        """Lee en un hilo el EXIF y lo que sale en las fotos que faltan (`library.content`), para buscar por ello."""
        if self._closed or self.sync_refresh or (self._content is not None and self._content.isRunning()):
            return
        self._content = ContentThread(self.cat, self.cfg)
        self._content.paused = self.searching        # mientras se busca, no escribe
        self._content.done.connect(self._content_done)
        self._content.start()

    def _content_done(self, n: int) -> None:
        if self._closed or not n:
            return
        if self.page == "explore":
            self.refresh_results()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self._refreshed_at and time.time() - self._refreshed_at > self.REFRESH_EVERY:
            self.reload_workspaces()

    def find_dupes(self) -> None:
        groups = self.cat.duplicates()
        if not groups:
            self.info("No hay archivos repetidos.")
            return
        lines = [" = ".join(a["name"] for a in self.cat.assets(g)) for g in groups[:20]]
        self.info(f"{len(groups)} grupos de archivos iguales:\n" + "\n".join(lines))

    def refresh_stats(self) -> None:
        if self._closed:
            return
        n = len(self.cat.pending())
        self.pend_card.setText(f"{n} por decidir: lo que parece de alguna entidad" if n else "Nada por decidir")
        self.pend_card.setVisible(bool(n))
        self.stats.setText(f"{self.cat.count_assets()} archivos · {len(self.cat.entities())} entidades")


class LibraryWindow(QDialog):
    """La pantalla en una ventana aparte, mientras el Shell no la tenga en su zona de trabajo."""

    def __init__(self, cfg_dir: str, host=None, catalog: C.Catalog | None = None, parent=None):
        super().__init__(parent, Qt.Window)
        self.setWindowTitle("Library · PhootFlow")
        self.setModal(False)
        self.resize(1360, 820)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.screen = LibraryScreen(cfg_dir, host, catalog, self)
        self.screen.titleChanged.connect(lambda t: self.setWindowTitle(f"{t} · PhootFlow"))
        lay.addWidget(self.screen)

    def shutdown(self) -> None:
        self.screen.shutdown()


def _cover(pm: QPixmap, size: QSize) -> QPixmap:
    """La miniatura llenando el hueco (recortada al centro), como en las tarjetas del tablero."""
    s = pm.scaled(size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x, y = max(0, (s.width() - size.width()) // 2), max(0, (s.height() - size.height()) // 2)
    return s.copy(x, y, size.width(), size.height())


def _due(v) -> str:
    if isinstance(v, (int, float)):
        return time.strftime("%d/%m", time.localtime(v))
    s = str(v)
    return f"{s[8:10]}/{s[5:7]}" if len(s) >= 10 and s[4] == "-" else s


def _alive(w) -> bool:
    try:
        w.objectName()
        return True
    except RuntimeError:
        return False
