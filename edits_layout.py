"""Edits con la distribución aprobada (maqueta «EditsMezcla» del lienzo «PhootFlow · Estilo común por módulos»).

Encima, la barra de contexto: EDICIÓN con los grupos Retoque · Pintar · Selección · Fotomontaje · Texto · Efectos (el
elegido en azul, el color de Edits), lo propio del grupo y de la herramienta, y a la derecha Deshacer, Rehacer y
«Retrato en un clic». A la izquierda, «Fotos de la sesión» (cuadrícula de dos columnas que se pliega; arrastrar una
foto al lienzo la añade como capa de imagen). En el centro, la foto con la paleta flotante de herramientas del grupo,
los reguladores verticales del pincel (tamaño, dureza, opacidad o fuerza), la píldora de sugerencias de retrato con
«Arreglar todo» y, abajo, la píldora de la herramienta. A la derecha, Capas (filas de 52 px, arrastrar para ordenar,
＋ Capa · Máscara · Grupo · fx) y debajo las propiedades de la capa elegida con reguladores de barra; Historial y
Exportar, plegados al final.

No reescribe edits.py: coloca sus piezas (los mismos controles y métodos) donde dice la maqueta. Los menús de Edits
(Imagen, Capa, Texto, Selección, Filtro) quedan en el menú Foto del Shell; los paneles, en Ventana.
"""
from __future__ import annotations

import os

import shiboken6
from PySide6.QtCore import QEvent, QMimeData, QObject, QPointF, QRect, QRectF, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDrag, QFont, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QListView,
                               QMenu, QPushButton, QSizePolicy, QStyle, QToolButton, QVBoxLayout, QWidget)

import brand_icons as BI
import edits as ED
import fold_panel as FP
import edits_ui as EUI
import studio as ST
import studio_layout as SL
import theme as T

FLOAT = T.either("rgba(13,16,24,240)", "SURFACE")   # avisos y píldoras sobre la foto
BLUE = BI.ACCENT["edits"]   # el acento de Edits (#4C8DF6)
LAYER_ROW = 56   # alto de una fila de capas (52 de la maqueta + aire)

# grupo: (nombre, herramientas de la paleta flotante)
GROUPS = [("retouch", "Retoque", ["heal", "clone", "patch", "fill", "light", "liquify"]),
          ("paint", "Pintar", ["brush", "eraser", "bucket", "eyedrop", "skin"]),
          ("select", "Selección", ["marquee", "lasso", "subject", "wand"]),
          ("montage", "Fotomontaje", ["move", "marquee", "lasso", "subject", "skin"]),
          ("text", "Texto", ["type", "move"]),
          ("effects", "Efectos", ["move", "skin"])]
TOOL_GROUP = {}
for _g, _n, _tools in GROUPS:
    for _t in _tools:
        TOOL_GROUP.setdefault(_t, _g)
TOOL_GROUP.update(hand="retouch", zoom="retouch")

QSS = f"""
QFrame#edCtx {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }}
QLabel#edLbl {{ color: {T.MUTED}; font-size: 10.5px; font-weight: 600; letter-spacing: 1px; }}
QFrame#edSeg {{ background: {T.BORDER}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QPushButton#edGroup {{ height: 34px; min-height: 34px; padding: 0 16px; border: 0; border-radius: 7px;
    background: transparent; color: {T.ICON}; font-size: 13px; font-weight: 600; }}
QPushButton#edGroup:hover {{ color: {T.WHITE}; }}
QPushButton#edGroup:checked {{ background: {BLUE}; color: {T.BORDER}; }}
QPushButton#edChip, QToolButton#edChip {{ height: 28px; min-height: 28px; padding: 0 11px; border-radius: 7px;
    border: 1px solid {T.EDGE}; background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#edChip:hover, QToolButton#edChip:hover {{ color: {T.WHITE}; border-color: {T.EDGE_HOVER}; }}
QPushButton#edChip:disabled {{ color: {T.FAINT}; }}
QPushButton#edChipHot {{ height: 28px; min-height: 28px; padding: 0 11px; border-radius: 7px;
    border: 1px solid {BLUE}; background: {T.SURFACE_2}; color: {T.WHITE}; font-size: 12px; }}
QToolButton#edChip::menu-indicator {{ image: none; }}
QFrame#edSide {{ background: {T.SURFACE}; }}
QFrame#edLeft {{ background: {T.SURFACE}; border-right: 1px solid {T.LINE}; }}
QFrame#edRight {{ background: {T.SURFACE}; border-left: 1px solid {T.LINE}; }}
QLabel#edTitle {{ color: {T.WHITE}; font-size: 12.5px; font-weight: 600; }}
QLabel#edH {{ color: {T.TEXT_STRONG}; font-size: 15px; font-weight: 600; }}
QLabel#edH2 {{ color: {T.TEXT_STRONG}; font-size: 13px; font-weight: 600; }}
QLabel#edMeta {{ color: {T.MUTED}; font-size: 11.5px; }}
QPushButton#edFold {{ width: 28px; height: 28px; min-width: 28px; border: 0; border-radius: 6px; background: {T.SURFACE_2};
    color: {T.ICON}; font-size: 14px; }}
QListWidget#edLib {{ background: transparent; border: 0; }}
QListWidget#edLayers {{ background: transparent; border: 0; outline: 0; }}
QPushButton#edLayerBtn, QToolButton#edLayerBtn {{ height: 40px; min-height: 40px; border-radius: 9px;
    border: 1px solid {T.EDGE}; background: {T.SURFACE_2}; color: {T.TEXT_SOFT}; font-size: 12px; }}
QPushButton#edLayerBtn:hover, QToolButton#edLayerBtn:hover {{ color: {T.WHITE}; border-color: {T.EDGE_HOVER}; }}
QToolButton#edLayerBtn::menu-indicator {{ image: none; }}
QFrame#edLine {{ background: {T.LINE}; min-height: 1px; max-height: 1px; }}
QFrame#edPalette {{ background: rgba(13,16,24,235); border: 1px solid {T.EDGE}; border-radius: 14px; }}
QPushButton#edTool {{ padding: 0; margin: 0; border: 0; border-radius: 9px; background: transparent; }}
QPushButton#edTool:hover {{ background: {T.SURFACE_3}; }}
QPushButton#edTool:checked {{ background: {T.SURFACE_4}; border: 1px solid {BLUE}; }}
QFrame#edPill {{ background: {FLOAT}; border: 1px solid {BLUE}; border-radius: 18px; }}
QFrame#edHints {{ background: {FLOAT}; border: 1px solid {T.EDGE}; border-radius: 23px; }}
QPushButton#edFix {{ height: 30px; min-height: 30px; padding: 0 14px; border: 0; border-radius: 15px;
    background: {BLUE}; color: {T.BORDER}; font-weight: 600; font-size: 12px; }}
QPushButton#edX {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 13px; padding: 0 6px; }}
QLabel#edToast {{ background: {FLOAT}; border: 1px solid {T.EDGE}; border-radius: 16px; color: {T.TEXT};
    padding: 7px 14px; font-size: 12px; }}
QProgressBar#edProg {{ background: transparent; border: 0; }}
QProgressBar#edProg::chunk {{ background: {BLUE}; }}
QPushButton#edSection {{ text-align: left; border: 0; background: transparent; color: {T.MUTED}; font-size: 10.5px;
    font-weight: 600; letter-spacing: 1px; padding: 6px 0; }}
QPushButton#edSection:hover {{ color: {T.WHITE}; }}
"""


