"""El `.FCStd` listo para abrir, escrito sin FreeCAD: un zip con `Document.xml` y las formas exactas (formato abierto y documentado).

Lleva los mismos objetos que el guion (`freecad.Model`), con la forma de cada paso ya hecha: se ve nada más abrirlo.

**Las aristas.** FreeCAD guarda «Edge7» de la operación anterior, y su orden no tiene por qué ser el nuestro. La primera vez que rehace la
pieza **sin cambiar nada**, las busca por su sitio y las apunta bien. Si alguien cambiara una medida antes, podría redondear otra arista sin
decirlo. Para que eso no pase, cada operación que señala una cara o una arista lleva una comprobación (`comprobado`): mientras la pieza no se
haya rehecho una vez (`Estado.listo`), solo vale si la forma de debajo es la misma que en FORMS (volumen y centro de gravedad); si no, FreeCAD
marca un error a la vista. `listo` pide lo mismo de lo ya redondeado: una arista cambiada en la primera vuelta tampoco pasa callada.
"""
from __future__ import annotations

import math
import os
import struct
import zipfile
from xml.sax.saxutils import quoteattr as q

from cad_read import solid
from cad_read.errors import CadError

from . import freecad as F

NOTE = "La primera vez, pulsa Actualizar (Ctrl+R) antes de cambiar una medida."
_TYPES = {"Coincident": 1, "Horizontal": 2, "Vertical": 3, "Parallel": 4, "Tangent": 5, "Distance": 6, "DistanceX": 7, "DistanceY": 8, "Angle": 9,
          "Perpendicular": 10, "Radius": 11, "Equal": 12, "PointOnObject": 13, "Symmetric": 14, "Diameter": 18}
_KINDS = {"Length": ("App::PropertyLength", "Float"), "Angle": ("App::PropertyAngle", "Float"), "Constraint": ("App::PropertyQuantityConstraint", "Float"),
          "Count": ("App::PropertyIntegerConstraint", "Integer"), "Enum": ("App::PropertyEnumeration", "Integer"), "Bool": ("App::PropertyBool", "Bool")}
_AXES = {"X_Axis": (0, 0, 0, 1, "Line"), "Y_Axis": (0.5, 0.5, 0.5, 0.5, "Line"), "Z_Axis": (0.5, -0.5, 0.5, 0.5, "Line"),
         "XY_Plane": (0, 0, 0, 1, "Plane"), "XZ_Plane": (0.7071067811865476, 0, 0, 0.7071067811865476, "Plane"), "YZ_Plane": (0.5, 0.5, 0.5, 0.5, "Plane")}


def write(tree: dict, path: str, folder: str) -> dict:
    """Escribe el archivo; `folder` = donde `tree.describe` dejó las formas. Devuelve {"notes"}."""
    m = F.Model(tree)
    _index(m, folder)
    xml, files = _document(m)
    tmp = path + ".part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Document.xml", xml)                     # el primero: FreeCAD lee el zip en orden
        for name, src in files:
            z.writestr(name, src) if isinstance(src, bytes) else z.write(src, name)
    os.replace(tmp, path)
    return {"notes": list(dict.fromkeys(m.notes))}


def _subs(o: F.Obj) -> list[F.Sub]:
    return [v for k, v in o.props.values() if k == "LinkSub"] + ([o.sketch["on"]] if o.sketch else [])


def _index(m: F.Model, folder: str) -> None:
    """Cómo se llama cada cara y cada arista en la forma que va en el archivo."""
    own = {o.name: o.step for o in m.objs if o.step}
    subs = [s for o in m.objs for s in _subs(o) if s.kind]
    if not subs:
        return
    lines = _starts(m.tree)
    asked = [{"file": own[s.to]["after"]["file"], "kind": s.kind, "points": s.points if s.kind == "Face" else [p for e in s.points for p in e],
              "lines": lines if s.to != "Forma" else [], "split": own[s.to]["after"]["file"] + ".partida"} for s in subs]
    for s, got in zip(subs, solid.run({"index": asked}, folder)["index"]):
        if not got["at"]:
            raise CadError("mismatch", "no se encuentra una arista o una cara")
        s.names = [f"{s.kind}{n}" for n in (got["at"][:1] if s.kind == "Face" else got["at"])]
        own[s.to]["seen"] = got["file"]


