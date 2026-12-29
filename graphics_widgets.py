"""Barra contextual (TaskBar) y lista de fotos (PhotoList) de Graphics.

Sale de graphics.py (G12); graphics.py lo reexporta: `graphics.<nombre>` sigue valiendo."""
from __future__ import annotations

import copy
import json
import math
import os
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
import engine as E
import export_formats as EF
import fx_engine as FX
import fx_ui as FXU
import graphics_engine as G
import graphics_history as GH
import graphics_textfx as TFX
import icons as I
import theme as T
import ui as PUI
from graphics_color import (  # noqa: F401
    ColorButton,
)

class TaskBar(QFrame):
    """Barra contextual fija encima del lienzo (como la de Canva): cambia según lo seleccionado. Texto: fuente,
    tamaño, color, N K S, alineación, lista y efectos; foto: recortar, editar, quitar fondo, voltear…; siempre:
    transparencia, posición, duplicar, bloquear y más."""

    def __init__(self, owner: "GraphicsView"):
        super().__init__()
        self.owner = owner
        self.setObjectName("gCtx")
        self.setFixedHeight(46)
        self.setStyleSheet(f"QFrame#gCtx {{ background: {T.SURFACE}; border-bottom: 1px solid {T.LINE}; }} "
                           "QFrame#gCtx QPushButton { padding: 4px 9px; } "
                           f"QFrame#gCtx QToolButton {{ padding: 4px 9px; background: transparent; color: {T.TEXT}; "
                           f"border: 1px solid {T.EDGE}; border-radius: 6px; }} "
                           f"QFrame#gCtx QToolButton:hover {{ background: {T.SURFACE_3}; }}")
        # nunca ensancha la ventana: si no cabe todo, se desplaza en horizontal (rueda o barra fina)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.area = QScrollArea()
        self.area.setFrameShape(QFrame.NoFrame)
        self.area.setWidgetResizable(True)
        self.area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.area.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; } "
                                "QScrollBar:horizontal { height: 5px; }")
        outer.addWidget(self.area)
        inner = QWidget()
        self.area.setWidget(inner)
        self.h = QHBoxLayout(inner)
        self.h.setContentsMargins(10, 5, 10, 2)
        self.h.setSpacing(5)
        self.sel = []

    def hide(self):   # fija: no se esconde (las llamadas antiguas de «hide» no hacen nada)
        pass

    def place(self):
        pass

    def _clear(self):
        while self.h.count():
            it = self.h.takeAt(0)
            w_ = it.widget()
            if w_:
                w_.hide()
                w_.setParent(None)
                w_.deleteLater()

    def _b(self, txt, fn, tip="", checked=None):
        b = QPushButton(txt)
        b.setCursor(Qt.PointingHandCursor)
        if tip:
            b.setToolTip(tip)
        if checked is not None:
            b.setCheckable(True)
            b.setChecked(bool(checked))
        b.clicked.connect(lambda *_: fn())
        self.h.addWidget(b)
        return b

    def _menu_btn(self, txt, tip=""):
        b = QToolButton()
        b.setText(txt)
        b.setToolTip(tip)
        b.setPopupMode(QToolButton.InstantPopup)
        b.setCursor(Qt.PointingHandCursor)
        b.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        m = QMenu(b)
        b.setMenu(m)
        self.h.addWidget(b)
        return m

    def _sep(self):
        f = QFrame()
        f.setFixedSize(1, 24)
        f.setStyleSheet(f"background: {T.EDGE};")
        self.h.addWidget(f)

    def _apply(self, key, val, refit=False):
        o = self.owner
        for e in self.sel:
            if not e.get("locked"):
                o.set_prop(e, key, val, refit_text=refit)
        o.build_props()

    def update_for(self, sel):
        self._clear()
        self.sel = sel
        o = self.owner
        if not sel:
            lab = QLabel("Página")
            lab.setObjectName("muted")
            self.h.addWidget(lab)
            cb = ColorButton(o.d.get("bg", "#FFFFFF"), False, o.design_colors)
            cb.setToolTip("Color de fondo de la página")
            cb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed); cb.setFixedWidth(92)
            cb.changed.connect(lambda c: (o.d.__setitem__("bg", c), o.canvas.resetCachedContent(),
                                          o.canvas.viewport().update(), o.commit(coalesce="bg")))
            self.h.addWidget(cb)
            self._b("Estilos", lambda: o.show_library(0), "Otras paletas y fuentes para este diseño")
            self._b("Diseñar con mis fotos", o.open_session_designer)
            self.h.addStretch(1)
            hint = QLabel("Elige un elemento para ver sus opciones · doble clic: escribir o recortar")
            hint.setObjectName("faint")
            self.h.addWidget(hint)
            return
        types = {e["type"] for e in sel}
        one = sel[0]
        if types == {"text"}:
            fc = QFontComboBox()
            fc.setCurrentFont(G.text_font(one))
            fc.setFixedWidth(150)
            fc.currentFontChanged.connect(lambda f: self._apply("font", f.family()))
            self.h.addWidget(fc)
            self._b("−", lambda: o.text_size(1 / 1.1), "Letra más pequeña (Ctrl+<)")
            sz = QDoubleSpinBox()
            sz.setRange(1, 2000)
            sz.setDecimals(1)
            sz.setFixedWidth(70)
            sz.setValue(o._font_pt(one["size"]))
            sz.setSuffix(" pt" if o._mm() else "")
            sz.valueChanged.connect(lambda v: [o.set_prop(e, "size", o._font_px(v)) for e in sel])
            self.h.addWidget(sz)
            self._b("+", lambda: o.text_size(1.1), "Letra más grande (Ctrl+>)")
            cb = ColorButton(one.get("color", "#000000"), False, o.design_colors)
            cb.setToolTip("Color del texto")
            cb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed); cb.setFixedWidth(92)
            cb.changed.connect(lambda c: self._apply("color", c))
            self.h.addWidget(cb)
            for key, txt, prop, tip in (("b", "N", "bold", "Negrita (Ctrl+B)"), ("i", "K", "italic", "Cursiva (Ctrl+I)"),
                                        ("u", "S", None, "Subrayado (Ctrl+U)")):
                on = all(e.get(prop) for e in sel) if prop else \
                    all(all(r.get("u") for r in G.text_runs(e)) for e in sel)
                self._b(txt, lambda key=key: o.text_style(key), tip, on)
            al = {"left": "⯇ Izq.", "center": "≡ Centro", "right": "⯈ Der.", "justify": "☰ Just."}
            nxt = {"left": "center", "center": "right", "right": "justify", "justify": "left"}
            cur = one.get("align", "center")
            self._b(al.get(cur, "≡ Centro"), lambda: self._apply("align", nxt.get(cur, "left")),
                    "Alineación (clic: la siguiente)")
            ls = {"": "Lista", "bullet": "• Viñetas", "number": "1. Números"}
            lnext = {"": "bullet", "bullet": "number", "number": ""}
            lc = one.get("list") or ""
            self._b(ls[lc], lambda: self._apply("list", lnext[lc], True), "Lista (clic: cambia)")
            self._b("AA", lambda: o.text_style("upper"), "Mayúsculas (Ctrl+Mayús+K)", one.get("upper"))
            self._sep()
            self._b("Efectos", o.show_text_effects, "Sombra, neón, contorno, 3D…")
        elif types == {"image"} and len(sel) == 1:
            if one.get("path"):
                self._b("Recortar", lambda: o.start_crop(one), "También con doble clic en la foto")
                self._b("Editar foto", lambda: o.scroll_props_to("Editar foto"), "Brillo, contraste, color, viñeta")
                fl = self._menu_btn("Voltear ▾")
                fl.addAction("En horizontal").triggered.connect(lambda: o.set_prop(one, "flip_x", not one.get("flip_x")))
                fl.addAction("En vertical").triggered.connect(lambda: o.set_prop(one, "flip_y", not one.get("flip_y")))
                self._sep()
                self._b("Quitar fondo", o.remove_bg)
                self._b("Vectorizar", o.vectorize)
                self._b("Ampliar IA", o.upscale_image)
                if one.get("cuts"):
                    self._b("Quitar recortes", o.uncut)
            else:
                self._b("Elegir foto…", lambda: o.change_photo(one), "O arrastra una foto encima del hueco")
        elif types == {"shape"} and len(sel) == 1:
            if one.get("shape") != "line":
                cb = ColorButton(one.get("fill", "#000000"), True, o.design_colors)
                cb.setToolTip("Relleno")
                cb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed); cb.setFixedWidth(92)
                cb.changed.connect(lambda c: (one.pop("grad", None), self._apply("fill", c)))
                self.h.addWidget(cb)
            sc = ColorButton(one.get("stroke", "#000000"), False, o.design_colors)
            sc.setToolTip("Contorno")
            sc.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed); sc.setFixedWidth(92)
            sc.changed.connect(lambda c: self._apply("stroke", c))
            self.h.addWidget(sc)
            self._b("Cromo, fuego…", o.fx_effect)
        elif types == {"vector"} and len(sel) == 1:
            if len(one.get("paths", [])) >= 1:
                cb = ColorButton(one["paths"][-1].get("fill", "#000000"), True, o.design_colors)
                cb.setToolTip("Color")
                cb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed); cb.setFixedWidth(92)
                cb.changed.connect(lambda c: (o._set_path(one, len(one["paths"]) - 1, "fill", c), o.build_props()))
                self.h.addWidget(cb)
            self._b("Editar nodos", lambda: o.set_tool("direct"))
            self._b("Cromo, fuego…", o.fx_effect)
        elif len(sel) > 1:
            if any(e["type"] == "image" for e in sel):
                self._b("Recortar con la forma", lambda: o.pathfinder("intersect"))
                self._b("Restar de la foto", lambda: o.pathfinder("subtract"))
            else:
                pf = self._menu_btn("Combinar ▾", "Buscatrazos")
                for k, t in G.PATHFINDER.items():
                    pf.addAction(t).triggered.connect(lambda _=False, k=k: o.pathfinder(k))
            if len(sel) == 2:
                self._b("Intercambiar", o.swap)
            self._b("Agrupar", o.group, "Ctrl+G")
        self.h.addStretch(1)
        # comunes: transparencia, posición, duplicar, bloquear, más
        tr = self._menu_btn("◐", "Transparencia")
        sl = QSlider(Qt.Horizontal)
        sl.setRange(0, 100)
        sl.setFixedWidth(180)
        sl.setValue(int(one.get("opacity", 1.0) * 100))
        sl.valueChanged.connect(lambda v: [o.set_prop(e, "opacity", v / 100) for e in sel])
        wa = QWidgetAction(tr)
        box = QWidget()
        bl = QHBoxLayout(box)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.addWidget(sl)
        wa.setDefaultWidget(box)
        tr.addAction(wa)
        am = self._menu_btn("Animar ▾", "Animación de entrada (vídeo MP4, GIF y vista previa ▶)")
        cur_anim = one.get("anim", "")
        for k, t2 in G.ANIMS.items():
            a = am.addAction(("✓ " if k == cur_anim else "   ") + t2)
            a.triggered.connect(lambda _=False, k=k: self._apply("anim", k))
        am.addSeparator()
        am.addAction("Vista previa ▶").triggered.connect(o.preview_animation)
        ps = self._menu_btn("Posición ▾", "Orden y alineación (Ctrl+[ ])")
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
        self._b("⧉", o.duplicate, "Duplicar (Ctrl+D)")
        self._b("🔓" if all(e.get("locked") for e in sel) else "🔒", o.toggle_lock, "Bloquear / desbloquear")
        more = self._menu_btn("···", "Más")
        for t2, f2 in (("Copiar", o.copy), ("Pegar", o.paste), ("Agrupar", o.group), ("Desagrupar", o.ungroup),
                       ("Información de la capa", o.show_layer_info), ("Eliminar", o.delete)):
            more.addAction(t2).triggered.connect(f2)


