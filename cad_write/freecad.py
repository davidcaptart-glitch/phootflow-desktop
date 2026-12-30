"""De la descripción neutra (`cad_write.tree`) a los objetos de FreeCAD (`Model`) y, de ellos, a un guion que rehace la pieza con sus
operaciones. El archivo `.FCStd` sale de los mismos objetos en `freecad_file`. Aquí solo se escribe texto.

El guion usa la vía pública de FreeCAD (Python: PartDesign, Sketcher y una hoja de cálculo «Medidas» con los parámetros) y las órdenes
más antiguas que sirven. Tras cada operación compara el volumen con el de FORMS: si no cuadra, para, lo dice y deja la forma exacta.
Que el guion se escriba no demuestra nada: se prueba ejecutándolo (`tests/test_cad_write.py`), y el registro lo tiene apagado.
"""
from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass, field

from cad_read.errors import CadError
from forms import params as PA

from . import freecad_geo as GE

EXT = ".FCMacro"
_FUNCS = {"min", "max", "abs", "sqrt", "round", "sin", "cos", "tan"}       # en FreeCAD, un número sin unidad en `sin` son grados, como aquí
_OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "^"}


def alias(name: str, taken=()) -> str:
    """El nombre de un parámetro en la hoja: sin tildes, y que no se confunda con una celda («A1») ni con una unidad («mm»)."""
    import unicodedata
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = "p_" + (re.sub(r"\W+", "_", s) or "x")
    n, k = s, 2
    while n in taken:
        n, k = f"{s}_{k}", k + 1
    return n


def formula(text: str, names: dict[str, str]) -> str:
    """Una cuenta de FORMS escrita como la espera FreeCAD. `CadError` si usa algo que allí no existe."""
    def go(n) -> str:
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return repr(n.value)
        if isinstance(n, ast.Name) and (n.id in names or n.id in PA.CONSTS):
            return names.get(n.id) or repr(PA.CONSTS[n.id])
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return f"({'-' if isinstance(n.op, ast.USub) else ''}{go(n.operand)})"
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return f"({go(n.left)} {_OPS[type(n.op)]} {go(n.right)})"
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            if len(n.args) == 1 or n.func.id in ("min", "max"):
                return f"{n.func.id}({'; '.join(map(go, n.args))})"
        raise CadError("unknown", f"la cuenta «{text}»")
    return go(ast.parse(text.replace("×", "*").replace("÷", "/").replace("^", "**"), mode="eval").body)


@dataclass
class Sub:
    """Un enlace a una parte de otro objeto. En la forma de antes se señala por puntos; `name`, si ya se sabe cómo se llama allí."""
    to: str
    kind: str = ""                                          # "Edge", "Face" o nada (el objeto entero)
    points: list = field(default_factory=list)


@dataclass
class Obj:
    """Un objeto de FreeCAD, sin decir cómo se escribe: de aquí salen el guion y el archivo."""
    type: str
    name: str
    label: str
    props: dict = field(default_factory=dict)               # {propiedad: (clase, valor)}
    exprs: dict = field(default_factory=dict)               # {ruta: cuenta}
    step: dict | None = None
    sketch: dict | None = None                              # {"geo": [...], "cons": [...], "frame": {...}, "on": Sub, "z": cuenta}