def _starts(tree: dict) -> list:
    """Las rectas donde FreeCAD empieza cada círculo que extruye o taladra (el +X de su croquis): ahí parte las aristas que cruza, y FORMS no."""
    sk, out = {s["id"]: s for s in tree["steps"] if s["type"] == "sketch"}, []
    for s in tree["steps"]:
        if s["type"] not in ("extrude", "hole"):
            continue
        k = sk[s["sketch"]]
        ents, f = {e["id"]: e for e in k["entities"]}, k["frame"]
        if s["type"] == "hole":
            rows = [(ents[c]["p"] if ents[c]["type"] == "point" else ents[ents[c]["c"]]["p"], d / 2) for c in s["centers"]
                    for d in [s["diameter"]["value"]] + ([s["head"]["d"]["value"]] if s["head"] else [])]
        else:
            rows = [(ents[ents[i]["c"]]["p"], ents[i]["r"]) for i in s["profile"] if ents[i]["type"] == "circle"]
        out += [[[f["o"][i] + (p[0] + r) * f["x"][i] + p[1] * f["y"][i] for i in range(3)], list(f["n"])] for p, r in rows]
    return out


# ------------------------------------------------------------------------------------------------------------------ xml
def _p(name: str, kind: str, body: str, more: str = "") -> str:
    return f'<Property name="{name}" type="{kind}"{more}>{body}</Property>'


def _place(px=0.0, py=0.0, pz=0.0, q0=0.0, q1=0.0, q2=0.0, q3=1.0) -> str:
    return f'<PropertyPlacement Px="{px!r}" Py="{py!r}" Pz="{pz!r}" Q0="{q0!r}" Q1="{q1!r}" Q2="{q2!r}" Q3="{q3!r}"/>'


def _exprs(e: dict) -> str:
    rows = "".join(f"<Expression path={q(k)} expression={q(v)}/>" for k, v in e.items())
    return _p("ExpressionEngine", "App::PropertyExpressionEngine", f'<ExpressionEngine count="{len(e)}">{rows}</ExpressionEngine>')


def _sub(s: F.Sub, whole: bool = False) -> str:
    names = getattr(s, "names", [""] * whole)               # un eje o un plano: FreeCAD pide una parte, aunque sea vacía
    return f'<LinkSub value="{s.to}" count="{len(names)}">' + "".join(f'<Sub value="{n}"/>' for n in names) + "</LinkSub>"


def _links(names: list[str]) -> str:
    return f'<LinkList count="{len(names)}">' + "".join(f'<Link value="{n}"/>' for n in names) + "</LinkList>"


