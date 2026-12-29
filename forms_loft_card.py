"""La transición entre formas en la ventana de FORMS (lámina «Órdenes 3D» 6, D-398): las formas en orden, cómo se pasa de una a otra y los puntos blancos, que si no se
miran retuercen la pieza. Lo que se puede y lo que no lo dice `forms.occt_loft`."""
from __future__ import annotations

import copy
import json
import math

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget

import forms_sweep_card as SW
import settings_link as SL
import render_icons as RI
import theme as T
from forms import doc as D
from forms import way as W
from textos import claro

tr = SL.tr
TOOL = "loft"
TITLE = "Transición entre formas"
TWIST = 10.0                                                   # grados entre dos puntos seguidos desde los que se dice (como `occt_loft`)


def fresh(op: str = "add") -> dict:
    return {"sections": [], "ruled": False, "op": op, "body": "", "ask": True, "edit": ""}


def of(f: dict) -> dict:
    """La tarjeta de una ya hecha."""
    return {**fresh(f.get("op", "new")), "sections": copy.deepcopy(f["sections"]), "ruled": bool(f.get("ruled")), "body": f.get("body", ""), "ask": False, "edit": f["id"]}


def full(m: dict) -> bool:
    return len(m["sections"]) > 1


def data(m: dict) -> dict:
    """La operación `loft` de la receta."""
    return {"op": m["op"], "ruled": m["ruled"], "sections": [{k: v for k, v in x.items() if v not in (None, 0, 0.0)} for x in m["sections"]],
            **({"body": m["body"]} if m["body"] and m["op"] != "new" else {})}


def _put(p: dict, m: dict) -> str:
    if not m["edit"]:
        return D.add(p, TOOL, **data(m))
    f = D.get(p, m["edit"])
    f.pop("body", None)
    f.update(data(m))
    return m["edit"]


def turn_of(x: dict) -> float:
    return x["turn"] if isinstance(x.get("turn"), (int, float)) else 0.0


def twisted(m: dict) -> bool:
    got = [turn_of(x) for x in m["sections"]]
    return any(abs(math.remainder(b - a, 360)) > TWIST for a, b in zip(got, got[1:]))


def straight(m: dict) -> dict:
    """Todos los puntos, cada uno enfrente del anterior."""
    return {**m, "sections": [{k: v for k, v in x.items() if k != "turn"} for x in m["sections"]]}


def moved(m: dict, order: list[int]) -> dict:
    return {**m, "sections": [m["sections"][i] for i in order]}


def without(m: dict, i: int) -> dict:
    left = [x for k, x in enumerate(m["sections"]) if k != i]
    return {**m, "sections": left, "ask": len(left) < 2}


# ------------------------------------------------------------------ el contorno, recorrido
class Rim:
    """El borde de una forma: por dónde va cada parte de su largo."""

    def __init__(self, ring3: np.ndarray, way: int):
        self.q, self.way = np.array(ring3, float), way         # cerrado: el último es el primero; `way` = −1 si la transición lo recorre al revés
        self.far = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(self.q, axis=0), axis=1))])

    def at(self, s: float) -> np.ndarray:
        s = s % self.far[-1]
        return np.array([np.interp(s, self.far, self.q[:, k]) for k in range(3)])

    def near(self, p) -> float:
        """El largo recorrido hasta el sitio del borde más cercano a `p`."""
        a, u = self.q[:-1], np.diff(self.q, axis=0)
        t = np.clip(((np.array(p, float) - a) * u).sum(1) / np.maximum((u * u).sum(1), 1e-18), 0, 1)
        k = int(np.argmin(np.linalg.norm(a + u * t[:, None] - p, axis=1)))
        return float(self.far[k] + t[k] * (self.far[k + 1] - self.far[k]))

    def shifted(self, p, deg: float) -> np.ndarray:
        """El punto que está `deg` más allá de `p` (360 = la vuelta entera)."""
        return self.at(self.near(p) + self.way * deg / 360 * self.far[-1])

    def degrees(self, p, q) -> float:
        """Lo que hay de `p` a `q`, por el lado corto."""
        return math.remainder(self.way * (self.near(q) - self.near(p)) / self.far[-1] * 360, 360)

    def corners(self) -> list[np.ndarray]:
        u = np.diff(self.q, axis=0)
        u = u / np.maximum(np.linalg.norm(u, axis=1), 1e-12)[:, None]
        return [self.q[i] for i in range(len(u)) if float(u[i - 1] @ u[i]) < math.cos(math.radians(20))]


