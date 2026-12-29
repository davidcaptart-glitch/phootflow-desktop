"""Página «Imagen» de ENGRAVING STUDIO (Qt): foto → grabado con vista previa.

Elige una foto del diseño, un punto de partida y los ajustes de tramado (motor común `dither`); la vista previa se
calcula en un hilo a su tamaño real (hasta `imageprep.PREVIEW_PX`; si la salida es mayor, se avisa de la
resolución de la vista). Todo se guarda en el trabajo (`doc["images"]`) con deshacer; ni la foto ni el diseño de
Vector cambian. «Guardar PNG de grabado» escribe el tramado a resolución de salida con sus ppp.
"""
from __future__ import annotations

import os
import threading
import time

import numpy as np
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

import dither as DT
import workspaces.view_kit as VK
from engraving import imageprep as IP
from engraving import model as EM
from textos import claro, coma

TITLE = "ENGRAVING STUDIO"


def _label(text: str, kind: str = "") -> QLabel:
    return VK.note(text, kind) if kind else QLabel(text)


def _btn(text: str, kind: str = "ghost", icon: str | None = None, tip: str = "") -> QPushButton:
    return VK.button(text, kind, icon, tip)


def to_qimage(a: np.ndarray) -> QImage:
    a = np.ascontiguousarray(a)
    h, w = a.shape[:2]
    if a.ndim == 2:
        return QImage(a.data, w, h, w, QImage.Format_Grayscale8).copy()
    return QImage(a.data, w, h, w * 4, QImage.Format_RGBA8888).copy()


def _node_text(n: dict) -> str:
    w, h = (f"{v:.1f}".replace(".", ",") for v in n["size_mm"])
    return f"{n['name']}  ·  {w} × {h} mm"


class Slider(QWidget):
    """Regulador entero con su valor escrito al lado; `scale` para ajustes con decimales (gamma)."""
    moved = Signal()

    def __init__(self, lo: float, hi: float, scale: float = 1.0, fmt: str = "{:g}"):
        super().__init__()
        self.scale, self.fmt = scale, fmt
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.s = QSlider(Qt.Horizontal)
        self.s.setRange(int(round(lo * scale)), int(round(hi * scale)))
        self.lab = QLabel()
        self.lab.setMinimumWidth(42)
        self.lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(self.s, 1)
        h.addWidget(self.lab)
        self.s.valueChanged.connect(self._changed)

    def _changed(self, _v) -> None:
        self.lab.setText(self.fmt.format(self.value()))
        self.moved.emit()

    def value(self) -> float:
        return self.s.value() / self.scale

    def set(self, v: float) -> None:
        self.s.blockSignals(True)
        self.s.setValue(int(round(v * self.scale)))
        self.s.blockSignals(False)
        self.lab.setText(self.fmt.format(self.value()))


class _Bridge(QObject):
    done = Signal(object, int)


class Paper(QLabel):
    """Donde se ve el grabado: el fondo blanco es el «material» de la vista previa (contenido, no interfaz)."""

    def paintEvent(self, e) -> None:
        g = QPainter(self)
        g.fillRect(self.rect(), Qt.white)
        g.end()
        super().paintEvent(e)


