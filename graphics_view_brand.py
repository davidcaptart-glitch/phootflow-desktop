"""Panel Marca de GraphicsView: marca activa de brand_core, colores, fuentes, paletas y logos.

Sale de graphics.py (G12): `GraphicsView` hereda de `BrandMixin`, así que los métodos siguen siendo suyos con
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
    _btn,
    _swatch_icon,
)
from graphics_widgets import (  # noqa: F401
    HintList, PhotoList,
)


class BrandMixin:
    """Métodos de GraphicsView (necesitan su estado: self.d, self.canvas, self.props…)."""

    # ---------------------------------------------------------- panel «Marca» común (D-325, D-329)
    def _build_brand_panel(self):
        """El panel común de GRAPHICS, FLOW y VECTOR (`brand_panel.BrandPanel`)."""
        import brand_core.kit as BK
        import brand_panel as BPN
        self.brand = BK.load(self.cfg_dir)
        self.brand_panel = BPN.BrandPanel(self, "graphics", self.cfg_dir)
        return BPN.scrolled(self.brand_panel)

    # ---------------------------------------------------------- kit de marca
    def _build_brand(self):
        import brand_core.kit as BK
        self.brand = BK.load(self.cfg_dir)     # la marca activa de brand_core (o el kit de siempre si no hay)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 8, 4, 4)
        t = QLabel("MARCA")
        t.setObjectName("cardTitle")
        v.addWidget(t)
        self.brand_pick = QComboBox()
        self.brand_pick.setToolTip("La marca de este equipo con la que trabaja Graphics. Es la misma que ven Flow y "
                                   "BRAND STUDIO: lo que cambies aquí cambia allí.")
        self.brand_pick.activated.connect(self._brand_pick)
        v.addWidget(self.brand_pick)
        t = QLabel("COLORES")
        t.setObjectName("cardTitle")
        v.addWidget(t)
        self.brand_cols = HintList()
        self.brand_cols.set_hint("Sin colores todavía: «Añadir color…»")
        self.brand_cols.setViewMode(QListWidget.IconMode)
        self.brand_cols.setIconSize(QSize(30, 30))
        self.brand_cols.setGridSize(QSize(38, 38))
        self.brand_cols.setMovement(QListWidget.Static)
        self.brand_cols.setFixedHeight(90)
        self.brand_cols.setToolTip("Aparecen los primeros en todos los selectores de color · doble clic: aplicar al "
                                   "elemento seleccionado")
        self.brand_cols.itemDoubleClicked.connect(lambda it: self.apply_color(it.data(Qt.UserRole)))
        v.addWidget(self.brand_cols)
        r = QHBoxLayout()
        r.addWidget(_btn("Añadir color…", "small", "", self._brand_add_color))
        r.addWidget(_btn("Quitar", "small", "", self._brand_del_color))
        v.addLayout(r)
        t = QLabel("FUENTES")
        t.setObjectName("cardTitle")
        v.addWidget(t)
        self.brand_title = QFontComboBox()
        self.brand_body = QFontComboBox()
        self._brand_loading = True
        for cb, key, lab in ((self.brand_title, "title_font", "Títulos"), (self.brand_body, "body_font", "Texto")):
            cb.lineEdit().setPlaceholderText("Sin elegir")
            self._brand_show_font(cb, self.brand.get(key))
            cb.currentFontChanged.connect(lambda f, key=key: self._brand_set(key, f.family())
                                          if not getattr(self, "_brand_loading", False) else None)
            r = QHBoxLayout()
            lb = QLabel(lab)
            lb.setFixedWidth(50)
            lb.setObjectName("muted")
            r.addWidget(lb)
            r.addWidget(cb, 1)
            v.addLayout(r)
        self._brand_loading = False
        v.addWidget(_btn("Aplicar las fuentes a este diseño", "", "Títulos (textos grandes) y texto (el resto), en "
                                                                  "todas las páginas", self.apply_brand))
        t = QLabel("PALETAS")
        t.setObjectName("cardTitle")
        v.addWidget(t)
        self.brand_pals = HintList()
        self.brand_pals.set_hint("Sin paletas: «Guardar la de este diseño» toma sus colores")
        self.brand_pals.setIconSize(QSize(120, 22))
        self.brand_pals.setFixedHeight(110)
        self.brand_pals.setToolTip("Clic: aplicar la paleta (y las fuentes de la marca) a todo el diseño · "
                                   "Ctrl+Z lo deshace")
        self.brand_pals.itemClicked.connect(lambda it: self.apply_palette(it.data(Qt.UserRole)))
        v.addWidget(self.brand_pals)
        r = QHBoxLayout()
        r.addWidget(_btn("Guardar la de este diseño", "small", "Los colores más usados del diseño como paleta",
                         self._brand_add_palette))
        r.addWidget(_btn("Quitar", "small", "", self._brand_del_palette))
        v.addLayout(r)
        t = QLabel("LOGOS")
        t.setObjectName("cardTitle")
        v.addWidget(t)
        self.brand_logos = PhotoList()
        self.brand_logos.set_hint("Sin logos: «Añadir logo…» (PNG o SVG)")
        self.brand_logos.setViewMode(QListWidget.IconMode)
        self.brand_logos.setIconSize(QSize(100, 70))
        self.brand_logos.setGridSize(QSize(112, 84))
        self.brand_logos.setResizeMode(QListWidget.Adjust)
        self.brand_logos.setMovement(QListWidget.Static)
        self.brand_logos.setDragEnabled(True)
        self.brand_logos.setToolTip("Arrastra al lienzo o doble clic para añadir")
        self.brand_logos.itemDoubleClicked.connect(lambda it: self.place_photo(it.data(Qt.UserRole)))
        v.addWidget(self.brand_logos, 1)
        r = QHBoxLayout()
        r.addWidget(_btn("Añadir logo…", "small", "PNG con transparencia, JPG o el recorte de «Quitar fondo»",
                         self._brand_add_logo))
        r.addWidget(_btn("Quitar", "small", "", self._brand_del_logo))
        v.addLayout(r)
        v.addWidget(_btn("Comprobar marca…", "", "Este diseño contra la marca: colores, fuentes, logotipos, "
                                                 "contraste y márgenes. Corregir se deshace con Ctrl+Z",
                         lambda: AB.run("graphics.brand.check", external=False)))
        self._brand_refresh()
        return w

    def _brand_fill_pick(self):
        import brand_core.store as BS
        self.brand_pick.blockSignals(True)
        self.brand_pick.clear()
        for r in BS.list_brands(self.cfg_dir):
            self.brand_pick.addItem(r["name"], r["id"])
        if not self.brand.get("brand_id"):
            self.brand_pick.insertItem(0, "Kit de Graphics (sin marca)", "")
        self.brand_pick.addItem("＋ Nueva marca…", "__new__")
        i = self.brand_pick.findData(self.brand.get("brand_id", ""))
        self.brand_pick.setCurrentIndex(max(0, i))
        self.brand_pick.blockSignals(False)

    def _brand_pick(self, i):
        import brand_core.kit as BK
        import brand_core.store as BS
        bid = self.brand_pick.itemData(i)
        if bid == "__new__":
            name, ok = QInputDialog.getText(self, "Nueva marca", "Nombre de la marca:")
            if not ok or not name.strip():
                return self._brand_fill_pick()
            b = BS.create(self.cfg_dir, name.strip())
            if not self.brand.get("brand_id"):      # el kit sin marca pasa a la marca nueva: no se pierde nada
                b = BS.save(self.cfg_dir, BK.update_brand(b, self.brand))
            bid = b["id"]
        BK.set_active(self.cfg_dir, bid)
        self.brand_reload()

    def brand_reload(self):
        """Vuelve a leer la marca activa (otro entorno o BRAND STUDIO pueden haberla cambiado)."""
        import brand_core.kit as BK
        self.brand = BK.load(self.cfg_dir)
        if getattr(self, "brand_panel", None) is not None:
            self.brand_panel.refresh()
        if not hasattr(self, "brand_title"):
            return
        self._brand_loading = True
        for cb, key in ((self.brand_title, "title_font"), (self.brand_body, "body_font")):
            self._brand_show_font(cb, self.brand.get(key))
        self._brand_loading = False
        self._brand_refresh()

    @staticmethod
    def _brand_show_font(cb, family) -> None:
        """La fuente de la marca, o «Sin elegir» (antes salía la primera fuente de Windows, p. ej. «3ds»)."""
        if family:
            cb.setCurrentText(family)
        else:
            cb.setCurrentIndex(-1)
            cb.setEditText("")

    def _brand_refresh(self):
        if getattr(self, "brand_panel", None) is not None:
            self.brand_panel.refresh()
        if not hasattr(self, "brand_cols"):     # con el panel común no hay lista vieja que rellenar
            return
        if hasattr(self, "brand_pick"):
            self._brand_fill_pick()
        if hasattr(self, "brand_pals"):
            self.brand_pals.clear()
            for i, pal in enumerate(self.brand.get("palettes", [])):
                pm = QPixmap(120, 22)
                pm.fill(Qt.transparent)
                p = QPainter(pm)
                cols = pal.get("colors", [])[:6]
                for k, c in enumerate(cols):
                    p.fillRect(QRectF(k * 120 / max(1, len(cols)), 0, 120 / max(1, len(cols)), 22), G.qcolor(c))
                p.end()
                it = QListWidgetItem(QIcon(pm), pal.get("name", f"Paleta {i + 1}"))
                it.setData(Qt.UserRole, i)
                self.brand_pals.addItem(it)
        self.brand_cols.clear()
        for c in self.brand["colors"]:
            it = QListWidgetItem(_swatch_icon(c, 30), "")
            it.setData(Qt.UserRole, c)
            it.setToolTip(c)
            self.brand_cols.addItem(it)
        self.brand_logos.clear()
        for path in self.brand["logos"]:
            it = QListWidgetItem(QIcon(path), "")
            it.setData(Qt.UserRole, path)
            it.setToolTip(os.path.basename(path))
            self.brand_logos.addItem(it)

    def _brand_save(self):
        import brand_core.kit as BK
        try:
            self.brand = BK.save(self.cfg_dir, self.brand)
        except (OSError, ValueError) as ex:
            QMessageBox.warning(self, "Marca", f"No se pudo guardar: {ex}")
        self._brand_refresh()

    def _brand_set(self, key, val):
        self.brand[key] = val
        self._brand_save()

    def _brand_add_palette(self):
        import graphics_magic as M
        cols = M.design_palette(self.d, 5)
        if not cols:
            return
        name, ok = QInputDialog.getText(self, "Paleta de la marca", "Nombre:",
                                        text=f"Paleta {len(self.brand.get('palettes', [])) + 1}")
        if not ok:
            return
        self.brand.setdefault("palettes", []).append({"name": name.strip() or "Paleta", "colors": cols})
        for c in cols:   # sus colores también en los selectores
            if c not in self.brand["colors"]:
                self.brand["colors"].append(c)
        self._brand_save()

    def _brand_del_palette(self):
        it = self.brand_pals.currentItem()
        if it is not None:
            del self.brand["palettes"][it.data(Qt.UserRole)]
            self._brand_save()

    def apply_palette(self, i):
        """La paleta `i` de la marca (y sus fuentes, si las hay) en todo el diseño."""
        import graphics_magic as M
        pals = self.brand.get("palettes", [])
        if i is None or i >= len(pals):
            return
        pal = pals[i]
        G.sync_page(self.d)
        M.restyle(self.d, M.style_from_palette(pal.get("name", ""), pal.get("colors", []),
                                               self.brand.get("title_font", ""), self.brand.get("body_font", "")))
        self.canvas.resetCachedContent()
        self.rebuild()
        self.commit()
        self.refresh_pages()
        self.saved_lbl.setText(f"Paleta «{pal.get('name', '')}» aplicada · Ctrl+Z para deshacer")

    def _brand_add_color(self):
        c = QColorDialog.getColor(QColor(T.ACCENT), self, "Color de la marca")
        if c.isValid():
            col = c.name(QColor.HexRgb).upper()
            if col not in self.brand["colors"]:
                self.brand["colors"].append(col)
                self._brand_save()

    def _brand_del_color(self):
        it = self.brand_cols.currentItem()
        if it:
            self.brand["colors"].remove(it.data(Qt.UserRole))
            self._brand_save()

    def _brand_add_logo(self):
        path, _ = QFileDialog.getOpenFileName(self, "Logo", self.folder, "Imágenes (*.png *.jpg *.jpeg *.svg *.tif)")
        if path and path not in self.brand["logos"]:
            self.brand["logos"].append(path)
            self._brand_save()

    def _brand_del_logo(self):
        it = self.brand_logos.currentItem()
        if it:
            self.brand["logos"].remove(it.data(Qt.UserRole))
            self._brand_save()

    def apply_brand(self):
        if not (self.brand.get("title_font") or self.brand.get("body_font")):
            QMessageBox.information(self, "Marca", "Elige primero las fuentes de la marca.")
            return
        import brand_core.kit as BK
        n = G.apply_brand(self.d, BK.active(self.cfg_dir) or self.brand)   # con la marca: queda su referencia
        G.ensure_pages(self.d)
        self.rebuild()
        self.commit()
        self.saved_lbl.setText(f"Fuentes de marca en {n} textos")

    def apply_color(self, col):
        """Doble clic en un color de la marca: al elemento seleccionado (texto, forma o vector) o al fondo."""
        sel = self.selected()
        if not sel:
            self.d["bg"] = col
            self.canvas.resetCachedContent()
            self.canvas.viewport().update()
            self.commit()
            return
        for e in sel:
            if e["type"] == "text":
                e["color"] = col
            elif e["type"] == "shape":
                e.pop("grad", None)
                e["fill" if e.get("shape") != "line" else "stroke"] = col
            elif e["type"] == "vector":
                for sp in e["paths"][-1:]:
                    G.set_path_fill(sp, col)
            self.items[e["id"]].update()
        self.commit()
        self.build_props()
