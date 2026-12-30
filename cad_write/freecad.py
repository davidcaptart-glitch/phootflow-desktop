"""De la descripción neutra (`cad_write.tree`) a un guion de FreeCAD que rehace la pieza con sus operaciones. Solo escribe texto.

El guion usa la vía pública de FreeCAD (Python: PartDesign, Sketcher y una hoja de cálculo «Medidas» con los parámetros) y las órdenes
más antiguas que sirven. Tras cada operación compara el volumen con el de FORMS: si no cuadra, para, lo dice y deja la forma exacta.
Que el guion se escriba no demuestra nada: se prueba ejecutándolo (`tests/test_cad_write.py`), y el registro lo tiene apagado.
"""
from __future__ import annotations

import ast
import re

from cad_read.errors import CadError
from forms import params as PA

EXT = ".FCMacro"
_FUNCS = {"min", "max", "abs", "sqrt", "round", "sin", "cos", "tan"}       # en FreeCAD, un número sin unidad en `sin` son grados, como aquí
_OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "^"}


def write(tree: dict, shapes: dict[str, str] | None = None) -> str:
    """El guion. `shapes` = el STEP de cada paso que va como forma y, en «», el de la pieza acabada."""
    return Script(tree, shapes or {}).text()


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


class Script:
    def __init__(self, tree: dict, shapes: dict[str, str]):
        self.tree, self.shapes, self.out = tree, shapes, []
        self.names: dict[str, str] = {}
        for k in tree["params"]:
            self.names[k] = alias(k, self.names.values())
        self.used = {}                                      # {croquis: su primera copia en el guion}
        self.sketches = {s["id"]: s for s in tree["steps"] if s["type"] == "sketch"}

    def add(self, *lines: str) -> None:
        self.out += lines

    def text(self) -> str:
        t = self.tree
        self.add(_HEAD, f"doc = App.newDocument({t['name']!r})", f"doc.Label = {t['name']!r}")
        if t["params"]:
            self.add("sheet = doc.addObject('Spreadsheet::Sheet', 'Medidas')")
            for n, (k, p) in enumerate(t["params"].items(), 1):
                v = "=" + formula(p["expr"], self.names) if p["expr"] else repr(p["value"])
                self.add(f"sheet.set('A{n}', {k!r}); sheet.set('B{n}', {v!r}); sheet.setAlias('B{n}', {self.names[k]!r})")
            self.add("doc.recompute()")
        self.add("body = doc.addObject('PartDesign::Body', 'Pieza')", f"body.Label = {t['name']!r}")
        for s in t["steps"]:
            if s["type"] != "sketch":                       # cada croquis se escribe con la operación que lo usa
                self.add("", f"# {s['id']} · {s['name']}")
                getattr(self, "_" + s["type"])(s)
                self.add(f"check(body, {s['name']!r}, {s['after']['volume']!r})")
        for x in t["lost"]:
            self.add(f"say({('Como forma, sin su operación: ' + x['name'] + '. ' + x['why'])!r})")
        self.add("return doc, body")
        body = "\n".join(self.out)
        # todo dentro de una función: si algo no cuadra se corta ahí y se deja la forma exacta
        i = body.index("doc = App.newDocument")
        return body[:i] + _wrap(body[i:]) + f"\n\n\nresult = go(make, {self.shapes.get('', '')!r})\n"

    # ------------------------------------------------------------------------------------------------------ números
    def expr(self, v: dict, sign: int = 1, unit: str = "") -> str | None:
        """La cuenta para `setExpression`, o None si es un número suelto."""
        if not v["expr"] or not (set(re.findall(r"[^\W\d]\w*", v["expr"])) & set(self.names)):
            return None
        s = formula(v["expr"], {k: "Medidas." + a for k, a in self.names.items()})
        return f"{'-1 * ' if sign < 0 else ''}({s}){unit}"

    def prop(self, obj: str, name: str, v: dict, sign: int = 1) -> None:
        self.add(f"{obj}.{name} = {sign * v['value']!r}")
        e = self.expr(v, sign)
        if e:
            self.add(f"{obj}.setExpression({name!r}, {e!r})")

    # --------------------------------------------------------------------------------------------------- operaciones
    def _shape(self, s: dict) -> None:
        self.add(f"base = doc.addObject('Part::Feature', 'Forma'); base.Shape = shape({self.shapes[s['id']]!r})", "body.BaseFeature = base", "doc.recompute()")
        self.add("say('La parte que va como forma no cambia al tocar las medidas.')")

    def _extrude(self, s: dict) -> None:
        sk = self.sketch(s, set(s["profile"]))
        d, back = s["distance"], s["distance"]["value"] < 0
        cut = s["op"] == "cut"
        self.add(f"f = body.newObject('PartDesign::{'Pocket' if cut else 'Pad'}', {'Op_' + s['id']!r}); f.Label = {s['name']!r}; f.Profile = {sk}")
        # la extrusión va hacia donde mira el croquis; el corte de FreeCAD, al revés
        self.add(f"f.Reversed = {back != cut}")
        if s["through"]:
            self.add("f.Type = 1")
        else:
            self.add("f.Type = 0")
            self.prop("f", "Length", d, -1 if back else 1)

    def _hole(self, s: dict) -> None:
        sk = self.sketch(s, set(), s["centers"])
        self.add(f"f = body.newObject('PartDesign::Hole', {'Op_' + s['id']!r}); f.Label = {s['name'] + (' ' + s['thread'] if s['thread'] else '')!r}; f.Profile = {sk}",
                 "f.Threaded = False; f.DrillPoint = 'Flat'")
        self.prop("f", "Diameter", s["diameter"])
        if s["depth"] is None:
            self.add("f.DepthType = 'ThroughAll'")
        else:
            self.add("f.DepthType = 'Dimension'")
            self.prop("f", "Depth", s["depth"])
        h = s["head"]
        if h:
            self.add(f"f.HoleCutType = {'Countersink' if h['type'] == 'sink' else 'Counterbore'!r}")
            self.prop("f", "HoleCutDiameter", h["d"])
            if h["type"] == "sink":
                self.prop("f", "HoleCutCountersinkAngle", h["angle"])
            else:
                self.prop("f", "HoleCutDepth", h["h"])

    def _edges(self, s: dict, kind: str, prop: str) -> None:
        self.add("doc.recompute()", "before = body.Tip", f"found = edges(before.Shape, {s['edges']!r})",
                 f"f = body.newObject('PartDesign::{kind}', {'Op_' + s['id']!r}); f.Label = {s['name']!r}; f.Base = (before, found)")
        self.prop("f", prop, s["size"])

    def _fillet(self, s: dict) -> None:
        self._edges(s, "Fillet", "Radius")

    def _chamfer(self, s: dict) -> None:
        self._edges(s, "Chamfer", "Size")

    # ------------------------------------------------------------------------------------------------------- croquis
    def sketch(self, op: dict, real: set[str], centers=()) -> str:
        """Escribe el croquis de una operación con solo lo suyo como línea de verdad, y devuelve cómo se llama en el guion."""
        s = self.sketches[op["sketch"]]
        first = self.used.get(s["id"])
        name = f"Croquis_{s['id']}" + (f"_{op['id']}" if first else "")
        self.add(f"sk = doc.addObject('Sketcher::SketchObject', {name!r}); body.addObject(sk); sk.Label = {s['name'] + (' (' + op['name'] + ')' if first else '')!r}")
        ents = {e["id"]: e for e in s["entities"]}
        rows, geo, at = [], {}, {}

        def put(text: str, construction: bool, eid: str) -> int:
            rows.append(f"sk.addGeometry({text}, {construction})")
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
                g = put(f"Part.LineSegment({_v(p['a'])}, {_v(p['b'])})", con, e["id"])
                join(e["a"], (g, 1))
                join(e["b"], (g, 2))
            elif e["type"] == "circle":
                g = put(f"Part.Circle({_v(p['c'])}, App.Vector(0, 0, 1), {float(e['r'])!r})", con, e["id"])
                join(e["c"], (g, 3))
            else:
                a, b = ("s", "e") if e.get("ccw", True) else ("e", "s")            # los arcos de FreeCAD van siempre a izquierdas
                g = put(f"arc({_v(p['c'])}, {_v(p[a])}, {_v(p[b])})", con, e["id"])
                join(e[a], (g, 1))
                join(e[b], (g, 2))
                join(e["c"], (g, 3))
        for e in s["entities"]:
            if e["type"] == "point" and e["id"] not in used:
                join(e["id"], (put(f"Part.Point({_v(e['p'])})", True, e["id"]), 1))
        extra = []
        for c in centers:
            if ents[c]["type"] == "point":                  # el taladro de FreeCAD solo ve círculos: uno en cada punto, del ancho del agujero
                g = put(f"Part.Circle({_v(ents[c]['p'])}, App.Vector(0, 0, 1), {op['diameter']['value'] / 2!r})", False, "hole." + c)
                join(c, (g, 3))
                extra.append((f"d_{c}", f"'Diameter', {g}, {op['diameter']['value']!r}", self.expr(op["diameter"])))
        self.add(*rows)
        self._relations(s, ents, geo, at, extra, first)
        self._attach(s)
        if s["free"] and not first:
            self.add(f"say({s['name'] + ': no está del todo acotado. Sale igual, pero al cambiar una medida FreeCAD puede moverlo de otra manera que PhootFlow.'!r})")
        self.used.setdefault(s["id"], name)
        return "sk"

    def _relations(self, s: dict, ents: dict, geo: dict, at: dict, extra: list, first: str | None) -> None:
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

            def say(text, value=None, unit="", name=name):
                rows.append((name, text, value and self.expr(value, 1, unit)))
            if t == "fixed":
                for i, e in zip(of, E):
                    for pid in ([i] if e["type"] == "point" else [e[k] for k in ("a", "b", "c", "s", "e") if k in e]):
                        for k, kind in enumerate(("DistanceX", "DistanceY")):
                            told = c["at"].get(str(k)) if e["type"] == "point" else None
                            say(f"'{kind}', {_r(pos(pid))}, {ents[pid]['p'][k]!r}", told, "", f"{name}_{_word(pid)}_{'xy'[k]}")
                    if e["type"] == "circle":
                        say(f"'Radius', {geo[i]}, {e['r']!r}", name=f"{name}_{_word(i)}_r")
            elif t == "coincident":
                say(f"'Coincident', {_r(pos(of[0]))}, {_r(pos(of[1]))}")
            elif t == "concentric":
                say(f"'Coincident', {', '.join(_r(pos(i if e['type'] == 'point' else e['c'])) for i, e in zip(of, E))}")
            elif t in ("horizontal", "vertical"):
                say(f"'{t.title()}', " + (str(geo[of[0]]) if T == ["line"] else f"{_r(pos(of[0]))}, {_r(pos(of[1]))}"))
            elif t == "midpoint":
                p, ln = (of[0], E[1]) if T[0] == "point" else (of[1], E[0])
                say(f"'Symmetric', {_r(pos(ln['a']))}, {_r(pos(ln['b']))}, {_r(pos(p))}")
            elif t == "point_on":
                say(f"'PointOnObject', {_r(pos(of[0]))}, {geo[of[1]]}")
            elif t in ("parallel", "perpendicular", "equal"):
                say(f"'{t.title()}', {geo[of[0]]}, {geo[of[1]]}")
            elif t == "symmetric":
                say(f"'Symmetric', {_r(pos(of[0]))}, {_r(pos(of[1]))}, {geo[of[2]]}")
            elif t == "tangent":
                both = {g: pid for pid, refs in at.items() for g in refs if g[1] in (1, 2)}
                a, b = ([(geo[i], k) for k in (1, 2) if (geo[i], k) in both] for i in of)
                pair = next(((x, y) for x in a for y in b if both[x] == both[y]), None)
                if pair:                                    # se tocan en un extremo: en FreeCAD esa tangencia ya une las dos puntas
                    joined[root(pair[1])] = root(pair[0])
                    say(f"'Tangent', {_r(pair[0])}, {_r(pair[1])}")
                else:
                    say(f"'Tangent', {geo[of[0]]}, {geo[of[1]]}")
            elif t in ("radius", "diameter"):
                say(f"'{t.title()}', {geo[of[0]]}, {v['value']!r}", v)
            elif t == "angle":
                d = [[ents[e["b"]]["p"][k] - ents[e["a"]]["p"][k] for k in (0, 1)] for e in E]
                g = [geo[i] for i in of]
                if d[0][0] * d[1][1] - d[0][1] * d[1][0] < 0:
                    g.reverse()
                say(f"'Angle', {g[0]}, {g[1]}, math.radians({v['value']!r})", v, " * 1 deg")
            elif t in ("distance", "length") and pts:
                say(f"'Distance', {_r(pos(pts[0]))}, {_r(pos(pts[1]))}, {v['value']!r}", v)
            elif t in ("distance_x", "distance_y") and pts:
                k = int(t == "distance_y")
                a, b = sorted(pts, key=lambda q: ents[q]["p"][k])
                say(f"'Distance{'XY'[k]}', {_r(pos(a))}, {_r(pos(b))}, {v['value']!r}", v)
            elif t == "distance":
                a, ln = (0, 1) if T[1] == "line" else (1, 0)
                p = of[a] if T[a] == "point" else E[a]["a"]
                say(f"'Distance', {_r(pos(p))}, {geo[of[ln]]}, {v['value']!r}", v)
            else:
                raise CadError("unknown", f"la relación «{t}»")
        for refs in at.values():
            for r in refs[1:]:
                if root(r) != root(refs[0]):
                    joined[root(r)] = root(refs[0])
                    self.add(f"link(sk, None, 'Coincident', {_r(refs[0])}, {_r(r)})")
        for name, text, e in rows + extra:
            self.add(f"link(sk, {name!r}, {text})")
            if first and not e and re.search(r"'(Distance|Radius|Diameter|Angle)", text) and not name.startswith("d_"):
                e = f"{first}.Constraints.{name}"           # la segunda copia de un croquis sigue a la primera
            if e:
                self.add(f"sk.setExpression({'Constraints.' + name!r}, {e!r})")

    def _attach(self, s: dict) -> None:
        f = s["frame"]
        where = f"face(body, {s['on']!r})" if s["on"] else f"plane(body, {s['plane']!r})"
        self.add(f"attach(sk, {where}, {f['o']!r}, {f['x']!r}, {f['y']!r}, {f['n']!r})")
        e = self.expr(s["offset"])
        if e and not s["moved"]:
            self.add(f"sk.setExpression('.AttachmentOffset.Base.z', {e!r})")
        self.add("tidy(sk)")


