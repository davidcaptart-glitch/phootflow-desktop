"""REFERENCIAS DE APOYO · interfaz (maquetas aprobadas de la página «Referencias»: RefPanel, RefFlotante, RefBuscar).

- `ReferencesPanel(cfg, proyecto)` — el panel: cabecera «Referencias · N», buscar, «Añadir ▾» (Archivo… Ctrl+Mayús+R,
  Pegar Ctrl+V, arrastrar, Desde una URL…, De otros proyectos…), Lista ↔ Tablero (R-6, mismos datos), ficha de la
  elegida («Solo referencia», origen URL y autor, nota, etiquetas, paleta con cuentagotas, Parecidas, Flotante,
  Calco, Quitar) y estado vacío que dice qué hacer. Señales: `colorPicked(hex)` (paleta y cuentagotas sobre la
  imagen), `calcoRequested(ruta, id)` (Vector y Graphics lo ponen bajo el lienzo), `changed`.
  Se pliega con `fold_panel.Fold` (módulo, «refs», el panel): lo engancha cada distribución.
- `FloatWindow` — ventana flotante siempre encima (también sobre otros programas), opacidad, ‹ › y Alt = el clic
  la atraviesa (`Qt.WindowTransparentForInput` mientras se mantiene Alt).
- `FromOthersDialog` — «De otros proyectos…»: etiquetas, color, proyecto, buscar; lo elegido se **enlaza**.
- `ask_place(parent, tablero, ficha)` — «Esto es una referencia, no parte del diseño»: calco / es mía / no ponerla
  (R-5). `share_notice(parent, n)` — «N referencias del proyecto no se compartirán».

Diálogos por `_ask_text`, `_info`, `_choose_files` y `_confirm` (sustituibles en pruebas). Sin colores sueltos:
los de theme.py.
"""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QGuiApplication, QIcon, QImage, QImageReader, QKeySequence, QPainter,
                           QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QDialog, QFileDialog,
                               QFrame, QGraphicsItem, QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene,
                               QGraphicsTextItem, QGraphicsView, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QSlider, QStackedWidget, QVBoxLayout, QWidget)

import icons as I
import shell_inside_old as OLD
import theme as T
from references import fetch as RF
from references import model as RM
from textos import claro

try:
    from settings_link import tr
except Exception:  # noqa: BLE001
    def tr(t):
        return t

THUMB = 96
LABEL_COLORS = {"red": T.DANGER, "orange": "#e07a3c", "yellow": T.WARN, "green": T.OK, "blue": "#4b8bf5",
                "purple": T.VIOLET_LIGHT, "gray": T.MUTED}
LABEL_NAMES = {"": "Sin color", "red": "Rojo", "orange": "Naranja", "yellow": "Amarillo", "green": "Verde",
               "blue": "Azul", "purple": "Morado", "gray": "Gris"}
FILE_FILTER = "Imágenes (*.jpg *.jpeg *.png *.gif *.webp *.bmp *.tif *.tiff *.avif *.heic *.heif)"


# ---------------------------------------------------------------------- diálogos sustituibles
def _ask_text(parent, title: str, label: str, text: str = "") -> str | None:
    s, ok = QInputDialog.getText(parent, title, label, QLineEdit.Normal, text)
    return s if ok else None


def _info(parent, title: str, text: str) -> None:
    QMessageBox.information(parent, title, text)


def _confirm(parent, title: str, text: str) -> bool:
    return QMessageBox.question(parent, title, text) == QMessageBox.Yes


def _choose_files(parent) -> list[str]:
    files, _ = QFileDialog.getOpenFileNames(parent, tr("Añadir referencias"), "", tr(FILE_FILTER))
    return files


# ---------------------------------------------------------------------- miniaturas
_THUMBS: dict = {}


def thumb(path: str, side: int = THUMB) -> QPixmap:
    try:
        st = os.stat(path)
        key = (path, side, st.st_mtime, st.st_size)
    except OSError:
        return QPixmap()
    pm = _THUMBS.get(key)
    if pm is None:
        r = QImageReader(path)
        r.setAutoTransform(True)
        s = r.size()
        if s.isValid() and max(s.width(), s.height()) > side * 2:
            k = side * 2 / max(s.width(), s.height())
            r.setScaledSize(QSize(max(1, int(s.width() * k)), max(1, int(s.height() * k))))
        img = r.read()
        pm = QPixmap.fromImage(img) if not img.isNull() else QPixmap()
        if len(_THUMBS) > 600:
            _THUMBS.clear()
        _THUMBS[key] = pm
    return pm


def item_pixmap(board: RM.Board, it: dict, side: int = THUMB) -> QPixmap:
    if it["kind"] == "image":
        pm = thumb(board.path_of(it), side)
        if not pm.isNull():
            return pm.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    pm = QPixmap(side, side)
    pm.fill(QColor(it.get("color") or T.SURFACE_2))
    if it["kind"] != "color":
        p = QPainter(pm)
        p.setPen(QColor(T.MUTED))
        txt = it.get("text") or tr("Falta la imagen")
        p.drawText(QRectF(6, 6, side - 12, side - 12), Qt.TextWordWrap | Qt.AlignCenter, txt[:80])
        p.end()
    return pm


def _btn(text: str, name: str = "ghost", tip: str = "", fn=None, icon: str | None = None) -> QPushButton:
    b = QPushButton(tr(text))
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tr(tip))
    if icon:
        b.setIcon(I.icon(icon, 14))
    if fn:
        b.clicked.connect(lambda *_: fn())
    return b


def _label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(tr(text))
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def image_to_png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)


