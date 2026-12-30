"""Estilo de la ventana de Graphics: colores (VC), QSS, iconos de herramientas y ayudas pequeñas de widgets.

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

# Distribución de VectorCraft (github.com/storytold/vectorcraft, MIT o Apache-2.0) con los colores de PhootFlow:
# negro azulado de la interfaz, herramienta activa en magenta, selección azul y guías inteligentes en magenta.
VC = dict(app=T.CHROME, panel=T.SURFACE, panel2=T.SURFACE_2, field=T.SURFACE_2, canvas=T.PASTEBOARD, border=T.LINE,
          text=T.TEXT, muted=T.MUTED, faint=T.FAINT, tool=T.SURFACE_4, tool_line=T.ACCENT,
          accent=T.ACCENT, accent_hi=T.ACCENT_HOVER, select="#4C82F7", guide="#E8489A")
ACCENT = QColor(VC["select"])
GUIDE = QColor(VC["guide"])

VC_QSS = f"""
QWidget {{ color: {VC['text']}; font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 9pt; }}
QWidget#vcRoot, QDialog {{ background: {VC['app']}; }}
QFrame#vcPanel, QWidget#vcPanel {{ background: {VC['panel']}; }}
QFrame#vcTools {{ background: {VC['panel']}; border-right: 1px solid {VC['border']}; }}
QFrame#vcRight {{ background: {VC['panel']}; border-left: 1px solid {VC['border']}; }}
QFrame#vcDocTab {{ background: {VC['app']}; border-bottom: 1px solid {VC['border']}; }}
QFrame#vcHint, QFrame#vcStatus {{ background: {VC['app']}; border-top: 1px solid {VC['border']}; }}
QLabel {{ background: transparent; }}
QLabel#vcDocName {{ font-weight: 600; color: {T.TEXT_STRONG}; }}
QLabel#vcSection {{ font-size: 10pt; color: {T.TEXT_STRONG}; padding-top: 8px; }}
QLabel#vcKind {{ color: {VC['muted']}; }}
QLabel#muted, QLabel#meta {{ color: {VC['muted']}; }}
QLabel#faint {{ color: {VC['faint']}; }}
QLabel#cardTitle {{ color: {VC['muted']}; font-size: 8pt; font-weight: 600; letter-spacing: 1px; }}
QMenuBar {{ background: {VC['app']}; color: {VC['text']}; padding: 2px 4px; font-size: 9.5pt; }}
QMenuBar::item {{ padding: 5px 9px; background: transparent; border-radius: 3px; }}
QMenuBar::item:selected {{ background: {VC['panel2']}; }}
QMenu {{ background: {VC['panel']}; border: 1px solid {VC['border']}; padding: 4px; }}
QMenu::item {{ padding: 5px 24px 5px 14px; border-radius: 3px; }}
QMenu::item:selected {{ background: {VC['panel2']}; color: {T.TEXT_STRONG}; }}
QMenu::item:disabled {{ color: {VC['faint']}; }}
QMenu::separator {{ height: 1px; background: {VC['border']}; margin: 4px 6px; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QFontComboBox {{
    background: {VC['field']}; border: 1px solid {VC['border']}; border-radius: 4px; padding: 4px 6px;
    selection-background-color: {VC['select']}; color: {VC['text']}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{
    border-color: {VC['select']}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {VC['panel']}; border: 1px solid {VC['border']};
    selection-background-color: {VC['panel2']}; }}
QPushButton {{ background: {VC['panel2']}; border: 1px solid {VC['border']}; border-radius: 4px; padding: 5px 10px;
    color: {VC['text']}; }}
QPushButton:hover {{ background: {T.SURFACE_3}; }}
QPushButton:checked {{ background: {VC['tool']}; border-color: {VC['tool_line']}; color: {T.TEXT_STRONG}; }}
QPushButton:disabled {{ color: {VC['faint']}; }}
QPushButton#primary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT_FILL}, stop:1 {T.VIOLET});
                       border: none; color: {T.WHITE}; font-weight: 600; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT_HOVER}, stop:1 {T.VIOLET}); }}
