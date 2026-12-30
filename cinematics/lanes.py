"""La línea de tiempo de CINEMATICS, con la forma y las teclas de la de MOTION (`motion.timeline.Lanes`): los planos seguidos, con su imagen, y debajo los
puntos de la cámara.

Arrastrar un plano = cambiarlo de orden; tirar de su borde derecho = que dure más o menos (los demás se corren); arrastrar un rombo = llevar ese punto a
otra hora. Doble clic en la fila de la cámara pone otro. El plano elegido es siempre el que tiene el cursor."""
from __future__ import annotations

from fractions import Fraction as F

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF

import cinematics.anim as A
import cinematics.model as M
import cinematics.ops as O
import icons as IC
import shell_buttons as B
import theme as T
from render3d import scene as SC
from motion.timeline import EDGE, EYE, GAP, HEAD, KEY, RULER, Lanes

TALL, PATH = 44, 30
BLUE, GREEN, WINE, VIOLET = "#1f4d78", "#1f5344", "#6b2f52", "#4a3a86"


class CinemaLanes(Lanes):
    def rows(self) -> list[tuple]:
        """[(qué, clave, dentro, y, alto)]."""
        y = RULER - self.down
        if not self.view.doc["shots"]:
            return []
        out = [("shots", "", 0, y, PATH)] if self.view.MECH else [("shots", "", 0, y, TALL), ("camera", "", 0, y + TALL + GAP, PATH)]
        for tr in self.view.doc["tracks"]:
            if self.view.MECH and tr["what"] != "motor":                       # lo demás sigue ahí, y se cambia en CINEMATICS
                continue
            if tr["what"] == "bone" and not self.view.animating():             # en Cinema, una sola fila por figura; sus huesos, en Animate
                if any(k == "figure" and A.limb(self.track(i)["on"])[0] == A.limb(tr["on"])[0] for k, i, *_z in out):
                    continue
                out.append(("figure", tr["id"], 0, out[-1][3] + out[-1][4] + GAP, PATH))
                continue
            out.append((tr["what"], tr["id"], 0, out[-1][3] + out[-1][4] + GAP, PATH))
            if tr["what"] == "motor" and self.view.MECH:            # lo que va con él, debajo
                for i, _n, _w in self.behind(tr):
                    out.append(("behind", tr["id"] + "|" + i, 0, out[-1][3] + out[-1][4] + GAP, PATH))
        return out

    def track(self, tid: str) -> dict:
        tid = tid.partition("|")[0]
        return next(tr for tr in self.view.doc["tracks"] if tr["id"] == tid)

    def behind(self, tr: dict) -> list[tuple]:
        """[(objeto, nombre, cómo lo sigue)] de las primeras piezas que lleva un motor; todas están en su panel."""
        import engineering.mech as X
        mid, cid, m = X.find(self.view.doc, tr["on"])
        did = X.driver_of(self.view.doc, tr["on"])["id"]
        ratio, out = m.ratios(did), []
        for k in sorted(X.moved(m, did) - {cid}, key=lambda k: (k not in ratio, k not in m.card["wheels"], m.names[k]))[:4]:
            r = abs(ratio.get(k, 1.0))
            more = "" if abs(r - 1) < 1e-6 else (f" · {1 / r:.3g} vueltas de motor por cada una" if r < 1 else f" · {r:.3g} vueltas por cada una del motor").replace(".", ",")
            out.append((X.node_of(self.view.doc, mid, k), m.names[k], "Sigue al motor" + more))
        return out

    def _of(self, tr: dict, tid: str) -> tuple:
        i = tid.partition("|")[2]
        return next(b for b in self.behind(tr) if b[0] == i)

    def node_of(self, what: str, tid: str) -> str:
        return tid.partition("|")[2] if what == "behind" else A.limb(self.track(tid)["on"])[0] if what in ("bone", "figure") else self.track(tid)["on"]

    def shown(self, what: str, on: str) -> bool:
        """Si se ve: el objeto en la escena, la luz encendida o la cámara dibujada encima. Es lo mismo que guarda la escena; no hay otra marca."""
        if what == "camera":
            return not self.view.stage.bare
        sc = self.view.doc["scene"]
        return next((x.get("on", True) for x in sc["lights"] if x["id"] == on), True) if what == "light" else next((n.get("visible", True) for n in sc["nodes"] if n["id"] == on), True)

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
        if self.key and self.key_of() is None and self.point_of() is None:
            self.key = None

    def key_of(self) -> dict | None:
        s = next((s for s in self.view.doc["shots"] if self.key and s["id"] == self.key[0]), None)
        return next((k for k in s["keys"] if k["id"] == self.key[1]), None) if s else None

    def point_of(self) -> tuple | None:
        """(recorrido, punto) si lo elegido es de un objeto o de una luz."""
        tr = next((tr for tr in self.view.doc["tracks"] if self.key and tr["id"] == self.key[0]), None)
        k = next((k for k in tr["keys"] if k["id"] == self.key[1]), None) if tr else None
        return (tr, k) if k else None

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
        """(«ruler» | «head» | «body» | «right» | «key» | «lane» | «name» | «move» | «point» | «», plano o recorrido, punto, None)."""
        if p.y() < RULER:
            return "ruler", None, None, None
        for what, tid, _d, y, h in self.rows():
            if not y <= p.y() < y + h:
                continue
            if tid:
                tr = self.track(tid)
                if HEAD - EYE < p.x() < HEAD and what != "bone":
                    return "eye", {"what": tr["what"], "on": self.node_of(what, tid)}, None, None
                if what == "figure":
                    return "name", {"what": "figure", "on": self.node_of(what, tid)}, None, None
                if what == "behind":
                    return "name", {"what": "behind", "on": self._of(tr, tid)[0]}, None, None
                if p.x() < HEAD:
                    return "name", tr, None, None
                got = min(((abs(self.x(k["t"]) - p.x()), i, k) for i, k in enumerate(tr["keys"])), key=lambda v: v[:2])
                if got[0] <= 9:
                    return "point", tr, got[2], None
                return "move" if self.x(tr["keys"][0]["t"]) <= p.x() <= self.x(A.end(tr)) else "", tr, None, None
            if p.x() < HEAD:
                return ("eye", {"what": "camera", "on": ""}, None, None) if what == "camera" and p.x() > HEAD - EYE else ("head", None, what, None)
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
    def _head(self, p, what, tid, _deep, y, h) -> None:
        r = QRectF(1, y, HEAD - 6, h)
        tr = self.track(tid) if tid else None
        if what == "behind":
            tr = {"what": "behind", "on": self._of(tr, tid)[0], "name": self._of(tr, tid)[1]}
        if what == "figure":
            tr = {"what": "figure", "on": self.node_of(what, tid), "name": SC.node(self.view.doc["scene"], self.node_of(what, tid))["name"] + " · cuerpo"}
        p.setPen(QPen(QColor(self.tone if tr and self.view.is_picked(tr) else T.EDGE), 1))
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), 8, 8)
        n = len(self.view.doc["shots"])
        on = what == "shots" or self.shown(tr["what"] if tr else what, self.node_of(what, tid) if tid else "")
        ink, wide = QColor(T.TEXT_STRONG if on else T.MUTED), HEAD - (60 if what == "shots" else 38 + EYE)
        if what not in ("shots", "bone"):
            p.drawPixmap(QPointF(HEAD - EYE + 6, y + (h - 16) / 2), IC.pixmap("eye" if on else "eye_off", 16, T.TEXT_SOFT if on else T.MUTED))
        name, more = ("Ensayo", "") if self.view.MECH and what == "shots" else ("Planos", str(n)) if what == "shots" else (tr.get("name") or A.name(self.view.doc, tr), "") if tr else ("Cámara", "")
        p.drawPixmap(QPointF(13, y + (h - 18) / 2), B.task_icon({"shots": "claqueta", "camera": "camara", "object": "cubo", "motor": "motor", "behind": "engranajes", "light": "luces", "bone": "esqueleto", "figure": "esqueleto"}[what], 18, self.tone))
        p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
        p.setPen(ink)
        p.drawText(QRectF(38, y, wide, h), Qt.AlignVCenter, p.fontMetrics().elidedText(name, Qt.ElideRight, wide))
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
        pm, x = None if self.view.MECH else self.view.thumb_of(s), max(r.left(), HEAD) + 10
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
            words = f"{float(s['dur']):g} s".replace(".", ",") if self.view.MECH else f"{i + 1} · {s['name'] or M.MOVES[s['move']]}" if room > 48 else str(i + 1)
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
        self._points(p, s, xs, r, m)

    def _points(self, p, s, xs, r, m) -> None:
        for x, k in zip(xs, s["keys"]):
            mine, over = self.key == (s["id"], k["id"]), self.over == k["id"]
            z = KEY + (2 if mine or over else 0)
            x = min(r.right() - z + 1, max(r.left() + z, x))            # el del principio y el del final, enteros a la vista
            p.setPen(QPen(QColor(T.CHROME), 1.6))
            p.setBrush(QColor(self.tone if mine else T.WHITE))
            p.drawPolygon(QPolygonF([QPointF(x, m - z), QPointF(x + z, m), QPointF(x, m + z), QPointF(x - z, m)]))

    def _keys(self, p, _what, tid, y, h) -> None:              # lo llama `motion.timeline` en las filas con segundo dato
        tr = self.track(tid)
        if _what == "figure":
            self._figure(p, A.limb(tr["on"])[0], y, h)
            return
        if _what != "behind":
            self._track(p, tr, y, h)
            self._hits(p, tr["on"], y, h)
            return
        a, b = self.x(tr["keys"][0]["t"]), self.x(tr["keys"][-1]["t"])
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(BLUE))
        p.drawRoundedRect(QRectF(a, y, max(8.0, b - a), h).adjusted(1, 1, -1, -1), 7, 7)
        p.setPen(QColor(T.WHITE))
        p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
        p.drawText(QRectF(a + 14, y, max(0.0, b - a - 20), h), Qt.AlignVCenter, p.fontMetrics().elidedText(self._of(tr, tid)[2], Qt.ElideRight, int(max(0, b - a - 20))))
        self._hits(p, self._of(tr, tid)[0], y, h)

    def wanted_height(self) -> int:
        """Al posar, siempre lo mismo (seis filas, tres en una pantalla baja; lo demás, con la rueda): si creciera al arrastrar, la escena se iría de debajo del ratón."""
        return (6 if self.view.height() > 900 else 3) * 34 + 52 if self.view.animating() and self.view.rigs() else self.full_height()

    def full_height(self) -> int:
        return super().wanted_height()

    def _lower(self, by: float) -> None:
        self.down = max(0.0, min(self.down + by, self.full_height() - self.height()))
        self.update()

    def reveal(self, on: str) -> None:
        """Que se vea la fila de ese hueso."""
        for _what, tid, _i, y, h in self.rows():
            if _what == "bone" and self.track(tid)["on"] == on:
                self._lower(min(0, y - RULER) or max(0, y + h + 6 - self.height()))

    def _figure(self, p, nid, y, h) -> None:
        """En Cinema: desde cuándo y hasta cuándo se mueve una figura."""
        ts = A.bones(self.view.doc, nid)
        a, b = self.x(min(tr["keys"][0]["t"] for tr in ts)), self.x(max(A.end(tr) for tr in ts))
        r = QRectF(a, y, max(8.0, b - a), h).adjusted(1, 1, -1, -1)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(WINE))
        p.drawRoundedRect(r, 7, 7)
        import cinematics.poses as P
        got = (self.view.doc["rigs"][nid].get("move") or {}).get("kind")
        n = len(A.hours(self.view.doc, nid))
        words = P.CYCLES[got][0] if got else f"{n} postura{'s' * (n != 1)}"
        p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
        inside = p.fontMetrics().horizontalAdvance(words) + 24 < r.width()
        p.setPen(QColor(T.WHITE if inside else T.TEXT_SOFT))
        p.drawText(QRectF(r.x() + 12, y, r.width(), h) if inside else QRectF(r.right() + 8, y, 160, h), Qt.AlignVCenter, words)

    def _hits(self, p, nid, y, h) -> None:
        """En rojo, mientras esa pieza se mete en otra."""
        for x in (self.view.clash or {"hits": []})["hits"]:
            if x["a"] != nid:
                continue
            r = QRectF(self.x(x["t0"]), y + 1, max(5.0, self.x(x["t1"]) - self.x(x["t0"])), h - 2)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.DANGER))
            p.drawRoundedRect(r, 4, 4)
            if r.width() > 56:
                p.setPen(QColor(T.WHITE))
                p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
                p.drawText(r, Qt.AlignCenter, "Choca")

    def _track(self, p, tr, y, h) -> None:
        """Lo que se mueve un objeto, o cambia una luz: de su primer punto al último, y qué hace."""
        xs = [self.x(k["t"]) for k in tr["keys"]]
        r = QRectF(xs[0], y, max(2 * KEY + 4.0, xs[-1] - xs[0]), h)
        if tr.get("until"):                                             # lo que se repite, más flojo hasta donde acaba
            more = QColor(WINE)
            more.setAlpha(110)
            p.setPen(Qt.NoPen)
            p.setBrush(more)
            p.drawRoundedRect(QRectF(xs[0], y, max(r.width(), self.x(tr["until"]) - xs[0]), h).adjusted(1, 1, -1, -1), 7, 7)
        fill, on = QColor({"light": VIOLET, "motor": GREEN}.get(tr["what"], WINE)), self.view.is_picked(tr)
        p.setPen(QPen(QColor(self.tone), 2) if on else Qt.NoPen)
        p.setBrush(fill)
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 7, 7)
        words, x = A.words(self.view.doc, tr), xs[0] + 2 * KEY + 6
        room = next((q for q in xs if q > x + 24), r.right()) - x - KEY - 4
        p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
        if p.fontMetrics().horizontalAdvance(words) <= room:
            p.setPen(QColor(T.WHITE))
            p.drawText(QRectF(x, y, room, h), Qt.AlignVCenter, words)
        elif r.width() < 90:                                            # no cabe dentro: al lado
            p.setPen(QColor(T.TEXT_SOFT))
            p.drawText(QRectF(r.right() + 8, y, 160, h), Qt.AlignVCenter, words)
        self._points(p, tr, xs, r, y + h / 2)

    # ------------------------------------------------------------- ratón
    def mousePressEvent(self, e):
        self.view.setFocus()
        p = e.position()
        what, s, k, _n = self.hit(p)
        if e.button() != Qt.LeftButton or what == "head":
            return
        if what == "eye":
            self.view.show_row(s["what"], s["on"], not self.shown(s["what"], s["on"]))
            return
        if what in ("name", "move", "point"):
            self._press_track(what, s, k, p)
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

    def _press_track(self, what, tr, k, p) -> None:
        self.view.player.stop()
        self.view.pick_track(tr)
        if what == "point":
            self.choose_key(tr["id"], k["id"])
            self.seeked.emit(k["t"])
            self.drag = {"what": "point", "id": tr["id"], "kid": k["id"], "t": k["t"], "p": p, "moved": False}
            return
        self.choose([])
        if what == "move":
            self.seeked.emit(self.time(p.x()))
            self.drag = {"what": "move", "id": tr["id"], "p": p, "moved": False}

    def mouseMoveEvent(self, e):
        p, d = e.position(), self.drag
        if d is None:
            what, _s, k, _n = self.hit(p)
            over = k["id"] if what in ("key", "point") else None
            if over != self.over:
                self.over = over
                self.update()
            self.setCursor(Qt.SizeHorCursor if what == "right" else Qt.PointingHandCursor if what in ("key", "body", "point", "move", "name", "eye") else Qt.ArrowCursor)
            return
        if d["what"] == "seek":
            self._seek(p.x())
            return
        if not d["moved"] and abs(p.x() - d["p"].x()) < 4:
            return
        d["moved"] = True
        ed, dt = self.view.ed, M.near((p.x() - d["p"].x()) / self.scale)
        was = ed._base or ed.doc
        if d["what"] == "point":
            self._see(A.move_key, d["id"], d["kid"], d["t"] + dt)
            self.seeked.emit(self.point_of()[1]["t"])
            return
        if d["what"] == "move":
            self._see(A.move_track, d["id"], dt)
            return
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
                self.view.ed.settle({"key": "Mover un punto de cámara", "point": "Mover un punto", "move": "Mover el movimiento"}.get(d["what"], "Duración del plano"))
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
        elif what == "body" and not self.view.MECH:
            self.view.rename_shot(s["id"])
        elif what == "move":
            self.seeked.emit(self.time(e.position().x()))
            self.view.add_point()

    def contextMenuEvent(self, e):
        what, s, k, _n = self.hit(e.pos())
        if s is None:
            return
        if s.get("what") == "behind" or what == "eye":
            return
        if what in ("name", "move", "point"):
            self.view.pick_track(s)
            if what == "point":
                self.choose_key(s["id"], k["id"])
                self.seeked.emit(k["t"])
            self.view.track_menu(e.globalPos())
            return
        if not what:
            return
        if what == "key":
            self.choose_key(s["id"], k["id"])
            self.seeked.emit(M.start(self.view.doc, s["id"]) + k["t"])
        elif self.view.here()[0]["id"] != s["id"]:
            self.seeked.emit(M.start(self.view.doc, s["id"]))
        self.view.shot_menu(e.globalPos())

    def tip(self, p) -> str:
        what, s, _k, _n = self.hit(p)
        if what == "eye":
            on = self.shown(s["what"], s["on"])
            return {"light": "Apagar la luz" if on else "Encender la luz", "camera": "Esconder la cámara y su recorrido; el vídeo no cambia" if on else "Enseñar la cámara y su recorrido"
                    }.get(s["what"], "Esconder: tampoco sale en el vídeo" if on else "Enseñar")
        if what == "name" and s["what"] == "behind":
            return "Va con el motor, por las uniones de Forms"
        if what in ("name", "move"):
            return f"{A.name(self.view.doc, s)} · {A.words(self.view.doc, s)}"
        return {"point": "Un punto: arrastra para cambiar su hora, botón derecho para quitarlo", "key": "Un punto de la cámara: arrastra para cambiar su hora, botón derecho para quitarlo", "lane": "Doble clic: poner un punto de cámara aquí",
                "right": "Arrastra para que dure más o menos", "body": f"{M.label(self.view.doc, s)} · {float(s['dur']):g} s".replace(".", ",") if s else ""}.get(what, "")

    def event(self, e):
        if e.type() == e.Type.ToolTip:
            from PySide6.QtWidgets import QToolTip
            QToolTip.showText(e.globalPos(), self.tip(QPointF(e.pos())), self)
            return True
        return super().event(e)
