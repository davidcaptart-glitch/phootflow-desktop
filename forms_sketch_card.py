"""El croquis abierto en su sitio (D-508, lámina `forms_arrastrar.png`): la pieza se atenúa, su plano se marca y sus líneas, cotas y restricciones se tocan ahí
mismo. Azul = con medida; amarillo a rayas = todavía se mueve. Lo que se puede y lo que cede lo dice `forms.sketch_edit`.

Lo que se cambia va a la receta al momento, un paso de deshacer cada vez, y la pieza se rehace. «Cancelar» deja el croquis como estaba al abrirlo (y Ctrl+Y lo
recupera). Todo lo que hace falta desde fuera está en `SketchMixin`: `open_sketch`, `finish_sketch`, `cancel_sketch`, `sketch_constrain`, `sketch_dim`…
"""
from __future__ import annotations

import copy
import itertools
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import forms_grip as GP
import settings_link as SL
import render_icons as RI
import theme as T
from forms import doc as D
from forms import draft as DR
from forms import params as PA
from forms import sketch_curves as SC
from forms import sketch_edit as SE
from sketch2d import geom as GE
from sketch2d import model as M
from textos import claro

tr = SL.tr
DRAWS = ("line", "rect", "circle", "arc", "polygon")
TOUCH = ("trim", "round")                                      # las dos de «Retocar»
KEEP = ("select", *DRAWS, *TOUCH)                              # con estas en la mano el croquis sigue abierto
GLYPH = {"horizontal": "–", "vertical": "|", "parallel": "∥", "perpendicular": "⊥", "tangent": "T", "equal": "=", "midpoint": "M", "concentric": "◎",
         "symmetric": "S", "fixed": "", "coincident": "•", "point_on": "×"}
DIM = "#434854"                                                # la pieza, atenuada
STEP = 1.0                                                     # mm: el imán al tirar
NEAR = 9                                                       # px


def sketches_at(part: dict, face: dict) -> str:
    """El croquis del que sale una cara: el de la última operación que la hizo, si sale de alguno."""
    ids = [f["id"] for f in part["features"]]
    mine = sorted({n.split("/", 1)[0] for n in face.get("names") or []} & set(ids), key=ids.index, reverse=True)
    for k in mine:
        f = D.get(part, k)
        got = [k] if f["type"] == "sketch" else D.sketches_of(f)
        if got and got[0] in ids:
            return got[0]
    return ""


def polyline(sk: dict, e: dict) -> list:
    c = GE.curve(sk, e)
    n = 1 if e["type"] == "line" else min(400, max(64, 16 * (len(c.breaks()) + 1))) if e["type"] == "bspline" else 64
    return [tuple(map(float, c.point(c.t0 + (c.t1 - c.t0) * k / n))) for k in range(n + 1)]


TURNS = itertools.count(1)       # cada croquis que se enseña, con su número: no se repite de una capa a otra


