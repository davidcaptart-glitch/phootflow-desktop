"""Lo que se pinta y se toca de una pieza soldada, encima del lienzo de FORMS (lámina «FormsSoldada», D-285).

`Layer` cuelga de `FormsViewer.skel`: las líneas del esqueleto, los sitios donde cabe una placa, los cordones y la línea que se está dibujando. No
cambia nada: lo que se toca sale por `did(gesto, datos)` — «wl_line», «wl_point», «wl_body», «wl_spot», «wl_seam», «wl_corner», «wl_draw», «wl_rect» y «wl_back».
Dibujar es en el espacio: cada punto va a otro punto, a una línea, por un eje desde el anterior o, si no, en su plano. Tab cambia ese plano sin
dejar de dibujar (`PLANES`): con uno elegido, los ejes son los dos suyos.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QCursor, QPen, QPolygonF

import render_icons as RI
import theme as T
from forms import draft as DR
from render3d import gizmo as GZ
from textos import claro

SEAM = "#F08A3C"                                               # el naranja de las soldaduras en la lámina
LETTERS = ("#8DBBE8", "#B9A2E8", "#D7DEE9", "#E3BD7E", "#86CDB4", "#E59AB0", "#C9D67A", "#9FB4C9", "#D3A58A", "#A6A9F0")
DRAW = ("wl_line", "wl_rect")
WORKS = (*DRAW, "wl_member", "wl_gusset", "wl_end", "wl_corner", "wl_bead", "wl_list")
CALM = tuple(k for k in WORKS if k not in DRAW)                 # aquí los números siguen siendo las vistas
PLANES = {None: "Libre", 2: "Plano XY", 1: "Plano XZ", 0: "Plano YZ"}      # el eje que no se mueve
TURN = (None, 2, 1, 0)
NEAR = 11                                                      # px


class Layer:
    def __init__(self, viewer):
        self.v = viewer
        self.on = False                                        # la pieza es soldada
        self.plane: int | None = None                          # el plano elegido con Tab
        self.clear()

    def clear(self) -> None:
        self.lines: dict[str, tuple] = {}                      # {id: (p, q, ¿tiene perfil?)}
        self.sel: set[str] = set()                             # líneas elegidas
        self.nodes: dict[str, tuple] = {}                      # {punto: (sitio, ¿se puede mover aún?)}, en «Líneas»
        self.arcs: list[list] = []                             # las curvas del tubo doblado, sobre el croquis
        self.psel: set[str] = set()                            # puntos elegidos
        self.tint: dict[str, str] = {}                         # {cuerpo: color}
        self.tags: list[tuple] = []                            # [(punto, texto, color)]
        self.spots: list[tuple] = []                           # [(clave, punto, «» | «on» | «done»)]
        self.seams: list[dict] = []                            # [{key, lines, state: «» | «on» | «done»}]
        self.ghosts: list = []                                 # contornos de lo que se va a poner
        self.corners: list[tuple] = []                         # [(nº, punto)]
        self.dims = False                                      # el largo de las líneas elegidas
        self.wrote = False
        self.held: dict = {}                                   # a qué se ha pegado el punto de antes: {on | mid: línea}
        self.last = self.first = self.now = None               # el dibujo: punto de antes, el primero y el que se señala
        self.hov = None

    # --- lo que ocupa
    def points(self) -> list:
        return [p for a, b, _m in self.lines.values() for p in (a, b)]

    def strokes(self) -> list[dict]:
        """Los cordones, dentro de la escena: la pieza los tapa."""
        from forms_canvas import MARK as ACCENT
        out = []
        for state, color, wide in (("", ACCENT, 3.0), ("done", SEAM, 4.0), ("on", RI.STRONG, 6.0)):
            seg = [q for s in self.seams if s["state"] == state for ln in s["lines"] for q in zip(ln, ln[1:])]
            if seg:
                out.append({"seg": np.array(seg, float).reshape(-1, 2, 3), "color": color, "alpha": 1.0, "width": wide, "through": False})
        return out

    # --- qué hay bajo el cursor
    def _px(self, i: int, pts) -> tuple[np.ndarray, np.ndarray]:
        from forms_canvas import UP
        x, y, w, h = self.v._rect(i)
        q, ok = GZ.project(self.v.layout3d.cams[i], w, h, np.array(pts, float).reshape(-1, 3) @ UP.T)
        return q + (x, y), ok

    def _near(self, x, y, pts) -> float:
        """Lo lejos que queda el cursor de una línea, en píxeles."""
        i = self.v.layout3d.at(x, y, self.v.width(), self.v.height())
        if i is None or len(pts) < 2:
            return math.inf
        q, ok = self._px(i, pts)
        if not ok.all():
            return math.inf
        p, v, at = q[:-1], np.diff(q, axis=0), np.array([x, y])
        t = np.clip(((at - p) * v).sum(1) / np.maximum((v * v).sum(1), 1e-12), 0, 1)
        return float(np.min(np.linalg.norm(p + v * t[:, None] - at, axis=1)))

    def _spot(self, x, y, rows, r=NEAR + 3):
        i = self.v.layout3d.at(x, y, self.v.width(), self.v.height())
        if i is None or not rows:
            return None
        q, ok = self._px(i, [p for _k, p in rows])
        d = np.where(ok, np.hypot(q[:, 0] - x, q[:, 1] - y), math.inf)
        k = int(np.argmin(d))
        return rows[k][0] if d[k] <= r else None

    def line_at(self, x, y) -> str:
        best = min(((self._near(x, y, ln[:2]), k) for k, ln in self.lines.items()), default=(math.inf, ""))
        return best[1] if best[0] <= NEAR else ""

    def point_at(self, x, y):
        """El punto del croquis bajo el cursor, para elegirlo."""
        return self._spot(x, y, [(k, p) for k, (p, _f) in self.nodes.items()], NEAR)

    def what(self, x, y) -> tuple | None:
        """(gesto, datos) de lo que se tocaría ahora."""
        w = self.v.work
        if w == "wl_member":
            k = self.line_at(x, y)
            if k:
                return "wl_line", k
        elif w in ("wl_gusset", "wl_end"):
            k = self._spot(x, y, [(k, p) for k, p, _s in self.spots])
            if k is not None:
                return "wl_spot", k
        elif w == "wl_bead":
            best = min(((min((self._near(x, y, ln) for ln in s["lines"]), default=math.inf), n) for n, s in enumerate(self.seams)), default=(math.inf, 0))
            if best[0] <= NEAR:
                return "wl_seam", self.seams[best[1]]["key"]
        elif w == "wl_corner":
            k = self._spot(x, y, self.corners, 26)
            if k is not None:
                return "wl_corner", k
        b = self.v.face_at(x, y)
        if b:
            f = self.v.shown.faces[b[0]]
            return "wl_body", {"body": f["body"], "at": tuple(map(float, b[1])), "face": f}
        return ("wl_line", self.line_at(x, y)) if self.line_at(x, y) and w in ("select", *WORKS) else None

    def click(self, x, y, add: bool) -> bool:
        """True si el clic era de aquí."""
        w = self.v.work
        k = self.point_at(x, y) if self.on and w == "select" else None
        if k is not None:
            self.v.did.emit("wl_point", k)
            return True
        if self.on and w == "select" and self.dims and self.line_at(x, y):       # «Elegir» en Líneas o en Trozos
            self.v.did.emit("wl_line", self.line_at(x, y))
            return True
        if not self.on or w not in WORKS:
            return False
        if w in DRAW:
            self.aim(x, y)
            if self.now:
                self.put(self.now["p"])
            return True
        got = self.what(x, y)
        self.v.did.emit(*(got or ("wl_none", None)))
        return True

    def look(self, x, y) -> bool:
        w = self.v.work
        if not self.on or w not in WORKS:
            return False
        if w in DRAW:
            self.aim(x, y)
            self.v._tell()
            self.v.update()
            return True
        got = self.what(x, y)
        new = None if got is None else (got[0], got[1]["body"] if isinstance(got[1], dict) else got[1])
        if new != self.hov:
            self.hov = new
            self.v.update()
        return True

    # --- dibujar en el espacio
    def aim(self, x, y) -> None:
        """Pone en `now` = {p, say, d (la dirección que se sigue), on (línea y a cuánto de su punta)} el punto que se señala."""
        v, self.now = self.v, None
        i = v.layout3d.at(x, y, v.width(), v.height())
        ray = v._part_ray(x, y)
        if ray is None or i is None:
            return
        o, u = ray[0], ray[1] / np.linalg.norm(ray[1])
        magnet = v.magnet
        nodes = list({tuple(round(c, 6) for c in p): p for p in [*self.points(), *([self.first] if self.first else [])]}.values())
        if magnet:
            k = self._spot(x, y, list(enumerate(nodes)), NEAR)
            if k is not None:
                return self._set(nodes[k], "Punto")
            mids = [tuple((a + b) / 2 for a, b in zip(p, q)) for p, q, _m in self.lines.values()]
            k = self._spot(x, y, list(enumerate(mids)), NEAR)
            if k is not None:
                self._set(mids[k], "Medio")
                self.now["mid"] = list(self.lines)[k]
                return
        if v.work == "wl_line" and self.last is not None:
            best = None
            last = np.array(self.last, float)
            for a in [a for a in range(3) if a != self.plane]:
                e = np.eye(3)[a]
                t = _along(last, e, o, u)
                if t is None or abs(t) < 1e-6:
                    continue
                q, ok = self._px(i, [last + e * t])
                d = math.hypot(q[0, 0] - x, q[0, 1] - y) if ok[0] else math.inf
                if d <= NEAR + 3 and (best is None or d < best[0]):
                    best = d, a, t
            if best and magnet:
                _d, a, t = best
                step = self._step(i, last)
                same = min(((abs(n[a] - last[a] - t), n[a]) for n in nodes if abs(n[a] - last[a]) > 1e-6), default=(math.inf, 0))
                p = list(map(float, self.last))
                if same[0] <= step * 2.5:
                    p[a] = same[1]
                    return self._set(tuple(p), "XYZ"[a] + " · a la altura de otro punto", a)
                p[a] = round(p[a] + round(t / step) * step, 6)
                return self._set(tuple(p), "Por " + "XYZ"[a], a)
        k = self.line_at(x, y) if magnet else ""
        if k:
            p, q, _m = self.lines[k]
            p, q = np.array(p, float), np.array(q, float)
            long = float(np.linalg.norm(q - p))
            e = (q - p) / long
            t = _along(p, e, o, u)
            if t is not None:
                step = self._step(i, p)
                t = min(max(round(t / step) * step, 0.0), long)
                self._set(tuple(map(float, p + e * t)), "En la línea")
                self.now["on"] = (k, t, long)
                return
        base = np.array(self.last if self.last is not None else (0.0, 0.0, 0.0), float)
        a = {"top": 2, "bottom": 2, "front": 1, "back": 1, "left": 0, "right": 0}.get(getattr(v.layout3d.cams[i], "view", ""), 2)
        a = a if self.plane is None else self.plane
        k = float(u[a])
        if abs(k) < (1e-6 if self.plane is None else 0.02):      # el plano se ve de canto: no se sabe dónde se señala
            return
        t = (base[a] - o[a]) / k
        if t <= 0 and not v.layout3d.cams[i].ortho:
            return
        p = o + u * t
        if magnet:
            step = self._step(i, p)
            p = np.round(p / step) * step
        p = [float(c) for c in p]
        p[a] = float(base[a])
        self._set(tuple(p), "En el suelo" if self.last is None and a == 2 and self.plane is None else "")

    def _step(self, i, at) -> float:
        from forms_canvas import fine_step
        return fine_step(self.v._scale(i, at))

    def _set(self, p, say: str = "", axis: int = -1) -> None:
        self.now = {"p": tuple(map(float, p)), "say": say, "axis": axis}

    def put(self, p) -> None:
        """Fija un punto: el primero, o el final de una línea (que sigue desde ahí) o de un rectángulo."""
        v = self.v
        long, self.wrote, v._typed = self.wrote, False, ""
        n = self.now or {}
        held = {"on": n["on"][0]} if "on" in n else {"mid": n["mid"]} if "mid" in n else {}
        if self.last is None:
            self.last = self.first = tuple(p)
            self.held = held
        elif math.dist(p, self.last) < 1e-3:
            self.stop()
        elif v.work == "wl_rect":
            a, b = self.last, p
            k = next((k for k in (2, 1, 0) if abs(a[k] - b[k]) < 1e-9), None)
            i, j = [c for c in range(3) if c != (2 if k is None else k)]
            if k is None or abs(a[i] - b[i]) < 1e-3 or abs(a[j] - b[j]) < 1e-3:
                return v.said.emit("El rectángulo necesita dos lados: señala la esquina de enfrente")
            pts = [list(a) for _ in range(4)]
            pts[1][i] = pts[2][i] = b[i]
            pts[2][j] = pts[3][j] = b[j]
            self.stop()
            v.did.emit("wl_rect", [*(tuple(q) for q in pts), {"long": bool(long)}])
        else:
            a, closed = self.last, math.dist(p, self.first) < 1e-3
            self.last = None if closed else tuple(p)
            if closed:
                self.first = None
            info = {"long": bool(long), "ends": (self.held, {} if long else held)}
            self.held = {} if long else held
            v.did.emit("wl_draw", (a, tuple(p), info))
        v._tell()
        v.update()

    def stop(self) -> bool:
        had = self.last is not None or bool(self.v._typed)
        self.last = self.first = None
        self.held = {}
        self.v._typed = ""
        return had

    def measure(self) -> tuple[str, str]:
        n = self.now
        if self.v.work not in DRAW or n is None:
            return "", ""
        if self.last is None:
            return ("Desde la punta", GZ.show(n["on"][1])) if "on" in n else ("", "")
        if self.v.work == "wl_rect":
            d = [abs(a - b) for a, b in zip(n["p"], self.last)]
            two = sorted(range(3), key=lambda k: d[k] < 1e-9)[:2]
            return "Lados", " × ".join(_n(d[k]) for k in sorted(two)) + " mm"
        return "Largo", GZ.show(math.dist(n["p"], self.last))

    def typed(self, text: str) -> None:
        """Una medida escrita: hacia donde se señala, o a cuánto de la punta en una línea."""
        n = self.now
        self.wrote = bool(text) and self.last is not None      # una medida escrita queda como cota
        if not text:
            if self.v.work == "wl_line" and self.last is not None and n is None or self.last is None:
                return
            self.stop()                                        # Intro sin medida: se acaba ahí
            return
        if n is None:
            raise ValueError("Señala antes hacia dónde va")
        if self.v.work == "wl_rect" and self.last is not None:
            two = [DR.number(t) for t in text.replace("x", "×").replace("X", "×").replace(";", "×").replace("*", "×").split("×")]
            if len(two) != 2 or not all(two) or min(two) <= 0:
                raise ValueError("Escribe los dos lados: 1200 × 600")
            d = [a - b for a, b in zip(n["p"], self.last)]
            flat = min(range(3), key=lambda k: (abs(d[k]), -k)) if min(map(abs, d)) < 1e-9 and sum(abs(c) < 1e-9 for c in d) == 1 else 2
            p = list(self.last)
            for k, s in zip([c for c in range(3) if c != flat], two):
                p[k] += s if d[k] >= 0 else -s
            return self.put(tuple(p))
        s = DR.number(text)
        if s is None:
            raise ValueError(f"«{text}» no es una medida")
        if self.last is None:
            if "on" not in n:
                raise ValueError("Señala antes una línea: la medida va desde su punta")
            k, _t, long = n["on"]
            if not 0 <= s <= long:
                raise ValueError(f"Esa línea mide {_n(long)} mm")
            p, q, _m = self.lines[k]
            return self.put(tuple(a + (b - a) * s / long for a, b in zip(p, q)))
        long = math.dist(n["p"], self.last)
        if s <= 0 or long < 1e-9:
            raise ValueError("Señala antes hacia dónde va")
        self.put(tuple(round(a + (b - a) * s / long, 9) for a, b in zip(self.last, n["p"])))

    # --- teclado
    def key(self, e) -> bool:
        v, k, t = self.v, e.key(), e.text()
        if not self.on or v.work not in WORKS:
            return False
        enter = k in (Qt.Key_Return, Qt.Key_Enter)
        if k == Qt.Key_Tab:
            if v.work not in DRAW:
                return False
            self.plane = TURN[(TURN.index(self.plane) + 1) % len(TURN)]
            at = v.mapFromGlobal(QCursor.pos())
            if v.rect().contains(at):
                self.aim(at.x(), at.y())
            v.said.emit("Cada punto va por X, Y o Z" if self.plane is None else f"Dibujas en el {PLANES[self.plane][0].lower()}{PLANES[self.plane][1:]}. Tab lo cambia")
        elif k == Qt.Key_Escape:
            if v.work in DRAW and self.stop():
                pass
            else:
                v.did.emit("wl_back", None)
        elif enter:
            text, v._typed = v._typed, ""
            try:
                self.typed(text) if v.work in DRAW else v.did.emit("enter", text)
            except ValueError as err:
                v.said.emit(claro(err))
        elif v.work in DRAW and k == Qt.Key_Backspace:
            v._typed = v._typed[:-1]
        elif v.work in DRAW and t and (t in "0123456789,." or t in "xX×;*" and v._typed and v.work == "wl_rect"):
            v._typed += t
        else:
            return False
        v._tell()
        v.update()
        return True

    # --- pintar encima
    def over(self, p, cam, w, h, line, dot) -> None:
        if not self.on:
            return
        from forms_canvas import MARK as ACCENT, AXIS
        v, work = self.v, self.v.work
        bare = work in ("wl_line", "wl_rect", "wl_member")
        free = {tuple(q) for q, f in self.nodes.values() if f}      # en azul, lo que aún se puede mover
        loose = {k for k, (a, b, _m) in self.lines.items() if tuple(a) in free or tuple(b) in free}
        for k, (a, b, has) in self.lines.items():
            if k in self.sel:
                line([a, b], ACCENT, 3.4)
            elif self.hov == ("wl_line", k):
                line([a, b], RI.STRONG, 3.0)
            elif not has or self.nodes:
                line([a, b], T.TECH if k in loose else T.TEXT_STRONG, 1.8)
            elif bare:
                line([a, b], T.EDGE_HOVER, 1.0, Qt.DashLine)
        if bare or not any(m for _a, _b, m in self.lines.values()):
            for q in {tuple(round(c, 6) for c in q): q for q in self.points()}.values():
                dot(q, T.TECH if tuple(q) in free else RI.STRONG, 3.4)
        for pts in self.arcs if self.nodes else ():
            line(pts, T.TEXT_STRONG, 1.4)
        for k in self.psel & set(self.nodes):
            dot(self.nodes[k][0], ACCENT, 6.0)
        for k in self.sel if self.dims else ():
            if k in self.lines and len(self.sel) <= 6:
                a, b, _m = self.lines[k]
                v._tag(p, cam, w, h, [(s + t) / 2 for s, t in zip(a, b)], _n(math.dist(a, b)))
        for pts in self.ghosts:
            line(pts, ACCENT, 1.6)
        for k, q, state in self.spots:
            here = self.hov == ("wl_spot", k)
            at, ok = GZ.project(cam, w, h, _up(q))
            if ok[0]:
                p.setPen(QPen(QColor(RI.STRONG if here else ACCENT), 2.4 if here else 1.6))
                c = QColor(ACCENT if state == "on" else T.CHROME)
                c.setAlpha(255 if state else 150)
                p.setBrush(c)
                r = 7.0 if state != "done" else 5.0
                at = QPointF(*map(float, at[0]))
                p.drawEllipse(at, r, r) if state != "done" else p.drawRect(int(at.x() - r), int(at.y() - r), int(2 * r), int(2 * r))
        if self.hov and self.hov[0] in ("wl_body", "wl_seam") and v.shown:
            if self.hov[0] == "wl_body":
                for e, ln in zip(v.shown.edges, v.shown.lines):
                    if e.get("body") == self.hov[1]:
                        line(ln, RI.STRONG, 1.4)
            else:
                for s in self.seams:
                    for ln in s["lines"] if s["key"] == self.hov[1] else ():
                        line(ln, RI.STRONG, 3.0)
        for q, text, color in self.tags:
            v._tag(p, cam, w, h, q, text, color)
        if work not in DRAW:
            return
        n = self.now
        if self.plane is not None and (n or self.last is not None):
            self._sheet(p, cam, w, h, self.last if self.last is not None else n["p"])
        if self.last is not None:
            dot(self.last, RI.STRONG, 4.0)
            if n:
                col = AXIS[n["axis"]] if n["axis"] >= 0 else RI.STRONG
                if work == "wl_line":
                    line([self.last, n["p"]], col, 2.2)
                else:
                    a, b = self.last, n["p"]
                    k = next((k for k in (2, 1, 0) if abs(a[k] - b[k]) < 1e-9), 2)
                    i, j = [c for c in range(3) if c != k]
                    c1, c2 = list(a), list(a)
                    c1[i], c2[j] = b[i], b[j]
                    line([a, c1, b, c2, a], RI.STRONG, 2.0)
        if n:
            dot(n["p"], T.SNAP if n["say"] in ("Punto", "Medio", "En la línea") else RI.STRONG, 4.5)
            much = v._typed + "▏" if v._typed else self.measure()[1]
            text = " · ".join(t for t in (much, n["say"], PLANES[self.plane] if self.plane is not None else "") if t)
            if text:
                v._tag(p, cam, w, h, n["p"], text, AXIS[n["axis"]] if n["axis"] >= 0 else None)

    def _sheet(self, p, cam, w, h, at) -> None:
        """Un trozo del plano en el que se dibuja, alrededor del último punto."""
        from forms_canvas import AXIS
        i, j = [k for k in range(3) if k != self.plane]
        r = 70 * self.v._scale(self.v.layout3d.active, np.array(at, float))
        pts = []
        for a, b in ((-r, -r), (r, -r), (r, r), (-r, r)):
            q = list(at)
            q[i], q[j] = q[i] + a, q[j] + b
            pts.append(_up(q))
        xy, ok = GZ.project(cam, w, h, np.array(pts))
        if ok.all():
            c = QColor(AXIS[self.plane])
            p.setPen(QPen(c, 1.2))
            c.setAlpha(38)
            p.setBrush(c)
            p.drawPolygon(QPolygonF([QPointF(*map(float, q)) for q in xy]))
            p.setBrush(Qt.NoBrush)


def _up(q):
    from forms_canvas import UP
    return UP @ np.array(q, float)


def _along(a, e, o, u) -> float | None:
    """A cuánto de `a`, por la recta de dirección `e`, pasa más cerca el rayo (o, u)."""
    c = float(e @ u)
    k = 1 - c * c
    if k < 1e-6:
        return None
    r = np.array(o, float) - a
    return float((r @ e - c * (r @ u)) / k)


def _n(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")