class ImagePage(VK.Page):
    """`view` = la EngravingView (trabajo, carpeta, deshacer y guardar)."""

    def __init__(self, view):
        super().__init__("Imagen", "Convierte las fotos del diseño en puntos que el láser graba o no graba, a la "
                                   "resolución de tu máquina y al tamaño real de la foto en la pieza. La foto y el "
                                   "diseño no cambian: los ajustes se guardan en el trabajo y se aplican al exportar.")
        self.view = view
        self.nodes: list[dict] = []
        self.node: dict | None = None
        self.result: DT.Result | None = None
        self._src_cache: dict = {}
        self._gen = 0
        self._loading = False
        self.bridge = _Bridge()
        self.bridge.done.connect(self._done)
        self.timer = QTimer(self, singleShot=True, interval=220, timeout=self._compute)

        self.b_png = self.primary("  Guardar PNG de grabado…", "save",
                                  "La foto tramada a la resolución de salida, en 1 bit y con sus ppp dentro")
        self.b_png.clicked.connect(self.save_png)
        self.empty = VK.note("", "empty")
        self.add(self.empty)
        self.side = QWidget()                      # los ajustes van a Propiedades
        prev = self.card("", 1)
        self.fill()
        self.cards = [self.side, prev]

        left = QVBoxLayout(self.side)
        left.setContentsMargins(0, 0, 0, 0)
        top = QVBoxLayout()                          # el nombre encima y sin formulario: QFormLayout montaba filas con texto de varias líneas
        top.setSpacing(6)
        self.combo = QComboBox()
        self.combo.activated.connect(lambda _: self._pick())
        top.addWidget(QLabel("Foto"))
        top.addWidget(self.combo)
        prow = QHBoxLayout()
        self.preset = QComboBox()
        for k, (name, _) in DT.PRESETS.items():
            self.preset.addItem(name, k)
        b_pre = _btn("Aplicar", "ghost", tip="Sustituye los ajustes de esta foto por el punto de partida (conserva "
                                             "ppp y reflejo). Son ajustes de imagen, no de potencia.")
        b_pre.clicked.connect(self._apply_preset)
        prow.addWidget(self.preset, 1)
        prow.addWidget(b_pre)
        top.addWidget(QLabel("Punto de partida"))
        top.addLayout(prow)
        self.method = QComboBox()
        for k, (name, _) in DT.METHODS.items():
            self.method.addItem(name, k)
        self.method.activated.connect(lambda _: self._edit("method", "Método de tramado"))
        top.addWidget(QLabel("Método"))
        top.addWidget(self.method)
        self.m_help = VK.Words("", "faint", 62)     # hasta cuatro líneas, sin que se muevan los de abajo
        self.m_help.setAlignment(Qt.AlignTop)
        top.addWidget(self.m_help)
        self.dpi = QDoubleSpinBox(decimals=0, minimum=DT.DPI_RANGE[0], maximum=DT.DPI_RANGE[1], suffix=" ppp")
        self.dpi.setKeyboardTracking(False)
        self.dpi.valueChanged.connect(lambda _: self._edit("dpi", "Resolución"))
        self.dpi.setToolTip("Líneas por pulgada de la máquina. 254 ppp = 0,1 mm entre líneas; con diodo, "
                            "habitualmente entre 200 y 400 según el punto del láser.")
        self.dpi_mm = VK.Words("", "faint")
        top.addWidget(QLabel("Resolución"))
        top.addWidget(self.dpi)
        top.addWidget(self.dpi_mm)
        left.addLayout(top)
        f = QFormLayout()
        f.setRowWrapPolicy(QFormLayout.DontWrapRows)
        self.sl = {}
        for key, name, lo, hi, sc, fmt in (("brightness", "Brillo", -100, 100, 1, "{:+.0f}"),
                                           ("contrast", "Contraste", -100, 100, 1, "{:+.0f}"),
                                           ("gamma", "Gamma", 0.2, 3.0, 100, "{:.2f}"),
                                           ("black", "Negro (niveles)", 0, 254, 1, "{:.0f}"),
                                           ("white", "Blanco (niveles)", 1, 255, 1, "{:.0f}"),
                                           ("local", "Contraste local", 0, 100, 1, "{:.0f}"),
                                           ("sharpen", "Enfoque", 0, 100, 1, "{:.0f}"),
                                           ("threshold", "Umbral", 1, 254, 1, "{:.0f}")):
            s = Slider(lo, hi, sc, fmt)
            s.moved.connect(lambda k=key, n=name: self._edit(k, n))
            self.sl[key] = s
            lab = QLabel(name)
            f.addRow(lab, s)
            s.row_label = lab
        self.lpi = QDoubleSpinBox(decimals=0, minimum=5, maximum=200, suffix=" lpp")
        self.lpi.setToolTip("Líneas de puntos por pulgada del semitono (menos = puntos más grandes)")
        self.lpi.setKeyboardTracking(False)
        self.lpi.valueChanged.connect(lambda _: self._edit("lpi", "Lineatura"))
        self.angle = QDoubleSpinBox(decimals=0, minimum=-90, maximum=90, suffix="°")
        self.angle.setKeyboardTracking(False)
        self.angle.valueChanged.connect(lambda _: self._edit("angle", "Ángulo del semitono"))
        self.lpi_lab, self.angle_lab = QLabel("Lineatura"), QLabel("Ángulo")
        f.addRow(self.lpi_lab, self.lpi)
        f.addRow(self.angle_lab, self.angle)
        self.invert = QCheckBox("Invertir")
        self.invert.setToolTip("Para materiales que se aclaran al grabar: pizarra, vidrio, aluminio anodizado, "
                               "madera pintada de oscuro")
        self.invert.toggled.connect(lambda _: self._edit("invert", "Invertir"))
        self.mirror = QCheckBox("Reflejar")
        self.mirror.setToolTip("Para grabar por detrás de un vidrio o metacrilato y verlo por delante")
        self.mirror.toggled.connect(lambda _: self._edit("mirror", "Reflejar"))
        f.addRow("", self.invert)
        f.addRow("", self.mirror)
        left.addLayout(f)
        brow = QVBoxLayout()                         # uno bajo otro: en Propiedades no caben los dos
        self.b_reset = _btn("Restablecer", "ghost", "refresh")
        self.b_reset.clicked.connect(self._reset)
        self.b_forget = _btn("Exportar sin tramar", "ghost",
                             tip="Quita los ajustes: la foto sale tal cual en el SVG (la tramará tu programa de láser)")
        self.b_forget.clicked.connect(self._forget)
        brow.addWidget(self.b_reset)
        brow.addWidget(self.b_forget)
        left.addLayout(brow)
        for c in (self.combo, self.preset, self.method):
            c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            c.setMinimumContentsLength(16)
        right = QVBoxLayout()
        trow = QHBoxLayout()
        self.b_res = QPushButton("Resultado")
        self.b_org = QPushButton("Original")
        for x in (self.b_res, self.b_org):
            x.setCheckable(True)
            x.setAutoExclusive(True)
            x.setObjectName("chip")
            trow.addWidget(x)
        self.b_res.setChecked(True)
        for x in (self.b_res, self.b_org):
            x.toggled.connect(lambda _: self._show())
        self.real = QCheckBox("Píxeles reales (1:1)")
        self.real.toggled.connect(lambda _: self._show())
        trow.addWidget(self.real)
        trow.addStretch(1)
        right.addLayout(trow)
        self.area = QScrollArea()
        self.area.setAlignment(Qt.AlignCenter)
        self.area.setMinimumHeight(240)
        self.canvas = Paper()
        self.canvas.setAlignment(Qt.AlignCenter)
        self.area.setWidget(self.canvas)
        self.area.setWidgetResizable(False)
        right.addWidget(self.area, 1)
        self.info = VK.note("", "faint")
        right.addWidget(self.info)
        self.warn = VK.note("", "warn")
        right.addWidget(self.warn)
        prev.add(right, 1)

    # ------------------------------------------------------------------ datos
    @property
    def doc(self):
        return self.view.doc

    def refresh(self) -> None:
        """Vuelve a leer las fotos del diseño y los ajustes del trabajo (al entrar, tras deshacer…)."""
        self.nodes = []
        msg = ""
        if self.doc is None:
            msg = "No hay ningún trabajo abierto."
        elif EM.design_status(self.doc) not in ("ok", "modified"):
            msg = "Este trabajo aún no tiene diseño (o no se encuentra). Créalo en «Diseño»."
        else:
            try:
                self.nodes = IP.image_nodes(EM.load_design(self.doc))
            except (OSError, ValueError, KeyError) as e:
                msg = f"No se pudo leer el diseño: {claro(e)}"
            if not self.nodes and not msg:
                msg = ("El diseño no tiene fotos. Impórtalas en «Diseño» o arrástralas al lienzo del Designer; "
                       "los dibujos y textos de Vector no necesitan este paso.")
        self.empty.setText(msg)
        self.empty.setVisible(bool(msg))
        for c in self.cards:
            c.setVisible(not msg)
        keep = self.node["id"] if self.node else None
        self.combo.blockSignals(True)
        self.combo.clear()
        for n in self.nodes:
            mark = "✓ " if IP.entry(self.doc, n["id"]) else ""
            self.combo.addItem(mark + _node_text(n), n["id"])
        i = max(0, self.combo.findData(keep)) if self.nodes else -1
        self.combo.setCurrentIndex(i)
        self.combo.blockSignals(False)
        self.node = self.nodes[i] if self.nodes else None
        self._load()

    def describe(self) -> str:
        """El tramado de la foto elegida, en una línea (Propiedades)."""
        if not self.node or self.doc is None:
            return ""
        s = self._prep()
        return f"{DT.METHODS[s['method']][0]} · {s['dpi']:.0f} ppp"

    def _pick(self) -> None:
        self.node = self.nodes[self.combo.currentIndex()] if self.nodes else None
        self._load()

    def _prep(self) -> dict:
        return IP.prep_of(self.doc, self.node["id"]) if self.node and self.doc else DT.clean(None)

    def _load(self) -> None:
        """Ajustes de la foto elegida → controles."""
        s = self._prep()
        self._loading = True
        self.method.setCurrentIndex(max(0, self.method.findData(s["method"])))
        self.dpi.setValue(s["dpi"])
        for k, w in self.sl.items():
            w.set(s[k])
        self.lpi.setValue(s["lpi"])
        self.angle.setValue(s["angle"])
        self.invert.setChecked(s["invert"])
        self.mirror.setChecked(s["mirror"])
        self._loading = False
        self._visibility(s)
        self.b_forget.setEnabled(bool(self.node and IP.entry(self.doc, self.node["id"])))
        self.result = None
        self._show()
        if self.node:
            self.timer.start(0)

    def _visibility(self, s: dict) -> None:
        m = s["method"]
        self.m_help.setText(DT.METHODS[m][1])
        self.dpi_mm.setText(f"{DT.line_interval_mm(s['dpi']):.3f} mm entre líneas".replace(".", ","))
        for k in ("threshold",):
            self.sl[k].setVisible(m == "threshold")
            self.sl[k].row_label.setVisible(m == "threshold")
        for w in (self.lpi, self.lpi_lab, self.angle, self.angle_lab):
            w.setVisible(m == "halftone")

    def _form(self) -> dict:
        s = dict(self._prep())
        s.update(method=self.method.currentData(), dpi=self.dpi.value(), lpi=self.lpi.value(),
                 angle=self.angle.value(), invert=self.invert.isChecked(), mirror=self.mirror.isChecked())
        for k, w in self.sl.items():
            s[k] = w.value()
        return DT.clean(s)

    def _commit(self, s: dict, label: str, key: str | None = None) -> None:
        IP.set_prep(self.doc, self.node["id"], s, self.node["name"])
        self.view._changed(label, key)
        self.b_forget.setEnabled(True)
        self._visibility(s)
        self._mark_combo()
        self.timer.start()

    def _edit(self, key: str, label: str) -> None:
        if self._loading or not self.node or self.doc is None:
            return
        self._commit(self._form(), label, key=f"img:{self.node['id']}:{key}")

    def _apply_preset(self) -> None:
        if not self.node:
            return
        s = DT.preset(self.preset.currentData(), self._prep())
        self._commit(s, "Punto de partida: " + DT.PRESETS[self.preset.currentData()][0])
        self._load()

    def _reset(self) -> None:
        if not self.node:
            return
        base = self._prep()
        self._commit(DT.clean(dict(DT.DEFAULTS, dpi=base["dpi"])), "Restablecer ajustes de imagen")
        self._load()

    def _forget(self) -> None:
        if self.node and IP.forget(self.doc, self.node["id"]):
            self.view._changed("Exportar foto sin tramar")
            self._mark_combo()
            self._load()

    def _mark_combo(self) -> None:
        for i, n in enumerate(self.nodes):
            mark = "✓ " if IP.entry(self.doc, n["id"]) else ""
            self.combo.setItemText(i, mark + _node_text(n))
        self.view._refresh_project()

    # ------------------------------------------------------------------ cálculo
    def _source(self, node: dict):
        key = (node["href"], os.path.getmtime(node["href"]) if os.path.isfile(node["href"]) else 0)
        if key not in self._src_cache:
            self._src_cache = {key: IP._source(node)}
        return self._src_cache[key]

    def _compute(self) -> None:
        if not self.node or self.doc is None:
            return
        self._gen += 1
        gen, node, prep = self._gen, dict(self.node), self._form()
        self.info.setText("Calculando…")

        def work():
            try:
                res = IP.render(self.doc, node, prep, max_px=IP.PREVIEW_PX, src=self._source(node))
            except Exception as e:   # noqa: BLE001 — se enseña en la página
                res = e
            self.bridge.done.emit(res, gen)

        threading.Thread(target=work, daemon=True).start()

    def compute_now(self) -> None:
        """Sin hilo (pruebas y selftest)."""
        self.timer.stop()
        if self.node:
            self._gen += 1
            self._done(IP.render(self.doc, self.node, self._form(), max_px=IP.PREVIEW_PX,
                                 src=self._source(self.node)), self._gen)

    def _done(self, res, gen: int) -> None:
        if gen != self._gen:
            return   # llegó tarde: ya hay otra
        if isinstance(res, Exception):
            self.result = None
            self.info.setText("")
            self.warn.setText(f"No se pudo calcular: {res}")
            self._show()
            return
        self.result = res
        w, h = DT.output_px(res.size_mm, self._form()["dpi"])
        txt = (f"{coma(res.size_mm[0]):.1f} × {coma(res.size_mm[1]):.1f} mm  ·  salida {w} × {h} px a "
               f"{self._form()['dpi']:.0f} ppp")
        txt += f"  ·  se graba el {res.coverage:.0%}" if res.binary else f"  ·  potencia media {res.coverage:.0%}"
        if res.scaled:
            txt += f"  ·  vista previa a {res.dpi:.0f} ppp (el PNG y el SVG salen a la resolución completa)"
        self.info.setText(txt.replace(".", ","))
        self.warn.setText("\n".join(IP.warnings(self.node, res)))
        self._show()

    def _show(self) -> None:
        if not self.node:
            self.canvas.clear()
            return
        try:
            img = to_qimage(self.result.image) if self.b_res.isChecked() and self.result is not None else \
                to_qimage(self._source(self.node)) if self.b_org.isChecked() else None
        except (OSError, ValueError):
            img = None
        if img is None:
            self.canvas.clear()
            return
        pm = QPixmap.fromImage(img)
        if not self.real.isChecked():
            vp = self.area.viewport().size()
            pm = pm.scaled(max(50, vp.width() - 4), max(50, vp.height() - 4), Qt.KeepAspectRatio,
                           Qt.SmoothTransformation)
        self.canvas.setPixmap(pm)
        self.canvas.resize(pm.size())

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if not self.real.isChecked():
            self._show()

    # ------------------------------------------------------------------ salida
    def save_png(self) -> None:
        if not self.node:
            return
        last = self.view.qs.value("engraving/export_dir", os.path.expanduser("~"))
        base = EM._safe_name(f"{self.doc['name']} {self.node['name']}") + ".png"
        p, _ = QFileDialog.getSaveFileName(self, "Guardar PNG de grabado", os.path.join(last, base), "PNG (*.png)")
        if not p:
            return
        try:
            res = IP.export_png(self.doc, self.node, p)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, TITLE, f"No se pudo guardar:\n{claro(e)}")
            return
        self.view.qs.setValue("engraving/export_dir", os.path.dirname(p))
        self.doc["exports"].append({"path": os.path.abspath(p), "format": "png", "units": "mm",
                                    "when": time.time(), "size_mm": [round(v, 3) for v in res.size_mm],
                                    "dpi": round(res.dpi, 2), "image": self.node["name"]})
        self.view._changed("Guardar PNG de grabado")
        self.view.save_now()
        self.view._refresh_exports()
        self.view.saved_lbl.setText(f"PNG guardado · {res.px[0]} × {res.px[1]} px a {res.dpi:.0f} ppp")
