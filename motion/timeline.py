"""La línea de tiempo de MOTION: una fila por capa, la de encima arriba; lo elegido enseña sus puntos, una fila por cada cosa que cambia.

Clic = elegir y llevar el cursor; arrastrar una barra = cambiarla de momento; tirar de un borde = que dure más o menos; arrastrar un rombo = llevar
ese punto a otro instante. Doble clic en la fila de un punto pone otro. Todo se pega al cursor y a lo demás; con Ctrl, no."""
from __future__ import annotations

from fractions import Fraction as F

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QToolTip, QWidget

import icons as IC
import motion.brought as BR
import motion.link as L
import motion.model as M
import motion.moves as MV
import motion.ops as O
import shell_buttons as B
import theme as T
from video.stage import reach, tint, veil

HEAD, RULER, ROW, PROP, GAP = 208, 24, 32, 26, 4
EDGE, SNAP_PX, EYE = 7, 8, 34


def paint_of(kind: str) -> QColor:
    """El color de la barra de una capa."""
    return tint(*{"text": (T.VIOLET_LIGHT, .45), "image": (T.ACCENT_HOVER, .38), "shape": (T.OK, .37)}.get(kind, (B.color_of("motion", "PF-VID"), .42)))

KEY = 6.5
SHAPE = {"ellipse": "ellipse", "triangle": "polygon", "star": "star", "line": "line"}


def clock(t) -> str:
    m, s = divmod(float(t), 60)
    return f"{int(m)}:{int(s * 10 + 1e-6) / 10:04.1f}".replace(".", ",")


def _kind(c: dict) -> str:
    return c["content"].get("type", "") if c["kind"] == "el" else ""


