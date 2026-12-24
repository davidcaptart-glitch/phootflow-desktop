"""VECTOR: herramienta Pintar (raster) — ILLUSTRATION STUDIO fase 1b.

Vive aparte de `vector_canvas` para que el lienzo solo tenga que llamarla (pocas líneas allí):

- `RasterTool.press/move/release(wx, wy, sample)` desde el ratón o la tableta (las muestras ya vienen con la
  presión del perfil del dispositivo, `draw.qt_input`).
- Pinta en el nodo raster de arriba de la capa activa; si no hay, crea uno que cubre la mesa bajo el punto (o la
  actual) en el mismo paso del historial que el trazo.
- Mientras se pinta, el lienzo usa la caché en tres partes: lo de debajo del nodo y lo de encima se pintan **una
  vez** al empezar; en cada fotograma solo se vuelve a pintar el nodo (`paint_live`). Al soltar, el trazo entra
  en el historial (`vector_raster.commit`) y el lienzo vuelve a su caché de siempre.
"""
from __future__ import annotations

import math
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap

import vector_geom as VG
import vector_model as VM
import vector_ops as VO
import vector_raster as VRA
import vector_render as VR
from draw import dabs as DB
from draw import library as DL
from draw.input import Sample
from draw.stabilize import Stabilizer

DEFAULT_BRUSH = "pf.pencil"
ALIASES = {"pencil": "pf.pencil", "ink": "pf.ink", "airbrush": "pf.airbrush", "eraser": "pf.eraser"}  # fase 1


def _canvas_bg() -> str:
    import vector_canvas as VC
    return VC.CANVAS_BG


def leaf_order(doc: dict) -> list[str]:
    """Ids de los nodos que no son grupo, en el orden en que se pintan."""
    out = []

    def rec(n):
        if n.get("type") == "group":
            for c in n.get("children", ()):
                rec(c)
        else:
            out.append(n["id"])
    for lay in VM.layers(doc):
        rec(lay)
    return out


def mask_owner(doc: dict, sel, layer_id: str | None):
    """Lo elegido con máscara de pintura (el primero) o, si no, la capa activa si tiene."""
    for i in list(sel or ()) + ([layer_id] if layer_id else []):
        n = VM.find(doc, i)[0]
        if n is not None and isinstance(n.get("mask"), dict) and n["mask"].get("type") == "raster":
            return n
    return None


def top_raster(doc: dict, layer_id: str | None):
    """El nodo raster visible y sin bloquear más alto de la capa (sin entrar en grupos)."""
    lay = VM.find(doc, layer_id)[0] if layer_id else None
    if lay is None:
        return None
    for c in reversed(lay.get("children", [])):
        if c.get("type") == "raster" and c.get("visible", True) and not c.get("locked"):
            return c
    return None