# ---------------------------------------------------------------------- imagen con cuentagotas
class PickImage(QLabel):
    """La imagen de la ficha: clic = cuentagotas (el color del píxel)."""
    picked = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumHeight(120)
        self.setCursor(Qt.CrossCursor)
        self.setToolTip(tr("Clic = cuentagotas: toma el color"))
        self._img = QImage()

    def set_image(self, pm: QPixmap) -> None:
        self._img = pm.toImage()
        self.setPixmap(pm)

    def mousePressEvent(self, e):
        pm = self.pixmap()
        if pm is None or pm.isNull() or self._img.isNull():
            return
        off_x = (self.width() - pm.width()) / 2
        off_y = (self.height() - pm.height()) / 2
        x, y = int(e.position().x() - off_x), int(e.position().y() - off_y)
        if 0 <= x < self._img.width() and 0 <= y < self._img.height():
            self.picked.emit(QColor(self._img.pixel(x, y)).name())


# ---------------------------------------------------------------------- tablero libre (R-6)
class _BoardItem:
    def __init_board__(self, panel, rid):
        self.panel, self.rid = panel, rid
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable)
        self.setCursor(Qt.OpenHandCursor)

    def _release(self):
        p = self.pos()
        self.panel._moved(self.rid, p.x(), p.y())


class _ImageItem(QGraphicsPixmapItem, _BoardItem):
    def __init__(self, panel, rid, pm):
        super().__init__(pm)
        self.__init_board__(panel, rid)
        self.setTransformationMode(Qt.SmoothTransformation)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self._release()

    def mouseDoubleClickEvent(self, e):
        self.panel.open_float(self.rid)


class _RectItem(QGraphicsRectItem, _BoardItem):
    def __init__(self, panel, rid, w, h, fill, text=""):
        super().__init__(0, 0, w, h)
        self.__init_board__(panel, rid)
        self.setBrush(QBrush(QColor(fill)))
        self.setPen(QPen(QColor(T.LINE), 1))
        if text:
            t = QGraphicsTextItem(text, self)
            t.setDefaultTextColor(QColor(T.TEXT))
            t.setTextWidth(w - 16)
            t.setPos(8, 8)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self._release()


class BoardView(QGraphicsView):
    """Vista «Tablero»: las referencias libres, con notas y colores. Arrastrar = colocar; doble clic = flotante."""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setBackgroundBrush(QColor(T.PASTEBOARD))
        self.setFrameShape(QFrame.NoFrame)
        self.items_by_id: dict[str, QGraphicsItem] = {}
        self._fitted = False
        self.scene().selectionChanged.connect(self._sel)

    def fill(self, board: RM.Board, items: list[dict]) -> None:
        sc = self.scene()
        sc.blockSignals(True)
        sc.clear()
        self.items_by_id = {}
        for it in sorted(items, key=lambda i: i["pos"]["z"]):
            pos = it["pos"]
            if it["kind"] == "image":
                pm = thumb(board.path_of(it), 512)
                if pm.isNull():
                    g = _RectItem(self.panel, it["id"], pos["w"], pos["w"] * 0.7, T.SURFACE_2,
                                  tr("Falta la imagen"))
                else:
                    g = _ImageItem(self.panel, it["id"], pm.scaledToWidth(max(40, int(pos["w"])),
                                                                          Qt.SmoothTransformation))
            elif it["kind"] == "color":
                g = _RectItem(self.panel, it["id"], 90, 90, it["color"], it["color"])
            else:
                g = _RectItem(self.panel, it["id"], pos["w"], 120, T.SURFACE_3, it.get("text", ""))
            g.setPos(pos["x"], pos["y"])
            g.setZValue(pos["z"])
            g.setRotation(pos.get("rot", 0))
            sc.addItem(g)
            self.items_by_id[it["id"]] = g
        sc.blockSignals(False)
        box = sc.itemsBoundingRect()
        sc.setSceneRect(box.adjusted(-200, -200, 400, 400))
        self._box = box
        if items and not self._fitted:
            self.fit()

    def fit(self) -> None:
        """Todo el tablero a la vista (sin ampliar por encima de 1:1) hasta que el usuario haga zoom."""
        box = getattr(self, "_box", None)
        if box is None or box.width() <= 0:
            return
        self.resetTransform()
        self.fitInView(box.adjusted(-20, -20, 20, 20), Qt.KeepAspectRatio)
        if self.transform().m11() > 1:
            self.resetTransform()
        self.centerOn(box.center())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self._fitted:
            self.fit()

    def select(self, rid: str | None) -> None:
        sc = self.scene()
        sc.blockSignals(True)
        sc.clearSelection()
        g = self.items_by_id.get(rid or "")
        if g:
            g.setSelected(True)
        sc.blockSignals(False)

    def _sel(self):
        sel = self.scene().selectedItems()
        rid = next((rid for rid, g in self.items_by_id.items() if g in sel), None)
        if rid:
            self.panel.select(rid, from_board=True)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self._fitted = True
            k = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.scale(k, k)
        else:
            super().wheelEvent(e)


