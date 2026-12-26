"""FASHION · Lienzo del patrón (fase 2): las piezas en plano, a escala, con las capas de arte encima.

Cada pieza se dibuja vista por fuera, con su contorno de corte, el margen de costura discontinuo, su nombre y su
tamaño en cm. Las capas se eligen con un clic, se mueven arrastrando (también de una pieza a otra), se escalan desde
las esquinas y se giran desde el asa de arriba, con una etiqueta de tamaño en cm. Regla en cm arriba y a la izquierda,
rueda = zoom, botón derecho o central = desplazar, flechas = mover 1 mm (con Mayús 10 mm). Las imágenes que se
sueltan desde el Explorador se colocan donde caen.

El lienzo modifica la capa (un dict del documento) mientras se arrastra y avisa con `layerEdited(id, final)`; quien
lo usa guarda el paso en el historial cuando `final` es True.
"""
from __future__ import annotations

import math
import os

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF)
from PySide6.QtWidgets import QWidget

import fashion_design as DZ
import fashion_pattern as P
import theme as T
from textos import coma

GAP = 70.0          # mm entre piezas
RULER = 18          # px
ORDER = ["front", "back", "sleeve_l", "sleeve_r", "hood_l", "hood_r", "collar", "neckband", "cuff_l", "cuff_r",
         "hemband", "pocket", "placket", "label_in"]


def _layout(pieces: list) -> dict:
    """Posición de cada pieza en el lienzo (mm, y hacia abajo): filas de piezas grandes, luego las pequeñas."""
    order = sorted(pieces, key=lambda p: ORDER.index(p["id"]) if p["id"] in ORDER else 99)
    out, x, y, row_h = {}, 0.0, 0.0, 0.0
    max_w = 0.0
    for p in order:
        o = np.asarray(P.outline(p), float)
        lo, hi = o.min(axis=0), o.max(axis=0)
        max_w = max(max_w, 2 * (hi[0] - lo[0]) + GAP)
    max_w = max(max_w, 900.0)
    for p in order:
        o = np.asarray(P.outline(p), float)
        lo, hi = o.min(axis=0), o.max(axis=0)
        w, h = hi[0] - lo[0], hi[1] - lo[1]
        if x > 0 and x + w > max_w:
            x, y, row_h = 0.0, y + row_h + GAP + 30, 0.0
        out[p["id"]] = {"piece": p, "ox": x, "oy": y, "lo": lo, "hi": hi, "outline": o}
        x += w + GAP
        row_h = max(row_h, h)
    return out


