"""VECTOR: editor vectorial profesional (al estilo de Illustrator, Affinity Designer e Inkscape).

Distribución: arriba el documento, alinear y exportar; a la izquierda las herramientas con el relleno y el trazo;
en el centro el lienzo con las mesas de trabajo; a la derecha Transformar, Apariencia, Forma, Mesa y Capas.

Motor sin Qt en vector_model / vector_geom / vector_history / vector_ops / vector_svg; el pintor en
vector_render y la interacción en vector_canvas. Documentos JSON «.pfvector» en %APPDATA%\\PhootFlow\\vectores
(guardado automático); SVG como formato de intercambio y PNG para entregar.
"""
from __future__ import annotations

import copy
import hashlib
import os
import shutil

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QAbstractSpinBox, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFontComboBox, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
                               QScrollArea, QSizePolicy, QSlider, QSpinBox, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

import icons as I
import theme as T
import ui as UI
import vector_canvas as VC
import vector_geom as VG
import vector_gradient_ui as VGU
import vector_history as VH
import vector_model as VM
import vector_ops as VO
import vector_paint as VP
import vector_render as VR
import vector_svg as VS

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
    "compound": '<circle cx="12" cy="12" r="9" fill="COLOR"/><circle cx="12" cy="12" r="4" fill="#05070F"/>',
    "release": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/>',
    "align_txt_l": '<path d="M4 6h16M4 10h10M4 14h16M4 18h10"/>',
    "align_txt_c": '<path d="M4 6h16M7 10h10M4 14h16M7 18h10"/>',
    "align_txt_r": '<path d="M4 6h16M10 10h10M4 14h16M10 18h10"/>',
    "bold": '<path d="M7 5h6a3.5 3.5 0 0 1 0 7H7zM7 12h7a3.5 3.5 0 0 1 0 7H7z"/>',
    "italic": '<path d="M10 5h8M6 19h8M14 5l-4 14"/>',
    "outline": '<path d="M5 20L10.5 4h3L19 20M7.5 13h9"/>',
    "gradient": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M11 5v14" opacity=".5"/>'
                '<path d="M15 5v14M18 5v14" opacity=".25"/>',
    "paint_flat": '<rect x="4" y="4" width="16" height="16" rx="2" fill="COLOR"/>',
    "paint_linear": '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 4h4v16H4z" fill="COLOR"/>'
                    '<path d="M8 4h4v16H8z" fill="COLOR" opacity=".55"/><path d="M12 4h4v16h-4z" fill="COLOR" '
                    'opacity=".25"/>',
    "paint_radial": '<rect x="4" y="4" width="16" height="16" rx="2"/><circle cx="12" cy="12" r="6" '
                    'fill="COLOR" opacity=".35"/><circle cx="12" cy="12" r="3" fill="COLOR"/>',
})

IMG_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff")
TOOL_ICONS = {"select": "cursor", "direct": "direct", "pen": "pen", "pencil": "pencil", "rect": "rect",
              "ellipse": "ellipse", "polygon": "polygon", "line": "line", "text": "text", "eyedropper": "dropper",
              "gradient": "gradient", "artboard": "artboard", "hand": "hand", "zoom": "zoom"}
WEIGHTS = [(100, "Fina"), (300, "Ligera"), (400, "Normal"), (500, "Media"), (600, "Seminegrita"),
           (700, "Negrita"), (900, "Black")]
TOOL_ORDER = [["select", "direct"], ["pen", "pencil", "text"], ["rect", "ellipse", "polygon", "line"],
              ["eyedropper", "gradient", "artboard"], ["hand", "zoom"]]
DASHES = [("Continua", None), ("Guiones", (3, 2)), ("Guion largo", (6, 3)), ("Puntos", (0.01, 2))]