# ---------------------------------------------------------------------- panel
class ReferencesPanel(QWidget):
    """El panel de referencias de un proyecto (ver el docstring del módulo)."""
    colorPicked = Signal(str)
    calcoRequested = Signal(str, str)
    changed = Signal()
    busy = Signal(bool)

    def __init__(self, cfg_dir: str, project: str | None = None, parent=None, module: str = ""):
        super().__init__(parent)
        self.setObjectName("refsPanel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#refsPanel {{ background: {T.SURFACE}; }}")
        self.cfg = cfg_dir
        self.module = module
        import references_actions as RA         # Ctrl+K y recetas: `references.*` sobre el panel a la vista
        RA.track(self)
        self.board = RM.Board.open(project, cfg_dir)
        self.current: str | None = None
        self.similar_to: str | None = None
        self.float_win: FloatWindow | None = None
        self.setAcceptDrops(True)
        self._bg_done = []
        self._build()
        self._shortcuts()
        self.refresh()
        OLD.wear(self)

    # ------------------------------------------------------------------ construcción
    def _build(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(8)
        head = QHBoxLayout()
        self.title = _label("Referencias", "cardTitle")
        self.count = _label("", "muted")
        head.addWidget(self.title)
        head.addWidget(self.count)
        head.addStretch(1)
        self.head_slot = head                 # Fold.header() se puede poner aquí (Fijar ‹)
        v.addLayout(head)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Buscar…"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda *_: self.refresh())
        row.addWidget(self.search, 1)
        self.add_btn = _btn("Añadir", "primary", "Archivo, pegar, arrastrar, una URL o de otros proyectos")
        self.add_btn.setMenu(self._add_menu())
        row.addWidget(self.add_btn)
        v.addLayout(row)
        seg = QWidget()
        seg.setObjectName("segBar")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(2, 2, 2, 2)
        sl.setSpacing(2)
        self.view_group = QButtonGroup(self)
        self.view_btn = {}
        for key, name in (("list", "Lista"), ("board", "Tablero")):
            b = QPushButton(tr(name))
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.set_view(k))
            self.view_group.addButton(b)
            self.view_btn[key] = b
            sl.addWidget(b)
        sl.addStretch(1)
        self.sim_bar = QWidget()
        sb = QHBoxLayout(self.sim_bar)
        sb.setContentsMargins(0, 0, 0, 0)
        self.sim_label = _label("", "muted")
        sb.addWidget(self.sim_label, 1)
        sb.addWidget(_btn("Ver todas", "ghost", fn=self.clear_similar))
        self.sim_bar.hide()
        v.addWidget(seg)
        v.addWidget(self.sim_bar)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._rolling(self._build_empty()))
        self.list = QListWidget()
        self.list.setObjectName("refsList")
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(THUMB, THUMB))
        self.list.setGridSize(QSize(THUMB + 12, THUMB + 12))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.currentItemChanged.connect(lambda cur, _p: cur and self.select(cur.data(Qt.UserRole)))
        self.list.itemDoubleClicked.connect(lambda it: self.open_float(it.data(Qt.UserRole)))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context)
        self.stack.addWidget(self.list)
        self.boardview = BoardView(self)
        self.stack.addWidget(self.boardview)
        v.addWidget(self.stack, 1)
        self.detail = self._build_detail()
        v.addWidget(self.detail)

    def _add_menu(self) -> QMenu:
        m = QMenu(self)
        a = m.addAction(I.icon("folder", 14), tr("Archivo…"), self.add_from_files)
        a.setShortcut(QKeySequence("Ctrl+Shift+R"))
        a = m.addAction(I.icon("paste", 14), tr("Pegar"), self.paste)
        a.setShortcut(QKeySequence.Paste)
        a = m.addAction(tr("Arrastrar aquí"))
        a.setEnabled(False)
        m.addAction(I.icon("open", 14), tr("Desde una URL…"), self.add_from_url)
        m.addAction(I.icon("library", 14), tr("De otros proyectos…"), self.add_from_others)
        m.addSeparator()
        m.addAction(I.icon("text", 14), tr("Nota"), self.add_note)
        m.addAction(I.icon("palette", 14), tr("Color"), self.add_color)
        return m

    @staticmethod
    def _rolling(w: QWidget) -> QScrollArea:
        """En un panel bajo se desplaza: sus frases se cortaban por arriba y por abajo."""
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setStyleSheet("QScrollArea { background: transparent; }")
        sc.viewport().setAutoFillBackground(False)
        w.setAutoFillBackground(False)
        sc.setWidget(w)
        w.setAutoFillBackground(False)
        return sc

    def _build_empty(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)
        v.addStretch(1)
        h = _label("Suelta aquí imágenes de apoyo", "h1", True)
        h.setAlignment(Qt.AlignCenter)
        v.addWidget(h)
        t = _label("o pégalas con Ctrl+V. Son para mirar mientras trabajas: no entran en el diseño ni se exportan.",
                   "muted", True)
        t.setAlignment(Qt.AlignCenter)
        v.addWidget(t)
        self._long = []
        for text, fn in (("Archivo… (Ctrl+Mayús+R)", self.add_from_files),
                         ("Desde una URL (se guarda el origen)", self.add_from_url),
                         ("De otros proyectos… (las de LIBRARY)", self.add_from_others)):
            b = _btn(text, "ghost", fn=fn)
            v.addWidget(b)
            self._long.append((b, text))
        main = _btn("Añadir referencias", "primary")
        main.setMenu(self._add_menu())
        v.addWidget(main)
        ai = _label("La IA local saca paleta, etiquetas y parecidas, sin enviar nada.", "faint", True)
        ai.setAlignment(Qt.AlignCenter)
        v.addWidget(ai)
        v.addStretch(2)
        return w

    def retone(self, tone: str) -> None:
        """Con la letra nueva, lo del paréntesis no cabía: pasa a la ayuda del botón."""
        for b, text in self._long:
            b.setText(text.partition(" (")[0] if tone else text)
            b.setToolTip(text if tone else "")

    def _build_detail(self) -> QWidget:
        box = QFrame()
        box.setObjectName("card")
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(6)
        self.preview = PickImage()
        self.preview.picked.connect(self._picked)
        v.addWidget(self.preview)
        r = QHBoxLayout()
        self.ref_chip = QPushButton(tr("Solo referencia"))
        self.ref_chip.setObjectName("chip")
        self.ref_chip.setCheckable(True)
        self.ref_chip.setCursor(Qt.PointingHandCursor)
        self.ref_chip.clicked.connect(self._toggle_ref)
        r.addWidget(self.ref_chip)
        self.ref_note = _label("No se exporta ni se comparte", "muted")
        r.addWidget(self.ref_note, 1)
        v.addLayout(r)
        self.status_lab = _label("", "warn", True)
        v.addWidget(self.status_lab)
        v.addWidget(_label("Origen", "faint"))
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("https://…")
        self.author_edit = QLineEdit()
        self.author_edit.setPlaceholderText(tr("Autor"))
        for e in (self.url_edit, self.author_edit):
            e.editingFinished.connect(self._save_source)
        o = QHBoxLayout()
        o.addWidget(self.url_edit, 2)
        o.addWidget(self.author_edit, 1)
        v.addLayout(o)
        v.addWidget(_label("Nota", "faint"))
        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(56)
        self._notes_timer = QTimer(self)
        self._notes_timer.setSingleShot(True)
        self._notes_timer.setInterval(600)
        self._notes_timer.timeout.connect(self._save_notes)
        self.notes.textChanged.connect(self._notes_timer.start)
        v.addWidget(self.notes)
        v.addWidget(_label("Etiquetas", "faint"))
        import ui as U
        self.tags_box = QWidget()
        self.tags_flow = U.FlowLayout(self.tags_box, 4)
        v.addWidget(self.tags_box)
        self.tag_edit = QLineEdit()
        self.tag_edit.setPlaceholderText(tr("+ etiqueta"))
        self.tag_edit.returnPressed.connect(self._add_tag)
        v.addWidget(self.tag_edit)
        pr = QHBoxLayout()
        pr.addWidget(_label("Paleta · IA local", "faint"))
        pr.addStretch(1)
        self.label_btn = _btn("Color", "chip", "Color de etiqueta")
        lm = QMenu(self.label_btn)
        for k, name in LABEL_NAMES.items():
            lm.addAction(tr(name), lambda k=k: self._set_label(k))
        self.label_btn.setMenu(lm)
        pr.addWidget(self.label_btn)
        v.addLayout(pr)
        self.pal_box = QWidget()
        self.pal_lay = QHBoxLayout(self.pal_box)
        self.pal_lay.setContentsMargins(0, 0, 0, 0)
        self.pal_lay.setSpacing(4)
        v.addWidget(self.pal_box)
        acts = QHBoxLayout()
        acts.addWidget(_btn("Parecidas", "ghost", "Las de este tablero con paleta o contenido parecido",
                            lambda: self.show_similar(self.current)))
        acts.addWidget(_btn("Flotante", "ghost", "Ventana siempre encima, con opacidad",
                            lambda: self.open_float(self.current)))
        self.calco_btn = _btn("Calco", "ghost", "Debajo del lienzo, semitransparente y fuera del diseño",
                              lambda: self.request_calco(self.current))
        acts.addWidget(self.calco_btn)
        acts.addStretch(1)
        acts.addWidget(_btn("", "iconBtn", "Quitar del tablero", lambda: self.remove(self.current), "trash"))
        v.addLayout(acts)
        self.lib_note = _label("También en LIBRARY › Mis referencias", "faint")
        v.addWidget(self.lib_note)
        box.hide()
        return box

    def _shortcuts(self):
        for keys, fn in (("Ctrl+Shift+R", self.add_from_files), (QKeySequence.Paste, self.paste)):
            s = QShortcut(QKeySequence(keys), self)
            s.setContext(Qt.WidgetWithChildrenShortcut)
            s.activated.connect(fn)
        d = QShortcut(QKeySequence.Delete, self.list)
        d.setContext(Qt.WidgetShortcut)
        d.activated.connect(lambda: self.remove(self.current))

    # ------------------------------------------------------------------ proyecto y vista
    def set_project(self, project: str | None) -> None:
        """Cambia al tablero de otro proyecto (None = «Mis referencias»)."""
        root = RM.board_root(project, self.cfg)
        if os.path.normcase(root) == os.path.normcase(self.board.root):
            return
        self.board = RM.Board.open(project, self.cfg)
        self.current = None
        self.similar_to = None
        self.boardview._fitted = False
        if self.float_win:
            self.float_win.close()
        self.refresh()

    def set_view(self, view: str) -> None:
        self.board.set_view(view)
        self._save()
        self.refresh()

    def visible_items(self) -> list[dict]:
        if self.similar_to:
            return [it for it, _s in self.board.similar(self.similar_to, 60)]
        return self.board.find(self.search.text())

    def refresh(self) -> None:
        b = self.board
        n = len(b.items)
        self.count.setText(f"· {n}" + (tr(" · este proyecto") if b.project else ""))
        view = b.data.get("view", "list")
        self.view_btn[view].setChecked(True)
        items = self.visible_items()
        if not b.items:
            self.stack.setCurrentIndex(0)
        elif view == "board":
            self.stack.setCurrentIndex(2)
            self.boardview.fill(b, items)
        else:
            self.stack.setCurrentIndex(1)
            self.list.blockSignals(True)
            self.list.clear()
            for it in items:
                li = QListWidgetItem(QIcon(item_pixmap(b, it)), "")
                li.setData(Qt.UserRole, it["id"])
                li.setToolTip(it.get("title") or it.get("text") or "")
                self.list.addItem(li)
                if it["id"] == self.current:
                    self.list.setCurrentItem(li)
            self.list.blockSignals(False)
        if self.current and not any(i["id"] == self.current for i in b.items):
            self.current = None
        self._fill_detail()

    def select(self, rid: str | None, from_board: bool = False) -> None:
        self.current = rid
        if not from_board and self.stack.currentIndex() == 2:
            self.boardview.select(rid)
        self._fill_detail()
        if self.float_win and self.float_win.isVisible() and rid:
            self.float_win.show_id(rid)

    def item(self) -> dict | None:
        try:
            return self.board.get(self.current) if self.current else None
        except RM.RefError:
            return None

    def _fill_detail(self) -> None:
        it = self.item()
        self.detail.setVisible(it is not None)
        if it is None:
            return
        b = self.board
        self.preview.set_image(item_pixmap(b, it, 240))
        self.ref_chip.setChecked(it["ref_only"])
        self.ref_note.setText(tr("No se exporta ni se comparte") if it["ref_only"]
                              else tr("Es tuya: se puede usar en el diseño"))
        st = b.status(it)
        self.status_lab.setText({"missing": tr("No se encuentra el archivo enlazado."),
                                 "modified": tr("El archivo enlazado ha cambiado.")}.get(st, ""))
        self.status_lab.setVisible(st != "ok")
        for e, val in ((self.url_edit, it["source"]["url"]), (self.author_edit, it["source"]["author"])):
            e.blockSignals(True)
            e.setText(val)
            e.blockSignals(False)
        self.notes.blockSignals(True)
        self.notes.setPlainText(it.get("notes", ""))
        self.notes.blockSignals(False)
        while self.tags_flow.count():
            w = self.tags_flow.takeAt(0).widget()
            if w:
                w.deleteLater()
        for t in it["tags"] + [c for c in it["content"] if c not in it["tags"]]:
            own = t in it["tags"]
            b2 = QPushButton(t + (" ×" if own else ""))
            b2.setObjectName("chip")
            b2.setToolTip(tr("Quitar la etiqueta") if own else tr("Etiqueta de la IA local"))
            if own:
                b2.clicked.connect(lambda _=False, t=t: self._remove_tag(t))
            self.tags_flow.addWidget(b2)
        while self.pal_lay.count():
            w = self.pal_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        for c in it["palette"]:
            sw = QPushButton()
            sw.setFixedSize(26, 26)
            sw.setCursor(Qt.PointingHandCursor)
            sw.setToolTip(tr("Cuentagotas: ") + c)
            sw.setStyleSheet(f"QPushButton {{ background: {c}; border: 1px solid {T.LINE}; border-radius: 4px; }}")
            sw.clicked.connect(lambda _=False, c=c: self._picked(c))
            self.pal_lay.addWidget(sw)
        self.pal_lay.addStretch(1)
        lab = it.get("label") or ""
        self.label_btn.setText(tr(LABEL_NAMES.get(lab, "")))
        self.calco_btn.setEnabled(it["kind"] == "image")

    # ------------------------------------------------------------------ guardar y editar
    def _save(self) -> None:
        try:
            self.board.save()
        except OSError as e:
            _info(self, tr("Referencias"), tr("No se pudo guardar el tablero: ") + str(e))
        self.changed.emit()

    def _save_source(self) -> None:
        it = self.item()
        if not it:
            return
        try:
            self.board.set_source(it["id"], self.url_edit.text().strip(), self.author_edit.text().strip())
        except RF.FetchError as e:
            _info(self, tr("Origen"), str(e))
            return
        self._save()

    def _save_notes(self) -> None:
        it = self.item()
        if it and it.get("notes", "") != self.notes.toPlainText():
            self.board.update(it["id"], notes=self.notes.toPlainText())
            self._save()

    def _add_tag(self) -> None:
        it = self.item()
        t = self.tag_edit.text().strip()
        if it and t:
            self.board.update(it["id"], tags=it["tags"] + [t])
            self.tag_edit.clear()
            self._save()
            self._fill_detail()

    def _remove_tag(self, t: str) -> None:
        it = self.item()
        if it:
            self.board.update(it["id"], tags=[x for x in it["tags"] if x != t])
            self._save()
            self._fill_detail()

    def _set_label(self, k: str) -> None:
        it = self.item()
        if it:
            self.board.update(it["id"], label=k)
            self._save()
            self._fill_detail()

    def _toggle_ref(self) -> None:
        it = self.item()
        if not it:
            return
        if it["ref_only"]:
            if _confirm(self, tr("Es mía"), tr("¿Quitar la marca «Solo referencia»? Podrás usarla en el diseño y "
                                               "saldrá al exportar y compartir. Queda en su registro.")):
                self.board.mark_own(it["id"], doc=self.module)
        else:
            self.board.mark_reference(it["id"])
        self._save()
        self._fill_detail()

    def _moved(self, rid: str, x: float, y: float) -> None:
        try:
            self.board.update(rid, pos={"x": x, "y": y})
        except RM.RefError:
            return
        self._save()

    def _picked(self, color: str) -> None:
        QGuiApplication.clipboard().setText(color)
        self.colorPicked.emit(color)

    def _context(self, pos) -> None:
        li = self.list.itemAt(pos)
        if not li:
            return
        rid = li.data(Qt.UserRole)
        self.select(rid)
        m = QMenu(self)
        m.addAction(tr("Flotante"), lambda: self.open_float(rid))
        m.addAction(tr("Calco"), lambda: self.request_calco(rid))
        m.addAction(tr("Parecidas"), lambda: self.show_similar(rid))
        m.addSeparator()
        m.addAction(tr("Quitar del tablero"), lambda: self.remove(rid))
        m.exec(self.list.mapToGlobal(pos))

    # ------------------------------------------------------------------ añadir
    def _added(self, items: list[dict], errors: list[str] | None = None) -> None:
        if items:
            self._save()
            self.current = items[-1]["id"]
            self.refresh()
            self.tag_later()
        if errors:
            _info(self, tr("Referencias"), "\n".join(errors))

    def add_paths(self, paths) -> list[dict]:
        out, errs = [], []
        for p in paths:
            try:
                out.append(self.board.add_file(p))
            except (RM.RefError, OSError) as e:
                errs.append(f"{os.path.basename(p)}: {claro(e)}")
        self._added(out, errs)
        return out

    def add_from_files(self) -> None:
        files = _choose_files(self)
        if files:
            self.add_paths(files)

    def add_image(self, img: QImage, name: str = "pegada.png") -> dict | None:
        if img.isNull():
            return None
        it = self.board.add_bytes(image_to_png(img), name)
        self._added([it])
        return it

    def paste(self) -> None:
        md = QGuiApplication.clipboard().mimeData()
        if md is None or not self._from_mime(md):
            _info(self, tr("Referencias"), tr("No hay ninguna imagen ni enlace copiado. Copia una imagen y vuelve a pegar."))

    def _from_mime(self, md) -> bool:
        urls = [u for u in md.urls()] if md.hasUrls() else []
        local = [u.toLocalFile() for u in urls if u.isLocalFile()]
        remote = [u.toString() for u in urls if not u.isLocalFile() and u.scheme() in ("http", "https")]
        if local:
            self.add_paths(local)
            return True
        if md.hasImage():
            img = QImage(md.imageData())
            if not img.isNull():
                self.add_image(img)
                return True
        if not remote and md.hasText() and md.text().strip().lower().startswith(("http://", "https://")):
            remote = [md.text().strip()]
        if remote:
            self.download(remote[0])
            return True
        return False

    def add_from_url(self) -> None:
        url = _ask_text(self, tr("Desde una URL"), tr("Enlace de la imagen (se guarda el origen):"))
        if not url:
            return
        author = _ask_text(self, tr("Desde una URL"), tr("Autor (opcional):")) or ""
        self.download(url.strip(), author.strip())

    def download(self, url: str, author: str = "", sync: bool = False) -> None:
        """Descarga en un hilo (o en el acto con `sync`, para pruebas) y la añade copiada."""
        try:
            RF.check_url(url)
        except RF.FetchError as e:
            _info(self, tr("Desde una URL"), str(e))
            return

        def work():
            try:
                return RF.download(url)
            except RF.FetchError as e:
                return e

        def done(res):
            if isinstance(res, Exception):
                _info(self, tr("Desde una URL"), str(res))
                return
            data, kind, final = res
            it = self.board.add_bytes(data, os.path.basename(final.split("?")[0]),
                                      {"url": url, "site": RF.site_of(final), "author": author}, kind)
            self._added([it])

        if sync:
            done(work())
            return
        self.busy.emit(True)
        holder = {}

        def run():
            holder["r"] = work()
        th = threading.Thread(target=run, daemon=True, name="refs-url")
        th.start()
        timer = QTimer(self)

        def poll():
            if not th.is_alive():
                timer.stop()
                timer.deleteLater()
                self.busy.emit(False)
                done(holder.get("r"))
        timer.timeout.connect(poll)
        timer.start(100)

    def add_from_others(self) -> None:
        dlg = FromOthersDialog(self.cfg, exclude=self.board.root, parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        out = []
        for b, it in dlg.chosen():
            try:
                out.append(self.board.adopt(it, b))
            except (RM.RefError, OSError):
                pass
        self._added(out)

    def add_note(self) -> None:
        t = _ask_text(self, tr("Nota"), tr("Texto de la nota:"))
        if t:
            self._added([self.board.add_note(t)])

    def add_color(self) -> None:
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(T.ACCENT), self, tr("Color"))
        if c.isValid():
            self._added([self.board.add_color(c.name())])

    # ------------------------------------------------------------------ arrastrar
    def dragEnterEvent(self, e):
        md = e.mimeData()
        if md.hasUrls() or md.hasImage() or md.hasText():
            e.acceptProposedAction()

    def dropEvent(self, e):
        if self._from_mime(e.mimeData()):
            e.acceptProposedAction()

    # ------------------------------------------------------------------ quitar, parecidas, calco, flotante
    def remove(self, rid: str | None) -> None:
        if not rid:
            return
        self.board.remove(rid)
        self.current = None
        self._save()
        self.refresh()

    def show_similar(self, rid: str | None) -> None:
        it = self.item() if rid == self.current else None
        if not rid:
            return
        self.similar_to = rid
        name = (it or {}).get("title") or tr("la elegida")
        self.sim_label.setText(tr("Parecidas a ") + f"«{name}»")
        self.sim_bar.show()
        self.refresh()

    def clear_similar(self) -> None:
        self.similar_to = None
        self.sim_bar.hide()
        self.refresh()

    def request_calco(self, rid: str | None) -> None:
        it = self.item() if rid == self.current else None
        if rid and it is None:
            try:
                it = self.board.get(rid)
            except RM.RefError:
                it = None
        if it and it["kind"] == "image":
            self.calcoRequested.emit(self.board.path_of(it), it["id"])

    def open_float(self, rid: str | None) -> None:
        if not rid:
            return
        if self.float_win is None:
            self.float_win = FloatWindow(self)
        self.float_win.show_id(rid)
        self.float_win.show()
        self.float_win.raise_()

    # ------------------------------------------------------------------ IA local (R-4)
    def tag_later(self) -> None:
        """Etiquetas de contenido con CLIP local en un hilo, si el modelo ya está en el equipo (nunca descarga)."""
        if not any(it["kind"] == "image" and not it["content"] for it in self.board.items):
            return
        board = self.board

        def run():
            try:
                from library import content as CT
                tagger = CT.Tagger.for_cfg(self.cfg)
                if tagger is not None and board.tag(tagger):
                    board.save()
                    self._bg_done.append(board)
            except Exception:  # noqa: BLE001  (sin modelo u onnxruntime: sin etiquetas)
                pass
        threading.Thread(target=run, daemon=True, name="refs-tags").start()