def _v(p) -> str:
    return f"App.Vector({float(p[0])!r}, {float(p[1])!r}, 0)"


def _r(ref: tuple) -> str:
    return f"{ref[0]}, {ref[1]}"


def _word(s: str) -> str:
    return "c_" + re.sub(r"\W", "_", s)


def _wrap(body: str) -> str:
    lines = body.split("\n")
    return "def make():\n" + "\n".join("    " + ln if ln else "" for ln in lines)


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


def arc(c, a, b):
    t = [math.atan2(p.y - c.y, p.x - c.x) for p in (a, b)]
    if t[1] <= t[0]:
        t[1] += 2 * math.pi
    return Part.ArcOfCircle(Part.Circle(c, App.Vector(0, 0, 1), (a - c).Length), t[0], t[1])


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


def plane(body, name):
    return next((o, "") for o in body.Origin.OriginFeatures if name + "_Plane" in (getattr(o, "Role", ""), o.Name))


def face(body, points):
    """La cara plana que pasa por esos puntos."""
    body.Document.recompute()
    tip = body.Tip
    for n, f in enumerate(tip.Shape.Faces, 1):
        if isinstance(f.Surface, Part.Plane) and f.distToShape(Part.Vertex(App.Vector(*points[0])))[0] < 1e-5:
            return tip, "Face%d" % n
    raise Stop("no se encuentra la cara de un croquis")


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


def check(body, name, volume):
    body.Document.recompute()
    tip = body.Tip
    bad = [o.Label for o in body.Document.Objects if "Invalid" in o.State]
    if bad or tip is None or tip.Shape.isNull():
        raise Stop("%s: FreeCAD no puede hacerlo (%s)" % (name, ", ".join(bad)))
    v = tip.Shape.Volume
    if abs(v - volume) > max(1e-3, 1e-6 * volume):
        raise Stop("%s: el volumen no cuadra (%.4f en lugar de %.4f)" % (name, v, volume))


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