class Layer:
    """Lo del croquis abierto encima del lienzo."""

    def __init__(self, canvas, view, fid: str, frame: dict):
        self.c, self.v, self.fid, self.frame = canvas, view, fid, frame
        self.where = {"kind": "plane", "frame": frame, "ref": None, "names": [], "sketch": fid}
        self.on: list[str] = []                                # lo elegido: entidades, cotas y restricciones
        self.hov, self.typed, self.tags = "", "", {}
        self.spot: dict = {}                                   # {elipse o curva libre: por dónde se ha tocado}: ahí va su asa
        self.held: dict | None = None                          # lo que se está arrastrando
        self.turn = 0                                          # cuántas veces ha cambiado lo que se ve
        self.moved: set | None = None                          # al arrastrar, lo único que cambia: lo demás no se vuelve a calcular ni a pintar
        self.shown_dims: set = set()
        self.set({**M.new_sketch()}, None)

    def set(self, sk: dict, rep, moved: set | None = None) -> None:
        """El croquis que se ve. `moved` = lo que ha cambiado respecto a lo de antes de tirar (`still`)."""
        self.sk, self.rep, self.moved = sk, rep, moved
        self.turn = next(TURNS)
        self.ents = {e["id"]: e for e in sk["entities"]}
        old = self.base if moved is not None else {}
        self.lines = {e["id"]: polyline(sk, e) if e["id"] not in old or e["id"] in moved else old[e["id"]] for e in sk["entities"] if e["type"] != "point"}
        self._flat = None
        self.free = set(rep.free) | set(rep.loose) if rep else set()
        ids = {*self.ents, *(c["id"] for k in ("dims", "constraints") for c in sk[k])}
        self.on = [k for k in self.on if k in ids]
        self.hov = self.hov if self.hov in ids else ""

    # --- sitios
    def up(self, pts) -> np.ndarray:
        return self.c._lift(self.frame, pts)

    def _pane(self, x, y):
        i = self.c.layout3d.at(x, y, self.c.width(), self.c.height())
        if i is None:
            return None
        a, b, w, h = self.c._rect(i)
        return i, self.c.layout3d.cams[i], w, h, np.array([x - a, y - b])

    def px(self, cam, w, h, pts) -> np.ndarray | None:
        from forms_canvas import GZ, UP
        q, ok = GZ.project(cam, w, h, self.up(pts) @ UP.T)
        return q if ok.all() else None

    def on_plane(self, x, y):
        from forms import gestures as G
        ray = self.c._part_ray(x, y)
        return G.on_plane(self.frame, *ray) if ray else None

    def pulled_to(self, x, y):
        """Lo mismo, desde la vista donde se cogió, aunque el ratón se salga de ella. None = más allá del horizonte."""
        from forms_canvas import TO
        i = self.held["pane"]
        a, b, w, h = self.c._rect(i)
        o, v = self.c.layout3d.cams[i].ray(x - a, y - b, w, h)
        o, v = TO @ o, TO @ v
        n = np.cross(self.frame["x"], self.frame["y"])
        k = float(v @ n)
        s = float((np.array(self.frame["o"], float) - o) @ n) / k if abs(k) > 1e-9 * float(np.linalg.norm(v)) else -1.0
        if s <= 0:
            return None
        q = o + v * s - np.array(self.frame["o"], float)
        return float(q @ np.array(self.frame["x"], float)), float(q @ np.array(self.frame["y"], float))

    def hit(self, x, y) -> str:
        """Lo que se toca: un rótulo, un punto o una línea."""
        got = self._pane(x, y)
        if got is None:
            return ""
        i, cam, w, h, at = got
        for box, k in reversed(self.tags.get(i, ())):
            if box.contains(QPointF(*map(float, at))):
                return k
        if self._flat is None:                                 # todo de una vez: (tramos, de quién es cada uno)
            a, b, who = [], [], []
            for k, e in enumerate(self.sk["entities"]):
                ln = [e["p"], e["p"]] if e["type"] == "point" else self.lines[e["id"]]
                a += ln[:-1]
                b += ln[1:]
                who += [k] * (len(ln) - 1)
            self._flat = self.up(a), self.up(b), np.array(who, int), np.array([4.0 * (e["type"] == "point") for e in self.sk["entities"]])
        from forms_canvas import GZ, UP
        a, b, who, less = self._flat
        if not len(who):
            return ""
        (p, ok), (q, on) = (GZ.project(cam, w, h, x @ UP.T) for x in (a, b))
        u = q - p
        t = np.clip(((at - p) * u).sum(1) / np.maximum((u * u).sum(1), 1e-12), 0, 1)
        d = np.linalg.norm(p + u * t[:, None] - at, axis=1) - less[who]      # un punto gana a la línea que acaba en él
        d[~(ok & on)] = math.inf
        k = int(np.argmin(d))
        return self.sk["entities"][who[k]]["id"] if d[k] < NEAR else ""

    def marks(self) -> list:
        """Puntos a los que se pega lo que se dibuja, además de los de siempre."""
        out = []
        for e in self.sk["entities"]:
            if e["type"] == "line":
                a, b = M.xy(self.sk, e["a"]), M.xy(self.sk, e["b"])
                out += [("end", a), ("end", b), ("mid", ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))]
            elif e["type"] in SE.ROUND:
                out.append(("center", M.xy(self.sk, e["c"])))
        return out

    # --- tirar
    def press(self, x, y) -> bool:
        """Coge lo que hay debajo. False = no hay nada suyo: el ratón mueve la vista."""
        if self.held:                                          # había quedado cogido, con una medida a medio escribir
            self.drop()
        k = self.hit(x, y)
        if self.c.work != "select" or k not in self.ents:
            return False
        self.held = {"id": k, "at": self.on_plane(x, y), "drag": None, "got": None, "was": (self.sk, self.rep), "dead": False, "xy": (x, y), "free": False, "pane": self.c.layout3d.at(x, y, self.c.width(), self.c.height())}
        return True

    def move(self, x, y, free: bool) -> None:
        """Tira hasta ahí; `free` = sin imán (Ctrl)."""
        H = self.held
        if H is None or H["dead"] or self.typed:
            return
        if H["drag"] is None and (abs(x - H["xy"][0]) + abs(y - H["xy"][1]) < 5 or self.v.busy and not self.v._typed):
            return
        p = self.pulled_to(x, y)
        if p is None or H["at"] is None:
            return
        if H["drag"] is None:
            try:
                H["drag"] = SE.Drag(self.v.part, self.fid, H["id"], self.v.s.doc["params"], H["at"])
            except (SE.SketchError, PA.ParamError) as e:
                H["dead"] = True
                self.c.said.emit(claro(e))
                return
            self.on = [H["id"]]
            self.base, self.shown_dims, H["turn"] = self.lines, set(), self.turn
        D_, a = H["drag"], H["at"]
        t = D_.pulled(a, p)
        H["free"] = free or not self.c.magnet
        got = H["got"] = D_.to(t, 0.0 if H["free"] else STEP)
        self.set(got.sk, self.rep, SE.touched(H["drag"].full, got.sk))
        self.v.sketch_pulling(got)
        self.c._tell()
        self.c.update()

    def release(self) -> None:
        H = self.held
        if H is None or self.typed:                            # se está escribiendo la medida: Intro la pone y Esc lo deja
            return
        self.held = None
        if H["drag"] is None:
            if not H["dead"]:
                self.click(*H["xy"], False)
            return
        self._put(H, H["got"])

    def _put(self, H: dict, got) -> None:
        """Lo arrastrado, a la receta: un solo paso."""
        name = {"point": "Mover un punto", "line": "Mover una línea", "ellipse": "Cambiar una elipse", "bspline": "Cambiar una curva"}.get(H["drag"].kind, "Cambiar un radio")
        self.sk, self.rep = H["was"]
        self.v.sketch_pulled(name, got, H["drag"].full)

    def drop(self) -> bool:
        """Suelta sin cambiar nada: queda como antes de tirar."""
        H, self.held, self.typed = self.held, None, ""
        if H is None:
            return False
        self.set(*H["was"])
        self.v.sketch_pulling(None)
        self.c._tell()
        self.c.update()
        return True

    # --- ratón: lo llama el lienzo; True = es suyo
    def look(self, x, y) -> None:
        k = self.hit(x, y)
        soft = self.ents.get(k, {}).get("type") in SC.GRIPS
        if soft:
            self.spot[k] = self.on_plane(x, y) or self.spot.get(k)
            self.c.update()
        if k != self.hov:
            self.hov = k
            self.c.setCursor(Qt.PointingHandCursor if k else Qt.ArrowCursor)
            self.c.update()

    def click(self, x, y, add: bool) -> None:
        k, tool = self.hit(x, y), self.c.work
        if tool == "trim":
            p = self.on_plane(x, y)
            if k in self.lines and p:
                self.v.sketch_trim(k, p)
            else:
                self.c.said.emit("Toca el trozo de línea que sobra")
            return
        if tool == "round":
            if self.ents.get(k, {}).get("type") == "point":
                self.v.sketch_round(k)
            else:
                self.c.said.emit("Toca una esquina donde se junten dos líneas")
            return
        self.typed = ""
        if self.ents.get(k, {}).get("type") in SC.GRIPS:
            self.spot[k] = self.on_plane(x, y)
        self.on = ([q for q in self.on if q != k] + [k] * (k not in self.on) if k else self.on) if add else [k] * bool(k)
        self.c._tell()
        self.c.update()
        self.v.sketch_chosen()

    # --- teclado
    def key(self, e) -> bool:
        """Las teclas que son del croquis. Con una herramienta de dibujo en la mano, solo cerrar."""
        t, k = e.text(), e.key()
        enter = k in (Qt.Key_Return, Qt.Key_Enter)
        busy = self.c.draft is not None or bool(self.c._typed)
        if self.c.work in DRAWS:
            if enter and not busy:
                self.v.finish_sketch()
                return True
            return False
        if self.held and self.held["drag"] and (k == Qt.Key_Escape or enter and self.typed):
            if k == Qt.Key_Escape:
                self.drop()
                return True
            H, text = self.held, self.typed
            try:
                v = self.v.read(text)
                got = H["drag"].typed(v, PA.number(v, self.v._vals()))
            except (SE.SketchError, PA.ParamError, ValueError) as err:
                self.c.said.emit(claro(err))
                return True
            self.held, self.typed = None, ""
            self._put(H, got)
            return True
        if k == Qt.Key_Escape:
            if self.typed:
                self.typed = ""
            elif self.c.work != "select":
                self.c.toolWanted.emit("select")
            elif self.on:
                self.on = []
                self.v.sketch_chosen()
            else:
                self.v.cancel_sketch()
                return True
        elif enter:
            if not self.typed:
                self.v.finish_sketch()
                return True
            text, self.typed = self.typed, ""
            self.v.sketch_typed(text)
        elif k == Qt.Key_Backspace and self.typed:
            self.typed = self.typed[:-1]
        elif t and t in "0123456789,.-" and self.target():
            self.typed += t
        else:
            return False
        self.c._tell()
        self.c.update()
        return True

    def target(self) -> str:
        """A qué se le pone lo que se escriba: la cota, la línea, el círculo o el punto elegido."""
        k = self.on[0] if len(self.on) == 1 else ""
        return k if k in self.ents or any(d["id"] == k for d in self.sk["dims"]) else ""

    def measure(self) -> tuple[str, str]:
        return (self.lead_name(), self.typed + "▏") if self.typed else ("", "")

    def lead_name(self) -> str:
        """Cómo se llama lo que cambiaría al escribir para lo elegido."""
        k = self.target()
        if self.held and self.held["drag"]:
            d = self.held["drag"].lead
            return SE.name_of(self.sk, d) if d else "Medida"
        d = next((d for d in self.sk["dims"] if d["id"] == k), None)
        if d is None and k:
            try:
                d = SE.Drag(self.v.part, self.fid, k, self.v.s.doc["params"], self.spot.get(k)).lead
            except (SE.SketchError, PA.ParamError):
                d = None
        return SE.name_of(self.sk, d) if d else "Medida"

    # --- pintar
    def color(self, eid: str) -> str:
        return T.SNAP if eid in self.free else T.TECH

    def over(self, p, cam, w, h, line, dot) -> None:
        from forms_canvas import MARK as ACCENT
        i = next((k for k, c in enumerate(self.c.layout3d.cams) if c is cam), 0)
        self._plane(p, cam, w, h)
        H = self.held if self.held and self.held["drag"] else None
        if H:
            m = self.moved or set()
            was = H["drag"].full
            self.c.still(p, cam, w, h, ("croquis", H["turn"], frozenset(m), self.c.shown), lambda q: self._still(q, cam, w, h, m, was))
        else:
            m = {self.hov, *self.on}                           # lo tocado y lo elegido, encima de lo demás
            self.c.still(p, cam, w, h, ("reposo", self.turn), lambda q: self._rest(q, cam, w, h, i))
        for eid, ln in self.lines.items():
            if eid in m:
                self._curve(line, eid, ln, eid in self.on, eid == self.hov)
        for e in self.sk["entities"]:
            if e["type"] == "point" and e["id"] in m:
                on = e["id"] in self.on or e["id"] == self.hov
                self._ring(p, cam, w, h, e["p"], ACCENT if e["id"] in self.on else RI.STRONG if on else self.color(e["id"]), 5.5 if on else 4.5)
        dims = [d for d in self.sk["dims"] if d["id"] in m and d.get("driving")]
        marks = not H and any(c["id"] in m for c in self.sk["constraints"])
        if dims or marks:
            mid = self._mid(cam, w, h, self.base if H else self.lines)
            for d in dims:
                self._dim(p, cam, w, h, d, mid, [], d["id"] in self.on, d["id"] == self.hov)
            if marks:
                self._badges(p, cam, w, h, mid, [], m)
        if H:
            return
        self._grip(p, cam, w, h)
        hint = self.hint()
        if hint:
            self._label(p, w, h, self.px(cam, w, h, [self._middle(hint[0])]), hint[1], T.SNAP, up=26)

    def _curve(self, line, eid: str, ln, on: bool = False, hov: bool = False) -> None:
        from forms_canvas import MARK as ACCENT
        style = Qt.DotLine if self.ents[eid].get("construction") else Qt.DashLine if eid in self.free else Qt.SolidLine
        q = self.up(ln)
        line(q, T.CHROME, 5.0 if on else 4.2)
        line(q, ACCENT if on else RI.STRONG if hov else self.color(eid), 3.2 if on or hov else 2.4, style)

    def _rest(self, p, cam, w, h, i: int) -> None:
        """El croquis sin nada tocado ni elegido, y dónde queda cada rótulo."""
        tags = self.tags[i] = []
        for eid, ln in self.lines.items():
            self._curve(lambda pts, *a: self.c.many(p, cam, w, h, [pts], *a), eid, ln)
        for e in self.sk["entities"] if len(self.ents) < 600 else ():
            if e["type"] == "point":
                self._ring(p, cam, w, h, e["p"], self.color(e["id"]), 4.5)
        mid = self._mid(cam, w, h, self.lines)
        for d in self.sk["dims"]:
            if d.get("driving"):
                self._dim(p, cam, w, h, d, mid, tags)
        if len(self.sk["constraints"]) <= 80:
            self._badges(p, cam, w, h, mid, tags)

    def _mid(self, cam, w, h, lines: dict) -> np.ndarray:
        """El centro de la forma en la pantalla: las cotas van hacia fuera de él."""
        q = self.px(cam, w, h, [ln[len(ln) // 2] for ln in lines.values()]) if lines else None
        return q.mean(axis=0) if q is not None else np.array([w / 2, h / 2])

    def _still(self, p, cam, w, h, moved: set, was: dict) -> None:
        """Lo que no se mueve al arrastrar: la pieza y la forma de antes, y los puntos y las cotas de lo demás."""
        GP.before(self.c, p, cam, w, h)
        lines = [self.up(ln) for ln in self.base.values()]
        self.c.many(p, cam, w, h, lines, T.CHROME, 4.0)
        self.c.many(p, cam, w, h, lines, RI.STRONG, 1.6, Qt.DashLine)
        if len(self.ents) < 600:
            for e in was["entities"]:
                if e["type"] == "point" and e["id"] not in moved:
                    self._ring(p, cam, w, h, e["p"], self.color(e["id"]), 4.5)
        mid = self._mid(cam, w, h, self.base)
        for d in was["dims"]:
            if d.get("driving") and d["id"] not in moved:
                self._dim(p, cam, w, h, d, mid, [])

    def dirs(self, cam, w, h, eid: str, at) -> list:
        """Hacia dónde tira en la pantalla, desde el punto `at` del croquis."""
        e = self.ents[eid]
        if e["type"] in ("point", "bspline"):
            u = ((1.0, 0.0), (0.0, 1.0))
        elif e["type"] == "ellipse":
            u = (self.held["drag"].grip.dir if self.held and self.held["drag"] else SC.EllipseGrip(self.sk, e, at).dir,)
        elif e["type"] == "line":
            a, b = M.xy(self.sk, e["a"]), M.xy(self.sk, e["b"])
            u = ((-(b[1] - a[1]), b[0] - a[0]),)
        else:
            c = M.xy(self.sk, e["c"])
            u = ((at[0] - c[0], at[1] - c[1]),)
        out = []
        for v in u:
            n = max(math.hypot(*v), 1e-12)
            q = self.px(cam, w, h, [at, (at[0] + v[0] / n * 1e-2, at[1] + v[1] / n * 1e-2)])
            if q is not None:
                out.append(tuple(q[1] - q[0]))
        return out

    def _grip(self, p, cam, w, h) -> None:
        """El asa de lo que se toca o está elegido."""
        from forms_canvas import MARK as ACCENT
        if self.c.work != "select":
            return
        k = self.hov if self.hov in self.ents else self.on[0] if len(self.on) == 1 and self.on[0] in self.ents else ""
        if k:
            at = self._middle(k)
            if self.ents[k]["type"] in SC.GRIPS:
                at = GE.curve(self.sk, self.ents[k]).nearest(self.spot.get(k) or at)[1]
            q = self.px(cam, w, h, [at])
            if q is not None:
                GP.paint(p, q[0], ACCENT, "over" if k == self.hov else "", self.dirs(cam, w, h, k, at))

    def top(self, p, cam, w, h) -> None:
        """Lo último, por encima de todo: el asa cogida y su medida."""
        from forms_canvas import MARK as ACCENT, GZ
        H = self.held
        if H is None or H["drag"] is None:
            return
        at = H["drag"].grip.grip(self.sk) if H["drag"].grip else self._middle(H["id"])
        q = self.px(cam, w, h, [at])
        got = H["got"]
        if q is None or got is None:
            return
        GP.paint(p, q[0], ACCENT, "held", self.dirs(cam, w, h, H["id"], at), bool(got.why))
        if self.typed:
            text = self.typed + "▏"
        elif got.value is not None:
            text = got.pre + GZ.show(got.value)
        else:
            text = f"{GZ.show(at[0], '')} · {GZ.show(at[1])}"
        sub = [] if H["free"] else [tr("Imán: 1 mm")]
        if H["drag"].kind == "bspline":
            sub.insert(0, tr("Largo") + " " + GZ.show(GE.curve(self.sk, self.ents[H["id"]]).length()))
        elif H["drag"].kind == "ellipse":
            sub.insert(0, self.lead_name())
        GP.label(p, w, h, q[0], text, ACCENT, " · ".join(sub), got.why)

    def hint(self) -> tuple[str, str] | None:
        """Junto a lo que aún se mueve: qué hacer con ello."""
        loose = [k for k in self.lines if k in self.free and not self.ents[k].get("construction")]
        k = next((k for k in (self.hov, *self.on) if k in loose), loose[0] if len(loose) == 1 and not self.on else "")
        free = k and self.ents[k]["type"] == "bspline"
        return (k, tr("Sin medida: tira de ella") if free else tr("Sin medida: tira de ella o escríbela")) if k and not self.typed and self.c.work == "select" else None

    def _middle(self, eid: str):
        e = self.ents.get(eid)
        if e is None or e["type"] == "point":
            return e["p"] if e else (0.0, 0.0)
        ln = self.lines[eid]
        return tuple((np.array(ln[0]) + ln[-1]) / 2) if e["type"] == "line" else ln[len(ln) // (8 if e["type"] == "circle" else 2)]

    def _plane(self, p, cam, w, h) -> None:
        """El plano del croquis, a puntos: lo que ocupa, y la pieza vista desde él."""
        pts = [q for ln in self.lines.values() for q in ln] + [e["p"] for e in self.sk["entities"] if e["type"] == "point"]
        if self.c.shown is not None and len(self.c.shown.pos):
            o, a, b = (np.array(self.frame[k], float) for k in "oxy")
            r = np.array([self.c.shown.pos.min(axis=0), self.c.shown.pos.max(axis=0)])
            for x in r[:, 0]:
                for y in r[:, 1]:
                    for z in r[:, 2]:
                        v = np.array([x, y, z]) - o
                        pts.append((float(v @ a), float(v @ b)))
        if not pts:
            return
        lo, hi = np.min(pts, axis=0), np.max(pts, axis=0)
        m = max(0.12 * float((hi - lo).max()), 1.0)
        q = self.px(cam, w, h, [(lo[0] - m, lo[1] - m), (hi[0] + m, lo[1] - m), (hi[0] + m, hi[1] + m), (lo[0] - m, hi[1] + m)])
        if q is None:
            return
        soft = QColor(T.TECH)
        soft.setAlpha(18)
        p.setBrush(soft)
        p.setPen(QPen(QColor(T.TECH), 1.4, Qt.DotLine))
        p.drawPolygon(QPolygonF([QPointF(*map(float, v)) for v in q]))
        p.setBrush(Qt.NoBrush)

    def _ring(self, p, cam, w, h, at, color, r) -> None:
        q = self.px(cam, w, h, [at])
        if q is not None:
            p.setPen(QPen(QColor(color), 2.2))
            p.setBrush(QColor(T.CHROME))
            p.drawEllipse(QPointF(*map(float, q[0])), r, r)

    def _label(self, p, w, h, q, text: str, color, on: bool = False, up: float = 0.0) -> QRectF | None:
        if q is None:
            return None
        wide = p.fontMetrics().horizontalAdvance(text) + 16
        x, y = min(max(float(q[0][0]), wide / 2 + 4), w - wide / 2 - 4), min(max(float(q[0][1]) - up, 16), h - 16)
        box = QRectF(x - wide / 2, y - 12, wide, 24)
        p.setPen(QPen(QColor(color), 2.0 if on else 1.3))
        p.setBrush(QColor(T.CHROME))
        p.drawRoundedRect(box, 5, 5)
        p.setPen(QColor(RI.STRONG if on else color))
        p.drawText(box, Qt.AlignCenter, text)
        return box

    def dim_text(self, d: dict) -> str:
        from forms_canvas import GZ
        v = SE.measure(self.sk, d)
        if d["type"] == "angle":
            return GZ.show(math.degrees(v or 0.0), "°").replace(" °", "°")
        return {"diameter": "Ø ", "radius": "R "}.get(d["type"], "") + GZ.show(v or 0.0)

    def dim_much(self, d: dict) -> str:
        """Solo el número, como se escribe en el panel."""
        v = SE.measure(self.sk, d) or 0.0
        return f"{math.degrees(v) if d['type'] == 'angle' else v:.4f}".rstrip("0").rstrip(".").replace(".", ",")

    def _moving(self, d: dict) -> bool:
        """¿Es una de las cotas que cambian con lo que se está tirando?"""
        was = self.held["drag"].full if self.held and self.held["drag"] else None
        return was is not None and abs((SE.measure(self.sk, d) or 0.0) - (SE.measure(was, d) or 0.0)) > 1e-6

    def _dim(self, p, cam, w, h, d: dict, mid, tags, on: bool = False, hov: bool = False) -> None:
        """Una cota, con sus líneas de referencia fuera de la forma."""
        from forms_canvas import MARK as ACCENT
        col = ACCENT if on or self._moving(d) else RI.STRONG if hov else T.TECH
        text = self.typed + "▏" if on and self.typed else self.dim_text(d)
        E = [self.ents[i] for i in d["of"]]
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(col), 1.3))
        if E[0]["type"] in SE.ROUND:
            c, ln = M.xy(self.sk, E[0]["c"]), self.lines[E[0]["id"]]
            r = M.radius(self.sk, E[0])
            a = ln[len(ln) // 8] if E[0]["type"] == "circle" else ln[len(ln) // 2]
            b = (2 * c[0] - a[0], 2 * c[1] - a[1]) if d["type"] == "diameter" else c
            q = self.px(cam, w, h, [b, a])
            if q is None or r <= 0:
                return
            u = (q[1] - q[0]) / max(float(np.linalg.norm(q[1] - q[0])), 1e-9)
            end = q[1] + u * 24
            p.drawLine(QPointF(*map(float, q[0])), QPointF(*map(float, end)))
            box = self._label(p, w, h, [end + u * 14], text, col, on)
        else:
            if len(E) == 1:
                a, b = M.xy(self.sk, E[0]["a"]), M.xy(self.sk, E[0]["b"])
            elif all(e["type"] == "point" for e in E):
                a, b = E[0]["p"], E[1]["p"]
            else:                                              # a una línea: por su perpendicular
                one, ln = (E[0], E[1]) if E[1]["type"] == "line" else (E[1], E[0])
                a = one["p"] if one["type"] == "point" else M.xy(self.sk, one["a"])
                s, e = (np.array(M.xy(self.sk, ln[k])) for k in "ab")
                b = tuple(s + (e - s) * float((np.array(a) - s) @ (e - s)) / max(float((e - s) @ (e - s)), 1e-12))
            q = self.px(cam, w, h, [a, b])
            if q is None:
                return
            v = q[1] - q[0]
            n = np.array([-v[1], v[0]]) / max(float(np.linalg.norm(v)), 1e-9)
            m = (q[0] + q[1]) / 2
            n = n if float((m - mid) @ n) >= 0 else -n
            s, e = q[0] + n * 34, q[1] + n * 34
            for x, y in ((q[0] + n * 6, q[0] + n * 40), (q[1] + n * 6, q[1] + n * 40), (s, e)):
                p.drawLine(QPointF(*map(float, x)), QPointF(*map(float, y)))
            box = self._label(p, w, h, [(s + e) / 2], text, col, on)
        if box:
            tags.append((box, d["id"]))

    def _badges(self, p, cam, w, h, mid, tags, only: set | None = None) -> None:
        """Una marca por restricción, junto a lo que sujeta y por dentro de la forma. `only` = esas, tocadas o elegidas."""
        many: dict[str, int] = {}
        for c in self.sk["constraints"]:
            at = c["of"][0]
            if at not in self.ents:
                continue
            q = self.px(cam, w, h, [self._middle(at)])
            if q is None:
                continue
            k = many[at] = many.get(at, 0) + 1
            if only is not None and c["id"] not in only:
                continue
            v = mid - q[0]
            v = v / max(float(np.linalg.norm(v)), 1e-9)
            if self.ents[at]["type"] == "point":
                v = -v
            at2 = q[0] + v * 18 + np.array([20.0 * (k - 1), 0.0])
            on = only is not None
            box = QRectF(float(at2[0]) - 9, float(at2[1]) - 9, 18, 18)
            p.setPen(QPen(QColor(RI.STRONG if on else T.EDGE), 1.4))
            p.setBrush(QColor(T.CHROME))
            p.drawRoundedRect(box, 4, 4)
            col = QColor(RI.STRONG if on else T.TECH if c["type"] == "fixed" else T.TEXT_STRONG)
            p.setPen(QPen(col, 1.6))
            if c["type"] == "fixed":
                anchor(p, box)
            else:
                p.drawText(box, Qt.AlignCenter, GLYPH.get(c["type"], "?"))
            tags.append((box, c["id"]))


def anchor(p, box: QRectF) -> None:
    """Un ancla: «Fija»."""
    x, y = box.center().x(), box.center().y()
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(x, y - 4), 1.6, 1.6)
    p.drawLine(QPointF(x, y - 2.4), QPointF(x, y + 5))
    p.drawLine(QPointF(x - 2.6, y - 0.6), QPointF(x + 2.6, y - 0.6))
    q = QPainterPath(QPointF(x - 5, y + 1.6))
    q.quadTo(QPointF(x - 4, y + 5.4), QPointF(x, y + 5.4))
    q.quadTo(QPointF(x + 4, y + 5.4), QPointF(x + 5, y + 1.6))
    p.drawPath(q)


# ---------------------------------------------------------------------------------------------- la barra de arriba y el panel
class Head(QFrame):
    """«Croquis 1 · Cancelar · Terminar», encima del lienzo."""

    def __init__(self, host, view):
        from forms_panels import button
        super().__init__(host)
        self.setObjectName("fmFloat")
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 4, 5, 4)
        h.setSpacing(6)
        self.name = QLabel()
        self.name.setStyleSheet(f"color: {T.TECH}; font-weight: 700;")
        h.addWidget(self.name)
        self.no = button("Cancelar", view.cancel_sketch, "Deja el croquis como estaba al abrirlo (Esc)")
        self.yes = button("Salir del croquis", view.finish_sketch, "Guarda el croquis y vuelve a la pieza (Intro)", True)
        self.front = button("De frente", view.sketch_front, "Vuelve a mirar el croquis de frente, si lo has girado (Ctrl+8)")
        h.addWidget(self.front)
        h.addWidget(self.no)
        h.addWidget(self.yes)
        self.hide()

    def put(self, text: str) -> None:
        self.name.setText(text)
        self.setVisible(bool(text))
        self.adjustSize()


def fill(ui) -> None:
    """El panel con el croquis abierto: sus medidas, si falta alguna, sus restricciones y lo que se le puede poner a lo elegido."""
    from forms_panels import button, label
    v, L = ui.v, ui.v.v.open
    if L is None:
        return
    import forms_sketch_place as SPL
    p, sk, rep = ui.p_lay, L.sk, L.rep
    ui.p_lay.addWidget(label(v.op_name(L.fid).upper(), "fmLbl"))
    if SPL.linked(v, L.fid):
        p.addWidget(label(SPL.linked(v, L.fid), "fmHint"))
    for d in sk["dims"]:
        if d.get("driving"):
            deg = d["type"] == "angle" and isinstance(d["value"], (int, float))
            ui._field(f"dim:{d['id']}", SE.name_of(sk, d), d["value"], "rad" if deg else "mm")
    n = rep.dof if rep and rep.ok else 0
    note = QFrame()
    note.setObjectName("fmNote" if n or not rep.ok else "fmFloat")
    b = QVBoxLayout(note)
    b.setContentsMargins(12, 8, 12, 8)
    b.setSpacing(2)
    if not rep.ok:
        b.addWidget(label(rep.message, "fmBad"))
    elif n:
        b.addWidget(label("Falta 1 medida" if n == 1 else f"Faltan {n} medidas", "fmBody"))
        b.addWidget(label("Lo amarillo todavía se mueve. Se puede dejar así.", "fmHint"))
    else:
        b.addWidget(label("✓  Todo con medida", "fmBody"))
    p.addWidget(note)
    rows = {}
    for c in sk["constraints"]:
        rows.setdefault(c["type"], []).append(c["id"])
    if rows:
        p.addWidget(label("RESTRICCIONES", "fmLbl"))
    ui.sk_rows = {}
    for kind, ids in rows.items():
        w = QPushButton(f"{GLYPH.get(kind) or '⚓︎'}   {tr(SE.KINDS.get(kind, kind))}   ·   {len(ids)}")
        w.setObjectName("fmPill")
        w.setToolTip(tr("Marca las del croquis. Supr quita la que elijas"))
        w.clicked.connect(lambda _=0, ids=ids: v.sketch_pick(ids))
        p.addWidget(w)
        ui.sk_rows[kind] = w
    p.addWidget(label("PONER A LO ELEGIDO", "fmLbl"))
    box = QWidget()
    g = QGridLayout(box)
    g.setContentsMargins(0, 0, 0, 0)
    g.setSpacing(5)
    ui.sk_btn = {"dim": button("Cota", v.sketch_dim, "Le pone una medida: una línea, un círculo o dos cosas (D)")}
    for k, t in SE.KINDS.items():
        ui.sk_btn[k] = button(t, lambda k=k: v.sketch_constrain(k), tr("Para") + " " + tr(SE.NEED[k]))
    for i, w in enumerate(ui.sk_btn.values()):
        g.addWidget(w, i // 2, i % 2)
    p.addWidget(box)
    p.addWidget(label("RETOCAR", "fmLbl"))
    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    for k, t, tip in (("trim", "Recortar", "Quita el trozo de línea que toques (Mayús+T)"), ("round", "Redondear", "Redondea la esquina que toques")):
        w = ui.sk_btn[k] = button(t, lambda k=k: v.set_tool("select" if v.tool == k else k), tip)
        w.setCheckable(True)
        w.setChecked(v.tool == k)
        h.addWidget(w)
    p.addWidget(box)
    p.addWidget(label("Dibuja encima con Línea, Rectángulo, Círculo, Arco o Polígono. Supr borra lo elegido; Q lo hace auxiliar."))
    enable(ui)


def enable(ui) -> None:
    """Se apaga lo que no vale para lo elegido."""
    L = ui.v.v.open
    if L is None or not getattr(ui, "sk_btn", None):
        return
    kinds = [L.ents[k]["type"] for k in L.on if k in L.ents]
    ln, pt, rd = kinds.count("line"), kinds.count("point"), sum(kinds.count(t) for t in SE.ROUND)
    n = len(kinds)
    can = {"horizontal": ln and not pt + rd or pt == n == 2, "vertical": ln and not pt + rd or pt == n == 2, "parallel": ln == n > 1, "perpendicular": ln == n > 1,
           "tangent": ln == 1 and rd and not pt or rd == n == 2, "equal": n > 1 and n in (ln, rd), "midpoint": ln == pt == 1 and n == 2, "concentric": rd and not ln and n > 1,
           "symmetric": pt == 2 and ln == 1 and n == 3, "fixed": n > 0, "coincident": pt == n == 2, "point_on": pt == 1 and n == 2, "dim": n == 1 and not pt or n == 2}
    try:
        for k, on in can.items():
            ui.sk_btn[k].setEnabled(bool(on))
    except RuntimeError:                                       # el panel se acaba de rehacer
        ui.sk_btn = {}


# ---------------------------------------------------------------------------------------------- la ventana
class SketchMixin:
    """Lo que hace la ventana de FORMS con un croquis abierto. `skt` = None, o {fid, n, base, doc}: por dónde iba lo de deshacer al abrirlo."""
    skt: dict | None = None

    def sketch_open_at(self, x: float, y: float) -> bool:
        """Doble clic en el lienzo: abre el croquis de lo que se toca. False = no hay ninguno."""
        if self.skt or self.why or self.asm:
            return False
        got = self.v.face_at(x, y)
        reg = None if got else self.v.region_at(x, y)
        fid = sketches_at(self.part, self.v.shown.faces[got[0]]) if got else reg["sketch"] if reg else ""
        if got and not fid and self.v.layout3d.mode != "quad":
            self.ui.say("Esa cara no sale de un croquis: su medida está en su operación, en el árbol")
        return bool(fid) and self.open_sketch(fid)

    def open_sketch(self, fid: str, n: int | None = None, draw: str = "", back: str = "") -> bool:
        """Abre un croquis en su sitio, de frente. False si no lo es. Uno recién creado trae `n`, los pasos que había antes de él: cancelarlo lo quita.
        `draw` = la herramienta que queda en la mano; `back` = la que lo pidió, y vuelve al salir."""
        f = next((f for f in self.part["features"] if f["id"] == fid), None)
        if f is None or f["type"] != "sketch" or self.why:
            return False
        if self.busy:
            QTimer.singleShot(80, self, lambda: self.open_sketch(fid, n, draw, back))
            return True
        if self.skt:
            if self.skt["fid"] == fid:
                return True
            self.finish_sketch()
        if fid not in ((self.s.result or {}).get("frames") or {}) or f.get("off"):
            self.ui.say("Ese croquis está apagado: actívalo antes" if f.get("off") else "Ese croquis no encuentra su sitio en la pieza: arregla antes lo que falla")
            return True
        self.skt = {"fid": fid, "n": len(self.s._undo) if n is None else n, "new": n is not None, "back": back, "base": self.s.doc, "doc": self.s.doc["id"]}
        self.sel, self.group, self.picked = fid, "", []
        if draw or self.tool not in KEEP:
            self.set_tool(draw or "select")
        self.ui.options()
        self._show()
        self._sketch_look()
        self.v.setFocus()
        if f.get("source"):
            self.ui.say("Este croquis viene de VECTOR: si luego lo actualizas desde allí, se pierde lo que cambies aquí")
        return True

    def edit_sketch(self) -> None:
        """La acción «Editar el croquis»: el elegido en el árbol, o el de la cara elegida."""
        f = self.feature()
        faces = self.v.chosen_faces()
        fid = f["id"] if f and f["type"] == "sketch" else next(iter(D.sketches_of(f)), "") if f else sketches_at(self.part, faces[0]) if len(faces) == 1 else ""
        if not fid or not self.open_sketch(fid):
            self.ui.say("Elige antes un croquis en el árbol, o una cara que salga de uno")

    def finish_sketch(self, back: bool = True) -> bool:
        """«Salir del croquis»: vuelve a la pieza, con lo hecho. Uno nuevo en el que no se ha dibujado nada no se queda. `back` = coge otra vez la herramienta que lo pidió."""
        if self.skt is None:
            return False
        if self.skt["new"] and not D.get(self.part, self.skt["fid"])["sketch"]["entities"]:
            return self.cancel_sketch()
        want = self.skt["back"] if back else ""
        fid = self._shut_sketch()
        if self.tool in KEEP and self.tool != "select":
            self.set_tool("select")
        self._show()
        if want:
            self.set_tool(want)
        elif (self.v.sketches.get(fid) or {}).get("free") and self.v.sketches[fid]["regions"]:
            self._now_push()
        return True

    def _shut_sketch(self) -> str:
        k, self.skt, self.v.open = self.skt, None, None
        fid, self.v.draft = k["fid"], None
        self.ui.draw_tools(False)
        self._sketch_look_back(k)
        self.ui.options()
        return fid

    def cancel_sketch(self) -> bool:
        """«Cancelar»: el croquis, como estaba al abrirlo. Lo quitado se puede rehacer."""
        if self.skt is None:
            return False
        if self.busy:
            self.soft.set()
            QTimer.singleShot(80, self, self.cancel_sketch)
            return True
        n, new, s, gone = self.skt["n"], self.skt["new"], self.s, 0
        while len(s._undo) > n:
            name, doc = s._undo.pop()
            s._redo.append((name, s.doc))
            s.doc = doc
            gone += 1
        self._shut_sketch()
        if self.tool != "select":
            self.set_tool("select")
        if gone:
            self._touched("Croquis sin cambios")
            self.rebuild()
            self.ui.say("El croquis se queda como estaba. Ctrl+Y recupera lo que habías cambiado" if not new else "No se ha creado el croquis" + (": Ctrl+Y lo recupera" if gone > 1 else ""))
        else:
            self._show()
        return True

    # --- enseñar
    def show_sketch(self) -> None:
        """Pone al día lo del croquis abierto con lo que dice la receta."""
        k = self.skt
        if k and (k["doc"] != self.s.doc["id"] or not any(f["id"] == k["fid"] for f in self.part["features"]) or len(self.s._undo) < k["n"]):
            self._shut_sketch()
            k = None
        self.ui.sk_head.put("" if k is None else self.op_name(k["fid"]))
        self.ui.draw_tools(k is not None)
        if k is None:
            self.v.open = None
            return
        old = self.v.open
        frame = ((self.s.result or {}).get("frames") or {}).get(k["fid"]) or (old.frame if old else None)
        if frame is None:
            self._shut_sketch()
            self.ui.sk_head.put("")
            return
        L = Layer(self.v, self, k["fid"], frame)
        if old and old.held:                                   # se está tirando: lo de fuera no le quita la mano
            return
        L.on = old.on if old else []
        L.spot = old.spot if old else {}
        L.set(*SE.look(D.get(self.part, k["fid"])["sketch"], self._vals()))
        self.v.open = L
        self.ui.place()
        self.v.update()

    def sketch_pulling(self, got) -> None:
        """Mientras se tira: la herramienta de su operación sigue al ratón, en su hilo y sin rehacer la pieza; y sus medidas, en el panel."""
        fid = self.skt["fid"]
        self.pull(fid, None if got is None else lambda p: SE.put(p, fid, got.sk, got.params))
        L = self.v.open
        self.ui.tree_live(fid, None if got is None else got.sk)
        now = {d["id"] for d in L.sk["dims"] if got is not None and d["id"] in (L.moved or ())}
        for d in L.sk["dims"]:
            if got is not None and d["id"] not in now | L.shown_dims:
                continue
            w = self.ui.fields.get(f"dim:{d['id']}")
            if w is not None and not w.hasFocus():
                w.now(L.dim_much(d) if d["id"] in now else "")
        L.shown_dims = now

    def sketch_pulled(self, name: str, got, was: dict) -> None:
        """Se ha soltado: un paso de deshacer y la pieza se rehace."""
        if got.why:
            self.ui.say(got.why)
        self.pull(self.skt["fid"], None, got.sk != was)        # lo que se veía se queda hasta que llega la pieza de verdad
        if got.sk == was:
            self.show_sketch()
            return
        self.sketch_change(name, got.sk, got.params)

    def sketch_chosen(self) -> None:
        enable(self.ui)

    def sketch_pick(self, ids) -> None:
        self.v.open.on = list(ids)
        self.v.update()
        self.v.setFocus()
        self.sketch_chosen()

    # --- cambiar
    def sketch_change(self, name: str, sk: dict, params: dict | None = None) -> bool:
        """El croquis nuevo, a la receta: un paso de deshacer, y la pieza se rehace."""
        if self.busy and not self._typed:                       # algo se está rehaciendo todavía: en cuanto acabe
            QTimer.singleShot(60, self, lambda: self.skt and self.sketch_change(name, sk, params))
            return True
        fid, L = self.skt["fid"], self.v.open
        had = {f["feature"] for f in self.s.failed}
        L.set(*SE.look(sk, self._vals() if params is None else PA.resolve({**self.s.doc["params"], **params})))
        self.v.update()

        def told():
            bad = next((f for f in self.s.failed if f["feature"] not in had), None)
            if bad:                                             # algo se apoyaba en lo que ha cambiado
                self.ui.say(f"{self.op_name(bad['feature'])}: {bad['message']}")
        ok = self.change(name, lambda p: SE.put(p, fid, sk, params), then=told, typed=True)
        if not ok:
            self.show_sketch()
        return ok

    def _sketch_try(self, name: str, fn) -> None:
        """`fn(croquis, valores)` → el nuevo, o por qué no."""
        if self.skt is None:
            self.ui.say("Abre antes un croquis: doble clic en él, en el árbol o en la pieza")
            return
        try:
            sk = fn(self.v.open.sk, self._vals())
        except (SE.SketchError, PA.ParamError) as e:
            self.ui.say(claro(e))
            return
        self.sketch_change(name, sk)

    def _on(self) -> list[str]:
        L = self.v.open
        return [k for k in L.on if k in L.ents] if L else []

    def sketch_constrain(self, kind: str) -> None:
        self._sketch_try(SE.KINDS[kind], lambda sk, vals: SE.constrain(sk, kind, self._on(), vals))

    def sketch_dim(self) -> None:
        """Una cota a lo elegido, lista para escribir otra medida."""
        def go(sk, vals):
            if not self._on():
                raise SE.SketchError("Cota: elige antes una línea, un círculo o dos cosas entre las que medir")
            out, did = SE.dimension(sk, self._on(), vals)
            self.v.open.on = [did]
            return out
        self._sketch_try("Cota", go)
        self.v.setFocus()

    def sketch_typed(self, text: str) -> None:
        """La medida escrita para lo elegido: cambia su cota o, si no tiene, se la pone."""
        L = self.v.open
        k = L.target() if L else ""
        if not k:
            return
        try:
            v = self.read(text)
            n = PA.number(v, self._vals())
            if any(d["id"] == k for d in L.sk["dims"]):
                return self.sketch_value(k, v)
            got = SE.Drag(self.part, L.fid, k, self.s.doc["params"], L.spot.get(k)).typed(v, n)
        except (SE.SketchError, PA.ParamError, ValueError) as e:
            self.ui.say(claro(e))
            return
        self.sketch_change("Cambiar una medida", got.sk, got.params)

    def sketch_value(self, did: str, value) -> None:
        self._sketch_try("Cambiar una medida", lambda sk, vals: SE.set_dim(sk, did, value, vals))

    def sketch_delete(self) -> None:
        L = self.v.open
        if not L.on:
            self.ui.say("Elige antes qué se borra del croquis: una línea, una medida o una restricción")
            return
        self._sketch_try("Borrar del croquis", lambda sk, _v: SE.remove(sk, L.on))

    def sketch_trim(self, eid: str, at) -> None:
        self._sketch_try("Recortar", lambda sk, vals: SE.trim(sk, eid, at, vals)[0])

    def sketch_round(self, pid: str) -> None:
        def go(sk, vals):
            r = self.value("round.r")
            return SE.fillet(sk, pid, PA.number(r, vals), vals)[0]
        try:
            self._sketch_try("Redondear esquina", go)
        except ValueError as e:
            self.ui.say(claro(e))

    def sketch_draw(self, name: str, fn, aux: bool) -> None:
        """Lo que se acaba de dibujar, dentro del croquis abierto."""
        def go(sk, _vals):
            scratch = D.new_part()
            fid = fn(scratch)
            return SE.merge(sk, D.get(scratch, fid)["sketch"], aux)[0]
        self._sketch_try(name, go)

    def sketch_aux(self) -> bool:
        """Lo elegido pasa a ser auxiliar, o vuelve. Sin nada elegido, todo el croquis, si aún no hace volumen."""
        L = self.v.open
        mine = [k for k in self._on() if k in L.lines] or [k for k in L.lines if not any(f.get("sketch") == L.fid for f in self.part["features"])]
        if not mine:
            return False

        def go(sk, _vals):
            out = copy.deepcopy(sk)
            for k in mine:
                e = M.get(out, k)
                if e.pop("construction", None) is None:
                    e["construction"] = True
            return out
        self._sketch_try("De la pieza o auxiliar", go)
        return True
