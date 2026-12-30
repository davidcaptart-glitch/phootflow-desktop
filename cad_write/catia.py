"""De la descripción neutra (`cad_write.tree`) a un CATScript que rehace la pieza con sus operaciones en CATIA V5. Solo escribe texto.

**Sin probar.** Está escrito desde la documentación pública de las órdenes (Automation, como la recoge pycatia) y nunca se ha abierto en un
CATIA: el registro lo tiene apagado. Lo dudoso está en `DOUBTS`. Se usan las órdenes más antiguas que sirven; la de redondear es de V5R14.

El guion solo crea una pieza nueva y trabaja en ella: no abre, guarda, borra ni ejecuta nada. Tras cada operación compara el volumen con el de
FORMS; si no cuadra, prueba el otro sentido y, si tampoco, se para y lo dice. Las aristas y las caras se buscan por su sitio, midiendo.
Lo que no se sabe pasar no se sustituye por una forma: la pieza entera sale por STEP (`CadError`).
"""
from __future__ import annotations

import ast
import math
import re

from cad_read.errors import CadError

from . import freecad as F
from .freecad_file import _flat

DOUBTS = ("La búsqueda de aristas y caras («Topology.CGMEdge») puede escribirse distinto en un CATIA que no esté en inglés.",
          "En un taladro que corta un borde, CATIA puede partir la arista en otro punto que FORMS y no encontrarla: el guion se para.",
          "El sentido de extrusiones, cortes y taladros se comprueba con el volumen y se corrige solo.")
_ONE = {"Horizontal": 10, "Vertical": 13}
_TYPES = {"Coincident": 2, "PointOnObject": 2, "Parallel": 8, "Perpendicular": 11, "Tangent": 4}
_ORIGIN = {"XY_Plane": ("PlaneXY", (0, 0, 1)), "YZ_Plane": ("PlaneYZ", (1, 0, 0)), "XZ_Plane": ("PlaneZX", (0, 1, 0))}


class _Model(F.Model):
    """Los mismos objetos que en FreeCAD, con las cuentas escritas para CATIA."""

    def expr(self, v: dict, sign: int = 1, unit: str = "") -> str | None:
        if not v["expr"] or not (set(re.findall(r"[^\W\d]\w*", v["expr"])) & set(self.names)):
            return None
        try:
            return f"{'-1 * ' if sign < 0 else ''}{count(v['expr'], self.names)}"
        except CadError:
            self.notes.append(f"La cuenta «{v['expr']}» no se pasa a CATIA: va con su valor de ahora.")


def count(text: str, names: dict[str, str]) -> str:
    """Una cuenta con + − × ÷; lo demás (senos, potencias…) no se pasa."""
    s = F.formula(text, {k: f"`{a}`" for k, a in names.items()})
    if any(isinstance(n, (ast.Call, ast.Pow, ast.Mod)) for n in ast.walk(ast.parse(text.replace("×", "*").replace("÷", "/").replace("^", "**"), mode="eval"))):
        raise CadError("unknown", text)
    return s


def write(tree: dict) -> str:
    gone = [x["why"] for x in tree["lost"]] + [f"{s['name']}: en CATIA se reflejaría la pieza entera" for s in tree["steps"] if s["type"] == "mirror"]
    if gone or any(s["type"] == "shape" for s in tree["steps"]):
        raise CadError("unknown", "Esta pieza no se puede pasar a CATIA con sus operaciones; usa STEP. " + "; ".join(dict.fromkeys(gone)))
    m = _Model(_single(tree))
    w = _Writer(m)
    for k, p in tree["params"].items():
        w.add(f"Set prm = pt.Parameters.CreateReal({_q(m.names[k])}, {_n(p['value'])})")
        if p["expr"]:
            try:
                w.add(f"pt.Relations.CreateFormula {_q('f_' + m.names[k])}, \"\", prm, {_q(count(p['expr'], m.names))}")
            except CadError:
                m.notes.append(f"«{k}» es una cuenta que no se pasa a CATIA: va con su valor de ahora.")
    for o in m.objs:
        (w.sketch if o.sketch else w.operation)(o)
    notes = dict.fromkeys(m.notes + w.notes)
    head = "".join(f"' {x}\n" for x in ["PHOOTFLOW · pieza para CATIA V5 · SIN PROBAR", f"Pieza: {_line(tree['name'])}", "Crea una pieza nueva y la rehace paso a paso. "
                   "No abre, guarda ni borra ningún archivo.", *(f"Aviso: {_line(x)}" for x in notes)])
    body = "".join("    " + x + "\n" for x in w.out)
    done = "Pieza rehecha con sus operaciones: el volumen coincide." + (f" Avisos al principio del guion: {len(notes)}." if notes else "")
    return f"Language=\"VBSCRIPT\"\n{head}{_HEAD}\nSub CATMain()\n    Start {_q(tree['name'])}\n{body}    pt.Update\n    MsgBox {_q(done)}\nEnd Sub\n"


