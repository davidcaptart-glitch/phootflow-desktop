"""Entorno Graphics: diseño tipo Canva con herramientas de Illustrator.

- Canva: tamaños para redes e imprenta, plantillas, fotos de la carpeta abierta (arrastrar y soltar o rellenar
  huecos), texto, formas, marcos, capas, alinear con imán, deshacer/rehacer, autoguardado en «Mis diseños».
- Illustrator (referencia: VectorCraft, Apache-2.0/MIT): pluma Bézier, selección directa de nodos, Buscatrazos
  (unir, restar, intersecar, excluir), degradados, texto a contornos, vectorizar imagen.
- Quitar fondo de fotos y logos (personas con IA local, fondo liso, objeto con GrabCut): se guarda un PNG aparte,
  el original no se toca.
- Exportar: PDF de imprenta (sangrado, marcas de corte, 300 ppp, RGB o CMYK), SVG, PNG y JPG.
"""
from __future__ import annotations

import copy
import json
import math
import os
import trash
import threading
import time

import numpy as np
from PySide6.QtCore import QMimeData, QObject, QPointF, QRectF, QSettings, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QIcon, QImage, QPainter, QPainterPath, QPen,
                           QPixmap, QTransform)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFontComboBox, QFormLayout, QFrame,
                               QGraphicsItem, QGraphicsScene, QGraphicsView, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QMenuBar, QMessageBox,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QStackedWidget, QTabWidget, QToolButton,
                               QVBoxLayout,
                               QWidget, QWidgetAction)

import actions.bind as AB
import actions.graphics as AG
import actions.registry as R
import engine as E
import export_formats as EF
import fx_engine as FX
import fx_ui as FXU
import graphics_engine as G
import graphics_fit as GFIT
import graphics_history as GH
import graphics_textfx as TFX
import icons as I
from history import live as HL
from save_timer import SaveTimer
import theme as T
import ui as PUI
from graphics_style import (  # noqa: F401
    VC,
    ACCENT,
    GUIDE,
    VC_QSS,
    CANVA_QSS,
    vc_icon,
    TOOL_HINTS,
    TEXT_PAIRS,
    TOOL_NAMES,
    TOOLS,
    _btn,
    _swatch_icon,
    _qimage,
    _checker,
)
from graphics_color import (  # noqa: F401
    ColorButton,
    DEFAULT_COLORS,
    _EyeDropper,
)
from graphics_canvas import (  # noqa: F401
    MAX_NODES,
    HANDLES,
    ElementItem,
    _Loader,
    Canvas,
    GE_MIME,
    CLIP_MIME,
)
from graphics_widgets import (  # noqa: F401
    TaskBar,
    PhotoList,
    SayLabel,
)
from graphics_view_props import PropsMixin
from graphics_view_tools import ToolsMixin
from graphics_view_brand import BrandMixin
from graphics_dialogs import (  # noqa: F401
    VectorizeDialog,
    BackgroundDialog,
    EXPORT_FORMATS,
    ExportDialog,
)
from textos import claro, coma

# ------------------------------------------------------------------ entorno

def _backup(path: str, module: str, cfg_dir: str) -> None:
    """La copia de seguridad del documento recién guardado (`storage.hooks.after_save`): solo si el usuario la
    eligió; en segundo plano y nunca falla."""
    try:
        import storage.hooks as SH
        SH.after_save([path], module, cfg_dir=cfg_dir)
    except Exception:  # noqa: BLE001
        pass


class _RecipeHistory:
    """Historial de Graphics para `actions.bind` (recetas de Academy): token, rollback y describe."""

    def __init__(self, view):
        self.view = view

    def token(self):
        return self.view.history_token()

    def rollback(self, token) -> bool:
        return self.view.history_rollback(token)

    def describe(self) -> str:
        d = self.view.d or {}
        return f"el diseño «{d.get('name') or 'sin nombre'}»"

    # historial por acciones (`history.live`): el paso de Graphics (`Snap`) no es JSON; el historial guarda el diseño
    def hist_state(self, token):
        return GH.load(token[1])

    def hist_restore(self, state) -> bool:
        return self.view.history_apply(state)

    def hist_before(self):
        """El diseño antes del último cambio (el primero que ve el historial), o None."""
        st = self.view.undo_st
        return GH.load(st[-1]) if st and st[-1] else None

    def thumbnail(self):
        from history import thumbs as HT
        v = self.view
        return HT.png(G.thumbnail(v.d, v.canvas.cache, HT.SIDE)) if v.d else None


NO_VERSIONS = "Este diseño no tiene otras versiones todavía. Créalas con «Otra versión de este diseño…»."


