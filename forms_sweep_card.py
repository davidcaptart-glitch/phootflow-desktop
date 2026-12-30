"""El barrido en la ventana de FORMS (lámina «Órdenes 3D» 4 y 5, D-398): tocar la forma y el recorrido, mover sus puntos, ver lo que saldría y arreglar de un clic lo que no
cabe. Lo que se puede y lo que no lo dicen `forms.sweep` y `forms.occt_sweep`; por dónde pasa, `forms.way`."""
from __future__ import annotations

import copy
import math

import numpy as np
from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider, QVBoxLayout, QWidget

import settings_link as SL
import render_icons as RI
import theme as T
from forms import doc as D
from forms import draft as DR
from forms import params as PA
from forms import solve as SO
from forms import sweep as SP
from forms import way as W
from textos import claro

tr = SL.tr
TOOL = "sweep"
NEAR = 9.0                                                     # px
ENDS = (("same", "Igual", "La forma mide lo mismo de principio a fin"), ("thin", "Más fina", "Va adelgazando hasta el final"), ("thick", "Más gruesa", "Va engordando hasta el final"))
WITH = (("add", "Se une", "Pasa a ser parte de la pieza"), ("cut", "Corta", "Quita de la pieza lo que ocupa"), ("new", "Aparte", "Queda como otro cuerpo"))
PLANES = {"XY": "En el suelo", "XZ": "En el plano de frente", "YZ": "En el plano de lado"}
CROSS = ("curve", "cross")
WAYS = ("sweep", "loft", "split", "gear", "fit", "bend", "fold", "thread")                              # las herramientas que tocan croquis en el lienzo por su capa (`Layer.touch`)


def fresh(op: str = "add") -> dict:
    return {"profile": None, "path": None, "ask": "shape", "end": 1.0, "twist": 0.0, "op": op, "corner": "round", "bend": None, "body": "", "carry": False, "edit": ""}


def of(f: dict) -> dict:
    """La tarjeta de uno ya hecho."""
    path = {"edges": copy.deepcopy(f["edges"])} if f.get("edges") else {"sketch": f["sketch"]} if f.get("sketch") else None
    return {**fresh(f.get("op", "new")), "profile": copy.deepcopy(f["profile"]), "path": path, "ask": "", "end": f.get("end", 1.0), "twist": f.get("twist", 0.0),
            "corner": f.get("corner", "round"), "bend": f.get("bend"), "body": f.get("body", ""), "carry": bool(f.get("carry")), "edit": f["id"]}


def full(m: dict) -> bool:
    return bool(m["profile"] and m["path"])


def data(m: dict) -> dict:
    """La operación `sweep` de la receta."""
    p = m["path"]
    return {"op": m["op"], "profile": {k: v for k, v in m["profile"].items() if v is not None}, "corner": m["corner"], "end": m["end"], "twist": m["twist"],
            **({"edges": copy.deepcopy(p["edges"])} if "edges" in p else {"sketch": p["sketch"]}), **({"bend": m["bend"]} if m["bend"] is not None and m["corner"] == "round" else {}),
            **({"carry": True} if m["carry"] else {}), **({"body": m["body"]} if m["body"] and m["op"] != "new" else {})}


def tap(m: dict, d: dict | None) -> dict:
    """La tarjeta con lo que se acaba de tocar. `ValueError` con lo que hacía falta."""
    m = copy.deepcopy(m)
    p = m["path"]
    more = d and d["kind"] == "edge" and p and "edges" in p and m["ask"] != "shape"      # una arista más, o una menos
    if not m["ask"] and not more:
        raise ValueError("Pulsa «Cambiar» para elegir otra forma u otro recorrido")
    if d is None:
        raise ValueError("Toca una forma cerrada: un círculo, un rectángulo…" if m["ask"] == "shape" else "Toca un croquis de líneas o una arista de la pieza")
    if d["kind"] == "shape" and m["ask"] == "shape":
        if p and p.get("sketch") == d["sketch"]:
            raise ValueError("La forma y el recorrido van en croquis distintos")
        m["profile"] = {"sketch": d["sketch"], "pick": d["pick"]}
    elif d["kind"] in ("shape", "path"):
        if (m["profile"] or {}).get("sketch") == d["sketch"]:
            raise ValueError("La forma y el recorrido van en croquis distintos")
        m.update(path={"sketch": d["sketch"]}, corner="round", bend=None)
    elif more:
        left = [r for r in p["edges"] if r != d["ref"]]
        p["edges"] = left if len(left) < len(p["edges"]) else [*left, d["ref"]]
        m["path"] = p if p["edges"] else None
    else:
        m.update(path={"edges": [d["ref"]]}, corner="sharp", bend=None)
    m["ask"] = "shape" if m["profile"] is None else "path" if m["path"] is None else ""
    return m


def round_up(v: float) -> float:
    """El medio milímetro siguiente (6,5 → 7)."""
    return math.floor(v * 2 + 1e-9) / 2 + 0.5


