"""Graphics con la distribución aprobada en el lienzo «PhootFlow · Estilo común por módulos» (GraphicsMezcla).

No reescribe `graphics.GraphicsView`: recoloca sus piezas y envuelve unos pocos métodos en la propia instancia.
- Arriba, a todo lo ancho, la barra de contexto (`TaskBar`) con lo rápido de lo elegido: TEXTO + fuente, − tamaño +,
  color, N K S, Izq./Centro/Der., Posición, Animar, Transparencia, Bloquear y el detalle en desplegables
  («Espaciado y lista ▾», «Efectos ▾» con los efectos y los colores de la marca).
- Izquierda: carril de 76 px (Plantillas, Elementos, Texto, Fotos, Subidos, Marca, Estilos) y su panel de 290 px con
  Fijar y plegar; se pliega al tocar el fondo del lienzo (si no está fijado) y con Tab.
- Centro: el lienzo de páginas seguidas con «Duplicar · Añadir · Borrar» sobre la página activa, una pista abajo y
  la barra inferior: Notas, Duración, Páginas i / n, zoom, Cuadrícula, Redimensionar y Vista previa ▶.
- La barra de arriba de graphics.py (Inicio, Archivo, nombre, Exportar…) y su menú van al menú Foto del Shell;
  Propiedades y Capas (a la derecha, ocultas) y la vista avanzada, a Ventana.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPointF, QSettings, QSize, Qt, QTimer
from PySide6.QtWidgets import (QFontComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPlainTextEdit, QPushButton, QSizePolicy, QSlider, QToolButton, QVBoxLayout, QWidget,
                               QWidgetAction, QButtonGroup, QGridLayout)

import graphics_fit as GFIT
import graphics_engine as G
import menu_place as MP
import theme as T

VIOLET = T.VIOLET_LIGHT

RAIL = [("templates", "Plantillas", '<rect x="3" y="3" width="8" height="8"/><rect x="13" y="3" width="8" height="5"/>'
         '<rect x="13" y="10" width="8" height="11"/><rect x="3" y="13" width="8" height="8"/>'),
        ("elements", "Elementos", '<circle cx="8" cy="8" r="5"/><path d="M13 21l4-8 4 8z"/><rect x="3" y="15" width="6" '
         'height="6"/>'),
        ("text", "Texto", '<path d="M5 5h14M12 5v14M9 19h6"/>'),
        ("photos", "Fotos", '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="2"/>'
         '<path d="m21 17-5-5-9 7"/>'),
        ("uploads", "Subidos", '<path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 20h16"/>'),
        ("brand", "Marca", '<path d="M12 3 3 8l9 5 9-5z"/><path d="m3 13 9 5 9-5"/>'),
        ("styles", "Estilos", '<circle cx="12" cy="12" r="9"/><path d="M12 3v18M3 12h18"/>')]
TITLES = {k: n for k, n, _ in RAIL} | {"tools": "Herramientas", "mine": "Mis diseños", "sizes": "Tamaños"}
# páginas de `view.tabs`: las 7 de graphics.py (0 Diseño, 1 Elementos, 2 Fotos, 3 Herramientas, 4 Míos, 5 Marca,
# 6 Texto) y las de aquí detrás
OLD_KEY = {0: "templates", 1: "elements", 2: "photos", 3: "tools", 4: "mine", 5: "brand", 6: "text"}
TPL_FIRST = ("Bodas", "Comunión y bautizo", "Deporte")   # chips a la vista; el resto, en «Más ▾»
FX_QUICK = ("none", "shadow", "lift", "outline", "neon")   # + «Curvo» (texto en arco)
KIND = {"text": "Texto", "image": "Foto", "shape": "Forma", "vector": "Vector", "qr": "Código QR", "group": "Grupo"}

QSS = f"""
QFrame#gCtx {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QFrame#gCtx QPushButton, QFrame#gCtx QToolButton {{ height: 28px; min-height: 28px; padding: 0 11px;
    border-radius: 7px; border: 1px solid {T.EDGE}; background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QFrame#gCtx QPushButton:hover, QFrame#gCtx QToolButton:hover {{ color: {T.TEXT_STRONG}; border-color: {T.EDGE_HOVER}; }}
QFrame#gCtx QPushButton:checked {{ border-color: {VIOLET}; color: {T.TEXT_STRONG}; background: {T.SURFACE_3}; }}
QFrame#gCtx QPushButton#glOn {{ border-color: {VIOLET}; color: {T.TEXT_STRONG}; }}
QFrame#gCtx QToolButton::menu-indicator {{ image: none; }}
QFrame#gCtx QFontComboBox, QFrame#gCtx QLineEdit#glSize {{ height: 28px; min-height: 28px; border-radius: 7px;
    border: 1px solid {T.EDGE}; background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; font-size: 12.5px; padding: 0 8px; }}
QFrame#glSeg {{ border: 1px solid {T.EDGE}; border-radius: 8px; background: transparent; }}
QFrame#gCtx QFrame#glSeg QPushButton {{ height: 24px; min-height: 24px; padding: 0 8px; border: 0; border-radius: 5px;
    background: transparent; color: {T.MUTED}; font-size: 11.5px; }}
QFrame#gCtx QFrame#glSeg QPushButton:checked {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
QLabel#glLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QFrame#glRail {{ background: {T.SURFACE}; border-right: 1px solid {T.LINE}; }}
QToolButton#glRailBtn {{ border: 0; border-radius: 9px; background: transparent; color: {T.MUTED}; font-size: 10.5px; }}
QToolButton#glRailBtn:hover {{ color: {T.TEXT_STRONG}; }}
QToolButton#glRailBtn:checked {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
QFrame#gFlyout {{ background: {T.SURFACE}; border-right: 1px solid {T.LINE}; }}
QLabel#glTitle {{ color: {T.TEXT_STRONG}; font-size: 15px; font-weight: 600; }}
QPushButton#glPin, QPushButton#glFold {{ height: 26px; min-height: 26px; border-radius: 6px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.ICON}; font-size: 11px; padding: 0 8px; }}
QPushButton#glFold {{ width: 26px; min-width: 26px; max-width: 26px; padding: 0; font-size: 13px; }}
QPushButton#glPin:checked {{ border-color: {VIOLET}; color: {T.TEXT_STRONG}; }}
QLineEdit#glSearch {{ height: 36px; min-height: 36px; border-radius: 9px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.TEXT}; font-size: 12.5px; padding: 0 12px; }}
QPushButton#glChip {{ height: 28px; min-height: 28px; padding: 0 6px; border-radius: 7px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#glChip:hover {{ color: {T.TEXT_STRONG}; border-color: {T.EDGE_HOVER}; }}
QPushButton#glChip:checked {{ border-color: {VIOLET}; color: {T.TEXT_STRONG}; }}
QToolButton#glMore {{ height: 28px; min-height: 28px; padding: 0 6px; border-radius: 7px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QToolButton#glMore:checked {{ border-color: {VIOLET}; color: {T.TEXT_STRONG}; }}
QToolButton#glMore::menu-indicator {{ image: none; }}
QLabel#glRowHead {{ color: {T.TEXT_STRONG}; font-size: 12px; font-weight: 600; }}
QPushButton#glLink {{ border: 0; background: transparent; color: {VIOLET}; font-size: 12px; padding: 0; }}
QPushButton#glLink:hover {{ color: {T.TEXT_STRONG}; }}
QFrame#glBottom {{ background: {T.SURFACE}; border-top: 1px solid {T.LINE}; }}
QFrame#glBottom QLabel {{ color: {T.MUTED}; font-size: 12px; }}
QPushButton#glFlat {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 12px; padding: 0 2px; }}
QPushButton#glFlat:hover {{ color: {T.TEXT_STRONG}; }}
QPushButton#glFlat:checked {{ color: {T.TEXT_STRONG}; }}
QFrame#glBottom QPushButton#glChip, QFrame#glBottom QToolButton {{ height: 28px; min-height: 28px; padding: 0 11px;
    border-radius: 7px; border: 1px solid {T.EDGE}; background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QFrame#glBottom QToolButton::menu-indicator {{ image: none; }}
