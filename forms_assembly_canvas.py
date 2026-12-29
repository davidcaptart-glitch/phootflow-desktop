"""El lienzo de un ensamblaje: el de FORMS con muchas piezas, cada una en su sitio (lámina «FormsEnsamblaje», D-264).

Enseña y pregunta; no cambia nada. Lo que se señala sale por `did(gesto, datos)`: «piece» (una copia elegida), «end» (una cara o una arista
para unir), «moved» (el asa), «typing», «join» y «back». Todas las copias de una pieza comparten la malla, y si solo cambian de sitio no se
vuelve a subir nada a la tarjeta gráfica.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainterPath, QPen, QPolygonF

import render_icons as RI
import theme as T
from forms import colors as CO
from forms import gestures as G
from forms_canvas import MARK as ACCENT, NEAR, TO, UP, FormsViewer, dress
from forms_move_card import TOOLS as PLACE
from render3d import gizmo as GZ
from render3d import scene as SC

JOIN = ("fixed", "faces", "axes", "angle", "gear")
WHOLE = ("fixed", "gear")                                     # las que señalan la pieza entera
TYPED = ("faces", "angle")                                    # las que llevan una medida
NODE = "copia-"
ZDOWN = np.linalg.inv(G.ZUP)


def full(m) -> np.ndarray:
    """La matriz de 3 × 4 de una copia, entera."""
    out = np.eye(4)
    out[:3] = np.array(m, float).reshape(3, 4)
    return out


class AssemblyCanvas(FormsViewer):
    COPY = NODE

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items: dict[str, dict] = {}                     # copia → {shown, m (4 × 4), name, part}
        self._built = None
        self.tones: dict[str, tuple] = {}                    # copia → (color, rótulo)
        self.ends: list[dict | None] = [None, None]          # lo señalado para unir: {copy, face | edge (nº), at}
        self.ghost: dict = {}                                # {poses: {copia: m}, text}
        self.free: dict = {}                                 # {copy, slide, turn, text}
        self.crash: dict = {}                                # {bbox, text}
        self.lit: list[tuple] = []                           # aristas de una unión elegida: [(copia, nº de cara), color]
        self.value_text = ("", "")
        self.spin: dict = {}                                 # la rueda que gira con su tren: {copy, frame (punto, x, eje), turn(copia, cuánto)}

    # --- lo que se enseña
    def show_items(self, items: list[dict], refit: bool = False) -> None:
        """`items`: [{id, part, sig, shown, m, name, color}]; una pieza que no se puede calcular no llega aquí."""
        self.items = {i["id"]: {**i, "m": full(i["m"])} for i in items}
        self._hover = {}
        built = [(i["id"], i["part"], id(i["shown"]), i["color"], CO.look_key(i.get("recipe")), tuple((k, id(v)) for k, v in (i.get("skins") or {}).items())) for i in items]
        if built == self._built and self.sc is not None:
            for n in self.sc["nodes"]:
                n["matrix"] = (G.ZUP @ self.items[n["id"].removeprefix(NODE)]["m"]).tolist()
            if refit:
                self.fit()
            self.update()
            return
        self._built, sc, mesh = built, SC.new_scene(), {}
        worn: dict = {}
        for i in items:
            if i["part"] not in mesh:
                s = i["shown"]
                skins = i.get("skins") or {}                 # cada cuerpo, con su material; si no, con sus colores de trabajo
                one = s.scene(i["color"], bool(skins), CO.shown_whole(i.get("recipe")))[0]
                sc["textures"].update(one["textures"])
                mats = {k: SC.add_material(sc, m) for k, m in one["materials"].items()}
                prims = [{**q, "mat": mats[q["mat"]]} for n in one["nodes"] for q in one["meshes"][n["mesh"]]["prims"]]
                mesh[i["part"]] = SC.new_id()
                sc["meshes"][mesh[i["part"]]] = {"name": i["name"], "prims": prims}
                for n, q in zip(one["nodes"], prims):
                    got = skins.get(str(n["id"]).removeprefix("body-"))
                    if got:
                        if id(got) not in worn:
                            worn[id(got)] = dress(sc, got)
                        q["mat"] = worn[id(got)]
            SC.add_node(sc, mesh[i["part"]], i["name"], G.ZUP @ self.items[i["id"]]["m"], oid=NODE + i["id"])
        self.set_scene(sc, refit)

    def bbox(self):
        b = SC.bbox(self.sc) if self.sc and self.sc["nodes"] else None
        if self.stamp and (more := self.stamp.box()) is not None:      # y las ruedas que se están haciendo
            more = np.vstack([*([np.array(b)] if b else []), more @ UP.T])
            return more.min(axis=0), more.max(axis=0)
        return b or (np.array([-90.0, 0, -90]), np.array([90.0, 40, 90]))

    def pick_copies(self, ids) -> None:
        self.select([NODE + k for k in ids if k in self.items], [])

    def mark_ends(self) -> None:
        """Las caras señaladas, pintadas."""
        self.select([], [(NODE + e["copy"], k, e["face"]) for e in self.ends if e and "face" in e and e["copy"] in self.items for k in self._prims(e["copy"])])

    def _prims(self, cid: str) -> range:
        n = SC.node(self.sc, NODE + cid) if self.sc else None
        return range(len(self.sc["meshes"][n["mesh"]]["prims"]) if n else 1)

    def flat_of(self, hit):
        cid = str(hit["node"]).removeprefix(NODE)
        if hit.get("cap") or "face" not in hit or cid not in self.items:
            return None
        f, m = self.items[cid]["shown"].faces[hit["face"]], self.items[cid]["m"]
        return (m[:3, :3] @ np.array(f["frame"]["o"], float) + m[:3, 3], m[:3, :3] @ np.array(f["frame"]["n"], float)) if f["kind"] == "plane" else None

    def center_of(self, cid: str) -> np.ndarray:
        b = np.array(self.items[cid]["shown"].result["body"]["bbox"], float)
        m = self.items[cid]["m"]
        return m[:3, :3] @ b.mean(axis=0) + m[:3, 3]

    def pick(self, x: float, y: float) -> dict | None:
        """A través de una transparente se toca lo de detrás, si hay algo; una ya elegida cuenta como las demás."""
        clear = {NODE + k for k in self.cutter.see} - set(self.nodes)
        if not clear:
            return super().pick(x, y)
        was = self.r.hidden
        self.r.hidden = set(was) | clear
        try:
            got = super().pick(x, y)
        finally:
            self.r.hidden = was
        return got or super().pick(x, y)

    # --- herramientas
    def held(self) -> list[str]:
        k = [n for n in self.nodes if not self.items.get(n.removeprefix(NODE), {}).get("fixed", True) or n.removeprefix(NODE) == self.spin.get("copy")]
        return k if len(self.nodes) == 1 else []

    def _spun(self) -> bool:
        return bool(self.spin) and self.nodes == [NODE + self.spin["copy"]]

    def pivot(self):
        return UP @ self.spin["frame"][0] if self._spun() else super().pivot()

    def basis(self):
        if not self._spun():
            return super().basis()
        _p, x, n = self.spin["frame"]
        return UP @ np.column_stack([x, np.cross(n, x), n])

    def handles(self, i: int) -> list[dict]:
        """Una rueda quieta solo gira en su eje, y una cremallera quieta solo avanza."""
        got = super().handles(i)
        if self._spun() and self.items[self.spin["copy"]]["fixed"]:
            got = [g for g in got if g["id"] == ("z" if self.tool == "rotate" else "x")]
        return got

    def _amount(self) -> float | None:
        """Lo que se lleva girado (o avanzado) la rueda, si se tira del asa de su eje."""
        g = self._drag
        if g is None or not self._spun() or g.tool != self.tool or g.handle != ("z" if self.tool == "rotate" else "x"):
            return None
        return float(g.amount if self.tool == "rotate" else g.amount[0])

    def mouseMoveEvent(self, e) -> None:
        super().mouseMoveEvent(e)
        much = self._amount() if self._live else None
        if much is not None:                                 # las demás, a la vez
            try:
                got = self.spin["turn"](self.spin["copy"], much)
            except ValueError:
                return
            self._train({k: full(m) for k, m in got.items()})

    def preview_at(self, poses: dict) -> None:
        """Cada pieza en ese sitio, solo a la vista: lo de verdad vuelve con `show_items`."""
        self._train({k: full(m) for k, m in poses.items()})

    def _train(self, at: dict) -> None:
        for n in self.sc["nodes"] if self.sc else ():
            k = n["id"].removeprefix(NODE)
            if k in at:
                n["matrix"] = (G.ZUP @ at[k]).tolist()
        self.update()

    def _end_drag(self) -> None:
        super()._end_drag()
        if self._spun():
            self._train({k: it["m"] for k, it in self.items.items()})

    def _placed(self, d: dict) -> None:
        nid = d["ids"][0]
        much = self._amount()
        if much is not None:
            self.did.emit("turned", {"copy": self.spin["copy"], "turn": much, "again": d["again"]})
            return
        self.did.emit("moved", {"copy": nid.removeprefix(NODE), "m": (ZDOWN @ np.array(d["after"][nid]))[:3].ravel().tolist(), "again": d["again"]})

    def set_work(self, tool: str) -> None:
        super().set_work(tool)
        self.setCursor(Qt.ArrowCursor)

    def cancel(self) -> bool:
        had = super().cancel()
        if self._live:
            self._end_drag()
            return True
        return had

    def _tell(self) -> None:
        if self.grips and self.grips.held:
            self.measuring.emit(*self.grips.measure())
            return
        what, much = self.value_text if self.work in TYPED else ("", "")
        self.measuring.emit(what, self._typed + "▏" if self._typed else much)

    def trial_body(self, r=None, lines=None) -> None:
        """Lo que se probaba tirando de un asa ya no se enseña."""
        self.ghost = {}
        self.update()

    # --- qué hay bajo el cursor
    def under(self, x, y) -> dict | None:
        """{copy, face, at} (el punto, en los ejes de la pieza)"""
        hit = self.pick(x, y)
        cid = hit["node"].removeprefix(NODE) if hit else ""
        if cid not in self.items:
            return None
        w = TO @ hit["point"]
        m = self.items[cid]["m"]
        return {"copy": cid, "face": hit["face"], "at": m[:3, :3].T @ (w - m[:3, 3]), **({"cap": True} if hit.get("cap") else {})}

    def edge_near(self, x, y, got: dict) -> int:
        """La arista de esa copia que se toca, o -1."""
        i = self.layout3d.at(x, y, self.width(), self.height())
        if i is None:
            return -1
        a, b, w, h = self._rect(i)
        it, at, best, most = self.items[got["copy"]], np.array([x - a, y - b]), -1, NEAR
        for k, (e, ln) in enumerate(zip(it["shown"].edges, it["shown"].lines)):
            if got["face"] not in e["faces"] or not e.get("ref") or e["kind"] not in ("line", "circle"):
                continue
            q, ok = GZ.project(self.layout3d.cams[i], w, h, self._world(it, ln) @ UP.T)
            if len(q) < 2 or not ok.all():
                continue
            p, v = q[:-1], np.diff(q, axis=0)
            left = self.cutter.kept(self._world(it, ln), got["copy"])
            left = left[:-1] & left[1:]
            if not left.any():
                continue
            p, v = p[left], v[left]
            t = np.clip(((at - p) * v).sum(1) / np.maximum((v * v).sum(1), 1e-12), 0, 1)
            d = float(np.min(np.linalg.norm(p + v * t[:, None] - at, axis=1)))
            if d < most:
                best, most = k, d
        return best

    def aim(self, x, y) -> dict | None:
        """Lo que se señalaría para unir: una cara o, en ejes y ángulos, también una arista."""
        got = self.under(x, y)
        if got and got.get("cap"):                               # la cara del corte no es de la pieza: ahí no se une nada
            return None
        if got and self.work in ("axes", "angle"):
            k = self.edge_near(x, y, got)
            if k >= 0:
                return {"copy": got["copy"], "edge": k, "at": got["at"]}
        return got

    @staticmethod
    def _world(it: dict, pts) -> np.ndarray:
        return np.array(pts, float).reshape(-1, 3) @ it["m"][:3, :3].T + it["m"][:3, 3]

    def _look(self, x, y, mods) -> None:
        if self.cutter.look(x, y):
            return
        if self.grips and self.grips.look(x, y):
            return
        new = (self.aim(x, y) or {}) if self.work in JOIN else {}
        if {k: v for k, v in new.items() if k != "at"} != {k: v for k, v in self._hover.items() if k != "at"}:
            self._hover = new
            self.update()

    def mouseDoubleClickEvent(self, e) -> None:
        got = self.under(e.position().x(), e.position().y()) if e.button() == Qt.LeftButton and self.work == "select" else None
        if got:
            self.did.emit("edit", {"copy": got["copy"]})
        else:
            super().mouseDoubleClickEvent(e)

    def _click(self, x: float, y: float, add: bool) -> None:
        if self.work in JOIN:
            got = self.aim(x, y)
            if got:
                self.did.emit("end", got)
            return
        got = self.under(x, y)
        self.did.emit("piece", {"copy": got["copy"] if got else "", "add": add, "face": got["face"] if got and not got.get("cap") else -1})

    # --- teclado
    def event(self, e) -> bool:
        if e.type() == e.Type.ShortcutOverride and self.work not in (*TYPED, *PLACE) and not (self.grips and self.grips.held):
            return super(FormsViewer, self).event(e)          # sin nada que medir, los números son las vistas
        return super().event(e)

    def keyPressEvent(self, e) -> None:
        if self.grips and self.grips.key(e):
            return
        t, k = e.text(), e.key()
        enter = k in (Qt.Key_Return, Qt.Key_Enter)
        if self.work in JOIN and k == Qt.Key_Escape:
            if self._typed:
                self._type_value("")
            else:
                self.did.emit("back", None)
        elif self.work in JOIN and enter:
            self._typed = ""
            self.did.emit("join", None)
        elif self.work in TYPED and k == Qt.Key_Backspace:
            self._type_value(self._typed[:-1])
        elif self.work in TYPED and t and t in "0123456789,.-":
            self._type_value(self._typed + t)
        elif self.work == "gears" and (enter or k == Qt.Key_Escape):
            self.did.emit("gears", None) if enter else self.toolWanted.emit("select")
        elif self.work in PLACE and k == Qt.Key_Escape and not (self._live or self._text):
            self.toolWanted.emit("select")
        elif self.work in PLACE and self._drag is None and t and t in "0123456789,.-":
            self.said.emit("Tira antes de una flecha: la medida va en ese eje" if self.work == "move" else "Tira antes de un aro: los grados van en ese eje")
        elif self.work == "select" and k == Qt.Key_Escape:
            self.did.emit("piece", {"copy": "", "add": False})
        else:
            super(FormsViewer, self).keyPressEvent(e)
            self.update()

    def _type_value(self, text: str) -> None:
        self._typed = text
        self.did.emit("typing", text)
        self._tell()

    # --- pintar encima
    def _seen(self, it: dict, m: np.ndarray, cam) -> list:
        """Las aristas que dan a quien mira: las de una caja se ven por delante, no todas."""
        eye, look = TO @ cam.eye(), TO @ (cam.eye() - cam.target)
        front = []
        for f in it["shown"].faces:
            if f["kind"] != "plane":
                front.append(True)
                continue
            n = m[:3, :3] @ np.array(f["frame"]["n"], float)
            o = m[:3, :3] @ np.array(f["frame"]["o"], float) + m[:3, 3]
            front.append(float(n @ (look if cam.ortho else eye - o)) > 0)
        return [ln for e, ln in zip(it["shown"].edges, it["shown"].lines) if any(front[k] for k in e["faces"])]

    def _over(self, p, cam, w, h) -> None:
        def line(pts, color, width=1.6, style=Qt.SolidLine):
            q = self._path(cam, w, h, pts)
            if q is not None:
                p.setPen(QPen(QColor(color), width, style, Qt.RoundCap, Qt.RoundJoin))
                p.setBrush(Qt.NoBrush)
                p.drawPath(q)

        def outline(cid, color, width=1.6, m=None, style=Qt.SolidLine):
            it = self.items[cid]
            m = it["m"] if m is None else full(m)
            for ln in self._seen(it, m, cam):
                q = np.array(ln) @ m[:3, :3].T + m[:3, 3]
                left = self.cutter.kept(q, cid)
                if left.all():
                    line(q, color, width, style)
                else:                                            # solo lo que el corte no ha quitado
                    for a, b, ok in zip(q, q[1:], left[:-1] & left[1:]):
                        if ok:
                            line([a, b], color, width, style)
        for cid, (color, text) in self.tones.items():
            if cid in self.items:
                outline(cid, color)
                if text:
                    self._tag(p, cam, w, h, self.center_of(cid), text, color)
        for cid, face, color in self.lit:
            if cid in self.items:
                self._rim(line, cid, face, color, 2.4)
        hov = self._hover
        if hov.get("copy") in self.items:
            it = self.items[hov["copy"]]
            if "edge" in hov:
                line(self._world(it, it["shown"].lines[hov["edge"]]), RI.STRONG, 3.0)
            elif self.work in WHOLE:
                outline(hov["copy"], RI.STRONG, 1.8)
            else:
                self._rim(line, hov["copy"], hov["face"], RI.STRONG, 2.4)
        for cid, m in (self.ghost.get("poses") or {}).items():
            if cid in self.items:
                outline(cid, RI.STRONG, 1.5, m, Qt.DashLine)
        self._over_ends(p, cam, w, h, line, outline)
        self._over_free(p, cam, w, h, line)
        self._over_crash(p, cam, w, h, line)
        if self.stamp:
            self.stamp.over(p, cam, w, h)
        if self.grips:
            self.grips.top(p, cam, w, h)

    def _rim(self, line, cid, face, color, width) -> None:
        it = self.items[cid]
        for e, ln in zip(it["shown"].edges, it["shown"].lines):
            if face in e["faces"]:
                line(self._world(it, ln), color, width)

    def _at(self, cam, w, h, pt) -> QPointF | None:
        q, ok = GZ.project(cam, w, h, UP @ np.array(pt, float))
        return QPointF(*map(float, q[0])) if ok[0] else None

    def _over_ends(self, p, cam, w, h, line, outline) -> None:
        at = []
        for e in self.ends:
            if not e or e["copy"] not in self.items:
                at.append(None)
                continue
            it = self.items[e["copy"]]
            if "edge" in e:
                line(self._world(it, it["shown"].lines[e["edge"]]), ACCENT, 3.4)
            elif self.work == "fixed":
                outline(e["copy"], ACCENT, 2.2)
            at.append(self._at(cam, w, h, self._world(it, e["at"])[0]))
        poses = self.ghost.get("poses") or {}
        mover = next((k for k in (1, 0) if self.ends[k] and self.ends[k]["copy"] in poses), None)
        if mover is not None and at[mover] is not None:       # de donde está a donde iría
            e = self.ends[mover]
            m = full(poses[e["copy"]])
            to = self._at(cam, w, h, m[:3, :3] @ np.array(e["at"]) + m[:3, 3])
            if to is not None and math.hypot(to.x() - at[mover].x(), to.y() - at[mover].y()) > 40:
                self._arrow(p, at[mover], to)
            if self.ghost.get("text"):
                top = np.array(self.items[e["copy"]]["shown"].result["body"]["bbox"], float).mean(axis=0)
                self._tag(p, cam, w, h, m[:3, :3] @ top + m[:3, 3], self.ghost["text"])
        for n, q in enumerate(at):
            if q is not None:
                p.setPen(QPen(QColor(ACCENT), 2))
                p.setBrush(QColor(T.BG))
                p.drawEllipse(q, 12, 12)
                p.setPen(QColor(RI.STRONG))
                old = p.font()
                f = QFont(old)
                f.setBold(True)
                p.setFont(f)
                p.drawText(QRectF(q.x() - 12, q.y() - 12, 24, 24), Qt.AlignCenter, str(n + 1))
                p.setFont(old)

    @staticmethod
    def _arrow(p, a: QPointF, b: QPointF) -> None:
        up = min(140.0, 60 + 0.25 * math.hypot(b.x() - a.x(), b.y() - a.y()))
        path = QPainterPath(a)
        c1, c2 = QPointF(a.x() + (b.x() - a.x()) * 0.2, a.y() - up), QPointF(a.x() + (b.x() - a.x()) * 0.8, b.y() - up)
        path.cubicTo(c1, c2, b)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(RI.STRONG), 2, Qt.DotLine, Qt.RoundCap))
        p.drawPath(path)
        head(p, path.pointAtPercent(0.93), b, RI.STRONG)

    def _over_free(self, p, cam, w, h, line) -> None:
        """Hacia dónde se mueve aún la pieza elegida: gira alrededor de un eje, se desliza."""
        f = self.free
        cid = f.get("copy")
        if cid not in self.items:
            return
        c = self.center_of(cid)
        box = np.array(self.items[cid]["shown"].result["body"]["bbox"], float)
        size = float(np.linalg.norm(box[1] - box[0]))
        for t in f["turn"][:3]:
            d, o = np.array(t["d"], float), np.array(t["p"], float)
            o = o + d * float((c - o) @ d)
            line([o - d * size * 0.8, o + d * size * 0.8], ACCENT, 1.4, Qt.DashDotLine)
            x = np.cross(d, [0.0, 0, 1] if abs(d[2]) < 0.9 else [1.0, 0, 0])
            x = x / np.linalg.norm(x)
            y, r, at = np.cross(d, x), size * 0.3, o + d * size * 0.55
            ring = [at + r * (math.cos(a) * x + math.sin(a) * y) for a in np.linspace(0.3, 5.6, 40)]
            line(ring, ACCENT, 2.4)
            a, b = self._at(cam, w, h, ring[-4]), self._at(cam, w, h, ring[-1])
            if a and b:
                head(p, a, b, ACCENT)
        for v in f["slide"][:3] if len(f["slide"]) < 3 else ():
            d = np.array(v, float)
            side = np.cross(d, TO @ (cam.eye() - cam.target))
            n = float(np.linalg.norm(side))
            o = c + (side / n * size * 0.42 if n > 1e-9 else 0)
            ends = [o - d * size * 0.45, o + d * size * 0.45]
            line(ends, ACCENT, 2.4)
            a, b = (self._at(cam, w, h, q) for q in ends)
            if a and b and math.hypot(a.x() - b.x(), a.y() - b.y()) > 14:
                head(p, a, b, ACCENT)
                head(p, b, a, ACCENT)
        if f.get("text"):
            self._tag(p, cam, w, h, c + np.array([0, 0, size * 0.7]), f["text"], T.EDGE_HOVER)

    def _over_crash(self, p, cam, w, h, line) -> None:
        if not self.crash:
            return
        lo, hi = np.array(self.crash["bbox"], float)
        v = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        soft = QColor(T.DANGER)
        soft.setAlpha(60)
        for f in ((0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)):
            q = self._path(cam, w, h, v[list(f)], True)
            if q is not None:
                p.setPen(QPen(QColor(T.DANGER), 1.6))
                p.setBrush(soft)
                p.drawPath(q)
        self._tag(p, cam, w, h, (lo + hi) / 2, self.crash["text"], T.DANGER)


def head(p, a: QPointF, b: QPointF, color) -> None:
    """La punta de una flecha que llega a `b` desde `a`."""
    d = math.atan2(b.y() - a.y(), b.x() - a.x())
    pts = [b, *(QPointF(b.x() - 11 * math.cos(d + s), b.y() - 11 * math.sin(d + s)) for s in (0.45, -0.45))]
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawPolygon(QPolygonF(pts))
