"""Guardar para otros programas (dentro del proceso del motor; solo lo importa `occt_worker`): STEP AP242 e IGES con nombres y colores,
y volver a leer lo escrito.

Una pieza con un cuerpo es un producto; con varios (una pieza soldada, una caja con su tapa), un conjunto con un producto por cuerpo y su
nombre. Un ensamblaje es un árbol: cada pieza una vez y sus copias en su sitio. El IGES no tiene árbol: van los sólidos ya colocados.
"""
from __future__ import annotations

import collections
import os
import re
import unicodedata

from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
from OCP.gp import gp_Trsf
from OCP.IGESCAFControl import IGESCAFControl_Reader, IGESCAFControl_Writer
from OCP.Interface import Interface_Static
from OCP.Message import Message_ProgressRange
from OCP.Quantity import Quantity_Color
from OCP.STEPCAFControl import STEPCAFControl_Writer
from OCP.TCollection import TCollection_ExtendedString, TCollection_HAsciiString
from OCP.TDataStd import TDataStd_Name
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_ColorType, XCAFDoc_DocumentTool

from . import colors as CO
from . import occt_import as I
from . import occt_ops as O

STEPCAFControl_Writer(), IGESCAFControl_Writer()      # hasta que hay uno, OCCT no conoce sus ajustes: el primero saldría en AP214, o sin sólidos


def _named(label, name: str) -> None:
    TDataStd_Name.Set_s(label, TCollection_ExtendedString(name, True))


def _paint(ct, label, color: str) -> None:
    c = Quantity_Color()
    if color and Quantity_Color.ColorFromHex_s(color, c):
        ct.SetColor(label, c, XCAFDoc_ColorType.XCAFDoc_ColorSurf)


def _plain(s: str) -> str:
    """El IGES solo admite letras sin acento."""
    t = unicodedata.normalize("NFKD", s.replace("·", "-").replace("Ø", "D")).encode("ascii", "ignore").decode()
    return " ".join(t.split()) or "Pieza"


def _ascii(path: str) -> None:
    """OCCT escribe los nombres en UTF-8, que muchos programas leen mal: se pasan a la forma de la norma (ISO 10303-21, `\\X2\\…\\X0\\`)."""
    def code(m):
        t = m[0].encode("utf-16-be").hex().upper() if all(ord(c) < 0x10000 for c in m[0]) else ""
        return f"\\X2\\{t}\\X0\\" if t else "\\X4\\" + m[0].encode("utf-32-be").hex().upper() + "\\X0\\"
    with open(path, encoding="utf-8") as f:
        t = f.read()
    if not t.isascii():
        with open(path, "w", encoding="ascii", newline="\n") as f:
            f.write(re.sub(r"[^\x00-\x7f]+", code, t))


def _shapes(p: dict, warnings: list, marks: list) -> list:
    """[(forma, nombre, color, color de cada cara)] de una pieza rehecha, con sus hélices. Lo que falla se apunta en `warnings`; sin hélice no se entrega."""
    st, failed, _ = O.run(p["steps"])
    warnings += [{"part": p["name"], **f} for f in failed]
    out, done, at, look = [], [], 0, p.get("look")
    for k in st.bodies:
        one = st.look(k)
        ms, b = O.threads(one), one.body
        marks += [{k: v for k, v in m.items() if k not in ("thread", "wall", "seen", "run")} for m in ms]
        model = [m for m in ms if m["make"] == "model"]
        if model:
            b, bad = O.helix(one, model)
            if bad:
                raise ValueError(f"«{p['name']}»: {bad[0]['message']}")
        done.append((k, one, b))
    cols = []
    if look:
        painted = {CO.key(ref): O._painted(done, st, ref) for ref in p.get("paint") or ()}
        cols = [c.upper() for c, _ in CO.of_faces(look, [{"names": sorted(n), "body": k} for k, _, b in done for n in b.names], painted, p["color"])]
    for k, _, b in done:
        own = (look or {}).get("paint", {}).get("bodies", {}).get(k) or p["color"]
        out.append((b.shape, (p.get("bodies") or {}).get(k) or "", own.upper(), cols[at:at + len(b.names)]))
        at += len(b.names)
    if not out:
        raise ValueError(f"«{p['name']}» no tiene volumen")
    if not all(O.valid(s) for s, *_ in out):
        raise ValueError(f"El sólido de «{p['name']}» no es válido: no se exporta")
    return out


def _paint_faces(st, ct, label, shape, color: str, cols: list) -> None:
    """Las caras que no van del color del cuerpo."""
    if not cols or set(cols) == {color}:
        return
    m = O.ShapeMap()
    O.TopExp.MapShapes_s(shape, O.FACE, m)
    for i, c in enumerate(cols, 1):
        if c != color:
            _paint(ct, st.AddSubShape(label, m.FindKey(i)), c)


def _tints(solid, rows: list, color: str) -> dict:
    """{color: superficie} de un sólido; `rows` = [(cara, color)] de las que llevan uno suyo."""
    m, by, out = O.ShapeMap(), {}, collections.Counter()
    for f, c in rows:
        by[m.Add(f)] = c.upper()
    for f in O.subshapes(solid, O.FACE):
        out[by.get(m.FindIndex(f), color.upper())] += O.area(f)[0]
    return dict(out)


