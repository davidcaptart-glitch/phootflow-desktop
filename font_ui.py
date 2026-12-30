"""LETRA (D-540), la ventana: una fuente que se hace dentro de VECTOR (láminas `Fuentes_1` y `Fuentes_2`).

`Letters` lo une todo: lee `doc["font"]` (`font_model`), lo cambia siempre con un paso del historial del dibujo y avisa (`changed`). `Stage` es lo que se ve
encima del lienzo de VECTOR mientras está elegida la parte «Letra»: `LetterCanvas` (el mismo lienzo de nodos, con la letra abierta), la tira del abecedario,
la mezcla (`font_start_ui`) y la prueba (`font_save_ui`). El dibujo de debajo no se toca."""
from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QToolTip, QVBoxLayout, QWidget

import font_letters as F
import font_model as FM
import theme as T
import vector_canvas as VC
import vector_geom as VG
import vector_model as VM
from jewelry import ui_kit as K
from settings_link import tr

WORDS = ("casa barco cielo duna eco faro gato hilo isla joya kilo luna mar noche año ola playa queso ruta sol tren uva vela web taxi yate zinc "
         "Alba Bahía Cala Duna Este Faro Gala Hotel Isla Jazz Kiosko Luna Mar Norte Ñora Ola Puerto Quilla Regata Sur Travesía Uva Vela Watt Xilo Yate Zarpa "
         "1066 2025 3470 48 59 mañana también canción jamás pingüino").split()
STEPS = (10, 25, 50, 100)
QUIET = ("Ctrl+A", "Ctrl+C", "Ctrl+X", "Ctrl+V", "Ctrl+Shift+V", "Ctrl+D", "Ctrl+G", "Ctrl+Shift+G", "Ctrl+B", "Ctrl+Shift+O", "Ctrl+8", "Ctrl+Alt+8", "Ctrl+Alt+L",
         "Ctrl+Shift+T", "Ctrl+Shift+I", "Ctrl+]", "Ctrl+[", "Ctrl+Shift+]", "Ctrl+Shift+[", "Ctrl+J", "Ctrl+Shift+J", "Delete", "Backspace")


def paper() -> str:
    """El papel donde se dibuja la letra: oscuro de noche y claro de día."""
    return T.either(T.PASTEBOARD, "SURFACE_2")


def quote(ch: str) -> str:
    return f"«{ch}»"


def word_for(ch: str, have) -> str:
    """Una palabra que lleva esa letra, con letras que la fuente tenga."""
    ok = lambda w: all(c in have for c in w)  # noqa: E731
    got = next((w for w in WORDS if ch in w and ok(w)), "")
    if got:
        return got
    if ch.isalpha() or ch.isdigit():
        return ch * 3
    return next((w for w in (f"n{ch}o", ch * 3) if ok(w)), ch)


class Letters(QObject):
    """Lo que hay entre la ventana y la fuente del dibujo abierto."""
    changed = Signal()            # la fuente es otra (un paso, deshacer, otra letra abierta)
    live = Signal()               # a medio arrastrar un regulador
    asked = Signal(str)           # una pantalla: points · form · from · try · save
    said = Signal(str)

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.only = False
        self._tx = None
        self._seen = None

    # ---- lo que hay
    @property
    def doc(self) -> dict | None:
        return self.view.doc

    @property
    def f(self) -> dict | None:
        d = self.doc
        if d is None or "font" not in d:
            return None
        f = d["font"]
        if self._seen is not f and (not isinstance(f, dict) or f.get("v") != FM.VERSION or not all(k in f for k in FM.new())):
            good = FM.clean(f)                                            # de un archivo tocado a mano o de otra versión
            if good is None:
                d.pop("font")
                return None
            f = d["font"] = good
        self._seen = f
        return f

    @property
    def glyphs(self) -> dict:
        b = (self.doc or {}).get("font_base")
        return b.get("glyphs") or {} if isinstance(b, dict) else {}

    @property
    def bad(self) -> dict:
        """Las letras que no se han podido mezclar y siguen sin arreglar: {letra: por qué}."""
        b, f = (self.doc or {}).get("font_base"), self.f
        if not isinstance(b, dict) or f is None or FM.is_own(f):
            return {}
        return {c: why for c, why in (b.get("bad") or {}).items() if c not in f["hand"]}

    @property
    def ch(self) -> str:
        f = self.f
        return f["open"] if f else "a"

    def chars(self) -> str:
        f = self.f
        return FM.chars(f, self.glyphs) if f else F.CHARS

    # ---- cambiarla
    def step(self, label: str, fn, merge: str = "") -> None:
        """Un paso del historial: `fn(fuente)` devuelve la nueva."""
        f = self.f
        if f is None:
            return
        self.stop()
        new = fn(f)
        if new != f:
            tx = self.view.history.begin(label, merge)
            tx.set(self.doc, "font", new)
            tx.commit()
            self.changed.emit()

    def slide(self, label: str, fn) -> None:
        """Arrastrando un regulador: se ve al momento y todo el arrastre es un solo paso (`stop` lo cierra)."""
        if self.f is None:
            return
        if self._tx is None:
            self._tx = self.view.history.begin(label)
        self._tx.set(self.doc, "font", fn(self.f))
        self.live.emit()

    def stop(self) -> None:
        tx, self._tx = self._tx, None
        if tx is not None and self.view.history.active is tx:
            tx.commit()
            self.changed.emit()

    def make(self, f: dict, base: dict | None = None, label: str = "") -> None:
        """Una fuente nueva en este dibujo (o la de antes, desde otro sitio)."""
        self.stop()
        tx = self.view.history.begin(label or tr("Letra nueva"))
        tx.set(self.doc, "font", f)
        if base is not None:
            tx.set(self.doc, "font_base", base)
        elif "font_base" in self.doc:
            tx.unset(self.doc, "font_base")
        tx.commit()
        self.only = False
        self.changed.emit()

    def open(self, ch: str) -> None:
        """Abrir otra letra no es un cambio: se apunta en la propia fuente, así deshacer vuelve a la letra que cambió."""
        f = self.f
        if f is not None and ch in self.chars() and ch != f["open"]:
            self.stop()
            f["open"] = ch
            self.only = ch in f["hand"]
            self.changed.emit()

    def scope(self, only: bool) -> None:
        """«Solo la a» o «Todas las letras». Elegirlo no cambia nada; lo que se mueva después, sí."""
        self.only = only
        self.changed.emit()


