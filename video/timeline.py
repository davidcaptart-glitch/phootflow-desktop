"""La línea de tiempo de VIDEO: regla, pista principal, títulos y sonidos. Clic = elegir y llevar el cursor; arrastrar un trozo =
cambiarlo de sitio; tirar de un borde = acortarlo o alargarlo. No sabe de archivos: pide los cambios a la vista.

En la página Sonido (`set_big`) las pistas de sonido crecen, cada una lleva su cabecera a la izquierda y, sobre la onda elegida, se dibuja el volumen:
doble clic pone un punto, arrastrar lo mueve y el botón derecho lo quita. Un sonido se arrastra también a otra pista."""
from __future__ import annotations

from fractions import Fraction as F

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

import brand_icons as BI
import shell_buttons as B
import theme as T
import sound_core.levels as SL
import video.model as M
import video.ops as O
import video.sound as S
from video.stage import reach, tint, veil

RULER, GAP = 24, 4
ROW = {"video": 58, "title": 28, "audio": 30}
BIG = {"video": 50, "title": 28, "audio": 78}
SMALLEST = 46
HEAD = 200                    # la cabecera de cada pista
EDGE = 7                      # px de un borde que se agarran
SNAP_PX = 8


def fill(kind: str) -> QColor:
    """El color de un trozo: «video», «title», «audio», «motion» (una animación de MOTION) o «lost»."""
    return tint(*{"video": (B.color_of("video", "PF-VID"), .3), "title": (T.VIOLET_LIGHT, .38), "audio": (T.OK, .37), "motion": (T.VIOLET, .75), "lost": (T.DANGER, .3)}[kind])



def clock(t, tenths: bool = False) -> str:
    s = float(t)
    m, s = divmod(s, 60)
    return f"{int(m)}:{int(s * 10) / 10:04.1f}".replace(".", ",") if tenths else f"{int(m)}:{int(s):02d}"


def _move(doc: dict, cid: str, at, tid: str | None) -> None:
    """A otro momento y, si se ha llevado a otra pista de sonido donde cabe, a esa."""
    O.move_to(doc, cid, at)
    if tid and any(t["id"] == tid for t in doc["tracks"]) and M.find(doc, cid)[0]["kind"] == "audio":
        try:
            O.to_track(doc, cid, tid)
        except M.VideoError:
            pass


