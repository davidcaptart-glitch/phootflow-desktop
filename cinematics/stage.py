"""El visor de CINEMATICS: el de los demás módulos 3D (`render3d.viewer`) con lo del rodaje encima: por dónde va la cámara, desde dónde mira ahora y un
recuadro con lo que ve. Con `through`, se mira por ella: moverse mueve el plano.

La ventana lo pone a todo lo ancho, por debajo de los grupos; `free` es el hueco que queda a la vista entre ellos."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap

import cinematics.anim as A
import cinematics.camera as C
import cinematics.model as M
import theme as T
from motion.timeline import clock
from render3d import gizmo as GZ
from render3d import gl as RG
from render3d import scene as SC
from render3d import shots as SH
from render3d.viewer import SceneViewer

INSET = (.24, 250, 400)                       # cuánto del hueco ocupa el recuadro de la cámara, y entre qué anchos
DOT = 8.0
TIGHT = 1100
NEAR = .03                                    # cuánto sitio se deja para el recorrido al encajar, en partes de la escena; con `wide`, entero


class Stage(SceneViewer):
    released = Signal()                       # se ha soltado el ratón
    left_turns = True
    cad = True

    def __init__(self, view, tone: str):
        self.view, self.tone, self.through, self.free = view, tone, False, QRect()
        self._path, self._path_of, self.wide, self._left = None, None, False, ""
        self.bare = False                         # sin la cámara ni su recorrido encima (el ojo de su fila); el vídeo no cambia
        super().__init__(view)
        self.set_option("grid", False)
        self.set_option("edges", False)
        self.setMinimumSize(80, 60)
        self.setAccessibleName("La escena en 3D")
        self._red, self._select = set(), self.r.opts["select"]

    def theme_changed(self) -> None:
        self._red = None                          # el rojo de lo que choca, con el del aspecto nuevo
        self.update()

    # ------------------------------------------------------------- lo que se mira
    def upright(self) -> bool:
        return True                           # en un rodaje el suelo no se inclina solo

    def look_through(self, on: bool) -> None:
        self.through = on
        if on:
            if self.layout3d.mode == "quad":
                self.set_mode("single")
            self._back = self.layout3d.cams[self.layout3d.main].state()
            self.show_shot()
        else:
            self.set_shot(None)
            if getattr(self, "_back", None):
                self.layout3d.cams[self.layout3d.main].restore(self._back)
                self._back = None
            self.update()

    def show_shot(self) -> None:
        """La cámara del plano en este instante."""
        s = self.view.now()
        if self.through and s is not None:
            self.set_shot(s)
        self.update()

    def outside(self) -> dict:
        """Desde dónde se mira la escena, sin contar la cámara del plano."""
        return self._back if self.through and getattr(self, "_back", None) else self.layout3d.cams[self.layout3d.main].state()

    def view_now(self) -> dict:
        """Lo que se ve ahora, para hacer de ello un plano."""
        return self.shot_view() if self.through else {**self.layout3d.cams[self.layout3d.main].state(), "ortho": False, "view": "persp"}

    def picture(self) -> QRectF:
        """Dónde está el encuadre (o el recuadro de la cámara), en px del visor."""
        w, h = self.view.shape()
        if self.through or self.view.sc is None:
            return QRectF(*SH.frame_rect(max(1, self.width()), max(1, self.height()), (w, h), clear=self.clear))
        return self.inset() or QRectF(self.free)

    def inset(self) -> QRectF | None:
        """El recuadro «Lo que ve la cámara», abajo a la derecha del hueco."""
        if self.through or self.layout3d.mode == "quad" or self.free.isNull() or self.view.MECH or not self.view.doc["shots"]:
            return None
        w, h = self.view.shape()
        part, lo, hi = INSET
        iw = min(hi, max(lo, self.free.width() * part))
        ih = iw * h / w
        top = min(self.free.height() * .42, 260)
        if ih > top:
            iw, ih = top * w / h, top
        if self.free.width() < iw + 160 or self.free.height() < ih + 90:
            return None
        return QRectF(self.free.right() - iw - 2, self.free.bottom() - ih - 8, iw, ih)

    def _fit_views(self, only: int | None = None) -> None:
        """Todo lo que importa en el hueco que queda libre: la escena y por dónde pasa la cámara de este plano."""
        way = None if self.through else self.route()
        if way is not None and self.view.animating():
            way = way[:0]                                           # al posar, solo la escena
        if self.view.studying():
            way = np.zeros((0, 3))
        if way is None or self.free.isNull() or self.layout3d.mode == "quad":
            return super()._fit_views(only)
        lo, hi = self.bbox()
        room = NEAR * float(np.linalg.norm(hi - lo))                # la cámara puede estar lejísimos: lo que se mira manda
        way = np.array([lo, hi]) if not len(way) else way if self.wide else np.clip(way, lo - room, hi + room)
        a, b = np.minimum(lo, way.min(axis=0)), np.maximum(hi, way.max(axis=0))
        cam, (w, h) = self.layout3d.cams[self.layout3d.main], (self.width(), self.height())
        r = QRectF(self.free).adjusted(20, 40, -20, -20)
        small = self.inset()
        if small is not None and self.free.width() < TIGHT:         # en portátil, a un lado de lo que ve la cámara: no debajo
            r.setRight(small.left() - 8)
        cam.fit((a, b), max(1, r.width()) / max(1, r.height()))
        cam.dist *= h / max(1, r.height())                        # `fit` cuenta con toda la altura; el hueco es menor
        cam.radius = max(cam.radius, float(np.linalg.norm(hi - lo) / 2))
        cam.pan(r.center().x() - w / 2, r.center().y() - h / 2, h)
        self._left = self._seen_at()

    def _seen_at(self) -> str:
        return repr(self.layout3d.cams[self.layout3d.main].state())

    def set_free(self, r) -> None:
        """El hueco que dejan los paneles. Si la vista sigue como se encuadró sola, se vuelve a encuadrar en él; si se ha movido a mano, no se toca."""
        if r == self.free:
            return
        self.free = r
        if not self.through and self._left == self._seen_at():
            self.fit()

    def look(self, name: str) -> None:
        """Una vista con nombre, o las cuatro; volver a pedir las cuatro deja una sola."""
        quad = self.layout3d.mode == "quad"
        if quad or name == "quad":
            self.set_mode("single" if quad else "quad")
        if name != "quad":
            self.set_view(name)
        self.update()

    def panes(self) -> list[tuple]:
        """[(cámara, x, y, ancho, alto)] de las vistas que se ven."""
        return [(self.layout3d.cams[i], *r) for i, r in self.layout3d.rects(self.width(), self.height()).items()]

    # ------------------------------------------------------------- elegir: el objeto entero; otro toque en él, una de sus partes
    def select(self, nodes=(), faces=()) -> None:
        have = {n["id"] for n in (self.sc or {"nodes": []})["nodes"] if n.get("role") != "backdrop"}
        super().select([i for i in dict.fromkeys(nodes) if i in have], ())

    def _click(self, x: float, y: float, add: bool) -> None:
        hit = self.pick(x, y)
        if self.view.studying():                       # en Resistencia se tocan caras, no objetos
            self.view.touched(hit)
            return
        way = self.way_to(hit["node"]) if hit else []
        now = self.nodes[0] if len(self.nodes) == 1 else ""
        if not way:
            new = self.nodes if add else []
        elif add:
            new = [i for i in self.nodes if i != way[0]] + ([way[0]] if way[0] not in self.nodes else [])
        else:
            new = [way[(way.index(now) + 1) % len(way)] if now in way else way[0]]
        if new != self.nodes:
            self.select(new)
        self.picked.emit(hit)

    def way_to(self, nid: str) -> list[str]:
        """De fuera adentro: el objeto entero y las partes que llevan hasta esa, sin los grupos que no cambian nada."""
        by, way = {n["id"]: n for n in self.sc["nodes"]}, []
        while nid in by:
            way.insert(0, nid)
            nid = by[nid]["parent"]
        if way and by[way[0]].get("role") == "backdrop":
            return []
        full = {i: frozenset(k for k in SC.children(self.sc, [i]) if by[k]["mesh"]) for i in way}
        return [i for k, i in enumerate(way) if not k or full[i] != full[way[k - 1]]]

    def _sync(self) -> None:
        dirty = self._sel_dirty
        super()._sync()
        red = self.view.red()
        if red != self._red or dirty and (red or self.sc and self.nodes):      # lo que choca, en rojo; mientras dura, manda sobre lo elegido
            self._red = red
            self.r.opts["select"] = T.DANGER if red else self._select
            self.r.opts["select_k"] = 3.0 if red else 1.0
            chosen = SC.children(self.sc, self.nodes) if self.sc and not self.view.figure_open() else set()      # con los huesos encima, la figura se ve como es
            self.r.select(red or chosen, ())

    # ------------------------------------------------------------- pintar
    def _panes(self, w: int, h: int) -> list:
        out = super()._panes(w, h)
        q, s = self.inset(), self.view.now()
        if q is not None and s is not None:
            k = w / max(1, self.width())
            out.append((SH.camera(s), tuple(round(v * k) for v in (q.x(), q.y(), q.width(), q.height())), {**self._own(s), "tint": False}))
        return out

    @staticmethod
    def _own(s: dict) -> dict:
        return {"exposure": s["exposure"], "tone": s["tone"] if s["tone"] == "filmic" else "neutral"}

    def frame_image(self, s: dict, w: int, h: int, sc: dict | None = None) -> QImage:
        """Una toma como imagen, tal como se ve en el visor (sin las muestras de RENDER). `sc` = la escena a otra hora."""
        if not self.r.ok or self.sc is None:
            return QImage()
        self.makeCurrent()
        try:
            self._sync()
            held, self.r.selected = self.r.selected, set()
            if sc is not None:
                self.r.set_scene(sc)
                self._dirty = True
            try:
                return RG.render_to_image(lambda fbo: self.r.draw([(SH.camera(s), (0, 0, w, h), self._own(s))], w, h, fbo), w, h)
            finally:
                self.r.selected = held
        finally:
            self.doneCurrent()

    def route(self):
        """El recorrido del plano de ahora; se recalcula solo si cambia."""
        got = self.view.here()
        if got is None or self.sc is None or self.view.MECH:                   # en ENGINEERING la cámara no se enseña
            return None
        key = (got[0], self.view.serial)
        if self._path is None or self._path_of is None or self._path_of[0] is not key[0] or self._path_of[1] != key[1]:
            self._path, self._path_of = C.path(self.view.doc, got[0], self.sc), key
        return self._path

    def marks(self, pane: tuple | None = None) -> list[tuple]:
        """[(punto de cámara, px)] de los que se ven, en todas las vistas o en una (`panes`)."""
        got = self.view.here()
        if got is None or self.through or self.view.MECH or self.bare or self.view.animating():
            return []
        s = got[0]
        eyes = [SH.camera(C.as_shot(self.view.doc, s, k)).eye() for k in s["keys"]]
        out, many = [], len(self.panes()) > 1
        for cam, x, y, w, h in self.panes() if pane is None else [pane]:
            q, ok = GZ.project(cam, w, h, eyes)
            out += [(k, QPointF(x + float(at[0]), y + float(at[1]))) for k, at, o in zip(s["keys"], q, ok) if o and (not many or 0 <= at[0] < w and 0 <= at[1] < h)]
        return out

    def paint_under(self, p: QPainter) -> None:
        if self.through or self.view.here() is None:
            return
        p.setRenderHint(QPainter.Antialiasing)
        for cam, x, y, w, h in self.panes():
            p.save()
            if self.layout3d.mode == "quad":
                p.setClipRect(QRectF(x, y, w, h))
                p.translate(x, y)
            self._under(p, cam, w, h)
            p.restore()

    def _under(self, p: QPainter, cam, w: int, h: int) -> None:
        clear = not self.free.isNull() and self.layout3d.mode != "quad"
        if clear:                                   # lo que cae detrás de la línea de tiempo no asoma por debajo
            p.save()
            room, small = QPainterPath(), self.inset()
            room.addRect(QRectF(0, 0, w, self.free.bottom() + 8))
            if small is not None:                                    # ni encima de lo que ve la cámara
                hole = QPainterPath()
                hole.addRect(small)
                room -= hole
            p.setClipPath(room)
        tone = QColor(self.tone)
        way = None if self.bare or self.view.animating() else self.route()      # al posar, la cámara no estorba
        if way is not None and len(way) > 1:
            q, ok = GZ.project(cam, w, h, way)
            line = QPainterPath()
            for i in range(len(q)):
                at = QPointF(*map(float, q[i]))
                line.lineTo(at) if ok[i] and i and ok[i - 1] else line.moveTo(at)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, 120), 4.4, Qt.DashLine, Qt.RoundCap))
            p.drawPath(line)
            p.setPen(QPen(tone, 2.4, Qt.DashLine, Qt.RoundCap))
            p.drawPath(line)
        self._trail(p, cam, w, h)
        self.view.paint_mech(p, cam, w, h, tone, self.inset())
        if not self.view.MECH and not self.bare and not self.view.animating():
            self._pyramid(p, cam, w, h, tone)
            self._cameras(p, cam, w, h)
        self._clashes(p, cam, w, h)
        self.view.paint_rig(p, cam, w, h)
        if clear:
            p.restore()

    def _clashes(self, p, cam, w, h) -> None:
        """Dónde se tocan dos piezas a esta hora."""
        hits = self.view.clashes_now()
        if not hits:
            return
        q, ok = GZ.project(cam, w, h, [x["at"] for x in hits])
        p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
        for x, at, o in zip(hits, q, ok):
            if not o:
                continue
            c = QPointF(*map(float, at))
            p.setBrush(Qt.NoBrush)
            for wide, ink in ((5, QColor(0, 0, 0, 120)), (2.6, QColor(T.DANGER))):
                p.setPen(QPen(ink, wide))
                p.drawEllipse(c, 20, 20)
            text = f"Choca: {x['names'][0]} con {x['names'][1]}"
            tw = p.fontMetrics().horizontalAdvance(text) + 20
            r = QRectF(max(4.0, min(c.x() + 30, w - tw - 4)), max(4.0, c.y() - 46), tw, 28)
            small = self.inset()
            if small is not None and small.intersects(r):          # sin meterse debajo de lo que ve la cámara
                r.moveRight(max(tw + 4.0, min(c.x() - 30, small.left() - 6)))
            p.setPen(QPen(QColor(T.DANGER), 1.4))
            p.setBrush(QColor(T.SURFACE))
            p.drawRoundedRect(r, 7, 7)
            p.setPen(QColor(T.TEXT_STRONG))
            p.drawText(r, Qt.AlignCenter, text)

    def _trail(self, p, cam, w, h) -> None:
        """Por dónde pasa el objeto elegido, con un rombo en cada punto."""
        tr = A.track(self.view.doc, self.nodes[0]) if len(self.nodes) == 1 else None
        way = None if tr is None else A.path(self.view.doc, self.view.sc, tr)
        if way is None:
            return
        q, ok = GZ.project(cam, w, h, way)
        if not ok.all():
            return
        p.setBrush(Qt.NoBrush)
        for c, wide in ((QColor(0, 0, 0, 120), 4), (QColor(T.WHITE), 2)):
            p.setPen(QPen(c, wide, Qt.DotLine, Qt.RoundCap))
            p.drawPolyline([QPointF(*map(float, v)) for v in q])
        c0 = way[0] - tr["keys"][0]["at"]
        q, ok = GZ.project(cam, w, h, [c0 + k["at"] for k in tr["keys"]])
        p.setPen(QPen(QColor(T.CHROME), 1.6))
        p.setBrush(QColor(T.WHITE))
        for v in q:
            x, y = map(float, v)
            p.drawPolygon([QPointF(x, y - 6), QPointF(x + 6, y), QPointF(x, y + 6), QPointF(x - 6, y)])

    def _pyramid(self, p, cam, w, h, tone) -> None:
        """Desde dónde mira ahora la cámara y cuánto coge."""
        s = self.view.now()
        c = SH.camera(s)
        far = min(c.dist * .55, self._size() * .5)
        a, up = c.axes(), far * np.tan(np.radians(c.fov) / 2)
        side = up * s["size"][0] / s["size"][1]
        mid = c.eye() - a[2] * far
        pts = [c.eye()] + [mid + a[0] * side * x + a[1] * up * y for x, y in ((-1, 1), (1, 1), (1, -1), (-1, -1))]
        q, ok = GZ.project(cam, w, h, pts)
        if not ok.all():
            return
        e, *corners = [QPointF(*map(float, v)) for v in q]
        fill = QColor(tone)
        fill.setAlpha(34)
        p.setPen(QPen(tone, 1.6))
        p.setBrush(fill)
        p.drawPolygon(corners)
        for v in corners:
            p.drawLine(e, v)

    def _size(self) -> float:
        lo, hi = self.bbox()
        return max(1.0, float(np.linalg.norm(hi - lo)))

    def _cameras(self, p, cam, w, h) -> None:
        on = (self.view.tl.key_of() or {}).get("id", "")
        p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
        for k, at in self.marks((cam, 0, 0, w, h)):
            mine, text = k["id"] == on, when(self.view.doc, self.view.shot(), k)
            self._body(p, SH.camera(C.as_shot(self.view.doc, self.view.shot(), k)), self.tone if mine else "#AEB6C8", cam, w, h)
            tw = p.fontMetrics().horizontalAdvance(text) + 14
            r = QRectF(at.x() - tw / 2, at.y() + 26, tw, 21)
            back = QColor(T.SURFACE)
            back.setAlpha(232)
            p.setPen(QPen(QColor(self.tone if mine else T.EDGE_HOVER), 1.4 if mine else 1))
            p.setBrush(back)
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor(T.TEXT_STRONG))
            p.drawText(r, Qt.AlignCenter, text)

    def _body(self, p, c, color: str, cam, w, h) -> None:
        """Una cámara: una caja que mira hacia donde mira ella, siempre del mismo tamaño en pantalla."""
        a, k = c.axes(), GZ.mm_per_px(cam, h, c.eye())
        side = np.array([13., 10., 19.]) * k
        pts = {(x, y, z): c.eye() + a.T @ (side * (x, y, z)) for x in (-1, 1) for y in (-1, 1) for z in (0, 2)}
        q, ok = GZ.project(cam, w, h, list(pts.values()))
        if not ok.all():
            return
        at = dict(zip(pts, (QPointF(*map(float, v)) for v in q)))
        faces = []
        for i, lo, hi in ((0, -1, 1), (1, -1, 1), (2, 0, 2)):
            u, v = [j for j in range(3) if j != i]
            for s in (lo, hi):
                ring = []
                for m, n in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    c3 = [0, 0, 0]
                    c3[i], c3[u], c3[v] = s, (0, 2)[m] if u == 2 else (-1, 1)[m], (0, 2)[n] if v == 2 else (-1, 1)[n]
                    ring.append(tuple(c3))
                n3 = a[i] * (1 if s == hi else -1)
                look = cam.eye() - np.mean([pts[r] for r in ring], axis=0)
                if n3 @ look > 0:                                 # solo las caras que se ven
                    faces.append((i, s, ring))
        for i, s, ring in faces:
            p.setPen(QPen(QColor(T.CHROME), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(QColor(color).darker({0: 150, 1: 115, 2: 100 if s == 0 else 175}[i]))
            p.drawPolygon([at[r] for r in ring])
            if i == 2 and s == 0:                                 # el objetivo
                m = sum((at[r] for r in ring), QPointF()) / 4
                p.setBrush(QColor(T.CHROME))
                p.drawEllipse(m, 4.2, 4.2)

    def paint_over(self, p: QPainter) -> None:
        r = self.inset()
        if r is None:
            return
        p.setRenderHint(QPainter.Antialiasing)
        for dark, ink in ((1, QColor(0, 0, 0, 40)), (0, QColor(255, 255, 255, 90))):      # se ven sobre claro y sobre oscuro
            p.setPen(QPen(ink, 1))
            for a, b, c, d in SH.thirds(r.x(), r.y(), r.width(), r.height()):
                p.drawLine(QPointF(a + dark, b + dark), QPointF(c + dark, d + dark))
        p.setPen(QPen(QColor(self.tone), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), 4, 4)
        text = "Lo que ve la cámara"
        p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
        tw = p.fontMetrics().horizontalAdvance(text) + 18
        q = QRectF(r.x() + 8, r.y() + 8, tw, 24)
        back = QColor(T.SURFACE)
        back.setAlpha(232)
        p.setPen(Qt.NoPen)
        p.setBrush(back)
        p.drawRoundedRect(q, 7, 7)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(q, Qt.AlignCenter, text)

    def thumb(self, s: dict, w: int, h: int, sc: dict | None = None) -> QPixmap | None:
        k = self.devicePixelRatioF()
        im = self.frame_image(s, max(16, round(w * k)), max(9, round(h * k)), sc)
        if im.isNull():
            return None
        pm = QPixmap.fromImage(im)
        pm.setDevicePixelRatio(k)
        return pm

    # ------------------------------------------------------------- ratón
    def mousePressEvent(self, e) -> None:
        at = e.position()
        if e.button() == Qt.LeftButton and self.tool == "select":
            if not (self.inset() or QRectF()).contains(at) and self.view.limb_press(at.x(), at.y()):
                return
            r = self.inset()
            if r is not None and r.contains(at):
                self.view.set_through(True)
                return
            near = min(((abs(q.x() - at.x()) + abs(q.y() - at.y()), k) for k, q in self.marks()), key=lambda v: v[0], default=None)
            if near and near[0] < DOT * 2:
                self.view.go_key(near[1]["id"])
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if not self.view.limb_move(e.position().x(), e.position().y()):
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        if self.view.limb_release():
            return
        super().mouseReleaseEvent(e)
        self.released.emit()

    def cancel_drag(self) -> bool:
        if self.view.limb_cancel():
            return True
        if self._live:
            self._end_drag()
            self.update()
            return True
        return False


def when(doc: dict, s: dict, k: dict) -> str:
    """La hora de un punto en el proyecto, corta: «0:04»."""
    t = clock(M.start(doc, s["id"]) + k["t"])
    return t[:-2] if t.endswith(",0") else t