# ---------------------------------------------------------------- el lienzo con la letra abierta
class LetterCanvas(VC.VectorCanvas):
    """El lienzo de nodos de VECTOR con la letra abierta. Trabaja sobre un dibujo suelto (1 px = 1 unidad de la fuente) y cada paso se escribe en la fuente
    dentro de la misma transacción: Ctrl+Z es el de siempre."""

    def __init__(self, letters: Letters, parent=None):
        super().__init__(parent)
        self.lt = letters
        self.ids: list[str] = []
        self.width0 = 500.0
        self.key = None
        self.ghost: QPainterPath | None = None
        self.side = 0                          # desde qué x se ven «en una palabra» y «en espejo» (0 = no caben)
        self.setAcceptDrops(False)
        self.setAccessibleName(tr("La letra abierta, con sus puntos"))
        self.tool = "direct"
        letters.live.connect(self.refresh)
        letters.changed.connect(self.refresh)

    # ---- de la fuente al lienzo
    def _matrix(self, f: dict, ch: str) -> list[float]:
        p = FM.spec_of(f, ch)
        return [p["wd"] if not FM.is_own(f) else 1.0, 0.0, math.tan(math.radians(p["sl"])), -1.0, 0.0, 0.0]

    def refresh(self) -> None:
        f = self.lt.f
        if f is None:
            self.key, self.doc = None, None
            self.update()
            return
        ch, got = f["open"], FM.letter(f, self.lt.glyphs, f["open"])
        subs, self.width0 = got if got else ([], 500.0)
        m, new = self._matrix(f, ch), (id(self.lt.doc), ch)
        now = self.subs() if self.doc is not None and self.key == new else None
        grid = {"size": float(f["step"] or 50), "every": 100, "kind": "rect", "angle": 30.0}
        if now is not None and len(now) == len(subs) and all(_near(a, b) for a, b in zip(now, subs)) and self._node(0).get("transform") == m \
                and self.doc["grid"] == grid and self.doc["view"]["snap_grid"] == bool(f["step"]):
            self.update()
            return
        keep = {(self.ids.index(i), si, ni) for i, si, ni in self.nodesel if i in self.ids} if now is not None else set()
        d = VM.new_document(10, 10, "Letra")
        d["artboards"] = []
        d["grid"] = grid
        d["view"] = {**d["view"], "rulers": False, "guides": True, "snap": True, "snap_points": False, "snap_grid": bool(f["step"])}
        X = FM.spec_of(f, ch).get("x") or FM._x_height(self.lt.glyphs)
        d["guides"] = [VM.guide("y", -y) for y in (F.CAP, X, 0.0, -F.DESC)]
        d["view"]["lock_guides"] = True
        st = VM.style(fill=None, stroke=None, stroke_w=1.0)
        lay = VM.layers(d)[0]
        self.ids = []
        for s in subs:
            n = VM.path([{"nodes": s["nodes"], "closed": bool(s["closed"])}], st, "Trazo")
            n["transform"], n["part"] = list(m), s.get("part", "")
            lay["children"].append(n)
            self.ids.append(n["id"])
        first = self.key is None or self.key[0] != new[0]
        self.key, self.ghost = new, None
        z = (self.zoom, list(self.pan), self.rotation)
        self.doc, self.history, self.drag, self.pen_id = d, self.lt.view.history, None, None
        self.active_layer, self.ab_sel = lay["id"], -1
        self.sel, self.nodesel = list(self.ids), {(self.ids[k], si, ni) for k, si, ni in keep if k < len(self.ids) and ni < len(subs[k]["nodes"])}
        self.zoom, self.pan, self.rotation = z
        self._doc_rev += 1
        if first or now is None:
            self.fit()
        self.update()

    def _node(self, i: int) -> dict:
        return VM.find(self.doc, self.ids[i])[0] or {} if self.ids else {}

    def subs(self) -> list[dict]:
        """Los trazos tal como están ahora en el lienzo."""
        return [{"nodes": s["nodes"], "closed": bool(s["closed"]), "part": n.get("part", "")} for n in VM.layers(self.doc)[0]["children"] for s in n.get("subs", [])]

    def commit(self, tx) -> None:
        """Lo que se ha movido pasa a la fuente en el mismo paso."""
        f = self.lt.f
        self.ghost = None
        if tx.ops and f is not None and self.key == (id(self.lt.doc), f["open"]):
            tx.set(self.lt.doc, "font", FM.with_nodes(f, self.lt.glyphs, f["open"], self.subs(), self.lt.only))
        tx.commit()
        self.touch()
        self.lt.changed.emit()

    def begin(self, label: str, merge: str = ""):
        self.lt.stop()
        f = self.lt.f
        self.ghost = FM.rough(f, self.lt.glyphs, f["open"])[0] if f else None
        names = {"Mover nodos": tr("Mover puntos"), "Tirador": tr("Mover la curva"), "Quitar nodos": tr("Quitar puntos"), "Añadir nodo": tr("Añadir un punto"),
                 "Nodo suave / esquina": tr("Punto suave o esquina")}
        return super().begin(f"{names.get(label, label)} · {self.lt.ch}", merge)

    # ---- solo puntos: la letra entera está siempre elegida
    def set_selection(self, ids, nodes=None) -> None:
        super().set_selection([i for i in self.ids], nodes if nodes is not None else set())

    def set_tool(self, tool: str) -> None:
        if tool in ("direct", "hand", "zoom"):
            super().set_tool(tool)

    def delete_selection(self) -> None:
        n = sum(len(s["nodes"]) for s in self.subs())
        if self.nodesel and n - len(self.nodesel) < 2:
            self.lt.said.emit(tr("Una letra necesita al menos dos puntos"))
        elif self.nodesel:
            self.delete_nodes()

    def nudge(self, dx: float, dy: float) -> None:
        if self.nodesel:
            self._move_nodes_by(dx, dy, "Mover nodos", merge=f"letra-{self.lt.ch}")

    def keyPressEvent(self, e) -> None:
        if self.doc is None:
            return
        if e.matches(QKeySequence.SelectAll):
            self.nodesel = {(i, si, ni) for i in self.ids for si, s in enumerate(VM.find(self.doc, i)[0]["subs"]) for ni in range(len(s["nodes"]))}
            self.update()
            return
        if e.text() and e.text().isprintable() and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier) and e.key() != Qt.Key_Space:
            self.lt.open(e.text())                 # escribir una letra la abre
            return
        super().keyPressEvent(e)

    def fit(self) -> None:
        """La letra entre sus líneas, con sitio a la derecha para verla en una palabra."""
        l, t, r, b = self.pad
        W, H = max(120, self.width() - l - r), max(120, self.height() - t - b)
        self.rotation = 0.0
        self.side = 0
        z = min(H / (F.ASC + F.DESC + 90.0), W * .8 / max(300.0, self.width0))
        at = l + W * .5
        if W >= 760:
            self.side = l + round(W * .63)
            at = l + W * .4
            z = min(z, (W * .23 - 24) * 2 / max(200.0, self.width0))
        self.zoom = max(.05, z)
        self.pan = [at - self.width0 / 2 * self.zoom, t + H / 2 + (F.ASC - F.DESC) / 2 * self.zoom]
        self.update()
        self._view_moved()

    fit_all = fit_artboard = fit

    # ---- lo que se pinta
    def shape_now(self) -> tuple[QPainterPath, float]:
        f = self.lt.f
        return FM.shape(f, f["open"], self.subs(), self.width0)

    def _paint_artboards(self, q: QPainter) -> None:
        f = self.lt.f
        q.fillRect(self.rect(), QColor(paper()))
        if f is None or self.key is None:
            return
        self._paint_net(q, f)
        q.save()
        q.setTransform(QTransform(self.zoom, 0, 0, -self.zoom, self.pan[0], self.pan[1]))
        ink = QColor(T.TEXT_STRONG)
        if self.drag is not None and self.ghost is not None:
            q.fillPath(self.ghost, QColor(ink.red(), ink.green(), ink.blue(), 26))
        shape = self.shape_now()[0]
        q.fillPath(shape, QColor(ink.red(), ink.green(), ink.blue(), 84))
        pen = QPen(ink, 2)
        pen.setCosmetic(True)
        q.setPen(pen)
        q.setBrush(Qt.NoBrush)
        q.drawPath(shape.simplified())
        q.restore()

    def _paint_net(self, q: QPainter, f: dict) -> None:
        line, step = QColor(T.LINE), (f["step"] or 50) * self.zoom
        while step < 11:
            step *= 2
        q.setPen(QPen(line, 1))
        x = self.pan[0] % step
        while x < self.width():
            q.drawLine(QPointF(round(x) + .5, 0), QPointF(round(x) + .5, self.height()))
            x += step
        y = self.pan[1] % step
        while y < self.height():
            q.drawLine(QPointF(0, round(y) + .5), QPointF(self.width(), round(y) + .5))
            y += step

    def _paint_guides(self, p: QPainter) -> None:
        f = self.lt.f
        if f is None:
            return
        X = FM.spec_of(f, f["open"]).get("x") or FM._x_height(self.lt.glyphs)
        tone, left = QColor(VC.ACTIVE), self.pad[0]
        font = T.ui_font(T.UI_TEXT, 12)
        p.setFont(font)
        for name, y in ((tr("Altas"), F.CAP), (tr("Altura de la x"), X), (tr("Línea de base"), 0.0), (tr("Bajas"), -F.DESC)):
            sy = round(self.pan[1] - y * self.zoom) + .5
            p.setPen(QPen(tone, 1.4 if not y else 1, Qt.SolidLine if not y else Qt.DashLine))
            p.drawLine(QPointF(0, sy), QPointF(self.width(), sy))
            p.setPen(QColor(T.TEXT_SOFT))
            p.drawText(QPointF(left + 14, sy - 6), name)

    def _paint_nodes(self, p: QPainter) -> None:
        many = sum(len(s["nodes"]) for s in self.subs()) > 26
        tone, soft = QColor(VC.ACTIVE), QColor(T.TEXT_SOFT)
        for nid in self.ids:
            pts = self._anchor_screen(nid)
            near = self._near(nid, pts) if many else {(si, ni) for si, ni, *_ in pts}
            for si, ni, P, Ii, O in pts:
                if (si, ni) in near:
                    for H in (Ii, O):
                        if (H - P).manhattanLength() > 1:
                            p.setPen(QPen(soft, 1))
                            p.drawLine(P, H)
                            p.setBrush(QColor(T.SURFACE))
                            p.drawEllipse(H, 4, 4)
            for si, ni, P, _i, _o in pts:
                on = (nid, si, ni) in self.nodesel
                p.setPen(QPen(QColor(T.ACCENT) if on else tone, 2))
                p.setBrush(QColor(T.ACCENT) if on else QColor(T.SURFACE))
                p.drawRect(QRectF(P.x() - 5, P.y() - 5, 10, 10))

    def _paint_overlays(self, p: QPainter) -> None:
        f = self.lt.f
        if f is None or self.key is None:
            return
        pen = QPen(QColor(VC.ACTIVE), 2)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for i in self.ids:
            p.drawPath(self._world_qpath(i))
        self._paint_nodes(p)
        d = self.drag or {}
        if d.get("mode") in ("marquee", "nodemarquee", "zoombox"):
            p.setPen(QPen(QColor(VC.ACTIVE), 1, Qt.DashLine))
            p.drawRect(QRectF(d["start_s"], d["cur_s"]).normalized())
        elif d.get("mode") in ("nodes", "handle"):
            self._paint_drag(p, d)
        if self.side:
            self._paint_side(p, f)

    def _paint_drag(self, p: QPainter, d: dict) -> None:
        if d["mode"] == "nodes":
            i, si, ni = min(self.nodesel, default=("", 0, 0))
            if not i:
                return
            was, now = d["data"][i][0][si]["nodes"][ni]["p"], VM.find(self.doc, i)[0]["subs"][si]["nodes"][ni]["p"]
        else:
            i, si, ni = d["id"], d["si"], d["ni"]
            was, now = d["subs0"][si]["nodes"][ni][d["which"]], VM.find(self.doc, i)[0]["subs"][si]["nodes"][ni][d["which"]]
        dx, dy = round(now[0] - was[0]), round(now[1] - was[1])
        if not dx and not dy:
            return
        text = tr("Arrastrando · {x}, {y}").format(x=dx, y=dy).replace("-", "−")
        font = T.ui_font(T.UI_TEXT, 13)
        font.setWeight(QFont.DemiBold)
        w = QFontMetrics(font).horizontalAdvance(text) + 24
        n = VM.find(self.doc, i)[0]
        at = QPointF(*VG.apply(VG.mul(self.view(), n["transform"]), *now))
        x = at.x() - w - 18 if at.x() - w - 18 > self.pad[0] else at.x() + 18
        p.setPen(QPen(QColor(T.LINE), 1))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(QRectF(x, at.y() - 34, w, 30), 7, 7)
        p.setFont(font)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(QRectF(x, at.y() - 34, w, 30), Qt.AlignCenter, text)

    def _paint_side(self, p: QPainter, f: dict) -> None:
        """La letra en una palabra y sus espejos; no salen si la letra ampliada llega hasta ahí."""
        gl, ch, x = self.lt.glyphs, f["open"], self.side
        if self.pan[0] + self.width0 * self.zoom > x - 12 or self.pan[0] < self.pad[0]:
            return
        room, top = self.width() - self.pad[2] - x - 18, self.pad[1] + 54
        text = QColor(T.TEXT_STRONG)

        def head(y, words):
            font = T.ui_font(T.UI_TEXT, 12)
            font.setWeight(QFont.Bold)
            p.setFont(font)
            p.setPen(QColor(T.TEXT_SOFT))
            p.drawText(QPointF(x, y), words.upper())
        have = set(self.lt.chars())
        head(top, tr("En una palabra"))
        q, w = FM.line(f, gl, word_for(ch, have), 100)
        s = min(1.0, room / max(1.0, w))
        p.fillPath(QTransform(s, 0, 0, s, x, top + 96 * s + 10).map(q), text)
        y = top + 170
        if y + 180 > self.height() - self.pad[3]:
            return
        if FM.is_own(f) or {"b", "d", "p", "q"} <= have:
            head(y, tr("En espejo"))
            q, w = FM.line(f, gl, "b", 100)
            r, w2 = FM.line(f, gl, "dpq", 100)
            s = min(1.0, room / max(1.0, w + 30 + w2))
            p.fillPath(QTransform(s, 0, 0, s, x, y + 96 * s + 8).map(q), text)
            p.fillPath(QTransform(s, 0, 0, s, x + (w + 30) * s, y + 96 * s + 8).map(r), QColor(VC.ACTIVE) if f.get("mirror") else text)
            own = [c for c in "dpq" if c in f["hand"]]
            say = tr("De la «b» salen la d, la p y la q: cambias una y cambian las cuatro") if f.get("mirror") and not own else \
                tr("De la «b» salen las que no has cambiado a mano") if f.get("mirror") else tr("Ahora va cada una por su lado: se juntan en «Espejo»")
            p.setFont(T.ui_font(T.UI_TEXT, 12))
            p.setPen(QColor(T.TEXT_SOFT))
            p.drawText(QRectF(x, y + 134, room, 44), Qt.TextWordWrap, say)


