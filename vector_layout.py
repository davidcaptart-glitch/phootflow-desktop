"""Vector con la distribución aprobada (maqueta «VectorMezcla» del lienzo «PhootFlow · Estilo común por módulos»:
«B + precisión de C»).

Encima, la barra de contexto: DIBUJO con los grupos Dibujar · Formas · Nodos · Texto · Color · Combinar (el elegido
en verde, el color de Vector), las opciones de la herramienta y a la derecha «Precisión: reglas y cuadrícula»,
«Simetría: …», «Imán ✓», Deshacer y Rehacer. Debajo, el lienzo entero con reglas y cuadrícula; flotando sobre él, la
paleta de herramientas del grupo (botones de 48 px), el regulador vertical del trazo (o del tamaño del pincel), la
tarjeta de lo elegido (X, Y, An, Al, relleno y trazo, plano/lineal/radial, grosor y los colores del documento) junto
a la selección, la píldora de la herramienta abajo en el centro y «Capas ▴» abajo a la derecha, que despliega las capas.

No reescribe vector.py: coloca sus piezas (los mismos controles, menús y métodos) donde dice la maqueta. Los menús
de la barra de Vector (Archivo, Ver, Simetría, Perspectiva, Alinear, ordenar, Buscatrazos…) quedan en el menú Foto
del Shell; los paneles acoplables y los modos (Vector, Pincel, Exportar), en Ventana.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRectF, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QMenu, QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

import edits_layout as EDL
import fold_panel as FP
import graphics_color as GC
import icons as I
import studio_layout as SL
import theme as T
import vector as VEC
import vector_canvas as VC
import vector_dibujo as VD
import vector_model as VM
import vector_ops as VO
import vector_studio as VST
import vector_symmetry as VSY
import vector_symmetry_ui as VSYU

GREEN = VD.GREEN


def _glass(a: int) -> str:
    """El color de los paneles, un poco transparente: lo que flota encima del lienzo."""
    c = QColor(T.SURFACE)
    return f"rgba({c.red()},{c.green()},{c.blue()},{a})"


# grupo: (nombre, herramientas de la paleta flotante) con el reparto aprobado de `vector_dibujo` (Selección y Mano
# siempre; las acciones del grupo —simplificar, texto en trazado, Buscatrazos…— las pone `select_group`)
GROUPS = [(g, n, [it[1] for it in VD.items(g) if it[0] == "tool"]) for g, n, _its in VD.GROUPS]
TOOL_GROUP: dict[str, str] = {t: g for g, _n, _its in VD.GROUPS for t in VD.tools(g)}
STYLE_TOOLS = {"rect", "ellipse", "polygon", "line", "pen", "pencil", "text", "fill"}
AVOID = "assistantAvoid"   # = assistant_ui.AVOID
SYM_SHORT = {"v": "vertical", "h": "horizontal", "vh": "los dos ejes", "radial": "radial", "kaleido": "caleidoscopio"}

QSS = f"""
QFrame#vxCtx {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QFrame#vxCtx QFrame#vecCtx {{ background: transparent; border: 0; }}
QLabel#vxLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QFrame#vxSeg {{ background: {T.BORDER}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QPushButton#vxGroup {{ height: 34px; min-height: 34px; padding: 0 16px; border: 0; border-radius: 7px;
    background: transparent; color: {T.ICON}; font-size: 13px; font-weight: 600; }}
QPushButton#vxGroup:hover {{ color: {T.TEXT_STRONG}; }}
QPushButton#vxGroup:checked {{ background: {GREEN}; color: {T.CHROME}; }}
QPushButton#vxChip, QToolButton#vxChip {{ height: 28px; min-height: 28px; padding: 0 11px; border-radius: 7px;
    border: 1px solid {T.EDGE}; background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#vxChip:hover, QToolButton#vxChip:hover {{ color: {T.TEXT_STRONG}; border-color: {T.EDGE_HOVER}; }}
QPushButton#vxChip:disabled {{ color: {T.FAINT}; }}
QToolButton#vxChipOn {{ height: 28px; min-height: 28px; padding: 0 11px; border-radius: 7px;
    border: 1px solid {GREEN}; background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; font-size: 12px; }}
QToolButton#vxChip::menu-indicator, QToolButton#vxChipOn::menu-indicator {{ image: none; }}
QFrame#vxPalette {{ background: {_glass(235)}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QPushButton#vxTool {{ padding: 0; margin: 0; border: 0; border-radius: 9px; background: transparent; }}
QPushButton#vxTool:hover {{ background: {T.SURFACE_3}; }}
QPushButton#vxTool:checked {{ background: {T.SURFACE_4}; border: 1px solid {GREEN}; }}
QFrame#vxCard {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QFrame#vxCard QLabel {{ color: {T.TEXT_SOFT}; font-size: 12px; }}
QFrame#vxField {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 7px; }}
QFrame#vxField QLabel {{ color: {T.MUTED}; font-size: 12px; }}
QFrame#vxField QDoubleSpinBox {{ background: transparent; border: 0; color: {T.TEXT_STRONG}; font-size: 12px; padding: 0; }}
QPushButton#vxKind {{ height: 44px; min-height: 44px; border-radius: 10px; border: 1px solid {T.EDGE};
    background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#vxKind:checked {{ border: 1px solid {GREEN}; background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}