# ------------------------------------------------------------------ lo que se ve
class Scene:
    """La forma y el recorrido de la tarjeta, en su sitio: lo que hace falta para pintarlos y para decir cómo se llaman."""

    def __init__(self, v, m: dict):
        self.m, self.along, self.lines, self.dots = m, None, [], []
        self.shape = self.shape_say = self.path_say = self.path_at = ""
        self.corners, self.closed, self.gap, self.legs, self.sk = False, False, None, [], None
        sk, part = v._sketches(), v.part
        try:
            vals = D.values(part, v.s.doc["params"])
        except PA.ParamError:
            vals = {}
        pf, p, ring = m["profile"], m["path"], None
        if pf and pf["sketch"] in sk:
            regs = sk[pf["sketch"]]["regions"]
            reg = next((r for r in regs if not pf.get("pick") or set(pf["pick"]) <= set(r["ids"])), None)
            if reg:
                ring, self.home = reg["rings"][0], sk[pf["sketch"]]["frame"]
                self.shape, self.shape_say = W.shape_name(D.get(part, pf["sketch"])["sketch"], ring, set(reg["pick"]))
                on = D.get(part, pf["sketch"]).get("plane") or "XY"
                self.shape_at = PLANES.get(on) if isinstance(on, str) else "En una cara de la pieza"
                if isinstance(on, dict) and "helper" in on:
                    self.shape_at = "En el plano de frente al recorrido" if D.get(part, on["helper"]).get("how") == "front" else "En un plano auxiliar"
                self.ring3 = W.world(self.home, [*ring, ring[0]])
        P = N = None
        if p and "sketch" in p and p["sketch"] in sk:
            f = D.get(part, p["sketch"])
            s, fr = sk[p["sketch"]], sk[p["sketch"]]["frame"]
            self.path_say, self.path_at, self.frame = v.op_name(f["id"]), W.path_name(f["sketch"]), fr
            self.lines = [W.world(fr, ln) for ln, cons in s["lines"] if not cons]
            try:
                solved = SO.solve(f["sketch"], vals)[0]
            except ValueError:
                solved = f["sketch"]
            self.sk = solved
            self.dots = [(k, q, W.world(fr, [q])[0]) for k, q in W.handles(solved)] if len(W.drawn(solved)) <= 60 else []
            self.gap = W.gap(solved)
            from forms import tube as TU
            try:
                legs, self.closed = TU.way_of({}, vals, solved)
                self.corners = any(a["kind"] == b["kind"] == "line" and float(np.dot(TU._way(a, "b"), TU._way(b, "a"))) < 1 - 1e-9
                                   for a, b in zip(legs, legs[1:] + legs[:1] * self.closed))
                if ring is not None:
                    self.legs = SP.resolve({**data(m), "profile": pf}, vals, solved)["path"]
                    P, N, self.who = W.spots(self.legs, fr)
            except ValueError:                                 # el motor dirá qué le pasa
                pass
        elif p and "edges" in p:
            n = len(p["edges"])
            self.path_say, self.path_at = ("Una arista" if n == 1 else f"{n} aristas"), "De la pieza: si cambia, el barrido la sigue"
            have = {i: ln for i, (e, ln) in enumerate(zip(v.v.shown.edges, v.v.shown.lines)) if e.get("ref") in p["edges"]} if v.v.shown else {}
            self.lines = [np.array(ln, float) for ln in have.values()]
            P, N = _chain(self.lines) if len(have) == n else (None, None)
        if P is not None and ring is not None and len(P) > 1:
            q = np.array(ring, float)
            self.along = W.Along(P, N, q if len(q) < 100 else q[::2], self.home, m["end"] if isinstance(m["end"], float) else 1.0, m["twist"] if isinstance(m["twist"], float) else 0.0, m["carry"])

    def reach(self) -> float:
        """Lo que sobresale la forma, para proponer unas esquinas que quepan."""
        q = np.array(self.ring3)
        return float(np.linalg.norm(q - q[:-1].mean(axis=0), axis=1).max())