class Timeline(QWidget):
    picked = Signal(str)          # el trozo elegido, «» = ninguno
    seeked = Signal(object)
    dropped = Signal(list, object)

    def __init__(self, view, tone: str):
        super().__init__(view)
        self.view, self.tone = view, tone
        self.fitted = False
        self.scale, self.off = 40.0, 0.0            # px por segundo; px desplazados
        self.sel, self.t = "", F(0)
        self.drag = None
        self.mark = None                             # dónde caería lo que se arrastra (px)
        self.thumbs: dict[str, QImage] = {}
        self.big, self.x0, self.down = False, 12, 0.0          # página Sonido; dónde empieza el tiempo; lo que se ha bajado
        self.heads: dict = {}
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setAcceptDrops(True)
        self.setAccessibleName("Línea de tiempo")

    # ------------------------------------------------------------- medidas
    def set_big(self, on: bool) -> None:
        if on != self.big:
            whole = self.fitted or float(M.duration(self.view.doc)) * self.scale + self.x0 <= self.width()
            t = self.time(self.width() / 2)
            self.big, self.x0, self.down = on, 12 + (HEAD if on else 0), 0.0
            self._scroll(float(t) * self.scale + self.x0 - self.width() / 2)
            if whole and M.frames(self.view.doc):         # se veía entero: que se siga viendo
                self.fit()
            self.put_heads()

    def _tracks(self) -> list[dict]:
        doc = self.view.doc
        return [t for k in ("title", "video", "audio") for t in M.tracks(doc, k) if (t["clips"] or t is M.main_track(doc)) and not (self.big and k == "title")]

    def rows(self) -> list[tuple[dict, float, float]]:
        out, ts, size = [], self._tracks(), dict(BIG if self.big else ROW)
        if self.big:                                 # muchas pistas: más bajas antes que esconderlas
            n = sum(t["kind"] == "audio" for t in ts)
            room = self.height() - RULER - 6 - sum(size["video"] + GAP for t in ts if t["kind"] == "video")
            size["audio"] = max(SMALLEST, min(size["audio"], room / max(1, n) - GAP))
        y = float(RULER) - self.down
        for t in ts:
            out.append((t, y, size[t["kind"]]))
            y += size[t["kind"]] + GAP
        return out

    beside = property(lambda self: self.big)          # en Sonido, el panel va a su lado

    def wanted_height(self) -> int:
        if self.isHidden() and getattr(self.view, "pod", None):                 # en Podcast se ve la de la charla
            return self.view.pod.line.wanted_height()
        size = BIG if self.big else ROW
        return int(RULER + sum(size[t["kind"]] + GAP for t in self._tracks()) - GAP + 6)

    def _lower(self, by: float) -> None:
        """Baja o sube las pistas cuando no caben."""
        t, y, h = self.rows()[-1]
        self.down = max(0.0, min(self.down + by, y + self.down + h + 6 - self.height()))
        self.put_heads()
        self.update()

    def put_heads(self) -> None:
        """La cabecera de cada pista, en su sitio (solo en la página Sonido)."""
        from video.sound_ui import Head
        rows = {t["id"]: (t, y, h) for t, y, h in self.rows()} if self.big else {}
        for k in [k for k in self.heads if k not in rows]:
            w = self.heads.pop(k)
            w.hide()
            w.deleteLater()
        names = O.track_names(self.view.doc) if rows else {}
        for k, (t, y, h) in rows.items():
            w = self.heads.get(k)
            if w is None:
                w = self.heads[k] = Head(self.view, self, k)
            w.setGeometry(4, int(y), HEAD - 4, int(h))
            w.show_track(t, names[k])
            w.setVisible(y + h > RULER and y < self.height())

    def resizeEvent(self, _e):
        if self.fitted:                                 # se veía entera: que siga entera
            self.fit()
        if self.big:
            self._lower(0)

    def x(self, t) -> float:
        return self.x0 + float(t) * self.scale - self.off

    def time(self, x: float) -> F:
        return max(F(0), M.near((x - self.x0 + self.off) / self.scale))

    def fit(self) -> None:
        d = float(M.duration(self.view.doc))
        self.scale = min(120.0, max(2.0, (self.width() - self.x0 - 28) / d)) if d else 40.0
        self.off, self.fitted = 0.0, True
        self.update()

    def zoom(self, k: float, x: float | None = None) -> None:
        x = self.x(self.t) if x is None else x
        t = (x - self.x0 + self.off) / self.scale
        self.scale, self.fitted = min(600.0, max(1.0, self.scale * k)), False
        self._scroll(t * self.scale + self.x0 - x)

    def _scroll(self, off: float) -> None:
        self.off = max(0.0, min(off, max(0.0, float(M.duration(self.view.doc)) * self.scale + 68 + self.x0 - self.width())))
        self.update()

    def set_time(self, t, follow: bool) -> None:
        self.t = t
        x = self.x(t)
        if follow and not self.drag and not self.x0 <= x <= self.width() - 30:
            self._scroll(float(t) * self.scale - (self.width() - self.x0) * 0.15)
        self.update()

    def box(self, c: dict, y: float, h: float) -> QRectF:
        return QRectF(self.x(c["start"]), y, max(3.0, float(c["dur"]) * self.scale - 2), h)

    def hit(self, p) -> tuple[dict | None, str]:
        """(trozo, «start» | «end» | «in» | «out» | «body»)."""
        far = reach(self.view)
        edge, more = EDGE * (far if far == 1 else far * 1.5), 3 if far == 1 else 10
        for t, y, h in self.rows():
            for c in t["clips"]:
                r = self.box(c, y, h)
                if c["id"] == self.sel and r.width() > 60:
                    for q, part in zip(self.dots(c, r), ("in", "out")):
                        if abs(p.x() - q.x()) <= 8 * far and r.top() - 2 <= p.y() <= q.y() + 8 and y <= p.y() < y + h:      # arriba el punto, debajo el borde
                            return c, part
                    if self.point_at(c, r, p) is not None:
                        return c, "point"
        for t, y, h in self.rows():
            if not y <= p.y() < y + h:
                continue
            best = None
            for c in reversed(t["clips"]):
                r = self.box(c, y, h)
                if r.left() - more <= p.x() <= r.right() + more:
                    e = min(edge, r.width() / 3)
                    part = "start" if p.x() < r.left() + e else "end" if p.x() > r.right() - e else "body"
                    if c["id"] == self.sel:
                        return c, part
                    best = best or (c, part)
            if best:
                return best
        return None, ""

    def dots(self, c: dict, r: QRectF) -> tuple[QPointF, QPointF]:
        """Los puntos que se arrastran para la entrada y la salida suaves."""
        a, b = float(c["fade_in"]) * self.scale, float(c["fade_out"]) * self.scale
        lo, hi = r.left() + 16, r.right() - 16
        return QPointF(min(hi, max(lo, r.left() + a)), r.top() + 7), QPointF(max(lo, min(hi, r.right() - b)), r.top() + 7)

    # ------------------------------------------------------------- el volumen dibujado
    def draws(self, c: dict) -> bool:
        """Si a este trozo se le dibuja el volumen ahora."""
        m = self.view.doc["media"].get(c.get("media"))
        return self.big and c["id"] == self.sel and bool(m) and m["kind"] not in M.SILENT

    def _vy(self, r: QRectF, v: float) -> float:
        return r.bottom() - 6 - (r.height() - 12) * v / M.MAX_VOLUME

    def _spot(self, c: dict, r: QRectF, k) -> QPointF:
        return QPointF(self.x(c["start"] + k[0] - c["in"]), self._vy(r, k[1]))

    def point_at(self, c: dict, r: QRectF, p):
        """El punto que hay bajo `p`, o None."""
        if self.draws(c):
            for k in c.get("points") or []:
                q = self._spot(c, r, k)
                if r.left() - 1 <= q.x() <= r.right() + 3 and max(abs(p.x() - q.x()), abs(p.y() - q.y())) <= 9 * reach(self.view):
                    return k
        return None

    def value_at(self, c: dict, y: float, r: QRectF) -> float:
        v = (r.bottom() - 6 - y) / (r.height() - 12) * M.MAX_VOLUME
        v = min(M.MAX_VOLUME, max(0.0, v))
        return 1.0 if abs(v - 1) < .06 else round(v, 2)                 # se pega al 100 %

    def _line(self, p: QPainter, c: dict, r: QRectF) -> None:
        pts = c.get("points") or []
        path = QPainterPath(QPointF(r.left(), self._vy(r, pts[0][1] if pts else 1.0)))
        for k in pts:
            path.lineTo(self._spot(c, r, k))
        path.lineTo(r.right(), self._vy(r, pts[-1][1] if pts else 1.0))
        for col, w in ((QColor(T.INK), 4), (QColor(T.WHITE), 1.8)):
            p.setPen(QPen(col, w))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        p.setPen(QPen(QColor(T.INK), 1.5))
        p.setBrush(QColor(self.tone))
        for k in pts:
            p.drawEllipse(self._spot(c, r, k), 6, 6)
        p.setBrush(Qt.NoBrush)

    def mouseDoubleClickEvent(self, e):
        c, _part = self.hit(e.position())
        if c and "place" in c and e.button() == Qt.LeftButton:
            self.drag = None
            return self.view.edit_motion(c["id"])
        got = self._row_box(c) if c else None
        if e.button() != Qt.LeftButton or got is None or not self.draws(c) or self.point_at(c, got, e.position()) is not None:
            return self.mousePressEvent(e)
        self.drag = None
        t = c["in"] + min(max(self.time(e.position().x()) - c["start"], F(0)), c["dur"])
        self.view.act("Punto de volumen", O.set_point, c["id"], t, self.value_at(c, e.position().y(), got))

    def _row_box(self, c: dict) -> QRectF | None:
        return next((self.box(c, y, h) for t, y, h in self.rows() if any(o is c for o in t["clips"])), None)

    def _wave(self, p: QPainter, c: dict, r: QRectF) -> None:
        m = self.view.doc["media"].get(c.get("media"))
        w = self.view.sounds.peaks.get(m["path"]) if m and m["kind"] not in M.SILENT else None
        if w is None or not len(w) or r.width() < 8:
            return
        x0, x1 = int(max(r.left(), 0)), int(min(r.right(), self.width()))
        if x1 <= x0:
            return
        s = (np.arange(x0, x1 + 1) - r.left()) / self.scale + float(c["in"])          # segundo del archivo en cada px
        i = np.clip((s * S.PEAKS).astype(int), 0, len(w) - 1)
        got = np.maximum.reduceat(w, i[:-1]) * min(1.0, c["volume"])
        if c.get("points"):
            got = np.minimum(1, got * SL.envelope(c["points"], s[:-1]))
        music = m["kind"] == "audio"
        h, base = (r.height() - 6, r.bottom() - 3) if music else (30 if self.big else 15, r.bottom() - 2)
        path = QPainterPath(QPointF(x0, base))
        for x, v in zip(range(x0, x1), np.sqrt(got)):                                   # raíz: lo flojo también se ve
            path.lineTo(x, base - float(v) * h)
        path.lineTo(x1, base)
        col = QColor(T.TEXT_STRONG)
        col.setAlpha(70)
        p.fillPath(path, col)

    def _fades(self, p: QPainter, c: dict, r: QRectF) -> None:
        a, b = float(c["fade_in"]) * self.scale, float(c["fade_out"]) * self.scale
        for w, x, side in ((a, r.left(), 1), (b, r.right(), -1)):
            if w > 1:
                q = QPainterPath(QPointF(x, r.bottom()))
                q.lineTo(x, r.top())
                q.lineTo(x + side * w, r.top())
                p.fillPath(q, veil(T.BG, 120))

    # ------------------------------------------------------------- pintar
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, doc = self.width(), self.view.doc
        step = next((s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600) if s * self.scale >= 64), 1200)
        p.setFont(T.ui_font(T.UI_TEXT, 13, 500))
        s = int(max(0, (self.off - 12) / self.scale) // step) * step
        if self.big:
            p.setClipRect(QRectF(HEAD, 0, w - HEAD, self.height()))
        while self.x(s) < w:
            p.setPen(QColor(T.EDGE))
            p.drawLine(QPointF(self.x(s), RULER - 6), QPointF(self.x(s), RULER - 1))
            p.setPen(QColor(T.TEXT_SOFT))
            if self.x(s) + 8 + p.fontMetrics().horizontalAdvance(clock(s)) <= w:      # la que no cabe entera no se escribe a medias
                p.drawText(QPointF(self.x(s) + 4, 16), clock(s))
            s += step
        lost = {m["id"] for m in self.view.lost}
        if self.big:
            p.setClipRect(QRectF(HEAD, RULER, w - HEAD, self.height()))
            quiet = {t["id"] for t, _y, _h in self.rows()} - {t["id"] for t in S.heard(doc)}
        for t, y, h in self.rows():
            steps = M.transitions(t) if t["kind"] == "video" else []
            for i, c in enumerate(t["clips"]):
                r = self.box(c, y, h)
                if r.right() < 0 or r.left() > w:
                    continue
                path = B.frame_path(r, 7, 9 if r.width() > 26 else 0)
                bad = c.get("media") in lost
                p.setPen(Qt.NoPen)
                motion = t["kind"] == "title" and "media" in c
                p.fillPath(path, fill("lost" if bad else "motion" if motion else t["kind"]))
                left = r.left() + 9
                p.save()
                p.setClipPath(path)
                im = self.thumbs.get(c["id"]) if t["kind"] == "video" else None
                if im is not None and r.width() > 34:
                    iw = min(r.width(), h * im.width() / im.height())
                    p.drawImage(QRectF(r.left(), y, iw, h), im, QRectF(0, 0, im.width() * iw / (h * im.width() / im.height()), im.height()))
                    left = r.left() + iw + 8
                if steps and steps[i]:                     # el paso: una cuña al principio
                    d = float(steps[i]) * self.scale
                    q = QPainterPath(QPointF(r.left(), y + h))
                    q.lineTo(r.left() + d, y)
                    q.lineTo(r.left(), y)
                    p.fillPath(q, veil(T.BG, 130))
                self._wave(p, c, r)
                self._fades(p, c, r)
                if self.big and t["id"] in quiet:
                    p.fillPath(path, veil(T.BG, 120))
                if c["id"] == self.sel and r.width() > 60:     # que el punto de la entrada no tape el nombre
                    left = max(left, self.dots(c, r)[0].x() + 9)
                if motion and r.width() > 40:
                    p.drawPixmap(QRectF(left, y + (h - 16) / 2, 16, 16).toRect(), BI.pixmap("motion", 16))
                    left += 22
                room = r.right() - left - 8
                if room > 20:
                    name = c["text"].replace("\n", " ") if "text" in c else doc["media"][c["media"]].get("name", "")
                    p.setPen(QColor(T.TEXT_STRONG))
                    p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
                    fm = p.fontMetrics()
                    word = ("⚠ Falta · " if bad else "") + name
                    p.drawText(QPointF(left, y + (22 if t["kind"] == "video" else 20 if self.big else h / 2 + 5)), fm.elidedText(word, Qt.ElideRight, int(room)))
                    if t["kind"] == "video":
                        p.setPen(QColor(T.TEXT_SOFT))
                        p.setFont(T.ui_font(T.UI_TEXT, 13))
                        p.drawText(QPointF(left, y + 42), p.fontMetrics().elidedText(clock(c["dur"], True), Qt.ElideRight, int(room)))
                p.restore()
                on = c["id"] == self.sel
                p.setPen(QPen(QColor(self.tone if on else T.EDGE_HOVER), 2.5 if on else 1))
                p.drawPath(path)
                if self.draws(c):
                    p.save()
                    p.setClipRect(r.adjusted(-7, -1, 7, 1) & QRectF(HEAD, RULER, w, self.height()))
                    self._line(p, c, r)
                    p.restore()
                if on and r.width() > 60:                 # los puntos de entrada y salida suaves
                    p.setPen(QPen(QColor(T.INK), 1.5))
                    p.setBrush(QColor(T.WHITE))
                    for q in self.dots(c, r):
                        p.drawEllipse(q, 4.5, 4.5)
                    p.setBrush(Qt.NoBrush)
                if on and r.width() > 24:                 # por dónde se tira
                    p.setPen(QPen(QColor(self.tone), 3, Qt.SolidLine, Qt.RoundCap))
                    for x in (r.left() + 5, r.right() - 5):
                        p.drawLine(QPointF(x, y + h * .32), QPointF(x, y + h * .68))
        if self.mark is not None:
            p.setPen(QPen(QColor(self.tone), 3))
            p.drawLine(QPointF(self.mark, RULER), QPointF(self.mark, self.height() - 4))
        if self.big:
            p.setClipRect(QRectF(HEAD - 7, 0, w, self.height()))
        x = self.x(self.t)
        p.setPen(QPen(QColor(T.TEXT_STRONG), 2))
        p.drawLine(QPointF(x, 6), QPointF(x, self.height()))
        p.setBrush(QColor(T.TEXT_STRONG))
        p.setPen(Qt.NoPen)
        p.drawPolygon([QPointF(x - 6, 2), QPointF(x + 6, 2), QPointF(x, 11)])
        p.end()

    # ------------------------------------------------------------- ratón
    def _near(self, t: F, skip: str) -> F:
        """Pegado al cursor o al borde de otro trozo si está a menos de `SNAP_PX`."""
        pts = [self.t, F(0)] + [v for tr in self.view.doc["tracks"] for c in tr["clips"] if c["id"] != skip for v in (c["start"], M.end(c))]
        best = min(pts, key=lambda v: abs(v - t))
        return best if abs(float(best - t)) * self.scale <= SNAP_PX else t

    def mousePressEvent(self, e):
        c, part = self.hit(e.position())
        if e.button() == Qt.RightButton and part == "point":
            k = self.point_at(c, self._row_box(c), e.position())
            self.view.act("Quitar el punto", O.drop_point, c["id"], k[0])
        if e.button() != Qt.LeftButton:
            return
        if c is None:
            if e.position().y() > RULER:
                self.choose("")
            self.drag = {"what": "seek"}
            self.seeked.emit(self.time(e.position().x()))
            return
        self.choose(c["id"])
        tr = M.find(self.view.doc, c["id"])[0]
        self.drag = {"what": part, "id": c["id"], "x": e.position().x(), "start": c["start"], "dur": c["dur"], "main": bool(tr.get("magnetic")), "moved": False,
                     "in": c["fade_in"], "out": c["fade_out"]}
        if part == "point":
            self.drag["point"] = self.point_at(c, self._row_box(c), e.position())[0]

    def choose(self, cid: str) -> None:
        if cid != self.sel:
            self.sel = cid
            self.picked.emit(cid)
        self.update()

    def mouseMoveEvent(self, e):
        d, p, ed = self.drag, e.position(), self.view.ed
        if d is None:
            part = self.hit(p)[1]
            self.setCursor(Qt.SizeHorCursor if part and part != "body" else Qt.PointingHandCursor if part else Qt.ArrowCursor)
            return
        if d["what"] == "seek":
            self.seeked.emit(self.time(p.x()))
            return
        if not d["moved"] and abs(p.x() - d["x"]) < 4 * reach(self.view) and (d["what"] == "body" and self._lane(p.y()) in (None, d["id"]) or d["what"] not in ("body", "point")):
            return
        d["moved"] = True
        by = M.near((p.x() - d["x"]) / self.scale)
        if d["what"] == "point":
            r = self._row_box(M.find(self.view.doc, d["id"])[2])
            c = M.find(self.view.doc, d["id"])[2]
            t = c["in"] + min(max(self.time(p.x()) - c["start"], F(0)), c["dur"])
            ed.preview(O.set_point, d["id"], t, self.value_at(c, p.y(), r), old=d["point"])
        elif d["what"] in ("in", "out"):
            v = max(F(0), d[d["what"]] + (by if d["what"] == "in" else -by))
            ed.preview(O.set_fades, d["id"], **{"fade_" + d["what"]: min(v, d["dur"])})
        elif d["what"] in ("start", "end"):
            at = d["start"] + (d["dur"] if d["what"] == "end" else 0) + by
            if not (d["main"] and d["what"] == "start") and not e.modifiers() & Qt.ControlModifier:
                by += self._near(at, d["id"]) - at
            ed.preview(O.trim, d["id"], d["what"], by)
        elif d["main"]:
            i = O.index_at(self.view.doc, self.time(p.x()), skip=d["id"])
            rest = [c for c in M.main_track(self.view.doc)["clips"] if c["id"] != d["id"]]
            d["to"] = i
            self.mark = self.x(rest[i]["start"] if i < len(rest) else M.end(rest[-1]) if rest else 0) - 1
        else:
            at = d["start"] + by
            if not e.modifiers() & Qt.ControlModifier:
                a, b = self._near(at, d["id"]), self._near(at + d["dur"], d["id"]) - d["dur"]
                at = a if a != at else b
            to = self._lane(p.y(), track=True)
            ed.preview(_move, d["id"], at, to)
        self.update()

    def _lane(self, y: float, track: bool = False) -> str | None:
        """La pista de sonido que hay a esa altura (`track`), o si es la del trozo que se arrastra, su id."""
        d = self.drag
        for t, a, h in self.rows():
            if a <= y < a + h and t["kind"] == "audio":
                if track:
                    return t["id"]
                return d["id"] if any(c["id"] == d["id"] for c in t["clips"]) else t["id"]
        return None

    def mouseReleaseEvent(self, _e):
        d, self.drag, self.mark = self.drag, None, None
        if d and d.get("moved"):
            if d["what"] == "body" and d["main"]:
                self.view.act("Mover", O.move, d["id"], d["to"])
            else:
                self.view.ed.settle({"body": "Mover", "point": "Punto de volumen", "in": "Entrada suave", "out": "Salida suave"}.get(d["what"], "Cortar por el borde"))
        elif d and d["what"] == "body":
            self.seeked.emit(self.time(d["x"]))
        self.update()

    def cancel_drag(self) -> bool:
        if not self.drag:
            return False
        self.drag = self.mark = None
        self.view.ed.drop()
        self.update()
        return True

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.2 ** (d / 120), e.position().x())
        elif self.big and e.position().x() < HEAD:
            self._lower(-d / 2)
        else:
            self._scroll(self.off - d)
        e.accept()

    # ------------------------------------------------------------- soltar archivos
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        self.mark = e.position().x()
        self.update()
        e.acceptProposedAction()

    def dragLeaveEvent(self, _e):
        self.mark = None
        self.update()

    def dropEvent(self, e):
        self.mark = None
        self.dropped.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()], self.time(e.position().x()))
        e.acceptProposedAction()