# ------------------------------------------------------------------ lo que se ve
class Scene:
    """Las formas de la tarjeta, cada una en su sitio y con su nombre."""

    def __init__(self, v, m: dict, starts: list | None = None):
        sk, part = v._sketches(), v.part
        self.m, self.rows, self.dots = m, [], []
        for x in m["sections"]:
            row = {"say": "Falta", "ring": None, "at": None, "n": None, "frame": None, "pic": None}
            s = sk.get(x["sketch"])
            if s:
                fr = row["frame"] = s["frame"]
                row["n"] = np.array(fr["n"], float)
                reg = next((r for r in s["regions"] if not x.get("pick") or set(x["pick"]) <= set(r["ids"])), None)
                if reg:
                    ring = reg["rings"][0]
                    row["say"] = " ".join(W.shape_name(D.get(part, x["sketch"])["sketch"], ring, set(reg["pick"])))
                    row["ring"], row["at"] = W.world(fr, [*ring, ring[0]]), W.world(fr, [_middle(ring)])[0]
                elif len(s["points"]) == 1 and not s["lines"]:
                    row.update(say="Un punto", at=W.world(fr, s["points"])[0])
            self.rows.append(row)
        self.whole = all(r["at"] is not None for r in self.rows)
        self.high = self._heights()
        for i, r in enumerate(self.rows):
            r["where"] = self._where(i)
        if starts and self.whole and len(starts) == len(self.rows):
            for i, (r, p) in enumerate(zip(self.rows, starts)):
                if p is not None and r["ring"] is not None:
                    self.dots.append((i, None, np.array(p, float)))

    def _heights(self) -> list[float] | None:
        """A cuánto está cada una de la primera, si todas miran igual."""
        if not self.rows or not self.whole:
            return None
        n = self.rows[0]["n"]
        if any(abs(abs(float(n @ r["n"])) - 1) > 1e-9 for r in self.rows):
            return None
        return [float((r["at"] - self.rows[0]["at"]) @ n) for r in self.rows]

    def _where(self, i: int) -> str:
        r, first = self.rows[i], self.rows[0]
        if r["at"] is None:
            return "su croquis ya no está"
        if i == 0:
            if self.high is None or abs(first["n"][2]) < 1 - 1e-9 or len(self.high) < 2:
                return "la primera"
            return "abajo" if self.high[1] * first["n"][2] > 0 else "arriba"
        far = abs(self.high[i]) if self.high else math.dist(r["at"], first["at"]) if first["at"] is not None else 0.0
        return f"a {W.mm(round(far, 2))} mm"

    def in_order(self) -> bool:
        h = self.high
        return h is None or all(b - a > 1e-6 for a, b in zip(h, h[1:])) or all(a - b > 1e-6 for a, b in zip(h, h[1:]))

    def sorted(self) -> list[int]:
        """El orden de menos a más altura (o al revés, si es lo que más se parece a lo que hay)."""
        up = sorted(range(len(self.rows)), key=lambda i: self.high[i])
        return up if up.index(0) <= up.index(len(up) - 1) else up[::-1]

    def rim(self, i: int) -> Rim:
        a, b = (self.rows[i], self.rows[i + 1]) if i + 1 < len(self.rows) else (self.rows[i - 1], self.rows[i])
        return Rim(self.rows[i]["ring"], 1 if float((b["at"] - a["at"]) @ self.rows[i]["n"]) >= 0 else -1)


def _middle(ring: list) -> np.ndarray:
    q = np.array(ring, float)
    a, b = q, np.roll(q, -1, axis=0)
    w = a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1]
    return ((a + b) * w[:, None]).sum(0) / (3 * w.sum()) if abs(w.sum()) > 1e-12 else q.mean(0)