def _chain(lines: list) -> tuple:
    """Unas aristas puestas en fila: (puntos, direcciones), o (None, None)."""
    todo = list(lines)
    if not todo:
        return None, None
    ends = [q for ln in todo for q in (ln[0], ln[-1])]
    one = next((k for k, q in enumerate(ends) if sum(math.dist(q, x) < 1e-5 for x in ends) == 1), 0)
    ln = todo.pop(one // 2)
    out = [ln[::-1] if one % 2 else ln]
    while todo:
        at = out[-1][-1]
        k = next((i for i, x in enumerate(todo) if min(math.dist(x[0], at), math.dist(x[-1], at)) < 1e-5), None)
        if k is None:
            return None, None
        x = todo.pop(k)
        out.append(x if math.dist(x[0], at) < 1e-5 else x[::-1])
    P, N = [], []
    for ln in out:
        u = np.diff(ln, axis=0)
        u = u / np.maximum(np.linalg.norm(u, axis=1), 1e-12)[:, None]
        P.append(ln)
        N.append(np.vstack([u[:1], (u[1:] + u[:-1]) / 2, u[-1:]]))
    N = np.vstack(N)
    return np.vstack(P), N / np.maximum(np.linalg.norm(N, axis=1), 1e-12)[:, None]


class Layer:
    """Lo del barrido encima del lienzo (mismo trato que `forms_helper_card.Pull`): lo que se puede tocar, el recorrido con sus puntos y dónde falla."""

    def __init__(self, canvas, view, sc: Scene, bad: dict | None):
        self.c, self.v, self.sc, self.bad, self.held, self.now = canvas, view, sc, bad, None, None

    # --- tocar
    def _on(self, x, y):
        i = self.c.layout3d.at(x, y, self.c.width(), self.c.height())
        if i is None:
            return None
        a, b, w, h = self.c._rect(i)
        return self.c.layout3d.cams[i], w, h, np.array([x - a, y - b])

    def _line_at(self, x, y) -> str:
        """El croquis sin usar cuyas líneas pasan por ahí."""
        from forms_canvas import GZ, UP
        got = self._on(x, y)
        best, most = "", NEAR
        for fid, s in self.c.sketches.items() if got else ():
            for ln, cons in s["lines"] if s["free"] else ():
                q, ok = GZ.project(got[0], got[1], got[2], W.world(s["frame"], ln) @ UP.T)
                if cons or len(q) < 2 or not ok.all():
                    continue
                p, u = q[:-1], np.diff(q, axis=0)
                t = np.clip(((got[3] - p) * u).sum(1) / np.maximum((u * u).sum(1), 1e-12), 0, 1)
                d = float(np.min(np.linalg.norm(p + u * t[:, None] - got[3], axis=1)))
                if d < most:
                    best, most = fid, d
        return best

    def touch(self, x: float, y: float) -> dict | None:
        """Lo que serviría de forma o de recorrido bajo el cursor."""
        m = self.sc.m
        if not m["ask"]:
            k = self.c.edge_at(x, y) if m["path"] and "edges" in m["path"] else -1
            return self._edge(k)
        ln, reg = self._line_at(x, y), self.c.region_at(x, y)
        if m["ask"] == "shape":
            if not reg and ln and len(self.c.sketches[ln]["regions"]) == 1:
                reg = {"sketch": ln, "region": self.c.sketches[ln]["regions"][0]}
            if reg:
                return {"kind": "shape", "sketch": reg["sketch"], "pick": self.c._pick_of(reg), "ids": reg["region"]["ids"]}
        mine = (m["profile"] or {}).get("sketch")
        if ln and ln != mine:
            return {"kind": "path", "sketch": ln}
        k = self.c.edge_at(x, y)
        if k >= 0:
            return self._edge(k)
        return {"kind": "path", "sketch": reg["sketch"]} if reg and reg["sketch"] != mine else None

    def _edge(self, k: int) -> dict | None:
        ref = self.c.shown.edges[k].get("ref") if k >= 0 else None
        return {"kind": "edge", "ref": copy.deepcopy(ref), "k": k} if ref else None

    # --- los puntos blancos
    def press(self, x, y) -> bool:
        from forms_canvas import GZ, UP
        got = self._on(x, y)
        if got is None or self.sc.m["ask"]:
            return False
        best, most = None, 13.0
        for d in self.sc.dots:
            q, ok = GZ.project(got[0], got[1], got[2], UP @ d[2])
            r = float(np.linalg.norm(q[0] - got[3])) if ok[0] else math.inf
            if r < most:
                best, most = d, r
        self.held, self.now = best, None
        return best is not None

    def move(self, x, y, free: bool = False) -> None:
        from forms_canvas import fine_step
        i, ray = self.c.layout3d.at(x, y, self.c.width(), self.c.height()), self.c._part_ray(x, y)
        q = self.c_on(ray)
        if q is None or i is None:
            return
        step = fine_step(self.c._scale(i, self.held[2]))
        q = q if free or not self.c.magnet else tuple(round(v / step) * step for v in q)
        try:
            sk = W.drag(self.sc.sk, self.held[0], q)
        except ValueError:
            return
        self.now = (q, sk, [W.world(self.sc.frame, ln) for ln, cons in DR.outlines({"sketch": sk}, {})["lines"] if not cons])
        self.c.update()

    def c_on(self, ray):
        from forms import gestures as G
        return G.on_plane(self.sc.frame, *ray) if ray else None

    def release(self) -> None:
        held, now, self.held, self.now = self.held, self.now, None, None
        if held and now and math.dist(held[1], now[0]) > 1e-6:
            self.v.move_way(held[0], now[0])

    # --- pintar
    def over(self, p, cam, w, h, line, dot) -> None:
        sc, c = self.sc, self.c
        for ln in self.now[2] if self.now else sc.lines:
            line(ln, RI.STRONG, 2.0, Qt.DashLine)
        i = next((k for k, x in enumerate(c.layout3d.cams) if x is cam), 0)
        if sc.shape:
            a = sc.along
            at = a.ring(a.middle()) if a and not self.now else sc.ring3
            line(at, T.TECH, 2.4)
            c._tag(p, cam, w, h, at[int(np.argmax(at @ self._right(cam)))], f"{tr('Forma')} · {sc.shape_say} mm", T.TECH)
        if sc.lines and not self.now:
            q = np.vstack(sc.lines)
            c._tag(p, cam, w, h, q[int(np.argmax(q[:, 2] * 1000 + q @ self._right(cam)))], tr("Recorrido"), RI.STRONG)
        for k, q, at in sc.dots if not sc.m["ask"] else ():
            if self.now and k == self.held[0]:
                at = W.world(sc.frame, [self.now[0]])[0]
                c._tag(p, cam, w, h, at, " · ".join(f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",") for v in self.now[0]) + " mm")
            self._dot(p, cam, w, h, at)
        if self.bad and self.bad.get("where"):
            self._ring(p, cam, w, h, self.bad["where"], max(20.0, 1.8 * sc.reach() / c._scale(i, self.bad["where"]) if sc.shape else 20.0))
        hov = c._hover.get("way")
        if hov:
            self._show_hover(hov, line)

    @staticmethod
    def _right(cam) -> np.ndarray:
        from forms_canvas import UP
        z = cam.target - cam.eye()
        r = np.cross(z, (0.0, 1.0, 0.0))
        n = float(np.linalg.norm(r))
        return UP.T @ (r / n if n > 1e-9 else np.array([1.0, 0, 0]))

    def _at(self, cam, w, h, at):
        from forms_canvas import GZ, UP
        q, ok = GZ.project(cam, w, h, UP @ np.array(at, float))
        return QPointF(*map(float, q[0])) if ok[0] else None

    def _dot(self, p, cam, w, h, at) -> None:
        from forms_canvas import MARK as ACCENT
        q = self._at(cam, w, h, at)
        if q is not None:
            p.setPen(QPen(QColor(ACCENT), 2.2))
            p.setBrush(QColor(RI.STRONG))
            p.drawEllipse(q, 5.0, 5.0)

    def _ring(self, p, cam, w, h, at, r) -> None:
        q = self._at(cam, w, h, at)
        if q is None:
            return
        p.setPen(QPen(QColor(T.DANGER), 2.4))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(q, min(r, 90.0), min(r, 90.0))
        self.c._tag(p, cam, w, h, at, tr("Aquí se cruza consigo mismo" if (self.bad.get("info") or {}).get("why") in CROSS else "Aquí"), T.DANGER)

    def _show_hover(self, d: dict, line) -> None:
        if d["kind"] == "edge":
            return line(self.c.shown.lines[d["k"]], RI.STRONG, 3.0) if self.c.shown and d["k"] < len(self.c.shown.lines) else None
        s = self.c.sketches.get(d["sketch"])
        for ln, cons in s["lines"] if s else ():
            if not cons:
                line(W.world(s["frame"], ln), RI.STRONG, 3.0)


