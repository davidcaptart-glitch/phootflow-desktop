"""Distribución aprobada de Flow (lienzo «PhootFlow · Estilo común por módulos», FlowMezcla).

No reescribe la vista: coge las piezas de `flow.FlowView` y las coloca como en la maqueta.

- Arriba, una barra con el tipo de documento («ÁLBUM») y los grupos Páginas · Fotos · Texto · Diseño · Producción
  · Compartir, más Deshacer y Presentar · F5. La barra de herramientas de flow.py no se ve: lo suyo va al menú Foto
  del Shell (`fill_photo_menu`).
- A la izquierda, 250 px con el panel del grupo elegido (las pestañas de siempre: Páginas, Biblioteca y Colecciones,
  Elementos repartidos en Texto / Diseño / Producción, Compartir), con «Fijar» y plegar.
- En el lienzo, la paleta flotante (Seleccionar, Marco de imagen, Texto, Conector, Mano) y la píldora «Con las
  fotos de la sesión · Rellenar el álbum».
- A la derecha, 320 px: lo de la foto tocada (rellenar, cambiar, recortar dentro, editar en Studio), su producción
  (resolución, sangrado, perfil de color) con «Sustituir por la versión ampliada con IA», el resumen de imprenta
  (fabricante, lomo, revisión) y «Exportar PDF de imprenta». Las propiedades de siempre siguen debajo.

`install(view, shell)` lo monta (lo llama app.py tras crear la vista)."""
from __future__ import annotations

import math
import os

from PySide6.QtCore import QEvent, QObject, QPointF, QSettings, QSize, Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QListView,
                               QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                               QTabWidget, QVBoxLayout, QWidget)
from textos import coma
import theme as T


CYAN = T.either("#2EC4D6", "ACCENT")                 # el cian de Flow de siempre: de noche, igual; con otro tema, el acento
CYAN_HOVER = T.either("#5AD6E4", "ACCENT_HOVER")


def _rgba(color: str, a: int) -> str:
    """Un color del tema con transparencia, para el QSS."""
    c = color.lstrip("#")
    return f"rgba({int(c[0:2], 16)},{int(c[2:4], 16)},{int(c[4:6], 16)},{a})"
AMBER = T.WARN
RED = T.DANGER
GREEN = T.OK

GROUPS = [("pages", "Páginas"), ("photos", "Fotos"), ("text", "Texto"), ("design", "Diseño"),
          ("production", "Producción"), ("share", "Compartir")]
GROUP_NAME = dict(GROUPS)

# Elementos: qué secciones salen en cada grupo (por su título); las que no estén aquí, en Diseño.
SECTION_GROUP = {"AÑADIR": "design", "TEXTO LARGO Y ARTÍCULOS": "text", "MARCA": "design", "DIAGRAMA": "design",
                 "CAPAS TÉCNICAS": "production"}
try:   # las secciones que añade la sesión de Flow dicen ellas su grupo
    import flow_extras as FX
    SECTION_GROUP.update({k.split("(")[0].strip().upper(): g for k, g in FX.GROUPS.items()})
except Exception:
    pass
TEXT_ADD = {"Título", "Subtítulo", "Texto"}   # de «AÑADIR», los que son texto

TOOLS = [("select", "Seleccionar", '<path d="m5 3 14 8-6 2-2 6z"/>'),
         ("frame", "Marco de imagen", '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 5 18 14M21 5 3 19"/>'),
         ("text", "Texto", '<path d="M5 5h14M12 5v14M9 19h6"/>'),
         ("connector", "Conector (une los dos elementos elegidos)",
          '<circle cx="5" cy="6" r="2"/><circle cx="19" cy="18" r="2"/><path d="M7 6h5v12h5"/>'),
         ("hand", "Mano (arrastrar mueve la vista)",
          '<path d="M8 13V5a1.5 1.5 0 0 1 3 0v6"/><path d="M11 10V4a1.5 1.5 0 0 1 3 0v6"/>'
          '<path d="M14 10V6a1.5 1.5 0 0 1 3 0v8a7 7 0 0 1-7 7c-3 0-4.5-1.5-6-4l-2-3a1.5 1.5 0 0 1 2.5-1.6L8 15"/>')]