QSS = f"""
QFrame#vecTools {{ background: {T.CHROME}; border-right: 1px solid {T.LINE}; }}
QFrame#vecPanel {{ background: {T.SURFACE}; border-left: 1px solid {T.LINE}; }}
QFrame#vecBar {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QFrame#vecStatus {{ background: {T.CHROME}; border-top: 1px solid {T.LINE}; }}
QToolButton#vecTool {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 4px; }}
QToolButton#vecTool:hover {{ background: {T.SURFACE_3}; }}
QToolButton#vecTool:checked {{ background: rgba(245, 13, 138, 0.16); border: 1px solid rgba(245, 13, 138, 0.55); }}
QLineEdit#vecName {{ background: transparent; border: 1px solid transparent; font-size: 10.5pt; font-weight: 600;
                     color: {T.TEXT_STRONG}; padding: 3px 6px; }}
QLineEdit#vecName:hover, QLineEdit#vecName:focus {{ border: 1px solid {T.LINE}; background: {T.SURFACE_2}; }}
QTreeWidget#vecLayers {{ background: transparent; border: none; }}
QTreeWidget#vecLayers::item {{ padding: 3px 0; }}
QTreeWidget#vecLayers::item:selected {{ background: rgba(245, 13, 138, 0.18); color: {T.TEXT_STRONG}; }}
QLabel#vecField {{ color: {T.MUTED}; font-size: 8pt; }}
"""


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
        p.setPen(QPen(QColor("#3a3f4b"), 1))
        if c:
            p.setBrush(VR.paint_brush(c, (r.left(), r.top(), r.right(), r.bottom())))
        else:
            p.setBrush(QColor("#ffffff"))
        p.drawRect(r)
        if ring:
            p.setBrush(QColor(T.CHROME))
            p.drawRect(r.adjusted(7, 7, -7, -7))
        if not c:
            p.setPen(QPen(QColor("#e5484d"), 2))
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
        super().__init__()
        self.cfg_dir = cfg_dir
        self.dir = VM.docs_dir(cfg_dir)
        self.path = ""
        self.doc = VM.new_document()
        self.history = VH.History(self._history_changed)
        self._loading = False
        self.setStyleSheet(QSS)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._top_bar())
        mid = QHBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(0)
        self.canvas = VC.VectorCanvas()
        mid.addWidget(self._tool_palette())
        mid.addWidget(self.canvas, 1)
        mid.addWidget(self._right_panel())
        root.addLayout(mid, 1)
        root.addWidget(self._status_bar())

        self.canvas.selectionChanged.connect(self._refresh_panels)
        self.canvas.docChanged.connect(self._doc_changed)
        self.canvas.viewChanged.connect(self._view_changed)
        self.canvas.cursorMoved.connect(lambda x, y: self.st_pos.setText(f"X {x:.1f}   Y {y:.1f}"))
        self.canvas.toolChanged.connect(self._tool_changed)
        self.canvas.message.connect(self.st_msg.setText)
        self.canvas.filesDropped.connect(self._files_dropped)

        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(1500)
        self.save_timer.timeout.connect(self.save_now)
        self.tree_timer = QTimer(self)
        self.tree_timer.setSingleShot(True)
        self.tree_timer.setInterval(120)
        self.tree_timer.timeout.connect(self._rebuild_tree)
        self._shortcuts()
        last = self._recent()
        if not (last and self.open_path(last[0], quiet=True)):
            self.new_document(ask=False)
        self.canvas.set_tool("select")

    # ------------------------------------------------------------------ interfaz
    def _top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("vecBar")
        bar.setFixedHeight(46)
        h = QHBoxLayout(bar)
        h.setContentsMargins(10, 4, 10, 4)
        h.setSpacing(4)
        b_file = UI.icon_button("menu", "Archivo")
        b_file.setPopupMode(QToolButton.InstantPopup)
        b_file.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        self.file_menu = QMenu(b_file)
        self.file_menu.aboutToShow.connect(self._fill_file_menu)
        b_file.setMenu(self.file_menu)
        h.addWidget(b_file)
        self.name_edit = QLineEdit()
        self.name_edit.setObjectName("vecName")
        self.name_edit.setMaximumWidth(260)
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
        for mode, ic, tip in (("left", "align_l", "Alinear a la izquierda"),
                              ("hcenter", "align_hc", "Centrar en horizontal"),
                              ("right", "align_r", "Alinear a la derecha"),
                              ("top", "align_t", "Alinear arriba"),
                              ("vcenter", "align_vc", "Centrar en vertical"),
                              ("bottom", "align_b", "Alinear abajo")):
            b = UI.icon_button(ic, tip)
            b.clicked.connect(lambda _=False, m=mode: self.canvas.align(m))
            h.addWidget(b)
        h.addSpacing(6)
        for axis, ic, tip in (("h", "dist_h", "Distribuir en horizontal (mismo hueco)"),
                              ("v", "dist_v", "Distribuir en vertical (mismo hueco)")):
            b = UI.icon_button(ic, tip)
            b.clicked.connect(lambda _=False, a=axis: self.canvas.distribute(a))
            h.addWidget(b)
        self.align_to = QComboBox()
        self.align_to.addItem("a la selección", "selection")
        self.align_to.addItem("a la mesa", "artboard")
        self.align_to.addItem("al primero elegido", "key")
        self.align_to.setToolTip("Con un solo objeto se alinea siempre a la mesa")
        self.align_to.currentIndexChanged.connect(
            lambda _: setattr(self.canvas, "align_to", self.align_to.currentData()))
        h.addWidget(self.align_to)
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
        b_exp.setIcon(I.icon("export", 16, "#ffffff"))
        b_exp.setToolTip("PNG o SVG (Ctrl+E)")
        b_exp.clicked.connect(self.export_dialog)
        h.addWidget(b_exp)
        return bar

    def _tool_palette(self) -> QFrame:
        f = QFrame()
        f.setObjectName("vecTools")
        f.setFixedWidth(52)
        v = QVBoxLayout(f)
        v.setContentsMargins(6, 10, 6, 10)
        v.setSpacing(2)
        self.tool_btn = {}
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        for k, block in enumerate(TOOL_ORDER):
            if k:
                sep = QFrame()
                sep.setFixedHeight(1)
                sep.setStyleSheet(f"background: {T.LINE};")
                v.addSpacing(4)
                v.addWidget(sep)
                v.addSpacing(4)
            for tool in block:
                name, key = VC.TOOLS[tool]
                b = QToolButton()
                b.setObjectName("vecTool")
                b.setIcon(I.icon(TOOL_ICONS[tool], 20))
                b.setIconSize(QSize(20, 20))
                b.setCheckable(True)
                b.setToolTip(f"{name} ({key})")
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, t=tool: self.canvas.set_tool(t))
                grp.addButton(b)
                v.addWidget(b, 0, Qt.AlignHCenter)
                self.tool_btn[tool] = b
        v.addStretch(1)
        self.swatches = SwatchPair()
        self.swatches.fillClicked.connect(lambda: self.fill_btn._menu())
        self.swatches.strokeClicked.connect(lambda: self.stroke_btn._menu())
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

    def _right_panel(self) -> QFrame:
        import graphics as GR
        f = QFrame()
        f.setObjectName("vecPanel")
        f.setFixedWidth(296)
        outer = QVBoxLayout(f)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.panel = QVBoxLayout(body)
        self.panel.setContentsMargins(0, 0, 0, 0)
        self.panel.setSpacing(0)

        # Transformar
        self.sec_tf, v = UI.section("Transformar")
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
        g.addWidget(_field("X", self.f_x), 0, 0)
        g.addWidget(_field("Y", self.f_y), 0, 1)
        g.addWidget(_field("An", self.f_w), 1, 0)
        g.addWidget(_field("Al", self.f_h), 1, 1)
        g.addWidget(self.c_ratio, 1, 2, Qt.AlignBottom)
        g.addWidget(_field("Girar", self.f_rot), 2, 0)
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
        self.f_x.valueChanged.connect(lambda val: self._set_box(x=val))
        self.f_y.valueChanged.connect(lambda val: self._set_box(y=val))
        self.f_w.valueChanged.connect(lambda val: self._set_box(w=val))
        self.f_h.valueChanged.connect(lambda val: self._set_box(h=val))
        self.f_rot.valueChanged.connect(self._rotate_typed)
        self.panel.addWidget(self.sec_tf)

        # Apariencia
        self.sec_ap, v = UI.section("Apariencia")
        extra = lambda: VM.doc_colors(self.doc)  # noqa: E731
        self.fill_btn = GR.ColorButton("#F50D8A", allow_none=True, extra=extra)
        self.fill_btn.changed.connect(lambda c: self._style("fill", _from_btn(c)))
        self.stroke_btn = GR.ColorButton("#00000000", allow_none=True, extra=extra)
        self.stroke_btn.changed.connect(self._stroke_color)
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        g.addWidget(_field("Relleno", self.fill_btn), 0, 0)
        g.addWidget(_field("Trazo", self.stroke_btn), 0, 1)
        self.f_sw = _spin(0, 500, 2, " px", 0.5)
        self.f_sw.setButtonSymbols(QAbstractSpinBox.UpDownArrows)
        self.f_sw.valueChanged.connect(lambda val: self._style("stroke_w", float(val), merge="sw"))
        g.addWidget(_field("Grosor", self.f_sw), 1, 0)
        self.f_dash = QComboBox()
        for name, _d in DASHES:
            self.f_dash.addItem(name)
        self.f_dash.currentIndexChanged.connect(self._dash_chosen)
        g.addWidget(_field("Línea", self.f_dash), 1, 1)
        self.f_cap = QComboBox()
        for k, name in (("butt", "Extremo plano"), ("round", "Extremo redondo"), ("square", "Extremo cuadrado")):
            self.f_cap.addItem(name, k)
        self.f_cap.currentIndexChanged.connect(lambda _: self._style("cap", self.f_cap.currentData()))
        self.f_join = QComboBox()
        for k, name in (("miter", "Esquina en pico"), ("round", "Esquina redonda"), ("bevel", "Esquina biselada")):
            self.f_join.addItem(name, k)
        self.f_join.currentIndexChanged.connect(lambda _: self._style("join", self.f_join.currentData()))
        g.addWidget(self.f_cap, 2, 0)
        g.addWidget(self.f_join, 2, 1)
        self.f_rule = QComboBox()
        self.f_rule.addItem("Relleno: distinto de cero", "nonzero")
        self.f_rule.addItem("Relleno: par-impar (agujeros)", "evenodd")
        self.f_rule.currentIndexChanged.connect(lambda _: self._style("fill_rule", self.f_rule.currentData()))
        g.addWidget(self.f_rule, 3, 0, 1, 2)
        v.addLayout(g)
        orow = QHBoxLayout()
        lab = QLabel("Opacidad")
        lab.setObjectName("vecField")
        self.f_op = QSlider(Qt.Horizontal)
        self.f_op.setRange(0, 100)
        self.f_op_lbl = QLabel("100 %")
        self.f_op_lbl.setFixedWidth(42)
        self.f_op.valueChanged.connect(self._opacity)
        orow.addWidget(lab)
        orow.addWidget(self.f_op, 1)
        orow.addWidget(self.f_op_lbl)
        v.addLayout(orow)
        # Degradados: qué pintura se edita (relleno o trazo) y de qué tipo es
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
        self.grad_ed = VGU.GradientEditor(extra)
        self.grad_ed.changed.connect(lambda g, m: self._set_paint(self.paint_target, g, m))
        self.grad_ed.editOnCanvas.connect(lambda: self.canvas.set_tool("gradient"))
        v.addWidget(self.grad_ed)
        self.panel.addWidget(self.sec_ap)

        # Forma (rectángulo / polígono)
        self.sec_shape, v = UI.section("Forma")
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        self.f_rx = _spin(0, 1e5, 1, " px")
        self.f_rx.setButtonSymbols(QAbstractSpinBox.UpDownArrows)
        self.f_rx.valueChanged.connect(lambda val: self._shape_prop("rx", float(val)))
        self.w_rx = _field("Radio de las esquinas", self.f_rx)
        g.addWidget(self.w_rx, 0, 0, 1, 2)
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
        self.w_sides = _field("Lados / puntas", self.f_sides)
        self.w_star = _field("Estrella", self.f_star)
        g.addWidget(self.w_sides, 1, 0)
        g.addWidget(self.w_star, 1, 1)
        v.addLayout(g)
        self.b_topath = QPushButton("Convertir en trazado editable")
        self.b_topath.setObjectName("ghost")
        self.b_topath.clicked.connect(self.canvas_convert)
        v.addWidget(self.b_topath)
        self.panel.addWidget(self.sec_shape)

        # Texto
        self.sec_text, v = UI.section("Texto")
        self.t_family = QFontComboBox()
        self.t_family.setCurrentFont(QFont("Segoe UI"))
        self.t_family.currentFontChanged.connect(lambda f: self._text_prop("family", f.family()))
        v.addWidget(self.t_family)
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        self.t_size = _spin(1, 5000, 1, " px", 1)
        self.t_size.valueChanged.connect(lambda val: self._text_prop("size", float(val), merge="t-size"))
        self.t_weight = QComboBox()
        for w, name in WEIGHTS:
            self.t_weight.addItem(name, w)
        self.t_weight.currentIndexChanged.connect(lambda _: self._text_prop("weight", self.t_weight.currentData()))
        g.addWidget(_field("Tamaño", self.t_size), 0, 0)
        g.addWidget(_field("Grosor de letra", self.t_weight), 0, 1)
        self.t_lh = _spin(50, 400, 0, " %", 5)
        self.t_lh.setToolTip("Interlineado: distancia entre líneas, en % del tamaño")
        self.t_lh.valueChanged.connect(lambda val: self._text_prop("line_height", val / 100.0, merge="t-lh"))
        self.t_tr = _spin(-500, 2000, 0, " ‰", 10)
        self.t_tr.setToolTip("Espaciado entre letras (tracking), en milésimas de em, como en Illustrator")
        self.t_tr.valueChanged.connect(lambda val: self._text_prop("tracking", float(val), merge="t-tr"))
        g.addWidget(_field("Interlineado", self.t_lh), 1, 0)
        g.addWidget(_field("Espaciado", self.t_tr), 1, 1)
        v.addLayout(g)
        row = QHBoxLayout()
        row.setSpacing(2)
        self.t_italic = UI.icon_button("italic", "Cursiva", checkable=True, size=16)
        self.t_italic.toggled.connect(lambda on: self._text_prop("italic", bool(on)))
        row.addWidget(self.t_italic)
        row.addSpacing(8)
        self.t_align = {}
        ag = QButtonGroup(self)
        for key, ic, tip in (("left", "align_txt_l", "Alinear a la izquierda"), ("center", "align_txt_c", "Centrar"),
                             ("right", "align_txt_r", "Alinear a la derecha")):
            b = UI.icon_button(ic, tip, checkable=True, size=16)
            b.clicked.connect(lambda _=False, k=key: self._text_prop("align", k))
            ag.addButton(b)
            row.addWidget(b)
            self.t_align[key] = b
        row.addStretch(1)
        b_out = UI.icon_button("outline", "Convertir a contornos (Ctrl+Mayús+O): el texto pasa a trazados "
                               "editables y ya no necesita la fuente", size=16)
        b_out.clicked.connect(self.canvas_convert)
        row.addWidget(b_out)
        v.addLayout(row)
        self.panel.addWidget(self.sec_text)

        # Buscatrazos
        self.sec_pf, v = UI.section("Buscatrazos")
        row = QHBoxLayout()
        row.setSpacing(2)
        for op, ic, tip in (("unite", "pf_unite", "Unir: una sola forma con todo"),
                            ("minus_front", "pf_minus", "Menos frente: a la de abajo se le quitan las de encima"),
                            ("intersect", "pf_intersect", "Intersecar: solo lo que tienen en común"),
                            ("exclude", "pf_exclude", "Excluir: todo menos lo que se solapa")):
            b = UI.icon_button(ic, tip, size=18)
            b.clicked.connect(lambda _=False, o=op: self.canvas.boolean(o))
            row.addWidget(b)
        row.addSpacing(10)
        b_cp = UI.icon_button("compound", "Crear trazado compuesto (Ctrl+8): un solo trazado, los solapes "
                              "hacen agujero", size=18)
        b_cp.clicked.connect(lambda: self.canvas.make_compound())
        b_rl = UI.icon_button("release", "Liberar trazado compuesto (Ctrl+Alt+Mayús+8)", size=18)
        b_rl.clicked.connect(lambda: self.canvas.release_compound())
        row.addWidget(b_cp)
        row.addWidget(b_rl)
        row.addStretch(1)
        v.addLayout(row)
        self.panel.addWidget(self.sec_pf)

        # Mesa de trabajo
        self.sec_ab, v = UI.section("Mesa de trabajo")
        self.ab_name = QLineEdit()
        self.ab_name.editingFinished.connect(lambda: self._ab_prop("name", self.ab_name.text().strip() or "Mesa"))
        v.addWidget(self.ab_name)
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        self.ab_x, self.ab_y, self.ab_w, self.ab_h = _spin(), _spin(), _spin(1, 1e5), _spin(1, 1e5)
        for k, (lab, w, key) in enumerate((("X", self.ab_x, "x"), ("Y", self.ab_y, "y"), ("An", self.ab_w, "w"),
                                           ("Al", self.ab_h, "h"))):
            g.addWidget(_field(lab, w), k // 2, k % 2)
            w.valueChanged.connect(lambda val, key=key: self._ab_prop(key, float(val)))
        v.addLayout(g)
        self.ab_preset = QComboBox()
        self.ab_preset.addItem("Tamaño…")
        for name, w, hh in VM.ARTBOARD_PRESETS:
            self.ab_preset.addItem(f"{name}  ({round(w)} × {round(hh)})", (w, hh))
        self.ab_preset.activated.connect(self._ab_preset)
        v.addWidget(self.ab_preset)
        self.ab_bg = GR.ColorButton("#FFFFFF", allow_none=True, extra=extra)
        self.ab_bg.changed.connect(lambda c: self._ab_prop("bg", _from_btn(c)))
        v.addWidget(_field("Fondo (sin color = transparente)", self.ab_bg))
        row = QHBoxLayout()
        b_new = QPushButton("Mesa nueva")
        b_new.clicked.connect(self.add_artboard)
        b_del = QPushButton("Quitar")
        b_del.clicked.connect(self.remove_artboard)
        row.addWidget(b_new)
        row.addWidget(b_del)
        v.addLayout(row)
        self.panel.addWidget(self.sec_ab)

        # Capas
        self.sec_layers, v = UI.section("Capas")
        self.tree = QTreeWidget()
        self.tree.setObjectName("vecLayers")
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
        self.tree.setMinimumHeight(220)
        self.tree.itemSelectionChanged.connect(self._tree_selection)
        self.tree.itemClicked.connect(self._tree_clicked)
        self.tree.itemChanged.connect(self._tree_renamed)
        v.addWidget(self.tree, 1)
        row = QHBoxLayout()
        row.setSpacing(2)
        for ic, tip, fn in (("plus", "Capa nueva", self.add_layer),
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
        self.panel.addWidget(self.sec_layers, 1)
        sc.setWidget(body)
        outer.addWidget(sc)
        return f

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
        c = self.canvas
        table = [
            ("Ctrl+Z", self.undo), ("Ctrl+Shift+Z", self.redo), ("Ctrl+Y", self.redo),
            ("Ctrl+S", self.save_now), ("Ctrl+Shift+S", self.save_as), ("Ctrl+N", self.new_document),
            ("Ctrl+E", self.export_dialog), ("Ctrl+Shift+I", self.import_dialog),
            ("Ctrl+G", c.group), ("Ctrl+Shift+G", c.ungroup), ("Ctrl+D", c.duplicate), ("Ctrl+A", c.select_all),
            ("Ctrl+C", c.copy_selection), ("Ctrl+X", lambda: c.copy_selection(cut=True)), ("Ctrl+V", c.paste),
            ("Ctrl+Shift+V", lambda: c.paste(in_place=True)),
            ("Ctrl+]", lambda: c.reorder("forward")), ("Ctrl+[", lambda: c.reorder("backward")),
            ("Ctrl+Shift+]", lambda: c.reorder("front")), ("Ctrl+Shift+[", lambda: c.reorder("back")),
            ("Ctrl+0", c.fit_all), ("Ctrl+Shift+0", lambda: c.fit_artboard()), ("Ctrl+1", lambda: c.set_zoom(1.0)),
            ("Ctrl+=", lambda: c.set_zoom(c.zoom * 1.25)), ("Ctrl++", lambda: c.set_zoom(c.zoom * 1.25)),
            ("Ctrl+-", lambda: c.set_zoom(c.zoom / 1.25)),
            ("Ctrl+Shift+O", self.canvas_convert), ("Shift+X", self.swap_fill_stroke), ("D", self.default_colors),
            ("Ctrl+Shift+T", self.convert_to_vector),
            ("Ctrl+8", lambda: c.make_compound()), ("Ctrl+Alt+Shift+8", lambda: c.release_compound()),
        ]
        for k, fn in table:
            s = QShortcut(QKeySequence(k), self, fn)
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
        m.addAction(I.icon("save", 16), "Guardar  (Ctrl+S)", self.save_now)
        m.addAction("Guardar como…  (Ctrl+Mayús+S)", self.save_as)
        m.addAction("Duplicar el documento", self.duplicate_document)
        m.addSeparator()
        m.addAction(I.icon("vector", 16), "Importar SVG…  (Ctrl+Mayús+I)", self.import_dialog)
        m.addAction(I.icon("image", 16), "Colocar imagen…", self.place_image_dialog)
        m.addAction(I.icon("wand", 16), self._vectorize_label() + "  (Ctrl+Mayús+T)", self.convert_to_vector)
        m.addSeparator()
        m.addAction(I.icon("export", 16), "Exportar…  (Ctrl+E)", self.export_dialog)
        m.addSeparator()
        m.addAction(I.icon("open", 16), "Abrir la carpeta de documentos", self._open_dir)
        m.addAction(I.icon("trash", 16), "Borrar este documento…", self.delete_document)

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
                                           "Documentos y SVG (*.pfvector *.svg);;PhootFlow Vector (*.pfvector);;"
                                           "SVG (*.svg)")
        if p:
            self.open_path(p)

    def open_path(self, p: str, quiet: bool = False) -> bool:
        try:
            if p.lower().endswith(".svg"):
                doc, rep = VS.open_svg_as_document(p)
                self.set_document(doc, self._unique_path(doc["name"]))
                self.history.dirty = True
                self.save_now()
                self.st_msg.setText(f"SVG abierto: {rep.summary()}")
            else:
                self.set_document(VM.load(p), p)
            return True
        except (OSError, ValueError, SyntaxError) as e:
            if not quiet:
                QMessageBox.warning(self, "Vector", f"No se pudo abrir el archivo:\n{e}")
            return False

    def save_now(self) -> None:
        if not self.path or not self.history.dirty:
            return
        try:
            VM.save(self.doc, self.path)
            self.history.mark_saved()
            self.st_msg.setText("Guardado")
        except OSError as e:
            self.st_msg.setText(f"No se pudo guardar: {e}")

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
        self.save_now()
        doc = copy.deepcopy(self.doc)
        doc["name"] = self.doc.get("name", "") + " (copia)"
        self.set_document(doc, self._unique_path(doc["name"]))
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
                QMessageBox.warning(self, "Vector", str(e))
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
            QMessageBox.warning(self, "Convertir en vector", str(e))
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
                    self.open_path(p)
                    return
                elif ext in IMG_EXT:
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
            except (OSError, ValueError, SyntaxError) as e:
                msgs.append(f"{os.path.basename(p)}: {e}")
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
            QMessageBox.warning(self, "Exportar", f"No se pudo exportar:\n{e}")
            return
        self.st_msg.setText(f"Exportado: {', '.join(os.path.basename(p) for p in paths)}")

    # ------------------------------------------------------------------ historial y cambios
    def _do(self, label, fn, merge=""):
        return self.canvas.do(label, fn, merge)

    def undo(self) -> None:
        label = self.history.undo()
        self.canvas.touch()
        if label:
            self.st_msg.setText(f"Deshecho: {label}")

    def redo(self) -> None:
        label = self.history.redo()
        self.canvas.touch()
        if label:
            self.st_msg.setText(f"Rehecho: {label}")

    def _history_changed(self) -> None:
        if not hasattr(self, "b_undo"):
            return
        self.b_undo.setEnabled(self.history.can_undo())
        self.b_redo.setEnabled(self.history.can_redo())
        u = self.history.undo_stack[-1].label if self.history.undo_stack else ""
        r = self.history.redo_stack[-1].label if self.history.redo_stack else ""
        self.b_undo.setToolTip(f"Deshacer {u} (Ctrl+Z)" if u else "Deshacer (Ctrl+Z)")
        self.b_redo.setToolTip(f"Rehacer {r} (Ctrl+Mayús+Z)" if r else "Rehacer (Ctrl+Mayús+Z)")
        if self.history.dirty and not self._loading:
            self.save_timer.start()

    def _doc_changed(self) -> None:
        if self.history.active is None:  # durante un arrastre no se rehace el árbol ni los paneles
            self.tree_timer.start()
            self._refresh_panels()
            if self.name_edit.text() != self.doc.get("name", "") and not self.name_edit.hasFocus():
                self.name_edit.setText(self.doc.get("name", ""))

    def _view_changed(self) -> None:
        self.zoom_box.lineEdit().setText(f"{round(self.canvas.zoom * 100)} %")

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
        if b and not b.isChecked():
            b.setChecked(True)
        self._refresh_panels()

    # ------------------------------------------------------------------ paneles
    def _refresh_panels(self) -> None:
        if self._loading:
            return
        c = self.canvas
        nodes = c.selected_nodes()
        art = c.tool == "artboard"
        self.sec_ab.setVisible(art)
        self.sec_tf.setVisible(bool(nodes) and not art)
        self.st_sel.setText(f"{len(nodes)} elegido{'s' if len(nodes) != 1 else ''}" if nodes else "")
        widgets = [self.f_x, self.f_y, self.f_w, self.f_h, self.f_rot, self.f_sw, self.f_cap, self.f_join,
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
            self.f_sw.setValue(st.get("stroke_w", 1.0))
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
            self.sec_text.setVisible((bool(texts) or c.tool == "text") and not art)
            tp = texts[0] if texts else c.text_defaults
            self.t_family.setCurrentFont(QFont(tp.get("family", "Segoe UI")))
            self.t_size.setValue(tp.get("size", 48))
            wi = min(range(len(WEIGHTS)), key=lambda k: abs(WEIGHTS[k][0] - int(tp.get("weight", 400))))
            self.t_weight.setCurrentIndex(wi)
            self.t_lh.setValue(round(tp.get("line_height", 1.2) * 100))
            self.t_tr.setValue(tp.get("tracking", 0.0))
            self.t_italic.setChecked(bool(tp.get("italic")))
            self.t_align.get(tp.get("align", "left"), self.t_align["left"]).setChecked(True)
            self.sec_pf.setVisible(len(VO.top_level(self.doc, c.sel)) >= 2 and not art)
            self.sec_shape.setVisible(bool(kinds & {"rect", "polygon", "ellipse", "line"}) and not art)
            self.w_rx.setVisible("rect" in kinds)
            self.w_sides.setVisible("polygon" in kinds or c.tool == "polygon")
            self.w_star.setVisible("polygon" in kinds or c.tool == "polygon")
            if c.tool == "polygon" and not nodes:
                self.sec_shape.setVisible(True)
                self.w_rx.setVisible(False)
            self.b_topath.setVisible(bool(kinds & {"rect", "polygon", "ellipse", "line"}))
            if "path" in kinds and any(len(n.get("subs", [])) > 1 for n in nodes if n["type"] == "path"):
                self.sec_pf.setVisible(not art)  # para «Liberar» un trazado compuesto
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
            btn.setText(" Lineal" if v["type"] == "linear" else " Radial")
            btn.setToolTip("Degradado: edítalo debajo, o elige un color para volver a color plano")
        else:
            btn.set(_to_btn(v))
            btn.setToolTip("")

    def _refresh_gradient(self, st: dict, leaf) -> None:
        v = st.get(self.paint_target)
        kind = v["type"] if VP.is_grad(v) else "flat"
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
        col = c if VP.is_grad(c) else _from_btn(c)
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
    def _rebuild_tree(self) -> None:
        t = self.tree
        expanded = {it.data(0, Qt.UserRole) for it in self._tree_items() if it.isExpanded()}
        first = not hasattr(self, "_tree_built")
        self._tree_built = True
        t.blockSignals(True)
        t.clear()

        def add(parent_item, n):
            it = QTreeWidgetItem([n.get("name") or VM.TYPE_NAMES.get(n["type"], ""), "", ""])
            it.setData(0, Qt.UserRole, n["id"])
            it.setFlags(it.flags() | Qt.ItemIsEditable)
            it.setIcon(0, I.icon("layers" if n.get("layer") else {"group": "group", "rect": "rect",
                                                                    "ellipse": "ellipse", "polygon": "polygon",
                                                                    "line": "line", "path": "pen",
                                                                    "image": "image", "text": "text"}.get(n["type"], "info"), 14))
            it.setIcon(1, I.icon("eye" if n.get("visible", True) else "eye_off", 14))
            it.setIcon(2, I.icon("lock" if n.get("locked") else "unlock", 14,
                                 T.ACCENT_HOVER if n.get("locked") else T.FAINT))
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
            for ch in reversed(n.get("children", [])):  # arriba en la lista = arriba en el dibujo
                add(it, ch)
            if n["id"] in expanded or (first and n.get("layer")) or (n.get("layer") and n["id"] not in expanded
                                                                       and n["id"] == self.canvas.active_layer):
                it.setExpanded(True)
        for lay in reversed(VM.layers(self.doc)):
            add(None, lay)
        t.blockSignals(False)
        self._sync_tree_selection()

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
        self.tree.blockSignals(True)
        for it in self._tree_items():
            nid = it.data(0, Qt.UserRole)
            it.setSelected(nid in sel)
            if nid == self.canvas.active_layer:
                it.setForeground(0, QColor(T.ACCENT_HOVER))
            else:
                it.setForeground(0, QColor(T.TEXT))
        self.tree.blockSignals(False)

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
        if n is not None and name and name != n.get("name"):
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
        self._do("Orden", lambda tx: VO.reorder(tx, self.doc, ids, how))

    def _delete_from_tree(self) -> None:
        ids = self._tree_targets()
        if not ids:
            return
        self._do("Borrar", lambda tx: VO.delete(tx, self.doc, ids))
        self.canvas.set_selection([])

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.canvas.setFocus()
