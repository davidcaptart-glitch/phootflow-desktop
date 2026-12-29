"""Un instante de un proyecto de MOTION como imagen con transparencia (QtGui, sin ventanas).

El lienzo, la miniatura y la exportación llaman a `Painter.frame`: lo que se ve es lo que sale. Cada capa la pinta su
pintor de siempre —`graphics_engine.paint_element` o `vector_render.paint_node`— **una sola vez** a un tamaño, y en cada
imagen solo se coloca; se vuelve a pintar si cambia o si hace falta más grande. Un `Painter` por hilo.
"""
from __future__ import annotations

import math
from collections import OrderedDict

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF, QTransform

import motion.model as M
import motion.moves as MV

CACHE_MB = 384
PHOTOS_MB = 600                       # unas 70 fotos
MAX_PX = 24_000_000            # lo más grande que se guarda una capa
STEP = math.sqrt(2)            # escalones de tamaño: nunca se amplía lo pintado, y se reduce menos de un 30 %
HINTS = QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing
LINE_TILL, FILL_FROM = 0.7, 0.55       # «Dibujarse»: primero el trazo, luego aparece lo de dentro


def load_fonts(cfg: str) -> None:
    """Las letras de Graphics y las que ha añadido la persona, también en el proceso que exporta. En el hilo principal."""
    import graphics_elements as GE
    import graphics_fonts as GF
    import graphics_online as GO
    GF.load()
    GE.register_fonts(GO.Store(cfg))


def fit_text(el: dict, max_w: float) -> None:
    """La caja del texto, justa (hasta `max_w`, y entonces baja de línea)."""
    import graphics_engine as G
    probe = dict(el, w=1e6, align="left")
    probe.pop("wrap_ex", None)
    if abs(float(el.get("curve", 0.0))) >= 1:
        el["w"] = max(1.0, G._curved_path(probe).boundingRect().width())
    else:
        lays, _ = G._text_layout(probe)
        wide = max((x.lineAt(i).naturalTextWidth() for x in lays for i in range(x.lineCount())), default=1.0)
        el["w"] = min(max_w, max(1.0, math.ceil(wide) + 2))
    el["h"] = G.text_height(el)


def letter_boxes(el: dict) -> list[tuple[float, float, float, float, float]]:
    """(x0, x1, y0, y1, alto de línea) de cada letra que se ve, en orden. En arco, tiras iguales."""
    import graphics_engine as G
    if abs(float(el.get("curve", 0.0))) >= 1:
        n = max(1, len("".join(str(el.get("text") or "").split())))
        return [(el["w"] * i / n, el["w"] * (i + 1) / n, 0.0, el["h"], el["size"]) for i in range(n)]
    out = []
    for lay in G._text_layout(el)[0]:
        txt = lay.text()
        for j in range(lay.lineCount()):
            ln = lay.lineAt(j)
            pos, stop = ln.textStart(), ln.textStart() + ln.textLength()
            y0, y1 = ln.y(), ln.y() + ln.height()
            while pos < stop:
                nxt = min(stop, max(pos + 1, lay.nextCursorPosition(pos)))
                a, b = ln.cursorToX(pos)[0], ln.cursorToX(nxt)[0]
                if txt[pos:nxt].strip():
                    out.append((min(a, b), max(a, b), y0, y1, ln.height()))
                pos = nxt
    return out


# ------------------------------------------------------------------ contornos, para «Dibujarse»
def _flat_color(v) -> str:
    if isinstance(v, dict):
        v = next((s.get("c") for s in v.get("stops") or [] if s.get("c")), None) or v.get("c1")
    return v if isinstance(v, str) else ""