class Layer(SW.Layer):
    """Las formas sobre el lienzo, unidas por sus puntos blancos, que se arrastran por el borde."""

    def touch(self, x: float, y: float) -> dict | None:
        if not self.sc.m["ask"]:
            return None
        ln, reg = self._line_at(x, y), self.c.region_at(x, y)
        if not reg and ln and len(self.c.sketches[ln]["regions"]) == 1:
            reg = {"sketch": ln, "region": self.c.sketches[ln]["regions"][0]}
        return {"kind": "shape", "sketch": reg["sketch"], "pick": self.c._pick_of(reg)} if reg else self._point_at(x, y)

    def _point_at(self, x, y) -> dict | None:
        from forms_canvas import GZ, UP
        got = self._on(x, y)
        for fid, s in self.c.sketches.items() if got else ():
            if s["free"] and not s["lines"] and len(s["points"]) == 1:
                q, ok = GZ.project(got[0], got[1], got[2], UP @ W.world(s["frame"], s["points"])[0])
                if ok[0] and float(np.linalg.norm(q[0] - got[3])) < 13:
                    return {"kind": "shape", "sketch": fid, "pick": None}
        return None

    def move(self, x, y, free: bool = False) -> None:
        from forms import gestures as G
        i, ray = self.c.layout3d.at(x, y, self.c.width(), self.c.height()), self.c._part_ray(x, y)
        k = self.held[0]
        fr = self.sc.rows[k]["frame"]
        q = G.on_plane(fr, *ray) if ray else None
        if q is None or i is None:
            return
        self.now = self.turned(k, W.world(fr, [q])[0], 0.0 if free or not self.c.magnet else 9 * self.c._scale(i, self.held[2]))
        self.c.update()

    def turned(self, k: int, to, pull: float) -> tuple[float, np.ndarray]:
        """(los grados, el sitio) al llevar el punto `k` hacia `to`; a menos de `pull` mm se pega a las esquinas y a su sitio recto."""
        rim, was = self.sc.rim(k), turn_of(self.sc.m["sections"][k])
        base = rim.shifted(self.held[2], -was)
        spot = rim.at(rim.near(to))
        if pull:
            stuck = next((c for c in (base, *rim.corners()) if math.dist(c, spot) < pull), None)
            deg = rim.degrees(base, stuck) if stuck is not None else round(rim.degrees(base, spot))
        else:
            deg = rim.degrees(base, spot)
        deg = 0.0 if abs(deg) < 1e-6 else round(deg, 4)
        return deg, rim.shifted(base, deg)

    def release(self) -> None:
        held, now, self.held, self.now = self.held, self.now, None, None
        if held and now:
            self.v.turn_loft(held[0], now[0])

    def over(self, p, cam, w, h, line, dot) -> None:
        sc, c = self.sc, self.c
        for i, r in enumerate(sc.rows):
            if r["ring"] is not None:
                line(r["ring"], T.TECH, 2.0, Qt.DashLine)
        at = {k: self.now[1] if self.now and k == self.held[0] else q for k, _x, q in sc.dots}
        for a, b in zip(sorted(at), sorted(at)[1:]):
            if b == a + 1:
                line(np.array([at[a], at[b]]), RI.STRONG, 1.6, Qt.DashLine)
        for i, r in enumerate(sc.rows):
            if r["at"] is not None:
                q = r["ring"] if r["ring"] is not None else np.array([r["at"]])
                c._tag(p, cam, w, h, q[int(np.argmax(q @ self._right(cam)))], f"{i + 1} · {r['say']} · {r['where']}", T.TECH)
        for q in at.values():
            self._dot(p, cam, w, h, q)
        if self.now:
            c._tag(p, cam, w, h, self.now[1], "Recto" if abs(self.now[0]) < 1e-6 else f"{self.now[0]:.0f}°")
        if self.bad and self.bad.get("where"):
            self._ring(p, cam, w, h, self.bad["where"], 20.0)
        hov = c._hover.get("way")
        if hov:
            self._show_hover({**hov, "kind": "path"}, line)