QSS = f"""
QFrame#flCtx {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QLabel#flLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QFrame#flSeg {{ background: {T.BORDER}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QPushButton#flGroup {{ height: 34px; min-height: 34px; padding: 0 16px; border: 0; border-radius: 7px;
    background: transparent; color: {T.ICON}; font-size: 13px; font-weight: 600; }}
QPushButton#flGroup:hover {{ color: {T.TEXT_STRONG}; }}
QPushButton#flGroup:checked {{ background: {CYAN}; color: {T.INK}; }}
QPushButton#flChip {{ height: 30px; min-height: 30px; padding: 0 12px; border-radius: 7px;
    border: 1px solid {T.EDGE}; background: {T.SURFACE_2}; color: {T.TEXT}; font-size: 12.5px; }}
QPushButton#flChip:hover {{ color: {T.TEXT_STRONG}; border-color: {T.EDGE_HOVER}; }}
QPushButton#flChip:disabled {{ color: {T.FAINT}; }}
QPushButton#flPin, QPushButton#flFold {{ height: 26px; min-height: 26px; border-radius: 6px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.ICON}; font-size: 11px; padding: 0 8px; }}
QPushButton#flFold {{ width: 26px; min-width: 26px; max-width: 26px; padding: 0; font-size: 13px; }}
QPushButton#flPin:checked {{ border-color: {CYAN}; color: {T.TEXT_STRONG}; }}
QPushButton#flPin:hover, QPushButton#flFold:hover {{ color: {T.TEXT_STRONG}; border-color: {T.EDGE_HOVER}; }}
QFrame#flLeft, QFrame#flRight {{ background: {T.SURFACE}; }}
QFrame#flLeft {{ border-right: 1px solid {T.LINE}; }}
QFrame#flRight {{ border-left: 1px solid {T.LINE}; }}
QFrame#flLeft QScrollArea, QFrame#flRight QScrollArea {{ background: transparent; border: 0; }}
QLabel#flTitle {{ color: {T.TEXT_STRONG}; font-size: 15px; font-weight: 600; }}
QLabel#flSub {{ color: {CYAN}; font-size: 11px; }}
QPushButton#flTile {{ height: 44px; min-height: 44px; border-radius: 5px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 11px; padding: 0 6px; }}
QPushButton#flTile:hover {{ color: {T.TEXT_STRONG}; border-color: {T.EDGE_HOVER}; }}
QPushButton#flTile:checked {{ border-color: {CYAN}; color: {T.TEXT_STRONG}; }}
QPushButton#flTab {{ height: 28px; min-height: 28px; padding: 0 12px; border: 0; border-radius: 6px;
    background: transparent; color: {T.ICON}; font-size: 12px; font-weight: 600; }}
QPushButton#flTab:checked {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
QFrame#flPalette {{ background: {_rgba(T.SURFACE, 235)}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QPushButton#flTool {{ padding: 0; margin: 0; border: 0; border-radius: 10px; background: transparent; }}
QPushButton#flTool:hover {{ background: {T.SURFACE_3}; }}
QPushButton#flTool:checked {{ background: {T.SURFACE_4}; border: 1px solid {CYAN}; }}
QFrame#flPill {{ background: {_rgba(T.SURFACE, 240)}; border: 1px solid {T.EDGE}; border-radius: 22px; }}
QFrame#flPill QLabel {{ color: {T.TEXT}; font-size: 12.5px; }}
QLabel#flPillHead {{ color: {CYAN}; font-weight: 600; }}
QPushButton#flPillBtn {{ height: 30px; min-height: 30px; padding: 0 14px; border: 0; border-radius: 15px;
    background: {CYAN}; color: {T.INK}; font-weight: 600; font-size: 12px; }}
QPushButton#flPillBtn:hover {{ background: {CYAN_HOVER}; }}
QPushButton#flAct {{ height: 44px; min-height: 44px; border-radius: 10px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12.5px; }}
QPushButton#flAct:hover {{ color: {T.TEXT_STRONG}; border-color: {T.EDGE_HOVER}; }}
QPushButton#flActOn {{ height: 44px; min-height: 44px; border-radius: 10px; border: 1px solid {CYAN};
    background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; font-size: 12.5px; }}
QFrame#flCheck {{ border-radius: 8px; background: transparent; }}
QFrame#flCheck[hot="true"] {{ background: {T.SURFACE_3}; }}
QFrame#flCheck QLabel {{ color: {T.TEXT_SOFT}; font-size: 12.5px; }}
QFrame#flCheck[hot="true"] QLabel#flCheckName {{ color: {T.TEXT_STRONG}; }}
QLabel#flCheckVal {{ color: {T.MUTED}; font-size: 11px; }}
QPushButton#flAI {{ height: 40px; min-height: 40px; border-radius: 9px; border: 1px solid {AMBER};
    background: {_rgba(T.WARN, 26)}; color: {T.TEXT_STRONG}; font-size: 12.5px; }}
QPushButton#flAI:hover {{ background: {_rgba(T.WARN, 50)}; }}
QPushButton#flAI:disabled {{ border-color: {T.EDGE}; background: {T.SURFACE_2}; color: {T.FAINT}; }}
QFrame#flRule {{ background: {T.LINE}; max-height: 1px; min-height: 1px; }}
QLabel#flKey {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#flVal {{ color: {T.TEXT_SOFT}; font-size: 12px; }}
QLabel#flWarn {{ color: {AMBER}; font-size: 11.5px; }}
QPushButton#flMore {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 11.5px; text-align: left;
    padding: 2px 0; }}
QPushButton#flMore:hover {{ color: {T.TEXT_STRONG}; }}
QPushButton#flExport {{ height: 44px; min-height: 44px; border: 0; border-radius: 10px; color: {T.TEXT_STRONG};
    font-weight: 600; font-size: 13px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT_FILL}, stop:1 {T.VIOLET}); }}
QPushButton#flExport:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT_HOVER}, stop:1 {T.VIOLET_LIGHT}); }}
QFrame#flRail {{ background: {T.SURFACE}; border-right: 1px solid {T.LINE}; }}
QFrame#flRailR {{ background: {T.SURFACE}; border-left: 1px solid {T.LINE}; }}
"""


# ------------------------------------------------------------------ piezas pequeñas

def _chip(text, fn=None, tip="", name="flChip") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if fn:
        b.clicked.connect(lambda *_: fn())
    return b


def _label(text, name="flLbl") -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    return lb


def _rule() -> QFrame:
    r = QFrame()
    r.setObjectName("flRule")
    return r


def _scroll(w: QWidget) -> QScrollArea:
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.NoFrame)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sc.setWidget(w)
    return sc


