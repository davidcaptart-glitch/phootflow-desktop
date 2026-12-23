"""FLOW: entorno de composición y producción (interfaz).

Inicio (nuevo documento por entorno —multipágina, lienzo libre, presentación, diagrama, experiencia digital— o
de imprenta por producto; documentos recientes; recuperar autoguardados) y editor:

    barra superior   nombre, estado de guardado, deshacer/rehacer, entorno, vista previa, preflight, exportar
    izquierda        Biblioteca (recursos de todos los módulos), Páginas, Colecciones, Elementos
    centro           lienzo: página o doble página, márgenes, columnas, sangrado, zona segura, cuadrícula, imán
    derecha          propiedades del elemento, alinear/distribuir, orden, capas de la página, vínculo, producción

Todo el trabajo lo hace el motor sin Qt (`flow_model`, `flow_history`, `flow_store`, `flow_assets`) y el
pintor/exportador (`flow_render`, `production`); esta vista solo los conecta.
"""
from __future__ import annotations

import copy
import os
import time

from PySide6.QtCore import QMimeData, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFontComboBox, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QSplitter,
                               QStackedWidget, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import flow_assets as FA
import flow_extras as FX
import flow_panels_ui as FPU
import flow_history as FH
import flow_merge as MG
import flow_model as FM
import flow_render as FR
import collab.transport.flow_compat as SH   # flow_share + COLLABORATION (C2)
import flow_store as FS
import flow_text as FT
import graphics_engine as G
import icons as I
import production as PR
import theme as T
import ui as UI

MIME = "application/x-phootflow-asset"
TREE_QSS = (f"QTreeWidget {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 6px; "
            f"color: {T.TEXT}; outline: none; }}"
            f"QTreeWidget::item {{ padding: 3px 2px; }}"
            f"QTreeWidget::item:selected {{ background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; }}"
            f"QHeaderView::section {{ background: {T.SURFACE}; color: {T.MUTED}; border: none; "
            f"border-bottom: 1px solid {T.LINE}; padding: 4px 6px; }}")
AUTOSAVE_MS = 4000


def _btn(text: str, kind: str = "", tip: str = "", icon: str | None = None) -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    if tip:
        b.setToolTip(tip)
    if icon:
        b.setIcon(I.icon(icon, 16))
    b.setCursor(Qt.PointingHandCursor)
    return b


def _label(text: str, name: str = "") -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(True)
    return lb


class _Notify(QObject):
    ready = Signal()


class _Task(QObject):
    """Trabajo de red en un hilo (Drive): `done(resultado)` o `failed(mensaje)` en el hilo de la interfaz."""
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, parent, fn, on_done, on_fail=None):
        super().__init__(parent)
        self.done.connect(on_done)
        self.failed.connect(on_fail or (lambda m: QMessageBox.warning(parent, "Flow", m)))
        import threading

        def run():
            try:
                self.done.emit(fn())
            except Exception as e:      # noqa: BLE001 — se enseña al usuario tal cual
                self.failed.emit(str(e))
        threading.Thread(target=run, daemon=True).start()


# ------------------------------------------------------------------ lienzo

class Canvas(QWidget):
    """Página (o doble página) editable. Coordenadas de página = px del documento; vista = escala + desplazamiento."""

    changed = Signal(str, str)        # (nombre del paso, clave para fundir pasos seguidos)
    selection_changed = Signal()
    page_activated = Signal(int)

    HANDLE = 7

    def __init__(self, view: "FlowView"):
        super().__init__()
        self.view = view
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(400, 300)
        self.scale = 0.2
        self.off = QPointF(40, 40)
        self.sel: list[str] = []
        self.preview = False
        self._drag = None
        self.linking = None         # id del marco de texto desde cuyo puerto de salida se está enlazando
        self._snap_lines = ([], [])
        self.note = _Notify()
        self.note.ready.connect(self.update)
        view.cache.notify = lambda: self.note.ready.emit()

    # ---------------------------------------------------------- geometría
    @property
    def doc(self):
        return self.view.doc

    def spread(self) -> list[int]:
        doc = self.doc
        if not doc:
            return []
        for sp in FM.spreads(doc):
            if self.view.page in sp:
                return sp if self.view.show_spreads else [self.view.page]
        return [self.view.page]

    def page_origin(self, i: int) -> QPointF:
        """Origen de la página i dentro de la doble página (en coordenadas de página de la primera)."""
        sp = self.spread()
        x = 0.0
        for j in sp:
            if j == i:
                return QPointF(x, 0)
            x += FM.page_size(self.doc, self.doc["pages"][j])[0]
        return QPointF(0, 0)

    def spread_size(self) -> tuple[float, float]:
        sp = self.spread()
        ws = [FM.page_size(self.doc, self.doc["pages"][j]) for j in sp]
        return sum(w for w, _ in ws), max(h for _, h in ws)

    def fit(self):
        if not self.doc:
            return
        w, h = self.spread_size()
        b = self.doc["layout"].get("bleed", 0.0)
        s = min((self.width() - 80) / (w + 2 * b), (self.height() - 80) / (h + 2 * b))
        self.scale = max(0.01, s)
        self.off = QPointF((self.width() - w * self.scale) / 2, (self.height() - h * self.scale) / 2)
        self.update()

    def to_page(self, pos: QPointF, i: int | None = None) -> QPointF:
        i = self.view.page if i is None else i
        o = self.page_origin(i)
        return QPointF((pos.x() - self.off.x()) / self.scale - o.x(), (pos.y() - self.off.y()) / self.scale - o.y())

    def page_at(self, pos: QPointF) -> int:
        x = (pos.x() - self.off.x()) / self.scale
        for j in self.spread():
            o = self.page_origin(j)
            if o.x() <= x < o.x() + FM.page_size(self.doc, self.doc["pages"][j])[0]:
                return j
        return self.view.page

    def elements(self) -> list[dict]:
        return self.doc["pages"][self.view.page]["elements"] if self.doc else []

    def selected(self) -> list[dict]:
        return [e for e in self.elements() if e.get("id") in self.sel]

    def hit(self, pt: QPointF) -> dict | None:
        els = self.elements()
        byid = None
        for el in reversed(els):
            if el.get("hidden") or el.get("locked"):
                continue
            if el.get("type") == "connector":      # solo cerca de la línea, no en toda su caja
                byid = byid or {e["id"]: e for e in els}
                if FM.distance_to_connector(byid, el, pt.x(), pt.y()) <= 6 / self.scale + el.get("stroke_w", 3):
                    return el
                continue
            inv, ok = G.element_transform(el).inverted()
            q = inv.map(pt) if ok else pt
            tol = 4 / self.scale
            if -tol <= q.x() <= el["w"] + tol and -tol <= q.y() <= el["h"] + tol:
                return el
        return None

    def handle_at(self, pt: QPointF):
        if len(self.sel) != 1:
            return None
        el = self.selected()[0] if self.selected() else None
        if not el or abs(el.get("rot", 0.0)) > 0.01 or el.get("type") == "connector":
            return None
        r = self.HANDLE / self.scale
        for name, hx, hy in (("tl", 0, 0), ("tr", 1, 0), ("bl", 0, 1), ("br", 1, 1), ("r", 1, .5), ("b", .5, 1),
                             ("l", 0, .5), ("t", .5, 0)):
            if abs(pt.x() - (el["x"] + hx * el["w"])) <= r and abs(pt.y() - (el["y"] + hy * el["h"])) <= r:
                return name
        return None

    # ---------------------------------------------------------- marcos de texto enlazados
    def _ports(self, el) -> tuple[QRectF, QRectF]:
        """Puertos de entrada (arriba a la izquierda, fuera del marco) y de salida (abajo a la derecha)."""
        r = 6.0 / self.scale
        return (QRectF(el["x"] - 3.2 * r, el["y"] + r, 2 * r, 2 * r),
                QRectF(el["x"] + el["w"] + 1.2 * r, el["y"] + el["h"] - 3 * r, 2 * r, 2 * r))

    def port_at(self, pt: QPointF):
        """('out', marco) si se pulsa el puerto de salida de un marco de texto de la página."""
        if self.preview:
            return None
        for el in reversed(self.elements()):
            if el.get("type") != "text" or el.get("hidden") or el.get("locked") or abs(el.get("rot", 0.0)) > .01:
                continue
            story = FT.story_of(self.doc, el)
            if el["id"] not in self.sel and not (story and story.get("overflow") and story["frames"][-1] == el["id"]):
                continue
            if self._ports(el)[1].adjusted(-2 / self.scale, -2 / self.scale, 2 / self.scale,
                                           2 / self.scale).contains(pt):
                return ("out", el)
        return None

    def _paint_threads(self, p):
        """Puertos, hilos entre marcos de la misma historia y el + rojo del texto desbordado."""
        doc = self.doc
        here = {e["id"]: e for e in self.elements()}
        cos = 1.0 / self.scale
        f = p.font()
        f.setPixelSize(max(1, round(11 * cos)))
        f.setBold(True)
        p.setFont(f)
        page_of = {e["id"]: i for i, pg in enumerate(doc["pages"]) for e in pg["elements"]}
        for el in here.values():
            if el.get("type") != "text":
                continue
            story = FT.story_of(doc, el)
            selected = el["id"] in self.sel
            over = bool(story and story.get("overflow") and story["frames"][-1] == el["id"])
            if not (selected or over):
                continue
            pin, pout = self._ports(el)
            for rect, is_out in ((pin, False), (pout, True)):
                if not story and not is_out:
                    continue
                k = story["frames"].index(el["id"]) if story else 0
                linked = bool(story) and (k > 0 if not is_out else k < len(story["frames"]) - 1)
                red = is_out and over
                p.setPen(QPen(QColor("#e5484d" if red else "#7B2FF7"), 1.2 * cos))
                p.setBrush(QColor("#ffffff"))
                p.drawRect(rect)
                p.setPen(QColor("#e5484d" if red else "#7B2FF7"))
                p.drawText(rect, Qt.AlignCenter, "+" if red else ("▸" if linked else ""))
            if story and selected:
                fr = story["frames"]
                k = fr.index(el["id"])
                for a, b in ((k - 1, k), (k, k + 1)):
                    if a < 0 or b >= len(fr):
                        continue
                    ea, eb = here.get(fr[a]), here.get(fr[b])
                    p.setPen(QPen(QColor(123, 47, 247, 200), 1.2 * cos, Qt.DashLine))
                    if ea and eb:
                        p.drawLine(self._ports(ea)[1].center(), self._ports(eb)[0].center())
                    else:       # el otro marco está en otra página
                        other = fr[b] if ea else fr[a]
                        n = page_of.get(other)
                        anchor = self._ports(ea)[1].center() if ea else self._ports(eb)[0].center()
                        tip = QPointF(anchor.x() + (28 if ea else -28) * cos, anchor.y())
                        p.drawLine(anchor, tip)
                        if n is not None:
                            p.setPen(QColor("#7B2FF7"))
                            box = QRectF(tip.x() - (0 if ea else 60 * cos), tip.y() - 8 * cos, 60 * cos, 16 * cos)
                            p.drawText(box, (Qt.AlignLeft if ea else Qt.AlignRight) | Qt.AlignVCenter,
                                       f"{'→' if ea else '←'} p. {n + 1}")
        if self.linking:
            p.resetTransform()
            msg = ("Enlazar: haz clic en otro marco de texto, o en un sitio vacío para crear uno igual. "
                   "Esc cancela.")
            f.setPixelSize(13)
            f.setBold(False)
            p.setFont(f)
            r = QRectF(12, 10, p.fontMetrics().horizontalAdvance(msg) + 24, 28)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(123, 47, 247, 230))
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor("#ffffff"))
            p.drawText(r, Qt.AlignCenter, msg)

    def _link_click(self, pt: QPointF, j: int):
        src = self.linking
        self.linking = None
        self.unsetCursor()
        idx = FT._frame_index(self.doc)
        if src not in idx:
            return
        el = self.hit(pt)
        if el is not None and el.get("type") != "text":
            return QMessageBox.information(self, "Flow", "Solo se pueden enlazar marcos de texto.")
        if el is not None and el["id"] == src:
            return
        if el is None:          # marco nuevo, igual que el de origen, donde se hizo clic
            s_el = idx[src][1]
            el = G.base_el("text", pt.x(), pt.y(), s_el["w"], s_el["h"], text="")
            self.doc["pages"][j]["elements"].append(el)
        try:
            FT.link_after(self.doc, src, el["id"])
        except ValueError as ex:
            return QMessageBox.information(self, "Flow", str(ex))
        self.sel = [el["id"]]
        self.changed.emit("Enlazar marcos", "")
        self.selection_changed.emit()

    # ---------------------------------------------------------- pintar
    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0c0c0e"))
        doc = self.doc
        if not doc:
            p.setPen(QColor("#8a90a2"))
            p.drawText(self.rect(), Qt.AlignCenter, "Abre o crea un documento")
            return
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        lay = doc["layout"]
        bleed = lay.get("bleed", 0.0)
        for j in self.spread():
            pg = doc["pages"][j]
            w, h = FM.page_size(doc, pg)
            o = self.page_origin(j)
            p.save()
            p.translate(self.off)
            p.scale(self.scale, self.scale)
            p.translate(o)
            if bleed and not self.preview:
                p.fillRect(QRectF(-bleed, -bleed, w + 2 * bleed, h + 2 * bleed), QColor(255, 255, 255, 25))
            p.save()
            p.setClipRect(QRectF(0, 0, w, h) if self.preview else QRectF(-bleed, -bleed, w + 2 * bleed, h + 2 * bleed))
            skip = {e["id"] for e in FM.flat_elements(doc, j) if e.get("tech")} if self.preview else None
            FR.paint_page(p, doc, j, self.view.cache, img_px=self.scale, max_img=2400, wait=False, skip=skip,
                          bleed=0.0 if self.preview else bleed)
            p.restore()
            if not self.preview:
                self._paint_guides(p, j, w, h)
            if j != self.view.page and len(self.spread()) > 1:
                p.fillRect(QRectF(0, 0, w, h), QColor(0, 0, 0, 40))
            p.restore()
        if not self.preview:
            self._paint_selection(p)
            p.save()
            p.translate(self.off)
            p.scale(self.scale, self.scale)
            p.translate(self.page_origin(self.view.page))
            self._paint_threads(p)
            p.restore()
        p.end()

    def _paint_guides(self, p, j, w, h):
        doc = self.doc
        lay = doc["layout"]
        cos = 1.0 / self.scale
        bleed = lay.get("bleed", 0.0)
        if bleed:
            p.setPen(QPen(QColor(229, 72, 77, 160), cos, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(-bleed, -bleed, w + 2 * bleed, h + 2 * bleed))
        p.setPen(QPen(QColor(120, 130, 150), cos))
        p.drawRect(QRectF(0, 0, w, h))
        t, r, b, l = FM.margins(doc, j)
        if any((t, r, b, l)):
            p.setPen(QPen(QColor(245, 13, 138, 150), cos))
            p.drawRect(QRectF(l, t, w - l - r, h - t - b))
            if int(lay.get("columns", 1)) > 1:
                p.setPen(QPen(QColor(123, 47, 247, 120), cos))
                for x0, x1 in FM.column_guides(doc, j):
                    p.drawLine(QPointF(x0, t), QPointF(x0, h - b))
                    p.drawLine(QPointF(x1, t), QPointF(x1, h - b))
        sp = doc.get("production")
        if sp and sp.get("safe_mm"):
            s = PR.mm_to_px(doc, float(sp["safe_mm"]) / float(sp.get("scale", 1)))
            p.setPen(QPen(QColor(76, 195, 138, 140), cos, Qt.DotLine))
            p.drawRect(QRectF(s, s, w - 2 * s, h - 2 * s))
        gr = lay.get("grid", {})
        if gr.get("show") and gr.get("size", 0) * self.scale >= 6:
            p.setPen(QPen(QColor(255, 255, 255, 28), cos))
            s = float(gr["size"])
            x = s
            while x < w:
                p.drawLine(QPointF(x, 0), QPointF(x, h))
                x += s
            y = s
            while y < h:
                p.drawLine(QPointF(0, y), QPointF(w, y))
                y += s
        FX.paint_baseline(self, p, j, w)

    def _paint_selection(self, p):
        o = self.page_origin(self.view.page)
        p.save()
        p.translate(self.off)
        p.scale(self.scale, self.scale)
        p.translate(o)
        cos = 1.0 / self.scale
        xs, ys = self._snap_lines
        if xs or ys:
            p.setPen(QPen(QColor("#F50D8A"), cos))
            w, h = FM.page_size(self.doc, self.doc["pages"][self.view.page])
            for x in xs:
                p.drawLine(QPointF(x, -1e5), QPointF(x, 1e5))
            for y in ys:
                p.drawLine(QPointF(-1e5, y), QPointF(1e5, y))
        for el in self.selected():
            p.save()
            p.setTransform(G.element_transform(el), True)
            p.setPen(QPen(QColor("#FF3DA3"), 1.5 * cos))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(0, 0, el["w"], el["h"]))
            if len(self.sel) == 1 and abs(el.get("rot", 0.0)) <= 0.01:
                r = self.HANDLE * cos / 1.4
                p.setBrush(QColor("#f5f6fa"))
                for hx, hy in ((0, 0), (1, 0), (0, 1), (1, 1), (1, .5), (.5, 1), (0, .5), (.5, 0)):
                    p.drawRect(QRectF(hx * el["w"] - r, hy * el["h"] - r, 2 * r, 2 * r))
            p.restore()
        p.restore()

    # ---------------------------------------------------------- ratón y teclado
    def mousePressEvent(self, e):
        if not self.doc:
            return
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and e.modifiers() & Qt.AltModifier
                                             and not self.hit(self.to_page(e.position()))):
            self._drag = ("pan", e.position(), QPointF(self.off))
            return
        if e.button() != Qt.LeftButton:
            return
        j = self.page_at(e.position())
        if j != self.view.page:
            self.page_activated.emit(j)
        pt = self.to_page(e.position())
        if self.linking:
            self._link_click(pt, self.view.page)
            self.update()
            return
        port = self.port_at(pt)
        if port:
            self.linking = port[1]["id"]
            self.setCursor(Qt.CrossCursor)
            self.update()
            return
        h = self.handle_at(pt)
        if h:
            el = self.selected()[0]
            self._drag = ("resize", h, pt, dict(el))
            return
        el = self.hit(pt)
        pg = self.doc["pages"][self.view.page]
        if el is None:
            if not e.modifiers() & Qt.ShiftModifier:
                self.sel = []
            self.selection_changed.emit()
            self.update()
            return
        ids = FM.with_group(pg, [el["id"]])
        if e.modifiers() & Qt.ShiftModifier:
            self.sel = [i for i in self.sel if i not in ids] if el["id"] in self.sel else self.sel + ids
        elif el["id"] not in self.sel:
            self.sel = ids
        self.selection_changed.emit()
        self._drag = ("move", pt, {x["id"]: (x["x"], x["y"]) for x in self.selected()})
        self.update()

    def mouseMoveEvent(self, e):
        if not self._drag:
            if self.linking:
                return
            pt = self.to_page(e.position())
            if self.doc and self.port_at(pt):
                self.setCursor(Qt.PointingHandCursor)
                return
            h = self.handle_at(pt) if self.doc else None
            self.setCursor({"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor, "tr": Qt.SizeBDiagCursor,
                            "bl": Qt.SizeBDiagCursor, "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor,
                            "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor}.get(h, Qt.ArrowCursor))
            return
        kind = self._drag[0]
        if kind == "pan":
            self.off = self._drag[2] + (e.position() - self._drag[1])
            self.update()
            return
        pt = self.to_page(e.position())
        if kind == "move":
            dx, dy = pt.x() - self._drag[1].x(), pt.y() - self._drag[1].y()
            els = self.selected()
            els = [el for el in els if el.get("type") != "connector"]   # siguen a sus extremos
            for el in els:
                x0, y0 = self._drag[2][el["id"]]
                el["x"], el["y"] = x0 + dx, y0 + dy
            if not e.modifiers() & Qt.ControlModifier and els:
                dx2, dy2 = self._snap(els)
                for el in els:
                    el["x"] += dx2
                    el["y"] += dy2
            if any(el.get("wrap") or el.get("wrap_ex") or el.get("story") for el in els):
                FT.reflow(self.doc)         # el texto se aparta (o se recoloca) mientras se arrastra
            self.update()
        elif kind == "resize":
            _, h, p0, orig = self._drag
            el = self.selected()[0]
            dx, dy = pt.x() - p0.x(), pt.y() - p0.y()
            x, y, w, hh = orig["x"], orig["y"], orig["w"], orig["h"]
            if "l" in h:
                x, w = x + dx, w - dx
            if "r" in h:
                w = w + dx
            if "t" in h:
                y, hh = y + dy, hh - dy
            if "b" in h:
                hh = hh + dy
            keep = (e.modifiers() & Qt.ShiftModifier) or (el["type"] == "image" and len(h) == 2
                                                           and not e.modifiers() & Qt.AltModifier)
            if keep and len(h) == 2 and orig["w"] > 0:
                ratio = orig["h"] / orig["w"]
                hh2 = w * ratio
                if "t" in h:
                    y += hh - hh2
                hh = hh2
            el.update(x=x, y=y, w=max(1.0, w), h=max(1.0, hh))
            if el["type"] == "text":
                el["h"] = max(el["h"], 1.0)
            if el.get("story") or el.get("wrap") or el.get("wrap_ex"):     # el texto se reparte en vivo
                FT.reflow(self.doc)
            self.update()

    def _snap(self, els) -> tuple[float, float]:
        xs, ys = FM.snap_targets(self.doc, self.view.page)
        others = [e for e in self.elements() if e["id"] not in self.sel and not e.get("hidden")]
        for o in others:
            b = G.bbox(o)
            xs += [b[0], (b[0] + b[2]) / 2, b[2]]
            ys += [b[1], (b[1] + b[3]) / 2, b[3]]
        bs = [G.bbox(e) for e in els]
        box = (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))
        dx, dy, lx, ly = G.snap(box, xs, ys, 6 / self.scale)
        self._snap_lines = (lx, ly)
        return dx, dy

    def mouseReleaseEvent(self, e):
        if self._drag and self._drag[0] in ("move", "resize"):
            label = "Mover" if self._drag[0] == "move" else "Cambiar tamaño"
            self._drag = None
            self._snap_lines = ([], [])
            if FM.grow_canvas(self.doc, self.view.page):
                self.view.refresh_pages()
            self.changed.emit(label, "")
            self.selection_changed.emit()
        self._drag = None
        self.update()

    def mouseDoubleClickEvent(self, e):
        el = self.hit(self.to_page(e.position())) if self.doc else None
        if el and el["type"] == "text" and el.get("story"):
            self.view.edit_story()
        elif el and el["type"] == "text":
            txt, ok = QInputDialog.getMultiLineText(self, "Texto", "Texto ({pagina} y {paginas} numeran):",
                                                    el.get("text", ""))
            if ok:
                G.set_runs(el, None)
                el["text"] = txt
                el["h"] = max(el["h"], G.text_height(el))
                self.changed.emit("Editar texto", "")
                self.update()
        elif el and el.get("asset"):
            self.view.open_asset(el)

    def wheelEvent(self, e):
        if not self.doc:
            return
        if e.modifiers() & Qt.ControlModifier:
            f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            pos = e.position()
            self.off = pos - (pos - self.off) * f
            self.scale *= f
        else:
            d = e.angleDelta()
            self.off += QPointF(d.x() / 2, d.y() / 2)
        self.update()

    def keyPressEvent(self, e):
        if not self.doc:
            return
        k = e.key()
        if k in (Qt.Key_Delete, Qt.Key_Backspace) and self.sel:
            FM.remove_elements(self.doc, self.sel)
            self.sel = []
            self.changed.emit("Borrar", "")
            self.selection_changed.emit()
        elif k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and self.sel:
            step = (10 if e.modifiers() & Qt.ShiftModifier else 1) / max(self.scale, 1e-6)
            dx = {Qt.Key_Left: -step, Qt.Key_Right: step}.get(k, 0)
            dy = {Qt.Key_Up: -step, Qt.Key_Down: step}.get(k, 0)
            for el in self.selected():
                el["x"] += dx
                el["y"] += dy
            self.changed.emit("Mover", "nudge")
            self.selection_changed.emit()
        elif k == Qt.Key_Escape and self.linking:
            self.linking = None
            self.unsetCursor()
        elif k == Qt.Key_Escape:
            self.sel = []
            self.selection_changed.emit()
        else:
            return super().keyPressEvent(e)
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.doc and self.scale == 0.2:
            self.fit()

    # ---------------------------------------------------------- soltar recursos
    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME) or e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        e.acceptProposedAction()

    def dropEvent(self, e):
        if not self.doc:
            return
        md = e.mimeData()
        ids = []
        if md.hasFormat(MIME):
            ids = bytes(md.data(MIME)).decode().split("\n")
        elif md.hasUrls():
            recs = self.view.lib.import_files([u.toLocalFile() for u in md.urls() if u.isLocalFile()])
            ids = [r["id"] for r in recs]
            self.view.refresh_library()
        j = self.page_at(e.position())
        if j != self.view.page:
            self.page_activated.emit(j)
        pt = self.to_page(e.position())
        target = self.hit(pt)
        for n, aid in enumerate(i for i in ids if i):
            rec = self.view.lib.assets.get(aid)
            if rec:
                self.view.place_asset(rec, pt + QPointF(n * 40, n * 40),
                                      target if (n == 0 and target and target["type"] == "image"
                                                 and not target.get("tech")) else None)
        e.acceptProposedAction()


# ------------------------------------------------------------------ biblioteca

