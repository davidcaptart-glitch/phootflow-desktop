"""El lienzo de MOTION, para tocarlo: arrastrar mueve, las esquinas cambian el tamaño y el punto de arriba gira. El asa es la común (`forms_grip`)
y el imán, el de siempre (`snap_core`). Si algo tiene puntos, tocarlo aquí pone uno donde está el cursor.

Un clic elige el grupo entero; doble clic entra en él. Ctrl al arrastrar = sin imán; Mayús = recto."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QWidget

import forms_grip as FG
import motion.model as M
import motion.moves as MV
import motion.ops as O
import snap_core as SC
import theme as T
from render3d.gizmo import NEAR, TURN
from video.stage import reach, veil

UP = 30                          # px que sube el punto de girar


def _move(doc: dict, items, t, dx: float, dy: float) -> None:
    """`items` = [(capa, su sitio al empezar, cómo se ve su grupo)]; `dx`, `dy` en px del proyecto."""
    for lid, (x, y), (a, b, c, d) in items:
        k = a * d - b * c
        if abs(k) > 1e-12:
            O.set_value(doc, lid, "pos", t, [x + (d * dx - c * dy) / k, y + (a * dy - b * dx) / k])


class Stage(QWidget):
    def __init__(self, view, tone: str):
        super().__init__(view)
        self.v, self.tone = view, tone
        self.drag, self.over, self.lines = None, None, []
        self.board = None
        self.setMouseTracking(True)
        self.setAccessibleName("El lienzo")

    # ------------------------------------------------------------- dónde está cada cosa
    def picture(self) -> QRectF:
        w, h = self.v.shape()
        k = min(self.width() / w, self.height() / h)
        a, b = max(2, int(w * k)), max(2, int(h * k))
        return QRectF((self.width() - a) // 2, (self.height() - b) // 2, a, b)

    def scale(self) -> float:
        return self.picture().width() / self.v.doc["w"]

    def to_doc(self, p) -> tuple[float, float]:
        r = self.picture()
        return (p.x() - r.x()) * self.v.doc["w"] / r.width(), (p.y() - r.y()) * self.v.doc["h"] / r.height()

    def to_view(self, x: float, y: float) -> QPointF:
        r = self.picture()
        return QPointF(r.x() + x * r.width() / self.v.doc["w"], r.y() + y * r.height() / self.v.doc["h"])

    def _shown(self, c: dict) -> bool:
        while True:
            if not M.on_air(c, self.v.player.t):
                return False
            if not c["parent"]:
                return True
            c = M.find(self.v.doc, c["parent"])

    def targets(self) -> list[dict]:
        """Lo elegido que se ve ahora."""
        return [] if self.v.player.playing else [c for c in self.v.chosen() if self._shown(c)]

    def quad(self, lid: str) -> list[QPointF]:
        return [self.to_view(*q) for q in M.corners(self.v.doc, lid, self.v.player.t)]

    def spots(self) -> dict:
        """Los puntos blancos de lo elegido: {0…3: esquina, "turn": girar}."""
        cs = self.targets()
        if len(cs) != 1 or cs[0]["locked"]:
            return {}
        q = self.quad(cs[0]["id"])
        mid, low = (q[0] + q[1]) / 2, (q[2] + q[3]) / 2
        n = math.hypot(mid.x() - low.x(), mid.y() - low.y())
        up = QPointF(0, -1) if n < 1 else (mid - low) / n
        top = mid + up * UP
        room = self.rect().adjusted(8, 8, -8, -8)
        if not room.contains(top.toPoint()):           # sin sitio arriba: debajo, o por dentro
            under = low - up * UP
            top = under if room.contains(under.toPoint()) else mid - up * UP
        return dict(enumerate(q), turn=top)

    def path(self) -> tuple[list[QPointF], list]:
        """El recorrido de lo elegido: (la línea, [(instante, punto)])."""
        cs = self.targets()
        if len(cs) != 1:
            return [], []
        c, doc, t = cs[0], self.v.doc, self.v.player.t
        a, b, cc, d, e, f = M.world(doc, c["parent"], t) if c["parent"] else M.IDENTITY

        def see(x, y):
            return self.to_view(a * x + cc * y + e, b * x + d * y + f)
        ks = [(c["start"] + k["t"], see(*k["v"])) for k in c["keys"].get("pos", ())]
        line = [q for _t, q in ks] if len(ks) > 1 else []
        m = c["moves"].get("in")
        if m and m["kind"] == "slide":
            x, y = M.value(c, "pos", 0.0)
            ux, uy = MV.DIRS[m["dir"]]
            n = MV.distance(m, doc["w"], doc["h"])
            alone = not line
            line = [see(x + ux * n, y + uy * n)] + (line or [see(x, y)])
            if alone and not uy:                        # por debajo de la capa: por el medio parecía un tachón
                down = QPointF(0, max(q.y() for q in self.quad(c["id"])) + 12 - line[-1].y())
                line = [q + down for q in line]
        return line, ks

    def hit(self, p):
        """Lo que se agarra en `p`: («spot», cuál), («key», instante), («body», capa) o None."""
        far = FG.REACH * reach(self.v)
        for k, q in self.spots().items():
            if math.hypot(p.x() - q.x(), p.y() - q.y()) <= far:
                return "spot", k
        ks = self.path()[1]
        now = self.to_view(*self._place(M.value(self.targets()[0], "pos", float(self.v.player.t - self.targets()[0]["start"])), self.targets()[0])) if ks else None
        for t, q in ks:                                # los que quedan debajo de donde está ahora no estorban para moverla
            if abs(q.x() - now.x()) + abs(q.y() - now.y()) > 11 and abs(p.x() - q.x()) + abs(p.y() - q.y()) <= 11 and t != self.v.player.t:
                return "key", t
        lid = self.under(p)
        cs = [c for c in self.targets() if not c["locked"]]
        if len(cs) == 1 and lid != cs[0]["id"]:         # lo elegido se coge también por sus huecos: entre dos letras, por dentro de un aro
            c = cs[0]
            text = c["kind"] == "el" and c["content"]["type"] == "text"
            ids = [x["id"] for x in self.v.doc["layers"]]
            if (not lid or text and ids.index(lid) < ids.index(c["id"])) and QPolygonF(self.quad(c["id"])).containsPoint(p, Qt.OddEvenFill):
                return "body", c["id"]
        return ("body", lid) if lid else None

    def under(self, p, deep: bool = False) -> str:
        """La capa que hay debajo: el grupo entero, o la de dentro si ya se está dentro de él (o `deep`)."""
        doc = self.v.doc
        x, y = self.to_doc(p)
        lid = self.v.painter.hit(doc, self.v.player.t, x, y, 5 / max(1e-6, self.scale()))
        if not lid or deep:
            return lid
        inside = {c["parent"] for c in self.v.chosen()}
        while (up := M.find(doc, lid)["parent"]) and up not in inside:
            lid = up
        return lid

    # ------------------------------------------------------------- pintar
    def paintEvent(self, _e):
        p = QPainter(self)
        r = self.picture()
        if self.v.back_im is not None and not self.v.doc["bg"]:         # detrás, el vídeo del Editor: solo para guiar
            p.save()
            p.setClipRect(r)
            p.fillRect(r, Qt.black)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(self.v.back_at, self.v.back_im)
            p.restore()
        elif not self.v.doc["bg"]:
            p.drawTiledPixmap(r, self._checks())
        im = self.v.im
        if im is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(r, im)
        if self.v.player.playing:
            p.end()
            return
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(T.ui_font(T.UI_TEXT, 14, 500))
        for axis, v in self.lines:
            a, b = (self.to_view(v, 0), self.to_view(v, self.v.doc["h"])) if axis == "x" else (self.to_view(0, v), self.to_view(self.v.doc["w"], v))
            self._line(p, lambda a=a, b=b: p.drawLine(a, b), 1, T.ACCENT)
        line, ks = self.path()
        if line:
            self._line(p, lambda: p.drawPolyline(QPolygonF(line)), 1.6, self.tone, Qt.DashLine)
        for t, q in ks:
            now = t == self.v.player.t or self.over == ("key", t)
            s = 8 if now else 6.5
            p.setPen(QPen(QColor(T.INK), 1.6))
            p.setBrush(QColor(self.tone if now else T.WHITE))
            p.drawPolygon(QPolygonF([q + QPointF(0, -s), q + QPointF(s, 0), q + QPointF(0, s), q + QPointF(-s, 0)]))
        p.setBrush(Qt.NoBrush)
        for c in self.targets():
            box = QPolygonF(self.quad(c["id"]))
            self._line(p, lambda box=box: p.drawPolygon(box), 2, self.tone, Qt.DashLine if c["locked"] else Qt.SolidLine)
        self._grips(p)
        if self.v.back_im is not None and not self.v.doc["bg"]:
            text = "Detrás, el vídeo del Editor: solo para guiarte"
            p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
            q = QRectF(r.x() + 12, r.y() + 12, p.fontMetrics().horizontalAdvance(text) + 24, 28)
            p.setPen(Qt.NoPen)
            p.setBrush(veil(T.INK, 210))
            p.drawRoundedRect(q, 14, 14)
            p.setPen(QColor(T.WHITE))
            p.drawText(q, Qt.AlignCenter, text)
        d = self.drag
        if d and d["moved"] and d["text"]:
            FG.label(p, self.width(), self.height(), (d["p"].x(), d["p"].y()), d["text"], self.tone, d["sub"])
        p.end()

    def _grips(self, p) -> None:
        sp = self.spots()
        if not sp:
            return
        held = self.drag["what"][1] if self.drag and self.drag["what"][0] == "spot" else None
        q = [sp[i] for i in range(4)]
        up, down = (q[0] + q[1]) / 2, (q[2] + q[3]) / 2
        near = min((up, down), key=lambda e: math.hypot(e.x() - sp["turn"].x(), e.y() - sp["turn"].y()))
        self._line(p, lambda: p.drawLine(near, sp["turn"]), 1.4, self.tone)
        mid = (q[0] + q[2]) / 2
        for k, s in sp.items():
            state = "held" if held == k else "over" if held is None and self.over == ("spot", k) else ""
            out = (s.x() - mid.x(), s.y() - mid.y())
            FG.paint(p, (s.x(), s.y()), self.tone, state, "turn" if k == "turn" else (out,))

    @staticmethod
    def _line(p, draw, width: float, color, style=Qt.SolidLine) -> None:
        """Con filo oscuro: se ve sobre lo claro y sobre lo oscuro."""
        for c, w in ((veil(Qt.black, 150), width + 2), (QColor(color), width)):
            p.setPen(QPen(c, w, style))
            draw()

    def theme_changed(self) -> None:
        self.board = None

    def _checks(self) -> QPixmap:
        """Los cuadros de «aquí no hay nada»."""
        if self.board is None:
            self.board = QPixmap(24, 24)
            self.board.fill(QColor(T.SURFACE_3))
            p = QPainter(self.board)
            for x, y in ((0, 0), (12, 12)):
                p.fillRect(x, y, 12, 12, QColor(T.SURFACE_4))
            p.end()
        return self.board

    # ------------------------------------------------------------- ratón
    def mousePressEvent(self, e):
        self.v.setFocus()
        if e.button() != Qt.LeftButton:
            return
        self.v.player.stop()
        p, what = e.position(), self.hit(e.position())
        if what is None:
            self.v.tl.choose([])
            return
        if what[0] == "body":
            ids = self.v.tl.sel
            many = bool(e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
            if what[1] not in ids:
                self.v.tl.choose([*ids, what[1]] if many else [what[1]])
                many = False
        self._start(what, p)
        if self.drag and what[0] == "body":
            self.drag["less"] = what[1] if many else ""           # con Ctrl y sin arrastrar, deja de estar elegida
        self.update()

    def _start(self, what, p) -> None:
        doc, t = self.v.doc, self.v.player.t
        cs = [c for c in self.targets() if not c["locked"]]
        if not cs:
            return
        one = cs[0]
        items = []
        for c in O._roots(doc, [x["id"] for x in cs]):
            m = M.world(doc, c["parent"], t) if c["parent"] else M.IDENTITY
            items.append((c["id"], list(M.value(c, "pos", float(t - c["start"]))), m[:4]))
        ends = [q for c in cs for q in M.corners(doc, c["id"], t)]
        box = (min(q[0] for q in ends), min(q[1] for q in ends), max(q[0] for q in ends), max(q[1] for q in ends))
        xs, ys = [0, doc["w"] / 2, doc["w"]], [0, doc["h"] / 2, doc["h"]]
        mine = {x["id"] for c in cs for x in [c] + M.inside(doc, c["id"])}
        for c in M.children(doc, one["parent"]):
            if c["id"] not in mine and not c["hidden"] and self._shown(c):
                q = M.corners(doc, c["id"], t)
                a, b = [v[0] for v in q], [v[1] for v in q]
                xs += [min(a), (min(a) + max(a)) / 2, max(a)]
                ys += [min(b), (min(b) + max(b)) / 2, max(b)]
        lt = float(t - one["start"])
        q = M.corners(doc, one["id"], t)
        self.drag = {"what": what, "p0": p, "p": p, "moved": False, "t": t, "id": one["id"], "items": items, "box": box, "xs": xs, "ys": ys, "text": "", "sub": "",
                     "size": M.value(one, "size", lt), "rot": M.value(one, "rot", lt), "lt": lt,
                     "mid": self.to_view((q[0][0] + q[2][0]) / 2, (q[0][1] + q[2][1]) / 2)}
        if what[0] == "key":
            k = next(k for k in one["keys"]["pos"] if one["start"] + k["t"] == what[1])
            self.drag.update(t=what[1], items=[(one["id"], list(k["v"]), items[0][2])], xs=xs[:3], ys=ys[:3],
                             box=(*self._place(k["v"], one),) * 2)

    def _place(self, v, c) -> tuple[float, float]:
        a, b, cc, d, e, f = M.world(self.v.doc, c["parent"], self.v.player.t) if c["parent"] else M.IDENTITY
        return a * v[0] + cc * v[1] + e, b * v[0] + d * v[1] + f

    def mouseMoveEvent(self, e):
        p, d = e.position(), self.drag
        if d is None:
            over = None if self.v.player.playing else self.hit(p)
            if over != self.over:
                self.over = over
                self.update()
            self.setCursor(Qt.ArrowCursor if over is None else Qt.SizeAllCursor if over[0] == "body" else Qt.PointingHandCursor)
            return
        dx, dy = p.x() - d["p0"].x(), p.y() - d["p0"].y()
        if not d["moved"] and math.hypot(dx, dy) < 4 * reach(self.v):
            return
        d["moved"], d["p"], self.lines = True, p, []
        free, k = bool(e.modifiers() & Qt.ControlModifier), self.scale()
        if d["what"][0] != "spot":
            dx, dy = dx / k, dy / k
            if e.modifiers() & Qt.ShiftModifier:
                dx, dy = (dx, 0) if abs(dx) >= abs(dy) else (0, dy)
            if not free:
                dx, dy, self.lines = SC.snap_box(d["box"], d["xs"], d["ys"], NEAR / k, dx=dx, dy=dy)
            self._see(_move, d["items"], d["t"], dx, dy)
            x, y = M.value(M.find(self.v.doc, d["id"]), "pos", float(d["t"] - M.find(self.v.doc, d["id"])["start"]))
            d["text"] = f"{x:.0f} · {y:.0f} px"
        elif d["what"][1] == "turn":
            a = math.degrees(math.atan2(p.y() - d["mid"].y(), p.x() - d["mid"].x()) - math.atan2(d["p0"].y() - d["mid"].y(), d["p0"].x() - d["mid"].x()))
            deg = d["rot"] + math.remainder(a, 360.0)
            deg = deg if free else round(deg / TURN) * TURN
            self._see(lambda doc: O.set_value(doc, d["id"], "rot", d["t"], O.turn_to(M.find(doc, d["id"]), d["lt"], deg)))
            d["text"], d["sub"] = f"{deg:.0f}°", "" if free else "de 15 en 15 · Ctrl: libre"
        else:
            far = math.hypot(d["p0"].x() - d["mid"].x(), d["p0"].y() - d["mid"].y())
            size = d["size"] * max(0.02, math.hypot(p.x() - d["mid"].x(), p.y() - d["mid"].y()) / max(6.0, far))
            size = size if free else round(size / .05) * .05 or .05
            self._see(O.set_value, d["id"], "size", d["t"], size)
            d["text"], d["sub"] = f"{size * 100:.0f} %", "" if free else "de 5 en 5 · Ctrl: libre"
        self.update()

    def _see(self, fn, *a) -> None:
        self.v._try(lambda: self.v.ed.preview(fn, *a))

    def mouseReleaseEvent(self, _e):
        d, self.drag, self.lines = self.drag, None, []
        if d and not d["moved"] and d.get("less"):
            self.v.tl.choose([i for i in self.v.tl.sel if i != d["less"]])
        if d and d["moved"]:
            w = d["what"]
            self.v.ed.settle("Mover un punto" if w[0] == "key" else "Mover" if w[0] == "body" else "Girar" if w[1] == "turn" else "Tamaño")
        self.update()

    def cancel_drag(self) -> bool:
        if not self.drag:
            return False
        self.drag, self.lines = None, []
        self.v.ed.drop()
        self.update()
        return True

    def mouseDoubleClickEvent(self, e):
        self.cancel_drag()
        lid = self.under(e.position(), deep=True)
        if lid:
            self.v.tl.choose([lid])
            self.v.edit(lid)

    def leaveEvent(self, _e):
        self.over = None
        self.update()

    def contextMenuEvent(self, e):
        lid = self.under(e.pos())
        if lid and lid not in self.v.tl.sel:
            self.v.tl.choose([lid])
        if self.v.tl.sel:
            self.v.layer_menu(e.globalPos())