# ------------------------------------------------------------------ la tarjeta
@T.picture
def _shape(points: list | None, color: str, side: int) -> QPixmap:
    """El dibujo pequeño de la forma o del recorrido."""
    pm = QPixmap(side * 2, side * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    if points:
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        q = np.vstack(points)
        lo, big = q.min(axis=0), max(float((q.max(axis=0) - q.min(axis=0)).max()), 1e-9)
        k = (side - 10) / big
        off = (side - (q.max(axis=0) - lo) * k) / 2
        p.setPen(QPen(QColor(color), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for ln in points:
            path = QPainterPath()
            for i, (x, y) in enumerate((np.array(ln) - lo) * k + off):
                (path.moveTo if i == 0 else path.lineTo)(x, side - y)
            p.drawPath(path)
        p.end()
    return pm


def _pic(points: list | None, color: str, side: int = 44) -> QLabel:
    w = QLabel()
    w.setPixmap(_shape(points, color, side))
    w.setFixedSize(side, side)
    return w


@T.picture
def _elbow(sharp: bool) -> QPixmap:
    """Un trozo de barra que dobla: redonda o en pico."""
    w, h = 132, 76
    pm = QPixmap(w * 2, h * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(QColor(T.SURFACE_3))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath(QPointF(34, h + 8))
    if sharp:
        path.lineTo(34, 27)
    else:
        path.lineTo(34, 45)
        path.quadTo(QPointF(34, 27), QPointF(54, 25))
    path.lineTo(118, 18)
    g = QLinearGradient(20, 10, 60, 60)
    g.setColorAt(0, QColor(T.TEXT_STRONG))
    g.setColorAt(1, QColor(T.MUTED))
    pen = QPen(g, 24, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin if sharp else Qt.RoundJoin)
    pen.setMiterLimit(8)
    p.strokePath(path, pen)
    p.end()
    return pm


def _row(ui, key: str, pic: QLabel, title: str, text: str, btn: str, fn, on: bool) -> None:
    from forms_canvas import MARK as ACCENT
    from forms_panels import button, label
    f = QFrame()
    f.setObjectName("swRow")
    f.setStyleSheet(f"QFrame#swRow {{ background: {T.SURFACE_2}; border: 1px solid {ACCENT if on else T.LINE}; border-radius: 10px; }}")
    h = QHBoxLayout(f)
    h.setContentsMargins(10, 8, 10, 8)
    h.addWidget(pic)
    box = QVBoxLayout()
    box.setSpacing(1)
    if title:
        box.addWidget(label(title, "fmTitle"))
    if text:
        box.addWidget(label(text))
    h.addLayout(box, 1)
    if btn:
        ui.card[key] = button(btn, fn)
        h.addWidget(ui.card[key])
    ui.p_lay.addWidget(f)


def _note(ui, kind: str, title: str, text: str, acts=()) -> None:
    """Un aviso con sus arreglos: ok, warn o bad."""
    from forms_panels import button, label
    col = {"ok": T.OK, "warn": T.WARN, "bad": T.DANGER}[kind]
    f = QFrame()
    f.setObjectName("swNote")
    f.setStyleSheet(f"QFrame#swNote {{ background: transparent; border: 1px solid {col}; border-radius: 10px; }}")
    h = QHBoxLayout(f)
    h.setContentsMargins(10, 9, 10, 9)
    b = QLabel({"ok": "✓", "warn": "!", "bad": "×"}[kind])
    b.setAlignment(Qt.AlignCenter)
    b.setFixedSize(20, 20)
    b.setStyleSheet(f"background: {col}; color: {T.INK}; border-radius: 10px; font-weight: 700;")
    h.addWidget(b, 0, Qt.AlignTop)
    box = QVBoxLayout()
    box.setSpacing(3)
    box.addWidget(label(title, "fmTitle"))
    if text:
        box.addWidget(label(text))
    line, wide = None, 999
    for t, tip, fn in acts:                                    # los cortos, juntos en una fila
        b = ui.card[t] = button(t, fn, tip)
        if wide + len(t) > 24:
            line, wide = QHBoxLayout(), 0
            line.setSpacing(6)
            box.addLayout(line)
            line.addStretch(1)
        line.insertWidget(line.count() - 1, b)
        wide += len(t)
    h.addLayout(box, 1)
    ui.p_lay.addWidget(f)


def _twist(ui, m: dict, use) -> None:
    from forms_panels import label, written
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(label("Girar por el camino"), 1)
    e = QLineEdit(written(m["twist"]) + "°")
    e.setFixedWidth(64)
    e.setAlignment(Qt.AlignRight)
    e.setAccessibleName(tr("Girar por el camino, en grados"))
    e.setToolTip(tr("Los grados que gira la forma de un extremo al otro. También se puede escribir más de una vuelta"))

    def typed():
        if e.isModified():
            e.setModified(False)
            try:
                use({**m, "twist": ui.v.read(e.text().replace("°", "").strip() or "0")})
            except ValueError as x:
                ui.say(str(x))
    e.editingFinished.connect(typed)
    h.addWidget(e)
    ui.p_lay.addWidget(row)
    s = QSlider(Qt.Horizontal)
    s.setRange(0, 360)
    s.setPageStep(15)
    s.setAccessibleName(tr("Girar por el camino"))
    s.setValue(int(min(360, max(0, m["twist"]))) if isinstance(m["twist"], (int, float)) else 0)
    s.valueChanged.connect(lambda x: (e.setText(f"{x}°"), None if s.isSliderDown() else use({**m, "twist": float(x)})))
    s.sliderReleased.connect(lambda: use({**m, "twist": float(s.value())}))
    ui.p_lay.addWidget(s)
    ui.card["Girar"], ui.card["Girar:barra"] = e, s


def options(ui, m: dict, sc: Scene, use, bodies: list[str]) -> None:
    """Lo que vale igual para el que se va a hacer y para uno del árbol."""
    from forms_canvas import MARK as ACCENT
    from forms_hole_card import _combo, _field, _seg
    from forms_panels import label
    lay = ui.p_lay
    if sc.corners:
        lay.addWidget(label("EN LAS ESQUINAS", "fmLbl"))
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        for k, t in (("round", "Redondas"), ("sharp", "En pico")):
            b = QPushButton()
            b.setObjectName("swPick")
            b.setCheckable(True)
            b.setChecked(m["corner"] == k)
            b.setCursor(Qt.PointingHandCursor)
            b.setAccessibleName(tr(t))
            b.setFixedHeight(106)
            b.setStyleSheet(f"QPushButton#swPick {{ background: {T.SURFACE_2}; border: {2 if m['corner'] == k else 1}px solid {ACCENT if m['corner'] == k else T.LINE}; border-radius: 10px; padding: 0; min-height: 102px; }}")
            v = QVBoxLayout(b)
            v.setContentsMargins(3, 3, 3, 5)
            pic, name = QLabel(), label(t, "fmTitle" if m["corner"] == k else "fmBody", False)
            pic.setPixmap(_elbow(k == "sharp"))
            for w in (pic, name):
                w.setAlignment(Qt.AlignCenter)
                w.setAttribute(Qt.WA_TransparentForMouseEvents)
                v.addWidget(w)
            b.clicked.connect(lambda _=0, k=k: use({**m, "corner": k}))
            ui.card["Esquinas:" + k] = b
            h.addWidget(b, 1)
        lay.addWidget(row)
        if m["corner"] == "round":
            _field(ui, "Radio", m["bend"], lambda x: use({**m, "bend": x}), tip="El de cada esquina, medido en el recorrido")
        lay.addWidget(label("Solo si el recorrido tiene esquinas. En las curvas no cambia nada."))
    if not sc.closed:
        lay.addWidget(label("AL LLEGAR AL FINAL", "fmLbl"))
        e = m["end"]
        now = "same" if e == 1 else "thick" if isinstance(e, (int, float)) and e > 1 else "thin"
        _seg(ui, ENDS, now, lambda k: use({**m, "end": {"same": 1.0, "thin": 0.5, "thick": 1.5}[k]}), "Al final")
        if now != "same":
            _field(ui, "Al final mide", round(e * 100, 4) if isinstance(e, (int, float)) else e, lambda x: use({**m, "end": x / 100 if isinstance(x, (int, float)) else f"({x})/100"}),
                   tip="En % de lo que mide al principio")
    _twist(ui, m, use)
    lay.addWidget(label("CON LA PIEZA", "fmLbl"))
    _seg(ui, WITH if bodies else WITH[2:], m["op"], lambda k: use({**m, "op": k}), "Con la pieza")
    if len(bodies) > 1 and m["op"] != "new":
        _combo(ui, "En el cuerpo", [("", "El que toque el recorrido"), *((k, ui.v.op_name(k)) for k in bodies)], m["body"], lambda k: use({**m, "body": k}))


def fill(ui, m: dict) -> None:
    """La del que se va a hacer, o la de uno al que se le cambia la forma o el recorrido."""
    from forms_panels import button, label
    v, lay, sc = ui.v, ui.p_lay, ui.v.swp_scene or Scene(ui.v, m)
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None
    use = lambda new: None if ui.hole_look else v.use_sweep(new)  # noqa: E731
    lay.addWidget(label("1 · LA FORMA", "fmLbl"))
    ring = [np.array([*r["rings"][0], r["rings"][0][0]]) for s in (v.v.sketches.get((m["profile"] or {}).get("sketch")),) if s for r in s["regions"][:1]] if sc.shape else None
    ask = m["ask"] == "shape"
    _row(ui, "Cambiar la forma", _pic(ring, T.TECH), f"{tr(sc.shape)} {sc.shape_say}" if sc.shape else "Toca la forma" if ask else "Falta la forma",
         sc.shape_at if sc.shape else "Un dibujo cerrado: un círculo, un rectángulo o uno de VECTOR", "" if ask else "Cambiar" if sc.shape else "Elegir",
         lambda: use({**m, "ask": "shape"}), ask)
    lay.addWidget(label("2 · EL RECORRIDO", "fmLbl"))
    ask, p = m["ask"] == "path", m["path"]
    s = v.v.sketches.get((p or {}).get("sketch"))
    _row(ui, "Cambiar el recorrido", _pic([np.array(ln) for ln, cons in s["lines"] if not cons] if s else None, RI.STRONG), sc.path_say if p else "Toca el recorrido" if ask else "Falta el recorrido",
         sc.path_at if p else "Una línea, una curva o una arista de la pieza", "" if ask else "Cambiar" if p else "Elegir", lambda: use({**m, "ask": "path"}), ask)
    lay.addWidget(label("También sirve una arista de la pieza. Arrastra los puntos blancos y el barrido cambia." if sc.dots else "También sirve una arista de la pieza."))
    if full(m):
        options(ui, m, sc, use, v.sweep_bodies())
    bad = v.sweep_bad()
    if bad or sc.gap:
        lay.addWidget(label("ANTES DE HACERLO", "fmLbl"))
    for n in v.sweep_notes(sc, bad):
        _note(ui, *n)
    if bad and (bad.get("info") or {}).get("why") in CROSS:
        lay.addWidget(label("Mientras se cruce, no se hace: saldría una pieza que no se puede fabricar."))
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(0, 6, 0, 0)
    h.addWidget(button("Cancelar", lambda: v.set_tool("select"), "Esc"), 1)
    ui.sweep_go = button("Cambiar el barrido" if m["edit"] else "Hacer el barrido", v.apply, "Intro", True)
    ui.sweep_go.setEnabled(bool(v.trial and v.trial["asked"] == m and not bad))
    h.addWidget(ui.sweep_go, 2)
    lay.addWidget(row)


def props(ui, f: dict) -> None:
    """La de uno del árbol: cada cambio, un paso."""
    from forms_panels import button
    v = ui.v
    m = of(f)
    ui.card, ui.hole_look, ui.hole_ahead = {}, False, lambda _m: None

    def use(new):
        if not ui.hole_look:
            v.change("Cambiar el barrido", lambda p: _put(p, v.settled(new)) and None, typed=True)
    options(ui, m, Scene(v, m), use, D.alive(v.part, f["id"]))
    ui.card["Cambiar"] = button("Cambiar la forma o el recorrido…", lambda: v.redo_sweep(f["id"]))
    ui.p_lay.addWidget(ui.card["Cambiar"])


def _put(p: dict, m: dict) -> str:
    if not m["edit"]:
        return D.add(p, TOOL, **data(m))
    f = D.get(p, m["edit"])
    for k in ("sketch", "edges", "points", "bend", "bends", "body", "carry"):
        f.pop(k, None)
    f.update(data(m))
    return m["edit"]


# ------------------------------------------------------------------ en la ventana
class SweepMixin:
    """Lo del barrido en `forms_view.FormsView`."""
    swp: dict = fresh()
    swp_scene: Scene | None = None

    def sweep_bodies(self) -> list[str]:
        return D.alive(self.part, self.swp["edit"]) if self.swp["edit"] else D.alive(self.part)

    def begin_sweep(self, fid: str = "") -> None:
        """Con la herramienta en la mano. Si está claro cuál es la forma y cuál el recorrido, ya van puestos."""
        self.sel, self.trial = "", None
        if fid:
            self.swp = {**of(D.get(self.part, fid)), "ask": "shape"}
        else:
            m = fresh("add" if D.alive(self.part) else "new")
            free = {k: s for k, s in self._sketches().items() if s["free"] and any(not c for _l, c in s["lines"])}
            shapes, ways = [k for k, s in free.items() if len(s["regions"]) == 1], [k for k, s in free.items() if not s["regions"]]
            if len(shapes) == 1:
                m = tap(m, {"kind": "shape", "sketch": shapes[0], "pick": None})
            if len(ways) == 1:
                m = tap(m, {"kind": "path", "sketch": ways[0]})
            self.swp = self.settled(m)
        self._show()
        self.preview()

    def redo_sweep(self, fid: str) -> None:
        self.set_tool(TOOL)
        self.begin_sweep(fid)

    def settled(self, m: dict) -> dict:
        """Con el radio de las esquinas puesto, si hacen falta y no se ha dicho."""
        if not full(m):
            return m
        sc = Scene(self, m)
        if m["corner"] == "round" and m["bend"] is None and sc.corners and sc.shape:
            m = {**m, "bend": round_up(1.25 * sc.reach())}
            sc = Scene(self, m)
        if sc.along is not None:                               # dibujada aparte, aunque sea en el mismo plano, se lleva al recorrido; pegada a él, se queda como está
            m = {**m, "carry": math.dist(sc.along.mid, sc.along.P[0]) > 3 * sc.reach()}
        return m

    def use_sweep(self, m: dict) -> None:
        self.swp, self.trial = self.settled(m), None
        self.preview()

    def sweep_part(self, now: dict | None) -> dict:
        """La pieza tal como se pinta: lo que se está probando, del color de FORMS."""
        if self.tool != TOOL or not self.trial or now is not self.trial:
            return self.part
        from forms_canvas import MARK as ACCENT
        fid, part = self.trial["trial"], self.part
        fs = part["features"] if any(f["id"] == fid for f in part["features"]) else [*part["features"], {"id": fid, "type": TOOL}]
        paint = part.get("paint") or {}
        return {**part, "features": fs, "paint": {**paint, "ops": {**(paint.get("ops") or {}), fid: ACCENT}}}

    def sweep_bad(self) -> dict | None:
        """Por qué no sale lo que se prueba: {message, where, info}."""
        t = self.trial if self.trial and self.trial.get("asked") == self.swp else None
        return next((f for f in t["failed"] if f["feature"] == t["trial"]), None) if t else None

    def show_sweep(self) -> None:
        if self.tool != TOOL:
            self.swp_scene = None
            return
        bad = self.sweep_bad()
        self.swp_scene = sc = Scene(self, self.swp)
        self.v.stamp = Layer(self.v, self, sc, bad)
        if bad and sc.along and self.v.sc:
            self._ghost(sc, bad.get("where"))

    def _ghost(self, sc: Scene, where) -> None:
        """Lo que saldría, aunque no se pueda hacer: en gris, y en rojo donde se pisa."""
        from forms_canvas import G, SC
        pos, nrm, tri, at = sc.along.mesh()
        red = np.zeros(len(tri), bool)
        if where:
            P = (sc.along.P[1:] + sc.along.P[:-1]) / 2
            far = np.linalg.norm(P - np.array(where, float), axis=1)
            legs = getattr(sc, "who", None)
            near = far <= 1.6 * sc.reach()
            if legs:                                           # entera la curva que no cabe
                near |= np.array(legs[1:]) == legs[1 + int(np.argmin(far))]
            red = near[at]
        for on, color in ((~red, "#9AA3B2"), (red, T.DANGER)):
            if on.any():
                mat = SC.add_material(self.v.sc, SC.material(color=color))
                SC.add_object(self.v.sc, SC.prim(pos, tri[on], nrm, mat=mat), "Barrido", G.ZUP, oid=f"ghost-sweep-{color}")
        self.v._dirty = True

    def _try_sweep(self) -> None:
        if self.busy:
            QTimer.singleShot(100, self, self.preview)
            return
        m = self.swp = self.settled(self.swp)                  # el recorrido puede tener ahora esquinas que antes no
        if not full(m) or m["ask"]:
            self.trial = None
            return self._show()
        if self.trial and self.trial["asked"] == m:
            return self.changed.emit()

        def end(r, err):
            if self.tool != TOOL:
                return
            if self.swp != m:
                return self.preview()
            if r:
                self.trial = {**r, "asked": m, "doc": self.s.doc}
            self._show()
            if err:
                self.ui.say(claro(err))
        self.work(lambda: self.s.trial(lambda p: _put(p, m)), end)

    def make_sweep(self) -> None:
        m, bad = self.swp, self.sweep_bad()
        if not m["profile"]:
            raise ValueError("Toca antes la forma")
        if not m["path"]:
            raise ValueError("Toca antes el recorrido")
        if bad:
            raise ValueError(bad["message"])
        if self.trial is None or self.trial["asked"] != m:
            raise ValueError("Espera un momento: aún está calculando")

        def done():
            fid = self.sel
            self.set_tool("select")
            self.select(fid)
        self.change("Cambiar el barrido" if m["edit"] else "Barrido", lambda p: _put(p, m), then=done)

    def move_way(self, key: tuple, to) -> None:
        """Un punto blanco soltado en otro sitio: cambia el croquis del recorrido, y se deshace como lo demás."""
        fid = self.swp["path"]["sketch"]
        self.change("Mover el recorrido", lambda p: D.get(p, fid).update(sketch=W.drag(D.get(p, fid)["sketch"], key, to)) and None)

    # --- lo que se dice, con su arreglo
    def sweep_notes(self, sc: Scene, bad: dict | None) -> list[tuple]:
        out, info = [], (bad or {}).get("info") or {}
        if bad and not sc.gap:
            acts, w = self._fixes(sc, info), bad.get("where")
            if w:
                acts.append(("Ver dónde", "Lleva la vista a ese punto", lambda: self.v.go_to((np.array(w) - 2.5 * sc.reach(), np.array(w) + 2.5 * sc.reach()))))
            title, text = {"curve": ("Se cruza en una curva", f"La curva tiene {W.mm(info.get('r', 0))} mm de radio y la forma necesita {W.mm(info.get('need', 0))}. No cabe sin pisarse."),
                           "cross": ("Se cruza consigo mismo", "Dos partes del recorrido pasan demasiado cerca para esta forma."),
                           "bend": ("Las esquinas no caben", bad["message"])}.get(info.get("why"), ("Así no sale", bad["message"]))
            out.append(("bad", title, text, acts))
        if sc.gap:
            out.append(("warn", "El recorrido está abierto", f"Tiene un hueco de {W.mm(round(sc.gap['mm'], 2))} mm entre dos líneas.", [("Juntarlas", "Lleva una punta hasta la otra", self._join_way)]))
        t = self.trial if self.trial and self.trial.get("asked") == self.swp else None
        if t and not bad and self.swp["op"] == "add":
            names = {n for f in t["topology"]["faces"] for n in f["names"]}
            free = sum(f"{t['trial']}/{e}" in names for e in ("start", "end"))
            if free and self._half_in(t, sc):
                out.append(("warn", "Un extremo no entra del todo", "Asoma parte por fuera de la pieza. Mueve su punto blanco hacia dentro.", ()))
                return out
            out.append(("ok", "Llega bien a la pieza", "Los dos extremos entran en la pared, sin huecos." if not sc.closed else "Queda unido, sin huecos.", ()) if not free else
                       ("ok", "Queda unido a la pieza", "Un extremo entra en ella y el otro queda al aire." if free == 1 else "Los dos extremos quedan al aire.", ()))
        return out

    @staticmethod
    def _half_in(t: dict, sc: Scene) -> bool:
        """¿Asoma solo un trozo de una de las puntas?"""
        if sc.closed or sc.along is None:
            return False
        for e, i in (("start", 0), ("end", -1)):
            q = sc.along.flat * sc.along.size[i]
            whole = abs(float(np.sum(q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1]))) / 2
            got = sum(f["area"] for f in t["topology"]["faces"] if f"{t['trial']}/{e}" in f["names"])
            if 1e-6 < got < 0.98 * whole:
                return True
        return False

    def _fixes(self, sc: Scene, info: dict) -> list[tuple]:
        """Los arreglos que se pueden hacer de un clic: abrir lo que está cerrado o hacer la forma más pequeña."""
        m, acts, path = self.swp, [], self.swp["path"]
        if info.get("why") == "bend" and info.get("most", 0) > 0:
            acts.append((f"Esquinas de {W.mm(info['most'])} mm", "Lo más que cabe", lambda: self.use_sweep({**m, "bend": info["most"]})))
        if info.get("why") != "curve":
            return acts
        r, leg = round_up(info["need"]), info.get("leg", "")
        if "~" in leg and sc.corners:
            acts.append((f"Abrir la curva a {W.mm(r)} mm", "El radio de todas las esquinas", lambda: self.use_sweep({**m, "bend": r})))
        elif "sketch" in path and any(e["id"] == leg and e["type"] == "arc" for e in sc.sk["entities"]):
            try:
                W.open_arc(sc.sk, leg, r)
            except ValueError:
                pass
            else:
                acts.append((f"Abrir la curva a {W.mm(r)} mm", "Lo que viene detrás se aparta, sin torcerse", lambda: self.change(
                    "Abrir la curva", lambda p: D.get(p, path["sketch"]).update(sketch=W.open_arc(D.get(p, path["sketch"])["sketch"], leg, r)) and None)))
        sk = D.get(self.part, m["profile"]["sketch"])["sketch"]
        es = [e for e in W.drawn(sk)]
        if len(es) == 1 and es[0]["type"] == "circle":
            d = math.ceil(4 * info["r"] * es[0]["r"] / info["need"] - 1e-9) / 2 - 0.5      # el medio milímetro de antes
            if d >= 0.5:
                acts.append((f"Tubo de Ø {W.mm(d)}", "La forma, más fina", lambda: self.change("Afinar la forma", lambda p: _resize(D.get(p, m["profile"]["sketch"])["sketch"], d) and None)))
        return acts

    def _join_way(self) -> None:
        fid = self.swp["path"]["sketch"]
        self.change("Juntar el recorrido", lambda p: D.get(p, fid).update(sketch=W.join(D.get(p, fid)["sketch"])) and None)


def _resize(sk: dict, d: float) -> bool:
    """Un círculo solo, de diámetro `d`, con su cota si la tiene."""
    e = W.drawn(sk)[0]
    e["r"] = d / 2
    for x in sk.get("dims") or []:
        if e["id"] in x["of"] and x["type"] in ("radius", "diameter") and x.get("driving"):
            x["value"] = d if x["type"] == "diameter" else d / 2
    return True