class Lanes(QWidget):
    picked = Signal()              # ha cambiado lo elegido
    seeked = Signal(object)
    big, beside = False, True      # para el marco: no crece, y el panel va a su lado

    def __init__(self, view, tone: str):
        super().__init__(view)
        self.view, self.tone = view, tone
        self.sel: list[str] = []
        self.key = None                               # el punto elegido: (capa, qué, instante del proyecto)
        self.opened: set = set()                      # grupos abiertos
        self.scale, self.off, self.down = 120.0, 0.0, 0.0
        self.fitted, self.t = True, F(0)              # `fitted` = se ve entero, y así sigue al crecer
        self.drag, self.mark, self.over = None, None, None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setAccessibleName("Línea de tiempo")

    # ------------------------------------------------------------- filas
    def rows(self) -> list[tuple]:
        """[(capa, qué o «», cuánto está dentro, y, alto)], de arriba abajo."""
        out, y = [], RULER - self.down
        doc = self.view.doc
        only = self.sel[0] if len(self.sel) == 1 else ""

        def level(parent, deep):
            nonlocal y
            for c in reversed(M.children(doc, parent)):
                out.append((c, "", deep, y, ROW))
                y += ROW + GAP
                if c["id"] == only:
                    for k in M.PROPS:
                        if c["keys"].get(k):
                            out.append((c, k, deep, y, PROP))
                            y += PROP + GAP
                if c["kind"] == "group" and c["id"] in self.opened:
                    level(c["id"], deep + 1)
        level("", 0)
        return out

    def wanted_height(self) -> int:
        rows = self.rows()
        return int(rows[-1][3] + rows[-1][4] + self.down + 8) if rows else RULER + ROW

    def _lower(self, by: float) -> None:
        self.down = max(0.0, min(self.down + by, self.wanted_height() - self.height()))
        self.update()

    def resizeEvent(self, _e):
        self.fit() if self.fitted else self._scroll(self.off)
        self._lower(0)

    def show_row(self) -> None:
        """Que lo elegido se vea."""
        ys = [(y, h) for c, _k, _d, y, h in self.rows() if c["id"] in self.sel]
        if ys:
            top, low = ys[0][0], ys[-1][0] + ys[-1][1]
            if low > self.height():
                self._lower(min(low - self.height() + 6, top - RULER))
            elif top < RULER:
                self._lower(top - RULER)

    # ------------------------------------------------------------- tiempo
    def x(self, t) -> float:
        return HEAD + 12 + float(t) * self.scale - self.off

    def time(self, x: float) -> F:
        return max(F(0), self.view.M.snap(self.view.doc, M.near((x - HEAD - 12 + self.off) / self.scale)))

    def fit(self) -> None:
        self.scale = min(600.0, max(4.0, (self.width() - HEAD - 30) / float(self.view.M.duration(self.view.doc) or 1)))
        self.off, self.fitted = 0.0, True
        self.update()

    def zoom(self, k: float, x: float | None = None) -> None:
        x = self.x(self.t) if x is None else x
        t = (x - HEAD - 12 + self.off) / self.scale
        self.scale, self.fitted = min(1200.0, max(4.0, self.scale * k)), False
        self._scroll(t * self.scale + HEAD + 12 - x)

    def _scroll(self, off: float) -> None:
        self.off = max(0.0, min(off, float(self.view.M.duration(self.view.doc)) * self.scale + HEAD + 60 - self.width()))
        self.update()

    def set_time(self, t, follow: bool) -> None:
        self.t = t
        if follow and not self.drag and not HEAD <= self.x(t) <= self.width() - 20:
            self._scroll(float(t) * self.scale - 40)
        self.update()

    # ------------------------------------------------------------- elegir
    def choose(self, ids) -> None:
        ids = [ids] if isinstance(ids, str) else list(ids)
        if ids != self.sel or self.key:
            self.sel, self.key = ids, None
            doc = self.view.doc
            for i in ids:
                p = M.find(doc, i)["parent"]
                while p:
                    self.opened.add(p)
                    p = M.find(doc, p)["parent"]
            self.picked.emit()
            self.show_row()

    def choose_key(self, lid: str, prop: str, t) -> None:
        self.sel, self.key = [lid], (lid, prop, t)
        self.picked.emit()
        self.update()

    def tidy(self) -> None:
        """Lo que ya no está deja de estar elegido."""
        ids = {c["id"] for c in self.view.doc["layers"]}
        self.sel = [i for i in self.sel if i in ids]
        if self.key and (self.key[0] not in ids or self.key_of() is None):
            self.key = None

    def key_of(self) -> dict | None:
        if not self.key:
            return None
        c = M.find(self.view.doc, self.key[0])
        return next((k for k in c["keys"].get(self.key[1], ()) if c["start"] + k["t"] == self.key[2]), None)

    # ------------------------------------------------------------- qué hay debajo
    def bar(self, c: dict, y: float, h: float) -> QRectF:
        return QRectF(self.x(c["start"]), y, max(4.0, float(c["dur"]) * self.scale - 1), h)

    def hit(self, p) -> tuple:
        """(«ruler» | «eye» | «twist» | «head» | «left» | «right» | «body» | «key» | «prop» | «», capa, qué, instante)."""
        if p.y() < RULER:
            return "ruler", None, "", None
        far = reach(self.view)                         # con el dedo o el lápiz se coge desde más lejos
        edge, more = EDGE * (far if far == 1 else far * 1.5), 3 if far == 1 else 10
        for c, k, deep, y, h in self.rows():
            if not y <= p.y() < y + h:
                continue
            if p.x() < HEAD:
                if k:
                    return "prop", c, k, None
                return ("eye" if p.x() > HEAD - EYE else "twist" if c["kind"] == "group" and p.x() < 34 + 14 * deep else "head"), c, "", None
            if k:
                got = min(((abs(self.x(c["start"] + q["t"]) - p.x()), c["start"] + q["t"]) for q in c["keys"][k]), default=(99, None))
                return ("key", c, k, got[1]) if got[0] <= 9 * far else ("prop", c, k, None)
            r = self.bar(c, y, h)
            if r.left() - more <= p.x() <= r.right() + more:
                e = min(edge, r.width() / 3)
                return ("left" if p.x() < r.left() + e else "right" if p.x() > r.right() - e else "body"), c, "", None
            return "", c, "", None
        return "", None, "", None

    # ------------------------------------------------------------- pintar
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setFont(T.ui_font(T.UI_TEXT, 13, 500))
        room = QRectF(HEAD, 0, w - HEAD, h)
        p.save()
        p.setClipRect(room)
        step = next((s for s in (.1, .2, .5, 1, 2, 5, 10, 30, 60) if s * self.scale >= 64), 120)
        i = int(self.off / self.scale / step)
        while (x := self.x(i * step)) < w:
            p.setPen(QColor(T.TEXT_SOFT))
            word = clock(i * step) if step < 1 else clock(i * step)[:-2]
            if x + 8 + p.fontMetrics().horizontalAdvance(word) <= w:      # la que no cabe entera no se escribe a medias
                p.drawText(QPointF(x + 4, 14), word)
            p.setPen(QColor(T.EDGE))
            p.drawLine(QPointF(x, 6), QPointF(x, RULER - 4))
            i += 1
        p.restore()
        p.setClipRect(QRectF(0, RULER, w, h - RULER))
        for c, k, deep, y, rh in self.rows():
            if y + rh < RULER or y > h:
                continue
            self._head(p, c, k, deep, y, rh)
            p.save()
            p.setClipRect(QRectF(HEAD, RULER, w - HEAD, h - RULER))
            self._keys(p, c, k, y, rh) if k else self._bar(p, c, y, rh)
            p.restore()
        p.setClipping(False)
        p.setClipRect(room)
        if self.mark is not None:
            p.setPen(QPen(QColor(T.ACCENT), 1))
            p.drawLine(QPointF(self.x(self.mark), RULER), QPointF(self.x(self.mark), h))
        x = self.x(self.t)
        p.setPen(QPen(QColor(T.TEXT_STRONG), 1.6))
        p.drawLine(QPointF(x, 6), QPointF(x, h))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.TEXT_STRONG))
        p.drawPolygon(QPolygonF([QPointF(x - 6, 3), QPointF(x + 6, 3), QPointF(x, 12)]))
        p.end()

    def _head(self, p, c, k, deep, y, h) -> None:
        r = QRectF(1, y, HEAD - 6, h)
        x = 12 + 14 * deep
        if k:
            p.setPen(QColor(T.TEXT_SOFT))
            p.setFont(T.ui_font(T.UI_TEXT, 14, 500))
            p.drawText(QRectF(x + 26, y, HEAD - x - 34, h), Qt.AlignVCenter, M.PROPS[k])
            return
        on = c["id"] in self.sel
        p.setPen(QPen(QColor(self.tone if on else T.EDGE), 1.5 if on else 1))
        p.setBrush(QColor(T.SURFACE_3 if on else T.SURFACE_2))
        p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), 8, 8)
        ink = T.MUTED if c["hidden"] else T.TEXT_STRONG
        if c["kind"] == "group":
            p.setPen(QPen(QColor(ink), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            m = QPointF(x + 7, y + h / 2)
            pts = ((-4, -2), (0, 2.5), (4, -2)) if c["id"] in self.opened else ((-2, -4), (2.5, 0), (-2, 4))
            p.drawPolyline(QPolygonF([m + QPointF(*q) for q in pts]))
            if (c.get("link") or {}).get("kind") in L.KINDS:       # de qué módulo viene
                p.drawPixmap(QPointF(x + 17, y + (h - 16) / 2), BR.icon(c["link"], 16, c["hidden"]))
                x += 16
        else:
            sign = SHAPE.get(c["content"].get("shape"), "rect") if _kind(c) == "shape" else {"text": "text", "image": "image"}.get(_kind(c), "vector")
            p.drawPixmap(QPointF(x, y + (h - 16) / 2), IC.pixmap(sign, 16, B.ink_of(self.tone) if not c["hidden"] else T.MUTED))
        f = T.ui_font(T.UI_TEXT, 14, 600)
        p.setFont(f)
        p.setPen(QColor(ink))
        room = HEAD - EYE - x - 24 - (18 if c["locked"] else 0)
        p.drawText(QRectF(x + 24, y, room, h), Qt.AlignVCenter, p.fontMetrics().elidedText(M.layer_name(c), Qt.ElideRight, int(room)))
        if c["locked"]:
            p.drawPixmap(QPointF(HEAD - EYE - 16, y + (h - 14) / 2), IC.pixmap("lock", 14, T.TEXT_SOFT))
        p.drawPixmap(QPointF(HEAD - EYE + 6, y + (h - 16) / 2), IC.pixmap("eye_off" if c["hidden"] else "eye", 16, T.MUTED if c["hidden"] else T.TEXT_SOFT))

    def _bar(self, p, c, y, h) -> None:
        r, on = self.bar(c, y, h), c["id"] in self.sel
        fill = paint_of(_kind(c))
        if c["hidden"]:
            fill = QColor(T.SURFACE_3)
        p.setPen(QPen(QColor(self.tone), 1.6) if on else Qt.NoPen)
        p.setBrush(fill)
        p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), 6, 6)
        a, b = MV.spans(c["moves"], float(c["dur"]))
        p.setPen(Qt.NoPen)
        p.setBrush(veil(T.WHITE, 46))           # lo que tarda en entrar y en salir
        if a:
            p.drawPolygon(QPolygonF([QPointF(r.left() + 1, r.bottom() - 1), QPointF(r.left() + a * self.scale, r.bottom() - 1), QPointF(r.left() + a * self.scale, r.top() + 1)]))
        if b:
            p.drawPolygon(QPolygonF([QPointF(r.right() - 1, r.bottom() - 1), QPointF(r.right() - b * self.scale, r.bottom() - 1), QPointF(r.right() - b * self.scale, r.top() + 1)]))
        s = max(r.left(), HEAD) + 10
        words = " · ".join([M.layer_name(c)] + [MV.KINDS[c["moves"][k]["kind"]] for k in ("in",) if k in c["moves"]])
        p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
        p.setPen(QColor(T.MUTED if c["hidden"] else T.TEXT_STRONG))
        room = r.right() - s - 8
        if room > 24:
            p.drawText(QRectF(s, y, room, h), Qt.AlignVCenter, p.fontMetrics().elidedText(words, Qt.ElideRight, int(room)))

    def _keys(self, p, c, k, y, h) -> None:
        ks, m = c["keys"][k], y + h / 2
        p.setPen(QPen(QColor(T.EDGE), 1))
        p.drawLine(QPointF(HEAD, y + h + 1), QPointF(self.width(), y + h + 1))
        xs = [self.x(c["start"] + q["t"]) for q in ks]
        if len(xs) > 1:
            p.setPen(QPen(QColor(self.tone), 2.5))
            p.drawLine(QPointF(xs[0], m), QPointF(xs[-1], m))
        for x, q in zip(xs, ks):
            t = c["start"] + q["t"]
            on, over = self.key == (c["id"], k, t), self.over == (c["id"], k, t)
            s = KEY + (2 if on or over else 0)
            p.setPen(QPen(QColor(T.INK), 1.6))
            p.setBrush(QColor(self.tone if on else T.WHITE))
            p.drawPolygon(QPolygonF([QPointF(x, m - s), QPointF(x + s, m), QPointF(x, m + s), QPointF(x - s, m)]))

    # ------------------------------------------------------------- ratón
    def mousePressEvent(self, e):
        self.view.setFocus()
        p = e.position()
        what, c, k, t = self.hit(p)
        if e.button() == Qt.RightButton:
            return
        if e.button() != Qt.LeftButton:
            return
        if what == "eye":
            self.view.act("Enseñar" if c["hidden"] else "Esconder", O.set_layer, c["id"], hidden=not c["hidden"])
            return
        if what == "twist":
            self.opened ^= {c["id"]}
            self.view.resizeEvent()
            self.update()
            return
        if what in ("ruler", "") or what == "prop" and p.x() >= HEAD:
            if what == "" and p.x() < HEAD:
                return
            if what == "":
                self.choose([])
            self.drag = {"what": "seek"}
            self._seek(p.x())
            return
        if what == "key":
            self.view.player.stop()
            self.choose_key(c["id"], k, t)
            self.seeked.emit(t)
            self.drag = {"what": "key", "id": c["id"], "prop": k, "t": t, "to": t, "p": p, "moved": False}
            return
        many, less = bool(e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier)) and what != "prop", ""
        if c["id"] not in self.sel:
            self.choose([*self.sel, c["id"]] if many else [c["id"]])
        elif many:
            less = c["id"]                             # con Ctrl y sin arrastrar, deja de estar elegida
        if what in ("body", "left", "right") and not c["locked"]:
            self.view.player.stop()
            self.drag = {"what": what, "id": c["id"], "p": p, "moved": False, "less": less}
        elif less:
            self.choose([i for i in self.sel if i != less])

    def _seek(self, x: float) -> None:
        self.view.player.stop()
        self.seeked.emit(self.time(max(HEAD, x)))

    def _marks(self, skip: set) -> list:
        """A qué se pega lo que se arrastra."""
        out = [F(0), self.t]
        for c in self.view.doc["layers"]:
            if c["id"] not in skip:
                out += [c["start"], M.end(c)]
        return out

    def _stick(self, ts, dt, skip: set, free: bool):
        """`dt` corregido para que uno de los instantes `ts` caiga en una marca cercana."""
        self.mark = None
        if free:
            return dt
        best = min(((abs(m - t - dt), m, m - t) for t in ts for m in self._marks(skip)), default=None)
        if best and float(best[0]) * self.scale <= SNAP_PX:
            self.mark = best[1]
            return best[2]
        return dt

    def mouseMoveEvent(self, e):
        p, d = e.position(), self.drag
        if d is None:
            what, c, k, t = self.hit(p)
            over = (c["id"], k, t) if what == "key" else None
            if over != self.over:
                self.over = over
                self.update()
            self.setCursor(Qt.SizeHorCursor if what in ("left", "right") else Qt.PointingHandCursor if what in ("eye", "twist", "key", "head") else Qt.ArrowCursor)
            return
        if d["what"] == "seek":
            self._seek(p.x())
            return
        if not d["moved"] and abs(p.x() - d["p"].x()) < 4 * reach(self.view):
            return
        d["moved"] = True
        ed, free = self.view.ed, bool(e.modifiers() & Qt.ControlModifier)
        dt = M.near((p.x() - d["p"].x()) / self.scale)
        was = ed._base or ed.doc
        if d["what"] == "key":
            c = M.find(was, d["id"])
            to = max(F(0), M.snap(was, d["t"] + self._stick([d["t"]], dt, set(), free)))
            d["to"] = to
            self.key = (d["id"], d["prop"], to)
            self._see(O.move_key, d["id"], d["prop"], d["t"], to)
            return
        c = M.find(was, d["id"])
        if d["what"] == "body":
            skip = {x["id"] for i in self.sel for x in [M.find(was, i)] + M.inside(was, i)}
            self._see(O.shift, list(self.sel), self._stick([c["start"], M.end(c)], dt, skip, free))
        else:
            self._see(O.trim, d["id"], d["what"], self._stick([c["start"] if d["what"] == "left" else M.end(c)], dt, {d["id"]}, free))

    def _see(self, fn, *a) -> None:
        self.view._try(lambda: self.view.ed.preview(fn, *a))

    def mouseReleaseEvent(self, _e):
        d, self.drag, self.mark = self.drag, None, None
        if d and not d.get("moved") and d.get("less"):
            self.choose([i for i in self.sel if i != d["less"]])
        if d and d.get("moved"):
            self.view.ed.settle({"key": "Mover un punto", "body": "Cambiar de momento"}.get(d["what"], "Duración"))
            if d["what"] == "key":
                self.seeked.emit(d["to"])
        self.update()

    def cancel_drag(self) -> bool:
        d = self.drag
        if not d or d["what"] == "seek":
            return False
        self.drag, self.mark = None, None
        if d["what"] == "key":
            self.key = (d["id"], d["prop"], d["t"])
        self.view.ed.drop()
        self.update()
        return True

    def mouseDoubleClickEvent(self, e):
        what, c, k, _t = self.hit(e.position())
        self.cancel_drag()
        if what == "prop" and e.position().x() >= HEAD:
            t = self.time(e.position().x())
            self.view.act("Poner un punto", O.add_key, c["id"], k, t)
            self.choose_key(c["id"], k, t)
            self.seeked.emit(t)
        elif what == "head":
            self.view.rename_layer(c["id"])
        elif what == "body":
            self.view.edit(c["id"])

    def contextMenuEvent(self, e):
        what, c, k, t = self.hit(e.pos())
        if what == "key":
            self.choose_key(c["id"], k, t)
            self.view.key_menu(e.globalPos())
        elif c is not None and what != "prop":
            if c["id"] not in self.sel:
                self.choose([c["id"]])
            self.view.layer_menu(e.globalPos())

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.2 ** (d / 120), max(HEAD, e.position().x()))
        elif e.modifiers() & Qt.ShiftModifier or e.angleDelta().x() or self.wanted_height() <= self.height():
            self.fitted = False
            self._scroll(self.off - d)
        else:
            self._lower(-d / 3)
        e.accept()

    def event(self, e):
        if e.type() == e.Type.ToolTip:
            what, c, k, _t = self.hit(QPointF(e.pos()))
            tip = {"eye": "Enseñar o esconder", "key": f"{M.PROPS.get(k, '')}: arrastra para moverlo, botón derecho para quitarlo",
                   "prop": "Doble clic: poner un punto aquí", "head": "Doble clic: cambiar el nombre"}.get(what, "")
            QToolTip.showText(e.globalPos(), tip, self)
            return True
        return super().event(e)

    def leaveEvent(self, _e):
        if self.over:
            self.over = None
            self.update()