# ------------------------------------------------------------------ la tarjeta
def _vase(kind: str, w: int = 132, h: int = 76) -> QPixmap:
    """El dibujo de cada manera de pasar: suave, recta o retorcida."""
    pm = QPixmap(w * 2, h * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(QColor(T.SURFACE_3))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c, top, mid, low = w / 2, 10.0, h * 0.46, h - 10.0
    big, thin, wide = h * 0.26, h * 0.15, h * 0.36

    def side(path: QPainterPath, s: int, down: bool) -> None:
        b = (c + s * wide, low) if down else (c + s * big, top)
        if kind == "straight":
            path.lineTo(c + s * thin, mid)
            path.lineTo(*b)
        elif kind == "smooth":
            path.cubicTo(QPointF(c + s * thin * 0.7, mid), QPointF(c + s * thin * 0.7, mid), QPointF(*b))
        else:
            path.cubicTo(QPointF(c + s * thin * 0.7 + 7, mid + 4), QPointF(c + s * thin * 0.7 - 9, mid), QPointF(*b))
    path = QPainterPath(QPointF(c + big, top))
    side(path, 1, True)
    path.lineTo(c + wide * 0.25, low + 6)
    path.lineTo(c - wide, low)
    side(path, -1, False)
    path.closeSubpath()
    g = QLinearGradient(c - wide, 0, c + wide, 0)
    g.setColorAt(0, QColor(T.MUTED))
    g.setColorAt(0.45, QColor(T.TEXT_STRONG))
    g.setColorAt(1, QColor(T.MUTED))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawPath(path)
    p.setPen(QPen(QColor(T.FAINT), 1.2))
    if kind == "straight":
        p.drawLine(QPointF(c - thin, mid), QPointF(c + thin, mid))
    elif kind == "twisted":
        for k in (-0.5, 0.1, 0.6):
            q = QPainterPath(QPointF(c + k * big, top + 3))
            q.cubicTo(QPointF(c + k * thin - 6, mid), QPointF(c + k * thin + 9, mid + 6), QPointF(c + k * wide + 9, low + 1))
            p.drawPath(q)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(T.TEXT_STRONG))
    p.drawEllipse(QPointF(c, top), big, 4.5)
    p.end()
    return pm


class _Line(QStyledItemDelegate):
    """Una forma de la lista: el asa, su número, cómo es y a qué altura."""
    CROSS = 24

    def paint(self, p, o, i) -> None:
        n, say, where = i.data(Qt.UserRole + 1)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(o.rect).adjusted(0.5, 1.5, -0.5, -1.5)
        if o.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            p.setPen(QPen(QColor(T.EDGE if o.state & QStyle.State_Selected else T.LINE), 1))
            p.setBrush(QColor(T.SURFACE_2))
            p.drawRoundedRect(r, 8, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.FAINT))
        for a in range(2):
            for b in range(3):
                p.drawEllipse(QPointF(r.left() + 7 + 4.5 * a, r.center().y() - 4.5 + 4.5 * b), 1.2, 1.2)
        box = QRect(int(r.left()) + 20, o.rect.top(), int(r.width()) - 20 - self.CROSS, o.rect.height())
        f = p.font()
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(T.TECH))
        p.drawText(box, Qt.AlignVCenter, str(n))
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(T.MUTED))
        p.drawText(box, Qt.AlignVCenter | Qt.AlignRight, where)
        wide = box.width() - 18 - p.fontMetrics().horizontalAdvance(where) - 8
        p.setPen(QColor(T.TEXT))
        p.drawText(box.adjusted(18, 0, 0, 0), Qt.AlignVCenter, p.fontMetrics().elidedText(say, Qt.ElideRight, wide))
        p.setPen(QPen(QColor(T.FAINT), 1.4))
        c = QPointF(r.right() - self.CROSS / 2, r.center().y())
        p.drawLine(c + QPointF(-3.5, -3.5), c + QPointF(3.5, 3.5))
        p.drawLine(c + QPointF(-3.5, 3.5), c + QPointF(3.5, -3.5))
        p.restore()