class LibraryList(QListWidget):
    def __init__(self, view: "FlowView"):
        super().__init__()
        self.view = view
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(96, 72))
        self.setGridSize(QSize(112, 104))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setDragEnabled(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setWordWrap(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

    def startDrag(self, actions):
        ids = [it.data(Qt.UserRole) for it in self.selectedItems()]
        if not ids:
            return
        md = QMimeData()
        md.setData(MIME, "\n".join(ids).encode())
        dr = QDrag(self)
        dr.setMimeData(md)
        it = self.selectedItems()[0]
        dr.setPixmap(it.icon().pixmap(64, 48))
        dr.exec(Qt.CopyAction)

    def _menu(self, pos):
        ids = [it.data(Qt.UserRole) for it in self.selectedItems()]
        if not ids:
            return
        lib = self.view.lib
        m = QMenu(self)
        m.addAction("Colocar en la página", lambda: [self.view.place_asset(lib.assets[i]) for i in ids])
        if len(ids) == 1 and lib.assets[ids[0]].get("kind") in ("photo", "image"):
            m.addAction("Convertir en vector…", lambda: self.view.convert_to_vector(lib.assets[ids[0]]))
        fav = all(lib.assets[i].get("favorite") for i in ids)
        m.addAction("Quitar de favoritos" if fav else "Marcar como favorito",
                    lambda: (lib.set_meta(ids, favorite=not fav), self.view.refresh_library()))
        sub = m.addMenu("Valorar")
        for n in range(6):
            sub.addAction("★" * n or "Sin estrellas", lambda n=n: (lib.set_meta(ids, rating=n),
                                                                     self.view.refresh_library()))
        m.addAction("Añadir etiqueta…", lambda: self.view.tag_assets(ids))
        cm = m.addMenu("Añadir a la colección")
        for c in lib.data["collections"]:
            cm.addAction(c["name"], lambda cid=c["id"]: (lib.add_to_collection(cid, ids), self.view.refresh_library()))
        cm.addAction("Nueva colección…", lambda: self.view.new_collection(ids))
        if self.view.coll_id and lib.collection(self.view.coll_id):
            m.addAction("Sacar de esta colección", lambda: (lib.remove_from_collection(self.view.coll_id, ids),
                                                             self.view.refresh_library()))
        if len(ids) == 1 and self.view.open_in:
            for env, name in open_targets(lib.assets[ids[0]]):
                m.addAction(f"Abrir en {name}", lambda env=env: self.view.open_in(env, lib.assets[ids[0]]["path"]))
        m.addSeparator()
        m.addAction("Mostrar en el Explorador", lambda: _reveal(lib.assets[ids[0]]["path"]))
        m.addAction("Quitar de la biblioteca (no borra el archivo)",
                    lambda: (lib.remove(ids), self.view.refresh_library()))
        m.exec(self.mapToGlobal(pos))


def open_targets(rec: dict) -> list[tuple[str, str]]:
    """Dónde se puede abrir un recurso para editarlo: [(entorno, nombre)], el primero es el de doble clic.
    Los entornos son los de app.py (studio, edits, graphics, vector)."""
    k, mod = rec.get("kind"), rec.get("module")
    if k in ("photo", "image"):
        return [("edits", "Edits"), ("studio", "Studio")] if mod == "edits" else [("studio", "Studio"),
                                                                                 ("edits", "Edits")]
    if k == "design":
        return [("graphics", "Graphics")]
    if k == "vector":
        return [("vector", "Vector")]
    return []


def _reveal(path: str):
    import subprocess
    if os.path.exists(path):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])


# ------------------------------------------------------------------ vista principal

def _free_blocked(kind) -> str:
    """Versión gratuita (D-274): el motivo si este formato de «Exportar y entregar» no sale en gratuita."""
    import free_export as FE
    if kind in ("pdf", "pdfx4", "pdfx1a", "eps", "dxf", "zip", FPU.KEY):
        return FE.blocked("flow", FE.PRINT, {"zip": "El paquete de producción", FPU.KEY: "Los paños de gran formato",
                                             "dxf": "Exportar en DXF", "eps": "Exportar en EPS"}.get(kind,
                                                                                                    "El PDF de imprenta"))
    if kind in ("svg", FX.EPUB_KEY):
        return FE.blocked("flow", FE.VECTOR, "Exportar en EPUB" if kind == FX.EPUB_KEY else "Exportar en SVG")
    return ""