class EditsBar(SL.BarSlider):
    """Regulador de barra de la maqueta, con el azul de Edits."""
    ACCENT = BLUE


def make_view(cfg_dir: str, events_lookup=None):
    """EditsView con los reguladores de barra de la maqueta (también los de las capas nocturnas, que los toman de
    studio al construirse)."""
    ED.SliderRow = EditsBar
    old = ST.SliderRow
    ST.SliderRow = EditsBar
    try:
        return ED.EditsView(cfg_dir, events_lookup)
    finally:
        ST.SliderRow = old


# ------------------------------------------------------------------ regulador vertical del pincel

class VSlider(QWidget):
    """Regulador vertical de la maqueta (34 × 170, la parte rellena es el valor) con su nombre y valor debajo."""
    ACCENT = BLUE   # el color del módulo (Vector lo cambia por su verde)

    def __init__(self, label: str, lo: float, hi: float, on_change):
        super().__init__()
        self.label, self.lo, self.hi, self.on_change = label, lo, hi, on_change
        self.value = lo
        self.suffix = ""
        self.curve = 1.0   # 0,5 = raíz: lo pequeño ocupa más barra (el tamaño del pincel)
        self.setFixedSize(52, 170 + 34)
        self.setCursor(Qt.SizeVerCursor)
        self.setToolTip(f"{label}: arrastra arriba o abajo")

    def set(self, label: str, lo: float, hi: float, value: float, suffix: str = "", curve: float = 1.0):
        self.label, self.lo, self.hi, self.suffix, self.curve = label, lo, hi, suffix, curve
        self.value = max(lo, min(hi, value))
        self.setToolTip(f"{label}: arrastra arriba o abajo")
        self.update()

    def _bar(self) -> QRectF:
        return QRectF((self.width() - 34) / 2, 0.5, 34, 169)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._bar()
        path = QPainterPath()
        path.addRoundedRect(r, 17, 17)
        p.fillPath(path, QColor(T.SURFACE_2))
        p.save()
        p.setClipPath(path)
        f = max(0.0, min(1.0, (self.value - self.lo) / ((self.hi - self.lo) or 1))) ** self.curve
        h = r.height() * f
        fill = QColor(self.ACCENT)
        fill.setAlpha(90)
        p.fillRect(QRectF(r.x(), r.bottom() - h, r.width(), h), fill)
        p.fillRect(QRectF(r.x(), r.bottom() - h, r.width(), 2), QColor(self.ACCENT))
        p.restore()
        p.setPen(QPen(QColor(T.EDGE), 1))
        p.drawPath(path)
        ft = p.font()
        ft.setPixelSize(10)
        p.setFont(ft)
        p.setPen(QColor(T.TEXT_SOFT))
        p.drawText(QRectF(0, 172, self.width(), 32), Qt.AlignHCenter | Qt.AlignTop,
                   f"{self.label}\n{self.number()}{self.suffix}")

    def number(self) -> str:
        return str(int(round(self.value)))

    def _from_y(self, y):
        r = self._bar()
        f = max(0.0, min(1.0, (r.bottom() - y) / r.height())) ** (1.0 / self.curve)
        v = self.lo + f * (self.hi - self.lo)
        self.value = round(v)
        self.update()
        self.on_change(self.value)

    def mousePressEvent(self, e):
        self._from_y(e.position().y())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._from_y(e.position().y())

    def wheelEvent(self, e):
        step = max(1.0, (self.hi - self.lo) / 50)
        self.value = max(self.lo, min(self.hi, self.value + (step if e.angleDelta().y() > 0 else -step)))
        self.update()
        self.on_change(self.value)


# ------------------------------------------------------------------ biblioteca y capas

class LibDelegate(ST.FilmDelegate):
    """Miniatura 3:2 redondeada de «Fotos de la sesión»; la elegida, con el contorno azul."""

    def sizeHint(self, *_):
        return QSize(103, 72)

    def paint(self, p: QPainter, opt, idx):
        try:
            it = self.view.items[idx.data(ST.ROLE)]
        except (IndexError, TypeError):
            return
        r = QRectF(opt.rect).adjusted(4, 4, -4, -4)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(r, 5, 5)
        p.fillPath(path, QColor(T.SURFACE_3))
        pm = self.view.thumb_pm(it)
        if pm:
            p.setClipPath(path)
            s = pm.size().scaled(r.size().toSize(), Qt.KeepAspectRatioByExpanding)
            p.drawPixmap(QRect(int(r.center().x() - s.width() / 2), int(r.center().y() - s.height() / 2),
                               s.width(), s.height()), pm)
            p.setClipping(False)
        if opt.state & QStyle.State_Selected or (self.view.cur is it):
            p.setPen(QPen(QColor(getattr(self.view, "ed_tone", "") or BLUE), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 6, 6)
        p.restore()


class LayersDelegate(EUI.LayersDelegate):
    """Fila de capa de la maqueta: ojo · (sangría) · miniatura 40 × 30 · nombre · tipo a la derecha."""

    def sizeHint(self, *_):
        return QSize(200, LAYER_ROW)

    def paint(self, p: QPainter, opt, idx):
        d = idx.data(EUI.ROLE_LAYER) or {}
        r = QRectF(opt.rect).adjusted(0, 2, 0, -2)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        sel = bool(opt.state & QStyle.State_Selected)
        if sel:
            path = QPainterPath()
            path.addRoundedRect(r, 7, 7)
            p.fillPath(path, QColor(T.either("#1A2236", "SURFACE_3")))
            p.setPen(QPen(QColor(getattr(self.view, "ed_tone", "") or BLUE), 1))
            p.drawPath(path)
        cy = r.center().y()
        # ojo (la zona de clic es la de edits_ui: los primeros EYE_W px)
        vis = d.get("visible", True)
        ex = r.x() + 8
        col = QColor(T.ICON if vis else T.FAINT)
        p.setPen(QPen(col, 1.4))
        p.setBrush(Qt.NoBrush)
        eye = QPainterPath()
        eye.moveTo(ex, cy)
        eye.quadTo(ex + 8, cy - 7, ex + 16, cy)
        eye.quadTo(ex + 8, cy + 7, ex, cy)
        p.drawPath(eye)
        if vis:
            p.setBrush(col)
            p.drawEllipse(QPointF(ex + 8, cy), 2.4, 2.4)
            p.setBrush(Qt.NoBrush)
        else:
            p.drawLine(QPointF(ex + 1, cy + 6), QPointF(ex + 15, cy - 6))
        x = r.x() + EUI.EYE_W
        if d.get("indent"):
            x += 16
        if d.get("group"):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ICON))
            tri = ([QPointF(x + 2, cy - 3), QPointF(x + 10, cy - 3), QPointF(x + 6, cy + 3)] if not d.get("collapsed")
                   else [QPointF(x + 3, cy - 5), QPointF(x + 3, cy + 4), QPointF(x + 9, cy)])
            p.drawPolygon(tri)
            p.setBrush(Qt.NoBrush)
            x += 13
        if d.get("clip"):
            p.setPen(QPen(QColor(T.ICON), 1.4))
            p.drawLine(QPointF(x + 3, cy - 8), QPointF(x + 3, cy + 3))
            p.drawLine(QPointF(x + 3, cy + 3), QPointF(x + 11, cy + 3))
            x += 16
        tr = QRectF(x, cy - 15, 40, 30)
        tp = QPainterPath()
        tp.addRoundedRect(tr, 4, 4)
        p.fillPath(tp, QColor(T.either("#202636", "SURFACE_2")))
        th = d.get("thumb") or (EUI._glyph_icon(d["glyph"]) if d.get("glyph") else None)
        if isinstance(th, QPixmap) and not th.isNull():
            p.save()
            p.setClipPath(tp)
            s = th.size().scaled(tr.size().toSize(), Qt.KeepAspectRatioByExpanding)
            p.drawPixmap(QRect(int(tr.center().x() - s.width() / 2), int(tr.center().y() - s.height() / 2),
                               s.width(), s.height()), th)
            p.restore()
        p.setPen(QPen(QColor(T.either("#34405A", "LINE")), 1))
        p.drawPath(tp)
        x += 48
        if d.get("mask"):
            mr = QRectF(x, cy - 15, 30, 30)
            p.drawPixmap(mr.toRect(), EUI._mask_icon())
            p.drawRoundedRect(mr, 4, 4)
            x += 36
        right = r.right() - 8
        tag = d.get("subtitle") or ""
        f = QFont(p.font())
        f.setPixelSize(10)
        p.setFont(f)
        tw = min(int(p.fontMetrics().horizontalAdvance(tag)), 90) if tag else 0
        if d.get("locked"):
            p.setPen(QPen(QColor(T.MUTED), 1.2))
            lk = QRectF(right - 9, cy - 2, 9, 7)
            p.drawRect(lk)
            p.drawArc(QRectF(lk.x() + 1.5, lk.y() - 5, 6, 8), 0, 180 * 16)
            right -= 16
        if tag:
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(right - tw, r.y(), tw, r.height()), Qt.AlignRight | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(tag, Qt.ElideRight, tw))
            right -= tw + 8
        f2 = QFont(p.font())
        f2.setPixelSize(12)
        f2.setItalic(False)   # la maqueta: el fondo, como las demás
        p.setFont(f2)
        p.setPen(QColor(T.either(T.WHITE, "TEXT_STRONG") if sel else T.TEXT_SOFT))
        p.drawText(QRectF(x, r.y(), max(10.0, right - x), r.height()), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(d.get("name", ""), Qt.ElideRight, int(max(10.0, right - x))))
        p.restore()