def _outlines(c: dict) -> list[tuple]:
    """[(trazado en la capa, color, grosor)]; vacío si es una foto."""
    import graphics_engine as G
    b, thin = c["content"], max(1.5, min(c["w"], c["h"]) * 0.012)
    if c["kind"] == "node":
        import vector_render as VR
        out = []

        def walk(n, m):
            if not n.get("visible", True):
                return
            m = VR.qtransform(n.get("transform", (1, 0, 0, 1, 0, 0))) * m
            if n.get("type") == "group":
                for x in n.get("children", ()):
                    walk(x, m)
            elif n.get("type") not in ("image", "raster"):
                st = n.get("style") or {}
                own = st.get("stroke") and float(st.get("stroke_w", 1.0)) > 0
                col = _flat_color(st.get("stroke") if own else st.get("fill"))
                if col:
                    k = math.sqrt(abs(m.determinant()))
                    out.append((m.map(VR.node_qpath(n)), col, max(0.5, float(st.get("stroke_w", 1.0)) * k) if own else thin))
        walk(b, QTransform.fromTranslate(-c["box"][0], -c["box"][1]))
        return out
    if b["type"] == "text":
        return [(G.text_outline(b), b.get("color") or "#FFFFFF", max(1.0, float(b.get("size", 40)) * 0.02))]
    if b["type"] == "shape":
        sw = float(b.get("stroke_w") or 0)
        return [(G._shape_path(b), (b.get("stroke") if sw else _flat_color(b.get("grad")) or b.get("fill")) or "#FFFFFF",
                 sw or thin)]
    if b["type"] == "vector":
        vw, vh = b.get("viewbox") or (1, 1)
        kx, ky = c["w"] / max(vw, 1e-6), c["h"] / max(vh, 1e-6)
        out = []
        for sp in b.get("paths", []):
            sw = float(sp.get("stroke_w") or 0)
            col = sp.get("stroke") if sw else sp.get("fill")
            if col:
                out.append((QTransform.fromScale(kx, ky).map(G._qpath(sp["d"], sp.get("rule", "evenodd"))), col,
                            sw * math.sqrt(kx * ky) or thin))
        return out
    return []


def _polylines(path, k: float) -> list[tuple]:
    """Cada trazo como (puntos en la capa, recorrido acumulado), fino para verse a `k`."""
    out = []
    for poly in path.toSubpathPolygons(QTransform.fromScale(k, k)):
        a = np.array([(q.x(), q.y()) for q in poly]) / k
        if len(a) > 1:
            d = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(a, axis=0).T))])
            if d[-1] > 0:
                out.append((a, d))
    return out


def _part(line: tuple, q: float) -> QPolygonF:
    """El principio de un trazo: la fracción `q` de su recorrido."""
    a, d = line
    s = d[-1] * q
    n = int(np.searchsorted(d, s, "right"))
    pts = [QPointF(x, y) for x, y in a[:n]]
    if n < len(d):
        u = (s - d[n - 1]) / max(1e-9, d[n] - d[n - 1])
        pts.append(QPointF(*(a[n - 1] + (a[n] - a[n - 1]) * u)))
    return QPolygonF(pts)


class _Shot:
    """Una capa ya pintada: la imagen, dónde empieza y a qué tamaño."""
    __slots__ = ("sig", "img", "x", "y", "k", "letters", "lines")

    def __init__(self, sig, img, x, y, k):
        self.sig, self.img, self.x, self.y, self.k, self.letters, self.lines = sig, img, x, y, k, None, None


def photo_cache():
    """Las fotos ya leídas, a 2048 px. La de Graphics guarda diez, y con más se volvían a leer del disco en plena reproducción (0,2 s cada una):
    aquí caben las que entren en `PHOTOS_MB`, y se van las que llevan más sin usarse."""
    import graphics_engine as G

    class Photos(G.ImageCache):
        def _base_rgb(self, path, need, cam=False):
            a = super()._base_rgb(path, need, cam)
            with self.lock:
                total = sum(b[0].nbytes for b in self.base.values())
                while total > PHOTOS_MB * 1024 * 1024 and len(self.base) > 1:
                    total -= self.base.popitem(last=False)[1][0].nbytes
            return a
    return Photos(limit=6, base_limit=10 ** 6)