class RasterTool:
    def __init__(self, canvas):
        self.cv = canvas
        self._bid = DEFAULT_BRUSH
        self._lib_own = False                # biblioteca de la ventana (se recuerdan los recientes)
        self.brushes: dict[str, dict] = {}   # copias de trabajo (tamaño, opacidad y flujo tocados en la barra)
        self._lib = None
        self.color = "#05070F"
        self.erase = False          # modo borrador de la herramienta (además de la punta trasera del lápiz)
        self.mask_mode = False      # pintar en la máscara de pintura de lo elegido o de la capa activa
        self.d = None               # trazo en curso
        self.below = self.above = None

    # ---- pincel
    @property
    def library(self) -> DL.Library:
        """La biblioteca de pinceles (`draw.library`) en la carpeta de configuración de la ventana."""
        if self._lib is None:
            w, cfg = self.cv, None
            while w is not None and cfg is None:
                cfg = getattr(w, "cfg_dir", None)
                w = w.parent() if hasattr(w, "parent") else None
            self._lib_own = cfg is not None
            if cfg is None:   # sin ventana (pruebas): solo los incluidos, sin escribir nada
                self._lib = DL.Library(os.path.join(os.path.dirname(DL.BUILTIN_DIR), "_ninguna_"))
            else:
                self._lib = DL.Library(cfg)
        return self._lib

    @property
    def brush_key(self) -> str:
        """El pincel activo: la clave de la fase 1 si la tiene (la barra de Vector la usa), si no su id."""
        return next((k for k, v in ALIASES.items() if v == self._bid), self._bid)

    @brush_key.setter
    def brush_key(self, key: str) -> None:
        self._bid = ALIASES.get(key, key)

    def set_library(self, lib: DL.Library) -> None:
        self._lib, self._lib_own = lib, True
        self.brushes.clear()

    def _working(self, bid: str) -> dict | None:
        b = self.brushes.get(bid)
        if b is None:
            d = self.library.get(bid)
            if d is None:
                legacy = next((k for k, v in ALIASES.items() if v == bid), None)
                d = dict(DB.BASIC[legacy], id=bid) if legacy else None   # sin biblioteca: los de la fase 1
            if d is None:
                return None
            b = self.brushes[bid] = d
        return b

    @property
    def brush(self) -> dict:
        b = self._working(self._bid)
        if b is None:
            self._bid = DEFAULT_BRUSH
            b = self._working(DEFAULT_BRUSH) or dict(DB.BASIC["pencil"], id=DEFAULT_BRUSH)
        return b

    def brush_choices(self) -> list[tuple[str, str, str]]:
        """(id, nombre, categoría) de todos los pinceles de la biblioteca, para un selector."""
        return [(b["id"], b["name"], b.get("category") or "Otros") for b in self.library.all()]

    def set_brush(self, key: str) -> None:
        """Elige pincel por id de la biblioteca (o por la clave de la fase 1: pencil, ink, airbrush, eraser)."""
        bid = ALIASES.get(key, key)
        if self._working(bid) is None:
            return
        self._bid = bid
        self.erase = self.brush.get("blend") == "erase"
        if self._lib is not None and self._lib_own:
            try:
                self._lib.used(bid)
            except OSError:
                pass

    def reset_brush(self) -> None:
        """Deshace los cambios de la barra en el pincel activo (vuelve al de la biblioteca)."""
        self.brushes.pop(self._bid, None)

    def set_size(self, size: float) -> None:
        self.brush["size"] = max(0.5, min(2000.0, float(size)))

    def screen_radius(self) -> float:
        d = self.d
        n = d["node"] if d else top_raster(self.cv.doc, self.cv.active_layer) if self.cv.doc else None
        k = VRA.px_scale(VG.world_matrix(self.cv.doc, n["id"]), n) if n is not None else 1.0
        return max(1.0, self.brush["size"] * k * self.cv.zoom / 2)

    @property
    def active(self) -> bool:
        return self.d is not None

    # ---- trazo
    def press(self, wx: float, wy: float, s: Sample) -> bool:
        cv = self.cv
        lay = VM.find(cv.doc, cv.active_layer)[0]
        if lay is None or lay.get("locked") or not lay.get("visible", True):
            cv.message.emit("La capa activa está bloqueada u oculta: no se puede pintar en ella")
            return False
        erase = self.erase or s.eraser
        c = cv.brush_color()
        self.color = c if isinstance(c, str) else self.color   # con degradado en el relleno: el último plano
        if self.mask_mode:
            owner = mask_owner(cv.doc, cv.sel, cv.active_layer)
            if owner is None:
                cv.message.emit("Lo elegido (o la capa activa) no tiene máscara de pintura")
                return False
            tx = cv.begin("Borrar en la máscara" if erase else "Pintar en la máscara")
            node = owner["mask"]
            m = VG.mul(VG.world_matrix(cv.doc, owner["id"]), node.get("transform", VM.IDENTITY))
            color = "#000000"
        else:
            tx = cv.begin("Borrar píxeles" if erase else "Pintar")
            node = top_raster(cv.doc, cv.active_layer)
            if node is None:
                if erase:
                    tx.cancel()
                    cv.message.emit("No hay pintura en la capa activa")
                    return False
                node = self._new_node(tx, wx, wy)
            owner = node
            m = VG.world_matrix(cv.doc, node["id"])
            color = self.color
        brush = dict(self.brush)   # tamaño en píxeles del nodo (como en cualquier programa de pintura)
        self.d = {"tx": tx, "node": node, "owner": owner, "m": m,
                  "stroke": VRA.begin(node, brush, color, erase), "stab": Stabilizer(int(brush.get("stab", 0)))}
        self._cache_parts(owner["id"])
        self.move(wx, wy, s)
        return True

    def _new_node(self, tx, wx, wy) -> dict:
        cv = self.cv
        k = cv._artboard_at(wx, wy)
        if k < 0:
            k = cv.current_artboard()
        if k >= 0:
            a = cv.doc["artboards"][k]
            x, y, w, h = a["x"], a["y"], a["w"], a["h"]
        else:
            x, y = wx - 1000, wy - 1000
            w = h = 2000
        Li = cv._layer_inv()
        lx, ly = VG.apply(Li, x, y)
        sc = math.sqrt(abs(Li[0] * Li[3] - Li[1] * Li[2])) or 1.0
        n = VRA.make(lx, ly, max(1, round(w)), max(1, round(h)), scale=sc)
        n["name"] = "Pintura"
        VO.add_node(tx, cv.doc, n, cv.active_layer)
        return n

    def move(self, wx: float, wy: float, s: Sample) -> None:
        d = self.d
        if d is None:
            return
        x, y, p = d["stab"].add(wx, wy, s.p)
        px, py = VRA.world_to_px(d["node"], d["m"], x, y)
        d["stroke"].add([Sample(px, py, p)])
        if VRA.flushed(d["node"], d["stroke"].flush()):
            self.cv.update()

    def release(self) -> None:
        d = self.d
        if d is None:
            return
        tail = [VRA.world_to_px(d["node"], d["m"], x, y) + (p,) for x, y, p in d["stab"].finish()]
        d["stroke"].add([Sample(px, py, p) for px, py, p in tail])
        VRA.flushed(d["node"], d["stroke"].flush())
        edit = d["stroke"].end("Pintar")
        self.d = None
        self.below = self.above = None
        if not VRA.commit(d["tx"], d["node"], edit) and not d["tx"].ops:
            d["tx"].cancel()
            self.cv.touch()
            return
        self.cv.commit(d["tx"])

    def cancel(self) -> None:
        if self.d is not None:
            d, self.d = self.d, None
            edit = d["stroke"].end()
            if edit is not None:
                edit.undo(VRA.pixels(d["node"]).surface)
                VRA.pixels(d["node"]).touch(list(edit.keys()))
            d["tx"].cancel()
            self.below = self.above = None
            self.cv.touch()

    # ---- caché en tres partes
    def _cache_parts(self, nid: str) -> None:
        cv = self.cv
        order = leaf_order(cv.doc)
        own = VM.find(cv.doc, nid)[0]
        mine = {x["id"] for x, _, _ in VM.walk(own)} if own is not None else {nid}  # un grupo o capa: sus hojas
        idx = [k for k, x in enumerate(order) if x in mine]
        i0, i1 = (idx[0], idx[-1]) if idx else (len(order), len(order) - 1)
        before, after = set(order[:i0]), set(order[i1 + 1:])
        dpr = cv.devicePixelRatioF()
        size = (round(cv.width() * dpr), round(cv.height() * dpr))

        def render(skip, base: bool):
            pm = QPixmap(*size)
            pm.setDevicePixelRatio(dpr)
            pm.fill(QColor(_canvas_bg()) if base else Qt.transparent)
            q = QPainter(pm)
            q.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            if base:
                cv._paint_artboards(q)
                if cv.view_opt("grid"):
                    cv._paint_grid(q)
            q.setTransform(VR.qtransform(cv.view()))
            VR.paint_document(q, cv.doc, skip=skip, screen=True)
            q.end()
            return pm
        self.below = render(after | {nid}, True)
        self.above = render(before | {nid}, False)

    def paint_live(self, p: QPainter) -> bool:
        """Pinta el lienzo durante el trazo (debajo + el nodo + encima). False si no hay trazo."""
        d = self.d
        if d is None or self.below is None:
            return False
        cv = self.cv
        p.drawPixmap(0, 0, self.below)
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        own = d["owner"]
        p.setTransform(VR.qtransform(VG.mul(cv.view(), VG.parent_matrix(cv.doc, own["id"]))))
        op = 1.0
        for a in VM.parent_chain(cv.doc, own["id"]):   # opacidad de los grupos que lo contienen
            op *= float(a.get("opacity", 1.0))
        VR.paint_node(p, own, op)   # con su fusión y su máscara
        p.restore()
        p.drawPixmap(0, 0, self.above)
        return True