class PatternCanvas(QWidget):
    layerSelected = Signal(str)                 # "" = ninguna
    selectionChanged = Signal(list)             # ids elegidos (la principal primero), al cambiar con Ctrl/Mayús
    layerEdited = Signal(str, bool)             # id, final (soltar el ratón: guardar en el historial)
    pieceClicked = Signal(str)
    filesDropped = Signal(list, str, float, float)   # rutas, pieza ("" fuera), x, y (mm del patrón)
    deleteRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.nudged = False                     # el último layerEdited vino de las flechas
        self.multi: list[str] = []              # además de `sel`, las otras capas elegidas
        self._start: dict = {}                  # estado de partida del conjunto al arrastrar
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(300, 240)
        self.lay: dict = {}
        self.layers: list = []
        self.colors: dict = {}
        self.tex: dict = {}
        self.sel: str | None = None
        self.scope: str | None = None
        self.zoom, self.pan = 0.5, QPointF(40, 40)
        self._drag = None
        self._moved = False                     # el arrastre en marcha ya ha cambiado algo
        self._snap_x = None
        self._fitted = self._auto = False

    # ------------------------------------------------------------------ datos
    def set_garment(self, pieces: list, colors: dict, layers: list, refit: bool = False) -> None:
        same = set(self.lay) == {p["id"] for p in pieces}
        self.lay = _layout(pieces)
        self.colors, self.layers = colors, layers
        if refit or not same or not self._fitted:
            self.fit()
        self.update()

    def set_layers(self, layers: list) -> None:
        self.layers = layers
        self.update()

    def set_textures(self, tex: dict, replace: bool = False) -> None:
        if replace:
            self.tex = {}
        for k, v in tex.items():
            if v is None:
                self.tex.pop(k, None)
            else:
                self.tex[k] = v
        self.update()

    def set_selected(self, lid: str | None, others: list | None = None) -> None:
        self.sel = lid
        self.multi = [i for i in (others or []) if i != lid] if lid else []
        self.update()

    def selection(self) -> list[str]:
        """Ids elegidos que siguen existiendo; el primero es el de las asas."""
        ids = {L["id"] for L in self.layers}
        return [i for i in ([self.sel] if self.sel else []) + self.multi if i in ids]

    def _sel_layers(self) -> list[dict]:
        ids = self.selection()
        return [L for L in self.layers if L["id"] in ids]

    def _toggle(self, lid: str) -> None:
        cur = self.selection()
        if lid in cur:
            cur.remove(lid)
        else:
            cur.append(lid)
        self.sel = cur[0] if cur else None
        self.multi = cur[1:]
        self.layerSelected.emit(self.sel or "")
        self.selectionChanged.emit(cur)

    def set_scope(self, pid: str | None) -> None:
        self.scope = pid
        self.update()

    def fit(self) -> None:
        if not self.lay or self.width() < 50:
            return
        lo = np.array([min(v["ox"] for v in self.lay.values()), min(v["oy"] for v in self.lay.values())])
        hi = np.array([max(v["ox"] + v["hi"][0] - v["lo"][0] for v in self.lay.values()),
                       max(v["oy"] + v["hi"][1] - v["lo"][1] for v in self.lay.values()) + 30])
        w, h = self.width() - RULER - 40, self.height() - RULER - 40
        self.zoom = max(0.05, min(w / (hi[0] - lo[0]), h / (hi[1] - lo[1])))
        self.pan = QPointF(RULER + 20 + (w - (hi[0] - lo[0]) * self.zoom) / 2 - lo[0] * self.zoom,
                           RULER + 20 + (h - (hi[1] - lo[1]) * self.zoom) / 2 - lo[1] * self.zoom)
        self._fitted = self._auto = True     # hasta que se acerque o se mueva a mano
        self.update()

    def resizeEvent(self, e) -> None:
        if not self._fitted or self._auto:       # el panel cambia de ancho: el patrón sigue entero a la vista
            self.fit()
        super().resizeEvent(e)

    # ------------------------------------------------------------------ coordenadas
    def to_screen(self, pid: str, pts) -> np.ndarray:
        L = self.lay[pid]
        p = np.asarray(pts, float).reshape(-1, 2)
        cx = L["ox"] + p[:, 0] - L["lo"][0]
        cy = L["oy"] + L["hi"][1] - p[:, 1]
        return np.stack([self.pan.x() + cx * self.zoom, self.pan.y() + cy * self.zoom], 1)

    def to_pattern(self, pid: str, sp: QPointF) -> np.ndarray:
        L = self.lay[pid]
        cx = (sp.x() - self.pan.x()) / self.zoom
        cy = (sp.y() - self.pan.y()) / self.zoom
        return np.array([cx - L["ox"] + L["lo"][0], L["hi"][1] - (cy - L["oy"])])

    def piece_at(self, sp: QPointF) -> str | None:
        for pid, L in self.lay.items():
            q = self.to_pattern(pid, sp)
            if _inside(L["outline"], q):
                return pid
        return None

    def layer_at(self, sp: QPointF) -> dict | None:
        for L in reversed(self.layers):
            if not L.get("visible", True) or L["piece"] not in self.lay:
                continue
            if DZ.hit(L, self.to_pattern(L["piece"], sp), self.lay[L["piece"]]["piece"]):
                return L
        return None

    def _sel_layer(self) -> dict | None:
        return next((L for L in self.layers if L["id"] == self.sel), None)

    def _handles(self, L) -> tuple[np.ndarray, np.ndarray]:
        c = self.to_screen(L["piece"], DZ.corners(L, self.lay[L["piece"]]["piece"]))
        top = (c[0] + c[1]) / 2
        ctr = c.mean(axis=0)
        d = top - ctr
        n = d / max(np.linalg.norm(d), 1e-6)
        return c, top + n * 26

    # ------------------------------------------------------------------ dibujo
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(T.CHROME))
        self._grid(p)
        f = QFont(self.font())
        f.setPointSizeF(8)
        p.setFont(f)
        for pid, L in self.lay.items():
            self._piece(p, pid, L)
        self._selection(p)
        self._rulers(p)
        p.end()

    def _grid(self, p: QPainter) -> None:
        step = 10.0
        while step * self.zoom < 9:
            step *= 5 if str(int(step))[0] == "1" else 2
        c = QColor(T.LINE)
        c.setAlpha(110)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        x0 = math.floor((-self.pan.x()) / self.zoom / step) * step
        y0 = math.floor((-self.pan.y()) / self.zoom / step) * step
        nx = int(self.width() / (step * self.zoom)) + 2
        ny = int(self.height() / (step * self.zoom)) + 2
        if nx * ny > 40000:
            return
        for i in range(nx):
            sx = self.pan.x() + (x0 + i * step) * self.zoom
            for j in range(ny):
                sy = self.pan.y() + (y0 + j * step) * self.zoom
                p.drawEllipse(QPointF(sx, sy), 0.9, 0.9)

    def _piece(self, p: QPainter, pid: str, L: dict) -> None:
        pc = L["piece"]
        poly = QPolygonF([QPointF(*v) for v in self.to_screen(pid, L["outline"])])
        path = QPainterPath()
        path.addPolygon(poly)
        path.closeSubpath()
        # margen de costura (discontinuo, por fuera)
        sa = float(pc.get("seam_allowance", 10.0)) * self.zoom
        if sa > 2:
            st = QPainterPathStroker()
            st.setWidth(sa * 2)
            st.setJoinStyle(Qt.RoundJoin)
            outer = path.united(st.createStroke(path))
            pen = QPen(QColor(T.MUTED), 1, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(outer)
        col = QColor(self.colors.get(pid, "#E9E9E6"))
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawPath(path)
        tx = self.tex.get(pid)
        if tx:
            img, (x0, y0, x1, y1) = tx
            a = self.to_screen(pid, [(x0, y1), (x1, y0)])
            p.save()
            p.setClipPath(path)
            p.drawImage(QRectF(QPointF(*a[0]), QPointF(*a[1])), img)
            p.restore()
        hi = pid == self.scope
        p.setPen(QPen(QColor(T.ACCENT) if hi else QColor(T.TEXT_STRONG if col.lightness() < 90 else "#2A2C33"),
                      2.0 if hi else 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        # nombre y medidas
        w_cm = (L["hi"][0] - L["lo"][0]) / 10
        h_cm = (L["hi"][1] - L["lo"][1]) / 10
        b = poly.boundingRect()
        p.setPen(QColor(T.MUTED))
        room = self.label_room(pid, b)
        fm = p.fontMetrics()
        size = f"{w_cm:.1f} × {h_cm:.1f}".replace(".", ",")
        txt = next((t for t in (f"{pc['name']} · {size} cm", f"{pc['name']} · {size}", pc["name"])
                    if fm.horizontalAdvance(t) <= room), None) or fm.elidedText(pc["name"], Qt.ElideRight, int(room))
        p.drawText(QRectF(b.left(), b.bottom() + 4 + sa, room + 2, 16), Qt.AlignLeft, txt)

    def label_room(self, pid: str, b) -> float:
        """Ancho para el rótulo de una pieza sin pisar el de la que tiene a su derecha (en px)."""
        end = max(float(self.width()), b.right())
        for other, L in self.lay.items():
            if other == pid:
                continue
            o = QPolygonF([QPointF(*v) for v in self.to_screen(other, L["outline"])]).boundingRect()
            if o.left() > b.left() + 1 and o.top() < b.bottom() + 24 and o.bottom() + 24 > b.bottom():
                end = min(end, o.left())
        return max(24.0, end - b.left() - 8)

    def _selection(self, p: QPainter) -> None:
        p.setPen(QPen(QColor(T.ACCENT), 1.2, Qt.DashLine))   # el resto del conjunto: solo el marco
        p.setBrush(Qt.NoBrush)
        for o in self._sel_layers():
            if o["id"] != self.sel and o["piece"] in self.lay:
                c = self.to_screen(o["piece"], DZ.corners(o, self.lay[o["piece"]]["piece"]))
                p.drawPolygon(QPolygonF([QPointF(*v) for v in c]))
        L = self._sel_layer()
        if L is None or L["piece"] not in self.lay:
            return
        c, rot = self._handles(L)
        pen = QPen(QColor(T.ACCENT), 1.4)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(QPolygonF([QPointF(*v) for v in c]))
        if self._snap_x is not None:
            s = self.to_screen(L["piece"], [(self._snap_x, -1e4), (self._snap_x, 1e4)])
            p.setPen(QPen(QColor(T.ACCENT), 1, Qt.DashLine))
            p.drawLine(QPointF(*s[0]), QPointF(*s[1]))
            p.setPen(pen)
        if DZ.movable(L):
            top = (c[0] + c[1]) / 2
            p.drawLine(QPointF(*top), QPointF(*rot))
            p.setBrush(QColor("white"))
            for v in c:
                p.drawRect(QRectF(v[0] - 4, v[1] - 4, 8, 8))
            p.drawEllipse(QPointF(*rot), 5, 5)
        # etiqueta de tamaño
        txt = DZ.size_text(L)
        if abs(L.get("rot", 0.0)) > 0.05:
            txt += f" · {L['rot']:.0f}°"
        dpi = DZ.effective_dpi(L)
        if dpi is not None:
            txt += f" · {dpi:.0f} ppp"
        fm = p.fontMetrics()
        bw = fm.horizontalAdvance(txt) + 14
        bot = c[np.argmax(c[:, 1])]
        r = QRectF(bot[0] - bw / 2, bot[1] + 10, bw, 18)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.ACCENT) if dpi is None or dpi >= DZ.MIN_DPI else QColor("#C77700"))
        p.drawRoundedRect(r, 9, 9)
        p.setPen(QColor("white"))
        p.drawText(r, Qt.AlignCenter, txt)

    def _rulers(self, p: QPainter) -> None:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE))
        p.drawRect(QRectF(0, 0, self.width(), RULER))
        p.drawRect(QRectF(0, 0, RULER, self.height()))
        step = 10.0                                   # mm
        while step * self.zoom < 6:
            step *= 5 if str(int(step))[0] == "1" else 2
        label_every = step * (10 if step * self.zoom * 10 < 120 else 5)
        while label_every * self.zoom < 50:
            label_every *= 2
        p.setPen(QColor(T.MUTED))
        f = p.font()
        f.setPointSizeF(7)
        p.setFont(f)
        for horiz in (True, False):
            size = self.width() if horiz else self.height()
            off = self.pan.x() if horiz else self.pan.y()
            v0 = math.floor((-off) / self.zoom / step) * step
            for i in range(int(size / (step * self.zoom)) + 2):
                v = v0 + i * step
                s = off + v * self.zoom
                if s < RULER:
                    continue
                big = abs(v / label_every - round(v / label_every)) < 1e-6
                ln = 8 if big else 4
                if horiz:
                    p.drawLine(QPointF(s, RULER - ln), QPointF(s, RULER))
                    if big:
                        p.drawText(QPointF(s + 2, 9), f"{coma(v / 10):g}")
                else:
                    p.drawLine(QPointF(RULER - ln, s), QPointF(RULER, s))
                    if big:
                        p.save()
                        p.translate(9, s - 2)
                        p.rotate(-90)
                        p.drawText(QPointF(0, 0), f"{coma(v / 10):g}")
                        p.restore()
        p.fillRect(QRectF(0, 0, RULER, RULER), QColor(T.SURFACE))
        p.drawText(QRectF(0, 0, RULER, RULER), Qt.AlignCenter, "cm")

    # ------------------------------------------------------------------ ratón y teclado
    def mousePressEvent(self, e) -> None:
        sp = e.position()
        self._moved = False
        self.setFocus()
        if e.button() in (Qt.RightButton, Qt.MiddleButton):
            self._drag = ("pan", sp, QPointF(self.pan))
            return
        L = self._sel_layer()
        if L is not None and DZ.movable(L) and L["piece"] in self.lay:
            c, rot = self._handles(L)
            ctr = c.mean(axis=0)
            if np.hypot(*(np.array([sp.x(), sp.y()]) - rot)) < 9:
                a0 = math.degrees(math.atan2(sp.y() - ctr[1], sp.x() - ctr[0]))
                self._drag = ("rot", ctr, a0, L.get("rot", 0.0))
                self._start = DZ.snapshot_many(self._sel_layers())
                return
            for v in c:
                if np.hypot(sp.x() - v[0], sp.y() - v[1]) < 9:
                    d0 = np.hypot(sp.x() - ctr[0], sp.y() - ctr[1])
                    self._drag = ("scale", ctr, d0, L["w"])
                    self._start = DZ.snapshot_many(self._sel_layers())
                    return
        hitL = self.layer_at(sp)
        add = bool(e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
        if hitL is not None and add:
            self._toggle(hitL["id"])                  # Ctrl o Mayús: añadir o quitar del conjunto
            self.update()
            return
        if hitL is not None:
            if hitL["id"] not in self.selection():
                self.sel, self.multi = hitL["id"], []
                self.layerSelected.emit(self.sel)
                self.selectionChanged.emit([self.sel])
            elif hitL["id"] != self.sel:              # agarrar otra del conjunto: pasa a ser la principal
                rest = [i for i in self.selection() if i != hitL["id"]]
                self.sel, self.multi = hitL["id"], rest
                self.layerSelected.emit(self.sel)
            self._start = DZ.snapshot_many(self._sel_layers())
            if DZ.movable(hitL):
                q = self.to_pattern(hitL["piece"], sp)
                self._drag = ("move", np.array([hitL["x"], hitL["y"]]) - q)
            self.update()
            return
        if self.sel is not None and not add:
            self.sel, self.multi = None, []
            self.layerSelected.emit("")
            self.selectionChanged.emit([])
        pid = self.piece_at(sp)
        self.pieceClicked.emit(pid or "")
        self._drag = ("pan", sp, QPointF(self.pan)) if pid is None else None
        self.update()

    def mouseMoveEvent(self, e) -> None:
        sp = e.position()
        if not self._drag:
            L = self._sel_layer()
            cur = Qt.ArrowCursor
            if L is not None and DZ.movable(L) and L["piece"] in self.lay:
                c, rot = self._handles(L)
                if np.hypot(sp.x() - rot[0], sp.y() - rot[1]) < 9:
                    cur = Qt.CrossCursor
                elif any(np.hypot(sp.x() - v[0], sp.y() - v[1]) < 9 for v in c):
                    cur = Qt.SizeFDiagCursor
            hl = self.layer_at(sp) if cur == Qt.ArrowCursor else None
            if hl is not None and DZ.movable(hl):
                cur = Qt.SizeAllCursor
            self.setCursor(cur)
            return
        kind = self._drag[0]
        if kind == "pan":
            self.pan = self._drag[2] + (sp - self._drag[1])
            self._auto = False
            self.update()
            return
        L = self._sel_layer()
        if L is None:
            return
        if kind == "move":
            pid = self.piece_at(sp) or L["piece"]
            if pid != L["piece"]:
                L["piece"] = pid                      # pasa a otra pieza
            q = self.to_pattern(L["piece"], sp) + self._drag[1]
            self._snap_x = None
            if L["piece"] in ("front", "back") and abs(q[0]) * self.zoom < 6:
                q[0] = 0.0                            # imán al centro delantero / espalda
                self._snap_x = 0.0
            L["x"], L["y"] = float(q[0]), float(q[1])
            self._carry(L)
        elif kind == "scale":
            ctr, d0, w0 = self._drag[1], self._drag[2], self._drag[3]
            d = np.hypot(sp.x() - ctr[0], sp.y() - ctr[1])
            DZ.set_width(L, max(5.0, w0 * d / max(d0, 1e-6)))
            self._carry(L, k=L["w"] / max(w0, 1e-6))
        elif kind == "rot":
            ctr, a0, r0 = self._drag[1], self._drag[2], self._drag[3]
            a = math.degrees(math.atan2(sp.y() - ctr[1], sp.x() - ctr[0]))
            r = (r0 + a - a0 + 180) % 360 - 180
            if not (e.modifiers() & Qt.ShiftModifier):
                for snap in (-180, -90, -45, 0, 45, 90, 180):
                    if abs(r - snap) < 3:
                        r = snap
            L["rot"] = float(r)
            self._carry(L, dang=r - r0)
        self._moved = True
        self.layerEdited.emit(L["id"], False)
        self.update()

    def _carry(self, L: dict, k: float = 1.0, dang: float = 0.0) -> None:
        """Lleva el resto del conjunto con la principal: mismo desplazamiento, escala y giro alrededor de ella."""
        st = self._start.get(L["id"])
        others = [o for o in self._sel_layers() if o["id"] != L["id"]]
        if st is None or not others or L["piece"] != st["piece"]:
            return                                    # la principal cambió de pieza: el resto se queda
        dx, dy = (L["x"] - st["x"], L["y"] - st["y"]) if k == 1.0 and not dang else (0.0, 0.0)
        DZ.transform_many(others, self._start, st["piece"], (st["x"], st["y"]), dx, dy, k, dang)

    def mouseReleaseEvent(self, e) -> None:
        d, self._drag = self._drag, None
        self._snap_x = None
        if d and d[0] in ("move", "scale", "rot") and self.sel and self._moved:    # un clic no es un cambio
            self.layerEdited.emit(self.sel, True)
        self.update()

    def drop_drag(self) -> bool:
        """Suelta el arrastre en marcha sin guardarlo. True si ya había movido algo (hay que devolverlo a su sitio)."""
        moving = bool(self._drag) and self._drag[0] in ("move", "scale", "rot") and self._moved
        self._drag = self._snap_x = None
        self._moved = False
        return moving

    def mouseDoubleClickEvent(self, e) -> None:
        if self.layer_at(e.position()) is None and self.piece_at(e.position()) is None:
            self.fit()

    def wheelEvent(self, e) -> None:
        k = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        z = max(0.03, min(20.0, self.zoom * k))
        sp = e.position()
        self.pan = sp - (sp - self.pan) * (z / self.zoom)
        self.zoom = z
        self._auto = False
        self.update()

    def keyPressEvent(self, e) -> None:
        L = self._sel_layer()
        if L is None:
            return super().keyPressEvent(e)
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.deleteRequested.emit(L["id"])
            return
        step = 10.0 if e.modifiers() & Qt.ShiftModifier else 1.0
        d = {Qt.Key_Left: (-step, 0), Qt.Key_Right: (step, 0), Qt.Key_Up: (0, step), Qt.Key_Down: (0, -step)}
        if e.key() in d and DZ.movable(L):
            for o in self._sel_layers():
                if DZ.movable(o):
                    o["x"] += d[e.key()][0]
                    o["y"] += d[e.key()][1]
            self.nudged = True
            self.layerEdited.emit(L["id"], True)
            self.update()
            return
        super().keyPressEvent(e)

    # ------------------------------------------------------------------ soltar archivos
    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls() and any(u.toLocalFile().lower().endswith(DZ.DROP_EXT) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e) -> None:
        e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        paths = [u.toLocalFile() for u in e.mimeData().urls()
                 if u.toLocalFile().lower().endswith(DZ.DROP_EXT) and os.path.isfile(u.toLocalFile())]
        if not paths:
            return
        sp = e.position()
        pid = self.piece_at(sp) or ""
        x, y = self.to_pattern(pid, sp) if pid else (0.0, 0.0)
        self.filesDropped.emit(paths, pid, float(x), float(y))
        e.acceptProposedAction()


def _inside(poly: np.ndarray, q) -> bool:
    x, y = float(q[0]), float(q[1])
    n = len(poly)
    c = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
            c = not c
        j = i
    return c