def _document(m: F.Model) -> tuple[str, list]:
    tree, objs, files = m.tree, [], []                      # objs = [(tipo, nombre, propiedades, extensiones)]
    steps = [o for o in m.objs if o.step]
    after = {o.name: o.step["after"] | {"file": o.step.get("seen", o.step["after"]["file"])} for o in steps}
    label = _p("Label", "App::PropertyString", f"<String value={q(tree['name'])}/>")

    def shape(name: str, src: str) -> str:
        files.append((f"{name}.Shape.brp", src))
        return _p("Shape", "Part::PropertyPartShape", f'<Part file="{name}.Shape.brp"/>')
    objs.append(("Spreadsheet::Sheet", "Medidas", _sheet(m), ""))
    base = next((o.name for o in m.objs if o.type == "Part::Feature"), "")
    group = ["Base"] * bool(base) + [o.name for o in m.objs if o.type != "Part::Feature"]
    tip = "Base" if steps[-1].name == base else steps[-1].name
    objs.append(("PartDesign::Body", "Pieza", label + _p("Group", "App::PropertyLinkList", _links(group))
                 + _p("Origin", "App::PropertyLink", '<Link value="Origin"/>') + _p("Tip", "App::PropertyLink", f'<Link value="{tip}"/>')
                 + _p("BaseFeature", "App::PropertyLink", f'<Link value="{base}"/>') + shape("Pieza", after[steps[-1].name]["file"]), "App::OriginGroupExtension"))
    objs.append(("App::Origin", "Origin", _p("OriginFeatures", "App::PropertyLinkList", _links(list(_AXES))), "App::GeoFeatureGroupExtension"))
    for name, (*turn, kind) in _AXES.items():
        objs.append(("App::" + kind, name, _p("Placement", "App::PropertyPlacement", _place(0, 0, 0, *turn)) + _p("Role", "App::PropertyString", f'<String value="{name}"/>'), ""))
    guarded, prev = [], "Base" if base else ""
    for o in m.objs:
        body = _p("Label", "App::PropertyString", f"<String value={q(o.label)}/>")
        e = dict(o.exprs)
        on = next((s.to for s in _subs(o) if s.kind and s.to != "Forma"), "")
        if on:                                              # lo que va como forma no cambia de aristas
            guarded += [on, o.name] if o.step else [on]
            e["comprobado"] = f"{_far(on, after[on])} < 1 ? 1 : (hiddenref(Estado.listo) == 1 ? 1 : 1 / 0)"
            body += _p("comprobado", "App::PropertyFloat", '<Float value="1"/>', ' group="PhootFlow" doc="Evita que se redondee otra arista" attr="0" ro="0" hide="0"')
        body += _exprs(e)
        if o.sketch:
            body += _sketch(o)
            objs.append((o.type, o.name, body, "Part::AttachExtension"))
            continue
        if o.name == base:
            objs.append(("PartDesign::FeatureBase", "Base", label + _p("BaseFeature", "App::PropertyLink", f'<Link value="{base}"/>') + shape("Base", after[base]["file"]), ""))
        for k, (kind, v) in o.props.items():
            if kind in ("Profile", "LinkSub"):
                body += _p(k, "App::PropertyLinkSub", _sub(v, kind == "LinkSub"))
            elif kind == "Floats":
                files.append((f"{o.name}.{k}", struct.pack(f"<I{len(v)}d", len(v), *v)))
                body += _p(k, "App::PropertyFloatList", f'<FloatList file="{o.name}.{k}"/>')
            elif kind == "LinkList":
                body += _p(k, "App::PropertyLinkList", _links(v))
            else:
                full, tag = _KINDS[kind]
                body += _p(k, full, f'<{tag} value="{str(v).lower() if kind == "Bool" else int(v) if tag == "Integer" else repr(float(v))}"/>')
        if prev and o.name != base:
            body += _p("BaseFeature", "App::PropertyLink", f'<Link value="{prev}"/>')
        if o.name == base:
            objs.append((o.type, o.name, body + shape(o.name, after[base]["file"]), ""))
            continue
        objs.append((o.type, o.name, body + shape(o.name, after[o.name]["file"]), "App::SuppressibleExtension"))
        prev = o.name
    if guarded:
        objs.append(("App::DocumentObjectGroup", "Estado", _p("Label", "App::PropertyString", '<String value="Estado (no borrar)"/>')
                     + _p("listo", "App::PropertyInteger", '<Integer value="0"/>', ' group="PhootFlow" doc="1 cuando FreeCAD ha rehecho la pieza una vez" attr="0" ro="0" hide="0"')
                     + _exprs({"listo": f"{' + '.join(_far(k, after[k]) for k in dict.fromkeys(guarded))} < 1 ? 1 : (hiddenref(Estado.listo) == 1 ? 1 : 1 / 0)"}), "App::GroupExtension"))
    named = {"Medidas": "Medidas", "Origin": "Origen", "X_Axis": "Eje X", "Y_Axis": "Eje Y", "Z_Axis": "Eje Z", "XY_Plane": "Plano XY", "XZ_Plane": "Plano XZ", "YZ_Plane": "Plano YZ"}
    shown = {"Pieza", steps[-1].name, "Medidas"}
    objs = [(t, n, b + (_p("Label", "App::PropertyString", f'<String value="{named[n]}"/>') if n in named else "")
             + _p("Visibility", "App::PropertyBool", f'<Bool value="{str(n in shown).lower()}"/>'), x) for t, n, b, x in objs]
    head = "".join(f'<Object type="{t}" name="{n}" id="{i}" Touched="1"/>' for i, (t, n, _, _) in enumerate(objs, 1))
    data = "".join(f'<Object name="{n}"' + (f' Extensions="True"><Extensions Count="1"><Extension type="{x}" name="{x.split("::")[1]}"></Extension></Extensions>' if x else ">")
                   + f'<Properties Count="{b.count("<Property name=")}">{b}</Properties></Object>\n' for _, n, b, x in objs)
    top = label + _p("Comment", "App::PropertyString", f"<String value={q(NOTE if guarded else '')}/>") + _p("CreatedBy", "App::PropertyString", '<String value="PhootFlow"/>')
    return (f'<?xml version="1.0" encoding="utf-8"?>\n<Document SchemaVersion="4" ProgramVersion="PhootFlow" FileVersion="1">\n<Properties Count="3">{top}</Properties>\n'
            f'<Objects Count="{len(objs)}">{head}</Objects>\n<ObjectData Count="{len(objs)}">\n{data}</ObjectData>\n</Document>\n'), files


