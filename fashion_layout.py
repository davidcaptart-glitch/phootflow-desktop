"""Fashion con la distribución aprobada en el lienzo «PhootFlow · Estilo común por módulos» (FashionMezcla).

No reescribe `fashion.FashionView`: recoloca sus piezas y envuelve unos pocos métodos en la propia instancia.
- Arriba, la barra de contexto: DISEÑO Prenda · Patrón · Tela · Estampado · Tallas · Producción (lo que enseña el
  panel de la izquierda), TELA con cinco colores rápidos, la talla y el material, «Simular caída ▾» (postura y
  arrugas) y «Foto de producto».
- Izquierda, 290 px con Fijar y plegar (Tab): en Estampado, «Archivos de la sesión» (lo hecho en Graphics, Vector y
  las fotos de la sesión: tocar uno lo coloca en la pieza elegida) y «Añadir desde» Fotos / Elementos / Texto /
  Subir, con las capas y sus propiedades debajo; en los demás grupos, lo que ya tenía la ventana (catálogo, piezas
  y costuras, tela, medidas por talla, producción).
- Centro: la prenda 3D con giro, zoom y puntos numerados por pieza (tocar uno elige la pieza), herramientas
  flotantes, «Colocando en …» y los controles ⟲ ⟳ − + Encajar.
- Derecha: «Patrón a escala» con la pieza, el arte elegido, su técnica (DTF, Serigrafía, Bordado) y Quitar.
- Abajo: Patrón / Dividida / 3D, las vistas, Perspectiva, Luz, Maniquí y Sombras.
- La barra de arriba de fashion.py (proyectos, nombre, vista, guardar imagen, DTF, ficha técnica, móvil) va al menú
  Foto del Shell; los paneles, a Ventana.
"""
from __future__ import annotations

import os

import numpy as np
from PySide6.QtCore import QEvent, QObject, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton,
                               QScrollArea, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

import icons as I

ACCENT = "#FF7A59"
GROUPS = (("garment", "Prenda"), ("pattern", "Patrón"), ("fabric", "Tela"), ("print", "Estampado"),
          ("sizes", "Tallas"), ("production", "Producción"))
TITLES = {"garment": "Prenda y catálogo", "pattern": "Piezas y costuras", "fabric": "Tela y color",
          "print": "Archivos de la sesión", "sizes": "Tallas y medidas", "production": "Producción"}
TECHS = (("dtf", "DTF"), ("screen", "Serigrafía"), ("embroidery", "Bordado"))
QUICK_COLORS = 5
SESSION_FILES = 8
SHORT = {"front": "Pecho", "back": "Espalda"}

QSS = f"""
QFrame#faCtx {{ background: #0D1018; border-bottom: 1px solid #1F2534; }}
QFrame#faCtx QPushButton, QFrame#faCtx QToolButton {{ height: 30px; min-height: 30px; padding: 0 12px;
    border-radius: 7px; border: 1px solid #2A3144; background: #121622; color: #C3C7D3; font-size: 12.5px; }}
QFrame#faCtx QPushButton:hover, QFrame#faCtx QToolButton:hover {{ color: #FFFFFF; border-color: #3A4258; }}
QFrame#faCtx QToolButton::menu-indicator {{ image: none; }}
QFrame#faCtx QComboBox {{ height: 30px; min-height: 30px; border-radius: 7px; border: 1px solid #2A3144;
    background: #121622; color: #F5F6FA; padding: 0 10px; font-size: 12.5px; }}
QFrame#faGroups {{ background: transparent; border: 0; }}
QFrame#faCtx QFrame#faGroups QPushButton {{ height: 32px; min-height: 32px; padding: 0 15px; border: 0;
    border-radius: 7px; background: transparent; color: #AEB3C2; font-size: 13px; font-weight: 600; }}
QFrame#faCtx QFrame#faGroups QPushButton:checked {{ background: {ACCENT}; color: #05070F; }}
QToolButton#faDot, QFrame#faCtx QToolButton#faDot {{ width: 22px; height: 22px; min-height: 22px; padding: 0;
    border-radius: 11px; }}
QLabel#faLbl {{ color: #8A90A2; font-size: 10.5px; font-weight: 700; letter-spacing: 1px; }}
QFrame#faSide {{ background: #0B0E15; border-right: 1px solid #1F2534; }}
QFrame#faPat {{ background: #0B0E15; border-left: 1px solid #1F2534; }}
QLabel#faTitle {{ color: #FFFFFF; font-size: 14px; font-weight: 700; }}
QLabel#faNote {{ color: #8A90A2; font-size: 11.5px; }}
QLabel#faPiece {{ color: {ACCENT}; font-weight: 700; }}
QLabel#faArt {{ color: #D9DCE6; }}
QPushButton#faSmall {{ height: 26px; min-height: 26px; padding: 0 9px; border-radius: 6px; border: 1px solid #2A3144;
    background: transparent; color: #AEB3C2; font-size: 11.5px; }}
QPushButton#faSmall:checked {{ border-color: {ACCENT}; background: #1A1F2D; color: #FFFFFF; }}
QPushButton#faFile {{ text-align: left; padding: 8px; border-radius: 11px; border: 1px solid #2A3144;
    background: #121622; color: #F5F6FA; }}
QPushButton#faFile:hover {{ border-color: {ACCENT}; background: #1A1F2D; }}
QPushButton#faAdd {{ height: 34px; min-height: 34px; border-radius: 8px; border: 1px solid #2A3144;
    background: #121622; color: #D9DCE6; font-size: 12px; }}
QToolButton#faAdd {{ border-radius: 9px; border: 1px solid #2A3144; background: #121622; color: #D9DCE6;
    font-size: 11px; padding: 4px 0; }}
QPushButton#faAdd:hover, QToolButton#faAdd:hover {{ border-color: {ACCENT}; color: #FFFFFF; }}
QFrame#faBottom {{ background: #0D1018; border-top: 1px solid #1F2534; }}
QFrame#faBottom QPushButton {{ height: 34px; min-height: 34px; padding: 0 13px; border-radius: 17px;
    border: 1px solid #2A3144; background: #121622; color: #AEB3C2; font-size: 12px; }}
QFrame#faBottom QPushButton:checked {{ border-color: {ACCENT}; background: rgba(255,122,89,40); color: #FFFFFF; }}
QFrame#faFloat {{ background: rgba(13,16,24,235); border: 1px solid #2A3144; border-radius: 12px; }}
QFrame#faFloat QToolButton, QFrame#faFloat QPushButton {{ border: 0; background: transparent; color: #D9DCE6;
    border-radius: 8px; min-width: 34px; min-height: 34px; font-size: 15px; }}
QFrame#faFloat QToolButton:hover, QFrame#faFloat QPushButton:hover {{ background: #1A1F2D; }}
QFrame#faFloat QToolButton:checked {{ background: #1A1F2D; border: 1px solid {ACCENT}; }}
QFrame#faFloat QPushButton#faFit {{ background: #1A1F2D; color: #FFFFFF; font-size: 12.5px; font-weight: 600;
    padding: 0 12px; }}
QLabel#faBanner {{ background: rgba(13,16,24,235); border: 1px solid #2A3144; border-radius: 16px; color: #D9DCE6;
    padding: 6px 14px; font-size: 12.5px; }}
QLabel#faHint {{ color: #8A90A2; font-size: 11.5px; background: transparent; }}
QPushButton#faSpot {{ min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px; padding: 0;
    border-radius: 11px; border: 0; background: #FFFFFF; color: #05070F; font-size: 11px; font-weight: 700; }}
QPushButton#faSpot[on="true"] {{ background: {ACCENT}; }}
QLabel#faSpotName {{ color: #FFFFFF; font-size: 11px; font-weight: 600; background: rgba(5,7,15,150);
    border-radius: 4px; padding: 1px 5px; }}
"""