class Order(QListWidget):
    """Las formas en orden: se arrastran (o Alt+↑ y Alt+↓) y se quitan con × o Supr."""
    ordered, dropped = Signal(list), Signal(int)

    def __init__(self, rows: list[dict]):
        super().__init__()
        self.setObjectName("loList")
        self.setStyleSheet("QListWidget#loList { background: transparent; border: 0; }")
        self.setItemDelegate(_Line(self))
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setMouseTracking(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setAccessibleName(tr("Las formas, en orden"))
        self.setToolTip(tr("Arrastra una para cambiar el orden. × la quita de la transición; su croquis se queda"))
        for i, r in enumerate(rows):
            it = QListWidgetItem()
            it.setData(Qt.UserRole, i)
            it.setData(Qt.UserRole + 1, (i + 1, tr(r["say"]), tr(r["where"])))
            it.setData(Qt.AccessibleTextRole, f"{i + 1}, {tr(r['say'])}, {tr(r['where'])}")
            it.setSizeHint(QSize(100, 32))
            self.addItem(it)
        self.setFixedHeight(32 * max(1, len(rows)) + 2)
        self.model().rowsMoved.connect(lambda *_: QTimer.singleShot(0, self, self._tell))

    def _tell(self) -> None:
        got = [self.item(i).data(Qt.UserRole) for i in range(self.count())]
        if got != sorted(got):
            self.ordered.emit(got)

    def mouseReleaseEvent(self, e) -> None:
        it = self.itemAt(e.position().toPoint())
        super().mouseReleaseEvent(e)
        if it and e.button() == Qt.LeftButton and e.position().x() > self.viewport().width() - _Line.CROSS:
            i = it.data(Qt.UserRole)
            QTimer.singleShot(0, self, lambda: self.dropped.emit(i))

    def keyPressEvent(self, e) -> None:
        i = self.currentRow()
        if i >= 0 and e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            return self.dropped.emit(i)
        by = {Qt.Key_Up: -1, Qt.Key_Down: 1}.get(e.key()) if e.modifiers() & Qt.AltModifier else None
        if by and 0 <= i + by < self.count():
            got = list(range(self.count()))
            got[i], got[i + by] = got[i + by], got[i]
            return self.ordered.emit(got)
        super().keyPressEvent(e)


def options(ui, m: dict, sc: Scene, use, bodies: list[str], add) -> None:
    """Lo que vale igual para la que se va a hacer y para una del árbol."""
    from forms_canvas import MARK as ACCENT
    from forms_hole_card import _combo, _seg
    from forms_panels import button, label
    lay = ui.p_lay
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(label("LAS FORMAS, EN ORDEN", "fmLbl"), 1)
    if full(m):
        h.addWidget(label("arrastra para cambiar", wrap=False))
    lay.addWidget(row)
    if m["sections"]:
        got = ui.card["Formas"] = Order(sc.rows)
        got.ordered.connect(lambda o: use(moved(m, o)))
        got.dropped.connect(lambda i: use(without(m, i)) if len(m["sections"]) > 2 or ui.v.tool == TOOL else ui.say(tr("Hacen falta al menos dos formas")))
        lay.addWidget(got)
    if m["ask"]:
        lay.addWidget(label("Toca otra forma en el lienzo." if m["sections"] else "Toca las formas en el lienzo, una detrás de otra.", "fmTitle"))
        lay.addWidget(label("Cada una es un croquis cerrado a su altura: en un plano auxiliar o en otra cara."))
        ui.card["Plano"] = button("Poner un plano a otra altura…", lambda: ui.v.set_tool("helper"))
        lay.addWidget(ui.card["Plano"])
    else:
        ui.card["Añadir"] = button("Añadir otra forma…", add)
        lay.addWidget(ui.card["Añadir"])
    if not full(m):
        return
    lay.addWidget(label("CÓMO PASA DE UNA A OTRA", "fmLbl"))
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 0, 0, 0)
    for k, t, pic, tip in ((False, "Suave", "smooth", "Una sola curva que pasa por todas"), (True, "Recta", "straight", "Con caras rectas de una a la siguiente")):
        on = m["ruled"] == k
        b = QPushButton()
        b.setObjectName("swPick")
        b.setCheckable(True)
        b.setChecked(on)
        b.setCursor(Qt.PointingHandCursor)
        b.setAccessibleName(tr(t))
        b.setToolTip(tr(tip))
        b.setFixedHeight(106)
        b.setStyleSheet(f"QPushButton#swPick {{ background: {T.SURFACE_2}; border: {2 if on else 1}px solid {ACCENT if on else T.LINE}; border-radius: 10px; padding: 0; min-height: 102px; }}")
        v = QVBoxLayout(b)
        v.setContentsMargins(3, 3, 3, 5)
        img, name = QLabel(), label(t, "fmTitle" if on else "fmBody", False)
        img.setPixmap(_vase(pic))
        for w in (img, name):
            w.setAlignment(Qt.AlignCenter)
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            v.addWidget(w)
        b.clicked.connect(lambda _=0, k=k: use({**m, "ruled": k}))
        ui.card["Paso:" + pic] = b
        h.addWidget(b, 1)
    lay.addWidget(row)
    if bodies:
        lay.addWidget(label("CON LA PIEZA", "fmLbl"))
        _seg(ui, SW.WITH, m["op"], lambda k: use({**m, "op": k}), "Con la pieza")
        if len(bodies) > 1 and m["op"] != "new":
            _combo(ui, "En el cuerpo", [("", "El que toque"), *((k, ui.v.op_name(k)) for k in bodies)], m["body"], lambda k: use({**m, "body": k}))
    if twisted(m):
        lay.addWidget(label("SI SE RETUERCE", "fmLbl"))
        SW._note(ui, "warn", "Los puntos no se miran", "Gira uno de los blancos hasta que la línea quede recta. Si la quieres retorcida, déjalo así." if ui.v.tool == TOOL else
                 "Por eso sale retorcida.", [("Enderezar solo", "Pone cada punto enfrente del anterior", lambda: use(straight(m)))])