def _far(name: str, a: dict) -> str:
    """Cuánto se aparta una forma de la de FORMS, en volumen y en centro de gravedad: menos de 1 = la misma."""
    c = "".join(f" + abs({name}.Shape.Solids[0].CenterOfGravity.{k} - {v!r}) * 300" for k, v in zip("xyz", a["center"]))
    return f"abs({name}.Shape.Volume - {a['volume']!r}) / {max(1e-2, 1e-5 * a['volume'])!r}{c}"


def _sheet(m: F.Model) -> str:
    cells = []
    for n, (k, p) in enumerate(m.tree["params"].items(), 1):
        cells += [f"<Cell address=\"A{n}\" content={q(chr(39) + k)}/>", f'<Cell address="B{n}" content={q(F.cell(p, m.names))} alias="{m.names[k]}"/>']
    if any(s.kind and s.to != "Forma" for o in m.objs for s in _subs(o)):
        cells.append(f'<Cell address="D1" content={q(chr(39) + NOTE)}/>')
    return _p("cells", "Spreadsheet::PropertySheet", f'<Cells Count="{len(cells)}">{"".join(cells)}</Cells>')


def _sketch(o: F.Obj) -> str:
    s, geo, cons = o.sketch, [], []
    n = 'NormalX="0" NormalY="0" NormalZ="1" AngleXU="0"'
    for i, (kind, d, con) in enumerate(s["geo"], 1):
        x, y = map(float, d[0][:2])
        tag, inner = {"line": lambda: ("LineSegment", f'<LineSegment StartX="{x!r}" StartY="{y!r}" StartZ="0" EndX="{float(d[1][0])!r}" EndY="{float(d[1][1])!r}" EndZ="0"/>'),
                      "circle": lambda: ("Circle", f'<Circle CenterX="{x!r}" CenterY="{y!r}" CenterZ="0" {n} Radius="{float(d[1])!r}"/>'),
                      "arc": lambda: ("ArcOfCircle", f'<ArcOfCircle CenterX="{x!r}" CenterY="{y!r}" CenterZ="0" {n} Radius="{float(d[1])!r}" StartAngle="{d[2]!r}" EndAngle="{d[3]!r}"/>'),
                      "point": lambda: ("Point", f'<GeomPoint X="{x!r}" Y="{y!r}" Z="0"/>')}[kind]()
        geo.append(f'<Geometry type="Part::Geom{tag}" id="{i}"><GeoExtensions count="1"><GeoExtension type="Sketcher::SketchGeometryExtension" id="{i}" internalGeometryType="0" '
                   f'geometryModeFlags="{"0" * 30}{"10" if con else "00"}" geometryLayer="0"/></GeoExtensions>{inner}<Construction value="{int(con)}"/></Geometry>')
    for name, kind, refs, v, _ in s["cons"]:
        r = [*refs, *[(-2000, 0)] * (3 - len(refs))]
        cons.append(f'<Constrain Name="{name}" Type="{_TYPES[kind]}" Value="{float(v or 0)!r}" LabelDistance="10" LabelPosition="0" IsDriving="1" IsInVirtualSpace="0" IsActive="1" '
                    + " ".join(f'{w}="{g}" {w}Pos="{p}"' for w, (g, p) in zip(("First", "Second", "Third"), r)) + "/>")
    f, on = s["frame"], s["on"]
    place = _place(*f["o"], *_turn(f))
    sub = getattr(on, "names", [""])[0]
    return (_p("Geometry", "Part::PropertyGeometryList", f'<GeometryList count="{len(geo)}">{"".join(geo)}</GeometryList>')
            + _p("Constraints", "Sketcher::PropertyConstraintList", f'<ConstraintList count="{len(cons)}">{"".join(cons)}</ConstraintList>')
            + _p("AttachmentSupport", "App::PropertyLinkSubList", f'<LinkSubList count="1"><Link obj="{on.to}" sub="{sub}"/></LinkSubList>')
            + _p("MapMode", "App::PropertyEnumeration", '<Integer value="5"/>') + _p("AttachmentOffset", "App::PropertyPlacement", _offset(s))
            + _p("Placement", "App::PropertyPlacement", place))