def _single(tree: dict) -> dict:
    """CATIA hace un agujero por taladro: uno de varios centros son varios seguidos. Solo el último sabe cómo queda la pieza."""
    steps, many = [], {}
    for s in tree["steps"]:
        if isinstance(s.get("of"), list):
            s = s | {"of": [x for k in s["of"] for x in many.get(k, [k])]}
        if s["type"] != "hole" or len(s["centers"]) == 1:
            steps.append(s)
            continue
        rows = [s | {"id": f"{s['id']}_{n}", "centers": [c], "after": s["after"] if n == len(s["centers"]) else None} for n, c in enumerate(s["centers"], 1)]
        many[s["id"]] = [r["id"] for r in rows]
        steps += rows
    return tree | {"steps": steps}


def _q(s: str) -> str:
    return '"' + _line(s).replace('"', '""') + '"'


def _line(s: str) -> str:
    """Un nombre no puede salirse de su renglón: el guion es texto que se ejecuta."""
    return re.sub(r"[\x00-\x1f\x7f\u0085\u2028\u2029]+", " ", str(s))


def _n(x: float) -> str:
    return repr(float(x))


class _Writer:
    def __init__(self, m: _Model):
        self.m, self.out, self.notes, self.n = m, [], [], 0

    def add(self, *rows: str) -> None:
        self.out += rows

    def tie(self, what: str, e: str | None, unit: str = "mm") -> None:
        """Una medida que sigue a los parámetros."""
        if e:
            self.n += 1
            self.add(f"pt.Relations.CreateFormula \"m_{self.n}\", \"\", {what}, {_q(f'({e}) * 1{unit}' if unit else f'{e}')}")

    # -------------------------------------------------------------------------------------------------------- croquis
    def sketch(self, o: F.Obj) -> None:
        s, f = o.sketch, o.sketch["frame"]
        self.add("", f"' {_line(o.label)}")
        if s["on"].kind:
            self.add(f"Set sup = FaceAt({', '.join(map(_n, [*s['on'].points[0], *f['n']]))})")
        else:
            name, n = _ORIGIN[s["on"].to]
            self.add(f"Set sup = pt.CreateReferenceFromObject(pt.OriginElements.{name})")
            z = sum(a * b for a, b in zip(f["o"], n))
            e = o.exprs.get("AttachmentOffset.Base.z")
            if abs(z) > 1e-9 or e:
                turn = -1 if sum(a * b for a, b in zip(n, _flat(s["on"], n)["n"])) < 0 else 1
                back = z < 0
                self.add(f"Set pln = hsf.AddNewPlaneOffset(sup, {_n(abs(z))}, {back})", "aux.AppendHybridShape pln", "pt.UpdateObject pln")
                self.tie("pln.Offset", e and f"{turn * (-1 if back else 1)} * ({e})")
                self.add("Set sup = pt.CreateReferenceFromObject(pln)")
        self.add("Set sk = bd.Sketches.Add(sup)", f"sk.Name = {_q(o.name)}",
                 "Axes sk, " + ", ".join(_n(x) for x in [*f["o"], *f["x"], *f["y"]]), "Set f2 = sk.OpenEdition()", f"ReDim g({len(s['geo'])}), p({len(s['geo'])}, 3)")
        drill = s["drill"]                                  # el círculo que FreeCAD pide en cada taladro aquí es un punto
        for i, (kind, d, con) in enumerate(s["geo"]):
            x, y = _n(d[0][0]), _n(d[0][1])
            if i in o.sketch["drill"]:
                self.add(f"Set g({i}) = f2.CreatePoint({x}, {y}): Set p({i}, 3) = g({i})")
            elif kind == "point":
                self.add(f"Set g({i}) = f2.CreatePoint({x}, {y}): Set p({i}, 1) = g({i}): g({i}).Construction = True")
            elif kind == "line":
                self.add(f"Segment {i}, {x}, {y}, {_n(d[1][0])}, {_n(d[1][1])}, {con}")
            elif kind == "circle":
                self.add(f"Round {i}, {x}, {y}, {_n(d[1])}, {con or s['hole']}")
                if s["hole"] and not con:                   # un círculo dibujado como centro del taladro: lo que cuenta es su punto
                    self.add(f"p({i}, 3).Construction = False")
            else:
                self.add(f"Bow {i}, {x}, {y}, {_n(d[1])}, {_n(d[2])}, {_n(d[3])}, {con}")
        out = 0
        for name, kind, refs, v, e in s["cons"]:
            if name.startswith("d_") and refs[0][0] in drill:
                continue
            if e and ".Constraints." in e:                  # la segunda copia de un croquis: la cota de la primera, con su valor
                e = None
                out += 1
            r = [f"p({g}, {k})" if k else f"g({g})" for g, k in refs]
            if kind == "Coincident" or kind in _TYPES:
                self.add(f"Pair {_TYPES[kind]}, {r[0]}, {r[1]}")
                if kind == "Tangent" and refs[0][1]:
                    self.out[-1] = f"Pair 2, {r[0]}, {r[1]}"
                    self.add(f"Pair 4, g({refs[0][0]}), g({refs[1][0]})")
            elif kind in _ONE and len(refs) == 1:
                self.add(f"Pair {_ONE[kind]}, {r[0]}, sk.AbsoluteAxis.{kind}Reference")
            elif kind in _ONE:
                self.add(f"Pair 2, {r[1]}, Guide({r[0]}, {kind == 'Horizontal'})")
            elif kind in ("DistanceX", "DistanceY"):
                axis = f"sk.AbsoluteAxis.{'Vertical' if kind == 'DistanceX' else 'Horizontal'}Reference"
                line, far, a = (axis, r[0], v) if len(refs) == 1 else (f"Guide({r[0]}, {kind == 'DistanceY'})", r[1], v)
                if abs(a) < 1e-9 and not e:
                    self.add(f"Pair 2, {far}, {line}")
                else:
                    self.add(f"Set c = Measure(1, {far}, {line}, {_n(abs(a))})")
                    self.tie("c.Dimension", e and (f"-1 * {e}" if a < 0 else e))
            elif kind == "Distance":
                self.add(f"Set c = Measure(1, {r[0]}, {r[1]}, {_n(abs(v))})")
                self.tie("c.Dimension", e and (f"-1 * {e}" if v < 0 else e))
            elif kind in ("Radius", "Diameter"):
                half = 2 if kind == "Diameter" else 1
                self.add(f"Set c = Size({r[0]}, {_n(v / half)})")
                self.tie("c.Dimension", e and f"({e}) / {half}")
            elif kind == "Angle":
                self.add(f"Set c = Measure(6, {r[0]}, {r[1]}, {_n(v * 57.29577951308232)})")
                self.tie("c.Dimension", e, "deg")
            elif kind == "Symmetric":
                self.add(f"{'Between' if refs[2][1] else 'Three 15,'} {', '.join(r)}")
            else:
                out += 1
        if out:
            self.notes.append(f"{o.label}: {out} relaciones no se pasan a CATIA; sale en su sitio, pero al cambiar una medida puede no seguirla.")
        self.add("sk.CloseEdition", "pt.InWorkObject = bd", "pt.UpdateObject sk")

    # ---------------------------------------------------------------------------------------------------- operaciones
    def operation(self, o: F.Obj) -> None:
        s, p = o.step, {k: v for k, (_, v) in o.props.items()}
        kind = s["type"]
        self.add("", f"' {_line(o.label)}")
        if kind == "extrude":
            cut = s["op"] == "cut"
            self.add(f"Set o = sf.AddNew{'Pocket' if cut else 'Pad'}(sk, {_n(p.get('Length', 1.0))})")
            if s["through"]:
                self.add("o.FirstLimit.LimitMode = catUpToLastLimit")
            self.tie("o.FirstLimit.Dimension", o.exprs.get("Length"))
        elif kind == "hole":
            self.add(f"Set o = sf.AddNewHoleFromSketch(sk, {_n(p.get('Depth', 1.0))})", "o.ThreadingMode = catSmoothHoleThreading", "o.BottomType = catFlatHoleBottom")
            if s["depth"] is None:
                self.add("o.BottomLimit.LimitMode = catUpToLastLimit")
            rows = [("Diameter", "Diameter", "mm")] + ([] if s["depth"] is None else [("BottomLimit.Dimension", "Depth", "mm")])
            if s["head"]:
                sink = s["head"]["type"] == "sink"
                self.add(f"o.Type = {'catCountersunkHole' if sink else 'catCounterboredHole'}")
                if sink:                                    # en CATIA el avellanado va por ángulo y fondo, no por su ancho
                    h = s["head"]
                    deep = (h["d"]["value"] - s["diameter"]["value"]) / 2 / math.tan(math.radians(h["angle"]["value"] / 2))
                    self.add(f"o.HeadAngle.Value = {_n(h['angle']['value'])}", f"o.HeadDepth.Value = {_n(deep)}")
                    self.tie("o.HeadAngle", o.exprs.get("HoleCutCountersinkAngle"), "deg")
                    if any(self.m.expr(x) for x in (h["d"], s["diameter"], h["angle"])):
                        self.notes.append(f"{s['name']}: el fondo del avellanado va fijo.")
                else:
                    self.add("o.AnchorMode = catExtremPointHoleAnchor")
                    rows += [("HeadDiameter", "HoleCutDiameter", "mm"), ("HeadDepth", "HoleCutDepth", "mm")]
            for there, ours, unit in rows:
                if there != "BottomLimit.Dimension":
                    self.add(f"o.{there}.Value = {_n(p[ours])}")
                self.tie(f"o.{there}", o.exprs.get(ours), unit)
            if s["thread"]:
                self.notes.append(f"{s['name']}: la rosca {s['thread']} va como agujero liso.")
        elif kind in ("fillet", "chamfer"):
            for n, e in enumerate(s["edges"]):
                at = f"EdgeAt({', '.join(map(_n, e[0]))})"
                if n:
                    self.add(f"o.{'AddObjectToFillet' if kind == 'fillet' else 'AddElementToChamfer'} {at}")
                else:
                    self.add(f"Set r1 = {at}")
                    v = _n(p["Radius" if kind == "fillet" else "Size"])
                    self.add(f"Set o = sf.AddNewSolidEdgeFilletWithConstantRadius(r1, catMinimalFilletEdgePropagation, {v})" if kind == "fillet"
                             else f"Set o = sf.AddNewChamfer(r1, catMinimalChamfer, catLengthAngleChamfer, catNoReverseChamfer, {v}, 45.0)")
            self.tie("o.Radius" if kind == "fillet" else "o.Length1", o.exprs.get("Radius" if kind == "fillet" else "Size"))
            # las aristas se buscan todas antes de tocar nada: la forma no cambia hasta que se actualiza
        else:
            self._pattern(o, s)
        self.add("pt.InWorkObject = bd" if kind in ("linear", "circular") else f"o.Name = {_q(o.name)}")
        if s["after"]:
            flip = "o" if kind in ("extrude", "hole") else "Nothing"
            self.add(f"Check {_q(s['name'])}, {_n(s['after']['volume'])}, {flip}, {'True' if kind == 'hole' else 'False'}")
        else:
            self.add("pt.UpdateObject o")

    def _pattern(self, o: F.Obj, s: dict) -> None:
        def way(d):
            if d["axis"]:
                return f"AxisLine({', '.join(str(int(d['axis'] == k)) for k in 'XYZ')})"
            return f"EdgeAt({', '.join(map(_n, d['edge'][0]))})"
        for k in s["of"]:
            it = f"bd.Shapes.Item({_q(self.m.by_id[k])})"
            if s["type"] == "linear":
                a, b = s["rows"][0], (s["rows"] + [None])[1]
                self.add(f"Set r1 = {way(a['dir'])}", f"Set r2 = {way(b['dir']) if b else 'AcrossLine(r1)'}")
                step = [abs(r["step"]["value"]) if r else 1.0 for r in (a, b)]
                num = [int(r["count"]["value"]) if r else 1 for r in (a, b)]
                back = [bool(r and r["step"]["value"] < 0) for r in (a, b)]
                self.add(f"Set o = sf.AddNewRectPattern({it}, {num[0]}, {num[1]}, {_n(step[0])}, {_n(step[1])}, 1, 1, r1, r2, {back[0]}, {back[1]}, 0.0)")
                for n, end in enumerate(("First", "Second")):
                    if (a, b)[n]:
                        self.tie(f"o.{end}DirectionRepartition.Spacing", self.m.expr((a, b)[n]["step"], -1 if back[n] else 1))
                        self.tie(f"o.{end}DirectionRepartition.InstancesCount", self.m.expr((a, b)[n]["count"]), "")
            else:
                n, turn = int(s["count"]["value"]), s["angle"]["value"]
                whole = abs(turn) >= 360 - 1e-9
                gap = abs(turn) / (n if whole else n - 1)
                self.add(f"Set r1 = {way(s['dir'])}", f"Set o = sf.AddNewCircPattern({it}, 1, {n}, 1.0, {_n(gap)}, 1, 1, r1, r1, {turn < 0}, 0.0, True)")
                c, t = self.m.expr(s["count"]), self.m.expr(s["angle"], -1 if turn < 0 else 1)
                self.tie("o.AngularRepartition.InstancesCount", c, "")
                if c or t:
                    self.tie("o.AngularRepartition.AngularSpacing", f"({t or repr(abs(turn))}) / ({c or n}{'' if whole else ' - 1'})", "deg")