class Painter:
    def __init__(self, cache=None):
        self._photos = cache
        self._shots: OrderedDict = OrderedDict()       # (capa, tamaño) → _Shot

    def forget(self) -> None:
        self._shots.clear()

    @property
    def photos(self):
        if self._photos is None:
            self._photos = photo_cache()
        return self._photos

    # -------------------------------------------------------------- pintar una capa una vez
    def _pad(self, c: dict) -> float:
        b = c["content"]
        if c["kind"] == "node":
            return 0.0                                  # lo que se sale de su mesa no se enseña
        if b["type"] == "text":
            extra = 1.5 if b.get("tfx") or b.get("shadow") else 0.6
            return float(b.get("size", 40)) * extra + float(b.get("outline_w") or 0)
        return float(b.get("stroke_w") or 0) + 2

    def _draw(self, c: dict, k: float) -> _Shot:
        pad = self._pad(c)
        k = min(k, math.sqrt(MAX_PX / ((c["w"] + 2 * pad) * (c["h"] + 2 * pad))))
        pad = math.ceil(pad * k) / k
        w, h = (max(1, math.ceil((c[s] + 2 * pad) * k)) for s in ("w", "h"))
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHints(HINTS)
        p.scale(k, k)
        p.translate(pad, pad)
        if c["kind"] == "node":
            import vector_render as VR
            x, y, bw, bh = c["box"]
            p.setClipRect(QRectF(0, 0, c["w"], c["h"]))
            p.scale(c["w"] / bw, c["h"] / bh)
            p.translate(-x, -y)
            VR.paint_node(p, c["content"])
        else:
            if c.get("cut"):                            # lo que se salía de su hoja (motion.link)
                p.setClipPath(_cut_path(c))
            import graphics_engine as G
            G.paint_element(p, c["content"], self.photos, img_px=k, max_img=4096)
        p.end()
        return _Shot((c["w"], c["h"], c["content"], c.get("cut")), img, -pad, -pad, k)

    def _shot(self, c: dict, need: float, base: float) -> _Shot:
        """La capa pintada a `need` px por unidad o algo más. `base` = el tamaño del proyecto en esta imagen."""
        n = math.ceil(math.log(max(need, 1e-6) / base, STEP) - 1e-6)
        key = (c["id"], round(base, 6), n)
        got = self._shots.get(key)
        sig = (c["w"], c["h"], c["content"], c.get("cut"))
        if got is None or (got.sig[2] is not sig[2] and got.sig != sig) or got.sig[:2] != sig[:2] or got.sig[3] != sig[3]:
            got = self._draw(c, base * STEP ** n)
            self._shots[key] = got
            total = sum(s.img.sizeInBytes() for s in self._shots.values())
            for old in list(self._shots):
                if total <= CACHE_MB * 1024 * 1024 or old == key:
                    break
                total -= self._shots.pop(old).img.sizeInBytes()
        got.sig = sig
        self._shots.move_to_end(key)
        return got

    # -------------------------------------------------------------- un instante
    def frame(self, doc: dict, t, w: int = 0, h: int = 0, skip=()) -> QImage:
        """El proyecto en `t`, a `w`×`h`; transparente donde no hay nada, si no tiene fondo."""
        w, h = w or doc["w"], h or doc["h"]
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(QColor(doc["bg"]) if doc["bg"] else Qt.transparent)
        p = QPainter(img)
        p.setRenderHints(HINTS)
        self._page(p, (w, h), doc, t, (w / doc["w"], 0.0, 0.0, h / doc["h"], 0.0, 0.0), skip)
        p.end()
        return img

    def paint(self, p, size, doc: dict, t, x: float, y: float, k: float) -> None:
        """El proyecto en `t` sobre lo que ya hay en `p` (una hoja de `size` px), con su esquina en `x`, `y` y `k` px por unidad."""
        p.save()
        p.setRenderHints(HINTS)
        r = QRectF(x, y, doc["w"] * k, doc["h"] * k)
        p.setClipRect(r, Qt.IntersectClip)
        if doc["bg"]:
            p.fillRect(r, QColor(doc["bg"]))
        self._page(p, size, doc, t, (k, 0.0, 0.0, k, x, y), ())
        p.restore()

    def _page(self, p, size, doc, t, m, skip) -> None:
        kids: dict = {}
        for c in doc["layers"]:
            kids.setdefault(c["parent"], []).append(c)
        self._base, self._size = m[0], size
        self._level(p, doc, kids, "", m, float(t), MV.REST, True, skip)

    def rgba(self, doc: dict, t, w: int = 0, h: int = 0) -> np.ndarray:
        """Lo mismo como RGBA de 8 bits con el alfa sin multiplicar, para guardarlo."""
        img = self.frame(doc, t, w, h).convertToFormat(QImage.Format_RGBA8888)
        return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 4] \
            .reshape(img.height(), img.width(), 4).copy()

    def _level(self, p, doc, kids, parent, m, t, up: MV.State, still: bool, skip) -> None:
        one = float(M.frame_dur(doc))
        for c in kids.get(parent, ()):
            if not M.on_air(c, t) or c["id"] in skip:
                continue
            lt = t - float(c["start"])
            s = M.state(doc, c, t)
            op = M.value(c, "op", lt) * s.op
            if op <= 0.001:
                continue
            own = M.matrix(c, lt, s)
            quiet = still and any(own == M.matrix(c, lt + d, M.state(doc, c, t + d)) for d in (-one, one))
            mm = M.mul(m, own)
            if c["kind"] != "group":
                self._layer(p, c, mm, op, s, up, quiet)
                continue
            # lo que hace el grupo entero («Dibujarse», letra a letra) lo hacen los de dentro
            down = MV.State(draw=min(up.draw, s.draw), letters=s.letters or up.letters, wave=s.wave or up.wave)
            if op > 0.999:
                self._level(p, doc, kids, c["id"], mm, t, down, quiet, skip)
                continue
            sheet = QImage(*self._size, QImage.Format_ARGB32_Premultiplied)      # se apaga el conjunto, no cada pieza
            sheet.fill(0)
            q = QPainter(sheet)
            q.setRenderHints(HINTS)
            self._level(q, doc, kids, c["id"], mm, t, down, quiet, skip)
            q.end()
            p.resetTransform()
            p.setOpacity(op)
            p.drawImage(0, 0, sheet)
            p.setOpacity(1.0)

    def _layer(self, p, c, m, op, s: MV.State, up: MV.State, quiet: bool) -> None:
        need = math.sqrt(abs(m[0] * m[3] - m[1] * m[2]))
        if need < 1e-4:
            return
        shot = self._shot(c, need, self._base)
        a, b, cc, d, e, f = M.mul(m, (1 / shot.k, 0.0, 0.0, 1 / shot.k, shot.x, shot.y))
        if quiet and abs(b) + abs(cc) < 1e-9 and abs(a - 1) + abs(d - 1) < 1e-6:
            e, f = round(e), round(f)                   # quieta y a su tamaño: cada píxel en su sitio, nítida
        p.setTransform(QTransform(a, b, cc, d, e, f))
        draw = min(s.draw, up.draw)
        letters, wave = s.letters or up.letters, s.wave or up.wave
        if draw < 0.9999:
            self._drawing(p, c, shot, op, draw)
        elif (letters or wave) and c["kind"] == "el" and c["content"]["type"] == "text":
            self._by_letters(p, c, shot, op, MV.State(letters=letters, wave=wave))
        else:
            if letters and letters[0] < 1:              # lo que no es texto, aparece
                op *= min(1.0, max(0.0, MV.ease("out", letters[0])))
            p.setOpacity(op)
            p.drawImage(0, 0, shot.img)
        p.setOpacity(1.0)

    def _by_letters(self, p, c, shot, op, s: MV.State) -> None:
        if shot.letters is None:
            shot.letters = _strips(letter_boxes(c["content"]), shot)
        n = len(shot.letters)
        for i, (r, line) in enumerate(shot.letters):
            o, dy = MV.letter(s, i, n)
            if o > 0.001:
                p.setOpacity(op * o)
                p.drawImage(r.translated(0, dy * line), shot.img, r)

    def _drawing(self, p, c, shot, op, d) -> None:
        if shot.lines is None:
            k = max(shot.k, 0.05)
            shot.lines = [(_polylines(path, k), QColor(_qt_color(col)), width) for path, col, width in _outlines(c)]
        if not shot.lines:                              # una foto: se descubre de lado a lado
            p.setOpacity(op)
            r = QRectF(0, 0, shot.img.width() * d, shot.img.height())
            p.drawImage(r, shot.img, r)
            return
        fill = min(1.0, max(0.0, (d - FILL_FROM) / (1 - FILL_FROM)))
        if fill > 0:
            p.setOpacity(op * fill)
            p.drawImage(0, 0, shot.img)
        q = min(1.0, d / LINE_TILL)
        p.setOpacity(op * (1 - fill * fill))
        p.save()
        p.scale(shot.k, shot.k)
        p.translate(-shot.x, -shot.y)
        if c.get("cut"):
            p.setClipPath(_cut_path(c), Qt.IntersectClip)
        p.setBrush(Qt.NoBrush)
        for lines, col, width in shot.lines:
            p.setPen(QPen(col, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            for ln in lines:
                p.drawPolyline(_part(ln, q))
        p.restore()

    # -------------------------------------------------------------- qué hay debajo del ratón
    def hit(self, doc: dict, t, x: float, y: float, slack: float = 4.0) -> str:
        """La capa que se ve en ese punto del proyecto (la de dentro, si es un grupo); «» si ninguna."""
        for c in reversed(doc["layers"]):
            if c["kind"] == "group" or c["locked"] or not self._seen(doc, c, t):
                continue
            m = QTransform(*M.world(doc, c["id"], t))
            inv, ok = m.inverted()
            if not ok:
                continue
            k = math.sqrt(abs(m.determinant()))
            q = inv.map(QPointF(x, y))
            shot = self._shot(c, k, 1.0)
            px, py = (q.x() - shot.x) * shot.k, (q.y() - shot.y) * shot.k
            r = max(1, round(slack / k * shot.k))
            spot = shot.img.copy(round(px) - r, round(py) - r, 2 * r + 1, 2 * r + 1)      # fuera de la capa, vacío
            if (np.frombuffer(spot.constBits(), np.uint8)[3::4] > 16).any():
                return c["id"]
        return ""

    @staticmethod
    def _seen(doc: dict, c: dict, t) -> bool:
        while True:
            if not M.on_air(c, t) or M.value(c, "op", float(t - c["start"])) <= 0.001:
                return False
            if not c["parent"]:
                return True
            c = M.find(doc, c["parent"])


def _cut_path(c: dict) -> QPainterPath:
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(x, y) for x, y in c["cut"]]))
    path.closeSubpath()
    return path


def _qt_color(c: str) -> str:
    """#RRGGBB o #RRGGBBAA, como en Graphics y Vector; Qt lo lee al revés."""
    return "#" + c[7:9] + c[1:7] if len(c) == 9 and c[0] == "#" else c


def _strips(boxes: list, shot: _Shot) -> list:
    """El trozo de imagen de cada letra: juntas dan el texto entero, sin huecos ni solapes."""
    out, rows = [], []
    for b in boxes:
        if rows and rows[-1][0][2] == b[2] and b[0] >= rows[-1][-1][0]:
            rows[-1].append(b)
        else:
            rows.append([b])
    W, H = shot.img.width(), shot.img.height()
    ys = [0] + [round(((a[0][3] + b[0][2]) / 2 - shot.y) * shot.k) for a, b in zip(rows, rows[1:])] + [H]
    for row, y0, y1 in zip(rows, ys, ys[1:]):
        xs = [0] + [round((b[0] - shot.x) * shot.k) for b in row[1:]] + [W]
        for b, x0, x1 in zip(row, xs, xs[1:]):
            out.append((QRectF(x0, y0, x1 - x0, y1 - y0), b[4] * shot.k))
    return out