QPushButton#primary:disabled {{ background: {T.SURFACE_2}; color: {T.FAINT}; }}
QPushButton#ghost, QPushButton#flat {{ background: transparent; }}
QPushButton#ghost:hover, QPushButton#flat:hover {{ background: {VC['panel2']}; }}
QPushButton#vcTool {{ background: transparent; border: 1px solid transparent; border-radius: 5px; padding: 0; }}
QPushButton#vcTool:hover {{ background: {VC['panel2']}; }}
QPushButton#vcTool:checked {{ background: {VC['tool']}; border-color: {VC['tool_line']}; }}
QPushButton#vcIcon {{ background: transparent; border: none; border-radius: 4px; padding: 3px; }}
QPushButton#vcIcon:hover {{ background: {VC['panel2']}; }}
QPushButton#vcIcon:checked {{ background: {VC['tool']}; }}
QPushButton#vcQuick {{ background: {VC['panel2']}; border: none; border-radius: 4px; padding: 7px 6px; }}
QPushButton#vcQuick:hover {{ background: {T.SURFACE_3}; }}
QPushButton#seg {{ background: transparent; border: none; border-radius: 4px; padding: 4px 8px; }}
QPushButton#seg:checked {{ background: {VC['tool']}; }}
QPushButton#small {{ padding: 3px 8px; }}
QFrame#vcTask {{ background: {VC['panel']}; border: 1px solid {VC['border']}; border-radius: 7px; }}
QFrame#vcTask QPushButton {{ background: transparent; border: 1px solid {VC['border']}; border-radius: 5px;
    padding: 5px 10px; }}
QFrame#vcTask QPushButton:hover {{ background: {VC['panel2']}; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {VC['muted']}; padding: 6px 12px; border-radius: 5px;
    margin: 4px 2px; }}
QTabBar::tab:selected {{ background: {VC['panel2']}; color: {T.TEXT_STRONG}; font-weight: 600; }}
QTabBar::tab:hover {{ color: {VC['text']}; }}
QTabWidget#libTabs QTabBar::tab {{ padding: 4px 7px; margin: 2px 1px; font-weight: 400; }}
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ color: {VC['text']}; padding: 2px; border-radius: 4px; }}
QListWidget::item:selected {{ background: {VC['panel2']}; color: {T.TEXT_STRONG}; }}
QListWidget::item:hover {{ background: {T.SURFACE_3}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 9px; }}
QScrollBar::handle:vertical {{ background: {T.EDGE_HOVER}; border-radius: 4px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 9px; }}
QScrollBar::handle:horizontal {{ background: {T.EDGE_HOVER}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QSlider::groove:horizontal {{ height: 3px; background: {T.EDGE}; border-radius: 1px; }}
QSlider::handle:horizontal {{ background: {T.TEXT_STRONG}; width: 11px; height: 11px; margin: -4px 0; border-radius: 5px; }}
QCheckBox {{ spacing: 7px; background: transparent; }}
QCheckBox::indicator {{ width: 13px; height: 13px; border-radius: 3px; border: 1px solid {T.EDGE_HOVER};
    background: {VC['field']}; }}
QCheckBox::indicator:checked {{ background: {VC['select']}; border-color: {VC['select']}; }}
QToolTip {{ background: {VC['panel2']}; color: {T.TEXT_STRONG}; border: 1px solid {VC['border']}; padding: 4px 6px; }}
"""

# barra superior con el degradado de PhootFlow, barra lateral de iconos, panel desplegable y tira de páginas
CANVA_QSS = f"""
QFrame#gTop {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #5a0b45, stop:0.5 #35157a,
    stop:1 #13204d); }}
QFrame#gTop QLabel {{ color: rgba(255,255,255,0.78); }}
QFrame#gTop QToolButton, QFrame#gTop QPushButton#gTopBtn {{ background: transparent; border: none; color: white;
    font-weight: 600; font-size: 9.5pt; padding: 6px 10px; border-radius: 6px; }}
QFrame#gTop QToolButton:hover, QFrame#gTop QPushButton#gTopBtn:hover {{ background: rgba(255,255,255,0.14); }}
QFrame#gTop QToolButton:disabled, QFrame#gTop QPushButton#gTopBtn:disabled {{ color: rgba(255,255,255,0.35); }}
QFrame#gTop QToolButton::menu-indicator {{ image: none; }}
QLineEdit#gTopName {{ background: transparent; border: 1px solid transparent; border-radius: 6px; color: white;
    font-weight: 600; font-size: 10pt; padding: 4px 8px; }}
QLineEdit#gTopName:hover {{ border-color: rgba(255,255,255,0.35); }}
QLineEdit#gTopName:focus {{ background: rgba(0,0,0,0.25); border-color: white; }}
QPushButton#gExport {{ background: white; color: #13204d; border: none; border-radius: 6px; font-weight: 700;
    padding: 7px 16px; }}
QPushButton#gExport:hover {{ background: #F1E9FF; }}
QFrame#gRail {{ background: {VC['app']}; border-right: 1px solid {VC['border']}; }}
QToolButton#gRailBtn {{ background: transparent; border: none; border-radius: 8px; color: {VC['muted']};
    padding: 6px 1px; font-size: 7.5pt; }}