def _near(a: dict, b: dict) -> bool:
    return len(a["nodes"]) == len(b["nodes"]) and bool(a["closed"]) == bool(b["closed"]) and \
        all(abs(m[k][j] - n[k][j]) < .02 for m, n in zip(a["nodes"], b["nodes"]) for k in ("p", "i", "o") for j in (0, 1))


# ---------------------------------------------------------------- el abecedario
class Cells(QWidget):
    """Todas las letras en su rejilla: un clic abre la suya; con las flechas y Intro, igual."""
    W, H, GAP = 48, 82, 3

    def __init__(self, letters: Letters):
        super().__init__()
        self.lt = letters
        self.cols, self.hot = 1, ""
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(tr("El abecedario: elige la letra que quieres abrir"))

    def relay(self, width: int) -> None:
        self.cols = max(4, (width + self.GAP) // (self.W + self.GAP))
        rows = -(-len(self.lt.chars()) // self.cols)
        self.setFixedHeight(rows * (self.H + self.GAP))
        self.update()

    def cell(self, i: int) -> QRect:
        w = (self.width() + self.GAP) / self.cols
        x = round(i % self.cols * w)
        return QRect(x, i // self.cols * (self.H + self.GAP), round(w) - self.GAP, self.H)

    def at(self, pos) -> str:
        for i, c in enumerate(self.lt.chars()):
            if self.cell(i).contains(pos):
                return c
        return ""

    def paintEvent(self, e) -> None:
        f = self.lt.f
        if f is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        bad, gl = self.lt.bad, self.lt.glyphs
        s = .054
        for i, c in enumerate(self.lt.chars()):
            r = self.cell(i)
            if not r.intersects(e.rect()):
                continue
            on, box = c == f["open"], QRectF(r).adjusted(1, 1, -1, -1)
            p.setPen(QPen(QColor(VC.ACTIVE if on else T.WARN if c in bad else T.EDGE_HOVER if c == self.hot else T.LINE), 2 if on else 1))
            p.setBrush(QColor(T.SURFACE_2))
            p.drawRoundedRect(box, 6, 6)
            q, w = FM.rough(f, gl, c)
            k = min(s, (r.width() - 8) / max(1.0, w))
            p.fillPath(QTransform(k, 0, 0, -k, r.center().x() - w * k / 2, r.top() + self.H * .64).map(q), QColor(T.TEXT_STRONG))
            if c in f["hand"]:                                            # va por su cuenta
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(VC.ACTIVE))
                p.drawEllipse(QPointF(r.right() - 7, r.top() + 8), 3, 3)
        p.end()

    def mousePressEvent(self, e) -> None:
        c = self.at(e.position().toPoint())
        if c and e.button() == Qt.LeftButton:
            self.lt.open(c)

    def mouseMoveEvent(self, e) -> None:
        c = self.at(e.position().toPoint())
        if c != self.hot:
            self.hot = c
            self.update()

    def leaveEvent(self, _e) -> None:
        self.hot = ""
        self.update()

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            c, f = self.at(e.pos()), self.lt.f
            if c and f:
                why = self.lt.bad.get(c)
                QToolTip.showText(e.globalPos(), tr("{c}: no encaja. {why}").format(c=quote(c), why=why) if why else
                                  tr("{c}: va por su cuenta").format(c=quote(c)) if c in f["hand"] else quote(c), self)
            return True
        return super().event(e)

    def keyPressEvent(self, e) -> None:
        cs = self.lt.chars()
        i = cs.find(self.lt.ch)
        d = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -self.cols, Qt.Key_Down: self.cols}.get(e.key())
        if d and 0 <= i + d < len(cs):
            self.lt.open(cs[i + d])
        elif e.text() and e.text().isprintable() and e.text() in cs and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            self.lt.open(e.text())
        else:
            super().keyPressEvent(e)


class Strip(QWidget):
    """La tira de abajo: qué ha cambiado y el abecedario entero, desplazable."""

    def __init__(self, letters: Letters, parent=None):
        super().__init__(parent)
        self.lt = letters
        self.setProperty("assistantAvoid", True)                          # la mascota no se pone encima de una letra
        self.setObjectName("fontStrip")
        self.setAttribute(Qt.WA_StyledBackground, True)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 8, 12, 6)
        v.setSpacing(6)
        h = QHBoxLayout()
        h.setSpacing(16)
        self.head, self.note = K.strong("", 14), QLabel()
        self.note.setObjectName("muted")
        self.mend = QPushButton()
        self.mend.setObjectName("ghost")
        self.mend.setFixedHeight(28)
        self.mend.setStyleSheet("padding: 0 12px;")
        self.head.setFixedHeight(28)
        self.mend.setCursor(Qt.PointingHandCursor)
        self.mend.clicked.connect(self.next_bad)
        h.addWidget(self.head)
        h.addWidget(self.note, 1)
        h.addWidget(self.mend)
        v.addLayout(h)
        self.cells = Cells(letters)
        sc = self.area = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QScrollArea.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        sc.setWidget(self.cells)
        sc.setStyleSheet("QScrollArea { background: transparent; border: 0; }")
        sc.viewport().setAutoFillBackground(False)
        self.cells.setAutoFillBackground(False)
        v.addWidget(sc, 1)
        self.theme_changed()
        self.wait = QTimer(self, singleShot=True, interval=140)
        self.wait.timeout.connect(self.cells.update)
        letters.live.connect(self.wait.start)
        letters.changed.connect(self.refresh)

    def theme_changed(self) -> None:
        self.setStyleSheet(f"QWidget#fontStrip {{ background: {T.SURFACE}; border-radius: 10px; }}")

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.cells.relay(self.area.viewport().width())

    def refresh(self) -> None:
        f = self.lt.f
        if f is None:
            return
        ch, bad, cs = f["open"], self.lt.bad, self.lt.chars()
        also = FM.follows(f, ch)
        if ch in bad:
            say = tr("La {c} no encaja").format(c=quote(ch))
        elif ch in f["hand"]:
            say = tr("La {c} va por su cuenta").format(c=quote(ch))
        elif self.lt.only:
            say = tr("Lo que muevas cambia solo la {c}").format(c=quote(ch))
        elif also:
            some = " ".join(also[:9]) + (" …" if len(also) > 9 else "")
            say = tr("Al mover los puntos de la {c} cambian también: {o}").format(c=quote(ch), o=some)
        else:
            say = tr("Los puntos de la {c} son solo suyos").format(c=quote(ch))
        self.head.setText(say)
        self.note.setText(bad[ch] if ch in bad else tr("Toca una letra para abrirla · {n} letras y signos").format(n=len(cs)))
        self.note.setVisible(self.width() > 760 or ch in bad)
        self.mend.setVisible(bool(bad))
        self.mend.setText(tr("1 sin encajar") if len(bad) == 1 else tr("{n} sin encajar").format(n=len(bad)))
        self.mend.setToolTip(tr("Ir a la siguiente letra que no encaja"))
        self.cells.relay(self.area.viewport().width())
        i = cs.find(ch)
        if i >= 0:
            r = self.cells.cell(i)
            self.area.ensureVisible(r.center().x(), r.center().y(), 0, r.height() // 2 + 4)

    def next_bad(self) -> None:
        bad, cs = self.lt.bad, self.lt.chars()
        i = cs.find(self.lt.ch)
        ring = [c for c in cs[i + 1:] + cs[:i + 1] if c in bad]
        if ring:
            self.lt.open(ring[0])


# ---------------------------------------------------------------- encima del lienzo de VECTOR
class Stage(QWidget):
    """Lo que ocupa el lienzo mientras está elegida «Letra»: los puntos, la mezcla o la prueba."""

    def __init__(self, letters: Letters, parent):
        super().__init__(parent)
        self.lt, self.page, self.hole = letters, "points", QRect()
        self.setObjectName("fontStage")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.canvas, self.strip = LetterCanvas(letters, self), Strip(letters, self)
        self.more: dict[str, QWidget] = {}                                # las otras páginas, que ocupan todo el hueco
        self.theme_changed()
        for w in (self, self.canvas):
            w.installEventFilter(self)
        letters.view.canvas.installEventFilter(self)
        letters.view.canvas.docChanged.connect(self._doc)
        letters.changed.connect(self._page)
        self.hide()

    def theme_changed(self) -> None:
        self.setStyleSheet(f"QWidget#fontStage {{ background: {paper()}; }}")

    def _doc(self) -> None:
        """Deshacer, rehacer o abrir otro dibujo."""
        if self.isVisible() and self.lt._tx is None:
            f = self.lt.f
            self.lt.only = bool(f) and f["open"] in f["hand"]
            self.lt.changed.emit()

    def add(self, key: str, w: QWidget) -> None:
        self.more[key] = w
        w.setParent(self)
        w.hide()

    def show_page(self, key: str) -> None:
        self.page = key
        self._page()

    def _page(self) -> None:
        key = "from" if self.lt.f is None and "from" in self.more else self.page
        self.canvas.setVisible(key not in self.more)
        self.strip.setVisible(key not in self.more and self.lt.f is not None)
        for k, w in self.more.items():
            w.setVisible(k == key)

    def fill(self) -> None:
        """Al tamaño del lienzo de VECTOR; lo de dentro, en el hueco que dejan los mandos."""
        self.setGeometry(self.parentWidget().rect())
        self.place(self.hole)

    def place(self, hole: QRect) -> None:
        self.hole = hole
        if hole.width() < 10 or hole.height() < 10:
            return
        h = self.height()
        two = hole.height() >= 640
        low = 45 + (Cells.H + Cells.GAP) * (2 if two else 1) if hole.height() >= 380 else 0
        strip = QRect(hole.x() + 4, hole.bottom() + 1 - low, hole.width() - 8, low)
        self.strip.setGeometry(strip)
        self.strip.setVisible(bool(low) and self.canvas.isVisibleTo(self) and self.lt.f is not None)
        self.canvas.setGeometry(self.rect())
        pad = (hole.x(), hole.y(), max(0, self.width() - hole.right() - 1), h - hole.bottom() - 1 + low)
        if pad != self.canvas.pad:
            self.canvas.pad = pad
            if self.canvas.doc is not None:
                self.canvas.fit()
        for w in self.more.values():
            w.setGeometry(hole.adjusted(4, 4, -4, -4))

    def eventFilter(self, obj, e) -> bool:
        if obj is self.lt.view.canvas:
            if e.type() == QEvent.Resize:
                self.setGeometry(obj.rect())
        elif e.type() == QEvent.ShortcutOverride and self.isVisible():
            k = QKeySequence(e.keyCombination()).toString(QKeySequence.PortableText)
            if k in QUIET or not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier) and e.text().isprintable() and e.text():
                e.accept()                                                # estas teclas son de la letra, no del dibujo que hay debajo
                return False
        return False