# ------------------------------------------------------------------ instalación
def install(v, shell=None) -> None:
    if getattr(v, "fa_ctx", None) is not None:
        return
    v.fa_shell = shell
    v.setStyleSheet(v.styleSheet() + QSS)
    v.fa_pinned = QSettings("PhootFlow", "PhootFlow").value("fashion/left_pinned", True, bool)
    root = v.layout()
    old_top = root.itemAt(0).widget()
    split = root.itemAt(1).widget()
    old_left, mid, old_right = split.widget(0), split.widget(1), split.widget(2)
    v.fa_old_menus = _old_menus(old_top)
    old_top.hide()
    v.fa_old_top = old_top
    center, bottom = mid.widget(0), mid.widget(1)

    # piezas que se recolocan
    cam = center.findChild(QFrame, "fashCam")
    hint = center.findChild(QLabel, "fashHint")
    if hint is not None:
        hint.hide()
    art_page, garment_page = old_right.widget(0), old_right.widget(1)

    # ---- columna
    col = QWidget()
    cv = QVBoxLayout(col)
    cv.setContentsMargins(0, 0, 0, 0)
    cv.setSpacing(0)
    cv.addWidget(_context_bar(v))
    body = QHBoxLayout()
    body.setContentsMargins(0, 0, 0, 0)
    body.setSpacing(0)
    cv.addLayout(body, 1)
    v.fa_left = _left_panel(v, old_left, bottom, garment_page, art_page)
    body.addWidget(v.fa_left)
    body.addWidget(_center(v), 1)
    import references_hook as RH
    RH.attach(v, body, "fashion", RH.session_folder(v, shell), "open_path")   # Referencias, a la derecha, plegado
    if cam is not None:
        cv.addWidget(_bottom_bar(v, cam))

    split.hide()
    old_right.hide()
    root.removeWidget(split)
    # la zona de trabajo: la prenda (0) o Colecciones (show_collections), una sola a la vista
    v.fa_work = QStackedWidget()
    v.fa_work.setObjectName("faWork")
    v.fa_work.addWidget(col)
    v.fa_garment_col = col
    root.addWidget(v.fa_work, 1)
    v.fa_split_old = split

    _wrap(v)
    v.fa_events = _Keys(v)
    v.installEventFilter(v.fa_events)
    _install_tabs(v, shell)
    # sin ninguna prenda, lo primero es el catálogo (el centro pide elegir una de ahí)
    select_group(v, "print" if v.cur() else "garment")
    QTimer.singleShot(0, v, lambda: refresh(v))


def _old_menus(top) -> dict:
    """Los menús de la barra de arriba de fashion.py, por lo que hacen (para el menú Foto)."""
    out = {}
    from PySide6.QtWidgets import QAbstractButton
    for b in top.findChildren(QAbstractButton):
        m = b.menu() if hasattr(b, "menu") else None
        if m is None:
            continue
        tip = (b.toolTip() or "").lower()
        if "proyectos" in tip:
            out["projects"] = m
        elif b.text().strip() == "Vista":
            out["view"] = m
        elif "móvil" in tip:
            out["mobile"] = m
    return out


def _btn(text: str, name: str = "", tip: str = "", checkable: bool = False) -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if tip:
        b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    return b


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


# ------------------------------------------------------------------ barra de contexto
def _context_bar(v) -> QFrame:
    bar = QFrame()
    bar.setObjectName("faCtx")
    bar.setFixedHeight(48)
    h = QHBoxLayout(bar)
    h.setContentsMargins(12, 6, 12, 6)
    h.setSpacing(7)
    h.addWidget(_label("DISEÑO", "faLbl"))
    seg = QFrame()
    seg.setObjectName("faGroups")
    sh = QHBoxLayout(seg)
    sh.setContentsMargins(0, 0, 0, 0)
    sh.setSpacing(2)
    grp = QButtonGroup(seg)
    v.fa_group_btn = {}
    for key, name in GROUPS:
        b = _btn(name, checkable=True)
        b.clicked.connect(lambda _=False, k=key: select_group(v, k))
        grp.addButton(b)
        sh.addWidget(b)
        v.fa_group_btn[key] = b
    h.addWidget(seg)
    h.addSpacing(10)
    h.addWidget(_label("TELA", "faLbl"))
    import fashion_garments as FG
    v.fa_dots = []
    for name, c in FG.BLANK_COLORS[:QUICK_COLORS]:
        d = QToolButton()
        d.setObjectName("faDot")
        d.setFixedSize(24, 24)
        d.setToolTip(f"{name} ({c})")
        d.setCursor(Qt.PointingHandCursor)
        d.clicked.connect(lambda _=False, cc=c: v._color(cc))
        d.pf_color = c
        h.addWidget(d)
        v.fa_dots.append(d)
    more = QToolButton()
    more.setObjectName("faDot")
    more.setFixedSize(24, 24)
    more.setText("+")
    more.setToolTip("Más colores y el material: grupo Tela")
    more.clicked.connect(lambda: select_group(v, "fabric"))
    h.addWidget(more)
    h.addSpacing(6)
    v.size.setMinimumWidth(96)
    v.size.setToolTip("Talla")
    h.addWidget(v.size)
    v.mat.setMinimumWidth(96)            # crece si hay sitio; con 150, la ventana no cabía en 1366 px
    v.mat.setToolTip("Material")
    h.addWidget(v.mat)
    h.addStretch(1)
    b = QToolButton()
    b.setText("Simular caída ▾")
    b.setToolTip("Postura y arrugas: la tela cae sobre el cuerpo (la primera vez tarda unos segundos)")
    b.setPopupMode(QToolButton.InstantPopup)
    m = QMenu(b)
    m.aboutToShow.connect(lambda: _fill_drape_menu(v, m))
    b.setMenu(m)
    h.addWidget(b)
    v.fa_drape_btn = b
    p = _btn("Foto de producto", tip="Imagen grande o fotos de producto sobre blanco (frente, perfil y espalda)")
    p.clicked.connect(v.save_image)
    h.addWidget(p)
    v.fa_ctx = bar
    _update_dots(v)
    return bar