class Model:
    """Los objetos de FreeCAD de una pieza, en orden."""

    def __init__(self, tree: dict):
        self.tree, self.objs, self.notes = tree, [], []
        self.names: dict[str, str] = {}
        for k in tree["params"]:
            self.names[k] = alias(k, self.names.values())
        self.used: dict[str, str] = {}                      # {croquis: su primera copia}
        self.sketches = {s["id"]: s for s in tree["steps"] if s["type"] == "sketch"}
        self.tip = ""                                       # la última operación: sobre ella se buscan caras y aristas
        self.by_id: dict[str, str] = {}
        for s in tree["steps"]:
            if s["type"] != "sketch":                       # cada croquis se escribe con la operación que lo usa
                o = getattr(self, "_" + s["type"])(s)
                o.step = s
                self.objs.append(o)
                self.tip = self.by_id[s["id"]] = o.name
        self.notes += [f"Como forma, sin su operación: {x['name']}. {x['why']}" for x in tree["lost"]]

    # ------------------------------------------------------------------------------------------------------ números
    def expr(self, v: dict, sign: int = 1, unit: str = "") -> str | None:
        """La cuenta para una expresión, o None si es un número suelto."""
        if not v["expr"] or not (set(re.findall(r"[^\W\d]\w*", v["expr"])) & set(self.names)):
            return None
        s = formula(v["expr"], {k: "Medidas." + a for k, a in self.names.items()})
        return f"{'-1 * ' if sign < 0 else ''}({s}){unit}"

    def num(self, o: Obj, name: str, v: dict, sign: int = 1, kind: str = "Length") -> None:
        o.props[name] = (kind, sign * v["value"])
        e = self.expr(v, sign)
        if e:
            o.exprs[name] = e

    # --------------------------------------------------------------------------------------------------- operaciones
    def _new(self, s: dict, kind: str, label: str = "") -> Obj:
        return Obj("PartDesign::" + kind, "Op_" + s["id"], label or s["name"])

    def _shape(self, s: dict) -> Obj:
        self.notes.append("La parte que va como forma no cambia al tocar las medidas.")
        return Obj("Part::Feature", "Forma", s["name"])

    def _extrude(self, s: dict) -> Obj:
        sk = self.sketch(s, set(s["profile"]))
        d, back, cut = s["distance"], s["distance"]["value"] < 0, s["op"] == "cut"
        o = self._new(s, "Pocket" if cut else "Pad")
        # la extrusión va hacia donde mira el croquis; el corte de FreeCAD, al revés
        o.props |= {"Profile": ("Profile", Sub(sk)), "Reversed": ("Bool", back != cut), "Type": ("Enum", int(s["through"]))}
        if not s["through"]:
            self.num(o, "Length", d, -1 if back else 1)
        return o

    def _hole(self, s: dict) -> Obj:
        sk = self.sketch(s, set(), s["centers"])
        o = self._new(s, "Hole", s["name"] + (" " + s["thread"] if s["thread"] else ""))
        h = s["head"]
        o.props |= {"Profile": ("Profile", Sub(sk)), "Threaded": ("Bool", False), "DrillPoint": ("Enum", 0), "DepthType": ("Enum", int(s["depth"] is None)),
                    "HoleCutType": ("Enum", 0 if not h else 2 if h["type"] == "sink" else 1)}
        self.num(o, "Diameter", s["diameter"])
        if s["depth"] is not None:
            self.num(o, "Depth", s["depth"])
        if h:
            self.num(o, "HoleCutDiameter", h["d"])
            if h["type"] == "sink":
                self.num(o, "HoleCutCountersinkAngle", h["angle"], kind="Angle")
            else:
                self.num(o, "HoleCutDepth", h["h"])
        return o

    def _dress(self, s: dict, kind: str, prop: str) -> Obj:
        o = self._new(s, kind)
        o.props["Base"] = ("LinkSub", Sub(self.tip, "Edge", s["edges"]))
        self.num(o, prop, s["size"], kind="Constraint")
        return o

    def _fillet(self, s: dict) -> Obj:
        return self._dress(s, "Fillet", "Radius")

    def _chamfer(self, s: dict) -> Obj:
        return self._dress(s, "Chamfer", "Size")

    def _dir(self, d: dict) -> Sub:
        return Sub(d["axis"] + "_Axis") if d["axis"] else Sub(self.tip, "Edge", [d["edge"]])

    def _linear(self, s: dict) -> Obj:
        o = self._new(s, "LinearPattern")
        o.props["Originals"] = ("LinkList", [self.by_id[k] for k in s["of"]])
        for end, r in (("", s["rows"][0]), ("2", s["rows"][1] if len(s["rows"]) > 1 else None)):
            if r:
                back = r["step"]["value"] < 0
                o.props |= {"Direction" + end: ("LinkSub", self._dir(r["dir"])), "Reversed" + end: ("Bool", back), "Mode" + end: ("Enum", 1)}
                self.num(o, "Offset" + end, r["step"], -1 if back else 1)
                self.num(o, "Occurrences" + end, r["count"], kind="Count")
                # −1 = «la separación de arriba». FreeCAD 26.3 deja la primera de la segunda dirección a cero, y esa copia cae encima de la original
                o.props["Spacings" + end] = ("Floats", [-1.0] * int(r["count"]["value"] - 1))
        return o

    def _circular(self, s: dict) -> Obj:
        o, back = self._new(s, "PolarPattern"), s["angle"]["value"] < 0
        o.props |= {"Originals": ("LinkList", [self.by_id[k] for k in s["of"]]), "Axis": ("LinkSub", self._dir(s["dir"])), "Reversed": ("Bool", back),
                    "Mode": ("Enum", 0)}
        self.num(o, "Angle", s["angle"], -1 if back else 1, "Angle")
        self.num(o, "Occurrences", s["count"], kind="Count")
        return o

    def _mirror(self, s: dict) -> Obj:
        o = self._new(s, "Mirrored")
        o.props |= {"Originals": ("LinkList", [self.by_id[k] for k in s["of"]]),
                    "MirrorPlane": ("LinkSub", Sub(s["plane"] + "_Plane") if s["plane"] else Sub(self.tip, "Face", s["on"]))}
        return o

    # ------------------------------------------------------------------------------------------------------- croquis
    def sketch(self, op: dict, real: set[str], centers=()) -> str:
        """El croquis de una operación, con solo lo suyo como línea de verdad. Devuelve su nombre."""
        s = self.sketches[op["sketch"]]
        first = self.used.get(s["id"])
        o = Obj("Sketcher::SketchObject", f"Croquis_{s['id']}" + (f"_{op['id']}" if first else ""), s["name"] + (f" ({op['name']})" if first else ""))
        ents = {e["id"]: e for e in s["entities"]}
        rows, geo, at = [], {}, {}

        def put(kind: str, data: list, construction: bool, eid: str) -> int:
            rows.append((kind, data, construction))
            geo[eid] = len(rows) - 1
            return geo[eid]

        def join(pid: str, ref: tuple) -> None:
            at.setdefault(pid, []).append(ref)
        used = set()
        for e in s["entities"]:
            if e["type"] == "point":
                continue
            p = {k: ents[e[k]]["p"] for k in ("a", "b", "c", "s", "e") if k in e}
            used |= {e[k] for k in p}
            con = e["id"] not in real and e["id"] not in centers
            if e["type"] == "line":
                g = put("line", [p["a"], p["b"]], con, e["id"])
                join(e["a"], (g, 1))
                join(e["b"], (g, 2))
            elif e["type"] == "circle":
                g = put("circle", [p["c"], e["r"]], con, e["id"])
                join(e["c"], (g, 3))
            else:
                a, b = ("s", "e") if e.get("ccw", True) else ("e", "s")            # los arcos de FreeCAD van siempre a izquierdas
                t = [math.atan2(p[k][1] - p["c"][1], p[k][0] - p["c"][0]) for k in (a, b)]
                g = put("arc", [p["c"], math.dist(p["c"], p[a]), t[0], t[1] + (math.tau if t[1] <= t[0] else 0)], con, e["id"])
                join(e[a], (g, 1))
                join(e[b], (g, 2))
                join(e["c"], (g, 3))
        for e in s["entities"]:
            if e["type"] == "point" and e["id"] not in used:
                join(e["id"], (put("point", [e["p"]], True, e["id"]), 1))
        extra, drill = [], set()
        for c in centers:
            if ents[c]["type"] == "point":                  # el taladro de FreeCAD solo ve círculos: uno en cada punto, del ancho del agujero
                g = put("circle", [ents[c]["p"], op["diameter"]["value"] / 2], False, "hole." + c)
                join(c, (g, 3))
                drill.add(g)
                extra.append((f"d_{c}", "Diameter", [(g, 0)], op["diameter"]["value"], self.expr(op["diameter"])))
        cons = GE.keep(rows, self._relations(s, ents, geo, at) + extra)
        for name, kind, _, v, e in cons:
            if first and not e and v is not None and not name.startswith("d_"):
                e = f"{first}.Constraints.{name}"           # la segunda copia de un croquis sigue a la primera
            if e:
                o.exprs["Constraints." + name] = e
        z = self.expr(s["offset"])
        if z and not s["moved"]:
            o.exprs["AttachmentOffset.Base.z"] = z
        o.sketch = {"geo": rows, "cons": cons, "frame": s["frame"], "drill": drill, "hole": bool(centers), "on": Sub(self.tip, "Face", s["on"]) if s["on"] else Sub(s["plane"] + "_Plane")}
        if s["free"] and not first:
            self.notes.append(f"{s['name']}: no está del todo acotado. Sale igual, pero al cambiar una medida FreeCAD puede moverlo de otra manera que PhootFlow.")
        self.used.setdefault(s["id"], o.name)
        self.objs.append(o)
        return o.name

    def _relations(self, s: dict, ents: dict, geo: dict, at: dict) -> list[tuple]:
        """[(nombre, clase, [(línea, punto)…], valor | None, cuenta | None)]"""
        joined: dict[tuple, tuple] = {}

        def root(r):
            while joined.get(r, r) != r:
                r = joined[r]
            return r

        def pos(pid):
            return at[pid][0]
        rows = []
        for c in s["constraints"]:
            t, of, v = c["type"], c["of"], c["value"]
            E, name = [ents[i] for i in of], _word(c["id"])
            T = [e["type"] for e in E]
            pts = of if T == ["point", "point"] else [E[0]["a"], E[0]["b"]] if T == ["line"] else None

            def say(kind, refs, value=None, told=None, unit="", name=name):
                rows.append((name, kind, refs, value, told and self.expr(told, 1, unit)))

            def whole(i):
                return (geo[i], 0)
            if t == "fixed":
                for i, e in zip(of, E):
                    for pid in ([i] if e["type"] == "point" else [e[k] for k in ("a", "b", "c", "s", "e") if k in e]):
                        for k, kind in enumerate(("DistanceX", "DistanceY")):
                            told = c["at"].get(str(k)) if e["type"] == "point" else None
                            say(kind, [pos(pid)], ents[pid]["p"][k], told, "", f"{name}_{_word(pid)}_{'xy'[k]}")
                    if e["type"] == "circle":
                        say("Radius", [whole(i)], e["r"], name=f"{name}_{_word(i)}_r")
            elif t in ("coincident", "concentric"):
                say("Coincident", [pos(i if e["type"] == "point" else e["c"]) for i, e in zip(of, E)])
            elif t in ("horizontal", "vertical"):
                say(t.title(), [whole(of[0])] if T == ["line"] else [pos(of[0]), pos(of[1])])
            elif t == "midpoint":
                p, ln = (of[0], E[1]) if T[0] == "point" else (of[1], E[0])
                say("Symmetric", [pos(ln["a"]), pos(ln["b"]), pos(p)])
            elif t == "point_on":
                say("PointOnObject", [pos(of[0]), whole(of[1])])
            elif t in ("parallel", "perpendicular", "equal"):
                say(t.title(), [whole(i) for i in of])
            elif t == "symmetric":
                say("Symmetric", [pos(of[0]), pos(of[1]), whole(of[2])])
            elif t == "tangent":
                both = {g: pid for pid, refs in at.items() for g in refs if g[1] in (1, 2)}
                a, b = ([(geo[i], k) for k in (1, 2) if (geo[i], k) in both] for i in of)
                pair = next(((x, y) for x in a for y in b if both[x] == both[y]), None)
                if pair:                                    # se tocan en un extremo: en FreeCAD esa tangencia ya une las dos puntas
                    joined[root(pair[1])] = root(pair[0])
                say("Tangent", list(pair) if pair else [whole(i) for i in of])
            elif t in ("radius", "diameter"):
                say(t.title(), [whole(of[0])], v["value"], v)
            elif t == "angle":
                d = [[ents[e["b"]]["p"][k] - ents[e["a"]]["p"][k] for k in (0, 1)] for e in E]
                g = [whole(i) for i in of]
                if d[0][0] * d[1][1] - d[0][1] * d[1][0] < 0:
                    g.reverse()
                say("Angle", g, math.radians(v["value"]), v, " * 1 deg")
            elif t in ("distance", "length") and pts:
                say("Distance", [pos(i) for i in pts], v["value"], v)
            elif t in ("distance_x", "distance_y") and pts:
                k = int(t == "distance_y")
                say(f"Distance{'XY'[k]}", [pos(i) for i in sorted(pts, key=lambda q: ents[q]["p"][k])], v["value"], v)
            elif t == "distance":
                a, ln = (0, 1) if T[1] == "line" else (1, 0)
                say("Distance", [pos(of[a] if T[a] == "point" else E[a]["a"]), whole(of[ln])], v["value"], v)
            else:
                raise CadError("unknown", f"la relación «{t}»")
        links = []
        for refs in at.values():
            for r in refs[1:]:
                if root(r) != root(refs[0]):
                    joined[root(r)] = root(refs[0])
                    links.append(("", "Coincident", [refs[0], r], None, None))
        return links + rows


