"""FORMS: copiar un croquis a otra cara o plano, y cambiarlo de sitio con lo que sale de él (D-514). Las cuentas y la receta, en `forms.sketch_place`.

Es un modo de la herramienta «Croquis»: primero se toca dónde va; luego se arrastra, se gira con su asa o se escriben sus medidas, y «Colocar» lo hace en un paso.
"""
from __future__ import annotations

import copy
import math

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPen

import forms_sketch_start as SKN
import forms_sweep_card as SW
import settings_link as SL
import render_icons as RI
import theme as T
from forms import doc as D
from forms import draft as DR
from forms import gestures as G
from forms import sketch_place as SP
from textos import claro

tr = SL.tr
NEAR, ARM = 9.0, 30.0                                        # píxeles: lo que coge, y lo que sobresale el asa de girar
CLIP: dict = {}                                              # el croquis copiado: vale entre piezas mientras el programa está abierto


# ---------------------------------------------------------------------------------------------- en el lienzo
class Layer:
    """El croquis que se está colocando, en su plano: se arrastra entero y se gira por el asa."""

    def __init__(self, canvas, view, k: dict, at: list | None):
        self.c, self.v, self.k, self.at, self.drag = canvas, view, k, at, None

    _at = SW.Layer._at

    def _moved(self, pts) -> list:
        return [SP.moved(q, self.at) for q in pts]

    def _middle(self) -> tuple[float, float]:
        return SP.moved(self.k["c"], self.at)

    def _hand(self, px: float) -> tuple[float, float]:
        c, a = self._middle(), math.radians((self.at or [0, 0, 0])[2])
        r = self.k["tall"] / 2 + ARM * px
        return c[0] - math.sin(a) * r, c[1] + math.cos(a) * r

    def _where(self, x, y):
        """(punto del plano, mm por píxel) o None."""
        ray, i = self.c._part_ray(x, y), self.c.layout3d.at(x, y, self.c.width(), self.c.height())
        p = G.on_plane(self.k["frame"], *ray) if ray and i is not None else None
        return None if p is None else ((float(p[0]), float(p[1])), self.c._scale(i, self.c._lift(self.k["frame"], [p])[0]))

    def grabs(self, x, y) -> str:
        got = self._where(x, y)
        if not got:
            return ""
        p, px = got
        if math.dist(p, self._hand(px)) <= (NEAR + 3) * px:
            return "turn"
        if any(DR.inside([self._moved(r) for r in reg["rings"]], p) for reg in self.k["look"]["regions"]):
            return "move"
        for ln, _c in self.k["look"]["lines"]:
            q = np.array(self._moved(ln))
            a, d = q[:-1], q[1:] - q[:-1]
            t = np.clip(((np.array(p) - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0, 1)
            if np.hypot(*(a + d * t[:, None] - p).T).min() <= NEAR * px:
                return "move"
        return "move" if any(math.dist(p, q) <= NEAR * px for q in self._moved(self.k["look"]["points"])) else ""

    def press(self, x, y) -> bool:
        how = self.grabs(x, y)
        if how:
            m = self._middle()
            self.drag = (how, self._where(x, y)[0], m)
        return bool(how)

    def move(self, x, y, free: bool) -> None:
        got = self._where(x, y)
        if not (got and self.drag):
            return
        (p, px), (how, p0, m) = got, self.drag
        stick = self.c.magnet and not free
        if how == "turn":
            c = self._middle()
            a = math.degrees(math.atan2(p[1] - c[1], p[0] - c[0])) - 90
            a = round(a / 15) * 15 if stick else round(a, 1)
            return self.v.put_at(a=float((a + 180) % 360 - 180), live=True)
        q = [m[i] + p[i] - p0[i] for i in (0, 1)]
        if stick:                                            # al centro de la cara, en cada eje; si no, a milímetros enteros
            q = [self.k["mid"][i] if abs(q[i] - self.k["mid"][i]) <= NEAR * px else round(q[i]) for i in (0, 1)]
        self.v.put_at(x=round(q[0], 4) + 0.0, y=round(q[1], 4) + 0.0, live=True)

    def release(self) -> None:
        self.drag = None
        self.v._show()

    def over(self, p, cam, w, h, line, dot) -> None:
        from forms_canvas import MARK as ACCENT
        fr = self.k["frame"]
        for ln, cons in self.k["look"]["lines"]:
            line(self.c._lift(fr, self._moved(ln)), ACCENT, 2.4, Qt.DashLine if cons else Qt.SolidLine)
        for q in self._moved(self.k["look"]["points"]):
            dot(self.c._lift(fr, [q])[0], ACCENT, 3.0)
        m, mid = self._middle(), self.k["mid"]
        for i in (0, 1):                                     # alineado con el centro de la cara
            if self.k["face"] and abs(m[i] - mid[i]) < 1e-4:
                r = self.k["tall"] / 2 + 8
                a, b = [[*m], [*m]]
                a[1 - i], b[1 - i] = min(m[1 - i], mid[1 - i]) - r, max(m[1 - i], mid[1 - i]) + r
                line(self.c._lift(fr, [a, b]), T.SNAP, 1.2, Qt.DashLine)
        at = self.c._lift(fr, [m])[0]
        px = self.c._scale(self.c.layout3d.cams.index(cam), at) if cam in self.c.layout3d.cams else 1.0
        top = self.c._lift(fr, [self._hand(px)])[0]
        line(np.array([at, top]), RI.STRONG, 1.4, Qt.SolidLine)
        q = self._at(cam, w, h, top)
        if q is not None:
            p.setPen(QPen(QColor(T.CHROME), 1.6))
            p.setBrush(QColor(RI.STRONG))
            p.drawEllipse(QPointF(q), 6.5, 6.5)
        dot(at, RI.STRONG, 3.0)


# ---------------------------------------------------------------------------------------------- el panel
def fill(ui) -> None:
    from forms_hole_card import _field, _seg
    from forms_panels import button, label
    from PySide6.QtWidgets import QHBoxLayout, QWidget
    v, k = ui.v, ui.v.skn["put"]
    p, ui.card, move = ui.p_lay, {}, k["how"] == "move"

    def row(*bs):
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        for b in bs:
            h.addWidget(b)
        p.addWidget(box)
    p.addWidget(label("CAMBIAR EL CROQUIS DE SITIO" if move else "COPIAR EL CROQUIS", "fmLbl"))
    p.addWidget(label(k["name"], "fmBody"))
    if k["frame"] is None:
        p.addWidget(label("Toca la cara plana donde va, o elige un plano.", "fmBody"))
    else:
        ui.put_btn = {"ok": button("Colocar", v.make_put, "Intro", True)}
        row(ui.put_btn["ok"], button("Cancelar", lambda: v.set_tool("select"), "Esc"))
        p.addWidget(label(tr("En") + " " + k["said"] + ". " + tr("Toca otra cara para llevarlo a ella."), "fmHint"))
    SKN.planes(ui, v.put_on)
    if k["home"] and not move:
        ui.plane_btn["same"] = button("En su mismo plano", lambda: v.put_on("same"), "Al lado del que copias")
        p.addWidget(ui.plane_btn["same"])
    if k["frame"] is not None:
        p.addWidget(label("DÓNDE", "fmLbl"))
        for name, key, unit in (("Centro X", "x", "mm"), ("Centro Y", "y", "mm"), ("Giro", "a", "°")):
            _field(ui, name, k["place"][key], lambda x, key=key: v.put_at(**{key: x}, live=getattr(ui, "hole_look", False)), unit=unit)
        turn = {"left": button("⟲ 90°", lambda: v.put_turn(90), "Girarlo a la izquierda"), "right": button("90° ⟳", lambda: v.put_turn(-90), "Girarlo a la derecha"),
                "mid": button("Centrar", v.put_middle, "Al centro de la cara o del plano")}
        ui.put_btn.update(turn)
        row(*turn.values())
        p.addWidget(label("Arrástralo para moverlo, y tira del asa redonda para girarlo.", "fmHint"))
        if k["how"] == "copy" and k["src"]:
            _seg(ui, (("loose", "Suelta", "Una copia aparte: cambiar una no cambia la otra"), ("linked", "Enlazada", "El mismo dibujo en los dos sitios: cambias uno y cambia el otro")),
                 "linked" if k["link"] else "loose", lambda x: v.put_link(x == "linked"), "Copia")
            p.addWidget(label("Cambias un croquis y cambian todos los enlazados." if k["link"] else "Cada una se cambia por su lado.", "fmHint"))
        if move:
            n = len(SP.family(v.part, k["src"]))
            if n:
                p.addWidget(label(tr("Se lleva lo que sale de él: ") + ", ".join(v.op_name(x) for x in SP.family(v.part, k["src"])[:6]) + ("…" if n > 6 else ""), "fmHint"))
    else:
        p.addWidget(button("Cancelar", lambda: v.set_tool("select"), "Esc"))


def props(ui, f: dict) -> None:
    """En las propiedades de un croquis: lo que se puede hacer con él, y con quién está enlazado."""
    from forms_panels import button, label
    v, fid = ui.v, f["id"]
    p, ui.sk_btn = ui.p_lay, {}
    more = SP.twins(v.part, fid)
    if more:
        p.addWidget(label("ENLAZADO", "fmLbl"))
        p.addWidget(label(linked(v, fid), "fmBody"))
        ui.sk_btn["free"] = button("Soltar el enlace", lambda: v.release_sketch(fid), "Se queda como está, y desde ahora se cambia por su lado")
        p.addWidget(ui.sk_btn["free"])
    ui.sk_btn["edit"] = button("Editar el croquis", lambda: v.open_sketch(fid), "Doble clic en el árbol")
    ui.sk_btn["copy"] = button("Copiar a otra cara o plano…", lambda: v.place_sketch(fid, "copy"), "Ctrl+C y Ctrl+V")
    ui.sk_btn["move"] = button("Cambiar de sitio…", lambda: v.place_sketch(fid, "move"), "A otra cara o plano, con lo que sale de él")
    for k in ("edit", "copy", "move"):
        p.addWidget(ui.sk_btn[k])


def linked(v, fid: str) -> str:
    """«Con Croquis 2 y Croquis 3: …», o «»."""
    more = [v.op_name(k) for k in SP.twins(v.part, fid)]
    return tr("Igual que") + " " + (more[0] if len(more) == 1 else ", ".join(more[:-1]) + tr(" y ") + more[-1]) + ". " + tr("Lo que cambies en uno cambia en todos.") if more else ""


def menu(ui, m, fid: str) -> None:
    """Lo de los croquis en el menú de una fila del árbol."""
    v = ui.v
    if D.get(v.part, fid)["type"] == "sketch":
        m.addAction(tr("Editar el croquis"), lambda: v.open_sketch(fid))
        m.addAction(tr("Copiar") + "\tCtrl+C", lambda: v.copy_sketch(fid))
        m.addAction(tr("Copiar a otra cara o plano…"), lambda: v.place_sketch(fid, "copy"))
        m.addAction(tr("Cambiar de sitio…"), lambda: v.place_sketch(fid, "move"))
        if SP.twins(v.part, fid):
            m.addAction(tr("Soltar el enlace"), lambda: v.release_sketch(fid))
    if CLIP:
        m.addAction(tr("Pegar el croquis…") + "\tCtrl+V", v.paste_sketch)
    if m.actions():
        m.addSeparator()


# ---------------------------------------------------------------------------------------------- la ventana
class PlaceMixin:
    @property
    def putting(self) -> dict | None:
        return self.skn.get("put") if self.skn and self.tool == SKN.TOOL else None

    def _the_sketch(self, fid: str = "") -> str:
        """El croquis del que se habla: el dicho, el elegido, o el de la operación elegida si solo tiene uno."""
        f = D.get(self.part, fid) if fid else self.feature()
        if f and f["type"] == "sketch":
            return f["id"]
        own = D.sketches_of(f) if f else []
        return own[0] if len(own) == 1 else ""

    def copy_sketch(self, fid: str = "") -> bool:
        fid = "" if self.skt else self._the_sketch(fid)
        if not fid:
            self.ui.say("Sal antes del croquis para copiarlo entero" if self.skt else "Elige en el árbol el croquis que quieres copiar")
            return False
        CLIP.clear()
        CLIP.update(doc=self.s.doc["id"], part=self.part.get("id"), fid=fid, name=self.op_name(fid), sketch=copy.deepcopy(D.get(self.part, fid)["sketch"]))
        try:
            CLIP["plain"] = SP.numbers(CLIP["sketch"], self._vals())
        except ValueError:
            CLIP["plain"] = CLIP["sketch"]
        self.ui.say(tr("Copiado: ") + CLIP["name"] + tr(". Ctrl+V para ponerlo en otra cara o plano"))
        return True

    def paste_sketch(self) -> bool:
        if not CLIP:
            self.ui.say("No hay ningún croquis copiado: elige uno y pulsa Ctrl+C")
            return False
        if self.skt:
            self.ui.say("Sal antes del croquis para pegar otro")
            return False
        here = CLIP["doc"] == self.s.doc["id"] and CLIP["part"] == self.part.get("id")
        src = CLIP["fid"] if here and any(f["id"] == CLIP["fid"] and f["type"] == "sketch" for f in self.part["features"]) else ""
        return self.place_sketch(src, "copy", CLIP["sketch"] if here else CLIP["plain"], CLIP["name"])

    def place_sketch(self, fid: str = "", how: str = "copy", sketch: dict | None = None, name: str = "") -> bool:
        """Empieza a colocar: `how` = «copy» (otro igual) o «move» (este mismo). Sin `sketch`, el de la operación."""
        if self.skt:
            self.finish_sketch(False)
        fid = fid if sketch is not None else self._the_sketch(fid)
        if not fid and sketch is None:
            self.ui.say("Elige en el árbol un croquis")
            return False
        f = D.get(self.part, fid) if fid else None
        sk = f["sketch"] if sketch is None else sketch
        look = DR.outlines({"sketch": sk}, self._vals())
        pts = np.array([q for ln, _c in look["lines"] for q in ln] + look["points"], float).reshape(-1, 2)
        if not len(pts):
            self.ui.say("Ese croquis está vacío: no hay nada que copiar")
            return False
        lo, hi = pts.min(0), pts.max(0)
        c = [round(float(x), 4) + 0.0 for x in (lo + hi) / 2]
        now = (f or {}).get("place") or {"c": c, "x": c[0], "y": c[1], "a": 0.0}
        put = {"how": how, "src": fid, "sketch": copy.deepcopy(sk), "name": name or self.op_name(fid), "look": look, "tall": float(np.linalg.norm(hi - lo)), "c": now["c"], "link": False,
               "frame": None, "plane": None, "offset": 0, "said": "", "mid": (0.0, 0.0), "face": False, "place": {"a": 0.0, **now}, "home": self._sketch_home(fid)}
        self.skn, self._asking = {"draw": "", "back": "", "off": 0, "put": put}, True
        try:
            self.set_tool(SKN.TOOL)
        finally:
            self._asking = False
        if self.tool != SKN.TOOL:
            self.skn = None
            return False
        if how == "move" and put["home"]:
            self.put_on("same")
        else:
            self._show()
            self.ui.say(tr("Toca la cara plana donde va, o elige un plano"))
        return True

    def move_sketch(self) -> bool:
        return self.place_sketch("", "move")

    def _sketch_home(self, fid: str) -> dict | None:
        """El plano donde está ahora, sin lo que se haya movido en él."""
        fr = ((self.s.result or {}).get("frames") or {}).get(fid)
        if not fr:
            return None
        f = D.get(self.part, fid)
        o, x, y, n = (np.array(fr[k], float) for k in "oxyn")
        try:
            at = SP.resolve(f.get("place"), self._vals())
        except ValueError:
            return None
        if at:
            a = math.radians(at[2])
            q = SP.moved((0.0, 0.0), at)
            x, y = math.cos(a) * x - math.sin(a) * y, math.sin(a) * x + math.cos(a) * y
            o = o - q[0] * x - q[1] * y
        return {"frame": {"o": o.tolist(), "x": x.tolist(), "y": y.tolist(), "n": n.tolist()}, "plane": f.get("plane", "XY"), "offset": f.get("offset") or 0}

    def put_on(self, where) -> None:
        """A esa cara o plano. `where` = «same» (el suyo), un plano del mundo, una cara plana o un auxiliar."""
        k = self.putting
        if k is None:
            return
        first, was = k["frame"] is None, k["plane"]
        if where == "same":
            new = {**k["home"], "said": tr("su plano"), "mid": (0.0, 0.0), "face": False}
        else:
            if where is None:
                return self.ui.say("Toca una cara plana: en una curva no se puede dibujar")
            try:
                plane = G._plane(where)
            except ValueError as e:
                return self.ui.say(claro(e))
            if k["how"] == "move" and {*SP.needs(self.part, plane)} & {k["src"], *SP.family(self.part, k["src"])}:
                return self.ui.say("Esa cara sale de este mismo croquis: no puede apoyarse en ella")
            face = isinstance(where, dict) and not where.get("helper")
            new = {"frame": G.frame_of(where), "plane": plane, "offset": 0, "face": face, "mid": self._face_middle(where) if face else (0.0, 0.0),
                   "said": tr("esta cara") if face else where.get("name") or tr("un plano auxiliar") if isinstance(where, dict) else tr(SKN.NAMES[where]).lower()}
        k.update(new)
        if where == "same" and k["how"] == "copy":           # al lado, que se vea
            k["place"] = {"a": 0.0, **(D.get(self.part, k["src"]).get("place") or k["place"])}
            at = SP.resolve({**k["place"], "c": k["c"]}, self._vals())
            m = SP.moved(k["c"], at)
            k["place"].update(x=round(m[0] + k["tall"], 3), y=m[1])
        elif where != "same" and (first or was != k["plane"]):
            k["place"].update(x=round(k["mid"][0], 4) + 0.0, y=round(k["mid"][1], 4) + 0.0)
        self._show()
        self.ui.say("Arrástralo a su sitio y pulsa Intro")

    def _face_middle(self, face: dict) -> tuple[float, float]:
        """El centro de lo que ocupa una cara, en su plano."""
        fr, sh = face["frame"], self.v.shown
        o, x, y = (np.array(fr[k], float) for k in "oxy")
        i = next((i for i, f in enumerate(sh.faces) if f is face), -1) if sh else -1
        pts = [q for e, ln in zip(sh.edges, sh.lines) if i in (e.get("faces") or ()) for q in ln] if i >= 0 else []
        q = np.array(pts or [face["center"]], float).reshape(-1, 3) - o
        uv = np.stack([q @ x, q @ y], 1)
        m = (uv.min(0) + uv.max(0)) / 2
        return round(float(m[0]), 4) + 0.0, round(float(m[1]), 4) + 0.0

    def put_at(self, live: bool = False, **new) -> None:
        """Su centro (`x`, `y`) o su giro (`a`): un número o una cuenta. `live` = se está arrastrando o escribiendo."""
        k = self.putting
        if k is None:
            return
        place = {**k["place"], **{a: v for a, v in new.items() if v is not None}}
        try:
            SP.resolve({**place, "c": k["c"]}, self._vals())
        except ValueError as e:
            return None if live else self.ui.say(claro(e))
        k["place"] = place
        if live:
            self.show_put()
            self.v.update()
        else:
            self._show()

    def put_turn(self, by: float) -> None:
        k = self.putting
        at = SP.resolve({**k["place"], "c": k["c"]}, self._vals()) if k else None
        self.put_at(a=float(((at[2] if at else 0.0) + by + 180) % 360 - 180))

    def put_middle(self) -> None:
        if self.putting:
            self.put_at(x=self.putting["mid"][0], y=self.putting["mid"][1])

    def put_link(self, on: bool) -> None:
        if self.putting:
            self.putting["link"] = on
            self._show()

    def show_put(self) -> None:
        k = self.putting
        if k is None or k["frame"] is None:
            if self.tool == SKN.TOOL:
                self.v.stamp = None
            return
        if k["src"] and not any(f["id"] == k["src"] for f in self.part["features"]):      # se ha deshecho
            k["src"], k["link"] = "", False
            if k["how"] == "move":
                k["how"] = "copy"
        try:
            at = SP.resolve({**k["place"], "c": k["c"]}, self._vals())
        except ValueError:
            return
        drag = getattr(self.v.stamp, "drag", None) if isinstance(self.v.stamp, Layer) else None
        if drag:                                             # a medio arrastrar, la misma capa: el ratón la tiene cogida
            self.v.stamp.at = at
        else:
            self.v.stamp = Layer(self.v, self, k, at)

    def make_put(self) -> bool:
        """«Colocar»: en un paso."""
        k = self.putting
        if k is None:
            return False
        if k["frame"] is None:
            self.ui.say("Toca antes la cara plana donde va, o elige un plano")
            return False
        place = {**k["place"], "c": list(k["c"])}
        same = SP.resolve(place, self._vals()) is None and not any(isinstance(place[a], str) for a in "xya")
        place = None if same else place

        def go(p):
            if k["how"] == "move":
                SP.move_to(p, k["src"], k["plane"], place, k["offset"])
                return k["src"]
            if k["link"] and k["src"]:
                return SP.copy_to(p, k["src"], k["plane"], place, True, k["offset"])
            return SP.add(p, k["sketch"], k["plane"], place, "", k["offset"])

        def done():
            fid = self.sel
            self.set_tool("select")
            self.select(fid)
        return self.change("Cambiar el croquis de sitio" if k["how"] == "move" else "Copiar el croquis", go, then=done)

    def release_sketch(self, fid: str = "") -> bool:
        fid = self._the_sketch(fid)
        if not fid or not SP.twins(self.part, fid):
            self.ui.say("Ese croquis no está enlazado con otro")
            return False
        return self.change("Soltar el enlace", lambda p: SP.release(p, fid))