class _LayerDrag(QObject):
    """Arrastrar una capa a otra fila la lleva ahí (paso a paso con move_layer, que respeta los grupos)."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.row = None

    def eventFilter(self, obj, ev):
        lw = self.view.layer_list
        t = ev.type()
        if t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton and ev.position().x() > EUI.EYE_W:
            self.row = lw.indexAt(ev.position().toPoint()).row()
        elif t == QEvent.MouseMove and self.row is not None and ev.buttons() & Qt.LeftButton:
            lw.viewport().setCursor(Qt.ClosedHandCursor)
        elif t == QEvent.MouseButtonRelease and self.row is not None:
            src, self.row = self.row, None
            lw.viewport().unsetCursor()
            dst = lw.indexAt(ev.position().toPoint()).row()
            n_layers = len(self.view.doc["layers"]) if self.view.doc else 0
            last = lw.count() - 1   # «Fondo» no se mueve ni se pasa
            if dst < 0:
                dst = last - 1
            dst = min(dst, last - 1)
            if 0 <= src < last and src != dst and n_layers:
                steps = src - dst   # filas de arriba = capas de encima
                for _ in range(abs(steps)):
                    self.view.move_layer(1 if steps > 0 else -1)
        return False


class _LibDrag(QObject):
    """Arrastrar una foto de «Fotos de la sesión» al lienzo: la añade como capa de imagen (dropEvent de Edits)."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.start = None

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
            self.start = ev.position().toPoint()
        elif t == QEvent.MouseMove and self.start is not None and ev.buttons() & Qt.LeftButton:
            if (ev.position().toPoint() - self.start).manhattanLength() > 12:
                lw = self.view.film
                it = lw.itemAt(self.start)
                self.start = None
                if it is None:
                    return False
                item = self.view.items[it.data(ST.ROLE)]
                md = QMimeData()
                md.setUrls([QUrl.fromLocalFile(item.path)])
                drag = QDrag(lw)
                drag.setMimeData(md)
                pm = self.view.thumb_pm(item)
                if pm:
                    drag.setPixmap(pm.scaled(96, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                drag.exec(Qt.CopyAction)
                return True
        elif t == QEvent.MouseButtonRelease:
            self.start = None
        return False


class _CanvasFilter(QObject):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Resize:
            place(self.view)
        elif ev.type() == QEvent.MouseButtonPress and getattr(self.view, "ed_fold", None) is not None:
            self.view.ed_fold.touch()      # tocar el lienzo pliega «Fotos de la sesión» si no está fijado
        return False


# ------------------------------------------------------------------ montaje

def _drain(layout) -> list:
    """Saca todo lo de un layout (y de los anidados): devuelve los widgets."""
    out = []
    while layout.count():
        it = layout.takeAt(0)
        if it.widget() is not None:
            out.append(it.widget())
        elif it.layout() is not None:
            out += _drain(it.layout())
    return out


def _chip(text, fn=None, tip="", name="edChip") -> QPushButton:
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
    b.setObjectName("edChip")
    b.setText(text)
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setPopupMode(QToolButton.InstantPopup)
    b.setMenu(menu)
    return b


def _ref_color(v, hexcol: str) -> None:
    """Cuentagotas o paleta de Referencias = color frontal del pincel."""
    c = QColor(hexcol)
    if c.isValid():
        v.swatches.fg = c
        v.swatches.update()
        v.swatches.changed.emit()


def install(view, shell=None) -> None:
    v = view
    v.ed_shell = shell
    v.setStyleSheet((v.styleSheet() or "") + QSS)
    v.ed_settings = QSettings("PhootFlow", "PhootFlow")
    v.ed_group = "retouch"
    # piezas de edits.py que se quedan fuera de la vista o que se recolocan
    root = v.layout()
    old = _drain(root)
    for w in old:
        w.setParent(v)   # siguen siendo de la vista (edits.py aún los usa: pestaña, barra de estado…), ocultos
        w.hide()
    v.ed_old = old
    v.ed_menus = {m.title(): m for m in v.findChildren(QMenu)
                  if m.title() in ("Archivo", "Edición", "Imagen", "Capa", "Texto", "Selección", "Filtro", "Vista",
                                   "Ventana", "Ayuda")}
    # nuevo montaje
    root.addWidget(_build_ctx(v))
    body = QHBoxLayout()
    body.setContentsMargins(0, 0, 0, 0)
    body.setSpacing(0)
    body.addWidget(_build_left(v))
    mid = QVBoxLayout()
    mid.setContentsMargins(0, 0, 0, 0)
    mid.setSpacing(0)
    mid.addWidget(v.banner_wrap)
    v.canvas.show()
    mid.addWidget(v.canvas, 1)
    body.addLayout(mid, 1)
    v.ed_right_panel = _build_right(v)
    v.ed_right_panel.setProperty("assistantAvoid", True)   # la mascota se aparta a su izquierda
    body.addWidget(v.ed_right_panel)
    root.addLayout(body, 1)
    v.banner_wrap.setVisible(False)
    _build_floating(v)
    _wire(v)
    v.ed_fold = FP.Fold("edits", "photos", v.ed_left, "Fotos de la sesión", "left", default_open=True,
                        legacy_open="edits/left")
    v.ed_fold.attach_header(v.ed_left_top)
    v.ed_fold.changed.connect(lambda _on: QTimer.singleShot(0, v, lambda: place(v)))
    import references_hook as RH
    RH.attach(v, body, "edits")               # Referencias, a la derecha y plegado
    v.refs.colorPicked.connect(lambda c: _ref_color(v, c))
    FP.install_tab(v, [v.ed_fold, v.refs_fold])
    select_group(v, v.ed_settings.value("edits/group", "retouch") or "retouch")
    place(v)
    v.st_ready = True                    # el marco nuevo ya puede repartirla (`edits_frame`)


class Overflow(QWidget):
    """Fila de la barra que se adapta al ancho (la ventana nunca crece por ella): a la izquierda lo del grupo, a la
    derecha `tail` (comparar, deshacer, rehacer). Lo que no cabe se esconde y sale en «Más ▾»: los botones como
    acciones, los botones con menú como submenú y los grupos de botones marcados `fold_title` como submenú con sus
    botones. Se pliega primero el final del grupo y luego la cola; lo demás (las opciones de la selección), nunca."""

    def __init__(self):
        super().__init__()
        self.items: list = []
        self.tail: list = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 0, 0)
        lay.setSpacing(6)
        lay.setSizeConstraint(QHBoxLayout.SetNoConstraint)   # el mínimo lo dice minimumSizeHint, no los chips
        self.more = QToolButton()
        self.more.setObjectName("edChip")
        self.more.setText("Más ▾")
        self.more.setToolTip("Lo que no cabe en la barra")
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.setPopupMode(QToolButton.InstantPopup)
        self.more.setMenu(QMenu(self.more))
        self.more.menu().aboutToShow.connect(self._fill_menu)
        self.more.hide()
        self.hidden: list = []
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    @staticmethod
    def foldable(w) -> bool:
        return isinstance(w, (QPushButton, QToolButton)) or bool(getattr(w, "fold_title", ""))

    def set_tail(self, tail) -> None:
        self.tail = list(tail)
        self.set_items(self.items)

    def set_items(self, items) -> None:
        lay = self.layout()
        while lay.count():
            it = lay.takeAt(0)
            if it.widget() is not None and it.widget() not in self.tail:
                it.widget().hide()
        self.items = list(items)
        for w in self.items:
            lay.addWidget(w)
        lay.addWidget(self.more)
        lay.addStretch(1)
        for w in self.tail:
            lay.addWidget(w)
        self.updateGeometry()
        self._fit()

    def _all(self) -> list:
        return self.items + self.tail

    def _w(self, w) -> int:
        return w.sizeHint().width() + self.layout().spacing()

    def minimumSizeHint(self):
        fixed = sum(self._w(w) for w in self._all() if not self.foldable(w))
        more = self._w(self.more) if any(self.foldable(w) for w in self._all()) else 0
        return QSize(6 + fixed + more, super().minimumSizeHint().height())

    def sizeHint(self):
        return QSize(6 + sum(self._w(w) for w in self._all()), super().sizeHint().height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self) -> None:
        avail = self.width() - 6
        hidden = []
        if sum(self._w(w) for w in self._all()) > avail:
            room = avail - self._w(self.more) - sum(self._w(w) for w in self._all() if not self.foldable(w))
            for w in self.items + self.tail:          # prioridad: lo del grupo, luego la cola
                if not self.foldable(w):
                    continue
                if not hidden and self._w(w) <= room:
                    room -= self._w(w)
                elif w in self.items:
                    hidden.append(w)
                else:
                    if self._w(w) <= room:
                        room -= self._w(w)
                    else:
                        hidden.append(w)
        for g in {getattr(w, "fold_group", "") for w in hidden} - {""}:   # Deshacer y Rehacer, juntos
            hidden += [w for w in self._all() if getattr(w, "fold_group", "") == g and w not in hidden]
        for w in self._all():
            w.setVisible(w not in hidden)
        self.hidden = hidden
        self.more.setVisible(bool(hidden))

    def _fill_menu(self) -> None:
        m = self.more.menu()
        m.clear()
        for w in self.hidden:
            title = getattr(w, "fold_title", "")
            if title:
                sub = m.addMenu(title)
                for b in w.findChildren(QPushButton):
                    a = sub.addAction(b.toolTip() or b.text(), b.click)
                    a.setCheckable(b.isCheckable())
                    a.setChecked(b.isChecked())
                continue
            text = w.text().replace(" ▾", "")
            if isinstance(w, QToolButton) and w.menu() is not None:
                w.menu().setTitle(text)
                m.addMenu(w.menu())
            else:
                a = m.addAction(text, w.click)
                a.setToolTip(w.toolTip())


def _run(v, action_id: str) -> None:
    """Una acción del registro de Edits (la misma que en los menús y Ctrl+K)."""
    from actions import bind as AB
    AB.run(action_id)


def _build_ctx(v) -> QFrame:
    bar = QFrame()
    bar.setObjectName("edCtx")
    bar.setFixedHeight(46)
    h = QHBoxLayout(bar)
    h.setContentsMargins(14, 0, 14, 0)
    h.setSpacing(8)
    lb = QLabel("EDICIÓN")
    lb.setObjectName("edLbl")
    h.addWidget(lb)
    seg = QFrame()
    seg.setObjectName("edSeg")
    sh = QHBoxLayout(seg)
    sh.setContentsMargins(3, 3, 3, 3)
    sh.setSpacing(2)
    g = QButtonGroup(bar)
    v.ed_group_btn = {}
    for key, name, _ in GROUPS:
        b = QPushButton(name)
        b.setObjectName("edGroup")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, k=key: select_group(v, k))
        g.addButton(b)
        sh.addWidget(b)
        v.ed_group_btn[key] = b
    h.addWidget(seg)
    # lo propio de cada grupo, en una fila que nunca ensancha la ventana: lo que no cabe va a «Más ▾»
    v.ed_group_extra = {}
    v.ed_mid = Overflow()

    def extra(key, widgets):
        for x in widgets:
            x.hide()
        v.ed_group_extra[key] = list(widgets)

    rm = QMenu(bar)
    rm.addAction("Imperfecciones (granos y rojeces)", v.auto_blemishes)
    rm.addAction("Con un clic…  (persona u objeto)", lambda: _run(v, "edits.edit.remove_click"))
    extra("retouch", [_menu_chip("Quitar ▾", rm, "Granos y rojeces con el corrector, o lo que señales con un clic; "
                                                 "cada cosa en su capa")])
    extra("paint", [_chip("Nueva capa de pintura", v.add_paint_layer)])
    v.opt_sel.setParent(None)
    sel_btns = [x for x in v.opt_sel.findChildren(QPushButton) if x.parent() is v.opt_sel and x.text()
                in ("Seleccionar sujeto", "Rellenar según contenido", "Máscara")]
    for x in sel_btns:                  # los botones de la selección, plegables como los demás chips
        v.opt_sel.layout().removeWidget(x)
        x.setObjectName("edChip")
    extra("select", [v.opt_sel] + sel_btns)
    put = QMenu(bar)
    put.addAction("Imagen…", v._pick_image)
    put.addAction("Dibujo de VECTOR o SVG…", lambda: _run(v, "edits.layer.place_vector"))
    put.addSeparator()
    put.addAction("Lienzo en blanco…", v.new_canvas)
    turn = _chip("Transformar · Ctrl+T", v.free_transform)
    v._only_when.append((turn, lambda lay: lay.get("kind") == "image"))
    extra("montage", [_menu_chip("Colocar ▾", put, "Una imagen, un dibujo de VECTOR o un SVG (se actualiza con su "
                                                   "original), o un lienzo en blanco. También arrastrándolos"),
                      turn,
                      _chip("Doble exposición…", v.double_exposure)])
    extra("text", [_chip("Nueva capa de texto", lambda: v.add_layer("text"))])
    fx_more = QMenu(bar)
    fx_more.addAction("Filtro artístico", lambda: v.add_layer("artistic"))
    art = fx_more.addMenu("Artístico")
    for k, label in ED.FX.ARTISTIC.items():
        art.addAction(label, lambda k=k: v.add_artistic(k))
    fx_more.addAction("Velocidad (barrido)", lambda: v.add_layer("speed"))
    __import__("night_atmos_ui").fill_menu(v, fx_more)
    fx_more.addAction("Viñeteado", lambda: v.add_adjust("vignette"))
    fx_more.addAction("Doble exposición…", v.double_exposure)
    fx_more.addAction("Convertir en vector (ilustración)…", v.convert_to_vector)
    extra("effects", [_chip("Rayos de luz", lambda: v.add_layer("rays")),
                      _chip("Partículas", lambda: v.add_layer("particles")),
                      _chip("Desenfocar fondo", lambda: v.add_layer("background")),
                      _chip("Mejorar con IA", v.add_enhance_layer),
                      _menu_chip("Más efectos ▾", fx_more)])
    # modo de la herramienta (corrector, luz, licuar, pincel, varita…)
    v.opt_mode.setParent(None)
    v.opt_mode.setFixedWidth(170)
    h.addWidget(v.opt_mode)
    h.addWidget(v.ed_mid, 1)
    v.cmp_bar.setParent(None)
    v.cmp_bar.fold_title = "Comparar con el antes"
    undo, redo = _chip("Deshacer", v.undo, "Ctrl+Z"), _chip("Rehacer", v.redo, "Mayús+Ctrl+Z")
    undo.fold_group = redo.fold_group = "undo"
    v.ed_mid.set_tail([v.cmp_bar, undo, redo])
    v.ed_portrait = _chip("Retrato en un clic", v.portrait_one_click,
                          "Imperfecciones, piel, retrato (volumen, ojeras, dientes, ojos), pelo y enfoque de la cara, "
                          "en capas que se ajustan", "edChipHot")
    h.addWidget(v.ed_portrait)
    return bar