def _fill_drape_menu(v, m: QMenu) -> None:
    import fashion_sim as FS
    import fashion_doc as FD
    m.clear()
    g = v.cur()
    vw = g["view"] if g else FD.VIEW_DEFAULT
    m.addSection("Postura")
    for key, label in FS.POSES:
        a = m.addAction(label, lambda k=key: v._view_opt("pose", k))
        a.setCheckable(True)
        a.setChecked(vw.get("pose", FS.POSE_DEFAULT) == key)
        a.setEnabled(g is not None)
    m.addSection("Arrugas")
    for key, label in (("none", "Ninguna"), ("soft", "Suaves"), ("strong", "Fuertes")):
        a = m.addAction(label, lambda k=key: v._view_opt("wrinkles", k))
        a.setCheckable(True)
        a.setChecked(vw.get("wrinkles", FS.WRINKLE_DEFAULT) == key)
        a.setEnabled(g is not None)


def _update_dots(v) -> None:
    cur = ""
    try:
        g = v.cur()
        if g is not None:
            import fashion_materials as MA
            cur = (MA.resolve(g, v.defn(g), v.scope, None) or {}).get("color", "")
    except Exception:
        cur = ""
    for d in getattr(v, "fa_dots", []):
        on = cur.lower() == d.pf_color.lower()
        d.setStyleSheet(f"QToolButton#faDot {{ background: {d.pf_color}; border-radius: 11px; border: "
                        f"{'2px solid #FFFFFF' if on else '1px solid #3A4258'}; }}")


# ------------------------------------------------------------------ panel izquierdo
def _left_panel(v, old_left, bottom, garment_page, art_page) -> QFrame:
    panel = QFrame()
    panel.setObjectName("faSide")
    panel.setFixedWidth(290)
    lv = QVBoxLayout(panel)
    lv.setContentsMargins(14, 12, 14, 12)
    lv.setSpacing(8)
    head = QHBoxLayout()
    v.fa_left_title = _label("Archivos de la sesión", "faTitle")
    head.addWidget(v.fa_left_title)
    head.addStretch(1)
    v.fa_pin = _btn("Fijar", "faSmall", "Fijado: el panel se queda abierto", True)
    v.fa_pin.setChecked(v.fa_pinned)
    v.fa_pin.toggled.connect(lambda on: _set_pinned(v, on))
    head.addWidget(v.fa_pin)
    close = _btn("‹", "faSmall", "Plegar el panel (Tab)")
    close.clicked.connect(lambda: toggle_left(v, False))
    head.addWidget(close)
    lv.addLayout(head)
    v.fa_pages = QStackedWidget()
    lv.addWidget(v.fa_pages, 1)
    v.fa_page = {}
    # Estampado: archivos de la sesión + añadir + capas
    v.fa_page["print"] = _print_page(v, art_page)
    # Prenda: el panel de siempre (en este proyecto + catálogo)
    old_left.setMinimumWidth(0)
    v.fa_page["garment"] = old_left
    # Patrón: piezas, costuras e historial
    v.fa_page["pattern"] = bottom
    # Tela: color, material, caída, combinaciones, lavado… (la talla va arriba y las medidas en Tallas)
    garment_page.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    first = garment_page.widget().layout().itemAt(0).widget()
    if first is not None:
        first.hide()
    v.fa_page["fabric"] = garment_page
    # Tallas: el modelo, las medidas y una ficha por talla
    v.fa_page["sizes"] = _sizes_page(v)
    v.fa_page["production"] = _production_page(v)
    for key, _ in GROUPS:
        w = v.fa_page[key]
        w.show()
        v.fa_pages.addWidget(w)
    return panel


def _scroll(w: QWidget) -> QScrollArea:
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sc.setFrameShape(QFrame.NoFrame)
    sc.setWidget(w)
    return sc


def _print_page(v, art_page) -> QWidget:
    page = QWidget()
    pv = QVBoxLayout(page)
    pv.setContentsMargins(0, 0, 0, 0)
    pv.setSpacing(8)
    pv.addWidget(_label("Lo que has hecho en otros módulos, vinculado: si cambias el logo en Vector o el diseño en "
                        "Graphics, lo actualizas en la camiseta.", "faNote", True))
    v.fa_files_box = QVBoxLayout()
    v.fa_files_box.setSpacing(6)
    pv.addLayout(v.fa_files_box)
    pv.addWidget(_label("AÑADIR DESDE", "faLbl"))
    row = QHBoxLayout()
    row.setSpacing(6)
    for icon, text, tip, fn in (("image", "Fotos", "Una imagen o un SVG del disco", v.add_image),
                                ("vector", "Elementos", "Convertir una foto o un logo en vector y colocarlo",
                                 v.add_vectorized),
                                ("text", "Texto", "Un texto sobre la pieza", v.add_text),
                                ("open", "Subir", "Un diseño de Graphics (.json) o una imagen",
                                 lambda: _upload(v))):
        b = QToolButton()
        b.setObjectName("faAdd")
        b.setText(text)
        b.setToolTip(tip)
        b.setIcon(I.icon(icon, 18))
        b.setIconSize(QSize(18, 18))
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setCursor(Qt.PointingHandCursor)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        b.setFixedHeight(56)
        b.clicked.connect(fn)
        row.addWidget(b)
    pv.addLayout(row)
    pv.addWidget(_label("Toca una pieza (en el patrón o en la prenda) y luego un archivo. También puedes "
                        "arrastrarlo al patrón.", "faNote", True))
    pv.addWidget(_label("CAPAS DE LA PIEZA", "faLbl"))
    art_page.setMinimumHeight(260)
    _trim_art_page(art_page)
    pv.addWidget(art_page, 1)
    art_page.show()          # en las pestañas de fashion.py estaba oculta (no era la actual)
    return page


def _trim_art_page(art_page) -> None:
    """Lo que «Añadir desde» ya pone a la vista (Imagen, Texto, Vector y la pista de soltar) no se repite; el
    resto de «Añadir» (forma, textura, rayas, ribete, dorsal) se queda con otro título."""
    art_page.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    for b in art_page.findChildren(QPushButton):
        if b.text() in ("Imagen…", "Texto", "Vector…") and b.menu() is None:
            b.hide()
    for lb in art_page.findChildren(QLabel):
        if lb.text().startswith("También puedes soltar"):
            lb.hide()
        elif lb.text().strip().lower() == "añadir":
            lb.setText("MÁS PARA LA PIEZA")


def _sizes_page(v) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    v.model_lbl.setParent(None)
    v.meas.setParent(None)
    lay.addWidget(v.model_lbl)
    lay.addWidget(_label("TALLA", "faLbl"))
    v.fa_size_box = QHBoxLayout()
    v.fa_size_box.setSpacing(4)
    lay.addLayout(v.fa_size_box)
    lay.addWidget(_label("MEDIDAS", "faLbl"))
    lay.addWidget(v.meas)
    lay.addWidget(_label("La caída y las arrugas de cada talla se calculan una vez y quedan guardadas.", "faNote",
                         True))
    lay.addStretch(1)
    return _scroll(w)


