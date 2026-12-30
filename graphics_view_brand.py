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
from textos import claro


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

    def brand_reload(self):
        """Vuelve a leer la marca activa (otro entorno o BRAND STUDIO pueden haberla cambiado)."""
        import brand_core.kit as BK
        self.brand = BK.load(self.cfg_dir)
        if getattr(self, "brand_panel", None) is not None:
            self.brand_panel.refresh()

    def _brand_refresh(self):
        if getattr(self, "brand_panel", None) is not None:
            self.brand_panel.refresh()

    def _brand_save(self):
        import brand_core.kit as BK
        try:
            self.brand = BK.save(self.cfg_dir, self.brand)
        except (OSError, ValueError) as ex:
            QMessageBox.warning(self, "Marca", f"No se pudo guardar: {claro(ex)}")
        self._brand_refresh()

    def _brand_add_palette(self):
        """«Guardar los colores de este diseño como paleta»: escribe en la marca, así que solo donde se puede editar
        (con Brand Studio, o «Mi marca» sin él; D-325). Si no, lo dice y ofrece abrir donde se edita."""
        import brand_core.kit as BK
        import brand_core.panel as BPC
        import brand_panel as BPN
        bid = BK.active_id(self.cfg_dir)
        if bid and not BPC.can_edit(self.cfg_dir, bid, BPN.has_studio(self)):
            QMessageBox.information(self, "Marca", "Esta marca solo se usa aquí: se edita en Brand Studio. Sin él, "
                                    "se edita «Mi marca».")
            return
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

    def apply_palette(self, i):
        """La paleta `i` de la marca (y sus fuentes, si las hay) en todo el diseño."""
        import graphics_magic as M
        pals = self.brand.get("palettes", [])
        if i is None or i >= len(pals):
            self.saved_lbl.setText("Esta marca aún no tiene paletas guardadas")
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