QToolButton#vxAlign {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 11px; padding: 0; }}
QToolButton#vxAlign:hover {{ color: {T.TEXT_STRONG}; }}
QToolButton#vxAlign::menu-indicator {{ image: none; }}
QFrame#vxPill {{ background: {_glass(240)}; border: 1px solid {GREEN}; border-radius: 18px; }}
QPushButton#vxLayersBtn {{ background: {_glass(240)}; border: 1px solid {T.EDGE}; border-radius: 12px;
    color: {T.TEXT_SOFT}; font-size: 12px; padding: 8px 12px; }}
QPushButton#vxLayersBtn:hover {{ color: {T.TEXT_STRONG}; border-color: {T.EDGE_HOVER}; }}
QFrame#vxLayers {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 14px; }}
QLabel#vxToast {{ background: {_glass(240)}; border: 1px solid {T.EDGE}; border-radius: 16px; color: {T.TEXT};
    padding: 7px 14px; font-size: 12px; }}
"""


class VectorVSlider(EDL.VSlider):
    ACCENT = GREEN

    def number(self) -> str:
        """Un trazo fino es de décimas de milímetro: redondeado salía «0 mm»."""
        if self.value >= 10 or abs(self.value - round(self.value)) < 0.005:
            return super().number()
        return f"{self.value:.2f}".rstrip("0").rstrip(".").replace(".", ",")


class VectorBar(SL.BarSlider):
    ACCENT = GREEN


class _Swatch(GC.ColorButton):
    """Cuadrado de color de 30 px de la tarjeta (relleno o trazo); el borde verde = el que se edita."""

    def __init__(self, value, active=False):
        super().__init__(value, allow_none=True)
        self.active = active
        self.setFixedSize(30, 30)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def set(self, v):
        self.value = v or "#00000000"
        self.setText("")
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(3, 3, self.width() - 6, self.height() - 6)
        path = QPainterPath()
        path.addRoundedRect(r, 5, 5)
        c = QColor(self.value)
        if c.alpha() == 0:   # sin color: blanco con la raya roja
            p.fillPath(path, QColor(T.WHITE))
            p.setPen(QPen(QColor(T.DANGER), 2))
            p.drawLine(r.bottomLeft(), r.topRight())
        else:
            p.fillPath(path, c)
        on = getattr(self, "active", False)
        p.setPen(QPen(QColor(GREEN if on else T.EDGE_HOVER), 2 if on else 1))
        p.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2) if on else r, 6, 6)


class _CanvasFilter(QObject):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Resize:
            place(self.view)
        elif ev.type() == QEvent.MouseButtonPress and obj is self.view.canvas \
                and getattr(self.view, "vx_fold", None) is not None \
                and not self.view.vx_layers.geometry().contains(ev.position().toPoint()):
            self.view.vx_fold.touch()     # tocar el lienzo pliega Capas si no está fijada
        elif ev.type() == QEvent.EnabledChange and obj in (self.view.b_undo, self.view.b_redo):
            _sync_undo(self.view)
        return False


# ------------------------------------------------------------------ montaje

def _chip(text, fn=None, tip="", name="vxChip") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if fn:
        b.clicked.connect(lambda *_: fn())
    return b


def _menu_chip(text, menu, tip="") -> QToolButton:
    b = QToolButton()
    b.setObjectName("vxChip")
    b.setText(text)
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setPopupMode(QToolButton.InstantPopup)
    b.setMenu(menu)
    return b


def install(view, shell=None) -> None:
    v = view
    v.vx_shell = shell
    VD.register_icons()
    v.setStyleSheet((v.styleSheet() or "") + QSS + VD.qss())   # la barra «Dibujo» con los tokens de theme.py
    v.vx_settings = QSettings("PhootFlow", "PhootFlow")
    v.vx_group = "draw"
    v.vx_target = "fill"
    root = v.layout()
    top = root.itemAt(0).widget()     # barra de arriba de vector.py (menús, modos, orden, Buscatrazos…)
    status = root.itemAt(3).widget()  # barra de estado
    v.vx_top = top
    v.vx_top_items = [w for cls in (QToolButton, QPushButton) for w in top.findChildren(cls) if w.parent() is top]
    v.vx_top_items.sort(key=lambda w: top.layout().indexOf(w))
    for w in (top, status, v.ctx):
        root.removeWidget(w)
    top.hide()
    status.hide()
    old_pal = v.host.centralWidget().layout().itemAt(0).widget()   # barra de herramientas de la izquierda
    old_pal.hide()
    v.vx_old = [top, status, old_pal]
    root.insertWidget(0, _build_ctx(v))
    for b in v.vx_group_btn.values():          # el elegido va en negrita: que quepa sin cortarse
        b.ensurePolished()
        f = QFont(b.font())
        f.setBold(True)
        b.setMinimumWidth(QFontMetrics(f).horizontalAdvance(b.text()) + 36)
    v.canvas.setStyleSheet("")
    _take_layers(v)
    _build_floating(v)
    _wire(v)
    select_group(v, v.vx_settings.value("vector/group", "draw") or "draw")
    _apply_docks(v)
    refresh(v)


class _Strip(QScrollArea):
    """Las opciones de la herramienta: si no caben, conservan su ancho y se recorren con «›» o la rueda (antes se montaban)."""

    def __init__(self, inner: QWidget):
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)     # no ensancha la ventana
        self.setFixedHeight(40)
        self.setStyleSheet("QScrollArea{background:transparent;}")
        self.setWidget(inner)
        self.viewport().setAutoFillBackground(False)
        inner.setAutoFillBackground(False)
        self.more = QToolButton(self)
        self.more.setText("›")
        self.more.setToolTip("Más opciones (también con la rueda del ratón)")
        self.more.setStyleSheet(f"background:{T.CHROME};color:{T.TEXT};border-radius:4px;")
        self.more.clicked.connect(lambda: self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + self.width() - 60))
        self.horizontalScrollBar().rangeChanged.connect(self._mark)
        self.horizontalScrollBar().valueChanged.connect(self._mark)

    def _mark(self, *_a) -> None:
        sb = self.horizontalScrollBar()
        self.more.setVisible(sb.value() < sb.maximum())
        self.more.setGeometry(self.width() - 18, 5, 18, 30)
        self.more.raise_()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._mark()

    def wheelEvent(self, e) -> None:
        sb = self.horizontalScrollBar()
        sb.setValue(sb.value() - (e.angleDelta().y() or e.angleDelta().x()) // 2)
        e.accept()


def _build_ctx(v) -> QFrame:
    bar = QFrame()
    bar.setObjectName("vxCtx")
    bar.setFixedHeight(46)
    h = QHBoxLayout(bar)
    h.setContentsMargins(10, 0, 10, 0)     # con la barra de TATTOO al lado, cabe en una pantalla de 1366
    h.setSpacing(8)
    lb = QLabel("DIBUJO")
    lb.setObjectName("vxLbl")
    h.addWidget(lb)
    seg = QFrame()
    seg.setObjectName("vxSeg")
    sh = QHBoxLayout(seg)
    sh.setContentsMargins(3, 3, 3, 3)
    sh.setSpacing(2)
    g = QButtonGroup(bar)
    v.vx_group_btn = {}
    for key, name, _tools in GROUPS:
        b = QPushButton(name)
        b.setObjectName("vxGroup")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, k=key: select_group(v, k))
        g.addButton(b)
        sh.addWidget(b)
        v.vx_group_btn[key] = b
    h.addWidget(seg)
    v.vx_group_extra = {}   # Buscatrazos, compuesto y símbolos van en la paleta flotante del grupo Combinar
    # opciones de la herramienta (la barra de contexto de vector.py, sin su título ni su pista: van en la píldora)
    v.ctx.title.hide()
    v.ctx.hint.hide()
    v.ctx.setFixedHeight(40)
    v.ctx.lay.addStretch(1)
    v.b_topath.setText("A trazado")   # cabe con las demás opciones (la ayuda lo dice entero)
    v.vx_ctx_strip = _Strip(v.ctx)
    h.addWidget(v.vx_ctx_strip, 1)
    v.vx_prec = _menu_chip("Precisión: reglas y cuadrícula", v.view_menu, "Reglas, guías, cuadrícula e imán")
    v.vx_sym = _menu_chip("Simetría: no", v.sym_menu, "Simetría en vivo (en el grupo elegido o en la capa)")
    v.vx_snap = _chip("Imán ✓", lambda: v.toggle_view("snap"), "Imán (Ctrl+U)")
    v.vx_undo = _chip("Deshacer", v.undo, "Deshacer (Ctrl+Z)")
    v.vx_redo = _chip("Rehacer", v.redo, "Rehacer (Ctrl+Mayús+Z)")
    for w in (v.vx_prec, v.vx_sym, v.vx_snap, v.vx_undo, v.vx_redo):
        h.addWidget(w)
    return bar


def _take_layers(v) -> None:
    """El panel Capas sale de los paneles acoplables: se despliega desde «Capas ▴» abajo a la derecha."""
    d = v.host.docks.pop("layers", None)
    card = QFrame(v.canvas)
    card.setObjectName("vxLayers")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(8, 8, 8, 8)
    v.vx_layers_lay = lay
    if d is not None:
        w = d.widget()
        v.host.removeDockWidget(d)
        d.hide()
        w.setParent(card)
        lay.addWidget(w)
        w.show()
        # fuera del todo: `restoreState` (al volver de Pincel o Exportar) lo sacaba otra vez, vacío
        d.setObjectName("")
        d.setParent(None)
        d.deleteLater()
    card.resize(300, 380)
    card.hide()
    v.vx_layers = card
    btn = QPushButton("Capas ▴", v.canvas)
    btn.setObjectName("vxLayersBtn")
    btn.setCursor(Qt.PointingHandCursor)
    btn.setToolTip("Capas: ordenar, agrupar, ocultar y bloquear")
    btn.clicked.connect(lambda: toggle_layers(v))
    btn.setProperty(AVOID, True)    # la mascota del asistente se pone encima, no lo tapa
    card.setProperty(AVOID, True)
    v.vx_layers_btn = btn


def toggle_layers(v, on=None) -> None:
    f = getattr(v, "vx_fold", None)
    on = (not v.vx_layers.isVisible()) if on is None else bool(on)
    if f is not None:
        f.set_open(on)          # Fold avisa con changed → _layers_changed
        return
    v.vx_layers.setVisible(on)
    _layers_changed(v)


def _layers_changed(v) -> None:
    refresh_layers_btn(v)
    place(v)


def refresh_layers_btn(v) -> None:
    n = len(VM.layers(v.doc)) if v.doc else 0
    f = getattr(v, "vx_fold", None)
    on = f.is_open() if f is not None else v.vx_layers.isVisible()
    v.vx_layers_btn.setText(f"Capas {'▾' if on else '▴'}   {n}")
    v.vx_layers_btn.adjustSize()


def _field(text, spin) -> QFrame:
    f = QFrame()
    f.setObjectName("vxField")
    f.setFixedHeight(30)
    h = QHBoxLayout(f)
    h.setContentsMargins(8, 0, 8, 0)
    h.setSpacing(6)
    lab = QLabel(text)
    lab.setMinimumWidth(16)
    h.addWidget(lab)
    h.addWidget(spin, 1)
    return f


def _spin() -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(-1e6, 1e6)
    s.setDecimals(1)
    # (con NoButtons el tema deja el campo de 1 px: se quitan las flechas por QSS)
    s.setKeyboardTracking(False)
    s.setMinimumWidth(30)
    s.setStyleSheet(f"QDoubleSpinBox {{ background: transparent; border: 0; padding: 0; margin: 0; color: {T.TEXT_STRONG}; "
                    "font-size: 12px; } QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 0; border: 0; }")
    return s


def _build_floating(v) -> None:
    c = v.canvas
    # paleta de herramientas
    pal = QFrame(c)
    pal.setObjectName("vxPalette")
    pv = QVBoxLayout(pal)
    pv.setContentsMargins(6, 6, 6, 6)
    pv.setSpacing(4)
    pv.setSizeConstraint(QVBoxLayout.SetFixedSize)
    v.vx_tools_lay = pv
    v.vx_tool_btn = {}
    v.vx_palette = pal
    # regulador vertical: grosor del trazo, o el tamaño del pincel, la pintura, el borrador o el grosor
    vc = QFrame(c)
    vc.setObjectName("vxPalette")
    vh = QHBoxLayout(vc)
    vh.setContentsMargins(8, 10, 8, 10)
    v.vx_vs = VectorVSlider("Trazo", 0, 50, lambda val: _vset(v, val))
    vh.addWidget(v.vx_vs)
    v.vx_vcard = vc
    # tarjeta de lo elegido
    card = QFrame(c)
    card.setObjectName("vxCard")
    card.setFixedWidth(250)
    cv = QVBoxLayout(card)
    cv.setContentsMargins(14, 14, 14, 14)
    cv.setSpacing(10)
    head = QHBoxLayout()
    v.vx_card_title = QLabel("")
    v.vx_card_title.setObjectName("vxLbl")
    head.addWidget(v.vx_card_title, 1)
    al = QToolButton()
    al.setObjectName("vxAlign")
    al.setText("▾ Alinear")
    al.setCursor(Qt.PointingHandCursor)
    al.setPopupMode(QToolButton.InstantPopup)
    al.setMenu(v.align_menu)
    al.setToolTip("Alinear y distribuir")
    head.addWidget(al)
    cv.addLayout(head)
    grid = QGridLayout()
    grid.setSpacing(6)
    v.vx_box = {}
    for k, (key, text) in enumerate((("x", "X"), ("y", "Y"), ("w", "An"), ("h", "Al"))):
        s = _spin()
        s.setToolTip({"x": "Posición horizontal", "y": "Posición vertical", "w": "Ancho", "h": "Alto"}[key])
        s.valueChanged.connect(lambda val, key=key: v._set_box(**{key: val}))
        v.vx_box[key] = s
        grid.addWidget(_field(text, s), k // 2, k % 2)
    cv.addLayout(grid)
    row = QHBoxLayout()
    row.setSpacing(8)
    v.vx_fill = _Swatch("#7E9A6C", active=True)
    v.vx_fill.setToolTip("Relleno: clic para elegir el color")
    v.vx_fill.changed.connect(lambda col: v._color_from_panel("fill", VEC._from_btn(col), ""))
    v.vx_stroke = _Swatch("#5F7A52")
    v.vx_stroke.setToolTip("Trazo: clic para elegir el color")
    v.vx_stroke.changed.connect(lambda col: v._color_from_panel("stroke", col, ""))
    for sw, key in ((v.vx_fill, "fill"), (v.vx_stroke, "stroke")):
        sw.pressed.connect(lambda key=key: _target(v, key))
    lf = QLabel("Relleno")
    lt = QLabel("Trazo")
    row.addWidget(v.vx_fill)
    row.addWidget(lf, 1)
    row.addWidget(v.vx_stroke)
    row.addWidget(lt)
    cv.addLayout(row)
    kinds = QHBoxLayout()
    kinds.setSpacing(6)
    kg = QButtonGroup(card)
    v.vx_kind = {}
    for key, text in (("flat", "Plano"), ("linear", "Lineal"), ("radial", "Radial")):
        b = QPushButton(text)
        b.setObjectName("vxKind")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip({"flat": "Color plano", "linear": "Degradado lineal", "radial": "Degradado radial"}[key])
        b.clicked.connect(lambda _=False, k=key: (v._set_paint_target(v.vx_target), v._paint_kind(k)))
        kg.addButton(b)
        kinds.addWidget(b)
        v.vx_kind[key] = b
    cv.addLayout(kinds)
    v.vx_width = VectorBar("stroke_w", "Grosor", 0, 50, 0.5, 1.0)
    v.vx_width.changed.connect(lambda _k, val, _f: v.f_sw.setValue(val))
    cv.addWidget(v.vx_width)
    sw_row = QHBoxLayout()
    sw_row.setSpacing(6)
    v.vx_sw_row = sw_row
    v.vx_doc_sw = []
    for _ in range(6):
        b = _Swatch("#00000000")
        b.setFixedSize(30, 30)
        b.clicked.disconnect()
        b.clicked.connect(lambda _=False, b=b: v._color_from_panel(v.vx_target, b.value, ""))
        sw_row.addWidget(b)
        v.vx_doc_sw.append(b)
    sw_row.addStretch(1)
    cv.addLayout(sw_row)
    card.hide()
    v.vx_card = card
    # píldora de la herramienta
    pill = QFrame(c)
    pill.setObjectName("vxPill")
    ph = QHBoxLayout(pill)
    ph.setContentsMargins(16, 10, 16, 10)
    ph.setSpacing(12)
    v.vx_pill_name = QLabel("")
    v.vx_pill_name.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600; font-size: 13px;")
    v.vx_pill_hint = QLabel("")
    v.vx_pill_hint.setStyleSheet(f"color: {T.MUTED}; font-size: 13px;")
    ph.addWidget(v.vx_pill_name)
    ph.addWidget(v.vx_pill_hint)
    v.vx_pill = pill
    # avisos (la barra de estado de vector.py)
    toast = QLabel(c)
    toast.setObjectName("vxToast")
    toast.hide()
    v.vx_toast = toast
    v.vx_toast_t = QTimer(v)
    v.vx_toast_t.setSingleShot(True)
    v.vx_toast_t.timeout.connect(toast.hide)
    v.vx_filter = _CanvasFilter(v)
    c.installEventFilter(v.vx_filter)
    v.b_undo.installEventFilter(v.vx_filter)
    v.b_redo.installEventFilter(v.vx_filter)
    for w in (pal, vc, card, pill, v.vx_layers, v.vx_layers_btn):
        w.raise_()


def _target(v, key: str) -> None:
    """Relleno o trazo: el que editan Plano/Lineal/Radial y los colores del documento."""
    v.vx_target = key
    v.vx_fill.active = key == "fill"
    v.vx_stroke.active = key == "stroke"
    v.vx_fill.update()
    v.vx_stroke.update()
    v._set_paint_target(key)
    refresh(v)


def _vslider_target(v):
    """(nombre, widget de vector.py) que mueve el regulador vertical con la herramienta actual."""
    t = v.canvas.tool
    if t == "brush":
        return "Tamaño", v.b_size
    if t == "paint":
        return "Tamaño", v.r_size
    if t == "erase":
        return "Tamaño", v.e_size
    if t == "width":
        return "Tamaño", v.w_size
    if t in STYLE_TOOLS or (t in ("select", "direct") and v.canvas.sel):
        return "Trazo", v.f_sw
    return None, None


def _vset(v, val) -> None:
    _name, w = _vslider_target(v)
    if w is not None:
        w.setValue(val)


def _unit(v) -> str:
    return VSYU.UNITS.get(VSYU.unit(v.doc), ("px",))[0]


def place(v) -> None:
    if not hasattr(v, "vx_card"):
        return
    c = v.canvas
    left = 34 if c.view_opt("rulers") else 14
    _fit_palette(v, c.height() - left - 8)
    v.vx_palette.adjustSize()
    v.vx_palette.move(left, left)
    v.vx_vcard.adjustSize()
    below = left + v.vx_palette.height() + 14
    if below + v.vx_vcard.height() <= c.height() - 8:
        v.vx_vcard.move(left, below)
    else:                                     # en una ventana baja (portátil) no cabe debajo: al lado, entera
        v.vx_vcard.move(left + v.vx_palette.width() + 10, left)
    _pill_hint(v)
    v.vx_pill.adjustSize()
    v.vx_pill.move((c.width() - v.vx_pill.width()) // 2, c.height() - v.vx_pill.height() - 18)
    v.vx_layers_btn.adjustSize()
    bx = c.width() - v.vx_layers_btn.width() - 18
    by = c.height() - v.vx_layers_btn.height() - 18
    v.vx_layers_btn.move(bx, by)
    h = min(420, max(220, c.height() - 140))
    v.vx_layers.setGeometry(c.width() - 300 - 18, by - h - 8, 300, h)
    # la tarjeta, junto a lo elegido (a su derecha; si no cabe, a su izquierda); sin nada elegido, arriba a la derecha
    card = v.vx_card
    card.adjustSize()
    cw, ch = card.width(), card.height()
    x, y = c.width() - cw - 18, left
    box = VO.bbox_of(v.doc, c.sel) if (v.doc and c.sel) else None
    if box:
        pts = [c.to_screen(px, py) for px in (box[0], box[2]) for py in (box[1], box[3])]
        sx0, sx1 = min(p[0] for p in pts), max(p[0] for p in pts)
        sy0 = min(p[1] for p in pts)
        x = sx1 + 40 if sx1 + 40 + cw < c.width() - 12 else sx0 - 40 - cw
        y = sy0
    x = max(left + 70, min(int(x), c.width() - cw - 12))
    y = max(left, min(int(y), c.height() - ch - 70))
    card.move(x, y)
    v.vx_toast.adjustSize()
    v.vx_toast.move((c.width() - v.vx_toast.width()) // 2, left + 4)
    for w in (v.vx_palette, v.vx_vcard, card, v.vx_pill, v.vx_layers, v.vx_layers_btn, v.vx_toast):
        w.raise_()


def _fit_palette(v, room: int) -> None:
    """En un lienzo bajo (dentro de TATTOO, en un portátil) los botones encogen: ninguna herramienta queda fuera."""
    lay = v.vx_tools_lay
    n = sum(isinstance(lay.itemAt(i).widget(), (QPushButton, QToolButton)) for i in range(lay.count()))
    if not n:
        return
    size = max(24, min(48, (room - 24) // n - lay.spacing()))     # 24: márgenes y la raya
    for i in range(lay.count()):
        b = lay.itemAt(i).widget()
        if isinstance(b, (QPushButton, QToolButton)) and b.height() != size:
            b.setFixedSize(48, size)
    lay.activate()


def _pill_hint(v) -> None:
    """La ayuda de la herramienta, recortada solo si no cabe en el ancho que el lienzo tiene ahora."""
    hint = VC.HINTS.get(v.canvas.tool, "")
    fm = v.vx_pill_hint.fontMetrics()
    v.vx_pill_hint.setText(fm.elidedText(hint, Qt.ElideRight, max(120, v.canvas.width() - 420)))
    v.vx_pill_hint.setToolTip(hint)
    v.vx_pill_hint.setVisible(bool(hint))


def select_group(v, key: str) -> None:
    if key not in v.vx_group_btn:
        key = "draw"
    v.vx_group = key
    v.vx_group_btn[key].setChecked(True)
    v.vx_settings.setValue("vector/group", key)
    for k, w in v.vx_group_extra.items():
        w.setVisible(k == key)
    allowed = VST.PERSONAS.get(v.persona or "vector", {}).get("tools")
    entries = [it for it in VD.items(key) if it[0] != "tool" or allowed is None or it[1] in allowed]
    tools = [it[1] for it in entries if it[0] == "tool" and it[1] not in VD.ALWAYS]
    lay = v.vx_tools_lay
    while lay.count():
        it = lay.takeAt(0)
        if it.widget() is not None:
            it.widget().hide()
    g = QButtonGroup(v.vx_palette)
    for n, it in enumerate(entries):
        if n == len(VD.ALWAYS):          # Selección y Mano, una línea, lo del grupo
            sep = getattr(v, "vx_pal_sep", None)
            if sep is None:
                sep = v.vx_pal_sep = QFrame(v.vx_palette)
                sep.setObjectName("vxPalSep")
            lay.addWidget(sep)
            sep.show()
        b = _palette_button(v, it)
        if it[0] == "tool":
            g.addButton(b)
        lay.addWidget(b)
        b.show()
    v.vx_tool_group = g
    if tools and v.canvas.tool not in tools:
        v.canvas.set_tool(tools[0])
    elif not tools and v.canvas.tool not in VD.ALWAYS:
        v.canvas.set_tool("select")       # Combinar: solo acciones, con lo elegido
    else:
        refresh(v)


def _palette_button(v, it):
    """Botón de 48 px de la paleta: una herramienta, una acción del registro o un menú de acciones."""
    key = it[1] if it[0] == "tool" else it[1] + "|" + it[0]
    b = v.vx_tool_btn.get(key)
    if b is not None:
        return b
    from actions import bind as AB
    from actions import registry as R
    if it[0] == "tool":
        t = it[1]
        b = QPushButton(v.vx_palette)
        b.setCheckable(True)
        b.setIcon(I.icon(VEC.TOOL_ICONS.get(t, "cursor"), 22, T.TEXT, on=T.WHITE))
        name, key_ = VC.TOOLS.get(t, (t, ""))
        b.setToolTip(f"{name} ({key_.replace('Shift', 'Mayús')})" if key_ else name)
        b.clicked.connect(lambda _=False, k=t: v.canvas.set_tool(k))
    elif it[0] == "action":
        a = R.get(it[1])
        b = QPushButton(v.vx_palette)
        b.setIcon(I.icon(it[2], 22, T.TEXT))
        b.setToolTip(a.name if a else it[1])
        b.clicked.connect(lambda _=False, aid=it[1]: AB.run(aid))
    else:
        b = QToolButton(v.vx_palette)
        b.setIcon(I.icon(it[2], 22, T.TEXT))
        b.setToolTip(it[1])
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        for aid in it[3]:
            a = R.get(aid)
            if a is not None:
                m.addAction(a.name, lambda aid=aid: AB.run(aid))
        b.setMenu(m)
    b.setObjectName("vxTool")
    b.setFixedSize(48, 48)
    b.setIconSize(QSize(22, 22))
    b.setCursor(Qt.PointingHandCursor)
    v.vx_tool_btn[key] = b
    return b


def _on_tool(v, tool: str) -> None:
    g = VD.group_of(tool)
    if g is not None and g != v.vx_group:
        select_group(v, g)
        return
    refresh(v)


def _sync_undo(v) -> None:
    v.vx_undo.setEnabled(v.b_undo.isEnabled())
    v.vx_redo.setEnabled(v.b_redo.isEnabled())
    v.vx_undo.setToolTip(v.b_undo.toolTip())
    v.vx_redo.setToolTip(v.b_redo.toolTip())


def _colors(v) -> list:
    import vector_big as VBG
    return VBG.once(v.canvas, "colors", lambda: VM.doc_colors(v.doc))


def refresh(v) -> None:
    """Pone al día lo flotante con lo que tiene vector.py (después de su _refresh_panels)."""
    if not hasattr(v, "vx_card"):
        return
    c = v.canvas
    t = c.tool
    for k, b in v.vx_tool_btn.items():
        if b.isCheckable():
            b.setChecked(k == t)
    # píldora
    name, _key = VC.TOOLS.get(t, ("", ""))
    v.vx_pill_name.setText(name.split(" (")[0])
    _pill_hint(v)
    # regulador vertical
    label, w = _vslider_target(v)
    if w is not None:
        hi = 50.0 if w is v.f_sw else min(w.maximum(), 400.0)
        v.vx_vs.set(label, w.minimum(), hi, w.value(), " " + _unit(v) if w is v.f_sw else " px")
    v.vx_vcard.setVisible(w is not None)
    # tarjeta
    nodes = c.selected_nodes() if v.doc else []
    show = bool(nodes) or t in STYLE_TOOLS
    if show:
        if nodes:
            n0 = nodes[0]
            title = (n0.get("name") or VM.TYPE_NAMES.get(n0.get("type"), "Objeto")) if len(nodes) == 1 \
                else f"{len(nodes)} objetos"
        else:
            title = "Estilo de " + name.split(" (")[0].lower()
        v.vx_card_title.setText(title.upper())
        for key, src in (("x", v.f_x), ("y", v.f_y), ("w", v.f_w), ("h", v.f_h)):
            s = v.vx_box[key]
            s.blockSignals(True)
            s.setValue(src.value())
            s.setEnabled(bool(nodes))
            s.blockSignals(False)
        st = v._current_style()
        import vector_paint as VP
        for sw, key in ((v.vx_fill, "fill"), (v.vx_stroke, "stroke")):
            val = st.get(key)
            sw.set(VP.main_color(val) if isinstance(val, dict) else VEC._to_btn(val))
        cur = st.get(v.vx_target)
        kind = cur.get("type") if isinstance(cur, dict) else "flat"
        if kind in v.vx_kind:
            v.vx_kind[kind].setChecked(True)
        v.vx_width.set_value(v.f_sw.value())
        cols = (list(v.doc.get("swatches", [])) + _colors(v)) if v.doc else []
        seen = []
        for col in cols:
            if isinstance(col, str) and col not in seen:
                seen.append(col)
        for b, col in zip(v.vx_doc_sw, seen[:6] + [None] * 6):
            b.setVisible(col is not None)
            if col:
                b.set(col)
                b.setToolTip(col)
    v.vx_card.setVisible(show)
    # chips
    v.vx_snap.setText("Imán ✓" if c.view_opt("snap") else "Imán")
    v.vx_snap.setObjectName("vxChipOn" if c.view_opt("snap") else "vxChip")
    prec = bool(c.view_opt("rulers") or c.view_opt("grid"))
    v.vx_prec.setObjectName("vxChipOn" if prec else "vxChip")
    sym = None
    try:
        g = VSYU.target(v)
        sym = VSY.normalize(g.get("symmetry")) if g else None
    except Exception:
        sym = None
    v.vx_sym.setText("Simetría: " + (SYM_SHORT.get(sym["mode"], sym["mode"]) if sym else "no"))
    v.vx_sym.setObjectName("vxChipOn" if sym else "vxChip")
    for w in (v.vx_prec, v.vx_sym, v.vx_snap):
        w.style().unpolish(w)
        w.style().polish(w)
    # opciones de la herramienta: el estilo va en la tarjeta
    g_style = v.ctx.groups.get("style")
    if g_style is not None:
        g_style.hide()
    refresh_layers_btn(v)
    _sync_undo(v)
    place(v)


def _toast(v, text: str) -> None:
    if text:
        v.vx_toast.setText(text)
        v.vx_toast.show()
        v.vx_toast.raise_()
        place(v)
        v.vx_toast_t.start(4500)
    else:
        v.vx_toast.hide()


def _canvas_message(v, text: str) -> None:
    """Los avisos del lienzo (qué falta, qué se ha hecho), a la vista. La ayuda de la herramienta ya está en la
    píldora de abajo, y las medidas de un arrastre y lo de cada paso del ratón, junto al cursor: eso no se repite."""
    c = v.canvas
    if not text or c.drag is not None or text in VC.HINTS.values():
        return
    tt = c.tech_tools()
    pv = getattr(getattr(tt, "edit", None), "pv", None)
    if text == tt.hint() or (pv is not None and text == pv.text):
        return
    _toast(v, text)


def _apply_docks(v) -> None:
    """Paneles acoplables: ocultos salvo los que se abrieron desde Ventana (y los propios del modo)."""
    opened = set(str(v.vx_settings.value("vector/docks", "") or "").split(",")) - {""}
    own = set(VST.PERSONAS.get(v.persona or "vector", {}).get("own", ()))
    for k, d in v.host.docks.items():
        d.setVisible(k in opened or k in own)


def toggle_dock(v, key: str) -> None:
    d = v.host.docks.get(key)
    if d is None:
        return
    opened = set(str(v.vx_settings.value("vector/docks", "") or "").split(",")) - {""}
    on = not d.isVisible()
    if on:
        opened.add(key)
        if d.isFloating() or v.host.dockWidgetArea(d) == Qt.NoDockWidgetArea:
            v.host.addDockWidget(Qt.RightDockWidgetArea, d)
    else:
        opened.discard(key)
    d.setVisible(on)
    if on:
        d.raise_()
    v.vx_settings.setValue("vector/docks", ",".join(sorted(opened)))
    v.host.fix_tabs()


def _wire(v) -> None:
    c = v.canvas
    c.toolChanged.connect(lambda tool: _on_tool(v, tool))
    c.selectionChanged.connect(lambda *_: refresh(v))
    c.viewChanged.connect(lambda *_: place(v))
    c.viewOptionsChanged.connect(lambda *_: refresh(v))
    c.docChanged.connect(lambda *_: QTimer.singleShot(0, v, lambda: refresh(v)))
    lbl_set = v.st_msg.setText

    def status(text):
        lbl_set(text)
        _toast(v, text)
    v.st_msg.setText = status
    c.message.connect(lambda text: _canvas_message(v, text))   # el lienzo avisa por su señal, no por st_msg
    orig_persona = v.set_persona

    def set_persona(key):
        orig_persona(key)
        if hasattr(v, "vx_group_btn"):
            _apply_docks(v)
            select_group(v, v.vx_group)
    v.set_persona = set_persona
    orig_refresh = v._refresh_panels

    def refresh_panels():
        orig_refresh()
        refresh(v)
    v._refresh_panels = refresh_panels
    orig_open = v.open_path

    def open_path(*a, **k):
        r = orig_open(*a, **k)
        refresh(v)
        return r
    v.open_path = open_path
    QShortcut(QKeySequence("F7"), v, lambda: toggle_layers(v)).setContext(Qt.WidgetWithChildrenShortcut)
    v.vx_fold = FP.Fold("vector", "layers", v.vx_layers, "Capas", "right", default_open=False,
                        legacy_open="vector/layers")
    v.vx_layers_lay.insertWidget(0, v.vx_fold.title_bar())
    v.vx_fold.changed.connect(lambda _on: _layers_changed(v))
    # Tab: Capas y los paneles acoplados, como en Illustrator
    v.vx_docks_fold = FP.Many(lambda: list(v.host.docks.values()))
    import references_hook as RH
    RH.attach(v, v.host.centralWidget().layout(), "vector", RH.session_folder(v, v.vx_shell), "open_path")
    v.refs.calcoRequested.connect(lambda path, rid: v.set_calco(path, rid))
    FP.install_tab(v, [v.vx_fold, v.vx_docks_fold, v.refs_fold])
    _layers_changed(v)


# ------------------------------------------------------------------ menús del Shell

def _short(tip: str) -> str:
    t = tip.split("(")[0].split(":")[0].strip()
    return t or tip


def fill_photo_menu(v, menu, shell=None) -> list:
    """Menú Foto del Shell en Vector: los menús y botones de la barra de arriba de vector.py (que no se ve), en orden."""
    out = []
    loose = None
    after_align = False   # los botones de alinear sueltos repiten «Alinear y distribuir»
    has_pf = False
    skip = {v.b_undo, v.b_redo, v.b_snap, *v.persona_btn.values()}
    for w in v.vx_top_items:
        if w in skip:
            continue
        m = w.menu() if isinstance(w, QToolButton) else None
        if m is not None:
            m.setTitle(_short(w.toolTip()))
            if m.icon().isNull() and not w.icon().isNull():
                m.setIcon(w.icon())
            m.aboutToShow.emit()   # se rellenan al abrirse: así se sabe qué traen
            has_pf = has_pf or any(a.text() == "Buscatrazos" for a in m.actions())
            out.append(menu.addMenu(m))
            loose = None
            after_align = m is v.align_menu
            continue
        if isinstance(w, QPushButton) and w.objectName() == "primary":
            out.append(menu.addAction(w.icon(), "Exportar…  (Ctrl+E)", w.click))
            continue
        if w in v.pf_btns or after_align or isinstance(w, QPushButton):
            continue   # Buscatrazos: en la barra de contexto (grupo Combinar)
        if loose is None:
            loose = QMenu("Ordenar", menu)
            out.append(menu.addMenu(loose))
        loose.addAction(w.icon(), w.toolTip(), w.click)
    if not has_pf:
        comb = QMenu("Buscatrazos", menu)
        for b in v.pf_btns:
            a = comb.addAction(b.icon(), b.toolTip(), b.click)
            a.setEnabled(b.isEnabled())
        out.append(menu.addMenu(comb))
    out.append(menu.addSeparator())
    out.append(menu.addAction("Cambiar el nombre del documento…", lambda: rename(v)))
    return out


def rename(v) -> None:
    import shell_rename as SRN
    if v.doc and SRN.here(v, v.doc.get("name", ""), lambda n: (v.name_edit.setText(n), v._rename())):
        return
    name, ok = QInputDialog.getText(v, "Nombre del documento", "Nombre:", text=v.doc.get("name", "") if v.doc else "")
    if ok and name.strip():
        v.name_edit.setText(name.strip())
        v._rename()


def fill_window_menu(v, menu) -> list:
    out = []
    a = menu.addAction("Capas  (F7)", lambda: toggle_layers(v))
    a.setCheckable(True)
    a.setChecked(v.vx_fold.is_open())
    out.append(a)
    for key, d in v.host.docks.items():
        b = menu.addAction(d.windowTitle(), lambda key=key: toggle_dock(v, key))
        b.setCheckable(True)
        b.setChecked(d.isVisible())
        out.append(b)
    out.append(menu.addSeparator())
    for k, (key, p) in enumerate(VST.PERSONAS.items()):
        b = menu.addAction(f"Modo {p['name']}  (Ctrl+Alt+{k + 1})", lambda key=key: v.set_persona(key))
        b.setCheckable(True)
        b.setChecked(v.persona == key)
        out.append(b)
    return out