def write(tree: dict, shapes: dict[str, str] | None = None) -> str:
    """El guion. `shapes` = el STEP de cada paso que va como forma y, en «», el de la pieza acabada."""
    m, shapes, t = Model(tree), shapes or {}, tree
    out = [f"doc = App.newDocument({t['name']!r})", f"doc.Label = {t['name']!r}"]
    if t["params"]:
        out.append("sheet = doc.addObject('Spreadsheet::Sheet', 'Medidas')")
        for n, (k, p) in enumerate(t["params"].items(), 1):
            out.append(f"sheet.set('A{n}', {k!r}); sheet.set('B{n}', {cell(p, m.names)!r}); sheet.setAlias('B{n}', {m.names[k]!r})")
        out.append("doc.recompute()")
    out += ["body = doc.addObject('PartDesign::Body', 'Pieza')", f"body.Label = {t['name']!r}"]
    for o in m.objs:
        out += _script(o, shapes)
    out += [f"say({x!r})" for x in dict.fromkeys(m.notes)] + ["return doc, body"]
    body = "\n".join("    " + ln if ln else "" for ln in out)
    return f"{_HEAD}def make():\n{body}\n\n\nresult = go(make, {shapes.get('', '')!r})\n"


def cell(p: dict, names: dict[str, str]) -> str:
    return "=" + formula(p["expr"], names) if p["expr"] else repr(p["value"])