def _build_left(v) -> QFrame:
    w = QFrame()
    w.setObjectName("edLeft")
    w.setFixedWidth(250)
    lv = QVBoxLayout(w)
    lv.setContentsMargins(14, 14, 14, 14)
    lv.setSpacing(10)
    top = QHBoxLayout()
    top.setSpacing(8)
    t = QLabel("Fotos de la sesión")
    t.setObjectName("edTitle")
    top.addWidget(t, 1)
    v.ed_left_top = top            # «Fijar ‹» del panel plegable (fold_panel) se pone aquí en install
    lv.addLayout(top)
    chips = QHBoxLayout()
    chips.setSpacing(6)
    v.ed_f_ok = _chip("Aprobadas", tip="Solo las que conservas en Events")
    v.ed_f_ret = _chip("Retocadas", tip="Solo las que ya tienen retoque en Edits")
    for b in (v.ed_f_ok, v.ed_f_ret):
        b.setCheckable(True)
        b.toggled.connect(lambda *_: _filter_lib(v))
        chips.addWidget(b)
    chips.addStretch(1)
    lv.addLayout(chips)
    f = v.film
    f.setParent(None)
    f.setObjectName("edLib")
    f.setStyleSheet("")
    f.setViewMode(QListView.IconMode)
    f.setFlow(QListView.LeftToRight)
    f.setWrapping(True)
    f.setResizeMode(QListView.Adjust)
    f.setMovement(QListView.Static)
    f.setSpacing(0)
    f.setGridSize(QSize(103, 72))
    f.setUniformItemSizes(True)
    f.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    f.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    f.setItemDelegate(LibDelegate(v))
    f.setDragEnabled(False)
    f.show()
    v.ed_libdrag = _LibDrag(v)
    f.viewport().installEventFilter(v.ed_libdrag)
    lv.addWidget(f, 1)
    for sig in (f.model().rowsInserted, f.model().rowsRemoved, f.model().modelReset):
        sig.connect(lambda *_: _soon(f, lambda: _fit_lib(v)))
    v.lib_info.setParent(None)
    v.lib_info.setObjectName("edMeta")
    lv.addWidget(v.lib_info)
    hint = QLabel("Arrastra una foto al lienzo: se añade como capa de imagen. Clic: abrirla para retocarla.")
    hint.setObjectName("edMeta")
    hint.setWordWrap(True)
    lv.addWidget(hint)
    lv.addStretch(0)
    v.ed_left = w
    return w