def _fill_sizes(v) -> None:
    box = v.fa_size_box
    while box.count():
        it = box.takeAt(0)
        if it.widget() is not None:
            it.widget().deleteLater()
    cur = v.size.currentText()
    for i in range(v.size.count()):
        t = v.size.itemText(i)
        b = _btn(t, "faSmall", checkable=True)
        b.setChecked(t == cur)
        b.clicked.connect(lambda _=False, i=i: v.size.setCurrentIndex(i))
        box.addWidget(b)
    box.addStretch(1)


def _production_page(v) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    import free_export as FE
    free = {"Enviar a DTF…": FE.blocked("fashion", FE.PRINT, "Enviar a DTF"),
            "Ficha técnica…": FE.blocked("fashion", FE.PRINT, "La ficha técnica")}   # versión gratuita (D-274)
    for icon, text, note, fn in (
            ("export", "Enviar a DTF…", "Las zonas con arte, a tamaño real, a un trabajo de DTF PRODUCTION.",
             v.send_to_dtf),
            ("review", "Ficha técnica…", "PDF para el taller: tela, colores, medidas y cada zona acotada, según la "
                                         "técnica.", v.export_techpack),
            ("image", "Foto de producto…", "La vista en grande o fotos de producto sobre blanco (PNG).", v.save_image),
            ("sync", "Exportar al móvil…", "La prenda ya caída para PhootFlow Pro.", v.export_mobile),
            ("sync", "Traer los cambios del móvil…", "Lo que cambiaste en el móvil vuelve a esta prenda.",
             v.import_mobile)):
        b = _btn("  " + text, "faAdd", note)
        b.setIcon(I.icon(icon, 15))
        b.setStyleSheet("text-align: left; padding: 0 12px;")
        b.clicked.connect(fn)
        lay.addWidget(b)
        lay.addWidget(_label(free.get(text) or note, "faNote", True))
    lay.addStretch(1)
    return _scroll(w)


def _upload(v) -> None:
    from PySide6.QtWidgets import QFileDialog
    fns, _ = QFileDialog.getOpenFileNames(v, "Subir a la prenda", os.path.expanduser("~"),
                                          "Imágenes y diseños (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.svg "
                                          "*.json *.pfvector)")
    for fn in fns:
        place_file(v, fn)


def _set_pinned(v, on: bool) -> None:
    v.fa_pinned = on
    QSettings("PhootFlow", "PhootFlow").setValue("fashion/left_pinned", on)


def select_group(v, key: str) -> None:
    v.fa_group = key
    for k, b in v.fa_group_btn.items():
        b.setChecked(k == key)
    v.fa_pages.setCurrentWidget(v.fa_page[key])
    v.fa_left_title.setText(TITLES[key])
    toggle_left(v, True)
    if key == "print":
        fill_files(v)
    elif key == "sizes":
        _fill_sizes(v)


def toggle_left(v, on: bool | None = None) -> None:
    on = not v.fa_left.isVisible() if on is None else on
    v.fa_left.setVisible(on)


# ------------------------------------------------------------------ archivos de la sesión
def _shell_folder(v) -> str:
    sh = getattr(v, "fa_shell", None)
    if sh is None:
        return ""
    try:
        return sh.events.src.text().strip() or getattr(sh, "folder", "") or ""
    except Exception:
        return getattr(sh, "folder", "") or ""


def session_files(v, cat=None, folder: str | None = None, limit: int = SESSION_FILES) -> list[dict]:
    """Lo hecho en otros módulos para llevar a la prenda: diseños de Graphics y documentos de Vector (lo último de
    LIBRARY) y las fotos de la sesión abierta (las editadas de Entrega/Color si las hay). Nunca lanza."""
    out: list[dict] = []
    own = cat is None
    if own:
        try:
            from library import catalog as C
            import library_ui as LU
            cat = C.Catalog.for_cfg(LU._cfg_dir(getattr(v, "fa_shell", None)), with_adapters=False)
        except Exception:
            cat = None
    try:
        if cat is not None:
            for mod, sub in (("graphics", "Diseño · enlazado"), ("vector", "Vector · enlazado")):
                try:
                    rows = cat.find(module=mod, sort="modified", limit=12)
                except Exception:
                    rows = []
                n = 0
                for r in rows:
                    p = r.get("path") or ""
                    if p and os.path.isfile(p) and os.path.splitext(p)[1].lower() in (".json", ".pfvector"):
                        out.append({"name": r.get("name") or os.path.basename(p), "mod": mod, "sub": sub,
                                    "path": p})
                        n += 1
                    if n >= 2:
                        break
    finally:
        if own and cat is not None:
            try:
                cat.close()
            except Exception:
                pass
    folder = _shell_folder(v) if folder is None else folder
    if folder and os.path.isdir(folder):
        cands = []
        for d in (os.path.join(folder, "Editadas", "Entrega", "Color"), os.path.join(folder, "Entrega", "Color"),
                  folder):
            if os.path.isdir(d):
                cands = sorted(os.path.join(d, f) for f in os.listdir(d)
                               if os.path.splitext(f)[1].lower() in (".jpg", ".jpeg", ".png", ".webp"))
                if cands:
                    break
        for p in cands[:max(0, limit - len(out))]:
            out.append({"name": os.path.splitext(os.path.basename(p))[0], "mod": "studio", "sub": "Foto de la sesión",
                        "path": p})
    return out[:limit]


def fill_files(v) -> None:
    box = v.fa_files_box
    while box.count():
        it = box.takeAt(0)
        if it.widget() is not None:
            it.widget().deleteLater()
    v.fa_files = session_files(v)
    if not v.fa_files:
        box.addWidget(_label("Aún no hay diseños, vectores ni fotos de la sesión: haz uno en Graphics o Vector, o "
                             "abre una carpeta.", "faNote", True))
    import brand_icons as BI
    for f in v.fa_files:
        b = QPushButton()
        b.setObjectName("faFile")
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip(f["path"] + "\nTócalo para colocarlo en la pieza elegida")
        h = QHBoxLayout(b)
        h.setContentsMargins(8, 6, 8, 6)
        h.setSpacing(10)
        th = QLabel()
        th.setFixedSize(42, 42)
        th.setPixmap(_thumb(f, 42))
        h.addWidget(th)
        col = QVBoxLayout()
        col.setSpacing(2)
        nm = _label(f["name"], "faArt")
        nm.setStyleSheet("font-weight: 600; color: #F5F6FA;")
        col.addWidget(nm)
        chip = QLabel(f["mod"].capitalize() if f["mod"] != "studio" else "Studio")
        chip.setStyleSheet(f"font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 4px; color: #05070F; "
                           f"background: {BI.ACCENT.get(f['mod'], ACCENT)};")
        r = QHBoxLayout()
        r.setSpacing(6)
        r.addWidget(chip)
        r.addWidget(_label(f["sub"], "faNote"))
        r.addStretch(1)
        col.addLayout(r)
        h.addLayout(col, 1)
        b.setMinimumHeight(58)
        b.clicked.connect(lambda _=False, p=f["path"]: place_file(v, p))
        box.addWidget(b)