def fill(ui, m: dict) -> None:
    """La que se va a hacer, o una a la que se le cambian las formas."""
    from forms_panels import button, label
    v, lay, sc = ui.v, ui.p_lay, ui.v.lft_scene or Scene(ui.v, m)
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    use = lambda new: None if ui.hole_look else v.use_loft(new)  # noqa: E731
    options(ui, m, sc, use, v.loft_bodies(), lambda: use({**m, "ask": True}))
    bad = v.loft_bad()
    if bad:
        lay.addWidget(label("ANTES DE HACERLA", "fmLbl"))
        SW._note(ui, "bad", "Así no sale", bad["message"], v.loft_fixes(sc))
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 6, 0, 0)
    h.addWidget(button("Cancelar", lambda: v.set_tool("select"), "Esc"), 1)
    ui.loft_go = button("Cambiar la transición" if m["edit"] else "Hacer la transición", v.apply, "Intro", True)
    ui.loft_go.setEnabled(bool(full(m) and v.trial and v.trial["asked"] == m and not bad))
    h.addWidget(ui.loft_go, 2)
    lay.addWidget(row)


def props(ui, f: dict) -> None:
    """La de una del árbol: cada cambio, un paso."""
    v, m = ui.v, of(f)
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None

    def use(new):
        if not ui.hole_look:
            v.change("Cambiar la transición", lambda p: _put(p, new) and None)

    options(ui, m, Scene(v, m), use, D.alive(v.part, f["id"]), lambda: v.redo_loft(f["id"], True))
    from forms_panels import button
    ui.card["Cambiar"] = button("Verla con sus puntos…", lambda: v.redo_loft(f["id"]), "Para girarlos en el lienzo")
    ui.p_lay.addWidget(ui.card["Cambiar"])