def _script(o: Obj, shapes: dict[str, str]) -> list[str]:
    if o.sketch:
        s, f = o.sketch, o.sketch["frame"]
        out = [f"o = doc.addObject('Sketcher::SketchObject', {o.name!r}); body.addObject(o); o.Label = {o.label!r}"]
        for kind, d, con in s["geo"]:
            g = {"line": lambda: f"Part.LineSegment({_v(d[0])}, {_v(d[1])})", "circle": lambda: f"Part.Circle({_v(d[0])}, App.Vector(0, 0, 1), {float(d[1])!r})",
                 "arc": lambda: f"Part.ArcOfCircle(Part.Circle({_v(d[0])}, App.Vector(0, 0, 1), {float(d[1])!r}), {d[2]!r}, {d[3]!r})",
                 "point": lambda: f"Part.Point({_v(d[0])})"}[kind]()
            out.append(f"o.addGeometry({g}, {con})")
        for name, kind, refs, v, _ in s["cons"]:
            args = [repr(kind), *(str(x) for r in refs for x in (r if r[1] else r[:1])), *([repr(float(v))] if v is not None else [])]
            out.append(f"link(o, {name!r}, {', '.join(args)})")
        where = f"face(body, {s['on'].points!r})" if s["on"].kind else f"origin(body, {s['on'].to!r})"
        out.append(f"attach(o, {where}, {f['o']!r}, {f['x']!r}, {f['y']!r}, {f['n']!r})")
        return out + [f"o.setExpression({('.' if '.Base' in k else '') + k!r}, {e!r})" for k, e in o.exprs.items()] + ["tidy(o)"]
    if o.type == "Part::Feature":
        return ["", f"o = doc.addObject('Part::Feature', {o.name!r}); o.Label = {o.label!r}; o.Shape = shape({shapes[o.step['id']]!r})", "body.BaseFeature = o",
                "doc.recompute()", f"check(body, {o.label!r}, {o.step['after']['volume']!r}, {o.step['after']['center']!r})"]
    out = ["", f"# {o.step['id']} · {o.step['name']}", "doc.recompute()", "before = body.Tip",
           f"o = body.newObject({o.type!r}, {o.name!r}); o.Label = {o.label!r}"]
    for k, (kind, v) in o.props.items():
        if kind == "Profile":
            v = f"doc.getObject({v.to!r})"
        elif kind == "LinkSub":
            v = (f"origin(body, {v.to!r})" if not v.kind else f"(before, edges(before.Shape, {v.points!r}))" if v.kind == "Edge" else f"face(body, {v.points!r}, before)")
        elif kind == "LinkList":
            v = "[" + ", ".join(f"doc.getObject({x!r})" for x in v) + "]"
        else:
            v = repr(int(v) if kind == "Count" else v)
        out.append(f"o.{k} = {v}")
    out += [f"o.setExpression({k!r}, {e!r})" for k, e in o.exprs.items()]
    if o.type.endswith(("Pattern", "Mirrored")):
        out.append("body.Tip = o")
    return out + [f"check(body, {o.label!r}, {o.step['after']['volume']!r}, {o.step['after']['center']!r})"]