def _filter_lib(v) -> None:
    ok, ret = v.ed_f_ok.isChecked(), v.ed_f_ret.isChecked()
    folder = v.folder
    for i in range(v.film.count()):
        li = v.film.item(i)
        try:
            item = v.items[li.data(ST.ROLE)]
        except (IndexError, TypeError):
            continue
        show = True
        if ok:
            ph = v.events_lookup(item.path)
            show = ph is None or bool(getattr(ph, "keep", True))
        if show and ret:
            show = bool(folder) and os.path.isfile(ED.EE.doc_path(folder, item.path)) \
                if hasattr(ED.EE, "doc_path") else bool(getattr(item, "settings", None))
        li.setHidden(not show)
    _fit_lib(v)


def toggle_left(v, on=None) -> None:
    f = v.ed_fold
    f.set_open((not f.is_open()) if on is None else bool(on))


def _fold(title: str, content: QWidget, open_: bool = False) -> QWidget:
    w = QWidget()
    vl = QVBoxLayout(w)
    vl.setContentsMargins(0, 0, 0, 0)
    vl.setSpacing(4)
    b = QPushButton(("▾ " if open_ else "▸ ") + title.upper())
    b.setObjectName("edSection")
    b.setCursor(Qt.PointingHandCursor)
    content.setVisible(open_)

    def flip():
        on = not content.isVisible()
        content.setVisible(on)
        b.setText(("▾ " if on else "▸ ") + title.upper())

    b.clicked.connect(flip)
    w.flip, w.content = flip, content
    vl.addWidget(b)
    vl.addWidget(content)
    return w


