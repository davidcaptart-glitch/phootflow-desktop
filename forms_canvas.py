"""El lienzo de FORMS: el visor común de 3D más sus gestos (dibujar en una cara, empujar, elegir aristas y caras).

Aquí se mira qué hay bajo el cursor y se enseña lo que se está haciendo, con el pintor de Qt; el motor solo trabaja al
soltar. Lo que hay que hacer sale por `did(gesto, datos)` y la ventana lo lleva a la receta. La vista se mueve con el
botón central o el derecho, como en SolidWorks (`render3d.nav`), con cualquier herramienta; el izquierdo elige y dibuja.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from shiboken6 import VoidPtr

import brand_icons as BI
import forms_gem_card as GC
import forms_helper_card as AX
import forms_section_ui as SCU
import forms_sketch_start as ST
import forms_sweep_card as SW
import forms_weld_canvas as WD
import render_icons as RI
import shell_buttons as SBU
import theme as T
from forms_move_card import TOOLS as PLACE
from forms import draft as DR
from forms import gestures as G
from forms import halo as HA
from render3d import gizmo as GZ
from render3d import scene as SC
from render3d import strokes as RS
from render3d.viewer import DRAG, SceneViewer
from render3d.views import ORDERS, VIEWS
from settings_link import tr
from textos import claro

ACCENT = BI.ACCENT["forms"]
MARK = SBU.tone_of(ACCENT)              # para dibujar sobre el 3D: de día, su tono oscuro
TONES = {"mark": lambda: MARK, "warn": lambda: T.WARN}       # los colores del programa que van en un material de la escena
AXIS = (QColor("#E5484D"), QColor("#52B65B"), QColor("#4C86EE"))        # X, Y y Z de la pieza
DRAW = ("line", "rect", "circle", "arc", "polygon", "slot")
ON_FACE = ("slot", "hole")                    # solo en una cara de la pieza
EDGE = ("fillet", "chamfer", "flange")
JEWEL = ("jadd", "jstone")                    # «Diseño libre» de Joyería (`forms_jewel`)
LOOK = ("select", "dim", "unfold")            # sin dibujar: el botón izquierdo gira la vista
MIX = ("union", "subtract", "intersect")
AROUND = "ctx-"                               # los objetos de las demás piezas (`FormsViewer.around`)
NEAR = 10                                     # px a los que se coge una arista o un punto
TO = np.linalg.inv(G.ZUP)[:3, :3]
UP = G.ZUP[:3, :3]
WORLD = {"top": "XY", "bottom": "XY", "front": "XZ", "back": "XZ", "right": "YZ", "left": "YZ"}


def fine_step(px: float) -> float:
    """El paso del imán: 1, 2 o 5 × 10ⁿ mm que ocupe al menos 4 píxeles (la rejilla que se ve va de diez en diez)."""
    v = max(px * 4, 1e-6)
    d = 10.0 ** math.floor(math.log10(v))
    return next(k * d for k in (1, 2, 5, 10) if k * d >= v * 0.999)


def dress(sc: dict, skin: tuple) -> str:
    m, texs = skin
    return SC.add_material(sc, {**m, "maps": {k: SC.add_texture(sc, t["data"], t["mime"], t["name"], t["wrap"]) for k, t in texs.items()}})


def wear(sc: dict, skins: dict) -> None:
    """Pone a cada objeto de la escena su (material, texturas); el mismo, una sola vez."""
    made = {}
    for n in sc["nodes"]:
        got = skins.get(n["id"])
        if got is None:
            continue
        if id(got) not in made:
            made[id(got)] = dress(sc, got)
        for pr in sc["meshes"][n["mesh"]]["prims"]:
            pr["mat"] = made[id(got)]


def polygon(q: np.ndarray) -> QPolygonF:
    """Los puntos (n, 2) como polígono de Qt, sin pasarlos uno a uno."""
    out = QPolygonF()
    out.resize(len(q))
    if len(q):
        np.frombuffer(VoidPtr(out.data(), 16 * len(q), True), float)[:] = np.ascontiguousarray(q, float).reshape(-1)
    return out


class FormsViewer(SceneViewer):
    cad = True
    did = Signal(str, object)                 # gesto y datos
    said = Signal(str)                        # por qué algo no se puede
    chosen = Signal()                         # caras o aristas elegidas
    measuring = Signal(str, str)              # qué se mide y cuánto (o lo escrito)
    toolWanted = Signal(str)                  # Esc: volver a «Elegir»
    touched = Signal(str)                     # se ha tocado otra pieza del ensamblaje (`around`)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.shown: G.Shown | None = None
        self.lean = True                      # el imán, también a las demás piezas
        self.onto = None                      # «Proyectar arista»: la cara donde se copia
        self._near = (None, None)             # los puntos y las aristas de las demás, ya en los ejes de esta
        self.around: list[dict] = []          # al editar dentro de un ensamblaje, las demás: {id, name, shown, m, color, dim}
        self.sketches: dict[str, dict] = {}   # {id: outlines + frame + free}
        self.color = "#B9BDC6"
        self.cutter = SCU.Cutter(self)        # la vista en sección y lo transparente
        self.part = None                      # la pieza, para verla con sus colores de trabajo (`forms.colors`)
        self.quiet = False                    # lo elegido, sin tinte (`hush`)
        self.tags, self.lost_at = [], []      # rótulos de los colores y sitios de los que se han perdido (`forms_colors_ui`)
        self.work = "select"
        self.sides = 6
        self.by_radius = False
        self.ready = True                     # False = sin motor: solo se mira
        self.edges: list[int] = []            # aristas elegidas
        self.apart = False                    # cada cuerpo suelto, para moverlos
        self.held_body, self.carry, self.center = "", np.eye(4), None      # el que se mueve, cuánto lleva (en la pieza) y por dónde gira
        self.transformed.connect(self._placed)
        self.role_at: dict[str, np.ndarray] = {}      # dónde está cada cuerpo
        self.roles: dict[str, str] = {}       # al combinar: {cuerpo: «piece» | «tool»}
        self.blank = None                    # el bruto del láser alrededor de la pieza (`forms_laser_view`)
        self.balance = None                   # el centro de gravedad: {at, text, soft} (`forms_mass_ui`)
        self.skins: dict = {}                 # «Ver materiales»: {cuerpo: (material, texturas)}
        self.typed_own = False                # lo que se ve encima es la pieza nueva, no una herramienta
        self._lines0 = None                   # sus líneas de verdad, mientras se prueba otro largo
        self.skel = None                      # lo de una pieza soldada (`forms_weld_canvas.Layer`)
        self.folds: dict = {}                 # al desplegar: {sel, bends: [(n, tramos)], note: (punto, texto, color)}
        self.promised: list = []              # lo que saldría de una pestaña: sus aristas, a trazos
        self.promise_say = ("", None)
        self.aux: list[dict] = []            # planos, ejes y puntos auxiliares (`forms_helper_card.seen`)
        self.aux_on: set[str] = set()        # los elegidos en el árbol
        self.open = None                     # el croquis abierto en su sitio (`forms_sketch_card.Layer`)
        self.grips = None                    # las asas de la operación elegida (`forms_grip_card.Grips`)
        self.opens = None                    # doble clic: abre el croquis de lo que se toca; False = no hay
        self.jewel = None                    # una joya: su metal, sus piedras y su luz (`forms_jewel.Look`)
        self.dimmed = ""                     # el color de la pieza mientras tanto
        self.stamp = None                    # el marco de un grabado o relieve (`forms_relief_card.Grip`)
        self.gems: list[dict] = []            # las gemas que se ven (`forms_gem_card.shown`)
        self._stills: dict = {}               # por vista, lo que no cambia mientras se arrastra (`still`)
        self.typed_lines: list = []           # el contorno de la herramienta mientras se escribe su medida: va dentro de la pieza y no se vería
        self.marked: set[str] = set()         # croquis elegidos en el árbol
        self.where_bad: list = []             # puntos de los fallos
        self.draft: DR.Draft | None = None
        self._push: G.Push | None = None
        self._pull: dict | None = None        # {sketch, region} si lo que se empuja es un contorno
        self._free = False                    # se soltó sin arrastrar: la cara sigue al ratón
        self._face = -1
        self._typed = ""
        self._hover: dict = {}
        self.select_by = "face"
        self.set_option("select", MARK)
        self.set_option("z_up", True)
        RI.dress(self)

    def theme_changed(self) -> None:
        """De noche a día con la pieza abierta: el fondo, la cuadrícula y lo elegido."""
        RI.dress(self)
        if self.jewel:
            self.jewel.backdrop(self)
        self.set_option("select", MARK)
        for m in (self.sc or {}).get("materials", {}).values():
            if m.get("tone"):                                  # las vistas previas; el color de la pieza, nunca
                m["color"] = SC.material(color=TONES[m["tone"]]())["color"]
        self._stills.clear()
        self._halos()
        self._dirty = True

    def wear_jewel(self, look) -> None:
        """Una joya se ve de metal y con sus piedras; lo demás, como siempre."""
        if look and not self.jewel:
            self._plain = {k: self.r.opts[k] for k in ("exposure", "edges", "mode")}
            for k, v in (("exposure", look.EXPOSURE), ("edges", False), ("mode", "shaded")):
                self.set_option(k, v)
        elif self.jewel and not look:
            for k, v in self._plain.items():
                self.set_option(k, v)
            RI.dress(self)
        self.jewel = look
        if look:
            look.backdrop(self)

    COPY = ""                                 # delante del id de una copia, en un ensamblaje

    # --- lo que se enseña
    def show_result(self, r: dict | None, sketches: dict | None = None, refit: bool = False) -> None:
        self.shown = G.Shown(r) if r and r.get("mesh") else None
        self.sketches = sketches or {}
        self.typed_lines, self._aside = [], []
        self.draft, self._push, self._pull, self._free, self._typed, self._hover, self.edges = None, None, None, False, "", {}, []
        tint = self.skel.tint if self.skel else {}
        sc = self.shown.scene(self.color, self.apart or bool(tint) or bool(self.skins), self.part)[0] if self.shown else SC.new_scene()
        for n in sc["nodes"] if tint else ():                # cada trozo, de su color
            color = tint.get(str(n["id"]).removeprefix("body-"))
            if color:
                mat = SC.add_material(sc, SC.material(color=color))
                for pr in sc["meshes"][n["mesh"]]["prims"]:
                    pr["mat"] = mat
        wear(sc, {n["id"]: self.skins[k] for n in sc["nodes"] if (k := str(n["id"]).removeprefix("body-")) in self.skins})
        if self.dimmed and self.shown:
            mat = SC.add_material(sc, SC.material(color=self.dimmed))
            for n in sc["nodes"]:
                for pr in sc["meshes"][n["mesh"]]["prims"]:
                    pr["mat"] = mat
        for k, (pos, nrm, tri) in (G.refs(r) if r else {}).items():
            mat = SC.add_material(sc, SC.material(color="#7E93B5", opacity=0.35, alpha="blend"))
            SC.add_object(sc, SC.prim(pos, tri, nrm, mat=mat), "Referencia", G.ZUP, oid=f"ref-{k}")
        for k, (pos, nrm, tri) in (G.refs(r, "ghosts") if r else {}).items():
            mat = SC.add_material(sc, SC.material(color=T.WARN, tone="warn", opacity=0.28, alpha="blend"))
            SC.add_object(sc, SC.prim(pos, tri, nrm, mat=mat), "Herramienta", G.ZUP, oid=f"ghost-{k}")
        for i, g in enumerate(self.gems if self.shown else ()):
            if self.jewel:                                     # con su talla y su brillo (`Look.dress`)
                self.jewel.stone(sc, i, g)
                continue
            pos, nrm, tri = GC.mesh(g)
            mat = SC.add_material(sc, SC.material(color=GC.color(g["gem"]), roughness=0.08, metallic=0.25), "gem/" + g["gem"])
            SC.add_object(sc, SC.prim(pos, tri, nrm, mat=mat), "Gema", G.ZUP, oid=f"gem-{i}")
        if self.jewel and self.shown:
            self.jewel.dress(sc, self)
        self._put_around(sc)
        self.nodes, self.faces = [], []
        self.held_body, self.carry = "", np.eye(4)
        self.set_scene(sc, refit)
        self._halos()
        self._sel_dirty = True
        self._tell()
        self.chosen.emit()

    # --- las demás piezas del ensamblaje: se ven, pero no se tocan
    def _put_around(self, sc: dict) -> None:
        mats, mesh = {}, {}
        for a in self.around:
            key = a["dim"] or a["color"]
            if key not in mats:
                mats[key] = SC.add_material(sc, SC.material(color="#7C8494", opacity=0.30, alpha="blend") if a["dim"] else SC.material(color=a["color"]))
            s = a["shown"]
            if (id(s), key) not in mesh:
                p = SC.prim(s.pos, s.tri, s.nrm, mat=mats[key], face=s.face)
                p["lines"] = np.array([q for ln in s.lines for q in zip(ln, ln[1:])], float).reshape(-1, 2, 3)
                mesh[id(s), key] = SC.new_id()
                sc["meshes"][mesh[id(s), key]] = {"name": a["name"], "prims": [p]}
            SC.add_node(sc, mesh[id(s), key], a["name"], G.ZUP @ a["m"], oid=AROUND + a["id"])

    def pick(self, x: float, y: float) -> dict | None:
        """Lo de la pieza, aunque otra la tape. Solo al medir cuentan las demás."""
        if not self.around or self.tool == "measure":
            return super().pick(x, y)
        got, was = None, self.r.hidden
        self.r.hidden = set(was) | {AROUND + a["id"] for a in self.around}
        try:
            got = super().pick(x, y)
        finally:
            self.r.hidden = was
        return got

    def _others(self) -> dict:
        """{pts, kind, of: puntos; seg, line, own: tramos de arista, de cuál (pieza, nº) son y si son rectas}, en los ejes de esta pieza."""
        if self._near[0] is not self.around:
            pts, kind, of, seg, own, line = [], [], [], [], [], []
            for a in self.around:
                m, s = a["m"], a["shown"]
                for k, e in enumerate(s.edges):
                    got = [("end", q) for q in e["ends"]] * (e["ends"][0] != e["ends"][1]) + [("mid", e["mid"])] * (e["kind"] == "line") \
                        + ([("center", e["center"])] if e.get("center") else [])
                    for t, q in got:
                        pts.append(m[:3, :3] @ np.array(q, float) + m[:3, 3])
                        kind.append(t)
                        of.append(a["name"])
                    ln = np.array(s.lines[k], float) @ m[:3, :3].T + m[:3, 3]
                    for q in zip(ln, ln[1:]):
                        seg.append(q)
                        own.append((a, k))
                        line.append(e["kind"] == "line")
            self._near = self.around, {"pts": np.array(pts, float).reshape(-1, 3), "kind": kind, "of": of,
                                       "seg": np.array(seg, float).reshape(-1, 2, 3), "own": own, "line": np.array(line, bool)}
        return self._near[1]

    def _lean(self, fr: dict, p, tol: float) -> DR.Snap | None:
        """A qué de las demás piezas se pega un punto del plano, visto de frente: un centro, una esquina o una arista recta."""
        d = self._others()
        o, ax = np.array(fr["o"], float), np.array([fr["x"], fr["y"]], float)
        if len(d["pts"]):
            q = (d["pts"] - o) @ ax.T
            far = np.hypot(*(q - p).T)
            far = far - np.array([t == "center" for t in d["kind"]]) * 1e-9 + np.array([t == "mid" for t in d["kind"]]) * 1e-9
            k = int(np.argmin(far))
            if far[k] <= tol:
                return DR.Snap((round(float(q[k][0]), 9), round(float(q[k][1]), 9)), f"{DR.POINTS[d['kind'][k]]} · {d['of'][k]}")
        if d["line"].any():
            on = np.flatnonzero(d["line"])
            s = (d["seg"][on] - o) @ ax.T
            v = s[:, 1] - s[:, 0]
            size = (v * v).sum(1)
            t = np.clip(((p - s[:, 0]) * v).sum(1) / np.maximum(size, 1e-12), 0, 1)
            q = s[:, 0] + v * t[:, None]
            far = np.where(size > 1e-12, np.hypot(*(q - p).T), np.inf)
            k = int(np.argmin(far))
            if far[k] <= tol:
                return DR.Snap((float(q[k][0]), float(q[k][1])), f"{tr('Arista')} · {d['own'][on[k]][0]['name']}")
        return None

    def other_edge_at(self, x: float, y: float) -> tuple | None:
        """(pieza, nº de arista) de otra pieza bajo el cursor."""
        i = self.layout3d.at(x, y, self.width(), self.height())
        d = self._others() if self.around and i is not None else None
        if d is None or not len(d["seg"]):
            return None
        a, b, w, h = self._rect(i)
        q, ok = GZ.project(self.layout3d.cams[i], w, h, d["seg"].reshape(-1, 3) @ UP.T)
        q, ok = np.asarray(q, float).reshape(-1, 2, 2), np.asarray(ok).reshape(-1, 2).all(axis=1)
        at, v = np.array([x - a, y - b]), q[:, 1] - q[:, 0]
        t = np.clip(((at - q[:, 0]) * v).sum(1) / np.maximum((v * v).sum(1), 1e-12), 0, 1)
        far = np.where(ok, np.linalg.norm(q[:, 0] + v * t[:, None] - at, axis=1), np.inf)
        k = int(np.argmin(far))
        return d["own"][k] if far[k] <= NEAR else None

    def keep_onto(self, ref) -> None:
        """Tras copiar una arista se sigue en la misma cara."""
        if self.work == "project" and self.shown:
            self.onto = next((f for f in self.shown.faces if f.get("ref") == ref), None)

    def around_at(self, x: float, y: float) -> str:
        hit = super().pick(x, y) if self.around else None
        return str(hit["node"]).removeprefix(AROUND) if hit and str(hit["node"]).startswith(AROUND) else ""

    def _halos(self) -> None:
        """El halo de las roscas, con su cuerpo aunque se esté moviendo."""
        r, marks = (self.shown.result if self.shown else None) or {}, []
        for mine in (False, True):
            some = [m for m in r.get("threads") or [] if (m.get("body") == self.held_body) == mine]
            for m in HA.parts(some, bool(r.get("simple")), T.TECH, T.DANGER, self.devicePixelRatioF()):
                if mine:
                    m["seg"] = m["seg"] @ self.carry[:3, :3].T + self.carry[:3, 3]
                m["seg"] = m["seg"] @ UP.T
                marks.append(m)
        for m in self.skel.strokes() if self.skel else ():
            m["seg"] = m["seg"] @ UP.T
            marks.append(m)
        self.set_option("strokes", RS.Strokes(marks) if marks else None)

    # --- mover y girar un cuerpo (el asa es la del visor común)
    def hold(self, body: str, m, center) -> None:
        """Coge un cuerpo y lo enseña donde diga `m` (3 × 4 en la pieza, None = en su sitio)."""
        self.held_body, self.center, self.carry = body, center, np.eye(4)
        if m is not None:
            self.carry[:3] = np.array(m, float).reshape(3, 4)
        for n in self.sc["nodes"] if self.sc else ():
            if str(n["id"]).startswith("body-"):
                n["matrix"] = (G.ZUP @ (self.carry if n["id"] == f"body-{body}" else np.eye(4))).tolist()
        self._halos()
        self.update()

    def held(self) -> list[str]:
        k = f"body-{self.held_body}"
        return [k] if self.held_body and self.sc and any(n["id"] == k for n in self.sc["nodes"]) else []

    def pivot(self):
        return UP @ np.array(self.center, float) if self.tool == "rotate" and self.center is not None else super().pivot()

    def basis(self):
        return UP                             # X, Y y Z de la pieza

    def _grab(self, i, x, y) -> bool:
        if self.tool in PLACE and self.held():
            self.step = fine_step(self._scale(i, TO @ self.pivot()))
        return super()._grab(i, x, y)

    _exact = False                            # la medida que llega se ha escrito: no se redondea

    def type_amount(self, text: str) -> bool:
        self._exact = True
        try:
            return super().type_amount(text)
        finally:
            self._exact = False

    def _placed(self, d: dict) -> None:
        """Se ha soltado el asa, o se ha escrito su medida (`again` = corrige la de antes)."""
        g = self._drag
        self.did.emit("placed", {"axes": g.axes, "amount": g.amount, "exact": self._exact, "again": d["again"], "snapped": [i for i, _v in g.guides]})

    def bbox(self):
        """Lo que hay que encuadrar: la pieza y sus croquis."""
        sc = {**self.sc, "nodes": [n for n in self.sc["nodes"] if not str(n["id"]).startswith(AROUND)]} if self.sc and self.around else self.sc
        pts = [np.array(SC.bbox(sc))] if sc and SC.bbox(sc) else []
        if not pts:                                                        # sin pieza aún, también los planos en los que se va a dibujar
            pts += [np.array(g["quad"], float) @ UP.T for g in self.aux if "quad" in g]
        for s in self.sketches.values():
            if s["free"] or not pts:
                pts += [self._lift(s["frame"], ln) @ UP.T for ln, _c in s["lines"]]
        if self.skel and self.skel.points():
            pts.append(np.array(self.skel.points(), float) @ UP.T)
        if not pts:
            k = 7.0 if self.skel and self.skel.on else 1.0     # un bastidor es más grande que una pieza
            return np.array([-90.0, 0, -90]) * k, np.array([90.0, 40, 90]) * k      # sin nada: un trozo de suelo
        p = np.vstack(pts)
        lo, hi = p.min(axis=0), p.max(axis=0)
        grow = max(float(np.linalg.norm(hi - lo)) * 0.02, 1e-3)
        return lo - grow, hi + grow

    def go_to(self, box) -> None:
        """Lleva la vista a un trozo de lo que se ve (mm), con sitio alrededor."""
        lo, hi = np.array(box, float)
        c = (lo + hi) / 2
        h = np.full(3, max(float(np.linalg.norm(hi - lo)), 4.0) * 1.6)
        i = self.layout3d.active
        r = self._rect(i)
        q = np.array([c - h, c + h]) @ UP.T
        self.layout3d.cams[i].fit((q.min(axis=0), q.max(axis=0)), r[2] / max(r[3], 1))
        self._fit = False
        self.cameraChanged.emit(i)
        self.update()

    @staticmethod
    def _lift(frame: dict, pts, h: float = 0.0) -> np.ndarray:
        o, x, y, n = (np.array(frame[k], float) for k in "oxyn")
        q = np.array(pts, float).reshape(-1, 2)
        return o + q[:, :1] * x + q[:, 1:2] * y + n * h

    # --- herramientas
    def set_work(self, tool: str) -> None:
        self.cancel()
        self.onto = next((f for f in self.chosen_faces() if f["kind"] == "plane" and f.get("ref")), None) if tool == "project" else None
        self.work = tool
        if self.skel:
            self.skel.stop()
            self.skel.hov = self.skel.now = None
        self.set_tool("measure" if tool == "dim" else tool if tool in PLACE else "select")
        self.nav = ""
        self._hover = {}
        if tool not in EDGE + ("linear", "circular", "select"):
            self.edges = []
        if tool not in ("shell", "skim", "circular", "mirror", "select"):
            self.select([], [])
        self.setCursor(Qt.CrossCursor if tool in DRAW + ("hole", *WD.DRAW) else Qt.ArrowCursor)
        self.chosen.emit()
        self.update()

    def cancel(self) -> bool:
        """Deja lo que hay a medias. False si no había nada."""
        if self.cutter.cancel():
            return True
        had = bool(self.draft or self._push or self._typed)
        self.draft, self._free = None, False
        if self._push:
            self.cancel_push()
        self._typed = ""
        self._tell()
        self.update()
        return had

    def _tell(self) -> None:
        what, much = "", ""
        if self._push:
            what, much = "Distancia", GZ.show(self._push.d)
        elif self.draft:
            what, much = self.draft.measure()
        elif self.skel and self.skel.on:
            what, much = self.skel.measure()
        elif self.open:
            what, much = self.open.measure()
        elif self.grips and self.grips.held:
            what, much = self.grips.measure()
        if self._typed:
            what, much = what or "Medida", self._typed + "▏"
        self.measuring.emit(what, much)

    # --- qué hay bajo el cursor
    def _part_ray(self, x, y):
        """El rayo del cursor en los ejes de la pieza."""
        got = self.layout3d.ray(x, y, self.width(), self.height())
        return (TO @ got[1], TO @ got[2]) if got else None

    def face_at(self, x, y) -> tuple[int, np.ndarray] | None:
        """(nº de cara, punto en la pieza)"""
        hit = self.pick(x, y) if self.shown else None
        if not hit or hit.get("cap") or str(hit["node"]).startswith(("ref-", "ghost-", "gem-")) or hit["node"] == "previa":
            return None
        return hit["face"], TO @ hit["point"]

    def flat_of(self, hit):
        if not self.shown or hit.get("cap") or "face" not in hit or str(hit["node"]).startswith(("ref-", "ghost-", "gem-", "previa")):
            return None
        f = self.shown.faces[hit["face"]]
        return (f["frame"]["o"], f["frame"]["n"]) if f["kind"] == "plane" else None

    def gem_at(self, x, y) -> dict | None:
        """La gema que se toca (`forms_gem_card.shown`)."""
        hit = self.pick(x, y) if self.shown else None
        return self.gems[int(hit["node"][4:])] if hit and str(hit["node"]).startswith("gem-") else None

    def body_at(self, x, y) -> str:
        """El cuerpo que se toca, también una herramienta de la prueba, o «»."""
        hit = self.pick(x, y) if self.shown else None
        if hit and str(hit["node"]).startswith("ghost-"):
            return hit["node"].removeprefix("ghost-")
        if hit and hit.get("cap"):                                # la cara del corte es del cuerpo que corta
            return self.shown.faces[hit["face"]]["body"]
        got = self.face_at(x, y)
        return self.shown.faces[got[0]]["body"] if got else ""

    def region_at(self, x, y) -> dict | None:
        """El contorno cerrado de un croquis sin usar que hay bajo el cursor, si no lo tapa la pieza."""
        ray = self._part_ray(x, y)
        if not ray:
            return None
        o, u = ray
        face = self.face_at(x, y)
        far = float((face[1] - o) @ u) if face else math.inf
        best = None
        for fid, s in self.sketches.items():
            again = fid in self.marked and self.work != "select"      # ya usado, pero elegido en el árbol: sirve para otra operación
            p = G.on_plane(s["frame"], o, u) if s["free"] or again else None
            if p is None:
                continue
            q = self._lift(s["frame"], [p])[0]
            t = float((q - o) @ u)
            if not again and t > far + 1e-3 * max(1.0, abs(far)) or (best and t >= best["t"]):
                continue
            for r in s["regions"]:
                if DR.inside(r["rings"], p):
                    best = {"sketch": fid, "region": r, "frame": s["frame"], "point": q, "t": t}
        return best

    def edge_at(self, x, y) -> int:
        """La arista de la pieza más cercana al cursor que no esté tapada, o -1."""
        i = self.layout3d.at(x, y, self.width(), self.height())
        if self.shown is None or i is None:
            return -1
        a, b, w, h = self._rect(i)
        cam, at = self.layout3d.cams[i], np.array([x - a, y - b])
        face = self.face_at(x, y)
        on = set() if face is None else {k for k, e in enumerate(self.shown.edges) if face[0] in e["faces"]}
        best, most = -1, math.inf
        for k, line in enumerate(self.shown.lines):
            if len(line) < 2:
                continue
            q, ok = GZ.project(cam, w, h, np.array(line) @ UP.T)
            if len(q) < 2 or not ok.all():
                continue
            p, v = q[:-1], np.diff(q, axis=0)
            left = self.cutter.kept(line)
            left = left[:-1] & left[1:]
            if not left.any():                                    # la ha quitado el corte
                continue
            p, v = p[left], v[left]
            t = np.clip(((at - p) * v).sum(1) / np.maximum((v * v).sum(1), 1e-12), 0, 1)
            d = float(np.min(np.linalg.norm(p + v * t[:, None] - at, axis=1)))
            if d <= NEAR and d + (0 if not on or k in on else NEAR) < most:      # antes, las de la cara que se toca
                best, most = k, d + (0 if not on or k in on else NEAR)
        return best

    def _scale(self, i: int, at) -> float:
        """mm que ocupa un píxel a la altura de un punto de la pieza."""
        return GZ.mm_per_px(self.layout3d.cams[i], self._rect(i)[3], UP @ np.array(at, float))

    def plane_at(self, x, y):
        """Dónde se dibujaría: la cara plana que se toca, o el plano del suelo (en una vista plana, el suyo). Con un croquis abierto, en el suyo."""
        if self.open and self.work in DRAW:
            return self.open.where
        on = AX.under(self, x, y) if self.aux and self.work not in ON_FACE else None
        if self.work == "sketch" and not isinstance(on, dict):
            on = ST.world_at(self, x, y)
        if on:
            return on
        around = ((0, 0), (0, 5), (0, -5), (5, 0), (-5, 0))              # justo en el borde de una cara, esa cara
        got = next(filter(None, (self.face_at(x + a, y + b) for a, b in around)), None)
        if got:
            f = self.shown.faces[got[0]]
            return f if f["kind"] == "plane" and f.get("ref") else None
        i = self.layout3d.at(x, y, self.width(), self.height())
        return WORLD.get(getattr(self.layout3d.cams[i], "view", ""), "XY") if i is not None else None

    def _point(self, x, y, where, last=None, magnet=True, extra=()) -> DR.Snap | None:
        """El punto del plano bajo el cursor, ya con el imán."""
        ray = self._part_ray(x, y)
        i = self.layout3d.at(x, y, self.width(), self.height())
        fr = G.frame_of(where)
        p = G.on_plane(fr, *ray) if ray and i is not None else None
        if p is None:
            return None
        if not (magnet and self.magnet):
            return DR.Snap(p)
        px = self._scale(i, self._lift(fr, [p])[0])
        near = [("origin", (0.0, 0.0))] + list(extra) + (self.open.marks() if self.open else []) + DR.marks(fr, self.shown.edges if self.shown else [])
        cross = []
        for s in self.sketches.values():
            if np.allclose(s["frame"]["o"], fr["o"]) and np.allclose(s["frame"]["n"], fr["n"]):
                near += [("end", ln[0]) for ln, c in s["lines"] if not c] + [("end", q) for q in s["points"]]
                aux = [ln for ln, c in s["lines"] if c]
                near += [("end", q) for ln in aux if ln[0] != ln[-1] for q in (ln[0], ln[-1])] + [("center", tuple(np.mean(ln[:-1], axis=0))) for ln in aux if ln[0] == ln[-1]]
                cross += aux
            if s.get("taken"):                               # lo copiado de otra pieza es para apoyarse
                near += [("end", q) for ln, _c in s["lines"] if ln[0] != ln[-1] for q in (ln[0], ln[-1])] \
                    + [("center", tuple(np.mean(ln[:-1], axis=0))) for ln, _c in s["lines"] if ln[0] == ln[-1]]
        near += [("cross", q) for q in AX.crossings(cross)] if len(cross) < 40 else []
        got = DR.snap(p, fr, near, NEAR * px, last, fine_step(px))
        if self.around and self.lean and got.text not in DR.POINTS.values():
            return self._lean(fr, np.array(p, float), NEAR * px) or got
        return got

    def _spots(self, i: int) -> dict:
        """{pliegue: dónde va su número en esa vista}"""
        out, (_x, _y, w, h) = {}, self._rect(i)
        for n, parts in self.folds.get("bends") or ():
            if parts:
                a, b = max(parts, key=lambda s: math.dist(*s))
                q, ok = GZ.project(self.layout3d.cams[i], w, h, UP @ ((np.array(a) + b) / 2))
                if ok[0]:
                    out[n] = q[0]
        return out

    def fold_at(self, x, y) -> int:
        """El pliegue que se toca en la pieza, o 0: su número, o el más cercano si lo que hay debajo es un pliegue."""
        i = self.layout3d.at(x, y, self.width(), self.height())
        if i is None:
            return 0
        a, b, w, h = self._rect(i)
        for n, p3, _c, _on, done in self.folds.get("marks") or ():
            q, ok = GZ.project(self.layout3d.cams[i], w, h, UP @ np.array(p3, float))
            if ok[0] and not done and math.hypot(q[0, 0] - (x - a), q[0, 1] - (y - b)) <= 13:
                return -n
        for n, q in self._spots(i).items():
            if math.hypot(q[0] - (x - a), q[1] - (y - b)) <= 13:
                return n
        got = self.face_at(x, y)
        if not got or self.shown.faces[got[0]]["kind"] != "cylinder":
            return 0
        best, most = 0, 2 * self.shown.faces[got[0]].get("radius", 0) + 14 * self._scale(i, got[1])
        for n, parts in self.folds.get("bends") or ():
            for s in parts:
                p, v = np.array(s[0]), np.array(s[1]) - s[0]
                far = float(np.linalg.norm(p + v * np.clip((got[1] - p) @ v / max(v @ v, 1e-12), 0, 1) - got[1]))
                if far < most:
                    best, most = n, far
        return best

    def promise(self, r: dict | None, fid: str = "", say: str = "") -> None:
        """Enseña lo que añadiría la operación `fid` de una prueba, encima de la pieza de ahora. None = nada."""
        self.promised, self.promise_say = [], ("", None)
        if self.sc:
            self.sc["nodes"] = [n for n in self.sc["nodes"] if n["id"] != "ghost-promise"]
        if r and r.get("mesh"):
            s = G.Shown(r)
            new = {k for k, f in enumerate(s.faces) if any(n.startswith(fid + "/") for n in f["names"])}
            tri = s.tri[np.isin(s.face, sorted(new))]
            if len(tri):
                mat = SC.add_material(self.sc, SC.material(color=MARK, tone="mark", opacity=0.32, alpha="blend"))
                SC.add_object(self.sc, SC.prim(s.pos, tri, s.nrm, mat=mat), "Pestaña", G.ZUP, oid="ghost-promise")
                self.promised = [ln for e, ln in zip(s.edges, s.lines) if new & set(e["faces"])]
                p = s.pos[tri.reshape(-1)]
                self.promise_say = (say, p[int(np.argmax(p @ np.array(s.faces[min(new)]["frame"]["n"] if s.faces[min(new)].get("frame") else (0, 0, 1.0))))])
        self._dirty = True
        self.update()

    def trial_body(self, r: dict | None, lines: dict | None = None) -> None:
        """La pieza como quedaría, en el sitio de la de ahora, mientras se tira de un asa (y sus líneas, en una soldada). None = otra vez la de ahora."""
        if self.skel and (lines or self._lines0 is not None):
            now = self._lines0 = self._lines0 if self._lines0 is not None else self.skel.lines
            self.skel.lines = {k: (*lines[k], has) if k in lines else (a, b, has) for k, (a, b, has) in now.items()} if lines else now
            self._lines0 = now if lines else None
        if not self.sc:
            return
        new = G.Shown(r) if r and r.get("mesh") else None
        self.typed_lines = new.lines if new else []
        self._no_ghost()
        if new is None:
            self.sc["nodes"] += self._aside
            self._aside = []
        else:
            mine = [n for n in self.sc["nodes"] if self.shown and n["id"] == self.shown.oid or str(n["id"]).startswith("body-")]
            self._aside += mine
            self.sc["nodes"] = [n for n in self.sc["nodes"] if n not in mine]
            mat = SC.add_material(self.sc, SC.material(color=self.color))
            self.typed_own = True
            q = SC.prim(new.pos, new.tri, new.nrm, mat=mat)
            q["drawn"] = np.array([s for ln in new.lines for s in zip(ln, ln[1:])], float).reshape(-1, 2, 3)      # sus aristas ya vienen: no hay que buscarlas en la malla
            SC.add_object(self.sc, q, "Prueba", G.ZUP, oid="ghost-typed")
        self._dirty = True
        self.update()



    def _no_ghost(self) -> None:
        """Quita la prueba de antes, con su malla y su material: al tirar llega una nueva varias veces por segundo."""
        for n in [n for n in self.sc["nodes"] if n["id"] == "ghost-typed"]:
            self.sc["nodes"].remove(n)
            for q in (self.sc["meshes"].pop(n["mesh"], None) or {}).get("prims", ()):
                self.sc["materials"].pop(q.get("mat"), None)

    def tool_ghost(self, m, own: bool = False) -> None:
        """La herramienta de lo que se está escribiendo, encima de la pieza: (puntos, normales, triángulos, aristas) o None. `own` = en el
        color de la pieza: se está tirando de ella."""
        self.typed_lines = m[3] if m is not None else []
        if not self.sc:
            return
        had = len(self.sc["nodes"])
        self._no_ghost()
        if m is not None:
            mat = SC.add_material(self.sc, SC.material(color=self.color if own else T.WARN, tone="" if own else "warn", opacity=0.7 if own else 0.45, alpha="blend"))
            self.typed_own = own
            pos, nrm = np.asarray(m[0], float), np.asarray(m[1], float)      # un pelo por fuera: encima justo de la pieza saldría a rayas
            pos = pos + nrm * 8e-4 * float(np.linalg.norm(np.ptp(pos, axis=0)))
            q = SC.prim(pos, m[2], nrm, mat=mat)
            q["drawn"] = np.array([s for ln in m[3] for s in zip(ln, ln[1:])], float).reshape(-1, 2, 3)
            SC.add_object(self.sc, q, "Herramienta", G.ZUP, oid="ghost-typed")
        elif len(self.sc["nodes"]) == had:
            return
        self._dirty = True
        self.update()

    # --- empujar
    def begin_push(self, x: float, y: float) -> bool:
        reg = self.region_at(x, y)
        if reg:
            self._pull = reg
            self._push, self._face, self._typed = G.Push({"frame": reg["frame"]}, reg["point"], self._step(x, y, reg["point"])), -1, ""
            self._tell()
            self.update()
            return True
        got = self.face_at(x, y)
        if not got or self.shown.faces[got[0]]["kind"] != "plane":
            return False
        self._pull, self._face, self._typed = None, got[0], ""
        self._push = G.Push(self.shown.faces[got[0]], got[1], self._step(x, y, got[1]))
        pos, tri = self.shown.prism(got[0])
        self._clear_preview()
        mat = SC.add_material(self.sc, SC.material(color=MARK, tone="mark"))
        SC.add_object(self.sc, SC.prim(pos, tri, mat=mat, face=np.zeros(len(tri), int)), "Vista previa", oid="previa")
        self._move_preview()
        self.select([], [(self.shown.oid, 0, got[0])])
        self._dirty = True
        return True

    def _step(self, x, y, at) -> float:
        i = self.layout3d.at(x, y, self.width(), self.height())
        return fine_step(self._scale(i, at)) if i is not None else 1.0

    def _clear_preview(self) -> None:
        self.sc["nodes"] = [n for n in self.sc["nodes"] if n["id"] != "previa"]

    def _move_preview(self) -> None:
        d = self._push.d if self._push else 0.0
        if self._pull is None:
            m = G.ZUP @ G.stretch(self._push.face["frame"], d if abs(d) > 1e-6 else 1e-3)
            SC.node(self.sc, "previa")["matrix"] = m.tolist()
            self.set_option("xray", d < 0 or self._xray)     # hacia dentro, lo que se quita se ve a través de la pieza
        self._tell()
        self.update()

    _xray = False

    def set_xray(self, on: bool) -> None:
        self._xray = on
        self.set_option("xray", on)

    def drag_push(self, x: float, y: float, magnet: bool = True) -> None:
        ray = self._part_ray(x, y)
        if self._push and ray:
            self._push.to(*ray, magnet and self.magnet)
            self._move_preview()

    def end_push(self, d: float | None = None) -> None:
        """Suelta: con `d`, esa medida exacta."""
        if self._push is None:
            return
        got, face, pull = self._push.d if d is None else d, self._face, self._pull
        self.cancel_push()
        if abs(got) > 1e-9:
            if pull:
                self.did.emit("pull", {"sketch": pull["sketch"], "pick": self._pick_of(pull), "d": got})
            else:
                self.did.emit("push", {"face": self.shown.faces[face], "d": got})

    def _pick_of(self, reg: dict):
        """Qué contorno se guarda: nada si el croquis solo tiene uno."""
        return None if len(self.sketches[reg["sketch"]]["regions"]) == 1 else list(reg["region"]["pick"])

    def cancel_push(self) -> None:
        self._push, self._pull, self._typed, self._free = None, None, "", False
        self.set_option("xray", self._xray)
        self._clear_preview()
        self._dirty = True
        self.select([], [])
        self._tell()
        self.update()

    # --- ratón
    def _out(self, got) -> None:
        """Lo que devuelve el dibujo: si está completo, se manda."""
        self._typed = ""
        if got:
            where = self.draft.where
            self.draft = None
            self.did.emit(got[0], {"where": where, **got[1]})
        self._tell()
        self.update()

    def _start_draft(self, x, y, mods) -> bool:
        where = self.plane_at(x, y)
        if where is None:
            self.said.emit("Solo se puede dibujar en una cara plana: esta es curva")
            return False
        if self.work == "sketch":
            self.did.emit("sketch", {"where": where})
            return False
        if self.work in ON_FACE and isinstance(where, str):
            self.said.emit(("El agujero" if self.work == "hole" else "La ranura") + " va en una cara plana de la pieza")
            return False
        s = self._point(x, y, where, None, not mods & Qt.ControlModifier)
        if s is None:
            return False
        if self.work == "hole":
            self.did.emit("hole", {"where": where, "c": s.p})
            return False
        self.draft = DR.Draft(self.work, where, self.sides, self.by_radius)
        self.draft.click(s.p)
        self._tell()
        return True

    def _draft_point(self, x, y, mods) -> DR.Snap | None:
        d = self.draft
        first = [("start", d.pts[0])] if d.tool in DR.CHAIN and len(d.pts) > 2 - (d.tool == "arc") else []
        s = self._point(x, y, d.where, d.last, not mods & Qt.ControlModifier, first)
        return s and d.round(s)

    def mousePressEvent(self, e) -> None:
        x, y, lay, w, h = e.position().x(), e.position().y(), self.layout3d, self.width(), self.height()
        i = lay.at(x, y, w, h)
        if self.open and e.button() == Qt.LeftButton and not self._press and i is not None and not lay.splitter(x, y, w, h) and self.ready \
                and not e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier) and self.open.press(x, y):
            self.set_active(i)
            self._press = {"mine": True, "button": e.button(), "at": (x, y), "moved": False, "first": False, "open": True}
            return
        if e.button() == Qt.LeftButton and not self._press and i is not None and not lay.splitter(x, y, w, h) and self.cutter.press(x, y):
            self.set_active(i)
            self._press = {"mine": True, "button": e.button(), "at": (x, y), "moved": False, "first": False, "cut": True}
            return
        if self.grips and e.button() == Qt.LeftButton and not self._press and i is not None and not lay.splitter(x, y, w, h) and self.ready and self.grips.press(x, y):
            self.set_active(i)
            self._press = {"mine": True, "button": e.button(), "at": (x, y), "moved": False, "first": False, "grip": True}
            return
        if e.button() != Qt.LeftButton or self._press or i is None or lay.splitter(x, y, w, h) or not self.ready \
                or self.work in LOOK:
            return super().mousePressEvent(e)
        self.set_active(i)
        if self._cube_click(i, x, y):
            return
        mine = {"mine": True, "button": e.button(), "at": (x, y), "moved": False, "first": False}
        if self.stamp and e.button() == Qt.LeftButton and self.stamp.press(x, y):
            self._press = {**mine, "stamp": True}
            return
        if self.work in DRAW + ("hole", "sketch"):
            if self.draft is None:
                mine["first"] = self._start_draft(x, y, e.modifiers())
            else:
                s = self._draft_point(x, y, e.modifiers())
                if s:
                    self._out(self.draft.click(s.p))
            self._press = mine
        elif self.work == "push":
            if self._push:                                   # segundo clic: ahí se queda
                self._press = {**mine, "end": True}
                self.drag_push(x, y, not e.modifiers() & Qt.ControlModifier)
            elif self.begin_push(x, y):
                self._press = mine
            else:
                if self.face_at(x, y):
                    self.said.emit("Solo se puede empujar una cara plana: esta es curva")
                super().mousePressEvent(e)
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        x, y, p = e.position().x(), e.position().y(), self._press
        free = not e.modifiers() & Qt.ControlModifier
        if p and p.get("cut"):
            return self.cutter.move(x, y, not free)
        if p and p.get("grip"):
            return self.grips.move(x, y, not free) if self.grips else None
        if p and p.get("open"):
            return self.open.move(x, y, not free) if self.open else None
        if p and p.get("stamp"):
            return self.stamp.move(x, y, not free) if self.stamp else None
        if p and p.get("mine"):
            if abs(x - p["at"][0]) + abs(y - p["at"][1]) >= DRAG:
                p["moved"] = True
            if self._push and not self._typed:
                self.drag_push(x, y, free)
        elif p:
            return super().mouseMoveEvent(e)
        elif self._push and self._free and not self._typed:
            self.drag_push(x, y, free)
        else:
            super().mouseMoveEvent(e)
        if self.draft:
            s = self._draft_point(x, y, e.modifiers())
            if s:
                self._hover = {"snap": s, "where": self.draft.where}
                self.draft.hover(s.p)
                self._tell()
                self.update()
        elif not p and not self._push:
            self._look(x, y, e.modifiers())

    def _look(self, x, y, mods) -> None:
        """Lo que se marcaría al pulsar ahora."""
        if self.cutter.look(x, y):
            return
        if self.grips and self.grips.look(x, y):
            return
        if self.skel and self.skel.look(x, y):
            return
        if self.open and self.work not in DRAW:
            return self.open.look(x, y)
        old, new = self._hover, {}
        if self.work == "sketch" and self.ready:
            where = self.plane_at(x, y)
            new = {"where": where} if where is not None else {}
        elif self.work in DRAW + ("hole",) and self.ready:
            where = self.plane_at(x, y)
            if where is not None and not (self.work in ON_FACE and isinstance(where, str)):
                new = {"where": where, "snap": self._point(x, y, where, None, not mods & Qt.ControlModifier)}
        elif self.work == AX.TOOL and self.shown:
            got = AX.touch(self, x, y)
            new = {"aux": got} if got else {}
        elif self.work in SW.WAYS and self.stamp:
            got = self.stamp.touch(x, y)
            new = {"way": got} if got else {}
        elif self.work in ("push", "revolve") and self.ready:
            reg = self.region_at(x, y)
            got = None if reg or self.work == "revolve" else self.face_at(x, y)
            new = {"region": reg} if reg else {"where": self.shown.faces[got[0]]} if got and \
                self.shown.faces[got[0]]["kind"] == "plane" else {}
        elif self.work == "project":
            if self.onto is None:
                got = self.face_at(x, y)
                new = {"where": self.shown.faces[got[0]]} if got and self.shown.faces[got[0]]["kind"] == "plane" else {}
            else:
                got = self.other_edge_at(x, y)
                new = {"other": got} if got else {}
        elif self.work in EDGE:
            k = self.edge_at(x, y)
            new = {"edge": k} if k >= 0 else {}
        if new or old:
            self._hover = new
            self.update()

    def leaveEvent(self, e) -> None:
        super().leaveEvent(e)
        if self._hover and not self.draft:
            self._hover = {}
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        p = self._press
        if not p or not p.get("mine"):
            return super().mouseReleaseEvent(e)
        if e.button() != p["button"]:
            return
        self._press = None
        if p.get("cut"):
            return self.cutter.release()
        if p.get("grip"):
            return self.grips.release() if self.grips else None
        if p.get("open"):
            return self.open.release() if self.open else None
        if p.get("stamp"):
            return self.stamp.release() if self.stamp else None
        if self._push:
            if p.get("end") or (p["moved"] and not self._typed):
                self.end_push()
            else:
                self._free = True                            # un clic: la cara queda cogida y sigue al ratón
        elif self.draft and p["first"] and p["moved"] and self.draft.arc_end is None:
            s = self._draft_point(e.position().x(), e.position().y(), e.modifiers())      # arrastrar también dibuja
            if s:
                self._out(self.draft.click(s.p))

    def mouseDoubleClickEvent(self, e) -> None:
        if self._opens(e):
            return
        if self.work in LOOK or e.button() == Qt.MiddleButton:
            return super().mouseDoubleClickEvent(e)
        if self.draft and self.draft.bends and e.button() == Qt.LeftButton:
            self._out(self.draft.finish())
        elif not self.draft and not self._push:
            self.mousePressEvent(e)

    def _opens(self, e) -> bool:
        x, y = e.position().x(), e.position().y()
        return bool(self.work == "select" and e.button() == Qt.LeftButton and self.ready and not self.open and self.opens and self.opens(x, y))

    laser_click = None                       # con «Piezas para láser», quién se queda el clic

    def _click(self, x: float, y: float, add: bool) -> None:
        """Un clic que no dibuja: elegir caras, aristas o un contorno."""
        w = self.work
        if self.open:
            return self.open.click(x, y, add)
        if self.laser_click and self.laser_click(x, y):
            return
        if self.skel and self.skel.click(x, y, add):
            return
        if w == "unfold":
            return self.did.emit("fold", self.fold_at(x, y))
        if w == "project":
            if self.onto is None:
                got = self.face_at(x, y)
                f = self.shown.faces[got[0]] if got else None
                if f is None or f["kind"] != "plane" or not f.get("ref"):
                    self.said.emit("Toca una cara plana de la pieza que editas: ahí se copia la arista")
                    return
                self.onto = f
                self.said.emit("Ahora toca la arista de la otra pieza")
            else:
                got = self.other_edge_at(x, y)
                if got is None:
                    self.said.emit("Toca una arista de otra pieza")
                    return
                self.did.emit("project", {"where": self.onto, "edge": {**got[0]["shown"].edges[got[1]], "path": got[0]["shown"].lines[got[1]]}, "m": got[0]["m"], "piece": got[0]["name"]})
            self._hover = {}
            return self.update()
        if w in PLACE:
            k = self.body_at(x, y)
            if k and k != self.held_body:
                self.did.emit("body", {"body": k})
            return
        if w in MIX:
            k = self.body_at(x, y)
            if k:
                self.did.emit("body", {"body": k})
            return
        if w == AX.TOOL:
            return self.did.emit("aux", {"tap": AX.touch(self, x, y)})
        if w in SW.WAYS:
            return self.did.emit("way", self.stamp and self.stamp.touch(x, y))
        if w == "select" and self.aux and self.edge_at(x, y) < 0 and (g := AX.at_helper(self, x, y)):
            return self.did.emit("aux_pick", g["id"])
        if w == "text3d":
            got = self.face_at(x, y)
            if got:
                self.select([], [(self.shown.oid, 0, got[0])])
                self.did.emit("relief", {"face": self.shown.faces[got[0]], "p": got[1]})
            return
        if w in JEWEL:
            g, got = self.gem_at(x, y), self.face_at(x, y)
            if g or got:
                self.did.emit("jewel", {"gem": g, "face": self.shown.faces[got[0]] if got else None, "p": got[1] if got else None})
            return
        if w in GC.PUT:
            got = self.face_at(x, y)
            if got:
                self.select([], [(self.shown.oid, 0, got[0])])
                self.did.emit("gem", {"face": self.shown.faces[got[0]], "p": got[1]})
            return
        if w in GC.TOOLS:
            g = self.gem_at(x, y)
            if g:
                self.did.emit(w, g["of"])
            return
        if w == "revolve":
            reg = self.region_at(x, y)
            if reg:
                self.did.emit("revolve", {"sketch": reg["sketch"], "region": reg["region"], "pick": self._pick_of(reg)})
            else:
                self.said.emit("Toca un contorno cerrado de un croquis sin usar")
            return
        edge = self.edge_at(x, y) if w in EDGE + ("linear", "circular", "select") else -1
        if w in EDGE:                                        # cada clic añade o quita
            if edge >= 0:
                self.edges = [k for k in self.edges if k != edge] + [edge] * (edge not in self.edges)
        elif edge >= 0:
            self.edges = [k for k in self.edges if k != edge] + [edge] * (edge not in self.edges) if add else [edge]
            self.select([], self.faces if add else [])
        else:
            got = self.face_at(x, y)
            key = None if got is None else (self.shown.oid, 0, got[0])
            if w in ("shell", "skim"):
                add = w == "shell"
            if not add:
                self.edges = []
            new = [] if key is None else [key]
            if got is None and w == "select" and (other := self.around_at(x, y)):
                self.touched.emit(other)
            self.select([], [f for f in self.faces if f not in new] + [f for f in new if f not in self.faces] if add else new)
            self.picked.emit(got)
        self.chosen.emit()
        self.update()

    def hush(self) -> None:
        """Lo elegido sigue elegido, pero sin el tinte de encima hasta que se toque otra cosa: para ver el color que se le acaba de poner."""
        self.quiet = True
        self._sel_dirty = True
        self.update()

    def select(self, nodes=(), faces=()) -> None:
        self.quiet = False
        super().select(nodes, faces)

    def _sync(self) -> None:
        keep = self.faces
        if self.quiet and self._sel_dirty:
            self.faces = []
        self.cutter.dress()
        new = self._dirty
        super()._sync()
        if new and self.jewel and any(str(n["id"]).startswith("gem-") for n in self.sc["nodes"]):
            self.r.look_around()                              # las piedras ven el metal que las sujeta
        self.faces = keep

    def chosen_faces(self) -> list[dict]:
        return [self.shown.faces[f[2]] for f in self.faces if self.shown and f[0] == self.shown.oid]

    def chosen_edges(self) -> list[dict]:
        return [self.shown.edges[k] for k in self.edges] if self.shown else []

    def mark(self, fid) -> None:
        """Lo elegido en el árbol (una operación o varias): sus caras y su croquis, en las cuatro vistas."""
        ids = {fid} if isinstance(fid, str) else set(fid)
        self.marked = ids & set(self.sketches)
        self.edges = []
        if self.shown and not self._push:
            mine = [i for i, f in enumerate(self.shown.faces) if any(n.split("/", 1)[0] in ids for n in f["names"])]
            if len(mine) == len(self.shown.faces):            # es la pieza entera (un importado): pintarla no dice nada
                mine = []
            self.select([], [(self.shown.oid, 0, i) for i in mine])
        self.update()

    # --- teclado
    def event(self, e) -> bool:
        """Con una herramienta en la mano los números son la medida, no las vistas (0, 1, 3 y 7)."""
        if e.type() in (e.Type.ShortcutOverride, e.Type.KeyPress) and e.key() == Qt.Key_Tab and self.skel and self.skel.on and self.work in WD.DRAW:
            if e.type() == e.Type.KeyPress:                     # Tab cambia de plano al dibujar en 3D; no pasa a otro control
                self.skel.key(e)
            e.accept()
            return True
        if e.type() == e.Type.ShortcutOverride and e.text() and e.text() in "0123456789,.-" and (self.open or self.grips and self.grips.held or self.work not in LOOK + WD.CALM + JEWEL) \
                and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e) -> None:
        if self.grips and self.grips.key(e):
            return
        if self.open and self.open.key(e):
            return
        if self.skel and self.skel.key(e):
            return
        if self.work in WD.CALM:
            return super().keyPressEvent(e)
        t, k = e.text(), e.key()
        enter = k in (Qt.Key_Return, Qt.Key_Enter)
        if self.work in JEWEL:                               # las medidas se escriben en el panel
            return self.did.emit("enter", "") if enter else self.toolWanted.emit("select") if k == Qt.Key_Escape else super().keyPressEvent(e)
        if self.work in PLACE:
            if enter and not self._text:
                self.did.emit("enter", "")
            elif k == Qt.Key_Escape and not (self._live or self._text):
                self.did.emit("place_back", None)
            elif self._drag is None and t and t in "0123456789,.-":
                self.said.emit("Toca antes una flecha: la medida va en ese eje" if self.work == "move" else "Toca antes un aro: los grados van en ese eje")
            else:
                super().keyPressEvent(e)
                self.update()
            return
        if self.work == "unfold" and k == Qt.Key_Escape:
            return self.did.emit("fold", 0) if self.folds.get("sel") else self.toolWanted.emit("select")
        if self.work in LOOK and not self._typed:
            if k == Qt.Key_Escape and self.work == "select" and (self.faces or self.edges):
                self.edges = []
                self.select([], [])
                self.chosen.emit()
                return
            if k == Qt.Key_Escape and not self.points:
                return self.toolWanted.emit("select")
            return super().keyPressEvent(e)
        if k == Qt.Key_Escape:
            if not self.cancel():
                self.toolWanted.emit("select")
        elif enter:
            text, self._typed = self._typed, ""
            try:
                if self._push:
                    v = GZ.number(text)
                    if v is not None:
                        self.end_push(v)
                elif self.draft:
                    self._out(self.draft.typed(text) if text else self.draft.finish())
                else:
                    self.did.emit("enter", text)
            except ValueError as err:
                self.said.emit(claro(err))
        elif k == Qt.Key_Backspace and (self._typed or self.draft):
            if self._typed:
                self._typed = self._typed[:-1]
            elif not self.draft.back():
                self.draft = None
        elif t and t in "0123456789,.-" or t and t in "xX×;*" and self._typed:
            self._typed += t
            v = GZ.number(self._typed)
            if self._push and v is not None:
                self._push.d = v
                self._move_preview()
        else:
            return super().keyPressEvent(e)
        self._tell()
        self.update()

    # --- pintar encima
    def paint_over(self, p) -> None:
        for i, (x, y, w, h) in self.layout3d.rects(self.width(), self.height()).items():
            p.save()
            p.setClipRect(x, y, w, h)
            p.translate(x, y)
            self._over(p, self.layout3d.cams[i], w, h)
            self.cutter.paint(p, self.layout3d.cams[i], w, h)
            if self.balance:
                from forms_mass_ui import paint
                paint(p, self.layout3d.cams[i], w, h, self.balance)
            if self.blank:
                from forms_laser_view import paint
                paint(p, self.layout3d.cams[i], w, h, self.blank)
            if self.tags or self.lost_at:
                import forms_colors_ui
                forms_colors_ui.paint(p, self.layout3d.cams[i], w, h, self.tags, self.lost_at)
            p.restore()
            if self.layout3d.mode == "quad" and len(self.layout3d.shown()) > 1:
                on = i == self.layout3d.active
                p.setPen(QPen(QColor(MARK if on else T.LINE), 2 if on else 1))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(x + 1, y + 1, w - 2, h - 2))

    def still(self, p, cam, w, h, key, draw) -> None:
        """Lo que no cambia mientras se arrastra, pintado una sola vez: `draw(pintor)`. Se repite si cambia `key`, la cámara o el tamaño."""
        k = self.devicePixelRatioF()
        i = next((i for i, c in enumerate(self.layout3d.cams) if c is cam), 0)
        key = (key, GZ.state(cam), w, h, k)
        old = self._stills.get(i, (None, None))
        if old[0] != key:                                      # la primera vez, tal cual: al girar la vista cambia en cada imagen y guardarla no serviría
            self._stills[i] = (key, None)
            draw(p)
            return
        if old[1] is None:
            pm = QPixmap(max(1, math.ceil(w * k)), max(1, math.ceil(h * k)))
            pm.setDevicePixelRatio(k)
            pm.fill(Qt.transparent)
            q = QPainter(pm)
            q.setRenderHints(p.renderHints())
            q.setFont(p.font())
            draw(q)
            q.end()
            self._stills[i] = (key, pm)
        p.drawPixmap(QPointF(0, 0), self._stills[i][1])

    def many(self, p, cam, w, h, lines, color, width=1.6, style=Qt.SolidLine) -> None:
        """Muchas líneas del mismo color: se proyectan de una vez y se pintan una a una (en un solo trazado, Qt tarda seis veces más)."""
        if not lines:
            return
        n = [len(ln) for ln in lines]
        q, ok = GZ.project(cam, w, h, np.concatenate([np.asarray(ln, float).reshape(-1, 3) for ln in lines]) @ UP.T)
        a = 0
        p.setPen(QPen(QColor(color), width, style, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        for k in n:
            if ok[a:a + k].all():
                p.drawPolyline(polygon(q[a:a + k]))
            a += k

    def _path(self, cam, w, h, pts, close=False) -> QPainterPath | None:
        q, ok = GZ.project(cam, w, h, np.array(pts, float).reshape(-1, 3) @ UP.T)
        if not ok.all():
            return None
        out = QPainterPath()
        out.addPolygon(polygon(q))
        if close:
            out.closeSubpath()
        return out

    def _over(self, p, cam, w, h) -> None:
        soft = QColor(MARK)
        soft.setAlpha(70)

        def line(pts, color, width=1.6, style=Qt.SolidLine):
            q = self._path(cam, w, h, pts)
            if q is not None:
                p.setPen(QPen(QColor(color), width, style, Qt.RoundCap, Qt.RoundJoin))
                p.setBrush(Qt.NoBrush)
                p.drawPath(q)

        def fill(rings, frame, color, d=0.0):
            path = QPainterPath()
            path.setFillRule(Qt.OddEvenFill)
            for r in rings:
                q = self._path(cam, w, h, self._lift(frame, r, d), True)
                if q is None:
                    return
                path.addPath(q)
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawPath(path)

        def dot(at, color, r=4.0):
            q, ok = GZ.project(cam, w, h, UP @ np.array(at, float))
            if ok[0]:
                p.setPen(QPen(QColor(T.CHROME), 1.2))
                p.setBrush(QColor(color))
                p.drawEllipse(QPointF(*map(float, q[0])), r, r)
            return q[0] if ok[0] else None
        # croquis sin usar, y el elegido en el árbol
        for fid, s in self.sketches.items():
            if self.open and fid == self.open.fid:
                continue
            mark = fid in self.marked
            if not (s["free"] or mark):
                continue
            for r in s["regions"] if s["free"] or self.work != "select" else ():
                fill(r["rings"], s["frame"], soft)
            for ln, cons in s["lines"]:
                line(self._lift(s["frame"], ln), MARK if mark or not cons else T.TECH if s.get("taken") or s.get("aux") else T.MUTED, 2.4 if mark else 1.6,
                     Qt.DashLine if cons else Qt.SolidLine)
            for q in s["points"]:
                dot(self._lift(s["frame"], [q])[0], MARK, 3.0)
        self._over_threads(p, cam, w, h)
        self._over_roles(p, cam, w, h, line)
        if self.held_body and self.shown:                    # dónde estaba, a trazos; cuál es, con su borde
            on = [ln for e, ln in zip(self.shown.edges, self.shown.lines) if e.get("body") == self.held_body]
            now = TO @ np.array(SC.node(self.sc, self.held()[0])["matrix"], float)[:3] if self.held() else None
            if now is not None:
                away = not np.allclose(now, np.eye(4)[:3], atol=1e-9)
                for ln in on:
                    if away:
                        line(ln, T.MUTED, 1.2, Qt.DashLine)
                    line(np.array(ln) @ now[:, :3].T + now[:, 3], MARK, 1.8)
        # aristas elegidas y lo que hay bajo el cursor
        for k in self.edges:
            line(self.shown.lines[k], MARK, 3.4)
        hov = self._hover
        if hov.get("edge", -1) >= 0 and self.shown and hov["edge"] < len(self.shown.lines) and hov["edge"] not in self.edges:
            line(self.shown.lines[hov["edge"]], RI.STRONG, 3.0)
        if hov.get("region") and not self._push:
            fill(hov["region"]["region"]["rings"], hov["region"]["frame"], soft)
        if hov.get("other"):
            a, k = hov["other"]
            ln = np.array(a["shown"].lines[k], float) @ a["m"][:3, :3].T + a["m"][:3, 3]
            line(ln, T.TECH, 3.2)
            self._tag(p, cam, w, h, ln[len(ln) // 2], a["name"], T.TECH)
        where = self.draft.where if self.draft else hov.get("where") or self.onto
        if isinstance(where, dict) and self.shown and not self._push:
            for e, ln in zip(self.shown.edges, self.shown.lines):
                if any(self.shown.faces[k] is where for k in e["faces"]):
                    line(ln, MARK, 2.0)
        if self._push:
            self._over_push(p, cam, w, h, line, fill)
        own = self.typed_own or bool(self._aside)
        if own:                                                # las aristas de la pieza nueva, por debajo de las rayas de la de antes
            self.many(p, cam, w, h, self.typed_lines, T.CHROME, 1.2)
        if self.open:
            self.open.over(p, cam, w, h, line, dot)
        self._over_draft(p, cam, w, h, line, dot)
        if self.skel:
            self.skel.over(p, cam, w, h, line, dot)
        if self.aux or hov.get("aux"):
            AX.paint(self, p, cam, w, h, line, dot)
        if self.stamp:
            self.stamp.over(p, cam, w, h, line, dot)
        for at in self.where_bad:
            dot(at, T.DANGER, 5.0)
        for ln in self.typed_lines:
            if not own:
                line(ln, T.WARN, 2.0)
        if self.open:
            self.open.top(p, cam, w, h)
        if self.grips and self.shown:
            self.grips.before(p, cam, w, h)
            self.grips.top(p, cam, w, h)
        for ln in self.promised:
            line(ln, MARK, 1.4, Qt.DashLine)
        if self.promised and self.promise_say[0]:
            self._tag(p, cam, w, h, self.promise_say[1], self.promise_say[0])
        if self.work == "unfold" and self.folds:
            self._over_folds(p, cam, w, h, line)

    def _over_folds(self, p, cam, w, h, line) -> None:
        """Los pliegues numerados, el elegido marcado y el aviso que se está mirando."""
        from forms_sheet_view import number
        sel = self.folds.get("sel")
        for n, parts in self.folds.get("bends") or ():
            for s in parts if n == sel else ():
                line(s, MARK, 3.4)
        i = next(k for k, c in enumerate(self.layout3d.cams) if c is cam)
        for n, q in self._spots(i).items():
            number(p, QPointF(*map(float, q)), n, n == sel)
        if self.folds.get("marks"):
            from forms_sheet_fix_view import badge
            for n, p3, color, on, done in self.folds["marks"]:
                q, ok = GZ.project(cam, w, h, UP @ np.array(p3, float))
                if ok[0]:
                    badge(p, QPointF(*map(float, q[0])), str(n), color, on, done)
        note = self.folds.get("note")
        if note:
            q, ok = GZ.project(cam, w, h, UP @ np.array(note[0], float))
            if ok[0]:
                p.setPen(QPen(QColor(note[2]), 3))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(*map(float, q[0])), 13, 13)
                self._tag(p, cam, w, h, note[0], note[1], note[2])

    def _over_roles(self, p, cam, w, h, line) -> None:
        """Al combinar: cuál es la pieza y cuál la herramienta, con su color y su nombre."""
        if not self.roles or not self.shown:
            return
        look = {"piece": (MARK, "Pieza"), "tool": (T.WARN, "Herramienta")}
        for e, ln in zip(self.shown.edges, self.shown.lines):
            if e.get("body") in self.roles:
                line(ln, look[self.roles[e["body"]]][0], 1.8)
        for k, role in self.roles.items():
            if k in self.role_at:
                self._tag(p, cam, w, h, self.role_at[k], look[role][1], look[role][0])

    def _over_threads(self, p, cam, w, h) -> None:
        """El nombre de cada rosca, una vez por operación (su halo lo pinta la escena: `forms.halo`)."""
        marks, said = (self.shown.result.get("threads") if self.shown else None) or [], set()
        many = {}
        for m in marks:
            m["key"] = (m["feature"], m["left"] != m["want"])         # las que han quedado al revés se dicen aparte, en rojo
            many[m["key"]] = many.get(m["key"], 0) + 1
        for m in marks:
            n, eye = np.array(m["n"], float), UP.T @ (cam.eye() - (cam.target if cam.ortho else 0))
            ends = [(m["from"], -n)] + ([(m["to"], n)] if m["through"] else [])
            for z, out in ends:
                at = np.array(m["at"]) + n * z
                if m.get("body") == self.held_body:
                    at = self.carry[:3, :3] @ at + self.carry[:3, 3]
                if float((eye - (0 if cam.ortho else at)) @ out) <= 0:       # de espaldas no se ve
                    continue
                if m["key"] not in said:
                    said.add(m["key"])
                    k, bad = many[m["key"]], m["key"][1]
                    self._tag(p, cam, w, h, at, (f"{k} × " if k > 1 else "") + m["label"] + (" al revés" if bad else ""), T.DANGER if bad else None)

    def _over_push(self, p, cam, w, h, line, fill) -> None:
        d, pu = self._push.d, self._pull
        if pu:
            veil = QColor(T.DANGER if d < 0 and self.shown else MARK)
            veil.setAlpha(90)
            fr = pu["frame"]
            fill(pu["region"]["rings"], fr, veil, d)
            for r in pu["region"]["rings"]:
                for t in (0.0, d):
                    line(self._lift(fr, r + r[:1], t), RI.STRONG, 1.6)
                for q in r if len(r) < 13 else r[:: max(1, len(r) // 4)]:
                    line(np.vstack([self._lift(fr, [q]), self._lift(fr, [q], d)]), RI.STRONG, 1.2)
        self._tag(p, cam, w, h, self._push.p + self._push.n * d, (self._typed + "▏ mm") if self._typed else GZ.show(d))

    def _over_draft(self, p, cam, w, h, line, dot) -> None:
        hov, d = self._hover, self.draft
        s: DR.Snap | None = hov.get("snap")
        fr = G.frame_of(d.where) if d else G.frame_of(hov["where"]) if s and hov.get("where") is not None else None
        if fr is None:
            return
        if d:
            for ln in d.lines():
                line(self._lift(fr, ln), RI.STRONG, 2.0)
            for q in d.pts:
                dot(self._lift(fr, [q])[0], RI.STRONG, 3.2)
        if s:
            col = AXIS[s.axis] if s.axis >= 0 else QColor(T.SNAP if s.text else RI.STRONG)
            if s.axis >= 0 and d and d.last:                 # la guía toma el color del eje
                a, b = self._lift(fr, [d.last, s.p])
                line(np.vstack([a - (b - a) * 20, b + (b - a) * 20]), col, 1.2, Qt.DashLine)
            dot(self._lift(fr, [s.p])[0], col, 4.0)
            what, much = d.measure() if d else ("", "")
            text = " · ".join(t for t in ((self._typed + "▏") if self._typed else much, s.text) if t)
            if text:
                self._tag(p, cam, w, h, self._lift(fr, [s.p])[0], text, col if s.text else None)

    def _tag(self, p, cam, w, h, at, text: str, edge=None) -> None:
        q, ok = GZ.project(cam, w, h, UP @ np.array(at, float))
        if not ok[0]:
            return
        wide = p.fontMetrics().horizontalAdvance(text) + 18
        box = QRectF(min(q[0, 0] + 14, w - wide - 6), max(6.0, q[0, 1] - 34), wide, 24)
        p.setPen(QPen(QColor(edge), 1.2) if edge is not None else QPen(QColor(T.EDGE), 1))
        p.setBrush(QColor(T.CHROME))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(box, Qt.AlignCenter, text)


def title(viewer, i: int) -> str:
    """El nombre de lo que enseña un hueco."""
    lay = viewer.layout3d
    name = getattr(lay.cams[i], "view", "") or ORDERS[lay.order][i]
    return "Perspectiva" if name == "persp" else "De frente" if name == "sketch" else VIEWS[name][0]