@T.picture
def _svg_icon(body: str, size: int = 20):
    """Icono de trazo como los de la maqueta (24×24, sin relleno, gris claro)."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{T.TEXT}" '
           'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + body + '</svg>')
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


class _Check(QFrame):
    """Una fila de «Producción de esta foto»: punto de color, nombre y lo que dice."""

    def __init__(self, name: str):
        super().__init__()
        self.setObjectName("flCheck")
        self.setFixedHeight(34)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 0, 10, 0)
        h.setSpacing(10)
        self.dot = QLabel()
        self.dot.setFixedSize(10, 10)
        h.addWidget(self.dot)
        self.name = _label(name, "flCheckName")
        h.addWidget(self.name, 1)
        self.val = _label("", "flCheckVal")
        h.addWidget(self.val)

    def set(self, state: str, text: str, tip: str = "") -> None:
        col = {"ok": GREEN, "warn": AMBER, "error": RED}.get(state, T.FAINT)
        self.dot.setStyleSheet(f"background: {col}; border-radius: 5px;")
        self.val.setText(text)
        self.setToolTip(tip)
        self.setProperty("hot", state in ("warn", "error"))
        self.style().unpolish(self)
        self.style().polish(self)


class _CanvasFilter(QObject):
    """Coloca la paleta y la píldora sobre el lienzo, y la Mano: arrastrar con el botón izquierdo mueve la vista."""

    def __init__(self, v):
        super().__init__(v)
        self.v = v

    def eventFilter(self, obj, e):
        t = e.type()
        if t == QEvent.Resize:
            place(self.v)
        elif t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            if getattr(self.v, "fl_tool", "select") == "hand" and self.v.doc:
                c = self.v.canvas
                c._drag = ("pan", e.position(), QPointF(c.off))
                c.setCursor(Qt.ClosedHandCursor)
                return True
            if not _pinned(self.v, "left") and self.v.fl_left.isVisible():
                QTimer.singleShot(0, self.v, lambda: toggle_left(self.v, False, remember=False))
        elif t == QEvent.MouseButtonRelease and getattr(self.v, "fl_tool", "select") == "hand":
            QTimer.singleShot(0, self.v.canvas, lambda: self.v.canvas.setCursor(Qt.OpenHandCursor))
        return False


# ------------------------------------------------------------------ montaje

def install(view, shell=None) -> None:
    v = view
    v.fl_shell = shell
    v.fl_settings = QSettings("PhootFlow", "PhootFlow")
    v.setStyleSheet((v.styleSheet() or "") + QSS)
    v.fl_group = ""
    v.fl_tool = "select"
    root = v.editor.layout()
    top = root.itemAt(0).widget()      # barra de flow.py (documentos, nombre, deshacer, chips, exportar…)
    split = root.itemAt(1).widget()    # izquierda (pestañas) · lienzo · propiedades
    v.fl_top = top
    v.fl_top_items = [w for w in top.findChildren(QWidget) if w.parent() is top]
    v.fl_top_items.sort(key=lambda w: top.layout().indexOf(w))
    tabs: QTabWidget = split.widget(0)
    v.fl_tabs = {tabs.tabText(i): tabs.widget(i) for i in range(tabs.count())}
    props_sc = split.widget(2)
    v.fl_props = props_sc
    root.removeWidget(top)
    root.removeWidget(split)
    top.hide()
    v.fl_old = [top, split, tabs]
    root.addWidget(_build_ctx(v))
    body = QWidget()
    bh = QHBoxLayout(body)
    bh.setContentsMargins(0, 0, 0, 0)
    bh.setSpacing(0)
    v.fl_left_rail = _fold_rail(v, "left")
    bh.addWidget(v.fl_left_rail)
    bh.addWidget(_build_left(v))
    v.canvas.setParent(None)
    bh.addWidget(v.canvas, 1)
    v.fl_right_panel = _build_right(v, props_sc)
    v.fl_right_panel.setProperty("assistantAvoid", True)   # la mascota se aparta a su izquierda
    bh.addWidget(v.fl_right_panel)
    v.fl_right_rail = _fold_rail(v, "right")
    bh.addWidget(v.fl_right_rail)
    import references_hook as RH
    RH.attach(v, bh, "flow", RH.session_folder(v, shell), "open_path")   # Referencias, a la derecha, plegado
    root.addWidget(body, 1)
    split.hide()
    _build_floating(v)
    _wire(v)
    select_group(v, v.fl_settings.value("flow/group", "pages") or "pages", open_=False)
    toggle_left(v, v.fl_settings.value("flow/left_open", True) not in (False, "false"), remember=False)
    toggle_right(v, v.fl_settings.value("flow/right_open", True) not in (False, "false"), remember=False)
    refresh(v)
    v.st_ready = True                                          # ya se puede repartir en el marco nuevo (flow_frame)


def _build_ctx(v) -> QFrame:
    bar = QFrame()
    bar.setObjectName("flCtx")
    bar.setFixedHeight(46)
    h = QHBoxLayout(bar)
    h.setContentsMargins(14, 0, 14, 0)
    h.setSpacing(8)
    v.fl_kind = _label("", "flLbl")
    h.addWidget(v.fl_kind)
    seg = QFrame()
    seg.setObjectName("flSeg")
    sh = QHBoxLayout(seg)
    sh.setContentsMargins(3, 3, 3, 3)
    sh.setSpacing(2)
    v.fl_group_btn = {}
    grp = QButtonGroup(seg)
    grp.setExclusive(True)
    for key, name in GROUPS:
        b = QPushButton(name)
        b.setObjectName("flGroup")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda *_, k=key: select_group(v, k))
        grp.addButton(b)
        sh.addWidget(b)
        v.fl_group_btn[key] = b
    v.fl_seg_group = grp
    h.addWidget(seg)
    h.addStretch(1)
    v.fl_undo = _chip("Deshacer", v.undo, "Deshacer (Ctrl+Z) · Rehacer: Ctrl+Y")
    h.addWidget(v.fl_undo)
    h.addWidget(_chip("Presentar · F5", lambda: v.present(), "Pantalla completa desde el principio (F5); "
                      "desde esta página, Mayús+F5"))
    return bar


def _head(v, side: str, title: QLabel, sub: QLabel | None) -> QHBoxLayout:
    top = QHBoxLayout()
    top.setSpacing(6)
    t = QHBoxLayout()
    t.setSpacing(6)
    t.addWidget(title)
    if sub is not None:
        t.addWidget(sub)
    t.addStretch(1)
    top.addLayout(t, 1)
    pin = QPushButton("Fijar")
    pin.setObjectName("flPin")
    pin.setCheckable(True)
    pin.setCursor(Qt.PointingHandCursor)
    pin.setChecked(_pinned(v, side))
    pin.setToolTip("Fijado: el panel se queda abierto. Sin fijar, " +
                   ("se cierra al tocar el lienzo y vuelve al elegir un grupo" if side == "left"
                    else "solo sale al tocar algo en el lienzo"))
    pin.toggled.connect(lambda on: _set_pinned(v, side, on))
    top.addWidget(pin)
    fold = QPushButton("‹" if side == "left" else "›")
    fold.setObjectName("flFold")
    fold.setCursor(Qt.PointingHandCursor)
    fold.setToolTip("Plegar el panel (Ventana lo vuelve a abrir)")
    fold.clicked.connect(lambda: (toggle_left if side == "left" else toggle_right)(v, False))
    top.addWidget(fold)
    setattr(v, f"fl_pin_{side}", pin)
    return top


def _fold_rail(v, side: str) -> QFrame:
    """Tira de 26 px que queda al plegar un panel, con la flecha para volver a abrirlo."""
    r = QFrame()
    r.setObjectName("flRail" if side == "left" else "flRailR")
    r.setFixedWidth(30)
    lay = QVBoxLayout(r)
    lay.setContentsMargins(2, 14, 2, 0)
    b = QPushButton("›" if side == "left" else "‹")
    b.setObjectName("flFold")
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip("Abrir el panel")
    b.clicked.connect(lambda: (toggle_left if side == "left" else toggle_right)(v, True))
    lay.addWidget(b, 0, Qt.AlignHCenter)
    lay.addStretch(1)
    r.hide()
    return r


def _build_left(v) -> QFrame:
    w = QFrame()
    w.setObjectName("flLeft")
    w.setFixedWidth(250)
    lv = QVBoxLayout(w)
    lv.setContentsMargins(14, 14, 14, 14)
    lv.setSpacing(10)
    v.fl_l_title = _label("Páginas", "flTitle")
    v.fl_l_sub = _label("", "flSub")
    lv.addLayout(_head(v, "left", v.fl_l_title, v.fl_l_sub))
    v.fl_lstack = QStackedWidget()
    lv.addWidget(v.fl_lstack, 1)
    v.fl_left = w
    v.fl_pages_ui = {}

    # Páginas: maestras, el álbum y lo de siempre de la pestaña Páginas
    pw = QWidget()
    pv = QVBoxLayout(pw)
    pv.setContentsMargins(0, 0, 0, 0)
    pv.setSpacing(10)
    pv.addWidget(_label("MAESTRAS"))
    v.fl_masters = QGridLayout()
    v.fl_masters.setSpacing(8)
    pv.addLayout(v.fl_masters)
    v.fl_album_lbl = _label("")
    pv.addWidget(v.fl_album_lbl)
    pages = v.fl_tabs.get("Páginas")
    if pages is not None:
        pages.setParent(None)
        pages.layout().setContentsMargins(0, 0, 0, 0)
        pl = v.pages_list
        pl.setViewMode(QListView.IconMode)
        pl.setFlow(QListView.LeftToRight)
        pl.setWrapping(True)
        pl.setIconSize(QSize(88, 88))
        pl.setGridSize(QSize(102, 114))
        pl.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        pv.addWidget(pages, 1)
        pages.show()   # en el QTabWidget las pestañas que no se ven están ocultas
    _add_page(v, "pages", pw)

    # Fotos: la biblioteca y las colecciones
    fw = QWidget()
    fv = QVBoxLayout(fw)
    fv.setContentsMargins(0, 0, 0, 0)
    fv.setSpacing(8)
    sub = QHBoxLayout()
    sub.setSpacing(4)
    fstack = QStackedWidget()
    sgrp = QButtonGroup(fw)
    for i, name in enumerate(("Biblioteca", "Colecciones")):
        t = v.fl_tabs.get(name)
        if t is None:
            continue
        t.setParent(None)
        if t.layout() is not None:
            t.layout().setContentsMargins(0, 0, 0, 0)
        fstack.addWidget(t)
        b = QPushButton(name)
        b.setObjectName("flTab")
        b.setCheckable(True)
        b.setChecked(i == 0)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda *_, t=t: fstack.setCurrentWidget(t))
        sgrp.addButton(b)
        sub.addWidget(b)
    sub.addStretch(1)
    fv.addLayout(sub)
    fv.addWidget(fstack, 1)
    if fstack.count():
        fstack.setCurrentIndex(0)
        fstack.currentWidget().show()   # en el QTabWidget las pestañas que no se ven están ocultas
    v.fl_photos_stack = fstack
    _add_page(v, "photos", fw)

    # Texto, Diseño y Producción: la pestaña Elementos, con las secciones de cada grupo
    el = v.fl_tabs.get("Elementos")
    if el is not None:
        el.setParent(None)
        el.layout().setContentsMargins(0, 0, 0, 0)
        v.fl_sections = _sections(el.layout())
        _fit_grids(el.layout(), 222)
        holder = QWidget()
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(8)
        v.fl_prod_box = _production_box(v)
        hv.addWidget(v.fl_prod_box)
        hv.addWidget(el)
        el.show()
        hv.addStretch(1)
        sc = _scroll(holder)
        for key in ("text", "design", "production"):
            v.fl_pages_ui[key] = sc
        v.fl_lstack.addWidget(sc)

    # Compartir
    sh = v.fl_tabs.get("Compartir")
    if sh is not None:
        sh.setParent(None)
        if sh.layout() is not None:
            sh.layout().setContentsMargins(0, 0, 0, 0)
        sh.show()
        _add_page(v, "share", _scroll(sh))
    # pestañas que lleguen después: en Diseño, debajo de Elementos
    for name, t in v.fl_tabs.items():
        if name not in ("Páginas", "Biblioteca", "Colecciones", "Elementos", "Compartir") and t.parent() is not None:
            t.setParent(None)
            v.fl_extra_tabs = getattr(v, "fl_extra_tabs", []) + [(name, t)]
            t.show()
            _add_page(v, "x:" + name, _scroll(t))
    return w


def _add_page(v, key: str, w: QWidget) -> None:
    v.fl_lstack.addWidget(w)
    v.fl_pages_ui[key] = w


def _production_box(v) -> QWidget:
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(0, 0, 0, 0)
    g.setSpacing(6)
    g.addWidget(_label("IMPRENTA"), 0, 0, 1, 2)
    items = (("Revisar (preflight)", lambda: v.preflight_dialog("pdf", ask=False),
              "Revisar para imprenta con el perfil del fabricante"),
             ("Fabricantes…", v.profiles_dialog, "Perfiles de fabricante: medidas, sangrado, papel, lomo, álbumes y precios"),
             ("Presupuesto…", lambda: __import__("flow_albums_ui").quote_dialog(v),
              "Presupuesto por páginas y tirada con los precios de tu laboratorio"),
             ("Exportar…", v.export_dialog, "Exportar o preparar la entrega (Ctrl+E)"))
    for n, (t, fn, tip) in enumerate(items):
        g.addWidget(_chip(t, fn, tip), 1 + n // 2, n % 2)
    return w


def _sections(lay: QLayout) -> list:
    """[(título, [QLayoutItem…])] de la pestaña Elementos, cortada por sus títulos de bloque."""
    out = []
    cur = None
    for i in range(lay.count()):
        it = lay.itemAt(i)
        w = it.widget()
        if isinstance(w, QLabel) and w.objectName() == "blockTitle":
            title = w.text().split("(")[0].strip().upper()
            cur = [title, [it]]
            out.append(cur)
        elif cur is not None:
            cur[1].append(it)
    return out


def _fit_grids(lay: QLayout, width: int) -> None:
    """Las rejillas de botones de dos columnas que no caben en el panel pasan a una (sin cortar los nombres)."""
    for i in range(lay.count()):
        g = lay.itemAt(i).layout()
        if not isinstance(g, QGridLayout):
            continue
        ws = [g.itemAt(k).widget() for k in range(g.count()) if g.itemAt(k).widget() is not None]
        if not ws or max(w.sizeHint().width() for w in ws) <= (width - g.spacing()) // 2:
            continue
        for w in ws:
            g.removeWidget(w)
        for n, w in enumerate(ws):
            g.addWidget(w, n, 0)


def _item_widgets(it) -> list:
    w = it.widget()
    if w is not None:
        return [w]
    sub = it.layout()
    out = []
    if sub is not None:
        for i in range(sub.count()):
            out += _item_widgets(sub.itemAt(i))
    return out


def _filter_sections(v, group: str) -> None:
    for title, items in getattr(v, "fl_sections", []):
        g = SECTION_GROUP.get(title, "design")
        for it in items:
            for w in _item_widgets(it):
                show = g == group
                if title == "AÑADIR" and isinstance(w, QPushButton):
                    show = (w.text() in TEXT_ADD) == (group == "text") and group in ("text", "design")
                elif title == "AÑADIR":
                    show = group in ("text", "design")
                w.setVisible(show)
    if hasattr(v, "fl_prod_box"):
        v.fl_prod_box.setVisible(group == "production")


def _build_right(v, props_sc) -> QFrame:
    w = QFrame()
    w.setObjectName("flRight")
    w.setFixedWidth(320)
    rv = QVBoxLayout(w)
    rv.setContentsMargins(14, 14, 14, 14)
    rv.setSpacing(10)
    v.fl_r_title = _label("Página", "flTitle")
    v.fl_r_sub = _label("· al tocar", "flSub")
    rv.addLayout(_head(v, "right", v.fl_r_title, v.fl_r_sub))
    v.fl_right = w

    # lo de la foto tocada
    box = QWidget()
    bv = QVBoxLayout(box)
    bv.setContentsMargins(0, 0, 0, 0)
    bv.setSpacing(10)
    g = QGridLayout()
    g.setSpacing(6)
    acts = (("Rellenar el marco", lambda: fill_frame(v), "La foto cubre el marco entero, centrada"),
            ("Cambiar foto", v.relink, "Otra foto en este marco (se vincula, no se copia)"),
            ("Recortar dentro", lambda: crop_inside(v), "Encuadre de la foto dentro del marco: zoom y posición"),
            ("Editar en Studio", lambda: _open_sel(v), "Abrirla en su módulo y volver aquí (doble clic)"))
    v.fl_acts = []
    for n, (t, fn, tip) in enumerate(acts):
        b = _chip(t, fn, tip, "flActOn" if n == 0 else "flAct")
        g.addWidget(b, n // 2, n % 2)
        v.fl_acts.append(b)
    bv.addLayout(g)
    bv.addWidget(_label("PRODUCCIÓN DE ESTA FOTO"))
    v.fl_chk = {k: _Check(n) for k, n in (("dpi", "Resolución"), ("bleed", "Dentro del sangrado"),
                                           ("icc", "Perfil de color"))}
    for c in v.fl_chk.values():
        bv.addWidget(c)
    v.fl_ai = _chip("Sustituir por la versión ampliada con IA", lambda: upscale_selected(v),
                    "Amplía la foto con IA, en tu equipo, hasta la resolución recomendada del fabricante; "
                    "el original no se toca", "flAI")
    bv.addWidget(v.fl_ai)
    v.fl_photo_box = box
    rv.addWidget(box)
    v.fl_rule = _rule()
    rv.addWidget(v.fl_rule)

    # imprenta
    hh = QHBoxLayout()
    hh.addWidget(_label("IMPRENTA"))
    hh.addStretch(1)
    v.fl_warn = _label("", "flWarn")
    hh.addWidget(v.fl_warn)
    rv.addLayout(hh)
    v.fl_print = {}
    for key, name in (("maker", "Fabricante"), ("spine", "Lomo"), ("review", "Revisión")):
        row = QHBoxLayout()
        row.addWidget(_label(name, "flKey"))
        row.addStretch(1)
        val = _label("", "flVal")
        row.addWidget(val)
        rv.addLayout(row)
        v.fl_print[key] = val

    # las propiedades de siempre (geometría, texto, forma, conector, recurso, alinear, capas, página)
    v.fl_more_btn = QPushButton("▸ Ajustes del elemento")
    v.fl_more_btn.setObjectName("flMore")
    v.fl_more_btn.setCursor(Qt.PointingHandCursor)
    v.fl_more_btn.clicked.connect(lambda: _toggle_more(v))
    rv.addWidget(v.fl_more_btn)
    st = v.fl_settings
    v.fl_more = {True: st.value("flow/more_photo", False) in (True, "true"),
                 False: st.value("flow/more_other", True) not in (False, "false")}
    props_sc.setParent(None)
    props_sc.setMinimumWidth(0)
    props_sc.setMaximumWidth(16777215)
    props_sc.setFrameShape(QFrame.NoFrame)
    rv.addWidget(props_sc, 1)
    v.fl_spacer = QWidget()
    v.fl_spacer.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
    rv.addWidget(v.fl_spacer, 1)
    v.fl_export = _chip("Exportar PDF de imprenta", v.export_dialog,
                        "Exportar o preparar la entrega (Ctrl+E): PDF de imprenta con el perfil del fabricante",
                        "flExport")
    rv.addWidget(v.fl_export)
    return w


def _toggle_more(v, on: bool | None = None) -> None:
    """«Ajustes del elemento»: se recuerda abierto o cerrado por separado para fotos y para lo demás."""
    on = (not v.fl_props.isVisible()) if on is None else on
    v.fl_more[_selected_photo(v) is not None] = on
    v.fl_settings.setValue("flow/more_photo" if _selected_photo(v) is not None else "flow/more_other", bool(on))
    _show_more(v, on)


def _show_more(v, on: bool) -> None:
    v.fl_props.setVisible(on)
    v.fl_spacer.setVisible(not on)
    v.fl_more_btn.setText(("▾ " if on else "▸ ") + "Ajustes del elemento")


def _build_floating(v) -> None:
    c = v.canvas
    pal = QFrame(c)
    pal.setObjectName("flPalette")
    pv = QVBoxLayout(pal)
    pv.setContentsMargins(6, 6, 6, 6)
    pv.setSpacing(4)
    v.fl_tool_btn = {}
    for key, tip, body in TOOLS:
        b = QPushButton()
        b.setObjectName("flTool")
        b.setFixedSize(48, 48)
        b.setIcon(_svg_icon(body, 20))
        b.setIconSize(QSize(20, 20))
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.setCheckable(key in ("select", "hand"))
        b.clicked.connect(lambda *_, k=key: use_tool(v, k))
        pv.addWidget(b)
        v.fl_tool_btn[key] = b
    v.fl_tool_btn["select"].setChecked(True)
    v.fl_palette = pal

    pill = QFrame(c)
    pill.setObjectName("flPill")
    ph = QHBoxLayout(pill)
    ph.setContentsMargins(16, 7, 7, 7)
    ph.setSpacing(10)
    head = _label("Con las fotos de la sesión", "flPillHead")
    ph.addWidget(head)
    v.fl_pill_info = QLabel("")
    ph.addWidget(v.fl_pill_info)
    v.fl_pill_btn = _chip("Rellenar el álbum", lambda: fill_album(v),
                          "Maqueta las fotos aprobadas de la sesión (o las elegidas en Fotos) por capítulos y con la "
                          "plantilla de página que menos recorta; rellena antes los marcos vacíos", "flPillBtn")
    ph.addWidget(v.fl_pill_btn)
    v.fl_pill = pill
    c.installEventFilter(_CanvasFilter(v))


def place(v) -> None:
    c = v.canvas
    v.fl_palette.adjustSize()
    v.fl_palette.move(18, 18)
    v.fl_pill.adjustSize()
    x = max(v.fl_palette.width() + 30, (c.width() - v.fl_pill.width()) // 2)
    v.fl_pill.move(x, 18)
    v.fl_palette.raise_()
    v.fl_pill.raise_()


# ------------------------------------------------------------------ grupos, paneles y herramientas

def select_group(v, key: str, open_: bool = True) -> None:
    if key not in GROUP_NAME and not key.startswith("x:"):
        key = "pages"
    if getattr(v, "mc", None) is not None:                    # el marco nuevo reparte él los paneles
        return v.mc.group(key, open_)
    v.fl_group = key
    for k, b in v.fl_group_btn.items():
        b.setChecked(k == key)
    w = v.fl_pages_ui.get(key)
    if w is not None:
        v.fl_lstack.setCurrentWidget(w)
    if key in ("text", "design", "production"):
        _filter_sections(v, key)
    v.fl_l_title.setText(GROUP_NAME.get(key, key[2:]))
    v.fl_settings.setValue("flow/group", key)
    if open_ and not v.fl_left.isVisible():
        toggle_left(v, True, remember=_pinned(v, "left"))


def _pinned(v, side: str) -> bool:
    return v.fl_settings.value(f"flow/pin_{side}", True) not in (False, "false")


def _set_pinned(v, side: str, on: bool) -> None:
    v.fl_settings.setValue(f"flow/pin_{side}", bool(on))
    if side == "right":
        refresh(v)


def toggle_left(v, on: bool | None = None, remember: bool = True) -> None:
    if getattr(v, "mc", None) is not None:
        return v.mc.press("pages") if on is None or bool(on) != bool(v.mc.at) else None
    on = (not v.fl_left.isVisible()) if on is None else on
    v.fl_left.setVisible(on)
    v.fl_left_rail.setVisible(not on)
    if remember:
        v.fl_settings.setValue("flow/left_open", bool(on))


def toggle_right(v, on: bool | None = None, remember: bool = True) -> None:
    if getattr(v, "mc", None) is not None:
        return v.mc.show_chosen(not v.mc.chosen.isVisible() if on is None else on)
    on = (not v.fl_right.isVisible()) if on is None else on
    v.fl_right.setVisible(on)
    v.fl_right_rail.setVisible(not on)
    if remember:
        v.fl_settings.setValue("flow/right_open", bool(on))


def use_tool(v, key: str) -> None:
    if not v.doc:
        return
    if key == "frame":
        v.add_frame()
        key = "select"
    elif key == "text":
        v.add_text("body")
        key = "select"
    elif key == "connector":
        if len(v.canvas.sel) < 2:
            QMessageBox.information(v, "Flow", "Elige dos elementos (Mayús + clic) y pulsa Conector: el primero "
                                               "que elegiste se une al segundo.")
        else:
            v.connect_selected()
        key = "select"
    v.fl_tool = key
    for k in ("select", "hand"):
        v.fl_tool_btn[k].setChecked(k == key)
    v.canvas.setCursor(Qt.OpenHandCursor if key == "hand" else Qt.ArrowCursor)


# ------------------------------------------------------------------ la foto elegida

def _selected_photo(v) -> dict | None:
    el = v._sel1() if v.doc else None
    if not el or not el.get("asset"):
        return None
    rec = (v.doc.get("assets") or {}).get(el["asset"]) or {}
    if rec.get("kind") in ("photo", "image") or el.get("path"):
        return el
    return None


def fill_frame(v) -> None:
    el = _selected_photo(v)
    if not el:
        return
    el["zoom"], el["fx"], el["fy"] = 1.0, 0.5, 0.5
    v.commit("Rellenar el marco")
    v.canvas.update()
    v.refresh_props()


def _open_sel(v) -> None:
    el = _selected_photo(v) or (v._sel1() if v.doc else None)
    if el and el.get("asset"):
        v.open_asset(el)


def crop_inside(v) -> None:
    """Encuadre dentro del marco: zoom y posición, al momento; un solo paso de deshacer al cerrar."""
    el = _selected_photo(v)
    if not el:
        return
    import studio_layout as SL

    class Bar(SL.BarSlider):
        ACCENT = CYAN

    pop = QFrame(v, Qt.Popup)
    pop.setObjectName("flRight")
    pop.setStyleSheet(f"QFrame#flRight {{ border: 1px solid {T.EDGE}; border-radius: 12px; }}")
    lay = QVBoxLayout(pop)
    lay.setContentsMargins(12, 12, 12, 12)
    lay.setSpacing(6)
    lay.addWidget(_label("RECORTAR DENTRO DEL MARCO"))
    before = (el.get("zoom", 1.0), el.get("fx", 0.5), el.get("fy", 0.5))
    rows = (("zoom", "Zoom", 100, 400, 1, 100, before[0] * 100),
            ("fx", "Horizontal", 0, 100, 1, 50, before[1] * 100),
            ("fy", "Vertical", 0, 100, 1, 50, before[2] * 100))
    for key, name, lo, hi, step, neutral, val in rows:
        b = Bar(key, name, lo, hi, step, neutral)
        b.set_value(val)
        b.setFixedWidth(260)

        def changed(k, x, _final):
            el[k] = x / 100.0
            v.canvas.update()
        b.changed.connect(changed)
        lay.addWidget(b)

    def closed():
        if (el.get("zoom", 1.0), el.get("fx", 0.5), el.get("fy", 0.5)) != before:
            v.commit("Recortar dentro")
            v.refresh_props()
    pop.destroyed.connect(lambda *_: None)
    pop.setAttribute(Qt.WA_DeleteOnClose)
    pop.installEventFilter(_OnClose(pop, closed))
    btn = v.fl_acts[2]
    pop.adjustSize()
    pt = btn.mapToGlobal(btn.rect().bottomLeft())
    pop.move(pt.x() - pop.width() + btn.width(), pt.y() + 6)
    pop.show()
    v.fl_crop_pop = pop


class _OnClose(QObject):
    def __init__(self, parent, fn):
        super().__init__(parent)
        self.fn = fn

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Hide:
            fn, self.fn = self.fn, None
            if fn:
                fn()
        return False


def _checks(v, el: dict) -> None:
    import production as PR
    prof = v._profile()
    min_dpi, rec_dpi = float(prof.get("min_dpi", 150)), float(prof.get("rec_dpi", 300))
    dpi = None
    try:
        dpi = PR.effective_dpi(v.doc, el, v.cache)
    except Exception:
        pass
    v.fl_dpi = dpi
    if dpi is None:
        v.fl_chk["dpi"].set("", "vector o sin medir")
    else:
        state = "error" if dpi < min_dpi else "warn" if dpi < rec_dpi else "ok"
        v.fl_chk["dpi"].set(state, f"{dpi:.0f} ppp" + {"error": f" · mínimo {coma(min_dpi):g}", "warn": f" · recomendado {coma(rec_dpi):g}"}.get(state, ""),
                            f"El fabricante: recomendado {coma(rec_dpi):g} ppp, mínimo {coma(min_dpi):g}")
    issues = [i for i in getattr(v, "fl_issues", []) if i.get("element") == el.get("id")]
    edge = next((i for i in issues if i.get("code") in ("outside", "no_bleed", "safe_area")), None)
    if edge:
        v.fl_chk["bleed"].set("warn", {"outside": "fuera", "no_bleed": "sin sangrado",
                                       "safe_area": "zona de seguridad"}[edge["code"]], edge.get("message", ""))
    else:
        v.fl_chk["bleed"].set("ok", "correcto")
    icc = next((i for i in getattr(v, "fl_issues", []) if i.get("code") == "icc"), None)
    if icc:
        v.fl_chk["icc"].set("error" if icc.get("level") == "error" else "warn", "revisar", icc.get("message", ""))
    else:
        v.fl_chk["icc"].set("ok", "correcto")
    v.fl_ai.setEnabled(dpi is not None and dpi < rec_dpi and not getattr(v, "fl_upscaling", False))


def upscale_selected(v) -> None:
    """Amplía la foto con IA a un archivo nuevo (`flow\\ampliadas`) y el recurso pasa a apuntar a él."""
    el = _selected_photo(v)
    if not el:
        return
    import cv2
    import numpy as np
    import flow_assets as FA
    import flow_store as FS
    import fx_engine as FX
    import graphics_engine as G
    rec = v.doc["assets"].get(el["asset"]) or {}
    src = rec.get("path") or el.get("path") or ""
    prof = v._profile()
    rec_dpi = float(prof.get("rec_dpi", 300))
    dpi = getattr(v, "fl_dpi", None) or rec_dpi / 2
    factor = int(min(4, max(2, math.ceil(rec_dpi / max(dpi, 1)))))
    ai = FX.upscaler_ready()
    if not ai:
        r = QMessageBox.question(v, "Ampliar con IA", "Hace falta el modelo de ampliar fotos (5 MB, se "
                                 "descarga una vez). ¿Descargarlo?\n\nSin él, se amplía con el método clásico, menos nítido.")
        ai = r == QMessageBox.Yes
    folder = os.path.join(FS.root(v.cfg_dir), "ampliadas")
    stem = os.path.splitext(os.path.basename(src))[0] or "foto"
    out = os.path.join(folder, f"{stem}_x{factor}.png")
    n = 2
    while os.path.exists(out):
        out = os.path.join(folder, f"{stem}_x{factor}-{n}.png")
        n += 1

    def work():
        if ai:
            FX.ensure_upscaler()
        img = G.load_rgb(src)
        if img is None:
            raise ValueError(f"No se puede leer «{os.path.basename(src)}».")
        big = FX.upscale(img, float(factor), ai=ai)
        os.makedirs(folder, exist_ok=True)
        ok, buf = cv2.imencode(".png", cv2.cvtColor(np.asarray(big), cv2.COLOR_RGB2BGR))
        if not ok:
            raise ValueError("No se pudo guardar la ampliación.")
        buf.tofile(out)
        return out

    def done(path):
        v.fl_upscaling = False
        v.unsetCursor()
        if el.get("asset") in v.doc.get("assets", {}):
            FA.relink(v.doc, el["asset"], path)
        v.commit("Sustituir por la versión ampliada con IA")
        v.canvas.update()
        v.refresh_props()

    def fail(msg):
        v.fl_upscaling = False
        v.unsetCursor()
        refresh(v)
        QMessageBox.warning(v, "Ampliar con IA", msg)

    import flow as F
    v.fl_upscaling = True
    v.fl_ai.setEnabled(False)
    v.fl_ai.setText(f"Ampliando ×{factor}…")
    v.setCursor(Qt.BusyCursor)
    v.fl_task = F._Task(v, work, done, fail)


# ------------------------------------------------------------------ álbum con las fotos de la sesión

def _session(v) -> tuple[str, dict]:
    folder = ""
    try:
        folder = v.folder_fn() or ""
    except Exception:
        pass
    if not folder or not os.path.isdir(folder):
        return "", {}
    if getattr(v, "fl_stats_for", None) != folder:
        try:
            import workspaces.photo_sessions as PS
            v.fl_stats = PS.stats({"folder": folder})
        except Exception:
            v.fl_stats = {}
        v.fl_stats_for = folder
    return folder, v.fl_stats or {}


def fill_album(v) -> None:
    """«Rellenar el álbum»: las fotos elegidas en Fotos o, si no hay, las de la sesión abierta (que se leen)."""
    if not v.doc:
        return
    ids = [it.data(Qt.UserRole) for it in v.lib_list.selectedItems()]
    if any((v.lib.assets.get(i) or {}).get("kind") in ("photo", "image") for i in ids):
        return v.auto_layout()
    folder, _ = _session(v)
    if not folder:
        select_group(v, "photos")
        return QMessageBox.information(v, "Flow", "Abre una carpeta de sesión o elige las fotos en Fotos.")
    v.setCursor(Qt.WaitCursor)
    try:
        v.lib.scan_folder(folder)
    finally:
        v.unsetCursor()
    root = os.path.normcase(os.path.abspath(folder))
    recs = [r for r in v.lib.assets.values() if r.get("kind") in ("photo", "image")
            and os.path.normcase(os.path.abspath(r.get("path", ""))).startswith(root)]
    if not recs:
        return QMessageBox.information(v, "Flow", "Esa sesión aún no tiene fotos que maquetar.")
    v.refresh_library()
    import flow_story_ui as SU
    from PySide6.QtWidgets import QDialog
    dlg = SU.StoryDialog(v, recs)
    if dlg.exec() != QDialog.Accepted:
        return
    start = v.page
    v.setCursor(Qt.WaitCursor)
    try:
        info = dlg.run()
    finally:
        v.unsetCursor()
    v.commit("Rellenar el álbum")
    v.refresh_pages()
    v.set_page(info["pages"][0] if info["pages"] else start)
    QMessageBox.information(v, "Flow", SU.story_summary(info))


# ------------------------------------------------------------------ refresco

def _masters(v) -> None:
    g = v.fl_masters
    while g.count():
        w = g.takeAt(0).widget()
        if w:
            w.hide()
            w.setParent(None)
            w.deleteLater()
    if not v.doc:
        return
    cur = v.doc["pages"][v.page].get("master") if v.doc["pages"] else None
    ms = v.doc.get("masters") or []
    for n, m in enumerate(ms[:6]):
        b = QPushButton(f"{chr(65 + n)} · {m['name']}" if len(m["name"]) < 16 else m["name"][:18])
        b.setObjectName("flTile")
        b.setCheckable(True)
        b.setChecked(m["id"] == cur)
        b.setToolTip(f"Maestra «{m['name']}»: clic = la usa esta página (otra vez = ninguna)")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda *_, mid=m["id"]: _set_master(v, mid))
        g.addWidget(b, n // 2, n % 2)
    if not ms:
        b = _chip("Editar maestras…", v.edit_masters, "Lo de la maestra sale en todas sus páginas")
        g.addWidget(b, 0, 0, 1, 2)


def _set_master(v, mid: str) -> None:
    pg = v.doc["pages"][v.page]
    pg["master"] = None if pg.get("master") == mid else mid
    v.commit("Cambiar maestra")
    v.refresh_pages()


def refresh(v) -> None:
    doc = v.doc
    import flow_model as FM
    kind = FM.KINDS.get(doc.get("kind"), "") if doc else ""
    v.fl_kind.setText(kind.upper())
    v.fl_undo.setEnabled(bool(doc) and v.b_undo.isEnabled())
    n = len(doc["pages"]) if doc else 0
    v.fl_album_lbl.setText(f"{kind.upper() or 'DOCUMENTO'} · {n} PÁGINA{'S' if n != 1 else ''}")
    v.fl_l_sub.setText("")
    _masters(v)
    # píldora
    folder, st = _session(v)
    if folder:
        kept = st.get("kept") or st.get("analyzed") or st.get("photos") or 0
        v.fl_pill_info.setText(f"{kept} aprobadas · {n} páginas por orden del día")
    else:
        v.fl_pill_info.setText("elige las fotos en Fotos o abre una sesión")
    v.fl_pill_btn.setText("Rellenar el álbum" if doc and doc.get("kind") == FM.MULTIPAGE else "Maquetar con fotos")
    v.fl_pill.setVisible(bool(doc))
    v.fl_palette.setVisible(bool(doc))
    place(v)
    # derecha
    el = _selected_photo(v)
    sel = v._sel1() if doc else None
    if el:
        v.fl_r_title.setText("Foto · " + (os.path.splitext(el.get("name") or "")[0] or "sin nombre")[:22])
    elif sel:
        v.fl_r_title.setText({"text": "Texto", "shape": "Forma", "connector": "Conector", "group": "Grupo"}
                             .get(sel.get("type"), "Elemento"))
    elif v.canvas.sel:
        v.fl_r_title.setText(f"{len(v.canvas.sel)} elementos")
    else:
        v.fl_r_title.setText(f"Página {v.page + 1}" if doc else "Flow")
    v.fl_r_sub.setVisible(bool(el))
    v.fl_photo_box.setVisible(bool(el))
    v.fl_rule.setVisible(bool(el))
    if el:
        _checks(v, el)
        if not getattr(v, "fl_upscaling", False):
            v.fl_ai.setText("Sustituir por la versión ampliada con IA")
    _show_more(v, v.fl_more[el is not None])
    if getattr(v, "mc", None) is not None:
        v.mc.picked()
    elif not _pinned(v, "right"):
        toggle_right(v, bool(el or v.canvas.sel), remember=False)
    _print_info(v)


def _print_info(v) -> None:
    import production as PR
    doc = v.doc
    if not doc:
        for lb in v.fl_print.values():
            lb.setText("—")
        v.fl_warn.setText("")
        return
    prof = v._profile()
    name = prof.get("name", "Genérico")
    lb = v.fl_print["maker"]
    lb.setText(lb.fontMetrics().elidedText(name, Qt.ElideRight, 200))
    lb.setToolTip(name)
    try:
        mm = PR.spine_mm(prof, len(doc["pages"]))
        gsm = (prof.get("paper") or {}).get("gsm")
        v.fl_print["spine"].setText(f"{coma(mm):g} mm" + (f" · {coma(gsm):g} g" if gsm else ""))
    except Exception:
        v.fl_print["spine"].setText("sin el papel del fabricante")
    try:
        import flow_notify as FN
        import flow_share as SH
        shares = SH.shares(doc)
        unread = FN.unread_count(doc)
        total = sum(SH.summary(s).get("comments", 0) for s in shares)
        v.fl_print["review"].setText(f"{unread} sin leer" if unread else
                                     (f"{total} comentario{'s' if total != 1 else ''}" if shares else "sin compartir"))
    except Exception:
        v.fl_print["review"].setText("—")
    iss = getattr(v, "fl_issues", [])
    bad = [i for i in iss if i.get("level") in ("error", "warning")]
    v.fl_warn.setText(f"{len(bad)} aviso{'s' if len(bad) != 1 else ''} en el documento" if bad else "")


def _run_preflight(v) -> None:
    import production as PR
    if not v.doc:
        v.fl_issues = []
        return
    mc = getattr(v, "mc", None)
    try:
        v.fl_issues = PR.preflight(v.doc, v._profile(), v.cache, "pdf") if mc is None else v.print_issues()
    except Exception:
        v.fl_issues = []
    if mc is not None and mc.at == "check":
        mc.list_issues()
    refresh(v)


def _wire(v) -> None:
    v.fl_pf_timer = QTimer(v, singleShot=True, interval=700, timeout=lambda: _run_preflight(v))
    orig_props = v.refresh_props

    def refresh_props(*a, **k):
        r = orig_props(*a, **k)
        if hasattr(v, "fl_right"):
            refresh(v)
        return r
    v.refresh_props = refresh_props
    v.canvas.selection_changed.connect(lambda *_: refresh(v))   # el lienzo sigue llamando a la de flow.py
    orig_commit = v.commit

    def commit(*a, **k):
        r = orig_commit(*a, **k)
        v.fl_pf_timer.start()
        return r
    v.commit = commit
    v.canvas.changed.connect(lambda *_: v.fl_pf_timer.start())
    orig_load = v.load_doc

    def load_doc(*a, **k):
        r = orig_load(*a, **k)
        v.fl_issues = []
        v.fl_pf_timer.start()
        refresh(v)
        return r
    v.load_doc = load_doc
    orig_pages = v.refresh_pages

    def refresh_pages(*a, **k):
        r = orig_pages(*a, **k)
        refresh(v)
        return r
    v.refresh_pages = refresh_pages
    for name in ("undo", "redo"):
        orig = getattr(v, name)

        def wrapped(*a, _o=orig, **k):
            r = _o(*a, **k)
            v.fl_pf_timer.start()
            refresh(v)
            return r
        setattr(v, name, wrapped)


# ------------------------------------------------------------------ menús del Shell

def _short(tip: str) -> str:
    t = tip.split("(")[0].split("·")[0].split(":")[0].strip()
    return t or tip


def fill_photo_menu(v, menu, shell=None) -> list:
    """Menú Foto del Shell en Flow: lo de la barra de flow.py que no se ve, en su orden."""
    out = []
    skip = {v.b_undo, v.b_redo, v.name_edit, v.kind_lbl, v.state_lbl}
    view_m = None
    for w in v.fl_top_items:
        if w in skip or isinstance(w, QLabel):
            continue
        if isinstance(w, QPushButton) and w.isCheckable():
            if view_m is None:
                view_m = QMenu("Ver", menu)
                out.append(menu.addMenu(view_m))
            a = view_m.addAction(w.text(), lambda on, w=w: w.setChecked(on))
            a.setCheckable(True)
            a.setChecked(w.isChecked())
            a.setToolTip(w.toolTip())
            continue
        if isinstance(w, QPushButton) or hasattr(w, "click"):
            tip = w.toolTip() or ""
            text = w.text() if isinstance(w, QPushButton) and w.text() else _short(tip)
            if w is getattr(v, "fl_home_btn", None) or tip.startswith("Documentos"):
                text = "Documentos de Flow…"
            elif tip.startswith("Guardar"):
                text = "Guardar y versiones…  (Ctrl+S)"
            elif text in ("Exportar", "Preflight"):
                text += "…" + ("  (Ctrl+E)" if text == "Exportar" else "")
            elif text == "Presentar":
                text = "Presentar  (F5)"
            out.append(menu.addAction(w.icon(), text, w.click))
    out.append(menu.addAction("Presentar desde esta página  (Mayús+F5)", lambda: v.present(True)))
    out.append(menu.addSeparator())
    out.append(menu.addAction("Cambiar el nombre del documento…", lambda: rename(v)))
    for a in out:
        a.setEnabled(bool(v.doc) or a.text().startswith("Documentos"))
    return out


def rename(v) -> None:
    from PySide6.QtWidgets import QInputDialog
    if not v.doc:
        return
    import shell_rename as SRN
    if SRN.here(v, v.doc.get("name", ""), lambda n: (v.name_edit.setText(n), v._rename())):
        return
    name, ok = QInputDialog.getText(v, "Nombre del documento", "Nombre:", text=v.doc.get("name", ""))
    if ok and name.strip():
        v.name_edit.setText(name.strip())
        v._rename()


def fill_window_menu(v, menu) -> list:
    out = []
    a = menu.addAction("Panel de la izquierda", lambda: toggle_left(v))
    a.setCheckable(True)
    mc = getattr(v, "mc", None)
    a.setChecked(v.fl_left.isVisible() if mc is None else bool(mc.at))
    out.append(a)
    a = menu.addAction("Panel de la derecha", lambda: toggle_right(v))
    a.setCheckable(True)
    a.setChecked(v.fl_right.isVisible() if mc is None else mc.chosen.isVisible())
    out.append(a)
    out.append(menu.addSeparator())
    for key, name in GROUPS:
        b = menu.addAction(name, lambda key=key: select_group(v, key))
        b.setCheckable(True)
        b.setChecked(v.fl_group == key and (v.fl_left.isVisible() if mc is None else bool(mc.at)))
        out.append(b)
    return out