def _build_right(v) -> QFrame:
    w = QFrame()
    w.setObjectName("edRight")
    w.setFixedWidth(340)
    rv = QVBoxLayout(w)
    rv.setContentsMargins(16, 16, 16, 12)
    rv.setSpacing(10)
    hd = QHBoxLayout()
    t = QLabel("Capas")
    t.setObjectName("edH")
    m = QLabel("arrastra para ordenar")
    m.setObjectName("edMeta")
    hd.addWidget(t)
    hd.addStretch(1)
    hd.addWidget(m)
    rv.addLayout(hd)
    ll = v.layer_list
    ll.setParent(None)
    ll.setObjectName("edLayers")
    ll.setStyleSheet("")
    ll.setItemDelegate(LayersDelegate(v))
    ll.setSpacing(0)
    ll.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    ll.setContextMenuPolicy(Qt.CustomContextMenu)
    ll.customContextMenuRequested.connect(lambda pt: _layer_menu(v, ll.viewport().mapToGlobal(pt)))
    ll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    for sig in (ll.model().rowsInserted, ll.model().rowsRemoved, ll.model().modelReset):
        sig.connect(lambda *_: _soon(ll, lambda: _fit_layers(v)))
    v.ed_layerdrag = _LayerDrag(v)
    ll.viewport().installEventFilter(v.ed_layerdrag)
    ll.show()
    rv.addWidget(ll)
    _fit_layers(v)
    # ＋ Capa · Máscara · Grupo · fx
    grid = QGridLayout()
    grid.setSpacing(6)
    tbs = {b.text(): b for b in v.findChildren(QToolButton)}
    new_menu = QMenu(w)
    if "＋" in tbs and tbs["＋"].menu():
        new_menu.addActions(tbs["＋"].menu().actions())
    if "◑" in tbs and tbs["◑"].menu():
        adj = tbs["◑"].menu()
        adj.setTitle("Capa de ajuste")
        new_menu.insertMenu(new_menu.actions()[0] if new_menu.actions() else None, adj)
    mask_menu = QMenu(w)
    mask_menu.addAction("De la selección (o en blanco)", v.add_mask_from_selection)
    masked = [mask_menu.addAction("Invertir la máscara", v.invert_mask), mask_menu.addAction("Quitar la máscara", v.delete_mask)]
    mask_menu.addSeparator()
    mask_menu.addAction("Recortar a la capa de debajo  (Alt+Ctrl+G)", lambda: v.toggle_clip())
    group_menu = QMenu(w)
    group_menu.addAction("Agrupar las elegidas  (Ctrl+G)", v.group_layers)
    apart = group_menu.addAction("Desagrupar  (Mayús+Ctrl+G)", v.ungroup)
    mask_menu.aboutToShow.connect(lambda: [a.setEnabled(bool((v._layer() or {}).get("mask"))) for a in masked])
    group_menu.aboutToShow.connect(lambda: apart.setEnabled(_grouped(v)))
    fx_menu = QMenu(w)
    fx_menu.aboutToShow.connect(lambda: _fill_fx_menu(v, fx_menu))
    for i, (text, menu, tip) in enumerate((("＋ Capa", new_menu, "Nueva capa, capa de ajuste o imagen"),
                                            ("Máscara", mask_menu, "Máscara de la capa elegida"),
                                            ("Grupo", group_menu, "Agrupar capas (Ctrl+clic para elegir varias)"),
                                            ("fx", fx_menu, "Efectos de la capa: sombra, resplandor, desenfoques"))):
        b = QToolButton()
        b.setObjectName("edLayerBtn")
        b.setText(text)
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.setPopupMode(QToolButton.InstantPopup)
        b.setMenu(menu)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        grid.addWidget(b, 0, i)
    v.ed_new_menu = new_menu
    rv.addLayout(grid)
    # fusión, opacidad y recorte de la capa elegida
    row = QHBoxLayout()
    row.setSpacing(6)
    for x in (v.blend_cb, v.opacity):
        x.setParent(None)
        x.show()
    row.addWidget(v.blend_cb, 1)
    row.addWidget(v.opacity)
    rv.addLayout(row)
    v.clip_chk.setParent(None)
    v.clip_chk.show()
    rv.addWidget(v.clip_chk)
    line = QFrame()
    line.setObjectName("edLine")
    rv.addWidget(line)
    # propiedades de la capa elegida (la página de Propiedades de edits.py) y, plegados, Historial y Exportar
    sc = v.props_title.parentWidget().parentWidget().parentWidget()   # QScrollArea (inner → viewport → scroll)
    sc.setParent(None)
    sc.show()
    v.props_title.setObjectName("edH2")
    v.props_title.setStyleSheet("")
    inner = v.props_title.parentWidget()
    pv = inner.layout()
    pv.setContentsMargins(0, 0, 4, 0)
    v.hist_list.setParent(None)
    v.hist_list.setMinimumHeight(180)
    v.ed_hist = _fold("Historial", v.hist_list)
    ew = v.b_export.parentWidget()
    ew.setParent(None)
    v.ed_export = _fold("Exportar", ew)
    pv.insertWidget(pv.count() - 1, v.ed_hist)
    pv.insertWidget(pv.count() - 1, v.ed_export)
    rv.addWidget(sc, 1)
    v.ed_right = w
    return w


def _soon(w, fn) -> None:
    """`fn()` en el siguiente giro del bucle, solo mientras `w` viva: las listas avisan de las filas que quitan
    también mientras se borran, y entonces ya no se puede ni usar como contexto del temporizador."""
    if shiboken6.isValid(w):
        QTimer.singleShot(0, w, fn)


def _fit_layers(v) -> None:
    """Alto de la lista de capas = sus filas (de 1 a 6; con más, se desplaza)."""
    ll = v.layer_list
    n = sum(1 for i in range(ll.count()) if not ll.item(i).isHidden())
    rows = max(1, min(getattr(v, "ed_rows", 6), n))        # con poca altura, el marco nuevo enseña menos
    ll.setFixedHeight(rows * LAYER_ROW + 4)