# ------------------------------------------------------------------ en la ventana
class LoftMixin:
    """Lo de la transición en `forms_view.FormsView`."""
    lft: dict = fresh()
    lft_scene: Scene | None = None
    lft_seen: tuple | None = None                              # (de qué formas, dónde empezaba cada una, con qué giros): para enseñar los puntos aunque ahora no salga

    def loft_bodies(self) -> list[str]:
        return D.alive(self.part, self.lft["edit"]) if self.lft["edit"] else D.alive(self.part)

    def begin_loft(self, fid: str = "", ask: bool = False) -> None:
        """Con la herramienta en la mano. Si hay dos croquis cerrados o más sin usar, cada uno a su altura, ya van puestos."""
        self.sel, self.trial, self.lft_seen = "", None, None
        if fid:
            self.lft = {**of(D.get(self.part, fid)), "ask": ask}
        else:
            m = fresh("add" if D.alive(self.part) else "new")
            free = [k for k, s in self._sketches().items() if s["free"] and len(s["regions"]) == 1 and not s.get("aux")]
            if len(free) > 1:
                got = {**m, "sections": [{"sketch": k, "pick": None} for k in free], "ask": False}
                sc = Scene(self, got)
                if sc.high and len({round(x, 6) for x in sc.high}) == len(free):
                    m = moved(got, sorted(range(len(free)), key=lambda i: sc.high[i] * (1 if sc.rows[0]["n"][2] >= 0 else -1)))
            self.lft = m
        self._show()
        self.preview()

    def redo_loft(self, fid: str, ask: bool = False) -> None:
        self.set_tool(TOOL)
        self.begin_loft(fid, ask)

    def tap_loft(self, d: dict | None) -> None:
        m = self.lft
        if not m["ask"]:
            raise ValueError("Pulsa «Añadir otra forma…», o arrastra un punto blanco")
        if d is None:
            raise ValueError("Toca una forma cerrada: un círculo, un rectángulo…")
        x = {"sketch": d["sketch"], "pick": d["pick"]}
        if any(y["sketch"] == x["sketch"] for y in m["sections"]):
            raise ValueError("Esa forma ya está puesta. Cada una va en su croquis, a su altura")
        new = {**m, "sections": [*m["sections"], x]}
        if len(new["sections"]) > 2 and Scene(self, m).in_order():       # si iban en orden, entra en su sitio
            sc = Scene(self, new)
            if sc.high and not sc.in_order():
                new = moved(new, sc.sorted())
        self.use_loft({**new, "ask": len(new["sections"]) < 2})

    def use_loft(self, m: dict) -> None:
        self.lft, self.trial = m, None
        self.preview()

    def turn_loft(self, i: int, deg: float) -> None:
        """Un punto blanco soltado en otro sitio de su borde."""
        x = copy.deepcopy(self.lft["sections"])
        x[i]["turn"] = deg
        self.use_loft({**self.lft, "sections": x})

    def loft_bad(self) -> dict | None:
        t = self.trial if self.trial and self.trial.get("asked") == self.lft else None
        return next((f for f in t["failed"] if f["feature"] == t["trial"]), None) if t else None

    def loft_fixes(self, sc: Scene) -> list[tuple]:
        out = []
        if sc.high and not sc.in_order() and len({round(x, 6) for x in sc.high}) == len(sc.high):
            out.append(("Ponerlas en orden", "De la más baja a la más alta", lambda: self.use_loft(moved(self.lft, sc.sorted()))))
        elif twisted(self.lft):
            out.append(("Enderezar solo", "Pone cada punto enfrente del anterior", lambda: self.use_loft(straight(self.lft))))
        return out

    def _loft_starts(self) -> list | None:
        """Dónde empieza cada forma: lo que dijo el motor o, mientras no salga, lo último que dijo, girado."""
        m, t = self.lft, self.trial
        key = json.dumps([{k: v for k, v in x.items() if k != "turn"} for x in m["sections"]], sort_keys=True)
        got = (t.get("starts") or {}).get(t["trial"]) if t and t.get("asked") == m else None
        if got:
            self.lft_seen = (key, self.s.doc, got, [turn_of(x) for x in m["sections"]])
            return got
        if not self.lft_seen or self.lft_seen[0] != key or self.lft_seen[1] is not self.s.doc:
            return None
        sc = Scene(self, m)
        return [p and list(sc.rim(i).shifted(p, turn_of(x) - was)) for i, (p, x, was) in enumerate(zip(self.lft_seen[2], m["sections"], self.lft_seen[3]))]

    def show_loft(self) -> None:
        if self.tool != TOOL:
            self.lft_scene = None
            return
        self.lft_scene = Scene(self, self.lft, self._loft_starts())
        self.v.stamp = Layer(self.v, self, self.lft_scene, self.loft_bad())

    def _try_loft(self) -> None:
        if self.busy:
            QTimer.singleShot(100, self, self.preview)
            return
        m = self.lft
        if not full(m):
            self.trial = None
            return self._show()
        if self.trial and self.trial["asked"] == m:
            return self.changed.emit()

        def end(r, err):
            if self.tool != TOOL:
                return
            if self.lft != m:
                return self.preview()
            if r:
                self.trial = {**r, "asked": m, "doc": self.s.doc}
            self._show()
            if err:
                self.ui.say(claro(err))
        self.work(lambda: self.s.trial(lambda p: _put(p, m)), end)

    def make_loft(self) -> None:
        m, bad = self.lft, self.loft_bad()
        if not full(m):
            raise ValueError("Toca antes al menos dos formas")
        if bad:
            raise ValueError(bad["message"])
        if self.trial is None or self.trial["asked"] != m:
            raise ValueError("Espera un momento: aún está calculando")

        def done():
            fid = self.sel
            self.set_tool("select")
            self.select(fid)
        self.change("Cambiar la transición" if m["edit"] else "Transición", lambda p: _put(p, m), then=done)