QSlider#glZoom::groove:horizontal {{ height: 4px; border-radius: 2px; background: {T.EDGE}; }}
QSlider#glZoom::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {VIOLET}; }}
QSlider#glZoom::handle:horizontal {{ width: 10px; height: 10px; margin: -3px 0; border-radius: 5px; background: {T.TEXT_STRONG}; }}
QFrame#glPageBar {{ background: transparent; }}
QFrame#glPageBar QLabel {{ color: {T.MUTED}; font-size: 12px; }}
QLabel#glHint {{ color: {T.TEXT_SOFT}; font-size: 12px; background: {T.CHROME}; padding: 7px 12px; border-radius: 15px; }}
QFrame#glPop {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QFrame#glPop QPushButton#glFx {{ height: 48px; min-height: 48px; border-radius: 10px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QFrame#glPop QPushButton#glFx:checked {{ border-color: {VIOLET}; background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
QFrame#glPop QPushButton#glFx:hover {{ color: {T.TEXT_STRONG}; }}
QFrame#glPop QLabel {{ color: {T.TEXT_SOFT}; font-size: 12px; }}
QFrame#glPop QSlider::groove:horizontal {{ height: 30px; border-radius: 7px; background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; }}
QFrame#glPop QSlider::sub-page:horizontal {{ border-radius: 7px; background: {VIOLET}; }}
QFrame#glPop QSlider::handle:horizontal {{ width: 2px; background: {VIOLET}; }}
"""


# ------------------------------------------------------------------ piezas pequeñas

def _chip(text, fn=None, tip="", name="glChip", checkable=False) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    b.setCheckable(checkable)
    if tip:
        b.setToolTip(tip)
    if fn:
        b.clicked.connect(lambda *_: fn())
    return b


def _label(text, name="glLbl") -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    return lb


@T.picture
def _svg_icon(body: str, size: int = 20, color: str = ""):
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    from PySide6.QtSvg import QSvgRenderer
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="%s" stroke-width="1.8" '
           'stroke-linecap="round" stroke-linejoin="round">%s</svg>') % (color or T.TEXT, body)
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def _sep() -> QFrame:
    f = QFrame()
    f.setFixedSize(1, 22)
    f.setStyleSheet(f"background: {T.LINE};")
    return f


def _settings() -> QSettings:
    return QSettings("PhootFlow", "Graphics")


def _take(lay, w) -> QWidget:
    lay.removeWidget(w)
    return w


# ------------------------------------------------------------------ instalación

def install(view, shell=None) -> None:
    v = view
    if hasattr(v, "gl_left"):
        return
    v.gl_shell = shell
    v.setStyleSheet(v.styleSheet() + QSS)
    ev = v.editor.layout()
    v.gl_menubar = ev.itemAt(0).widget()
    v.gl_top = ev.itemAt(1).widget()
    h = ev.itemAt(2).layout()
    status = ev.itemAt(4).widget()
    for w in (v.gl_menubar, v.gl_top, status):
        w.hide()
    v.gl_resize_menu = next((b.menu() for b in v.gl_top.findChildren(QToolButton) if b.text() == "Redimensionar"),
                            None)
    # barra de contexto a todo lo ancho, encima del carril
    mid = h.itemAt(3).layout()
    ev.insertWidget(2, _take(mid, v.taskbar))
    v.taskbar.setStyleSheet("")
    v.taskbar.update_for = lambda sel, tb=v.taskbar: build_ctx(v, tb, sel)
    # carril nuevo y panel izquierdo
    h.itemAt(0).widget().hide()
    h.insertWidget(0, GFIT.vscroll(_build_rail(v)))   # el carril se desplaza en pantallas bajas
    _build_left(v)
    # derecha: Propiedades y Capas, ocultas (Ventana)
    v.gl_right = h.itemAt(5).widget()
    v.gl_right.setProperty("assistantAvoid", True)   # la mascota se aparta a su izquierda
    # abajo: tira de páginas solo al pedirla y la barra inferior
    v.gl_pagebar = v.page_strip.parentWidget()                                # con «+ Añadir una página»
    mid.addWidget(_build_bottom(v))
    _build_floating(v)
    _wire(v)
    import references_hook as RH
    RH.attach(v, h, "graphics", RH.session_folder(v, shell), "set_folder")   # Referencias, a la derecha, plegado
    v.refs.calcoRequested.connect(lambda path, rid: v.set_calco(path, rid))
    s = _settings()
    toggle_right(v, s.value("layout/right_open", False, type=bool), remember=False)
    show_pages(v, False)
    select(v, s.value("layout/panel", "templates") or "templates", open_=s.value("layout/left_open", True, type=bool))
    v.taskbar.update_for(v.selected() if hasattr(v, "selected") else [])
    refresh(v)


def _build_rail(v) -> QFrame:
    w = QFrame()
    w.setObjectName("glRail")
    w.setFixedWidth(76)
    lay = QVBoxLayout(w)
    lay.setContentsMargins(6, 8, 6, 8)
    lay.setSpacing(4)
    v.gl_rail = {}
    for key, name, body in RAIL:
        b = QToolButton()
        b.setObjectName("glRailBtn")
        b.setText(name)
        b.setIcon(_svg_icon(body, 20))
        b.setIconSize(QSize(20, 20))
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setCheckable(True)
        b.setFixedSize(64, 58)
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip(name)
        b.clicked.connect(lambda _=False, k=key: toggle_panel(v, k))
        lay.addWidget(b, 0, Qt.AlignHCenter)
        v.gl_rail[key] = b
    lay.addStretch(1)
    return w


def _build_left(v) -> None:
    fly = v.flyout
    v.gl_left = fly
    fly.setFixedWidth(290)
    fv = fly.layout()
    fv.setContentsMargins(14, 14, 14, 10)
    fv.setSpacing(10)
    head = QHBoxLayout()
    head.setSpacing(4)
    v.gl_title = _label("Plantillas", "glTitle")
    head.addWidget(v.gl_title)
    head.addStretch(1)
    pin = _chip("Fijar", tip="Fijado, el panel no se pliega al tocar el fondo del lienzo", name="glPin",
                checkable=True)
    pin.setChecked(_settings().value("layout/pin_left", False, type=bool))
    pin.toggled.connect(lambda on: _settings().setValue("layout/pin_left", on))
    v.gl_pin = pin
    fold = _chip("‹", lambda: toggle_left(v, False), "Plegar el panel (Tab)", "glFold")
    head.addWidget(pin)
    head.addWidget(fold)
    fv.insertLayout(0, head)
    tabs = v.tabs
    v.gl_index = {OLD_KEY[i]: i for i in OLD_KEY}
    v.gl_index["sizes"] = 0
    # Plantillas: buscar, grupos, «Con las fotos de la sesión» y las plantillas en dos columnas
    tp = QWidget()
    tv = QVBoxLayout(tp)
    tv.setContentsMargins(0, 0, 0, 0)
    tv.setSpacing(10)
    q = QLineEdit()
    q.setObjectName("glSearch")
    q.setPlaceholderText("Buscar plantillas")
    q.setClearButtonEnabled(True)
    q.textChanged.connect(lambda *_: _filter_templates(v))
    v.gl_tpl_search = q
    tv.addWidget(q)
    import graphics_templates as GT
    import ui as U
    chips = QWidget()
    fl = U.FlowLayout(chips, 6)
    v.gl_tpl_group = QButtonGroup(chips)
    v.gl_tpl_group.setExclusive(True)
    first = [g for g in TPL_FIRST if g in GT.GROUPS] or list(GT.GROUPS)[:4]
    for g in first:
        b = _chip(g.split(" y ")[0], checkable=True)
        b.setProperty("group", g)
        b.setToolTip(g)
        v.gl_tpl_group.addButton(b)
        fl.addWidget(b)
    more = QToolButton()
    more.setObjectName("glMore")
    more.setText("Más ▾")
    more.setCheckable(True)
    more.setCursor(Qt.PointingHandCursor)
    more.setPopupMode(QToolButton.InstantPopup)
    mm = QMenu(more)
    for g in ["Todas"] + [g for g in GT.GROUPS if g not in first]:
        mm.addAction(g, lambda g=g: _tpl_group(v, g))
    more.setMenu(mm)
    v.gl_tpl_more = more
    fl.addWidget(more)
    v.gl_tpl_group.buttonClicked.connect(lambda b: _tpl_group(v, b.property("group")))
    v.gl_tpl_cur = "Todas"
    tv.addWidget(chips)
    row = QHBoxLayout()                                 # las del catálogo, por oficio y uso (y las tuyas)
    row.addWidget(_label("Catálogo por oficio y uso", "glRowHead"))
    row.addStretch(1)
    v.gl_catalog_btn = _chip("Ver", lambda: __import__("graphics_mytemplates_ui").open_library(v),
                             "Deporte, celebraciones, currículums, facturas, cartas… y tus plantillas", "glLink")
    row.addWidget(v.gl_catalog_btn)
    tv.addLayout(row)
    row = QHBoxLayout()
    row.addWidget(_label("Con las fotos de la sesión", "glRowHead"))
    row.addStretch(1)
    v.gl_session_btn = _chip("Ver", v.open_session_designer, "Carrusel, álbum o plantillas ya rellenas con las "
                             "mejores fotos de la sesión", "glLink")
    row.addWidget(v.gl_session_btn)
    tv.addLayout(row)
    tpl = v.templates
    tpl.parentWidget().layout().removeWidget(tpl)
    tpl.setIconSize(QSize(108, 108))
    tpl.setGridSize(QSize(118, 142))
    tpl.setFrameShape(QFrame.NoFrame)
    tpl.setStyleSheet("QListWidget { background: transparent; }")
    tv.addWidget(tpl, 1)
    v.gl_new_size = _chip("Nuevo diseño con otro tamaño…", v.open_create_dialog)
    tv.addWidget(v.gl_new_size)
    v.gl_index["templates"] = tabs.addTab(tp, "Plantillas")
    # Fotos y Subidos: lo que había en la pestaña Fotos, en dos
    ph = tabs.widget(2).layout()
    items = [ph.itemAt(i).widget() for i in range(ph.count())]
    up_btn, _up_lbl, uploads, _ph_lbl, info, photos = items[:6]
    pp = QWidget()
    pv = QVBoxLayout(pp)
    pv.setContentsMargins(0, 0, 0, 0)
    pv.setSpacing(8)
    for w in (info, photos):
        pv.addWidget(_take(ph, w), 1 if w is photos else 0)
    photos.setIconSize(QSize(108, 108))
    photos.setGridSize(QSize(124, 120))
    v.gl_index["photos"] = tabs.addTab(pp, "Fotos")
    upw = QWidget()
    uv = QVBoxLayout(upw)
    uv.setContentsMargins(0, 0, 0, 0)
    uv.setSpacing(8)
    for w in (up_btn, uploads):
        uv.addWidget(_take(ph, w), 1 if w is uploads else 0)
    uploads.setIconSize(QSize(100, 100))
    uploads.setGridSize(QSize(124, 108))
    v.gl_index["uploads"] = tabs.addTab(upw, "Subidos")
    # Estilos: paletas y fuentes del diseño + diseñar con las fotos de la sesión
    dz = tabs.widget(0).layout()
    sw = QWidget()
    sv = QVBoxLayout(sw)
    sv.setContentsMargins(0, 0, 0, 0)
    sv.setSpacing(10)
    sv.addWidget(_take(dz, v.styles))
    sess = dz.itemAt(0).widget()   # «Diseñar con las fotos de la sesión…»
    if isinstance(sess, QPushButton):
        sv.addWidget(_take(dz, sess))
    sv.addStretch(1)
    v.gl_index["styles"] = tabs.addTab(sw, "Estilos")


def _tpl_group(v, group: str) -> None:
    """Grupo de plantillas: el mismo chip otra vez vuelve a «Todas»; los del menú «Más ▾» lo marcan a él."""
    if group == getattr(v, "gl_tpl_cur", "Todas") or group == "Todas":
        group = "Todas"
    v.gl_tpl_cur = group
    v.gl_tpl_group.setExclusive(False)
    for b in v.gl_tpl_group.buttons():
        b.setChecked(b.property("group") == group)
    v.gl_tpl_group.setExclusive(True)
    in_chips = any(b.property("group") == group for b in v.gl_tpl_group.buttons())
    v.gl_tpl_more.setChecked(group != "Todas" and not in_chips)
    v.gl_tpl_more.setText("Más ▾" if in_chips or group == "Todas" else group + " ▾")
    _filter_templates(v)


def _filter_templates(v) -> None:
    group = getattr(v, "gl_tpl_cur", "Todas")
    import graphics_home as GH
    f = GH.fold(v.gl_tpl_search.text().strip())
    for i in range(v.templates.count()):
        it = v.templates.item(i)
        name = it.data(Qt.UserRole) or ""
        ok = group == "Todas" or G.TEMPLATE_GROUP.get(name) == group
        if ok and f:
            ok = f in GH.fold(name + " " + G.TEMPLATE_GROUP.get(name, ""))
        it.setHidden(not ok)


def _build_bottom(v) -> QFrame:
    w = QFrame()
    w.setObjectName("glBottom")
    w.setFixedHeight(40)
    lay = QHBoxLayout(w)
    lay.setContentsMargins(14, 0, 14, 0)
    lay.setSpacing(12)
    v.gl_notes = _chip("Notas", lambda: notes_popup(v), "Notas de esta página (solo para ti; no se exportan)",
                       "glFlat")
    v.gl_dur = _chip("Duración 5 s", lambda: dur_popup(v), "Cuánto dura esta página en el vídeo y la vista previa",
                     "glFlat")
    lay.addWidget(v.gl_notes)
    lay.addWidget(v.gl_dur)
    lay.addStretch(1)
    v.gl_pages = _chip("Páginas 1 / 1", lambda: show_pages(v), "Enseña u oculta la tira de páginas (arrastra para "
                       "ordenarlas)", "glFlat", checkable=True)
    lay.addWidget(v.gl_pages)
    zs = v.zoom_slider
    zs.parentWidget().layout().removeWidget(zs)
    zs.setObjectName("glZoom")
    zs.setFixedWidth(110)
    lay.addWidget(zs)
    v.gl_zoom = QLabel("100 %")
    lay.addWidget(v.gl_zoom)
    lay.addWidget(_chip("Cuadrícula", v.show_page_grid, "Todas las páginas, para ordenarlas arrastrando "
                        "(Ctrl+Mayús+P)", "glFlat"))
    rs = QToolButton()
    rs.setText("Redimensionar")
    rs.setCursor(Qt.PointingHandCursor)
    rs.setToolTip("Cambia el tamaño del diseño escalando su contenido, o haz una copia con otro tamaño")
    rs.setPopupMode(QToolButton.InstantPopup)
    if v.gl_resize_menu is not None:
        rs.setMenu(v.gl_resize_menu)
    lay.addWidget(rs)
    lay.addWidget(_chip("Vista previa ▶", v.preview_animation, "Vista previa de la animación (todas las páginas)"))
    v.gl_bottom = w
    return w


class _CanvasFilter(QObject):
    """Tocar el fondo del lienzo pliega el panel izquierdo (si no está fijado); Tab lo enseña u oculta; al moverse
    el lienzo, «Duplicar · Añadir · Borrar» sigue a la página activa."""

    def __init__(self, v):
        super().__init__(v)
        self.v = v

    def eventFilter(self, obj, e):
        t = e.type()
        v = self.v
        if t == QEvent.MouseButtonPress:
            QTimer.singleShot(0, v, lambda: _background_click(v))
            v.gl_hint.hide()
        elif t == QEvent.KeyPress and e.key() == Qt.Key_Tab and not e.modifiers():
            toggle_left(v)
            return True
        elif t in (QEvent.Resize, QEvent.Paint):
            QTimer.singleShot(0, v, lambda: place(v))
        return False


def _background_click(v) -> None:
    if not v.canvas.sc.selectedItems() and not v.gl_pin.isChecked():
        toggle_left(v, False, remember=False)


def _build_floating(v) -> None:
    vp = v.canvas.viewport()
    bar = QFrame(vp)
    bar.setObjectName("glPageBar")
    hl = QHBoxLayout(bar)
    hl.setContentsMargins(0, 0, 0, 0)
    hl.setSpacing(4)
    for txt, op, tip in (("Duplicar", "dup", "Duplicar esta página"), ("·", None, ""),
                         ("Añadir", "add", "Página nueva en blanco detrás de esta"), ("·", None, ""),
                         ("Borrar", "del", "Eliminar esta página")):
        if op is None:
            hl.addWidget(QLabel(txt))
        else:
            hl.addWidget(_chip(txt, lambda op=op: v.page_op(op), tip, "glFlat"))
    v.gl_pagebtns = bar
    hint = QLabel("El detalle se abre desde la barra (▾) · el panel izquierdo se pliega al tocar el fondo · "
                  "Tab = ocultarlo", vp)
    hint.setObjectName("glHint")
    hint.adjustSize()
    hint.setVisible(not _settings().value("layout/hint_seen", False, type=bool))
    v.gl_hint = hint
    f = _CanvasFilter(v)
    v.gl_filter = f
    vp.installEventFilter(f)
    v.canvas.installEventFilter(f)
    for sb in (v.canvas.horizontalScrollBar(), v.canvas.verticalScrollBar()):
        sb.valueChanged.connect(lambda *_: place(v))


def place(v) -> None:
    """Sitúa lo que flota sobre el lienzo: los botones de página arriba a la derecha de la activa y la pista abajo."""
    vp = v.canvas.viewport()
    try:
        r = v.canvas.page()
    except Exception:
        return
    tr = v.canvas.mapFromScene(QPointF(r.right(), r.top()))
    bar = v.gl_pagebtns
    bar.adjustSize()
    x = min(vp.width() - bar.width() - 8, tr.x() - bar.width())
    bar.move(max(8, x), max(4, tr.y() - bar.height() - 6))
    bar.setVisible(tr.y() - bar.height() - 6 > -bar.height() and len(v.d.get("pages", [])) > 0)
    h = v.gl_hint
    if h.isVisible():
        h.adjustSize()
        h.move((vp.width() - h.width()) // 2, vp.height() - h.height() - 14)


# ------------------------------------------------------------------ panel izquierdo

def select(v, key: str, open_: bool = True) -> None:
    key = key if key in v.gl_index else "templates"
    if v.root_stack.currentWidget() is not v.editor:
        v.root_stack.setCurrentWidget(v.editor)
    v.tabs.setCurrentIndex(v.gl_index[key])
    v.gl_title.setText(TITLES.get(key, ""))
    v.gl_key = key
    for k, b in v.gl_rail.items():
        b.setChecked(k == key and open_)
    if key in v.gl_rail:
        _settings().setValue("layout/panel", key)
    toggle_left(v, open_, remember=False)
    if key == "photos" and hasattr(v, "photos"):
        v.gl_session_btn.setText(f"Ver {v.photos.count()}" if v.photos.count() else "Ver")


def toggle_panel(v, key: str) -> None:
    if v.gl_left.isVisibleTo(v) and getattr(v, "gl_key", "") == key:
        toggle_left(v, False)
    else:
        select(v, key)
        _settings().setValue("layout/left_open", True)


def toggle_left(v, on: bool | None = None, remember: bool = True) -> None:
    on = (not v.gl_left.isVisibleTo(v)) if on is None else bool(on)
    v.gl_left.setVisible(on)
    key = getattr(v, "gl_key", "")
    for k, b in v.gl_rail.items():
        b.setChecked(on and k == key)
    if remember:
        _settings().setValue("layout/left_open", on)
    QTimer.singleShot(0, v, lambda: place(v))


def toggle_right(v, on: bool | None = None, remember: bool = True) -> None:
    on = (not v.gl_right.isVisibleTo(v)) if on is None else bool(on)
    v.gl_right.setVisible(on)
    if remember:
        _settings().setValue("layout/right_open", on)


def show_pages(v, on: bool | None = None) -> None:
    on = (not v.page_strip.isVisibleTo(v)) if on is None else bool(on)
    v.page_strip.setVisible(on)
    v.gl_pagebar.setVisible(on)
    v.gl_pages.setChecked(on)
    QTimer.singleShot(0, v.canvas, v.canvas.fit)


# ------------------------------------------------------------------ barra de contexto

def _seg(items, cur, fn) -> QFrame:
    f = QFrame()
    f.setObjectName("glSeg")
    hl = QHBoxLayout(f)
    hl.setContentsMargins(2, 2, 2, 2)
    hl.setSpacing(2)
    grp = QButtonGroup(f)
    for key, txt, tip in items:
        b = QPushButton(txt)
        b.setCheckable(True)
        b.setChecked(key == cur)
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip(tip)
        b.clicked.connect(lambda _=False, k=key: fn(k))
        grp.addButton(b)
        hl.addWidget(b)
    return f


def _menu_btn(tb, txt, tip="") -> QMenu:
    b = QToolButton()
    b.setText(txt)
    b.setToolTip(tip)
    b.setPopupMode(QToolButton.InstantPopup)
    b.setCursor(Qt.PointingHandCursor)
    m = QMenu(b)
    b.setMenu(m)
    tb.h.addWidget(b)
    return m


def _popup_btn(tb, txt, build, tip="", on=False) -> QToolButton:
    """Botón con «▾» que abre un panel flotante (`build(QVBoxLayout, menú)` lo rellena)."""
    b = QToolButton()
    b.setText(txt)
    b.setToolTip(tip)
    b.setPopupMode(QToolButton.InstantPopup)
    b.setCursor(Qt.PointingHandCursor)
    if on:
        b.setStyleSheet(f"border-color: {VIOLET}; color: {T.TEXT_STRONG};")
    m = QMenu(b)
    m.setStyleSheet("QMenu { background: transparent; border: 0; padding: 0; }")
    wa = QWidgetAction(m)
    box = QFrame()
    box.setObjectName("glPop")
    box.setStyleSheet(QSS)
    box.setFixedWidth(300)
    lay = QVBoxLayout(box)
    lay.setContentsMargins(14, 14, 14, 14)
    lay.setSpacing(10)
    build(lay, m)   # la barra se rehace con cada selección: se rellena ya (el menú toma el tamaño al añadirlo)
    box.adjustSize()
    wa.setDefaultWidget(box)
    m.addAction(wa)
    b.setMenu(m)
    tb.h.addWidget(b)
    return b


def _bar(label: str, lo: float, hi: float, val: float, fmt, fn) -> QWidget:
    """Regulador ancho de la maqueta: nombre a la izquierda y valor a la derecha, sobre la barra."""
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(0, 0, 0, 0)
    s = QSlider(Qt.Horizontal)
    s.setFixedHeight(32)
    s.setRange(0, 1000)
    s.setValue(int(round((val - lo) / (hi - lo) * 1000)))
    name, num = QLabel(label), QLabel(fmt(val))
    for lb in (name, num):
        lb.setAttribute(Qt.WA_TransparentForMouseEvents)
    name.setContentsMargins(10, 0, 0, 0)
    num.setContentsMargins(0, 0, 10, 0)
    g.addWidget(s, 0, 0)
    g.addWidget(name, 0, 0, Qt.AlignLeft | Qt.AlignVCenter)
    g.addWidget(num, 0, 0, Qt.AlignRight | Qt.AlignVCenter)

    def moved(x):
        val_ = lo + (hi - lo) * x / 1000
        num.setText(fmt(val_))
        fn(val_)
    s.valueChanged.connect(moved)
    return w


def build_ctx(v, tb, sel) -> None:
    """La barra de contexto de la maqueta (sustituye a `TaskBar.update_for`)."""
    tb._clear()
    tb.sel = sel
    o = v
    from graphics_color import ColorButton
    types = {e["type"] for e in sel}
    kind = "Página" if not sel else ("Varios" if len(sel) > 1 and len(types) > 1 else KIND.get(sel[0]["type"], "Objeto"))
    tb.h.addWidget(_label(kind.upper()))
    tb.h.addSpacing(4)
    if not sel:
        cb = ColorButton(o.d.get("bg", "#FFFFFF"), False, o.design_colors)
        cb.setToolTip("Color de fondo de la página")
        cb.setFixedSize(110, 28)
        cb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        cb.changed.connect(lambda c: (o.d.__setitem__("bg", c), o.canvas.resetCachedContent(),
                                      o.canvas.viewport().update(), o.commit(coalesce="bg")))
        tb.h.addWidget(cb)
        tb._b("Estilos", lambda: select(v, "styles"), "Otras paletas y fuentes para este diseño")
        tb._b("Diseñar con mis fotos", o.open_session_designer)
        tb.h.addStretch(1)
        return
    one = sel[0]
    if types == {"text"}:
        fc = QFontComboBox()
        fc.setCurrentFont(G.text_font(one))
        fc.setFixedWidth(160)
        fc.currentFontChanged.connect(lambda f: tb._apply("font", f.family()))
        tb.h.addWidget(fc)
        tb._b("−", lambda: o.text_size(1 / 1.1), "Letra más pequeña (Ctrl+<)")
        # un QLineEdit y no un QDoubleSpinBox sin flechas: con el tema de la vista, su campo queda de 1 px
        from PySide6.QtGui import QDoubleValidator
        sz = QLineEdit(f"{o._font_pt(one['size']):.0f}")
        sz.setObjectName("glSize")
        sz.setValidator(QDoubleValidator(1, 2000, 1, sz))
        sz.setFixedWidth(48)
        sz.setAlignment(Qt.AlignCenter)
        sz.setToolTip("Tamaño de la letra" + (" (pt)" if o._mm() else ""))

        def set_size():
            try:
                val = float(sz.text().replace(",", "."))
            except ValueError:
                return
            for e in sel:
                o.set_prop(e, "size", o._font_px(val))
        sz.editingFinished.connect(set_size)
        tb.h.addWidget(sz)
        tb._b("+", lambda: o.text_size(1.1), "Letra más grande (Ctrl+>)")
        cb = ColorButton(one.get("color", "#000000"), False, o.design_colors)
        cb.setToolTip("Color del texto")
        cb.setFixedSize(92, 28)
        cb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        cb.changed.connect(lambda c: tb._apply("color", c))
        tb.h.addWidget(cb)
        for key, txt, prop, tip in (("b", "N", "bold", "Negrita (Ctrl+B)"), ("i", "K", "italic", "Cursiva (Ctrl+I)"),
                                    ("u", "S", None, "Subrayado (Ctrl+U)")):
            on = all(e.get(prop) for e in sel) if prop else all(all(r.get("u") for r in G.text_runs(e)) for e in sel)
            b = tb._b(txt, lambda key=key: o.text_style(key), tip, on)
            b.setFixedWidth(32)
            f = b.font()
            f.setBold(key == "b")
            f.setItalic(key == "i")
            f.setUnderline(key == "u")
            b.setFont(f)
        tb.h.addWidget(_seg((("left", "Izq.", "Alinear a la izquierda"), ("center", "Centro", "Centrar"),
                             ("right", "Der.", "Alinear a la derecha")), one.get("align", "center"),
                            lambda k: tb._apply("align", k)))
    elif types == {"image"} and len(sel) == 1:
        if one.get("path"):
            tb._b("Recortar", lambda: o.start_crop(one), "También con doble clic en la foto")
            tb._b("Editar foto", lambda: o.scroll_props_to("Editar foto"), "Brillo, contraste, color, viñeta")
            fl = _menu_btn(tb, "Voltear ▾")
            fl.addAction("En horizontal").triggered.connect(lambda: o.set_prop(one, "flip_x", not one.get("flip_x")))
            fl.addAction("En vertical").triggered.connect(lambda: o.set_prop(one, "flip_y", not one.get("flip_y")))
            tb.h.addWidget(_sep())
            tb._b("Quitar fondo", o.remove_bg)
            tb._b("Vectorizar", o.vectorize)
            tb._b("Ampliar IA", o.upscale_image)
            if one.get("cuts"):
                tb._b("Quitar recortes", o.uncut)
        else:
            tb._b("Elegir foto…", lambda: o.change_photo(one), "O arrastra una foto encima del hueco")
    elif types == {"shape"} and len(sel) == 1:
        if one.get("shape") != "line":
            cb = ColorButton(one.get("fill", "#000000"), True, o.design_colors)
            cb.setToolTip("Relleno")
            cb.setFixedSize(92, 28)
            cb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            cb.changed.connect(lambda c: (one.pop("grad", None), tb._apply("fill", c)))
            tb.h.addWidget(cb)
        sc = ColorButton(one.get("stroke", "#000000"), False, o.design_colors)
        sc.setToolTip("Contorno")
        sc.setFixedSize(92, 28)
        sc.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        sc.changed.connect(lambda c: tb._apply("stroke", c))
        tb.h.addWidget(sc)
        tb._b("Cromo, fuego…", o.fx_effect)
    elif types == {"vector"} and len(sel) == 1:
        if one.get("paths"):
            cb = ColorButton(one["paths"][-1].get("fill", "#000000"), True, o.design_colors)
            cb.setToolTip("Color")
            cb.setFixedSize(92, 28)
            cb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            cb.changed.connect(lambda c: (o._set_path(one, len(one["paths"]) - 1, "fill", c), o.build_props()))
            tb.h.addWidget(cb)
        tb._b("Editar nodos", lambda: o.set_tool("direct"))
        tb._b("Cromo, fuego…", o.fx_effect)
    elif len(sel) > 1:
        if any(e["type"] == "image" for e in sel):
            tb._b("Recortar con la forma", lambda: o.pathfinder("intersect"))
            tb._b("Restar de la foto", lambda: o.pathfinder("subtract"))
        else:
            pf = _menu_btn(tb, "Combinar ▾", "Buscatrazos")
            for k, t in G.PATHFINDER.items():
                pf.addAction(t).triggered.connect(lambda _=False, k=k: o.pathfinder(k))
        if len(sel) == 2:
            tb._b("Intercambiar", o.swap)
        tb._b("Agrupar", o.group, "Ctrl+G")
    tb.h.addWidget(_sep())
    # comunes: posición, animar, transparencia y bloquear
    ps = _menu_btn(tb, "Posición", "Orden y alineación (Ctrl+[ ])")
    for t2, f2 in (("Traer al frente", lambda: o.order("front")), ("Traer adelante", lambda: o.order("up")),
                   ("Enviar atrás", lambda: o.order("down")), ("Enviar al fondo", lambda: o.order("back"))):
        ps.addAction(t2).triggered.connect(f2)
    ps.addSeparator()
    for k, t2 in (("left", "Alinear a la izquierda"), ("hcenter", "Centrar en horizontal"),
                  ("right", "Alinear a la derecha"), ("top", "Alinear arriba"),
                  ("vcenter", "Centrar en vertical"), ("bottom", "Alinear abajo")):
        ps.addAction(t2).triggered.connect(lambda _=False, k=k: o.align(k))
    if len(sel) > 2:
        ps.addSeparator()
        ps.addAction("Repartir en horizontal").triggered.connect(lambda: o.distribute("h"))
        ps.addAction("Repartir en vertical").triggered.connect(lambda: o.distribute("v"))
    am = _menu_btn(tb, "Animar", "Animación de entrada (vídeo MP4, GIF y vista previa ▶)")
    cur_anim = one.get("anim", "")
    for k, t2 in G.ANIMS.items():
        a = am.addAction(("✓ " if k == cur_anim else "   ") + t2)
        a.triggered.connect(lambda _=False, k=k: tb._apply("anim", k))
    am.addSeparator()
    am.addAction("Vista previa ▶").triggered.connect(o.preview_animation)
    tr = _menu_btn(tb, "Transparencia")
    sl = QSlider(Qt.Horizontal)
    sl.setRange(0, 100)
    sl.setFixedWidth(180)
    sl.setValue(int(one.get("opacity", 1.0) * 100))
    sl.valueChanged.connect(lambda val: [o.set_prop(e, "opacity", val / 100) for e in sel])
    wa = QWidgetAction(tr)
    box = QWidget()
    bl = QHBoxLayout(box)
    bl.setContentsMargins(10, 6, 10, 6)
    bl.addWidget(sl)
    wa.setDefaultWidget(box)
    tr.addAction(wa)
    tb._b("Desbloquear" if all(e.get("locked") for e in sel) else "Bloquear", o.toggle_lock,
          "Bloquear / desbloquear")
    if types == {"text"}:
        tb.h.addWidget(_sep())
        _popup_btn(tb, "Espaciado y lista ▾", lambda lay, m: _spacing_pop(v, tb, sel, lay),
                   "Interlineado, espaciado entre letras, lista y mayúsculas")
        _popup_btn(tb, "Efectos ▾", lambda lay, m: _effects_pop(v, tb, sel, lay, m),
                   "Sombra, contorno, neón, texto curvo… y los colores de la marca", on=True)
    tb.h.addStretch(1)


def _spacing_pop(v, tb, sel, lay) -> None:
    one = sel[0]
    lay.addWidget(_label("ESPACIADO"))
    lay.addWidget(_bar("Interlineado", 0.6, 3.0, float(one.get("line", 1.15)), lambda x: f"{x:.2f}".replace(".", ","),
                       lambda x: [v.set_prop(e, "line", round(x, 2)) for e in sel]))
    lay.addWidget(_bar("Espaciado", -5, 40, float(one.get("spacing", 0.0)), lambda x: f"{x:+.0f}",
                       lambda x: [v.set_prop(e, "spacing", round(x, 1)) for e in sel]))
    lay.addWidget(_label("LISTA"))
    g = QGridLayout()
    g.setSpacing(6)
    cur = one.get("list") or ""
    for i, (k, t) in enumerate((("", "Ninguna"), ("bullet", "Viñetas"), ("number", "Números"))):
        b = _chip(t, lambda k=k: tb._apply("list", k, True), name="glFx", checkable=True)
        b.setChecked(k == cur)
        b.setFixedHeight(44)
        g.addWidget(b, 0, i)
    lay.addLayout(g)
    up = _chip("Mayúsculas", lambda: v.text_style("upper"), "Ctrl+Mayús+K", "glFx", checkable=True)
    up.setChecked(bool(one.get("upper")))
    up.setStyleSheet("min-height: 34px; height: 34px;")
    lay.addWidget(up)


def _effects_pop(v, tb, sel, lay, menu) -> None:
    import graphics_textfx as TFX
    one = sel[0]
    cur = (one.get("tfx") or {}).get("type") or "none"
    lay.addWidget(_label("EFECTOS DEL TEXTO"))
    g = QGridLayout()
    g.setSpacing(6)
    for i, k in enumerate(FX_QUICK):
        b = _chip(TFX.FX[k][0], lambda k=k: (v.apply_text_fx(k), menu.close()), name="glFx", checkable=True)
        b.setChecked(k == cur)
        g.addWidget(b, i // 3, i % 3)
    curved = bool(one.get("curve"))
    b = _chip("Curvo", lambda: (tb._apply("curve", 0.0 if curved else 60.0, True), menu.close()),
              "Texto en arco (el grado, en Propiedades)", "glFx", checkable=True)
    b.setChecked(curved)
    g.addWidget(b, 1, 2)
    lay.addLayout(g)
    lay.addWidget(_chip("Todos los efectos…", lambda: (menu.close(), v.show_text_effects()),
                        "Eco, fondo, hueco, resplandor, 3D… con sus ajustes"))
    cols = [c for c in (v.brand.get("colors") or []) if isinstance(c, str)][:6] or v.design_colors()[:6]
    if cols:
        lay.addWidget(_label("COLORES DE LA MARCA" if v.brand.get("colors") else "COLORES DEL DISEÑO"))
        row = QHBoxLayout()
        row.setSpacing(8)
        cur_c = (one.get("color") or "").upper()
        for c in cols:
            sw = QPushButton()
            sw.setFixedSize(36, 36)
            sw.setCursor(Qt.PointingHandCursor)
            sw.setToolTip(c)
            sw.setStyleSheet(f"QPushButton {{ border-radius: 18px; background: {c}; border: 2px solid "
                             f"{T.TEXT_STRONG if c.upper() == cur_c else T.EDGE}; }}")
            sw.clicked.connect(lambda _=False, c=c: (tb._apply("color", c), menu.close()))
            row.addWidget(sw)
        row.addStretch(1)
        lay.addLayout(row)


# ------------------------------------------------------------------ barra inferior

def _page(v) -> dict:
    G.sync_page(v.d)
    return v.d["pages"][v.d.get("page", 0)]


def notes_popup(v) -> None:
    pg = _page(v)
    m = QMenu(v.gl_notes)
    wa = QWidgetAction(m)
    box = QFrame()
    box.setObjectName("glPop")
    box.setStyleSheet(QSS)
    lay = QVBoxLayout(box)
    lay.setContentsMargins(12, 12, 12, 12)
    lay.addWidget(_label(f"NOTAS · PÁGINA {v.d.get('page', 0) + 1}"))
    ed = QPlainTextEdit(pg.get("notes", ""))
    ed.setPlaceholderText("Ideas, textos pendientes, qué pidió el cliente…")
    ed.setFixedSize(300, 160)
    lay.addWidget(ed)
    wa.setDefaultWidget(box)
    m.addAction(wa)

    def done():
        txt = ed.toPlainText().strip()
        if txt != (pg.get("notes") or ""):
            if txt:
                pg["notes"] = txt
            else:
                pg.pop("notes", None)
            v.commit()
        refresh(v)
    m.aboutToHide.connect(done)
    m.popup(MP.at(v, v.gl_notes, m, v.gl_notes.mapToGlobal(v.gl_notes.rect().topLeft()) - QPointF(0, 200).toPoint()))
    ed.setFocus()


def dur_popup(v) -> None:
    pg = _page(v)
    m = QMenu(v.gl_dur)
    for s in (2, 3, 4, 5, 6, 8, 10, 15):
        a = m.addAction(("✓ " if abs(G.page_duration(pg) - s) < 0.01 else "   ") + f"{s} s")
        a.triggered.connect(lambda _=False, s=s: _set_dur(v, s))
    m.exec(MP.at(v, v.gl_dur, m, v.gl_dur.mapToGlobal(v.gl_dur.rect().topLeft()) - QPointF(0, 8 + m.sizeHint().height()).toPoint()))


def _set_dur(v, s: float) -> None:
    _page(v)["dur"] = float(s)
    v.commit()
    refresh(v)


def refresh(v) -> None:
    """Lo que depende del diseño y la página: páginas, notas, duración y zoom."""
    if not hasattr(v, "gl_bottom"):
        return
    pages = v.d.get("pages") or [{}]
    i = v.d.get("page", 0)
    v.gl_pages.setText(f"Páginas {i + 1} / {len(pages)}")
    pg = pages[min(i, len(pages) - 1)]
    v.gl_notes.setText("Notas ●" if pg.get("notes") else "Notas")
    try:
        dur = G.page_duration(pg)
    except Exception:
        dur = 5
    v.gl_dur.setText(f"Duración {dur:g} s".replace(".", ","))
    v.gl_zoom.setText(f"{v.canvas.transform().m11() * 100:.0f} %")
    if hasattr(v, "photos"):
        n = v.photos.count()
        v.gl_session_btn.setText(f"Ver {n}" if n else "Ver")
    QTimer.singleShot(0, v, lambda: place(v))


def _wire(v) -> None:
    for name in ("refresh_pages", "zoom_changed", "load_design", "goto_page"):
        orig = getattr(v, name, None)
        if orig is None:
            continue

        def wrap(*a, _o=orig, **k):
            r = _o(*a, **k)
            refresh(v)
            return r
        setattr(v, name, wrap)
    orig_show = v.show_library
    v.gl_orig_show_library = orig_show
    v.show_library = lambda i: select(v, OLD_KEY.get(i, "templates"))
    v.toggle_panel = lambda i: toggle_panel(v, OLD_KEY.get(i, "templates"))
    orig_scroll = v.scroll_props_to

    def scroll_to(title):
        toggle_right(v, True, remember=False)
        v.right_tabs.setCurrentIndex(0)
        return orig_scroll(title)
    v.scroll_props_to = scroll_to
    orig_open = v.open_editor

    def open_editor(panel=None):
        r = orig_open(panel)
        refresh(v)
        return r
    v.open_editor = open_editor


# ------------------------------------------------------------------ menús del Shell

def fill_photo_menu(v, menu, shell=None) -> list:
    """Menú Foto del Shell en Graphics: los menús de graphics.py (Archivo, Edición, Objeto, Texto, Seleccionar,
    Ver) y lo de su barra de arriba que no se ve (Inicio, nombre, Exportar, Redimensionar)."""
    out = []
    out.append(menu.addAction("Inicio: mis diseños y plantillas", v.open_home))
    out.append(menu.addAction("Cambiar el nombre del diseño…", lambda: rename(v)))
    out.append(menu.addSeparator())
    for a in v.gl_menubar.actions():
        m = a.menu()
        if m is None or a.text() in ("Ventana", "Ayuda"):
            continue
        out.append(menu.addMenu(_mirror(m, a.text(), menu)))
    if v.gl_resize_menu is not None:
        out.append(menu.addMenu(_mirror(v.gl_resize_menu, "Redimensionar", menu)))
    out.append(menu.addSeparator())
    nav = QMenu("Páginas", menu)
    nav.addAction("Página anterior", lambda: v.goto_page(v.d.get("page", 0) - 1))
    nav.addAction("Página siguiente", lambda: v.goto_page(v.d.get("page", 0) + 1))
    nav.addSeparator()
    for t, op in (("Página nueva", "add"), ("Duplicar esta página", "dup"), ("Mover antes", "left"),
                  ("Mover después", "right"), ("Eliminar esta página", "del")):
        nav.addAction(t, lambda op=op: v.page_op(op))
    out.append(menu.addMenu(nav))
    out.append(menu.addAction("Vista previa ▶", v.preview_animation))
    out.append(menu.addAction("Exportar…  (Ctrl+E)", v.export))
    help_m = next((a.menu() for a in v.gl_menubar.actions() if a.text() == "Ayuda" and a.menu()), None)
    if help_m is not None:
        out.append(menu.addSeparator())
        for a in help_m.actions():
            if not a.isSeparator():
                out.append(menu.addAction(a.text(), a.trigger))
    return out


def _mirror(src: QMenu, title: str, parent: QMenu) -> QMenu:
    """Copia de un menú de graphics.py para el menú Foto: submenús nuevos (hijos de `parent`) con las mismas
    acciones. El Shell borra lo que añade cada vez que rehace el menú; así nunca borra los menús ni las acciones de
    la vista (graphics.py guarda algunas, como Deshacer o Quitar fondo, para activarlas y desactivarlas)."""
    m = QMenu(title, parent)
    m.setIcon(src.icon())
    for a in src.actions():
        if a.isSeparator():
            m.addSeparator()
        elif a.menu() is not None:
            m.addMenu(_mirror(a.menu(), a.text(), m))
        elif isinstance(a, QWidgetAction):
            continue
        else:
            m.addAction(a)   # la misma acción: sus teclas, su estado y su marca
    return m


def rename(v) -> None:
    from PySide6.QtWidgets import QInputDialog
    import shell_rename as SRN
    if SRN.here(v, v.name.text(), lambda n: (v.name.setText(n), v._rename())):
        return
    name, ok = QInputDialog.getText(v, "Cambiar el nombre", "Nombre del diseño:", text=v.name.text())
    if ok and name.strip():
        v.name.setText(name.strip())
        v._rename()


def fill_window_menu(v, menu) -> list:
    out = []
    a = menu.addAction("Panel de la izquierda  (Tab)", lambda: toggle_left(v))
    a.setCheckable(True)
    a.setChecked(v.gl_left.isVisibleTo(v))
    out.append(a)
    a = menu.addAction("Propiedades y capas", lambda: toggle_right(v))
    a.setCheckable(True)
    a.setChecked(v.gl_right.isVisibleTo(v))
    out.append(a)
    for t, i in (("Propiedades", 0), ("Capas", 1)):
        out.append(menu.addAction("   " + t, lambda i=i: (toggle_right(v, True), v.right_tabs.setCurrentIndex(i))))
    out.append(menu.addAction("Información de la capa", v.show_layer_info))
    a = menu.addAction("Vista avanzada (herramientas de dibujo)", lambda: v.set_advanced(not v.tools_col.isVisible()))
    a.setCheckable(True)
    a.setChecked(v.tools_col.isVisibleTo(v))
    out.append(a)
    out.append(menu.addSeparator())
    for key, name, _ in RAIL:
        out.append(menu.addAction(name, lambda k=key: select(v, k)))
    out.append(menu.addAction("Herramientas y formas", lambda: select(v, "tools")))
    out.append(menu.addAction("Mis diseños", lambda: select(v, "mine")))
    out.append(menu.addAction("Tamaños", lambda: select(v, "sizes")))
    return out