class SayLabel(QLabel):
    """El texto de estado de Graphics. «Guardado» y «Sin guardar…» van solo en su sitio; lo que hay que leer (por qué no se puede, qué ha
    pasado, qué falta) sale además unos segundos sobre el lienzo: con la barra de arriba escondida no lo veía nadie."""
    ROUTINE = ("Guardado", "Sin guardar…")

    def __init__(self, view: QWidget):
        super().__init__("")
        self.view, self.pill = view, None
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(lambda: self.pill.hide())
        self.soon = QTimer(self, singleShot=True, interval=150)     # al abrir un diseño, el lienzo aún se está colocando
        self.soon.timeout.connect(self._show)

    def setText(self, text: str) -> None:
        super().setText(text)
        if text and text not in self.ROUTINE:
            self.words = text
            self.soon.start()

    def _show(self) -> None:
        text = self.words
        if not self.view.canvas.isVisible():
            return
        if self.pill is None:
            import theme as T
            self.pill = QLabel(self.view, objectName="gSay", alignment=Qt.AlignCenter, wordWrap=True)
            self.pill.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.view.root_stack.currentChanged.connect(self.pill.hide)          # al salir del diseño, el aviso se va con él
            self.pill.setStyleSheet(f"QLabel#gSay {{ color: {T.TEXT_STRONG}; background: {T.CHROME}; border: 1px solid {T.EDGE_HOVER}; "
                                    f"border-radius: 10px; padding: 9px 16px; font-size: 13px; }}")
        p, c = self.pill, self.view.canvas
        p.setText(text)
        p.ensurePolished()
        w = min(max(200, c.width() - 40), 620, p.fontMetrics().horizontalAdvance(text) + 40)
        p.resize(w, p.heightForWidth(w))
        at = c.mapTo(self.view, c.rect().bottomLeft())
        p.move(at.x() + (c.width() - w) // 2, at.y() - p.height() - (104 if getattr(self.view, "marco_flota", False) else 24))
        p.raise_()
        p.show()
        self.timer.start(3000 + 60 * len(text))                    # lo que se tarda en leerlo


class HintList(QListWidget):
    """Lista que, vacía, dice qué falta o cómo llenarla (`set_hint`), en vez de un hueco en blanco."""
    hint = ""

    def set_hint(self, text: str) -> None:
        self.hint = text
        self.viewport().update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count() == 0 and self.hint:
            p = QPainter(self.viewport())
            f = p.font()
            f.setPointSizeF(max(8.0, f.pointSizeF() - 0.5))
            p.setFont(f)
            p.setPen(QColor(T.MUTED))
            p.drawText(self.viewport().rect().adjusted(10, 8, -10, -8), Qt.AlignCenter | Qt.TextWordWrap, self.hint)
            p.end()


class PhotoList(HintList):
    """Fotos de la carpeta: se arrastran al lienzo (o a un hueco de plantilla). Con `on_drop`, acepta archivos
    soltados desde el Explorador (Subidos)."""
    on_drop = None

    def mimeData(self, items):
        m = QMimeData()
        m.setUrls([QUrl.fromLocalFile(i.data(Qt.UserRole)) for i in items])
        return m

    def _external(self, e):
        return self.on_drop is not None and e.mimeData().hasUrls() and e.source() is not self

    def dragEnterEvent(self, e):
        if self._external(e):
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if self._external(e):
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if self._external(e):
            self.on_drop([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
            e.acceptProposedAction()
        else:
            super().dropEvent(e)