_HEAD = '''
Dim doc, pt, bd, sf, hsf, aux, spa, sk, f2, o, c, prm, sup, pln, r1, r2
Dim g(), p()

Sub Start(name)
    Set doc = CATIA.Documents.Add("Part")
    Set pt = doc.Part
    Set bd = pt.MainBody
    Set sf = pt.ShapeFactory
    Set hsf = pt.HybridShapeFactory
    Set aux = pt.HybridBodies.Add()
    aux.Name = "Ejes y planos"
    Set spa = doc.GetWorkbench("SPAWorkbench")
    bd.Name = name
    pt.InWorkObject = bd
End Sub

Sub Halt(why)
    MsgBox "PhootFlow se ha parado: " & why & ". Lo hecho hasta aqui queda en la pieza nueva."
    Err.Raise vbObjectError + 1, "PhootFlow", why
End Sub

Sub Axes(s, ox, oy, oz, hx, hy, hz, vx, vy, vz)
    Dim d(8)
    d(0) = ox: d(1) = oy: d(2) = oz: d(3) = hx: d(4) = hy: d(5) = hz: d(6) = vx: d(7) = vy: d(8) = vz
    s.SetAbsoluteAxisData d
End Sub

Function Ref(x)
    Set Ref = pt.CreateReferenceFromObject(x)
End Function

Sub Segment(i, x1, y1, x2, y2, helper)
    Set g(i) = f2.CreateLine(x1, y1, x2, y2)
    Set p(i, 1) = f2.CreatePoint(x1, y1)
    Set p(i, 2) = f2.CreatePoint(x2, y2)
    p(i, 1).Construction = True
    p(i, 2).Construction = True
    g(i).StartPoint = p(i, 1)
    g(i).EndPoint = p(i, 2)
    g(i).Construction = helper
End Sub

Sub Round(i, x, y, r, helper)
    Set g(i) = f2.CreateClosedCircle(x, y, r)
    Set p(i, 3) = f2.CreatePoint(x, y)
    p(i, 3).Construction = True
    g(i).CenterPoint = p(i, 3)
    g(i).Construction = helper
End Sub

Sub Bow(i, x, y, r, a1, a2, helper)
    Set g(i) = f2.CreateCircle(x, y, r, a1, a2)
    Set p(i, 1) = f2.CreatePoint(x + r * Cos(a1), y + r * Sin(a1))
    Set p(i, 2) = f2.CreatePoint(x + r * Cos(a2), y + r * Sin(a2))
    Set p(i, 3) = f2.CreatePoint(x, y)
    p(i, 1).Construction = True
    p(i, 2).Construction = True
    p(i, 3).Construction = True
    g(i).CenterPoint = p(i, 3)
    g(i).StartPoint = p(i, 1)
    g(i).EndPoint = p(i, 2)
    g(i).Construction = helper
End Sub

Sub Pair(kind, a, b)
    sk.Constraints.AddBiEltCst kind, Ref(a), Ref(b)
End Sub

Sub Three(kind, a, b, m)
    sk.Constraints.AddTriEltCst kind, Ref(a), Ref(b), Ref(m)
End Sub

Function Measure(kind, a, b, v)
    Set Measure = sk.Constraints.AddBiEltCst(kind, Ref(a), Ref(b))
    Measure.Mode = catCstModeDrivingDimension
    Measure.Dimension.Value = v
End Function

Function Size(a, v)
    Set Size = sk.Constraints.AddMonoEltCst(catCstTypeRadius, Ref(a))
    Size.Mode = catCstModeDrivingDimension
    Size.Dimension.Value = v
End Function

Function Guide(q, flat)
    ' Una linea auxiliar por un punto, horizontal o vertical
    Dim d(1), ln
    q.GetCoordinates d
    If flat Then
        Set ln = f2.CreateLine(d(0), d(1), d(0) + 10, d(1))
    Else
        Set ln = f2.CreateLine(d(0), d(1), d(0), d(1) + 10)
    End If
    ln.Construction = True
    Pair 2, q, ln
    If flat Then
        Pair 10, ln, sk.AbsoluteAxis.HorizontalReference
    Else
        Pair 13, ln, sk.AbsoluteAxis.VerticalReference
    End If
    Set Guide = ln
End Function

Sub Between(a, b, m)
    ' Un punto a la mitad de otros dos, con una linea auxiliar
    Dim d(1), e(1), ln
    a.GetCoordinates d
    b.GetCoordinates e
    Set ln = f2.CreateLine(d(0), d(1), e(0), e(1))
    ln.StartPoint = a
    ln.EndPoint = b
    ln.Construction = True
    Pair catCstTypeMidPoint, m, ln
End Sub

Function EdgeAt(x, y, z)
    ' La arista cuyo punto medio esta ahi
    Dim sel, i, d(8), r
    pt.Update
    Set sel = doc.Selection
    sel.Clear
    sel.Search "Topology.CGMEdge,all"
    For i = 1 To sel.Count
        Set r = sel.Item(i).Reference
        spa.GetMeasurable(r).GetPointsOnCurve d
        If Abs(d(3) - x) + Abs(d(4) - y) + Abs(d(5) - z) < 0.001 Then
            Set EdgeAt = r
            sel.Clear
            Exit Function
        End If
    Next
    sel.Clear
    Halt "no encuentra una arista"
End Function

Function FaceAt(x, y, z, nx, ny, nz)
    ' Una cara plana de ese plano
    Dim sel, i, d(8), r, ok, kx, ky, kz
    pt.Update
    Set sel = doc.Selection
    sel.Clear
    sel.Search "Topology.CGMFace,all"
    For i = 1 To sel.Count
        Set r = sel.Item(i).Reference
        On Error Resume Next
        Err.Clear
        spa.GetMeasurable(r).GetPlane d
        ok = (Err.Number = 0)
        On Error GoTo 0
        If ok Then
            kx = d(4) * d(8) - d(5) * d(7)
            ky = d(5) * d(6) - d(3) * d(8)
            kz = d(3) * d(7) - d(4) * d(6)
            If Abs(Abs(kx * nx + ky * ny + kz * nz) - 1) < 0.000001 And Abs((d(0) - x) * nx + (d(1) - y) * ny + (d(2) - z) * nz) < 0.001 Then
                Set FaceAt = r
                sel.Clear
                Exit Function
            End If
        End If
    Next
    sel.Clear
    Halt "no encuentra la cara de un croquis"
End Function

Function AxisLine(x, y, z)
    Dim q, ln
    Set q = hsf.AddNewPointCoord(0, 0, 0)
    aux.AppendHybridShape q
    pt.UpdateObject q
    Set ln = hsf.AddNewLinePtDir(Ref(q), hsf.AddNewDirectionByCoord(x, y, z), 0, 100, False)
    aux.AppendHybridShape ln
    pt.UpdateObject ln
    Set AxisLine = Ref(ln)
End Function

Function AcrossLine(r)
    ' Una direccion cualquiera que no sea la primera: con una sola fila no se usa
    Dim d(8), x, y
    spa.GetMeasurable(r).GetPointsOnCurve d
    x = Abs(d(6) - d(0)): y = Abs(d(7) - d(1))
    If x > y Then
        Set AcrossLine = AxisLine(0, 1, 0)
    Else
        Set AcrossLine = AxisLine(1, 0, 0)
    End If
End Function

Function Same(v)
    ' El volumen, medido en metros cubicos, contra el de FORMS en milimetros cubicos
    Dim now
    Same = False
    On Error Resume Next
    Err.Clear
    pt.Update
    now = spa.GetMeasurable(Ref(bd)).Volume * 1000000000
    If Err.Number = 0 Then Same = (Abs(now - v) < 0.01 + v * 0.00001)
    On Error GoTo 0
End Function

Sub Check(name, v, x, drill)
    If Same(v) Then Exit Sub
    If Not x Is Nothing Then
        If drill Then
            x.Reverse
        ElseIf x.DirectionOrientation = catRegularOrientation Then
            x.DirectionOrientation = catInverseOrientation
        Else
            x.DirectionOrientation = catRegularOrientation
        End If
        If Same(v) Then Exit Sub
    End If
    Halt "el volumen no cuadra en " & name
End Sub
'''
