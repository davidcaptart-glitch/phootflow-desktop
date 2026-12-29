"""Lienzo de Graphics: ElementItem (un elemento con asas, nodos y recorte) y Canvas (QGraphicsView con páginas, imán, zoom y arrastrar).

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
    ACCENT,
    GUIDE,
    VC,
)
from textos import coma

# ------------------------------------------------------------------ elemento en el lienzo

MAX_NODES = 600
HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")


class ElementItem(QGraphicsItem):
    H = 8  # tamaño de las asas en píxeles de pantalla

    def __init__(self, canvas: "Canvas", el: dict):
        super().__init__()
        self.cv = canvas
        self.el = el
        self.mode = None
        self.handle = None
        self.node = None
        self.setFlags(QGraphicsItem.ItemIsSelectable | QGraphicsItem.ItemIsMovable |
                      QGraphicsItem.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self.sync()

    # ---------------------------------------------------------- geometría
    def sync(self):
        self.prepareGeometryChange()
        e = self.el
        self.setTransformOriginPoint(e["w"] / 2, e["h"] / 2)
        self.setRotation(e.get("rot", 0.0))
        self.setPos(e["x"], e["y"])
        self.setFlag(QGraphicsItem.ItemIsMovable, not e.get("locked") and not e.get("guide"))
        if e.get("guide"):   # guía de un espacio (plantilla de SIGNAGE): se ve, no se toca, el clic pasa a lo de debajo
            self.setFlag(QGraphicsItem.ItemIsSelectable, False)
            self.setAcceptedMouseButtons(Qt.NoButton)
            self.setAcceptHoverEvents(False)
        self.setVisible(not e.get("hidden"))
        self.update()

    def _s(self):
        return max(1e-3, self.cv.transform().m11())

    def boundingRect(self):
        m = (self.H * 2 + 34) / self._s()
        if self.el["type"] == "text" and G._textfx_active(self.el):
            m += TFX.margin(self.el)   # sombras, resplandor y fondos salen de la caja
        r = QRectF(-m, -m, self.el["w"] + 2 * m, self.el["h"] + 2 * m)
        if self.cv.cropping is self.el:
            r = r.united(self.crop_full_rect())
        return r

    # ---------------------------------------------------------- recortar en el lienzo (doble clic en una foto)
    def crop_geometry(self):
        """(ancho, alto de la foto, caja visible en píxeles de la foto, escala foto → elemento)."""
        iw, ih = self.cv.cache.full_size(self.el["path"])
        iw, ih = max(1, iw), max(1, ih)
        x, y, cw, ch = G.cover_box(iw, ih, self.el["w"], self.el["h"], self.el.get("zoom", 1.0),
                                   self.el.get("fx", 0.5), self.el.get("fy", 0.5))
        return iw, ih, (x, y, cw, ch), self.el["w"] / max(cw, 1e-6)

    def crop_full_rect(self) -> QRectF:
        iw, ih, (x, y, _, _), k = self.crop_geometry()
        return QRectF(-x * k, -y * k, iw * k, ih * k)

    def _paint_crop(self, p, s):
        """La foto entera, apagada, alrededor del marco mientras se recorta."""
        img = self.cv.cache.nearest(self.el["path"], bool(self.el.get("bw")), self.el.get("look", ""))
        r = self.crop_full_rect()
        p.save()
        p.setOpacity(0.35)
        if img is not None:
            if self.el.get("flip_x") or self.el.get("flip_y"):
                img = img.mirrored(bool(self.el.get("flip_x")), bool(self.el.get("flip_y")))
            p.drawImage(r, img)
        else:
            p.fillRect(r, QColor(120, 120, 130))
        p.setOpacity(1.0)
        p.setPen(QPen(QColor("white"), 1.5 / s, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r)
        p.restore()

    def shape(self):
        # Las piezas se UNEN: sumadas con addEllipse sobre addRect, la regla par-impar dejaba un agujero justo
        # donde la asa pisa la caja (el centro de cada asa) y el clic caía al lienzo: no se podía escalar.
        p = QPainterPath()
        t = 5 / self._s()
        p.addRect(QRectF(-t, -t, self.el["w"] + 2 * t, self.el["h"] + 2 * t))
        if self.isSelected():
            r = (self.H + 3) / self._s()
            for pt in self.handles().values():
                q = QPainterPath()
                q.addEllipse(pt, r * 1.5, r * 1.5)
                p = p.united(q)
        if self.cv.tool == "direct" and self.el["type"] == "vector" and self.isSelected():
            q = QPainterPath()
            q.addRect(self.boundingRect())
            p = p.united(q)
        return p

    def handles(self) -> dict:
        w, h = self.el["w"], self.el["h"]
        pts = {"nw": (0, 0), "n": (w / 2, 0), "ne": (w, 0), "e": (w, h / 2), "se": (w, h), "s": (w / 2, h),
               "sw": (0, h), "w": (0, h / 2)}
        if self.el["type"] == "text":
            pts = {k: v for k, v in pts.items() if k not in ("n", "s")}
        if self.el.get("shape") == "line":
            pts = {k: v for k, v in pts.items() if k in ("e", "w")}
        out = {k: QPointF(*v) for k, v in pts.items()}
        out["rot"] = QPointF(w / 2, -28 / self._s())
        return out

    def handle_at(self, pos: QPointF):
        if not self.isSelected() or len(self.cv.scene().selectedItems()) != 1 or self.el.get("locked"):
            return None
        r = (self.H + 3) / self._s()
        for k, pt in self.handles().items():
            if (pt - pos).manhattanLength() <= r * 1.5:
                return k
        return None

    # ---------------------------------------------------------- nodos (selección directa)
    def _vb(self):
        vw, vh = self.el.get("viewbox", [1, 1])
        return self.el["w"] / max(vw, 1e-6), self.el["h"] / max(vh, 1e-6)

    def node_list(self):
        out = []
        if sum(sp["d"].count(" C ") + sp["d"].count(" L ") for sp in self.el.get("paths", [])) > MAX_NODES:
            return out  # vectorizados con miles de nodos: se recolorean y escalan, no se editan nodo a nodo
        for pi, sp in enumerate(self.el.get("paths", [])):
            if len(sp["d"]) > 60000:
                continue  # vectorizados enormes: no se editan nodo a nodo
            for si, sub in enumerate(G.d_to_nodes(sp["d"])):
                for ni, nd in enumerate(sub["nodes"]):
                    out.append((pi, si, ni, nd))
        return out

    def node_at(self, pos: QPointF):
        sx, sy = self._vb()
        r = (self.H + 2) / self._s()
        best = None
        for pi, si, ni, nd in self.node_list():
            for k in ("i", "o", "p"):
                if k != "p" and nd[k] == nd["p"]:
                    continue
                q = QPointF(nd[k][0] * sx, nd[k][1] * sy)
                dd = (q - pos).manhattanLength()
                if dd <= r and (best is None or dd < best[0] or k == "p"):
                    best = (dd, (pi, si, ni, k))
        return best[1] if best else None

    # ---------------------------------------------------------- pintar
    def paint(self, p: QPainter, opt, widget=None):
        s = self._s()
        if self.cv.cropping is self.el:
            self._paint_crop(p, s)
        ed = self.cv.editing
        if ed is None or ed.el is not self.el:   # mientras se escribe en él, lo pinta el editor
            G.paint_element(p, self.el, self.cv.cache, editing=True, img_px=s * 1.5, max_img=2000, wait=False)
        sel = self.isSelected()
        if self.cv.hover is self and not sel:
            p.setPen(QPen(ACCENT, 1.5 / s))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(0, 0, self.el["w"], self.el["h"]))
        if not sel:
            return
        pen = QPen(ACCENT, 1.5 / s)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(0, 0, self.el["w"], self.el["h"]))
        if self.cv.tool == "direct" and self.el["type"] == "vector":
            self._paint_nodes(p, s)
            return
        if len(self.cv.scene().selectedItems()) != 1 or self.el.get("locked"):
            return
        r = self.H / 2 / s
        hs = self.handles()
        p.drawLine(hs["n"] if "n" in hs else QPointF(self.el["w"] / 2, 0), hs["rot"])
        p.setPen(QPen(ACCENT, 1.2 / s))
        p.setBrush(QColor("white"))
        for k, pt in hs.items():
            if k == "rot":
                p.drawEllipse(pt, r * 1.2, r * 1.2)
            else:
                p.drawRect(QRectF(pt.x() - r, pt.y() - r, 2 * r, 2 * r))

    def _paint_nodes(self, p, s):
        sx, sy = self._vb()
        r = 4 / s
        for pi, si, ni, nd in self.node_list():
            P = QPointF(nd["p"][0] * sx, nd["p"][1] * sy)
            for k in ("i", "o"):
                if nd[k] != nd["p"]:
                    Q = QPointF(nd[k][0] * sx, nd[k][1] * sy)
                    p.setPen(QPen(ACCENT, 1 / s))
                    p.drawLine(P, Q)
                    p.setBrush(ACCENT)
                    p.drawEllipse(Q, r * 0.8, r * 0.8)
            sel = self.node and self.node[:3] == (pi, si, ni)
            p.setBrush(ACCENT if sel else QColor("white"))
            p.setPen(QPen(ACCENT, 1.2 / s))
            p.drawRect(QRectF(P.x() - r, P.y() - r, 2 * r, 2 * r))

    # ---------------------------------------------------------- ratón
    def hoverEnterEvent(self, e):
        self.cv.hover = self
        self.update()

    def hoverLeaveEvent(self, e):
        if self.cv.hover is self:
            self.cv.hover = None
        self.unsetCursor()
        self.update()

    CURSORS = {"n": Qt.SizeVerCursor, "s": Qt.SizeVerCursor, "e": Qt.SizeHorCursor, "w": Qt.SizeHorCursor,
               "nw": Qt.SizeFDiagCursor, "se": Qt.SizeFDiagCursor, "ne": Qt.SizeBDiagCursor,
               "sw": Qt.SizeBDiagCursor}
    ORDER = ["n", "ne", "e", "se", "s", "sw", "w", "nw"]

    def hoverMoveEvent(self, e):
        h = self.handle_at(e.pos()) if self.cv.tool == "select" else None
        if h == "rot":
            self.setCursor(Qt.CrossCursor)
        elif h:
            step = int(round(self.el.get("rot", 0.0) / 45.0))   # el cursor gira con el elemento
            self.setCursor(self.CURSORS[self.ORDER[(self.ORDER.index(h) + step) % 8]])
        else:
            self.unsetCursor()

    def mousePressEvent(self, e):
        if self.cv.tool in ("pen", "text", "rect", "ellipse", "hand"):
            e.ignore()
            return
        if e.button() != Qt.LeftButton:
            return super().mousePressEvent(e)
        if not self.isSelected() and self.cv.handle_owner(e.scenePos()) is not None:
            e.ignore()   # la asa del seleccionado queda debajo de este elemento: el clic es para ella
            return
        if self.cv.cropping is self.el:   # recortando: arrastrar mueve la foto dentro del marco
            self.mode = "crop"
            self.start_el = copy.deepcopy(self.el)
            self.start_pos = e.pos()
            return
        if self.cv.tool == "direct" and self.el["type"] == "vector" and not self.el.get("locked"):
            if not self.isSelected():
                self.scene().clearSelection()
                self.setSelected(True)
            n = self.node_at(e.pos())
            if n:
                self.mode, self.node = "node", n
                self.start_el = copy.deepcopy(self.el)
                self.start_pos = e.pos()
                self.update()
                return
        h = self.handle_at(e.pos())
        if h:
            self.mode = "rotate" if h == "rot" else "resize"
            self.handle = h
            self.start_tf = self.sceneTransform()
            self.start_el = copy.deepcopy(self.el)
            self.cv.snap_cache = G.snap_lines(self.cv.d, [x for x in self.cv.d["elements"]
                                                          if x["id"] != self.el["id"]])
            return
        if e.modifiers() & Qt.AltModifier and not self.el.get("locked"):
            if not self.isSelected():
                self.scene().clearSelection()
                self.setSelected(True)
            self.cv.owner.dup_behind()   # Alt+arrastrar: deja una copia donde estaba (como en Canva)
        self.cv.begin_move(self)
        if self.cv.owner.right_tabs.currentIndex() != 0:  # como VectorCraft: al pinchar un objeto, sus propiedades
            self.cv.owner.right_tabs.setCurrentIndex(0)
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.mode == "resize":
            self._resize(e.scenePos(), bool(e.modifiers() & Qt.ShiftModifier))
        elif self.mode == "rotate":
            c = self.start_tf.map(QPointF(self.start_el["w"] / 2, self.start_el["h"] / 2))
            q = e.scenePos()
            ang = math.degrees(math.atan2(q.y() - c.y(), q.x() - c.x())) + 90
            if e.modifiers() & Qt.ShiftModifier:
                ang = round(ang / 15) * 15
            elif abs(ang - round(ang / 45) * 45) < 3:
                ang = round(ang / 45) * 45
            self.el["rot"] = ((ang + 180) % 360) - 180
            self.sync()
            self.cv.owner.live_geometry()
        elif self.mode == "node":
            self._move_node(e.pos(), bool(e.modifiers() & Qt.AltModifier))
        elif self.mode == "crop":
            self._drag_crop(e.pos())
        else:
            super().mouseMoveEvent(e)

    def _drag_crop(self, pos):
        e0 = self.start_el
        iw, ih = self.cv.cache.full_size(e0["path"])
        x, y, cw, ch = G.cover_box(max(1, iw), max(1, ih), e0["w"], e0["h"], e0.get("zoom", 1.0),
                                   e0.get("fx", 0.5), e0.get("fy", 0.5))
        k = e0["w"] / max(cw, 1e-6)
        dx, dy = (pos.x() - self.start_pos.x()) / k, (pos.y() - self.start_pos.y()) / k
        if e0.get("flip_x"):   # la foto se ve volteada: arrastrar a la derecha la mueve a la derecha
            dx = -dx
        if e0.get("flip_y"):
            dy = -dy
        if iw - cw > 0.5:
            self.el["fx"] = min(1.0, max(0.0, (x - dx) / (iw - cw)))
        if ih - ch > 0.5:
            self.el["fy"] = min(1.0, max(0.0, (y - dy) / (ih - ch)))
        self.prepareGeometryChange()
        self.update()

    def mouseReleaseEvent(self, e):
        was = self.mode
        self.mode = None
        if was == "crop":
            self.cv.owner.commit(coalesce=f"{self.el['id']}:crop")
            return
        if was == "node":
            self.normalize()
        super().mouseReleaseEvent(e)
        self.cv.guides = ([], [])
        self.cv.viewport().update()
        self.cv.owner.after_interaction()

    def mouseDoubleClickEvent(self, e):
        if self.el.get("link") and self.cv.tool == "select" and hasattr(self.cv.owner, "edit_in_vector"):
            self.cv.owner.edit_in_vector(self.el)   # dibujo de VECTOR enlazado: se edita allí, con vuelta
            return
        if self.cv.tool == "direct" and self.el["type"] == "vector":
            n = self.node_at(e.pos())
            if n:
                self._toggle_node(n)
                return
        if self.el["type"] == "text":
            if abs(float(self.el.get("curve", 0.0))) >= 1 or self.el.get("locked"):
                self.cv.owner.focus_text()   # el texto en arco se escribe en el panel
            else:
                self.cv.owner.edit_text(self.el, at=e.pos())
            return
        if self.el["type"] == "vector" and self.cv.tool == "select":
            self.cv.owner.set_tool("direct")
            return
        ch = self.el.get("champ") or {}
        if self.el["type"] == "image" and ch.get("role") == "team" and ch.get("src") and ch.get("mask") and \
                not self.el.get("locked") and hasattr(self.cv.owner, "retouch_team"):
            self.cv.owner.retouch_team(self.el)    # el equipo del cartel: el pincel («Recortar» sigue en la barra)
            return
        if self.el["type"] == "image" and self.el.get("path") and not self.el.get("locked"):
            self.cv.owner.start_crop(self.el)
            return
        super().mouseDoubleClickEvent(e)

    def itemChange(self, change, value):
        # imán: la caja de TODA la selección se pega a las guías; cada elemento recibe la misma corrección
        if change == QGraphicsItem.ItemPositionChange and self.mode is None and self.cv.snap_on \
                and self.cv.moving is not None and self.isSelected():
            st = self.cv.move_state()
            if self.el["id"] in st["start"]:
                x0, y0 = st["start"][self.el["id"]]
                ox, oy = value.x() - x0, value.y() - y0
                ux0, uy0, ux1, uy1 = st["union"]
                tol = 6 / self._s()
                dx, dy, gx, gy = G.snap((ux0 + ox, uy0 + oy, ux1 + ox, uy1 + oy), *self.cv.snap_cache, tol)
                self.cv.guides = (gx, gy)
                self.cv.viewport().update()
                return QPointF(value.x() + dx, value.y() + dy)
        return super().itemChange(change, value)

    # ---------------------------------------------------------- escalar
    def _resize(self, sp: QPointF, shift: bool):
        e0, h = self.start_el, self.handle
        inv, _ = self.start_tf.inverted()
        q = inv.map(sp)
        W0, H0 = e0["w"], e0["h"]
        x0, y0, x1, y1 = 0.0, 0.0, W0, H0
        if "w" in h:
            x0 = min(q.x(), W0 - 4)
        if "e" in h:
            x1 = max(q.x(), 4)
        if "n" in h:
            y0 = min(q.y(), H0 - 4)
        if "s" in h:
            y1 = max(q.y(), 4)
        corner = len(h) == 2
        keep = corner and ((e0["type"] in ("image", "vector", "text")) != shift)
        nw, nh = x1 - x0, y1 - y0
        if keep:
            k = max(nw / W0, nh / H0)
            nw, nh = W0 * k, H0 * k
            if "w" in h:
                x0 = W0 - nw
            else:
                x1 = nw
            if "n" in h:
                y0 = H0 - nh
            else:
                y1 = nh
        el = self.el
        if e0["type"] == "text":
            if corner:
                k = nw / W0
                el["size"] = round(e0["size"] * k, 2)
                if e0.get("fit_h"):  # escalar también el hueco del autoajuste
                    el["fit_h"] = e0["fit_h"] * k
                    el["size_max"] = e0.get("size_max", e0["size"]) * k
            el["w"] = nw
            nh = G.fit_text(el)["h"]
            if "n" in h:
                y0 = y1 - nh
            else:
                y1 = y0 + nh
        if e0["type"] == "shape" and e0.get("shape") == "line":
            nh = H0
            y0, y1 = 0.0, H0
        c = self.start_tf.map(QPointF((x0 + x1) / 2, (y0 + y1) / 2))
        el["w"], el["h"] = nw, nh
        el["x"], el["y"] = c.x() - nw / 2, c.y() - nh / 2
        if self.cv.snap_on and abs(e0.get("rot", 0.0)) < 0.01 and not keep and e0["type"] != "text":
            self._snap_resize(h)
        self.sync()
        self.cv.owner.live_geometry()

    def _snap_resize(self, h: str):
        """Imán al escalar: el borde que se arrastra se pega a la guía más cercana."""
        el = self.el
        xs, ys = self.cv.snap_cache
        tol = 6 / self._s()
        gx, gy = [], []

        def near(v, cands):
            best = min(cands, key=lambda c: abs(c - v), default=None)
            return best if best is not None and abs(best - v) <= tol else None
        if "e" in h and (c := near(el["x"] + el["w"], xs)) is not None and c - el["x"] > 4:
            el["w"] = c - el["x"]
            gx.append(c)
        if "w" in h and (c := near(el["x"], xs)) is not None and el["x"] + el["w"] - c > 4:
            el["w"] += el["x"] - c
            el["x"] = c
            gx.append(c)
        if "s" in h and (c := near(el["y"] + el["h"], ys)) is not None and c - el["y"] > 4:
            el["h"] = c - el["y"]
            gy.append(c)
        if "n" in h and (c := near(el["y"], ys)) is not None and el["y"] + el["h"] - c > 4:
            el["h"] += el["y"] - c
            el["y"] = c
            gy.append(c)
        self.cv.guides = (gx, gy)
        self.cv.viewport().update()

    # ---------------------------------------------------------- nodos
    def _move_node(self, pos: QPointF, alt: bool):
        pi, si, ni, k = self.node
        sx, sy = self._vb()
        subs = G.d_to_nodes(self.start_el["paths"][pi]["d"])
        nd = subs[si]["nodes"][ni]
        dx, dy = (pos.x() - self.start_pos.x()) / sx, (pos.y() - self.start_pos.y()) / sy
        if k == "p":
            for kk in "pio":
                nd[kk] = [nd[kk][0] + dx, nd[kk][1] + dy]
        else:
            other = "o" if k == "i" else "i"
            px, py = nd["p"]
            sym = nd[other] != nd["p"] and abs((nd[k][0] - px) + (nd[other][0] - px)) < 0.5 and \
                abs((nd[k][1] - py) + (nd[other][1] - py)) < 0.5
            nd[k] = [nd[k][0] + dx, nd[k][1] + dy]
            if sym and not alt:
                nd[other] = [2 * px - nd[k][0], 2 * py - nd[k][1]]
        self.prepareGeometryChange()
        self.el["paths"][pi]["d"] = G.nodes_to_d(subs)
        self.update()

    def _toggle_node(self, n):
        pi, si, ni, _ = n
        subs = G.d_to_nodes(self.el["paths"][pi]["d"])
        ns = subs[si]["nodes"]
        nd = ns[ni]
        if nd["i"] != nd["p"] or nd["o"] != nd["p"]:
            nd["i"], nd["o"] = list(nd["p"]), list(nd["p"])
        else:
            prev = ns[ni - 1]["p"] if (ni > 0 or subs[si]["closed"]) else nd["p"]
            nxt = ns[(ni + 1) % len(ns)]["p"] if (ni < len(ns) - 1 or subs[si]["closed"]) else nd["p"]
            tx, ty = (nxt[0] - prev[0]) / 6, (nxt[1] - prev[1]) / 6
            nd["i"] = [nd["p"][0] - tx, nd["p"][1] - ty]
            nd["o"] = [nd["p"][0] + tx, nd["p"][1] + ty]
        self.prepareGeometryChange()
        self.el["paths"][pi]["d"] = G.nodes_to_d(subs)
        self.normalize()
        self.cv.owner.after_interaction()

    def normalize(self):
        """Tras mover nodos: la caja del elemento vuelve a ajustarse al dibujo."""
        el = self.el
        if abs(el.get("rot", 0.0)) > 0.01:
            return
        vw, vh = el["viewbox"]
        r = QRectF()
        for sp in el["paths"]:
            r = r.united(G.parse_path(sp["d"]).controlPointRect())
        if r.isEmpty() or (abs(r.x()) < 0.01 and abs(r.y()) < 0.01 and abs(r.width() - vw) < 0.01
                           and abs(r.height() - vh) < 0.01):
            return
        sx, sy = self._vb()
        for sp in el["paths"]:
            subs = G.d_to_nodes(sp["d"])
            for s in subs:
                for nd in s["nodes"]:
                    for kk in "pio":
                        nd[kk] = [nd[kk][0] - r.x(), nd[kk][1] - r.y()]
            sp["d"] = G.nodes_to_d(subs)
        el["x"] += r.x() * sx
        el["y"] += r.y() * sy
        el["w"], el["h"] = max(1.0, r.width() * sx), max(1.0, r.height() * sy)
        el["viewbox"] = [max(1e-3, r.width()), max(1e-3, r.height())]
        self.sync()


# ------------------------------------------------------------------ lienzo

class _Loader(QObject):
    ready = Signal()


class Canvas(QGraphicsView):
    def __init__(self, owner: "GraphicsView"):
        super().__init__()
        self.owner = owner
        self.cache = G.ImageCache()
        # las fotos se cargan en otro hilo; al llegar, se repinta (la señal pasa al hilo de la interfaz)
        self.loader = _Loader()
        self.loader.ready.connect(self._photo_ready)
        self.cache.notify = self.loader.ready.emit
        self.sc = QGraphicsScene(self)
        self.setScene(self.sc)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)   # abrir o plegar un panel no saca la página de la vista
        self.setAcceptDrops(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setMouseTracking(True)
        self.tool = "select"
        self.hover = None
        self.moving = None
        self.snap_on = True
        self.snap_cache = ([], [])
        self.guides = ([], [])
        self.pen_nodes: list[dict] = []
        self.pen_drag = False
        self.pen_mouse = None
        self.draw = None  # (elemento, punto inicial) mientras se dibuja un rectángulo o elipse
        self._move_state = None
        self.editing = None   # InlineTextEditor mientras se escribe en el lienzo
        self.cropping = None  # foto que se recorta en el lienzo (doble clic)
        self._pan = None
        self._space = False
        # las demás páginas, una debajo de otra como en Canva: la activa siempre en (0, 0) con sus elementos
        # vivos; las otras, imágenes en caché (se rehacen al cambiar de zoom o si cambia su contenido)
        self.page_cache: dict = {}
        self.switching = False
        self.page_timer = QTimer(self)
        self.page_timer.setSingleShot(True)
        self.page_timer.timeout.connect(self._page_in_view)

    def _photo_ready(self):
        self.page_cache.clear()
        self.viewport().update()

    @property
    def d(self):
        return self.owner.d

    def page(self) -> QRectF:
        return QRectF(0, 0, self.d["w"], self.d["h"])

    def set_page(self):
        m = max(self.d["w"], self.d["h"]) * 2
        n = len(self.d.get("pages") or [1])
        top, bottom = self.page_offset(0), self.page_offset(n - 1) + self.d["h"]
        self.sc.setSceneRect(QRectF(-m, top - m, self.d["w"] + 2 * m, bottom - top + 2 * m))

    # ---------------------------------------------------------- páginas seguidas
    def page_gap(self) -> float:
        return max(40.0, self.d["h"] * 0.06)

    def page_offset(self, j: int) -> float:
        """Y de la página `j` en la escena (la activa está en 0)."""
        return (j - self.d.get("page", 0)) * (self.d["h"] + self.page_gap())

    def page_rect(self, j: int) -> QRectF:
        return QRectF(0, self.page_offset(j), self.d["w"], self.d["h"])

    def page_at(self, sp: QPointF):
        for j in range(len(self.d.get("pages") or [1])):
            if self.page_rect(j).contains(sp):
                return j
        return None

    def _page_image(self, j: int):
        """Imagen de una página no activa a la escala del zoom (en escalones), con caché."""
        pg = self.d["pages"][j]
        z = self.transform().m11()
        s = min(2 ** round(math.log2(max(z, 1e-3))), 1600 / max(self.d["w"], self.d["h"]))
        hit = self.page_cache.get(j)
        if hit and hit[0] is pg["elements"] and hit[1] == pg["bg"] and hit[2] == s:
            return hit[3]
        w, h = max(1, round(self.d["w"] * s)), max(1, round(self.d["h"] * s))
        img = QImage(w, h, QImage.Format_RGB32)
        img.fill(G.qcolor(pg["bg"]))
        p = QPainter(img)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        p.scale(s, s)
        for el in pg["elements"]:   # como en la activa: los huecos vacíos se ven
            p.save()
            p.setTransform(G.element_transform(el), True)
            G.paint_element(p, el, self.cache, editing=True, img_px=s, max_img=2000, wait=False)
            p.restore()
        p.end()
        self.page_cache[j] = (pg["elements"], pg["bg"], s, img)
        return img

    def keep_view_switch(self, j: int):
        """Activa la página `j` sin que la vista salte (lo que se ve se queda donde estaba)."""
        if j == self.d.get("page", 0):
            return
        c = self.mapToScene(self.viewport().rect().center())
        oy = self.page_offset(j)
        self.owner.goto_page(j, recenter=False)
        self.switching = True
        self.centerOn(QPointF(c.x(), c.y() - oy))
        self.switching = False

    def _page_in_view(self):
        """Al desplazarse, la página que ocupa el centro de la vista pasa a ser la activa (como en Canva)."""
        if self.moving or self.draw or self._pan is not None or QApplication.mouseButtons() != Qt.NoButton \
                or len(self.d.get("pages") or []) < 2:
            return
        j = self.page_at(self.mapToScene(self.viewport().rect().center()))
        if j is not None and j != self.d.get("page", 0):
            self.keep_view_switch(j)

    def fit(self):
        r = self.page()
        m = max(r.width(), r.height()) * 0.06
        self.fitInView(r.adjusted(-m, -m, m, m), Qt.KeepAspectRatio)
        self.owner.zoom_changed()

    def set_zoom(self, z):
        self.resetTransform()
        self.scale(z, z)
        self.centerOn(self.page().center())
        self.owner.zoom_changed()

    # ---------------------------------------------------------- dibujo de fondo y guías
    def drawBackground(self, p, rect):
        p.fillRect(rect, QColor(VC["canvas"]))
        s = self.transform().m11()
        cur = self.d.get("page", 0)
        for j in range(len(self.d.get("pages") or [1])):
            pr = self.page_rect(j)
            if not pr.adjusted(0, 0, 8 / s, 8 / s).intersects(rect):
                continue
            p.fillRect(pr.translated(4 / s, 5 / s), QColor(0, 0, 0, 110))
            if j == cur:
                p.fillRect(pr, G.qcolor(self.d.get("bg", "#FFFFFF")))
                calco = getattr(self.owner, "calco", None)      # referencia de apoyo: debajo, fuera del diseño
                if calco and calco.get("page", 0) == cur:
                    import references_calco as RCA
                    RCA.paint(p, calco)
            else:
                p.drawImage(pr, self._page_image(j))

    def drawForeground(self, p, rect):
        pg = self.page()
        s = max(1e-3, self.transform().m11())
        n = len(self.d.get("pages", [])) or 1
        cur = self.d.get("page", 0)
        outside = QPainterPath()
        outside.addRect(rect.united(pg.adjusted(-10, -10, 10, 10)))
        inner = QPainterPath()
        for j in range(n):
            inner.addRect(self.page_rect(j))
        bgc = QColor(VC["canvas"])
        bgc.setAlpha(215 if self.cropping is None else 90)   # recortando: que se vea la foto que sobra
        p.fillPath(outside.subtracted(inner), bgc)
        # nombre de cada página encima («01 - Nombre»); la activa, resaltada
        p.save()
        p.resetTransform()
        f = p.font()
        f.setPixelSize(12)
        p.setFont(f)
        for j in range(n):
            pr = self.page_rect(j)
            if not pr.adjusted(0, -40 / s, 0, 0).intersects(rect):
                continue
            tl = self.mapFromScene(pr.topLeft())
            p.setPen(QColor(T.TEXT_STRONG if j == cur and n > 1 else VC["muted"]))
            p.drawText(QPointF(tl.x(), tl.y() - 8),
                       f"{j + 1:02d} - {self.d.get('name', '')}" if j == 0 or n == 1 else f"{j + 1:02d}")
        p.restore()
        if self.d.get("unit") == "mm":
            b = G.mm_to_px(3.0, self.d.get("dpi", G.PRINT_DPI))
            pen = QPen(QColor(229, 72, 77, 170), 1 / s, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRect(pg.adjusted(-b, -b, b, b))
            p.setPen(QPen(QColor(46, 134, 171, 140), 1 / s, Qt.DotLine))
            p.drawRect(pg.adjusted(b, b, -b, -b))  # margen de seguridad
        grid = self.d.get("grid") or {}
        if grid.get("show", True):
            rx, ry = G.grid_lines(self.d)
            if rx or ry:
                p.setPen(QPen(QColor(62, 197, 255, 150), 1 / s))
                for x in rx:
                    p.drawLine(QPointF(pg.left() + x, pg.top()), QPointF(pg.left() + x, pg.bottom()))
                for y in ry:
                    p.drawLine(QPointF(pg.left(), pg.top() + y), QPointF(pg.right(), pg.top() + y))
        if self.moving is not None and self._move_state is not None:
            self._paint_distances(p, s)
        gx, gy = self.guides
        p.setPen(QPen(GUIDE, 1 / s))
        for x in gx:
            p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
        for y in gy:
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        if self.tool == "pen" and self.pen_nodes:
            self._paint_pen(p, s)

    def _paint_distances(self, p, s):
        """Mientras se arrastra: distancia a lo más cercano de cada lado (o al borde de la página), como Canva."""
        items = [i for i in self.sc.selectedItems() if isinstance(i, ElementItem)]
        if not items:
            return
        boxes = [G.bbox(dict(i.el, x=i.pos().x(), y=i.pos().y())) for i in items]
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        ids = {i.el["id"] for i in items}
        others = [G.bbox(e) for e in self.d["elements"] if e["id"] not in ids and not e.get("hidden")]
        W, H = self.d["w"], self.d["h"]
        left = max([b[2] for b in others if b[2] <= x0 and b[1] < y1 and b[3] > y0] + [0.0])
        right = min([b[0] for b in others if b[0] >= x1 and b[1] < y1 and b[3] > y0] + [W])
        top = max([b[3] for b in others if b[3] <= y0 and b[0] < x1 and b[2] > x0] + [0.0])
        bottom = min([b[1] for b in others if b[1] >= y1 and b[0] < x1 and b[2] > x0] + [H])
        cy, cx = (y0 + y1) / 2, (x0 + x1) / 2
        col = QColor("#FF3D8B")
        p.save()
        p.setPen(QPen(col, 1 / s))
        f = p.font()
        f.setPixelSize(max(1, round(11 / s)))
        f.setBold(True)
        p.setFont(f)
        segs = []
        if 0 < x0 - left < W:
            segs.append((QPointF(left, cy), QPointF(x0, cy), x0 - left))
        if 0 < right - x1 < W:
            segs.append((QPointF(x1, cy), QPointF(right, cy), right - x1))
        if 0 < y0 - top < H:
            segs.append((QPointF(cx, top), QPointF(cx, y0), y0 - top))
        if 0 < bottom - y1 < H:
            segs.append((QPointF(cx, y1), QPointF(cx, bottom), bottom - y1))
        for a, b, dist in segs:
            p.drawLine(a, b)
            v = self.owner._to_unit(dist)
            txt = f"{coma(v):.1f} mm" if self.owner._mm() else f"{v:.0f}"
            m = (a + b) / 2
            fm = p.fontMetrics()
            r = QRectF(m.x() - (fm.horizontalAdvance(txt) + 8 / s) / 2, m.y() - 9 / s,
                       fm.horizontalAdvance(txt) + 8 / s, 18 / s)
            p.fillRect(r, col)
            p.setPen(QColor("white"))
            p.drawText(r, Qt.AlignCenter, txt)
            p.setPen(QPen(col, 1 / s))
        p.restore()

    def _paint_pen(self, p, s):
        subs = [{"nodes": self.pen_nodes, "closed": False}]
        path = G.parse_path(G.nodes_to_d(subs))
        if self.pen_mouse is not None and not self.pen_drag:
            last = self.pen_nodes[-1]
            path.cubicTo(QPointF(*last["o"]), self.pen_mouse, self.pen_mouse)
        p.setPen(QPen(ACCENT, 1.5 / s))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        r = 4 / s
        for i, nd in enumerate(self.pen_nodes):
            P = QPointF(*nd["p"])
            for k in ("i", "o"):
                if nd[k] != nd["p"]:
                    p.drawLine(P, QPointF(*nd[k]))
                    p.drawEllipse(QPointF(*nd[k]), r * 0.7, r * 0.7)
            p.setBrush(ACCENT if i == 0 else QColor("white"))
            p.drawRect(QRectF(P.x() - r, P.y() - r, 2 * r, 2 * r))
            p.setBrush(Qt.NoBrush)

    def handle_owner(self, sp: QPointF):
        """El único elemento seleccionado, si `sp` (escena) cae en una de sus asas; si no, None."""
        sel = self.sc.selectedItems()
        if len(sel) == 1 and isinstance(sel[0], ElementItem) and self.tool == "select":
            it = sel[0]
            if it.handle_at(it.mapFromScene(sp)):
                return it
        return None

    # ---------------------------------------------------------- mover con imán
    def begin_move(self, item):
        self.moving = item
        self._move_state = None
        sel = {i.el["id"] for i in self.sc.selectedItems()} | {item.el["id"]}
        self.snap_cache = G.snap_lines(self.d, [e for e in self.d["elements"] if e["id"] not in sel])

    def move_state(self) -> dict:
        """Posiciones de salida y caja de la selección al empezar a arrastrar (se toma en el primer movimiento,
        cuando la selección ya incluye el grupo entero)."""
        if self._move_state is None:
            items = [i for i in self.sc.selectedItems() if isinstance(i, ElementItem)]
            start = {i.el["id"]: (i.pos().x(), i.pos().y()) for i in items}
            boxes = [G.bbox(dict(i.el, x=i.pos().x(), y=i.pos().y())) for i in items] or [(0, 0, 0, 0)]
            union = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                     max(b[3] for b in boxes))
            ids = set(start)
            self.snap_cache = G.snap_lines(self.d, [e for e in self.d["elements"] if e["id"] not in ids])
            self._move_state = {"start": start, "union": union}
        return self._move_state

    # ---------------------------------------------------------- ratón
    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.owner.place_taskbar()
        if not self.switching:
            self.page_timer.start(220)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.owner.place_taskbar()

    def wheelEvent(self, e):
        if self.cropping is not None and not e.modifiers() & Qt.ControlModifier:   # recortando: zoom de la foto
            el = self.cropping
            z = el.get("zoom", 1.0) * (1.1 if e.angleDelta().y() > 0 else 1 / 1.1)
            el["zoom"] = round(min(8.0, max(1.0, z)), 4)
            it = self.owner.items.get(el["id"])
            if it is not None:
                it.prepareGeometryChange()
                it.update()
            self.owner.commit(coalesce=f"{el['id']}:crop")
            return
        # como en Canva: la rueda desplaza (Mayús: en horizontal) y Ctrl+rueda acerca o aleja
        if not e.modifiers() & Qt.ControlModifier:
            if e.modifiers() & Qt.ShiftModifier:
                sb = self.horizontalScrollBar()
                sb.setValue(sb.value() - e.angleDelta().y())
                return
            return super().wheelEvent(e)
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        z = self.transform().m11() * f
        if 0.02 < z < 40:
            self.scale(f, f)
            self.owner.zoom_changed()

    def contextMenuEvent(self, e):
        sp = self.mapToScene(e.pos())
        if self.editing is not None or self.cropping is not None:
            return super().contextMenuEvent(e)
        hit = [it for it in self.sc.items(sp) if isinstance(it, ElementItem) and not it.el.get("guide")]
        if hit:
            hit = [it for it in hit if it.isSelected()] or hit          # lo ya elegido manda, aunque haya otro encima
            self.owner.element_menu(hit[0].el).exec(e.globalPos())
            return
        j = self.page_at(sp)
        if j is None:
            return
        self.keep_view_switch(j)
        self.owner._page_menu().exec(e.globalPos())

    def keyPressEvent(self, e):
        if self.editing is not None:   # escribiendo en el lienzo: las teclas son del texto (espacio incluido)
            return super().keyPressEvent(e)
        if self.cropping is not None and e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            self.owner.end_crop()
            return
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = True
            self.viewport().setCursor(Qt.OpenHandCursor)
            return
        if self.tool == "pen" and e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
            self.finish_pen(False)
            return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if self.editing is not None:
            return super().keyReleaseEvent(e)
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self._space = False
            self.owner.apply_cursor()
            return
        super().keyReleaseEvent(e)

    def mousePressEvent(self, e):
        sp = self.mapToScene(e.position().toPoint())
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and (self._space or self.tool == "hand")):
            self._pan = e.position()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            return
        if self.cropping is not None:   # clic fuera de la foto que se recorta: terminar
            it = self.owner.items.get(self.cropping["id"])
            if it is None or not it.crop_full_rect().united(QRectF(0, 0, self.cropping["w"], self.cropping["h"])) \
                    .contains(it.mapFromScene(sp)):
                self.owner.end_crop()
        j = self.page_at(sp)
        if e.button() == Qt.LeftButton and j is not None and j != self.d.get("page", 0) and \
                self.tool in ("select", "direct", "text", "rect", "ellipse"):
            self.keep_view_switch(j)   # un clic en otra página la activa; el siguiente ya edita
            return
        if e.button() == Qt.LeftButton and self.tool == "pen":
            if len(self.pen_nodes) > 2 and (QPointF(*self.pen_nodes[0]["p"]) - sp).manhattanLength() < \
                    10 / self.transform().m11():
                self.finish_pen(True)
                return
            pt = [sp.x(), sp.y()]
            self.pen_nodes.append({"p": pt, "i": list(pt), "o": list(pt)})
            self.pen_drag = True
            self.viewport().update()
            return
        if e.button() == Qt.LeftButton and self.tool == "zoom":
            f = 0.8 if e.modifiers() & Qt.AltModifier else 1.25
            self.scale(f, f)
            self.centerOn(sp)
            self.owner.zoom_changed()
            return
        if e.button() == Qt.LeftButton and self.tool == "text":
            self.owner.add_text("body", at=sp)
            self.owner.set_tool("select")
            return
        if e.button() == Qt.LeftButton and self.tool in ("rect", "ellipse"):
            el = G.shape_el(self.d, self.tool, x=sp.x(), y=sp.y(), w=1, h=1)
            self.draw = (el, sp)
            self.d["elements"].append(el)
            self.owner.rebuild(select=[el["id"]])
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        sp = self.mapToScene(e.position().toPoint())
        if self._pan is not None:
            dlt = e.position() - self._pan
            self._pan = e.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(dlt.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(dlt.y()))
            return
        if self.tool == "pen":
            self.pen_mouse = sp
            if self.pen_drag and self.pen_nodes:
                nd = self.pen_nodes[-1]
                nd["o"] = [sp.x(), sp.y()]
                nd["i"] = [2 * nd["p"][0] - sp.x(), 2 * nd["p"][1] - sp.y()]
            self.viewport().update()
            return
        if self.draw:
            el, p0 = self.draw
            x0, y0, x1, y1 = p0.x(), p0.y(), sp.x(), sp.y()
            if e.modifiers() & Qt.ShiftModifier:
                m = max(abs(x1 - x0), abs(y1 - y0))
                x1 = x0 + math.copysign(m, x1 - x0)
                y1 = y0 + math.copysign(m, y1 - y0)
            el.update(x=min(x0, x1), y=min(y0, y1), w=max(1.0, abs(x1 - x0)), h=max(1.0, abs(y1 - y0)))
            it = self.owner.items.get(el["id"])
            if it:
                it.sync()
            self.owner.live_geometry()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pan is not None:
            self._pan = None
            self.owner.apply_cursor()
            return
        if self.tool == "pen":
            self.pen_drag = False
            return
        if self.draw:
            el, _ = self.draw
            self.draw = None
            if el["w"] < 3 and el["h"] < 3:  # un clic sin arrastrar: tamaño por defecto
                dflt = G.shape_el(self.d, el["shape"])
                el.update(w=dflt["w"], h=dflt["h"], x=el["x"] - dflt["w"] / 2, y=el["y"] - dflt["h"] / 2)
            self.owner.set_tool("select")
            self.owner.rebuild(select=[el["id"]])
            self.owner.commit()
            return
        super().mouseReleaseEvent(e)
        self.moving = None
        self._move_state = None
        self.guides = ([], [])
        self.owner.after_interaction()

    def mouseDoubleClickEvent(self, e):
        if self.tool == "pen":
            self.finish_pen(False)
            return
        super().mouseDoubleClickEvent(e)

    def finish_pen(self, closed: bool):
        nodes = self.pen_nodes
        self.pen_nodes, self.pen_mouse, self.pen_drag = [], None, False
        self.viewport().update()
        if len(nodes) < 2:
            return
        el = G.path_el(self.d, [{"nodes": nodes, "closed": closed}], fill=self.owner.pen_fill,
                       stroke=self.owner.pen_stroke, stroke_w=0.0 if closed else 0.0)
        if el:
            self.d["elements"].append(el)
            self.owner.rebuild(select=[el["id"]])
            self.owner.commit()

    # ---------------------------------------------------------- soltar fotos
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasFormat(GE_MIME):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasFormat(GE_MIME):
            e.acceptProposedAction()

    def _drop_point(self, e) -> QPointF:
        """Punto de la escena donde se suelta; si cae en otra página, la activa y lo pasa a sus coordenadas."""
        sp = self.mapToScene(e.position().toPoint())
        j = self.page_at(sp)
        if j is not None and j != self.d.get("page", 0):
            oy = self.page_offset(j)
            self.keep_view_switch(j)
            sp = QPointF(sp.x(), sp.y() - oy)
        return sp

    def dropEvent(self, e):
        if e.mimeData().hasFormat(GE_MIME):
            import json as _json
            data = _json.loads(bytes(e.mimeData().data(GE_MIME)).decode("utf-8"))
            self.owner.elements.drop(data, self._drop_point(e))
            e.acceptProposedAction()
            return
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        sp = self._drop_point(e)
        for i, p in enumerate(paths):
            self.owner.place_photo(p, QPointF(sp.x() + i * 30, sp.y() + i * 30))
        if len(paths) == 1:                               # si parece un cartel con textos se ofrece convertirlo, sin preguntar nada
            __import__("flat_poster_ui").offer(self.owner, paths[0])
        e.acceptProposedAction()


GE_MIME = "application/x-phootflow-online"
CLIP_MIME = "application/x-phootflow-elements"   # elementos copiados (también entre ventanas)