# ---------------------------------------------------------------- el panel «Forma»
class FormPage(QWidget):
    """Las medidas de todas las letras o solo de la abierta, el final de los trazos, el espejo y la rejilla."""
    OWN = (("w", "Grosor", 20, 220, 1, "", 0, 1), ("wd", "Anchura", .6, 1.4, .01, "%", 0, 100), ("x", "Altura de la x", 380, 620, 1, "", 0, 1),
           ("k", "Curvas: redondas o cuadradas", .5, 1, .005, "%", 0, 1), ("con", "Contraste entre trazos", 0, .8, .01, "%", 0, 100),
           ("sl", "Inclinación", -20, 20, 1, "°", 0, 1))
    FILE = (("dw", "Más fina o más gruesa", -60, 80, 1, "", 0, 1), ("wd", "Anchura", .6, 1.4, .01, "%", 0, 100), ("sl", "Inclinación", -20, 20, 1, "°", 0, 1))

    def __init__(self, letters: Letters, tone: str):
        super().__init__()
        self.lt, self.tone, self.own = letters, tone, None
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(9)
        letters.changed.connect(self.refresh)
        letters.live.connect(self._figures)
        self.refresh()

    def build(self) -> None:
        while self.v.count():
            w = self.v.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        add, lt, f = self.v.addWidget, self.lt, self.lt.f
        self.own = FM.is_own(f)
        self.say = K.VK.Words("")
        self.say.setObjectName("muted")
        add(self.say)
        add(K.title(tr("Cambiar")))
        self.seg = K.Segments(self.tone, [("all", tr("Todas las letras")), ("one", "")])
        self.seg.picked.connect(lambda k: lt.scope(k == "one"))
        add(self.seg)
        self.dials = {}
        for key, name, lo, hi, step, unit, n, scale in (self.OWN if self.own else self.FILE):
            d = self.dials[key] = K.Dial(self.tone, tr(name), lo, hi, step, unit, n, scale)
            if key == "k":                                               # de .5 (muy redonda) a 1 (cuadrada) se lee de 0 a 100
                d._show = lambda d=d: d.edit.setText(f"{round((d.v - .5) * 200)} %")
                d._typed = lambda d=d: self._typed_curve(d)
                d.edit.editingFinished.disconnect()
                d.edit.editingFinished.connect(lambda d=d: d._typed())
            d.moved.connect(lambda v, k=key, t=name: lt.slide(tr(t), lambda f: self._put(f, k, v)))
            d.done.connect(lambda v, k=key, t=name: (lt.slide(tr(t), lambda f: self._put(f, k, v)), lt.stop()))
            add(d)
        if self.own:
            add(K.title(tr("Final de los trazos")))
            self.ends = K.Segments(self.tone, [(k, tr(t)) for k, t in F.ENDS])
            self.ends.picked.connect(lambda k: lt.step(tr("Final de los trazos"), lambda f: self._put(f, "end", k)))
            add(self.ends)
        else:
            why = K.VK.Words(tr("Parte de una fuente ya hecha: sus letras son contornos, no trazos. Por eso no se le cambian la altura de la x, las curvas ni los remates; "
                                "sí se mueven sus puntos uno a uno."))
            why.setObjectName("muted")
            add(why)
        add(K.title(tr("Espejo")))
        self.b_flip = K.act("", lambda: lt.step(tr("Letra en espejo"), lambda f: FM.flipped(f, lt.glyphs, f["open"])))
        self.b_mirror = K.act("b → d, p, q", self.mirror, tip=tr("La d, la p y la q salen siempre de la b"))
        self.b_mirror.setCheckable(True)
        add(_pair(self.b_flip, self.b_mirror))
        self.net = K.line(tr("Pegar a la rejilla"), "")
        self.b_net = QPushButton()
        self.b_net.setObjectName("ghost")
        self.b_net.clicked.connect(self._net_menu)
        self.net.layout().replaceWidget(self.net.value, self.b_net)
        self.net.value.hide()
        add(self.net)
        self.tell = K.VK.Words("")
        self.tell.setObjectName("muted")
        add(self.tell)
        self.b_back = K.act("", self.back)
        self.b_try = K.act(tr("Probar →"), lambda: lt.asked.emit("try"), "primary")
        add(_pair(self.b_back, self.b_try))
        self.v.addStretch(1)

    def back(self) -> None:
        self.lt.only = False
        self.lt.step(tr("Volver la letra"), lambda f: FM.release(f, f["open"]))

    def _put(self, f: dict, key: str, v) -> dict:
        return FM.with_spec(f, self.lt.glyphs, key, v, f["open"] if self.lt.only else None)

    def _typed_curve(self, d) -> None:
        try:
            v = min(1.0, max(.5, .5 + K.read(d.edit.text()) / 200))
        except ValueError:
            v = d.v
        if abs(v - d.v) < 1e-6:
            d._show()
        else:
            d.set(v)
            d.done.emit(v)

    def mirror(self) -> None:
        self.lt.step(tr("b → d, p, q"), lambda f: {**f, "mirror": not f.get("mirror")})
        self.refresh()

    def _net_menu(self) -> None:
        m, f = QMenu(self.b_net), self.lt.f
        for n in (0, *STEPS):
            a = m.addAction(tr("No") if not n else tr("Cada {n}").format(n=n), lambda n=n: self.lt.step(tr("Rejilla"), lambda f: {**f, "step": n}))
            a.setCheckable(True)
            a.setChecked(f["step"] == n)
        m.exec(self.b_net.mapToGlobal(self.b_net.rect().bottomLeft()))

    def _figures(self) -> None:
        f = self.lt.f
        if f is None or self.own is None:
            return
        spec = FM.spec_of(f, f["open"]) if self.lt.only else f["spec"]
        for k, d in self.dials.items():
            if not d.slider.isSliderDown() and k in spec:
                d.set(spec[k])
        if self.own:
            self.ends.set(spec["end"])

    def refresh(self) -> None:
        f = self.lt.f
        self.setEnabled(f is not None)
        if f is None:
            return
        if self.own != FM.is_own(f):
            self.build()
        c = quote(f["open"])
        hand, one = f["open"] in f["hand"], self.lt.only
        put(self.say, tr("Lo que muevas aquí cambia solo la {c}").format(c=c) if one else tr("Lo que muevas aquí cambia todas las letras a la vez"))
        self.seg.by["one"].setText(tr("Solo la {c}").format(c=c))
        self.seg.set("one" if one else "all")
        self.b_flip.setText(tr("La {c} en espejo").format(c=c))
        have = set(self.lt.chars())
        self.b_mirror.setEnabled({"b", "d", "p", "q"} <= have)
        self.b_mirror.setChecked(bool(f.get("mirror")))
        self.b_net.setText((tr("cada {n}").format(n=f["step"]) if f["step"] else tr("no")) + "  ▾")
        put(self.tell, tr("La {c} va por su cuenta: los controles de todas ya no la mueven hasta que la vuelvas.").format(c=c) if hand else
            tr("«Solo la {c}» la deja a tu manera: ya no la mueven los controles de todas hasta que la vuelvas.").format(c=f["open"]))
        self.b_back.setText(tr("Volver la {c}").format(c=c))
        self.b_back.setEnabled(FM.release(f, f["open"]) != f)
        self._figures()


