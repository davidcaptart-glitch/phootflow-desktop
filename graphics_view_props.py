"""Panel Propiedades y panel Capas de GraphicsView (unidades, filas, geometría, alinear, degradados, página).

Sale de graphics.py (G12): `GraphicsView` hereda de `PropsMixin`, así que los métodos siguen siendo suyos con
el mismo nombre."""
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
from graphics_style import (  # noqa: F401
    VC,
    _btn,
    vc_icon,
)
from graphics_color import (  # noqa: F401
    ColorButton,
)


class PropsMixin:
    """Métodos de GraphicsView (necesitan su estado: self.d, self.canvas, self.props…)."""

    # ---------------------------------------------------------- unidades
    def _mm(self):
        return self.d.get("unit") == "mm"

    def _to_unit(self, px):
        return G.px_to_mm(px, self.d["dpi"]) if self._mm() else px

    def _from_unit(self, v):
        return G.mm_to_px(v, self.d["dpi"]) if self._mm() else v

    def _font_pt(self, px):
        """Tamaño de letra mostrado: puntos tipográficos en impresión, píxeles en redes."""
        return px / self.d["dpi"] * 72 if self._mm() else px

    def _font_px(self, v):
        return v * self.d["dpi"] / 72 if self._mm() else v

    def design_colors(self):
        cols = list(self.brand.get("colors", [])) + [self.d.get("bg", "#FFFFFF")]
        for e in self.d["elements"]:
            for k in ("fill", "stroke", "color"):
                if e.get(k):
                    cols.append(e[k])
            for sp in e.get("paths", [])[:6]:
                cols.append(sp["fill"])
        return [c for c in dict.fromkeys(cols) if not (len(c) == 9 and c.endswith("00"))]

    # ---------------------------------------------------------- propiedades
    def _clear_props(self):
        """Panel nuevo cada vez (QScrollArea borra el anterior): nada de restos del panel previo."""
        self.props_host = QWidget()
        self.props = QVBoxLayout(self.props_host)
        self.props.setContentsMargins(10, 6, 10, 10)
        self.props.setSpacing(6)
        self.props_area.setWidget(self.props_host)

    def _title(self, t):
        """Sección del panel Propiedades (Transformar, Carácter, Apariencia, Alinear…), con una línea encima."""
        if self.props.count():
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet(f"background: {VC['border']};")
            self.props.addWidget(line)
        lab = QLabel(t)
        lab.setObjectName("vcSection")
        self.props.addWidget(lab)

    def _row(self, label, w_):
        w_.setMinimumWidth(0)
        w_.setSizePolicy(QSizePolicy.Ignored, w_.sizePolicy().verticalPolicy())
        r = QHBoxLayout()
        lab = QLabel(label)
        lab.setFixedWidth(84)
        r.addWidget(lab)
        r.addWidget(w_, 1)
        self.props.addLayout(r)

    @staticmethod
    def _wrap(layout) -> QWidget:
        w_ = QWidget()
        layout.setContentsMargins(0, 0, 0, 0)
        w_.setLayout(layout)
        return w_

    def _spin(self, val, lo, hi, dec=1, suffix="", step=1.0):
        sb = QDoubleSpinBox()
        sb.setRange(lo, hi)
        sb.setDecimals(dec)
        sb.setSingleStep(step)
        sb.setValue(val)
        if suffix:
            sb.setSuffix(suffix)
        sb.setKeyboardTracking(False)
        sb.setMinimumWidth(40)
        sb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        return sb

    def set_prop(self, el, key, val, refit_text=False):
        el[key] = val
        if el["type"] == "text" and key == "size" and el.get("fit_h"):
            el["size_max"] = val  # el tamaño que elige el usuario es el nuevo máximo del autoajuste
        if el["type"] == "text" and (refit_text or key in ("text", "font", "size", "bold", "italic", "line",
                                                           "spacing", "upper", "w", "curve", "list")):
            G.fit_text(el)
            if key != "size" and getattr(self, "_size_sb", None):
                self._size_sb.blockSignals(True)
                self._size_sb.setValue(self._font_pt(el["size"]))
                self._size_sb.blockSignals(False)
        it = self.items.get(el["id"])
        if it:
            it.sync()
        self.canvas.viewport().update()
        ids = [e["id"] for e in self.selected()]              # lo mismo a varios a la vez: un solo Ctrl+Z
        self.commit(coalesce=f"{','.join(ids) if el['id'] in ids else el['id']}:{key}")

    def build_props(self):
        self._clear_props()
        self._geo = {}
        self._size_sb = None
        self.text_edit = None
        sel = self.selected()
        if not sel:
            return self._page_props()
        if len(sel) > 1:
            kind = QLabel(f"{len(sel)} objetos")
            kind.setObjectName("vcKind")
            self.props.addWidget(kind)
            self._title("Alinear")
            g = QGridLayout()
            for i, (t, k) in enumerate((("A la izquierda", "left"), ("Al centro", "hcenter"), ("A la derecha", "right"), ("Arriba", "top"),
                                        ("En medio", "vcenter"), ("Abajo", "bottom"))):
                b = _btn("", "", f"Alinear: {t.lower()}", lambda _=False, k=k: self.align(k))
                b.setIcon(I.icon(("align_l", "align_hc", "align_r", "align_t", "align_vc", "align_b")[i], 18))
                b.setAccessibleName(f"Alinear: {t.lower()}")
                g.addWidget(b, i // 3, i % 3)
            self.props.addLayout(g)
            self._title("Buscatrazos")
            g2 = QGridLayout()
            for i, (k, t) in enumerate(G.PATHFINDER.items()):
                g2.addWidget(_btn(t, "", "", lambda _=False, k=k: self.pathfinder(k)), i // 2, i % 2)
            self.props.addLayout(g2)
            self.props.addStretch(1)
            return
        el = sel[0]
        t = el["type"]
        kind = QLabel({"text": "Texto", "image": "Imagen", "vector": "Trazado", "shape": "Forma"}[t])
        kind.setObjectName("vcKind")
        self.props.addWidget(kind)
        self._transform_section(el)
        self._title({"text": "Carácter", "image": "Imagen", "vector": "Colores", "shape": "Forma"}[t])
        if t == "text":
            import graphics_richtext_ui as RT
            self.text_edit = RT.RichTextBox(el)
            self.text_edit.setFixedHeight(96)

            def edited():
                G.set_runs(el, self.text_edit.runs())
                self.set_prop(el, "text", self.text_edit.toPlainText())
            self.text_edit.edited.connect(edited)
            self.props.addWidget(self.text_edit)
            self.props.addLayout(RT.selection_bar(self.text_edit, self.design_colors))
            fc = QFontComboBox()
            fc.setCurrentFont(G.text_font(el))
            fc.currentFontChanged.connect(lambda f: self.set_prop(el, "font", f.family()))
            self._row("Fuente", fc)
            sz = self._size_sb = self._spin(self._font_pt(el["size"]), 1, 2000, 1, " pt" if self._mm() else " px")
            sz.valueChanged.connect(lambda v: self.set_prop(el, "size", self._font_px(v)))
            self._row("Tamaño", sz)
            r = QHBoxLayout()
            for key, txt, tip in (("bold", "N", "Negrita"), ("italic", "K", "Cursiva"), ("upper", "AA", "Mayúsculas")):
                b = _btn(txt, "seg", tip)
                b.setCheckable(True)
                b.setChecked(bool(el.get(key)))
                b.toggled.connect(lambda on, key=key: self.set_prop(el, key, on))
                r.addWidget(b)
            r.addSpacing(8)
            grp = QButtonGroup(self.props_host)
            for a, ic, tip in (("left", "text_l", "Texto a la izquierda"), ("center", "text_c", "Texto al centro"), ("right", "text_r", "Texto a la derecha"),
                               ("justify", "text_j", "Texto justificado")):
                b = _btn("", "seg", tip)
                b.setIcon(I.icon(ic))
                b.setAccessibleName(tip)
                b.setCheckable(True)
                b.setChecked(el.get("align") == a)
                grp.addButton(b)
                b.clicked.connect(lambda _=False, a=a: self.set_prop(el, "align", a))
                r.addWidget(b)
            self.props.addLayout(r)
            r = QHBoxLayout()
            grp2 = QButtonGroup(self.props_host)
            for k, txt in (("", "—"), ("bullet", "• Viñetas"), ("number", "1. Números")):
                b = _btn(txt, "seg", G.LIST_KINDS[k])
                b.setCheckable(True)
                b.setChecked((el.get("list") or "") == k)
                grp2.addButton(b)
                b.clicked.connect(lambda _=False, k=k: self.set_prop(el, "list", k))
                r.addWidget(b)
            self._row("Lista", self._wrap(r))
            cb = ColorButton(el.get("color", "#000000"), False, self.design_colors)
            cb.changed.connect(lambda c: self.set_prop(el, "color", c))
            self._row("Color", cb)
            ln = self._spin(el.get("line", 1.15), 0.6, 3, 2, "", 0.05)
            ln.valueChanged.connect(lambda v: self.set_prop(el, "line", v))
            self._row("Interlineado", ln)
            sp = self._spin(el.get("spacing", 0.0), -5, 40, 1, "", 0.5)
            sp.valueChanged.connect(lambda v: self.set_prop(el, "spacing", v))
            self._row("Espaciado", sp)
            cv = QSlider(Qt.Horizontal)
            cv.setRange(-180, 180)
            cv.setValue(int(el.get("curve", 0)))
            cv.setToolTip("Texto en arco: a la derecha curva hacia arriba, a la izquierda hacia abajo (0 = recto)")
            cv.valueChanged.connect(lambda v: self.set_prop(el, "curve", float(v) if abs(v) >= 3 else 0.0))
            if G.wave_on(el):                                  # onda y curva no van juntas: en onda, sus tres barras
                self.wave_bars = {}
                for key, name, lo, hi, k, base, tip in (
                        ("amount", "Onda", 5, 100, 1, 35, "Cuánto suben y bajan las letras"),
                        ("waves", "Ondas", 2, 24, 4, 1.5, "Cuántas ondas hay a lo ancho del texto"),
                        ("phase", "Empieza en", 0, 360, 1, 0, "Por dónde empieza la onda")):
                    b = self.wave_bars[key] = QSlider(Qt.Horizontal)
                    b.setRange(lo, hi)
                    b.setValue(round(float(el["wave"].get(key, base)) * k))
                    b.setToolTip(tip)
                    b.setAccessibleName(name)
                    b.valueChanged.connect(lambda v, key=key, k=k: self.set_prop(el, "wave", dict(el["wave"], **{key: v / k})))
                    self._row(name, b)
            else:
                self._row("Curva", cv)
            self._gradient_row(el)
            import graphics_textfx_ui as TFXUI
            TFXUI.build_section(self, el)
            self._title("Contorno y sombra extra")
            oc = ColorButton(el.get("outline", "#000000"), False, self.design_colors)
            oc.changed.connect(lambda c: self.set_prop(el, "outline", c))
            ow = self._spin(self._to_unit(el.get("outline_w", 0.0)), 0, 500, 2 if self._mm() else 1,
                            " mm" if self._mm() else " px", 0.5)
            ow.valueChanged.connect(lambda v: self.set_prop(el, "outline_w", self._from_unit(v)))
            r = QHBoxLayout()
            r.addWidget(oc)
            r.addWidget(ow)
            lab = QLabel("Contorno")
            lab.setObjectName("muted")
            lab.setFixedWidth(84)
            r.insertWidget(0, lab)
            self.props.addLayout(r)
            sh = el.get("shadow") or {}
            shon = QCheckBox("Sombra")
            shon.setChecked(bool(sh))
            shc = ColorButton(sh.get("color", "#00000080"), False, self.design_colors)
            sho = self._spin(self._to_unit(sh.get("dx", el["size"] * 0.06)), 0, 500, 1,
                             " mm" if self._mm() else " px", 0.5)

            def upd_sh(*_):
                o = self._from_unit(sho.value())
                self.set_prop(el, "shadow", {"color": shc.value, "dx": o, "dy": o} if shon.isChecked() else None)
            shon.toggled.connect(upd_sh)
            shc.changed.connect(upd_sh)
            sho.valueChanged.connect(upd_sh)
            r = QHBoxLayout()
            r.addWidget(shon)
            r.addWidget(shc)
            r.addWidget(sho)
            self.props.addLayout(r)
        elif t == "shape":
            if el.get("shape") != "line":
                fb = ColorButton(el.get("fill", "#000000"), True, self.design_colors)
                fb.changed.connect(lambda c: (el.pop("grad", None), self.set_prop(el, "fill", c)))
                self._row("Relleno", fb)
                self._gradient_row(el)
            sb_ = ColorButton(el.get("stroke", "#000000"), False, self.design_colors)
            sb_.changed.connect(lambda c: self.set_prop(el, "stroke", c))
            self._row("Contorno", sb_)
            sw = self._spin(self._to_unit(el.get("stroke_w", 0.0)), 0, 2000, 2 if self._mm() else 1,
                            " mm" if self._mm() else " px", 0.5)
            sw.valueChanged.connect(lambda v: self.set_prop(el, "stroke_w", self._from_unit(v)))
            self._row("Grosor", sw)
            if el.get("shape") == "rect":
                rd = self._spin(self._to_unit(el.get("radius", 0.0)), 0, 5000, 1, " mm" if self._mm() else " px")
                rd.valueChanged.connect(lambda v: self.set_prop(el, "radius", self._from_unit(v)))
                self._row("Esquinas", rd)
        elif t == "image":
            info = QLabel(os.path.basename(el.get("path", "")) or "Hueco vacío: arrastra una foto encima")
            info.setObjectName("meta")
            info.setWordWrap(True)
            self.props.addWidget(info)
            z = QSlider(Qt.Horizontal)
            z.setRange(100, 400)
            z.setValue(int(el.get("zoom", 1.0) * 100))
            z.valueChanged.connect(lambda v: self.set_prop(el, "zoom", v / 100))
            self._row("Zoom", z)
            for key, lab in (("fx", "Encuadre ↔"), ("fy", "Encuadre ↕")):
                s = QSlider(Qt.Horizontal)
                s.setRange(0, 100)
                s.setValue(int(el.get(key, 0.5) * 100))
                s.valueChanged.connect(lambda v, key=key: self.set_prop(el, key, v / 100))
                self._row(lab, s)
            cl = QComboBox()
            for k, txt in (("rect", "Rectángulo"), ("ellipse", "Círculo"), ("star", "Estrella"),
                           ("triangle", "Triángulo")):
                cl.addItem(txt, k)
            cl.setCurrentIndex(max(0, cl.findData(el.get("clip", "rect"))))
            cl.currentIndexChanged.connect(lambda i: self.set_prop(el, "clip", cl.itemData(i)))
            self._row("Forma", cl)
            rd = self._spin(self._to_unit(el.get("radius", 0.0)), 0, 5000, 1, " mm" if self._mm() else " px")
            rd.valueChanged.connect(lambda v: self.set_prop(el, "radius", self._from_unit(v)))
            self._row("Esquinas", rd)
            lk = QComboBox()
            lk.addItems(list(E.COLOR_LOOKS))
            lk.setCurrentText(el.get("look") or "Natural")
            lk.currentTextChanged.connect(lambda t: self.set_prop(el, "look", "" if t == "Natural" else t))
            self._row("Filtro", lk)
            bw = QCheckBox("Blanco y negro")
            bw.setChecked(bool(el.get("bw")))
            bw.toggled.connect(lambda on: self.set_prop(el, "bw", on))
            self.props.addWidget(bw)
            if el.get("path"):
                self._title("Editar foto")
                self._adjust_props(el)
            self._fx_image_props(el)
        elif t == "vector":
            paths = el.get("paths", [])
            if len(paths) == 1:
                self._gradient_row(el)
            for i, sp in enumerate(paths[:16]):
                cb = ColorButton(sp["fill"], True, self.design_colors)
                cb.changed.connect(lambda c, i=i: self._set_path(el, i, "fill", c))
                label = "Relleno" if len(paths) == 1 else f"Color {i + 1}"
                self._row(label + (" (degradado)" if sp.get("grad") else ""), cb)   # elegir un color lo quita
            if len(paths) > 16:
                note = QLabel(f"… y {len(paths) - 16} colores más")
                note.setObjectName("faint")
                self.props.addWidget(note)
            if paths:
                sc = ColorButton(paths[0].get("stroke", "#000000"), False, self.design_colors)
                sc.changed.connect(lambda c: self._set_path(el, None, "stroke", c))
                self._row("Contorno", sc)
                vw = el["viewbox"][0]
                k = el["w"] / max(vw, 1e-6)
                sw = self._spin(self._to_unit(paths[0].get("stroke_w", 0.0) * k), 0, 2000, 2 if self._mm() else 1,
                                " mm" if self._mm() else " px", 0.5)
                sw.valueChanged.connect(lambda v: self._set_path(el, None, "stroke_w", self._from_unit(v) / k))
                self._row("Grosor", sw)
            big = not self.items[el["id"]].node_list() and paths
            hint = QLabel("Vector con demasiados nodos para editarlos uno a uno: recolorea, escala o combínalo con "
                          "el Buscatrazos." if big else
                          "Doble clic o herramienta ◇ (A): editar nodos. Doble clic en un nodo: esquina ↔ curva.")
            hint.setObjectName("faint")
            hint.setWordWrap(True)
            self.props.addWidget(hint)
        if el.get("credit"):
            cr = QLabel("Origen: " + el["credit"])
            cr.setObjectName("faint")
            cr.setWordWrap(True)
            cr.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.props.addWidget(cr)
        self._title("Apariencia")
        op = QSlider(Qt.Horizontal)
        op.setRange(0, 100)
        op.setValue(int(el.get("opacity", 1.0) * 100))
        op.valueChanged.connect(lambda v: self.set_prop(el, "opacity", v / 100))
        self._row("Opacidad", op)
        self._align_section()
        self._quick_section(el)
        self.props.addStretch(1)

    def _transform_section(self, el):
        self._title("Transformar")
        unit = " mm" if self._mm() else " px"
        g = QGridLayout()
        g.setHorizontalSpacing(6)
        g.setColumnStretch(1, 1)                            # el sitio, para los números: «1920,0 px» se lee entero
        g.setColumnStretch(3, 1)
        for i, (k, lab) in enumerate((("x", "X:"), ("w", "An:"), ("y", "Y:"), ("h", "Al:"))):
            sb = self._spin(self._to_unit(el[k]), -100000, 100000, 2 if self._mm() else 1, unit)
            sb.valueChanged.connect(lambda v, k=k: self._set_geo(el, k, self._from_unit(v)))
            ll = QLabel(lab)
            ll.setObjectName("muted")
            sb.setToolTip({"w": "Ancho", "h": "Alto", "x": "Desde la izquierda", "y": "Desde arriba"}[k])
            g.addWidget(ll, i // 2, (i % 2) * 2)
            g.addWidget(sb, i // 2, (i % 2) * 2 + 1)
            self._geo[k] = sb
        rot = self._spin(el.get("rot", 0.0), -180, 180, 1, "°")
        rot.valueChanged.connect(lambda v: self._set_geo(el, "rot", v))
        self._geo["rot"] = rot
        rl = QLabel("⟲")
        rl.setObjectName("muted")
        g.addWidget(rl, 2, 0)
        g.addWidget(rot, 2, 1)
        self.props.addLayout(g)

    def _align_section(self):
        self._title("Alinear")
        r = QHBoxLayout()
        r.setSpacing(2)
        for k, tip in (("left", "Izquierda"), ("hcenter", "Centro horizontal"), ("right", "Derecha"),
                       ("top", "Arriba"), ("vcenter", "Centro vertical"), ("bottom", "Abajo")):
            b = QPushButton()
            b.setObjectName("vcIcon")
            b.setIcon(vc_icon("al_" + k, 20))
            b.setIconSize(QSize(20, 20))
            b.setToolTip(f"Alinear: {tip} (a la página con un elemento; entre sí con varios)")
            b.clicked.connect(lambda _=False, k=k: self.align(k))
            r.addWidget(b)
        more = QToolButton()
        more.setText("···")
        more.setPopupMode(QToolButton.InstantPopup)
        more.setStyleSheet("QToolButton { background: transparent; border: none; } "
                           "QToolButton::menu-indicator { image: none; }")
        m = QMenu(more)
        m.addAction("Repartir en horizontal").triggered.connect(lambda: self.distribute("h"))
        m.addAction("Repartir en vertical").triggered.connect(lambda: self.distribute("v"))
        more.setMenu(m)
        r.addWidget(more)
        r.addStretch(1)
        self.props.addLayout(r)

    def _quick_section(self, el):
        """Acciones rápidas según lo seleccionado, como en VectorCraft."""
        t = el["type"]
        acts = []
        if t == "text":
            acts += [("Crear contornos", self.outline_text)]
        if t == "image" and el.get("path"):
            acts += [("Quitar fondo", self.remove_bg), ("Recortar el equipo", self.remove_bg_group), ("Vectorizar", self.vectorize)]
            if el.get("orig"):
                acts += [("Restaurar el fondo", lambda: self.restore_bg(el))]
        if t == "image":
            acts += [("Cambiar foto", lambda: self.change_photo(el))]
        acts += [("Duplicar", self.duplicate), ("Organizar: al frente", lambda: self.order("front")),
                 ("Desbloquear" if el.get("locked") else "Bloquear", self.toggle_lock)]
        self._title("Acciones rápidas")
        g = QGridLayout()
        g.setSpacing(6)
        for i, (txt, fn) in enumerate(acts):
            b = QPushButton(txt)
            b.setObjectName("vcQuick")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            g.addWidget(b, i // 2, i % 2)
        self.props.addLayout(g)

    def _gradient_row(self, el):
        g = el.get("grad") or {}
        r = QHBoxLayout()
        on = QCheckBox("Degradado")
        on.setChecked(bool(g))
        c1 = ColorButton(g.get("c1", "#F50D8A"), False, self.design_colors)
        c2 = ColorButton(g.get("c2", "#05070F"), False, self.design_colors)
        ang = QSpinBox()
        ang.setRange(0, 359)
        ang.setValue(int(g.get("angle", 90)))
        ang.setSuffix("°")

        def upd(*_):
            self.set_prop(el, "grad", {"c1": c1.value, "c2": c2.value, "angle": ang.value()}
                          if on.isChecked() else None)
        on.toggled.connect(upd)
        c1.changed.connect(upd)
        c2.changed.connect(upd)
        ang.valueChanged.connect(upd)
        r.addWidget(on)
        r.addWidget(ang)
        self.props.addLayout(r)
        r2 = QHBoxLayout()
        r2.addWidget(c1)
        r2.addWidget(c2)
        self.props.addLayout(r2)

    def _set_path(self, el, i, key, val):
        for j, sp in enumerate(el["paths"]):
            if i is None or j == i:
                if key == "fill":
                    G.set_path_fill(sp, val)   # color plano: quita el degradado del trazado
                else:
                    sp[key] = val
        if key == "fill" and i is not None:
            el.pop("grad", None)
        self.items[el["id"]].update()
        self.commit(coalesce=f"{el['id']}:path{key}")

    def _set_geo(self, el, k, v):
        if k in ("w", "h") and el["type"] in ("image", "vector") and QApplication.keyboardModifiers() & \
                Qt.ShiftModifier:
            r = el["h"] / el["w"]
            if k == "w":
                el["h"] = v * r
            else:
                el["w"] = v / r
        el[k] = v
        if el["type"] == "text" and k == "w":
            G.fit_text(el)
        self.items[el["id"]].sync()
        self.commit(coalesce=f"{el['id']}:geo")

    def _page_props(self):
        kind = QLabel("Documento")
        kind.setObjectName("vcKind")
        self.props.addWidget(kind)
        self._title("Mesa de trabajo")
        info = QLabel(f"{self.d.get('name', '')}\n{G.size_label(self.d)}"
                      + ("  ·  300 ppp  ·  sangrado 3 mm (línea roja)\nlínea azul: margen de seguridad"
                         if self._mm() else ""))
        info.setObjectName("meta")
        info.setWordWrap(True)
        self.props.addWidget(info)
        cb = ColorButton(self.d.get("bg", "#FFFFFF"), False, self.design_colors)

        def setbg(c):
            self.d["bg"] = c
            self.canvas.resetCachedContent()
            self.canvas.viewport().update()
            self.commit(coalesce="bg")
        cb.changed.connect(setbg)
        self._row("Fondo", cb)
        pg = self.d["pages"][self.d.get("page", 0)]
        dur = self._spin(G.page_duration(pg), 0.5, 60, 1, " s", 0.5)
        dur.setToolTip("Lo que dura esta página en el vídeo MP4 o el GIF animado")

        def setdur(v):
            self.d["pages"][self.d.get("page", 0)]["dur"] = float(v)
            self.commit(coalesce="dur")
        dur.valueChanged.connect(setdur)
        self._row("Duración", dur)
        self.props.addWidget(_btn("▶  Vista previa de la animación", "", "", self.preview_animation))
        rs = QComboBox()
        rs.addItem("Cambiar tamaño…", "")
        for g, n, ww, hh, u in G.PRESETS:
            rs.addItem(f"{n} ({ww}×{hh} {u})", n)
        rs.currentIndexChanged.connect(lambda i: rs.itemData(i) and self.resize_design(rs.itemData(i)))
        self.props.addWidget(rs)
        self._title("Consejos")
        tips = QLabel("• Arrastra al diseño fotos desde «Subidas» o gráficos desde «Elementos».\n• Rueda: desplazar · Ctrl+rueda: zoom · espacio + arrastrar: "
                      "desplazar.\n• Mayús al escalar: libera o fija la proporción.\n• Alt al mover una manecilla: "
                      "esquina.")
        tips.setObjectName("faint")
        tips.setWordWrap(True)
        self.props.addWidget(tips)
        self.props.addStretch(1)

    def resize_design(self, preset):
        """Cambia el tamaño escalando el contenido para que quepa (como «Cambiar tamaño» de Canva)."""
        nd = G.design_from_preset(preset)
        G.sync_page(self.d)
        G.reflow(self.d, nd["w"], nd["h"])
        self.d.update(unit=nd["unit"], dpi=nd["dpi"])
        self.size_lbl.setText(G.size_label(self.d))
        self.top_size.setText("· " + G.size_label(self.d))
        self.canvas.set_page()
        self.rebuild()
        self.commit()
        QTimer.singleShot(0, self.canvas.fit)

    def scroll_props_to(self, title: str):
        """Muestra en Propiedades la sección `title` (p. ej. «Editar foto»)."""
        self.right_tabs.setCurrentIndex(0)
        for w_ in self.props_host.findChildren(QLabel):
            if w_.text() == title:
                QTimer.singleShot(0, lambda w_=w_: self.props_area.ensureWidgetVisible(w_, 0, 10))
                return

    def focus_text(self):
        if self.text_edit:
            self.text_edit.setFocus()
            self.text_edit.selectAll()

    # ---------------------------------------------------------- capas
    def _layer_thumb(self, el) -> QPixmap:
        """Miniatura del elemento para Capas (en caché mientras no cambie, salvo de sitio)."""
        cache = self.__dict__.setdefault("_lthumbs", {})
        paper = self.d.get("bg") if isinstance(self.d.get("bg"), str) else ""      # sobre el color de su página: un texto oscuro se ve también de noche
        ground = paper or T.SURFACE_3
        sig = ground + json.dumps({k: v for k, v in el.items() if k not in ("x", "y", "locked", "hidden", "name")},
                                 sort_keys=True, default=str)
        hit = cache.get(el["id"])
        if hit and hit[0] == sig:
            return hit[1]
        S = 36
        pm = QPixmap(S, S)
        pm.fill(G.qcolor(ground))
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        k = (S - 4) / max(el["w"], el["h"], 1e-6)
        p.translate((S - el["w"] * k) / 2, (S - el["h"] * k) / 2)
        p.scale(k, k)
        G.paint_element(p, dict(el, hidden=False, rot=0.0, opacity=1.0), self.canvas.cache, editing=True,
                        img_px=k, max_img=128, wait=False)
        p.end()
        if len(cache) > 400:
            cache.clear()
        cache[el["id"]] = (sig, pm)
        return pm

    def refresh_layers(self):
        self._building = True
        self.layers.blockSignals(True)
        self.layers.clear()
        folded = self.__dict__.setdefault("_folded", set())
        seen_groups = set()
        for el in reversed(self.d["elements"]):
            g = el.get("group")
            head = bool(g) and g not in seen_groups
            if g:
                seen_groups.add(g)
            it = QListWidgetItem()
            it.setData(Qt.UserRole, el["id"])
            it.setFlags(it.flags() | Qt.ItemIsDragEnabled)
            it.setToolTip(G.layer_info(el, self.d) + "\n\nDoble clic en el nombre: cambiarlo · arrastra para cambiar "
                                                      "el orden")
            self.layers.addItem(it)
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(4 + (14 if g and not head else 0), 2, 4, 2)
            h.setSpacing(6)
            if head:
                fb = QToolButton()
                fb.setText("▸" if g in folded else "▾")
                fb.setToolTip("Plegar o desplegar el grupo")
                fb.setAutoRaise(True)
                fb.clicked.connect(lambda _=False, g=g: (folded.symmetric_difference_update({g}),
                                                        self.refresh_layers()))
                h.addWidget(fb)
            th = QLabel()
            th.setPixmap(self._layer_thumb(el))
            h.addWidget(th)
            name = QLabel(("▣ " if head else "") + (el.get("name") or G.layer_name(el)))
            name.setStyleSheet("background: transparent;" + (f"color: {T.MUTED};" if el.get("hidden") else ""))
            h.addWidget(name, 1)
            for key, on_icon, off_icon, on_tip, off_tip in (("hidden", "eye_off", "eye", "Mostrar", "Ocultar"),
                                                            ("locked", "lock", "unlock", "Desbloquear", "Bloquear")):
                b, on = QToolButton(), bool(el.get(key))
                b.setAutoRaise(True)
                b.setIcon(I.icon(on_icon if on else off_icon, 18, T.TEXT_STRONG if on else T.MUTED))
                b.setIconSize(QSize(18, 18))
                b.setToolTip(on_tip if on else off_tip)
                b.setAccessibleName(f"{on_tip if on else off_tip} {el.get('name') or G.layer_name(el)}")
                b.clicked.connect(lambda _=False, el=el, key=key: self._layer_toggle(el, key))
                h.addWidget(b)
            it.setSizeHint(QSize(0, 42))
            self.layers.setItemWidget(it, row)
            if g and not head and g in folded:
                it.setHidden(True)
        self.layers.blockSignals(False)
        self._building = False
        self._sync_layer_sel()

    def _layer_toggle(self, el, key):
        el[key] = not el.get(key)
        it = self.items.get(el["id"])
        if it is not None:
            it.sync()
        self.commit()
        self.refresh_layers()
        self.build_props()

    def _layer_rename(self, it):
        el = G.find(self.d, it.data(Qt.UserRole))
        if el is None:
            return
        name, ok = QInputDialog.getText(self, "Nombre de la capa", "Nombre:", text=el.get("name") or G.layer_name(el))
        if ok:
            el["name"] = name.strip()
            self.commit()
            self.refresh_layers()

    def _sync_layer_sel(self):
        ids = {i.el["id"] for i in self.canvas.sc.selectedItems()}
        self.layers.blockSignals(True)
        for r in range(self.layers.count()):
            it = self.layers.item(r)
            it.setSelected(it.data(Qt.UserRole) in ids)
        self.layers.blockSignals(False)

    def _layers_to_scene(self):
        ids = {it.data(Qt.UserRole) for it in self.layers.selectedItems()}
        self._building = True
        for k, it in self.items.items():
            it.setSelected(k in ids)
        self._building = False
        self.on_selection()


    def _layers_moved(self, *_):
        ids = [self.layers.item(r).data(Qt.UserRole) for r in range(self.layers.count())]
        byid = {e["id"]: e for e in self.d["elements"]}
        self.d["elements"] = [byid[i] for i in reversed(ids) if i in byid]
        QTimer.singleShot(0, lambda: (self.rebuild(), self.commit()))