def _fit_lib(v) -> None:
    """Alto de «Fotos de la sesión» = sus filas, sin hueco hasta el pie (con muchas, hasta donde quepa)."""
    if getattr(v, "mc", None) is not None:      # en el marco nuevo es una tira
        return
    f = v.film
    n = sum(1 for i in range(f.count()) if not f.item(i).isHidden())
    cols = max(1, (f.viewport().width() or 206) // f.gridSize().width())
    rows = max(1, -(-n // cols))
    f.setMaximumHeight(rows * f.gridSize().height() + 6)


def _fill_fx_menu(v, menu) -> None:
    menu.clear()
    lay = v._layer()
    ok = bool(lay and lay["kind"] in ED.EE.CLIP_BASES)
    for k, (title, _, _) in ED.FX_SPECS.items():
        a = menu.addAction(title)
        a.setCheckable(True)
        on = bool(ok and v._fx(lay, k).get("on"))
        a.setChecked(on)
        a.setEnabled(ok)
        a.triggered.connect(lambda checked, k=k: v._set_fx(k, "on", bool(checked), True))
    if not ok:
        menu.addSeparator()
        menu.addAction("Elige una capa de imagen o de pintura").setEnabled(False)


def _grouped(v) -> bool:
    lay = v._layer() or {}
    return lay.get("kind") == "group" or bool(lay.get("parent"))


def _layer_menu(v, pos) -> None:
    m = QMenu(v)
    m.addAction("Duplicar  (Ctrl+J)", v.duplicate_layer)
    m.addAction("Subir  (Ctrl+])", lambda: v.move_layer(1))
    m.addAction("Bajar  (Ctrl+[)", lambda: v.move_layer(-1))
    m.addSeparator()
    m.addAction("Agrupar  (Ctrl+G)", v.group_layers)
    m.addAction("Desagrupar", v.ungroup).setEnabled(_grouped(v))
    m.addAction("Recortar a la de debajo  (Alt+Ctrl+G)", lambda: v.toggle_clip())
    m.addSeparator()
    m.addAction("Eliminar la capa", v.delete_layer)
    m.exec(pos)


def _build_floating(v) -> None:
    c = v.canvas
    # paleta de herramientas
    pal = QFrame(c)
    pal.setObjectName("edPalette")
    pv = QVBoxLayout(pal)
    pv.setContentsMargins(6, 6, 6, 6)
    pv.setSpacing(4)
    pv.setSizeConstraint(QVBoxLayout.SetFixedSize)
    v.ed_tools_lay = pv
    v.ed_tool_btn = {}
    v.ed_palette = pal
    v.swatches.setParent(None)
    v.ed_swatch_wrap = QWidget()
    sw = QHBoxLayout(v.ed_swatch_wrap)
    sw.setContentsMargins(0, 4, 0, 0)
    sw.addWidget(v.swatches, 0, Qt.AlignHCenter)
    # reguladores verticales del pincel
    card = QFrame(c)
    card.setObjectName("edPalette")
    ch = QHBoxLayout(card)
    ch.setContentsMargins(8, 10, 8, 10)
    ch.setSpacing(8)
    v.ed_vsize = VSlider("Tamaño", 2, 400, lambda val: _vset(v, "size", val))
    v.ed_vhard = VSlider("Dureza", 0, 100, lambda val: _vset(v, "hard", val))
    v.ed_vstr = VSlider("Opacidad", 0, 100, lambda val: _vset(v, "str", val))
    for s in (v.ed_vsize, v.ed_vhard, v.ed_vstr):
        ch.addWidget(s)
    v.ed_vcard = card
    # sugerencias
    hints = QFrame(c)
    hints.setObjectName("edHints")
    hh = QHBoxLayout(hints)
    hh.setContentsMargins(16, 8, 8, 8)
    hh.setSpacing(10)
    t = QLabel("Sugerencias")
    t.setStyleSheet(f"color: {BLUE}; font-weight: 600; font-size: 12.5px;")
    v.ed_hint_txt = QLabel("")
    v.ed_hint_txt.setStyleSheet(f"color: {T.TEXT}; font-size: 12.5px;")
    fix = QPushButton("Arreglar todo")
    fix.setObjectName("edFix")
    fix.setCursor(Qt.PointingHandCursor)
    fix.setToolTip("Retoque de retrato en un clic: cada arreglo en su capa, que puedes ajustar o quitar")
    fix.clicked.connect(lambda: (hints.hide(), v.portrait_one_click()))
    x = QPushButton("✕")
    x.setObjectName("edX")
    x.setCursor(Qt.PointingHandCursor)
    x.setToolTip("Ocultar las sugerencias")
    x.clicked.connect(hints.hide)
    for wdg in (t, v.ed_hint_txt, fix, x):
        hh.addWidget(wdg)
    hints.hide()
    v.ed_hints = hints
    # píldora de la herramienta
    pill = QFrame(c)
    pill.setObjectName("edPill")
    ph = QHBoxLayout(pill)
    ph.setContentsMargins(16, 9, 16, 9)
    ph.setSpacing(12)
    v.tool_lbl.setParent(None)
    v.tool_lbl.setStyleSheet(f"color: {T.WHITE}; font-weight: 600; font-size: 13px;")
    v.tool_lbl.setMinimumWidth(0)
    v.opt_hint.setParent(None)
    v.opt_hint.setObjectName("")
    v.opt_hint.setStyleSheet(f"color: {T.MUTED}; font-size: 13px;")
    ph.addWidget(v.tool_lbl)
    ph.addWidget(v.opt_hint)
    v.ed_pill = pill
    # avisos y progreso
    toast = QLabel(c)
    toast.setObjectName("edToast")
    toast.hide()
    v.ed_toast = toast
    v.ed_toast_t = QTimer(v)
    v.ed_toast_t.setSingleShot(True)
    v.ed_toast_t.timeout.connect(toast.hide)
    v.pb.setParent(c)
    v.pb.setObjectName("edProg")
    v.pb.setFixedWidth(16777215)
    v.pb.setFixedHeight(3)
    v.ed_filter = _CanvasFilter(v)
    c.installEventFilter(v.ed_filter)
    for wdg in (pal, card, hints, pill):
        wdg.raise_()


def _vset(v, what, val) -> None:
    v._set_opt(what, val)
    if what == "size":
        v.opt_size.set_value(val)
    elif what == "hard":
        v.opt_hard.set_value(val)
    else:
        v.opt_str.set_value(val)
    place(v)


def place(v) -> None:
    c = v.canvas
    if not hasattr(v, "ed_palette"):
        return
    v.ed_palette.adjustSize()
    v.ed_palette.move(18, 18)
    v.ed_vcard.adjustSize()
    v.ed_vcard.move(18, 18 + v.ed_palette.height() + 14)
    v.ed_hints.adjustSize()
    v.ed_hints.move((c.width() - v.ed_hints.width()) // 2, 18)
    v.ed_pill.adjustSize()
    v.ed_pill.move((c.width() - v.ed_pill.width()) // 2, c.height() - v.ed_pill.height() - 24)
    v.ed_toast.adjustSize()
    v.ed_toast.move((c.width() - v.ed_toast.width()) // 2, 18 + (v.ed_hints.height() + 10
                                                                 if v.ed_hints.isVisible() else 0))
    v.pb.setGeometry(0, 0, c.width(), 3)
    if getattr(v, "mc", None) is not None:
        v.mc.float_canvas()


def select_group(v, key: str) -> None:
    if key not in v.ed_group_btn:
        key = "retouch"
    v.ed_group = key
    v.ed_group_btn[key].setChecked(True)
    v.ed_settings.setValue("edits/group", key)
    v.ed_mid.set_items(v.ed_group_extra.get(key, []))
    tools = next(t for g, _, t in GROUPS if g == key)
    lay = v.ed_tools_lay
    while lay.count():
        it = lay.takeAt(0)
        if it.widget() is not None:
            it.widget().hide()
    g = QButtonGroup(v.ed_palette)
    for t in tools:
        b = v.ed_tool_btn.get(t)
        if b is None:
            b = QPushButton(v.ed_palette)
            b.setObjectName("edTool")
            b.setFixedSize(48, 48)
            b.setCheckable(True)
            b.setIcon(ED.tool_icon(t))
            b.setIconSize(QSize(22, 22))
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(v.tool_btn[t].toolTip())
            b.clicked.connect(lambda _=False, k=t: v.set_tool(k))
            v.ed_tool_btn[t] = b
        g.addButton(b)
        lay.addWidget(b)
        b.show()
    if key == "paint":
        lay.addWidget(v.ed_swatch_wrap)
        v.ed_swatch_wrap.show()
    else:
        v.ed_swatch_wrap.hide()
    v.ed_tool_group = g
    if v.tool not in tools:
        v.set_tool(tools[0])
    else:
        _sync_tool(v)
    place(v)


def _sync_tool(v) -> None:
    t = v.tool
    for k, b in getattr(v, "ed_tool_btn", {}).items():
        b.setChecked(k == t)
    brush = t in v.radius
    v.ed_vsize.setVisible(brush)
    if brush:
        v.ed_vsize.set("Tamaño", 2, 400, v.radius[t], curve=0.5)
    v.ed_vhard.setVisible(t in v.hardness)
    if t in v.hardness:
        v.ed_vhard.set("Dureza", 0, 100, v.hardness[t])
    v.ed_vstr.setVisible(t in v.strength)
    if t in v.strength:
        name = {"brush": "Opacidad", "eraser": "Opacidad", "heal": "Opacidad", "wand": "Toleranc.",
                "bucket": "Toleranc."}.get(t, "Fuerza")
        v.ed_vstr.set(name, 5 if name == "Fuerza" else 0, 100, v.strength[t], " %" if name == "Opacidad" else "")
    v.ed_vcard.setVisible(brush or t in v.hardness or t in v.strength)
    v.opt_hint.setVisible(bool(v.opt_hint.text()))
    place(v)
    if getattr(v, "mc", None) is not None:
        v.mc.tool_changed()


def _wire(v) -> None:
    orig_set_tool = v.set_tool

    def set_tool(key):
        orig_set_tool(key)
        g = TOOL_GROUP.get(key) if key not in ("hand", "zoom") else ""      # la mano y el zoom valen en cualquier grupo
        if g and key not in next(t for gg, _, t in GROUPS if gg == v.ed_group):
            select_group(v, g)   # llama otra vez a _sync_tool
        else:
            _sync_tool(v)
    v.set_tool = set_tool
    # los atajos (QShortcut) llaman a set_tool por el atributo de la vista, así que ya pasan por aquí
    orig_nudge = v._nudge_size

    def nudge(f):
        orig_nudge(f)
        _sync_tool(v)
    v._nudge_size = nudge
    # sugerencias: la franja antigua se queda oculta, se ven en la píldora flotante
    v.hints_ready.connect(lambda path, h: _on_hints(v, path, h))
    # avisos de la barra de estado → aviso flotante
    lbl_set = v.status.setText

    def status(text):
        lbl_set(text)
        if text:
            v.ed_toast.setText(text)
            v.ed_toast.show()
            v.ed_toast.raise_()
            place(v)
            v.ed_toast_t.start(4500)
        else:
            v.ed_toast.hide()
    v.status.setText = status
    # la franja de Events (aprobar y volver) va encima de la foto, como antes
    orig_film_sel = v.select

    def select(row, force=False):
        r = orig_film_sel(row, force)
        v.film.viewport().update()
        return r
    v.select = select
    v.film.currentRowChanged.disconnect()
    v.film.currentRowChanged.connect(lambda row: v.select(row))
    QShortcut(QKeySequence("Ctrl+Alt+1"), v, lambda: toggle_left(v))
    _sync_tool(v)


def _on_hints(v, path, h) -> None:
    v.hint_wrap.hide()
    if not v.cur or v.cur.path != path or not h.get("texts"):
        v.ed_hints.hide()
        return
    import html
    sep = f' <span style="color:{T.FAINT}">·</span> '
    v.ed_hint_txt.setText(sep.join(html.escape(t) for t in h["texts"]))
    v.ed_hints.show()
    v.ed_hints.raise_()
    place(v)


# ------------------------------------------------------------------ menús del Shell

def fill_photo_menu(v, menu, shell=None) -> list:
    """Menú Foto del Shell en Edits: lo de la foto y los menús de Edits (Imagen, Capa, Texto, Selección, Filtro)."""
    out = [menu.addAction("Nuevo lienzo en blanco…  (Ctrl+N)", v.new_canvas),
           menu.addAction("Abrir un PSD de Photoshop…", lambda: _run(v, "edits.file.open_psd")),
           menu.addAction("Colocar imagen…", v._pick_image),
           menu.addAction("Exportar esta foto  (Ctrl+E)", v.export_current),
           menu.addAction("Exportar las seleccionadas", v.export_selected),
           menu.addAction("Guardar como PSD con capas…", lambda: _run(v, "edits.file.save_psd")),
           menu.addAction("Vectorizar para imprenta…", v.export_vectorized),
           menu.addAction("Descartar el retoque de esta foto…", v.reset_photo),
           menu.addSeparator()]
    for t in ("Imagen", "Capa", "Texto", "Selección", "Filtro"):
        m = v.ed_menus.get(t)
        if m is not None:
            out.append(menu.addMenu(m))
            out[-1].setEnabled(bool(v.doc))
    out.append(menu.addSeparator())
    out.append(menu.addAction("Ver el antes  (\\)", v.toggle_before))
    out.append(menu.addAction("Antes / después  (Y)", v.next_split))
    out.append(menu.addAction("Atajos de teclado de Edits", v._show_shortcuts))
    return out


def fill_window_menu(v, menu) -> list:
    out = []
    a = menu.addAction("Fotos de la sesión  (Ctrl+Alt+1)", lambda: toggle_left(v))
    a.setCheckable(True)
    a.setChecked(v.ed_fold.is_open())
    out.append(a)
    for title, fold in (("Historial", v.ed_hist), ("Exportar", v.ed_export)):
        b = menu.addAction(title, fold.flip)
        b.setCheckable(True)
        b.setChecked(fold.content.isVisible())
        out.append(b)
    return out
