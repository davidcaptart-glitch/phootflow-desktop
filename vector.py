"""VECTOR: editor vectorial profesional (al estilo de Illustrator, Affinity Designer e Inkscape).

Distribución al estilo de Affinity (vector_studio): arriba los modos Vector / Pincel / Exportar, el documento,
orden, alinear, Buscatrazos y exportar; debajo la barra de contexto de la herramienta (relleno, trazo, forma,
texto, lápiz, mesa); a la izquierda las herramientas (las formas en un grupo con menú); en el centro el lienzo; a la
derecha paneles en pestañas acoplables (Color, Muestras, Trazo, Degradado / Capas, Transformar, Historial,
Navegador, Pinceles; Exportación en su modo). Cada modo recuerda su distribución en vector_interfaz.json.
Pincel (B): trazos vectoriales con presión de la tableta y estabilizador (vector_brush).
Retoque de líneas (vector_retouch): borrador vectorial (E), corregir grosor (W) y simplificar (Ctrl+Alt+L).

Motor sin Qt en vector_model / vector_geom / vector_history / vector_ops / vector_svg; el pintor en
vector_render y la interacción en vector_canvas. Documentos JSON «.pfvector» en %APPDATA%\\PhootFlow\\vectores
(guardado automático); SVG como formato de intercambio y PNG para entregar.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QItemSelectionRange, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QAbstractSpinBox, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFontComboBox, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
                               QSizePolicy, QSlider, QSpinBox, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

import icons as I
from save_timer import SaveTimer
import shell_buttons as SB
import theme as T
import ui as UI
import vector_canvas as VC
import vector_geom as VG
import vector_gradient_ui as VGU
import vector_history as VH
import vector_hooks as VHK
import vector_model as VM
import vector_ops as VO
import vector_paint as VP
import vector_perspective as VPE
import vector_render as VR
import vector_studio as VST
import vector_svg as VS
import vector_symmetry_ui as VSYU
from textos import claro, coma

# iconos propios de Vector (se registran en el juego común sin tocar icons.py)
I._P.update({
    "text": '<path d="M5 6V4h14v2M12 4v16M9 20h6"/>',
    "pf_unite": '<path d="M3 3h11v5h7v13H10v-5H3z" fill="COLOR"/>',
    "pf_minus": '<path d="M3 3h11v5h-4v8H3z" fill="COLOR"/><rect x="10" y="8" width="11" height="13" '
                'stroke-dasharray="2 2"/>',
    "pf_intersect": '<rect x="3" y="3" width="11" height="13"/><rect x="10" y="8" width="11" height="13"/>'
                    '<path d="M10 8h4v8h-4z" fill="COLOR"/>',
    "pf_exclude": '<path d="M3 3h11v5h-4v8H3z" fill="COLOR"/><path d="M14 16v-8h7v13H10v-5z" fill="COLOR"/>'
                  '<rect x="10" y="8" width="4" height="8"/>',
    "compound": '<path fill-rule="evenodd" fill="COLOR" d="M3 12a9 9 0 1 0 18 0a9 9 0 1 0-18 0z M8 12a4 4 0 1 0 8 0a4 4 0 1 0-8 0z"/>',
    "release": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/>',
    "align_txt_l": '<path d="M4 6h16M4 10h10M4 14h16M4 18h10"/>',
    "align_txt_c": '<path d="M4 6h16M7 10h10M4 14h16M7 18h10"/>',
    "align_txt_r": '<path d="M4 6h16M10 10h10M4 14h16M10 18h10"/>',
    "bold": '<path d="M7 5h6a3.5 3.5 0 0 1 0 7H7zM7 12h7a3.5 3.5 0 0 1 0 7H7z"/>',
    "italic": '<path d="M10 5h8M6 19h8M14 5l-4 14"/>',
    "outline": '<path d="M5 20L10.5 4h3L19 20M7.5 13h9"/>',
    "gradient": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M11 5v14" opacity=".5"/>'
                '<path d="M15 5v14M18 5v14" opacity=".25"/>',
    "ruler": '<path d="M3 17L17 3l4 4L7 21z"/><path d="M7 13l2 2M10 10l2 2M13 7l2 2"/>',
    "grid": '<rect x="4" y="4" width="16" height="16" rx="1"/><path d="M4 9.3h16M4 14.7h16M9.3 4v16M14.7 4v16"/>',
    "magnet": '<path d="M6 4v8a6 6 0 0 0 12 0V4h-4v8a2 2 0 0 1-4 0V4z"/><path d="M6 8h4M14 8h4"/>',
    "vec_persona": '<path d="M12 3l3 6h-6z" fill="COLOR"/><path d="M12 9v4M5 21c2-5 5-8 7-8s5 3 7 8"/>'
                   '<circle cx="12" cy="13" r="1.6" fill="COLOR"/>',
    "brush_persona": '<path d="M19 3l2 2-9.5 9.5-2-2z" fill="COLOR"/><path d="M9.5 12.5c-2 0-3.5 1.5-3.5 3.5 0 1.5-1 '
                     '2.5-3 3 3 1.5 8 1 8.5-2.5.3-1.8-.5-3-2-4z"/>',
    "paint_tool": '<rect x="3" y="13" width="9" height="8" rx="1" fill="COLOR" opacity=".35"/>'
                  '<path d="M20.5 3.5c-1-1-5 2.6-9.4 7.4l2 2c4.8-4.4 8.4-8.4 7.4-9.4z"/>'
                  '<path d="M10.2 12.1c-2 0-3.4 1.6-3.4 3.6" />',
    "brush_tool": '<path d="M20.5 3.5c-1-1-5 2.6-9.4 7.4l2 2c4.8-4.4 8.4-8.4 7.4-9.4z"/><path d="M10.2 12.1c-2.2-.2-4 1.4-4.2 3.5-.2 1.6-1 2.6-2.5 3.2 2.8 1.6 7.6 1.4 8.6-2 .4-1.6-.3-3.4-1.9-4.7z" fill="COLOR"/>',
    "erase_tool": '<path d="M8.5 20H20M4.6 15.4l9.9-9.9a2 2 0 0 1 2.8 0l2.2 2.2a2 2 0 0 1 0 2.8L11 19H8.2z"/>'
                  '<path d="M9 11l5 5" />',
    "width_tool": '<path d="M3 17c4-1 6-10 9-10s5 9 9 10"/><path d="M8 13.5c1.5-1 2.7-4.5 4-4.5s2.5 3.5 4 4.5" '
                  'fill="COLOR" stroke="none"/>',
    "erase_area": '<circle cx="12" cy="12" r="6" stroke-dasharray="2 2"/><path d="M3 12h4M17 12h4"/>',
    "erase_line": '<path d="M3 17L21 7"/><path d="M8 5l8 14" opacity=".45"/>',
    "erase_cross": '<path d="M3 12h18M8 4v16M16 4v16"/><path d="M10 12h4" stroke-width="3" opacity=".3"/>',
    "simplify": '<path d="M3 17l3-6 3 3 3-7 3 5 3-2 3 4" opacity=".4"/><path d="M3 17c5-9 13-9 18 0"/>',
    "fill_tool": '<path d="M5 11l7-7 7 7-7 7z"/><path d="M5 11h14l-7 7z" fill="COLOR" stroke="none"/>'
                 '<path d="M20 15c0 1.5-1 2.5-1.5 3.5-.5-1-1.5-2-1.5-3.5a1.5 1.5 0 0 1 3 0z" fill="COLOR"/>',
    "builder_tool": '<path d="M3 9a6 6 0 0 1 12 0"/><rect x="9" y="9" width="12" height="11" rx="1"/>'
                    '<path d="M3 9v6h6" opacity=".5"/><path d="M15 3v4M13 5h4"/>',
    "persp_tool": '<path d="M2 9h20"/><circle cx="12" cy="9" r="1.6" fill="COLOR"/>'
                  '<path d="M12 9L3 21M12 9l9 12M12 9l-4 12M12 9l4 12" opacity=".6"/>',
    "persp1": '<path d="M2 10h20"/><path d="M12 10L3 21M12 10l9 11M12 10L3 3M12 10l9-7"/>',
    "persp2": '<path d="M1 10h22"/><path d="M1 10l11 11M1 10l11-6M23 10L12 21M23 10l-11-6M12 4v17"/>',
    "persp3": '<path d="M1 7h22"/><path d="M1 7l11 6M23 7l-11 6M12 13l-5 9M12 13l5 9"/><circle cx="12" cy="23" '
              'r="1" fill="COLOR"/>',
    "export_persona": '<rect x="3" y="11" width="18" height="10" rx="2"/><path d="M12 3v11M8 7l4-4 4 4"/>',
    "to_back": '<rect x="9" y="9" width="11" height="11" rx="1" fill="COLOR" opacity=".35"/><rect x="4" y="4" '
               'width="11" height="11" rx="1"/><path d="M12 22v-3"/>',
    "to_front": '<rect x="4" y="4" width="11" height="11" rx="1"/><rect x="9" y="9" width="11" height="11" '
                'rx="1" fill="COLOR"/>',
    "paint_flat": '<rect x="4" y="4" width="16" height="16" rx="2" fill="COLOR"/>',
    "paint_linear": '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 4h4v16H4z" fill="COLOR"/>'
                    '<path d="M8 4h4v16H8z" fill="COLOR" opacity=".55"/><path d="M12 4h4v16h-4z" fill="COLOR" '
                    'opacity=".25"/>',
    "paint_radial": '<rect x="4" y="4" width="16" height="16" rx="2"/><circle cx="12" cy="12" r="6" '
                    'fill="COLOR" opacity=".35"/><circle cx="12" cy="12" r="3" fill="COLOR"/>',
})

IMG_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff")
TOOL_ICONS = {"select": "cursor", "direct": "direct", "pen": "pen", "pencil": "pencil", "brush": "brush_tool", "paint": "paint_tool", "erase": "erase_tool", "width": "width_tool", "fill": "fill_tool",
              "builder": "builder_tool", "perspective": "persp_tool", "rect": "rect",
              "ellipse": "ellipse", "polygon": "polygon", "line": "line", "text": "text", "eyedropper": "dropper",
              "gradient": "gradient", "artboard": "artboard", "hand": "hand", "zoom": "zoom"}
WEIGHTS = [(100, "Fina"), (300, "Ligera"), (400, "Normal"), (500, "Media"), (600, "Seminegrita"),
           (700, "Negrita"), (900, "Black")]
# bloques de la barra de herramientas; dentro, cada lista es un botón (con varias = grupo con menú)
TOOL_GROUPS = [[["select"], ["direct"]], [["pen"], ["brush"], ["paint"], ["pencil"], ["text"]], [["erase"], ["width"]],
               [["rect", "ellipse", "polygon", "line"]], [["builder"]],
               [["fill"], ["eyedropper"], ["gradient"], ["artboard"], ["perspective"]],
               [["hand"], ["zoom"]]]
TOOL_ORDER = [[t for grp in block for t in grp] for block in TOOL_GROUPS]
DASHES = [("Continua", None), ("Guiones", (3, 2)), ("Guion largo", (6, 3)), ("Puntos", (0.01, 2))]



def _spin(lo=-1e6, hi=1e6, dec=1, suffix="", step=1.0) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setSuffix(suffix)
    s.setKeyboardTracking(False)  # (sin NoButtons: con el QSS del tema deja el campo con 1 px de ancho)
    s.setMinimumWidth(60)
    s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return s


def _field(text: str, w: QWidget) -> QWidget:
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(2)
    lab = QLabel(text)
    lab.setObjectName("vecField")
    v.addWidget(lab)
    v.addWidget(w)
    return box


def _to_btn(c):
    return c if c else "#00000000"


def _from_btn(c):
    return None if (not c or (len(c) == 9 and c.endswith("00"))) else c


def _backup(path: str, module: str, cfg_dir: str) -> None:
    """La copia de seguridad del documento recién guardado (`storage.hooks.after_save`): solo si el usuario la
    eligió; en segundo plano y nunca falla."""
    try:
        import storage.hooks as SH
        SH.after_save([path], module, cfg_dir=cfg_dir)
    except Exception:  # noqa: BLE001
        pass


TREE_PAGE = 300                    # con miles de objetos, cuántos enseña de cada grupo la lista de capas
MORE_ROLE = Qt.UserRole + 7


class LayerTree(QTreeWidget):
    """Árbol de capas que se reordena arrastrando: encima o debajo de otro objeto, dentro de un grupo o capa
    (soltando sobre él) y las capas entre sí. Qt no mueve nada: avisa con `on_drop(ids, padre, índice)` y el
    árbol se rehace desde el documento."""

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QTreeWidget.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)

    def drop_target(self, item, pos):
        """(id del padre, índice de pintado) para soltar junto a/sobre `item`, o None."""
        doc = self.view.doc
        ids = [it.data(0, Qt.UserRole) for it in self.selectedItems()]
        layers_only = all((VM.find(doc, i)[0] or {}).get("layer") for i in ids)
        if item is None:  # en el hueco de abajo: al fondo de la última capa (o la capa al fondo)
            if layers_only:
                return "root", 0
            lay = VM.layers(doc)[0]
            return lay["id"], 0
        tid = item.data(0, Qt.UserRole)
        t, par, idx = VM.find(doc, tid)
        if t is None:
            return None
        if layers_only:  # las capas solo se ordenan entre ellas
            lay = VM.layer_of(doc, tid) if not t.get("layer") else t
            _, _, li = VM.find(doc, lay["id"])
            above = pos != QTreeWidget.BelowItem
            return "root", li + 1 if above else li
        if pos == QTreeWidget.OnItem and t.get("type") == "group":
            return tid, len(t["children"])  # dentro, delante de todo
        if t.get("layer"):  # junto a una capa: dentro de ella, delante
            return tid, len(t["children"])
        if pos == QTreeWidget.BelowItem:
            return par["id"], idx
        return par["id"], idx + 1  # encima en la lista = delante en el dibujo

    def dropEvent(self, e) -> None:
        item = self.itemAt(e.position().toPoint())
        pos = self.dropIndicatorPosition()
        if item is None:
            pos = QTreeWidget.OnViewport
        target = self.drop_target(item, pos)
        e.setDropAction(Qt.IgnoreAction)
        e.accept()
        if target is not None:
            ids = [it.data(0, Qt.UserRole) for it in self.selectedItems()]
            self.view.move_layers(ids, *target)


class SwatchPair(QWidget):
    """Relleno y trazo actuales, como en Illustrator: el relleno delante a la izquierda, el trazo detrás."""
    fillClicked = Signal()
    strokeClicked = Signal()

    def __init__(self):
        super().__init__()
        self.setFixedSize(44, 44)
        self.fill = "#F50D8A"
        self.stroke = None
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Relleno (delante) y trazo (detrás): clic para cambiarlos")

    def set(self, fill, stroke):
        self.fill, self.stroke = fill, stroke
        self.update()

    def _sq(self, p, x, y, c, ring=False):
        from PySide6.QtCore import QRectF
        r = QRectF(x, y, 26, 26)
        p.setPen(QPen(QColor(T.EDGE), 1))
        if c:
            p.setBrush(VR.paint_brush(c, (r.left(), r.top(), r.right(), r.bottom())))
        else:
            p.setBrush(QColor(T.WHITE))
        p.drawRect(r)
        if ring:
            p.setBrush(QColor(T.CHROME))
            p.drawRect(r.adjusted(7, 7, -7, -7))
        if not c:
            p.setPen(QPen(QColor(T.DANGER), 2))
            p.drawLine(r.bottomLeft(), r.topRight())

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._sq(p, 16, 16, self.stroke, ring=True)
        self._sq(p, 2, 2, self.fill)
        p.end()

    def mousePressEvent(self, e):
        x, y = e.position().x(), e.position().y()
        (self.fillClicked if (x < 28 and y < 28) else self.strokeClicked).emit()


class ExportDialog(QDialog):
    def __init__(self, parent, doc: dict, current: int):
        super().__init__(parent)
        self.setWindowTitle("Exportar")
        self.setMinimumWidth(380)
        f = QFormLayout(self)
        self.fmt = QComboBox()
        self.fmt.addItems(["PNG", "SVG"])
        import free_export as FE
        why = FE.blocked_path("vector", "x.svg")      # versión gratuita (D-274): se ve, con su motivo
        if why:
            self.fmt.setItemData(1, why, Qt.ToolTipRole)
        f.addRow("Formato", self.fmt)
        self.what = QComboBox()
        for k, a in enumerate(doc["artboards"]):
            self.what.addItem(a["name"], k)
        if len(doc["artboards"]) > 1:
            self.what.addItem("Todas las mesas (un archivo por mesa)", "all")
        self.what.addItem("Todo lo dibujado (ajustado)", None)
        self.what.setCurrentIndex(max(0, current))
        f.addRow("Qué", self.what)
        self.scale = QComboBox()
        for s in ("1×", "2×", "3×", "4×", "0,5×"):
            self.scale.addItem(s, float(s.rstrip("×").replace(",", ".")))
        f.addRow("Tamaño (PNG)", self.scale)
        self.transparent = QCheckBox("Fondo transparente")
        f.addRow("", self.transparent)
        self.embed = QCheckBox("Incrustar las imágenes en el SVG")
        self.embed.setChecked(True)
        f.addRow("", self.embed)
        self.bg = QCheckBox("Incluir el fondo de la mesa en el SVG")
        f.addRow("", self.bg)
        self.outline = QCheckBox("Textos en contornos (se ven igual sin la fuente: imprenta)")
        f.addRow("", self.outline)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Exportar…")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.fmt.currentTextChanged.connect(self._sync)
        self._sync()

    def _sync(self):
        png = self.fmt.currentText() == "PNG"
        self.scale.setEnabled(png)
        self.transparent.setEnabled(png)
        self.embed.setEnabled(not png)
        self.bg.setEnabled(not png)
        self.outline.setEnabled(not png)


class VectorView(QWidget):
    """Entorno VECTOR dentro de Shell."""

    def __init__(self, cfg_dir: str):
        VC.apply_profile()   # teclas de las herramientas según el perfil de atajos en vigor
        super().__init__()
        self.cfg_dir = cfg_dir
        self.dir = VM.docs_dir(cfg_dir)
        self.path = ""
        self.doc = VM.new_document()
        self.history = VH.History(self._history_changed)
        self._loading = False
        self.ui_path = os.path.join(cfg_dir, "vector_interfaz.json")
        self.ui_state = VST.load_ui_state(self.ui_path)
        self.persona = ""
        self.setStyleSheet(VST.QSS)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.canvas = VC.VectorCanvas()
        from draw.input import DeviceStore
        self.canvas.tablet_in.store = DeviceStore(cfg_dir)       # la curva, el umbral y el borrador del lápiz, de Ajustes
        root.addWidget(self._top_bar())
        root.addWidget(self._context_bar())
        self.host = VST.DockHost(self)
        center = QWidget()
        mid = QHBoxLayout(center)
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(0)
        mid.addWidget(self._tool_palette())
        mid.addWidget(self.canvas, 1)
        self.host.setCentralWidget(center)
        self._panels()
        root.addWidget(self.host, 1)
        root.addWidget(self._status_bar())

        self.canvas.selectionChanged.connect(self._refresh_panels)
        self.canvas.docChanged.connect(self._doc_changed)
        self.canvas.viewOptionsChanged.connect(self._view_options_changed)
        self.canvas.viewChanged.connect(self._view_changed)
        self.canvas.cursorMoved.connect(lambda x, y: self.st_pos.setText(f"X {coma(x):.1f}   Y {coma(y):.1f}"))
        self.canvas.toolChanged.connect(self._tool_changed)
        self.canvas.brushChanged.connect(self._brush_keys)
        self.canvas.message.connect(self.st_msg.setText)
        self.canvas.filesDropped.connect(self._files_dropped)

        self.save_timer = SaveTimer(self, 1500, self._autosave)
        import vector_big as VBG
        self.saver = VBG.Saver(self)                      # el guardado automático de un dibujo enorme, a ratos
        self.tree_timer = QTimer(self)
        self.tree_timer.setSingleShot(True)
        self.tree_timer.setInterval(120)
        self.tree_timer.timeout.connect(self._rebuild_tree)
        self._shortcuts()
        last = self._recent()
        if not (last and self.open_path(last[0], quiet=True)):
            self.new_document(ask=False)
        self.canvas.set_tool("select")
        self.set_persona(self.ui_state.get("persona") if self.ui_state.get("persona") in VST.PERSONAS
                         else "vector")
        VHK.install(self)   # símbolos al día y acciones del registro (Ctrl+K, recetas de Academy)

    # ------------------------------------------------------------------ interfaz
    def _menu_button(self, icon: str, tip: str, fill) -> tuple[QToolButton, QMenu]:
        b = UI.icon_button(icon, tip)
        b.setPopupMode(QToolButton.InstantPopup)
        b.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        m = QMenu(b)
        m.aboutToShow.connect(fill)
        b.setMenu(m)
        return b, m

    def _top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("vecBar")
        bar.setFixedHeight(42)
        h = QHBoxLayout(bar)
        h.setContentsMargins(8, 3, 10, 3)
        h.setSpacing(3)
        b_file, self.file_menu = self._menu_button("menu", "Archivo", self._fill_file_menu)
        h.addWidget(b_file)
        b_obj, self.object_menu = self._menu_button(  # trazo, texto en trazado, símbolos, efectos, capa y máscara
            "group", "Objeto", lambda: VHK.fill_object_menu(self, self.object_menu))
        h.addWidget(b_obj)
        h.addSpacing(4)
        # modos, como las «personas» de Affinity
        self.persona_btn = {}
        pg = QButtonGroup(self)
        for k, (key, p) in enumerate(VST.PERSONAS.items()):
            b = QToolButton()
            b.setObjectName("vecPersona")
            b.setIcon(VST.persona_icon(key))
            b.setIconSize(QSize(18, 18))
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(f"{p['tip']}  (Ctrl+Alt+{k + 1})")
            b.clicked.connect(lambda _=False, key=key: self.set_persona(key))
            pg.addButton(b)
            h.addWidget(b)
            self.persona_btn[key] = b
        h.addWidget(VST.vsep())
        self.name_edit = QLineEdit()
        self.name_edit.setObjectName("vecName")
        self.name_edit.setMaximumWidth(220)
        self.name_edit.setToolTip("Nombre del documento")
        self.name_edit.editingFinished.connect(self._rename)
        h.addWidget(self.name_edit)
        self.b_undo = UI.icon_button("undo", "Deshacer (Ctrl+Z)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo = UI.icon_button("redo", "Rehacer (Ctrl+Mayús+Z)")
        self.b_redo.clicked.connect(self.redo)
        h.addWidget(self.b_undo)
        h.addWidget(self.b_redo)
        h.addStretch(1)
        # vista e imán
        b_view, self.view_menu = self._menu_button("ruler", "Ver: reglas, guías y cuadrícula", self._fill_view_menu)
        h.addWidget(b_view)
        self.b_snap = UI.icon_button("magnet", "Imán (Ctrl+U)", checkable=True)
        self.b_snap.clicked.connect(lambda: self.toggle_view("snap"))
        h.addWidget(self.b_snap)
        b_sym, self.sym_menu = self._menu_button("flip_h", "Simetría en vivo (en el grupo elegido o en la capa)",
                                                 lambda: VSYU.fill_menu(self, self.sym_menu))
        h.addWidget(b_sym)
        b_persp, self.persp_menu = self._menu_button("persp_tool", "Reglas de perspectiva (1, 2 o 3 puntos)",
                                                     self._fill_persp_menu)
        h.addWidget(b_persp)
        h.addWidget(VST.vsep())
        # orden
        for how, ic, tip in (("back", "to_back", "Al fondo (Ctrl+Mayús+[)"), ("backward", "down", "Bajar (Ctrl+[)"),
                             ("forward", "up", "Subir (Ctrl+])"), ("front", "to_front", "Al frente (Ctrl+Mayús+])")):
            b = UI.icon_button(ic, tip)
            b.clicked.connect(lambda _=False, how=how: self.canvas.reorder(how))
            h.addWidget(b)
        h.addWidget(VST.vsep())
        # alinear
        b_align, self.align_menu = self._menu_button("align_hc", "Alinear y distribuir", self._fill_align_menu)
        h.addWidget(b_align)
        for mode, ic, tip in (("left", "align_l", "Alinear a la izquierda"),
                              ("hcenter", "align_hc", "Centrar en horizontal"),
                              ("top", "align_t", "Alinear arriba"),
                              ("vcenter", "align_vc", "Centrar en vertical")):
            b = UI.icon_button(ic, tip)
            b.clicked.connect(lambda _=False, m=mode: self.canvas.align(m))
            h.addWidget(b)
        self.align_to = QComboBox(bar)
        self.align_to.addItem("a la selección", "selection")
        self.align_to.addItem("a la mesa", "artboard")
        self.align_to.addItem("al primero elegido", "key")
        self.align_to.setToolTip("Con un solo objeto se alinea siempre a la mesa")
        self.align_to.currentIndexChanged.connect(
            lambda _: setattr(self.canvas, "align_to", self.align_to.currentData()))
        self.align_to.hide()  # se elige en el menú de alinear
        h.addWidget(VST.vsep())
        # Buscatrazos y trazado compuesto
        self.pf_btns = []
        for op, ic, tip in (("unite", "pf_unite", "Unir: una sola forma con todo"),
                            ("minus_front", "pf_minus", "Menos frente: a la de abajo se le quitan las de encima"),
                            ("intersect", "pf_intersect", "Intersecar: solo lo que tienen en común"),
                            ("exclude", "pf_exclude", "Excluir: todo menos lo que se solapa")):
            b = UI.icon_button(ic, tip, size=18)
            b.clicked.connect(lambda _=False, o=op: self.canvas.boolean(o))
            h.addWidget(b)
            self.pf_btns.append(b)
        b_cp = UI.icon_button("compound", "Crear trazado compuesto (Ctrl+8): un solo trazado, los solapes "
                              "hacen agujero", size=18)
        b_cp.clicked.connect(lambda: self.canvas.make_compound())
        b_rl = UI.icon_button("release", "Liberar trazado compuesto (Ctrl+Alt+Mayús+8)", size=18)
        b_rl.clicked.connect(lambda: self.canvas.release_compound())
        h.addWidget(b_cp)
        h.addWidget(b_rl)
        self.pf_btns += [b_cp, b_rl]
        h.addStretch(1)
        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.setFixedWidth(84)
        for z in (25, 50, 100, 200, 400, 800):
            self.zoom_box.addItem(f"{z} %", z / 100)
        self.zoom_box.addItem("Ajustar", "fit")
        self.zoom_box.activated.connect(self._zoom_chosen)
        self.zoom_box.lineEdit().returnPressed.connect(self._zoom_typed)
        h.addWidget(self.zoom_box)
        b_exp = QPushButton("  Exportar")
        b_exp.setObjectName("primary")
        b_exp.setIcon(I.icon("export", 16, T.WHITE))
        b_exp.setToolTip("PNG o SVG (Ctrl+E); por lotes, en el modo Exportar")
        b_exp.clicked.connect(self.export_dialog)
        h.addWidget(b_exp)
        return bar

    def _fill_align_menu(self) -> None:
        m = self.align_menu
        m.clear()
        for mode, ic, text in (("left", "align_l", "A la izquierda"), ("hcenter", "align_hc", "Al centro (horizontal)"),
                               ("right", "align_r", "A la derecha"), ("top", "align_t", "Arriba"),
                               ("vcenter", "align_vc", "Al centro (vertical)"), ("bottom", "align_b", "Abajo")):
            m.addAction(I.icon(ic, 16), text, lambda m_=mode: self.canvas.align(m_))
        m.addSeparator()
        m.addAction(I.icon("dist_h", 16), "Distribuir en horizontal (mismo hueco)",
                    lambda: self.canvas.distribute("h"))
        m.addAction(I.icon("dist_v", 16), "Distribuir en vertical (mismo hueco)", lambda: self.canvas.distribute("v"))
        m.addSeparator()
        for k in range(self.align_to.count()):
            a = m.addAction("Alinear " + self.align_to.itemText(k),
                            lambda k=k: self._align_ref(k))
            a.setCheckable(True)
            a.setChecked(k == self.align_to.currentIndex())

    def _align_ref(self, k: int) -> None:
        self.align_to.setCurrentIndex(k)
        self.canvas.message.emit(f"Al alinear se tomará como referencia: {self.align_to.itemText(k)}")

    def _labeled(self, text: str, w: QWidget) -> QWidget:
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        lab = QLabel(text)
        lab.setObjectName("vecField")
        h.addWidget(lab)
        h.addWidget(w)
        return box

    def _context_bar(self) -> QFrame:
        import graphics as GR
        ctx = self.ctx = VST.ContextBar()
        extra = lambda: VM.doc_colors(self.doc)  # noqa: E731
        self._extra_colors = extra
        # estilo: relleno, trazo y grosor (como en la barra de contexto de Affinity)
        self.fill_btn = GR.ColorButton("#F50D8A", allow_none=True, extra=extra)
        self.fill_btn.changed.connect(lambda c: self._style("fill", _from_btn(c)))
        self.stroke_btn = GR.ColorButton("#00000000", allow_none=True, extra=extra)
        self.stroke_btn.changed.connect(self._stroke_color)
        self.c_sw = _spin(0, 500, 2, " px", 0.5)
        self.c_sw.setFixedWidth(86)
        self.c_sw.setButtonSymbols(QAbstractSpinBox.UpDownArrows)
        self.c_sw.setToolTip("Grosor del trazo")
        self.c_sw.valueChanged.connect(lambda val: self.f_sw.setValue(val))
        for b in (self.fill_btn, self.stroke_btn, ):
            b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            b.setFixedWidth(118)
        ctx.add_group("style", [("Relleno", self.fill_btn), ("Trazo", self.stroke_btn), self.c_sw])
        # forma
        self.f_rx = _spin(0, 1e5, 1, " px")
        self.f_rx.setFixedWidth(84)
        self.f_rx.setButtonSymbols(QAbstractSpinBox.UpDownArrows)
        self.f_rx.valueChanged.connect(lambda val: self._shape_prop("rx", float(val)))
        self.w_rx = self._labeled("Esquinas", self.f_rx)
        self.f_sides = QSpinBox()
        self.f_sides.setRange(3, 64)
        self.f_sides.setKeyboardTracking(False)
        self.f_sides.valueChanged.connect(lambda val: self._shape_prop("sides", int(val)))
        self.f_star = QSpinBox()
        self.f_star.setRange(0, 95)
        self.f_star.setSuffix(" %")
        self.f_star.setToolTip("0 = polígono; más = estrella (radio interior)")
        self.f_star.setKeyboardTracking(False)
        self.f_star.valueChanged.connect(lambda val: self._shape_prop("star", val / 100.0))
        self.w_sides = self._labeled("Lados", self.f_sides)
        self.w_star = self._labeled("Estrella", self.f_star)
        self.b_topath = QPushButton("Convertir en trazado")
        self.b_topath.setToolTip("Convertir en trazado editable (Ctrl+Mayús+O)")
        self.b_topath.clicked.connect(self.canvas_convert)
        ctx.add_group("shape", [self.w_rx, self.w_sides, self.w_star, self.b_topath])
        # texto
        self.t_family = QFontComboBox()
        self.t_family.setFixedWidth(170)
        self.t_family.setCurrentFont(QFont("Segoe UI"))
        self.t_family.currentFontChanged.connect(lambda f: self._text_prop("family", f.family()))
        self.t_size = _spin(1, 5000, 1, " px", 1)
        self.t_size.setFixedWidth(80)
        self.t_size.valueChanged.connect(lambda val: self._text_prop("size", float(val), merge="t-size"))
        self.t_weight = QComboBox()
        for w, name in WEIGHTS:
            self.t_weight.addItem(name, w)
        self.t_weight.currentIndexChanged.connect(lambda _: self._text_prop("weight", self.t_weight.currentData()))
        self.t_italic = UI.icon_button("italic", "Cursiva", checkable=True, size=16)
        self.t_italic.toggled.connect(lambda on: self._text_prop("italic", bool(on)))
        self.t_align = {}
        ag = QButtonGroup(self)
        align_btns = []
        for key, ic, tip in (("left", "align_txt_l", "Alinear a la izquierda"), ("center", "align_txt_c", "Centrar"),
                             ("right", "align_txt_r", "Alinear a la derecha")):
            b = UI.icon_button(ic, tip, checkable=True, size=16)
            b.clicked.connect(lambda _=False, k=key: self._text_prop("align", k))
            ag.addButton(b)
            align_btns.append(b)
            self.t_align[key] = b
        self.t_lh = _spin(50, 400, 0, " %", 5)
        self.t_lh.setFixedWidth(74)
        self.t_lh.setToolTip("Interlineado: distancia entre líneas, en % del tamaño")
        self.t_lh.valueChanged.connect(lambda val: self._text_prop("line_height", val / 100.0, merge="t-lh"))
        self.t_tr = _spin(-500, 2000, 0, " ‰", 10)
        self.t_tr.setFixedWidth(74)
        self.t_tr.setToolTip("Espaciado entre letras (tracking), en milésimas de em, como en Illustrator")
        self.t_tr.valueChanged.connect(lambda val: self._text_prop("tracking", float(val), merge="t-tr"))
        b_out = UI.icon_button("outline", "Convertir a contornos (Ctrl+Mayús+O): el texto pasa a trazados "
                               "editables y ya no necesita la fuente", size=16)
        b_out.clicked.connect(self.canvas_convert)
        ctx.add_group("text", [self.t_family, self.t_size, self.t_weight, self.t_italic, None, *align_btns, None,
                               ("Interl.", self.t_lh), ("Espac.", self.t_tr), b_out])
        # lápiz
        self.c_smooth = QSlider(Qt.Horizontal)
        self.c_smooth.setRange(1, 10)
        self.c_smooth.setValue(4)
        self.c_smooth.setFixedWidth(110)
        self.c_smooth.setToolTip("Suavizado del lápiz: más = curvas más limpias y menos nodos")
        self.c_smooth.valueChanged.connect(lambda v: setattr(self.canvas, "pencil_smooth", v / 4.0))
        ctx.add_group("pencil", [("Suavizado", self.c_smooth)])
        # pincel (el resto de ajustes, en el panel Pinceles)
        import vector_brush as VB
        self.b_preset = QComboBox()
        for k_, pr in VB.PRESETS.items():
            self.b_preset.addItem(pr["name"], k_)
        self.b_preset.setFixedWidth(150)
        self.b_preset.activated.connect(lambda i: self._brush_preset(self.b_preset.itemData(i)))
        self.b_size = _spin(0.1, 2000, 1, " px")
        self.b_size.setFixedWidth(84)
        self.b_size.setToolTip("Grosor máximo del pincel ([ y ] lo cambian mientras pintas)")
        self.b_size.valueChanged.connect(lambda v: self._brush_set(merge="b-size", size=float(v)))
        self.b_stab = QSpinBox()
        self.b_stab.setRange(0, 10)
        self.b_stab.setFixedWidth(52)
        self.b_stab.setToolTip("Estabilizador: más = líneas más tranquilas (la línea sigue al lápiz con retraso)")
        self.b_stab.valueChanged.connect(lambda v: self._brush_set(merge="b-stab", stab=int(v)))
        self.b_op = QSpinBox()
        self.b_op.setRange(5, 100)
        self.b_op.setSuffix(" %")
        self.b_op.setFixedWidth(66)
        self.b_op.valueChanged.connect(lambda v: self._brush_set(merge="b-op", opacity=v / 100))
        # borrador y corregir grosor
        self.e_mode = {}
        e_btns = []
        for key, ic, tip in (("area", "erase_area", "Zona: borra lo que toca el borrador"),
                             ("line", "erase_line", "Línea entera: borra cada línea que toques"),
                             ("cross", "erase_cross", "Hasta el cruce: clic en un tramo y se borra hasta las "
                                                      "líneas que lo cruzan (para limpiar sobrantes del entintado)")):
            b = UI.icon_button(ic, tip, size=18)
            b.setCheckable(True)
            b.clicked.connect(lambda _c=False, k=key: self._erase_mode(k))
            self.e_mode[key] = b
            e_btns.append(b)
        self.e_mode["area"].setChecked(True)
        self.e_size = _spin(1, 400, 0, " px")
        self.e_size.setFixedWidth(70)
        self.e_size.setValue(self.canvas.erase_size)
        self.e_size.setToolTip("Radio del borrador en la pantalla ([ y ] lo cambian)")
        self.e_size.valueChanged.connect(lambda v: setattr(self.canvas, "erase_size", float(v)))
        self.e_layer = QCheckBox("Solo la capa activa")
        self.e_layer.toggled.connect(lambda on: setattr(self.canvas, "retouch_layer_only", on))
        ctx.add_group("erase", [*e_btns, None, ("Tamaño", self.e_size), self.e_layer])
        self.w_size = _spin(2, 400, 0, " px")
        self.w_size.setFixedWidth(70)
        self.w_size.setValue(self.canvas.width_size)
        self.w_size.valueChanged.connect(lambda v: setattr(self.canvas, "width_size", float(v)))
        self.w_amount = QSpinBox()
        self.w_amount.setRange(5, 100)
        self.w_amount.setSuffix(" %")
        self.w_amount.setFixedWidth(66)
        self.w_amount.setValue(round(self.canvas.width_amount * 100))
        self.w_amount.setToolTip("Cuánto engorda o adelgaza en cada pasada (con Alt, adelgaza)")
        self.w_amount.valueChanged.connect(lambda v: setattr(self.canvas, "width_amount", v / 100))
        ctx.add_group("width", [("Tamaño", self.w_size), ("Intensidad", self.w_amount)])
        self.s_tol = _spin(0.5, 30, 1, " px")
        self.s_tol.setFixedWidth(70)
        self.s_tol.setValue(2.0)
        self.s_tol.setToolTip("Cuánto puede separarse de la forma original (en la pantalla)")
        b_simp = UI.icon_button("simplify", "Simplificar (Ctrl+Alt+L): menos puntos y nodos con la misma forma",
                                size=18)
        b_simp.clicked.connect(self.simplify)
        ctx.add_group("simplify", [b_simp, ("Tolerancia", self.s_tol)])
        # bote de relleno
        self.k_gap = _spin(0, 80, 0, " px")
        self.k_gap.setFixedWidth(70)
        self.k_gap.setValue(self.canvas.fill_gap)
        self.k_gap.setToolTip("Cerrar huecos: los huecos entre líneas más pequeños que esto (en la pantalla) se "
                              "tratan como cerrados")
        self.k_gap.valueChanged.connect(lambda v: setattr(self.canvas, "fill_gap", float(v)))
        self.k_behind = QCheckBox("Detrás de las líneas")
        self.k_behind.setChecked(True)
        self.k_behind.toggled.connect(lambda on: setattr(self.canvas, "fill_behind", on))
        self.k_layer = QCheckBox("Solo las líneas de la capa activa")
        self.k_layer.toggled.connect(lambda on: setattr(self.canvas, "fill_layer_only", on))
        ctx.add_group("fill", [("Cerrar huecos", self.k_gap), self.k_behind, self.k_layer])
        # perspectiva
        self.p_mode = {}
        p_btns = []
        for mode, ic in ((1, "persp1"), (2, "persp2"), (3, "persp3")):
            b = UI.icon_button(ic, f"Perspectiva de {VPE.MODES[mode]}", size=18)
            b.setCheckable(True)
            b.clicked.connect(lambda _c=False, m=mode: self.set_perspective(m))
            self.p_mode[mode] = b
            p_btns.append(b)
        b_off = UI.icon_button("trash", "Quitar la perspectiva", size=18)
        b_off.clicked.connect(lambda: self.set_perspective(None))
        self.p_show = QCheckBox("Ver las reglas")
        self.p_show.toggled.connect(lambda on: self.canvas.set_view_opt("persp", on))
        self.p_snap = QCheckBox("Los trazos siguen la perspectiva")
        self.p_snap.setToolTip("Línea, pluma, lápiz y pincel van hacia los puntos de fuga (Ctrl al dibujar: libre)")
        self.p_snap.toggled.connect(lambda on: self.canvas.set_view_opt("persp_snap", on))
        ctx.add_group("perspective", [*p_btns, b_off, None, self.p_show, self.p_snap])
        ctx.add_group("brush", [self.b_preset, ("Tamaño", self.b_size), ("Estabilizador", self.b_stab),
                                ("Opacidad", self.b_op)])
        # pintar píxeles (ILLUSTRATION: draw.dabs.BASIC)
        from draw import dabs as DB
        self.r_preset = QComboBox()
        for k_, pr in DB.BASIC.items():
            self.r_preset.addItem(pr["name"], k_)
        self.r_preset.setFixedWidth(130)
        self.r_preset.activated.connect(lambda i: self._raster_set(key=self.r_preset.itemData(i)))
        self.r_size = _spin(0.5, 2000, 1, " px")
        self.r_size.setFixedWidth(84)
        self.r_size.setToolTip("Tamaño en píxeles de la pintura ([ y ] lo cambian mientras pintas)")
        self.r_size.valueChanged.connect(lambda v: self._raster_set(size=float(v)))
        self.r_op = QSpinBox()
        self.r_op.setRange(1, 100)
        self.r_op.setSuffix(" %")
        self.r_op.setFixedWidth(64)
        self.r_op.setToolTip("Opacidad del trazo (el tope: pasar dos veces en el mismo trazo no oscurece más)")
        self.r_op.valueChanged.connect(lambda v: self._raster_set(opacity=v / 100))
        self.r_flow = QSpinBox()
        self.r_flow.setRange(1, 100)
        self.r_flow.setSuffix(" %")
        self.r_flow.setFixedWidth(64)
        self.r_flow.setToolTip("Flujo: cuánta pintura deja cada toque (se acumula hasta la opacidad)")
        self.r_flow.valueChanged.connect(lambda v: self._raster_set(flow=v / 100))
        ctx.add_group("paint", [self.r_preset, ("Tamaño", self.r_size), ("Opacidad", self.r_op),
                                ("Flujo", self.r_flow)])
        # mesa de trabajo
        self.ab_name = QLineEdit()
        self.ab_name.setFixedWidth(140)
        self.ab_name.editingFinished.connect(lambda: self._ab_prop("name", self.ab_name.text().strip() or "Mesa"))
        self.ab_x, self.ab_y, self.ab_w, self.ab_h = _spin(), _spin(), _spin(1, 1e5), _spin(1, 1e5)
        ab_fields = []
        for lab, w, key in (("X", self.ab_x, "x"), ("Y", self.ab_y, "y"), ("An", self.ab_w, "w"),
                            ("Al", self.ab_h, "h")):
            w.setFixedWidth(76)
            w.valueChanged.connect(lambda val, key=key: self._ab_prop(key, float(val)))
            ab_fields.append((lab, w))
        self.ab_preset = QComboBox()
        self.ab_preset.addItem("Tamaño…")
        for name, w, hh in VM.ARTBOARD_PRESETS:
            self.ab_preset.addItem(f"{name}  ({round(w)} × {round(hh)})", (w, hh))
        self.ab_preset.activated.connect(self._ab_preset)
        self.ab_bg = GR.ColorButton("#FFFFFF", allow_none=True, extra=extra)
        self.ab_bg.setToolTip("Fondo de la mesa (sin color = transparente)")
        self.ab_bg.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.ab_bg.setFixedWidth(118)
        self.ab_bg.changed.connect(lambda c: self._ab_prop("bg", _from_btn(c)))
        b_new = QPushButton("Nueva")
        b_new.setToolTip("Mesa nueva")
        b_new.clicked.connect(self.add_artboard)
        b_del = QPushButton("Quitar")
        b_del.clicked.connect(self.remove_artboard)
        ctx.add_group("artboard", [self.ab_name, *ab_fields, self.ab_preset, ("Fondo", self.ab_bg), b_new, b_del])
        # vista
        b100 = QPushButton("100 %")
        b100.clicked.connect(lambda: self.canvas.set_zoom(1.0))
        bfit = QPushButton("Ajustar todo")
        bfit.clicked.connect(self.canvas.fit_all)
        bab = QPushButton("Ajustar la mesa")
        bab.clicked.connect(lambda: self.canvas.fit_artboard())
        ctx.add_group("view", [b100, bfit, bab])
        ctx.finish()
        return ctx

    def _tool_palette(self) -> QFrame:
        f = QFrame()
        f.setObjectName("vecTools")
        f.setFixedWidth(46)
        v = QVBoxLayout(f)
        v.setContentsMargins(4, 8, 4, 8)
        v.setSpacing(1)
        self.tool_btn = {}
        self.tool_groups = []
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        for k, block in enumerate(TOOL_GROUPS):
            if k:
                sep = QFrame()
                sep.setObjectName("vecSep")
                sep.setFixedHeight(1)
                v.addSpacing(3)
                v.addWidget(sep)
                v.addSpacing(3)
            for tools in block:
                b = VST.ToolGroupButton(tools, VC.TOOLS, TOOL_ICONS)
                b.chosen.connect(self.canvas.set_tool)
                grp.addButton(b)
                v.addWidget(b, 0, Qt.AlignHCenter)
                for t in tools:
                    self.tool_btn[t] = b
                self.tool_groups.append(b)
        v.addStretch(1)
        self.swatches = SwatchPair()
        self.swatches.fillClicked.connect(lambda: self._focus_color("fill"))
        self.swatches.strokeClicked.connect(lambda: self._focus_color("stroke"))
        v.addWidget(self.swatches, 0, Qt.AlignHCenter)
        row = QHBoxLayout()
        row.setSpacing(0)
        b_swap = UI.icon_button("swap", "Intercambiar relleno y trazo (Mayús+X)", size=14)
        b_swap.clicked.connect(self.swap_fill_stroke)
        b_def = UI.icon_button("refresh", "Colores por defecto (D)", size=14)
        b_def.clicked.connect(self.default_colors)
        row.addWidget(b_swap)
        row.addWidget(b_def)
        v.addLayout(row)
        return f

    def _focus_color(self, target: str) -> None:
        """Clic en el relleno o el trazo de la barra de herramientas: el panel Color pasa a editarlo."""
        d = self.host.docks.get("color")
        if d is not None:
            d.show()
            d.raise_()
        self.color_panel._target(target)

    def _panels(self) -> None:
        host = self.host
        # Color
        self.color_panel = VST.ColorPanel()
        self.color_panel.changed.connect(self._color_from_panel)
        self.color_panel.targetChanged.connect(self._set_paint_target)
        self.color_panel.swapRequested.connect(self.swap_fill_stroke)
        host.add_panel("color", "Color", self.color_panel, scroll=False)
        # Muestras
        self.swatch_panel = VST.SwatchPanel()
        self.swatch_panel.picked.connect(lambda c: self._color_from_panel(self.color_panel.target, c, ""))
        self.swatch_panel.addRequested.connect(self._add_swatch)
        self.swatch_panel.patternPicked.connect(self._fill_pattern)
        self.swatch_panel.removeRequested.connect(self._remove_swatch)
        host.add_panel("swatches", "Muestras", self.swatch_panel)
        # Trazo
        w, v = VST.page()
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        self.f_sw = _spin(0, 500, 2, " px", 0.5)
        self.f_sw.setButtonSymbols(QAbstractSpinBox.UpDownArrows)
        self.f_sw.valueChanged.connect(self._stroke_width)
        g.addWidget(VST.field("Grosor", self.f_sw), 0, 0)
        self.f_dash = QComboBox()
        for name, _d in DASHES:
            self.f_dash.addItem(name)
        self.f_dash.currentIndexChanged.connect(self._dash_chosen)
        g.addWidget(VST.field("Línea", self.f_dash), 0, 1)
        self.f_cap = QComboBox()
        for k, name in (("butt", "Plano"), ("round", "Redondo"), ("square", "Cuadrado")):
            self.f_cap.addItem(name, k)
        self.f_cap.currentIndexChanged.connect(lambda _: self._style("cap", self.f_cap.currentData()))
        self.f_join = QComboBox()
        for k, name in (("miter", "En pico"), ("round", "Redonda"), ("bevel", "Biselada")):
            self.f_join.addItem(name, k)
        self.f_join.currentIndexChanged.connect(lambda _: self._style("join", self.f_join.currentData()))
        g.addWidget(VST.field("Extremos", self.f_cap), 1, 0)
        g.addWidget(VST.field("Esquinas", self.f_join), 1, 1)
        self.f_rule = QComboBox()
        self.f_rule.addItem("Distinto de cero", "nonzero")
        self.f_rule.addItem("Par-impar (agujeros)", "evenodd")
        self.f_rule.currentIndexChanged.connect(lambda _: self._style("fill_rule", self.f_rule.currentData()))
        g.addWidget(VST.field("Regla de relleno", self.f_rule), 2, 0, 1, 2)
        v.addLayout(g)
        v.addStretch(1)
        host.add_panel("stroke", "Trazo", w)
        # Degradado
        w, v = VST.page()
        prow = QHBoxLayout()
        prow.setSpacing(2)
        self.paint_target = "fill"
        self.pt_btns = {}
        tg = QButtonGroup(self)
        for key, text in (("fill", "Relleno"), ("stroke", "Trazo")):
            b = QPushButton(text)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(f"Elegir tipo de pintura y degradado del {text.lower()}")
            b.clicked.connect(lambda _=False, k=key: self._set_paint_target(k))
            tg.addButton(b)
            prow.addWidget(b)
            self.pt_btns[key] = b
        self.pt_btns["fill"].setChecked(True)
        prow.addStretch(1)
        self.pk_btns = {}
        kg = QButtonGroup(self)
        for key, ic, tip in (("flat", "paint_flat", "Color plano"), ("linear", "paint_linear", "Degradado lineal"),
                             ("radial", "paint_radial", "Degradado radial")):
            b = UI.icon_button(ic, tip, checkable=True, size=16)
            b.clicked.connect(lambda _=False, k=key: self._paint_kind(k))
            kg.addButton(b)
            prow.addWidget(b)
            self.pk_btns[key] = b
        v.addLayout(prow)
        self.grad_ed = VGU.GradientEditor(self._extra_colors)
        self.grad_ed.changed.connect(lambda g, m: self._set_paint(self.paint_target, g, m))
        self.grad_ed.editOnCanvas.connect(lambda: self.canvas.set_tool("gradient"))
        v.addWidget(self.grad_ed)
        v.addStretch(1)
        host.add_panel("gradient", "Degradado", w)
        # Capas
        w, v = VST.page((6, 6, 6, 6))
        orow = QHBoxLayout()
        lab = QLabel("Opacidad")
        lab.setObjectName("vecField")
        self.f_op = QSlider(Qt.Horizontal)
        self.f_op.setRange(0, 100)
        self.f_op_lbl = QLabel("100 %")
        self.f_op_lbl.setObjectName("vecField")
        self.f_op_lbl.setFixedWidth(40)
        self.f_op.valueChanged.connect(self._opacity)
        orow.addWidget(lab)
        orow.addWidget(self.f_op, 1)
        orow.addWidget(self.f_op_lbl)
        v.addLayout(orow)
        self.tree = LayerTree(self)
        self.tree.setObjectName("vecLayers")
        self.tree.setToolTip("Arrastra para ordenar: encima o debajo de otro, sobre un grupo o capa para "
                             "meterlo dentro")
        self.tree.setColumnCount(3)
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setSelectionMode(QTreeWidget.ExtendedSelection)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.Fixed)
        self.tree.header().setSectionResizeMode(2, QHeaderView.Fixed)
        self.tree.setColumnWidth(1, 24)
        self.tree.setColumnWidth(2, 24)
        self.tree.setMinimumHeight(160)
        self.tree.itemSelectionChanged.connect(self._tree_selection)
        self.tree.itemClicked.connect(self._tree_clicked)
        self.tree.itemChanged.connect(self._tree_renamed)
        v.addWidget(self.tree, 1)
        import references_calco as RCA          # fila especial del calco: al final de Capas, no es una capa
        self.calco_row = RCA.CalcoRow()
        self.calco_row.opacityChanged.connect(self._calco_opacity)
        self.calco_row.fitRequested.connect(self.fit_calco)
        self.calco_row.removeRequested.connect(self.remove_calco)
        v.addWidget(self.calco_row)
        row = QHBoxLayout()
        row.setSpacing(2)
        import vector_technical_ui as VTEU
        for ic, tip, fn in (("plus", "Capa nueva", self.add_layer),
                            ("tec_layer", "Capa técnica nueva (mm, 1:1)", lambda: VTEU.new_layer(self)),
                            ("group", "Agrupar (Ctrl+G)", lambda: self.canvas.group()),
                            ("ungroup", "Desagrupar (Ctrl+Mayús+G)", lambda: self.canvas.ungroup()),
                            ("up", "Subir (Ctrl+])", lambda: self._reorder_tree("forward")),
                            ("down", "Bajar (Ctrl+[)", lambda: self._reorder_tree("backward")),
                            ("trash", "Borrar", self._delete_from_tree)):
            b = UI.icon_button(ic, tip, size=16)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        host.add_panel("layers", "Capas", w, scroll=False)
        # Transformar
        w, v = VST.page()
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        self.f_x, self.f_y, self.f_w, self.f_h = _spin(), _spin(), _spin(0, 1e6), _spin(0, 1e6)
        self.f_rot = _spin(-360, 360, 1, "°")
        self.f_rot.setToolTip("Gira lo elegido este ángulo (Intro)")
        self.c_ratio = QToolButton()
        self.c_ratio.setObjectName("iconBtn")
        self.c_ratio.setIcon(I.icon("lock", 14))
        self.c_ratio.setCheckable(True)
        self.c_ratio.setToolTip("Mantener la proporción al cambiar An o Al")
        g.addWidget(VST.field("X", self.f_x), 0, 0)
        g.addWidget(VST.field("Y", self.f_y), 0, 1)
        g.addWidget(VST.field("An", self.f_w), 1, 0)
        g.addWidget(VST.field("Al", self.f_h), 1, 1)
        g.addWidget(self.c_ratio, 1, 2, Qt.AlignBottom)
        g.addWidget(VST.field("Girar", self.f_rot), 2, 0)
        fl = QHBoxLayout()
        b_fh = UI.icon_button("flip_h", "Voltear en horizontal")
        b_fh.clicked.connect(lambda: self._do("Voltear", lambda tx: VO.flip(tx, self.doc, self.canvas.sel, "h")))
        b_fv = UI.icon_button("flip_v", "Voltear en vertical")
        b_fv.clicked.connect(lambda: self._do("Voltear", lambda tx: VO.flip(tx, self.doc, self.canvas.sel, "v")))
        fl.addWidget(b_fh)
        fl.addWidget(b_fv)
        fl.addStretch(1)
        g.addLayout(fl, 2, 1, Qt.AlignBottom)
        v.addLayout(g)
        v.addStretch(1)
        self.f_x.valueChanged.connect(lambda val: self._set_box(x=val))
        self.f_y.valueChanged.connect(lambda val: self._set_box(y=val))
        self.f_w.valueChanged.connect(lambda val: self._set_box(w=val))
        self.f_h.valueChanged.connect(lambda val: self._set_box(h=val))
        self.f_rot.valueChanged.connect(self._rotate_typed)
        self.tf_page = w
        host.add_panel("transform", "Transformar", w)
        # Historial
        self.history_panel = VST.HistoryPanel()
        self.history_panel.jump.connect(self._history_jump)
        host.add_panel("history", "Historial", self.history_panel, scroll=False)
        # Navegador
        self.nav_panel = VST.NavigatorPanel(self.canvas, self._paint_thumb)
        host.add_panel("nav", "Navegador", self.nav_panel, scroll=False)
        # Exportar (modo Exportar)
        self.export_panel = VST.ExportPanel()
        self.export_panel.chooseFolder.connect(self._export_folder)
        self.export_panel.exportRequested.connect(self.export_batch)
        host.add_panel("export", "Exportación", self.export_panel)
        # Pinceles
        self.brush_panel = VST.BrushPanel()
        self.brush_panel.changed.connect(lambda b: self._brush_set(merge="b-panel", **b))
        host.add_panel("brushes", "Pinceles", self.brush_panel)
        VHK.add_panels(self, host)   # Símbolos, Efectos, Pinceles de pintura y el ancho del trazo en «Trazo»
        self._brush_set(record=False, **self._saved_brush())

    @staticmethod
    def _paint_thumb(doc, p, m) -> None:
        p.save()
        p.setTransform(VR.qtransform(m))
        VR.paint_document(p, doc)
        p.restore()

    # ------------------------------------------------------------------ modos
    def set_persona(self, key: str) -> None:
        if key not in VST.PERSONAS:
            return
        if self.persona:
            self.ui_state.setdefault("layouts", {})[self.persona] = self.host.state()
        first = not self.persona
        self.persona = key
        self.ui_state["persona"] = key
        p = VST.PERSONAS[key]
        self.persona_btn[key].setChecked(True)
        allowed = p["tools"]
        for b in self.tool_groups:
            ok = [t for t in b.tools if allowed is None or t in allowed]
            b.setVisible(bool(ok))
            if b.menu():
                for a, t in zip(b.menu().actions(), b.tools):
                    a.setVisible(t in ok)
            if ok and b.current not in ok:
                b.show_tool(ok[0])
        if allowed is not None and self.canvas.tool not in allowed:
            self.canvas.set_tool(allowed[0])
        saved = self.ui_state.get("layouts", {}).get(key)
        if not (saved and self.host.restore(saved)):
            self.host.arrange(p["docks"])
        own = {k for q in VST.PERSONAS.values() for k in q.get("own", ())}
        for k in own - set(p.get("own", ())):  # paneles propios de otro modo
            self.host.docks[k].hide()
        if key == "export":
            self.export_panel.set_doc(self.doc)
            if not self.export_panel.folder.text():
                self.export_panel.folder.setText(self.ui_state.get("export_dir", ""))
        if not first:
            self.st_msg.setText(f"Modo {p['name']}")
        VST.save_ui_state(self.ui_path, self.ui_state)

    # ------------------------------------------------------------------ pincel
    def _saved_brush(self) -> dict:
        import vector_brush as VB
        b = dict(VB.PRESETS[VB.DEFAULT], key=VB.DEFAULT, opacity=1.0)
        saved = self.ui_state.get("brush")
        if isinstance(saved, dict):
            b.update({k: v for k, v in saved.items() if k in b or k in VB.PARAM_KEYS})
        return b

    def _raster_ui(self) -> None:
        rt = self.canvas.raster
        for w, v in ((self.r_size, rt.brush["size"]), (self.r_op, round(rt.brush.get("opacity", 1) * 100)),
                     (self.r_flow, round(rt.brush.get("flow", 1) * 100))):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        i = self.r_preset.findData(rt.brush_key)
        if i >= 0:
            self.r_preset.setCurrentIndex(i)

    def _raster_set(self, key=None, **kw) -> None:
        rt = self.canvas.raster
        if key:
            rt.set_brush(key)
            self._raster_ui()
            return
        if "size" in kw:
            rt.set_size(kw.pop("size"))
        rt.brush.update(kw)
        self.canvas.update()

    def _brush_ui(self, b: dict) -> None:
        """Pone los valores en la barra de contexto y el panel sin disparar cambios."""
        ws = (self.b_preset, self.b_size, self.b_stab, self.b_op)
        for w in ws:
            w.blockSignals(True)
        i = self.b_preset.findData(b.get("key"))
        if i >= 0:
            self.b_preset.setCurrentIndex(i)
        self.b_size.setValue(float(b.get("size", 1.0)))
        self.b_stab.setValue(int(b.get("stab", 0)))
        self.b_op.setValue(round(float(b.get("opacity", 1.0)) * 100))
        for w in ws:
            w.blockSignals(False)
        self.brush_panel.set_brush(dict(self.canvas.brush, **{k: b[k] for k in b if k in self.canvas.brush}))

    def _brush_keys(self) -> None:
        """[ y ] cambiaron un tamaño en el lienzo."""
        c = self.canvas
        if c.tool == "brush":
            self._brush_set(record=True, size=c.brush["size"])
        else:
            for w, v in ((self.e_size, c.erase_size), (self.w_size, c.width_size)):
                w.blockSignals(True)
                w.setValue(v)
                w.blockSignals(False)

    def _erase_mode(self, key: str) -> None:
        self.canvas.erase_mode = key
        for k, b in self.e_mode.items():
            b.setChecked(k == key)

    def simplify(self) -> None:
        k = self.canvas.simplify_selection(self.s_tol.value())
        self.st_msg.setText(f"Simplificados: {k}" if k else "Nada que simplificar (elige trazos de pincel o "
                                                            "trazados)")

    def _brush_preset(self, key: str) -> None:
        import vector_brush as VB
        self._brush_set(merge="b-preset", **dict(VB.PRESETS[key], key=key, opacity=self.canvas.brush.get("opacity",
                                                                                                          1.0)))

    def _brush_set(self, merge: str = "", record: bool = True, **kw) -> None:
        """Cambia el pincel activo y, si hay trazos de pincel elegidos, también esos trazos."""
        import vector_brush as VB
        c = self.canvas
        changed = {k for k, v in kw.items() if c.brush.get(k) != v}
        c.set_brush(**kw)
        self._brush_ui(c.brush)
        self.ui_state["brush"] = {k: v for k, v in c.brush.items() if k != "name"}
        if record:
            VST.save_ui_state(self.ui_path, self.ui_state)
        if c.sel and self.doc is not None and any(n.get("type") == "brush" for n in VO.leaves(self.doc, c.sel)):
            if not changed:
                return
            prm = VB.node_brush(c.brush) if (changed & set(VB.PARAM_KEYS + ("key",))) else None
            size = c.brush["size"] if "size" in changed else None
            op = c.brush["opacity"] if "opacity" in changed else None
            c.do("Pincel", lambda tx: VO.set_brush(tx, self.doc, c.sel, prm, size, op), merge=merge)

    def reset_panels(self) -> None:
        """Vuelve a la distribución de paneles de fábrica del modo actual."""
        self.ui_state.get("layouts", {}).pop(self.persona, None)
        self.host.arrange(VST.PERSONAS[self.persona]["docks"])
        VST.save_ui_state(self.ui_path, self.ui_state)

    def _export_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Carpeta de destino", self.export_panel.folder.text() or
                                             os.path.expanduser("~"))
        if d:
            self.export_panel.folder.setText(d)
            self.ui_state["export_dir"] = d
            VST.save_ui_state(self.ui_path, self.ui_state)

    def export_batch(self, opts: dict) -> list[str]:
        """Modo Exportar: cada mesa elegida en cada formato y tamaño, a la carpeta. No pisa nada sin avisar."""
        folder = opts["folder"]
        jobs = VST.export_names(self.doc, opts)
        if not jobs or not folder:
            return []
        import free_export as FE
        import free_export_ui as FEU
        if any(fmt != "png" for _n, _k, fmt, _s in jobs) and FEU.deny_path(self, "vector", "x.svg"):
            return []                     # versión gratuita (D-274): en imagen, a 2048 px
        if not FEU.ask(self, "vector"):
            return []
        clash = [n for n, *_ in jobs if os.path.exists(os.path.join(folder, n))]
        if clash and QMessageBox.question(
                self, "Exportar", f"Ya hay {len(clash)} archivo(s) con esos nombres en la carpeta "
                f"(«{clash[0]}»…). ¿Reemplazarlos?") != QMessageBox.Yes:
            return []
        done = []
        try:
            for name, k, fmt, scale in jobs:
                p = os.path.join(folder, name)
                if fmt == "png":
                    VR.export_png(self.doc, p, k, scale, opts["transparent"])
                else:
                    VS.export_svg(self.doc, p, k, True, True, opts["outline"])
                done.append(p)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Exportar", f"No se pudo exportar:\n{claro(e)}")
        FE.finish("vector", done)
        self.export_panel.summary.setText(f"{len(done)} archivo(s) en {folder}")
        self.st_msg.setText(f"Exportados {len(done)} archivo(s)")
        return done

    # ------------------------------------------------------------------ color y muestras
    def _color_from_panel(self, target: str, value, merge: str) -> None:
        if target == "stroke":
            self._stroke_color(value, merge)
        else:
            self._style("fill", value, merge=("fill-" + merge) if merge else "")
        if not merge:
            self._refresh_panels()

    def _fill_pattern(self, pid: str) -> None:
        import vector_pattern_ui as VPTU
        VPTU.fill(self, pid)

    def _add_swatch(self) -> None:
        c = self.color_panel.current_hex()
        sw = list(self.doc.get("swatches", []))
        if c in sw:
            return
        self._do("Muestra", lambda tx: tx.set(self.doc, "swatches", sw + [c]))
        self.swatch_panel.set_doc(self.doc)

    def _remove_swatch(self, c: str) -> None:
        sw = [x for x in self.doc.get("swatches", []) if x != c]
        self._do("Quitar muestra", lambda tx: tx.set(self.doc, "swatches", sw))
        self.swatch_panel.set_doc(self.doc)

    def _stroke_width(self, val: float) -> None:
        if abs(self.c_sw.value() - val) > 1e-9:
            self.c_sw.blockSignals(True)
            self.c_sw.setValue(val)
            self.c_sw.blockSignals(False)
        self._style("stroke_w", VSYU.to_px(self.doc, val), merge="sw")  # el campo va en la unidad del documento

    def _history_jump(self, n: int) -> None:
        h = self.history
        while len(h.undo_stack) > n and h.can_undo():
            h.undo()
        while len(h.undo_stack) < n and h.can_redo():
            h.redo()
        self.canvas.touch()

    def _status_bar(self) -> QFrame:
        f = QFrame()
        f.setObjectName("vecStatus")
        f.setFixedHeight(26)
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 0, 12, 0)
        self.st_msg = QLabel("")
        self.st_msg.setObjectName("muted")
        self.st_pos = QLabel("")
        self.st_pos.setObjectName("muted")
        self.st_sel = QLabel("")
        self.st_sel.setObjectName("muted")
        h.addWidget(self.st_msg, 1)
        h.addWidget(self.st_sel)
        h.addSpacing(16)
        h.addWidget(self.st_pos)
        return f

    def _shortcuts(self) -> None:
        """Teclas de la ventana desde el registro común con las del perfil de atajos en vigor (`AB.keys_for`).
        Las herramientas las lee el lienzo (`VC.tool_keys`); Supr/Retroceso, flechas, Intro y Esc también."""
        from actions import bind as AB
        from actions import registry as R
        import vector_actions as VA
        R.load_builtin()
        h = VA.handlers(self)
        for a in R.actions("vector"):
            if a.kind in ("tool", "gesture") or a.id == "vector.edit.delete" or a.id not in h:
                continue
            for k in AB.keys_for(a.id):
                s = QShortcut(QKeySequence(k), self, h[a.id])
                s.setContext(Qt.WidgetWithChildrenShortcut)

    # ------------------------------------------------------------------ documento
    def _recent(self) -> list[str]:
        try:
            fs = [os.path.join(self.dir, f) for f in os.listdir(self.dir) if f.endswith(VM.EXT)]
        except OSError:
            return []
        return sorted(fs, key=os.path.getmtime, reverse=True)

    def _fill_file_menu(self) -> None:
        m = self.file_menu
        m.clear()
        m.addAction(I.icon("plus", 16), "Nuevo…  (Ctrl+N)", self.new_document)
        m.addAction(I.icon("folder", 16), "Abrir…", self.open_dialog)
        rec = m.addMenu("Recientes")
        for p in self._recent()[:12]:
            rec.addAction(os.path.splitext(os.path.basename(p))[0], lambda p=p: self.open_path(p))
        rec.setEnabled(bool(rec.actions()))
        m.addSeparator()
        m.addAction(I.icon("save", 16), "Guardar  (Ctrl+S)", self.save)
        m.addAction("Guardar como…  (Ctrl+Mayús+S)", self.save_as)
        m.addAction("Duplicar el documento", self.duplicate_document)
        m.addSeparator()
        m.addAction(I.icon("vector", 16), "Importar SVG…  (Ctrl+Mayús+I)", self.import_dialog)
        m.addAction(I.icon("image", 16), "Colocar imagen…", self.place_image_dialog)
        m.addAction(I.icon("wand", 16), self._vectorize_label() + "  (Ctrl+Mayús+T)", self.convert_to_vector)
        m.addSeparator()
        m.addAction(I.icon("export", 16), "Exportar…  (Ctrl+E)", self.export_dialog)
        VHK.fill_file_extras(self, m)   # Exportar PDF…, Exportar EPS / PS / DXF…
        m.addSeparator()
        m.addAction(I.icon("open", 16), "Abrir la carpeta de documentos", self._open_dir)
        m.addAction(I.icon("trash", 16), "Borrar este documento…", self.delete_document)

    VIEW_ITEMS = (("rulers", "Reglas", "Ctrl+R"), ("guides", "Ver las guías", "Ctrl+Alt+R"),
                  ("lock_guides", "Bloquear las guías", ""), ("grid", "Cuadrícula", "Ctrl+'"),
                  ("snap", "Imán", "Ctrl+U"), ("snap_points", "Imán a nodos y objetos", ""),
                  ("snap_grid", "Imán a la cuadrícula", "Ctrl+Shift+'"))

    def _fill_view_menu(self) -> None:
        m = self.view_menu
        m.clear()
        c = self.canvas
        for k, (key, text, sc) in enumerate(self.VIEW_ITEMS):
            if key in ("grid", "snap"):
                m.addSeparator()
            a = m.addAction(text + (f"  ({sc.replace('Shift', 'Mayús')})" if sc else ""),
                            lambda key=key: self.toggle_view(key))
            a.setCheckable(True)
            a.setChecked(bool(c.view_opt(key)))
            if key in ("snap_points", "snap_grid"):
                a.setEnabled(bool(c.view_opt("snap")))
        m.addSeparator()
        m.addAction("Guías en lo elegido (o en la mesa)", c.guides_from_selection)
        m.addAction("Borrar todas las guías", c.clear_guides).setEnabled(bool(self.doc.get("guides")))
        a = m.addAction("Cuadrícula isométrica", self.toggle_iso_grid)
        a.setCheckable(True)
        a.setChecked(self.doc["grid"].get("kind") == "iso")
        m.addAction("Opciones de la cuadrícula…", self.grid_dialog)
        m.addSeparator()
        m.addAction("Girar la vista 15° a la izquierda  (Ctrl+Alt+←)", lambda: c.rotate_view(-15))
        m.addAction("Girar la vista 15° a la derecha  (Ctrl+Alt+→)", lambda: c.rotate_view(15))
        m.addAction(f"Enderezar la vista  (Ctrl+Alt+0){'' if not c.rotation else f' · ahora {c.rotation:+.0f}°'}",
                    lambda: c.set_rotation(0)).setEnabled(bool(c.rotation))
        m.addSeparator()
        VSYU.add_unit_menu(self, m)
        pm = m.addMenu("Paneles")
        for key, d in self.host.docks.items():
            a = pm.addAction(d.windowTitle(), lambda d=d: (d.setVisible(not d.isVisible()), d.raise_()))
            a.setCheckable(True)
            a.setChecked(d.isVisible())
        pm.addSeparator()
        pm.addAction("Restablecer los paneles de este modo", self.reset_panels)
        m.addSeparator()
        hint = m.addAction("Arrastra desde una regla para crear una guía; suéltala en la regla para quitarla. "
                           "Doble clic en una guía: posición exacta. Ctrl al arrastrar: sin imán.")
        hint.setEnabled(False)

    def set_perspective(self, mode) -> None:
        self.canvas.set_perspective(mode)
        self._sync_persp()
        self.st_msg.setText("Sin perspectiva" if mode is None else f"Perspectiva de {VPE.MODES[mode]}: arrastra los "
                            "puntos de fuga con la herramienta de perspectiva (Mayús+P)")

    def _sync_persp(self) -> None:
        c = self.canvas
        per = VPE.normalize(self.doc.get("perspective")) if self.doc else None
        for m, b in self.p_mode.items():
            b.setChecked(per is not None and per["mode"] == m)
        for w, key in ((self.p_show, "persp"), (self.p_snap, "persp_snap")):
            w.blockSignals(True)
            w.setChecked(bool(c.view_opt(key)))
            w.blockSignals(False)

    def _fill_persp_menu(self) -> None:
        m = self.persp_menu
        m.clear()
        c = self.canvas
        per = VPE.normalize(self.doc.get("perspective")) if self.doc else None
        a = m.addAction("Sin perspectiva", lambda: self.set_perspective(None))
        a.setCheckable(True)
        a.setChecked(per is None)
        for mode, name in VPE.MODES.items():
            a = m.addAction(name, lambda mode=mode: self.set_perspective(mode))
            a.setCheckable(True)
            a.setChecked(per is not None and per["mode"] == mode)
        m.addSeparator()
        for key, text in (("persp", "Ver las reglas"), ("persp_snap", "Los trazos siguen la perspectiva")):
            a = m.addAction(text, lambda key=key: (c.set_view_opt(key, not c.view_opt(key)), self._sync_persp()))
            a.setCheckable(True)
            a.setChecked(bool(c.view_opt(key)))
            a.setEnabled(per is not None)
        m.addAction("Mover los puntos de fuga  (Mayús+P)", lambda: c.set_tool("perspective")).setEnabled(
            per is not None)
        m.addSeparator()
        hint = m.addAction("Línea, pluma, lápiz y pincel van hacia los puntos de fuga; Ctrl al dibujar: libre.")
        hint.setEnabled(False)

    def toggle_view(self, key: str) -> None:
        c = self.canvas
        c.set_view_opt(key, not c.view_opt(key))
        names = {k: t for k, t, _ in self.VIEW_ITEMS}
        self.st_msg.setText(f"{names[key]}: {'sí' if c.view_opt(key) else 'no'}")

    # ------------------------------------------------------------------ calco (referencias de apoyo)
    def calco(self):
        return (self.doc.get("view") or {}).get("calco") if self.doc else None

    def _calco_page(self) -> list:
        c = self.canvas
        k = c.current_artboard()
        if k >= 0:
            a = self.doc["artboards"][k]
            return [a["x"], a["y"], a["w"], a["h"]]
        x0, y0 = c.to_world(0, 0)
        x1, y1 = c.to_world(c.width(), c.height())
        return [min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)]

    def set_calco(self, path: str, ref: str = "") -> None:
        """La referencia como calco bajo el lienzo, encajada en la mesa actual (`references_ui.calcoRequested`)."""
        import references_calco as RCA
        if not path or not os.path.isfile(path) or self.doc is None:
            return
        self.canvas.set_view_opt("calco", RCA.make(path, ref, self._calco_page()))
        self.calco_row.show_for(self.calco())

    def _calco_opacity(self, op: float) -> None:
        c = self.calco()
        if c:
            self.canvas.set_view_opt("calco", dict(c, opacity=op))

    def fit_calco(self) -> None:
        import references_calco as RCA
        c = self.calco()
        if c:
            self.canvas.set_view_opt("calco", RCA.fit(c, self._calco_page()))

    def remove_calco(self) -> None:
        if self.calco():
            self.canvas.set_view_opt("calco", None)
        self.calco_row.show_for(None)

    def _view_options_changed(self) -> None:
        self.b_snap.setChecked(bool(self.canvas.view_opt("snap")))
        self.history.dirty = True  # se guarda con el documento, aunque no se deshace
        if not self._loading:
            self.save_timer.start()

    def toggle_iso_grid(self) -> None:
        """De cuadrada a isométrica y al revés; si no se veía, se enseña."""
        g = self.doc["grid"]
        on = g.get("kind") != "iso" or not self.canvas.view_opt("grid")
        self._do("Cuadrícula", lambda tx: tx.set(self.doc, "grid", dict(g, kind="iso" if on else "rect")))
        self.canvas.set_view_opt("grid", True)

    def grid_dialog(self) -> None:
        import vector_grid as VGR
        g = VGR.normalize(self.doc.get("grid"))
        dlg = QDialog(self)
        dlg.setWindowTitle("Cuadrícula")
        f = QFormLayout(dlg)
        size = QDoubleSpinBox()
        size.setRange(0.1, 10000)
        size.setDecimals(2)
        size.setSuffix(" px")
        size.setValue(g["size"])
        every = QSpinBox()
        every.setRange(1, 100)
        every.setValue(int(g["every"]))
        kind = QComboBox()
        for k, text in VGR.KINDS:
            kind.addItem(text, k)
        kind.setCurrentIndex(kind.findData(g["kind"]))
        angle = QComboBox()
        for v, text in VGR.ANGLES:
            angle.addItem(text, v)
        i = next((i for i, (v, _) in enumerate(VGR.ANGLES) if abs(v - g["angle"]) < 0.01), -1)
        if i < 0:
            angle.addItem(f"{coma(g['angle']):g}°", g["angle"])
            i = angle.count() - 1
        angle.setCurrentIndex(i)
        kind.currentIndexChanged.connect(lambda: angle.setEnabled(kind.currentData() == "iso"))
        angle.setEnabled(g["kind"] == "iso")
        self._grid_dlg = dlg
        dlg.kind, dlg.angle, dlg.size_px = kind, angle, size
        f.addRow("Forma", kind)
        f.addRow("Inclinación", angle)
        f.addRow("Lado de la celda", size)
        f.addRow("Línea marcada cada", every)
        show = QCheckBox("Ver la cuadrícula")
        show.setChecked(bool(self.canvas.view_opt("grid")))
        f.addRow("", show)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        new = dict(g, size=float(size.value()), every=int(every.value()), kind=kind.currentData(), angle=angle.currentData())
        if new != g:
            self._do("Cuadrícula", lambda tx: tx.set(self.doc, "grid", new))
        if show.isChecked() != bool(self.canvas.view_opt("grid")):
            self.canvas.set_view_opt("grid", show.isChecked())

    def _open_dir(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.dir))

    def _unique_path(self, name: str) -> str:
        base = "".join(ch for ch in name if ch not in '<>:"/\\|?*').strip() or "Sin título"
        p = os.path.join(self.dir, base + VM.EXT)
        k = 2
        while os.path.exists(p):
            p = os.path.join(self.dir, f"{base} {k}{VM.EXT}")
            k += 1
        return p

    def set_document(self, doc: dict, path: str) -> None:
        self.save_now()
        self._loading = True
        self.doc = doc
        self.path = path
        self.history.clear()
        self.canvas.set_document(doc, self.history)
        self.name_edit.setText(doc.get("name", ""))
        self._loading = False
        self._rebuild_tree()
        self._refresh_panels()
        self._history_changed()
        self._set_swatches()
        self.calco_row.show_for(self.calco())
        self.export_panel.set_doc(doc)
        self.nav_panel.doc_changed()
        self.b_snap.setChecked(bool(self.canvas.view_opt("snap")))
        VSYU.apply_unit(self)

    def new_document(self, ask: bool = True) -> None:
        w, h = 1080, 1080
        if ask:
            items = [f"{n}  ({round(a)} × {round(b)})" for n, a, b in VM.ARTBOARD_PRESETS]
            it, ok = QInputDialog.getItem(self, "Documento nuevo", "Tamaño de la mesa de trabajo", items, 3, False)
            if not ok:
                return
            _n, w, h = VM.ARTBOARD_PRESETS[items.index(it)]
        doc = VM.new_document(w, h, "Sin título")
        path = self._unique_path("Sin título")
        doc["name"] = os.path.splitext(os.path.basename(path))[0]
        self.set_document(doc, path)

    def open_dialog(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir", self.dir,
                                           "Documentos, PDF, Illustrator, SVG, DXF y DWG "
                                           "(*.pfvector *.pdf *.ai *.svg *.dxf *.dwg);;"
                                           "PhootFlow Vector (*.pfvector);;PDF e Illustrator (*.pdf *.ai);;SVG (*.svg);;"
                                           "DXF y DWG (*.dxf *.dwg)")
        if p:
            self.open_path(p)

    def open_pdf_dialog(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Abrir PDF o Illustrator", "", "PDF e Illustrator (*.pdf *.ai)")
        if p:
            self.open_path(p)

    def open_path(self, p: str, quiet: bool = False) -> bool:
        if p.lower().endswith((".pdf", ".ai", ".eps")):  # documento nuevo, con su informe (D-431)
            import vector_pdf_open_ui as VPO
            return VPO.open_in_vector(self, p)
        if p.lower().endswith((".dxf", ".dwg")):        # en capas técnicas, con su informe (D-216, pieza 6)
            import vector_technical_dxf_ui as VDU
            return VDU.open_dxf(self, p)
        try:
            if p.lower().endswith(".svg"):
                doc, rep = VS.open_svg_as_document(p)
                self.set_document(doc, self._unique_path(doc["name"]))
                self.history.dirty = True
                self.save_now()
                self.st_msg.setText(f"SVG abierto: {rep.summary()}")
            else:
                import vector_raster as VRA
                doc = VRA.claim(VM.load(p), p)
                why = VRA.problems(doc)
                self.set_document(doc, p)
                self.paint_problem = why                     # Ilustración lo dice con sus palabras
                if why:
                    self.st_msg.setText(why)
            return True
        except (OSError, ValueError, SyntaxError) as e:
            if not quiet:
                why = str(e) if isinstance(e, OSError) else "Está dañado o no es un dibujo de VECTOR ni un SVG."
                QMessageBox.warning(self, "Vector", f"No se pudo abrir «{os.path.basename(p)}».\n{why}")
            return False

    def _autosave(self) -> None:
        if not self.saver.start():
            self.save_now()

    def _saved_by_turns(self, parts: list) -> None:
        """El texto del dibujo ya está hecho (`vector_big.Saver`): al disco."""
        import vector_big as VBG
        try:
            VBG.write(parts, self.path)
            self.history.mark_saved()
            self.st_msg.setText("Guardado")
            _backup(self.path, "vector", self.cfg_dir)
        except OSError as e:
            self.st_msg.setText(f"No se pudo guardar: {claro(e)}")

    def save_now(self) -> None:
        self.saver.stop()
        if not self.path or not self.history.dirty:
            return
        if self.canvas.is_big():
            import vector_big as VBG
            parts = VBG.text(self.doc)
            if parts is not None:
                self._saved_by_turns(parts)
                return
        try:
            import vector_raster as VRA
            VRA.save_all(self.doc, VRA.home_for(self.path, os.path.join(self.dir, "recursos")), self.path)  # teselas cambiadas de la pintura
            VM.save(self.doc, self.path)
            self.history.mark_saved()
            self.st_msg.setText("Guardado")
            _backup(self.path, "vector", self.cfg_dir)
        except OSError as e:
            self.st_msg.setText(f"No se pudo guardar: {claro(e)}")

    def save(self) -> None:
        """Ctrl+S: guarda y siempre contesta. Un dibujo nuevo sin tocar también se escribe si lo pides."""
        if self.path and not self.history.dirty and os.path.exists(self.path):
            self.st_msg.setText("Ya estaba guardado")
            return
        self.history.dirty = True
        if self.path and self.canvas.is_big() and self.saver.start():
            self.st_msg.setText("Guardando…")
            return
        self.save_now()

    def save_as(self) -> None:
        p, _ = QFileDialog.getSaveFileName(self, "Guardar como", self._unique_path(self.doc.get("name", "")),
                                           "PhootFlow Vector (*.pfvector)")
        if not p:
            return
        if not p.lower().endswith(VM.EXT):
            p += VM.EXT
        self.path = p
        self.history.dirty = True
        self.save_now()

    def duplicate_document(self) -> None:
        import vector_raster as VRA
        self.save_now()
        if self.path and self.history.dirty:          # no se pudo guardar (ya lo dice abajo): la copia saldría sin lo último
            return
        doc, made = copy.deepcopy(self.doc), []
        doc["name"] = self.doc.get("name", "") + " (copia)"
        path = self._unique_path(doc["name"])
        try:
            VRA.separate(doc, path, made=made)
        except OSError as e:
            for d in made:
                shutil.rmtree(d, True)
            self.st_msg.setText(f"No se pudo duplicar: {claro(e)}")
            return
        self.set_document(doc, path)
        self.history.dirty = True
        self.save_now()

    def delete_document(self) -> None:
        if QMessageBox.question(self, "Vector", f"¿Borrar «{self.doc.get('name', '')}»? Va a la Papelera.") \
                != QMessageBox.Yes:
            return
        p = self.path
        self.path = ""
        if p and os.path.exists(p):
            import engine as E
            try:
                E.send_to_trash([p])
            except OSError as e:
                QMessageBox.warning(self, "Vector", claro(e))
                self.path = p
                return
        rest = self._recent()
        if rest:
            self.open_path(rest[0])
        else:
            self.new_document(ask=False)

    def _rename(self) -> None:
        name = self.name_edit.text().strip()
        if name and name != self.doc.get("name"):
            self._do("Nombre", lambda tx: tx.set(self.doc, "name", name))

    def shutdown(self) -> None:
        if self.persona:
            self.ui_state.setdefault("layouts", {})[self.persona] = self.host.state()
            VST.save_ui_state(self.ui_path, self.ui_state)
        self.save_timer.stop()
        self.save_now()

    # ------------------------------------------------------------------ importar / exportar
    def import_dialog(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Importar SVG o imagen", "",
                                           "SVG e imágenes (*.svg *.png *.jpg *.jpeg *.webp *.gif *.bmp *.tif *.tiff)")
        if p:
            self._files_dropped([p], None, None)

    def place_image_dialog(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Colocar imagen", "",
                                           "Imágenes (*.png *.jpg *.jpeg *.webp *.gif *.bmp *.tif *.tiff)")
        if p:
            self._files_dropped([p], None, None)

    # ------------------------------------------------------------------ convertir en vector (AI CORE)
    def _selected_image(self) -> dict | None:
        sel = self.canvas.selected_nodes()
        if len(sel) == 1 and sel[0].get("type") == "image" and os.path.isfile(sel[0].get("href", "")):
            return sel[0]
        return None

    def _vectorize_label(self) -> str:
        return "Convertir la imagen en vector…" if self._selected_image() else "Convertir una imagen en vector…"

    def convert_to_vector(self) -> None:
        """Imagen seleccionada (o una del disco) → diálogo común «Convertir en vector» → trazados editables en el
        documento. El original no se toca; «Sustituir» solo si se pide, y se deshace con Ctrl+Z."""
        import vectorize_ui as VU
        img = self._selected_image()
        if img is not None:
            src = img["href"]
            actions = (("insert", "Insertar encima"), ("replace", "Sustituir la imagen"))
            origin = {"node": img["id"], "document": self.path}
        else:
            src, _ = QFileDialog.getOpenFileName(self, "Convertir en vector", "",
                                                 "Imágenes (*.png *.jpg *.jpeg *.webp *.gif *.bmp *.tif *.tiff "
                                                 "*.arw *.nef *.cr2 *.cr3 *.dng *.raf *.orf *.rw2 *.heic *.avif)")
            if not src:
                return
            actions = (("insert", "Insertar en el documento"),)
            origin = {"document": self.path}
        action, job_id = VU.convert_to_vector(self, src, "vector", actions, origin=origin)
        if action:
            self.insert_vectorized(job_id, replace=img if action == "replace" else None, over=img)

    def insert_vectorized(self, job_id: str, replace: dict | None = None, over: dict | None = None) -> str | None:
        """Coloca el resultado de un trabajo del motor como grupo nativo: encima de la imagen `over` (mismo
        tamaño y sitio) o, sin ella, centrado en la vista y encajado en la mesa de trabajo."""
        from ai_core.vectorize import engine as VE
        from ai_core.vectorize import profiles as P
        eng = VE.get_engine()
        try:
            g, rep = eng.import_as(job_id, "vector_nodes", module="vector")
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Convertir en vector", claro(e))
            return None
        rec = eng.record(job_id) or {}
        g["name"] = f"Vectorizado · {P.get(rec.get('profile', P.DEFAULT)).name}"
        g["vectorized"] = {"job": job_id, "source": rec.get("source", {}).get("path", ""),
                           "profile": rec.get("profile"), "provider": rec.get("provider")}
        g.pop("_size", None)
        c = self.canvas
        if over is not None:
            _n, par, idx = VM.find(self.doc, over["id"])
            parent_id, index = par["id"], idx + 1
            target = VG.world_bbox(self.doc, over["id"])
            Pm = VG.parent_matrix(self.doc, over["id"])
        else:
            parent_id, index = c.active_layer, None
            lay, _, _ = VM.find(self.doc, c.active_layer)
            Pm = lay.get("transform", VM.IDENTITY)
            wx, wy = c.to_world(c.width() / 2, c.height() / 2)
            k = c.current_artboard()
            if k >= 0:
                a = self.doc["artboards"][k]
                tw, th = a["w"] * 0.8, a["h"] * 0.8
            else:
                tw = th = 800.0
            target = (wx - tw / 2, wy - th / 2, wx + tw / 2, wy + th / 2)

        def fn(tx):
            g["transform"] = VG.mul(VG.inv(Pm), g.get("transform", VM.IDENTITY))
            VO.add_node(tx, self.doc, g, parent_id, index)
            b = VG.world_bbox(self.doc, g["id"])
            if b and target and b[2] > b[0] and b[3] > b[1]:
                s = min((target[2] - target[0]) / (b[2] - b[0]), (target[3] - target[1]) / (b[3] - b[1]))
                if over is None:
                    s = min(1.0, s)
                M = VG.mul_all(VG.translate((target[0] + target[2]) / 2, (target[1] + target[3]) / 2),
                               VG.scale(s), VG.translate(-(b[0] + b[2]) / 2, -(b[1] + b[3]) / 2))
                VO.transform_world(tx, self.doc, [g["id"]], M, bake=False)
            if replace is not None:
                VO.delete(tx, self.doc, [replace["id"]])
        c.do("Convertir en vector", fn)
        c.set_selection([g["id"]])
        msg = "Vectorizado: " + rep.summary()
        if rep.ignored:
            msg += " (lo ignorado no se edita aquí; el SVG completo queda en el trabajo)"
        self.st_msg.setText(msg)
        return g["id"]

    def _store_asset(self, path: str) -> str:
        """Copia la imagen junto a los documentos: así el documento no se rompe si mueves el original."""
        d = os.path.join(self.dir, "recursos")
        os.makedirs(d, exist_ok=True)
        h = hashlib.sha1()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        dst = os.path.join(d, h.hexdigest()[:12] + "_" + os.path.basename(path))
        if not os.path.exists(dst):
            shutil.copy2(path, dst)
        return dst

    def _files_dropped(self, paths: list, wx, wy) -> None:
        c = self.canvas
        if wx is None:
            wx, wy = c.to_world(c.width() / 2, c.height() / 2)
        new = []
        msgs = []
        for p in paths:
            ext = os.path.splitext(p)[1].lower()
            try:
                if ext == ".svg":
                    g, rep = VS.import_svg_file(p)
                    g["name"] = os.path.splitext(os.path.basename(p))[0]
                    new.append(g)
                    msgs.append(rep.summary())
                elif ext == VM.EXT:
                    import vector_hooks as VHK
                    has = any(lay.get("children") for lay in VM.layers(self.doc)) if self.doc else False
                    if not has or os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(self.path or "")):
                        self.open_path(p)            # documento vacío (o el mismo): se abre
                        return
                    VHK.place_drawing(self, p, wx, wy)   # con dibujo: su contenido se pega donde se suelta
                    continue
                elif ext in (".pdf", ".ai", ".eps"):     # como un dibujo: vacío se abre; si no, una página donde se suelta
                    import vector_pdf_open_ui as VPO
                    if not any(lay.get("children") for lay in VM.layers(self.doc)):
                        self.open_path(p)
                        return
                    VPO.place_in_vector(self, p, wx, wy)
                    continue
                elif ext in (".dxf", ".dwg"):            # siempre en un documento nuevo: sus medidas y sus capas son las del plano
                    self.open_path(p)
                    return
                elif ext in IMG_EXT:
                    import references_calco as RCA   # una referencia «Solo referencia»: calco, es mía o no
                    how = RCA.guard_drop(self, p, self.cfg_dir, self.path or self.doc.get("name", ""))
                    if how is None:
                        continue
                    if how == "calco":
                        self.set_calco(p)
                        continue
                    href = self._store_asset(p)
                    iw, ih = VR.image_size(href)
                    if not iw:
                        msgs.append(f"{os.path.basename(p)}: no se pudo leer")
                        continue
                    k = c.current_artboard()
                    if k >= 0:
                        a = self.doc["artboards"][k]
                        s = min(1.0, a["w"] * 0.8 / iw, a["h"] * 0.8 / ih)
                    else:
                        s = 1.0
                    new.append(VM.image(href, 0, 0, iw * s, ih * s, os.path.basename(p)))
                else:
                    msgs.append(f"{os.path.basename(p)}: Vector no abre ese tipo de archivo")
            except (OSError, ValueError, SyntaxError) as e:
                msgs.append(f"{os.path.basename(p)}: {claro(e)}")
        if not new:
            if msgs:
                self.st_msg.setText(" · ".join(msgs))
            return
        lay, _, _ = VM.find(self.doc, c.active_layer)
        Li = VG.inv(lay.get("transform", VM.IDENTITY))

        def fn(tx):
            for n in new:
                n["transform"] = VG.mul(Li, n.get("transform", VM.IDENTITY))
                VO.add_node(tx, self.doc, n, c.active_layer)
                b = VG.world_bbox(self.doc, n["id"])
                if b:
                    VO.transform_world(tx, self.doc, [n["id"]],
                                       VG.translate(wx - (b[0] + b[2]) / 2, wy - (b[1] + b[3]) / 2), bake=False)
        c.do("Importar", fn)
        c.set_selection([n["id"] for n in new])
        if msgs:
            self.st_msg.setText(" · ".join(msgs))

    def export_dialog(self) -> None:
        dlg = ExportDialog(self, self.doc, self.canvas.current_artboard())
        if dlg.exec() != QDialog.Accepted:
            return
        fmt = dlg.fmt.currentText().lower()
        what = dlg.what.currentData()
        base = self.doc.get("name", "diseño")
        import free_export_ui as FEU
        if FEU.deny_path(self, "vector", "x." + fmt) or not FEU.ask(self, "vector"):
            return                        # versión gratuita (D-274): SVG no; PNG a 2048 px
        targets = list(range(len(self.doc["artboards"]))) if what == "all" else [what]
        if len(targets) > 1:
            folder = QFileDialog.getExistingDirectory(self, "Carpeta de destino")
            if not folder:
                return
            paths = [os.path.join(folder, f"{base} - {self.doc['artboards'][k]['name']}.{fmt}") for k in targets]
        else:
            suffix = "" if targets[0] is None else (f" - {self.doc['artboards'][targets[0]]['name']}"
                                                    if len(self.doc["artboards"]) > 1 else "")
            p, _ = QFileDialog.getSaveFileName(self, "Exportar", os.path.join(os.path.expanduser("~"),
                                               f"{base}{suffix}.{fmt}"), f"{fmt.upper()} (*.{fmt})")
            if not p:
                return
            paths = [p if p.lower().endswith("." + fmt) else p + "." + fmt]
        try:
            for k, p in zip(targets, paths):
                if fmt == "png":
                    VR.export_png(self.doc, p, k, dlg.scale.currentData(), dlg.transparent.isChecked())
                else:
                    VS.export_svg(self.doc, p, k, dlg.embed.isChecked(), dlg.bg.isChecked(),
                                  dlg.outline.isChecked())
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Exportar", f"No se pudo exportar:\n{claro(e)}")
            return
        import export_visible as EXV
        EXV.note_exports(paths, self.path, "vector")
        self.st_msg.setText(f"Exportado: {', '.join(os.path.basename(p) for p in paths)}")

    # ------------------------------------------------------------------ historial y cambios
    def _do(self, label, fn, merge=""):
        return self.canvas.do(label, fn, merge)

    def _stepper(self, stack):
        """Con la pila vacía, Ctrl+Z sigue por el historial guardado: devuelve si eso ha cambiado el dibujo."""
        was = "" if stack else json.dumps(self.doc, sort_keys=True)
        return lambda: json.dumps(self.doc, sort_keys=True) != was

    def undo(self) -> None:
        back = self._stepper(self.history.undo_stack)
        label = self.history.undo()
        self.canvas.touch()
        if label:
            self.st_msg.setText(f"Deshecho: {label}")
        elif not back():
            self.st_msg.setText("No hay nada que deshacer")

    def redo(self) -> None:
        back = self._stepper(self.history.redo_stack)
        label = self.history.redo()
        self.canvas.touch()
        if label:
            self.st_msg.setText(f"Rehecho: {label}")
        elif not back():
            self.st_msg.setText("No hay nada que rehacer")

    def _history_changed(self) -> None:
        if not hasattr(self, "b_undo"):
            return
        self.b_undo.setEnabled(self.history.can_undo())
        self.b_redo.setEnabled(self.history.can_redo())
        u = self.history.undo_stack[-1].label if self.history.undo_stack else ""
        r = self.history.redo_stack[-1].label if self.history.redo_stack else ""
        self.b_undo.setToolTip(f"Deshacer {u} (Ctrl+Z)" if u else "Deshacer (Ctrl+Z)")
        self.b_redo.setToolTip(f"Rehacer {r} (Ctrl+Mayús+Z)" if r else "Rehacer (Ctrl+Mayús+Z)")
        if self.history.active is None:
            self.history_panel.refresh(self.history)
        if self.history.dirty and not self._loading:
            self.save_timer.start()

    def _set_swatches(self) -> None:
        if self.canvas.is_big():                         # dos repasos de todo el dibujo: cuando la ventana esté libre
            QTimer.singleShot(0, self, lambda: self.doc is not None and self.swatch_panel.set_doc(self.doc))
        else:
            self.swatch_panel.set_doc(self.doc)

    def _doc_changed(self) -> None:
        if self.history.active is None:  # durante un arrastre no se rehace el árbol ni los paneles
            self.tree_timer.start()
            self._refresh_panels()
            self._set_swatches()
            self.nav_panel.doc_changed()
            if self.persona == "export" or self.export_panel.isVisible():
                self.export_panel.set_doc(self.doc)
            if self.name_edit.text() != self.doc.get("name", "") and not self.name_edit.hasFocus():
                self.name_edit.setText(self.doc.get("name", ""))

    def _view_changed(self) -> None:
        self.zoom_box.lineEdit().setText(f"{round(self.canvas.zoom * 100)} %")
        self.nav_panel.view_changed()

    def _zoom_chosen(self, i: int) -> None:
        d = self.zoom_box.itemData(i)
        if d == "fit":
            self.canvas.fit_all()
        elif d:
            self.canvas.set_zoom(float(d))

    def _zoom_typed(self) -> None:
        t = self.zoom_box.lineEdit().text().replace("%", "").replace(",", ".").strip()
        try:
            self.canvas.set_zoom(float(t) / 100)
        except ValueError:
            self._view_changed()

    def _tool_changed(self, tool: str) -> None:
        b = self.tool_btn.get(tool)
        if b:
            b.show_tool(tool)
            if not b.isChecked():
                b.setChecked(True)
        self._refresh_panels()

    # ------------------------------------------------------------------ paneles
    def _refresh_panels(self) -> None:
        if self._loading:
            return
        c = self.canvas
        nodes = c.selected_nodes()
        art = c.tool == "artboard"
        ctx = set()
        for w in (self.f_x, self.f_y, self.f_w, self.f_h, self.f_rot):
            w.setEnabled(bool(nodes))
        self.st_sel.setText(f"{len(nodes)} elegido{'s' if len(nodes) != 1 else ''}" if nodes else "")
        widgets = [self.f_x, self.f_y, self.f_w, self.f_h, self.f_rot, self.f_sw, self.c_sw, self.f_cap, self.f_join,
                   self.f_rule, self.f_op, self.f_dash, self.f_rx, self.f_sides, self.f_star, self.ab_x, self.ab_y,
                   self.ab_w, self.ab_h, self.t_family, self.t_size, self.t_weight, self.t_lh, self.t_tr,
                   self.t_italic] + list(self.t_align.values())
        for w in widgets:
            w.blockSignals(True)
        try:
            if nodes:
                box = VO.bbox_of(self.doc, c.sel)
                if box:
                    self.f_x.setValue(box[0])
                    self.f_y.setValue(box[1])
                    self.f_w.setValue(box[2] - box[0])
                    self.f_h.setValue(box[3] - box[1])
                self.f_rot.setValue(0)
            leaves = VO.leaves(self.doc, c.sel) if nodes else []
            st = (leaves[0].get("style") if leaves else None) or c.current_style
            self._show_paint(self.fill_btn, st.get("fill"))
            self._show_paint(self.stroke_btn, st.get("stroke"))
            self._refresh_gradient(st, leaves[0] if leaves else None)
            self.f_sw.setValue(VSYU.to_ui(self.doc, st.get("stroke_w", 1.0)))
            self.f_cap.setCurrentIndex(max(0, self.f_cap.findData(st.get("cap", "butt"))))
            self.f_join.setCurrentIndex(max(0, self.f_join.findData(st.get("join", "miter"))))
            self.f_rule.setCurrentIndex(max(0, self.f_rule.findData(st.get("fill_rule", "nonzero"))))
            dash = st.get("dash") or []
            idx = 0
            if dash:
                w = max(st.get("stroke_w", 1.0), 1e-3)
                ratios = (dash[0] / w, dash[1] / w) if len(dash) > 1 else (dash[0] / w, dash[0] / w)
                idx = min(range(1, len(DASHES)), key=lambda k: abs(DASHES[k][1][0] - ratios[0]) +
                          abs(DASHES[k][1][1] - ratios[1]))
            self.f_dash.setCurrentIndex(idx)
            op = nodes[0].get("opacity", 1.0) if nodes else 1.0
            self.f_op.setValue(round(op * 100))
            self.f_op_lbl.setText(f"{round(op * 100)} %")
            self.swatches.set(st.get("fill"), st.get("stroke") if st.get("stroke_w", 1.0) > 0 else None)
            kinds = {n.get("type") for n in nodes}
            texts = [n for n in leaves if n.get("type") == "text"]
            if (texts or c.tool == "text") and not art:
                ctx.add("text")
            tp = texts[0] if texts else c.text_defaults
            self.t_family.setCurrentFont(QFont(tp.get("family", "Segoe UI")))
            self.t_size.setValue(tp.get("size", 48))
            wi = min(range(len(WEIGHTS)), key=lambda k: abs(WEIGHTS[k][0] - int(tp.get("weight", 400))))
            self.t_weight.setCurrentIndex(wi)
            self.t_lh.setValue(round(tp.get("line_height", 1.2) * 100))
            self.t_tr.setValue(tp.get("tracking", 0.0))
            self.t_italic.setChecked(bool(tp.get("italic")))
            self.t_align.get(tp.get("align", "left"), self.t_align["left"]).setChecked(True)
            many = len(VO.top_level(self.doc, c.sel)) >= 2
            compound = "path" in kinds and any(len(n.get("subs", [])) > 1 for n in nodes if n["type"] == "path")
            for b in self.pf_btns[:4]:
                b.setEnabled(many)
            self.pf_btns[4].setEnabled(many)
            self.pf_btns[5].setEnabled(compound)
            shapes = bool(kinds & {"rect", "polygon", "ellipse", "line"})
            if (shapes or c.tool in ("rect", "polygon")) and not art:
                ctx.add("shape")
            self.w_rx.setVisible("rect" in kinds or (c.tool == "rect" and not nodes))
            self.w_sides.setVisible("polygon" in kinds or c.tool == "polygon")
            self.w_star.setVisible("polygon" in kinds or c.tool == "polygon")
            self.b_topath.setVisible(shapes)
            if c.tool == "rect" and not nodes:
                self.f_rx.setValue(c.rect_radius)
            for n in nodes:
                if n["type"] == "rect":
                    self.f_rx.setValue(n.get("rx", 0.0))
                if n["type"] == "polygon":
                    self.f_sides.setValue(int(n["sides"]))
                    self.f_star.setValue(round(n.get("star", 0.0) * 100))
            if c.tool == "polygon" and "polygon" not in kinds:
                self.f_sides.setValue(c.polygon_sides)
                self.f_star.setValue(round(c.polygon_star * 100))
            if art:
                ctx.add("artboard")
            elif c.tool in ("hand", "zoom"):
                ctx.add("view")
            elif (nodes and c.tool not in ("erase", "width", "brush", "perspective")) or \
                    c.tool in ("rect", "ellipse", "polygon", "line", "pen", "pencil", "text", "fill", "paint"):
                ctx.add("style")
            if c.tool == "pencil":
                ctx.add("pencil")
            if c.tool == "paint":
                ctx.add("paint")
                self._raster_ui()
            if c.tool in ("erase", "width", "fill"):
                ctx.add(c.tool)
            if c.tool == "perspective":
                ctx.add("perspective")
                self._sync_persp()
            if kinds & {"brush", "path"} and c.tool in ("select", "direct"):
                ctx.add("simplify")
            brushes = [n for n in leaves if n.get("type") == "brush"]
            if c.tool == "brush" or (brushes and c.tool in ("select", "direct")):
                ctx.add("brush")
                if brushes:  # el contexto enseña el trazo elegido (sin tocar el pincel activo)
                    b0 = brushes[0]
                    self._brush_ui(dict(b0.get("brush") or {}, size=b0.get("size", 1.0),
                                        opacity=b0.get("opacity", 1.0), stab=c.brush.get("stab", 0),
                                        key=c.brush.get("key")))
                else:
                    self._brush_ui(c.brush)
            self.c_sw.setValue(VSYU.to_ui(self.doc, st.get("stroke_w", 1.0)))
            self.color_panel.set_values(st.get("fill"), st.get("stroke"))
            name = VC.TOOLS.get(c.tool, ("", ""))[0]
            if nodes and c.tool in ("select", "direct"):
                name = (VM.TYPE_NAMES.get(nodes[0]["type"], "Objeto") if len(nodes) == 1
                        else f"{len(nodes)} objetos")
            self.ctx.show_groups(name, ctx, VC.HINTS.get(c.tool, "") if not (ctx - {"style"}) else "")
            if art:
                k = c.current_artboard()
                if k >= 0:
                    a = self.doc["artboards"][k]
                    self.ab_name.setText(a["name"])
                    self.ab_x.setValue(a["x"])
                    self.ab_y.setValue(a["y"])
                    self.ab_w.setValue(a["w"])
                    self.ab_h.setValue(a["h"])
                    self.ab_bg.set(_to_btn(a.get("bg")))
        finally:
            for w in widgets:
                w.blockSignals(False)
        self._sync_tree_selection()

    def _set_box(self, x=None, y=None, w=None, h=None) -> None:
        if not self.canvas.sel:
            return
        keep = self.c_ratio.isChecked()
        self._do("Transformar", lambda tx: VO.set_world_bbox(tx, self.doc, self.canvas.sel, x, y, w, h, keep))

    def _rotate_typed(self, val: float) -> None:
        if self.canvas.sel and abs(val) > 1e-9:
            self._do("Girar", lambda tx: VO.rotate_by(tx, self.doc, self.canvas.sel, val))
        self.f_rot.blockSignals(True)
        self.f_rot.setValue(0)
        self.f_rot.blockSignals(False)

    def _style(self, key: str, value, merge: str = "") -> None:
        self.canvas.apply_style_to_selection(key, value, merge=merge)
        st = self.canvas.current_style
        self.swatches.set(st.get("fill"), st.get("stroke") if st.get("stroke_w", 1.0) > 0 else None)

    # ------------------------------------------------------------------ degradados
    @staticmethod
    def _show_paint(btn, v) -> None:
        if VP.is_grad(v):
            btn.set(VP.main_color(v))
            btn.setText({"linear": " Lineal", "radial": " Radial"}[v["type"]])
            btn.setToolTip("Degradado: edítalo debajo, o elige un color para volver a color plano")
        elif VP.is_pattern(v):
            btn.set(VP.main_color(v))
            btn.setText(" Patrón")
            btn.setToolTip(f"{v['name']}: se cambia en Objeto › Patrón. Elige un color para volver a color plano")
        else:
            btn.set(_to_btn(v))
            btn.setToolTip("")

    def _refresh_gradient(self, st: dict, leaf) -> None:
        v = st.get(self.paint_target)
        kind = v["type"] if isinstance(v, dict) else "flat"
        grp = next(iter(self.pk_btns.values())).group()
        if grp is not None:
            grp.setExclusive(kind in self.pk_btns)              # con un patrón, ninguno de los tres
        for k, b in self.pk_btns.items():
            b.blockSignals(True)
            b.setChecked(k == kind)
            b.blockSignals(False)
        self.grad_ed.setVisible(VP.is_grad(v))
        if VP.is_grad(v):
            box = VR.geometry_box(leaf) if leaf is not None else (0, 0, 1, 1)
            self.grad_ed.set_gradient(v, box[2] - box[0], box[3] - box[1])

    def _current_style(self) -> dict:
        leaves = VO.leaves(self.doc, self.canvas.sel) if self.canvas.sel else []
        return (leaves[0].get("style") if leaves else None) or self.canvas.current_style

    def _set_paint_target(self, key: str) -> None:
        self.paint_target = key
        self.canvas.grad_target = key
        self.canvas.update()
        self.pt_btns[key].setChecked(True)
        leaves = VO.leaves(self.doc, self.canvas.sel) if self.canvas.sel else []
        self._refresh_gradient(self._current_style(), leaves[0] if leaves else None)

    def _paint_kind(self, kind: str) -> None:
        if kind != "flat":
            self.canvas.grad_kind = kind
        if not self.canvas.sel and kind != "flat":  # sin nada elegido: el tipo del próximo degradado trazado
            self.canvas.set_tool("gradient")
        cur = self._current_style().get(self.paint_target)
        if kind == "flat":
            new = VP.main_color(cur) or "#05070F"
        elif VP.is_grad(cur):
            new = VP.with_type(cur, kind)
        else:
            new = VP.from_color(VP.main_color(cur) or ("#F50D8A" if self.paint_target == "fill" else "#05070F"),
                                kind)
        self._set_paint(self.paint_target, new, "")

    def _set_paint(self, key: str, value, merge: str) -> None:
        if key == "stroke":
            self._stroke_color(value, merge)
        else:
            self._style("fill", value, merge=("fill-" + merge) if merge else "")
        self._refresh_panels()

    def _stroke_color(self, c, merge: str = "") -> None:
        col = c if VP.is_grad(c) else _from_btn(VP.main_color(c))
        sel_has_width = any((n.get("style") or {}).get("stroke_w", 0) > 0 for n in VO.leaves(self.doc, self.canvas.sel))
        if col and (self.canvas.current_style.get("stroke_w", 0) <= 0 and not sel_has_width):
            self.f_sw.setValue(2.0)  # un trazo de grosor 0 no se vería
        self._style("stroke", col, merge=("stroke-" + merge) if merge else "")

    def _dash_chosen(self, i: int) -> None:
        pat = DASHES[i][1]
        w = max(self.f_sw.value(), 1.0)
        if pat and self.f_dash.currentText() == "Puntos" and self.f_cap.currentData() == "butt":
            self.f_cap.setCurrentIndex(self.f_cap.findData("round"))
        self._style("dash", [] if not pat else [round(v * w, 3) for v in pat])

    def _opacity(self, v: int) -> None:
        self.f_op_lbl.setText(f"{v} %")
        if self.canvas.sel:
            self._do("Opacidad", lambda tx: VO.set_prop(tx, self.doc, self.canvas.sel, "opacity", v / 100.0),
                     merge="opacity")

    def _shape_prop(self, key: str, value) -> None:
        c = self.canvas
        if key == "sides":
            c.polygon_sides = int(value)
        if key == "star":
            c.polygon_star = float(value)
        if key == "rx":
            c.rect_radius = float(value)
        kind = "rect" if key == "rx" else "polygon"

        def fn(tx):
            for n in c.selected_nodes():
                if n["type"] == kind:
                    tx.set(n, key, value)
        if c.sel:
            self._do("Forma", fn, merge="shape-" + key)

    def _text_prop(self, key: str, value, merge: str = "") -> None:
        c = self.canvas
        c.text_defaults[key] = value
        texts = [n for n in VO.leaves(self.doc, c.sel) if n.get("type") == "text"]
        if texts:
            self._do("Texto", lambda tx: [tx.set(n, key, value) for n in texts], merge=merge)
            c._place_editor()

    def canvas_convert(self) -> None:
        self.canvas.convert_to_path()

    def swap_fill_stroke(self) -> None:
        c = self.canvas
        st = c.current_style
        if c.sel:
            def fn(tx):
                for n in VO.leaves(self.doc, c.sel):
                    s = copy.deepcopy(n.get("style") or VM.style())
                    s["fill"], s["stroke"] = s.get("stroke"), s.get("fill")
                    if s["stroke"] and s.get("stroke_w", 0) <= 0:
                        s["stroke_w"] = 2.0
                    tx.set(n, "style", s)
            self._do("Intercambiar relleno y trazo", fn)
        else:
            st["fill"], st["stroke"] = st.get("stroke"), st.get("fill")
            if st["stroke"] and st.get("stroke_w", 0) <= 0:
                st["stroke_w"] = 2.0
        self._refresh_panels()

    def default_colors(self) -> None:
        c = self.canvas
        c.current_style.update(fill="#FFFFFF", stroke="#000000", stroke_w=1.0)
        if c.sel:
            def fn(tx):
                for n in VO.leaves(self.doc, c.sel):
                    s = copy.deepcopy(n.get("style") or VM.style())
                    s.update(fill="#FFFFFF", stroke="#000000", stroke_w=max(1.0, s.get("stroke_w", 1.0)))
                    tx.set(n, "style", s)
            self._do("Colores por defecto", fn)
        self._refresh_panels()

    # ---- mesas
    def _ab(self):
        k = self.canvas.current_artboard()
        return self.doc["artboards"][k] if k >= 0 else None

    def _ab_prop(self, key, value) -> None:
        a = self._ab()
        if a is not None and a.get(key) != value:
            self._do("Mesa de trabajo", lambda tx: tx.set(a, key, value), merge="ab-" + key)

    def _ab_preset(self, i: int) -> None:
        d = self.ab_preset.itemData(i)
        self.ab_preset.setCurrentIndex(0)
        a = self._ab()
        if a is not None and d:
            self._do("Tamaño de la mesa", lambda tx: tx.update(a, {"w": float(d[0]), "h": float(d[1])}))

    def add_artboard(self) -> None:
        a = self._ab() or {"x": 0, "y": 0, "w": 1080, "h": 1080}
        name = VM.unique_name([x["name"] for x in self.doc["artboards"]], "Mesa de trabajo")
        right = max((x["x"] + x["w"] for x in self.doc["artboards"]), default=0)
        new = VM.artboard(right + 80, a["y"], a["w"], a["h"], name)
        self._do("Mesa nueva", lambda tx: tx.append(self.doc["artboards"], new))
        self.canvas.ab_sel = len(self.doc["artboards"]) - 1
        self.canvas.fit_all()
        self._refresh_panels()

    def remove_artboard(self) -> None:
        a = self._ab()
        if a is None or len(self.doc["artboards"]) <= 1:
            self.st_msg.setText("El documento necesita al menos una mesa")
            return
        self._do("Quitar la mesa", lambda tx: tx.remove(self.doc["artboards"], a))
        self.canvas.ab_sel = -1
        self._refresh_panels()

    # ---- capas
    def move_layers(self, ids, parent_id: str, index: int) -> None:
        if not ids:
            return
        moved = self._do("Ordenar capas", lambda tx: VO.move_into(tx, self.doc, ids, parent_id, index))
        if moved:
            lays = {x["id"] for x in VM.layers(self.doc)}
            objs = [i for i in moved if i not in lays]
            if objs:
                self.canvas.set_selection(objs)
            else:
                self.canvas.active_layer = moved[0]
        self._rebuild_tree()

    def _rebuild_tree(self) -> None:
        t = self.tree
        expanded = {it.data(0, Qt.UserRole) for it in self._tree_items() if it.isExpanded()}
        first = not hasattr(self, "_tree_built")
        self._tree_built = True
        t.blockSignals(True)
        t.clear()
        on = SB.tone_of(getattr(self, "vx_tone", "") or T.ACCENT_HOVER)                     # en el marco nuevo, una capa desplegada no va en magenta
        made = {}

        def icon(name, color=None):                          # cada icono se hace una vez: un plano trae miles de filas iguales
            k = (name, color)
            if k not in made:
                made[k] = I.icon(name, 14, color, on=on)
            return made[k]

        shown = self._tree_shown()

        def more(parent_item, n, left):
            it = QTreeWidgetItem([f"Mostrar {min(left, TREE_PAGE)} más · faltan {left}", "", ""])
            it.setData(0, MORE_ROLE, n["id"])
            it.setFlags(Qt.ItemIsEnabled)
            it.setForeground(0, QColor(T.MUTED))
            it.setToolTip(0, "Hay miles de objetos: la lista los enseña por partes. Lo que elijas en el dibujo sale siempre.")
            parent_item.addChild(it)

        def add(parent_item, n):
            it = QTreeWidgetItem([n.get("name") or VM.TYPE_NAMES.get(n["type"], ""), "", ""])
            it.setData(0, Qt.UserRole, n["id"])
            it.setFlags(it.flags() | Qt.ItemIsEditable)
            it.setIcon(0, icon("layers" if n.get("layer") else {"group": "group", "rect": "rect",
                                                                "ellipse": "ellipse", "polygon": "polygon",
                                                                "line": "line", "path": "pen",
                                                                "image": "image", "text": "text"}.get(n["type"], "info")))
            it.setIcon(1, icon("eye" if n.get("visible", True) else "eye_off"))
            it.setIcon(2, icon("lock" if n.get("locked") else "unlock", SB.tone_of(VC.ACTIVE) if n.get("locked") else T.FAINT))
            it.setToolTip(1, "Mostrar / ocultar")
            it.setToolTip(2, "Bloquear / desbloquear")
            if n.get("layer"):
                f = it.font(0)
                f.setBold(True)
                it.setFont(0, f)
            if parent_item is None:
                t.addTopLevelItem(it)
            else:
                parent_item.addChild(it)
            kids = n.get("children", [])
            cut = None if shown is None else self._tree_more.get(n["id"], self._tree_page)
            if cut is None or len(kids) <= cut:
                for ch in reversed(kids):  # arriba en la lista = arriba en el dibujo
                    add(it, ch)
            else:
                rest = kids[:len(kids) - cut]
                for ch in reversed(kids[len(kids) - cut:]):
                    add(it, ch)
                more(it, n, len(rest))
                for ch in reversed([c for c in rest if c["id"] in shown]):
                    add(it, ch)
            if n["id"] in expanded or (first and n.get("layer")) or (n.get("layer") and n["id"] not in expanded
                                                                       and n["id"] == self.canvas.active_layer):
                it.setExpanded(True)
        for lay in reversed(VM.layers(self.doc)):
            add(None, lay)
        t.blockSignals(False)
        self._sync_tree_selection()

    def _tree_shown(self) -> set | None:
        """Con miles de objetos la lista va por partes: lo elegido (y los grupos donde está) sale siempre. None = la lista entera."""
        if not self.canvas.is_big():
            self._tree_more = {}
            return None
        if not hasattr(self, "_tree_more"):
            self._tree_more = {}
        many = sum(len(L.get("children") or ()) > 10 for L in VM.layers(self.doc))
        self._tree_page = max(10, min(TREE_PAGE, 900 // max(1, many)))       # un plano con cien capas: menos de cada una
        out = set()
        for i in self.canvas.sel[:50]:
            out.add(i)
            out |= {x["id"] for x in VM.parent_chain(self.doc, i)}
        return out

    def _tree_items(self):
        out = []

        def rec(it):
            out.append(it)
            for k in range(it.childCount()):
                rec(it.child(k))
        for k in range(self.tree.topLevelItemCount()):
            rec(self.tree.topLevelItem(k))
        return out

    def _sync_tree_selection(self) -> None:
        sel = set(self.canvas.sel)
        if sel and self.canvas.is_big() and not getattr(self, "_tree_busy", False) \
                and set(self.canvas.sel[:50]) - {it.data(0, Qt.UserRole) for it in self._tree_items()}:
            self._tree_busy = True                       # lo elegido está en la parte de la lista que no se ve: se añade
            try:
                self._rebuild_tree()
            finally:
                self._tree_busy = False
            return
        self.tree.blockSignals(True)
        pick, last = QItemSelection(), self.tree.columnCount() - 1       # de una vez: uno a uno, con miles tardaba segundos
        for it in self._tree_items():
            nid = it.data(0, Qt.UserRole)
            if nid is None:
                continue
            if nid in sel:
                pick.append(QItemSelectionRange(self.tree.indexFromItem(it, 0), self.tree.indexFromItem(it, last)))
            col = QColor(SB.tone_of(VC.ACTIVE) if nid == self.canvas.active_layer else T.TEXT)
            if it.foreground(0).color() != col or it.foreground(0).style() == Qt.NoBrush:
                it.setForeground(0, col)
        self.tree.selectionModel().select(pick, QItemSelectionModel.ClearAndSelect)
        self.tree.blockSignals(False)
        import vector_technical_ui as VTEU       # grupo «Técnico» solo con una capa técnica activa
        VTEU.sync(self)

    def _tree_selection(self) -> None:
        ids = [it.data(0, Qt.UserRole) for it in self.tree.selectedItems()]
        lays = {x["id"] for x in VM.layers(self.doc)}
        objs = [i for i in ids if i not in lays]
        if ids and ids[-1] in lays and not objs:
            self.canvas.active_layer = ids[-1]
            self.canvas.set_selection([])
            self._sync_tree_selection()
            return
        self.canvas.set_selection(objs)

    def _tree_clicked(self, it, col: int) -> None:
        if it.data(0, MORE_ROLE):
            self._tree_more[it.data(0, MORE_ROLE)] = self._tree_more.get(it.data(0, MORE_ROLE), self._tree_page) + TREE_PAGE
            QTimer.singleShot(0, self, self._rebuild_tree)
            return
        nid = it.data(0, Qt.UserRole)
        n, _, _ = VM.find(self.doc, nid)
        if n is None:
            return
        if col == 1:
            self._do("Mostrar / ocultar", lambda tx: tx.set(n, "visible", not n.get("visible", True)))
        elif col == 2:
            self._do("Bloquear", lambda tx: tx.set(n, "locked", not n.get("locked")))
            if n.get("locked"):
                self.canvas.set_selection([i for i in self.canvas.sel if i != nid])

    def _tree_renamed(self, it, col: int) -> None:
        if col != 0:
            return
        n, _, _ = VM.find(self.doc, it.data(0, Qt.UserRole))
        name = it.text(0).strip()
        shown = n is not None and (n.get("name") or VM.TYPE_NAMES.get(n["type"], ""))      # sin nombre se ve su tipo: que cambie el dibujo de la fila no es ponerle nombre
        if n is not None and name and name != shown:
            self._do("Renombrar", lambda tx: tx.set(n, "name", name))

    def add_layer(self) -> None:
        lid = self._do("Capa nueva", lambda tx: VO.add_layer(tx, self.doc, self.canvas.active_layer))
        self.canvas.active_layer = lid
        self._rebuild_tree()

    def _tree_targets(self) -> list[str]:
        ids = [it.data(0, Qt.UserRole) for it in self.tree.selectedItems()]
        return ids or ([self.canvas.active_layer] if not self.canvas.sel else self.canvas.sel)

    def _reorder_tree(self, how: str) -> None:
        ids = self._tree_targets()
        if not ids:
            self.canvas.message.emit("Elige antes algo en Capas")
            return
        _r, did = self.canvas._changed_by("Orden", lambda tx: VO.reorder(tx, self.doc, ids, how))
        if not did:
            self.canvas.message.emit("Ya está delante de todo" if how in ("front", "forward") else "Ya está detrás de todo")

    def _delete_from_tree(self) -> None:
        ids = self._tree_targets()
        if not ids:
            return
        self._do("Borrar", lambda tx: VO.delete(tx, self.doc, ids))
        self.canvas.set_selection([])

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.canvas.setFocus()