def _pair(a: QWidget, b: QWidget) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(8)
    h.addWidget(a, 1)
    h.addWidget(b, 1)
    return w


def put(w, text: str) -> None:
    """Cambia una frase de varias líneas y le deja el alto que necesita."""
    if w.text() != text:
        w.setText(text)
        if w.width() > 100:
            w._fit()


class Foot(QWidget):
    """Los botones que cierran una página, siempre a la vista: si la página no cabe, se quedan en el borde de abajo del panel."""

    def __init__(self, page: QWidget, a: QPushButton, b: QPushButton):
        super().__init__(page)
        self.gap = QWidget()                                              # el sitio que guarda en la página
        self.gap.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName("fontFoot")
        self.setAttribute(Qt.WA_StyledBackground)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 2)
        v.addWidget(_pair(a, b))
        self.theme_changed()
        self.gap.setFixedHeight(self.sizeHint().height())
        self.area = None
        self.soon = QTimer(self, singleShot=True, interval=0)
        self.soon.timeout.connect(self.sit)
        page.installEventFilter(self)
        self.gap.installEventFilter(self)

    def theme_changed(self) -> None:
        self.setStyleSheet(f"QWidget#fontFoot {{ background: {T.SURFACE}; }}")

    def eventFilter(self, o, e) -> bool:
        if e.type() in (QEvent.Show, QEvent.Resize, QEvent.Move, QEvent.LayoutRequest):
            if self.area is None:
                w = self.parentWidget().parentWidget()
                while w is not None and not isinstance(w, QScrollArea):
                    w = w.parentWidget()
                if w is not None:
                    self.area = w
                    w.verticalScrollBar().valueChanged.connect(self.sit)
                    w.viewport().installEventFilter(self)
            self.soon.start()
        return False

    def sit(self, *_a) -> None:
        page, h = self.parentWidget(), self.sizeHint().height()
        if self.gap.height() != h:
            self.gap.setFixedHeight(h)
        y = self.gap.y()
        if self.area is not None:
            vp = self.area.viewport()
            y = min(y, page.mapFrom(vp, QPoint(0, vp.height())).y() - h)
        self.setGeometry(0, max(0, y), page.width(), h)
        self.raise_()