# ---------------------------------------------------------------------- ventana flotante (R-2)
class FloatWindow(QWidget):
    """Siempre encima, con opacidad, ‹ › y Alt = el clic la atraviesa."""

    def __init__(self, panel: ReferencesPanel):
        super().__init__(None, Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        self.panel = self.dressed_by = panel
        self.rid: str | None = None
        self.setObjectName("refsFloat")
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setStyleSheet(f"QWidget#refsFloat {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; }}")
        self.resize(420, 360)
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 6, 8, 8)
        v.setSpacing(6)
        bar = QHBoxLayout()
        self.prev_btn = _btn("‹", "iconBtn", "Anterior", lambda: self.step(-1))
        self.next_btn = _btn("›", "iconBtn", "Siguiente", lambda: self.step(1))
        self.title = _label("", "muted")
        bar.addWidget(self.prev_btn)
        bar.addWidget(self.title, 1)
        bar.addWidget(self.next_btn)
        bar.addWidget(_btn("×", "iconBtn", "Cerrar", self.close))
        v.addLayout(bar)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setMinimumSize(120, 90)
        v.addWidget(self.image, 1)
        low = QHBoxLayout()
        low.addWidget(_label("Opacidad", "faint"))
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(15, 100)
        self.opacity.setValue(100)
        self.opacity.valueChanged.connect(self._opacity)
        low.addWidget(self.opacity, 1)
        self.op_label = _label("100 %", "muted")
        low.addWidget(self.op_label)
        v.addLayout(low)
        foot = QHBoxLayout()
        self.ref_label = _label("Solo referencia", "chipAccent")
        foot.addWidget(self.ref_label)
        foot.addStretch(1)
        foot.addWidget(_label("Clic a través: Alt", "faint"))
        v.addLayout(foot)
        self._drag = None
        self._through = False
        self._alt = QTimer(self)
        self._alt.setInterval(80)
        self._alt.timeout.connect(self._check_alt)
        OLD.wear(self)
        self._alt.start()

    def ids(self) -> list[str]:
        return [it["id"] for it in self.panel.board.items if it["kind"] == "image"]

    def show_id(self, rid: str) -> None:
        b = self.panel.board
        try:
            it = b.get(rid)
        except RM.RefError:
            return
        self.rid = rid
        ids = self.ids()
        n = ids.index(rid) + 1 if rid in ids else 0
        self.title.setText(tr("Referencia ") + f"{n} " + tr("de") + f" {len(ids)}")
        self._pm = thumb(b.path_of(it), 1024) if it["kind"] == "image" else item_pixmap(b, it, 400)
        self.ref_label.setVisible(it["ref_only"])
        self._fit()

    def _fit(self) -> None:
        pm = getattr(self, "_pm", None)
        if pm is not None and not pm.isNull():
            self.image.setPixmap(pm.scaled(self.image.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def step(self, d: int) -> None:
        ids = self.ids()
        if not ids:
            return
        i = ids.index(self.rid) if self.rid in ids else 0
        self.show_id(ids[(i + d) % len(ids)])

    def _opacity(self, v: int) -> None:
        self.setWindowOpacity(v / 100)
        self.op_label.setText(f"{v} %")

    def set_click_through(self, on: bool) -> None:
        if on == self._through:
            return
        self._through = on
        geo = self.geometry()
        self.setWindowFlag(Qt.WindowTransparentForInput, on)
        if self.isVisible() or on:
            self.setGeometry(geo)
            self.show()

    def _check_alt(self) -> None:
        if self.isVisible():
            alt = bool(QGuiApplication.queryKeyboardModifiers() & Qt.AltModifier)
            self.set_click_through(alt)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def closeEvent(self, e):
        self.set_click_through(False)
        super().closeEvent(e)


# ---------------------------------------------------------------------- «De otros proyectos…» (R-3)
class FromOthersDialog(QDialog):
    def __init__(self, cfg_dir: str, exclude: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Referencias de otros proyectos"))
        self.resize(820, 560)
        self.cfg = cfg_dir
        self.rows = RM.search_all(cfg_dir, exclude=exclude)
        h = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(_label("Etiquetas", "faint"))
        import ui as U
        tags = sorted({t for _b, it in self.rows for t in it["tags"] + it["content"]}, key=str.lower)
        self.tag_btn: dict[str, QPushButton] = {}
        tb = QWidget()
        fl = U.FlowLayout(tb, 4)
        for t in tags[:40]:
            b = QPushButton(t)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.toggled.connect(lambda *_: self.refresh())
            self.tag_btn[t] = b
            fl.addWidget(b)
        left.addWidget(tb)
        left.addWidget(_label("Color", "faint"))
        self.label_box = QWidget()
        ll = U.FlowLayout(self.label_box, 4)
        self.label_btn: dict[str, QPushButton] = {}
        for k, name in LABEL_NAMES.items():
            if not k:
                continue
            b = QPushButton(tr(name))
            b.setObjectName("chip")
            b.setCheckable(True)
            b.toggled.connect(lambda *_: self.refresh())
            self.label_btn[k] = b
            ll.addWidget(b)
        left.addWidget(self.label_box)
        left.addWidget(_label("Proyecto", "faint"))
        self.proj_box: dict[str, QCheckBox] = {}
        for name in sorted({b.name for b, _it in self.rows}, key=str.lower):
            c = QCheckBox(name)
            c.setChecked(True)
            c.toggled.connect(lambda *_: self.refresh())
            self.proj_box[name] = c
            left.addWidget(c)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(lw)
        sc.setFixedWidth(220)
        h.addWidget(sc)
        right = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("café, madera…"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda *_: self.refresh())
        right.addWidget(self.search)
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(120, 120))
        self.grid.setGridSize(QSize(136, 156))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setSelectionMode(QAbstractItemView.MultiSelection)
        self.grid.itemSelectionChanged.connect(self._count)
        right.addWidget(self.grid, 1)
        self.empty = _label("No hay referencias en otros proyectos todavía.", "empty", True)
        right.addWidget(self.empty)
        foot = QHBoxLayout()
        self.note = _label("", "muted", True)
        foot.addWidget(self.note, 1)
        foot.addWidget(_btn("Cancelar", "ghost", fn=self.reject))
        self.ok = _btn("Enlazar", "primary", fn=self.accept)
        foot.addWidget(self.ok)
        right.addLayout(foot)
        h.addLayout(right, 1)
        self.refresh()

    def filtered(self) -> list[tuple[RM.Board, dict]]:
        tags = {t.lower() for t, b in self.tag_btn.items() if b.isChecked()}
        labels = {k for k, b in self.label_btn.items() if b.isChecked()}
        projects = {n for n, c in self.proj_box.items() if c.isChecked()}
        text = RM._norm(self.search.text())
        out = []
        for b, it in self.rows:
            if b.name not in projects:
                continue
            if labels and it["label"] not in labels:
                continue
            have = {t.lower() for t in it["tags"] + it["content"]}
            if tags and not tags <= have:
                continue
            if text and text not in RM._norm(" ".join([it["title"], it["notes"], it.get("text", ""),
                                                        " ".join(it["tags"]), " ".join(it["content"])])):
                continue
            out.append((b, it))
        return out

    def refresh(self) -> None:
        self.grid.clear()
        self._rows = self.filtered()
        for i, (b, it) in enumerate(self._rows):
            li = QListWidgetItem(QIcon(item_pixmap(b, it, 120)), b.name)
            li.setData(Qt.UserRole, i)
            li.setToolTip(it.get("title") or "")
            self.grid.addItem(li)
        self.empty.setVisible(not self.rows)
        self._count()

    def _count(self) -> None:
        n = len(self.grid.selectedItems())
        self.ok.setText(tr("Enlazar") + (f" {n}" if n else ""))
        self.ok.setEnabled(n > 0)
        self.note.setText(f"{n} " + tr("elegidas · se enlazan desde LIBRARY (no se copian); la nota y las etiquetas "
                                       "son las mismas en todos los proyectos") if n else "")

    def chosen(self) -> list[tuple[RM.Board, dict]]:
        return [self._rows[li.data(Qt.UserRole)] for li in self.grid.selectedItems()]


# ---------------------------------------------------------------------- avisos (R-5)
class PlaceDialog(QDialog):
    def __init__(self, board: RM.Board, it: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Referencia"))
        self.choice = RM.NONE
        v = QVBoxLayout(self)
        v.addWidget(_label("Esto es una referencia, no parte del diseño", "h1", True))
        name = os.path.basename(board.path_of(it)) or it.get("title", "")
        src = it["source"]
        origin = ""
        if src["site"] or src["author"]:
            origin = tr(" viene de ") + src["site"] + (f" ({src['author']})" if src["author"] else "")
        v.addWidget(_label(f"«{name}»{origin}. " + tr("Si la pones en el diseño, saldrá al exportar y al compartir, y "
                                                       "puede que no tengas derecho a usarla."), "muted", True))
        for text, ch, name_ in (("Ponerla como calco", RM.CALCO, "primary"),
                                ("Es mía: usarla en el diseño", RM.OWN, "ghost"),
                                ("No ponerla", RM.NONE, "ghost")):
            v.addWidget(_btn(text, name_, fn=lambda ch=ch: self._pick(ch)))
        v.addWidget(_label("«Es mía» quita la marca «Solo referencia» de esta imagen (queda en su registro).",
                           "faint", True))

    def _pick(self, ch: str) -> None:
        self.choice = ch
        self.accept()


def _place_dialog(parent, board, it) -> str:
    d = PlaceDialog(board, it, parent)
    d.exec()
    return d.choice


def ask_place(parent, board: RM.Board, rid: str, doc: str = "") -> str | None:
    """Al soltar o pegar una referencia dentro del diseño: calco / es mía / no (R-5). Una ya «mía» entra sin preguntar.
    Devuelve RM.CALCO, RM.OWN o None, y lo apunta en el tablero."""
    it = board.get(rid)
    choice = RM.OWN if not it["ref_only"] else _place_dialog(parent, board, it)
    res = board.place(rid, choice, doc)
    board.save()
    return res


def share_notice(parent, n: int) -> bool:
    """«N referencias del proyecto no se compartirán … El diseño se comparte igual». True = seguir."""
    if n <= 0:
        return True
    return _confirm(parent, tr("Compartir"), tr(RM.omitted_text(n)) + ". " +
                    tr("Galería, portal y paquete de marca nunca las llevan. El diseño se comparte igual."))
