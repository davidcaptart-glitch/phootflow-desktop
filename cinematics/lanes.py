"""La línea de tiempo de CINEMATICS, con la forma y las teclas de la de MOTION (`motion.timeline.Lanes`): los planos seguidos, con su imagen, y debajo los
puntos de la cámara.

Arrastrar un plano = cambiarlo de orden; tirar de su borde derecho = que dure más o menos (los demás se corren); arrastrar un rombo = llevar ese punto a
otra hora. Doble clic en la fila de la cámara pone otro. El plano elegido es siempre el que tiene el cursor."""
from __future__ import annotations

from fractions import Fraction as F

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF

import cinematics.model as M
import cinematics.ops as O
import shell_buttons as B
import theme as T
from motion.timeline import EDGE, GAP, HEAD, KEY, RULER, Lanes

TALL, PATH = 44, 30
BLUE, GREEN = "#1f4d78", "#1f5344"


class CinemaLanes(Lanes):
    def rows(self) -> list[tuple]:
        """[(qué, clave, dentro, y, alto)]."""
        y = RULER - self.down
        return [("shots", "", 0, y, TALL), ("camera", "", 0, y + TALL + GAP, PATH)] if self.view.doc["shots"] else []

    # ------------------------------------------------------------- elegir (el punto de cámara; el plano es el del cursor)
    def choose(self, ids) -> None:
        if self.key:
            self.key = None
            self.picked.emit()
            self.update()

    def choose_key(self, sid: str, kid: str, _t=None) -> None:
        self.key = (sid, kid)
        self.picked.emit()
        self.update()

    def tidy(self) -> None:
        self.sel = []
        if self.key and self.key_of() is None:
            self.key = None

    def key_of(self) -> dict | None:
        s = next((s for s in self.view.doc["shots"] if self.key and s["id"] == self.key[0]), None)
        return next((k for k in s["keys"] if k["id"] == self.key[1]), None) if s else None

    def spans(self) -> list[tuple]:
        """[(plano, dónde empieza)]."""
        out, t = [], F(0)
        for s in self.view.doc["shots"]:
            out.append((s, t))
            t += s["dur"]
        return out

    def box(self, s: dict, t, y: float, h: float) -> QRectF:
        return QRectF(self.x(t), y, max(4.0, float(s["dur"]) * self.scale - 2), h)

    def hit(self, p) -> tuple:
        """(«ruler» | «head» | «body» | «right» | «key» | «lane» | «», plano, punto, None)."""
        if p.y() < RULER:
            return "ruler", None, None, None
        for what, _k, _d, y, h in self.rows():
            if not y <= p.y() < y + h:
                continue
            if p.x() < HEAD:
                return "head", None, what, None
            if what == "camera":
                got = min(((abs(self.x(t + k["t"]) - p.x()), i, s, k) for i, (s, t) in enumerate(self.spans()) for k in s["keys"]), key=lambda v: v[:2], default=None)
                if got and got[0] <= 9:
                    return "key", got[2], got[3], None
            for s, t in self.spans():
                r = self.box(s, t, y, h)
                if r.left() - 1 <= p.x() <= r.right() + 3:
                    return ("lane" if what == "camera" else "right" if p.x() > r.right() - min(EDGE, r.width() / 3) else "body"), s, None, None
            return "", None, None, None
        return "", None, None, None

    # ------------------------------------------------------------- pintar
    def _head(self, p, what, _k, _deep, y, h) -> None:
        r = QRectF(1, y, HEAD - 6, h)
        p.setPen(QPen(QColor(T.EDGE), 1))
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), 8, 8)
        n = len(self.view.doc["shots"])
        name, more = ("Planos", str(n)) if what == "shots" else ("Cámara", "")
        p.drawPixmap(QPointF(13, y + (h - 18) / 2), B.task_icon("claqueta" if what == "shots" else "camara", 18, self.tone))
        p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(QRectF(38, y, HEAD - 60, h), Qt.AlignVCenter, name)
        p.setPen(QColor(T.TEXT_SOFT))
        p.drawText(QRectF(38, y, HEAD - 56, h), Qt.AlignVCenter | Qt.AlignRight, more)

    def _bar(self, p, what, y, h) -> None:
        here, d = self.view.here(), self.drag
        for i, (s, t) in enumerate(self.spans()):
            r = self.box(s, t, y, h)
            if r.right() < HEAD or r.left() > self.width():
                continue
            on = here is not None and here[0]["id"] == s["id"]
            (self._shot if what == "shots" else self._route)(p, i, s, t, r, on)
        if d and d["what"] == "body" and d["moved"]:
            x = self.x(d["edge"])
            p.setPen(QPen(QColor(T.WHITE), 3))
            p.drawLine(QPointF(x - 1, y), QPointF(x - 1, y + h))

    def _shot(self, p, i, s, _t, r, on) -> None:
        q = r.adjusted(.5, .5, -.5, -.5)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(BLUE))
        p.drawRoundedRect(q, 7, 7)
        pm, x = self.view.thumb_of(s), max(r.left(), HEAD) + 10
        if pm is not None and r.width() > 60:
            z = pm.deviceIndependentSize()
            p.save()
            cut = QPainterPath()
            cut.addRoundedRect(q, 7, 7)
            p.setClipPath(cut, Qt.IntersectClip)
            p.drawPixmap(QPointF(r.left(), r.top()), pm)
            p.restore()
            x = max(x, r.left() + z.width() + 9)
        if on:
            p.setPen(QPen(QColor(self.tone), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(q.adjusted(.5, .5, -.5, -.5), 7, 7)
        room = r.right() - x - 8
        if room > 20:
            p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
            p.setPen(QColor(T.WHITE))
            words = f"{i + 1} · {s['name'] or M.MOVES[s['move']]}" if room > 48 else str(i + 1)
            p.drawText(QRectF(x, r.y(), room, r.height()), Qt.AlignVCenter, p.fontMetrics().elidedText(words, Qt.ElideRight, int(room)))

    def _route(self, p, _i, s, t, r, on) -> None:
        q = r.adjusted(.5, 3, -.5, -3)
        fill = QColor(GREEN)
        fill.setAlpha(255 if on else 140)
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawRoundedRect(q, 6, 6)
        m, xs = r.center().y(), [self.x(t + k["t"]) for k in s["keys"]]
        if len(xs) > 1:
            p.setPen(QPen(QColor(self.tone), 2.2))
            p.drawLine(QPointF(xs[0], m), QPointF(xs[-1], m))
        for x, k in zip(xs, s["keys"]):
            mine, over = self.key == (s["id"], k["id"]), self.over == k["id"]
            z = KEY + (2 if mine or over else 0)
            x = min(r.right() - z + 1, max(r.left() + z, x))            # el del principio y el del final, enteros a la vista
            p.setPen(QPen(QColor(T.CHROME), 1.6))
            p.setBrush(QColor(self.tone if mine else T.WHITE))
            p.drawPolygon(QPolygonF([QPointF(x, m - z), QPointF(x + z, m), QPointF(x, m + z), QPointF(x - z, m)]))

    # ------------------------------------------------------------- ratón
    def mousePressEvent(self, e):
        self.view.setFocus()
        p = e.position()
        what, s, k, _n = self.hit(p)
        if e.button() != Qt.LeftButton or what == "head":
            return
        if what in ("ruler", "", "lane"):
            self.choose([])
            self.drag = {"what": "seek"}
            self._seek(p.x())
            return
        self.view.player.stop()
        if what == "key":
            self.choose_key(s["id"], k["id"])
            self.seeked.emit(M.start(self.view.doc, s["id"]) + k["t"])
            self.drag = {"what": "key", "id": s["id"], "kid": k["id"], "t": k["t"], "p": p, "moved": False}
            return
        self.choose([])
        at = M.start(self.view.doc, s["id"])
        self.drag = {"what": what, "id": s["id"], "p": p, "moved": False, "edge": at}
        self.seeked.emit(min(at + s["dur"] - M.frame_dur(self.view.doc), max(at, self.time(p.x()))))

    def mouseMoveEvent(self, e):
        p, d = e.position(), self.drag
        if d is None:
            what, _s, k, _n = self.hit(p)
            over = k["id"] if what == "key" else None
            if over != self.over:
                self.over = over
                self.update()
            self.setCursor(Qt.SizeHorCursor if what == "right" else Qt.PointingHandCursor if what in ("key", "body") else Qt.ArrowCursor)
            return
        if d["what"] == "seek":
            self._seek(p.x())
            return
        if not d["moved"] and abs(p.x() - d["p"].x()) < 4:
            return
        d["moved"] = True
        ed, dt = self.view.ed, M.near((p.x() - d["p"].x()) / self.scale)
        was = ed._base or ed.doc
        s = M.find(was, d["id"])
        if d["what"] == "body":                         # se ve dónde caerá; se pone al soltar
            edges = [t for _s, t in self.spans()] + [M.duration(was)]
            d["to"], d["edge"] = min(enumerate(edges), key=lambda v: abs(self.x(v[1]) - p.x()))
            self.update()
        elif d["what"] == "key":
            self._see(O.move_key, d["id"], d["kid"], d["t"] + dt)
            self.seeked.emit(M.start(self.view.doc, d["id"]) + self.key_of()["t"])
        else:
            dur = s["dur"] + dt
            if not e.modifiers() & Qt.ControlModifier and abs(float(dur) - round(float(dur) * 2) / 2) * self.scale < 7:
                dur = F(round(float(dur) * 2), 2)       # se pega a los medios segundos
            self._see(O.set_dur, d["id"], dur)

    def mouseReleaseEvent(self, _e):
        d, self.drag = self.drag, None
        if d and d.get("moved"):
            if d["what"] == "body":
                i = next(i for i, s in enumerate(self.view.doc["shots"]) if s["id"] == d["id"])
                to = d["to"] - (d["to"] > i)
                if to != i:
                    self.view.act("Cambiar el orden", O.place_shot, d["id"], to)
                    self.seeked.emit(M.start(self.view.doc, d["id"]))
            else:
                self.view.ed.settle({"key": "Mover un punto de cámara"}.get(d["what"], "Duración del plano"))
        self.update()

    def cancel_drag(self) -> bool:
        d = self.drag
        if not d or d["what"] == "seek":
            return False
        self.drag = None
        self.view.ed.drop()
        self.update()
        return bool(d["moved"])

    def mouseDoubleClickEvent(self, e):
        what, s, _k, _n = self.hit(e.position())
        self.cancel_drag()
        if what == "lane":
            self.seeked.emit(self.time(e.position().x()))
            self.view.add_key()
        elif what == "body":
            self.view.rename_shot(s["id"])

    def contextMenuEvent(self, e):
        what, s, k, _n = self.hit(e.pos())
        if s is None:
            return
        if what == "key":
            self.choose_key(s["id"], k["id"])
            self.seeked.emit(M.start(self.view.doc, s["id"]) + k["t"])
        elif self.view.here()[0]["id"] != s["id"]:
            self.seeked.emit(M.start(self.view.doc, s["id"]))
        self.view.shot_menu(e.globalPos())

    def tip(self, p) -> str:
        what, s, _k, _n = self.hit(p)
        return {"key": "Un punto de la cámara: arrastra para cambiar su hora, botón derecho para quitarlo", "lane": "Doble clic: poner un punto de cámara aquí",
                "right": "Arrastra para que dure más o menos", "body": f"{M.label(self.view.doc, s)} · {float(s['dur']):g} s".replace(".", ",") if s else ""}.get(what, "")

    def event(self, e):
        if e.type() == e.Type.ToolTip:
            from PySide6.QtWidgets import QToolTip
            QToolTip.showText(e.globalPos(), self.tip(QPointF(e.pos())), self)
            return True
        return super().event(e)