# ---------------------------------------------------------------- en el marco de VECTOR
class Desk(QObject):
    """La parte «Letra» del marco (`vector_frame.VectorDeck`): sus tareas, sus páginas del panel y lo que ocupa el lienzo. Se crea al entrar por primera vez."""
    TITLES = {"fform": "Forma", "ffrom": "Partir de", "fsave": "Guardar"}
    SHOWS = {"fpoints": "points", "fform": "points", "ffrom": "from", "ftry": "try", "fsave": "try"}
    PANEL = {"fpoints": "fform", "fform": "fform", "ffrom": "ffrom", "ftry": "fsave", "fsave": "fsave"}

    def __init__(self, deck):
        super().__init__(deck)
        self.deck, self.view = deck, deck.view
        self.lt = Letters(deck.view)
        self.stage = Stage(self.lt, deck.view.canvas)
        import font_save_ui as FV
        import font_start_ui as FS
        self.mixer, self.keeper, self.probe = FS.Mixer(self.lt), FV.Keeper(self.lt), FV.TryView(self.lt)
        self.stage.add("try", self.probe)
        self.stage.add("from", FS.MixView(self.mixer))
        self.now, self.back, self.tone = "fpoints", None, ""
        self.home = None                                                  # los textos que esperan esta letra, si se ha venido desde «Fuentes»
        self.keeper.saved.connect(self._saved)
        self.lt.changed.connect(self._changed)
        self.lt.asked.connect(lambda k: self.press({"points": "fpoints", "form": "fform", "from": "ffrom", "try": "ftry", "save": "fsave"}[k]))
        self.lt.said.connect(deck.view.st_msg.setText)
        self.pages: dict[str, QWidget] = {}

    # ---- el panel
    def build_pages(self, tone: str) -> None:
        """Las tres páginas, en el color del módulo; de noche a día se rehacen."""
        if tone == self.tone:
            return
        self.tone, d = tone, self.deck
        import font_save_ui as FV
        import font_start_ui as FS
        makers = {"fform": lambda: FormPage(self.lt, tone), "ffrom": lambda: FS.FromPage(self.mixer, tone),
                  "fsave": lambda: FV.SavePage(self.keeper, self.probe, tone)}
        for k, make in makers.items():
            old = d.pages.pop(k, None)
            if old is not None:
                old.hide()
                old.setParent(None)
                old.deleteLater()
            lay = d._scroll(k)
            self.pages[k] = make()
            lay.addWidget(self.pages[k])
            d.panel.box.addWidget(d.pages[k], 1)
            d.pages[k].setVisible(d.at == k)

    def enter(self) -> None:
        d, v = self.deck, self.view
        self.build_pages(d.fc.color(d.env))
        self.back = d.at if d.at not in self.TITLES else self.back
        d.task = ""
        v.canvas.set_tool("select")
        v.canvas.set_selection([])
        self.stage.setGeometry(v.canvas.rect())
        self.stage.show()
        self.stage.raise_()
        f = self.lt.f
        self.lt.only = bool(f) and f["open"] in f["hand"]
        self.lt.changed.emit()
        QTimer.singleShot(0, self, self._first)

    def _saved(self, family: str) -> None:
        """Guardada: si se vino a hacerla para un texto, se vuelve a él con ella puesta."""
        import font_list_ui as FLU
        ids, self.home = self.home, None
        if not FLU.go_home(self.view, family) and ids is not None:
            self.deck.choose("draw")
            FLU.put_on(self.view, family, ids)
            self.deck.open("fonts")

    def _first(self) -> None:
        if self.stage.isVisible() and self.deck.at not in self.TITLES:
            self.go("fpoints" if self.lt.f else "ffrom")

    def leave(self) -> None:
        self.lt.stop()
        self.home = None
        self.stage.hide()
        d = self.deck
        if d.at in self.TITLES:
            d.close()
            if self.back in d.pages:
                d.open(self.back)

    def ensure(self) -> None:
        if self.lt.f is None:
            self.lt.make(FM.new(name=self.lt.doc.get("name") or tr("Sin nombre")))

    def press(self, key: str) -> None:
        d = self.deck
        if key == "fmirror":
            self.ensure()
            d._pop(self.fill_mirror, d.bt["fmirror"])
            return
        if key != "ffrom":
            self.ensure()
        if key == self.now and d.at == self.PANEL[key]:                  # otra vez la misma: se recoge el panel
            d.close()
        else:
            self.go(key)

    def go(self, key: str) -> None:
        d = self.deck
        self.now = key
        if key == "ffrom":
            self.mixer.follow()
        self.stage.show_page(self.SHOWS[key])
        if self.PANEL[key] in d.pages:
            d.open(self.PANEL[key])
        (self.stage.canvas if self.stage.canvas.isVisible() else self.stage).setFocus()

    def fill_mirror(self, m: QMenu) -> None:
        f, lt = self.lt.f, self.lt
        m.addAction(tr("La {c} en espejo").format(c=quote(f["open"])), lambda: lt.step(tr("Letra en espejo"), lambda f: FM.flipped(f, lt.glyphs, f["open"])))
        a = m.addAction(tr("La d, la p y la q salen de la b"), lambda: lt.step(tr("b → d, p, q"), lambda f: {**f, "mirror": not f.get("mirror")}))
        a.setCheckable(True)
        a.setChecked(bool(f.get("mirror")))
        a.setEnabled({"b", "d", "p", "q"} <= set(lt.chars()))

    def is_on(self, key: str) -> bool:
        return key == self.now

    def _changed(self) -> None:
        if self.stage.isVisible():
            if self.lt.f is None and self.now != "ffrom":                # se ha deshecho hasta antes de empezarla
                self.go("ffrom")
            self.deck.soon.start()

    def drop(self) -> None:
        self.lt.stop()
        self.mixer.stop()
        self.keeper.turns.stop()
        c = self.view.canvas
        c.removeEventFilter(self.stage)
        c.docChanged.disconnect(self.stage._doc)
        self.stage.hide()
        self.stage.setParent(None)
        self.stage.deleteLater()
        for k in self.TITLES:
            self.deck.pages.pop(k, None)
