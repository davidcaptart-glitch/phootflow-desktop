"""VECTOR · capa técnica en la ventana (D-216, pieza 2): entrar y salir, grupo «Técnico», distintivo en Capas.

Lo que se ve, con la maqueta aprobada «A» (en azul, `theme.TECH`):
- Capas: «＋ Capa técnica» junto a «Capa nueva» y, con clic derecho sobre una capa, «Hacer técnica» o «Volver a capa
  normal». Las capas técnicas llevan el distintivo «TÉCNICA · mm» con borde azul (`BadgeDelegate`).
- Barra «Dibujo»: el grupo «Técnico» solo existe con una capa técnica activa (`sync`); los seis grupos aprobados no
  cambian (el botón se añade al mismo segmento sin tocar `vector_layout`).
- El lienzo (vector_canvas): reglas en mm desde el cero de la capa, cuadrícula de plano, «Capa técnica · mm · 1:1»
  arriba a la derecha y la tinta azul, que es solo de pantalla.

Las tres órdenes pasan por el registro (`vector.tech.*`), cada una un paso de deshacer, y dicen lo que han hecho.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QMenu, QPushButton, QStyledItemDelegate

import theme as T
import vector_model as VM
import vector_technical as VTE

BADGE = "TÉCNICA · mm"


def _say(view, text: str) -> None:
    lab = getattr(view, "st_msg", None)
    if lab is not None:
        lab.setText(text)


def _rebuild(view) -> None:
    if hasattr(view, "_rebuild_tree"):
        view._rebuild_tree()
    view.canvas.touch() if hasattr(view.canvas, "touch") else view.canvas.update()
    sync(view)


# ------------------------------------------------------------------ órdenes

def new_layer(view) -> str | None:
    lid = view._do("Capa técnica nueva", lambda tx: VTE.new_layer(tx, view.doc, view.canvas.active_layer))
    if lid:
        view.canvas.active_layer = lid
        _rebuild(view)
        _say(view, "Capa técnica nueva: medidas en mm a escala 1:1, con el cero abajo a la izquierda de la mesa.")
        _show_contours(view)
    return lid


def _layer(view, layer_id: str | None):
    lid = layer_id or view.canvas.active_layer
    lay, par, _ = VM.find(view.doc, lid) if lid else (None, None, -1)
    if lay is None or par is not view.doc["root"]:
        return None
    return lay


def make_technical(view, layer_id: str | None = None) -> dict | None:
    lay = _layer(view, layer_id)
    if lay is None:
        _say(view, "Elige una capa para hacerla técnica.")
        return None
    if VTE.is_technical(lay):
        _say(view, "Esa capa ya es técnica.")
        return None
    rep = view._do("Hacer técnica", lambda tx: VTE.make_technical(tx, view.doc, lay["id"]))
    view.canvas.active_layer = lay["id"]
    _rebuild(view)
    _say(view, VTE.describe_technical(rep) + " Ctrl+Z lo deshace.")
    _show_contours(view)
    return rep


def _show_contours(view) -> None:
    """El panel «Contornos» se abre solo la primera vez que hay una capa técnica a la vista."""
    import vector_technical_contours_ui as VCU
    VCU.show(view)


def make_normal(view, layer_id: str | None = None) -> dict | None:
    lay = _layer(view, layer_id)
    if lay is None or not VTE.is_technical(lay):
        _say(view, "Esa capa no es técnica.")
        return None
    rep = view._do("Volver a capa normal", lambda tx: VTE.make_normal(tx, view.doc, lay["id"]))
    _rebuild(view)
    _say(view, VTE.describe_normal(rep) + " Ctrl+Z lo deshace.")
    return rep


# ------------------------------------------------------------------ Capas

class BadgeDelegate(QStyledItemDelegate):
    """Columna del nombre en Capas: el distintivo «TÉCNICA · mm» con borde azul en las capas técnicas."""

    def __init__(self, view):
        super().__init__(view.tree)
        self.view = view

    def is_tech(self, index) -> bool:
        nid = index.data(Qt.UserRole)
        n = VM.find(self.view.doc, nid)[0] if (nid and self.view.doc) else None
        return VTE.is_technical(n)

    @staticmethod
    def badge_width(font) -> int:
        from PySide6.QtGui import QFont, QFontMetrics
        f = QFont(font)
        f.setPointSizeF(7.0)
        f.setBold(True)
        return QFontMetrics(f).horizontalAdvance(BADGE) + 12

    def paint(self, p: QPainter, option, index) -> None:
        if index.column() != 0 or not self.is_tech(index):
            super().paint(p, option, index)
            return
        from PySide6.QtWidgets import QStyleOptionViewItem
        w = self.badge_width(option.font)
        opt = QStyleOptionViewItem(option)
        opt.rect = option.rect.adjusted(0, 0, -(w + 8), 0)     # el nombre se corta con «…» antes del distintivo
        super().paint(p, opt, index)
        p.save()
        f = p.font()
        f.setPointSizeF(7.0)
        f.setBold(True)
        p.setFont(f)
        r = option.rect
        box = QRectF(r.right() - w - 4, r.center().y() - 8, w, 16)
        blue = QColor(VTE.screen_ink())
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(blue, 1))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(box, 4, 4)
        p.setPen(blue)
        p.drawText(box, Qt.AlignCenter, BADGE)
        p.restore()


def layer_menu(view, pos) -> QMenu | None:
    """Clic derecho en Capas sobre una capa: hacerla técnica o volver a normal, y capa técnica nueva."""
    it = view.tree.itemAt(pos)
    nid = it.data(0, Qt.UserRole) if it is not None else None
    lay = _layer(view, nid) if nid else None
    m = QMenu(view.tree)
    if lay is not None and VTE.is_technical(lay):
        m.addAction("Volver a capa normal", lambda: make_normal(view, lay["id"]))
    elif lay is not None:
        m.addAction("Hacer técnica", lambda: make_technical(view, lay["id"]))
    m.addAction("＋ Capa técnica", lambda: new_layer(view))
    return m


def _show_layer_menu(view, pos) -> None:
    m = layer_menu(view, pos)
    if m is not None:
        m.exec(view.tree.viewport().mapToGlobal(pos))


# ------------------------------------------------------------------ barra «Dibujo»

def fit_width(b: QPushButton) -> int:
    """Ancho para el texto entero en negrita (marcado) con la letra que pone el estilo, a cualquier escala de
    Windows: relleno de 16 px por lado, borde y un margen."""
    from PySide6.QtGui import QFont, QFontMetrics
    b.ensurePolished()
    f = QFont(b.font())
    f.setWeight(QFont.Bold)
    w = max(QFontMetrics(f).horizontalAdvance(b.text()), b.fontMetrics().horizontalAdvance(b.text()))
    w += 2 * 16 + 2 + 10
    b.setMinimumWidth(w)
    return w


def _ensure_group_button(view) -> QPushButton | None:
    btns = getattr(view, "vx_group_btn", None)
    if not btns:
        return None                       # sin la distribución de la barra (pruebas, ventana antigua)
    b = getattr(view, "vx_tech_btn", None)
    if b is not None:
        return b
    ref = btns.get("draw") or next(iter(btns.values()))
    lay = ref.parentWidget().layout() if ref.parentWidget() is not None else None
    if lay is None:
        return None
    import vector_dibujo as VD
    b = QPushButton(VD.TECH[1], ref.parentWidget())
    b.setObjectName("vxGroupTech")
    b.setCheckable(True)
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip("Dibujo técnico exacto en mm")
    fit_width(b)
    grp = ref.group()
    if grp is not None:
        grp.addButton(b)
    lay.addWidget(b)

    def pick():
        import vector_layout as VL
        VL.select_group(view, "tech")
        fix_icons(view)
    b.clicked.connect(pick)
    view.vx_tech_btn = b      # en `vx_group_btn` solo mientras existe (con una capa técnica activa)
    b.hide()
    return b


def fix_icons(view) -> None:
    """La paleta toma el icono de `vector.TOOL_ICONS`, que no tiene las herramientas técnicas (los seis grupos
    aprobados no cambian): se lo pone aquí a sus botones, en el color de siempre."""
    import icons as I
    import vector_dibujo as VD
    btns = getattr(view, "vx_tool_btn", None) or {}
    for t, ic in VD.TECH_ICONS.items():
        b = btns.get(t)
        if b is not None:
            b.setIcon(I.icon(ic, 22, T.TEXT, on=T.WHITE))


def sync(view) -> None:
    """El grupo «Técnico» se ve solo con una capa técnica activa; si deja de serlo, vuelve a «Dibujar»."""
    tech = VTE.active_technical(getattr(view, "doc", None), view.canvas.active_layer) is not None
    b = _ensure_group_button(view)
    if b is not None:
        b.setVisible(tech)
        if tech:
            fit_width(b)
            view.vx_group_btn["tech"] = b
        else:
            view.vx_group_btn.pop("tech", None)
        if not tech and getattr(view, "vx_group", None) == "tech":
            import vector_layout as VL
            VL.select_group(view, "draw")
    if not tech and view.canvas.tool.startswith("tec_"):
        view.canvas.set_tool("select")      # las técnicas solo dibujan en una capa técnica
    fix_icons(view)
    view.canvas.update()


def install(view) -> None:
    """Lo engancha `vector_hooks.install` al final de `VectorView.__init__`."""
    tree = getattr(view, "tree", None)
    if tree is not None:
        view.tech_delegate = BadgeDelegate(view)
        tree.setItemDelegateForColumn(0, view.tech_delegate)
        tree.setContextMenuPolicy(Qt.CustomContextMenu)
        tree.customContextMenuRequested.connect(lambda pos: _show_layer_menu(view, pos))
    from PySide6.QtCore import QTimer
    view.canvas.toolChanged.connect(lambda *_: QTimer.singleShot(0, view, lambda: fix_icons(view)))
    view.canvas.selectionChanged.connect(lambda: sync(view))
    view.canvas.docChanged.connect(lambda: sync(view))