class FlowView(QWidget):
    def __init__(self, cfg_dir: str, folder_fn=None):
        super().__init__()
        self.cfg_dir = cfg_dir
        self.folder_fn = folder_fn or (lambda: "")
        self.lib = FA.Library(cfg_dir)
        self.profiles = PR.Profiles(cfg_dir)
        self.cache = G.ImageCache()
        self.doc: dict | None = None
        self.path = ""
        self.hist: FH.History | None = None
        self.page = 0
        self.show_spreads = True
        self.coll_id = ""
        self.smart_id = ""
        self._thumbs: dict = {}
        self._loading = False
        self.open_in = None     # app.py: open_in(entorno, ruta) abre un recurso en su módulo
        self.autosave_timer = QTimer(self, singleShot=True, interval=AUTOSAVE_MS, timeout=self._autosave)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.stack = QStackedWidget()
        v.addWidget(self.stack)
        self.home = self._build_home()
        self.editor = self._build_editor()
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.editor)
        import actions.bind as AB      # las teclas, del perfil de atajos en vigor (Academy E1)
        for aid, fn in (("edit.undo", self.undo), ("edit.redo", self.redo), ("file.save", self.save_now),
                        ("edit.duplicate", self.duplicate_sel), ("edit.group", self.group_sel),
                        ("edit.ungroup", self.ungroup_sel), ("view.fit", lambda: self.canvas.fit()),
                        ("file.export", self.export_dialog), ("file.present", self.present),
                        ("file.present_here", lambda: self.present(True)),
                        ("add.vectorize", lambda: __import__("flow_vectorize").convert(self) if self.doc else None)):
            for seq in AB.keys_for("flow." + aid):
                QShortcut(QKeySequence(seq), self.editor, fn)
        self._compact()
        self.refresh_home()
        import flow_actions
        flow_actions.attach(self)      # Ctrl+K, recetas de Academy y «Hazlo por mí» (las teclas, las de arriba)

    # ================================================================ inicio
    def _build_home(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(36, 24, 36, 24)
        outer.setSpacing(14)
        t = QLabel("Flow")
        t.setStyleSheet("font-size: 22pt; font-weight: 300;")
        outer.addWidget(t)
        outer.addWidget(_label("Composición y producción: combina fotos de Events, Studio y Edits, diseños de "
                               "Graphics y vectores de Vector en álbumes, revistas, presentaciones, moodboards, "
                               "infografías y piezas de imprenta.", "muted"))
        self.recover_bar = QFrame()
        self.recover_bar.setObjectName("banner")
        rb = QHBoxLayout(self.recover_bar)
        self.recover_lbl = QLabel("")
        rb.addWidget(self.recover_lbl, 1)
        b = _btn("Recuperar", "small")
        b.clicked.connect(self.recover_all)
        rb.addWidget(b)
        outer.addWidget(self.recover_bar)
        grid = QGridLayout()
        grid.setSpacing(10)
        icons = {FM.MULTIPAGE: "review", FM.CANVAS: "graphics", FM.PRESENTATION: "studio", FM.DIAGRAM: "sliders",
                 FM.EXPERIENCE: "eye"}
        for n, (k, name) in enumerate(FM.KINDS.items()):
            b = QPushButton(f"  {name}\n  {FM.KIND_HINT[k]}")
            b.setObjectName("step")
            b.setIcon(I.icon(icons[k], 22))
            b.setIconSize(QSize(22, 22))
            b.setMinimumHeight(64)
            b.setStyleSheet("text-align: left;")
            b.clicked.connect(lambda _, k=k: self.new_document(k))
            grid.addWidget(b, n // 3, n % 3)
        b = QPushButton("  Imprenta y fabricación\n  Tarjetas, lonas, packaging, textil, stands… a medida real")
        b.setObjectName("stepNext")
        b.setIcon(I.icon("export", 22))
        b.setIconSize(QSize(22, 22))
        b.setMinimumHeight(64)
        b.setStyleSheet("text-align: left;")
        b.clicked.connect(lambda: self.new_print_document())
        grid.addWidget(b, 1, 2)
        for n, (grp, hint, ic) in enumerate((
                ("Cartelería", "Pósters A4 a A0, 50×70, 70×100 y mupis", "artboard"),
                ("Rotulación y gran formato", "Lonas, vallas, roll-ups, vinilos, rótulos y photocalls", "vehicle"))):
            b = QPushButton(f"  {grp}\n  {hint}")
            b.setObjectName("step")
            b.setIcon(I.icon(ic, 22))
            b.setIconSize(QSize(22, 22))
            b.setMinimumHeight(64)
            b.setStyleSheet("text-align: left;")
            b.clicked.connect(lambda _, g=grp: self.new_print_document(g))
            grid.addWidget(b, 2, n)
        outer.addLayout(grid)
        row = QHBoxLayout()
        row.addWidget(_label("RECIENTES", "blockTitle"))
        row.addStretch(1)
        b_tpl = _btn("Desde plantilla…", "ghost", "Revista o álbum de boda, propuesta, tríptico, moodboard, "
                     "credenciales, diploma…")
        b_tpl.clicked.connect(lambda: __import__("flow_story_ui").new_from_template(self))
        row.addWidget(b_tpl)
        b_open = _btn("Abrir archivo .pfflow…", "ghost")
        b_open.clicked.connect(self.open_file_dialog)
        row.addWidget(b_open)
        outer.addLayout(row)
        self.recent = QListWidget()
        self.recent.setObjectName("grid")
        self.recent.setViewMode(QListWidget.IconMode)
        self.recent.setIconSize(QSize(180, 130))
        self.recent.setGridSize(QSize(204, 176))
        self.recent.setResizeMode(QListWidget.Adjust)
        self.recent.setMovement(QListWidget.Static)
        self.recent.setWordWrap(True)
        self.recent.itemDoubleClicked.connect(lambda it: self.open_path(it.data(Qt.UserRole)))
        self.recent.setContextMenuPolicy(Qt.CustomContextMenu)
        self.recent.customContextMenuRequested.connect(self._recent_menu)
        outer.addWidget(self.recent, 1)
        return w

    def refresh_home(self):
        self.recent.clear()
        for path, doc in FS.list_documents(self.cfg_dir)[:60]:
            st = FM.stats(doc)
            it = QListWidgetItem(f"{doc.get('name', '')}\n{FM.KINDS.get(doc['kind'], '')} · {st['pages']} pág.")
            it.setData(Qt.UserRole, path)
            try:
                it.setIcon(QIcon(QPixmap.fromImage(FR.thumbnail(doc, 0, self.cache, 180))))
            except Exception:
                pass
            self.recent.addItem(it)
        pend = FS.pending_recoveries(self.cfg_dir)
        self.recover_bar.setVisible(bool(pend))
        self.recover_lbl.setText(f"{len(pend)} documento(s) con cambios sin guardar de una sesión que se cerró "
                                 "de golpe.")

    def _recent_menu(self, pos):
        it = self.recent.itemAt(pos)
        if not it:
            return
        path = it.data(Qt.UserRole)
        m = QMenu(self)
        m.addAction("Abrir", lambda: self.open_path(path))
        m.addAction("Duplicar", lambda: (FS.duplicate(self.cfg_dir, FS.read(path)), self.refresh_home()))
        m.addAction("Quitar (queda en el historial de versiones)", lambda: self._delete_doc(path))
        m.exec(self.recent.mapToGlobal(pos))

    def _delete_doc(self, path):
        if QMessageBox.question(self, "Flow", "¿Quitar este documento de Flow? Se guarda una copia en sus "
                                "versiones.") == QMessageBox.Yes:
            FS.delete(self.cfg_dir, path)
            self.refresh_home()

    def recover_all(self):
        for p in FS.pending_recoveries(self.cfg_dir):
            doc = FS.recovery(p)
            if doc:
                FS.save(self.cfg_dir, doc, p)
        self.refresh_home()

    def new_document(self, kind: str):
        names = [p[0] for p in FM.PRESETS if p[1] == kind]
        name, ok = QInputDialog.getItem(self, "Nuevo documento", f"{FM.KINDS[kind]}: formato", names, 0, False)
        if not ok:
            return
        doc = FM.new_document(name, kind, preset_name=name, pages=4 if kind == FM.MULTIPAGE else 1)
        if kind == FM.MULTIPAGE:   # numeración en la maestra
            m = doc["masters"][0]
            w, h = doc["w"], doc["h"]
            t, r, b, l = (float(x) for x in doc["layout"]["margins"])
            num = G.text_el({"w": w, "h": h}, "{pagina}", "body", color="#555B6E", size=round(b * 0.3, 1))
            num["h"] = G.text_height(num)
            num.update(x=l, w=w - l - r, y=h - b / 2 - num["h"] / 2, name="Número de página")
            m["elements"].append(num)
        self.load_doc(doc, FS.doc_path(self.cfg_dir, doc["id"]))
        self.save_now()

    def new_print_document(self, group: str = "", accept=None):
        """Documento de imprenta. `group` = un grupo de `PR.SIGN_GROUPS` (Cartelería, Rotulación y gran formato):
        sus productos a la vista, con la medida que se puede ajustar si es orientativa. `accept` = para pruebas
        (función que recibe el diálogo y devuelve True sin mostrarlo)."""
        dlg = QDialog(self)
        dlg.setWindowTitle(group or "Imprenta y fabricación")
        f = QFormLayout(dlg)
        cat = QComboBox()
        cat.addItems(list(PR.SIGN_GROUPS) if group else list(PR.CATEGORIES))
        if group:
            cat.setCurrentText(group)
        prod = QComboBox()
        w_mm, h_mm = QDoubleSpinBox(), QDoubleSpinBox()
        for sp in (w_mm, h_mm):
            sp.setRange(10, 100000)
            sp.setDecimals(1)
            sp.setSuffix(" mm")
        size_note = _label("", "muted")
        size_note.setWordWrap(True)
        scale = QDoubleSpinBox()
        scale.setRange(1, 100)
        scale.setDecimals(0)
        scale.setPrefix("1:")
        pages = QSpinBox()
        pages.setRange(1, 400)
        prof = QComboBox()
        for p in self.profiles.all():
            prof.addItem(p["name"], p["id"])

        def fill():
            prod.clear()
            c = cat.currentText()
            names = PR.SIGN_GROUPS[c] if c in PR.SIGN_GROUPS else [it[0] for it in PR.CATEGORIES[c]]
            prod.addItems(names)
            pages.setValue(20 if c == "Editorial" else 1)
            pick()

        def pick():
            name = prod.currentText()
            if not name:
                return
            c, it = PR.product(name)
            w_mm.setValue(it[1])
            h_mm.setValue(it[2])
            why = PR.ORIENTATIVE.get(name, "")
            for sp in (w_mm, h_mm):
                sp.setEnabled(bool(why))
            size_note.setText(f"Medida orientativa: {why}. Pon la de tu taller." if why else
                              "Medida de norma (no se cambia aquí).")
            scale.setValue(10 if c == "Gran formato" or max(it[1], it[2]) > PR.LARGE_MM else 1)
        cat.currentTextChanged.connect(fill)
        prod.currentTextChanged.connect(lambda _: pick())
        fill()
        f.addRow("Grupo" if group else "Categoría", cat)
        f.addRow("Producto", prod)
        row = QHBoxLayout()
        row.addWidget(w_mm)
        row.addWidget(QLabel("×"))
        row.addWidget(h_mm)
        f.addRow("Medida", row)
        f.addRow(size_note)
        view_m = QDoubleSpinBox()
        view_m.setRange(0, 1000)
        view_m.setDecimals(1)
        view_m.setSuffix(" m")
        view_m.setSpecialValueText("Sin decir")
        if group:
            f.addRow("Se mira a", view_m)
        f.addRow("Escala de trabajo", scale)
        f.addRow("Páginas", pages)
        f.addRow("Fabricante", prof)
        f.addRow(_label("Las medidas son un punto de partida: lo que vale es la especificación de tu fabricante "
                        "(perfil). El preflight compara con ella.", "muted"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        self._print_dlg = dlg
        if not (accept(dlg) if accept else dlg.exec() == QDialog.Accepted):
            return
        name = prod.currentText()
        custom = PR.ORIENTATIVE.get(name)
        doc = PR.new_print_document(name, scale=scale.value(), pages=pages.value(),
                                    w_mm=w_mm.value() if custom else None, h_mm=h_mm.value() if custom else None)
        if view_m.value():
            PR.spec(doc)["view_m"] = view_m.value()
        PR.spec(doc)["profile"] = prof.currentData()
        p = self.profiles.get(prof.currentData())
        if p.get("id") != PR.GENERIC_ID:   # el sangrado y la zona segura del fabricante mandan
            sc = float(PR.spec(doc)["scale"])
            doc["layout"]["bleed"] = round(G.mm_to_px(float(p["bleed_mm"]) / sc), 2)
            doc["layout"]["margins"] = [round(G.mm_to_px(float(p["safe_mm"]) / sc), 2)] * 4
            PR.spec(doc).update(bleed_mm=p["bleed_mm"], safe_mm=p["safe_mm"], icc=p.get("icc", ""))
        self.load_doc(doc, FS.doc_path(self.cfg_dir, doc["id"]))
        self.save_now()

    def open_file_dialog(self):
        p, _ = QFileDialog.getOpenFileName(self, "Abrir documento de Flow", FS.docs_dir(self.cfg_dir),
                                           f"Flow (*{FM.EXT})")
        if p:
            self.open_path(p)

    def open_path(self, path: str):
        rec = FS.recovery(path)
        try:
            doc = FS.read(path) if os.path.exists(path) else None
        except (OSError, ValueError) as e:
            doc = None
            if not rec:
                return QMessageBox.warning(self, "Flow", f"No se pudo abrir:\n{e}")
        if rec and (doc is None or QMessageBox.question(
                self, "Flow", "Hay cambios autoguardados más recientes que lo guardado (la app se cerró sin "
                              "guardar). ¿Recuperarlos?") == QMessageBox.Yes):
            doc = rec
        elif rec:
            FS.discard_recovery(path)
        self.load_doc(doc, path)

    def load_doc(self, doc: dict, path: str):
        self.doc, self.path = doc, path
        FT.ensure_styles(doc)
        self.hist = FH.History(doc)
        if os.path.exists(path) and FS.recovery(path) is None:
            self.hist.mark_saved()
        self.page = 0
        self.canvas.sel = []
        self.show_spreads = bool(doc["layout"].get("spreads"))
        self.c_spreads.setChecked(self.show_spreads)
        self._thumbs.clear()
        self.name_edit.setText(doc.get("name", ""))
        self.kind_lbl.setText(FM.KINDS.get(doc["kind"], ""))
        self.stack.setCurrentWidget(self.editor)
        self.refresh_pages()
        self.refresh_library()
        self.refresh_props()
        self._update_state()
        self.check_links(quiet=True)
        self.refresh_shares()
        self.refresh_brand()
        FX.on_open(self)
        FPU.refresh_campaign(self)
        FX.refresh(self)
        FX.check_comments(self)
        QTimer.singleShot(0, self.canvas.fit)

    def go_home(self):
        if self.doc and self.hist and self.hist.dirty():
            self.save_now()
        self.doc = None
        self.refresh_home()
        self.stack.setCurrentWidget(self.home)

    # ================================================================ editor
    def _build_editor(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        top = QFrame()
        top.setObjectName("toolbar")
        th = QHBoxLayout(top)
        th.setContentsMargins(10, 4, 10, 4)
        b = UI.icon_button("menu", "Documentos de Flow")
        b.clicked.connect(self.go_home)
        th.addWidget(b)
        self.name_edit = QLineEdit()
        self.name_edit.setMaximumWidth(280)
        self.name_edit.editingFinished.connect(self._rename)
        th.addWidget(self.name_edit)
        self.kind_lbl = QLabel("")
        self.kind_lbl.setObjectName("chip")
        th.addWidget(self.kind_lbl)
        self.state_lbl = QLabel("")
        self.state_lbl.setObjectName("meta")
        th.addWidget(self.state_lbl)
        th.addSpacing(10)
        self.b_undo = UI.icon_button("undo", "Deshacer (Ctrl+Z)")
        self.b_undo.clicked.connect(self.undo)
        self.b_redo = UI.icon_button("refresh", "Rehacer (Ctrl+Y)")
        self.b_redo.clicked.connect(self.redo)
        th.addWidget(self.b_undo)
        th.addWidget(self.b_redo)
        b = UI.icon_button("save", "Guardar (Ctrl+S) · versiones")
        b.clicked.connect(self.versions_menu)
        th.addWidget(b)
        th.addStretch(1)
        self.c_spreads = UI.chip("Doble página", None, "Ver las páginas enfrentadas como en el libro")
        self.c_spreads.toggled.connect(self._toggle_spreads)
        th.addWidget(self.c_spreads)
        self.c_grid = UI.chip("Cuadrícula", None, "Mostrar la cuadrícula")
        self.c_grid.toggled.connect(lambda on: self._layout_set("grid", "show", on))
        th.addWidget(self.c_grid)
        self.c_snap = UI.chip("Imán", None, "Pegar a márgenes, columnas, cuadrícula y otros elementos (Ctrl al "
                                             "arrastrar lo suelta)")
        self.c_snap.setChecked(True)
        th.addWidget(self.c_snap)
        self.c_preview = UI.chip("Vista previa", "eye", "Sin guías ni capas técnicas, recortado a la página")
        self.c_preview.toggled.connect(lambda on: (setattr(self.canvas, "preview", on), self.canvas.update()))
        th.addWidget(self.c_preview)
        b = _btn("Presentar", "ghost", "Pantalla completa desde el principio (F5) o desde esta página (Mayús+F5)",
                 "eye")
        b.clicked.connect(lambda: self.present())
        th.addWidget(b)
        b = _btn("Preflight", "ghost", "Revisar para imprenta con el perfil del fabricante", "check")
        b.clicked.connect(lambda: self.preflight_dialog("pdf", ask=False))
        th.addWidget(b)
        b = _btn("Exportar", "primary", "Exportar o preparar la entrega (Ctrl+E)", "export")
        b.clicked.connect(self.export_dialog)
        th.addWidget(b)
        v.addWidget(top)

        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        v.addWidget(split, 1)
        # ---- izquierda
        left = QTabWidget()
        left.setMinimumWidth(270)
        left.setMaximumWidth(420)
        left.addTab(self._build_library(), "Biblioteca")
        left.addTab(self._build_pages(), "Páginas")
        left.addTab(self._build_collections(), "Colecciones")
        left.addTab(self._build_elements(), "Elementos")
        left.addTab(self._build_share(), "Compartir")
        split.addWidget(left)
        # ---- centro
        self.canvas = Canvas(self)
        self.canvas.changed.connect(self.commit)
        self.canvas.selection_changed.connect(self.refresh_props)
        self.canvas.page_activated.connect(self.set_page)
        split.addWidget(self.canvas)
        # ---- derecha
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setMinimumWidth(290)
        sc.setMaximumWidth(360)
        sc.setWidget(self._build_props())
        split.addWidget(sc)
        split.setSizes([300, 900, 300])
        return w

    # ---------------------------------------------------------- biblioteca
    def _build_library(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 8, 8, 8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar (nombre, etiqueta, módulo)…")
        self.search.textChanged.connect(lambda _: self.refresh_library())
        v.addWidget(self.search)
        row = QHBoxLayout()
        self.f_kind = QComboBox()
        self.f_kind.addItem("Todo", "")
        for k, n in FA.KINDS.items():
            self.f_kind.addItem(n, k)
        self.f_mod = QComboBox()
        self.f_mod.addItem("Todos los módulos", "")
        for k, n in FA.MODULES.items():
            self.f_mod.addItem(n, k)
        for c in (self.f_kind, self.f_mod):
            c.currentIndexChanged.connect(lambda _: self.refresh_library())
            row.addWidget(c)
        v.addLayout(row)
        row = QHBoxLayout()
        self.c_fav = UI.chip("★ Favoritos")
        self.c_fav.toggled.connect(lambda _: self.refresh_library())
        row.addWidget(self.c_fav)
        self.f_sort = QComboBox()
        for k, n in (("added", "Recientes"), ("score", "Mejores (Events)"), ("rating", "Valoración"),
                     ("name", "Nombre")):
            self.f_sort.addItem(n, k)
        self.f_sort.currentIndexChanged.connect(lambda _: self.refresh_library())
        row.addWidget(self.f_sort)
        v.addLayout(row)
        self.lib_list = LibraryList(self)
        self.lib_list.itemDoubleClicked.connect(lambda it: self.place_asset(self.lib.assets[it.data(Qt.UserRole)]))
        v.addWidget(self.lib_list, 1)
        self.lib_info = _label("", "meta")
        v.addWidget(self.lib_info)
        row = QHBoxLayout()
        b = _btn("Leer la sesión", "small", "Fotos de Events, exportadas de Studio y Edits de la carpeta abierta")
        b.clicked.connect(self.scan_session)
        row.addWidget(b)
        b = _btn("Graphics y Vector", "small", "Diseños de Graphics y documentos de Vector")
        b.clicked.connect(self.scan_app)
        row.addWidget(b)
        v.addLayout(row)
        row = QHBoxLayout()
        b = _btn("Importar…", "small", "Añadir archivos (se vinculan, no se copian)")
        b.clicked.connect(self.import_files)
        row.addWidget(b)
        b = _btn("Duplicados", "small", "Buscar recursos repetidos o casi iguales")
        b.clicked.connect(self.find_duplicates)
        row.addWidget(b)
        v.addLayout(row)
        return w

    def _thumb(self, rec: dict) -> QIcon:
        key = (rec["id"], rec.get("mtime"))
        if key in self._thumbs:
            return self._thumbs[key]
        ic = QIcon()
        try:
            path = (rec.get("meta") or {}).get("thumb") or rec["path"]
            if rec["kind"] in ("photo", "image") and os.path.exists(path):
                q = self.cache.get(path, 160)   # miniatura: de la incrustada en los RAW, rápida
                if q is not None:
                    ic = QIcon(QPixmap.fromImage(q))
            elif rec["kind"] in ("vector", "design"):
                hit = FR.linked(rec["path"])
                if hit:
                    from PySide6.QtGui import QImage
                    _, _, (x, y, w, h) = hit
                    s = 96 / max(w, h, 1)
                    img = QImage(max(1, int(w * s)), max(1, int(h * s)), QImage.Format_ARGB32_Premultiplied)
                    img.fill(Qt.transparent)
                    p = QPainter(img)
                    p.setRenderHints(QPainter.Antialiasing)
                    FR._paint_linked(p, {"w": w * s, "h": h * s, "opacity": 1.0}, rec, self.cache, s)
                    p.end()
                    ic = QIcon(QPixmap.fromImage(img))
            if ic.isNull():
                ic = I.icon({"video": "zap", "font": "info", "vector": "graphics", "design": "graphics"}
                            .get(rec["kind"], "folder"), 40)
            else:
                self._thumbs[key] = ic
        except Exception:
            ic = I.icon("folder", 40)
        return ic

    def refresh_library(self):
        if not hasattr(self, "lib_list"):
            return
        self.lib_list.clear()
        if self.smart_id:
            s = next((s for s in self.lib.data["smart"] if s["id"] == self.smart_id), None)
            rules = dict(s["rules"]) if s else {}
            rules["text"] = " ".join([rules.get("text", ""), self.search.text()]).strip()
            recs = self.lib.query(**rules)
        else:
            recs = self.lib.query(self.search.text(), self.f_kind.currentData(), self.f_mod.currentData(),
                                  favorite=self.c_fav.isChecked(), collection=self.coll_id,
                                  sort=self.f_sort.currentData())
        for r in recs[:1500]:
            label = ("★ " if r.get("favorite") else "") + r["name"]
            it = QListWidgetItem(self._thumb(r), label)
            it.setData(Qt.UserRole, r["id"])
            it.setToolTip(f"{r['name']}\n{FA.MODULES.get(r['module'], '')} · {FA.KINDS.get(r['kind'], '')}\n"
                          f"{r['path']}" + (f"\nEtiquetas: {', '.join(r['tags'])}" if r.get("tags") else ""))
            self.lib_list.addItem(it)
        where = ""
        if self.coll_id and self.lib.collection(self.coll_id):
            where = f" en «{self.lib.collection(self.coll_id)['name']}»"
        elif self.smart_id:
            where = " (carpeta inteligente)"
        self.lib_info.setText(f"{len(recs)} recursos{where} · arrastra al lienzo o doble clic")

    def scan_session(self):
        folder = self.folder_fn()
        if not folder:
            folder = QFileDialog.getExistingDirectory(self, "Carpeta de la sesión")
        if not folder:
            return
        n = self.lib.scan_folder(folder)
        self.refresh_library()
        QMessageBox.information(self, "Flow", "Leído: " + (", ".join(f"{FA.MODULES[k]} {v}" for k, v in n.items())
                                                          or "no hay fotos en esa carpeta"))

    def scan_app(self):
        n = self.lib.scan_app(self.cfg_dir)
        self.refresh_library()
        QMessageBox.information(self, "Flow", "Leído: " + (", ".join(f"{FA.MODULES[k]} {v}" for k, v in n.items())
                                                          or "aún no hay diseños ni vectores"))

    def import_files(self):
        ps, _ = QFileDialog.getOpenFileNames(self, "Importar recursos", "",
                                             "Recursos (*.jpg *.jpeg *.png *.tif *.tiff *.webp *.svg *.pfvector "
                                             "*.arw *.nef *.cr3 *.dng *.heic *.mp4 *.mov *.ttf *.otf);;Todo (*)")
        if ps:
            self.lib.import_files(ps)
            self.refresh_library()

    def tag_assets(self, ids):
        t, ok = QInputDialog.getItem(self, "Etiqueta", "Etiqueta:", self.lib.tags(), 0, True)
        if ok and t.strip():
            self.lib.set_meta(ids, add_tag=t.strip())
            self.refresh_library()

    def find_duplicates(self):
        groups = self.lib.duplicates()
        self.lib.save()   # las huellas calculadas quedan guardadas
        if not groups:
            return QMessageBox.information(self, "Flow", "No hay recursos repetidos.")
        c = self.lib.new_collection(f"Duplicados ({time.strftime('%d/%m %H:%M')})",
                                    items=[i for g in groups for i in g])
        self.coll_id, self.smart_id = c["id"], ""
        self.refresh_collections()
        self.refresh_library()
        QMessageBox.information(self, "Flow", f"{len(groups)} grupos de repetidos en la colección «{c['name']}». "
                                              "Los archivos no se tocan.")

    # ---------------------------------------------------------- colecciones
    def _build_collections(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 8, 8, 8)
        self.coll_tree = QTreeWidget()
        self.coll_tree.setStyleSheet(TREE_QSS)
        self.coll_tree.setHeaderHidden(True)
        self.coll_tree.itemClicked.connect(self._pick_collection)
        self.coll_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.coll_tree.customContextMenuRequested.connect(self._coll_menu)
        v.addWidget(self.coll_tree, 1)
        row = QHBoxLayout()
        b = _btn("Colección", "small", icon="plus")
        b.clicked.connect(lambda: self.new_collection([]))
        row.addWidget(b)
        b = _btn("Carpeta inteligente", "small", icon="plus")
        b.clicked.connect(self.new_smart)
        row.addWidget(b)
        v.addLayout(row)
        v.addWidget(_label("Una colección agrupa recursos a mano (puede tener subcolecciones); una carpeta "
                           "inteligente se llena sola con sus reglas.", "muted"))
        self.refresh_collections()
        return w

    def refresh_collections(self):
        self.coll_tree.clear()
        root = QTreeWidgetItem(["Toda la biblioteca"])
        root.setData(0, Qt.UserRole, ("all", ""))
        self.coll_tree.addTopLevelItem(root)

        def add(parent_item, parent_id):
            for c in self.lib.children(parent_id):
                it = QTreeWidgetItem([f"{c['name']}  ({len(self.lib.collection_items(c['id']))})"])
                it.setData(0, Qt.UserRole, ("coll", c["id"]))
                parent_item.addChild(it)
                add(it, c["id"])
        cols = QTreeWidgetItem(["Colecciones"])
        cols.setData(0, Qt.UserRole, ("none", ""))
        self.coll_tree.addTopLevelItem(cols)
        add(cols, None)
        sm = QTreeWidgetItem(["Carpetas inteligentes"])
        sm.setData(0, Qt.UserRole, ("none", ""))
        self.coll_tree.addTopLevelItem(sm)
        for s in self.lib.data["smart"]:
            it = QTreeWidgetItem([s["name"]])
            it.setData(0, Qt.UserRole, ("smart", s["id"]))
            sm.addChild(it)
        self.coll_tree.expandAll()

    def _pick_collection(self, it):
        kind, cid = it.data(0, Qt.UserRole)
        if kind == "none":
            return
        self.coll_id = cid if kind == "coll" else ""
        self.smart_id = cid if kind == "smart" else ""
        self.refresh_library()

    def _coll_menu(self, pos):
        it = self.coll_tree.itemAt(pos)
        if not it:
            return
        kind, cid = it.data(0, Qt.UserRole)
        m = QMenu(self)
        if kind == "coll":
            m.addAction("Nueva subcolección…", lambda: self.new_collection([], cid))
            m.addAction("Renombrar…", lambda: self._rename_coll(cid))
            m.addAction("Borrar la colección (no los recursos)", lambda: (self.lib.delete_collection(cid),
                                                                          self.refresh_collections()))
        elif kind == "smart":
            m.addAction("Borrar la carpeta inteligente", lambda: (self.lib.delete_smart(cid),
                                                                  self.refresh_collections()))
        else:
            return
        m.exec(self.coll_tree.mapToGlobal(pos))

    def _rename_coll(self, cid):
        c = self.lib.collection(cid)
        t, ok = QInputDialog.getText(self, "Colección", "Nombre:", text=c["name"])
        if ok and t.strip():
            c["name"] = t.strip()
            self.lib.save()
            self.refresh_collections()

    def new_collection(self, ids, parent=None):
        t, ok = QInputDialog.getText(self, "Nueva colección", "Nombre:")
        if ok and t.strip():
            self.lib.new_collection(t.strip(), parent, ids)
            self.refresh_collections()
            self.refresh_library()

    def new_smart(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Carpeta inteligente")
        f = QFormLayout(dlg)
        name = QLineEdit("Fotos favoritas")
        text = QLineEdit()
        kind = QComboBox()
        kind.addItem("Cualquiera", "")
        for k, n in FA.KINDS.items():
            kind.addItem(n, k)
        mod = QComboBox()
        mod.addItem("Cualquiera", "")
        for k, n in FA.MODULES.items():
            mod.addItem(n, k)
        tag = QComboBox()
        tag.setEditable(True)
        tag.addItems([""] + self.lib.tags())
        fav = QCheckBox("Solo favoritos")
        rating = QSpinBox()
        rating.setRange(0, 5)
        days = QSpinBox()
        days.setRange(0, 3650)
        days.setSuffix(" días (0 = siempre)")
        for lab, wd in (("Nombre", name), ("Texto", text), ("Tipo", kind), ("Módulo", mod), ("Etiqueta", tag),
                        ("", fav), ("Valoración mínima", rating), ("Añadidos en los últimos", days)):
            f.addRow(lab, wd)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() == QDialog.Accepted and name.text().strip():
            self.lib.new_smart(name.text().strip(), text=text.text(), kind=kind.currentData(),
                               module=mod.currentData(), tag=tag.currentText().strip(), favorite=fav.isChecked(),
                               min_rating=rating.value(), since_days=float(days.value()))
            self.refresh_collections()

    # ---------------------------------------------------------- páginas
    def _build_pages(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 8, 8, 8)
        self.pages_list = QListWidget()
        self.pages_list.setViewMode(QListWidget.IconMode)
        self.pages_list.setIconSize(QSize(110, 110))
        self.pages_list.setGridSize(QSize(124, 140))
        self.pages_list.setResizeMode(QListWidget.Adjust)
        self.pages_list.setMovement(QListWidget.Static)
        self.pages_list.currentRowChanged.connect(lambda r: r >= 0 and r != self.page and self.set_page(r))
        self.pages_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.pages_list.customContextMenuRequested.connect(self._page_menu)
        v.addWidget(self.pages_list, 1)
        g = QGridLayout()
        for n, (text, fn) in enumerate((("Añadir", lambda: self.add_page()),
                                        ("Duplicar", lambda: self.add_page(dup=True)),
                                        ("Subir", lambda: self.move_page(-1)), ("Bajar", lambda: self.move_page(1)),
                                        ("Borrar", self.delete_page), ("Maestra…", self.page_master))):
            b = _btn(text, "small")
            b.clicked.connect(fn)
            g.addWidget(b, n // 3, n % 3)
        v.addLayout(g)
        self.master_lbl = _label("", "meta")
        v.addWidget(self.master_lbl)
        b = _btn("Editar maestras…", "ghost", "Lo de la maestra sale en todas sus páginas (cabeceras, número)")
        b.clicked.connect(self.edit_masters)
        v.addWidget(b)
        b = _btn("Maquetar con fotos…", "ghost", "Las fotos elegidas en la biblioteca, por capítulos y con la "
                 "plantilla de página que menos recorta; rellena antes los marcos vacíos")
        b.clicked.connect(self.auto_layout)
        v.addWidget(b)
        return w

    def refresh_pages(self):
        if not self.doc:
            return
        self.pages_list.blockSignals(True)
        self.pages_list.clear()
        for i, pg in enumerate(self.doc["pages"]):
            m = FM.master(self.doc, pg.get("master"))
            label = pg.get("name") or str(FM.page_number(self.doc, i))
            it = QListWidgetItem(f"{label}" + (f" · {m['name'][:1]}" if m else ""))
            try:
                it.setIcon(QIcon(QPixmap.fromImage(FR.thumbnail(self.doc, i, self.cache, 110))))
            except Exception:
                pass
            self.pages_list.addItem(it)
        self.pages_list.setCurrentRow(self.page)
        self.pages_list.blockSignals(False)
        m = FM.master(self.doc, self.doc["pages"][self.page].get("master"))
        self.master_lbl.setText(f"Página {self.page + 1} de {len(self.doc['pages'])} · maestra: "
                                f"{m['name'] if m else 'ninguna'}")

    def set_page(self, i: int):
        if not self.doc:
            return
        self.page = max(0, min(i, len(self.doc["pages"]) - 1))
        self.canvas.sel = []
        self.pages_list.blockSignals(True)
        self.pages_list.setCurrentRow(self.page)
        self.pages_list.blockSignals(False)
        m = FM.master(self.doc, self.doc["pages"][self.page].get("master"))
        self.master_lbl.setText(f"Página {self.page + 1} de {len(self.doc['pages'])} · maestra: "
                                f"{m['name'] if m else 'ninguna'}")
        self.refresh_props()
        self.canvas.update()

    def add_page(self, dup: bool = False):
        i = FM.add_page(self.doc, self.page + 1, duplicate_of=self.page if dup else None)
        self.page = i
        self.commit("Duplicar página" if dup else "Añadir página")
        self.refresh_pages()

    def move_page(self, d: int):
        self.page = FM.move_page(self.doc, self.page, self.page + d)
        self.commit("Mover página")
        self.refresh_pages()

    def delete_page(self):
        if len(self.doc["pages"]) < 2:
            return
        FM.delete_page(self.doc, self.page)
        self.page = min(self.page, len(self.doc["pages"]) - 1)
        self.commit("Borrar página")
        self.refresh_pages()

    def page_master(self):
        names = ["(ninguna)"] + [m["name"] for m in self.doc["masters"]]
        t, ok = QInputDialog.getItem(self, "Maestra", "Maestra de esta página:", names, 0, False)
        if ok:
            m = next((m for m in self.doc["masters"] if m["name"] == t), None)
            self.doc["pages"][self.page]["master"] = m["id"] if m else None
            self.commit("Cambiar maestra")
            self.refresh_pages()

    def _page_menu(self, pos):
        m = QMenu(self)
        m.addAction("Renombrar…", self._rename_page)
        m.addAction("Sección…", self._page_section)
        m.addAction("Notas de la página…", self._page_notes)
        m.addAction("Avance automático al presentar…", self._page_advance)
        m.addAction("Combinar datos desde una hoja…", self.merge_dialog)
        m.addAction("Abrir esta página en Graphics", self.send_to_graphics)
        m.exec(self.pages_list.mapToGlobal(pos))

    def _rename_page(self):
        pg = self.doc["pages"][self.page]
        t, ok = QInputDialog.getText(self, "Página", "Nombre:", text=pg.get("name", ""))
        if ok:
            pg["name"] = t.strip()
            self.commit("Renombrar página")
            self.refresh_pages()

    def _page_section(self):
        pg = self.doc["pages"][self.page]
        t, ok = QInputDialog.getText(self, "Sección", "Sección (sale con {seccion}):", text=pg.get("section", ""))
        if ok:
            pg["section"] = t.strip()
            self.commit("Sección")

    def _page_notes(self):
        pg = self.doc["pages"][self.page]
        t, ok = QInputDialog.getMultiLineText(self, "Notas", "Notas de la página (no se imprimen):",
                                              pg.get("notes", ""))
        if ok:
            pg["notes"] = t
            self.commit("Notas")

    def _page_advance(self):
        pg = self.doc["pages"][self.page]
        v, ok = QInputDialog.getDouble(self, "Presentación", "Pasar a la siguiente tras (segundos; 0 = con la "
                                       "tecla o el clic):", float(pg.get("advance", 0)), 0, 3600, 1)
        if ok:
            pg["advance"] = v
            self.commit("Avance automático")

    def present(self, from_current: bool = False):
        """Presentación a pantalla completa (F5 desde el principio, Mayús+F5 desde esta página)."""
        if not self.doc:
            return
        self._presenter = Presenter(self, self.page if from_current else 0)
        self._presenter.showFullScreen()
        self._presenter.activateWindow()

    def edit_masters(self):
        """Las maestras se editan como páginas temporales: se copian a una página, se edita y se devuelven."""
        if not self.doc["masters"]:
            FM.add_master(self.doc)
        names = [m["name"] for m in self.doc["masters"]] + ["Nueva maestra…"]
        t, ok = QInputDialog.getItem(self, "Maestras", "Editar:", names, 0, False)
        if not ok:
            return
        m = FM.add_master(self.doc) if t == "Nueva maestra…" else next(m for m in self.doc["masters"]
                                                                      if m["name"] == t)
        tmp = {"id": "__master__", "name": f"[{m['name']}]", "master": None, "bg": m["bg"],
               "elements": m["elements"], "notes": "", "section": "", "_edit_master": m["id"]}
        self.doc["pages"].insert(0, tmp)
        self.page = 0
        self.refresh_pages()
        self.canvas.fit()
        box = QMessageBox(self)
        box.setWindowTitle("Editando la maestra")
        box.setText(f"Estás editando «{m['name']}» en el lienzo. Pulsa «Terminar» al acabar.")
        box.setModal(False)
        box.addButton("Terminar", QMessageBox.AcceptRole)

        def done():
            pg = next((p for p in self.doc["pages"] if p.get("_edit_master") == m["id"]), None)
            if pg:
                m["elements"], m["bg"] = pg["elements"], pg["bg"]
                self.doc["pages"].remove(pg)
            self.page = 0
            self.commit("Editar maestra")
            self.refresh_pages()
            self.canvas.update()
        box.finished.connect(lambda _: done())
        box.show()

    def auto_layout(self):
        """STORY: maquetar las fotos elegidas (capítulos por la hora, plantillas que menos recortan)."""
        import flow_story_ui as SU
        ids = [it.data(Qt.UserRole) for it in self.lib_list.selectedItems()]
        recs = [self.lib.assets[i] for i in ids if i in self.lib.assets]
        if not any(r.get("kind") in ("photo", "image") for r in recs):
            return QMessageBox.information(self, "Flow", "Elige primero las fotos en la biblioteca.")
        dlg = SU.StoryDialog(self, recs)
        if dlg.exec() != QDialog.Accepted:
            return
        start = self.page
        self.setCursor(Qt.WaitCursor)
        try:
            info = dlg.run()
        finally:
            self.unsetCursor()
        self.commit("Maquetar con fotos")
        self.refresh_pages()
        self.set_page(info["pages"][0] if info["pages"] else start)
        QMessageBox.information(self, "Flow", SU.story_summary(info))

    def send_to_graphics(self):
        d = FM.to_graphics(self.doc, [self.page])
        d["name"] = f"{self.doc['name']} · pág. {self.page + 1}"
        p = G.save(d, G.designs_dir(self.cfg_dir))
        QMessageBox.information(self, "Flow", f"Guardado en Graphics como «{d['name']}». Ábrelo desde «Mis "
                                              f"diseños» en Graphics.\n{p}")

    # ---------------------------------------------------------- elementos
    def _build_elements(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 8, 8, 8)
        v.addWidget(_label("AÑADIR", "blockTitle"))
        g = QGridLayout()
        items = (("Título", lambda: self.add_text("title")), ("Subtítulo", lambda: self.add_text("subtitle")),
                 ("Texto", lambda: self.add_text("body")), ("Rectángulo", lambda: self.add_shape("rect")),
                 ("Elipse", lambda: self.add_shape("ellipse")), ("Línea", lambda: self.add_shape("line")),
                 ("Triángulo", lambda: self.add_shape("triangle")), ("Estrella", lambda: self.add_shape("star")),
                 ("Marco de foto", self.add_frame), ("Número de pág.", self.add_page_number),
                 ("Columnas…", self.layout_dialog))
        for n, (t, fn) in enumerate(items):
            b = _btn(t, "small")
            b.clicked.connect(fn)
            g.addWidget(b, n // 2, n % 2)
        v.addLayout(g)
        v.addSpacing(8)
        v.addWidget(_label("TEXTO LARGO Y ARTÍCULOS", "blockTitle"))
        g = QGridLayout()
        items = (("Colocar texto…", "Un .txt, .md o .docx en las columnas de la página; sigue solo en páginas "
                                    "nuevas hasta que quepa todo", self.place_text_file),
                 ("Marco de artículo", "Marco de texto dentro de los márgenes que puede continuar en otros",
                  self.add_story_frame),
                 ("Enlazar marcos", "El texto corre de un marco al siguiente, en el orden en que los elegiste "
                                    "(o con el puerto ▸ de abajo a la derecha del marco)", self.link_selected),
                 ("Desenlazar", "Saca el marco elegido de su artículo: el texto pasa a los demás",
                  self.unlink_selected),
                 ("Continuar en páginas", "Añade páginas con marcos en columnas hasta que quepa el texto "
                                          "desbordado (+ rojo)", self.autoflow_selected),
                 ("Estilos de texto…", "Estilos de párrafo y de carácter del documento", self.styles_dialog),
                 ("Combinar datos…", "Una hoja (CSV o Excel) genera una versión por fila: {{Campo}} en los "
                                     "textos y «Campo de foto» en los marcos", self.merge_dialog))
        for n, (t, tip, fn) in enumerate(items):
            b = _btn(t, "small", tip)
            b.clicked.connect(fn)
            g.addWidget(b, n // 2, n % 2)
        v.addLayout(g)
        v.addSpacing(8)
        v.addWidget(_label("MARCA", "blockTitle"))
        import brand_panel as BPN       # el panel común de GRAPHICS, FLOW y VECTOR (D-325, D-329)
        self.brand_panel = BPN.BrandPanel(self, "flow", self.cfg_dir)
        v.addWidget(self.brand_panel)
        h = QHBoxLayout()
        self.brand_lbl = _label("", "meta")
        h.addWidget(self.brand_lbl, 1)
        b = _btn("Marcas…", "small", "Identidad visual: colores, tipografías y logotipos; aplicarla al documento",
                 "palette")
        b.clicked.connect(self.brand_dialog)
        h.addWidget(b)
        b = _btn("Comprobar", "small", "Colores y fuentes del documento contra la marca (no cambia nada hasta "
                 "que pides corregir)", "check")
        b.clicked.connect(self.check_brand)
        h.addWidget(b)
        v.addLayout(h)
        v.addSpacing(8)
        v.addWidget(_label("DIAGRAMA", "blockTitle"))
        h = QHBoxLayout()
        self.conn_style = QComboBox()
        for k, n in FM.CONNECTOR_STYLES.items():
            self.conn_style.addItem(n, k)
        self.conn_style.setCurrentIndex(1)
        h.addWidget(self.conn_style)
        b = _btn("Conectar", "small", "Une los dos elementos seleccionados (el primero que elegiste → el segundo). "
                                       "El conector los sigue al moverlos.")
        b.clicked.connect(self.connect_selected)
        h.addWidget(b)
        b = _btn("Encadenar", "small", "Une los seleccionados en orden, de arriba abajo y de izquierda a derecha")
        b.clicked.connect(lambda: self.connect_selected(chain=True))
        h.addWidget(b)
        v.addLayout(h)
        v.addSpacing(8)
        v.addWidget(_label("CAPAS TÉCNICAS (no se imprimen con el arte)", "blockTitle"))
        g = QGridLayout()
        tech = (("Corte rectangular", lambda: self.add_tech("cut", "rect")),
                ("Corte redondeado", lambda: self.add_tech("cut", "rect", True)),
                ("Corte elíptico", lambda: self.add_tech("cut", "ellipse")),
                ("Contorno de la imagen", self.add_cut_contour),
                ("Hendido vertical", lambda: self.add_tech_line("crease", "v")),
                ("Plegado vertical", lambda: self.add_tech_line("fold", "v")),
                ("Perforado horizontal", lambda: self.add_tech_line("perf", "h")),
                ("Taladro Ø 5 mm", self.add_drill),
                ("Guía horizontal", lambda: self.add_tech_line("guide", "h")),
                ("Cubierta de álbum…", self.add_cover),
                ("Troquel redondeado", lambda: FPU.add_die(self)),
                ("Dobladillo…", lambda: FPU.add_hem(self) if self._tech_ok() else None),
                ("Ojales…", lambda: FPU.add_eyelets(self) if self._tech_ok() else None),
                ("Espejo (vinilo por dentro)", lambda: FPU.toggle_mirror(self)),
                ("Distancia de lectura…", lambda: FPU.set_view_distance(self)))
        for n, (t, fn) in enumerate(tech):
            b = _btn(t, "small")
            b.clicked.connect(fn)
            g.addWidget(b, n // 2, n % 2)
        v.addLayout(g)
        v.addSpacing(8)
        FPU.add_campaign_block(self, v)
        FX.add_sections(self, v)
        v.addStretch(1)
        return w

    # ---------------------------------------------------------- texto largo
    def _story_sel(self):
        el = self._sel1()
        return (el, FT.story_of(self.doc, el)) if el and el.get("type") == "text" else (el, None)

    def place_text_file(self, path: str | None = None):
        if not self.doc:
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Colocar texto", "", "Texto (*.txt *.md *.markdown *.docx)")
        if not path:
            return
        try:
            text, runs = FT.read_text_file(path)
        except Exception as ex:
            return QMessageBox.warning(self, "Flow", f"No se pudo leer el texto:\n{ex}")
        if not text.strip():
            return QMessageBox.information(self, "Flow", "El archivo no tiene texto.")
        before = len(self.doc["pages"])
        st = FT.place_story(self.doc, self.page, text, runs)
        self.canvas.sel = st["frames"][:1]
        self.commit("Colocar texto")
        self.refresh_pages()
        self.refresh_props()
        self.canvas.update()
        added = len(self.doc["pages"]) - before
        if added:
            QMessageBox.information(self, "Flow", f"El texto continúa en {added} página(s) nueva(s)"
                                    + (", pero aún no cabe todo (+ rojo)." if st.get("overflow") else "."))

    def add_story_frame(self):
        if not self.doc:
            return
        w, h = FM.page_size(self.doc, self.doc["pages"][self.page])
        t, r, b, l = FM.margins(self.doc, self.page)
        cols = FM.column_guides(self.doc, self.page)
        x0, x1 = cols[0] if cols else (l, w - r)
        _, fr = FT.new_story(self.doc, self.page, "Escribe o coloca aquí el texto del artículo.", x0, t, x1 - x0,
                             h - t - b)
        self._added(fr, "Marco de artículo")

    def link_selected(self):
        if not self.doc:
            return
        order = {i: n for n, i in enumerate(self.canvas.sel)}
        ids = [e["id"] for e in sorted(self.canvas.selected(), key=lambda e: order.get(e["id"], 0))
               if e.get("type") == "text"]
        if len(ids) < 2:
            return QMessageBox.information(self, "Flow", "Elige dos o más marcos de texto (Mayús+clic), en el orden "
                                                         "en que debe correr el texto. Entre páginas: usa el "
                                                         "puerto ▸ del marco y haz clic en el otro.")
        try:
            FT.link_frames(self.doc, ids)
        except ValueError as ex:
            return QMessageBox.information(self, "Flow", str(ex))
        self.commit("Enlazar marcos")
        self.refresh_props()
        self.canvas.update()

    def unlink_selected(self):
        el, story = self._story_sel()
        if not story:
            return QMessageBox.information(self, "Flow", "Elige un marco enlazado.")
        FT.unlink_frame(self.doc, el["id"])
        self.commit("Desenlazar marco")
        self.refresh_props()
        self.canvas.update()

    def autoflow_selected(self):
        el, story = self._story_sel()
        stories = [story] if story else FT.overflowing(self.doc)
        if not stories:
            return QMessageBox.information(self, "Flow", "No hay texto desbordado.")
        added = sum(FT.autoflow(self.doc, st["id"]) for st in stories)
        self.commit("Continuar texto en páginas nuevas")
        self.refresh_pages()
        self.refresh_props()
        self.canvas.update()
        left = [st for st in stories if st.get("overflow")]
        QMessageBox.information(self, "Flow", f"{added} página(s) añadida(s)."
                                + (" Aún queda texto: un marco es demasiado pequeño para una línea." if left else ""))

    def merge_dialog(self):
        if not self.doc:
            return
        self.save_now()
        dlg = MergeDialog(self)
        if dlg.exec() and dlg.result_doc is not None:
            doc = dlg.result_doc
            self.load_doc(doc, FS.doc_path(self.cfg_dir, doc["id"]))
            self.save_now()
            if dlg.warnings:
                QMessageBox.information(self, "Combinar datos", "\n".join(dlg.warnings[:15])
                                        + (f"\n… y {len(dlg.warnings) - 15} más" if len(dlg.warnings) > 15 else ""))

    def styles_dialog(self):
        if self.doc:
            dlg = TextStylesDialog(self)
            dlg.exec()
            if dlg.changed:
                self.commit("Estilos de texto")
            self.refresh_props()
            self.canvas.update()

    def edit_story(self):
        el, story = self._story_sel()
        if not story:
            return
        dlg = StoryEditor(self, story)
        if dlg.exec():
            text, runs = dlg.result_text()
            FT.set_story_text(self.doc, story, text, runs)
            FX.store_notes(self.doc, story, dlg.notes)
            if dlg.pstyle() != story.get("pstyle", ""):
                FT.set_para_style(self.doc, story, dlg.pstyle() or None)
            self.commit("Editar artículo")
            self.refresh_props()
            self.canvas.update()

    def _set_pstyle(self):
        if self._loading:
            return
        sid = self.p_pstyle.currentData()
        for el in self.canvas.selected():
            if el.get("type") == "text":
                FT.set_para_style(self.doc, FT.story_of(self.doc, el) or el, sid or None)
        self.commit("Estilo de párrafo")
        self.refresh_props()
        self.canvas.update()

    def _clear_over(self):
        for el in self.canvas.selected():
            if el.get("type") == "text":
                FT.clear_overrides(self.doc, FT.story_of(self.doc, el) or el)
        self.commit("Volver al estilo")
        self.refresh_props()
        self.canvas.update()

    def brand_dialog(self):
        if self.doc:
            BrandDialog(self).exec()
            self.refresh_brand()

    def check_brand(self):
        """«Comprobar marca»: el documento contra su marca (o la activa) con `brandcheck_ui`."""
        import brandcheck_ui as BCK
        self._brand_check = BCK.for_flow(self)
        return self._brand_check

    def refresh_brand(self):
        if getattr(self, "brand_panel", None) is not None and not getattr(self, "_brand_refreshing", False):
            self._brand_refreshing = True
            try:
                self.brand_panel.refresh()
            finally:
                self._brand_refreshing = False
        b = (self.doc or {}).get("brand") or {}
        if not hasattr(self, "brand_lbl"):
            return
        text, tip = (f"Marca: {b['name']}" if b.get("name") else "Sin marca aplicada"), ""
        if b.get("id"):
            import brand_core.model as BKM
            import brand_core.store as BKS
            cur = BKS.load(self.cfg_dir, b["id"])
            late = BKM.stale(b, cur) if cur else []
            if late:   # la marca cambió después de aplicarla: se avisa, no se reaplica sola
                text += "  ·  ⚠ cambió"
                tip = ("Desde que se aplicó han cambiado: " + ", ".join(BKM.AREAS[k] for k in late)
                       + ". «Marcas…» → «Aplicar al documento» la pone al día (Ctrl+Z lo deshace).")
        self.brand_lbl.setText(text)
        self.brand_lbl.setToolTip(tip)

    def connect_selected(self, chain: bool = False):
        if not self.doc:
            return
        sel = [e for e in self.canvas.selected() if e.get("type") != "connector"]
        if len(sel) < 2 or (len(sel) > 2 and not chain):
            return QMessageBox.information(self, "Flow", "Selecciona dos elementos (Mayús+clic) para unirlos"
                                           + (", o varios para encadenarlos." if chain else "."))
        if chain:
            sel.sort(key=lambda e: (round(G.bbox(e)[1] / 40), G.bbox(e)[0]))
        else:   # en el orden en que se eligieron
            order = {i: n for n, i in enumerate(self.canvas.sel)}
            sel.sort(key=lambda e: order.get(e["id"], 0))
        new = []
        for a, b in zip(sel, sel[1:]):
            c = FM.add_connector(self.doc, self.page, a["id"], b["id"], self.conn_style.currentData())
            new.append(c["id"])
        self.canvas.sel = new[-1:]
        self.commit("Conectar")
        self.refresh_props()
        self.canvas.update()

    def _center_el(self, el):
        w, h = FM.page_size(self.doc, self.doc["pages"][self.page])
        el["x"], el["y"] = (w - el["w"]) / 2, (h - el["h"]) / 2

    def add_text(self, role):
        el = FM.add_text(self.doc, self.page, {"title": "Título", "subtitle": "Subtítulo"}.get(role, "Texto"), role)
        self._added(el, "Añadir texto")

    def add_shape(self, kind):
        self._added(FM.add_shape(self.doc, self.page, kind), "Añadir forma")

    def add_frame(self):
        w, h = FM.page_size(self.doc, self.doc["pages"][self.page])
        self._added(FM.add_frame(self.doc, self.page, w * 0.2, h * 0.2, w * 0.6, h * 0.45), "Añadir marco")

    def add_page_number(self):
        el = FM.add_text(self.doc, self.page, "{pagina}", "body")
        w, h = FM.page_size(self.doc, self.doc["pages"][self.page])
        t, r, b, l = FM.margins(self.doc, self.page)
        el.update(x=l, w=w - l - r, y=h - max(b, h * 0.05))
        self._added(el, "Número de página")

    def _added(self, el, label):
        self.canvas.sel = [el["id"]]
        self.commit(label)
        self.refresh_props()
        self.canvas.update()

    def _tech_ok(self) -> bool:
        if self.doc.get("unit") != "mm" and "production" not in self.doc:
            return QMessageBox.question(self, "Flow", "Este documento es para pantalla (px). ¿Añadir capas técnicas "
                                        "igualmente?") == QMessageBox.Yes
        return True

    def add_tech(self, kind, shape, round_=False):
        if not self._tech_ok():
            return
        w, h = FM.page_size(self.doc, self.doc["pages"][self.page])
        m = min(w, h) * 0.1
        el = PR.add_tech_shape(self.doc, self.page, kind, shape, m, m, w - 2 * m, h - 2 * m,
                               radius=min(w, h) * 0.05 if round_ else 0.0)
        self._added(el, f"Añadir {PR.TECH[kind][0].lower()}")

    def add_tech_line(self, kind, axis):
        if not self._tech_ok():
            return
        w, h = FM.page_size(self.doc, self.doc["pages"][self.page])
        self._added(PR.add_tech_line(self.doc, self.page, kind, axis, (w if axis == "v" else h) / 2),
                    f"Añadir {PR.TECH[kind][0].lower()}")

    def add_drill(self):
        if not self._tech_ok():
            return
        d = PR.mm_to_px(self.doc, 5.0)
        m = PR.mm_to_px(self.doc, 8.0)
        self._added(PR.add_tech_shape(self.doc, self.page, "drill", "ellipse", m, m, d, d), "Añadir taladro")

    def add_cut_contour(self):
        sel = [e for e in self.canvas.selected() if e["type"] == "image"]
        if not sel:
            return QMessageBox.information(self, "Flow", "Elige una imagen con transparencia (PNG).")
        off, ok = QInputDialog.getDouble(self, "Contorno de corte", "Distancia a la figura (mm):", 2.0, 0, 20, 1)
        if not ok:
            return
        el = PR.cut_contour_from_image(self.doc, self.page, sel[0], self.cache, off)
        if not el:
            return QMessageBox.information(self, "Flow", "Esa imagen no tiene transparencia de la que sacar el "
                                                         "contorno.")
        self._added(el, "Contorno de corte")

    def add_cover(self):
        prof = self.profiles.get(PR.spec(self.doc).get("profile", PR.GENERIC_ID))
        try:
            lay = PR.cover_layout(prof, *PR.trim_mm(self.doc, 0, real=False), len(self.doc["pages"]))
        except ValueError as e:
            return QMessageBox.warning(self, "Flow", f"{e}.\nEl lomo depende del papel y la encuadernación de tu "
                                                     "fabricante: complétalos en Exportar › Fabricante.")
        if QMessageBox.question(self, "Cubierta", f"Cubierta de {lay['w']:.1f}×{lay['h']:.1f} mm con lomo de "
                                f"{lay['spine']:.2f} mm ({len(self.doc['pages'])} páginas, perfil "
                                f"«{prof['name']}»). ¿Añadirla al principio?") != QMessageBox.Yes:
            return
        PR.add_cover(self.doc, prof)
        self.page = 0
        self.commit("Añadir cubierta")
        self.refresh_pages()
        self.canvas.fit()

    def layout_dialog(self):
        lay = self.doc["layout"]
        unit = self.doc.get("unit", "px")
        cv = (lambda v: G.px_to_mm(v, self.doc["dpi"])) if unit == "mm" else (lambda v: v)
        back = (lambda v: G.mm_to_px(v, self.doc["dpi"])) if unit == "mm" else (lambda v: v)
        dlg = QDialog(self)
        dlg.setWindowTitle("Márgenes, columnas y cuadrícula")
        f = QFormLayout(dlg)
        spins = []
        for lab, val in zip(("Arriba", "Exterior", "Abajo", "Interior"), lay["margins"]):
            s = QDoubleSpinBox()
            s.setRange(0, 100000)
            s.setDecimals(1)
            s.setSuffix(f" {unit}")
            s.setValue(cv(val))
            spins.append(s)
            f.addRow(lab, s)
        cols = QSpinBox()
        cols.setRange(1, 24)
        cols.setValue(int(lay.get("columns", 1)))
        gut = QDoubleSpinBox()
        gut.setRange(0, 10000)
        gut.setSuffix(f" {unit}")
        gut.setValue(cv(lay.get("gutter", 0)))
        bleed = QDoubleSpinBox()
        bleed.setRange(0, 10000)
        bleed.setSuffix(f" {unit}")
        bleed.setValue(cv(lay.get("bleed", 0)))
        grid = QDoubleSpinBox()
        grid.setRange(0.1, 10000)
        grid.setSuffix(f" {unit}")
        grid.setValue(cv(lay["grid"].get("size", 10)))
        snapgrid = QCheckBox("Pegar a la cuadrícula")
        snapgrid.setChecked(bool(lay["grid"].get("snap")))
        num = QSpinBox()
        num.setRange(-1000, 100000)
        num.setValue(int(lay.get("number_from", 1)))
        first = QCheckBox("La primera página va sola a la derecha (portada)")
        first.setChecked(bool(lay.get("first_right", True)))
        for lab, wd in (("Columnas", cols), ("Medianil", gut), ("Sangrado", bleed), ("Cuadrícula", grid),
                        ("", snapgrid), ("Numerar desde", num), ("", first)):
            f.addRow(lab, wd)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        lay["margins"] = [round(back(s.value()), 2) for s in spins]
        lay["columns"], lay["gutter"], lay["bleed"] = cols.value(), round(back(gut.value()), 2), round(
            back(bleed.value()), 2)
        lay["grid"]["size"], lay["grid"]["snap"] = round(back(grid.value()), 2), snapgrid.isChecked()
        lay["number_from"], lay["first_right"] = num.value(), first.isChecked()
        if "production" in self.doc:
            sp = PR.spec(self.doc)
            sp["bleed_mm"] = round(PR.px_to_mm(self.doc, lay["bleed"]) * float(sp.get("scale", 1)), 2)
        self.commit("Márgenes y columnas")
        self.refresh_pages()

    # ---------------------------------------------------------- propiedades
    def _build_props(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)
        self.p_title = _label("Página", "blockTitle")
        v.addWidget(self.p_title)
        f = QFormLayout()
        self.p_geo = {}
        for k in ("x", "y", "w", "h"):
            s = QDoubleSpinBox()
            s.setRange(-1e6, 1e6)
            s.setDecimals(2)
            s.editingFinished.connect(lambda k=k: self._set_geo(k))
            self.p_geo[k] = s
        self.p_rot = QDoubleSpinBox()
        self.p_rot.setRange(-360, 360)
        self.p_rot.setSuffix(" °")
        self.p_rot.editingFinished.connect(lambda: self._set_prop("rot", self.p_rot.value(), "Girar"))
        self.p_op = QSpinBox()
        self.p_op.setRange(0, 100)
        self.p_op.setSuffix(" %")
        self.p_op.editingFinished.connect(lambda: self._set_prop("opacity", self.p_op.value() / 100, "Opacidad"))
        rowxy = QHBoxLayout()
        rowxy.addWidget(self.p_geo["x"])
        rowxy.addWidget(self.p_geo["y"])
        rowwh = QHBoxLayout()
        rowwh.addWidget(self.p_geo["w"])
        rowwh.addWidget(self.p_geo["h"])
        f.addRow("X · Y", rowxy)
        f.addRow("Ancho · alto", rowwh)
        f.addRow("Giro", self.p_rot)
        f.addRow("Opacidad", self.p_op)
        self.wrap_row = QWidget()
        wr = QHBoxLayout(self.wrap_row)
        wr.setContentsMargins(0, 0, 0, 0)
        self.p_wrap = QComboBox()
        for k, n in FT.WRAP_MODES.items():
            self.p_wrap.addItem(n, k)
        self.p_wrap.setToolTip("Los textos de la página rodean este objeto (la forma: elipses y marcos redondos)")
        self.p_wrap.activated.connect(lambda _: self._set_prop("wrap", self.p_wrap.currentData() or None,
                                                               "Texto alrededor"))
        self.p_wgap = QDoubleSpinBox()
        self.p_wgap.setRange(0, 5000)
        self.p_wgap.setDecimals(1)
        self.p_wgap.setToolTip("Separación entre el objeto y el texto")
        self.p_wgap.editingFinished.connect(self._set_wrap_gap)
        wr.addWidget(self.p_wrap, 1)
        wr.addWidget(self.p_wgap)
        f.addRow("Texto alrededor", self.wrap_row)
        v.addLayout(f)
        # texto
        self.text_box = QFrame()
        tf = QFormLayout(self.text_box)
        tf.setContentsMargins(0, 0, 0, 0)
        self.p_text = QPlainTextEdit()
        self.p_text.setMaximumHeight(80)
        self.p_text.setStyleSheet("QPlainTextEdit { background: #151925; color: #d9dce6; border: 1px solid #1f2534; "
                                  "border-radius: 4px; }")
        self.p_text.textChanged.connect(self._text_changed)
        self.p_font = QFontComboBox()
        self.p_font.currentFontChanged.connect(lambda f: self._set_prop("font", f.family(), "Fuente"))
        self.p_size = QDoubleSpinBox()
        self.p_size.setRange(1, 5000)
        self.p_size.setSuffix(" px")
        self.p_size.editingFinished.connect(lambda: self._set_text_size())
        self.p_bold = UI.chip("N")
        self.p_bold.toggled.connect(lambda on: self._set_prop("bold", on, "Negrita"))
        self.p_italic = UI.chip("K")
        self.p_italic.toggled.connect(lambda on: self._set_prop("italic", on, "Cursiva"))
        self.p_align = QComboBox()
        for k, n in (("left", "Izquierda"), ("center", "Centro"), ("right", "Derecha"), ("justify", "Justificado")):
            self.p_align.addItem(n, k)
        self.p_align.activated.connect(lambda _: self._set_prop("align", self.p_align.currentData(), "Alinear texto"))
        self.p_color = QPushButton()
        self.p_color.clicked.connect(lambda: self._pick_color("color"))
        rb = QHBoxLayout()
        rb.addWidget(self.p_bold)
        rb.addWidget(self.p_italic)
        rb.addWidget(self.p_color)
        ps = QHBoxLayout()
        self.p_pstyle = QComboBox()
        self.p_pstyle.setToolTip("Estilo de párrafo. Cambiar el estilo cambia todos los textos que lo usan; "
                                 "lo que cambies a mano queda como modificación (+)")
        self.p_pstyle.activated.connect(lambda _: self._set_pstyle())
        self.p_reset = _btn("↺", "small", "Quitar las modificaciones a mano: volver al estilo")
        self.p_reset.setFixedWidth(30)
        self.p_reset.clicked.connect(self._clear_over)
        b = _btn("…", "small", "Estilos de texto del documento")
        b.setFixedWidth(30)
        b.clicked.connect(self.styles_dialog)
        ps.addWidget(self.p_pstyle, 1)
        ps.addWidget(self.p_reset)
        ps.addWidget(b)
        self.story_row = QWidget()
        sr = QHBoxLayout(self.story_row)
        sr.setContentsMargins(0, 0, 0, 0)
        self.p_story = _label("", "meta")
        self.p_story.setWordWrap(True)
        b = _btn("Editar artículo…", "small", "Todo el texto del artículo, con estilos de carácter (doble clic)")
        b.clicked.connect(self.edit_story)
        sr.addWidget(self.p_story, 1)
        sr.addWidget(b)
        tf.addRow("Párrafo", ps)
        tf.addRow(self.story_row)
        tf.addRow(self.p_text)
        tf.addRow("Fuente", self.p_font)
        tf.addRow("Tamaño", self.p_size)
        tf.addRow("Estilo", rb)
        tf.addRow("Alineación", self.p_align)
        v.addWidget(self.text_box)
        # forma
        self.shape_box = QFrame()
        sf = QFormLayout(self.shape_box)
        sf.setContentsMargins(0, 0, 0, 0)
        self.p_fill = QPushButton()
        self.p_fill.clicked.connect(lambda: self._pick_color("fill"))
        self.p_stroke = QPushButton()
        self.p_stroke.clicked.connect(lambda: self._pick_color("stroke"))
        self.p_sw = QDoubleSpinBox()
        self.p_sw.setRange(0, 1000)
        self.p_sw.editingFinished.connect(lambda: self._set_prop("stroke_w", self.p_sw.value(), "Grosor"))
        self.p_radius = QDoubleSpinBox()
        self.p_radius.setRange(0, 100000)
        self.p_radius.editingFinished.connect(lambda: self._set_prop("radius", self.p_radius.value(), "Esquinas"))
        sf.addRow("Relleno", self.p_fill)
        sf.addRow("Borde", self.p_stroke)
        sf.addRow("Grosor", self.p_sw)
        sf.addRow("Esquinas", self.p_radius)
        v.addWidget(self.shape_box)
        # conector
        self.conn_box = QFrame()
        cf = QFormLayout(self.conn_box)
        cf.setContentsMargins(0, 0, 0, 0)
        self.p_cstyle = QComboBox()
        for k, n in FM.CONNECTOR_STYLES.items():
            self.p_cstyle.addItem(n, k)
        self.p_cstyle.currentIndexChanged.connect(
            lambda _: self._set_conn("style", self.p_cstyle.currentData(), "Estilo del conector"))
        self.p_cstroke = QPushButton()
        self.p_cstroke.clicked.connect(lambda: self._pick_color("stroke"))
        self.p_csw = QDoubleSpinBox()
        self.p_csw.setRange(0.5, 200)
        self.p_csw.editingFinished.connect(lambda: self._set_conn("stroke_w", self.p_csw.value(), "Grosor"))
        arrows = QHBoxLayout()
        self.p_ca0 = QCheckBox("Inicio")
        self.p_ca0.toggled.connect(lambda on: self._set_conn("arrow_start", on, "Flecha"))
        self.p_ca1 = QCheckBox("Fin")
        self.p_ca1.toggled.connect(lambda on: self._set_conn("arrow_end", on, "Flecha"))
        self.p_cdash = QCheckBox("Discontinuo")
        self.p_cdash.toggled.connect(lambda on: self._set_conn("dash", on, "Discontinuo"))
        for b in (self.p_ca0, self.p_ca1, self.p_cdash):
            arrows.addWidget(b)
        self.p_clabel = QLineEdit()
        self.p_clabel.setPlaceholderText("Etiqueta (opcional)")
        self.p_clabel.editingFinished.connect(lambda: self._set_conn("label", self.p_clabel.text(), "Etiqueta"))
        b = _btn("Invertir sentido", "small")
        b.clicked.connect(self._flip_conn)
        cf.addRow("Estilo", self.p_cstyle)
        cf.addRow("Color", self.p_cstroke)
        cf.addRow("Grosor", self.p_csw)
        cf.addRow("Flechas", arrows)
        cf.addRow("Etiqueta", self.p_clabel)
        cf.addRow("", b)
        v.addWidget(self.conn_box)
        # imagen / recurso
        self.asset_box = QFrame()
        af = QVBoxLayout(self.asset_box)
        af.setContentsMargins(0, 0, 0, 0)
        self.p_asset = _label("", "meta")
        af.addWidget(self.p_asset)
        self.p_zoom = QDoubleSpinBox()
        self.p_zoom.setRange(1, 10)
        self.p_zoom.setSingleStep(0.1)
        self.p_zoom.setPrefix("Zoom ×")
        self.p_zoom.editingFinished.connect(lambda: self._set_prop("zoom", self.p_zoom.value(), "Encuadre"))
        af.addWidget(self.p_zoom)
        row = QHBoxLayout()
        self.b_update_link = _btn("Actualizar vínculo", "small")
        self.b_update_link.clicked.connect(self.update_link)
        self.b_relink = _btn("Reemplazar…", "small")
        self.b_relink.clicked.connect(self.relink)
        self.b_embed = _btn("Incrustar", "small", "Copiar el archivo dentro del documento")
        self.b_embed.clicked.connect(self.embed)
        for b in (self.b_update_link, self.b_relink, self.b_embed):
            row.addWidget(b)
        af.addLayout(row)
        self.p_field = QLineEdit()
        self.p_field.setPlaceholderText("Campo de foto (combinar datos)")
        self.p_field.setToolTip("Columna de la hoja con la foto de cada registro (ruta relativa a la hoja o completa)")
        self.p_field.editingFinished.connect(
            lambda: self._set_prop("field", self.p_field.text().strip() or None, "Campo de foto"))
        af.addWidget(self.p_field)
        v.addWidget(self.asset_box)
        # alinear y ordenar
        v.addWidget(_label("ALINEAR Y ORDENAR", "blockTitle"))
        g = QGridLayout()
        for n, (t, fn) in enumerate((("⇤", lambda: self.align("left")), ("↔", lambda: self.align("hcenter")),
                                     ("⇥", lambda: self.align("right")), ("⤒", lambda: self.align("top")),
                                     ("↕", lambda: self.align("vcenter")), ("⤓", lambda: self.align("bottom")),
                                     ("Repartir ↔", lambda: self.distribute("h")),
                                     ("Repartir ↕", lambda: self.distribute("v")),
                                     ("Al frente", lambda: self.order("front")), ("Al fondo", lambda: self.order("back")),
                                     ("Agrupar", self.group_sel), ("Desagrupar", self.ungroup_sel))):
            b = _btn(t, "small")
            b.clicked.connect(fn)
            g.addWidget(b, n // 3, n % 3)
        v.addLayout(g)
        self.c_margins = QCheckBox("Un elemento: alinear a los márgenes")
        v.addWidget(self.c_margins)
        # capas de la página
        v.addWidget(_label("CAPAS DE LA PÁGINA", "blockTitle"))
        self.layers = QListWidget()
        self.layers.setMinimumHeight(140)
        self.layers.itemClicked.connect(self._pick_layer)
        self.layers.itemChanged.connect(self._layer_visible)
        v.addWidget(self.layers)
        # página
        v.addWidget(_label("PÁGINA Y DOCUMENTO", "blockTitle"))
        row = QHBoxLayout()
        self.p_bg = _btn("Fondo", "small")
        self.p_bg.clicked.connect(self._page_bg)
        row.addWidget(self.p_bg)
        b = _btn("Vínculos", "small", "Comprobar archivos enlazados cambiados o perdidos")
        b.clicked.connect(lambda: self.check_links(False))
        row.addWidget(b)
        v.addLayout(row)
        self.doc_info = _label("", "meta")
        v.addWidget(self.doc_info)
        v.addStretch(1)
        return w

    def _compact(self):
        from PySide6.QtWidgets import QAbstractSpinBox, QSizePolicy
        for sb in self.findChildren(QAbstractSpinBox):
            sb.setMinimumWidth(56)
            sb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.p_font.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def _sel1(self):
        s = self.canvas.selected()
        return s[0] if len(s) == 1 else None

    def refresh_props(self):
        if not self.doc:
            return
        self._loading = True
        el = self._sel1()
        sel = self.canvas.selected()
        unit = self.doc.get("unit", "px")
        cv = (lambda v: G.px_to_mm(v, self.doc["dpi"])) if unit == "mm" else (lambda v: v)
        for k, s in self.p_geo.items():
            s.setSuffix(f" {unit}")
            s.setEnabled(el is not None)
            s.setValue(cv(el[k]) if el else 0)
        self.p_rot.setEnabled(el is not None)
        self.p_op.setEnabled(bool(sel))
        self.p_rot.setValue(el.get("rot", 0.0) if el else 0)
        self.p_op.setValue(round(float(sel[0].get("opacity", 1.0)) * 100) if sel else 100)
        can_wrap = bool(el and el["type"] not in ("text", "connector"))
        self.wrap_row.setEnabled(can_wrap)
        if can_wrap:
            self.p_wrap.setCurrentIndex(max(0, self.p_wrap.findData(el.get("wrap") or "")))
            self.p_wgap.setSuffix(f" {unit}")
            self.p_wgap.setValue(cv(FT.wrap_gap(self.doc, el)))
            self.p_wgap.setEnabled(bool(el.get("wrap")))
        is_text = bool(el and el["type"] == "text")
        self.text_box.setVisible(is_text)
        if is_text:
            story = FT.story_of(self.doc, el)
            target = story or el
            self.p_pstyle.clear()
            self.p_pstyle.addItem("— Sin estilo —", "")
            for st in FT.styles(self.doc)["para"]:
                mod = target.get("pstyle") == st["id"] and target.get("over")
                self.p_pstyle.addItem(st["name"] + (" +" if mod else ""), st["id"])
            self.p_pstyle.setCurrentIndex(max(0, self.p_pstyle.findData(target.get("pstyle", ""))))
            self.p_reset.setEnabled(bool(target.get("pstyle") and target.get("over")))
            self.story_row.setVisible(bool(story))
            self.p_text.setVisible(not story)
            if story:
                k = story["frames"].index(el["id"]) + 1
                self.p_story.setText(f"Marco {k} de {len(story['frames'])} del artículo · "
                                     f"{len(story.get('text', '').split())} palabras"
                                     + (" · <span style='color:#e5484d'>texto desbordado</span>"
                                        if story.get("overflow") else ""))
            elif self.p_text.toPlainText() != el.get("text", ""):
                self.p_text.setPlainText(el.get("text", ""))
            self.p_font.setCurrentFont(QFont(el.get("font", "Segoe UI")))
            self.p_size.setValue(float(el.get("size", 12)))
            self.p_bold.setChecked(bool(el.get("bold")))
            self.p_italic.setChecked(bool(el.get("italic")))
            self.p_align.setCurrentIndex(max(0, self.p_align.findData(el.get("align", "left"))))
            self._swatch(self.p_color, el.get("color", "#000000"))
        is_shape = bool(el and el["type"] == "shape")
        self.shape_box.setVisible(is_shape)
        if is_shape:
            self._swatch(self.p_fill, el.get("fill", ""))
            self._swatch(self.p_stroke, el.get("stroke", ""))
            self.p_sw.setValue(float(el.get("stroke_w", 0)))
            self.p_radius.setValue(float(el.get("radius", 0)))
        is_conn = bool(el and el["type"] == "connector")
        self.conn_box.setVisible(is_conn)
        if is_conn:
            self.p_cstyle.setCurrentIndex(max(0, self.p_cstyle.findData(el.get("style", "elbow"))))
            self._swatch(self.p_cstroke, el.get("stroke", "#05070F"))
            self.p_csw.setValue(float(el.get("stroke_w", 3)))
            self.p_ca0.setChecked(bool(el.get("arrow_start")))
            self.p_ca1.setChecked(bool(el.get("arrow_end", True)))
            self.p_cdash.setChecked(bool(el.get("dash")))
            self.p_clabel.setText(el.get("label", ""))
        for s in (*self.p_geo.values(), self.p_rot):
            s.setEnabled(s.isEnabled() and not is_conn)
        rec = self.doc["assets"].get((el or {}).get("asset") or "")
        is_img = bool(el and el["type"] == "image")
        self.asset_box.setVisible(is_img)
        if is_img:
            self.p_field.setText(el.get("field") or "")
            if rec:
                st = FA.link_status(rec)
                self.p_asset.setText(f"{rec['name']}\n{FA.MODULES.get(rec['module'], '')} · "
                                     f"{FA.KINDS.get(rec['kind'], '')} · "
                                     + {"ok": "vínculo al día", "modified": "⚠ cambió en su módulo",
                                        "missing": "✖ falta el archivo"}[st]
                                     + (" · incrustado" if rec.get("embedded") else ""))
                self.b_update_link.setEnabled(st == "modified")
            else:
                self.p_asset.setText("Marco vacío: arrastra aquí un recurso de la biblioteca.")
                self.b_update_link.setEnabled(False)
            self.p_zoom.setValue(float(el.get("zoom", 1.0)))
        self.p_title.setText({"text": "TEXTO", "shape": "FORMA", "image": "IMAGEN / RECURSO", "vector": "TRAZADO",
                              "connector": "CONECTOR"}
                             .get(el["type"], "ELEMENTO") + (f" · {PR.TECH[el['tech']][0]}" if el.get("tech") else "")
                             if el else (f"{len(sel)} ELEMENTOS" if sel else "PÁGINA"))
        self.layers.blockSignals(True)
        self.layers.clear()
        for e in reversed(self.doc["pages"][self.page]["elements"]):
            it = QListWidgetItem(("⚙ " if e.get("tech") else "") + G.layer_name(e))
            it.setData(Qt.UserRole, e["id"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked if e.get("hidden") else Qt.Checked)
            it.setSelected(e["id"] in self.canvas.sel)
            self.layers.addItem(it)
        self.layers.blockSignals(False)
        st = FM.stats(self.doc)
        extra = ""
        if "production" in self.doc:
            sp = PR.spec(self.doc)
            tw, th = PR.trim_mm(self.doc, self.page)
            extra = (f"\n{sp.get('product', '')}: {tw:.1f}×{th:.1f} mm reales"
                     + (f" (1:{float(sp['scale']):g})" if float(sp.get("scale", 1)) != 1 else "")
                     + f"\nFabricante: {self.profiles.get(sp.get('profile', PR.GENERIC_ID))['name']}")
        self.doc_info.setText(f"{st['pages']} páginas · {st['elements']} elementos · {st['assets']} recursos"
                              + extra)
        self._loading = False

    def _swatch(self, b: QPushButton, col: str):
        transparent = not col or (len(col) == 9 and col.endswith("00"))
        b.setText("Sin color" if transparent else col)
        b.setStyleSheet("" if transparent else f"background: {col[:7]}; color: "
                                               f"{'#000' if QColor(col[:7]).lightness() > 140 else '#fff'};")

    def _set_geo(self, k):
        el = self._sel1()
        if not el or self._loading:
            return
        v = self.p_geo[k].value()
        el[k] = G.mm_to_px(v, self.doc["dpi"]) if self.doc.get("unit") == "mm" else v
        self.commit("Posición y tamaño")
        self.canvas.update()

    def _set_prop(self, k, v, label):
        if self._loading:
            return
        for el in self.canvas.selected():
            if k in ("font", "bold", "italic", "align", "color") and el["type"] != "text":
                continue
            if el["type"] == "text" and k in FT.PARA_KEYS:
                story = FT.story_of(self.doc, el)
                FT.set_text_prop(self.doc, story or el, k, v)   # con estilo: queda como modificación
                if story:
                    continue
            else:
                el[k] = v
            if el["type"] == "text":
                el["h"] = max(el["h"], G.text_height(el))
        self.commit(label, k)
        self.refresh_props()
        self.canvas.update()

    def _set_conn(self, k, v, label):
        if self._loading:
            return
        for el in self.canvas.selected():
            if el["type"] == "connector":
                el[k] = v
        self.commit(label, "conn-" + k)
        self.canvas.update()

    def _flip_conn(self):
        for el in self.canvas.selected():
            if el["type"] == "connector":
                el["from"], el["to"] = el["to"], el["from"]
        self.commit("Invertir conector")
        self.canvas.update()

    def _set_wrap_gap(self):
        if self._loading:
            return
        v = self.p_wgap.value()
        if self.doc.get("unit") == "mm":
            v = G.mm_to_px(v, self.doc["dpi"])
        self._set_prop("wrap_gap", round(v, 2), "Separación del texto")

    def _set_text_size(self):
        self._set_prop("size", self.p_size.value(), "Tamaño de texto")

    def _text_changed(self):
        el = self._sel1()
        if self._loading or not el or el["type"] != "text":
            return
        G.set_runs(el, None)
        el["text"] = self.p_text.toPlainText()
        el["h"] = max(el["h"], G.text_height(el))
        self.commit("Editar texto", "text:" + el["id"])
        self.canvas.update()

    def _pick_color(self, key):
        sel = self.canvas.selected()
        if not sel:
            return
        cur = sel[0].get(key) or "#000000"
        for n, col in enumerate(((self.doc or {}).get("brand") or {}).get("colors", [])[:16]):
            QColorDialog.setCustomColor(n, QColor(col[:7]))     # la paleta de la marca, a mano
        c = QColorDialog.getColor(QColor(cur[:7]), self, "Color", QColorDialog.ShowAlphaChannel)
        if c.isValid():
            self._set_prop(key, c.name() if c.alpha() == 255 else c.name() + f"{c.alpha():02X}", "Color")
            self.refresh_props()

    def _page_bg(self):
        pg = self.doc["pages"][self.page]
        c = QColorDialog.getColor(QColor(pg.get("bg", "#FFFFFF")[:7]), self, "Fondo de la página")
        if c.isValid():
            pg["bg"] = c.name()
            self.commit("Fondo")
            self.canvas.update()

    def _pick_layer(self, it):
        eid = it.data(Qt.UserRole)
        self.canvas.sel = FM.with_group(self.doc["pages"][self.page], [eid])
        self.canvas.update()
        self.refresh_props()

    def _layer_visible(self, it):
        _, el = FM.find(self.doc, it.data(Qt.UserRole))
        if el:
            el["hidden"] = it.checkState() != Qt.Checked
            self.commit("Mostrar u ocultar")
            self.canvas.update()

    def align(self, how):
        if self.canvas.sel:
            FM.align(self.doc, self.page, self.canvas.sel, how, self.c_margins.isChecked())
            self.commit("Alinear")
            self.canvas.update()
            self.refresh_props()

    def distribute(self, axis):
        if len(self.canvas.sel) >= 3:
            FM.distribute(self.doc, self.page, self.canvas.sel, axis)
            self.commit("Repartir")
            self.canvas.update()

    def order(self, how):
        if self.canvas.sel:
            FM.reorder(self.doc["pages"][self.page], self.canvas.sel, how)
            self.commit("Orden")
            self.canvas.update()
            self.refresh_props()

    def group_sel(self):
        if self.doc and len(self.canvas.sel) > 1:
            FM.group(self.doc["pages"][self.page], self.canvas.sel)
            self.commit("Agrupar")

    def ungroup_sel(self):
        if self.doc and self.canvas.sel:
            FM.ungroup(self.doc["pages"][self.page], self.canvas.sel)
            self.commit("Desagrupar")

    def duplicate_sel(self):
        if not self.doc or not self.canvas.sel:
            return
        pg = self.doc["pages"][self.page]
        d = 20 / max(self.canvas.scale, 1e-6)
        copies = copy.deepcopy(self.canvas.selected())
        FM.remap_ids(copies)
        new = []
        for c in copies:
            c["x"] += d
            c["y"] += d
            pg["elements"].append(c)
            new.append(c["id"])
        self.canvas.sel = new
        self.commit("Duplicar")
        self.canvas.update()

    # ---------------------------------------------------------- recursos en el documento
    def convert_to_vector(self, rec: dict):
        """Una foto de la biblioteca → diálogo común «Convertir en vector» (AI Core). El SVG queda en la biblioteca
        (con su origen) y, con «Colocar en la página», se coloca como recurso vectorial enlazado."""
        import vectorize_ui as VU
        from ai_core.vectorize import get_engine
        acts = (("place", "Colocar en la página"),) if self.doc else ()
        action, job_id = VU.convert_to_vector(self, rec["path"], "flow", acts, name=rec.get("name") or "",
                                              origin={"path": rec["path"], "asset": rec.get("id")})
        if action != "place" or not job_id:
            self.refresh_library()
            return
        try:
            new = get_engine().import_as(job_id, "library", name=os.path.splitext(rec.get("name") or "")[0],
                                         library=self.lib)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Convertir en vector", str(e))
            return
        self.refresh_library()
        self.place_asset(new)

    def place_asset(self, rec: dict, at: QPointF | None = None, target: dict | None = None):
        if not self.doc:
            return
        if rec["kind"] in ("video", "font"):
            return QMessageBox.information(self, "Flow", "Los vídeos y las tipografías se organizan en la "
                                                         "biblioteca; colocarlos en páginas llega en una fase "
                                                         "siguiente.")
        FA.place(self.doc, rec)
        is_raster = rec["kind"] in ("photo", "image")
        if target is not None:   # rellenar un marco
            target["asset"] = rec["id"]
            target["path"] = rec["path"] if is_raster else ""
            target["name"] = rec["name"]
            self.canvas.sel = [target["id"]]
            self.commit("Rellenar marco")
            self.canvas.update()
            self.refresh_props()
            return
        w, h = FM.page_size(self.doc, self.doc["pages"][self.page])
        aspect = 1.5
        if is_raster:
            iw, ih = self.cache.full_size(rec["path"])
            aspect = iw / ih if iw and ih else 1.5
        else:
            hit = FR.linked(rec["path"])
            if hit:
                aspect = hit[2][2] / max(hit[2][3], 1e-6)
        bw = w * 0.5
        bh = bw / aspect
        if bh > h * 0.6:
            bh = h * 0.6
            bw = bh * aspect
        x, y = ((at.x() - bw / 2, at.y() - bh / 2) if at is not None else ((w - bw) / 2, (h - bh) / 2))
        el = FM.add_frame(self.doc, self.page, x, y, bw, bh, asset=rec["id"],
                          path=rec["path"] if is_raster else "", name=rec["name"])
        self._added(el, "Colocar recurso")

    def open_asset(self, el: dict):
        """Doble clic en un recurso del lienzo: abrirlo en su módulo. Al volver, Flow avisa de que el vínculo cambió
        y se actualiza con «Actualizar vínculo»."""
        rec = self.doc["assets"].get(el.get("asset") or "")
        if not rec or not self.open_in:
            return
        if not os.path.exists(rec["path"]):
            return QMessageBox.information(self, "Flow", f"Falta el archivo:\n{rec['path']}\nUsa «Reemplazar».")
        tg = open_targets(rec)
        if tg:
            self.save_on_leave()
            self.open_in(tg[0][0], rec["path"])

    def check_links(self, quiet: bool = False):
        if not self.doc:
            return
        bad = FA.check_links(self.doc)
        if not bad:
            if not quiet:
                QMessageBox.information(self, "Flow", "Todos los vínculos están al día.")
            return
        mod = [a for a, s in bad.items() if s == "modified"]
        miss = [a for a, s in bad.items() if s == "missing"]
        names = lambda ids: "\n".join("· " + self.doc["assets"][a]["name"] for a in ids[:12])
        msg = ""
        if mod:
            msg += f"Han cambiado en su módulo ({len(mod)}):\n{names(mod)}\n\n"
        if miss:
            msg += f"Faltan ({len(miss)}):\n{names(miss)}\n\n"
        if mod:
            r = QMessageBox.question(self, "Recursos vinculados", msg + "¿Actualizar los que han cambiado?")
            if r == QMessageBox.Yes:
                for a in mod:
                    FA.update_link(self.doc, a)
                self.commit("Actualizar vínculos")
                self.canvas.update()
        elif not quiet or miss:
            QMessageBox.warning(self, "Recursos vinculados", msg + "Usa «Reemplazar…» en cada imagen.")

    def update_link(self):
        el = self._sel1()
        if el and el.get("asset"):
            FA.update_link(self.doc, el["asset"])
            self.commit("Actualizar vínculo")
            self.refresh_props()
            self.canvas.update()

    def relink(self):
        el = self._sel1()
        if not el:
            return
        p, _ = QFileDialog.getOpenFileName(self, "Reemplazar recurso")
        if not p:
            return
        if el.get("asset") and el["asset"] in self.doc["assets"]:
            FA.relink(self.doc, el["asset"], p)
        else:
            rec = self.lib.add(FA.asset_record(p))
            return self.place_asset(rec, target=el)
        self.commit("Reemplazar recurso")
        self.refresh_props()
        self.canvas.update()

    def embed(self):
        el = self._sel1()
        if el and el.get("asset") in self.doc["assets"]:
            folder = os.path.join(FS.root(self.cfg_dir), "recursos", self.doc["id"])
            FA.embed(self.doc, el["asset"], folder)
            self.commit("Incrustar recurso")
            self.refresh_props()

    # ---------------------------------------------------------- historial y guardado
    def commit(self, label: str, key: str = ""):
        if not self.doc or not self.hist:
            return
        for pg in self.doc["pages"]:
            if any(e.get("type") == "connector" for e in pg["elements"]):
                FM.refresh_connectors(pg)
        FX.after_change(self)
        if self.doc.get("stories") or FT.has_wraps(self.doc):
            FT.reflow(self.doc)
        if self.hist.commit(self.doc, label, key or None):
            FX.refresh(self)
            self._update_state()
            self.autosave_timer.start()
            if label not in ("Mover", "Cambiar tamaño", "Editar texto"):
                QTimer.singleShot(0, self._refresh_current_thumb)

    def _refresh_current_thumb(self):
        if self.doc and self.page < self.pages_list.count():
            try:
                self.pages_list.item(self.page).setIcon(
                    QIcon(QPixmap.fromImage(FR.thumbnail(self.doc, self.page, self.cache, 110))))
            except Exception:
                pass

    def _update_state(self):
        if not self.hist:
            return
        self.b_undo.setEnabled(self.hist.can_undo())
        self.b_redo.setEnabled(self.hist.can_redo())
        self.b_undo.setToolTip(f"Deshacer «{self.hist.next_undo()}» (Ctrl+Z)" if self.hist.can_undo() else "Deshacer")
        self.b_redo.setToolTip(f"Rehacer «{self.hist.next_redo()}» (Ctrl+Y)" if self.hist.can_redo() else "Rehacer")
        self.state_lbl.setText("Cambios sin guardar" if self.hist.dirty() else "Guardado")

    def _restore(self, doc):
        if doc is None:
            return
        shares = self.doc.get("shares")     # lo compartido en Drive no se deshace (perdería los ids de Drive)
        self.doc.clear()
        self.doc.update(doc)
        if shares is not None:
            self.doc["shares"] = shares
        self.page = min(self.page, len(self.doc["pages"]) - 1)
        ids = {e["id"] for e in self.doc["pages"][self.page]["elements"]}
        self.canvas.sel = [i for i in self.canvas.sel if i in ids]
        self.refresh_pages()
        self.refresh_props()
        self._update_state()
        FX.refresh(self)
        self.autosave_timer.start()
        self.canvas.update()

    def undo(self):
        if self.hist:
            self._restore(self.hist.undo())

    def redo(self):
        if self.hist:
            self._restore(self.hist.redo())

    def _autosave(self):
        if self.doc and self.hist and self.hist.dirty():
            try:
                FS.autosave(self.cfg_dir, self.doc, self.path)
                self.state_lbl.setText("Cambios sin guardar · autoguardado " + time.strftime("%H:%M:%S"))
            except OSError as e:
                self.state_lbl.setText(f"No se pudo autoguardar: {e}")

    def save_now(self):
        if not self.doc:
            return
        try:
            self.path = FS.save(self.cfg_dir, self.doc, self.path or None)
            self.hist.mark_saved()
            self._update_state()
        except OSError as e:
            QMessageBox.warning(self, "Flow", f"No se pudo guardar:\n{e}")

    def versions_menu(self):
        if not self.doc:
            return
        self.save_now()
        m = QMenu(self)
        m.addAction("Guardar versión con nombre…", self._named_version)
        vs = FS.versions(self.cfg_dir, self.doc["id"])
        if vs:
            m.addSeparator()
            for v in vs[:20]:
                t = time.strftime("%d/%m %H:%M", time.localtime(v["time"]))
                m.addAction(f"Volver a {t} · {v['pages']} pág." + (f" · {v['label']}" if v["label"] else ""),
                            lambda p=v["path"]: self._restore_version(p))
        m.exec(self.cursor().pos())

    def _named_version(self):
        t, ok = QInputDialog.getText(self, "Versión", "Nombre de la versión (p. ej. «Enviada al cliente»):")
        if ok and t.strip():
            FS.snapshot(self.cfg_dir, self.doc, t.strip())

    def _restore_version(self, path):
        if QMessageBox.question(self, "Flow", "¿Volver a esa versión? Lo actual queda como versión y se puede "
                                "deshacer.") != QMessageBox.Yes:
            return
        FS.snapshot(self.cfg_dir, self.doc, "Antes de restaurar")
        doc = FS.restore_version(path)
        doc["id"] = self.doc["id"]
        shares = self.doc.get("shares")     # lo compartido en Drive no se deshace (perdería los ids de Drive)
        self.doc.clear()
        self.doc.update(doc)
        if shares is not None:
            self.doc["shares"] = shares
        self.commit("Restaurar versión")
        self._restore(self.doc)

    def _rename(self):
        if self.doc and self.name_edit.text().strip() and self.name_edit.text() != self.doc.get("name"):
            self.doc["name"] = self.name_edit.text().strip()
            self.commit("Renombrar")

    def _toggle_spreads(self, on):
        self.show_spreads = on
        if self.doc:
            self.canvas.fit()

    def _layout_set(self, group, key, val):
        if self.doc:
            self.doc["layout"][group][key] = val
            self.canvas.update()

    # ---------------------------------------------------------- preflight y exportar
    def _profile(self) -> dict:
        return self.profiles.get(PR.spec(self.doc).get("profile", PR.GENERIC_ID)) if self.doc else PR.generic_profile()

    def preflight_dialog(self, target: str = "pdf", ask: bool = True) -> bool:
        """Muestra el preflight. Devuelve True si el usuario quiere seguir (o no hay errores)."""
        if not self.doc:
            return False
        if self.hist.dirty():
            self.save_now()
        issues = PR.preflight(self.doc, self._profile(), self.cache, target, fonts=FX.fonts_available(self.doc)) \
            + FX.extra_issues(self.doc, target)
        s = PR.summary(issues)
        dlg = QDialog(self)
        dlg.setWindowTitle("Preflight")
        dlg.resize(640, 480)
        v = QVBoxLayout(dlg)
        v.addWidget(_label(f"<b>{s[PR.ERROR]} errores · {s[PR.WARNING]} avisos · {s[PR.INFO]} recomendaciones"
                           f"</b><br>Perfil: {self._profile()['name']}. Nada se corrige solo: decide tú cada "
                           "cambio.", ""))
        lst = QListWidget()
        col = {PR.ERROR: "#e5484d", PR.WARNING: "#e8b04a", PR.INFO: "#8a90a2"}
        for it in issues:
            li = QListWidgetItem(f"{PR.LEVELS[it['level']]}: {it['message']}")
            li.setForeground(QColor(col[it["level"]]))
            li.setData(Qt.UserRole, (it.get("page"), it.get("element")))
            lst.addItem(li)
        if not issues:
            lst.addItem("Sin incidencias.")

        def go(li):
            pg, eid = li.data(Qt.UserRole) or (None, None)
            if pg is not None:
                self.set_page(pg)
                if eid:
                    self.canvas.sel = [eid]
                    self.refresh_props()
                    self.canvas.update()
        lst.itemDoubleClicked.connect(go)
        v.addWidget(lst, 1)
        bb = QDialogButtonBox()
        b_go = bb.addButton("Continuar" if s[PR.ERROR] == 0 else "Continuar a pesar de los errores",
                            QDialogButtonBox.AcceptRole)
        bb.addButton("Cerrar", QDialogButtonBox.RejectRole)
        b_go.setVisible(ask)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        return dlg.exec() == QDialog.Accepted

    def export_dialog(self):
        if not self.doc:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Exportar y entregar")
        f = QFormLayout(dlg)
        fmt = QComboBox()
        for k, n in PR.EXPORTS.items():
            fmt.addItem(n, k)
            if k not in PR.AVAILABLE:
                fmt.model().item(fmt.count() - 1).setEnabled(False)
        fmt.insertItem(0, "Entrega para web y redes (JPG sRGB)…", "delivery")
        fmt.addItem(FX.EPUB_NAME, FX.EPUB_KEY)
        fmt.addItem(FPU.NAME, FPU.KEY)
        import free_export_ui as FEU
        for i in range(fmt.count()):      # versión gratuita (D-274): imprenta, taller y vector se ven, con su motivo
            why = _free_blocked(fmt.itemData(i))
            if why:
                fmt.setItemText(i, fmt.itemText(i) + FEU.SUFFIX)
                fmt.setItemData(i, why, Qt.ToolTipRole)
        fmt.setCurrentIndex(1)
        prof = QComboBox()
        for p in self.profiles.all():
            prof.addItem(p["name"], p["id"])
        prof.setCurrentIndex(max(0, prof.findData(PR.spec(self.doc).get("profile", PR.GENERIC_ID))))
        b_prof = _btn("Editar perfiles de fabricante…", "small")
        b_prof.clicked.connect(lambda: (self.profiles_dialog(), dlg.reject()))
        pages = QLineEdit()
        pages.setPlaceholderText(f"Todas (1–{len(self.doc['pages'])}); o p. ej. 1,3-5")
        scale = QDoubleSpinBox()
        scale.setRange(0.1, 8)
        scale.setValue(1.0)
        scale.setPrefix("×")
        assets = QCheckBox("Incluir copia de los recursos enlazados (paquete)")
        f.addRow("Formato", fmt)
        f.addRow("Fabricante", prof)
        f.addRow("", b_prof)
        f.addRow("Páginas", pages)
        f.addRow("Escala (imagen)", scale)
        f.addRow("", assets)
        f.addRow(_label("PDF/X: no se ofrece hasta poder validarlo de forma independiente. El PDF de imprenta "
                        "lleva TrimBox/BleedBox, fuentes incrustadas y se comprueba al escribirlo.", "muted"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        PR.spec(self.doc)["profile"] = prof.currentData()
        self.commit("Fabricante")
        kind = fmt.currentData()
        idx = _parse_pages(pages.text(), len(self.doc["pages"]))
        why = _free_blocked(kind)
        if why:
            return FEU._show(self, "Versión gratuita", why, ["Entendido"])
        if not FEU.ask(self, "flow"):
            return
        if kind == "delivery":
            return self.delivery_dialog(idx)
        if kind == FX.EPUB_KEY:
            return FX.export_epub(self, idx)
        if kind == FPU.KEY:
            if not self.preflight_dialog("pdf"):
                return
            return FPU.export(self, idx, self._profile())
        if kind in ("pdf", "zip", "tiff") and not self.preflight_dialog(kind if kind != "zip" else "pdf"):
            return
        profile = self._profile()
        base = self.doc.get("name") or "documento"
        try:
            if kind == "zip":
                d = QFileDialog.getExistingDirectory(self, "Carpeta para el paquete de producción")
                if not d:
                    return
                folder = os.path.join(d, base + "_produccion")
                fmts = [x for x in ("pdf", "tiff", "jpg") if x in profile.get("formats", [])] or ["pdf"]
                r = PR.export_package(self.doc, folder, self.cache, profile, assets.isChecked(), fmts)
                FX.package_fonts(self, r, folder)
                FX.note_exports(self, [r.get("zip")])
                return QMessageBox.information(self, "Flow", f"Paquete listo:\n{r['zip']}\n\n"
                                                             f"{len(r['files'])} archivos. Informe en preflight.txt.")
            ext = {"pdf": "pdf", "svg": "svg", "eps": "eps", "tiff": "tif", "png": "png", "jpg": "jpg",
                   "dxf": "dxf"}[kind]
            path, _ = QFileDialog.getSaveFileName(self, "Exportar", os.path.join(os.path.expanduser("~"),
                                                                                 f"{base}.{ext}"), f"*.{ext}")
            if not path:
                return
            if kind == "pdf":
                r = PR.export_print_pdf(self.doc, path, self.cache, profile, pages=idx)
                FX.note_exports(self, [path])
                msg = (f"PDF de {r['pages']} páginas · {r['fonts_embedded']} fuentes incrustadas · "
                       f"TrimBox {'sí' if all(r['trim_pt']) else 'no'} · estructura "
                       f"{'correcta' if r['ok'] else 'con errores: ' + '; '.join(r['errors'])}")
                if r.get("cmyk_note"):
                    msg += "\n\n⚠ " + r["cmyk_note"]
            elif kind in ("dxf", "eps") or (kind == "svg" and any(PR.tech_elements(self.doc, i) for i in idx)
                                             and QMessageBox.question(self, "SVG", "¿Exportar las capas técnicas "
                                                                      "(corte, hendido…) en lugar del arte?")
                                             == QMessageBox.Yes):
                fn = {"dxf": PR.export_tech_dxf, "eps": PR.export_tech_eps, "svg": PR.export_tech_svg}[kind]
                outs = []
                for i in idx:
                    if PR.tech_elements(self.doc, i):
                        p = path if len(idx) == 1 else _numbered(path, i)
                        fn(self.doc, i, p, profile)
                        outs.append(p)
                FX.note_exports(self, outs)
                msg = f"{len(outs)} archivo(s) de capas técnicas." if outs else "No hay capas técnicas en esas páginas."
            else:
                outs = []
                icc = PR.spec(self.doc).get("icc") or profile.get("icc")
                for i in idx:
                    p = path if len(idx) == 1 else _numbered(path, i)
                    if kind == "svg":
                        FR.export_svg(self.doc, i, p, self.cache)
                    else:
                        FR.export_raster(self.doc, i, p, self.cache, scale.value(),
                                         cmyk=kind == "tiff" and profile.get("color") == "cmyk",
                                         icc=icc if kind in ("tiff", "jpg") and profile.get("color") == "cmyk"
                                         and icc else "")
                    outs.append(p)
                FX.note_exports(self, outs)
                msg = f"{len(outs)} archivo(s) exportados."
            QMessageBox.information(self, "Flow", msg)
        except Exception as e:
            QMessageBox.warning(self, "Flow", f"No se pudo exportar:\n{e}")

    # ================================================================ compartir (GALLERY / REVIEW por Drive)
    def _build_share(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 8, 8, 8)
        v.addWidget(_label("Galerías para que el cliente elija y revisiones de las páginas para que apruebe o pida "
                           "cambios, en una carpeta de tu Google Drive. El cliente comenta cada archivo en Drive "
                           "(con su cuenta de Google) y aquí lees, respondes y resuelves.", "muted"))
        h = QHBoxLayout()
        self.sh_drive = _label("", "meta")
        h.addWidget(self.sh_drive, 1)
        self.sh_connect = _btn("Conectar", "small", "Conectar Google Drive (se abre el navegador)", "cloud")
        self.sh_connect.clicked.connect(self.drive_connect)
        h.addWidget(self.sh_connect)
        v.addLayout(h)
        h = QHBoxLayout()
        self.sh_combo = QComboBox()
        self.sh_combo.currentIndexChanged.connect(lambda _: self.refresh_share_items())
        h.addWidget(self.sh_combo, 1)
        b = _btn("Nueva", "small", "Nueva galería o revisión", "plus")
        m = QMenu(b)
        m.addAction("Galería con las fotos seleccionadas (o las que se ven) de la biblioteca",
                    lambda: self.new_share("gallery"))
        m.addAction("Revisión de las páginas del documento", lambda: self.new_share("review"))
        b.setMenu(m)
        h.addWidget(b)
        v.addLayout(h)
        g = QGridLayout()
        self.sh_publish = _btn("Publicar / actualizar", "primary", "Sube lo nuevo y lo que cambió (mismo archivo: "
                                                                    "se conservan el enlace y los comentarios)",
                               "cloud")
        self.sh_publish.clicked.connect(self.publish_share)
        self.sh_sync = _btn("Comentarios", "", "Trae los comentarios del cliente desde Drive", "sync")
        self.sh_sync.clicked.connect(self.sync_share)
        self.sh_open = _btn("Abrir", "small", "Abrir la carpeta compartida en el navegador", "open")
        self.sh_open.clicked.connect(self.open_share)
        self.sh_copy = _btn("Copiar", "small", "Copiar el enlace para enviárselo al cliente", "paste")
        self.sh_copy.clicked.connect(self.copy_share_link)
        self.sh_more = _btn("Más", "small", "", "menu")
        self.sh_more.clicked.connect(self._share_more)
        g.addWidget(self.sh_publish, 0, 0, 1, 2)
        g.addWidget(self.sh_sync, 0, 2)
        g.addWidget(self.sh_open, 1, 0)
        g.addWidget(self.sh_copy, 1, 1)
        g.addWidget(self.sh_more, 1, 2)
        v.addLayout(g)
        self.sh_info = _label("", "meta")
        v.addWidget(self.sh_info)
        self.sh_tree = QTreeWidget()
        self.sh_tree.setStyleSheet(TREE_QSS)
        self.sh_tree.setHeaderLabels(["Archivo", "Estado", "💬"])
        self.sh_tree.setRootIsDecorated(False)
        self.sh_tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        hd = self.sh_tree.header()
        hd.setStretchLastSection(False)
        hd.setSectionResizeMode(0, hd.ResizeMode.Stretch)
        hd.setSectionResizeMode(1, hd.ResizeMode.ResizeToContents)
        hd.setSectionResizeMode(2, hd.ResizeMode.ResizeToContents)
        self.sh_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.sh_tree.customContextMenuRequested.connect(self._share_item_menu)
        self.sh_tree.currentItemChanged.connect(lambda *_: self.refresh_share_comments())
        self.sh_tree.itemDoubleClicked.connect(lambda *_: self._share_goto())
        v.addWidget(self.sh_tree, 2)
        self.sh_comments = QListWidget()
        self.sh_comments.setWordWrap(True)
        self.sh_comments.setStyleSheet(f"QListWidget::item {{ color: {T.TEXT}; padding: 6px 4px; "
                                       f"border-bottom: 1px solid {T.LINE}; }}")
        v.addWidget(self.sh_comments, 2)
        self.sh_reply = QLineEdit()
        self.sh_reply.setPlaceholderText("Responder al comentario elegido…")
        self.sh_reply.returnPressed.connect(self.reply_share)
        v.addWidget(self.sh_reply)
        h = QHBoxLayout()
        h.addStretch(1)
        self.sh_resolve = QCheckBox("Resolver")
        self.sh_resolve.setToolTip("Marca el comentario como resuelto en Drive (un cambio resuelto deja de contar)")
        h.addWidget(self.sh_resolve)
        b = _btn("Responder", "small")
        b.clicked.connect(self.reply_share)
        h.addWidget(b)
        v.addLayout(h)
        self._sh_busy = False
        return w

    def _drive(self):
        if not hasattr(self, "_gdrive"):
            import drive as gdrive
            self._gdrive = gdrive.Drive(self.cfg_dir)
        return self._gdrive

    def _cur_share(self) -> dict | None:
        if not self.doc or self.sh_combo.currentIndex() < 0:
            return None
        return SH.share(self.doc, self.sh_combo.currentData())

    def refresh_shares(self, select: str = ""):
        if not hasattr(self, "sh_combo"):
            return
        d = self._drive()
        self.sh_drive.setText("Google Drive conectado ✓" if d.connected() else "Google Drive sin conectar")
        self.sh_connect.setText("Desconectar" if d.connected() else "Conectar")
        cur = select or (self.sh_combo.currentData() or "")
        self.sh_combo.blockSignals(True)
        self.sh_combo.clear()
        for s in SH.shares(self.doc or {}):
            self.sh_combo.addItem(f"{SH.KINDS[s['kind']]} · {s['name']}", s["id"])
        i = self.sh_combo.findData(cur)
        self.sh_combo.setCurrentIndex(i if i >= 0 else self.sh_combo.count() - 1)
        self.sh_combo.blockSignals(False)
        self.refresh_share_items()

    def _share_enable(self):
        s = self._cur_share()
        busy = self._sh_busy
        self.sh_publish.setEnabled(bool(s) and not busy)
        self.sh_sync.setEnabled(bool(s and s["items"]) and not busy)
        self.sh_open.setEnabled(bool(s and s.get("link")))
        self.sh_copy.setEnabled(bool(s and s.get("link")))
        self.sh_more.setEnabled(bool(s) and not busy)

    def refresh_share_items(self):
        s = self._cur_share()
        self.sh_tree.clear()
        self._share_enable()
        if not s:
            self.sh_info.setText("Crea una galería o una revisión con «Nueva».")
            self.sh_comments.clear()
            return
        when = lambda t: time.strftime("%d/%m %H:%M", time.localtime(t)) if t else "nunca"   # noqa: E731
        state = ("compartida (cualquiera con el enlace puede comentar)" if s.get("shared") else
                 "sin compartir" if s.get("published") else "sin publicar")
        import share_core as SC
        off = SC.mark_off_text(s)
        self.sh_info.setText(f"{SH.summary_text(s) if s['items'] else 'Sin archivos todavía'}\n{state} · publicada "
                             f"{when(s.get('published'))} · comentarios leídos {when(s.get('synced'))}"
                             + (f"\n{off}" if off else ""))
        colors = {"approved": "#4ADE80", "changes": "#F87171", "noted": "#FBBF24", "pending": "#8A93A6"}
        for it in s["items"]:
            st = SH.item_status(s, it)
            cs = SH.item_comments(s, it)
            label = SH.status_label(s, st) + (" (a mano)" if it.get("manual") else "")
            row = QTreeWidgetItem([it["name"], label, str(len(cs)) if cs else ""])
            row.setForeground(1, QColor(colors[st]))
            row.setData(0, Qt.UserRole, it["key"])
            row.setToolTip(0, it.get("src") or it["name"])
            self.sh_tree.addTopLevelItem(row)
        self.refresh_share_comments()

    def _share_item(self) -> dict | None:
        s, row = self._cur_share(), self.sh_tree.currentItem()
        if not s or not row:
            return None
        key = row.data(0, Qt.UserRole)
        return next((it for it in s["items"] if it["key"] == key), None)

    def refresh_share_comments(self):
        self.sh_comments.clear()
        s, it = self._cur_share(), self._share_item()
        if not s or not it:
            return
        FX.mark_seen(self, s, it.get("file_id"))
        for c in sorted(SH.item_comments(s, it), key=lambda c: c["time"]):
            lines = [f"{'✓ ' if c['resolved'] else ''}{c['author'] or 'Cliente'} · {c['time'][:16].replace('T', ' ')}"
                     f" · {SH.VERDICTS[c['verdict']]}", c["text"]]
            lines += [f"   ↳ {'Tú' if r['me'] else r['author']}: {r['text']}" for r in c["replies"]]
            li = QListWidgetItem("\n".join(lines))
            li.setData(Qt.UserRole, (it["file_id"], c["id"]))
            if c["resolved"]:
                li.setForeground(QColor("#8A93A6"))
            self.sh_comments.addItem(li)
        if self.sh_comments.count():
            self.sh_comments.setCurrentRow(self.sh_comments.count() - 1)

    def _share_changed(self, s: dict | None = None, label: str = "Compartir"):
        """Guarda la compartición en el documento (los ids de Drive no deben perderse: se guarda ya)."""
        if s is not None:
            self.doc["shares"] = [s if x["id"] == s["id"] else x for x in SH.shares(self.doc)]
        self.commit(label)
        self.save_now()
        self.refresh_shares(s["id"] if s else "")

    def _busy(self, on: bool, text: str = ""):
        self._sh_busy = on
        if text:
            self.sh_info.setText(text)
        self._share_enable()

    def drive_connect(self):
        d = self._drive()
        if d.connected():
            if QMessageBox.question(self, "Flow", "¿Desconectar Google Drive? Lo ya compartido sigue en Drive."
                                    ) == QMessageBox.Yes:
                d.disconnect()
                self.refresh_shares()
            return
        if not d.has_client():
            found = d.find_downloaded_client()
            if not found:
                QMessageBox.information(self, "Flow", "Falta la credencial de Google («App de escritorio»). Se "
                                        "configura una vez en Events: ⚙ › Nube › Conectar Google Drive (te guía "
                                        "paso a paso). También puedes elegir aquí el client_secret….json.")
                found, _ = QFileDialog.getOpenFileName(self, "Credencial de Google", os.path.expanduser("~"),
                                                       "client_secret*.json (*.json)")
                if not found:
                    return
            try:
                d.install_client(found)
            except Exception as e:      # noqa: BLE001
                return QMessageBox.warning(self, "Flow", str(e))
        self._busy(True, "Autoriza el acceso en el navegador…")

        def ok(_):
            self._busy(False)
            self.refresh_shares()

        def fail(m):
            self._busy(False)
            self.refresh_shares()
            QMessageBox.warning(self, "Flow", m)
        self._task = _Task(self, d.connect, ok, fail)

    def new_share(self, kind: str):
        if not self.doc:
            return
        if kind == "gallery":
            ids = [i.data(Qt.UserRole) for i in self.lib_list.selectedItems()] or \
                  [self.lib_list.item(n).data(Qt.UserRole) for n in range(self.lib_list.count())]
            recs = [self.lib.assets[i] for i in ids if i in self.lib.assets]
            items = SH.gallery_items(recs, self.cfg_dir)
            if SH.blocked(recs, self.cfg_dir):          # LIBRARY no deja publicarlas: cuáles y por qué
                QMessageBox.information(self, "Flow", SH.blocked_text(SH.blocked(recs, self.cfg_dir)))
            if SH.omitted(recs, self.cfg_dir):          # referencias «Solo referencia»: se avisa y no entran
                import references_ui as RU
                if not RU.share_notice(self, SH.omitted(recs, self.cfg_dir)):
                    return
            if not items:
                return QMessageBox.information(self, "Flow", "Elige fotos en la Biblioteca (o filtra por una "
                                               "colección): la galería se hace con las seleccionadas o, si no hay, "
                                               "con las que se ven.")
            s = SH.new_share(self.doc, "gallery", f"{self.doc.get('name', 'Galería')} · galería")
            s["items"] = items
        else:
            n = len(self.doc["pages"])
            txt, ok = QInputDialog.getText(self, "Nueva revisión", f"Páginas (vacío = todas, 1–{n}; p. ej. 1,3-5):")
            if not ok:
                return
            k = sum(1 for x in SH.shares(self.doc) if x["kind"] == "review") + 1
            s = SH.new_share(self.doc, "review", f"{self.doc.get('name', 'Documento')} · revisión {k}")
            if txt.strip():
                s["pages"] = [self.doc["pages"][i]["id"] for i in _parse_pages(txt, n)]
            s["items"] = SH.review_items(self.doc, self._review_pages(s))
        import share_ui as SHU          # ventana C: nombre, protección y caducidad con la vista del cliente
        if not SHU.flow_new(self, s, len(s["items"])):
            SH.delete_share(self.doc, s["id"])
            return
        self._share_changed(s, "Nueva compartición")

    def _review_pages(self, s: dict) -> list[int]:
        ids = s.get("pages")
        if not ids:
            return list(range(len(self.doc["pages"])))
        pos = {p["id"]: i for i, p in enumerate(self.doc["pages"])}
        return [pos[i] for i in ids if i in pos]

    def _render_share(self, s: dict, items: list[dict]) -> dict | None:
        """Hace los JPG (en el hilo de la interfaz: Qt pinta aquí). Devuelve {clave: ruta} o None si se cancela."""
        from PySide6.QtWidgets import QApplication, QProgressDialog
        folder = os.path.join(FS.root(self.cfg_dir), "compartir", s["id"])
        os.makedirs(folder, exist_ok=True)
        dlg = QProgressDialog("Preparando los archivos…", "Cancelar", 0, len(items), self)
        dlg.setWindowTitle("Flow")
        dlg.setMinimumDuration(300)
        out = {}
        for n, it in enumerate(items):
            dlg.setValue(n)
            dlg.setLabelText(f"Preparando {it['name']}…")
            QApplication.processEvents()
            if dlg.wasCanceled():
                return None
            path = os.path.join(folder, it["key"] + ".jpg")
            if s["kind"] == "review":
                i = SH.page_index(self.doc, it)
                pw, ph = FM.page_size(self.doc, self.doc["pages"][i])
                FR.export_raster(self.doc, i, path, self.cache, min(4.0, 2400 / max(pw, ph)), quality=90)
            else:
                img = self.cache.get(it["src"], 2048)
                if img is None or img.isNull() or not img.save(path, "JPG", 90):
                    raise OSError(f"No se pudo preparar {it['name']} ({it['src']})")
            import free_export as FE
            FE.finish("flow", [path])          # versión gratuita (D-274, D-289): 2048 px
            out[it["key"]] = path
        dlg.setValue(len(items))
        return out

    def publish_share(self):
        s = self._cur_share()
        import free_export_ui as FEU
        if not s or not FEU.ask(self, "flow"):     # versión gratuita (D-274): 2048 px, se dice una vez
            return
        d = self._drive()
        if not d.connected():
            return QMessageBox.information(self, "Flow", "Conecta Google Drive primero («Conectar»).")
        if s["kind"] == "review":
            items = SH.review_items(self.doc, self._review_pages(s))
        else:
            items = [{k: it[k] for k in ("key", "name", "src")} for it in s["items"]]
        if not items:
            return QMessageBox.information(self, "Flow", "No hay nada que compartir.")
        try:
            paths = self._render_share(s, items)
        except Exception as e:      # noqa: BLE001
            return QMessageBox.warning(self, "Flow", f"No se pudo preparar:\n{e}")
        if paths is None:
            return
        work = copy.deepcopy(s)
        self._busy(True, f"Subiendo {len(items)} archivos a Drive…")

        def ok(st):
            self._busy(False)
            import share_ui as SHU
            SHU.flow_published(self, work)
            self._share_changed(work, "Publicar en Drive")
            QMessageBox.information(self, "Flow", f"«{work['name']}» en Drive: {st['uploaded']} subidos, "
                                    f"{st['updated']} actualizados, {st['unchanged']} sin cambios"
                                    + (f", {st['removed']} a la papelera de Drive" if st["removed"] else "")
                                    + (".\n\n" + SH.blocked_text(st["blocked"]) if st.get("blocked") else "")
                                    + ".\n\nEl enlace está copiado: envíaselo al cliente. Puede ver sin cuenta; "
                                      "para comentar necesita iniciar sesión con Google.")
            self.copy_share_link()

        def fail(m):
            self._busy(False)
            if work.get("folder_id") and not s.get("folder_id"):   # que no se cree otra carpeta al reintentar
                s["folder_id"] = work["folder_id"]
                self._share_changed(s)
            QMessageBox.warning(self, "Flow", f"No se pudo publicar:\n{m}")
        self._task = _Task(self, lambda: SH.publish(d, work, items, lambda it: paths[it["key"]]), ok, fail)

    def sync_share(self):
        s = self._cur_share()
        if not s:
            return
        d = self._drive()
        if not d.connected():
            return QMessageBox.information(self, "Flow", "Conecta Google Drive primero («Conectar»).")
        work = copy.deepcopy(s)
        self._busy(True, "Leyendo los comentarios en Drive…")

        def ok(r):
            self._busy(False)
            self._share_changed(work, "Leer comentarios")
            self.sh_info.setText(self.sh_info.text() + f"\n{r['new']} comentarios nuevos ({r['total']} en total)")

        def fail(m):
            self._busy(False)
            self.refresh_share_items()
            QMessageBox.warning(self, "Flow", f"No se pudieron leer los comentarios:\n{m}")
        self._task = _Task(self, lambda: SH.sync(d, work), ok, fail)

    def reply_share(self):
        s, li = self._cur_share(), self.sh_comments.currentItem()
        if not s or not li:
            return QMessageBox.information(self, "Flow", "Elige un comentario para responder.")
        text, resolve = self.sh_reply.text(), self.sh_resolve.isChecked()
        if not text.strip() and not resolve:
            return
        file_id, cid = li.data(Qt.UserRole)
        work = copy.deepcopy(s)
        self._busy(True, "Respondiendo…")

        def ok(_):
            self._busy(False)
            self.sh_reply.clear()
            self.sh_resolve.setChecked(False)
            self._share_changed(work, "Responder")

        def fail(m):
            self._busy(False)
            self.refresh_share_items()
            QMessageBox.warning(self, "Flow", f"No se pudo responder:\n{m}")
        self._task = _Task(self, lambda: SH.reply(self._drive(), work, file_id, cid, text, resolve), ok, fail)

    def open_share(self):
        s = self._cur_share()
        if s and s.get("link"):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(s["link"]))

    def copy_share_link(self):
        s = self._cur_share()
        if s and s.get("link"):
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.clipboard().setText(s["link"])

    def _share_more(self):
        s = self._cur_share()
        if not s:
            return
        m = QMenu(self)
        if s["kind"] == "gallery":
            m.addAction("Añadir las fotos seleccionadas de la biblioteca", self.share_add_selected)
            m.addAction("Marcar las favoritas del cliente en la biblioteca", self.share_favorites)
            m.addAction("Crear una colección con las favoritas", self.share_fav_collection)
        else:
            m.addAction("Cambiar las páginas de la revisión…", self.share_pages)
        m.addAction("Informe de revisión en PDF…", self.share_report_pdf)
        m.addAction("Guardar el informe de comentarios (texto)…", self.share_report)
        m.addAction("Renombrar…", self.share_rename)
        m.addAction("Protección y caducidad…", self.share_protection)
        m.addAction("Enlaces compartidos ›", self.share_links)
        m.addSeparator()
        a = m.addAction("Dejar de compartir (quita el enlace; no borra nada)", self.share_stop)
        a.setEnabled(bool(s.get("shared")))
        m.addAction("Quitar de Flow (Drive no se toca)", self.share_forget)
        m.exec(self.sh_more.mapToGlobal(self.sh_more.rect().bottomLeft()))

    def share_protection(self):
        s = self._cur_share()
        if not s:
            return
        import share_ui as SHU
        work = copy.deepcopy(s)
        if SHU.flow_edit(self, work):
            self._share_changed(work, "Protección y caducidad")

    def share_links(self):
        import settings_link as SL
        if not SL.open_links():
            QMessageBox.information(self, "Flow", "«Enlaces compartidos» se abre desde PhootFlow (Ctrl+K).")

    def share_add_selected(self):
        s = self._cur_share()
        recs = [self.lib.assets[i.data(Qt.UserRole)] for i in self.lib_list.selectedItems()
                if i.data(Qt.UserRole) in self.lib.assets]
        have = {it["key"] for it in s["items"]}
        new = [it for it in SH.gallery_items(recs, self.cfg_dir) if it["key"] not in have]
        if SH.blocked(recs, self.cfg_dir):
            QMessageBox.information(self, "Flow", SH.blocked_text(SH.blocked(recs, self.cfg_dir)))
        if SH.omitted(recs, self.cfg_dir):
            import references_ui as RU
            RU.share_notice(self, SH.omitted(recs, self.cfg_dir))
        if not new:
            return QMessageBox.information(self, "Flow", "Selecciona en la Biblioteca fotos que no estén ya.")
        s["items"] += new
        self._share_changed(s, "Añadir a la galería")
        self.sh_info.setText(self.sh_info.text() + f"\n{len(new)} fotos añadidas: «Publicar / actualizar» las sube.")

    def share_favorites(self):
        n = SH.apply_favorites(self.lib, self._cur_share())
        self.refresh_library()
        QMessageBox.information(self, "Flow", f"{n} favoritas del cliente marcadas con ★ en la biblioteca.")

    def share_fav_collection(self):
        s = self._cur_share()
        ids = [k for k in SH.favorites(s) if k in self.lib.assets]
        if not ids:
            return QMessageBox.information(self, "Flow", "El cliente aún no ha marcado favoritas (lee los "
                                           "comentarios primero).")
        c = self.lib.new_collection(f"Favoritas · {s['name']}", items=ids)
        self.refresh_collections()
        QMessageBox.information(self, "Flow", f"Colección «{c['name']}» con {len(ids)} fotos.")

    def share_pages(self):
        s = self._cur_share()
        n = len(self.doc["pages"])
        txt, ok = QInputDialog.getText(self, "Páginas de la revisión", f"Páginas (vacío = todas, 1–{n}):")
        if not ok:
            return
        s["pages"] = [self.doc["pages"][i]["id"] for i in _parse_pages(txt, n)] if txt.strip() else None
        self._share_changed(s, "Páginas de la revisión")

    def share_report(self):
        s = self._cur_share()
        path, _ = QFileDialog.getSaveFileName(self, "Informe", os.path.join(os.path.expanduser("~"),
                                              f"{s['name']}.txt"), "*.txt")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(SH.report_text(s))

    def share_report_pdf(self):
        import flow_story_ui as SU
        dlg = SU.ReviewPdfDialog(self, self._cur_share())
        if dlg.exec() == QDialog.Accepted and dlg.path:
            QMessageBox.information(self, "Flow", f"Informe guardado: {os.path.basename(dlg.path)}")

    def share_rename(self):
        s = self._cur_share()
        name, ok = QInputDialog.getText(self, "Renombrar", "Nombre (en Flow; la carpeta de Drive no cambia):",
                                        text=s["name"])
        if ok and name.strip():
            s["name"] = name.strip()
            self._share_changed(s, "Renombrar compartición")

    def share_stop(self):
        s = self._cur_share()
        if QMessageBox.question(self, "Flow", f"¿Dejar de compartir «{s['name']}»? El enlace deja de funcionar; "
                                "los archivos y comentarios siguen en tu Drive y puedes volver a publicar."
                                ) != QMessageBox.Yes:
            return
        work = copy.deepcopy(s)
        self._busy(True, "Quitando el enlace…")

        def ok(_):
            self._busy(False)
            self._share_changed(work, "Dejar de compartir")

        def fail(m):
            self._busy(False)
            self.refresh_share_items()
            QMessageBox.warning(self, "Flow", m)
        self._task = _Task(self, lambda: SH.stop(self._drive(), work), ok, fail)

    def share_forget(self):
        s = self._cur_share()
        if QMessageBox.question(self, "Flow", f"¿Quitar «{s['name']}» de Flow? En Drive no se borra nada (ni se "
                                "deja de compartir: hazlo antes si quieres).") == QMessageBox.Yes:
            SH.delete_share(self.doc, s["id"])
            self._share_changed(None, "Quitar compartición")

    def _share_item_menu(self, pos):
        s, it = self._cur_share(), self._share_item()
        if not s or not it:
            return
        m = QMenu(self)
        lab = SH.GALLERY_STATUS if s["kind"] == "gallery" else SH.STATUS
        for k in ("approved", "changes", "pending"):
            m.addAction(f"Marcar: {lab[k]}", lambda k=k: self._share_manual(it, k))
        a = m.addAction("Según los comentarios", lambda: self._share_manual(it, None))
        a.setEnabled(bool(it.get("manual")))
        m.addSeparator()
        if s["kind"] == "review":
            m.addAction("Ir a la página", self._share_goto)
        if it.get("file_id"):
            m.addAction("Abrir en Drive", lambda: self._open_url(f"https://drive.google.com/file/d/{it['file_id']}"
                                                                 "/view"))
        m.exec(self.sh_tree.viewport().mapToGlobal(pos))

    def _share_manual(self, it, status):
        s = self._cur_share()
        SH.set_status(s, it["key"], status)
        self._share_changed(s, "Estado a mano")

    def _share_goto(self):
        s, it = self._cur_share(), self._share_item()
        if s and it and s["kind"] == "review":
            i = SH.page_index(self.doc, it)
            if i >= 0:
                self.set_page(i)

    def _open_url(self, url: str):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl(url))

    def delivery_dialog(self, idx: list[int]):
        """DELIVERY: las páginas como JPG sRGB para web, redes, WhatsApp o correo (varios perfiles a la vez)."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Entrega para web y redes")
        v = QVBoxLayout(dlg)
        v.addWidget(_label(f"{len(idx)} página(s). Una carpeta por perfil. JPEG sRGB con el perfil de color "
                           "incrustado; los perfiles con límite de peso bajan la calidad hasta cumplirlo.", "muted"))
        checks = {}
        for k, p in FR.DELIVERY.items():
            c = QCheckBox(p["name"])
            c.setChecked(k in (self._last_delivery if hasattr(self, "_last_delivery") else ("web",)))
            checks[k] = c
            v.addWidget(c)
        fit = QComboBox()
        fit.addItem("Encajar entera (sin recortar; el resto con el color de fondo)", "contain")
        fit.addItem("Llenar el formato (recorta lo que sobra, centrado)", "cover")
        v.addWidget(_label("En los formatos de proporción fija (Instagram, historias, enlace):", "meta"))
        v.addWidget(fit)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        profs = [k for k, c in checks.items() if c.isChecked()]
        if not profs:
            return
        self._last_delivery = tuple(profs)
        d = QFileDialog.getExistingDirectory(self, "Carpeta de la entrega")
        if not d:
            return
        from PySide6.QtWidgets import QApplication, QProgressDialog
        prog = QProgressDialog("Preparando…", "Cancelar", 0, len(idx) * len(profs), self)
        prog.setWindowTitle("Flow")
        prog.setMinimumDuration(300)

        def step(n, total, text):
            prog.setValue(n)
            prog.setLabelText(text)
            QApplication.processEvents()
            if prog.wasCanceled():
                raise InterruptedError
        try:
            out = FR.export_delivery_set(self.doc, idx, d, self.cache, profs, fit.currentData(), step)
        except InterruptedError:
            return
        except Exception as e:      # noqa: BLE001
            return QMessageBox.warning(self, "Flow", f"No se pudo preparar la entrega:\n{e}")
        prog.setValue(prog.maximum())
        FX.note_exports(self, [r.get("path") for r in out])
        over = [r for r in out if r["over"]]
        lines = [f"{FR.DELIVERY[k]['name']}: {sum(1 for r in out if r['profile'] == k)} archivos" for k in profs]
        msg = f"Entrega lista en:\n{d}\n\n" + "\n".join(lines)
        if over:
            msg += (f"\n\n⚠ {len(over)} archivo(s) siguen pasando del peso máximo a calidad 60 (páginas con "
                    "mucho detalle): revísalos.")
        QMessageBox.information(self, "Flow", msg)

    def profiles_dialog(self):
        ProfilesDialog(self).exec()
        self.refresh_props()

    def shutdown(self):
        if self.doc and self.hist and self.hist.dirty():
            try:
                FS.autosave(self.cfg_dir, self.doc, self.path)
            except OSError:
                pass

    def save_on_leave(self):
        """Al cambiar de entorno: deja el autoguardado al día (no pisa lo guardado a mano)."""
        self._autosave()

    def set_folder(self, folder: str):
        pass   # la biblioteca lee la sesión cuando se pide («Leer la sesión»)


def _parse_pages(text: str, n: int) -> list[int]:
    text = (text or "").strip()
    if not text:
        return list(range(n))
    out = []
    for part in text.replace(" ", "").split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            out += list(range(int(a) - 1, int(b)))
        elif part:
            out.append(int(part) - 1)
    return [i for i in dict.fromkeys(out) if 0 <= i < n] or list(range(n))


def _numbered(path: str, i: int) -> str:
    stem, ext = os.path.splitext(path)
    return f"{stem}_p{i + 1:03d}{ext}"


# ------------------------------------------------------------------ marcas (BRAND)
class BrandDialog(QDialog):
    """Marcas de PhootFlow (brand_core: las mismas de Graphics y BRAND STUDIO): nombre, paleta, tipografías de
    títulos y de texto, logotipos (recursos de la biblioteca) y notas de uso; aplicar al documento."""

    def __init__(self, view: "FlowView"):
        super().__init__(view)
        import brand_core.migrate as BKG
        BKG.migrate(view.cfg_dir)     # el kit de Graphics y las marcas antiguas de la biblioteca, una vez
        self.view, self.lib, self.cfg = view, view.lib, view.cfg_dir
        self.b: dict | None = None
        self.setWindowTitle("Marcas")
        self.resize(760, 520)
        h = QHBoxLayout(self)
        left = QVBoxLayout()
        self.lst = QListWidget()
        self.lst.currentRowChanged.connect(self._load)
        left.addWidget(self.lst, 1)
        for t, fn in (("Nueva", self._new), ("Borrar", self._delete)):
            b = _btn(t, "small")
            b.clicked.connect(fn)
            left.addWidget(b)
        hint = _label("Las mismas marcas que Graphics y BRAND STUDIO.", "meta")
        hint.setWordWrap(True)
        left.addWidget(hint)
        h.addLayout(left, 1)
        right = QVBoxLayout()
        f = QFormLayout()
        self.name = QLineEdit()
        self.name.editingFinished.connect(self._save)
        f.addRow("Nombre", self.name)
        self.colors = QListWidget()
        self.colors.setViewMode(QListWidget.IconMode)
        self.colors.setIconSize(QSize(28, 28))
        self.colors.setMaximumHeight(84)
        self.colors.setStyleSheet(TREE_QSS.replace("QTreeWidget", "QListWidget"))
        self.colors.setToolTip("Doble clic: cambiar · Supr: quitar")
        self.colors.itemDoubleClicked.connect(self._edit_color)
        QShortcut(QKeySequence("Delete"), self.colors, self._del_color)
        crow = QHBoxLayout()
        crow.addWidget(self.colors, 1)
        b = _btn("+", "small", "Añadir color")
        b.clicked.connect(self._add_color)
        crow.addWidget(b)
        f.addRow("Paleta", crow)
        self.f_title = QFontComboBox()
        self.f_body = QFontComboBox()
        self.f_title.currentFontChanged.connect(lambda _: self._save())
        self.f_body.currentFontChanged.connect(lambda _: self._save())
        f.addRow("Títulos", self.f_title)
        f.addRow("Texto", self.f_body)
        self.logos = QListWidget()
        self.logos.setMaximumHeight(90)
        self.logos.setStyleSheet(TREE_QSS.replace("QTreeWidget", "QListWidget"))
        self.logos.setToolTip("Recursos de la biblioteca (Vector, Graphics, PNG…): selecciónalos en la Biblioteca "
                              "y pulsa «Añadir los seleccionados»")
        lrow = QVBoxLayout()
        lrow.addWidget(self.logos)
        lb = QHBoxLayout()
        for t, fn in (("Añadir los seleccionados de la biblioteca", self._add_logos), ("Quitar", self._del_logo),
                      ("Insertar en la página", self._insert_logo)):
            b = _btn(t, "small")
            b.clicked.connect(fn)
            lb.addWidget(b)
        lrow.addLayout(lb)
        f.addRow("Logotipos", lrow)
        self.notes = QPlainTextEdit()
        self.notes.setMaximumHeight(70)
        self.notes.setPlaceholderText("Normas de uso: tamaños mínimos, aire alrededor del logo, qué no hacer…")
        self.notes.textChanged.connect(lambda: self._save(quiet=True))
        f.addRow("Notas", self.notes)
        right.addLayout(f)
        ap = QHBoxLayout()
        self.c_fonts = QCheckBox("Tipografías")
        self.c_fonts.setChecked(True)
        self.c_recolor = QCheckBox("Llevar los colores a la paleta")
        self.c_recolor.setToolTip("Textos, formas, conectores y fondos pasan al color de la paleta más parecido. "
                                  "Las fotos y los recursos enlazados no se tocan. Se puede deshacer.")
        self.c_page = QCheckBox("Solo esta página")
        for c in (self.c_fonts, self.c_recolor, self.c_page):
            ap.addWidget(c)
        right.addLayout(ap)
        bb = QHBoxLayout()
        bb.addStretch(1)
        b = _btn("Aplicar al documento", "primary")
        b.clicked.connect(self._apply)
        bb.addWidget(b)
        b = _btn("Cerrar", "")
        b.clicked.connect(self.accept)
        bb.addWidget(b)
        right.addLayout(bb)
        h.addLayout(right, 2)
        self._loading = False
        self._reload((view.doc.get("brand") or {}).get("id"))

    def _cur(self) -> dict | None:
        return self.b

    def _reload(self, select: str | None = None):
        import brand_core.store as BKS
        self.lst.blockSignals(True)
        self.lst.clear()
        for r in BKS.list_brands(self.cfg):
            it = QListWidgetItem(r.get("name") or "Sin nombre")
            it.setData(Qt.UserRole, r["id"])
            self.lst.addItem(it)
            if r["id"] == select:
                self.lst.setCurrentItem(it)
        self.lst.blockSignals(False)
        if self.lst.currentRow() < 0 and self.lst.count():
            self.lst.setCurrentRow(0)
        self._load()

    def _load(self, *_):
        import brand_core.model as BKM
        import brand_core.store as BKS
        it = self.lst.currentItem()
        self.b = BKS.load(self.cfg, it.data(Qt.UserRole)) if it else None
        b = self.b
        self._loading = True
        for w in (self.name, self.colors, self.f_title, self.f_body, self.logos, self.notes):
            w.setEnabled(b is not None)
        self.colors.clear()
        self.logos.clear()
        if b:
            self.name.setText(b.get("name", ""))
            for c in BKM.palette(b):
                self._color_item(c)
            fonts = BKM.fonts_for(b)
            self.f_title.setCurrentFont(QFont(fonts.get("title") or "Segoe UI"))
            self.f_body.setCurrentFont(QFont(fonts.get("body") or "Segoe UI"))
            for lg in b.get("logos", []):
                aid = lg["asset"].get("id", "")
                rec = self.lib.assets.get(aid)
                name = rec["name"] if rec else lg["asset"].get("name") or f"(falta en la biblioteca: {aid})"
                li = QListWidgetItem(f"{name}  ·  {BKM.LOGO_VARIANTS[lg['variant']]}")
                li.setData(Qt.UserRole, lg["id"])
                self.logos.addItem(li)
            if self.notes.toPlainText() != b.get("notes", ""):
                self.notes.setPlainText(b.get("notes", ""))
        self._loading = False

    def _color_item(self, c: str):
        pm = QPixmap(28, 28)
        pm.fill(QColor(c[:7]))
        it = QListWidgetItem(QIcon(pm), "")
        it.setData(Qt.UserRole, c)
        it.setToolTip(c)
        self.colors.addItem(it)

    def _save(self, quiet: bool = False):
        import brand_core.model as BKM
        import brand_core.store as BKS
        b = self.b
        if not b or self._loading:
            return
        b["name"] = self.name.text().strip() or b.get("name", "")
        have = {c["hex"]: c for c in b.get("colors") or []}
        cols = []
        for n in range(self.colors.count()):
            hx = BKM.C.norm_hex(self.colors.item(n).data(Qt.UserRole))
            if hx and hx not in [c["hex"] for c in cols]:
                cols.append(have.get(hx) or BKM.new_color(hx, "", "primary" if not cols else "secondary"))
        b["colors"] = cols
        BKM.set_fonts(b, self.f_title.currentFont().family(), self.f_body.currentFont().family())
        keep = [self.logos.item(n).data(Qt.UserRole) for n in range(self.logos.count())]
        by_id = {lg["id"]: lg for lg in b.get("logos") or []}
        b["logos"] = [by_id[i] for i in keep if i in by_id]
        b["notes"] = self.notes.toPlainText()
        self.b = BKS.save(self.cfg, b)
        if not quiet and self.lst.currentItem() is not None:
            self.lst.currentItem().setText(self.b["name"] or "Sin nombre")

    def _new(self):
        import brand_core.store as BKS
        name, ok = QInputDialog.getText(self, "Nueva marca", "Nombre:")
        if ok and name.strip():
            b = BKS.create(self.cfg, name.strip())
            self._reload(b["id"])

    def _delete(self):
        import brand_core.store as BKS
        b = self.b
        if b and QMessageBox.question(self, "Marcas", f"¿Llevar la marca «{b['name']}» a la papelera de marcas? Los "
                                      "documentos que la usan no cambian.") == QMessageBox.Yes:
            BKS.delete(self.cfg, b["id"])
            self._reload()

    def _add_color(self):
        c = QColorDialog.getColor(QColor("#F50D8A"), self, "Color de la marca")
        if c.isValid():
            self._color_item(c.name().upper())
            self._save()

    def _edit_color(self, it):
        c = QColorDialog.getColor(QColor(it.data(Qt.UserRole)[:7]), self, "Color de la marca")
        if c.isValid():
            it.setData(Qt.UserRole, c.name().upper())
            pm = QPixmap(28, 28)
            pm.fill(c)
            it.setIcon(QIcon(pm))
            self._save()

    def _del_color(self):
        for it in self.colors.selectedItems():
            self.colors.takeItem(self.colors.row(it))
        self._save()

    def _add_logos(self):
        import brand_core.model as BKM
        if not self.b:
            return
        have = {lg["asset"].get("id") for lg in self.b.get("logos") or []}
        added = False
        for i in self.view.lib_list.selectedItems():
            aid = i.data(Qt.UserRole)
            if aid in self.lib.assets and aid not in have:
                self.b.setdefault("logos", []).append(
                    BKM.new_logo(self.lib.assets[aid], "principal" if not self.b.get("logos") else "secundario"))
                added = True
        if added:
            self._save()
            self._load()

    def _del_logo(self):
        for it in self.logos.selectedItems():
            self.logos.takeItem(self.logos.row(it))
        self._save()

    def _insert_logo(self):
        it = self.logos.currentItem() or (self.logos.item(0) if self.logos.count() else None)
        lg = next((x for x in (self.b or {}).get("logos") or [] if it and x["id"] == it.data(Qt.UserRole)), None)
        rec = (self.lib.assets.get(lg["asset"].get("id")) or (lg["asset"] if lg["asset"].get("path") else None)) \
            if lg else None
        if not rec:
            return QMessageBox.information(self, "Marcas", "Añade un logotipo de la biblioteca primero.")
        self.view.place_asset(rec)

    def _apply(self):
        b = self.b
        if not b:
            return
        self._save()
        b = self.b
        doc = self.view.doc
        pages = [self.view.page] if self.c_page.isChecked() else None
        n = FM.apply_brand(doc, b, pages, fonts=self.c_fonts.isChecked(), recolor=self.c_recolor.isChecked())
        self.view.commit("Aplicar marca")
        self.view.refresh_props()
        self.view.canvas.update()
        self.view.refresh_pages()
        QMessageBox.information(self, "Marcas", f"«{b['name']}» aplicada: {n} elementos cambiados. "
                                "Ctrl+Z lo deshace.")


# ------------------------------------------------------------------ presentación
class Presenter(QWidget):
    """Las páginas a pantalla completa, sin guías ni capas técnicas. → espacio clic: siguiente; ← clic derecho:
    anterior; Inicio/Fin; N: notas; B: negro; Esc: salir. Las páginas con «avance automático» pasan solas."""

    def __init__(self, view: "FlowView", start: int = 0):
        super().__init__(None, Qt.Window)
        self.setWindowTitle(f"{view.doc.get('name', 'Flow')} · presentación")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.view, self.doc, self.cache = view, view.doc, view.cache
        self.i = max(0, min(start, len(self.doc["pages"]) - 1))
        self.notes = False
        self.black = False
        self._img: dict = {}
        self.timer = QTimer(self, singleShot=True, timeout=self.next)
        self.setCursor(Qt.BlankCursor)
        self._arm()
        QTimer.singleShot(0, self, lambda: FX.present_page(self))

    def _image(self, i: int):
        size = (self.width(), self.height(), round(self.devicePixelRatioF() * 100))
        key = (i, size)
        if key not in self._img:
            pw, ph = FM.page_size(self.doc, self.doc["pages"][i])
            s = min(self.width() / pw, self.height() / ph) * self.devicePixelRatioF()
            skip = {e["id"] for e in FM.flat_elements(self.doc, i) if e.get("tech")}
            img = FR.render_page(self.doc, i, self.cache, s, opaque=True) if not skip else \
                _render_without(self.doc, i, self.cache, s, skip)
            img.setDevicePixelRatio(self.devicePixelRatioF())
            self._img = {k: v for k, v in self._img.items() if abs(k[0] - i) <= 2 and k[1] == size}
            self._img[key] = img
        return self._img[key]

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#000000"))
        if self.black:
            return
        img = self._image(self.i)
        w, h = img.width() / img.devicePixelRatio(), img.height() / img.devicePixelRatio()
        p.drawImage(QPointF((self.width() - w) / 2, (self.height() - h) / 2), img)
        if self.notes:
            pg = self.doc["pages"][self.i]
            txt = f"{self.i + 1} / {len(self.doc['pages'])}" + (f"  ·  {pg['name']}" if pg.get("name") else "")
            txt += "\n" + (pg.get("notes") or "(sin notas)")
            f = p.font()
            f.setPixelSize(max(16, round(self.height() * 0.022)))
            p.setFont(f)
            box = QRectF(40, 0, self.width() - 80, self.height() * 0.4)
            need = p.boundingRect(box, Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, txt)
            r = QRectF(40, self.height() - need.height() - 28, self.width() - 80, need.height())
            p.fillRect(r.adjusted(-16, -10, 16, 10), QColor(5, 7, 15, 215))
            p.setPen(QColor("#f5f6fa"))
            p.drawText(r, Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, txt)
        QTimer.singleShot(0, lambda: self._image(min(self.i + 1, len(self.doc["pages"]) - 1)))  # la siguiente

    def go(self, i: int):
        i = max(0, min(i, len(self.doc["pages"]) - 1))
        if i != self.i:
            self.i = i
            self.black = False
            self.update()
            FX.present_page(self)
        self._arm()

    def _arm(self):
        t = float(self.doc["pages"][self.i].get("advance") or 0)
        if t > 0 and self.i < len(self.doc["pages"]) - 1:
            self.timer.start(int(t * 1000))
        else:
            self.timer.stop()

    def next(self):
        self.go(self.i + 1)

    def prev(self):
        self.go(self.i - 1)

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_Right, Qt.Key_Down, Qt.Key_Space, Qt.Key_PageDown, Qt.Key_Return, Qt.Key_Enter):
            self.next()
        elif k in (Qt.Key_Left, Qt.Key_Up, Qt.Key_PageUp, Qt.Key_Backspace):
            self.prev()
        elif k == Qt.Key_Home:
            self.go(0)
        elif k == Qt.Key_End:
            self.go(len(self.doc["pages"]) - 1)
        elif k == Qt.Key_N:
            self.notes = not self.notes
            self.update()
        elif k in (Qt.Key_B, Qt.Key_Period):
            self.black = not self.black
            FX.place_videos(self)
            self.update()
        elif k in (Qt.Key_Escape, Qt.Key_F5):
            self.close()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            el = FX.video_at(self, e.position())
            if el is not None:
                FX.play_video(self, el)
                return
            self.next()
        elif e.button() == Qt.RightButton:
            self.prev()

    def wheelEvent(self, e):
        self.next() if e.angleDelta().y() < 0 else self.prev()

    def resizeEvent(self, e):
        self._img.clear()
        FX.place_videos(self)
        super().resizeEvent(e)

    def closeEvent(self, e):
        self.timer.stop()
        FX.stop_videos(self)
        if 0 <= self.i < len(self.view.doc["pages"]) and self.view.doc is self.doc:
            self.view.set_page(self.i)        # al salir, el editor queda en la página donde se terminó
        super().closeEvent(e)


def _render_without(doc: dict, i: int, cache, scale: float, skip: set):
    from PySide6.QtGui import QImage
    w, h = FM.page_size(doc, doc["pages"][i])
    img = QImage(max(1, round(w * scale)), max(1, round(h * scale)), QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#FFFFFF"))
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
    p.scale(scale, scale)
    FR.paint_page(p, doc, i, cache, img_px=scale, skip=skip)
    p.end()
    return img


# ------------------------------------------------------------------ perfiles de fabricante

class ProfilesDialog(QDialog):
    FIELDS = (("name", "Nombre", str), ("bleed_mm", "Sangrado (mm)", float), ("safe_mm", "Zona segura (mm)", float),
              ("min_dpi", "Resolución mínima (ppp)", float), ("rec_dpi", "Resolución recomendada (ppp)", float),
              ("scale", "Escala (1 = tamaño real; 10 = 1:10)", float), ("page_multiple", "Páginas múltiplo de", int),
              ("max_pages", "Máximo de páginas (0 = sin límite)", int), ("min_text_pt", "Texto mínimo (pt)", float),
              ("min_line_pt", "Línea mínima (pt)", float))

    def __init__(self, view: FlowView):
        super().__init__(view)
        self.view = view
        self.setWindowTitle("Perfiles de fabricante")
        self.resize(760, 620)
        h = QHBoxLayout(self)
        left = QVBoxLayout()
        self.lst = QListWidget()
        self.lst.currentRowChanged.connect(self._load)
        left.addWidget(self.lst, 1)
        b = _btn("Nuevo perfil", "small", icon="plus")
        b.clicked.connect(self._new)
        left.addWidget(b)
        b = _btn("Borrar", "small")
        b.clicked.connect(self._delete)
        left.addWidget(b)
        h.addLayout(left, 1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        w = QWidget()
        self.form = QFormLayout(w)
        self.w = {}
        for k, lab, typ in self.FIELDS:
            if typ is str:
                e = QLineEdit()
            else:
                e = QDoubleSpinBox() if typ is float else QSpinBox()
                e.setRange(0, 100000)
                if typ is float:
                    e.setDecimals(2)
            self.w[k] = e
            self.form.addRow(lab, e)
        self.color = QComboBox()
        self.color.addItem("CMYK", "cmyk")
        self.color.addItem("RGB", "rgb")
        self.form.addRow("Color", self.color)
        self.icc = QLineEdit()
        b = _btn("Elegir ICC…", "small")
        b.clicked.connect(self._pick_icc)
        r = QHBoxLayout()
        r.addWidget(self.icc)
        r.addWidget(b)
        self.form.addRow("Perfil ICC", r)
        self.formats = QLineEdit()
        self.formats.setPlaceholderText("pdf, tiff, jpg, png, svg, dxf")
        self.form.addRow("Formatos aceptados", self.formats)
        self.sizes = QLineEdit()
        self.sizes.setPlaceholderText("85x55; 90x50 (mm, vacío = cualquiera)")
        self.form.addRow("Medidas admitidas", self.sizes)
        self.trans = QComboBox()
        self.trans.addItem("Admite transparencias", "allow")
        self.trans.addItem("Sin transparencias (aplanar)", "flatten")
        self.form.addRow("Transparencias", self.trans)
        self.cut_req = QCheckBox("Necesita contorno de corte")
        self.form.addRow("", self.cut_req)
        self.cut_spot = QLineEdit()
        self.form.addRow("Nombre de la tinta de corte", self.cut_spot)
        self.cut_pt = QDoubleSpinBox()
        self.cut_pt.setRange(0.01, 10)
        self.form.addRow("Grosor de la línea de corte (pt)", self.cut_pt)
        FPU.add_profile_rows(self)
        self.leaf = QDoubleSpinBox()
        self.leaf.setRange(0, 10)
        self.leaf.setDecimals(3)
        self.form.addRow("Papel: grosor de hoja (mm)", self.leaf)
        self.paper = QLineEdit()
        self.form.addRow("Papel: nombre", self.paper)
        self.bind = {}
        for k, lab in (("type", "Encuadernación"), ("extra_mm", "Lomo: añadido (mm)"), ("board_mm", "Tapa: grosor (mm)"),
                       ("wrap_mm", "Tapa: doblez (mm)"), ("hinge_mm", "Bisagra (mm)")):
            e = QLineEdit() if k == "type" else QDoubleSpinBox()
            if k != "type":
                e.setRange(0, 100)
                e.setDecimals(2)
            self.bind[k] = e
            self.form.addRow(lab, e)
        self.finishing = QLineEdit()
        self.finishing.setPlaceholderText("laminado mate, barniz UVI, ojales cada 50 cm…")
        self.form.addRow("Acabados", self.finishing)
        self.res = QSpinBox()
        self.res.setRange(72, 2400)
        self.form.addRow("Exportar: resolución PDF (ppp)", self.res)
        self.marks = QCheckBox("Marcas de corte")
        self.form.addRow("", self.marks)
        self.outline = QCheckBox("Convertir textos en contornos")
        self.form.addRow("", self.outline)
        self.notes = QPlainTextEdit()
        self.notes.setMaximumHeight(70)
        self.form.addRow("Notas", self.notes)
        self.refs = QListWidget()
        self.refs.setMaximumHeight(80)
        self.refs.itemDoubleClicked.connect(lambda it: os.startfile(it.data(Qt.UserRole)))
        self.form.addRow("Plantillas y fichas", self.refs)
        b = _btn("Importar plantilla o ficha técnica…", "small")
        b.clicked.connect(self._import_ref)
        self.form.addRow("", b)
        sc.setWidget(w)
        right = QVBoxLayout()
        right.addWidget(sc, 1)
        bb = QDialogButtonBox()
        self.b_save = bb.addButton("Guardar perfil", QDialogButtonBox.AcceptRole)
        bb.addButton("Cerrar", QDialogButtonBox.RejectRole)
        self.b_save.clicked.connect(self._save)
        bb.rejected.connect(self.reject)
        right.addWidget(bb)
        h.addLayout(right, 2)
        self.cur = None
        self._reload()

    def _reload(self, select_id: str | None = None):
        self.items = self.view.profiles.all()
        self.lst.clear()
        for p in self.items:
            self.lst.addItem(p["name"])
        ids = [p["id"] for p in self.items]
        self.lst.setCurrentRow(ids.index(select_id) if select_id in ids else 0)

    def _load(self, row):
        if row < 0:
            return
        p = self.cur = copy.deepcopy(self.items[row])
        for k, _, typ in self.FIELDS:
            (self.w[k].setText if typ is str else self.w[k].setValue)(p.get(k) if typ is str else float(p.get(k) or 0))
        self.color.setCurrentIndex(max(0, self.color.findData(p.get("color", "cmyk"))))
        self.icc.setText(p.get("icc", ""))
        self.formats.setText(", ".join(p.get("formats", [])))
        self.sizes.setText("; ".join(f"{a:g}x{b:g}" for a, b in p.get("sizes_mm", [])))
        self.trans.setCurrentIndex(max(0, self.trans.findData(p.get("transparency", "allow"))))
        self.cut_req.setChecked(bool(p["cut"].get("required")))
        self.cut_spot.setText(p["cut"].get("spot", "CutContour"))
        self.cut_pt.setValue(float(p["cut"].get("stroke_pt", 0.25)))
        FPU.load_profile(self, p)
        self.leaf.setValue(float(p["paper"].get("leaf_mm") or 0))
        self.paper.setText(p["paper"].get("name", ""))
        for k, e in self.bind.items():
            (e.setText if k == "type" else e.setValue)(p["binding"].get(k, "") if k == "type"
                                                       else float(p["binding"].get(k) or 0))
        self.finishing.setText(", ".join(p.get("finishing", [])))
        self.res.setValue(int(p["export"].get("pdf_res", 300)))
        self.marks.setChecked(bool(p["export"].get("marks", True)))
        self.outline.setChecked(bool(p["export"].get("outline_text", False)))
        self.notes.setPlainText(p.get("notes", ""))
        self.refs.clear()
        for r in p.get("references", []):
            it = QListWidgetItem(r["name"] + (f"  ({', '.join(f'{a:g}×{b:g}' for a, b in r.get('pages_mm', []))} mm)"
                                              if r.get("pages_mm") else ""))
            it.setData(Qt.UserRole, r["path"])
            self.refs.addItem(it)
        builtin = bool(p.get("builtin"))
        self.b_save.setText("Guardar como perfil nuevo" if builtin else "Guardar perfil")

    def _collect(self) -> dict:
        p = copy.deepcopy(self.cur)
        for k, _, typ in self.FIELDS:
            p[k] = self.w[k].text().strip() if typ is str else typ(self.w[k].value())
        p["color"] = self.color.currentData()
        p["icc"] = self.icc.text().strip()
        p["formats"] = [x.strip().lower() for x in self.formats.text().split(",") if x.strip()]
        sizes = []
        for part in self.sizes.text().replace("×", "x").split(";"):
            if "x" in part:
                try:
                    a, b = part.lower().split("x", 1)
                    sizes.append([float(a.replace(",", ".")), float(b.replace(",", "."))])
                except ValueError:
                    pass
        p["sizes_mm"] = sizes
        p["transparency"] = self.trans.currentData()
        p["cut"].update(required=self.cut_req.isChecked(), spot=self.cut_spot.text().strip() or "CutContour",
                        stroke_pt=self.cut_pt.value())
        p["paper"].update(leaf_mm=self.leaf.value(), name=self.paper.text().strip())
        FPU.store_profile(self, p)
        for k, e in self.bind.items():
            p["binding"][k] = e.text().strip() if k == "type" else e.value()
        p["finishing"] = [x.strip() for x in self.finishing.text().split(",") if x.strip()]
        p["export"].update(pdf_res=self.res.value(), marks=self.marks.isChecked(),
                           outline_text=self.outline.isChecked())
        p["notes"] = self.notes.toPlainText()
        if p.get("builtin"):
            p.pop("builtin")
            p["id"] = ""
            if p["name"].startswith("Genérico"):
                p["name"] = "Mi fabricante"
        return p

    def _save(self):
        if self.icc.text().strip():
            info = PR.icc_info(self.icc.text().strip())
            if not info["ok"]:
                return QMessageBox.warning(self, "Perfil ICC", f"No se puede leer: {info['error']}")
        p = self.view.profiles.save(self._collect())
        self._reload(p["id"])

    def _new(self):
        p = self.view.profiles.save(dict(PR.generic_profile(), id="", builtin=False, name="Nuevo fabricante"))
        self._reload(p["id"])

    def _delete(self):
        if self.cur and not self.cur.get("builtin") and QMessageBox.question(
                self, "Perfil", f"¿Borrar el perfil «{self.cur['name']}»?") == QMessageBox.Yes:
            self.view.profiles.delete(self.cur["id"])
            self._reload()

    def _pick_icc(self):
        p, _ = QFileDialog.getOpenFileName(self, "Perfil ICC del fabricante",
                                           r"C:\Windows\System32\spool\drivers\color", "ICC (*.icc *.icm)")
        if p:
            info = PR.icc_info(p)
            if not info["ok"]:
                return QMessageBox.warning(self, "Perfil ICC", f"No se puede leer: {info['error']}")
            self.icc.setText(p)
            if info["space"] != "CMYK":
                QMessageBox.information(self, "Perfil ICC", f"«{info['name']}» es {info['space']}, no CMYK.")

    def _import_ref(self):
        p, _ = QFileDialog.getOpenFileName(self, "Plantilla o ficha técnica", "",
                                           "Referencias (*.pdf *.svg *.dxf *.ai *.eps *.png *.jpg);;Todo (*)")
        if p:
            prof = self._collect()
            if not prof.get("id"):
                prof = self.view.profiles.save(prof)
            prof = self.view.profiles.import_reference(prof, p)
            self._reload(prof["id"])


# ---------------------------------------------------------------------- estilos de texto
_UP_CS, _UP_K = 0x100000, 0x100001          # QTextFormat.UserProperty (+1): estilo de carácter y tamaño relativo
_UP_FN = 0x100002                          # id de la nota al pie de una llamada


class TextStylesDialog(QDialog):
    """Estilos de párrafo y de carácter del documento. Los cambios se ven al momento en el lienzo; al cerrar quedan
    como un paso del historial."""

    def __init__(self, view: "FlowView"):
        super().__init__(view)
        self.view, self.doc = view, view.doc
        self.changed = False
        self._busy = False
        self.setWindowTitle("Estilos de texto")
        self.resize(720, 480)
        v = QVBoxLayout(self)
        tabs = QTabWidget()
        v.addWidget(tabs)
        tabs.addTab(self._para_tab(), "Párrafo")
        tabs.addTab(self._char_tab(), "Carácter")
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.accept)
        v.addWidget(bb)
        self._fill(self.plist, "para")
        self._fill(self.clist, "char")

    # ------------------------------------------------ comunes
    def _side(self, kind):
        w = QWidget()
        col = QVBoxLayout(w)
        col.setContentsMargins(0, 0, 0, 0)
        lst = QListWidget()
        lst.setStyleSheet(TREE_QSS.replace("QTreeWidget", "QListWidget"))
        col.addWidget(lst, 1)
        h = QHBoxLayout()
        for t, fn in (("Nuevo", lambda: self._new(kind)), ("Duplicar", lambda: self._new(kind, dup=True)),
                      ("Borrar", lambda: self._delete(kind))):
            b = _btn(t, "small")
            b.clicked.connect(fn)
            h.addWidget(b)
        col.addLayout(h)
        return w, lst

    def _fill(self, lst, kind, select: str | None = None):
        self._busy = True
        cur = select or (lst.currentItem().data(Qt.UserRole) if lst.currentItem() else None)
        lst.clear()
        for st in FT.styles(self.doc)[kind]:
            used = self._uses(kind, st["id"])
            it = QListWidgetItem(st["name"] + (f"  ·  {used}" if used else ""))
            it.setData(Qt.UserRole, st["id"])
            lst.addItem(it)
            if st["id"] == cur:
                lst.setCurrentItem(it)
        if lst.currentItem() is None and lst.count():
            lst.setCurrentRow(0)
        self._busy = False
        (self._load_para if kind == "para" else self._load_char)()

    def _uses(self, kind, sid) -> int:
        if kind == "para":
            return sum(1 for t in FT._text_targets(self.doc) if t.get("pstyle") == sid)
        return sum(1 for runs in FT._all_runs(self.doc) for r in runs if r.get("cs") == sid)

    def _cur(self, kind):
        lst = self.plist if kind == "para" else self.clist
        it = lst.currentItem()
        sid = it.data(Qt.UserRole) if it else None
        return (FT.para_style if kind == "para" else FT.char_style)(self.doc, sid or "")

    def _new(self, kind, dup=False):
        base = self._cur(kind)
        name, ok = QInputDialog.getText(self, "Estilo", "Nombre del estilo:",
                                        text=(base["name"] + " (copia)") if dup and base else "")
        if not ok or not name.strip():
            return
        if kind == "para":
            props = {k: v for k, v in base.items() if k in FT.PARA_KEYS} if dup and base else {}
            st = FT.new_para_style(self.doc, name, (base.get("based_on", "") if dup else base["id"]) if base else "",
                                   **props)
        else:
            st = FT.new_char_style(self.doc, name, **({k: v for k, v in base.items() if k in FT.CHAR_KEYS}
                                                     if dup and base else {"b": True}))
        self._apply()
        self._fill(self.plist if kind == "para" else self.clist, kind, st["id"])

    def _delete(self, kind):
        st = self._cur(kind)
        if not st:
            return
        n = self._uses(kind, st["id"])
        if n and QMessageBox.question(self, "Estilos", f"«{st['name']}» lo usan {n} texto(s). Se quedarán con su "
                                                      "aspecto actual, sin estilo. ¿Borrarlo?") != QMessageBox.Yes:
            return
        FT.delete_style(self.doc, kind, st["id"])
        self._apply()
        self._fill(self.plist if kind == "para" else self.clist, kind)

    def _apply(self):
        FT.apply_styles(self.doc)
        self.changed = True
        self.view.canvas.update()

    # ------------------------------------------------ párrafo
    def _para_tab(self):
        w = QWidget()
        h = QHBoxLayout(w)
        side, self.plist = self._side("para")
        side.setMaximumWidth(230)
        h.addWidget(side)
        self.plist.currentItemChanged.connect(lambda *_: self._load_para())
        form = QFormLayout()
        self.p_name = QLineEdit()
        self.p_name.editingFinished.connect(lambda: self._set_para("name", self.p_name.text().strip() or "Estilo"))
        self.p_based = QComboBox()
        self.p_based.activated.connect(lambda _: self._set_para("based_on", self.p_based.currentData()))
        self.p_font = QFontComboBox()
        self.p_font.currentFontChanged.connect(lambda f: self._set_para("font", f.family()))
        self.p_size = QDoubleSpinBox()
        self.p_size.setRange(1, 5000)
        self.p_size.setDecimals(1)
        self.p_size.setSuffix(" px")
        self.p_size.editingFinished.connect(lambda: self._set_para("size", self.p_size.value()))
        self.p_pt = _label("", "meta")
        sz = QHBoxLayout()
        sz.addWidget(self.p_size)
        sz.addWidget(self.p_pt)
        self.p_bold, self.p_italic, self.p_upper = QCheckBox("Negrita"), QCheckBox("Cursiva"), QCheckBox("Mayúsculas")
        for cb, k in ((self.p_bold, "bold"), (self.p_italic, "italic"), (self.p_upper, "upper")):
            cb.toggled.connect(lambda on, k=k: self._set_para(k, on))
        chk = QHBoxLayout()
        for cb in (self.p_bold, self.p_italic, self.p_upper):
            chk.addWidget(cb)
        self.p_color = QPushButton()
        self.p_color.clicked.connect(self._para_color)
        self.p_align = QComboBox()
        for k, n in (("left", "Izquierda"), ("center", "Centro"), ("right", "Derecha"), ("justify", "Justificado")):
            self.p_align.addItem(n, k)
        self.p_align.activated.connect(lambda _: self._set_para("align", self.p_align.currentData()))
        self.p_line = QDoubleSpinBox()
        self.p_line.setRange(0.6, 4)
        self.p_line.setSingleStep(0.05)
        self.p_line.setDecimals(2)
        self.p_line.editingFinished.connect(lambda: self._set_para("line", self.p_line.value()))
        self.p_spacing = QDoubleSpinBox()
        self.p_spacing.setRange(-5, 30)
        self.p_spacing.setSingleStep(0.5)
        self.p_spacing.editingFinished.connect(lambda: self._set_para("spacing", self.p_spacing.value()))
        self.p_list = QComboBox()
        for k, n in G.LIST_KINDS.items():
            self.p_list.addItem(n, k)
        self.p_list.activated.connect(lambda _: self._set_para("list", self.p_list.currentData()))
        form.addRow("Nombre", self.p_name)
        form.addRow("Basado en", self.p_based)
        form.addRow("Fuente", self.p_font)
        form.addRow("Tamaño", sz)
        form.addRow("", chk)
        form.addRow("Color", self.p_color)
        form.addRow("Alineación", self.p_align)
        form.addRow("Interlineado", self.p_line)
        form.addRow("Espaciado de letras", self.p_spacing)
        form.addRow("Lista", self.p_list)
        hint = _label("Lo que no defines se hereda del estilo base. Cambiar un estilo cambia todos los textos que "
                      "lo usan, salvo lo que se cambió a mano en cada uno.", "meta")
        hint.setWordWrap(True)
        form.addRow(hint)
        box = QWidget()
        box.setLayout(form)
        h.addWidget(box, 1)
        return w

    def _load_para(self):
        st = self._cur("para")
        if self._busy:
            return
        self._busy = True
        for wdg in (self.p_name, self.p_based, self.p_font, self.p_size, self.p_bold, self.p_italic, self.p_upper,
                    self.p_color, self.p_align, self.p_line, self.p_spacing, self.p_list):
            wdg.setEnabled(st is not None)
        if st:
            r = FT.resolve_para(self.doc, st["id"])
            self.p_name.setText(st["name"])
            self.p_based.clear()
            self.p_based.addItem("— Ninguno —", "")
            for o in FT.styles(self.doc)["para"]:
                if o["id"] != st["id"]:
                    self.p_based.addItem(o["name"], o["id"])
            self.p_based.setCurrentIndex(max(0, self.p_based.findData(st.get("based_on", ""))))
            self.p_font.setCurrentFont(QFont(r.get("font", "Segoe UI")))
            self.p_size.setValue(float(r.get("size", 24)))
            self.p_pt.setText(f"{float(r.get('size', 24)) * 72 / self.doc.get('dpi', 96):.1f} pt")
            self.p_bold.setChecked(bool(r.get("bold")))
            self.p_italic.setChecked(bool(r.get("italic")))
            self.p_upper.setChecked(bool(r.get("upper")))
            self.view._swatch(self.p_color, r.get("color", "#000000"))
            self.p_align.setCurrentIndex(max(0, self.p_align.findData(r.get("align", "left"))))
            self.p_line.setValue(float(r.get("line", 1.2)))
            self.p_spacing.setValue(float(r.get("spacing", 0)))
            self.p_list.setCurrentIndex(max(0, self.p_list.findData(r.get("list", ""))))
        self._busy = False

    def _set_para(self, k, v):
        st = self._cur("para")
        if self._busy or not st:
            return
        if k == "based_on":
            chain, s = set(), FT.para_style(self.doc, v or "")      # sin bucles
            while s and s["id"] not in chain:
                chain.add(s["id"])
                s = FT.para_style(self.doc, s.get("based_on") or "")
            if st["id"] in chain:
                return self._load_para()
        if k != "name" and k != "based_on" and FT.resolve_para(self.doc, st["id"]).get(k) == v:
            return
        st[k] = v
        self._apply()
        if k in ("name", "based_on"):
            self._fill(self.plist, "para")
        else:
            self._load_para()

    def _para_color(self):
        st = self._cur("para")
        if not st:
            return
        c = QColorDialog.getColor(QColor(FT.resolve_para(self.doc, st["id"]).get("color", "#000000")[:7]), self)
        if c.isValid():
            self._set_para("color", c.name().upper())

    # ------------------------------------------------ carácter
    def _char_tab(self):
        w = QWidget()
        h = QHBoxLayout(w)
        side, self.clist = self._side("char")
        side.setMaximumWidth(230)
        h.addWidget(side)
        self.clist.currentItemChanged.connect(lambda *_: self._load_char())
        form = QFormLayout()
        self.c_name = QLineEdit()
        self.c_name.editingFinished.connect(lambda: self._set_char("name", self.c_name.text().strip() or "Estilo"))
        self.c_checks = {}
        row = QHBoxLayout()
        for k, n in (("b", "Negrita"), ("i", "Cursiva"), ("u", "Subrayado"), ("s", "Tachado")):
            cb = QCheckBox(n)
            cb.toggled.connect(lambda on, k=k: self._set_char(k, on or None))
            self.c_checks[k] = cb
            row.addWidget(cb)
        self.c_use_color = QCheckBox("Con color propio")
        self.c_use_color.toggled.connect(lambda on: self._set_char("color", "#F50D8A" if on else None))
        self.c_color = QPushButton()
        self.c_color.clicked.connect(self._char_color)
        cr = QHBoxLayout()
        cr.addWidget(self.c_use_color)
        cr.addWidget(self.c_color)
        self.c_k = QSpinBox()
        self.c_k.setRange(30, 300)
        self.c_k.setSuffix(" %")
        self.c_k.editingFinished.connect(lambda: self._set_char("k", self.c_k.value() / 100 if self.c_k.value() != 100
                                                                 else None))
        form.addRow("Nombre", self.c_name)
        form.addRow("", row)
        form.addRow("Color", cr)
        form.addRow("Tamaño", self.c_k)
        hint = _label("Se aplican a palabras sueltas en «Editar artículo…» (doble clic en un marco de artículo).",
                      "meta")
        hint.setWordWrap(True)
        form.addRow(hint)
        box = QWidget()
        box.setLayout(form)
        h.addWidget(box, 1)
        return w

    def _load_char(self):
        st = self._cur("char")
        if self._busy:
            return
        self._busy = True
        for wdg in (self.c_name, self.c_use_color, self.c_color, self.c_k, *self.c_checks.values()):
            wdg.setEnabled(st is not None)
        if st:
            self.c_name.setText(st["name"])
            for k, cb in self.c_checks.items():
                cb.setChecked(bool(st.get(k)))
            self.c_use_color.setChecked(bool(st.get("color")))
            self.c_color.setEnabled(bool(st.get("color")))
            self.view._swatch(self.c_color, st.get("color") or "#00000000")
            self.c_k.setValue(round(float(st.get("k", 1.0)) * 100))
        self._busy = False

    def _set_char(self, k, v):
        st = self._cur("char")
        if self._busy or not st:
            return
        if v is None:
            st.pop(k, None)
        else:
            st[k] = v
        self._apply()
        if k == "name":
            self._fill(self.clist, "char")
        else:
            self._load_char()

    def _char_color(self):
        st = self._cur("char")
        if st:
            c = QColorDialog.getColor(QColor((st.get("color") or "#F50D8A")[:7]), self)
            if c.isValid():
                self._set_char("color", c.name().upper())


class StoryEditor(QDialog):
    """Texto completo de un artículo (todos sus marcos), con estilos de carácter por palabras."""

    def __init__(self, view: "FlowView", story: dict):
        super().__init__(view)
        from PySide6.QtWidgets import QTextEdit
        self.view, self.doc, self.story = view, view.doc, story
        self.setWindowTitle("Editar artículo")
        self.resize(760, 640)
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Párrafo"))
        self.ps = QComboBox()
        self.ps.addItem("— Sin estilo —", "")
        for st in FT.styles(self.doc)["para"]:
            self.ps.addItem(st["name"], st["id"])
        self.ps.setCurrentIndex(max(0, self.ps.findData(story.get("pstyle", ""))))
        top.addWidget(self.ps)
        top.addSpacing(12)
        top.addWidget(QLabel("Carácter"))
        self.cs = QComboBox()
        for st in FT.styles(self.doc)["char"]:
            self.cs.addItem(st["name"], st["id"])
        top.addWidget(self.cs)
        b = _btn("Aplicar a lo seleccionado", "small")
        b.clicked.connect(self._apply_cs)
        top.addWidget(b)
        b = _btn("Quitar formato", "small", "Lo seleccionado vuelve al estilo del párrafo")
        b.clicked.connect(lambda: self._apply_cs(clear=True))
        top.addWidget(b)
        top.addStretch(1)
        b = _btn("Nota al pie…", "small", "Llamada en el cursor y su nota al pie del marco donde caiga")
        b.clicked.connect(lambda: FX.insert_note(self))
        top.addWidget(b)
        b = _btn("Importar texto…", "small", ".txt, .md o .docx: sustituye el texto")
        b.clicked.connect(self._import)
        top.addWidget(b)
        v.addLayout(top)
        self.ed = QTextEdit()
        self.ed.setAcceptRichText(False)
        self.ed.setStyleSheet("QTextEdit { background: #f5f6fa; color: #05070F; border: 1px solid #1f2534; "
                              "border-radius: 4px; font-size: 11pt; padding: 8px; }")
        v.addWidget(self.ed, 1)
        self.notes = copy.deepcopy(story.get("notes") or {})
        FX.notes_panel(self, v)
        self.info = _label("", "meta")
        v.addWidget(self.info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._load(story.get("text", ""), FT._story_runs(story))
        self.ed.textChanged.connect(self._count)
        self._count()

    def _fmt(self, r: dict):
        from PySide6.QtGui import QTextCharFormat
        f = QTextCharFormat()
        f.setFontWeight(QFont.Bold if r.get("b") else QFont.Normal)
        f.setFontItalic(bool(r.get("i")))
        f.setFontUnderline(bool(r.get("u")))
        f.setFontStrikeOut(bool(r.get("s")))
        if r.get("color"):
            f.setForeground(QColor(r["color"][:7]))
        else:
            f.setForeground(QColor("#05070F"))
        f.setProperty(_UP_CS, r.get("cs") or "")
        f.setProperty(_UP_K, float(r.get("k") or 0.0))
        f.setProperty(_UP_FN, r.get("fn") or "")
        if r.get("fn"):
            from PySide6.QtGui import QTextCharFormat
            f.setVerticalAlignment(QTextCharFormat.AlignSuperScript)
        return f

    def _load(self, text, runs):
        from PySide6.QtGui import QTextCursor
        self.ed.clear()
        c = QTextCursor(self.ed.document())
        for r in runs or [{"t": text}]:
            c.insertText(r.get("t", ""), self._fmt(r))
        self.ed.moveCursor(QTextCursor.Start)

    def result_text(self) -> tuple[str, list | None]:
        runs, d = [], self.ed.document()
        b = d.begin()
        first = True
        while b.isValid():
            if not first:
                runs.append({"t": "\n"})
            first = False
            it = b.begin()
            while not it.atEnd():
                fr = it.fragment()
                f = fr.charFormat()
                r = {"t": fr.text()}
                if f.fontWeight() >= QFont.Bold:
                    r["b"] = True
                if f.fontItalic():
                    r["i"] = True
                if f.fontUnderline():
                    r["u"] = True
                if f.fontStrikeOut():
                    r["s"] = True
                col = f.foreground().color().name().upper()
                if col != "#05070F":
                    r["color"] = col
                if f.property(_UP_CS):
                    r["cs"] = f.property(_UP_CS)
                if f.property(_UP_K):
                    r["k"] = float(f.property(_UP_K))
                if f.property(_UP_FN):         # llamada de nota: el número; lo escrito pegado a ella, texto normal
                    num = len(r["t"]) - len(r["t"].lstrip("0123456789"))
                    rest = r["t"][num:]
                    r.update(t=r["t"][:num] or "0", fn=f.property(_UP_FN), sup=True)
                    runs.append(r)
                    if rest:
                        runs.append({k: x for k, x in r.items() if k not in ("fn", "sup")} | {"t": rest})
                    it += 1
                    continue
                runs.append(r)
                it += 1
            b = b.next()
        runs = FT._merge_runs(runs)
        text = "".join(r["t"] for r in runs)
        return text, (runs if any(len(r) > 1 for r in runs) else None)

    def pstyle(self) -> str:
        return self.ps.currentData() or ""

    def _apply_cs(self, clear=False):
        c = self.ed.textCursor()
        if not c.hasSelection():
            return
        st = None if clear else FT.char_style(self.doc, self.cs.currentData() or "")
        r = dict({k: st[k] for k in FT.CHAR_KEYS if k in st}, cs=st["id"]) if st else {}
        c.setCharFormat(self._fmt(r))

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar texto", "", "Texto (*.txt *.md *.markdown *.docx)")
        if path:
            try:
                text, runs = FT.read_text_file(path)
            except Exception as ex:
                return QMessageBox.warning(self, "Flow", f"No se pudo leer:\n{ex}")
            self._load(text, runs)

    def _count(self):
        t = self.ed.toPlainText()
        shown = self.story.get("shown", len(self.story.get("text", "")))
        total = max(1, len(self.story.get("text", "")))
        self.info.setText(f"{len(t.split())} palabras · {len(t)} caracteres · en {len(self.story['frames'])} "
                          f"marco(s)" + (f" · al abrir cabía el {100 * shown // total} %"
                                         if self.story.get("overflow") else ""))


# ---------------------------------------------------------------------- combinar datos
class MergeDialog(QDialog):
    """Elegir la hoja, ver sus columnas y qué campos usa la plantilla, y crear el documento combinado."""

    def __init__(self, view: "FlowView"):
        super().__init__(view)
        self.view, self.doc = view, view.doc
        self.columns, self.rows, self.path = [], [], ""
        self.result_doc, self.warnings = None, []
        self.setWindowTitle("Combinar datos")
        self.resize(720, 560)
        v = QVBoxLayout(self)
        intro = _label("Una fila de la hoja = una versión del diseño (invitaciones, credenciales, diplomas, "
                       "tarjetas…). En los textos escribe <b>{{Nombre}}</b> con el nombre de la columna; en un marco "
                       "de foto, pon la columna en «Campo de foto». Se crea un documento nuevo: este no cambia.",
                       "meta")
        intro.setWordWrap(True)
        v.addWidget(intro)
        h = QHBoxLayout()
        self.file_lbl = _label("Ninguna hoja elegida", "meta")
        h.addWidget(self.file_lbl, 1)
        b = _btn("Elegir hoja…", "small", "CSV (coma, punto y coma o tabulador) o Excel .xlsx (primera hoja)")
        b.clicked.connect(self.choose)
        h.addWidget(b)
        v.addLayout(h)
        self.table = QTreeWidget()
        self.table.setStyleSheet(TREE_QSS)
        self.table.setRootIsDecorated(False)
        v.addWidget(self.table, 1)
        self.fields_lbl = _label("", "meta")
        self.fields_lbl.setWordWrap(True)
        v.addWidget(self.fields_lbl)
        form = QFormLayout()
        self.which = QComboBox()
        self.which.addItem(f"Solo la página actual ({view.page + 1})", "current")
        self.which.addItem(f"Todas las páginas ({len(self.doc['pages'])}) por registro", "all")
        self.which.currentIndexChanged.connect(self._refresh)
        form.addRow("Plantilla", self.which)
        g = QHBoxLayout()
        self.cols, self.grows = QSpinBox(), QSpinBox()
        for sb in (self.cols, self.grows):
            sb.setRange(1, 12)
            sb.valueChanged.connect(self._refresh)
            g.addWidget(sb)
        g.insertWidget(1, QLabel("×"))
        g.addWidget(_label("(columnas × filas; el diseño de un registro va en la primera celda)", "meta"), 1)
        form.addRow("Registros por página", g)
        v.addLayout(form)
        self.summary = _label("", "meta")
        v.addWidget(self.summary)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = bb.button(QDialogButtonBox.Ok)
        self.ok.setText("Crear documento")
        bb.accepted.connect(self.run)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._refresh()

    def pages(self):
        return [self.view.page] if self.which.currentData() == "current" else None

    def load(self, path: str):
        try:
            self.columns, self.rows = MG.read_table(path)
        except Exception as ex:
            return QMessageBox.warning(self, "Combinar datos", f"No se pudo leer la hoja:\n{ex}")
        self.path = path
        self.file_lbl.setText(f"{os.path.basename(path)} · {len(self.rows)} registros · {len(self.columns)} columnas")
        self.table.clear()
        self.table.setColumnCount(len(self.columns))
        self.table.setHeaderLabels(self.columns)
        for r in self.rows[:200]:
            self.table.addTopLevelItem(QTreeWidgetItem([r[c] for c in self.columns]))
        self._refresh()

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Hoja de datos", "", "Hojas (*.csv *.txt *.xlsx *.xlsm)")
        if path:
            self.load(path)

    def _refresh(self):
        per = self.cols.value() * self.grows.value()
        self.which.setEnabled(per == 1)
        if per > 1:
            self.which.setCurrentIndex(0)
        t, im = MG.fields_in(self.doc, self.pages())
        used = sorted(t | im)
        have = {MG._key(c) for c in self.columns}
        if used:
            txt = "Campos de la plantilla: " + ", ".join(
                f"<b>{f}</b>" if not self.columns or f in have else f"<span style='color:#e5484d'>{f} (no está)</span>"
                for f in used)
        else:
            txt = "<span style='color:#e8b04a'>La plantilla no tiene campos: escribe {{Columna}} en un texto.</span>"
        self.fields_lbl.setText(txt)
        n = len(self.rows)
        pages = -(-n // per) if per > 1 else n * (1 if self.pages() else len(self.doc["pages"]))
        self.summary.setText(f"Saldrán {pages} página(s)." if n else "")
        self.ok.setEnabled(bool(n) and pages <= MG.MAX_PAGES)

    def run(self):
        try:
            self.result_doc, self.warnings = MG.merge(self.doc, self.rows, os.path.dirname(self.path), self.pages(),
                                                      self.cols.value(), self.grows.value())
        except ValueError as ex:
            return QMessageBox.information(self, "Combinar datos", str(ex))
        self.accept()