QToolButton#gRailBtn:hover {{ color: {VC['text']}; background: {VC['panel2']}; }}
QToolButton#gRailBtn:checked {{ color: {T.TEXT_STRONG}; background: {VC['tool']}; }}
QFrame#gFlyout {{ background: {VC['panel']}; border-right: 1px solid {VC['border']}; }}
QFrame#gPagebar {{ background: {VC['canvas']}; }}
QPushButton#gAddPage {{ background: transparent; border: 1px solid {T.EDGE_HOVER}; border-radius: 6px; padding: 7px;
    font-weight: 600; }}
QPushButton#gAddPage:hover {{ background: {VC['panel2']}; }}
QPushButton#gTextBtn {{ background: {VC['panel2']}; border: 1px solid {VC['border']}; border-radius: 6px;
    text-align: left; padding: 10px 12px; }}
QPushButton#gTextBtn:hover {{ background: {T.SURFACE_3}; }}
"""


@T.picture
def vc_icon(name: str, size: int = 22, color: str = "") -> QIcon:
    """Iconos de línea dibujados (estilo VectorCraft), sin archivos ni fuentes de iconos."""
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size * 2 / 24, size * 2 / 24)
    col = QColor(color or T.ICON)
    pen = QPen(col, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    if name in ("select", "direct"):
        path.moveTo(6, 3)
        path.lineTo(6, 19)
        path.lineTo(10, 15)
        path.lineTo(13, 21)
        path.lineTo(15.5, 20)
        path.lineTo(12.5, 14)
        path.lineTo(18, 14)
        path.closeSubpath()
        if name == "select":
            p.setBrush(col)
        p.drawPath(path)
    elif name == "pen":
        path.moveTo(12, 3)
        path.lineTo(18, 13)
        path.lineTo(14, 20)
        path.lineTo(10, 20)
        path.lineTo(6, 13)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(12, 3), QPointF(12, 12))
        p.drawEllipse(QPointF(12, 13.5), 1.4, 1.4)
    elif name == "text":
        p.drawLine(QPointF(5, 5), QPointF(19, 5))
        p.drawLine(QPointF(12, 5), QPointF(12, 20))
        p.drawLine(QPointF(9, 20), QPointF(15, 20))
    elif name == "rect":
        p.drawRoundedRect(QRectF(4, 5, 16, 14), 1.5, 1.5)
    elif name == "ellipse":
        p.drawEllipse(QRectF(4, 5, 16, 14))
    elif name == "hand":
        path.moveTo(8, 20)
        path.cubicTo(5, 16, 4, 13, 6, 12)
        path.lineTo(8, 14)
        path.lineTo(8, 5)
        path.cubicTo(8, 3.5, 10.5, 3.5, 10.5, 5)
        path.lineTo(10.5, 11)
        path.lineTo(10.5, 4)
        path.cubicTo(10.5, 2.5, 13, 2.5, 13, 4)
        path.lineTo(13, 11)
        path.lineTo(13, 5)
        path.cubicTo(13, 3.5, 15.5, 3.5, 15.5, 5)
        path.lineTo(15.5, 11.5)
        path.lineTo(15.5, 7.5)
        path.cubicTo(15.5, 6, 18, 6, 18, 7.5)
        path.lineTo(18, 15)
        path.cubicTo(18, 18, 16, 20, 14, 20)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "zoom":
        p.drawEllipse(QPointF(10, 10), 6, 6)
        p.drawLine(QPointF(14.5, 14.5), QPointF(20, 20))
    elif name.startswith("al_"):
        k = name[3:]
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        if k in ("left", "hcenter", "right"):
            x = {"left": 5.0, "hcenter": 12.0, "right": 19.0}[k]
            for y, w in ((7, 10), (14, 6)):
                x0 = x if k == "left" else (x - w if k == "right" else x - w / 2)
                p.drawRoundedRect(QRectF(x0, y - 2, w, 4), 1, 1)
            p.setPen(pen)
            p.drawLine(QPointF(x, 3), QPointF(x, 21))
        else:
            y = {"top": 5.0, "vcenter": 12.0, "bottom": 19.0}[k]
            for x, h in ((7, 10), (14, 6)):
                y0 = y if k == "top" else (y - h if k == "bottom" else y - h / 2)
                p.drawRoundedRect(QRectF(x - 2, y0, 4, h), 1, 1)
            p.setPen(pen)
            p.drawLine(QPointF(3, y), QPointF(21, y))
    p.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


TOOL_HINTS = {
    "select": "<b>Clic</b> en un objeto para seleccionarlo  |  <b>Mayús+clic</b> para añadir a la selección  |  "
              "<b>Arrastrar</b> para mover · asas para escalar y girar",
    "direct": "<b>Clic</b> en un nodo o manecilla para moverlo  |  <b>Doble clic</b> en un nodo: esquina ↔ curva  |  "
              "<b>Alt</b> al mover una manecilla: romperla",
    "pen": "<b>Clic</b> para una esquina  |  <b>Arrastrar</b> para una curva  |  <b>Clic en el primer punto</b> cierra  |"
           "  <b>Intro</b> o <b>Esc</b> termina",
    "text": "<b>Clic</b> en el lienzo para escribir un texto nuevo",
    "rect": "<b>Arrastrar</b> para dibujar un rectángulo  |  <b>Mayús</b>: cuadrado",
    "ellipse": "<b>Arrastrar</b> para dibujar una elipse  |  <b>Mayús</b>: círculo",
    "hand": "<b>Arrastrar</b> para desplazar la vista  |  también <b>espacio + arrastrar</b> o botón central",
    "zoom": "<b>Clic</b> para acercar  |  <b>Alt+clic</b> para alejar  |  <b>Ctrl+rueda</b> en cualquier herramienta",
}
# parejas de fuentes del panel Texto (solo fuentes de Windows: funcionan sin conexión)
TEXT_PAIRS = [("Elegante", "Georgia", "Segoe UI", "Ana & Pablo\nSábado 12 de septiembre"),
              ("Moderna", "Segoe UI Black", "Segoe UI", "GRAN FINAL\nDomingo a las 18:00 · Pabellón"),
              ("Clásica", "Palatino Linotype", "Garamond", "Primera Comunión\nLucía · 10 de mayo"),
              ("Divertida", "Comic Sans MS", "Verdana", "¡Feliz cumple!\nTe esperamos a las 17:00"),
              ("Editorial", "Bahnschrift", "Cambria", "Momentos\nFotografía de eventos"),
              ("Manuscrita", "Segoe Script", "Segoe UI Light", "Gracias\npor acompañarnos")]
TOOL_NAMES = {"select": "Selección", "direct": "Selección directa", "pen": "Pluma", "text": "Texto",
              "rect": "Rectángulo", "ellipse": "Elipse", "hand": "Mano", "zoom": "Zoom"}
TOOLS = [("select", "➤", "Selección (V): mover, escalar y girar"),
         ("direct", "◇", "Selección directa (A): editar nodos y manecillas de un trazado. Doble clic en un nodo: "
                         "esquina ↔ curva"),
         ("pen", "✒", "Pluma (P): clic = esquina, arrastrar = curva; clic en el primer punto cierra; "
                      "Intro o Esc termina"),
         ("text", "T", "Texto (T): clic en el lienzo"),
         ("rect", "▭", "Rectángulo (M): arrastrar"),
         ("ellipse", "◯", "Elipse (L): arrastrar"),
         ("hand", "✋", "Mano (H o espacio): desplazar"),
         ("zoom", "⌕", "Zoom (Z): clic acerca, Alt+clic aleja")]


def _btn(text, kind="", tip="", cb=None):
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if cb:
        b.clicked.connect(cb)
    return b


def _swatch_icon(col: str, size=16) -> QIcon:
    """Una muestra de color. El color va como número: es del diseño y no cambia con el aspecto; solo su borde."""
    return _swatch(None if len(col) == 9 and col.endswith("00") else G.qcolor(col).rgba(), size)


@T.picture
def _swatch(rgba: int | None, size: int) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    if rgba is None:
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.drawRect(0, 0, size - 1, size - 1)
        p.setPen(QPen(QColor(T.DANGER), 2))
        p.drawLine(1, size - 2, size - 2, 1)
    else:
        p.fillRect(0, 0, size, size, QColor.fromRgba(rgba))
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.drawRect(0, 0, size - 1, size - 1)
    p.end()
    return QIcon(pm)


def _qimage(a: np.ndarray) -> QImage:
    a = np.ascontiguousarray(a)
    h, w = a.shape[:2]
    ch = a.shape[2] if a.ndim == 3 else 1
    fmt = QImage.Format_RGBA8888 if ch == 4 else QImage.Format_RGB888
    return QImage(a.data, w, h, ch * w, fmt).copy()


def _checker(w, h, s=10) -> QPixmap:
    pm = QPixmap(max(1, w), max(1, h))
    pm.fill(QColor("#cfcfcf"))
    p = QPainter(pm)
    for y in range(0, h, s):
        for x in range((y // s % 2) * s, w, 2 * s):
            p.fillRect(x, y, s, s, QColor("#f2f2f2"))
    p.end()
    return pm