def _thumb(f: dict, size: int) -> QPixmap:
    p = f["path"]
    if os.path.splitext(p)[1].lower() in (".jpg", ".jpeg", ".png", ".webp"):
        r = QImageReader(p)
        r.setAutoTransform(True)
        s = r.size()
        if s.isValid() and s.width() > 0:
            k = size * 2 / max(s.width(), s.height())
            r.setScaledSize(QSize(max(1, int(s.width() * k)), max(1, int(s.height() * k))))
            img = r.read()
            if not img.isNull():
                pm = QPixmap.fromImage(img)
                pm.setDevicePixelRatio(2.0)
                return pm
    import brand_icons as BI
    return BI.pixmap(f["mod"] if f["mod"] in BI.GRADIENT else "fashion", size)


def place_file(v, path: str) -> bool:
    """Un archivo de la sesión en la pieza elegida (o la de siempre): diseño de Graphics enlazado, imagen o SVG; un
    documento de Vector se pasa antes a SVG (su primera mesa) en los recursos de Fashion."""
    g = v.cur()
    if not g or v.defn(g) is None:
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(v, "FASHION", "Abre o crea un proyecto con una prenda para colocar el archivo.")
        return False
    piece = v.scope or v._default_piece()
    n = len(g.get("layers", []))
    if path.lower().endswith(".pfvector"):
        try:
            path = vector_to_svg(v.cfg, path)
        except (OSError, ValueError) as e:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(v, "Vector", f"No se pudo pasar a SVG: {e}")
            return False
    v._add_files([path], piece, None)
    return len(g.get("layers", [])) > n


def vector_to_svg(cfg: str, path: str) -> str:
    import fashion_doc as FD
    import vector_model as VM
    import vector_svg as VS
    doc = VM.load(path)
    out_dir = os.path.join(FD.root(cfg), "recursos", "vector")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, os.path.splitext(os.path.basename(path))[0] + ".svg")
    svg = VS.to_svg(doc, 0)
    with open(out, "w", encoding="utf-8") as f:
        f.write(svg if isinstance(svg, str) else svg.decode("utf-8"))
    return out


# ------------------------------------------------------------------ centro: 3D + patrón a escala
def _center(v) -> QWidget:
    vs = v.vsplit
    stage = QWidget()           # el 3D con sus controles flotantes
    stage.setObjectName("fashCenter")
    stage.setAttribute(Qt.WA_StyledBackground, True)
    sl = QVBoxLayout(stage)
    sl.setContentsMargins(0, 0, 0, 0)
    sl.addWidget(v.stack)
    v.fa_stage = stage
    # flotantes
    v.fa_banner = QLabel(stage)
    v.fa_banner.setObjectName("faBanner")
    v.fa_banner.hide()
    tools = QFrame(stage)
    tools.setObjectName("faFloat")
    tl = QVBoxLayout(tools)
    tl.setContentsMargins(5, 6, 5, 6)
    tl.setSpacing(4)
    v.fa_tools = {}
    for key, icon, tip, fn in (("fit", "refresh", "Encajar la prenda", lambda: fit(v)),
                               ("select", "cursor", "Elegir: toca una pieza o un punto", lambda: v._set_scope(None)),
                               ("image", "image", "Añadir una imagen a la pieza", v.add_image),
                               ("vector", "pen", "Convertir una foto o un logo en vector", v.add_vectorized),
                               ("text", "text", "Añadir un texto", v.add_text)):
        b = QToolButton()
        b.setIcon(I.icon(icon, 18))
        b.setIconSize(QSize(18, 18))
        b.setToolTip(tip)
        b.clicked.connect(fn)
        tl.addWidget(b)
        v.fa_tools[key] = b
    v.fa_tools_box = tools
    nav = QFrame(stage)
    nav.setObjectName("faFloat")
    nl = QHBoxLayout(nav)
    nl.setContentsMargins(8, 5, 8, 5)
    nl.setSpacing(4)
    for text, tip, fn in (("⟲", "Girar a la izquierda", lambda: rotate(v, -30)),):
        b = _btn(text, tip=tip)
        b.clicked.connect(fn)
        nl.addWidget(b)
    v.fa_yaw = _label("0°", "faArt")
    v.fa_yaw.setMinimumWidth(36)
    v.fa_yaw.setAlignment(Qt.AlignCenter)
    nl.addWidget(v.fa_yaw)
    b = _btn("⟳", tip="Girar a la derecha")
    b.clicked.connect(lambda: rotate(v, 30))
    nl.addWidget(b)
    sep = QFrame()
    sep.setFixedSize(1, 22)
    sep.setStyleSheet("background: #2A3144;")
    nl.addWidget(sep)
    b = _btn("−", tip="Alejar")
    b.clicked.connect(lambda: zoom(v, 1 / 1.2))
    nl.addWidget(b)
    v.fa_zoom = _label("100 %", "faArt")
    v.fa_zoom.setMinimumWidth(46)
    v.fa_zoom.setAlignment(Qt.AlignCenter)
    nl.addWidget(v.fa_zoom)
    b = _btn("+", tip="Acercar")
    b.clicked.connect(lambda: zoom(v, 1.2))
    nl.addWidget(b)
    b = _btn("Encajar", tip="Toda la prenda a la vista")
    b.setObjectName("faFit")
    b.clicked.connect(lambda: fit(v))
    nl.addWidget(b)
    v.fa_nav = nav
    v.fa_nav.setProperty("assistantAvoid", True)     # = assistant_ui.AVOID: la mascota no tapa «Encajar»
    v.fa_hint = _label("Arrastra para girar · rueda o pellizco para zoom · toca un punto para colocar", "faHint")
    v.fa_hint.setParent(stage)
    v.fa_spots = []
    v.fa_stage_filter = _Stage(v)
    stage.installEventFilter(v.fa_stage_filter)

    pat = QFrame()                       # derecha: patrón a escala
    pat.setObjectName("faPat")
    pl = QVBoxLayout(pat)
    pl.setContentsMargins(14, 12, 14, 10)
    pl.setSpacing(8)
    head = QHBoxLayout()
    head.addWidget(_label("Patrón a escala", "faTitle"))
    head.addStretch(1)
    v.fa_pat_pin = _btn("Fijar", "faSmall", "Fijado: el patrón se queda a la vista", True)
    v.fa_pat_pin.setChecked(True)
    head.addWidget(v.fa_pat_pin)
    b = _btn("›", "faSmall", "Ocultar el patrón (solo la prenda 3D)")
    b.clicked.connect(lambda: v.set_view_mode("3d"))
    head.addWidget(b)
    pl.addLayout(head)
    row = QHBoxLayout()
    row.setSpacing(6)
    v.fa_piece_lbl = _label("Toda la prenda", "faPiece")
    row.addWidget(v.fa_piece_lbl)
    v.fa_art_lbl = _label("", "faArt")
    row.addWidget(v.fa_art_lbl)
    row.addStretch(1)
    v.fa_tech = {}
    for key, name in TECHS:
        b = _btn(name, "faSmall", "Técnica de impresión de este arte (la usan la ficha técnica y DTF)", True)
        b.clicked.connect(lambda _=False, k=key: _set_tech(v, k))
        row.addWidget(b)
        v.fa_tech[key] = b
    v.fa_clear = _btn("Quitar", "faSmall", "Quitar este arte de la pieza")
    v.fa_clear.clicked.connect(lambda: v._layer_op("delete"))
    row.addWidget(v.fa_clear)
    pl.addLayout(row)
    pl.addWidget(v.canvas, 1)
    v.fa_pat = pat
    while vs.count():
        vs.widget(0).setParent(None)
    vs.addWidget(stage)
    vs.addWidget(pat)
    vs.setStretchFactor(0, 3)
    vs.setStretchFactor(1, 2)
    vs.setSizes([700, 480])
    vs.setHandleWidth(1)
    return vs