def _turn(f: dict) -> tuple:
    """El giro de unos ejes, como cuaternión (x, y, z, w)."""
    x, y, z = f["x"], f["y"], f["n"]
    w = [1 + x[0] + y[1] + z[2], 1 + x[0] - y[1] - z[2], 1 - x[0] + y[1] - z[2], 1 - x[0] - y[1] + z[2]]
    k = w.index(max(w))
    d = 2 * max(w) ** 0.5
    return {0: ((y[2] - z[1]) / d, (z[0] - x[2]) / d, (x[1] - y[0]) / d, d / 4), 1: (d / 4, (x[1] + y[0]) / d, (z[0] + x[2]) / d, (y[2] - z[1]) / d),
            2: ((x[1] + y[0]) / d, d / 4, (y[2] + z[1]) / d, (z[0] - x[2]) / d), 3: ((z[0] + x[2]) / d, (y[2] + z[1]) / d, d / 4, (x[1] - y[0]) / d)}[k]


def _flat(on: F.Sub, n) -> dict:
    """El plano que da FreeCAD («FlatFace») antes de desplazarlo: los del origen, tal cual; en una cara, el punto más cercano al cero y la y hacia arriba."""
    if not on.kind:
        return {"XY_Plane": {"x": (1, 0, 0), "y": (0, 1, 0), "n": (0, 0, 1)}, "XZ_Plane": {"x": (1, 0, 0), "y": (0, 0, 1), "n": (0, -1, 0)},
                "YZ_Plane": {"x": (0, 1, 0), "y": (0, 0, 1), "n": (1, 0, 0)}}[on.to] | {"o": (0, 0, 0)}
    side = math.hypot(n[0], n[1])
    x = (-n[1] / side, n[0] / side, 0.0) if side > 1e-7 else (1.0, 0.0, 0.0)
    y = (n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0])
    h = sum(a * b for a, b in zip(on.points[0], n))
    return {"x": x, "y": y, "n": n, "o": tuple(h * c for c in n)}


def _offset(s: dict) -> str:
    f = s["frame"]
    b = _flat(s["on"], f["n"])
    rows = [b["x"], b["y"], b["n"]]

    def seen(v):
        return [sum(p * r for p, r in zip(v, row)) for row in rows]
    return _place(*seen([p - r for p, r in zip(f["o"], b["o"])]), *_turn({k: seen(f[k]) for k in ("x", "y", "n")}))