def _write(data, d, progress) -> dict:
    """{format, name, parts: [{id, name, color, material, density en kg/m³ | None, steps, bodies: {cuerpo: nombre}}], copies: [{part, name, m}] | None}
    → {file, solids: [{name, volume, center, color, tints}], failed, threads}. Sin `copies` es una pieza suelta."""
    step = data["format"] == "step"
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    st, ct = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main()), XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    mt = XCAFDoc_DocumentTool.MaterialTool_s(doc.Main())
    st.SetAutoNaming_s(False)
    labels, solids, made, warnings, marks = {}, [], {}, [], []
    for n, p in enumerate(data["parts"]):
        progress(0.6 * n / len(data["parts"]), p["name"])
        shapes = _shapes(p, warnings, marks)
        if n:                                                  # dos recetas iguales dan el mismo sólido de la caché: cada pieza, el suyo con su nombre
            shapes = [(BRepBuilderAPI_Copy(s).Shape(), *more) for s, *more in shapes]
        made[p["id"]] = shapes
        if not step:
            continue
        leafs = []
        for k, (s, name, color, cols) in enumerate(shapes, 1):
            lb = st.AddShape(s, False, False)
            _named(lb, p["name"] if len(shapes) == 1 else name or f"{p['name']} {k}")
            _paint(ct, lb, color)
            _paint_faces(st, ct, lb, s, color, cols)
            if p.get("material"):
                mt.SetMaterial(lb, TCollection_HAsciiString(p["material"]), TCollection_HAsciiString(""), (p.get("density") or 0) / 1000, TCollection_HAsciiString("g/cm3"), TCollection_HAsciiString("POSITIVE_RATIO_MEASURE"))
            leafs.append(lb)
        if len(leafs) > 1:
            top = st.NewShape()
            _named(top, p["name"])
            for lb in leafs:
                _named(st.AddComponent(top, lb, TopLoc_Location()), I._name(lb))
            leafs = [top]
        labels[p["id"]] = leafs[0]
    copies = data.get("copies")
    if step and copies is not None:
        top = st.NewShape()
        _named(top, data["name"])
    names = {p["id"]: p["name"] for p in data["parts"]}
    for c in copies if copies is not None else [{"part": data["parts"][0]["id"], "name": "", "m": None}]:
        tr = gp_Trsf()
        if c["m"]:
            tr.SetValues(*c["m"])
        loc = TopLoc_Location(tr) if c["m"] else TopLoc_Location()
        if step and copies is not None:
            _named(st.AddComponent(top, labels[c["part"]], loc), c["name"])
        many = len(made[c["part"]]) > 1
        for k, (s, name, color, cols) in enumerate(made[c["part"]], 1):
            x = s.Moved(loc)
            who = (name or f"{names[c['part']]} {k}") if many else names[c["part"]]
            rows = list(zip(O.subshapes(x, O.FACE), cols))
            for y in O.subshapes(x, O.SOLID):                  # un cuerpo puede ser varios trozos sueltos
                v, at = _mass(y)
                solids.append({"name": who, "volume": v, "center": at, "color": color, "tints": _tints(y, rows, color)})
            if not step:
                lb = st.AddShape(x, False, False)
                _named(lb, _plain(c["name"] if copies is not None and not many else who))
                _paint(ct, lb, color)
                _paint_faces(st, ct, lb, x, color, cols)
    st.UpdateAssemblies()
    progress(0.7, "Escribir")
    path = os.path.join(d, "salida.stp" if step else "salida.igs")
    if step:
        Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
        Interface_Static.SetCVal_s("write.step.unit", "MM")
        w = STEPCAFControl_Writer()
        w.SetNameMode(True), w.SetColorMode(True), w.SetMaterialMode(True)
        ok = w.Transfer(doc, O.STEPControl_StepModelType.STEPControl_AsIs) and w.Write(path) == O.IFSelect_ReturnStatus.IFSelect_RetDone
    else:
        Interface_Static.SetCVal_s("write.iges.unit", "MM")
        Interface_Static.SetIVal_s("write.iges.brep.mode", 1)      # sólidos cerrados, no caras sueltas
        w = IGESCAFControl_Writer()
        w.SetNameMode(True), w.SetColorMode(True)
        ok = w.Transfer(doc, Message_ProgressRange()) and w.Write(path)
    if not ok:
        raise ValueError("No se ha podido escribir el archivo")
    if step:
        _ascii(path)
    return {"file": os.path.basename(path), "solids": solids, "bodies": sum(len(made[c["part"]]) for c in copies) if copies is not None else len(made[data["parts"][0]["id"]]), "failed": warnings, "threads": marks}


def _mass(s) -> tuple[float, list[float]]:
    v = O.volume(s)
    return v, list(O.center(s, v))


def _back(data, d, progress) -> dict:
    """Lo escrito, leído otra vez: los sólidos con su sitio, su nombre y su color, en milímetros."""
    own = []
    if data["format"] == "step":
        rows, unit = I._read_step(data["path"], own)
    else:
        r = IGESCAFControl_Reader()
        r.SetNameMode(True), r.SetColorMode(True)
        doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
        if r.ReadFile(data["path"]) != O.IFSelect_ReturnStatus.IFSelect_RetDone or not r.Transfer(doc, Message_ProgressRange()):
            raise ValueError("No es un IGES que se pueda leer")
        rows, unit = I.walk(doc, own), r.IGESModel().GlobalSection().UnitName().ToCString()
    out = []
    for (s, name, color), faces in zip(rows, own):
        for x in O.subshapes(s, O.SOLID):
            v, at = _mass(x)
            out.append({"name": name, "color": color.upper(), "volume": v, "center": at, "valid": O.valid(x), "tints": _tints(x, faces, color)})
    kinds = collections.Counter(O.SURF.get(O.surface(f).GetType(), "other") for s, *_ in rows for f in O.subshapes(s, O.FACE))
    return {"solids": out, "unit": unit, "kinds": dict(kinds)}


OPS = {"write": _write, "back": _back}