def _set_tech(v, key: str) -> None:
    L = v._cur_layer()
    if L is None:
        return
    v._layer_set("tech", key, "Técnica del arte")
    update_header(v)


def update_header(v) -> None:
    g = v.cur()
    name = "Toda la prenda"
    if v.scope:
        mesh = v.meshes.get(v._key(g)) if g else None
        name = mesh["pieces"][v.scope]["name"] if mesh and v.scope in mesh["pieces"] else v.scope
    v.fa_piece_lbl.setText(name)
    L = v._cur_layer()
    v.fa_art_lbl.setText(L.get("name", "") if L else "Sin arte elegido")
    tech = (L or {}).get("tech", "dtf")
    for k, b in v.fa_tech.items():
        b.setChecked(L is not None and k == tech)
        b.setEnabled(L is not None)
    v.fa_clear.setEnabled(L is not None)
    target = "3D" if getattr(v, "fa_last_target", "2D") == "3D" else "2D"
    if v.scope:
        v.fa_banner.setText(f"Colocando en <b style='color:{ACCENT}'>{target} · {name}</b> · se ve en los dos")
        v.fa_banner.adjustSize()
        v.fa_banner.show()
    else:
        v.fa_banner.hide()
    _layout_stage(v)
    _update_dots(v)


# ------------------------------------------------------------------ cámara
def _cam_ok(v) -> bool:
    return getattr(v.viewer, "mesh", None) is not None


def rotate(v, deg: float) -> None:
    v.viewer.cam.yaw = (v.viewer.cam.yaw + deg + 180) % 360 - 180
    v.viewer.cameraChanged.emit()
    v.viewer.update()


def zoom(v, k: float) -> None:
    v.viewer.cam.dist = max(80.0, v.viewer.cam.dist / k)
    v.viewer.cameraChanged.emit()
    v.viewer.update()


def fit(v) -> None:
    if _cam_ok(v):
        v.viewer.cam.fit(v.viewer.mesh["bbox"])
        v.fa_fit_dist = v.viewer.cam.dist
    v.viewer.cameraChanged.emit()
    v.viewer.update()


def _camera_text(v) -> None:
    cam = v.viewer.cam
    v.fa_yaw.setText(f"{int(round(cam.yaw))}°")
    base = getattr(v, "fa_fit_dist", None) or cam.dist
    v.fa_zoom.setText(f"{int(round(100 * base / max(cam.dist, 1e-6)))} %")


def piece_spots(mesh, cam, w: int, h: int) -> list[tuple[str, str, float, float]]:
    """Un punto por pieza que mira a la cámara: (id, nombre, x, y) en píxeles del visor, del centro de lo visible."""
    if mesh is None or w <= 0 or h <= 0:
        return []
    proj, view = cam.matrices(w / max(h, 1))
    pv = np.asarray(proj) @ np.asarray(view)
    eye = np.asarray(cam.eye(), float)
    out = []
    for pid, pc in mesh["pieces"].items():
        pos = np.asarray(pc.get("pos"), float)
        nrm = pc.get("nrm")
        if pos.size == 0:
            continue
        if nrm is not None:
            nrm = np.asarray(nrm, float)
            face = ((eye - pos) * nrm).sum(axis=1) > 0
            if face.mean() < 0.35:
                continue
            pts = pos[face]
        else:
            pts = pos
        c = pts.mean(axis=0)
        p = pv @ np.array([c[0], c[1], c[2], 1.0])
        if p[3] <= 0:
            continue
        x, y = (p[0] / p[3] + 1) / 2 * w, (1 - p[1] / p[3]) / 2 * h
        if 0 <= x <= w and 0 <= y <= h:
            out.append((pid, pc.get("name", pid), float(x), float(y)))
    out.sort(key=lambda s: (s[3], s[2]))
    return out


def update_spots(v) -> None:
    for w in v.fa_spots:
        w.hide()
        w.deleteLater()
    v.fa_spots = []
    if not _cam_ok(v) or not v.stack.isVisible() or v.stack.currentWidget() is not v.viewer:
        _camera_text(v)
        return
    off = v.viewer.mapTo(v.fa_stage, v.viewer.rect().topLeft())
    for n, (pid, name, x, y) in enumerate(piece_spots(v.viewer.mesh, v.viewer.cam, v.viewer.width(),
                                                      v.viewer.height()), 1):
        box = QWidget(v.fa_stage)
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(5)
        b = QPushButton(str(n))
        b.setObjectName("faSpot")
        b.setProperty("on", pid == v.scope)
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip(f"Colocar en {name}")
        b.clicked.connect(lambda _=False, p=pid: _spot(v, p))
        h.addWidget(b)
        h.addWidget(_label(name, "faSpotName"))
        box.adjustSize()
        box.move(int(off.x() + x - 11), int(off.y() + y - 11))
        box.show()
        box.pf_piece = pid
        v.fa_spots.append(box)
    _camera_text(v)
    for w in (v.fa_banner, v.fa_tools_box, v.fa_nav):
        w.raise_()


def _spot(v, pid: str) -> None:
    v.fa_last_target = "3D"
    v._set_scope(pid)


