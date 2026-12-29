"""Diálogos de Graphics: vectorizar para imprenta, fondo y exportar.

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
from graphics_style import (  # noqa: F401
    _btn,
    _checker,
    _qimage,
)
from textos import claro, coma

# ------------------------------------------------------------------ diálogos

class VectorizeDialog(QDialog):
    """Vectorizar una imagen. Con `export_only` solo guarda el archivo (SVG, PDF, EPS o DXF): lo usan la
    exportación de Graphics («Vectorizado para imprenta») y la de Edits."""

    def __init__(self, parent, rgb: np.ndarray, export_only: bool = False, size_mm: float | None = None,
                 name: str = "vector", start_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Vectorizar para imprenta" if export_only else "Vectorizar")
        self.rgb = rgb
        self.export_only = export_only
        self.name = name
        self.start_dir = start_dir
        self.saved = ""
        self.vec = None
        self.choice = ""
        self.resize(980, 620)
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.a = QLabel()
        self.b = QLabel()
        for lab, t in ((self.a, "Original"), (self.b, "Vector")):
            box = QVBoxLayout()
            tt = QLabel(t)
            tt.setObjectName("cardTitle")
            box.addWidget(tt)
            lab.setMinimumSize(440, 440)
            lab.setAlignment(Qt.AlignCenter)
            lab.setStyleSheet("background: #ffffff; border: 1px solid #333;")
            box.addWidget(lab, 1)
            row.addLayout(box, 1)
        v.addLayout(row, 1)
        f = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(["Color", "Blanco y negro"])
        self.colors = QSpinBox()
        self.colors.setRange(2, 24)
        self.colors.setValue(6)
        self.detail = QSlider(Qt.Horizontal)
        self.detail.setRange(0, 100)
        self.detail.setValue(60)
        self.detail.setFixedWidth(160)
        self.drop = QCheckBox("Quitar el fondo")
        self.invert = QCheckBox("Invertir")
        self.invert.setToolTip("B/N: usar lo claro como tinta (neones, logos claros sobre fondo oscuro)")
        self.curves = QCheckBox("Curvas suaves")
        self.curves.setChecked(True)
        for w_ in (QLabel("Modo"), self.mode, QLabel("Colores"), self.colors, QLabel("Detalle"), self.detail,
                   self.invert, self.drop, self.curves):
            f.addWidget(w_)
        f.addStretch(1)
        v.addLayout(f)
        f2 = QHBoxLayout()
        self.width_mm = QDoubleSpinBox()
        self.width_mm.setRange(0, 10000)
        self.width_mm.setDecimals(1)
        self.width_mm.setSuffix(" mm")
        self.width_mm.setSpecialValueText("sin tamaño")
        self.width_mm.setValue(size_mm or 0)
        self.width_mm.setToolTip("Ancho real del archivo (el alto va en proporción). Un vector se puede escalar "
                                 "después sin perder calidad.")
        self.cmyk = QCheckBox("Tintas en CMYK (PDF y EPS)")
        self.cmyk.setToolTip("Conversión simple sin perfil ICC; la imprenta ajusta con el suyo")
        for w_ in (QLabel("Ancho de impresión"), self.width_mm, self.cmyk):
            f2.addWidget(w_)
        f2.addStretch(1)
        v.addLayout(f2)
        self.info = QLabel("")
        self.info.setObjectName("meta")
        v.addWidget(self.info)
        bb = QHBoxLayout()
        bb.addStretch(1)
        tip = "SVG, PDF vectorial, EPS o DXF: solo trazados, para imprenta, vinilo, plotter o láser"
        if export_only:
            bb.addWidget(_btn("Cancelar", "", "", self.reject))
            bb.addWidget(_btn("Guardar…", "primary", tip, self.save_vector))
        else:
            bb.addWidget(_btn("Guardar vector…", "ghost", tip, self.save_vector))
            bb.addWidget(_btn("Cancelar", "", "", self.reject))
            bb.addWidget(_btn("Añadir encima", "", "Deja la foto y pone el vector encima",
                              lambda: self._done("add")))
            bb.addWidget(_btn("Sustituir la foto", "primary", "", lambda: self._done("replace")))
        v.addLayout(bb)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.preview)
        for s in (self.mode.currentIndexChanged, self.colors.valueChanged, self.detail.valueChanged,
                  self.drop.toggled, self.curves.toggled, self.invert.toggled):
            s.connect(lambda *_: self.timer.start(300))
        self.mode.currentIndexChanged.connect(lambda i: (self.colors.setEnabled(i == 0),
                                                         self.invert.setEnabled(i == 1)))
        self.invert.setEnabled(False)
        self.a.setPixmap(self._fit(QPixmap.fromImage(_qimage(rgb))))
        QTimer.singleShot(0, self.preview)

    def _fit(self, pm):
        return pm.scaled(QSize(440, 440), Qt.KeepAspectRatio, Qt.SmoothTransformation)

    def params(self):
        return dict(mode="bw" if self.mode.currentIndex() == 1 else "color", colors=self.colors.value(),
                    detail=self.detail.value(), drop_bg=self.drop.isChecked(), curves=self.curves.isChecked(),
                    invert=self.invert.isChecked())

    def preview(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            t = time.time()
            self.vec = G.vectorize(self.rgb, max_side=700, **self.params())
            vw, vh = self.vec["viewbox"]
            s = 440 / max(vw, vh)
            pm = _checker(round(vw * s), round(vh * s)) if self.drop.isChecked() else \
                QPixmap(round(vw * s), round(vh * s))
            if not self.drop.isChecked():
                pm.fill(Qt.white)
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            el = G.vector_el(self.vec, 0, 0, vw * s, vh * s)
            G.paint_element(p, el, G.ImageCache())
            p.end()
            self.b.setPixmap(pm)
            nodes = sum(sp["d"].count("C") + sp["d"].count("L") for sp in self.vec["paths"])
            nc = len(self.vec["paths"])
            self.info.setText(f"{nc} {'color' if nc == 1 else 'colores'} · {nodes} segmentos · "
                              f"{coma(time.time() - t):.1f} s")
        finally:
            QApplication.restoreOverrideCursor()

    def final(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            return G.vectorize(self.rgb, max_side=1400, **self.params())
        finally:
            QApplication.restoreOverrideCursor()

    def save_vector(self):
        filters = [f"{lab} — {tip} (*.{ext})" for ext, (lab, tip) in EF.VECTOR.items()]
        base = os.path.join(self.start_dir, self.name) if self.start_dir else self.name
        path, flt = QFileDialog.getSaveFileName(self, "Guardar vectorizado", base + ".pdf", ";;".join(filters),
                                                filters[1])
        if not path:
            return
        ext = list(EF.VECTOR)[filters.index(flt)] if flt in filters else "pdf"
        if os.path.splitext(path)[1].lower().lstrip(".") not in EF.VECTOR:
            path += "." + ext
        try:
            EF.save_vector(self.final(), path, self.width_mm.value() or None, self.cmyk.isChecked(), self.name)
        except Exception as ex:
            QMessageBox.warning(self, "Vectorizar", f"No se pudo guardar: {claro(ex)}")
            return
        self.saved = path
        if self.export_only:
            self.accept()
        else:
            QMessageBox.information(self, "Vectorizar", f"Guardado:\n{path}")

    def _done(self, c):
        self.vec = self.final()
        self.choice = c
        self.accept()


class BackgroundDialog(QDialog):
    def __init__(self, parent, rgb: np.ndarray):
        super().__init__(parent)
        self.setWindowTitle("Quitar fondo")
        self.rgb = rgb
        self.out = None
        self.method = "auto"
        self.resize(900, 600)
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.a, self.b = QLabel(), QLabel()
        for lab in (self.a, self.b):
            lab.setMinimumSize(420, 420)
            lab.setAlignment(Qt.AlignCenter)
            row.addWidget(lab, 1)
        v.addLayout(row, 1)
        f = QHBoxLayout()
        self.combo = QComboBox()
        for k, t in G.BG_METHODS.items():
            self.combo.addItem(t, k)
        self.tol = QSlider(Qt.Horizontal)
        self.tol.setRange(4, 60)
        self.tol.setValue(18)
        self.tol.setFixedWidth(150)
        self.tol.setToolTip("Tolerancia del color de fondo (solo «Fondo liso / logo»)")
        self.feather = QSlider(Qt.Horizontal)
        self.feather.setRange(0, 6)
        self.feather.setValue(1)
        self.feather.setFixedWidth(100)
        for w_ in (QLabel("Método"), self.combo, QLabel("Tolerancia"), self.tol, QLabel("Suavizar borde"),
                   self.feather):
            f.addWidget(w_)
        f.addStretch(1)
        v.addLayout(f)
        self.info = QLabel("")
        self.info.setObjectName("meta")
        v.addWidget(self.info)
        bb = QHBoxLayout()
        bb.addStretch(1)
        bb.addWidget(_btn("Cancelar", "", "", self.reject))
        self.ok = _btn("Aplicar", "primary", "", self.accept)
        bb.addWidget(self.ok)
        v.addLayout(bb)
        self.a.setPixmap(QPixmap.fromImage(_qimage(rgb)).scaled(QSize(420, 420), Qt.KeepAspectRatio,
                                                                Qt.SmoothTransformation))
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.preview)
        for s in (self.combo.currentIndexChanged, self.tol.valueChanged, self.feather.valueChanged):
            s.connect(lambda *_: self.timer.start(350))
        QTimer.singleShot(0, self.preview)

    def run(self, rgb):
        return G.remove_background(rgb, self.combo.currentData(), float(self.tol.value()),
                                   float(self.feather.value()))

    def preview(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            h, w = self.rgb.shape[:2]
            s = min(1.0, 800 / max(h, w))
            import cv2
            small = cv2.resize(self.rgb, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)
            out, used = self.run(small)
            self.method = used
            img = _qimage(out)
            pm = _checker(img.width(), img.height())
            p = QPainter(pm)
            p.drawImage(0, 0, img)
            p.end()
            self.b.setPixmap(pm.scaled(QSize(420, 420), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.info.setText(f"Método: {G.BG_METHODS.get(used, used)}. El original no se modifica: se guarda un "
                              f"PNG recortado aparte.")
        except Exception as ex:
            self.info.setText(f"No se pudo: {claro(ex)}")
        finally:
            QApplication.restoreOverrideCursor()

    def final(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            out, used = self.run(self.rgb)
            return out, used
        finally:
            QApplication.restoreOverrideCursor()


# formato del diálogo de exportar → (texto, extensión)
EXPORT_FORMATS = {
    "pdf": ("PDF para imprenta (vectorial, sangrado y marcas)", ".pdf"),
    "vec": ("Vectorizado para imprenta: todo trazados (SVG, PDF, EPS, DXF)", ""),
    "svg": ("SVG editable (textos y formas como vector)", ".svg"),
    "png": ("PNG — sin pérdida, con transparencia", ".png"),
    "jpg": ("JPG — foto, la más compatible", ".jpg"),
    "webp": ("WebP — web y redes, pesa poco", ".webp"),
    "avif": ("AVIF — web moderna, aún menos peso", ".avif"),
    "tif": ("TIFF — imprenta, sin pérdida (CMYK opcional)", ".tif"),
    "gif": ("GIF — animado con las páginas", ".gif"),
    "pdfimg": ("PDF de imagen (una imagen por página)", ".pdf"),
    "mp4": ("Vídeo MP4 — con las animaciones", ".mp4"),
    "bmp": ("BMP", ".bmp"),
}


class ExportDialog(QDialog):
    HINTS = {
        "pdf": "Lo que pide casi toda imprenta: textos y formas vectoriales, fotos a 300 ppp, sangrado y marcas.",
        "vec": "Pasa TODO el diseño (fotos incluidas) a trazados de color, sin mapas de bits ni fuentes: para "
               "vinilo, serigrafía, bordado, plotter, láser o imprentas que piden «vector». Eliges el número "
               "de colores y el detalle viendo el resultado.",
        "svg": "Vectorial y editable en Illustrator, Inkscape o la web; las fotos van incrustadas.",
        "tif": "Sin pérdida y con la resolución de impresión; con CMYK, listo para imprentas que lo piden así.",
        "gif": "Con varias páginas sale animado; 256 colores, mejor para gráficos que para fotos.",
        "webp": "Con varias páginas puede salir animado (como un GIF pero con todos los colores).",
        "pdfimg": "Cada página como una imagen dentro del PDF (para quien no quiere vectorial).",
        "mp4": "Vídeo con las animaciones de entrada de cada página (Animar ▾ en la barra de arriba); cada página dura "
               "lo que diga su «Duración». Para redes, stories o una pantalla.",
    }

    def __init__(self, parent, d: dict, cache=None):
        super().__init__(parent)
        self.setWindowTitle("Exportar diseño")
        self.d = d
        self.cache = cache or G.ImageCache()
        outer = QHBoxLayout(self)
        self.proof = QLabel()
        self.proof.setFixedSize(300, 380)
        self.proof.setAlignment(Qt.AlignCenter)
        self.proof.setStyleSheet("background: #2a2a2a;")
        self.proof.setToolTip("Prueba de la hoja del PDF: sangrado (lo que se corta) y marcas de corte")
        outer.addWidget(self.proof)
        f = QFormLayout()
        outer.addLayout(f)
        self.fmt = QComboBox()
        import free_export as FE
        for k, (t, x) in EXPORT_FORMATS.items():
            # versión gratuita (D-274): las de imprenta y los vectoriales se ven, con su motivo
            why = FE.blocked("graphics", FE.PRINT) if k in ("pdf", "vec") else FE.blocked_path("graphics", "x" + x)
            self.fmt.addItem(t + ("  · no en la versión gratuita" if why else ""), k)
            if why:
                self.fmt.setItemData(self.fmt.count() - 1, why, Qt.ToolTipRole)
        # formato por defecto según el diseño (imprenta: PDF; redes: PNG) y, si lo hay, el último usado
        unit = d.get("unit", "px")
        last = QSettings("PhootFlow", "Graphics").value(f"export_fmt_{unit}", "pdf" if unit == "mm" else "png")
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(last)))
        f.addRow("Formato", self.fmt)
        n = len(d.get("pages") or [1])
        self.pages = QComboBox()
        self.pages.addItems([f"Todas ({n})", f"Solo esta (la {d.get('page', 0) + 1})", "Elegir…"])
        self.pages_txt = QLineEdit()
        self.pages_txt.setPlaceholderText("p. ej. 1-3, 5")
        self.pages_txt.setVisible(False)
        self.pages.currentIndexChanged.connect(lambda i: self.pages_txt.setVisible(i == 2))
        pr = QHBoxLayout()
        pr.addWidget(self.pages, 1)
        pr.addWidget(self.pages_txt, 1)
        if n > 1:
            f.addRow("Páginas", pr)
        else:
            self.pages.hide()
        self.bleed = QDoubleSpinBox()
        self.bleed.setRange(0, 10)
        self.bleed.setValue(3.0 if d.get("unit") == "mm" else 0.0)
        self.bleed.setSuffix(" mm")
        self.marks = QCheckBox("Marcas de corte")
        self.marks.setChecked(d.get("unit") == "mm")
        self.cmyk = QCheckBox("CMYK (sin perfil, conversión simple; con el de la imprenta, color exacto)")
        self.icc = d.get("icc", "") or ""
        self.icc_btn = QPushButton("Perfil de la imprenta (ICC)…")
        self.icc_btn.setToolTip("El perfil CMYK que te da la imprenta (FOGRA, GRACoL…): se usa para convertir y "
                                "va incrustado. Se guarda con el diseño")
        self.icc_btn.clicked.connect(self._pick_icc)
        self.icc_clear = QPushButton("Quitar")
        self.icc_clear.clicked.connect(lambda: self._set_icc(""))
        self.icc_lbl = QLabel()
        self.icc_lbl.setObjectName("meta")
        self.icc_lbl.setWordWrap(True)
        self.outline = QCheckBox("Convertir textos a contornos (la imprenta no necesita las fuentes)")
        self.outline.setChecked(True)
        self.scale = QComboBox()
        self.scale.addItems(["1×", "2×", "3×", "4×"])
        self.quality = QSpinBox()
        self.quality.setRange(50, 100)
        self.quality.setValue(92)
        self.animate = QCheckBox("Animación: una página por fotograma")
        self.animate.setChecked(len(d.get("pages") or []) > 1)
        self.duration = QDoubleSpinBox()
        self.duration.setRange(0.1, 30)
        self.duration.setValue(1.5)
        self.duration.setSuffix(" s por página")
        f.addRow("Sangrado", self.bleed)
        f.addRow("", self.marks)
        f.addRow("", self.cmyk)
        ir = QHBoxLayout()
        ir.addWidget(self.icc_btn)
        ir.addWidget(self.icc_clear)
        ir.addStretch(1)
        f.addRow("", ir)
        f.addRow("", self.icc_lbl)
        self.cmyk.toggled.connect(self._upd)
        f.addRow("", self.outline)
        f.addRow("Escala", self.scale)
        f.addRow("Calidad", self.quality)
        f.addRow("", self.animate)
        f.addRow("Duración", self.duration)
        self.hint = QLabel("")
        self.hint.setObjectName("meta")
        self.hint.setWordWrap(True)
        self.hint.setMaximumWidth(380)
        f.addRow(self.hint)
        info = QLabel(f"Tamaño: {G.size_label(d)}" + (" · fotos a 300 ppp" if d.get("unit") == "mm" else ""))
        info.setObjectName("meta")
        f.addRow(info)
        self.save_as = False
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Descargar")
        bb.button(QDialogButtonBox.Ok).setProperty("exports", True)
        bb.button(QDialogButtonBox.Ok).setObjectName("primary")
        bb.button(QDialogButtonBox.Ok).setToolTip("A la carpeta «Diseños» de la sesión (o Documentos), sin preguntar")
        sa = bb.addButton("Guardar como…", QDialogButtonBox.ActionRole)
        sa.clicked.connect(lambda: (setattr(self, "save_as", True), self.accept()))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.fmt.currentIndexChanged.connect(self._upd)
        self.bleed.valueChanged.connect(self._proof)
        self.marks.toggled.connect(self._proof)
        self.animate.toggled.connect(self._upd)
        self._upd()

    def key(self) -> str:
        return self.fmt.currentData()

    def _icc_text(self):
        import color_cmyk as CC
        if not self.icc:
            self.icc_lbl.setText("Sin perfil: conversión simple.")
        elif CC.is_cmyk_profile(self.icc):
            self.icc_lbl.setText("Perfil: " + CC.icc_info(self.icc)["name"])
        else:
            self.icc_lbl.setText("El perfil guardado ya no está o no es CMYK: conversión simple.")

    def _set_icc(self, path: str):
        self.icc = path
        self._upd()

    def _pick_icc(self):
        import color_cmyk as CC
        start = os.path.dirname(self.icc) if self.icc else os.path.join(
            os.environ.get("WINDIR", r"C:\Windows"), "System32", "spool", "drivers", "color")
        path, _ = QFileDialog.getOpenFileName(self, "Perfil de la imprenta", start, "Perfiles ICC (*.icc *.icm)")
        if not path:
            return
        if not CC.is_cmyk_profile(path):
            QMessageBox.warning(self, "Perfil de la imprenta", "Ese archivo no es un perfil CMYK.")
            return
        self._set_icc(path)

    def page_list(self) -> list[int]:
        """Índices de las páginas a exportar."""
        n = len(self.d.get("pages") or [1])
        i = self.pages.currentIndex()
        if i == 0 or n == 1:
            return list(range(n))
        if i == 1:
            return [self.d.get("page", 0)]
        out = []
        for part in self.pages_txt.text().replace(";", ",").split(","):
            part = part.strip()
            try:
                if "-" in part:
                    a, b = (int(x) for x in part.split("-", 1))
                    out += list(range(a, b + 1))
                elif part:
                    out.append(int(part))
            except ValueError:
                continue
        out = [k - 1 for k in dict.fromkeys(out) if 1 <= k <= n]
        return out or list(range(n))

    def _upd(self, *_):
        k = self.key()
        multi = len(self.d.get("pages") or []) > 1
        for w_ in (self.bleed, self.marks, self.outline):
            w_.setEnabled(k == "pdf")
        self.cmyk.setEnabled(k in ("pdf", "tif", "pdfimg"))
        on = self.cmyk.isEnabled() and self.cmyk.isChecked()
        self.icc_btn.setEnabled(on)
        self.icc_clear.setEnabled(on and bool(self.icc))
        self.icc_lbl.setEnabled(on)
        self._icc_text()
        self.animate.setEnabled(k in EF.ANIMATED and (multi or G.animated(self.d)))
        self.duration.setEnabled(k in EF.ANIMATED and multi and self.animate.isChecked())
        self.scale.setEnabled(k not in ("pdf", "svg", "vec"))
        self.quality.setEnabled(k in ("jpg", "webp", "avif"))
        self.hint.setText(self.HINTS.get(k, ""))
        self._proof()

    def _proof(self, *_):
        pdf = self.key() == "pdf"
        img = G.print_proof(self.d, self.cache, self.bleed.value() if pdf else 0, self.marks.isChecked() and pdf,
                            res=60) if pdf else G.thumbnail(self.d, self.cache, 380)
        self.proof.setPixmap(QPixmap.fromImage(img).scaled(QSize(290, 370), Qt.KeepAspectRatio,
                                                           Qt.SmoothTransformation))