class GraphicsView(PropsMixin, ToolsMixin, BrandMixin, QWidget):
    thumbs_ready = Signal(int, bytes)

    def __init__(self, cfg_dir: str):
        super().__init__()
        self.cfg_dir = cfg_dir
        self.ddir = G.designs_dir(cfg_dir)
        self._disk = None                  # huella del archivo tal como lo abrimos o guardamos nosotros
        G.OPEN_VIEWS.add(self)
        self.folder = ""
        self.items: dict[str, ElementItem] = {}
        self.undo_st: list[str] = []
        self.redo_st: list[str] = []
        self._last = ""
        self._co = (None, 0.0)
        self.clip: list[dict] = []
        self.pen_fill = "#F50D8A"
        self.pen_stroke = "#05070F"
        self._building = False
        self._photo_paths: list[str] = []
        self._closing = False
        self.d = G.design_from_preset("Instagram vertical 4:5")
        self.canvas = Canvas(self)
        self.save_timer = SaveTimer(self, 1500, self.save_now)

        # entorno tipo Canva: inicio («¿Qué diseñamos hoy?») y editor con barra superior, barra lateral de iconos
        # que abre un panel (Diseño, Elementos, Texto, Marca, Subidos, Herramientas, Proyectos), lienzo con la tira
        # de páginas, Propiedades | Capas a la derecha y zoom abajo. Las herramientas de Illustrator (pluma, nodos,
        # Buscatrazos…) siguen en «Herramientas» y en la vista avanzada (Ver › Vista avanzada).
        self.setObjectName("vcRoot")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(VC_QSS + CANVA_QSS)
        self.settings = QSettings("PhootFlow", "Graphics")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.flat_page = self._flat_offer = None              # «Convertir un cartel en diseño» (`flat_poster_ui`)
        self.root_stack = QStackedWidget()
        outer.addWidget(self.root_stack)
        import graphics_home as GH
        self.home = GH.HomePage(self)
        self.root_stack.addWidget(self.home)
        editor = QWidget()
        ev = QVBoxLayout(editor)
        ev.setContentsMargins(0, 0, 0, 0)
        ev.setSpacing(0)
        menubar = self._build_menubar()
        ev.addWidget(menubar)
        ev.addWidget(self._build_topbar(menubar))
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(GFIT.vscroll(self._build_rail()))   # las columnas se desplazan: la ventana cabe en 768 px
        self.flyout = QFrame()
        self.flyout.setObjectName("gFlyout")
        self.flyout.setFixedWidth(360)
        fv = QVBoxLayout(self.flyout)
        fv.setContentsMargins(8, 6, 8, 6)
        fv.addWidget(GFIT.vscroll(self._build_libraries()))
        self.tabs.tabBar().hide()
        h.addWidget(self.flyout)
        self.tools_col = GFIT.vscroll(self._build_tools())
        h.addWidget(self.tools_col)
        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(0)
        self.taskbar = TaskBar(self)
        mid.addWidget(self.taskbar)
        mid.addWidget(self.canvas, 1)
        import team_series_style_ui as TSU
        self.series_band = TSU.install(self, mid, 1)    # «Este cartel es de una serie»: aplicar a todos
        import graphics_versions_ui as GVU
        self.version_strip = GVU.install(self, mid, 2)   # versiones del mismo diseño (D-433)
        mid.addWidget(self._build_pagebar())
        h.addLayout(mid, 1)
        h.addWidget(self._build_right())
        ev.addLayout(h, 1)
        self.hint_bar = self._build_hint()
        ev.addWidget(self.hint_bar)
        ev.addWidget(self._build_status())
        self.root_stack.addWidget(editor)
        self.editor = editor
        self.set_advanced(self.settings.value("advanced", False, type=bool))
        self.show_library(1)
        self.canvas.sc.selectionChanged.connect(self.on_selection)
        self.thumbs_ready.connect(self._on_thumb)
        self._shortcuts()
        self.layers_timer = QTimer(self)
        self.layers_timer.setSingleShot(True)
        self.layers_timer.timeout.connect(self.refresh_layers)
        self.pages_timer = QTimer(self)
        self.pages_timer.setSingleShot(True)
        self.pages_timer.timeout.connect(self.refresh_pages)
        try:  # un diseño guardado que falle no debe impedir abrir PhootFlow
            self.load_design(self._initial_design())
        except Exception:
            import traceback
            traceback.print_exc()
            self._last = None
            d = G.design_from_preset("Instagram vertical 4:5")
            G.apply_template(d, "Post de evento")
            self.load_design(d)
        self.root_stack.setCurrentWidget(self.home)  # se abre en el inicio

    # ---------------------------------------------------------- construcción
    def _build_libraries(self):
        """Bibliotecas (como en VectorCraft): lo de Canva — tamaños y plantillas, fotos, elementos, diseños y marca."""
        tabs = self.tabs = QTabWidget()
        tabs.setObjectName("libTabs")
        tabs.tabBar().setExpanding(False)

        # Diseño: tamaños y plantillas
        pg = QWidget()
        pv = QVBoxLayout(pg)
        pv.setContentsMargins(4, 8, 4, 4)
        import graphics_magic_ui as GMU
        self.styles = GMU.StylesStrip(self)
        pv.addWidget(self.styles)
        sess = _btn("  Diseñar con las fotos de la sesión…", "", "Carrusel, álbum o plantillas ya rellenas con las "
                    "mejores fotos de la carpeta abierta en Events", self.open_session_designer)
        sess.setIcon(I.icon("studio_photo", 16))
        pv.addWidget(sess)
        t = QLabel("NUEVO DISEÑO")
        t.setObjectName("cardTitle")
        pv.addWidget(t)
        self.presets = QListWidget()
        self.presets.setObjectName("list")
        last = ""
        for g, n, ww, hh, u in G.PRESETS:
            if g != last:
                it = QListWidgetItem(g.upper())
                it.setFlags(Qt.NoItemFlags)
                it.setForeground(QColor(T.FAINT))
                self.presets.addItem(it)
                last = g
            it = QListWidgetItem(f"{n}   ·   {ww} × {hh} {u}")
            it.setData(Qt.UserRole, n)
            self.presets.addItem(it)
        self.presets.itemDoubleClicked.connect(lambda it: it.data(Qt.UserRole) and self.new_design(it.data(Qt.UserRole)))
        pv.addWidget(self.presets, 2)
        row = QHBoxLayout()
        self.cw, self.ch = QDoubleSpinBox(), QDoubleSpinBox()
        for sb in (self.cw, self.ch):
            sb.setRange(10, 20000)
            sb.setDecimals(0)
        self.cw.setValue(1080)
        self.ch.setValue(1080)
        self.cu = QComboBox()
        self.cu.addItems(["px", "mm"])
        row.addWidget(self.cw)
        row.addWidget(QLabel("×"))
        row.addWidget(self.ch)
        row.addWidget(self.cu)
        pv.addLayout(row)
        pv.addWidget(_btn("Crear con medidas propias", "ghost", "", lambda: self.load_design(
            G.new_design(self.cw.value(), self.ch.value(), self.cu.currentText()))))
        hint = QLabel("Doble clic en un tamaño para empezar.")
        hint.setObjectName("faint")
        pv.addWidget(hint)
        trow = QHBoxLayout()
        t = QLabel(f"PLANTILLAS ({len(G.TEMPLATES)})")
        t.setObjectName("cardTitle")
        trow.addWidget(t)
        trow.addStretch(1)
        self.tpl_group = QComboBox()
        import graphics_templates as GT
        self.tpl_group.addItems(["Todas"] + GT.GROUPS)
        self.tpl_group.currentTextChanged.connect(self._filter_templates)
        trow.addWidget(self.tpl_group)
        pv.addLayout(trow)
        self.templates = QListWidget()
        self.templates.setViewMode(QListWidget.IconMode)
        self.templates.setIconSize(QSize(110, 110))
        self.templates.setGridSize(QSize(120, 138))
        self.templates.setResizeMode(QListWidget.Adjust)
        self.templates.setMovement(QListWidget.Static)
        self.templates.setWordWrap(True)
        import graphics_templates as GT
        order = {g: i for i, g in enumerate(GT.GROUPS)}
        blank = QPixmap(110, 110)
        blank.fill(QColor(T.SURFACE_3))
        self._tpl_todo = []
        for name in sorted(G.TEMPLATES, key=lambda n: order.get(G.TEMPLATE_GROUP.get(n, ""), 99)):
            it = QListWidgetItem(QIcon(blank), name)
            it.setData(Qt.UserRole, name)
            it.setToolTip(f"{G.TEMPLATE_GROUP.get(name, '')} · {G.TEMPLATE_SIZE[name]}")
            self.templates.addItem(it)
            self._tpl_todo.append(it)
        QTimer.singleShot(200, self._next_template_icon)  # miniaturas poco a poco: no frenan el arranque
        self.templates.itemClicked.connect(lambda it: self.use_template(it.data(Qt.UserRole)))
        self.templates.setToolTip("Clic: aplicar al diseño actual (Ctrl+Z lo deshace); si está vacío, toma el "
                                  "tamaño de la plantilla")
        pv.addWidget(self.templates, 3)
        tabs.addTab(pg, "Diseño")

        # Elementos de internet (Iconify, Openverse/Pexels, Google Fonts)
        import graphics_elements as GEL
        self.elements = GEL.ElementsPanel(self)
        GEL.register_fonts(self.elements.store)
        import graphics_fonts
        graphics_fonts.load()                           # las letras de las plantillas (15 ms)
        tabs.addTab(self.elements, "Elementos")

        # Fotos
        ph = QWidget()
        phv = QVBoxLayout(ph)
        phv.setContentsMargins(4, 8, 4, 4)
        up = _btn("  Subir archivos", "primary", "Fotos, logos (PNG, SVG) o RAW: se guardan en «Subidos» para "
                  "usarlos en cualquier diseño. También puedes soltarlos aquí", self.upload_files)
        up.setIcon(I.icon("cloud", 16, T.WHITE))
        phv.addWidget(up)
        t = QLabel("TUS SUBIDAS")
        t.setObjectName("cardTitle")
        phv.addWidget(t)
        self.uploads = PhotoList()
        self.uploads.setViewMode(QListWidget.IconMode)
        self.uploads.setIconSize(QSize(96, 96))
        self.uploads.setGridSize(QSize(104, 108))
        self.uploads.setResizeMode(QListWidget.Adjust)
        self.uploads.setMovement(QListWidget.Static)
        self.uploads.setDragEnabled(True)
        self.uploads.setAcceptDrops(True)
        self.uploads.on_drop = self.upload_files
        self.uploads.set_hint("Aún no has subido nada.\nSuelta aquí fotos, logos o RAW, o pulsa «Subir archivos».")
        self.uploads.setSelectionMode(QListWidget.ExtendedSelection)
        self.uploads.itemDoubleClicked.connect(lambda it: self.place_photo(it.data(Qt.UserRole)))
        self.uploads.setToolTip("Arrastra al lienzo · doble clic: añadir · suelta aquí archivos para subirlos · "
                                "clic derecho: quitar")
        self.uploads.setContextMenuPolicy(Qt.CustomContextMenu)
        self.uploads.customContextMenuRequested.connect(self._uploads_menu)
        phv.addWidget(self.uploads, 1)
        t = QLabel("FOTOS DE LA SESIÓN")
        t.setObjectName("cardTitle")
        phv.addWidget(t)
        self.photo_info = QLabel("Abre una carpeta en Events para ver aquí sus fotos.")
        self.photo_info.setObjectName("meta")
        self.photo_info.setWordWrap(True)
        phv.addWidget(self.photo_info)
        self.photos = PhotoList()
        self.photos.setViewMode(QListWidget.IconMode)
        self.photos.setIconSize(QSize(112, 112))
        self.photos.setGridSize(QSize(120, 124))
        self.photos.setResizeMode(QListWidget.Adjust)
        self.photos.setMovement(QListWidget.Static)
        self.photos.setDragEnabled(True)
        self.photos.setSelectionMode(QListWidget.ExtendedSelection)
        self.photos.itemDoubleClicked.connect(lambda it: self.place_photo(it.data(Qt.UserRole)))
        self.photos.setToolTip("Arrastra al lienzo o a un hueco de plantilla · doble clic: añadir")
        phv.addWidget(self.photos, 2)
        tabs.addTab(ph, "Fotos")
        QTimer.singleShot(300, self.refresh_uploads)

        # Elementos
        el = QWidget()
        ev = QGridLayout(el)
        ev.setContentsMargins(4, 8, 4, 4)
        t = QLabel("HERRAMIENTAS DE DIBUJO")
        t.setObjectName("cardTitle")
        ev.addWidget(t, 0, 0, 1, 2)
        self.tool_btn2 = {}
        for i, (k, _, tip) in enumerate(TOOLS):
            b = _btn("  " + TOOL_NAMES[k], "", tip, lambda _=False, k=k: self.set_tool(k))
            b.setIcon(vc_icon(k, 18))
            b.setCheckable(True)
            b.setStyleSheet("text-align: left; padding: 7px 10px;")
            ev.addWidget(b, 1 + i // 2, i % 2)
            self.tool_btn2[k] = b
        r = 1 + (len(TOOLS) + 1) // 2
        hint2 = QLabel("Pluma: clic = esquina, arrastrar = curva. Selección directa: edita nodos. "
                       "Atajos: V, A, P, T, M, L, H, Z.")
        hint2.setObjectName("faint")
        hint2.setWordWrap(True)
        ev.addWidget(hint2, r, 0, 1, 2)
        r += 1
        for title, items in (("TEXTO", [("Añadir título", lambda: self.add_text("title")),
                                        ("Añadir subtítulo", lambda: self.add_text("subtitle")),
                                        ("Añadir texto", lambda: self.add_text("body"))]),
                             ("FORMAS", [("▭ Rectángulo", lambda: self.add_shape("rect")),
                                         ("◯ Círculo", lambda: self.add_shape("ellipse")),
                                         ("△ Triángulo", lambda: self.add_shape("triangle")),
                                         ("☆ Estrella", lambda: self.add_shape("star")),
                                         ("— Línea", lambda: self.add_shape("line"))]),
                             ("CÓDIGO QR", [("▦ Código QR…", self.add_qr)]),
                             ("MARCOS DE FOTO", [("▭ Rectangular", lambda: self.add_frame("rect")),
                                                 ("◯ Circular", lambda: self.add_frame("ellipse")),
                                                 ("☆ Estrella", lambda: self.add_frame("star")),
                                                 ("△ Triangular", lambda: self.add_frame("triangle"))])):
            t = QLabel(title)
            t.setObjectName("cardTitle")
            ev.addWidget(t, r, 0, 1, 2)
            r += 1
            for i, (txt, cb) in enumerate(items):
                ev.addWidget(_btn(txt, "", "", cb), r + i // 2, i % 2)
            r += (len(items) + 1) // 2
        ev.setRowStretch(r, 1)
        tabs.addTab(el, "Herramientas")

        # Mis diseños
        md = QWidget()
        mv = QVBoxLayout(md)
        mv.setContentsMargins(4, 8, 4, 4)
        self.mine = QListWidget()
        self.mine.setViewMode(QListWidget.IconMode)
        self.mine.setIconSize(QSize(110, 110))
        self.mine.setGridSize(QSize(136, 166))
        self.mine.setResizeMode(QListWidget.Adjust)
        self.mine.setMovement(QListWidget.Static)
        self.mine.setWordWrap(True)
        self.mine.itemDoubleClicked.connect(lambda it: self.open_path(it.data(Qt.UserRole)))
        mv.addWidget(self.mine, 1)
        row = QHBoxLayout()
        row.addWidget(_btn("Abrir", "", "", self.open_design))
        row.addWidget(_btn("Duplicar", "", "", self.duplicate_design))
        row.addWidget(_btn("Eliminar", "", "", self.delete_design))
        mv.addLayout(row)
        tabs.addTab(md, "Míos")
        tabs.addTab(self._build_brand_panel(), "Marca")
        tabs.addTab(self._build_text_panel(), "Texto")
        tabs.currentChanged.connect(lambda i: tabs.widget(i) is md and self.refresh_mine())
        return tabs

    def _next_template_icon(self):
        if self._closing or not self._tpl_todo:
            return
        it = self._tpl_todo.pop(0)
        try:
            it.setIcon(self._template_icon(it.data(Qt.UserRole)))
        except RuntimeError:  # la lista ya no existe
            return
        QTimer.singleShot(0, self._next_template_icon)

    def _filter_templates(self, group):
        for i in range(self.templates.count()):
            it = self.templates.item(i)
            it.setHidden(group != "Todas" and G.TEMPLATE_GROUP.get(it.data(Qt.UserRole)) != group)

    def _template_icon(self, name, side=110):
        import graphics_home as GH
        return QIcon(QPixmap.fromImage(GH.template_thumb(name, side)))

    def _build_tools(self):
        w = QFrame()
        w.setObjectName("vcTools")
        w.setFixedWidth(52)
        v = QVBoxLayout(w)
        v.setContentsMargins(5, 10, 5, 10)
        v.setSpacing(4)
        self.tool_btn = {}
        grp = QButtonGroup(self)
        for k, _, tip in TOOLS:
            b = QPushButton()
            b.setObjectName("vcTool")
            b.setIcon(vc_icon(k))
            b.setIconSize(QSize(22, 22))
            b.setFixedSize(40, 38)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _, k=k: self.set_tool(k))
            grp.addButton(b)
            v.addWidget(b, 0, Qt.AlignHCenter)
            self.tool_btn[k] = b
        self.tool_btn["select"].setChecked(True)
        v.addStretch(1)
        # relleno y contorno para lo que se dibuje (pluma, formas), como los cuadros de Illustrator/VectorCraft
        self.fill_btn = ColorButton(self.pen_fill, True, self.design_colors)
        self.stroke_btn = ColorButton(self.pen_stroke, False, self.design_colors)
        for b, tip in ((self.fill_btn, "Relleno de lo que dibujes (pluma, formas)"),
                       (self.stroke_btn, "Contorno de lo que dibujes con la pluma")):
            b.setText("")
            b.setFixedSize(30, 30)
            b.setIconSize(QSize(22, 22))
            b.setToolTip(tip)
            v.addWidget(b, 0, Qt.AlignHCenter)
        self.fill_btn.changed.connect(lambda c: (setattr(self, "pen_fill", c), self.fill_btn.setText("")))
        self.stroke_btn.changed.connect(lambda c: (setattr(self, "pen_stroke", c), self.stroke_btn.setText("")))
        return w

    def _build_topbar(self, menubar):
        """Barra superior: Inicio, Archivo (todos los menús), Redimensionar, deshacer/rehacer, nombre y Exportar."""
        w = QFrame()
        w.setObjectName("gTop")
        w.setFixedHeight(48)
        h = QHBoxLayout(w)
        h.setContentsMargins(8, 6, 12, 6)
        h.setSpacing(2)
        home = _btn("", "gTopBtn", "Inicio: tus diseños, plantillas y crear uno nuevo", self.open_home)
        home.setIcon(I.icon("events", 18, T.TEXT_STRONG))
        home.setIconSize(QSize(18, 18))
        h.addWidget(home)
        arch = PUI.collapse_menubar(menubar, self, h, 1)
        arch.setText("Archivo")
        arch.setToolButtonStyle(Qt.ToolButtonTextOnly)
        arch.setObjectName("")
        arch.setToolTip("Archivo, Edición, Objeto, Texto, Ver… (o busca la acción con Ctrl+K)")
        rs = QToolButton()
        rs.setText("Redimensionar")
        rs.setPopupMode(QToolButton.InstantPopup)
        rs.setToolTip("Cambia el tamaño del diseño escalando su contenido, o haz una copia con otro tamaño")
        rs.setCursor(Qt.PointingHandCursor)
        m = QMenu(rs)
        cp = m.addMenu("Copiar con otro tamaño")
        m.addSeparator()
        for g in G.PRESET_GROUPS:
            sub, sub2 = m.addMenu(g), cp.addMenu(g)
            for gg, n, ww, hh, u in G.PRESETS:
                if gg == g:
                    sub.addAction(f"{n}   ({coma(ww):g} × {coma(hh):g} {u})").triggered.connect(
                        lambda _=False, n=n: self.resize_design(n))
                    sub2.addAction(f"{n}   ({coma(ww):g} × {coma(hh):g} {u})").triggered.connect(
                        lambda _=False, n=n: self.copy_resized(n))
        rs.setMenu(m)
        h.addWidget(rs)
        h.addSpacing(6)
        self.top_undo = _btn("", "gTopBtn", "Deshacer (Ctrl+Z)", self.undo)
        self.top_undo.setIcon(I.icon("undo", 18, T.TEXT_STRONG))
        self.top_redo = _btn("", "gTopBtn", "Rehacer (Ctrl+Y)", self.redo)
        self.top_redo.setIcon(QIcon(I.pixmap("undo", 18, T.TEXT_STRONG).transformed(QTransform().scale(-1, 1))))
        for b_ in (self.top_undo, self.top_redo):
            b_.setIconSize(QSize(18, 18))
            h.addWidget(b_)
        self.saved_lbl = SayLabel(self)
        h.addSpacing(6)
        h.addWidget(self.saved_lbl)
        h.addStretch(1)
        self.name = QLineEdit()
        self.name.setObjectName("gTopName")
        self.name.setMinimumWidth(180)
        self.name.setMaximumWidth(320)
        self.name.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.name.setToolTip("Nombre del diseño (clic para cambiarlo)")
        self.name.editingFinished.connect(self._rename)
        h.addWidget(self.name)
        self.top_size = QLabel("")
        h.addWidget(self.top_size)
        h.addStretch(1)
        pv = _btn("▶", "gTopBtn", "Vista previa de la animación (todas las páginas)", self.preview_animation)
        h.addWidget(pv)
        h.addSpacing(6)
        ex = _btn("  Exportar", "gExport", "PDF de imprenta, PNG, JPG, SVG o vídeo MP4 (Ctrl+E)", self.export)
        ex.setIcon(I.icon("export", 16, "#13204d"))
        h.addWidget(ex)
        return w

    def _build_rail(self):
        """Barra lateral de iconos: cada botón abre (o cierra) su panel."""
        w = QFrame()
        w.setObjectName("gRail")
        w.setFixedWidth(74)
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 8, 4, 8)
        v.setSpacing(2)
        self.rail_btn = {}
        for i, text, ic in ((0, "Diseño", "lut"), (1, "Elementos", "graphics"), (6, "Texto", None),
                            (5, "Marca", "palette"), (2, "Subidos", "cloud"), (3, "Herramientas", "wand"),
                            (4, "Proyectos", "folder")):
            b = QToolButton()
            b.setObjectName("gRailBtn")
            b.setIcon(vc_icon("text", 22) if ic is None else I.icon(ic, 22))
            b.setIconSize(QSize(22, 22))
            b.setText(text)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setCheckable(True)
            b.setFixedSize(68, 58)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.toggle_panel(i))
            v.addWidget(b, 0, Qt.AlignHCenter)
            self.rail_btn[i] = b
        v.addStretch(1)
        return w

    def _build_pagebar(self):
        """Bajo el lienzo: tira de páginas (se enseña con «Páginas») y «+ Añadir una página»."""
        w = QFrame()
        w.setObjectName("gPagebar")
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 4, 24, 8)
        v.setSpacing(6)
        self.page_strip = QListWidget()
        self.page_strip.setViewMode(QListWidget.IconMode)
        self.page_strip.setFlow(QListWidget.LeftToRight)
        self.page_strip.setWrapping(False)
        self.page_strip.setMovement(QListWidget.Snap)
        self.page_strip.setDragDropMode(QListWidget.InternalMove)
        self.page_strip.setDefaultDropAction(Qt.MoveAction)
        self.page_strip.model().rowsMoved.connect(lambda *_: QTimer.singleShot(0, self._strip_moved))
        self.page_strip.setToolTip("Clic: ir a la página · arrastra para cambiar el orden")
        self.page_strip.setIconSize(QSize(96, 80))
        self.page_strip.setGridSize(QSize(112, 106))
        self.page_strip.setFixedHeight(116)
        self.page_strip.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.page_strip.itemClicked.connect(lambda it: self.goto_page(self.page_strip.row(it)))
        self.page_strip.setContextMenuPolicy(Qt.CustomContextMenu)
        self.page_strip.customContextMenuRequested.connect(
            lambda pos: self._page_menu().exec(self.page_strip.viewport().mapToGlobal(pos)))
        self.page_strip.hide()
        v.addWidget(self.page_strip)
        row = QHBoxLayout()
        row.setSpacing(0)
        add = _btn("+  Añadir una página", "gAddPage", "Página nueva en blanco detrás de la actual",
                   lambda: self.page_op("add"))
        row.addWidget(add, 1)
        more = QToolButton()
        more.setText("▾")
        more.setToolTip("Duplicar, mover o eliminar la página")
        more.setPopupMode(QToolButton.InstantPopup)
        more.setStyleSheet(f"QToolButton {{ border: 1px solid {T.EDGE_HOVER}; border-radius: 6px; padding: 6px 10px; }} "
                           "QToolButton::menu-indicator { image: none; }")
        more.setMenu(self._page_menu())
        row.addSpacing(4)
        row.addWidget(more)
        v.addLayout(row)
        return w

    def _page_menu(self):
        m = QMenu(self)
        for e_ in (("Página nueva", "add"), ("Duplicar esta página", "dup"), ("Mover antes", "left"),
                   ("Mover después", "right"), None, ("Eliminar esta página", "del")):
            if e_ is None:
                m.addSeparator()
                continue
            m.addAction(e_[0]).triggered.connect(lambda _=False, op=e_[1]: self.page_op(op))
        return m

    def _build_text_panel(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 8, 4, 4)
        v.setSpacing(8)
        for role, txt, pt, bold in (("title", "Añadir un título", 17, True),
                                     ("subtitle", "Añadir un subtítulo", 12.5, True),
                                     ("body", "Añadir un poco de texto", 9.5, False)):
            b = _btn(txt, "gTextBtn", "", lambda _=False, r=role: self.add_text(r))
            b.setStyleSheet(f"font-size: {pt}pt; font-weight: {700 if bold else 400};")
            v.addWidget(b)
        t = QLabel("COMBINACIONES DE FUENTES")
        t.setObjectName("cardTitle")
        v.addWidget(t)
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, (name, tf, bf, sample) in enumerate(TEXT_PAIRS):
            b = _btn(sample.split("\n")[0].replace("&", "&&"), "gTextBtn", f"{name}: título en {tf} y texto en {bf}",
                     lambda _=False, tf=tf, bf=bf, sm=sample: self.add_text_pair(sm, tf, bf))
            b.setStyleSheet(f"font-family: '{tf}'; font-size: 10.5pt; padding: 6px 4px;")
            b.setMinimumHeight(52)
            grid.addWidget(b, i // 2, i % 2)
        v.addLayout(grid)
        v.addWidget(_btn("Más fuentes de Google Fonts…", "ghost", "Pestaña Elementos › Fuentes",
                         self._show_fonts))
        hint = QLabel("Doble clic en un texto del lienzo para escribir. En Propiedades cambias fuente, tamaño, "
                      "color, curva y sombra.")
        hint.setObjectName("faint")
        hint.setWordWrap(True)
        v.addWidget(hint)
        v.addStretch(1)
        return w

    def _show_fonts(self):
        self.show_library(1)
        self.elements.set_mode("fonts")

    def add_text_pair(self, sample, title_font, body_font):
        """Título y texto con una pareja de fuentes, uno debajo del otro, centrados en la página."""
        title, body = sample.split("\n", 1)
        col = "#FFFFFF" if self._dark_bg() else "#05070F"
        t = G.text_el(self.d, title, "title", color=col, font=title_font)
        b = G.text_el(self.d, body, "body", color=col, font=body_font)
        for e in (t, b):
            e["h"] = G.text_height(e)
            e["x"] = (self.d["w"] - e["w"]) / 2
        t["y"] = self.d["h"] * 0.42 - t["h"]
        b["y"] = t["y"] + t["h"] + self.d["h"] * 0.02
        self.d["elements"] += [t, b]
        self.rebuild(select=[t["id"], b["id"]])
        self.commit()

    def set_advanced(self, on: bool):
        """Vista avanzada: columna de herramientas a la izquierda y línea de ayuda (como Illustrator)."""
        on = bool(on)
        self.tools_col.setVisible(on)
        self.hint_bar.setVisible(on)
        self.settings.setValue("advanced", on)
        if hasattr(self, "adv_act") and self.adv_act.isChecked() != on:
            self.adv_act.blockSignals(True)
            self.adv_act.setChecked(on)
            self.adv_act.blockSignals(False)

    def toggle_fullscreen(self):
        win = self.window()
        win.showNormal() if win.isFullScreen() else win.showFullScreen()

    # ---------------------------------------------------------- inicio y creación
    def open_home(self):
        self.save_now()
        self.root_stack.setCurrentWidget(self.home)
        self.home.refresh()

    def open_editor(self, panel: str | None = None):
        self.root_stack.setCurrentWidget(self.editor)
        if panel == "brand":
            self.show_library(5)
        QTimer.singleShot(0, self.canvas.fit)

    def used_presets(self) -> list[str]:
        """Tamaños de los diseños guardados, del más usado al menos (para «Más usados»)."""
        count: dict[str, int] = {}
        for _, d in G.list_designs(self.ddir):
            for g, n, w, h, u in G.PRESETS:
                ww, hh = (G.mm_to_px(w), G.mm_to_px(h)) if u == "mm" else (w, h)
                if abs(ww - d["w"]) < 2 and abs(hh - d["h"]) < 2:
                    count[n] = count.get(n, 0) + 1
                    break
        return sorted(count, key=lambda n: -count[n])

    def open_create_dialog(self, start: str = ""):
        import graphics_home as GH
        dlg = GH.CreateDialog(self, self.used_presets(), start)
        if dlg.exec() != QDialog.Accepted or not dlg.choice:
            return
        c = dlg.choice
        if c[0] == "preset":
            self.new_from_preset(c[1])
        elif c[0] == "custom":
            self.new_custom(c[1], c[2], c[3])
        else:
            self.upload_new()

    def open_session_designer(self):
        """Carrusel, álbum o plantillas rellenas con las mejores fotos de la sesión (graphics_magic)."""
        import graphics_magic_ui as GMU
        folder = self.folder
        if not folder:
            folder = QFileDialog.getExistingDirectory(self, "Carpeta de la sesión", "")
            if not folder:
                return
            self.set_folder(folder)
        dlg = GMU.SessionDialog(self, folder)
        if dlg.exec() != QDialog.Accepted or dlg.result_design is None:
            return
        if dlg.folder != self.folder:
            self.set_folder(dlg.folder)
        self._start(dlg.result_design)
        self.save_now()

    def _start(self, d: dict):
        self.load_design(d)
        self.open_editor()

    def new_from_preset(self, name: str):
        d = G.design_from_preset(name)
        d["name"] = "Diseño sin título"
        self._start(d)

    def new_custom(self, w: float, h: float, unit: str = "px"):
        self._start(G.new_design(w, h, unit))

    def new_from_template(self, name: str):
        d = G.design_from_preset(G.TEMPLATE_SIZE[name])
        d["name"] = name
        G.apply_template(d, name)
        self._start(d)
        self.save_now()

    def upload_new(self, path: str = ""):
        """Diseño nuevo del tamaño de una imagen, con la imagen de fondo a sangre."""
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Subir una imagen", self.folder,
                                                  "Imágenes (*.jpg *.jpeg *.png *.tif *.tiff *.webp *.bmp)")
        if not path:
            return
        img = QImage(path)
        if img.isNull():
            QMessageBox.warning(self, "Subir una imagen", "No se pudo abrir la imagen.")
            return
        k = min(1.0, 4000 / max(img.width(), img.height()))
        d = G.new_design(round(img.width() * k), round(img.height() * k), "px",
                         name=os.path.splitext(os.path.basename(path))[0])
        el = G.image_el(d, path, img.width() / max(1, img.height()))
        el.update(x=0.0, y=0.0, w=float(d["w"]), h=float(d["h"]))
        d["elements"].append(el)
        self._start(d)
        self.save_now()

    def copy_resized(self, preset: str):
        self.duplicate_design()
        self.resize_design(preset)

    def open_path_editor(self, path: str):
        self.open_path(path)
        self.open_editor()

    def duplicate_path(self, path: str):
        try:
            d = G.load(path)
        except Exception:
            return
        d["id"] = G.new_id()
        d["name"] = (d.get("name") or "Diseño") + " (copia)"
        G.save(d, self.ddir)
        png = os.path.splitext(path)[0] + ".png"
        if os.path.exists(png):
            import shutil
            shutil.copyfile(png, os.path.join(self.ddir, d["id"] + ".png"))

    def rename_path(self, path: str, name: str):
        if os.path.normcase(path) == os.path.normcase(os.path.join(self.ddir, self.d["id"] + ".json")):
            self.name.setText(name)
            self._rename()
            self.save_now()
            return
        try:
            d = G.load(path)
            d["name"] = name
            G.save(d, self.ddir)
        except Exception as ex:
            QMessageBox.warning(self, "Cambiar nombre", f"No se pudo: {claro(ex)}")

    def delete_path(self, path: str, name: str) -> bool:
        if QMessageBox.question(self, "Eliminar diseño", f"¿Eliminar «{name}»? Va a la Papelera. Las fotos que "
                                                         "usa no se tocan.") != QMessageBox.Yes:
            return False
        for p in (path, os.path.splitext(path)[0] + ".png"):
            try:
                trash.remove(p)
            except OSError:
                pass
        if os.path.normcase(path) == os.path.normcase(os.path.join(self.ddir, self.d["id"] + ".json")):
            self._last = ""
            self.load_design(G.design_from_preset("Instagram cuadrado"))
        self.refresh_mine()
        return True

    ELEMENT_MENU = (("Copiar", "edit.copy"), ("Cortar", "edit.cut"), ("Pegar", "edit.paste"), ("Duplicar", "edit.duplicate"), None,
                    ("Copiar estilo", "edit.copy_style"), ("Pegar estilo", "edit.paste_style"), None,
                    ("Traer al frente", "arrange.front"), ("Traer adelante", "arrange.forward"), ("Enviar atrás", "arrange.backward"),
                    ("Enviar al fondo", "arrange.back"), None, ("Agrupar", "object.group"), ("Desagrupar", "object.ungroup"),
                    ("Bloquear o desbloquear", "object.lock"), None, ("Eliminar", "edit.delete"))

    def element_menu(self, el: dict) -> QMenu:
        """El botón derecho sobre un elemento: lo elige, si no lo estaba, y da lo de cada día (acciones del registro, con sus teclas)."""
        if el["id"] not in [e["id"] for e in self.selected()]:
            self.rebuild(select=[el["id"]])
        sel, handlers, m = self.selected(), self.action_handlers(), QMenu(self)
        off = {"arrange.forward": len(self.d["elements"]) < 2, "object.group": len(sel) < 2, "object.ungroup": not any(e.get("group") for e in sel),
               "edit.paste_style": not getattr(self, "_style_clip", None)}
        for k in ("front", "backward", "back"):
            off["arrange." + k] = off["arrange.forward"]
        for e_ in self.ELEMENT_MENU:
            if e_ is None:
                m.addSeparator()
                continue
            aid = "graphics." + e_[1]
            keys = AB.keys_for(aid)
            a = m.addAction(e_[0] + (f"\t{AB.display_keys(keys[:1])}" if keys else ""))
            a.setData(aid)
            a.setEnabled(not off.get(e_[1]))
            a.triggered.connect(lambda _=False, aid=aid: handlers[aid]())
        return m

    def _build_menubar(self):
        mb = QMenuBar()
        self.menu_bar = mb                         # todas sus entradas son acciones del registro (`data` = id)
        mb.setNativeMenuBar(False)
        handlers = self.action_handlers()

        def item(m, txt, aid, check=False):
            """Una entrada del menú = una acción del registro (Ctrl+K, recetas y el futuro oyente de INSIGHTS la ven
            igual). Las teclas `via="menu"` las lleva la entrada; las demás las pone la ventana y aquí solo se leen."""
            a = m.addAction(txt)
            a.setData(aid)
            act = R.get(aid)
            if act is not None and act.via == "menu":
                AB.menu_action(a, aid, owner=self)
            elif act is not None and act.keys:
                a.setText(f"{txt}\t{AB.display_keys(act.keys[:1])}")
            if check:                                  # casilla: el clic la marca; Ctrl+K la cambia con su función
                a.setCheckable(True)
            else:
                a.triggered.connect(lambda _=False, aid=aid: handlers[aid]())
            return a

        def menu(title, entries):
            m = mb.addMenu(title)
            out = {}
            for e_ in entries:
                if e_ is None:
                    m.addSeparator()
                    continue
                if isinstance(e_[1], list):
                    sub = m.addMenu(e_[0])
                    for t2, aid2 in e_[1]:
                        item(sub, t2, aid2)
                    continue
                out[e_[0]] = item(m, e_[0], e_[1], *e_[2:])
            return out

        menu("Archivo", [
            ("Inicio", "graphics.file.home"),
            ("Crear un diseño…", "graphics.file.new"),
            ("Diseñar con las fotos de la sesión…", "graphics.file.from_session"),
            ("Plantillas y tamaños", "graphics.file.templates"),
            ("Packs de diseños…", "graphics.file.packs"),
            ("Un cartel por equipo…", "graphics.file.team_series"),
            ("Aplicar a todos los de la serie…", "graphics.file.series_apply_all"),
            ("Otra versión de toda la serie…", "graphics.file.series_versions"),
            ("Deshacer las versiones de la serie", "graphics.file.series_versions_undo"),
            ("Volver a la serie (este cartel)", "graphics.file.series_back"),
            ("Otra versión de este diseño…", "graphics.file.version_new"),
            ("Exportar todas las versiones…", "graphics.file.versions_export"),
            ("Guardar como plantilla…", "graphics.file.save_template"),
            ("Mis plantillas…", "graphics.file.my_templates"),
            ("Quitar la marca de entregado", "graphics.file.template_undeliver"),
            ("Abrir de «Míos»…", "graphics.file.mine"),
            ("Abrir un PSD de Photoshop…", "graphics.file.open_psd"),
            ("Convertir un cartel en diseño…", "graphics.file.open_flat"),
            ("Duplicar diseño", "graphics.file.duplicate"), None,
            ("Añadir imagen o logo…", "graphics.file.add_image"),
            ("Colocar un dibujo de VECTOR…", "graphics.file.place_vector"),
            ("Colocar una página de PDF o Illustrator…", "graphics.file.place_pdf"), None,
            ("Guardar", "graphics.file.save"),
            ("Comprobar marca…", "graphics.brand.check"),
            ("Exportar…", "graphics.file.export"),
            ("Llevar a una prenda…", "graphics.file.to_garment")])
        ed = menu("Edición", [
            ("Deshacer", "graphics.edit.undo"), ("Rehacer", "graphics.edit.redo"), None,
            ("Copiar", "graphics.edit.copy"), ("Cortar", "graphics.edit.cut"), ("Pegar", "graphics.edit.paste"),
            ("Duplicar", "graphics.edit.duplicate"), ("Eliminar", "graphics.edit.delete"), None,
            ("Copiar estilo", "graphics.edit.copy_style"), ("Pegar estilo", "graphics.edit.paste_style"), None,
            ("Seleccionar todo", "graphics.edit.select_all")])
        self.b_undo, self.b_redo = ed["Deshacer"], ed["Rehacer"]
        ob = menu("Objeto", [
            ("Organizar", [("Traer al frente", "graphics.arrange.front"),
                           ("Traer adelante", "graphics.arrange.forward"),
                           ("Enviar atrás", "graphics.arrange.backward"),
                           ("Enviar al fondo", "graphics.arrange.back")]),
            ("Agrupar", "graphics.object.group"), ("Desagrupar", "graphics.object.ungroup"),
            ("Bloquear / desbloquear", "graphics.object.lock"),
            None,
            ("Buscatrazos", [(t, "graphics.object.pathfinder." + k) for k, t in G.PATHFINDER.items()]),
            ("Alinear", [(t, "graphics.object.align." + k) for k, t in AG.ALIGN]
             + [("Repartir en horizontal", "graphics.object.distribute.h"),
                ("Repartir en vertical", "graphics.object.distribute.v")]),
            None,
            ("Quitar fondo…", "graphics.object.remove_bg"), ("Recortar el equipo…", "graphics.object.remove_bg_group"),
            ("Texto detrás de la persona", "graphics.object.text_behind"),
            ("La foto dentro del texto", "graphics.text.photo_fill"),
            ("Sacar la foto del texto", "graphics.text.photo_out"),
            ("Texto en onda", "graphics.text.wave"), ("Quitar la onda", "graphics.text.wave_off"),
            ("La persona sale del marco", "graphics.object.pop_out"),
            ("Quitar la persona delante", "graphics.object.front_remove"),
            ("Colores del club (Campeones)…", "graphics.object.champions_colors"),
            ("Repasar el recorte del equipo…", "graphics.object.team_retouch"),
            ("Editar la luz en STUDIO…", "graphics.object.team_light"),
            ("Vectorizar imagen…", "graphics.object.vectorize"),
            ("Ampliar con IA…", "graphics.object.upscale"), None,
            ("Texturas, partículas y efectos…", "graphics.object.generator"),
            ("Efecto especial (cromo, fuego, neón…)…", "graphics.object.fx_effect"),
            ("Código QR…", "graphics.object.qr")])
        self.b_bg, self.b_vec = ob["Quitar fondo…"], ob["Vectorizar imagen…"]
        menu("Texto", [("Añadir título", "graphics.text.add_title"),
                       ("Añadir subtítulo", "graphics.text.add_subtitle"),
                       ("Añadir texto", "graphics.text.add_body"), None,
                       ("Crear contornos", "graphics.text.outline"),
                       ("Crear una fuente…", "graphics.text.new_font")])
        menu("Seleccionar", [("Todo", "graphics.edit.select_all"), ("Nada", "graphics.select.none")])
        vw = menu("Ver", [("Encajar la página", "graphics.view.fit"),
                          ("Tamaño real (100 %)", "graphics.view.actual"), None,
                          ("Imán (guías inteligentes)", "graphics.view.snap", True),
                          ("Retícula y guías…", "graphics.view.grid"),
                          ("Vista avanzada (herramientas y ayuda a la vista)", "graphics.view.advanced", True), None,
                          ("Páginas en cuadrícula…", "graphics.view.page_grid"),
                          ("Pantalla completa", "graphics.view.fullscreen")])
        self.adv_act = vw["Vista avanzada (herramientas y ayuda a la vista)"]
        self.adv_act.toggled.connect(self.set_advanced)
        self.snap_cb = vw["Imán (guías inteligentes)"]
        self.snap_cb.setChecked(True)
        self.snap_cb.toggled.connect(lambda on: setattr(self.canvas, "snap_on", on))
        menu("Ventana", [("Propiedades", "graphics.window.properties"),
                         ("Capas", "graphics.window.layers"),
                         ("Información de la capa", "graphics.window.layer_info"), None,
                         *[("Bibliotecas: " + n, "graphics.window.library." + k) for _i, k, n in AG.LIBRARIES[:5]],
                         ("Bibliotecas: marca", "graphics.brand.panel"),
                         ("Bibliotecas: texto", "graphics.window.library.text")])
        menu("Ayuda", [("Atajos de teclado", "graphics.help.shortcuts")])
        return mb

    def show_library(self, i):
        """Abre el panel de la barra lateral en la página `i` (0 Diseño, 1 Elementos, 2 Subidos, 3 Herramientas,
        4 Proyectos, 5 Marca, 6 Texto)."""
        if self.root_stack.currentWidget() is not self.editor:
            self.root_stack.setCurrentWidget(self.editor)
        self.tabs.setCurrentIndex(i)
        self.flyout.show()
        for k, b in self.rail_btn.items():
            b.setChecked(k == i)

    def toggle_panel(self, i):
        # isVisibleTo: abierto dentro de la vista aunque la ventana aún no esté en pantalla
        if self.flyout.isVisibleTo(self) and self.tabs.currentIndex() == i:
            self.flyout.hide()
            for b in self.rail_btn.values():
                b.setChecked(False)
        else:
            self.show_library(i)

    def show_shortcuts(self):
        """Ayuda de atajos con buscador (Ayuda › Atajos de teclado, o «?»)."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Atajos de teclado")
        dlg.resize(560, 620)
        v = QVBoxLayout(dlg)
        q = QLineEdit()
        q.setPlaceholderText("Buscar: copiar, negrita, zoom…")
        q.setClearButtonEnabled(True)
        v.addWidget(q)
        lst = QListWidget()
        from academy import shortcuts as SCUT     # las teclas en vigor (perfil de atajos, Academy E1)
        for t, k in SCUT.help_rows(("graphics", "shell")):
            lst.addItem(f"{t}\t{k}")
        v.addWidget(lst, 1)

        def filt(txt):
            import graphics_home as GH
            f = GH.fold(txt)
            for i in range(lst.count()):
                lst.item(i).setHidden(bool(f) and f not in GH.fold(lst.item(i).text()))
        q.textChanged.connect(filt)
        dlg.exec()

    def _build_hint(self):
        w = QFrame()
        w.setObjectName("vcHint")
        w.setFixedHeight(28)
        h = QHBoxLayout(w)
        h.setContentsMargins(12, 2, 12, 2)
        q = QLabel("?")
        q.setFixedSize(18, 18)
        q.setAlignment(Qt.AlignCenter)
        q.setStyleSheet(f"border: 1px solid {VC['muted']}; border-radius: 9px; color: {VC['muted']};")
        h.addWidget(q)
        self.hint_lbl = QLabel(TOOL_HINTS["select"])
        h.addWidget(self.hint_lbl, 1)
        return w

    def _build_status(self):
        """Barra inferior: herramienta y tamaño a la izquierda; zoom, páginas y pantalla completa a la derecha."""
        w = QFrame()
        w.setObjectName("vcStatus")
        w.setFixedHeight(36)
        h = QHBoxLayout(w)
        h.setContentsMargins(10, 2, 10, 2)
        h.setSpacing(6)
        self.tool_lbl = QLabel("Selección")
        self.tool_lbl.setObjectName("muted")
        h.addWidget(self.tool_lbl)
        h.addSpacing(10)
        self.size_lbl = QLabel("")
        self.size_lbl.setObjectName("faint")
        h.addWidget(self.size_lbl)
        h.addSpacing(10)
        self.zoom_lbl = QLabel("")
        self.zoom_lbl.setObjectName("faint")
        h.addWidget(self.zoom_lbl)
        h.addStretch(1)
        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setRange(5, 400)
        self.zoom_slider.setFixedWidth(170)
        self.zoom_slider.setToolTip("Zoom (Ctrl+rueda sobre el lienzo; Ctrl+0 encaja la página)")
        self.zoom_slider.valueChanged.connect(
            lambda v: None if getattr(self, "_zsync", False) else self.canvas.set_zoom(v / 100))
        h.addWidget(self.zoom_slider)
        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.addItems(["Encajar", "25 %", "50 %", "100 %", "200 %", "400 %"])
        self.zoom_box.setFixedWidth(84)
        self.zoom_box.activated.connect(self._zoom_from_box)
        h.addWidget(self.zoom_box)
        h.addSpacing(8)
        pb = _btn("  Páginas", "flat", "Enseña u oculta la tira de páginas bajo el lienzo")
        pb.setIcon(I.icon("lut", 16))
        pb.setCheckable(True)
        pb.toggled.connect(lambda on: (self.page_strip.setVisible(on), QTimer.singleShot(0, self.canvas.fit)))
        self.pages_btn = pb
        h.addWidget(pb)
        gb = _btn("", "flat", "Vista de cuadrícula: todas las páginas, para ordenarlas arrastrando (Ctrl+Mayús+P)",
                  self.show_page_grid)
        gb.setIcon(I.icon("menu", 16))
        h.addWidget(gb)
        h.addWidget(_btn("‹", "flat", "Página anterior", lambda: self.goto_page(self.d.get("page", 0) - 1)))
        self.pages = QComboBox()
        self.pages.setFixedWidth(150)
        self.pages.setIconSize(QSize(28, 28))
        self.pages.setToolTip("Páginas del diseño")
        self.pages.currentIndexChanged.connect(self.goto_page)
        h.addWidget(self.pages)
        h.addWidget(_btn("›", "flat", "Página siguiente", lambda: self.goto_page(self.d.get("page", 0) + 1)))
        self.page_count = QLabel("")
        self.page_count.setObjectName("muted")
        h.addWidget(self.page_count)
        h.addSpacing(6)
        h.addWidget(_btn("⤢", "flat", "Pantalla completa (F11)", self.toggle_fullscreen))
        return w

    def _zoom_from_box(self, *_):
        t = self.zoom_box.currentText().replace("%", "").strip().replace(",", ".")
        if t.lower().startswith("encaj"):
            self.canvas.fit()
            return
        try:
            self.canvas.set_zoom(max(0.02, min(40.0, float(t) / 100)))
        except ValueError:
            pass

    def _build_right(self):
        w = QFrame()
        w.setObjectName("vcRight")
        w.setFixedWidth(340)
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(0)
        self.right_tabs = QTabWidget()
        self.right_tabs.tabBar().setExpanding(False)
        # Propiedades
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.props_area = sa
        self.props_host = QWidget()
        self.props = QVBoxLayout(self.props_host)
        sa.setWidget(self.props_host)
        self.right_tabs.addTab(sa, "Propiedades")
        # Capas
        self.layers = QListWidget()
        self.layers.setSelectionMode(QListWidget.ExtendedSelection)
        self.layers.setDragDropMode(QListWidget.InternalMove)
        self.layers.itemSelectionChanged.connect(self._layers_to_scene)
        self.layers.itemDoubleClicked.connect(self._layer_rename)
        self.layers.model().rowsMoved.connect(self._layers_moved)
        self.layers.setToolTip("Ojo: ver u ocultar · candado: bloquear · doble clic: cambiar el nombre · "
                               "arrastra para cambiar el orden")
        import references_calco as RCA          # fila especial del calco al final de Capas: no es una capa
        self.calco_row = RCA.CalcoRow()
        self.calco_row.opacityChanged.connect(self._calco_opacity)
        self.calco_row.fitRequested.connect(self.fit_calco)
        self.calco_row.removeRequested.connect(self.remove_calco)
        lw = QWidget()
        lv = QVBoxLayout(lw)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        lv.addWidget(self.layers, 1)
        lv.addWidget(self.calco_row)
        self.right_tabs.addTab(lw, "Capas")
        v.addWidget(self.right_tabs)
        return w

    # ---------------------------------------------------------- barra contextual
    def place_taskbar(self):
        if not hasattr(self, "taskbar"):
            return
        self.taskbar.place()

    def action_handlers(self):
        """Qué hace cada acción de Graphics. Nombre, teclas y tipo están en el registro común (actions/graphics.py):
        de ahí salen los atajos, los menús, la ayuda («?») y Ctrl+K."""
        import graphics_ai as GAI
        o, ts = self.order, self.text_style
        return {
            "graphics.file.save": lambda: (self.save_now(), self.saved_lbl.setText("Diseño guardado")), "graphics.file.export": self.export,
            "graphics.file.to_garment": self.to_garment,
            "graphics.file.packs": self.open_packs,
            "graphics.file.team_series": self.open_team_series,
            "graphics.file.series_apply_all": lambda: self.series_band.apply_all(),
            "graphics.file.series_versions": lambda: __import__("graphics_series_versions_ui").open_series(self),
            "graphics.file.series_versions_undo": lambda: __import__("graphics_series_versions_ui").undo_series(self) or self._nothing(
                "No hay versiones de una serie que deshacer."),
            "graphics.file.series_back": lambda: self.series_band.back_to_series(),
            "graphics.file.version_new": lambda: __import__("graphics_versions_ui").open_create(self),
            "graphics.file.versions_export": lambda: (__import__("graphics_versions_ui").export_all(self) if self._has_versions()
                                                      else self._nothing(NO_VERSIONS)),
            "graphics.file.version_main": lambda: (__import__("graphics_versions_ui").switch(self, None) if self._has_versions()
                                                   else self._nothing(NO_VERSIONS)),
            "graphics.file.version_update": self._version_update,
            "graphics.file.save_template": lambda: __import__("graphics_mytemplates_ui").save_as_template(self),
            "graphics.file.my_templates": lambda: __import__("graphics_mytemplates_ui").open_library(self),
            "graphics.file.template_undo": lambda: __import__("graphics_mytemplates_ui").undo_update(self) or self._nothing(
                "No hay ninguna puesta al día de una plantilla que deshacer."),
            "graphics.file.template_unlock": self._template_unlock,
            "graphics.file.template_undeliver": self._template_undeliver,
            "graphics.file.place_vector": self.place_vector_dialog, "graphics.file.place_pdf": self.place_pdf,
            "graphics.object.update_vector": self.update_linked_vectors,
            "graphics.object.edit_in_vector": self.edit_in_vector,
            "graphics.edit.undo": self.undo, "graphics.edit.redo": self.redo,
            "graphics.edit.copy": self.copy, "graphics.edit.cut": self.cut, "graphics.edit.paste": self.paste,
            "graphics.edit.duplicate": self.duplicate, "graphics.edit.delete": self.delete,
            "graphics.edit.copy_style": self.copy_style,
            "graphics.object.text_behind": lambda: self.person_front(0.0),
            "graphics.object.pop_out": lambda: self.person_front(None),
            "graphics.object.front_remove": self.person_front_remove,
            "graphics.text.new_font": self.new_font,
            "graphics.text.photo_fill": self.text_photo_fill,
            "graphics.text.photo_out": self.text_photo_out,
            "graphics.text.wave": lambda: self.text_wave(True),
            "graphics.text.wave_off": lambda: self.text_wave(False),
            "graphics.edit.paste_style": self.paste_style,
            "graphics.edit.select_all": self.select_all, "graphics.edit.escape": self.escape,
            "graphics.object.group": self.group, "graphics.object.ungroup": self.ungroup,
            "graphics.object.lock": self.toggle_lock,
            "graphics.arrange.forward": lambda: o("up"), "graphics.arrange.backward": lambda: o("down"),
            "graphics.arrange.front": lambda: o("front"), "graphics.arrange.back": lambda: o("back"),
            "graphics.text.bold": lambda: ts("b"), "graphics.text.italic": lambda: ts("i"),
            "graphics.text.underline": lambda: ts("u"), "graphics.text.upper": lambda: ts("upper"),
            "graphics.text.bigger": lambda: self.text_size(1.1),
            "graphics.text.smaller": lambda: self.text_size(1 / 1.1),
            "graphics.text.outline": self.outline_text,
            "graphics.view.zoom_in": lambda: self.zoom_by(1.25), "graphics.view.zoom_out": lambda: self.zoom_by(0.8),
            "graphics.view.fit": lambda: self.canvas.fit(), "graphics.view.actual": lambda: self.canvas.set_zoom(1.0),
            "graphics.view.grid": self.grid_dialog, "graphics.view.page_grid": self.show_page_grid,
            "graphics.view.fullscreen": self.toggle_fullscreen, "graphics.window.layer_info": self.show_layer_info,
            "graphics.help.shortcuts": self.show_shortcuts,
            "graphics.file.home": self.open_home, "graphics.file.new": lambda: self.open_create_dialog(),
            "graphics.file.from_session": self.open_session_designer,
            "graphics.file.templates": lambda: self.show_library(0), "graphics.file.mine": lambda: self.show_library(4),
            "graphics.file.open_psd": lambda: __import__("edits_psd_ui").open_in_graphics(self),
            "graphics.file.open_flat": lambda: __import__("flat_poster_ui").open_flat(self),
            "graphics.file.duplicate": self.duplicate_design, "graphics.file.add_image": self.add_file,
            **{"graphics.object.pathfinder." + k: (lambda k=k: self.pathfinder(k)) for k in G.PATHFINDER},
            **{"graphics.object.align." + k: (lambda k=k: self.align(k)) for k, _n in AG.ALIGN},
            "graphics.object.distribute.h": lambda: self.distribute("h"),
            "graphics.object.distribute.v": lambda: self.distribute("v"),
            "graphics.object.remove_bg": self.remove_bg, "graphics.object.remove_bg_group": self.remove_bg_group,
            "graphics.object.champions_colors": self.champions_colors,
            "graphics.object.team_light": self.team_light,
            "graphics.object.team_retouch": self.retouch_team,
            "graphics.object.vectorize": self.vectorize,
            "graphics.object.upscale": self.upscale_image,
            "graphics.object.generator": lambda: self.open_generator("texture"),
            "graphics.object.fx_effect": self.fx_effect, "graphics.object.qr": self.add_qr,
            "graphics.text.add_title": lambda: self.add_text("title"),
            "graphics.text.add_subtitle": lambda: self.add_text("subtitle"),
            "graphics.text.add_body": lambda: self.add_text("body"),
            "graphics.select.none": lambda: self.canvas.sc.clearSelection(),
            "graphics.view.snap": lambda: self.snap_cb.toggle(),
            "graphics.view.advanced": lambda: self.adv_act.toggle(),
            "graphics.window.properties": lambda: self.right_tabs.setCurrentIndex(0),
            "graphics.window.layers": lambda: self.right_tabs.setCurrentIndex(1),
            **{"graphics.window.library." + k: (lambda i=i: self.show_library(i)) for i, k, _n in AG.LIBRARIES},
            "graphics.brand.panel": lambda: self.show_library(5),
            "graphics.brand.apply_fonts": self.apply_brand,
            "graphics.brand.apply_palette": self.apply_current_palette,
            "graphics.brand.save_palette": self._brand_add_palette,
            "graphics.brand.check": self.check_brand,
            **{f"graphics.textfx.{k}": (lambda k=k: self.apply_text_fx(k)) for k in TFX.FX},
            **{f"graphics.tool.{t}": (lambda t=t: self.set_tool(t))
               for t in ("select", "direct", "pen", "text", "rect", "ellipse", "hand", "zoom")},
            **{f"graphics.nudge.{k}{'10' if n == 10 else ''}": (lambda dx=dx * n, dy=dy * n: self.nudge(dx, dy))
               for k, dx, dy in (("left", -1, 0), ("right", 1, 0), ("up", 0, -1), ("down", 0, 1)) for n in (1, 10)},
            **GAI.handlers(self),     # herramientas con parámetros para diseñar con llamadas (IA, Academy, Ctrl+K)
        }

    def apply_text_fx(self, kind: str) -> int:
        """Efecto de texto `kind` (`graphics_textfx.FX`; "none" lo quita) en los textos elegidos sin candado, en un
        solo paso del historial. Si ya tenían ese efecto, conservan sus ajustes. Devuelve cuántos cambió."""
        els = self._texts()
        for el in els:
            old = el.get("tfx") or {}
            el["tfx"] = None if kind == "none" else (dict(old) if old.get("type") == kind else {"type": kind})
            it = self.items.get(el["id"])
            if it:
                it.sync()
        if els:
            self.canvas.viewport().update()
            self.commit()
            self.build_props()
        return len(els)

    def open_packs(self):
        """Archivo › «Packs de diseños…» (D-406): eliges estilo y de dónde salen los datos; las piezas se abren aquí
        con doble clic."""
        from packs import view as PV
        host = getattr(self, "open_in", None) and self or self.window()
        self.packs_dlg = PV.from_graphics(self.cfg_dir, self, host if hasattr(host, "open_in") else None)
        return self.packs_dlg

    def new_font(self):
        """«Crear una fuente…»: se hace en VECTOR y se vuelve con ella puesta en los textos elegidos. False = no se ha podido, y se dice."""
        import font_list_ui
        why = font_list_ui.from_graphics(self)
        if why:
            self.elements.info.setText(why)
            QMessageBox.information(self, "Crear una fuente", why)
        return not why

    def to_garment(self):
        """Archivo › «Llevar a una prenda…»: guarda el diseño y lo lleva a Fashion como arte enlazado (la página a
        la vista, a 300 ppp; avisa allí si cambia aquí). Por la puerta del Shell, con vuelta a Graphics."""
        G.sync_page(self.d)
        if not any(pg.get("elements") for pg in self.d.get("pages", [])):
            QMessageBox.information(self, "Llevar a una prenda", "El diseño está vacío.")
            return False
        self.save_now()
        path = os.path.join(self.ddir, f"{self.d['id']}.json")
        host = getattr(self, "open_in", None) or getattr(self.window(), "open_in", None)
        if host is None or not os.path.exists(path):
            QMessageBox.information(self, "Llevar a una prenda", "Fashion no está disponible aquí.")
            return False
        return host("fashion", path, "graphics", True)

    # ------------------------------------------------------------ dibujos de VECTOR enlazados (graphics_vector_link)
    def place_vector_dialog(self):
        import settings_link as SL
        import vector_model as VM
        path, _ = QFileDialog.getOpenFileName(self, SL.tr("Colocar un dibujo de VECTOR"), VM.docs_dir(self.cfg_dir),
                                              SL.tr("Dibujo de VECTOR (*.pfvector)"))
        return self.place_vector(path) if path else None

    def place_pdf(self, path: str = "", at: QPointF | None = None):
        """Una página de un PDF o AI → dibujo de VECTOR nuevo, colocado enlazado (D-431). El archivo no se toca."""
        import settings_link as SL
        import vector_pdf_open_ui as VPO
        path = path or QFileDialog.getOpenFileName(self, SL.tr("Colocar una página de PDF o Illustrator"), "", VPO.FILTER)[0]
        drawing = VPO.as_drawing(self, path, self.cfg_dir) if path else None
        return self.place_vector(drawing, at) if drawing else None

    def place_vector(self, path, at: QPointF | None = None, board: int = 0):
        """Coloca la mesa `board` del .pfvector **enlazada** (avisa si cambia allí; doble clic la edita en VECTOR)."""
        import graphics_vector_link as GVL
        import settings_link as SL
        try:
            el = GVL.make_element(self.d, self.ddir, path, board)
        except GVL.LinkError as e:
            QMessageBox.warning(self, SL.tr("Dibujo de VECTOR"), claro(e))
            return None
        if at is not None:
            el["x"], el["y"] = at.x() - el["w"] / 2, at.y() - el["h"] / 2
        return self._add(el)

    def update_linked_vectors(self) -> int:
        """«Actualizar desde VECTOR»: los elegidos que están enlazados (sin elegir, todos los que cambiaron), en un
        paso de Ctrl+Z."""
        import graphics_vector_link as GVL
        import settings_link as SL
        targets = [e for e in self.selected() if GVL.link_of(e)] or GVL.outdated(self.d)
        done = 0
        for el in targets:
            try:
                new = GVL.refresh(el, self.d, self.ddir)
            except GVL.LinkError as e:
                QMessageBox.warning(self, SL.tr("Dibujo de VECTOR"), claro(e))
                continue
            for pg in self.d.get("pages") or [self.d]:
                els = pg.get("elements", [])
                for i, e in enumerate(els):
                    if e is el:
                        els[i] = new
            if self.d.get("elements") is not None:
                self.d["elements"] = [new if e is el else e for e in self.d["elements"]]
            done += 1
        if done:
            self.rebuild()
            self.commit()
        self.saved_lbl.setText(SL.tr("Actualizado desde VECTOR") if done else SL.tr(GVL.summary(self.d) or "No hay dibujos de VECTOR que poner al día"))
        return done

    def edit_in_vector(self, el: dict | None = None):
        """Abre el .pfvector enlazado en VECTOR (puerta del Shell, con vuelta a Graphics)."""
        import graphics_vector_link as GVL
        import settings_link as SL
        if el is None:
            sel = [e for e in self.selected() if GVL.link_of(e)]
            el = sel[0] if sel else None
        lk = GVL.link_of(el) if el else None
        if lk is None:
            self.saved_lbl.setText(SL.tr("Elige un dibujo enlazado de VECTOR."))
            return False
        if not os.path.isfile(lk["orig"]):
            QMessageBox.information(self, SL.tr("Dibujo de VECTOR"), SL.tr("El dibujo ya no está en su sitio."))
            return False
        self.save_now()
        host = getattr(self, "open_in", None) or getattr(self.window(), "open_in", None)
        return bool(host and host("vector", lk["orig"], "graphics", True))

    def check_brand(self):
        """«Comprobar marca» (G2): el diseño contra la marca activa (`graphics_brandcheck_ui`)."""
        import graphics_brandcheck_ui as BCU
        self._brand_check = BCU.open_dialog(self)
        return self._brand_check

    def apply_current_palette(self):
        """La paleta elegida en el panel Marca o, si no hay ninguna elegida, la primera."""
        it = self.brand_pals.currentItem() if hasattr(self, "brand_pals") else None
        self.apply_palette(it.data(Qt.UserRole) if it is not None else 0)

    def _show_editor(self):
        """Antes de una acción lanzada desde fuera (Ctrl+K, recetas): el editor a la vista, no el inicio."""
        if self.root_stack.currentWidget() is not self.editor:
            self.root_stack.setCurrentWidget(self.editor)

    def _shortcuts(self):
        # en todo el editor (no solo con el foco en el lienzo): los cuadros de texto y números se quedan sus
        # teclas (Supr, flechas, letras…) porque las piden antes (ShortcutOverride)
        AB.bind("graphics", self.action_handlers(), prepare=self._show_editor, history=_RecipeHistory(self))
        AB.install_shortcuts(self.editor, "graphics")

    def zoom_by(self, f):
        z = self.canvas.transform().m11() * f
        if 0.02 < z < 40:
            self.canvas.scale(f, f)
            self.zoom_changed()

    def text_style(self, key):
        """Ctrl+B/I/U y mayúsculas: en el cuadro de texto, a lo seleccionado; si no, a los textos elegidos."""
        import graphics_richtext_ui as RT
        fw = QApplication.focusWidget()
        if isinstance(fw, RT.RichTextBox) and key in ("b", "i", "u"):
            fw.toggle(key)
            return
        if self.canvas.editing is not None and key in ("b", "i", "u"):
            self.canvas.editing.toggle(key)
            return
        sel = self._texts()
        if not sel:
            return
        if key in ("b", "i", "upper"):
            prop = {"b": "bold", "i": "italic", "upper": "upper"}[key]
            on = not all(e.get(prop) for e in sel)
            for e in sel:
                e[prop] = on
                if key in ("b", "i") and e.get("runs"):
                    G.set_runs(e, [{k: v for k, v in r.items() if k != key} for r in G.text_runs(e)])
                G.fit_text(e)
        else:
            on = not all(all(r.get("u") for r in G.text_runs(e)) for e in sel)
            for e in sel:
                G.set_runs(e, [dict(r, u=on) for r in G.text_runs(e)])
                G.fit_text(e)
        for e in sel:
            self.items[e["id"]].sync()
        self.commit()
        self.build_props()

    def text_size(self, f):
        sel = self._texts()
        for e in sel:
            e["size"] = round(max(1.0, e["size"] * f), 2)
            if e.get("fit_h"):
                e["size_max"] = round(max(1.0, e.get("size_max", e["size"]) * f), 2)
            G.fit_text(e)
            self.items[e["id"]].sync()
        if sel:
            self.commit(coalesce="textsize")
            self.live_geometry()

    # ---------------------------------------------------------- diseño
    def _initial_design(self):
        ds = G.list_designs(self.ddir)
        if ds:
            return ds[0][1]
        d = G.design_from_preset("Instagram vertical 4:5")
        G.apply_template(d, "Post de evento")
        return d

    def _template_undeliver(self):
        """«Quitar la marca de entregado»: lo exportado era una prueba; la plantilla lo vuelve a poner al día."""
        import graphics_mytemplates as GT
        if GT.undeliver(self.d):
            self.commit()
            self.saved_lbl.setText("Ya no está marcado como entregado")
        else:
            self._nothing("Este diseño no está marcado como entregado.")

    def _template_unlock(self):
        """«Quitar bloqueos en este diseño»: va por su cuenta (la plantilla ya no lo pone al día)."""
        import graphics_mytemplates as GT
        if self.d.get("from_template"):
            GT.unlock(self.d)
            self.commit()
            self.rebuild()
        else:
            self._nothing("Este diseño no viene de una plantilla tuya: no tiene bloqueos que quitar.")

    def _has_versions(self) -> bool:
        import graphics_versions as GV
        return bool(GV.stored(self.d).get("versions"))

    def _nothing(self, text: str) -> None:
        """Una orden que ahora no tiene nada que hacer (Ctrl+K, el menú): lo dice."""
        QMessageBox.information(self, "PhootFlow", text)

    def _version_update(self):
        """«Ponerla al día» la versión abierta (o la primera que se haya quedado atrás)."""
        import graphics_versions as GV
        import graphics_versions_ui as GVU
        vid = GV.active(self.d)
        if vid is GV.MAIN:
            late = GV.behind(self.d)
            vid = late[0]["id"] if late else None
        if vid is not None:
            GVU.update_version(self, vid)
        else:
            self._nothing("Todas las versiones están al día." if self._has_versions() else NO_VERSIONS)

    def load_design(self, d: dict):
        if self._last:
            self.save_now()
        if isinstance(d.get("version_active"), dict):     # se abre siempre en la principal
            import graphics_versions as GV
            GV.deactivate(d)
        self.d = G.ensure_pages(d)
        self.undo_st, self.redo_st = [], []
        self._last = self._snap()
        self._disk = G.disk_stamp(self.doc_path())
        self._saved_snap = self._last
        self._load_calco()
        if getattr(self, "brand_panel", None) is not None:
            self.brand_panel.refresh()      # «puesta · al día» o «la marca ha cambiado» de este diseño
        self.name.setText(d.get("name", ""))
        self._tab_title()
        self.size_lbl.setText(G.size_label(d))
        self.top_size.setText("· " + G.size_label(d))
        self.canvas.set_page()
        self.rebuild()
        QTimer.singleShot(0, self.canvas.fit)
        self._update_undo()
        self.refresh_pages()
        if hasattr(self, "styles"):
            self.styles.schedule()
        import graphics_vector_link as GVL
        if GVL.linked(self.d):                 # aviso si un dibujo de VECTOR enlazado cambió allí
            import settings_link as SL
            note = GVL.summary(self.d)
            if note:
                self.saved_lbl.setText(SL.tr(note))
        import graphics_fonts as GF
        import font_list_ui
        font_list_ui.offer(self, "graphics")     # una letra tuya que has cambiado después: se pregunta
        lost = GF.summary(GF.missing(self.d))    # con letras que no están: se pinta con una parecida, y se dice
        if lost:
            self.saved_lbl.setText(lost)

    # ---------------------------------------------------------- calco (referencias de apoyo)
    def _load_calco(self):
        import references_calco as RCA
        self.calco = RCA.load_side(self.ddir, self.d.get("id", ""))
        if hasattr(self, "calco_row"):
            self.calco_row.show_for(self.calco)

    def _put_calco(self, calco):
        import references_calco as RCA
        self.calco = calco
        try:
            RCA.save_side(self.ddir, self.d.get("id", ""), calco)
        except OSError:
            pass
        self.calco_row.show_for(calco)
        self.canvas.viewport().update()

    def set_calco(self, path: str, ref: str = ""):
        """La referencia como calco bajo la página activa (`references_ui.calcoRequested`)."""
        import references_calco as RCA
        if path and os.path.isfile(path):
            self._put_calco(RCA.make(path, ref, [0, 0, self.d["w"], self.d["h"]], page_index=self.d.get("page", 0)))

    def _calco_opacity(self, op: float):
        if self.calco:
            self._put_calco(dict(self.calco, opacity=op))

    def fit_calco(self):
        import references_calco as RCA
        if self.calco:
            self._put_calco(dict(RCA.fit(self.calco, [0, 0, self.d["w"], self.d["h"]]), page=self.d.get("page", 0)))

    def remove_calco(self):
        self._put_calco(None)

    def new_design(self, preset: str):
        self.load_design(G.design_from_preset(preset))

    def use_template(self, name: str):
        if not self.d["elements"]:
            d = G.design_from_preset(G.TEMPLATE_SIZE[name])
            d["name"] = name
            G.apply_template(d, name)
            self.load_design(d)
            return
        G.apply_template(self.d, name)
        self.rebuild()
        self.commit()
        self.refresh_pages()
        self.saved_lbl.setText(f"Plantilla «{name}» aplicada · Ctrl+Z para deshacer")

    def open_path(self, path):
        try:
            d = G.load(path)
        except FileNotFoundError:
            return QMessageBox.warning(self, "Abrir diseño", f"No se encuentra «{os.path.basename(path)}»: se ha "
                                                             "movido o borrado.")
        except Exception:  # noqa: BLE001 - un archivo que no es un diseño o está dañado
            return QMessageBox.warning(self, "Abrir diseño", f"«{os.path.basename(path)}» no es un diseño de GRAPHICS "
                                                             "o está dañado: no se ha abierto.")
        self.load_design(d)

    def duplicate_design(self):
        d = copy.deepcopy(self.d)
        d["id"] = G.new_id()
        d["name"] = d.get("name", "") + " (copia)"
        self.load_design(d)
        self.save_now()
        self.refresh_mine()

    def delete_design(self):
        it = self.mine.currentItem()
        if not it:
            self.saved_lbl.setText("Elige antes uno de tus diseños")
            return
        path = it.data(Qt.UserRole)
        if QMessageBox.question(self, "Eliminar diseño", f"¿Eliminar «{it.text()}»? Va a la Papelera. Las fotos "
                                                         "que usa no se tocan.") != QMessageBox.Yes:
            return
        for p in (path, os.path.splitext(path)[0] + ".png"):
            try:
                trash.remove(p)
            except OSError:
                pass
        if os.path.normcase(path) == os.path.normcase(os.path.join(self.ddir, self.d["id"] + ".json")):
            self._last = ""
            self.load_design(G.design_from_preset("Instagram cuadrado"))
        self.refresh_mine()

    def refresh_mine(self):
        self.mine.clear()
        todo = []
        for path, d in G.list_designs(self.ddir):
            png = os.path.splitext(path)[0] + ".png"
            icon = QIcon(png) if os.path.exists(png) else QIcon()
            it = QListWidgetItem(icon, f"{d.get('name', '')}\n{G.size_label(d)}")
            it.setData(Qt.UserRole, path)
            self.mine.addItem(it)
            if icon.isNull():
                todo.append((path, d, it))
        import graphics_home as GH
        GH.draw_missing(self.mine, todo)

    def _tab_title(self):
        """La pestaña del Shell con el nombre del diseño abierto (la pone al entrar; aquí, al abrir otro o renombrar)."""
        w = self.parentWidget()
        while w is not None and not hasattr(w, "tabs"):
            w = w.parentWidget()
        tabs = getattr(w, "tabs", None)
        if tabs is not None and hasattr(tabs, "set_title"):
            tabs.set_title("graphics", self.d.get("name", ""))

    def _rename(self):
        n = self.name.text().strip() or "Diseño sin título"
        if n != self.d.get("name"):
            self.d["name"] = n
            self.commit()
            self._tab_title()

    def doc_path(self) -> str:
        return os.path.join(self.ddir, f"{self.d.get('id', '')}.json") if getattr(self, "d", None) else ""

    def reload_from_disk(self, why: str = "Cambiado fuera") -> bool:
        """Trae lo que otro escribió en el archivo de este diseño (la serie de carteles) como UN paso del historial:
        Ctrl+Z lo deshace en este cartel. False si no se pudo leer."""
        try:
            new = G.ensure_pages(G.load(self.doc_path()))
        except (OSError, ValueError):
            return False
        G.sync_page(self.d)

        def seen(d):                               # lo que se ve: sin la fecha ni los apuntes de quien lo escribió
            out = {k: v for k, v in d.items() if k not in ("modified", "pages", "elements")}
            out["pages"] = [[{k: v for k, v in e.items() if k != "champ"} for e in pg.get("elements") or []]
                            for pg in d.get("pages") or []]
            return out
        if seen(self.d) == seen(new):              # nada que se vea: sin paso de más en el historial
            page = self.d.get("page", 0)
            self.d = new
            self.d["page"] = page if page < len(new.get("pages") or [1]) else 0
            G.ensure_pages(self.d)
            self.canvas.set_page()
            self.rebuild()
            self._last = self._snap()
            self._disk = G.disk_stamp(self.doc_path())
            self._saved_snap = self._last
            return True
        self.undo_st.append(self._last)
        self.redo_st.clear()
        self.d = new
        self.canvas.set_page()
        self.rebuild()
        self._last = self._snap()
        self._disk = G.disk_stamp(self.doc_path())
        self._saved_snap = self._last
        self._update_undo()
        self.refresh_pages()
        self.saved_lbl.setText(why)
        return True

    def save_now(self):
        if not self.d.get("elements") and not self.undo_st:
            return  # no llenar «Mis diseños» de diseños vacíos
        now = G.disk_stamp(self.doc_path())
        if now is not None and getattr(self, "_saved_snap", None) is not None and self._snap() == self._saved_snap:
            return                                 # nada nuevo que guardar (y así no se pisa lo de otro)
        if now is not None and self._disk is not None and now != self._disk:
            # alguien cambió el archivo después de abrirlo aquí: no se pisa; lo de aquí, como copia aparte
            import copy as _copy
            import uuid as _uuid
            mine = _copy.deepcopy(self.d)
            mine["id"] = _uuid.uuid4().hex[:12]
            mine.pop("series", None)
            mine["name"] = f"{self.d.get('name', 'Diseño')} (copia: el original cambió fuera)"
            self.d = mine
            self._last = self._snap()
            self.name.setText(mine["name"])
            self._tab_title()
            self.saved_lbl.setText("El archivo cambió fuera de aquí: lo tuyo se guarda como copia aparte")
        try:
            import graphics_versions as GV
            path = G.save(GV.stored(self.d) if self.d.get("version_active") else self.d, self.ddir)
            self._disk = G.disk_stamp(path)
            self._saved_snap = self._snap()
            G.thumbnail(G.page_views(self.d)[0], self.canvas.cache, 220).save(os.path.splitext(path)[0] + ".png")
            self.saved_lbl.setText("Guardado")
            _backup(path, "graphics", self.cfg_dir)
        except OSError as ex:
            self.saved_lbl.setText(f"No se pudo guardar: {claro(ex)}")

    def set_folder(self, folder: str):
        if not folder or folder == self.folder or not os.path.isdir(folder):
            return
        self.folder = folder
        paths = []
        for sub in ("", "Editadas"):
            dd = os.path.join(folder, sub)
            if os.path.isdir(dd):
                for n in sorted(os.listdir(dd)):
                    ext = os.path.splitext(n)[1].lower()
                    if ext in E.IMG_EXT or ext in E.RAW_EXT:
                        paths.append(os.path.join(dd, n))
        self._photo_paths = paths
        self.photos.clear()
        ph = QPixmap(112, 112)
        ph.fill(QColor(T.SURFACE_3))
        for p in paths:
            it = QListWidgetItem(QIcon(ph), "")
            it.setData(Qt.UserRole, p)
            it.setToolTip(os.path.relpath(p, folder))
            self.photos.addItem(it)
        self.photo_info.setText(f"{len(paths)} fotos de «{os.path.basename(folder)}» (y su carpeta Editadas). "
                                "Arrástralas al lienzo.")
        threading.Thread(target=self._thumb_loop, args=(list(paths),), daemon=True).start()

    def _thumb_loop(self, paths):
        from studio import quick_thumb
        for i, p in enumerate(paths):
            if self._closing or (paths is not self._photo_paths and paths != self._photo_paths):
                return
            data = quick_thumb(p, 224)
            if self._closing:
                return
            try:
                self.thumbs_ready.emit(i, data)
            except RuntimeError:  # la vista ya se destruyó (cierre de la app)
                return

    def _on_thumb(self, i, data):
        it = self.photos.item(i)
        if it and data:
            pm = QPixmap()
            pm.loadFromData(data)
            it.setIcon(QIcon(pm))

    # ---------------------------------------------------------- escena
    def rebuild(self, select=None):
        """Recrea los elementos del lienzo desde el diseño (tras deshacer, plantillas, orden…)."""
        keep = select if select is not None else [i.el["id"] for i in self.canvas.sc.selectedItems()]
        if self.canvas.editing is not None:   # se recrean los elementos: terminar de escribir sin más
            self.canvas.editing._closing = True
            self.canvas.editing = None
        self.canvas.cropping = None
        if not self.canvas.switching:
            self.canvas.page_cache.clear()   # puede haber cambiado cualquier página (deshacer, estilos, páginas…)
        self.canvas.set_page()
        self._building = True
        self.canvas.hover = None
        self.canvas.sc.clear()
        self.items = {}
        for z, el in enumerate(self.d["elements"]):
            it = ElementItem(self.canvas, el)
            it.setZValue(z)
            self.canvas.sc.addItem(it)
            self.items[el["id"]] = it
            if el["id"] in keep:
                it.setSelected(True)
        self._building = False
        self.canvas.viewport().update()
        self.refresh_layers()
        self.on_selection()

    def _front_dir(self) -> str:
        return os.path.join(G.designs_dir(self.cfg_dir), "recortes")

    def _person_cut(self, photo: dict) -> str | None:
        """El recorte entero de la foto (persona sin fondo), hecho una vez por foto."""
        import graphics_subject as GSB
        for f in GSB.fronts_of(self.d, photo["id"]):
            cut = (f.get("front") or {}).get("cut")
            if cut and os.path.exists(cut):
                return cut
        src = photo.get("orig") or photo.get("path")
        if not src or not os.path.exists(src):
            return None
        import masks as M
        M.configure(os.path.join(self.cfg_dir, "modelos"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            rgb = G.load_rgb(src, 2400, bool(photo.get("as_camera")))
            if rgb is None:
                return None
            if photo.get("path") != src and os.path.splitext(photo["path"])[1].lower() == ".png":
                return photo["path"]                         # la foto ya es un recorte
            out, used = G.remove_background(rgb, "auto")
            return G.save_cutout(out, G.cutout_path(self.cfg_dir, src, used))
        finally:
            QApplication.restoreOverrideCursor()

    def person_front(self, top: float | None):
        """«Texto detrás de la persona» (top = 0) o «La persona sale del marco» (top None = lo que dé la foto, hasta
        un tercio): una capa con la persona encima, agrupada con la foto; todo sigue editable."""
        import graphics_subject as GSB
        sel = self.selected()
        photos = [e for e in sel if e.get("type") == "image" and not e.get("front_of")]
        if not photos:
            self.saved_lbl.setText("Elige una foto con una persona (y el texto que ha de quedar detrás)")
            return None
        photo = photos[-1]
        texts = [e["id"] for e in sel if e.get("type") == "text"]
        els = self.d["elements"]
        for tid in texts:                                    # el texto, por encima de la foto
            t = next(e for e in els if e["id"] == tid)
            if els.index(t) < els.index(photo):
                els.remove(t)
                els.insert(els.index(photo) + 1, t)
        cut = self._person_cut(photo)
        if cut is None:
            QMessageBox.information(self, "La persona delante", "No se pudo abrir la foto.")
            return None
        if top is None:
            from PIL import Image
            with Image.open(cut) as im:
                room = GSB.can_pop(photo, im.width, im.height)
            if room < 0.04:
                QMessageBox.information(self, "La persona sale del marco",
                                        "La foto no tiene nada por encima de lo que enseña el marco: aléjala un poco "
                                        "(doble clic en la foto y rueda) o baja su encuadre para que la persona asome.")
                return None
            top = min(0.33, room)
        el = GSB.add_front(self.d, photo["id"], cut, self._front_dir(), top, texts)
        self.commit()
        self.rebuild(select=[photo["id"], el["id"]])
        self.saved_lbl.setText("La persona queda delante · se mueve con su foto · Objeto › «Quitar la persona "
                               "delante» lo deshace")
        return el

    def text_photo_fill(self) -> bool:
        """«Rellenar el texto con la foto»: elige un texto y una foto; el texto sigue siendo texto."""
        import graphics_wordphoto as GW
        sel = self.selected()
        texts = [e for e in sel if e.get("type") == "text"]
        photos = [e for e in sel if e.get("type") == "image" and e.get("path") and not e.get("front_of")]
        if not texts or not photos:
            self.saved_lbl.setText("Elige un texto y la foto que va dentro de sus letras")
            return False
        if GW.fill_with_photo(self.d, texts[-1]["id"], photos[-1]["id"]):
            self.commit()
            self.rebuild(select=[texts[-1]["id"]])
            self.saved_lbl.setText("La foto va dentro de las letras · el texto se sigue escribiendo · Texto › «Sacar "
                                   "la foto del texto»")
            return True
        return False

    def text_wave(self, on: bool, amount: float = 35.0, waves: float = 1.5) -> int:
        """«Texto en onda»: las letras suben y bajan con una onda (el texto sigue siendo texto; la curva se quita, no
        van juntas). «Quitar la onda» lo deja recto. Un paso de Ctrl+Z."""
        els = [e for e in self.selected() if e.get("type") == "text" and not e.get("locked")]
        if not els:
            self.saved_lbl.setText("Elige antes un texto")
        elif not on and not any(e.get("wave") for e in els):
            self.saved_lbl.setText("Este texto no está en onda")
        for el in els:
            if on:
                old = el.get("wave") if isinstance(el.get("wave"), dict) else {}
                el["wave"] = {"amount": old.get("amount", amount), "waves": old.get("waves", waves),
                              "phase": old.get("phase", 0.0)}
                el["curve"] = 0.0
            else:
                el.pop("wave", None)
            it = self.items.get(el["id"])
            if it:
                it.sync()
        if els:
            self.canvas.viewport().update()
            self.commit()
            self.build_props()
        return len(els)

    def text_photo_out(self) -> bool:
        import graphics_wordphoto as GW
        n = sum(GW.take_out(self.d, e["id"]) for e in self.selected() if e.get("type") == "text")
        if n:
            self.commit()
            self.rebuild()
        else:
            self.saved_lbl.setText("Elige un texto que lleve una foto dentro de sus letras")
        return bool(n)

    def person_front_remove(self) -> bool:
        import graphics_subject as GSB
        sel = self.selected()
        ids = {e["id"] for e in sel if e.get("front_of")} | \
            {f["id"] for e in sel for f in GSB.fronts_of(self.d, e.get("id"))}
        n = sum(GSB.remove_front(self.d, i) for i in ids)
        if not n:
            self.saved_lbl.setText("Lo elegido no tiene ninguna persona puesta delante")
        if n:
            self.commit()
            self.rebuild()
        return bool(n)

    def copy_style(self) -> bool:
        """Copiar el estilo del elegido (Ctrl+Alt+C): letra, color, efectos… sin lo que dice ni dónde está."""
        import graphics_style_clip as GSC
        sel = self.selected()
        if not sel:
            self.saved_lbl.setText("Elige un elemento para copiar su estilo")
            return False
        self._style_clip = GSC.copy_style(sel[-1])
        self.saved_lbl.setText(GSC.describe(self._style_clip) + " copiado · Ctrl+Alt+V lo pega en los elegidos")
        return True

    def paste_style(self) -> int:
        """Pegar el estilo copiado en todos los elegidos (Ctrl+Alt+V), en un paso de Ctrl+Z."""
        import graphics_style_clip as GSC
        clip = getattr(self, "_style_clip", None)
        sel = self.selected()
        if not clip or not sel:
            self.saved_lbl.setText("Copia antes un estilo (Ctrl+Alt+C) y elige dónde pegarlo")
            return 0
        n = GSC.paste_many(clip, sel)
        if n:
            ids = [e["id"] for e in sel]
            self.commit()
            self.rebuild(select=ids)
        return n

    def selected(self) -> list[dict]:
        return [i.el for i in sorted(self.canvas.sc.selectedItems(), key=lambda i: i.zValue())]

    def on_selection(self):
        if self._building:
            return
        try:
            sel_items = self.canvas.sc.selectedItems()
        except RuntimeError:  # la escena ya se destruyó (cierre de la ventana)
            return
        groups = {i.el.get("group") for i in sel_items if i.el.get("group")}
        if groups and self.canvas.tool != "direct":  # un grupo se selecciona y se mueve entero
            self._building = True
            for it in self.items.values():
                if it.el.get("group") in groups and not it.isSelected():
                    it.setSelected(True)
            self._building = False
        ed = self.canvas.editing
        if ed is not None and not any(i.el is ed.el for i in sel_items):
            ed.finish()
        if self.canvas.cropping is not None and not any(i.el is self.canvas.cropping for i in sel_items):
            self.end_crop()
        self._sync_layer_sel()
        self.build_props()
        sel = self.selected()
        img = len(sel) == 1 and sel[0]["type"] == "image" and bool(sel[0].get("path"))
        self.b_bg.setEnabled(img)
        self.b_vec.setEnabled(img)
        self.taskbar.update_for(sel)

    def set_tool(self, k):
        if self.canvas.tool == "pen" and k != "pen":
            self.canvas.finish_pen(False)
        self.canvas.tool = k
        self.tool_btn[k].setChecked(True)
        for kk, b in getattr(self, "tool_btn2", {}).items():
            b.setChecked(kk == k)
        self.hint_lbl.setText(TOOL_HINTS.get(k, ""))
        self.tool_lbl.setText(TOOL_NAMES.get(k, ""))
        self.canvas.setDragMode(QGraphicsView.RubberBandDrag if k in ("select", "direct") else
                                QGraphicsView.NoDrag)
        self.apply_cursor()
        for it in self.items.values():
            it.update()
        self.canvas.setFocus()

    def apply_cursor(self):
        cur = {"pen": Qt.CrossCursor, "rect": Qt.CrossCursor, "ellipse": Qt.CrossCursor, "text": Qt.IBeamCursor,
               "hand": Qt.OpenHandCursor, "zoom": Qt.PointingHandCursor}.get(self.canvas.tool, Qt.ArrowCursor)
        self.canvas.viewport().setCursor(cur)

    def escape(self):
        if self.canvas.editing is not None:
            self.canvas.editing.finish()
            return
        if self.canvas.tool == "pen" and self.canvas.pen_nodes:
            self.canvas.finish_pen(False)
        elif self.canvas.tool != "select":
            self.set_tool("select")
        else:
            self.canvas.sc.clearSelection()

    def zoom_changed(self):
        z = self.canvas.transform().m11() * 100
        mode = "CMYK/Imprenta" if self._mm() else "RGB"
        self.zoom_lbl.setText(mode)
        self.zoom_box.setEditText(f"{z:.0f} %")
        self._zsync = True
        self.zoom_slider.setValue(int(round(max(5, min(400, z)))))
        self._zsync = False
        self.place_taskbar()

    # ---------------------------------------------------------- historial
    def _snap(self):
        """Paso del historial (`graphics_history.Snap`): el diseño sin la página activa (cambiar de página no es un
        cambio que deshacer) ni la copia de sus elementos; las páginas que no cambian se comparten con el paso
        anterior."""
        G.sync_page(self.d)
        return GH.snap(self.d, self._last)

    def commit(self, coalesce: str | None = None):
        if any(e.get("front_of") for e in self.d.get("elements") or []):
            import graphics_subject as GSB               # la persona delante sigue a su foto
            if GSB.refresh(self.d, self._front_dir()) and not getattr(self, "_building", False):
                QTimer.singleShot(0, self.rebuild)
        js = self._snap()
        if js == self._last:
            return
        now = time.time()
        if not (coalesce and self._co[0] == coalesce and now - self._co[1] < 1.2):
            self.undo_st.append(self._last)
            GH.trim(self.undo_st, 200, 120_000_000, [js])   # y no más de ~120 MB (vectorizados grandes)
        self._co = (coalesce, now)
        self._last = js
        self.redo_st.clear()
        self.saved_lbl.setText("Sin guardar…")
        self.save_timer.start(1500)
        self.layers_timer.start(250)   # Capas, sin rehacerla a cada tecla
        self._update_undo()
        self.pages_timer.start(600)
        if hasattr(self, "styles"):
            self.styles.schedule()
        HL.note("graphics", key=coalesce or "", merge=bool(coalesce))   # lo hecho con el ratón y la ventana

    def _restore(self, js):
        sel = [i.el["id"] for i in self.canvas.sc.selectedItems()]
        cur = self.d.get("page", 0)
        nd = GH.load(js)
        new = nd.get("pages") or []
        # ir a la página que cambia con este paso (si no cambia ninguna, quedarse en la misma)
        diff = GH.changed_pages(self._last, js)
        nd["page"] = min(diff[0] if diff else cur, max(0, len(new) - 1))
        self.d = G.ensure_pages(nd)
        self._last = js
        self.name.setText(self.d.get("name", ""))
        self.size_lbl.setText(G.size_label(self.d))
        self.top_size.setText("· " + G.size_label(self.d))
        self.canvas.set_page()
        self.rebuild(select=sel)
        self.save_timer.start(1500)
        self._update_undo()
        self.refresh_pages()
        if hasattr(self, "styles"):
            self.styles.schedule()

    def history_token(self):
        """Para las recetas de Academy (D2): el diseño abierto y su estado, o None."""
        if not self._last or not self.d:
            return None
        return (self.d.get("id"), self._last)

    def history_rollback(self, token) -> bool:
        """Volver al estado `token` como un paso más del historial (Ctrl+Z lo rehace). False si es otro diseño."""
        if not token or self.history_token() is None or token[0] != self.d.get("id"):
            return False
        if token[1] != self._last:
            self.undo_st.append(self._last)
            self.redo_st.clear()
            self._restore(token[1])
            self.saved_lbl.setText("Sin guardar…")
            HL.note("graphics", "Deshacer la receta")
        return True

    def history_apply(self, state) -> bool:
        """El historial por acciones vuelve a `state` (Volver aquí, ramas, Ctrl+Z tras reabrir): el diseño queda así
        y la pila en memoria se vacía, para que Ctrl+Z siga por el historial."""
        if not self.d or not isinstance(state, dict):
            return False
        nd = json.loads(json.dumps(state))
        nd["page"] = self.d.get("page", 0)
        G.ensure_pages(nd)
        G.sync_page(nd)
        js = GH.snap(nd, self._last)
        if js != self._last:
            self._restore(js)
            self.saved_lbl.setText("Sin guardar…")
        self.undo_st.clear()
        self.redo_st.clear()
        self._update_undo()
        return True

    def undo(self):
        if self.flat_page is not None and self.root_stack.currentWidget() is self.flat_page:      # repasando un cartel: lo suyo
            return self.flat_page.undo()
        did = bool(self.undo_st)
        if did:
            self.redo_st.append(self._last)
            self._restore(self.undo_st.pop())
        was = self._last
        HL.module_undo("graphics", did)     # pila vacía: sigue el historial por acciones (CO-32)
        if not did:
            self._said(was, "No hay nada que deshacer")

    def redo(self):
        if self.flat_page is not None and self.root_stack.currentWidget() is self.flat_page:
            return self.flat_page.redo()
        did = bool(self.redo_st)
        if did:
            self.undo_st.append(self._last)
            self._restore(self.redo_st.pop())
        was = self._last
        HL.module_redo("graphics", did)
        if not did:
            self._said(was, "No hay nada que rehacer")

    def _update_undo(self):
        if getattr(self, "series_band", None) is not None:
            self.series_band.schedule()
        if getattr(self, "version_strip", None) is not None:
            self.version_strip.schedule()
        self.b_undo.setEnabled(bool(self.undo_st))
        self.b_redo.setEnabled(bool(self.redo_st))
        self.top_undo.setEnabled(bool(self.undo_st))
        self.top_redo.setEnabled(bool(self.redo_st))

    def after_interaction(self):
        """Fin de un arrastre: pasar las posiciones del lienzo al diseño y apuntarlo en el historial."""
        for it in self.items.values():
            if abs(it.pos().x() - it.el["x"]) > 1e-6 or abs(it.pos().y() - it.el["y"]) > 1e-6:
                it.el["x"], it.el["y"] = it.pos().x(), it.pos().y()
        self.commit()
        self.live_geometry()
        self.place_taskbar()

    def live_geometry(self):
        sel = self.selected()
        if len(sel) == 1 and getattr(self, "_geo", None):
            el = sel[0]
            for k, sb in self._geo.items():
                sb.blockSignals(True)
                sb.setValue(self._to_unit(el[k]) if k != "rot" else el.get("rot", 0.0))
                sb.blockSignals(False)
            if el["type"] == "text" and getattr(self, "_size_sb", None):
                self._size_sb.blockSignals(True)
                self._size_sb.setValue(self._font_pt(el["size"]))
                self._size_sb.blockSignals(False)

    # ---------------------------------------------------------- añadir
    def _add(self, el, select=True):
        self.d["elements"].append(el)
        self.rebuild(select=[el["id"]] if select else None)
        self.commit()
        self.canvas.setFocus()
        return el

    def add_text(self, role, at: QPointF | None = None):
        txt = {"title": "Añade un título", "subtitle": "Añade un subtítulo", "body": "Añade un poco de texto"}[role]
        el = G.text_el(self.d, txt, role, color="#FFFFFF" if self._dark_bg() else "#05070F")
        bf = (self.brand.get("title_font") if role == "title" else self.brand.get("body_font")) \
            if getattr(self, "brand", None) else ""
        if bf:   # los textos nuevos, con las fuentes de la marca
            el["font"] = bf
            G.fit_text(el)
        if at is not None:
            el["x"], el["y"] = at.x() - el["w"] / 2, at.y() - el["h"] / 2
        self._add(el)
        self.edit_text(el, select_all=True)   # como en Canva: el texto nuevo, listo para escribir encima

    # ---------------------------------------------------------- recortar la foto en el lienzo
    def start_crop(self, el):
        if self.canvas.cropping is el or el["type"] != "image" or not el.get("path"):
            return
        self.end_crop()
        it = self.items.get(el["id"])
        if it is None:
            return
        if not it.isSelected():
            self.canvas.sc.clearSelection()
            it.setSelected(True)
        self.canvas.cropping = el
        it.setFlag(QGraphicsItem.ItemIsMovable, False)
        it.prepareGeometryChange()
        it.update()
        self.canvas.setFocus()
        self.saved_lbl.setText("Recortar: arrastra la foto dentro del marco · rueda: zoom · Intro o clic fuera: listo")

    def end_crop(self):
        el = self.canvas.cropping
        if el is None:
            return
        self.canvas.cropping = None
        it = self.items.get(el["id"])
        if it is not None:
            it.setFlag(QGraphicsItem.ItemIsMovable, not el.get("locked"))
            it.prepareGeometryChange()
            it.update()
        self.commit()
        self.build_props()

    # ---------------------------------------------------------- escribir en el lienzo
    def edit_text(self, el, at: QPointF | None = None, select_all: bool = False):
        import graphics_richtext_ui as RT
        it = self.items.get(el["id"])
        if it is None or el["type"] != "text":
            return
        if self.canvas.editing is not None:
            if self.canvas.editing.el is el:
                return
            self.canvas.editing.finish()
        if not it.isSelected():
            self.canvas.sc.clearSelection()
            it.setSelected(True)
        it.setFlag(QGraphicsItem.ItemIsMovable, False)
        ed = RT.InlineTextEditor(it, el, self._inline_changed, self._inline_done, select_all=select_all)
        self.canvas.editing = ed
        if at is not None and not select_all:   # doble clic: la palabra que hay debajo
            pos = ed.document().documentLayout().hitTest(at, Qt.FuzzyHit)
            if pos >= 0:
                from PySide6.QtGui import QTextCursor
                c = ed.textCursor()
                c.setPosition(pos)
                c.select(QTextCursor.WordUnderCursor)
                ed.setTextCursor(c)
        self.canvas.setFocus()
        ed.setFocus(Qt.MouseFocusReason)
        it.update()
        self.taskbar.hide()

    def _inline_changed(self, ed):
        el = ed.el
        runs = ed.runs()
        if G.clean_runs(runs):
            G.set_runs(el, runs)
        else:
            el.pop("runs", None)
        el["text"] = ed.plain()
        size = el.get("size")
        G.fit_text(el)
        if abs(el.get("size", 0) - (size or 0)) > 0.25:   # el autoajuste cambió la letra
            ed.apply_style()
        it = self.items.get(el["id"])
        if it is not None:
            it.sync()
        self.commit(coalesce=f"{el['id']}:text")
        box = getattr(self, "text_edit", None)
        try:
            if box is not None and box.el is el:
                box.load()
        except RuntimeError:   # el panel ya se rehízo
            pass

    def _inline_done(self, ed):
        if self.canvas.editing is ed:
            self.canvas.editing = None
        el = ed.el
        ed.hide()
        QTimer.singleShot(0, lambda: ed.scene() and ed.scene().removeItem(ed))
        it = self.items.get(el["id"])
        if it is not None:
            it.setFlag(QGraphicsItem.ItemIsMovable, not el.get("locked"))
            it.update()
        if not el.get("text", "").strip() and any(e is el for e in self.d["elements"]):
            self.d["elements"] = [e for e in self.d["elements"] if e is not el]   # texto vacío: fuera
            QTimer.singleShot(0, lambda: (self.rebuild(select=[]), self.commit()))
            return
        self.commit()
        self.place_taskbar()

    def _dark_bg(self):
        c = G.qcolor(self.d.get("bg", "#FFFFFF"))
        return c.lightness() < 110

    def add_shape(self, kind):
        self._add(G.shape_el(self.d, kind, fill=self.pen_fill))

    def add_frame(self, clip):
        m = min(self.d["w"], self.d["h"]) * 0.45
        self._add(G.image_el(self.d, "", aspect=1.0, w=m, h=m, x=(self.d["w"] - m) / 2, y=(self.d["h"] - m) / 2,
                             clip=clip))

    def _aspect(self, path):
        w, h = self.canvas.cache.full_size(path)
        if w and h:
            return w / h
        return 1.5

    def _place_svg(self, path, at: QPointF | None = None):
        """SVG (logo): vector editable si se puede; si no (degradados, máscaras…), imagen PNG nítida."""
        import graphics_online as O
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                svg = f.read()
        except OSError:
            return None
        side = min(self.d["w"], self.d["h"]) * 0.4
        try:
            vec = O.svg_to_vector(svg, "#05070F")
            vw, vh = vec["viewbox"]
            k = side / max(vw, vh, 1e-6)
            el = G.vector_el(vec, 0, 0, vw * k, vh * k)
        except Exception:
            png = os.path.join(self.uploads_dir(), os.path.splitext(os.path.basename(path))[0] + "-svg.png")
            try:
                O.render_svg_png(svg, png, 1600)
            except Exception:
                QMessageBox.warning(self, "SVG", "No se pudo leer ese SVG.")
                return None
            img = QImage(png)
            asp = img.width() / max(1, img.height())
            el = G.image_el(self.d, png, asp, w=side * min(1.0, asp), h=side / max(1.0, asp))
        el["name"] = os.path.splitext(os.path.basename(path))[0]
        if at is not None:
            el["x"], el["y"] = at.x() - el["w"] / 2, at.y() - el["h"] / 2
        else:
            el["x"], el["y"] = (self.d["w"] - el["w"]) / 2, (self.d["h"] - el["h"]) / 2
        return self._add(el)

    def place_photo(self, path, at: QPointF | None = None):
        if not path or not os.path.exists(path):
            return
        if path.lower().endswith((".psd", ".psb")):      # un PSD es un diseño nuevo, no una foto
            return QTimer.singleShot(0, lambda: __import__("edits_psd_ui").open_in_graphics(self, path))
        import references_calco as RCA     # una referencia «Solo referencia»: calco, es mía o no ponerla
        how = RCA.guard_drop(self, path, self.cfg_dir, self.d.get("name", ""))
        if how is None:
            return
        if how == "calco":
            return self.set_calco(path)
        if path.lower().endswith(".svg"):
            return self._place_svg(path, at)
        if path.lower().endswith(".pfvector"):
            return self.place_vector(path, at)
        if path.lower().endswith((".pdf", ".ai", ".eps")):
            return self.place_pdf(path, at)
        # soltar encima de un hueco o de otra foto: la sustituye (como Canva)
        target = None
        if at is not None:
            for it in self.canvas.sc.items(at):
                if isinstance(it, ElementItem) and it.el["type"] == "image" and not it.el.get("locked"):
                    target = it.el
                    break
        else:
            sel = self.selected()
            if len(sel) == 1 and sel[0]["type"] == "image" and not sel[0].get("path"):
                target = sel[0]
        if target is not None and (target.get("champ") or {}).get("role") == "team":
            return self.place_team(target, path)        # «Campeones»: se recorta sola y apoya en el suelo
        if target is not None:
            if (target.get("champ") or {}).get("role") == "bg":
                target["champ"]["painted"] = False      # una foto propia en lugar del fondo pintado
            target.update(path=path, zoom=1.0, fx=0.5, fy=0.5)
            target.pop("orig", None)
            self.items[target["id"]].update()
            self.canvas.sc.clearSelection()
            self.items[target["id"]].setSelected(True)
            self.commit()
            return target
        el = G.image_el(self.d, path, self._aspect(path))
        if at is not None:
            el["x"], el["y"] = at.x() - el["w"] / 2, at.y() - el["h"] / 2
        return self._add(el)

    def add_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Añadir imagen", self.folder,
                                              "Imágenes (*.jpg *.jpeg *.png *.tif *.tiff *.arw *.nef *.cr2 *.cr3 "
                                              "*.dng *.raf);;Diseño SVG (*.svg)")
        if path:
            self.place_photo(path)

    def change_photo(self, el):
        path, _ = QFileDialog.getOpenFileName(self, "Cambiar foto", self.folder,
                                              "Imágenes (*.jpg *.jpeg *.png *.tif *.tiff *.arw *.nef *.cr2 *.cr3 "
                                              "*.dng *.raf)")
        if path:
            el.update(path=path, zoom=1.0, fx=0.5, fy=0.5)
            el.pop("orig", None)
            self.items[el["id"]].update()
            self.commit()
            self.build_props()

    # ---------------------------------------------------------- edición
    def open_design(self) -> None:
        """«Abrir» en Míos."""
        it = self.mine.currentItem()
        if it is None:
            self.saved_lbl.setText("Elige antes uno de tus diseños")
        else:
            self.open_path(it.data(Qt.UserRole))

    def _texts(self) -> list:
        """Los textos elegidos sin candado; si no hay ninguno, lo dice."""
        sel = [e for e in self.selected() if e.get("type") == "text"]
        free = [e for e in sel if not e.get("locked")]
        if not free:
            self.saved_lbl.setText("Ese texto está bloqueado: desbloquéalo en Capas" if sel else "Elige antes un texto")
        return free

    def _picked(self) -> list:
        """Lo elegido que se puede mover; si no hay nada, lo dice."""
        sel = self.selected()
        free = [e for e in sel if not e.get("locked")]
        if not free:
            self.saved_lbl.setText("Lo elegido está bloqueado: desbloquéalo en Capas" if sel else "Elige antes algo en el diseño")
        return free

    def _said(self, was: str, same: str) -> None:
        """Si el paso no ha cambiado nada, lo dice en vez de quedarse callado."""
        if self._last == was:
            self.saved_lbl.setText(same)

    def align(self, how):
        sel, was = self._picked(), self._last
        if sel:
            G.align(self.d, sel, how)
            self._resync(sel)
            self._said(was, "Ya está alineado así")

    def distribute(self, axis):
        sel, was = self._picked(), self._last
        if not sel:
            return
        if len(sel) < 3:
            self.saved_lbl.setText("Para repartir hacen falta al menos tres elementos elegidos")
            return
        G.distribute(sel, axis)
        self._resync(sel)
        self._said(was, "Ya hay el mismo hueco entre ellos")

    def _resync(self, els):
        for e in els:
            self.items[e["id"]].sync()
        self.commit()
        self.live_geometry()

    def nudge(self, dx, dy):
        sel = [e for e in self.selected() if not e.get("locked")]
        if not sel:
            return
        k = 1.0 if not self._mm() else G.mm_to_px(0.5, self.d["dpi"])
        for e in sel:
            e["x"] += dx * k
            e["y"] += dy * k
        for e in sel:
            self.items[e["id"]].sync()
        self.commit(coalesce="nudge")
        self.live_geometry()

    def order(self, how):
        sel, was = self.selected(), self._last
        if not sel:
            self.saved_lbl.setText("Elige antes algo en el diseño")
            return
        ids = {e["id"] for e in sel}
        els = self.d["elements"]
        if how == "front":
            els[:] = [e for e in els if e["id"] not in ids] + [e for e in els if e["id"] in ids]
        elif how == "back":
            els[:] = [e for e in els if e["id"] in ids] + [e for e in els if e["id"] not in ids]
        elif how == "up":
            for i in range(len(els) - 2, -1, -1):
                if els[i]["id"] in ids and els[i + 1]["id"] not in ids:
                    els[i], els[i + 1] = els[i + 1], els[i]
        else:
            for i in range(1, len(els)):
                if els[i]["id"] in ids and els[i - 1]["id"] not in ids:
                    els[i], els[i - 1] = els[i - 1], els[i]
        self.rebuild()
        self.commit()
        self._said(was, "Ya está delante de todo" if how in ("front", "up") else "Ya está detrás de todo")

    def duplicate(self):
        sel = self.selected()
        if not sel:
            self.saved_lbl.setText("Elige antes algo en el diseño")
            return
        new = self._regroup([G.duplicate(self.d, e) for e in sel])
        self.d["elements"] += new
        self.rebuild(select=[e["id"] for e in new])
        self.commit()

    def delete(self):
        ids = {e["id"] for e in self._picked()}
        if not ids:
            return
        self.d["elements"] = [e for e in self.d["elements"] if e["id"] not in ids]
        self.rebuild(select=[])
        self.commit()

    def copy(self):
        """Copia los elementos (también al portapapeles de Windows: como elementos de PhootFlow y como imagen PNG,
        para pegarlos en otro programa)."""
        sel = self.selected()
        if not sel:
            self.saved_lbl.setText("Elige antes algo en el diseño")
            return
        self.clip = copy.deepcopy(sel)
        md = QMimeData()
        md.setData(CLIP_MIME, json.dumps(self.clip).encode("utf-8"))
        img = self._selection_image(sel)
        if img is not None:
            md.setImageData(img)
        QApplication.clipboard().setMimeData(md)

    def cut(self):
        self.copy()
        self.delete()

    def _selection_image(self, els):
        boxes = [G.bbox(e) for e in els]
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        if x1 - x0 < 1 or y1 - y0 < 1:
            return None
        s = min(2.0, 2400 / max(x1 - x0, y1 - y0))
        img = QImage(max(1, round((x1 - x0) * s)), max(1, round((y1 - y0) * s)), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        p.scale(s, s)
        p.translate(-x0, -y0)
        for e in els:
            p.save()
            p.setTransform(G.element_transform(e), True)
            G.paint_element(p, e, self.canvas.cache, img_px=s, max_img=2400)
            p.restore()
        p.end()
        return img

    UPLOAD_EXT = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".svg", ".gif", ".heic", ".avif")

    def upload_files(self, paths=None):
        """Copia fotos y logos a «Subidos» (los RAW se quedan donde están: se apunta su ruta)."""
        import shutil
        if not paths:
            exts = " ".join("*" + x for x in self.UPLOAD_EXT + tuple(sorted(E.RAW_EXT)))
            paths, _ = QFileDialog.getOpenFileNames(self, "Subir archivos", self.folder, f"Imágenes ({exts})")
        if not paths:
            return
        d = self.uploads_dir()
        links = self._upload_links()
        for p in paths:
            ext = os.path.splitext(p)[1].lower()
            if ext in E.RAW_EXT:
                if p not in links:
                    links.append(p)
                continue
            if ext not in self.UPLOAD_EXT or os.path.normcase(os.path.dirname(p)) == os.path.normcase(d):
                continue
            dst = os.path.join(d, os.path.basename(p))
            i = 2
            while os.path.exists(dst):
                root, x = os.path.splitext(os.path.basename(p))
                dst = os.path.join(d, f"{root} ({i}){x}")
                i += 1
            try:
                shutil.copy2(p, dst)
            except OSError as ex:
                QMessageBox.warning(self, "Subir", f"No se pudo copiar {os.path.basename(p)}: {claro(ex)}")
        self._save_upload_links(links)
        self.refresh_uploads()
        self.show_library(2)

    def _upload_links(self) -> list:
        try:
            with open(os.path.join(self.uploads_dir(), "enlaces.json"), encoding="utf-8") as f:
                return [p for p in json.load(f) if os.path.exists(p)]
        except (OSError, ValueError):
            return []

    def _save_upload_links(self, links):
        with open(os.path.join(self.uploads_dir(), "enlaces.json"), "w", encoding="utf-8") as f:
            json.dump(links, f, ensure_ascii=False, indent=1)

    def refresh_uploads(self):
        if not hasattr(self, "uploads"):
            return
        d = self.uploads_dir()
        files = [os.path.join(d, n) for n in os.listdir(d) if os.path.splitext(n)[1].lower() in self.UPLOAD_EXT
                 and not n.endswith("-svg.png")]
        files.sort(key=lambda p: -os.path.getmtime(p))
        files += self._upload_links()
        self.uploads.clear()
        ph = QPixmap(96, 96)
        ph.fill(QColor(T.SURFACE_3))
        self._upload_todo = []
        for p in files:
            it = QListWidgetItem(QIcon(ph), "")
            it.setData(Qt.UserRole, p)
            it.setToolTip(os.path.basename(p))
            self.uploads.addItem(it)
            self._upload_todo.append(it)
        QTimer.singleShot(0, self._next_upload_thumb)

    def _next_upload_thumb(self):
        if self._closing or not getattr(self, "_upload_todo", None):
            return
        it = self._upload_todo.pop(0)
        try:
            p = it.data(Qt.UserRole)
            if p.lower().endswith(".svg"):
                icon = QIcon(p)
            else:
                from studio import quick_thumb
                pm = QPixmap()
                pm.loadFromData(quick_thumb(p, 192) or b"")
                icon = QIcon(pm)
            it.setIcon(icon)
        except RuntimeError:
            return
        except Exception:
            pass
        QTimer.singleShot(0, self._next_upload_thumb)

    def _uploads_menu(self, pos):
        it = self.uploads.itemAt(pos)
        if it is None:
            return
        m = QMenu(self)
        m.addAction("Añadir al diseño").triggered.connect(lambda: self.place_photo(it.data(Qt.UserRole)))
        m.addAction("Quitar de Subidos").triggered.connect(lambda: self._remove_upload(it.data(Qt.UserRole)))
        m.exec(self.uploads.viewport().mapToGlobal(pos))

    def _remove_upload(self, path):
        """Quita una subida (a la Papelera si es una copia de Subidos; un RAW enlazado solo deja de listarse)."""
        links = self._upload_links()
        if path in links:
            links.remove(path)
            self._save_upload_links(links)
        else:
            try:
                E.send_to_trash([path])
            except Exception:
                QMessageBox.information(self, "Subidos", "No se pudo mandar a la Papelera.")
        self.refresh_uploads()

    def uploads_dir(self) -> str:
        d = os.path.join(self.ddir, "subidos")
        os.makedirs(d, exist_ok=True)
        return d

    def paste(self):
        """Ctrl+V: elementos copiados en PhootFlow, archivos copiados en el Explorador, una imagen (captura,
        navegador) o un texto del portapapeles de Windows."""
        md = QApplication.clipboard().mimeData()
        els = None
        if md is not None and md.hasFormat(CLIP_MIME):
            try:
                els = json.loads(bytes(md.data(CLIP_MIME)).decode("utf-8"))
            except ValueError:
                els = None
        elif md is not None and md.hasUrls() and any(u.isLocalFile() for u in md.urls()):
            for i, u in enumerate([u for u in md.urls() if u.isLocalFile()]):
                c = self.canvas.page().center()
                self.place_photo(u.toLocalFile(), QPointF(c.x() + i * 30, c.y() + i * 30) if i else None)
            return
        elif md is not None and md.hasImage():
            img = QApplication.clipboard().image()
            if not img.isNull():
                path = os.path.join(self.uploads_dir(), time.strftime("pegada-%Y%m%d-%H%M%S.png"))
                img.save(path)
                self.place_photo(path)
                self.refresh_uploads()
                return
        elif md is not None and md.hasText() and md.text().strip() and not self.clip:
            el = G.text_el(self.d, md.text().strip()[:2000], "body",
                           color="#FFFFFF" if self._dark_bg() else "#05070F")
            self._add(el)
            return
        if els is None:
            els = self.clip
        if not els:
            self.saved_lbl.setText("No hay nada copiado que pegar")
            return
        new = self._regroup([G.duplicate(self.d, e) for e in els])
        self.clip = copy.deepcopy(new)  # pegar otra vez: un poco más desplazado
        md2 = QMimeData()
        md2.setData(CLIP_MIME, json.dumps(self.clip).encode("utf-8"))
        QApplication.clipboard().setMimeData(md2)
        self.d["elements"] += new
        self.rebuild(select=[e["id"] for e in new])
        self.commit()

    def dup_behind(self):
        """Alt+arrastrar: copia de lo seleccionado en el mismo sitio, justo debajo (se arrastra el original)."""
        sel = self.selected()
        copies = self._regroup([G.duplicate(self.d, e, offset=0.0) for e in sel])
        els = self.d["elements"]
        for orig, c in zip(sel, copies):
            i = next(k for k, e in enumerate(els) if e["id"] == orig["id"])
            els.insert(i, c)
            it = ElementItem(self.canvas, c)
            it.setZValue(self.items[orig["id"]].zValue() - 0.5)
            self.canvas.sc.addItem(it)
            self.items[c["id"]] = it

    def select_all(self):
        for it in self.items.values():
            if not it.el.get("hidden"):
                it.setSelected(True)

    @staticmethod
    def _regroup(els):
        """Las copias de un grupo forman su propio grupo."""
        ids = {}
        for e in els:
            if e.get("group"):
                e["group"] = ids.setdefault(e["group"], G.new_id())
        return els

    def group(self):
        sel = self.selected()
        if len(sel) < 2:
            self.saved_lbl.setText("Para agrupar hacen falta al menos dos elementos elegidos")
            return
        gid = G.new_id()
        for e in sel:
            e["group"] = gid
        self.commit()

    def ungroup(self):
        was = self._last
        for e in self.selected():
            e.pop("group", None)
        self.commit()
        self._said(was, "Lo elegido no es un grupo: no hay nada que desagrupar" if self.selected() else "Elige antes algo en el diseño")

    def add_qr(self):
        from PySide6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getText(self, "Código QR", "Enlace o texto (por ejemplo, la galería del evento):",
                                        text="https://")
        if ok and text.strip():
            try:
                self._add(G.qr_el(self.d, text.strip()))
            except Exception as ex:
                QMessageBox.warning(self, "Código QR", claro(ex))

    def toggle_lock(self):
        sel = self.selected()
        if not sel:
            self.saved_lbl.setText("Elige antes algo en el diseño")
            return
        lock = not all(e.get("locked") for e in sel)
        for e in sel:
            e["locked"] = lock
            self.items[e["id"]].sync()
        self.commit()
        self.build_props()

    def pathfinder(self, op):
        allsel = self.selected()
        imgs = [e for e in allsel if e["type"] == "image"]
        if imgs:
            return self.cut_photo(op, imgs, [e for e in allsel if e["type"] in ("shape", "vector", "text")])
        sel = [e for e in allsel if e["type"] in ("shape", "vector", "text")]
        if len(sel) < 2:
            QMessageBox.information(self, "Buscatrazos", "Selecciona dos o más formas, vectores o textos.")
            return
        res = G.pathfinder(sel, op)
        if res is None:
            QMessageBox.information(self, "Buscatrazos", "El resultado está vacío (las formas no se tocan).")
            return
        ids = {e["id"] for e in sel}
        first = min(i for i, e in enumerate(self.d["elements"]) if e["id"] in ids)
        rest = [e for e in self.d["elements"] if e["id"] not in ids]
        rest.insert(min(first, len(rest)), res)
        self.d["elements"] = rest
        self.rebuild(select=[res["id"]])
        self.commit()

    def cut_photo(self, op, imgs, cutters):
        """Foto + formas o textos: «intersect» deja la foto dentro de la forma (letras rellenas de foto);
        «subtract»/«exclude» abre el hueco de la forma en la foto. Las formas quedan guardadas en la foto."""
        if len(imgs) != 1 or not cutters:
            QMessageBox.information(self, "Recortar foto", "Selecciona una foto y una o más formas, vectores o "
                                    "textos que la toquen.")
            return
        if op == "union":
            return self.group()
        img = imgs[0]
        G.cut_image(img, cutters, op)
        ids = {e["id"] for e in cutters}
        self.d["elements"] = [e for e in self.d["elements"] if e["id"] not in ids]
        self.rebuild(select=[img["id"]])
        self.commit()

    def uncut(self):
        """Quita los recortes de la foto y vuelve a poner encima las formas que los hicieron."""
        out = []
        for img in [e for e in self.selected() if e["type"] == "image" and e.get("cuts")]:
            back = G.uncut_image(img)
            i = self.d["elements"].index(img)
            self.d["elements"][i + 1:i + 1] = back
            out += [img["id"]] + [e["id"] for e in back]
        if out:
            self.rebuild(select=out)
            self.commit()

    def swap(self):
        """Dos fotos: cambian de foto (cada hueco se queda con su caja). Otros: cambian de sitio."""
        sel = self.selected()
        if len(sel) != 2:
            return
        what = G.swap_places(*sel)
        for e in sel:
            self.items[e["id"]].sync()
            self.items[e["id"]].update()
        self.commit()
        self.build_props()
        self.status_msg("Fotos intercambiadas" if what == "fotos" else "Elementos intercambiados de sitio")



    def showEvent(self, e):
        super().showEvent(e)
        # al volver de STUDIO o EDITS: la luz del equipo de un cartel «Equipo de la temporada», al día
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: getattr(self, "d", None) and self.refresh_team_light())

    def shutdown(self):
        if hasattr(self, "elements"):
            self.elements.shutdown()
        if getattr(self, "_psd_task", None) is not None:
            __import__("edits_psd_ui").stop_task(self)
        if self.flat_page is not None or self._flat_offer is not None:
            __import__("flat_poster_ui").stop(self)
        self._closing = True  # para el hilo de miniaturas antes de que se destruya la vista
        self.save_timer.stop()
        self.save_now()