def _layout_stage(v) -> None:
    st = v.fa_stage
    w, h = st.width(), st.height()
    v.fa_tools_box.adjustSize()
    v.fa_tools_box.move(14, max(14, (h - v.fa_tools_box.height()) // 2 - 40))
    v.fa_nav.adjustSize()
    v.fa_nav.move(max(0, w - v.fa_nav.width() - 14), max(0, h - v.fa_nav.height() - 14))
    v.fa_hint.setWordWrap(True)
    v.fa_hint.setFixedWidth(max(120, min(420, w - v.fa_nav.width() - 50)))
    v.fa_hint.adjustSize()
    v.fa_hint.move(16, max(0, h - v.fa_hint.height() - 22))
    v.fa_hint.setVisible(v.fa_hint.geometry().right() < v.fa_nav.x())   # estrecho: ni pisa la barra ni se corta
    if v.fa_banner.isVisible():
        v.fa_banner.adjustSize()
        v.fa_banner.move(max(0, (w - v.fa_banner.width()) // 2), 14)
    for x in (v.fa_banner, v.fa_tools_box, v.fa_nav, v.fa_hint):
        x.raise_()


class _Stage(QObject):
    def __init__(self, v):
        super().__init__(v)
        self.v = v

    def eventFilter(self, obj, e):
        if e.type() in (QEvent.Resize, QEvent.Show):
            _layout_stage(self.v)
            QTimer.singleShot(0, self.v, lambda: update_spots(self.v))
        return False


class _Target(QObject):
    """Dónde se tocó la pieza la última vez (para «Colocando en 2D/3D»)."""

    def __init__(self, v):
        super().__init__(v)
        self.v = v

    def eventFilter(self, obj, e):
        if e.type() == QEvent.MouseButtonPress:
            self.v.fa_last_target = "3D" if obj is self.v.viewer else "2D"
        return False


COLL_TAB = "fashion.collections"   # la pestaña de Colecciones en `SessionTabs`


def collections_shown(v) -> bool:
    w = getattr(v, "fa_work", None)
    return w is not None and w.currentWidget() is not getattr(v, "fa_garment_col", None)


def show_collections(v, on: bool) -> None:
    """Colecciones (maqueta aprobada «A, tabla») en la zona de trabajo en lugar de la prenda, con su pestaña junto a
    la del proyecto. La página es la de `fashion_collection_ui.page(v)` (una sola); `fashion_collection_ui.show`
    la refresca antes de llamar aquí."""
    import fashion_collection_ui as FCU
    w = getattr(v, "fa_work", None)
    page = FCU.page(v)
    if w is None:              # la vista sin esta distribución: en una ventana, como antes
        if on:
            if page.parent() is None:
                page.setWindowTitle("Fashion · Colecciones")
                page.resize(1180, 760)
            page.show()
            page.raise_()
        else:
            page.hide()
        return
    if w.indexOf(page) < 0:
        w.addWidget(page)
    w.setCurrentWidget(page if on else v.fa_garment_col)
    tabs = getattr(getattr(v, "fa_shell", None), "tabs", None)
    if tabs is None:
        return
    if on:
        tabs.show_screen(COLL_TAB, "Colecciones", I.icon("layers", 16).pixmap(16, 16))
        t = tabs.tabs.get(COLL_TAB)
        if t is not None and not getattr(t, "fa_hooked", False):
            t.close.clicked.connect(lambda: show_collections(v, False))   # × = vuelve a la prenda
            t.fa_hooked = True
    else:
        t = tabs.tabs.get("fashion")
        tabs.show_module("fashion", t.name.text() if t is not None else "")


def _install_tabs(v, shell) -> None:
    """Clic en la pestaña de Colecciones o en la del proyecto (`shell_wiring` mira `shell.tab_handlers`)."""
    if shell is None:
        return
    hs = getattr(shell, "tab_handlers", None)
    if hs is None:
        hs = shell.tab_handlers = {}

    def go(on: bool) -> None:
        shell.switch("fashion")
        import fashion_collection_ui as FCU
        if on:
            FCU.show(v, True)
        elif collections_shown(v):
            show_collections(v, False)

    hs[COLL_TAB] = lambda: go(True)
    hs["fashion"] = lambda: go(False)
    v.fa_hide = _Hide(v)
    v.installEventFilter(v.fa_hide)


class _Hide(QObject):
    """Al salir de Fashion, Colecciones se cierra (su pestaña queda): volver por el carril enseña la prenda."""

    def __init__(self, v):
        super().__init__(v)
        self.v = v

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Hide and obj is self.v and collections_shown(self.v):
            self.v.fa_work.setCurrentWidget(self.v.fa_garment_col)
        return False


class _Keys(QObject):
    """Tab pliega o abre el panel de la izquierda (si no se está escribiendo)."""

    def __init__(self, v):
        super().__init__(v)
        self.v = v

    def eventFilter(self, obj, e):
        if e.type() == QEvent.ShortcutOverride and e.key() == Qt.Key_Tab and not e.modifiers():
            from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QTextEdit
            if not isinstance(QApplication.focusWidget(), (QLineEdit, QPlainTextEdit, QTextEdit)):
                toggle_left(self.v)
                e.accept()
                return True
        return False


# ------------------------------------------------------------------ barra de abajo
def _bottom_bar(v, cam: QFrame) -> QFrame:
    cam.setObjectName("faBottom")
    cam.setAttribute(Qt.WA_StyledBackground, True)
    cam.setFixedHeight(52)
    for b in cam.findChildren(QPushButton):
        t = b.text()
        if t[:1].islower():
            b.setText(t[:1].upper() + t[1:])
    lay = cam.layout()
    lay.setContentsMargins(14, 8, 14, 8)
    lay.setSpacing(6)
    v.fa_saved = QLabel("")                                      # «Guardado · 12:30»: el proyecto se guarda solo
    v.fa_saved.setObjectName("meta")
    v.fa_saved.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # nunca ensancha la ventana
    v.fa_saved.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    at = lay.indexOf(v.c_mann)
    if at and lay.itemAt(at - 1).spacerItem() is not None:         # su sitio es el hueco que había
        lay.takeAt(at - 1)
        at -= 1
    lay.insertWidget(at, v.fa_saved, 1)
    lay.insertSpacing(at + 1, 6)
    return cam


# ------------------------------------------------------------------ envolturas
def _toast(v, text: str) -> None:
    """Los avisos de la vista: iban a la etiqueta de la barra antigua, que ya no se ve."""
    t = v.fa_toast
    if text.startswith(("Guardado ", "Cambios sin guardar", "No se pudo guardar")) and hasattr(v, "fa_saved"):
        v.fa_saved.setText("No se pudo guardar" if text.startswith("No se") else text)
        v.fa_saved.setToolTip(text)
    if not text or text.startswith(("Guardado ", "Cambios sin guardar")):   # el guardado automático no avisa
        return
    t.setText(text)
    t.adjustSize()
    t.move(max(0, (v.width() - t.width()) // 2), 62)
    t.show()
    t.raise_()
    v.fa_toast_t.start(4500)


def _need_garment(v) -> None:
    """Hace falta una prenda: se enseña el catálogo."""
    if not collections_shown(v):
        select_group(v, "garment")


def _wrap(v) -> None:
    v.fa_toast = QLabel(v)
    v.fa_toast.setObjectName("faBanner")
    v.fa_toast.hide()
    v.fa_toast_t = QTimer(v)
    v.fa_toast_t.setSingleShot(True)
    v.fa_toast_t.timeout.connect(v.fa_toast.hide)
    lbl_set = v.saved_lbl.setText

    def saved(text: str) -> None:
        lbl_set(text)
        _toast(v, text)
    v.saved_lbl.setText = saved
    v.garmentNeeded.connect(lambda: _need_garment(v))
    orig_mode = v.set_view_mode

    def set_view_mode(mode: str) -> None:
        orig_mode(mode)
        v.fa_pat.setVisible(mode != "3d")
        v.fa_stage.setVisible(mode != "2d")
        v.canvas.setVisible(True)
        QTimer.singleShot(0, v, lambda: update_spots(v))
    v.set_view_mode = set_view_mode
    # los chips de modo, la lista de piezas y los clics llaman a `v.set_view_mode`/`v._set_scope` por la instancia

    orig_scope = v._set_scope

    def _set_scope(pid, from_cb: bool = False) -> None:
        orig_scope(pid, from_cb)
        update_header(v)
        update_spots(v)
    v._set_scope = _set_scope
    v.fa_target_filter = _Target(v)
    v.canvas.installEventFilter(v.fa_target_filter)
    if hasattr(v.canvas, "viewport"):
        v.canvas.viewport().installEventFilter(v.fa_target_filter)
    v.viewer.installEventFilter(v.fa_target_filter)

    orig_props = v._fill_layer_props

    def _fill_layer_props() -> None:
        orig_props()
        update_header(v)
    v._fill_layer_props = _fill_layer_props

    orig_show = v._show_mesh

    def _show_mesh(refit: bool) -> None:
        orig_show(refit)
        if refit and _cam_ok(v):
            v.fa_fit_dist = v.viewer.cam.dist
        update_header(v)
        QTimer.singleShot(0, v, lambda: update_spots(v))
    v._show_mesh = _show_mesh

    orig_fill = v._fill_props

    def _fill_props() -> None:
        orig_fill()
        _update_dots(v)
        if getattr(v, "fa_group", "") == "sizes":
            _fill_sizes(v)
    v._fill_props = _fill_props

    v.viewer.cameraChanged.connect(lambda: update_spots(v))


def refresh(v) -> None:
    """Al entrar en Fashion: los archivos de la sesión, la cabecera del patrón y los puntos."""
    if getattr(v, "fa_group", "") == "print":
        fill_files(v)
    update_header(v)
    update_spots(v)


# ------------------------------------------------------------------ menús del Shell
def _mirror(src: QMenu, title: str, parent: QMenu) -> QMenu:
    """Copia de un menú de fashion.py para el menú Foto, con las mismas acciones (el Shell borra lo que añade al
    rehacer el menú; así nunca borra los menús ni las acciones de la vista)."""
    m = QMenu(title, parent)
    for a in src.actions():
        if a.isSeparator():
            m.addSeparator()
        elif a.menu() is not None:
            m.addMenu(_mirror(a.menu(), a.text(), m))
        else:
            m.addAction(a)
    return m


def rename(v) -> None:
    from PySide6.QtWidgets import QInputDialog
    name, ok = QInputDialog.getText(v, "Cambiar el nombre", "Nombre del proyecto:", text=v.name.text())
    if ok and name.strip():
        v.name.setText(name.strip())
        v._rename_project()


def _reg(v, menu, label: str, aid: str, icon: str | None = None):
    """Entrada de menú desde el registro común: su función (`fashion_actions.handlers`) y sus teclas en la columna
    de atajos. Las teclas las pone la ventana de Fashion (`via="host"`): aquí solo se muestran, sin repetirlas."""
    import actions.bind as AB
    import fashion_actions as FA
    fn = FA.handlers(v).get(aid)
    keys = AB.keys_for(aid)
    text = label + ("\t" + AB.display_keys(keys) if keys else "")
    a = menu.addAction(I.icon(icon, 16), text) if icon else menu.addAction(text)
    if fn is not None:
        a.triggered.connect(lambda _=False: fn())
    a.setData(aid)
    return a


def fill_photo_menu(v, menu, shell=None) -> list:
    """Menú Foto del Shell en Fashion: lo de la barra de arriba de fashion.py (proyectos, nombre, deshacer, vista,
    guardar imagen, DTF, ficha técnica y móvil) y añadir arte."""
    out = []
    mm = v.fa_old_menus
    if "projects" in mm:
        out.append(menu.addMenu(_mirror(mm["projects"], "Proyecto", menu)))
    out.append(menu.addAction("Cambiar el nombre del proyecto…", lambda: rename(v)))
    out.append(menu.addSeparator())
    out.append(_reg(v, menu, "Deshacer", "fashion.edit.undo", "undo"))
    out.append(_reg(v, menu, "Rehacer", "fashion.edit.redo", "redo"))
    out.append(menu.addSeparator())
    add = QMenu("Añadir a la pieza", menu)
    _reg(v, add, "Imagen o SVG…", "fashion.art.image")
    _reg(v, add, "Convertir en vector…", "fashion.art.vectorize")
    _reg(v, add, "Texto…", "fashion.art.text")
    _reg(v, add, "Dorsal (nombre y número)…", "fashion.art.jersey")
    out.append(menu.addMenu(add))
    if "view" in mm:
        out.append(menu.addMenu(_mirror(mm["view"], "Vista, fondo y sombras", menu)))
    out.append(menu.addSeparator())
    out.append(_reg(v, menu, "Guardar imagen…", "fashion.file.save_image", "image"))
    import free_export as FE
    import free_export_ui as FEU
    # versión gratuita (D-274): las de taller y el 3D editable se ven, con su motivo
    out.append(_reg(v, menu, "Exportar en 3D (GLB)…", "fashion.file.export_glb", "export"))
    FEU.tag(out[-1], "fashion", FE.VECTOR, "Exportar en 3D (GLB)")
    out.append(_reg(v, menu, "Vídeo de la prenda girando…", "fashion.file.turntable", "image"))
    out.append(_reg(v, menu, "Enviar a DTF…", "fashion.file.send_dtf", "export"))
    FEU.tag(out[-1], "fashion", FE.PRINT, "Enviar a DTF")
    if shell is not None and hasattr(shell, "open_in"):
        out.append(menu.addAction("Enviar a RENDER", lambda: to_render(v, shell)))
    out.append(_reg(v, menu, "Ficha técnica…", "fashion.file.techpack", "review"))
    FEU.tag(out[-1], "fashion", FE.PRINT, "La ficha técnica")
    if "mobile" in mm:
        out.append(menu.addMenu(_mirror(mm["mobile"], "Móvil", menu)))
    return out


def to_render(v, shell) -> bool:
    """La prenda abierta, a RENDER (enlazada: si cambia aquí, allí avisa), con vuelta a FASHION."""
    import shell_open as SO
    v.save_now()
    ref, g = SO.current_ref(shell), v.cur()
    if not ref or g is None:
        return False
    return SO.open_in(shell, "render", None, "fashion", True) and shell.render.bring_item("garment", ref, g["id"])


def fill_window_menu(v, menu) -> list:
    out = []
    a = menu.addAction("Panel de la izquierda  (Tab)", lambda: toggle_left(v))
    a.setCheckable(True)
    a.setChecked(v.fa_left.isVisibleTo(v))
    out.append(a)
    a = menu.addAction("Patrón a escala", lambda: v.set_view_mode("3d" if v.fa_pat.isVisibleTo(v) else "split"))
    a.setCheckable(True)
    a.setChecked(v.fa_pat.isVisibleTo(v))
    out.append(a)
    a = _reg(v, menu, "Colecciones", "fashion.window.collections", "layers")
    a.setCheckable(True)
    a.setChecked(collections_shown(v))
    out.append(a)
    out.append(menu.addSeparator())
    for key, name in GROUPS:
        out.append(menu.addAction(name, lambda k=key: select_group(v, k)))
    return out