def _v(p) -> str:
    return f"App.Vector({float(p[0])!r}, {float(p[1])!r}, 0)"


def _word(s: str) -> str:
    return "c_" + re.sub(r"\W", "_", s)


_HEAD = '''# Escrito por PhootFlow: rehace en FreeCAD, operación a operación, una pieza hecha en FORMS.
import math
import os
import tempfile

import FreeCAD as App
import Part
import Sketcher

NOTES = []


class Stop(Exception):
    pass


def say(text):
    NOTES.append(text)
    App.Console.PrintMessage(text + "\\n")


def shape(step):
    """Una forma exacta, guardada aquí mismo en STEP."""
    fd, path = tempfile.mkstemp(".step")
    try:
        with os.fdopen(fd, "w", encoding="latin-1", newline="") as f:
            f.write(step)
        s = Part.Shape()
        s.read(path)
    finally:
        os.remove(path)
    return s.Solids[0] if len(s.Solids) == 1 else s


def link(sk, name, *what):
    n = sk.addConstraint(Sketcher.Constraint(*what))
    if name:
        sk.renameConstraint(n, name)


def tidy(sk):
    """Lo que sobra porque ya lo dice otra relación, fuera: FreeCAD lo daría por un error."""
    sk.solve()
    for _ in range(50):
        over = sorted(set(sk.RedundantConstraints) | set(sk.PartiallyRedundantConstraints))
        if not over:
            break
        sk.delConstraint(over[-1] - 1)
        sk.solve()
    if sk.ConflictingConstraints or sk.solve() != 0:
        raise Stop("un croquis no se resuelve en FreeCAD")


def origin(body, name):
    return next((o, "") for o in body.Origin.OriginFeatures if name in (getattr(o, "Role", ""), o.Name))


def face(body, points, tip=None):
    """La cara plana que pasa por esos puntos."""
    body.Document.recompute()
    tip = tip or body.Tip
    for n, f in enumerate(tip.Shape.Faces, 1):
        if isinstance(f.Surface, Part.Plane) and f.distToShape(Part.Vertex(App.Vector(*points[0])))[0] < 1e-5:
            return tip, "Face%d" % n
    raise Stop("no se encuentra una cara")


def edges(solid, wanted):
    """Las aristas que pasan por los puntos pedidos."""
    out = []
    for points in wanted:
        got = ["Edge%d" % n for n, e in enumerate(solid.Edges, 1) if any(e.distToShape(Part.Vertex(App.Vector(*p)))[0] < 1e-5 for p in points)]
        if not got:
            raise Stop("no se encuentra una arista")
        out += [g for g in got if g not in out]
    return out


def attach(sk, support, o, x, y, n):
    """Lo apoya donde toca y lo coloca igual que en FORMS."""
    field = "AttachmentSupport" if hasattr(sk, "AttachmentSupport") else "Support"
    setattr(sk, field, [support])
    sk.MapMode = "FlatFace"
    sk.recompute()
    m = App.Matrix(x[0], y[0], n[0], o[0], x[1], y[1], n[1], o[1], x[2], y[2], n[2], o[2], 0, 0, 0, 1)
    sk.AttachmentOffset = sk.Placement.inverse().multiply(App.Placement(m))
    sk.recompute()


def check(body, name, volume, center):
    body.Document.recompute()
    tip = body.Tip
    bad = [o.Label for o in body.Document.Objects if "Invalid" in o.State]
    if bad or tip is None or tip.Shape.isNull():
        raise Stop("%s: FreeCAD no puede hacerlo (%s)" % (name, ", ".join(bad)))
    v = tip.Shape.Volume
    if abs(v - volume) > max(1e-2, 1e-5 * volume):
        raise Stop("%s: el volumen no cuadra (%.4f en lugar de %.4f)" % (name, v, volume))
    at = tip.Shape.Solids[0].CenterOfGravity if len(tip.Shape.Solids) == 1 else App.Vector(*center)
    if at.distanceToPoint(App.Vector(*center)) > 0.003:
        raise Stop("%s: no queda en el mismo sitio" % name)


def go(make, exact):
    try:
        doc, body = make()
        say("Pieza rehecha con sus operaciones.")
        return {"doc": doc, "body": body, "ok": True, "notes": NOTES}
    except Exception as e:
        say("No se ha podido rehacer con operaciones: %s" % e)
        doc = App.ActiveDocument
        if doc and exact:
            o = doc.addObject("Part::Feature", "Forma_exacta")
            o.Shape = shape(exact)
            say("Queda la forma exacta, sin operaciones.")
            doc.recompute()
        return {"doc": doc, "body": None, "ok": False, "notes": NOTES}

'''
